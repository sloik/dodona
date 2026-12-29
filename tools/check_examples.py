"""Validate the schemas, guide examples, policy, project intent files and draft lock fixtures.

    python tools/check_examples.py
    python tools/check_examples.py --evidence-ledger PATH

Stage-0 helper (decision 0023). Unlike the other helpers this one needs a
third-party package, `jsonschema`, because a JSON Schema validator is not in
the standard library. It runs in CI with a pinned version. Without the package
it says so and fails: a check that silently does nothing is not a check.
Status controls exercise the policy identity requirement and absence of evidence or acts.

Exit status is 0 only if the schemas, examples, policy and project intent files validate.
The evidence-strength, status-policy, project criteria and draft lock controls
must also give the expected results.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from copy import deepcopy
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tarfile
import tempfile
from zipfile import ZipFile
import tomllib

from host import Refused, check_run_description, strict_load

ROOT = pathlib.Path(__file__).resolve().parent.parent
INTENT_SCHEMA = "project-intent.schema.json"


def protocol_schemas(root: pathlib.Path = ROOT) -> tuple[dict, object]:
    """Read the repository's schema references into a local registry."""
    from referencing import Registry, Resource

    schemas = {path.name: json.loads(path.read_text(encoding="utf-8"))
               for path in sorted((root / "protocol").glob("*.schema.json"))}
    registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema))
                                         for schema in schemas.values())
    return schemas, registry


def protocol_validator(filename: str, definition: str = ""):
    """The validator of a protocol schema, or of one definition in its `$defs`."""
    from jsonschema import Draft202012Validator

    schemas, registry = protocol_schemas()
    schema = schemas[filename]
    Draft202012Validator.check_schema(schema)
    if definition:
        schema = {"$ref": f"{schema['$id']}#/$defs/{definition}"}
    return Draft202012Validator(schema, registry=registry)


def check_project_intents(validator, *, root: pathlib.Path = ROOT) -> tuple[int, list[str]]:
    """Check the decoded front matter against the schema after the source reader judges it."""
    import intents

    problems = []
    paths = sorted([*(root / "intents").glob("[0-9]*.md"), *(root / "examples").glob("**/intents/[0-9]*.md")])
    if not paths:
        problems.append("no project intent files found")
    for path in paths:
        name = path.relative_to(root)
        try:
            front, criteria, _ = intents.read(path)
            decoded = dict(front, id=json.loads(front["id"]), parent=json.loads(front.get("parent", '""')), criteria=criteria)
        except (intents.Unreadable, OSError) as err:
            problems.append(f"{name}: could not decode the intent file: {err}")
            continue
        for err in validator.iter_errors(decoded):
            problems.append(f"{name}: {err.json_path}: {err.message}")

    deferred = {"id": "1", "words": "Replay the sample", "gate": "deferred", "condition": "the sample is replayed"}
    valid_deferred = dict(deferred, limit_days=90)
    valid = {"id": "0001", "parent": "", "criteria": [valid_deferred], "touches": ["source/"]}
    if not validator.is_valid(valid):
        problems.append("project intent schema refuses valid front matter with a deferred criterion")
    varying = dict(valid_deferred, checks=["quality/*"], varying={"quality/*": {"runs": 5, "agree": 4}})
    if not validator.is_valid(dict(valid, criteria=[varying])):
        problems.append("project intent schema refuses valid varying checks")
    links = ["specification-code", "code-runs", "runs-world"]
    for declared in (*([link] for link in links), links[::-1]):  # decision 0099: the intent reader takes and refuses the same lists
        if not validator.is_valid(dict(valid, criteria=[dict(valid_deferred, not_applicable=declared)])):
            problems.append(f"project intent schema refuses the declaration {declared}")
    for label, changed in (
        ("a varying declaration without links", {"criteria": [{key: value for key, value in varying.items() if key != "checks"}]}),
        ("an empty varying declaration", {"criteria": [dict(varying, varying={})]}),
        ("a varying selector with table markup", {"criteria": [dict(varying, varying={"a|b": {"runs": 5, "agree": 4}})]}),
        ("a varying declaration using a boolean count", {"criteria": [dict(varying, varying={"quality/*": {"runs": True, "agree": 4}})]}),
        *((f"{label} as declaration", {"criteria": [dict(valid_deferred, not_applicable=declared)]}) for label, declared in (
            ("an empty list", []), ("an unknown link", ["runs-everywhere"]), ("a link twice", links[:1] * 2), ("one word", links[0]))),
        ("a letter in the intent ID", {"id": "00a1"}),
        ("an inline value for touches", {"touches": "source/"}),
        ("an unknown top-level field", {"oth": "unknown"}),
        ("a deferred criterion without limit_days", {"criteria": [deferred]}),
        ("a letter in a criterion ID", {"criteria": [dict(valid_deferred, id="abc")]}),
    ):
        if validator.is_valid(dict(valid, **changed)):
            problems.append(f"project intent schema accepts {label}")
    return len(paths), problems


def lock_platform_problems(lock: dict) -> list[str]:
    """Report repeated exact platforms and contradictory emulation within lock entries."""
    problems = []
    for entry in lock["entries"]:
        seen = set()
        for pin in entry["platforms"]:
            fields = pin["platform"]
            if fields.get("emulated_on") == fields["arch"]:
                problems.append(f"{entry['kind']} {entry['name']}: emulated_on matches arch {fields['arch']}")
            platform = json.dumps(fields, sort_keys=True)
            if platform in seen:
                problems.append(f"{entry['kind']} {entry['name']}: repeated platform {platform}")
            seen.add(platform)
            programs = pin.get("programs")
            if programs is not None and (pin.get("entry") not in programs
                                         or programs != sorted(programs, key=lambda name: name.encode("utf-16-be"))):
                problems.append(f"{entry['kind']} {entry['name']}: invalid archive program list")
    return problems


def check_lock_platform_fixtures(validator=None) -> list[str]:
    """Judge the same offline fixtures with or without the optional schema validator."""
    vectors = json.loads((ROOT / "conformance/vectors/tool-tree.json").read_text(encoding="utf-8"))
    digests = {case["name"]: case["digest"] for case in vectors["accept"]}
    linux = {"os": "linux", "arch": "x86_64"}
    linux_gnu = dict(linux, libc="gnu")
    windows = {"os": "windows", "arch": "x86_64"}
    duplicate = 'tool sample-tool: repeated platform {"arch": "x86_64", "libc": "gnu", "os": "linux"}'
    fixtures = [
        ("different operating systems", linux_gnu, windows, [], True),
        ("different libc values", linux_gnu, dict(linux, libc="musl"), [], True),
        ("omitted libc", linux, linux_gnu, [], True),
        ("omitted emulation", windows, dict(windows, emulated_on="aarch64"), [], True),
        ("conflicting digests on one exact platform", linux_gnu, {"libc": "gnu", **linux}, [duplicate], True),
    ]
    for arch in ("aarch64", "x86_64"):
        contradictory = dict(windows, arch=arch, emulated_on=arch)
        fixtures.append((f"same architecture emulation on {arch}", linux, contradictory,
                         [f"tool sample-tool: emulated_on matches arch {arch}"], False))
    problems = []
    for label, first, second, expected, schema_valid in fixtures:
        lock = {
            "lock": "0.2",
            "entries": [{
                "kind": "tool",
                "name": "sample-tool",
                "version": "1.0.0",
                "requires": [],
                "platforms": [
                    {"platform": first, "digest": digests["two files"],
                     "upstream": {"source": "fixture:sample-tool-a", "published_digest": "sha256:" + "a" * 64}},
                    {"platform": second, "digest": digests["with a link inside the tree"],
                     "upstream": {"source": "fixture:sample-tool-b", "published_digest": "sha256:" + "b" * 64}},
                ],
            }],
        }
        if validator is not None:
            error = next(validator.iter_errors(lock), None)
            if schema_valid and error is not None:
                problems.append(f"lock fixture {label}: draft schema rejects the shape: {error.message}")
            elif not schema_valid and error is None:
                problems.append(f"lock fixture {label}: draft schema accepts the invalid shape")
        actual = lock_platform_problems(lock)
        if actual != expected:
            problems.append(f"lock fixture {label}: expected {expected}, got {actual}")
    return problems


def check_generated_staged_lock(validator) -> list[str]:
    """Validate a lock produced from a staged executable and a staged archive."""
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder)
        stage = root / "stage"
        stage.mkdir()
        artifact = stage / "runtime.exe"
        content = b"sample runtime"
        artifact.write_bytes(content)
        artifact.chmod(0o755)
        pin = {"platform": {"os": "windows", "arch": "x86_64"}, "tree": "stage", "entry": artifact.name,
               "upstream": {"source": "https://example.invalid/runtime.exe",
                            "published_digest": "sha256:" + hashlib.sha256(content).hexdigest()}}
        package = root / "package"
        package.mkdir()
        (package / artifact.name).write_bytes(content)
        (package / artifact.name).chmod(0o755)
        (package / "guide.txt").write_bytes(b"sample guide")
        (package / "guide.txt").chmod(0o644)
        archive = root / "package.zip"
        with ZipFile(archive, "w") as release:
            for member in package.iterdir():
                release.write(member, "release/" + member.name)
        archive_pin = dict(pin, tree=package.name, archive={"path": archive.name, "root": "release", "programs": [artifact.name]},
                           upstream={"source": "https://example.invalid/package.zip",
                                     "published_digest": "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()})
        tar = root / "runtime.tar"
        member_name = "release/bin/runtime"
        with tarfile.open(tar, "w") as release, artifact.open("rb") as program:
            member = release.gettarinfo(str(artifact), member_name)
            member.mode |= 0o100
            release.addfile(member, program)
        tar_pin = dict(pin, archive={"path": tar.name, "member": member_name},
                       upstream={"source": "https://example.invalid/runtime.tar",
                                 "published_digest": "sha256:" + hashlib.sha256(tar.read_bytes()).hexdigest()})
        source, output = root / "release.json", root / "lock.json"
        source.write_text(json.dumps({"entries": [
            {"kind": "tool", "name": name, "version": "1.0", "requires": [], "platforms": [selected]}
            for name, selected in (("runtime", pin), ("package", archive_pin), ("member", tar_pin))
        ]}), encoding="utf-8")
        try:
            result = subprocess.run([sys.executable, str(ROOT / "tools/resolve_staged_lock.py"), str(source), str(output)],
                                    capture_output=True, text=True, timeout=10)
            if result.returncode != 0:
                return [f"staged lock generator exited {result.returncode}: {result.stderr.strip()}"]
            lock = json.loads(output.read_text(encoding="utf-8"))
        except (OSError, ValueError, subprocess.TimeoutExpired) as err:
            return [f"staged lock fixture could not be read: {err}"]
    schema_problems = [f"generated staged lock: {err.message}" for err in validator.iter_errors(lock)]
    if schema_problems:
        return schema_problems
    member_entry, = (entry for entry in lock["entries"] if entry["name"] == "member")
    member_pin, = member_entry["platforms"]
    if member_pin.get("archive_member") != member_name:
        return ["generated staged lock: missing TAR member provenance"]
    controls = {
        "no entry": {key: value for key, value in member_pin.items() if key != "entry"},
        "both archive profiles": dict(member_pin, programs=[member_pin["entry"]]),
    }
    for label, candidate in controls.items():
        if validator.is_valid({"lock": "0.2", "entries": [dict(member_entry, platforms=[candidate])]}):
            schema_problems.append(f"generated staged lock: schema accepts TAR member with {label}")
    return schema_problems + lock_platform_problems(lock)


def evidence_strength_problems(validator) -> list[str]:
    """Validate paired synthetic records that differ only by the presence of strength."""
    digest = "sha256:" + "0" * 64
    record = {
        "record": digest, "obligation": digest, "core_key": digest,
        "platform": {"os": "linux", "arch": "x86_64"}, "verdict": "passed",
        "inputs": {"specified_by": [digest], "targets": [digest], "closure": [],
                   "tools": [], "config": digest, "expect": "holds"},
        "provider": {"name": "fixture", "version": "1", "protocol": "0.2"},
        "executor": {"name": "fixture", "version": "1"}, "isolation": "none",
        "origin": {"writer": "fixture"}, "runs": [{"exit_status": 0, "output": digest, "tools_ran": []}],
    }
    problems = []
    key = validator.evolve(schema={"$ref": validator.schema["$id"] + "#/$defs/core_key_preimage"})
    lists = {name: digest for name in ("specified_by", "targets", "closure")}  # one digest for each list (decision 0086)
    stated = dict(record, kind="check", strength={"class": "test", "rank": "sampled"})
    for label, inputs, valid in (("one digest for each list", lists, True), ("a cut digest for its targets", {"targets": digest[:-1]}, False)):
        if validator.is_valid(dict(stated, inputs=dict(stated["inputs"], **inputs))) != valid:
            problems.append(f"evidence with {label}: {'refused' if valid else 'accepted'} by evidence-record.schema.json")
    for kind, needs_strength in (("check", True), ("specification", True), ("conformance", True), ("build", False)):
        inputs = right_lists(kind, record["inputs"], digest)
        without_strength = dict(record, kind=kind, inputs=inputs)
        with_strength = dict(without_strength, strength={"class": "test", "rank": "sampled"})
        invalid, valid = ((without_strength, with_strength) if needs_strength else (with_strength, without_strength))
        errors = list(validator.iter_errors(valid))
        if errors:
            problems.append(f"evidence {kind} control: {errors[0].message}")
        if validator.is_valid(invalid):
            wrong = "without strength" if needs_strength else "with strength"
            problems.append(f"evidence {kind}: accepts a record {wrong}")
        for label, wrong_inputs in wrong_lists(kind, inputs, digest):
            if validator.is_valid(dict(valid, inputs=wrong_inputs)):
                problems.append(f"evidence {kind} {label}: accepted by evidence-record.schema.json")
            if key.is_valid({"obligation": digest, "kind": kind, "inputs": wrong_inputs, "provider": record["provider"]}):
                problems.append(f"the key of the kind `{kind}` {label}: accepted by evidence-record.schema.json")
    vectors = json.loads((ROOT / "conformance/vectors/core-key.json").read_text(encoding="utf-8"))["accept"]
    problems.extend(f"the key vector `{one['name']}`: refused by evidence-record.schema.json" for one in vectors if not key.is_valid(one["preimage"]))
    if not {"check", "conformance"} <= {one["preimage"]["kind"] for one in vectors}:
        problems.append("the key vectors: none of them is a conformance check, or none is a check")
    return problems


IN_A_CONFORMANCE_KEY = ("specified_by", "targets", "mapping", "closure")


def right_lists(kind: str, inputs: dict, digest: str) -> dict:
    """The inputs of a key of this kind. An older key holds its lists themselves. A conformance check has only the newer form, and a mapping (decision 0100, rule 5)."""
    return {**inputs, **dict.fromkeys(IN_A_CONFORMANCE_KEY, digest)} if kind == "conformance" else inputs


def wrong_lists(kind: str, inputs: dict, digest: str) -> list[tuple[str, dict]]:
    """What the right inputs of a key turn into when a list doesn't fit the kind: a mapping in another kind, or anything but one digest in a conformance check."""
    if kind != "conformance":
        return [("with a mapping", dict(inputs, mapping=digest))]
    others = (("a list", [digest]), ("an empty list", []), ("a cut digest", digest[:-1]), ("null", None))
    return [(f"without `{name}`", {field: value for field, value in inputs.items() if field != name}) for name in IN_A_CONFORMANCE_KEY] + [
        (f"whose `{name}` is {said}", {**inputs, name: value}) for name in IN_A_CONFORMANCE_KEY for said, value in others]


def check_evidence_ledger(path: pathlib.Path, validators: dict) -> int:
    """Judge every complete evidence body in the ledger that will be kept."""
    import ledger

    counts = {"native": 0, "stage0": 0}
    problems = []
    try:
        data = ledger.read(path)
    except (ledger.Corrupt, OSError) as err:
        print(f"PROBLEM {path}: {err}")
        return 1
    if data["torn"]:
        problems.append("the ledger ends in an incomplete entry")
    bodies = 0
    for index, entry in enumerate(data["entries"], 1):
        if entry["kind"] != "evidence":
            continue
        bodies += 1
        body = entry["body"]
        errors = {kind: next(validator.iter_errors(body), None) for kind, validator in validators.items()}
        accepted = [kind for kind, error in errors.items() if error is None]
        if len(accepted) == 1:
            counts[accepted[0]] += 1
        elif accepted:
            problems.append(f"#{index} evidence matches more than one schema")
        else:
            reasons = [f"{kind} {error.json_path}: {error.message[:160]}" for kind, error in errors.items()]
            problems.append(f"#{index} evidence is invalid ({', '.join(reasons)})")
    if not bodies:
        problems.append("the ledger contains no evidence")
    for message in problems:
        print(f"PROBLEM {path}: {message}")
    print(json.dumps({"evidence": counts, "problems": len(problems)}))
    return 1 if problems else 0


def executor_recovery_problems(messages) -> list[str]:
    """Only a lost outcome with its exact wire fields reports terminal loss."""
    problems = []
    envelope = {"type": "result", "id": "r", "capability": "run.submit"}
    outcomes = (
        ({"state": "lost", "handle": "old"}, True),
        ({"state": "lost"}, False),
        ({"state": "lost", "handle": ""}, False),
        ({"state": "lost", "handle": "old", "report": {}}, False),
    )
    for body, valid in outcomes:
        if messages.is_valid(dict(envelope, body=body)) != valid:
            problems.append(f"executor recovery: wrong wire schema result for {body!r}")
    for code in ("unknown-handle", "submission-conflict"):
        if not messages.is_valid({"type": "error", "id": "r", "code": code}):
            problems.append(f"executor recovery: wire schema refused {code}")
    return problems


def mapping_problems(messages) -> list[str]:
    """Each kind of check is started under one capability, and only a conformance check names a mapping, in its obligation (decision 0100).
    No list of an obligation names a file twice."""
    digest = "sha256:" + "0" * 64
    homes = {"check": "obligation.check", "specification": "obligation.check", "build": "artifact.build", "conformance": "conformance.check"}
    mapped = {"mapping": ["map/m"]}

    def fitting(kind: str) -> dict:
        return mapped if kind == "conformance" else {}

    def obligation(kind: str, more: dict) -> dict:
        return {"name": "one", "kind": kind, "specified_by": ["spec/s"], "targets": ["src/t"], "expect": "holds", "config": {}, **more}

    def start(capability: str, kind: str, more: dict, **beside) -> dict:
        body = {"op": "start", "obligation": dict(obligation(kind, more), binding="b"), "tools": [], "platform": {"os": "linux", "arch": "x86_64"},
                "inputs": [{"path": path, "identity": digest} for path in ("map/m", "spec/s", "src/t")], **beside}
        return {"type": "request", "id": "1", "deadline_ms": 1000, "capability": capability, "body": body}

    def answer(kind: str, more: dict) -> dict:
        return {"type": "result", "id": "1", "capability": "obligation.enumerate", "body": {"obligations": [obligation(kind, more)]}}

    cases = [(f"the start of the kind `{kind}` under {capability}", start(capability, kind, fitting(kind)), capability == home)
             for kind, home in homes.items() for capability in sorted(set(homes.values()))]
    cases.append(("a start with a mapping beside its obligation", start("conformance.check", "conformance", mapped, mapping=[{"path": "map/m", "identity": digest}]), False))
    for kind, home in homes.items():
        wrong = [("a mapping", mapped)] if kind != "conformance" else [("no mapping", {}), ("an empty mapping", {"mapping": []}), ("a mapping that names a file twice", {"mapping": ["map/m"] * 2})]
        wrong += [(f"a file twice in {field}", dict(fitting(kind), **{field: ["src/t"] * 2})) for field in ("specified_by", "targets")]
        cases.append((f"an answer with the kind `{kind}`", answer(kind, fitting(kind)), True))
        for label, more in wrong:
            cases += [(f"the start of the kind `{kind}` with {label}", start(home, kind, more), False), (f"an answer with the kind `{kind}` and {label}", answer(kind, more), False)]
    return [f"{label}: {'refused' if valid else 'accepted'} by messages.schema.json" for label, message, valid in cases if messages.is_valid(message) != valid]


def scoped_criterion_problems(criterion) -> list[str]:
    """A link carries patterns exactly when its criterion has scopes (decision 0048), and only a criterion without
    them names the patterns that matched nothing (decision 0082), as the kernels refuse."""
    link = {"binding": "checks", "obligation": "o1"}
    scoped = {"id": "1", "statement": "s", "gate": "hard", "links": [dict(link, patterns=["o*"])], "scopes": {"p": ["o*"]}}
    unscoped = {"id": "1", "statement": "s", "gate": "hard", "links": [link]}
    cases = (
        ("a scoped criterion with patterned links", scoped, True),
        ("an unscoped criterion without patterns", unscoped, True),
        ("a scoped link without patterns", dict(scoped, links=[link]), False),
        ("link patterns without scopes", dict(unscoped, links=[dict(link, patterns=["o*"])]), False),
        ("unmatched patterns", dict(unscoped, unmatched=["p*", "q"]), True),
        ("no unmatched pattern", dict(unscoped, unmatched=[]), True),
        ("unmatched patterns beside scopes", dict(scoped, unmatched=["p*"]), False),
        ("no unmatched pattern beside scopes", dict(scoped, unmatched=[]), False),
        ("an unmatched pattern given twice", dict(unscoped, unmatched=["p*", "p*"]), False),
        ("an unmatched pattern that is empty", dict(unscoped, unmatched=[""]), False),
        ("an unmatched pattern that is a number", dict(unscoped, unmatched=[1]), False),
        ("unmatched patterns given as text", dict(unscoped, unmatched="p*"), False),
    )
    return [f"intent criterion schema: wrong result for {label}"
            for label, candidate, valid in cases if criterion.is_valid(candidate) != valid]


FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})([^`\n]*)$")


def compact_wire_line(line: str) -> bool:
    """True if the line is compact JSON: no whitespace outside a string.

    Hosts send one compact message per line, and a run-result frame is always
    compact (protocol/README.md), so a worked example with spaces between
    tokens shows a frame no host sends.
    """
    in_string = escaped = False
    for character in line:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
        elif character in " \t":
            return False
    return True


def wire_examples(guide: str) -> tuple[list[tuple[int, dict]], list[str]]:
    """Read JSON Lines published in completed Markdown JSON fences."""
    examples, problems = [], []
    marker, language = "", ""
    in_comment = False
    block = []
    for number, line in enumerate(guide.splitlines(), 1):
        fence = FENCE.fullmatch(line)
        if marker:
            if fence and fence[1][0] == marker[0] and len(fence[1]) >= len(marker) and not fence[2].strip():
                examples.extend(block)
                marker, block = "", []
            elif language == "json" and line.strip():
                if not compact_wire_line(line):
                    problems.append(f"docs/writing-a-provider.md line {number}: "
                                    "worked example is not compact JSON, as hosts send it")
                try:
                    block.append((number, strict_load(line.strip().encode("utf-8"))))
                except Refused as err:
                    problems.append(f"docs/writing-a-provider.md line {number}: invalid wire JSON ({err})")
        elif not in_comment and line.lstrip().startswith("<") and not line.lstrip().startswith("<!--"):
            problems.append(f"docs/writing-a-provider.md line {number}: raw HTML blocks can hide worked examples")
        elif in_comment or "<!--" in line:
            for boundary in re.finditer(r"<!--|-->", line):
                if boundary[0] == ("-->" if in_comment else "<!--"):
                    in_comment = not in_comment
        elif fence:
            marker, language = fence[1], fence[2].strip()
    if marker and language == "json":
        problems.append("docs/writing-a-provider.md: unclosed JSON fence")
    return examples, problems


def message_choices(shape: dict, defs: dict) -> Iterator[dict]:
    """Expand the references and disjoint body choices used by the wire schema."""
    if "$ref" in shape:
        yield from message_choices(defs[shape["$ref"].removeprefix("#/$defs/")], defs)
    elif "oneOf" in shape:
        for option in shape["oneOf"]:
            yield from message_choices(option, defs)
    else:
        yield shape


def wire_example_coverage(schema: dict, capabilities: set[str], examples: list[dict],
                          body_matches: Callable[[dict, dict], bool] | None = None) -> list[str]:
    """Require each envelope and each capability body form listed by the schema."""
    defs = schema["$defs"]
    by_type = {}
    for example in examples:
        kind = example.get("type")
        if isinstance(kind, str):
            by_type.setdefault(kind, []).append(example)
    problems = []
    for envelope in message_choices(schema, defs):
        kind = envelope["properties"]["type"]["const"]
        if kind not in ("request", "result"):
            if not by_type.get(kind):
                problems.append(f"docs/writing-a-provider.md: no worked example for {kind}")
            continue
        dispatch = {
            entry["if"]["properties"]["capability"]["const"]: entry["then"]["properties"]["body"]
            for entry in envelope["allOf"]
        }
        if dispatch.keys() != capabilities or len(dispatch) != len(envelope["allOf"]):
            problems.append(f"protocol/messages.schema.json: {kind} capability dispatch differs from common.schema.json")
        for capability, shape in dispatch.items():
            bodies = [item["body"] for item in by_type.get(kind, [])
                      if item.get("capability") == capability and isinstance(item.get("body"), dict)]
            for choice in message_choices(shape, defs):
                required = set(choice["required"])
                literals = {key: choice["properties"][key]["const"] for key in required
                            if "const" in choice["properties"][key]}
                if body_matches is None:
                    covered = any(required <= body.keys() and all(body[key] == value for key, value in literals.items())
                                  for body in bodies)
                else:
                    covered = any(body_matches(choice, body) for body in bodies)
                if not covered:
                    labels = {key: key for key in required}
                    for key in required:
                        if key in literals:
                            labels[key] = f"{key}={literals[key]}"
                        elif "enum" in choice["properties"][key]:
                            allowed = " or ".join(map(str, choice["properties"][key]["enum"]))
                            labels[key] = f"{key}={allowed}"
                    form = ", ".join(labels[key] for key in sorted(required))
                    problems.append(f"docs/writing-a-provider.md: no worked example for {kind} {capability} ({form})")
    return problems


def check_provider_guide(guide: str, messages, common: dict) -> tuple[int, list[str]]:
    """Accept only schema-valid worked examples for every declared body form."""
    examples, problems = wire_examples(guide)
    valid = []
    for number, message in examples:
        error = next(messages.iter_errors(message), None)
        if error is None:
            valid.append(message)
        else:
            problems.append(f"docs/writing-a-provider.md line {number}: {error.message[:160]}")
    kinds = set(common["$defs"]["capability"]["enum"])
    problems.extend(wire_example_coverage(messages.schema, kinds, valid,
                                          lambda choice, body: messages.evolve(schema=choice).is_valid(body)))
    problems.extend(worked_run_problems(valid))
    problems.extend(amendment_example_problems(valid, messages))
    return len(examples), problems


def worked_run_problems(examples: list[dict]) -> list[str]:
    """Use the host's input and argument rules for documented start and next pairs."""
    starts = {(message["capability"], message["id"]): message["body"] for message in examples
              if message["type"] == "request" and message["body"].get("op") == "start"}
    manifests = [message["manifest"] for message in examples if message["type"] == "manifest"]
    problems = []
    for message in examples:
        if message["type"] != "result" or "next" not in message["body"]:
            continue
        capability, request = message["capability"], message["id"]
        start = starts.get((capability, request))
        if start is None:
            problems.append(f"docs/writing-a-provider.md: {capability} next has no matching start ({request})")
            continue
        tools = {item["name"]: item["digest"] for item in start["tools"]}
        inputs = {item["path"]: item["identity"] for item in start["inputs"]}
        obligation = start["obligation"]
        named = set(obligation["specified_by"] + obligation["targets"] + obligation.get("mapping", []))
        offers = [manifest for manifest in manifests if
                  any(item["capability"] == capability for item in manifest["capabilities"])]
        if capability == "obligation.check" and len(offers) != 1:
            problems.append("docs/writing-a-provider.md: verifier needs exactly one worked manifest")
            continue
        manifest = offers[0] if offers else {"tools": start["tools"]}
        try:
            check_run_description(message["body"]["next"], manifest, inputs, tools, start["platform"], named)
        except Refused as err:
            problems.append(f"docs/writing-a-provider.md: {capability} next ({request}) is refused ({err})")
    return problems


def provider_guide_controls(guide: str, messages, common: dict) -> list[str]:
    altered = deepcopy(messages.schema)
    store = altered["$defs"]["req_store_blob"]["oneOf"]
    copy_branch = deepcopy(store[0])
    copy_branch["properties"]["op"] = {"enum": ["fixture-copy"]}
    store.append(copy_branch)
    _, problems = check_provider_guide(guide, messages.evolve(schema=altered), common)
    if not any("no worked example for request store.blob (file, op=fixture-copy)" in error for error in problems):
        return ["the provider guide check failed to catch a schema branch with no matching example"]
    return []


def worked_amendment_baseline_problems(examples: list[dict]) -> list[str]:
    """The guide's standalone gate moves must start at the gate the provider returns."""
    problems = []
    for message in examples:
        if message.get("type") != "result" or message.get("capability") != "intent.index":
            continue
        body = message.get("body", {})
        gates = {(intent["name"], criterion["id"]): criterion["gate"]
                 for intent in body.get("intents", []) for criterion in intent.get("criteria", [])}
        for amendment in body.get("amendments", []):
            for change in amendment.get("changes", []):
                target = re.fullmatch(r"criteria/([^/]+)/gate", change["what"])
                if not target:
                    continue
                if gates.get((amendment["intent"], target[1])) != change["from"]:
                    problems.append(f"docs/writing-a-provider.md: amendment {amendment['name']} "
                                    "does not start at the returned baseline gate")
                if change["to"] not in ("hard", "soft", "deferred") or change["to"] == change["from"]:
                    problems.append(f"docs/writing-a-provider.md: amendment {amendment['name']} "
                                    "must move to a different supported gate")
    return problems


def amendment_example_problems(guide: list[dict], messages) -> list[str]:
    """Judge the recorded delta both directly and inside the worked provider result."""
    results = [message for message in guide if message["type"] == "result" and message["capability"] == "intent.index"]
    example = next((message for message in results if message["body"]["amendments"]), None)
    if example is None:
        return ["docs/writing-a-provider.md: no intent.index result with a worked amendment"]

    record = example["body"]["amendments"][0]
    amendment = messages.evolve(schema={"$ref": "project-amendment.schema.json"})
    problems = worked_amendment_baseline_problems(results)
    if not any(not message["body"]["amendments"] for message in results):
        problems.append("docs/writing-a-provider.md: no intent.index result with an empty amendment list")
    if not amendment.is_valid(record):
        problems.append("docs/writing-a-provider.md: worked amendment refused by the standalone project schema")

    no_reason = {key: value for key, value in record.items() if key != "reason"}
    for label, damaged in (("missing reason", no_reason), ("supplied separation", dict(record, separation="apart"))):
        changed = deepcopy(example)
        changed["body"]["amendments"][0] = damaged
        if amendment.is_valid(damaged) or messages.is_valid(changed):
            problems.append(f"project amendment with {label} was accepted")
    return problems


def definition_index_problems(messages=None, program: pathlib.Path | None = None) -> list[str]:
    """Exercise the actual model definition binding with independent file identities."""
    config = tomllib.loads((ROOT / "dodona.toml").read_text(encoding="utf-8"))
    binding = next((item for item in config["binding"] if item["name"] == "kernel-models.index"), {})
    paths = sorted({path for pattern in binding.get("match", []) for path in ROOT.glob(pattern) if path.is_file()})
    if binding.get("capabilities") != ["definition.index"] or not paths:
        return ["the model definition binding needs claimed files and the definition.index capability"]
    claimed = [{"path": path.relative_to(ROOT).as_posix(), "identity": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}
               for path in paths]
    # Send the two equal-content paths in reverse order to exercise the index order.
    copied = [claimed[0], dict(claimed[0], path="copies/model.tla")]
    requests = [{"type": "request", "id": name, "deadline_ms": 1000, "capability": "definition.index",
                 "body": {"binding": binding["name"], "files": files}}
                for name, files in (("claimed", claimed), ("copied", copied), ("duplicate", [claimed[0]] * 2))]
    hello = {"type": "hello", "protocol": ["0.2"], "echo": "file-index",
             "limits": {"max_line_bytes": 1048576, "deadline_ms": 1000}}
    sent = [hello, *requests, {"type": "shutdown"}]
    program = program or ROOT / "providers/tlc/definition_index.py"
    try:
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, program], cwd=directory,
                                    input="".join(json.dumps(message) + "\n" for message in sent),
                                    capture_output=True, text=True, timeout=15, check=True)
        received = [json.loads(line) for line in result.stdout.splitlines()]
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return [f"the file index provider did not complete: {error}"]
    if len(received) != 4 or not all(isinstance(message, dict) for message in received):
        return ["the file index provider did not answer hello and each request exactly once"]
    problems = []
    if messages is not None and not all(messages.is_valid(message) for message in sent + received):
        problems.append("the file index transcript does not fit messages.schema.json")
    manifest = received[0]
    metadata = manifest.get("manifest")
    if manifest.get("type") != "manifest" or manifest.get("echo") != "file-index" or not isinstance(metadata, dict) \
            or metadata.get("name") != binding.get("provider") \
            or metadata.get("tools") != [] or metadata.get("capabilities") != [{"capability": "definition.index", "determinism": "deterministic"}]:
        problems.append("the file index manifest must identify the configured provider and advertise indexing without tools")
    for expected, response in zip(requests[:2], received[1:3], strict=True):
        files = sorted(expected["body"]["files"], key=lambda file: file["path"])
        expected_index = [{"name": f["path"], "identity": f["identity"], "depends_on": [], "granularity": "file", "files": [f["path"]]}
                          for f in files]
        body = response.get("body")
        entries = body.get("definitions") if isinstance(body, dict) else None
        if response.get("type") != "result" or response.get("id") != expected["id"] or response.get("capability") != "definition.index":
            problems.append(f"file index {expected['id']}: missing a definition.index result")
        elif not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            problems.append(f"file index {expected['id']}: the result has no list of definitions")
        elif [value.get("name") for value in entries] != [file["path"] for file in files]:
            problems.append(f"file index {expected['id']}: the definitions differ from the claimed paths")
        elif [value.get("identity") for value in entries] != [file["identity"] for file in files]:
            problems.append(f"file index {expected['id']}: a definition changed its claimed content identity")
        elif entries != expected_index or body.get("rejected") != []:
            problems.append(f"file index {expected['id']}: the definition fields do not match the file fallback")
    duplicate = received[3]
    if duplicate.get("type") != "error" or duplicate.get("id") != "duplicate" or duplicate.get("code") != "invalid-request":
        problems.append("the file index provider did not reject a duplicated claimed path as invalid")
    return problems


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--evidence-ledger", type=pathlib.Path, metavar="PATH",
                     help="validate the evidence bodies in a complete native or retained ledger")
    args = cli.parse_args()
    try:
        import jsonschema
    except ImportError:
        print("the jsonschema package is not installed; nothing was checked")
        return 1
    problems = []
    schemas, registry = protocol_schemas()
    if args.evidence_ledger is not None:
        validators = {}
        for kind, name in (("native", "project-evidence.schema.json"), ("stage0", "stage0-evidence.schema.json")):
            schema = schemas[name]
            jsonschema.Draft202012Validator.check_schema(schema)
            validators[kind] = jsonschema.Draft202012Validator(schema, registry=registry)
        return check_evidence_ledger(args.evidence_ledger, validators)
    for name, schema in schemas.items():
        try:
            jsonschema.Draft202012Validator.check_schema(schema)
        except jsonschema.SchemaError as err:
            problems.append(f"{name}: not a valid schema: {err.message}")
    status = jsonschema.Draft202012Validator(schemas["status.schema.json"], registry=registry)
    problems.extend(status_policy_problems(status))
    problems.extend(status_absence_problems(status))
    problems.extend(status_strength_problems(status))
    problems.extend(status_reach_problems(status))
    native_status = jsonschema.Draft202012Validator(schemas["project-status.schema.json"], registry=registry)
    problems.extend(native_status_problems(native_status))
    messages = jsonschema.Draft202012Validator(schemas["messages.schema.json"], registry=registry)
    problems.extend(executor_recovery_problems(messages))
    problems.extend(definition_index_problems(messages))
    problems.extend(mapping_problems(messages))
    criterion_id = schemas["messages.schema.json"]["$id"] + "#/$defs/criterion"
    problems.extend(scoped_criterion_problems(jsonschema.Draft202012Validator({"$ref": criterion_id}, registry=registry)))
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    examples, guide_problems = check_provider_guide(guide, messages, schemas["common.schema.json"])
    problems.extend(guide_problems)
    problems.extend(provider_guide_controls(guide, messages, schemas["common.schema.json"]))
    lock_schema = jsonschema.Draft202012Validator(schemas["lock.schema.json"], registry=registry)
    problems.extend(check_lock_platform_fixtures(lock_schema))
    problems.extend(check_generated_staged_lock(lock_schema))
    policy = tomllib.loads((ROOT / "policy.toml").read_text(encoding="utf-8"))
    policy_schema = jsonschema.Draft202012Validator(schemas["policy.schema.json"], registry=registry)
    problems.extend(policy_floor_problems(policy_schema))
    for err in policy_schema.iter_errors(policy):
        problems.append(f"policy.toml: {err.message[:160]}")
    evidence = jsonschema.Draft202012Validator(schemas["evidence-record.schema.json"], registry=registry)
    problems.extend(evidence_strength_problems(evidence))
    native_evidence = jsonschema.Draft202012Validator(schemas["project-evidence.schema.json"], registry=registry)
    stage0_evidence = jsonschema.Draft202012Validator(schemas["stage0-evidence.schema.json"], registry=registry)
    problems.extend(native_evidence_problems(native_evidence, stage0_evidence))

    delivery_id = schemas["project-evidence.schema.json"]["$id"] + "#/$defs/delivery"
    delivery = jsonschema.Draft202012Validator({"$ref": delivery_id}, registry=registry)
    path = ROOT / "conformance/kernel/status/a_recorded_delivery_reaches_the_deadline_inclusively.json"
    case = json.loads(path.read_text(encoding="utf-8"))
    record, = (entry["body"] for step in case["steps"] if (entry := step["do"].get("append", {})).get("kind") == "delivery")
    if not delivery.is_valid(record):
        problems.append("the retained delivery example fails the delivery body schema")
    if delivery.is_valid(dict(record, delivered_at=True)):
        problems.append("the delivery body schema accepts a boolean second")

    intent_files = 0
    if INTENT_SCHEMA not in schemas:
        problems.append(f"{INTENT_SCHEMA}: missing schema")
    else:
        intent_schema = jsonschema.Draft202012Validator(schemas[INTENT_SCHEMA], registry=registry)
        intent_files, intent_problems = check_project_intents(intent_schema)
        problems.extend(intent_problems)
    for line in problems:
        print("PROBLEM", line)
    print(json.dumps({"schemas": len(schemas), "examples": examples, "intent_files": intent_files, "problems": len(problems)}))
    return 1 if problems else 0


def reach_problems(validator, body: dict) -> list[str]:
    """What a run keeps of how far a check looked, of a check without an answer (decision 0080), of what a result
    takes for granted (decision 0093), of how its runs were isolated (decision 0094) and of how each of them ended."""
    far = {"finished": True, "stated": {"depth": 12, "engine": "breadth-first"}}
    short = dict(far, finished=False)
    said = {field: body[field] for field in ("obligation", "preimage", "core_key", "platform", "writer")}
    said |= {"outcome": "error", "reason": "timed-out", "by": "host"}
    undecided = validator.evolve(schema={"$ref": validator.schema["$id"] + "#/$defs/undecided"})
    run = {"number": 1, "key": body["core_key"], "report": body["core_key"]}
    problems = []
    for label, judge, example, valid in (
        ("a pass that finished", validator, dict(body, reach=far), True),
        ("a pass that stopped early", validator, dict(body, reach=short), False),
        ("a failure that stopped early", validator, dict(body, verdict="failed", reach=short), True),
        ("a reach without its end", validator, dict(body, reach={"stated": {}}), False),
        ("a reach that states a list", validator, dict(body, reach=dict(far, stated={"depth": [12]})), False),
        ("a reach that states a boolean", validator, dict(body, reach=dict(far, stated={"complete": True})), False),
        ("a pass that takes something for granted", validator, dict(body, trusted_base=["an axiom"]), True),
        ("a failure that takes nothing for granted", validator, dict(body, verdict="failed", trusted_base=[]), True),
        ("a pass that takes one text for granted", validator, dict(body, trusted_base="an axiom"), False),
        ("a pass that takes an empty text for granted", validator, dict(body, trusted_base=[""]), False),
        ("a pass that takes a number for granted", validator, dict(body, trusted_base=["an axiom", 1]), False),
        ("a failure whose runs were kept apart as well as possible", validator, dict(body, verdict="failed", isolation="best-effort"), True),
        ("a pass with another word for its isolation", validator, dict(body, isolation="strict"), False),
        ("a run without its exit status", validator, dict(body, runs=[run]), True),
        ("a run with its exit status", validator, dict(body, runs=[dict(run, exit_status=1)]), True),
        ("a run whose exit status is a text", validator, dict(body, runs=[dict(run, exit_status="1")]), False),
        ("an undecided check", undecided, said, True),
        ("an undecided check the provider explains", undecided, dict(said, reason="too-many-states", by="provider"), True),
        ("an undecided check with a verdict", undecided, dict(said, verdict="passed"), False),
        ("an undecided check that passed", undecided, dict(said, outcome="passed"), False),
        ("an undecided check with prose for a reason", undecided, dict(said, reason="The tool broke."), False),
        ("an undecided check with a line break in its reason", undecided, dict(said, reason="timed-out\n"), False),
        ("an undecided check explained by nobody known", undecided, dict(said, by="executor"), False),
    ):
        if judge.is_valid(example) != valid:
            problems.append(f"native evidence: {label} is {'refused' if valid else 'accepted'} by project-evidence.schema.json")
    return problems


def native_evidence_problems(validator, stage0) -> list[str]:
    """Distinguish native evidence from the two retained Stage-0 shapes."""
    digest = "sha256:" + "0" * 64
    body = {
        "obligation": "check-one", "core_key": digest, "platform": "linux/x86_64",
        "writer": "fixture", "verdict": "passed", "level": "bounded",
        "strength": {"class": "fixture", "rank": "bounded", "note": "provider annotation"},
        "preimage": {"obligation": digest, "kind": "check",
                     "inputs": {"specified_by": [], "targets": [], "closure": [], "config": digest,
                                "expect": "holds", "tools": []},
                     "provider": {"name": "fixture-checks", "version": "1", "protocol": "0.2"}},
    }
    problems = []
    for verdict in ("passed", "failed"):
        if not validator.is_valid(dict(body, verdict=verdict)):
            problems.append(f"native evidence {verdict}: rejected by project-evidence.schema.json")
    bare = body["preimage"]["inputs"]
    for kind, known in (("check", True), ("specification", True), ("conformance", True), ("build", True), ("model", False)):  # decision 0099
        said = right_lists(kind, bare, digest)
        if validator.is_valid(dict(body, preimage=dict(body["preimage"], kind=kind, inputs=said))) != known:
            problems.append(f"native evidence of the kind `{kind}`: {'refused' if known else 'accepted'} by project-evidence.schema.json")
        for label, wrong in wrong_lists(kind, said, digest):
            if validator.is_valid(dict(body, preimage=dict(body["preimage"], kind=kind, inputs=wrong))):
                problems.append(f"native evidence of the kind `{kind}` {label}: accepted by project-evidence.schema.json")
    lists = {name: digest for name in ("specified_by", "targets", "closure")}  # one digest for each list (decision 0086)
    digests = dict(body, preimage=dict(body["preimage"], inputs=dict(body["preimage"]["inputs"], **lists)))
    if not validator.is_valid(digests):
        problems.append("native evidence with one digest for each list: rejected by project-evidence.schema.json")
    for name in lists:
        for label, wrong in (("a cut digest", digest[:-1]), ("null", None), ("a list that holds a number", [1])):
            inputs = dict(digests["preimage"]["inputs"], **{name: wrong})
            if validator.is_valid(dict(digests, preimage=dict(digests["preimage"], inputs=inputs))):
                problems.append(f"native evidence whose {name} is {label}: accepted by project-evidence.schema.json")
    no_strength = dict(body)
    del no_strength["strength"]
    for label, invalid, rule, path in (
        ("missing strength", no_strength, "required", []),
        ("malformed core identity", dict(body, core_key="invalid"), "pattern", ["core_key"]),
        ("nonterminal verdict", dict(body, verdict="unavailable"), "enum", ["verdict"]),
    ):
        errors = list(validator.iter_errors(invalid))
        if len(errors) != 1 or (errors[0].validator, list(errors[0].absolute_path)) != (rule, path):
            problems.append(f"native evidence {label}: expected rejection at {'.'.join(path) or 'the root'}")
    problems.extend(reach_problems(validator, body))
    older = dict(body, executor="fixture-executor", summary={"states": 3}, unpinned_tools=[])
    measured = dict(older, tools_measured={"java": {"digest": "0" * 64, "version": "25.0.1"},
                                          "tla2tools": {"digest": "1" * 64, "version": None}})
    worded = dict(measured, reach={"finished": True, "stated": {"depth": 12}}, trusted_base=["the clock is right"])
    for label, retained in (("without measurements", older), ("with measurements", measured), ("that says how far it looked and what it takes for granted", worded)):
        if not stage0.is_valid(retained) or validator.is_valid(retained):
            problems.append(f"stage-0 evidence {label}: must pass only the stage-0 schema")
    missing_executor = dict(measured)
    del missing_executor["executor"]
    invalid_stage0 = (
        ("native body with no helper fields", body, "required", []),
        ("missing executor", missing_executor, "required", []),
        ("unexpected field", dict(measured, unsupported_field={}), "additionalProperties", []),
        ("nonterminal result", dict(older, verdict="unavailable"), "enum", ["verdict"]),
        ("wrong measured digest", dict(older, tools_measured={"java": {"digest": "z" * 64, "version": "25.0.1"}}),
         "pattern", ["tools_measured", "java", "digest"]),
        ("trailing line break in measured digest",
         dict(older, tools_measured={"java": {"digest": "0" * 64 + "\n", "version": "25.0.1"}}),
         "maxLength", ["tools_measured", "java", "digest"]),
        ("absent measured version", dict(older, tools_measured={"java": {"digest": "0" * 64}}),
         "required", ["tools_measured", "java"]),
    )
    for label, invalid, rule, path in invalid_stage0:
        if not any((error.validator, list(error.absolute_path)) == (rule, path) for error in stage0.iter_errors(invalid)):
            problems.append(f"stage-0 evidence {label}: expected rejection at {'.'.join(path) or 'the root'}")
    return problems


def native_status_problems(validator) -> list[str]:
    """Native status keeps both its policy source and unresolved project doubts visible."""
    report = {
        "judged": {"kind": "status", "name": "this-project", "self": {"writer": "fixture", "platform": "linux/x86_64"},
                   "policy": {}, "obligations": {}, "intents": {}, "steps": [{"do": {}}]},
        "report": {"obligations": {}, "intents": {}, "project": {"status": "nothing-required"}, "rejected": 0},
        "coverage": {"intents": {}, "thinnest": {}},
        "policy_source": "fixture policy", "ledger": {"entries": 0, "torn": False},
        "not_served": [], "not_checkable": [], "not_checkable_why": [], "not_matched": [], "not_given": [], "trusted_base": [],
        "policy_not_applied": [],
        "project_doubts": [], "project_status": "nothing-required",
    }
    problems = []
    for label, valid in (("empty native status", report), ("native refusal", {"refused": "bad-input", "detail": ""})):
        if not validator.is_valid(valid):
            problems.append(f"{label}: rejected by project-status.schema.json")

    intent = {
        "status": "draft", "baseline": "sha256:" + "a" * 64,
        "gates": {"hard": 1, "soft": 0, "deferred": 0, "deferred_open": 0},
        "score": {"met": 0, "of": 1}, "shown": {"level": "none", "weakest_criterion": "1"},
        "exceptions": {"counted": 0, "below_floor": 1, "records": [
            {"ticket": "fixture-grant", "target": None, "actor": "worker", "separation": "self", "counted": False}
        ]},
        "separation": {"weakest": "self", "act": "confirm-baseline", "apart_or_better": 0, "of": 1,
                       "independence_verified": False},
    }
    shown = validator.evolve(schema={"$ref": validator.schema["$id"] + "#/$defs/obligation"})
    why = {"status": "unknown", "reason": "error", "undecided": {"reason": "timed-out", "by": "host"}}
    none = {"items": [], "stated": False}
    kept = {"trusted_base": none, "isolation": "none"}
    passed, conflict = dict(kept, status="passed", reach="not-stated", strength=[]), dict(kept, status="conflict")
    failed = dict(kept, status="failed", reach="not-stated")
    proof, test = {"class": "proof", "rank": "exhaustive"}, {"class": "test", "rank": "sampled"}
    for label, example, valid in (
        ("an undecided check", why, True), ("an unavailable check", dict(why, reason="unavailable"), True),
        ("an undecided check that does not say why", {"status": "unknown", "reason": "error"}, False),
        ("a check never run with a reason", dict(why, reason="never-run"), False),
        ("a pass that does not say how far it looked", dict(kept, status="passed", strength=[]), False),
        ("a pass that says it does not know", passed, True),
        ("a failure with its reach", dict(failed, reach={"finished": False, "stated": {"cases": 17}}), True),
        ("a pass with another word for its reach", dict(passed, reach="finished"), False),
        ("a conflict with a reach", dict(conflict, reach="not-stated"), False),
        ("a pass that does not say what it takes for granted", {"status": "passed", "reach": "not-stated", "strength": [], "isolation": "none"}, False),
        ("a conflict that takes something for granted", dict(conflict, trusted_base={"items": ["an axiom"], "stated": True}), True),
        ("a conflict that does not say what it takes for granted", {"status": "conflict", "isolation": "none"}, False),
        ("a conflict that takes an empty text for granted", dict(conflict, trusted_base={"items": [""], "stated": True}), False),
        ("a conflict that takes one text for granted twice", dict(conflict, trusted_base={"items": ["a", "a"], "stated": True}), False),
        ("a conflict whose results may lack a list", dict(conflict, trusted_base={"items": []}), False),
        ("an undecided check that takes nothing for granted", dict(why, trusted_base=none), False),
        ("a pass whose runs were kept apart", dict(passed, isolation="enforced"), True),
        ("a pass with another word for its isolation", dict(passed, isolation="strict"), False),
        ("a pass that does not say how its runs were isolated", {"status": "passed", "reach": "not-stated", "strength": [], "trusted_base": none}, False),
        ("a conflict that does not say how its runs were isolated", {"status": "conflict", "trusted_base": none}, False),
        ("an undecided check that says how its runs were isolated", dict(why, isolation="none"), False),
        # Only a pass has a strength, and it always has the list (decision 0097).
        ("a pass with the strengths of two results", dict(passed, strength=[proof, test]), True),
        ("a pass that does not say how strong it is", dict(kept, status="passed", reach="not-stated"), False),
        ("a pass with one strength twice", dict(passed, strength=[test, dict(test)]), False),
        ("a pass with one strength and no list", dict(passed, strength=test), False),
        ("a pass with another word for its rank", dict(passed, strength=[dict(test, rank="tested")]), False),
        ("a pass with a strength that has no class", dict(passed, strength=[{"rank": "sampled"}]), False),
        ("a pass with a strength that says more", dict(passed, strength=[dict(test, note="nightly")]), False),
        ("a failure with a strength", dict(failed, strength=[test]), False), ("a failure without one", failed, True),
        ("a conflict with a strength", dict(conflict, strength=[]), False), ("an undecided check with a strength", dict(why, strength=[]), False),
    ):
        if shown.is_valid(example) != valid:
            problems.append(f"native status: {label} is {'refused' if valid else 'accepted'} by project-status.schema.json")
    providers = validator.evolve(schema={"$ref": validator.schema["$id"] + "#/$defs/output/properties/trusted_base"})
    one = {"binding": "b", "provider": "p", "items": ["the machine"]}
    for label, example, valid in (  # what each provider takes for granted in all its results (decision 0093)
        ("two providers with their lists", [one, dict(one, binding="c", items=[])], True), ("one provider twice", [one, one], False),
        ("a list without its provider", [{"binding": "b", "items": []}], False), ("a provider without a list", [{"binding": "b", "provider": "p"}], False),
        ("a provider with an empty text", [dict(one, items=[""])], False), ("a provider with one text twice", [dict(one, items=["a", "a"])], False),
    ):
        if providers.is_valid(example) != valid:
            problems.append(f"native status: {label} is {'refused' if valid else 'accepted'} by project-status.schema.json")
    intent_status = validator.evolve(schema={"$ref": validator.schema["$id"] + "#/$defs/intent"})
    if not intent_status.is_valid(intent):
        problems.append("native status schema refuses a complete intent headline")
    for name, levels, valid in (
        ("observed criteria", {"1": "observed", "2": "none"}, True),
        ("an invented criterion level", {"1": "unknown"}, False),
    ):
        if intent_status.is_valid(dict(intent, criterion_levels=levels)) != valid:
            problems.append(f"native status schema disagrees on {name}")
    for name, reached, valid in (  # what each check reaches for its criterion (decision 0100)
        ("a criterion with a check and one without", {"1": {"unit": "bounded"}, "2": {}}, True), ("no criterion that a check could give a level", {}, True),
        ("a check with an invented level", {"1": {"unit": "unknown"}}, False), ("checks without their levels", {"1": ["unit"]}, False),
        ("a level without its check", {"1": "bounded"}, False), ("checks without their criteria", [{"unit": "bounded"}], False),
    ):
        if intent_status.is_valid(dict(intent, check_levels=reached)) != valid:
            problems.append(f"native status: {name} is {'refused' if valid else 'accepted'} by project-status.schema.json")
    held = {"level": "sampled", "asked": "bounded", "checks": {"unit": "sampled"}, "capped_by": ["varying"]}
    for name, below, valid in (  # what keeps a criterion below the level that policy asks for (decision 0097)
        ("a criterion below its minimum", {"1": held}, True), ("no criterion below its minimum", {}, False),
        ("a criterion that only a check keeps there", {"1": dict(held, capped_by=[])}, True), ("a criterion that only a rule keeps there", {"1": dict(held, checks={})}, True),
        ("a criterion that nothing keeps there", {"1": dict(held, checks={}, capped_by=[])}, False),
        ("a criterion below nothing", {"1": {field: value for field, value in held.items() if field != "asked"}}, False),
        ("a criterion below a rank", {"1": dict(held, asked="exhaustive")}, False), ("a check without its level", {"1": dict(held, checks=["unit"])}, False),
        ("another word for a rule", {"1": dict(held, capped_by=["too-weak"])}, False), ("a rule named twice", {"1": dict(held, capped_by=["varying", "varying"])}, False),
        ("a field that nobody knows", {"1": dict(held, why="the test is a test")}, False),
    ):
        if intent_status.is_valid(dict(intent, below_minimum=below)) != valid:
            problems.append(f"native status: {name} is {'refused' if valid else 'accepted'} by project-status.schema.json")
    for section, field in (("exceptions", "records"), ("separation", "independence_verified")):
        missing = deepcopy(intent)
        del missing[section][field]
        if intent_status.is_valid(missing):
            problems.append(f"native status schema accepts a headline missing {section}.{field}")

    compared = validator.evolve(schema={"$ref": validator.schema["$id"] + "#/$defs/output/properties/policy_comparison"})
    here, there, change = ("sha256:" + digit * 64 for digit in "abc")
    same = {"judged_identity": here, "reference_identity": here, "comparison": "same"}
    changed = {"judged_identity": here, "reference_identity": there, "comparison": "differs"}
    alone = {"judged_identity": here, "reference_identity": None, "comparison": "unavailable"}
    for label, example, valid in (  # what an approval has to name is there exactly when the policies differ (decision 0084)
        ("the same policy", same, True), ("another policy with its change", dict(changed, change_identity=change), True),
        ("no reference policy", alone, True), ("another policy without its change", changed, False),
        ("the same policy with a change", dict(same, change_identity=change), False),
        ("no reference policy with a change", dict(alone, change_identity=change), False),
        ("a change that is no identity", dict(changed, change_identity="another policy"), False),
        ("another policy without a reference", dict(changed, reference_identity=None, change_identity=change), False),
        ("no reference policy with its identity", dict(alone, reference_identity=there), False),
    ):
        if compared.is_valid(example) != valid:
            problems.append(f"native status: {label} is {'refused' if valid else 'accepted'} by project-status.schema.json")

    output = validator.evolve(schema={"$ref": validator.schema["$id"] + "#/$defs/output"})
    no_policy = dict(report)
    del no_policy["policy_source"]
    negative_entries = dict(report, ledger={"entries": -1, "torn": False})
    pass_with_doubt = dict(report, project_status="passed", project_doubts=["a ledger ends in an entry cut short"])
    for label, invalid, rule, path in (
        ("missing policy source", no_policy, "required", []),
        ("negative ledger count", negative_entries, "minimum", ["ledger", "entries"]),
        ("pass despite a project doubt", pass_with_doubt, "enum", ["project_status"]),
    ):
        errors = list(output.iter_errors(invalid))
        if len(errors) != 1 or (errors[0].validator, list(errors[0].absolute_path)) != (rule, path):
            problems.append(f"native status {label}: expected rejection at {'.'.join(path) or 'the root'}")
    return problems


def status_absence_problems(validator) -> list[str]:
    """No evidence link or act has to be invented to report a supported state."""
    confirmed_empty = {
        "name": "empty", "status": "unguarded",
        "gates": {"hard": 0, "soft": 0, "deferred": 0, "deferred_open": 0},
        "shown": {"level": "none", "weakest_link": None},
        "agreed": {"criteria_confirmed_by": "owner", "checks_matched_by": []},
        "separation": {"weakest": {"level": "self", "source": "declared"},
                       "act": "confirm-baseline", "acts_apart_or_better": 0, "acts_total": 1},
        "exceptions": 0, "score": {"numerator": 0, "denominator": 0},
    }
    draft = dict(confirmed_empty, name="draft", status="draft",
                 agreed={"criteria_confirmed_by": None, "checks_matched_by": []},
                 shown={"level": "none", "weakest_link": "specification-code"},
                 separation={"weakest": {"level": "self", "source": None},
                             "acts_apart_or_better": 0, "acts_total": 1})

    def errors(intent: dict) -> list:
        report = {"status": "0.2", "policy": {"reference": "same"}, "project": {"status": "unknown"},
                  "platforms": [{"os": "linux", "arch": "x86_64"}], "intents": [intent],
                  "obligations": [], "errors": []}
        return list(validator.iter_errors(report))

    problems = []
    for label, intent in (("empty intent without a weakest link", confirmed_empty), ("draft without an act", draft)):
        found = errors(intent)
        if found:
            problems.append(f"status {label}: {found[0].message}")

    sampled = deepcopy(confirmed_empty)
    sampled["shown"]["level"] = "sampled"
    recorded = deepcopy(draft)
    recorded["separation"]["act"] = "confirm-baseline"
    stronger = deepcopy(draft)
    stronger["separation"]["weakest"]["level"] = "apart"
    for label, intent, field in (
        ("sampled assurance without a weakest link", sampled, ["shown", "weakest_link"]),
        ("recorded act without a fact source", recorded, ["separation", "weakest", "source"]),
        ("strong separation without a fact source", stronger, ["separation", "weakest", "source"]),
    ):
        found = errors(intent)
        if len(found) != 1 or list(found[0].absolute_path) != ["intents", 0, *field]:
            problems.append(f"status {label}: expected rejection for {'.'.join(field)}")
    return problems


def status_policy_problems(validator) -> list[str]:
    """A project pass names its policy. A project with no policy can report nothing required."""
    platform = {"os": "linux", "arch": "x86_64"}
    passing = {
        "status": "0.2", "policy": {"reference": "same", "identity": "sha256:" + "0" * 64},
        "project": {"status": "passed"}, "platforms": [platform], "intents": [], "errors": [],
        "obligations": [{"binding": "widths", "name": "width/docs/intro.txt", "platform": platform,
                         "status": "passed", "strength": [{"class": "fixture", "rank": "sampled"}],
                         "non_vacuous": "none-planted", "isolation": "none", "trusted_base": {"items": [], "stated": False}}],
    }
    missing_identity = dict(passing, policy={"reference": "same"})
    no_policy = dict(passing, policy={"reference": "unavailable"},
                     project={"status": "nothing-required"}, obligations=[])
    problems = []
    for label, report in (("passed with a policy identity", passing), ("nothing-required without a policy", no_policy)):
        errors = list(validator.iter_errors(report))
        if errors:
            problems.append(f"status {label}: {errors[0].message}")
    errors = list(validator.iter_errors(missing_identity))
    if not errors:
        problems.append("status passed without a policy identity: accepted")
    elif not (len(errors) == 1 and errors[0].validator == "required" and list(errors[0].absolute_path) == ["policy"]
              and errors[0].validator_value == ["identity"]):
        problems.append(f"status passed without a policy identity: rejected for the wrong reason ({errors[0].message})")
    return problems


def status_strength_problems(validator) -> list[str]:
    """A status may not lend a build a strength (decision 0050, row 3), and leaving the kind out excuses no check from one. What
    hasn't passed has none (decision 0097)."""
    platform = {"os": "linux", "arch": "x86_64"}
    strength = [{"class": "fixture", "rank": "sampled"}]
    decided = {"binding": "widths", "name": "one", "platform": platform, "status": "passed",
               "non_vacuous": "none-planted", "isolation": "none", "trusted_base": {"items": [], "stated": False}}
    undecided = {"binding": "widths", "name": "one", "platform": platform, "status": "unknown", "reason": "never-run"}

    def errors(obligation: dict) -> list:
        report = {"status": "0.2", "policy": {"reference": "same"}, "project": {"status": "unknown"},
                  "platforms": [platform], "intents": [], "obligations": [obligation], "errors": []}
        return list(validator.iter_errors(report))

    problems = []
    for kind, without, with_one in ((None, False, True), ("check", False, True), ("specification", False, True), ("conformance", False, True),
                                    ("build", True, False), ("reproducibility", True, True)):
        named = {} if kind is None else {"kind": kind}
        label = "of no stated kind" if kind is None else f"of kind {kind}"
        for status in ("passed", "failed"):
            bare = dict(decided, **named, status=status)
            for wrong, obligation, valid in (("without strength", bare, without or status == "failed"),
                                             ("with strength", dict(bare, strength=strength), with_one and status == "passed")):
                found = errors(obligation)
                if valid and found:
                    problems.append(f"status {status} obligation {label} {wrong}: refused ({found[0].message[:120]})")
                elif not valid and not found:
                    problems.append(f"status {status} obligation {label} {wrong}: accepted")
                elif not valid and (len(found) != 1 or list(found[0].absolute_path) != ["obligations", 0]
                                    or found[0].validator not in ("required", "not")):
                    problems.append(f"status {status} obligation {label} {wrong}: refused for the wrong reason ({found[0].message[:120]})")
        for field in ("non_vacuous", "isolation", "trusted_base"):
            missing = dict(decided, **named, **({} if kind == "build" else {"strength": strength}))
            del missing[field]
            if not errors(missing):
                problems.append(f"status obligation {label} without {field}: accepted")
        if errors(dict(undecided, **named)):
            problems.append(f"status undecided obligation {label}: refused")
    if not errors(dict(decided, kind="compile")):
        problems.append("status obligation of an unknown kind: accepted")
    return problems


def status_reach_problems(validator) -> list[str]:
    """A status may say why a check has no answer, and how far a result looked, each only where it means something
    (decision 0080)."""
    shown = validator.evolve(schema={"$ref": validator.schema["$id"] + "#/$defs/obligation_status"})
    named = {"binding": "widths", "name": "one", "platform": {"os": "linux", "arch": "x86_64"}}
    why = {"reason": "timed-out", "by": "host"}
    unknown = dict(named, status="unknown", reason="error", undecided=why)
    decided = dict(named, status="passed", strength=[{"class": "fixture", "rank": "sampled"}], non_vacuous="none-planted",
                   isolation="none", trusted_base={"items": [], "stated": False}, reach={"finished": True, "stated": {"cases": 17}})
    problems = []
    for label, example, valid in (
        ("an undecided check", unknown, True), ("an unavailable check", dict(unknown, reason="unavailable"), True),
        ("an undecided check explained by nobody known", dict(unknown, undecided=dict(why, by="executor")), False),
        ("an undecided check with prose for a reason", dict(unknown, undecided=dict(why, reason="It broke.")), False),
        ("a check never run with a reason", dict(unknown, reason="never-run"), False),
        ("a check a provider cannot serve with a second reason", dict(unknown, reason="unsupported"), False),
        ("a pass with a reason for having no answer", dict(decided, undecided=why), False),
        ("a pass with its reach", decided, True), ("a pass that says it does not know", dict(decided, reach="not-stated"), True),
        ("a pass with another word for its reach", dict(decided, reach="finished"), False),
        ("a failure that stopped early", {**{field: value for field, value in decided.items() if field != "strength"}, "status": "failed", "reach": {"finished": False, "stated": {}}}, True),
        ("an undecided check with a reach", dict(unknown, reach="not-stated"), False),
        ("a conflict with a reach", dict(decided, status="conflict"), False),
    ):
        if shown.is_valid(example) != valid:
            problems.append(f"status: {label} is {'refused' if valid else 'accepted'} by status.schema.json")
    return problems


def policy_floor_problems(validator) -> list[str]:
    """The schema says how a floor below 1 is read (decision 0050, row 8). The kit's cases judge that it is."""
    problems = []
    for floor, valid in ((0, True), (1, True), (-1, False)):
        if validator.is_valid({"policy": "0.2", "reference": "main", "gates": {"min_hard": floor}}) != valid:
            problems.append(f"policy min_hard {floor}: {'refused' if valid else 'accepted'} by policy.schema.json")
    stated = validator.schema["properties"]["gates"]["properties"]["min_hard"].get("description", "")
    if "A value below 1 is read as 1" not in stated:
        problems.append("policy.schema.json: min_hard does not say that a value below 1 is read as 1")
    return problems


if __name__ == "__main__":
    sys.exit(main())
