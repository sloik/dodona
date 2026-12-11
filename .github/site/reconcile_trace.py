"""Bind the two producers of one protected revision to a combined trace.

    python .github/site/reconcile_trace.py bind --commit SHA --model-run FILE --repository-run FILE --trace-artifacts FILE --out FILE
    python .github/site/reconcile_trace.py check-trace --sha SHA --trace-artifacts FILE

The reconciler discovers a protected main revision whose Model receipt
finished after the Repository evidence, then binds both successful
producer runs to the joined report. The binding is the reconciler's
proof that the trace it publishes covers exactly one revision and
exactly the two producers that produced that revision.

A producer record is the reconciler's own summary of one `gh` lookup:
its run id, workflow, event, head SHA, status and conclusion. The
binding refuses a producer from another revision, another workflow,
another event, or one that did not complete successfully, and it
refuses to bind a revision whose trace is already published or
expired, so a duplicate tick cannot publish unrelated evidence or
silently change the trace inputs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCHEMA = "https://dodona.dev/schemas/trace-producers/v1"
TRACE_ARTIFACT_PREFIX = "intent-trace-evidence-"
WORKFLOW_CHECKS = "checks.yml"
WORKFLOW_MODELS = "models.yml"
EVENT_PUSH = "push"


class ReconciliationError(ValueError):
    """The producers cannot be bound to one protected revision."""


def trace_artifact_name(sha: str) -> str:
    return TRACE_ARTIFACT_PREFIX + sha


def is_this_revision_trace(name: str, sha: str) -> bool:
    """Whether an artifact name is exactly this revision's trace."""
    return name == trace_artifact_name(sha)


def trace_state(artifacts: list[dict], sha: str) -> str:
    """Classify this revision's trace artifact: present, expired, or absent."""
    if not isinstance(artifacts, list):
        raise ReconciliationError("trace artifacts must be a list of artifact records")
    matches = [artifact for artifact in artifacts
               if isinstance(artifact, dict) and artifact.get("name") == trace_artifact_name(sha)]
    if len(matches) > 1:
        raise ReconciliationError(f"the trace for {sha} was published more than once")
    if not matches:
        return "absent"
    if matches[0].get("expired") is True:
        return "expired"
    return "present"


def validate_producer(record: dict, *, workflow: str, sha: str) -> dict:
    """Check one producer record against its expected source, or refuse it."""
    if not isinstance(record, dict):
        raise ReconciliationError("a producer record must be an object")
    run_id = record.get("run_id")
    if not isinstance(run_id, int) or isinstance(run_id, bool) or run_id <= 0:
        raise ReconciliationError(f"the {workflow} producer run id must be a positive integer")
    source = record.get("workflow")
    if source != workflow:
        raise ReconciliationError(f"the {workflow} producer must come from {workflow}, not {source!r}")
    event = record.get("event")
    if event != EVENT_PUSH:
        raise ReconciliationError(f"the {workflow} producer must come from a push event, not {event!r}")
    head_sha = record.get("head_sha")
    if head_sha != sha:
        raise ReconciliationError(f"the {workflow} producer is for revision {head_sha!r}, not {sha!r}")
    status = record.get("status")
    if status != "completed":
        raise ReconciliationError(f"the {workflow} producer run is {status!r}, not completed")
    conclusion = record.get("conclusion")
    if conclusion != "success":
        raise ReconciliationError(f"the {workflow} producer run concluded {conclusion!r}, not success")
    return {"run_id": run_id, "workflow": workflow, "event": EVENT_PUSH,
            "head_sha": sha, "status": "completed", "conclusion": "success"}


def require_unpublished(artifacts: list[dict], sha: str) -> None:
    """Refuse a revision whose trace is already published or expired."""
    state = trace_state(artifacts, sha)
    if state == "present":
        raise ReconciliationError(f"the trace for {sha} is already published")
    if state == "expired":
        raise ReconciliationError(f"the trace for {sha} expired before it could be reconciled")


def bind_producers(*, model: dict, repository: dict, sha: str, artifacts: list[dict]) -> dict:
    """Bind both producers to one revision, or refuse with the mismatch named."""
    bound_model = validate_producer(model, workflow=WORKFLOW_MODELS, sha=sha)
    bound_repository = validate_producer(repository, workflow=WORKFLOW_CHECKS, sha=sha)
    require_unpublished(artifacts, sha)
    return {"schema": SCHEMA, "sha": sha, "model": bound_model, "repository": bound_repository}


def check_producers_record(record: dict, sha: str) -> dict:
    """Check a stored producer binding against the revision being counted."""
    if not isinstance(record, dict):
        raise ReconciliationError("the producers record must be an object")
    if record.get("schema") != SCHEMA:
        raise ReconciliationError(f"the producers record has schema {record.get('schema')!r}, not {SCHEMA!r}")
    if record.get("sha") != sha:
        raise ReconciliationError(f"the producers record is for revision {record.get('sha')!r}, not {sha!r}")
    model = validate_producer(record.get("model", {}), workflow=WORKFLOW_MODELS, sha=sha)
    repository = validate_producer(record.get("repository", {}), workflow=WORKFLOW_CHECKS, sha=sha)
    return {"schema": SCHEMA, "sha": sha, "model": model, "repository": repository}


def load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ReconciliationError(f"cannot read {path}: {error}") from error


def bind_command(args: argparse.Namespace) -> int:
    model = load_json(args.model_run)
    repository = load_json(args.repository_run)
    artifacts = load_json(args.trace_artifacts)
    binding = bind_producers(model=model, repository=repository, sha=args.commit, artifacts=artifacts)
    args.out.write_text(json.dumps(binding, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(binding))
    return 0


def check_trace_command(args: argparse.Namespace) -> int:
    artifacts = load_json(args.trace_artifacts)
    require_unpublished(artifacts, args.sha)
    print(f"no trace published for {args.sha}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    bind = subparsers.add_parser("bind", help="bind both producers to one revision")
    bind.add_argument("--commit", required=True)
    bind.add_argument("--model-run", type=Path, required=True)
    bind.add_argument("--repository-run", type=Path, required=True)
    bind.add_argument("--trace-artifacts", type=Path, required=True)
    bind.add_argument("--out", type=Path, required=True)
    bind.set_defaults(func=bind_command)
    check_trace = subparsers.add_parser("check-trace", help="refuse when a trace is already published")
    check_trace.add_argument("--sha", required=True)
    check_trace.add_argument("--trace-artifacts", type=Path, required=True)
    check_trace.set_defaults(func=check_trace_command)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ReconciliationError as error:
        print(f"trace reconciliation refused: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
