"""Read the project runner's historical journal for an enrolled queue job.

    python .github/site/queue_observation.py
"""

from __future__ import annotations

from decimal import Decimal
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

from queue_session import enroll, local_user_ids, owns_job, queue_response, unique_object


# systemd's manager messages for the start of a job and its two outcomes.
STARTING = "7d4958e842da4a758f6c1cdc7b36dcc5"
STARTED = "39f53479d3a045ac8e11786248231fbf"
FAILED = "be02cf6855d2428ba40df7e9d022f03d"
FIELDS = "MESSAGE_ID,UNIT,_PID,_UID,_BOOT_ID,JOB_ID,JOB_TYPE,JOB_RESULT,INVOCATION_ID"
MICROSECONDS = 1_000_000


def matches(pattern: str, value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def timestamp(record: dict, key: str) -> int:
    value = record.get(key)
    return int(value) if matches(r"[0-9]{1,20}", value) else -1


def assess(records: list[dict], unit: str, lower_us: int, upper_us: int) -> str | None:
    # Counting successful records alone would miss a second attempt that
    # fails after the sandbox process has already started.
    if not records:
        return "manager-records-absent"
    if len(records) > 2:
        return "manager-attempts-ambiguous"
    if len(records) != 2 or any(not isinstance(record, dict) for record in records):
        return "manager-pair-incomplete"
    start, success = records
    if any(record.get("UNIT") != unit or record.get("_PID") != "1" or record.get("_UID") != "0"
           or record.get("JOB_TYPE") != "start"
           or not lower_us <= timestamp(record, "__REALTIME_TIMESTAMP") <= upper_us
           for record in records):
        return "manager-pair-incomplete"
    job = start.get("JOB_ID")
    boot = start.get("_BOOT_ID")
    invocation = success.get("INVOCATION_ID")
    same_attempt = (
        start.get("MESSAGE_ID") == STARTING and success.get("MESSAGE_ID") == STARTED
        and success.get("JOB_RESULT") == "done"
        and matches(r"[0-9]{1,10}", job) and success.get("JOB_ID") == job
        and matches(r"[0-9a-f]{32}", boot) and success.get("_BOOT_ID") == boot
        and 0 <= timestamp(start, "__MONOTONIC_TIMESTAMP") < timestamp(success, "__MONOTONIC_TIMESTAMP")
    )
    if not same_attempt:
        return "manager-pair-incomplete"
    if not matches(r"[0-9a-f]{32}", invocation):
        return "manager-invocation-missing"
    if "INVOCATION_ID" in start and start["INVOCATION_ID"] != invocation:
        return "manager-pair-incomplete"
    return None


def journal_records(unit: str, lower_us: int, upper_us: int) -> tuple[list[dict], str | None]:
    since = lower_us // MICROSECONDS
    until = -(-upper_us // MICROSECONDS)
    try:
        result = subprocess.run(
            ["journalctl", "--system", "--no-pager", "--output=json", f"--output-fields={FIELDS}",
             f"--since=@{since}", f"--until=@{until}", "--lines=3", f"UNIT={unit}", "_PID=1", "_UID=0",
             f"MESSAGE_ID={STARTING}", f"MESSAGE_ID={STARTED}", f"MESSAGE_ID={FAILED}"],
            capture_output=True, timeout=15, check=False, env=dict(os.environ, LC_ALL="C"),
        )
    except (OSError, subprocess.TimeoutExpired):
        return [], "journal-query-unavailable"
    if result.returncode or result.stderr:
        detail = result.stderr.lower()
        if any(phrase in detail for phrase in (b"permission denied", b"insufficient permissions",
                                                b"not seeing messages from other users")):
            return [], "journal-access-denied"
        return [], "journal-query-unavailable"
    try:
        records = [json.loads(line, object_pairs_hook=unique_object) for line in result.stdout.splitlines()]
    except ValueError:
        return [], "journal-output-unreadable"
    return records, None


def job_bounds(row: dict) -> tuple[int, int] | None:
    submitted, finished = row.get("submitted"), row.get("finished")
    if row.get("status") != "completed" or not all(
        type(value) in (float, int) and 0 < value < 10**10 for value in (submitted, finished)
    ):
        return None
    if not 0 < finished - submitted <= 3600:
        return None
    return (math.floor(Decimal(str(submitted)) * MICROSECONDS),
            math.ceil(Decimal(str(finished)) * MICROSECONDS))


def observe(command: tuple[str, str, str], enrollment: dict, project: str) -> dict:
    report = {"scope": "historical-observation-feasibility", "enrolled_owner": False,
              "manager_start_pair": False, "diagnostic": "enrollment-unavailable"}
    if enrollment.get("project") != project or enroll(command, enrollment) is None:
        return report
    report["enrolled_owner"] = True
    report["diagnostic"] = "enrolled-row-unavailable"
    handle = enrollment["id"]
    row, _ = queue_response(command, "status", handle)
    ids = local_user_ids()
    if ids is None or not owns_job(row, handle, project, ids[0]) or row.get("digest") != enrollment["digest"]:
        return report
    bounds = job_bounds(row)
    if bounds is None:
        report["diagnostic"] = "historical-interval-unavailable"
        return report
    unit = f"tla-q-{handle}.service"
    records, diagnostic = journal_records(unit, *bounds)
    failure = diagnostic or assess(records, unit, *bounds)
    report["manager_start_pair"] = failure is None
    report["diagnostic"] = failure or "manager-start-pair-matched"
    return report


def main() -> int:
    try:
        site = json.loads(Path(__file__).with_name("executor.json").read_bytes(),
                          object_pairs_hook=unique_object)
        client, _, _, project = site["batch_command"][:4]
        command = (client, "--socket", os.environ["DODONA_OBSERVATION_SOCKET"])
        enrollment = json.loads(os.environ["DODONA_OBSERVATION_ENROLLMENT"],
                                object_pairs_hook=unique_object)
        if not isinstance(enrollment, dict):
            raise ValueError("enrollment must be an object")
        report = observe(command, enrollment, project)
    except (KeyError, OSError, TypeError, ValueError, subprocess.TimeoutExpired):
        print('{"scope":"historical-observation-feasibility","status":"unavailable","diagnostic":"configuration-unavailable"}')
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0 if report["manager_start_pair"] else 1


if __name__ == "__main__":
    sys.exit(main())
