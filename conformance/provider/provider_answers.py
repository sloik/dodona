"""Compare a provider's verdicts with its author's fixture, through each seed kernel (decision 0072, part 3). Stage-0 helper
(decision 0023).

run_provider_kit.py uses this when it is given `--fixture FILE --site FILE` and a provider. The fixture is judged first
(provider_fixture.py). Then its project is copied to a private folder, the provider enumerates the obligations there, and
each is taken through each kernel's `check` command. Some are asked again without a tool that their runs used. Unlisted files
are tried one at a time (decision 0095). The declared change is made in the copy and undone again. If the provider compares code
with a specification, so are the changes to the three lists of such a check, one at a time (decision 0105).

The site file is JSON, and names only what this machine has:

    {"kernels": {"first": {"command": [argv], "path": "the/kernel"}, "second": {"command": [argv], "path": "its/folder"}},
     "executor": {"command": [argv], "supplied_by": "who set it up"},
     "tools": [{"name": "ruler", "version": "1", "path": "where/it/is"}]}

A kernel's command is given without its `check` word. The executor is one a project run could use: it takes a batch, and
reports the digest of the tool it ran. The `path` of a kernel or a tool is measured here: the digest of a file's bytes, or
of a folder as protocol/tool-tree-digest.md says. So name the whole folder of a kernel that is more than one file. If the
executor measures another tool, the run shows nothing.

Three things are kept apart, and only the first is told as the provider's: a rule it broke; what could not be judged
(`Unseen`), as when a run did not take place; and kernels that answer differently. That is a finding against them, unless
the provider or its tool does not answer the same question the same way twice: the kit does not ask again to see which
answer holds, so this is not told apart.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
import contextlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import canonical  # noqa: E402
import host  # noqa: E402
import pathcheck  # noqa: E402
import provider_fixture  # noqa: E402
import provider_host  # noqa: E402
import relay_executor  # noqa: E402
import tooltree  # noqa: E402
import versions  # noqa: E402

RELAY = pathlib.Path(__file__).resolve().parent / "relay_executor.py"
KERNELS = ("first", "second")
CHECK_SECONDS = 900  # the longest one check may take before the kernel is ended
CHECKS = tuple(dict.fromkeys(host.CHECKED_UNDER.values()))  # the capabilities under which a kernel asks for a check
COMPARES = host.CHECKED_UNDER["conformance"]
WHICH_CHECK = ("kind", "defect_of", *host.ROLES)  # what an obligation keeps as long as it is the same check, whatever its config says
# Refusals that say the check was put wrongly or the host had trouble: with these and those of its folder reader, nothing is
# said of the provider. Any other refusal is of what the provider sent.
NOT_THE_PROVIDERS = ("bad-input", "unknown-file", "teardown", "output-reader-")
RULES = {
    "fixture": "its fixture keeps every rule of a fixture, and fits its manifest: the tools it needs, and the kinds of check it offers",
    "enumerated": "enumerates exactly the obligations its fixture lists, each over files it was given and of a kind it offers",
    "verdicts": "gets the expected verdict on each obligation through each kernel",
    "reach": "says how far it looked with every passed or failed verdict it gives",
    "without-a-tool": "asks for no run with a tool it was not given, and gives no false verdict without it",
    "unanswered": "ends in error when its tool exits without answering, unless its fixture says why the tool always answers",
    "follows-change": "its verdict follows the declared change, and comes back with the bytes",
    "each-list": "a conformance check fails after each of the three declared changes: to its specification, to its mapping and to its code",
    "unlisted": "its verdict and the runs it asks for stay the same when an unlisted fixture file changes",
}
# Judged only when a change is handed in that the fixture's author did not declare.
UNDECLARED = "a change that the fixture's author did not declare gives the verdict stated by whoever made it"


class Unseen(Exception):
    """Something could not be run or observed. Nothing about the provider follows from it, and it is not a pass."""


class Wrong(Exception):
    """The provider broke a rule, and what follows cannot be judged without it."""

    def __init__(self, rule: str, reason: str, detail: str):
        super().__init__(f"{rule}: {reason}")
        self.rule, self.reason, self.detail = rule, reason, detail


def words(value) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(word, str) and word for word in value)


def site_misfit(site) -> str | None:
    """The first thing in a site file that is not as the text above and the provider guide show it. None if it says what this
    machine has, and nothing else."""
    def parts(where: str, one, *names: str) -> Iterator[str]:
        if not isinstance(one, dict):
            yield f"{where} is no object with {', '.join(names)}"
        yield from (f"{where} has no {name}" for name in names if name not in one)
        yield from (f"{where} has {name!r}, which the kit does not know" for name in one if name not in names)

    def misfits() -> Iterator[str]:  # only the first is ever asked for, so each may rely on those before it
        yield from parts("the file", site, "kernels", "executor", "tools")
        kernels, executor, tools = site["kernels"], site["executor"], site["tools"]
        yield from (f"{misfit}. The kit asks two kernels, called {' and '.join(KERNELS)}" for misfit in parts("kernels", kernels, *KERNELS))
        for name in KERNELS:
            yield from parts(f"the {name} kernel", kernels[name], "command", "path")
        yield from parts("executor", executor, "command", "supplied_by")
        yield from (f"the command of {who} is no list of words" for who, one in (*((f"the {name} kernel", kernels[name]) for name in KERNELS), ("executor", executor))
                    if not words(one["command"]))
        if not isinstance(tools, list):
            yield "tools is no list"
        for number, tool in enumerate(tools, 1):
            yield from parts(f"tool {number}", tool, "name", "version", "path")
        texts = {f"the path of the {name} kernel": kernels[name]["path"] for name in KERNELS} | {"supplied_by": executor["supplied_by"]}
        texts |= {f"the {key} of tool {number}": tool[key] for number, tool in enumerate(tools, 1) for key in ("name", "version", "path")}
        yield from (f"{what} is no text, or says nothing" for what, text in texts.items() if not isinstance(text, str) or not text.strip())
        names = [tool["name"] for tool in tools]
        yield from (f"the tool {name} is there twice" for name in names if names.count(name) > 1)

    return next(misfits(), None)


def meet(one: str, other: str) -> bool:
    """Whether two paths are one place or one lies in the other, also on a machine that does not tell upper case from lower."""
    return all(mine == yours for mine, yours in zip(pathcheck.fold(one).split("/"), pathcheck.fold(other).split("/")))


def absolute(command: list[str]) -> list[str]:
    """The command with each argument that names a file made absolute, as it is started in another folder."""
    return [os.path.abspath(word) if os.path.isfile(word) else word for word in command]


def files_of(command: list[str], identity: Callable[[bytes], str]) -> list[dict]:
    return [{"file": os.path.basename(word), "identity": identity(pathlib.Path(word).read_bytes())} for word in command if os.path.isfile(word)]


def measured(path: pathlib.Path, identity: Callable[[bytes], str]) -> str:
    try:
        return tooltree.digest(tooltree.listing(path)) if path.is_dir() else identity(path.read_bytes())
    except (OSError, tooltree.Unusable) as err:
        raise Unseen(f"{path.name} could not be measured: {err.told if isinstance(err, tooltree.Unusable) else type(err).__name__}") from err


REFERENCE = "reference"  # the host beside the kernels. It is asked for words only, and never for a verdict


class Reply(NamedTuple):
    verdict: str
    runs: tuple[str, ...]  # ordered identities of the run descriptions
    reach: object
    words: str | None = None  # what the reference host says of a refusal, beyond its one word


class Answers:
    """One provider, its fixture and a site. `enumerate_in` asks the provider for its obligations in a folder and judges their
    lists of files, `misfits` says where a fixture breaks its schema, and `report` is where what was found is written. `undeclared` is the file of a
    change the fixture's author did not declare, if there is one, and `change_misfits` says where it breaks its shape."""

    def __init__(self, provider: list[str], manifest: dict, fixture: pathlib.Path, site: pathlib.Path, folder: pathlib.Path, *,
                 platform: dict, deadline_ms: int, report, enumerate_in, misfits, identity: Callable[[bytes], str],
                 undeclared: pathlib.Path | None = None, change_misfits=None):
        self.provider, self.manifest, self.fixture_file, self.site_file = provider, manifest, fixture, site
        self.project, self.records = folder / "project", folder / "records"
        self.platform, self.deadline_ms, self.report = platform, deadline_ms, report
        self.enumerate_in, self.misfits, self.identity = enumerate_in, misfits, identity
        self.undeclared_file, self.change_misfits = undeclared, change_misfits
        self.offered = {item["capability"] for item in manifest.get("capabilities", [])}
        self.asked_under: dict[str, str | None] = {}  # by obligation, the capability under which a kernel asks for it
        self.compared: dict = {}  # the conformance check that the fixture names, as it was enumerated first
        self.fixture: dict = {}
        self.site: dict = {}
        self.tools: list[dict] = []
        self.in_place: dict[str, str] = {}  # the tools of the fixture that stand in its project, and where
        self.originals: dict[str, tuple[dict, Reply, Reply]] = {}
        self.used: dict[str, set[str]] = {}  # by obligation, the tools of its runs that were seen
        self.reaches = 0  # results that said how far they looked

    # What each step found. A step's rule is held only if it came to its end and nothing under it was broken or missed.
    def broke(self, rule: str, reason: str, detail: str) -> None:
        self.report.broken.setdefault((rule, reason), detail)

    def step(self, rule: str, work: Callable[[], None], waiting: tuple[str, ...] = ()) -> bool:
        """Do one step for `rule`. If it stops short, the rules in `waiting` are not run either. True if it came to its end."""
        try:
            work()
        except Wrong as err:
            self.broke(err.rule, err.reason, err.detail)
            why = f"the step before it ended first ({err})"
            self.report.missed.setdefault(rule, why)
        except Unseen as err:
            why = str(err)
            self.report.missed.setdefault(rule, why)
        else:
            self.report.held.add(rule)
            return True
        for other in waiting:
            self.report.missed.setdefault(other, why)
        return False

    def run(self) -> None:
        apart = () if self.undeclared_file is None else ("undeclared",)
        if COMPARES not in self.offered:
            self.report.not_asked["each-list"] = f"the provider offers no {COMPARES}"
        if not self.offered.intersection(CHECKS):
            for rule in (*RULES, *apart):
                self.report.missed[rule] = f"the provider offers neither {' nor '.join(CHECKS)}, and this part judges verifiers only"
            return
        after = ("verdicts", "reach", "without-a-tool", "unanswered", "follows-change", "each-list", "unlisted", *apart)
        if not (self.step("fixture", self.read_fixture, ("enumerated", *after)) and self.step("enumerated", self.enumerated, after)
                and self.step("fixture", self.shows_each_kind, after)):
            return
        self.step("verdicts", lambda: self.listed(lambda verdict: verdict != "error", "verdicts"))
        self.step("without-a-tool", self.without_a_tool)
        self.step("unanswered", self.no_answer)
        self.step("unlisted", self.unlisted)
        self.step("follows-change", self.follow_the_change)
        if COMPARES in self.offered:
            self.step("each-list", self.each_list)
        if apart:
            self.step("undeclared", self.follow_the_undeclared)
        self.step("reach", self.reached)  # last: every result above was asked for its reach

    def read_fixture(self) -> None:
        fixture, judged = provider_fixture.judge(self.fixture_file, self.misfits)
        self.report.evidence["fixture"] = [provider_fixture.named(self.fixture_file, judged, self.identity)]
        if fixture is None or judged.exit_status() != 0:
            for rule, details in judged.broken.items():
                self.broke("fixture", rule, "; ".join(details))
            raise Wrong("fixture", *next((rule, "; ".join(details)) for rule, details in judged.broken.items()))
        self.fixture = fixture
        beside = self.fixture_file.parent
        self.report.evidence["fixture"] += [{"file": name, "identity": self.identity((beside / name).read_bytes())} for name in provider_fixture.named_files(fixture)]
        if ("conformance" in fixture) != (COMPARES in self.offered):
            raise Wrong("fixture", "conformance", f"the provider offers {COMPARES}, and its fixture has no field `conformance`" if COMPARES in self.offered
                        else f"the fixture has the field `conformance`, and the provider offers no {COMPARES}")
        # A project may lack a tool that would stand in it, and so may a fixture (decision 0088).
        stands = {tool["name"]: tool.get("in_project") for tool in self.manifest.get("tools", [])}
        needed = {name for name, place in stands.items() if place is None}
        if not needed <= set(fixture["tools"]) <= set(stands):
            raise Wrong("fixture", "tools", f"the manifest needs {sorted(needed)} and may use {sorted(set(stands) - needed)}, and the fixture names {sorted(fixture['tools'])}")
        for name, place in stands.items():
            if place is not None and pathcheck.check(place.encode("utf-8", "surrogatepass")) is not None:
                raise Wrong("fixture", "tools", f"the manifest has the tool {name} stand at {place!r}, which is no place in a project")
        self.in_place = {name: stands[name] for name in fixture["tools"] if stands[name] is not None}
        for name, place in self.in_place.items():
            if taken := [file for file in fixture["files"] if meet(file, place)]:
                raise Wrong("fixture", "tools", f"the project has {taken[0]!r} of its own where the tool {name} stands")
            if others := [other for other, there in self.in_place.items() if other != name and meet(there, place)]:
                raise Wrong("fixture", "tools", f"the tools {name} and {others[0]} stand in one another, and the kit has each of them apart")
        for name in fixture["files"]:
            self.write(name, (beside / fixture["project"] / name).read_bytes())

    def write(self, name: str, data: bytes) -> None:
        target = self.project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read_site(self) -> None:
        """What this machine has. Nothing wrong here is the provider's."""
        try:
            site = host.strict_load(self.site_file.read_bytes())
        except (OSError, host.Refused) as err:
            raise Unseen(f"the site file could not be read: {type(err).__name__}") from err
        if misfit := site_misfit(site):
            raise Unseen(f"the site file is not as the provider guide shows it: {misfit}")
        kernels, executor, tools = site["kernels"], site["executor"], site["tools"]
        self.site = {"kernels": {name: absolute(kernels[name]["command"]) for name in KERNELS}, "executor": absolute(executor["command"])}
        identities = {name: measured(pathlib.Path(kernels[name]["path"]), self.identity) for name in KERNELS}
        self.report.evidence["kernels"] = [{"kernel": name, "path": os.path.basename(os.path.abspath(kernels[name]["path"])), "digest": identities[name]} for name in KERNELS]
        self.report.evidence["executor"] = {"files": files_of(self.site["executor"], self.identity), "supplied_by": executor["supplied_by"]}
        if identities["first"] == identities["second"] or self.site["kernels"]["first"] == self.site["kernels"]["second"]:
            raise Unseen("the site names one kernel twice, and one kernel is not enough")
        here = {tool["name"]: tool for tool in tools}
        lacking = sorted(set(self.fixture["tools"]) - set(here))
        if lacking:
            raise Unseen(f"the site has no tool {', '.join(lacking)}")
        for tool in self.manifest.get("tools", []):  # a project gives no check a tool that its provider rules out, so nothing done with it would count
            name, version = tool["name"], here.get(tool["name"], {}).get("version", "")
            if name in self.fixture["tools"] and "in_project" not in tool and not versions.satisfies(version, tool["constraint"]):
                raise Unseen(f"the site has the tool {name} in the version {version!r}, and the provider asks for {tool['constraint']!r} (decision 0092)")
        self.tools = [{"name": name, "version": here[name]["version"], "digest": measured(pathlib.Path(here[name]["path"]), self.identity)}
                      for name in canonical.sort_set(self.fixture["tools"])]
        self.report.evidence["tools"] = self.tools
        for name, place in self.in_place.items():  # where the provider looks for it. What runs is the site's
            try:
                shutil.copytree(here[name]["path"], self.project / place, symlinks=True)
            except OSError as err:
                raise Unseen(f"the tool {name} could not be put into the project: {type(err).__name__}") from err

    def enumerated(self) -> None:
        self.read_site()
        found = self.ask()
        listed = {one["name"]: one for one in self.fixture["obligations"]}
        for name in listed:
            if name not in found:
                raise Wrong("enumerated", "missing", f"it does not enumerate {name!r}")
        for name, one in found.items():
            if name not in listed:
                raise Wrong("enumerated", "not-listed", f"it enumerates {name!r}, which its fixture does not list")
            if one.get("defect_of") != listed[name].get("defect_of"):
                raise Wrong("enumerated", "other-defect", f"{name!r} is enumerated as a planted defect of {one.get('defect_of')!r}, "
                                                          f"and the fixture says {listed[name].get('defect_of')!r}")
        self.asked_under = {name: host.CHECKED_UNDER.get(one["kind"]) for name, one in found.items()}
        for name, capability in self.asked_under.items():
            if capability is not None and capability not in self.offered:
                raise Wrong("enumerated", "kind-not-offered", f"{name!r} is of the kind {found[name]['kind']!r}, and the provider offers no {capability}: no project could run it")
        for role, change in provider_fixture.comparisons(self.fixture).items():
            if change["input"] not in (lies := found[change["obligation"]].get(role, [])):
                raise Wrong("enumerated", "other-list", f"{change['obligation']!r} is enumerated with {lies} as its `{role}`, and the fixture has {change['input']!r} there")
            self.compared = found[change["obligation"]]
        for name, capability in self.asked_under.items():
            if capability is None:  # last, so that a rule it broke is told all the same
                raise Unseen(f"{name!r} is of the kind {found[name]['kind']!r}, and no kernel asks for one of that kind yet")

    def shows_each_kind(self) -> None:
        """Two kinds of check are two pieces of a provider, so its fixture shows each of them right and wrong (decision 0105)."""
        shown = {(self.asked_under[one["name"]], one["verdict"]) for one in self.fixture["obligations"] if "defect_of" not in one}
        for capability in CHECKS:
            for verdict in ("passed", "failed"):
                if capability in self.offered and (capability, verdict) not in shown:
                    raise Wrong("fixture", "not-shown", f"the provider offers {capability}, and its fixture expects {verdict!r} of no such check but a planted defect")

    def ask(self) -> dict[str, dict]:
        """The obligations the provider enumerates now, by name, each with the identities its inputs have now."""
        files = [{"path": name, "identity": self.identity((self.project / name).read_bytes())} for name in canonical.sort_set(self.fixture["files"])]
        body = self.enumerate_in(str(self.project), {"binding": self.fixture["binding"], "definitions": [], "files": files})
        if "code" in body:
            raise Wrong("enumerated", "error", f"it answered with the error {body['code']!r}")
        if body.get("rejected"):
            raise Wrong("enumerated", "rejected", f"it rejects {body['rejected'][0]['name']!r}: {body['rejected'][0]['code']}")
        identities = {file["path"]: file for file in files}
        found: dict[str, dict] = {}
        for one in body["obligations"]:
            if one["name"] in found:
                raise Wrong("enumerated", "repeated", f"it enumerates {one['name']!r} twice")
            # What it leaves out, as a kernel fills it in (decision 0086). `enumerate_in` has judged the lists as a kernel does.
            host.fill_lists(one, [file["path"] for file in files])
            found[one["name"]] = one | {"inputs": [identities[path] for path in one["inputs"]]}
        return found

    def through(self, kernel: str, obligation: dict) -> Reply:
        """One check through one kernel. The executor command stays the same when we repeat the request."""
        self.records.mkdir(exist_ok=True)
        record = self.records / "runs.jsonl"
        record.write_bytes(b"")
        asked = {"root": str(self.project), "provider": self.provider, "inputs": obligation["inputs"], "tools": self.tools, "platform": self.platform,
                 "obligation": {"binding": self.fixture["binding"], **{key: value for key, value in obligation.items() if key != "inputs"}},
                 "executor": [sys.executable, str(RELAY), str(record), "--", *self.site["executor"]], "deadline_ms": self.deadline_ms}
        command = [sys.executable, host.__file__] if kernel == REFERENCE else self.site["kernels"][kernel]
        try:
            tree = provider_host.Tree([*command, "check"], cwd=self.project)
        except OSError as err:
            raise Unseen(f"the {kernel} kernel could not be started: {type(err).__name__}") from err
        try:
            answer = host.strict_load(host.exchange_capped(tree.proc, json.dumps(asked).encode("utf-8"), CHECK_SECONDS))
            status = tree.proc.wait(timeout=5)
        except (OSError, host.Refused, host.Oversized, subprocess.TimeoutExpired) as err:
            raise Unseen(f"the {kernel} kernel gave no answer: {type(err).__name__}") from err
        finally:
            tree.end()
        lines = record.read_text(encoding="utf-8").splitlines()
        runs = relay_executor.runs(lines)
        for number, (_, trouble) in enumerate(runs, 1):
            if trouble is not None:
                raise Unseen(f"run {number} for {obligation['name']!r} through the {kernel} kernel shows nothing: {trouble}")
        descriptions = tuple(description for description, _ in runs)
        self.used.setdefault(obligation["name"], set()).update(relay_executor.tools_used(lines))
        said, reason = (answer.get("verdict"), answer.get("reason")) if isinstance(answer, dict) else (None, None)
        if status != 0 or not isinstance(answer, dict) or answer.get("outcome") not in ("verdict", "refused"):
            raise Unseen(f"the {kernel} kernel gave no answer that can be read")
        if answer["outcome"] == "refused":
            if str(reason).startswith(NOT_THE_PROVIDERS):
                raise Unseen(f"the {kernel} kernel refused the kit's own request or had trouble of its own: {reason}")
            return Reply(f"refused: {reason}", descriptions, None, answer.get("detail"))
        if said not in ("passed", "failed", "error", "unsupported") or (said, reason) == ("error", "teardown"):
            raise Unseen(f"the {kernel} kernel reached no verdict of the provider's: {said}, {reason}")
        return Reply(said, descriptions, answer.get("reach"))

    def verdict(self, rule: str, obligation: dict, expected: str, other: str = "another-verdict", when: str = "",
                instead: tuple[str, ...] = ()) -> tuple[Reply, Reply] | None:
        """Take one obligation through both kernels and compare. Every obligation is judged, whatever the one before gave.
        `instead` has the verdicts that are as good as the expected one."""
        name = obligation["name"]
        try:
            first, second = (self.through(kernel, obligation) for kernel in KERNELS)
        except Unseen as err:
            self.report.missed.setdefault(rule, str(err))
            return
        if first.verdict != second.verdict or len(first.runs) != len(second.runs):
            told = (f"{name!r}{when}: the first kernel says {first.verdict!r} after {len(first.runs)} runs, "
                    f"and the second {second.verdict!r} after {len(second.runs)}")
            self.report.disagreements.append(told)
            self.report.missed.setdefault(rule, f"the kernels disagree on {told}")
            return
        if first.verdict.startswith("refused"):
            if (rule, "refused") not in self.report.broken:  # the first one is what the report shows
                self.broke(rule, "refused", f"{name!r}{when}: both kernels refuse what it sent ({first.verdict}){self.in_words(obligation, first.verdict)}")
            return
        if first.verdict in ("passed", "failed"):
            self.looked(f"{name!r}{when}", first.reach, second.reach)
        if first.verdict != expected and first.verdict not in instead:
            self.broke(rule, other, f"{name!r}{when}: its fixture expects {expected!r}, and it gives {first.verdict!r}")
        elif expected == "error" and not first.runs:
            self.broke(rule, "no-run", f"{name!r}{when}: it ended in error without running the tool")
        return first, second

    def in_words(self, obligation: dict, refused: str) -> str:
        """Which field or place it is, for the author: a kernel's refusal is one word. The reference host is asked the same once
        more. If it has no answer, or another one, the kernels' word stands alone."""
        if refused.removeprefix("refused: ") not in host.OF_A_SHAPE:
            return ""
        try:
            reply = self.through(REFERENCE, obligation)
        except Unseen:
            return ""
        return f": {reply.words}" if reply.verdict == refused and isinstance(reply.words, str) else ""

    def looked(self, what: str, first, second) -> None:
        """How far one result looked, as each kernel shows it (decision 0080). It is the provider's own word, so the kit
        judges that it is there, not whether it is true."""
        if json.dumps(first, sort_keys=True) != json.dumps(second, sort_keys=True):
            told = f"{what}: the first kernel shows the reach {json.dumps(first)}, and the second {json.dumps(second)}"
            self.report.disagreements.append(told)
            self.report.missed.setdefault("reach", f"the kernels disagree on {told}")
        else:
            self.observe_reach(what, first)

    def observe_reach(self, what: str, reach) -> None:
        if reach is None:
            self.report.missed.setdefault("reach", f"{what}: the result shows no reach")
        elif reach == "not-stated":
            self.broke("reach", "not-stated", f"{what}: its result does not say how far it looked")
        else:
            self.reaches += 1

    def reached(self) -> None:
        if not self.reaches:
            raise Unseen("no result was seen that says how far it looked")

    def listed(self, wanted: Callable[[str], bool], rule: str) -> None:
        obligations = self.ask()
        for one in self.fixture["obligations"]:
            if wanted(one["verdict"]):
                obligation = self.named(obligations, one["name"], rule)
                if replies := self.verdict(rule, obligation, one["verdict"]):
                    self.originals[one["name"]] = (obligation, *replies)

    def unlisted(self) -> None:
        """Repeat the original checks, without enumerating again. Compare like with like, even for an unexpected verdict."""
        self.report.evidence["undeclared_inputs"] = "The trials of unlisted fixture files did not finish."
        tried = False
        for one in self.fixture["obligations"]:
            name = one["name"]
            if name not in self.originals:
                raise Unseen(f"no pair of original verdicts for {name!r} to compare with")
            obligation, first, second = self.originals[name]
            inputs = {item["path"] for item in obligation["inputs"]}
            for file in self.fixture["files"]:
                if file in inputs:
                    continue
                tried = True
                for kernel, original in zip(KERNELS, (first, second)):
                    what = f"{name!r} through the {kernel} kernel with {file!r} " + ("absent" if kernel == "first" else "changed")
                    try:
                        reply = self.try_file(kernel, obligation, file)
                    except Unseen as err:
                        raise Unseen(f"{what}: {err}") from err
                    if reply.verdict in ("passed", "failed"):
                        self.observe_reach(what, reply.reach)
                    if reply.verdict != original.verdict:
                        self.broke("unlisted", "another-verdict", f"{what}: {reply.verdict!r} instead of {original.verdict!r}")
                    if reply.runs != original.runs:
                        self.broke("unlisted", "another-run", f"{what}: it asks for different runs")
        self.report.evidence["undeclared_inputs"] = (
            "Tried each unlisted fixture file alone, absent and with different bytes. "
            "This tests no other files, environment variables, network access or reads by the tool."
            if tried else "Every fixture file is an input of every check. There was no unlisted file to try.")

    def try_file(self, kernel: str, obligation: dict, file: str) -> Reply:
        """Keep the original outside the private project until the kernel has finished, even if it gives no answer."""
        if not host.plain_file(self.project, file, maximum=None):
            raise Unseen(f"the fixture file {file!r} is no longer a plain file")
        path = self.project / file
        saved = path.replace(self.records / "saved")
        try:
            if kernel == "second":
                with saved.open("rb") as before, path.open("xb") as changed:
                    changed.write(b"\xff" if before.read(2) != b"\xff" else b"\xfe")
            return self.through(kernel, obligation)
        finally:
            saved.replace(path)

    def without_a_tool(self) -> None:
        """For each tool that a run used, ask two of those checks again without it: one expected `passed` and one expected `failed`,
        plain ones where there are any. If the provider offers both kinds of check, two of each (decision 0105). A project's site may
        lack the tool, or have it in a version that was ruled out (decision 0092). To say that there is no answer is right then, and
        so is the expected verdict, reached in another way. A test may also fail for a good reason in a project that lacks what the
        test loads."""
        obligations, tried = self.ask(), {}
        plain_first = sorted((one for one in self.fixture["obligations"] if one["verdict"] != "error"), key=lambda one: "defect_of" in one)
        given = self.tools
        for tool in given:
            asked: dict[tuple[str | None, str], str] = {}
            for one in plain_first:
                if tool["name"] in self.used.get(one["name"], ()):
                    asked.setdefault((self.asked_under.get(one["name"]), one["verdict"]), one["name"])
            instead = ("unsupported", "error", "failed") if tool["name"] in self.in_place else ("unsupported", "error")
            self.tools = [each for each in given if each is not tool]
            try:
                for (_, expected), name in asked.items():
                    self.verdict("without-a-tool", self.named(obligations, name, "without-a-tool"), expected, when=f" without the tool {tool['name']!r}", instead=instead)
            finally:
                self.tools = given
            if asked:
                tried[tool["name"]] = canonical.sort_set(asked.values())
        self.report.evidence["asked_without"] = tried
        if not tried:
            raise Unseen("no run with a tool of the fixture was seen, so there was none to leave out")

    @staticmethod
    def named(obligations: dict[str, dict], name: str, rule: str) -> dict:
        if name not in obligations:
            raise Wrong(rule, "not-enumerated", f"it does not enumerate {name!r} any more")
        return obligations[name]

    @contextlib.contextmanager
    def with_change(self, change: dict, beside: pathlib.Path | None = None):
        """One file has other bytes, and gets its own back whatever happens. The bytes are in a file beside the fixture, or in the
        folder `beside`."""
        before = (self.project / change["input"]).read_bytes()
        try:
            self.write(change["input"], ((beside or self.fixture_file.parent) / change["becomes"]).read_bytes())
            yield
        finally:
            self.write(change["input"], before)

    def changed(self, rule: str, change: dict, back: bool, beside: pathlib.Path | None = None) -> None:
        """Make one change and ask again from the start. With `back`, ask once more when the bytes are back."""
        name = change["obligation"]
        with self.with_change(change, beside):
            self.verdict(rule, self.named(self.ask(), name, rule), change["verdict"], when=" after the change")
        if back:
            expected = next(one["verdict"] for one in self.fixture["obligations"] if one["name"] == name)
            self.verdict(rule, self.named(self.ask(), name, rule), expected, other="not-restored", when=" with the bytes back")

    def follow_the_change(self) -> None:
        self.changed("follows-change", self.fixture["change"], back=True)

    def each_list(self) -> None:
        """Change one file in each list of a conformance check, one list at a time. A provider that never looks at its specification or
        its mapping still gives the verdict from before (decision 0105). A wrong verdict after one change doesn't end the others. And a
        `failed` counts only of the same check: another one under its name shows nothing about these lists."""
        for role, change in provider_fixture.comparisons(self.fixture).items():
            name, when = change["obligation"], f" after the change to its `{role}`"
            with self.with_change(change):
                now = self.named(self.ask(), name, "each-list")
                if other := next((key for key in WHICH_CHECK if now.get(key) != self.compared.get(key)), None):
                    self.broke("each-list", "another-check", f"{name!r}{when}: its `{other}` was {self.compared.get(other)!r} and is {now.get(other)!r}, so it is another check")
                else:
                    self.verdict("each-list", now, change["verdict"], other=role, when=when)

    def follow_the_undeclared(self) -> None:
        path = self.undeclared_file
        try:
            change = provider_fixture.undeclared(path, self.fixture, self.fixture_file.parent, self.change_misfits)
        except (OSError, host.Refused) as err:
            raise Unseen(f"the undeclared change cannot be used, which is not the provider's doing: {err}") from err
        self.report.evidence["undeclared"] = {**change, "files": [{"file": name, "identity": self.identity((path.parent / name).read_bytes())}
                                                                  for name in (path.name, change["becomes"])]}
        self.changed("undeclared", change, back=False, beside=path.parent)

    def no_answer(self) -> None:
        second = self.fixture.get("unanswered", {})
        if "impossible_because" in second:
            self.report.evidence["unanswered"] = second["impossible_because"]
            return
        self.listed(lambda verdict: verdict == "error", "unanswered")
        if second:
            self.changed("unanswered", second, back=False)
