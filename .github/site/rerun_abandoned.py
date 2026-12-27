"""Judge which failed runs lost a job to a runner that never started, so they may be re-run once (issue #318).

    python .github/site/rerun_abandoned.py sweep --repository OWNER/NAME --rerun FILE [--run-id ID] [--hours N]
    python .github/site/rerun_abandoned.py recheck --repository OWNER/NAME --run-id ID

GitHub's hosted macOS runners often never pick up a queued job. Twenty minutes or more later GitHub cancels it,
and the jobs API reports it as `cancelled` with an empty `runner_name`, `runner_id` 0 and no steps, while the run
concludes `failure`. This module reads only API data, never anything a run checked out or produced. It lists the
runs to re-run; .github/workflows/rerun-abandoned-jobs.yml re-runs them, each only on its first attempt.

A whole run that a person cancels, or that a newer push to the same pull request replaces, concludes `cancelled`,
and its queued jobs look exactly like abandoned ones; the run's conclusion is the only field that tells them
apart, so a run that concluded `cancelled` is never re-run.
"""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import urllib.parse

# The workflows with a macOS job that run on pushes and pull requests (gap_abandoned_runs_are_rerun_once).
WORKFLOWS = ("checks.yml", "lint.yml", "metrics-self-test.yml", "first-run.yml")

# Each job that only reports what the jobs it needs did (`needs` and `if: always()`), by workflow: the step whose
# failure means a needed job did not succeed, and the names, or the text before a matrix value, of the jobs it needs.
# gap_abandoned_runs_are_rerun_once requires this table to match the workflow files.
SUMMARIES = {
    "checks.yml": {
        "checks (linux)": {
            "gate": "Require complete platform qualification",
            "needs": ["Classify changes (checks)", "Platform qualification ("],
        },
        "checks (macos)": {
            "gate": "Require complete platform qualification",
            "needs": ["Classify changes (checks)", "Platform qualification ("],
        },
        "checks (windows)": {
            "gate": "Require both Windows components to finish successfully",
            "needs": ["Classify changes (checks)", "Windows qualification (kernel)", "Windows qualification (project)"],
        },
        "planted defects (first kernel)": {
            "gate": "Require successful completion of every Rust shard",
            "needs": ["Classify changes (checks)", "Look for a run to cite", "Rust planted defects (shard", "Unchanged kernels in the full checkout"],
        },
        "planted defects (second kernel)": {
            "gate": "Require successful completion of every JavaScript shard",
            "needs": ["Classify changes (checks)", "JavaScript planted defects (shard", "Look for a run to cite", "Unchanged kernels in the full checkout"],
        },
    },
    "lint.yml": {
        "lint": {
            "gate": "Require successful completion of every lint job",
            "needs": ["Classify changes (lint)", "lint (JavaScript)", "lint (Python and workflows)", "lint (Rust,", "lint (gap checks can fail)"],
        },
    },
    "metrics-self-test.yml": {},
    "first-run.yml": {
        "first run": {
            "gate": "Require the page to have been followed on Linux and Windows",
            "needs": ["Classify changes (first-run)", "first-run ("],
        },
    },
}

PASSED = ("success", "skipped")
NOTE = ("A run is re-run at most once, and only on its first attempt: a run abandoned again on a later attempt is "
        "left for a person. A run cancelled as a whole, by a person or by a newer push to the same pull request, is "
        "never re-run.")


def abandoned(job: dict) -> bool:
    """No runner ever started this job: cancelled, with no runner and not one step."""
    return (job.get("status") == "completed" and job.get("conclusion") == "cancelled"
            and job.get("runner_name") in ("", None) and job.get("runner_id") in (0, None) and job.get("steps") == [])


def summary_failed_only_at_gate(job: dict, gate: str) -> bool:
    """The summary ran and the one step that failed is the gate that tests the needed jobs' results."""
    steps = job.get("steps")
    if job.get("conclusion") != "failure" or not job.get("runner_name") or not isinstance(steps, list):
        return False
    failed = [step for step in steps if step.get("conclusion") not in PASSED]
    return len(failed) == 1 and failed[0].get("name") == gate and failed[0].get("conclusion") == "failure"


def first_attempt(run: dict) -> bool:
    return run.get("run_attempt") == 1


def describe(job: dict) -> str:
    steps = job.get("steps")
    count = len(steps) if isinstance(steps, list) else "no list of"
    return (f"`{job.get('name')}`: {job.get('conclusion')}, runner {job.get('runner_name') or 'none'!r}, "
            f"{count} steps")


def judge(run: dict, jobs: list[dict], newest_run) -> tuple[bool, list[str]]:
    """Decide whether to re-run the failed jobs of `run`, given every job of its latest attempt. `newest_run` is
    called only when everything else allows a re-run, and returns the ID of the newest run of the same workflow
    for the same branch and event. Returns the decision and the reasons, one per line of the summary."""
    workflow = str(run.get("path", "")).removeprefix(".github/workflows/")
    if workflow not in WORKFLOWS:
        return False, [f"`{workflow}` is not a workflow this judge sweeps"]
    if run.get("status") != "completed":
        return False, ["the run has not completed"]
    if run.get("conclusion") == "cancelled":
        return False, ["the run was cancelled as a whole, by a person or by a newer run of the same pull request; "
                       "its queued jobs look abandoned but are not"]
    if run.get("conclusion") != "failure":
        return False, [f"the run concluded `{run.get('conclusion')}`, not `failure`"]
    wrong = [job for job in jobs if job.get("run_id") != run.get("id") or job.get("run_attempt") != run.get("run_attempt")]
    if wrong:
        return False, [f"{describe(job)} does not belong to this attempt of this run" for job in wrong]
    summaries = SUMMARIES.get(workflow, {})
    unsuccessful = [job for job in jobs if job.get("conclusion") not in PASSED]
    reasons, blockers = [], []
    for job in unsuccessful:
        name = job.get("name")
        if abandoned(job):
            reasons.append(f"{describe(job)}: no runner ever started it")
            continue
        summary = summaries.get(name)
        needed = [other for other in jobs if summary and other is not job
                  and any(str(other.get("name", "")).startswith(prefix) for prefix in summary["needs"])]
        if (summary and summary_failed_only_at_gate(job, summary["gate"]) and needed
                and all(other.get("conclusion") == "success" or abandoned(other) for other in needed)
                and any(abandoned(other) for other in needed)):
            reasons.append(f"{describe(job)}: a summary that failed only because a job it needs was abandoned")
            continue
        blockers.append(f"{describe(job)}: it ran, or was not abandoned, and did not succeed")
    if not unsuccessful:
        return False, ["no job failed or was cancelled"]
    if blockers:
        return False, reasons + blockers + ["a job that really ran and failed is never re-run"]
    if not first_attempt(run):
        return False, reasons + [f"attempt {run.get('run_attempt')} was abandoned again; left for a person"]
    if run.get("event") == "pull_request" and not run.get("pull_requests"):
        return False, reasons + ["no open pull request of this repository names the run: it was closed, or comes "
                                 "from a fork"]
    if run.get("event") != "push":
        newest = newest_run()
        if newest != run.get("id"):
            return False, reasons + [f"a newer run {newest} of the same branch and event replaces it, and re-running "
                                     "this one would cancel that run"]
    return True, reasons + ["every job that did not succeed was abandoned before a runner started, or failed only "
                            "because of one: its failed jobs are re-run once"]


def api(path: str):
    out = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def failure(err: Exception) -> str:
    """What went wrong with one API call, in one line."""
    detail = err.stderr if isinstance(err, subprocess.CalledProcessError) and err.stderr else str(err)
    return " ".join(str(detail).split()) or type(err).__name__


def jobs_of(repository: str, run: dict) -> list[dict]:
    jobs, page = [], 1
    while True:
        data = api(f"repos/{repository}/actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100&page={page}")
        jobs.extend(data["jobs"])
        if len(jobs) >= data["total_count"] or not data["jobs"]:
            break
        page += 1
    if len(jobs) != data["total_count"]:
        raise ValueError(f"listed {len(jobs)} of {data['total_count']} jobs")
    return jobs


def newest_run_id(repository: str, run: dict):
    """The newest run of the same workflow for the same branch and event, as the judge and the recheck read it."""
    query = urllib.parse.urlencode({"event": run["event"], "branch": run["head_branch"], "per_page": 1})
    found = api(f"repos/{repository}/actions/workflows/{run['workflow_id']}/runs?{query}")["workflow_runs"]
    return found[0]["id"] if found else None


def recent_runs(repository: str, hours: int) -> tuple[list[dict], list[str]]:
    since = (datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    runs, failures = [], []
    for workflow in WORKFLOWS:
        page = 1
        try:
            while True:
                data = api(f"repos/{repository}/actions/workflows/{workflow}/runs?status=completed"
                           f"&created=%3E%3D{since}&per_page=100&page={page}")
                runs.extend(data["workflow_runs"])
                if len(data["workflow_runs"]) < 100:
                    break
                page += 1
        except (subprocess.CalledProcessError, KeyError, TypeError, ValueError) as err:
            failures.append(f"the runs of `{workflow}` could not be listed: {failure(err)}")
    return [run for run in runs if run.get("conclusion") in ("failure", "cancelled")], failures


def sweep(repository: str, run_id: str, hours: int, out: str) -> int:
    """Judge each run on its own: a run the API cannot answer for is named and skipped, the others are still judged
    and listed, and the sweep returns 1 at the end if any run or listing failed."""
    if run_id and not run_id.isdigit():
        print(f"The requested run `{run_id}` is not a numeric run ID; nothing judged.")
        return 1
    print("## Re-run of jobs no runner started\n")
    print(NOTE + "\n")
    failures = []
    if run_id:
        try:
            runs = [api(f"repos/{repository}/actions/runs/{run_id}")]
        except (subprocess.CalledProcessError, ValueError) as err:
            runs, failures = [], [f"run {run_id} could not be read: {failure(err)}"]
    else:
        runs, failures = recent_runs(repository, hours)
    if not runs and not failures:
        print(f"No run of {', '.join(WORKFLOWS)} failed or was cancelled in the last {hours} hours.")
    chosen = []
    for run in sorted(runs, key=lambda item: item["id"]):
        print(f"### [{run.get('name')} run {run['id']}]({run.get('html_url')}), attempt {run.get('run_attempt')}, "
              f"{run.get('event')} on `{run.get('head_branch')}`, {run.get('conclusion')}\n")
        try:
            needs_jobs = run.get("conclusion") == "failure" and run.get("status") == "completed"
            jobs = jobs_of(repository, run) if needs_jobs else []
            rerun, reasons = judge(run, jobs, lambda run=run: newest_run_id(repository, run))
        except (subprocess.CalledProcessError, KeyError, TypeError, ValueError) as err:
            failures.append(f"run {run['id']} could not be judged: {failure(err)}")
            print(f"Decision: **leave it**\n\n- could not be judged: {failure(err)}\n")
            continue
        print(f"Decision: **{'re-run its failed jobs' if rerun else 'leave it'}**\n")
        for reason in reasons:
            print(f"- {reason}")
        print()
        if rerun:
            chosen.append(str(run["id"]))
    with open(out, "w", encoding="utf-8") as handle:
        handle.write("".join(f"{run}\n" for run in chosen))
    if failures:
        print("### Not judged\n")
        for item in failures:
            print(f"- {item}")
        print()
        return 1
    return 0


def recheck(repository: str, run_id: str) -> int:
    """Just before a re-run: 0 if the run is still a completed first attempt that no newer run replaces, with its pull
    request still open; 1, with the reason, if it must be left alone; 2 if the API could not answer."""
    try:
        run = api(f"repos/{repository}/actions/runs/{run_id}")
        if run.get("status") != "completed" or not first_attempt(run):
            print(f"it is now {run.get('status')} on attempt {run.get('run_attempt')}")
            return 1
        if run.get("event") == "pull_request" and not run.get("pull_requests"):
            print("its pull request is no longer open")
            return 1
        if run.get("event") != "push":
            newest = newest_run_id(repository, run)
            if newest != run.get("id"):
                print(f"a newer run {newest} of the same branch and event has replaced it since it was judged")
                return 1
    except (subprocess.CalledProcessError, KeyError, TypeError, ValueError) as err:
        print(f"it could not be rechecked: {failure(err)}")
        return 2
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("sweep", help="judge recent failed runs and list those to re-run")
    command.add_argument("--repository", required=True)
    command.add_argument("--run-id", default="", help="judge only this run")
    command.add_argument("--hours", type=int, default=12)
    command.add_argument("--rerun", required=True, help="file to list the IDs of the runs to re-run in")
    command = commands.add_parser("recheck", help="recheck one listed run just before it is re-run")
    command.add_argument("--repository", required=True)
    command.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if args.command == "recheck":
        return recheck(args.repository, args.run_id)
    return sweep(args.repository, args.run_id, args.hours, args.rerun)


if __name__ == "__main__":
    sys.exit(main())
