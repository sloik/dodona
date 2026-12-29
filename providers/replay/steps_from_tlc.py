"""Write a model's steps, as TLC dumped them, into the list that the replay provider reads.

    python steps_from_tlc.py --root . --dump steps.dot --log tlc.txt --model Checkout.tla --config design.cfg > design.steps.json

TLC writes the dump with `-dump dot,actionlabels steps.dot`, and its log is what it printed in the same run. The list is made only from
a complete run without an error, whose count of distinct states is that of the dump. SYMMETRY and VIEW are refused: with them TLC leaves
states out, and a way through the dump needn't be one that the model can go. With a CONSTRAINT the ways end where TLC stopped looking.

The states are numbered in the order in which they are met from the first ones, step by step in the order of the texts. So the same
model gives the same list on every machine.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys

STATE = re.compile(r'(-?[0-9]+) \[label="((?:[^"\\]|\\.)*)"(,style = filled)?\];?')
STEP = re.compile(r'(-?[0-9]+) -> (-?[0-9]+) \[label="((?:[^"\\]|\\.)*)".*\];?')
COMPLETE = "Model checking completed. No error has been found."
DISTINCT = re.compile(r"([0-9]+) distinct states found, 0 states left on queue\.")
TOKEN = re.compile(r'\s*(<<|>>|\|->|:>|@@|\.\.|[{}\[\](),]|[0-9]*[A-Za-z_][A-Za-z_0-9]*|-?[0-9]+|"(?:[^"\\]|\\.)*")')
LEFT_OUT = re.compile(r"^\s*(SYMMETRY|VIEW)\b", re.M)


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


def steps_of(dump: str, log: str) -> dict:
    if COMPLETE not in log:
        raise NotReadable("the log doesn't say that TLC finished without an error, so the dump may lack steps")
    states, first, steps = {}, set(), set()
    for line in dump.splitlines():
        if m := STEP.fullmatch(line.strip()):
            steps.add((m.group(1), unescaped(m.group(3)), m.group(2)))
        elif re.match(r"\s*-?[0-9]+ -> ", line):
            raise NotReadable("a step of the dump doesn't name its action; TLC writes the names with -dump dot,actionlabels")
        elif m := STATE.fullmatch(line.strip()):
            states[m.group(1)] = state_of(m.group(2))
            if m.group(3):
                first.add(m.group(1))
    counts = [int(m.group(1)) for m in DISTINCT.finditer(log)]
    if not states or counts != [len(states)]:
        raise NotReadable(f"the log counts {counts or 'no'} distinct states, and the dump holds {len(states)}")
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
    return {"variables": names, "first": sorted(number[ident] for ident in first), "states": [said[ident] for ident in number],
            "next": [[number[ident], action, number[end]] for ident in number for action, _, end in sorted(on[ident])]}


def main() -> int:
    parser = argparse.ArgumentParser(description="A model's steps, as TLC dumped them, for the replay provider.")
    parser.add_argument("--dump", required=True, type=pathlib.Path)
    parser.add_argument("--log", required=True, type=pathlib.Path)
    parser.add_argument("--model", required=True, action="append", help="a file of the model, by its path in the project; name each one")
    parser.add_argument("--config", required=True, help="the configuration that TLC ran with, by its path in the project")
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path("."), help="the project's folder")
    args = parser.parse_args()
    try:
        made_from = {path: (args.root / path).read_bytes() for path in [*args.model, args.config]}
        if found := LEFT_OUT.search(made_from[args.config].decode("utf-8")):
            raise NotReadable(f"{args.config} has {found.group(1)}, and then TLC leaves states out")
        found = steps_of(args.dump.read_text(encoding="utf-8"), args.log.read_text(encoding="utf-8"))
    except (NotReadable, OSError, UnicodeDecodeError) as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    identity = [{"path": path, "identity": "sha256:" + hashlib.sha256(made_from[path]).hexdigest()} for path in sorted(made_from)]
    rows = lambda key: ",\n  ".join(json.dumps(row, ensure_ascii=False) for row in found[key])  # noqa: E731  one state and one step a line, so that a change can be read
    sys.stdout.write(f'''{{
 "made_from": [
  {(","+chr(10)+"  ").join(json.dumps(each, ensure_ascii=False) for each in identity)}
 ],
 "variables": {json.dumps(found["variables"])},
 "first": {json.dumps(found["first"])},
 "states": [
  {rows("states")}
 ],
 "next": [
  {rows("next")}
 ]
}}
''')
    return 0


if __name__ == "__main__":
    sys.exit(main())
