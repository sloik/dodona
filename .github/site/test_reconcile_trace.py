"""Check that the reconciler binds both producers to one revision.

    python .github/site/test_reconcile_trace.py
"""

import json
from pathlib import Path
import tempfile
import unittest

import reconcile_trace as reconcile


SHA = "a" * 40
OTHER_SHA = "b" * 40


def producer(workflow, sha=SHA, **overrides):
    record = {"run_id": 123, "workflow": workflow, "event": "push", "head_sha": sha,
              "status": "completed", "conclusion": "success"}
    record.update(overrides)
    return record


def artifact(name, expired=False):
    return {"name": name, "expired": expired}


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


if __name__ == "__main__":
    unittest.main()
