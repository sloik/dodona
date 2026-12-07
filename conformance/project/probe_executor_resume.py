"""Judge the persistent executor fixture across separate protocol sessions.

    python conformance/project/probe_executor_resume.py [--schema-check] [--fixture PATH]

The test replaces the executor process between requests. Only its store
survives. The probe reads wire replies and simulated start records. The
fixture never executes a submitted command. Exit 1 means a named mismatch, and 2 means the
probe could not finish.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from check_examples import protocol_validator  # noqa: E402

FIXTURE = Path(__file__).with_name("fixture_executor.py")
KEY = "sha256:" + "1" * 64
NEXT_KEY = "sha256:" + "2" * 64
RUN = {"program": {"tool": "checker", "path": "bin/check"}, "args": [], "inputs": [], "outputs": [],
       "limits": {"wall_ms": 1000, "output_bytes": 4096}, "platform": {"os": "linux", "arch": "x86_64"},
       "tools": [{"name": "checker", "digest": "sha256:" + "a" * 64}]}
HELLO = {"type": "hello", "protocol": ["0.2"], "echo": "fixture é",
         "limits": {"max_line_bytes": 1048576, "deadline_ms": 10000}}


class Mismatch(Exception):
    pass


def require(condition: bool, detail: str) -> None:
    if not condition:
        raise Mismatch(detail)


def exchange(fixture: Path, store: Path, mode: str, op: dict, validator, *, drop: bool = False) -> dict:
    request = {"type": "request", "id": "1", "deadline_ms": 10000, "capability": "run.submit", "body": op}
    messages = [HELLO, request, {"type": "shutdown"}]
    wire = "".join(json.dumps(message, ensure_ascii=False) + "\n" for message in messages).encode("utf-8")
    process = subprocess.run([sys.executable, str(fixture), str(store), mode],
                             input=wire, capture_output=True, check=True, timeout=10)
    replies = [json.loads(line) for line in process.stdout.splitlines()]
    require(len(replies) == (1 if drop else 2), f"unexpected number of replies in {mode}")
    manifest = replies[0]
    require(manifest.get("type") == "manifest" and manifest.get("echo") == HELLO["echo"], "the manifest does not echo hello")
    require(manifest["manifest"].get("capabilities") == [{"capability": "run.submit"}], "executor capability missing")
    if validator is not None:
        for message in messages + replies:
            require(validator.is_valid(message), f"message refused by the schema: {message!r}")
    if drop:
        return {}
    reply = replies[1]
    require(reply.get("id") == request["id"], "reply names the wrong request")
    if reply.get("type") == "error":
        return {"error": reply.get("code")}
    require(reply.get("type") == "result" and reply.get("capability") == "run.submit", "unexpected executor reply")
    return reply["body"]


def submission(key: str = KEY, run: dict = RUN) -> dict:
    return {"op": "submit", "key": key, "run": run}


def accepted(reply: dict) -> str:
    handle = reply.get("handle")
    require(set(reply) == {"handle"} and isinstance(handle, str) and bool(handle), "submission did not return a handle")
    return handle


def loss_case(send, _store: Path) -> None:
    old = accepted(send("normal", submission()))
    poll = {"op": "poll", "handle": old}
    require(send("normal", poll) == {"state": "running"}, "a saved handle did not resume")
    require(send("unavailable", poll) == {"error": "unavailable"}, "a disconnected backend reported a terminal result")
    require(send("normal", poll) == {"state": "running"}, "the unavailable session changed the stored run")
    lost = {"state": "lost", "handle": old}
    require(send("lose", poll) == lost, "the executor did not confirm loss of the exact handle")
    require(send("normal", poll) == lost, "confirmed loss disappeared after restart")
    require(accepted(send("normal", submission())) == old, "replaying a lost key created another handle")
    require(accepted(send("normal", submission(NEXT_KEY))) != old, "a new submission key reused the lost handle")


def simulated_starts(store: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(f"{store.as_uri()}?mode=ro", uri=True)) as connection:
        return connection.execute("SELECT key, handle FROM starts ORDER BY rowid").fetchall()


def replay_case(send, store: Path) -> None:
    send("drop-ack", submission(), drop=True)
    require(send("normal", submission(run=dict(RUN, args=["changed"]))) == {"error": "submission-conflict"},
            "the acceptance did not survive the dropped reply")
    first = accepted(send("normal", submission()))
    second = accepted(send("normal", submission()))
    require(first == second, "the same key created a second handle after restart")
    require(simulated_starts(store) == [(KEY, first)], "replay did not preserve the expected simulated starts")
    require(send("normal", {"op": "poll", "handle": first}) == {"state": "running"}, "the replayed handle was not usable")


def finished_case(send, _store: Path) -> None:
    handle = accepted(send("normal", submission()))
    poll = {"op": "poll", "handle": handle}
    result = send("finish", poll)
    require(result.get("state") == "finished" and result.get("report", {}).get("handle") == handle, "completion used the wrong handle")
    require(result["report"].get("end") == "exited" and result["report"].get("exit_status") == 0, "completion had no exit result")
    require(send("lose", poll) == result, "a later loss replaced a completed report")
    require(send("normal", poll) == result, "the completed report disappeared after restart")
    require(send("lose", {"op": "poll", "handle": handle + "-unknown"}) == {"error": "unknown-handle"},
            "an unknown handle was treated as confirmed loss")


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--schema-check", action="store_true", help="validate every request and reply against the wire schema")
    cli.add_argument("--fixture", type=Path, default=FIXTURE, help="test a different fixture source")
    args = cli.parse_args()
    checks = {"acceptance survives a dropped reply": replay_case,
              "loss is tied to a durable handle": loss_case,
              "finished and unknown handles stay distinct": finished_case}
    rejected = []
    try:
        validator = protocol_validator("messages.schema.json") if args.schema_check else None
        for name, check in checks.items():
            with tempfile.TemporaryDirectory() as work:
                store = Path(work) / "executor.db"

                def send(mode, op, *, drop=False):
                    return exchange(args.fixture, store, mode, op, validator, drop=drop)

                try:
                    check(send, store)
                except Mismatch as error:
                    rejected.append(name)
                    print(f"MISMATCH {name}: {error}")
                else:
                    print(f"match    {name}")
    except (ImportError, OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(f"UNFINISHED {error}")
        return 2
    print(json.dumps({"cases": len(checks), "matched": len(checks) - len(rejected), "rejected": rejected, "unfinished": 0}))
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
