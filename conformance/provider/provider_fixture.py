"""Judge a provider's fixture before any provider is run on it (decision 0072, part 3). Stage-0 helper (decision 0023).

A fixture is what the author of a verifier ships beside it: a small project, and a file in the shape of
protocol/provider-fixture.schema.json saying which verdict a correct provider gives for each obligation there. It is the
author's claim. This judges only whether it claims enough for an agreement with it to mean something: a fixture in
which nothing fails, or no change turns a verdict, would be matched by a provider that is always wrong.

RULES lists what is judged. Nothing here starts a provider, a kernel or a tool, and a complete fixture says nothing
about a provider. It is used through `run_provider_kit.py --fixture FILE`, which hands in its reader of the schemas.
"""
from __future__ import annotations

from collections.abc import Callable
import copy
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import host  # noqa: E402
import pathcheck  # noqa: E402

SCHEMA = "provider-fixture.schema.json"
MAX_BYTES = 1 << 20  # a fixture file longer than this is not read
# Every rule, in the order they are judged, and what it says.
RULES = {
    "readable": "is one JSON object, read as strictly as a message, in a plain file",
    "shape": f"fits protocol/{SCHEMA}",
    "paths": "names only paths the path check accepts, and no two files one disk could keep as one",
    "files": "every file it names is there, a plain file reached through no link",
    "names": "names each obligation once, and following `defect_of` from a planted defect ends at an obligation here that is not one",
    "one-passed": "expects `passed` of an obligation that is not a planted defect",
    "one-failed": "expects `failed` of an obligation that is not a planted defect",
    "one-unanswered": "shows a tool that gives no answer, as an obligation or a second change expected `error`, or says why none can",
    "shown-to-fail": "has, for each obligation expected `passed` that is not a planted defect, a planted defect of it expected caught",
    "changes": "each change gives a listed file other bytes, and a listed obligation another verdict: the first `passed` or `failed`, those of `conformance` `failed`",
}


class Report:
    """What was found about each rule. A rule that could not be judged was not run, and is not held."""

    def __init__(self):
        self.broken: dict[str, list[str]] = {}
        self.held: set[str] = set()

    def break_rule(self, rule: str, detail: str) -> None:
        if detail not in self.broken.setdefault(rule, []):
            self.broken[rule].append(detail)

    def judged(self, *rules: str) -> None:
        """These rules were judged to the end: each is held unless it was broken."""
        self.held.update(rules)

    def state(self, rule: str) -> str:
        return "BROKEN" if rule in self.broken else "held" if rule in self.held else "NOT RUN"

    def exit_status(self) -> int:
        states = {self.state(rule) for rule in RULES}
        return 1 if "BROKEN" in states else 2 if "NOT RUN" in states else 0


def comparisons(fixture: dict) -> dict[str, dict]:
    """For each list of the conformance check that a fixture names, the change after which that check has to fail (decision 0105)."""
    field = fixture.get("conformance")
    return {role: {**field[role], "obligation": field["obligation"], "verdict": "failed"} for role in host.ROLES} if field else {}


def changes(fixture: dict) -> list[tuple[str, dict]]:
    """The fixture's changes, each with the field it stands in."""
    second = fixture.get("unanswered", {})
    return [("change", fixture["change"]), *([("unanswered", second)] if "input" in second else []),
            *((f"conformance.{role}", change) for role, change in comparisons(fixture).items())]


def judge(path: pathlib.Path, misfits: Callable[[object], list[str]]) -> tuple[dict | None, Report]:
    """The fixture in the file `path`, if it can be read, and what was found about each rule. `misfits` says where a value
    breaks the fixture's schema."""
    report = Report()
    try:
        if not host.plain_file(path.parent, path.name, MAX_BYTES):
            raise host.Refused(f"not a plain file of at most {MAX_BYTES} bytes")
        fixture = host.strict_load(path.read_bytes())
    except host.Refused as err:
        report.break_rule("readable", f"{path.name}: {err}")
        return None, report
    report.judged("readable")
    wrong = misfits(fixture)
    for one in wrong:
        report.break_rule("shape", one)
    report.judged("shape")
    if wrong:  # nothing below can be asked of another shape
        return None, report
    judge_files(path.parent, fixture, report)
    judge_verdicts(fixture, report)
    return fixture, report


def undeclared(path: pathlib.Path, fixture: dict, beside: pathlib.Path, misfits: Callable[[object], list[str]]) -> dict:
    """The change in the file `path`, which someone other than the author of `fixture` made to its project (decision 0072).
    Its shape is that of the fixture's own `change`, and `becomes` is found beside `path`. Raises host.Refused, saying why,
    if a provider could not be judged with it: that is a mistake of whoever made the change, and never the provider's."""
    if not host.plain_file(path.parent, path.name, MAX_BYTES):
        raise host.Refused(f"{path.name} is not a plain file of at most {MAX_BYTES} bytes")
    change = host.strict_load(path.read_bytes())
    if wrong := misfits(change):
        raise host.Refused(f"{path.name} does not have its shape: {'; '.join(wrong)}")
    listed = {one["name"]: one["verdict"] for one in fixture["obligations"]}
    if change["input"] not in fixture["files"]:
        raise host.Refused(f"{change['input']!r} is not one of the files the provider is given")
    if change["obligation"] not in listed:
        raise host.Refused(f"{change['obligation']!r} is not an obligation of the fixture")
    if change["verdict"] == "error":
        raise host.Refused("it must lead to `passed` or `failed`")
    if change["verdict"] == listed[change["obligation"]]:
        raise host.Refused(f"the verdict on {change['obligation']!r} is {change['verdict']!r} before and after, which a provider that never looks gives too")
    if (reason := pathcheck.check(change["becomes"].encode("utf-8"))) is not None:
        raise host.Refused(f"{change['becomes']!r} is refused: {reason}")
    if not host.plain_file(path.parent, change["becomes"]):
        raise host.Refused(f"{change['becomes']} is not there as a plain file")
    new = (path.parent / change["becomes"]).read_bytes()
    known = [f"{fixture['project']}/{change['input']}"] + [one["becomes"] for _, one in changes(fixture) if one["input"] == change["input"]]
    if any((beside / name).read_bytes() == new for name in known):
        raise host.Refused(f"the fixture already declares those bytes for {change['input']!r}")
    return change


def named_files(fixture: dict) -> list[str]:
    """Every file a fixture names, from the folder it lies in."""
    return list(dict.fromkeys([f"{fixture['project']}/{name}" for name in fixture["files"]] + [change["becomes"] for _, change in changes(fixture)]))


def named(path: pathlib.Path, report: Report, identity: Callable[[bytes], str]) -> dict:
    """What a result says of the fixture file it judged. A file that was refused is not read again to name it: it may be a
    link to somewhere else, or of any size."""
    return {"file": path.name, "identity": identity(path.read_bytes()) if report.state("readable") == "held" else None}


def judge_files(folder: pathlib.Path, fixture: dict, report: Report) -> None:
    """The rules about the files a fixture names, and about what its changes do to them."""
    project = [f"{fixture['project']}/{name}" for name in fixture["files"]]
    replaced = [change["becomes"] for _, change in changes(fixture)]
    refused = False
    for name in [fixture["project"], *fixture["files"], *project, *replaced]:
        reason = pathcheck.check(name.encode("utf-8"))
        if reason is not None:
            report.break_rule("paths", f"{name!r} is refused: {reason}")
            refused = True
    for one, other in pathcheck.collisions(fixture["files"]):
        report.break_rule("paths", f"{one!r} and {other!r} could be one file")
    report.judged("paths")
    if refused:  # a refused path is never opened, so nothing below can be judged
        return
    missing = [name for name in dict.fromkeys([*project, *replaced]) if not host.plain_file(folder, name)]
    for name in missing:
        report.break_rule("files", f"{name} is not there as a plain file")
    report.judged("files")

    listed = {one["name"]: one["verdict"] for one in fixture["obligations"]}
    for field, change in changes(fixture):
        before, whole = listed.get(change["obligation"]), field.partition(".")[0]
        if before is None:
            report.break_rule("changes", f"{whole}: {change['obligation']!r} is not an obligation of the fixture")
        elif before == change["verdict"]:
            report.break_rule("changes", f"{whole}: the verdict on {change['obligation']!r} is {before!r} before and after")
        if change["input"] not in fixture["files"]:
            report.break_rule("changes", f"{field}: {change['input']!r} is not one of the files the provider is given")
            continue
        was, new = f"{fixture['project']}/{change['input']}", change["becomes"]
        if was not in missing and new not in missing and (folder / was).read_bytes() == (folder / new).read_bytes():
            report.break_rule("changes", f"{field}: {new} holds the bytes {change['input']!r} already has")
    if fixture["change"]["verdict"] == "error":
        report.break_rule("changes", "change: it must lead to `passed` or `failed`")
    compared = fixture.get("conformance", {}).get("obligation")
    if compared in listed and {"name": compared, "verdict": "passed"} not in fixture["obligations"]:
        report.break_rule("changes", f"conformance: {compared!r} must be expected `passed`, and be no planted defect")
    report.judged("changes")


def judge_verdicts(fixture: dict, report: Report) -> None:
    """The rules about which verdicts a fixture must expect. They read nothing but the fixture file."""
    expected = fixture["obligations"]
    plain = {one["name"] for one in expected if "defect_of" not in one}
    names = [one["name"] for one in expected]
    for name in sorted({name for name in names if names.count(name) > 1}):
        report.break_rule("names", f"{name!r} is named more than once")
    defect_of = {one["name"]: one["defect_of"] for one in expected if "defect_of" in one}
    for name, end in defect_of.items():  # one planted defect may be of another, as long as the names come to a check (decision 0102)
        seen = {name}
        while end in defect_of and end not in seen:
            seen.add(end)
            end = defect_of[end]
        if end not in plain:
            report.break_rule("names", f"{name!r} is a planted defect of {defect_of[name]!r}, and following `defect_of` from there ends at no obligation here that is not one")
    report.judged("names")

    for verdict in ("passed", "failed"):
        if not any(one["verdict"] == verdict and "defect_of" not in one for one in expected):
            report.break_rule(f"one-{verdict}", f"no obligation that is not a planted defect is expected {verdict!r}")
    report.judged("one-passed", "one-failed")

    second = fixture.get("unanswered", {})
    errors = [one["name"] for one in expected if one["verdict"] == "error"]
    if "impossible_because" in second and errors:
        report.break_rule("one-unanswered", f"it says that the tool always answers, and expects `error` of {errors[0]!r}")
    elif not second and not errors:
        report.break_rule("one-unanswered", "no obligation and no second change is expected `error`, and nothing says why none can be")
    elif second.get("verdict", "error") != "error":
        report.break_rule("one-unanswered", f"the second change must end in `error`, not {second['verdict']!r}")
    report.judged("one-unanswered")

    caught = {one["defect_of"] for one in expected if "defect_of" in one and one["verdict"] == "passed"}
    for one in expected:
        if "defect_of" not in one and one["verdict"] == "passed" and one["name"] not in caught:
            report.break_rule("shown-to-fail", f"no planted defect of {one['name']!r} is expected caught")
    report.judged("shown-to-fail")


def lay_out(spec: dict, case: dict, folder: pathlib.Path) -> pathlib.Path:
    """Write one case of fixture-cases.json into `folder`: its fixture file, whose path is returned, and its project. With
    `comparing` the case starts from the fixture of a provider that compares code with a specification too."""
    fixture, first = copy.deepcopy(spec["fixture"]), spec["comparing"] if case.get("comparing") else {"set": {}, "files": {}}
    for pointer, value in {**first["set"], **case.get("set", {})}.items():
        *way, last = pointer.split("/")
        here = fixture
        for part in way:
            here = here[int(part) if isinstance(here, list) else part]
        if not isinstance(here, list):
            here[last] = copy.deepcopy(value)
        elif int(last) == len(here):
            here.append(copy.deepcopy(value))
        else:
            here[int(last)] = copy.deepcopy(value)
    for name in case.get("drop", []):
        del fixture[name]
    for name, text in {**spec["files"], **first["files"], **case.get("files", {})}.items():
        if name not in case.get("remove", []):
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(text.encode("utf-8"))
    path = folder / "fixture.json"
    path.write_bytes(case["text"].encode("utf-8") if "text" in case else json.dumps(fixture, ensure_ascii=False).encode("utf-8"))
    return path
