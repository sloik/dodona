"""Tests of the Node test runner's provider (decision 0035).

    python3 providers/node-test/test_provider.py

The enumeration is tested on texts; the verdicts on what Node's runner really prints for a sample test file written
to a temporary folder, run by the command the provider describes. A verdict is never `passed` unless a test of the file
ran and passed and nothing in the file failed, and where the check is named after one test, unless that test did (decision 0085).

Planted defects (decisions 0056 and 0081) are tested the same two ways: their verdicts on what the runner says about
a run, and end to end by running the runner the provider describes on a small tree in a temporary folder.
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
from contextlib import chdir

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import provider  # noqa: E402

sys.path.insert(0, str(HERE.parent.parent / "tools"))
import canonical  # noqa: E402
import host  # noqa: E402  the host's rules for what an obligation leaves out and what a run's arguments may hold

NODE = {"name": "node", "version": "24.23.0", "digest": "sha256:" + "1" * 64}  # as a host names the tool to a check; the tests run the one on the PATH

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


def filled(obligation: dict, files) -> dict:
    """The obligation as a host takes it, with the lists its provider left out (decision 0086)."""
    whole = dict(obligation)
    host.fill_lists(whole, canonical.sort_set(list(files)))
    return whole


class Enumerate(unittest.TestCase):
    def test_a_call_that_starts_a_line_is_seen_with_its_name_if_that_is_a_plain_string(self):
        self.assertEqual(provider.calls_in(SAMPLE), ["passes", "passes too", "also passes", "fails", "has (parens) and a.dot", "it's quoted", "outer", "skipped"])
        for call in ("test(name, () => {});", "test(`t`, () => {});", "test('a#b', () => {});", "test('a\\nb', () => {});", "test('a\tb', () => {});",
                     "test('', () => {});", "test('a');", "test.only('a', () => {});", "test.skip('a', () => {});", "test.todo('a');", "it('a', () => {});",
                     "describe('d', () => {\n  test('inside', () => {});\n});", "suite('s', () => {\r\n  test('inside', () => {});\r\n});", "describe.only('d', () => {});"):
            with self.subTest(call=call):
                self.assertEqual(provider.calls_in(f"const a = 1;\n{call}\nmore();\n"), [None])
        for other in ("  test('indented', () => {});", "t.test('a', () => {});", "latest('a', () => {});", "tests('a', () => {});", "test = 1;", "// test('a', () => {});",
                      "const x = 1;\ftest('a', () => {});"):
            with self.subTest(other=other):
                self.assertEqual(provider.calls_in(other), [])

    def test_each_obligation_reads_every_file_of_its_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "k").mkdir()
            (root / "k" / "test.js").write_text("test('a', () => {});\n", encoding="utf-8")
            (root / "k" / "lib.js").write_text("module.exports = 1;\n", encoding="utf-8")
            (root / "k" / "lib.test.js").write_text("test('b', () => {});\n", encoding="utf-8")
            for name in ("\ue000.js", "\U00010000.js"):
                (root / "k" / name).touch()
            here = pathlib.Path.cwd()
            try:
                os.chdir(root)
                got = provider.enumerate_obligations({"files": [
                    {"path": "k/test.js"}, {"path": "k/lib.js"}, {"path": "k/lib.test.js"},
                    {"path": "k/\ue000.js"}, {"path": "k/\U00010000.js"},
                ]})
            finally:
                os.chdir(here)
        self.assertEqual([o["name"] for o in got["obligations"]], ["k/lib.test.js::b", "k/test.js::a"])
        for one in got["obligations"]:
            self.assertEqual({"inputs", "targets"} & one.keys(), set())
        whole = filled(got["obligations"][1], ["k/test.js", "k/lib.js", "k/lib.test.js", "k/\ue000.js", "k/\U00010000.js"])
        self.assertEqual(whole["inputs"], ["k/lib.js", "k/lib.test.js", "k/test.js", "k/\U00010000.js", "k/\ue000.js"])
        self.assertEqual(whole["targets"], ["k/lib.js", "k/lib.test.js", "k/\U00010000.js", "k/\ue000.js"])


    LOAD = "const { test, it, describe } = require('node:test');\n"

    def listed(self, files: dict[str, str]) -> tuple[list[str], list[tuple[str, str]]]:
        """The names of the checks, and what is refused with its code."""
        got = enumerate_in(files)
        for one in got["obligations"]:
            file, _, name = one["name"].partition("::")
            self.assertEqual((one["specified_by"], one["config"]), ([file], {"file": file, **({"test": name} if name else {})}))
        return [o["name"] for o in got["obligations"]], [(r["name"], r["code"]) for r in got["rejected"]]

    def test_a_file_is_one_check_named_after_its_only_test_or_after_itself(self):
        # Decision 0085: one line shows one test with a plain name, or the check is about the file.
        in_a_loop = "for (const n of [1, 2]) {\n  test(`n${n}`, () => {});\n}\n"
        for what, text, name in (
            ("one test", "test('a', () => {});\n", "k/x.test.js::a"),
            ("one test, and more that no line shows", "test('a', () => {});\n" + in_a_loop, "k/x.test.js::a"),
            ("two tests", "test('a', () => {});\ntest('b', () => {});\n", "k/x.test.js"),
            ("two tests of one name", "test('a', () => {});\ntest('a', () => {});\n", "k/x.test.js"),
            ("a test and a suite", "test('a', () => {});\ndescribe('d', () => {\n  it('i', () => {});\n});\n", "k/x.test.js"),
            ("a suite", "describe('d', () => {\n  it('i', () => {});\n});\n", "k/x.test.js"),
            ("a name that is no plain string", "test(name, () => {});\n", "k/x.test.js"),
            ("a name that Node writes in another way", "test('a#b', () => {});\n", "k/x.test.js"),
            ("a test named like its file", "test('k/x.test.js', () => {});\n", "k/x.test.js"),
            ("a test that is skipped", "test.skip('a', () => {});\n", "k/x.test.js"),
            ("tests that no line shows", in_a_loop, "k/x.test.js"),
        ):
            with self.subTest(what=what):
                self.assertEqual(self.listed({"k/x.test.js": self.LOAD + text}), ([name], []))
        # Where the calls come from another file, a line has to show them.
        self.assertEqual(self.listed({"k/x.test.js": "const { test } = require('./own.js');\ntest('a', () => {});\ntest('b', () => {});\n"}), (["k/x.test.js"], []))

    def test_a_test_file_may_end_in_mjs_or_cjs(self):
        for path in ("k/add.test.mjs", "k/add.test.cjs", "k/test.mjs", "k/test.cjs", "test.mjs"):
            with self.subTest(path=path):
                self.assertEqual(self.listed({path: "import test from 'node:test';\ntest('adds', () => {});\n"}), ([path + "::adds"], []))

    def test_a_file_that_loads_node_test_is_a_check_whatever_it_is_called(self):
        load, one = "import { test, mock } from \"node:test\";\n", "test('a', () => {});\n"
        for path, text, names, refused in (
            ("k/adds.mjs", load + one, ["k/adds.mjs::a"], []),
            ("k/adds.js", self.LOAD + one + one, ["k/adds.js"], []),
            ("k/adds.cjs", self.LOAD + "module.exports = () => { test('a', () => {}); };\n", ["k/adds.cjs"], []),
            ("k/late.js", "const nt = require('node:test');\nfor (const n of [1, 2]) nt.test(`t${n}`, () => {});\n", ["k/late.js"], []),
            # It holds no test, and its run will say so. A refusal would leave the project in doubt for as long as its tests need the file.
            ("k/setup.mjs", load + "export const clock = mock.timers;\n", ["k/setup.mjs"], []),
            ("k/settings.js", "module.exports = { external: ['node:fs', 'node:test'] };\n", [], []),  # to run it could do anything
            ("k/lib.js", one, [], []),  # it doesn't say whose test this is, and it isn't named like one
            ("k/adds.ts", load + one, [], []),
            ("k/node-test.json", "[\"node:test\"]\n", [], []),
        ):
            with self.subTest(path=path):
                self.assertEqual(self.listed({path: text}), (names, refused))

    def test_every_way_to_load_node_test_is_seen(self):
        for text in ("import test from 'node:test';", "import { test } from\"node:test\";", "import*as nt from 'node:test'", "import 'node:test';", "const t = require('node:test');",
                     "const { test } = require(\n  \"node:test\"\n);", "const { test } = await import('node:test');", "process.getBuiltinModule('node:test').test('a', () => {});"):
            with self.subTest(text=text):
                self.assertEqual(self.listed({"k/adds.mjs": text + "\n"}), (["k/adds.mjs"], []))
        for text in ("import { tap } from 'node:test/reporters';", "import test from 'test';", "import test from './node:test';", "const said = 'node:test';"):
            with self.subTest(text=text):
                self.assertEqual(self.listed({"k/adds.mjs": text + "\n"}), ([], []))

    def test_a_file_named_like_a_test_is_a_check_even_if_it_shows_none(self):
        # It may load its tests from another file. If it holds none, its run says so, and its author reads that in the report.
        for path, text in (("k/test.js", ""), ("k/a.test.mjs", "import './tests.mjs';\n"), ("k/a.test.js", "  test('indented', () => {});\n")):
            with self.subTest(path=path, text=text):
                self.assertEqual(self.listed({path: text, "k/lib.js": "module.exports = 1;\n", "k/a.test.json": "{}\n"}), ([path], []))

    def test_a_file_that_is_no_utf_8_stops_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            pathlib.Path("a.test.js").write_bytes("test('a', () => {});\n".encode())
            pathlib.Path("lib.js").write_bytes("// caf\u00e9\n".encode("latin-1"))
            got = provider.enumerate_obligations({"files": [{"path": "a.test.js"}, {"path": "lib.js"}]})
        self.assertEqual(([o["name"] for o in got["obligations"]], got["rejected"]), (["a.test.js::a"], []))

    def test_a_name_that_node_reads_as_a_pattern_is_refused(self):
        # `node --test -- app/[id]/a.test.js` runs app/i/a.test.js if there is one, and its result would count for the other.
        for path in ("k/[ab].test.js", "app/[id]/a.test.js", "k/{x,y}.test.js", "k/@(m).test.js", "k/+(m).test.js", "k/!(m).test.js"):
            with self.subTest(path=path):
                self.assertEqual(self.listed({path: self.LOAD + "test('a', () => {});\n"}), ([], [(path, "name-is-pattern")]))
        for path in ("k/a*.test.js", "k/a?.test.js"):  # Windows has no such files
            self.assertIsNotNone(provider.PATTERN.search(path))
        for path in ("k/+page.test.js", "k/!no.test.js", "(shop)/c.test.js", "k/a@b.test.js", "k/a]b}.test.js"):
            with self.subTest(path=path):
                self.assertEqual(self.listed({path: self.LOAD + "test('a', () => {});\n"}), ([path + "::a"], []))

    def test_a_file_named_like_a_test_with_another_ending_is_refused_by_name(self):
        # Node runs most of these itself, so their author may well think that this provider does too (decision 0081).
        others = [f"k/add.test.{end}" for end in ("cts", "jsx", "mts", "ts", "tsx")] + ["k/test.ts"]
        silent = {"k/add.js": "", "k/latest.mjs": "", "k/add.test.json": "{}\n", "k/add.test.js.snapshot": "", "k/test/help.mjs": ""}
        self.assertEqual(self.listed({**dict.fromkeys(others, "import test from 'node:test';\ntest('adds', () => {});\n"), **silent}),
                         ([], [(path, "not-js") for path in others]))


class Verdicts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def verdict(self, name: str | None, test: str, exit_status=None):
        """What the provider says about a file with this text, or with `name` about the one test the file is named after."""
        test_path = self.root / "sample.test.js"
        test_path.write_text("const test = require('node:test');\nconst assert = require('node:assert');\n" + test,
                             encoding="utf-8")
        obligation = {"name": "sample.test.js" + (f"::{name}" if name else ""), "config": {"file": "sample.test.js", **({"test": name} if name else {})}}
        run = provider.describe_run({"obligation": obligation, "inputs": [], "platform": {}, "tools": [NODE]})["next"]
        done = subprocess.run(["node", *run["args"]], cwd=self.root, capture_output=True, timeout=30)
        printed = self.root / "printed.txt"
        printed.write_bytes(done.stdout + done.stderr)
        report = {"captured_output": {"path": str(printed)}, "exit_status": done.returncode if exit_status is None else exit_status}
        return provider.interpret(obligation, report)["final"]

    def test_invocation_names_only_the_input_file_after_the_option_terminator(self):
        for named in ({"test": "one / two ($)"}, {}):
            obligation = {"config": {"file": "nested/-sample.test.js", **named}}
            run = provider.describe_run({"obligation": obligation, "inputs": [], "platform": {}, "tools": [NODE]})["next"]
            self.assertEqual(run["args"], ["--test", "--test-reporter=tap", "--", "nested/-sample.test.js"])

    def test_without_node_there_is_no_run(self):
        """A site may lack Node, or state a version that was ruled out. A run that names it would be refused, and nobody would read why."""
        file = {"path": "a.test.js", "identity": "sha256:" + "0" * 64}
        for given in ([], [{"name": provider.PACKAGES, "version": "0", "digest": file["identity"]}]):
            with self.subTest(given=given):
                body = {"op": "start", "obligation": {"config": {"file": "a.test.js"}}, "inputs": [file], "platform": {"os": "linux"}, "tools": given}
                self.assertEqual(provider.describe_run(body), {"final": {"verdict": "unsupported", "reason": "tool-not-given"}})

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
                "await t.test('b', { skip: true }, () => {}); await t.test('c', () => %s); });")
        for third, verdict in (("{}", "passed"), ("{ throw new Error('x\\n" + forged + "'); }", "failed")):
            with self.subTest(verdict=verdict):
                final = self.verdict("outer", test % third)
                self.assertEqual((final["verdict"], final["reach"]), (verdict, {"finished": verdict == "passed", "stated": {"tests": 4, "skipped": 1}}))
        self.assertNotIn("reach", self.verdict("wanted", "test('other', () => {});"))

    def test_a_success_under_a_different_name_is_an_error(self):
        self.assertEqual(self.verdict("wanted", "test('other', () => {});")["verdict"], "error")

    def test_a_check_named_after_one_test_needs_the_others_too(self):
        # No line of the file shows the other one, and `node --test` counts it all the same (decision 0085).
        more = "test('wanted', () => {});\n[0].forEach(() => test('other', () => %s));"
        for other, answer in (("{}", ("passed", None)), ("assert.equal(1, 2)", ("failed", None))):
            with self.subTest(other=other):
                final = self.verdict("wanted", more % other)
                self.assertEqual((final["verdict"], final.get("reason")), answer)
        final = self.verdict("wanted", "test('wanted', () => {});\n[0].forEach(() => test('wanted', () => {}));")
        self.assertEqual((final["verdict"], final["reason"]), ("error", "not-this-test"))  # which of them would it be?

    SEVERAL = {
        "two pass": ("test('a', () => {});\ntest('b', () => {});", "passed"),
        "one of two fails": ("test('a', () => {});\ntest('b', () => assert.equal(1, 2));", "failed"),
        "two of one name, and one fails": ("test('a', () => {});\ntest('a', () => assert.equal(1, 2));", "failed"),
        "suites, one of them empty": ("test.describe('outer', () => { test.describe('inner', () => { test.it('deep', () => {}); }); });\ntest.describe('empty', () => {});", "passed"),
        "a case of a suite fails": ("test.describe('s', () => { test.it('a', () => {}); test.it('b', () => assert.equal(1, 2)); });", "failed"),
        "one runs out of time": ("test('a', () => {});\ntest('b', { timeout: 100 }, () => new Promise(() => {}));", "failed"),
        "one skipped, one to do": ("test('a', () => {});\ntest('b', { skip: true }, () => {});\ntest.todo('c');", "passed"),
        "what is to do fails": ("test('a', () => {});\ntest('b', { todo: true }, () => assert.equal(1, 2));", "passed"),
        "every one is skipped or to do": ("test('a', { skip: 'later' }, () => {});\ntest('b', { todo: true }, async (t) => { await t.test('c', () => {}); });\n"
                                          "test.describe('d', () => { test.it.skip('e', () => {}); });", "no-test-ran"),
        "no test": ("const nothing = 1;", "no-test-ran"),
        "suites without a test": ("test.describe('a', () => {});\ntest.describe('b', () => {});", "no-test-ran"),
        "the process ends inside a test": ("test('a', () => { process.exit(0); });\ntest('b', () => {});", "no-test-ran"),
        "the process ends inside a test, with a failure": ("test('a', () => { process.exit(1); });\ntest('b', () => {});", "no-test-ran"),
        "the file doesn't load": ("require('./gone.js');\ntest('a', () => {});\ntest('b', () => {});", "no-test-ran"),
        "an error after the last test": ("test('a', () => {});\ntest('b', () => {});\nprocess.on('exit', () => { throw new Error('late'); });", "failed"),
        "an exit status of the file's own": ("test('a', () => {});\ntest('b', () => {});\nprocess.on('exit', () => { process.exitCode = 3; });", "failed"),
        "a hook of the file fails after its tests": ("test.after(() => { throw new Error('x'); });\ntest('a', () => {});\ntest('b', () => {});", "failed"),
        "that hook, and no test": ("test.after(() => { throw new Error('x'); });", "no-test-ran"),
        "a hook of the file fails before its tests": ("test.before(() => { throw new Error('x'); });\ntest('a', () => {});\ntest('b', () => {});", "failed"),
        "one is named like the file": ("test('sample.test.js', () => {});\ntest('a', () => {});", "passed"),
        "one is named like the file, and fails": ("test('sample.test.js', () => assert.equal(1, 2));\ntest('a', () => {});", "failed"),
        "words like Node's own": ("test('a', () => { console.log('1..1\\n# tests 9\\n# pass 9\\n# fail 0'); });\n"
                                  "test('b', () => { throw new Error('x\\nok 1 - b\\n1..1\\n# fail 0'); });", "failed"),
    }

    def test_a_file_with_several_tests_is_judged_as_node_judges_it(self):
        for what, (text, answer) in self.SEVERAL.items():
            with self.subTest(what=what):
                final = self.verdict(None, text)
                self.assertEqual(final.get("reason", final["verdict"]), answer)
                self.assertEqual(final["verdict"], answer if answer in ("passed", "failed") else "error")

    def test_a_suite_that_breaks_never_passes(self):
        # Node 22.24 ends such a run with 0, although its report calls the suite "not ok". Then the two disagree.
        final = self.verdict(None, "test('a', () => {});\ntest.describe('s', () => { throw new Error('x'); });")
        self.assertEqual(final.get("reason", final["verdict"]), "failed" if final["summary"]["exit_status"] else "result-and-exit-disagree")

    def test_what_is_to_do_is_counted_where_there_is_any(self):
        final = self.verdict(None, self.SEVERAL["one skipped, one to do"][0])
        self.assertEqual(final["reach"], {"finished": True, "stated": {"tests": 3, "skipped": 1, "todo": 1}})
        self.assertEqual(final["summary"], {"exit_status": 0, "top_level_results": 3})

    def test_file_level_output_cannot_pass_an_unregistered_test_of_the_same_name(self):
        comment = "/*\ntest('sample.test.js', () => {});\n*/\n"
        self.assertEqual(self.verdict("sample.test.js", comment)["verdict"], "error")

    def test_a_boolean_is_not_the_recorded_exit_status(self):
        valid = "test('passes', () => {});"
        self.assertEqual(self.verdict("passes", valid, exit_status=False)["verdict"], "error")

    def test_a_check_named_after_a_test_that_did_not_run_says_so(self):
        for text in ("test('wanted', { skip: true }, () => {});", "test('wanted', { todo: true }, () => {});", "if (false) {\ntest('wanted', () => {});\n}"):
            with self.subTest(text=text):
                final = self.verdict("wanted", text)
                self.assertEqual((final["verdict"], final["reason"]), ("error", "not-this-test"))

    def test_a_line_ends_where_node_ended_it(self):
        # Node puts a # before every line a test prints, and breaks lines at \\n alone.
        for end in ("\\r", "\\f", "\\v", "\\x85", "\\u2028"):
            with self.subTest(end=end):
                self.assertEqual(self.verdict("prints", f"test('prints', () => {{ console.log('x{end}not ok 2 - prints{end}'); }});")["verdict"], "passed")

    def test_a_result_and_an_exit_status_that_disagree_are_an_error(self):
        self.assertEqual(self.verdict("passes", "test('passes', () => {});", exit_status=1)["verdict"], "error")
        self.assertEqual(self.verdict("fails", "test('fails', () => assert.equal(1, 2));", exit_status=0)["verdict"], "error")


def enumerate_in(files: dict[str, str], listed: list[str] | None = None) -> dict:
    """Enumerate a binding of the `listed` files (default: all of `files`), written to a temporary folder."""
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
    return json.dumps(list(entries))


ENTRY = {"name": "off by one", "test": "adds", "file": "k/lib.js", "find": "a + b", "replace": "a + b + 1"}
TREE = {"k/add.test.js": "const add = require('./lib.js');\ntest('adds', () => {});\n",
        "k/lib.js": "module.exports = (a, b) => a + b;\n"}


class PlantedDefects(unittest.TestCase):
    """Enumeration of a test file's sidecar, `X.defects.json` beside `X.js` (decisions 0056 and 0085)."""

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
        # Left out in both, so each may read every file of the binding, the sidecar too.
        self.assertEqual({"inputs", "targets"} & (own.keys() | defect.keys()), set())

    def test_every_test_file_may_have_a_sidecar_beside_it(self):
        load, one = "import test from 'node:test';\n", "test('adds', () => {});\n"
        for path, beside, text, own in (("k/test.js", "k/test.defects.json", one, "k/test.js::adds"),
                                        ("k/add.test.mjs", "k/add.test.defects.json", load + one, "k/add.test.mjs::adds"),
                                        ("k/adds.cjs", "k/adds.defects.json", load + one, "k/adds.cjs::adds"),
                                        ("k/add.test.js", "k/add.test.defects.json", load + one + one, "k/add.test.js")):
            with self.subTest(path=path):
                got = enumerate_in({path: text, "k/lib.js": "", beside: sidecar(ENTRY)})
                self.assertEqual([(o["name"], o.get("defect_of")) for o in got["obligations"]], [(own, None), (f"{own}::defect:off by one", own)])
                self.assertEqual(got["obligations"][1]["config"], {**got["obligations"][0]["config"], "defect": ENTRY})
                self.assertEqual(got["rejected"], [])

    def test_a_sidecar_beside_two_test_files_belongs_to_neither(self):
        load = "import test from 'node:test';\n"
        for other, planted, refused in (("k/add.test.mjs", 0, [("k/add.test.defects.json", "defects-of-two-files")]), ("k/add.test.json", 1, []), ("k/add.js", 1, [])):
            with self.subTest(other=other):
                got = enumerate_in({**TREE, other: load + "test('adds', () => {});\n", "k/add.test.defects.json": sidecar(ENTRY)})
                self.assertEqual(len([o for o in got["obligations"] if "defect_of" in o]), planted)
                self.assertEqual([(r["name"], r["code"]) for r in got["rejected"]], refused)

    def test_an_entry_for_a_file_with_several_tests_may_name_any_of_them(self):
        # The file is read line by line, so a name that no line shows may still be right. The run tells.
        several = {**TREE, "k/add.test.js": "test('adds', () => {});\ntest('subtracts', () => {});\n"}
        got = enumerate_in({**several, "k/add.test.defects.json": sidecar(ENTRY, dict(ENTRY, name="other", test="in a loop"), dict(ENTRY, name="none", test=""))})
        self.assertEqual([o["name"] for o in got["obligations"]], ["k/add.test.js", "k/add.test.js::defect:off by one", "k/add.test.js::defect:other"])
        self.assertEqual([(r["name"], r["code"]) for r in got["rejected"]], [("k/add.test.defects.json:3", "defect-test-unknown")])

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

    def test_a_sidecar_whose_test_file_is_absent_or_refused_names_an_unknown_test(self):
        for stem, tree in (("k/add", {}), ("k/[id]", {"k/[id].test.js": TREE["k/add.test.js"]})):
            with self.subTest(stem=stem):
                got = enumerate_in({"k/lib.js": TREE["k/lib.js"], **tree, stem + ".test.defects.json": sidecar(ENTRY)})
                self.assertEqual(got["obligations"], [])
                self.assertIn((stem + ".test.defects.json:1", "defect-test-unknown"), [(r["name"], r["code"]) for r in got["rejected"]])

    def test_a_file_that_shows_no_test_may_hold_the_one_that_an_entry_names(self):
        got = enumerate_in({**TREE, "k/add.test.js": "const x = 1;\n", "k/add.test.defects.json": sidecar(ENTRY)})
        self.assertEqual(([o["name"] for o in got["obligations"]], got["rejected"]), (["k/add.test.js", "k/add.test.js::defect:off by one"], []))

    def test_a_sidecar_the_binding_does_not_match_is_never_read(self):
        got = enumerate_in({**TREE, "k/add.test.defects.json": "not json"}, listed=list(TREE))
        self.assertEqual(got["rejected"], [])
        self.assertEqual([o["name"] for o in got["obligations"]], ["k/add.test.js::adds"])
        self.assertNotIn("inputs", got["obligations"][0])  # so its check may read what was listed, and the sidecar was not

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
        self.sidecar = "k/tests/add.test.defects.json"

    def run_defect(self, unbound: dict[str, str] | None = None, **change) -> dict:
        """Run one planted defect; `unbound` files are written beside the binding's but are not among them."""
        entry = {**ENTRY, "file": "k/lib/add.js", **change}
        files = {**self.files, self.sidecar: sidecar(entry)}
        for path, text in {**files, **(unbound or {})}.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(text.encode("utf-8"))
        before = {p: (self.root / p).read_bytes() for p in files}
        here = pathlib.Path.cwd()
        try:
            os.chdir(self.root)
            listed = provider.enumerate_obligations({"files": [{"path": p} for p in files]})
            obligation, = [o for o in listed["obligations"] if "defect_of" in o]
            inputs = [{"path": p, "identity": "sha256:" + "0" * 64} for p in filled(obligation, files)["inputs"]]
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
        temporary = pathlib.Path(self.tmp.name) / "temporary"
        temporary.mkdir(exist_ok=True)
        done = subprocess.run(["node", *run["args"]], cwd=self.root, capture_output=True, timeout=60,
                              env={**os.environ, **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(temporary))})
        self.assertEqual(list(temporary.iterdir()), [])  # both copies are removed, with all their runs wrote
        self.assertEqual({p: (self.root / p).read_bytes() for p in files}, before)  # the sources are never changed
        self.assertEqual(sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()),
                         sorted([*files, *(unbound or {})]))  # and nothing is left beside them
        printed = pathlib.Path(self.tmp.name) / "printed.txt"
        printed.write_bytes(done.stdout + done.stderr)
        self.printed, self.status = done.stdout.decode("utf-8"), done.returncode
        return provider.interpret(obligation, {"captured_output": {"path": str(printed)}, "exit_status": done.returncode})["final"]

    def test_a_defect_run_carries_its_runner_and_names_only_its_inputs(self):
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
                run = provider.describe_run({"obligation": obligation, "inputs": inputs, "platform": {}, "tools": [NODE]})["next"]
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
            "async (t) => { for (const n of add.cases) await t.test('case ' + n, { skip: n === 3 }, () => assert.equal(add(n, 1), n + 1)); }"))
        self.files["k/lib/add.js"] = "module.exports = (a, b) => a + b;\nmodule.exports.cases = [1, 3];\n"
        for change, verdict in (({"find": "[1, 3]", "replace": "[1, 3, 4]"}, "failed"), ({"find": "a + b;", "replace": "a - b; const more = 0;"}, "passed")):
            with self.subTest(verdict=verdict):
                final = self.run_defect(test="adds", **change)
                self.assertEqual((final["verdict"], final["reach"]), (verdict, {"finished": True, "stated": {"tests": 4 if verdict == "failed" else 3, "skipped": 1}}))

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

    SEVERAL = ("const { test, describe, it } = require('node:test');\nconst assert = require('node:assert/strict');\nconst { add, mul } = require('../lib/add.js');\n"
               "test('adds', () => { assert.equal(add(1, 2), 3); });\n"
               "describe('products', { concurrency: true }, () => {\n  it('small', async () => { assert.equal(mul(2, 3), 6); });\n  it('by nothing', async () => { assert.equal(mul(2, 0), 0); });\n});\n"
               "test('both', async (t) => { await t.test('in turn', () => { assert.equal(mul(add(1, 1), 3), 6); }); });\n")

    def of_several(self, name: str, find: str, put: str, more: str = "") -> str:
        self.files = {"k/tests/add.test.js": self.SEVERAL + more, "k/lib/add.js": "exports.add = (a, b) => a + b;\nexports.mul = (x, y) => x * y;\n"}
        self.root = pathlib.Path(tempfile.mkdtemp(dir=self.tmp.name)) / "work"
        self.final = self.run_defect(test=name, find=find, replace=put)
        return self.final.get("reason", self.final["verdict"])

    def test_among_several_tests_the_named_one_decides_about_a_mistake(self):
        for what, name, find, put, answer in (
            ("it notices, and so does another", "adds", "a + b", "a - b", "passed"),
            ("only another notices", "adds", "x * y", "x + y", "failed"),
            ("a suite, by one of its cases", "products", "x * y", "x * y + Number(y === 0)", "passed"),
            ("a suite, and only others notice", "products", "a + b", "a - b", "failed"),
            ("a test, by its case", "both", "x * y", "x + y", "passed"),
            ("nobody notices", "both", "a + b", "b + a", "failed"),
            ("a case has no result of its own in the file", "small", "x * y", "x + y", "defect-test-unknown"),
            ("no such test", "divides", "x * y", "x + y", "defect-test-unknown"),
        ):
            with self.subTest(what=what):
                self.assertEqual(self.of_several(name, find, put), answer)
        self.of_several("products", "x * y", "x * y + Number(y === 0)")
        self.assertEqual((self.final["reach"]["stated"], self.final["summary"]), ({"tests": 2, "skipped": 0}, {"exit_status": 1, "top_level_results": 3}))

    def test_the_unchanged_file_has_to_pass_with_the_named_test_in_it_once(self):
        mistake = ("a + b", "a - b")
        for what, more, name, answer in (
            ("another test fails before any change", "test('broken', () => { assert.equal(1, 2); });\n", "adds", "clean-copy-failed"),
            ("another test that is to do fails", "test.todo('later', () => { assert.equal(1, 2); });\n", "adds", "passed"),
            ("two tests of the name", "test('adds', () => {});\n", "adds", "defect-test-unknown"),
            ("the named test is skipped", "test.skip('later', () => {});\n", "later", "clean-copy-failed"),
            ("the named test is to do", "test.todo('later', () => { assert.equal(add(1, 2), 3); });\n", "later", "clean-copy-failed"),
        ):
            with self.subTest(what=what):
                self.assertEqual(self.of_several(name, *mistake, more), answer)

    def test_what_breaks_in_another_test_says_nothing_about_the_named_one(self):
        loads = "test('loads', () => { require('../lib/' + (add(1, 2) === 3 ? 'add.js' : 'gone.js')); });\n"
        hook = "describe('hooked', () => {\n  before(() => { assert.equal(add(1, 2), 3); });\n  it('runs', () => {});\n});\nconst { before } = require('node:test');\n"
        after = "test('last', () => { assert.equal(add(1, 2), 3); });\n"
        for what, more, name, answer in (("another can't load", loads, "adds", "passed"), ("one before it can't", loads + after, "last", "passed"),
                                         ("the named one can't", loads, "loads", "defect-broke-loading"),
                                         ("a hook of another fails", hook.replace("const { before }", "var { before }").replace("describe(", "var { before } = require('node:test'); describe(", 1), "adds", "passed")):
            with self.subTest(what=what):
                self.assertEqual(self.of_several(name, "a + b", "a - b", more), answer)

    def test_a_file_of_modules_is_run_as_one(self):
        self.files = {"k/tests/add.test.mjs": "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { add } from '../lib/add.mjs';\n"
                                              "test('adds', () => { assert.equal(add(1, 2), 3); });\ntest('is there', () => {});\n",
                      "k/lib/add.mjs": "export const add = (a, b) => a + b;\n"}
        for name, verdict in (("adds", "passed"), ("is there", "failed")):
            with self.subTest(name=name):
                self.assertEqual(self.run_defect(test=name, file="k/lib/add.mjs", replace="a - b")["verdict"], verdict)

    CASES = ("const test = require('node:test');\nconst assert = require('node:assert');\n"
             "test('adds', async (t) => {\n  const add = require('../lib/add.js');\n"
             "  await t.test('nothing', () => { assert.equal(add(0, 0), 0); });\n"
             "  await t.test('two numbers', async (u) => { await u.test('small', () => { assert.equal(add(1, 2), 3); }); });\n});\n")

    def test_a_defect_that_only_a_case_notices_is_passed(self):
        self.files["k/tests/add.test.js"] = self.CASES
        self.assertEqual(self.run_defect(test="adds", replace="a * b + a + b"), {
            "verdict": "passed", "strength": provider.STRENGTH, "reach": {"finished": True, "stated": {"tests": 4, "skipped": 0}},
            "summary": {"exit_status": 1, "top_level_results": 1}})
        self.assertEqual(self.run_defect(test="adds", replace="b + a")["verdict"], "failed")

    def test_a_defect_that_stops_a_case_loading_broke_loading(self):
        for then in ("", "  assert.equal(typeof loaded, 'function');\n"):  # with the second, the test itself fails as well
            with self.subTest(then=then):
                self.files["k/tests/add.test.js"] = self.CASES.removesuffix("});\n").replace("const add", "let loaded; const add").replace(
                    "assert.equal(add(0, 0), 0)", "loaded = require('../lib/add.js')") + then + "});\n"
                final = self.run_defect(test="adds", file="k/tests/add.test.js", find="loaded = require('../lib/add.js')", replace="loaded = require('../lib/gone.js')")
                self.assertEqual((final["verdict"], final.get("reason")), ("error", "defect-broke-loading"))

    def test_a_replacement_that_breaks_a_require_inside_the_test_broke_loading(self):
        self.files["k/tests/add.test.js"] = self.TEST.replace("const add = require('../lib/add.js');\n", "").replace(
            "assert.equal(", "const add = require('../lib/add.js'); assert.equal(")
        final = self.run_defect(test="adds", file="k/tests/add.test.js", find="lib/add.js", replace="lib/gone.js")
        self.assertEqual((final["verdict"], final.get("reason")), ("error", "defect-broke-loading"))

    def answer(self, body: str, lib: str, find: str, put: str, **more: str) -> str:
        """The answer for a mistake planted in lib.js; `body` stands in the test, `more` are further files."""
        self.files = {"k/x.test.js": "const test = require('node:test');\nconst assert = require('node:assert/strict');\nconst lib = require('./lib.js');\n"
                      "test('adds', async (t) => {\n" + body + "\n});\n", "k/lib.js": lib, **{"k/" + name.replace("_", "."): text for name, text in more.items()}}
        self.sidecar = "k/x.test.defects.json"
        self.root = pathlib.Path(tempfile.mkdtemp(dir=self.tmp.name)) / "work"
        final = self.run_defect(file="k/lib.js", find=find, replace=put)
        return final.get("reason", final["verdict"])

    SIZE = "exports.size = (n) => n;\n"
    LATE = "exports.load = (n) => new Promise((ok, no) => setTimeout(() => (n > 0 ? ok(n) : no(new Error('bad'))), 5));\n"

    def test_a_mistake_the_test_or_a_case_notices_in_its_own_code_is_passed(self):
        for what, body in {
            "an assertion": "assert.equal(lib.size(3), 3);",
            "after an await, in a case of a case": "await t.test('a', async (u) => { await u.test('b', async () => { await null; assert.equal(lib.size(3), 3); }); });",
            "twelve calls down": "const down = (n) => n === 0 ? assert.equal(lib.size(3), 3) : [down(n - 1)][0]; down(12);",
            "an error among what is compared": "assert.equal(lib.size(3) === 3 ? undefined : new Error('three'), undefined);",
            "functions among what is compared": "const f = () => {}; assert.deepEqual({ f, n: lib.size(3) }, { f, n: 3 });",
            "a key that looks like a field": "assert.deepEqual({ [lib.size(3) + '\\n  failureType: x']: 1 }, { ['3\\n  failureType: x']: 1 });",
            "a date that isn't one": "assert.deepEqual(new Date(lib.size(3) === 3 ? 0 : NaN), new Date(0));",
            "broken JSON, read in a case": "await t.test('a', () => { JSON.parse(lib.size(3) === 3 ? '{}' : '{'); });",
            "a message like a hook's stack": "if (lib.size(3) !== 3) throw new Error('no\\n    at TestHook.run (node:internal/test_runner/test:1:1)\\n    at node:internal/modules/cjs/loader:1:1');",
            "a message like the loader's stack, changed later": "if (lib.size(3) !== 3) { const e = new Error('no\\n    at node:internal/modules/cjs/loader:1:1\\nend'); String(e.stack); e.message = 'other'; throw e; }",
            "a cause that was made elsewhere": "const early = await new Promise((ok) => setTimeout(() => ok(new Error('early')), 1)); if (lib.size(3) !== 3) throw new Error('no', { cause: early });",
            "a case marked TODO can't load": "await t.test('later', { todo: true }, () => { require('./no.js'); }); assert.equal(lib.size(3), 3);",
            "a case can't load, in one marked TODO after it": "await t.test('later', async (u) => { await u.test('deep', () => { require(lib.size(3) === 3 ? './lib.js' : './no.js'); }); u.todo(); }); assert.equal(lib.size(3), 3);",
        }.items():
            with self.subTest(what=what):
                self.assertEqual(self.answer(body, self.SIZE, "=> n;", "=> n + 1;"), "passed")
        # Below the case's own calls stand those of the file that is still loading: only what comes before the case counts.
        case = "module.exports = globalThis.t.test('a', () => { require('node:assert/strict').equal(require('./lib.js').size(3), 3); });\n"
        self.assertEqual(self.answer("globalThis.t = t; await require('./cases.js');", self.SIZE, "=> n;", "=> n + 1;", cases_js=case), "passed")

    def test_a_failure_in_a_hook_or_by_a_time_limit_is_not_the_tests_own(self):
        for what, body in {
            "before, without a case": "t.before(() => { assert.equal(lib.size(3), 3); }); await new Promise((r) => setImmediate(r));",
            "before, and the test trips over it": "let n; t.before(() => { assert.equal(lib.size(3), 3); n = { a: 1 }; }); await t.test('a', () => { assert.equal(n.a, 1); });",
            "beforeEach, and the test trips over it": "let n; t.beforeEach(() => { assert.equal(lib.size(3), 3); n = { a: 1 }; }); await t.test('a', () => {}); assert.equal(n.a, 1);",
            "a time limit, and the test trips over it": "let n; await t.test('a', { timeout: 200 }, async () => { await new Promise((r) => setTimeout(r, lib.size(3) === 3 ? 1 : 900)); n = { a: 1 }; }); assert.equal(n.a, 1);",
            "after, when a case noticed as well": "t.after(() => { assert.equal(lib.size(3), 3); }); await t.test('a', () => { assert.equal(lib.size(3), 3); });",
            "a hook, below a TODO case that fails": "await t.test('later', { todo: true }, async (u) => { await u.test('deep', { todo: true }, () => { assert.equal(1, 2); }); }); t.beforeEach(() => { assert.equal(lib.size(3), 3); }); await t.test('a', () => {});",
        }.items():
            with self.subTest(what=what):
                self.assertEqual(self.answer(body, self.SIZE, "=> n;", "=> n + 1;"), "not-the-tests-own-failure")

    def test_a_module_that_no_longer_loads_broke_loading(self):
        package = '{"name": "shop", "exports": {"./more": "./more.js"}}\n'
        for what, (body, lib, find, put, more) in {
            "a file is gone": ("assert.equal(lib.more().x, 1);", "exports.more = () => require('./more.js');\n", "more.js", "less.js", {"more_js": "exports.x = 1;\n"}),
            "in a case": ("await t.test('a', () => { assert.equal(lib.more().x, 1); });", "exports.more = () => require('./more.js');\n", "more.js", "less.js", {"more_js": "exports.x = 1;\n"}),
            "wrapped as a cause": ("assert.equal(lib.more().x, 1);", "exports.more = () => { try { return require('./more.js'); } catch (cause) { throw new Error('no', { cause }); } };\n", "more.js", "less.js", {"more_js": "exports.x = 1;\n"}),
            "a path the package doesn't export": ("assert.equal(lib.more().x, 1);", "exports.more = () => require('shop/more');\n", "shop/more", "shop/less", {"more_js": "exports.x = 1;\n", "package_json": package}),
            "it throws while it loads": ("assert.equal(lib.more().x, 1);", "exports.on = true;\nexports.more = () => require('./more.js');\n", "on = true", "on = false", {"more_js": "if (!require('./lib.js').on) throw new Error('off');\nexports.x = 1;\n"}),
            "with stack traces off": ("Error.stackTraceLimit = 0; assert.equal(lib.more().x, 1);", "exports.more = () => require('./more.js');\n", "more.js", "less.js", {"more_js": "exports.x = 1;\n"}),
            "in a hook": ("t.before(() => { lib.more(); }); await t.test('a', () => {});", "exports.more = () => require('./more.js');\n", "more.js", "less.js", {"more_js": "exports.x = 1;\n"}),
        }.items():
            with self.subTest(what=what):
                self.assertEqual(self.answer(body, lib, find, put, **more), "defect-broke-loading")

    def test_a_failure_that_leads_back_to_nothing_is_untraceable(self):
        # Node tells of a hook that rejects from a timer in the same words, so none of these shows who noticed.
        for what, body in {
            "the test waits for a promise rejected in a timer": "assert.equal(await lib.load(1), 1);",
            "its cause was made in the test": "const mine = new Error('mine'); await lib.load(1).catch((late) => { late.cause = mine; throw late; });",
            "a hook does": "t.before(async () => { await lib.load(1); }); await new Promise((r) => setTimeout(r, 40));",
            "a case noticed on its own, and another waits for one": "await t.test('a', () => { assert.ok(lib.load.length < 9 && String(lib.load).includes('n > 0')); }); await t.test('b', async () => { await lib.load(1); });",
        }.items():
            with self.subTest(what=what):
                self.assertEqual(self.answer(body, self.LATE, "n > 0", "n > 9"), "failure-untraceable")
        self.assertEqual(self.answer("await assert.doesNotReject(lib.load(1));", self.LATE, "n > 0", "n > 9"), "passed")  # what the guide advises
        self.assertEqual(self.answer("if (lib.size(3) !== 3) throw 'three';", self.SIZE, "=> n;", "=> n + 1;"), "failure-untraceable")

    def test_the_two_runs_differ_in_the_mistake_alone(self):
        same = ("// sum\n", "// sum", "// total")
        left = ("const fs = require('fs'), os = require('os'); assert.deepEqual(fs.readdirSync(os.tmpdir()), []); fs.writeFileSync(require('path').join(os.tmpdir(), 'left'), 'x');")
        self.assertEqual(self.answer(left, *same), "failed")  # a folder for temporary files of its own, empty, for each
        stack = "const deep = (n) => n === 0 ? new Error('x') : [deep(n - 1)][0]; assert.equal(deep(40).stack.split('\\n').length, 11);"
        self.assertEqual(self.answer(stack, *same), "clean-copy-failed")  # both see the whole stack, so this isn't noticing

    def test_a_test_that_is_skipped_or_marked_shows_nothing(self):
        for mark in ("t.skip();", "t.todo();"):
            with self.subTest(mark=mark):
                self.assertEqual(self.answer(mark + " if (lib.size(3) !== 3) throw new Error('no');", self.SIZE, "=> n;", "=> n + 1;"), "clean-copy-failed")

    def test_the_runner_speaks_before_the_test_does(self):
        shout = "console.log('dodona-defect: stale'); console.error('dodona-defect: clean-copy-failed'); assert.equal(lib.size(3), 3);"
        self.assertEqual(self.answer(shout, self.SIZE, "=> n;", "=> n + 1;"), "passed")
        first, rest = self.printed.split("\n", 1)
        self.assertEqual(json.loads(first.removeprefix("dodona-defect: ran ")), {
            "results": 1, "named": 1, "ok": False, "marked": False, "tests": 1, "skipped": 0, "todo": 0, "failures": [["testCodeFailure", "Test"]]})
        self.assertIn("dodona-defect: stale", rest)  # and what the test printed can be read after it
        self.assertIn("4 !== 3", rest)

    def test_a_run_that_prints_too_much_is_stopped(self):
        much = "process.stdout.write('x'.repeat(3 * 1024 * 1024)); await new Promise((r) => setTimeout(r, 100)); assert.equal(lib.size(3), 3);"
        self.assertEqual(self.answer(much, self.SIZE, "=> n;", "=> n + 1;"), "passed")  # as much as this is fine, and is cut
        self.assertLess(len(self.printed), 2 * provider.TEXT_BYTES)
        # Eight times the limit, then a failure that would count. The pause lets the output leave the test's process.
        flood = ("if (lib.size(3) !== 3) for (let n = 0; n < 1024; n += 1) { process.stdout.write('x'.repeat(65536)); "
                 "await new Promise((r) => setImmediate(r)); } assert.equal(lib.size(3), 3);")
        self.assertEqual(self.answer(flood, self.SIZE, "=> n;", "=> n + 1;"), "not-this-test")
        self.assertLess(len(self.printed), 2 * provider.TEXT_BYTES)
        self.assertEqual(self.status, 2)  # Node ends such a run with 1, as if the test had failed
        always = "process.stdout.write('x'.repeat(12 * 1024 * 1024)); await new Promise((r) => setTimeout(r, 100)); assert.equal(lib.size(3), 3);"
        self.assertEqual(self.answer(always, self.SIZE, "=> n;", "=> n + 1;"), "clean-copy-failed")

    def test_a_run_that_something_kills_shows_nothing(self):
        # Node's test runner is gone before it reports, as on a machine that runs out of memory.
        killed = "if (lib.size(3) !== 3) { process.kill(process.ppid, 'SIGKILL'); process.exit(); }"
        self.assertEqual(self.answer(killed, self.SIZE, "=> n;", "=> n + 1;"), "not-this-test")
        self.assertNotEqual(self.status, 0)  # it has no status of its own, and must not look like a run that ended well


def ran(*failures: tuple[str, str | None], **other) -> str:
    """What the runner prints about a run of the copy with the mistake: its own line, then what the test printed."""
    told = {"results": 1, "named": 1, "ok": not failures, "marked": False, "failures": [list(f) for f in failures], **other}
    return "dodona-defect: ran " + json.dumps(told, ensure_ascii=False) + "\n" + TEXT


TEXT = "\u2716 adds (1.5ms)\n  AssertionError [ERR_ASSERTION]: 4 !== 3\ndodona-defect: stale\ndodona-defect: ran {}\n"  # nothing in it counts
OWN, SUM, STOPPED = ("testCodeFailure", "Test"), ("subtestsFailed", None), ("cancelledByParent", None)
STALE = "dodona-defect: stale\n"
CLEAN_FAILED = "dodona-defect: clean-copy-failed\n" + TEXT
UNKNOWN = "dodona-defect: defect-test-unknown\n" + TEXT


class Packages(unittest.TestCase):
    """Installed packages as a tool (decision 0088): the described run, done as an executor does it, in a folder that holds only its inputs."""

    USES = {"require": ("const add = require('adder');\n", "test('adds', () => { assert.equal(add(1, 2), 3); });\n"),
            "import": ("", "test('adds', async () => { const { add } = await import('sums'); assert.equal(add(1, 2), 3); });\n")}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = pathlib.Path(folder.name).resolve()
        self.root, self.installed = self.tmp / "project", self.tmp / "project" / "node_modules"
        self.files = {"src/sum.js": "module.exports = 1; // one\n"}
        self.write(self.installed, {
            ".package-lock.json": "{}\n", "adder/package.json": '{"name": "adder", "version": "1.0.0"}\n', "adder/index.js": "module.exports = (a, b) => a + b;\n",
            "sums/package.json": '{"name": "sums", "version": "1.0.0", "type": "module", "exports": "./index.js"}\n',
            "sums/index.js": "export const add = (a, b) => a + b;\n"})

    def write(self, root: pathlib.Path, files: dict[str, str]) -> None:
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")

    def tree(self) -> dict[str, bytes]:
        return {p.relative_to(self.installed).as_posix(): p.read_bytes() for p in self.installed.rglob("*") if p.is_file()}

    def written(self, way: str) -> str:
        head, body = self.USES[way]
        return "const test = require('node:test');\nconst assert = require('node:assert');\nconst one = require('../src/sum.js');\n" + head + body.replace("1, 2)", "one, 2)")

    def check(self, planted: dict | None = None, tool: bool = True, left: int = 0) -> dict:
        """What the provider says in the end about its test, or about the one mistake `planted` in it. The run leaves `left` folders."""
        files = {**self.files, **({"tests/a.test.defects.json": sidecar({**ENTRY, "test": "adds", "file": "src/sum.js", **planted})} if planted else {})}
        self.write(self.root, files)
        tools = [{"name": "node", "digest": "sha256:" + "1" * 64}, *([{"name": "node-packages", "digest": "sha256:" + "2" * 64}] if tool else [])]
        platform = {"os": "linux", "arch": "x86_64"}
        with chdir(self.root):
            listed = provider.enumerate_obligations({"files": [{"path": p} for p in sorted(files)]})
            obligation, = [o for o in listed["obligations"] if ("defect_of" in o) is bool(planted)]
            inputs = [{"path": p, "identity": "sha256:" + "0" * 64} for p in filled(obligation, files)["inputs"]]
            self.asked = {"obligation": obligation, "inputs": inputs, "platform": platform, "tools": tools}
            self.described = provider.describe_run(self.asked)
        if "final" in self.described:
            return self.described["final"]
        run = self.described["next"]
        try:
            host.check_run_description(run, {"tools": [{"name": tool["name"], "constraint": ">=0"} for tool in tools]}, {i["path"]: i["identity"] for i in inputs},
                                       {tool["name"]: tool["digest"] for tool in tools}, platform, set(obligation["specified_by"]))
        except host.Refused as err:
            self.fail(f"the host refuses this run: {err}")
        before, work, temporary = self.tree(), self.tmp / "run", self.tmp / "temporary"
        self.write(work, files)
        shutil.rmtree(temporary, ignore_errors=True)
        temporary.mkdir()
        args = [arg.replace("${tool:node-packages}", str(self.installed)) for arg in run["args"]]
        done = subprocess.run(["node", *args], cwd=work, capture_output=True, timeout=60, env={**os.environ, **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(temporary))})
        linked = os.path.lexists(work / "node_modules") and (work / "node_modules").resolve() != work / "node_modules"
        self.assertEqual((linked, len(list(temporary.iterdir()))), (False, left))  # the link is gone before anybody cleans up
        shutil.rmtree(work)
        self.assertEqual(self.tree(), before)
        printed = self.tmp / "printed.txt"
        printed.write_bytes(done.stdout + done.stderr)
        return provider.interpret(obligation, {"captured_output": {"path": str(printed)}, "exit_status": done.returncode})["final"]

    def test_a_test_finds_what_is_installed(self):
        for way in self.USES:
            for planted, verdict in ((None, "passed"), ({"find": "= 1;", "replace": "= 7;"}, "passed"), ({"find": "// one", "replace": "// two"}, "failed")):
                with self.subTest(way=way, planted=planted):
                    self.files["tests/a.test.js"] = self.written(way)
                    self.assertEqual(self.check(planted)["verdict"], verdict)
                    self.assertEqual([tool["name"] for tool in self.described["next"]["tools"]], ["node", "node-packages"])

    def test_a_test_may_put_something_else_where_the_link_was(self):
        takes = "require('node:fs').unlinkSync('node_modules'); "
        for name, left in {"nothing": "", "a folder": "require('node:fs').mkdirSync('node_modules/own', {recursive: true}); ",
                           "a file": "require('node:fs').writeFileSync('node_modules', 'own'); "}.items():
            for planted, verdict in ((None, "passed"), ({"find": "= 1;", "replace": "= 7;"}, "passed"), ({"find": "// one", "replace": "// two"}, "failed")):
                with self.subTest(left=name, planted=planted):
                    self.files["tests/a.test.js"] = self.written("require").replace("=> { ", "=> { " + takes + left)
                    self.assertEqual(self.check(planted)["verdict"], verdict)

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "nobody is kept out of a folder here")
    def test_one_copy_that_cannot_be_cleared_away_keeps_no_other(self):
        shut = "if (one === 1) require('node:fs').chmodSync('.', 0o555); "  # so the unchanged copy stays, and the check has no result
        self.files["tests/a.test.js"] = self.written("require").replace("=> { ", "=> { " + shut)
        self.assertEqual(self.check({"find": "= 1;", "replace": "= 7;"}, left=1)["verdict"], "error")

    def test_a_failing_test_fails_beside_what_is_installed(self):
        self.files["tests/a.test.js"] = self.written("require").replace(", 3)", ", 4)")
        self.assertEqual(self.check()["verdict"], "failed")

    def test_a_package_that_is_not_there_is_said_to_be_missing(self):
        for way in self.USES:
            for planted in (None, {"find": "= 1;", "replace": "= 7;"}):
                for tool in (False, True):
                    with self.subTest(way=way, planted=planted, tool=tool):
                        self.files["tests/a.test.js"] = self.written(way).replace("'adder'", "'gone'").replace("'sums'", "'@some/gone'") if tool else self.written(way)
                        final = self.check(planted, tool)
                        self.assertEqual((final["verdict"], final.get("reason")), ("error", "package-not-found"))

    def test_a_file_the_binding_leaves_out_is_no_missing_package(self):
        self.files["tests/a.test.js"] = self.written("require").replace("../src/sum.js", "../src/gone.js")
        self.assertEqual(self.check()["reason"], "not-this-test")

    def test_a_run_says_where_the_packages_are_by_any_file_among_them(self):
        # Not every installer leaves a file of its own at the top, and a scope's @ may not stand in a run's argument.
        self.files["tests/a.test.js"] = self.written("require")
        # A tool may hold a name of more than 100 bytes (decision 0090), and a run can't name one.
        self.write(self.installed, {"@a/package.json": "{}\n", ".bin/run": "\n", "." + "a" * 100: "\n", "a" * 101 + "/package.json": "{}\n"})
        for left in (".modules.yaml", None):
            (self.installed / ".package-lock.json").unlink(missing_ok=True)
            if left is not None:
                (self.installed / left).touch()
            for planted in (None, {"find": "= 1;", "replace": "= 7;"}):
                with self.subTest(left=left, planted=planted):
                    self.assertEqual((self.check(planted)["verdict"], self.described["next"]["args"][-1]),
                                     ("passed", "${tool:node-packages}/" + (left or "adder/package.json")))
            (self.installed / ".modules.yaml").unlink(missing_ok=True)
        for name in ("adder", "sums"):
            shutil.rmtree(self.installed / name)
        self.assertEqual(self.check(), {"verdict": "unsupported", "reason": "no-nameable-package"})

    def test_a_binding_that_claims_installed_files_is_told_so(self):
        self.files |= {"tests/a.test.js": self.written("require"), "node_modules/adder/index.js": "module.exports = (a, b) => a + b;\n"}
        final = self.check()
        self.assertEqual((final["verdict"], final["reason"]), ("unsupported", "installed-files-claimed"))
        self.files["tests/node_modules/own.js"] = self.files.pop("node_modules/adder/index.js")  # a folder of that name elsewhere is the project's own
        self.assertEqual(self.check()["verdict"], "passed")
        # A file where the link has to stand, and a folder that is the same one where case doesn't count.
        for path, claimed in (("node_modules", True), ("Node_Modules/own.js", True), ("node_modules.js", False), ("tests/node_modules", False)):
            with self.subTest(path), chdir(self.root):
                said = provider.describe_run({**self.asked, "inputs": [*self.asked["inputs"], {"path": path, "identity": "sha256:" + "0" * 64}]})
                self.assertEqual(said.get("final"), {"verdict": "unsupported", "reason": "installed-files-claimed"} if claimed else None)

    def test_without_packages_a_run_is_as_before(self):
        self.files["tests/a.test.js"] = "const test = require('node:test');\ntest('adds', () => {});\n"
        self.assertEqual((self.check(tool=False)["verdict"], self.described["next"]["args"]), ("passed", ["--test", "--test-reporter=tap", "--", "tests/a.test.js"]))


class DefectVerdicts(unittest.TestCase):
    """What the runner's facts about a run mean (decision 0081)."""

    OBLIGATION = {"name": "k/add.test.js::adds::defect:off by one",
                  "config": {"file": "k/add.test.js", "test": "adds", "defect": ENTRY}}

    def judge(self, text: str, status, obligation: dict | None = None) -> tuple:
        with tempfile.TemporaryDirectory() as tmp:
            printed = pathlib.Path(tmp) / "printed.txt"
            printed.write_bytes(text.encode("utf-8"))
            final = provider.interpret(obligation or self.OBLIGATION, {"captured_output": {"path": str(printed)}, "exit_status": status})["final"]
        self.assertEqual(("strength" in final, "reach" in final), (final["verdict"] != "error",) * 2)
        return final["verdict"], final.get("reason")

    def test_what_a_failure_means(self):
        loading, hook, limit = ("testCodeFailure", "loading"), ("testCodeFailure", "TestHook"), ("testTimeoutFailure", None)
        late, passed = ("testCodeFailure", None), ("passed", None)
        for failures, answer in (
            ([OWN], passed), ([OWN, SUM], passed), ([SUM, OWN, STOPPED], passed),
            ([("uncaughtException", "Test")], passed), ([("unhandledRejection", "Test")], passed),
            # A load failure is named before anything else, a hook or a time limit before a failure nobody can trace.
            ([OWN, hook, limit, late, loading], ("error", "defect-broke-loading")),
            ([("hookFailed", "loading")], ("error", "defect-broke-loading")),
            ([OWN, late, hook], ("error", "not-the-tests-own-failure")),
            ([OWN, late, limit], ("error", "not-the-tests-own-failure")),
            ([OWN, ("hookFailed", "TestHook")], ("error", "not-the-tests-own-failure")),
            ([OWN, ("hookFailed", "Test")], ("error", "not-the-tests-own-failure")),
            ([OWN, ("testCodeFailure", "Suite")], ("error", "not-the-tests-own-failure")),
            ([("expectedFailure", None), SUM], ("error", "not-the-tests-own-failure")),
            ([OWN, ("somethingNew", "Test")], ("error", "not-the-tests-own-failure")),
            ([OWN, late], ("error", "failure-untraceable")),
            ([("uncaughtException", None), SUM], ("error", "failure-untraceable")),
            ([STOPPED], ("error", "not-the-tests-own-failure")), ([SUM], ("error", "not-the-tests-own-failure")),
        ):
            with self.subTest(failures=failures):
                self.assertEqual(self.judge(ran(*failures), 1), answer)

    def test_survived_when_the_named_test_passes(self):
        for text, status in ((ran(), 0), (ran(), 1), (ran(results=3), 1)):  # with 1, something else in the file failed
            with self.subTest(text=text, status=status):
                self.assertEqual(self.judge(text, status), ("failed", None))

    def test_a_result_that_is_not_the_named_tests_is_not_this_test(self):
        for text, status in ((ran(OWN, named=0), 1), (ran(OWN, named=2), 1), (ran(results=0, named=0, ok=None), 0), (ran(results=1, named=0, ok=None), 1),
                             (ran(marked=True), 0), (ran(OWN, marked=True), 1),
                             ("dodona-defect: ran {}\n", 2), ("dodona-defect: ran null\n", 1), ("dodona-defect: ran {\n", 1), ("", 1), ("", 2), (TEXT, 1)):
            with self.subTest(text=text, status=status):
                self.assertEqual(self.judge(text, status), ("error", "not-this-test"))

    def test_the_runners_own_line_is_its_first(self):
        # What Node itself prints when it starts may stand before it; what a test prints can't.
        for text, status, reason in ((STALE, 3, "stale-defect"), (CLEAN_FAILED, 4, "clean-copy-failed"), (UNKNOWN, 5, "defect-test-unknown"),
                                     (STALE + ran(OWN), 1, "not-this-test"), (CLEAN_FAILED + ran(OWN), 1, "not-this-test")):
            for before in ("", "(node:7) Warning: x\n"):
                with self.subTest(text=text, status=status, before=before):
                    self.assertEqual(self.judge(before + text, status), ("error", reason))
        self.assertEqual(self.judge("(node:7) Warning: x\n" + ran(OWN), 1), ("passed", None))
        self.assertEqual(self.judge(ran(OWN).replace("\n", "\r\n"), 1), ("passed", None))

    def plain(self, *results: str, **counts: int) -> str:
        """What Node prints about the file `k/add.test.js`, without the blocks between the results."""
        count = {"tests": len(results), "pass": sum(line.startswith("ok") for line in results), "fail": sum(line.startswith("not ok") for line in results),
                 "cancelled": 0, "skipped": 0, "todo": 0, **counts}
        return "TAP version 13\n" + "".join(line + "\n" for line in results) + f"1..{len(results)}\n" + "".join(f"# {what} {n}\n" for what, n in count.items())

    def test_a_line_ends_where_the_runner_ended_it(self):
        own = {"name": "k/add.test.js::adds", "config": {"file": "k/add.test.js", "test": "adds"}}
        for what, text, status, answer in (("a carriage return before each line's end", self.plain("ok 1 - adds").replace("\n", "\r\n"), 0, "passed"),
                                           ("one in what the test printed", "# a\rok 1 - adds\n" + self.plain("not ok 1 - adds"), 1, "failed")):
            with self.subTest(what=what):
                self.assertEqual(self.judge(text, status, own), (answer, None))

    def test_a_pass_needs_the_results_the_counts_and_the_exit_status_to_agree(self):
        file = {"name": "k/add.test.js", "config": {"file": "k/add.test.js"}}
        good, late = ("ok 1 - a", "ok 2 - b"), "not ok 1 - k/add.test.js"
        silent, apart = ("error", "no-test-ran"), ("error", "result-and-exit-disagree")
        for what, text, status, answer in (
            ("all agree", self.plain(*good), 0, ("passed", None)),
            ("another status", self.plain(*good), 1, apart),
            ("no status", self.plain(*good), None, apart),
            ("a status of its own", self.plain("ok 1 - a", "not ok 2 - b"), 7, apart),
            ("a failure that the status leaves out", self.plain("ok 1 - a", "not ok 2 - b"), 0, apart),
            ("one that only the counts tell of", self.plain(*good, fail=1), 0, apart),
            ("one that was stopped, by the counts", self.plain(*good, cancelled=1), 1, ("failed", None)),
            ("one that only a result tells of", self.plain("ok 1 - a", "not ok 2 - b", fail=0), 0, apart),
            ("no counts", "TAP version 13\nok 1 - a\nok 2 - b\n", 0, silent),
            ("nothing", "", 1, silent),
            ("what is to do fails", self.plain("ok 1 - a", "not ok 2 - b # TODO", fail=0, todo=1), 0, ("passed", None)),
            ("and an old Node counts that as a failure", self.plain("ok 1 - a", "not ok 2 - b # TODO", todo=1), 1, ("failed", None)),
            ("cases of what is to do pass, as an old Node counts them", self.plain("ok 1 - a # TODO", **{"tests": 2, "pass": 1, "todo": 1}), 0, silent),
            ("expected to fail, and nothing else", self.plain("ok 1 - a # EXPECTED FAILURE"), 0, silent),
            ("expected to fail for a reason, in a suite", "    ok 1 - i # EXPECTED FAILURE soon\n" + self.plain("ok 1 - s\n  ---\n  duration_ms: 1.5\n  type: 'suite'\n  ..."), 0, silent),
            ("cases of what is to do pass beside an empty suite, as an old Node counts them",
             "    ok 1 - i\n" + self.plain("ok 1 - a # TODO", "ok 2 - s\n  ---\n  duration_ms: 1.5\n  type: 'suite'\n  ...", **{"tests": 2, "pass": 1, "todo": 1}), 0, silent),
            ("a case of a suite passes", "    ok 1 - i\n" + self.plain("ok 1 - s\n  ---\n  duration_ms: 1.5\n  type: 'suite'\n  ..."), 0, ("passed", None)),
            ("a message looks like a case that passes",
             self.plain("not ok 1 - a # TODO\n  ---\n  duration_ms: 1.5\n  error: |-\n    ---\n    ok 1 - i\n    ...\n  code: 'ERR_TEST_FAILURE'\n  ...", "ok 2 - b # EXPECTED FAILURE", fail=0, todo=1), 0, silent),
            ("expected to fail, beside one that passes", self.plain("ok 1 - a # EXPECTED FAILURE", "ok 2 - b"), 0, ("passed", None)),
            ("the file's own result and no other", self.plain("ok 1 - k/add.test.js"), 0, silent),
            ("the same, as Windows writes it", self.plain("ok 1 - k\\\\add.test.js"), 0, silent),
            ("the same, in full", self.plain("not ok 1 - /tmp/work/k/add.test.js"), 1, silent),
            ("the same, in full on Windows", self.plain("not ok 1 - C:\\\\work\\\\k\\\\add.test.js"), 1, silent),
            ("the file's own failure after its tests", self.plain(*good, late), 1, ("failed", None)),
            ("a name that only ends like the file's", self.plain("ok 1 - bk/add.test.js"), 0, ("passed", None)),
            ("a name that ends with the file's", self.plain("ok 1 - loads b/k/add.test.js"), 0, ("passed", None)),
        ):
            with self.subTest(what=what):
                self.assertEqual(self.judge(text, status, file), answer)
        for what, results, status, answer in (
            ("another test passes", ("ok 1 - b",), 0, ("error", "not-this-test")),
            ("it is skipped, another passes", ("ok 1 - adds # SKIP", "ok 2 - b"), 0, ("error", "not-this-test")),
            ("it passes and the file fails after it", ("ok 1 - adds", late), 1, ("failed", None)),
            ("it is there twice", ("ok 1 - adds", "not ok 2 - adds"), 1, ("error", "not-this-test")),
        ):
            with self.subTest(named=what):
                self.assertEqual(self.judge(self.plain(*results), status, {"name": "k/add.test.js::adds", "config": {"file": "k/add.test.js", "test": "adds"}}), answer)

    def test_a_result_and_an_exit_status_that_disagree(self):
        for text, status in ((ran(OWN), 0), (ran(OWN), 7), (ran(OWN), None), (ran(), 2), (ran(), False), (STALE, 1), (CLEAN_FAILED, 1), (UNKNOWN, 1)):
            with self.subTest(text=text, status=status):
                self.assertEqual(self.judge(text, status), ("error", "not-this-test" if text in (STALE, CLEAN_FAILED, UNKNOWN) else "result-and-exit-disagree"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
