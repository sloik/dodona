"""Run this site's resumable queue executor.

    python .github/site/queue_session.py SITE.json
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import canonical  # noqa: E402
import host  # noqa: E402
from kernel_executor import argv_of, tools_ran  # noqa: E402


def local_user_ids() -> tuple[int, int] | None:
    if sys.platform == "linux":
        return os.getuid(), os.geteuid()
    return None


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"repeated queue response key {key!r}")
        result[key] = value
    return result



def queue_response(command: tuple[str, str, str], *args: str) -> tuple[dict | None, str]:
    environment = {key: value for key, value in os.environ.items()
                   if key not in {"TLA_QUEUE_HOST", "TLA_QUEUE_SOCKET"}}
    try:
        answer = subprocess.run([*command, *args], env=environment,
                                capture_output=True, timeout=15, check=False)
        if answer.returncode:
            if answer.returncode == 75 and answer.stderr.rstrip(b"\r\n") == (
                b"tla-queue: request key already binds different inputs; no local execution fallback"
            ):
                return None, "submission-conflict"
            return None, "unavailable"
        row = json.loads(answer.stdout, object_pairs_hook=unique_object)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None, "unavailable"
    return (row, "") if isinstance(row, dict) else (None, "unavailable")


def submit_bundle(command: tuple[str, str, str], project: str, bundle: Path,
                  timeout: int, worker: tuple[str, ...], key: str) -> dict:
    match = re.fullmatch(r"sha256:([0-9a-f]{64})", key)
    if match is None:
        return {"code": "unavailable"}
    request_key = match[1]
    row, error = queue_response(command, "submit", "--project", project, "--source", str(bundle),
                                "--request-key", request_key, "--output", "out", "--timeout", str(timeout),
                                "--", *worker)
    if row is None:
        return {"code": error}
    job = row.get("job")
    if (row.get("request_key") != request_key or not isinstance(job, str)
            or re.fullmatch(r"[0-9a-f]{32}", job) is None or row.get("job_id") != job):
        return {"code": "unavailable"}
    return {"body": {"handle": job}}


def enroll(command: tuple[str, str, str], enrollment: dict[str, str]) -> str | None:
    """Return the identity of the registered job's namespace for its local owner."""
    ids = local_user_ids()
    if ids is None or ids[0] != ids[1] or ids[0] <= 0:
        return None
    if len(command) != 3 or command[1] != "--socket" or not all(command):
        return None
    if (set(enrollment) != {"id", "project", "digest"}
            or not all(isinstance(value, str) for value in enrollment.values())
            or not re.fullmatch(r"[0-9a-f]{32}", enrollment["id"])
            or not re.fullmatch(r"[0-9a-f]{64}", enrollment["digest"])
            or not enrollment["project"]):
        return None
    row, _ = queue_response(command, "status", enrollment["id"])
    if (row is None or type(row.get("uid")) is not int or row["uid"] != ids[0]
            or any(row.get(key) != value for key, value in enrollment.items())):
        return None
    return canonical.identity({**enrollment, "uid": ids[0]})


TERMINAL_LOSS = {"failed", "cancelled", "timed_out", "resource_exhausted", "interrupted"}


def owns_job(row: dict | None, handle: str, project: str, owner: int) -> bool:
    return (row is not None and row.get("id") == handle and row.get("project") == project
            and type(row.get("uid")) is int and row["uid"] == owner)


def recover_bundle(command: tuple[str, str, str], project: str, handle: str,
                   destination: Path, *, cancel: bool = False) -> dict:
    unavailable = {"code": "unavailable"}
    ids = local_user_ids()
    if (ids is None or ids[0] != ids[1] or ids[0] <= 0
            or not isinstance(handle, str) or re.fullmatch(r"[0-9a-f]{32}", handle) is None):
        return unavailable
    row, _ = queue_response(command, "status", handle)
    if not owns_job(row, handle, project, ids[0]):
        return unavailable
    if cancel and row.get("status") in ("queued", "running"):
        row, _ = queue_response(command, "cancel", handle)
        if not owns_job(row, handle, project, ids[0]):
            return unavailable
    state = row.get("status")
    if state in ("queued", "running"):
        return {"body": {"state": "running"}}
    if isinstance(state, str) and state in TERMINAL_LOSS:
        return {"body": {"state": "lost", "handle": handle}}
    if state != "completed" or "outputs_expired" in row or type(row.get("native_exit")) is not int or row["native_exit"] != 0:
        return unavailable
    for name in ("request_key", "digest"):
        if not isinstance(row.get(name), str) or re.fullmatch(r"[0-9a-f]{64}", row[name]) is None:
            return unavailable
    fetched, _ = queue_response(command, "result", "--fetch", str(destination), handle)
    if not owns_job(fetched, handle, project, ids[0]) or "outputs_expired" in fetched:
        return unavailable
    fields = ("digest", "request_key", "status", "native_exit")
    if any(fetched.get(name) != row[name] or type(fetched.get(name)) is not type(row[name]) for name in fields):
        return unavailable
    return row


def requested_tools() -> tuple[list[dict], dict]:
    tools, pins = host.lock_tools()
    return [{"name": tool["name"], "digest": tool["digest"]} for tool in tools], pins


def stage_bundle(root: Path, bundle: Path, where: dict, request_key: str, run: dict) -> None:
    tools, pins = requested_tools()
    if not host.description_has_its_shape(run) or run["tools"] != tools or run["outputs"]:
        raise host.Refused("run-unavailable")
    named = {item["path"]: item["identity"] for item in run["inputs"]}
    if len(named) != len(run["inputs"]):
        raise host.Refused("duplicate-input")
    host.check_run_description(run, {"tools": tools}, named,
                               {item["name"]: item["digest"] for item in tools}, host.PLATFORM)
    if re.fullmatch(r"[0-9a-f]{64}", request_key) is None:
        raise host.Refused("bad-submission-key")
    argv = argv_of(run, where)
    if argv is None:
        raise host.Refused("run-unavailable")
    name = f"runs/{request_key}"
    cwd = (PurePosixPath(name) / run.get("cwd", ".")).as_posix()
    for path, digest in named.items():
        if not host.plain_file(root, path):
            raise host.Refused("run-input-unreadable")
        content = (root / path).read_bytes()
        if "sha256:" + hashlib.sha256(content).hexdigest() != digest:
            raise host.Refused("identity-mismatch")
        copied = bundle / name / path
        copied.parent.mkdir(parents=True, exist_ok=True)
        copied.write_bytes(content)
    if not (bundle / cwd).is_dir():
        raise host.Refused("run-directory-unavailable")
    case = {"name": name, "cwd": cwd, "argv": argv}
    if "wall_ms" in run.get("limits", {}):
        case["wall_ms"] = run["limits"]["wall_ms"]
    versions = sorted({where[pin["file"]] for pin in pins.values() if pin.get("floor") and pin["file"] in where})
    manifest = {"out": "out", "cases": [case], "measure": sorted(set(where.values())), "versions": versions}
    (bundle / "manifest.json").write_text(canonical.encode(manifest), encoding="utf-8")
    (bundle / "run.json").write_text(canonical.encode(run), encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("batch_driver.py"), bundle / "batch_driver.py")


def finished_report(root: Path, fetched: Path, where: dict, request_key: str, handle: str) -> dict:
    if re.fullmatch(r"[0-9a-f]{64}", request_key) is None or re.fullmatch(r"[0-9a-f]{32}", handle) is None:
        raise host.Refused("bad-queue-identity")
    output = fetched / "out"
    case = f"runs/{request_key}"
    required = ("complete.json", "platform.json", "measured.json", "versions.json", f"{case}.exit", f"{case}.txt")
    if not all(host.plain_file(output, name) for name in required):
        raise host.Refused("unfinished-queue-report")
    marker, measured, versions = (host.job_says(output, name) for name in ("complete.json", "measured.json", "versions.json"))
    ran_on = host.where_it_ran(output)
    if marker != {"cases": [case]} or None in (ran_on, measured, versions):
        raise host.Refused("unfinished-queue-report")
    status = (output / f"{case}.exit").read_text(encoding="ascii")
    end = "timed-out" if status == "timed-out" else "exited"
    if end == "exited" and re.fullmatch(r"-?(0|[1-9][0-9]{0,8})", status) is None:
        raise host.Refused("unfinished-queue-report")
    printed = (output / f"{case}.txt").read_bytes()
    kept = root / "out" / "session-runs"
    if kept.resolve() != root.resolve() / "out" / "session-runs":
        raise host.Refused("bad-capture-directory")
    kept.mkdir(parents=True, exist_ok=True)
    capture = kept / f"{handle}.txt"
    fd, pending = tempfile.mkstemp(dir=kept)
    temporary = Path(pending)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(printed)
        temporary.replace(capture)
    finally:
        temporary.unlink(missing_ok=True)
    tools, pins = requested_tools()
    result = {"handle": handle, "platform": ran_on,
              "tools_ran": tools_ran({"tools": tools}, pins,
                                     {file: measured.get(path) for file, path in where.items()},
                                     {file: versions.get(path) for file, path in where.items()}),
              "isolation": "best-effort", "outputs": [], "end": end,
              "captured_output": {"path": capture.relative_to(root).as_posix(),
                                  "identity": "sha256:" + hashlib.sha256(printed).hexdigest()}}
    if end == "exited":
        result["exit_status"] = int(status)
    return result


def answer_request(root: Path, site: dict, settings: dict, command: tuple[str, str, str], body: dict) -> dict:
    project = settings["enrollment"]["project"]
    with tempfile.TemporaryDirectory(prefix="dodona-queue-session-") as directory:
        work = Path(directory)
        operation = body.get("op")
        if operation == "submit":
            key = body.get("key")
            if not isinstance(key, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", key) is None:
                return {"code": "unavailable"}
            stage_bundle(root, work, site["tool_files"], key[7:], body.get("run"))
            worker = (settings["worker_python"], "-I", "batch_driver.py", "manifest.json", host.platform_name())
            return submit_bundle(command, project, work, site.get("batch_timeout_seconds", 3600), worker, key)
        if operation not in ("poll", "cancel"):
            return {"code": "unsupported"}
        handle = body.get("handle")
        fetched = work / "fetched"
        reply = recover_bundle(command, project, handle, fetched, cancel=operation == "cancel")
        if "status" not in reply:
            return reply
        report = finished_report(root, fetched, site["tool_files"], reply["request_key"], handle)
        return {"body": {"state": "finished", "report": report}}


def serve(root: Path, site: dict, settings: dict, command: tuple[str, str, str],
          identity: str, incoming, outgoing) -> None:
    manifest = {"protocol": "0.2", "name": "dodona.queue-session", "version": "0.1.0",
                "capabilities": [{"capability": "run.submit"}], "tools": [], "trusted_base": [],
                "x-run-submit-store": identity}
    line = incoming.readline(host.MAX_LINE + 1)
    if len(line) > host.MAX_LINE:
        raise host.Refused("too-long")
    first = host.strict_load(line)
    if (not isinstance(first, dict) or first.get("type") != "hello"
            or not isinstance(first.get("protocol"), list) or "0.2" not in first["protocol"]
            or not isinstance(first.get("echo"), str)):
        raise host.Refused("bad-hello")
    send(outgoing, {"type": "manifest", "echo": first["echo"], "manifest": manifest})
    while raw := incoming.readline(host.MAX_LINE + 1):
        if len(raw) > host.MAX_LINE:
            raise host.Refused("too-long")
        message = host.strict_load(raw)
        if not isinstance(message, dict):
            raise host.Refused("bad-session-request")
        if message.get("type") == "shutdown":
            return
        if message.get("type") != "request" or not isinstance(message.get("id"), str):
            raise host.Refused("bad-session-request")
        ident = message["id"]
        capability = message.get("capability")
        if capability != "run.submit" or not isinstance(message.get("body"), dict):
            reply = {"code": "unsupported"}
        else:
            try:
                reply = answer_request(root, site, settings, command, message["body"])
            except (OSError, ValueError, host.Refused):
                reply = {"code": "unavailable"}
        if "code" in reply:
            code = reply["code"]
            send(outgoing, {"type": "error", "id": ident, "code": code, "detail": code})
        else:
            send(outgoing, {"type": "result", "id": ident, "capability": capability, **reply})


def send(stream, message: dict) -> None:
    stream.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
    stream.flush()


def main() -> int:
    try:
        site = host.strict_load(Path(sys.argv[1]).read_bytes())
        settings = site["queue_session"]
        command = (settings["client"], "--socket", settings["socket"])
        if not all(isinstance(item, str) and item for item in (*command, settings["worker_python"])):
            raise ValueError("the queue session's commands need local configuration")
        identity = enroll(command, settings["enrollment"])
        if identity is None:
            raise ValueError("the queue session's enrolled namespace is unavailable")
        serve(Path.cwd(), site, settings, command, identity, sys.stdin.buffer, sys.stdout.buffer)
    except (IndexError, KeyError, OSError, TypeError, ValueError, host.Refused) as exc:
        print(f"queue session refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
