"""Report a proposed Renovate qualification from protected workflow evidence.

    python .github/site/renovate_shadow.py BASE [--pr PR --head HEAD]
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from renovate_preview import PIN, PUBLISHER, RENOVATE, REPOSITORY, SHA, check_docs, preview  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
ACTIONS = 15368
WORKFLOWS = {
    "checks.yml": (421438978, (
        "checks (macos)", "checks (linux)", "checks (windows)",
        "planted defects (first kernel)", "planted defects (second kernel)",
    )),
    "lint.yml": (426770049, ("lint",)),
    "docs.yml": (425852254, ("documents follow code (judged by main)",)),
    "metrics.yml": (425853186, ("metrics only go up (judged by main)",)),
    "metrics-self-test.yml": (424635110, (
        "self-test (macos-26, python3)", "self-test (ubuntu-26.04, python3)",
        "self-test (windows-2025, python)",
    )),
}


def api(repository, path, **parameters):
    query = "?" + urlencode(parameters) if parameters else ""
    return json.loads(subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", f"repos/{repository}/{path}{query}"],
        text=True, timeout=30,
    ))


def complete(payload, collection):
    rows = payload[collection]
    if len(rows) != payload["total_count"]:
        raise ValueError(f"Incomplete {collection} inventory")
    return rows


def succeeded(row):
    return (row.get("status"), row.get("conclusion")) == ("completed", "success")


def workflow_passed(base, filename, workflow_id, names):
    runs = complete(api(REPOSITORY, f"actions/workflows/{workflow_id}/runs", event="push", branch="main",
                        head_sha=base, per_page=100), "workflow_runs")
    if not runs:
        return False
    run = max(runs, key=lambda row: row["id"])
    observed = tuple(run[key] for key in ("workflow_id", "path", "event", "head_branch", "head_sha"))
    if observed != (workflow_id, ".github/workflows/" + filename, "push", "main", base) or not succeeded(run):
        return False
    jobs = complete(api(REPOSITORY, f"actions/runs/{run['id']}/jobs", filter="latest", per_page=100), "jobs")
    checks = complete(api(REPOSITORY, f"check-suites/{run['check_suite_id']}/check-runs",
                          filter="all", per_page=100), "check_runs")
    contexts = {row["id"]: row for row in checks}
    if len(contexts) != len(checks):
        return False
    for name in names:
        matches = [job for job in jobs if job["name"] == name]
        if len(matches) != 1:
            return False
        job, = matches
        check = contexts.get(job["id"], {})
        if (job["head_sha"], job["run_id"]) != (base, run["id"]) or not succeeded(job):
            return False
        source = (check.get("name"), check.get("head_sha"), check.get("app", {}).get("id"),
                  check.get("check_suite", {}).get("id"))
        if source != (name, base, ACTIONS, run["check_suite_id"]) or not succeeded(check):
            return False
    return True


def base_receipt(base):
    workflows = {file: workflow_passed(base, file, workflow, names)
                 for file, (workflow, names) in WORKFLOWS.items()}
    return {"base": base, "push_evidence_complete": all(workflows.values()), "workflows": workflows}


def publisher_release(tag):
    ref = api(PUBLISHER, f"git/ref/tags/{tag}")
    target = ref["object"]
    if target["type"] == "tag" and SHA.fullmatch(target["sha"]):
        target = api(PUBLISHER, f"git/tags/{target['sha']}")["object"]
    if ref["ref"] != "refs/tags/" + tag or target["type"] != "commit" or not SHA.fullmatch(target["sha"]):
        raise ValueError("Publisher tag does not identify an exact commit")
    return {"repository": PUBLISHER, "tag": tag, "commit": target["sha"]}


def current_main():
    branch = api(REPOSITORY, "branches/main")
    return branch["commit"]["sha"] if branch.get("protected") is True else None


def supported_required_checks(base):
    branch = api(REPOSITORY, "branches/main")
    if branch.get("protected") is not True or branch["commit"]["sha"] != base:
        return False

    # Active rulesets and classic branch protection can apply independently.
    classic = branch["protection"]
    checks = classic["required_status_checks"]
    if (classic.get("enabled") is not False or checks.get("enforcement_level") != "off"
            or checks.get("contexts") != [] or checks.get("checks") != []):
        return False

    rules = api(REPOSITORY, "rules/branches/main", per_page=100)
    if not isinstance(rules, list) or len(rules) >= 100:
        return False
    observed = set()
    for rule in rules:
        if rule["type"] == "workflows":
            return False
        if rule["type"] == "required_status_checks":
            required = rule["parameters"]["required_status_checks"]
            if not isinstance(required, list) or not required:
                return False
            observed.update((check["context"], check["integration_id"]) for check in required)
    expected = {(name, ACTIONS) for file in ("checks.yml", "lint.yml") for name in WORKFLOWS[file][1]}
    return observed == expected


def matches_pr(pr, base, head):
    return (pr["state"] == "open" and pr["base"]["ref"] == "main"
            and pr["base"]["sha"] == base and pr["head"]["sha"] == head
            and all(pr[side]["repo"]["full_name"] == REPOSITORY for side in ("head", "base"))
            and all(pr["user"].get(key) == value for key, value in RENOVATE.items()))


def shadow(root, number, base, head):
    def full(reason):
        return {"pr": number, "base": base, "head": head, "profile": "full", "reason": reason}

    if number < 1 or not (SHA.fullmatch(base) and SHA.fullmatch(head)):
        return full("Expected a pull request number and two exact revisions.")
    pull = f"pulls/{number}"
    if not matches_pr(pr := api(REPOSITORY, pull), base, head):
        return full("The current pull request does not match the exact Renovate event.")
    if current_main() != base or check_docs.git(root, "rev-parse", "HEAD").decode().strip() != base:
        return full("The exact checked-out base is no longer protected main.")
    check_docs.git(root, "fetch", "--no-tags", "--no-recurse-submodules", f"https://github.com/{REPOSITORY}.git",
                   f"+refs/pull/{number}/head:refs/remotes/renovate-shadow/{number}")
    if check_docs.git(root, "rev-parse", f"refs/remotes/renovate-shadow/{number}").decode().strip() != head:
        return full("The pull request head advanced during the read.")
    patch = check_docs.git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "-U0",
                           "--no-color", base, head).decode().replace("\r\n", "\n")
    pins = PIN.findall(patch)
    if len(pins) != 1:
        return full("The exact diff does not contain one recognized setup-node pin.")
    _, tag = pins[0]
    release = publisher_release(tag)
    receipt = base_receipt(base)
    result = preview(root, base, head, pr, release, receipt)
    observed_base = current_main()
    if observed_base is None:
        return full("GitHub no longer reports a protected main.")
    if observed_base != base or not matches_pr(api(REPOSITORY, pull), base, head):
        return full("The base or pull request advanced during check selection.")
    if result["profile"] == "focused" and not supported_required_checks(base):
        return full("The live required checks are outside the supported profile.")
    return {"pr": number, **result, "base_workflows": receipt["workflows"]}


def report(root, number, base, head):
    try:
        return shadow(root, number, base, head)
    except (OSError, subprocess.SubprocessError, check_docs.CannotRun, KeyError, TypeError, ValueError):
        return {"pr": number, "base": base, "head": head, "profile": "full",
                "reason": "Exact GitHub, Git or release evidence was missing or unreadable."}


def open_pull_requests():
    prs = api(REPOSITORY, "pulls", state="open", base="main", per_page=100)
    if not isinstance(prs, list) or len(prs) >= 100:
        raise ValueError("The open pull request inventory may be incomplete.")
    return prs


def scan_open(root, base):
    if (not SHA.fullmatch(base) or current_main() != base
            or check_docs.git(root, "rev-parse", "HEAD").decode().strip() != base):
        return {"base": base, "profile": "full", "reason": "The exact base is no longer protected main."}
    prs = open_pull_requests()
    results = [report(root, pr["number"], base, pr["head"]["sha"]) for pr in prs
               if all(pr["user"].get(key) == value for key, value in RENOVATE.items())]
    focused = [result for result in results if result["profile"] == "focused"]
    if focused:
        current = {pr["number"]: pr for pr in open_pull_requests()}
        if any(result["pr"] not in current or not matches_pr(current[result["pr"]], base, result["head"])
               for result in focused):
            return {"base": base, "profile": "full", "reason": "A focused pull request changed during the scan."}
    observed_base = current_main()
    if observed_base is None:
        return {"base": base, "profile": "full", "reason": "GitHub no longer reports a protected main."}
    if observed_base != base:
        return {"base": base, "profile": "full", "reason": "Protected main advanced during the scan."}
    if focused and not supported_required_checks(base):
        return {"base": base, "profile": "full", "reason": "The live required checks are outside the supported profile."}
    return {"base": base, "renovate": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("--pr", type=int)
    parser.add_argument("--head")
    args = parser.parse_args()
    if (args.pr is None) != (args.head is None):
        parser.error("--pr and --head must be supplied together")
    if args.pr is not None:
        result = report(ROOT, args.pr, args.base, args.head)
    else:
        try:
            result = scan_open(ROOT, args.base)
        except (OSError, subprocess.SubprocessError, check_docs.CannotRun, KeyError, TypeError, ValueError):
            result = {"base": args.base, "profile": "full", "reason": "The open Renovate inventory could not be read."}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
