"""Exercise what a native model run must prove before its ledger is kept.

    python .github/site/test_model_results.py
"""

import copy
import hashlib
import json
import pathlib
import subprocess
import tempfile
import unittest

import model_results
from model_results import canonical, host
from intents import table
from run_run_cases import status_part


ELSEWHERE = dict(host.PLATFORM, arch="x86_64" if host.PLATFORM["arch"] == "aarch64" else "aarch64")
CLEAN = b"Model checking completed. No error has been found.\n3 distinct states found, 0 states left on queue.\n"


def first_line(place: dict) -> bytes:
    """How the checker begins: the machine it runs on, in Java's words, and then the Java that it runs in, which says x86_64 on every machine."""
    system = {"linux": "Linux 6.8.0", "macos": "Mac OS X 15.1", "windows": "Windows Server 2025 10.0"}[place["os"]]
    arch = {"x86_64": "amd64"}.get(place["arch"], place["arch"])
    return (f"Running breadth-first search Model-Checking with fp 7 and seed -21 with 1 worker on 4 cores with 1963MB heap and 64MB offheap memory [pid: 77] "
            f"({system} {arch}, Ubuntu 21.0.13.1 x86_64, MSBDiskFPSet, DiskStateQueue).\n").encode()


def stage_self_status_defect(bundle) -> str:
    """Stage a planted defect of the self-status check beside it, as self_status.stage does (decision 0056)."""
    import self_status

    test = self_status.OBLIGATION.partition("::")[2]
    bundle.mkdir(parents=True, exist_ok=True)
    (bundle / "self-status.test.defects.json").write_text(json.dumps(
        [{"name": "d", "test": test, "file": "out/self-status/rust.json", "find": "a", "replace": "b"}]), encoding="utf-8")
    return f"{self_status.OBLIGATION}::defect:d"


class ModelResults(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        intents = self.root / "intents"
        intents.mkdir()
        criteria = [{"id": "1", "words": "An intent has a status", "gate": "hard"}]
        self.intent = intents / "0001-example.md"
        self.intent.write_text(
            f'---\nid: "0001"\ncriteria: {json.dumps(criteria)}\n---\n\n{table(criteria)}\n', encoding="utf-8")
        self.words = self.intent.read_text(encoding="utf-8")
        self.git("init", "--quiet")
        self.git("add", "intents")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                 "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Protect fixture intent")
        self.commit = self.git("rev-parse", "HEAD").decode("ascii").strip()
        self.policy_source = "protected fixture policy"
        self.policy_identity = canonical.identity({"required": ["0001"]})
        files = self.root / "spec" / "example"
        files.mkdir(parents=True)
        self.clean = {"config": "design.cfg", "expect": "no-violation", "expect_exit": 0}
        plant = {"config": "plant.cfg", "expect": "violation", "expect_exit": 12, "of": "Safe"}
        (files / "expected.json").write_text(json.dumps({
            "model": "Example.tla", "arguments": ["-config", "<config>", "Example.tla"],
            "cases": [self.clean, plant],
        }), encoding="utf-8")
        self.inputs = []
        for name in ("Example.tla", "design.cfg", "plant.cfg"):
            file = files / name
            file.write_bytes(name.encode())
            self.inputs.append({"path": file.relative_to(self.root).as_posix(), "identity": self.identity(file.read_bytes())})
        self.tools = [{k: tool[k] for k in ("name", "digest")} for tool in host.lock_tools()[0]
                      if tool["name"] in ("java", "tla2tools")]
        self.status = {"report": {"obligations": {name: {"status": "passed"} for name in ("example/design", "example/plant")}},
                       "not_checkable": [], "ledger": {"entries": 2, "torn": False}}
        self.status["report"]["intents"] = {"0001": {"status": "draft"}}
        self.status["coverage"] = {"intents": {"0001": {}}}
        self.status["judged"] = {"intents": {"0001": {"words": self.words}}}
        self.status["policy_source"] = self.policy_source
        self.status["policy_comparison"] = {"judged_identity": self.policy_identity,
                                            "reference_identity": self.policy_identity, "comparison": "same"}
        self.run = {**copy.deepcopy(self.status),
                    "not_answered": [], "counts": dict.fromkeys(("failed", "error", "unavailable", "unsupported", "refused", "not_checkable"), 0)
                    | {"obligations": 2, "checked": 1, "passed": 1, "reused": 1}}
        self.start = {"op": "start", "obligation": {"name": "example/design", "binding": "kernel-models"},
                      "inputs": self.inputs}
        self.next = {"program": {"tool": "java", "path": "bin/java"}, "cwd": "spec/example",
                     "args": ["-cp", "${tool:tla2tools}/tla2tools.jar", "tlc2.TLC", "-config", "design.cfg", "Example.tla"],
                     "inputs": self.inputs, "platform": host.PLATFORM, "tools": self.tools}
        self.report = {"end": "exited", "exit_status": 0, "platform": host.PLATFORM, "tools_ran": self.tools}
        self.capture(first_line(host.PLATFORM) + CLEAN)
        self.events = [self.message("provider", "request", "2", self.start),
                       self.message("kernel", "result", "2", {"next": self.next}),
                       self.message("provider", "request", "3", {"op": "run.result", "check": "2", "run": 1, "report": self.report})]

    @staticmethod
    def message(to, kind, identifier, body):
        return {"to": to, "message": {"type": kind, "id": identifier, "capability": "obligation.check", "body": body}}

    @staticmethod
    def identity(data):
        return "sha256:" + hashlib.sha256(data).hexdigest()

    def capture(self, content):
        key = canonical.identity({k: self.start[k] for k in ("obligation", "inputs")})
        run_key = host.run_key(key, 1, self.next)
        self.report["handle"] = "runs/r1-" + run_key.removeprefix("sha256:")[:16]
        rel = "out/kernel-runs/" + self.report["handle"].split("/")[1] + ".txt"
        self.report["captured_output"] = {"path": rel, "identity": self.identity(content)}
        output = self.root / rel
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(content)
        return output

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "core.autocrlf=false", *args], cwd=self.root)

    def verify(self):
        return model_results.verify(self.root, self.run, self.status, self.events, expected_policy_source=self.policy_source,
                                    expected_policy_identity=self.policy_identity, commit=self.commit)

    def test_fresh_and_reused(self):
        report = self.verify()
        self.assertEqual(report["summary"], {"cases": 1, "matched": 1, "reused": 1, "all_matched": True})
        self.assertEqual(report["cases"][0]["name"], "example/design")
        self.events.clear()
        self.run["counts"].update(checked=0, passed=0, reused=2)
        self.assertEqual(self.verify()["summary"], {"cases": 0, "matched": 0, "reused": 2, "all_matched": True})

    def test_known_unsupported_count_must_be_zero(self):
        self.run["counts"]["known_unsupported"] = 0
        self.assertTrue(self.verify()["summary"]["all_matched"])
        for invalid in (1, False, None):
            with self.subTest(invalid=invalid):
                self.run["counts"]["known_unsupported"] = invalid
                with self.assertRaisesRegex(ValueError, "counts"):
                    self.verify()

    def test_local_self_status_run_requires_current_sealed_model_evidence(self):
        from unittest.mock import patch
        import self_status

        ledger = self.root / self_status.LEDGER
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_bytes(b"fixture ledger")
        bundle = self.root / self_status.SELF_STATUS
        bundle.mkdir()
        policy = {"commit": self.commit, "identity": self.identity(b"policy"), "policy": {"required": ["0001"]}}
        models = self.status["report"]["obligations"]
        seal = {"commit": policy["commit"], "policy": policy["identity"], "intents": ["0001"],
                "ledger": self.identity(ledger.read_bytes()), "obligations": sorted(models)}
        (bundle / "expected.json").write_text(json.dumps(seal), encoding="utf-8")
        prior_keys = {name: {"preimage": {"name": name}} for name in models}
        (bundle / "rust.json").write_text(json.dumps({"judged": {"obligations": prior_keys}}), encoding="utf-8")
        defect = stage_self_status_defect(bundle)
        view = copy.deepcopy(self.status)
        view["policy_source"] = self_status.policy_source(policy)
        view["judged"]["obligations"] = {**prior_keys, self_status.OBLIGATION: {}, defect: {}}
        view["report"]["obligations"][self_status.OBLIGATION] = {"status": "unknown"}
        view["report"]["obligations"][defect] = {"status": "unknown"}
        with patch.object(self_status, "policy_at", return_value=policy):
            self_status.require_ready(self.root, policy["commit"], view)
            # The check's planted defects run with it (decision 0056): one missing or already judged is not ready.
            for change in ("missing", "judged"):
                with self.subTest(change=change):
                    altered = copy.deepcopy(view)
                    if change == "missing":
                        del altered["report"]["obligations"][defect], altered["judged"]["obligations"][defect]
                    else:
                        altered["report"]["obligations"][defect]["status"] = "passed"
                    with self.assertRaisesRegex(ValueError, "planted defects pending"):
                        self_status.require_ready(self.root, policy["commit"], altered)
            stale = copy.deepcopy(view)
            stale["report"]["obligations"]["example/design"]["status"] = "unknown"
            with self.assertRaisesRegex(ValueError, "current pass"):
                self_status.require_ready(self.root, policy["commit"], stale)
            changed = copy.deepcopy(view)
            changed["judged"]["obligations"]["example/design"] = {"preimage": {"name": "other"}}
            with self.assertRaisesRegex(ValueError, "model keys"):
                self_status.require_ready(self.root, policy["commit"], changed)
            changed_words = copy.deepcopy(view)
            changed_words["judged"]["intents"]["0001"]["words"] += "Changed prose.\n"
            with self.assertRaisesRegex(ValueError, "protected intent words"):
                self_status.require_ready(self.root, policy["commit"], changed_words)
            ledger.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed after it was sealed"):
                self_status.require_ready(self.root, policy["commit"], view)

    def test_counted_self_status_requires_the_linked_criterion_to_advance(self):
        from unittest.mock import patch
        import self_status

        models = self.status["report"]["obligations"]
        seal = {"obligations": sorted(models)}
        prior = {"score": {"of": 3, "met": 1}, "criterion_levels": {"1": "none", "2": "none", "3": "none"}}
        staged = {"report": {"intents": {"0001": prior}}}
        defect = stage_self_status_defect(self.root / self_status.SELF_STATUS)
        status = copy.deepcopy(self.status)
        status["report"]["obligations"][self_status.OBLIGATION] = {"status": "passed"}
        status["report"]["obligations"][defect] = {"status": "passed"}
        status["judged"].setdefault("obligations", {})[defect] = {"preimage": {"inputs": {"expect": "violated"}}}
        root_intent = status["report"]["intents"]["0001"]
        root_intent.update(score={"of": 3, "met": 2}, criterion_levels={**prior["criterion_levels"], "2": "sampled"})
        criteria = {"2": {"checked_by": [self_status.OBLIGATION, defect]}}
        status["judged"]["intents"]["0001"]["criteria"] = criteria
        counts = dict.fromkeys(("not_checkable", "refused", "failed", "error", "unavailable", "unsupported"), 0)
        counts.update(obligations=4, checked=2, passed=2, reused=2)
        with (patch.object(self_status, "checked_seal", return_value=seal),
              patch.object(self_status, "read", return_value=staged),
              patch.object(self_status, "protocol_validator") as schema):
            schema.return_value.is_valid.return_value = True
            self_status.require_counted(self.root, self.commit, {**status, "counts": counts, "not_answered": []}, status)
            for change in ("different criterion earned the credit", "unrelated check linked to criterion 2"):
                with self.subTest(change=change):
                    altered = copy.deepcopy(status)
                    if change == "different criterion earned the credit":
                        altered["report"]["intents"]["0001"]["criterion_levels"].update({"2": "none", "3": "sampled"})
                    else:
                        altered["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"] = ["example/design", defect]
                    with self.assertRaisesRegex(ValueError, "criterion 2"):
                        self_status.require_counted(self.root, self.commit, {**altered, "counts": counts, "not_answered": []}, altered)

    def test_equal_reports_cannot_use_different_intent_words(self):
        for view in (self.run, self.status):
            view["judged"]["intents"]["0001"]["words"] += "Changed prose.\n"
        with self.assertRaisesRegex(ValueError, "protected intent words"):
            self.verify()

    def test_checkout_cannot_supply_edited_intent_bytes(self):
        self.intent.write_text(self.words + "Changed prose.\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "differs from the protected checkout"):
            self.verify()

    def test_checkout_cannot_add_or_remove_an_intent_path(self):
        added = self.intent.with_name("0002-added.md")
        added.write_text(self.words.replace('"0001"', '"0002"'), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "protected intent paths"):
            self.verify()
        added.unlink()
        self.intent.unlink()
        with self.assertRaisesRegex(ValueError, "protected intent paths"):
            self.verify()

    def test_matching_source_labels_cannot_hide_a_different_judged_policy(self):
        for changed in ("judged_identity", "reference_identity", "comparison"):
            with self.subTest(changed=changed):
                for view in (self.run, self.status):
                    view["policy_comparison"] = {"judged_identity": self.policy_identity,
                                                 "reference_identity": self.policy_identity, "comparison": "same"}
                    view["policy_comparison"][changed] = "differs" if changed == "comparison" else self.identity(b"other")
                with self.assertRaisesRegex(ValueError, "protected policy comparison"):
                    self.verify()

    def test_trace_model_criterion_requires_all_current_links_and_bounded_assurance(self):
        names = ["example/design", "example/plant"]
        links = ["specification-code"]
        criteria = [{"id": "1", "words": "Bounded intent models", "gate": "hard", "not_applicable": links, "checks": names}]
        path = self.intent.with_name("0006-intent-to-delivery-is-traceable.md")
        path.write_text(f'---\nid: "0006"\ncriteria: {json.dumps(criteria)}\n---\n\n{table(criteria)}\n',
                        encoding="utf-8")
        status = copy.deepcopy(self.status)
        status["judged"]["intents"]["0006"] = {"criteria": {"1": {"checked_by": names, "not_applicable": links}}}
        status["judged"]["obligations"] = {name: {"preimage": {"kind": "specification"}} for name in names}
        def report(shown, level, declared):
            return {"criterion_levels": {"1": shown}, "no_code_checked": {"1": {"level": level, "declared": declared}}}
        status["report"]["intents"]["0006"] = report("bounded", "bounded", True)
        model_results.require_trace_model_criterion(self.root, status)
        # Decision 0099: until the owner has confirmed that it is about the models themselves, the criterion shows no level. A
        # confirmation needs a trace, so the trace has to come about then too.
        waiting = copy.deepcopy(status)
        waiting["report"]["intents"]["0006"] = report("none", "bounded", False)
        model_results.require_trace_model_criterion(self.root, waiting)
        for label, shown in (("a level that nobody confirmed", report("bounded", "bounded", False)), ("no level, though it is confirmed", report("none", "bounded", True)),
                             ("models that reach less", report("none", "sampled", False)), ("less, and it is confirmed", report("sampled", "sampled", True)),
                             ("a report that names no such criterion", {"criterion_levels": {"1": "bounded"}}),
                             ("a report that names another one", {"criterion_levels": {"1": "bounded"}, "no_code_checked": {"2": {"level": "bounded", "declared": True}}})):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, "did not earn bounded assurance"):
                model_results.require_trace_model_criterion(self.root, {**status, "report": {**status["report"], "intents": {"0006": shown}}})
        for label, change, reason in (
            ("missing link", lambda row: row["judged"]["intents"]["0006"]["criteria"]["1"].update(checked_by=names[:1]),
             "does not link every authored case"),
            ("missing result", lambda row: row["report"]["obligations"].pop(names[1]), "has no current passing result"),
            ("unavailable result", lambda row: row["report"]["obligations"][names[1]].update(status="unknown"),
             "has no current passing result"),
            ("wrong grade", lambda row: row["report"]["intents"]["0006"]["criterion_levels"].update({"1": "sampled"}),
             "did not earn bounded assurance"),
            ("a declaration left out", lambda row: row["judged"]["intents"]["0006"]["criteria"]["1"].pop("not_applicable"), "declares something else than its author wrote"),
            ("another link declared", lambda row: row["judged"]["intents"]["0006"]["criteria"]["1"].update(not_applicable=["code-runs"]), "declares something else than its author wrote"),
            ("one link more", lambda row: row["judged"]["intents"]["0006"]["criteria"]["1"].update(not_applicable=["code-runs", *links]), "declares something else than its author wrote"),
            ("a case that looked at code", lambda row: row["judged"]["obligations"][names[1]]["preimage"].update(kind="check"), "does not say that it judged a specification"),
            ("a case without a kind", lambda row: row["judged"]["obligations"][names[0]]["preimage"].pop("kind"), "does not say that it judged a specification"),
            ("a case that nobody judged", lambda row: row["judged"]["obligations"].pop(names[0]), "does not say that it judged a specification"),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, reason):
                damaged = copy.deepcopy(status)
                change(damaged)
                model_results.require_trace_model_criterion(self.root, damaged)
        # A native report sorts what its author may have written in another order.
        criteria[0]["not_applicable"] = ["specification-code", "code-runs"]
        path.write_text(f'---\nid: "0006"\ncriteria: {json.dumps(criteria)}\n---\n\n{table(criteria)}\n', encoding="utf-8")
        status["judged"]["intents"]["0006"]["criteria"]["1"]["not_applicable"] = ["code-runs", "specification-code"]
        model_results.require_trace_model_criterion(self.root, status)

    def test_inventory_cannot_drop_a_case(self):
        for view in (self.run, self.status):
            del view["report"]["obligations"]["example/plant"]
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.verify()

    def test_equal_reports_cannot_omit_an_intent(self):
        for field in ("report", "coverage"):
            with self.subTest(field=field):
                run_intents = self.run[field]["intents"]
                status_intents = self.status[field]["intents"]
                try:
                    self.run[field]["intents"] = self.status[field]["intents"] = {}
                    with self.assertRaisesRegex(ValueError, "intent inventory"):
                        self.verify()
                finally:
                    self.run[field]["intents"] = run_intents
                    self.status[field]["intents"] = status_intents

    def test_equal_reports_must_name_the_protected_policy(self):
        for view in (self.run, self.status):
            view["policy_source"] = "different fixture policy"
        with self.assertRaisesRegex(ValueError, "protected policy"):
            self.verify()

    def test_status_must_agree_and_ledger_must_be_whole(self):
        self.status["report"]["obligations"]["example/design"]["status"] = "failed"
        with self.assertRaisesRegex(ValueError, "status"):
            self.verify()
        self.status = copy.deepcopy(status_part(self.run))
        self.run["ledger"]["torn"] = self.status["ledger"]["torn"] = True
        with self.assertRaisesRegex(ValueError, "ledger"):
            self.verify()

    def test_every_started_case_needs_a_terminal_report(self):
        self.events.pop()
        with self.assertRaisesRegex(ValueError, "transcript"):
            self.verify()

    def test_a_timeout_cannot_be_credited_even_with_success_text(self):
        self.report["end"] = "timed-out"
        with self.assertRaisesRegex(ValueError, "finished"):
            self.verify()

    def test_raw_bytes_and_case_outcome_are_checked_independently(self):
        output = self.root / self.report["captured_output"]["path"]
        output.write_bytes(output.read_bytes() + b"extra output\n")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.verify()
        self.capture(b"another result")
        with self.assertRaisesRegex(ValueError, "expected model outcome"):
            self.verify()

    def test_the_checkers_own_words_say_where_a_case_ran(self):
        """Every report once named the platform in the site's file, and each output the machine that it had really run on (issue 544)."""
        for place in (ELSEWHERE, dict(host.PLATFORM, os="macos"), dict(ELSEWHERE, os="windows")):
            with self.subTest(place=place):
                self.capture(first_line(place) + CLEAN)
                with self.assertRaisesRegex(ValueError, f"ran on {host.named(place)}, and its report says {host.platform_name()}"):
                    self.verify()
        self.capture(CLEAN)
        with self.assertRaisesRegex(ValueError, "does not say where it ran"):
            self.verify()
        self.capture(first_line(host.PLATFORM) + first_line(ELSEWHERE) + CLEAN)
        with self.assertRaisesRegex(ValueError, "does not say where it ran"):
            self.verify()

    def test_wrong_arguments_are_refused_even_with_matching_output_identity(self):
        self.next["args"][4] = "plant.cfg"
        self.capture(first_line(host.PLATFORM) + CLEAN)
        with self.assertRaisesRegex(ValueError, "description"):
            self.verify()

    def test_changed_model_file_invalidates_the_raw_result(self):
        (self.root / "spec/example/Example.tla").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "protected model inputs"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
