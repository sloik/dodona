"""Tests for process_metrics.py: the numbers it derives from recorded API responses (issue #320).

    python .github/site/test_process_metrics.py
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys
import subprocess
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("dodona_process_metrics", HERE / "process_metrics.py")
pm = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = pm
_spec.loader.exec_module(pm)

PR = {"number": 7, "title": "A change", "created_at": "2026-12-01T10:00:00Z", "merged_at": "2026-12-01T16:30:00Z",
      "head": {"ref": "argo/x"}}

ABANDONED = {"status": "completed", "conclusion": "cancelled", "runner_name": "", "runner_id": 0, "steps": []}
RAN = {"status": "completed", "conclusion": "success", "runner_name": "GitHub Actions 1", "runner_id": 5,
       "steps": [{"name": "s", "conclusion": "success"}]}


def run(run_id, created, attempt=1):
    return {"id": run_id, "created_at": created, "run_attempt": attempt}


class PrMetricsTests(unittest.TestCase):
    def test_hours_open_to_merge(self):
        row = pm.pr_metrics(PR, runs=[], jobs={}, commits=[], reviews=[])
        self.assertEqual(row["hours_to_merge"], 6.5)

    def test_runs_counted_only_while_the_pr_was_open(self):
        runs = [run(1, "2026-12-01T09:00:00Z"), run(2, "2026-12-01T11:00:00Z"), run(3, "2026-12-01T15:00:00Z"),
                run(4, "2026-12-01T17:00:00Z")]
        row = pm.pr_metrics(PR, runs=runs, jobs={}, commits=[], reviews=[])
        self.assertEqual(row["ci_runs"], 2)

    def test_reruns_are_attempts_after_the_first(self):
        runs = [run(1, "2026-12-01T11:00:00Z", attempt=3), run(2, "2026-12-01T12:00:00Z")]
        row = pm.pr_metrics(PR, runs=runs, jobs={}, commits=[], reviews=[])
        self.assertEqual(row["reruns"], 2)

    def test_jobs_that_never_got_a_runner_are_counted(self):
        runs = [run(1, "2026-12-01T11:00:00Z"), run(2, "2026-12-01T12:00:00Z")]
        jobs = {1: [ABANDONED, RAN, ABANDONED], 2: [RAN]}
        row = pm.pr_metrics(PR, runs=runs, jobs=jobs, commits=[], reviews=[])
        self.assertEqual(row["jobs_never_started"], 2)

    def test_a_run_cancelled_as_a_whole_counts_no_starved_jobs(self):
        # A newer push cancels the older run, and its queued jobs look exactly like starved ones.
        runs = [dict(run(1, "2026-12-01T11:00:00Z"), conclusion="cancelled"), dict(run(2, "2026-12-01T12:00:00Z"), conclusion="failure")]
        jobs = {1: [ABANDONED, ABANDONED], 2: [ABANDONED]}
        row = pm.pr_metrics(PR, runs=runs, jobs=jobs, commits=[], reviews=[])
        self.assertEqual(row["jobs_never_started"], 1)

    def test_a_starved_job_on_an_earlier_attempt_is_counted(self):
        # The jobs of every attempt are read: the job starved on attempt 1 and ran on attempt 2.
        runs = [dict(run(1, "2026-12-01T11:00:00Z", attempt=2), conclusion="success")]
        jobs = {1: [dict(ABANDONED, run_attempt=1), dict(RAN, run_attempt=2)]}
        row = pm.pr_metrics(PR, runs=runs, jobs=jobs, commits=[], reviews=[])
        self.assertEqual(row["jobs_never_started"], 1)

    def test_merge_commits_on_the_branch_are_counted(self):
        commits = [{"parents": [{}]}, {"parents": [{}, {}]}, {"parents": [{}, {}]}]
        row = pm.pr_metrics(PR, runs=[], jobs={}, commits=commits, reviews=[])
        self.assertEqual(row["main_merged_in"], 2)

    def test_review_rounds_and_wait_for_the_first(self):
        reviews = [{"submitted_at": "2026-12-01T14:00:00Z"}, {"submitted_at": "2026-12-01T12:30:00Z"},
                   {"submitted_at": None}]
        row = pm.pr_metrics(PR, runs=[], jobs={}, commits=[], reviews=reviews)
        self.assertEqual(row["reviews"], 2)
        self.assertEqual(row["hours_to_first_review"], 2.5)

    def test_no_review_gives_no_wait(self):
        row = pm.pr_metrics(PR, runs=[], jobs={}, commits=[], reviews=[])
        self.assertIsNone(row["hours_to_first_review"])


class SummaryTests(unittest.TestCase):
    def test_median_and_worst_ignore_missing_values(self):
        rows = [{"hours_to_merge": 2.0, "hours_to_first_review": None},
                {"hours_to_merge": 10.0, "hours_to_first_review": 1.0},
                {"hours_to_merge": 4.0, "hours_to_first_review": 3.0}]
        summary = pm.summarize(rows, ["hours_to_merge", "hours_to_first_review"])
        self.assertEqual(summary["hours_to_merge"], {"median": 4.0, "worst": 10.0, "of": 3})
        self.assertEqual(summary["hours_to_first_review"], {"median": 2.0, "worst": 3.0, "of": 2})

    def test_a_metric_with_no_values_says_so(self):
        summary = pm.summarize([{"hours_to_first_review": None}], ["hours_to_first_review"])
        self.assertEqual(summary["hours_to_first_review"], {"median": None, "worst": None, "of": 0})


class SelectionTests(unittest.TestCase):
    def test_only_prs_merged_inside_the_window(self):
        prs = [dict(PR, number=1, merged_at="2026-12-01T16:30:00Z"), dict(PR, number=2, merged_at=None),
               dict(PR, number=3, merged_at="2026-11-20T00:00:00Z")]
        chosen = pm.merged_between(prs, "2026-11-25T00:00:00Z", "2026-12-02T00:00:00Z")
        self.assertEqual([p["number"] for p in chosen], [1])


class WindowTests(unittest.TestCase):
    def test_runs_outside_the_window_are_not_read(self):
        runs = [run(1, "2026-12-01T09:00:00Z"), run(2, "2026-12-01T11:00:00Z"), run(3, "2026-12-01T17:00:00Z")]
        self.assertEqual([r["id"] for r in pm.runs_while_open(PR, runs)], [2])

    def test_an_until_without_a_zone_is_utc(self):
        self.assertEqual(pm.utc("2026-12-02T00:00:00"), pm.utc("2026-12-02T00:00:00Z"))


class ApiTests(unittest.TestCase):
    def test_a_failed_call_is_tried_again_once(self):
        done = subprocess.CompletedProcess([], 0, stdout="[[1, 2]]", stderr="")
        failed = subprocess.CalledProcessError(1, [], stderr="HTTP 502")
        with mock.patch.object(pm.subprocess, "run", side_effect=[failed, done]):
            self.assertEqual(pm.api("repos/x/y"), [1, 2])

    def test_a_call_that_fails_twice_names_the_call(self):
        failed = subprocess.CalledProcessError(1, [], stderr="HTTP 502")
        with mock.patch.object(pm.subprocess, "run", side_effect=[failed, failed]):
            with self.assertRaises(SystemExit) as stop:
                pm.api("repos/x/y")
        self.assertIn("repos/x/y", str(stop.exception))


class ReportTests(unittest.TestCase):
    def test_a_bar_in_a_title_does_not_break_the_table(self):
        rows = [dict(pm.pr_metrics(PR, runs=[], jobs={}, commits=[], reviews=[]), number=7, title="a | b")]
        line = [l for l in pm.report(rows, "2026-11-25T00:00:00Z", "2026-12-02T00:00:00Z").splitlines() if l.startswith("| #7")][0]
        self.assertEqual(line.count(" | "), len(pm.METRICS))


    def test_report_names_every_metric_and_pr(self):
        rows = [dict(pm.pr_metrics(PR, runs=[], jobs={}, commits=[], reviews=[]), number=7, title="A change")]
        text = pm.report(rows, "2026-11-25T00:00:00Z", "2026-12-02T00:00:00Z")
        for name in pm.METRICS:
            self.assertIn(name, text)
        self.assertIn("#7", text)
        self.assertIn("Numbers only", text)


if __name__ == "__main__":
    unittest.main()
