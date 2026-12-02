"""Exercise workflow evidence provenance and stale event refusals.

    python .github/site/test_renovate_shadow.py
"""

import unittest
from unittest.mock import patch

import renovate_shadow as shadow


BASE = "a" * 40
HEAD = "b" * 40
JOB = "lint"
WORKFLOW = 426770049


class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.run = {"id": 5, "workflow_id": WORKFLOW, "path": ".github/workflows/lint.yml",
                    "event": "push", "head_branch": "main", "head_sha": BASE, "check_suite_id": 7,
                    "status": "completed", "conclusion": "success"}
        self.job = {"id": 9, "name": JOB, "run_id": 5, "head_sha": BASE,
                    "status": "completed", "conclusion": "success"}
        self.check = dict(self.job, app={"id": 15368}, check_suite={"id": 7})

    def passes(self, *, extra_runs=(), extra_jobs=()):
        runs = [self.run, *extra_runs]
        jobs = [self.job, *extra_jobs]
        with patch.object(shadow, "api", side_effect=[{"total_count": len(runs), "workflow_runs": runs},
                                                     {"total_count": len(jobs), "jobs": jobs}]):
            return shadow.workflow_passed(BASE, "lint.yml", WORKFLOW, (JOB,), {9: self.check})

    def test_exact_push_and_job_count(self):
        self.assertTrue(self.passes())

    def test_refuses_a_dispatch_run(self):
        self.run["event"] = "workflow_dispatch"
        self.assertFalse(self.passes())

    def test_refuses_a_newer_unfinished_run(self):
        self.assertFalse(self.passes(extra_runs=(dict(self.run, id=6, status="in_progress", conclusion=None),)))

    def test_requires_the_matching_app_and_check_suite(self):
        self.check["app"] = {"id": 42}
        self.assertFalse(self.passes())
        self.check["app"] = {"id": 15368}
        self.check["check_suite"] = {"id": 42}
        self.assertFalse(self.passes())

    def test_refuses_duplicate_job_names(self):
        self.assertFalse(self.passes(extra_jobs=(dict(self.job, id=10),)))

    def test_refuses_cancelled_job(self):
        self.job["conclusion"] = "cancelled"
        self.assertFalse(self.passes())

    def test_old_event_does_not_fetch_any_git_objects(self):
        pr = {"state": "open", "base": {"ref": "main", "sha": "c" * 40}, "head": {"sha": HEAD}}
        with patch.object(shadow, "api", return_value=pr), patch.object(shadow.check_docs, "git") as git:
            self.assertEqual(shadow.shadow(shadow.ROOT, 1, BASE, HEAD)["profile"], "full")
        git.assert_not_called()

    def test_plan_is_invalidated_by_a_base_advance(self):
        repo = {"full_name": "sloik/dodona"}
        pr = {"state": "open", "base": {"ref": "main", "sha": BASE, "repo": repo},
              "head": {"sha": HEAD, "repo": repo}, "user": shadow.RENOVATE}
        receipt = {"base": BASE, "push_evidence_complete": True, "workflows": {"checks.yml": True}}
        git_results = [BASE.encode(), b"", HEAD.encode(), b"+      - uses: actions/setup-node@" +
                       b"d" * 40 + b" # v7.2.0\n"]
        with (patch.object(shadow, "api", return_value=pr),
              patch.object(shadow, "current_main", side_effect=[BASE, "c" * 40]),
              patch.object(shadow.check_docs, "git", side_effect=git_results),
              patch.object(shadow, "publisher_release", return_value={}),
              patch.object(shadow, "base_receipt", return_value=receipt),
              patch.object(shadow, "preview", return_value={"profile": "focused"})):
            report = shadow.shadow(shadow.ROOT, 1, BASE, HEAD)
        self.assertEqual(report["profile"], "full")
        self.assertIn("advanced", report["reason"])

    def test_rejects_an_incomplete_inventory(self):
        with self.assertRaises(ValueError):
            shadow.complete({"total_count": 2, "jobs": [self.job]}, "jobs")


if __name__ == "__main__":
    unittest.main()
