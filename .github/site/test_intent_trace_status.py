"""Check that the two intent trace samples share one provider session.

    python .github/site/test_intent_trace_status.py
"""

import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import intent_trace_status as trace


class SampleSession(unittest.TestCase):
    def test_both_samples_use_one_binding_with_all_their_inputs(self):
        shared_input = "tools/example.py"
        schema_inputs = ["conformance/project/intent-schema.test.js", trace.intent_schema_status.SOURCE, shared_input]
        grant_inputs = ["conformance/project/self-grant-evidence.test.js", trace.self_grant_status.SOURCE,
                        "evidence/rust/*", shared_input]
        site = {"platform": trace.host.PLATFORM}

        def stage(root, name, inputs):
            config = (f'[[binding]]\nname = "{name}"\nprovider = "dodona.node-test"\n'
                      f'capabilities = {json.dumps(trace.CAPABILITIES)}\nmatch = {json.dumps(inputs)}\n')
            (root / "dodona.toml").write_text(config, encoding="utf-8")
            return {"site": site}

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            with (patch.object(trace.intent_schema_status, "stage_project",
                               side_effect=lambda commit, root: stage(root, "intent-schema", schema_inputs)),
                  patch.object(trace.self_grant_status, "stage_project",
                               side_effect=lambda commit, artifacts, root, kernel:
                               stage(root, "self-grant-evidence", grant_inputs)),
                  patch.object(trace, "seal_executor", side_effect=["schema-source", "grant-source"])):
                bindings, sampled_site = trace.stage_samples(root, "commit", root / "artifacts", root / "kernel")
            manifest = json.loads((root / trace.SAMPLES_MANIFEST).read_bytes())

        binding, = tomllib.loads(bindings)["binding"]
        self.assertEqual(binding["provider"], "dodona.node-test")
        self.assertEqual(binding["capabilities"], trace.CAPABILITIES)
        self.assertEqual(binding["match"], [*schema_inputs, *grant_inputs[:-1]])
        self.assertEqual(sampled_site, site)
        self.assertEqual(manifest, {"commit": "commit", "schema": "schema-source", "self_grant": "grant-source"})


class SelfStatusReceipt(unittest.TestCase):
    def test_refuses_self_status_from_another_revision(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            artifact = root / "artifact"
            checkout = root / "checkout"
            expected = b'{"commit":"current"}'
            trace.write(artifact / "self-status/expected.json", b'{"commit":"other"}')

            def reconstruct(project, commit, rust, javascript, **options):
                self.assertEqual(commit, "current")
                trace.write(project / "out/self-status/expected.json", expected)

            for name in ("self-status/rust.json", "native-status.json"):
                trace.write(artifact / name, b"{}")
            with (patch.object(trace.self_status, "stage", side_effect=reconstruct),
                  self.assertRaisesRegex(ValueError, "self-status inputs differ from the protected receipt")):
                trace.stage_protected_self_status(checkout, artifact, "current")
            self.assertFalse((checkout / "out/self-status.ledger").exists())

    def reports(self):
        name = "out/self-status/self-status.test.js::both kernels derive every protected intent status"
        report = {"ledger": {"torn": False}, "judged": {
            "obligations": {name: {"preimage": {"obligation": "self-status", "inputs": {"config": "current"}}}},
            "intents": {"0001": {"criteria": {"2": {"checked_by": [name]}}}},
        }, "report": {
            "obligations": {name: {"status": "passed"}},
            "intents": {"0001": {"criterion_levels": {"2": "sampled"}}},
        }}
        return name, report

    def test_counts_the_exact_protected_self_status_result(self):
        name, reference = self.reports()
        _, combined = self.reports()
        trace.require_self_status(reference, combined)
        combined["report"]["obligations"][name]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "combined trace did not reuse the exact protected self-status result"):
            trace.require_self_status(reference, combined)

    def test_refuses_a_different_self_status_preimage(self):
        name, reference = self.reports()
        _, combined = self.reports()
        combined["judged"]["obligations"][name]["preimage"]["inputs"]["config"] = "different"
        with self.assertRaisesRegex(ValueError, "combined trace did not reuse the exact protected self-status result"):
            trace.require_self_status(reference, combined)


class ProviderGuideReceipt(unittest.TestCase):
    def test_guide_stages_under_a_disjoint_binding(self):
        commit = "1" * 40
        root = Path("combined-project")
        with patch.object(trace.guide_status, "stage_inputs") as stage, patch.object(trace, "seal_executor") as seal:
            binding, = tomllib.loads(trace.stage_provider_guide(root, commit))["binding"]
        stage.assert_called_once_with(commit, root / trace.GUIDE_ROOT)
        seal.assert_called_once_with(root, commit, trace.GUIDE_SOURCE, trace.GUIDE_VALIDATION)
        self.assertEqual(binding["match"], [f"{trace.GUIDE_ROOT}/{path}" for path in trace.guide_status.INPUTS])

    def test_requires_the_current_source_and_both_exact_samples(self):
        examples = trace.GUIDE_CHECKS["1"]
        references = trace.GUIDE_CHECKS["2"]
        expected = {"1": examples, "2": references}
        commit = "1" * 40
        source = json.dumps({"commit": commit}).encode()
        validation = json.dumps({"source": trace.raw_identity(source)}).encode()
        targets = [trace.raw_identity(data) for data in (source, validation)]
        obligations = {name: {"preimage": {"inputs": {"targets": targets}}} for name in expected.values()}
        report = {"judged": {"obligations": obligations, "intents": {"0003": {"criteria": {
            criterion: {"checked_by": [name]} for criterion, name in expected.items()}}}},
            "report": {"obligations": {name: {"status": "passed"} for name in expected.values()},
                       "intents": {"0003": {"score": {"met": 2, "of": 3},
                                            "criterion_levels": {"1": "sampled", "2": "sampled", "3": "none"}}}}}
        trace.require_provider_guide(report, report, source, validation, commit)
        with self.assertRaisesRegex(ValueError, "different revision"):
            trace.require_provider_guide(report, report, source, validation, "2" * 40)
        with self.assertRaisesRegex(ValueError, "different manifest"):
            trace.require_provider_guide(report, report, source, b'{"source":"stale"}', commit)
        with self.assertRaisesRegex(ValueError, "exact provider guide samples"):
            trace.require_provider_guide(report, report, source, validation + b"\n", commit)
        report["report"]["obligations"][references]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "exact provider guide samples"):
            trace.require_provider_guide(report, report, source, validation, commit)


class PlatformVectorReceipt(unittest.TestCase):
    def reports(self, source):
        from vector_status import OBLIGATIONS

        checks = {criterion: f"out/platform-vectors/{name}" for criterion, name in OBLIGATIONS.items()}
        obligations = {name: {"preimage": {"inputs": {"targets": [trace.raw_identity(source)]}}}
                       for name in checks.values()}
        report = {"judged": {"obligations": obligations, "intents": {"0004": {"criteria": {
            criterion: {"checked_by": [name]} for criterion, name in checks.items()}}}},
            "report": {"obligations": {name: {"status": "passed"} for name in checks.values()},
                       "intents": {"0004": {"score": {"met": 2, "of": 3},
                                            "gates": {"hard": 2, "soft": 0, "deferred": 1, "deferred_open": 1},
                                            "criterion_levels": {"1": "sampled", "2": "sampled", "3": "none"}}}}}
        return checks, report

    def test_platform_vectors_stage_under_a_disjoint_binding(self):
        from vector_status import EVIDENCE_PATHS, stage_inputs

        root = Path("combined-project")
        artifacts = root / "artifacts"
        with patch("vector_status.stage_inputs", spec=stage_inputs) as stage:
            binding, = tomllib.loads(trace.stage_platform_vectors(root, "current", artifacts))["binding"]
        stage.assert_called_once_with("current", artifacts, root / "out/platform-vectors")
        self.assertEqual(binding["match"], [f"out/platform-vectors/{path}" for path in EVIDENCE_PATHS])

    def test_counts_only_current_exact_platform_vector_samples(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        trace.require_platform_vectors(reference, combined, source, "current")
        combined["judged"]["obligations"][checks["2"]]["preimage"]["inputs"]["new-closure"] = "stale"
        with self.assertRaisesRegex(ValueError, "exact platform vector samples"):
            trace.require_platform_vectors(reference, combined, source, "current")

    def test_refuses_platform_vector_samples_from_another_revision(self):
        source = b'{"commit":"stale"}'
        _, report = self.reports(source)
        with self.assertRaisesRegex(ValueError, "platform vector manifest belongs to a different revision"):
            trace.require_platform_vectors(report, report, source, "current")

    def test_refuses_unearned_platform_vector_credit(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        combined["report"]["obligations"][checks["2"]]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "exact platform vector samples"):
            trace.require_platform_vectors(reference, combined, source, "current")


class MutationEvidenceReceipt(unittest.TestCase):
    def reports(self, source):
        from mutation_status import OBLIGATIONS

        checks = {criterion: f"out/mutation-evidence/{name}" for criterion, name in OBLIGATIONS.items()}
        obligations = {name: {"preimage": {"inputs": {"targets": [trace.raw_identity(source)]}}}
                       for name in checks.values()}
        report = {"judged": {"obligations": obligations, "intents": {"0005": {"criteria": {
            criterion: {"checked_by": [name]} for criterion, name in checks.items()}}}},
            "report": {"obligations": {name: {"status": "passed"} for name in checks.values()},
                       "intents": {"0005": {"score": {"met": 3, "of": 3},
                                            "criterion_levels": {"1": "sampled", "2": "sampled", "3": "sampled"}}}}}
        return checks, report

    def test_mutation_evidence_stages_inputs_under_a_disjoint_binding(self):
        from mutation_status import EVIDENCE_PATHS, stage_inputs

        root = Path("combined-project")
        artifacts = root / "artifacts"
        with patch("mutation_status.stage_inputs", spec=stage_inputs) as stage:
            binding, = tomllib.loads(trace.stage_mutation_evidence(root, "current", artifacts))["binding"]
        stage.assert_called_once_with("current", artifacts, root / "out/mutation-evidence")
        self.assertEqual(binding["match"], [f"out/mutation-evidence/{path}" for path in EVIDENCE_PATHS])

    def test_counts_all_three_mutation_criteria_at_sampled_assurance_on_one_revision(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        trace.require_mutation_evidence(reference, combined, source, "current")
        combined["judged"]["obligations"][checks["2"]]["preimage"]["inputs"]["new-closure"] = "stale"
        with self.assertRaisesRegex(ValueError, "exact mutation evidence"):
            trace.require_mutation_evidence(reference, combined, source, "current")
        _, combined = self.reports(source)
        combined["report"]["intents"]["0005"]["criterion_levels"]["3"] = "none"
        with self.assertRaisesRegex(ValueError, "sampled assurance"):
            trace.require_mutation_evidence(reference, combined, source, "current")

    def test_refuses_a_mutation_receipt_from_another_revision(self):
        source = b'{"commit":"stale"}'
        _, report = self.reports(source)
        with self.assertRaisesRegex(ValueError, "mutation evidence manifest belongs to a different revision"):
            trace.require_mutation_evidence(report, report, source, "current")

    def test_refuses_a_missing_provider_result(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        del combined["judged"]["obligations"][checks["2"]]
        with self.assertRaisesRegex(ValueError, "exact mutation evidence"):
            trace.require_mutation_evidence(reference, combined, source, "current")


class ClaimCoverageReceipt(unittest.TestCase):
    def test_claim_inventory_stages_inputs_under_a_disjoint_binding(self):
        commit = trace.git("rev-parse", "HEAD").decode().strip()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            binding, = tomllib.loads(trace.stage_claim_coverage(root, commit))["binding"]
            declared = set(binding["match"])
            self.assertEqual(binding["provider"], "dodona.node-test")
            self.assertEqual(binding["capabilities"], trace.CAPABILITIES)
            manifest = trace.CLAIM_SOURCE
            self.assertIn(manifest, declared)
            source = json.loads((root / manifest).read_bytes())
            self.assertEqual(source["commit"], commit)
            files = {f"{trace.CLAIM_ROOT}/{path}" for path in source["inputs"]}
            self.assertEqual(declared, files | {manifest})
            self.assertIn(f"{trace.CLAIM_ROOT}/spec/assurance/Assurance.tla", declared)
            self.assertNotIn("spec/assurance/Assurance.tla", declared)
            for path, digest in source["inputs"].items():
                committed = trace.git("show", f"{commit}:{path}")
                staged = (root / trace.CLAIM_ROOT / path).read_bytes()
                self.assertEqual(staged, committed)
                self.assertEqual(trace.raw_identity(staged), digest)

    def reports(self):
        name = trace.CLAIM_CHECK
        report = {"judged": {
            "obligations": {name: {"preimage": {"inputs": {"claim-source": "current"}}}},
            "intents": {"0002": {"criteria": {"1": {"checked_by": [name]}}}},
        }, "report": {
            "obligations": {name: {"status": "passed"}},
            "intents": {"0002": {"criterion_levels": {"1": "sampled"}}},
        }}
        return name, report

    def test_counts_only_the_exact_claim_coverage_preimage(self):
        name, sample = self.reports()
        _, combined = self.reports()
        trace.require_claim_coverage(sample, combined)
        combined["judged"]["obligations"][name]["preimage"]["inputs"]["claim-source"] = "stale"
        with self.assertRaisesRegex(ValueError, "exact claim-coverage sample"):
            trace.require_claim_coverage(sample, combined)

    def test_refuses_unearned_claim_coverage_credit(self):
        name, sample = self.reports()
        _, combined = self.reports()
        combined["report"]["obligations"][name]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "exact claim-coverage sample"):
            trace.require_claim_coverage(sample, combined)


if __name__ == "__main__":
    unittest.main()
