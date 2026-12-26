"""Fail if GitHub requires other checks on main than the ones that tools/check_repo.py guards (issue 496).

    python .github/site/required_checks.py

tools/check_repo.py refuses a change that lets a required check pass without its work. It runs offline, so it goes by a list of
its own, and GitHub's list can change without any change here.
"""

import json
from pathlib import Path
import subprocess
import sys

REPOSITORY = "sloik/dodona"
ACTIONS = 15368  # the app that reports the checks of GitHub Actions


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", "--hostname", "github.com", f"repos/{REPOSITORY}/{path}"], text=True, timeout=30))


def required_checks(branch, rules):
    """Each check that main's rulesets require, with the app that must report it. None if something else decides about a merge
    too, or if GitHub's answer may go on."""
    older = branch["protection"]  # protection can also be set in an older place, which applies as well
    checks = older["required_status_checks"]
    if (branch.get("protected") is not True or older.get("enabled") is not False or checks.get("enforcement_level") != "off"
            or checks.get("contexts") != [] or checks.get("checks") != [] or not isinstance(rules, list) or len(rules) >= 100):
        return None
    found = set()
    for rule in rules:
        if rule["type"] == "workflows":
            return None
        if rule["type"] == "required_status_checks":
            required = rule["parameters"]["required_status_checks"]
            if not isinstance(required, list) or not required:
                return None
            found.update((check["context"], check.get("integration_id")) for check in required)
    return found or None


def differences(required, listed):
    if required is None:
        return ["GitHub's answer doesn't settle which checks main requires: look at its rulesets by hand"]
    expected = {(name, ACTIONS) for name in listed}
    return [*(f"GitHub requires {name!r} from {f'app {app}' if app else 'any app'}, and the list in tools/check_repo.py doesn't have it"
              for name, app in sorted(required - expected, key=str)),
            *(f"the list in tools/check_repo.py has {name!r}, and GitHub doesn't require it from GitHub Actions"
              for name, _ in sorted(expected - required))]


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    from check_repo import REQUIRED_CHECK_NAMES

    found = differences(required_checks(api("branches/main"), api("rules/branches/main?per_page=100")), REQUIRED_CHECK_NAMES)
    for difference in found:
        print(f"::error::{difference}")
    print("required checks: the lists differ" if found else f"required checks: GitHub requires the {len(REQUIRED_CHECK_NAMES)} listed here")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
