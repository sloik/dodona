"""A provider for the TLC model checker. The first real provider (issue #19).

It speaks the provider protocol on standard input and output and offers two
capabilities: listing the obligations of a directory of models, and checking
one. It never starts the model checker. It describes the run it needs, and is
later handed what the run printed, which it interprets.

What it reads: in each model directory, `expected.json` lists the
configurations, what each must show, and the arguments the checker takes.
A configuration that must show a violation is a planted defect: its obligation
is passed when the violation is found.

    python providers/tlc/provider.py
"""
from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from judge import judge, reach  # noqa: E402

NAME, VERSION, PROTOCOL = "dodona.tla", "0.1.0", "0.2"
STRENGTH = {"class": "bounded-model-check", "rank": "bounded"}


MAX_LINE_BYTES: int | None = None


def accept_hello(hello) -> bool:
    """Take the session terms from hello: True when a manifest may be sent.

    False means exit without answering: hello offered no version this provider
    speaks (there is no agreed version to speak an error in), or it did not
    state the line limit every line it prints must fit.
    """
    global MAX_LINE_BYTES
    if not isinstance(hello, dict) or hello.get("type") != "hello":
        return False
    offered, limits = hello.get("protocol"), hello.get("limits")
    limit = limits.get("max_line_bytes") if isinstance(limits, dict) else None
    if not isinstance(offered, list) or PROTOCOL not in offered:
        return False
    if type(limit) is not int or limit < 1:
        return False
    MAX_LINE_BYTES = limit
    return True


def send(message: dict) -> None:
    line = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if MAX_LINE_BYTES is not None and len(line) > MAX_LINE_BYTES:
        # Never print a line longer than max_line_bytes from hello. An answer
        # that would not fit becomes a short error under the same id, keeping
        # an error's own code; a line with no id to answer under, such as the
        # manifest, is not sent at all and the session ends without answering.
        ident = message.get("id")
        if not isinstance(ident, str) or not ident:
            raise SystemExit(0)
        code = message.get("code") if message.get("type") == "error" else "internal"
        if code not in ("invalid-request", "unsupported", "unavailable", "internal"):
            code = "internal"
        line = json.dumps({"type": "error", "id": ident, "code": code,
                           "detail": "the answer exceeds max_line_bytes"},
                          ensure_ascii=False).encode("utf-8")
        if len(line) > MAX_LINE_BYTES:
            line = json.dumps({"type": "error", "id": ident, "code": code},
                              ensure_ascii=False).encode("utf-8")
        if len(line) > MAX_LINE_BYTES:
            raise SystemExit(0)
    sys.stdout.buffer.write(line + b"\n")
    sys.stdout.buffer.flush()


def read():
    line = sys.stdin.buffer.readline()
    return json.loads(line.decode("utf-8")) if line else None


def in_order(paths) -> list[str]:
    """Sorted as the protocol sorts names, by UTF-16 code units. Python itself sorts by code point, and a kernel refuses that where the two differ."""
    return sorted(paths, key=lambda path: path.encode("utf-16-be"))


def enumerate_obligations(body: dict) -> dict:
    obligations, rejected = [], []
    folders = sorted({str(pathlib.PurePosixPath(f["path"]).parent) for f in body["files"] if f["path"].endswith("expected.json")})
    for folder in folders:
        spec = json.loads(pathlib.Path(folder, "expected.json").read_text(encoding="utf-8"))
        modules = in_order(f["path"] for f in body["files"] if f["path"].startswith(folder + "/") and f["path"].endswith(".tla"))
        # An unreach_ configuration is a planted defect of a reachability case: a variant in which
        # the behaviour that case shows can no longer happen, so it must show no violation. It is
        # never a design.
        def unreachable(case):
            return case["config"].startswith("unreach_")

        # A planted defect whose name says nothing says it with "planted": true, so it is refused like any
        # other when the design it breaks no longer checks its property (issue 425).
        def planted(case):
            return case["config"].startswith("mutant_") or unreachable(case) or "planted" in case
        designs = [c for c in spec["cases"] if c["expect"] == "no-violation" and not unreachable(c) and "planted" not in c]
        reaches = [c for c in spec["cases"] if c["config"].startswith("reach_") and c["expect"] == "violation"]
        for case in spec["cases"]:
            config = f"{folder}/{case['config']}"
            short = pathlib.PurePosixPath(folder).name
            if "planted" in case and (case["planted"] is not True or (case["expect"] == "no-violation" and not unreachable(case))):
                rejected.append({"name": f"{short}/{case['config'][:-4]}", "code": "planted-not-understood",
                                 "detail": "\"planted\" may only be true, on a case that must show a violation or an unreach_ case"})
                continue
            if "for" in case and not (case["config"].startswith("mutant_") or unreachable(case)):
                rejected.append({"name": f"{short}/{case['config'][:-4]}", "code": "for-not-followed",
                                 "detail": "\"for\" names the check of a mutant_ or unreach_ case; on any other case it would be ignored"})
                continue
            if unreachable(case) and case["expect"] != "no-violation":
                rejected.append({"name": f"{short}/{case['config'][:-4]}", "code": "defect-that-removes-nothing",
                                 "detail": "a planted defect of a reachability case must show no violation"})
                continue
            if unreachable(case):
                found = [c for c in reaches if c.get("of") == case.get("of")]
                if not found:
                    rejected.append({"name": f"{short}/{case['config'][:-4]}", "code": "defect-of-nothing",
                                     "detail": "no reachability case shows the behaviour this planted defect must remove"})
                    continue
            # A configuration that must show a violation is one of two things. If the property it
            # breaks is one a design configuration checks, it is a planted defect of that design.
            # Otherwise it shows that something can happen (a state can be reached, an assumption
            # is needed), and what holds is that it can.
            guards = found if unreachable(case) else [
                d for d in designs if case.get("of") in pathlib.Path(folder, d["config"]).read_text(encoding="utf-8").split()]
            if planted(case) and not guards:
                rejected.append({"name": f"{short}/{case['config'][:-4]}", "code": "defect-of-nothing",
                                 "detail": "no design configuration checks the property this planted defect must break"})
                continue
            # A planted defect may name the check it is for (decision 0059): one of the checks it could
            # be of without the name, in this model. Without it, it is of the first in order (decision 0056).
            if "for" in case:
                guards = [g for g in guards if g["config"][:-4] == case["for"]]
                if not guards:
                    rejected.append({"name": f"{short}/{case['config'][:-4]}", "code": "defect-of-nothing",
                                     "detail": f"the check it names, {case['for']!r}, is not one in this model that this planted defect could be of"})
                    continue
            # What a model shows holds for the model and says nothing about code (decision 0099).
            item = {"name": f"{short}/{case['config'][:-4]}", "kind": "specification",
                    "specified_by": modules, "targets": [config],
                    "expect": "violated" if guards and (case["expect"] != "no-violation" or unreachable(case)) else "holds",
                    "config": {"root": case.get("model", spec["model"]), "config": case["config"], "folder": folder,
                               "arguments": spec["arguments"], "model": spec["model"],
                               "case": {k: case[k] for k in ("config", "expect", "expect_exit", "of") if k in case}}}
            # What a check of it may read: every file in the model's folder but the expectations.
            item["inputs"] = in_order(f["path"] for f in body["files"] if f["path"].startswith(folder + "/") and not f["path"].endswith(".json"))
            if item["expect"] == "violated":
                item["defect_of"] = f"{short}/{guards[0]['config'][:-4]}"
            obligations.append(item)
    return {"obligations": obligations, "rejected": rejected}


def describe_run(body: dict) -> dict:
    config = body["obligation"]["config"]
    if not {"java", "tla2tools"} <= {tool["name"] for tool in body["tools"]}:
        # No run would help. The check is asked again once the site has both, each in a version that was not ruled out.
        return {"final": {"verdict": "unsupported", "reason": "tool-not-given"}}
    args = [config["root"] if a == config["model"] else a.replace("<config>", config["config"]) for a in config["arguments"]]
    return {"next": {"program": {"tool": "java", "path": "bin/java"},
                     "args": ["-cp", "${tool:tla2tools}/tla2tools.jar", "tlc2.TLC"] + args,
                     "inputs": [f for f in body["inputs"] if f["path"].startswith(config["folder"] + "/")],
                     "outputs": [], "limits": {"wall_ms": 1800000, "output_bytes": 33554432},
                     "platform": body["platform"], "cwd": config["folder"],
                     # Only the tools this run uses: a site may pin others, which this run neither needs nor runs.
                     "tools": [{"name": t["name"], "digest": t["digest"]} for t in body["tools"] if t["name"] in ("java", "tla2tools")]}}


def interpret(obligation: dict, report: dict) -> dict:
    text = pathlib.Path(report["captured_output"]["path"]).read_text(encoding="utf-8", errors="replace")
    status = report.get("exit_status")
    seen = judge(obligation["config"]["case"], status if isinstance(status, int) else None, text)
    summary = {"exit_status": status if isinstance(status, int) else -1}
    if seen["match"]:
        # For a planted defect this means the violation it must show was found.
        return {"final": {"verdict": "passed", "strength": STRENGTH, "reach": reach(seen, text), "summary": summary}}
    if seen["outcome"] in ("did-not-complete", "did-not-run"):
        return {"final": {"verdict": "error", "reason": "did-not-complete"}}
    # The run completed and showed something other than what the obligation expects.
    summary["showed"] = seen["outcome"]
    return {"final": {"verdict": "failed", "strength": STRENGTH, "reach": reach(seen, text), "summary": summary}}


def main() -> int:
    hello = read()
    if not hello:
        return 1
    if not accept_hello(hello):
        return 0  # no version in common, or no line limit stated: exit without answering
    send({"type": "manifest", "echo": hello.get("echo", ""), "manifest": {
        "protocol": PROTOCOL, "name": NAME, "version": VERSION,
        "capabilities": [{"capability": "obligation.enumerate", "determinism": "deterministic"},
                         {"capability": "obligation.check", "determinism": "deterministic", "strength": STRENGTH}],
        "tools": [{"name": "tla2tools", "constraint": "=1.7.4"}, {"name": "java", "constraint": ">=17"}],
        "trusted_base": ["the model checker explores every state within the bounds of the configuration",
                         "the Java runtime under it runs it correctly"]}})
    started: dict[str, dict] = {}
    while True:
        message = read()
        if message is None or message.get("type") == "shutdown":
            return 0
        body, capability = message.get("body", {}), message.get("capability")
        try:
            if capability == "obligation.enumerate":
                answer = enumerate_obligations(body)
            elif capability == "obligation.check" and body.get("op") == "start":
                started[message["id"]] = body["obligation"]
                answer = describe_run(body)
            elif capability == "obligation.check" and body.get("op") == "run.result":
                answer = interpret(started[body["check"]], body["report"])
            else:
                send({"type": "error", "id": message.get("id"), "code": "unsupported", "detail": "not something this provider does"})
                continue
        except (KeyError, OSError, ValueError) as err:
            send({"type": "error", "id": message.get("id"), "code": "invalid-request", "detail": f"{type(err).__name__}: {err}"})
            continue
        send({"type": "result", "id": message["id"], "capability": capability, "body": answer})


if __name__ == "__main__":
    sys.exit(main())
