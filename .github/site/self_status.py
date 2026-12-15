"""Stage the sealed model inputs and require a counted self-status result.

    python .github/site/self_status.py stage COMMIT RUST.json JAVASCRIPT.json
    python .github/site/self_status.py require-ready COMMIT STATUS.json
    python .github/site/self_status.py require-counted COMMIT RUN.json STATUS.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

from model_request import LEDGER, ROOT, SELF_STATUS, canonical, host, policy_at, policy_source
from model_results import (
    Unreadable, expected_cases, native_counts_match, protected_intent_documents, require_intent_report, require_policy_report,
)

from check_examples import protocol_validator
from mutation_status import linked, planted_defects, require_caught

OBLIGATION = f"{SELF_STATUS}/self-status.test.js::both kernels derive every protected intent status"
# The test's planted defects (decision 0056). The test is staged from kernel2/, which this change leaves alone, so
# its sidecar is kept with the other conformance sidecars and staged beside it.
SIDECAR = "conformance/project/self-status.test.defects.json"


def read(path: pathlib.Path) -> dict:
    return host.strict_load(path.read_bytes(), limit=None)


def identity(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def stage(root: pathlib.Path, commit: str, rust: pathlib.Path, javascript: pathlib.Path,
          *, git_root: pathlib.Path | None = None) -> None:
    policy = policy_at(commit)
    raw_policy = (root / "policy.toml").read_bytes()
    if identity(raw_policy) != policy["identity"]:
        raise ValueError("the policy file differs from the protected checkout")
    ledger = (root / LEDGER).read_bytes()
    source = root / "kernel2" / "self-status.test.js"
    sidecar = root / SIDECAR
    validator = protocol_validator("project-status.schema.json")
    reports = {"rust.json": rust.read_bytes(), "javascript.json": javascript.read_bytes()}
    documents = protected_intent_documents(root, commit, git_root=git_root)
    for name, data in reports.items():
        report = host.strict_load(data, limit=None)
        errors = list(validator.iter_errors(report))
        if errors:
            raise ValueError(f"{name} does not match the project status schema: {errors[0].message}")
        require_policy_report(report, policy_source(policy), canonical.identity(policy["policy"]))
        require_intent_report(report, documents)
    expected = {"commit": commit, "policy": policy["identity"], "ledger": identity(ledger),
                "intents": sorted(documents), "obligations": sorted(expected_cases(root))}
    bundle = root / SELF_STATUS
    bundle.mkdir()
    for name, data in {**reports, "expected.json": json.dumps(expected, sort_keys=True).encode("utf-8"), "policy.toml": raw_policy,
                       "model.ledger": ledger, source.name: source.read_bytes(),
                       "self-status.test.defects.json": sidecar.read_bytes()}.items():
        (bundle / name).write_bytes(data)


def checked_seal(root: pathlib.Path, commit: str, status: dict, *, git_root: pathlib.Path | None = None) -> dict:
    policy = policy_at(commit)
    require_policy_report(status, policy_source(policy), canonical.identity(policy["policy"]))
    if status["ledger"]["torn"] is not False:
        raise ValueError("the combined status has a torn ledger")
    sealed = read(root / SELF_STATUS / "expected.json")
    if (sealed["commit"], sealed["policy"]) != (commit, policy["identity"]):
        raise ValueError("the seal differs from the protected checkout or policy")
    if identity((root / LEDGER).read_bytes()) != sealed["ledger"]:
        raise ValueError("the model ledger changed after it was sealed")
    documents = protected_intent_documents(root, commit, git_root=git_root)
    if sealed["intents"] != sorted(documents):
        raise ValueError("the seal differs from the protected intent inventory")
    require_intent_report(status, documents)
    return sealed


def self_defects(root: pathlib.Path) -> list[str]:
    """The self-status check's planted defects, as the staged sidecar names them."""
    return planted_defects(root, {"2": OBLIGATION})[OBLIGATION]


def require_ready(root: pathlib.Path, commit: str, status: dict) -> None:
    """The local executor has exactly the self-status check and its planted defects to run."""
    sealed = checked_seal(root, commit, status)
    models = sealed["obligations"]
    obligations = status["report"]["obligations"]
    pending = {OBLIGATION, *self_defects(root)}
    if (not models or obligations.keys() != {*models, *pending}
            or any(obligations[name]["status"] != "unknown" for name in pending)
            or any(obligations[name]["status"] != "passed" for name in models)
            or status["not_checkable"]):
        raise ValueError("the local run needs a current pass for every model and only the self-status check "
                         "and its planted defects pending")
    prior = read(root / SELF_STATUS / "rust.json")["judged"]["obligations"]
    current = status["judged"]["obligations"]
    if current.keys() != obligations.keys() or {name: current[name] for name in models} != prior:
        raise ValueError("the local run would use different model keys")

def require_counted(root: pathlib.Path, commit: str, run: dict, status: dict,
                    *, git_root: pathlib.Path | None = None) -> None:
    sealed = checked_seal(root, commit, status, git_root=git_root)
    if {key: value for key, value in run.items() if key != "counts"} != status:
        raise ValueError("the independent status disagrees with the self-status run")
    validator = protocol_validator("project-status.schema.json")
    if not validator.is_valid(status):
        raise ValueError("the combined status does not match the project status schema")
    bundle = root / SELF_STATUS
    defects = {OBLIGATION: self_defects(root)}
    model_count = len(sealed["obligations"])
    checked = 1 + len(defects[OBLIGATION])
    expected = {"obligations": model_count + checked, "checked": checked, "passed": checked, "reused": model_count,
                **dict.fromkeys(("not_checkable", "refused", "failed", "error", "unavailable", "unsupported"), 0)}
    if not native_counts_match(run["counts"], expected):
        raise ValueError("the self-status run must reuse all models and record one passing check "
                         "and one caught planted defect each")
    report = status["report"]
    obligations = report["obligations"]
    if (obligations.keys() != {*sealed["obligations"], OBLIGATION, *defects[OBLIGATION]}
            or any(item["status"] != "passed" for item in obligations.values())):
        raise ValueError("the combined report lacks current passing model and self-status results")
    require_caught(status, {"2": OBLIGATION}, defects)
    prior = read(bundle / "rust.json")["report"]["intents"]["0001"]
    after = report["intents"]["0001"]
    criterion = status["judged"]["intents"]["0001"]["criteria"].get("2", {})
    if (sorted(criterion.get("checked_by", [])) != linked(OBLIGATION, defects)
            or prior.get("criterion_levels", {}).get("2") != "none"
            or after.get("criterion_levels", {}).get("2") != "sampled"):
        raise ValueError("intent 0001 criterion 2 did not gain sampled credit from the self-status check")
    score = prior["score"]
    if after["score"] != {"of": score["of"], "met": score["met"] + 1}:
        raise ValueError("the root intent did not count the self-status check")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("stage", "require-ready", "require-counted"))
    parser.add_argument("commit")
    parser.add_argument("first", type=pathlib.Path)
    parser.add_argument("second", type=pathlib.Path, nargs="?")
    args = parser.parse_args()
    if (args.mode == "require-ready") != (args.second is None):
        parser.error("require-ready takes one report, while stage and require-counted take two")
    try:
        if args.mode == "require-ready":
            require_ready(ROOT, args.commit, read(args.first))
        elif args.mode == "stage":
            stage(ROOT, args.commit, args.first, args.second)
        else:
            require_counted(ROOT, args.commit, read(args.first), read(args.second))
    except (OSError, ValueError, TypeError, KeyError, Unreadable, subprocess.CalledProcessError, host.Refused) as err:
        print(f"self-status refused: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
