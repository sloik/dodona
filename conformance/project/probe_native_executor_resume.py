"""Check restart of a native host connected to the persistent protocol fixture.

    python conformance/project/probe_native_executor_resume.py -- <kernel> run
"""
from __future__ import annotations

import json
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


def probe(command: list[str], case: dict, site: dict, *, lost_ack: bool) -> None:
    with tempfile.TemporaryDirectory() as work:
        request, _, root, aux = set_up(case, site, Path(work))
        asked = dict(json.loads(request), executor_transport="session")
        ledger = asked["ledger"]
        (root / "capture.txt").touch()
        store, record = aux / "state.db", aux / "executor-wire.jsonl"

        asked["submission_executor"] = read_store_identity(store)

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


def main() -> int:
    if sys.argv[1:2] != ["--"] or not sys.argv[2:]:
        print(__doc__)
        return 2
    spec = json.loads(CASES.read_text(encoding="utf-8"))
    case = next(item for item in spec["cases"] if item["name"] == "both obligations checked and recorded")
    rejected = []
    for label, lost_ack in RESTART_CASES.items():
        try:
            probe(sys.argv[2:], case, spec["site"], lost_ack=lost_ack)
        except Mismatch as error:
            print(f"MISMATCH {label}: {error}")
            rejected.append(label)
        except (OSError, ValueError, Unfinished) as error:
            print(f"UNFINISHED {label}: {error}")
            return 2
        else:
            print(f"match    {label}")
    print(json.dumps({"cases": 2, "matched": 2 - len(rejected), "all_matched": not rejected, "rejected": rejected, "unfinished": 0}))
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
