"""Compare two kernels on inputs the conformance kit does not contain. Stage-0 helper (decision 0023).

    python tools/kernel_differential.py [--rounds N] [--texts N] [--seed S] --a <kernel command> --b <kernel command>

The kit checks the fields its scenarios name, on the step orders its authors
thought of. Two kernels written apart can both pass it and still differ. Here
inputs are made at random in two ways, and the two kernels must give the same
answer in full: every field of every result, not only the ones the kit names.

First, every scenario is replayed with its steps drawn again at random,
repeated, dropped and reordered. Second, values are changed as well: each
value in a step may be replaced by another value
that some scenario of the same kind uses under the same name, so a verdict, a
gate, a level, a name or a key turns up where no scenario put it. Now and then a
value of the wrong type is put in its place: true, a number, an empty list, null. Only steps
are changed, never a scenario's settings.

Each step of a scenario is valid in any order by the contract, so both
kernels must answer. One that fails where the other answers is a difference.
Agreement is not correctness: two kernels can be wrong the same way. The
sequence is fixed by the seed, so a difference can be shown again.

Then both kernels read texts made at random, with `canonical` and with `key`
(issue 530): JSON with faults in it, often several, text that is no JSON, and
preimages with fields and sets that a key refuses. Here the reference answers
too (`tools/canonical.py`), so two kernels that are wrong the same way differ
from it. Every answer has to be the same in full, the reason of a refusal
included. A nonempty sample adds one value per command inside 100,000
arrays, after drawing the requested number of texts.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import functools
import hashlib
import json
import os
import pathlib
import random
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import run_kit  # noqa: E402

# What a run without arguments uses. The repository's own check asks whether these texts show each planted defect.
SEED, READINGS = 20261117, 600
# Questions asked at once, one processor left for whatever else runs here.
AT_ONCE = max(1, min(4, (os.cpu_count() or 1) - 1))


def read(output: bytes):
    """A kernel's answer, read strictly; anything else is recorded as no answer."""
    try:
        return run_kit.read_answer(output.decode("utf-8"))
    except ValueError:
        return {"did-not-answer": "not-json"}


def agree(one, two) -> bool:
    """Equal in value and in type: `true` beside 1 is a difference between two kernels."""
    return run_kit.same(one, two)

ROOT = pathlib.Path(__file__).resolve().parent.parent


def ask(command: list[str], scenario: dict):
    return put(command + ["scenario"], json.dumps(scenario).encode("utf-8"))


def put(command: list[str], data: bytes):
    try:
        done = subprocess.run(command, input=data, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as err:
        return {"did-not-answer": type(err).__name__}
    if done.returncode != 0:
        return {"did-not-answer": "exit"}
    return read(done.stdout)


ODD = [True, False, 0, 7, -1, "", "x", [], {}, ["a"], {"a": 1}, None]


def leaves(value, name, pool):
    """Collect every plain value in `value` under the name of the field that holds it."""
    if isinstance(value, dict):
        for key, inner in value.items():
            leaves(inner, key, pool)
    elif isinstance(value, list):
        for inner in value:
            leaves(inner, name, pool)
    elif isinstance(value, (str, bool, int)) and name is not None:
        pool.setdefault(name, [])
        if value not in pool[name]:
            pool[name].append(value)


def changed(value, name, pool, rng, rate):
    """A copy of `value` in which some plain values are replaced by others seen under the same name."""
    if isinstance(value, dict):
        return {key: changed(inner, key, pool, rng, rate) for key, inner in value.items()}
    if isinstance(value, list):
        return [changed(inner, name, pool, rng, rate) for inner in value]
    if isinstance(value, (str, bool, int)) and name in pool and rng.random() < rate:
        return rng.choice(pool[name])
    if isinstance(value, (str, bool, int)) and rng.random() < rate / 5:
        # A value of the wrong type where the scenario had a plain one: the kernels must agree on
        # what that means, and a review found three places where they did not.
        return rng.choice(ODD)
    return value


def variants(scenario: dict, rounds: int, rng: random.Random, pool: dict):
    steps = [{"do": step["do"]} for step in scenario["steps"]]
    base = {k: v for k, v in scenario.items() if k not in ("claim", "covers", "why", "steps")}
    for number in range(rounds):
        length = rng.randint(1, max(2, 2 * len(steps)))
        drawn = [rng.choice(steps) for _ in range(length)]
        if number % 2 == 0:
            yield dict(base, steps=drawn)  # the kit's own values, in an order the kit does not have
        else:
            # Only steps are changed. A scenario's settings must agree with each other, and the
            # contract says what a step does when it names something the scenario does not have.
            yield dict(base, steps=[changed(step, None, pool, rng, 0.15) for step in drawn])


# What a random text is made of. The names of an object are few, so that they repeat, and two of them are the same name.
NAMES = ['"a"', '"a"', '"\\u0061"', '"b"', '"b"', '"\\ud83d\\ude00"', '"😀"', '"～"', '"\\ud83d"']
SOUND = ["0", "-0", "7", "-12", "9007199254740991", "-9007199254740991", "true", "false", "null", '""', '"x"', '"\\ud83d\\ude00"',
         '"\\n\\/\\u001f\\u007f"', '"żł"', "[]", "{}"]
FAULTY = ["1.5", "1.0", "1E+5", "0e0", "9007199254740992", "-9007199254740992", "9" * 30, '"\\ud83d"', '"\\ude00\\ud83d"', '"\\ud83d\\u0061"',
          '"\\ud83d\\ud83d\\ude00"']
NO_JSON = ["01", "+1", "1.", ".5", "1e", "-", "NaN", "-Infinity", "tru", "nullx", "'a'", '"\\x"', '"\\u12g4"', '"\t"', '"', "\ufeff", "\u00a0", "\0",
           ",", ":", "]", "}", "[", "//"]
NO_UTF_8 = [b"\xff", b"\xc0\x80", b"\xed\xa0\xbd"]


def some_value(rng: random.Random, level: int = 0) -> str:
    """The text of a random value, each part now and then with a fault in it."""
    def gap() -> str:
        return rng.choice(["", "", "", " ", "\n", "\t\r"])
    kind = rng.random() if level < 4 else 1
    if kind < 0.25 or level == 0 and kind < 0.4:
        return "[" + ",".join(gap() + some_value(rng, level + 1) + gap() for _ in range(rng.randrange(4))) + "]"
    if kind < 0.6 or level == 0 and kind < 0.95:
        return "{" + ",".join(gap() + rng.choice(NAMES) + gap() + ":" + gap() + some_value(rng, level + 1) + gap() for _ in range(rng.randrange(5))) + "}"
    return rng.choice(SOUND if rng.random() < 0.7 else FAULTY)


def some_text(rng: random.Random) -> bytes:
    """A random text: a value, now and then too deep, broken off, with something in it that no JSON holds, or no UTF-8."""
    text, kind = some_value(rng), rng.random()
    if kind < 0.1:
        levels = rng.randrange(60, 68)
        text = "[" * levels + text + "]" * levels
    if (kind := rng.random()) < 0.12:
        text = text[:rng.randrange(len(text) + 1)]
    elif kind < 0.3:
        at = rng.randrange(len(text) + 1)
        text = text[:at] + rng.choice(NO_JSON) + text[at:]
    data = text.encode("utf-8")
    if rng.random() < 0.06:
        at = rng.randrange(len(data) + 1)
        data = data[:at] + rng.choice(NO_UTF_8) + data[at:]
    return data


TEXTS = ["a", "b", "c", "\U0001f600", "\uff5e"]
NO_TEXT = [None, 1, True, [], ["a"], {}]
ANY = [None, 0, 1, "x", True, [], [1], ["b", "a"], {}, {"extra": 1}]
CHANGES = ["set", "set", "unknown field", "platform", "entries", "depth", "another type"]


def some_preimage(rng: random.Random, sound: list[dict]) -> bytes:
    """The text of a preimage with up to three changes of different kinds, so that a key often has more than one reason to refuse it."""
    def some(pool: list):
        return copy.deepcopy(rng.choice(pool))

    def some_set():
        kind = rng.random()
        if kind < 0.15:
            return [some(NO_TEXT)]
        return some(TEXTS) if kind < 0.3 else [some(TEXTS if rng.random() < 0.9 else NO_TEXT) for _ in range(rng.randrange(5))]
    value = some(sound)
    for change in rng.sample(CHANGES, rng.choice([0, 1, 1, 2, 3, 3])):
        inputs = value["inputs"] if isinstance(value.get("inputs"), dict) else {}
        where = rng.choice([value, value, inputs, value["provider"] if isinstance(value.get("provider"), dict) else {}])
        if change == "set":
            inputs[rng.choice(canonical.SETS)] = some_set()
        elif change == "unknown field":
            where[rng.choice(["extra", "x-note", "", "Platform"])] = some(ANY)
        elif change == "platform":
            where["platform"] = some(ANY)
        elif change == "entries":
            name = rng.choice(sorted(canonical.ENTRIES))
            inputs[name] = [{field: "x" for field in rng.sample(sorted(canonical.ENTRIES[name]) + ["extra", "x-note"], 2)}, some(ANY)]
        elif change == "depth":
            inputs["x-deep"] = functools.reduce(lambda inner, _: [inner], range(rng.randrange(58, 66)), 1)
        else:
            value[rng.choice(["inputs", "provider", "obligation"])] = some(ANY)
    if rng.random() < 0.1:
        value = some(ANY + [[value]])
    return json.dumps(value, ensure_ascii=rng.random() < 0.5).encode("utf-8") if rng.random() < 0.9 else some_text(rng)


def readings(rng: random.Random, count: int) -> list[tuple[str, bytes]]:
    """The command and its input for both kernels. Alternate texts and preimages, then add a deep pair."""
    sound = [row["preimage"] for name in ("core-key", "core-key-more")
             for row in json.loads((ROOT / "conformance" / "vectors" / f"{name}.json").read_text(encoding="utf-8"))["accept"]]
    asked = [("key", some_preimage(rng, sound)) if number % 2 else ("canonical", some_text(rng)) for number in range(count)]
    if asked:
        # Draw these last so every earlier question still follows from the same seed.
        for command in ("canonical", "key"):
            deep = b"[" * 100_000 + some_value(rng).encode("utf-8") + b"]" * 100_000
            asked.append((command, deep if command == "canonical" else b'{"inputs":{"x-deep":' + deep + b'}}'))
    return asked


def by_the_rules(command: str, data: bytes) -> dict:
    """The reference's answer to `canonical` or `key`."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return {"refused": "not-json"}
    if reason := canonical.fault(text, 64):
        return {"refused": reason}
    value = json.loads(text)
    if command == "key":
        try:
            return {"core_key": canonical.core_key(value)}
        except ValueError as err:
            return {"refused": str(err)}
    written = canonical.encode(value)
    return {"canonical": written, "sha256": hashlib.sha256(written.encode("utf-8")).hexdigest()}


def differing(first: list[str], second: list[str], asked: list[tuple[str, bytes]]) -> list[tuple]:
    """Every reading that the two kernels and the reference don't answer alike, with the three answers."""
    def answers(each: tuple[str, bytes]) -> tuple:
        command, data = each
        return put(first + [command], data), put(second + [command], data), by_the_rules(command, data)
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        return [(command, data, *said) for (command, data), said in zip(asked, pool.map(answers, asked))
                if not (agree(said[0], said[2]) and agree(said[1], said[2]))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rounds", type=int, default=20, help="variants per scenario")
    ap.add_argument("--texts", type=int, default=READINGS, help="texts and preimages to read, plus two deep inputs for a nonempty sample")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--a", nargs="+", required=True)
    ap.add_argument("--b", nargs="+", required=True)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    compared = differed = unanswered = 0
    pools: dict[str, dict] = {}
    for path in sorted(ROOT.glob("conformance/kernel/*/*.json")):
        scenario = json.loads(path.read_text(encoding="utf-8"))
        pool = pools.setdefault(scenario["kind"], {})
        for key, value in scenario.items():
            if key not in ("kind", "name", "claim", "covers", "why", "steps"):
                leaves(value, key, pool)
        for step in scenario["steps"]:
            leaves(step["do"], None, pool)
    work = []
    for path in sorted(ROOT.glob("conformance/kernel/*/*.json")):
        scenario = json.loads(path.read_text(encoding="utf-8"))
        work += [(path, number, variant) for number, variant in enumerate(variants(scenario, args.rounds, rng, pools[scenario["kind"]]), start=1)]

    def both(each: tuple) -> tuple:
        variant = each[2]
        one, two = ask(args.a, variant), ask(args.b, variant)
        return one, two
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        for (path, number, variant), (one, two) in zip(work, pool.map(both, work)):
            compared += 1
            if "did-not-answer" in one and "did-not-answer" in two:
                unanswered += 1  # every input made here is built from valid parts, so this is counted and reported
                if unanswered <= 3:
                    print(f"NEITHER ANSWERED {path.parent.name}/{path.stem}, variant {number} (seed {args.seed}):", json.dumps(variant)[:900])
            if not agree(one, two):
                differed += 1
                if differed <= 5:
                    print(f"DIFFERENT {path.parent.name}/{path.stem}, variant {number} (seed {args.seed}):")
                    print("  input:", json.dumps(variant)[:1500])
                    print("  first: ", json.dumps(one, sort_keys=True)[:700])
                    print("  second:", json.dumps(two, sort_keys=True)[:700])
    asked = readings(random.Random(args.seed), args.texts)
    unlike = differing(args.a, args.b, asked)
    for command, data, one, two, reference in unlike[:5]:
        print(f"DIFFERENT {command} (seed {args.seed}):")
        for what, said in (("input:", ascii(data)), ("first:", json.dumps(one)), ("second:", json.dumps(two)), ("reference:", json.dumps(reference))):
            print(f"  {what} {said[:700]}")
    differed += len(unlike)
    good = differed == 0 and unanswered == 0 and compared > 0 and bool(asked)
    print(json.dumps({"compared": compared, "texts": len(asked), "different": differed, "neither_answered": unanswered, "all_agree": good}))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
