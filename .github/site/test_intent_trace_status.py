"""Check that the two intent trace samples share one provider session.

    python .github/site/test_intent_trace_status.py
"""

import copy
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import tomllib
import unittest
from unittest.mock import patch

import claim_coverage_status as claim_coverage
import intent_trace_status as trace
import reconcile_trace as reconcile


def plant(report: dict, checks: dict[str, str], intent: str) -> dict[str, list[str]]:
    """Give each check one caught planted defect, linked by its criterion through the check's pattern (decision 0056)."""
    defects = {}
    for criterion, name in checks.items():
        defect = f"{name}::defect:d"
        defects[name] = [defect]
        preimage = copy.deepcopy(report["judged"]["obligations"].get(name, {}).get("preimage", {}))
        preimage.setdefault("inputs", {})["expect"] = "violated"
        report["judged"]["obligations"][defect] = {"preimage": preimage}
        report["report"]["obligations"][defect] = {"status": "passed"}
        report["judged"]["intents"][intent]["criteria"][criterion]["checked_by"].append(defect)
    return defects


def planted(checks: dict[str, str]) -> dict[str, list[str]]:
    return {name: [f"{name}::defect:d"] for name in checks.values()}


def staged(checks: dict[str, str], inputs: dict[str, bytes]) -> dict[str, str]:
    """A staged binding's files by path, each with its identity: the test file of each check, and `inputs`."""
    tests = {name.split("::", 1)[0] for name in checks.values()}
    return {**{path: trace.raw_identity(path.encode()) for path in tests}, "lib/shared.js": trace.raw_identity(b"shared"),
            **{path: trace.raw_identity(data) for path, data in inputs.items()}}


def reading(checks: dict[str, str], files: dict[str, str]) -> dict[str, dict]:
    """What the kernel says of each check: its targets are all files but its own test file, as one digest (decision 0086)."""
    return {name: {"preimage": {"inputs": {"targets": trace.host.set_digest(
        identity for path, identity in files.items() if path != name.split("::", 1)[0])}}} for name in checks.values()}


def prefixed_sidecar(commit: str, prefix: str, rel: str) -> list:
    """A committed sidecar as a combined trace stages it: each file is the copy under the bundle's folder."""
    return [dict(entry, file=f"{prefix}/{entry['file']}") for entry in json.loads(trace.git("show", f"{commit}:{rel}"))]


def _producer(workflow, run_id, sha="a" * 40):
    return {"run_id": run_id, "workflow": workflow, "event": "push", "head_sha": sha,
            "status": "completed", "conclusion": "success"}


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
        plant(report, {"2": name}, "0001")
        return name, report

    def test_counts_the_exact_protected_self_status_result(self):
        name, reference = self.reports()
        _, combined = self.reports()
        defects = [f"{name}::defect:d"]
        trace.require_self_status(reference, combined, defects=defects)
        combined["report"]["obligations"][name]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "combined trace did not reuse the exact protected self-status result"):
            trace.require_self_status(reference, combined, defects=defects)

    def test_refuses_a_self_status_defect_missing_uncaught_or_unlinked(self):
        name, reference = self.reports()
        defect = f"{name}::defect:d"
        changes = {
            "missing": lambda report: (report["report"]["obligations"].pop(defect),
                                       report["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"].remove(defect)),
            "uncaught": lambda report: report["report"]["obligations"][defect].update(status="failed"),
            "not a violation": lambda report: report["judged"]["obligations"][defect]["preimage"]["inputs"].update(
                expect="holds"),
            "another run": lambda report: report["judged"]["obligations"][defect]["preimage"]["inputs"].update(
                config="different"),
            "unlinked": lambda report: report["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"].remove(defect),
            "extra": lambda report: report["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"].append(
                f"{name}::defect:unlisted"),
        }
        for label, change in changes.items():
            with self.subTest(label):
                _, combined = self.reports()
                change(combined)
                with self.assertRaisesRegex(ValueError, "self-status result|was not caught"):
                    trace.require_self_status(reference, combined, defects=[defect])

    def test_refuses_a_different_self_status_preimage(self):
        name, reference = self.reports()
        _, combined = self.reports()
        combined["judged"]["obligations"][name]["preimage"]["inputs"]["config"] = "different"
        with self.assertRaisesRegex(ValueError, "combined trace did not reuse the exact protected self-status result"):
            trace.require_self_status(reference, combined, defects=[f"{name}::defect:d"])


class SelfStatusCounting(unittest.TestCase):
    """The self-status run counts its check and each planted defect, and the root criterion links exactly those."""

    def stage(self, root: Path, status: dict) -> None:
        defect = {"name": "d", "test": "both kernels derive every protected intent status", "file": "out/self-status/rust.json",
                  "find": "a", "replace": "b"}
        trace.write(root / trace.SELF_STATUS / "self-status.test.defects.json", json.dumps([defect]).encode())
        prior = {"report": {"intents": {"0001": {"criterion_levels": {"2": "none"}, "score": {"of": 2, "met": 0}}}}}
        trace.write(root / trace.SELF_STATUS / "rust.json", json.dumps(prior).encode())

    def counted(self):
        name = trace.self_status.OBLIGATION
        defect = f"{name}::defect:d"
        status = {"report": {"obligations": {"m/a": {"status": "passed"}, name: {"status": "passed"},
                                             defect: {"status": "passed"}},
                             "intents": {"0001": {"criterion_levels": {"2": "sampled"}, "score": {"of": 2, "met": 1}}}},
                  "judged": {"obligations": {name: {"preimage": {"inputs": {"expect": "holds"}}},
                                             defect: {"preimage": {"inputs": {"expect": "violated"}}}},
                             "intents": {"0001": {"criteria": {"2": {"checked_by": [name, defect]}}}}}}
        counts = {"obligations": 3, "checked": 2, "passed": 2, "reused": 1, "not_checkable": 0, "refused": 0, "failed": 0,
                  "error": 0, "unavailable": 0, "unsupported": 0}
        return name, defect, status, counts

    def require(self, status: dict, counts: dict) -> None:
        valid = type("Valid", (), {"is_valid": lambda self, status: True})()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            self.stage(root, status)
            with (patch.object(trace.self_status, "checked_seal", return_value={"obligations": ["m/a"]}),
                  patch.object(trace.self_status, "protocol_validator", return_value=valid)):
                trace.self_status.require_counted(root, "current", dict(status, counts=counts, not_answered=[]), status)

    def test_counts_the_check_and_its_caught_defect(self):
        _, _, status, counts = self.counted()
        self.require(status, counts)

    def test_refuses_a_missing_uncaught_or_unlinked_defect(self):
        def missing(name, defect, status, counts):
            del status["report"]["obligations"][defect]
            status["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"] = [name]
            counts.update(obligations=2, checked=1, passed=1)

        def uncaught(name, defect, status, counts):
            status["report"]["obligations"][defect]["status"] = "failed"
            counts.update(passed=1, failed=1)

        def not_a_violation(name, defect, status, counts):
            status["judged"]["obligations"][defect]["preimage"]["inputs"]["expect"] = "holds"

        def unlinked(name, defect, status, counts):
            status["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"] = [name]

        def extra(name, defect, status, counts):
            status["report"]["obligations"][f"{name}::defect:unlisted"] = {"status": "passed"}
            counts.update(obligations=4, checked=3, passed=3)

        def extra_in_the_report_only(name, defect, status, counts):
            status["report"]["obligations"][f"{name}::defect:unlisted"] = {"status": "passed"}

        for change in (missing, uncaught, not_a_violation, unlinked, extra, extra_in_the_report_only):
            with self.subTest(change.__name__):
                name, defect, status, counts = self.counted()
                change(name, defect, status, counts)
                with self.assertRaises(ValueError):
                    self.require(status, counts)


class ExactTargets(unittest.TestCase):
    """A key holds one digest for a check's targets, so the trace works it out from the staged files (decision 0086)."""

    CHECKS = {"1": "t/a.test.js::a", "2": "t/b.test.js::b"}

    def test_the_targets_are_the_bindings_files_and_no_others(self):
        files = staged(self.CHECKS, {"evidence/source.json": b"{}"})
        name = self.CHECKS["1"]
        preimage = reading(self.CHECKS, files)[name]["preimage"]
        self.assertTrue(trace.reads_exactly(preimage, "sample", name, files))
        for label, other in (
                ("other bytes", {**files, "evidence/source.json": trace.raw_identity(b"[]")}),
                ("one file more", {**files, "lib/new.js": trace.raw_identity(b"new")}),
                ("one file fewer", {path: identity for path, identity in files.items() if path != "lib/shared.js"}),
                ("a test file that was not staged", {path: identity for path, identity in files.items() if path != "t/a.test.js"})):
            with self.subTest(label):
                self.assertFalse(trace.reads_exactly(preimage, "sample", name, other))
        self.assertFalse(trace.reads_exactly(preimage, "sample", self.CHECKS["2"], files))

    def test_a_list_of_targets_is_refused(self):
        files = staged(self.CHECKS, {})
        with self.assertRaisesRegex(ValueError, "sample preimage without input targets"):
            trace.reads_exactly({"inputs": {"targets": sorted(files.values())}}, "sample", self.CHECKS["1"], files)

    def test_a_staged_binding_is_read_from_its_own_patterns(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for path, data in {"t/a.test.js": b"a", "lib/shared.js": b"shared", "lib/one.json": b"1", "lib/two.json": b"2"}.items():
                (root / path).parent.mkdir(exist_ok=True)
                (root / path).write_bytes(data)
            (root / "dodona.toml").write_text('[[binding]]\nname = "one"\nprovider = "dodona.node-test"\n'
                                              f"capabilities = {json.dumps(trace.CAPABILITIES)}\n"
                                              'match = ["t/a.test.js", "lib/*.json"]\n', encoding="utf-8")
            self.assertEqual(trace.staged_inputs(root, "one"), {
                "t/a.test.js": trace.raw_identity(b"a"), "lib/one.json": trace.raw_identity(b"1"), "lib/two.json": trace.raw_identity(b"2")})


class ProviderGuideReceipt(unittest.TestCase):
    def test_guide_stages_under_a_disjoint_binding(self):
        commit = "1" * 40
        root = Path("combined-project")
        with (patch.object(trace.guide_status, "stage_inputs") as stage, patch.object(trace, "seal_executor") as seal,
              patch.object(trace, "prefix_sidecars") as prefix):
            binding, = tomllib.loads(trace.stage_provider_guide(root, commit))["binding"]
        stage.assert_called_once_with(commit, root / trace.GUIDE_ROOT)
        prefix.assert_called_once_with(root, trace.GUIDE_ROOT, trace.guide_status.OBLIGATIONS)
        seal.assert_called_once_with(root, commit, trace.GUIDE_SOURCE, trace.GUIDE_VALIDATION)
        self.assertEqual(binding["match"], [f"{trace.GUIDE_ROOT}/{path}" for path in trace.guide_status.INPUTS])

    def test_requires_the_current_source_and_both_exact_samples(self):
        examples = trace.GUIDE_CHECKS["1"]
        references = trace.GUIDE_CHECKS["2"]
        expected = {"1": examples, "2": references}
        commit = "1" * 40
        source = json.dumps({"commit": commit}).encode()
        validation = json.dumps({"source": trace.raw_identity(source)}).encode()
        files = staged(expected, {trace.GUIDE_SOURCE: source, trace.GUIDE_VALIDATION: validation})
        obligations = reading(expected, files)
        report = {"judged": {"obligations": obligations, "intents": {"0003": {"criteria": {
            criterion: {"checked_by": [name]} for criterion, name in expected.items()}}}},
            "report": {"obligations": {name: {"status": "passed"} for name in expected.values()},
                       "intents": {"0003": {"score": {"met": 2, "of": 3}, "deferred_schedule": {"3": {"state": "unrecorded"}},
                                            "criterion_levels": {"1": "sampled", "2": "sampled", "3": "none"}}}}}
        defects = plant(report, expected, "0003")
        trace.require_provider_guide(report, report, source, validation, commit, files=files, defects=defects)
        with self.assertRaisesRegex(ValueError, "different revision"):
            trace.require_provider_guide(report, report, source, validation, "2" * 40, files=files, defects=defects)
        with self.assertRaisesRegex(ValueError, "different manifest"):
            trace.require_provider_guide(report, report, source, b'{"source":"stale"}', commit, files=files, defects=defects)
        with self.assertRaisesRegex(ValueError, "exact provider guide samples"):
            trace.require_provider_guide(report, report, source, validation + b"\n", commit, files=files, defects=defects)
        caught = copy.deepcopy(report)
        caught["report"]["obligations"][defects[references][0]]["status"] = "failed"
        with self.assertRaisesRegex(ValueError, "was not caught"):
            trace.require_provider_guide(report, caught, source, validation, commit, files=files, defects=defects)
        unlinked = copy.deepcopy(report)
        unlinked["judged"]["intents"]["0003"]["criteria"]["2"]["checked_by"] = [references]
        with self.assertRaisesRegex(ValueError, "exact provider guide samples"):
            trace.require_provider_guide(report, unlinked, source, validation, commit, files=files, defects=defects)
        report["report"]["obligations"][references]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "exact provider guide samples"):
            trace.require_provider_guide(report, report, source, validation, commit, files=files, defects=defects)

    def test_refuses_a_malformed_provider_guide_preimage(self):
        expected = {"1": trace.GUIDE_CHECKS["1"], "2": trace.GUIDE_CHECKS["2"]}
        commit = "1" * 40
        source = json.dumps({"commit": commit}).encode()
        validation = json.dumps({"source": trace.raw_identity(source)}).encode()
        files = staged(expected, {trace.GUIDE_SOURCE: source, trace.GUIDE_VALIDATION: validation})
        obligations = reading(expected, files)
        obligations[expected["2"]]["preimage"] = {"closure": "no inputs"}
        report = {"judged": {"obligations": obligations, "intents": {"0003": {"criteria": {
            criterion: {"checked_by": [name]} for criterion, name in expected.items()}}}},
            "report": {"obligations": {name: {"status": "passed"} for name in expected.values()},
                       "intents": {"0003": {"score": {"met": 2, "of": 3}, "deferred_schedule": {"3": {"state": "unrecorded"}},
                                            "criterion_levels": {"1": "sampled", "2": "sampled", "3": "none"}}}}}
        defects = plant(report, expected, "0003")
        with self.assertRaisesRegex(ValueError, "provider guide preimage without input targets"):
            trace.require_provider_guide(report, report, source, validation, commit, files=files, defects=defects)

    def test_the_deferred_criterion_counts_exactly_as_its_gate_allows(self):
        def judged(third, state, met, **levels):
            return trace.counts_exactly({"score": {"met": met, "of": 3}, "deferred_schedule": {"3": {"state": state}},
                                         "criterion_levels": {"1": "sampled", "2": "sampled", "3": third, **levels}}, "0003")
        for state in ("unrecorded", "pending", "overdue", "clock_missing", "policy_blocked", "invalid_schedule"):
            self.assertTrue(judged("none", state, 2), state)
            self.assertFalse(judged("asserted", state, 3), f"counted while its gate is {state}")
        self.assertTrue(judged("asserted", "observed", 3))
        self.assertFalse(judged("none", "observed", 2), "observed and not counted")
        self.assertFalse(judged("sampled", "observed", 3), "no check closes a deferred criterion")
        self.assertFalse(judged("asserted", "observed", 2), "a score that does not follow from the levels")
        self.assertFalse(judged("asserted", "observed", 3, **{"2": "asserted"}), "a hard criterion below its level")
        self.assertFalse(judged("asserted", "observed", 3, **{"4": "none"}), "a criterion that nobody expects")

    def test_a_report_that_lacks_something_does_not_count(self):
        whole = {"score": {"met": 3, "of": 3}, "deferred_schedule": {"3": {"state": "observed"}}, "criterion_levels": {"1": "sampled", "2": "sampled", "3": "asserted"}}
        self.assertTrue(trace.counts_exactly(whole, "0003"))
        for what, report in {**{f"no {field}": {name: held for name, held in whole.items() if name != field} for field in whole},
                             "a gate without its state": whole | {"deferred_schedule": {"3": {}}}, "a gate that is none": whole | {"deferred_schedule": {"3": None}},
                             "gates that are none": whole | {"deferred_schedule": None}}.items():
            with self.subTest(what=what):
                self.assertFalse(trace.counts_exactly(report, "0003"))

    def test_the_deferred_criteria_are_exactly_the_expected_ones(self):
        def judged(name, levels, *deferred):
            return trace.counts_exactly({"score": {"met": sum(level != "none" for level in levels.values()), "of": len(levels)},
                                         "criterion_levels": levels, "deferred_schedule": dict.fromkeys(deferred, {"state": "observed"})}, name)
        hard, three = {"1": "sampled", "2": "sampled"}, {"1": "sampled", "2": "sampled", "3": "sampled"}
        self.assertTrue(judged("0003", {**hard, "3": "asserted"}, "3"))
        self.assertTrue(judged("0004", three))
        for what, name, levels, deferred in (
                ("the deferred criterion under another number", "0003", {**hard, "4": "asserted"}, ("4",)),
                ("no deferred criterion", "0003", hard, ()),
                ("a second deferred criterion", "0003", {**hard, "3": "asserted", "4": "asserted"}, ("3", "4")),
                ("a hard criterion that became a deferred one", "0003", {"1": "sampled", "2": "asserted", "3": "asserted"}, ("2", "3")),
                ("a gate on a hard criterion", "0003", {**hard, "3": "asserted"}, ("2", "3")),
                ("a deferred criterion without its gate", "0003", {**hard, "3": "asserted"}, ()),
                ("a deferred criterion where nobody expects one", "0004", {**three, "4": "asserted"}, ("4",))):
            self.assertFalse(judged(name, levels, *deferred), what)

    def test_a_criterion_with_only_models_behind_it_counts_before_and_after_its_confirmation(self):
        def judged(shown, told, less=0, name="0006", **levels):
            shows = {"1": shown, "2": "sampled", "3": "sampled", **({"4": "bounded"} if name == "0006" else {}), **levels}
            return trace.counts_exactly({"score": {"met": len(shows) - less, "of": len(shows)}, "criterion_levels": shows,
                                         **({} if told is None else {"no_code_checked": told})}, name)
        def one(level, declared):
            return {"1": {"level": level, "declared": declared}}
        self.assertTrue(judged("bounded", one("bounded", True)))
        self.assertTrue(judged("none", one("bounded", False)), "a confirmation needs a trace, so there has to be one before it")
        for what, shown, told in (
                ("a level that nobody confirmed", "bounded", one("bounded", False)), ("no level, though it is confirmed", "none", one("bounded", True)),
                ("models that reach less", "none", one("asserted", False)), ("less, and it is confirmed", "asserted", one("asserted", True)),
                ("a report that names no such criterion", "bounded", None), ("a report with an empty list of them", "bounded", {}),
                ("another criterion in its place", "none", {"2": one("bounded", False)["1"]}),
                ("a second such criterion", "none", {**one("bounded", False), "2": {"level": "sampled", "declared": True}}),
                ("a word in place of yes or no", "bounded", one("bounded", "yes")), ("a number in place of yes or no", "bounded", one("bounded", 1)),
                ("a field too many", "none", {"1": {"level": "bounded", "declared": False, "why": "?"}}), ("a criterion that says nothing", "none", {"1": None}),
                ("a criterion that says nothing, and shows nothing", None, {"1": None}), ("a list in place of an object", "none", ["1"])):
            with self.subTest(what=what):
                self.assertFalse(judged(shown, told))
        self.assertFalse(judged("none", one("bounded", False), less=1), "which level it shows has no part in whether it is met")
        self.assertFalse(judged("none", one("bounded", False), **{"2": "none"}), "another criterion without its level")
        self.assertFalse(judged("none", one("bounded", False), **{"4": "sampled"}), "replays that reach less")
        self.assertTrue(judged("sampled", None, name="0004"))
        self.assertFalse(judged("sampled", one("sampled", True), name="0004"), "such a criterion where nobody expects one")


class ReplaysReceipt(unittest.TestCase):
    """The combined trace runs the replays on the commit's own files, and takes over what that run gave (decision 0108)."""

    def test_counts_only_what_the_run_of_the_replays_gave(self):
        name, mistake = "replays/x/x.replay.json", "replays/x/x.replay.json::defect:d"
        report = {"judged": {"obligations": {name: {"preimage": {"inputs": {"expect": "holds"}}}, mistake: {"preimage": {"inputs": {"expect": "violated"}}}},
                             "intents": {"0006": {"criteria": {"4": {"gate": "hard", "checked_by": [name, mistake]}}}}},
                  "report": {"obligations": {name: {"status": "passed"}, mistake: {"status": "passed"}},
                             "intents": {"0006": {"criterion_levels": {"4": "bounded"}}}}}
        trace.require_replays(report, report, {name: [mistake]})
        exact = "did not reuse the exact result of "
        for what, words, change in (
                ("another key for the replay", exact + name + "$", lambda it: it["judged"]["obligations"][name]["preimage"].update(provider="another")),
                ("another key for the planted mistake", exact + mistake + "$", lambda it: it["judged"]["obligations"][mistake]["preimage"].update(provider="another")),
                ("a replay that isn't there", exact + name + "$", lambda it: it["judged"]["obligations"].pop(name)),
                ("a replay that nobody ran", exact + name + "$", lambda it: it["report"]["obligations"][name].update(status="unknown")),
                ("a mistake that nobody noticed", exact + mistake + "$", lambda it: it["report"]["obligations"][mistake].update(status="failed")),
                ("another level", "does not reach bounded", lambda it: it["report"]["intents"]["0006"]["criterion_levels"].update({"4": "sampled"})),
                ("another link", "nothing else", lambda it: it["judged"]["intents"]["0006"]["criteria"]["4"]["checked_by"].append("spec/x"))):
            with self.subTest(what=what), self.assertRaisesRegex(ValueError, words):
                combined = copy.deepcopy(report)
                change(combined)
                trace.require_replays(report, combined, {name: [mistake]})
        with self.assertRaisesRegex(ValueError, exact + name + "$"):
            trace.require_replays({"judged": {"obligations": {}}}, report, {name: [mistake]})


class OutputTrialReceipt(unittest.TestCase):
    def test_output_trial_stages_under_a_disjoint_binding(self):
        commit = "1" * 40
        root = Path("combined-project")
        staged = {"conformance/project/output-trial.test.js", "evidence/output-trial-source.json"}
        with (patch.object(trace.output_trial_status, "stage_inputs", return_value=staged) as stage,
              patch.object(trace, "prefix_sidecars") as prefix):
            binding, = tomllib.loads(trace.stage_output_trial(root, commit))["binding"]
        stage.assert_called_once_with(commit, root / trace.TRIAL_ROOT)
        prefix.assert_called_once_with(root, trace.TRIAL_ROOT, trace.output_trial_status.OBLIGATIONS)
        self.assertEqual(binding["match"], sorted(f"{trace.TRIAL_ROOT}/{path}" for path in staged))

    def test_counts_only_the_exact_soft_output_trial_preimage(self):
        name = trace.TRIAL_CHECKS["3"]
        commit = "1" * 40
        source = json.dumps({"commit": commit}).encode()
        files = staged({"3": name}, {trace.TRIAL_SOURCE: source})
        report = {"judged": {"obligations": reading({"3": name}, files),
                             "intents": {"0001": {"criteria": {"3": {"gate": "soft", "checked_by": [name]}}}}},
                  "report": {"obligations": {name: {"status": "passed"}},
                             "intents": {"0001": {"criterion_levels": {"3": "sampled"}}}}}
        defects = plant(report, {"3": name}, "0001")
        trace.require_output_trial(report, report, source, commit, files=files, defects=defects)
        with self.assertRaisesRegex(ValueError, "different revision"):
            trace.require_output_trial(report, report, source, "2" * 40, files=files, defects=defects)
        with self.assertRaisesRegex(ValueError, "exact output trial sample"):
            trace.require_output_trial(report, report, source + b"\n", commit, files=files, defects=defects)
        hard = copy.deepcopy(report)
        hard["judged"]["intents"]["0001"]["criteria"]["3"]["gate"] = "hard"
        with self.assertRaisesRegex(ValueError, "exact output trial sample"):
            trace.require_output_trial(report, hard, source, commit, files=files, defects=defects)
        unlinked = copy.deepcopy(report)
        unlinked["judged"]["intents"]["0001"]["criteria"]["3"]["checked_by"] = [name]
        with self.assertRaisesRegex(ValueError, "exact output trial sample"):
            trace.require_output_trial(report, unlinked, source, commit, files=files, defects=defects)
        caught = copy.deepcopy(report)
        caught["report"]["obligations"][defects[name][0]]["status"] = "failed"
        with self.assertRaisesRegex(ValueError, "was not caught"):
            trace.require_output_trial(report, caught, source, commit, files=files, defects=defects)
        unsampled = copy.deepcopy(report)
        unsampled["report"]["intents"]["0001"]["criterion_levels"]["3"] = "none"
        with self.assertRaisesRegex(ValueError, "exact output trial sample"):
            trace.require_output_trial(report, unsampled, source, commit, files=files, defects=defects)
        report["report"]["obligations"][name]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "exact output trial sample"):
            trace.require_output_trial(report, report, source, commit, files=files, defects=defects)


class PlatformVectorReceipt(unittest.TestCase):
    def reports(self, source):
        from vector_status import OBLIGATIONS

        checks = {criterion: f"out/platform-vectors/{name}" for criterion, name in OBLIGATIONS.items()}
        obligations = reading(checks, staged(checks, {trace.VECTOR_SOURCE: source}))
        report = {"judged": {"obligations": obligations, "intents": {"0004": {"criteria": {
            criterion: {"checked_by": [name]} for criterion, name in checks.items()}}}},
            "report": {"obligations": {name: {"status": "passed"} for name in checks.values()},
                       "intents": {"0004": {"score": {"met": 3, "of": 3},
                                            "gates": {"hard": 3, "soft": 0, "deferred": 0, "deferred_open": 0},
                                            "criterion_levels": {"1": "sampled", "2": "sampled", "3": "sampled"}}}}}
        plant(report, checks, "0004")
        return checks, report

    def require(self, reference, combined, source):
        trace.require_platform_vectors(reference, combined, source, "current", files=staged(trace.VECTOR_CHECKS, {trace.VECTOR_SOURCE: source}),
                                        defects=planted(trace.VECTOR_CHECKS))

    def test_platform_vectors_stage_under_a_disjoint_binding(self):
        from vector_status import EVIDENCE_PATHS, stage_inputs

        root = Path("combined-project")
        artifacts = root / "artifacts"
        with patch("vector_status.stage_inputs", spec=stage_inputs) as stage, patch.object(trace, "prefix_sidecars") as prefix:
            binding, = tomllib.loads(trace.stage_platform_vectors(root, "current", artifacts))["binding"]
        stage.assert_called_once_with("current", artifacts, root / "out/platform-vectors")
        prefix.assert_called_once_with(root, trace.VECTOR_ROOT, trace.vector_status.OBLIGATIONS)
        self.assertEqual(binding["match"], [f"out/platform-vectors/{path}" for path in EVIDENCE_PATHS])

    def test_counts_only_current_exact_platform_vector_samples(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        self.require(reference, combined, source)
        combined["judged"]["obligations"][checks["2"]]["preimage"]["inputs"]["new-closure"] = "stale"
        with self.assertRaisesRegex(ValueError, "exact platform vector samples"):
            self.require(reference, combined, source)

    def test_refuses_platform_vector_samples_from_another_revision(self):
        source = b'{"commit":"stale"}'
        _, report = self.reports(source)
        with self.assertRaisesRegex(ValueError, "platform vector manifest belongs to a different revision"):
            self.require(report, report, source)

    def test_refuses_unearned_platform_vector_credit(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        combined["report"]["obligations"][checks["2"]]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "exact platform vector samples"):
            self.require(reference, combined, source)

    def test_refuses_a_trace_without_the_windows_criterion(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        intent = combined["report"]["intents"]["0004"]
        intent["score"] = {"met": 2, "of": 3}
        intent["criterion_levels"]["3"] = "none"
        with self.assertRaisesRegex(ValueError, "three hard platform vector criteria"):
            self.require(reference, combined, source)
        _, combined = self.reports(source)
        combined["report"]["obligations"][checks["3"]]["status"] = "failed"
        with self.assertRaisesRegex(ValueError, "exact platform vector samples"):
            self.require(reference, combined, source)

    def test_refuses_a_malformed_platform_vector_preimage(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        for report in (reference, combined):
            report["judged"]["obligations"][checks["2"]]["preimage"] = {"closure": "no inputs"}
        with self.assertRaisesRegex(ValueError, "platform vector preimage without input targets"):
            self.require(reference, combined, source)


class MutationEvidenceReceipt(unittest.TestCase):
    def reports(self, source):
        from mutation_status import OBLIGATIONS

        checks = {criterion: f"out/mutation-evidence/{name}" for criterion, name in OBLIGATIONS.items()}
        obligations = reading(checks, staged(checks, {trace.MUTATION_SOURCE: source}))
        report = {"judged": {"obligations": obligations, "intents": {"0005": {"criteria": {
            criterion: {"checked_by": [name]} for criterion, name in checks.items()}}}},
            "report": {"obligations": {name: {"status": "passed"} for name in checks.values()},
                       "intents": {"0005": {"score": {"met": 3, "of": 3},
                                            "criterion_levels": {"1": "sampled", "2": "sampled", "3": "sampled"}}}}}
        plant(report, checks, "0005")
        return checks, report

    def require(self, reference, combined, source):
        trace.require_mutation_evidence(reference, combined, source, "current", files=staged(trace.MUTATION_CHECKS, {trace.MUTATION_SOURCE: source}),
                                        defects=planted(trace.MUTATION_CHECKS))

    def test_mutation_evidence_stages_inputs_under_a_disjoint_binding(self):
        from kit_adequacy import named_witnesses, select_shard
        from mutation_status import EVIDENCE_PATHS, RECEIPT_TEST, SHARDS, SIDECARS, reconcile_shards
        from provider_receipts import ENGINES, PLATFORMS, SUITES

        def footer(kernel, assigned, unit_assigned, index, total, unit_total):
            numbers = {"defects": len(assigned), "caught": len(assigned), "unfinished": 0,
                       "unit_defects": len(unit_assigned), "unit_caught": len(unit_assigned),
                       "unit_unfinished": 0, "unit_inventory_count": unit_total,
                       "shard_index": index, "shard_count": SHARDS, "inventory_count": total}
            flags = {"all_caught": False, "shard_caught": True}
            if kernel == "javascript":
                numbers.update(missed=0, stale=0, broken=0, caught_provisionally=0, caught_without_mismatch=0,
                               unit_missed=0, unit_stale=0, unit_broken=0)
                flags.update(finished=True, cleaned_up=True)
            return {**numbers, **flags}

        commit = trace.git("rev-parse", "HEAD").decode().strip()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            artifacts = root / "artifacts"
            staged_artifacts = {}
            for kernel, folder in (("rust", "kernel"), ("javascript", "kernel2")):
                manifest = trace.git("show", f"{commit}:{folder}/defects.json")
                listed = json.loads(manifest)
                defects = listed["defects"]
                unit_defects = listed.get("unit_defects", [])
                logs = artifacts / kernel / "logs"
                for index in range(SHARDS):
                    assigned = select_shard(defects, index, SHARDS)
                    unit_assigned = [defect for position, defect in enumerate(unit_defects)
                                     if position % SHARDS == index]
                    lines = [f"source {commit}", "inputs sha256:" + "3" * 64]
                    for defect in assigned:
                        # Synthetic catches: staging only needs the manifest,
                        # shard logs and receipt to agree. Defects without
                        # declared witnesses get a placeholder catch.
                        witnesses = sorted(named_witnesses(defect)) or ["plan/example"]
                        lines.append(json.dumps({"defect": defect["name"], "witnesses": witnesses}))
                    for defect in unit_assigned:
                        lines.append(json.dumps({"defect": defect["name"],
                                                 "witnesses": ["unit: " + defect["unit_witness"]]}))
                    lines.append(json.dumps(footer(kernel, assigned, unit_assigned, index,
                                                   len(defects), len(unit_defects))))
                    raw = ("\n".join(lines) + "\n").encode("utf-8")
                    staged_artifacts[f"evidence/{kernel}/shard-{index}.log"] = raw
                    trace.write(logs / f"plant-{kernel}-{index}" / f"shard-{index}.log", raw)
                manifest_path = artifacts / kernel / "defects.json"
                trace.write(manifest_path, manifest)
                receipt = reconcile_shards(manifest_path, logs, kernel, SHARDS, commit=commit)
                staged_artifacts[f"evidence/{kernel}/receipt.json"] = json.dumps(receipt).encode("utf-8")
                trace.write(artifacts / kernel / "receipt/mutation-receipt.json",
                            staged_artifacts[f"evidence/{kernel}/receipt.json"])
            for platform in PLATFORMS:
                for engine in ENGINES:
                    for suite in SUITES:
                        name = f"{engine}-{suite}.log"
                        raw = f"source {commit} {platform} {engine} {suite}\nrecorded log\n".encode("ascii")
                        staged_artifacts[f"evidence/providers/{platform}/{name}"] = raw
                        trace.write(artifacts / "providers" / f"provider-evidence-{platform}" / name, raw)
            binding, = tomllib.loads(trace.stage_mutation_evidence(root, commit, artifacts))["binding"]
            declared = set(binding["match"])
            self.assertEqual(binding["provider"], "dodona.node-test")
            self.assertEqual(binding["capabilities"], trace.CAPABILITIES)
            self.assertEqual(binding["match"], [f"{trace.MUTATION_ROOT}/{path}" for path in EVIDENCE_PATHS])
            self.assertTrue(all(path.startswith(f"{trace.MUTATION_ROOT}/") for path in declared))
            manifest = json.loads((root / trace.MUTATION_SOURCE).read_bytes())
            self.assertEqual(manifest, {"commit": commit, "shards": SHARDS, "citation": None})
            staged = sorted(path.relative_to(root / trace.MUTATION_ROOT).as_posix()
                            for path in (root / trace.MUTATION_ROOT).rglob("*") if path.is_file())
            self.assertEqual(trace.host.claimed(root / trace.MUTATION_ROOT, EVIDENCE_PATHS), staged)
            self.assertIn(f"{trace.MUTATION_ROOT}/{RECEIPT_TEST}", declared)
            self.assertNotIn(RECEIPT_TEST, declared)
            self.assertNotIn("spec/assurance/Assurance.tla", declared)
            catalog = json.loads((root / trace.MUTATION_ROOT / "evidence/providers/catalog.json").read_bytes())
            self.assertEqual(catalog["commit"], commit)
            checkout = {"evidence/rust/defects.json": "kernel/defects.json",
                        "evidence/javascript/defects.json": "kernel2/defects.json"}
            for rel in staged:
                staged_bytes = (root / trace.MUTATION_ROOT / rel).read_bytes()
                if rel in ("evidence/source.json", "evidence/providers/catalog.json"):
                    continue
                if rel in SIDECARS:
                    self.assertEqual(json.loads(staged_bytes), prefixed_sidecar(commit, trace.MUTATION_ROOT, rel))
                    continue
                if rel in staged_artifacts:
                    self.assertEqual(staged_bytes, staged_artifacts[rel])
                else:
                    self.assertEqual(staged_bytes, trace.git("show", f"{commit}:{checkout.get(rel, rel)}"))

    def test_the_trace_shows_the_run_its_shards_were_cited_from_and_refuses_any_other(self):
        said = {"inputs": "sha256:" + "3" * 64, "run_id": 7, "run_attempt": 1, "commit": "c" * 40, "head": "e" * 40}
        cited = {"run_id": 7, "run_attempt": 1, "commit": "c" * 40, "head_sha": "e" * 40, "inputs": said["inputs"], "workflow": "checks.yml"}
        source = json.dumps({"citation": said}).encode()
        trace.require_same_citation(source, {"cited": cited})
        trace.require_same_citation(b'{"citation": null}', {})
        for staged, producers in ((source, {}), (b'{"citation": null}', {"cited": cited}),
                                  *((source, {"cited": cited | change}) for change in (
                                      {"run_id": 8}, {"run_attempt": 2}, {"commit": "d" * 40}, {"head_sha": "d" * 40}, {"inputs": "sha256:" + "4" * 64}))):
            with self.subTest(producers=producers), self.assertRaisesRegex(ValueError, "the same cited run"):
                trace.require_same_citation(staged, producers)

    def test_counts_all_three_mutation_criteria_at_sampled_assurance_on_one_revision(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        self.require(reference, combined, source)
        combined["judged"]["obligations"][checks["2"]]["preimage"]["inputs"]["new-closure"] = "stale"
        with self.assertRaisesRegex(ValueError, "exact mutation evidence"):
            self.require(reference, combined, source)
        _, combined = self.reports(source)
        combined["report"]["intents"]["0005"]["criterion_levels"]["3"] = "none"
        with self.assertRaisesRegex(ValueError, "sampled assurance"):
            self.require(reference, combined, source)

    def test_refuses_a_mutation_receipt_from_another_revision(self):
        source = b'{"commit":"stale"}'
        _, report = self.reports(source)
        with self.assertRaisesRegex(ValueError, "mutation evidence manifest belongs to a different revision"):
            self.require(report, report, source)

    def test_refuses_a_missing_provider_result(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        del combined["judged"]["obligations"][checks["2"]]
        with self.assertRaisesRegex(ValueError, "exact mutation evidence"):
            self.require(reference, combined, source)

    def test_refuses_a_mutation_obligation_that_did_not_pass(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        combined["report"]["obligations"][checks["2"]]["status"] = "failed"
        with self.assertRaisesRegex(ValueError, "exact mutation evidence"):
            self.require(reference, combined, source)

    def test_refuses_mutation_credit_given_by_another_check(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        combined["judged"]["intents"]["0005"]["criteria"]["3"]["checked_by"] = [checks["1"], f"{checks['1']}::defect:d"]
        with self.assertRaisesRegex(ValueError, "exact mutation evidence"):
            self.require(reference, combined, source)

    def test_refuses_a_mutation_defect_missing_uncaught_or_from_another_run(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        defect = f"{checks['2']}::defect:d"
        for label, change, detail in (
                ("missing", lambda report: report["report"]["obligations"].pop(defect), "was not caught"),
                ("uncaught", lambda report: report["report"]["obligations"][defect].update(status="failed"), "was not caught"),
                ("not a violation", lambda report: report["judged"]["obligations"][defect]["preimage"]["inputs"].update(
                    expect="holds"), "was not caught"),
                ("another run", lambda report: report["judged"]["obligations"][defect]["preimage"]["inputs"].update(
                    targets=["stale"]), "exact mutation evidence"),
                ("unlinked", lambda report: report["judged"]["intents"]["0005"]["criteria"]["2"]["checked_by"].remove(defect),
                 "exact mutation evidence")):
            with self.subTest(label):
                _, combined = self.reports(source)
                change(combined)
                with self.assertRaisesRegex(ValueError, detail):
                    self.require(reference, combined, source)

    def test_refuses_a_malformed_mutation_preimage(self):
        source = b'{"commit":"current"}'
        checks, reference = self.reports(source)
        _, combined = self.reports(source)
        for report in (reference, combined):
            report["judged"]["obligations"][checks["1"]]["preimage"] = {"closure": "no inputs"}
        with self.assertRaisesRegex(ValueError, "mutation evidence preimage without input targets"):
            self.require(reference, combined, source)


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
            files = {f"{trace.CLAIM_ROOT}/{claim_coverage.staged_as(path)}" for path in source["inputs"]}
            sidecars = {f"{trace.CLAIM_ROOT}/{path}" for path in claim_coverage.SIDECARS}
            self.assertEqual(declared, files | {manifest} | sidecars)
            for path in claim_coverage.SIDECARS:
                staged = json.loads((root / trace.CLAIM_ROOT / path).read_bytes())
                self.assertEqual(staged, prefixed_sidecar(commit, trace.CLAIM_ROOT, path))
            self.assertIn(f"{trace.CLAIM_ROOT}/spec/assurance/Assurance.tla", declared)
            self.assertNotIn("spec/assurance/Assurance.tla", declared)
            # A script that a claim only names is data here, never one more test of this binding (#521).
            scripts = {path.removeprefix(f"{trace.CLAIM_ROOT}/") for path in declared if path.endswith((".js", ".mjs", ".cjs"))}
            self.assertEqual(scripts, {claim_coverage.TEST, claim_coverage.DEFECTS_TEST, claim_coverage.RUNS_TEST, claim_coverage.READER})
            self.assertIn(f"{trace.CLAIM_ROOT}/kernel2/test-plant.js.txt", declared)
            for path, digest in source["inputs"].items():
                committed = trace.git("show", f"{commit}:{path}")
                staged = (root / trace.CLAIM_ROOT / claim_coverage.staged_as(path)).read_bytes()
                self.assertEqual(staged, committed)
                self.assertEqual(trace.raw_identity(staged), digest)

    def test_claim_defects_stage_every_claimed_case_list(self):
        commit = trace.git("rev-parse", "HEAD").decode().strip()
        claims = trace.git("show", f"{commit}:spec/CLAIMS.md").decode()
        claimed = set(re.findall(r"^## Modelled in `([\w-]+)/[\w-]+\.tla`$", claims, re.M))
        self.assertIn("kernel", claimed)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            binding, = tomllib.loads(trace.stage_claim_coverage(root, commit))["binding"]
            declared = set(binding["match"])
            self.assertIn(f"{trace.CLAIM_ROOT}/{claim_coverage.DEFECTS_TEST}", declared)
            staged = {path.split("/")[-2] for path in declared if path.endswith("/expected.json")}
            self.assertEqual(staged, claimed)
            self.assertNotIn("spec/kernel/expected.json", declared)
            self.assertEqual((root / trace.CLAIM_ROOT / "spec/kernel/expected.json").read_bytes(),
                             trace.git("show", f"{commit}:spec/kernel/expected.json"))

    planted_cases = ["kernel/mutant_key_omits_tool", "kernel/unreach_reuse"]
    runs = ["kernel/design", "kernel/reach_reuse", "kernel/assumption_flaky_provider"]

    def require_coverage(self, sample, combined):
        trace.require_claim_coverage(sample, combined, defects=planted(trace.CLAIM_CHECKS),
                                     model_cases={*self.planted_cases, *self.runs})

    def reports(self):
        name = trace.CLAIM_CHECK
        defects = trace.CLAIM_DEFECTS
        runs = trace.CLAIM_RUNS
        planted, designs = self.planted_cases, self.runs
        report = {"judged": {
            "obligations": {name: {"preimage": {"inputs": {"claim-source": "current"}}},
                            defects: {"preimage": {"inputs": {"claim-source": "current"}}},
                            runs: {"preimage": {"inputs": {"claim-source": "current"}}}},
            "intents": {"0002": {"criteria": {"1": {"checked_by": [name]},
                                              "2": {"checked_by": [*planted, defects]},
                                              "3": {"checked_by": [*designs, runs]}}}},
        }, "report": {
            "obligations": {name: {"status": "passed"}, defects: {"status": "passed"}, runs: {"status": "passed"},
                            **{case: {"status": "passed"} for case in [*planted, *designs]}},
            "intents": {"0002": {"criterion_levels": {"1": "sampled", "2": "sampled", "3": "sampled"}}},
        }}
        plant(report, trace.CLAIM_CHECKS, "0002")
        return name, report

    def test_counts_only_the_exact_claim_defects_preimage(self):
        _, sample = self.reports()
        _, combined = self.reports()
        self.require_coverage(sample, combined)
        combined["judged"]["obligations"][trace.CLAIM_DEFECTS]["preimage"]["inputs"]["claim-source"] = "stale"
        with self.assertRaisesRegex(ValueError, "exact claim-coverage sample for criterion 2"):
            self.require_coverage(sample, combined)

    def test_refuses_unearned_claim_defects_credit(self):
        for change in ({"status": "failed"}, {"level": "bounded"}, {"case": "failed"}):
            with self.subTest(change=change):
                _, sample = self.reports()
                _, combined = self.reports()
                if "status" in change:
                    combined["report"]["obligations"][trace.CLAIM_DEFECTS]["status"] = change["status"]
                if "level" in change:
                    combined["report"]["intents"]["0002"]["criterion_levels"]["2"] = change["level"]
                if "case" in change:
                    combined["report"]["obligations"]["kernel/mutant_key_omits_tool"]["status"] = change["case"]
                with self.assertRaisesRegex(ValueError, "criterion 2"):
                    self.require_coverage(sample, combined)

    def test_refuses_claim_defects_credit_shared_with_the_model_binding(self):
        staged_case = f"{trace.CLAIM_ROOT}/kernel/mutant_key_omits_tool"
        own = f"{trace.CLAIM_DEFECTS}::defect:d"
        for linked in ([trace.CLAIM_DEFECTS, own], ["kernel/design", trace.CLAIM_DEFECTS, own],
                       [staged_case, trace.CLAIM_DEFECTS, own],
                       ["kernel/mutant_key_omits_tool", trace.CLAIM_DEFECTS, trace.CLAIM_DEFECTS, own],
                       ["kernel/mutant_key_omits_tool", trace.CLAIM_DEFECTS, own, own],
                       ["kernel/mutant_key_omits_tool", trace.CLAIM_DEFECTS],
                       ["kernel/mutant_key_omits_tool"]):
            with self.subTest(linked=linked):
                _, sample = self.reports()
                _, combined = self.reports()
                for name in linked:
                    combined["report"]["obligations"].setdefault(name, {"status": "passed"})
                combined["judged"]["intents"]["0002"]["criteria"]["2"]["checked_by"] = linked
                with self.assertRaisesRegex(ValueError, "disjoint planted-defect model cases"):
                    self.require_coverage(sample, combined)

    def test_counts_only_the_exact_claim_runs_preimage(self):
        _, sample = self.reports()
        _, combined = self.reports()
        self.require_coverage(sample, combined)
        combined["judged"]["obligations"][trace.CLAIM_RUNS]["preimage"]["inputs"]["claim-source"] = "stale"
        with self.assertRaisesRegex(ValueError, "exact claim-coverage sample for criterion 3"):
            self.require_coverage(sample, combined)

    def test_refuses_unearned_claim_runs_credit(self):
        for change in ({"status": "failed"}, {"level": "bounded"}, {"case": "failed"}):
            with self.subTest(change=change):
                _, sample = self.reports()
                _, combined = self.reports()
                if "status" in change:
                    combined["report"]["obligations"][trace.CLAIM_RUNS]["status"] = change["status"]
                if "level" in change:
                    combined["report"]["intents"]["0002"]["criterion_levels"]["3"] = change["level"]
                if "case" in change:
                    combined["report"]["obligations"]["kernel/design"]["status"] = change["case"]
                with self.assertRaisesRegex(ValueError, "criterion 3"):
                    self.require_coverage(sample, combined)

    def test_refuses_claim_runs_credit_shared_with_the_model_binding(self):
        staged_case = f"{trace.CLAIM_ROOT}/kernel/design"
        own = f"{trace.CLAIM_RUNS}::defect:d"
        for linked in ([trace.CLAIM_RUNS, own], ["kernel/mutant_key_omits_tool", trace.CLAIM_RUNS, own],
                       [staged_case, trace.CLAIM_RUNS, own],
                       ["kernel/design", trace.CLAIM_RUNS, trace.CLAIM_RUNS, own],
                       ["kernel/design", trace.CLAIM_RUNS, own, own],
                       ["kernel/design", trace.CLAIM_RUNS],
                       ["kernel/design"]):
            with self.subTest(linked=linked):
                _, sample = self.reports()
                _, combined = self.reports()
                for name in linked:
                    combined["report"]["obligations"].setdefault(name, {"status": "passed"})
                combined["judged"]["intents"]["0002"]["criteria"]["3"]["checked_by"] = linked
                with self.assertRaisesRegex(ValueError, "disjoint model run cases"):
                    self.require_coverage(sample, combined)

    def test_refuses_missing_repeated_or_unlisted_model_credit(self):
        for criterion, first, second, foreign in (("2", "kernel/mutant_key_omits_tool", "kernel/unreach_reuse", "other/mutant_gate"),
                                                   ("3", "kernel/design", "kernel/reach_reuse", "other/design")):
            for change in ("missing", "repeated", "replaced", "unlisted"):
                with self.subTest(criterion=criterion, change=change):
                    _, sample = self.reports()
                    _, combined = self.reports()
                    names = combined["judged"]["intents"]["0002"]["criteria"][criterion]["checked_by"]
                    if change in ("missing", "replaced"):
                        names.remove(first)
                    if change in ("repeated", "replaced"):
                        names.append(second)
                    if change == "unlisted":
                        names.append(foreign)
                        combined["report"]["obligations"][foreign] = {"status": "passed"}
                    with self.assertRaisesRegex(ValueError, f"criterion {criterion}"):
                        self.require_coverage(sample, combined)

    def test_counts_every_model_case_that_the_goal_binds(self):
        """Which model cases criteria 2 and 3 rest on is the goal's to say, so the trace has to take each case that main brings."""
        commit = trace.git("rev-parse", "HEAD").decode().strip()
        goal = trace.git("show", f"{commit}:{claim_coverage.INTENT}").decode()
        bound = {item["id"]: item["checks"] for item in json.loads(re.search(r"^criteria: (.+)$", goal, re.M).group(1))}
        lists = [path for path in trace.git("ls-tree", "-r", "--name-only", commit, "spec").decode().splitlines() if path.endswith("/expected.json")]
        cases = [f"{path.split('/')[1]}/{case['config'].removesuffix('.cfg')}" for path in lists
                 for case in json.loads(trace.git("show", f"{commit}:{path}"))["cases"]]
        _, sample = self.reports()
        _, combined = self.reports()
        taken = []
        for criterion, check in (("2", trace.CLAIM_DEFECTS), ("3", trace.CLAIM_RUNS)):
            models = [name for name in cases if any(fnmatchcase(name, pattern) for pattern in bound[criterion])]
            combined["report"]["obligations"].update({name: {"status": "passed"} for name in models})
            combined["judged"]["intents"]["0002"]["criteria"][criterion]["checked_by"] = [*models, check, f"{check}::defect:d"]
            taken += models
        self.assertEqual(sorted(taken), sorted(cases))
        trace.require_claim_coverage(sample, combined, defects=planted(trace.CLAIM_CHECKS), model_cases=set(cases))

    def test_claim_runs_stage_the_configurations_and_the_intent_they_read(self):
        commit = trace.git("rev-parse", "HEAD").decode().strip()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            binding, = tomllib.loads(trace.stage_claim_coverage(root, commit))["binding"]
            declared = set(binding["match"])
            for path in (claim_coverage.RUNS_TEST, claim_coverage.INTENT, "spec/kernel/design.cfg",
                         "spec/kernel/mutant_unavailable_is_pass.cfg"):
                self.assertIn(f"{trace.CLAIM_ROOT}/{path}", declared)
                self.assertEqual((root / trace.CLAIM_ROOT / path).read_bytes(), trace.git("show", f"{commit}:{path}"))

    def test_counts_only_the_exact_claim_coverage_preimage(self):
        name, sample = self.reports()
        _, combined = self.reports()
        self.require_coverage(sample, combined)
        combined["judged"]["obligations"][name]["preimage"]["inputs"]["claim-source"] = "stale"
        with self.assertRaisesRegex(ValueError, "exact claim-coverage sample"):
            self.require_coverage(sample, combined)

    def test_refuses_unearned_claim_coverage_credit(self):
        name, sample = self.reports()
        _, combined = self.reports()
        combined["report"]["obligations"][name]["status"] = "unknown"
        with self.assertRaisesRegex(ValueError, "exact claim-coverage sample"):
            self.require_coverage(sample, combined)


class ReconciledProducers(unittest.TestCase):
    def test_inputs_record_both_producer_run_ids(self):
        binding = reconcile.bind_producers(model=_producer("models.yml", 111),
                                           repository=_producer("checks.yml", 222),
                                           sha="a" * 40, artifacts=[])
        with tempfile.TemporaryDirectory() as work:
            receipt = Path(work) / "receipt"
            receipt.mkdir()
            request = {"project": "dodona.toml", "owner_ledger": "records/owner.ledger",
                       "ledgers": ["checks.ledger"], "as_of": 1_797_712_625}
            trace.publish_trace_inputs(receipt, "a" * 40, {"checks.ledger": b"ledger"}, {}, binding, request)
            inputs = json.loads((receipt / "inputs.json").read_bytes())
        self.assertEqual(inputs["commit"], "a" * 40)
        self.assertEqual(inputs["producers"]["model"]["run_id"], 111)
        self.assertEqual(inputs["producers"]["repository"]["run_id"], 222)
        self.assertEqual(inputs["producers"]["sha"], "a" * 40)

    def test_refuses_producers_from_another_revision(self):
        binding = reconcile.bind_producers(model=_producer("models.yml", 111),
                                           repository=_producer("checks.yml", 222),
                                           sha="a" * 40, artifacts=[])
        with self.assertRaisesRegex(reconcile.ReconciliationError, "b" * 40):
            trace.check_producers_record(binding, "b" * 40)

    def test_refuses_a_trace_without_producers(self):
        argv = ["intent_trace_status.py", "--artifacts", "artifacts", "--model", "model",
                "--kernel", "kernel", "--output", "output"]
        with patch.object(sys, "argv", argv):
            with self.assertRaises(SystemExit):
                trace.main()


class PublishedTraceInputs(unittest.TestCase):
    """Decision 0048 slice 4: the trace publishes the exact staged project it judged."""

    def request(self, ledgers=("checks.ledger",), **fields):
        return {"root": "/where/the/trace/ran", "project": "dodona.toml",
                "owner_ledger": "records/owner.ledger", "ledgers": list(ledgers), "as_of": 1_797_712_625,
                **fields}

    def test_publishes_staged_files_ledgers_and_final_request(self):
        committed = {"dodona.toml": b'[project]\nname = "dodona"\n', "intents/1.md": b"one\n",
                     "records/owner.ledger": b"owner"}
        with tempfile.TemporaryDirectory() as work:
            root, receipt = Path(work) / "project", Path(work) / "receipt"
            for path, data in {**committed, "dodona.toml": committed["dodona.toml"] + b"# staged\n",
                               "trace-samples.toml": b"[project]\n", "out/a/source.json": b"{}\n",
                               "checks.ledger": b"ledger bytes"}.items():
                trace.write(root / path, data)
            ledgers = {"checks.ledger": b"ledger bytes"}
            files = trace.staged_files(root, committed, set(ledgers))
            self.assertEqual(sorted(files), ["dodona.toml", "out/a/source.json", "trace-samples.toml"])
            trace.publish_trace_inputs(receipt, "a" * 40, ledgers, files, {"sha": "a" * 40}, self.request())
            inputs = json.loads((receipt / "inputs.json").read_bytes())
            self.assertEqual(sorted(inputs["files"]), sorted(files))
            self.assertEqual(sorted(inputs["ledgers"]), ["checks.ledger"])
            for path, data in {**ledgers, **files}.items():
                self.assertEqual((receipt / "staged" / path).read_bytes(), data)
                section = "ledgers" if path in ledgers else "files"
                self.assertEqual(inputs[section][path], trace.raw_identity(data))
            self.assertFalse((receipt / "staged/records/owner.ledger").exists())
            self.assertEqual(json.loads((receipt / "request.json").read_bytes()), self.request())

    def test_refuses_a_staged_file_that_replaces_a_commit_file(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            trace.write(root / "intents/1.md", b"changed\n")
            with self.assertRaisesRegex(ValueError, "replaces a file of the protected commit"):
                trace.staged_files(root, {"intents/1.md": b"one\n"}, set())

    def test_refuses_publishing_the_owner_ledger(self):
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaisesRegex(ValueError, "may not supply the owner ledger"):
                trace.publish_trace_inputs(Path(work), "a" * 40, {"records/owner.ledger": b"owner"}, {},
                                           {}, self.request(["records/owner.ledger"]))

    def test_refuses_a_request_reading_other_ledgers(self):
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaisesRegex(ValueError, "exactly the ledgers"):
                trace.publish_trace_inputs(Path(work), "a" * 40, {"checks.ledger": b"ledger"}, {},
                                           {}, self.request(["checks.ledger", "other.ledger"]))

    def test_refuses_a_request_that_states_no_clock(self):
        # Decision 0062: a protected trace states its clock, so a delivery can take its time from it.
        for clock in (None, 1.5, True, "1797712625", -1):
            request = self.request()
            if clock is None:
                del request["as_of"]
            else:
                request["as_of"] = clock
            with tempfile.TemporaryDirectory() as work, self.subTest(clock=clock):
                with self.assertRaisesRegex(ValueError, "states no clock"):
                    trace.publish_trace_inputs(Path(work), "a" * 40, {"checks.ledger": b"ledger"}, {}, {}, request)
                self.assertFalse((Path(work) / "request.json").exists())


class TraceClock(unittest.TestCase):
    """Decision 0062: the trace's clock is the second its reconciler run started, as GitHub reports it."""

    def test_reads_the_run_start_as_a_whole_utc_second(self):
        clock = trace.trace_clock({trace.CLOCK: "2026-12-19T20:37:05Z"})
        self.assertEqual(clock, 1_797_712_625)
        self.assertEqual(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(clock)), "2026-12-19T20:37:05Z")

    def test_refuses_a_missing_or_unclear_clock(self):
        for value in (None, "", "2026-12-19T20:37:05.5Z", "2026-12-19 20:37:05Z", "2026-12-19T20:37:05+00:00",
                      "2026-12-19T20:37:05", "2026-13-19T20:37:05Z", " 2026-12-19T20:37:05Z", "1797712625"):
            environ = {} if value is None else {trace.CLOCK: value}
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, trace.CLOCK):
                trace.trace_clock(environ)

    def test_refuses_a_second_that_is_not_its_own(self):
        """A value that names no real second is refused, not rolled into another one: a leap second, Feb 30, hour 24."""
        for value in ("2026-12-19T23:59:60Z", "2026-12-19T23:59:61Z", "2026-02-30T00:00:00Z", "2026-12-19T24:00:00Z",
                      "2026-12-19T23:60:00Z"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, trace.CLOCK):
                trace.trace_clock({trace.CLOCK: value})

    def test_collect_refuses_before_reading_anything_without_a_clock(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(os.environ, {}, clear=True):
            missing = Path(work) / "missing"
            with self.assertRaisesRegex(ValueError, trace.CLOCK):
                trace.collect(missing, missing, missing, Path(work) / "out", missing)
            self.assertFalse((Path(work) / "out").exists())


if __name__ == "__main__":
    unittest.main()
