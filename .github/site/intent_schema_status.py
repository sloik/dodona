"""Record native sampled evidence for the published intent and amendment formats.

    python .github/site/intent_schema_status.py --kernel FILE --output DIR
"""

from __future__ import annotations

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from jsonschema import Draft202012Validator, SchemaError

from guide_status import GUIDE, VALIDATOR
from model_request import git
from mutation_status import (INTENT_CODE, NODE, checkout_file, identity, native_status_request, record_sampled_project,
                             sidecar_of, write)
from check_examples import INTENT_SCHEMA, amendment_example_problems, check_project_intents, protocol_schemas, wire_examples
from policy_input import NotValid

TEST = "conformance/project/intent-schema.test.js"
SIDECAR = sidecar_of(TEST)  # the test's planted defects (decision 0056)
OBLIGATIONS = {"3": TEST + "::project intent and amendment formats validate under their schemas"}
SOURCE = "evidence/intent-schema-source.json"
VALIDATION = "evidence/intent-schema-validation.json"
VALIDATOR_CODE = ("tools/check_examples.py", "tools/intents.py", ".github/site/intent_schema_status.py",
                  ".github/site/guide_status.py", *INTENT_CODE)
SCHEMA_PATH = re.compile(r"protocol/[^/]+\.schema\.json")
INTENT_PATH = re.compile(r"(?:examples/(?:[^/]+/)*)?intents/[0-9][^/]*\.md")


def validate(root: Path) -> dict:
    schemas, registry = protocol_schemas(root)
    for schema in schemas.values():
        Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schemas[INTENT_SCHEMA], registry=registry)
    intent_count, problems = check_project_intents(validator, root=root)
    wire, parsing = wire_examples((root / GUIDE).read_text(encoding="utf-8"))
    problems.extend(parsing)
    messages = Draft202012Validator(schemas["messages.schema.json"], registry=registry)
    results = [record for _, record in wire if record.get("type") == "result"
               and record.get("capability") == "intent.index"]
    for result in results:
        for error in messages.iter_errors(result):
            problems.append(f"worked intent.index result {error.json_path}: {error.message}")
    if not problems:
        problems.extend(amendment_example_problems(results, messages))
    if problems:
        raise ValueError("intent schema validation failed\n" + "\n".join(problems))
    amendments = sum(len(result["body"]["amendments"]) for result in results)
    return {"schemas": len(schemas), "intents": intent_count, "amendments": amendments}


def stage_project(commit: str, root: Path) -> dict:
    if version("jsonschema") != VALIDATOR:
        raise ValueError(f"the intent schema check requires jsonschema=={VALIDATOR}")
    indexed = git("ls-tree", "-r", "--name-only", "-z", commit, "--", "intents", "examples", "protocol")
    paths = [name.decode() for name in indexed.split(b"\0") if name]
    schemas = [path for path in paths if SCHEMA_PATH.fullmatch(path)]
    intents = [path for path in paths if INTENT_PATH.fullmatch(path)]
    inputs = {path: checkout_file(commit, path) for path in (GUIDE, TEST, *VALIDATOR_CODE, *schemas, *intents)}
    for path in VALIDATOR_CODE:
        if Path(path).read_bytes() != inputs[path]:
            raise ValueError(f"{path} differs from the checkout")
    for path, raw in inputs.items():
        write(root / path, raw)
    observed = validate(root)
    if observed["schemas"] != len(schemas) or observed["intents"] != len(intents) or not observed["amendments"]:
        raise ValueError("the validator did not cover the staged schema, intent and amendment inventory")
    source = json.dumps({"commit": commit, "validator": f"jsonschema=={VALIDATOR}",
                         "inputs": {path: identity(raw) for path, raw in inputs.items()}}, sort_keys=True).encode()
    write(root / SOURCE, source)
    write(root / VALIDATION, json.dumps({"source": identity(source), **observed}).encode())
    write(root / NODE, checkout_file(commit, NODE))
    write(root / SIDECAR, checkout_file(commit, SIDECAR))
    project = f"""[project]
name = "dodona-intent-schema"
config = "0.2"

[[binding]]
name = "intent-schema"
provider = "dodona.node-test"
capabilities = ["obligation.enumerate", "obligation.check"]
match = {json.dumps([*inputs, SIDECAR, SOURCE, VALIDATION])}

[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
"""
    write(root / "dodona.toml", project.encode())
    return native_status_request(commit, root, "dodona-intent-schema")


def collect(kernel: Path, output: Path) -> dict:
    if output.exists():
        raise ValueError("the intent schema evidence output already exists")
    commit = git("rev-parse", "--verify", "HEAD").decode().strip()
    with tempfile.TemporaryDirectory(prefix="dodona-intent-schema-") as work:
        root = Path(work).resolve()
        status = stage_project(commit, root)
        result = record_sampled_project(root, status, kernel, output, "0006", OBLIGATIONS,
                                        gates={"hard": 3, "soft": 0, "deferred": 0, "deferred_open": 0}, manifest=SOURCE)
        write(output / Path(VALIDATION).name, (root / VALIDATION).read_bytes())
    return {"commit": commit, "intent": "0006", "criteria": list(OBLIGATIONS), "score": result["score"], "level": "sampled"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.kernel, args.output)
    except (OSError, ValueError, TypeError, KeyError, NotValid, SchemaError, subprocess.SubprocessError) as error:
        print(f"intent schema evidence refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
