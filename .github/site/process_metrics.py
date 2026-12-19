"""Measure how the work goes on this repository's pull requests: numbers only, nothing judged (issue #320).

    python .github/site/process_metrics.py --repository OWNER/NAME [--days N] [--until ISO]

For each pull request merged in the window it reports the hours from opening to merge, the CI runs on its branch
while it was open, re-run attempts, jobs that never got a runner, merges of the base branch into it, review rounds
and the hours to the first review. Then the median and worst of each over the window. It reads only the GitHub API,
through `gh api`, and writes Markdown to standard output, for a job summary or a weekly note.

It measures the process, not the product: no kernel reads it, nothing is ratcheted, and no number here is a claim
about dodona.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import pathlib
import statistics
import subprocess
import sys
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("dodona_rerun_abandoned_for_metrics", HERE / "rerun_abandoned.py")
_rerun = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rerun)

# The numbers reported for each pull request, in report order, with what each one counts.
METRICS = {
    "hours_to_merge": "hours from opening to merge",
    "ci_runs": "workflow runs on the branch while the pull request was open",
    "reruns": "re-run attempts beyond each run's first",
    "jobs_never_started": "jobs cancelled before any runner picked them up",
    "main_merged_in": "merge commits on the branch (the base merged in)",
    "reviews": "reviews submitted",
    "hours_to_first_review": "hours from opening to the first review",
}


def when(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))


def hours(start: str, end: str) -> float:
    return round((when(end) - when(start)).total_seconds() / 3600, 2)


def pr_metrics(pr: dict, runs: list[dict], jobs: dict, commits: list[dict], reviews: list[dict]) -> dict:
    """The numbers for one merged pull request. `jobs` maps a run's id to the jobs of its latest attempt."""
    opened, merged = when(pr["created_at"]), when(pr["merged_at"])
    during = [r for r in runs if opened <= when(r["created_at"]) <= merged]
    submitted = sorted(r["submitted_at"] for r in reviews if r.get("submitted_at"))
    return {
        "hours_to_merge": hours(pr["created_at"], pr["merged_at"]),
        "ci_runs": len(during),
        "reruns": sum(max(int(r.get("run_attempt") or 1) - 1, 0) for r in during),
        "jobs_never_started": sum(1 for r in during for job in jobs.get(r["id"], []) if _rerun.abandoned(job)),
        "main_merged_in": sum(1 for c in commits if len(c.get("parents", [])) > 1),
        "reviews": len(submitted),
        "hours_to_first_review": hours(pr["created_at"], submitted[0]) if submitted else None,
    }


def summarize(rows: list[dict], names) -> dict:
    """Median and worst of each metric, over the rows that have a value for it."""
    out = {}
    for name in names:
        values = [row[name] for row in rows if row.get(name) is not None]
        out[name] = {"median": statistics.median(values) if values else None,
                     "worst": max(values) if values else None, "of": len(values)}
    return out


def merged_between(prs: list[dict], since: str, until: str) -> list[dict]:
    start, end = when(since), when(until)
    return [p for p in prs if p.get("merged_at") and start <= when(p["merged_at"]) < end]


def report(rows: list[dict], since: str, until: str) -> str:
    names = list(METRICS)
    lines = [f"## How the work went, {since[:10]} to {until[:10]}", "",
             "Numbers only, read from the GitHub API; nothing here is judged or ratcheted (issue #320).", "",
             f"{len(rows)} pull requests merged.", "", "| Metric | Median | Worst | Of |", "|---|---|---|---|"]
    for name, s in summarize(rows, names).items():
        lines.append(f"| {name}: {METRICS[name]} | {s['median']} | {s['worst']} | {s['of']} |")
    lines += ["", "| PR | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for row in rows:
        lines.append(f"| #{row['number']} {row['title']} | " + " | ".join(str(row[n]) for n in names) + " |")
    return "\n".join(lines) + "\n"


def api(path: str) -> list | dict:
    out = subprocess.run(["gh", "api", "--paginate", "--slurp", path], check=True, capture_output=True,
                         text=True).stdout
    pages = json.loads(out)
    if all(isinstance(p, list) for p in pages):
        return [item for page in pages for item in page]
    return pages


def runs_of(repository: str, branch: str) -> list[dict]:
    query = urllib.parse.urlencode({"branch": branch, "per_page": 100})
    return [run for page in api(f"repos/{repository}/actions/runs?{query}") for run in page["workflow_runs"]]


def gather(repository: str, since: str, until: str) -> list[dict]:
    prs = api(f"repos/{repository}/pulls?state=closed&sort=updated&direction=desc&per_page=100")
    rows = []
    for pr in merged_between(prs, since, until):
        number = pr["number"]
        runs = runs_of(repository, pr["head"]["ref"])
        jobs = {r["id"]: [j for page in api(f"repos/{repository}/actions/runs/{r['id']}/jobs?per_page=100")
                          for j in page["jobs"]] for r in runs}
        commits = api(f"repos/{repository}/pulls/{number}/commits?per_page=100")
        reviews = api(f"repos/{repository}/pulls/{number}/reviews?per_page=100")
        rows.append(dict(pr_metrics(pr, runs, jobs, commits, reviews), number=number, title=pr["title"]))
    return sorted(rows, key=lambda row: row["number"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repository", required=True)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--until", default=None, help="end of the window, ISO 8601 UTC; now if left out")
    args = ap.parse_args()
    end = when(args.until) if args.until else datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    start = end - datetime.timedelta(days=args.days)
    since, until = start.isoformat().replace("+00:00", "Z"), end.isoformat().replace("+00:00", "Z")
    sys.stdout.write(report(gather(args.repository, since, until), since, until))
    return 0


if __name__ == "__main__":
    sys.exit(main())
