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
REQUIRED_CHECKS = [
    {"context": name, "integration_id": 15368}
    for name in ("checks (macos)", "checks (linux)", "checks (windows)",
                 "planted defects (first kernel)", "planted defects (second kernel)", "lint", "first run",
                 "documents follow code (judged by main)", "metrics only go up (judged by main)")
]
BRANCH = {"protected": True, "commit": {"sha": BASE}, "protection": {
    "enabled": False, "required_status_checks": {"checks": [], "contexts": [], "enforcement_level": "off"}}}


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
                                                     {"total_count": len(jobs), "jobs": jobs},
                                                     {"total_count": 1, "check_runs": [self.check]}]):
            return shadow.workflow_passed(BASE, "lint.yml", WORKFLOW, (JOB,))

    def test_exact_push_and_job_count(self):
        self.assertTrue(self.passes())

    def test_reads_check_contexts_from_the_exact_push_suite(self):
        with patch.object(shadow, "api", side_effect=[
            {"total_count": 1, "workflow_runs": [self.run]},
            {"total_count": 1, "jobs": [self.job]},
            {"total_count": 1, "check_runs": [self.check]},
        ]) as api:
            self.assertTrue(shadow.workflow_passed(BASE, "lint.yml", WORKFLOW, (JOB,)))
        api.assert_any_call(shadow.REPOSITORY, "check-suites/7/check-runs", filter="all", per_page=100)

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

    def test_workflow_only_runs_on_the_protected_project_branch(self):
        workflow = shadow.ROOT / ".github" / "workflows" / "renovate-shadow.yml"
        guard = (f"github.repository == '{shadow.REPOSITORY}' && "
                 "github.ref == 'refs/heads/main' && github.ref_protected")
        self.assertIn(f"\n    if: {guard}\n", workflow.read_text(encoding="utf-8"))

    def test_current_main_requires_explicit_protection(self):
        branch = {"protected": True, "commit": {"sha": BASE}}
        with patch.object(shadow, "api", return_value=branch) as api:
            self.assertEqual(shadow.current_main(), BASE)
        api.assert_called_once_with(shadow.REPOSITORY, "branches/main")
        for protection in ({"protected": False}, {"protected": "true"}, {}):
            with self.subTest(protection=protection):
                with patch.object(shadow, "api", return_value={"commit": {"sha": BASE}, **protection}):
                    self.assertIsNone(shadow.current_main())

    def required_checks(self, checks=REQUIRED_CHECKS, *, branch=BRANCH, other_rules=()):
        rule = {"type": "required_status_checks", "parameters": {"required_status_checks": checks}}
        with patch.object(shadow, "api", side_effect=[branch, [rule, *other_rules]]):
            return shadow.supported_required_checks(BASE)

    def test_live_rules_require_the_expected_actions_checks(self):
        self.assertTrue(self.required_checks())
        self.assertFalse(self.required_checks(REQUIRED_CHECKS[1:]))
        self.assertFalse(self.required_checks([dict(REQUIRED_CHECKS[0], integration_id=42), *REQUIRED_CHECKS[1:]]))
        self.assertFalse(self.required_checks(REQUIRED_CHECKS[:6]))  # this script's list, before it had the two judges (issue 496)

    def test_live_rules_refuse_classic_protection_and_required_workflows(self):
        classic = dict(BRANCH, protection=dict(BRANCH["protection"], enabled=True))
        self.assertFalse(self.required_checks(branch=classic))
        self.assertFalse(self.required_checks(other_rules=[{"type": "workflows"}]))

    def test_live_rules_refuse_an_inventory_that_could_have_more_pages(self):
        self.assertFalse(self.required_checks(other_rules=[{"type": "deletion"}] * 99))

    def test_open_scan_discards_focused_reports_when_rules_change(self):
        repo = {"full_name": shadow.REPOSITORY}
        pr = {"number": 2, "state": "open", "base": {"ref": "main", "sha": BASE, "repo": repo},
              "head": {"sha": HEAD, "repo": repo}, "user": shadow.RENOVATE}
        rules = [{"type": "required_status_checks", "parameters": {"required_status_checks": [
            *REQUIRED_CHECKS, {"context": "an additional required check", "integration_id": 15368},
        ]}}]
        with (patch.object(shadow, "api", side_effect=[BRANCH, [pr], [pr], BRANCH, BRANCH, rules]),
              patch.object(shadow.check_docs, "git", return_value=BASE.encode()),
              patch.object(shadow, "report", return_value={"pr": 2, "head": HEAD, "profile": "focused"})):
            result = shadow.scan_open(shadow.ROOT, BASE)
        self.assertEqual(result["profile"], "full")
        self.assertIn("required checks", result["reason"])
        self.assertNotIn("renovate", result)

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

    def test_open_scan_checks_only_authenticated_renovate(self):
        prs = [{"number": 1, "user": {"login": "manual"}},
               {"number": 2, "user": shadow.RENOVATE, "head": {"sha": HEAD}}]
        with (patch.object(shadow, "current_main", return_value=BASE),
              patch.object(shadow.check_docs, "git", return_value=BASE.encode()),
              patch.object(shadow, "api", return_value=prs),
              patch.object(shadow, "report", return_value={"profile": "full"}) as report):
            self.assertEqual(shadow.scan_open(shadow.ROOT, BASE), {"base": BASE, "renovate": [{"profile": "full"}]})
        report.assert_called_once_with(shadow.ROOT, 2, BASE, HEAD)

    def test_open_scan_discards_reports_if_main_advances(self):
        repo = {"full_name": "sloik/dodona"}
        pr = {"number": 2, "state": "open", "base": {"ref": "main", "sha": BASE, "repo": repo},
              "head": {"sha": HEAD, "repo": repo}, "user": shadow.RENOVATE}
        with (patch.object(shadow, "current_main", side_effect=[BASE, "c" * 40]),
              patch.object(shadow.check_docs, "git", return_value=BASE.encode()),
              patch.object(shadow, "api", return_value=[pr]),
              patch.object(shadow, "report", return_value={"pr": 2, "head": HEAD, "profile": "focused"})):
            result = shadow.scan_open(shadow.ROOT, BASE)
        self.assertEqual(result["profile"], "full")
        self.assertIn("main advanced", result["reason"])
        self.assertNotIn("renovate", result)

    def test_open_scan_discards_reports_if_a_focused_pr_advances(self):
        repo = {"full_name": "sloik/dodona"}
        pr = {"number": 2, "state": "open", "base": {"ref": "main", "sha": BASE, "repo": repo},
              "head": {"sha": HEAD, "repo": repo}, "user": shadow.RENOVATE}
        later = dict(pr, head={"sha": "c" * 40, "repo": repo})
        with (patch.object(shadow, "current_main", return_value=BASE),
              patch.object(shadow.check_docs, "git", return_value=BASE.encode()),
              patch.object(shadow, "api", side_effect=[[pr], [later]]),
              patch.object(shadow, "report", return_value={"pr": 2, "head": HEAD, "profile": "focused"})):
            result = shadow.scan_open(shadow.ROOT, BASE)
        self.assertEqual(result["profile"], "full")
        self.assertIn("pull request changed", result["reason"])
        self.assertNotIn("renovate", result)

    def test_open_scan_discards_reports_if_main_loses_protection(self):
        repo = {"full_name": shadow.REPOSITORY}
        pr = {"number": 2, "state": "open", "base": {"ref": "main", "sha": BASE, "repo": repo},
              "head": {"sha": HEAD, "repo": repo}, "user": shadow.RENOVATE}
        branch = {"protected": True, "commit": {"sha": BASE}}
        with (patch.object(shadow, "api", side_effect=[branch, [pr], [pr], dict(branch, protected=False)]),
              patch.object(shadow.check_docs, "git", return_value=BASE.encode()),
              patch.object(shadow, "report", return_value={"pr": 2, "head": HEAD, "profile": "focused"})):
            result = shadow.scan_open(shadow.ROOT, BASE)
        self.assertEqual(result["profile"], "full")
        self.assertEqual(result["reason"], "GitHub no longer reports a protected main.")
        self.assertNotIn("renovate", result)

    def test_open_scan_refuses_a_stale_checkout(self):
        with (patch.object(shadow, "current_main", return_value=BASE),
              patch.object(shadow.check_docs, "git", return_value=b"c" * 40),
              patch.object(shadow, "api") as api):
            self.assertEqual(shadow.scan_open(shadow.ROOT, BASE)["profile"], "full")
        api.assert_not_called()

    def test_rejects_an_incomplete_inventory(self):
        with self.assertRaises(ValueError):
            shadow.complete({"total_count": 2, "jobs": [self.job]}, "jobs")


if __name__ == "__main__":
    unittest.main()
