"""Count the architecture claim inventory through the native intent report.

    python .github/site/claim_coverage_status.py --kernel FILE --output DIR
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from model_request import git
from mutation_status import (INTENT_CODE, NODE, checkout_file, identity, native_status_request, record_sampled_project,
                             sidecar_of, write)
from host import strict_load
from policy_input import NotValid

CLAIMS = "spec/CLAIMS.md"
SCENARIOS = "conformance/project/claim-scenarios.json"
TEST = "conformance/project/claim-coverage.test.js"
DEFECTS_TEST = "conformance/project/claim-defects.test.js"
RUNS_TEST = "conformance/project/claim-runs.test.js"
READER = "conformance/project/claim-coverage.js"
SOURCE = "evidence/claim-coverage-source.json"
SIDECARS = (sidecar_of(TEST), sidecar_of(DEFECTS_TEST), sidecar_of(RUNS_TEST))
OBLIGATIONS = {"1": TEST + "::every architecture claim names a real model property or scenario",
               "2": DEFECTS_TEST + "::every modelled claim names a planted defect of its property",
               "3": RUNS_TEST + "::every modelled claim has a run bound to its criterion"}
# The claim-runs check reads which model cases intent 0002 binds to its criterion 3.
INTENT = "intents/0002-kernel-design-is-checked.md"
MODEL_PATH = re.compile(r"spec/[^/]+/[^/]+\.tla", re.ASCII)
CLAIMED_MODEL = re.compile(r"^## Modelled in `([\w-]+)/[\w-]+\.tla`$", re.ASCII | re.MULTILINE)
INTENT_PATH = re.compile(r"intents/[0-9][^/]*\.md", re.ASCII)
SCENARIO_PATH = re.compile(r"(?:conformance|kernel2|spec|tools)/[\w./-]+", re.ASCII)
SCRIPT = re.compile(r".+\.[cm]?js", re.ASCII)


def tracked_files(commit: str) -> set[str]:
    """Accept only regular files in the exact source tree."""
    listing = git("ls-tree", "-r", "-z", commit)
    paths = set()
    for entry in listing.split(b"\0"):
        if not entry:
            continue
        metadata, path = entry.split(b"\t", 1)
        mode, kind, _ = metadata.split()
        if kind == b"blob" and mode in (b"100644", b"100755"):
            paths.add(path.decode("utf-8"))
    return paths


def scenario_paths(raw: bytes) -> set[str]:
    catalogue = strict_load(raw)
    if not isinstance(catalogue, dict) or set(catalogue) != {"seed", "sampled"}:
        raise ValueError("the claim catalogue must have seed and sampled references")
    paths = set()
    for group in catalogue.values():
        if not isinstance(group, dict):
            raise ValueError("the claim catalogue group must be an object")
        for references in group.values():
            if not isinstance(references, list):
                raise ValueError("the claim references must be a list")
            for reference in references:
                path = reference.get("path") if isinstance(reference, dict) else None
                if (not isinstance(path, str) or not SCENARIO_PATH.fullmatch(path)
                        or any(piece in ("", ".", "..") for piece in path.split("/"))):
                    raise ValueError("the claim catalogue names an invalid project path")
                paths.add(path)
    return paths


def staged_as(path: str) -> str:
    """Where a claimed file is staged. Node's provider takes a script of its binding for a test if it is named like one or loads node:test
    (decision 0085). So a script that a claim only names gets `.txt` after its name, and claim-coverage.test.js reads it there."""
    return f"{path}.txt" if SCRIPT.fullmatch(path) and path not in (TEST, DEFECTS_TEST, RUNS_TEST, READER) else path


def stage_inputs(commit: str, root: Path, *, include_project_inputs: bool = False) -> set[str]:
    tracked = tracked_files(commit)
    models = {path for path in tracked if MODEL_PATH.fullmatch(path)}
    intents = {path for path in tracked if INTENT_PATH.fullmatch(path)}
    if SCENARIOS not in tracked:
        raise ValueError("the claim scenario catalogue is missing or is not a regular Git file")
    scenarios = checkout_file(commit, SCENARIOS)
    claims = checkout_file(commit, CLAIMS) if CLAIMS in tracked else b""
    # The planted-defect and run checks read the case list and the configurations of every model the
    # inventory names: which planted cases the model-checker provider accepts depends on what each
    # design configuration checks.
    claimed = set(CLAIMED_MODEL.findall(claims.decode("utf-8")))
    cases = {f"spec/{directory}/expected.json" for directory in claimed}
    configurations = {path for path in tracked if path.endswith(".cfg") and path.count("/") == 2
                      and path.split("/")[1] in claimed and path.startswith("spec/")}
    coverage = {CLAIMS, SCENARIOS, TEST, DEFECTS_TEST, RUNS_TEST, READER, INTENT, *models, *cases, *configurations,
                *scenario_paths(scenarios)}
    inputs = coverage | intents | {NODE, *INTENT_CODE} if include_project_inputs else coverage
    if not inputs | set(SIDECARS) <= tracked:
        raise ValueError("claim coverage inputs are missing or are not regular Git files: "
                         + ", ".join(sorted((inputs | set(SIDECARS)) - tracked)))
    sources: dict[str, str] = {}
    for path in sorted(inputs):
        if sources.setdefault(staged_as(path), path) != path:
            raise ValueError(f"{sources[staged_as(path)]} and {path} would be staged under one name")
    identities = {}
    for path in sorted(inputs):
        raw = scenarios if path == SCENARIOS else checkout_file(commit, path)
        write(root / staged_as(path), raw)
        identities[path] = identity(raw)

    write(root / SOURCE, json.dumps({"commit": commit, "inputs": identities}, sort_keys=True).encode())
    # Each test's planted defects travel beside it (decision 0056). They are not claim inputs, and a combined
    # trace stages them with its folder in their file paths, so the manifest does not name them.
    for path in SIDECARS:
        write(root / path, checkout_file(commit, path))
    return {*map(staged_as, coverage), SOURCE, *SIDECARS}


def stage_project(commit: str, root: Path) -> dict:
    coverage = stage_inputs(commit, root, include_project_inputs=True)
    project = f"""[project]
name = "dodona-claim-coverage"
config = "0.2"

[[binding]]
name = "claim-coverage"
provider = "dodona.node-test"
capabilities = ["obligation.enumerate", "obligation.check"]
match = {json.dumps(sorted(coverage))}

[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
"""
    write(root / "dodona.toml", project.encode())
    return native_status_request(commit, root, "dodona-claim-coverage")


def collect(kernel: Path, output: Path) -> dict:
    if output.exists():
        raise ValueError("the claim coverage output already exists")
    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    with tempfile.TemporaryDirectory(prefix="dodona-claim-coverage-") as work:
        root = Path(work).resolve()
        result = record_sampled_project(
            root, stage_project(commit, root), kernel, output, "0002", OBLIGATIONS,
            gates={"hard": 3, "soft": 0, "deferred": 0, "deferred_open": 0}, manifest=SOURCE,
        )
    return {"commit": commit, "intent": "0002", "criteria": list(OBLIGATIONS), "score": result["score"], "level": "sampled"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.kernel, args.output)
    except (OSError, ValueError, TypeError, KeyError, NotValid, subprocess.SubprocessError) as error:
        print(f"claim coverage refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
