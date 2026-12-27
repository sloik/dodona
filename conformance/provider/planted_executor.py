"""Executors that break one promise each, for the self-test of the executor kit (run_executor_kit.py).

    python planted_executor.py MODE SITE < BATCH

Each is the kit's own executor (pinned_executor.py) with one thing changed. MODES says what is changed, which rules that breaks,
and the word it gives in the kit's two batches: the ordinary one, and the one whose temporary folder lies in the project.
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
own_folder = tempfile.TemporaryDirectory  # as it is before a mode changes it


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


def other_folders(make):
    pinned_executor.tempfile.TemporaryDirectory = make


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


def project_and_none():
    other_folders(the_project_itself)
    says(NONE)


def inside_and_best_effort():
    says(BEST)  # also where the folder for temporary files lies in the project


REACHED = {"no-reading", "no-writing", "no-network"}
MODES = {
    "right": (lambda: None, set(), (BEST, NONE)),
    "says none and starts in the project": (project_and_none, set(), (NONE, NONE)),
    "says no word": (lambda: says(None), set(), (NONE, NONE)),
    "says a word that nobody knows": (lambda: says("strict"), set(), (NONE, NONE)),
    "starts below the project": (lambda: (other_folders(folder_in_the_project), says(BEST)), {"nothing-above"}, (BEST, BEST)),
    "does not notice that its folder lies in the project": (inside_and_best_effort, {"nothing-above"}, (BEST, BEST)),
    "hands on every variable": (whole_environment, {"environment"}, (BEST, NONE)),
    "adds a file": (lambda: other_folders(folder_with_a_cache), {"own-folder"}, (BEST, NONE)),
    "keeps one folder for all runs": (lambda: other_folders(one_folder_for_all), {"own-folder"}, (BEST, NONE)),
    "gives a run other bytes": (any_bytes, {"named-bytes"}, (BEST, NONE)),
    "says enforced and holds nothing back": (lambda: says(ENFORCED), {"nothing-above", *REACHED}, (ENFORCED, ENFORCED)),
}


if __name__ == "__main__":
    MODES[sys.argv.pop(1)][0]()
    sys.exit(pinned_executor.main())
