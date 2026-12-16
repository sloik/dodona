"""Count the hard provider-guide criteria from committed files and real schema validation.

    python .github/site/guide_status.py --kernel FILE --output DIR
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

from model_request import git
from mutation_status import (INTENT_CODE, NODE, checkout_file, identity, native_status_request,
                             record_sampled_project, sidecar_of, write)
from check_examples import check_provider_guide, protocol_schemas
from policy_input import NotValid

GUIDE = "docs/writing-a-provider.md"
EXAMPLES = "conformance/project/provider-wire-examples.test.js"
REFERENCES = "conformance/project/provider-references.test.js"
OBLIGATIONS = {
    "1": EXAMPLES + "::all provider message forms have schema-valid examples",
    "2": REFERENCES + "::configuration, lock and policy each have a reference",
}
VALIDATOR = "4.26.0"
SOURCE = "evidence/source.json"
VALIDATION = "evidence/guide-validation.json"
GATES = {"hard": 2, "soft": 0, "deferred": 1, "deferred_open": 1}
SIDECARS = (sidecar_of(EXAMPLES), sidecar_of(REFERENCES))  # each test's planted defects (decision 0056)
INPUTS = (EXAMPLES, REFERENCES, *SIDECARS, GUIDE, "docs/configuration.md", "protocol/*.schema.json",
          SOURCE, VALIDATION)
PROJECT = f"""[project]
name = "dodona-provider-guide"
config = "0.2"

[[binding]]
name = "provider-guide"
provider = "dodona.node-test"
capabilities = ["obligation.enumerate", "obligation.check"]
match = {json.dumps(INPUTS)}

[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
"""


def stage_inputs(commit: str, root: Path) -> None:
    if version("jsonschema") != VALIDATOR:
        raise ValueError(f"the guide check requires jsonschema=={VALIDATOR}")
    for path in (".github/site/guide_status.py", "tools/check_examples.py"):
        if Path(path).read_bytes() != checkout_file(commit, path):
            raise ValueError(f"{path} differs from the checkout")
    indexed = git("ls-tree", "-r", "--name-only", "-z", commit, "--", "protocol")
    schema_paths = [path.decode() for path in indexed.split(b"\0") if re.fullmatch(rb"protocol/[^/]+\.schema\.json", path)]
    inputs = {path: checkout_file(commit, path) for path in (GUIDE, *schema_paths)}
    for path, raw in inputs.items():
        write(root / path, raw)
    schemas, registry = protocol_schemas(root)
    if len(schemas) != len(schema_paths):
        raise ValueError("the staged schema inventory changed")
    for schema in schemas.values():
        Draft202012Validator.check_schema(schema)
    messages = Draft202012Validator(schemas["messages.schema.json"], registry=registry)
    examples, problems = check_provider_guide(inputs[GUIDE].decode("utf-8"), messages, schemas["common.schema.json"])
    if problems or not examples:
        raise ValueError("provider guide validation failed\n" + "\n".join(problems))
    source = json.dumps({"commit": commit, "validator": f"jsonschema=={VALIDATOR}",
                         "inputs": {path: identity(raw) for path, raw in inputs.items()}}, sort_keys=True).encode()
    validation = {"source": identity(source), "examples": examples, "schemas": len(schemas), "problems": 0}
    write(root / SOURCE, source)
    write(root / VALIDATION, json.dumps(validation).encode())
    for path in (EXAMPLES, REFERENCES, *SIDECARS, "docs/configuration.md"):
        write(root / path, checkout_file(commit, path))


def stage_project(commit: str, root: Path) -> dict:
    stage_inputs(commit, root)
    write(root / "dodona.toml", PROJECT.encode())
    indexed = git("ls-tree", "-r", "--name-only", "-z", commit, "--", "intents")
    intents = [path.decode() for path in indexed.split(b"\0") if re.fullmatch(rb"intents/[0-9][^/]*\.md", path)]
    for path in (NODE, *INTENT_CODE, *intents):
        write(root / path, checkout_file(commit, path))
    return native_status_request(commit, root, "dodona-provider-guide")


def collect(kernel: Path, output: Path) -> dict:
    if output.exists():
        raise ValueError("the provider guide evidence output already exists")
    commit = git("rev-parse", "--verify", "HEAD").decode().strip()
    with tempfile.TemporaryDirectory(prefix="dodona-provider-guide-") as work:
        root = Path(work).resolve()
        status = stage_project(commit, root)
        result = record_sampled_project(root, status, kernel, output, "0003", OBLIGATIONS,
                                        gates=GATES)
        write(output / "guide-validation.json", (root / VALIDATION).read_bytes())
    return {"commit": commit, "intent": "0003", "criteria": list(OBLIGATIONS), "score": result["score"], "level": "sampled"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.kernel, args.output)
    except (OSError, ValueError, TypeError, KeyError, NotValid, SchemaError, subprocess.SubprocessError) as error:
        print(f"provider guide evidence refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
