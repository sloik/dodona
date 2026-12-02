"""Preview the checks for an exact Renovate PR using trusted site inputs."""

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
import check_docs  # noqa: E402


WORKFLOW = ".github/workflows/checks.yml"
REPOSITORY = "sloik/dodona"
RENOVATE = {"id": 29139614, "login": "renovate[bot]", "type": "Bot"}
SETUP_NODE = "actions/setup-node@"
SHA = re.compile(r"[a-f0-9]{40}")
PIN = re.compile(r"^\+\s*- uses: actions/setup-node@([a-f0-9]{40}) # (v[0-9]+\.[0-9]+\.[0-9]+)$", re.M)


def preview(root: pathlib.Path, base: str, head: str, pr: dict, release: dict, baseline_ready: bool) -> dict:
    """Choose a profile for inspection. The caller supplies GitHub metadata for these revisions and the upstream tag."""
    def full(reason: str) -> dict:
        return {"base": base, "head": head, "profile": "full", "reason": reason}

    if any(not isinstance(revision, str) or not SHA.fullmatch(revision) for revision in (base, head)):
        return full("The base and head must be exact commit identities.")
    try:
        if (any(pr["user"][key] != value for key, value in RENOVATE.items())
                or pr["head"]["sha"] != head or pr["base"]["ref"] != "main"
                or any(pr[side]["repo"]["full_name"] != REPOSITORY for side in ("base", "head"))):
            return full("Focused checks require the exact head of a Renovate PR in this repository.")
        if check_docs.git(root, "merge-base", base, head).decode().strip() != base:
            return full("The candidate does not include the current protected base.")

        paths = check_docs.git(root, "diff", "--no-renames", "--name-only", "-z", base, head).decode().split("\0")[:-1]
        patch = check_docs.git(root, "diff", "--no-renames", "-U0", "--no-color", base, head).decode()
        pins = PIN.findall(patch)
        if paths != [WORKFLOW] or len(pins) != 1 or not check_docs.pin_lines_only(paths, patch):
            return full("The diff is outside the allowlisted setup-node update.")
        commit, tag = pins[0]
        if release.get("tag") != tag or release.get("commit") != commit:
            return full("The setup-node pin does not match the upstream release evidence.")

        reader = check_docs._yaml_reader()
        before, after = (reader.load(check_docs.git(root, "show", f"{revision}:{WORKFLOW}").decode())
                         for revision in (base, head))
        old_job, new_job = (workflow["jobs"]["checks"] for workflow in (before, after))
        old_step, = [step for step in old_job["steps"] if step.get("uses", "").startswith(SETUP_NODE)]
        new_step, = [step for step in new_job["steps"] if step.get("uses") == SETUP_NODE + commit]
        new_step["uses"] = old_step["uses"]
        if after != before:
            return full("The update changes more than the one setup-node step in repository checks.")
        node_version = old_step["with"]["node-version"]
        platforms = [row["system"] for row in old_job["strategy"]["matrix"]["include"]]
        if (old_step.keys() != {"uses", "with"} or old_step["with"].keys() != {"node-version", "package-manager-cache"}
                or old_step["with"]["package-manager-cache"] is not False
                or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", node_version)
                or sorted(platforms) != ["linux", "macos", "windows"]):
            return full("The setup-node configuration or platform matrix is outside the supported profile.")
    except Exception:  # noqa: BLE001 - malformed or unreadable input cannot qualify for a smaller check set
        return full("The candidate or trusted inputs could not be read as an allowlisted update.")
    if baseline_ready is not True:
        return full("The protected base has no complete qualification.")
    return {
        "base": base,
        "head": head,
        "profile": "focused",
        "action": "actions/setup-node",
        "commit": commit,
        "tag": tag,
        "node_version": node_version,
        "platforms": platforms,
        "checks": ["trusted documentation", "trusted metrics", "repository consistency", "workflow lint",
                   "pin provenance", "Node provider smoke", "JavaScript kernel smoke"],
    }
