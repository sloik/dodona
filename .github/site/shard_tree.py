"""The tree a planted-defect shard runs in, and one digest for all that went into it (decision 0067).

    python .github/site/shard_tree.py build DIRECTORY [--record FILE] [--checkout FOLDER]
    python .github/site/shard_tree.py log RECORD CATCHES FILE
    python .github/site/shard_tree.py compare JUDGED OUTCOMES KERNEL COUNT [--checkout FOLDER]

`build` copies the files that shard-inputs.json lists, as they are in the commit checked out, into a new directory, and
writes FILE: the commit, the digest of the files written, what this machine runs them with, and `inputs`, one digest of the
last two. A listed directory stands for every tracked file under it. The shard then runs in DIRECTORY with the checkout
removed, so a file nobody listed is missing there and cannot change a result unnoticed. Before that, this script runs, and it
imports canonical.py. In the checkout another file could stand in for either, or for a module of Python's. So a shard copies the
two out of the commit into a folder of their own, starts this one there, and names the checkout with --checkout.

The job that looks for a run to cite and the two summaries do the same, and then start every script in DIRECTORY. The summaries
measure no machine, so they ask for no record.

`log` writes a shard's log: the commit and `inputs` from RECORD, then the named catches.

`compare` reads JUDGED, what every judge reported for the unchanged kernel in a full checkout, and the same from each of
COUNT shards in OUTCOMES. A shard that was run again has an outcome for each attempt, and the last one counts. It fails
unless all are the same and every shard ran the files of this commit. A judge that skips a case because a file is absent
would otherwise pass quietly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import canonical  # noqa: E402

LIST = ".github/site/shard-inputs.json"
# Asked in the tree, where a file of the kernel's could choose another toolchain.
VERSIONS = {"cargo": ["cargo", "--version"], "node": ["node", "--version"], "python": [sys.executable, "--version"],
            "rustc": ["rustc", "--version", "--verbose"]}
IMAGE = ("ImageOS", "ImageVersion")


class Refused(Exception):
    """The tree, its record or a report is not what a shard may rest on."""


def git(root: pathlib.Path, *words: str) -> bytes:
    return subprocess.run(["git", *words], cwd=root, check=True, capture_output=True).stdout


def sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def tracked(root: pathlib.Path, commit: str = "HEAD") -> dict[str, tuple[str, str]]:
    """Every tracked file of a commit: its mode and its object."""
    found = {}
    for entry in git(root, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0")[:-1]:
        head, path = entry.split(b"\t", 1)
        mode, _, name = head.decode("ascii").split(" ")
        found[path.decode("utf-8", "surrogateescape")] = (mode, name)  # git takes any bytes for a name, and most files aren't listed
    return found


def listed(root: pathlib.Path, commit: str = "HEAD", here: dict[str, tuple[str, str]] | None = None) -> list[str]:
    """The files to copy, in order. An entry that names nothing is refused: it would say more than the tree holds."""
    here = here or tracked(root, commit)
    if LIST not in here:
        raise Refused(f"{LIST} is not tracked")
    said = json.loads(git(root, "cat-file", "blob", here[LIST][1]).decode("utf-8"))
    if not isinstance(said, dict) or set(said) != {"directories", "files"} or not all(isinstance(each, str) for part in said.values() for each in part):
        raise Refused(f"{LIST} needs exactly the lists `directories` and `files`")
    chosen: list[str] = []
    for folder in said["directories"]:
        under = [path for path in here if path.startswith(folder.rstrip("/") + "/")]
        if not under:
            raise Refused(f"{LIST} names the directory {folder}, which holds no tracked file")
        chosen += under
    for path in said["files"]:
        if path not in here:
            raise Refused(f"{LIST} names {path}, which is not a tracked file")
        chosen.append(path)
    if len(set(chosen)) != len(chosen):
        raise Refused(f"{LIST} names a file twice")
    for path in chosen:
        if here[path][0] not in ("100644", "100755"):
            raise Refused(f"{path} is a link or a submodule, which would reach outside the tree")
    return sorted(chosen)


def contents(root: pathlib.Path, commit: str = "HEAD") -> list[tuple[str, str, bytes]]:
    """Every listed file: its path, its mode and its bytes in the commit."""
    here, wanted = tracked(root, commit), listed(root, commit)
    said = subprocess.run(["git", "cat-file", "--batch"], cwd=root, check=True, capture_output=True,
                          input="".join(f"{here[path][1]}\n" for path in wanted).encode("ascii")).stdout
    found, at = [], 0
    for path in wanted:
        end = said.index(b"\n", at)
        name, kind, size = said[at:end].decode("ascii").split(" ")
        if (name, kind) != (here[path][1], "blob"):
            raise Refused(f"{path} could not be read from the commit")
        at = end + 1 + int(size) + 1
        found.append((path, here[path][0], said[end + 1:at - 1]))
    return found


def digest(entries: list[list[str]]) -> str:
    """One digest for the files of a tree: the path, mode and content of each, in the order of their paths."""
    return canonical.identity(sorted(entries))


def of_commit(root: pathlib.Path, commit: str = "HEAD") -> str:
    """The digest the listed files have in a commit."""
    return digest([[path, mode, hashlib.sha256(data).hexdigest()] for path, mode, data in contents(root, commit)])


def objects(root: pathlib.Path, commit: str, under: str = "") -> str | None:
    """What tells two commits with the same listed files from others, without reading the files. None when there is no list.

    With `under`, only the listed files in that folder count."""
    here = tracked(root, commit)
    return canonical.identity([[path, *here[path]] for path in listed(root, commit, here) if path.startswith(under)]) if LIST in here else None


def of_tree(tree: pathlib.Path) -> str:
    """The digest of every file in a directory, as it is on the disk."""
    entries = []
    for path in sorted(tree.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise Refused(f"{path.relative_to(tree).as_posix()} is not a plain file")
        if path.is_file():
            entries.append([path.relative_to(tree).as_posix(), "100755" if path.stat().st_mode & 0o100 else "100644",
                            hashlib.sha256(path.read_bytes()).hexdigest()])
    return digest(entries)


def copy(root: pathlib.Path, to: pathlib.Path) -> None:
    """Write the listed files to a new directory, byte for byte as committed."""
    files = contents(root)
    to.mkdir(parents=True)
    for path, mode, data in files:
        target = to / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(int(mode[-3:], 8))


def toolchain(tree: pathlib.Path) -> dict[str, str]:
    """What runs the shards here. A part that cannot be read is refused, because two unknown machines are not the same one."""
    said = {name: os.environ.get(name, "") for name in IMAGE}
    if not all(said.values()):
        raise Refused(f"the runner does not say its {' and '.join(name for name in IMAGE if not said[name])}")
    for name, command in VERSIONS.items():
        try:
            said[name] = subprocess.run(command, cwd=tree, check=True, capture_output=True, text=True, timeout=60).stdout.strip()
        except (OSError, subprocess.SubprocessError) as err:
            raise Refused(f"the version of {name} cannot be read: {type(err).__name__}") from err
    return said


def inputs(files: str, machine: dict[str, str]) -> str:
    return canonical.identity({"files": files, "toolchain": machine})


def build(root: pathlib.Path, to: pathlib.Path, measured: bool = True) -> dict:
    if to.resolve().is_relative_to(root.resolve()):
        raise Refused("the tree would lie inside the checkout, which is removed")
    copy(root, to)
    files = of_tree(to)
    if files != of_commit(root):
        raise Refused("the files written are not the files of the commit")
    said = {"commit": git(root, "rev-parse", "HEAD").decode("ascii").strip(), "files": files}
    if measured:
        said |= {"toolchain": (machine := toolchain(to)), "inputs": inputs(files, machine)}
    return said


def log(record: dict, catches: str) -> str:
    return f"source {record['commit']}\ninputs {record['inputs']}\n{catches}"


def load(path: pathlib.Path) -> dict:
    said = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(said, dict) or not said:
        raise Refused(f"{path.name} says nothing")
    return said


def compare(root: pathlib.Path, judged: pathlib.Path, outcomes: pathlib.Path, kernel: str, count: int) -> dict:
    expected, files = load(judged), of_commit(root)
    commit = git(root, "rev-parse", "HEAD").decode("ascii").strip()
    last: dict[int, int] = {}
    for path in outcomes.iterdir():
        named = re.fullmatch(rf"shard-outcome-{re.escape(kernel)}-(0|[1-9][0-9]*)-([1-9][0-9]*)", path.name)
        if named is None:
            raise Refused(f"{path.name} is not a shard's outcome")
        last[int(named[1])] = max(last.get(int(named[1]), 0), int(named[2]))
    if count < 1 or set(last) != set(range(count)):
        raise Refused("the outcomes are not of every shard and no other")
    machines = set()
    for name in (f"shard-outcome-{kernel}-{index}-{last[index]}" for index in range(count)):
        record, seen = load(outcomes / name / "inputs.json"), load(outcomes / name / "judged.json")
        if record["commit"] != commit or record["files"] != files:
            raise Refused(f"{name} did not run the listed files of this commit")
        if record["inputs"] != inputs(record["files"], record["toolchain"]):
            raise Refused(f"{name} gives a digest that is not of its files and its toolchain")
        differ = sorted(judge for judge in set(seen) | set(expected) if seen.get(judge) != expected.get(judge))
        if differ:
            raise Refused(f"{name}: {', '.join(differ)} reported something else in the declared tree than in the full checkout")
        machines.add(record["inputs"])
    return {"kernel": kernel, "judges": len(expected), "shards": count, "inputs": machines.pop() if len(machines) == 1 else None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    making = commands.add_parser("build")
    making.add_argument("directory", type=pathlib.Path)
    making.add_argument("--record", type=pathlib.Path, help="measure this machine too, and write the digests here")
    making.add_argument("--checkout", type=pathlib.Path, default=ROOT, help="the checkout to copy from, when this script runs outside it")
    logging = commands.add_parser("log")
    for name in ("shard_record", "catches", "file"):
        logging.add_argument(name, type=pathlib.Path)
    comparing = commands.add_parser("compare")
    comparing.add_argument("judged", type=pathlib.Path)
    comparing.add_argument("outcomes", type=pathlib.Path)
    comparing.add_argument("kernel", help="rust or javascript, as in the names of the outcomes")
    comparing.add_argument("count", type=int)
    comparing.add_argument("--checkout", type=pathlib.Path, default=ROOT, help="the checkout whose commit the shards ran, when this script runs outside it")
    args = parser.parse_args()
    try:
        if args.command == "build":
            said = build(args.checkout, args.directory, measured=args.record is not None)
            if args.record is not None:
                args.record.write_text(json.dumps(said, indent=2) + "\n", encoding="utf-8")
        elif args.command == "log":
            record = load(args.shard_record)
            args.file.write_text(log(record, args.catches.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
            said = {"inputs": record["inputs"]}
        else:
            said = compare(args.checkout, args.judged, args.outcomes, args.kernel, args.count)
    except (Refused, OSError, ValueError, KeyError, subprocess.CalledProcessError) as err:
        print(f"shard_tree: {type(err).__name__}: {err}", file=sys.stderr)
        return 1
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    sys.exit(main())
