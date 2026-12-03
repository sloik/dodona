"""Preview the checks for an exact Renovate PR using trusted site inputs."""

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
import check_docs  # noqa: E402


WORKFLOW = ".github/workflows/checks.yml"
VERSION_ENV = "DODONA_NODE_FIXTURE_VERSION"
REPOSITORY = "sloik/dodona"
RENOVATE = {"id": 29139614, "login": "renovate[bot]", "type": "Bot"}
PUBLISHER = "actions/setup-node"
SETUP_NODE = PUBLISHER + "@"
RUNNER_PREFIX = {"linux": "ubuntu", "macos": "macos", "windows": "windows"}
SHA = re.compile(r"[a-f0-9]{40}")
PIN = re.compile(r"^\+\s*- uses: actions/setup-node@([a-f0-9]{40}) # (v[0-9]+\.[0-9]+\.[0-9]+)$", re.M)


def selected_rows(workflow: dict, job: dict, setup: dict) -> list[dict]:
    matrix = job["strategy"]["matrix"]
    rows = matrix["include"]
    if job["runs-on"] != "${{ matrix.os }}" or set(matrix) != {"include"}:
        raise ValueError("Unsupported platform matrix")
    jobs = workflow["jobs"]
    if "windows_kernel" not in jobs and "windows_project" not in jobs:
        if setup.keys() != {"uses", "with"}:
            raise ValueError("Unsupported setup step")
        return rows
    windows_rows = []
    for part in ("kernel", "project"):
        windows = jobs[f"windows_{part}"]
        matrix = windows["strategy"]["matrix"]
        row, = matrix["include"]
        if (set(matrix) != {"include"} or windows["runs-on"] != job["runs-on"] or windows["steps"] != job["steps"]
                or (row["system"], row["part"]) != ("windows", part)):
            raise ValueError("Unsupported Windows qualification component")
        windows_rows.append(row)
    if (windows_rows[0]["os"] != windows_rows[1]["os"] or any(row["part"] != "full" for row in rows)
            or setup.keys() != {"uses", "with", "if"} or setup["if"] != "${{ matrix.part != 'kernel' }}"):
        raise ValueError("Unsupported Windows qualification split")
    return [*rows, windows_rows[1]]


def preview(root: pathlib.Path, base: str, head: str, pr: dict, release: dict, baseline: dict) -> dict:
    """Preview selection using trusted PR, publisher tag, and exact-base qualification inputs."""
    def full(reason: str) -> dict:
        return {"base": base, "head": head, "profile": "full", "reason": reason}

    if any(not isinstance(revision, str) or not SHA.fullmatch(revision) for revision in (base, head)):
        return full("The base and head must be exact commit identities.")
    try:
        if (any(pr["user"][key] != value for key, value in RENOVATE.items())
                or pr["head"]["sha"] != head or pr["base"]["sha"] != base or pr["base"]["ref"] != "main"
                or any(pr[side]["repo"]["full_name"] != REPOSITORY for side in ("base", "head"))):
            return full("Focused checks require the exact base and head of a Renovate PR in this repository.")
        if check_docs.git(root, "merge-base", base, head).decode().strip() != base:
            return full("The candidate does not include the current protected base.")

        diff = ("diff", "--no-renames", "--no-relative", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none")
        paths = check_docs.git(root, *diff, "--name-only", "-z", base, head).decode().split("\0")[:-1]
        patch = check_docs.git(root, *diff, "-U0", "--no-color", "--src-prefix=a/", "--dst-prefix=b/", base, head)
        patch = patch.decode().replace("\r\n", "\n")
        pins = PIN.findall(patch)
        if paths != [WORKFLOW] or len(pins) != 1 or not check_docs.pin_lines_only(paths, patch):
            return full("The diff is outside the allowlisted setup-node update.")
        commit, tag = pins[0]
        if (release.get("repository"), release.get("tag"), release.get("commit")) != (PUBLISHER, tag, commit):
            return full("The setup-node pin does not match the upstream release evidence.")

        reader = check_docs._yaml_reader()
        before, after = (reader.load(check_docs.git(root, "show", f"{revision}:{WORKFLOW}").decode())
                         for revision in (base, head))
        old_job, new_job = (workflow["jobs"]["checks"] for workflow in (before, after))
        old_step, = [step for step in old_job["steps"] if step.get("uses", "").startswith(SETUP_NODE)]
        new_step, = [step for step in new_job["steps"] if step.get("uses") == SETUP_NODE + commit]
        old_commit = old_step["uses"].removeprefix(SETUP_NODE)
        if not SHA.fullmatch(old_commit) or old_commit == commit:
            return full("The setup-node update must replace one exact action commit with a different commit.")
        # Normalizing an aliased step changes every job that references it.
        platform_jobs = {"checks", "windows_kernel", "windows_project"}
        for name, job in after["jobs"].items():
            if name not in platform_jobs and job != before["jobs"].get(name):
                return full(f"The setup-node pin affects an unsupported job: {name}.")
        new_step["uses"] = old_step["uses"]
        if after != before:
            return full("The update changes more than the one setup-node step in repository checks.")
        options = old_step["with"]
        node_version = options.get("node-version", "")
        if node_version == "${{ env.DODONA_NODE_FIXTURE_VERSION }}":
            if any(VERSION_ENV in before["jobs"][job].get("env", {})
                   for job in ("checks", "windows_project") if job in before["jobs"]):
                return full("The workflow's exact Node fixture version is overridden by a selected job.")
            node_version = before.get("env", {}).get(VERSION_ENV, "")
        rows = selected_rows(before, old_job, old_step)
        runners = {row["system"]: row["os"] for row in rows}
        if (set(options) != {"node-version", "package-manager-cache"}
                or options["package-manager-cache"] is not False
                or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", node_version)
                or len(rows) != len(RUNNER_PREFIX) or runners.keys() != RUNNER_PREFIX.keys()
                or any(not re.fullmatch(RUNNER_PREFIX[system] + r"-[0-9]+(?:\.[0-9]+)*", label)
                       for system, label in runners.items())):
            return full("The setup-node configuration or platform matrix is outside the supported profile.")
    except Exception:  # noqa: BLE001 - malformed or unreadable input cannot qualify for a smaller check set
        return full("The candidate or trusted inputs could not be read as an allowlisted update.")
    if (not isinstance(baseline, dict) or baseline.get("base") != base
            or baseline.get("push_evidence_complete") is not True):
        return full("The exact protected base has no complete qualification.")
    return {
        "base": base,
        "head": head,
        "profile": "focused",
        "action": PUBLISHER,
        "commit": commit,
        "tag": tag,
        "node_version": node_version,
        "platforms": list(runners),
        "runners": runners,
        "checks": ["trusted documentation", "trusted metrics", "repository consistency", "workflow lint",
                   "pin provenance", "exact Node version", "Node provider tests", "JavaScript kernel conformance"],
        "out_of_scope": {
            "planted defects (first kernel)": "The first kernel, its mutation fixtures, and their runtime are unchanged.",
            "planted defects (second kernel)": "The mutation workflow and its runtime are unchanged by this setup step.",
        },
    }
