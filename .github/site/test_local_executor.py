"""Exercise this site's local executor with a real Node runtime and private project.

    python .github/site/test_local_executor.py
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from zipfile import ZipFile
from unittest.mock import Mock, patch

from local_executor import answer_batch, child_environment, locked_node, measure

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import host  # noqa: E402
import canonical  # noqa: E402
import message_schemas  # noqa: E402
import provider_host  # noqa: E402
from resolve_staged_lock import resolve  # noqa: E402

READER = HERE.parents[1] / "kernel" / "target" / "output-reader" / "debug" / (
    "dodona-output-reader.exe" if sys.platform == "win32" else "dodona-output-reader"
)

IMPORT = "const test = require('node:test');\n"
TESTS = {
    "a": IMPORT + "test('passes', () => {});\n",
    "slow": IMPORT + "test('slow', async () => { await new Promise(r => setTimeout(r, 5000)); });\n",
    "archive": IMPORT + """const { readFileSync } = require('node:fs');
const { dirname, join } = require('node:path');
const { strictEqual } = require('node:assert');
test('reads from the complete pinned runtime snapshot', () => {
  strictEqual(readFileSync(join(dirname(process.execPath), 'support', 'version.txt'), 'utf8'), 'archive fixture');
});
""",
    "directory": IMPORT + """const { mkdirSync, writeFileSync } = require('node:fs');
test('writes a directory', () => {
  mkdirSync('generated/empty', { recursive: true });
  mkdirSync('generated/nested');
  writeFileSync('generated/nested/report.txt', 'directory fixture');
});
""",
    "mark": IMPORT + """const { writeFileSync } = require('node:fs');
const { join } = require('node:path');
test('leaves a mark outside its folder', () => { writeFileSync(join(process.env.HOME, 'it-ran'), ''); });
""",
    "linked": IMPORT + """const { mkdirSync, symlinkSync, writeFileSync } = require('node:fs');
const { resolve } = require('node:path');
test('writes a tree with a linked entry', () => {
  mkdirSync('generated/ordinary', { recursive: true });
  writeFileSync('generated/ordinary/file', 'directory fixture');
  symlinkSync(resolve('generated/ordinary'), 'generated/linked', 'junction');
});
""",
}


def locked_site(root: pathlib.Path, *, archived: bool = False) -> tuple[pathlib.Path, pathlib.Path, dict, str]:
    runtime = measure("node")
    assert runtime is not None
    tree = root / "staged-node"
    tree.mkdir()
    entry = pathlib.Path(runtime.executable).name
    artifact = tree / entry
    shutil.copy2(runtime.executable, artifact)
    release = {"entries": [{"kind": "tool", "name": "node", "version": runtime.version, "requires": [],
                            "platforms": [{"platform": runtime.platform, "tree": tree.name, "entry": entry,
                                           "upstream": {"source": "https://example.invalid/fixture/node",
                                                        "published_digest": "sha256:" + runtime.digest}}]}]}
    if archived:
        support = tree / "support/version.txt"
        support.parent.mkdir()
        support.write_bytes(b"archive fixture")
        support.chmod(0o644)
        archive = root / "runtime.zip"
        with ZipFile(archive, "w") as packed:
            packed.write(artifact, "release/" + entry)
            packed.write(support, "release/support/version.txt")
        with archive.open("rb") as stream:
            digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
        [release_pin] = release["entries"][0]["platforms"]
        release_pin["archive"] = {"path": archive.name, "root": "release", "programs": [entry]}
        release_pin["upstream"] = {"source": "https://example.invalid/fixture/runtime.zip", "published_digest": digest}
    lock_file = root / "lock.json"
    lock = resolve(release, root, lock_file)
    lock_file.write_text(json.dumps(lock), encoding="utf-8")
    site = root / "site.json"
    site.write_text(json.dumps({"node_lock": {"path": lock_file.name, "tree": tree.name,
                                              "platform": runtime.platform}}), encoding="utf-8")
    pin, = lock["entries"][0]["platforms"]
    return site, artifact, pin, runtime.version


def directory_steps(session, run, tools, root, reader):
    [target] = run["inputs"]
    obligation = {"binding": "tests", "name": target["path"], "kind": "check", "specified_by": [],
                  "targets": [target["path"]], "expect": "holds", "config": {}}
    return host.check_steps(session, obligation, run["inputs"], tools, run["platform"], root, reader=reader)


class DirectoryCheck(unittest.TestCase):
    def test_the_reference_starts_an_ordinary_check_of_the_test_file(self):
        # Stop at the first request. This part needs neither the runtime nor a directory reader.
        session = Mock()
        session.ask.return_value = {"final": {"verdict": "unsupported"}}
        file = {"path": "k/directory.test.js", "identity": "sha256:" + "0" * 64}
        run = {"inputs": [file], "platform": {"os": "linux", "arch": "x86_64"}}
        with self.assertRaises(StopIteration):
            next(directory_steps(session, run, [], HERE, None))
        session.ask.assert_called_once()
        capability, start = session.ask.call_args.args
        self.assertEqual((capability, start["op"]), ("obligation.check", "start"))
        self.assertEqual(message_schemas.schema_errors(start, {"$ref": "#/$defs/req_obligation_check"},
                                                      message_schemas.schemas(), message_schemas.MESSAGES), [])
        self.assertEqual((start["obligation"]["kind"], start["obligation"]["targets"]), ("check", [file["path"]]))


class LocalExecutor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = pathlib.Path(self.tmp.name) / "project"
        (self.project / "k").mkdir(parents=True)
        for name, test in TESTS.items():
            (self.project / f"k/{name}.test.js").write_bytes(test.encode("utf-8"))
        self.site = json.loads((HERE / "local-executor.json").read_text(encoding="utf-8"))
        self.node = [{"name": pin["name"], "digest": "sha256:" + host.floor_digest(pin)} for pin in self.site["pins"]]
        run = subprocess.check_output(["node", "-p", "process.platform + '/' + process.arch"], text=True, timeout=10)
        os_name, arch = run.strip().split("/")
        self.platform = {"os": {"darwin": "macos", "linux": "linux", "win32": "windows"}[os_name],
                         "arch": {"arm64": "aarch64", "x64": "x86_64"}[arch]}

    def run_of(self, test="a", identity=None, tool="node", wall=60000):
        path = f"k/{test}.test.js"
        if identity is None:
            identity = "sha256:" + hashlib.sha256(TESTS[test].encode("utf-8")).hexdigest()
        return {"program": {"tool": tool, "path": "bin/node"},
                "args": ["--test", "--test-reporter=tap", "--", path],
                "inputs": [{"path": path, "identity": identity}], "outputs": [],
                "limits": {"wall_ms": wall}, "platform": self.platform, "cwd": ".", "tools": self.node}

    def batch(self, *runs, site=None, reader=READER):
        batch = {"runs": [{"number": i + 1, "run_key": f"sha256:{i:064x}", "run": r} for i, r in enumerate(runs)]}
        command = [sys.executable, str(HERE / "local_executor.py"), str(site or HERE / "local-executor.json")]
        if reader is not None:
            command.append(str(reader))
        return subprocess.run(command,
                              cwd=self.project, input=json.dumps(batch).encode("utf-8"), capture_output=True, timeout=25)

    def answer(self, *runs, site=None, reader=READER):
        done = self.batch(*runs, site=site, reader=reader)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.count(b"\n"), 1)
        return [r["report"] for r in json.loads(done.stdout)["reports"]]

    def captured(self, report):
        return (self.project / report["captured_output"]["path"]).read_text(encoding="utf-8")

    def test_a_test_is_run_and_its_output_kept(self):
        report, = self.answer(self.run_of())
        self.assertEqual((report["end"], report.get("exit_status")), ("exited", 0), self.captured(report))
        self.assertIn("ok 1 - passes", self.captured(report))
        self.assertEqual(report["tools_ran"], self.node)
        self.assertEqual(report["platform"], self.platform)

    def test_a_run_below_the_project_is_promised_nothing(self):
        self.assertEqual([report["isolation"] for report in self.answer(self.run_of())], ["best-effort"])
        inside = self.project / "tmp"
        inside.mkdir()
        with patch.dict(os.environ, {name: str(inside) for name in ("TMPDIR", "TEMP", "TMP")}):
            report, = self.answer(self.run_of())
        self.assertEqual((report["end"], report["isolation"]), ("exited", "none"))

    def test_a_different_platform_does_not_run(self):
        run = self.run_of()
        different_os = "macos" if self.platform["os"] != "macos" else "linux"
        different_arch = "aarch64" if self.platform["arch"] != "aarch64" else "x86_64"
        mismatches = [dict(self.platform, os=different_os), dict(self.platform, arch=different_arch),
                      dict(self.platform, libc="musl")]
        reports = self.answer(*(dict(run, platform=platform) for platform in mismatches))
        for report in reports:
            self.assertEqual(report["end"], "unavailable", report)
            self.assertEqual(self.captured(report), "")

    def test_a_digest_other_than_the_site_pin_is_not_reported_as_run(self):
        run = self.run_of()
        run["tools"] = [{"name": "node", "digest": "sha256:" + "0" * 64}]
        report, = self.answer(run)
        self.assertEqual((report["end"], report["tools_ran"]), ("cancelled", self.node))

    def test_a_tool_this_site_does_not_run_here_is_unavailable(self):
        report, = self.answer(self.run_of(tool="java"))
        self.assertEqual(report["end"], "unavailable")

    def test_an_input_that_is_not_the_file_named_is_not_run(self):
        report, = self.answer(self.run_of(identity="sha256:" + "0" * 64))
        self.assertEqual(report["end"], "cancelled")

    def test_a_node_below_the_floor_is_not_reported_as_the_one_asked_for(self):
        pin, = self.site["pins"]
        very_high_floor = dict(pin, floor="999.0.0")
        site = pathlib.Path(self.tmp.name) / "site.json"
        site.write_text(json.dumps(dict(self.site, pins=[very_high_floor])), encoding="utf-8")
        run = self.run_of()
        run["tools"] = [{"name": pin["name"], "digest": "sha256:" + host.floor_digest(very_high_floor)}]
        report, = self.answer(run, site=site)
        self.assertEqual(report["end"], "cancelled")
        self.assertNotEqual(report["tools_ran"], run["tools"])
        self.assertEqual(self.captured(report), "")

    def test_a_run_past_its_limit_ends_timed_out(self):
        report, = self.answer(self.run_of(test="slow", wall=1500))
        self.assertEqual(report["end"], "timed-out", self.captured(report))

    def beating(self, wall):
        """A run whose test writes to a file all the time, for 30 seconds at most, and that file. Node's own test runner
        starts each test file as a process of its own, so ending only Node leaves the test running."""
        beat = pathlib.Path(self.tmp.name) / "beat"
        text = (IMPORT + "const { appendFileSync } = require('node:fs');\n"
                f"setInterval(() => appendFileSync({json.dumps(str(beat))}, '.'), 50);\n"
                "setTimeout(() => process.exit(), 30000);\n"
                "test('waits', async () => { await new Promise(r => setTimeout(r, 30000)); });\n").encode("utf-8")
        (self.project / "k/beats.test.js").write_bytes(text)
        return self.run_of(test="beats", identity="sha256:" + hashlib.sha256(text).hexdigest(), wall=wall), beat

    def assert_no_longer_beating(self, beat):
        self.assertTrue(beat.exists(), "the test never started, so this shows nothing")
        size = beat.stat().st_size
        time.sleep(1)
        self.assertEqual(beat.stat().st_size, size, "the test still runs although its run has ended")

    def test_a_run_past_its_limit_leaves_nothing_running(self):
        run, beat = self.beating(wall=8000)
        report, = self.answer(run)
        self.assertEqual(report["end"], "timed-out", self.captured(report))
        self.assert_no_longer_beating(beat)

    def test_a_host_that_ends_the_executor_ends_its_run(self):
        # A host ends an executor's process group or job, and a run has one of its own.
        run, beat = self.beating(wall=60000)
        tree = provider_host.Tree([sys.executable, str(HERE / "local_executor.py"), str(HERE / "local-executor.json")], cwd=self.project)
        try:
            tree.proc.stdin.write(json.dumps({"runs": [{"number": 1, "run_key": "sha256:" + "0" * 64, "run": run}]}).encode("utf-8"))
            tree.proc.stdin.close()
            stop = time.monotonic() + 20
            while not beat.exists() and tree.proc.poll() is None and time.monotonic() < stop:
                time.sleep(0.05)
        finally:
            tree.end()
        time.sleep(1)  # what ends the run learns of it a moment later
        self.assert_no_longer_beating(beat)

    def test_a_declared_directory_is_retained_with_its_complete_listing(self):
        outputs = [{"path": "generated", "directory": True}]
        report, = self.answer(dict(self.run_of(test="directory"), outputs=outputs))
        self.assert_retained_directory(report)

    def assert_retained_directory(self, report):
        self.assertEqual((report["end"], report.get("exit_status")), ("exited", 0), self.captured(report))
        self.assertEqual(len(report["outputs"]), 1, report)
        [directory] = report["outputs"]
        expected = [
            {"path": "empty", "kind": "directory"},
            {"path": "nested", "kind": "directory"},
            {"path": "nested/report.txt", "kind": "file",
             "identity": "sha256:" + hashlib.sha256(b"directory fixture").hexdigest()},
        ]
        self.assertEqual(directory["path"], "generated")
        self.assertIs(directory["directory"], True)
        self.assertEqual(directory["entries"], expected)
        self.assertEqual(directory["identity"], canonical.identity({"directory": 1, "entries": expected}))
        stored = self.project / directory["stored"]
        self.assertTrue((stored / "empty").is_dir())
        self.assertEqual((stored / "nested" / "report.txt").read_bytes(), b"directory fixture")

    def test_a_run_that_asks_for_more_than_this_gives_is_not_started(self):
        home = pathlib.Path(self.tmp.name) / "home"
        home.mkdir()
        mark, run = home / "it-ran", self.run_of(test="mark")
        declared = {"path": "generated/nested/report.txt"}
        with patch.dict(os.environ, {"HOME": str(home)}):
            report, = self.answer(run)
            self.assertEqual((report["end"], mark.exists()), ("exited", True), self.captured(report))  # a run that is started leaves its mark
            mark.unlink()
            for changed, end, word in (({"outputs": [declared]}, "unavailable", declared["path"]),
                                       ({"outputs": [dict(declared, optional=True)]}, "unavailable", declared["path"]),
                                       ({"limits": run["limits"] | {"memory_bytes": 1}}, "unavailable", "memory"),
                                       ({"program": {"tool": "node", "path": "bin/npm"}}, "cancelled", ""),
                                       ({"args": ["${tool:node}/bin/npm"]}, "cancelled", "")):
                with self.subTest(changed=changed):
                    report, = self.answer(run | changed)
                    started = mark.exists()
                    mark.unlink(missing_ok=True)
                    self.assertEqual((report["end"], report["outputs"], started), (end, [], False))
                    self.assertIn(word, self.captured(report))

    def test_a_run_gets_the_bytes_that_were_compared(self):
        source, true, output = self.project / "k" / "a.test.js", hashlib.sha256, io.BytesIO()
        held = source.read_bytes()

        def compare_and_change(data=b"", **how):
            if data == held:
                source.write_bytes(b"changed right after")
            return true(data, **how)

        def started(argv, folder, **kwargs):
            return 0, (folder / "k" / "a.test.js").read_bytes()
        batch = {"runs": [{"number": 1, "run_key": "sha256:" + "1" * 64, "run": self.run_of()}]}
        runtime = measure("node")
        with (patch("local_executor.ROOT", self.project), patch("local_executor.sys.stdout", Mock(buffer=output)),
              patch("local_executor.watch", side_effect=started), patch("hashlib.sha256", side_effect=compare_and_change)):
            self.assertEqual(answer_batch(batch, {"node": runtime}, {"node": self.node[0]["digest"]}, reader=None), 0)
        [answered] = json.loads(output.getvalue())["reports"]
        self.assertEqual((answered["report"]["end"], self.captured(answered["report"]).encode("utf-8")), ("exited", held))

    def test_missing_required_directory_cancels_the_report(self):
        missing = {"path": "absent", "directory": True}
        normal, optional = self.answer(dict(self.run_of(), outputs=[missing]),
                                       dict(self.run_of(), outputs=[dict(missing, optional=True)]))
        self.assertEqual((normal["end"], normal["outputs"]), ("cancelled", []))
        self.assertEqual((optional["end"], optional.get("exit_status"), optional["outputs"]), ("exited", 0, []))

    def test_a_linked_directory_entry_cancels_the_report(self):
        run = dict(self.run_of(test="linked"), outputs=[{"path": "generated", "directory": True}])
        report, = self.answer(run)
        self.assertIn("ok 1 - writes a tree with a linked entry", self.captured(report))
        self.assertEqual((report["end"], report["outputs"]), ("cancelled", []))
        self.assertEqual(list((self.project / "out" / "local-runs").glob("*-outputs-*")), [])

    @unittest.skipIf(sys.platform == "win32", "Windows retains children in the inherited job")
    def test_a_retainer_inherits_the_executor_process_group(self):
        destination = self.project / "retained"
        destination.mkdir()
        with host.DirectoryReader([str(READER)], self.project, retain=destination) as reader:
            self.assertEqual(os.getpgid(reader.tree.proc.pid), os.getpgrp())

    def test_a_directory_run_requires_a_backend_before_starting_the_tool(self):
        run = dict(self.run_of(test="directory"), outputs=[{"path": "generated", "directory": True}])
        report, = self.answer(run, reader=None)
        self.assertEqual((report["end"], report["outputs"]), ("cancelled", []))
        self.assertEqual(self.captured(report), "")

    def test_reference_checks_the_retained_directory_before_interpretation(self):
        run = dict(self.run_of(test="directory"), outputs=[{"path": "generated", "directory": True}])
        run.pop("cwd")  # The host's default is the executor work root.
        reader = host.DirectoryReader([str(READER)], self.project)
        self.addCleanup(reader.close)
        report, = self.answer(run)
        final = {"verdict": "passed", "strength": {"class": "test", "rank": "sampled"}}

        def check(expected, calls):
            session = Mock()
            session.manifest = {"tools": [{"name": "node"}], "capabilities": [
                {"capability": "obligation.check", "strength": final["strength"]},
            ]}
            session.last_request = "start"
            session.ask.side_effect = [{"next": run}, {"final": final}]
            step = directory_steps(session, run, self.node, self.project, reader)
            next(step)
            with self.assertRaises(StopIteration) as ended:
                step.send(report)
            self.assertEqual(ended.exception.value["final"], expected)
            self.assertEqual(session.ask.call_count, calls)

        check(final, 2)
        [directory] = report["outputs"]
        stored = self.project / directory["stored"]
        (stored / "nested" / "report.txt").write_bytes(b"changed")
        check({"verdict": "error", "reason": "run-output-mismatch"}, 1)
    def test_a_locked_tree_runs_with_its_measured_digest(self):
        site, _, pin, _ = locked_site(pathlib.Path(self.tmp.name))
        tool = [{"name": "node", "digest": pin["digest"]}]
        run = dict(self.run_of(), platform=pin["platform"], tools=tool)
        wrong_arch = "x86_64" if pin["platform"]["arch"] == "aarch64" else "aarch64"
        wrong_platform = dict(pin["platform"], arch=wrong_arch)
        wrong_program = {"tool": "node", "path": "bin/other"}
        normal, refused, wrong_path = self.answer(run, dict(run, platform=wrong_platform),
                                                   dict(run, program=wrong_program), site=site)
        self.assertEqual((normal["end"], normal.get("exit_status")), ("exited", 0), self.captured(normal))
        self.assertIn("ok 1 - passes", self.captured(normal))
        self.assertEqual(normal["tools_ran"], tool)
        self.assertEqual(refused["end"], "unavailable")
        self.assertEqual(self.captured(refused), "")
        self.assertEqual(wrong_path["end"], "cancelled")
        self.assertEqual(self.captured(wrong_path), "")

    def test_locked_node_retains_a_declared_directory(self):
        site, _, pin, _ = locked_site(pathlib.Path(self.tmp.name))
        tools = [{"name": "node", "digest": pin["digest"]}]
        outputs = [{"path": "generated", "directory": True}]
        run = dict(self.run_of(test="directory"), platform=pin["platform"], tools=tools, outputs=outputs)
        report, = self.answer(run, site=site)
        self.assertEqual(report["tools_ran"], tools)
        self.assert_retained_directory(report)

    def test_locked_node_probe_uses_the_run_environment(self):
        site, _, pin, _ = locked_site(pathlib.Path(self.tmp.name))
        tools = [{"name": "node", "digest": pin["digest"]}]
        run = dict(self.run_of(), platform=pin["platform"], tools=tools)
        with patch.dict(os.environ, {"NODE_OPTIONS": "--input-type=module"}):
            report, = self.answer(run, site=site)
        self.assertEqual((report["end"], report.get("exit_status")), ("exited", 0), self.captured(report))

    def test_locked_node_probes_the_exact_entry(self):
        site, _, pin, _ = locked_site(pathlib.Path(self.tmp.name))
        settings = json.loads(site.read_text(encoding="utf-8"))["node_lock"]
        with tempfile.TemporaryDirectory(prefix="dodona-exact-entry-") as folder:
            snapshot = pathlib.Path(folder)
            with patch("local_executor.shutil.which", return_value=None):
                runtime, _ = locked_node(settings, site.parent, snapshot)
            self.assertEqual(pathlib.Path(runtime.executable), snapshot / "node" / pin["entry"])

    def test_locked_archive_snapshot_is_checked_for_each_run(self):
        site, _, pin, _ = locked_site(pathlib.Path(self.tmp.name), archived=True)
        settings = json.loads(site.read_text(encoding="utf-8"))["node_lock"]
        tools = {"node": pin["digest"]}
        run = dict(self.run_of(), platform=pin["platform"], tools=[{"name": "node", "digest": pin["digest"]}])
        batch = {"runs": [{"number": number, "run_key": f"sha256:{number:064x}", "run": run} for number in (1, 2)]}
        output = io.BytesIO()
        with tempfile.TemporaryDirectory(prefix="dodona-verified-snapshot-") as folder:
            snapshot = pathlib.Path(folder)
            runtime, locked = locked_node(settings, site.parent, snapshot)

            def simulated_run(argv, folder, **kwargs):
                (snapshot / "node" / "support" / "version.txt").write_bytes(b"changed fixture")
                return 0, b""

            with (patch("local_executor.ROOT", self.project),
                  patch("local_executor.sys.stdout", Mock(buffer=output)),
                  patch("local_executor.watch", side_effect=simulated_run) as launch):
                self.assertEqual(answer_batch(batch, {"node": runtime}, tools, reader=None, locked=locked), 0)
        report_ends = [item["report"]["end"] for item in json.loads(output.getvalue())["reports"]]
        self.assertEqual(report_ends, ["cancelled", "cancelled"])
        self.assertEqual(launch.call_count, 1)

    def test_archive_locked_node_runs_from_its_complete_verified_snapshot(self):
        with tempfile.TemporaryDirectory(prefix="dodona-archive-lock-") as folder:
            site, executable, pin, _ = locked_site(pathlib.Path(folder), archived=True)
            run = dict(self.run_of(test="archive"), platform=pin["platform"], tools=[{"name": "node", "digest": pin["digest"]}])
            report, = self.answer(run, site=site)
            self.assertEqual((report["end"], report.get("exit_status")), ("exited", 0), self.captured(report))
            self.assertIn("ok 1 - reads from the complete pinned runtime snapshot", self.captured(report))
            self.assertEqual(report["tools_ran"], run["tools"])
            lock_file = site.with_name("lock.json")
            original = lock_file.read_bytes()
            lock = json.loads(original)
            lock["entries"][0]["platforms"][0]["upstream"]["published_digest"] = "invalid"
            lock_file.write_text(json.dumps(lock), encoding="utf-8")
            refused = self.batch(run, site=site)
            self.assertEqual(refused.returncode, 1, refused.stderr)
            self.assertIn(b"expected a published SHA-256 identity", refused.stderr)
            self.assertEqual(refused.stdout, b"")
            lock_file.write_bytes(original)
            (executable.parent / "support/version.txt").write_bytes(b"changed support file")
            refused = self.batch(run, site=site)
            self.assertEqual(refused.returncode, 1, refused.stderr)
            self.assertIn(b"locked-tree-digest-mismatch", refused.stderr)
            self.assertEqual(refused.stdout, b"")

    def test_tar_member_node_preserves_archive_provenance_before_running(self):
        import tarfile

        root = pathlib.Path(self.tmp.name)
        site, executable, _, version = locked_site(root)
        member_name = "release/bin/node"
        archive = root / "runtime.tar"
        with tarfile.open(archive, "w") as packed, executable.open("rb") as program:
            member = packed.gettarinfo(str(executable), member_name)
            member.mode |= 0o100
            packed.addfile(member, program)

        settings = json.loads(site.read_text(encoding="utf-8"))
        settings["node_lock"]["archive"] = archive.name
        platform = settings["node_lock"]["platform"]
        site.write_text(json.dumps(settings), encoding="utf-8")
        with archive.open("rb") as data:
            digest = "sha256:" + hashlib.file_digest(data, "sha256").hexdigest()
        lock = site.with_name("lock.json")
        pin = {
            "platform": platform, "entry": executable.name, "tree": executable.parent.name,
            "archive": {"path": archive.name, "member": member_name},
            "upstream": {"source": "https://example.invalid/runtime.tar", "published_digest": digest},
        }
        release = {"entries": [{"kind": "tool", "name": "node", "version": version, "requires": [], "platforms": [pin]}]}
        generated = resolve(release, root, lock)
        lock.write_text(json.dumps(generated), encoding="utf-8")
        selected, = generated["entries"][0]["platforms"]
        run = dict(self.run_of(), platform=platform, tools=[{"name": "node", "digest": selected["digest"]}])
        result, = self.answer(run, site=site)
        self.assertEqual((result["end"], result.get("exit_status")), ("exited", 0), self.captured(result))
        self.assertEqual(result["tools_ran"], run["tools"])

        with archive.open("r+b") as data:
            data.write(b"different archive")
        refused = self.batch(run, site=site)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn(b"published-digest-mismatch: TAR", refused.stderr)
        self.assertEqual(refused.stdout, b"")

    def test_a_locked_tree_refuses_extra_or_changed_bytes(self):
        site, artifact, pin, _ = locked_site(pathlib.Path(self.tmp.name))
        run = dict(self.run_of(), platform=pin["platform"], tools=[{"name": "node", "digest": pin["digest"]}])
        lock_file = site.with_name("lock.json")
        original = lock_file.read_bytes()
        lock = json.loads(original)
        invalid_digest = "sha256:" + "0" * 64
        lock["entries"][0]["platforms"][0]["digest"] = invalid_digest
        lock_file.write_text(json.dumps(lock), encoding="utf-8")
        refused = self.batch(dict(run, tools=[{"name": "node", "digest": invalid_digest}]), site=site)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(b"locked-tree-digest-mismatch", refused.stderr)
        lock_file.write_bytes(original)
        extra = artifact.with_name("extra.txt")
        extra.write_text("unlisted", encoding="utf-8")
        refused = self.batch(run, site=site)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(b"unexpected-tree-contents", refused.stderr)
        extra.unlink()
        artifact.write_bytes(b"changed fixture bytes")
        refused = self.batch(run, site=site)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(b"published-digest-mismatch", refused.stderr)
        self.assertFalse((self.project / "out").exists())


class ChildEnvironment(unittest.TestCase):
    def test_windows_system_root_survives_the_allowlist(self):
        allowed = {"PATH": "fixture-path", "SYSTEMROOT": "fixture-root"}
        with patch.dict("os.environ", dict(allowed, NODE_OPTIONS="fixture-extra"), clear=True):
            self.assertEqual(child_environment(), allowed)


if __name__ == "__main__":
    unittest.main()
