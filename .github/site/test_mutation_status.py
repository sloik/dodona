"""Controls for current-source mutation receipt evidence.

    python .github/site/test_mutation_status.py
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from mutation_status import (MODEL_TEST, OBLIGATIONS, PROJECT, PROVIDER_TEST, RECEIPT_TEST, extract_report, host,
                             reconcile_shards, stage_provider_logs, stage_receipt, write)
import mutation_status
import self_grant_status
import shard_tree
from kit_adequacy import select_shard, select_unit_shard
from provider_receipts import ENGINES, PLATFORMS, SUITES, catalogue
from test_cite_run import closing

COMMIT = "1" * 40


class StatusEvidenceTests(unittest.TestCase):
    def stage(self, mode):
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            (root / "logs/plant-rust-0").mkdir(parents=True)
            (root / "receipt").mkdir()
            manifest = root / "defects.json"
            manifest.write_text(json.dumps({"defects": [{"name": "a defect", "witness": "plan/example"}]}), encoding="utf-8")
            log = root / "logs/plant-rust-0/shard-0.log"
            footer = {"defects": 1, "caught": 1, "unfinished": 0, "shard_index": 0, "shard_count": 1,
                      "inventory_count": 1, "all_caught": False, "shard_caught": True}
            caught = json.dumps({"defect": "a defect", "witnesses": ["plan/example"]})
            log.write_bytes(f"source {COMMIT}\ninputs sha256:{'3' * 64}\n{caught}\n{json.dumps(footer)}\n".encode("utf-8"))
            receipt = reconcile_shards(manifest, root / "logs", "rust", 1, commit=COMMIT)
            if mode == "changed-log":
                log.write_bytes(log.read_bytes().rstrip(b"\r\n") + b" \n")
            elif mode == "missing-log":
                log.unlink()
            elif mode == "flattened-log":
                log.rename(root / "logs/shard-0.log")
            elif mode == "changed-receipt":
                receipt["witnesses"]["a defect"] = ["plan/foreign"]
            (root / "receipt/mutation-receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
            commit = "2" * 40 if mode == "wrong-source" else COMMIT
            return stage_receipt(manifest.read_bytes(), root, root / "stage", "rust", commit, 1)

    def test_a_refusals_words_stay_on_one_line(self):
        """They can be a provider's (decision 0082, rule 4), and a line of its own could read as this script's."""
        with self.assertRaises(ValueError) as told:
            extract_report({"refused": "intent-unreadable", "detail": "a.md\nall caught"}, {}, {}, defects={})
        self.assertIn("intent-unreadable: 'a.md\\nall caught'", str(told.exception))
        self.assertEqual(len(str(told.exception).splitlines()), 1)

    def test_a_run_stages_its_own_shards_or_the_ones_it_cites_and_never_both(self):
        said = {"inputs": "sha256:" + "3" * 64, "cited": {"run_id": 7, "run_attempt": 1, "commit": "2" * 40, "head": "4" * 40}}
        with tempfile.TemporaryDirectory() as work:
            artifacts = pathlib.Path(work)
            write(artifacts / "rust/logs/plant-rust-0/shard-0.log", b"own")
            self.assertEqual(mutation_status.shard_source(COMMIT, artifacts), (artifacts, COMMIT, None))
            (artifacts / "cited").mkdir()
            self.assertEqual(mutation_status.shard_source(COMMIT, artifacts), (artifacts, COMMIT, None))
            write(artifacts / "cited/citation.json", json.dumps(said).encode("utf-8"))
            with self.assertRaisesRegex(ValueError, "shards of its own beside the ones it cites"):
                mutation_status.shard_source(COMMIT, artifacts)
            (artifacts / "rust/logs/plant-rust-0/shard-0.log").unlink()
            with self.assertRaisesRegex(ValueError, "the citation is refused: .*is not a citation"):
                mutation_status.shard_source(COMMIT, artifacts)
            with patch.object(mutation_status.cite_run, "check", return_value=said) as check:
                self.assertEqual(mutation_status.shard_source(COMMIT, artifacts),
                                 (artifacts / "cited", "2" * 40, {"inputs": said["inputs"], **said["cited"]}))
            check.assert_called_once_with(artifacts / "cited", COMMIT, mutation_status.ROOT)
            # A lookup that cites nothing puts a note in the place of what an earlier attempt of the run had cited (issue 481).
            write(artifacts / "rust/logs/plant-rust-0/shard-0.log", b"own")
            write(artifacts / "cited/no-citation.json", b'{"cited": false}')
            with self.assertRaisesRegex(ValueError, "shards of its own beside the ones it cites"):
                mutation_status.shard_source(COMMIT, artifacts)
            (artifacts / "cited/citation.json").unlink()
            self.assertEqual(mutation_status.shard_source(COMMIT, artifacts), (artifacts, COMMIT, None))

    def test_binding_claims_the_shards_as_well_as_the_source_identity(self):
        pattern = tomllib.loads(PROJECT)["binding"][0]["match"]
        self.assertIn(f"match = {json.dumps(pattern)}", PROJECT.splitlines())
        files = [RECEIPT_TEST, "evidence/source.json", MODEL_TEST, PROVIDER_TEST,
                 *(test[:-len(".js")] + ".defects.json" for test in (MODEL_TEST, PROVIDER_TEST, RECEIPT_TEST)),
                 "spec/kernel/expected.json", "conformance/kernel/index.json", "conformance/kernel/evidence/a_case.json",
                 "evidence/providers/catalog.json", "evidence/providers/windows/rust-check.log"]
        for kernel in ("rust", "javascript"):
            files.extend(f"evidence/{kernel}/{name}" for name in ("defects.json", "receipt.json", "shard-0.log"))
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            for name in files:
                write(root / name, b"")
            self.assertEqual(host.claimed(root, pattern), sorted(files))

    def test_platform_skip_is_neither_a_match_nor_a_fault_outcome(self):
        session = [{"mode": "control", "outcome": "ok"}, {"mode": "bad", "outcome": "error"}]
        checks = [{"mode": "control", "run": "exited", "outcome": "verdict", "verdict": "passed"},
                  {"mode": "bad", "run": "exited", "outcome": "refused"},
                  {"mode": "unavailable-fixture", "run": "exited", "outcome": "refused", "not_on": ["win32"]}]
        platforms = catalogue(COMMIT, session, checks)["platforms"]
        win = platforms["windows"]["check"]
        self.assertEqual((win["footer"]["matched"], win["footer"]["skipped"], win["faults"], win["controls"]), (2, 1, 1, 1))
        self.assertTrue(win["lines"][-1].startswith("skip     unavailable-fixture"))
        self.assertEqual(platforms["linux"]["check"]["footer"]["matched"], 3)
        self.assertEqual(platforms["macos"]["session"]["footer"]["matched"], 2)

    def test_provider_staging_keeps_the_catalogue_and_all_logs(self):
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            expected = []
            for platform in PLATFORMS:
                for engine in ENGINES:
                    for suite in SUITES:
                        name = f"{engine}-{suite}.log"
                        original = root / "incoming" / f"provider-evidence-{platform}" / name
                        write(original, f"source {COMMIT} {platform} {engine} {suite}\nrecorded log\n".encode("ascii"))
                        expected.append((original, root / "stage" / platform / name))
            stage_provider_logs({"commit": COMMIT}, root / "incoming", root / "stage")
            self.assertEqual(json.loads((root / "stage/catalog.json").read_bytes()), {"commit": COMMIT})
            self.assertTrue(all(original.read_bytes() == staged.read_bytes() for original, staged in expected))
            expected[-1][0].unlink()
            with self.assertRaisesRegex(ValueError, "different provider judge inventory"):
                stage_provider_logs({"commit": COMMIT}, root / "incoming", root / "other-stage")

    def test_receipt_bytes_survive_windows_text_newlines(self):
        write_text = pathlib.Path.write_text

        def write_windows(path, data, encoding=None, errors=None, newline=None):
            return write_text(path, data, encoding=encoding, errors=errors,
                              newline="\r\n" if newline is None else newline)

        with patch.object(pathlib.Path, "write_text", write_windows):
            self.assertEqual(self.stage("current")["witnesses"], {"a defect": ["plan/example"]})

    def test_provider_staging_refuses_evidence_in_another_route(self):
        for wrong in ("macos rust session", "linux reference session", "linux rust check"):
            with self.subTest(wrong=wrong), tempfile.TemporaryDirectory() as work:
                root = pathlib.Path(work)
                for platform in PLATFORMS:
                    for engine in ENGINES:
                        for suite in SUITES:
                            path = root / "incoming" / f"provider-evidence-{platform}" / f"{engine}-{suite}.log"
                            route = f"{platform} {engine} {suite}"
                            label = wrong if route == "linux rust session" else route
                            write(path, f"source {COMMIT} {label}\n".encode("ascii"))
                with self.assertRaisesRegex(ValueError, "different producer"):
                    stage_provider_logs({"commit": COMMIT}, root / "incoming", root / "stage")

    def test_exact_receipt_stages(self):
        self.assertEqual(self.stage("current")["witnesses"], {"a defect": ["plan/example"]})

    def test_wrong_bytes_cannot_supply_a_receipt(self):
        for mode, detail in (("changed-log", "retained receipt differs"), ("missing-log", "must contain exactly"),
                             ("flattened-log", "do not match the complete partition"),
                             ("changed-receipt", "retained receipt differs"), ("wrong-source", "source line")):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, detail):
                self.stage(mode)

    def test_report_counts_the_named_criteria(self):
        status, defects = planted_status()
        result = status["report"]["intents"]["0005"]
        run = dict(status, counts={"passed": 6}, not_answered=[])
        self.assertEqual(extract_report(run, status, status, defects=defects), result)
        with self.assertRaisesRegex(ValueError, "must agree"):
            extract_report(run, status, {}, defects=defects)
        status["judged"]["intents"]["0005"]["criteria"]["2"]["checked_by"] = linked(OBLIGATIONS["1"], defects)
        with self.assertRaisesRegex(ValueError, "exact conformance check"):
            extract_report(run, status, status, defects=defects)


class CitedEvidenceTests(unittest.TestCase):
    """The two evidence tests that read the shards' receipts, on what a run keeps: its own, or those of a run that it cites. Without this,
    the first run on main to cite another one would be the first to try them on a citation."""

    INPUTS = "sha256:" + "3" * 64

    def stage(self, root: pathlib.Path, ran: str) -> None:
        """Both evidence folders for made-up logs over the real manifests, in which every shard ran `ran` and caught all its defects."""
        planned = json.loads((mutation_status.ROOT / self_grant_status.CATALOGUE).read_text(encoding="utf-8"))
        for kernel, folder in (("rust", "kernel"), ("javascript", "kernel2")):
            path = mutation_status.ROOT / folder / "defects.json"
            manifest, logs = json.loads(path.read_text(encoding="utf-8")), root / "kept" / kernel

            def witnesses(defect: dict, wanted: dict = planned["plants"][kernel]) -> list[str]:
                named = (defect.get("witness"), *(defect.get("model_witnesses") or {}).values(), wanted.get(defect["name"]))
                return sorted({name for name in named if name}) or ["a case"]
            for index in range(mutation_status.SHARDS):
                caught = [{"defect": each["name"], "witnesses": witnesses(each)} for each in select_shard(manifest["defects"], index, mutation_status.SHARDS)]
                caught += [{"defect": each["name"], "witnesses": [f"unit: {each['unit_witness']}"]} for each in select_unit_shard(manifest["unit_defects"], index, mutation_status.SHARDS)]
                lines = "".join(json.dumps(line) + "\n" for line in (*caught, closing(kernel, manifest, index)))
                write(logs / f"logs/plant-{kernel}-{index}/shard-{index}.log", shard_tree.log({"commit": ran, "inputs": self.INPUTS}, lines).encode("utf-8"))
            receipt = reconcile_shards(path, logs / "logs", kernel, mutation_status.SHARDS, commit=ran)
            write(logs / "receipt/mutation-receipt.json", json.dumps(receipt).encode("utf-8"))
            stage_receipt(path.read_bytes(), logs, root / "evidence" / kernel, kernel, ran, mutation_status.SHARDS)
        self.read = (self_grant_status.CATALOGUE, self_grant_status.CASES, *planned["kit"])
        self.matched = {kernel: [*planned["kit"], planned["project"]] for kernel in ("rust", "javascript")}
        for name in (*self.read, RECEIPT_TEST, self_grant_status.TEST):
            write(root / name, (mutation_status.ROOT / name).read_bytes())

    def claim(self, root: pathlib.Path, commit: str, citation: dict | None) -> None:
        """What a run of `commit` says about the staged evidence."""
        write(root / mutation_status.SOURCE, json.dumps({"commit": commit, "shards": mutation_status.SHARDS, "citation": citation}).encode("utf-8"))
        source = json.dumps({"commit": commit, "citation": citation, "inputs": {name: mutation_status.identity((root / name).read_bytes()) for name in self.read}}).encode("utf-8")
        write(root / self_grant_status.SOURCE, source)
        write(root / self_grant_status.OBSERVATION, json.dumps({"source": mutation_status.identity(source), "matched": self.matched}).encode("utf-8"))

    def refuses(self, root: pathlib.Path, name: str) -> bool:
        """Whether one of the two objects to what is staged, and by an assertion of its own. A crash says nothing about the evidence."""
        done = subprocess.run(["node", "--test", "--test-reporter=tap", str(root / name)], cwd=root, capture_output=True, encoding="utf-8", check=False)
        self.assertEqual(done.returncode != 0, "ERR_ASSERTION" in done.stdout, done.stdout[-1500:])
        return done.returncode != 0

    def test_each_planted_defect_of_the_two_is_caught_in_own_and_in_cited_evidence(self):
        here, there = COMMIT, "2" * 40
        cited = {"inputs": self.INPUTS, "run_id": 7, "run_attempt": 1, "commit": there, "head": "4" * 40}
        with tempfile.TemporaryDirectory() as work:
            own, earlier = pathlib.Path(work).resolve() / "own", pathlib.Path(work).resolve() / "earlier"
            self.stage(own, here)
            self.stage(earlier, there)
            for what, root, citation in (("its own shards", own, None), ("a run of an earlier commit", earlier, cited), ("another run of the same commit", own, cited | {"commit": here})):
                self.claim(root, here, citation)
                for name in (RECEIPT_TEST, self_grant_status.TEST):
                    for defect in json.loads((mutation_status.ROOT / mutation_status.sidecar_of(name)).read_text(encoding="utf-8")):
                        with self.subTest(what=what, test=name, defect=defect["name"]):
                            sound = (root / defect["file"]).read_bytes()
                            self.assertEqual(sound.count(defect["find"].encode("utf-8")), 1)
                            write(root / defect["file"], sound.replace(defect["find"].encode("utf-8"), defect["replace"].encode("utf-8")))
                            self.assertTrue(self.refuses(root, name))
                            write(root / defect["file"], sound)

    def test_the_evidence_is_a_runs_own_or_cited_from_another_run_even_of_the_same_commit(self):
        here, there = COMMIT, "2" * 40
        cited = {"inputs": self.INPUTS, "run_id": 7, "run_attempt": 1, "commit": there, "head": "4" * 40}
        with tempfile.TemporaryDirectory() as work:
            own, earlier = pathlib.Path(work).resolve() / "own", pathlib.Path(work).resolve() / "earlier"
            self.stage(own, here)
            self.stage(earlier, there)
            for what, root, citation, fail in (("its own shards", own, None, 0), ("a run of an earlier commit", earlier, cited, 0),
                                               ("another run of the same commit", own, cited | {"commit": here}, 0),
                                               ("the shards of another commit without a citation", earlier, None, 2),
                                               ("a citation of another commit than the shards ran", earlier, cited | {"commit": "5" * 40}, 2),
                                               ("a citation over other inputs", earlier, cited | {"inputs": "sha256:" + "6" * 64}, 2)):
                with self.subTest(what=what):
                    self.claim(root, here, citation)
                    self.assertEqual(sum(self.refuses(root, name) for name in (RECEIPT_TEST, self_grant_status.TEST)), fail)
            for kernel in ("rust", "javascript"):  # receipts that name this commit, over logs that name another
                receipt = earlier / "evidence" / kernel / "receipt.json"
                write(receipt, receipt.read_bytes().replace(there.encode("ascii"), here.encode("ascii")))
            self.claim(earlier, here, None)
            self.assertTrue(self.refuses(earlier, RECEIPT_TEST))


def linked(check: str, defects: dict) -> list[str]:
    return sorted([check, *defects[check]])


def planted_status() -> tuple[dict, dict]:
    """A native report in which each check passed and its one planted defect was caught (decision 0056)."""
    defects = {check: [f"{check}::defect:d{criterion}"] for criterion, check in OBLIGATIONS.items()}
    names = [*OBLIGATIONS.values(), *(name for planted in defects.values() for name in planted)]
    judged = {name: {"preimage": {"inputs": {"expect": "violated" if "::defect:" in name else "holds"}}} for name in names}
    criteria = {criterion: {"checked_by": linked(check, defects)} for criterion, check in OBLIGATIONS.items()}
    status = {"report": {"intents": {"0005": {"score": {"met": 3, "of": 3}}},
                         "obligations": {name: {"status": "passed"} for name in names}},
              "judged": {"obligations": judged, "intents": {"0005": {"criteria": criteria}}}}
    return status, defects


class PlantedDefects(unittest.TestCase):
    """A required criterion counts only a check whose planted defects were all caught (decisions 0055, 0056)."""

    def refuses(self, change, detail):
        status, defects = planted_status()
        change(status, defects)
        with self.assertRaisesRegex(ValueError, detail):
            extract_report(dict(status, counts={}, not_answered=[]), status, status, defects=defects)

    def test_every_planted_defect_caught_counts_each_criterion_once(self):
        status, defects = planted_status()
        self.assertEqual(extract_report(dict(status, counts={}, not_answered=[]), status, status, defects=defects),
                         {"score": {"met": 3, "of": 3}})

    def test_a_missing_planted_defect_refuses(self):
        def drop(status, defects):
            name, = defects[OBLIGATIONS["2"]]
            del status["report"]["obligations"][name]
        self.refuses(drop, "did not pass")

    def test_an_extra_planted_defect_refuses(self):
        def add(status, defects):
            status["report"]["obligations"][OBLIGATIONS["2"] + "::defect:unlisted"] = {"status": "passed"}
        self.refuses(add, "did not pass")

    def test_an_uncaught_planted_defect_refuses(self):
        for verdict in ("failed", "error", "unknown"):
            with self.subTest(verdict=verdict):
                def survive(status, defects):
                    name, = defects[OBLIGATIONS["3"]]
                    status["report"]["obligations"][name]["status"] = verdict
                self.refuses(survive, "did not pass")

    def test_a_defect_that_does_not_expect_a_violation_refuses(self):
        def holds(status, defects):
            name, = defects[OBLIGATIONS["1"]]
            status["judged"]["obligations"][name]["preimage"]["inputs"]["expect"] = "holds"
        self.refuses(holds, "planted defect")

    def test_a_check_with_no_planted_defect_refuses(self):
        def none(status, defects):
            name, = defects.pop(OBLIGATIONS["1"])
            del status["report"]["obligations"][name]
            status["judged"]["intents"]["0005"]["criteria"]["1"]["checked_by"] = [OBLIGATIONS["1"]]
        self.refuses(none, "planted defect")

    def test_a_criterion_linked_to_more_or_less_than_its_check_and_defects_refuses(self):
        for checked_by in ([OBLIGATIONS["1"]], [*linked(OBLIGATIONS["1"], {OBLIGATIONS["1"]: ["x"]})]):
            with self.subTest(checked_by=checked_by):
                def relink(status, defects):
                    status["judged"]["intents"]["0005"]["criteria"]["1"]["checked_by"] = checked_by
                self.refuses(relink, "exact conformance check")

    def test_defects_are_read_from_the_staged_sidecar(self):
        check = OBLIGATIONS["1"]
        path, _, test = check.partition("::")
        sidecar = path[:-len(".js")] + ".defects.json"
        entry = {"name": "a", "test": test, "file": "x", "find": "y", "replace": "z"}
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            write(root / sidecar, json.dumps([entry, dict(entry, name="b")]).encode())
            self.assertEqual(mutation_status.planted_defects(root, {"1": check}),
                             {check: [f"{check}::defect:a", f"{check}::defect:b"]})
            for wrong in ([], [dict(entry, test="another test")], [entry, entry], {"name": "a"}):
                with self.subTest(wrong=wrong):
                    write(root / sidecar, json.dumps(wrong).encode())
                    with self.assertRaisesRegex(ValueError, "planted defect"):
                        mutation_status.planted_defects(root, {"1": check})
            (root / sidecar).unlink()
            with self.assertRaises(OSError):
                mutation_status.planted_defects(root, {"1": check})

    def test_a_prefixed_stage_names_the_prefixed_files(self):
        check = OBLIGATIONS["1"]
        sidecar = check.partition("::")[0][:-len(".js")] + ".defects.json"
        entry = {"name": "a", "test": "t", "file": "spec/kernel/expected.json", "find": "y", "replace": "z"}
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            write(root / "out/x" / sidecar, json.dumps([entry]).encode())
            mutation_status.prefix_sidecars(root, "out/x", {"1": check})
            self.assertEqual(json.loads((root / "out/x" / sidecar).read_bytes()),
                             [dict(entry, file="out/x/spec/kernel/expected.json")])


if __name__ == "__main__":
    unittest.main()
