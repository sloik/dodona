"""Tests for how the replays of dodona's own models are counted as evidence (decision 0108). They need no kernel and no Node.

    python .github/site/test_replay_status.py
"""
from __future__ import annotations

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from mutation_status import identity, write
import canonical
import replay_status

ONE, TWO = "replays/goal/a.replay.json", "replays/tree/b.replay.json"
MISTAKES = {ONE: ["x", "y"], TWO: ["x"]}
PLANTED = {path: [f"{path}::defect:{name}" for name in names] for path, names in MISTAKES.items()}
NAMES = sorted([*PLANTED, *PLANTED[ONE], *PLANTED[TWO]])


class ReplayStatusTests(unittest.TestCase):
    """A small project of two replays with three planted mistakes, and what a run of it leaves behind. Each test makes one thing wrong."""

    def setUp(self):
        self.root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.output = self.root / "kept"
        for path, names in MISTAKES.items():
            write(self.root / path, b"{}")
            write(self.root / path.replace(".json", ".defects.json"), json.dumps([{"name": name} for name in names]).encode())
        self.rows = {name: {"replay": path, "after": "Up", "report": ["n"], "same_mistake_as": name[0]} for name, path in (("x", ONE), ("y", ONE), ("x of the tree", TWO))}
        write(self.root / replay_status.SOURCE, b'{"commit": "it"}')
        write(self.root / "checks.ledger", b"the ledger")
        judged = {name: {"preimage": {"inputs": {"expect": "violated" if "::" in name else "holds"}}, "mapping": ["m.js"], "specified_by": ["m.tla"],
                         **({"defect_of": name.partition("::")[0]} if "::" in name else {})} for name in NAMES}
        self.status = {
            "judged": {"obligations": judged, "intents": {"0006": {"criteria": {"3": {"gate": "hard", "checked_by": []}, "4": {"gate": "hard", "checked_by": list(NAMES)}}}}},
            "report": {"obligations": {name: {"status": "passed", "strength": [{"class": "trace-replay", "rank": "bounded"}]} for name in NAMES},
                       "intents": {"0006": {"criterion_levels": {"3": "none", "4": "bounded"}, "check_levels": {"4": dict.fromkeys(NAMES, "bounded")},
                                            "gates": dict(replay_status.GATES), "score": {"met": 1, "of": 2}}}}}
        self.peer, self.refused = {}, {}
        self.trace, self.entries, self.torn = [], [], False
        for number, name in enumerate(NAMES):
            path, _, mistake = name.partition("::defect:")
            check = {"name": name, "config": {"replay": path, **({"defect": {"name": mistake}} if mistake else {})}}
            self.say("provider", number, op="start", obligation=check)
            self.say("kernel", number, next={"args": []})
        for number, name in enumerate(NAMES):
            printed = f"what {name} printed".encode()
            write(self.root / f"out/{number}.txt", printed)
            report = {"exit_status": 0, "captured_output": {"path": f"out/{number}.txt", "identity": identity(printed)}}
            found = {"after": 1, "way": ["Up", "Stay"], "variables": [{"variable": "report", "model": "[n |-> 1, m |-> 1]", "code": "[n |-> 2, m |-> 1]"}]}
            self.say("provider", number + 100, op="run.result", check=number, report=report)
            self.say("kernel", number + 100, final={"verdict": "passed", "summary": {"outcome": "different", "found": found} if "::" in name else {"outcome": "same"}})
            self.entries.append({"kind": "evidence", "body": {
                "obligation": name, "verdict": "passed", "level": "bounded", "strength": {"class": "trace-replay", "rank": "bounded"}, "reach": {"finished": True},
                "runs": [{"report": canonical.identity(report), "output": identity(printed)}]}})

    def say(self, to: str, number: int, **body) -> None:
        self.trace.append({"to": to, "message": {"id": number, "capability": "conformance.check", "body": body}})

    def said(self, name: str, op: str) -> dict:
        """What was said last about this check: its `start`, its `run.result`, or the `final` verdict."""
        number = NAMES.index(name) + (0 if op == "start" else 100)
        return [event["message"]["body"] for event in self.trace if event["message"]["id"] == number and (event["message"]["body"].get("op") == op or op in event["message"]["body"])][-1]

    def forget(self, name: str) -> None:
        """Take everything out of the transcript that was said about this check."""
        self.trace = [event for event in self.trace if event["message"]["id"] % 100 != NAMES.index(name)]

    def record(self) -> dict:
        if not self.refused:  # a run that is refused leaves no transcript
            write(self.root / "trace.json", json.dumps([{"to": "provider", "message": {"type": "shutdown"}}, *self.trace]).encode())
        write(self.root / "replays/planted.json", json.dumps({"others": self.rows}).encode())

        def run_and_judge(root, status, kernel, **how):
            self.how = how
            return self.refused or {**self.status, "counts": {}, "not_answered": []}, self.status, self.peer or self.status

        with patch.object(replay_status, "run_and_judge", run_and_judge), patch.object(replay_status, "answer", lambda command, request: {"torn": self.torn, "entries": self.entries}):
            return replay_status.record_replays(self.root, {}, self.root / "kernel", self.output)

    @contextlib.contextmanager
    def refuses(self, what: str, words: str):
        """Make one thing wrong in here, and the run is refused with these words. Nothing is kept, and the next mistake starts afresh."""
        with self.subTest(what):
            yield
            told = "nothing, and it was counted"
            try:
                self.record()
            except (OSError, ValueError, KeyError) as why:
                told = str(why)
            self.assertIn(words, told)
            self.assertFalse(self.output.exists())
        self.doCleanups()
        self.setUp()

    def test_a_counted_run_keeps_what_each_replay_left_behind(self):
        self.assertEqual(self.record(), self.status)
        kept = {path.relative_to(self.output).as_posix(): path.read_bytes() for path in self.output.rglob("*") if path.is_file()}
        self.assertEqual({name: text for name, text in kept.items() if name.startswith("runs/")}, {
            f"runs/{where}.txt": f"what {name} printed".encode() for where, name in (
                ("goal/a", ONE), ("goal/a/x", PLANTED[ONE][0]), ("goal/a/y", PLANTED[ONE][1]), ("tree/b", TWO), ("tree/b/x", PLANTED[TWO][0]))})
        self.assertEqual({name for name in kept if not name.startswith("runs/")}, {"checks.ledger", "trace.json", "source.json", "run.json", "status.json"})
        self.assertEqual((kept["checks.ledger"], kept["source.json"], json.loads(kept["status.json"])), (b"the ledger", b'{"commit": "it"}', self.status))

    def test_a_run_has_the_time_for_all_replays_one_after_the_other(self):
        self.record()
        self.assertEqual({name: self.how[name] for name in ("batch_wait_floor_ms", "ledger", "transcript")},
                         {"batch_wait_floor_ms": 3_600_000, "ledger": "checks.ledger", "transcript": "trace.json"})
        self.assertGreater(self.how["timeout"], 3600)

    def test_a_planted_mistake_counts_only_where_its_row_says(self):
        for what, change, words in (
            ("another step", {"after": "Stay"}, "1 of 5 replays did not end as they have to. " + PLANTED[ONE][1] + ": it shows first after Up, in n, and the row y says after Stay, in n"),
            ("another part of the report", {"report": ["m", "n"]}, "it shows first after Up, in n, and the row y says after Up, in m, n"),
            ("another replay", {"replay": TWO}, "it shows first after Up, in n, and replays/planted.json has no row about it"),
        ):
            with self.refuses(what, words):
                self.rows["y"].update(change)

    def test_a_replay_that_did_not_pass_says_where_it_first_differed(self):
        with self.refuses("a difference", f'1 of 5 replays did not end as they have to. {ONE}: failed: {{"outcome": "different", "found": "here"}}'):
            self.said(ONE, "final")["final"].update(verdict="failed", summary={"outcome": "different", "found": "here"})
        with self.refuses("a mistake that nobody noticed", f'{PLANTED[TWO][0]}: failed: {{"outcome": "same"}}'):
            self.said(PLANTED[TWO][0], "final")["final"].update(verdict="failed", summary={"outcome": "same"})

    def test_the_run_and_both_kernels_say_the_same_of_exactly_these_checks(self):
        with self.refuses("a run that was refused", "refused with bad-input: 'why'"):
            self.refused = {"refused": "bad-input", "detail": "why"}
        with self.refuses("another answer of the second kernel", "must agree"):
            self.peer = {"report": {}}
        with self.refuses("a check that the kernels don't list", "did not pass"):
            del self.status["report"]["obligations"][PLANTED[ONE][0]]
        with self.refuses("a planted mistake that was to hold", f"the planted defect {PLANTED[ONE][0]} was not caught"):
            self.status["judged"]["obligations"][PLANTED[ONE][0]]["preimage"]["inputs"]["expect"] = "holds"
        with self.refuses("a replay without a planted mistake", "at least one planted defect"):
            write(self.root / TWO.replace(".json", ".defects.json"), b"[]")
            self.forget(PLANTED[TWO][0])
        with self.refuses("no replay at all", "no replay is staged"):
            for path in MISTAKES:
                (self.root / path).unlink()

    def test_the_criterion_rests_on_exactly_the_replays_at_their_level(self):
        links = "criterion 4 must be hard, and must link each replay and each mistake planted beside one, and nothing else"
        for what, change, words in (
            ("a replay that it doesn't link", {"checked_by": NAMES[1:]}, links), ("a check of another kind", {"checked_by": [*NAMES, "conformance/project/x.test.js::x"]}, links),
            ("a replay that it links twice", {"checked_by": [*NAMES, ONE]}, links), ("a soft gate", {"gate": "soft"}, links), ("no criterion 4", None, links),
        ):
            with self.refuses(what, words):
                criteria = self.status["judged"]["intents"]["0006"]["criteria"]
                criteria["4"] = {**criteria["4"], **change} if change else {}
        with self.refuses("a weaker level", "criterion 4 does not reach bounded"):
            self.status["report"]["intents"]["0006"]["criterion_levels"]["4"] = "sampled"

    def test_another_report_counts_the_replays_by_the_same_rules(self):
        """The combined trace asks this of its own report."""
        replay_status.require_counted(self.status, PLANTED)
        self.status["report"]["obligations"][PLANTED[ONE][0]]["status"] = "failed"
        with self.assertRaisesRegex(ValueError, f"the planted defect {PLANTED[ONE][0]} was not caught"):
            replay_status.require_counted(self.status, PLANTED)

    def test_nothing_else_is_counted_beside_the_replays(self):
        beside = "counts something else here than criterion 4 on its replays"
        with self.refuses("another criterion on a replay", beside):
            self.status["judged"]["intents"]["0006"]["criteria"]["3"]["checked_by"] = [ONE]
        with self.refuses("another gate", beside):
            self.status["report"]["intents"]["0006"]["gates"].update(hard=3, soft=1)
        with self.refuses("another score", beside):
            self.status["report"]["intents"]["0006"]["score"]["met"] = 2

    def test_the_ledger_holds_one_finished_replay_for_each_check(self):
        for what, change in (("a verdict", {"verdict": "failed"}), ("a level", {"level": "sampled"}), ("a rank", {"strength": {"class": "trace-replay", "rank": "sampled"}}),
                             ("a method", {"strength": {"class": "test", "rank": "bounded"}}), ("an end", {"reach": {"finished": False}}), ("a name", {"obligation": ONE})):
            with self.refuses(f"an entry with {what} of its own", "the ledger does not hold one finished replay for each check"):
                self.entries[-1]["body"].update(change)
        with self.refuses("an entry of another kind", "the ledger does not hold one finished replay for each check"):
            self.entries[-1]["kind"] = "undecided"
        with self.refuses("an entry too many", "the ledger does not hold one finished replay for each check"):
            self.entries.append(self.entries[-1])
        with self.refuses("an entry too few", "the ledger does not hold one finished replay for each check"):
            self.entries.pop()
        with self.refuses("a torn last entry", "the ledger does not hold one finished replay for each check"):
            self.torn = True

    def test_the_transcript_gives_each_check_one_run_and_one_verdict(self):
        with self.refuses("a check that starts twice", f"the transcript starts {ONE} twice"):
            self.say("provider", 50, op="start", obligation=self.said(ONE, "start")["obligation"])
        with self.refuses("two checks under one number", "the transcript has two requests with the number 0"):
            self.say("provider", 0, op="start", obligation={"name": "another", "config": {"replay": "another"}})
        with self.refuses("a run under the number of a check", "the transcript has two requests with the number 0"):
            self.say("provider", 0, **self.said(ONE, "run.result"))
        with self.refuses("two runs of a check", f"the transcript has two runs of {ONE}"):
            self.say("provider", 50, **self.said(ONE, "run.result"))
        with self.refuses("a verdict before any run", f"the transcript has a verdict on {ONE} without a run"):
            self.say("kernel", 0, final={"verdict": "passed"})
        with self.refuses("a verdict on nothing", "the transcript has a verdict on no check without a run"):
            self.say("kernel", 50, final={"verdict": "passed"})
        with self.refuses("a run without a verdict", f"1 checks have no verdict on a run, the first of them {TWO}"):
            del self.said(TWO, "final")["final"]
        with self.refuses("a report that the ledger's receipt isn't of", "differs from the native report or retained test output"):
            self.said(TWO, "run.result")["report"]["exit_status"] = 1

    def test_no_second_verdict_covers_up_the_first(self):
        """The one that a row is held against has to be the only one."""
        for what, first in (("the same again", {}), ("a failure before it", {"verdict": "failed"}), ("another place before it", {"summary": {"outcome": "different", "found": "elsewhere"}})):
            with self.refuses(what, f"the transcript has two verdicts on {PLANTED[ONE][1]}"):
                last = self.said(PLANTED[ONE][1], "final")["final"]
                self.say("kernel", 100 + NAMES.index(PLANTED[ONE][1]), final=dict(last))
                last.update(first)

    def test_each_check_ran_under_its_own_name(self):
        """A planted mistake that ran as a plain replay, or as its neighbour, says nothing about its own row."""
        for what, name, config, runs_as in (("a mistake that wasn't planted", PLANTED[ONE][1], {"replay": ONE}, f"{ONE} with nothing planted"),
                                            ("a mistake that only the path names", PLANTED[ONE][1], {"replay": PLANTED[ONE][1]}, f"{PLANTED[ONE][1]} with nothing planted"),
                                            ("another mistake", PLANTED[ONE][1], {"replay": ONE, "defect": {"name": "x"}}, f"{ONE} with x planted"),
                                            ("another replay", ONE, {"replay": TWO}, f"{TWO} with nothing planted")):
            with self.refuses(what, f"the transcript starts {name} as the replay {runs_as}"):
                self.said(name, "start")["obligation"]["config"] = config

    def test_the_transcript_is_about_the_staged_checks_and_no_others(self):
        others = "the transcript is about other checks than the staged ones, the first of them "
        with self.refuses("a check that nobody staged", others + "another"):
            self.say("provider", 50, op="start", obligation={"name": "another", "config": {"replay": "another"}})
            self.say("provider", 150, op="run.result", check=50, report=self.said(ONE, "run.result")["report"])
            self.say("kernel", 150, final={"verdict": "passed"})
        with self.refuses("a staged check that it leaves out", others + TWO):
            self.forget(TWO)

    def test_what_a_replay_printed_is_what_its_receipt_names(self):
        with self.refuses("a changed output", "differs from the native report or retained test output"):
            (self.root / "out/0.txt").write_bytes(b"something else")

    def test_the_command_says_what_it_counted_and_writes_over_nothing(self):
        def stage(commit, root):
            for path, names in MISTAKES.items():
                write(root / path, b"{}")
                write(root / path.replace(".json", ".defects.json"), json.dumps([{"name": name} for name in names]).encode())
            return {"of": commit}

        def record(root, status, kernel, output):
            if self.refused:
                raise ValueError("why")
            asked.append((status, kernel.name, output))
            return self.status

        def ended():
            said, aside = io.StringIO(), io.StringIO()
            with patch.object(sys, "argv", ["it", "--kernel", "k", "--output", str(self.output)]), contextlib.redirect_stdout(said), contextlib.redirect_stderr(aside):
                return replay_status.main(), said.getvalue(), aside.getvalue()
        asked = []
        with patch.object(replay_status, "stage_project", stage), patch.object(replay_status, "record_replays", record), patch.object(replay_status, "git", lambda *words: b"abc\n"):
            status, said, aside = ended()
            how = "conformance: trace-replay against m.tla"
            self.assertEqual((status, json.loads(said), aside), (0, {"commit": "abc", "intent": "0006", "criteria": ["4"], "replays": 2, "planted": 3, "score": {"met": 1, "of": 2},
                                                                    "level": f"bounded (check {ONE}, {how}; check {TWO}, {how})"}, ""))
            self.refused = {"refused": "why"}
            self.assertEqual(ended(), (1, "", "replays refused: why\n"))
            self.refused = {}
            self.output.mkdir()
            self.assertEqual(ended(), (1, "", "replays refused: the output of the replays already exists\n"))
        self.assertEqual(asked, [({"of": "abc"}, "k", self.output)])

    def test_the_staged_project_holds_what_the_replays_need_and_nothing_that_would_count_as_code(self):
        commit = replay_status.git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
        bound, provider = replay_status.stage_inputs(commit, self.root / "staged"), replay_status.run_replays.provider
        with contextlib.chdir(self.root / "staged"):
            listed = provider.enumerate_obligations({"files": [{"path": path} for path in bound]})
            self.assertEqual((sorted(check["name"] for check in listed["obligations"]), listed["rejected"]), (replay_status.every_check(replay_status.planted_beside(pathlib.Path())), []))
        self.assertEqual({path for check in listed["obligations"] for path in check["targets"] if not path.startswith("kernel2/")}, set())
        there = {path.relative_to(self.root / "staged").as_posix() for path in (self.root / "staged").rglob("*") if path.is_file()}
        self.assertEqual(there, {*bound, "replays/planted.json", *replay_status.CODE, replay_status.SOURCE})
        manifest = json.loads((self.root / "staged" / replay_status.SOURCE).read_bytes())
        self.assertEqual((manifest["commit"], manifest["inputs"]), (commit, {path: identity((self.root / "staged" / path).read_bytes()) for path in there - {replay_status.SOURCE}}))
        with patch.object(replay_status, "tracked_files", lambda commit, all_of=replay_status.tracked_files: all_of(commit) - {"kernel2/status.js"}):
            with self.assertRaisesRegex(ValueError, "missing or are not regular Git files: kernel2/status.js$"):
                replay_status.stage_inputs(commit, self.root / "again")

    def test_the_project_binds_the_replays_and_the_goals_and_starts_no_other_provider(self):
        commit = replay_status.git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
        given = {"dodona.node-test": {"command": ["node"]}, "dodona.intent.markdown": {"command": ["goals"]}}
        with patch.object(replay_status, "native_status_request", lambda commit, root, writer: {"site": {"writer": writer, "providers": dict(given)}}):
            request = replay_status.stage_project(commit, self.root / "staged")
        self.assertEqual(request, {"site": {"writer": "dodona-replays", "providers": {**replay_status.PROVIDER, "dodona.intent.markdown": given["dodona.intent.markdown"]}}})
        replays, goals = tomllib.loads((self.root / "staged/dodona.toml").read_text(encoding="utf-8"))["binding"]
        self.assertEqual((replays["provider"], replays["capabilities"]), ("dodona.replay", ["obligation.enumerate", "conformance.check"]))
        manifest = json.loads((self.root / "staged" / replay_status.SOURCE).read_bytes())
        self.assertEqual(replays["match"], sorted(manifest["inputs"].keys() - {"replays/planted.json", *replay_status.CODE}))
        self.assertEqual((goals["provider"], goals["match"]), ("dodona.intent.markdown", ["intents/[0-9]*.md"]))
        self.assertTrue(list((self.root / "staged/intents").glob("0006-*.md")))


if __name__ == "__main__":
    unittest.main()
