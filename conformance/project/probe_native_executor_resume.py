"""Check restart of a native host connected to the persistent protocol fixture.

    python conformance/project/probe_native_executor_resume.py --ledger-writer PATH [--reference] -- COMMAND...
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from functools import partial
from pathlib import Path
import sys
import subprocess
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import canonical  # noqa: E402
from probe_executor_resume import HELLO, Mismatch, require  # noqa: E402
from run_run_cases import CASES, ledger_entries, set_up  # noqa: E402
from run_status_cases import Unfinished, answer  # noqa: E402

FIXTURE = Path(__file__).with_name("fixture_executor.py")
RESTART_CASES = {
    "saved handles survive outage and confirmed loss": False,
    "dropped acknowledgment reuses the same submission key": True,
}


def read_store_identity(store: Path) -> str:
    hello = (json.dumps(HELLO) + "\n").encode("utf-8")
    result = subprocess.check_output([sys.executable, str(FIXTURE), str(store), "normal"], input=hello, timeout=10)
    return json.loads(result)["manifest"]["x-run-submit-store"]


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


def probe(command: list[str], case: dict, site: dict, *, lost_ack: bool, writer: str, interrupt: bool = False) -> None:
    with tempfile.TemporaryDirectory() as work:
        request, _, root, aux = set_up(case, site, Path(work))
        asked = dict(json.loads(request), executor_transport="session")
        ledger = asked["ledger"]
        (root / "capture.txt").touch()
        store, record = aux / "state.db", aux / "executor-wire.jsonl"

        asked["submission_executor"] = read_store_identity(store)
        asked["ledger_writer"] = [writer]

        def run(mode, outcome, expected, backend=store):
            asked["executor"] = [sys.executable, str(FIXTURE), str(backend), mode, str(record), str(root / ledger)]
            before = len(record.read_bytes().splitlines()) if record.exists() else 0
            result = answer(command, json.dumps(asked).encode("utf-8"), mode, timeout=30)
            seen = [json.loads(line) for line in record.read_bytes().splitlines()[before:]] if record.exists() else []
            operations = [item["request"] for item in seen]
            require([item["op"] for item in operations] == expected, f"{mode}: wrong executor operation sequence")
            for item in seen:
                request = item["request"]
                if request["op"] == "submit":
                    field, phase, value = "submission_key", "prepared", request["key"]
                else:
                    field, phase, value = "handle", "accepted", request["handle"]
                require(any(entry["phase"] == phase and entry.get(field) == value for entry in item["journal"]),
                        f"{mode}: executor received {request['op']} before its {phase} record")
            if outcome in ("unexpected", "executor-mismatch"):
                require(result.get("refused") == outcome, f"{mode}: wrong refusal in {result}")
            else:
                require(result.get("counts", {}).get(outcome) == 2, f"{mode}: wrong outcome in {result.get('counts', result)}")
            entries = ledger_entries(root, ledger)
            require(entries is not None, f"{mode}: unreadable journal")
            marker = root / (ledger + ".lock")
            require((marker / "guard").is_file(), "the configured recoverable writer was not used")
            return operations, entries

        if lost_ack:
            sent, entries = run("drop-ack", "unavailable", ["submit"])
            require(all(entry["body"]["phase"] == "prepared" for entry in entries), "the dropped reply supplied a handle or evidence")
            replay, entries = run("finish", "passed", ["submit", "poll", "submit", "poll"])
            require(replay[0] == sent[0], "the restarted submission changed its key or request")
            require(sum(entry["kind"] == "evidence" for entry in entries) == 2, "recovery did not record two results")
            return

        submitted, entries = run("normal", "unavailable", ["submit", "poll", "submit", "poll"])
        kept = [entry["body"]["handle"] for entry in entries
                if entry["kind"] == "submission" and entry["body"]["phase"] == "accepted"]
        require(kept == [item["handle"] for item in submitted if item["op"] == "poll"], "the journal omitted an acknowledged handle")
        require(len(kept) == 2, "the journal lacks two independent handles")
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
        offline, afterward = run("unavailable", "unavailable", ["poll", "poll"])
        require([item["handle"] for item in offline] == kept and afterward == entries, "outage changed the pending journal")
        lost, entries = run("lose", "error", ["poll", "poll"])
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ledger-writer", default=os.environ.get("DODONA_LEDGER_WRITER"))
    parser.add_argument("--reference", action="store_true")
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
        cases = {label: partial(probe, *fixture, lost_ack=lost_ack, writer=writer) for label, lost_ack in RESTART_CASES.items()}
        cases["abrupt writer death preserves and unlocks saved handles"] = partial(probe, *fixture, lost_ack=False,
                                                                                   writer=writer, interrupt=True)
        cases["recoverable session must configure its writer"] = partial(probe_writer_required, *fixture)
    rejected = []
    for label, run in cases.items():
        try:
            run()
        except Mismatch as error:
            print(f"MISMATCH {label}: {error}")
            rejected.append(label)
        except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired, Unfinished) as error:
            print(f"UNFINISHED {label}: {error}")
            return 2
        else:
            print(f"match    {label}")
    print(json.dumps({"cases": len(cases), "matched": len(cases) - len(rejected), "all_matched": not rejected, "rejected": rejected, "unfinished": 0}))
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
