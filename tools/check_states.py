"""Check the kernel's answer on every state a model reached.

Stage-0 helper (decision 0023).

    python tools/check_states.py --model kernel --dump FILE [--settings FILE] -- <kernel command>
    python tools/check_states.py --model intent --dump FILE -- <kernel command>
    python tools/check_states.py --model MODEL --dump FILE [--settings FILE] --planted KERNEL:NAME

The model checker can write out every state it reached (its `-dump` option).
The dump models in spec/kernel/MCDump.tla and spec/intent/MCDump.tla add a
variable `report` holding the model's own answer in each state. This tool
reads such a file, turns each state into the kernel's `states` input, and
requires the kernel to give the model's answer for every one.

That is a stronger link between model and code than scenarios: every state
within the model's bounds, not a sample. It is still bounded by the model, and
it checks only what the model's states contain.

Exit status is 0 only if the file holds at least one state and the kernel
agrees on all of them.

With --planted, the tool shows that the comparison can fail (issue 235). KERNEL
is `kernel` or `kernel2` and NAME is the exact name of one defect in that
kernel's defects.json. The tool copies the kernel to a temporary directory,
builds the copy if it needs building, and requires the unchanged copy to agree
on every state. It then plants that one defect and compares again. The last
line is JSON naming the kernel, the defect, the number of differences, the
outcome and `caught`. Exit status:

    0  caught: the defective copy differs from the model on at least one state
    1  MISSED: the defective copy agrees on every state
    2  nothing was shown: STALE (the text to replace is not in the source
       exactly once, so nothing was planted), BROKEN (the defective copy does
       not build), or UNFINISHED (the dump holds no states, the defect is not
       listed, the unchanged copy does not build or does not agree, or a
       comparison did not run to its end)

spec/kernel/dump-defects.json and spec/intent/dump-defects.json list, for each
dump model, the defects it should catch.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile


class Parser:
    """A reader for the values the model checker prints: records, functions
    with string keys, sets, tuples, strings, integers and booleans."""

    def __init__(self, text: str):
        self.text, self.at = text, 0

    def space(self) -> None:
        while self.at < len(self.text) and self.text[self.at].isspace():
            self.at += 1

    def take(self, token: str) -> bool:
        self.space()
        if self.text.startswith(token, self.at):
            self.at += len(token)
            return True
        return False

    def need(self, token: str) -> None:
        if not self.take(token):
            raise ValueError(f"expected {token!r} at {self.text[self.at:self.at + 30]!r}")

    def value(self):
        self.space()
        ch = self.text[self.at]
        if ch == '"':
            end = self.text.index('"', self.at + 1)
            out = self.text[self.at + 1:end]
            self.at = end + 1
            return out
        if self.take("<<"):
            items = self.items(">>")
            return items
        if self.take("{"):
            return self.items("}")
        if self.take("["):
            record = {}
            while True:
                self.space()
                key = re.compile(r"[A-Za-z_][A-Za-z0-9_]*").match(self.text, self.at)
                if not key:
                    raise ValueError(f"expected a field name at {self.text[self.at:self.at + 30]!r}")
                self.at = key.end()
                self.need("|->")
                record[key.group(0)] = self.value()
                if self.take("]"):
                    return record
                self.need(",")
        if self.take("("):  # a function written as (k :> v @@ k :> v)
            mapping = {}
            while True:
                key = self.value()
                self.need(":>")
                mapping[str(key)] = self.value()
                if self.take(")"):
                    return mapping
                self.need("@@")
        if self.take("TRUE"):
            return True
        if self.take("FALSE"):
            return False
        number = re.compile(r"-?\d+").match(self.text, self.at)
        if number:
            self.at = number.end()
            return int(number.group(0))
        raise ValueError(f"cannot read a value at {self.text[self.at:self.at + 30]!r}")

    def items(self, close: str) -> list:
        out = []
        if self.take(close):
            return out
        while True:
            out.append(self.value())
            if self.take(close):
                return out
            self.need(",")


def states(text: str):
    """Yield each state as a dictionary of variable name to value."""
    for block in re.split(r"^State \d+:\s*$", text, flags=re.M)[1:]:
        state = {}
        for part in re.split(r"^/\\ ", block.strip(), flags=re.M):
            part = part.strip()
            if not part:
                continue
            name, _, value = part.partition(" = ")
            state[name.strip()] = Parser(value).value()
        yield state


def kernel_case(state: dict, obligations: dict) -> tuple[dict, dict]:
    def entry(item: dict) -> dict:
        return {"obligation": item["ob"], "inputs": {d: str(h) for d, h in item["key"]["deps"].items()},
                "tool": str(item["key"]["tool"])}
    case = {"definitions": {d: str(h) for d, h in state["defHash"].items()}, "tool": str(state["toolHash"]),
            "records": [dict(entry(r), verdict=r["verdict"]) for r in state["ledger"]],
            "running": [entry(j) for j in state["running"]]}
    return case, state["report"]


def kernel_answer(result: dict) -> dict:
    return {o: (r["status"] if r["status"] != "unknown" else ("pending" if r.get("pending") else "unknown"))
            for o, r in result.items()}


def intent_case(state: dict) -> tuple[dict, dict]:
    amendments = sorted(state["amendments"], key=lambda a: json.dumps(a, sort_keys=True))
    case = {"confirmed": state["report"]["confirmed"],
            "criteria": {c: {"gate": g, "check": state["chk"][c]} for c, g in state["report"]["gates"].items()},
            "amendments": [dict({"by": a["by"], "source": a["source"]},
                                **({} if a["recorded"] == "missing" else {"claims": a["recorded"]})) for a in amendments]}
    want = {"delivered": state["report"]["delivered"], "fulfilled": state["report"]["fulfilled"],
            "amendments": [{"takes_effect": a["counted"], "level": a["level"]} for a in amendments]}
    return case, want


def intent_answer(result: dict) -> dict:
    return {"delivered": result["status"] in ("delivered", "fulfilled"), "fulfilled": result["status"] == "fulfilled",
            "amendments": [{"takes_effect": a["takes_effect"], "level": a["level"]} for a in result["amendments"]]}


ROOT = pathlib.Path(__file__).resolve().parent.parent


def rust_binary(copy: pathlib.Path) -> pathlib.Path:
    return copy / "target" / "release" / ("dodona-kernel.exe" if sys.platform == "win32" else "dodona-kernel")


# The kernels a defect can be planted in: where each lives (with its defects.json), how a copy of it
# is built, if it needs building, and how the copy is run. The Rust kernel is built as
# tools/kit_adequacy.py builds it; the second kernel runs from its sources, as kernel2/plant.js runs it.
KERNELS = {
    "kernel": {"directory": ROOT / "kernel",
               "build": lambda copy: ["cargo", "build", "--release", "--quiet", "--manifest-path", str(copy / "Cargo.toml"),
                                      "--target-dir", str(copy / "target")],
               "command": lambda copy: [str(rust_binary(copy))]},
    "kernel2": {"directory": ROOT / "kernel2", "build": None,
                "command": lambda copy: ["node", str(copy / "dodona-kernel2.js")]},
}


class Unfinished(Exception):
    """The comparison did not run to its end, so it showed nothing either way."""


def ask(command: list[str], payload: dict) -> list:
    done = subprocess.run(command + ["states"], input=json.dumps(payload).encode("utf-8"), capture_output=True, timeout=600)
    if done.returncode != 0:
        raise RuntimeError(f"the kernel exited with {done.returncode}")
    return json.loads(done.stdout.decode("utf-8"))["results"]


def compare(command: list[str], model: str, cases: list, wanted: list, settings: dict) -> int:
    """The number of states on which the kernel's answer is not the model's. Prints the first five."""
    differences = 0
    for start in range(0, len(cases), 5000):
        chunk = cases[start:start + 5000]
        payload = dict(settings, kind="evidence" if model == "kernel" else "intent", states=chunk)
        results = ask(command, payload)
        if len(results) != len(chunk):
            raise Unfinished(f"the kernel returned {len(results)} results for {len(chunk)} states")
        for offset, result in enumerate(results):
            got = kernel_answer(result) if model == "kernel" else intent_answer(result)
            if got != wanted[start + offset]:
                differences += 1
                if differences <= 5:
                    print(f"DIFFERENT in state {start + offset + 1}: model {json.dumps(wanted[start + offset], sort_keys=True)}, "
                          f"kernel {json.dumps(got, sort_keys=True)}")
    return differences


# Anything that stops a comparison before its end: the kernel could not start, ran out of time,
# exited with an error or gave an answer that cannot be read.
STOPPED = (Unfinished, RuntimeError, OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired)


def build(entry: dict, copy: pathlib.Path) -> str | None:
    """Build the copy if the kernel needs building. None if it built, otherwise why not."""
    if entry["build"] is None:
        return None
    try:
        done = subprocess.run(entry["build"](copy), capture_output=True, timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as err:
        return f"the build did not finish: {err}"
    return None if done.returncode == 0 else f"the build exited with {done.returncode}"


def anchor_count(source: str, text: str) -> int:
    """Count all starts of a nonempty anchor, even when two matches overlap."""
    if not text:
        return 0
    count = start = 0
    while (at := source.find(text, start)) != -1:
        count += 1
        start = at + 1
    return count


def planted(kernel: str, name: str, model: str, cases: list, wanted: list, settings: dict) -> int:
    """Plant one defect in a copy of the kernel and require the comparison to reject the copy.

    0 caught: the unchanged copy agrees on every state and the defective copy differs on at least one.
    1 MISSED: the defective copy agrees on every state.
    2 anything else, which shows nothing: STALE (the text to replace is not there exactly once),
      BROKEN (the defective copy does not build), or UNFINISHED (no states, no such defect, the
      unchanged copy does not build or does not agree, or a comparison did not run to its end)."""
    summary = {"model": model, "states": len(cases), "kernel": kernel, "defect": name,
               "differences": None, "outcome": None, "caught": False}

    def finish(outcome: str, code: int, message: str) -> int:
        print(message)
        summary["outcome"] = outcome
        print(json.dumps(summary))
        return code

    if not cases:
        return finish("unfinished", 2, "UNFINISHED: the dump holds no states, so nothing can be shown")
    entry = KERNELS[kernel]
    manifest = entry["directory"] / "defects.json"
    try:
        defects = json.loads(manifest.read_bytes().decode("utf-8"))["defects"]
        chosen = [defect for defect in defects if defect["name"] == name]
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as err:
        return finish("unfinished", 2, f"UNFINISHED: cannot read {kernel}/defects.json: {err}")
    if len(chosen) != 1:
        return finish("unfinished", 2, f"UNFINISHED: {kernel}/defects.json has {len(chosen)} defects named {name!r}, not one")
    defect = chosen[0]
    with tempfile.TemporaryDirectory() as directory:
        copy = pathlib.Path(directory) / entry["directory"].name
        try:
            shutil.copytree(entry["directory"], copy, ignore=shutil.ignore_patterns("target", "node_modules"))
            source = copy / defect["file"]
            original = source.read_bytes().decode("utf-8")
        except (OSError, UnicodeError, KeyError, TypeError) as err:
            return finish("unfinished", 2, f"UNFINISHED: cannot copy {kernel} or read the file to change: {err}")
        found = anchor_count(original, defect["find"])
        if found != 1:
            return finish("stale", 2, f"STALE    {name}: the text to replace is in {defect['file']} {found} times, "
                                      "not once; nothing was planted")
        # The unchanged copy first: if it does not agree, a difference in the defective copy would show nothing.
        why = build(entry, copy)
        if why is not None:
            return finish("unfinished", 2, f"UNFINISHED: the unchanged {kernel} copy: {why}")
        try:
            baseline = compare(entry["command"](copy), model, cases, wanted, settings)
        except STOPPED as err:
            return finish("unfinished", 2, f"UNFINISHED: the unchanged {kernel} copy: {err}")
        if baseline:
            return finish("unfinished", 2, f"UNFINISHED: the unchanged {kernel} copy disagrees with the model on {baseline} "
                                           "states, so a planted defect could show nothing")
        source.write_bytes(original.replace(defect["find"], defect["replace"], 1).encode("utf-8"))
        why = build(entry, copy)
        if why is not None:
            return finish("broken", 2, f"BROKEN   {name}: {why}; nothing was shown")
        try:
            differences = compare(entry["command"](copy), model, cases, wanted, settings)
        except STOPPED as err:
            return finish("unfinished", 2, f"UNFINISHED {name}: {err}; nothing was shown")
    summary["differences"] = differences
    if differences:
        summary["caught"] = True
        return finish("caught", 0, f"caught   {name}: {differences} of {len(cases)} states disagree with the model")
    return finish("missed", 1, f"MISSED   {name}: the {kernel} copy with this defect agrees with the model on every state")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True, choices=["kernel", "intent"])
    ap.add_argument("--dump", required=True, type=pathlib.Path)
    ap.add_argument("--settings", type=pathlib.Path, help="JSON with what the dump configuration fixed")
    ap.add_argument("--planted", metavar="KERNEL:NAME",
                    help="plant the defect NAME from KERNEL/defects.json in a copy of KERNEL and require a difference")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if args.planted is not None:
        kernel, colon, name = args.planted.partition(":")
        if not colon or kernel not in KERNELS or not name:
            ap.error(f"--planted takes KERNEL:NAME with KERNEL one of {', '.join(sorted(KERNELS))}")
        if command:
            ap.error("--planted runs its own copy of the kernel; give no kernel command")
    elif not command:
        ap.error("give the kernel command after --, or --planted KERNEL:NAME")
    settings = json.loads(args.settings.read_text(encoding="utf-8")) if args.settings else {}
    parsed = list(states(args.dump.read_text(encoding="utf-8")))
    cases, wanted = [], []
    for state in parsed:
        case, want = kernel_case(state, settings) if args.model == "kernel" else intent_case(state)
        cases.append(case)
        wanted.append(want)
    if args.planted is not None:
        return planted(kernel, name, args.model, cases, wanted, settings)
    try:
        differences = compare(command, args.model, cases, wanted, settings)
    except Unfinished as err:
        print(err)
        return 1
    print(json.dumps({"model": args.model, "states": len(cases), "differences": differences,
                      "all_agree": differences == 0 and bool(cases)}))
    return 0 if differences == 0 and cases else 1


if __name__ == "__main__":
    sys.exit(main())
