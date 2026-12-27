"""Which sessions did the work that an act judges, as the history names them (decision 0079).

A commit names the session that made it in a line of its message. Which lines do that is configuration,
records/sessions.toml, because each agent's harness writes its own. Who made a commit that names none is asked, and
answered in a file: a session, or `unknown`.

    {"0123...": "NAME", "4567...": "unknown", "others": "unknown"}

`others` answers for every commit the file doesn't name, and can only be `unknown`. The names are what the commits and
that file say. Nothing here shows that a name is true, or that the list is complete.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import tomllib
import typing

CONFIGURATION = "records/sessions.toml"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")
UNKNOWN, OTHERS = "unknown", "others"
NO_SESSION = frozenset({UNKNOWN, OTHERS, "not-recorded"})  # words that stand where a name is missing
LISTS = ("workers:", "reviewers:")  # what an entry writes before several names, so no name begins with one of them


class Unusable(ValueError):
    """The history, the configuration or the answers cannot say whose work it is."""


def is_name(value) -> bool:
    return isinstance(value, str) and NAME.fullmatch(value) is not None and value not in NO_SESSION and not value.startswith(LISTS)


def listed(field: str, begins: str = "workers:") -> list[str] | None:
    """The sessions that an act's field lists: `workers:` or `reviewers:`, then the names joined by `+`. None when it is no such list."""
    names = field.removeprefix(begins).split("+")
    return names if field.startswith(begins) and len(set(names)) == len(names) and all(map(is_name, names)) else None


def starts_of(text: str) -> list[str]:
    """What stands before a session's name on a line of a commit message, from the text of the configuration."""
    try:
        said = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise Unusable(f"{CONFIGURATION} cannot be read: {err}") from err
    names = said.get("names")
    if set(said) != {"names"} or not isinstance(names, list) or not names or not all(
            isinstance(each, dict) and set(each) == {"line", "before"} and all(isinstance(part, str) for part in each.values())
            and re.fullmatch(r"[A-Za-z][A-Za-z-]*", each["line"]) for each in names):
        raise Unusable(f"{CONFIGURATION} must list under `names` each label (`line`) and what stands between it and the name (`before`)")
    return [f"{each['line']}: {each['before']}" for each in names]


def named_in(message: str, starts: list[str]) -> list[str]:
    """The sessions that a commit message names, in its order."""
    found = [line[len(start):].strip() for line in message.split("\n") for start in starts if line.startswith(start)]
    return [name for name in dict.fromkeys(found) if is_name(name)]


class Work(typing.NamedTuple):
    """Who is known to have worked on some files, up to one commit."""

    sessions: tuple[str, ...]  # by the first commit that each made
    commits: tuple[str, ...]  # all that changed one of the files, oldest first
    unknown: tuple[str, ...]  # those of them whose maker nobody knows

    def field(self) -> str:
        """What an act says as its worker's session: the names, or nothing."""
        return "workers:" + "+".join(self.sessions) if self.sessions else ""


class Commit(typing.NamedTuple):
    ident: str
    title: str
    named: list[str]  # the sessions its message names
    changes: list[list[str]]  # what it changed itself: a status, the path before, and for a rename the path after


def _git(root: pathlib.Path, *command: str, env: dict | None = None) -> str:
    done = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", *command], capture_output=True, timeout=120, env=env)
    if done.returncode:
        raise Unusable(f"git {command[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8", "replace")


def commits(root: pathlib.Path, which: str, starts: list[str], env: dict | None = None) -> list[Commit]:
    """Every commit that `which` names (a commit, or A..B), newest first."""
    if _git(root, "rev-parse", "--is-shallow-repository", env=env).strip() != "false":
        raise Unusable("this checkout lacks a part of the history, so it cannot name the sessions that did the work")
    said = _git(root, "log", "--format=%H%x00%cs %s%x00%B%x00", "--end-of-options", which, env=env).split("\0")
    told = {ident.strip(): (title, named_in(message, starts)) for ident, title, message in zip(said[0::3], said[1::3], said[2::3])}
    # A merge counts only for what somebody changed while merging: git makes each one again and shows the rest.
    log = _git(root, "log", "--topo-order", "--full-history", "--remerge-diff", "--name-status", "-M", "--format=%x01%H", "--end-of-options", which,
               env=env)
    return [Commit(ident, *told[ident], [line.split("\t") for line in lines if line])
            for ident, *lines in (item.split("\n") for item in log.split("\x01")[1:])]


def unnamed(root: pathlib.Path, base: str, head: str, starts: list[str], env: dict | None = None) -> list[Commit]:
    """The commits that `head` adds to `base` that changed a file themselves and name no session. One that doesn't follow the
    commit that brought the configuration to `base` is older than the rule, and nobody is asked to write it again."""
    found = [commit for commit in commits(root, f"{base}..{head}", starts, env) if commit.changes and not commit.named]
    brought = _git(root, "log", "--diff-filter=A", "--format=%H", "--end-of-options", base, "--", CONFIGURATION, env=env).split()
    if found and not brought:
        raise Unusable(f"no commit in this history made {CONFIGURATION}")
    return [commit for commit in found if not _git(root, "rev-list", "--max-count=1", "--end-of-options", brought[-1], f"^{commit.ident}", env=env)]


def changed_since(root: pathlib.Path, commit: str, path: str) -> bool:
    """Whether a file differs from the commit's, so that no commit says who changed it."""
    return _git(root, "diff", "--name-only", "--end-of-options", commit, "--", path) != ""


def everyone(root: pathlib.Path, starts: list[str]) -> set[str]:
    """Every session that a commit on any branch or tag here names, as last fetched."""
    return {name for message in _git(root, "log", "--all", "--format=%B%x00").split("\0") for name in named_in(message, starts)}


def read(root: pathlib.Path, commit: str, answers: dict | None = None) -> "History":
    """The whole history up to a commit, read with the configuration of this checkout, and who worked elsewhere in it."""
    try:
        text = (root / CONFIGURATION).read_text(encoding="utf-8")
    except OSError as err:
        raise Unusable(f"{CONFIGURATION} cannot be read: {err.strerror}") from err
    starts = starts_of(text)
    return History(commits(root, commit, starts), answers, everyone(root, starts))


class History:
    """What each commit changed itself and the sessions it names, newest first. `answers` says who made those that name
    none, and `elsewhere` who made commits that are not in this history."""

    def __init__(self, commits: list[Commit], answers: dict | None = None, elsewhere: typing.Iterable[str] = ()):
        self.commits, self.answers, self.elsewhere = commits, answers or {}, frozenset(elsewhere)
        self._made_by_path: dict[str, set[str]] = {}
        named = {commit.ident: commit.named for commit in commits}
        for ident, maker in self.answers.items():
            if ident == OTHERS:
                if maker != UNKNOWN:
                    raise Unusable(f"`{OTHERS}` can only be `{UNKNOWN}`: name the session of each commit you know")
            elif ident not in named:
                raise Unusable(f"{ident} is no commit in this history")
            elif named[ident]:
                raise Unusable(f"{ident} names its session itself")
            elif maker != UNKNOWN and not is_name(maker):
                raise Unusable(f"the maker of {ident} must be one plain name, or `{UNKNOWN}`")

    def _made(self, path: str) -> set[str]:
        """The commits that changed a file, under each name it has had, or anything in a folder (`path/`)."""
        if path not in self._made_by_path:
            names, found = {path}, set()
            for commit in self.commits:
                now = set(names)
                for status, *touched in commit.changes:
                    if touched[-1] in now or path.endswith("/") and any(name.startswith(path) for name in touched):
                        found.add(commit.ident)
                        if touched[-1] in now and status.startswith("R"):
                            names = names - {touched[1]} | {touched[0]}
            if not found:
                raise Unusable(f"no commit in this history made {path}")
            self._made_by_path[path] = found
        return self._made_by_path[path]

    def makers(self) -> set[str]:
        """Every session known to have made a commit, in this history or elsewhere."""
        return {name for commit in self.commits for name in commit.named} | {name for name in self.answers.values() if name != UNKNOWN} | self.elsewhere

    def work(self, paths: typing.Iterable[str]) -> Work:
        """Every session known to have changed one of these files or folders."""
        made = set().union(*(self._made(path) for path in paths))
        done = [commit for commit in reversed(self.commits) if commit.ident in made]
        makers = {commit.ident: commit.named or [self.answers.get(commit.ident, self.answers.get(OTHERS))] for commit in done}
        if asked := [commit for commit in done if makers[commit.ident] == [None]]:
            raise Unusable(f"{len(asked)} of the {len(done)} commits that did this work name no session. Say who made each of them in the file "
                           f"for --makers, as a session or `{UNKNOWN}`:\n" + "\n".join(f"  {commit.ident} {commit.title}" for commit in asked))
        known = dict.fromkeys(name for commit in done for name in makers[commit.ident] if name != UNKNOWN)
        return Work(tuple(known), tuple(commit.ident for commit in done), tuple(ident for ident, by in makers.items() if by == [UNKNOWN]))
