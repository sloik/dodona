"""Use dodona on a project of your own. Stage-0 helper (decision 0023).

    python ../dodona/tools/use.py site [--tool NAME=PATH] [--tool-version NAME=VERSION] [--line NAME]   # write down what this machine has, in out/site.json
    python ../dodona/tools/use.py status [--json]           # what is shown for the files as they are now; runs no check
    python ../dodona/tools/use.py run [--json]              # run the checks that have no result yet, then report the same
    python ../dodona/tools/use.py ask VERB FILE             # hand a request you wrote to the kernel, and print its answer

Start it in the folder that holds your dodona.toml and policy.toml. docs/first-run.md leads through all four.

It makes the request a kernel reads (conformance/README.md, "How a project's status is judged") and shows the answer in
short. The kernel judges, and nothing here does. It confirms nothing either: an owner's act is the owner's to write.

`site` starts each providers/*/provider.py in your project once, to read its name and which tools it needs, and takes each
tool from the PATH unless you name it. A result is kept for the exact bytes of a tool, so what is not measured can change
unnoticed. A small program loads the rest of itself from elsewhere, as Homebrew's Node and every Java do, so it is not
taken from the PATH: name a build that is one file, or a folder that holds all of it. A tool is asked for its version with
--version, here and again before each `status` and `run`. You say it for one that can't, such as a script in a folder, and for
one whose answer isn't numbers and dots alone, such as 24.0.0-rc.1. The site file is yours to edit, for another kernel.

`status` and `run` compare your policy.toml with the one on the line the site file names, `main` unless you said `--line`:
origin's as last fetched, or this clone's own if there is no origin. The report says which. policy.toml names its line
too, and the two must agree: a change that lowers the bar could also name a line where the bar is lower (decision 0055).
Whoever can change that line can change the bar. A changed policy.toml counts with an approval that is as far apart from the
work as the policy on that line asks (decision 0074), and only the approval says that it is. The report tells when one counted.

It exits with 0 if the project is passed, 1 if it is failed, and 2 otherwise, a refusal included. So does `ask` when the
answer says how a project stands. `site`, and `ask` with any other answer, exit with 0 if it was done and 2 if not.

Where a check failed, the report names the file with what its run printed. After a `run` it does so for the checks without an
answer too, as long as the executor is the one that `site` names.

`status` and `run` refuse a project in which two of the files that dodona.toml claims have one name where case doesn't count:
a run could read one for the other, and pass. A file whose name breaks another rule for paths stops each check that reads it,
so the report names it and the rule.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import time
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[1]
if __name__ == "__main__":  # Python would leave compiled files in dodona's folder and in the providers', and so would each one started here
    sys.dont_write_bytecode = True
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "conformance" / "provider")]
import canonical  # noqa: E402
import host  # noqa: E402
import pathcheck  # noqa: E402
import policy_input  # noqa: E402
import project_status  # noqa: E402
import status  # noqa: E402
import tooltree  # noqa: E402
from provider_answers import Unseen, measured  # noqa: E402
from run_provider_kit import observed_identity as identity, this_platform  # noqa: E402
from versions import NUMBERS, VERSION, satisfies  # noqa: E402

SITE, VALIDATOR = pathlib.Path("out/site.json"), pathlib.Path("out/python")
RUNS, PRINTED = "out/pinned-runs/", "captured.txt"  # where the executor keeps a folder for each run, and in it what the run printed
FOLDER = re.compile(r"r[0-9]+-[0-9a-f]{16}")  # what the executor calls such a folder: the number of the run and the start of its key
KEY = re.compile(r"sha256:[0-9a-f]{64}")
SMALL = 1 << 20  # bytes; a program below this is almost always only the start of one
# A word that names a version: letters may lead up to the number, as in v24.23.0 or jq-1.7.1, and a full stop or a colon may end it.
NAMED = re.compile(rf"[A-Za-z_@/:=-]*({NUMBERS})[.:]?")
WHY = {  # what the host's code for a refused provider means, where a provider that works elsewhere can run into it on Windows
    "framing": "A line it wrote ends with a carriage return or starts with a byte-order mark. On Windows, Python's print adds the carriage "
               "return, so write bytes",
    "bad-manifest": "The first line it wrote is no manifest that the protocol knows, or gives the echo back changed. On Windows, Python can read "
                    "sys.stdin in another encoding, which changes it, so read sys.stdin.buffer",
}
NO_WORDS = "an empty text"  # how a constraint that holds nothing is told
IN_WORDS = {"never-run": "never-run: no result yet for these exact files, tools and provider"}  # it may have run often, with others
A_DAY = 86_400_000  # ms, the longest a kernel can be asked to wait for one batch (decision 0038)
NAMED_AT_MOST = 5  # of the names that no run takes; how many more there are is said
# A policy that differs and has neither of these doubts was let in by an approval (decision 0055 rules 1 and 2).
NOT_COMPARED, NOT_APPROVED = "the policy was not compared with the reference it names", "the policy differs from its reference and no change of policy counts"
# The most that an act can show today: nothing here can vouch for its writer's words (conformance/README.md, project status scenarios).
IN_REACH, ON_ITS_WORD = ("self", "helper"), "declared"
AT_MOST = "than any act can show today (level helper, source declared at most)"


class Refused(Exception):
    """What was asked cannot be done, with what to do about it."""


def one_line(text: str) -> str:
    """Words from outside: whatever could start a line, or write over the ones above, is shown as its escape."""
    return "".join(char if char.isprintable() else repr(char)[1:-1] for char in text)


def held(path: pathlib.Path, what: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as err:
        raise Refused(f"{path.name} cannot be read here ({type(err).__name__}). {what}") from err


def code_of(project: pathlib.Path, program: str) -> list[str]:
    """Every file of a provider's folder counts as its code, so a change to any of them makes its results out of date.
    Left out are only what Python compiles and .DS_Store, which macOS writes when somebody looks at the folder."""
    inside = sorted((project / program).parent.rglob("*"))
    if linked := [path for path in inside if path.is_symlink() and path.is_dir()]:
        raise Refused(f"{linked[0].relative_to(project).as_posix()} is a link to a folder, and nobody would notice when a file there changes. Copy the folder instead")
    return [path.relative_to(project).as_posix() for path in inside
            if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store"]


def providers_here(project: pathlib.Path) -> dict[str, dict]:
    """The providers in the project's own providers/ folder, by the name each one gives itself."""
    here = {}
    for program in sorted(project.glob("providers/*/provider.py")):
        command = [sys.executable, program.relative_to(project).as_posix()]
        try:
            session = host.Session(command, project, [])
        except host.Refused as err:
            why = one_line(err.detail) or WHY.get(str(err), "")  # which field is wrong, if the host knows it
            raise Refused(f"{command[1]} does not answer as a provider does: {err}{'. ' + why if why else ''}") from err
        session.close()
        name = session.manifest["name"]
        if name in here:
            raise Refused(f"two folders of providers/ hold a provider called {name}")
        tools = session.manifest.get("tools", [])
        here[name] = {"command": command, "tools": {tool["name"]: tool.get("in_project") for tool in tools},
                      "asks": [(tool["name"], tool["constraint"]) for tool in tools if "constraint" in tool and "in_project" not in tool]}  # as a kernel does
    return here


def fault(items: list[dict], place: str) -> str | None:
    """What keeps the files at `place` from being measured as one tool, or None. tools/tooltree.py decides and says at which file.
    For a name it doesn't take, the part to change is named here: that can be a folder far above the file."""
    def broken(path: str) -> str | None:
        return pathcheck.check(path.encode("utf-8", "surrogatepass"), in_a_tool=True)

    try:
        tooltree.digest(items)
    except tooltree.Unusable as err:
        if err.at is None:
            return f"{place} has no file"
        above = [err.at[:end] for end, char in enumerate(err.at) if char == "/"]
        named = next(filter(broken, above), err.at)
        return {"bad-path": f"{place}/{named} is not a name that every platform can store ({broken(named)})",
                "colliding-paths": f"{place}/{err.at} is there twice",
                "link-not-utf8": f"the text of the link {place}/{err.at} is not UTF-8",
                "link-leaves-the-tree": f"the link {place}/{err.at} leads out of it"}.get(str(err), f"{place}/{err.at} is neither a file nor a link")
    return None


def listed(path: pathlib.Path, place: str) -> str | None:
    """Why the folder can't be a tool, or None."""
    try:
        return fault(tooltree.listing(path), place)
    except tooltree.Unusable:  # a listing has one reason for it
        return f"a part of {place} cannot be read"


def version_in(said: str) -> str | None:
    """The version in a program's words, or None if it isn't certain. It stands in the first line with a digit: where that names none with a dot, as in
    `java 21 2023-09-19`, a number further down belongs to something else. And nothing touches it: 24.0.0-rc.1 is another version than 24.0.0."""
    line = next((line for line in said.splitlines() if re.search(r"[0-9]", line)), "")
    word = next((word for word in re.split(r"[\s()\[\]{}\"'`,;]+", line) if re.search(r"[0-9]\.[0-9]", word)), "")
    named = NAMED.fullmatch(word)
    return named[1] if named else None


def version_of(program: str) -> str | None:
    """The version that a program says it has, or None. One that failed may name the version of another program in its error, and so may a warning:
    the error text is read only where nothing else was printed."""
    said = subprocess.run([program, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    return version_in(said.stdout if said.stdout.strip() else said.stderr) if said.returncode == 0 else None


def version_now(tool: dict) -> str:
    """A tool can be updated in place after the site file was written, and its version decides which checks get it. So it is asked again.
    There is nobody to ask for a version that you stated, nor for the one of a tool that stands in the project."""
    if tool["asked"] is None:
        return tool["version"]
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        if version := version_of(tool["asked"]):
            return version
    raise Refused(f"{tool['asked']} no longer says its version. Write {SITE.as_posix()} again with `use.py site`")


def tool_here(name: str, named: str | None, stated: str | None = None) -> dict:
    """Where a tool is, and the version it says it has, or the one you state for a tool that can't say it."""
    found, state_it = named or shutil.which(name), f"If that is the right one, say it with --tool-version {name}=VERSION"
    if stated is not None and not re.fullmatch(VERSION, stated):
        raise Refused(f"{stated} is no version: it has to be numbers with dots between them, such as 1.0")
    if found is None:
        raise Refused(f"there is no {name} on the PATH. Name it with --tool {name}=PATH")
    path = pathlib.Path(found).resolve()
    inside = [path] if path.is_file() else [path / part for part in (f"bin/{name}", f"bin/{name}.exe", name, f"{name}.exe")]
    program = next((each for each in inside if each.is_file()), None)
    if not path.exists():
        raise Refused(f"there is nothing at {found}")
    if program is None and stated is None:
        raise Refused(f"{found} is neither a program nor a folder that holds one called {name}, so nothing there can say its version. {state_it}")
    if path.is_file() and program.stat().st_size < SMALL:
        if named is None:
            raise Refused(f"{program} is a small file that loads the rest of {name} from elsewhere, so nobody would notice when that changes. "
                          f"Name a build that is one file, or a folder that holds all of it, with --tool {name}=PATH"
                          + (". For Node that is the program itself, bin/node or node.exe, in a download from nodejs.org" if name == "node" else ""))
        print(f"{program} is a small file. If it loads the rest of {name} from elsewhere, nobody will notice when that changes", file=sys.stderr)
    if path.is_dir() and (reason := listed(path, str(path))):
        raise Refused(f"the folder {path} cannot be measured whole: {reason}")
    if stated is not None:
        return {"name": name, "version": stated, "path": str(path), "asked": None}
    try:
        version = version_of(str(program))
    except OSError as err:
        raise Refused(f"{program} cannot be started by itself ({type(err).__name__}), so it cannot say its version. {state_it}") from err
    except subprocess.TimeoutExpired as err:
        raise Refused(f"{program} --version did not end within a minute. {state_it}") from err
    if version is None:
        raise Refused(f"{program} --version fails, or names no version that is numbers and dots alone, as 24.0.0-rc.1 isn't. {state_it}")
    return {"name": name, "version": version, "path": str(path), "asked": str(program)}


def stands_here(project: pathlib.Path, name: str, place: str) -> dict | str:
    """The tool a provider looks for in the project itself, such as the packages an installer put there (decision 0088), or why
    there is none. It has no version to state: its digest says what is in it."""
    if pathcheck.check(place.encode("utf-8", "surrogatepass")) is not None:
        raise Refused(f"a provider looks for the tool {name} at {place}, which is no place in a project")
    path = (project / place).resolve()
    if not path.is_dir():
        return f"there is no folder {place} in the project"
    return listed(path, place) or {"name": name, "version": "0", "path": str(path), "asked": None}


def write_site(project: pathlib.Path, named: dict[str, str], stated: dict[str, str], line: str) -> None:
    try:
        config = project_status.read_project(held(project / "dodona.toml", "Start this in the folder of your project"))
    except project_status.Stop as err:
        raise Refused(f"no kernel reads this dodona.toml: {err.detail}. dodona's docs/configuration.md says what one may hold") from err
    needed = sorted({binding["provider"] for binding in config["binding"] if set(project_status.SERVED) & set(binding["capabilities"])})
    here = providers_here(project)
    if lacking := [name for name in needed if name not in here]:
        raise Refused(f"dodona.toml names {', '.join(lacking)}, and no folder in providers/ holds it. Copy it there from dodona's own providers/, "
                      "or put your own there as providers/FOLDER/provider.py")
    wanted: dict[str, str | None] = {}  # each tool, and where in the project it stands if it does
    # A kernel gives a tool to checks alone, so what the provider of another binding asks for rules nothing out.
    checks = {binding["provider"] for binding in config["binding"] if "obligation.enumerate" in binding["capabilities"]}
    asks = {name: here[name].pop("asks", []) for name in needed}
    used = {tool for name in checks for tool in here[name]["tools"]}
    limits = [(tool, constraint, f"{name} says that it works with {constraint or NO_WORDS}") for name in sorted(checks) for tool, constraint in asks[name]]
    limits += [(table["name"], table["constraint"], f"dodona.toml asks for {table['constraint'] or NO_WORDS}") for table in config["tool"] if table["name"] in used]
    for name in needed:
        for tool, place in here[name].pop("tools").items():
            if wanted.setdefault(tool, place) != place:
                raise Refused(f"two providers look for the tool {tool} in different places")
    if unknown := sorted({*named, *stated} - set(wanted)):
        raise Refused(f"none of the providers uses {', '.join(unknown)}")
    if inside := sorted(tool for tool in {*named, *stated} if wanted[tool] is not None):
        raise Refused(f"the tool {inside[0]} is what stands in the project at {wanted[inside[0]]}, and nothing else")
    node = shutil.which("node")
    if node is None:
        raise Refused("there is no node on the PATH, and the kernel used here needs one")
    found = {name: tool_here(name, named.get(name), stated.get(name)) if place is None else stands_here(project, name, place) for name, place in sorted(wanted.items())}
    tools = [tool for tool in found.values() if isinstance(tool, dict)]
    for name, constraint, said in limits:  # a kernel gives a check no tool that one of them rules out (decision 0092)
        if not isinstance(tool := found.get(name), dict) or (fits := satisfies(tool["version"], constraint)):
            continue  # no provider uses it, it is left out anyway, or it fits
        if fits is None:
            raise Refused(f"{said}, and that is no constraint, so no check would get {name}. dodona's docs/configuration.md says how one is written")
        if wanted[name] is not None:
            raise Refused(f"{name} is what stands in the project at {wanted[name]}. That has the version 0 for a kernel, and {said}")
        raise Refused(f"{name} is {tool['version']}, and {said}. Name another with --tool {name}=PATH"
                      + ("" if name in stated else f", or its version with --tool-version {name}=VERSION if that is not the right one"))
    site = {"kernel": [node, str(ROOT / "kernel2" / "dodona-kernel2.js")],
            "executor": [sys.executable, str(ROOT / "conformance" / "provider" / "pinned_executor.py"), SITE.as_posix()],
            "tools": tools, "providers": {name: here[name] for name in needed}, "reference_line": line,
            "left_out": {name: wanted[name] for name, tool in found.items() if not isinstance(tool, dict)}}
    (project / SITE).parent.mkdir(exist_ok=True)
    (project / SITE).write_text(json.dumps(site, indent=1) + "\n", encoding="utf-8")
    shown = [f"{tool['name']} {tool['version']}" if wanted[tool["name"]] is None else tool["name"] for tool in tools]  # what stands in the project has no version
    print(one_line(f"{SITE.as_posix()} names the providers {', '.join(needed)}, the tools {', '.join(shown) or 'none'} and the reference line {line}"))
    for name, why_not in found.items():
        if isinstance(why_not, str):
            print(one_line(f"it leaves out {name}: {why_not}"))


def site_here(project: pathlib.Path) -> dict:
    site = host.strict_load(held(project / SITE, "Write it with `use.py site`"))
    if not isinstance(site, dict) or not {"kernel", "executor", "tools", "providers", "reference_line"} <= set(site) or any("asked" not in tool for tool in site["tools"]):
        raise Refused(f"{SITE.as_posix()} lacks a part. Write it again with `use.py site`")
    return site


def reference(project: pathlib.Path, line: str) -> tuple[str, dict | None]:
    """Where the policy of that line is read and that policy, or why there is none and nothing. If there is an origin, it is
    read from origin's line, even if that isn't here or holds no policy: whoever does the work can move this clone's own."""
    def git(*words: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "--no-replace-objects", *words], cwd=project, capture_output=True, timeout=60)

    def commit(ref: str) -> str:
        """The commit of exactly this ref. Elsewhere git also takes a tag of that name, and anybody who may push can make one."""
        return git("show-ref", "--verify", "--hash", ref).stdout.decode("ascii", "replace").strip()

    origin = git("remote", "get-url", "origin").returncode == 0
    ref = f"refs/remotes/origin/{line}" if origin else f"refs/heads/{line}"
    if not (at := commit(ref)):
        return f"{ref} is not here" + (f". Get it with `git fetch origin +refs/heads/{line}:{ref}`" if origin else ""), None
    shown = git("show", f"{at}:./policy.toml")
    if shown.returncode != 0:
        return f"{ref} holds no policy.toml", None
    try:
        return ref, policy_input.from_bytes(shown.stdout, check_schema=True)
    except policy_input.Retired as err:  # whoever takes that field out of the policy here gets a report before it is gone there
        return f"the policy on {ref} is one for an older dodona: {err}", None


def arrived(project: pathlib.Path, site: dict) -> list[str]:
    """What the site file left out and could name now. No check gets it until that is written again."""
    return [one_line(f"{place} can be used now, and could not when {SITE.as_posix()} was written, so no check gets the tool {name}. Write it again with `use.py site`")
            for name, place in sorted(site.get("left_out", {}).items()) if isinstance(stands_here(project, name, place), dict)]


def request(project: pathlib.Path, site: dict) -> tuple[dict, str]:
    """What the kernel is asked, and where the policy was read that this one is compared with, or why there is none."""
    if importlib.util.find_spec("jsonschema") is None:
        raise Refused("the policy is checked with the package jsonschema, which is not here. Install it for this project alone: "
                      f"python -m pip install --target {VALIDATOR.as_posix()} --require-hashes -r {ROOT / '.github' / 'schema-validator.txt'}")
    policy = policy_input.from_bytes(held(project / "policy.toml", "Without a policy nothing is required, and nothing can pass"), check_schema=True)
    where, anchor = reference(project, site["reference_line"])
    try:
        tools = [{"name": tool["name"], "version": version_now(tool), "digest": measured(pathlib.Path(tool["path"]), identity)} for tool in site["tools"]]
    except Unseen as err:
        raise Refused(f"{err}. If a tool has moved or changed, write {SITE.as_posix()} again with `use.py site`") from err
    against = {"reference_policy_identity": None} if anchor is None else {"reference_policy_identity": canonical.identity(anchor), "reference_policy": anchor}
    return {"root": str(project), "project": "dodona.toml", "policy": policy, "policy_source": "policy.toml", "as_of": int(time.time()),
            "reference_line": site["reference_line"], **against, "owner_ledger": "owner.ledger", "ledgers": ["out/dodona.ledger"],
            "site": {"platform": this_platform(), "writer": "local", "runner": "pinned", "deadline_ms": 60_000, "tools": tools,
                     "providers": {name: each if "code" in each else {**each, "code": code_of(project, each["command"][1])}
                                   for name, each in site["providers"].items()}}}, where


def claimed(project: pathlib.Path) -> dict[str, bool]:
    """Every file that a binding of dodona.toml claims, with whether a check can read it. None where that file or a folder can't
    be read: what is wrong with it is the kernel's to say, and this comes before the kernel."""
    try:
        bindings = [each for each in project_status.read_project((project / "dodona.toml").read_bytes())["binding"]
                    if any(served in each["capabilities"] for served in project_status.SERVED)]
        files = sorted(host.regular_files(project))
    except (project_status.Stop, host.Unreadable, OSError):
        return {}
    by = {name: [each for each in bindings if any(host.path_matches(pattern, name) for pattern in each.get("match", []))] for name in files}
    return {name: any("obligation.enumerate" in each["capabilities"] for each in its) for name, its in by.items() if its}


def refuse_one_name_for_two(names: list[str]) -> None:
    """Ask no kernel about a project in which one file can be read for another: a result from such a run counts for its key for good."""
    for first, second in pathcheck.collisions(names):
        raise Refused(f"{first} and {second} are one name where case doesn't count, as on the usual disks of a Mac and of Windows. "
                      "A run there could read one for the other. Rename one of them, or leave it out of `match` in dodona.toml")


def stops_checks(names: list[str]) -> list[str]:
    """What is said of the files whose names no run takes. Without it a project's checks are all refused and nothing says which
    file did it. The part to change is named, once, which can be a folder with many files."""
    def broken(path: str) -> str | None:
        return pathcheck.check(path.encode("utf-8", "surrogatepass"))

    parts = {}
    for name in filter(broken, names):
        above = [name[:end] for end, char in enumerate(name) if char == "/"]
        part = next(filter(broken, above), name)
        parts[part] = "it" if part == name else "a file in it"
    said = [one_line(f"{part} is not a name that a run takes ({broken(part)}), so no check that reads {what} can run. Rename it, or leave it out "
                     f"of `match` in dodona.toml. The rules are in {ROOT / 'protocol' / 'path-check.md'}") for part, what in parts.items()]
    more = len(said) - NAMED_AT_MOST
    return said[:NAMED_AT_MOST] + ([f"more names like these: {more}"] if more > 0 else [])


def ask(site: dict, verb: str, asked: bytes, project: pathlib.Path) -> dict:
    """The kernel's answer. No time limit: a run takes as long as its checks, and the kernel has limits of its own."""
    done = subprocess.run([*site["kernel"], verb], input=asked, capture_output=True, cwd=project)
    if done.returncode != 0:
        raise Refused(f"the kernel gave no answer to {verb}: {done.stderr.decode('utf-8', 'replace').strip()[-300:] or done.returncode}")
    return host.strict_load(done.stdout, limit=None)


def ended(answer: dict) -> int:
    """How this ends, for an answer that says how a project stands, and for any other."""
    if "project_status" in answer:
        return {"passed": 0, "failed": 1}.get(answer["project_status"], 2)
    return 2 if "refused" in answer else 0


def out_of_reach(policy: dict) -> list[str]:
    """The kinds of act of which this policy asks more than any act can show today, so that none of them counts (issue 458)."""
    vouched = {kind for kind, field in policy_input.SOURCES.items() if policy.get(field, ON_ITS_WORD) != ON_ITS_WORD}
    return sorted(kind for kind, level in policy["floors"].items() if level not in IN_REACH or kind in vouched)


def unreached(policy: dict) -> list[str]:
    """What this policy asks for and nothing can reach today: a floor for a kind of act, or a level of deferred criteria (decision 0097)."""
    said = [f"policy.toml asks more of an act of kind {kind} {AT_MOST}. So none counts until [separation.floor.{kind}] asks for no more than that"
            for kind in out_of_reach(policy)]
    scale, asked = project_status.SCALE, policy.get("min_shown", {}).get("deferred", "none")
    if scale.index(asked) > scale.index("asserted"):
        said.append(f"policy.toml asks for {asked} of a deferred criterion, and none can show more than asserted today. "
                    "So the score counts none until `deferred` in [minimum.shown] asks for no more than that")
    return said


def compared(answer: dict, where: str, there: dict | None) -> str:
    """The report's last line: which policy this one was compared with, and whether it is the same. `there` is that policy."""
    where, comparison = one_line(where), answer.get("policy_comparison", {})
    match comparison.get("comparison"):
        case "same":
            return f"policy the same as on {where}"
        case "differs":
            differs, doubts = f"policy not the same as on {where}", set(answer["project_doubts"])
            if NOT_APPROVED in doubts and "change-policy" in out_of_reach(there):
                return f"{differs}. No approval can let it count: the policy there asks more of one {AT_MOST}. It counts once the policy there is the same"
            if NOT_APPROVED in doubts:
                return (f"{differs}. To let it count, an act of kind change-policy in the owner's ledger has to name {comparison['change_identity']}. "
                        f"The policy there asks for {there['floors']['change-policy']} or better, and a later act of that kind can take it back (decision 0084)")
            return differs if NOT_COMPARED in doubts else (
                f"{differs}. An approval in the owner's ledger lets it count. The policy there says how far apart from the work that has to be, "
                "and nothing but the approval says that it was (decision 0074)")
        case _:
            return f"policy compared with nothing: {where}"


def says(who: str, *words: str | None) -> str:
    """Somebody else's words, on this line and under the name of who said them (decision 0082, rule 4)."""
    given = [status.printable_label(word) for word in words if word is not None]
    return f". {who} says: {': '.join(given)}" if given else ""


def why(check: dict) -> str:
    """Why a check has no answer, from the ledger. An entry for an unsupported check doesn't say whose reason it holds, and
    only a host writes that there was none (decision 0080)."""
    if undecided := check.get("undecided"):
        return says("The host" if undecided["by"] == "host" else "Its provider", undecided["reason"])
    reason = check.get("unsupported_reason")
    return says("The host" if reason == "no-reason-given" else "Its provider", reason)


def ruled_out(row: dict) -> str:
    """Why the checks of a binding go without a tool (decision 0092). v24.23.0 beside >=22 looks as if it fitted, so the report says when nothing could be compared."""
    clean, why_not = status.printable_label, ""
    if satisfies("0", row["constraint"]) is None:
        why_not = ". That is no constraint, so it accepts no version"
    elif satisfies(row["version"], row["constraint"]) is None:
        why_not = ". Those can't be compared: a version is numbers with dots between them"
    asks = "dodona.toml asks for" if row["by"] == "project" else "the provider of that binding says that it works with"
    return (f"no check of binding {clean(row['binding'])} gets the tool {clean(row['tool'])}. Its version is {clean(row['version'])}, "
            f"and {asks} {clean(row['constraint']) or NO_WORDS}{why_not}")


def granted(given: dict) -> str:
    """What results rest on and nobody checked, in their provider's words (decision 0093). Each text is in quotes, because it can hold whatever would part it from the next."""
    texts = ", ".join('"' + status.printable_label(item).replace('"', '\\"') + '"' for item in given["items"])
    return f"takes for granted, its provider says: {texts}" + ("" if given.get("stated", True) else ". Another result that counts here doesn't say what it takes for granted")


def kept(project: pathlib.Path) -> dict[str, int]:
    """The folder of each run whose output is still there, and when it was written."""
    found = {}
    for path in project.glob(f"{RUNS}*/{PRINTED}"):
        if FOLDER.fullmatch(path.parent.name):  # any other folder is no run's, and its name could hold a line of its own
            with contextlib.suppress(OSError):  # it went away meanwhile
                about = path.stat()
                if stat.S_ISREG(about.st_mode):
                    found[path.parent.name] = about.st_mtime_ns
    return found


def runs_of(result: dict) -> dict[str, str | None]:
    """The folder of each run that a result rests on, by the name conformance/provider/pinned_executor.py gives it, and the
    digest of what that run printed."""
    runs = result.get("runs")
    return {f"r{run['number']}-{run['key'].removeprefix('sha256:')[:16]}": run.get("output") for run in (runs if isinstance(runs, list) else [])
            if isinstance(run, dict) and type(run.get("number")) is int and isinstance(run.get("key"), str) and KEY.fullmatch(run["key"])}


def printed(project: pathlib.Path, result: dict) -> list[str]:
    """The folders that still hold what this result's runs printed. A folder may have been written again, so its bytes are compared.
    A file that can't be read is left out: the report says the rest all the same."""
    def holds(file: pathlib.Path, digest: str | None) -> bool:
        try:
            return file.is_file() and identity(file.read_bytes()) == digest
        except OSError:
            return False
    return [folder for folder, digest in runs_of(result).items() if holds(project / RUNS / folder / PRINTED, digest)]


def output(folders: list[str]) -> str:
    return " and ".join(f"{RUNS}{folder}/{PRINTED}" for folder in folders)


def looked_at_no_code(name: str, told: dict, criterion: dict, credit: str) -> str:
    """Why a criterion shows no level, or on whose word it shows one, where none of its checks looked at code (decision 0099). `credit` names the
    planted mistakes of conformance checks that reach what it would show otherwise (decision 0100)."""
    if told["declared"]:
        return f"  criterion {name} is not about code, as its owner has confirmed, and none of its checks looked at any"
    reaches = "" if told["level"] == "none" else f" What they did look at reaches {told['level']}{f' ({credit})' if credit else ''}."
    declared = criterion.get("not_applicable", [])
    return (f"  criterion {name} shows no level: none of its checks looked at code.{reaches} "
            + ("The criterion declares that it is not about code, and that counts once its owner has confirmed it" if "specification-code" in declared else
               f'If the criterion is not about code, its owner can declare that and confirm it: "not_applicable": {json.dumps([*declared, "specification-code"])}'))


def compares(judged: dict) -> str:
    """Which code a conformance check compares with which specification, and through which files (decision 0100): it is worth no more than they are."""
    code, specification, mapping = (status.printable_label(status.some_of(judged[role])) for role in ("targets", "specified_by", "mapping"))
    return f"  compares {code} with its specification in {specification}, through {mapping}"


def short(answer: dict, notes: list[str], project: pathlib.Path, before: dict[str, int]) -> list[str]:
    """The report as an agent reads it first: every status, for whatever is not passed the reason, and what the model asks of
    each intent's headline: how strong the evidence is and how far apart the work and its judging were (MODEL.md, Separation).
    `notes` are the lines that the kernel doesn't know of. `before` holds the runs whose output was there when this began."""
    report, clean = answer["report"], status.printable_label
    lines = [f"project {answer['project_status']}"] + [f"  doubt: {doubt}" for doubt in answer["project_doubts"]]
    lines += [f"policy.toml states {clean(field)}, and no rule applies it" for field in answer["policy_not_applied"]]
    lines += [f"intent {clean(name)} is required, and no intent has that id" for name in answer["judged"]["policy"]["required"] if name not in report["intents"]]
    unshown = {row["intent"]: row["criteria_not_shown"] for row in status.native_criteria(answer)["intents"]}
    for name, intent in sorted(report["intents"].items()):
        missing, apart, asked = unshown[name], intent["separation"], intent["exceptions"]
        lines.append(f"intent {clean(name)} {intent['status']}"
                     + (f", not shown: {'criterion' if len(missing) == 1 else 'criteria'} {', '.join(map(clean, missing))}" if missing else ""))
        level, weakest = intent["shown"]["level"], intent["shown"]["weakest_criterion"]
        credit = status.given_by(answer, name, weakest, level)
        lines.append(f"  evidence: {level}{clean(f' (criterion {weakest}, {credit})') if credit else ''}, separation: {apart['weakest']} ({apart['act']}), {apart['apart_or_better']} of {apart['of']} acts apart or better"
                     + (f", exceptions: {asked['counted']} that count and {asked['below_floor']} below the floor" if asked["counted"] or asked["below_floor"] else ""))
        if intent["status"] == "draft":
            lines.append(f"  no confirmation counts for this intent and its checks as they are now: {intent['baseline']}")
        lines += [f"  criterion {clean(each)} is linked to no check: none has a name it asks for"
                  for each, criterion in sorted(answer["judged"]["intents"][name]["criteria"].items())
                  if criterion["gate"] != "deferred" and not criterion["checked_by"]]
        lines += [f"  criterion {clean(row['criterion'])} asks for {clean(row['pattern'])}, and no check has such a name" for row in answer["not_matched"] if row["intent"] == name]
        lines += [looked_at_no_code(clean(each), told, answer["judged"]["intents"][name]["criteria"][each], clean(status.given_by(answer, name, each, told["level"])))
                  for each, told in sorted(intent.get("no_code_checked", {}).items())]
        lines += [clean(f"  criterion {each} {status.too_low(told, 'policy.toml', status.conformance_checks(answer, name, each))}")
                  for each, told in sorted(intent.get("below_minimum", {}).items())]
    lines += map(ruled_out, answer["not_given"])
    asks = answer["judged"]["policy"].get("non_vacuity") is True
    links = [(intent, ident, criterion, check) for intent, item in answer["judged"]["intents"].items() for ident, criterion in item["criteria"].items() for check in criterion["checked_by"]]
    rested_on = {link[-1] for link in links}
    waited_for = {link[-1] for link in links if status.rests_on_results(answer, *link)}
    guards = {name: item.get("defect_of") for name, item in answer["judged"].get("obligations", {}).items()}
    loose = status.too_loose(answer)
    keys = {name: canonical.identity(item["preimage"]) for name, item in answer["judged"].get("obligations", {}).items()}
    results = [each for each in status.results_of(answer["judged"]) if each["core_key"] == keys.get(each["obligation"])]  # of the files as they are now
    for name, item in sorted(report["obligations"].items()):
        lines.append(f"check {clean(name)} {item['status']}" + (f" ({IN_WORDS.get(item['reason'], item['reason'])})" if "reason" in item else "") + why(item))
        if "mapping" in (one := answer["judged"].get("obligations", {}).get(name, {})) and "defect_of" not in one:  # a planted defect is told by its check
            lines.append(compares(one))
        if name in loose:  # each run repeats such a check, also where nothing waits for it
            held_back = "it does not count: " if name in waited_for else "it shows nothing: " if asks and guards.get(name) in rested_on else ""
            lines.append(f"  {held_back}policy.toml asks for {loose[name]}. Each run checks it again")
        if asks and name in rested_on and item["status"] == "passed" and item.get("non_vacuous") in ("none-planted", "not-shown"):
            lines.append("  it does not count: " + ("no mistake is planted for it, and policy.toml asks for one" if item["non_vacuous"] == "none-planted" else status.not_shown(answer, name)))
        if item.get("trusted_base", {}).get("items"):
            lines.append("  " + granted(item["trusted_base"]))
        if item["status"] == "failed":
            failures = [each for each in reversed(results) if each["obligation"] == name and each["verdict"] == "failed"]
            for each in failures:
                if folders := printed(project, each):
                    when = "" if each is failures[0] else " at an earlier failure"  # the last one can have printed something else
                    lines.append(f"  what it printed{when} is in {output(folders)}")
                    break
    had = [item["isolation"] for item in report["obligations"].values() if item.get("isolation") in project_status.ISOLATION]
    if had:
        lines.append("isolation of the runs, by their executors' own word: "
                     + ", ".join(f"{word} for {had.count(word)} check{'' if had.count(word) == 1 else 's'}" for word in reversed(project_status.ISOLATION) if word in had))
    lines += [f"binding {clean(row['binding'])} {granted(row)}" for row in answer["trusted_base"] if row["items"]]
    for name in answer["not_checkable"]:
        refusals = [row for row in answer["not_checkable_why"] if row["name"] == name]
        several = len({row["binding"] for row in refusals}) > 1
        lines += [f"no check can be made of {clean(name)}" + (f" in binding {clean(row['binding'])}" if several else "") + says("Its provider", row.get("code"), row.get("detail"))
                  for row in refusals or [{}]]
    if counts := answer.get("counts"):
        not_run = {"reused": "had a result already", "known_unsupported": "known to be unsupported"}
        ended = ", ".join(f"{counts[how]} {not_run.get(how, how)}" for how in ("passed", "failed", "error", "unavailable", "unsupported", "refused", *not_run) if counts[how])
        lines.append(f"ran {counts['checked']} of {counts['obligations']} checks" + (f": {ended}" if ended else ""))
        lines += [f"  {clean(row['name'])} ended as {row['ended']}" + says("Its provider", row.get("provider_reason")) + says("The host", row.get("reason")) for row in answer["not_answered"]]
        # A check without an answer has no result to name its runs: they are the ones of this time that no result names.
        there, named = kept(project), {folder for each in results for folder in runs_of(each)}
        if folders := sorted((folder for folder, at in there.items() if before.get(folder) != at and folder not in named), key=lambda folder: (there[folder], folder)):
            lines.append(f"  what {'it' if len(answer['not_answered']) == 1 else 'they'} printed is in {output(folders)}")
    return [*lines, *notes]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    verbs = ap.add_subparsers(dest="verb", required=True)
    for_site = verbs.add_parser("site")
    for_site.add_argument("--tool", action="append", default=[], metavar="NAME=PATH", help="a tool that the PATH does not lead to")
    for_site.add_argument("--tool-version", action="append", default=[], metavar="NAME=VERSION", help="the version of a tool that cannot say it itself")
    for_site.add_argument("--line", default="main", metavar="NAME", help="the line whose policy.toml yours is compared with, if it isn't main")
    for_status = verbs.add_parser("status")
    for_status.add_argument("--json", action="store_true", help="print the kernel's whole answer")
    for_run = verbs.add_parser("run")
    for_run.add_argument("--json", action="store_true", help="print the kernel's whole answer")
    for_ask = verbs.add_parser("ask")
    for_ask.add_argument("command", metavar="VERB")
    for_ask.add_argument("file", metavar="FILE", type=pathlib.Path)
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # a name the console cannot show must not end the report
    project = pathlib.Path.cwd().resolve()
    if (project / VALIDATOR).is_dir():
        sys.path.insert(0, str(project / VALIDATOR))
    try:
        if args.verb == "site":
            named, stated = (dict(each.partition("=")[::2] for each in said) for said in (args.tool, args.tool_version))
            if not all(named.values()):
                ap.error("--tool takes NAME=PATH")
            if not all(stated.values()):
                ap.error("--tool-version takes NAME=VERSION")
            write_site(project, named, stated, args.line)
            return 0
        site = site_here(project)
        if args.verb == "ask":
            answer = ask(site, args.command, held(project / args.file, "It is the request to hand over"), project)
            print(json.dumps(answer))
            return ended(answer)
        asked, where = request(project, site)
        files = claimed(project)
        refuse_one_name_for_two([*files])
        before = kept(project)
        if args.verb == "run":  # the executor does a batch one run after another, and a kernel would wait only for the longest of them
            asked |= {"ledger": "out/dodona.ledger", "executor": site["executor"], "batch_wait_floor_ms": A_DAY}
        answer = ask(site, args.verb, json.dumps(asked).encode("utf-8"), project)
        if "refused" in answer:
            raise Refused(f"the kernel refuses this project: {answer['refused']}: {answer['detail']}")
        notes = [*arrived(project, site), *stops_checks([name for name, read in files.items() if read]), *unreached(asked["policy"]),
                 compared(answer, where, asked.get("reference_policy"))]
        if args.json:
            print(json.dumps(answer))
            print("\n".join(notes), file=sys.stderr)
        else:
            print("\n".join(short(answer, notes, project, before)))
        return ended(answer)
    except (Refused, host.Refused, policy_input.NotValid, ValueError, OSError, subprocess.SubprocessError) as err:
        print(f"refused: {one_line(str(err))}", file=sys.stderr)
        return 2
    except Exception:  # not foreseen: Python would end with 1, which says that the project failed
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
