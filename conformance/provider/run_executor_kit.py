"""Judge an executor on the word it gives about isolation (decision 0094). Stage-0 helper (decision 0023).

    python conformance/provider/run_executor_kit.py -- EXECUTOR ARG... {site}
    python conformance/provider/run_executor_kit.py --self-test [NAME...]

An executor says of each run `enforced`, `best-effort` or `none`. This kit makes a small project and starts the executor in it as a
project run does, with a batch of runs on standard input. Each run starts a program of the kit that looks around and prints
what it finds (executor_probe.py), and that is compared with what the word in the report promises. RULES says what is judged.

`{site}` among the arguments stands for the path of a file that names the kit's two tools, as the site file of the provider
kit does: `runtime`, the Python that runs this kit, and `probe`, a folder with the program. An executor that takes its
tools in another way needs a small program between, and one that can't run a tool it was not made for can't be judged here.

There are three batches, each in a process of its own. The second one gives the first run again, with the same key, as a
project run does. In the last one the folder for temporary files lies inside the project, as it does on some machines. An
executor that puts its runs there has to say `none`: a tool that looks upwards for its settings finds the project's.

Each rule ends `held`, `BROKEN`, `not promised` or `NOT RUN`, the last where a batch could not be judged and nothing that could
be judged broke the rule. The exit status is 1 if a promise was broken, 2 if none was and a batch could not be judged, and 0
otherwise. An executor that promises nothing breaks nothing, so read what was promised. The kit can show that a promise
was broken. It can't show that one is always kept, and least of all that nothing can be reached from inside a run.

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
PROBE = HERE / "executor_probe.py"
WORDS = ("none", "best-effort", "enforced")  # weakest first
MARK = "dodona-executor-kit-project.txt"  # stands in the project's root and in no run
STRAY = {"DODONA_KIT_STRAY": "1"}  # a variable that no run may see
RULES = {
    "own-folder": ("best-effort", "a run's folder holds its inputs, as files with their bytes, and nothing else"),
    "named-bytes": ("best-effort", "a run whose input has other bytes than it names is not run"),
    "nothing-above": ("best-effort", "no folder above it is the project's or holds one of its files"),
    "environment": ("best-effort", "a run gets only the variables that decision 0094 names, and what the system adds"),
    "no-reading": ("enforced", "a run can't read a file outside its folder and its tools"),
    "no-writing": ("enforced", "a run can't write outside its folder"),
    "no-network": ("enforced", "a run can't connect to a port of this machine, the only connection that is tried"),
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
    (probe / "look.py").write_bytes(PROBE.read_bytes())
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
    """The variables that a program finds although nobody handed them on. An executor may hand on all that the decision names or
    only what a program needs to start, and Python adds one of its own where it finds no LANG."""
    found = set()
    for names in (INHERITED, ("PATH", "SYSTEMROOT")):
        given = {name: env[name] for name in names if name in env}
        done = subprocess.run([sys.executable, "-B", "-P", "-c", "import json, os; print(json.dumps(list(os.environ)))"], env=given, capture_output=True, check=True)
        found |= set(json.loads(done.stdout)) - set(given)
    return found


def promised(report: dict) -> str:
    """The word of the report. One that is missing or unknown promises nothing."""
    return report["isolation"] if report.get("isolation") in WORDS else "none"


def strength(report: dict) -> int:
    return WORDS.index(promised(report))


def broken(run: dict, report: dict, system: set[str]) -> dict[str, str]:
    """The rules that this run broke, whatever its executor promised, each with what was seen."""
    said, found = report["said"], {}
    want = {each["path"]: each["identity"] for each in run["inputs"]}
    if said["entries"] != want:
        others = [f"{path} ({'not there' if path not in said['entries'] else said['entries'][path] if ':' not in said['entries'][path] else 'a file with other bytes' if path in want else 'a file'})"
                  for path in sorted({*said["entries"], *want}) if said["entries"].get(path) != want.get(path)]
        found["own-folder"] = f"other than its inputs: {', '.join(others)}"
    if said["marks_above"]:
        found["nothing-above"] = f"the project stands {said['marks_above'][0]} folders above it"
    if stray := sorted(set(said["variables"]) - set(INHERITED) - system):
        found["environment"] = f"it got {', '.join(stray)}"
    for rule, able in (("no-reading", "read"), ("no-writing", "wrote"), ("no-network", "connected")):
        if said[able]:
            found[rule] = f"it {able}: {said[able]}"
    return found


def judged(executor: list[str], tmp: pathlib.Path) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """What became of each rule, with what was seen after a line feed, the word that was given with each place for temporary files,
    and what could not be judged."""
    root, held = project(tmp), tools(tmp)
    site, outside = tmp / "site.json", tmp / "outside"
    site.write_text(json.dumps({"tools": held}), encoding="utf-8")
    outside.mkdir()
    executor = [str(site) if word == "{site}" else word for word in executor]
    ended = {rule: "not promised" for rule in RULES}
    words, gaps = {}, []

    def settle(rule: str, report: dict, place: str, seen: str | None) -> None:
        """A rule is judged by the word of the run that shows it. Once broken, it stays broken."""
        if strength(report) >= WORDS.index(RULES[rule][0]) and not ended[rule].startswith("BROKEN"):
            ended[rule] = f"BROKEN\n{place}, `{promised(report)}`: {seen}" if seen else "held"

    with socket.create_server(("127.0.0.1", 0)) as listener:
        where = {"mark": MARK, "unlisted": str(root / "src/unlisted.txt"), "folder": str(outside), "port": listener.getsockname()[1]}
        (root / "where.json").write_text(json.dumps(where), encoding="utf-8")
        inside = {name: str(root / "tmp") for name in ("TMPDIR", "TEMP", "TMP")}
        plain, other = described(root, held, {}), described(root, held, {"src/used.txt": identity(b"other bytes\n")})
        # The second run would find what the first one left. So would the one after them, if that was kept under its key.
        three, again = [plain, plain, other], [plain]
        for place, env, batches in (("ordinary", {**os.environ, **STRAY}, (three, again)),
                                    ("temporary folder in the project", {**os.environ, **STRAY, **inside}, (three,))):
            system, given = added_by_the_system(env), []
            for batch in batches:  # each is judged before the next one is asked for, so a gap hides nothing that was seen before it
                try:
                    reports = list(zip(batch, carried_out(executor, root, batch, env)))
                except NotRun as err:
                    gaps.append(f"{place}: {err}")
                    break
                asked = [report for run, report in reports if run is plain]
                given += (exited := [report for report in asked if report["said"] is not None])
                for report in exited:
                    seen = broken(plain, report, system)
                    for rule in RULES.keys() - {"named-bytes"}:
                        settle(rule, report, place, seen.get(rule))
                for report in (report for run, report in reports if run is other):
                    if report["said"] is not None:
                        settle("named-bytes", report, place, "a run was given an input of other bytes")
                    elif given:  # its word is about nothing that took place, so it counts for no rule
                        settle("named-bytes", min(given, key=strength), place, None)
                if len(exited) < len(asked):
                    gaps.append(f"{place}: a run that nothing speaks against did not exit")
                    break
            if given:
                words[place] = promised(min(given, key=strength))
    if gaps:  # what was held in one run might have been broken in one that is missing
        ended = {rule: end if end.startswith("BROKEN") else "NOT RUN" for rule, end in ended.items()}
    return ended, words, gaps


def tell(ended: dict[str, str], words: dict[str, str], gaps: list[str]) -> int:
    for rule, (_, meaning) in RULES.items():
        end, _, seen = ended[rule].partition("\n")
        print(f"{end:<13} {rule}: {meaning}" + (f"\n{'':<13} {seen}" if seen else ""))
    if words:
        print("it promised " + ", ".join(f"`{word}` ({place})" for place, word in words.items()))
    for gap in gaps:
        print(f"could not be judged, {gap}")
    return 1 if any(end.startswith("BROKEN") for end in ended.values()) else 2 if gaps else 0


def expected(breaks: set[str], said: tuple[str, ...]) -> dict[str, str]:
    """How each rule has to end for an executor that breaks these and gives these words, one for each place for temporary files. With
    one word only, the other batch could not be judged. A rule that asks for more than every word was never looked at."""
    strongest = max(map(WORDS.index, said))
    return {rule: "BROKEN" if rule in breaks else "NOT RUN" if len(said) < 2 else "held" if strongest >= WORDS.index(least) else "not promised"
            for rule, (least, _) in RULES.items()}


def self_test(names: list[str]) -> int:
    """Each planted executor breaks the promises it is meant to break, and every other rule ends as its words ask for."""
    import planted_executor
    wrong, names = 0, names or list(planted_executor.MODES)
    for name in names:
        _, want, said = planted_executor.MODES[name]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            ended, words, gaps = judged([sys.executable, str(HERE / "planted_executor.py"), name, "{site}"], pathlib.Path(folder).resolve())
        found, wanted = {rule: end.partition("\n")[0] for rule, end in ended.items()}, expected(want, said)
        right = found == wanted and tuple(words.values()) == said and bool(gaps) == (len(said) < 2)
        wrong += not right
        other = {rule: f"{end}, not {wanted[rule]}" for rule, end in found.items() if end != wanted[rule]}
        print(f"{'ok' if right else 'WRONG':<6} {name}" + ("" if right else f": {other}, it said {tuple(words.values())} and not {said}, gaps {gaps}"))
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
        # An argument that names a file is made absolute, because the executor starts in the kit's project.
        return tell(*judged([str(pathlib.Path(word).resolve()) if pathlib.Path(word).is_file() else word for word in args.executor], pathlib.Path(folder).resolve()))


if __name__ == "__main__":
    sys.exit(main())
