"""Controls for citing a completed planted-defect run (decision 0067).

    python .github/site/test_cite_run.py
"""
from __future__ import annotations

import copy
import json
import pathlib
import subprocess
import tempfile
import unittest

import cite_run
import shard_tree
from cite_run import KERNELS, LOOKUP, SHARD_JOBS, SHARDS, SUMMARIES, NotCited
from kit_adequacy import reconcile_shards, select_shard, select_unit_shard

MACHINE = {"ImageOS": "test", "ImageVersion": "1", "cargo": "c", "node": "n", "python": "p", "rustc": "r"}
START, END = "2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z"


def git(root: pathlib.Path, *words: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *words],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def closing(kernel: str, manifest: dict, index: int, **changed) -> dict:
    """The closing summary of a shard, all caught unless `changed` says otherwise."""
    ours, units = select_shard(manifest["defects"], index, SHARDS), select_unit_shard(manifest["unit_defects"], index, SHARDS)
    said = {"defects": len(ours), "caught": len(ours), "unfinished": 0, "unit_defects": len(units), "unit_caught": len(units),
            "unit_unfinished": 0, "shard_index": index, "shard_count": SHARDS, "inventory_count": len(manifest["defects"]),
            "unit_inventory_count": len(manifest["unit_defects"]), "all_caught": False, "shard_caught": True}
    if kernel == "javascript":
        said |= dict(missed=0, stale=0, broken=0, caught_provisionally=0, caught_without_mismatch=0, finished=True, cleaned_up=True,
                     unit_missed=0, unit_stale=0, unit_broken=0)
    return said | changed


class Host:
    """A host whose answers are plain data, so one of them can be made wrong at a time."""

    def __init__(self, root: pathlib.Path):
        self.root, self.listed, self.held, self.kept = root, {"push": [], "workflow_dispatch": []}, {}, {}
        self.asked: list[str] = []
        self.known: dict[str, str | None] = {}

    def add(self, number: int, commit: str, event: str = "push", conclusion: str = "success", ended: str = "success") -> dict:
        run = {"id": number, "path": cite_run.WORKFLOW, "event": event, "head_branch": "main", "head_sha": commit, "status": "completed",
               "conclusion": conclusion, "run_attempt": 1, "created_at": f"2026-12-01T{number:02}:00:00Z",
               "repository": {"full_name": cite_run.REPOSITORY}, "head_repository": {"full_name": cite_run.REPOSITORY}}
        self.listed.setdefault(event, []).append(run)
        self.held[number] = [self.job(name, ended) for name in (*SHARD_JOBS, *SUMMARIES)]
        return run

    @staticmethod
    def job(name: str, conclusion: str, attempt: int = 1, planting: str | None = None, started: str = START) -> dict:
        return {"name": name, "conclusion": conclusion, "run_attempt": attempt, "started_at": started, "completed_at": END,
                "steps": [{"name": "Copy the declared inputs", "conclusion": "success"},
                          {"name": "Plant the defects assigned to this shard", "conclusion": planting or conclusion}]}

    def runs(self, event):
        return self.listed[event]

    def run(self, number, attempt):
        return next(run for runs in self.listed.values() for run in runs if (run["id"], run["run_attempt"]) == (number, attempt))

    def jobs(self, number, attempt=None):
        return [job for job in self.held[number] if attempt in (None, job["run_attempt"])]

    def artifact(self, number, name):
        self.asked.append(name)
        if (number, name) not in self.kept:
            raise NotCited(f"run {number} has no {name}")
        return self.kept[number, name]

    def first_parents(self, commit):
        return git(self.root, "rev-list", "--first-parent", commit).split()

    def files(self, commit):
        if commit not in self.known:
            self.known[commit] = shard_tree.objects(self.root, commit)
        return self.known[commit]


class CiteRunTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = pathlib.Path(work.name).resolve()
        self.root = self.work / "checkout"
        self.manifests = {}
        (self.root / ".github/site").mkdir(parents=True)
        for kernel, (_, _, path) in KERNELS.items():
            self.manifests[kernel] = {"defects": [{"name": f"{kernel} {n}", "witness": f"plan/{n}"} for n in range(9)],
                                      "unit_defects": [{"name": f"{kernel} unit", "unit_witness": "a test"}]}
            (self.root / path).parent.mkdir()
            (self.root / path).write_text(json.dumps(self.manifests[kernel]), encoding="utf-8")
        (self.root / shard_tree.LIST).write_text(json.dumps({"directories": ["kernel", "kernel2"], "files": [shard_tree.LIST]}), encoding="utf-8")
        git(self.root, "init", "-q", "-b", "main")
        self.old = self.commit("notes.md", "one")
        self.ran = self.commit("notes.md", "two")
        self.now = self.commit("notes.md", "three")
        self.host = Host(self.root)
        self.host.add(1, self.old)
        self.host.add(2, self.ran)
        for number, commit in ((1, self.old), (2, self.ran)):
            self.keep(number, commit)

    def commit(self, name: str, text: str) -> str:
        (self.root / name).write_text(text, encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", text)
        return git(self.root, "rev-parse", "HEAD")

    def record(self, commit: str, machine: dict = MACHINE) -> dict:
        files = shard_tree.of_commit(self.root, commit)
        return {"commit": commit, "files": files, "toolchain": machine, "inputs": shard_tree.inputs(files, machine)}

    def keep(self, number: int, commit: str, machine: dict = MACHINE) -> None:
        """What a run that planted its own defects leaves behind."""
        record = self.record(commit, machine)
        for kernel, manifest in self.manifests.items():
            logs = self.work / f"logs-{number}-{kernel}"
            for index in range(SHARDS):
                caught = [{"defect": defect["name"], "witnesses": [defect["witness"]]} for defect in select_shard(manifest["defects"], index, SHARDS)]
                caught += [{"defect": defect["name"], "witnesses": [f"unit: {defect['unit_witness']}"]}
                           for defect in select_unit_shard(manifest["unit_defects"], index, SHARDS)]
                lines = "".join(json.dumps(line) + "\n" for line in (*caught, closing(kernel, manifest, index)))
                log = shard_tree.log(record, lines).encode("utf-8")
                (logs / f"plant-{kernel}-{index}").mkdir(parents=True)
                (logs / f"plant-{kernel}-{index}" / f"shard-{index}.log").write_bytes(log)
                self.host.kept[number, f"plant-{kernel}-{index}"] = {f"shard-{index}.log": log}
            receipt = reconcile_shards(self.root / KERNELS[kernel][2], logs, kernel, SHARDS, commit=commit)
            self.host.kept[number, f"mutation-receipt-{kernel}"] = {"mutation-receipt.json": json.dumps(receipt).encode("utf-8")}

    def fail(self, number: int, commit: str, output: str | None, event: str = "push", machine: dict = MACHINE, **job) -> None:
        """A run whose first Rust shard failed and printed `output`, or kept nothing."""
        self.host.add(number, commit, event, "failure")
        self.host.held[number][0] = self.host.job("Rust planted defects (shard 1)", "failure", **job)
        if output is not None:
            self.host.kept[number, f"shard-outcome-rust-0-{job.get('attempt', 1)}"] = {
                "inputs.json": json.dumps(self.record(commit, machine)).encode("utf-8"), "output.log": output.encode("utf-8")}

    def output(self, line: str, kernel: str = "rust", **changed) -> str:
        return f"caught   another\n{line}\n{json.dumps(closing(kernel, self.manifests[kernel], 0, shard_caught=False, **changed))}\n"

    def find(self, event: str = "push", record: dict | None = None) -> dict:
        folder = self.work / f"cited-{len(list(self.work.iterdir()))}"
        try:
            said = cite_run.find(record or self.record(self.now), event, folder, self.host, self.root)
        except NotCited:
            self.assertFalse(folder.exists(), "a refused citation left something to use")
            raise
        self.folder = folder
        return said

    def refused(self, why: str, event: str = "push", record: dict | None = None) -> None:
        with self.assertRaisesRegex(NotCited, why):
            self.find(event, record)

    # Which run

    def test_a_push_cites_its_nearest_ancestor_that_planted_its_own_defects(self):
        said = self.find()
        self.assertEqual(said["cited"], {"run_id": 2, "run_attempt": 1, "commit": self.ran})
        self.assertEqual(cite_run.check(self.folder, self.now, self.root), said)

    def test_a_citing_run_is_never_cited_and_the_walk_goes_on_past_it(self):
        for job in self.host.held[2]:
            if job["name"] in SHARD_JOBS:
                job["conclusion"] = "skipped"
        self.assertEqual(self.find()["cited"]["run_id"], 1)

    def test_only_the_nearest_such_ancestor_is_looked_at(self):
        self.keep_other_inputs(2)
        self.refused("ran other inputs")

    def keep_other_inputs(self, number: int) -> None:
        for kernel in KERNELS:
            name = (number, f"mutation-receipt-{kernel}")
            receipt = json.loads(self.host.kept[name]["mutation-receipt.json"])
            self.host.kept[name] = {"mutation-receipt.json": json.dumps(receipt | {"inputs": "sha256:" + "0" * 64}).encode("utf-8")}

    def test_a_pull_request_cites_the_newest_push_to_main(self):
        self.host.listed["push"].reverse()
        self.assertEqual(self.find("pull_request")["cited"]["run_id"], 2)

    def test_a_manual_or_unknown_run_cites_nothing(self):
        for event in ("workflow_dispatch", "schedule", "an unnamed event"):
            self.refused("plants every defect itself", event)

    def test_a_run_is_no_candidate_unless_it_is_a_whole_successful_push_to_main_of_this_workflow(self):
        self.host.listed["push"].pop(0)
        good = copy.deepcopy(self.host.listed["push"][0])
        for name, value in (("path", ".github/workflows/other.yml"), ("event", "pull_request"), ("event", "workflow_dispatch"),
                            ("head_branch", "argo/some-branch"), ("status", "in_progress"), ("conclusion", "failure"),
                            ("repository", {"full_name": "someone/else"}), ("head_repository", {"full_name": "someone/else"})):
            with self.subTest(name=name, value=value):
                self.host.listed["push"][0] = good | {name: value}
                self.refused("no earlier push to main")

    def test_every_shard_and_both_summaries_must_have_succeeded(self):
        self.host.listed["push"].pop(0)
        for name in ("Rust planted defects (shard 8)", "JavaScript planted defects (shard 1)", *SUMMARIES):
            with self.subTest(name=name):
                kept = self.host.held[2]
                self.host.held[2] = [job for job in kept if job["name"] != name]
                self.refused("no earlier push to main")
                self.host.held[2] = [job | {"conclusion": "failure"} if job["name"] == name else job for job in kept]
                self.refused("no earlier push to main")
                self.host.held[2] = kept

    # What it ran

    def test_another_machine_or_another_input_is_not_cited_and_no_log_is_fetched(self):
        self.refused("ran other inputs", record=self.record(self.now, MACHINE | {"ImageVersion": "2"}))
        changed = self.commit("kernel/added.txt", "a file under a listed folder")
        self.refused("ran other inputs", record=self.record(changed))
        self.assertFalse([name for name in self.host.asked if name.startswith("plant-")])

    def test_shards_that_did_not_all_run_the_same_are_not_cited(self):
        name = (2, "mutation-receipt-rust")
        receipt = json.loads(self.host.kept[name]["mutation-receipt.json"])
        self.host.kept[name] = {"mutation-receipt.json": json.dumps(receipt | {"inputs": None}).encode("utf-8")}
        self.refused("ran other inputs: None")

    def test_an_artifact_that_is_gone_or_changed_is_not_cited(self):
        kept = dict(self.host.kept)
        for name in ("mutation-receipt-javascript", "plant-rust-3"):
            with self.subTest(gone=name):
                self.host.kept = {key: value for key, value in kept.items() if key != (2, name)}
                self.refused("has no " + name)
        self.host.kept = kept | {(2, "plant-rust-3"): {"shard-3.log": kept[2, "plant-rust-3"]["shard-3.log"].replace(b"rust 3", b"rust 4")}}
        self.refused("logs do not reconcile")
        self.host.kept = kept | {(2, "plant-rust-3"): {"shard-3.log": kept[2, "plant-rust-3"]["shard-3.log"].replace(b'["plan/3"]', b'["plan/3", "plan/8"]')}}
        self.refused("is not what its logs say")

    # Misses

    def test_a_completed_miss_on_main_withdraws_the_digest(self):
        for number, (event, line, output) in enumerate((
                ("push", "MISSED   a defect: the kit accepts a kernel with this defect", {}),
                ("workflow_dispatch", "MISLABELLED a defect: no scenario that says it covers x rejects it", {}),
                ("push", "MISSED by unit test (a test accepts it) a defect", {"finished": True}),
                ("push", "MISSED   a defect: accepted", {"unfinished": 1})), 10):
            with self.subTest(line=line, event=event):
                runs = copy.deepcopy(self.host.listed)
                self.fail(number, self.now, self.output(line, **output), event)
                self.refused("was missed, over the same inputs")
                self.host.listed = runs

    def test_a_miss_in_an_earlier_attempt_counts_though_the_run_then_succeeded(self):
        self.fail(10, self.old, self.output("MISSED   a defect: accepted"))
        self.host.listed["push"][-1] |= {"conclusion": "success", "run_attempt": 2}
        self.host.held[10] += [self.host.job(name, "success", attempt=2, started="2026-12-01T12:00:00Z") for name in SHARD_JOBS]
        self.refused("attempt 1 reported a planted defect that was missed")

    def test_a_job_a_rerun_only_lists_again_is_looked_at_under_the_attempt_that_ran_it(self):
        self.fail(10, self.old, self.output("UNFINISHED a defect: the judge stopped", unfinished=1))
        self.host.held[10] += [job | {"run_attempt": 2} for job in self.host.held[10]]
        self.assertEqual(self.find()["cited"]["run_id"], 2)

    def test_what_is_not_a_miss_over_this_digest_withdraws_nothing(self):
        miss = self.output("MISSED   a defect: accepted")
        unfinished = self.output("MISSED   a defect: accepted", "javascript", finished=False)
        other = self.commit("kernel/added.txt", "other files")
        for number, (what, change) in enumerate((
                ("only unfinished work", lambda n: self.fail(n, self.now, self.output("UNFINISHED a defect: stopped", unfinished=1))),
                ("a shard that stopped after a miss", lambda n: self.fail(n, self.now, miss.rsplit("\n", 2)[0] + "\n")),
                ("a runner that says it did not finish", lambda n: self.fail(n, self.now, unfinished)),
                ("another machine", lambda n: self.fail(n, self.now, miss, machine=MACHINE | {"node": "other"})),
                ("other files", lambda n: self.fail(n, other, miss)),
                ("a silent failure over other files", lambda n: self.fail(n, other, None)),
                ("a failure outside the planting", lambda n: self.fail(n, self.now, None, planting="skipped")),
                ("a shard stopped in the planting", lambda n: self.fail(n, self.now, None, planting="cancelled"))), 10):
            with self.subTest(what=what):
                runs = copy.deepcopy(self.host.listed)
                change(number)
                self.assertEqual(self.find()["cited"]["run_id"], 2)
                self.host.listed = runs

    def test_a_shard_no_machine_took_is_no_miss_and_one_that_cannot_tell_stops_the_citation(self):
        self.fail(10, self.now, None)
        self.refused("does not say what it found")
        self.host.held[10][0]["steps"] = []
        self.assertEqual(self.find()["cited"]["run_id"], 2)

    def test_a_miss_in_a_pull_requests_run_does_not_count(self):
        self.fail(10, self.now, self.output("MISSED   a defect: accepted"), "pull_request")
        self.host.listed["push"].append(self.host.listed.pop("pull_request")[0])
        self.assertEqual(self.find()["cited"]["run_id"], 2)

    # The citation, read again

    def test_a_citation_is_refused_for_another_commit_or_with_any_part_changed(self):
        said = self.find()
        file = self.folder / "citation.json"
        other = self.commit("kernel/added.txt", "other files")
        with self.assertRaisesRegex(NotCited, "made for another commit"):
            cite_run.check(self.folder, other, self.root)
        others = "sha256:" + "0" * 64
        for why, change in (("not of this commit's files", {"files": others}),
                            ("not of this commit's files", {"files": others, "inputs": shard_tree.inputs(others, MACHINE)}),
                            ("not of this commit's files", {"toolchain": MACHINE | {"node": "other"}}),
                            ("not of this commit's files", {"inputs": "sha256:" + "0" * 64}),
                            ("do not reconcile", {"cited": said["cited"] | {"commit": self.old}}),
                            ("does not name one attempt", {"cited": said["cited"] | {"run_id": 0}}),
                            ("does not name one attempt", {"cited": {"run_id": 2}}),
                            ("is not a citation", {"schema": "other"}), ("is not a citation", {"note": "more"})):
            with self.subTest(change=change):
                file.write_text(json.dumps(said | change), encoding="utf-8")
                with self.assertRaisesRegex(NotCited, why):
                    cite_run.check(self.folder, self.now, self.root)
        machine = MACHINE | {"node": "other"}
        file.write_text(json.dumps(said | self.record(self.now, machine)), encoding="utf-8")
        with self.assertRaisesRegex(NotCited, "ran other inputs"):
            cite_run.check(self.folder, self.now, self.root)

    def citing(self) -> None:
        """A finished run that cites run 2."""
        self.find()
        self.host.add(3, self.now, ended="skipped")
        self.host.held[3].append(self.host.job(LOOKUP, "success", started="2026-12-02T10:00:00Z"))

    def test_the_trace_asks_for_the_cited_run_again(self):
        self.citing()
        said = cite_run.recheck(self.folder, self.now, 3, self.host, self.root)
        self.assertEqual((said["id"], said["head_sha"], said["conclusion"]), (2, self.ran, "success"))
        good = copy.deepcopy(self.host.listed["push"][1])
        for change in ({"event": "workflow_dispatch"}, {"conclusion": "failure"}, {"head_branch": "other"}, {"path": "other.yml"}, {"head_sha": self.old}):
            with self.subTest(change=change):
                self.host.listed["push"][1] = good | change
                with self.assertRaisesRegex(NotCited, "the cited run is not"):
                    cite_run.recheck(self.folder, self.now, 3, self.host, self.root)

    def test_the_trace_refuses_a_miss_that_was_on_record_and_not_a_later_one(self):
        self.citing()
        self.fail(10, self.now, self.output("MISSED   a defect: accepted"))
        with self.assertRaisesRegex(NotCited, "was missed, over the same inputs"):
            cite_run.recheck(self.folder, self.now, 3, self.host, self.root)
        self.host.held[10][0]["completed_at"] = "2026-12-03T10:00:00Z"
        self.assertEqual(cite_run.recheck(self.folder, self.now, 3, self.host, self.root)["id"], 2)

    def test_the_trace_refuses_a_citing_run_that_never_looked(self):
        self.citing()
        self.host.held[3].pop()
        with self.assertRaisesRegex(NotCited, "no completed lookup"):
            cite_run.recheck(self.folder, self.now, 3, self.host, self.root)


if __name__ == "__main__":
    unittest.main()
