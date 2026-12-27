"""Tests of shard_tree.py: a small repository, its declared inputs, and what must not pass (decision 0067).

    python .github/site/test_shard_tree.py
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import shard_tree

MACHINE = {"ImageOS": "ubuntu26", "ImageVersion": "1", "cargo": "c", "node": "n", "python": "p", "rustc": "r"}
FILES = {"kernel/main.rs": "fn main() {}\n", "kernel/deep/part.rs": "// part\n", "tools/judge.py": "print()\n", "tools/other.py": "print()\n",
         "docs/read.md": "words\n"}
LISTED = {"directories": ["kernel"], "files": [shard_tree.LIST, "tools/judge.py"]}


class ShardTreeTests(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.work = pathlib.Path(held.name).resolve()
        self.root = self.work / "checkout"
        for name, text in FILES.items():
            self.write(name, text)
        self.git("init", "-q")
        self.commit(LISTED)
        measured = patch.object(shard_tree, "toolchain", return_value=MACHINE)
        measured.start()
        self.addCleanup(measured.stop)

    def git(self, *words):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.fileMode=true", *words],
                       cwd=self.root, check=True, capture_output=True)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def commit(self, listed=None):
        if listed is not None:
            self.write(shard_tree.LIST, json.dumps(listed))
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "a change")

    def build(self, name="tree"):
        return shard_tree.build(self.root, self.work / name)

    def test_the_tree_holds_the_listed_files_of_the_commit_and_nothing_else(self):
        self.write("kernel/main.rs", "not committed\n")
        self.write("kernel/untracked.rs", "not committed\n")
        self.build()
        tree = self.work / "tree"
        self.assertEqual(sorted(path.relative_to(tree).as_posix() for path in tree.rglob("*") if path.is_file()),
                         sorted([shard_tree.LIST, "kernel/deep/part.rs", "kernel/main.rs", "tools/judge.py"]))
        self.assertEqual((tree / "kernel/main.rs").read_text(encoding="utf-8"), FILES["kernel/main.rs"])

    def test_the_digest_follows_every_listed_file_and_the_machine_and_nothing_else(self):
        first = self.build()
        self.write("docs/read.md", "other words\n")
        self.write("tools/other.py", "print(1)\n")
        self.commit()
        same = self.build("same")
        self.assertEqual((first["files"], first["inputs"]), (same["files"], same["inputs"]))
        self.assertNotEqual(first["commit"], same["commit"])
        seen = {first["files"]}
        for number, change in enumerate((lambda: self.write("kernel/deep/part.rs", "// other\n"), lambda: self.write("kernel/new.rs", ""),
                                         lambda: self.write(shard_tree.LIST, json.dumps({**LISTED, "files": [*LISTED["files"], "tools/other.py"]})))):
            change()
            self.commit()
            seen.add(self.build(f"changed-{number}")["files"])
        self.assertEqual(len(seen), 4)
        with patch.object(shard_tree, "toolchain", return_value={**MACHINE, "ImageVersion": "2"}):
            other = self.build("image")
        last = self.build("last")
        self.assertEqual(other["files"], last["files"])
        self.assertNotEqual(other["inputs"], last["inputs"])

    @unittest.skipIf(os.name == "nt", "this file system keeps no mode")
    def test_the_digest_follows_the_mode(self):
        first = self.build()
        (self.root / "tools/judge.py").chmod(0o755)
        self.commit()
        self.assertNotEqual(first["files"], self.build("other")["files"])

    def test_a_list_that_says_more_or_other_than_the_commit_holds_is_refused(self):
        for listed in ({**LISTED, "files": [*LISTED["files"], "tools/gone.py"]}, {**LISTED, "directories": ["kernel", "gone"]},
                       {**LISTED, "files": [*LISTED["files"], "kernel/main.rs"]}, {"directories": ["kernel"]}, {**LISTED, "more": []}, ["directories", "files"], 5):
            with self.subTest(listed=listed):
                self.commit(listed)
                with self.assertRaises(shard_tree.Refused):
                    self.build()
                self.assertFalse((self.work / "tree").exists())
        self.commit(LISTED)
        with self.assertRaises(shard_tree.Refused):
            shard_tree.build(self.root, self.root / "tree")

    @unittest.skipIf(os.name == "nt", "a link needs a privilege here")
    def test_a_link_is_refused(self):
        (self.root / "kernel/link.rs").symlink_to("../docs/read.md")
        self.commit()
        with self.assertRaisesRegex(shard_tree.Refused, "link"):
            self.build()

    def test_a_tree_that_is_not_the_commits_is_refused(self):
        written = shard_tree.copy

        def careless(root, to):
            written(root, to)
            (to / "kernel/main.rs").write_text("other\n", encoding="utf-8")
        with patch.object(shard_tree, "copy", side_effect=careless), self.assertRaisesRegex(shard_tree.Refused, "not the files of the commit"):
            self.build()

    def command(self, *words) -> subprocess.CompletedProcess:
        """The script as the summaries start it: outside the checkout, on a machine that doesn't say what it is."""
        silent = {name.upper() for name in shard_tree.IMAGE}  # Windows tells no case in these names, and Python gives them in capitals there
        machine = {name: value for name, value in os.environ.items() if name.upper() not in silent}
        return subprocess.run([sys.executable, shard_tree.__file__, *map(str, words), "--checkout", str(self.root)], cwd=self.work, env=machine,
                              capture_output=True, text=True, check=False)

    def test_the_command_copies_the_checkout_it_is_given_and_measures_the_machine_only_for_a_record(self):
        ended = self.command("build", "one")
        self.assertEqual((ended.returncode, set(json.loads(ended.stdout))), (0, {"commit", "files"}), ended.stderr)
        self.assertEqual({path.relative_to(self.work / "one").as_posix() for path in (self.work / "one").rglob("*") if path.is_file()},
                         {shard_tree.LIST, "kernel/deep/part.rs", "kernel/main.rs", "tools/judge.py"})
        ended = self.command("build", "two", "--record", "inputs.json")
        self.assertEqual((ended.returncode, (self.work / "inputs.json").exists()), (1, False))
        self.assertIn("does not say its ImageOS", ended.stderr)

    def test_the_command_compares_with_the_commit_of_the_checkout_it_is_given(self):
        self.outcomes()
        ended = self.command("compare", self.places.parent / "full.json", self.places, "rust", 2)
        self.assertEqual(ended.returncode, 0, ended.stderr)
        self.assertEqual(json.loads(ended.stdout)["shards"], 2)

    def outcomes(self, change=None):
        """Two shards' outcomes and the report of the full checkout; `change` alters the second shard's pair."""
        judged = {"scenarios": {"cases": ["match    a", "match    b"], "report": {"scenarios": 2}}}
        folder = pathlib.Path(tempfile.mkdtemp(dir=self.work))
        record = self.build(folder.name + "-tree")
        for index in range(2):
            pair = {"inputs.json": dict(record), "judged.json": json.loads(json.dumps(judged))}
            if index == 1 and change:
                change(pair)
            place = folder / "outcomes" / f"shard-outcome-rust-{index}-1"
            place.mkdir(parents=True)
            for name, said in pair.items():
                (place / name).write_text(json.dumps(said), encoding="utf-8")
        (folder / "full.json").write_text(json.dumps(judged), encoding="utf-8")
        self.places = folder / "outcomes"
        return record, lambda count=2: shard_tree.compare(self.root, folder / "full.json", folder / "outcomes", "rust", count)

    def test_shards_that_report_what_the_full_checkout_does_are_the_same(self):
        record, compare = self.outcomes()
        self.assertEqual(compare(), {"kernel": "rust", "judges": 1, "shards": 2, "inputs": record["inputs"]})
        for count in (0, 1, 3):
            with self.subTest(count=count), self.assertRaises(shard_tree.Refused):
                compare(count)

    def test_the_last_attempt_of_a_shard_counts(self):
        def fewer(pair):
            pair["judged.json"]["scenarios"]["cases"] = []
        _, compare = self.outcomes(fewer)
        shutil.copytree(self.places / "shard-outcome-rust-0-1", self.places / "shard-outcome-rust-1-10")
        self.assertEqual(compare()["shards"], 2)
        shutil.copytree(self.places / "shard-outcome-rust-1-1", self.places / "shard-outcome-rust-1-11")
        with self.assertRaisesRegex(shard_tree.Refused, "shard-outcome-rust-1-11"):
            compare()

    def test_an_outcome_of_something_else_is_refused(self):
        for name in ("shard-outcome-rust-2-1", "shard-outcome-javascript-0-1", "shard-outcome-rust-0", "shard-outcome-rust-00-1"):
            with self.subTest(name=name):
                _, compare = self.outcomes()
                shutil.copytree(self.places / "shard-outcome-rust-0-1", self.places / name)
                with self.assertRaises(shard_tree.Refused):
                    compare()

    def test_shards_on_two_images_are_the_same_and_give_no_digest(self):
        def another(pair):
            machine = {**MACHINE, "ImageVersion": "2"}
            pair["inputs.json"] |= {"toolchain": machine, "inputs": shard_tree.inputs(pair["inputs.json"]["files"], machine)}
        self.assertIsNone(self.outcomes(another)[1]()["inputs"])

    def test_a_shard_that_saw_less_or_ran_something_else_is_refused(self):
        def fewer(pair):
            pair["judged.json"]["scenarios"] = {"cases": ["match    a"], "report": {"scenarios": 1}}

        def swapped(pair):
            pair["judged.json"]["scenarios"]["cases"] = ["match    a", "match    c"]
        for change in (fewer, swapped, lambda pair: pair["judged.json"].update(more={}), lambda pair: pair["judged.json"].clear(),
                       lambda pair: pair["inputs.json"].update(commit="0" * 40), lambda pair: pair["inputs.json"].update(files="sha256:" + "0" * 64),
                       lambda pair: pair["inputs.json"].update(inputs="sha256:" + "0" * 64)):
            with self.subTest(change=change), self.assertRaises(shard_tree.Refused):
                self.outcomes(change)[1]()

    def test_a_log_names_the_commit_and_the_inputs_before_the_catches(self):
        record = self.build()
        self.assertEqual(shard_tree.log(record, "{}\n"), f"source {record['commit']}\ninputs {record['inputs']}\n{{}}\n")


class ToolchainTests(unittest.TestCase):
    def test_an_unknown_part_is_refused(self):
        image = {"ImageOS": "ubuntu26", "ImageVersion": "1"}
        here = pathlib.Path(__file__).parent
        versions = {name: [shard_tree.sys.executable, "--version"] for name in shard_tree.VERSIONS}
        with patch.object(shard_tree, "VERSIONS", versions):
            with patch.dict(os.environ, image):
                self.assertEqual(set(shard_tree.toolchain(here)), {"ImageOS", "ImageVersion", *versions})
            for name in image:
                with self.subTest(name=name), patch.dict(os.environ, {**image, name: ""}), self.assertRaisesRegex(shard_tree.Refused, name):
                    shard_tree.toolchain(here)
            with patch.dict(os.environ, image), patch.dict(versions, node=["a-program-that-is-not-there"]), self.assertRaisesRegex(shard_tree.Refused, "node"):
                shard_tree.toolchain(here)


if __name__ == "__main__":
    unittest.main()
