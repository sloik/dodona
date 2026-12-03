"""Controls for current-source mutation receipt evidence.

    python .github/site/test_mutation_status.py
"""
from __future__ import annotations

import json
import pathlib
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from mutation_status import (MODEL_TEST, OBLIGATIONS, PROJECT, PROVIDER_TEST, RECEIPT_TEST, extract_report, host,
                             reconcile_shards, stage_provider_logs, stage_receipt, write)
from provider_receipts import ENGINES, PLATFORMS, SUITES, catalogue

COMMIT = "1" * 40


class StatusEvidenceTests(unittest.TestCase):
    def stage(self, mode):
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            (root / "logs/plant-rust-0").mkdir(parents=True)
            (root / "receipt").mkdir()
            manifest = root / "defects.json"
            manifest.write_text(json.dumps({"defects": [{"name": "a defect", "witness": "plan/example"}]}), encoding="utf-8")
            log = root / "logs/plant-rust-0/shard-0.log"
            footer = {"defects": 1, "caught": 1, "unfinished": 0, "shard_index": 0, "shard_count": 1,
                      "inventory_count": 1, "all_caught": False, "shard_caught": True}
            caught = json.dumps({"defect": "a defect", "witnesses": ["plan/example"]})
            log.write_bytes(f"source {COMMIT}\n{caught}\n{json.dumps(footer)}\n".encode("utf-8"))
            receipt = reconcile_shards(manifest, root / "logs", "rust", 1, commit=COMMIT)
            if mode == "changed-log":
                log.write_bytes(log.read_bytes().rstrip(b"\r\n") + b" \n")
            elif mode == "missing-log":
                log.unlink()
            elif mode == "flattened-log":
                log.rename(root / "logs/shard-0.log")
            elif mode == "changed-receipt":
                receipt["witnesses"]["a defect"] = ["plan/foreign"]
            (root / "receipt/mutation-receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
            commit = "2" * 40 if mode == "wrong-source" else COMMIT
            return stage_receipt(manifest.read_bytes(), root, root / "stage", "rust", commit, 1)

    def test_binding_claims_the_shards_as_well_as_the_source_identity(self):
        pattern = tomllib.loads(PROJECT)["binding"][0]["match"]
        self.assertIn(f"match = {json.dumps(pattern)}", PROJECT.splitlines())
        files = [RECEIPT_TEST, "evidence/source.json", MODEL_TEST, PROVIDER_TEST,
                 "spec/kernel/expected.json", "conformance/kernel/index.json", "conformance/kernel/evidence/a_case.json",
                 "evidence/providers/catalog.json", "evidence/providers/windows/rust-check.log"]
        for kernel in ("rust", "javascript"):
            files.extend(f"evidence/{kernel}/{name}" for name in ("defects.json", "receipt.json", "shard-0.log"))
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            for name in files:
                write(root / name, b"")
            self.assertEqual(host.claimed(root, pattern), sorted(files))

    def test_platform_skip_is_neither_a_match_nor_a_fault_outcome(self):
        session = [{"mode": "control", "outcome": "ok"}, {"mode": "bad", "outcome": "error"}]
        checks = [{"mode": "control", "run": "exited", "outcome": "verdict", "verdict": "passed"},
                  {"mode": "bad", "run": "exited", "outcome": "refused"},
                  {"mode": "unavailable-fixture", "run": "exited", "outcome": "refused", "not_on": ["win32"]}]
        platforms = catalogue(COMMIT, session, checks)["platforms"]
        win = platforms["windows"]["check"]
        self.assertEqual((win["footer"]["matched"], win["footer"]["skipped"], win["faults"], win["controls"]), (2, 1, 1, 1))
        self.assertTrue(win["lines"][-1].startswith("skip     unavailable-fixture"))
        self.assertEqual(platforms["linux"]["check"]["footer"]["matched"], 3)
        self.assertEqual(platforms["macos"]["session"]["footer"]["matched"], 2)

    def test_provider_staging_keeps_the_catalogue_and_all_logs(self):
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            expected = []
            for platform in PLATFORMS:
                for engine in ENGINES:
                    for suite in SUITES:
                        name = f"{engine}-{suite}.log"
                        original = root / "incoming" / f"provider-evidence-{platform}" / name
                        write(original, f"source {COMMIT} {platform} {engine} {suite}\nrecorded log\n".encode("ascii"))
                        expected.append((original, root / "stage" / platform / name))
            stage_provider_logs({"commit": COMMIT}, root / "incoming", root / "stage")
            self.assertEqual(json.loads((root / "stage/catalog.json").read_bytes()), {"commit": COMMIT})
            self.assertTrue(all(original.read_bytes() == staged.read_bytes() for original, staged in expected))
            expected[-1][0].unlink()
            with self.assertRaisesRegex(ValueError, "different provider judge inventory"):
                stage_provider_logs({"commit": COMMIT}, root / "incoming", root / "other-stage")

    def test_receipt_bytes_survive_windows_text_newlines(self):
        write_text = pathlib.Path.write_text

        def write_windows(path, data, encoding=None, errors=None, newline=None):
            return write_text(path, data, encoding=encoding, errors=errors,
                              newline="\r\n" if newline is None else newline)

        with patch.object(pathlib.Path, "write_text", write_windows):
            self.assertEqual(self.stage("current")["witnesses"], {"a defect": ["plan/example"]})

    def test_provider_staging_refuses_evidence_in_another_route(self):
        for wrong in ("macos rust session", "linux reference session", "linux rust check"):
            with self.subTest(wrong=wrong), tempfile.TemporaryDirectory() as work:
                root = pathlib.Path(work)
                for platform in PLATFORMS:
                    for engine in ENGINES:
                        for suite in SUITES:
                            path = root / "incoming" / f"provider-evidence-{platform}" / f"{engine}-{suite}.log"
                            route = f"{platform} {engine} {suite}"
                            label = wrong if route == "linux rust session" else route
                            write(path, f"source {COMMIT} {label}\n".encode("ascii"))
                with self.assertRaisesRegex(ValueError, "different producer"):
                    stage_provider_logs({"commit": COMMIT}, root / "incoming", root / "stage")

    def test_exact_receipt_stages(self):
        self.assertEqual(self.stage("current")["witnesses"], {"a defect": ["plan/example"]})

    def test_wrong_bytes_cannot_supply_a_receipt(self):
        for mode, detail in (("changed-log", "retained receipt differs"), ("missing-log", "must contain exactly"),
                             ("flattened-log", "do not match the complete partition"),
                             ("changed-receipt", "retained receipt differs"), ("wrong-source", "source line")):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, detail):
                self.stage(mode)

    def test_report_counts_the_named_criteria(self):
        result = {"score": {"met": 3, "of": 3}}
        criteria = {name: {"checked_by": [obligation]} for name, obligation in OBLIGATIONS.items()}
        obligations = {name: {"status": "passed"} for name in OBLIGATIONS.values()}
        status = {"report": {"intents": {"0005": result}, "obligations": obligations},
                  "judged": {"intents": {"0005": {"criteria": criteria}}}}
        run = dict(status, counts={"passed": 3})
        self.assertEqual(extract_report(run, status, status), result)
        with self.assertRaisesRegex(ValueError, "must agree"):
            extract_report(run, status, {})
        criteria["2"]["checked_by"] = [OBLIGATIONS["1"]]
        with self.assertRaisesRegex(ValueError, "exact conformance check"):
            extract_report(run, status, status)


if __name__ == "__main__":
    unittest.main()
