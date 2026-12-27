"""Whether a run may cite a completed run over the same inputs instead of planting every defect again (decisions 0067 and 0089).

    python .github/site/cite_run.py find RECORD DIRECTORY [--checkout FOLDER]
    python .github/site/cite_run.py check DIRECTORY [--checkout FOLDER]
    python .github/site/cite_run.py recheck DIRECTORY RUN FILE [--checkout FOLDER]

`find` reads RECORD, what shard_tree.py measured on this machine, and looks for one run to cite. It goes back through main's
history from the commit checked out, as long as the listed files are the same, and takes the nearest run that planted its own
defects and succeeded. At each commit that is its push to main, or else a run which the pull request merged there had made
before. A pull request starts with its own earlier runs, and any other event looks at none. GitHub does not say which files a
pull request's run had, so git has to show that they were these, whichever commit of main the run met. The run's digest must be
the same, its logs must reconcile again, and no completed miss may be on record for that digest. That is looked up last, in every
run on main and of every pull request that main has taken in, however many other files main has held since.
DIRECTORY then holds the cited receipts and logs and citation.json. Without such a run nothing is written, and the reason is
printed. That is not a failure: the shards run. The same holds for a run (GITHUB_RUN_ID) whose earlier attempt planted the
defects itself.

`check` verifies DIRECTORY against the commit checked out, without asking anybody.

`recheck` is for the trace: it asks again for the cited run, and for a miss that was already on record when RUN, the citing
run, looked. It writes the cited run's facts to FILE and fails on anything it cannot confirm.

Each asks git about FOLDER, or else about the checkout that this script stands in. The workflow starts the copy in the tree of
listed files and names the checkout: beside this script, a file that nobody lists could stand in for a module it imports.
"""
from __future__ import annotations

import argparse
import datetime
import itertools
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse
from collections.abc import Iterator

import shard_tree
from reconcile_trace import REPOSITORY, ReconciliationError, github_api, read_trace_members
from shard_tree import ROOT, Refused, git

import canonical  # noqa: E402  shard_tree puts tools/ on the path
from kit_adequacy import distinct_fields, reconcile_shards  # noqa: E402

SCHEMA = "https://dodona.dev/schemas/shard-citation/v1"
WORKFLOW = ".github/workflows/checks.yml"
SITE = ".github/"  # the workflow, the list, and every script that builds a tree, computes a digest or verifies a citation
LOOKUP = "Look for a run to cite"
SHARDS = 8
KERNELS = {"rust": ("Rust planted defects (shard {})", "planted defects (first kernel)", "kernel/defects.json"),
           "javascript": ("JavaScript planted defects (shard {})", "planted defects (second kernel)", "kernel2/defects.json")}
SHARD_JOBS = {shard.format(index + 1): (kernel, index) for kernel, (shard, _, _) in KERNELS.items() for index in range(SHARDS)}
SUMMARIES = tuple(summary for _, summary, _ in KERNELS.values())
KEPT_DAYS = 90  # how long the host keeps artifacts: a miss older than that cannot be found
LISTED = 1000  # the host lists no more runs than this for one question, however many there are
JOBS = 30  # jobs asked for at a time: a hundred take the host about as long as it allows itself, and then it gives no answer
BASE_CHANGES = ("base_ref_changed", "automatic_base_change_succeeded", "base_ref_force_pushed")  # after one of these, a run met what main does not hold
SHA = re.compile(r"[0-9a-f]{40}")
FACTS = ("id", "path", "event", "head_branch", "head_sha", "status", "conclusion", "run_attempt")


class NotCited(Exception):
    """No run may be cited, so the shards run. The message says why."""


class TooMany(NotCited):
    """There are more runs than the host lists for one question."""


def is_ours(run: dict, *events: str) -> bool:
    """Whether a run is this repository's own checks workflow, for one of its own branches, started by one of these events."""
    return (run.get("path") == WORKFLOW and run.get("event") in events
            and (run.get("repository") or {}).get("full_name") == REPOSITORY
            and (run.get("head_repository") or {}).get("full_name") == REPOSITORY)


def on_main(run: dict, *events: str) -> bool:
    """Whether a run of ours was on main."""
    return is_ours(run, *events) and run.get("head_branch") == "main"


def planted_itself(run: dict, host) -> bool:
    """Whether a run succeeded with its own shards. A run that cites another skipped them, so citations never chain."""
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        return False
    jobs = host.jobs(run["id"], run["run_attempt"])
    names = [job["name"] for job in jobs]
    ended = {job["name"]: job["conclusion"] for job in jobs}
    return len(set(names)) == len(names) and all(ended.get(name) == "success" for name in (*SHARD_JOBS, *SUMMARIES))


def same_files(commit: str, host) -> Iterator[str]:
    """The commits of main's history, back from `commit` itself, as long as their listed files are the same. What ran before that ran others."""
    return itertools.takewhile(lambda here: host.files(here) == host.files(commit), host.first_parents(commit))


def before_merging(commit: str, host, own: list[str] | None = None) -> list[tuple[str, dict]]:
    """The runs that pull requests had made before main took them in, each with the commit that did, the nearest first.

    When `commit` is a pull request's test merge, `own` names its branch, or nothing if the pull request goes elsewhere than into main."""
    found, taken = [], host.taken(commit)
    for here in same_files(commit, host):
        branches = [] if here not in taken.values() else own if here == commit and own is not None else host.merged(here)
        runs = [run for run in (host.runs("pull_request") if branches else [])
                if is_ours(run, "pull_request") and run["head_branch"] in branches and taken.get(run["head_sha"]) == here]
        found += [(here, run) for run in sorted(runs, key=lambda run: run["created_at"], reverse=True)]
    return found


def doubt(here: str, run: dict, commit: str, host) -> str | None:
    """Why a pull request's run, made before `here` merged it, may not speak for `commit`. None when git alone shows that it does.

    GitHub names the head of such a run. What ran was a merge of that head with main as it stood then, so each merge it can have been is made
    again, and all must give the listed files of `commit`. No commit of main it can have met may differ in a file of the site either: a pull
    request that changes the workflow, or a script that vouches for a run, cannot vouch for itself. Nor may it have held a file, listed or
    not, that neither that commit of main nor `here` holds. Such a file may have stood in for a module of one of those scripts."""
    opened = [each for each in host.opened(run["head_branch"]) if each["created_at"] <= run["created_at"]]
    if not opened or any(each["base"] != "main" or each["moved"] for each in opened):
        return "it can have been merged with another branch than main"
    ours, site, kept = host.files(commit), host.files(commit, SITE), host.paths(here)
    for base, tree in host.tested(run["head_sha"], here):
        if host.files(base, SITE) != site or host.files(tree) != ours:
            return f"git does not show that it ran the listed files of {commit}"
        if gone := host.paths(tree) - host.paths(base) - kept:
            return f"it held {min(gone)!a}, which {here} does not, and nothing shows what that did there"
    return None


def require_one_line(commit: str, host) -> None:
    """Refuse when main once pointed to a commit that its own line, up to `commit`, has left. That is so after main was moved onto a branch that
    had merged it. Git's first parents then name commits of the branch, not those that a run met."""
    if left := {run["head_sha"] for run in host.runs("push") if on_main(run, "push")} & host.taken(commit).keys():
        raise NotCited(f"main once pointed to {min(left)}, which its own history up to {commit} holds only beside its line")


def candidate(event: str, commit: str, host, pulled: list[tuple[str, dict]]) -> dict:
    """The one run this event may cite, whatever its digest is: the nearest over the same files that planted its own defects and succeeded."""
    if event not in ("push", "pull_request"):
        raise NotCited(f"a run started by {event} plants every defect itself")
    pushed: dict[str, list[dict]] = {}
    for run in host.runs("push"):
        if on_main(run, "push") and run["head_sha"] != commit:
            pushed.setdefault(run["head_sha"], []).append(run)
    passed = []
    for here in same_files(commit, host):
        for run in pushed.get(here, []):
            if planted_itself(run, host):
                return run
        for merged, run in pulled:
            if merged == here and planted_itself(run, host):
                why = doubt(here, run, commit, host)
                if why is None:
                    return run
                passed.append(f"; run {run['id']} at {run['head_sha']} of a pull request is passed over, because {why}")
    raise NotCited(f"no earlier run over the listed files of {commit} planted its own defects and succeeded" + "".join(passed))


def is_miss(output: str) -> bool:
    """Whether a shard finished and reported a planted defect that nothing caught, or that the named cases did not."""
    lines = output.removesuffix("\n").split("\n")
    try:
        last = json.loads(lines[-1], object_pairs_hook=distinct_fields)
    except ValueError:
        return False
    finished = isinstance(last, dict) and "shard_caught" in last and last.get("finished", True) is True
    return finished and any(re.match(r"(?:MISSED|MISLABELLED)\b", line) for line in lines[:-1])


def shard_runs(jobs: list[dict]) -> list[dict]:
    """Each shard job that ran, once. A re-run lists the jobs it did not run again under its own attempt, with their old times."""
    ran: dict[tuple, dict] = {}
    for job in sorted(jobs, key=lambda job: job["run_attempt"]):
        if job["name"] in SHARD_JOBS:
            ran.setdefault((job["name"], job["started_at"], job["completed_at"]), job)
    return list(ran.values())


def require_no_miss(inputs: str, commit: str, host, *, before: str | None = None) -> None:
    """Refuse when a push or manual run on main, or the run of a pull request that main has taken in, finished a shard over `inputs` in any
    attempt and reported a miss. It doesn't matter how long ago that was, or what main has held since.

    A shard that failed without saying what it ran or found may be a miss, so it is refused as well. With `before`, only
    shards that ended before that moment count: a later miss stops the next citation, not one already made."""
    # A pull request may also have ended by a push of its very head, so main's own commits count too, but for the first of all.
    ours, taken = host.files(commit), {here: here for here in host.first_parents(commit)[:-1]} | host.taken(commit)
    runs = [run for event in ("push", "workflow_dispatch") for run in host.runs(event) if on_main(run, event) and host.files(run["head_sha"]) == ours]
    runs += [run for run in host.runs("pull_request")
             if run["head_sha"] in taken and (run["conclusion"] != "success" or run["run_attempt"] > 1)  # what ended well at once has no failed shard
             and host.may_have_had(run["head_sha"], taken[run["head_sha"]], commit)]
    for run in runs:
        for job in shard_runs(host.jobs(run["id"])):
            if job["conclusion"] != "failure" or before is not None and job["completed_at"] > before:
                continue
            kernel, index = SHARD_JOBS[job["name"]]
            planting = [step for step in job.get("steps") or [] if step["name"].startswith("Plant the ")]
            if not job.get("steps") or len(planting) == 1 and planting[0]["conclusion"] != "failure":
                continue  # no machine took it, or it failed outside the planting, or was stopped in it
            where = f"shard {index} of the {kernel} kernel in run {run['id']}, attempt {job['run_attempt']}"
            try:
                kept = host.artifact(run["id"], f"shard-outcome-{kernel}-{index}-{job['run_attempt']}")
                ran, said = json.loads(kept["inputs.json"])["inputs"], kept["output.log"].decode("utf-8")
            except (NotCited, KeyError, ValueError, TypeError) as error:
                raise NotCited(f"{where} failed and does not say what it found: {error}") from error
            if ran == inputs and is_miss(said):
                raise NotCited(f"{where} reported a planted defect that was missed, over the same inputs")


def verified(folder: pathlib.Path, commit: str, inputs: str, root: pathlib.Path = ROOT) -> dict[str, dict]:
    """The receipts of both kernels in `folder`, reconciled again from their logs: they ran `commit` over `inputs`."""
    receipts = {}
    for kernel, (_, _, manifest) in KERNELS.items():
        try:
            receipt = json.loads((folder / kernel / "receipt/mutation-receipt.json").read_bytes(), object_pairs_hook=distinct_fields)
            # The manifest is one of the inputs, so this commit's is the one the cited shards ran.
            again = reconcile_shards(root / manifest, folder / kernel / "logs", kernel, SHARDS, commit=commit)
        except (OSError, ValueError, KeyError) as error:
            raise NotCited(f"the cited {kernel} logs do not reconcile: {error}") from error
        if canonical.encode(receipt) != canonical.encode(again):
            raise NotCited(f"the cited {kernel} receipt is not what its logs say")
        if receipt["inputs"] != inputs:
            raise NotCited(f"the cited {kernel} shards ran other inputs")
        receipts[kernel] = receipt
    return receipts


def check(folder: pathlib.Path, commit: str, root: pathlib.Path = ROOT) -> dict:
    """The citation in `folder`, once it is shown to join the commit it names to `commit` by one digest."""
    said = json.loads((folder / "citation.json").read_bytes(), object_pairs_hook=distinct_fields)
    if not isinstance(said, dict) or set(said) != {"schema", "commit", "files", "toolchain", "inputs", "cited"} or said["schema"] != SCHEMA:
        raise NotCited("citation.json is not a citation")
    cited = said["cited"]
    if (not isinstance(cited, dict) or set(cited) != {"run_id", "run_attempt", "commit", "head"}
            or not all(SHA.fullmatch(str(cited[name])) for name in ("commit", "head"))
            or any(type(cited[name]) is not int or cited[name] < 1 for name in ("run_id", "run_attempt"))):
        raise NotCited("the citation does not name one attempt of one run, the commit it ran and the head it was started for")
    if said["commit"] != commit:
        raise NotCited("the citation was made for another commit")
    if said["files"] != shard_tree.of_commit(root, commit) or said["inputs"] != shard_tree.inputs(said["files"], said["toolchain"]):
        raise NotCited("the citation's digest is not of this commit's files and the toolchain it names")
    verified(folder, cited["commit"], said["inputs"], root)
    return said


def find(record: dict, event: str, folder: pathlib.Path, host, citing: int, root: pathlib.Path = ROOT, own: list[str] | None = None) -> dict:
    """Write the run that `citing` may cite into `folder`, or raise NotCited and leave nothing there."""
    if any(name.startswith(("plant-", "shard-outcome-")) for name in host.names(citing)):
        raise NotCited("an earlier attempt of this run planted the defects itself, and a run counts either its own shards or cited ones")
    require_one_line(record["commit"], host)
    pulled = before_merging(record["commit"], host, own)
    run = candidate(event, record["commit"], host, pulled)
    held = {}
    for kernel in KERNELS:
        name = "mutation-receipt.json"
        held[f"{kernel}/receipt/{name}"] = host.artifact(run["id"], f"mutation-receipt-{kernel}")[name]
        # The digest is compared before any log is fetched.
        receipt = json.loads(held[f"{kernel}/receipt/{name}"])
        if receipt.get("inputs") != record["inputs"]:
            raise NotCited(f"run {run['id']} at {run['head_sha']} ran other inputs: {receipt.get('inputs')}, and here they are {record['inputs']}")
    for kernel, index in SHARD_JOBS.values():
        held[f"{kernel}/logs/plant-{kernel}-{index}/shard-{index}.log"] = host.artifact(run["id"], f"plant-{kernel}-{index}")[f"shard-{index}.log"]
    # Only the receipts of a pull request's run name the commit it ran, the test merge. `check` holds all of them to that one.
    ran = run["head_sha"] if run["event"] == "push" else receipt.get("commit")
    said = {"schema": SCHEMA, **record, "cited": {"run_id": run["id"], "run_attempt": run["run_attempt"], "commit": ran, "head": run["head_sha"]}}
    held["citation.json"] = (json.dumps(said, indent=2) + "\n").encode("utf-8")
    building = folder.with_name(folder.name + ".part")
    for name, data in held.items():
        (building / name).parent.mkdir(parents=True, exist_ok=True)
        (building / name).write_bytes(data)
    check(building, record["commit"], root)
    require_no_miss(record["inputs"], record["commit"], host)
    building.rename(folder)
    return said


def recheck(folder: pathlib.Path, commit: str, citing: int, host, root: pathlib.Path = ROOT) -> dict:
    """The cited run's facts, after asking for it again on behalf of the trace of `commit`."""
    said = check(folder, commit, root)
    require_one_line(commit, host)
    pulled = before_merging(commit, host)
    # Asked for by its attempt: running the cited run again later does not change what was cited.
    run = host.run(said["cited"]["run_id"], said["cited"]["run_attempt"])
    if any(run.get(name) != said["cited"][ours] for name, ours in (("id", "run_id"), ("run_attempt", "run_attempt"), ("head_sha", "head"))):
        raise NotCited("the cited run is not the attempt or the head the citation names")
    if on_main(run, "push"):
        shown = said["cited"]["commit"] == run["head_sha"]
    else:
        # The host gives an attempt its own time. What it ran was fixed when the run began, and `pulled` holds that.
        shown = any(each["id"] == run["id"] and is_ours(run, "pull_request") and doubt(here, each, commit, host) is None for here, each in pulled)
    if not shown or not planted_itself(run, host):
        raise NotCited("the cited run is not a successful one that planted its own defects on main, or over files that git shows")
    looked = [job for job in host.jobs(citing) if job["name"] == LOOKUP and job["conclusion"] == "success"]
    if not looked:
        raise NotCited("the citing run has no completed lookup")
    require_no_miss(said["inputs"], commit, host, before=max(job["started_at"] for job in looked))
    return {name: run[name] for name in FACTS}


class History:
    """What git says about the commits of a checkout, without asking anybody."""

    def __init__(self, root: pathlib.Path = ROOT):
        self.root = root
        self._files: dict[tuple[str, str], str | None] = {}
        self._others: dict[tuple[str, str], set[tuple[str, str, str]]] = {}
        self._listed: dict[str, dict[str, tuple[str, str]]] = {}

    def first_parents(self, commit: str) -> list[str]:
        return git(self.root, "rev-list", "--first-parent", commit).decode("ascii").split()

    def files(self, commit: str, under: str = "") -> str | None:
        """What identifies the listed files of a commit or a tree, or of one folder in it. None for one from before there was a list. Where the
        list can't be read, as after a conflict in it, no shard ran, so its files are nobody else's."""
        if (commit, under) not in self._files:
            try:
                self._files[commit, under] = shard_tree.objects(self.root, commit, under)
            except (Refused, ValueError):
                self._files[commit, under] = f"{commit} has no list that can be read"
        return self._files[commit, under]

    def paths(self, commit: str) -> set[str]:
        """The name of every tracked file of a commit or a tree, whether a shard lists it or not."""
        return set(shard_tree.tracked(self.root, commit))

    def taken(self, commit: str) -> dict[str, str]:
        """Each commit that main's history, up to `commit`, got from a branch, and the commit of main that merged it."""
        parents = {each: rest for each, *rest in map(str.split, git(self.root, "rev-list", "--parents", commit).decode("ascii").splitlines())}
        main = self.first_parents(commit)
        own, found = set(main), {}
        for here in reversed(main):
            waiting = parents[here][1:]
            while waiting:
                each = waiting.pop()
                if each not in own and each not in found:
                    found[each] = here
                    waiting += parents[each]
        return found

    def met(self, head: str, here: str) -> list[str]:
        """The commits of main with which `head` can have been merged for a test before `here` took it in: each that `head` does not hold,
        and the newest that it does."""
        main = self.first_parents(here)[1:]
        if not main:
            raise NotCited(f"{here} has no parent, so nothing shows what a run of {head} met")
        return main[:len(git(self.root, "rev-list", "--first-parent", main[0], f"^{head}").decode("ascii").split()) + 1]

    def tested(self, head: str, here: str) -> list[tuple[str, str]]:
        """Every such merge: the commit of main, and the tree. Where the two conflict, the files in question hold both sides, with git's
        marks. So such a merge gives the same listed files only if the conflict is in none of them."""
        return [(base, self._merged(base, head)) for base in self.met(head, here)]

    def may_have_had(self, head: str, here: str, commit: str) -> bool:
        """Whether one of these merges has the listed files of `commit`. What main and `head` have alike, their merge has too. So if that
        is another version of one of these files, the merge isn't made: there are hundreds, and nearly all are settled by this."""
        return any(not self._otherwise(base, commit) & self._otherwise(head, commit) and self.files(self._merged(base, head)) == self.files(commit)
                   for base in self.met(head, here))

    def _otherwise(self, one: str, commit: str) -> set[tuple[str, str, str]]:
        """The listed files of `commit` that `one` has too, but in another version."""
        if (one, commit) not in self._others:
            if commit not in self._listed:
                held = shard_tree.tracked(self.root, commit)
                self._listed[commit] = {path: held[path] for path in shard_tree.listed(self.root, commit, held)}
            there = shard_tree.tracked(self.root, one)
            self._others[one, commit] = {(path, *there[path]) for path, held in self._listed[commit].items() if there.get(path, held) != held}
        return self._others[one, commit]

    def _merged(self, base: str, head: str) -> str:
        done = subprocess.run(["git", "merge-tree", "--write-tree", "--no-messages", base, head], cwd=self.root, capture_output=True, check=False)
        tree = done.stdout.decode("ascii", "replace").partition("\n")[0]
        if done.returncode not in (0, 1) or not SHA.fullmatch(tree):  # 1 says that there is a conflict, and also that a commit isn't there
            raise NotCited(f"git cannot merge {head} with {base}")
        return tree


class GitHub(History):
    """What the host says about this repository's runs. A listing that is not complete is refused, never used as it is."""

    def __init__(self, root: pathlib.Path = ROOT):
        super().__init__(root)
        self._runs: dict[str, list[dict]] = {}
        self._artifacts: dict[int, list[dict]] = {}
        self._opened: dict[str, list[dict]] = {}

    def _all(self, path: str, key: str) -> list[dict]:
        """A whole listing. What is added or taken away while it is read moves the items across the pages, and then the totals differ, or do
        not fit. So it is read again, twice at most: a run that is still going gets more jobs."""
        for _ in range(3):
            found, totals = self._listing(path, key)
            if totals == {len(found)} and len({each["id"] for each in found}) == len(found):
                return found
        raise NotCited(f"the host's list of {key} is incomplete, or changes each time it is read")

    def _listing(self, path: str, key: str) -> tuple[list[dict], set[int]]:
        found, totals = [], set()
        for page in range(1, 100):
            said = json.loads(github_api(f"{path}{'&' if '?' in path else '?'}per_page={JOBS if key == 'jobs' else 100}&page={page}"))
            if key == "workflow_runs" and said["total_count"] > LISTED:
                raise TooMany(f"the host lists {LISTED} runs at most, and there are {said['total_count']}")
            found += said[key]
            totals.add(said["total_count"])
            if len(found) >= said["total_count"] or not said[key]:
                break
        return found, totals

    def _pages(self, path: str) -> list[dict]:
        """A listing that says no total. What goes away while it is read moves the items across the pages, and one of them can fall between. So
        if it has more than one page, it is read until two readings in a row name the same items."""
        before = None
        for _ in range(4):
            found = self._reading(path)
            names = [each["id"] for each in found] if len(found) >= 100 else []
            if len(found) < 100 or names == before:
                return found
            before = names
        raise NotCited(f"the host's answer to {path} changes each time it is read")

    def _reading(self, path: str) -> list[dict]:
        """The pages of such a listing, once: the last one is the first that is not full."""
        found: list[dict] = []
        for page in range(1, 100):
            said = json.loads(github_api(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}"))
            found += said
            if len(said) < 100:
                return found
        raise NotCited(f"the host's answer to {path} does not end")

    def runs(self, event: str) -> list[dict]:
        """Every run that this event started until now, as far back as the host keeps artifacts: for a pull request on any branch, else on main."""
        if event not in self._runs:
            now = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
            self._runs[event] = self._started(f"event={event}{'' if event == 'pull_request' else '&branch=main'}", now - KEPT_DAYS * 86400, now)
        return self._runs[event]

    def _started(self, which: str, first: int, last: int) -> list[dict]:
        """The runs that were started from one second to another. If there are more than the host lists, it is asked about each half of that time."""
        start, end = (datetime.datetime.fromtimestamp(at, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") for at in (first, last))
        try:
            return self._all(f"actions/workflows/checks.yml/runs?{which}&created={start}..{end}", "workflow_runs")
        except TooMany:
            if first == last:
                raise
            half = (first + last) // 2
            return self._started(which, first, half) + self._started(which, half + 1, last)

    def merged(self, commit: str) -> list[str]:
        """The branches of this repository whose pull request into main ended with this very commit."""
        return [each["head"]["ref"] for each in self._pages(f"commits/{commit}/pulls")
                if each["merge_commit_sha"] == commit and each["merged_at"] and each["base"]["ref"] == "main"
                and (each["head"].get("repo") or {}).get("full_name") == REPOSITORY]

    def opened(self, branch: str) -> list[dict]:
        """Every pull request that was ever opened from a branch of this repository: when, into what, and whether that was ever another branch."""
        if branch not in self._opened:
            listed = self._pages(f"pulls?state=all&head={REPOSITORY.split('/')[0]}:{urllib.parse.quote(branch, safe='')}")
            self._opened[branch] = [
                {"created_at": each["created_at"], "base": each["base"]["ref"],
                 "moved": any(event["event"] in BASE_CHANGES for event in self._pages(f"issues/{each['number']}/events"))} for each in listed]
        return self._opened[branch]

    def run(self, number: int, attempt: int) -> dict:
        return json.loads(github_api(f"actions/runs/{number}/attempts/{attempt}"))

    def jobs(self, number: int, attempt: int | None = None) -> list[dict]:
        """The jobs of one attempt of a run, or of every attempt."""
        return self._all(f"actions/runs/{number}/{'jobs?filter=all' if attempt is None else f'attempts/{attempt}/jobs'}", "jobs")

    def _kept(self, number: int) -> list[dict]:
        if number not in self._artifacts:
            self._artifacts[number] = self._all(f"actions/runs/{number}/artifacts", "artifacts")
        return self._artifacts[number]

    def names(self, number: int) -> list[str]:
        """What a run has kept so far, in any of its attempts."""
        return [each["name"] for each in self._kept(number)]

    def artifact(self, number: int, name: str) -> dict[str, bytes]:
        named = [each for each in self._kept(number) if each["name"] == name]
        if len(named) != 1 or named[0]["expired"] is not False:
            raise NotCited(f"run {number} has no single {name} that is still kept")
        data = github_api(f"actions/artifacts/{named[0]['id']}/zip")
        if named[0].get("digest") != shard_tree.sha256(data):
            raise NotCited(f"{name} of run {number} did not arrive as it was uploaded")
        return read_trace_members(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    finding = commands.add_parser("find")
    finding.add_argument("shard_record", type=pathlib.Path)
    finding.add_argument("directory", type=pathlib.Path)
    checking = commands.add_parser("check")
    checking.add_argument("directory", type=pathlib.Path)
    rechecking = commands.add_parser("recheck")
    rechecking.add_argument("directory", type=pathlib.Path)
    rechecking.add_argument("run", type=int)
    rechecking.add_argument("file", type=pathlib.Path)
    for command in (finding, checking, rechecking):
        command.add_argument("--checkout", type=pathlib.Path, default=ROOT, help="the checkout to ask git about, when this script runs outside it")
    args = parser.parse_args()
    root = args.checkout
    try:
        commit = git(root, "rev-parse", "HEAD").decode("ascii").strip()
        if args.command == "find":
            event = os.environ.get("GITHUB_EVENT_NAME", "an unnamed event")
            branch = [os.environ["GITHUB_HEAD_REF"]] if os.environ.get("GITHUB_BASE_REF") == "main" else []
            said = find(shard_tree.load(args.shard_record), event, args.directory, GitHub(root), int(os.environ["GITHUB_RUN_ID"]),
                        root=root, own=branch if event == "pull_request" else None)
        elif args.command == "check":
            said = check(args.directory, commit, root)
        else:
            said = recheck(args.directory, commit, args.run, GitHub(root), root)
            args.file.write_text(json.dumps(said, indent=2) + "\n", encoding="utf-8")
    except (NotCited, Refused, ReconciliationError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"no run is cited: {type(error).__name__}: {error}", file=sys.stdout if args.command == "find" else sys.stderr)
        return 0 if args.command == "find" else 1
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    sys.exit(main())
