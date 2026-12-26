"""Tests of the Node test runner's provider (decision 0035).

    python3 providers/node-test/test_provider.py

The enumeration is tested on texts; the verdicts on what Node's runner really prints for a sample test file written
to a temporary folder, run by the command the provider describes. A verdict is never `passed` unless exactly the
named test ran and passed. A different or additional result invalidates the test evidence.

Planted defects (decision 0056) are tested the same two ways: their verdicts on TAP text Node 26 really printed,
kept below abridged, and end to end by running the runner the provider describes
on a small tree in a temporary folder.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import provider  # noqa: E402

sys.path.insert(0, str(HERE.parent.parent / "tools"))
import host  # noqa: E402  the host's rule for what a run's arguments may hold

SAMPLE = r"""const test = require('node:test');
const assert = require('node:assert');
test('passes', () => {});
test('passes too', () => {});
test('also passes', () => {});
test('fails', () => { assert.equal(1, 2); });
test('has (parens) and a.dot', () => {});
test('it\'s quoted', () => {});
test('outer', async (t) => { await t.test('inner', () => {}); });
test('skipped', { skip: true }, () => {});
"""


class Enumerate(unittest.TestCase):
    def test_literal_names_are_tests(self):
        names, rejected = provider.tests_in(SAMPLE)
        self.assertEqual(names, ["passes", "passes too", "also passes", "fails", "has (parens) and a.dot", "it's quoted", "outer", "skipped"])
        self.assertEqual(rejected, [])

    def test_what_cannot_be_named_is_rejected_never_guessed(self):
        text = "test(name, () => {});\ntest(`t`, () => {});\ntest('a#b', () => {});\ntest('a\\nb', () => {});\n" \
               "test('twice', () => {});\ntest('twice', () => {});\ntest('', () => {});\n"
        names, rejected = provider.tests_in(text)
        self.assertEqual(names, [])  # a name used twice is checked under neither copy
        self.assertEqual([r["code"] for r in rejected],
                         ["name-not-literal", "name-not-literal", "name-unreadable", "name-not-literal", "name-twice", "name-unreadable"])

    def test_nested_and_indented_calls_are_not_top_level_tests(self):
        names, _ = provider.tests_in("describe('d', () => {\n  test('inside', () => {});\n});\n")
        self.assertEqual(names, [])

    def test_each_obligation_reads_every_file_of_its_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "k").mkdir()
            (root / "k" / "test.js").write_text("test('a', () => {});\n", encoding="utf-8")
            (root / "k" / "lib.js").write_text("module.exports = 1;\n", encoding="utf-8")
            (root / "k" / "lib.test.js").write_text("test('b', () => {});\n", encoding="utf-8")
            here = pathlib.Path.cwd()
            try:
                import os
                os.chdir(root)
                got = provider.enumerate_obligations({"files": [
                    {"path": "k/test.js"}, {"path": "k/lib.js"}, {"path": "k/lib.test.js"},
                    {"path": "k/\ue000.js"}, {"path": "k/\U00010000.js"},
                ]})
            finally:
                os.chdir(here)
        self.assertEqual([o["name"] for o in got["obligations"]], ["k/lib.test.js::b", "k/test.js::a"])
        self.assertEqual(got["obligations"][1]["inputs"], ["k/lib.js", "k/lib.test.js", "k/test.js", "k/\U00010000.js", "k/\ue000.js"])


    def test_multiple_top_level_declarations_refuse_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "multiple.test.js").write_text("test('a', () => {});\ntest('b', () => {});\n", encoding="utf-8")
            (root / "uncertain.test.js").write_text("test('ordinary', () => {});\ntest(other, () => {});\n", encoding="utf-8")
            (root / "reserved.test.js").write_text("test('reserved.test.js', () => {});\n", encoding="utf-8")
            here = pathlib.Path.cwd()
            try:
                import os
                os.chdir(root)
                result = provider.enumerate_obligations({"files": [
                    {"path": "multiple.test.js"}, {"path": "uncertain.test.js"}, {"path": "reserved.test.js"}]})
            finally:
                os.chdir(here)
        self.assertEqual(result["obligations"], [])
        self.assertEqual(sorted(item["code"] for item in result["rejected"]), ["multiple-tests", "name-is-file", "name-not-literal"])


class Verdicts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def verdict(self, name: str, test: str, exit_status=None):
        test_path = self.root / "sample.test.js"
        test_path.write_text("const test = require('node:test');\nconst assert = require('node:assert');\n" + test,
                             encoding="utf-8")
        obligation = {"name": "sample.test.js::" + name, "config": {"file": "sample.test.js", "test": name}}
        run = provider.describe_run({"obligation": obligation, "inputs": [], "platform": {}, "tools": []})["next"]
        done = subprocess.run(["node", *run["args"]], cwd=self.root, capture_output=True, timeout=30)
        printed = self.root / "printed.txt"
        printed.write_bytes(done.stdout + done.stderr)
        report = {"captured_output": {"path": str(printed)}, "exit_status": done.returncode if exit_status is None else exit_status}
        return provider.interpret(obligation, report)["final"]

    def test_invocation_names_only_the_input_file_after_the_option_terminator(self):
        obligation = {"config": {"file": "nested/-sample.test.js", "test": "one / two ($)"}}
        run = provider.describe_run({"obligation": obligation, "inputs": [], "platform": {}, "tools": []})["next"]
        self.assertEqual(run["args"], ["--test", "--test-reporter=tap", "--", "nested/-sample.test.js"])

    def test_a_passing_test_passes(self):
        self.assertEqual(self.verdict("has (parens). / $", "test('has (parens). / $', () => {});")["verdict"], "passed")
        self.assertEqual(self.verdict("it's quoted", 'test("it\'s quoted", () => {});')["verdict"], "passed")

    def test_a_failing_test_fails(self):
        self.assertEqual(self.verdict("fails", "test('fails', () => assert.equal(1, 2));")["verdict"], "failed")

    def test_subtests_belong_to_their_test(self):
        test = "test('outer', async (t) => { await t.test('inner', () => {}); });"
        self.assertEqual(self.verdict("outer", test)["verdict"], "passed")

    def test_a_result_says_how_many_tests_ran(self):
        # Decision 0080: Node's own count, cases included. A test can print or throw the same words, but only above it.
        # A test that fails ends where it throws, so nobody knows what it would have looked at after that.
        forged = "1..9\\n# tests 9\\n# skipped 9"
        test = ("test('outer', async (t) => { console.log('" + forged + "'); await t.test('a', () => {}); "
                "await t.test('b', { skip: true }, () => {}); %s });")
        for end, verdict in (("", "passed"), ("throw new Error('x\\n" + forged + "');", "failed")):
            with self.subTest(verdict=verdict):
                final = self.verdict("outer", test % end)
                self.assertEqual((final["verdict"], final["reach"]), (verdict, {"finished": verdict == "passed", "stated": {"tests": 3, "skipped": 1}}))
        self.assertNotIn("reach", self.verdict("wanted", "test('other', () => {});"))

    def test_a_success_under_a_different_name_is_an_error(self):
        self.assertEqual(self.verdict("wanted", "test('other', () => {});")["verdict"], "error")

    def test_an_additional_top_level_result_is_an_error(self):
        test = "test('wanted', () => {});\n[0].forEach(() => test('other', () => {}));"
        self.assertEqual(self.verdict("wanted", test)["verdict"], "error")

    def test_file_level_output_cannot_pass_an_unregistered_test_of_the_same_name(self):
        comment = "/*\ntest('sample.test.js', () => {});\n*/\n"
        self.assertEqual(self.verdict("sample.test.js", comment)["verdict"], "error")

    def test_a_boolean_is_not_the_recorded_exit_status(self):
        valid = "test('passes', () => {});"
        self.assertEqual(self.verdict("passes", valid, exit_status=False)["verdict"], "error")

    def test_a_skipped_test_is_an_error(self):
        self.assertEqual(self.verdict("skipped", "test('skipped', { skip: true }, () => {});")["verdict"], "error")

    def test_a_result_and_an_exit_status_that_disagree_are_an_error(self):
        self.assertEqual(self.verdict("passes", "test('passes', () => {});", exit_status=1)["verdict"], "error")
        self.assertEqual(self.verdict("fails", "test('fails', () => assert.equal(1, 2));", exit_status=0)["verdict"], "error")


def enumerate_in(files: dict[str, str], listed: list[str] | None = None) -> dict:
    """Enumerate a binding of the `listed` files (default: all of `files`), written to a temporary folder."""
    import os
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")
        here = pathlib.Path.cwd()
        try:
            os.chdir(root)
            return provider.enumerate_obligations({"files": [{"path": p} for p in (files if listed is None else listed)]})
        finally:
            os.chdir(here)


def sidecar(*entries) -> str:
    import json
    return json.dumps(list(entries))


ENTRY = {"name": "off by one", "test": "adds", "file": "k/lib.js", "find": "a + b", "replace": "a + b + 1"}
TREE = {"k/add.test.js": "const add = require('./lib.js');\ntest('adds', () => {});\n",
        "k/lib.js": "module.exports = (a, b) => a + b;\n"}


class PlantedDefects(unittest.TestCase):
    """Enumeration of a test file's sidecar, `X.test.defects.json` (decision 0056)."""

    def test_a_well_formed_entry_is_a_planted_defect_of_its_test(self):
        got = enumerate_in({**TREE, "k/add.test.defects.json": sidecar(ENTRY)})
        self.assertEqual(got["rejected"], [])
        own, defect = got["obligations"]
        self.assertEqual(own["name"], "k/add.test.js::adds")
        self.assertEqual((own["expect"], "defect_of" in own), ("holds", False))
        self.assertEqual(defect["name"], "k/add.test.js::adds::defect:off by one")
        self.assertEqual(defect["kind"], "check")
        self.assertEqual(defect["expect"], "violated")
        self.assertEqual(defect["defect_of"], "k/add.test.js::adds")
        self.assertEqual(defect["config"], {"file": "k/add.test.js", "test": "adds", "defect": ENTRY})
        self.assertIn("k/add.test.defects.json", defect["inputs"])
        self.assertEqual(defect["inputs"], own["inputs"])

    def test_a_sidecar_is_never_a_test_file_and_a_plain_test_js_has_none(self):
        self.assertIsNone(provider.TEST_FILE.fullmatch("k/add.test.defects.json"))
        got = enumerate_in({"k/test.js": "test('adds', () => {});\n", "k/lib.js": "",
                            "k/test.defects.json": sidecar(ENTRY)})
        self.assertEqual([o["name"] for o in got["obligations"]], ["k/test.js::adds"])
        self.assertEqual(got["rejected"], [])

    def test_a_sidecar_that_is_not_one_array_or_repeats_a_name_is_rejected_whole(self):
        for text in ("{}", "not json", '"[]"', sidecar(ENTRY, dict(ENTRY, find="a")), '[{"name": "x", "name": "y"}]'):
            with self.subTest(text=text):
                got = enumerate_in({**TREE, "k/add.test.defects.json": text})
                self.assertEqual([o["name"] for o in got["obligations"]], ["k/add.test.js::adds"])
                self.assertEqual([(r["name"], r["code"]) for r in got["rejected"]],
                                 [("k/add.test.defects.json", "defects-malformed")])

    def test_an_entry_that_is_not_well_formed_is_rejected_with_its_reason(self):
        bad = [
            ("defect-malformed", "not an object"),
            ("defect-malformed", {k: v for k, v in dict(ENTRY, name="no replace").items() if k != "replace"}),
            ("defect-malformed", dict(ENTRY, name="extra", why="a sixth field")),
            ("defect-malformed", dict(ENTRY, name="")),
            ("defect-malformed", dict(ENTRY, name="a#b")),
            ("defect-malformed", dict(ENTRY, name="a\\b")),
            ("defect-malformed", dict(ENTRY, name="a:b")),
            ("defect-malformed", dict(ENTRY, name=7)),
            ("defect-malformed", dict(ENTRY, name="empty find", find="")),
            ("defect-malformed", dict(ENTRY, name="number replace", replace=1)),
            ("defect-malformed", dict(ENTRY, name="number test", test=1)),
            ("defect-malformed", dict(ENTRY, name="number file", file=1)),
            ("defect-test-unknown", dict(ENTRY, name="other test", test="subtracts")),
            ("defect-file-outside", dict(ENTRY, name="outside", file="k/elsewhere.js")),
            ("defect-file-outside", dict(ENTRY, name="unbound", file="k/unbound.js")),
        ]
        got = enumerate_in({**TREE, "k/unbound.js": "", "k/add.test.defects.json": sidecar(*[e for _, e in bad], ENTRY)},
                           listed=[*TREE, "k/add.test.defects.json"])
        self.assertEqual([r["code"] for r in got["rejected"]], [code for code, _ in bad])
        self.assertTrue(all(r["name"].startswith("k/add.test.defects.json:") for r in got["rejected"]))
        self.assertEqual(len({r["name"] for r in got["rejected"]}), len(bad))
        self.assertEqual([o["name"] for o in got["obligations"]],
                         ["k/add.test.js::adds", "k/add.test.js::adds::defect:off by one"])

    def test_a_sidecar_whose_test_is_absent_or_refused_names_an_unknown_test(self):
        for tree in ({"k/lib.js": TREE["k/lib.js"]},
                     {**TREE, "k/add.test.js": "test('adds', () => {});\ntest('subtracts', () => {});\n"},
                     {**TREE, "k/add.test.js": "const x = 1;\n"}):
            with self.subTest(tree=tree):
                got = enumerate_in({**tree, "k/add.test.defects.json": sidecar(ENTRY)})
                self.assertEqual([o for o in got["obligations"] if "defect_of" in o], [])
                self.assertIn(("k/add.test.defects.json:1", "defect-test-unknown"),
                              [(r["name"], r["code"]) for r in got["rejected"]])

    def test_a_sidecar_the_binding_does_not_match_is_never_read(self):
        got = enumerate_in({**TREE, "k/add.test.defects.json": "not json"}, listed=list(TREE))
        self.assertEqual(got["rejected"], [])
        self.assertEqual([o["name"] for o in got["obligations"]], ["k/add.test.js::adds"])
        self.assertNotIn("k/add.test.defects.json", got["obligations"][0]["inputs"])

    def test_a_find_that_does_not_occur_once_is_still_listed(self):
        for find in ("absent", "a"):
            with self.subTest(find=find):
                got = enumerate_in({**TREE, "k/add.test.defects.json": sidecar(dict(ENTRY, find=find))})
                self.assertEqual(got["rejected"], [])
                self.assertEqual(got["obligations"][1]["name"], "k/add.test.js::adds::defect:off by one")


class DefectRuns(unittest.TestCase):
    """The runner the provider describes, run for real on a tree like a binding's, with only its inputs present."""

    TEST = ("const test = require('node:test');\nconst assert = require('node:assert');\n"
            "const add = require('../lib/add.js');\ntest('adds', () => { assert.equal(add(1, 2), 3); });\n")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "work"
        self.files = {"k/tests/add.test.js": self.TEST, "k/lib/add.js": "module.exports = (a, b) => a + b; // sum\n"}

    def run_defect(self, unbound: dict[str, str] | None = None, **change) -> dict:
        """Run one planted defect; `unbound` files are written beside the binding's but are not among them."""
        import os
        entry = {**ENTRY, "file": "k/lib/add.js", **change}
        files = {**self.files, "k/tests/add.test.defects.json": sidecar(entry)}
        for path, text in {**files, **(unbound or {})}.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(text.encode("utf-8"))
        before = {p: (self.root / p).read_bytes() for p in files}
        here = pathlib.Path.cwd()
        try:
            os.chdir(self.root)
            listed = provider.enumerate_obligations({"files": [{"path": p} for p in files]})
            obligation, = [o for o in listed["obligations"] if "defect_of" in o]
            inputs = [{"path": p, "identity": "sha256:" + "0" * 64} for p in obligation["inputs"]]
            node = {"name": "node", "digest": "sha256:" + "1" * 64}
            platform = {"os": "linux", "arch": "x86_64"}
            run = provider.describe_run({"obligation": obligation, "inputs": inputs, "platform": platform,
                                         "tools": [node]})["next"]
        finally:
            os.chdir(here)
        # The host's own rules for a run description: it would refuse, for example, an argument that could name a
        # file and is not one of the run's inputs.
        host.check_run_description(run, {"tools": [{"name": "node", "constraint": ">=22"}]},
                                   {i["path"]: i["identity"] for i in inputs}, {"node": node["digest"]}, platform,
                                   set(obligation["specified_by"]))
        done = subprocess.run(["node", *run["args"]], cwd=self.root, capture_output=True, timeout=60)
        self.assertEqual({p: (self.root / p).read_bytes() for p in files}, before)  # the sources are never changed
        self.assertEqual(sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()),
                         sorted([*files, *(unbound or {})]))  # and nothing is left beside them
        printed = pathlib.Path(self.tmp.name) / "printed.txt"
        printed.write_bytes(done.stdout + done.stderr)
        return provider.interpret(obligation, {"captured_output": {"path": str(printed)}, "exit_status": done.returncode})["final"]

    def test_a_defect_run_carries_its_runner_and_names_only_its_inputs(self):
        import os
        obligation = {"name": "k/a.test.js::a::defect:d",
                      "config": {"file": "k/a.test.js", "test": "a", "defect": dict(ENTRY, test="a", name="d")}}
        inputs = [{"path": p, "identity": "sha256:0"} for p in ("k/a.test.defects.json", "k/a.test.js", "k/lib.js")]
        with tempfile.TemporaryDirectory() as tmp:
            (pathlib.Path(tmp) / "k").mkdir()
            (pathlib.Path(tmp) / "k" / "a.test.defects.json").write_text(
                sidecar(dict(ENTRY, test="a", name="c"), dict(ENTRY, test="a", name="d")), encoding="utf-8")
            here = pathlib.Path.cwd()
            try:
                os.chdir(tmp)
                run = provider.describe_run({"obligation": obligation, "inputs": inputs, "platform": {}, "tools": []})["next"]
            finally:
                os.chdir(here)
        self.assertEqual(run["args"], ["--eval", provider.DEFECT_RUNNER, "--", "k/a.test.js", "k/a.test.defects.json", "1",
                                       "k/a.test.defects.json", "k/a.test.js", "k/lib.js"])
        self.assertEqual(run["inputs"], inputs)
        self.assertIsNone(host.PATHLIKE.search(provider.DEFECT_RUNNER))

    def test_a_defect_the_test_catches_is_passed(self):
        self.assertEqual(self.run_defect(test="adds"), {
            "verdict": "passed", "strength": provider.STRENGTH, "reach": {"finished": True, "stated": {"tests": 1, "skipped": 0}},
            "summary": {"exit_status": 1, "top_level_results": 1}})

    def test_a_result_says_how_many_tests_ran_on_the_copy_with_the_defect(self):
        # Decision 0080. The defect adds a case, so the count is not the one of the clean copy.
        self.files["k/tests/add.test.js"] = self.TEST.replace("() => { assert.equal(add(1, 2), 3); }", (
            "async (t) => { for (const n of add.cases) await t.test('case ' + n, { skip: n === 3 }, () => {}); assert.equal(add(1, 2), 3); }"))
        self.files["k/lib/add.js"] = "module.exports = (a, b) => a + b;\nmodule.exports.cases = [1, 3];\n"
        for change, verdict, tests in (({"find": "[1, 3]", "replace": "[1, 3, 4]"}, "failed", 4), ({"find": "a + b;", "replace": "a - b;"}, "passed", 3)):
            with self.subTest(verdict=verdict):
                final = self.run_defect(test="adds", **change)
                self.assertEqual((final["verdict"], final["reach"]), (verdict, {"finished": True, "stated": {"tests": tests, "skipped": 1}}))

    def test_a_defect_the_test_misses_is_failed(self):
        self.assertEqual(self.run_defect(test="adds", find="// sum", replace="// total")["verdict"], "failed")

    def test_a_replacement_is_taken_literally(self):
        # Read as a replacement pattern, $& would put back what was found, and the defect would be caught.
        self.assertEqual(self.run_defect(test="adds", find="a + b;", replace="a + b + '$&'.length - 2;")["verdict"], "failed")

    def test_a_copy_missing_a_file_the_test_reads_is_not_caught(self):
        # The binding leaves out a file the test reads. In the copy the test fails on its own code (ENOENT), whatever
        # the replacement does, so a defect it would miss must not look caught (#297): the clean copy must pass first.
        self.files["k/tests/add.test.js"] = self.TEST.replace(
            "assert.equal(", "require('fs').readFileSync(require('path').join(__dirname, 'data.txt')); assert.equal(")
        final = self.run_defect(unbound={"k/tests/data.txt": "1 2 3\n"}, test="adds", find="// sum", replace="// total")
        self.assertEqual((final["verdict"], final.get("reason")), ("error", "clean-copy-failed"))

    def test_the_defect_run_sees_nothing_the_clean_run_wrote(self):
        # The test fails if `marker.txt` is beside it at start, and writes it otherwise: it passes on any fresh copy.
        # Run in the clean run's folder, it would fail on the leftover marker, not on the replacement, which it cannot
        # see, and the defect would look caught (#301). The defect run must see a fresh copy, so this is survived.
        self.files["k/tests/add.test.js"] = self.TEST.replace(
            "assert.equal(", "const marker = require('path').join(__dirname, 'marker.txt'); "
            "assert.ok(!require('fs').existsSync(marker), 'a marker from an earlier run'); "
            "require('fs').writeFileSync(marker, ''); assert.equal(")
        self.assertEqual(self.run_defect(test="adds", find="// sum", replace="// total")["verdict"], "failed")

    def test_a_stale_defect_is_named_before_a_clean_copy_that_fails(self):
        # The runner looks for `find` before it runs anything, so a defect that is both stale and in a copy missing
        # a file the test reads is `stale-defect`, the cause its author must fix first.
        self.files["k/tests/add.test.js"] = self.TEST.replace(
            "assert.equal(", "require('fs').readFileSync(require('path').join(__dirname, 'data.txt')); assert.equal(")
        final = self.run_defect(unbound={"k/tests/data.txt": "1 2 3\n"}, test="adds", find="a * b")
        self.assertEqual((final["verdict"], final.get("reason")), ("error", "stale-defect"))

    def test_a_find_that_no_longer_occurs_once_is_a_stale_defect(self):
        for find in ("a * b", "a"):
            with self.subTest(find=find):
                final = self.run_defect(test="adds", find=find)
                self.assertEqual((final["verdict"], final.get("reason")), ("error", "stale-defect"))

    def test_a_replacement_that_stops_the_file_loading_is_not_this_test(self):
        final = self.run_defect(test="adds", file="k/tests/add.test.js", find="() => {", replace="() => {{")
        self.assertEqual((final["verdict"], final.get("reason")), ("error", "not-this-test"))

    def test_a_replacement_that_breaks_a_require_inside_the_test_broke_loading(self):
        self.files["k/tests/add.test.js"] = self.TEST.replace("const add = require('../lib/add.js');\n", "").replace(
            "assert.equal(", "const add = require('../lib/add.js'); assert.equal(")
        final = self.run_defect(test="adds", file="k/tests/add.test.js", find="lib/add.js", replace="lib/gone.js")
        self.assertEqual((final["verdict"], final.get("reason")), ("error", "defect-broke-loading"))


def top(result: str, block: str = "") -> str:
    """A TAP report as Node 26 printed it, with one top-level result and its diagnostic block."""
    return "TAP version 13\n# Subtest: adds\n" + result + "\n" + block + "1..1\n# tests 1\n# pass 0\n# fail 1\n"


def diagnostics(*lines: str) -> str:
    return ("  ---\n  duration_ms: 0.786083\n  type: 'test'\n  location: 'k/add.test.js:3:1'\n"
            + "".join(f"  {line}\n" for line in lines) + "  ...\n")


# What Node 26 printed for each case, abridged: the test renamed, the temporary folder removed from paths, stacks
# and the closing counts cut short. Every field the verdict reads is as Node printed it.
CAUGHT = top("not ok 1 - adds", diagnostics(
    "failureType: 'testCodeFailure'", "error: '1 == 2'", "code: 'ERR_ASSERTION'", "name: 'AssertionError'",
    "expected: 2", "actual: 1", "operator: '=='", "stack: |-", "  TestContext.<anonymous> (k/add.test.js:3:26)"))
SURVIVED = top("ok 1 - adds", "  ---\n  duration_ms: 0.4\n  type: 'test'\n  ...\n")
LOAD_FAILURE = ("TAP version 13\n# k/add.test.js:3\n# test('adds', () => { assert.equal(1, 2) ) });\n"
                "#                                      ^\n# SyntaxError: Unexpected token ')'\n# Subtest: k/add.test.js\n"
                "not ok 1 - k/add.test.js\n" + diagnostics("failureType: 'testCodeFailure'", "exitCode: 1", "signal: ~",
                                                           "error: 'test failed'", "code: 'ERR_TEST_FAILURE'") + "1..1\n")
SYNTAX_IN_TEST = top("not ok 1 - adds", diagnostics(
    "failureType: 'testCodeFailure'", "error: 'Unexpected end of input'", "code: 'ERR_TEST_FAILURE'", "name: 'SyntaxError'"))
MODULE_IN_TEST = top("not ok 1 - adds", diagnostics(
    "failureType: 'testCodeFailure'", "error: |-", "  Cannot find module './nope'", "  Require stack:", "  - k/add.test.js",
    "code: 'MODULE_NOT_FOUND'", "stack: |-", "  Module._resolveFilename (node:internal/modules/cjs/loader:1591:15)"))
ESM_IN_TEST = top("not ok 1 - adds", diagnostics(
    "failureType: 'testCodeFailure'", "error: \"Cannot find module 'k/nope.mjs' imported from k/add.test.js\"",
    "code: 'ERR_MODULE_NOT_FOUND'"))
SUBTEST_FAILED = ("TAP version 13\n# Subtest: adds\n    # Subtest: inner\n    not ok 1 - inner\n      ---\n"
                  "      failureType: 'testCodeFailure'\n      code: 'ERR_ASSERTION'\n      name: 'AssertionError'\n      ...\n"
                  "    1..1\nnot ok 1 - adds\n" + diagnostics("failureType: 'subtestsFailed'", "error: '1 subtest failed'",
                                                             "code: 'ERR_TEST_FAILURE'") + "1..1\n")
SKIPPED = top("ok 1 - adds # SKIP", "  ---\n  duration_ms: 0.44\n  type: 'test'\n  ...\n")
ANOTHER = top("not ok 1 - subtracts", diagnostics("failureType: 'testCodeFailure'", "code: 'ERR_ASSERTION'"))
TWO = CAUGHT.replace("1..1\n", "# Subtest: subtracts\nok 2 - subtracts\n1..2\n")
STALE = "dodona-defect: stale\n"
CLEAN_FAILED = "dodona-defect: clean-copy-failed\n" + CAUGHT  # the marker, then what the clean copy printed


class DefectVerdicts(unittest.TestCase):
    """When a planted defect counts as caught (decision 0056, condition 2)."""

    OBLIGATION = {"name": "k/add.test.js::adds::defect:off by one",
                  "config": {"file": "k/add.test.js", "test": "adds", "defect": ENTRY}}

    def judge(self, text: str, status) -> tuple:
        with tempfile.TemporaryDirectory() as tmp:
            printed = pathlib.Path(tmp) / "printed.txt"
            printed.write_text(text, encoding="utf-8")
            final = provider.interpret(self.OBLIGATION, {"captured_output": {"path": str(printed)}, "exit_status": status})["final"]
        self.assertEqual(("strength" in final, "reach" in final), (final["verdict"] != "error",) * 2)
        return final["verdict"], final.get("reason")

    def test_caught_only_by_the_named_tests_own_failure(self):
        self.assertEqual(self.judge(CAUGHT, 1), ("passed", None))

    def test_survived_when_the_named_test_passes(self):
        self.assertEqual(self.judge(SURVIVED, 0), ("failed", None))

    def test_a_result_that_is_not_the_named_tests_is_not_this_test(self):
        for text in (LOAD_FAILURE, SKIPPED, ANOTHER, TWO, "", "TAP version 13\n1..0\n"):
            for status in (0, 1):
                with self.subTest(text=text, status=status):
                    self.assertEqual(self.judge(text, status), ("error", "not-this-test"))

    def test_a_failure_in_loading_a_file_or_module_broke_loading(self):
        for text in (SYNTAX_IN_TEST, MODULE_IN_TEST, ESM_IN_TEST):
            with self.subTest(text=text):
                self.assertEqual(self.judge(text, 1), ("error", "defect-broke-loading"))

    def test_a_failure_that_is_not_the_tests_own_is_named_so(self):
        # The file loaded and the named test ran, but its one result is not a failure of its own code.
        for text in (SUBTEST_FAILED, CAUGHT.replace("  failureType: 'testCodeFailure'\n", ""),
                     CAUGHT.replace("  failureType: 'testCodeFailure'\n", "  failureType: 'hookFailure'\n"),
                     CAUGHT.replace("  failureType: 'testCodeFailure'\n",
                                    "  failureType: 'testCodeFailure'\n  failureType: 'testCodeFailure'\n")):
            with self.subTest(text=text):
                self.assertEqual(self.judge(text, 1), ("error", "not-the-tests-own-failure"))

    def test_a_load_failure_with_a_field_given_twice_is_still_a_load_failure(self):
        text = SYNTAX_IN_TEST.replace("  failureType: 'testCodeFailure'\n",
                                      "  failureType: 'testCodeFailure'\n  failureType: 'testCodeFailure'\n")
        self.assertNotEqual(text, SYNTAX_IN_TEST)
        self.assertEqual(self.judge(text, 1), ("error", "defect-broke-loading"))

    def test_the_stale_marker_counts_only_with_the_runners_exit_status(self):
        # A test could print the marker first; the runner alone exits 3 with it.
        for status in (0, 1, 2):
            with self.subTest(status=status):
                self.assertNotEqual(self.judge(STALE, status), ("error", "stale-defect"))

    def test_a_clean_copy_that_did_not_pass_is_not_caught(self):
        self.assertEqual(self.judge(CLEAN_FAILED, 4), ("error", "clean-copy-failed"))

    def test_the_clean_copy_marker_counts_only_with_the_runners_exit_status(self):
        # A test could print the marker first; the runner alone exits 4 with it.
        for status in (0, 1, 2, 3):
            with self.subTest(status=status):
                self.assertNotEqual(self.judge(CLEAN_FAILED, status), ("error", "clean-copy-failed"))
        self.assertEqual(self.judge(CLEAN_FAILED, 1), ("passed", None))  # judged as the TAP after it, as today

    def test_a_load_failure_is_named_before_any_other_failure(self):
        # Matching both, the load failure is the reason: it says why the test could not fail on its own.
        text = SUBTEST_FAILED.replace("code: 'ERR_TEST_FAILURE'", "code: 'MODULE_NOT_FOUND'")
        self.assertEqual(self.judge(text, 1), ("error", "defect-broke-loading"))

    def test_a_result_and_an_exit_status_that_disagree(self):
        for text, status in ((CAUGHT, 0), (CAUGHT, 2), (SURVIVED, 1), (CAUGHT, None), (CAUGHT, True)):
            with self.subTest(status=status):
                self.assertEqual(self.judge(text, status), ("error", "result-and-exit-disagree"))

    def test_a_replacement_that_no_longer_applies_is_stale(self):
        self.assertEqual(self.judge(STALE, 3), ("error", "stale-defect"))


if __name__ == "__main__":
    unittest.main()
