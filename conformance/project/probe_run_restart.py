"""Probe the pre-send submission journal before the batch executor can answer.

    python conformance/project/probe_run_restart.py -- <kernel> run

Each phase ends the tested kernel after the fixture executor shows receipt. The
executor marks whether it accepted the batch before the kernel stopped. The
probe reads the ledger before sending any further work. It then invokes a fresh
kernel with the same project and measures the requests and evidence. This
legacy batch probe has no way to supply a durable executor handle.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import canonical  # noqa: E402
import run_status_cases as status_cases  # noqa: E402
from run_run_cases import CASES, batches, ledger_entries, set_up  # noqa: E402


def interrupt(command: list[str], input_bytes: bytes, marker: Path) -> dict:
    release = marker.with_name("restart-release")
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
        try:
            child.stdin.write(input_bytes)
            child.stdin.close()
            deadline = time.monotonic() + 10
            while not marker.is_file():
                if child.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f"kernel did not reach the fixture barrier (exit {child.poll()})")
                time.sleep(0.02)
            observation = json.loads(marker.read_text(encoding="utf-8"))
            if child.poll() is not None:
                raise RuntimeError("kernel ended before the interruption could be injected")
            return observation
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
            release.touch()


def preparation(executor: str, request: dict) -> dict:
    request_identity = canonical.identity(request)
    key = canonical.identity({"executor": executor, "request_identity": request_identity})
    return {"phase": "prepared", "run_key": request["run_key"], "executor": executor,
            "request_identity": request_identity, "submission_key": key}



def probe(command: list[str], case: dict, site: dict, phase: str) -> dict:
    with tempfile.TemporaryDirectory() as work:
        settings = {"restart_probe": phase, "run_ledger": case.get("run_ledger", "l/run.ledger")}
        executor = "sha256:" + "a" * 64
        case = dict(case, executor=settings, run_input_edit=[[["submission_executor"], executor]])
        input_bytes, _, root, aux = set_up(case, site, Path(work))
        ledger = json.loads(input_bytes)["ledger"]
        observed = interrupt(command, input_bytes, aux / "restart-barrier.json")
        requested = observed["received"]
        accepted = observed.get("accepted", [])
        if observed["phase"] != phase or len(requested) != 2 or len(set(requested)) != len(requested):
            raise RuntimeError("fixture did not observe the two distinct submitted runs")
        if accepted != (requested if phase == "after-acceptance" else []):
            raise RuntimeError("fixture did not establish the requested acceptance boundary")
        at_receipt = ledger_entries(aux, "restart-ledger")
        before = ledger_entries(root, ledger)
        if at_receipt is None or before is None:
            raise RuntimeError("submission ledger was corrupt at receipt or at interruption")
        wanted = [preparation(executor, item) for item in batches(aux)[0]["runs"]]
        journalled = [entry["body"] for entry in at_receipt if entry["kind"] == "submission"]
        (aux / "executor.json").write_text("{}", encoding="utf-8")
        resumed = status_cases.answer(command, input_bytes, f"{phase} restarted kernel", timeout=30)
        after = ledger_entries(root, ledger)
        if after is None:
            raise RuntimeError("submission ledger was corrupt after restart")
        problems = []
        if journalled != wanted:
            problems.append("the executor received run keys without matching durable preparations")
        if any(entry["kind"] == "evidence" for entry in before):
            problems.append("evidence was written before any executor reply")
        sent_again = [item["run_key"] for batch in batches(aux)[1:] for item in batch["runs"]]
        if sorted(sent_again) != sorted(requested):
            problems.append("restart changed or omitted the original run keys")
        if any(entry["body"] not in wanted for entry in after if entry["kind"] == "submission"):
            problems.append("restart changed the submission identity for an unchanged request")
        if resumed.get("counts", {}).get("passed") != 2 or sum(entry["kind"] == "evidence" for entry in after) != 2:
            problems.append("restart did not record both completed checks")
        return {"case": phase, "received": requested, "accepted": accepted,
                "prepared_at_receipt": journalled, "sent_after_restart": sent_again, "problems": problems}


def main() -> int:
    if sys.argv[1:2] != ["--"] or not sys.argv[2:]:
        print(__doc__)
        return 2
    spec = json.loads(CASES.read_text(encoding="utf-8"))
    case = next(item for item in spec["cases"] if item["name"] == "a batch that did not end gives unavailable")
    rejected = []
    for phase in ("before-acceptance", "after-acceptance"):
        try:
            outcome = probe(sys.argv[2:], case, spec["site"], phase)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, status_cases.Unfinished) as error:
            print(f"UNFINISHED {phase}: {error}")
            return 2
        if outcome["problems"]:
            rejected.append(phase)
        print(json.dumps(outcome))
    print(json.dumps({"cases": 2, "matched": 2 - len(rejected), "rejected": rejected, "unfinished": 0}))
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
