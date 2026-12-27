"""A persistent executor fixture that speaks the draft run.submit capability.

    python conformance/project/fixture_executor.py STORE MODE

Each process shares the supplied store. The mode controls acceptance without
a reply, unavailability, or a terminal transition on poll. The fixture
exercises protocol and persistence without starting any submitted program.
Its reports say `best-effort` of the store's first run and `enforced` of every
later one, so a reader has two words to weigh.
"""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import canonical  # noqa: E402
import ledger  # noqa: E402
from host import strict_load  # noqa: E402

MANIFEST = {
    "protocol": "0.2", "name": "fixture.executor", "version": "1.0.0",
    "capabilities": [{"capability": "run.submit"}], "tools": [], "trusted_base": [],
}


def submit(store: sqlite3.Connection, body: dict) -> dict:
    run = canonical.encode(body["run"])
    with store:
        key = body["key"]
        inserted = store.execute("INSERT INTO jobs VALUES (?, ?, ?, 'running') ON CONFLICT(key) DO NOTHING",
                                 (key, uuid.uuid4().hex, run)).rowcount
        handle, stored = store.execute("SELECT handle, run FROM jobs WHERE key = ?", (key,)).fetchone()
        if inserted:
            store.execute("INSERT INTO starts VALUES (?, ?)", (key, handle))
    if stored != run:
        return {"code": "submission-conflict"}
    return {"body": {"handle": handle}}


def poll(store: sqlite3.Connection, body: dict, mode: str) -> dict:
    handle = body["handle"]
    earliest = store.execute("SELECT handle FROM jobs ORDER BY rowid LIMIT 1").fetchone() == (handle,)
    transition = {"lose": "lost", "finish": "finished"}.get(mode)
    if body["op"] == "cancel":
        transition = "cancelled"
    with store:
        if mode == "finish-first" and earliest:
            transition = "finished"
        if transition is not None:
            store.execute("UPDATE jobs SET state = ? WHERE handle = ? AND state = 'running'", (transition, handle))
        row = store.execute("SELECT run, state FROM jobs WHERE handle = ?", (handle,)).fetchone()
    if row is None:
        return {"code": "unknown-handle"}
    raw, state = row
    if state == "running":
        if mode == "wrong-loss":
            return {"body": {"state": "lost", "handle": handle + "-wrong"}}
        if mode != "extra-finished-field" and not mode.startswith(("malformed-report-", "mismatched-report-")):
            return {"body": {"state": state}}
        state = "finished"
    if state == "lost":
        return {"body": {"state": "lost", "handle": handle}}
    run = json.loads(raw)
    report = {
        "handle": handle, "end": "cancelled" if state == "cancelled" else "exited",
        "platform": run["platform"], "tools_ran": run["tools"], "isolation": "best-effort" if earliest else "enforced",
        "captured_output": {"path": "capture.txt", "identity": "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},
        "outputs": [],
    }
    if state == "finished":
        report["exit_status"] = 0
    reply = {"state": state, "report": report}
    if mode == "extra-finished-field":
        reply["note"] = "unexpected field"

    if mode == "malformed-report-extra-field":
        report["note"] = "unexpected field"
    elif mode == "malformed-report-no-exit":
        report.pop("exit_status")
    elif mode == "malformed-report-isolation":
        report["isolation"] = False
    elif mode == "malformed-report-capture":
        report["captured_output"]["note"] = "unexpected field"
    elif mode == "mismatched-report-platform":
        other = "x86_64" if run["platform"]["arch"] == "aarch64" else "aarch64"
        report["platform"] = dict(run["platform"], arch=other)
    elif mode == "mismatched-report-tool-digest":
        tool = report["tools_ran"][0]
        digest = tool["digest"]
        tool["digest"] = digest[:-1] + ("1" if digest[-1] == "0" else "0")
    return {"body": reply}


def store_identity(store: sqlite3.Connection) -> str:
    with store:
        store.execute("CREATE TABLE IF NOT EXISTS instance (slot INTEGER PRIMARY KEY, identity TEXT NOT NULL)")
        store.execute("INSERT OR IGNORE INTO instance VALUES (1, ?)", (canonical.identity(uuid.uuid4().hex),))
        return store.execute("SELECT identity FROM instance WHERE slot = 1").fetchone()[0]


def serve(store: sqlite3.Connection, mode: str, requests: tuple[Path, Path] | None) -> None:
    manifest = dict(MANIFEST)
    if mode != "missing-store-identity":
        manifest["x-run-submit-store"] = store_identity(store)
    for raw in sys.stdin.buffer:
        message = strict_load(raw)
        kind = message["type"]
        if kind == "shutdown":
            return
        if kind == "hello":
            answer = {"type": "manifest", "echo": message["echo"], "manifest": manifest}
        elif kind == "request":
            body = message["body"]
            if requests is not None:
                record_name, journal = requests
                entries = [entry["body"] for entry in ledger.read(journal)["entries"] if entry["kind"] == "submission"]
                with record_name.open("a", encoding="utf-8") as record:
                    record.write(json.dumps({"request": body, "journal": entries}) + "\n")
            if message["capability"] != "run.submit":
                result = {"code": "unsupported"}
            elif mode == "unavailable":
                result = {"code": "unavailable"}
            elif body["op"] == "submit":
                result = submit(store, body)
                if mode == "drop-ack" and "body" in result:
                    return
            elif body["op"] in ("poll", "cancel"):
                result = poll(store, body, mode)
            else:
                result = {"code": "unsupported"}
            if "code" in result:
                answer = {"type": "error", "id": message["id"], "code": result["code"], "detail": result["code"]}
            else:
                answer = {"type": "result", "id": message["id"], "capability": "run.submit", **result}
        else:
            raise ValueError(f"unexpected message type {kind!r}")
        sys.stdout.buffer.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()


def main() -> int:
    store_name, mode, *record = sys.argv[1:]
    with closing(sqlite3.connect(store_name, timeout=5)) as store:
        store.execute("PRAGMA synchronous=FULL")
        store.execute("CREATE TABLE IF NOT EXISTS jobs (key TEXT PRIMARY KEY, handle TEXT NOT NULL UNIQUE, "
                      "run TEXT NOT NULL, state TEXT NOT NULL)")
        store.execute("CREATE TABLE IF NOT EXISTS starts (key TEXT NOT NULL, handle TEXT NOT NULL)")
        serve(store, mode, (Path(record[0]), Path(record[1])) if record else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
