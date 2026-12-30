"""The reference for a kernel's `run` command (decision 0034). Stage-0 helper.

    python tools/project_run.py [--kernel CMD...] < INPUT.json

It follows conformance/README.md, "How a project's run is judged": the status command's steps 1 to 9 (done by
tools/project_status.py, with the sessions of bindings that check kept open), then a plan of what has no current
result, checks through those same sessions with their runs sent to the site's executor in batches, the verdicts
appended to the ledger, and the status report made again from what the ledgers now hold, with counts and why a check
gave no verdict. Like the status reference it holds no status rules: the plan reads whether a record counts as the
status rules define it, and the report comes from a kernel's `scenario`.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import queue
import re
import subprocess
import sys
import threading
import time
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import host  # noqa: E402
import ledger  # noqa: E402
import project_status as ps  # noqa: E402
import provider_host  # noqa: E402
from project_status import Stop  # noqa: E402

VERDICTS = ("passed", "failed", "error", "unavailable", "unsupported")
# Reasons that say the session itself can no longer be trusted: the whole run is refused, nothing is recorded.
# `teardown` (decision 0051: a host could not confirm a session's processes gone) is listed deliberately, as a fault
# on the host's side that can be tried again. This host never gives it: it ends a process group or a job in one step
# and has no process table to read (provider_host.Tree.end).
SESSION_REASONS = {"deadline", "closed", "framing", "too-long", "encoding", "malformed", "not-an-integer", "duplicate-key",
                   "too-deep", "wrong-id", "wrong-capability", "unexpected", "provider-error", "teardown"}
LOCK_WAIT_S = 60


def same_name(a: str, b: str) -> bool:
    """Whether two relative paths could name one file on a disk that ignores case or Unicode normalization."""
    fold = lambda s: unicodedata.normalize("NFC", unicodedata.normalize("NFC", s).casefold())
    return fold(a) == fold(b)


def check_run_input(asked) -> None:
    """The fields a run adds to the status command's input, checked in step 1 before anything is started."""
    if not isinstance(asked, dict):
        return  # the status command's own check refuses it
    rel, owner = asked.get("ledger"), asked.get("owner_ledger")
    listed = asked.get("ledgers") if isinstance(asked.get("ledgers"), list) else []
    # Compared as a disk that ignores case and Unicode normalization would: there Records/owner.ledger is the owner's.
    if not ps.relpath_ok(rel) or rel not in listed or (isinstance(owner, str) and same_name(rel, owner)):
        raise Stop("bad-input", "ledger must be a relative path listed among ledgers, and not the owner's ledger")
    # An entry holds no time, so the ledger read last counts as the latest, and what this run says has to be in it (decision 0080).
    if listed.index(rel) != len(listed) - 1:
        raise Stop("bad-input", "ledger must stand once in ledgers, at the end: the last one read says what happened last")
    executor = asked.get("executor")
    if not ps.command_ok(executor):
        raise Stop("bad-input", "executor must be a non-empty list of strings, none holding a NUL")
    for field in ("output_reader", "ledger_writer"):
        if field in asked and not ps.command_ok(asked[field]):
            raise Stop("bad-input", f"{field} must be a non-empty list of strings, none holding a NUL")
    if "batch_wait_floor_ms" in asked:
        floor = asked["batch_wait_floor_ms"]
        if type(floor) is not int or not 1 <= floor <= 86_400_000:
            raise Stop("bad-input", "batch_wait_floor_ms must be an integer from 1 to 86400000")
    if "submission_executor" in asked:
        identity = asked["submission_executor"]
        if not isinstance(identity, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", identity) is None:
            raise Stop("bad-input", "submission_executor must be a SHA-256 identity")
    retries = asked.get("check_retries", 0)
    if type(retries) is not int or not 0 <= retries <= 8:
        raise Stop("bad-input", "check_retries must be an integer from 0 to 8")
    if "transcript" in asked and (not ps.relpath_ok(asked["transcript"])
                                  or any(isinstance(x, str) and same_name(asked["transcript"], x)
                                         for x in [*listed, *[l + ".lock" for l in [*listed, owner] if isinstance(l, str)], owner, asked.get("project")])):
        raise Stop("bad-input", "transcript, where given, is a relative path that is no ledger, no ledger's lock and not the project file")
    # A disk that drops a trailing dot or space (decision 0009) takes records/owner.ledger. for records/owner.ledger,
    # which no comparison of names above sees. Read from the strings alone, before anything on disk is looked at.
    operands = [rel, owner] + ([asked["transcript"], *listed, asked.get("project")] if "transcript" in asked else [])
    if any(ps.relpath_ok(x) and any(seg.endswith((".", " ")) for seg in x.split("/")) for x in operands):
        raise Stop("bad-input", "no segment of a path a run writes, or compares with one, ends in a dot or a space")
    root = pathlib.Path(asked["root"]) if isinstance(asked.get("root"), str) else None
    if root is None or not ps.is_dir(root):
        return
    problem = ledger_destination_problem(root, rel, owner)
    if problem is not None:
        raise Stop("bad-input", problem)
    if "transcript" in asked:
        where = root / asked["transcript"]
        parent = asked["transcript"].rpartition("/")[0]
        if os.path.lexists(where) or not ps.reached_without_link(root, asked["transcript"]) \
                or not (parent == "" or (ps.is_dir(where.parent) and not where.parent.is_symlink())):
            raise Stop("bad-input", "transcript must be a new file in a folder that is there, reached without a link")


def ledger_destination_problem(root: pathlib.Path, rel: str, owner: str | None) -> str | None:
    if not ps.reached_without_link(root, rel):
        return "the ledger a run appends to is reached without a link"
    if isinstance(owner, str) and ps.relpath_ok(owner) and ps.ledger_state(root, rel) == "present" \
            and ps.ledger_state(root, owner) == "present" and ps.same_file(root / rel, root / owner):
        return "ledger is the owner's ledger"
    return None



def counting(entries: list[dict], name: str, preimage: dict, writer: str, platform: str) -> list[dict]:
    """The records that count for the obligation now, as the status rules say: evidence that is a record, is not
    rejected, names the obligation, was written by this writer on this platform under the current key."""
    key = canonical.identity(preimage)
    found = []
    for e in entries:
        body = e.get("body")
        if e.get("kind") != "evidence" or not isinstance(body, dict):
            continue
        if body.get("verdict") not in ("passed", "failed") or not all(isinstance(body.get(k), str) for k in ("obligation", "platform", "writer", "core_key")) \
                or not isinstance(body.get("preimage"), dict):
            continue
        if body["verdict"] == "passed" and "reach" in body and not (isinstance(body["reach"], dict) and body["reach"].get("finished") is True):
            continue  # a pass that does not say its search was finished (decision 0080)
        try:
            if canonical.identity(body["preimage"]) != body["core_key"]:
                continue  # rejected: its key is not its own preimage's
        except Exception:  # noqa: BLE001 - a preimage the encoding refuses is rejected too
            continue
        if body["obligation"] == name and body["writer"] == writer and body["platform"] == platform and body["core_key"] == key:
            found.append(body)
    return found


def settled(results: list[dict], minimum) -> bool:
    """Whether these results leave nothing to check. Decision 0094, rule 6: passes that are all below the policy's
    isolation minimum do; a failure never does."""
    return any(body["verdict"] == "failed" or ps.isolation_rank(body.get("isolation")) >= ps.isolation_rank(minimum) for body in results)


def stable_reason(reason) -> bool:
    return isinstance(reason, str) and re.fullmatch(r"[a-z][a-z0-9-]*", reason) is not None


# What an entry holds that says why a check has no verdict (decisions 0042 and 0080), and what one of them is about.
SUBJECT = ("obligation", "core_key", "writer", "platform")
EXPLAINS = {"unsupported": {*SUBJECT, "preimage", "reason"}, "undecided": {*SUBJECT, "preimage", "reason", "outcome", "by"}}


def latest_explanation(entries: list[dict], about: dict) -> dict | None:
    """The last entry of either kind for the obligation, key, writer and platform of `about`, or None. One of another
    shape, or under a key that is not its own preimage's, explains nothing."""
    for entry in reversed(entries):
        kind, body = entry.get("kind"), entry.get("body")
        if kind not in EXPLAINS or not isinstance(body, dict) or set(body) != EXPLAINS[kind]:
            continue
        if any(body[field] != about[field] for field in SUBJECT) or not stable_reason(body["reason"]) or not isinstance(body["preimage"], dict):
            continue
        if kind == "undecided" and (body["outcome"] not in ("error", "unavailable") or body["by"] not in ("host", "provider")):
            continue
        try:
            if canonical.identity(body["preimage"]) == body["core_key"]:
                return entry
        except ValueError:
            continue
    return None


def unsupported_for(entries: list[dict], name: str, preimage: dict, writer: str, platform: str) -> bool:
    """A check is left out of a run only while the last word on it is that it is not supported."""
    last = latest_explanation(entries, {"obligation": name, "core_key": canonical.identity(preimage), "writer": writer, "platform": platform})
    return last is not None and last["kind"] == "unsupported"


def already_said(entries: list[dict], kind: str, body: dict) -> bool:
    """Whether the last entry on this check says the same: a repeat would tell nothing new (decision 0080)."""
    last = latest_explanation(entries, body)
    return last is not None and last["kind"] == kind and all(last["body"].get(field) == body.get(field) for field in ("outcome", "reason", "by"))



def dispatched_requests(batch: list[dict]) -> list[dict]:
    return [{key: item[key] for key in ("number", "run_key", "run")} for item in batch]


def run_batch(root: pathlib.Path, executor: list[str], batch: list[dict], *, floor_ms: int = 0):
    """The executor's answer to one batch: a dict of reports by run_key; 'unavailable'; 'timed-out'; or 'mismatch'."""
    payload = json.dumps({"runs": dispatched_requests(batch)},
                         ensure_ascii=False).encode("utf-8") + b"\n"
    walls = [r["run"].get("limits", {}).get("wall_ms") if isinstance(r["run"].get("limits"), dict) else None for r in batch]
    # The site floor can extend the wait promised by the longest run plus 60 seconds.
    wait = 86_400
    if all(type(w) is int for w in walls):
        longest = max(0, *walls)
        wait = min(max(longest + 60_000, floor_ms), 86_400_000) / 1000
    try:
        tree = host.Session._start(executor, root)  # in root, in a process group or job of its own
    except OSError:
        return "unavailable"
    try:
        out = host.exchange_capped(tree.proc, payload, wait)
    except host.Oversized:
        return "mismatch"  # an answer longer than the cap is broken, not missing: every check in the batch is error
    except subprocess.TimeoutExpired:
        return "timed-out"
    except OSError:
        return "unavailable"
    finally:
        tree.end()  # everything the executor started is gone when it returns
    # The answer is the first line, ended by a line feed alone, as a host reads an executor's report.
    if tree.proc.returncode != 0 or b"\n" not in out:
        return "unavailable"
    line = out.split(b"\n", 1)[0]
    if line.endswith(b"\r") or line.startswith(b"\xef\xbb\xbf"):
        return "unavailable"
    try:
        answer = host.strict_load(line)
    except host.Refused:
        return "unavailable"
    if not isinstance(answer, dict) or answer.get("ended") is not True or not isinstance(answer.get("reports"), list):
        return "unavailable"
    reports = {}
    wanted = {r["run_key"] for r in batch}
    for item in answer["reports"]:
        key = item.get("run_key") if isinstance(item, dict) else None
        if not isinstance(key, str) or key not in wanted or key in reports or "report" not in item:
            return "mismatch"
        reports[key] = item["report"]  # read as the host checks read a report, for its own check alone
    return reports


def packed_records(data: bytes, records: list[tuple[str, dict]]) -> tuple[int, bytes]:
    read = ledger.read_bytes(data)
    keep = data.rfind(b"\n") + 1
    previous = None
    if read["entries"]:
        last = data[:keep - 1].rsplit(b"\n", 1)[-1]
        previous = canonical.identity(host.strict_load(last.split(b" ", 3)[3]))
    lines = bytearray()
    retained = None
    for kind, body in records:
        if kind == "sample-assignment":
            if retained is None:
                retained = {canonical.identity(entry["body"]) for entry in read["entries"] if entry["kind"] == "sample-assignment"}
            identity = canonical.identity(body)
            if identity in retained:
                continue
            retained.add(identity)
        if kind in EXPLAINS and already_said(read["entries"], kind, body):
            continue
        entry = {"previous": previous, "kind": kind, "body": body}
        raw = canonical.encode(entry).encode("utf-8")
        lines.extend(b"dodona1 %d %s " % (len(raw), hashlib.sha256(raw).hexdigest().encode("ascii")) + raw + b"\n")
        previous = canonical.identity(entry)
    return keep, bytes(lines)


def existing_bytes(path: pathlib.Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def append_recoverable(root, rel, records, check_write, command, deadline_s):
    tree = provider_host.Tree(command, cwd=root)
    child = tree.proc
    lines = queue.Queue()
    reading = threading.Thread(target=provider_host.read_lines, args=(child.stdout, 4096, lines), daemon=True)
    logging = threading.Thread(target=provider_host.drain,
                               args=(child.stderr, 0, {"bytes": 0, "kept": b"", "truncated": False}), daemon=True)
    reading.start()
    logging.start()

    def send(message, until, payload=None):
        data = json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
        failure = []

        def write():
            try:
                child.stdin.write(data)
                if payload is not None:
                    child.stdin.write(payload)
                    child.stdin.close()
                else:
                    child.stdin.flush()
            except (OSError, ValueError) as err:
                failure.append(err)

        sender = threading.Thread(target=write, daemon=True)
        sender.start()
        sender.join(max(0, until - time.monotonic()))
        if sender.is_alive():
            raise TimeoutError("deadline")
        if failure:
            raise OSError("the ledger writer closed its input")

    def read(until):
        try:
            kind, raw = lines.get(timeout=max(0, until - time.monotonic()))
        except queue.Empty as err:
            raise TimeoutError("deadline") from err
        if kind != "line" or raw.startswith(b"\xef\xbb\xbf") or raw.endswith(b"\r"):
            raise OSError("the ledger writer gave no valid reply")
        answer = host.strict_load(raw)
        if not isinstance(answer, dict):
            raise OSError("the ledger writer gave an unexpected reply")
        return answer

    sent_commit = False
    try:
        until = time.monotonic() + LOCK_WAIT_S + deadline_s
        send({"type": "open", "ledger": rel, "wait_ms": LOCK_WAIT_S * 1000}, until)
        opened = read(until)
        if opened.get("type") != "held":
            raise OSError(f"the ledger writer did not take the lock ({opened.get('reason', opened.get('type'))})")
        check_write()
        data = existing_bytes(root / rel)
        snapshot = "sha256:" + hashlib.sha256(data).hexdigest()
        if opened.get("snapshot") != snapshot:
            raise OSError("the host and writer read different ledger bytes")
        _, payload = packed_records(data, records)
        if not payload:
            return
        until = time.monotonic() + deadline_s
        sent_commit = True
        send({"type": "commit", "snapshot": snapshot, "bytes": len(payload)}, until, payload)
        reply = read(until)
        if reply == {"type": "committed"}:
            return
        if reply.get("type") == "refused" and isinstance(reply.get("reason"), str) and reply["reason"] != "unconfirmed":
            sent_commit = False
            raise OSError(f"the ledger writer refused the append ({reply['reason']})")
        raise OSError("the ledger writer did not confirm the append")
    except (OSError, host.Refused, ledger.Corrupt) as err:
        detail = f"the append is unconfirmed ({err})" if sent_commit else str(err)
        raise Stop("ledger-not-written", f"{rel}: {detail}") from None
    finally:
        tree.end()
        reading.join(timeout=1)
        logging.join(timeout=1)
        for stream in (child.stdin, child.stdout, child.stderr):
            stream.close()


def append(root: pathlib.Path, rel: str, records: list[tuple[str, dict]], *, check_write=None) -> None:
    """Append evidence and scheduling entries as ledger-append does: take the lock (waiting up to a minute), cut a torn ending, then
    append one line per entry after the last and write it to disk, and release the lock."""
    if check_write is not None:
        check_write()
    path = root / rel
    lock = path.with_name(path.name + ".lock")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        raise Stop("ledger-not-written", f"{rel}: {err}") from None
    deadline = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):
            if time.monotonic() >= deadline:
                raise Stop("ledger-not-written", f"{rel}: its lock was held for a minute") from None
            time.sleep(0.2)
        except OSError as err:
            raise Stop("ledger-not-written", f"{rel}: {err}") from None
    try:
        if check_write is not None:
            check_write()
        try:
            keep, lines = packed_records(existing_bytes(path), records)
            if not lines:
                return
        except ledger.Corrupt:
            raise Stop("ledger-not-written", f"{rel} is corrupt") from None
        with open(path, "r+b" if path.exists() else "wb") as f:
            f.truncate(keep)  # a torn ending is cut before anything is appended
            f.seek(keep)
            f.write(lines)
            f.flush()
            os.fsync(f.fileno())
    except OSError as err:
        raise Stop("ledger-not-written", f"{rel}: {err}") from None
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def append_project(asked: dict, root: pathlib.Path, records: list[tuple[str, dict]]) -> None:
    if not records:
        return
    rel = asked["ledger"]

    def check_write():
        problem = ledger_destination_problem(root, rel, asked.get("owner_ledger"))
        if problem is not None:
            raise Stop("ledger-not-written", problem)

    check_write()
    writer = asked.get("ledger_writer")
    if writer is None:
        append(root, rel, records, check_write=check_write)
    else:
        try:
            append_recoverable(root, rel, records, check_write, writer, asked["site"]["deadline_ms"] / 1000)
        except OSError as err:
            raise Stop("ledger-not-written", f"{rel}: {err}") from None


def prepare_submissions(asked: dict, root: pathlib.Path, batch: list[dict]) -> None:
    executor = asked.get("submission_executor")
    if executor is None:
        return
    records = []
    for request in dispatched_requests(batch):
        binding = {"executor": executor, "request_identity": canonical.identity(request)}
        records.append(("submission", dict(binding, phase="prepared", run_key=request["run_key"],
                                           submission_key=canonical.identity(binding))))
    append_project(asked, root, records)


def scenario_report(kernel: list[str], judged: dict) -> dict:
    answer = subprocess.run(kernel + ["scenario"], input=json.dumps(judged).encode("utf-8"),
                            capture_output=True, check=True)
    return json.loads(answer.stdout)["results"][-1]


def planned_samples(report: dict) -> dict:
    planned = {}
    for intent in sorted(report["intents"], key=ps.sort_key):
        criteria = report["intents"][intent].get("varying_samples", {})
        for criterion in sorted(criteria, key=ps.sort_key):
            for name, sample in criteria[criterion].items():
                if sample["verdict"] != "pending" or sample["target"] is None or name in planned:
                    continue
                slot = 1
                for done in sample["completed"]:
                    if done != slot:
                        break
                    slot += 1
                planned[name] = {"target": sample["target"], "slot": slot}
    return planned


def checking_session(name: str):
    """The session that checks this obligation: its binding's, kept open since step 5, if the binding lists the capability under which
    this kind is checked and the provider offers it (decision 0100 rule 1). Otherwise None, and always for a build."""
    enumerated = ps.ENUMERATED[name]
    binding, capability = enumerated["binding"], host.CHECKED_UNDER.get(enumerated["item"]["kind"])
    session = ps.KEEP_OPEN.get(binding["name"])
    if session is None or capability not in binding["capabilities"]:
        return None
    offered = {c.get("capability") for c in session.manifest.get("capabilities", []) if isinstance(c, dict)}
    return session if capability in offered else None


def book_samples(asked: dict, root: pathlib.Path, plan: list[str], samples: dict, writer: str) -> dict:
    if not samples:
        return {}
    assignments, records = {}, []
    for name in plan:
        if name not in samples or checking_session(name) is None:
            continue
        body = dict(samples[name], writer=writer)
        identity = canonical.identity(body)
        records.append(("sample-assignment", body))
        assignments[name] = identity
    append_project(asked, root, records)
    return assignments


def run(asked, kernel: list[str] | None = None) -> dict:
    check_run_input(asked)
    ps.ENUMERATED.clear()
    ps.KEEP_OPEN = {}
    reader = None
    try:
        if isinstance(asked, dict) and "output_reader" in asked and isinstance(asked.get("root"), str):
            try:
                reader = host.DirectoryReader(asked["output_reader"], pathlib.Path(asked["root"]))
            except (OSError, host.Refused) as err:
                raise Stop("output-reader-not-ready", "the configured backend did not open the project root") from err
        return run_with_sessions(asked, reader, kernel)
    finally:
        try:
            for sess in ps.KEEP_OPEN.values():
                sess.close()
        finally:
            ps.KEEP_OPEN = None
            if reader is not None:
                reader.close()


def run_with_sessions(asked, reader: host.DirectoryReader | None, kernel: list[str] | None = None) -> dict:
    # Steps 1 to 9 keep checking sessions open. Ledger doubts come from the final reread.
    out = ps.run(asked, include_ledger_doubts=False)
    root, site = pathlib.Path(asked["root"]), asked["site"]
    judged = out["judged"]
    entries = [s["do"]["append"] for s in judged["steps"] if "append" in s["do"]]
    writer, platform = judged["self"]["writer"], judged["self"]["platform"]
    names = sorted(judged["obligations"], key=lambda n: (ps.sort_key(ps.ENUMERATED[n]["binding"]["name"]), ps.sort_key(n)))
    has_samples = any("varying" in criterion for intent in judged["intents"].values() for criterion in intent["criteria"].values())
    samples = planned_samples(scenario_report(kernel, judged)) if kernel and has_samples else {}
    minimum = judged["policy"].get("min_isolation")
    # Step 10: a result that counts goes before a scheduling note, so only a check without one is left out for its note.
    plan = []
    reused = known_unsupported = 0
    for name in names:
        preimage = judged["obligations"][name]["preimage"]
        results = counting(entries, name, preimage, writer, platform)
        if not results and unsupported_for(entries, name, preimage, writer, platform):
            known_unsupported += 1
        elif settled(results, minimum) and name not in samples:
            reused += 1
        else:
            plan.append(name)
    counts = {"obligations": len(names), "reused": reused, "known_unsupported": known_unsupported,
              "checked": len(plan), "refused": 0, "not_checkable": len(out["not_checkable"])}
    counts.update({v: 0 for v in VERDICTS})
    assignments = book_samples(asked, root, plan, samples, writer)
    finals = {}
    receipts, words = {}, {}
    pending = plan
    for round_index in range(asked.get("check_retries", 0) + 1):
        if not pending:
            break
        # Step 11: each check started, in plan order, on its binding's session from step 5.
        steps, waiting = {}, {}
        started = []
        for name in pending:
            if round_index and not inputs_unchanged(root, ps.ENUMERATED[name]["inputs"]):
                continue
            started.append(name)
            finals.pop(name, None)
            receipts[name], words[name] = [], []
            binding = ps.ENUMERATED[name]["binding"]
            if (sess := checking_session(name)) is None:
                finals[name] = {"refused": "check-not-offered"}  # the binding or its provider does not check, or nobody checks this kind
                continue
            item = {k: v for k, v in ps.ENUMERATED[name]["item"].items() if k != "inputs"}
            gen = host.check_steps(sess, dict(item, binding=binding["name"]), ps.ENUMERATED[name]["inputs"],
                                   [{field: tool[field] for field in ("name", "version", "digest")} for tool in ps.ENUMERATED[name]["tools"]],
                                   site["platform"], root, reader=reader)
            advance(name, lambda gen=gen: next(gen), steps, waiting, finals, gen)
        # Step 12: batches until no check waits for a run.
        while waiting:
            batch = [{"name": n, "number": waiting[n][0], "run": waiting[n][1], "run_key": waiting[n][2]} for n in pending if n in waiting]
            for request in batch:
                if assignment := assignments.get(request["name"]):
                    request["run_key"] = canonical.identity({"assignment": assignment, "run_key": request["run_key"]})
            prepare_submissions(asked, root, batch)
            answer = run_batch(root, asked["executor"], batch, floor_ms=asked.get("batch_wait_floor_ms", 0))
            waiting = {}
            for r in batch:
                name = r["name"]
                if answer == "unavailable":
                    finals[name] = {"final": {"verdict": "unavailable", "reason": "executor-unavailable"}, "unavailable": True}
                elif answer == "timed-out":
                    finals[name] = {"final": {"verdict": "error", "reason": "batch-timed-out"}}
                elif answer == "mismatch":
                    finals[name] = {"final": {"verdict": "error", "reason": "batch-report-mismatch"}}
                elif r["run_key"] not in answer:
                    finals[name] = {"final": {"verdict": "error", "reason": "run-missing"}}
                elif not isinstance(answer[r["run_key"]], dict):
                    finals[name] = {"final": {"verdict": "error", "reason": "run-report-mismatch"}}
                else:
                    report = answer[r["run_key"]]
                    advance(name, lambda name=name, report=report: steps[name].send(report), steps, waiting, finals, steps[name])
                    verdict = finals.get(name, {}).get("final", {}).get("verdict")
                    if name in waiting or verdict in ("passed", "failed"):
                        receipt = {"number": r["number"], "key": r["run_key"], "report": canonical.identity(report)}
                        if "captured_output" in report:
                            receipt["output"] = report["captured_output"]["identity"]
                        if type(report.get("exit_status")) is int:
                            receipt["exit_status"] = report["exit_status"]
                        receipts[name].append(receipt)
                        words[name].append(report.get("isolation"))
        pending = [
            name for name in started
            if finals[name].get("final", {}).get("verdict") in ("error", "unavailable")
        ]
    # Step 13: record passed and failed verdicts, that a provider supports no such check, and why a check that was started
    # has no answer (decision 0080), in plan order. Decision 0082 rule 3: each check that ends without a verdict is named, with
    # the host's reason or with its provider's own words. The two stay apart, so nothing a provider says can be taken
    # for the host's.
    records, silent = [], []
    for name in plan:
        got = finals[name]
        entry = {"binding": ps.ENUMERATED[name]["binding"]["name"], "name": name}
        final = got.get("final", {})
        ended = "refused" if "refused" in got else "unavailable" if got.get("unavailable") else final["verdict"]
        reason = got["refused"] if ended == "refused" else final.get("reason")
        by_provider = got.get("by_provider", False)
        unsupported = ended == "unsupported"
        evidence = ended in ("passed", "failed")
        undecided = ended in ("error", "unavailable", "refused") and got.get("refused") != "check-not-offered"
        # The key of a check whose inputs changed no longer names what was checked, so nothing is recorded under it.
        changed = (evidence or unsupported or undecided) and not inputs_unchanged(root, ps.ENUMERATED[name]["inputs"])
        if changed and not undecided:
            counts["error"] += 1
            silent.append(dict(entry, ended="error"))
            continue
        counts[ended] += 1
        if not evidence:
            why = {"reason": reason} if not by_provider else {"provider_reason": reason} if isinstance(reason, str) else {}
            silent.append(dict(entry, ended=ended, **why))
        if not changed and (evidence or unsupported or undecided):
            preimage = judged["obligations"][name]["preimage"]
            identity = {"obligation": name, "preimage": preimage, "core_key": canonical.identity(preimage),
                        "platform": platform, "writer": writer}
            if unsupported:
                records.append(("unsupported", dict(identity, reason=reason if stable_reason(reason) else "no-reason-given")))
            elif undecided:
                stated = by_provider and stable_reason(reason)
                records.append(("undecided", dict(identity, outcome="unavailable" if ended == "unavailable" else "error",
                                                 reason=reason if stated or not by_provider else "no-reason-given",
                                                 by="provider" if stated else "host")))
            else:
                strength = final["strength"]
                said = {field: final[field] for field in ("reach", "trusted_base") if field in final}
                # Decision 0094, rule 3: a check is kept apart only as far as the weakest of its runs.
                isolation = min(map(ps.isolation_rank, words[name]), default=0)
                records.append(("evidence", dict(identity, verdict=ended, strength=strength, **said, isolation=ps.ISOLATION[isolation],
                                                level=host.LEVEL_OF_RANK.get(strength.get("rank"), "asserted"), runs=receipts[name])))
                # Rule 7: what a sample is taken for includes the minimum, so a pass below it is none of its results. A failure is one.
                if name in assignments and receipts[name] and (ended == "failed" or isolation >= ps.isolation_rank(minimum)):
                    assignment = assignments[name]
                    receipt = canonical.identity({"assignment": assignment, "runs": receipts[name]})
                    records.append(("sample-result", {"assignment": assignment, "writer": writer, "receipt": receipt, "verdict": ended}))
    append_project(asked, root, records)
    # Step 14: the ledgers read again, the status view made from them.
    new_entries, note, absent = ps.entries_of(root, asked)
    judged["steps"] = [{"do": {"append": {"kind": e["kind"], "body": e["body"]}}} for e in new_entries] + [ps.NOTHING]
    out["ledger"] = note
    doubts = out["project_doubts"]
    ps.set_policy_doubts(doubts, ps.policy_doubts(asked, out.get("policy_comparison"), new_entries))
    ps.set_amendment_doubt(doubts, ps.has_authored_amendments(judged.get("amendments"), new_entries))
    doubts.extend(ps.ledger_doubts(note, absent))
    out["counts"] = counts
    out["not_answered"] = ps.canonical_set(silent)
    return out


def inputs_unchanged(root: pathlib.Path, inputs: list[dict]) -> bool:
    """Each input file read again just before recording, and still the identity it was keyed with."""
    for item in inputs:
        try:
            data = (root / item["path"]).read_bytes()
        except OSError:
            return False
        if "sha256:" + hashlib.sha256(data).hexdigest() != item["identity"]:
            return False
    return True


def advance(name, step, steps, waiting, finals, gen) -> None:
    """Advance one check to its next run, or to its end. A rule of the check refuses that check; a broken session
    refuses the whole run, since every check on it is in doubt."""
    try:
        waiting[name] = step()
        steps[name] = gen
    except StopIteration as done:
        finals[name] = done.value
    except host.Refused as err:
        if str(err) in SESSION_REASONS:
            raise Stop(str(err), f"the session broke while checking {name}") from None
        finals[name] = {"refused": str(err)}


def keep_transcript(asked) -> None:
    """Every message sent to and read from a provider, in order, as tools/check_transcript.py reads them, written to a
    new file when the input asks for one and the run reported."""
    path = pathlib.Path(asked["root"]) / asked["transcript"]
    try:
        with open(path, "x", encoding="utf-8") as f:  # never over a file that is there
            f.write(json.dumps(ps.TRANSCRIPT, ensure_ascii=False, indent=1) + "\n")
    except OSError:
        raise Stop("transcript-not-written", asked["transcript"]) from None


def emit(value: dict) -> None:
    """One JSON object, as UTF-8 bytes whatever the console's encoding (Windows' is not UTF-8), and a line feed."""
    sys.stdout.buffer.write(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def main() -> int:
    kernel = sys.argv[sys.argv.index("--kernel") + 1:] if "--kernel" in sys.argv else None
    try:
        raw = sys.stdin.buffer.read()
        body = raw[:-1] if raw.endswith(b"\n") else raw
        if not (body.startswith(b"{") and body.endswith(b"}")):
            raise ValueError("not one JSON object alone")
        asked = host.strict_load(body)
    except Exception:  # noqa: BLE001 - any input that is not strict JSON is bad input
        asked = None
    ps.TRANSCRIPT.clear()
    try:
        out = run(asked, kernel)
        if "transcript" in asked:
            keep_transcript(asked)
    except Stop as stop:
        emit({"refused": stop.reason, "detail": stop.detail})
        return 0
    if kernel:
        out["report"] = scenario_report(kernel, out["judged"])
        ps.reconcile_report(out, out["report"])
        out["project_status"] = ps.headline(out["report"]["project"]["status"], out["project_doubts"])
    emit(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
