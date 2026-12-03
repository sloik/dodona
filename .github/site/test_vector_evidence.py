"""Controls for the counted platform-vector checks.

    python .github/site/test_vector_evidence.py
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CHECKS = ("conformance/project/vector-catalogues.test.js", "conformance/project/platform-vectors.test.js")
INVENTORY = "conformance/project/vector-inventory.js"
SOURCE = "a" * 40


class VectorEvidence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ids = {}
        for suite, name in (("canonical", "canonical"), ("path", "paths")):
            path = Path(f"conformance/vectors/{name}.json")
            raw = (ROOT / path).read_bytes()
            self.write(path, raw)
            self.ids[suite] = "sha256:" + sha256(raw).hexdigest()
        self.write(Path("evidence/source.json"), json.dumps({"commit": SOURCE}).encode())
        for system in ("linux", "macos"):
            for kernel in ("rust", "javascript"):
                for suite, count in (("canonical", 25), ("path", 71)):
                    header = {"commit": SOURCE, "platform": system, "kernel": kernel,
                              "suite": suite, "vectors": self.ids[suite]}
                    result = {"vectors": count, "matched": count, "all_matched": True,
                              "unfinished": 0, "rejected": []}
                    self.write(Path(f"evidence/vectors/{system}/{kernel}-{suite}.log"),
                               (json.dumps(header) + "\n" + json.dumps(result) + "\n").encode())
        for name in (*CHECKS, INVENTORY):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, path)

    def write(self, name: Path, raw: bytes) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def run_checks(self) -> subprocess.CompletedProcess:
        return subprocess.run(["node", "--test", "--test-reporter=tap", *CHECKS], cwd=self.root, text=True,
                              capture_output=True, timeout=30)

    def test_exact_baseline(self):
        result = self.run_checks()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("# pass 2", result.stdout)

    def test_empty_vector_family(self):
        path = Path("conformance/vectors/canonical.json")
        self.write(path, b'{"accept":[],"reject":[]}')
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        self.assertIn("canonical vector group accept is empty", result.stdout)

    def test_missing_platform_receipt(self):
        path = self.root / "evidence/vectors/macos/rust-path.log"
        path.unlink()
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        self.assertIn("macos/rust-path.log", result.stdout)

    def test_false_provenance(self):
        path = self.root / "evidence/vectors/macos/rust-path.log"
        original = path.read_bytes()
        first, footer = original.decode().splitlines()
        header = json.loads(first)
        for key, value in (("commit", "b" * 40), ("platform", "linux"), ("kernel", "javascript"),
                           ("suite", "canonical"), ("vectors", self.ids["canonical"])):
            with self.subTest(key=key):
                path.write_text(json.dumps(header | {key: value}) + "\n" + footer + "\n", encoding="utf-8")
                result = self.run_checks()
                self.assertEqual(result.returncode, 1)
                self.assertIn("macos/rust-path.log names a different checkout, vector file or producer", result.stdout)

    def test_incomplete_receipt(self):
        path = self.root / "evidence/vectors/linux/javascript-canonical.log"
        first, footer = path.read_bytes().decode().splitlines()
        summary = json.loads(footer)
        path.write_text(first + "\n" + json.dumps(summary | {"unfinished": 1}) + "\n", encoding="utf-8")
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        self.assertIn("linux/javascript-canonical.log did not match every vector", result.stdout)


class VectorReceiptProducer(unittest.TestCase):
    def test_only_complete_results_become_receipts(self):
        from vector_receipts import complete_result

        expected = {"vectors": 25, "matched": 25, "all_matched": True, "unfinished": 0, "rejected": []}
        self.assertEqual(complete_result(json.dumps(expected).encode(), 25), expected)
        for changes in ({"matched": 24}, {"unfinished": 1}, {"unfinished": False},
                        {"all_matched": False}, {"rejected": ["a named mismatch"]}, {"extra": 0}):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, "complete vector result"):
                    complete_result(json.dumps(expected | changes).encode(), 25)


if __name__ == "__main__":
    unittest.main()
