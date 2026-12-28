"""Tests of this site's batch executor for a kernel's run (kernel_executor.py), against a fake queue that runs nothing.

    python3 .github/site/test_kernel_executor.py

Each test sends one batch of two runs, the second naming an input by an identity the file does not have, and reads
what the executor answers: a run whose tools the job did not find as pinned must never come back reported as the
tools asked for, a job that did not end well must never come back `exited`, and a queue that cannot be reached must
make the executor fail rather than answer.
"""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import batch_driver  # noqa: E402
import host  # noqa: E402

# The kind of machine that this site doesn't ask for.
ELSEWHERE = dict(host.PLATFORM, arch="x86_64" if host.PLATFORM["arch"] == "aarch64" else "aarch64")

FAKE_QUEUE = '''
import json, pathlib, sys
src, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
m = json.loads((src / "manifest.json").read_text())
with (pathlib.Path(__file__).parent / "jobs.log").open("a") as log:  # each job, as the cases it was sent
    log.write(json.dumps([c["name"] for c in m["cases"]]) + "\\n")
# "mode:3" applies the mode only to a job holding the run whose key is all 3s; every other job is "ok".
mode, _, only = sys.argv[3].partition(":")
if only and not any(c["name"].endswith("-" + only * 16) for c in m["cases"]):
    mode = "ok"
if mode == "down":
    sys.exit(2)
out = dest / "out"
out.mkdir(parents=True)
pins = {"/site/java": "a" * 64, "/site/tla2tools.jar": PINNED_JAR}
if mode == "other-jar":
    pins["/site/tla2tools.jar"] = "b" * 64
(out / "measured.json").write_text(json.dumps({p: pins.get(p) for p in m["measure"]}))
(out / "versions.json").write_text(json.dumps({p: ("21.0.9" if mode == "old-java" else "21.0.15") for p in m["versions"]}))
if mode != "says-not-where":
    (out / "platform.json").write_text(json.dumps(ELSEWHERE if mode == "elsewhere" else SITE_PLATFORM))
for i, c in enumerate(m["cases"]):
    if not (src / c["cwd"] / "a.tla").exists():
        sys.exit(3)  # the run's input was not sent
    timed_out = mode.startswith("timed-out") and i == 0 and c.get("wall_ms") == 1000
    (out / c["name"]).parent.mkdir(parents=True, exist_ok=True)
    (out / (c["name"] + ".txt")).write_text(" ".join(c["argv"]) + "\\n")
    (out / (c["name"] + ".exit")).write_text("timed-out" if timed_out else "0")
    if mode != "no-seconds":
        (out / (c["name"] + ".seconds")).write_text("2.5")
if mode not in {"no-marker", "timed-out-no-marker"}:
    (out / "complete.json").write_text(json.dumps({"cases": [c["name"] for c in m["cases"]]}))
told = pathlib.Path(__file__).parent / "told.json"  # what a test wants a file of the job to say instead, or null for one that gets lost
for name, text in (json.loads(told.read_text()) if told.exists() else {}).items():
    (out / name).unlink() if text is None else (out / name).write_text(text)
'''


class FakeQueueProject:
    """A project of one model file, and a site whose queue is FAKE_QUEUE."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.where = pathlib.Path(self.tmp.name)
        self.project = self.where / "project"
        (self.project / "spec" / "m").mkdir(parents=True)
        model_bytes = b"---- a\n"
        (self.project / "spec" / "m" / "a.tla").write_bytes(model_bytes)
        _, pinned = host.lock_tools()
        (self.where / "queue.py").write_text(FAKE_QUEUE.replace("PINNED_JAR", repr(pinned["tla2tools"]["sha256"]))
                                             .replace("ELSEWHERE", repr(ELSEWHERE)).replace("SITE_PLATFORM", repr(host.PLATFORM)), encoding="utf-8")
        tools, _ = host.lock_tools()
        self.asked = [{"name": t["name"], "digest": t["digest"]} for t in tools]
        identity = "sha256:" + hashlib.sha256(model_bytes).hexdigest()
        run = {"program": {"tool": "java", "path": "bin/java"}, "args": ["-cp", "${tool:tla2tools}/tla2tools.jar", "tlc2.TLC", "a.tla"],
               "inputs": [{"path": "spec/m/a.tla", "identity": identity}], "outputs": [], "limits": {"wall_ms": 1000},
               "platform": host.PLATFORM, "cwd": "spec/m", "tools": self.asked}
        changed = dict(run, inputs=[{"path": "spec/m/a.tla", "identity": "sha256:" + "0" * 64}])
        self.batch = {"runs": [{"number": 1, "run_key": "sha256:" + "1" * 64, "run": run},
                               {"number": 1, "run_key": "sha256:" + "2" * 64, "run": changed}]}

    def tearDown(self):
        self.tmp.cleanup()

    def tell(self, files: dict[str, str | None]) -> None:
        """What the files of the next jobs say, whatever the queue wrote; None for one that gets lost on the way."""
        (self.where / "told.json").write_text(json.dumps(files), encoding="utf-8")

    def answer(self, mode: str, **settings):
        site = self.where / "site.json"
        site.write_text(json.dumps({"batch_command": [sys.executable, str(self.where / "queue.py"), "{source}", "{dest}", mode],
                                    "executor_name": "test",
                                    "tool_files": {"java/bin/java": "/site/java", "tla2tools/tla2tools.jar": "/site/tla2tools.jar"},
                                    **settings}), encoding="utf-8")
        done = subprocess.run([sys.executable, str(HERE / "kernel_executor.py"), str(site)], cwd=self.project,
                              input=json.dumps(self.batch).encode("utf-8"), capture_output=True)
        if done.returncode != 0:
            return None
        self.assertEqual(done.stdout.count(b"\n"), 1, "one line, and nothing else on standard output")
        return {r["run_key"][7:8]: r["report"] for r in json.loads(done.stdout)["reports"]}


class KernelExecutor(FakeQueueProject, unittest.TestCase):
    def test_a_good_job(self):
        got = self.answer("ok")
        self.assertEqual((got["1"]["end"], got["1"]["exit_status"], got["1"]["tools_ran"]), ("exited", 0, self.asked))
        printed = (self.project / got["1"]["captured_output"]["path"]).read_text(encoding="utf-8")
        self.assertIn("/site/tla2tools.jar", printed)  # the tool file mapped to this site's file
        self.assertEqual(got["2"]["end"], "cancelled")  # an input that is not the file named is never sent

    def test_measured_tools_do_not_echo_requested_digests(self):
        run = self.batch["runs"][0]["run"]
        run["tools"] = [dict(tool, digest="sha256:" + "f" * 64) for tool in self.asked]
        report = self.answer("ok")["1"]
        self.assertEqual(report["tools_ran"], self.asked)

    def test_a_run_that_asks_for_more_than_the_queue_gives_is_not_sent(self):
        # Only what a run prints comes back from the queue, and nothing there holds it to a memory limit.
        first, run = self.batch["runs"][0], self.batch["runs"][0]["run"]
        self.batch["runs"].append({"number": 1, "run_key": "sha256:" + "3" * 64, "run": run})  # one that the queue does get
        for changed, word in (({"outputs": [{"path": "r.txt", "optional": True}]}, "r.txt"),
                              ({"outputs": [{"path": "kept", "directory": True}]}, "kept"),
                              ({"limits": run["limits"] | {"memory_bytes": 1}}, "memory")):
            with self.subTest(changed=changed):
                (self.where / "jobs.log").write_text("", encoding="utf-8")
                first["run"] = run | changed
                report = self.answer("ok")["1"]
                self.assertEqual((report["end"], report["outputs"]), ("unavailable", []))
                self.assertIn(word, (self.project / report["captured_output"]["path"]).read_text(encoding="utf-8"))
                sent = [name for line in (self.where / "jobs.log").read_text(encoding="utf-8").splitlines() for name in json.loads(line)]
                self.assertEqual([name[-16:] for name in sent], ["3" * 16])

    def test_the_queue_gets_the_bytes_that_were_compared(self):
        import kernel_executor
        source = self.project / "spec" / "m" / "a.tla"
        site = self.where / "site.json"
        site.write_text(json.dumps({"tool_files": {"java/bin/java": "/site/java", "tla2tools/tla2tools.jar": "/site/tla2tools.jar"}}), encoding="utf-8")
        sent, true = [], hashlib.sha256

        def compare_and_change(data=b"", **how):
            if data == b"---- a\n":
                source.write_bytes(b"changed right after\n")
            return true(data, **how)

        def send(site, bundle, cases):
            sent.extend((bundle / case["name"] / "spec" / "m" / "a.tla").read_bytes() for case in cases)
            return {"reachable": False}
        with (mock.patch.object(kernel_executor, "ROOT", self.project), mock.patch("sys.argv", ["", str(site)]), mock.patch("sys.stderr", io.StringIO()),
              mock.patch("sys.stdin", mock.Mock(buffer=io.BytesIO(json.dumps(self.batch).encode("utf-8")))),
              mock.patch("hashlib.sha256", side_effect=compare_and_change), mock.patch.object(host, "send_job", side_effect=send)):
            self.assertEqual(kernel_executor.main(), 1)
        self.assertEqual(sent, [b"---- a\n"])

    def test_a_queue_that_cannot_be_reached(self):
        self.assertIsNone(self.answer("down"))

    def test_another_jar(self):
        got = self.answer("other-jar")
        self.assertNotEqual(got["1"]["tools_ran"], self.asked)

    def test_java_below_the_floor(self):
        got = self.answer("old-java")
        self.assertNotEqual(got["1"]["tools_ran"], self.asked)

    def test_a_job_without_its_end_marker(self):
        got = self.answer("no-marker")
        self.assertEqual({r["end"] for r in got.values()}, {"cancelled"})

    def test_a_job_whose_files_are_not_all_there(self):
        self.batch["runs"].append({"number": 1, "run_key": "sha256:" + "3" * 64, "run": self.batch["runs"][0]["run"]})
        for kind in (".txt", ".exit"):
            with self.subTest(kind=kind):
                self.tell({f"runs/r1-{'3' * 16}{kind}": None})
                self.assertEqual({report["end"] for report in self.answer("ok").values()}, {"cancelled"})

    def test_case_timeout_preserves_the_other_run(self):
        run = self.batch["runs"][0]["run"]
        self.batch["runs"].append({"number": 1, "run_key": "sha256:" + "3" * 64, "run": run})
        got = self.answer("timed-out")
        self.assertEqual(got["1"]["end"], "timed-out")
        self.assertNotIn("exit_status", got["1"])
        self.assertEqual((got["3"]["end"], got["3"]["exit_status"]), ("exited", 0))
        incomplete = self.answer("timed-out-no-marker")
        self.assertEqual({report["end"] for report in incomplete.values()}, {"cancelled"})


class SplitBatch(FakeQueueProject, unittest.TestCase):
    """A batch goes to the queue as several jobs (issue 327), and every rule about a job holds for each of them."""
    ALONE = {"batch_target_seconds": 1, "batch_timeout_seconds": 1, "native_batch_wait_floor_ms": 3_600_000}

    def setUp(self):
        super().setUp()
        self.batch["runs"].append({"number": 1, "run_key": "sha256:" + "3" * 64, "run": self.batch["runs"][0]["run"]})

    def jobs(self) -> list[list[str]]:
        log = self.where / "jobs.log"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

    def test_each_run_in_a_job_of_its_own(self):
        got = self.answer("ok", **self.ALONE)
        self.assertEqual(self.jobs(), [["runs/r1-" + "1" * 16], ["runs/r1-" + "3" * 16]])
        self.assertEqual([got[k]["end"] for k in "123"], ["exited", "cancelled", "exited"])

    def test_a_small_batch_is_one_job(self):
        self.answer("ok")
        self.assertEqual(self.jobs(), [["runs/r1-" + "1" * 16, "runs/r1-" + "3" * 16]])

    def test_a_job_without_its_end_marker_cancels_only_its_own_runs(self):
        got = self.answer("no-marker:3", **self.ALONE)
        self.assertEqual((got["1"]["end"], got["1"]["exit_status"], got["3"]["end"]), ("exited", 0, "cancelled"))
        self.assertNotIn("exit_status", got["3"])

    def test_each_run_is_reported_with_the_tools_its_own_job_measured(self):
        got = self.answer("other-jar:3", **self.ALONE)
        self.assertEqual(got["1"]["tools_ran"], self.asked)
        self.assertNotEqual(got["3"]["tools_ran"], self.asked)

    def test_a_job_that_did_not_reach_the_queue_cancels_only_its_own_runs(self):
        got = self.answer("down:3", **self.ALONE)
        self.assertEqual((got["1"]["end"], got["3"]["end"]), ("exited", "cancelled"))
        self.assertIsNone(self.answer("down", **self.ALONE))  # no job reached it: the whole batch is unavailable

    def test_no_job_is_sent_that_could_not_end_before_the_kernel_stops_waiting(self):
        got = self.answer("ok", **dict(self.ALONE, batch_timeout_seconds=3600, native_batch_wait_floor_ms=1))
        self.assertEqual(self.jobs(), [["runs/r1-" + "1" * 16]])  # the first job is always sent
        self.assertEqual((got["1"]["end"], got["3"]["end"]), ("exited", "cancelled"))

    def test_the_seconds_each_case_took_are_kept_with_the_table(self):
        import kernel_executor
        table = self.where / "seconds.json"
        table.write_text(json.dumps({"seconds": {"other case": 7}}), encoding="utf-8")

        def kept():
            return json.loads((self.project / "out" / "kernel-runs" / "case-seconds.json").read_text(encoding="utf-8"))

        self.answer("ok", case_seconds="seconds.json")
        self.assertEqual(kept()["seconds"], {"other case": 7, kernel_executor.case_key(self.batch["runs"][0]["run"]): 3})
        self.assertIs(kept()["complete"], False)  # the second run was cancelled, so this table is no refresh
        self.answer("no-marker", case_seconds="seconds.json")
        self.assertIs(kept()["complete"], False)  # no job ended well, so no run's seconds were measured
        self.batch["runs"] = [item for item in self.batch["runs"] if not item["run_key"].endswith("2" * 64)]
        self.answer("no-seconds", case_seconds="seconds.json")
        self.assertIs(kept()["complete"], False)  # every run exited, but none recorded its seconds
        self.answer("ok", case_seconds="seconds.json")
        self.assertIs(kept()["complete"], True)  # nothing cancelled and every run's seconds recorded


class SplitPacking(unittest.TestCase):
    def test_first_fit_decreasing_and_a_long_case_alone(self):
        import kernel_executor
        self.assertEqual(kernel_executor.pack([40, 250, 40, 70, 40], 100), [[1], [3], [0, 2], [4]])
        self.assertEqual(kernel_executor.pack([], 100), [])

    def test_unknown_cases_are_packed_apart_from_known_ones(self):
        import kernel_executor
        # Known 1700 s of work would otherwise take the two 60 s unknown cases, either of which may run for its wall limit.
        self.assertEqual(kernel_executor.plan([1700, 60, 60, 40], [True, False, False, True], 1800), [[0, 3], [1, 2]])
        self.assertEqual(kernel_executor.plan([60, 60], [False, False], 100), [[0], [1]])

    def test_estimates_come_from_the_table_within_the_wall_limit(self):
        import kernel_executor
        run = {"program": {"tool": "java", "path": "bin/java"}, "cwd": "spec/m", "args": ["a.tla"], "limits": {"wall_ms": 200_000}}
        key = kernel_executor.case_key(run)
        self.assertEqual(key, '["java/bin/java", "spec/m", "a.tla"]')
        self.assertEqual(kernel_executor.estimate(run, {}), kernel_executor.UNKNOWN_CASE_SECONDS)
        self.assertEqual(kernel_executor.estimate(run, {key: 120}), 120)
        self.assertEqual(kernel_executor.estimate(run, {key: 900}), 200)  # never above the run's own limit
        self.assertEqual(kernel_executor.estimate(run, {key: 0}), 1)

    def test_cases_whose_arguments_differ_only_in_spacing_get_different_keys(self):
        import kernel_executor
        base = {"program": {"tool": "java", "path": "bin/java"}, "cwd": "spec/m"}
        one = kernel_executor.case_key({**base, "args": ["a b"]})
        two = kernel_executor.case_key({**base, "args": ["a", "b"]})
        moved = kernel_executor.case_key({**base, "cwd": "spec/m a", "args": ["b"]})
        self.assertNotEqual(one, two)
        self.assertNotEqual(two, moved)

    def test_the_site_table_is_read(self):
        import kernel_executor
        site_file = HERE / "executor.json"
        site = json.loads(site_file.read_text(encoding="utf-8"))
        table = kernel_executor.known_seconds(site, site_file)
        self.assertGreater(len(table), 0, "the site names a table of case seconds that cannot be read")
        self.assertLessEqual(site["batch_timeout_seconds"], 3600)
        self.assertLess(site.get("batch_target_seconds", kernel_executor.TARGET_SECONDS), site["batch_timeout_seconds"])


class QueueSessionEnrollment(unittest.TestCase):
    def setUp(self):
        self.enrollment = {
            "id": "a" * 32,
            "project": "team/project",
            "digest": "b" * 64,
        }
        self.row = {**self.enrollment, "uid": 1001, "status": "completed", "native_exit": 0}
        self.command = ("queue-client", "--socket", "queue.sock")

    def get_store(self, row, *, ids=(1001, 1001), exit_status=0):
        from queue_session import enroll

        answer = subprocess.CompletedProcess([], exit_status, stdout=json.dumps(row).encode("utf-8"), stderr=b"")
        with mock.patch("queue_session.local_user_ids", return_value=ids), \
                mock.patch("queue_session.subprocess.run", return_value=answer) as queue:
            result = enroll(self.command, self.enrollment)
        return result, queue

    def test_only_the_local_owner_can_admit_the_registered_namespace(self):
        admitted, queue = self.get_store(self.row)
        self.assertRegex(admitted, r"^sha256:[0-9a-f]{64}$")
        repeated, _ = self.get_store({**self.row, "status": "completed", "outputs_expired": {}})
        self.assertEqual(admitted, repeated)
        [call] = queue.call_args_list
        self.assertEqual(tuple(call.args[0]), (*self.command, "status", self.enrollment["id"]))
        self.assertNotIn("TLA_QUEUE_HOST", call.kwargs["env"])
        self.assertNotIn("TLA_QUEUE_SOCKET", call.kwargs["env"])

    def test_read_access_as_an_operator_cannot_admit_another_owners_row(self):
        admitted, queue = self.get_store(self.row, ids=(1010, 1010))
        self.assertIsNone(admitted)
        self.assertEqual(queue.call_count, 1)

    def test_real_and_effective_user_must_match_before_contacting_the_queue(self):
        admitted, queue = self.get_store(self.row, ids=(1001, 1010))
        self.assertIsNone(admitted)
        queue.assert_not_called()

    def test_changed_missing_or_unavailable_rows_cannot_admit(self):
        for row, exit_status in [
            ({**self.row, "id": "c" * 32}, 0),
            ({**self.row, "project": "other/project"}, 0),
            ({**self.row, "digest": "c" * 64}, 0),
            ({**self.row, "uid": "1001"}, 0),
            ({}, 0),
            (self.row, 75),
        ]:
            with self.subTest(row=row, exit_status=exit_status):
                admitted, _ = self.get_store(row, exit_status=exit_status)
                self.assertIsNone(admitted)


class QueueSessionSubmission(unittest.TestCase):
    def setUp(self):
        self.command = ("queue-client", "--socket", "queue.sock")
        self.key = "sha256:" + "3" * 64
        self.job = "4" * 32

    def send(self, response, *, status=0, diagnostic=b"", key=None):
        from queue_session import submit_bundle

        answer = subprocess.CompletedProcess([], status, stdout=json.dumps(response).encode(), stderr=diagnostic)
        with mock.patch("queue_session.subprocess.run", return_value=answer) as queue:
            result = submit_bundle(self.command, "team/project", pathlib.Path("bundle"), 60,
                                   ("python", "-I", "batch_driver.py", "manifest.json"), key or self.key)
        return result, queue

    def test_submit_reuses_the_whole_key_and_accepts_only_its_matching_handle(self):
        answer = {"job": self.job, "job_id": self.job, "request_key": "3" * 64, "status": "queued"}
        pending, queue = self.send(answer)
        recovered, _ = self.send({**answer, "status": "completed"})
        self.assertEqual(pending, {"body": {"handle": self.job}})
        self.assertEqual(recovered, pending)
        [call] = queue.call_args_list
        self.assertEqual(tuple(call.args[0][:4]), (*self.command, "submit"))
        argv = call.args[0]
        self.assertEqual(argv[argv.index("--request-key") + 1], "3" * 64)
        self.assertNotIn("run", argv)

    def test_missing_or_unexpected_acceptance_stays_unavailable(self):
        for response, code in [
            ({}, 0),
            ({"job": self.job, "job_id": "5" * 32, "request_key": "3" * 64}, 0),
            ({"job": self.job, "job_id": self.job, "request_key": "5" * 64}, 0),
            ({"job": self.job, "job_id": self.job, "request_key": "3" * 64}, 75),
        ]:
            with self.subTest(response=response, code=code):
                result, _ = self.send(response, status=code)
                self.assertEqual(result, {"code": "unavailable"})

    def test_only_the_queue_request_conflict_is_a_conflict(self):
        message = b"tla-queue: request key already binds different inputs; no local execution fallback\n"
        conflict, _ = self.send({}, status=75, diagnostic=message)
        outage, _ = self.send({}, status=75, diagnostic=b"connection lost")
        self.assertEqual(conflict, {"code": "submission-conflict"})
        self.assertEqual(outage, {"code": "unavailable"})

    def test_an_invalid_key_never_reaches_the_queue(self):
        result, queue = self.send({}, key="short")
        self.assertEqual(result, {"code": "unavailable"})
        queue.assert_not_called()


class QueueSessionPoll(unittest.TestCase):
    def setUp(self):
        self.command = ("queue-client", "--socket", "queue.sock")
        self.job = "4" * 32
        self.row = {"id": self.job, "project": "team/project", "uid": 1001,
                    "digest": "2" * 64, "request_key": "3" * 64,
                    "status": "completed", "native_exit": 0}
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.destination = pathlib.Path(self.scratch.name) / "fetched"

    def poll(self, first, fetched=None, *, cancel=False):
        from queue_session import recover_bundle

        effects = [(first, "")]
        if fetched is not None:
            effects.append((fetched, ""))
        with mock.patch("queue_session.local_user_ids", return_value=(1001, 1001)), \
                mock.patch("queue_session.queue_response", side_effect=effects) as queue:
            returned = recover_bundle(self.command, "team/project", self.job, self.destination, cancel=cancel)
        return returned, queue

    def test_completed_job_requires_matching_fetched_completion(self):
        receipt, queue = self.poll(self.row, self.row)
        self.assertEqual(receipt, self.row)
        self.assertEqual([call.args for call in queue.call_args_list], [
            (self.command, "status", self.job),
            (self.command, "result", "--fetch", str(self.destination), self.job),
        ])
        for name, value in [("id", "5" * 32), ("digest", "6" * 64), ("request_key", "7" * 64),
                            ("uid", 1010), ("status", "running"), ("native_exit", 1)]:
            with self.subTest(field=name):
                rejected, _ = self.poll(self.row, {**self.row, name: value})
                self.assertEqual(rejected, {"code": "unavailable"})

    def test_running_and_matching_terminal_loss_differ(self):
        running, queue = self.poll({**self.row, "status": "running"})
        self.assertEqual(running, {"body": {"state": "running"}})
        self.assertEqual(queue.call_count, 1)
        lost, queue = self.poll({**self.row, "status": "interrupted", "native_exit": None})
        self.assertEqual(lost, {"body": {"state": "lost", "handle": self.job}})
        self.assertEqual(queue.call_count, 1)

    def test_wrong_namespace_empty_status_and_expired_capture_never_count_as_loss(self):
        for row in [
            {**self.row, "id": "5" * 32, "status": "failed"},
            {**self.row, "uid": 1002, "status": "failed"},
            {**self.row, "project": "other/project", "status": "failed"},
            {**self.row, "outputs_expired": {}},
            {**self.row, "native_exit": 1},
            {},
        ]:
            with self.subTest(row=row):
                reply, queue = self.poll(row)
                self.assertEqual(reply, {"code": "unavailable"})
                self.assertEqual(queue.call_count, 1)

    def test_cancel_does_not_report_loss_before_the_queue_does(self):
        running = {**self.row, "status": "running"}
        reply, queue = self.poll(running, running, cancel=True)
        self.assertEqual(reply, {"body": {"state": "running"}})
        self.assertEqual([call.args for call in queue.call_args_list], [
            (self.command, "status", self.job), (self.command, "cancel", self.job),
        ])
        reply, queue = self.poll({**running, "project": "other/project"}, cancel=True)
        self.assertEqual(reply, {"code": "unavailable"})
        queue.assert_called_once_with(self.command, "status", self.job)


class QueueSessionBundle(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = pathlib.Path(self.scratch.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        (self.root / "model").mkdir()
        model = b"model fixture"
        (self.root / "model" / "a.tla").write_bytes(model)
        tools, self.pins = host.lock_tools()
        self.tools = [{name: tool[name] for name in ("name", "digest")} for tool in tools]
        self.where = {"java/bin/java": "/fixture/java", "tla2tools/tla2tools.jar": "/fixture/tla2tools.jar"}
        self.key = "3" * 64
        self.job = "4" * 32
        self.run = {"program": {"tool": "java", "path": "bin/java"},
                    "args": ["-cp", "${tool:tla2tools}/tla2tools.jar", "tlc2.TLC", "a.tla"],
                    "inputs": [{"path": "model/a.tla", "identity": "sha256:" + hashlib.sha256(model).hexdigest()}],
                    "outputs": [], "tools": self.tools, "platform": host.PLATFORM, "cwd": "model",
                    "limits": {"wall_ms": 1000, "output_bytes": 10000}}

    def test_staged_source_binds_the_complete_immutable_run(self):
        from queue_session import stage_bundle

        stage_bundle(self.root, self.bundle, self.where, self.key, self.run)
        expected = ["batch_driver.py", "manifest.json", "run.json", f"runs/{self.key}/model/a.tla"]
        self.assertEqual(sorted(p.relative_to(self.bundle).as_posix() for p in self.bundle.rglob("*") if p.is_file()),
                         expected)
        self.assertEqual(json.loads((self.bundle / "run.json").read_bytes()), self.run)
        case, = json.loads((self.bundle / "manifest.json").read_bytes())["cases"]
        self.assertEqual(case, {"name": f"runs/{self.key}", "cwd": f"runs/{self.key}/model",
                                "argv": ["/fixture/java", "-cp", "/fixture/tla2tools.jar", "tlc2.TLC", "a.tla"],
                                "wall_ms": 1000})

    def test_changed_input_or_path_outside_the_project_is_refused(self):
        from queue_session import stage_bundle

        (self.root / "model" / "a.tla").write_bytes(b"changed")
        with self.assertRaises(host.Refused):
            stage_bundle(self.root, self.bundle, self.where, self.key, self.run)
        moved = {**self.run, "inputs": [{**self.run["inputs"][0], "path": "../a.tla"}]}
        with self.assertRaises(host.Refused):
            stage_bundle(self.root, self.bundle, self.where, self.key, moved)

    def test_capture_is_read_only_after_the_exact_completion_marker(self):
        from queue_session import finished_report

        kept = self.root / "fetched" / "out"
        cases = kept / "runs"
        cases.mkdir(parents=True)
        (cases / f"{self.key}.txt").write_bytes(b"fixture output")
        (cases / f"{self.key}.exit").write_bytes(b"0")
        (kept / "measured.json").write_text(json.dumps({self.where[pin["file"]]: pin.get("sha256") or "a" * 64
                                                       for pin in self.pins.values()}))
        (kept / "versions.json").write_text(json.dumps({self.where["java/bin/java"]: "21.0.15"}))
        (kept / "platform.json").write_text(json.dumps(host.PLATFORM))

        with self.assertRaises(host.Refused):
            finished_report(self.root, self.root / "fetched", self.where, self.key, self.job)
        (kept / "complete.json").write_text(json.dumps({"cases": [f"runs/{self.key}"]}))
        answer = finished_report(self.root, self.root / "fetched", self.where, self.key, self.job)
        self.assertEqual((answer["handle"], answer["end"], answer["exit_status"], answer["tools_ran"]),
                         (self.job, "exited", 0, self.tools))
        self.assertEqual((self.root / answer["captured_output"]["path"]).read_bytes(), b"fixture output")

    def test_completed_replay_recovers_one_worker_start_after_the_first_reply_is_lost(self):
        from io import BytesIO
        from queue_session import enroll, serve

        command = ("queue-client", "--socket", "queue.sock")
        enrollment = {"id": "a" * 32, "project": "team/project", "digest": "b" * 64}
        settings = {"enrollment": enrollment, "worker_python": "python"}
        site = {"tool_files": self.where, "batch_timeout_seconds": 60}
        store = self.root / "fake-broker.json"
        admitted = {**enrollment, "uid": 1001}
        accepted = {"id": self.job, "project": enrollment["project"], "uid": 1001,
                    "digest": "c" * 64, "request_key": self.key, "status": "completed", "native_exit": 0}
        source_snapshots = []
        operations = []

        def queue(argv, **_):
            operation = argv[3]
            operations.append(operation)
            if operation == "submit":
                source = pathlib.Path(argv[argv.index("--source") + 1])
                snapshot = {p.relative_to(source).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in source.rglob("*") if p.is_file()}
                source_snapshots.append(snapshot)
                self.assertEqual(argv[argv.index("--request-key") + 1], self.key)
                if not store.exists():
                    marker = json.loads((source / "manifest.json").read_bytes())["cases"][0]["name"]
                    store.write_text(json.dumps({"snapshot": snapshot, "starts": [marker]}))
                    return subprocess.CompletedProcess(argv, 75, stdout=b"", stderr=b"lost acknowledgment")
                self.assertEqual(json.loads(store.read_bytes())["snapshot"], snapshot)
                answer = {"job": self.job, "job_id": self.job, "request_key": self.key, "status": "completed"}
            elif operation == "status":
                answer = admitted if argv[-1] == enrollment["id"] else accepted
            elif operation == "result":
                destination = pathlib.Path(argv[argv.index("--fetch") + 1]) / "out"
                (destination / "runs").mkdir(parents=True)
                marker = json.loads(store.read_bytes())["starts"][0]
                (destination / "complete.json").write_text(json.dumps({"cases": [marker]}))
                (destination / "measured.json").write_text(json.dumps({
                    self.where[pin["file"]]: pin.get("sha256") or "a" * 64 for pin in self.pins.values()}))
                (destination / "versions.json").write_text(json.dumps({self.where["java/bin/java"]: "21.0.15"}))
                (destination / "platform.json").write_text(json.dumps(host.PLATFORM))
                (destination / f"{marker}.exit").write_bytes(b"0")
                (destination / f"{marker}.txt").write_bytes(b"one test-double start")
                answer = accepted
            else:
                self.fail(f"unexpected queue operation {operation!r}")
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(answer).encode(), stderr=b"")

        def session(*bodies):
            identity = enroll(command, enrollment)
            self.assertIsNotNone(identity)
            messages = [{"type": "hello", "echo": "session", "protocol": ["0.2"],
                         "limits": {"max_line_bytes": 1048576, "deadline_ms": 10000}}]
            messages.extend({"type": "request", "id": str(ident), "capability": "run.submit", "body": body}
                            for ident, body in enumerate(bodies, 1))
            incoming = BytesIO(b"".join(json.dumps(message).encode() + b"\n" for message in messages))
            outgoing = BytesIO()
            serve(self.root, site, settings, command, identity, incoming, outgoing)
            return [json.loads(line) for line in outgoing.getvalue().splitlines()]

        request = {"op": "submit", "key": "sha256:" + self.key, "run": self.run}
        with mock.patch("queue_session.local_user_ids", return_value=(1001, 1001)), \
                mock.patch("queue_session.subprocess.run", side_effect=queue):
            first = session(request)
            recovered = session(request, {"op": "poll", "handle": self.job})
        self.assertEqual(first[0], recovered[0])
        self.assertEqual(first[1]["code"], "unavailable")
        self.assertEqual(recovered[1]["body"], {"handle": self.job})
        report = recovered[2]["body"]["report"]
        self.assertEqual(recovered[2]["body"]["state"], "finished")
        self.assertEqual(report["handle"], self.job)
        self.assertEqual(report["tools_ran"], self.tools)
        self.assertEqual((self.root / report["captured_output"]["path"]).read_bytes(), b"one test-double start")
        self.assertEqual(operations, ["status", "submit", "status", "submit", "status", "result"])
        self.assertEqual(len(source_snapshots), 2)
        self.assertEqual(source_snapshots[0], source_snapshots[1])
        self.assertEqual(json.loads(store.read_bytes())["starts"], [f"runs/{self.key}"],
                         "executor started the same submission key more than once")


class QueueSessionWire(unittest.TestCase):
    def test_submit_returns_the_original_handle_after_a_fresh_provider_session(self):
        from io import BytesIO
        from queue_session import serve

        root = pathlib.Path.cwd()
        site = {"tool_files": {}, "batch_timeout_seconds": 60}
        settings = {"enrollment": {"project": "team/project"}, "worker_python": "python"}
        command = ("queue-client", "--socket", "queue.sock")
        identity = "sha256:" + "1" * 64
        key = "sha256:" + "2" * 64
        handle = "3" * 32
        hello = {"type": "hello", "echo": "session", "protocol": ["0.2"],
                         "limits": {"max_line_bytes": 1048576, "deadline_ms": 10000}}
        run = {"type": "request", "id": "1", "capability": "run.submit",
               "body": {"op": "submit", "key": key, "run": {}}}

        def invoke():
            incoming = BytesIO(b"".join(json.dumps(message).encode() + b"\n"
                                        for message in (hello, run, {"type": "shutdown"})))
            outgoing = BytesIO()
            serve(root, site, settings, command, identity, incoming, outgoing)
            return [json.loads(line) for line in outgoing.getvalue().splitlines()]

        with mock.patch("queue_session.stage_bundle") as stage, \
                mock.patch("queue_session.submit_bundle", return_value={"body": {"handle": handle}}) as submit:
            first = invoke()
            second = invoke()
        self.assertEqual(first, second)
        self.assertEqual(first[0]["manifest"]["x-run-submit-store"], identity)
        self.assertEqual(first[1], {"type": "result", "id": "1", "capability": "run.submit",
                                    "body": {"handle": handle}})
        self.assertEqual(stage.call_count, 2)
        self.assertEqual(submit.call_count, 2)
        self.assertEqual([call.args[-1] for call in submit.call_args_list], [key, key])


DROPPING_QUEUE = '''
import json, pathlib, sys
log, dest, key, src, mode = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3], pathlib.Path(sys.argv[4]), sys.argv[5]
if dest.exists():
    sys.exit(64)  # the queue's client refuses a fetch destination that is already there
seen = log.read_text().splitlines() if log.exists() else []
with log.open("a") as kept:  # every invocation, as the request key it was given
    kept.write(key + "\\n")
if mode == "unavailable" or (mode == "drop-once" and key not in seen):
    sys.exit(75)  # the job is recorded under its key, the wait drops, and nothing is fetched
m = json.loads((src / "manifest.json").read_text())
out = dest / "out"
out.mkdir(parents=True)
(out / "measured.json").write_text(json.dumps({p: "a" * 64 for p in m["measure"]}))
(out / "versions.json").write_text(json.dumps({p: "21.0.15" for p in m["versions"]}))
(out / "platform.json").write_text(json.dumps(SITE_PLATFORM))
for c in m["cases"]:
    (out / c["name"]).parent.mkdir(parents=True, exist_ok=True)
    (out / (c["name"] + ".txt")).write_text("ran\\n")
    (out / (c["name"] + ".exit")).write_text("0")
if mode == "ended-badly":
    sys.exit(77)  # the queue ended the job other than completed: its files are fetched, it has no end marker
(out / "complete.json").write_text(json.dumps({"cases": [c["name"] for c in m["cases"]]}))
'''


class DroppedWait(unittest.TestCase):
    """The queue keeps a job whose client lost its wait, and finishes it (issue 345). Asking again under the same
    request key must collect that job, not leave its cases cancelled and not send them again as new work."""
    CASES = [{"name": "m/c", "cwd": ".", "argv": ["x"]}]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.where = pathlib.Path(self.tmp.name)
        (self.where / "queue.py").write_text(DROPPING_QUEUE.replace("SITE_PLATFORM", repr(host.PLATFORM)), encoding="utf-8")
        self.bundle = self.where / "bundle"
        self.bundle.mkdir()
        pause = mock.patch.object(host, "JOB_RETRY_PAUSE_SECONDS", 0)
        pause.start()
        self.addCleanup(pause.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def send(self, mode: str, *, key: bool = True) -> dict:
        command = [sys.executable, str(self.where / "queue.py"), str(self.where / "keys.log"), "{dest}",
                   "{request_key}" if key else "no-key", "{source}", mode]
        site = {"batch_command": command,
                "tool_files": {"java/bin/java": "/site/java", "tla2tools/tla2tools.jar": "/site/tla2tools.jar"}}
        printed = io.StringIO()
        with mock.patch("sys.stdout", new=printed):
            job = host.send_job(site, self.bundle, self.CASES)
        self.asked_again = printed.getvalue().count("asking again for the same job")
        return job

    def keys(self) -> list[str]:
        return (self.where / "keys.log").read_text(encoding="utf-8").splitlines()

    def test_a_dropped_wait_is_reattached_under_the_same_key(self):
        job = self.send("drop-once")
        self.assertEqual((job["reachable"], job["complete"], job["exit"]), (True, True, 0))
        self.assertEqual((job["fetched"] / "m" / "c.exit").read_text(encoding="utf-8"), "0")
        self.assertEqual(job["measured"], {"java/bin/java": "a" * 64, "tla2tools/tla2tools.jar": "a" * 64})
        keys = self.keys()
        self.assertEqual(len(keys), 2)
        self.assertEqual(keys[0], keys[1])  # the same job asked for again, not a new one
        self.assertRegex(keys[0], r"^[0-9a-f]{32}$")
        self.assertEqual(self.asked_again, 1)  # one line for the re-attach

    def test_a_queue_that_stays_unreachable_is_asked_a_fixed_number_of_times(self):
        job = self.send("unavailable")
        self.assertEqual((job["reachable"], job["complete"], job["exit"]), (False, False, 75))
        keys = self.keys()
        self.assertEqual((len(keys), len(set(keys)), self.asked_again), (host.JOB_ATTEMPTS, 1, host.JOB_ATTEMPTS - 1))

    def test_a_job_that_ended_badly_is_reported_again_and_stays_incomplete(self):
        # Each ask fetches the job's files into the destination; the next ask needs it cleared, or the client refuses.
        job = self.send("ended-badly")
        self.assertEqual((job["reachable"], job["complete"], job["exit"]), (True, False, 77))
        keys = self.keys()
        self.assertEqual((len(keys), len(set(keys)), self.asked_again), (host.JOB_ATTEMPTS, 1, host.JOB_ATTEMPTS - 1))

    def test_each_job_has_a_key_of_its_own(self):
        self.send("drop-once")
        first = self.keys()[0]
        (self.where / "keys.log").unlink()
        shutil.rmtree(self.where / "fetched")
        self.send("drop-once")
        self.assertNotEqual(self.keys()[0], first)

    def test_a_command_without_a_request_key_is_sent_once(self):
        job = self.send("drop-once", key=False)  # asking again could only start new work
        self.assertEqual((job["complete"], self.keys()), (False, ["no-key"]))


THIS_SYSTEM = {"linux": "linux", "darwin": "macos", "win32": "windows"}[sys.platform]


class WhereAJobRan(FakeQueueProject, unittest.TestCase):
    """The queue got machines of a second kind, and every report went on naming the platform in the site's file (issue 544)."""

    def sent(self, mode: str) -> tuple[dict, list[str]]:
        """A job of two cases that the queue ran in this mode, and the last words of the command that sent it."""
        asked = self.where / "asked.json"
        client = ("import json, pathlib, runpy, sys\n"
                  f"pathlib.Path({str(asked)!r}).write_text(json.dumps(sys.argv[4:]))\n"
                  f"runpy.run_path({str(self.where / 'queue.py')!r}, run_name='__main__')\n")
        (self.where / "client.py").write_text(client, encoding="utf-8")
        bundle = pathlib.Path(tempfile.mkdtemp(dir=self.where)) / "bundle"
        shutil.copytree(self.project / "spec", bundle / "spec")
        site = {"batch_command": [sys.executable, str(self.where / "client.py"), "{source}", "{dest}", mode, "{platform}"],
                "tool_files": {"java/bin/java": "/site/java", "tla2tools/tla2tools.jar": "/site/tla2tools.jar"}}
        with mock.patch("sys.stdout", new=io.StringIO()):
            job = host.send_job(site, bundle, [{"name": name, "cwd": "spec/m", "argv": ["x"]} for name in ("m/c", "m/d")])
        return job, json.loads(asked.read_text(encoding="utf-8"))

    def test_a_report_names_the_machine_that_its_job_measured(self):
        for mode, ran_on in (("ok", host.PLATFORM), ("elsewhere", ELSEWHERE)):
            with self.subTest(mode=mode):
                report = self.answer(mode)["1"]
                self.assertEqual((report["end"], report["platform"]), ("exited", ran_on))

    def test_a_job_that_does_not_say_where_it_ran_gives_no_result(self):
        report = self.answer("says-not-where")["1"]
        self.assertEqual((report["end"], report.get("exit_status")), ("cancelled", None))

    def test_only_a_job_on_the_platform_asked_for_can_be_judged(self):
        for mode, fault in (("ok", None), ("elsewhere", "platform-mismatch"), ("says-not-where", "job-incomplete")):
            with self.subTest(mode=mode):
                job, asked = self.sent(mode)
                self.assertEqual((host.job_fault(job), asked), (fault, [host.platform_name()]))

    # Each names a system and an architecture in one way only, or it says nothing about where the job ran.
    UNCLEAR = ('{"os": "linux", "libc": "gnu", "arch": "x86_64", "arch": "aarch64"}', "{}", '{"os": "linux"}', '{"arch": "aarch64"}',
               '{"os": "linux", "arch": ""}', '{"os": ["linux"], "arch": "aarch64"}', '["linux", "aarch64"]', "null", '{"os": "linux", ')

    def test_a_job_that_is_unclear_about_its_machine_gives_no_result(self):
        for text in self.UNCLEAR:
            with self.subTest(text=text):
                self.tell({"platform.json": text})
                job, _ = self.sent("ok")
                self.assertEqual((host.job_fault(job), job["platform"]), ("job-incomplete", None))

    def test_no_file_of_a_job_may_name_a_thing_twice(self):
        _, pins = host.lock_tools()
        jar = pins["tla2tools"]["sha256"]
        for name, text, fault in (("complete.json", '{"cases": ["m/other"], "cases": ["m/c", "m/d"]}', "job-incomplete"),
                                  ("measured.json", f'{{"/site/java": "a", "/site/tla2tools.jar": "b", "/site/tla2tools.jar": "{jar}"}}', "tool-unmeasured"),
                                  ("versions.json", '{"/site/java": "1.0", "/site/java": "21.0.15"}', "tool-mismatch")):
            with self.subTest(name=name):
                self.tell({name: text})
                self.assertEqual(host.job_fault(self.sent("ok")[0]), fault)

    def test_a_job_whose_output_got_lost_gives_no_result(self):
        for kind in (".txt", ".exit"):
            with self.subTest(kind=kind):
                self.tell({f"m/c{kind}": None})
                self.assertFalse(self.sent("ok")[0]["complete"])

    def test_a_session_asks_for_the_platform_and_names_the_one_measured(self):
        import queue_session

        tools, pins = host.lock_tools()
        where = {"java/bin/java": "/site/java", "tla2tools/tla2tools.jar": "/site/tla2tools.jar"}
        with mock.patch.object(queue_session, "submit_bundle", return_value={}) as sent:
            queue_session.answer_request(self.project, {"tool_files": where}, {"enrollment": {"project": "team/project"}, "worker_python": "python"}, ("queue", "", ""),
                                         {"op": "submit", "key": self.batch["runs"][0]["run_key"], "run": self.batch["runs"][0]["run"]})
        self.assertEqual(sent.call_args.args[4], ("python", "-I", "batch_driver.py", "manifest.json", host.platform_name()))
        key, job = "1" * 64, "4" * 32
        out = self.where / "fetched" / "out"
        (out / "runs").mkdir(parents=True)
        for name, body in (("complete.json", {"cases": [f"runs/{key}"]}), ("versions.json", {"/site/java": "21.0.15"}),
                           ("measured.json", {where[pin["file"]]: pin.get("sha256") or "a" * 64 for pin in pins.values()})):
            (out / name).write_text(json.dumps(body), encoding="utf-8")
        (out / "runs" / f"{key}.txt").write_bytes(b"ran")
        (out / "runs" / f"{key}.exit").write_bytes(b"0")
        for text in (None, *self.UNCLEAR):
            if text is not None:
                (out / "platform.json").write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(host.Refused):
                queue_session.finished_report(self.project, out.parent, where, key, job)
        for ran_on in (host.PLATFORM, ELSEWHERE):
            (out / "platform.json").write_text(json.dumps(ran_on), encoding="utf-8")
            self.assertEqual(queue_session.finished_report(self.project, out.parent, where, key, job)["platform"], ran_on)


class TheDriversMachine(unittest.TestCase):
    """The driver measures the machine it runs on, and starts nothing on a kind that its job doesn't ask for (issue 544)."""

    def drive(self, machine: str, *asked: str, libc: tuple[str, str] = ("glibc", "2.39")) -> tuple[int, int, dict | None, bool, str]:
        """How the driver ended, how many cases it started, what it measured, whether it marked its end, and what it said."""
        with tempfile.TemporaryDirectory() as directory:
            where = pathlib.Path(directory)
            manifest, out = where / "manifest.json", where / "out"
            manifest.write_text(json.dumps({"out": str(out), "cases": [{"name": "cases/only", "cwd": str(where), "argv": ["only"]}]}), encoding="utf-8")
            ran = subprocess.CompletedProcess(["only"], 0, stdout=b"finished", stderr=b"")
            with mock.patch("platform.machine", return_value=machine), mock.patch("platform.libc_ver", return_value=libc), \
                    mock.patch.object(batch_driver, "inside_the_executor", return_value=True), \
                    mock.patch.object(batch_driver.sys, "argv", ["batch_driver.py", str(manifest), *asked]), \
                    mock.patch("sys.stderr", new=io.StringIO()) as said, \
                    mock.patch.object(batch_driver.subprocess, "run", return_value=ran) as started:
                status = batch_driver.main()
            measured = out / "platform.json"
            return (status, started.call_count, json.loads(measured.read_text(encoding="utf-8")) if measured.is_file() else None,
                    (out / "complete.json").exists(), said.getvalue())

    def test_it_says_which_machine_ran_the_cases(self):
        for machine, arch in (("aarch64", "aarch64"), ("arm64", "aarch64"), ("x86_64", "x86_64"), ("AMD64", "x86_64")):
            for libc, named in ((("glibc", "2.39"), {"libc": "gnu"}), (("musl", "1.2"), {"libc": "musl"}), (("", ""), {})):
                with self.subTest(machine=machine, libc=libc):
                    status, started, ran_on, ended, _ = self.drive(machine, f"{THIS_SYSTEM}/{arch}", libc=libc)
                    self.assertEqual((status, started, ran_on, ended), (0, 1, {"os": THIS_SYSTEM, "arch": arch, **named}, True))

    def test_it_starts_nothing_on_a_machine_of_another_kind(self):
        for asked in ([f"{THIS_SYSTEM}/x86_64"], ["another/aarch64"], []):
            with self.subTest(asked=asked):
                status, started, ran_on, ended, said = self.drive("aarch64", *asked)
                self.assertEqual((status, started, ended), (78, 0, False))
                self.assertEqual(ran_on, {"os": THIS_SYSTEM, "arch": "aarch64", "libc": "gnu"})  # what it measured still comes back
                self.assertIn(f"{THIS_SYSTEM}/aarch64", said)


class BatchDriver(unittest.TestCase):
    def test_timeout_does_not_publish_partial_artifacts_or_stop_the_batch(self):
        with tempfile.TemporaryDirectory() as directory:
            where = pathlib.Path(directory)
            out = where / "out"
            manifest = where / "manifest.json"
            cases = []
            for name in ("first", "next"):
                work = where / name
                work.mkdir()
                cases.append({"name": f"cases/{name}", "cwd": str(work), "argv": [name], "keep": ["states.dump"]})
            cases[0]["wall_ms"] = 1250
            manifest.write_text(json.dumps({"out": str(out), "cases": cases}), encoding="utf-8")

            def run(argv, *, cwd, capture_output, env=None, timeout=None):
                self.assertTrue(capture_output)
                pathlib.Path(cwd, "states.dump").write_text(argv[0], encoding="utf-8")
                if argv == ["first"] and timeout is not None:
                    raise subprocess.TimeoutExpired(argv, timeout, output=b"success before timeout", stderr=b"\n")
                return subprocess.CompletedProcess(argv, 0, stdout=b"finished", stderr=b"")

            with mock.patch.object(batch_driver, "inside_the_executor", return_value=True), \
                    mock.patch.object(batch_driver.sys, "argv", ["batch_driver.py", str(manifest), f"{THIS_SYSTEM}/aarch64"]), \
                    mock.patch("platform.machine", return_value="aarch64"), \
                    mock.patch.object(batch_driver.subprocess, "run", side_effect=run) as spawned:
                self.assertEqual(batch_driver.main(), 0)
            self.assertEqual(spawned.call_args_list[0].kwargs.get("timeout"), 1.25)
            self.assertIsNone(spawned.call_args_list[1].kwargs.get("timeout"))
            self.assertEqual((out / "cases/first.exit").read_text(encoding="ascii"), "timed-out")
            self.assertEqual((out / "cases/first.txt").read_bytes(), b"success before timeout\n")
            self.assertFalse((out / "cases/first.states.dump").exists())
            self.assertEqual((out / "cases/next.exit").read_text(encoding="ascii"), "0")
            for name in ("first", "next"):
                self.assertGreaterEqual(float((out / f"cases/{name}.seconds").read_text(encoding="ascii")), 0)
            self.assertEqual((out / "cases/next.states.dump").read_text(encoding="utf-8"), "next")
            self.assertEqual(json.loads((out / "complete.json").read_text()), {"cases": ["cases/first", "cases/next"]})


if __name__ == "__main__":
    unittest.main()
