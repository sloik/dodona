"""Judge how strictly a kernel reads its input. Stage-0 helper (decision 0023).

    python tools/run_input_cases.py -- <kernel command>

A kernel must read every input as strictly as the canonical encoding writes
(conformance/README.md). Otherwise a record could be signed with one value and
read with another: `"result": "refused", "result": "agreed"`, or `1` signed and
`1.0` read. Each case here is a valid input with one such fault written into
its text, sent to each command that takes JSON; the kernel must exit with a
status other than 0. A control, the same input without the fault, must be
answered. The inputs are taken from the kit itself.

Any status other than 0 that the kernel returned on its own counts as a
refusal, a crash it reports as an ordinary status included (a panic's 101, a
shell's 128 + N). A kernel that could not be started, ran out of time or was
ended by the operating system has answered nothing, and that case is
`UNFINISHED`: a negative status (a POSIX signal), or a status in the NTSTATUS
error range 0xC0000000 to 0xCFFFFFFF, which is how Windows reports a process
ended by an exception such as an access violation. Other ways a process can
be ended from outside, such as a Windows kill that sets an ordinary status,
cannot be told apart and still count as a refusal. A child that exits nonzero
with a disk-full diagnostic on standard error leaves the case unfinished. A case answered wrongly is
`MISMATCH`, named in `rejected`. Exit status is 0 if every case matched, 1 if
the run completed with mismatches, and 2 if any case or the judge itself did
not finish, after mismatches too, or no case ran.

Then the limits every command keeps on what it reads (issue 210), each case
sent to the command it names. Nesting is counted as the wire counts it: the
outermost object or array is level 1, a scalar adds none. Every command's
input may nest 64 levels and is refused at 65, except `scenario` and `states`,
which may nest 128 and are refused at 129 (a judged scenario carries a whole
ledger entry inside it). A refusal is the one the command already gives for
input it cannot read: status 2 for `scenario`, `states`, `ledger-read`, `path`
and `path-set`; `{"refused": "too-deep"}` with status 0 for `canonical` and `key`;
`{"outcome": "refused", "reason": "bad-input"}` with status 0 for `check`.
Status 2 keeps its meaning of input a command could not read, and with it
nothing on standard error may be what a crash writes (a panic, a stack overflow, a JavaScript `RangeError` or stack
frame, a Python traceback): a crash that exits 1 or 101, or a crash caught and
reported with status 2, is a `MISMATCH`. The strict-input faults above still
count any status of the kernel's own as a refusal.
Depth is judged after every other problem of the text (a repeated key in a
text too deep is still `duplicate-key`), and before anything about its shape.
Both `canonical` and `key` read a text 100,000 levels deep, then one cut
short, one with an earlier fraction and one with a later repeated key. Only
the first gives `too-deep`. An object of 80,000 distinct keys is read like any other.

Last, an answer that cannot be written (issue 207): each command is started
with its output on a pipe whose reading end this judge closes before it sends
the request, and must end with a status other than 0 that it returned on its
own. A command that exits 0 there has reported an answer nobody received.
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
WIRE_DEPTH = 64  # the most any command's input may nest
SCENARIO_DEPTH = 128  # the most `scenario` and `states` input may nest: a judged scenario carries whole ledger entries
INPUT_REFUSED = 2  # the status of input a command could not read (conformance/README.md)


def faults(text: str) -> list[tuple[str, str]]:
    """The same JSON text with one fault each. `text` is compact JSON whose first key is "kind"."""
    assert text.startswith('{"kind": ')
    return [("a key repeated in one object", '{"kind": "nothing", ' + text[1:]),
            ("a number written with a fraction", text.replace('"min_hard_gates": 1', '"min_hard_gates": 1.0', 1)),
            ("a number written with an exponent", text.replace('"min_hard_gates": 1', '"min_hard_gates": 1e0', 1)),
            ("a number too precise to be an integer", text.replace('"min_hard_gates": 1', '"min_hard_gates": 1.00000000000000001', 1)),
            ("a byte that is not UTF-8", text[:-1] + ', "x": "\udcff"}')]


def tree_cases() -> list[tuple[str, bytes, bool]]:
    """One valid nested tree and one invalid starting field or relation at a time."""
    tree = {"kind": "tree", "root": {"gate": "hard"}, "policy": {"min_hard_gates": 2},
            "steps": [{"do": {"confirm": {}}}]}
    nodes = {"middle": {"gate": "soft"}, "grand": {"gate": "hard", "parent": "middle"}}

    def input_with(children, root=tree["root"]):
        return json.dumps({**tree, "root": root, "children": children}).encode("utf-8")

    def grandchild_of(parent):
        return {**nodes, "grand": {"gate": "hard", "parent": parent}}

    return [
        ("a tree with a grandchild is answered", input_with(nodes), True),
        ("a tree parent of the wrong type is refused", input_with(grandchild_of(None)), False),
        ("a tree parent that is absent is refused", input_with(grandchild_of("gone")), False),
        ("a tree node that refers to itself is refused", input_with(grandchild_of("grand")), False),
        ("a cycle in a tree is refused", input_with({**nodes, "middle": {"gate": "soft", "parent": "grand"}}), False),
        ("a second node named root is refused", input_with({**nodes, "root": {"gate": "hard"}}), False),
        ("a tree with a non-string starting gate is refused", input_with(nodes, {"gate": 1}), False),
    ]


def floor_cases() -> list[tuple[str, bytes, bool]]:
    """A `min_hard_gates` that is not a whole number makes the scenario invalid
    (issue 237): absent or below 1 is the floor 1, anything else that is not a
    whole number is refused whole, in intent, tree and status scenarios alike."""
    intent = {"kind": "intent", "criteria": {"c": {"gate": "hard"}},
              "policy": {"exception_separation": "helper", "min_hard_gates": 1},
              "steps": [{"do": {"confirm": {}}}]}
    tree = {"kind": "tree", "root": {"gate": "hard"}, "children": {},
            "policy": {"min_hard_gates": 1}, "steps": [{"do": {"confirm": {}}}]}
    status = {"kind": "status", "self": {"writer": "w", "platform": "p"},
              "policy": {"min_hard_gates": 1, "required": [], "trusted_writers": [],
                         "floors": {}, "attestors": {}, "makes": []},
              "obligations": {}, "intents": {}, "steps": [{"do": {}}]}

    def with_floor(scenario, floor):
        policy = {**scenario["policy"], "min_hard_gates": floor}
        return json.dumps({**scenario, "policy": policy}).encode("utf-8")

    cases = []
    for kind, scenario in (("intent", intent), ("tree", tree), ("status", status)):
        cases.append((f"a {kind} scenario with a whole-number floor is answered",
                      with_floor(scenario, 1), True))
        for name, floor in (("a string", "2"), ("a boolean", True), ("null", None), ("a fraction", 1.5)):
            cases.append((f"a {kind} scenario whose min_hard_gates is {name} is refused",
                          with_floor(scenario, floor), False))
    return cases


def isolation_cases() -> list[tuple[str, bytes, bool]]:
    """A `min_isolation` that is none of the three words makes a status scenario invalid (decision 0094). A result with an unknown word
    counts as `none`; a minimum read that way would ask for nothing."""
    def asking(minimum) -> bytes:
        policy = {"min_hard_gates": 1, "required": [], "trusted_writers": [], "floors": {}, "attestors": {}, "makes": [], "min_isolation": minimum}
        return json.dumps({"kind": "status", "self": {"writer": "w", "platform": "p"}, "policy": policy,
                           "obligations": {}, "intents": {}, "steps": [{"do": {}}]}).encode("utf-8")

    known = [(f"a status scenario whose min_isolation is {word} is answered", asking(word), True) for word in ("none", "best-effort", "enforced")]
    unknown = (("an unknown word", "strict"), ("a known word in capitals", "Enforced"), ("a number", 2), ("null", None), ("a list", ["enforced"]))
    return known + [(f"a status scenario whose min_isolation is {name} is refused", asking(minimum), False) for name, minimum in unknown]


def shown_cases() -> list[tuple[str, bytes, bool]]:
    """A `min_shown` that isn't an object with levels for some of the three gates makes a status scenario invalid (decision 0097). A gate
    or a level that nobody knows, read as no minimum, would ask for nothing."""
    def asking(minimum) -> bytes:
        policy = {"min_hard_gates": 1, "required": [], "trusted_writers": [], "floors": {}, "attestors": {}, "makes": [], "min_shown": minimum}
        return json.dumps({"kind": "status", "self": {"writer": "w", "platform": "p"}, "policy": policy,
                           "obligations": {}, "intents": {}, "steps": [{"do": {}}]}).encode("utf-8")

    known = [("an empty object", {}), ("a level for each gate", {"hard": "bounded", "soft": "sampled", "deferred": "asserted"}),
             *((f"{level} for a hard gate", {"hard": level}) for level in ("none", "asserted", "observed", "sampled", "bounded", "proven"))]
    unknown = [("a level alone", "bounded"), ("a list", ["hard"]), ("a list of nothing", []), ("a number", 4), ("true", True), ("null", None),
               ("for a gate in capitals", {"Hard": "bounded"}), ("for a gate that nobody knows, beside one that is known", {"hard": "bounded", "firm": "bounded"}),
               ("for a gate that a language uses for itself", {"__proto__": "bounded"}), ("a rank", {"hard": "exhaustive"}), ("a level in capitals", {"soft": "Bounded"}),
               ("an empty level", {"deferred": ""}), ("a level that is a number", {"hard": 4}), ("a level that is null", {"soft": None}), ("a level in a list", {"deferred": ["bounded"]}),
               ("a level that a language uses for itself", {"hard": "constructor"})]
    return ([(f"a status scenario whose min_shown is {name} is answered", asking(minimum), True) for name, minimum in known]
            + [(f"a status scenario whose min_shown is {name} is refused", asking(minimum), False) for name, minimum in unknown])


def ended_by_the_system(code: int) -> bool:
    """A status the kernel did not return itself: a POSIX signal, or a Windows exception (NTSTATUS error range)."""
    return code < 0 or 0xC0000000 <= code <= 0xCFFFFFFF


def run(command: list[str], data: bytes) -> tuple[int | None, str]:
    """The kernel's own exit status, or None and why when it gave none."""
    try:
        result = subprocess.run(command + ["scenario"], input=data, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as err:
        return None, f"{type(err).__name__}: {err}"
    code = result.returncode
    if code != 0 and (b"No space left on device" in result.stderr or b"ENOSPC" in result.stderr):
        return None, "disk full"
    if ended_by_the_system(code):
        return None, f"ended by the system (exit {code})"
    return code, ""


def json_depth(data: bytes) -> int:
    """How deep a JSON text nests, as the wire counts it, read without recursion: brackets outside strings."""
    depth = deepest = 0
    in_string = escaped = False
    for byte in data:
        if in_string:
            escaped, in_string = (False, True) if escaped else (byte == 0x5C, byte != 0x22)
        elif byte == 0x22:
            in_string = True
        elif byte in (0x5B, 0x7B):
            depth += 1
            deepest = max(deepest, depth)
        elif byte in (0x5D, 0x7D):
            depth -= 1
    return deepest


def nested(levels: int) -> str:
    """Arrays nested `levels` deep around a number: `levels` levels as the wire counts them."""
    return "[" * levels + "1" + "]" * levels


def in_field(text: str, levels: int) -> str:
    """`text`, a JSON object, with a field `x` added that makes the whole nest exactly `levels` deep."""
    return text[:-1] + (", " if text != "{}" else "") + '"x": ' + nested(levels - 1) + "}"


def deep_readings() -> list[tuple[str, str, bytes, dict]]:
    """Depth comes last even when the fault lies beyond what a recursive reader can reach (rules 8 and 10)."""
    deep = nested(100_000).encode()
    cases = []
    for command, name in (("canonical", "a canonical text"), ("key", "an array given as a preimage")):
        for what, data, reason in (
                ("nested 100,000 levels deep", deep, "too-deep"),
                ("cut short at 100,000 levels", deep[:-1], "not-json"),
                ("with a fraction before 100,000 arrays", b'[1.5,' + deep + b']', "not-an-integer"),
                ("with a repeated key after 100,000 arrays", b'[' + deep + b',{"x":0,"x":1}]', "duplicate-key")):
            cases.append((f"{name} {what} is {reason}", command, data, {"refused": reason}))
    return cases


def limit_cases(scenario: str, folder: pathlib.Path) -> list[tuple[str, str, bytes, object]]:
    """(name, command, input, what it must give): True to be answered with status 0, False to be refused with
    another status, or a dict that the answer, given with status 0, must hold."""
    key = json.loads((ROOT / "conformance" / "vectors" / "core-key.json").read_text(encoding="utf-8"))["accept"][0]["preimage"]

    def key_at(levels: int) -> bytes:
        # An `x-` name inside the inputs is open (core-key vectors); the preimage and inputs are two levels.
        text = json.dumps(key)
        at = text.index('"inputs": {') + len('"inputs": {')
        return (text[:at] + '"x-deep": ' + nested(levels - 2) + ", " + text[at:]).encode("utf-8")

    def check_at(levels: int) -> bytes:
        # Shaped as a check's input, naming a file it was not given: unknown-file before any provider starts. The deep value lies
        # in the project's own settings for the check, because any name may stand there (decision 0103). They are three levels in.
        asked = {"root": str(folder), "provider": ["none"], "executor": ["none"], "deadline_ms": 1000,
                 "obligation": {"kind": "check", "specified_by": ["a.txt"], "targets": [], "config": {}}, "inputs": [], "tools": [], "platform": {}}
        text = json.dumps(asked)
        return text.replace('"config": {}', '"config": {"x": ' + nested(levels - 3) + "}").encode("utf-8")

    absent = json.dumps({"ledger": str(folder / "absent.ledger")})
    states = json.dumps({"obligations": {"o1": {"depends_on": ["d1"]}}, "kind": "evidence",
                         "states": [{"definitions": {}, "tool": "t", "records": [], "running": []}]})
    wide = scenario[:-1] + ', "x": {' + ", ".join(f'"k{n}": {n}' for n in range(80_000)) + "}}"
    deep_and_repeated = '{"a": 1, "a": 2, "b": ' + nested(WIRE_DEPTH) + "}"
    w, s = WIRE_DEPTH, SCENARIO_DEPTH
    return [
        (f"a scenario nested {s} levels deep is answered", "scenario", in_field(scenario, s).encode(), True),
        (f"a scenario nested {s + 1} levels deep is refused", "scenario", in_field(scenario, s + 1).encode(), False),
        ("a scenario nested 100,000 levels deep is refused", "scenario", in_field(scenario, 100_000).encode(), False),
        ("a scenario with an object of 80,000 distinct keys is answered", "scenario", wide.encode(), True),
        (f"states nested {s} levels deep are answered", "states", in_field(states, s).encode(), True),
        (f"states nested {s + 1} levels deep are refused", "states", in_field(states, s + 1).encode(), False),
        (f"a ledger read nested {w} levels deep is answered", "ledger-read", in_field(absent, w).encode(), True),
        (f"a ledger read nested {w + 1} levels deep is refused", "ledger-read", in_field(absent, w + 1).encode(), False),
        (f"a path nested {w} levels deep is answered", "path", in_field('{"hex": "61"}', w).encode(), True),
        (f"a path nested {w + 1} levels deep is refused", "path", in_field('{"hex": "61"}', w + 1).encode(), False),
        (f"a path set nested {w} levels deep is answered", "path-set", in_field('{"paths": ["a", "b"]}', w).encode(), True),
        (f"a path set nested {w + 1} levels deep is refused", "path-set", in_field('{"paths": ["a", "b"]}', w + 1).encode(), False),
        (f"a canonical text nested {w + 1} levels deep is too-deep", "canonical", nested(w + 1).encode(), {"refused": "too-deep"}),
        *deep_readings(),
        (f"a canonical text nested {w + 1} levels deep with a key repeated is duplicate-key", "canonical",
         deep_and_repeated.encode(), {"refused": "duplicate-key"}),
        ("a preimage nested 100,000 levels deep is too-deep", "key", key_at(100_000), {"refused": "too-deep"}),
        # Bytes that no vector can hold, because a vector is a text (canonical encoding, rule 10).
        ("a canonical text of one byte that is not UTF-8 is not-json", "canonical", b"\xc0", {"refused": "not-json"}),
        ("a canonical text with a repeated key before a byte that is not UTF-8 is not-json", "canonical", b'{"a": 1, "a": "\xff"}', {"refused": "not-json"}),
        ("a canonical text with half a pair written as bytes is not-json", "canonical", b'["\xed\xa0\xbd"]', {"refused": "not-json"}),
        ("a preimage with a byte that is not UTF-8 is not-json", "key", b'{"inputs": {"x-note": "\xff"}}', {"refused": "not-json"}),
        ("a preimage that breaks off after a repeated key is not-json", "key", b'{"kind": "check", "kind": "check"', {"refused": "not-json"}),
        ("a preimage with a repeated key before a fraction is duplicate-key", "key", b'{"kind": 1, "kind": 1.5}', {"refused": "duplicate-key"}),
        (f"a check nested {w} levels deep is judged on its shape", "check", check_at(w),
         {"outcome": "refused", "reason": "unknown-file"}),
        (f"a check nested {w + 1} levels deep is bad-input", "check", check_at(w + 1),
         {"outcome": "refused", "reason": "bad-input"}),
    ]


def closed_cases(scenario: str, folder: pathlib.Path) -> list[tuple[str, list[str], bytes]]:
    """(name, command and arguments, input): one valid request for each command, whose answer would be written."""
    key = json.loads((ROOT / "conformance" / "vectors" / "core-key.json").read_text(encoding="utf-8"))["accept"][0]["preimage"]
    append = {"ledger": str(folder / "closed.ledger"), "kind": "note", "body": {}, "wait_ms": 1000}
    session = ["session", "--deadline-ms", "10000", "--max-line", "4096", "--max-log", "4096", "--", sys.executable, "-c", "pass"]
    return [(f"{argv[0]}: an answer that cannot be written does not exit 0", argv, data) for argv, data in (
        (["canonical"], b'{"a": 1}'), (["key"], json.dumps(key).encode()), (["scenario"], scenario.encode()),
        (["path"], b'{"hex": "61"}'), (["path-set"], b'{"paths": ["a", "b"]}'),
        (["ledger-read"], json.dumps({"ledger": str(folder / "absent.ledger")}).encode()),
        (["ledger-append"], json.dumps(append).encode()), (["check"], b"{}"), (["status"], b"{}"), (["run"], b"{}"),
        (session, b""))]


def ask(command: list[str], data: bytes) -> tuple[int | None, bytes, str, bytes]:
    """The kernel's own exit status, its output, and its standard error, or None and why when it gave no status of
    its own."""
    try:
        result = subprocess.run(command, input=data, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as err:
        return None, b"", f"{type(err).__name__}: {err}", b""
    if result.returncode != 0 and (b"No space left on device" in result.stderr or b"ENOSPC" in result.stderr):
        return None, b"", "disk full", result.stderr
    if ended_by_the_system(result.returncode):
        return None, b"", f"ended by the system (exit {result.returncode})", result.stderr
    return result.returncode, result.stdout, "", result.stderr


# What a crash writes on standard error and a stated refusal never does: a Rust panic or stack overflow, a JavaScript
# error that is not caught or a stack frame of one, a Python traceback.
CRASH_SIGNS = re.compile(rb"panicked at|overflowed its stack|stack overflow|fatal runtime error|RangeError|"
                         rb"Maximum call stack|^\s+at .+:\d+:\d+\)?[ \t\r]*$|Traceback \(most recent call last\)|RecursionError",
                         re.MULTILINE | re.IGNORECASE)


def stated_refusal(code: int, err: bytes) -> bool:
    """A command that answers too-deep input with a status refuses it as input it could not read: status 2, with
    nothing on standard error that a crash writes. Any other status, or a crash reported with status 2, is not the
    refusal the contract asks for."""
    return code == INPUT_REFUSED and not CRASH_SIGNS.search(err)


def closed(command: list[str], data: bytes) -> tuple[int | None, str]:
    """Start the command with its output on a pipe whose reading end is closed before the request is sent; its own
    exit status, or None and why when it gave none."""
    try:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as err:
        return None, f"{type(err).__name__}: {err}"
    child.stdout.close()  # no reader is left: every write of the answer fails
    try:
        child.stdin.write(data)
        child.stdin.close()
    except OSError:
        pass  # the command stopped reading; its exit status still says whether it claims an answer
    try:
        code = child.wait(timeout=60)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        return None, "ran out of time"
    if ended_by_the_system(code):
        return None, f"ended by the system (exit {code})"
    return code, ""


def judge_more(command: list[str], scenario: str) -> tuple[list[str], list[str], int]:
    """The limit and closed-output cases: the lines to print, the names rejected and how many did not finish."""
    lines: list[str] = []
    rejected: list[str] = []
    unfinished = 0
    with tempfile.TemporaryDirectory() as tmp:
        folder = pathlib.Path(tmp)
        for name, sub, data, want in limit_cases(scenario, folder):
            code, out, why, err = ask(command + [sub], data)
            if code is None:
                unfinished += 1
                lines.append(f"UNFINISHED {name}: {why}")
                continue
            if isinstance(want, dict):
                try:
                    answer = json.loads(out.decode("utf-8"))
                except (UnicodeDecodeError, ValueError, RecursionError):
                    answer = None
                ok = code == 0 and isinstance(answer, dict) and all(answer.get(k) == v for k, v in want.items())
                said = f"exit {code}, answered {out[:200]!r}"
            elif want:
                ok = code == 0
                said = f"exit {code}"
            else:
                ok = stated_refusal(code, err)
                said = f"exit {code}" + (f", standard error {err[:200]!r}" if code != 0 and not ok else "")
            lines.append(f"{'match   ' if ok else 'MISMATCH'} {name} ({said})")
            if not ok:
                rejected.append(name)
        for name, argv, data in closed_cases(scenario, folder):
            # The same request with a reader attached must be answered, or a non-zero exit below proves nothing.
            code, out, why, _ = ask(command + argv, data)
            if code != 0 or not out.strip():
                unfinished += 1
                lines.append(f"UNFINISHED {name}: the request is not answered even with a reader "
                             f"({why or f'exit {code}'})")
                continue
            code, why = closed(command + argv, data)
            if code is None:
                unfinished += 1
                lines.append(f"UNFINISHED {name}: {why}")
            elif code == 0:
                rejected.append(name)
                lines.append(f"MISMATCH {name} (exit 0)")
            else:
                lines.append(f"match    {name} (exit {code})")
    return lines, rejected, unfinished


def main() -> int:
    if "--" not in sys.argv or sys.argv[-1] == "--":
        print(__doc__)
        return 2
    command = sys.argv[sys.argv.index("--") + 1:]
    cases: list[tuple[str, bytes, bool]] = []
    rejected: list[str] = []
    unfinished = 0
    try:
        source = json.loads((ROOT / "conformance" / "kernel" / "status" / "nothing_confirmed_is_a_draft.json").read_text(encoding="utf-8"))
        asked = {"kind": source["kind"], **{k: v for k, v in source.items() if k not in ("kind", "claim", "covers", "why", "steps")},
                 "steps": [{"do": step["do"]} for step in source["steps"]]}
        text = json.dumps(asked)
        assert '"min_hard_gates": 1' in text
        cases.append(("the input without a fault is answered", text.encode("utf-8"), True))
        cases += [(f"{name} is refused", faulty.encode("utf-8", errors="surrogateescape"), False) for name, faulty in faults(text)]
        cases.extend(tree_cases())
        cases.extend(floor_cases())
        cases.extend(isolation_cases())
        cases.extend(shown_cases())
    except Exception as err:  # the judge could not build its cases: nothing was judged, which is not a pass or a mismatch
        unfinished = 1
        print(f"UNFINISHED the cases could not be made: {type(err).__name__}: {err}")
    for name, data, answered in cases:
        code, why = run(command, data)
        if code is None:
            unfinished += 1
            print(f"UNFINISHED {name}: {why}")
        elif (code == 0) == answered:
            print(f"match    {name} (exit {code})")
        else:
            rejected.append(name)
            print(f"MISMATCH {name} (exit {code})")
    total = len(cases)
    if cases:
        try:
            lines, more_rejected, more_unfinished = judge_more(command, text)
        except Exception as err:  # the judge could not build or clean up its cases: nothing was judged
            unfinished += 1
            print(f"UNFINISHED the limit and output cases: {type(err).__name__}: {err}")
        else:
            for line in lines:
                print(line)
            total += len(lines)
            rejected += more_rejected
            unfinished += more_unfinished
    matched = total - len(rejected) - unfinished if cases else 0
    print(json.dumps({"cases": total, "matched": matched,
                      "all_matched": not rejected and not unfinished and bool(cases),
                      "unfinished": unfinished, "rejected": rejected}))
    if unfinished or not cases:
        return 2
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
