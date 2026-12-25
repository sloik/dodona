"""Tests of withhold_inputs.py, with a stand-in for the judges (decision 0067).

    python .github/site/test_withhold_inputs.py
"""
from __future__ import annotations

import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

import shard_tree
import withhold_inputs

REPORT = {"scenarios": {"cases": ["match    a"], "report": {"scenarios": 1}}}


class WithholdTests(unittest.TestCase):
    def test_what_is_withheld_is_declared_and_of_three_kinds(self):
        chosen = withhold_inputs.withheld(shard_tree.ROOT)
        self.assertEqual(len(set(chosen.values())), 3)
        self.assertLessEqual(set(chosen.values()), set(shard_tree.listed(shard_tree.ROOT)))

    def test_only_a_failure_or_another_report_counts_as_noticed(self):
        path = withhold_inputs.withheld(shard_tree.ROOT)["a data file"]
        for status, report, shown in ((1, None, True), (2, None, True), (0, {"scenarios": {"cases": [], "report": {"scenarios": 0}}}, True), (0, {}, True), (0, REPORT, False)):
            def judge(kernel, tree, kept, status=status, report=report):
                self.assertFalse((tree / path).exists())
                self.assertTrue((tree / "tools/canonical.py").is_file())
                if report is not None:
                    kept.write_text(json.dumps(report), encoding="utf-8")
                return status
            with self.subTest(status=status, report=report), tempfile.TemporaryDirectory() as work, patch.object(withhold_inputs, "judge", judge):
                self.assertEqual(withhold_inputs.noticed("rust", path, REPORT, pathlib.Path(work)) is not None, shown)


if __name__ == "__main__":
    unittest.main()
