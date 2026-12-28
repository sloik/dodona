"""A provider that answers from a file, for the project status cases (decision 0034).

    python conformance/project/fixture_provider.py ANSWERS.json RECORD.jsonl

ANSWERS.json holds `manifest` (the manifest to send; its echo is copied from hello unless
`wrong_echo` is true), `manifest_later` (fields that the manifest has instead when the provider was started before), `beside` (fields put
beside `manifest` or, by capability, beside the `body` of an answer), `checks` (for obligation.check and conformance.check, per obligation: `verdict`, `runs`, `by_exit` (passed when
the report's exit status is 0, failed otherwise), `strength_rank`, `no_tools_in_run`, `late_ms`, `edit_input` (a file changed while the check runs), `final_at_start`, `ends_at_start` (this verdict, with the plan's `reason`, and its `reach` and `trusted_base` where it has them, as the first answer),
`strength_class`, `tool_digest`, `missing_input` (true for the files in `targets`, or the name of another list whose files each run leaves out), `outputs`, `neither_or_both`, `declares_inputs` (the first answer carries `declared`),
`more_in_run`, `more_in_final`, `more_beside_final` (fields put into each run's description, into the final, and beside it), `break_at_result` (a name in BROKEN: the answer to a run's
report breaks the session that way after any configured `late_ms`), `bad_input_identity`, `extra_input`, `run_platform`, `wall_ms`, `wrong_id_at_result`,
`reach` and `trusted_base` (what the final gives as each)),
and, as before, 
`wrong_echo` is true) and, for each capability, the body to answer with; under `raw`, for a
capability, a line to send as it is instead, with %ID% replaced by the request's id; `delay_ms`, a
wait before each answer, during which the provider answers the judge's probe for providers left running (`wait`); and `long_line`, an answer longer than any line limit a host sets. Every message the host
sends is appended to RECORD.jsonl, so the judge can see what it was asked. A capability with no
answer gets an `error`.
"""
from __future__ import annotations

import json
import os
import sys
import time


STARTED: dict = {}  # check request id -> (obligation name, start body, runs so far)


def delay_result(plan: dict) -> None:
    if plan.get("late_ms"):
        time.sleep(plan["late_ms"] / 1000)


def check_answer(script: dict, body: dict) -> dict:
    """Take a check as the case scripts it: `script[name]` is `{"verdict", "runs"}` (one run by default). Each run is
    described from what the start request gave: the checker tool, every input, the check's platform."""
    if body.get("op") == "start":
        name = body["obligation"]["name"]
        edit = script.get(name, {}).get("edit_input_on_retry_start")
        if edit is not None and any(prior[0] == name for prior in STARTED.values()):
            with open(edit, "a", encoding="utf-8") as target:
                target.write("changed before another retry started\n")
        STARTED[CURRENT_ID[0]] = [name, body, 0]
        if script.get(name, {}).get("final_at_start"):
            return {"final": {"verdict": "passed", "strength": {"class": "c", "rank": "bounded"}}}  # no run behind it
        if script.get(name, {}).get("ends_at_start"):
            plan = script[name]
            return {"final": {"verdict": plan["ends_at_start"], "reason": plan["reason"], **{field: plan[field] for field in ("reach", "trusted_base") if field in plan}}}
        if script.get(name, {}).get("declares_inputs"):
            # A further input named in the first answer: not built, so a host refuses the answer (issue 225).
            return {"next": describe(script, body), "declared": body["inputs"][:1]}
        return {"next": describe(script, body)}
    name, start, done = STARTED[body["check"]]
    STARTED[body["check"]][2] = done + 1
    plan = script.get(name, {})
    if plan.get("edit_input"):
        with open(plan["edit_input"], "a", encoding="utf-8") as f:  # the provider runs in the project root
            f.write("changed while it was checked\n")
    delay_result(plan)
    if plan.get("neither_or_both"):
        # After a run, so that only the neither-or-both rule refuses it (a final at the start is refused anyway).
        return {"next": describe(script, start), "final": {"verdict": "passed", "strength": {"class": "c", "rank": "bounded"}}}
    if done + 1 < plan.get("runs", 1):
        return {"next": describe(script, start)}
    verdict = plan.get("verdict", "passed")
    if plan.get("by_exit"):
        verdict = "passed" if body.get("report", {}).get("exit_status") == 0 else "failed"
    final = {"verdict": verdict}
    if verdict in ("passed", "failed"):
        final["strength"] = {"class": plan.get("strength_class", "c"), "rank": plan.get("strength_rank", "bounded")}
    else:
        final["reason"] = plan.get("reason", "as the case scripts it")
    final |= {field: plan[field] for field in ("reach", "trusted_base") if field in plan} | plan.get("more_in_final", {})
    return {"final": final} | plan.get("more_beside_final", {})


DESCRIBED = []  # every run described, written beside the record so a judge can compare what the executor was sent


def describe(script: dict, start: dict) -> dict:
    run = describe_run(script, start)
    DESCRIBED.append(run)
    with open(sys.argv[2].replace(".record.jsonl", ".described.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(run, ensure_ascii=False) + "\n")
    return run


def describe_run(script: dict, start: dict) -> dict:
    tools = [{"name": t["name"], "digest": t["digest"]} for t in start["tools"] if t["name"] == "checker"]
    plan = script.get(start["obligation"]["name"], {})
    if plan.get("no_tools_in_run"):
        tools = []  # the program's tool is not in the run's own tools: host rule 4
    if plan.get("tool_digest"):
        tools = [dict(t, digest="sha256:" + "0" * 64) for t in tools]  # not the digest the start gave
    inputs = [dict(i) for i in start["inputs"]]
    if plan.get("bad_input_identity"):
        inputs[0]["identity"] = "sha256:" + "1" * 64  # not the identity the start gave
    if plan.get("missing_input"):
        role = "targets" if plan["missing_input"] is True else plan["missing_input"]
        inputs = [i for i in inputs if i["path"] not in start["obligation"].get(role, [])]  # a file the obligation names, left out
    if plan.get("extra_input"):
        inputs.append({"path": "m/zz.txt", "identity": "sha256:" + "2" * 64})  # a file the start did not give
    platform = dict(start["platform"], os="other") if plan.get("run_platform") else start["platform"]
    return {"program": {"tool": "checker", "path": "bin/check"}, "args": [], "inputs": inputs,
            "outputs": plan.get("outputs", []),
            "tools": tools, "platform": platform, "limits": {"wall_ms": plan.get("wall_ms", 10000)}} | plan.get("more_in_run", {})


def wait(ms: int, record: str) -> None:
    """Sleep `ms` before answering, looking every 50 ms at three files beside RECORD, so that the judge can tell a
    provider still waiting when its host returned (issue 200): RECORD.probe, once the judge has made it, is answered by
    RECORD.alive-PID; RECORD.stop ends the wait, and the provider, after RECORD.stopped-PID is made. A provider that
    was ended while it waited makes neither."""
    pid = os.getpid()
    ends = time.monotonic() + ms / 1000
    acknowledged = False
    while time.monotonic() < ends:
        if not acknowledged and os.path.exists(record + ".probe"):
            mark(f"{record}.alive-{pid}")
            acknowledged = True
        if os.path.exists(record + ".stop"):
            mark(f"{record}.stopped-{pid}")
            sys.exit(0)
        time.sleep(min(0.05, max(0.0, ends - time.monotonic())))


def mark(path: str) -> None:
    """Creates `path` if it is not there; never writes over a file that is."""
    try:
        with open(path, "x", encoding="utf-8") as made:
            made.write(str(os.getpid()))
    except FileExistsError:
        pass


CURRENT_ID = [None]
# The answer to a run's report that breaks the session in each way a host must refuse it, by reason.
_OK = b'{"type": "result", "id": "%ID%", "capability": "obligation.check", "body": {"final": {"verdict": "error", "reason": "x"}}}'
BROKEN = {
    "framing": _OK + b"\r",
    "too-long": b'{"type": "result", "id": "%ID%", "capability": "obligation.check", "body": {"x": "' + b"a" * 1100000 + b'"}}',
    "encoding": b'{"type": "result", "id": "%ID%", "capability": "obligation.check", "body": {"x": "\xff"}}',
    "malformed": b"[1]",
    "not-an-integer": b'{"type": "result", "id": "%ID%", "capability": "obligation.check", "body": {"x": 1.5}}',
    "duplicate-key": b'{"type": "result", "type": "result", "id": "%ID%", "capability": "obligation.check", "body": {}}',
    "too-deep": b'{"type": "result", "id": "%ID%", "capability": "obligation.check", "body": {"x": ' + b"[" * 70 + b"]" * 70 + b"}}",
    "wrong-capability": b'{"type": "result", "id": "%ID%", "capability": "obligation.enumerate", "body": {}}',
    "unexpected": b'{"type": "progress", "id": "%ID%", "capability": "obligation.check", "body": {}}',
    "provider-error": b'{"type": "error", "id": "%ID%", "code": "internal", "detail": "x"}',
    # `wrong-capability` once more, each of the two capabilities of a check in the other's place (decision 0100).
    "answered-as-a-check": _OK,
    "answered-as-a-comparison": _OK.replace(b"obligation.check", b"conformance.check"),
}


def main() -> int:
    answers = json.loads(open(sys.argv[1], encoding="utf-8").read())
    record, beside = open(sys.argv[2], "a", encoding="utf-8"), answers.get("beside", {})
    if record.tell():  # an earlier session was recorded here
        answers["manifest"] |= answers.get("manifest_later", {})

    def send(message: dict) -> None:
        sys.stdout.buffer.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()

    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return 0
        message = json.loads(line.decode("utf-8"))
        record.write(json.dumps(message, ensure_ascii=False) + "\n")
        record.flush()
        kind = message.get("type")
        if kind == "hello":
            echo = "not what was sent" if answers.get("wrong_echo") else message.get("echo", "")
            send({"type": "manifest", "echo": echo, "manifest": answers["manifest"], **beside.get("manifest", {})})
        elif kind == "shutdown":
            return 0
        elif kind == "request":
            CURRENT_ID[0] = message.get("id")
            capability = message.get("capability")
            if answers.get("delay_ms"):
                wait(answers["delay_ms"], sys.argv[2])
            raw = answers.get("raw", {}).get(capability)
            if raw is not None:
                # Bytes as the case writes them, with the request's id put in: for answers no JSON writer makes.
                sys.stdout.buffer.write(raw.replace("%ID%", str(message["id"])).encode("utf-8") + b"\n")
                sys.stdout.buffer.flush()
            elif answers.get("long_line"):
                body = {"intents": [], "rejected": [], "x": "a" * 1100000}
                send({"type": "result", "id": message["id"], "capability": capability, "body": body})
            elif capability in ("obligation.check", "conformance.check") and "checks" in answers:
                request = message["body"]
                name = STARTED.get(request.get("check"), [request.get("obligation", {}).get("name")])[0]
                plan = answers["checks"].get(name, {})
                run_result = request.get("op") == "run.result"
                broken = plan.get("break_at_result")
                if broken and run_result:
                    delay_result(plan)
                    if broken == "closed":
                        return 0  # the provider exits instead of answering
                    sys.stdout.buffer.write(BROKEN[broken].replace(b"%ID%", str(message["id"]).encode("ascii")) + b"\n")
                    sys.stdout.buffer.flush()
                    continue
                body = check_answer(answers["checks"], request)
                wrong = plan.get("wrong_id_at_result") and run_result
                send({"type": "result", "id": str(message["id"]) + "x" if wrong else message["id"], "capability": capability, "body": body})
            elif capability in answers:
                send({"type": "result", "id": message["id"], "capability": capability, "body": answers[capability], **beside.get(capability, {})})
            else:
                send({"type": "error", "id": message["id"], "code": "unsupported", "detail": "no answer in this case"})


if __name__ == "__main__":
    sys.exit(main())
