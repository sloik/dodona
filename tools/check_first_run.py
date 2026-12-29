"""Do what the pages say that lead a reader through a project of their own, and compare what is printed with what each page shows.
Stage-0 helper (decision 0023).

    python tools/check_first_run.py               # the pages in PAGES and dodona as they are committed
    python tools/check_first_run.py --page FILE   # another page, with dodona as it is committed

Each page has a folder of its own, which starts as the reader's does: it holds a clone of dodona, in `dodona`, and nothing else. A page
is read strictly, so that no command on it is left out without a word:

- ```console: a line that starts with `$ ` is a command, and the lines under it are what it prints, all of it. Where none
  are shown, it must print nothing. It must exit with 0. A report is the exception: its first line is `project STATUS`,
  and it must exit with 0 for `passed`, 1 for `failed` and 2 for the rest. A run's folder is named after its exact files and
  tools, so it has another name on every machine: the page shows r1-…, and the file named in it must be there. The version of
  Node differs too, so the page shows `the tools node …` where `use.py site` prints it.
- ```diff: the change is made as `git apply` makes it.
- ```js NAME, ```json NAME and ```markdown NAME: the new file NAME is written.
- ```text NAME: the file NAME holds these lines and no others. A run's folder in it is the first such one that the last command named.
- ```text and ```toml are shown and not followed. No line of a ```text or ```toml block may start with `$ `.

Any other block is refused, and so are HTML, a quote and a line indented like code, which could hide a command from a
reader or from this check. Not seen here: a command inside a sentence, and one in a ```text or ```toml block that does
not start with `$ `.

`cd`, `mkdir` and `cp -r` are done by this check itself, `python3` is the Python it runs on, and everything else is
started without a shell. So a command that needs one is refused, and the page means the same on every system. What a
shell of the reader's makes of those three is not shown here. The clone
and the commits need a git identity, which is set here; every other setting of git stays as this machine has it.

It exits with 0 if all of it is as the pages say, 1 if not, and 2 if it could not start.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGES = ("docs/first-run.md", "docs/replaying-a-model.md")
SHOWN_ONLY = {"text", "toml"}
NEW_FILE = re.compile(r"(?:js|json|markdown) ((?:[\w-][\w.-]*/)*[\w-][\w.-]*)")  # no part starts with a dot, so none leads out
SHOWN_FILE = re.compile(r"text ((?:[\w-][\w.…-]*/)*[\w-][\w.-]*)")
NEEDS_A_SHELL = re.compile(r"[|&;<>$`*?~\\]")
SECONDS = 600  # the longest one command may take
RUN_FOLDER = re.compile(r"\b(r[1-9][0-9]*-)[0-9a-f]{16}(?=/)")
NODE_HERE = re.compile(r"(?<=, the tools node )[0-9]+(?:\.[0-9]+)+(?=,| and )")
SETTINGS = {"GIT_AUTHOR_NAME": "a reader", "GIT_AUTHOR_EMAIL": "reader@example.org", "GIT_COMMITTER_NAME": "a reader", "GIT_COMMITTER_EMAIL": "reader@example.org",
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "false",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_ROOT_USER_ACTION": "ignore"}  # a newer pip would be announced below a command that shows nothing


class Differs(Exception):
    """The page says something that is not so, or that this check cannot follow."""


def blocks(text: str) -> list[tuple[int, str, list[str]]]:
    """The fenced blocks of a page, in order: the line each starts at, what it is, and its lines."""
    found, inside = [], None
    for number, line in enumerate(text.splitlines(), 1):
        if inside is not None:
            if line == "```":
                found.append(inside)
                inside = None
            elif re.match(r"\s*(?:```|~~~)", line):
                raise Differs(f"line {number}: a fence inside a block")
            else:
                inside[2].append(line)
        elif re.search("```|~~~", line):
            if not re.fullmatch(r"```[a-z]+( [\w./…-]+)?", line):
                raise Differs(f"line {number}: a fence this check does not know: {line!r}")
            inside = (number, line[3:], [])
        elif re.search("<[/?!a-zA-Z]", line):
            raise Differs(f"line {number}: HTML could hide what follows")
        elif re.match(r"\s*\$ ", line):
            raise Differs(f"line {number}: a command outside a console block")
        elif re.match(r" {0,3}>|    |\t", line):
            raise Differs(f"line {number}: a quote or an indented line could hold a block of its own")
    if inside is not None:
        raise Differs(f"line {inside[0]}: a block without an end")
    return found


def commands(number: int, lines: list[str]) -> list[tuple[int, str, list[str]]]:
    """The commands of a console block: the line each is on, the command, and what is shown under it."""
    told: list[tuple[int, str, list[str]]] = []
    for at, line in enumerate(lines, number + 1):
        if line.startswith("$ "):
            told.append((at, line[2:], []))
        elif not told:
            raise Differs(f"line {at}: a console block must start with a command")
        else:
            told[-1][2].append(line)
    if not told:
        raise Differs(f"line {number}: a console block without a command")
    return told


def started(words: list[str], folder: pathlib.Path, given: str = "") -> tuple[str, int]:
    """What a command prints, on either stream, and how it ends. Bytes go in and out, since text would get other line ends on Windows."""
    program = sys.executable if words[0] == "python3" else shutil.which(words[0])
    if program is None:
        raise OSError(f"{words[0]} is not on this machine")
    done = subprocess.run([program, *words[1:]], cwd=folder, env=os.environ | SETTINGS, input=given.encode("utf-8"), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=SECONDS)
    return done.stdout.decode("utf-8", "replace"), done.returncode


def done_here(words: list[str], folder: pathlib.Path) -> pathlib.Path | None:
    """Do `cd`, `mkdir` or `cp -r` and give the folder to go on in, or None if it is another command."""
    match words:
        case ["cd", where] if (folder / where).is_dir():
            return (folder / where).resolve()
        case ["mkdir", new]:
            (folder / new).mkdir()
        case ["cp", "-r", source, target]:
            copied = folder / target
            shutil.copytree(folder / source, copied / pathlib.Path(source).name if copied.is_dir() else copied)
        case ["cd" | "mkdir" | "cp", *_]:
            raise Differs("it cannot be done as it stands")
        case _:
            return None
    return folder


def settled(said: str) -> str:
    """What was printed, with `…` for what differs from machine to machine: the page shows it like that."""
    return NODE_HERE.sub("…", RUN_FOLDER.sub(r"\1…", said))


def follow(text: str, folder: pathlib.Path, say=print) -> int:
    """Do all a page says, starting in `folder`. Gives the number of commands done, or raises Differs at the first thing that is not so."""
    count, captured = 0, []  # and what the last command printed names, for a block that shows such a file
    for number, kind, lines in blocks(text):
        holds = SHOWN_FILE.fullmatch(kind)
        if (kind in SHOWN_ONLY or holds) and any(line.startswith("$ ") for line in lines):
            raise Differs(f"line {number}: a command in a block that is only shown")
        if kind in SHOWN_ONLY:
            continue
        if holds:
            name = next((name for name in captured if settled(name) == holds[1]), holds[1])
            try:
                there = (folder / name).read_text(encoding="utf-8").splitlines()
            except (OSError, ValueError) as err:
                raise Differs(f"line {number}: {holds[1]} cannot be read: {err}") from err
            if there != lines:
                raise Differs(f"line {number}: {holds[1]} holds something else:\n" + "\n".join(f"  | {line}" for line in there))
        elif kind == "diff":
            said, ended = started(["git", "apply", "-"], folder, "\n".join(lines) + "\n")
            if ended != 0:
                raise Differs(f"line {number}: the change cannot be made: {said.strip()}")
        elif new := NEW_FILE.fullmatch(kind):
            try:
                with (folder / new[1]).open("x", encoding="utf-8", newline="\n") as file:
                    file.write("\n".join(lines) + "\n")
            except OSError as err:
                raise Differs(f"line {number}: {new[1]} cannot be made: {err}") from err
        elif kind == "console":
            for at, command, shown in commands(number, lines):
                if NEEDS_A_SHELL.search(command):
                    raise Differs(f"line {at}: `{command}` needs a shell")
                words, printed, ended, captured = shlex.split(command), [], 0, []
                try:
                    now = done_here(words, folder)
                except (OSError, shutil.Error, Differs) as err:
                    raise Differs(f"line {at}: `{command}`: {err}") from err
                if now is None:
                    said, ended = started(words, folder)
                    captured = re.findall(r"out/pinned-runs/\S+", said)
                    if lost := [name for name in captured if not (folder / name).is_file()]:
                        raise Differs(f"line {at}: `{command}` names {lost[0]}, and there is no such file")
                    printed = settled(said).splitlines()
                folder, count = now or folder, count + 1
                report = re.fullmatch(r"project (\S+)", shown[0]) if shown else None
                wanted = {"passed": 0, "failed": 1}.get(report[1], 2) if report else 0
                if (printed, ended) != (shown, wanted):
                    raise Differs(f"line {at}: `{command}`\nthe page shows, with exit status {wanted}:\n" + "\n".join(f"  | {line}" for line in shown)
                                  + f"\nit printed, with exit status {ended}:\n" + "\n".join(f"  | {line}" for line in printed))
                say(f"line {at}: as the page says: {command}")
        else:
            raise Differs(f"line {number}: a block this check does not know: {kind!r}")
    if not count:
        raise Differs("the page has no command, so nothing was checked")
    return count


def followed(name: str, page: pathlib.Path | None = None) -> int:
    """Follow one page, the committed one if no file is given: 0 if all of it is so, 1 if not, 2 if it could not start."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
        folder = pathlib.Path(made).resolve()
        try:
            said, ended = started(["git", "clone", "-q", str(ROOT), "dodona"], folder)
            if ended != 0:
                raise OSError(f"dodona could not be cloned: {said.strip()}")
            count = follow((page or folder / "dodona" / name).read_text(encoding="utf-8"), folder)
            left, ended = started(["git", "status", "--porcelain", "--ignored"], folder / "dodona")
            if (left, ended) != ("", 0):
                raise Differs(f"dodona's own folder is not as it was cloned any more:\n{left}")
        except Differs as err:
            print(f"DIFFERS {name}: {err}")
            return 1
        except (OSError, subprocess.TimeoutExpired) as err:
            print(f"COULD NOT RUN {name}: {err}")
            return 2
    print(f"{name}: {count} commands did what the page says")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=" ".join(__doc__.splitlines()[:2]))
    ap.add_argument("--page", type=pathlib.Path, help="follow this page instead of the committed ones")
    args = ap.parse_args()
    if args.page:
        return followed(str(args.page), args.page)
    return max([followed(name) for name in PAGES])  # all of them, also after one that is wrong


if __name__ == "__main__":
    sys.exit(main())
