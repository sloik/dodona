"""Judge the native model workflow's ledger and captured output before keeping them.

    python .github/site/model_results.py RUN.json STATUS.json TRANSCRIPT.json [--report PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "providers" / "tlc")]
import canonical  # noqa: E402
import host  # noqa: E402
from check_models import state_counts  # noqa: E402
from intents import Unreadable, read as read_intent  # noqa: E402
from judge import judge  # noqa: E402
from model_request import git, policy_at, policy_source  # noqa: E402
from run_run_cases import status_part  # noqa: E402
from trace_counts import shown_for_models  # noqa: E402


# The checker's first line ends in `(Linux 6.8.0 aarch64, ...`: the system, its version and the architecture of the machine, in Java's words.
MACHINE = re.compile(r"^Running [^\n]*\(([^(),\n]+) \S+ (\S+), ", re.MULTILINE)


def machine_of(output: str) -> str | None:
    """The machine that the checker itself says it runs on, as evidence names a platform; None if it names none or more than one."""
    said = set(MACHINE.findall(output))
    if len(said) != 1:
        return None
    (system, arch), = said
    system = {"Mac OS X": "macos"}.get(system, "windows" if system.startswith("Windows") else system.lower())
    return f"{system}/{'x86_64' if arch == 'amd64' else arch}"


def expected_cases(root: pathlib.Path) -> dict:
    cases = {}
    for index in sorted(root.glob("spec/*/expected.json")):
        spec = json.loads(index.read_text(encoding="utf-8"))
        cwd = index.parent.relative_to(root).as_posix()
        inputs = [host.file_ref(file, root) for file in sorted(index.parent.iterdir())
                  if file.suffix in (".tla", ".cfg") and file.is_file()]
        identities = {item["path"]: item["identity"] for item in inputs}
        for case in spec["cases"]:
            name = f"{index.parent.name}/{case['config'].removesuffix('.cfg')}"
            if name in cases:
                raise ValueError(f"the protected model inventory names {name} twice")
            model = case.get("model", spec["model"])
            args = [model if arg == spec["model"] else arg.replace("<config>", case["config"]) for arg in spec["arguments"]]
            cases[name] = (case, cwd, model, args, identities)
    return cases


def transcript_cases(events: list) -> dict:
    """Pair each model check's start, description and single terminal report."""
    started, described, reported = {}, {}, {}
    seen_names = set()
    for entry in events:
        message = entry["message"]
        if message.get("capability") != "obligation.check" or "body" not in message:
            continue
        body = message["body"]
        if entry["to"] == "provider" and message["type"] == "request":
            if body["op"] == "start":
                identifier, obligation = message["id"], body["obligation"]
                if identifier in started or obligation["name"] in seen_names or obligation["binding"] != "kernel-models":
                    raise ValueError("the transcript names a duplicate or a foreign model check")
                started[identifier] = body
                seen_names.add(obligation["name"])
            elif body["op"] == "run.result":
                identifier = body["check"]
                if identifier not in described or identifier in reported or type(body["run"]) is not int or body["run"] != 1:
                    raise ValueError("the transcript has a report outside its single named model run")
                reported[identifier] = body["report"]
        elif entry["to"] == "kernel" and message["type"] == "result" and "next" in body:
            identifier = message["id"]
            if identifier not in started or identifier in described:
                raise ValueError("the transcript has a duplicate or unmatched model run description")
            described[identifier] = body["next"]
    if started.keys() != described.keys() or started.keys() != reported.keys():
        raise ValueError("the transcript lacks a description or terminal report for a started check")
    return {body["obligation"]["name"]: (body, described[key], reported[key]) for key, body in started.items()}


def judged_case(root: pathlib.Path, name: str, expected: tuple, sent: tuple, pinned: list) -> dict:
    case, cwd, model, args, identities = expected
    start, description, report = sent
    args = ["-cp", "${tool:tla2tools}/tla2tools.jar", "tlc2.TLC", *args]
    required_paths = {f"{cwd}/{model}", f"{cwd}/{case['config']}"}
    if (description["program"] != {"tool": "java", "path": "bin/java"} or description["cwd"] != cwd or description["args"] != args
            or description["tools"] != pinned or description["platform"] != host.PLATFORM
            or description["inputs"] != start["inputs"] or not required_paths <= identities.keys()):
        raise ValueError(f"{name} has a description other than its protected model case")
    inputs = {item["path"]: item["identity"] for item in start["inputs"]}
    if inputs != identities or len(start["inputs"]) != len(identities):
        raise ValueError(f"{name} did not run on the protected model inputs")
    if (report["end"] != "exited" or type(report.get("exit_status")) is not int
            or report["platform"] != host.PLATFORM or report["tools_ran"] != pinned):
        raise ValueError(f"{name} has no finished report with the pinned tools and platform")
    check = canonical.identity({key: start[key] for key in ("obligation", "inputs")})
    key = host.run_key(check, 1, description).removeprefix("sha256:")[:16]
    capture = report["captured_output"]
    path = f"out/kernel-runs/r1-{key}.txt"
    if report["handle"] != f"runs/r1-{key}" or capture["path"] != path:
        raise ValueError(f"{name} has a capture from a different run key")
    file = root / path
    if file.resolve() != file or not file.is_file():
        raise ValueError(f"{name} has no regular raw output at its run key")
    data = file.read_bytes()
    if capture["identity"] != "sha256:" + hashlib.sha256(data).hexdigest():
        raise ValueError(f"{name} has a raw output digest mismatch")
    output = data.decode("utf-8", errors="replace")
    verdict = judge(case, report["exit_status"], output)
    if not verdict["match"]:
        raise ValueError(f"{name} differs from its expected model outcome: {verdict['outcome']}")
    # A report that repeats the site's platform is always right by itself. The checker's own word isn't made by any of our code (issue 544).
    ran_on, reported = machine_of(output), host.named(report["platform"])
    if ran_on is None:
        raise ValueError(f"the output of {name} does not say where it ran")
    if ran_on != reported:
        raise ValueError(f"{name} ran on {ran_on}, and its report says {reported}")
    return {**verdict, "name": name, "states": state_counts(output), "capture": capture}


def native_counts_match(actual: dict, expected: dict) -> bool:
    """A retained report may predate the optional scheduling counter."""
    if not isinstance(actual, dict):
        return False
    if "known_unsupported" in actual:
        expected = dict(expected, known_unsupported=0)
    return actual == expected and all(type(value) is int for value in actual.values())


def protected_intent_documents(root: pathlib.Path, commit: str, *, git_root: pathlib.Path | None = None) -> dict[str, str]:
    checkout = root if git_root is None else git_root
    tree = git("ls-tree", "-r", "-z", "--full-tree", commit, "--", "intents/", root=checkout)
    tracked = {}
    for entry in tree.decode("utf-8").split("\0"):
        if not entry:
            continue
        metadata, name = entry.split("\t", 1)
        path = pathlib.PurePosixPath(name)
        if path.parent == pathlib.PurePosixPath("intents") and path.match("[0-9]*.md"):
            mode, kind, oid = metadata.split()
            if kind != "blob" or mode not in ("100644", "100755"):
                raise ValueError(f"{name} is not a regular protected intent file")
            tracked[name] = oid
    actual = {path.relative_to(root).as_posix(): path for path in root.glob("intents/[0-9]*.md")}
    if not tracked or actual.keys() != tracked.keys():
        raise ValueError("the checkout differs from the protected intent paths")
    documents = {}
    for name, oid in tracked.items():
        path = actual[name]
        raw = git("cat-file", "blob", oid, root=checkout)
        if path.resolve() != root.resolve() / name or path.is_symlink() or not path.is_file() or path.read_bytes() != raw:
            raise ValueError(f"{name} differs from the protected checkout")
        fields, _, words = read_intent(path)
        if words != raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"):
            raise ValueError(f"{name} changed while reading the protected checkout")
        identifier = fields["id"].strip('"')
        if identifier in documents:
            raise ValueError("the protected intent inventory has duplicate ids")
        documents[identifier] = words
    return documents


def require_intent_report(status: dict, documents: dict[str, str]) -> None:
    if (status["report"]["intents"].keys() != documents.keys()
            or status["coverage"]["intents"].keys() != documents.keys()):
        raise ValueError("the native status differs from the protected intent inventory")
    judged = {name: intent["words"] for name, intent in status["judged"]["intents"].items()}
    if judged != documents:
        raise ValueError("the native status differs from the protected intent words")


def require_policy_report(status: dict, source: str, identity: str) -> None:
    if status["policy_source"] != source:
        raise ValueError("the native status does not name the protected policy")
    expected = {"judged_identity": identity, "reference_identity": identity, "comparison": "same"}
    if status.get("policy_comparison") != expected:
        raise ValueError("the native status lacks the exact protected policy comparison")



def require_trace_model_criterion(root: pathlib.Path, status: dict) -> None:
    """Count only the complete set of current evidence for the authored model criterion."""
    _, criteria, _ = read_intent(root / "intents/0006-intent-to-delivery-is-traceable.md")
    criterion, = [item for item in criteria if item["id"] == "1"]
    expected = criterion.get("checks", [])
    judged = status["judged"]["intents"]["0006"]["criteria"]["1"]
    if not expected or judged["checked_by"] != expected:
        raise ValueError("the native intent 0006 model criterion does not link every authored case")
    # Decision 0099: what the report shows for it rests on this declaration and on the kind of each case.
    if sorted(judged.get("not_applicable", [])) != sorted(criterion.get("not_applicable", [])):
        raise ValueError("the native intent 0006 model criterion declares something else than its author wrote")
    looked_at = status["judged"]["obligations"]
    if any(looked_at.get(name, {}).get("preimage", {}).get("kind") != "specification" for name in expected):
        raise ValueError("a linked intent 0006 model case does not say that it judged a specification")
    report = status["report"]
    obligations = report["obligations"]
    if any(obligations.get(name, {}).get("status") != "passed" for name in expected):
        raise ValueError("a linked intent 0006 model case has no current passing result")
    shown = shown_for_models(report["intents"]["0006"], "1")
    if shown is None or report["intents"]["0006"]["criterion_levels"]["1"] != shown:
        raise ValueError("the intent 0006 model criterion did not earn bounded assurance for its models, or the report shows another level "
                         "for it than the owner's confirmation gives it (decision 0099)")


def verify(root: pathlib.Path, run: dict, status: dict, events: list, *,
           expected_policy_source: str, expected_policy_identity: str, commit: str) -> dict:
    root = root.resolve()
    cases = expected_cases(root)
    if "refused" in run or "refused" in status or status_part(run) != status:
        raise ValueError("the independent status disagrees with the native run")
    require_policy_report(status, expected_policy_source, expected_policy_identity)
    require_intent_report(status, protected_intent_documents(root, commit))
    obligations = status["report"]["obligations"]
    if not cases or obligations.keys() != cases.keys():
        raise ValueError("the native status differs from the protected model inventory")
    if status["ledger"]["torn"] is not False:
        raise ValueError("the model ledger is torn")
    if status["not_checkable"] or any(item["status"] != "passed" for item in obligations.values()):
        raise ValueError("a protected model obligation has no current passing result")
    sent = transcript_cases(events)
    if not sent.keys() <= cases.keys():
        raise ValueError("the native transcript ran a case outside the protected model inventory")
    fresh, reused = len(sent), len(cases) - len(sent)
    expected_counts = {"obligations": len(cases), "checked": fresh, "passed": fresh, "reused": reused,
                       **dict.fromkeys(("failed", "error", "unavailable", "unsupported", "refused", "not_checkable"), 0)}
    if not native_counts_match(run["counts"], expected_counts):
        raise ValueError("native run counts disagree with the protected inventory and transcript")
    pinned = [{k: tool[k] for k in ("name", "digest")} for tool in host.lock_tools()[0] if tool["name"] in ("java", "tla2tools")]
    results = [judged_case(root, name, cases[name], rows, pinned) for name, rows in sent.items()]
    return {"summary": {"cases": fresh, "matched": len(results), "reused": reused, "all_matched": True}, "cases": results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("run", "status", "transcript"):
        parser.add_argument(name, type=pathlib.Path)
    parser.add_argument("--report", type=pathlib.Path)
    args = parser.parse_args()
    try:
        run, status, transcript = [json.loads(path.read_text(encoding="utf-8")) for path in (args.run, args.status, args.transcript)]
        commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
        policy = policy_at(commit)
        verified = verify(ROOT, run, status, transcript, expected_policy_source=policy_source(policy),
                          expected_policy_identity=canonical.identity(policy["policy"]), commit=commit)
        require_trace_model_criterion(ROOT, status)
        if args.report:
            args.report.write_text(json.dumps(verified, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError, AttributeError, KeyError, Unreadable, subprocess.CalledProcessError) as err:
        print(f"model result refused: {err}", file=sys.stderr)
        return 1
    print(json.dumps(verified["summary"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
