"""Bind the two producers of one protected revision to a combined trace.

    python .github/site/reconcile_trace.py bind --commit SHA --model-run FILE --repository-run FILE --trace-artifacts FILE --out FILE [--citation FILE --cited-run FILE]
    python .github/site/reconcile_trace.py check-trace --sha SHA --trace-artifacts FILE
    python .github/site/reconcile_trace.py fetch --sha SHA --out DIR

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

A Repository run may cite the planted-defect shards of an earlier one
over the same inputs (decision 0067). The binding then names that run
too, from the citation and from what `cite_run.py recheck` found when it
asked for the cited run again. A cited run is held to the same checks as
any producer, for the commit it ran.

`fetch` is the owner's side: it downloads the trace of one revision only
when the protected reconciler published it (this repository's
reconciliation workflow, on main, started by its schedule or a dispatch,
completed successfully), when the revision was part of that run and is
on origin/main, and when the downloaded bytes match the published
digest. The digest is transfer integrity; the run checks are the
provenance. The trace's own layout is judged later by
`tools/confirm.py --trace`.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import stat
import subprocess
import sys
import time
import zipfile
from pathlib import Path

SCHEMA = "https://dodona.dev/schemas/trace-producers/v1"
TRACE_ARTIFACT_PREFIX = "intent-trace-evidence-"
WORKFLOW_CHECKS = "checks.yml"
WORKFLOW_MODELS = "models.yml"
CHECKS_PATH = ".github/workflows/checks.yml"
EVENT_PUSH = "push"
EVENT_PULL_REQUEST = "pull_request"
REPOSITORY = "sloik/dodona"
RECONCILER_WORKFLOW = ".github/workflows/trace-reconciliation.yml"
RECONCILER_EVENTS = ("schedule", "workflow_dispatch")
FULL_SHA = re.compile(r"[0-9a-f]{40}")
MAX_TRACE_BYTES = 256 * 1024 * 1024
MAX_TRACE_MEMBERS = 20_000


class ReconciliationError(ValueError):
    """The producers cannot be bound to one protected revision."""


def trace_artifact_name(sha: str) -> str:
    return TRACE_ARTIFACT_PREFIX + sha


def is_this_revision_trace(name: str, sha: str) -> bool:
    """Whether an artifact name is exactly this revision's trace."""
    return name == trace_artifact_name(sha)


def trace_state(artifacts: list[dict], sha: str) -> str:
    """Classify this revision's trace artifact: present, expired, or absent.

    Artifact names are shared by every run in the repository, so a same-named artifact counts only
    when the protected reconciler made it. Any other is refused, never counted and never skipped
    (#197): otherwise it would block the real trace silently until it expired."""
    if not isinstance(artifacts, list):
        raise ReconciliationError("trace artifacts must be a list of artifact records")
    matches = [artifact for artifact in artifacts
               if isinstance(artifact, dict) and artifact.get("name") == trace_artifact_name(sha)]
    for artifact in matches:
        if not is_protected_reconciler_run(artifact.get("run")):
            run_id = (artifact.get("run") or {}).get("id") if isinstance(artifact.get("run"), dict) else None
            raise ReconciliationError(f"an artifact named like the trace of {sha} (run {run_id}) "
                                      f"was not published by the protected reconciler")
    if len(matches) > 1:
        raise ReconciliationError(f"the trace for {sha} was published more than once")
    if not matches:
        return "absent"
    if matches[0].get("expired") is True:
        return "expired"
    return "present"


def validate_producer(record: dict, *, workflow: str, sha: str, started_by: str = EVENT_PUSH) -> dict:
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
    if event != started_by:
        raise ReconciliationError(f"the {workflow} producer must come from a {started_by} event, not {event!r}")
    head_sha = record.get("head_sha")
    if head_sha != sha:
        raise ReconciliationError(f"the {workflow} producer is for revision {head_sha!r}, not {sha!r}")
    status = record.get("status")
    if status != "completed":
        raise ReconciliationError(f"the {workflow} producer run is {status!r}, not completed")
    conclusion = record.get("conclusion")
    if conclusion != "success":
        raise ReconciliationError(f"the {workflow} producer run concluded {conclusion!r}, not success")
    return {"run_id": run_id, "workflow": workflow, "event": started_by,
            "head_sha": sha, "status": "completed", "conclusion": "success"}


def require_unpublished(artifacts: list[dict], sha: str) -> None:
    """Refuse a revision whose trace is already published or expired."""
    state = trace_state(artifacts, sha)
    if state == "present":
        raise ReconciliationError(f"the trace for {sha} is already published")
    if state == "expired":
        raise ReconciliationError(f"the trace for {sha} expired before it could be reconciled")


def validate_cited(record: dict, sha: str) -> dict:
    """The record of a cited run, held to the checks of a producer. A push to main ran the commit it was started for, and a pull
    request's run a merge of its head with main (decision 0089)."""
    head, ran, event = record.get("head_sha"), record.get("commit"), record.get("event")
    attempt, inputs = record.get("run_attempt"), record.get("inputs")
    if type(attempt) is not int or attempt < 1:
        raise ReconciliationError(f"the cited run must name its attempt, not {attempt!r}")
    if not isinstance(inputs, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", inputs):
        raise ReconciliationError("the citation has no digest of its inputs")
    if not all(FULL_SHA.fullmatch(str(each)) and each != sha for each in (head, ran)):
        raise ReconciliationError("the cited run must name the earlier commit it ran, and the head it was started for")
    if event not in (EVENT_PUSH, EVENT_PULL_REQUEST) or (ran == head) != (event == EVENT_PUSH):
        raise ReconciliationError(f"a cited run started by {event!r} for {head} did not run {ran}")
    return {**validate_producer(record, workflow=WORKFLOW_CHECKS, sha=head, started_by=event),
            "commit": ran, "run_attempt": attempt, "inputs": inputs}


def bind_cited(citation: dict, run: dict, sha: str) -> dict:
    """The run whose planted-defect shards `sha` cites, held to the checks of a producer of the commit it ran."""
    if not isinstance(citation, dict) or not isinstance(run, dict) or not isinstance(citation.get("cited"), dict):
        raise ReconciliationError("a citation needs its record and the facts of the run it cites")
    if citation.get("commit") != sha:
        raise ReconciliationError(f"the citation is for revision {citation.get('commit')!r}, not {sha!r}")
    cited = citation["cited"]
    if (run.get("id"), run.get("run_attempt"), run.get("head_sha")) != (cited.get("run_id"), cited.get("run_attempt"), cited.get("head")):
        raise ReconciliationError("the facts are of another run, attempt or head than the one cited")
    if run.get("path") != CHECKS_PATH or (run.get("head_branch") == "main") != (run.get("event") == EVENT_PUSH):
        raise ReconciliationError("the cited run is neither the checks workflow on main nor that of a pull request")
    record = {name: run.get(name) for name in ("event", "head_sha", "status", "conclusion", "run_attempt")}
    return validate_cited({**record, "run_id": run["id"], "workflow": WORKFLOW_CHECKS, "commit": cited.get("commit"), "inputs": citation.get("inputs")}, sha)


def bind_producers(*, model: dict, repository: dict, sha: str, artifacts: list[dict],
                   citation: dict | None = None, cited_run: dict | None = None) -> dict:
    """Bind both producers to one revision, and the run one of them cites, or refuse with the mismatch named."""
    bound_model = validate_producer(model, workflow=WORKFLOW_MODELS, sha=sha)
    bound_repository = validate_producer(repository, workflow=WORKFLOW_CHECKS, sha=sha)
    require_unpublished(artifacts, sha)
    binding = {"schema": SCHEMA, "sha": sha, "model": bound_model, "repository": bound_repository}
    if citation is None and cited_run is None:
        return binding
    return {**binding, "cited": bind_cited(citation, cited_run, sha)}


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
    binding = {"schema": SCHEMA, "sha": sha, "model": model, "repository": repository}
    if "cited" not in record:
        return binding
    return {**binding, "cited": validate_cited(record["cited"] if isinstance(record["cited"], dict) else {}, sha)}


def is_protected_reconciler_run(run: object) -> bool:
    """Whether a run record is this repository's reconciler on protected main."""
    return (isinstance(run, dict)
            and run.get("path") == RECONCILER_WORKFLOW
            and run.get("event") in RECONCILER_EVENTS
            and run.get("head_branch") == "main"
            and (run.get("repository") or {}).get("full_name") == REPOSITORY
            and (run.get("head_repository") or {}).get("full_name") == REPOSITORY
            and run.get("status") == "completed"
            and run.get("conclusion") == "success")


def choose_published_trace(artifacts: list[dict], runs: dict, sha: str) -> dict:
    """The one trace of `sha` that the protected reconciler published."""
    if not isinstance(artifacts, list):
        raise ReconciliationError("trace artifacts must be a list of artifact records")
    matches = [artifact for artifact in artifacts
               if isinstance(artifact, dict) and artifact.get("name") == trace_artifact_name(sha)]
    if not matches:
        raise ReconciliationError(f"no trace is published for {sha}")
    for artifact in matches:
        run_id = (artifact.get("workflow_run") or {}).get("id")
        if not is_protected_reconciler_run(runs.get(run_id)):
            raise ReconciliationError(
                f"artifact {artifact.get('id')} for {sha} was not published by the protected reconciler")
    if len(matches) > 1:
        raise ReconciliationError(f"the trace for {sha} was published more than once")
    artifact = matches[0]
    if artifact.get("expired") is not False:
        raise ReconciliationError(f"the trace for {sha} has expired")
    digest = artifact.get("digest")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ReconciliationError(f"the trace for {sha} has no sha256 digest")
    if not isinstance(artifact.get("id"), int) or isinstance(artifact.get("id"), bool):
        raise ReconciliationError(f"the trace for {sha} has no artifact id")
    run = runs[artifact["workflow_run"]["id"]]
    return {"artifact_id": artifact.get("id"), "digest": digest, "run_id": run["id"],
            "run_head_sha": run.get("head_sha"), "event": run["event"]}


def plain_member(name: str) -> bool:
    parts = name.split("/")
    return (bool(name) and "\\" not in name and ":" not in name
            and all(part not in ("", ".", "..") for part in parts))


def unpack_trace(data: bytes, digest: str, out: Path, sha: str) -> None:
    """Write a downloaded trace into a new directory after checking its bytes."""
    if len(data) > MAX_TRACE_BYTES:
        raise ReconciliationError("the downloaded trace is larger than a trace may be")
    if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
        raise ReconciliationError("the downloaded bytes differ from the published digest")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ReconciliationError(f"{out} must be a new or empty directory")
    try:
        files = read_trace_members(data)
    except ReconciliationError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError, ValueError) as error:
        raise ReconciliationError(f"the downloaded trace is not a readable archive: {error}") from error
    try:
        inputs = json.loads(files["inputs.json"])
    except (KeyError, ValueError) as error:
        raise ReconciliationError("the trace has no readable inputs.json") from error
    if not isinstance(inputs, dict) or inputs.get("commit") != sha:
        commit = inputs.get("commit") if isinstance(inputs, dict) else None
        raise ReconciliationError(f"the downloaded artifact is the trace of {commit}, not {sha}")
    # Everything is read and judged before the first byte is written.
    out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        target = out.joinpath(*name.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(content)


def read_trace_members(data: bytes) -> dict[str, bytes]:
    """Every member of a trace archive, judged as a set before anything is written."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > MAX_TRACE_MEMBERS:
            raise ReconciliationError("the trace has more members than a trace may have")
        seen: dict[str, str] = {}
        for member in members:
            if member.orig_filename != member.filename or not plain_member(member.filename):
                raise ReconciliationError(f"trace member {member.orig_filename!r} is not a plain relative path")
            folded = member.filename.casefold()
            if folded in seen:
                raise ReconciliationError(f"trace member {member.filename} is listed more than once")
            seen[folded] = member.filename
            mode = member.external_attr >> 16
            if member.is_dir() or (stat.S_IFMT(mode) and not stat.S_ISREG(mode)):
                raise ReconciliationError(f"trace member {member.filename} is not a regular file")
        for folded, name in seen.items():
            parts = folded.split("/")
            for depth in range(1, len(parts)):
                if "/".join(parts[:depth]) in seen:
                    raise ReconciliationError(f"trace member {name} sits under the file {'/'.join(name.split('/')[:depth])}")
        files, total = {}, 0
        for member in members:
            total += member.file_size
            if total > MAX_TRACE_BYTES:
                raise ReconciliationError("the trace unpacks larger than a trace may be")
            files[member.filename] = archive.read(member)
        return files


def fetch_trace(sha: str, out: Path, *, list_artifacts, get_run, download, is_ancestor) -> dict:
    """Download the protected trace of `sha` into `out`; refuse anything else."""
    if not isinstance(sha, str) or not FULL_SHA.fullmatch(sha):
        raise ReconciliationError("the revision must be a full commit SHA")
    artifacts = list_artifacts(trace_artifact_name(sha))
    run_ids = {(artifact.get("workflow_run") or {}).get("id") for artifact in artifacts
               if isinstance(artifact, dict) and artifact.get("name") == trace_artifact_name(sha)}
    runs = {run_id: get_run(run_id) for run_id in run_ids if isinstance(run_id, int)}
    chosen = choose_published_trace(artifacts, runs, sha)
    if not isinstance(chosen["run_head_sha"], str) or not is_ancestor(sha, chosen["run_head_sha"]):
        raise ReconciliationError(f"{sha} was not part of the reconciler run that published its trace")
    if not is_ancestor(sha, "origin/main"):
        raise ReconciliationError(f"{sha} is not on origin/main; fetch first")
    unpack_trace(download(chosen["artifact_id"]), chosen["digest"], out, sha)
    return chosen


def github_api(path: str) -> bytes:
    """The host's answer. It gives up on a question that takes it about ten seconds, and it can break off. Then it is asked twice more. What it
    refuses, it would refuse again."""
    for pause in (2, 10, None):
        try:
            done = subprocess.run(["gh", "api", "--hostname", "github.com", f"repos/{REPOSITORY}/{path}"], capture_output=True, timeout=300, check=False)
        except (OSError, subprocess.SubprocessError) as error:
            raise ReconciliationError(f"GitHub could not be asked for {path}: {error}") from error
        if done.returncode == 0:
            return done.stdout
        said = done.stderr.decode("utf-8", "replace").strip()[-300:]
        if pause is None or re.search(r"\bHTTP 4\d\d\b", said):
            break
        time.sleep(pause)
    raise ReconciliationError(f"GitHub could not be asked for {path}: {said}")


def git_is_ancestor(commit: str, of: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", commit, of],
                          capture_output=True).returncode == 0


def fetch_command(args: argparse.Namespace) -> int:
    def list_artifacts(name):
        payload = json.loads(github_api(f"actions/artifacts?name={name}&per_page=100"))
        if len(payload["artifacts"]) != payload["total_count"]:
            raise ReconciliationError("the artifact listing is incomplete")
        return payload["artifacts"]

    def get_run(run_id):
        return json.loads(github_api(f"actions/runs/{run_id}"))

    def download(artifact_id):
        return github_api(f"actions/artifacts/{artifact_id}/zip")

    chosen = fetch_trace(args.sha, args.out, list_artifacts=list_artifacts, get_run=get_run,
                         download=download, is_ancestor=git_is_ancestor)
    print(f"trace of {args.sha} from reconciler run {chosen['run_id']} ({chosen['event']}), "
          f"{chosen['digest']}, written to {args.out}")
    return 0


def load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ReconciliationError(f"cannot read {path}: {error}") from error


def bind_command(args: argparse.Namespace) -> int:
    model = load_json(args.model_run)
    repository = load_json(args.repository_run)
    artifacts = load_json(args.trace_artifacts)
    citation, cited_run = (load_json(path) if path else None for path in (args.citation, args.cited_run))
    binding = bind_producers(model=model, repository=repository, sha=args.commit, artifacts=artifacts,
                             citation=citation, cited_run=cited_run)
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
    bind.add_argument("--citation", type=Path, help="the citation of the Repository run, if it cites another")
    bind.add_argument("--cited-run", type=Path, help="the facts of the cited run, from cite_run.py recheck")
    bind.set_defaults(func=bind_command)
    check_trace = subparsers.add_parser("check-trace", help="refuse when a trace is already published")
    check_trace.add_argument("--sha", required=True)
    check_trace.add_argument("--trace-artifacts", type=Path, required=True)
    check_trace.set_defaults(func=check_trace_command)
    fetch = subparsers.add_parser("fetch", help="download the trace the protected reconciler published")
    fetch.add_argument("--sha", required=True)
    fetch.add_argument("--out", type=Path, required=True)
    fetch.set_defaults(func=fetch_command)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ReconciliationError as error:
        print(f"trace reconciliation refused: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
