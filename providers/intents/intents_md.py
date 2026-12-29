"""Read dodona's intent files, and write the criteria table each one shows (decision 0028).

The intents provider (provider.py) answers intent.index with what this reads. The same commands
are available through tools/intents.py:

    python providers/intents/intents_md.py --write   # rewrite each intent's criteria table
    python providers/intents/intents_md.py           # fail unless every intent has one reading

An intent's criteria are data, kept in its front matter as one JSON line:

    criteria: [{"id": "1", "words": "...", "gate": "hard", "checks": ["*/design*"], "checked_by": "..."}]

A varying check declares its counts in a `varying` object keyed by a pattern also listed in `checks`.
A deferred criterion also says what is to be observed and within how many days of delivery
(decision 0018): "condition" and "limit_days". No other criterion has them.
A criterion may name the evidence links that don't apply to it, in "not_applicable". With
"specification-code" it is about the specification itself, and not about code (decision 0099).

That line is the only thing a reader takes the criteria from. The table under
"## Criteria" is written from it by this tool, so what a person sees on
GitHub is what is read. A file is refused when anything else in it could be
taken for a criterion: any other table, an HTML table, a code block, a
blockquote, a hidden comment, or a table that is not exactly the one this
tool writes. Two reviews found that a free-form table could always be written
so that a person and the reader saw different things; this removes the choice.
"""
from __future__ import annotations

import fnmatch
from collections.abc import Iterable
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
GATES = ("hard", "soft", "deferred")
LINKS = ("specification-code", "code-runs", "runs-world")  # the evidence links that MODEL.md names
MAX_EXACT_INTEGER = 9_007_199_254_740_991
# What a criterion's words and note may hold: plain text that Markdown and HTML render as itself.
PLAIN = re.compile(r"[A-Za-z0-9 .,;:'()/+?%-]+")
# What a pattern naming checks may hold.
PATTERN = re.compile(r"[A-Za-z0-9_*?/.-]+")
PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # a scope key: a project name (decision 0048)
# Characters that make Markdown or HTML render something other than the text: tags, entities,
# tables, emphasis, code, links, escapes. None may appear outside the written table.
MARKUP = set("<>&|*_`[]\\")
BEGIN = "<!-- criteria: written by tools/intents.py from the front matter; do not edit -->"
END = "<!-- end of criteria -->"


KEYS = {"id", "title", "owner", "worker", "parent", "touches", "criteria"}


class Unreadable(Exception):
    """The intent file could be read more than one way."""


def front(text: str) -> tuple[dict, str]:
    """The front matter with its decoded touches list, and the body after it."""
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        raise Unreadable("it does not start with front matter between two lines of ---")
    head, body = text[4:].split("\n---\n", 1)
    if any(line.rstrip() in ("---", "...") or line.strip().startswith("---") for line in text.splitlines()[1:]
           if line != "---"):
        raise Unreadable("a line looks like the end of the front matter but is not exactly ---")
    fields: dict[str, str] = {}
    touches = []
    key = ""
    for line in head.splitlines():
        item = re.fullmatch(r"  - ([A-Za-z0-9_./-]+)", line)
        if item:
            if key != "touches":
                raise Unreadable("a front-matter path list item must be under touches")
            touches.append(item[1])
            continue
        match = re.fullmatch(r"([a-z_]+): (.*)", line) or re.fullmatch(r"([a-z_]+):", line)
        if not match:
            raise Unreadable(f"a front-matter line is not a plain key and value: {line[:40]!r}")
        key, value = match.group(1), (match.group(2) if match.lastindex == 2 else "")
        if key in fields:
            raise Unreadable(f"the front matter names {key!r} twice")
        if key == "touches" and value.strip():
            raise Unreadable("touches must hold a list of indented paths")
        if key != "criteria" and not re.fullmatch(r"[A-Za-z0-9 .,;:'\"()/+?%-]*", value):
            raise Unreadable(f"the front-matter value of {key!r} is not plain text")
        fields[key] = value
    # Only the keys a reader takes. Any other would show on GitHub's front-matter table and be read by nobody,
    # so a key named like a field of a criterion could pass for one.
    unknown = sorted(set(fields) - KEYS)
    if unknown:
        raise Unreadable(f"the front matter has keys no reader takes: {', '.join(unknown)}")
    # An id and a parent are written one way only, so two spellings of one id cannot pass for two intents.
    if not re.fullmatch(r'"[0-9]{4}"', fields.get("id", "")):
        raise Unreadable('the id must be written as four digits in double quotes, such as id: "0004"')
    if not re.fullmatch(r'"([0-9]{4})?"', fields.get("parent", '""')):
        raise Unreadable('the parent must be written as four digits in double quotes, or as ""')
    if "touches" in fields:
        return dict(fields, touches=sorted(set(touches))), body
    return fields, body


# GitHub shows :name: as an emoji, so plain text may not hold one. A time such as 02:00:00 is not one.
EMOJI = re.compile(r"(?<![0-9]):[A-Za-z0-9_+-]+:")


def plain(text) -> bool:
    """Text that Markdown and HTML render as itself: allowed characters only, the whole of it (no line feed slips
    past the end), and no emoji code."""
    return isinstance(text, str) and PLAIN.fullmatch(text) is not None and not EMOJI.search(text) \
        and text == text.strip() and any(ch.isalpha() for ch in text)


def no_repeats(pairs: list) -> dict:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise Unreadable("the criteria line names a field twice in one criterion")
    return dict(pairs)


def criteria_of(fields: dict) -> list[dict]:
    try:
        items = json.loads(fields.get("criteria", "[]"), object_pairs_hook=no_repeats)
    except ValueError as err:
        raise Unreadable(f"the criteria line is not JSON: {err}") from None
    if not isinstance(items, list) or not items:
        raise Unreadable("the criteria line must be a list with at least one criterion")
    seen = set()
    for item in items:
        if not isinstance(item, dict) or set(item) - {"id", "words", "gate", "checks", "checked_by", "condition", "limit_days", "varying", "scopes", "not_applicable"}:
            raise Unreadable("each criterion has only id, words, gate, checks, checked_by, condition, limit_days, varying, scopes and not_applicable")
        ident, words, gate = item.get("id"), item.get("words"), item.get("gate")
        if not (isinstance(ident, str) and ident.isascii() and ident.isdigit()) or ident in seen:
            raise Unreadable(f"criterion id {ident!r} is not a new number written in plain digits")
        seen.add(ident)
        if gate not in GATES:
            raise Unreadable(f"criterion {ident} has gate {gate!r}; it must be exactly hard, soft or deferred")
        if not plain(words):
            raise Unreadable(f"criterion {ident}: its words must be plain text (letters, digits, spaces, . , ; : ' ( ) / + ? % -)")
        checks = item.get("checks", [])
        if not isinstance(checks, list) or not all(isinstance(c, str) and c for c in checks):
            raise Unreadable(f"criterion {ident}: checks must be a list of name patterns")
        for name in checks:
            if odd := sorted({ch for ch in name if not PATTERN.fullmatch(ch)}):
                raise Unreadable(f"criterion {ident}: {name!r} in checks holds {', '.join(map(repr, odd))}, and a name there takes only "
                                 "letters, digits, _ / . and -. Write `*`, which stands for any text, in place of the rest")
        varying = item.get("varying", {})
        if not isinstance(varying, dict) or ("varying" in item and not varying):
            raise Unreadable(f"criterion {ident}: varying must be a nonempty object keyed by check pattern")
        for pattern, counts in varying.items():
            if pattern not in checks:
                raise Unreadable(f"criterion {ident}: varying pattern {pattern!r} is not listed in checks")
            if not isinstance(counts, dict) or counts.keys() != {"runs", "agree"}:
                raise Unreadable(f"criterion {ident}: varying pattern {pattern!r} must give runs and agree")
            runs, agree = counts["runs"], counts["agree"]
            if type(runs) is not int or type(agree) is not int or not 1 <= agree <= runs <= MAX_EXACT_INTEGER:
                raise Unreadable(f"criterion {ident}: varying pattern {pattern!r} needs whole counts with 1 <= agree <= runs <= {MAX_EXACT_INTEGER}")
        if "scopes" in item:
            scopes = item["scopes"]
            if not isinstance(scopes, dict) or not scopes:
                raise Unreadable(f"criterion {ident}: scopes must be a nonempty object keyed by project name")
            selected = set()
            for project, patterns in scopes.items():
                if not PROJECT.fullmatch(project):
                    raise Unreadable(f"criterion {ident}: scope {project!r} is not a plain project name")
                if (not isinstance(patterns, list) or not patterns
                        or len(set(map(str, patterns))) != len(patterns)
                        or not all(isinstance(p, str) and p in checks for p in patterns)):
                    raise Unreadable(f"criterion {ident}: scope {project!r} must list distinct patterns from checks")
                selected.update(patterns)
            if selected != set(checks):
                raise Unreadable(f"criterion {ident}: every pattern in checks must belong to a scope")
        if "not_applicable" in item:
            links = item["not_applicable"]
            if not isinstance(links, list) or not links or not all(isinstance(link, str) and link in LINKS for link in links) or len(set(links)) != len(links):
                raise Unreadable(f"criterion {ident}: not_applicable must list at least one evidence link, each once, out of {', '.join(LINKS)}")
        note = item.get("checked_by", "")
        if not isinstance(note, str) or (note and not plain(note)):
            raise Unreadable(f"criterion {ident}: checked_by must be plain text")
        if gate == "deferred":
            condition, days = item.get("condition"), item.get("limit_days")
            if not plain(condition) or condition != condition.strip() or not any(ch.isalpha() for ch in condition):
                raise Unreadable(f"criterion {ident} is deferred: its condition, what is to be observed, must be given in plain text, with words, and no space at either end")
            if type(days) is not int or days < 1:
                raise Unreadable(f"criterion {ident} is deferred: limit_days must be a whole number of days, at least 1")
        elif "condition" in item or "limit_days" in item:
            raise Unreadable(f"criterion {ident} is not deferred, so it has no condition or limit_days")
    return items


def resolved_checks(item: dict, obligations: Iterable[str]) -> dict[str, dict | None]:
    """The matched obligation names and their sample declarations, if any."""
    patterns = item.get("checks", [])
    matches = {name: None for name in sorted(set(obligations)) if any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)}
    for pattern, declaration in item.get("varying", {}).items():
        selected = [name for name in matches if fnmatch.fnmatchcase(name, pattern)]
        if not selected:
            raise Unreadable(f"criterion {item['id']}: varying pattern {pattern!r} matches no obligation")
        for name in selected:
            if matches[name] is not None and matches[name] != declaration:
                raise Unreadable(f"criterion {item['id']}: overlapping varying patterns disagree on {name!r}")
            matches[name] = declaration
    return matches


def shown_checks(item: dict) -> str:
    """The Checked by cell: exactly the patterns that are read, then the note, which is only a note."""
    patterns = item.get("checks", [])
    varying = item.get("varying", {})
    shown = []
    for pattern in patterns:
        label = f"`{pattern}`"
        if pattern in varying:
            counts = varying[pattern]
            label += f" ({counts['runs']} runs, {counts['agree']} must agree)"
        shown.append(label)
    cell = "checks named " + ", ".join(shown) if shown else "nothing a kernel reads yet"
    scopes = item.get("scopes", {})
    # The reader refuses a malformed scope map; the table only shows what it can.
    for project, selected in sorted(scopes.items() if isinstance(scopes, dict) else []):
        shown_scope = selected if isinstance(selected, list) else [selected]
        cell += f"; in project `{project}`: " + ", ".join(f"`{pattern}`" for pattern in shown_scope)
    declared = item.get("not_applicable")
    if isinstance(declared, list) and declared:
        cell += "; declared not applicable: " + ", ".join(f"`{link}`" for link in declared)
    return cell + (f". {item['checked_by']}" if item.get("checked_by") else "")


def shown_observation(item: dict) -> str:
    """The Observed cell of a deferred criterion: the limit first, in a fixed form, then what is to be observed.
    It has a column of its own, so nothing in the note can be taken for it."""
    if item.get("gate") != "deferred":
        return ""
    return f"within {item.get('limit_days')} days of delivery: {item.get('condition')}"


def table(items: list[dict]) -> str:
    rows = ["| # | Criterion | Gate | Checked by | Observed after delivery |", "|---|---|---|---|---|"]
    rows += [f"| {c['id']} | {c['words']} | {c['gate']} | {shown_checks(c)} | {shown_observation(c)} |" for c in items]
    return "\n".join([BEGIN] + rows + [END])


def read(path: pathlib.Path) -> tuple[dict, list[dict], str]:
    """The front matter, the criteria, and the whole text; or Unreadable."""
    text = path.read_text(encoding="utf-8")
    fields, body = front(text)
    if not path.name.startswith(fields["id"].strip('"') + "-"):
        raise Unreadable(f"its id {fields['id']} is not the number its file name starts with")
    items = criteria_of(fields)
    if body.count(BEGIN) != 1 or body.count(END) != 1:
        raise Unreadable("the body must hold the written criteria table exactly once")
    shown = body[body.index(BEGIN): body.index(END) + len(END)]
    if shown != table(items):
        raise Unreadable("the criteria table is not the one the front matter gives; run providers/intents/intents_md.py --write")
    rest = body.replace(shown, "")
    # Outside the written table the body is plain prose: no character that Markdown or HTML would
    # turn into anything else. An allowlist, because two reviews kept finding new markup that did.
    found = sorted(MARKUP & set(rest))
    if found:
        raise Unreadable(f"outside the written table it uses {''.join(found)!r}, which could make a page show something other than what is read")
    if any(not (line.isprintable() or line == "") for line in rest.splitlines()):
        raise Unreadable("outside the written table it has a character that does not print")
    if re.search(r"(?m)^ {4,}\S|^\t", rest) or re.search(r"(?m)^\s*(```|~~~)", rest):
        raise Unreadable("it has a code block")
    return fields, items, text


def write(path: pathlib.Path) -> bool:
    text = path.read_text(encoding="utf-8")
    fields, body = front(text)
    made = table(criteria_of(fields))
    if BEGIN in body and END in body:
        new_body = body[: body.index(BEGIN)] + made + body[body.index(END) + len(END):]
    else:
        raise Unreadable("no written criteria table to replace")
    head = text[: len(text) - len(body)]
    if head + new_body != text:
        path.write_text(head + new_body, encoding="utf-8", newline="\n")
        return True
    return False


def main(rewrite: bool = False) -> int:
    paths = sorted((ROOT / "intents").glob("[0-9]*.md"))
    problems = check_all(paths, rewrite) if paths else ["no intent file was found, so none was read"]
    for problem in problems:
        print(problem)
    print(json.dumps({"intents": len(paths), "readable": max(0, len(paths) - len(problems))}))
    return 1 if problems else 0


def check_all(paths: list[pathlib.Path], rewrite: bool = False) -> list[str]:
    """Why each of these intent files cannot be read one way only; empty when all can. Two files with one id
    cannot: which of them a reader takes would depend on the order it lists them in."""
    problems, seen = [], {}
    for path in paths:
        try:
            if rewrite:
                write(path)
            fields, _, _ = read(path)
            ident = fields.get("id", "").strip('"')
            if ident in seen:
                raise Unreadable(f"its id {ident} is also the id of {seen[ident]}")
            seen[ident] = path.name
        except Unreadable as err:
            problems.append(f"{path.name} cannot be read one way only: {err}")
    return problems


if __name__ == "__main__":
    sys.exit(main("--write" in sys.argv))
