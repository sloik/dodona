"""Run the replays of dodona's own models here, and hold each planted mistake against the place that was written down for it (decision 0108).

    python tools/run_replays.py [--only WORD] [--jobs N]

Each check runs as the replay provider has it run, within the time that the provider gives it. A replay has to pass. A planted mistake
has to be noticed, and to show first where its row in `replays/planted.json` says: after which kind of step, and in which parts of the
report. A mistake that shows somewhere else was noticed for another reason than the one it was planted for. The provider can't know
that, and no kernel asks it.

`--only` takes the checks whose name holds this word, planted mistakes included. That is the way to try a new one. What comes of it is
printed and kept nowhere, so it is no evidence. Start this in the root of the repository.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path += [str(ROOT / "conformance" / "provider"), str(ROOT / "providers" / "replay")]  # behind everything else, because every provider has a module `provider`
import kernel_differential  # noqa: E402
import replay_lists  # noqa: E402
import steps_from_tlc  # noqa: E402
from pinned_executor import NotRun, watch  # noqa: E402

TABLE = "replays/planted.json"
spec = importlib.util.spec_from_file_location("dodona_replay_provider", ROOT / "providers" / "replay" / "provider.py")
provider = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provider)


class CannotRun(Exception):
    """The replays can't run here, so nothing can be said about them."""


def files_here() -> list[dict]:
    """What a project has to bind for the replays, as the provider gets it."""
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    paths = replay_lists.binding(tracked, lambda path: (ROOT / path).read_bytes())
    return [{"path": path, "identity": "sha256:" + hashlib.sha256((ROOT / path).read_bytes()).hexdigest()} for path in paths]


def checks_here(only: str, planted: bool) -> tuple[str, list[dict], list[dict]]:
    """Node, the files that the replays need, and the checks whose name holds the word, with the planted mistakes or without them."""
    if pathlib.Path.cwd().resolve() != ROOT:
        raise CannotRun("start this in the root of the repository")
    files, node = files_here(), shutil.which("node")
    given = provider.enumerate_obligations({"files": files})
    checks = [check for check in given["obligations"] if only in check["name"] and (planted or "defect" not in check["config"])]
    if given["rejected"] or not checks or node is None:
        raise CannotRun(f"no replay can run: {given['rejected'] or ('node is not here' if node is None else 'none has such a name')}")
    return node, files, checks


def ended(check: dict, files: list[dict], node: str, folder: pathlib.Path, *, in_time: bool = True, **environment: str) -> dict:
    """What the provider says of a check, once its run has ended here. `folder` takes what the run prints."""
    said = provider.describe_run({"obligation": check, "inputs": files, "tools": [{"name": "node", "digest": "sha256:" + "0" * 64}], "platform": {}})
    if "final" in said:
        return said["final"]
    run, printed = said["next"], folder / "printed"
    try:
        status, text = watch([node, *run["args"]], ROOT, wall_ms=run["limits"]["wall_ms"] if in_time else None, output_bytes=None, env={**os.environ, **environment})
    except NotRun as why:
        return {"verdict": "unfinished", "reason": f"{why.end}: {why}"}
    printed.write_bytes(text)
    return provider.interpret(check, {"exit_status": status, "captured_output": {"path": str(printed)}})["final"]


def place(found: dict) -> tuple[str, list[str]]:
    """After which kind of step a replay first differed from the model, and which parts of the report were wrong there."""
    parts = []
    for one in found["variables"]:
        model, code = (steps_from_tlc.value_of(one[who]) for who in ("model", "code"))
        if isinstance(model, dict) and isinstance(code, dict) and "record" in model and "record" in code:
            model, code = model["record"], code["record"]
            parts += [name for name in {*model, *code} if steps_from_tlc.written(model.get(name)) != steps_from_tlc.written(code.get(name))]
        else:
            parts.append(one["variable"])
    return found["way"][found["after"] - 1] if found["after"] else "the start", sorted(parts)


def rows_of(table: dict[str, dict]) -> dict[tuple[str, str], dict[str, dict]]:
    """The rows about each planted mistake, by the replay that it is planted for and its name there. Two rows can be about the same one."""
    rows: dict[tuple[str, str], dict[str, dict]] = {}
    for name, row in ((name, row) for group in table.values() for name, row in group.items()):
        if "replay" in row:
            rows.setdefault((row["replay"], row.get("same_mistake_as", name)), {})[name] = row
    return rows


def wrong(check: dict, final: dict, rows: dict[tuple[str, str], dict[str, dict]]) -> list[str]:
    """What is not as it has to be about a check that has ended. A planted mistake that was noticed is a check that passed."""
    if final["verdict"] != "passed":
        return [f"{final['verdict']}: {json.dumps(final.get('summary') or final.get('reason'), ensure_ascii=False)[:1500]}"]
    if "defect" not in check["config"]:
        return []
    told = rows.get((check["config"]["replay"], check["config"]["defect"]["name"]), {})
    after, parts = place(final["summary"]["found"])
    return [] if told and all((row["after"], sorted(row["report"])) == (after, parts) for row in told.values()) else [
        f"it shows first after {after}, in {', '.join(parts)}, and " + (
            "; ".join(f"the row {name} says after {row['after']}, in {', '.join(row['report'])}" for name, row in told.items()) or f"{TABLE} has no row about it")]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the replays of dodona's own models here, with the mistakes planted in the code.")
    parser.add_argument("--only", metavar="WORD", default="", help="only the checks whose name holds this word")
    parser.add_argument("--jobs", type=int, default=kernel_differential.AT_ONCE, help="how many checks run at once")
    args = parser.parse_args()
    try:
        node, files, checks = checks_here(args.only, planted=True)
    except CannotRun as why:
        print(f"refused: {why}", file=sys.stderr)
        return 2
    rows, right = rows_of(replay_lists.read_json(ROOT / TABLE)), 0
    with tempfile.TemporaryDirectory(prefix="dodona-replays-") as beside, concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        finals = pool.map(lambda check: ended(check, files, node, pathlib.Path(tempfile.mkdtemp(dir=beside))), checks)
        for check, final in zip(checks, finals):
            found = wrong(check, final, rows)
            right += not found
            print(f"{'WRONG' if found else 'right'}  {check['name']}", *found, sep="\n       ", flush=True)
    print(f"{right} of {len(checks)} checks ended as they have to")
    return 0 if right == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
