"""Judge a command that runs a project's checks and reports its status (decision 0034).

    python tools/run_run_cases.py --kernel KERNEL... --status "STATUS COMMAND" [--jobs N] [--record-schema-check] [--output-reader PATH] -- RUN COMMAND...
    python tools/run_run_cases.py --run-receipts [--only] --kernel CMD... -- CMD... run

Each case in conformance/project/run-cases.json is a small project, set up afresh, with a provider that enumerates
and takes checks as the case scripts them (conformance/project/fixture_provider.py) and an executor that answers
batches as the case scripts them (conformance/project/fake_batch_executor.py). The command under judgement and the
reference, tools/project_run.py, run on their own copies. Most of what is judged does not come from the reference:

- a refusal must be the one the case names;
- the batches the executor was sent, the verdicts appended to the ledger, the counts and the statuses the case
  writes by hand must hold;
- the counts must add up: reused and checked to the obligations, the verdicts and refusals to checked;
- the report, but for what only a run says, must equal what the STATUS command reports on the same project straight after;
- run a second time, the command must send the executor nothing and check nothing;
- what only a run says, its counts and the checks without an answer, must hold in every run of a case;
- what it judged, the ledger it wrote and what it asked its providers must equal the reference's;
- the report must be what KERNEL's `scenario` command gives for what it judged (KERNEL other than the one judged).

Cases that produce directories require --output-reader to name the built backend.
With --record-schema-check, evidence newly appended to the ledger also has to match the native record schema.
With --only the cases that a JSON list on standard input names are judged and no others, and the exit status is
never 0 (tools/run_kit.py says why).
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import concurrent.futures
import copy
import json
import os
import pathlib
import shlex
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import ledger  # noqa: E402
import run_kit  # noqa: E402
import run_status_cases as rsc  # noqa: E402
from run_check_cases import ASKED_UNDER  # noqa: E402
from run_status_cases import Skip, Unfinished, same  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
CASES = ROOT / "conformance" / "project" / "run-cases.json"
EXECUTOR = ROOT / "conformance" / "project" / "fake_batch_executor.py"
REFERENCE = [sys.executable, str(ROOT / "tools" / "project_run.py")]
REFERENCE_STATUS = [sys.executable, str(ROOT / "tools" / "project_status.py")]
TIMEOUT = 300
COMPARED = ("judged", "coverage", "ledger", "not_served", "not_checkable", "not_checkable_why", "not_matched", "not_given", "trusted_base",
            "policy_not_applied", "project_doubts", "touch_collisions", "policy_comparison", "counts", "not_answered")
RUN_KEYS = {"counts", "not_answered"}  # what a run's output has beside the status command's (status_part takes them out)
LATER_RUNS = {"again": "the second run", "settled": "the run after the sample was complete", "edited_run": "the run after the edit"}
WITHOUT_VERDICT = ("error", "unavailable", "unsupported", "refused")
# What a case may expect of a run that reports, beside what a status case may, and of one that is refused.
EXPECTED_OF_A_REPORT = rsc.EXPECTED_OF_A_REPORT | {
    "alternate_executor_batches", "automatic_retry_inputs", "batches", "counts", "no_sample_dispatch", "not_answered", "recorded", "recorded_first",
    "restart_unsupported", "retry", "retry_checked", "retry_project_status", "run_receipts", "sample_results", "sample_slots", "undecided", "undecided_again",
    "undecided_before", "written_kinds"}
EXPECTED_OF_A_REFUSAL = frozenset({"refused", "names", "batches", "corrupt_ledger_bytes", "deadline_phase", "written_kinds"})
PARTS = {**rsc.PARTS, "retry": frozenset({"inputs", "recorded"}), "restart_unsupported": frozenset({"obligation", "input", "content"}),
         "deadline_phase": frozenset({"starts", "result", "batch_runs"})}
COUNT_KEYS = ("obligations", "reused", "known_unsupported", "checked", "passed", "failed", "error", "unavailable", "unsupported", "refused", "not_checkable")


def status_part(answer: dict) -> dict:
    """What a run's answer has in common with the status command's: everything but the fields only a run has."""
    return {key: value for key, value in answer.items() if key not in RUN_KEYS}


def large_directory_report(root: pathlib.Path, count: int) -> dict:
    """Materialize ordinary files and compute the report independently of the reader."""
    stored = "out/retained/large"
    where = root / stored
    where.mkdir(parents=True)
    content = b"fixture output\n"
    digest = "sha256:" + hashlib.sha256(content).hexdigest()
    entries = []
    for number in range(count):
        name = f"{number:06d}-" + "a" * 89
        (where / name).write_bytes(content)
        entries.append({"path": name, "kind": "file", "identity": digest})
    return {"directory": True, "path": "generated", "stored": stored, "entries": entries,
            "identity": canonical.identity({"directory": 1, "entries": entries})}


def set_up(case: dict, site: dict, where: pathlib.Path, *, output_reader: pathlib.Path | None = None) -> tuple[bytes, bytes, pathlib.Path, pathlib.Path]:
    """The project as the status judge sets it up, with the run's ledger and executor added; returns the run's input
    and the status command's input (the same, without them)."""
    preimages = rsc._preimages(case, site) if "$" in json.dumps(case["ledgers"]) + json.dumps(case.get("owner_ledger")) else {}
    stdin, root, aux = rsc.set_up(case, site, where, preimages)
    asked = json.loads(stdin)
    status_input = json.dumps(asked, ensure_ascii=False).encode("utf-8")
    stem = "executor"
    if case.get("executor_routing"):
        (aux / "executor-a.json").write_text("{}", encoding="utf-8")
        stem = "executor-b"
    script, record = aux / f"{stem}.json", aux / f"{stem}.record.jsonl"
    executor = case.get("executor", {})
    if "large_directory" in case:
        fixture = case["large_directory"]
        output = large_directory_report(root, fixture["files"])
        executor = {"outputs_by_input": {fixture["input"]: [output]}}
    script.write_text(json.dumps(executor), encoding="utf-8")
    asked["ledger"] = case.get("run_ledger", "l/run.ledger")
    if asked["ledger"] not in asked["ledgers"] and not case.get("run_ledger_unlisted"):
        asked["ledgers"].append(asked["ledger"])
    asked["executor"] = [sys.executable, str(EXECUTOR), str(script), str(record)]
    if case.get("reader_with_old_id"):
        asked["output_reader"] = [sys.executable, str(EXECUTOR), "--reader-with-old-id", str(script)]
    elif case.get("use_output_reader"):
        if output_reader is None or not output_reader.is_file():
            raise Unfinished("the fixture requires the built directory output reader")
        asked["output_reader"] = [str(output_reader.resolve())]
    for path, value in case.get("run_input_edit", []):
        here = asked
        for key in path[:-1]:
            here = here[key]
        here[path[-1]] = value
    status_input = json.dumps({k: v for k, v in asked.items() if k not in ("ledger", "executor", "output_reader")}, ensure_ascii=False).encode("utf-8")
    return json.dumps(asked, ensure_ascii=False).encode("utf-8"), status_input, root, aux


def recorded_batches(path: pathlib.Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def batches(aux: pathlib.Path) -> list[dict]:
    stem = "executor-b" if (aux / "executor-b.json").is_file() else "executor"
    return recorded_batches(aux / f"{stem}.record.jsonl")


def ledger_entries(root: pathlib.Path, rel: str) -> list | None:
    try:
        return ledger.read(root / rel)["entries"]
    except ledger.Corrupt:
        return None


def recorded(root: pathlib.Path, rel: str) -> dict:
    """The verdicts in the run's ledger, by obligation, as the reference reader reads them."""
    entries = ledger_entries(root, rel)
    if entries is None:
        return {"unreadable": True}
    verdicts = {}
    for entry in entries:
        body = entry["body"]
        if (entry["kind"] == "evidence" and isinstance(body, dict)
                and isinstance(body.get("obligation"), str) and "verdict" in body):
            verdicts[body["obligation"]] = body["verdict"]
    return verdicts


def undecided_added(before: list | None, after: list | None, site: dict) -> list:
    """What a run wrote for the checks that ended without an answer (decision 0080), in the ledger's order:
    [obligation, outcome, reason, by]. An entry of another shape, key, writer or platform is shown whole, so that no
    fixture expects it."""
    fields = {"obligation", "core_key", "preimage", "platform", "writer", "outcome", "reason", "by"}
    written = []
    for entry in (after or [])[len(before or []):]:
        if entry["kind"] != "undecided":
            continue
        body = entry["body"]
        sound = (isinstance(body, dict) and set(body) == fields and canonical.identity(body["preimage"]) == body["core_key"]
                 and body["writer"] == site["writer"] and body["platform"] == f"{site['platform']['os']}/{site['platform']['arch']}")
        written.append([body[field] for field in ("obligation", "outcome", "reason", "by")] if sound else body)
    return written


def evidence_appended(before: list | None, after: list | None) -> list:
    if before is None and after is None:
        return []
    if before is None or after is None or after[:len(before)] != before:
        raise Unfinished("the run's newly appended ledger entries could not be identified")
    return [entry["body"] for entry in after[len(before):] if entry["kind"] == "evidence"]


def normal_transcript(kept) -> list:
    """A transcript with the ids a host chooses taken out, so that two hosts' transcripts can be compared in order."""
    if not isinstance(kept, list):
        return [kept]
    out = []
    for m in kept:
        message = dict(m.get("message", {})) if isinstance(m, dict) and isinstance(m.get("message"), dict) else m
        if isinstance(message, dict):
            message.pop("id", None)
            message.pop("echo", None)
            if isinstance(message.get("body"), dict):
                message["body"] = {k: v for k, v in message["body"].items() if k != "check"}
        out.append([m.get("to") if isinstance(m, dict) else None, message])
    return out


def tree_digest(root: pathlib.Path) -> str:
    """Every file under the project root, by path and bytes: a refused run must leave the project as it was."""
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink()):
        h.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


def provider_records(aux: pathlib.Path) -> list[dict]:
    """Every message the providers were sent, as they recorded them, in no particular order across providers."""
    found = []
    for record in sorted(aux.glob("*.record.jsonl")):
        if record.name == "executor.record.jsonl":
            continue  # the executor's batches, not a provider's messages
        found += [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines() if line.strip()]
    return found


def check_requests(records: list) -> list[dict]:
    """The requests about checks among what the providers were sent, under whichever capability each of them came."""
    return [m for m in records if isinstance(m, dict) and m.get("capability") in ASKED_UNDER.values() and isinstance(m.get("body"), dict)]


def check_starts(aux: pathlib.Path) -> Counter:
    return Counter(message["body"]["obligation"]["name"] for message in check_requests(provider_records(aux)) if message["body"].get("op") == "start")


def capability_problems(got: dict) -> list[str]:
    """A check is asked for under the capability of its kind, from its start to its last report. The scripted provider answers under either."""
    asked = {}
    for message in check_requests(got["provider_records"]):
        body = message["body"]
        if body.get("op") == "start":
            asked[message["id"]] = body["obligation"]
        check = asked.get(message["id"] if body.get("op") == "start" else body.get("check"), {})
        if ASKED_UNDER.get(check.get("kind")) != message["capability"]:
            return [f"{check.get('name')} is of the kind {check.get('kind')}, and the run asked for it under {message['capability']}"]
    return []



def run_case(command: list[str], status: list[str], case: dict, site: dict, role: str,
             capture_evidence: bool = False, *, output_reader: pathlib.Path | None = None) -> dict:
    capture_evidence = capture_evidence or "run_receipts" in case["expect"]
    with tempfile.TemporaryDirectory() as tmp:
        stdin, status_input, root, aux = set_up(case, site, pathlib.Path(tmp), output_reader=output_reader)
        try:
            ledger_rel = json.loads(stdin)["ledger"]
            at_start = ledger_entries(root, ledger_rel)
            prior = at_start if capture_evidence else None
            before = tree_digest(root)
            first = rsc.answer(command, stdin, role, timeout=TIMEOUT)
            expect = case["expect"]
            first_entries = ledger_entries(root, ledger_rel)
            written_kinds = None if first_entries is None else [entry["kind"] for entry in first_entries]
            known_damage = "corrupt_ledger_bytes" in expect and first_entries is None
            if capture_evidence and not known_damage:
                appended = evidence_appended(prior, first_entries)
            else:
                appended = []
            after_first = tree_digest(root)
            first_recorded = recorded(root, ledger_rel) if "recorded_first" in case["expect"] else None
            changed_files = after_first != before
            locks_left = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.lock"))
            sent = batches(aux)
            records_first = provider_records(aux)
            described_first = sorted(json.dumps(json.loads(l), sort_keys=True) for d in sorted(aux.glob("*.described.jsonl"))
                                     for l in d.read_text(encoding="utf-8").splitlines() if l.strip())
            transcript_rel = json.loads(stdin).get("transcript")
            transcript = None
            if transcript_rel:
                try:
                    transcript = json.loads((root / transcript_rel).read_text(encoding="utf-8"))
                except (FileNotFoundError, IsADirectoryError, ValueError):
                    transcript = "unreadable"
            after = again = settled = None
            recovery = {}
            retry = case["expect"].get("retry")
            restart = case["expect"].get("restart_unsupported")
            if "refused" not in first and "refused" not in case["expect"]:
                after = rsc.answer(status, status_input, f"{role}'s status command", timeout=TIMEOUT)
                second = json.loads(stdin)
                second.pop("transcript", None)  # a transcript is written once, to a new file
                if retry is not None:
                    recovery["recorded_before_retry"] = recorded(root, ledger_rel)
                    before_retry = ledger_entries(root, ledger_rel)
                    script = aux / ("executor-b.json" if case.get("executor_routing") else "executor.json")
                    executor = json.loads(script.read_text(encoding="utf-8"))
                    executor.pop("mode")
                    script.write_text(json.dumps(executor), encoding="utf-8")
                same_input = json.dumps(second, ensure_ascii=False).encode("utf-8")
                if restart is not None:
                    before_restart = ledger_entries(root, ledger_rel)
                    starts_before_restart = check_starts(aux)
                again = rsc.answer(command, same_input, f"{role}'s second run", timeout=TIMEOUT)
                recovery["undecided_again"] = undecided_added(first_entries, ledger_entries(root, ledger_rel), site)
                if retry is not None:
                    recovery["recorded_after_retry"] = recorded(root, ledger_rel)
                    recovery["recovered_evidence"] = evidence_appended(before_retry, ledger_entries(root, ledger_rel))
                    recovery["after_retry"] = rsc.answer(status, status_input, f"{role}'s recovered status", timeout=TIMEOUT)
            sent_again = batches(aux)[len(sent):]
            if again is not None and case["expect"].get("retry_project_status") == "passed":
                settled = rsc.answer(command, same_input, f"{role}'s completed sample run", timeout=TIMEOUT)
            sent_settled = batches(aux)[len(sent) + len(sent_again):]
            if restart is not None and again is not None:
                after_restart = ledger_entries(root, ledger_rel)
                starts_after_restart = check_starts(aux)
                (root / restart["input"]).write_bytes(restart["content"].encode("utf-8"))
                edited = rsc.answer(command, same_input, f"{role}'s run after an edit", timeout=TIMEOUT)
                recovery.update(
                    restarted_checks=starts_after_restart - starts_before_restart,
                    restart_kept_ledger=before_restart == after_restart,
                    edited_run=edited,
                    edited_checks=check_starts(aux) - starts_after_restart,
                    edited_batches=batches(aux)[len(sent) + len(sent_again):],
                    edited_ledger=ledger_entries(root, ledger_rel),
                )
            result = {
                "first": first, "sent": sent, "after": after, "again": again,
                "sent_again": sent_again, "recorded": recovery.get("recorded_before_retry", recorded(root, ledger_rel)),
                "settled": settled, "sent_settled": sent_settled,
                "sample_entries": ledger_entries(root, ledger_rel) if "sample_slots" in case["expect"] else [],
                "asked": rsc.requests(aux), **recovery,
                "transcript": transcript, "provider_records": records_first, "changed_files": changed_files,
                "first_recorded": first_recorded, "written_kinds": written_kinds,
                "undecided": undecided_added(at_start, first_entries, site),
                "after_first": after_first, "locks_left": locks_left,
                "described": described_first,
                "ledger_bytes": (root / ledger_rel).read_bytes() if (root / ledger_rel).exists() else b"",
            }
            if case.get("executor_routing"):
                result["alternate_executor_batches"] = len(recorded_batches(aux / "executor-a.record.jsonl"))
            if capture_evidence:
                result["appended_evidence"] = appended
                result["appended_undecided"] = [entry["body"] for entry in (ledger_entries(root, ledger_rel) or [])[len(at_start or []):] if entry["kind"] == "undecided"]
            return result
        finally:
            for rel in list(case.get("unreadable", [])) + list(case.get("unreadable_mode", {})):
                try:
                    os.chmod(root / rel, 0o755)
                except OSError:
                    pass


def described_problems(got: dict) -> list[str]:
    """Every run sent to the executor must be a run its provider described, as described: a command may not change
    a run (its program, arguments, inputs, tools or limits) between the provider and the executor."""
    left = list(got.get("described", []))
    for batch in got["sent"]:
        for item in batch.get("runs", []):
            text = json.dumps(item.get("run"), sort_keys=True)
            if text not in left:
                return [f"run {item.get('number')} sent to the executor is not a run its provider described"]
            left.remove(text)
    return []


def run_key_problems(got: dict, *, allow_retries: bool = False) -> list[str]:
    """Each run in a batch must carry the number and run key the host checks give it, recomputed here from the start
    request its provider received and the description the executor was sent."""
    starts = {}
    for m in check_requests(got["provider_records"]):
        body = m["body"]
        if body.get("op") == "start":
            starts[body["obligation"]["name"]] = canonical.identity({"obligation": body["obligation"], "inputs": body["inputs"]})
    reports = got["first"].get("report", {}).get("intents", {})
    targets = {sample["target"]: name for intent in reports.values() for links in intent.get("varying_samples", {}).values()
               for name, sample in links.items() if sample["target"] is not None}
    numbers: dict = {}
    observed = set()
    for batch in got["sent"]:
        assignments = {targets[booking["target"]]: canonical.identity(booking) for booking in batch.get("observed_assignments", [])
                       if booking["target"] in targets}
        for item in batch.get("runs", []):
            run = item.get("run", {})
            owner = []
            for name, check in starts.items():
                key = canonical.identity({"check": check, "run": item.get("number"), "description": canonical.identity(run)})
                if name in assignments:
                    key = canonical.identity({"assignment": assignments[name], "run_key": key})
                if item.get("run_key") == key:
                    owner.append(name)
            if len(owner) != 1:
                return [f"a run sent to the executor carries a run key no check gives it (run {item.get('number')})"]
            key = item["run_key"]
            if allow_retries and key in observed:
                continue
            observed.add(key)
            numbers[owner[0]] = numbers.get(owner[0], 0) + 1
            if item.get("number") != numbers[owner[0]]:
                return [f"run {item.get('number')} of {owner[0]} is numbered out of order"]
    return []


def directory_frame_problems(case: dict, got: dict) -> list[str]:
    if "large_directory" not in case:
        return []
    frames = [message["body"] for message in got["provider_records"] if message.get("type") == "request"
              and isinstance(message.get("body"), dict) and message["body"].get("op") == "run.result"]
    if case["expect"].get("refused") == "too-long":
        return ["the provider was sent the oversized directory result"] if frames else []
    if len(frames) != 1:
        return ["the provider did not receive exactly one near-limit directory report"]
    outputs = frames[0].get("report", {}).get("outputs", [])
    if len(outputs) != 1 or len(outputs[0].get("entries", [])) != case["large_directory"]["files"]:
        return ["the provider did not receive the complete directory manifest"]
    return []


def run_receipt_problems(got: dict, counts: dict) -> list[str]:
    """Pair the reports a fixture's single provider received with the independently checked batch keys."""
    starts, observed = {}, {}
    batch = [run for group in got["sent"] for run in group.get("runs", [])]
    for message in check_requests(got["provider_records"]):
        body = message["body"]
        if body.get("op") == "start":
            name = body["obligation"]["name"]
            if message["id"] in starts or name in observed:
                return ["run receipt fixtures need a unique start for each check"]
            starts[message["id"]] = (name, canonical.identity({"obligation": body["obligation"], "inputs": body["inputs"]}))
            observed[name] = []
        elif body.get("op") == "run.result":
            if body.get("check") not in starts:
                return ["a forwarded report names no check start"]
            name, check = starts[body["check"]]
            number = body["run"]
            keys = [run["run_key"] for run in batch if run["number"] == number and
                    run["run_key"] == canonical.identity({"check": check, "run": number,
                                                          "description": canonical.identity(run["run"])})]
            if len(keys) != 1:
                return [f"run {number} of {name} has no unique submitted key"]
            report = body["report"]
            receipt = {"number": number, "key": keys[0], "report": canonical.identity(report)}
            if "captured_output" in report:
                receipt["output"] = report["captured_output"]["identity"]
            if type(report.get("exit_status")) is int:
                receipt["exit_status"] = report["exit_status"]
            observed[name].append(receipt)
    if {name: len(runs) for name, runs in observed.items()} != counts:
        return [f"expected these forwarded run counts: {counts}"]
    evidence = got.get("appended_evidence", [])
    recorded = {body["obligation"]: body.get("runs") for body in evidence}
    if len(evidence) != len(recorded) or recorded != observed:
        return ["new evidence does not record the accepted run receipts under the right checks and in order"]
    return []


def recovery_problems(expect: dict, got: dict, obligations: int) -> list[str]:
    """The repaired executor should give new evidence only for the runs that had no result."""
    problems = []
    inputs = {tuple(paths) for paths in expect["inputs"]}
    sent = [run for batch in got["sent"] for run in batch["runs"]]
    pending = [run for run in sent if tuple(item["path"] for item in run["run"]["inputs"]) in inputs]
    retried = [run for batch in got["sent_again"] for run in batch["runs"]]
    count = len(inputs)
    if len(pending) != count or not same(retried, pending):
        problems.append("recovery did not send exactly the original missing run descriptions and keys")
    expected = dict.fromkeys(COUNT_KEYS, 0)
    expected.update(obligations=obligations, reused=obligations - count, checked=count, passed=count)
    again = got["again"]
    if not isinstance(again, dict) or not same(again.get("counts"), expected):
        return problems + ["recovery did not pass every missing check and reuse each completed result"]
    if not same(status_part(again), got["after_retry"]):
        problems.append("recovered status differs from the second run")
    if not same(expect["recorded"], got["recorded_after_retry"]):
        problems.append("the recovered ledger does not record exactly the expected verdicts")
    prior = got.get("recorded_before_retry", {})
    evidence = got["recovered_evidence"]
    new = {item["obligation"]: item["verdict"] for item in evidence}
    wanted = {name: verdict for name, verdict in expect["recorded"].items() if name not in prior}
    keys = [receipt["key"] for item in evidence for receipt in item.get("runs", [])]
    if (len(evidence) != count or new != wanted
            or sorted(keys) != sorted(run["run_key"] for run in pending)):
        problems.append("recovery did not append one receipt for each original missing run")
    return problems


def automatic_retry_problems(expected: list, got: dict) -> list[str]:
    """The repeated dispatches and repeated provider starts must name exactly the expected inputs."""
    inputs = Counter(tuple(paths) for paths in expected)
    seen = set()
    retried = Counter()
    for batch in got["sent"]:
        for run in batch["runs"]:
            key = run["run_key"]
            if key in seen:
                retried[tuple(ref["path"] for ref in run["run"]["inputs"])] += 1
            seen.add(key)
    starts = Counter()
    for message in check_requests(got["provider_records"]):
        if message["body"].get("op") == "start":
            starts[tuple(ref["path"] for ref in message["body"]["inputs"])] += 1
    repeated_starts = Counter({paths: count - 1 for paths, count in starts.items() if count > 1})
    if retried != inputs or repeated_starts != inputs:
        return ["automatic retries did not dispatch exactly the original missing runs and leave terminal checks alone"]
    return []


def unsupported_restart_problems(expect: dict, got: dict) -> list[str]:
    """The same key needs no second start. The edit creates one new key and one new record."""
    problems = []
    again = (got["again"] or {}).get("counts", {})
    if (got.get("restarted_checks") or got["sent_again"] or not got.get("restart_kept_ledger")
            or again.get("known_unsupported") != 1 or again.get("reused") != 1 or again.get("checked") != 0):
        problems.append("the restart did not skip the known unsupported key with zero new starts or ledger records")
    name = expect["obligation"]
    edited = got.get("edited_run", {})
    old_preimage = got["first"]["judged"]["obligations"][name]["preimage"]
    new_preimage = edited.get("judged", {}).get("obligations", {}).get(name, {}).get("preimage")
    new_keys = [entry["body"].get("core_key") for entry in got.get("edited_ledger") or []
                if entry["kind"] == "unsupported" and entry["body"].get("obligation") == name]
    edited_counts = edited.get("counts", {})
    new_runs = [run for batch in got.get("edited_batches", []) for run in batch["runs"]]
    input_identity = "sha256:" + hashlib.sha256(expect["content"].encode("utf-8")).hexdigest()
    edited_input = {"path": expect["input"], "identity": input_identity}
    if (got.get("edited_checks") != {name: 1} or len(new_runs) != 1 or edited_input not in new_runs[0]["run"]["inputs"]
            or edited_counts.get("known_unsupported") != 0 or edited_counts.get("unsupported") != 1
            or edited_counts.get("reused") != 1 or new_preimage is None or same(new_preimage, old_preimage)
            or new_keys != [canonical.identity(old_preimage), canonical.identity(new_preimage)]):
        problems.append("an input edit did not dispatch the obligation under its new key and write a fresh unsupported record")
    return problems



def sample_problems(got: dict, expect: dict) -> list[str]:
    """The executor observes bookings before it answers, and retained results name the submitted receipts."""
    first, again = got["sent"], got["sent_again"]
    if len(first) != 1 or len(again) != 1:
        return ["a two-attempt sample needs one executor batch on each invocation"]
    bookings = [batch.get("observed_assignments", []) for batch in (first[0], again[0])]
    entries = got["sample_entries"] or []
    assignments = [e["body"] for e in entries if e["kind"] == "sample-assignment"]
    slots = expect["sample_slots"]
    retained = list(dict.fromkeys(slots))
    if [a["slot"] for a in assignments] != retained or bookings != [[assignments[0]], assignments]:
        return ["the executor did not see the expected durable assignment before each execution"]
    if expect.get("retry_project_status") == "passed":
        settled = got["settled"] or {}
        if got["sent_settled"] or settled.get("project_status") != "passed" or settled.get("counts", {}).get("checked") != 0:
            return ["a completed sample was run again"]
    first_keys = {item["run_key"] for item in first[0]["runs"]}
    again_keys = {item["run_key"] for item in again[0]["runs"]}
    if expect["sample_slots"][0] != expect["sample_slots"][1] and first_keys & again_keys:
        return ["two different sample slots reused the same executor key"]
    if expect["sample_slots"][0] == expect["sample_slots"][1] and not first_keys & again_keys:
        return ["retry of the same sample slot changed its executor key"]
    expected_results = expect.get("sample_results", 2)
    if sum(e["kind"] == "sample-result" for e in entries) != expected_results:
        return ["the ledger does not retain exactly the expected terminal sample results"]
    for index, entry in enumerate(entries):
        if entry["kind"] != "sample-result":
            continue
        result = entry["body"]
        ordinary = entries[index - 1]
        if ordinary["kind"] != "evidence" or not ordinary["body"]["runs"]:
            return ["a sample result has no adjacent verified evidence"]
        body = ordinary["body"]
        if result["receipt"] != canonical.identity({"assignment": result["assignment"], "runs": body["runs"]}):
            return ["a sample result differs from the accepted execution receipts"]
    return []


def not_answered_problems(answers, counts: dict) -> list[str]:
    """Decision 0082 rule 3 and decision 0080, from the text alone: every check counted without a verdict is named once
    under that count, the host's `reason` stands on every check that was refused or not available and on no unsupported
    one, never beside a provider's words, and those only where a provider could give them."""
    if not isinstance(answers, list) or not all(
            isinstance(item, dict) and {"binding", "name", "ended"} <= set(item) <= {"binding", "name", "ended", "reason", "provider_reason"}
            and all(isinstance(value, str) for value in item.values()) for item in answers):
        return ["not_answered must be a list of objects, each with a binding, a name, how it ended, and at most a reason or a provider_reason"]
    problems = []
    if Counter(item["ended"] for item in answers) != Counter({ended: counts[ended] for ended in WITHOUT_VERDICT if counts[ended]}):
        problems.append(f"not_answered does not name exactly the checks counted without a verdict: {answers}")
    if len({item["name"] for item in answers}) != len(answers):
        problems.append("not_answered names a check twice")
    if any(item["ended"] in ("refused", "unavailable") and "reason" not in item or item["ended"] == "unsupported" and "reason" in item
           or {"reason", "provider_reason"} <= set(item) for item in answers):
        problems.append("the host gives its reason for a check that was refused or not available, never for an unsupported one or beside a provider's")
    if any("provider_reason" in item and item["ended"] not in ("error", "unsupported") for item in answers):
        problems.append("a provider's reason stands on a check its provider did not end")
    return problems


def undecided_problems(case: dict, got: dict, counts: dict, answers) -> list[str]:
    """Decision 0080: what a check without an answer leaves in the ledger is what the fixture says, in both runs, and
    `not_answered` gives the same reason as the entry. A fixture with such a check has to say it, or it judges nothing."""
    expect, problems = case["expect"], []
    if any(counts[ended] for ended in ("error", "unavailable", "refused")) and "undecided" not in expect:
        return ["the fixture does not say what its checks without an answer leave in the ledger"]
    for run, field in (("first", "undecided"), ("second", "undecided_again")):
        if not same(got.get(field, []), expect.get(field, [])):
            problems.append(f"entries for undecided checks of the {run} run: expected {expect.get(field, [])}, got {got.get(field, [])}")
    known = {name: (reason, by) for name, _outcome, reason, by in expect.get("undecided_before", []) + expect.get("undecided", [])}
    for name, outcome, reason, by in expect.get("undecided_before", []):  # seen only in a check that ends without an answer again, for the same reason
        told = {"name": name, "ended": outcome, "reason" if by == "host" else "provider_reason": reason}
        if not any(isinstance(item, dict) and told.items() <= item.items() for item in (answers if isinstance(answers, list) else [])):
            problems.append(f"no check ended as the earlier entry says, {told}")
    for item in answers if isinstance(answers, list) and not case.get("files_change_during_run") else []:
        reason, by = known.get(item.get("name"), (None, None))
        if "reason" in item and item["reason"] != "check-not-offered" and (item["reason"], "host") != (reason, by):
            problems.append(f"not_answered gives a reason for {item['name']} that the ledger does not: {item['reason']}")
        if by == "provider" and item.get("provider_reason") != reason:
            problems.append(f"not_answered leaves out what the provider of {item['name']} said")
    return problems


def own_problems(answer: dict) -> tuple[bool, list[str]]:
    """What only a run's answer holds, judged by itself: whether it has whole counts, and what is wrong with them or with its
    list of the checks they count without a verdict."""
    counts, problems = answer.get("counts", {}), []
    if not isinstance(counts, dict) or set(counts) != set(COUNT_KEYS) or not all(type(counts[k]) is int for k in COUNT_KEYS):
        return False, [f"counts must hold exactly {list(COUNT_KEYS)}, as whole numbers"]
    if counts["reused"] + counts["known_unsupported"] + counts["checked"] != counts["obligations"] or \
            sum(counts[v] for v in ("passed", "failed", "error", "unavailable", "unsupported", "refused")) != counts["checked"]:
        problems.append(f"the counts do not add up: {counts}")
    return True, problems + not_answered_problems(answer.get("not_answered"), counts)


def later_run_problems(got: dict, reference: dict) -> list[str]:
    """The status command after a run cannot show what only a run says. So each later run of a case is held to the same rules
    as the first, and to what the reference answered there."""
    problems = []
    for stage, name in LATER_RUNS.items():
        mine, its = got.get(stage) or {}, reference.get(stage) or {}
        if mine and "refused" not in mine:
            problems += [f"{name}: {problem}" for problem in own_problems(mine)[1]]
        differ = [field for field in COMPARED if not same(mine.get(field), its.get(field))]
        if differ or mine.get("refused") != its.get("refused"):
            problems.append(f"{name} differs from the reference's, in {differ or ['refused']}")
    return problems


def not_compared(expect: dict) -> list[str]:
    """What a case expects and this judge does not compare. The results of a sample are compared only where its slots are."""
    alone = {"sample_results"} if "sample_slots" not in expect else set()
    return rsc.not_compared(expect, EXPECTED_OF_A_REPORT - alone, EXPECTED_OF_A_REFUSAL, PARTS)


def refused_otherwise(expect: dict, result: dict) -> list[str]:
    """What a run that has to be refused did other than the fixture says."""
    first, problems = result["first"], []
    if not rsc.refusal(first) or first["refused"] != expect["refused"]:
        problems.append(f"expected exactly refused {expect['refused']}, got {json.dumps(first)[:200]}")
    elif expect.get("names", "") not in first["detail"]:
        problems.append(f"the refusal does not say that {expect['names']}: {first['detail'][:300]}")
    if "deadline_phase" in expect and not reached_deadline_phase(result, expect["deadline_phase"]):
        problems.append("the run did not reach the delayed result with the expected batch and unchanged project")
    if "batches" in expect and len(result["sent"]) != expect["batches"]:
        problems.append(f"expected {expect['batches']} batches sent to the executor before the refusal, got {len(result['sent'])}")
    if "written_kinds" in expect and not same(result["written_kinds"], expect["written_kinds"]):
        problems.append(f"ledger kinds after the refusal: expected {expect['written_kinds']}, got {result['written_kinds']}")
    if "corrupt_ledger_bytes" in expect and (result["ledger_bytes"] != expect["corrupt_ledger_bytes"].encode("utf-8") or result["written_kinds"] is not None):
        problems.append("the run did not retain the fixture's exact corrupt ledger")
    return problems


def observations(case: dict, got: dict) -> list[str]:
    """Check what both the candidate and the reference must actually do."""
    expect, first = case["expect"], got["first"]
    whole, problems = own_problems(first)
    if not whole:
        return problems
    counts = first["counts"]
    if "counts" in expect and not same(counts, dict(counts, **expect["counts"])):
        problems.append(f"counts: expected {expect['counts']}, got {counts}")
    problems += undecided_problems(case, got, counts, first.get("not_answered"))
    if "not_answered" in expect and not same(first.get("not_answered"), expect["not_answered"]):
        problems.append(f"not_answered: expected {expect['not_answered']}, got {first.get('not_answered')}")
    if "batches" in expect:
        shape = [sorted(r["run"]["inputs"][0]["path"] if r["run"]["inputs"] else "" for r in b["runs"]) for b in got["sent"]]
        if len(got["sent"]) != expect["batches"]:
            problems.append(f"expected {expect['batches']} batches sent to the executor, got {len(got['sent'])} ({shape})")
    if "alternate_executor_batches" in expect and got["alternate_executor_batches"] != expect["alternate_executor_batches"]:
        problems.append(f"the alternate executor saw {got['alternate_executor_batches']} batches")
    automatic = "automatic_retry_inputs" in expect
    problems += capability_problems(got)
    problems += run_key_problems(got, allow_retries=automatic)
    problems += described_problems(got)
    if automatic:
        problems += automatic_retry_problems(expect["automatic_retry_inputs"], got)
    if "run_receipts" in expect:
        problems += run_receipt_problems(got, expect["run_receipts"])
    if "recorded_first" in expect and not same(got["first_recorded"], expect["recorded_first"]):
        problems.append("the first run recorded evidence for an obsolete input")
    if "recorded" in expect and not same(got["recorded"], expect["recorded"]):
        problems.append(f"recorded: expected {expect['recorded']}, got {got['recorded']}")
    if "written_kinds" in expect and got["written_kinds"] != expect["written_kinds"]:
        problems.append(f"first ledger kinds: expected {expect['written_kinds']}, got {got['written_kinds']}")
    after = got["after"]
    if not isinstance(after, dict) or "refused" in after:
        problems.append(f"the status command straight after did not report ({after})")
    else:
        mine = status_part(first)
        if case.get("files_change_during_run"):
            # The project's files changed under the run, so the status straight after keys them anew and cannot
            # equal the run's view; what the run withheld is judged by the case's own "recorded".
            pass
        elif not same(mine, after):
            differ = sorted(k for k in set(mine) | set(after) if not same(mine.get(k), after.get(k)))
            problems.append(f"the report differs from what the status command reports straight after, in {differ}")
    again = got["again"]
    # The next invocation reuses verdicts and skips any newly recorded terminal reason.
    left = expect.get("retry_checked", counts["checked"] - counts["passed"] - counts["failed"] - int("restart_unsupported" in expect))
    if "retry_project_status" in expect and isinstance(again, dict) and again.get("project_status") != expect["retry_project_status"]:
        problems.append(f"second run: expected project_status {expect['retry_project_status']}, got {again.get('project_status')}")
    if "sample_slots" in expect:
        problems += sample_problems(got, expect)
    if expect.get("no_sample_dispatch") and any(batch.get("observed_assignments") for batch in got["sent"] + got["sent_again"]):
        problems.append("the executor saw a booking for a policy-blocked sample")
    again_counts = again.get("counts") if isinstance(again, dict) else None
    checked = again_counts.get("checked") if isinstance(again_counts, dict) else None
    if type(checked) is not int or checked != left or (left == 0 and got["sent_again"]):
        problems.append(f"run a second time, it checked {checked} obligations, not the {left} left without a recorded verdict")
    if "retry" in expect:
        problems += recovery_problems(expect["retry"], got, counts["obligations"])
    if "restart_unsupported" in expect:
        problems += unsupported_restart_problems(expect["restart_unsupported"], got)
    if got["locks_left"]:
        problems.append(f"a lock was left behind: {got['locks_left']}")
    if "transcript" in json.dumps(case.get("run_input_edit", [])):
        # The transcript of the first run holds what the providers were sent then (the second run appended none to it).
        kept = got["transcript"]
        if not isinstance(kept, list) or not all(isinstance(m, dict) and m.get("to") in ("provider", "kernel")
                                                and isinstance(m.get("message"), dict) for m in kept):
            problems.append("no transcript as the text gives it was written")
        else:
            sent_to = sorted(json.dumps(m["message"], sort_keys=True) for m in kept if m["to"] == "provider")
            received = sorted(json.dumps(m, sort_keys=True) for m in got["provider_records"])
            if not sent_to or sent_to != received:
                problems.append("the transcript's messages to providers are not exactly what the providers received")
    return problems


def reference_report(case: dict, ref: dict, kernel: list[str]) -> dict:
    """Check the reference before its observations can be used to name a mismatch."""
    answer = ref["first"]
    if set(answer) != rsc.output_keys(answer) | RUN_KEYS or not isinstance(answer.get("touch_collisions", {}), dict) or any(
            not isinstance(answer[field], kind) for field, kind in rsc.REFERENCE_FIELDS.items()):
        raise Unfinished("the reference gave no complete run premise")
    view = answer["judged"]
    if not (view.get("kind") == "status" and view.get("name") == "this-project"
            and all(isinstance(view.get(key), dict) for key in ("self", "policy", "obligations", "intents"))
            and isinstance(view.get("steps"), list) and view["steps"] and all(isinstance(step, dict) for step in view["steps"])):
        raise Unfinished("the reference gave no scenario to judge")
    # Judge the same project even if the command under judgement gave the wrong scenario.
    report = rsc.scenario_report(kernel, view, timeout=TIMEOUT)
    status = report["project"]["status"]
    headline = "unknown" if answer["project_doubts"] and status in ("passed", "nothing-required") else status
    if not same(answer["report"], report) or answer["project_status"] != headline:
        raise Unfinished("the reference report differs from the independent scenario")
    problems = observations(case, ref) + rsc.expected_differences(answer, report, headline, case["expect"])
    if problems:
        raise Unfinished("the reference and independent scenario disagree with the fixture: " + "; ".join(problems))
    return report


def reached_deadline_phase(result: dict, expected: dict) -> bool:
    checks = check_requests(result["provider_records"])
    starts = {message["id"]: message["body"]["obligation"]["name"]
              for message in checks if message["body"].get("op") == "start"}
    received = [starts.get(message["body"]["check"]) for message in checks if message["body"].get("op") == "run.result"]
    batches = [len(batch["runs"]) for batch in result["sent"]]
    operations = [message["body"].get("op") for message in checks]
    return (operations == ["start"] * len(expected["starts"]) + ["run.result"]
            and list(starts.values()) == expected["starts"] and received == [expected["result"]]
            and batches == [expected["batch_runs"]] and not result["changed_files"])


def judge(case: dict, site: dict, command: list[str], status: list[str], kernel: list[str],
          record_schemas: dict | None = None, *, output_reader: pathlib.Path | None = None) -> list[str]:
    if unknown := not_compared(case["expect"]):
        raise Unfinished(f"the case expects what this judge does not compare: {', '.join(unknown)}")
    got = run_case(command, status, case, site, "run command",
                   capture_evidence=record_schemas is not None, output_reader=output_reader)
    ref = run_case(REFERENCE + ["--kernel"] + kernel, REFERENCE_STATUS + ["--kernel"] + kernel, case, site, "reference run",
                   output_reader=output_reader)
    expect, problems = case["expect"], directory_frame_problems(case, got)
    wrong_reference = directory_frame_problems(case, ref)
    if wrong_reference:
        raise Unfinished("; ".join(wrong_reference))
    first = got["first"]
    if record_schemas is not None:
        evidence = got["appended_evidence"]
        counts = first.get("counts", {})
        if not evidence and isinstance(counts, dict) and (counts.get("passed", 0) or counts.get("failed", 0)):
            problems.append("the run reports verdicts but there is no appended evidence to validate")
        for stage, appended in (("appended", evidence), ("recovered", got.get("recovered_evidence", []))):
            for number, body in enumerate(appended, 1):
                if not record_schemas["evidence"].is_valid(body):
                    problems.append(f"{stage} evidence {number} does not match protocol/project-evidence.schema.json")
                elif "runs" not in body:
                    problems.append(f"{stage} evidence {number} has no run receipts")
        if not all(record_schemas["undecided"].is_valid(body) for body in got["appended_undecided"]):
            problems.append("an entry for an undecided check does not match protocol/project-evidence.schema.json")
    if "refused" in expect:
        if wrong_reference := refused_otherwise(expect, ref) + (["it left a lock behind"] if ref["locks_left"] else []):
            raise Unfinished(f"the reference was not refused as the fixture says: {'; '.join(wrong_reference)}")
        problems += refused_otherwise(expect, got)
        if not same(got["sent"], ref["sent"]):
            problems.append("the batches sent before the refusal differ from the reference's")
        # A refusal changes nothing, but for what the text keeps from before it (verdicts recorded before a transcript
        # that cannot be written, or before the ledgers are read again): exactly what the reference leaves.
        if got["after_first"] != ref["after_first"]:
            problems.append("a refused run left the project's files other than the reference leaves them")
        if got["locks_left"]:
            problems.append(f"a lock was left behind: {got['locks_left']}")
        if not same(got["asked"], ref["asked"]):
            problems.append("the providers started or asked differ from the reference's")
        return problems
    report = reference_report(case, ref, kernel)
    wrong_reference = later_run_problems(ref, ref)
    if wrong_reference:
        raise Unfinished("; ".join(wrong_reference))
    if "refused" in first:
        return problems + [f"refused {first['refused']} ({first.get('detail')}), expected a report"]
    problems.extend(observations(case, got))
    if "transcript" in json.dumps(case.get("run_input_edit", [])) and \
            normal_transcript(got["transcript"]) != normal_transcript(ref["transcript"]):
        problems.append("the transcript is not the reference's, in order and in both directions (ids aside)")
    # Judged against the reference.
    for field in COMPARED:
        if not same(first.get(field), ref["first"].get(field)):
            problems.append(f"{field} differs from the reference")
    problems.extend(later_run_problems(got, ref))
    if got["ledger_bytes"] != ref["ledger_bytes"]:
        problems.append("the ledger it wrote differs, byte for byte, from the reference's")
    if not same(got["asked"], ref["asked"]):
        problems.append("the requests sent to the providers differ from the reference's")
    if not same(first.get("report"), report):
        problems.append("the report is not what the independent scenario command gives")
    if "project_status" in expect and first.get("project_status") != expect["project_status"]:
        problems.append(f"project_status: expected {expect['project_status']}, got {first.get('project_status')}")
    return problems


def variant(original: dict, item: dict) -> dict:
    """A case that differs from another in what `case` gives, in what its provider answers in `answers`, in how it answers the
    checks in `checks`, and in the fields of its manifest in `manifest`."""
    if unknown := sorted(item.keys() - {"from", "case", "answers", "checks", "manifest"}):
        raise ValueError(f"the variant {item['case']['name']!r} holds what nothing reads: {', '.join(unknown)}")
    case = {**original, **item["case"]}
    if item.keys() & {"answers", "checks", "manifest"}:
        case["providers"] = copy.deepcopy(original["providers"])
        answers = case["providers"]["t.check"]["answers"]
        answers.update(item.get("answers", {}))
        answers["checks"] = item.get("checks", answers["checks"])
        answers["manifest"] |= item.get("manifest", {})
    return case


def project_cases(spec: dict, *, receipts_only: bool = False) -> list[dict]:
    originals = {case["name"]: case for case in spec["cases"]}
    variants = [variant(originals[item["from"]], item) for item in spec.get("variants", [])]
    candidates = spec["cases"] + variants
    names = [case["name"] for case in candidates]
    if any(not isinstance(name, str) or not name for name in names) or len(set(names)) != len(names):
        raise ValueError("cases must have distinct nonempty names")
    selected = {"run_receipts", "automatic_retry_inputs", "written_kinds", "sample_slots", "alternate_executor_batches"}
    return [case for case in candidates if not receipts_only or selected & case["expect"].keys()]



def main() -> int:
    # Case names hold characters a Windows console cannot show; they are printed escaped rather than crash the judge.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kernel", nargs="+", required=True)
    ap.add_argument("--status", help="the status command of the same kernel, as one string split as a shell would")
    ap.add_argument("--run-receipts", action="store_true", help="judge the receipt fixtures, using the native status command unless given")
    ap.add_argument("--only", action="store_true",
                    help="judge only the cases that a JSON list on standard input names; such a run never passes")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--output-reader", type=pathlib.Path, help="the native directory output reader for cases that need it")
    ap.add_argument("--record-schema-check", action="store_true",
                    help="validate the evidence and the undecided entries that the run command appended")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    kernel, command = args.kernel, args.command[1:] if args.command[:1] == ["--"] else args.command
    if "--" in kernel:
        kernel, command = kernel[:kernel.index("--")], kernel[kernel.index("--") + 1:]

    def one(case: dict) -> list[str] | Exception:
        try:
            return judge(case, spec["site"], command, status, kernel, record_schemas=record_schemas, output_reader=args.output_reader)
        except Exception as err:  # fixture and process failures need a result too
            return err

    try:
        status = shlex.split(args.status) if args.status is not None else []
        if not status and args.run_receipts and command[-1:] == ["run"]:
            status = [*command[:-1], "status"]
        if not kernel or not command or not status:
            raise ValueError("the run, status and independent kernel commands must be given")
        record_schemas = None
        if args.record_schema_check:
            from check_examples import protocol_validator

            record_schemas = {"evidence": protocol_validator("project-evidence.schema.json"),
                              "undecided": protocol_validator("project-evidence.schema.json", "undecided")}
        spec = json.loads(CASES.read_text(encoding="utf-8"))
        cases = project_cases(spec, receipts_only=args.run_receipts)
        names = [case["name"] for case in cases]
        only = run_kit.chosen(names) if args.only else None
        if only is not None:
            cases, names = [case for case in cases if case["name"] in only], only
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(one, cases))
    except Exception as err:
        print(f"UNFINISHED the judge could not prepare its cases: {type(err).__name__}: {err}")
        return rsc.finish(0, 0, 0, [], 1)

    matched = skipped = unfinished = 0
    rejected = []
    for name, result in zip(names, results, strict=True):
        if isinstance(result, Skip):
            skipped += 1
            print(f"skipped  {name}: {result}")
        elif isinstance(result, Exception):
            unfinished += 1
            print(f"UNFINISHED {name}: {type(result).__name__}: {result}")
        elif result:
            rejected.append(name)
            print(f"MISMATCH {name}: " + "; ".join(result))
        else:
            matched += 1
            print(f"match    {name}")
    return rsc.finish(len(cases), skipped, matched, rejected, unfinished, only)


if __name__ == "__main__":
    sys.exit(main())
