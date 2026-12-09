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


if __name__ == "__main__":
    unittest.main()
