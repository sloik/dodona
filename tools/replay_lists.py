"""Keep the lists of steps for the replays of dodona's own models in line with a recorded run of the model checker (decision 0108).

    python tools/replay_lists.py                                    say what doesn't fit, and exit with 1 if anything doesn't
    python tools/replay_lists.py --write                            make every list again from the recorded run
    python tools/replay_lists.py --record OUT --run 180 --note TEXT keep what `tools/check_models.py --save OUT` brought back as run 180

The modules in `replays/goal-steps` and `replays/tree-steps` name the steps of two models, and their lists stand in `replays/goal` and
`replays/tree`. A run is kept under `spec/runs`: for each case what TLC printed and how it ended, and for each list the states and
steps that TLC wrote out, compressed. This program starts no model checker. It makes a list with `providers/replay/steps_from_tlc.py`,
as any project does, and holds it against the one in the repository byte for byte. It also looks whether `replays/planted.json` says of
every planted defect of both models what it is in the code, and whether every kind of step is replayed somewhere.
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "providers" / "tlc"))  # behind everything else, because every provider has a module `provider`
from judge import judge  # noqa: E402

RUNS = "spec/runs"
CODE = "kernel2/status.js"  # judges a project, with every file that it loads
LOADS = re.compile(r"\brequire\('(\./[\w./-]+)'\)")


class NotKept(Exception):
    """No list can be made: the run isn't recorded, isn't complete, or is one of other files."""


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: pathlib.Path):
    return json.loads(path.read_text(encoding="utf-8"))


def binding(tracked: Iterable[str], read: Callable[[str], bytes]) -> list[str]:
    """Every file that a project has to bind to run the replays: the code, and each description with all that it needs. The replay
    provider takes each other file for code, so nothing else may be among them."""
    held, open_ = set(), [CODE]
    while open_:
        if (path := open_.pop()) not in held:
            held.add(path)
            for name in LOADS.findall(read(path).decode("utf-8")):
                beside = pathlib.PurePosixPath(path).parent / name
                open_.append(beside.as_posix() if beside.suffix else f"{beside.as_posix()}.js")
    for path in tracked:
        if re.fullmatch(r"replays/[^/]+/[^/]+\.replay\.json", path):
            told = json.loads(read(path))
            held |= {path, path.removesuffix(".json") + ".defects.json", told["steps"], told["mapping"]}
            held |= {file["path"] for file in json.loads(read(told["steps"]))["made_from"]}
    return sorted(held)


def modules(root: pathlib.Path) -> dict[str, dict]:
    """The folders that hold a module of steps, each with its list of cases."""
    return {path.parent.relative_to(root).as_posix(): read_json(path) for path in sorted(root.glob("replays/*/expected.json"))}


def outputs_of(spec: dict, case: dict) -> list[str]:
    """The files that the run of a case leaves. One that ends at a violation leaves its dump unfinished, so nobody keeps that."""
    name = case["config"].removesuffix(".cfg")
    return [f"{name}.txt", f"{name}.exit", *(f"{name}.{kept}.gz" for kept in spec["keep"] if case["expect"] == "no-violation")]


def wrong_outcomes(spec: dict, out: pathlib.Path) -> list[str]:
    """The cases that didn't end as they have to, judged by the model provider's own judge."""
    wrong = []
    for case in spec["cases"]:
        name = case["config"].removesuffix(".cfg")
        came = judge(case, int((out / f"{name}.exit").read_text(encoding="ascii")), (out / f"{name}.txt").read_text(encoding="utf-8", errors="replace"))
        if not came["match"]:
            wrong.append(f"{name} shows {came['outcome']}, and expected.json asks for something else")
    return wrong


def run_of(root: pathlib.Path, folder: str, spec: dict) -> pathlib.Path:
    """Where the outputs of the folder's run are, once all of it has been held against what the index says."""
    runs = [run for run in read_json(root / RUNS / "index.json")["runs"] if run.get("folder") == folder and not run.get("superseded_by")]
    if len(runs) != 1:
        raise NotKept(f"{len(runs)} runs of it are recorded that no later one has replaced, and it needs one")
    run, out = runs[0], root / RUNS / runs[0]["outputs"]
    if set(run["files"]) != {path.name for path in (root / folder).iterdir()} or set(run["other_files"]) != set(spec["beside"]):
        raise NotKept(f"{run['id']} doesn't name exactly the files that there are")
    ran_on = {**{f"{folder}/{name}": digest for name, digest in run["files"].items()}, **run["other_files"]}
    if changed := [path for path, digest in ran_on.items() if sha(root / path) != digest]:
        raise NotKept(f"{changed[0]} has changed since {run['id']}, so its cases have to run again (replays/README.md says how)")
    left = {name for case in spec["cases"] for name in outputs_of(spec, case)}
    if not out.is_dir() or {path.name for path in out.iterdir()} != left or set(run["outputs_sha256"]) != left:
        raise NotKept(f"{run['id']} doesn't hold exactly the outputs of its cases")
    if changed := [name for name, digest in run["outputs_sha256"].items() if sha(out / name) != digest]:
        raise NotKept(f"{changed[0]} is not the output that {run['id']} recorded")
    if wrong := wrong_outcomes(spec, out):
        raise NotKept(f"{run['id']}: {wrong[0]}")
    return out


def lists_of(root: pathlib.Path, folder: str, spec: dict) -> dict[str, bytes]:
    """Every list that the folder's run gives, by the path where it belongs."""
    out, lists = run_of(root, folder, spec), {}
    with tempfile.TemporaryDirectory() as beside:
        dump, made = pathlib.Path(beside) / "steps.dot", pathlib.Path(beside) / "made.json"
        for case in spec["cases"]:
            if case["expect"] != "no-violation":
                continue
            name = case["config"].removesuffix(".cfg")
            dump.write_bytes(gzip.decompress((out / f"{name}.steps.dot.gz").read_bytes()))
            model = [word for path in (f"{folder}/{spec['model']}", *spec["beside"]) for word in ("--model", path)]
            done = subprocess.run([sys.executable, "-B", str(ROOT / "providers/replay/steps_from_tlc.py"), "--root", str(root), "--dump", str(dump),
                                   "--log", str(out / f"{name}.txt"), *model, "--config", f"{folder}/{case['config']}", "--out", str(made)],
                                  capture_output=True, text=True, encoding="utf-8", check=False)
            if done.returncode != 0:
                raise NotKept(f"{name} gives no list: {done.stderr.strip()}")
            lists[f"{folder.removesuffix('-steps')}/{name}.steps.json"] = made.read_bytes()
    return lists


def problems(root: pathlib.Path) -> list[str]:
    """What doesn't fit between the modules, their recorded runs and the lists."""
    found, made = [], set()
    for folder, spec in modules(root).items():
        try:
            lists = lists_of(root, folder, spec)
        except NotKept as why:
            found.append(f"{folder}: {why}")
            made.update(f"{folder.removesuffix('-steps')}/{case['config'].removesuffix('.cfg')}.steps.json" for case in spec["cases"])
            continue
        made.update(lists)
        found.extend(f"{path} is not the list that the recorded run gives" for path, text in lists.items() if not (root / path).is_file() or (root / path).read_bytes() != text)
    found.extend(f"{path} comes from no recorded run" for path in sorted(p.relative_to(root).as_posix() for p in root.glob("replays/*/*.steps.json")) if path not in made)
    return found


def planted_in_the_models(root: pathlib.Path) -> dict[str, set[str]]:
    """The planted defects of both models, without the word before their name that says how a case shows them."""
    return {model: {case["config"].removesuffix(".cfg").partition("_")[2] for case in read_json(root / f"spec/{model}/expected.json")["cases"]
                    if case["config"].startswith(("mutant_", "unreach_"))} for model in ("intent", "tree")}


def replays_of(root: pathlib.Path) -> dict[str, dict]:
    """Every description, by its path, with the names of the mistakes that are planted beside it."""
    return {path.relative_to(root).as_posix(): {**read_json(path), "mistakes": [one["name"] for one in read_json(path.with_suffix(".defects.json"))]}
            for path in sorted(root.glob("replays/*/*.replay.json"))}


def table_problems(table: dict[str, dict], models: dict[str, set[str]], replays: dict[str, dict]) -> list[str]:
    """What doesn't fit between the table of planted mistakes, the planted defects of both models and the replays."""
    found, named = [], {path: set() for path in replays}
    for model, planted in models.items():
        rows = set(table.get(model, {}))
        found.extend(f"no row says what {name}, planted in spec/{model}, is in the code" for name in sorted(planted - rows))
        found.extend(f"the row {name} is about no planted defect of spec/{model}" for name in sorted(rows - planted))
    for name, row in ((name, row) for rows in table.values() for name, row in rows.items()):
        if "not_planted" in row:
            why = row["not_planted"]
            if len(row) != 1 or not isinstance(why, str) or not why.strip():
                found.append(f"the row {name} says that the code can't make this mistake, so it needs the reason and nothing else")
            continue
        mistake = row.get("same_mistake_as", name)
        if mistake not in replays.get(row["replay"], {}).get("mistakes", []):
            found.append(f"the row {name} names a mistake that isn't planted beside {row['replay']}")
        if not row.get("after") or not row.get("report"):
            found.append(f"the row {name} doesn't say after which step it shows, and where")
        named.setdefault(row["replay"], set()).add(mistake)
    for path, one in replays.items():
        found.extend(f"{path} is tried with {name}, and no row says where that has to show" for name in one["mistakes"] if name not in named[path])
    for mapping in sorted({one["mapping"] for one in replays.values()}):
        nowhere = set.intersection(*(set(one.get("not_replayed", {})) for one in replays.values() if one["mapping"] == mapping))
        found.extend(f"no list for {mapping} has a step {name}" for name in sorted(nowhere))
    return found


def record(root: pathlib.Path, saved: pathlib.Path, number: int, note: str) -> None:
    """Keep the outputs of every case as one run, in the place of the one before. Nothing is written unless each case ended as it has to."""
    index, folders = read_json(root / RUNS / "index.json"), modules(root)
    for folder, spec in folders.items():
        if wrong := wrong_outcomes(spec, saved / pathlib.PurePosixPath(folder).name):
            raise NotKept(f"{folder}: {wrong[0]}")
    for folder, spec in folders.items():
        name = pathlib.PurePosixPath(folder).name
        ident, out = f"run-{number}-{name}", root / RUNS / f"run-{number}" / name
        out.mkdir(parents=True)
        for file in (file for case in spec["cases"] for file in outputs_of(spec, case)):
            data = (saved / name / file.removesuffix(".gz")).read_bytes()
            (out / file).write_bytes(gzip.compress(data, mtime=0) if file.endswith(".gz") else data)
        for run in index["runs"]:
            if run.get("folder") == folder and not run.get("superseded_by"):
                run["superseded_by"] = ident
        index["runs"].append({"id": ident, "date": datetime.date.today().isoformat(), "folder": folder, "outputs": f"run-{number}/{name}",
                              "files": {path.name: sha(path) for path in sorted((root / folder).iterdir())}, "other_files": {path: sha(root / path) for path in spec["beside"]},
                              "outputs_sha256": {path.name: sha(path) for path in sorted(out.iterdir())}, "claims": [], "note": note})
    (root / RUNS / "index.json").write_bytes((json.dumps(index, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="The lists of steps for the replays of dodona's own models.")
    parser.add_argument("--write", action="store_true", help="make every list again from the recorded run")
    parser.add_argument("--record", type=pathlib.Path, metavar="OUT", help="keep what tools/check_models.py --save brought back into this folder, and make the lists from it")
    parser.add_argument("--run", type=int, help="the number of the run to record")
    parser.add_argument("--note", help="what to say about the run: which job it was, and why")
    args = parser.parse_args()
    if (args.record is None) != (args.run is None) or (args.record is None) != (args.note is None):
        parser.error("--record, --run and --note belong together")
    try:
        if args.record:
            record(ROOT, args.record, args.run, args.note)
        if args.write or args.record:
            for folder, spec in modules(ROOT).items():
                for path, text in lists_of(ROOT, folder, spec).items():
                    (ROOT / path).write_bytes(text)
    except (NotKept, OSError) as why:
        print(f"refused: {why}", file=sys.stderr)
        return 2
    found = problems(ROOT) + table_problems(read_json(ROOT / "replays/planted.json"), planted_in_the_models(ROOT), replays_of(ROOT))
    print("\n".join(found) or f"{len(list(ROOT.glob('replays/*/*.steps.json')))} lists of steps are what the recorded run gives")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
