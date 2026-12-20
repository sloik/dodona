"""Record native sampled evidence for the output-only trial of intent 0001 criterion 3.

    python .github/site/output_trial_status.py --kernel FILE --output DIR
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from model_request import git
from mutation_status import (INTENT_CODE, NODE, checkout_file, identity, native_status_request, record_sampled_project,
                             sidecar_of, write)
from policy_input import NotValid

TEST = "conformance/project/output-trial.test.js"
READER = "conformance/project/output-trial.js"
RECORD = "conformance/project/output-trial.record.json"
INTENT_FILE = "intents/0001-dodona.md"
SIDECAR = sidecar_of(TEST)  # the test's planted defects (decision 0056)
SOURCE = "evidence/output-trial-source.json"
OBLIGATIONS = {"3": TEST + "::every declared trial run is recorded and scored from its answer"}
INPUTS = (TEST, READER, RECORD)
# Intent 0001 alone: its children's criteria would join its score, and none of them is judged here.
GATES = {"hard": 1, "soft": 1, "deferred": 2, "deferred_open": 2}


def stage_inputs(commit: str, root: Path) -> set[str]:
    identities = {}
    for path in INPUTS:
        raw = checkout_file(commit, path)
        write(root / path, raw)
        identities[path] = identity(raw)
    write(root / SOURCE, json.dumps({"commit": commit, "inputs": identities}, sort_keys=True).encode())
    # The planted defects travel beside the test (decision 0056); a combined trace stages them with its
    # folder in their file paths, so the manifest does not name them.
    write(root / SIDECAR, checkout_file(commit, SIDECAR))
    return {*INPUTS, SOURCE, SIDECAR}


def stage_project(commit: str, root: Path) -> dict:
    trial = stage_inputs(commit, root)
    for path in (INTENT_FILE, NODE, *INTENT_CODE):
        write(root / path, checkout_file(commit, path))
    project = f"""[project]
name = "dodona-output-trial"
config = "0.2"

[[binding]]
name = "output-trial"
provider = "dodona.node-test"
capabilities = ["obligation.enumerate", "obligation.check"]
match = {json.dumps(sorted(trial))}

[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
"""
    write(root / "dodona.toml", project.encode())
    return native_status_request(commit, root, "dodona-output-trial")


def collect(kernel: Path, output: Path) -> dict:
    if output.exists():
        raise ValueError("the output trial evidence output already exists")
    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    with tempfile.TemporaryDirectory(prefix="dodona-output-trial-") as work:
        root = Path(work).resolve()
        result = record_sampled_project(root, stage_project(commit, root), kernel, output, "0001", OBLIGATIONS,
                                        gates=GATES, manifest=SOURCE)
    return {"commit": commit, "intent": "0001", "criteria": list(OBLIGATIONS), "score": result["score"], "level": "sampled"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.kernel, args.output)
    except (OSError, ValueError, TypeError, KeyError, NotValid, subprocess.SubprocessError) as error:
        print(f"output trial refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
