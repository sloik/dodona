"""Check that the reconciler binds both producers to one revision.

    python .github/site/test_reconcile_trace.py
"""

import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import unittest.mock
import zipfile

import reconcile_trace as reconcile


SHA = "a" * 40
OTHER_SHA = "b" * 40


def producer(workflow, sha=SHA, **overrides):
    record = {"run_id": 123, "workflow": workflow, "event": "push", "head_sha": sha,
              "status": "completed", "conclusion": "success"}
    record.update(overrides)
    return record


def artifact(name, expired=False, run="protected"):
    """An artifact record as the workflow writes it: its name, whether it expired, and the run that made it."""
    return {"name": name, "expired": expired, "run": reconciler_run() if run == "protected" else run}


class ReconcileTrace(unittest.TestCase):
    def test_binds_both_producer_run_ids_to_the_revision(self):
        binding = reconcile.bind_producers(
            model=producer("models.yml", run_id=111),
            repository=producer("checks.yml", run_id=222),
            sha=SHA, artifacts=[])
        self.assertEqual(binding["schema"], reconcile.SCHEMA)
        self.assertEqual(binding["sha"], SHA)
        self.assertEqual(binding["model"]["run_id"], 111)
        self.assertEqual(binding["repository"]["run_id"], 222)

    def test_refuses_a_model_producer_from_another_revision(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, OTHER_SHA):
            reconcile.bind_producers(model=producer("models.yml", sha=OTHER_SHA),
                                     repository=producer("checks.yml"),
                                     sha=SHA, artifacts=[])

    def test_refuses_a_model_producer_from_another_workflow(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "models.yml"):
            reconcile.bind_producers(model=producer("checks.yml"),
                                     repository=producer("checks.yml"),
                                     sha=SHA, artifacts=[])

    def test_refuses_a_model_producer_from_another_event(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "push"):
            reconcile.bind_producers(model=producer("models.yml", event="workflow_dispatch"),
                                     repository=producer("checks.yml"),
                                     sha=SHA, artifacts=[])

    def test_refuses_a_failed_model_producer(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "failure"):
            reconcile.bind_producers(model=producer("models.yml", conclusion="failure"),
                                     repository=producer("checks.yml"),
                                     sha=SHA, artifacts=[])

    def test_refuses_a_repository_producer_from_another_revision(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, OTHER_SHA):
            reconcile.bind_producers(model=producer("models.yml"),
                                     repository=producer("checks.yml", sha=OTHER_SHA),
                                     sha=SHA, artifacts=[])

    def test_refuses_a_published_trace(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "already published"):
            reconcile.bind_producers(model=producer("models.yml"),
                                     repository=producer("checks.yml"),
                                     sha=SHA, artifacts=[artifact("intent-trace-evidence-" + SHA)])

    def test_refuses_an_expired_trace(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "expired"):
            reconcile.bind_producers(model=producer("models.yml"),
                                     repository=producer("checks.yml"),
                                     sha=SHA,
                                     artifacts=[artifact("intent-trace-evidence-" + SHA, expired=True)])

    def test_an_absent_trace_is_reconcilable(self):
        binding = reconcile.bind_producers(model=producer("models.yml"),
                                           repository=producer("checks.yml"),
                                           sha=SHA, artifacts=[artifact("provider-evidence-linux")])
        self.assertEqual(binding["sha"], SHA)

    def test_an_artifact_name_without_the_sha_is_not_this_revision_trace(self):
        self.assertFalse(reconcile.is_this_revision_trace("intent-trace-evidence", SHA))
        self.assertEqual(reconcile.trace_state([artifact("intent-trace-evidence")], SHA), "absent")

    def test_bind_writes_the_producer_binding(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            model_run = root / "model-run.json"
            repository_run = root / "repository-run.json"
            artifacts = root / "trace-artifacts.json"
            out = root / "producers.json"
            model_run.write_text(json.dumps(producer("models.yml", run_id=111)), encoding="utf-8")
            repository_run.write_text(json.dumps(producer("checks.yml", run_id=222)), encoding="utf-8")
            artifacts.write_text(json.dumps([]), encoding="utf-8")
            self.assertEqual(reconcile.main(["bind", "--commit", SHA, "--model-run", str(model_run),
                                             "--repository-run", str(repository_run),
                                             "--trace-artifacts", str(artifacts),
                                             "--out", str(out)]), 0)
            binding = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(binding["model"]["run_id"], 111)
            self.assertEqual(binding["repository"]["run_id"], 222)
            self.assertEqual(reconcile.check_producers_record(binding, SHA)["sha"], SHA)

    def test_check_trace_command_refuses_a_published_trace(self):
        with tempfile.TemporaryDirectory() as work:
            artifacts = Path(work) / "trace-artifacts.json"
            artifacts.write_text(json.dumps([artifact("intent-trace-evidence-" + SHA)]), encoding="utf-8")
            self.assertEqual(reconcile.main(["check-trace", "--sha", SHA,
                                             "--trace-artifacts", str(artifacts)]), 1)

    def test_check_producers_record_refuses_a_binding_from_another_revision(self):
        binding = reconcile.bind_producers(model=producer("models.yml"),
                                           repository=producer("checks.yml"),
                                           sha=SHA, artifacts=[])
        with self.assertRaisesRegex(reconcile.ReconciliationError, OTHER_SHA):
            reconcile.check_producers_record(binding, OTHER_SHA)

    def test_check_producers_record_refuses_a_binding_without_a_model(self):
        binding = reconcile.bind_producers(model=producer("models.yml"),
                                           repository=producer("checks.yml"),
                                           sha=SHA, artifacts=[])
        del binding["model"]
        with self.assertRaisesRegex(reconcile.ReconciliationError, "models.yml"):
            reconcile.check_producers_record(binding, SHA)

    def cited(self, run=None, **changed):
        """A binding whose Repository run cites run 9 of an earlier commit."""
        facts = {"id": 9, "run_attempt": 1, "path": ".github/workflows/checks.yml", "head_branch": "main", "event": "push",
                 "head_sha": OTHER_SHA, "status": "completed", "conclusion": "success"}
        citation = {"commit": SHA, "inputs": "sha256:" + "3" * 64, "cited": {"run_id": 9, "run_attempt": 1, "commit": OTHER_SHA, "head": OTHER_SHA}}
        return reconcile.bind_producers(model=producer("models.yml"), repository=producer("checks.yml"), sha=SHA, artifacts=[],
                                        citation=citation | changed, cited_run=facts | (run or {}))

    def test_a_cited_run_is_bound_beside_the_producers_and_shown_as_cited(self):
        binding = self.cited()
        self.assertEqual(binding["cited"], {"run_id": 9, "run_attempt": 1, "workflow": "checks.yml", "event": "push", "head_sha": OTHER_SHA,
                                            "commit": OTHER_SHA, "status": "completed", "conclusion": "success", "inputs": "sha256:" + "3" * 64})
        self.assertEqual(reconcile.check_producers_record(binding, SHA), binding)
        self.assertNotIn("cited", reconcile.bind_producers(model=producer("models.yml"), repository=producer("checks.yml"), sha=SHA, artifacts=[]))

    def pull_request(self, run=None, **changed):
        """A binding whose Repository run cites the run of a pull request: its head, and the merge of it that ran (decision 0089)."""
        cited = {"run_id": 9, "run_attempt": 1, "commit": "d" * 40, "head": "e" * 40}
        return self.cited({"event": "pull_request", "head_branch": "topic", "head_sha": "e" * 40} | (run or {}), cited=cited | changed)

    def test_a_cited_run_of_a_pull_request_is_bound_with_its_head_and_the_merge_it_ran(self):
        binding = self.pull_request()
        self.assertEqual([binding["cited"][name] for name in ("event", "head_sha", "commit")], ["pull_request", "e" * 40, "d" * 40])
        self.assertEqual(reconcile.check_producers_record(binding, SHA), binding)
        for change in ({"head_branch": "main"}, {"event": "push"}, {"event": "pull_request_target"}, {"conclusion": "failure"}, {"head_sha": "d" * 40}, {"head_sha": "f" * 40}):
            with self.subTest(change=change), self.assertRaises(reconcile.ReconciliationError):
                self.pull_request(change)
        for change in ({"commit": "e" * 40}, {"commit": SHA}, {"head": SHA}, {"commit": "x"}):
            with self.subTest(change=change), self.assertRaises(reconcile.ReconciliationError):
                self.pull_request({"head_sha": change["head"]} if "head" in change else None, **change)

    def test_refuses_a_cited_run_that_is_not_a_successful_push_to_main_of_the_checks_workflow(self):
        for change in ({"event": "workflow_dispatch"}, {"event": "pull_request"}, {"conclusion": "failure"}, {"status": "in_progress"},
                       {"head_branch": "other"}, {"path": ".github/workflows/models.yml"}, {"head_sha": SHA}, {"id": 8}, {"run_attempt": 2}):
            with self.subTest(change=change), self.assertRaises(reconcile.ReconciliationError):
                self.cited(change)

    def test_refuses_a_citation_for_another_revision_without_a_digest_or_without_its_run(self):
        for change in ({"commit": OTHER_SHA}, {"inputs": None}, {"cited": None}):
            with self.subTest(change=change), self.assertRaises(reconcile.ReconciliationError):
                self.cited(**change)
        with self.assertRaisesRegex(reconcile.ReconciliationError, "needs its record and the facts"):
            reconcile.bind_producers(model=producer("models.yml"), repository=producer("checks.yml"), sha=SHA, artifacts=[], citation={"commit": SHA})

    def test_a_stored_binding_whose_cited_run_was_changed_is_refused(self):
        binding = self.cited()
        for change in ({"conclusion": "failure"}, {"event": "schedule"}, {"event": "pull_request"}, {"head_sha": SHA}, {"head_sha": "x"}, {"commit": "d" * 40}, {"run_id": 0}):
            with self.subTest(change=change), self.assertRaises(reconcile.ReconciliationError):
                reconcile.check_producers_record(binding | {"cited": binding["cited"] | change}, SHA)
        with self.assertRaises(reconcile.ReconciliationError):
            reconcile.check_producers_record(binding | {"cited": None}, SHA)

    def test_a_cited_run_needs_its_attempt_and_the_digest_of_its_inputs(self):
        attempts, digests = (None, 0, -1, True, 1.0, "1"), (None, 0, "3" * 64, "sha256:3", "sha256:" + "G" * 64)
        for binding in (self.cited(), self.pull_request()):
            for name, values in (("run_attempt", attempts), ("inputs", digests)):
                with self.subTest(name=name), self.assertRaisesRegex(reconcile.ReconciliationError, "attempt|digest"):
                    reconcile.check_producers_record(binding | {"cited": {each: held for each, held in binding["cited"].items() if each != name}}, SHA)
                for value in values:
                    with self.subTest(name=name, value=value), self.assertRaisesRegex(reconcile.ReconciliationError, "attempt|digest"):
                        reconcile.check_producers_record(binding | {"cited": binding["cited"] | {name: value}}, SHA)
        for value in attempts:  # the citation and the run agree, and neither names an attempt
            with self.subTest(both=value), self.assertRaisesRegex(reconcile.ReconciliationError, "attempt"):
                self.cited({"run_attempt": value}, cited={"run_id": 9, "run_attempt": value, "commit": OTHER_SHA, "head": OTHER_SHA})


REPO = reconcile.REPOSITORY


def reconciler_run(run_id=900, **overrides):
    record = {"id": run_id, "path": reconcile.RECONCILER_WORKFLOW, "event": "schedule",
              "head_branch": "main", "head_sha": OTHER_SHA, "status": "completed", "conclusion": "success",
              "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
    record.update(overrides)
    return record


def published(artifact_id=7, run_id=900, sha=SHA, expired=False, digest="sha256:" + "0" * 64):
    return {"id": artifact_id, "name": reconcile.trace_artifact_name(sha), "expired": expired,
            "digest": digest, "workflow_run": {"id": run_id}}


def zipped(members):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members:
            member = zipfile.ZipInfo(name)
            member.filename = name  # Keep the exact spelling under test, even when ZipInfo normalizes it.
            archive.writestr(member, data)
    return buffer.getvalue()


def digest_of(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class TraceNameProvenance(unittest.TestCase):
    """#197: only the protected reconciler's artifact counts as this revision's trace."""

    def test_a_protected_trace_counts_as_published_or_expired(self):
        self.assertEqual(reconcile.trace_state([artifact(reconcile.trace_artifact_name(SHA))], SHA), "present")
        self.assertEqual(reconcile.trace_state([artifact(reconcile.trace_artifact_name(SHA), expired=True)], SHA),
                         "expired")

    def test_a_same_named_artifact_from_another_run_is_refused_not_counted(self):
        for case, run in {"a push": reconciler_run(event="push"), "another branch": reconciler_run(head_branch="x"),
                          "another workflow": reconciler_run(path=".github/workflows/checks.yml"),
                          "no run": None}.items():
            with self.subTest(case=case):
                with self.assertRaisesRegex(reconcile.ReconciliationError, "not published by the protected reconciler"):
                    reconcile.trace_state([artifact(reconcile.trace_artifact_name(SHA), run=run)], SHA)

    def test_bind_refuses_a_revision_whose_trace_name_is_taken_by_another_run(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "not published by the protected reconciler"):
            reconcile.bind_producers(model=producer("models.yml"), repository=producer("checks.yml"), sha=SHA,
                                     artifacts=[artifact(reconcile.trace_artifact_name(SHA),
                                                         run=reconciler_run(event="push"))])

    def test_check_trace_refuses_a_taken_name(self):
        with tempfile.TemporaryDirectory() as folder:
            listing = Path(folder) / "artifacts.json"
            listing.write_text(json.dumps([artifact(reconcile.trace_artifact_name(SHA),
                                                    run=reconciler_run(head_branch="x"))]), encoding="utf-8")
            error = io.StringIO()
            with unittest.mock.patch.object(reconcile.sys, "stderr", error):
                self.assertEqual(reconcile.main(["check-trace", "--sha", SHA, "--trace-artifacts", str(listing)]), 1)
            self.assertIn("not published by the protected reconciler", error.getvalue())


class ChoosePublishedTrace(unittest.TestCase):
    def choose(self, artifacts, runs):
        return reconcile.choose_published_trace(artifacts, {run["id"]: run for run in runs}, SHA)

    def test_chooses_the_trace_a_protected_reconciler_run_published(self):
        chosen = self.choose([published()], [reconciler_run()])
        self.assertEqual((chosen["artifact_id"], chosen["run_id"], chosen["run_head_sha"]), (7, 900, OTHER_SHA))

    def test_accepts_a_dispatched_reconciler_run(self):
        self.assertEqual(self.choose([published()], [reconciler_run(event="workflow_dispatch")])["run_id"], 900)

    def test_refuses_when_no_trace_is_published(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "no trace is published for"):
            self.choose([published(sha=OTHER_SHA)], [reconciler_run()])

    def test_refuses_an_expired_trace(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "has expired"):
            self.choose([published(expired=True)], [reconciler_run()])

    def test_refuses_a_trace_from_a_run_that_is_not_the_protected_reconciler(self):
        cases = {
            "another workflow": {"path": ".github/workflows/checks.yml"},
            "a push": {"event": "push"},
            "a pull request": {"event": "pull_request"},
            "another branch": {"head_branch": "feature"},
            "another repository": {"repository": {"full_name": "someone/fork"}},
            "a fork's head": {"head_repository": {"full_name": "someone/fork"}},
            "an unfinished run": {"status": "in_progress"},
            "a failed run": {"conclusion": "failure"},
        }
        for case, overrides in cases.items():
            with self.subTest(case=case):
                with self.assertRaisesRegex(reconcile.ReconciliationError, "not published by the protected reconciler"):
                    self.choose([published()], [reconciler_run(**overrides)])

    def test_refuses_a_trace_whose_run_cannot_be_found(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "not published by the protected reconciler"):
            self.choose([published(run_id=901)], [reconciler_run()])

    def test_refuses_a_same_named_artifact_beside_the_real_one(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "not published by the protected reconciler"):
            self.choose([published(), published(artifact_id=8, run_id=901)],
                        [reconciler_run(), reconciler_run(901, event="push")])

    def test_refuses_two_reconciler_traces_for_one_revision(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "published more than once"):
            self.choose([published(), published(artifact_id=8, run_id=901)],
                        [reconciler_run(), reconciler_run(901)])

    def test_refuses_an_artifact_without_an_integer_id(self):
        for artifact_id in (None, "7", True):
            with self.subTest(artifact_id=artifact_id):
                with self.assertRaisesRegex(reconcile.ReconciliationError, "has no artifact id"):
                    self.choose([published(artifact_id=artifact_id)], [reconciler_run()])

    def test_refuses_an_artifact_without_a_sha256_digest(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "no sha256 digest"):
            self.choose([published(digest=None)], [reconciler_run()])


class UnpackTrace(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp()) / "trace"
        self.inputs = json.dumps({"commit": SHA, "ledgers": {}, "files": {}}).encode()

    def unpack(self, data, digest=None):
        return reconcile.unpack_trace(data, digest or digest_of(data), self.out, SHA)

    def test_unpacks_a_trace_whose_digest_and_commit_match(self):
        data = zipped([("inputs.json", self.inputs), ("staged/out/a.json", b"{}")])
        self.unpack(data)
        self.assertEqual((self.out / "staged/out/a.json").read_bytes(), b"{}")
        self.assertEqual(json.loads((self.out / "inputs.json").read_text())["commit"], SHA)

    def test_refuses_bytes_that_differ_from_the_published_digest(self):
        data = zipped([("inputs.json", self.inputs)])
        with self.assertRaisesRegex(reconcile.ReconciliationError, "differ from the published digest"):
            self.unpack(data, digest_of(data + b"x"))
        self.assertFalse(self.out.exists())

    def test_refuses_a_trace_of_another_commit(self):
        other = json.dumps({"commit": OTHER_SHA}).encode()
        with self.assertRaisesRegex(reconcile.ReconciliationError, "is the trace of " + OTHER_SHA):
            self.unpack(zipped([("inputs.json", other)]))

    def test_refuses_a_trace_without_inputs(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "has no readable inputs.json"):
            self.unpack(zipped([("status.json", b"{}")]))

    def test_refuses_members_that_are_not_plain_relative_paths(self):
        for name in ("/abs", "../up", "a/../b", "a\\b", "a\0b", "C:/x", "a//b", "./a"):
            with self.subTest(name=name):
                self.setUp()
                data = zipped([("inputs.json", self.inputs), (name, b"x")])
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    self.assertEqual(archive.infolist()[1].orig_filename, name)
                with self.assertRaisesRegex(reconcile.ReconciliationError, "not a plain relative path"):
                    self.unpack(data)
                self.assertFalse(self.out.exists())

    def test_refuses_a_member_listed_twice(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "more than once"):
            self.unpack(zipped([("inputs.json", self.inputs), ("inputs.json", self.inputs)]))

    def test_refuses_a_symbolic_link_member(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("inputs.json", self.inputs)
            link = zipfile.ZipInfo("staged/link")
            link.external_attr = (0o120777 << 16)
            archive.writestr(link, "/etc/passwd")
        with self.assertRaisesRegex(reconcile.ReconciliationError, "not a regular file"):
            self.unpack(buffer.getvalue())

    def test_refuses_a_member_under_another_member(self):
        for names in (("a", "a/b"), ("a/b", "a")):
            with self.subTest(names=names):
                self.setUp()
                with self.assertRaisesRegex(reconcile.ReconciliationError, "^trace member .* sits under the file"):
                    self.unpack(zipped([("inputs.json", self.inputs), (names[0], b"x"), (names[1], b"y")]))
                self.assertFalse(self.out.exists())

    def test_refuses_members_that_differ_only_in_case(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "more than once"):
            self.unpack(zipped([("inputs.json", self.inputs), ("Out/a", b"x"), ("out/a", b"y")]))
        self.assertFalse(self.out.exists())

    def test_refuses_bytes_that_are_not_an_archive(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "not a readable archive"):
            self.unpack(b"not a zip")
        self.assertFalse(self.out.exists())

    def test_refuses_a_member_whose_bytes_are_corrupt(self):
        data = bytearray(zipped([("inputs.json", self.inputs)]))
        data[data.index(b'"commit"')] ^= 0x01
        with self.assertRaisesRegex(reconcile.ReconciliationError, "not a readable archive"):
            self.unpack(bytes(data))
        self.assertFalse(self.out.exists())

    def test_refuses_a_trace_with_too_many_members(self):
        with unittest.mock.patch.object(reconcile, "MAX_TRACE_MEMBERS", 1):
            with self.assertRaisesRegex(reconcile.ReconciliationError, "more members than a trace may have"):
                self.unpack(zipped([("inputs.json", self.inputs), ("b", b"y")]))

    def test_refuses_a_trace_that_unpacks_too_large(self):
        with unittest.mock.patch.object(reconcile, "MAX_TRACE_BYTES", len(zipped([("inputs.json", self.inputs)])) + 8):
            with self.assertRaisesRegex(reconcile.ReconciliationError, "larger than a trace may be"):
                self.unpack(zipped([("inputs.json", self.inputs), ("b", b"y" * 4096)]))

    def test_refuses_a_directory_that_is_not_new_and_empty(self):
        self.out.mkdir(parents=True)
        (self.out / "left-over").write_text("x")
        with self.assertRaisesRegex(reconcile.ReconciliationError, "must be a new or empty directory"):
            self.unpack(zipped([("inputs.json", self.inputs)]))


class FetchCommand(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp()) / "trace"
        self.data = zipped([("inputs.json", json.dumps({"commit": SHA}).encode())])
        self.artifacts = [published(digest=digest_of(self.data))]
        self.runs = {900: reconciler_run()}
        self.ancestors = {(SHA, OTHER_SHA): True, (SHA, "origin/main"): True}

    def fetch(self):
        return reconcile.fetch_trace(
            SHA, self.out,
            list_artifacts=lambda name: self.artifacts,
            get_run=lambda run_id: self.runs.get(run_id),
            download=lambda artifact_id: self.data,
            is_ancestor=lambda commit, of: self.ancestors.get((commit, of), False))

    def test_fetches_and_unpacks_the_protected_trace(self):
        chosen = self.fetch()
        self.assertEqual(chosen["run_id"], 900)
        self.assertTrue((self.out / "inputs.json").exists())

    def test_refuses_a_commit_the_reconciler_run_did_not_contain(self):
        self.ancestors[(SHA, OTHER_SHA)] = False
        with self.assertRaisesRegex(reconcile.ReconciliationError, "was not part of the reconciler run"):
            self.fetch()
        self.assertFalse(self.out.exists())

    def test_refuses_a_commit_that_is_not_on_protected_main(self):
        self.ancestors[(SHA, "origin/main")] = False
        with self.assertRaisesRegex(reconcile.ReconciliationError, "is not on origin/main"):
            self.fetch()

    def test_a_question_that_the_host_gave_up_on_is_asked_again_and_a_refused_one_is_not(self):
        def said(status, error=""):
            return reconcile.subprocess.CompletedProcess("gh", status, b"the answer", error.encode())
        slow, broken, unknown = said(1, "gh: HTTP 502"), said(1, "stream error: stream ID 1; CANCEL"), said(1, "gh: Not Found (HTTP 404)")
        for what, answers, times, why in (
                ("answered", [said(0)], 1, None), ("answered the second time", [slow, said(0)], 2, None), ("answered the third time", [broken, slow, said(0)], 3, None),
                ("never answered", [slow, slow, slow, said(0)], 3, "actions/runs/1: gh: HTTP 502"), ("refused", [unknown, said(0)], 1, "HTTP 404"),
                ("no program to ask with", [FileNotFoundError("gh"), said(0)], 1, "gh"), ("no answer at all", [reconcile.subprocess.TimeoutExpired("gh", 300), said(0)], 1, "timed out")):
            with self.subTest(what=what), unittest.mock.patch.object(reconcile.subprocess, "run", side_effect=answers) as asked, \
                    unittest.mock.patch.object(reconcile.time, "sleep") as waited:
                if why is None:
                    self.assertEqual(reconcile.github_api("actions/runs/1"), b"the answer")
                else:
                    with self.assertRaisesRegex(reconcile.ReconciliationError, f"GitHub could not be asked for .*{why}"):
                        reconcile.github_api("actions/runs/1")
                self.assertEqual((asked.call_count, waited.call_count), (times, times - 1))

    def test_refuses_a_malformed_commit(self):
        with self.assertRaisesRegex(reconcile.ReconciliationError, "full commit SHA"):
            reconcile.fetch_trace("abc", self.out, list_artifacts=None, get_run=None, download=None,
                                  is_ancestor=None)


if __name__ == "__main__":
    unittest.main()
