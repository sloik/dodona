"""Write a model's steps, as TLC dumped them, into the list that the replay provider reads.

    python providers/replay/steps_from_tlc.py --root . --dump steps.dot --log tlc.txt --model Checkout.tla --config design.cfg --out design.steps.json

TLC writes the dump with `-dump dot,actionlabels steps.dot`, and its log is what it printed in the same run. The list is made only from
a complete run without an error, and only if the dump holds as many states and steps as the log counts. Name each file of the model with
--model: the log tells which files TLC read, and only TLC's own modules need no mention. No log tells which configuration TLC ran with, so
that is the word of whoever runs this program.

A number further from 0 than 9007199254740991 is refused, because Node, which runs the replay, would take it for another one. TLC counts
with 32 bits, so it never writes such a number.

SYMMETRY and VIEW are refused: with them TLC leaves states out, and a way through the dump needn't be one that the model can go. With a
constraint the ways end where TLC stopped looking: it counts the steps and the first states outside of it, and doesn't write them.
`left_out` says how many the list lacks. The log doesn't tell them from a first state that the model gives twice, nor from a step that the
dump has lost, so these are among them.

The states are numbered in the order in which they are met from the first ones, step by step in the order of the texts. So the same
model gives the same list on every machine. The program writes the file itself, because a shell that redirects may change the bytes, and
it empties the old list before the program has looked at anything. The list takes the old one's place only once it's written in full, so
after a refusal the old list is as it was.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
import tempfile

STATE = re.compile(r'(-?[0-9]+) \[label="((?:[^"\\]|\\.)*)"(,style = filled)?\];?')
STEP = re.compile(r'(-?[0-9]+) -> (-?[0-9]+) \[label="((?:[^"\\]|\\.)*)".*\];?')
STAYS = re.compile(r'(-?[0-9]+) -> \1 \[style="dashed"\];')  # no step of the model: TLC writes one for each state when it checks a temporal property
COMPLETE = "Model checking completed. No error has been found."
BEGUN = re.compile(r"^Finished computing initial states: ([0-9]+) (?:distinct )?states? generated(?:, with ([0-9]+) of them distinct)? at ", re.M)
COUNTED = re.compile(r"^([0-9]+) states generated, ([0-9]+) distinct states found, 0 states left on queue\.$", re.M)
PARSED = re.compile(r"^Parsing file (?:(.*)[/\\])?([^/\\\n]+)\.tla$", re.M)
STANDARD = {"Bags", "FiniteSets", "Integers", "Naturals", "Randomization", "RealTime", "Reals", "Sequences", "TLC", "Toolbox"}  # the modules that TLC 1.7.4 brings
TOKEN = re.compile(r'\s*(<<|>>|\|->|:>|@@|\.\.|[{}\[\](),]|[0-9]*[A-Za-z_][A-Za-z_0-9]*|-?[0-9]+|"(?:[^"\\]|\\.)*")')
WORD, NESTED = re.compile(r'"(?:[^"\\\n]|\\.)*"|\\\*.*|\(\*|\w+'), re.compile(r"\(\*|\*\)")
MERGES, NARROWS = {"SYMMETRY", "VIEW"}, {"CONSTRAINT", "CONSTRAINTS", "ACTION_CONSTRAINT", "ACTION_CONSTRAINTS"}
EXACT = 2**53 - 1  # JavaScript has every whole number up to this one on both sides of 0, and beyond it takes one for another


class NotReadable(Exception):
    """The dump, its log or the model isn't what a list can be made from."""


def value_of(text: str):
    """A TLA+ value as TLC prints it, in JSON: numbers, texts and truth values as they are, everything else an object with one field that says what it is."""
    tokens, at = [], 0
    while at < len(text.rstrip()):
        found = TOKEN.match(text, at)
        if not found:
            raise NotReadable(f"no value that this program knows: {text[at:at + 60]!r}")
        tokens.append(found.group(1))
        at = found.end()
    value, end = read(tokens, 0)
    if end != len(tokens):
        raise NotReadable(f"more than one value: {text[:80]!r}")
    return value


def expect(tokens: list[str], at: int, word: str) -> int:
    if at >= len(tokens) or tokens[at] != word:
        raise NotReadable(f"{word} is missing in {' '.join(tokens)[:80]!r}")
    return at + 1


def items(tokens: list[str], at: int, end: str, one):
    found = []
    while tokens[at:at + 1] != [end]:
        if found:
            at = expect(tokens, at, ",")
        item, at = one(tokens, at)
        found.append(item)
    return found, at + 1


def field(tokens: list[str], at: int):
    value, after = read(tokens, expect(tokens, at + 1, "|->"))
    return (tokens[at], value), after


def read(tokens: list[str], at: int):
    if at >= len(tokens):
        raise NotReadable("a value ends too early")
    word = tokens[at]
    if re.fullmatch(r"-?[0-9]+", word):
        if abs(int(word)) > EXACT:
            raise NotReadable(f"JavaScript has no exact number for {word}, only up to {EXACT} on both sides of 0")
        if tokens[at + 1:at + 2] == [".."]:
            last, at = read(tokens, at + 2)
            if type(last) is not int:
                raise NotReadable(f"no number after {word}..")
            return {"set": list(range(int(word), last + 1))}, at
        return int(word), at + 1
    if word.startswith('"'):
        return json.loads(word), at + 1
    if word in ("TRUE", "FALSE"):
        return word == "TRUE", at + 1
    if word == "{":
        members, at = items(tokens, at + 1, "}", read)
        return {"set": sorted(members, key=written)}, at
    if word == "<<":
        members, at = items(tokens, at + 1, ">>", read)
        return {"sequence": members}, at
    if word == "[":
        fields, at = items(tokens, at + 1, "]", field)
        return {"record": dict(sorted(fields))}, at
    if word == "(":
        pairs = []
        while True:
            key, at = read(tokens, at + 1)
            value, at = read(tokens, expect(tokens, at, ":>"))
            pairs.append([key, value])
            if tokens[at:at + 1] != ["@@"]:
                break
        return {"function": sorted(pairs, key=written)}, expect(tokens, at, ")")
    if re.fullmatch(r"[A-Za-z_0-9]+", word):  # a number has been taken above
        return {"model_value": word}, at + 1
    raise NotReadable(f"{word!r} starts no value")


def written(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def unescaped(label: str) -> str:
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) == "n" else m.group(1), label)


def state_of(label: str) -> dict:
    """The variables of a state. TLC writes one conjunct for each, and a long value may go on in the next line."""
    text = unescaped(label)
    conjuncts = re.split(r"(?:^|\n)/\\ ", text)[1:] if text.startswith("/\\ ") else [text]
    pairs = [conjunct.split(" = ", 1) for conjunct in conjuncts]
    if any(len(pair) != 2 for pair in pairs):
        raise NotReadable(f"no state: {text[:80]!r}")
    return {name.strip(): value_of(value) for name, value in pairs}


def words_of(config: str) -> set[str]:
    """The words of a configuration, each text and each comment being one of its own. A comment in (* *) may hold another one."""
    words, depth, at = set(), 0, 0
    while found := (NESTED if depth else WORD).search(config, at):
        at = found.end()
        depth += {"(*": 1, "*)": -1}.get(found.group(), 0)
        words.add(found.group())
    return words


def check_files(log: str, named: list[str]) -> None:
    """The model's files are those that TLC read, without its own modules. One that lies beside the model is the model's, whatever its name."""
    read = PARSED.findall(log)
    own = sorted({module for folder, module in read if module not in STANDARD or folder == read[0][0]})
    if sorted(path.rpartition("/")[2].removesuffix(".tla") for path in named) != own:
        raise NotReadable(f"--model names each file of the model once and no other, and TLC read {', '.join(f'{module}.tla' for module in own) or 'none'}")


def steps_of(dump: str, log: str, narrowed: bool = False) -> dict:
    """The list, without the files it was made from. `narrowed` says that TLC ran with a constraint, so that it may have counted more steps than it wrote."""
    if COMPLETE not in log:
        raise NotReadable("the log doesn't say that TLC finished without an error, so the dump may lack steps")
    if not dump.rstrip().endswith("\n}\n}"):
        raise NotReadable("the dump stops before its end")
    states, first, steps, lines = {}, set(), set(), 0
    for line in dump.split("\n"):
        if m := STEP.fullmatch(line):
            steps.add((m.group(1), unescaped(m.group(3)), m.group(2)))
            lines += 1  # TLC writes and counts a step as often as there are parameters that give it
        elif m := STATE.fullmatch(line):
            states[m.group(1)] = state_of(m.group(2))
            if m.group(3):
                first.add(m.group(1))
        elif re.match(r"-?[0-9]", line) and not STAYS.fullmatch(line):
            raise NotReadable(f"no state and no step with the name of its action, as -dump dot,actionlabels writes them: {line[:80]!r}")
    begun, counted = BEGUN.findall(log), COUNTED.findall(log)
    if len(begun) != 1 or len(counted) != 1:
        raise NotReadable("the log doesn't hold the counts of one complete run")
    (tried, different), (generated, distinct) = begun[0], map(int, counted[0])
    if (len(states), len(first)) != (distinct, int(different or tried)):
        raise NotReadable(f"the log counts {distinct} states and {different or tried} first ones, and the dump holds {len(states)} and {len(first)}")
    if (lacking := generated - int(tried) - lines) < 0 or lacking and not narrowed:
        raise NotReadable(f"the log counts {generated - int(tried)} steps, and the dump holds {lines}")
    if not steps:
        raise NotReadable("the model takes no step, so there is nothing to replay")
    if nowhere := sorted({ident for start, _, end in steps for ident in (start, end)} - set(states)):
        raise NotReadable(f"a step leads from or to {nowhere[0]}, and the dump holds no such state")
    names = sorted(next(iter(states.values())))
    if any(sorted(state) != names for state in states.values()):
        raise NotReadable("the states of the dump don't all have the same variables")
    said = {ident: [state[name] for name in names] for ident, state in states.items()}
    on: dict[str, list] = {ident: [] for ident in states}
    for start, action, end in steps:
        on[start].append((action, written(said[end]), end))
    order, number = sorted(first, key=lambda ident: written(said[ident])), {}
    for ident in order:  # grows while it is walked: each state brings those that follow it
        if ident not in number:
            number[ident] = len(number)
            order.extend(end for _, _, end in sorted(on[ident]))
    if len(number) != len(states):
        raise NotReadable("the dump holds states that no first state leads to")
    return {"variables": names, "first": sorted(number[ident] for ident in first), "left_out": generated - len(first) - lines if narrowed else 0, "states": [said[ident] for ident in number],
            "next": [[number[ident], action, number[end]] for ident in number for action, _, end in sorted(on[ident])]}


def is_a_value(value) -> bool:
    """Whether this has a form that `value_of` gives and is the same value in JavaScript, which rounds a number beyond EXACT and keeps only
    one of two equal members or keys. Otherwise the code would run with something else than the list says, and nobody would hear of it."""
    if not isinstance(value, dict):
        return isinstance(value, (bool, str)) or type(value) is int and abs(value) <= EXACT
    once = lambda found: len({written(one) for one in found}) == len(found)  # noqa: E731
    form, held = next(iter(value.items())) if len(value) == 1 else (None, None)
    if form == "model_value":
        return isinstance(held, str) and held != ""
    if form == "record":
        return isinstance(held, dict) and all(map(is_a_value, held.values()))
    if form == "function":
        return (isinstance(held, list) and all(isinstance(pair, list) and len(pair) == 2 and all(map(is_a_value, pair)) for pair in held)
                and once([pair[0] for pair in held]))
    return form in ("set", "sequence") and isinstance(held, list) and all(map(is_a_value, held)) and (form == "sequence" or once(held))


def is_a_list(model) -> bool:
    """Whether this has the shape of what this program writes. The replay provider asks that of each list it reads. One without a step
    isn't a list: nothing could differ from it."""
    whole, named = lambda n, end: type(n) is int and 0 <= n < end, lambda words: all(isinstance(word, str) and word for word in words)
    lists = ("made_from", "variables", "first", "states", "next")
    if not isinstance(model, dict) or set(model) != {*lists, "left_out"} or not all(isinstance(model[name], list) for name in lists):
        return False
    count, names = len(model["states"]), model["variables"]
    return (whole(model["left_out"], EXACT + 1) and named(names) and len(set(names)) == len(names)
            and model["made_from"] != [] and all(isinstance(file, dict) and set(file) == {"path", "identity"} and named(file.values()) for file in model["made_from"])
            and all(isinstance(state, list) and len(state) == len(names) and all(map(is_a_value, state)) for state in model["states"])
            and model["first"] != [] and all(whole(n, count) for n in model["first"])
            and model["next"] != [] and all(isinstance(step, list) and len(step) == 3 and whole(step[0], count) and isinstance(step[1], str) and whole(step[2], count) for step in model["next"]))


def as_text(found: dict) -> str:
    """The list as JSON, with one state and one step a line, so that a change can be read."""
    rows = lambda key: ",\n  ".join(json.dumps(row, ensure_ascii=False) for row in found[key])  # noqa: E731
    return f'''{{
 "made_from": [
  {rows("made_from")}
 ],
 "variables": {json.dumps(found["variables"])},
 "first": {json.dumps(found["first"])},
 "left_out": {found["left_out"]},
 "states": [
  {rows("states")}
 ],
 "next": [
  {rows("next")}
 ]
}}
'''


def text_of(log: pathlib.Path) -> str:
    """What TLC printed. Windows PowerShell writes what it redirects as UTF-16, and says so in the first two bytes."""
    return log.read_text(encoding="utf-16" if log.read_bytes()[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8")


def put(text: str, out: pathlib.Path) -> None:
    """Write the file beside its place, and then put it there: a disk that fills up leaves what was there before."""
    with tempfile.TemporaryDirectory(dir=out.parent) as beside:
        new = pathlib.Path(beside) / out.name
        new.write_bytes(text.encode("utf-8"))
        new.replace(out)


def in_project(path: str) -> str:
    """A file's name as dodona has it on every system: with forward slashes, and nothing before it."""
    return pathlib.PurePath(path).as_posix()


def main() -> int:
    parser = argparse.ArgumentParser(description="A model's steps, as TLC dumped them, for the replay provider.")
    parser.add_argument("--dump", required=True, type=pathlib.Path)
    parser.add_argument("--log", required=True, type=pathlib.Path)
    parser.add_argument("--model", required=True, type=in_project, action="append", help="a file of the model, by its path in the project; name each one that TLC read, without its own modules")
    parser.add_argument("--config", required=True, type=in_project, help="the configuration that TLC ran with, by its path in the project")
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path("."), help="the project's folder")
    parser.add_argument("--out", required=True, help="the file to write the list to")
    args = parser.parse_args()
    out = pathlib.Path(args.out)
    try:
        made_from = {path: (args.root / path).read_bytes() for path in [*args.model, args.config]}
        if out.exists() and any(out.samefile(file) for file in (args.dump, args.log, *(args.root / path for path in made_from))):
            raise NotReadable(f"the list is made from {args.out}, and would take its place")
        words, log = words_of(made_from[args.config].decode("utf-8")), text_of(args.log)
        if merging := sorted(words & MERGES):
            raise NotReadable(f"{args.config} has {merging[0]}, and then TLC leaves states out")
        check_files(log, args.model)
        found = steps_of(args.dump.read_text(encoding="utf-8"), log, bool(words & NARROWS))
        found["made_from"] = [{"path": path, "identity": "sha256:" + hashlib.sha256(made_from[path]).hexdigest()} for path in sorted(made_from)]
        put(as_text(found), out)
    except (NotReadable, OSError, ValueError) as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    print(f"{args.out}: {len(found['states'])} states, {len(found['next'])} steps" + (f", {found['left_out']} left out by a constraint" if found["left_out"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
