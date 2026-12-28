"""Run a kernel against the conformance kit and judge it.

Stage-0 helper (decision 0023).

    python tools/run_kit.py [--only] -- <kernel command and arguments>

For each scenario under conformance/kernel/, the kernel command is started
with the scenario as JSON on standard input, without its expected results,
and must print one JSON object:

    {"results": [ <result after step 1>, <result after step 2>, ... ]}

The shape of a result is described in conformance/README.md. Every field a
scenario expects must be present and equal in value and in type (`true` is
not 1, and 1.0 is not 1); fields it does not mention are ignored, unless the
step names their place in `whole`. There the answer must hold exactly what the
step expects, and nothing where the step expects nothing. An answer
that names a key twice, or holds NaN or Infinity, is not read. Exit status is 0 if every scenario matched, 1 if the suite completed
with mismatches, and 2 if a process did not complete or no scenarios ran.

With --only the judge runs only the scenarios that a JSON list on standard input
names. The planted-defect runners ask for that, to judge a defect by the cases that
it names (issue 531). Such a run says nothing about the other scenarios. So its
report names the ones it ran under `only` and never says that all matched, and its
exit status is 1 if one of them mismatched and 2 if none did, never 0.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


def contains(actual, expected) -> bool:
    """True if every field in `expected` is present in `actual` with the same value."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and contains(actual[k], v) for k, v in expected.items())
    return same(actual, expected)


def same(actual, expected) -> bool:
    """Equal in value and in type. Python's == takes True for 1 and 1.0 for 1, and a kernel must not."""
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(same(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(same(a, e) for a, e in zip(actual, expected))
    return actual == expected


ABSENT = object()  # what stands at a place that a value doesn't have


def at(value, place: list[str]):
    """What stands in `value` at `place`, a list of names, or ABSENT."""
    for name in place:
        if not isinstance(value, dict) or name not in value:
            return ABSENT
        value = value[name]
    return value


def read_answer(output: str):
    """A kernel's answer, read strictly: no key twice in one object, and no NaN or Infinity, which are not JSON."""
    def no_repeats(pairs):
        if len({key for key, _ in pairs}) != len(pairs):
            raise ValueError("an object names a key twice")
        return dict(pairs)

    def not_json(name):
        raise ValueError(f"{name} is not JSON")

    return json.loads(output, object_pairs_hook=no_repeats, parse_constant=not_json)


def question(scenario: dict) -> dict:
    """What the kernel is shown: the scenario without the answers or the notes about it.

    The first version of this judge sent the whole scenario, expected results
    included, and a program that echoed them back passed every scenario.
    """
    asked = {k: v for k, v in scenario.items() if k not in ("claim", "covers", "why", "artifact_files")}
    asked["steps"] = [{"do": step["do"]} for step in scenario["steps"]]
    return asked


def judge_artifacts(files: dict, steps: list, results: list) -> list[str]:
    """Read the actual bytes at the location named by the kernel."""
    differences = []
    with tempfile.TemporaryDirectory() as work:
        root = pathlib.Path(work)
        staged = {}
        for identity, content in files.items():
            if not isinstance(content, str):
                raise ValueError(f"fixture artifact {identity} must contain text")
            body = content.encode("utf-8")
            if identity != "sha256:" + hashlib.sha256(body).hexdigest():
                raise ValueError(f"fixture artifact bytes differ from {identity}")
            path = root / identity.removeprefix("sha256:")
            path.write_bytes(body)
            staged[identity] = path
        for number, (step, result) in enumerate(zip(steps, results, strict=True), start=1):
            if "artifact_check" not in step:
                continue
            actual = result.get("artifact") if isinstance(result, dict) else None
            expected = step["artifact_check"]
            if expected is None:
                if isinstance(result, dict) and "artifact" in result:
                    differences.append(f"step {number}: the kernel handed off an artifact without a run")
                continue
            if not isinstance(expected, str):
                raise ValueError(f"step {number}: expected artifact bytes must be text or null")
            path = staged.get(actual) if isinstance(actual, str) else None
            if path is None:
                differences.append(f"step {number}: the kernel did not hand off a staged artifact")
            elif path.read_bytes() != expected.encode("utf-8"):
                differences.append(f"step {number}: the handed-off bytes came from the wrong build")
    return differences


def judge_whole(steps: list, results: list) -> list[str]:
    """`expect` doesn't see a field too many. So a step can name places in `whole`, where the answer must hold exactly what the step
    expects there, and nothing where the step expects nothing."""
    named = [(number, step["expect"], result, step["whole"])
             for number, (step, result) in enumerate(zip(steps, results, strict=True), start=1) if "whole" in step]
    if any(not isinstance(places, list) or not places or any(not isinstance(place, list) or not place or any(not isinstance(name, str) for name in place)
                                                             for place in places) for _, _, _, places in named):
        raise ValueError("`whole` must be a list of places, each of them a list of names")
    ever = {tuple(place) for _, expect, _, places in named for place in places if at(expect, place) is not ABSENT}
    differences = []
    for number, expect, result, places in named:
        for place in places:
            if tuple(place) not in ever:
                raise ValueError(f"no step expects anything at {'/'.join(place)}, so a misspelt place would pass as well")
            wanted, found = at(expect, place), at(result, place)
            if not isinstance(at(result, place[:-1]), dict) or not same(found, wanted):
                wanted, found = ("nothing" if value is ABSENT else json.dumps(value, sort_keys=True) for value in (wanted, found))
                differences.append(f"step {number}: {'/'.join(place)} must be exactly {wanted}, got {found}")
    return differences


def judge(scenario: dict, output: str) -> list[str]:
    """Return the list of differences; empty means the scenario matched."""
    try:
        results = read_answer(output)["results"]
    except (ValueError, KeyError, TypeError):
        return ["output is not a JSON object with a results list"]
    steps = scenario["steps"]
    if not isinstance(results, list) or len(results) != len(steps):
        return [f"expected {len(steps)} results, got {len(results) if isinstance(results, list) else 'none'}"]
    diffs = []
    for number, (step, result) in enumerate(zip(steps, results), start=1):
        if not contains(result, step["expect"]):
            diffs.append(f"step {number}: expected {json.dumps(step['expect'], sort_keys=True)}, "
                         f"got {json.dumps(result, sort_keys=True)}")
    diffs.extend(judge_whole(steps, results))
    if "artifact_files" in scenario or any("artifact_check" in step for step in steps):
        files = scenario.get("artifact_files")
        if not isinstance(files, dict) or not files:
            raise ValueError("artifact checks need staged fixture files")
        diffs.extend(judge_artifacts(files, steps, results))
    return diffs


def chosen(names: list[str]) -> list[str]:
    """The cases that a judge runs with --only, in the order of `names`, which are all the cases it has: those that a JSON list on
    standard input names. A list that names none, one twice or one that the judge doesn't have is refused."""
    asked = json.loads(sys.stdin.buffer.read())
    if not isinstance(asked, list) or not asked or any(not isinstance(name, str) for name in asked):
        raise ValueError("--only needs a JSON list of cases on standard input")
    wanted = set(asked)
    if len(wanted) != len(asked) or not wanted <= set(names):
        raise ValueError("--only takes each case once, and only cases of this judge")
    return [name for name in names if name in wanted]


def main() -> int:
    split = sys.argv.index("--") if "--" in sys.argv else len(sys.argv)
    some = "--only" in sys.argv and sys.argv.index("--only") < split
    command = sys.argv[split + 1:]
    if not command or split > 1 + some:  # no other option stands before the `--`
        print(__doc__)
        return 2
    scenarios = {f"{path.parent.name}/{path.stem}": path for path in sorted(ROOT.glob("conformance/kernel/*/*.json"))}
    only = None
    if some:
        try:
            only = chosen(list(scenarios))
        except ValueError as err:
            print(f"UNFINISHED the scenarios to run could not be read: {err}")
            print(json.dumps({"scenarios": 0, "matched": 0, "all_matched": False, "unfinished": 1, "rejected": []}))
            return 2
        scenarios = {name: scenarios[name] for name in only}
    rejected: list[str] = []
    unfinished = 0
    for name, path in scenarios.items():
        try:
            scenario = json.loads(path.read_text(encoding="utf-8"))
            done = subprocess.run(command, input=json.dumps(question(scenario)), capture_output=True, text=True,
                                  encoding="utf-8", timeout=60)
        except (OSError, ValueError, subprocess.TimeoutExpired) as err:
            unfinished += 1
            print(f"UNFINISHED {name}: {type(err).__name__}: {err}")
            continue
        if done.returncode != 0:
            unfinished += 1
            print(f"UNFINISHED {name}: kernel exited with {done.returncode}")
            continue
        try:
            diffs = judge(scenario, done.stdout)
        except (OSError, ValueError) as err:
            unfinished += 1
            print(f"UNFINISHED {name}: {type(err).__name__}: {err}")
            continue
        if diffs:
            rejected.append(name)
            print(f"MISMATCH {name}")
            for line in diffs:
                print(f"    {line}")
        else:
            print(f"match    {name}")
    matched = len(scenarios) - len(rejected) - unfinished
    report = {"scenarios": len(scenarios), "matched": matched,
              "all_matched": only is None and matched == len(scenarios) and bool(scenarios),
              "unfinished": unfinished, "rejected": rejected}
    print(json.dumps(report if only is None else report | {"only": only}))
    if unfinished or not scenarios:
        return 2
    return 1 if rejected else 0 if only is None else 2


if __name__ == "__main__":
    sys.exit(main())
