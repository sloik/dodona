"""Read the protected model ledger and freshly sampled intent evidence together.

    python .github/site/intent_trace_status.py --artifacts DIR --model DIR --kernel FILE --producers FILE --output DIR
"""

from __future__ import annotations

import argparse
import calendar
import copy
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import time

from jsonschema import SchemaError
import tempfile
import tomllib

import claim_coverage_status
import guide_status
import intent_schema_status
import mutation_status
import output_trial_status
import replay_status
import self_grant_status
import self_status
import vector_status
from model_request import LEDGER, ROOT, SELF_LEDGER, SELF_STATUS, git, policy_at, policy_source, request
from model_results import require_policy_report, require_trace_model_criterion
from mutation_status import (answer, artifact_bytes, checkout_file, identity as raw_identity, linked, planted_defects,
                             prefix_sidecars, record_sampled_project, require_caught, write)
from policy_input import NotValid
from reconcile_trace import check_producers_record
from status import levels_told
from trace_counts import all_model_cases_once, counts_exactly
import canonical
import host
import run_status_cases

INTENT = "0006"
# Decision 0062: the protected trace states its clock, the second its reconciler run started as GitHub reports it.
CLOCK = "DODONA_TRACE_STARTED_AT"
CLOCK_FORM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
MAX_EXACT_SECOND = 2**53 - 1
CHECKS = {**self_grant_status.OBLIGATIONS, **intent_schema_status.OBLIGATIONS}
SAMPLES_PROJECT = "trace-samples.toml"
SAMPLES_MANIFEST = "evidence/trace-samples.json"
SAMPLES_NAME = "dodona-intent-trace-samples"
CLAIM_ROOT = "out/claim-coverage"
CLAIM_PROJECT = "trace-claim-coverage.toml"
CLAIM_LEDGER = "out/claim-coverage.ledger"
CLAIM_TRANSCRIPT = "out/claim-coverage-trace.json"
CLAIM_SOURCE = f"{CLAIM_ROOT}/{claim_coverage_status.SOURCE}"
CLAIM_CHECKS = {criterion: f"{CLAIM_ROOT}/{name}" for criterion, name in claim_coverage_status.OBLIGATIONS.items()}
CLAIM_CHECK = CLAIM_CHECKS["1"]
CLAIM_DEFECTS = CLAIM_CHECKS["2"]
CLAIM_RUNS = CLAIM_CHECKS["3"]
PLANTED_CASES = ("*/mutant_*", "*/unreach_*", "planner/file_costs_reruns", "executor-boundary/assumption_*")
RUN_CASES = ("*/design*", "*/reach_*", "kernel/assumption_*", "ledger/assumption_*", "executor-boundary/restart_design",
             "intent/floor_blocks_weak_grantor")
GUIDE_PROJECT = "trace-provider-guide.toml"
GUIDE_ROOT = "out/provider-guide"
GUIDE_LEDGER = "out/provider-guide.ledger"
GUIDE_TRANSCRIPT = "out/provider-guide-trace.json"
GUIDE_SOURCE = f"{GUIDE_ROOT}/{guide_status.SOURCE}"
GUIDE_VALIDATION = f"{GUIDE_ROOT}/{guide_status.VALIDATION}"
GUIDE_CHECKS = {criterion: f"{GUIDE_ROOT}/{name}" for criterion, name in guide_status.OBLIGATIONS.items()}
VECTOR_PROJECT = "trace-platform-vectors.toml"
VECTOR_ROOT = "out/platform-vectors"
VECTOR_LEDGER = "out/platform-vectors.ledger"
VECTOR_TRANSCRIPT = "out/platform-vectors-trace.json"
VECTOR_SOURCE = f"{VECTOR_ROOT}/{vector_status.SOURCE}"
VECTOR_CHECKS = {criterion: f"{VECTOR_ROOT}/{name}" for criterion, name in vector_status.OBLIGATIONS.items()}
MUTATION_PROJECT = "trace-mutation-evidence.toml"
MUTATION_ROOT = "out/mutation-evidence"
MUTATION_LEDGER = "out/mutation-evidence.ledger"
MUTATION_TRANSCRIPT = "out/mutation-evidence-trace.json"
MUTATION_SOURCE = f"{MUTATION_ROOT}/{mutation_status.SOURCE}"
MUTATION_CHECKS = {criterion: f"{MUTATION_ROOT}/{name}" for criterion, name in mutation_status.OBLIGATIONS.items()}
TRIAL_PROJECT = "trace-output-trial.toml"
TRIAL_ROOT = "out/output-trial"
TRIAL_LEDGER = "out/output-trial.ledger"
TRIAL_TRANSCRIPT = "out/output-trial-trace.json"
TRIAL_SOURCE = f"{TRIAL_ROOT}/{output_trial_status.SOURCE}"
TRIAL_CHECKS = {criterion: f"{TRIAL_ROOT}/{name}" for criterion, name in output_trial_status.OBLIGATIONS.items()}
REPLAYS_PROJECT = "trace-replays.toml"
REPLAYS_LEDGER = "out/replays.ledger"
REPLAYS_TRANSCRIPT = "out/replays-trace.json"
EXECUTOR_CODE = (".github/site/local_executor.py", ".github/site/local-executor.json")
CAPABILITIES = ["obligation.enumerate", "obligation.check"]


def node_matches(root: Path, name: str) -> list[str]:
    project = tomllib.loads((root / "dodona.toml").read_text(encoding="utf-8"))
    binding, = [item for item in project["binding"] if item["name"] == name]
    if (binding["provider"], binding["capabilities"]) != ("dodona.node-test", CAPABILITIES):
        raise ValueError(f"{name} must enumerate and check only Node samples")
    return binding["match"]


def seal_executor(root: Path, commit: str, manifest: str, observation: str) -> str:
    source = json.loads((root / manifest).read_bytes())
    executors = {name: checkout_file(commit, name) for name in EXECUTOR_CODE}
    if any((ROOT / name).read_bytes() != exact for name, exact in executors.items()):
        raise ValueError("the local executor differs from the protected checkout")
    source["executor"] = {name: raw_identity(raw) for name, raw in executors.items()}
    encoded = json.dumps(source, sort_keys=True).encode()
    report = json.loads((root / observation).read_bytes())
    report["source"] = raw_identity(encoded)
    write(root / manifest, encoded)
    write(root / observation, json.dumps(report).encode())
    return report["source"]


def stage_samples(root: Path, commit: str, artifacts: Path, kernel: Path) -> tuple[str, dict]:
    schema = intent_schema_status.stage_project(commit, root)
    if schema["site"]["platform"] != host.PLATFORM:
        raise ValueError("the trace samples must run on the protected model evidence platform")
    schema_matches = node_matches(root, "intent-schema")
    schema_source = seal_executor(root, commit, intent_schema_status.SOURCE, intent_schema_status.VALIDATION)

    grants = self_grant_status.stage_project(commit, artifacts, root, kernel)
    grant_matches = node_matches(root, "self-grant-evidence")
    grant_source = seal_executor(root, commit, self_grant_status.SOURCE, self_grant_status.OBSERVATION)

    if grants["site"]["platform"] != host.PLATFORM:
        raise ValueError("both trace samples must run on the protected model evidence platform")
    write(root / SAMPLES_MANIFEST,
          json.dumps({"commit": commit, "schema": schema_source, "self_grant": grant_source}).encode())
    # The transcript identifies starts by session-local ID. Both checks need one session.
    matches = list(dict.fromkeys(schema_matches + grant_matches))
    binding = ('\n[[binding]]\nname = "intent-trace-samples"\nprovider = "dodona.node-test"\n'
               f'capabilities = {json.dumps(CAPABILITIES)}\nmatch = {json.dumps(matches)}\n')
    return binding, schema["site"]


def stage_claim_coverage(root: Path, commit: str) -> str:
    paths = claim_coverage_status.stage_inputs(commit, root / CLAIM_ROOT)
    prefix_sidecars(root, CLAIM_ROOT, claim_coverage_status.OBLIGATIONS)
    matches = [f"{CLAIM_ROOT}/{path}" for path in sorted(paths)]
    return ('\n[[binding]]\nname = "claim-coverage"\nprovider = "dodona.node-test"\n'
            f'capabilities = {json.dumps(CAPABILITIES)}\nmatch = {json.dumps(matches)}\n')


def stage_output_trial(root: Path, commit: str) -> str:
    paths = output_trial_status.stage_inputs(commit, root / TRIAL_ROOT)
    prefix_sidecars(root, TRIAL_ROOT, output_trial_status.OBLIGATIONS)
    matches = [f"{TRIAL_ROOT}/{path}" for path in sorted(paths)]
    return ('\n[[binding]]\nname = "output-trial"\nprovider = "dodona.node-test"\n'
            f'capabilities = {json.dumps(CAPABILITIES)}\nmatch = {json.dumps(matches)}\n')


def require_output_trial(reference: dict, status: dict, source: bytes, commit: str, *,
                         files: dict[str, str], defects: dict[str, list[str]]) -> None:
    """Intent 0001 criterion 3, a soft gate, counts the fresh output trial sample and nothing else."""
    if json.loads(source)["commit"] != commit:
        raise ValueError("the output trial manifest belongs to a different revision")
    files = {**files, TRIAL_SOURCE: raw_identity(source)}
    criteria = status["judged"]["intents"]["0001"]["criteria"]
    levels = status["report"]["intents"]["0001"]["criterion_levels"]
    for criterion, name in TRIAL_CHECKS.items():
        expected = reference["judged"]["obligations"].get(name, {})
        actual = status["judged"]["obligations"].get(name, {})
        if (not expected or actual.get("preimage") != expected.get("preimage")
                or not reads_exactly(actual["preimage"], "output trial", name, files)
                or status["report"]["obligations"].get(name, {}).get("status") != "passed"
                or levels.get(criterion) != "sampled" or criteria[criterion]["gate"] != "soft"
                or sorted(criteria[criterion]["checked_by"]) != linked(name, defects)):
            raise ValueError("the combined trace did not reuse the exact output trial sample for intent 0001")
    require_reused_defects(reference, status, TRIAL_CHECKS, defects, "output trial sample")


def stage_provider_guide(root: Path, commit: str) -> str:
    guide_status.stage_inputs(commit, root / GUIDE_ROOT)
    prefix_sidecars(root, GUIDE_ROOT, guide_status.OBLIGATIONS)
    seal_executor(root, commit, GUIDE_SOURCE, GUIDE_VALIDATION)
    matches = [f"{GUIDE_ROOT}/{path}" for path in guide_status.INPUTS]
    return ('\n[[binding]]\nname = "provider-guide"\nprovider = "dodona.node-test"\n'
            f'capabilities = {json.dumps(CAPABILITIES)}\nmatch = {json.dumps(matches)}\n')


def staged_inputs(root: Path, binding: str) -> dict[str, str]:
    """The files one staged binding claims, by path, each with its identity."""
    return {path: raw_identity((root / path).read_bytes()) for path in host.claimed(root, node_matches(root, binding))}


def reads_exactly(preimage: object, evidence: str, check: str, files: dict[str, str]) -> bool:
    """Whether a check of the Node provider has all of these files but its own test file as targets. A key holds one digest
    for them (decision 0086), so a file with other bytes, one missing or one too many gives another digest."""
    inputs = preimage.get("inputs") if isinstance(preimage, dict) else None
    targets = inputs.get("targets") if isinstance(inputs, dict) else None
    if not isinstance(targets, str):
        raise ValueError(f"the combined trace has a {evidence} preimage without input targets")
    test = check.split("::", 1)[0]
    return test in files and targets == host.set_digest(identity for path, identity in files.items() if path != test)


def require_reused_defects(reference: dict, status: dict, checks: dict[str, str], defects: dict[str, list[str]],
                           what: str) -> None:
    """Each planted defect of each check was caught, and the combined trace reuses the sample's exact result for it."""
    require_caught(status, checks, defects)
    for check in checks.values():
        for name in defects[check]:
            expected = reference["judged"]["obligations"].get(name, {}).get("preimage")
            if not expected or status["judged"]["obligations"].get(name, {}).get("preimage") != expected:
                raise ValueError(f"the combined trace did not reuse the exact {what} for {name}")


def require_provider_guide(reference: dict, status: dict, source: bytes, validation: bytes, commit: str, *,
                           files: dict[str, str], defects: dict[str, list[str]]) -> None:
    if json.loads(source)["commit"] != commit:
        raise ValueError("the provider guide manifest belongs to a different revision")
    source_id = raw_identity(source)
    if json.loads(validation)["source"] != source_id:
        raise ValueError("the provider guide validation belongs to a different manifest")
    files = {**files, GUIDE_SOURCE: source_id, GUIDE_VALIDATION: raw_identity(validation)}
    intent = status["report"]["intents"]["0003"]
    judged = status["judged"]["intents"]["0003"]["criteria"]
    if not counts_exactly(intent, "0003"):
        raise ValueError("the combined trace did not count the provider guide's two hard criteria, and its deferred one as its gate allows")
    for criterion, name in GUIDE_CHECKS.items():
        expected = reference["judged"]["obligations"].get(name, {})
        actual = status["judged"]["obligations"].get(name, {})
        if (not expected or actual.get("preimage") != expected.get("preimage")
                or not reads_exactly(actual["preimage"], "provider guide", name, files)
                or status["report"]["obligations"].get(name, {}).get("status") != "passed"
                or sorted(judged[criterion]["checked_by"]) != linked(name, defects)):
            raise ValueError("the combined trace did not reuse the exact provider guide samples")
    require_reused_defects(reference, status, GUIDE_CHECKS, defects, "provider guide samples")


def stage_platform_vectors(root: Path, commit: str, artifacts: Path) -> str:
    vector_status.stage_inputs(commit, artifacts, root / VECTOR_ROOT)
    prefix_sidecars(root, VECTOR_ROOT, vector_status.OBLIGATIONS)
    matches = [f"{VECTOR_ROOT}/{path}" for path in vector_status.EVIDENCE_PATHS]
    return ('\n[[binding]]\nname = "platform-vectors"\nprovider = "dodona.node-test"\n'
            f'capabilities = {json.dumps(CAPABILITIES)}\nmatch = {json.dumps(matches)}\n')


def require_platform_vectors(reference: dict, status: dict, source: bytes, commit: str, *,
                             files: dict[str, str], defects: dict[str, list[str]]) -> None:
    if json.loads(source)["commit"] != commit:
        raise ValueError("the platform vector manifest belongs to a different revision")
    files = {**files, VECTOR_SOURCE: raw_identity(source)}
    intent = status["report"]["intents"]["0004"]
    judged = status["judged"]["intents"]["0004"]["criteria"]
    if intent["gates"] != vector_status.GATES or not counts_exactly(intent, "0004"):
        raise ValueError("the combined trace did not count the three hard platform vector criteria")
    for criterion, name in VECTOR_CHECKS.items():
        expected = reference["judged"]["obligations"].get(name, {}).get("preimage")
        actual = status["judged"]["obligations"].get(name, {}).get("preimage")
        if (not expected or actual != expected or not reads_exactly(actual, "platform vector", name, files)
                or status["report"]["obligations"].get(name, {}).get("status") != "passed"
                or sorted(judged[criterion]["checked_by"]) != linked(name, defects)):
            raise ValueError("the combined trace did not reuse the exact platform vector samples")
    require_reused_defects(reference, status, VECTOR_CHECKS, defects, "platform vector samples")


def stage_mutation_evidence(root: Path, commit: str, artifacts: Path) -> str:
    mutation_status.stage_inputs(commit, artifacts, root / MUTATION_ROOT)
    prefix_sidecars(root, MUTATION_ROOT, mutation_status.OBLIGATIONS)
    matches = [f"{MUTATION_ROOT}/{path}" for path in mutation_status.EVIDENCE_PATHS]
    return ('\n[[binding]]\nname = "mutation-evidence"\nprovider = "dodona.node-test"\n'
            f'capabilities = {json.dumps(CAPABILITIES)}\nmatch = {json.dumps(matches)}\n')


def require_same_citation(source: bytes, producers: dict) -> None:
    """The staged shards and the producer binding name the same cited run, or neither names one (decision 0067)."""
    citation, cited = json.loads(source)["citation"], producers.get("cited")
    bound = cited and {**{name: cited[name] for name in ("inputs", "run_id", "run_attempt", "commit")}, "head": cited["head_sha"]}
    if citation != bound:
        raise ValueError("the staged shards and the producer binding do not name the same cited run")


def require_mutation_evidence(reference: dict, status: dict, source: bytes, commit: str, *,
                              files: dict[str, str], defects: dict[str, list[str]]) -> None:
    if json.loads(source)["commit"] != commit:
        raise ValueError("the mutation evidence manifest belongs to a different revision")
    files = {**files, MUTATION_SOURCE: raw_identity(source)}
    intent = status["report"]["intents"]["0005"]
    judged = status["judged"]["intents"]["0005"]["criteria"]
    if not counts_exactly(intent, "0005"):
        raise ValueError("the combined trace did not count all three mutation criteria at sampled assurance")
    for criterion, name in MUTATION_CHECKS.items():
        expected = reference["judged"]["obligations"].get(name, {}).get("preimage")
        actual = status["judged"]["obligations"].get(name, {}).get("preimage")
        if (not expected or actual != expected or not reads_exactly(actual, "mutation evidence", name, files)
                or status["report"]["obligations"].get(name, {}).get("status") != "passed"
                or sorted(judged[criterion]["checked_by"]) != linked(name, defects)):
            raise ValueError("the combined trace did not reuse the exact mutation evidence")
    require_reused_defects(reference, status, MUTATION_CHECKS, defects, "mutation evidence")


def require_claim_coverage(reference: dict, status: dict, *, defects: dict[str, list[str]], model_cases: set[str]) -> None:
    criteria = status["judged"]["intents"]["0002"]["criteria"]
    levels = status["report"]["intents"]["0002"]["criterion_levels"]
    obligations = status["report"]["obligations"]
    for criterion, name in CLAIM_CHECKS.items():
        expected = reference["judged"]["obligations"].get(name, {})
        actual = status["judged"]["obligations"].get(name, {})
        if (not expected or actual.get("preimage") != expected.get("preimage")
                or obligations.get(name, {}).get("status") != "passed" or levels.get(criterion) != "sampled"):
            raise ValueError(f"the combined trace did not reuse the exact claim-coverage sample for criterion {criterion}")
    if sorted(criteria["1"]["checked_by"]) != linked(CLAIM_CHECK, defects):
        raise ValueError("the combined trace did not reuse the exact claim-coverage sample for criterion 1")
    require_reused_defects(reference, status, CLAIM_CHECKS, defects, "claim-coverage sample")
    # Criteria 2 and 3 also link model cases: the planted defects, and the runs. They must come
    # from the model binding, outside the staged claim inputs, and each must have passed. The
    # claim check, its own planted defects and every selected model case are linked exactly once each.
    for criterion, check, cases, detail in (("2", CLAIM_DEFECTS, PLANTED_CASES, "claim-defects sample and only the "
                                             "disjoint planted-defect model cases"),
                                            ("3", CLAIM_RUNS, RUN_CASES, "claim-runs sample and only the "
                                             "disjoint model run cases")):
        linked_here = criteria[criterion]["checked_by"]
        ours = [check, *defects[check]]
        models = [name for name in linked_here if name not in ours]
        if (any(linked_here.count(name) != 1 for name in ours) or not all_model_cases_once(models, model_cases, cases)
                or any(name.startswith(f"{CLAIM_ROOT}/") or obligations.get(name, {}).get("status") != "passed" for name in models)):
            raise ValueError(f"the combined trace did not credit criterion {criterion} with the {detail}")


def stage_protected_self_status(root: Path, model: Path, commit: str) -> tuple[dict, bytes]:
    bundle = model / Path(SELF_STATUS).name
    rust = bundle / "rust.json"
    javascript = model / "native-status.json"
    for path in (rust, javascript):
        artifact_bytes(path)
    self_status.stage(root, commit, rust, javascript, git_root=ROOT)
    if any(path.read_bytes() != artifact_bytes(bundle / path.name) for path in (root / SELF_STATUS).iterdir()):
        raise ValueError("self-status inputs differ from the protected receipt")
    report = host.strict_load(artifact_bytes(model / "project-status.json"), limit=None)
    run = host.strict_load(artifact_bytes(model / "self-status-run.json"), limit=None)
    self_status.require_counted(root, commit, run, report, git_root=ROOT)
    ledger = artifact_bytes(model / Path(SELF_LEDGER).name)
    write(root / SELF_LEDGER, ledger)
    return report, ledger


def require_self_status(reference: dict, status: dict, *, defects: list[str]) -> None:
    name = self_status.OBLIGATION
    before = reference["judged"]["obligations"][name]["preimage"]
    actual = status["judged"]["obligations"].get(name, {})
    verdict = status["report"]["obligations"].get(name, {})
    checked_by = status["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"]
    level = status["report"]["intents"]["0001"]["criterion_levels"]["2"]
    if (actual.get("preimage") != before or verdict.get("status") != "passed"
            or sorted(checked_by) != linked(name, {name: defects}) or level != "sampled"):
        raise ValueError("the combined trace did not reuse the exact protected self-status result")
    require_reused_defects(reference, status, {"2": name}, {name: defects}, "protected self-status result")


def require_replays(reference: dict, status: dict, planted: dict[str, list[str]]) -> None:
    """The combined trace counts what the run of the replays gave, each under the same key, and nothing else for their criterion."""
    for name in replay_status.every_check(planted):
        expected = reference["judged"]["obligations"].get(name, {}).get("preimage")
        if (not expected or status["judged"]["obligations"].get(name, {}).get("preimage") != expected
                or status["report"]["obligations"].get(name, {}).get("status") != "passed"):
            raise ValueError(f"the combined trace did not reuse the exact result of {name}")
    replay_status.require_counted(status, planted)


def require_model_rows(reference: dict, status: dict, *, extra: set[str]) -> None:
    expected = reference["judged"]["obligations"]
    actual = status["judged"]["obligations"]
    reported = status["report"]["obligations"]
    if (status["ledger"]["torn"] or not expected
            or any(name not in actual or actual[name]["preimage"] != item["preimage"]
                            or reported[name]["status"] != "passed" for name, item in expected.items())):
        raise ValueError("the protected model ledger lacks current passing outcomes in the combined report")
    if set(actual) != expected.keys() | extra:
        raise ValueError("the combined report has unexpected obligations")


def require_counted(root: Path, report: dict, *, defects: dict[str, list[str]]) -> dict:
    require_trace_model_criterion(root, report)
    result = report["report"]["intents"][INTENT]
    judged = report["judged"]["intents"][INTENT]["criteria"]
    if (not counts_exactly(result, INTENT)
            or any(sorted(judged[criterion]["checked_by"]) != linked(name, defects) for criterion, name in CHECKS.items())):
        raise ValueError("intent 0006 did not count each criterion at its expected assurance")
    require_caught(report, CHECKS, defects)
    return result


def staged_files(root: Path, committed: dict[str, bytes], ledgers: set[str]) -> dict[str, bytes]:
    """Every staged byte the protected commit does not already supply (decision 0048 slice 4).

    The owner rebuilds the project from the commit archive plus these files, so a staged file
    may extend only dodona.toml; replacing any other commit file would make the trace
    unrebuildable and refuses publication instead."""
    files = {}
    seen = set()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError(f"the staged project contains a link at {relative}")
        if not path.is_file():
            continue
        seen.add(relative)
        if relative in ledgers:
            continue
        data = path.read_bytes()
        if committed.get(relative) == data:
            continue
        if relative == "dodona.toml":
            if not data.startswith(committed.get(relative, b"")):
                raise ValueError("the staged dodona.toml must extend the commit's own configuration")
        elif relative in committed:
            raise ValueError(f"the staged {relative} replaces a file of the protected commit")
        files[relative] = data
    missing = sorted(set(committed) - seen)
    if missing:
        raise ValueError(f"the staged project dropped the commit's {missing[0]}")
    return files


def trace_clock(environ) -> int:
    """The trace's clock (decision 0062): the whole UTC second its reconciler run started, as GitHub reports it.
    Never the commit's own time, which whoever commits can set."""
    value = environ.get(CLOCK)
    if not isinstance(value, str) or not CLOCK_FORM.fullmatch(value):
        raise ValueError(f"{CLOCK} must name the second the reconciler run started, as YYYY-MM-DDTHH:MM:SSZ")
    try:
        second = calendar.timegm(time.strptime(value, "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        raise ValueError(f"{CLOCK} names no real second: {value}") from None
    # strptime takes seconds 60 and 61, and timegm rolls them into the next minute: only a value that is its own
    # second's name is that second.
    if time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(second)) != value:
        raise ValueError(f"{CLOCK} names no real second: {value}")
    return second


def states_a_clock(request: dict) -> bool:
    clock = request.get("as_of")
    return type(clock) is int and 0 <= clock <= MAX_EXACT_SECOND


def publish_trace_inputs(receipt: Path, commit: str, ledgers: dict[str, bytes],
                         files: dict[str, bytes], producers: dict, request: dict) -> None:
    """Publish the staged project beside the status: bytes under staged/<path>, their identities
    in inputs.json, and the final native request that judged them (decision 0048 slice 4)."""
    overlap = sorted(set(ledgers) & set(files))
    if overlap:
        raise ValueError(f"the trace lists {overlap[0]} both as a ledger and as a file")
    if "records/owner.ledger" in ledgers or "records/owner.ledger" in files:
        raise ValueError("the trace may not supply the owner ledger; it is judged as the commit has it")
    if request.get("project") != "dodona.toml" or request.get("owner_ledger") != "records/owner.ledger":
        raise ValueError("the trace's request must judge dodona.toml with records/owner.ledger")
    read = request.get("ledgers")
    if not isinstance(read, list) or sorted(set(read)) != sorted(ledgers) or len(read) != len(set(read)):
        raise ValueError("the trace's request must read exactly the ledgers inputs.json identifies")
    if not states_a_clock(request):
        raise ValueError("the trace's request states no clock: as_of must be the whole UTC second its run started")
    for path, data in sorted({**ledgers, **files}.items()):
        write(receipt / "staged" / path, data)
    write(receipt / "request.json", (canonical.encode(request) + "\n").encode())
    write(receipt / "inputs.json", (canonical.encode({
        "commit": commit,
        "ledgers": {path: raw_identity(data) for path, data in ledgers.items()},
        "files": {path: raw_identity(data) for path, data in files.items()},
        "producers": producers,
    }) + "\n").encode())


def collect(artifacts: Path, model: Path, kernel: Path, output: Path, producers: Path) -> dict:
    clock = trace_clock(os.environ)
    output = output.resolve()
    if output.exists():
        raise ValueError("the combined trace output already exists")
    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    producers_record = check_producers_record(json.loads(producers.read_text(encoding="utf-8")), commit)
    policy = policy_at(commit, validate=True)
    identity = canonical.identity(policy["policy"])
    reference = host.strict_load(artifact_bytes(model / "native-status.json"), limit=None)
    require_policy_report(reference, policy_source(policy), identity)
    require_trace_model_criterion(ROOT, reference)
    ledger = artifact_bytes(model / "dodona.ledger")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dodona-combined-trace-", dir=output.parent) as directory:
        root = Path(directory) / "project"
        receipt = Path(directory) / "receipt"
        root.mkdir()
        committed = {}
        with tarfile.open(fileobj=BytesIO(git("archive", commit))) as source:
            for member in source.getmembers():
                if member.isfile():
                    committed[member.name] = source.extractfile(member).read()
            source.extractall(root, filter="data")
        configuration = (root / "dodona.toml").read_bytes()
        bindings, local_site = stage_samples(root, commit, artifacts, kernel)
        claim_binding = stage_claim_coverage(root, commit)
        guide_binding = stage_provider_guide(root, commit)
        vector_binding = stage_platform_vectors(root, commit, artifacts)
        mutation_binding = stage_mutation_evidence(root, commit, artifacts)
        require_same_citation((root / MUTATION_SOURCE).read_bytes(), producers_record)
        trial_binding = stage_output_trial(root, commit)
        # The replays judge the commit's own files, and the project holds these under their own paths. So nothing is staged under `out/`.
        replays_binding = replay_status.binding_of(replay_status.stage_inputs(commit, root))
        intents = '''
[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
'''
        write(root / SAMPLES_PROJECT, ('[project]\nname = "' + SAMPLES_NAME + '"\nconfig = "0.2"\n'
                                      + bindings + intents).encode())
        write(root / CLAIM_PROJECT, ('[project]\nname = "dodona-trace-claim-coverage"\nconfig = "0.2"\n'
                                     + claim_binding + intents).encode())
        write(root / GUIDE_PROJECT, ('[project]\nname = "dodona-trace-provider-guide"\nconfig = "0.2"\n'
                                     + guide_binding + intents).encode())
        write(root / VECTOR_PROJECT, ('[project]\nname = "dodona-trace-platform-vectors"\nconfig = "0.2"\n'
                                      + vector_binding + intents).encode())
        write(root / MUTATION_PROJECT, ('[project]\nname = "dodona-trace-mutation-evidence"\nconfig = "0.2"\n'
                                       + mutation_binding + intents).encode())
        # Intent 0001 alone: its children's criteria would join its score, and none of them is judged there.
        write(root / TRIAL_PROJECT, ('[project]\nname = "dodona-trace-output-trial"\nconfig = "0.2"\n' + trial_binding
                                     + intents.replace('"intents/[0-9]*.md"', f'"{output_trial_status.INTENT_FILE}"'))
              .encode())
        write(root / REPLAYS_PROJECT, ('[project]\nname = "dodona-trace-replays"\nconfig = "0.2"\n' + replays_binding + intents).encode())
        write(root / "dodona.toml", configuration + (bindings + claim_binding + guide_binding + vector_binding
                                                    + mutation_binding + trial_binding + replays_binding).encode())
        write(root / LEDGER, ledger)
        self_report, self_ledger = stage_protected_self_status(root, model, commit)
        # Each check's planted defects, as the sidecars staged beside the tests name them (decision 0056).
        sample_defects = planted_defects(root, CHECKS)
        claim_defects = planted_defects(root, CLAIM_CHECKS)
        guide_defects = planted_defects(root, GUIDE_CHECKS)
        vector_defects = planted_defects(root, VECTOR_CHECKS)
        mutation_defects = planted_defects(root, MUTATION_CHECKS)
        trial_defects = planted_defects(root, TRIAL_CHECKS)
        self_defects = self_status.self_defects(root)
        replays = replay_status.planted_beside(root)
        require_model_rows(reference, self_report, extra={self_status.OBLIGATION, *self_defects})

        status = request(policy, run=False, self_status=True)
        status.update(root=str(root))
        status["site"]["providers"].update(replay_status.PROVIDER)
        new_samples = {*CHECKS.values(), *CLAIM_CHECKS.values(), *GUIDE_CHECKS.values(), *VECTOR_CHECKS.values(),
                       *MUTATION_CHECKS.values(), *TRIAL_CHECKS.values(), *replay_status.every_check(replays)}
        new_samples |= {name for planted in (sample_defects, claim_defects, guide_defects, vector_defects, mutation_defects,
                                                        trial_defects)
                        for names in planted.values() for name in names}
        combined_checks = new_samples | {self_status.OBLIGATION, *self_defects}
        before = answer([str(kernel.resolve()), "status"], status)
        if "refused" in before:
            raise ValueError(f"the combined trace inputs were refused: {before['refused']}: {before.get('detail', '')!r}")
        require_model_rows(reference, before, extra=combined_checks)
        require_self_status(self_report, before, defects=self_defects)
        require_trace_model_criterion(root, before)
        if any(before["report"]["obligations"][name]["status"] != "unknown" for name in new_samples):
            raise ValueError("the protected ledgers already claim one of the fresh sample outcomes")

        local = copy.deepcopy(status)
        local.update(project=SAMPLES_PROJECT, ledgers=["checks.ledger"])
        local["site"]["providers"] = {provider: value for provider, value in status["site"]["providers"].items()
                                      if provider in ("dodona.node-test", "dodona.intent.markdown")}
        local["site"]["tools"] = local_site["tools"]
        record_sampled_project(root, local, kernel, receipt / "samples", INTENT, CHECKS,
                               gates=self_grant_status.GATES, manifest=SAMPLES_MANIFEST)

        local.update(project=CLAIM_PROJECT, ledgers=[CLAIM_LEDGER])
        claim_receipt = receipt / "claim-coverage"
        record_sampled_project(root, local, kernel, claim_receipt, "0002", CLAIM_CHECKS,
                               manifest=CLAIM_SOURCE, ledger=CLAIM_LEDGER, transcript=CLAIM_TRANSCRIPT)

        local.update(project=GUIDE_PROJECT, ledgers=[GUIDE_LEDGER])
        guide_receipt = receipt / "provider-guide"
        record_sampled_project(root, local, kernel, guide_receipt, "0003", GUIDE_CHECKS,
                               gates=guide_status.GATES, manifest=GUIDE_SOURCE,
                               ledger=GUIDE_LEDGER, transcript=GUIDE_TRANSCRIPT)
        write(guide_receipt / "guide-validation.json", (root / GUIDE_VALIDATION).read_bytes())

        local.update(project=VECTOR_PROJECT, ledgers=[VECTOR_LEDGER])
        vectors_receipt = receipt / "platform-vectors"
        record_sampled_project(root, local, kernel, vectors_receipt, "0004", VECTOR_CHECKS,
                               gates=vector_status.GATES, manifest=VECTOR_SOURCE,
                               ledger=VECTOR_LEDGER, transcript=VECTOR_TRANSCRIPT)

        local.update(project=MUTATION_PROJECT, ledgers=[MUTATION_LEDGER])
        mutation_receipt = receipt / "mutation-evidence"
        record_sampled_project(root, local, kernel, mutation_receipt, "0005", MUTATION_CHECKS,
                               manifest=MUTATION_SOURCE, ledger=MUTATION_LEDGER, transcript=MUTATION_TRANSCRIPT)

        local.update(project=TRIAL_PROJECT, ledgers=[TRIAL_LEDGER])
        trial_receipt = receipt / "output-trial"
        record_sampled_project(root, local, kernel, trial_receipt, "0001", TRIAL_CHECKS,
                               gates=output_trial_status.GATES, manifest=TRIAL_SOURCE,
                               ledger=TRIAL_LEDGER, transcript=TRIAL_TRANSCRIPT)

        # These come last: they take some twenty minutes, and the groups above only seconds.
        local.update(project=REPLAYS_PROJECT, ledgers=[REPLAYS_LEDGER])
        local["site"]["providers"] = {**replay_status.PROVIDER, "dodona.intent.markdown": status["site"]["providers"]["dodona.intent.markdown"]}
        replayed = replay_status.record_replays(root, local, kernel, receipt / "replays", ledger=REPLAYS_LEDGER, transcript=REPLAYS_TRANSCRIPT)

        status["ledgers"].extend(["checks.ledger", CLAIM_LEDGER, GUIDE_LEDGER, VECTOR_LEDGER, MUTATION_LEDGER,
                                  TRIAL_LEDGER, REPLAYS_LEDGER])
        # Only the published request carries the clock; the fresh samples and the check before them derive as before.
        status["as_of"] = clock
        first = answer([str(kernel.resolve()), "status"], status)
        second = answer(["node", str(ROOT / "kernel2/dodona-kernel2.js"), "status"], status)
        if canonical.encode(first) != canonical.encode(second):
            raise ValueError("the two native readers disagree about the combined trace")
        require_policy_report(first, policy_source(policy), identity)
        require_model_rows(reference, first, extra=combined_checks)
        require_self_status(self_report, first, defects=self_defects)
        claim = host.strict_load((claim_receipt / "status.json").read_bytes(), limit=None)
        require_claim_coverage(claim, first, defects=claim_defects, model_cases=set(reference["judged"]["obligations"]))
        guide = host.strict_load((guide_receipt / "status.json").read_bytes(), limit=None)
        require_provider_guide(guide, first, (guide_receipt / "source.json").read_bytes(),
                               (guide_receipt / "guide-validation.json").read_bytes(), commit,
                               files=staged_inputs(root, "provider-guide"), defects=guide_defects)
        vectors = host.strict_load((vectors_receipt / "status.json").read_bytes(), limit=None)
        require_platform_vectors(vectors, first, (vectors_receipt / "source.json").read_bytes(), commit,
                                 files=staged_inputs(root, "platform-vectors"), defects=vector_defects)
        mutation = host.strict_load((mutation_receipt / "status.json").read_bytes(), limit=None)
        require_mutation_evidence(mutation, first, (mutation_receipt / "source.json").read_bytes(), commit,
                                  files=staged_inputs(root, "mutation-evidence"), defects=mutation_defects)
        trial = host.strict_load((trial_receipt / "status.json").read_bytes(), limit=None)
        require_output_trial(trial, first, (trial_receipt / "source.json").read_bytes(), commit,
                             files=staged_inputs(root, "output-trial"), defects=trial_defects)
        require_replays(replayed, first, replays)
        result = require_counted(root, first, defects=sample_defects)
        samples = host.strict_load((receipt / "samples/status.json").read_bytes(), limit=None)
        for name in (*CHECKS.values(), *(defect for names in sample_defects.values() for defect in names)):
            if (first["judged"]["obligations"][name]["preimage"] != samples["judged"]["obligations"][name]["preimage"]
                    or first["report"]["obligations"][name]["status"] != "passed"):
                raise ValueError("the combined trace did not reuse the fresh sample's exact result")
        for path, original in ((LEDGER, ledger), (SELF_LEDGER, self_ledger)):
            if (root / path).read_bytes() != original:
                raise ValueError(f"the combined check changed {path}")
        for manifest in (intent_schema_status.SOURCE, self_grant_status.SOURCE):
            write(receipt / Path(manifest).name, (root / manifest).read_bytes())
        write(receipt / "status.json", (canonical.encode(first) + "\n").encode())
        ledgers = {path: artifact_bytes(root / path)
                   for path in (LEDGER, SELF_LEDGER, "checks.ledger", CLAIM_LEDGER, GUIDE_LEDGER, VECTOR_LEDGER,
                                MUTATION_LEDGER, TRIAL_LEDGER, REPLAYS_LEDGER)}
        files = staged_files(root, committed, set(ledgers))
        publish_trace_inputs(receipt, commit, ledgers, files, producers_record, status)
        receipt.rename(output)
    return {"commit": commit, "intent": INTENT, "score": result["score"], "status": result["status"],
            "levels": levels_told(first, INTENT), "no_code_checked": result["no_code_checked"], "model_ledger": raw_identity(ledger)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--producers", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.artifacts, args.model, args.kernel, args.output, args.producers)
    except (OSError, ValueError, TypeError, KeyError, NotValid, SchemaError, tarfile.TarError,
            run_status_cases.Unfinished, run_status_cases.Skip, subprocess.SubprocessError) as error:
        print(f"combined intent evidence refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
