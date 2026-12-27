"""Check restart of a native host connected to the persistent protocol fixture.

    python conformance/project/probe_native_executor_resume.py --ledger-writer PATH [--reference | --fixture PATH] -- COMMAND...
"""
from __future__ import annotations

import argparse
import concurrent.futures
from contextlib import closing
import hashlib
import json
import os
import sqlite3
from functools import partial
from pathlib import Path
import sys
import subprocess
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import canonical  # noqa: E402
from probe_executor_resume import HELLO, Mismatch, require, simulated_starts  # noqa: E402
from run_run_cases import CASES, ledger_entries, provider_records, set_up  # noqa: E402
from run_status_cases import Unfinished, answer  # noqa: E402

FIXTURE = Path(__file__).with_name("fixture_executor.py")
RESTART_CASES = {
    "saved handles survive outage and confirmed loss": "loss",
    "dropped acknowledgment reuses the same submission key": "lost-ack",
    "a continued check resumes both original submissions": "two-round",
    "a lost writer acknowledgment preserves the accepted handle": "writer-ack",
    "a saved executor report from another platform gives no evidence": "mismatched-report-platform",
    "a saved executor report with a different tool digest gives no evidence": "mismatched-report-tool-digest",
}


def read_store_identity(store: Path) -> str:
    hello = (json.dumps(HELLO) + "\n").encode("utf-8")
    result = subprocess.check_output([sys.executable, str(FIXTURE), str(store), "normal"], input=hello, timeout=10)
    return json.loads(result)["manifest"]["x-run-submit-store"]


def stored_handles(store: Path) -> dict[str, str]:
    with closing(sqlite3.connect(f"{store.as_uri()}?mode=ro", uri=True)) as connection:
        return dict(connection.execute("SELECT key, handle FROM jobs"))


def interrupt_held_writer(writer: str, root: Path, ledger: str) -> None:
    """Kill a live writer after the lock is held, before it receives a commit."""
    original = (root / ledger).read_bytes()
    marker = root / (ledger + ".lock") / "guard"
    guard = marker.stat()
    with subprocess.Popen([writer], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as held:
        try:
            request = {"type": "open", "ledger": ledger, "wait_ms": 1000}
            held.stdin.write((json.dumps(request) + "\n").encode("utf-8"))
            held.stdin.flush()
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                reply = pool.submit(held.stdout.readline, 4097)
                try:
                    opened = reply.result(timeout=5)
                finally:
                    held.kill()
                    held.wait(timeout=5)
            require(json.loads(opened) == {"type": "held", "snapshot": "sha256:" + hashlib.sha256(original).hexdigest()},
                    "the interrupted writer did not hold the current ledger")
        finally:
            if held.poll() is None:
                held.kill()
                held.wait(timeout=5)
    require((root / ledger).read_bytes() == original, "the interrupted writer changed the existing journal")
    require(marker.stat().st_ino == guard.st_ino, "interrupting the writer replaced the lock file")


def withhold_writer_ack(writer: str, marker: Path) -> int:
    """Drop the reply from one real, completed acceptance append."""
    incoming, outgoing = sys.stdin.buffer, sys.stdout.buffer
    with subprocess.Popen([writer], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        worker.stdin.write(incoming.readline())
        worker.stdin.flush()
        opened = worker.stdout.readline()
        outgoing.write(opened)
        outgoing.flush()
        if json.loads(opened)["type"] != "held":
            worker.stdin.close()
            return worker.wait(timeout=5)
        request = incoming.read()
        reply, _ = worker.communicate(input=request, timeout=5)
        if worker.returncode != 0:
            return worker.returncode
        payload = request.partition(b"\n")[2]
        entries = [json.loads(line.split(b" ", 3)[-1]) for line in payload.splitlines()]
        accept = next((entry["body"] for entry in entries if entry["kind"] == "submission"
                       and entry["body"]["phase"] == "accepted"), None)
        if accept is not None and not marker.exists() and json.loads(reply) == {"type": "committed"}:
            marker.write_text(json.dumps(accept), encoding="utf-8")
        else:
            outgoing.write(reply)
            outgoing.flush()
    return 0


def probe(command: list[str], case: dict, site: dict, *, kind: str, writer: str,
          executor_fixture: Path = FIXTURE, interrupt: bool = False) -> None:
    with tempfile.TemporaryDirectory() as work:
        request, _, root, aux = set_up(case, site, Path(work))
        asked = dict(json.loads(request), executor_transport="session")
        ledger = asked["ledger"]
        (root / "capture.txt").touch()
        store, record = aux / "state.db", aux / "executor-wire.jsonl"

        asked["submission_executor"] = read_store_identity(store)
        asked["ledger_writer"] = [writer]

        told = []  # every undecided record the ledger should hold, in order (decision 0080)

        def run(mode, outcome, expected, backend=store, *, count=2, why=None):
            """One run of the command. Each of the `count` checks it leaves without a verdict must add one record with
            the host's reason `why`. The entries are returned without those records."""
            asked["executor"] = [sys.executable, str(executor_fixture), str(backend), mode, str(record), str(root / ledger)]
            before = len(record.read_bytes().splitlines()) if record.exists() else 0
            result = answer(command, json.dumps(asked).encode("utf-8"), mode, timeout=30)
            seen = [json.loads(line) for line in record.read_bytes().splitlines()[before:]] if record.exists() else []
            operations = [item["request"] for item in seen]
            observed = [item["op"] for item in operations]
            require(observed == expected, f"{mode}: expected executor operations {expected}, observed {observed}")
            for item in seen:
                request = item["request"]
                if request["op"] == "submit":
                    field, phase, value = "submission_key", "prepared", request["key"]
                else:
                    field, phase, value = "handle", "accepted", request["handle"]
                require(any(entry["phase"] == phase and entry.get(field) == value for entry in item["journal"]),
                        f"{mode}: executor received {request['op']} before its {phase} record")
            if outcome in ("unexpected", "executor-mismatch", "ledger-not-written"):
                require(result.get("refused") == outcome, f"{mode}: wrong refusal in {result}")
            else:
                require(result.get("counts", {}).get(outcome) == count, f"{mode}: wrong outcome in {result.get('counts', result)}")
            entries = ledger_entries(root, ledger)
            require(entries is not None, f"{mode}: unreadable journal")
            marker = root / (ledger + ".lock")
            require((marker / "guard").is_file(), "the configured recoverable writer was not used")
            if why is not None:
                told.extend([name, outcome, why, "host"] for name in ("o1", "o2")[:count])
            said = [[entry["body"][key] for key in ("obligation", "outcome", "reason", "by")]
                    for entry in entries if entry["kind"] == "undecided"]
            require(said == told, f"{mode}: the ledger's records of checks without a verdict are {said}, not {told}")
            return operations, [entry for entry in entries if entry["kind"] != "undecided"]

        if kind == "writer-ack":
            marker = aux / "withheld-ack.json"
            asked["ledger_writer"] = [sys.executable, str(Path(__file__).resolve()), "--withhold-writer-ack", writer, str(marker)]
            _, entries = run("normal", "ledger-not-written", ["submit"])
            require(marker.exists(), "the fixture did not withhold a committed writer reply")
            committed = json.loads(marker.read_text(encoding="utf-8"))
            require([entry["kind"] for entry in entries] == ["submission", "submission"]
                    and [entry["body"]["phase"] for entry in entries] == ["prepared", "accepted"],
                    "the stopped run did not leave exactly the preparation and acceptance")
            require(entries[-1]["body"] == committed, "the journal does not contain the committed acceptance")
            asked["ledger_writer"] = [writer]
            resumed, finished = run("finish", "passed", ["poll", "submit", "poll"])
            require(resumed[0]["handle"] == committed["handle"], "the host did not poll the committed handle first")
            require(finished[:len(entries)] == entries, "recovery changed the previous journal")
            require(sum(entry["body"] == committed for entry in finished) == 1, "recovery duplicated the acceptance")
            require(sum(entry["kind"] == "evidence" for entry in finished) == 2, "recovery did not record two results")
            return

        def reports():
            return [message["body"] for message in provider_records(aux)
                    if message.get("capability") == "obligation.check"
                    and message.get("body", {}).get("op") == "run.result"]

        if kind == "two-round":
            sent, entries = run("finish-first", "unavailable", ["submit", "poll", "submit", "poll"], count=1,
                                why="still-running")
            handles = [item["handle"] for item in sent if item["op"] == "poll"]
            keys = [item["key"] for item in sent if item["op"] == "submit"]
            require(len(set(handles)) == len(set(keys)) == 2, "the two runs did not have distinct submissions")
            require(len(entries) == 4 and all(entry["kind"] == "submission" for entry in entries),
                    "a check with a pending second run recorded evidence")
            first = reports()
            require([item["run"] for item in first] == [1], "the provider did not receive just the first completed report")
            require(first[0]["report"].get("handle") == handles[0], "the first report used another submission's handle")

            polled, finished = run("finish", "passed", ["poll", "poll"], count=1)
            require([item["handle"] for item in polled] == handles, "restart did not poll both original handles in order")
            resumed = reports()[len(first):]
            require([item["run"] for item in resumed] == [1, 2], "restart did not send both reports to the provider in order")
            require(resumed[0]["report"] == first[0]["report"], "restart changed the first completed report")
            require([item["report"].get("handle") for item in resumed] == handles,
                    "the provider received a report for the wrong round")
            require([item["report"].get("exit_status") for item in resumed] == [0, 0],
                    "the provider did not receive two exited reports")
            evidence = [entry["body"] for entry in finished if entry["kind"] == "evidence"]
            require(len(finished) == len(entries) + 1 and finished[:-1] == entries and len(evidence) == 1,
                    "the completed check did not append exactly one evidence record")
            run_keys = {entry["body"]["handle"]: entry["body"]["run_key"] for entry in entries
                        if entry["body"]["phase"] == "accepted"}
            expected_receipts = [
                {"number": number, "key": run_keys[handle], "report": canonical.identity(item["report"]),
                 "output": item["report"]["captured_output"]["identity"], "exit_status": item["report"]["exit_status"]}
                for number, (handle, item) in enumerate(zip(handles, resumed, strict=True), start=1)
            ]
            receipts = evidence[0].get("runs", [])
            require(canonical.encode(receipts) == canonical.encode(expected_receipts),
                    f"expected evidence receipts {expected_receipts}, observed {receipts}")
            require([item["report"]["isolation"] for item in resumed] == ["best-effort", "enforced"],
                    "the fixture did not give the two runs different words about isolation")
            require(evidence[0].get("isolation") == "best-effort",
                    f"the evidence says {evidence[0].get('isolation')!r} of its isolation, not the weaker of its two runs' words")
            settled_bytes = (root / ledger).read_bytes()
            _, reused = run("finish", "reused", [], count=1)
            require(reused == finished and (root / ledger).read_bytes() == settled_bytes,
                    "reuse changed the settled ledger")
            require(reports() == first + resumed, "reuse repeated completed check work")
            return

        if kind == "lost-ack":
            sent, prior = run("drop-ack", "unavailable", ["submit"], why="executor-unavailable")
            key = sent[0]["key"]
            require(len(prior) == 1 and prior[0]["kind"] == "submission"
                    and prior[0]["body"].get("phase") == "prepared" and prior[0]["body"].get("submission_key") == key,
                    "the dropped reply did not leave exactly one prepared entry")
            accepted = stored_handles(store)
            require(accepted.keys() == {key}, "the dropped reply did not leave the original job")
            original_handle = accepted[key]

            replay, entries = run("finish", "passed", ["submit", "poll", "submit", "poll"])
            require(replay[0] == sent[0], "the restarted submission changed its key or request")
            preparations = [entry for entry in entries if entry["kind"] == "submission"
                            and entry["body"].get("phase") == "prepared" and entry["body"].get("submission_key") == key]
            require(entries[:1] == prior and preparations == prior, "recovery duplicated or changed the prepared entry")
            other_key = replay[2]["key"]
            require(other_key != key and replay[1]["handle"] == original_handle
                    and stored_handles(store) == {key: original_handle, other_key: replay[3]["handle"]},
                    "recovery did not retain the job accepted before the dropped reply")
            require(simulated_starts(store) == [(key, original_handle), (other_key, replay[3]["handle"])],
                    "replay did not preserve the expected simulated starts")
            require(sum(entry["kind"] == "evidence" for entry in entries) == 2, "recovery did not record two results")
            return

        submitted, entries = run("normal", "unavailable", ["submit", "poll", "submit", "poll"], why="still-running")
        kept = [entry["body"]["handle"] for entry in entries
                if entry["kind"] == "submission" and entry["body"]["phase"] == "accepted"]
        require(kept == [item["handle"] for item in submitted if item["op"] == "poll"], "the journal omitted an acknowledged handle")
        require(len(kept) == 2, "the journal lacks two independent handles")
        if kind.startswith("mismatched-report-"):
            initial_bytes = (root / ledger).read_bytes()
            require(not reports(), "the pending runs already reached the verifier")
            rejected, afterward = run(kind, "error", ["poll", "poll"], why="run-report-mismatch")
            require([item["handle"] for item in rejected] == kept, "the mismatched reports used other handles")
            require(afterward == entries and (root / ledger).read_bytes().startswith(initial_bytes),
                    "a mismatched report changed the submission journal")
            require(not reports(), "a mismatched report reached the verifier")
            accepted, finished = run("finish", "passed", ["poll", "poll"])
            require([item["handle"] for item in accepted] == kept, "the matching retry used other handles")
            require(finished[:-2] == entries and [item["kind"] for item in finished[-2:]] == ["evidence", "evidence"],
                    "matching reports did not append exactly two evidence records")
            require([item["report"].get("handle") for item in reports()] == kept,
                    "the verifier did not receive exactly the matching reports")
            return
        if interrupt:
            interrupt_held_writer(writer, root, ledger)
            resumed, finished = run("finish", "passed", ["poll", "poll"])
            require([item["handle"] for item in resumed] == kept, "recovery did not poll the saved handles")
            require(finished[:len(entries)] == entries, "recovery altered the previous journal")
            require(sum(entry["kind"] == "evidence" for entry in finished) == 2, "recovery did not record two results")
            return
        _, afterward = run("normal", "executor-mismatch", [], aux / "other-store.db")
        require(afterward == entries, "another store changed the saved submission journal")
        _, afterward = run("missing-store-identity", "executor-mismatch", [])
        require(afterward == entries, "a missing store identity changed the saved submission journal")
        wrong, afterward = run("wrong-loss", "unexpected", ["poll"])
        require(wrong[0]["handle"] == kept[0] and afterward == entries, "a loss on another handle affected the journal")
        malformed, afterward = run("extra-finished-field", "unexpected", ["poll"])
        require(malformed[0]["handle"] == kept[0] and afterward == entries, "a malformed finish changed the journal")
        for shape in ("extra-field", "no-exit", "isolation", "capture"):
            malformed, afterward = run(f"malformed-report-{shape}", "unexpected", ["poll"])
            require(malformed[0]["handle"] == kept[0] and afterward == entries, "a malformed report changed the journal")
        offline, afterward = run("unavailable", "unavailable", ["poll", "poll"], why="executor-unavailable")
        require([item["handle"] for item in offline] == kept and afterward == entries, "outage changed the pending journal")
        lost, entries = run("lose", "error", ["poll", "poll"], why="lost")
        require([item["handle"] for item in lost] == kept, "restart did not poll the saved handles")
        require([entry["body"]["handle"] for entry in entries if entry["body"].get("phase") == "lost"] == kept,
                "confirmed losses were not recorded for the saved handles")
        fresh, entries = run("finish", "passed", ["submit", "poll", "submit", "poll"])
        old_keys = {item["key"] for item in submitted if item["op"] == "submit"}
        new_keys = {item["key"] for item in fresh if item["op"] == "submit"}
        require(len(new_keys) == 2 and old_keys.isdisjoint(new_keys), "a new attempt reused a lost key")
        lost_entries = [entry["body"] for entry in entries if entry["body"].get("phase") == "lost"]
        expected_keys = {canonical.identity({"executor": item["executor"], "request_identity": item["request_identity"],
                                            "after_lost": item["submission_key"]}) for item in lost_entries}
        require(new_keys == expected_keys, "the fresh keys do not name the exact lost submissions")
        require(sum(entry["kind"] == "evidence" for entry in entries) == 2, "new attempts did not record two results")


def probe_writer_required(command, case, site):
    with tempfile.TemporaryDirectory() as work:
        request, _, root, aux = set_up(case, site, Path(work))
        asked = dict(json.loads(request), executor_transport="session", submission_executor="sha256:" + "0" * 64)
        result = answer(command, json.dumps(asked).encode("utf-8"), "missing ledger writer", timeout=30)
        require(result.get("refused") == "bad-input" and "ledger_writer" in result.get("detail", ""),
                "the session run did not require a recoverable writer")
        require(not (root / asked["ledger"]).exists(), "invalid configuration created a ledger")
        require(not (aux / "executor.record.jsonl").exists(), "invalid configuration started the executor")


def probe_reference(command, case, site, writer):
    with tempfile.TemporaryDirectory() as work:
        request, _, root, _ = set_up(case, site, Path(work))
        asked = dict(json.loads(request), ledger_writer=[writer])
        raw = json.dumps(asked).encode("utf-8")
        first = answer(command, raw, "configured reference run", timeout=30)
        require(first.get("counts", {}).get("passed") == 2, "the reference did not record two verdicts")
        rel = asked["ledger"]
        entries = ledger_entries(root, rel)
        require(entries is not None and [entry["kind"] for entry in entries] == ["evidence", "evidence"],
                "the reference ledger does not hold two evidence entries")
        require((root / (rel + ".lock") / "guard").is_file(), "the reference did not use the configured writer")
        interrupt_held_writer(writer, root, rel)
        second = answer(command, raw, "reference reuse", timeout=30)
        require(second.get("counts", {}).get("reused") == 2, "the reference did not reuse both verdicts")
        require(ledger_entries(root, rel) == entries, "reference reuse changed the ledger")


def one_check_with_two_runs(cases: list[dict]) -> dict:
    case = next(item for item in cases if item["name"] == "a check with two runs takes two batches")
    answers = case["providers"]["t.check"]["answers"]
    obligations = answers["obligation.enumerate"]["obligations"]
    answers["obligation.enumerate"]["obligations"] = [item for item in obligations if item["name"] == "o1"]
    criterion, = case["providers"]["t.intents"]["answers"]["intent.index"]["intents"][0]["criteria"]
    criterion["links"] = [link for link in criterion["links"] if link["obligation"] == "o1"]
    return case


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ledger-writer", default=os.environ.get("DODONA_LEDGER_WRITER"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reference", action="store_true")
    mode.add_argument("--fixture", type=Path, help="use this Python fixture copy in the native restart cases")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("give the run command after --")
    if args.ledger_writer is None or not Path(args.ledger_writer).is_file():
        print("UNFINISHED the configured ledger writer does not exist")
        return 2
    writer = str(Path(args.ledger_writer).resolve())
    spec = json.loads(CASES.read_text(encoding="utf-8"))
    case = next(item for item in spec["cases"] if item["name"] == "both obligations checked and recorded")
    fixture = command, case, spec["site"]
    if args.reference:
        cases = {"reference writes and reuses evidence through the configured writer": partial(probe_reference, *fixture, writer)}
    else:
        executor_fixture = args.fixture or FIXTURE
        try:
            executor_fixture = executor_fixture.resolve(strict=True)
            compile(executor_fixture.read_bytes(), str(executor_fixture), "exec")
        except (OSError, RuntimeError, SyntaxError, ValueError) as error:
            print(f"UNFINISHED the executor fixture cannot be read or compiled: {error}")
            return 2
        cases = {}
        for label, kind in RESTART_CASES.items():
            selected = one_check_with_two_runs(spec["cases"]) if kind == "two-round" else case
            cases[label] = partial(probe, command, selected, spec["site"], kind=kind, writer=writer,
                                   executor_fixture=executor_fixture)
        cases["abrupt writer death preserves and unlocks saved handles"] = partial(probe, *fixture, kind="loss",
                                                                                   writer=writer, interrupt=True,
                                                                                   executor_fixture=executor_fixture)
        cases["recoverable session must configure its writer"] = partial(probe_writer_required, *fixture)
    rejected = []
    for label, run in cases.items():
        try:
            run()
        except Mismatch as error:
            print(f"MISMATCH {label}: {error}")
            rejected.append(label)
        except (OSError, ValueError, TimeoutError, sqlite3.Error, subprocess.TimeoutExpired, Unfinished) as error:
            print(f"UNFINISHED {label}: {error}")
            return 2
        else:
            print(f"match    {label}")
    print(json.dumps({"cases": len(cases), "matched": len(cases) - len(rejected), "all_matched": not rejected, "rejected": rejected, "unfinished": 0}))
    return 1 if rejected else 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--withhold-writer-ack":
        sys.exit(withhold_writer_ack(sys.argv[2], Path(sys.argv[3])))
    sys.exit(main())
