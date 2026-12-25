"""Record sampled self-grant evidence from current native status and mutation checks.

    python .github/site/self_grant_status.py --artifacts DIR --kernel FILE --output DIR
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
from mutation_status import INTENT_CODE, NODE, ROOT, SHARDS, checkout_file, identity, native_status_request
from mutation_status import record_sampled_project, shard_source, sidecar_of, stage_receipt, write
from policy_input import NotValid
import run_kit
import run_status_cases

TEST = "conformance/project/self-grant-evidence.test.js"
SIDECAR = sidecar_of(TEST)  # the test's planted defects (decision 0056)
CATALOGUE = "conformance/project/self-grant-evidence.json"
CASES = "conformance/project/cases.json"
SOURCE = "evidence/self-grant-source.json"
OBSERVATION = "evidence/self-grant-observation.json"
OBLIGATIONS = {"2": TEST + "::self-grants stay visible and below-floor grants do not count"}
GATES = {"hard": 3, "soft": 0, "deferred": 0, "deferred_open": 0}
JUDGES = (".github/site/self_grant_status.py", ".github/site/mutation_status.py",
          "tools/run_kit.py", "tools/run_status_cases.py")


def observe(inputs: dict[str, bytes], catalogue: dict, kernel: Path) -> dict[str, list[str]]:
    fixtures = json.loads(inputs[CASES])
    case, = [item for item in fixtures["cases"] if item["name"] == catalogue["project"]]
    selected = [(path, json.loads(inputs[path])) for path in catalogue["kit"]]
    commands = {"rust": [str(kernel.resolve())], "javascript": ["node", str(ROOT / "kernel2/dodona-kernel2.js")]}
    peers = {"rust": "javascript", "javascript": "rust"}

    matched = {}
    for family, command in commands.items():
        for path, scenario in selected:
            result = subprocess.run([*command, "scenario"], input=json.dumps(run_kit.question(scenario)),
                                    capture_output=True, encoding="utf-8", check=True, timeout=60)
            problems = run_kit.judge(scenario, result.stdout)
            if problems:
                raise ValueError(f"{family} did not match {path}: {'; '.join(problems)}")
        problems = run_status_cases.judge(case, fixtures["site"], [*command, "status"], commands[peers[family]])
        if problems:
            raise ValueError(f"{family} did not match {case['name']}: {'; '.join(problems)}")
        matched[family] = [*catalogue["kit"], case["name"]]
    return matched


def stage_project(commit: str, artifacts: Path, root: Path, kernel: Path) -> dict:
    catalogue = json.loads(checkout_file(commit, CATALOGUE))
    paths = (TEST, CATALOGUE, CASES, *catalogue["kit"], *JUDGES)
    inputs = {path: checkout_file(commit, path) for path in paths}
    for path in JUDGES:
        if (ROOT / path).read_bytes() != inputs[path]:
            raise ValueError(f"{path} differs from the checked source")
    for path, data in inputs.items():
        write(root / path, data)

    shards, ran, citation = shard_source(commit, artifacts)
    for family, folder in (("rust", "kernel"), ("javascript", "kernel2")):
        stage_receipt(checkout_file(commit, f"{folder}/defects.json"), shards / family,
                      root / "evidence" / family, family, ran, SHARDS)

    source = json.dumps({"commit": commit, "citation": citation, "inputs": {name: identity(data) for name, data in inputs.items()}},
                        sort_keys=True).encode()
    write(root / SOURCE, source)
    matched = observe(inputs, catalogue, kernel)
    write(root / OBSERVATION, json.dumps({"source": identity(source), "matched": matched}).encode())

    index = git("ls-tree", "-r", "--name-only", "-z", commit, "--", "intents")
    intents = [item.decode() for item in index.split(b"\0") if re.fullmatch(rb"intents/[0-9][^/]*\.md", item)]
    for path in (NODE, *INTENT_CODE, *intents, SIDECAR):
        write(root / path, checkout_file(commit, path))
    project_inputs = (*paths, SIDECAR, OBSERVATION, SOURCE, "evidence/rust/*", "evidence/javascript/*")
    project = f"""[project]
name = "dodona-self-grant-evidence"
config = "0.2"

[[binding]]
name = "self-grant-evidence"
provider = "dodona.node-test"
capabilities = ["obligation.enumerate", "obligation.check"]
match = {json.dumps(project_inputs)}

[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
"""
    write(root / "dodona.toml", project.encode())
    return native_status_request(commit, root, "dodona-self-grant-evidence")


def collect(artifacts: Path, kernel: Path, output: Path) -> dict:
    if output.exists():
        raise ValueError("the self-grant evidence output already exists")
    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    with tempfile.TemporaryDirectory(prefix="dodona-self-grant-evidence-") as work:
        root = Path(work).resolve()
        status = stage_project(commit, artifacts, root, kernel)
        result = record_sampled_project(root, status, kernel, output, "0006", OBLIGATIONS, gates=GATES, manifest=SOURCE)
        write(output / Path(OBSERVATION).name, (root / OBSERVATION).read_bytes())
    return {"commit": commit, "intent": "0006", "criteria": list(OBLIGATIONS), "score": result["score"], "level": "sampled"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.artifacts, args.kernel, args.output)
    except (OSError, ValueError, TypeError, KeyError, NotValid, run_status_cases.Unfinished,
            run_status_cases.Skip, subprocess.SubprocessError) as error:
        print(f"self-grant evidence refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
