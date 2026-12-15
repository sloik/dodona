"""Count the two hard platform-vector criteria using native project status.

    python .github/site/vector_status.py --artifacts DIR --kernel FILE --output DIR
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
from vector_kernel import BUILD_RECORD, source_tree
from mutation_status import (INTENT_CODE, NODE, artifact_bytes, checkout_file, identity, native_status_request,
                             record_sampled_project, sidecar_of, write)
from policy_input import NotValid
from vector_receipts import SUITES, vector_source

CHECK = "conformance/project/platform-vectors.test.js"
WINDOWS_CHECK = "conformance/project/platform-vectors-windows.test.js"
CATALOGUES = "conformance/project/vector-catalogues.test.js"
INVENTORY = "conformance/project/vector-inventory.js"
SOURCE = "evidence/source.json"
GATES = {"hard": 3, "soft": 0, "deferred": 0, "deferred_open": 0}
OBLIGATIONS = {
    "1": CATALOGUES + "::the canonical encoding and path suites have vectors",
    "2": CHECK + "::both kernels match the committed vectors on Linux and macOS",
    "3": WINDOWS_CHECK + "::both kernels match the committed vectors on Windows",
}
VECTOR_FILES = tuple(f"conformance/vectors/{suite[0]}" for suite in SUITES.values())
PLATFORMS = ("linux", "macos", "windows")
PRODUCERS = ("rust", "javascript")
SIDECARS = tuple(sidecar_of(test) for test in (CHECK, WINDOWS_CHECK, CATALOGUES))  # planted defects (decision 0056)
EVIDENCE_PATHS = (CHECK, WINDOWS_CHECK, CATALOGUES, *SIDECARS, INVENTORY, *VECTOR_FILES, SOURCE,
                  "evidence/vectors/*/*.log", f"evidence/vectors/*/{BUILD_RECORD}")
PROJECT = f"""[project]
name = "dodona-vector-evidence"
config = "0.2"

[[binding]]
name = "platform-vectors"
provider = "dodona.node-test"
capabilities = ["obligation.enumerate", "obligation.check"]
match = {json.dumps(EVIDENCE_PATHS)}

[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
"""


def stage_inputs(commit: str, artifacts: Path, root: Path) -> None:
    for suite, (filename, judge, _) in SUITES.items():
        raw = vector_source(commit, suite)
        if not judge.read_vectors():
            raise ValueError(f"{suite} vector catalogue is empty")
        write(root / "conformance/vectors" / filename, raw)
    names = {BUILD_RECORD, *(f"{kernel}-{suite}.log" for kernel in PRODUCERS for suite in SUITES)}
    for platform in PLATFORMS:
        receipt = artifacts / f"vector-evidence-{platform}"
        if {path.name for path in receipt.iterdir()} != names:
            raise ValueError(f"{platform} vector receipt inventory differs from the declared judges")
        for name in sorted(names):
            write(root / "evidence/vectors" / platform / name, artifact_bytes(receipt / name))
    source = {
        "commit": commit,
        "judges": {suite: identity(checkout_file(commit, f"tools/{Path(judge.__file__).name}"))
                   for suite, (_, judge, _) in SUITES.items()},
        "rust_tree": source_tree(commit, "kernel"),
        "javascript_tree": source_tree(commit, "kernel2"),
    }
    write(root / SOURCE, json.dumps(source).encode())
    for relative in (CHECK, WINDOWS_CHECK, CATALOGUES, *SIDECARS, INVENTORY):
        write(root / relative, checkout_file(commit, relative))


def stage_project(commit: str, artifacts: Path, root: Path) -> dict:
    stage_inputs(commit, artifacts, root)
    write(root / "dodona.toml", PROJECT.encode())
    indexed = git("ls-tree", "-r", "--name-only", "-z", commit, "--", "intents")
    intents = [path.decode("utf-8") for path in indexed.split(b"\0")
               if re.fullmatch(rb"intents/[0-9][^/]*\.md", path)]
    for relative in (NODE, *INTENT_CODE, *intents):
        write(root / relative, checkout_file(commit, relative))
    return native_status_request(commit, root, "dodona-vector-evidence")


def collect(artifacts: Path, kernel: Path, output: Path) -> dict:
    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    if output.exists():
        raise ValueError("the vector evidence output already exists")
    with tempfile.TemporaryDirectory(prefix="dodona-vector-status-") as work:
        root = Path(work).resolve()
        status = stage_project(commit, artifacts, root)
        result = record_sampled_project(
            root, status, kernel, output, "0004", OBLIGATIONS,
            gates=GATES,
        )
    return {"commit": commit, "intent": "0004", "criteria": list(OBLIGATIONS), "score": result["score"], "level": "sampled"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.artifacts, args.kernel, args.output)
    except (OSError, ValueError, TypeError, KeyError, NotValid, subprocess.SubprocessError) as error:
        print(f"vector evidence refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
