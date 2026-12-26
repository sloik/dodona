"""Test the policy and request handoff without starting any model checker.

    python .github/site/test_model_request.py
"""

import json
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import model_request

# The environment value the workflows set to name the reference commit.
NAMED = "DODONA_REFERENCE_COMMIT"


class ModelRequest(unittest.TestCase):
    def git(self, *args, input_text=None):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                                       cwd=self.root, stderr=subprocess.PIPE,
                                       input=None if input_text is None else input_text.encode()).decode().strip()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.git("init", "--quiet")
        self.policy_file = self.root / "policy.toml"
        self.policy_file.write_text('policy = "0.2"\n[required]\nintents = ["0001"]\n', encoding="utf-8")
        self.git("add", "policy.toml")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgSign=false", "commit", "--quiet", "-m", "protected policy")
        self.commit = self.git("rev-parse", "HEAD")
        origin = mock.patch.object(model_request, "ROOT", self.root)
        origin.start()
        self.addCleanup(origin.stop)
        named = mock.patch.dict(os.environ)  # no reference commit from the environment running the tests
        named.start()
        self.addCleanup(named.stop)
        os.environ.pop(NAMED, None)

    def test_the_named_reference_value_is_the_one_the_workflows_set(self):
        self.assertEqual(model_request.REFERENCE_COMMIT, NAMED)

    def test_artifact_is_verified_against_the_commit_and_not_the_working_copy(self):
        original = model_request.policy_at(self.commit)
        self.policy_file.write_text('policy = "0.2"\n[required]\nintents = []\n', encoding="utf-8")
        self.assertEqual(model_request.policy_at(self.commit), original)
        path = self.root / "policy.json"
        path.write_text(json.dumps(original), encoding="utf-8")
        self.assertEqual(model_request.policy_from_artifact(self.commit, path), original)
        for field, change in (("commit", "0" * 40), ("identity", "sha256:" + "0" * 64),
                              ("policy", original["policy"] | {"required": []}),
                              ("policy", original["policy"] | {"min_hard_gates": True})):
            path.write_text(json.dumps(original | {field: change}), encoding="utf-8")
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "policy artifact"):
                model_request.policy_from_artifact(self.commit, path)

    def test_missing_or_different_checkout_is_refused(self):
        for other in ("HEAD", "0" * 40):
            with self.subTest(other=other), self.assertRaises(ValueError):
                model_request.policy_at(other)

    def test_native_run_and_status_share_policy_tools_and_ledger(self):
        policy = model_request.policy_at(self.commit)
        with mock.patch.object(model_request, "runner_identity", return_value="sha256:" + "1" * 64), \
                mock.patch.object(model_request, "site_settings", return_value={"native_batch_wait_floor_ms": 3_660_000}):
            run = model_request.request(policy, run=True)
            status = model_request.request(policy, run=False)
        self.assertEqual({k: v for k, v in run.items() if k in status}, status)
        self.assertEqual(set(run) - set(status), {"executor", "ledger", "transcript", "batch_wait_floor_ms"})
        self.assertIn(run["ledger"], status["ledgers"])
        self.assertIn(self.commit, status["policy_source"])
        self.assertIn(policy["identity"], status["policy_source"])
        self.assertEqual(status["policy"]["authored_identity"], policy["identity"])
        self.assertEqual(run["batch_wait_floor_ms"], 3_660_000)
        providers = status["site"]["providers"]
        self.assertEqual(set(providers), {"dodona.tla", "dodona.tla.file-index", "dodona.intent.markdown", "dodona.node-test"})
        self.assertEqual(providers["dodona.tla"]["code"], ["providers/tlc/provider.py", "providers/tlc/judge.py"])
        index = providers["dodona.tla.file-index"]
        self.assertEqual(index["command"][1:], ["providers/tlc/definition_index.py"])
        self.assertEqual(index["code"],
                         ["providers/tlc/definition_index.py", "providers/tlc/provider.py", "providers/tlc/judge.py"])

    def commit_policy(self, text):
        self.policy_file.write_text(text, encoding="utf-8")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgSign=false", "commit", "--quiet", "-am", "judged policy")
        return self.git("rev-parse", "HEAD")

    def status_request(self, commit):
        with mock.patch.object(model_request, "runner_identity", return_value="sha256:" + "1" * 64):
            return model_request.request(model_request.policy_at(commit), run=False)

    def test_reference_identity_is_the_judged_one_when_the_reference_line_has_the_same_policy(self):
        # The judged commit is the reference commit, named by the workflow or as origin/main: two reads of one commit,
        # so `same` is the true answer.
        self.git("update-ref", "refs/remotes/origin/main", self.commit)
        status = self.status_request(self.commit)
        self.assertEqual(status["reference_policy_identity"], model_request.canonical.identity(status["policy"]))
        self.assertEqual(status["reference_policy"], status["policy"])  # handed over whole (decision 0074)
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        with mock.patch.dict(os.environ, {NAMED: self.commit}):
            status = self.status_request(self.commit)
        self.assertEqual(status["reference_policy_identity"], model_request.canonical.identity(status["policy"]))

    def test_request_names_the_reference_line_by_name(self):
        # Decision 0055 rule 1: the request names the line the reference is read from, `main`, the name the policy's
        # own `reference` gives, not the remote ref it is read through; with the line unreadable, it still names it.
        self.git("update-ref", "refs/remotes/origin/main", self.commit)
        status = self.status_request(self.commit)
        self.assertEqual(status["reference_line"], "main")
        self.assertEqual(status["reference_line"], status["policy"]["reference"])
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        status = self.status_request(self.commit)
        self.assertEqual(status["reference_line"], "main")
        self.assertIsNone(status["reference_policy_identity"])

    def test_reference_identity_differs_when_the_reference_line_has_another_policy(self):
        # The control (issue 251): the judged commit lowers the bar the reference line holds. The request's two
        # identities must differ, so a kernel reads `differs`; the reference is the policy on the reference line.
        self.git("update-ref", "refs/remotes/origin/main", self.commit)
        reference = model_request.policy_at(self.commit)["policy"]
        judged = self.commit_policy('policy = "0.2"\n[required]\nintents = []\n')
        status = self.status_request(judged)
        self.assertNotEqual(status["reference_policy_identity"], model_request.canonical.identity(status["policy"]))
        self.assertEqual(status["reference_policy_identity"], model_request.canonical.identity(reference))
        self.assertEqual(status["reference_policy"], reference)
        self.assertNotEqual(status["reference_policy"]["authored_identity"], status["policy"]["authored_identity"])
        # The same with the reference commit named by the workflow, and the named commit wins over origin/main.
        self.git("update-ref", "refs/remotes/origin/main", judged)
        with mock.patch.dict(os.environ, {NAMED: self.commit}):
            status = self.status_request(judged)
        self.assertNotEqual(status["reference_policy_identity"], model_request.canonical.identity(status["policy"]))
        self.assertEqual(status["reference_policy_identity"], model_request.canonical.identity(reference))
        self.assertEqual(status["reference_policy"], reference)

    def test_reference_identity_is_null_when_the_reference_line_cannot_be_read(self):
        # Never the judged policy's identity: a reference that cannot be resolved, a reference commit with no
        # policy.toml, and one whose policy cannot be read each give null, which a kernel reports as `unavailable`.
        # Nor is a policy handed over then: beside a null identity a kernel refuses the request (decision 0074).
        def unread(status):
            self.assertIsNone(status["reference_policy_identity"])
            self.assertNotIn("reference_policy", status)
        judged = self.commit_policy('policy = "0.2"\n[required]\nintents = []\n')
        unread(self.status_request(judged))
        with mock.patch.dict(os.environ, {NAMED: "0" * 40}):
            unread(self.status_request(judged))
        empty = self.git("commit-tree", self.git("mktree"), "-m", "no policy")
        self.git("update-ref", "refs/remotes/origin/main", empty)
        unread(self.status_request(judged))
        # The last can be read as a file, but a kernel would refuse every request that hands it over.
        for text in ("policy = [\n", 'policy = "0.2"\nseparation = 3\n', 'policy = "0.1"\n', 'policy = "0.2"\n[gates]\nmin_hard = "two"\n'):
            with self.subTest(policy=text):
                blob = self.git("hash-object", "-w", "--stdin", input_text=text)
                broken = self.git("commit-tree", self.git("mktree", input_text=f"100644 blob {blob}\tpolicy.toml\n"), "-m", "broken")
                self.git("update-ref", "refs/remotes/origin/main", broken)
                unread(self.status_request(judged))

    def test_self_status_reads_model_evidence_but_writes_only_through_the_local_executor(self):
        pin_path = self.root / model_request.LOCAL_EXECUTOR
        pin_path.parent.mkdir(parents=True)
        pin = {"name": "node", "file": "node/bin/node", "floor": "24.0.0"}
        pin_path.write_text(json.dumps({"pins": [pin]}), encoding="utf-8")
        policy = model_request.policy_at(self.commit)
        with mock.patch.object(model_request, "runner_identity", return_value="sha256:" + "1" * 64):
            model = model_request.request(policy, run=False)
            status = model_request.request(policy, run=False, self_status=True)
            with mock.patch.object(model_request.sys, "platform", "darwin"), \
                    mock.patch.object(model_request.platform, "machine", return_value="arm64"):
                with self.assertRaisesRegex(ValueError, "must match the model evidence platform"):
                    model_request.request(policy, run=True, self_status=True)
            with mock.patch.object(model_request.sys, "platform", "linux"), \
                    mock.patch.object(model_request.platform, "machine", return_value="aarch64"):
                run = model_request.request(policy, run=True, self_status=True)
        self.assertEqual({key: value for key, value in run.items() if key in status}, status)
        self.assertEqual(run["ledgers"], [model_request.LEDGER, model_request.SELF_LEDGER])
        self.assertEqual(run["ledger"], model_request.SELF_LEDGER)
        self.assertEqual(run["executor"][1:], [".github/site/local_executor.py", model_request.LOCAL_EXECUTOR])
        self.assertEqual(set(run) - set(status), {"executor", "ledger", "transcript"})
        self.assertEqual(run["site"]["runner"], model["site"]["runner"])
        self.assertEqual(run["site"]["platform"], model["site"]["platform"])
        self.assertEqual(run["site"]["tools"][:-1], model["site"]["tools"])
        self.assertEqual(run["site"]["tools"][-1]["digest"], "sha256:" + model_request.host.floor_digest(pin))

    def test_dump_plan_never_schedules_obligations_and_checks_the_kept_dump(self):
        current = {}
        for name in ("kernel", "intent"):
            model = self.root / "spec" / name
            model.mkdir(parents=True)
            (model / "dump.cfg").write_text("fixture\n", encoding="utf-8")
            current[name] = model_request.host.dump_key(model)
        kept = self.root / "kept" / "dumps"
        (kept / "kernel").mkdir(parents=True)
        states = kept / "kernel" / "dump.states.dump"
        states.write_bytes(b"state dump fixture")
        (kept / "dumps.json").write_text(json.dumps({"kernel": current["kernel"], "intent": "old"}), encoding="utf-8")
        plan = model_request.dump_plan(kept)
        self.assertEqual(plan, {"run": [], "reuse": [], "dumps_run": ["intent"],
                                "dumps_reuse": ["kernel"], "dump_keys": current})
        states.unlink()
        self.assertEqual(model_request.dump_plan(kept)["dumps_run"], ["intent", "kernel"])


if __name__ == "__main__":
    unittest.main()
