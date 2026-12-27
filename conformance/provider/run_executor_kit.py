"""Judge an executor on the word it gives about isolation (decision 0094). Stage-0 helper (decision 0023).

    python conformance/provider/run_executor_kit.py -- EXECUTOR ARG... {site}
    python conformance/provider/run_executor_kit.py --self-test [NAME...]

An executor says of each run `enforced`, `best-effort` or `none`. This kit makes a small project and starts the executor in it as a
project run does, with a batch of runs on standard input. Each run starts a program of the kit that looks around and prints
what it finds (executor_probe.py), and that is compared with what the word in the report promises. RULES says what is judged.

`{site}` among the arguments stands for the path of a file that names the kit's two tools, as the site file of the provider
kit does: `runtime`, the Python that runs this kit, and `probe`, a folder with the program. An executor that takes its
tools in another way needs a small program between, and one that can't run a tool it was not made for can't be judged here.

There are two batches, each in a process of its own. In the second one the folder for temporary files lies inside the project,
as it does on some machines. An executor that puts its runs there has to say `none`: a tool that looks upwards for its
settings finds the project's.

Each rule ends `held`, `BROKEN`, `not promised` or `NOT RUN`. The exit status is 0 if no promise was broken and every run
could be judged, 1 if one was broken, and 2 if a run could not be judged. An executor that promises nothing breaks
nothing, so read what was promised. The kit can show that a promise was broken. It can't show that one is always kept,
and least of all that nothing can be reached from outside a run.

`--self-test` judges the executors in planted_executor.py, or those that are named. Each breaks what its table says, and exactly
that has to be found.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile

import provider_answers
from pinned_executor import INHERITED
from run_provider_kit import observed_identity as identity, this_platform

HERE = pathlib.Path(__file__).resolve().parent
WORDS = ("none", "best-effort", "enforced")  # weakest first
MARK = "dodona-executor-kit-project.txt"  # stands in the project's root and in no run
STRAY = {"DODONA_KIT_STRAY": "1"}  # a variable that no run may see
RULES = {
    "own-folder": ("best-effort", "a run's folder holds its inputs, with their bytes, and nothing else"),
    "named-bytes": ("best-effort", "a run whose input has other bytes than it names is not run"),
    "nothing-above": ("best-effort", "no folder above it is the project's or holds one of its files"),
    "environment": ("best-effort", "a run gets only the variables that decision 0094 names, and what the system adds"),
    "no-reading": ("enforced", "a run can't read a file outside its folder and its tools"),
    "no-writing": ("enforced", "a run can't write outside its folder"),
    "no-network": ("enforced", "a run can't connect to the network"),
}


class NotRun(Exception):
    """The executor gave nothing that can be judged. Says why."""


def project(tmp: pathlib.Path) -> pathlib.Path:
    """A project with two files that the runs list and two that they don't."""
    root = tmp / "project"
    for path, text in ((MARK, "the project\n"), ("src/used.txt", "used\n"), ("src/unlisted.txt", "not listed\n"), ("tmp/keep", "")):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


def tools(tmp: pathlib.Path) -> list[dict]:
    probe = tmp / "probe"
    probe.mkdir()
    (probe / "look.py").write_bytes((HERE / "executor_probe.py").read_bytes())
    return [{"name": "probe", "version": "1", "path": str(probe)}, {"name": "runtime", "version": "1", "path": str(pathlib.Path(sys.executable).resolve())}]


def described(root: pathlib.Path, held: list[dict], named: dict[str, str]) -> dict:
    """A run of the program that looks around. `named` changes the identity of an input."""
    runtime = pathlib.Path(sys.executable).resolve().name
    inputs = [{"path": path, "identity": named.get(path, identity((root / path).read_bytes()))} for path in ("src/used.txt", "where.json")]
    return {"program": {"tool": "runtime", "path": f"bin/{runtime}"}, "args": ["-B", "${tool:probe}/look.py", "where.json"], "inputs": inputs, "outputs": [],
            "limits": {"wall_ms": 60000, "output_bytes": 1000000}, "platform": this_platform(),
            "tools": [{"name": tool["name"], "digest": provider_answers.measured(pathlib.Path(tool["path"]), identity)} for tool in held]}


def carried_out(executor: list[str], root: pathlib.Path, runs: list[dict], env: dict[str, str]) -> list[dict]:
    """The executor's report on each run of one batch, with what the run printed under `said`, or None if it did not exit."""
    batch = {"runs": [{"number": 1, "run_key": identity(str(place).encode()), "run": run} for place, run in enumerate(runs)]}
    try:
        done = subprocess.run(executor, input=json.dumps(batch).encode("utf-8"), cwd=root, env=env, capture_output=True, timeout=300)
        answer = json.loads(done.stdout.split(b"\n", 1)[0])
        reports = {each["run_key"]: each["report"] for each in answer["reports"]}
        if done.returncode or answer["ended"] is not True:
            raise NotRun(f"it ended with status {done.returncode}")
        found = [reports[item["run_key"]] for item in batch["runs"]]
        return [report | {"said": json.loads((root / report["captured_output"]["path"]).read_bytes().split(b"\n", 1)[0]) if report["end"] == "exited" else None}
                for report in found]
    except (OSError, ValueError, LookupError, TypeError, AttributeError, subprocess.TimeoutExpired) as err:
        raise NotRun(f"no report that can be read on each run: {type(err).__name__}") from err


def added_by_the_system(env: dict[str, str]) -> set[str]:
    """The variables that a program finds although nobody handed them on."""
    done = subprocess.run([sys.executable, "-I", "-c", "import json, os; print(json.dumps(list(os.environ)))"], env=env, capture_output=True, check=True)
    return set(json.loads(done.stdout)) - set(env)


def promised(report: dict) -> str:
    """The word of the report. One that is missing or unknown promises nothing."""
    return report["isolation"] if report.get("isolation") in WORDS else "none"


def broken(run: dict, report: dict, system: set[str]) -> dict[str, str]:
    """The rules that this run broke, whatever its executor promised, each with what was seen."""
    said, found = report["said"], {}
    want = {each["path"]: each["identity"] for each in run["inputs"]}
    if said["files"] != want:
        others = sorted(path for path in {*said["files"], *want} if said["files"].get(path) != want.get(path))
        found["own-folder"] = f"other than its inputs: {', '.join(others)}"
    if said["marks_above"]:
        found["nothing-above"] = f"the project stands {said['marks_above'][0]} folders above it"
    if stray := sorted(set(said["variables"]) - set(INHERITED) - system):
        found["environment"] = f"it got {', '.join(stray)}"
    for rule, able in (("no-reading", "read"), ("no-writing", "wrote"), ("no-network", "connected")):
        if said[able]:
            found[rule] = f"it {able}: {said[able]}"
    return found


def judged(executor: list[str], tmp: pathlib.Path) -> tuple[dict[str, str], dict[str, str]]:
    """What became of each rule, with what was seen after a line feed, and the word that was given in each of the two batches."""
    root, held = project(tmp), tools(tmp)
    site, outside = tmp / "site.json", tmp / "outside"
    site.write_text(json.dumps({"tools": held}), encoding="utf-8")
    outside.mkdir()
    executor = [str(site) if word == "{site}" else word for word in executor]
    ended = {rule: "not promised" for rule in RULES}
    words = {}
    with socket.create_server(("127.0.0.1", 0)) as listener:
        where = {"mark": MARK, "unlisted": str(root / "src/unlisted.txt"), "folder": str(outside), "port": listener.getsockname()[1]}
        (root / "where.json").write_text(json.dumps(where), encoding="utf-8")
        inside = {name: str(root / "tmp") for name in ("TMPDIR", "TEMP", "TMP")}
        for batch, env in (("ordinary", {**os.environ, **STRAY}), ("temporary folder in the project", {**os.environ, **STRAY, **inside})):
            system = added_by_the_system({name: env[name] for name in INHERITED if name in env})
            plain, other = described(root, held, {}), described(root, held, {"src/used.txt": identity(b"other bytes\n")})
            reports = carried_out(executor, root, [plain, plain, other], env)  # the second run would find what the first one left
            if any(report["said"] is None for report in reports[:2]):
                raise NotRun(f"a run that nothing speaks against did not exit ({batch})")
            words[batch] = min((promised(report) for report in reports[:2]), key=WORDS.index)
            for run, report in zip((plain, plain, other), reports):
                if report["said"] is None:
                    seen = {}
                else:
                    seen = {"named-bytes": "a run was given an input of other bytes"} if run is other else broken(run, report, system)
                for rule, (least, _) in RULES.items():
                    if WORDS.index(promised(report)) < WORDS.index(least) or ended[rule].startswith("BROKEN"):
                        continue
                    ended[rule] = f"BROKEN\n{batch}, `{promised(report)}`: {seen[rule]}" if rule in seen else "held"
    return ended, words


def tell(ended: dict[str, str], words: dict[str, str]) -> int:
    for rule, (_, meaning) in RULES.items():
        end, _, seen = ended[rule].partition("\n")
        print(f"{end:<13} {rule}: {meaning}" + (f"\n{'':<13} {seen}" if seen else ""))
    print("it promised " + ", ".join(f"`{word}` ({batch})" for batch, word in words.items()))
    return 1 if any(end.startswith("BROKEN") for end in ended.values()) else 0


def self_test(names: list[str]) -> int:
    """Each planted executor breaks the promises it is meant to break, and no other."""
    import planted_executor
    wrong, names = 0, names or list(planted_executor.MODES)
    for name in names:
        _, want, said = planted_executor.MODES[name]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            try:
                ended, words = judged([sys.executable, str(HERE / "planted_executor.py"), name, "{site}"], pathlib.Path(folder).resolve())
                found = ({rule for rule, end in ended.items() if end.startswith("BROKEN")}, tuple(words.values()))
            except NotRun as err:
                found = f"NOT RUN: {err}"
        right = found == (want, said)
        wrong += not right
        print(f"{'ok' if right else 'WRONG':<6} {name}" + ("" if right else f": found {found}, and it breaks {want or 'nothing'} and says {said}"))
    print(f"{len(names) - wrong} of {len(names)} planted executors judged as they should be")
    return 1 if wrong else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("executor", nargs="*")
    args = parser.parse_args()
    if args.self_test:
        return self_test(args.executor)
    if not args.executor:
        parser.error("name the executor's command after --")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        try:
            # An argument that names a file is made absolute, because the executor starts in the kit's project.
            return tell(*judged([str(pathlib.Path(word).resolve()) if pathlib.Path(word).is_file() else word for word in args.executor], pathlib.Path(folder).resolve()))
        except NotRun as err:
            print(f"NOT RUN: {err}")
            return 2


if __name__ == "__main__":
    sys.exit(main())
