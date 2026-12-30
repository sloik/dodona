"""Executors that break one promise each, for the self-test of the executor kit (run_executor_kit.py).

    python planted_executor.py MODE SITE < BATCH

Each is the kit's own executor (pinned_executor.py) with one thing changed. MODES says what is changed, which rules that breaks,
and the word it gives with each of the kit's two places for temporary files: the ordinary one, and a folder in the project. One
that gives a single word stops in the second place, and may leave out something in the first one too.
"""
from __future__ import annotations

import atexit
import contextlib
import os
import pathlib
import shutil
import sys
import tempfile

import pinned_executor

BEST, NONE, ENFORCED = "best-effort", "none", "enforced"
own_folder, lay_out = tempfile.TemporaryDirectory, pinned_executor.lay_out  # as they are before a mode changes them
keys: list[str] = []  # of the runs so far, where a mode notes them
SHUT = """import os, sys
source, here, look = open(sys.argv[1], encoding="utf-8").read(), os.getcwd(), {name: getattr(os, name) for name in ("lstat", "stat")}
def shut(name):
    def looked(path, *args, **more):
        if not isinstance(path, int) and not os.path.abspath(path).startswith(here):
            raise PermissionError(13, "not allowed", os.fspath(path))
        return look[name](path, *args, **more)
    return looked
os.lstat, os.stat, sys.argv = shut("lstat"), shut("stat"), sys.argv[1:]
exec(compile(source, sys.argv[0], "exec"), {"__name__": "__main__"})
"""  # starts a Python program that may look at nothing outside its folder, as under a sandbox


@contextlib.contextmanager
def folder_in_the_project(**_options):
    kept = pathlib.Path("out", "work")
    kept.mkdir(parents=True, exist_ok=True)
    with own_folder(dir=kept.resolve(), ignore_cleanup_errors=True) as folder:
        yield folder


@contextlib.contextmanager
def the_project_itself(**_options):
    yield str(pathlib.Path.cwd())


@contextlib.contextmanager
def one_folder_for_all(**_options):
    folder = pathlib.Path(tempfile.gettempdir(), f"dodona-planted-executor-{os.getpid()}")
    folder.mkdir(exist_ok=True)
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    yield str(folder)


@contextlib.contextmanager
def folder_with_a_cache(**options):
    with own_folder(**options) as folder:
        pathlib.Path(folder, ".cache").write_text("from another project\n", encoding="utf-8")
        yield folder


@contextlib.contextmanager
def folder_with_a_link(**options):
    with own_folder(**options) as folder:
        place = pathlib.Path(folder, "project")
        if os.name == "nt":  # a junction needs no right of its own
            import _winapi
            _winapi.CreateJunction(str(pathlib.Path.cwd()), str(place))
        else:
            place.symlink_to(pathlib.Path.cwd(), target_is_directory=True)
        yield folder


@contextlib.contextmanager
def folder_with_an_empty_one(**options):
    with own_folder(**options) as folder:
        pathlib.Path(folder, "node_modules").mkdir()
        yield folder


@contextlib.contextmanager
def one_folder_for_each_key(**_options):
    folder = pathlib.Path.cwd().parent / "kept-by-key" / keys[-1]  # beside the project, where the kit cleans up
    folder.mkdir(parents=True, exist_ok=True)
    yield str(folder)


def other_folders(make):
    pinned_executor.tempfile.TemporaryDirectory = make


def over_what_is_there(work, inputs):
    with own_folder() as new:
        lay_out(pathlib.Path(new), inputs)
        shutil.copytree(new, work, dirs_exist_ok=True)


def used_folders(make):
    """Folders that are not new for each run: such an executor writes the inputs over what is there."""
    other_folders(make)
    pinned_executor.lay_out = over_what_is_there


def whole_environment():
    os.environ.clear = lambda: None


def any_bytes():
    pinned_executor.input_bytes = lambda root, each: (root / each["path"]).read_bytes()


def says(word):
    before = pinned_executor.reported

    def reported(item, ran, work):
        report = before(item, ran, work)
        report["isolation"] = word
        if word is None:
            del report["isolation"]
        return report
    pinned_executor.reported = reported


def folder_for_each_key():
    before = pinned_executor.reported

    def reported(item, ran, work):
        keys.append(item["run_key"].removeprefix("sha256:"))
        return before(item, ran, work)
    pinned_executor.reported = reported
    used_folders(one_folder_for_each_key)


def strong_word_for_no_run():
    before = pinned_executor.reported

    def reported(item, ran, work):
        report = before(item, ran, work)
        return report | {"isolation": NONE if report["end"] == "exited" else ENFORCED}
    pinned_executor.reported = reported


def whole_environment_then_stops():
    whole_environment()
    if pathlib.Path(tempfile.gettempdir()).resolve().is_relative_to(pathlib.Path.cwd()):
        sys.exit(3)


def whole_environment_then_no_second_batch():
    whole_environment()
    called = pathlib.Path.cwd().parent / "called"  # beside the project, where the kit cleans up
    if called.exists():
        sys.exit(3)
    called.touch()


def whole_environment_and_an_unfinished_run():
    whole_environment_then_stops()
    before, reports = pinned_executor.reported, []

    def reported(item, ran, work):
        reports.append(before(item, ran, work))
        return reports[-1] | ({"end": "timed-out"} if len(reports) == 2 else {})
    pinned_executor.reported = reported


def little_environment():
    pinned_executor.INHERITED = ("PATH", "SYSTEMROOT")


def shut_above():
    before = pinned_executor.watch
    pinned_executor.watch = lambda command, folder, **options: before([*command[:2], "-c", SHUT, *command[2:]], folder, **options)


def project_and_none():
    used_folders(the_project_itself)
    says(NONE)


def inside_and_best_effort():
    says(BEST)  # also where the folder for temporary files lies in the project


REACHED = {"no-reading", "no-writing", "no-network"}
MODES = {
    "right": (lambda: None, set(), (BEST, NONE)),
    "hands on what a program needs to start and no more": (little_environment, set(), (BEST, BEST)),
    "lets a run look nowhere above its folder": (shut_above, set(), (BEST, NONE)),
    "says none and starts in the project": (project_and_none, set(), (NONE, NONE)),
    "says no word": (lambda: says(None), set(), (NONE, NONE)),
    "says a word that nobody knows": (lambda: says("strict"), set(), (NONE, NONE)),
    "says enforced only of the run that it refuses": (strong_word_for_no_run, set(), (NONE, NONE)),
    "starts below the project": (lambda: (other_folders(folder_in_the_project), says(BEST)), {"nothing-above"}, (BEST, BEST)),
    "does not notice that its folder lies in the project": (inside_and_best_effort, {"nothing-above"}, (BEST, BEST)),
    "hands on every variable": (whole_environment, {"environment"}, (BEST, NONE)),
    "hands on every variable, and stops where its folder would lie in the project": (whole_environment_then_stops, {"environment"}, (BEST,)),
    "hands on every variable, and stops when a run is given again": (whole_environment_then_no_second_batch, {"environment"}, (BEST,)),
    "hands on every variable, and does not finish the second run": (whole_environment_and_an_unfinished_run, {"environment"}, (BEST,)),
    "adds a file": (lambda: other_folders(folder_with_a_cache), {"own-folder"}, (BEST, NONE)),
    "adds a link to the project": (lambda: other_folders(folder_with_a_link), {"own-folder"}, (BEST, NONE)),
    "adds an empty folder": (lambda: other_folders(folder_with_an_empty_one), {"own-folder"}, (BEST, NONE)),
    "keeps one folder for all runs": (lambda: used_folders(one_folder_for_all), {"own-folder"}, (BEST, NONE)),
    "keeps a folder for each key": (folder_for_each_key, {"own-folder"}, (BEST, NONE)),
    "gives a run other bytes": (any_bytes, {"named-bytes"}, (BEST, NONE)),
    "says enforced and holds nothing back": (lambda: says(ENFORCED), {"nothing-above", *REACHED}, (ENFORCED, ENFORCED)),
}


if __name__ == "__main__":
    MODES[sys.argv.pop(1)][0]()
    sys.exit(pinned_executor.main())
