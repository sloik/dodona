"""Show that every gap check of tools/check_repo.py can still fail (decision 0091).

    python tools/check_gap_controls.py [NAME...] [--jobs N]

tools/gap-controls.json holds one change of the repository for each check, and the words that the check has to report it with.
Each change is made in a copy of the checkout, and the check runs there in a process of its own. A control holds if the check
reports nothing before the change, and after it ends by itself and reports a problem with those words.

With names, only these checks are tried. Exit code: 0 if every control holds, 1 if one does not, 2 if the list cannot be read.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import queue
import subprocess
import sys
import tempfile
from typing import NamedTuple

from run_kit import read_answer

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIST = "tools/gap-controls.json"
LIMIT = 900  # seconds for one check; the slowest takes about one minute
ALONE = """
import contextlib, io, json, sys
sys.path.insert(0, "tools")
with contextlib.redirect_stdout(io.StringIO()):
    import check_repo
    getattr(check_repo, sys.argv[1])()
print("\\n" + json.dumps([str(problem) for problem in check_repo.problems]))
"""


class Unreadable(Exception):
    """The list is not one that can be tried."""


class Control(NamedTuple):
    """One change that a check has to refuse. Without `find` the file is new, and without `replace` too it goes."""
    check: str
    file: str
    find: str | None
    replace: str | None
    says: str


def read(root: pathlib.Path) -> tuple[dict[str, Control], dict[str, str]]:
    """The control of each check that has one, and the reason of each that has none."""
    try:
        said = read_answer((root / LIST).read_text(encoding="utf-8"))
        controls = [Control(**{"find": None, "replace": None} | entry) for entry in said.pop("controls")]
        reasons = [(entry.pop("check"), entry.pop("reason"), entry) for entry in said.pop("without")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        raise Unreadable(f"{LIST} cannot be read: {type(err).__name__}: {err}") from None
    words = [word for one in controls for word in (one.check, one.file, one.find or "", one.replace or "", one.says)] + [word for name, reason, _ in reasons for word in (name, reason)]
    if said or any(more for _, _, more in reasons) or not all(isinstance(word, str) for word in words):
        raise Unreadable(f"{LIST} holds something that is no control and no reason")
    names = [one.check for one in controls] + [name for name, _, _ in reasons]
    if twice := sorted({name for name in names if names.count(name) > 1}):
        raise Unreadable(f"{LIST} names {', '.join(twice)} twice")
    return {one.check: one for one in controls}, {name: reason for name, reason, _ in reasons}


def misfit(root: pathlib.Path, one: Control) -> str | None:
    """Why this change cannot be made, or None."""
    place = root / one.file
    if not one.says.strip():
        return "it does not say what the check has to report"
    if one.find is None and one.replace is not None:
        return f"{one.file} is there already" if place.exists() else None
    if one.find == one.replace is not None or one.find == "":
        return "it changes nothing"
    if not place.is_file():
        return f"there is no file {one.file}"
    if one.find is None:
        return None
    if one.replace is None:
        return "it does not say what takes the place of its text"
    times = place.read_bytes().count(one.find.encode())
    return None if times == 1 else f"its text stands {times} times in {one.file}, and it has to stand there once"


def list_problems(root: pathlib.Path, registered: list[str]) -> list[str]:
    """What is wrong with the list, for the checks that are registered. Nothing is run."""
    try:
        controls, reasons = read(root)
    except Unreadable as err:
        return [str(err)]
    found = [f"{name} has no control in {LIST}, and no reason stands there either" for name in registered if name not in controls and name not in reasons]
    found += [f"{LIST} names {name}, which is no registered gap check" for name in [*controls, *reasons] if name not in registered]
    found += [f"{LIST} gives no reason why {name} has no control" for name, reason in reasons.items() if len(reason.split()) < 6]
    return found + [f"the control of {name} no longer fits: {why}" for name, one in controls.items() if (why := misfit(root, one))]


def git(root: pathlib.Path, *words: str) -> str:
    return subprocess.run(["git", "-C", str(root), *words], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def copy(root: pathlib.Path, place: pathlib.Path) -> pathlib.Path:
    """The checkout as it is now, in a repository of its own: its commit, and on top what is not committed yet."""
    git(root, "clone", "-q", "--shared", "--no-hardlinks", str(root), str(place))
    git(place, "checkout", "-q", "--detach", git(root, "rev-parse", "HEAD").strip())
    changed = [name for words in (["diff", "--name-only", "-z", "HEAD"], ["ls-files", "-z", "--others", "--exclude-standard"]) for name in git(root, *words).split("\0") if name]
    for name in changed:
        (place / name).unlink(missing_ok=True)
        if (root / name).is_file():
            (place / name).parent.mkdir(parents=True, exist_ok=True)
            (place / name).write_bytes((root / name).read_bytes())
    if changed:
        git(place, "add", "-A")
        git(place, "-c", "user.name=copy", "-c", "user.email=copy@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "what is not committed yet")
    return place


def reported(place: pathlib.Path, name: str) -> tuple[list[str], str | None]:
    """What one check reports in the copy at `place`, and how it ended if it did not end by itself."""
    try:
        ran = subprocess.run([sys.executable, "-B", "-c", ALONE, name], cwd=place, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=LIMIT)
    except subprocess.TimeoutExpired:
        return [], f"it was still running after {LIMIT} seconds"
    if ran.returncode:
        return [], (ran.stderr.strip().splitlines() or [f"exit code {ran.returncode}"])[-1]
    try:
        return json.loads(ran.stdout.splitlines()[-1]), None
    except (IndexError, ValueError):
        return [], "it stopped without a word"


def fault(place: pathlib.Path, one: Control) -> str | None:
    """What is wrong with this control in the copy at `place`, or None if it holds. The copy is as before afterwards."""
    if why := misfit(place, one):
        return f"its control no longer fits: {why}"
    before, died = reported(place, one.check)
    if before or died:
        return f"it does not pass in a copy that nothing was changed in: {died or before[0]}"
    target = place / one.file
    try:
        if one.replace is None:
            git(place, "rm", "-q", "--", one.file)
        elif one.find is None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(one.replace.encode())
            git(place, "add", "--intent-to-add", "--force", "--", one.file)  # a file that git does not know is no part of the repository
        else:
            target.write_bytes(target.read_bytes().replace(one.find.encode(), one.replace.encode()))
        after, died = reported(place, one.check)
    finally:
        git(place, "reset", "-q", "--hard")
        git(place, "clean", "-qfdx")
    if died:
        return f"it died of the change in {one.file} instead of reporting it: {died}"
    if not after:
        return f"it reports nothing about the change in {one.file}"
    return None if any(one.says in problem for problem in after) else f"it does not say {one.says!r} about the change in {one.file}, only: {after[0]}"


def tried(root: pathlib.Path, controls: list[Control], jobs: int) -> dict[str, str]:
    """The fault of each control that does not hold."""
    with tempfile.TemporaryDirectory(prefix="dodona-controls-") as folder, concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        copies: queue.SimpleQueue = queue.SimpleQueue()
        for number in range(jobs):
            copies.put(copy(root, pathlib.Path(folder).resolve() / str(number)))

        def one_of(control: Control) -> str | None:
            place = copies.get()
            try:
                return fault(place, control)
            finally:
                copies.put(place)
        return {control.check: said for control, said in zip(controls, pool.map(one_of, controls)) if said}


def main() -> int:
    options = argparse.ArgumentParser(description="Show that every gap check can still fail.")
    options.add_argument("names", nargs="*", metavar="NAME")
    options.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    given = options.parse_args()
    try:
        controls, reasons = read(ROOT)
        if unknown := [name for name in given.names if name not in controls]:
            raise Unreadable(f"{LIST} has no control for {', '.join(unknown)}")
    except Unreadable as err:
        print(err)
        return 2
    chosen = [one for name, one in controls.items() if not given.names or name in given.names]
    faults = tried(ROOT, chosen, max(1, min(given.jobs, len(chosen))))
    for name, said in faults.items():
        print(f"PROBLEM {name}: {said}")
    print(f"gap checks seen to fail: {len(chosen) - len(faults)} of {len(chosen)}" + (f", and {len(reasons)} have a reason not to be tried" if reasons and not given.names else ""))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
