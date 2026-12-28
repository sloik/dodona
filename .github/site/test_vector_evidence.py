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
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
CHECKS = ("conformance/project/vector-catalogues.test.js", "conformance/project/platform-vectors.test.js",
          "conformance/project/platform-vectors-windows.test.js")
INVENTORY = "conformance/project/vector-inventory.js"
SOURCE = "a" * 40
RUST_TREE = "b" * 40
JS_TREE = "c" * 40
JUDGES = {"canonical": "sha256:" + "d" * 64, "path": "sha256:" + "e" * 64}
# The groups of each suite, written down again here, so the test and conformance/project/vector-inventory.js count by themselves.
GROUPS = {"canonical": ("accept", "reject"), "path": ("accept", "reject", "reject_bytes", "collisions")}


def compact(record: dict) -> str:
    return json.dumps(record, separators=(",", ":"))


class VectorEvidence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "staged"
        self.ids, self.counts = {}, {}
        for suite, name in (("canonical", "canonical"), ("path", "paths")):
            path = Path(f"conformance/vectors/{name}.json")
            raw = (ROOT / path).read_bytes()
            self.write(path, raw)
            self.ids[suite] = "sha256:" + sha256(raw).hexdigest()
            self.counts[suite] = sum(len(json.loads(raw)[group]) for group in GROUPS[suite])
        source = {"commit": SOURCE, "judges": JUDGES, "rust_tree": RUST_TREE, "javascript_tree": JS_TREE}
        self.write(Path("evidence/source.json"), compact(source).encode())
        for system in ("linux", "macos", "windows"):
            binary = "sha256:" + sha256(system.encode()).hexdigest()
            build = {"commit": SOURCE, "platform": system, "kernel_tree": RUST_TREE, "binary": binary}
            self.write(Path(f"evidence/vectors/{system}/rust-build.json"), (compact(build) + "\n").encode())
            for kernel in ("rust", "javascript"):
                for suite, count in self.counts.items():
                    header = {"commit": SOURCE, "platform": system, "kernel": kernel,
                              "suite": suite, "vectors": self.ids[suite], "judge": JUDGES[suite],
                              "runtime": binary if kernel == "rust" else JS_TREE}
                    result = {"vectors": count, "matched": count, "all_matched": True,
                              "unfinished": 0, "rejected": []}
                    self.write(Path(f"evidence/vectors/{system}/{kernel}-{suite}.log"),
                               (compact(header) + "\n" + compact(result) + "\n").encode())
        for name in (*CHECKS, INVENTORY):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, path)

    def write(self, name: Path, raw: bytes) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def run_checks(self, cwd: Path | None = None) -> subprocess.CompletedProcess:
        checks = [self.root / name for name in CHECKS]
        return subprocess.run(["node", "--test", "--test-reporter=tap", *checks], cwd=cwd or self.root,
                              text=True, capture_output=True, timeout=30)

    def test_exact_baseline(self):
        result = self.run_checks()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("# pass 3", result.stdout)

    def test_staged_inputs_resolve_from_the_combined_root(self):
        result = self.run_checks(cwd=self.root.parent)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("# pass 3", result.stdout)

    def test_staging_vector_inputs_preserves_the_project(self):
        import vector_status

        artifacts = self.root.parent / "artifacts"
        for system in vector_status.PLATFORMS:
            shutil.copytree(self.root / "evidence" / "vectors" / system,
                            artifacts / f"vector-evidence-{system}")
        project = self.root.parent / "combined"
        project.mkdir()
        config = project / "dodona.toml"
        config.write_bytes(b"existing project")
        staged = project / "out" / "platform-vectors"
        commit = vector_status.git("rev-parse", "--verify", "HEAD").decode("ascii").strip()

        vector_status.stage_inputs(commit, artifacts, staged)

        self.assertEqual(config.read_bytes(), b"existing project")
        self.assertFalse((staged / "dodona.toml").exists())
        self.assertEqual(json.loads((staged / "evidence" / "source.json").read_bytes())["commit"], commit)
        for system in vector_status.PLATFORMS:
            original = artifacts / f"vector-evidence-{system}" / "rust-path.log"
            self.assertEqual((staged / "evidence" / "vectors" / system / original.name).read_bytes(),
                             original.read_bytes())

    def outcomes(self, result: subprocess.CompletedProcess) -> dict:
        found = {}
        for line in result.stdout.splitlines():
            for verdict in ("ok", "not ok"):
                prefix = f"{verdict} "
                if line.startswith(prefix) and " - " in line:
                    found[line.split(" - ", 1)[1].strip()] = verdict
        return found

    def test_missing_windows_receipt_fails_only_the_windows_check(self):
        (self.root / "evidence/vectors/windows/javascript-path.log").unlink()
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        outcomes = self.outcomes(result)
        self.assertEqual(outcomes.get("both kernels match the committed vectors on Windows"), "not ok", result.stdout)
        self.assertEqual(outcomes.get("both kernels match the committed vectors on Linux and macOS"), "ok", result.stdout)

    def test_linux_receipt_in_the_windows_slot(self):
        for name in ("rust-build.json", "rust-canonical.log", "javascript-canonical.log"):
            shutil.copyfile(self.root / "evidence/vectors/linux" / name, self.root / "evidence/vectors/windows" / name)
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.outcomes(result).get("both kernels match the committed vectors on Windows"), "not ok")
        self.assertIn("names a different checkout, platform or Rust source tree", result.stdout)

    def test_windows_log_from_another_rust_build(self):
        path = self.root / "evidence/vectors/windows/rust-build.json"
        build = json.loads(path.read_text())
        path.write_bytes((compact(build | {"binary": "sha256:" + "f" * 64}) + "\n").encode())
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.outcomes(result).get("both kernels match the committed vectors on Windows"), "not ok")
        self.assertIn("windows/rust-canonical.log names a different checkout, vector file or producer", result.stdout)

    def test_empty_vector_family(self):
        path = Path("conformance/vectors/canonical.json")
        self.write(path, b'{"accept":[],"reject":[]}')
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        self.assertIn("canonical vector group accept is empty", result.stdout)

    def test_missing_platform_receipt(self):
        path = self.root / "evidence/vectors/macos/rust-path.log"
        path.unlink()
        result = self.run_checks(cwd=self.root.parent)
        self.assertEqual(result.returncode, 1)
        self.assertIn("ENOENT", result.stdout)
        self.assertIn("macos/rust-path.log", result.stdout.replace("\\\\", "/"))  # TAP escapes backslashes.

    def test_false_provenance(self):
        path = self.root / "evidence/vectors/macos/rust-path.log"
        original = path.read_bytes()
        first, footer = original.decode().splitlines()
        header = json.loads(first)
        for key, value in (("commit", "b" * 40), ("platform", "linux"), ("kernel", "javascript"),
                           ("suite", "canonical"), ("vectors", self.ids["canonical"]),
                           ("judge", JUDGES["canonical"]), ("runtime", "sha256:" + "f" * 64)):
            with self.subTest(key=key):
                path.write_bytes((compact(header | {key: value}) + "\n" + footer + "\n").encode())
                result = self.run_checks(cwd=self.root.parent)
                self.assertEqual(result.returncode, 1)
                self.assertIn("macos/rust-path.log names a different checkout, vector file or producer", result.stdout)

    def test_duplicate_receipt_fields(self):
        path = self.root / "evidence/vectors/linux/javascript-canonical.log"
        header, footer = path.read_text().splitlines()
        for first, last in (
            ('{"commit":"contradicted",' + header[1:], footer),
            (header, '{"matched":0,' + footer[1:]),
        ):
            with self.subTest(first=first):
                path.write_bytes((first + "\n" + last + "\n").encode())
                result = self.run_checks()
                self.assertEqual(result.returncode, 1)
                self.assertIn("receipt line is not compact unique JSON", result.stdout)

    def test_unknown_rust_build_cannot_be_substituted(self):
        path = self.root / "evidence/vectors/linux/rust-build.json"
        record = json.loads(path.read_bytes())
        path.write_bytes((compact(record | {"binary": "sha256:" + "f" * 64}) + "\n").encode())
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        self.assertIn("linux/rust-canonical.log names a different checkout, vector file or producer", result.stdout)

    def test_incomplete_receipt(self):
        path = self.root / "evidence/vectors/linux/javascript-canonical.log"
        first, footer = path.read_bytes().decode().splitlines()
        summary = json.loads(footer)
        path.write_bytes((first + "\n" + compact(summary | {"unfinished": 1}) + "\n").encode())
        result = self.run_checks()
        self.assertEqual(result.returncode, 1)
        self.assertIn("linux/javascript-canonical.log did not match every vector", result.stdout)


class VectorReceiptProducer(unittest.TestCase):
    def test_modified_worktree_cannot_produce_a_receipt(self):
        import vector_receipts

        result = {"vectors": 25, "matched": 25, "all_matched": True, "unfinished": 0, "rejected": []}
        completed = subprocess.CompletedProcess([], 0, stdout=json.dumps(result).encode())
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "javascript-canonical.log"
            with (patch.object(vector_receipts, "require_clean", side_effect=ValueError("dirty vector inputs")),
                  patch.object(vector_receipts, "vector_source", return_value=b"vectors"),
                  patch.object(vector_receipts.subprocess, "run", return_value=completed) as process,
                  patch.object(vector_receipts, "checkout", return_value=(SOURCE, "macos"))):
                with self.assertRaisesRegex(ValueError, "dirty vector inputs"):
                    vector_receipts.produce(output, "javascript", "canonical", "tools/run_vectors.py")
                process.assert_not_called()
            self.assertFalse(output.exists())

    def test_checkout_compares_actual_bytes_even_when_git_status_does_not(self):
        import model_request
        import vector_kernel

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            command = ["git", "-C", str(root)]
            subprocess.run(command + ["init", "-q"], check=True)
            judge = root / "tools/run_vectors.py"
            judge.parent.mkdir()
            judge.write_bytes(b"assert True\n")
            subprocess.run(command + ["add", "--", "tools/run_vectors.py"], check=True)
            subprocess.run(command + ["-c", "user.name=Vector source fixture", "-c", "user.email=fixture@example.invalid",
                                      "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture source"], check=True)
            with patch.object(model_request, "ROOT", root), patch.object(vector_kernel, "ROOT", root):
                head, _ = vector_kernel.checkout()
                vector_kernel.require_clean(head)
                subprocess.run(command + ["update-index", "--assume-unchanged", "--", "tools/run_vectors.py"], check=True)
                judge.write_bytes(b"assert True\r\n")
                vector_kernel.require_clean(head)
                judge.write_bytes(b"assert None\n")
                self.assertEqual(subprocess.check_output(command + ["status", "--porcelain"]), b"")
                with self.assertRaisesRegex(ValueError, "differs from its committed vector build input"):
                    vector_kernel.require_clean(head)

    def test_replaced_rust_kernel_cannot_produce_a_receipt(self):
        import vector_kernel
        import vector_receipts

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            output = root / "rust-canonical.log"
            binary = root / "dodona-kernel"
            record = root / vector_kernel.BUILD_RECORD
            binary.write_bytes(b"the built kernel")
            with patch.object(vector_kernel, "source_tree", return_value=RUST_TREE):
                record.write_text(compact(vector_kernel.build_identity(SOURCE, "macos", binary)), encoding="utf-8")
                binary.write_bytes(b"a different kernel")
                with (patch.object(vector_receipts, "require_clean"),
                      patch.object(vector_receipts, "checkout", return_value=(SOURCE, "macos")),
                      patch.object(vector_receipts, "kernel_path", return_value=binary),
                      patch.object(vector_receipts, "vector_source", return_value=b"vectors"),
                      patch.object(vector_receipts.subprocess, "run") as process):
                    with self.assertRaisesRegex(ValueError, "differs from its recorded vector build"):
                        vector_receipts.produce(output, "rust", "canonical", "tools/run_vectors.py")
                    process.assert_not_called()
            self.assertFalse(output.exists())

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
