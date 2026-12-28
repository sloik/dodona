"""Checks that the documents still describe the code. Stage-0 helper (decision 0023).

    python tools/check_docs.py                                          # every repository-wide check
    python tools/check_docs.py self-test                                # plant a fault for each check; each must fail
    python tools/check_docs.py whole --head REV [--repo DIR]            # every repository-wide check, on a commit's files
    python tools/check_docs.py diff --base REV [--head REV] [--pr-body FILE] [--merged] [--repo DIR]
    python tools/check_docs.py pins-only --base REV --head REV [--merged] [--repo DIR]   # exit 0 if only pinned versions changed
    python tools/check_docs.py jobs --head REV --own WORKFLOW --name NAME... [--repo DIR]   # no other workflow may use these job names

The usual way documents go wrong here is quiet: code changes and the text that
describes it does not. The repository-wide checks compare what the code and
data say with what the documents say, in both directions where both can be
read: command-line flags, the tool list, the decision index, the protocol and
kit indexes, counts, links and the paths and decision numbers the documents
name. Each is listed, with the gap behind it, in docs/gap-checks.md.

`diff` judges a change. docs/doc-map.toml says which documents describe which
files. A change to a file under a rule needs a change of substance to one of
that rule's documents in the same change, or a line in a commit message of
the change saying why none is needed:

    Docs-unchanged: <rule id>: <why no document has to change, in a sentence>

Only a line that starts exactly so is a waiver. It is the author's own word,
and it is printed as such for whoever reviews the change. A change is judged
by the map where it branched off and by the rules of the map where it goes, so
the map it brings cannot loosen the rule it is judged by. With --head and
without --merged, a change that holds other branches of origin not merged yet,
or that git finds several common ancestors for, is also judged as main will see
it once the others are in; a file
new to the map must be bound by a rule the change brings, and an exemption or
known drift the change adds fails it. A change that accepts a decision record,
or alters the text of one that is accepted, fails unless its Acceptance
section names a commit that holds this very text. `pins-only` says whether a change
touches nothing but workflow lines pinning actions and runner images.
Each commit of the change that changes a file must also name the session that
made it, in a line that records/sessions.toml gives (decision 0079), as that
file is in the base.

With --pr-body, the description of a pull request must also say what was
verified and what was not. And where it closes an issue, a document that names
that issue in words from before the change is a finding: they may still tell a
reader to work around what the change has just solved. Without --head, the
working tree is judged, including files not yet committed.

`self-test` plants, in a copy held in memory, a fault each check exists to
catch, and requires the check to report it; it also judges a small throwaway
repository end to end with git. A check that cannot fail is not a check.

Exit status: 0 if nothing is wrong, 1 if something is, 2 if the check could
not run (no base, no git). Exit status 2 is never a pass.
"""
from __future__ import annotations

import argparse
import ast
import functools
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAP_FILE = "docs/doc-map.toml"
SESSION_LINES = "records/sessions.toml"  # which lines of a commit message name a session
# The workflow runs this checker from protected main. No value from the PR grants a review.
OWNER_RULE_REVIEWS = {
    (
        "32e8ce3fd216a512fa07799179ccf39c0d6b3bf7",
        "6a381dca88a1fc2eddc3e214f238597c919ab732",
        "dac6a5335a4592a2449403c78eaedae297762e4dcb58aed1629a38535442ac3f",
        "ef5b836c07acde1006f9d1aec03115f1b575913791e42cc426558b616525ceac",
    ): "decisions/owner-approvals/0040-documentation-bindings.md",
}
WAIVER = re.compile(r"^Docs-unchanged: ([a-z0-9][a-z0-9-]*): (.+)$")
MIN_REASON_CHARS, MIN_REASON_WORDS = 40, 6
# The words with which a pull request's description closes an issue on GitHub once it is merged.
CLOSES = re.compile(r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+(?:[\w.-]+/[\w.-]+)?#(\d+)\b")
# Documents that tell what was found, measured or decided at one time. They go on naming an issue once it is closed.
OF_THEIR_TIME = ("decisions/", "docs/research/", "docs/reviews/", "docs/gap-checks.md", "records/", "spec/")
# The files that decide how a change is judged. A change to any of them, or to a [[rule]] of the map,
# fails the change that makes it: nothing else stops a change from loosening what judges it, as the owner
# opens the pull requests and a code-owner review therefore never applies.
JUDGING_FILES = ("tools/check_docs.py", "tools/sessions.py", SESSION_LINES, ".github/workflows/docs.yml", ".github/CODEOWNERS",
                 ".github/yaml-reader.txt")
# checks.yml and tools/check_repo.py run the repository-wide checks in CI as the change has them, so a change can
# switch them off there. They are not judging files: docs.yml also runs the base's checker over the whole
# repository as the change leaves it (`whole`), which nothing in the change can switch off.
# These directories supply the workflow's parser and the owner's approved rule reviews.
JUDGING_DIRS = (".github/vendor/", "decisions/owner-approvals/")


def as_merged(found: list[str], notes: list[str]) -> tuple[list[str], list[str]]:
    """On main, a change to what judges changes, or an entry granting an exception, was merged by the owner over its
    failure: that is the owner's act, so it is noted, not failed again. Every other problem still fails."""
    owned = [p for p in found if JUDGING in p or "granting yourself an exception" in p]
    return [p for p in found if p not in owned], notes + [f"merged over its failure (the owner's to do; nothing here checks who did it): {p}" for p in owned]


def is_judging(path: str) -> bool:
    return path in JUDGING_FILES or path.startswith(JUDGING_DIRS)
JUDGING = "changes how changes are judged; the owner merges over this failure"
TOOL_DIRS = ("tools/", "providers/", "conformance/", ".github/site/")
SKIPPED_PARTS = {".git", "__pycache__", "target", "node_modules"}


class CannotRun(Exception):
    """The check could not be carried out. Never reported as a pass."""


# ---------------------------------------------------------------------------
# The repository as the checks see it: a list of files and their text, with an
# overlay so the self-test can plant faults without touching the disk.


def _listed_files(root: pathlib.Path) -> list[str]:
    try:
        done = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z", "-c", "-o", "--exclude-standard"],
                              cwd=root, capture_output=True)
    except OSError:
        done = None
    if done is not None and done.returncode == 0:
        names = {n for n in done.stdout.decode("utf-8").split("\0") if n}
        return sorted(n for n in names if (root / n).is_file() and not SKIPPED_PARTS & set(n.split("/")))
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                  if p.is_file() and not SKIPPED_PARTS & set(p.relative_to(root).parts))


class Repo:
    def __init__(self, root: pathlib.Path, files: list[str] | None = None, overlay: dict | None = None,
                 cache: dict | None = None):
        self.root = root
        self._base = files if files is not None else _listed_files(root)
        self.overlay = overlay or {}
        self._cache = cache if cache is not None else {}
        gone = {p for p, t in self.overlay.items() if t is None}
        added = {p for p, t in self.overlay.items() if t is not None}
        self.files = sorted((set(self._base) - gone) | added)
        self._set = set(self.files)
        self._dirs = {"/".join(f.split("/")[:i]) for f in self.files for i in range(1, f.count("/") + 1)}

    def read(self, rel: str) -> str:
        if rel in self.overlay:
            if self.overlay[rel] is None:
                raise FileNotFoundError(rel)
            return self.overlay[rel]
        if rel not in self._cache:
            self._cache[rel] = (self.root / rel).read_bytes().decode("utf-8").replace("\r\n", "\n")
        return self._cache[rel]

    def exists(self, rel: str) -> bool:
        rel = rel.rstrip("/")
        return rel in self._set or rel in self._dirs

    def is_dir(self, rel: str) -> bool:
        return rel.rstrip("/") in self._dirs

    def changed(self, edits: dict) -> "Repo":
        return Repo(self.root, self._base, {**self.overlay, **edits}, self._cache)

    def glob(self, pattern: str) -> list[str]:
        rx = glob_rx(pattern)
        return [f for f in self.files if rx.fullmatch(f)]

    def markdown(self) -> list[str]:
        return [f for f in self.files if f.endswith(".md")]


@functools.lru_cache(maxsize=None)
def glob_rx(pattern: str) -> re.Pattern:
    """`**` is any run of characters, `*` any run within one path segment, `?` one character, `[0-9]` one of a set."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        elif pattern[i] == "[" and "]" in pattern[i + 1:]:
            end = pattern.index("]", i + 1)
            out, i = out + "[" + pattern[i + 1:end].replace("\\", "\\\\") + "]", end + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out)


# ---------------------------------------------------------------------------
# Reading Markdown: code fences and code spans are kept apart from prose.

FENCE = re.compile(r"^(```|~~~)")


def prose_lines(text: str):
    """Lines outside fenced code blocks, with their numbers."""
    inside = False
    for number, line in enumerate(text.split("\n"), 1):
        if FENCE.match(line.lstrip()):
            inside = not inside
            continue
        if not inside:
            yield number, line


def fenced_lines(text: str):
    inside = False
    for number, line in enumerate(text.split("\n"), 1):
        if FENCE.match(line.lstrip()):
            inside = not inside
            continue
        if inside:
            yield number, line


def code_spans(line: str) -> list[str]:
    return re.findall(r"`([^`\n]+)`", line)


def without_code_spans(line: str) -> str:
    return re.sub(r"`[^`\n]*`", "", line)


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text.replace("`", ""))
    return text.replace(" ", "-")


def anchors(text: str) -> set[str]:
    seen: dict[str, int] = {}
    out = set()
    for _, line in prose_lines(text):
        m = re.match(r"#{1,6} +(.*?)\s*#*\s*$", line)
        if m:
            s = slug(m.group(1))
            n = seen.get(s, 0)
            seen[s] = n + 1
            out.add(s if n == 0 else f"{s}-{n}")
        for name in re.findall(r'<a (?:name|id)="([^"]+)"', line):
            out.add(name)
    return out


def table_rows(text: str, heading: str | None = None) -> list[list[str]]:
    """Rows of the tables in the section under `heading` (or the whole text), header and rule left out."""
    if heading is not None:
        start = text.find("\n" + heading + "\n")
        if start < 0:
            return []
        rest = text[start + len(heading) + 2:]
        level = heading.split(" ")[0]
        stop = re.search(rf"^#{{1,{len(level)}}} ", rest, flags=re.M)
        text = rest[: stop.start()] if stop else rest
    rows, at = [], 0  # at: position of a line within its table, 0 outside one
    for line in text.split("\n"):
        at = at + 1 if line.startswith("|") else 0
        if at > 2:  # the first line of a table is its header, the second its rule
            rows.append([c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))])
    return rows


def front_matter(text: str) -> dict:
    """The small subset of YAML the decision records use: `key: value` and lists of `  - item`."""
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---\n", 4)
    fields: dict = {}
    key = None
    for line in text[4:end].split("\n"):
        m = re.match(r"^([a-z_]+):\s*(.*)$", line)
        if m:
            key, value = m.group(1), m.group(2).strip()
            fields[key] = [] if value in ("", "[]") else value.strip('"')
        elif key and re.match(r"^\s+- ", line):
            if not isinstance(fields[key], list):
                fields[key] = []
            fields[key].append(line.split("- ", 1)[1].strip().strip('"'))
    return fields


# ---------------------------------------------------------------------------
# The command-line interface of a Python tool, read from its source without
# running it, and the usage lines its docstring shows.


CODING = re.compile(r"^[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)")


@functools.lru_cache(maxsize=None)
def _parse(source: str) -> ast.Module:
    """The source as Python reads it. The text was decoded as UTF-8, so a source Python would decode otherwise (an
    encoding line naming another codec, such as raw_unicode_escape, under which a comment can hold real code) is
    refused rather than parsed as something it is not; a UTF-8 byte-order mark, which Python reads past, is too."""
    if source.startswith("\ufeff"):
        source = source[1:]
    # Python finds the encoding line on the first two lines, ended by \n, \r\n or a bare \r alike.
    for line in source.replace("\r\n", "\n").replace("\r", "\n").split("\n")[:2]:
        found = CODING.match(line)
        if found and found.group(1).lower().replace("_", "-") not in ("utf-8", "utf8"):
            raise SyntaxError(f"declares the encoding {found.group(1)}; a tool is read as UTF-8")
    return ast.parse(source)


class Cli:
    def __init__(self):
        self.flags: dict[str | None, set[str]] = {None: set()}
        self.subcommands: set[str] = set()
        self.unreadable: list[str] = []
        self.runnable = False


@functools.lru_cache(maxsize=None)
def read_cli(source: str) -> Cli:
    """Cached by the text, as the self-test reads the same sources many times; the result is never changed."""
    cli = Cli()
    tree = _parse(source)
    parsers: dict[str, str] = {}
    loops: dict[str, list[str]] = {}

    def strings(node) -> list[str] | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = strings(node.left), strings(node.right)
            if left is not None and right is not None:
                return [a + b for a in left for b in right]
        if isinstance(node, ast.Name) and node.id in loops:
            return loops[node.id]
        return None

    def is_argv(node) -> bool:
        return (isinstance(node, ast.Attribute) and node.attr == "argv"
                and isinstance(node.value, ast.Name) and node.value.id == "sys")

    def visit(node):
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and isinstance(node.iter, (ast.Tuple, ast.List)):
            values = [strings(e) for e in node.iter.elts]
            if all(v is not None and len(v) == 1 for v in values):
                loops[node.target.id] = [v[0] for v in values]
                for child in node.body:
                    visit(child)
                del loops[node.target.id]
                return
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare) \
                and isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__":
            cli.runnable = True
        if is_argv(node):
            cli.runnable = True
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) \
                and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "add_parser":
            names = strings(node.value.args[0]) if node.value.args else None
            if names and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                parsers[node.targets[0].id] = names[0]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "add_parser":
                names = strings(node.args[0]) if node.args else None
                if names is None:
                    cli.unreadable.append(f"line {node.lineno}: a subcommand whose name cannot be read without running the tool")
                else:
                    cli.subcommands.update(names)
            elif node.func.attr == "add_argument" and node.args:
                owner = node.func.value.id if isinstance(node.func.value, ast.Name) else None
                sub = parsers.get(owner)
                names = [strings(a) for a in node.args]
                if any(n is None for n in names):
                    cli.unreadable.append(f"line {node.lineno}: an argument whose name cannot be read without running the tool")
                else:
                    flat = [s for n in names for s in n]
                    if flat and flat[0].startswith("-"):
                        cli.flags.setdefault(sub, set()).update(s for s in flat if s.startswith("--"))
                    else:
                        for kw in node.keywords:
                            if kw.arg == "choices" and isinstance(kw.value, (ast.List, ast.Tuple)):
                                cli.subcommands.update(s for e in kw.value.elts for s in (strings(e) or []))
            elif node.func.attr == "index" and is_argv(node.func.value) and node.args:
                found = strings(node.args[0])
                if found:
                    cli.flags[None].update(f for f in found if f.startswith("--") and f != "--")
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)) \
                and is_argv(node.comparators[0]):
            found = strings(node.left)
            if found:
                cli.flags[None].update(f for f in found if f.startswith("--") and f != "--")
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return cli


FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")


def command_words(text: str) -> tuple[str | None, set[str]]:
    """The first word and the flags of a command line, up to `--`, a comment or the end of a code span."""
    text = re.split(r"\s#\s", " " + text + " ", maxsplit=1)[0]
    words = text.split()
    if "--" in words:
        words = words[: words.index("--")]
    first = words[0] if words and re.fullmatch(r"[a-z][a-z0-9-]*", words[0]) else None
    return first, set(FLAG.findall(" ".join(words)))


def usage_lines(doc: str, name: str) -> list[str]:
    """The lines of a docstring that show how the tool is started, joined with their continuation lines."""
    out: list[str] = []
    lines = doc.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        words = line.split()
        if len(words) >= 2 and words[0] in ("python", "python3") and words[1].split("/")[-1] == name:
            indent = len(line) - len(line.lstrip())
            joined = " ".join(words[2:])
            i += 1
            while i < len(lines) and lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) > indent:
                joined += " " + lines[i].strip()
                i += 1
            out.append(joined)
            continue
        i += 1
    return out


def tool_files(repo: Repo) -> list[str]:
    return [f for f in repo.files if f.endswith(".py") and f.startswith(TOOL_DIRS)]


# ---------------------------------------------------------------------------
# The repository-wide checks. Each returns a list of problems.


def load_map(text: str) -> dict:
    data = tomllib.loads(text)
    return {kind: data.get(kind, []) for kind in ("rule", "exempt", "absent", "known")}


def map_entry(doc_map: dict, path: str) -> list[tuple[str, dict]]:
    found = []
    for kind in ("rule", "exempt"):
        for entry in doc_map[kind]:
            if any(glob_rx(p).fullmatch(path) for p in entry.get("code" if kind == "rule" else "paths", [])):
                found.append((kind, entry))
    return found


def docs_map_covers_every_file(repo: Repo) -> list[str]:
    """New code could be added that no document is bound to, and nothing would ask for one."""
    problems = []
    try:
        doc_map = load_map(repo.read(MAP_FILE))
    except (FileNotFoundError, tomllib.TOMLDecodeError) as err:
        return [f"{MAP_FILE}: cannot be read: {err}"]
    ids = [r.get("id") for r in doc_map["rule"]]
    for rule in doc_map["rule"]:
        rid = rule.get("id")
        if not isinstance(rid, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", rid):
            problems.append(f"{MAP_FILE}: a rule has no id of lowercase letters, digits and dashes: {rid!r}")
        if ids.count(rid) > 1:
            problems.append(f"{MAP_FILE}: rule id {rid} is used twice")
        if not rule.get("why", "").strip():
            problems.append(f"{MAP_FILE}: rule {rid} does not say why these documents describe this code")
        if not rule.get("docs"):
            problems.append(f"{MAP_FILE}: rule {rid} names no document")
        for doc in rule.get("docs", []):
            if not doc.endswith(".md") or not repo.exists(doc):
                problems.append(f"{MAP_FILE}: rule {rid} names {doc}, which is not a Markdown file in the repository")
        for pattern in rule.get("code", []):
            if not repo.glob(pattern):
                problems.append(f"{MAP_FILE}: rule {rid}: pattern {pattern} matches no file; remove it or fix it")
    for entry in doc_map["exempt"]:
        if len(entry.get("why", "").split()) < 4:
            problems.append(f"{MAP_FILE}: the exemption of {entry.get('paths')} does not say why")
        for pattern in entry.get("paths", []):
            if not repo.glob(pattern):
                problems.append(f"{MAP_FILE}: exempt pattern {pattern} matches no file; remove it")
    for path in repo.files:
        if path.endswith(".md"):
            continue
        found = map_entry(doc_map, path)
        if not found:
            problems.append(f"{path}: no rule in {MAP_FILE} names the documents that describe it, and it is not exempt. "
                            "Add it to the rule of the documents that describe it, or add a rule")
        elif len(found) > 1:
            names = ", ".join(e.get("id", "exempt") if k == "rule" else "exempt" for k, e in found)
            problems.append(f"{path}: matched by more than one entry of {MAP_FILE} ({names}); one file, one entry")
    return problems


def docs_usage_matches_the_parser(repo: Repo) -> list[str]:
    """A tool gained a flag and its usage line did not, or the usage line kept a flag the tool no longer has."""
    problems = []
    for path in tool_files(repo):
        source = repo.read(path)
        try:
            cli = read_cli(source)
        except SyntaxError as err:
            # Not skipped: checks.yml, which would report it, runs as the change has it.
            problems.append(f"{path}: cannot be read as Python is ({err.msg if hasattr(err, 'msg') else err}), so its flags cannot be checked")
            continue
        name = path.split("/")[-1]
        for why in cli.unreadable:
            problems.append(f"{path}: {why}; write it as a literal so the documents can be checked against it")
        if not cli.runnable:
            continue
        doc = ast.get_docstring(_parse(source)) or ""
        usage = usage_lines(doc, name)
        if not usage:
            problems.append(f"{path}: it can be run, and its docstring has no line showing how (`python {path} ...`)")
            continue
        documented: dict[str | None, set[str]] = {}
        for line in usage:
            first, flags = command_words(line)
            sub = first if first in cli.subcommands else None
            if cli.subcommands and first and first not in cli.subcommands:
                problems.append(f"{path}: its usage shows subcommand {first!r}, which the tool does not have")
            documented.setdefault(sub, set()).update(flags)
        every_documented = set().union(*documented.values())
        for sub in sorted(cli.subcommands):
            if sub not in documented:
                problems.append(f"{path}: subcommand {sub!r} is not shown in its usage lines")
        for sub, flags in sorted(cli.flags.items(), key=lambda kv: kv[0] or ""):
            seen = every_documented if sub is None else documented.get(sub, set())
            for flag in sorted(flags - seen):
                where = f" {sub}" if sub else ""
                problems.append(f"{path}: flag {flag} of `{name}{where}` is not shown in its usage lines")
        for sub, flags in documented.items():
            known = cli.flags[None] | (cli.flags.get(sub, set()) if sub else set().union(*cli.flags.values()))
            for flag in sorted(flags - known):
                problems.append(f"{path}: its usage shows flag {flag}{' for ' + sub if sub else ''}, which the tool does not define")
    return problems


TOOL_REF = re.compile(r"(?<![\w./-])((?:tools|providers|conformance|\.github)/[\w./-]*?\.py)\b(.*)")


def command_references(repo: Repo):
    """(file, line number, tool path, the rest of the command) for every tool named in code in the documents or a workflow."""
    for doc in repo.markdown():
        text = repo.read(doc)
        pieces = [(n, span) for n, line in prose_lines(text) for span in code_spans(line)]
        pieces += list(fenced_lines(text))
        for number, piece in pieces:
            for m in TOOL_REF.finditer(piece):
                yield doc, number, m.group(1), m.group(2)
    for wf in repo.glob(".github/workflows/*.yml"):
        for number, line in enumerate(repo.read(wf).split("\n"), 1):
            if line.lstrip().startswith("#"):
                continue  # a comment, in prose
            for m in TOOL_REF.finditer(line):
                yield wf, number, m.group(1), m.group(2)


def docs_commands_name_real_flags(repo: Repo) -> list[str]:
    """Documents and workflows showed a tool started with a flag or subcommand it does not have, or a tool that is gone."""
    problems, clis = [], {}
    for where, number, tool, rest in command_references(repo):
        if not repo.exists(tool):
            problems.append(f"{where}:{number}: names {tool}, which does not exist")
            continue
        if tool not in clis:
            try:
                clis[tool] = read_cli(repo.read(tool))
            except SyntaxError as err:
                clis[tool] = None
                if tool not in tool_files(repo):  # the usage check reports only the files it reads
                    problems.append(f"{where}:{number}: names {tool}, which cannot be read as Python is ({err.msg}), so its flags cannot be checked")
        cli = clis[tool]
        if cli is None:
            continue
        rest = re.split(r"[`|;&<>)]|\$\{\{", rest, maxsplit=1)[0]
        first, flags = command_words(rest)
        if cli.subcommands and first and first not in cli.subcommands:
            problems.append(f"{where}:{number}: `{tool} {first}`: the tool has no subcommand {first!r} (it has {', '.join(sorted(cli.subcommands))})")
        known = set().union(*cli.flags.values())
        for flag in sorted(flags - known):
            problems.append(f"{where}:{number}: `{tool} {flag}`: the tool has no flag {flag}")
    return problems


def docs_every_tool_is_listed(repo: Repo) -> list[str]:
    """A tool can be added that no document names, and a removed one can stay listed."""
    problems = []
    try:
        text = repo.read("tools/README.md")
    except FileNotFoundError:
        return ["tools/README.md is missing: it lists every tool with what it is for"]
    listed = {}
    for cells in table_rows(text):
        m = re.fullmatch(r"\[`?([\w.-]+\.py)`?\]\(([\w.-]+\.py)\)", cells[0]) if cells else None
        if not m or m.group(1) != m.group(2):
            problems.append(f"tools/README.md: row {cells!r} is not `| [name.py](name.py) | what it is for |`")
            continue
        if m.group(1) in listed:
            problems.append(f"tools/README.md lists {m.group(1)} twice")
        listed[m.group(1)] = cells[1] if len(cells) > 1 else ""
    present = {f.split("/")[-1] for f in repo.glob("tools/*.py")}
    for name in sorted(present - set(listed)):
        problems.append(f"tools/README.md does not list tools/{name}: add a row saying what it is for")
    for name in sorted(set(listed) - present):
        problems.append(f"tools/README.md lists {name}, which is not in tools/")
    for name, what in sorted(listed.items()):
        if len(what.split()) < 3:
            problems.append(f"tools/README.md: the row of {name} does not say what it is for")
    return problems


DECISION_REF = re.compile(r"\b[Dd]ecisions? (\d{4})\b|\bdecisions/(\d{4})-")


def docs_decision_index_matches_the_records(repo: Repo) -> list[str]:
    """The decision index, the records' headers, their headings and what amends what drifted apart."""
    problems = []
    records = {f.split("/")[-1][:4]: f for f in repo.glob("decisions/[0-9][0-9][0-9][0-9]-*.md")}
    index = repo.read("decisions/README.md")
    rows = table_rows(index, "## Index")
    if not rows:
        return ["decisions/README.md: the table under '## Index' is missing"]
    seen = set()
    fields_of = {num: front_matter(repo.read(path)) for num, path in records.items()}
    for cells in rows:
        m = re.fullmatch(r"\[(\d{4})\]\(((\d{4})-[\w-]+\.md)\)", cells[0])
        if not m or len(cells) != 3 or m.group(1) != m.group(3):
            problems.append(f"decisions/README.md: index row {cells!r} is not `| [NNNN](NNNN-name.md) | title | status |`")
            continue
        num = m.group(1)
        if num in seen:
            problems.append(f"decisions/README.md lists {num} twice")
        seen.add(num)
        if num not in records or records[num] != "decisions/" + m.group(2):
            problems.append(f"decisions/README.md: row {num} links to {m.group(2)}, which is not a decision record")
            continue
        fields = fields_of[num]
        if cells[1] != fields.get("title"):
            problems.append(f"decisions/README.md: the title of {num} reads {cells[1]!r}; the record's header says {fields.get('title')!r}")
        status = fields.get("status", "") + (", owner direction" if fields.get("direction") == "owner" else "")
        if cells[2] != status:
            problems.append(f"decisions/README.md: the status of {num} reads {cells[2]!r}; the record's header gives {status!r}"
                            " (status, then ', owner direction' when the header has `direction: owner`)")
    for num in sorted(set(records) - seen):
        problems.append(f"decisions/README.md: the index has no row for {records[num]}")
    for num, path in sorted(records.items()):
        text, fields = repo.read(path), fields_of[num]
        heading = re.search(r"^# (\d{4})\. (.+)$", text, flags=re.M)
        if not heading or heading.group(1) != num or heading.group(2) != fields.get("title"):
            problems.append(f"{path}: the heading must be '# {num}. ' followed by the title in the header")
        for key, verb in (("amends", "amended"), ("supersedes", "superseded")):
            for other in fields.get(key, []):
                target = records.get(other)
                if target is None:
                    problems.append(f"{path}: {key} {other}, which is not a decision record")
                    continue
                if path.split("/")[-1] not in repo.read(target):
                    problems.append(f"{target}: is {verb} by {num} ({path}) and does not link to it")
                if key == "supersedes" and fields_of[other].get("status") != "superseded":
                    problems.append(f"{target}: is superseded by {num} and its status is {fields_of[other].get('status')}")
        for governed in fields.get("governs", []):
            if not repo.exists(governed):
                problems.append(f"{path}: governs {governed}, which does not exist")
    for path in repo.files:
        if not path.endswith((".md", ".py", ".yml", ".json", ".toml")):
            continue
        for number, line in enumerate(repo.read(path).split("\n"), 1):
            for m in DECISION_REF.finditer(line):
                num = m.group(1) or m.group(2)
                if num not in records:
                    problems.append(f"{path}:{number}: names decision {num}, which does not exist")
    return problems


LINK = re.compile(r"\]\(([^)\s]+)\)")


def docs_links_and_anchors_resolve(repo: Repo) -> list[str]:
    """A heading was renamed and the links to it went on pointing at nothing; GitHub shows no error for that."""
    problems, checked = [], 0
    cache: dict[str, set[str]] = {}
    for doc in repo.markdown():
        text = repo.read(doc)
        for number, line in prose_lines(text):
            for target in LINK.findall(without_code_spans(line)):
                if re.match(r"[a-z][a-z0-9+.-]*:", target) or "#" not in target:
                    continue
                file, anchor = target.split("#", 1)
                path = doc if not file else os.path.normpath(os.path.join(os.path.dirname(doc), file)).replace(os.sep, "/")
                if not path.endswith(".md") or not repo.exists(path) or repo.is_dir(path):
                    continue
                if path not in cache:
                    cache[path] = anchors(repo.read(path))
                checked += 1
                if anchor not in cache[path]:
                    problems.append(f"{doc}:{number}: links to {target}, and {path} has no heading with that anchor")
    if checked == 0:
        problems.append("no link to a heading was found to check; the reader of links is broken")
    return problems


PATHLIKE = re.compile(r"[\w.-]+(?:/[\w.-]+)+/?")


def docs_named_paths_exist(repo: Repo) -> list[str]:
    """A document named a file in code type that had been moved or deleted."""
    problems, checked = [], 0
    tops = {f.split("/")[0] for f in repo.files}
    try:
        absent = {a["path"]: a for a in load_map(repo.read(MAP_FILE))["absent"]}
    except (FileNotFoundError, tomllib.TOMLDecodeError):
        absent = {}
    mentioned = set()
    for doc in repo.markdown():
        here = os.path.dirname(doc)
        for number, line in prose_lines(repo.read(doc)):
            for span in code_spans(line):
                if not PATHLIKE.fullmatch(span):
                    continue
                own = os.path.normpath(os.path.join(here, span)).replace(os.sep, "/") if here else span
                file_like = re.search(r"\.(py|md|json|toml|ya?ml|tla|cfg|rs|js)$", span) is not None
                if span.split("/")[0] not in tops and not repo.exists(own) and not file_like:
                    continue  # not a path in this repository, e.g. `run.poll` or `vendor/family`
                checked += 1
                if repo.exists(span) or repo.exists(own):
                    continue
                if span in absent:
                    mentioned.add(span)
                    continue
                problems.append(f"{doc}:{number}: names `{span}`, which does not exist. Name a path that exists; if it is meant not to "
                                f"exist yet, the owner lists it under [[absent]] in {MAP_FILE}, with the reason, in a change of its own")
    for path, entry in sorted(absent.items()):
        if repo.exists(path):
            problems.append(f"{MAP_FILE}: {path} is listed as absent but now exists; remove the entry")
        elif path not in mentioned:
            problems.append(f"{MAP_FILE}: {path} is listed as absent but no document names it; remove the entry")
        if len(entry.get("why", "").split()) < 4:
            problems.append(f"{MAP_FILE}: the absent path {path} does not say why it is absent")
    if checked == 0:
        problems.append("no path in code type was found to check; the reader is broken")
    return problems


def docs_protocol_matches_the_schemas(repo: Repo) -> list[str]:
    """A schema, a capability, a kind of message or an error code could be added without the contract documents knowing."""
    problems = []
    readme = repo.read("protocol/README.md")
    guide = repo.read("docs/writing-a-provider.md")
    listed = set()
    for cells in table_rows(readme, "## Schemas"):
        m = re.fullmatch(r"\[([\w.-]+\.schema\.json)\]\(\1\)", cells[0])
        if not m:
            problems.append(f"protocol/README.md: Schemas row {cells[0]!r} is not `[name.schema.json](name.schema.json)`")
            continue
        listed.add(m.group(1))
    present = {f.split("/")[-1] for f in repo.glob("protocol/*.schema.json")}
    for name in sorted(present - listed):
        problems.append(f"protocol/README.md: the Schemas table does not list protocol/{name}")
    for name in sorted(listed - present):
        problems.append(f"protocol/README.md: the Schemas table lists {name}, which is not in protocol/")
    for doc in repo.glob("protocol/*.md"):
        name = doc.split("/")[-1]
        if name != "README.md" and f"]({name}" not in readme:
            problems.append(f"protocol/README.md does not link to {name}")
    common = json.loads(repo.read("protocol/common.schema.json"))["$defs"]
    capabilities = set(common["capability"]["enum"])
    in_table = set()
    for cells in table_rows(readme, "## Capabilities"):
        m = re.fullmatch(r"`([a-z]+\.[a-z]+)`", cells[0])
        if m:
            in_table.add(m.group(1))
        else:
            problems.append(f"protocol/README.md: Capabilities row {cells[0]!r} does not name one capability in code type")
    for cap in sorted(capabilities - in_table):
        problems.append(f"protocol/README.md: the Capabilities table has no row for {cap}, which common.schema.json lists")
    for cap in sorted(in_table - capabilities):
        problems.append(f"protocol/README.md: the Capabilities table has {cap}, which common.schema.json does not list")
    messages = json.loads(repo.read("protocol/messages.schema.json"))
    defs = messages["$defs"]
    for cap in sorted(capabilities):
        for side in ("req", "res"):
            if f"{side}_{cap.replace('.', '_')}" not in defs:
                problems.append(f"protocol/messages.schema.json has no {side}_{cap.replace('.', '_')} for capability {cap}")
    for ref in messages.get("oneOf", []):
        kind = defs[ref["$ref"].split("/")[-1]]["properties"]["type"]["const"]
        if not re.search(rf'"type":\s*"{re.escape(kind)}"', guide):
            problems.append(f"docs/writing-a-provider.md has no worked example of a {kind!r} message, which messages.schema.json defines")
    for code in defs["error"]["properties"]["code"]["enum"]:
        if f"`{code}`" not in guide and f"`{code}`" not in readme:
            problems.append(f"error code {code} is in messages.schema.json and neither protocol/README.md nor docs/writing-a-provider.md explains it")
    return problems


def docs_kit_index_matches_the_kit(repo: Repo) -> list[str]:
    """Files were added to the conformance kit that its index did not list, and a kind of scenario had no rules written."""
    problems = []
    readme = repo.read("conformance/README.md")
    listed = set()
    for cells in table_rows(readme, "## What is here"):
        names = re.findall(r"`([^`]+)`", cells[0])
        if not names:
            problems.append(f"conformance/README.md: 'What is here' row {cells[0]!r} names no path in code type")
        listed.update(names)
    present = set()
    for f in repo.files:
        parts = f.split("/")
        if parts[0] != "conformance" or len(parts) < 3:
            continue
        if parts[1] == "kernel" and len(parts) >= 4:
            present.add(f"kernel/{parts[2]}/")
        else:
            present.add("/".join(parts[1:3]))
    for name in sorted(present - listed):
        problems.append(f"conformance/README.md: 'What is here' does not list `{name}`")
    for name in sorted(listed - present):
        problems.append(f"conformance/README.md: 'What is here' lists `{name}`, which is not in conformance/")
    kinds = {p.split("/")[1] for p in present if p.startswith("kernel/") and p.endswith("/")}
    headings = set(re.findall(r"^### (\w+) scenarios$", readme, flags=re.M))
    for kind in sorted(kinds):
        if kind.capitalize() not in headings:
            problems.append(f"conformance/README.md has no '### {kind.capitalize()} scenarios' section for conformance/kernel/{kind}/")
    for heading in sorted(headings):
        if heading.lower() not in kinds:
            problems.append(f"conformance/README.md has a '### {heading} scenarios' section and no conformance/kernel/{heading.lower()}/")
    return problems


NUMBER_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                           "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}


def docs_counts_match_the_repository(repo: Repo) -> list[str]:
    """Counts in the README and the list of models went stale when scenarios, vectors or models were added."""
    problems = []
    readme = repo.read("README.md")
    scenarios = len(repo.glob("conformance/kernel/*/*.json"))
    vectors = 0
    for name in ("canonical", "paths", "core-key", "core-key-more"):
        data = json.loads(repo.read(f"conformance/vectors/{name}.json"))
        vectors += sum(len(v) for v in data.values() if isinstance(v, list))
    models = sorted(f.split("/")[1] for f in repo.glob("spec/*/expected.json"))
    for pattern, want, what in ((r"(\d+) scenarios", scenarios, "scenarios in conformance/kernel/"),
                                (r"(\d+) encoding, path and key vectors", vectors, "canonical, path and core-key vectors"),
                                (r"(\w+) formal models", len(models), "models with an expected.json in spec/")):
        m = re.search(pattern, readme)
        got = None if not m else int(m.group(1)) if m.group(1).isdigit() else NUMBER_WORDS.get(m.group(1).lower())
        if got != want:
            problems.append(f"README.md: says {m.group(0) if m else 'nothing matching ' + repr(pattern)}; there are {want} {what}")
    spec_readme = repo.read("spec/README.md")
    rows = {re.sub(r"\]\(.*", "", c[0]).strip("[").split("/")[0] for c in table_rows(spec_readme) if c and c[0].startswith("[")}
    for model in models:
        if model not in rows:
            problems.append(f"spec/README.md: the table of models has no row for spec/{model}/")
    for row in sorted(rows - set(models)):
        problems.append(f"spec/README.md: the table of models has a row for {row}/, which has no expected.json")
    return problems


def docs_every_check_is_listed(repo: Repo) -> list[str]:
    """A check whose reason is lost gets deleted by mistake."""
    listed = repo.read("docs/gap-checks.md")
    return [f"docs/gap-checks.md does not list `{c.__name__}`" for c in CHECKS if f"`{c.__name__}`" not in listed]


CHECKS = [docs_map_covers_every_file, docs_usage_matches_the_parser, docs_commands_name_real_flags,
          docs_every_tool_is_listed, docs_decision_index_matches_the_records, docs_links_and_anchors_resolve,
          docs_named_paths_exist, docs_protocol_matches_the_schemas, docs_kit_index_matches_the_kit,
          docs_counts_match_the_repository, docs_every_check_is_listed]


def known_drift(repo: Repo) -> list[dict]:
    try:
        return load_map(repo.read(MAP_FILE))["known"]
    except (FileNotFoundError, tomllib.TOMLDecodeError):
        return []


def run_check(check, repo: Repo, seen: set | None = None) -> list[str]:
    """What a check finds, less drift listed in [[known]] of the map with the reason it cannot be fixed now."""
    try:
        found = check(repo)
    except (OSError, KeyError, ValueError, IndexError, TypeError) as err:
        return [f"could not run: {type(err).__name__}: {err}"]
    known = {k.get("problem") for k in known_drift(repo) if k.get("check") == check.__name__}
    if seen is not None:
        seen.update((check.__name__, p) for p in found if p in known)
    return [p for p in found if p not in known]


def repo_problems(repo: Repo | None = None) -> list[str]:
    repo = repo or Repo(ROOT)
    out, seen = [], set()
    for check in CHECKS:
        out += [f"[{check.__name__}] {p}" for p in run_check(check, repo, seen)]
    for entry in known_drift(repo):
        if (entry.get("check"), entry.get("problem")) not in seen:
            out.append(f"[known] {MAP_FILE}: known drift {entry.get('problem')!r} no longer happens; remove the entry")
        if len(entry.get("why", "").split()) < 8:
            out.append(f"[known] {MAP_FILE}: known drift {entry.get('problem')!r} does not say why it cannot be fixed now")
    return out


# ---------------------------------------------------------------------------
# Judging a change.


def substance(text: str | None) -> str:
    """What is left of a text once spacing and line endings are ignored."""
    return " ".join((text or "").split())


def waivers(messages: list[str]) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """Waiver lines: only a line that starts exactly `Docs-unchanged:` is one. Returns the accepted
    waivers, the refused ones (rule id, why refused) and lines that start so and cannot be read.
    A refused or unreadable waiver matters only where a rule needs one; history keeps old mistakes."""
    found, refused, unreadable = {}, {}, []
    for message in messages:
        for line in message.replace("\r\n", "\n").split("\n"):
            if not line.startswith("Docs-unchanged:"):
                continue
            line = line.strip()
            m = WAIVER.fullmatch(line)
            if not m:
                unreadable.append(line)
                continue
            reason = m.group(2).strip()
            if len(reason) < MIN_REASON_CHARS or len(reason.split()) < MIN_REASON_WORDS:
                refused[m.group(1)] = (f"its reason ({reason!r}) is too short: say in at least {MIN_REASON_WORDS} words "
                                       "why no document has to change")
                continue
            found[m.group(1)] = reason
    return found, refused, unreadable


def spoken(body: str) -> str:
    """A description without its comments and code blocks: a heading or a closing word in one of them is none."""
    body = re.sub(r"<!--.*?-->", "", body.replace("\r\n", "\n"), flags=re.S)
    return re.sub(r"^(```|~~~).*?^\1[^\n]*$", "", body, flags=re.M | re.S)


def closed_issues(body: str) -> list[int]:
    """The issues that GitHub closes when a pull request with this description is merged."""
    return sorted({int(number) for number in CLOSES.findall(re.sub(r"`[^`\n]*`", "", spoken(body)))})


def issue_problems(numbers: list[int], documents: dict[str, tuple[str, str]], messages: list[str]) -> tuple[list[str], list[str]]:
    """Two pages went on telling readers how to get round limits that the change closing issue 524 had lifted. `documents` holds the
    text of each document before the change and after it. A paragraph here is one line, so a line that stood there before and
    names the issue has not been touched. Returns problems and notes. Pure: no git, no files."""
    problems, notes = [], []
    given, refused, _ = waivers(messages)
    for number in numbers:
        named = re.compile(rf"/issues/{number}\b|\b[Ii]ssue #?{number}\b|(?<![\w/&#:])#{number}\b")  # `:` stands before a colour
        places = [f"{path}:{at}" for path, (before, after) in sorted(documents.items()) if not path.startswith(OF_THEIR_TIME)
                  for old in [set(before.splitlines())] for at, line in enumerate(after.splitlines(), 1) if named.search(line) and line in old]
        rule = f"issue-{number}"
        if places and rule in given:
            notes.append(f"issue {number}: closed by this change, and still named as before in {', '.join(places)}. "
                         f"Waived on the author's own word, for the reviewer to judge: {given[rule]}")
        elif places:
            why = f" The waiver for it was refused: {refused[rule]}." if rule in refused else ""
            problems.append(f"issue {number}: this change closes it, and words from before the change still name it in {', '.join(places)}. "
                            f"Correct them if they describe it as open. If they stay right, add to a commit message the line "
                            f"`Docs-unchanged: {rule}: <why, in a sentence>`.{why}")
    return problems, notes


def report_problems(body: str) -> list[str]:
    """A pull request description must say what was verified and what was not (AGENTS.md rule 4)."""
    body = spoken(body)
    problems = []
    for heading in ("## Verified", "## Not verified"):
        m = re.search(rf"^{heading}[ \t]*\n(.*?)(?=^#{{1,2}} |\Z)", body, flags=re.M | re.S)
        content = m.group(1).strip() if m else ""
        if not m:
            problems.append(f"the pull request description has no '{heading}' section")
        elif not re.search(r"\w", content) or re.fullmatch(r"(?i)[\s*_>-]*(todo|tbd|tbc|fixme|xxx|n/?a|\.\.\.|…)[\s*_.!:-]*", content):
            problems.append(f"the '{heading}' section of the pull request description says nothing: "
                            "name each check that ran to completion, or say what did not run or was not finished, and why")
    return problems


def owner_rule_review(approvals: dict[tuple[str, str, str, str], str], merge_base: str, head: str | None,
                      before: str | None, current: str | None, after: str) -> str | None:
    """A prior review applies only to the recorded immutable change on the reviewed main map."""
    if head is None or before is None or before != current:
        return None
    old_digest = hashlib.sha256(before.encode("utf-8")).hexdigest()
    new_digest = hashlib.sha256(after.encode("utf-8")).hexdigest()
    return approvals.get((merge_base, head, old_digest, new_digest))


def judge_change(changed: list[tuple[str, str]], docs_changed: set[str], messages: list[str],
                 base_map: dict | None, head_map: dict, decisions: dict[str, list[str]] | None = None,
                 head_files: list[str] | None = None, main_map: dict | None = None,
                 rule_review: str | None = None) -> tuple[list[str], list[str]]:
    """The rule for a change. `changed` is (status, path) with status A, M or D; `docs_changed` the
    documents whose substance changed. `base_map` is the map where the change branched off, `main_map` the map
    on the branch it goes into now: a file either binds to a rule triggers that rule, so a change cannot escape
    a rule main has gained by branching off before it. Returns problems and notes. Pure: no git, no files."""
    problems, notes = [], []
    given, refused, unreadable = waivers(messages)
    for line in unreadable:
        notes.append(f"ignored: {line!r} starts like a waiver and is not `Docs-unchanged: <rule id>: <reason>`")
    known = {r["id"] for m in (base_map, head_map, main_map) if m for r in m["rule"]}
    for rid in sorted(rid for rid in (set(given) | set(refused)) - known if not re.fullmatch(r"issue-\d+", rid)):  # those are issue_problems' own
        notes.append(f"ignored: a waiver names rule {rid!r}, which {MAP_FILE} does not have")
    if base_map is None:
        notes.append(f"the base has no {MAP_FILE}: this change is judged by the map it brings, which a reviewer must read")
    for path in sorted(p for p in {p for _, p in changed} if is_judging(p)):
        problems.append(f"{path}: this change {JUDGING}")
    triggered: dict[str, tuple[dict, list[str]]] = {}
    for status, path in sorted(changed, key=lambda c: c[1]):
        if path.endswith(".md"):
            continue
        found = map_entry(base_map, path) if base_map else []
        if not found and main_map:
            found = [f for f in map_entry(main_map, path) if f[0] == "rule"][:1]  # main binds it, the change's base did not
        if not found:
            found = map_entry(head_map, path)
            if found and found[0][0] == "exempt" and base_map is not None:
                problems.append(f"{path}: the base's {MAP_FILE} does not cover it, and this change exempts it. A file "
                                "new to the map must be bound to a [[rule]]; an exemption is the owner's to merge")
                continue
        if not found:
            if status == "D":
                notes.append(f"{path} was deleted and no rule names it")
            else:
                problems.append(f"{path}: no rule in {MAP_FILE} names the documents that describe it, and it is not exempt")
            continue
        kind, entry = found[0]
        bound = [entry] if kind == "rule" else []
        now = map_entry(main_map, path) if main_map else []
        if now and now[0][0] == "rule" and all(e["id"] != now[0][1]["id"] for e in bound):
            bound.append(now[0][1])  # main binds it to a rule the change's own base did not
        for each in bound:
            triggered.setdefault(each["id"], (each, []))[1].append(path)
    for rid, (entry, paths) in sorted(triggered.items()):
        touched = sorted(set(entry["docs"]) & docs_changed)
        shown = ", ".join(paths[:5]) + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")
        if touched:
            notes.append(f"rule {rid}: {shown} changed, and so did {', '.join(touched)}")
        elif rid in given:
            notes.append(f"rule {rid}: {shown} changed with no change to {', '.join(entry['docs'])}. "
                         f"Waived on the author's own word, for the reviewer to judge: {given[rid]}")
        else:
            why = f" The waiver for it was refused: {refused[rid]}." if rid in refused else ""
            problems.append(f"rule {rid}: {shown} changed, and none of {', '.join(entry['docs'])} did. Update the one that "
                            f"describes this change, or, if none needs to, add to a commit message the line "
                            f"`Docs-unchanged: {rid}: <why, in a sentence>`.{why}")
    for rid in sorted((set(given) | set(refused)) & known - set(triggered)):
        notes.append(f"unused: a waiver names rule {rid}, and nothing that rule covers changed")
    if base_map is not None and base_map != head_map:
        for kind in ("rule", "exempt", "absent", "known"):
            before = {json.dumps(e, sort_keys=True) for e in base_map[kind]}
            after = {json.dumps(e, sort_keys=True) for e in head_map[kind]}
            if kind == "rule":
                for action, entries in (("adds or alters", after - before), ("removes or alters", before - after)):
                    for entry in sorted(entries):
                        if rule_review is None:
                            problems.append(f"{MAP_FILE}: this change {action} [[rule]] {entry}: it {JUDGING}")
                        else:
                            notes.append(f"{MAP_FILE}: owner review {rule_review}: this change {action} [[rule]] {entry}")
                continue
            # What an exemption or known drift excuses is its paths or its problem; rewording its reason is not new.
            excused = {"exempt": lambda e: {(p,) for p in e.get("paths", [])},
                       "absent": lambda e: {(e.get("path"),)},
                       "known": lambda e: {(e.get("check"), e.get("problem"))}}.get(kind)
            excused_before = set().union(*(excused(e) for e in base_map[kind])) if excused else set()
            if kind == "exempt" and head_files is not None:
                # Judged by effect: an exemption is new where it exempts a file the base's map did not.
                newly = [f for f in head_files if any(k == "exempt" for k, _ in map_entry(head_map, f))
                         and not any(k == "exempt" for k, _ in map_entry(base_map, f))]
                if newly:
                    problems.append(f"{MAP_FILE}: this change exempts {', '.join(newly[:5])}"
                                    + (f" and {len(newly) - 5} more" if len(newly) > 5 else "")
                                    + ", which its base's map does not. An exemption added by the change it excuses is "
                                    "granting yourself an exception (AGENTS.md rule 8): the owner adds it, in a change of its own "
                                    "or by merging over this failure")
                excused = None
            for e in sorted(after - before):
                if excused and excused(json.loads(e)) - excused_before:
                    problems.append(f"{MAP_FILE}: this change adds or alters [[{kind}]] {e}. An exemption, absent path or known "
                                    "drift added by the change it excuses is granting yourself an exception (AGENTS.md rule 8): "
                                    "the owner adds it, in a change of its own or by merging over this failure")
                else:
                    notes.append(f"{MAP_FILE}: this change adds or alters [[{kind}]] {e}; review it")
            for e in sorted(before - after):
                notes.append(f"{MAP_FILE}: this change removes or alters [[{kind}]] {e}; "
                             "files the base's entry covers are still judged by it here")
    for num, governed in sorted((decisions or {}).items()):
        hit = sorted({p for _, p in changed for g in governed if not p.endswith(".md")
                      and (p == g.rstrip("/") or (g.endswith("/") and p.startswith(g)))})
        if hit:
            notes.append(f"decision {num} governs {', '.join(hit[:3])}: check that it still holds")
    return problems, notes


def session_problems(root: pathlib.Path, base: str, head: str, configuration: str | None, env: dict | None) -> list[str]:
    """Decision 0079: a commit that changes a file names the session that made it, in a line that the base's configuration gives.
    Without a configuration in the base, nothing is asked."""
    if configuration is None:
        return []
    # Loaded here and not above: the metrics job starts this file for `jobs` with no other file beside it. And CI starts
    # it with -I, which leaves its folder out.
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    try:
        import sessions
    finally:
        sys.path.pop(0)
    try:
        starts = sessions.starts_of(configuration)
        found = sessions.unnamed(root, base, head, starts, env)
    except sessions.Unusable as err:
        raise CannotRun(str(err)) from err
    lines = " or ".join(f"`{start}NAME`" for start in starts)
    return [f"commit {commit.ident} ({commit.title}) names no session: its message needs the line {lines}" for commit in found]


RECORD = re.compile(r"decisions/\d{4}-[\w-]+\.md")
AMENDED_NOTE = re.compile(r"^\[Amended by \d{4}\]\([^)\n]*\)[^\n]*$", re.M)
ACCEPTANCE = re.compile(r"^## Acceptance$.*?(?=^## |\Z)", re.M | re.S)


def text_and_acceptance(record: str) -> tuple[str, str]:
    """The text of a decision record that an acceptance rests on, and its Acceptance section, which says who read it and at which
    commit. Its header is in neither, and nor is a note that another record amends it: both change while the decision stays the same.
    White space is all one, so a line may break elsewhere.
    A section below the acceptance is text like any other, because an amendment that stands there changes the decision."""
    body = re.sub(r"\A---\n.*?\n---\n", "", record.replace("\r\n", "\n"), count=1, flags=re.S)
    accepted = ACCEPTANCE.search(body)
    text = body if accepted is None else body[:accepted.start()] + body[accepted.end():]
    return " ".join(AMENDED_NOTE.sub("", text).split()), accepted[0] if accepted else ""


def unread_record(path: str, before: str | None, now: str | None, at) -> str | None:
    """What is wrong with a change that accepts a record, or alters one that main has accepted. A review counts for the version it
    read (decision 0054), so the Acceptance section must name a commit that holds the very text the record has now. `before` is the
    record on main as it is now, not where the change branched off: it may have been accepted since. The caller has to give that one. `at` gives a file at a commit, or
    None if there is no such file or no such commit: a number in that section need not be a commit at all."""
    accepted = front_matter(before or "").get("status") == "accepted"
    if not accepted and front_matter(now or "").get("status") != "accepted":
        return None
    text, acceptance = text_and_acceptance(now or "")
    if accepted and text == text_and_acceptance(before or "")[0]:
        return None
    for commit in sorted(set(re.findall(r"\b[0-9a-f]{7,40}\b", acceptance))):
        held = at(commit, path)
        if held is not None and text_and_acceptance(held)[0] == text:
            return None
    does = "this change accepts the record" if not accepted else \
        "main has accepted this record and this change " + ("removes it" if now is None else "alters its text")
    return f"{path}: {does}, but no commit that its Acceptance section names holds this text"


def git(root: pathlib.Path, *args: str, ok_codes=(0,), env: dict | None = None) -> bytes:
    try:
        done = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=root, capture_output=True, env=env)
    except OSError as err:
        raise CannotRun(f"git could not be started: {err}") from err
    if done.returncode not in ok_codes:
        raise CannotRun(f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


USES_LINE = re.compile(r"(\s*(?:-\s+)?uses:\s*)([\w.-]+/[\w./-]+)@([\w.-]+)(\s+#\s*[\w. -]+)?\s*")
RUNNER_LINE = re.compile(r"(\s*(?:-\s+)?(?:runs-on|os):\s*|\s*if:\s*matrix\.os\s*==\s*')"
                         r"(ubuntu|windows|macos)-([0-9][0-9.]*)('?)\s*")
# A toolchain a setup step installs at a pinned version: the same key, the same quoting, only the
# version number moved. An expression or an unquoted value is not a pin this can vouch for.
TOOLCHAIN_LINE = re.compile(r"(\s*(?:-\s+)?[a-z][a-z0-9-]*-version:\s*)(['\"])([0-9]+(?:\.[0-9]+)*)\2\s*")


def _same_pin(old: str, new: str) -> bool:
    """Whether two lines pin the same thing at another version: the same action from the same owner
    and repository with only its ref and version comment changed, the same kind of runner of the same
    system with only its version changed, or the same toolchain key with only its pinned version
    number changed."""
    a, b = USES_LINE.fullmatch(old), USES_LINE.fullmatch(new)
    if a and b:
        # The new version is a full commit, never a branch or tag that can move after review.
        return a.group(1) == b.group(1) and a.group(2) == b.group(2) and not a.group(2).startswith(".") \
            and re.fullmatch(r"[0-9a-f]{40}", b.group(3)) is not None
    a, b = RUNNER_LINE.fullmatch(old), RUNNER_LINE.fullmatch(new)
    if a and b:
        return (a.group(1), a.group(2), a.group(4)) == (b.group(1), b.group(2), b.group(4))
    a, b = TOOLCHAIN_LINE.fullmatch(old), TOOLCHAIN_LINE.fullmatch(new)
    return bool(a and b) and (a.group(1), a.group(2)) == (b.group(1), b.group(2))


def pin_lines_only(paths: list[str], patch: str, judging_allowed: bool = False) -> bool:
    """Whether a change only moves pinned versions in workflows: what an automatic update of pinned
    versions changes, and nothing a document describes. Each removed line must be replaced, in the same
    place, by one line pinning the same thing at another version; no line is only added or only removed."""
    if not paths or any(not re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", p) for p in paths):
        return False
    # Moving a pin of a file that judges changes is a change to how changes are judged: on a pull request it fails
    # like any other, so the owner merges it. Only once on main (judging_allowed) is it taken for a pin update, so a
    # merged update does not turn main red.
    if not judging_allowed and any(is_judging(p) for p in paths):
        return False
    hunks: list[tuple[list[str], list[str]]] = []
    with_hunks: set[str] = set()
    current = None
    header = False  # between a file's `diff` line and its first hunk, where `---` and `+++` name the file
    for line in patch.replace("\r\n", "\n").split("\n"):
        if line.startswith("diff --git a/"):
            rest = line[len("diff --git a/"):]
            half = (len(rest) - 3) // 2  # without renames both names are the same: a/P b/P
            if rest[half:half + 3] != " b/" or rest[:half] != rest[half + 3:]:
                return False
            current, header = rest[:half], True
        elif line.startswith(("diff ", "Binary files ", "GIT binary patch")):
            return False  # another kind of diff, or bytes no line can show
        elif line.startswith("@@"):
            if current is None:
                return False
            header = False
            with_hunks.add(current)
            hunks.append(([], []))
        elif header:
            if line.startswith(("new file", "deleted file", "rename", "similarity", "old mode", "new mode", "copy ")):
                return False
        elif line[:1] in ("+", "-"):
            if not hunks:
                return False
            hunks[-1][0 if line[0] == "-" else 1].append(line[1:])
    if set(paths) != with_hunks:
        return False  # every changed file must show its change as lines
    return bool(hunks) and all(len(old) == len(new) and old and all(_same_pin(o, n) for o, n in zip(old, new))
                               for old, new in hunks)


def _yaml_reader():
    """A YAML parser, so that a workflow is read as GitHub reads it: anchors, aliases, tags, escapes, flow style,
    explicit keys and block scalars all resolved. CI installs the wheel kept in .github/vendor/, checked by its hash, with no
    package index (.github/yaml-reader.txt); without it the guard cannot run, which is never a pass."""
    try:
        from ruamel.yaml import YAML
    except ImportError:
        raise CannotRun("no YAML reader: install the version .github/yaml-reader.txt pins (ruamel.yaml)") from None
    reader = YAML(typ="safe", pure=True)
    reader.allow_duplicate_keys = False
    return reader


def workflow_view(text: str) -> tuple[set[str], bool]:
    """The ids and names of a workflow's jobs, and whether its token may post checks or statuses. Raises ValueError
    when the text is not a workflow this can read."""
    try:
        data = _yaml_reader().load(text)
    except CannotRun:
        raise
    except Exception as err:  # noqa: BLE001 - any text the parser refuses is a workflow nobody can vouch for
        raise ValueError(f"not readable as YAML: {type(err).__name__}") from None
    if not isinstance(data, dict):
        raise ValueError("not a mapping")
    jobs = data.get("jobs", {})
    if not isinstance(jobs, dict):
        raise ValueError("jobs is not a mapping")
    found = set()
    writes = _writes_status(data.get("permissions"))
    for job_id, job in jobs.items():
        found.add(str(job_id))
        if not isinstance(job, dict):
            raise ValueError(f"job {job_id!r} is not a mapping")
        if "name" in job:
            if not isinstance(job["name"], str):
                raise ValueError(f"job {job_id!r} has a name that is not text")
            found.add(job["name"])
        writes = writes or _writes_status(job.get("permissions"))
    return found, writes


def _writes_status(permissions) -> bool:
    if isinstance(permissions, str):
        return permissions.strip() == "write-all"
    if isinstance(permissions, dict):
        return any(str(k).strip() in ("checks", "statuses") and str(v).strip() == "write" for k, v in permissions.items())
    return False


def could_be(written: str, name: str) -> bool:
    """Whether a job name as written could be shown as `name`: exactly, with matrix values GitHub adds after a
    plain name, or, when GitHub computes it, by any text in the places it does not fix."""
    # Compared without regard to letter case, in case a required check's name is matched that way.
    written, name = written.casefold(), name.casefold()
    if "${{" not in written:
        return written == name or name.startswith(written + " (")
    parts = re.split(r"\$\{\{.*?\}\}", written, flags=re.S)
    return re.fullmatch(".*".join(re.escape(p) for p in parts), name, flags=re.S) is not None


def job_clashes(workflows: dict[str, str], own: str, names: set[str]) -> list[str]:
    """Other workflows that define a job that could be shown under one of `names`, whose token could post a check
    or a status of any name, or that cannot be read. The repository's default token can only read, so a workflow
    needs one of those permissions written out to post one."""
    found = []
    for path, text in sorted(workflows.items()):
        if path == own:
            # The judging workflow itself, as the change has it: if it also ran on an event that runs the change's
            # own copy (pull_request, workflow_run and the like), that copy could pass under the protected name.
            try:
                data = _yaml_reader().load(text)
                events = data.get("on", data.get(True)) if isinstance(data, dict) else None
                names_of = set(events) if isinstance(events, dict) else {events} if isinstance(events, str) else set(events or [])
            except CannotRun:
                raise
            except Exception as err:  # noqa: BLE001
                found.append(f"{own} cannot be read as a workflow ({err})")
                continue
            push = events.get("push") if isinstance(events, dict) else None
            if not names_of <= {"pull_request_target", "push"}:
                found.append(f"{own} as the change has it runs on {sorted(map(str, names_of))}: only pull_request_target and push "
                             "keep the change's own copy from running under its name")
            elif "push" in names_of and push != {"branches": ["main"]}:
                # A push to any other branch would run the branch's own copy under the protected name.
                found.append(f"{own} as the change has it runs on pushes other than to main: a branch's own copy could run "
                             "under its name")
            continue
        try:
            jobs, writes = workflow_view(text)
        except ValueError as err:
            found.append(f"{path} cannot be read as a workflow ({err}), so a job in it could take {own}'s name")
            continue
        for written in sorted(jobs):
            for name in sorted(names):
                if could_be(written, name):
                    found.append(f"{path} defines a job {written!r} that could be shown as {name!r}, as {own} names its job: "
                                 "a required check of that name could be passed by it")
        if writes:
            found.append(f"{path} gives its token permission to post checks or statuses: it could post one named as {own}'s job")
    return found


def tree_repo(root: pathlib.Path, head: str) -> Repo:
    """The files of a commit, read as git objects from the trusted repository at root, never written out: no git
    runs in a folder the commit controls, so nothing in it (a planted `config`, `HEAD` or hooks) is read as git's
    own, and `.gitattributes` does not apply (`export-ignore` cannot hide a file). Links and submodules are left
    out; only regular files are read."""
    listing = git(root, "ls-tree", "-r", "-z", "--full-tree", head).decode("utf-8").split("\0")
    blobs = {}
    for entry in listing:
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        mode, kind, sha = meta.split()
        if kind == "blob" and mode in ("100644", "100755") and not SKIPPED_PARTS & set(path.split("/")):
            blobs[path] = sha
    texts = {}
    if blobs:
        done = subprocess.run(["git", "cat-file", "--batch"], cwd=root, capture_output=True,
                              input="".join(sha + "\n" for sha in blobs.values()).encode("ascii"))
        if done.returncode != 0:
            raise CannotRun(f"the files of {head} could not be read from git")
        out, at = done.stdout, 0
        for path in blobs:
            header_end = out.index(b"\n", at)
            size = int(out[at:header_end].split()[2])
            texts[path] = out[header_end + 1:header_end + 1 + size]
            at = header_end + 1 + size + 1
    return TreeRepo(root, sorted(texts), None, {}, texts)


class TreeRepo(Repo):
    """A Repo whose files are a commit's blobs, held in memory and decoded only when read, as a file on disk is."""

    def __init__(self, root, files, overlay, cache, blobs):
        super().__init__(root, files, overlay, cache)
        self.blobs = blobs

    def read(self, rel: str) -> str:
        if rel in self.overlay:
            return super().read(rel)
        if rel not in self._cache:
            if rel not in self.blobs:
                raise FileNotFoundError(rel)
            self._cache[rel] = self.blobs[rel].decode("utf-8").replace("\r\n", "\n")
        return self._cache[rel]

    def changed(self, edits: dict) -> "TreeRepo":
        return TreeRepo(self.root, self._base, {**self.overlay, **edits}, self._cache, self.blobs)


def head_workflows(root: pathlib.Path, head: str) -> dict[str, str]:
    # Every file whose path is a workflow's in any letter case: a disk or a reader that ignores case may take it for one.
    listing = git(root, "ls-tree", "-r", "--name-only", "-z", "--full-tree", head).decode("utf-8").split("\0")
    return {p: git(root, "show", f"{head}:{p}").decode("utf-8", "replace") for p in listing
            if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", p, flags=re.IGNORECASE)}


def pins_only(root: pathlib.Path, base: str, head: str, env: dict | None = None, judging_allowed: bool = False) -> bool:
    merge_base = git(root, "merge-base", base, head, env=env).decode().strip()
    names = git(root, "diff", "--no-renames", "--name-only", "-z", merge_base, head, env=env).decode("utf-8").split("\0")
    patch = git(root, "diff", "--no-renames", "-U0", "--no-color", merge_base, head, env=env).decode("utf-8", "replace")
    return pin_lines_only([n for n in names if n], patch, judging_allowed)


def diff(root: pathlib.Path, base: str, head: str | None, pr_body: str | None,
         env: dict | None = None) -> tuple[list[str], list[str]]:
    for rev in (base, head):
        if rev is not None and (not rev.strip() or re.fullmatch(r"0+", rev)):
            raise CannotRun(f"no usable revision given ({rev!r})")
    head_rev = head or "HEAD"

    def git(root, *args):  # noqa: F811 - the module's git, with this call's environment
        return globals()["git"](root, *args, env=env)

    def verified_commit(rev: str, what: str) -> str:
        try:
            return git(root, "rev-parse", "--verify", "--quiet", rev + "^{commit}").decode().strip()
        except CannotRun:
            raise CannotRun(f"the {what} {rev} is not in this repository's history. If the branch was force-pushed, "
                            "the commits it replaced are gone and the change cannot be judged: judge it by hand") from None

    base = verified_commit(base, "base")
    head_rev = verified_commit(head_rev, "head")
    if head is not None:
        head = head_rev
    try:
        merge_base = git(root, "merge-base", base, head_rev).decode().strip()
    except CannotRun:
        merge_base = ""
    if not merge_base:
        raise CannotRun(f"{base} and {head_rev} have no common ancestor, so there is no change to judge")
    names = git(root, "diff", "--no-renames", "--name-status", "-z", merge_base, *([head] if head else []))
    fields = names.decode("utf-8").split("\0")
    changed = [(fields[i][0], fields[i + 1]) for i in range(0, len(fields) - 1, 2)]
    if head is None:
        extra = git(root, "ls-files", "-z", "-o", "--exclude-standard").decode("utf-8").split("\0")
        changed += [("A", n) for n in extra if n]

    def at(rev: str | None, path: str) -> str | None:
        if rev is None:
            p = root / path
            return p.read_bytes().decode("utf-8", "replace") if p.is_file() else None
        out = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=root, capture_output=True, env=env)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None

    # A document deleted or renamed away is not a document brought up to date: it must still be there.
    def regular_at_head(path: str) -> bool:
        if head is None:
            p = root / path
            return p.is_file() and not p.is_symlink()
        listed = git(root, "ls-tree", head_rev, "--", path).decode("utf-8", "replace").split()
        return bool(listed) and listed[0] in ("100644", "100755")

    # A document deleted, renamed away, emptied or replaced by a link is not a document brought up to date.
    docs_changed = {p for _, p in changed if p.endswith(".md") and at(head, p) is not None and regular_at_head(p)
                    and substance(at(head, p)).strip() and substance(at(merge_base, p)) != substance(at(head, p))}
    log = git(root, "log", "--format=%B%x00", f"{merge_base}..{head_rev}").decode("utf-8", "replace")
    messages = [m for m in log.split("\0") if m.strip()]
    head_text = at(head, MAP_FILE)
    if head_text is None:
        raise CannotRun(f"{MAP_FILE} does not exist in the change: it branched off before the map was added. "
                        "Merge the branch it goes into (main) into it, and it can be judged")
    # The map as the change found it: its merge-base with the base, so that a change behind main is not blamed
    # for map entries main has gained since it branched.
    base_text = at(merge_base, MAP_FILE)
    main_text = at(base, MAP_FILE)  # and the map where it goes now, whose rules bind it too
    try:
        head_map = load_map(head_text)
        base_map = load_map(base_text) if base_text is not None else None
        main_map = load_map(main_text) if main_text is not None else None
    except tomllib.TOMLDecodeError as err:
        raise CannotRun(f"{MAP_FILE} cannot be read: {err}") from err
    decisions = {}
    head_repo = Repo(root) if head is None else None
    listing = git(root, "ls-tree", "-r", "--name-only", "-z", head_rev, "decisions/").decode("utf-8").split("\0")
    for path in listing:
        if re.fullmatch(r"decisions/\d{4}-[\w-]+\.md", path or ""):
            text = head_repo.read(path) if head_repo and head_repo.exists(path) else at(head_rev, path)
            decisions[path.split("/")[1][:4]] = front_matter(text or "").get("governs", [])
    head_files = [f for f in git(root, "ls-tree", "-r", "--name-only", "-z", head_rev).decode("utf-8").split("\0") if f]
    if head is None:
        head_files = Repo(root).files
    approval = None
    if pr_body is not None and head is not None:
        approval = owner_rule_review(OWNER_RULE_REVIEWS, merge_base, head, base_text, main_text, head_text)
        if approval and front_matter(at(base, approval) or "").get("status") != "accepted":
            approval = None
    problems, notes = judge_change(changed, docs_changed, messages, base_map, head_map, decisions, head_files, main_map, approval)
    problems += session_problems(root, base, head_rev, at(base, SESSION_LINES), env)
    unread = [unread_record(path, at(base, path), at(head, path), at) for _, path in changed if RECORD.fullmatch(path)]
    problems += [each for each in unread if each]
    if pr_body is not None:
        problems += report_problems(pr_body)
        if numbers := closed_issues(pr_body):
            documents = {path: (at(merge_base, path) or "", at(head, path) or "") for path in head_files if path.endswith(".md")}
            more = issue_problems(numbers, documents, messages)
            problems, notes = problems + more[0], notes + more[1]
    return problems, notes


def as_main_will_see_it(root: pathlib.Path, base: str, head: str, env: dict | None = None) -> tuple[str, list[str]]:
    """Why this change has to be judged once more as main will see it, or nothing, and what is wrong with it then.

    A pull request is compared with the commit where it left main. If it was built on another open pull request, that one's
    documents count for it too. When the other one is merged first, main sees only the rest, and fails there (issue 503).
    The same happens after that merge: the two have several commits in common, and git compares with one of them.
    So main is put together here as it will be before and after, in commits that no branch points to, and judged like a push.
    Before a second push, origin still holds this branch as it was pushed before. That is this change, and no other one."""
    def ask(*args, ok_codes=(0,)) -> list[str]:
        return git(root, *args, ok_codes=ok_codes, env=env).decode("utf-8", "replace").splitlines()

    head = ask("rev-parse", "--verify", head + "^{commit}")[0]
    known = [line.split(" ", 1) for line in ask("for-each-ref", f"--merged={head}", f"--no-merged={base}",
                                                "--format=%(objectname) %(refname:lstrip=3)", "refs/remotes/origin")]
    standing = ask("rev-parse", "--quiet", "--verify", "HEAD^{commit}", ok_codes=(0, 1)) == [head]
    own = ask("symbolic-ref", "--quiet", "HEAD", ok_codes=(0, 1)) if standing else []
    held = {name: commit for commit, name in known if commit != head and f"refs/heads/{name}" not in own}
    if held:
        why = f"it holds {', '.join(sorted(held))}, not merged yet"
    elif len(ask("merge-base", "--all", base, head)) > 1:
        why = "it was built on branches that have been merged since"
    else:
        return "", []
    before = after = base
    for commit in [*(ask("merge-base", "--independent", *held.values()) if held else []), head]:
        tree, *clashing = ask("merge-tree", "--write-tree", "--no-messages", "--name-only", after, commit, ok_codes=(0, 1))
        if clashing:
            raise CannotRun(f"this change can't be judged as main will see it: {why}, and git can't merge {commit} by itself "
                            f"({', '.join(sorted(set(clashing)))})")
        before, after = after, ask("-c", "user.name=check_docs", "-c", "user.email=check_docs@example.invalid", "commit-tree", tree,
                                   "-p", after, "-p", commit, "-m", "main as it will be")[0]
    return why, as_merged(*diff(root, before, after, None, env=env))[0]


# ---------------------------------------------------------------------------
# The self-test: every check must be seen to fail.


def _edit(repo: Repo, path: str, old: str, new: str) -> dict:
    text = repo.read(path)
    if old not in text:
        raise AssertionError(f"self-test: {path} no longer contains {old!r}; update the planted fault")
    return {path: text.replace(old, new, 1)}


def planted_faults(repo: Repo) -> list[tuple[object, str, dict]]:
    """(check, what is planted, the edit). Each edit is made to the real files, in memory."""
    first_tool = repo.glob("tools/host.py")[0]
    return [
        (docs_map_covers_every_file, "a new tool no rule covers", {"tools/new_helper.py": '"""x"""\n'}),
        (docs_map_covers_every_file, "a rule naming a document that does not exist",
         _edit(repo, MAP_FILE, 'docs = ["conformance/README.md"', 'docs = ["conformance/MISSING.md"')),
        (docs_map_covers_every_file, "a rule whose pattern matches nothing",
         _edit(repo, MAP_FILE, '"tools/host.py"', '"tools/host.py", "tools/no_such_tool.py"')),
        (docs_usage_matches_the_parser, "a new flag the usage line does not show",
         _edit(repo, "tools/status.py", 'ap.add_argument("--json", action="store_true")',
               'ap.add_argument("--json", action="store_true")\n    ap.add_argument("--since")')),
        (docs_usage_matches_the_parser, "a flag removed from the parser and still shown",
         _edit(repo, "tools/status.py", 'ap.add_argument("--json", action="store_true")', 'pass')),
        (docs_usage_matches_the_parser, "a new subcommand the usage lines do not show",
         _edit(repo, first_tool, 'two = sub.add_parser("conclude")', 'sub.add_parser("replan")\n    two = sub.add_parser("conclude")')),
        (docs_usage_matches_the_parser, "a tool declaring another encoding",
         {"tools/status.py": "# coding: raw_unicode_escape\n" + repo.read("tools/status.py")}),
        (docs_usage_matches_the_parser, "an encoding line after a bare carriage return",
         {"tools/status.py": "\r# coding: raw_unicode_escape\n" + repo.read("tools/status.py")}),
        (docs_usage_matches_the_parser, "a flag built at run time",
         _edit(repo, "tools/status.py", 'ap.add_argument("--json", action="store_true")',
               'ap.add_argument("--" + str(len("json")), action="store_true")')),
        (docs_commands_name_real_flags, "a workflow using a flag the tool does not have",
         _edit(repo, ".github/workflows/checks.yml", "tools/kernel_differential.py --rounds", "tools/kernel_differential.py --round")),
        (docs_commands_name_real_flags, "a document naming a subcommand the tool does not have",
         {"docs/probe.md": "Run `tools/host.py replan --out x` first.\n"}),
        (docs_commands_name_real_flags, "a document naming a tool that is gone",
         {"docs/probe.md": "Run `python tools/gone_tool.py` first.\n"}),
        (docs_every_tool_is_listed, "a tool with no row", {"tools/new_helper.py": '"""x"""\n'}),
        (docs_every_tool_is_listed, "a row for a tool that is gone", {"tools/keep.py": None}),
        (docs_decision_index_matches_the_records, "an index title that differs from the record",
         _edit(repo, "decisions/README.md", "| Decisions are first-class nodes |", "| Decisions are nodes |")),
        (docs_decision_index_matches_the_records, "an owner-direction record shown without it",
         _edit(repo, "decisions/README.md", "| Decisions are first-class nodes | proposed, owner direction |",
               "| Decisions are first-class nodes | proposed |")),
        (docs_decision_index_matches_the_records, "an amended record that does not link back",
         _edit(repo, "decisions/0024-separation-is-graded-not-enforced.md",
               "0031-an-agreement-after-a-real-change-keeps-its-grade-up-to-a-limit.md", "0031.md")),
        (docs_decision_index_matches_the_records, "a governed path that does not exist",
         _edit(repo, "decisions/0026-the-first-host-and-status-are-stage-0-helpers.md", "  - tools/host.py\n", "  - tools/hosts.py\n")),
        (docs_decision_index_matches_the_records, "a mention of a decision that does not exist",
         {"docs/probe.md": "As decision " + "0999 says.\n"}),  # split so this line does not name it
        (docs_links_and_anchors_resolve, "a heading renamed under its links",
         _edit(repo, "ARCHITECTURE.md", "## 6. Reproducibility", "## 6. Reproducing results")),
        (docs_named_paths_exist, "a document naming a file that is gone", {"docs/probe.md": "See `tools/gone_tool.py`.\n"}),
        (docs_named_paths_exist, "an absent path that now exists", {"tools/widthcheck": "x\n"}),
        (docs_named_paths_exist, "a file under a top-level directory that is gone",
         {"docs/probe.md": "See `olddir/tool.py`.\n"}),
        (docs_protocol_matches_the_schemas, "a schema the table does not list", {"protocol/new.schema.json": "{}\n"}),
        (docs_protocol_matches_the_schemas, "a capability with no row",
         _edit(repo, "protocol/common.schema.json", '"store.blob"', '"store.blob", "store.list"')),
        (docs_protocol_matches_the_schemas, "a message kind with no worked example",
         _edit(repo, "docs/writing-a-provider.md", '{"type":"shutdown"}', '{"type": "stop"}')),
        (docs_kit_index_matches_the_kit, "a kit file the index does not list", {"conformance/vectors/new.json": "{}\n"}),
        (docs_kit_index_matches_the_kit, "a kind of scenario with no section",
         _edit(repo, "conformance/README.md", "### Acts scenarios", "### Act scenarios")),
        (docs_counts_match_the_repository, "a scenario added and not counted",
         {"conformance/kernel/acts/zz-probe.json": "{}\n"}),
        (docs_counts_match_the_repository, "a model added and not counted",
         {"spec/probe/expected.json": '{"cases": []}\n'}),
        (docs_every_check_is_listed, "a check missing from docs/gap-checks.md",
         _edit(repo, "docs/gap-checks.md", "`docs_counts_match_the_repository`", "`docs_counts`")),
    ]


# What each planted fault must be reported as, so that a check cannot pass the self-test by failing
# for some other reason.
EXPECTED = {
    "a new tool no rule covers": "tools/new_helper.py: no rule",
    "a rule naming a document that does not exist": "names conformance/MISSING.md",
    "a rule whose pattern matches nothing": "pattern tools/no_such_tool.py matches no file",
    "a new flag the usage line does not show": "flag --since of `status.py` is not shown",
    "a flag removed from the parser and still shown": "shows flag --json, which the tool does not define",
    "a new subcommand the usage lines do not show": "subcommand 'replan' is not shown",
    "a flag built at run time": "cannot be read without running the tool",
    "a tool declaring another encoding": "cannot be read as Python is",
    "an encoding line after a bare carriage return": "cannot be read as Python is",
    "a workflow using a flag the tool does not have": "checks.yml:",
    "a document naming a subcommand the tool does not have": "has no subcommand 'replan'",
    "a document naming a tool that is gone": "names tools/gone_tool.py, which does not exist",
    "a tool with no row": "does not list tools/new_helper.py",
    "a row for a tool that is gone": "lists keep.py, which is not in tools/",
    "an index title that differs from the record": "the title of 0001 reads",
    "an owner-direction record shown without it": "the status of 0001 reads 'proposed'",
    "an amended record that does not link back": "is amended by 0031",
    "a governed path that does not exist": "governs tools/hosts.py",
    "a mention of a decision that does not exist": "names decision " "0999",  # split so this line does not name it
    "a heading renamed under its links": "#6-reproducibility",
    "a document naming a file that is gone": "names `tools/gone_tool.py`",
    "an absent path that now exists": "tools/widthcheck is listed as absent but now exists",
    "a file under a top-level directory that is gone": "names `olddir/tool.py`",
    "a schema the table does not list": "does not list protocol/new.schema.json",
    "a capability with no row": "no row for store.list",
    "a message kind with no worked example": "worked example of a 'shutdown' message",
    "a kit file the index does not list": "does not list `vectors/new.json`",
    "a kind of scenario with no section": "no '### Acts scenarios' section",
    "a scenario added and not counted": "scenarios in conformance/kernel/",
    "a model added and not counted": "models with an expected.json in spec/",
    "a check missing from docs/gap-checks.md": "does not list `docs_counts_match_the_repository`",
}


def _diff_cases(doc_map: dict) -> list[tuple[str, str | None, tuple]]:
    """(what, None if it must pass or what it must be reported as, arguments of judge_change)."""
    reason = "only a comment was reworded, and no behaviour or flag changed at all"
    host_docs = next(r for r in doc_map["rule"] if "tools/host.py" in r["code"])["docs"]
    exempting = {**doc_map, "rule": [r for r in doc_map["rule"] if "tools/host.py" not in r["code"]],
                 "exempt": doc_map["exempt"] + [{"paths": ["tools/host.py"], "why": "planted by the self-test"}]}
    host = [("M", "tools/host.py")]
    missing = "rule host: tools/host.py changed, and none of"
    return [
        ("code changed, no document", missing, (host, set(), [], doc_map, doc_map)),
        ("code changed with its document", None, (host, {host_docs[0]}, [], doc_map, doc_map)),
        ("code changed, an unrelated document", missing, (host, {"CONTRIBUTING.md"}, [], doc_map, doc_map)),
        ("code changed, waived with a reason", None, (host, set(), [f"Fix\n\nDocs-unchanged: host: {reason}\n"], doc_map, doc_map)),
        ("waived with too short a reason", "is too short", (host, set(), ["Docs-unchanged: host: typo"], doc_map, doc_map)),
        ("waived for a rule that does not exist", None,
         (host, {host_docs[0]}, [f"Docs-unchanged: nosuchrule: {reason}"], doc_map, doc_map)),
        ("waived for a rule nothing triggered", None,
         (host, {host_docs[0]}, [f"Docs-unchanged: encoding: {reason}"], doc_map, doc_map)),
        ("a waiver for a rule that does not exist does not waive another", missing,
         (host, set(), [f"Docs-unchanged: hosts: {reason}"], doc_map, doc_map)),
        ("a waiver line written wrongly", missing, (host, set(), [f"Docs-Unchanged host because {reason}"], doc_map, doc_map)),
        ("a waiver not at the start of its line", missing, (host, set(), [f"see: Docs-unchanged: host: {reason}"], doc_map, doc_map)),
        ("old mistakes in history, where no waiver is needed", None,
         ([("M", "README.md")], {"README.md"}, ["Docs-unchanged: host: typo", "Docs unchanged on purpose",
                                                "Docs-unchanged: host"], doc_map, doc_map)),
        ("a new file no rule covers", "newdir/tool.py: no rule", ([("A", "newdir/tool.py")], set(), [], doc_map, doc_map)),
        ("an exemption added in the same change", missing, (host, set(), [], doc_map, exempting)),
        ("a new file exempted by the change that adds it", "this change exempts it",
         ([("A", "newdir/tool.py")], set(), [], doc_map,
          {**doc_map, "exempt": doc_map["exempt"] + [{"paths": ["newdir/*"], "why": "planted by the self-test"}]})),
        ("an exemption's reason reworded", None,
         ([("M", "README.md")], {"README.md"}, [], doc_map,
          {**doc_map, "exempt": [{**e, "why": e["why"] + " Reworded."} for e in doc_map["exempt"]]})),
        ("an exemption narrowed, judged by the files it exempts", None,
         ([("M", "README.md")], {"README.md"}, [], doc_map,
          {**doc_map, "exempt": [{**e, "paths": [p for p in e["paths"] if not p.endswith(".exit")]} for e in doc_map["exempt"]]},
          None, ["spec/runs/r/a.txt", "spec/runs/r/a.exit", "tools/host.py"])),
        ("an exemption widened, judged by the files it exempts", "this change exempts tools/host.py",
         ([("M", "README.md")], {"README.md"}, [], doc_map,
          {**doc_map, "exempt": [{**e, "paths": e["paths"] + ["tools/h*.py"]} for e in doc_map["exempt"]]},
          None, ["spec/runs/r/a.txt", "tools/host.py"])),
        ("the checker changed", "tools/check_docs.py: this change changes how changes are judged",
         ([("M", "tools/check_docs.py")], {"docs/gap-checks.md"}, [], doc_map, doc_map)),
        ("the reader of who made a commit changed", "tools/sessions.py: this change changes how changes are judged",
         ([("M", "tools/sessions.py")], {"records/README.md"}, [], doc_map, doc_map)),
        ("the words that name a session taken away", "records/sessions.toml: this change changes how changes are judged",
         ([("D", "records/sessions.toml")], {"records/README.md"}, [], doc_map, doc_map)),
        ("the workflow that runs the checker changed", ".github/workflows/docs.yml: this change changes how",
         ([("M", ".github/workflows/docs.yml")], {"docs/gap-checks.md"}, [], doc_map, doc_map)),
        ("a rule added", "adds or alters [[rule]]",
         ([("M", "README.md")], {"README.md"}, [], doc_map,
          {**doc_map, "rule": doc_map["rule"] + [{"id": "probe", "code": ["newdir/*"], "docs": ["README.md"], "why": "x"}]})),
        ("a rule removed", "removes or alters [[rule]]",
         ([("M", "README.md")], {"README.md"}, [], doc_map,
          {**doc_map, "rule": [r for r in doc_map["rule"] if r["id"] != "encoding"]})),
        ("a rule's documents changed", "alters [[rule]]",
         ([("M", "README.md")], {"README.md"}, [], doc_map,
          {**doc_map, "rule": [{**r, "docs": r["docs"] + ["README.md"]} if r["id"] == "host" else r for r in doc_map["rule"]]})),
        ("an absent path added by the change that names it", "adds or alters [[absent]]",
         ([("M", "README.md")], {"README.md"}, [], doc_map,
          {**doc_map, "absent": doc_map["absent"] + [{"path": "tools/gone.py", "why": "planted by the self-test"}]})),
        ("known drift added by the change it excuses", "adds or alters [[known]]",
         ([("M", "README.md")], {"README.md"}, [], doc_map,
          {**doc_map, "known": doc_map["known"] + [{"check": "x", "problem": "y", "why": "planted by the self-test"}]})),
        ("a rule of the change applies to a file new to it", "rule probe: newdir/tool.py changed",
         ([("A", "newdir/tool.py")], set(), [], doc_map,
          {**doc_map, "rule": doc_map["rule"] + [{"id": "probe", "code": ["newdir/*.py"], "docs": ["README.md"], "why": "x"}]})),
        ("a document alone", None, ([("M", "README.md")], {"README.md"}, [], doc_map, doc_map)),
    ]


def _git_case(problems: list[str]) -> None:
    """A throwaway repository judged end to end, through git."""
    if not shutil.which("git"):
        problems.append("self-test: git is not available, so the end-to-end case could not run (this is not a pass)")
        return
    # Nothing of the caller's git environment reaches the throwaway repository: run from a hook or
    # `rebase --exec`, GIT_DIR or GIT_INDEX_FILE would otherwise point these commands at the real one.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1"})

    def judge(*args):
        return diff(*args, env=env)

    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)

            def run(*args):
                git(root, "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
                    "-c", f"core.hooksPath={root / 'no-hooks'}", *args, env=env)

            def write(rel, text):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(text.encode("utf-8"))

            run("init", "-q", "-b", "main")
            write(MAP_FILE, '[[rule]]\nid = "a"\ncode = ["src/a.py"]\ndocs = ["docs/a.md"]\nwhy = "the guide describes it"\n')
            write("src/a.py", "x = 1\n")
            write("docs/a.md", "# A\n\nx is one.\n")
            run("add", "-A")
            run("commit", "-q", "-m", "start")
            base = git(root, "rev-parse", "HEAD", env=env).decode().strip()
            run("checkout", "-q", "-b", "work")
            write("src/a.py", "x = 2\n")
            write("docs/a.md", "# A\r\n\r\nx is one.\r\n")  # only line endings: not a change of substance
            run("add", "-A")
            run("commit", "-q", "-m", "change x")
            found, _ = judge(root, base, "HEAD", None)
            if not any("rule a:" in p for p in found):
                problems.append(f"self-test: a code change with only line endings changed in its document passed end to end: {found}")
            run("checkout", "-q", "-b", "gone", base)
            write("src/a.py", "x = 3\n")
            (root / "docs" / "a.md").unlink()
            run("add", "-A")
            run("commit", "-q", "-m", "change x, delete its guide")
            found, _ = judge(root, base, "HEAD", None)
            if not any("rule a:" in p for p in found):
                problems.append(f"self-test: a code change whose document was deleted passed as if the document were updated: {found}")
            for how in ("emptied", "replaced by a link"):
                run("checkout", "-q", "-B", "gone", base)
                write("src/a.py", "x = 4\n")
                (root / "docs" / "a.md").unlink()
                if how == "emptied":
                    write("docs/a.md", "")
                else:
                    try:
                        os.symlink("../README", root / "docs" / "a.md")
                    except (OSError, NotImplementedError):
                        continue  # this system cannot make links; the emptied case still runs
                run("add", "-A")
                run("commit", "-q", "-m", f"change x, guide {how}")
                found, _ = judge(root, base, "HEAD", None)
                if not any("rule a:" in p for p in found):
                    problems.append(f"self-test: a code change whose document was {how} passed as if the document were updated: {found}")
            run("checkout", "-q", "work")
            # A change behind main is judged against the map it started from: what main's map has gained since is not
            # its doing.
            run("checkout", "-q", "-B", "main-moved", base)
            write(MAP_FILE, (root / MAP_FILE).read_text(encoding="utf-8").replace('why = "the guide describes it"', 'why = "the guide, as main now words it, describes it"'))
            run("add", "-A")
            run("commit", "-q", "-m", "main gains a map entry")
            moved = git(root, "rev-parse", "HEAD", env=env).decode().strip()
            run("checkout", "-q", "-B", "behind", base)
            write("README.md", "# Readme\n\nA sentence.\n")
            run("add", "-A")
            run("commit", "-q", "-m", "an unrelated document")
            found, _ = judge(root, moved, "HEAD", "## Verified\n\nself-test ran.\n\n## Not verified\n\nnothing else here.\n")
            if any(MAP_FILE in p for p in found):
                problems.append(f"self-test: a change behind main was blamed for main's later map entries: {found}")
            run("checkout", "-q", "work")
            write("docs/a.md", "# A\n\nx is two.\n")
            found, _ = judge(root, base, None, "## Verified\n\nself-test ran.\n\n## Not verified\n\nnothing else here.\n")
            if found:
                problems.append(f"self-test: an uncommitted document change in the working tree was not seen: {found}")
            run("checkout", "-q", "--", "docs/a.md")
            run("commit", "-q", "--allow-empty", "-m", "x\n\nDocs-unchanged: a: the value is internal and no document states it anywhere")
            found, notes = judge(root, base, "HEAD", "no sections")
            if [p for p in found if "rule a" in p] or not any("author's own word" in n for n in notes):
                problems.append(f"self-test: a waiver in a commit message was not honoured and shown: {found} {notes}")
            if not any("Verified" in p for p in found):
                problems.append("self-test: a pull request description without its report passed")
            write("docs/b.md", "# B\n\nNot yet ([issue 7](https://example.invalid/issues/7)).\n")
            run("add", "-A")
            run("commit", "-q", "-m", "a page that names an open issue")
            named = git(root, "rev-parse", "HEAD", env=env).decode().strip()
            write("docs/a.md", "# A\n\nx is two now.\n")
            for head in (None, "HEAD"):
                if head:
                    run("commit", "-q", "-am", "say it")
                for word, want in (("Closes", ["docs/b.md:3"]), ("Part of", [])):
                    found, _ = judge(root, named, head, f"{word} #7.\n\n## Verified\n\nself-test ran.\n\n## Not verified\n\nnothing else here.\n")
                    if [place for p in found if p.startswith("issue 7: ") for place in re.findall(r"docs/\w+\.md:\d+", p)] != want or len(found) != len(want):
                        problems.append(f"self-test: a description with '{word} #7' gave {found}, and the place still naming it is {want or 'none'}")
            write("docs/b.md", "# B\n\nIt does now ([issue 7](https://example.invalid/issues/7)).\n")
            found, _ = judge(root, named, None, "Closes #7.\n\n## Verified\n\nself-test ran.\n\n## Not verified\n\nnothing else here.\n")
            if found:
                problems.append(f"self-test: a page whose sentence the change corrects was named all the same: {found}")
            run("checkout", "-q", "--", "docs/b.md")
            try:
                judge(root, "0" * 40, "HEAD", None)
                problems.append("self-test: a base of zeros was judged instead of refused")
            except CannotRun as err:
                if "no usable revision" not in str(err):
                    problems.append(f"self-test: a base of zeros was refused without saying so: {err}")
            try:
                judge(root, "1" * 40, "HEAD", None)
                problems.append("self-test: a base missing from the history (a force-push) was judged instead of refused")
            except CannotRun as err:
                if "not in this repository's history" not in str(err):
                    problems.append(f"self-test: a base missing from the history was refused without saying so: {err}")
            # A change that moves its own file from a rule to an exemption is still judged by the base's rule.
            run("checkout", "-q", "-b", "loosen", base)
            write(MAP_FILE, '[[exempt]]\npaths = ["src/a.py"]\nwhy = "the change exempts its own file"\n')
            write("src/a.py", "x = 3\n")
            run("add", "-A")
            run("commit", "-q", "-m", "exempt a")
            found, _ = judge(root, base, "HEAD", None)
            if not any("rule a:" in p for p in found):
                problems.append(f"self-test: a change was judged by the map it brings, not by its base's: {found}")
            # Decision 0079: a commit that changes a file names its session, from the moment main asks for it.
            run("checkout", "-q", "-B", "asks", base)
            write("records/sessions.toml", '[[names]]\nline = "Session"\nbefore = "at/"\n')
            run("add", "-A")
            run("commit", "-q", "-m", "main asks for sessions")
            asks = git(root, "rev-parse", "HEAD", env=env).decode().strip()
            for what, start, message, wanted in (
                    ("that names no session", asks, "words", True),
                    ("that names one", asks, "words\n\nSession: at/evening-7", False),
                    ("that names one in the words of the change, not of main", asks, "words\n\nSitting: evening-7", True),
                    ("older than the rule", base, "words", False)):
                run("checkout", "-q", "-B", "named", start)
                write("README.md", f"# Readme\n\nA commit {what}.\n")
                if "words of the change" in what:
                    write("records/sessions.toml", '[[names]]\nline = "Sitting"\nbefore = ""\n')
                run("add", "-A")
                run("commit", "-q", "-m", message)
                made = git(root, "rev-parse", "HEAD", env=env).decode().strip()
                later = ("merge", "-q", "--no-edit", asks) if start == base else ("commit", "-q", "--allow-empty", "-m", "nothing changed")
                for more in ("", f"before a {later[0]} that changes nothing itself"):
                    if more:
                        run(*later)
                    found, _ = judge(root, asks, "HEAD", None)
                    told = [p for p in found if "names no session" in p]
                    if len(told) != wanted or wanted and (made not in told[0] or "`Session: at/NAME`" not in told[0]
                                                          or "commit --amend" not in finding_advice(told[0], "diff")):
                        problems.append(f"self-test: a commit {what} {more} gave {told or 'no finding'}")
            run("checkout", "-q", "-B", "unreadable", asks)
            write("records/sessions.toml", "names = 1\n")
            run("commit", "-q", "-am", "main can no longer say it\n\nSession: at/evening-8")
            unreadable = git(root, "rev-parse", "HEAD", env=env).decode().strip()
            try:
                judge(root, unreadable, "HEAD", None)
                problems.append("self-test: a change was judged although main's records/sessions.toml cannot be read")
            except CannotRun as err:
                if "records/sessions.toml" not in str(err):
                    problems.append(f"self-test: an unreadable records/sessions.toml was refused without saying so: {err}")
            # Only lines pinning actions and runner images: what an automatic update changes.
            run("checkout", "-q", "-b", "pins", base)
            workflow = ".github/workflows/w.yml"
            write(workflow, "jobs:\n  a:\n    runs-on: ubuntu-24.04\n    steps:\n      - uses: a/b@1111 # v1\n      - run: x\n")
            run("add", "-A")
            run("commit", "-q", "-m", "workflow")
            pinned = git(root, "rev-parse", "HEAD", env=env).decode().strip()
            write(workflow, "jobs:\n  a:\n    runs-on: ubuntu-26.04\n    steps:\n      - uses: a/b@bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb # v2\n      - run: x\n")
            run("commit", "-q", "-am", "bump")
            if not pins_only(root, pinned, "HEAD", env=env):
                problems.append("self-test: a change of pinned versions only was not recognised as one")
            write(workflow, "jobs:\n  a:\n    runs-on: ubuntu-26.04\n    steps:\n      - uses: a/b@2222 # v2\n      - run: y\n")
            run("commit", "-q", "-am", "more")
            if pins_only(root, pinned, "HEAD", env=env):
                problems.append("self-test: a change of a command was taken for a change of pinned versions")

            # `second` was built on the open pull request `first`. It changes code, and only `first` changes a guide (issue 503).
            def commit(name: str, start: str, files: dict[str, str], *also: str) -> str:
                """A branch with one commit, and what it merges first. Where the two clash, its own side stays."""
                run("checkout", "-q", "-B", name, start)
                for each in also:
                    run("merge", "-q", "--no-edit", "-X", "ours", each)
                for path, text in files.items():
                    write(path, text)
                run("add", "-A")
                run("commit", "-q", "-m", name)
                return git(root, "rev-parse", "HEAD", env=env).decode().strip()

            two_guides = '[[rule]]\nid = "a"\ncode = ["src/a.py"]\ndocs = ["docs/a.md", "docs/b.md"]\nwhy = "both describe it"\n'
            start = commit("start", base, {MAP_FILE: two_guides, "docs/b.md": "# B\n\nx is a number.\n"})
            first = commit("first", start, {"docs/a.md": "# A\n\nx is one, as before.\n"})
            other = commit("other", start, {"docs/b.md": "# B\n\nx is a small number.\n"})
            moved = commit("moved", start, {"docs/b.md": "# B\n\nx is a whole number.\n"})
            clash = commit("clash", start, {"docs/a.md": "# A\n\nx is one, says main.\n"})
            crossed = commit("crossed", start, {"docs/a.md": "# A\n\nx is one, says another.\n"})
            code = {"src/a.py": "x = 5\n"}
            run("checkout", "-q", "-B", "merged", start)
            for each in (first, other):
                run("merge", "-q", "--no-ff", "--no-edit", each)
            merged = git(root, "rev-parse", "HEAD", env=env).decode().strip()
            one, two = "it holds argo/first, not merged yet", "it holds argo/first, argo/other, not merged yet"
            guided = {**code, "docs/b.md": "# B\n\nx is five.\n"}
            # The command is run as the hosted job runs it, but what it finds here must not get into that job's summary.
            plain = {key: value for key, value in env.items() if not key.startswith(("GITHUB_", "DODONA_"))}
            def told(name: str, onto: str, head: str, why: str, status: int, wanted: str) -> None:
                if judge(root, onto, head, None)[0]:
                    problems.append(f"self-test: a change {name} already fails by itself, so this case shows nothing")
                ran = subprocess.run([sys.executable, "-I", __file__, "diff", "--repo", str(root), "--base", onto, "--head", head],
                                     capture_output=True, env=plain)
                said = (ran.stdout + ran.stderr).decode("utf-8", "replace")
                if ran.returncode != status or wanted not in said or (f"as main will see it: {why}" in said) != bool(why):
                    problems.append(f"self-test: a change {name} isn't judged as main will see it: exit {ran.returncode}, {said.strip()!r}")

            for name, onto, head, why, status, wanted in (
                    ("built on another pull request", start, commit("second", first, code), one, 1, "rule a:"),
                    ("built on two others", start, commit("both", first, code, other), two, 1, "rule a:"),
                    ("built on another one, with main merged into it", moved, commit("newer", first, code, moved), one, 1, "rule a:"),
                    ("built on another one, with a guide of its own", start, commit("whole", first, guided), one, 0, "agree"),
                    ("built on two others, merged since", merged, commit("since", first, code, other), "it was built on branches that have been merged since", 1, "rule a:"),
                    ("built on nothing else", start, commit("alone", start, guided), "", 0, "agree"),
                    ("built on one that main can't take as it is", clash, commit("stuck", first, code), one, 2, "docs/a.md"),
                    ("built on two that clash with each other", start, commit("joined", first, code, crossed), "it holds argo/crossed, argo/first, not merged yet", 2, "docs/a.md")):
                for branch, at_commit in (("argo/first", first), ("argo/other", other), ("argo/crossed", crossed), ("argo/this-one", head)):
                    run("update-ref", f"refs/remotes/origin/{branch}", at_commit)
                run("checkout", "-q", "--detach", onto)  # where the hosted job stands
                told(name, onto, head, why, status, wanted)
            # Before a second push, origin still holds this branch as it was pushed first. That is the change itself, and no other one.
            for name, onto, pushed, then, why, status, wanted in (
                    ("pushed once before", start, commit("argo/again", start, {**code, "docs/a.md": "# A\n\nx is five.\n"}), {"src/a.py": "x = 6\n"}, "", 0, "agree"),
                    ("pushed once before and joined with main since", clash, commit("argo/again", start, {**code, "docs/a.md": "# A\n\nx is five.\n"}), None, "", 0, "agree"),
                    ("pushed once before, on another pull request", start, commit("argo/again", first, code), {"README.md": "# Again\n\nA sentence.\n"}, one, 1, "rule a:")):
                run("update-ref", "refs/remotes/origin/argo/again", pushed)
                run("checkout", "-q", "-B", "argo/again", pushed)
                if then is None:
                    run("merge", "-q", "--no-edit", "-X", "ours", onto)
                else:
                    commit("argo/again", pushed, then)
                told(name, onto, "HEAD", why, status, wanted)
            # Another branch counts all the same: one that ends where this one was pushed, and one that happens to be checked out.
            run("update-ref", "refs/remotes/origin/argo/copy", pushed)
            told("pushed once before, beside another branch at the same commit", start, "HEAD", "it holds argo/copy, argo/first, not merged yet", 0, "agree")
            for branch in ("again", "copy"):
                run("update-ref", "-d", f"refs/remotes/origin/argo/{branch}")
            behind = commit("second", first, code)
            run("checkout", "-q", "-B", "argo/first", first)
            told("judged while the other pull request is checked out", start, behind, one, 1, "rule a:")

            # A record that main has accepted keeps the text that was read, or names the commit where the new one was read (issue 509).
            def record(name: str, start: str, status: str, text: str, read_at: str = "", note: str = "", below: str = "") -> str:
                end = f"\n## Acceptance\n\nAccepted as written at `{read_at}`.\n" if status == "accepted" else ""
                return commit(name, start, {"decisions/0001-a.md":
                    f'---\nid: "0001"\nstatus: {status}\n---\n\n# 0001\n\n{note}## Decision\n\n{text}\n{end}{below}'})

            one = record("one", start, "proposed", "One rule.")
            two = record("two", one, "proposed", "Two rules.")
            taken = record("taken", one, "accepted", "One rule.", one)
            run("checkout", "-q", "-B", "gone", taken)
            run("rm", "-q", "decisions/0001-a.md")
            run("commit", "-q", "-m", "gone")
            gone = git(root, "rev-parse", "HEAD", env=env).decode().strip()
            amended = "[Amended by 0002](0002-b.md), once that record is accepted: the rule is another one.\n\n"
            more = "\n## Amendment\n\nA third rule.\n"
            three = record("three", one, "proposed", "One rule.", below=more)
            for name, onto, head, wrong in (
                    ("that accepts a record as it was read", one, taken, ""),
                    ("that accepts a record in a text nobody read", one, record("other-text", one, "accepted", "Two rules.", one), "this change accepts the record"),
                    ("that accepts a record and names no commit", one, record("no-commit", one, "accepted", "One rule.", "some commit"), "this change accepts the record"),
                    ("that accepts a record and names the commit only in a note", one, record("in-a-note", one, "accepted", "One rule.", "some commit", amended.replace("once that record is accepted", f"at `{one}`")), "this change accepts the record"),
                    ("that accepts a record and names what is no commit here", one, record("unknown", one, "accepted", "One rule.", f"{'f' * 40}, comment 8090266169"), "this change accepts the record"),
                    ("that alters an accepted record", taken, record("altered", taken, "accepted", "Two rules.", one), "this change alters its text"),
                    ("that alters an accepted record and names where that was read", taken, record("read-again", taken, "accepted", "Two rules.", two), ""),
                    ("that adds a section below the acceptance", taken, record("added", taken, "accepted", "One rule.", one, below=more), "this change alters its text"),
                    ("that adds one there and names where that was read", taken, record("added-read", taken, "accepted", "One rule.", three, below=more), ""),
                    ("that altered a record before main accepted it", taken, two, "this change alters its text"),
                    ("that removes an accepted record", taken, gone, "this change removes it"),
                    ("that notes on an accepted record that another one amends it", taken, record("noted", taken, "accepted", "One rule.", one, amended), ""),
                    ("that wraps a line of an accepted record", taken, record("wrapped", taken, "accepted", "One\nrule.", one), ""),
                    ("that alters a proposed record", one, two, "")):
                found = [each for each in judge(root, onto, head, None)[0] if each.startswith("decisions/0001-a.md: ")]
                if bool(found) != bool(wrong) or any(wrong not in each for each in found):
                    problems.append(f"self-test: a change {name} is judged wrongly: {found}")
    except CannotRun as err:
        problems.append(f"self-test: the end-to-end case could not run: {err}")


def self_test(repo: Repo | None = None, with_git: bool = True) -> list[str]:
    """With with_git False the end-to-end case, which starts git some forty times, is left out:
    tools/check_repo.py runs the rest, and CI runs the whole self-test as a step of its own."""
    repo = repo or Repo(ROOT)
    problems = []
    for check in CHECKS:
        if run_check(check, repo):
            problems.append(f"self-test: {check.__name__} is not clean on the repository as it is, so a planted fault proves nothing")
    try:
        faults = planted_faults(repo)
    except AssertionError as err:
        return problems + [str(err)]
    for check, what, edit in faults:
        planted = repo.changed(edit)
        if all(repo.exists(p) and planted.exists(p) and planted.read(p) == repo.read(p) for p in edit):
            problems.append(f"self-test: planting {what!r} changed nothing")
            continue
        found = run_check(check, planted)
        if what not in EXPECTED or not any(EXPECTED[what] in p for p in found):
            problems.append(f"self-test: {check.__name__} did not report {what} as {EXPECTED.get(what)!r}; it gave {found or 'nothing'}")
    gone = repo.changed({MAP_FILE: repo.read(MAP_FILE) + '\n[[known]]\ncheck = "docs_every_tool_is_listed"\n'
                         'problem = "tools/README.md lists nothing.py, which is not in tools/"\n'
                         'why = "planted by the self-test: drift that does not happen must not be listed"\n'})
    if not any(p.startswith("[known]") for p in repo_problems(gone)):
        problems.append("self-test: a [[known]] entry for drift that does not happen was not reported")
    tested = {c for c, _, _ in faults}
    for check in CHECKS:
        if check not in tested:
            problems.append(f"self-test: {check.__name__} has no planted fault")
    doc_map = load_map(repo.read(MAP_FILE))
    for what, expect, args in _diff_cases(doc_map):
        found, _ = judge_change(*args)
        if (expect is None and found) or (expect is not None and not any(expect in p for p in found)):
            problems.append(f"self-test: diff case {what!r} gave {found or 'a pass'}, not {expect or 'a pass'}")
    # A rule main has gained since the change branched off binds the change too.
    loose = dict(doc_map, rule=[r for r in doc_map["rule"] if "tools/status.py" not in r.get("code", [])])
    found, _ = judge_change([("M", "tools/status.py")], set(), [], loose, loose, None, None, doc_map)
    if not any(p.startswith("rule ") for p in found):
        problems.append(f"self-test: a file only main's map binds to a rule passed when its documents did not change ({found})")
    # And a file bound to one rule where it branched off and to another on main is bound by both.
    rule = next(r for r in doc_map["rule"] if "tools/status.py" in r.get("code", []))
    renamed = dict(doc_map, rule=[dict(r, id="an-older-id") if r is rule else r for r in doc_map["rule"]])
    found, _ = judge_change([("M", "tools/status.py")], set(), [], renamed, renamed, None, None, doc_map)
    if not any(p.startswith(f"rule {rule['id']}:") for p in found):
        problems.append(f"self-test: a file main's map binds to another rule than its base's was not bound by main's rule ({found})")
    for body, should_pass in (("## Verified\n\nRan tools/check_repo.py to the end: passed.\n\n## Not verified\n\nThe model checks did not run.\n", True),
                              ("## Verified\n\n<!-- what ran -->\n\n## Not verified\n\nNothing.\n", False),
                              ("## Verified\n\nTODO\n\n## Not verified\n\nThe model checks.\n", False),
                              ("## Verified\n\nRan tools/check_repo.py: passed.\n\n## Not verified\n\nNothing.\n", True),
                              ("## Verified\n\nRan tools/check_repo.py: passed.\n\n## Not verified\n\nNone\n", True),
                              ("## Verified\n\nTBD.\n\n## Not verified\n\nNone\n", False),
                              ("## Verified\n\n## Not verified\n\nNone\n", False),
                              ("Fixes a typo.\n\n```\n## Verified\n\nall of it\n\n## Not verified\n\nnone\n```\n", False),
                              ("Fixes a typo.", False)):
        if (not report_problems(body)) != should_pass:
            problems.append(f"self-test: the pull request report rule gave the wrong answer for {body!r}")
    for body, want in (("Closes #7, closes #8. Part of #9.", [7, 8]), ("Closes #7 and #8.", [7]), ("It fixes: #7\nResolved some/where#8.", [7, 8]), ("Later I close #7.", [7]),
                       ("This discloses #7, and issue #8 stays open.", []), ("<!-- closes #7 -->\nSay `closes #8`.\n\n```\ncloses #9\n```\n", [])):
        if closed_issues(body) != want:
            problems.append(f"self-test: a description closes {want}, and {closed_issues(body)} was read from {body!r}")
    old, reason = "Leave it out ([issue 7](https://example.invalid/issues/7)).", "the sentence names it as the reason for a rule that still holds"
    for what, expect, documents, message in (
            ("a page that names the issue as before", "issue 7: this change closes it", {"docs/a.md": (f"# A\n\n{old}\n", f"# A\n\n{old}\nMore.\n")}, ""),
            ("a page that names it without a link", "docs/a.md:1.", {"docs/a.md": ("See issue #7.\n", "See issue #7.\n")}, ""),
            ("a page that begins a sentence with it", "docs/a.md:1.", {"docs/a.md": ("Issue 7 is open.\n", "Issue 7 is open.\n")}, ""),
            ("a page that gives its number alone", "docs/a.md:1.", {"docs/a.md": ("It waits (#7).\n", "It waits (#7).\n")}, ""),
            ("a longer number, a colour and another repository's issue", None, {"docs/a.md": ("See #70, color:#7 and other/place#7.\n",) * 2}, ""),
            ("a page whose sentence changed with it", None, {"docs/a.md": (f"{old}\n", f"{old} No longer.\n")}, ""),
            ("a page that is new", None, {"docs/a.md": ("", f"{old}\n")}, ""),
            ("a page that names another issue", None, {"docs/a.md": ("See issues/70 and issue 71.\n", "See issues/70 and issue 71.\n")}, ""),
            ("a record, which tells what was so then", None, {"decisions/0001-a.md": (f"{old}\n", f"{old}\n")}, ""),
            ("a sentence that stays right, with its reason", None, {"docs/a.md": (f"{old}\n", f"{old}\n")}, f"x\n\nDocs-unchanged: issue-7: {reason}"),
            ("a reason for another issue", "issue 7: this change closes it", {"docs/a.md": (f"{old}\n", f"{old}\n")}, f"x\n\nDocs-unchanged: issue-8: {reason}"),
            ("a reason that is too short", "is too short", {"docs/a.md": (f"{old}\n", f"{old}\n")}, "x\n\nDocs-unchanged: issue-7: still right")):
        found, notes = issue_problems([7], documents, [message])
        if (expect is None and found) or (expect is not None and not any(expect in p for p in found)) or (reason in message and expect is None and not any(reason in n for n in notes)):
            problems.append(f"self-test: {what} gave {found or 'a pass'} and the notes {notes}, not {expect or 'a pass'}")
    if any("issue-7" in note for note in judge_change([("M", "README.md")], {"README.md"}, [f"Docs-unchanged: issue-7: {reason}"], doc_map, doc_map)[1]):
        problems.append("self-test: a waiver for an issue was reported as one for a rule that the map does not have")
    wf = [".github/workflows/checks.yml"]

    def h(body: str, path: str = wf[0], extra: str = "") -> str:  # a file's diff header, then its hunks
        return f"diff --git a/{path} b/{path}\n{extra}index 1..2 100644\n--- a/{path}\n+++ b/{path}\n" + body

    bump = "@@ -1 +1 @@\n-      - uses: a/b@1111 # v1\n+      - uses: a/b@bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb # v2\n"
    other = ".github/workflows/models.yml"
    for what, paths, patch, want in (
            ("an action's ref and version comment", wf, h(bump), True),
            ("runner versions in a matrix and a condition", wf,
             h("@@ -3 +3 @@\n-          - os: ubuntu-24.04\n+          - os: ubuntu-26.04\n"
               "@@ -9 +9 @@\n-        if: matrix.os == 'ubuntu-24.04'\n+        if: matrix.os == 'ubuntu-26.04'\n"), True),
            ("pins in two workflows", wf + [other], h(bump) + h(bump, other), True),
            ("a new step using an action", wf, h("@@ -4,0 +5 @@\n+      - uses: a/b@2222 # v2\n"), False),
            ("the action of another owner", wf, h("@@ -1 +1 @@\n-      - uses: a/b@1111\n+      - uses: evil/b@2222\n"), False),
            ("one system for another", wf, h("@@ -2 +2 @@\n-    runs-on: ubuntu-24.04\n+    runs-on: windows-2025\n"), False),
            ("a deleted condition", wf, h("@@ -9 +8,0 @@\n-        if: matrix.os == 'ubuntu-24.04'\n"), False),
            ("a self-hosted runner", wf, h("@@ -2 +2 @@\n-    runs-on: ubuntu-24.04\n+    runs-on: self-hosted\n"), False),
            ("a local action", wf, h("@@ -1 +1 @@\n-      - uses: ./act@1\n+      - uses: ./act@2\n"), False),
            ("a runner from an expression", wf, h("@@ -2 +2 @@\n-    runs-on: ubuntu-24.04\n+    runs-on: ${{ inputs.os }}\n"), False),
            ("a toolchain version", wf, h("@@ -1 +1 @@\n-          node-version: '24.23.0'\n+          node-version: '24.24.0'\n"), True),
            ("a toolchain version beside an action bump", wf,
             h("@@ -1 +1 @@\n-          go-version: '1.27.4'\n+          go-version: '1.27.5'\n") + h(bump), True),
            ("another toolchain's version", wf, h("@@ -1 +1 @@\n-          node-version: '24.23.0'\n+          go-version: '1.27.5'\n"), False),
            ("a toolchain version from an expression", wf,
             h("@@ -1 +1 @@\n-          node-version: '24.23.0'\n+          node-version: ${{ env.NODE }}\n"), False),
            ("an unquoted toolchain version", wf, h("@@ -1 +1 @@\n-          node-version: '24.23.0'\n+          node-version: 24.24.0\n"), False),
            ("a toolchain version that is a range", wf, h("@@ -1 +1 @@\n-          node-version: '24.23.0'\n+          node-version: '>=24'\n"), False),
            ("a command", wf, h("@@ -7 +7 @@\n-        run: python3 tools/check_repo.py\n+        run: true\n"), False),
            ("a changed indentation", wf, h("@@ -1 +1 @@\n-      - uses: a/b@1111 # v1\n+        - uses: a/b@2222 # v2\n"), False),
            ("a mode change beside a pin bump", wf, h(bump, extra="old mode 100644\nnew mode 100755\n"), False),
            ("a changed file with no lines shown", wf + [other], h(bump) + h("", other), False),
            ("a binary file", wf, f"diff --git a/{wf[0]} b/{wf[0]}\nindex 1..2 100644\nBinary files a/{wf[0]} and b/{wf[0]} differ\n", False),
            ("hunks with no file header", wf, bump, False),
            ("a binary note after a pin bump", wf, h(bump) + f"Binary files a/{wf[0]} and b/{wf[0]} differ\n", False),
            ("a removed line that reads like a file header", wf, h("@@ -1,2 +1 @@\n----\n-      - uses: a/b@1\n+      - uses: a/b@2\n"), False),
            ("a file outside the workflows", wf + ["tools/host.py"], h(bump), False),
            ("a ref that is a branch, which can move", wf, h("@@ -1 +1 @@\n-      - uses: a/b@1111 # v1\n+      - uses: a/b@main\n"), False),
            ("a short commit", wf, h("@@ -1 +1 @@\n-      - uses: a/b@1111 # v1\n+      - uses: a/b@2222 # v2\n"), False),
            ("a pin in the docs workflow, on a pull request, which the owner merges", wf + [".github/workflows/docs.yml"],
             h(bump) + h(bump, ".github/workflows/docs.yml"), False),
            ("nothing", wf, "", False)):
        if pin_lines_only(paths, patch) != want:
            problems.append(f"self-test: pin_lines_only takes {what} for {'a' if not want else 'no'} change of pinned versions only")
    docs_bump = h(bump) + h(bump, ".github/workflows/docs.yml")
    if not pin_lines_only(wf + [".github/workflows/docs.yml"], docs_bump, judging_allowed=True):
        problems.append("self-test: a merged update that moves the docs workflow's pin with the others is not taken for a pin update on main")
    own = ".github/workflows/docs.yml"
    workflows = {p: repo.read(p) for p in repo.glob(".github/workflows/*.yml")}
    try:
        _yaml_reader()
        have_yaml = True
    except CannotRun:
        if with_git:
            raise  # the whole self-test, as CI runs it, needs the parser: without it nothing about jobs is shown
        have_yaml = False  # run from the repository checks with no parser: the job guard is left to the whole self-test
    if have_yaml:
        names, _ = workflow_view(workflows.get(own, ""))
        if len(names) < 2 or job_clashes(workflows, own, names):
            problems.append(f"self-test: the docs job's id and name are not both read, or another workflow already uses them: {sorted(names)}")
        # Each form a workflow could take over the docs job's name in, as a whole new valid workflow. Each must be
        # noticed for what it is (`could be shown as`, or a permission), not merely as unreadable.
        head = "on: pull_request\npermissions:\n  contents: read\n"
        job = "    runs-on: ubuntu-26.04\n    steps:\n      - run: 'true'\n"
        hex_escaped = lambda n: "".join(f"\\x{ord(ch):02x}" if ch == " " else ch for ch in n)  # noqa: E731
        forms = [
            ("the same job id", "id", lambda n: head + f"jobs:\n  {n}:\n" + job, "could be shown"),
            ("the same job name", "name", lambda n: head + f"jobs:\n  other:\n    name: {n}\n" + job, "could be shown"),
            ("the same name, quoted, after a comment", "name", lambda n: head + f"jobs: # all\n  other:\n    name: \"{n}\" # it's\n" + job, "could be shown"),
            ("a job indented four spaces", "name", lambda n: head + f"jobs:\n    other:\n        name: {n}\n        runs-on: x\n", "could be shown"),
            ("a job written as a flow mapping", "name", lambda n: head + f"jobs:\n  other: {{name: '{n}', runs-on: x}}\n", "could be shown"),
            ("the whole jobs block in flow style", "name", lambda n: head + f"jobs: {{other: {{name: '{n}', runs-on: x}}}}\n", "could be shown"),
            ("a name with escapes", "name", lambda n: head + f"jobs:\n  other:\n    name: \"{hex_escaped(n)}\"\n" + job, "could be shown"),
            ("a name with a tag", "name", lambda n: head + f"jobs:\n  other:\n    name: !!str {n}\n" + job, "could be shown"),
            ("a name with a long tag", "name", lambda n: head + f"jobs:\n  other:\n    name: !<tag:yaml.org,2002:str> {n}\n" + job, "could be shown"),
            ("a name as an explicit key", "name", lambda n: head + f"jobs:\n  other:\n    ? name\n    : {n}\n" + job, "could be shown"),
            ("a name over two lines", "name", lambda n: head + f"jobs:\n  other:\n    name: {n[:9]}\n      {n[9:]}\n" + job, "could be shown"),
            ("a name written as a block", "name", lambda n: head + f"jobs:\n  other:\n    name: >-\n      {n}\n" + job, "could be shown"),
            ("a name from an anchor", "name", lambda n: head + f"env:\n  N: &n {n}\njobs:\n  other:\n    name: *n\n" + job, "could be shown"),
            ("a name GitHub computes", "name", lambda n: head + "jobs:\n  other:\n    name: ${{ 'x' }}\n" + job, "could be shown"),
            ("a name with a matrix value in it", "name", lambda n: head + f"jobs:\n  other:\n    name: {n.split(' ')[0]} ${{{{ matrix.w }}}}\n" + job, "could be shown"),
            ("a plain name GitHub extends with matrix values", "name", lambda n: head + f"jobs:\n  other:\n    name: {n.split(' (')[0]}\n" + job, "could be shown"),
            ("a token that can post statuses", "any", lambda n: "on: pull_request\npermissions:\n  statuses: write\njobs:\n  other:\n" + job, "permission"),
            ("a quoted, escaped permission to post checks", "any", lambda n: head + "jobs:\n  other:\n    permissions:\n      \"\\x63hecks\": \"wr\\x69te\"\n" + job, "permission"),
            ("a permission written as a block", "any", lambda n: head + "jobs:\n  other:\n    permissions:\n      statuses: >-\n        write\n" + job, "permission"),
            ("permission to write everything", "any", lambda n: "on: pull_request\npermissions: write-all\njobs:\n  other:\n" + job, "permission"),
            ("a workflow the parser cannot read", "any", lambda n: head + "jobs:\n  other: [unclosed\n", "cannot be read"),
            ("a key given twice", "any", lambda n: head + "jobs:\n  other:\n    name: x\n    name: y\n" + job, "cannot be read"),
        ]
        for what, kind, text_of, must in forms:
            for name in sorted(names):
                if kind == "id" and " " in name or kind == "name" and " " not in name:
                    continue
                planted = {**workflows, ".github/workflows/planted.yml": text_of(name)}
                findings = [c for c in job_clashes(planted, own, names) if must in c]
                if not findings:
                    problems.append(f"self-test: another workflow with {what} was not noticed as it should be ({must})")
                advice = {"could be shown": "distinct ID and display name",
                          "permission": "read-only permissions",
                          "cannot be read": "Correct the workflow YAML"}[must]
                if any(advice not in finding_advice(line, "jobs") for line in findings):
                    problems.append(f"self-test: another workflow with {what} needs guidance to {advice}")
                if kind == "any":
                    break
            # The judging workflow, changed to run on an event that runs the change's own copy.
        own_text = workflows[own]
        unreadable = {**workflows, own: "on: [\n"}
        invalid_own = job_clashes(unreadable, own, names)
        if not any("cannot be read as a workflow" in line and "line" in line and
                   "Correct the workflow YAML" in finding_advice(line, "jobs") for line in invalid_own):
            problems.append("self-test: an unreadable judging workflow needs YAML repair guidance and a parser location")
        i, j = own_text.index("\non:\n") + 1, own_text.index("\nconcurrency:")
        for what, triggers in (("on pull_request as well", own_text[i:j].replace("pull_request_target:", "pull_request:\n  pull_request_target:", 1)),
                               ("as a list holding pull_request", "on: [pull_request, push]\n"),
                               ("as the one word pull_request", "on: pull_request\n"),
                               ("on pushes to every branch", "on:\n  push:\n    branches: ['**']\n  pull_request_target:\n    branches: [main]\n"),
                               ("on every push", "on: [push, pull_request_target]\n")):
            changed_own = {**workflows, own: own_text[:i] + triggers + own_text[j:]}
            findings = [c for c in job_clashes(changed_own, own, names) if "runs on" in c]
            if not findings:
                problems.append(f"self-test: the docs workflow changed to run {what} was not noticed")
            if any("restrict pushes to main" not in finding_advice(line, "jobs") for line in findings):
                problems.append(f"self-test: the docs workflow changed to run {what} needs trigger guidance")
        # Ordinary text in a run block is not mistaken for anything.
        calm = {**workflows, ".github/workflows/planted.yml": head + "jobs:\n  other:\n    runs-on: x\n    steps:\n"
                "      - run: python3 -c \"import sys; print(1, *sys.argv)\"\n      - run: sleep 5 &wait_pid=1\n      - run: 'echo \"!important ? 1: !b\"'\n"}
        if job_clashes(calm, own, names):
            problems.append(f"self-test: ordinary run lines were taken for a clash: {job_clashes(calm, own, names)}")
    kept, noted = as_merged([f"tools/check_docs.py: this change {JUDGING}", "rule a: code changed, no document did"], [])
    if kept != ["rule a: code changed, no document did"] or len(noted) != 1:
        problems.append("self-test: on main, a merged change to what judges changes is not noted, or another problem is dropped with it")
    for path in (".github/yaml-reader.txt", ".github/vendor/ruamel.yaml-0.18.10-py3-none-any.whl", ".github/vendor/another.whl"):
        if not is_judging(path):
            problems.append(f"self-test: {path}, which the judging job runs, is not among what judges changes")
    for raw, shown in (("a\nPROBLEM forged", "a\\nPROBLEM forged"), ("a\r::error::x", "a\\r: :error: :x"), ("a\x1b[2Kb", "a?[2Kb")):
        if printable(raw) != shown:
            problems.append(f"self-test: output text {raw!r} is printed as {printable(raw)!r}, not {shown!r}")
    if substance("a  b\r\nc\n") != substance("a b\nc") or substance("a b") == substance("a c"):
        problems.append("self-test: the comparison of document substance is wrong")
    if with_git:
        _git_case(problems)
    return problems


def printable(line: str) -> str:
    """Text from commit messages is printed: it must stay on its line and not read as a command to a CI runner."""
    line = line.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "?", line).replace("::", ": :")


GUIDE = "docs/gap-checks.md#documents-that-follow-the-code"


def finding_advice(line: str, mode: str, *, unfinished: bool = False) -> str:
    if "pull request description file" in line:
        if "requires UTF-8" in line:
            return "Save the PR description as UTF-8 and rerun the documentation preflight."
        return "Check that the PR description file exists and can be read, then rerun the documentation preflight."
    if unfinished:
        if "no YAML reader" in line:
            return "Install the pinned YAML reader using .github/yaml-reader.txt from the trusted checkout and retry."
        if "cannot be read" in line and MAP_FILE in line:
            return f"Fix the TOML error in {MAP_FILE} and rerun the documentation preflight."
        return "Check that the requested base and head commits and their files are available to Git, then rerun the preflight."
    if mode == "jobs":
        if "cannot be read as a workflow (" in line:
            return "Correct the workflow YAML at the parser location above and rerun the job-name check."
        if "gives its token permission to post checks or statuses:" in line:
            return ("Use read-only permissions for checks and statuses in the named workflow and its jobs. "
                    "Replace write-all with explicit permissions if present, then rerun the job-name check.")
        if "as the change has it runs on " in line:
            return ("Keep only pull_request_target and push as triggers for the judging workflow, "
                    "and restrict pushes to main. Rerun the job-name check.")
        return "Give the conflicting job a distinct ID and display name. Rerun the job-name check against the same head."
    if JUDGING in line and line.startswith(f"{MAP_FILE}:") and "[[rule]]" in line:
        rule = re.search(r'"id": "([a-z0-9-]+)"', line)
        name = f"rule {rule[1]}" if rule else "the changed rule"
        return f"Request independent owner review of {name} at this exact revision. Restore its original binding if the change was accidental."
    if JUDGING in line or "granting yourself an exception" in line:
        return "Ask the independent owner to review the exact judging change or exception before it is merged."
    rule = re.match(r"rule ([a-z0-9-]+): ", line)
    if rule:
        return ("Update one of the eligible documents named above. If the documented behavior is unchanged, "
                f"explain why in a commit message. A commit-message example is Docs-unchanged: {rule[1]}: "
                "This change renames an internal test helper and leaves the documented command and its behavior unchanged.")
    issue = re.match(r"issue (\d+): ", line)
    if issue:
        return (f"Read each place named above. Correct it if it still describes issue {issue[1]} as open. Otherwise say in a commit message why it stays: "
                f"Docs-unchanged: issue-{issue[1]}: The sentence names the issue as the reason for a rule that still holds.")
    if "no rule in" in line and MAP_FILE in line:
        return f"Bind the file to the documents that describe it in {MAP_FILE}, then request independent review of the binding."
    if line.startswith("commit ") and "names no session" in line:
        return ("Add that line to the commit's message with the name of the session that made the change: git commit --amend for the last "
                "commit, git rebase for an earlier one. Without a name from your harness, use any one plain name for the whole sitting.")
    if "that its Acceptance section names holds this text" in line:
        return ("Have this version of the record reviewed, and name the commit that was read in its Acceptance section (decision 0054). "
                "It must be a commit that GitHub still has in a branch. A note that another record amends this one needs no review: "
                "give it a line of its own that starts with [Amended by NNNN](the record).")
    if "pull request description" in line:
        return "Add or complete the Verified and Not verified sections in the PR description, then rerun the preflight with that body."
    return "Correct the file or documentation named in this finding and rerun the same check."


def reproduce(args) -> str:
    python = "../dodona-docs-yaml/bin/python" if args.command in ("jobs", "self-test") else "python3"
    command = [python, "-I", "../dodona-docs-base/tools/check_docs.py"]
    if args.command:
        command.append(args.command)
    for name in ("base", "head", "own"):
        value = getattr(args, name, None)
        if value is not None:
            command.extend((f"--{name}", value))
    for name in getattr(args, "name", []):
        command.extend(("--name", name))
    if args.command in ("diff", "whole", "jobs", "pins-only"):
        command.extend(("--repo", "."))
    body = getattr(args, "pr_body", None)
    if body is not None:
        runner_temp = os.environ.get("RUNNER_TEMP")
        # A hosted body is a copy of the submitted description. Local callers can reuse the path they supplied.
        if runner_temp and pathlib.Path(body) == pathlib.Path(runner_temp) / "pr-body.md":
            body = "../pr-body.md"
        command.extend(("--pr-body", str(body)))
    if getattr(args, "merged", False):
        command.append("--merged")
    return shlex.join(command)


def show_findings(args, findings: list[str], *, unfinished: bool = False) -> None:
    if not findings:
        return
    mode = args.command or "whole working tree"
    kind = "COULD NOT RUN" if unfinished else "PROBLEM"
    title = f"Documentation gate ({mode})"
    command = reproduce(args)
    if re.search(r"[\x00-\x1f\x7f]", command):
        command = "The command contains control characters. Use the preflight guide to enter its arguments safely."
    print(title)
    summary = [f"### {title}", ""]
    for line in findings:
        condition = printable(line)
        next_step = printable(finding_advice(line, mode, unfinished=unfinished))
        print(kind, condition)
        print("NEXT", next_step)
        summary += [f"**{kind}**", "", f"    {condition}", "", f"Next step. {next_step}", ""]
    trusted = os.environ.get("DODONA_TRUSTED_REVISION", "")
    if re.fullmatch(r"[a-f0-9]{40}", trusted):
        setup = f"git worktree add --detach ../dodona-docs-base {trusted}"
        print("REPRODUCE SETUP", setup)
        summary += ["Prepare a detached checkout of the exact trusted checker.", "", f"    {setup}", ""]
    print("REPRODUCE", command)
    print("GUIDE", GUIDE)
    summary += ["From the candidate checkout, with a trusted main worktree beside it.", "", f"    {command}", ""]
    server, repo = os.environ.get("GITHUB_SERVER_URL", ""), os.environ.get("GITHUB_REPOSITORY", "")
    if re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?", server) and re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", repo):
        summary.append(f"[Documentation rules and trusted preflight setup]({server}/{repo}/blob/main/{GUIDE})")
    else:
        summary.append(f"Documentation rules and trusted preflight setup in {GUIDE}.")
    destination = os.environ.get("GITHUB_STEP_SUMMARY")
    if destination:
        try:
            with pathlib.Path(destination).open("a", encoding="utf-8") as stream:
                stream.write("\n".join(summary) + "\n\n")
        except OSError as error:
            print("NOTE could not write the job summary", printable(str(error)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command")
    sub.add_parser("self-test")
    one = sub.add_parser("diff")
    one.add_argument("--base", required=True, help="the branch or commit the change is to be merged into")
    one.add_argument("--head", help="the commit to judge; the working tree if left out")
    one.add_argument("--pr-body", type=pathlib.Path, help="a file holding the pull request's description")
    one.add_argument("--merged", action="store_true",
                     help="the change is already on main: changes to what judges changes, which the owner merged, are noted, not failed")
    one.add_argument("--repo", type=pathlib.Path, default=ROOT,
                     help="the repository to judge; by default the one this file is in. CI runs the base's copy of "
                          "this file on the change, so that a change cannot loosen the checker that judges it")
    three = sub.add_parser("jobs")
    three.add_argument("--head", required=True)
    three.add_argument("--own", required=True, help="the workflow whose jobs no other may share")
    three.add_argument("--name", action="append", required=True, help="a job id or name it uses (may be repeated)")
    three.add_argument("--repo", type=pathlib.Path, default=ROOT)
    whole = sub.add_parser("whole", help="the repository-wide checks over a commit's files, read as git objects")
    whole.add_argument("--head", required=True)
    whole.add_argument("--repo", type=pathlib.Path, default=ROOT)
    two = sub.add_parser("pins-only")
    two.add_argument("--base", required=True)
    two.add_argument("--head", required=True)
    two.add_argument("--repo", type=pathlib.Path, default=ROOT)
    two.add_argument("--merged", action="store_true",
                     help="the change is already on main: a pin moved in a file that judges changes is a pin update too")
    args = ap.parse_args()
    if args.command == "self-test":
        try:
            found, notes = self_test(), []
        except CannotRun as err:
            show_findings(args, [str(err)], unfinished=True)
            return 2
    elif args.command == "jobs":
        try:
            clashes = job_clashes(head_workflows(args.repo.resolve(), args.head), args.own, set(args.name))
        except CannotRun as err:
            show_findings(args, [str(err)], unfinished=True)
            return 2
        show_findings(args, clashes)
        print("job names:", "FAILED" if clashes else "no other workflow uses them")
        return 1 if clashes else 0
    elif args.command == "pins-only":
        try:
            only = pins_only(args.repo.resolve(), args.base, args.head, judging_allowed=args.merged)
        except CannotRun as err:
            show_findings(args, [str(err)], unfinished=True)
            return 2
        print("the change touches only lines pinning actions and runner images" if only
              else "the change touches more than pinned versions")
        return 0 if only else 1
    elif args.command == "diff":
        try:
            body = args.pr_body.read_text(encoding="utf-8") if args.pr_body else None
        except UnicodeDecodeError:
            show_findings(args, [f"the pull request description file {args.pr_body} requires UTF-8"])
            print("documents and code: FAILED")
            return 1
        except OSError as err:
            show_findings(args, [f"cannot read the pull request description file {args.pr_body}: {err.strerror}"],
                          unfinished=True)
            print("documents and code: not judged")
            return 2
        try:
            found, notes = diff(args.repo.resolve(), args.base, args.head, body)
            if args.merged:
                found, notes = as_merged(found, notes)
            elif args.head:
                why, later = as_main_will_see_it(args.repo.resolve(), args.base, args.head)
                if why:
                    notes.append(f"this change was also judged as main will see it: {why}")
                    found += [f"{each} (as main will see it: {why})" for each in later if each not in found]
        except (CannotRun, OSError) as err:
            show_findings(args, [str(err)], unfinished=True)
            print("documents and code: not judged")
            return 2
    elif args.command == "whole":
        try:
            found, notes = repo_problems(tree_repo(args.repo.resolve(), args.head)), []
        except (CannotRun, UnicodeDecodeError) as err:
            show_findings(args, [str(err)], unfinished=True)
            return 2
    else:
        found, notes = repo_problems(), []
    for line in notes:
        print("NOTE", printable(line))
    show_findings(args, found)
    print("documents and code:", "FAILED" if found else "agree")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
