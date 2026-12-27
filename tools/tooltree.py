"""The digest of a tool tree: the reference for protocol/tool-tree-digest.md. Stage-0 helper (decision 0023).

    python tools/tooltree.py DIRECTORY      # print the listing and digest of a tree on disk
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import pathlib
import posixpath
import re
import stat
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import pathcheck  # noqa: E402


FOLLOWED = 64  # links on one way: no system follows more, so a longer way, or a ring, leads nowhere
DRIVE = re.compile("[A-Za-z]:(?!:)")  # Windows: C:/lib, and C:lib in the folder in use there. B::Deparse is a name


class Unusable(Exception):
    """The tree has no digest. The reason is a stable code, and `at` the path in the tree that it is about, if it is about one."""

    def __init__(self, reason: str, at: str | None = None):
        super().__init__(reason)
        self.at = at

    @property
    def told(self) -> str:
        """The reason and the path, in ASCII: a name that is no text can stand in no message."""
        return str(self) if self.at is None else f"{self} at {self.at!a}"


def outside(path: str, target: str) -> bool:
    """Whether the text of the link at `path` leads out of the tree, on any platform."""
    landed = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
    return target.startswith("/") or DRIVE.match(target) is not None or "\\" in target or landed == ".." or landed.startswith("../")


# The kinds of disk there are, by what they take for one name. Upper and lower case may make two names or not, and so may a letter with its
# accent together and apart: only the same text is one name, or the accent doesn't matter, or case doesn't, or neither does.
DISKS = (str, lambda path: unicodedata.normalize("NFC", path), str.casefold, pathcheck.fold)


class Links(dict):
    """The text of each link of a tree, by its path."""

    def __init__(self, items: list[dict]):
        super().__init__((item["path"], item["target"]) for item in items if item["kind"] == "link")
        self.found = []  # on each kind of disk. If two links have one name for a disk, they aren't on that disk
        for name in DISKS:
            times = collections.Counter(map(name, self))
            self.found.append((name, {name(path): target for path, target in self.items() if times[name(path)] == 1}))


def leads_out(path: str, links: Links) -> bool:
    """Whether the link at `path` leads out of the tree when it is followed, through every other link on the way, on any kind of disk."""
    return any(leaves(path, links[path], name, found) for name, found in links.found)


def leaves(path: str, target: str, name, found: dict[str, str]) -> bool:
    at, ahead, followed = path.split("/")[:-1], target.split("/")[::-1], 1
    while ahead:
        part = ahead.pop()
        if part == "..":
            if not at:
                return True
            at.pop()
        elif part not in ("", "."):
            at.append(part)
            if (onward := found.get(name("/".join(at)))) is not None:
                if followed == FOLLOWED:
                    return False
                followed += 1
                at.pop()
                ahead += onward.split("/")[::-1]
    return False


def digest(items: list[dict]) -> str:
    """The digest of a listing, or Unusable."""
    if not items:
        raise Unusable("empty")
    paths = [item["path"] for item in items]
    for path in paths:
        if pathcheck.check(path.encode("utf-8", errors="surrogatepass"), in_a_tool=True) is not None:
            raise Unusable("bad-path", path)
    for path, times in collections.Counter(paths).items():
        if times > 1:
            raise Unusable("colliding-paths", path)
    for item in items:
        if item["kind"] not in ("file", "program", "link"):
            raise Unusable("not-a-file-or-link", item["path"])
        if item["kind"] == "link" and item["target"] != item["target"].encode("utf-8", errors="ignore").decode("utf-8"):
            raise Unusable("link-not-utf8", item["path"])
        if item["kind"] == "link" and outside(item["path"], item["target"]):
            raise Unusable("link-leaves-the-tree", item["path"])
    links = Links(items)
    for path in links:
        if leads_out(path, links):
            raise Unusable("link-leaves-the-tree", path)
    order = {path: place for place, path in enumerate(canonical.sort_set(paths))}
    ordered = sorted(items, key=lambda item: order[item["path"]])
    return canonical.identity({"tree": 1, "items": ordered})


def listing(root: pathlib.Path) -> list[dict]:
    """Every file and link in the tree, or Unusable("unreadable") if any part of it could not be read.
    A listing that left out what it could not read would get a digest that looks right and is not."""
    def unreadable(err: OSError) -> None:
        raise Unusable("unreadable") from err

    if not os.path.isdir(root):
        return []  # no directory there at all: nothing was left out, and the empty listing is refused as before

    def is_link(path: str) -> bool:
        return stat.S_ISLNK(os.lstat(path).st_mode)  # as os.path.islink, but a failure is not taken for "no"

    items = []
    try:
        for folder, _, names in os.walk(root, followlinks=False, onerror=unreadable):
            for name in list(names) + [d for d in os.listdir(folder) if is_link(os.path.join(folder, d)) and d not in names]:
                full = pathlib.Path(folder, name)
                path = full.relative_to(root).as_posix()
                mode = full.lstat().st_mode
                if stat.S_ISLNK(mode):
                    items.append({"path": path, "kind": "link", "target": os.readlink(full)})
                elif stat.S_ISREG(mode):
                    items.append({"path": path, "kind": "program" if mode & stat.S_IXUSR else "file",
                                  "identity": "sha256:" + hashlib.sha256(full.read_bytes()).hexdigest()})
                else:
                    items.append({"path": path, "kind": "other"})
    except OSError as err:
        raise Unusable("unreadable") from err
    return items


if __name__ == "__main__":
    try:
        found = listing(pathlib.Path(sys.argv[1]))
        print(json.dumps({"digest": digest(found), "items": len(found)}))
    except Unusable as err:
        print(json.dumps({"refused": str(err)}))
        sys.exit(1)
