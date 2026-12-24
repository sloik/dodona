"""Whether a run may cite a completed run over the same inputs instead of planting every defect again (decision 0067).

    python .github/site/cite_run.py find RECORD DIRECTORY
    python .github/site/cite_run.py check DIRECTORY
    python .github/site/cite_run.py recheck DIRECTORY RUN FILE

`find` reads RECORD, what shard_tree.py measured on this machine, and looks for one run to cite. A push to main looks at its
nearest first-parent ancestor that planted its own defects, a pull request at the newest push to main that did, and any other
event at none. The run's digest must be the same, its logs must reconcile again, and no completed miss may be on record for
that digest, which is looked up last. DIRECTORY then holds the cited receipts and logs and citation.json. Without such a run
nothing is written, and the reason is printed. That is not a failure: the shards run.

`check` verifies DIRECTORY against the commit checked out, without asking anybody.

`recheck` is for the trace: it asks again for the cited run, and for a miss that was already on record when RUN, the citing
run, looked. It writes the cited run's facts to FILE and fails on anything it cannot confirm.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys

import shard_tree
from reconcile_trace import REPOSITORY, ReconciliationError, github_api, read_trace_members
from shard_tree import ROOT, Refused, git

import canonical  # noqa: E402  shard_tree puts tools/ on the path
from kit_adequacy import distinct_fields, reconcile_shards  # noqa: E402

SCHEMA = "https://dodona.dev/schemas/shard-citation/v1"
WORKFLOW = ".github/workflows/checks.yml"
LOOKUP = "Look for a run to cite"
SHARDS = 8
KERNELS = {"rust": ("Rust planted defects (shard {})", "planted defects (first kernel)", "kernel/defects.json"),
           "javascript": ("JavaScript planted defects (shard {})", "planted defects (second kernel)", "kernel2/defects.json")}
SHARD_JOBS = {shard.format(index + 1): (kernel, index) for kernel, (shard, _, _) in KERNELS.items() for index in range(SHARDS)}
SUMMARIES = tuple(summary for _, summary, _ in KERNELS.values())
KEPT_DAYS = 90  # how long the host keeps artifacts: a miss older than that cannot be found
SHA = re.compile(r"[0-9a-f]{40}")
FACTS = ("id", "path", "event", "head_branch", "head_sha", "status", "conclusion", "run_attempt")


class NotCited(Exception):
    """No run may be cited, so the shards run. The message says why."""


def on_main(run: dict, *events: str) -> bool:
    """Whether a run is this repository's own checks workflow, on main, started by one of these events."""
    return (run.get("path") == WORKFLOW and run.get("head_branch") == "main" and run.get("event") in events
            and (run.get("repository") or {}).get("full_name") == REPOSITORY
            and (run.get("head_repository") or {}).get("full_name") == REPOSITORY)


def planted_itself(run: dict, jobs: list[dict]) -> bool:
    """Whether a push to main succeeded with its own shards. A run that cites another skipped them, so citations never chain."""
    if not on_main(run, "push") or run.get("status") != "completed" or run.get("conclusion") != "success":
        return False
    names = [job["name"] for job in jobs]
    ended = {job["name"]: job["conclusion"] for job in jobs}
    return len(set(names)) == len(names) and all(ended.get(name) == "success" for name in (*SHARD_JOBS, *SUMMARIES))


def candidate(event: str, commit: str, host) -> dict:
    """The one run this event may cite, whatever its digest is."""
    pushed = [run for run in host.runs("push") if run.get("conclusion") == "success"]
    if event == "push":
        by_commit: dict[str, list[dict]] = {}
        for run in pushed:
            by_commit.setdefault(run["head_sha"], []).append(run)
        ordered = [run for ancestor in host.first_parents(commit)[1:] for run in by_commit.get(ancestor, [])]
    elif event == "pull_request":
        ordered = sorted(pushed, key=lambda run: run["created_at"], reverse=True)
    else:
        raise NotCited(f"a run started by {event} plants every defect itself")
    for run in ordered:
        if planted_itself(run, host.jobs(run["id"], run["run_attempt"])):
            return run
    raise NotCited("no earlier push to main planted its own defects and succeeded")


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
    """Refuse when a push or manual run on main, in any attempt, finished a shard over `inputs` and reported a miss.

    A shard that failed without saying what it ran or found may be a miss, so it is refused as well. With `before`, only
    shards that ended before that moment count: a later miss stops the next citation, not one already made."""
    ours = host.files(commit)
    for run in (*host.runs("push"), *host.runs("workflow_dispatch")):
        if not on_main(run, "push", "workflow_dispatch") or host.files(run["head_sha"]) != ours:
            continue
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
    if (not isinstance(cited, dict) or set(cited) != {"run_id", "run_attempt", "commit"} or not SHA.fullmatch(str(cited["commit"]))
            or any(type(cited[name]) is not int or cited[name] < 1 for name in ("run_id", "run_attempt"))):
        raise NotCited("the citation does not name one attempt of one run and its commit")
    if said["commit"] != commit:
        raise NotCited("the citation was made for another commit")
    if said["files"] != shard_tree.of_commit(root, commit) or said["inputs"] != shard_tree.inputs(said["files"], said["toolchain"]):
        raise NotCited("the citation's digest is not of this commit's files and the toolchain it names")
    verified(folder, cited["commit"], said["inputs"], root)
    return said


def find(record: dict, event: str, folder: pathlib.Path, host, root: pathlib.Path = ROOT) -> dict:
    """Write the run to cite into `folder`, or raise NotCited and leave nothing there."""
    run = candidate(event, record["commit"], host)
    held = {}
    for kernel in KERNELS:
        name = "mutation-receipt.json"
        held[f"{kernel}/receipt/{name}"] = host.artifact(run["id"], f"mutation-receipt-{kernel}")[name]
        # The digest is compared before any log is fetched.
        ran = json.loads(held[f"{kernel}/receipt/{name}"]).get("inputs")
        if ran != record["inputs"]:
            raise NotCited(f"run {run['id']} at {run['head_sha']} ran other inputs: {ran}, and here they are {record['inputs']}")
    for kernel, index in SHARD_JOBS.values():
        held[f"{kernel}/logs/plant-{kernel}-{index}/shard-{index}.log"] = host.artifact(run["id"], f"plant-{kernel}-{index}")[f"shard-{index}.log"]
    said = {"schema": SCHEMA, **record, "cited": {"run_id": run["id"], "run_attempt": run["run_attempt"], "commit": run["head_sha"]}}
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
    # Asked for by its attempt: running the cited run again later does not change what was cited.
    run = host.run(said["cited"]["run_id"], said["cited"]["run_attempt"])
    if any(run.get(name) != said["cited"][ours] for name, ours in (("id", "run_id"), ("run_attempt", "run_attempt"), ("head_sha", "commit"))):
        raise NotCited("the cited run is not the attempt or the commit the citation names")
    if not planted_itself(run, host.jobs(run["id"], run["run_attempt"])):
        raise NotCited("the cited run is not a successful push to main that planted its own defects")
    looked = [job for job in host.jobs(citing) if job["name"] == LOOKUP and job["conclusion"] == "success"]
    if not looked:
        raise NotCited("the citing run has no completed lookup")
    require_no_miss(said["inputs"], commit, host, before=max(job["started_at"] for job in looked))
    return {name: run[name] for name in FACTS}


class GitHub:
    """What the host says about this repository's runs. A listing that is not complete is refused, never used as it is."""

    def __init__(self, root: pathlib.Path = ROOT):
        self.root, self._runs, self._files, self._artifacts = root, {}, {}, {}

    def _all(self, path: str, key: str) -> list[dict]:
        found: list[dict] = []
        for page in range(1, 100):
            said = json.loads(github_api(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}"))
            found += said[key]
            if len(found) >= said["total_count"] or not said[key]:
                break
        if len(found) != said["total_count"] or len({each["id"] for each in found}) != len(found):
            raise NotCited(f"the host's list of {key} is incomplete")
        return found

    def runs(self, event: str) -> list[dict]:
        if event not in self._runs:
            since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=KEPT_DAYS)).strftime("%Y-%m-%d")
            self._runs[event] = self._all(f"actions/workflows/checks.yml/runs?branch=main&event={event}&created=%3E%3D{since}", "workflow_runs")
        return self._runs[event]

    def run(self, number: int, attempt: int) -> dict:
        return json.loads(github_api(f"actions/runs/{number}/attempts/{attempt}"))

    def jobs(self, number: int, attempt: int | None = None) -> list[dict]:
        """The jobs of one attempt of a run, or of every attempt."""
        return self._all(f"actions/runs/{number}/{'jobs?filter=all' if attempt is None else f'attempts/{attempt}/jobs'}", "jobs")

    def artifact(self, number: int, name: str) -> dict[str, bytes]:
        if number not in self._artifacts:
            self._artifacts[number] = self._all(f"actions/runs/{number}/artifacts", "artifacts")
        named = [each for each in self._artifacts[number] if each["name"] == name]
        if len(named) != 1 or named[0]["expired"] is not False:
            raise NotCited(f"run {number} has no single {name} that is still kept")
        data = github_api(f"actions/artifacts/{named[0]['id']}/zip")
        if named[0].get("digest") != shard_tree.sha256(data):
            raise NotCited(f"{name} of run {number} did not arrive as it was uploaded")
        return read_trace_members(data)

    def first_parents(self, commit: str) -> list[str]:
        return git(self.root, "rev-list", "--first-parent", commit).decode("ascii").split()

    def files(self, commit: str) -> str | None:
        """What identifies the listed files of a commit, or None for one from before there was a list."""
        if commit not in self._files:
            self._files[commit] = shard_tree.objects(self.root, commit)
        return self._files[commit]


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
    args = parser.parse_args()
    try:
        commit = git(ROOT, "rev-parse", "HEAD").decode("ascii").strip()
        if args.command == "find":
            said = find(shard_tree.load(args.shard_record), os.environ.get("GITHUB_EVENT_NAME", "an unnamed event"), args.directory, GitHub())
        elif args.command == "check":
            said = check(args.directory, commit)
        else:
            said = recheck(args.directory, commit, args.run, GitHub())
            args.file.write_text(json.dumps(said, indent=2) + "\n", encoding="utf-8")
    except (NotCited, Refused, ReconciliationError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"no run is cited: {type(error).__name__}: {error}", file=sys.stdout if args.command == "find" else sys.stderr)
        return 0 if args.command == "find" else 1
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    sys.exit(main())
