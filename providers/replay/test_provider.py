"""Tests of the provider that replays a model's steps on the code (decision 0100), and of the program that writes the list of steps.

    python3 providers/replay/test_provider.py

The project is the one that the provider kit judges it with, conformance/provider/replay-fixture.json: a door with a lock, its model and
a mapping. What the provider lists and what it refuses is tested on that project with one change at a time. Its verdicts are tested on
what its runner says, and end to end, by running the runner it describes in a temporary folder. The dumps are what TLC 1.7.4 wrote for
three small models, and the logs are the lines of its logs that say what it read and counted.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import provider  # noqa: E402
import steps_from_tlc  # noqa: E402

sys.path.insert(0, str(HERE.parent.parent / "tools"))
import canonical  # noqa: E402
import host  # noqa: E402  the host's rules for an obligation's lists and for what a run may ask for

NODE = {"name": "node", "version": "24.23.0", "digest": "sha256:" + "1" * 64}  # as a host names the tool to a check; the tests run the one on the PATH
PLATFORM = {"os": "linux", "arch": "x86_64"}
FIXTURE = {path.removeprefix("project/"): text for path, text in
           json.loads((HERE.parent.parent / "conformance" / "provider" / "replay-fixture.json").read_text(encoding="utf-8"))["files"].items() if path.startswith("project/")}
DOOR = {path: text for path, text in FIXTURE.items() if "jammed" not in path}
CHECK, LIST, CODE, MAPPING, DEFECTS = "door.replay.json", "formal/Door.steps.json", "door.js", "door.mapping.js", "door.replay.defects.json"
MOST = 9007199254740991  # the last whole number that JavaScript doesn't take for another one
# Code that prints a whole text. A single writeSync may put only a part of it into a pipe, and what console.error has still to write when the process ends is lost
# on some systems.
PRINT = """const print = (to, text) => {
  for (let bytes = Buffer.from(text); bytes.length > 0;) {
    try {
      bytes = bytes.subarray(require('fs').writeSync(to, bytes));
    } catch (err) {
      if (err.code !== 'EAGAIN') throw err;
    }
  }
};
"""

DOOR_DUMP = r"""strict digraph DiskGraph {
nodesep=0.35;
subgraph cluster_graph {
color="white";
-4160076303718660980 [label="/\\ open = FALSE\n/\\ locked = FALSE",style = filled]
-4160076303718660980 -> -6477706613455851722 [label="Open",color="black",fontcolor="black"];
-6477706613455851722 [label="/\\ open = TRUE\n/\\ locked = FALSE"];
-4160076303718660980 -> 8268553452077906527 [label="Lock",color="black",fontcolor="black"];
8268553452077906527 [label="/\\ open = FALSE\n/\\ locked = TRUE"];
-6477706613455851722 -> -4160076303718660980 [label="Close",color="black",fontcolor="black"];
8268553452077906527 -> -4160076303718660980 [label="Unlock",color="black",fontcolor="black"];
{rank = same; -4160076303718660980;}
{rank = same; 8268553452077906527;-6477706613455851722;}
}
}
"""
DOOR_LOG = """Parsing file /work/door/Door.tla
Finished computing initial states: 1 distinct state generated at 2026-12-29 00:43:16.
Model checking completed. No error has been found.
5 states generated, 3 distinct states found, 0 states left on queue.
"""
# One variable for each kind of value, and one whose text goes over two lines.
VALUES = r"""---------------------------- MODULE Values ----------------------------
EXTENDS Integers, Sequences
CONSTANTS a, b
VARIABLES number, members, list, record, table, who, long

vars == <<number, members, list, record, table, who, long>>

Init == /\ number = -1
        /\ members = {}
        /\ list = <<>>
        /\ record = [name |-> "say \"x\"", on |-> FALSE]
        /\ table = [x \in {a, b} |-> 0]
        /\ who \in {a, b}
        /\ long = {}

Turn == /\ number < 1
        /\ number' = number + 1
        /\ members' = members \cup {number}
        /\ list' = Append(list, <<who, number>>)
        /\ record' = [record EXCEPT !.on = ~@]
        /\ table' = [table EXCEPT ![who] = @ + 1]
        /\ who' = IF who = a THEN b ELSE a
        /\ long' = long \cup {[from |-> "a text that takes some room", number |-> number]}

Spec == Init /\ [][Turn]_vars
=======================================================================
"""
VALUES_DUMP = r"""strict digraph DiskGraph {
nodesep=0.35;
subgraph cluster_graph {
color="white";
5553317702737821718 [label="/\\ long = {}\n/\\ number = -1\n/\\ record = [name |-> \"say \\\"x\\\"\", on |-> FALSE]\n/\\ who = a\n/\\ table = (a :> 0 @@ b :> 0)\n/\\ list = <<>>\n/\\ members = {}",style = filled]
-2153400003822952832 [label="/\\ long = {}\n/\\ number = -1\n/\\ record = [name |-> \"say \\\"x\\\"\", on |-> FALSE]\n/\\ who = b\n/\\ table = (a :> 0 @@ b :> 0)\n/\\ list = <<>>\n/\\ members = {}",style = filled]
5553317702737821718 -> 1326842562919877467 [label="Turn",color="black",fontcolor="black"];
1326842562919877467 [label="/\\ long = {[number |-> -1, from |-> \"a text that takes some room\"]}\n/\\ number = 0\n/\\ record = [name |-> \"say \\\"x\\\"\", on |-> TRUE]\n/\\ who = b\n/\\ table = (a :> 1 @@ b :> 0)\n/\\ list = <<<<a, -1>>>>\n/\\ members = {-1}"];
-2153400003822952832 -> -3638684919545802370 [label="Turn",color="black",fontcolor="black"];
-3638684919545802370 [label="/\\ long = {[number |-> -1, from |-> \"a text that takes some room\"]}\n/\\ number = 0\n/\\ record = [name |-> \"say \\\"x\\\"\", on |-> TRUE]\n/\\ who = a\n/\\ table = (a :> 0 @@ b :> 1)\n/\\ list = <<<<b, -1>>>>\n/\\ members = {-1}"];
1326842562919877467 -> -8301207108085421984 [label="Turn",color="black",fontcolor="black"];
-8301207108085421984 [label="/\\ long = { [number |-> -1, from |-> \"a text that takes some room\"],\n  [number |-> 0, from |-> \"a text that takes some room\"] }\n/\\ number = 1\n/\\ record = [name |-> \"say \\\"x\\\"\", on |-> FALSE]\n/\\ who = a\n/\\ table = (a :> 1 @@ b :> 1)\n/\\ list = <<<<a, -1>>, <<b, 0>>>>\n/\\ members = {-1, 0}"];
-3638684919545802370 -> -3787805483709842183 [label="Turn",color="black",fontcolor="black"];
-3787805483709842183 [label="/\\ long = { [number |-> -1, from |-> \"a text that takes some room\"],\n  [number |-> 0, from |-> \"a text that takes some room\"] }\n/\\ number = 1\n/\\ record = [name |-> \"say \\\"x\\\"\", on |-> FALSE]\n/\\ who = b\n/\\ table = (a :> 1 @@ b :> 1)\n/\\ list = <<<<b, -1>>, <<a, 0>>>>\n/\\ members = {-1, 0}"];
{rank = same; 5553317702737821718;-2153400003822952832;}
{rank = same; 1326842562919877467;-3638684919545802370;}
}
}
"""
VALUES_LOG = """Parsing file /work/values/Values.tla
Parsing file /tmp/Integers.tla
Parsing file /tmp/Sequences.tla
Parsing file /tmp/Naturals.tla
Finished computing initial states: 2 distinct states generated at 2026-12-29 00:43:18.
Model checking completed. No error has been found.
6 states generated, 6 distinct states found, 0 states left on queue.
"""
# TLC counts and writes these steps in ways of their own: two parameters give the same one, one changes nothing, and a first state comes twice.
COUNT = {"Count.tla": r"""---- MODULE Count ----
EXTENDS Naturals, Limits
VARIABLE n
Init == n = 0 \/ n = 0 \/ n = 1 \/ n = 3
Up == n < 3 /\ n' = n + 1
Jump == \E k \in {1, 2} : n < 2 /\ n' = 3
Rest == n = 3 /\ UNCHANGED n
Next == Up \/ Jump \/ Rest
Spec == Init /\ [][Next]_n /\ WF_n(Next)
Small == n < Most
NotTwo == n' # 2
Ends == <>(n = 3)
====
""", "Limits.tla": """---- MODULE Limits ----
EXTENDS Naturals
Most == 1 + 1
====
"""}
# With a temporal property it writes a dashed line for each state too.
LIVE_DUMP = """strict digraph DiskGraph {
nodesep=0.35;
subgraph cluster_graph {
color="white";
-7289598846775460615 [label="n = 0",style = filled]
-5002151522364771816 [label="n = 1",style = filled]
-427540549684285478 [label="n = 3",style = filled]
-7289598846775460615 -> -5002151522364771816 [label="Up",color="black",fontcolor="black"];
-7289598846775460615 -> -427540549684285478 [label="Jump",color="black",fontcolor="black"];
-7289598846775460615 -> -427540549684285478 [label="Jump",color="black",fontcolor="black"];
-7289598846775460615 -> -7289598846775460615 [style="dashed"];
-5002151522364771816 -> -2714544764469681861 [label="Up",color="black",fontcolor="black"];
-2714544764469681861 [label="n = 2"];
-5002151522364771816 -> -427540549684285478 [label="Jump",color="black",fontcolor="black"];
-5002151522364771816 -> -427540549684285478 [label="Jump",color="black",fontcolor="black"];
-5002151522364771816 -> -5002151522364771816 [style="dashed"];
-427540549684285478 -> -427540549684285478 [label="Rest",color="black",fontcolor="black"];
-427540549684285478 -> -427540549684285478 [style="dashed"];
-2714544764469681861 -> -427540549684285478 [label="Up",color="black",fontcolor="black"];
-2714544764469681861 -> -2714544764469681861 [style="dashed"];
{rank = same; -427540549684285478;-5002151522364771816;-7289598846775460615;}
{rank = same; -2714544764469681861;}
}
}
"""
LIVE_LOG = """Parsing file /work/count/Count.tla
Parsing file /tmp/Naturals.tla
Parsing file /work/count/Limits.tla
Finished computing initial states: 4 states generated, with 3 of them distinct at 2026-12-29 02:20:32.
Progress(2) at 2026-12-29 02:20:32: 12 states generated, 4 distinct states found, 0 states left on queue.
Model checking completed. No error has been found.
12 states generated, 4 distinct states found, 0 states left on queue.
"""
# With a constraint it counts what it doesn't write: here steps and a first state, and with one on steps only steps.
STATES_DUMP = """strict digraph DiskGraph {
nodesep=0.35;
subgraph cluster_graph {
color="white";
4254430829716693410 [label="n = 0",style = filled]
8342607151178238418 [label="n = 1",style = filled]
4254430829716693410 -> 8342607151178238418 [label="Up",color="black",fontcolor="black"];
{rank = same; 8342607151178238418;4254430829716693410;}
}
}
"""
STATES_LOG = """Parsing file /work/count/Count.tla
Parsing file /tmp/Naturals.tla
Parsing file /work/count/Limits.tla
Finished computing initial states: 4 states generated, with 2 of them distinct at 2026-12-29 02:20:34.
Model checking completed. No error has been found.
10 states generated, 2 distinct states found, 0 states left on queue.
"""
STEPS_DUMP = """strict digraph DiskGraph {
nodesep=0.35;
subgraph cluster_graph {
color="white";
-5377777782213008482 [label="n = 0",style = filled]
-909635806314625330 [label="n = 1",style = filled]
9159303656951336046 [label="n = 3",style = filled]
-5377777782213008482 -> -909635806314625330 [label="Up",color="black",fontcolor="black"];
-5377777782213008482 -> 9159303656951336046 [label="Jump",color="black",fontcolor="black"];
-5377777782213008482 -> 9159303656951336046 [label="Jump",color="black",fontcolor="black"];
-909635806314625330 -> 9159303656951336046 [label="Jump",color="black",fontcolor="black"];
-909635806314625330 -> 9159303656951336046 [label="Jump",color="black",fontcolor="black"];
9159303656951336046 -> 9159303656951336046 [label="Rest",color="black",fontcolor="black"];
{rank = same; 9159303656951336046;-909635806314625330;-5377777782213008482;}
}
}
"""
STEPS_LOG = """Parsing file /work/count/Count.tla
Parsing file /tmp/Naturals.tla
Parsing file /work/count/Limits.tla
Finished computing initial states: 4 states generated, with 3 of them distinct at 2026-12-29 02:20:35.
Model checking completed. No error has been found.
11 states generated, 3 distinct states found, 0 states left on queue.
"""


def identity(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def once(text: str, find: str, put: str) -> str:
    if text.count(find) != 1:
        raise AssertionError(f"{find!r} stands there {text.count(find)} times")
    return text.replace(find, put)


class Steps(unittest.TestCase):
    """steps_from_tlc.py: from what TLC wrote to the list that a replay reads."""

    def written(self, dump: str = DOOR_DUMP, log: str = DOOR_LOG, config: str = DOOR["formal/Door.cfg"], model: dict | None = None, named: tuple = (), out: str = "d.json", settings: str = "formal/Door.cfg") -> tuple[int, str, str]:
        """The command's exit status, the list that stands there afterwards and what was refused, for a model in a folder of its own: the
        door's, if no other one is given. `self.told` is what the command said, with `out` for the whole name it was given."""
        model = model or {"formal/Door.tla": DOOR["formal/Door.tla"]}
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for path, text in {**{f"p/{path}": text for path, text in model.items()}, "p/formal/Door.cfg": config, "d.dot": dump, "d.txt": log, "d.json": "an old list"}.items():
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
            typed = f"{root.as_posix()}/./{out}"  # no system would write it so by itself
            words = ["steps", "--root", str(root / "p"), "--dump", str(root / "d.dot"), "--log", str(root / "d.txt"), "--config", settings, "--out", typed]
            words += [word for path in named or model for word in ("--model", path)]
            with patch.object(sys, "argv", words), contextlib.redirect_stdout(io.StringIO()) as told, contextlib.redirect_stderr(io.StringIO()) as refused:
                status = steps_from_tlc.main()
            self.told = told.getvalue().replace(typed, out)
            self.assertEqual(sorted(path.name for path in root.iterdir()), ["d.dot", "d.json", "d.txt", "p"])  # and nothing beside them stays behind
            return status, (root / "d.json").read_bytes().decode("utf-8"), refused.getvalue()

    def refused(self, words: str, **change) -> None:
        status, there, why = self.written(**change)
        self.assertEqual((status, there, self.told), (2, "an old list", ""))
        self.assertIn(words, why)

    def test_the_list_of_the_fixture_is_what_the_dump_gives(self):
        self.assertEqual(self.written(), (0, DOOR[LIST], ""))
        self.assertEqual(self.told, "d.json: 3 states, 4 steps\n")

    def test_a_file_has_one_name_in_the_list_however_it_was_typed(self):
        for door in ("./formal/Door", str(pathlib.PurePath("formal/Door"))):  # on Windows the second one has a backslash
            with self.subTest(door=door):
                self.assertEqual(self.written(named=(door + ".tla",), settings=door + ".cfg"), (0, DOOR[LIST], ""))

    def test_a_list_that_cannot_be_written_is_told(self):
        self.refused("gone", out="gone/d.json")

    def test_a_disk_that_fills_up_leaves_the_old_list(self):
        write = pathlib.Path.write_bytes

        def full(path: pathlib.Path, content: bytes) -> int:
            if b"made_from" not in content:
                return write(path, content)
            write(path, content[:7])
            raise OSError("no space is left")
        with patch.object(pathlib.Path, "write_bytes", full):
            self.refused("no space is left")

    def test_the_list_takes_the_place_of_nothing_it_is_made_from(self):
        for out in ("d.dot", "d.txt", "p/formal/Door.tla", "p/formal/Door.cfg", "p/formal/../formal/Door.cfg"):
            with self.subTest(out=out):
                self.refused("would take its place", out=out)

    def test_a_log_that_windows_powershell_wrote_is_read(self):
        for order in ("utf-16-le", "utf-16-be"):
            with self.subTest(order=order):
                self.assertEqual(self.written(log=("\ufeff" + DOOR_LOG.replace("\n", "\r\n")).encode(order)), (0, DOOR[LIST], ""))

    def test_the_list_holds_the_steps_that_the_four_actions_have(self):
        # Worked out here from the model's text, without TLC: when an action can be taken, and what it changes.
        actions = {"Open": ({"open": False, "locked": False}, {"open": True}), "Close": ({"open": True}, {"open": False}),
                   "Lock": ({"open": False, "locked": False}, {"locked": True}), "Unlock": ({"locked": True}, {"locked": False})}
        begun, met, steps = {"open": False, "locked": False}, [], set()
        waiting = [begun]
        while waiting:
            state = waiting.pop()
            if state in met:
                continue
            met.append(state)
            for name, (when, then) in actions.items():
                if when.items() <= state.items():
                    waiting.append({**state, **then})
                    steps.add((json.dumps(state, sort_keys=True), name, json.dumps({**state, **then}, sort_keys=True)))
        found = steps_from_tlc.steps_of(DOOR_DUMP, DOOR_LOG)
        states = [json.dumps(dict(zip(found["variables"], state)), sort_keys=True) for state in found["states"]]
        self.assertEqual({(states[start], name, states[end]) for start, name, end in found["next"]}, steps)
        self.assertEqual((sorted(states), [states[n] for n in found["first"]]), (sorted(json.dumps(state, sort_keys=True) for state in met), [json.dumps(begun, sort_keys=True)]))

    def read(self, text: str) -> object:
        try:
            return steps_from_tlc.value_of(text)
        except steps_from_tlc.NotReadable as err:
            return f"refused: {err}"

    def test_every_kind_of_value_is_read(self):
        a, b = {"model_value": "a"}, {"model_value": "b"}
        for text, value in {
                "-1": -1, "TRUE": True, "FALSE": False, r'"say \"x\"\n"': 'say "x"\n', "a": a, "1st": {"model_value": "1st"}, "{}": {"set": []}, "<<>>": {"sequence": []},
                "{2, 1}": {"set": [1, 2]}, "-1..2": {"set": [-1, 0, 1, 2]}, "2..1": {"set": []}, "<<2, <<a>>, {b}>>": {"sequence": [2, {"sequence": [a]}, {"set": [b]}]},
                "[on |-> TRUE, at |-> 2]": {"record": {"at": 2, "on": True}}, "(b :> 1 @@ a :> <<>>)": {"function": [[a, {"sequence": []}], [b, 1]]}}.items():
            with self.subTest(text=text):
                self.assertEqual(self.read(text), value)
        for text in ("", "1 2", "{1", "{1 2}", "[on -> TRUE]", "(a :> 1", "<<1, >>", "#", "1..a"):
            with self.subTest(text=text), self.assertRaises(steps_from_tlc.NotReadable):
                steps_from_tlc.value_of(text)

    def test_a_number_that_javascript_does_not_have_is_refused(self):
        for text, value in ((f"{MOST}", MOST), (f"-{MOST}", -MOST), (f"{MOST - 1}..{MOST}", {"set": [MOST - 1, MOST]})):
            with self.subTest(text=text):
                self.assertEqual(self.read(text), value)
        for text in (f"{MOST + 1}", f"-{MOST + 1}", f"{{1, {MOST + 2}}}", f"{MOST}..{MOST + 1}", f"-{MOST + 1}..-{MOST}"):
            with self.subTest(text=text):
                self.assertIn("refused: JavaScript has no exact number for ", str(self.read(text)))
        self.refused(f"no exact number for {MOST + 2}, only up to {MOST} on both sides of 0", dump=once(DOOR_DUMP, "open = TRUE", f"open = {MOST + 2}"))

    def test_a_long_value_goes_on_in_the_next_line(self):
        found = steps_from_tlc.steps_of(VALUES_DUMP, VALUES_LOG)
        at = found["variables"].index("long")
        entry = {"record": {"from": "a text that takes some room", "number": -1}}
        self.assertEqual([state[at] for state in found["states"]], [{"set": []}] * 2 + [{"set": [entry]}] * 2 + [{"set": [entry, {"record": {**entry["record"], "number": 0}}]}] * 2)
        self.assertEqual((found["first"], found["next"]), ([0, 1], [[0, "Turn", 2], [1, "Turn", 3], [2, "Turn", 4], [3, "Turn", 5]]))

    def test_the_same_model_gives_the_same_list_whatever_order_tlc_met_it_in(self):
        one_action = re.sub(r'label="(Open|Close|Lock|Unlock)"', 'label="Move"', DOOR_DUMP)  # so that two steps from a state differ in their ends alone
        numbers = random.Random(7)
        for original, log in ((VALUES_DUMP, VALUES_LOG), (one_action, DOOR_LOG)):
            steps = [line for line in original.splitlines() if " -> " in line]
            lines = [line for line in original.splitlines() if "label=" in line] + steps  # TLC writes and counts a step once for each parameter that gives it
            counted = re.sub(r"(?m)^\d+(?= states generated)", lambda m: str(int(m.group()) + len(steps)), log)
            for _ in range(5):
                numbers.shuffle(lines)
                other = {ident: str(numbers.randrange(-2**63, 2**63)) for ident in sorted(set(re.findall(r"-?\d{15,}", original)))}
                dump = re.sub(r"-?\d{15,}", lambda m: other[m.group()], "\n".join([*lines, "}", "}"]))
                self.assertEqual(steps_from_tlc.steps_of(dump, counted), steps_from_tlc.steps_of(original, log))

    def test_only_a_complete_run_gives_a_list(self):
        state = '-6477706613455851722 [label="/\\\\ open = TRUE\\n/\\\\ locked = FALSE"];\n'
        self.refused("without an error", log=once(DOOR_LOG, "No error has been found", "Invariant is violated"))
        self.refused("counts 4 states and 1 first ones, and the dump holds 3 and 1", log=once(DOOR_LOG, "3 distinct", "4 distinct"))
        self.refused("counts 3 states and 2 first ones, and the dump holds 3 and 1", log=once(DOOR_LOG, "1 distinct state ", "2 distinct states "))
        self.refused("counts 3 states and 1 first ones, and the dump holds 2 and 1", dump=once(DOOR_DUMP, state, ""))
        for log in (once(DOOR_LOG, "0 states left", "2 states left"), re.sub("Finished computing.*\n", "", DOOR_LOG), DOOR_LOG + DOOR_LOG):
            with self.subTest(log=log):
                self.refused("the counts of one complete run", log=log)
        self.refused("no first state leads to", dump=once(DOOR_DUMP, '-4160076303718660980 -> -6477706613455851722 [label="Open"', '-4160076303718660980 -> -4160076303718660980 [label="Open"'))
        for other in ("open = TRUE\\n/\\\\ ajar = TRUE", "ajar = TRUE"):
            self.refused("the same variables", dump=once(DOOR_DUMP, "open = TRUE", other))

    def test_a_dump_without_the_names_of_the_actions_is_told_so(self):
        self.refused("-dump dot,actionlabels", dump=re.sub(r" \[label=\"(Open|Close|Lock|Unlock)\".*\];", ";", DOOR_DUMP))

    def test_the_dump_holds_each_step_that_the_log_counts(self):
        for dump, log in ((DOOR_DUMP, DOOR_LOG), (LIVE_DUMP, LIVE_LOG)):
            for line in re.findall(r"(?m)^.* -> .*label=.*\n", dump):
                for what, put in (("lost", ""), ("written twice", line * 2)):
                    with self.subTest(what=what, line=line), self.assertRaisesRegex(steps_from_tlc.NotReadable, "steps, and the dump holds"):
                        steps_from_tlc.steps_of(dump.replace(line, put, 1), log)

    def test_a_first_state_without_its_mark_is_missed(self):
        self.refused("counts 4 states and 3 first ones, and the dump holds 4 and 2", dump=once(LIVE_DUMP, 'n = 1",style = filled]', 'n = 1"];'), log=LIVE_LOG,
                     config="SPECIFICATION Spec\nPROPERTY Ends\n", model=COUNT)

    def test_a_line_that_is_no_state_and_no_step_is_refused(self):
        for line in ('-6477706613455851722 [label="/\\\\ open = TR', "-6477706613455851722", '-4160076303718660980 -> -6477706613455851722 [style="dashed"];'):
            with self.subTest(line=line):
                self.refused("no state and no step", dump=once(DOOR_DUMP, "{rank = same; -4160076303718660980;}", line))

    def test_a_dump_that_tlc_never_wrote_is_refused_with_words(self):
        step = '-4160076303718660980 -> -6477706613455851722 [label="Open"'
        for what, words, dump in (("a step to a state that isn't there", "a step leads from or to 7, and the dump holds no such state", once(DOOR_DUMP, step, '-4160076303718660980 -> 7 [label="Open"')),
                                  ("a step from one", "a step leads from or to 7, and the dump holds no such state", once(DOOR_DUMP, step, '7 -> -6477706613455851722 [label="Open"')),
                                  ("a text that can't be read", "escape", once(DOOR_DUMP, "open = TRUE", r'open = \"\\q\"'))):
            with self.subTest(what=what):
                try:
                    self.refused(words, dump=dump)
                except (KeyError, ValueError) as err:
                    self.fail(f"nothing was refused, the program ended with {err!r}")

    def test_a_temporal_property_adds_no_step(self):
        status, told, why = self.written(LIVE_DUMP, LIVE_LOG, "SPECIFICATION Spec\nPROPERTY Ends\n", COUNT)
        self.assertEqual((status, why), (0, ""))
        self.assertEqual({name: value for name, value in json.loads(told).items() if name != "made_from"},
                         {"variables": ["n"], "first": [0, 1, 2], "left_out": 0, "states": [[0], [1], [3], [2]],
                          "next": [[0, "Jump", 2], [0, "Up", 1], [1, "Jump", 2], [1, "Up", 3], [2, "Rest", 2], [3, "Up", 2]]})

    def test_the_list_says_how_much_a_constraint_left_out(self):
        # Of the two first states that STATES_LOG counts and STATES_DUMP lacks, one is a repeated one. Nothing tells which.
        for words, dump, log, left_out, counted, steps in (
                (("CONSTRAINT Small", "CONSTRAINTS Small"), STATES_DUMP, STATES_LOG, 5 + 2, "6 steps, and the dump holds 1", [[0, "Up", 1]]),
                (("ACTION_CONSTRAINT NotTwo", "ACTION_CONSTRAINTS NotTwo"), STEPS_DUMP, STEPS_LOG, 1 + 1, "7 steps, and the dump holds 6", [[0, "Jump", 2], [0, "Up", 1], [1, "Jump", 2], [2, "Rest", 2]])):
            for word in words:
                with self.subTest(word=word):
                    status, told, why = self.written(dump, log, f"SPECIFICATION Spec\n{word}\n", COUNT)
                    self.assertEqual((status, why), (0, ""))
                    self.assertEqual((json.loads(told)["left_out"], json.loads(told)["next"]), (left_out, steps))
                    self.assertRegex(self.told, rf", {left_out} left out by a constraint\n$")
            self.refused(counted, dump=dump, log=log, config="SPECIFICATION Spec\n", model=COUNT)

    def test_a_dump_that_stops_before_its_end_is_refused(self):
        def taken(dump: str) -> bool:
            with contextlib.suppress(steps_from_tlc.NotReadable):
                return bool(steps_from_tlc.steps_of(dump, STEPS_LOG, narrowed=True))
            return False
        whole = STEPS_DUMP.rstrip()
        self.assertEqual([end for end in range(len(whole) + 1) if taken(whole[:end])], [len(whole)])

    def test_a_model_that_takes_no_step_is_refused(self):
        self.refused("takes no step", dump='strict digraph DiskGraph {\n5 [label="n = 0",style = filled]\n}\n}\n', log=once(once(DOOR_LOG, "5 states", "1 states"), "3 distinct", "1 distinct"))

    def test_every_file_that_tlc_read_is_named(self):
        run = {"dump": LIVE_DUMP, "log": LIVE_LOG, "config": "SPECIFICATION Spec\nPROPERTY Ends\n", "model": COUNT}
        status, told, _ = self.written(**run)
        self.assertEqual((status, [file["path"] for file in json.loads(told)["made_from"]]), (0, ["Count.tla", "Limits.tla", "formal/Door.cfg"]))
        self.refused("TLC read Count.tla, Limits.tla\n", **run, named=("Count.tla",))
        self.refused("TLC read Count.tla\n", **run | {"log": once(LIVE_LOG, "Parsing file /work/count/Limits.tla\n", "")})
        self.refused("TLC read Count.tla, Limits.tla\n", **run | {"model": COUNT | {"old/Limits.tla": COUNT["Limits.tla"]}})
        self.refused("TLC read Count.tla, Limits.tla, Naturals.tla\n", **run | {"log": once(LIVE_LOG, "/tmp/Naturals.tla", "/work/count/Naturals.tla")})
        self.refused("TLC read none\n", **run | {"log": re.sub("(?m)^Parsing file .*\n", "", LIVE_LOG)})
        self.assertEqual(self.written(**run | {"log": LIVE_LOG.replace("/work/count/", "C:\\count\\").replace("/tmp/", "C:\\Temp\\")})[0], 0)

    def test_a_model_check_that_leaves_states_out_is_refused(self):
        for text in ("SYMMETRY Perms", "INIT Init VIEW open", "(* a (* b *) c *) VIEW open", "(* \\* *) VIEW open", "\\* (*\nVIEW open", 'CONSTANT c = "(*" VIEW open'):
            with self.subTest(text=text):
                self.refused("and then TLC leaves states out", config=DOOR["formal/Door.cfg"] + text + "\n")
        for text in ("\\* no SYMMETRY here", "(* no VIEW (* nor *) SYMMETRY *)", 'CONSTANT c = "VIEW"', "CONSTANT REVIEW = 1"):
            with self.subTest(text=text):
                self.assertEqual(self.written(config=DOOR["formal/Door.cfg"] + text + "\n")[::2], (0, ""))


class Project(unittest.TestCase):
    """The door's project in a folder of its own, some of its files changed."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = pathlib.Path(folder.name).resolve()
        self.root, self.files = self.tmp / "project", dict(DOOR)

    def edit(self, path: str, drop: str | None = None, **fields) -> None:
        """Change some fields of a JSON file of the project."""
        value = json.loads(self.files[path]) | fields
        value.pop(drop, None)
        self.files[path] = json.dumps(value)

    @contextlib.contextmanager
    def laid_out(self):
        """The project as it is now, as the current folder: that is where a host starts a provider."""
        for path, text in self.files.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        with contextlib.chdir(self.root):
            yield

    def listed(self) -> dict:
        with self.laid_out():
            return provider.enumerate_obligations({"files": [{"path": path} for path in self.files]})

    def rejected(self) -> list[tuple[str, str]]:
        return [(one["name"], one["code"]) for one in self.listed()["rejected"]]

    def start(self, name: str = CHECK, tools: tuple = (NODE,)) -> tuple[dict, dict]:
        """The check of this name, and what the provider answers when it starts."""
        check, = [one for one in self.listed()["obligations"] if one["name"] == name]
        host.fill_lists(check, canonical.sort_set(list(self.files)))
        self.assertIsNone(host.fault_of_lists(check))
        inputs = [{"path": path, "identity": identity(self.files[path])} for path in check["inputs"]]
        with self.laid_out():
            return check, provider.describe_run({"op": "start", "obligation": check, "inputs": inputs, "tools": list(tools), "platform": PLATFORM})


class Listed(Project):
    """Which checks a project has, and what is refused with which reason."""

    def test_a_replay_is_a_check_with_the_files_of_each_side(self):
        self.files |= {path: text for path, text in FIXTURE.items() if path not in self.files} | {"lib/hinge.js": ""}
        found = self.listed()
        whole = {one["name"]: one for one in found["obligations"]}
        entries = json.loads(DOOR[DEFECTS])
        self.assertEqual((list(whole), found["rejected"]), ([CHECK, *(f"{CHECK}::defect:{entry['name']}" for entry in entries), "jammed.replay.json"], []))
        own = {"kind": "conformance", "specified_by": ["formal/Door.cfg", LIST, "formal/Door.tla"], "targets": [CODE, "jammed.js", "lib/hinge.js"]}
        self.assertEqual(whole[CHECK], {**own, "name": CHECK, "mapping": [MAPPING, CHECK], "expect": "holds", "config": {"replay": CHECK}})
        self.assertEqual(whole["jammed.replay.json"]["mapping"], ["jammed.mapping.js", "jammed.replay.json"])
        for entry in entries:
            self.assertEqual(whole[f"{CHECK}::defect:{entry['name']}"], {**whole[CHECK], "name": f"{CHECK}::defect:{entry['name']}", "expect": "violated", "defect_of": CHECK,
                                                                         "config": {"replay": CHECK, "defect": entry}})

    def test_names_are_sorted_as_the_protocol_sorts_them(self):
        names = ["\ue000.js", "\U00010000.js", "b.js", "a.js", "b.js"]
        self.assertEqual(provider.by_name(names), canonical.sort_set(names))

    def test_a_description_has_exactly_its_fields(self):
        for what, change in {
                "no steps": {"drop": "steps"}, "no mapping": {"drop": "mapping"}, "nothing compared": {"compared": []}, "no word on the rest": {"drop": "not_compared"},
                "a field too many": {"unless": 1}, "both ways to choose": {"schedules": [["Open"]]}, "no way to choose": {"drop": "length"},
                "steps that are no path": {"steps": 1}, "a mapping that is no path": {"mapping": None}, "a variable that is no text": {"compared": ["open", 1]},
                "a list of reasons": {"not_compared": ["open"]}, "an empty reason": {"compared": ["open"], "not_compared": {"locked": " "}},
                "an action without a reason": {"not_replayed": {"Kick": " "}}, "a list of actions": {"not_replayed": ["Kick"]}, "what isn't replayed for how far to go": {"drop": "length", "not_replayed": {}},
                "no steps to take": {"length": 0}, "half a step": {"length": 1.5}, "true for a number": {"length": True}, "a text for a number": {"length": "4"},
                "no schedule": {"drop": "length", "schedules": []}, "a schedule without a step": {"drop": "length", "schedules": [["Open"], []]},
                "an action that is no text": {"drop": "length", "schedules": [["Open", 1]]}, "one way and no list of them": {"drop": "length", "schedules": ["Open"]}}.items():
            with self.subTest(what=what):
                self.files = dict(DOOR)
                self.edit(CHECK, **change)
                self.assertEqual(self.rejected(), [(CHECK, "replay-malformed")])

    def test_what_two_readers_may_take_differently_is_refused(self):
        for what, text in {"no JSON": "{", "a list": "[]", "a key twice": once(DOOR[CHECK], '"length": 4', '"length": 4, "length": 9'), "a number that JSON lacks": once(DOOR[CHECK], "4", "NaN"),
                           "bytes that are no text": DOOR[CHECK].encode("utf-8").replace(b"door", b"d\xff\xffr")}.items():
            with self.subTest(what=what):
                self.files[CHECK] = text
                self.assertEqual(self.rejected(), [(CHECK, "replay-malformed")])
        self.files[CHECK] = DOOR[CHECK]
        for what, find, put in (("a key twice", '"first": [0]', '"first": [1], "first": [0]'), ("a number that JSON lacks", "[true, false]", "[NaN, false]")):
            with self.subTest(what="in the list of steps, " + what):
                self.files[LIST] = once(DOOR[LIST], find, put)
                self.assertEqual(self.rejected(), [(CHECK, "steps-malformed")])

    def test_every_file_of_a_replay_is_in_the_binding(self):
        for path in (LIST, MAPPING, "formal/Door.tla", "formal/Door.cfg"):
            with self.subTest(path=path):
                self.files = {other: text for other, text in DOOR.items() if other != path}
                self.assertEqual(self.rejected(), [(CHECK, "replay-file-outside")])

    def test_each_variable_of_the_model_is_compared_or_has_a_reason(self):
        for compared, reasons in ((["open"], {}), (["open", "locked", "ajar"], {}), (["open", "locked"], {"open": "seen twice"}), (["open", "open", "locked"], {}), (["open"], {"ajar": "no such"})):
            with self.subTest(compared=compared, reasons=reasons):
                self.edit(CHECK, compared=compared, not_compared=reasons)
                self.assertEqual(self.rejected(), [(CHECK, "variables-not-told")])
        self.edit(CHECK, compared=["open"], not_compared={"locked": "the lock can't be seen from outside"})
        self.assertEqual(self.rejected(), [])

    def test_an_action_that_the_list_has_is_replayed(self):
        self.edit(CHECK, not_replayed={"Kick": "kick.replay.json replays it", "Lock": "so does this one"})
        self.assertEqual(self.rejected(), [(CHECK, "action-is-replayed")])
        self.edit(CHECK, not_replayed={"Kick": "kick.replay.json replays it"})
        self.assertEqual(self.rejected(), [])

    def test_a_list_of_steps_has_the_shape_that_the_converter_gives(self):
        model = json.loads(DOOR[LIST])
        for what, change in {
                "no states": {"drop": "states"}, "a field too many": {"more": []}, "a text for a list": {"next": "none"}, "made from nothing": {"made_from": []},
                "a file without its identity": {"made_from": [{"path": "formal/Door.tla"}]}, "a variable twice": {"variables": ["open", "open"]},
                "a state that lacks a value": {"states": [*model["states"][:2], [False]]}, "no first state": {"first": []}, "a first state that isn't there": {"first": [3]},
                "a step to nowhere": {"next": [*model["next"], [0, "Open", 3]]}, "a step from before the first": {"next": [[-1, "Open", 0]]}, "true for a place": {"next": [[True, "Open", 0]]},
                "a step without a name": {"next": [[0, None, 1]]}, "a step without its end": {"next": [[0, "Open"]]}, "no step": {"next": []},
                "no word on what was left out": {"drop": "left_out"}, "less than nothing left out": {"left_out": -1}, "true for a number": {"left_out": True},
                "more left out than JavaScript can count": {"left_out": MOST + 1}}.items():
            with self.subTest(what=what):
                self.files = dict(DOOR)
                self.edit(LIST, **change)
                self.assertEqual(self.rejected(), [(CHECK, "steps-malformed")])

    def test_each_value_of_a_list_is_one_that_javascript_has(self):
        states = json.loads(DOOR[LIST])["states"][:2]
        for value in (MOST, -MOST, "", {"set": []}, {"set": [1, "1", True, {"set": [1]}]}, {"sequence": [1, 1]}, {"record": {}}, {"record": {"set": 1, "sequence": 1}},
                      {"function": [[1, 2], ["1", 2]]}, {"model_value": "a"}):
            with self.subTest(value=value):
                self.edit(LIST, states=[*states, [False, value]])
                self.assertEqual(self.rejected(), [])
        for what, value in {
                "a number that it rounds": MOST + 1, "one below 0": -MOST - 1, "one deep inside": {"set": [{"record": {"n": {"sequence": [{"function": [[1, MOST + 2]]}]}}}]},
                "one as a key": {"function": [[MOST + 2, 1]]}, "half a number": 0.5, "a number with a point": 1.0, "nothing": None, "a list": [1], "no form": {}, "two forms": {"set": [1], "sequence": [1]},
                "a form that nobody knows": {"bag": [1]}, "a set that is no list": {"set": {"1": 1}}, "a sequence that is a text": {"sequence": "ab"}, "a record that is a list": {"record": [["a", 1]]},
                "a function that is a record": {"function": {}}, "a key without a value": {"function": [[1]]}, "a key with two values": {"function": [[1, 2, 3]]}, "a text for a pair": {"function": ["ab"]},
                "a key twice": {"function": [[1, 2], [1, 3]]}, "a member twice": {"set": [1, 2, 1]}, "a model value without a name": {"model_value": ""}, "a number for a name": {"model_value": 1}}.items():
            with self.subTest(what=what):
                self.edit(LIST, states=[*states, [False, value]])
                self.assertEqual(self.rejected(), [(CHECK, "steps-malformed")])

    def test_a_binding_without_code_has_nothing_to_check(self):
        del self.files[CODE]
        self.assertEqual((self.rejected(), self.listed()["obligations"]), ([(CHECK, "no-code")], []))

    def test_planted_defects_stand_in_the_code_and_are_well_formed(self):
        good = json.loads(DOOR[DEFECTS])
        for what, entries, refused in [
                ("no list", {}, [(DEFECTS, "defects-malformed")]), ("a name twice", [good[0], good[1] | {"name": good[0]["name"]}], [(DEFECTS, "defects-malformed")]),
                ("no text to find", [good[0], good[1] | {"find": ""}], [(DEFECTS + ":2", "defect-malformed")]), ("no name", [good[0] | {"name": ""}], [(DEFECTS + ":1", "defect-malformed")]),
                ("a name with a colon", [good[0] | {"name": "a::b"}], [(DEFECTS + ":1", "defect-malformed")]), ("a field too many", [good[0] | {"why": "x"}], [(DEFECTS + ":1", "defect-malformed")]),
                ("no replacement", [{key: good[0][key] for key in ("name", "file", "find")}], [(DEFECTS + ":1", "defect-malformed")]), ("a number", [7], [(DEFECTS + ":1", "defect-malformed")]),
                ("in the mapping", [good[0] | {"file": MAPPING}], [(DEFECTS + ":1", "defect-outside-the-code")]), ("in the model", [good[0] | {"file": "formal/Door.tla"}], [(DEFECTS + ":1", "defect-outside-the-code")]),
                ("in a file that isn't there", [good[0] | {"file": "gate.js"}], [(DEFECTS + ":1", "defect-outside-the-code")]), ("nothing in the place", [good[0] | {"replace": ""}], [])]:
            with self.subTest(what=what):
                self.files[DEFECTS] = json.dumps(entries)
                found = self.listed()
                self.assertEqual([(one["name"], one["code"]) for one in found["rejected"]], refused)
                self.assertEqual(len(found["obligations"]), 1 + (len(entries) - len(refused) if isinstance(entries, list) and refused != [(DEFECTS, "defects-malformed")] else 0))

    def test_planted_defects_without_their_replay_are_told(self):
        self.files["gate.replay.defects.json"] = DOOR[DEFECTS]
        self.assertEqual(self.rejected(), [("gate.replay.defects.json", "defects-without-a-replay")])


class Asked(Project):
    """What the provider asks a host to run, and when it says at once that no run would help."""

    def unsupported(self, reason: str, **how) -> None:
        final = self.start(**how)[1].get("final", {})
        self.assertEqual((final.get("verdict"), final.get("reason")), ("unsupported", reason))

    def test_a_run_names_the_check_its_defect_and_its_files_and_the_host_takes_it(self):
        for name, place in ((CHECK, "none"), *((f"{CHECK}::defect:{entry['name']}", str(at)) for at, entry in enumerate(json.loads(DOOR[DEFECTS])))):
            with self.subTest(name=name):
                check, answer = self.start(name)
                run, paths = answer["next"], canonical.sort_set(list(self.files))
                self.assertEqual(run["args"], ["--eval", provider.RUNNER, "--", CHECK, place, *paths])
                host.check_run_description(run, {"tools": [{"name": "node", "constraint": ">=22"}]}, {path: identity(self.files[path]) for path in paths},
                                           {"node": NODE["digest"]}, PLATFORM, set(host.named_files(check)))

    def test_without_node_there_is_no_run(self):
        self.unsupported("tool-not-given", tools=())
        self.unsupported("tool-not-given", tools=({**NODE, "name": "deno"},))

    def test_a_list_made_from_another_model_is_not_replayed(self):
        for path in ("formal/Door.tla", "formal/Door.cfg"):
            with self.subTest(path=path):
                self.files = {**DOOR, path: DOOR[path] + "\n"}
                self.unsupported("steps-of-another-model")

    def test_a_way_that_the_model_does_not_have_is_told(self):
        self.edit(CHECK, drop="length", schedules=[["Open", "Close"], ["Open", "Lock"]])
        self.unsupported("no-such-way")

    def test_a_replay_goes_only_so_many_ways(self):
        self.edit(CHECK, length=27)  # the door has a choice of two in every other step: 2 ** 13 ways of 26 steps, and 2 ** 14 of 27
        self.unsupported("too-many-ways")
        self.edit(CHECK, length=26)
        self.assertIn("next", self.start()[1])
        with patch.object(provider, "MOST_WAYS", 2 ** 13 - 1):
            self.unsupported("too-many-ways")
        with patch.object(provider, "MOST_WAYS", 2 ** 13):
            self.assertIn("next", self.start()[1])


class Verdicts(unittest.TestCase):
    """The verdict on what a run said, without a run."""

    COUNTS = {"ways": 4, "steps": 16, "model_steps": 4, "model_steps_replayed": 4, "left_out": 0, "ways_cut_off": 4}

    def verdict(self, *said: str, planted: bool = False, status: object = 0) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            printed = pathlib.Path(tmp) / "printed.txt"
            printed.write_bytes("".join(line + "\n" for line in said).encode("utf-8", errors="surrogateescape"))
            return provider.interpret({"config": {"replay": CHECK, **({"defect": {}} if planted else {})}}, {"exit_status": status, "captured_output": {"path": str(printed)}})["final"]

    def line(self, clean: str | dict, planted: str | dict | None = None, sampled: bool = False) -> str:
        """What the runner says. A copy is given by its outcome, or by all that is said of it."""
        copies = {name: one if isinstance(one, dict) else {"outcome": one, **self.COUNTS} for name, one in (("clean", clean), ("planted", planted)) if one is not None}
        return provider.SPEAKS + json.dumps({"sampled": sampled, **copies})

    def test_agreement_passes_and_a_difference_fails(self):
        for sampled, rank in ((False, "bounded"), (True, "sampled")):
            for outcome, verdict in (("same", "passed"), ("different", "failed")):
                with self.subTest(rank=rank, outcome=outcome):
                    self.assertEqual(self.verdict(self.line(outcome, sampled=sampled)), {
                        "verdict": verdict, "strength": {"class": "trace-replay", "rank": rank}, "reach": {"finished": True, "stated": self.COUNTS}, "summary": {"outcome": outcome}})

    def test_a_planted_defect_is_noticed_only_by_a_difference(self):
        for outcome, verdict in (("different", "passed"), ("same", "failed")):
            with self.subTest(outcome=outcome):
                self.assertEqual(self.verdict(self.line("same", outcome), planted=True)["verdict"], verdict)
        for outcome in ("replay-stopped", "replay-cut-short", "stale-defect", "another-step-of-the-model", "mapping-does-not-load"):
            with self.subTest(outcome=outcome):
                final = self.verdict(self.line("same", outcome), planted=True)
                self.assertEqual((final["verdict"], final.get("reason")), ("error", outcome))

    def test_a_defect_in_code_that_differs_already_shows_nothing(self):
        for clean, reason in (("different", "clean-copy-differs"), ("replay-stopped", "replay-stopped"), ("mapping-does-not-load", "mapping-does-not-load")):
            with self.subTest(clean=clean):
                for planted in (None, "different"):
                    final = self.verdict(self.line(clean, planted), planted=True)
                    self.assertEqual((final["verdict"], final.get("reason")), ("error", reason))

    def test_agreement_and_difference_count_only_with_all_their_numbers(self):
        whole = {"outcome": "same", **self.COUNTS}
        for what, change in {"no way": {"ways": 0}, "a number below 0": {"steps": -1}, "true for a number": {"ways": True}, **{f"no {name}": {name: None} for name in self.COUNTS}}.items():
            for outcome in ("same", "different"):
                one = whole | change | {"outcome": outcome}
                for said, planted in (((one,), False), ((one, "different"), True), (("same", one), True)):
                    with self.subTest(what=what, outcome=outcome, planted=planted):
                        final = self.verdict(self.line(*said), planted=planted)
                        self.assertEqual((final["verdict"], final.get("reason")), ("error", "replay-cut-short"))

    def test_a_run_that_did_not_get_to_its_end_says_nothing(self):
        same = self.line("same")
        for what, said, status in (("another exit status", [same], 2), ("no exit status", [same], None), ("no word of the runner", ["passed"], 0), ("half a line", [same[:-9]], 0), ("no object", [provider.SPEAKS + "[]"], 0),
                                   ("the line of the code before the runner's own", [provider.SPEAKS + "{", same], 0), ("no word on the unchanged copy", [self.line({})], 0),
                                   ("a word that the runner doesn't have", [self.line("fine")], 0), ("a list for a word", [self.line({"outcome": ["same"], **self.COUNTS})], 0),
                                   ("no word on the choice of the ways", [same.replace('"sampled": false', '"sampled": null')], 0)):
            with self.subTest(what=what):
                final = self.verdict(*said, status=status)
                self.assertEqual((final["verdict"], final.get("reason"), "reach" in final, "strength" in final), ("error", "replay-cut-short", False, False))

    def test_bytes_that_are_no_text_behind_the_runners_line_do_not_matter(self):
        self.assertEqual(self.verdict(self.line("same"), "\udcff\udcfe")["verdict"], "passed")


class Running(Project):
    """The runner that the provider describes, run for real on the project."""

    def ran(self, name: str = CHECK, preload: str = "") -> tuple[dict, subprocess.CompletedProcess, list[pathlib.Path]]:
        """The check, its run once that has ended, and what it left in the folder for temporary files. Node loads the code `preload` before the runner."""
        check, answer = self.start(name)
        temporary, code, before = self.tmp / "temporary", self.tmp / "preload.js", {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        temporary.mkdir(exist_ok=True)
        code.write_text(preload, encoding="utf-8")
        done = subprocess.run(["node", *answer["next"]["args"]], cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True, timeout=120, check=False,
                              env={**os.environ, **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(temporary)), "NODE_OPTIONS": f"--require {json.dumps(str(code))}"})
        self.assertEqual({path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}, before)  # the project is as it was
        return check, done, list(temporary.iterdir())

    def came(self, name: str = CHECK, preload: str = "") -> dict:
        """The final answer. `printed` then holds what the run printed after the runner's first line, line by line."""
        check, done, left = self.ran(name, preload)
        # Every copy is gone, with all that was written there. If one isn't, the runner may have said why.
        self.assertEqual(left, [], f"exit status {done.returncode}, {done.stderr[-2000:].decode('utf-8', errors='replace')}")
        return self.verdict(check, done)

    def verdict(self, check: dict, done: subprocess.CompletedProcess) -> dict:
        captured = self.tmp / "captured.txt"
        captured.write_bytes(done.stdout + done.stderr)
        self.said = done.stdout + done.stderr
        self.printed = self.said.decode("utf-8", errors="replace").split("\n")[1:-1]
        return provider.interpret(check, {"exit_status": done.returncode, "captured_output": {"path": str(captured)}})["final"]

    def defect(self, find: str, replace: str, file: str = CODE) -> dict:
        self.files[DEFECTS] = json.dumps([{"name": "other", "file": file, "find": "nowhere", "replace": ""}, {"name": "it", "file": file, "find": find, "replace": replace}])
        return self.came(f"{CHECK}::defect:it")

    def outcome(self, final: dict) -> tuple[str, str]:
        return final["verdict"], final["summary"]["outcome"]


class Replays(Running):
    """What comes of a replay, from the start of the runner to the verdict."""

    def test_code_that_follows_its_model_passes(self):
        final = self.came()
        self.assertEqual(final, {"verdict": "passed", "strength": {"class": "trace-replay", "rank": "bounded"}, "summary": {"outcome": "same"},
                                 "reach": {"finished": True, "stated": Verdicts.COUNTS}})
        self.assertEqual(self.printed, ["the clean copy: no difference (ways: 4, steps: 16)"])
        self.edit(LIST, left_out=5)
        self.assertEqual(self.came()["reach"]["stated"], Verdicts.COUNTS | {"left_out": 5})

    def test_code_that_does_not_fails_and_the_run_says_where(self):
        self.files[CODE] = FIXTURE["jammed.js"]
        final = self.came()
        self.assertEqual(self.outcome(final), ("failed", "different"))
        self.assertEqual(final["summary"]["found"], {"after": 2, "way": ["Lock", "Unlock"] * 2, "variables": [{"variable": "locked", "model": "FALSE", "code": "TRUE"}], "differs_after": [2, 4]})
        self.assertEqual(self.printed, ["the clean copy: after step 2 of 4, Unlock, the model says locked = FALSE and the code shows TRUE. The way: Lock, Unlock, Lock, Unlock"])

    def test_a_difference_at_the_start_is_one(self):
        self.files[CODE] = once(DOOR[CODE], "this.open = false;\n    this.locked = false;", "this.open = true;\n    this.locked = false;")
        self.assertEqual(self.outcome(self.came()), ("failed", "different"))
        self.assertIn("at the start, the model says open = FALSE and the code shows TRUE.", self.printed[0])

    def test_the_shortest_way_to_a_difference_is_told(self):
        # The third way shows it after one step, the first one after two.
        self.files[CODE] = once(once(DOOR[CODE], "this.locked = !this.locked", "this.locked = true"), "if (!this.locked) this.open = true;", "")
        self.assertEqual((self.came()["summary"]["found"]["after"], self.printed[0][:36]), (1, "the clean copy: after step 1 of 4, O"))

    def test_a_variable_that_is_not_compared_may_differ(self):
        self.files[CODE] = FIXTURE["jammed.js"]
        self.files[MAPPING] = once(DOOR[MAPPING], ", locked: door.locked", "")
        self.edit(CHECK, compared=["open"], not_compared={"locked": "the lock can't be seen from outside"})
        self.assertEqual(self.outcome(self.came()), ("failed", "different"))  # the jammed lock keeps the door shut, and that can be seen
        self.edit(CHECK, compared=["open"], length=2)
        self.assertEqual(self.outcome(self.came()), ("passed", "same"))

    def test_chosen_ways_are_a_sample(self):
        self.edit(CHECK, drop="length", schedules=[["Open", "Close"], ["Lock"]])
        final = self.came()
        self.assertEqual((final["verdict"], final["strength"]["rank"], final["reach"]["stated"]),
                         ("passed", "sampled", {"ways": 2, "steps": 3, "model_steps": 4, "model_steps_replayed": 3, "left_out": 0, "ways_cut_off": 0}))

    def test_a_planted_defect_is_noticed_or_survives(self):
        self.assertEqual(self.outcome(self.defect("this.locked = !this.locked", "this.locked = true")), ("passed", "different"))
        self.assertEqual([line.split(",")[0] for line in self.printed], ["the clean copy: no difference (ways: 4", "the planted copy: after step 2 of 4"])
        self.assertEqual(self.outcome(self.defect("if (!this.locked) this.open = true;", "this.open = true;")), ("failed", "same"))

    def test_a_planted_defect_that_shows_nothing(self):
        for find, replace, outcome in (("no such text", "x", "stale-defect"), ("this.", "that.", "stale-defect"), ("this.locked = !this.locked", "throw new Error('gone')", "replay-stopped"),
                                       ("class Door {", "class Door { {", "mapping-does-not-load"), ("this.locked = !this.locked", "process.exit(0)", "replay-cut-short")):
            with self.subTest(replace=replace):
                self.assertEqual(self.outcome(self.defect(find, replace)), ("error", outcome))
        self.files[CODE] = FIXTURE["jammed.js"]
        self.assertEqual(self.outcome(self.defect("this.open = false;\n  }\n\n  turnKey", "this.open = true;\n  }\n\n  turnKey")), ("error", "clean-copy-differs"))

    def test_a_replacement_is_taken_literally(self):
        self.assertEqual(self.outcome(self.defect("this.locked = !this.locked", "this.locked = '$&' === ''")), ("passed", "different"))

    def test_the_copy_with_the_defect_sees_nothing_that_the_clean_one_left(self):
        self.files[CODE] = "const fs = require('fs'), left = require('os').tmpdir() + '/left';\nif (fs.existsSync('left') || fs.existsSync(left)) throw new Error('not alone');\n" \
                           "fs.writeFileSync('left', ''); fs.writeFileSync(left, '');\n" + once(DOOR[CODE], "'use strict';", "")
        self.assertEqual(self.outcome(self.defect("this.locked = !this.locked", "this.locked = true")), ("passed", "different"), self.printed)

    def test_a_replay_that_stops_has_no_verdict(self):
        self.files[CODE] = once(DOOR[CODE], "this.open = false;\n  }\n\n  turnKey", "throw new Error('stuck');\n  }\n\n  turnKey")
        final = self.came()
        self.assertEqual((self.outcome(final), final.get("reason")), (("error", "replay-stopped"), "replay-stopped"))
        self.assertEqual((final["summary"]["found"]["step"], final["summary"]["found"]["way"]), (4, ["Lock", "Unlock", "Open", "Close"]))
        self.assertIn("the clean copy: replay-stopped, step 4, threw Error: stuck", self.printed[0])
        for what, put in {"it ends the program": "process.exit(0);", "it ends the program with an error": "process.exit(3);", "it never comes back": "return new Promise(() => {});"}.items():
            with self.subTest(what=what):
                self.files = {**DOOR, CODE: once(DOOR[CODE], "    if (!this.open) this.locked = !this.locked;", "    " + put)}
                self.assertEqual(self.outcome(self.came()), ("error", "replay-cut-short"))

    def test_a_mapping_that_does_not_fit_the_model(self):
        for what, find, put, outcome in (
                ("it does not load", "exports.start", "exports..start", "mapping-does-not-load"), ("its code is not there", "'./door.js'", "'./gate.js'", "mapping-does-not-load"),
                ("it has no actions", "exports.actions", "exports.others", "mapping-does-not-load"), ("an action is missing", "  Lock: (door) => door.turnKey(),\n", "", "action-not-mapped"),
                ("an action too many", "  Lock:", "  Kick: () => {},\n  Lock:", "action-not-in-the-model"), ("a variable is missing", "open: door.open, ", "", "mapping-shows-other-variables"),
                ("a variable too many", "open: door.open, ", "open: door.open, ajar: false, ", "mapping-shows-other-variables"), ("no value of a model", "open: door.open, ", "open: undefined, ", "replay-stopped"),
                ("half a number", "open: door.open, ", "open: 0.5, ", "replay-stopped"), ("a function", "open: door.open, ", "open: () => door.open, ", "replay-stopped")):
            with self.subTest(what=what):
                self.files[MAPPING] = once(DOOR[MAPPING], find, put)
                self.assertEqual(self.outcome(self.came()), ("error", outcome))

    def test_a_mapping_may_serve_a_list_that_lacks_some_of_its_actions(self):
        self.edit(CHECK, not_replayed={"Kick": "kick.replay.json replays it"})
        for what, put, came in (("it is told", "Kick: () => {},", ("passed", "same")), ("nobody has it", "", ("error", "action-not-mapped")),
                                ("another one isn't told", "Kick: () => {}, Ring: () => {},", ("error", "action-not-in-the-model"))):
            with self.subTest(what=what):
                self.files[MAPPING] = once(DOOR[MAPPING], "  Lock:", f"  {put}\n  Lock:")
                self.assertEqual(self.outcome(self.came()), came)

    def test_each_way_starts_anew_and_is_ended(self):
        self.files[MAPPING] = once(DOOR[MAPPING], "exports.start = () => new Door();", "exports.start = () => { console.log('start'); return new Door(); };\nexports.stop = () => console.log('stop');")
        self.assertEqual((self.came()["verdict"], self.printed[1:]), ("passed", ["start", "stop"] * 4))
        self.files[CODE] = once(DOOR[CODE], "constructor() {\n", "constructor() {\n    if (Door.only) return Door.only;\n    Door.only = this;\n")
        self.edit(CHECK, length=1)  # the second way finds the door as the first one left it
        self.assertEqual(self.outcome(self.came()), ("failed", "different"))
        self.assertIn("at the start, the model says locked = FALSE and the code shows TRUE. The way: Open", self.printed[0])

    def test_a_mapping_may_be_a_module_and_wait(self):
        self.files["door.mapping.mjs"] = re.sub(r"exports\.(\w+) =", r"export const \1 =", once(once(self.files.pop(MAPPING), "'use strict';\n", ""), "const { Door } = require('./door.js');", "import door from './door.js';"))
        self.files["door.mapping.mjs"] = self.files["door.mapping.mjs"].replace("() => new Door()", "async () => new door.Door()").replace("(door) =>", "async (door) =>")
        self.edit(CHECK, mapping="door.mapping.mjs")
        self.assertEqual(self.came()["verdict"], "passed")
        self.files[CODE] = FIXTURE["jammed.js"]
        self.assertEqual(self.came()["verdict"], "failed")

    def test_what_the_code_prints_stands_behind_the_runners_words_and_is_no_verdict(self):
        self.files[CODE] = PRINT + "console.log(" + json.dumps(Verdicts().line("same")) + ");\nprint(2, 'x'.repeat(2 * 1024 * 1024));\n" + FIXTURE["jammed.js"]
        self.assertEqual(self.outcome(self.came()), ("failed", "different"))
        self.assertTrue(self.printed[1].startswith(provider.SPEAKS))
        self.assertEqual(self.said.count(b"xxxxxxxx") * 8, provider.TEXT_BYTES)

    def test_all_that_the_runner_says_arrives_however_little_a_pipe_takes(self):
        self.files[CODE] = PRINT + "print(2, 'x'.repeat(2 * 1024 * 1024));\n" + FIXTURE["jammed.js"]
        self.assertEqual(self.outcome(self.came()), ("failed", "different"))
        usual = self.said
        little = ("const fs = require('fs'), write = fs.writeSync;\nlet tries = 0;\nfs.writeSync = (to, bytes, at = 0, length = bytes.length - at, ...place) => {\n"
                  "  if (to < 3 && (tries += 1) % 3 === 0) throw Object.assign(new Error('not now'), { code: 'EAGAIN' });\n"
                  "  return write(to, bytes, at, Math.min(length, [0, 7, 50000][to] || length), ...place);\n};\n")
        # Node makes a pipe one that doesn't wait as soon as something asks for the stream, which a warning does.
        for what, preload in (("a write takes a part or nothing", little), ("the streams don't wait", "process.stdout;\nprocess.stderr;\n")):
            with self.subTest(what):
                self.assertEqual(self.outcome(self.came(preload=preload)), ("failed", "different"))
                self.assertTrue(self.said == usual, f"{len(self.said)} bytes arrived of {len(usual)}")

    def test_a_pipe_that_nobody_reads_any_more_ends_the_run_with_an_error(self):
        # It takes the third try, so a runner that tries again is found out at once.
        gone = ("const fs = require('fs'), write = fs.writeSync;\nlet tries = 0;\nfs.writeSync = (to, ...given) => {\n"
                "  if (to < 3 && (tries += 1) < 3) throw Object.assign(new Error('nobody reads this'), { code: 'EPIPE' });\n  return write(to, ...given);\n};\n")
        self.assertEqual(self.outcome(self.came(preload=gone)), ("error", "replay-cut-short"))

    def test_a_run_that_prints_too_much_is_cut_short(self):
        much = f"print(1, 'x'.repeat({provider.OUTPUT_BYTES + 1}))"
        # It waits after that, so it is ended before it has shown anything. Otherwise the machine's load would decide how far it gets.
        waits = f"{PRINT}{much};\nAtomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 60000);\n"
        # It shows everything and ends well. Only then a program prints that it left behind. Windows would end that one together with the run if it weren't detached.
        leaves = ("const left = require('child_process').spawn(process.execPath, ['--eval', " + json.dumps(f"{PRINT}process.stdin.resume().on('end', () => {much})")
                  + "], {detached: true, windowsHide: true, stdio: ['pipe', 'inherit', 'inherit']});\nleft.unref();\nleft.stdin.unref();\n")
        for what, code in (("the run prints", waits), ("a program that it left behind prints", leaves)):
            with self.subTest(what):
                self.files[CODE] = code + DOOR[CODE]
                self.assertEqual(self.outcome(self.came()), ("error", "replay-cut-short"))

    def test_a_folder_that_is_still_in_use_is_removed_a_little_later(self):
        # On Windows a folder can't be removed while a program that the code left behind works in it. Here it can't be at first on any system.
        for what, instead in (("the removal fails", "throw Object.assign(new Error('in use'), { code: 'EBUSY' })"), ("the removal does nothing and doesn't say so", "return")):
            with self.subTest(what):
                late = f"const fs = require('fs'), remove = fs.rmSync;\nlet tries = 0;\nfs.rmSync = (...given) => {{\n  tries += 1;\n  if (tries < 4) {instead};\n  remove(...given);\n}};\n"
                self.assertEqual(self.outcome(self.came(preload=late)), ("passed", "same"))

    def test_a_folder_that_stays_behind_ends_the_run_with_an_error(self):
        # The clock of the runner goes fast here, so nobody waits.
        never = "require('fs').rmSync = () => { throw new Error('in use for ever'); };\nlet now = 0;\nperformance.now = () => (now += 5000);\n"
        check, done, left = self.ran(preload=never)
        self.assertEqual((self.outcome(self.verdict(check, done)), len(left)), (("error", "replay-cut-short"), 1))
        self.assertIn(b"in use for ever", done.stderr)

    def test_code_that_takes_another_step_of_the_model_was_not_followed(self):
        # A coin that falls on either side: one action, two next states. The code always shows the same side.
        states, steps = [["none"], ["heads"], ["tails"]], [[0, "Toss", 1], [0, "Toss", 2]]
        self.edit(LIST, variables=["side"], states=states, next=steps)
        self.edit(CHECK, compared=["side"])
        self.files[MAPPING] = "exports.start = () => ({ side: 'none' });\nexports.actions = { Toss: (coin) => { coin.side = 'heads'; } };\nexports.seen = (coin) => coin;\n"
        self.assertEqual(self.outcome(self.came()), ("error", "another-step-of-the-model"))
        self.assertIn("the code shows \"heads\", which is what the model says after another step of this name. The way: Toss", self.printed[0])
        self.files[MAPPING] = self.files[MAPPING].replace("(coin) => { coin.side = 'heads'; }", "(coin, before, after) => { coin.side = after.side; }")  # it steers the code to the step of this way
        self.assertEqual(self.outcome(self.came()), ("passed", "same"))
        self.files[MAPPING] = self.files[MAPPING].replace("after.side", "'edge'")
        self.assertEqual(self.outcome(self.came()), ("failed", "different"))

    def test_a_number_is_compared_exactly_or_not_at_all(self):
        self.edit(CHECK, compared=["n"])
        for number, shown, came in ((MOST, MOST, ("passed", "same")), (-MOST, -MOST, ("passed", "same")), (MOST, MOST - 1, ("failed", "different")), (MOST, MOST + 1, ("error", "replay-stopped"))):
            with self.subTest(number=number, shown=shown):
                self.edit(LIST, variables=["n"], states=[[0], [number]], next=[[0, "Count", 1]])
                self.files[MAPPING] = f"exports.start = () => ({{ n: 0 }});\nexports.actions = {{ Count: (run) => {{ run.n = {shown}; }} }};\nexports.seen = (run) => run;\n"
                self.assertEqual(self.outcome(self.came()), came)
        # JavaScript takes MOST + 1 for MOST + 2. Compared or not, the code would get another number than the model has.
        for compared, others in ((["n"], {}), ([], {"n": "the code can't show it"})):
            with self.subTest(compared=compared):
                self.edit(LIST, variables=["m", "n"], states=[[0, 0], [1, MOST + 2]])
                self.edit(CHECK, compared=["m", *compared], not_compared=others)
                self.assertEqual(self.rejected(), [(CHECK, "steps-malformed")])

    def test_as_many_ways_are_replayed_as_were_counted_before(self):
        values = {"formal/Values.tla": VALUES, LIST: json.dumps(steps_from_tlc.steps_of(VALUES_DUMP, VALUES_LOG) | {"made_from": [{"path": "formal/Values.tla", "identity": identity(VALUES)}]})}
        coin = {LIST: json.dumps(json.loads(DOOR[LIST]) | {"variables": ["n"], "first": [0, 1], "states": [[n] for n in range(4)], "next": [[0, "On", 1], [0, "On", 2], [1, "On", 3], [2, "On", 3], [2, "Off", 0]]})}
        # For each: how many ways there are, and how many of them could go on.
        for files, choices in (({}, [({"length": 1}, 2, 2), ({"length": 2}, 2, 2), ({"length": 5}, 8, 8)]), (values, [({"length": 1}, 2, 2), ({"length": 2}, 2, 0), ({"length": 9}, 2, 0)]),
                               (coin, [({"length": 1}, 3, 2), ({"length": 4}, 6, 1), ({"schedules": [["On"], ["On", "On"], ["On", "Off", "On"]]}, 7, 0)])):
            for choice, ways, cut in choices:
                with self.subTest(files=sorted(files), choice=choice):
                    self.files = DOOR | files
                    model = json.loads(self.files[LIST])
                    self.edit(CHECK, drop="length" if "schedules" in choice else None, compared=model["variables"], **choice)
                    names = sorted({step[1] for step in model["next"]})
                    self.files[MAPPING] = f"const take = (run, before, after) => {{ run.now = after; }};\nmodule.exports = {{ start: (now) => ({{ now }}), actions: {{ {', '.join(name + ': take' for name in names)} }}, seen: (run) => run.now }};\n"
                    final = self.came()
                    self.assertEqual((final["verdict"], provider.ways_through(model, json.loads(self.files[CHECK]))), ("passed", ways))
                    self.assertEqual((final["reach"]["stated"]["ways"], final["reach"]["stated"]["ways_cut_off"]), (ways, cut))


class Values(Running):
    """Each kind of value on its way to the mapping and back, on a model with one variable for each kind."""

    SEEN = "exports.seen = (run) => run.now;"

    def setUp(self):
        super().setUp()
        model = steps_from_tlc.steps_of(VALUES_DUMP, VALUES_LOG)
        self.files = {"formal/Values.tla": VALUES, CODE: "", LIST: json.dumps({"made_from": [{"path": "formal/Values.tla", "identity": identity(VALUES)}], **model}),
                      CHECK: json.dumps({"steps": LIST, "mapping": MAPPING, "compared": model["variables"], "not_compared": {}, "length": 9}),
                      MAPPING: "const assert = require('assert');\nexports.start = (now) => ({ now });\n"
                               "exports.actions = { Turn: (run, before, after) => { assert.deepStrictEqual(run.now, before); run.now = after; } };\n" + self.SEEN + "\n"}
        self.mapping = self.files[MAPPING]

    def shown(self, name: str, value: str) -> tuple[str, str]:
        """What comes of a mapping that shows `value`, made from `now`, for the variable `name`."""
        self.files[MAPPING] = once(self.mapping, self.SEEN, f"exports.seen = ({{ now }}) => ({{ ...now, {name}: {value} }});")
        return self.outcome(self.came())

    def test_the_mapping_gets_a_value_in_the_form_that_javascript_has_for_it(self):
        self.files[MAPPING] = once(self.mapping, "exports.start = (now) => ({ now });", """exports.start = (now) => {
  assert.deepStrictEqual(now, { list: [], long: new Set(), members: new Set(), number: -1, record: { name: 'say "x"', on: false },
    table: new Map([[Symbol.for('a'), 0], [Symbol.for('b'), 0]]), who: now.who });
  assert(now.who === Symbol.for('a') || now.who === Symbol.for('b'));
  return { now };
};""")
        final = self.came()
        self.assertEqual(self.outcome(final), ("passed", "same"), self.printed)
        self.assertEqual(final["reach"]["stated"], {"ways": 2, "steps": 4, "model_steps": 4, "model_steps_replayed": 4, "left_out": 0, "ways_cut_off": 0})

    def test_another_value_of_any_kind_is_a_difference(self):
        for name, value in {"number": "now.number + 1", "members": "new Set([...now.members, 7])", "list": "now.list.slice().reverse()", "record": "({ ...now.record, on: !now.record.on })",
                            "table": "new Map([...now.table].map(([key, n]) => [key, n + 1]))", "who": "Symbol.for('c')", "long": "new Set([...now.long].slice(1))"}.items():
            with self.subTest(name=name):
                self.assertEqual(self.shown(name, value), ("failed", "different"))
                self.assertIn(f"the model says {name} = ", self.printed[0])
        for name, value in {"who": "now.who.description", "number": "String(now.number)", "members": "[...now.members]"}.items():  # alike when they are printed, and of another kind
            with self.subTest(name=name, value=value):
                self.assertEqual(self.shown(name, value), ("failed", "different"))

    def test_the_same_value_in_another_form_is_none(self):
        # In TLA+ a sequence is a function from 1 on, a record is a function on texts, and the members of a set have no order.
        for name, value in {"list": "new Map(now.list.map((one, at) => [at + 1, one]))", "record": "new Map(Object.entries(now.record).reverse())", "members": "new Set([...now.members].reverse())",
                            "table": "new Map([...now.table].reverse())", "long": "new Set([...now.long].map((one) => Object.assign(Object.create(null), one)).reverse())"}.items():
            with self.subTest(name=name):
                self.assertEqual(self.shown(name, value), ("passed", "same"))

    def test_an_equal_object_twice_in_a_set_is_a_difference(self):
        self.assertEqual(self.shown("long", "new Set([...now.long, ...[...now.long].map((one) => ({ ...one }))])"), ("failed", "different"))  # as when the code does something twice
        self.assertIn("the code shows {[from |-> \"a text that takes some room\", number |-> -1], [from |-> \"a text that takes some room\", number |-> -1]}", self.printed[0])

    def test_what_is_in_no_form_of_a_model_stops_the_replay(self):
        for name, value, kind in (
                ("list", "Promise.resolve(now.list)", "Promise"), ("record", "new Date(0)", "Date"), ("record", "Object.assign(new (class Switch {})(), now.record)", "Switch"), ("number", "Object(now.number)", "Number"),
                ("who", "Symbol(now.who.description)", "Symbol(a)"), ("who", "null", "null"), ("record", "({ ...now.record, [Symbol('more')]: 1 })", "Object"),
                ("record", "Object.defineProperty({ ...now.record }, 'more', { value: 1 })", "Object"), ("list", "Object.assign([...now.list], { more: 1 })", "Array"), ("list", "new Array(1)", "Array"),
                ("list", "(class Queue extends Array {}).from(now.list)", "Queue"), ("members", "Object.assign(new Set(now.members), { more: 1 })", "Set"), ("table", "Object.assign(new Map(now.table), { more: 1 })", "Map")):
            with self.subTest(value=value):
                self.assertEqual(self.shown(name, value), ("error", "replay-stopped"))
                self.assertEqual(self.printed[0], "the clean copy: replay-stopped, step 0, threw Error: the mapping shows a value that no model has: " + kind)

    def test_the_run_writes_values_as_the_model_does(self):
        for name, value, words in (("table", "new Map([[Symbol.for('a'), 2]])", "table = (a :> 0, b :> 0) and the code shows (a :> 2)"), ("record", "({ on: true })", 'record = [name |-> "say \\"x\\"", on |-> FALSE] and the code shows [on |-> TRUE]'),
                                   ("list", "[[Symbol.for('b')]]", "list = <<>> and the code shows <<<<b>>>>"), ("members", "new Set([1, 'x'])", 'members = {} and the code shows {1, "x"}')):
            with self.subTest(name=name):
                self.shown(name, value)
                self.assertIn("the clean copy: at the start, the model says " + words, self.printed[0])


if __name__ == "__main__":
    unittest.main()
