"""Controls for citing a completed planted-defect run (decisions 0067 and 0089).

    python .github/site/test_cite_run.py
"""
from __future__ import annotations

import contextlib
import copy
import datetime
import io
import itertools
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock

import cite_run
import shard_tree
from cite_run import KERNELS, LOOKUP, SHARD_JOBS, SHARDS, SUMMARIES, NotCited
from kit_adequacy import reconcile_shards, select_shard, select_unit_shard

MACHINE = {"ImageOS": "test", "ImageVersion": "1", "cargo": "c", "node": "n", "python": "p", "rustc": "r"}
START, END = "2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z"
NUMBER = itertools.count(1)
SCRIPT = ".github/site/script.py"


def git(root: pathlib.Path, *words: str) -> str:
    """All commits are made in one second, as on a fast machine. So two that are the same in all else are one commit on every machine."""
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *words],
                          cwd=root, check=True, capture_output=True, text=True, env=os.environ | {"GIT_AUTHOR_DATE": START, "GIT_COMMITTER_DATE": START}).stdout.strip()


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


class Host(cite_run.History):
    """A host whose answers are plain data, so one of them can be made wrong at a time. What git says comes from a real repository."""

    def __init__(self, root: pathlib.Path):
        super().__init__(root)
        self.listed, self.held, self.kept = {"push": [], "workflow_dispatch": [], "pull_request": []}, {}, {}
        self.asked: list[str] = []
        self.merges: dict[str, list[str]] = {}
        self.pulls: dict[str, list[dict]] = {}

    def add(self, number: int, commit: str, event: str = "push", conclusion: str = "success", ended: str = "success", branch: str = "main") -> dict:
        run = {"id": number, "path": cite_run.WORKFLOW, "event": event, "head_branch": branch, "head_sha": commit, "status": "completed",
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

    def merged(self, commit):
        return self.merges.get(commit, [])

    def opened(self, branch):
        return self.pulls.get(branch, [])

    def run(self, number, attempt):
        return next(run for runs in self.listed.values() for run in runs if (run["id"], run["run_attempt"]) == (number, attempt))

    def jobs(self, number, attempt=None):
        return [job for job in self.held[number] if attempt in (None, job["run_attempt"])]

    def names(self, number):
        return [name for run, name in self.kept if run == number]

    def artifact(self, number, name):
        self.asked.append(name)
        if (number, name) not in self.kept:
            raise NotCited(f"run {number} has no {name}")
        return self.kept[number, name]


class CiteRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """What every test starts from is made once, because each call of git is a process to start."""
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.start = cls()
        cls.start.begin(pathlib.Path(work.name).resolve())

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = pathlib.Path(work.name).resolve()
        self.root = pathlib.Path(shutil.copytree(self.start.root, self.work / "checkout"))
        self.manifests, self.old, self.ran, self.now = self.start.manifests, self.start.old, self.start.ran, self.start.now
        self.host = Host(self.root)
        self.host.listed, self.host.held, self.host.kept = copy.deepcopy((self.start.host.listed, self.start.host.held, self.start.host.kept))

    def begin(self, work: pathlib.Path) -> None:
        self.work, self.root = work, work / "checkout"
        self.manifests = {}
        (self.root / ".github/site").mkdir(parents=True)
        for kernel, (_, _, path) in KERNELS.items():
            self.manifests[kernel] = {"defects": [{"name": f"{kernel} {n}", "witness": f"plan/{n}"} for n in range(9)],
                                      "unit_defects": [{"name": f"{kernel} unit", "unit_witness": "a test"}]}
            (self.root / path).parent.mkdir()
            (self.root / path).write_text(json.dumps(self.manifests[kernel]), encoding="utf-8")
        (self.root / shard_tree.LIST).write_text(json.dumps({"directories": ["kernel", "kernel2"], "files": [SCRIPT, shard_tree.LIST]}), encoding="utf-8")
        (self.root / SCRIPT).write_text("one\n", encoding="utf-8")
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
        git(self.root, "commit", "-q", "-m", f"{next(NUMBER)}: {text}")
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

    def shard_fails(self, number: int, commit: str, output: str | None, event: str = "push", machine: dict = MACHINE, branch: str = "main",
                    ran: str | None = None, **job) -> None:
        """A run whose first Rust shard failed and printed `output`, or kept nothing. `ran` is the commit it checked out, if that is another."""
        self.host.add(number, commit, event, "failure", branch=branch)
        self.host.held[number][0] = self.host.job("Rust planted defects (shard 1)", "failure", **job)
        if output is not None:
            self.host.kept[number, f"shard-outcome-rust-0-{job.get('attempt', 1)}"] = {
                "inputs.json": json.dumps(self.record(ran or commit, machine)).encode("utf-8"), "output.log": output.encode("utf-8")}

    def output(self, line: str, kernel: str = "rust", **changed) -> str:
        return f"caught   another\n{line}\n{json.dumps(closing(kernel, self.manifests[kernel], 0, shard_caught=False, **changed))}\n"

    def find(self, event: str = "push", record: dict | None = None, own: list[str] | None = None, citing: int = 99) -> dict:
        folder = self.work / f"cited-{len(list(self.work.iterdir()))}"
        try:
            said = cite_run.find(record or self.record(self.now), event, folder, self.host, citing, self.root, own)
        except NotCited:
            self.assertFalse(folder.exists(), "a refused citation left something to use")
            raise
        self.folder = folder
        return said

    def refused(self, why: str, event: str = "push", record: dict | None = None, own: list[str] | None = None, citing: int = 99) -> None:
        with self.assertRaisesRegex(NotCited, why):
            self.find(event, record, own, citing)

    def on_branch(self, name: str, text: str, branch: str = "topic") -> str:
        """One more commit on a branch, which starts where main stands. The checkout is on main again afterwards."""
        there = git(self.root, "branch", "--list", branch)
        git(self.root, "checkout", "-q", *([] if there else ["-b"]), branch)
        head = self.commit(name, text)
        git(self.root, "checkout", "-q", "main")
        return head

    def trial_merge(self, head: str) -> str:
        """What the host makes and tests for a pull request: a merge of its head with main as it stands, which no branch holds."""
        tree = git(self.root, "merge-tree", "--write-tree", "main", head)
        return git(self.root, "commit-tree", tree, "-p", "main", "-p", head, "-m", "a test merge")

    def planted(self, name: str = "kernel/added.txt", text: str = "a change to a listed file", number: int = 3, branch: str = "topic") -> tuple[str, str]:
        """A pull request from `branch`, and its run, which planted its own defects: the head, and the test merge it ran."""
        head = self.on_branch(name, text, branch)
        ran = self.trial_merge(head)
        self.host.pulls[branch] = [{"base": "main", "moved": False, "created_at": "2026-12-01T00:00:00Z"}]
        self.host.add(number, head, "pull_request", branch=branch)
        self.keep(number, ran)
        return head, ran

    def merge(self, branch: str = "topic") -> dict:
        """The commit that merges `branch` into main, as the record a run of it starts from."""
        git(self.root, "merge", "-q", "--no-ff", "-m", f"merge {branch}", branch)
        commit = git(self.root, "rev-parse", "HEAD")
        self.host.merges[commit] = [branch]
        return self.record(commit)

    # Which run

    def test_a_push_cites_its_nearest_ancestor_that_planted_its_own_defects(self):
        said = self.find()
        self.assertEqual(said["cited"], {"run_id": 2, "run_attempt": 1, "commit": self.ran, "head": self.ran})
        self.assertEqual(cite_run.check(self.folder, self.now, self.root), said)

    def test_a_citing_run_is_never_cited_and_the_walk_goes_on_past_it(self):
        for job in self.host.held[2]:
            if job["name"] in SHARD_JOBS:
                job["conclusion"] = "skipped"
        self.assertEqual(self.find()["cited"]["run_id"], 1)

    def test_a_push_never_cites_another_run_of_its_own_commit(self):
        self.host.add(3, self.now)
        self.keep(3, self.now)
        self.assertEqual(self.find()["cited"]["run_id"], 2)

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
                self.refused("no earlier run")

    def test_a_run_whose_earlier_attempt_planted_the_defects_itself_cites_nothing(self):
        """What counts them would find its shards beside the cited ones, and refuse a run with which nothing is wrong (issue 481)."""
        self.host.kept[99, "provider-evidence-linux"] = {}
        self.assertEqual(self.find()["cited"]["run_id"], 2)
        for name in ("plant-rust-0", "plant-javascript-7", "shard-outcome-javascript-3-1"):  # the last is all that a failed shard leaves
            with self.subTest(name=name), unittest.mock.patch.dict(self.host.kept, {(99, name): {}}):
                self.refused("an earlier attempt of this run planted the defects itself")

    def test_every_shard_and_both_summaries_must_have_succeeded(self):
        self.host.listed["push"].pop(0)
        for name in ("Rust planted defects (shard 8)", "JavaScript planted defects (shard 1)", *SUMMARIES):
            with self.subTest(name=name):
                kept = self.host.held[2]
                self.host.held[2] = [job for job in kept if job["name"] != name]
                self.refused("no earlier run")
                failed = [job | {"conclusion": "failure"} if job["name"] == name else job for job in kept]
                self.host.held[2] = failed
                self.refused("no earlier run")
                self.host.held[2] = [next(job for job in failed if job["name"] == name), *kept]
                self.refused("no earlier run")
                self.host.held[2] = kept

    def test_a_push_whose_receipts_name_another_commit_is_not_cited(self):
        self.host.kept |= {(2, name): held for (number, name), held in self.host.kept.items() if number == 1}
        self.refused("do not reconcile")

    # A pull request's run

    def test_a_push_cites_what_the_pull_request_it_merges_had_run(self):
        head, ran = self.planted()
        merged = self.merge()
        said = self.find(record=merged)
        self.assertEqual(said["cited"], {"run_id": 3, "run_attempt": 1, "commit": ran, "head": head})
        self.assertEqual(cite_run.check(self.folder, merged["commit"], self.root), said)

    def test_the_newest_run_of_a_pull_request_that_planted_its_own_defects_is_the_one(self):
        self.planted()
        head, ran = self.planted("notes.md", "a page that no shard reads", 4)
        for job in self.host.held[self.host.add(5, self.on_branch("notes.md", "accepted"), "pull_request", branch="topic")["id"]]:
            if job["name"] in SHARD_JOBS:
                job["conclusion"] = "skipped"
        self.assertEqual(self.find(record=self.merge())["cited"], {"run_id": 4, "run_attempt": 1, "commit": ran, "head": head})

    def test_a_pull_request_cites_its_own_earlier_run_and_only_when_it_goes_into_main(self):
        self.planted()
        record = self.record(self.trial_merge(self.on_branch("notes.md", "accepted")))
        self.assertEqual(self.find("pull_request", record, ["topic"])["cited"]["run_id"], 3)
        self.refused("no earlier run", "pull_request", record, [])

    def test_a_second_run_of_the_same_head_cites_the_first_over_the_same_merge(self):
        """As when a pull request is closed and opened again, or was a draft for a while."""
        _, ran = self.planted()
        said = self.find("pull_request", self.record(ran), ["topic"])
        self.assertEqual((said["cited"]["run_id"], said["cited"]["commit"]), (3, said["commit"]))

    def test_a_run_from_another_branch_with_the_same_head_is_not_the_pull_requests(self):
        head, ran = self.planted()
        self.host.pulls["other"] = self.host.pulls["topic"]
        self.host.add(4, head, "pull_request", branch="other")
        self.keep(4, ran)
        self.assertEqual(self.find(record=self.merge())["cited"]["run_id"], 3)

    def test_the_host_is_asked_only_about_commits_that_merged_a_branch(self):
        self.planted()
        merged, asked = self.merge(), []
        with unittest.mock.patch.object(self.host, "merged", lambda commit: asked.append(commit) or ["topic"]):
            self.find(record=self.record(self.commit("notes.md", "four")))
        self.assertEqual(asked, [merged["commit"]])

    def test_a_push_nearer_than_the_merge_comes_before_the_pull_requests_run(self):
        self.planted()
        self.merge()
        prose = self.commit("notes.md", "four")
        self.host.add(5, prose)
        self.keep(5, prose)
        self.assertEqual(self.find(record=self.record(self.commit("notes.md", "five")))["cited"]["run_id"], 5)

    def test_a_later_merge_of_prose_cites_it_too_while_mains_own_run_goes_on(self):
        self.planted()
        self.host.add(4, self.merge()["commit"])
        self.host.listed["push"][-1] |= {"status": "in_progress", "conclusion": None}
        self.assertEqual(self.find(record=self.record(self.commit("notes.md", "four")))["cited"]["run_id"], 3)

    def test_prose_that_main_gained_meanwhile_does_not_matter(self):
        self.planted()
        self.commit("other.md", "a page that no shard reads")
        self.assertEqual(self.find(record=self.merge())["cited"]["run_id"], 3)

    def test_a_listed_file_that_main_changed_meanwhile_may_be_missing_from_the_run(self):
        self.planted()
        self.commit("kernel2/other.txt", "main's own change")
        self.refused("run 3 .*git does not show", record=self.merge())

    def test_a_conflict_in_prose_that_the_branch_has_settled_since_does_not_matter(self):
        self.on_branch("notes.md", "the branch's words")
        self.planted()
        self.commit("notes.md", "main's words")
        git(self.root, "checkout", "-q", "topic")
        git(self.root, "merge", "-q", "-X", "ours", "-m", "main merged in", "main")
        git(self.root, "checkout", "-q", "main")
        self.assertEqual(self.find(record=self.merge())["cited"]["run_id"], 3)

    def test_a_conflict_in_a_listed_file_with_a_commit_the_run_can_have_met_shows_nothing(self):
        self.planted()
        self.commit("kernel/added.txt", "another text")
        git(self.root, "rm", "-q", "kernel/added.txt")
        git(self.root, "commit", "-q", "-m", "taken back")
        self.refused("run 3 .*git does not show", record=self.merge())

    def test_a_pull_request_cannot_vouch_for_itself_with_a_changed_script_of_the_site(self):
        self.planted(SCRIPT, "two\n")
        self.refused("run 3 .*git does not show", record=self.merge())
        self.refused("run 3 .*git does not show", record=self.record(self.commit("notes.md", "four")))

    def test_the_same_change_to_a_script_made_on_main_meanwhile_does_not_help(self):
        self.planted(SCRIPT, "two\n")
        (self.root / "notes.md").write_text("not the same commit as the branch's", encoding="utf-8")
        self.commit(SCRIPT, "two\n")
        self.refused("run 3 .*git does not show", record=self.merge())

    def take_away(self, name: str, branch: str = "main") -> str:
        git(self.root, "checkout", "-q", branch)
        git(self.root, "rm", "-q", name)
        git(self.root, "commit", "-q", "-m", f"{next(NUMBER)}: {name} goes")
        head = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-q", "main")
        return head

    def test_a_run_that_held_a_file_which_the_branch_took_away_again_is_not_cited(self):
        """Such a file can stand in for a module that a step of that run loads, and then its success says nothing."""
        self.on_branch("kernel/added.txt", "a change to a listed file")
        self.planted(".github/site/argparse.py", "nobody lists this one")
        head = self.take_away(".github/site/argparse.py", "topic")
        self.refused("run 3 .*it held '.github/site/argparse.py'", "pull_request", self.record(self.trial_merge(head)), ["topic"])
        self.refused("run 3 .*it held '.github/site/argparse.py'", record=self.merge())

    def test_a_new_file_that_main_took_in_does_not_matter_though_main_may_drop_it_later(self):
        self.on_branch("kernel/added.txt", "a change to a listed file")
        self.planted("page.md", "a new page")
        self.assertEqual(self.find(record=self.merge())["cited"]["run_id"], 3)
        self.assertEqual(self.find(record=self.record(self.take_away("page.md")))["cited"]["run_id"], 3)

    def test_a_file_that_main_itself_has_taken_away_meanwhile_does_not_matter(self):
        self.commit("page.md", "a page of main")
        self.planted()
        self.take_away("page.md")
        self.assertEqual(self.find(record=self.merge())["cited"]["run_id"], 3)

    def test_a_run_that_can_have_met_another_branch_than_main_is_not_cited(self):
        self.planted()
        merged, main = self.merge(), self.host.pulls["topic"][0]
        for what, opened in (("another base", [main | {"base": "other"}]), ("a base that was changed", [main | {"moved": True}]),
                             ("an earlier pull request elsewhere", [main | {"base": "other"}, main]), ("no pull request at all", []),
                             ("only one opened later", [main | {"created_at": "2026-12-02T00:00:00Z"}])):
            with self.subTest(what=what):
                self.host.pulls["topic"] = opened
                self.refused("run 3 .*another branch than main", record=merged)
        self.host.pulls["topic"] = [main, main | {"base": "other", "created_at": "2026-12-02T00:00:00Z"}]
        self.assertEqual(self.find(record=merged)["cited"]["run_id"], 3)

    def test_only_runs_of_a_pull_request_that_the_commit_merged_are_looked_at(self):
        self.planted()
        merged = self.merge()
        self.host.merges.clear()
        self.refused("no earlier run", record=merged)

    def test_a_squashed_pull_request_leaves_nothing_to_cite(self):
        self.planted()
        git(self.root, "merge", "-q", "--squash", "topic")
        git(self.root, "commit", "-q", "-m", "squashed")
        commit = git(self.root, "rev-parse", "HEAD")
        self.host.merges[commit] = ["topic"]
        self.refused("no earlier run", record=self.record(commit))

    def test_a_branch_that_is_used_again_after_its_merge_has_runs_that_met_a_later_main(self):
        self.planted()
        self.merge()
        self.planted("notes.md", "the next pull request from this branch", 4)
        self.assertEqual(self.find(record=self.record(self.commit("other.md", "main goes on")))["cited"]["run_id"], 3)

    def test_a_pull_requests_run_needs_the_same_facts_as_a_push(self):
        self.planted()
        merged, good = self.merge(), copy.deepcopy(self.host.listed["pull_request"][0])
        for name, value in (("path", ".github/workflows/other.yml"), ("event", "pull_request_target"), ("status", "in_progress"), ("conclusion", "failure"),
                            ("repository", {"full_name": "someone/else"}), ("head_repository", {"full_name": "someone/else"})):
            with self.subTest(name=name, value=value):
                self.host.listed["pull_request"][0] = good | {name: value}
                self.refused("no earlier run", record=merged)
        self.host.listed["pull_request"][0] = good
        self.host.held[3].pop()
        self.refused("no earlier run", record=merged)

    def test_a_pull_requests_run_on_another_machine_is_not_cited(self):
        self.planted()
        self.refused("ran other inputs", record=self.merge() | self.record(git(self.root, "rev-parse", "HEAD"), MACHINE | {"ImageVersion": "2"}))

    def test_a_miss_in_any_run_of_the_pull_request_over_these_files_counts(self):
        head, ran = self.planted()
        still_open = self.on_branch("kernel/added.txt", "a change to a listed file", "open")
        self.misses(4, head, ran)
        merged = self.merge()
        self.refused("was missed, over the same inputs", record=merged)
        miss = self.output("MISSED   a defect: accepted")
        for what, change in (("another machine", {"commit": head, "machine": MACHINE | {"node": "other"}}), ("a pull request that is still open", {"commit": still_open, "branch": "open"})):
            with self.subTest(what=what):
                self.host.listed["pull_request"].pop()
                self.shard_fails(4, output=miss, event="pull_request", **({"branch": "topic", "ran": ran} | change))
                self.assertEqual(self.find(record=merged)["cited"]["run_id"], 3)

    def misses(self, number: int, head: str, ran: str, branch: str = "topic") -> None:
        """A run of a pull request in which a planted defect was missed."""
        self.shard_fails(number, head, self.output("MISSED   a defect: accepted"), "pull_request", branch=branch, ran=ran)

    def ends_well(self, number: int) -> None:
        """The same run again, and now all its shards succeed."""
        next(run for run in self.host.listed["pull_request"] if run["id"] == number).update(conclusion="success", run_attempt=2)
        self.host.held[number] += [self.host.job(name, "success", attempt=2, started="2026-12-01T12:00:00Z") for name in SHARD_JOBS]

    def brought_back(self) -> dict:
        """main goes on to other files, and another pull request brings the first ones back: the last commit, as its run records it."""
        self.commit("kernel/added.txt", "other files for a while")
        self.planted(number=7, branch="again")
        return self.merge("again")

    def test_a_miss_counts_though_main_held_other_files_in_between(self):
        def another_head(head, ran):
            self.misses(4, head, ran)
            self.on_branch("kernel/added.txt", "what the pull request then brought")

        def silent_elsewhere(head, ran):
            head = self.on_branch("kernel/added.txt", "what the pull request then brought")
            self.shard_fails(4, head, None, "pull_request", branch="topic")

        def from_a_fork(head, ran):
            self.misses(4, head, ran)
            next(run for run in self.host.listed["pull_request"] if run["id"] == 4)["head_repository"] = {"full_name": "somebody/else"}
        for what, before, why in (("no miss", lambda head, ran: None, None),
                                  ("a miss", lambda head, ran: self.misses(4, head, ran), "run 4, attempt 1 reported"),
                                  ("a miss in the pull request of a fork, which is never cited", from_a_fork, "run 4, attempt 1 reported"),
                                  ("a miss, and then all caught", lambda head, ran: (self.misses(4, head, ran), self.ends_well(4)), "run 4, attempt 1 reported"),
                                  ("a miss at an earlier head than the merged one", another_head, "run 4, attempt 1 reported"),
                                  ("a failure that says nothing, over other files", silent_elsewhere, None),
                                  ("a run that ended well at once is not asked for its jobs", lambda head, ran: (self.host.add(4, head, "pull_request", branch="topic"), self.host.held.pop(4)), None)):
            with self.subTest(what=what), tempfile.TemporaryDirectory() as work:
                self.begin(pathlib.Path(work).resolve())
                before(*self.planted())
                self.merge()
                last = self.brought_back()
                if why:
                    self.refused(why, record=last)
                else:
                    self.assertEqual(self.find(record=last)["cited"]["run_id"], 7)

    def test_a_miss_counts_over_files_that_only_the_merge_had(self):
        def text(first: str, last: str) -> str:
            return "\n".join([first, *map(str, range(20)), last])
        self.commit("kernel/long.txt", text("old", "old"))
        head = self.on_branch("kernel/long.txt", text("old", "new"))
        self.commit("kernel/long.txt", text("new", "old"))
        self.misses(4, head, self.trial_merge(head))
        merged = self.merge()["commit"]
        self.host.add(5, merged)  # main's own run over the same files caught them all
        self.keep(5, merged)
        last = self.record(self.commit("notes.md", "prose"))
        self.refused("run 4, attempt 1 reported", record=last)
        self.host.listed["pull_request"].clear()
        self.assertEqual(self.find(record=last)["cited"]["run_id"], 5)

    def test_a_miss_counts_whichever_commit_of_main_the_run_met(self):
        head, ran = self.planted()
        self.misses(4, head, ran)
        self.commit("kernel2/other.txt", "main's own change, before it merges the branch")
        self.merge()
        git(self.root, "rm", "-q", "kernel2/other.txt")
        git(self.root, "commit", "-q", "-m", "and taken back after it")
        self.host.add(5, git(self.root, "rev-parse", "HEAD"))
        self.keep(5, git(self.root, "rev-parse", "HEAD"))
        self.refused("run 4, attempt 1 reported", record=self.record(self.commit("notes.md", "prose")))

    def test_a_miss_counts_in_the_run_of_a_head_that_main_took_as_it_is(self):
        """A pull request can also end by a push of its very head to main. No commit merges it then."""
        head, ran = self.planted()
        self.misses(4, head, ran)
        git(self.root, "merge", "-q", "--ff-only", "topic")
        self.host.add(5, head)
        self.keep(5, head)
        last = self.record(self.commit("notes.md", "prose"))
        self.refused("run 4, attempt 1 reported", record=last)
        self.host.listed["pull_request"].pop()
        self.assertEqual(self.find(record=last)["cited"]["run_id"], 5)

    def test_nothing_is_cited_where_main_was_moved_onto_a_branch_that_had_merged_it(self):
        """What main pointed to before then stands beside its line. So git's first parents don't name what the run met, and its miss would stay unseen."""
        head = self.planted()[0]
        self.host.add(5, self.commit("kernel2/other.txt", "main's own change"))
        self.misses(4, head, self.trial_merge(head))
        git(self.root, "checkout", "-q", "topic")
        git(self.root, "merge", "-q", "-m", "main merged in", "main")
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--ff-only", "topic")
        moved = git(self.root, "rev-parse", "HEAD")
        self.host.add(6, moved)
        self.keep(6, moved)
        self.refused("main once pointed to", record=self.record(self.commit("notes.md", "prose")))

    def test_a_newer_run_of_main_does_not_matter(self):
        """Main goes on while a commit is looked up, and it has gone on when the trace of that commit is made. That is not beside its line."""
        newer = self.commit("notes.md", "later")
        git(self.root, "checkout", "-q", "--detach", self.now)
        self.host.add(9, newer)
        self.citing()
        self.assertEqual(json.loads((self.folder / "citation.json").read_text(encoding="utf-8"))["cited"]["run_id"], 2)
        self.assertEqual(cite_run.recheck(self.folder, self.now, 3, self.host, self.root)["id"], 2)

    def lists(self, *more: str) -> str:
        """The list with more files in it, one to a line, so that two sides can add to it far enough apart."""
        return json.dumps({"directories": ["kernel", "kernel2"], "files": [SCRIPT, *more, shard_tree.LIST]}, indent=1) + "\n"

    def test_a_merge_whose_list_cannot_be_read_had_other_files_and_the_lookup_goes_on(self):
        """The branch settles its list when it takes main in. Until then no shard ran, and a run that failed says nothing about these files."""
        many = [f"notes/{number}.md" for number in range(9)]
        for what, ours, theirs in (("a conflict in the list", self.lists(*many, "notes/a.md"), self.lists(*many, "notes/b.md")),
                                   ("a file listed twice", self.lists("notes/a.md", *many), self.lists(*many, "notes/a.md")),
                                   ("a listed file that main has taken away", self.lists("notes/a.md", *many), None)):
            with self.subTest(what=what), tempfile.TemporaryDirectory() as work:
                self.begin(pathlib.Path(work).resolve())
                (self.root / "notes").mkdir()
                for name in (*many, "notes/a.md", "notes/b.md"):
                    (self.root / name).write_text(name, encoding="utf-8")
                self.commit(shard_tree.LIST, self.lists(*many))
                head = self.on_branch(shard_tree.LIST, ours)
                if theirs is None:
                    git(self.root, "rm", "-q", "notes/a.md")
                    git(self.root, "commit", "-q", "-m", "nothing here needs it")
                else:
                    self.commit(shard_tree.LIST, theirs)
                tree = cite_run.History(self.root)._merged("main", head)
                with self.assertRaises((shard_tree.Refused, ValueError)):
                    shard_tree.objects(self.root, tree)
                self.host.pulls["topic"] = [{"base": "main", "moved": False, "created_at": "2026-12-01T00:00:00Z"}]
                self.host.add(3, head, "pull_request", conclusion="failure", branch="topic")
                git(self.root, "checkout", "-q", "topic")
                git(self.root, "merge", "-q", "-s", "ours", "--no-commit", "main")
                (self.root / shard_tree.LIST).write_text(self.lists(*many), encoding="utf-8")
                self.commit("kernel/more.txt", "main merged in, and the list settled")
                git(self.root, "checkout", "-q", "main")
                merged = self.merge()["commit"]
                self.host.add(5, merged)
                self.keep(5, merged)
                self.assertEqual(self.find(record=self.record(self.commit("notes.md", "prose")))["cited"]["run_id"], 5)

    def test_a_run_met_only_what_main_held_before_it_first_took_the_head_in(self):
        self.shard_fails(4, self.planted()[0], None, "pull_request", branch="topic")
        self.merge()
        self.commit("kernel/added.txt", "other files, which that run never had")
        self.on_branch("notes.md", "the branch goes on and is merged once more")
        self.merge()
        self.planted("more.md", "a pull request over the files that main has now", number=7, branch="next")
        self.assertEqual(self.find(record=self.merge("next"))["cited"]["run_id"], 7)

    def test_what_main_and_the_head_have_alike_settles_the_question_without_a_merge(self):
        head, ran = self.planted()
        self.merge()
        self.commit("kernel/added.txt", "other files for a while")
        other = self.on_branch("notes.md", "a pull request that touches no listed file", "between")
        self.misses(4, other, self.trial_merge(other), "between")
        self.merge("between")
        self.planted(number=7, branch="again")
        last, merged = self.merge("again"), self.host._merged
        with unittest.mock.patch.object(self.host, "_merged", lambda base, head: self.fail("this merge says nothing new") if head == other else merged(base, head)):
            self.assertEqual(self.find(record=last)["cited"]["run_id"], 7)

    # What it ran

    def test_another_machine_or_another_input_is_not_cited_and_no_log_is_fetched(self):
        self.refused("ran other inputs", record=self.record(self.now, MACHINE | {"ImageVersion": "2"}))
        self.assertFalse([name for name in self.host.asked if name.startswith("plant-")])
        self.host.asked.clear()
        changed = self.commit("kernel/added.txt", "a file under a listed folder")
        self.refused("no earlier run", record=self.record(changed))
        self.assertFalse(self.host.asked)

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
                self.shard_fails(number, self.now, self.output(line, **output), event)
                self.refused("was missed, over the same inputs")
                self.host.listed = runs

    def test_a_miss_in_an_earlier_attempt_counts_though_the_run_then_succeeded(self):
        self.shard_fails(10, self.old, self.output("MISSED   a defect: accepted"))
        self.host.listed["push"][-1] |= {"conclusion": "success", "run_attempt": 2}
        self.host.held[10] += [self.host.job(name, "success", attempt=2, started="2026-12-01T12:00:00Z") for name in SHARD_JOBS]
        self.refused("attempt 1 reported a planted defect that was missed")

    def test_a_job_a_rerun_only_lists_again_is_looked_at_under_the_attempt_that_ran_it(self):
        self.shard_fails(10, self.old, self.output("UNFINISHED a defect: the judge stopped", unfinished=1))
        self.host.held[10] += [job | {"run_attempt": 2} for job in self.host.held[10]]
        self.assertEqual(self.find()["cited"]["run_id"], 2)

    def test_what_is_not_a_miss_over_this_digest_withdraws_nothing(self):
        miss = self.output("MISSED   a defect: accepted")
        unfinished = self.output("MISSED   a defect: accepted", "javascript", finished=False)
        other = self.commit("kernel/added.txt", "other files")
        for number, (what, change) in enumerate((
                ("only unfinished work", lambda n: self.shard_fails(n, self.now, self.output("UNFINISHED a defect: stopped", unfinished=1))),
                ("a shard that stopped after a miss", lambda n: self.shard_fails(n, self.now, miss.rsplit("\n", 2)[0] + "\n")),
                ("a runner that says it did not finish", lambda n: self.shard_fails(n, self.now, unfinished)),
                ("a last line that closes nothing", lambda n: self.shard_fails(n, self.now, miss.rsplit("\n", 2)[0] + '\n{"defect": "another"}\n')),
                ("another machine", lambda n: self.shard_fails(n, self.now, miss, machine=MACHINE | {"node": "other"})),
                ("other files", lambda n: self.shard_fails(n, other, miss)),
                ("a silent failure over other files", lambda n: self.shard_fails(n, other, None)),
                ("a failure outside the planting", lambda n: self.shard_fails(n, self.now, None, planting="skipped")),
                ("a shard stopped in the planting", lambda n: self.shard_fails(n, self.now, None, planting="cancelled"))), 10):
            with self.subTest(what=what):
                runs = copy.deepcopy(self.host.listed)
                change(number)
                self.assertEqual(self.find()["cited"]["run_id"], 2)
                self.host.listed = runs

    def test_a_shard_no_machine_took_is_no_miss_and_one_that_cannot_tell_stops_the_citation(self):
        self.shard_fails(10, self.now, None)
        self.refused("does not say what it found")
        self.host.held[10][0]["steps"] = []
        self.assertEqual(self.find()["cited"]["run_id"], 2)

    def test_a_miss_in_a_pull_requests_run_does_not_count(self):
        self.shard_fails(10, self.now, self.output("MISSED   a defect: accepted"), "pull_request")
        self.host.listed["push"].append(self.host.listed["pull_request"].pop())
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
                            ("does not name one attempt", {"cited": said["cited"] | {"head": "main"}}),
                            ("does not name one attempt", {"cited": {name: value for name, value in said["cited"].items() if name != "head"}}),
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

    def test_the_trace_refuses_an_answer_about_another_run_than_it_asked_for(self):
        self.citing()
        asked = self.host.run
        for change in ({"id": 9}, {"run_attempt": 2}, {"head_sha": self.old}):
            with self.subTest(change=change), unittest.mock.patch.object(self.host, "run", lambda *which, change=change: asked(*which) | change), \
                    self.assertRaisesRegex(NotCited, "not the attempt or the head the citation names"):
                cite_run.recheck(self.folder, self.now, 3, self.host, self.root)

    def name_the_head(self, head: str) -> None:
        path = self.folder / "citation.json"
        said = json.loads(path.read_text(encoding="utf-8"))
        said["cited"]["head"] = head
        path.write_text(json.dumps(said), encoding="utf-8")

    def test_the_trace_refuses_a_citation_that_names_another_head_than_the_run_had(self):
        self.citing()
        self.name_the_head("e" * 40)
        with self.assertRaisesRegex(NotCited, "or the head the citation names"):
            cite_run.recheck(self.folder, self.now, 3, self.host, self.root)

    def test_the_trace_refuses_a_push_that_did_not_run_its_own_head(self):
        self.citing()
        self.name_the_head(self.old)
        self.host.listed["push"][1]["head_sha"] = self.old
        with self.assertRaisesRegex(NotCited, "the cited run is not a successful one"):
            cite_run.recheck(self.folder, self.now, 3, self.host, self.root)

    def citing_a_pull_request(self) -> tuple[str, str]:
        """A finished run, number 4, that cites run 3 of the pull request it merges: the head of that one, and the commit."""
        head, _ = self.planted()
        commit = self.merge()["commit"]
        self.find(record=self.record(commit))
        self.host.add(4, commit, ended="skipped")
        self.host.held[4].append(self.host.job(LOOKUP, "success", started="2026-12-02T10:00:00Z"))
        return head, commit

    def test_the_trace_asks_again_for_a_pull_requests_run(self):
        head, commit = self.citing_a_pull_request()
        said = cite_run.recheck(self.folder, commit, 4, self.host, self.root)
        self.assertEqual((said["id"], said["event"], said["head_branch"], said["head_sha"]), (3, "pull_request", "topic", head))
        good, opened, merges = copy.deepcopy(self.host.listed["pull_request"][0]), self.host.pulls["topic"], dict(self.host.merges)
        for what, change in (("another head", lambda: self.host.listed["pull_request"].append(good | {"head_sha": self.old})),
                             ("a failure", lambda: self.host.listed["pull_request"].append(good | {"conclusion": "failure"})),
                             ("another base", lambda: self.host.pulls.update(topic=[opened[0] | {"base": "other"}])),
                             ("another pull request", lambda: self.host.merges.clear())):
            with self.subTest(what=what):
                self.host.listed["pull_request"].clear()
                change()
                self.host.listed["pull_request"] = self.host.listed["pull_request"] or [good]
                with self.assertRaisesRegex(NotCited, "the cited run is not"):
                    cite_run.recheck(self.folder, commit, 4, self.host, self.root)
                self.host.listed["pull_request"], self.host.pulls["topic"], self.host.merges = [good], opened, dict(merges)
        self.assertEqual(cite_run.recheck(self.folder, commit, 4, self.host, self.root)["id"], 3)

    def test_the_trace_refuses_where_main_once_pointed_beside_its_line(self):
        head, commit = self.citing_a_pull_request()
        self.host.add(8, head)
        with self.assertRaisesRegex(NotCited, f"main once pointed to {head}"):
            cite_run.recheck(self.folder, commit, 4, self.host, self.root)

    def test_the_trace_refuses_what_a_pull_requests_run_is_not(self):
        _, commit = self.citing_a_pull_request()
        asked, listed = self.host.run, self.host.listed["pull_request"]
        another = listed[0] | {"id": 5}
        self.host.held[5] = self.host.held[3]
        for what, answered, now in (("another event", {"event": "workflow_dispatch"}, listed), ("another workflow", {"path": "other.yml"}, listed),
                                    ("a run that is gone, though the pull request has another", {}, [another])):
            with self.subTest(what=what), unittest.mock.patch.object(self.host, "run", lambda *_, answered=answered: listed[0] | answered), \
                    unittest.mock.patch.dict(self.host.listed, pull_request=now), self.assertRaisesRegex(NotCited, "the cited run is not"):
                cite_run.recheck(self.folder, commit, 4, self.host, self.root)
        self.assertEqual(asked(3, 1), listed[0])

    def test_the_trace_judges_a_pull_requests_run_by_when_it_first_started(self):
        """Asked for one attempt, the host gives that attempt's time. Every attempt runs what the first one ran."""
        _, commit = self.citing_a_pull_request()
        main, asked = self.host.pulls["topic"][0], self.host.run
        self.host.pulls["topic"] = [main, main | {"base": "release", "created_at": "2026-12-01T05:00:00Z"}]  # the run began at three
        with unittest.mock.patch.object(self.host, "run", lambda *which: asked(*which) | {"created_at": "2026-12-01T07:00:00Z"}):
            self.assertEqual(cite_run.recheck(self.folder, commit, 4, self.host, self.root)["id"], 3)

    def test_the_trace_counts_what_was_on_record_at_the_last_lookup_that_succeeded(self):
        self.citing()
        self.shard_fails(10, self.now, self.output("MISSED   a defect: accepted"))
        self.host.held[10][0]["completed_at"] = "2026-12-03T10:00:00Z"
        self.host.held[3].append(self.host.job(LOOKUP, "failure", attempt=2, started="2026-12-04T10:00:00Z"))
        self.assertEqual(cite_run.recheck(self.folder, self.now, 3, self.host, self.root)["id"], 2)
        self.host.held[3][-1]["conclusion"] = "success"
        with self.assertRaisesRegex(NotCited, "was missed, over the same inputs"):
            cite_run.recheck(self.folder, self.now, 3, self.host, self.root)

    def test_the_trace_refuses_a_miss_that_was_on_record_and_not_a_later_one(self):
        self.citing()
        self.shard_fails(10, self.now, self.output("MISSED   a defect: accepted"))
        with self.assertRaisesRegex(NotCited, "was missed, over the same inputs"):
            cite_run.recheck(self.folder, self.now, 3, self.host, self.root)
        self.host.held[10][0]["completed_at"] = "2026-12-03T10:00:00Z"
        self.assertEqual(cite_run.recheck(self.folder, self.now, 3, self.host, self.root)["id"], 2)

    def test_the_trace_refuses_a_citing_run_that_never_looked(self):
        self.citing()
        self.host.held[3].pop()
        with self.assertRaisesRegex(NotCited, "no completed lookup"):
            cite_run.recheck(self.folder, self.now, 3, self.host, self.root)

    def test_the_jobs_of_a_run_that_did_not_succeed_are_not_asked_for(self):
        """They can't make it a candidate, there are many such runs, and one that is still going gets more jobs all the time."""
        for change in ({"conclusion": "failure"}, {"conclusion": "cancelled"}, {"status": "in_progress", "conclusion": None}):
            self.host.listed["push"][1] |= {"status": "completed"} | change
            with self.subTest(change=change), unittest.mock.patch.object(self.host, "jobs", wraps=self.host.jobs) as asked:
                self.assertEqual(cite_run.candidate("push", self.now, self.host, [])["id"], 1)
                self.assertEqual([call.args[0] for call in asked.call_args_list], [1])

    def test_a_name_that_is_no_text_hides_no_miss(self):
        """git takes any bytes for a name. A file that nobody listed changes nothing, whatever its name is."""
        here = subprocess.run(["git", "ls-tree", "-z", "main"], cwd=self.root, check=True, capture_output=True).stdout
        odd = f"100644 blob {git(self.root, 'rev-parse', 'main:notes.md')}\t".encode("ascii") + b"\xff.md\0"
        tree = subprocess.run(["git", "mktree", "-z"], cwd=self.root, check=True, capture_output=True, input=here + odd).stdout.decode("ascii").strip()
        head = git(self.root, "commit-tree", tree, "-p", "main", "-m", "a name that is no text")
        git(self.root, "branch", "topic", git(self.root, "commit-tree", "main^{tree}", "-p", head, "-m", "without it again"))
        self.shard_fails(5, head, self.output("MISSED   rust 0"), "pull_request", branch="topic", ran=self.trial_merge(head))
        self.refused("run 5, attempt 1 reported a planted defect that was missed", record=self.merge())

    # What git is asked, on its own

    def test_taken_names_what_came_from_a_branch_and_the_commit_that_merged_it(self):
        first = self.on_branch("kernel/added.txt", "one")
        self.commit("other.md", "main goes on")
        git(self.root, "checkout", "-q", "topic")
        git(self.root, "merge", "-q", "-m", "main merged in", "main")
        again = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-q", "main")
        merged = self.merge()["commit"]
        self.assertEqual(self.host.taken(self.commit("notes.md", "four")), {first: merged, again: merged})

    def test_met_names_the_commits_of_main_alone_not_those_of_other_branches(self):
        head = self.on_branch("kernel/added.txt", "one")
        for text in ("a", "b", "c"):
            self.on_branch("notes.md", text, "other")
        between = self.merge("other")["commit"]
        self.assertEqual(self.host.met(head, self.merge()["commit"]), [between, self.now])

    def test_a_commit_with_no_parent_shows_nothing(self):
        """Without this, an empty list of merges would leave no doubt about any of them."""
        with self.assertRaisesRegex(NotCited, "has no parent"):
            self.host.met(self.now, self.old)

    def test_a_merge_that_git_cannot_make_is_refused(self):
        with self.assertRaisesRegex(NotCited, "git cannot merge"):
            self.host._merged(self.now, "0" * 40)


class CommandTests(unittest.TestCase):
    """The program as the workflows start it."""

    def run_as(self, *words: str, **environment: str) -> int:
        with unittest.mock.patch.object(cite_run.sys, "argv", ["cite_run.py", *words]), unittest.mock.patch.dict(os.environ, environment), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cite_run.main()

    def test_it_ends_well_only_with_a_citation_that_holds(self):
        """Both summaries and the trace rest on this exit status alone. A lookup that finds nothing is no failure: the shards run."""
        with tempfile.TemporaryDirectory() as work, unittest.mock.patch.object(shard_tree, "load", return_value={}):
            for words, status in ((["check", work], 1), (["recheck", work, "3", f"{work}/facts.json"], 1), (["find", "record", work], 0)):
                for error in (NotCited("no"), KeyError("cited"), OSError("gone")):
                    with self.subTest(words=words[0], error=error), unittest.mock.patch.object(cite_run, words[0], side_effect=error):
                        self.assertEqual(self.run_as(*words, GITHUB_RUN_ID="7"), status)
                with self.subTest(words=words[0]), unittest.mock.patch.object(cite_run, words[0], return_value={"id": 1}):
                    self.assertEqual(self.run_as(*words, GITHUB_RUN_ID="7"), 0)
            (pathlib.Path(work) / "citation.json").write_text('{"cited": "a run"}', encoding="utf-8")
            self.assertEqual(self.run_as("check", work), 1)

    def test_only_a_pull_request_into_main_names_its_branch_as_its_own(self):
        for event, base, own in (("push", "", None), ("pull_request", "main", ["topic"]), ("pull_request", "other", [])):
            with self.subTest(event=event, base=base), unittest.mock.patch.object(shard_tree, "load", return_value={}), \
                    unittest.mock.patch.object(cite_run, "find", return_value={}) as found:
                self.run_as("find", "record", "folder", GITHUB_EVENT_NAME=event, GITHUB_BASE_REF=base, GITHUB_HEAD_REF="topic", GITHUB_RUN_ID="7")
                self.assertEqual((found.call_args.args[1], found.call_args.args[4], found.call_args.kwargs), (event, 7, {"root": cite_run.ROOT, "own": own}))

    def test_every_command_asks_git_about_the_checkout_it_is_given(self):
        """The workflow starts it in a tree of listed files, which is no repository."""
        with tempfile.TemporaryDirectory() as work, unittest.mock.patch.object(shard_tree, "load", return_value={}):
            root = pathlib.Path(work).resolve()
            git(root, "init", "-q", "-b", "main")
            git(root, "commit", "-q", "--allow-empty", "-m", "the only one")
            commit = git(root, "rev-parse", "HEAD")
            for words in (["check", "cited"], ["recheck", "cited", "3", f"{work}/facts.json"], ["find", "record", "cited"]):
                with self.subTest(words=words[0]), unittest.mock.patch.object(cite_run, words[0], return_value={}) as called:
                    self.assertEqual(self.run_as(*words, "--checkout", work, GITHUB_RUN_ID="7"), 0)
                    said = [*called.call_args.args, *called.call_args.kwargs.values()]
                    self.assertIn(pathlib.Path(work), said)
                    self.assertTrue(words[0] == "find" or commit in said)
                    self.assertTrue(all(each.root == pathlib.Path(work) for each in said if isinstance(each, cite_run.GitHub)))


class GitHubTests(unittest.TestCase):
    """What is asked of the host, and what is made of its answers."""

    def ask(self, said: dict):
        """A host that gives these answers by path, a page at a time, and fails on any other question."""
        def answer(path):
            asked, _, page = path.rpartition("per_page=100&page=")
            return json.dumps(said[asked.rstrip("?&")][100 * (int(page) - 1):100 * int(page)]).encode("utf-8")
        patched = unittest.mock.patch.object(cite_run, "github_api", answer)
        patched.start()
        self.addCleanup(patched.stop)
        return cite_run.GitHub()

    def test_a_pull_request_tells_whether_main_was_always_its_base(self):
        plain = [{"id": number, "event": "ready_for_review"} for number in range(100)]
        for events, moved in (([], False), (plain, False), ([*plain, {"id": 100, "event": "base_ref_changed"}], True), ([{"event": "automatic_base_change_succeeded"}], True),
                              ([{"event": "automatic_base_change_failed"}], False), ([{"event": "base_ref_force_pushed"}], True)):
            host = self.ask({"pulls?state=all&head=sloik:argo%2Ftopic": [{"number": 7, "created_at": "2026-12-01T10:00:00Z", "base": {"ref": "main"}}],
                             "issues/7/events": events})
            with self.subTest(events=events[-1:]):
                self.assertEqual(host.opened("argo/topic"), [{"created_at": "2026-12-01T10:00:00Z", "base": "main", "moved": moved}])

    def test_a_run_names_everything_it_has_kept(self):
        kept = [{"id": number, "name": f"plant-rust-{number}", "expired": False} for number in range(101)]
        with unittest.mock.patch.object(cite_run, "github_api", lambda path: json.dumps(
                {"total_count": 101, "artifacts": kept[100 * (int(path.rpartition("=")[2]) - 1):][:100]}).encode("utf-8")
                if path.startswith("actions/runs/7/artifacts?") else self.fail(path)):
            self.assertEqual(cite_run.GitHub().names(7), [each["name"] for each in kept])

    def test_a_listing_that_is_not_whole_is_refused(self):
        items = [{"id": number, "name": f"plant-rust-{number}"} for number in range(150)]
        for what, given, totals in (("whole", items, [150, 150]), ("one is missing", items[:149], [150, 150]), ("one is there twice", [*items[:149], items[0]], [150, 150]),
                                    ("one was deleted after the first page, and the next one fell between", [*items[:100], *items[101:]], [150, 149])):
            with self.subTest(what=what), unittest.mock.patch.object(cite_run, "github_api", lambda path, given=given, totals=totals: json.dumps(
                    {"total_count": totals[min(int(path[-1]), 2) - 1], "artifacts": given[100 * (int(path[-1]) - 1):][:100]}).encode("utf-8")):
                if what == "whole":
                    self.assertEqual(len(cite_run.GitHub().names(7)), 150)
                else:
                    with self.assertRaisesRegex(NotCited, "incomplete"):
                        cite_run.GitHub().names(7)

    def test_a_listing_that_changed_while_it_was_read_is_read_again(self):
        """A run that is still going gets more jobs all the time, and its last page then says another total than its first."""
        jobs = [{"id": number, "name": str(number)} for number in range(40)]
        for changes, readings, whole in ((0, 1, True), (1, 2, True), (2, 3, True), (3, 3, False)):
            first = []

            def answer(path: str, first: list = first, changes: int = changes) -> bytes:
                size, page = map(int, re.fullmatch(r"actions/runs/7/jobs\?filter=all&per_page=(\d+)&page=(\d+)", path).groups())
                first += [page] if page == 1 else []
                total = 39 if page == 1 and len(first) <= changes else 40
                return json.dumps({"total_count": total, "jobs": jobs[size * (page - 1):][:size]}).encode("utf-8")
            with self.subTest(changes=changes), unittest.mock.patch.object(cite_run, "github_api", answer):
                if whole:
                    self.assertEqual(cite_run.GitHub().jobs(7), jobs)
                else:
                    with self.assertRaisesRegex(NotCited, "incomplete"):
                        cite_run.GitHub().jobs(7)
                self.assertEqual(len(first), readings)

    def test_a_listing_that_says_no_total_is_read_until_two_readings_agree(self):
        """What goes away while it is read moves the items across the pages, and one of them falls between."""
        events = [{"id": number, "event": "labeled"} for number in range(150)]
        for what, changes, readings in (("nothing changes", 0, 2), ("one goes away after the first page", 1, 3), ("it never stays the same", 9, None)):
            first = []

            def answer(path: str, first: list = first, changes: int = changes) -> bytes:
                page = int(path.rpartition("=")[2])
                first += [page] if page == 1 else []
                gone = min(len(first) - (page == 1), changes)  # one more from the second page of each reading on
                return json.dumps(events[gone:][100 * (page - 1):][:100]).encode("utf-8")
            with self.subTest(what=what), unittest.mock.patch.object(cite_run, "github_api", answer):
                if readings:
                    self.assertEqual(cite_run.GitHub()._pages("issues/7/events"), events[changes:])
                    self.assertEqual(len(first), readings)
                else:
                    with self.assertRaisesRegex(NotCited, "changes each time"):
                        cite_run.GitHub()._pages("issues/7/events")

    def test_jobs_are_asked_for_in_small_pages(self):
        """A page of a hundred jobs takes the host about as long as it allows itself, and then it gives no answer."""
        jobs, asked = [{"id": number, "name": str(number)} for number in range(85)], []

        def answer(path: str) -> bytes:
            size, page = map(int, re.fullmatch(r"actions/runs/7/jobs\?filter=all&per_page=(\d+)&page=(\d+)", path).groups())
            asked.append(size)
            return json.dumps({"total_count": 85, "jobs": jobs[size * (page - 1):][:size]}).encode("utf-8")
        with unittest.mock.patch.object(cite_run, "github_api", answer):
            self.assertEqual(cite_run.GitHub().jobs(7), jobs)
        self.assertLessEqual(max(asked), 30)

    def test_an_artifact_is_read_only_if_it_is_the_one_that_was_uploaded(self):
        good = {"id": 5, "name": "plant-rust-0", "expired": False, "digest": shard_tree.sha256(b"zipped")}
        for what, kept, why in (("as it was", [good], None), ("expired", [good | {"expired": True}], "no single"), ("two of one name", [good, good | {"id": 6}], "no single"),
                                ("other bytes", [good | {"digest": shard_tree.sha256(b"else")}], "did not arrive"), ("no digest", [good | {"digest": None}], "did not arrive")):
            with self.subTest(what=what), unittest.mock.patch.object(cite_run, "github_api", lambda path, kept=kept: b"zipped" if path.endswith("/zip")
                    else json.dumps({"total_count": len(kept), "artifacts": kept}).encode("utf-8")), \
                    unittest.mock.patch.object(cite_run, "read_trace_members", lambda data: {"read": data}):
                if why is None:
                    self.assertEqual(cite_run.GitHub().artifact(7, "plant-rust-0"), {"read": b"zipped"})
                else:
                    with self.assertRaisesRegex(NotCited, why):
                        cite_run.GitHub().artifact(7, "plant-rust-0")

    def test_more_runs_than_the_host_lists_for_one_question_are_asked_for_in_parts(self):
        now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        def listing(made: list[dict]):
            asked = []
            def answer(path: str) -> bytes:
                which, first, last, page = re.fullmatch(r"actions/workflows/checks\.yml/runs\?(\S+)&created=(\S+)\.\.(\S+)&per_page=100&page=(\d+)", path).groups()
                asked.append(which)
                there = [run for run in made if first <= run["created_at"] <= last]
                return json.dumps({"total_count": len(there), "workflow_runs": there[:1000][100 * (int(page) - 1):][:100]}).encode("utf-8")
            return asked, unittest.mock.patch.object(cite_run, "github_api", answer)

        def made(number: int, hours: float) -> dict:
            return {"id": number, "created_at": (now - datetime.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        kept = [made(number, number / 2) for number in range(2, 2502)]  # two in an hour, back to 52 days ago
        asked, answers = listing([*kept, made(9999, 24 * cite_run.KEPT_DAYS + 1)])
        with answers:
            host = cite_run.GitHub()
            self.assertCountEqual([run["id"] for run in host.runs("pull_request")], [run["id"] for run in kept])
            self.assertEqual(set(asked), {"event=pull_request"})  # on whatever branch
            before = len(asked)
            self.assertEqual((len(host.runs("pull_request")), len(asked)), (2500, before))  # asked for once
        asked, answers = listing(kept[:5])
        with answers:
            self.assertEqual((len(cite_run.GitHub().runs("push")), asked), (5, ["event=push&branch=main"]))
        _, answers = listing([made(number, 5) for number in range(1001)])  # all in one second
        with answers, self.assertRaisesRegex(NotCited, "lists 1000"):
            cite_run.GitHub().runs("push")

    def test_only_a_merged_pull_request_of_this_repository_into_main_names_its_branch(self):
        merged = {"merge_commit_sha": "a" * 40, "merged_at": "2026-12-01T10:00:00Z", "base": {"ref": "main"},
                  "head": {"ref": "topic", "repo": {"full_name": cite_run.REPOSITORY}}}
        for change, branches in (({}, ["topic"]), ({"merge_commit_sha": "b" * 40}, []), ({"merged_at": None}, []), ({"base": {"ref": "other"}}, []),
                                 ({"head": {"ref": "topic", "repo": {"full_name": "somebody/dodona"}}}, []), ({"head": {"ref": "topic", "repo": None}}, [])):
            with self.subTest(change=change):
                self.assertEqual(self.ask({f"commits/{'a' * 40}/pulls": [merged | change]}).merged("a" * 40), branches)


if __name__ == "__main__":
    unittest.main()
