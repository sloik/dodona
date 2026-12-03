"""Exercise the Renovate qualification preview against committed Git fixtures.

    python .github/site/test_renovate_preview.py
"""

import pathlib
import re
import subprocess
import tempfile
import unittest

from renovate_preview import preview


OLD = "1" * 40
NEW = "2" * 40
WORKFLOW = """jobs:
  checks:
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        include:
          - system: linux
            os: ubuntu-26.04
          - system: macos
            os: macos-26
          - system: windows
            os: windows-2025
    steps:
      - uses: actions/setup-node@{OLD} # v7.1.0
        with:
          node-version: '24.23.0'
          package-manager-cache: false
""".replace("{OLD}", OLD)


class RenovatePreviewTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = pathlib.Path(scratch.name)
        self.git("init", "--quiet")
        self.git("config", "core.autocrlf", "false")
        self.workflow = self.root / ".github/workflows/checks.yml"
        self.workflow.parent.mkdir(parents=True)
        self.workflow.write_text(WORKFLOW, encoding="utf-8", newline="")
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

    def judge(self, text=None, *, identity=29139614, provenance=NEW, baseline_ready=True,
              pr_head=None, pr_base=None, evidence_base=None, publisher="actions/setup-node"):
        self.workflow.write_text(text or self.updated, encoding="utf-8", newline="")
        head = self.commit()
        pr = {
            "user": {"id": identity, "login": "renovate[bot]", "type": "Bot"},
            "head": {"sha": pr_head or head, "repo": {"full_name": "sloik/dodona"}},
            "base": {"ref": "main", "sha": pr_base or self.base, "repo": {"full_name": "sloik/dodona"}},
        }
        baseline = {"base": evidence_base or self.base, "push_evidence_complete": baseline_ready}
        release = {"repository": publisher, "tag": "v7.2.0", "commit": provenance}
        return preview(self.root, self.base, head, pr, release, baseline)

    def test_selects_smoke_checks_on_each_affected_platform(self):
        result = self.judge()
        self.assertEqual(result["profile"], "focused")
        self.assertEqual(result["platforms"], ["linux", "macos", "windows"])
        self.assertEqual(result["runners"], {"linux": "ubuntu-26.04", "macos": "macos-26", "windows": "windows-2025"})
        self.assertEqual(result["node_version"], "24.23.0")
        self.assertEqual(result["commit"], NEW)

    def test_accepts_a_pin_replacement_in_a_crlf_workflow(self):
        self.workflow.write_text(WORKFLOW.replace("\n", "\r\n"), encoding="utf-8", newline="")
        self.base = self.commit()
        result = self.judge(self.updated.replace("\n", "\r\n"))
        self.assertEqual(result["profile"], "focused")

    def test_reads_windows_project_setup_from_the_shared_step_list(self):
        source = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/checks.yml"
        workflow = source.read_text(encoding="utf-8")
        workflow, count = re.subn(r"^  DODONA_NODE_FIXTURE_VERSION: .*?$",
                                  "  DODONA_NODE_FIXTURE_VERSION: '25.2.3'", workflow, flags=re.M)
        self.assertEqual(count, 1)
        pin = r"actions/setup-node@[0-9a-f]{40} # v[0-9.]+"
        old = re.sub(pin, f"actions/setup-node@{OLD} # v7.1.0", workflow, count=1)
        self.assertNotEqual(workflow, old)
        new = old.replace(f"actions/setup-node@{OLD} # v7.1.0", f"actions/setup-node@{NEW} # v7.2.0")
        self.workflow.write_text(old, encoding="utf-8", newline="")
        self.base = self.commit()

        result = self.judge(new)
        self.assertEqual(result["profile"], "focused")
        self.assertEqual(result["node_version"], "25.2.3")
        self.assertEqual(sorted(result["runners"]), ["linux", "macos", "windows"])

        # A change in the counted evidence job is outside the platform bootstrap profile.
        platform, boundary, evidence = old.partition("  mutation-evidence:")
        self.assertTrue(boundary)
        updated_evidence, count = re.subn(pin, f"actions/setup-node@{NEW} # v7.2.0", evidence, count=1)
        self.assertEqual(count, 1)
        self.assertEqual(self.judge(platform + boundary + updated_evidence)["profile"], "full")
        self.assertEqual(self.judge(re.sub(pin, f"actions/setup-node@{NEW} # v7.2.0", old))["profile"], "full")

    def test_refuses_a_pin_shared_with_an_unrecognized_platform_job(self):
        source = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/checks.yml"
        workflow = source.read_text(encoding="utf-8")
        old, count = re.subn(r"actions/setup-node@[0-9a-f]{40} # v[0-9.]+",
                              f"actions/setup-node@{OLD} # v7.1.0", workflow, count=1)
        self.assertEqual(count, 1)
        old += """
  extra_platform:
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        include:
          - os: ubuntu-24.04
            system: linux
            part: full
    steps: *platform_steps
"""
        self.workflow.write_text(old, encoding="utf-8", newline="")
        self.base = self.commit()
        new = old.replace(f"actions/setup-node@{OLD} # v7.1.0", f"actions/setup-node@{NEW} # v7.2.0")
        result = self.judge(new)
        self.assertEqual(result["profile"], "full")
        self.assertIn("extra_platform", result["reason"])

    def test_refuses_a_job_override_of_the_shared_version(self):
        expression = "${{ env.DODONA_NODE_FIXTURE_VERSION }}"
        override = """env:
  DODONA_NODE_FIXTURE_VERSION: '24.23.0'
jobs:
  checks:
    env:
      DODONA_NODE_FIXTURE_VERSION: '25.1.0'
"""
        old = WORKFLOW.replace("jobs:\n  checks:\n", override)
        old = old.replace("node-version: '24.23.0'", f"node-version: {expression}")
        self.workflow.write_text(old, encoding="utf-8", newline="")
        self.base = self.commit()
        result = self.judge(old.replace(OLD, NEW).replace("v7.1.0", "v7.2.0"))
        self.assertEqual(result["profile"], "full")
        self.assertIn("overridden", result["reason"])

    def test_requires_exact_bot_identity(self):
        self.assertEqual(self.judge(identity=789)["profile"], "full")

    def test_requires_exact_pr_head(self):
        self.assertEqual(self.judge(pr_head="e" * 40)["profile"], "full")

    def test_requires_exact_pr_base(self):
        self.assertEqual(self.judge(pr_base="e" * 40)["profile"], "full")

    def test_rejects_a_comment_change_with_the_same_action_commit(self):
        relabelled = WORKFLOW.replace("v7.1.0", "v7.2.0")
        self.assertEqual(self.judge(relabelled, provenance=OLD)["profile"], "full")

    def test_requires_upstream_provenance(self):
        self.assertEqual(self.judge(provenance="f" * 40)["profile"], "full")

    def test_rejects_complete_evidence_from_another_base(self):
        result = self.judge(evidence_base="e" * 40)
        self.assertEqual(result["profile"], "full")
        self.assertIn("protected base", result["reason"])

    def test_rejects_release_evidence_from_another_publisher(self):
        self.assertEqual(self.judge(publisher="another/setup-node")["profile"], "full")

    def test_refuses_a_mislabeled_runner_in_the_base(self):
        mismatched = "ubuntu-26.04"
        self.workflow.write_text(WORKFLOW.replace("windows-2025", mismatched), encoding="utf-8", newline="")
        self.base = self.commit()
        self.assertEqual(self.judge(self.updated.replace("windows-2025", mismatched))["profile"], "full")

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
