"""Exercise the Renovate qualification preview against committed Git fixtures.

    python .github/site/test_renovate_preview.py
"""

import pathlib
import subprocess
import tempfile
import unittest

from renovate_preview import preview


OLD = "1" * 40
NEW = "2" * 40
WORKFLOW = f"""jobs:
  checks:
    strategy:
      matrix:
        include:
          - system: linux
          - system: macos
          - system: windows
    steps:
      - uses: actions/setup-node@{OLD} # v7.1.0
        with:
          node-version: '24.23.0'
          package-manager-cache: false
"""


class RenovatePreviewTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = pathlib.Path(scratch.name)
        self.git("init", "--quiet")
        self.workflow = self.root / ".github/workflows/checks.yml"
        self.workflow.parent.mkdir(parents=True)
        self.workflow.write_text(WORKFLOW, encoding="utf-8")
        self.base = self.commit()
        self.updated = WORKFLOW.replace(OLD, NEW).replace("v7.1.0", "v7.2.0")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
             "-c", "commit.gpgSign=false", *args], cwd=self.root, text=True,
        ).strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "fixture")
        return self.git("rev-parse", "HEAD")

    def judge(self, text=None, *, identity=29139614, provenance=NEW, baseline_ready=True, pr_head=None):
        self.workflow.write_text(text or self.updated, encoding="utf-8")
        head = self.commit()
        pr = {
            "user": {"id": identity, "login": "renovate[bot]", "type": "Bot"},
            "head": {"sha": pr_head or head, "repo": {"full_name": "sloik/dodona"}},
            "base": {"ref": "main", "repo": {"full_name": "sloik/dodona"}},
        }
        return preview(self.root, self.base, head, pr, {"tag": "v7.2.0", "commit": provenance}, baseline_ready)

    def test_selects_smoke_checks_on_each_affected_platform(self):
        result = self.judge()
        self.assertEqual(result["profile"], "focused")
        self.assertEqual(result["platforms"], ["linux", "macos", "windows"])
        self.assertEqual(result["node_version"], "24.23.0")
        self.assertEqual(result["commit"], NEW)

    def test_requires_exact_bot_identity(self):
        self.assertEqual(self.judge(identity=789)["profile"], "full")

    def test_requires_exact_pr_head(self):
        self.assertEqual(self.judge(pr_head="e" * 40)["profile"], "full")

    def test_requires_upstream_provenance(self):
        self.assertEqual(self.judge(provenance="f" * 40)["profile"], "full")

    def test_requires_completed_base_checks(self):
        result = self.judge(baseline_ready=False)
        self.assertEqual(result["profile"], "full")
        self.assertIn("protected base", result["reason"])

    def test_rejects_mixed_workflow_change(self):
        result = self.judge(self.updated.replace("package-manager-cache: false", "package-manager-cache: true"))
        self.assertEqual(result["profile"], "full")

    def test_rejects_other_action_changes(self):
        result = self.judge(self.updated.replace("actions/setup-node", "actions/checkout"))
        self.assertEqual(result["profile"], "full")


if __name__ == "__main__":
    unittest.main()
