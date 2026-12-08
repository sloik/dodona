"""Check which journal records establish historical probe feasibility.

    python .github/site/test_queue_observation.py
"""

from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from queue_observation import assess, journal_records, observe


UNIT = "tla-q-" + "a" * 32 + ".service"
BOOT = "b" * 32
INVOCATION = "c" * 32
STARTING = "7d4958e842da4a758f6c1cdc7b36dcc5"
STARTED = "39f53479d3a045ac8e11786248231fbf"
FAILED = "be02cf6855d2428ba40df7e9d022f03d"


def event(message, timestamp, **overrides):
    record = {
        "MESSAGE_ID": message,
        "UNIT": UNIT,
        "_PID": "1",
        "_UID": "0",
        "_BOOT_ID": BOOT,
        "JOB_ID": "42",
        "JOB_TYPE": "start",
        "__MONOTONIC_TIMESTAMP": str(timestamp),
        "__REALTIME_TIMESTAMP": str(1_000_000 + timestamp),
    }
    record.update(overrides)
    return record


class QueueObservationTests(unittest.TestCase):
    def setUp(self):
        self.start = event(STARTING, 10)
        self.success = event(STARTED, 20, INVOCATION_ID=INVOCATION, JOB_RESULT="done")

    def assess(self, records):
        return assess(records, UNIT, 1_000_000, 2_000_000)

    def test_exact_system_manager_start_and_completion(self):
        self.assertIsNone(self.assess([self.start, self.success]))

    def test_later_failed_attempt_with_the_same_invocation_is_visible(self):
        later = [
            event(STARTING, 30, JOB_ID="43", INVOCATION_ID=INVOCATION),
            event(FAILED, 40, JOB_ID="43", INVOCATION_ID=INVOCATION, JOB_RESULT="failed"),
        ]
        self.assertEqual(self.assess([self.start, self.success, *later]), "manager-attempts-ambiguous")


    def test_incomplete_or_unattributed_records_do_not_observe_the_pair(self):
        for records in (
            [],
            [self.success],
            [self.start, dict(self.success, _UID="1000")],
            [self.start, dict(self.success, _PID="2")],
            [self.start, dict(self.success, UNIT="other.service")],
            [self.start, dict(self.success, _BOOT_ID="d" * 32)],
            [self.start, dict(self.success, JOB_ID="43")],
            [self.start, dict(self.success, INVOCATION_ID=None)],
            [dict(self.start, INVOCATION_ID="e" * 32), self.success],
            [self.start, dict(self.success, __REALTIME_TIMESTAMP="2000001")],
            [self.start, dict(self.success, __MONOTONIC_TIMESTAMP="9")],
        ):
            with self.subTest(records=records):
                self.assertIsNotNone(self.assess(records))

    def test_query_is_read_only_and_for_the_enrolled_job(self):
        enrollment = {"id": "a" * 32, "digest": "b" * 64, "project": "test/project"}
        row = dict(enrollment, uid=1234, status="completed", submitted=1, finished=2)
        command = ("queue-client", "--socket", "local-queue")
        with (
            patch("queue_session.local_user_ids", return_value=(1234, 1234)),
            patch("queue_observation.local_user_ids", return_value=(1234, 1234)),
            patch("queue_session.queue_response", return_value=(row, "")) as first,
            patch("queue_observation.queue_response", return_value=(row, "")) as second,
            patch("queue_observation.journal_records", return_value=([self.start, self.success], None)) as journal,
        ):
            report = observe(command, enrollment, "test/project")
        first.assert_called_once_with(command, "status", enrollment["id"])
        second.assert_called_once_with(command, "status", enrollment["id"])
        journal.assert_called_once_with(UNIT, 1_000_000, 2_000_000)
        self.assertEqual(report, {"scope": "historical-observation-feasibility",
                                  "enrolled_owner": True, "manager_start_pair": True,
                                  "diagnostic": "manager-start-pair-matched"})

    def test_refused_enrollment_does_not_read_journal(self):
        enrollment = {"project": "test/project"}
        with (
            patch("queue_observation.enroll", return_value=None),
            patch("queue_observation.journal_records") as journal,
        ):
            report = observe(("queue-client", "--socket", "local-queue"), enrollment, "test/project")
        journal.assert_not_called()
        self.assertFalse(report["enrolled_owner"])
        self.assertFalse(report["manager_start_pair"])


    def test_an_incomplete_start_needs_an_invocation_identity(self):
        missing = dict(self.success)
        del missing["INVOCATION_ID"]
        self.assertEqual(self.assess([self.start, missing]), "manager-invocation-missing")
        self.assertEqual(self.assess([]), "manager-records-absent")

    def test_journal_access_refusal_is_distinct_from_a_readable_empty_interval(self):
        calls = [
            CompletedProcess([], 1, b"", b"No journal files were opened due to insufficient permissions."),
            CompletedProcess([], 0, b"", b""),
        ]
        with patch("queue_observation.subprocess.run", side_effect=calls) as query:
            denied = journal_records(UNIT, 1_000_000, 2_000_000)
            empty = journal_records(UNIT, 1_000_000, 2_000_000)
        self.assertEqual([call.kwargs.get("env", {}).get("LC_ALL") for call in query.call_args_list],
                         ["C", "C"])
        self.assertEqual(denied, ([], "journal-access-denied"))
        self.assertEqual(empty, ([], None))


if __name__ == "__main__":
    unittest.main()
