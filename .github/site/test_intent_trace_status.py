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


if __name__ == "__main__":
    unittest.main()
