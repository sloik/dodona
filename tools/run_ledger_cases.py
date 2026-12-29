"""Judge a kernel's ledger against conformance/ledger/cases.json and more-damage.json. Stage-0 helper (decision 0023).

    python tools/run_ledger_cases.py -- <kernel command>
    python tools/run_ledger_cases.py --write LEDGER WRITER COUNT -- <kernel command>   # started by itself, as one of two writers

The kernel is given the subcommands `ledger-append` and `ledger-read`, as
conformance/README.md describes. The expected file is built here from the
reference encoder, so the kernel's bytes are compared with something no kernel
produced. A kernel that answers, wrongly, is reported as `MISMATCH` under the
check's name. A kernel that could not be started, timed out, was ended by a
signal or exited with a status other than 0 outside the two write failures
described below, and a judge that could not go on
(a file it could not write, a writer it could not start or wait for), end the
run as `UNFINISHED`. Exit status is 0 if every check matched, 1 if the run
completed with mismatches, and 2 if it did not complete or no check ran.
Output that is not JSON from a kernel that exited with 0 is a wrong answer.
Two cases judge a failed write. An exit above 0 for an unwritable folder is
a mismatch. Only the deliberately short write expects exit 2 with no answer.
A field of the case files that this judge doesn't know ends the run as
`UNFINISHED` too: were it passed over, a check would match for nothing.
A check this system cannot set up is printed as SKIPPED with the reason, is not
counted among the checks, and is named in the summary's `skipped`. A skip does
not change the exit status: a run with every other check matched exits 0, and
`all_matched` speaks only of the checks counted, so a reader that needs every
check reads `skipped` too.

A writer exits 0 when every append was taken, 3 when the kernel answered
something else, and 2 when it could not finish. The parent treats other codes
as unfinished, including Python's default exit 1 before the writer starts.
"""
from __future__ import annotations

import concurrent.futures
import contextlib
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
from time import monotonic, sleep

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
WRITER_MISMATCH = 3
HELD_WAIT_MS = 1500
SHORT_WRITE = "a short write leaves only whole entries and a guarded retry works"
FOLLOWED = "an entry written while an append waits for the lock is followed"
APPENDED = {"append", "identity", "file", "then"}
KNOWN = {  # the parts of each case file and the fields of each part; `about` and `note` are for a reader
    "cases.json": {"about": None, "append": {"kind", "body"}, "entries": {"entry", "identity", "line"}, "file": None, "damage": {"name", "how", "expect", "note"}},
    "more-damage.json": {"about": None, "damage": {"name", "file", "expect", "note"}, "unlisted_kind": APPENDED, "deepest": APPENDED, "bad_requests": {"name", "request", "body_levels"}},
}


def not_compared(name: str, spec: dict) -> list[str]:
    """What a case file holds and this judge would pass over."""
    parts = KNOWN[name]
    unknown = {part for part in spec if part not in parts}
    for part, fields in parts.items():
        held = spec.get(part)
        for item in (held if isinstance(held, list) else [held]) if fields is not None else ():
            unknown |= {f"{part}.{field}" for field in item.keys() - fields}
            unknown |= {f"{part}.then.{field}" for field in item.get("then", {}).keys() - {"append", "file"}}
    return sorted(unknown)


def same(a, b) -> bool:
    """Equal as JSON text, so a boolean never stands in for a number, nor a float for an integer."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def cases_of(name: str) -> dict:
    """A case file, if this judge compares all that it holds."""
    spec = json.loads((ROOT / "conformance" / "ledger" / name).read_text(encoding="utf-8"))
    if unknown := not_compared(name, spec):
        raise Unfinished(f"{name} holds what this judge does not compare: {', '.join(unknown)}")
    return spec


class Deep(dict):
    """A request whose body is nested `levels` deep: written out here, since a JSON writer may not reach that deep."""

    def __init__(self, request: dict, levels: int):
        super().__init__(request)
        self.levels = levels

    def text(self) -> str:
        rest = json.dumps(dict(self))[1:]
        return '{"body": ' + '{"x": ' * (self.levels - 1) + "{}" + "}" * (self.levels - 1) + (", " + rest if rest != "}" else "}")


class DeepOutside(Deep):
    """A request nested `levels` deep in a member beside its body: the request itself is the first level."""

    def text(self) -> str:
        rest = json.dumps(dict(self))[1:]
        return '{"beside": ' + "[" * (self.levels - 1) + "]" * (self.levels - 1) + (", " + rest if rest != "}" else "}")


class Unfinished(Exception):
    """The kernel gave no answer: it could not be started, timed out, was ended by a signal or exited with a status other than 0."""


class Exited(Unfinished):
    """The kernel ran to its end and exited with a status above 0, having answered nothing."""


class Stopped:
    """Around a whole run, its cleanup included: ends it at the first thing that did not complete, and keeps why."""

    reason: str | None = None

    def __enter__(self) -> Stopped:
        return self

    def __exit__(self, kind, err, trace) -> bool:
        if isinstance(err, Exception):
            self.reason = f"{type(err).__name__}: {err}"
            return True
        return False


def ask(command: list[str], sub: str, payload: dict, timeout: int = 60):
    text = payload.text() if isinstance(payload, Deep) else json.dumps(payload)
    try:
        done = subprocess.run(command + [sub], input=text.encode("utf-8"), capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise Unfinished(f"{sub}: {type(err).__name__}: {err}") from err
    if done.returncode != 0:
        said = done.stderr.decode("utf-8", "replace")[-300:]
        kind = Exited if done.returncode > 0 else Unfinished
        raise kind(f"{sub}: the kernel exited with {done.returncode}: {said}")
    try:
        return json.loads(done.stdout.decode("utf-8"))
    except (ValueError, RecursionError) as err:  # the kernel finished and answered something that is not JSON: a wrong answer
        return {"error": type(err).__name__}


def entries_of(answer) -> list[dict] | None:
    """The entries a read answered, or None when they are not a list of objects."""
    if isinstance(answer, dict) and isinstance(answer.get("entries"), list) and all(isinstance(e, dict) for e in answer["entries"]):
        return answer["entries"]
    return None


def line(entry: dict) -> bytes:
    raw = canonical.encode(entry).encode("utf-8")
    return b"dodona1 %d %s " % (len(raw), hashlib.sha256(raw).hexdigest().encode("ascii")) + raw + b"\n"


def file_size_limit(size: int):
    """Limit just the kernel process. A write past the end must fail instead of ending it by signal."""
    try:
        import resource
        import signal
    except ImportError:
        return None
    if not hasattr(resource, "RLIMIT_FSIZE") or not hasattr(signal, "SIGXFSZ"):
        return None

    def apply():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))

    return apply


def short_write(command: list[str], path: pathlib.Path, good: bytes, previous: str, limit) -> tuple[bool, str]:
    # A freshly opened append handle can be at offset zero when the limit is applied. Make the line itself
    # longer than the entire limit, even though only seven bytes more should fit after the existing entries.
    item = {"kind": "note", "body": "x" * len(good)}
    entry = dict(item, previous=previous)
    request = dict(item, ledger=str(path), wait_ms=0)
    lock = path.with_name(path.name + ".lock")
    path.write_bytes(good + b"torn")
    for mode in ("torn tail", "reviewed head"):
        if mode == "reviewed head":
            request["if_previous"] = previous
        done = subprocess.run(command + ["ledger-append"], input=json.dumps(request).encode("utf-8"),
                              capture_output=True, timeout=60, preexec_fn=limit)
        if done.returncode not in (0, 2):
            raise Unfinished(f"short write ({mode}): the kernel exited with {done.returncode}")
        if done.returncode != 2 or done.stdout:
            return False, f"{mode}: exit {done.returncode}, {len(done.stdout)} bytes of output"
        if not path.exists() or path.read_bytes() != good or lock.exists():
            return False, f"{mode}: the whole entries did not stand alone or the lock remained"
    again = ask(command, "ledger-append", request)
    if again != {"appended": canonical.identity(entry)} or not path.exists() or path.read_bytes() != good + line(entry) or lock.exists():
        return False, "the guarded retry with room did not append the entry once and release the lock"
    return True, ""


def follows(command: list[str], path: pathlib.Path, good: bytes, previous: str, pause: float) -> tuple[bool, str]:
    """The judge holds the lock, as another kernel would, and writes an entry while this kernel waits. One that had read the ledger
    before the lock was its own would cut that entry off, or name the wrong entry as the one before its own.

    Nothing shows from outside that a kernel waits, so the judge gives it `pause` seconds. One that starts later than that reads the
    entry in either case: a kernel that does it right is never refused for being slow, and one that doesn't may pass."""
    lock = path.with_name(path.name + ".lock")
    path.write_bytes(good)
    lock.write_bytes(b"held by the judge\n")
    other = {"previous": previous, "kind": "note", "body": {"by": "another kernel"}}
    own = {"previous": canonical.identity(other), "kind": "note", "body": {"by": "this kernel"}}
    request = {"ledger": str(path), "kind": own["kind"], "body": own["body"], "wait_ms": 30_000}
    with concurrent.futures.ThreadPoolExecutor(1) as beside:
        asked = beside.submit(ask, command, "ledger-append", request)
        sleep(pause)
        with path.open("ab") as file:
            file.write(line(other))
        lock.unlink(missing_ok=True)
        answer = asked.result()
    whole = path.read_bytes() == good + line(other) + line(own)
    return (answer == {"appended": canonical.identity(own)} and whole and not lock.exists(),
            f"answered {answer}; the file {'holds both entries' if whole else 'is not what two appends in turn leave'}{'; its lock is still there' if lock.exists() else ''}")


def main() -> int:
    if "--" not in sys.argv or sys.argv[-1] == "--":
        print(__doc__)
        return 2
    command = sys.argv[sys.argv.index("--") + 1:]
    results: list[tuple[str, bool, str]] = []
    skipped: list[tuple[str, str]] = []  # checks this system cannot set up, each with why; never counted as matched

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))

    stopped = Stopped()
    with stopped, tempfile.TemporaryDirectory() as tmp:
        spec, more = cases_of("cases.json"), cases_of("more-damage.json")
        good = spec["file"].encode("utf-8")
        lines = good.splitlines(keepends=True)
        last_id = spec["entries"][-1]["identity"]
        folder = pathlib.Path(tmp)

        def fresh(name: str, data: bytes) -> pathlib.Path:
            path = folder / name
            path.write_bytes(data)
            return path

        def read(path: pathlib.Path):
            return ask(command, "ledger-read", {"ledger": str(path)})

        def summary(answer) -> dict:
            if isinstance(answer, dict) and isinstance(answer.get("entries"), list):
                return {"torn": answer.get("torn"), "entries": len(answer["entries"])}
            return answer

        # Appending through the kernel must give exactly the reference bytes.
        built = folder / "built.ledger"
        identities, added, before = [], [], b""
        for item in spec["append"]:
            answer = ask(command, "ledger-append", {"ledger": str(built), "kind": item["kind"], "body": item["body"], "wait_ms": 2000})
            identities.append(answer.get("appended") if isinstance(answer, dict) else None)
            now = built.read_bytes() if built.exists() else b""
            added.append(now.removeprefix(before))
            before = now
        check("appended entries have the expected identities", identities == [e["identity"] for e in spec["entries"]], str(identities))
        check("the file is byte for byte the reference file", before == good and added == [e["line"].encode("utf-8") for e in spec["entries"]])
        answer = read(built)
        check("reading it back gives the entries", isinstance(answer, dict) and answer.get("torn") is False
              and same(answer.get("entries"), [e["entry"] for e in spec["entries"]]), str(summary(answer)))
        check("a ledger that does not exist is empty", same(summary(read(folder / "absent.ledger")), {"torn": False, "entries": 0}))
        check("an empty file is empty", same(summary(read(fresh("empty.ledger", b""))), {"torn": False, "entries": 0}))

        extra = {"previous": last_id, "kind": "evidence", "body": {"obligation": "ob-9", "verdict": "passed"}}
        first, second = spec["append"][:2]
        first_id, second_id = (e["identity"] for e in spec["entries"][:2])
        first_line, second_line = good.splitlines(keepends=True)[:2]

        def guarded_append(path, item, previous):
            return ask(command, "ledger-append", dict(item, ledger=str(path), wait_ms=2000, if_previous=previous))

        guarded = folder / "conditional-missing.ledger"
        answer = guarded_append(guarded, first, first_id)
        check("appending against a missing ledger's stale head leaves it missing",
              answer == {"refused": "changed"} and not guarded.exists(), str(answer))
        guarded = fresh("conditional-empty.ledger", b"")
        answer = guarded_append(guarded, first, None)
        check("a conditional append against an empty ledger succeeds", answer == {"appended": first_id}
              and guarded.exists() and guarded.read_bytes() == first_line, str(answer))
        guarded = fresh("conditional-stale.ledger", first_line)
        answer = guarded_append(guarded, second, None)
        check("a conditional append against a stale head preserves the ledger bytes",
              answer == {"refused": "changed"} and guarded.exists() and guarded.read_bytes() == first_line, str(answer))
        guarded = fresh("conditional-current.ledger", first_line)
        answer = guarded_append(guarded, second, first_id)
        check("a conditional append against the current head succeeds", answer == {"appended": second_id}
              and guarded.exists() and guarded.read_bytes() == first_line + second_line, str(answer))
        guarded = fresh("conditional-malformed.ledger", first_line)
        answer = guarded_append(guarded, second, True)
        check("a malformed conditional append is refused without changing the ledger",
              answer == {"refused": "bad-request"} and guarded.exists() and guarded.read_bytes() == first_line, str(answer))
        torn = first_line + b"partial record"
        guarded = fresh("conditional-torn.ledger", torn)
        answer = guarded_append(guarded, second, first_id)
        check("a conditional append preserves a newly torn ledger tail",
              answer == {"refused": "changed"} and guarded.exists() and guarded.read_bytes() == torn, str(answer))

        for case in spec["damage"]:
            how, want = case["how"], case["expect"]
            if how == "truncate-last-entry-at-every-byte":
                wrong = []
                for cut in range(1, len(lines[-1])):
                    path = fresh(f"torn-{cut}.ledger", good[:-cut])
                    got = summary(read(path))
                    if not same(got, want):
                        wrong.append((cut, got))
                        continue
                    # Appending to a torn ledger drops the torn bytes and carries on from the last whole entry.
                    again = ask(command, "ledger-append", {"ledger": str(path), "kind": "evidence", "body": extra["body"], "wait_ms": 2000})
                    expected = b"".join(lines[:-1]) + line({"previous": spec["entries"][-2]["identity"], "kind": "evidence", "body": extra["body"]})
                    if not isinstance(again, dict) or "appended" not in again or path.read_bytes() != expected:
                        wrong.append((cut, "append after a torn ending"))
                check(case["name"], not wrong, f"{len(wrong)} of {len(lines[-1]) - 1} cuts wrong; first: {wrong[:1]}")
                continue
            data = {
                "drop-last-line": lambda: b"".join(lines[:-1]),
                "flip-byte-in-line-2": lambda: lines[0] + lines[1][:-10] + bytes([lines[1][-10] ^ 1]) + lines[1][-9:] + lines[2],
                "flip-byte-in-line-3": lambda: lines[0] + lines[1] + lines[2][:-10] + bytes([lines[2][-10] ^ 1]) + lines[2][-9:],
                "drop-line-2": lambda: lines[0] + lines[2],
                "swap-lines-1-2": lambda: lines[1] + lines[0] + lines[2],
                "append-garbage-line": lambda: good + b"this is not an entry\n",
                "crlf-line-1": lambda: lines[0][:-1] + b"\r\n" + lines[1] + lines[2],
                "append-entry-with-wrong-previous": lambda: good + line(dict(extra, previous=spec["entries"][0]["identity"])),
                "append-entry-not-canonical": lambda: good + not_canonical(extra),
                "append-entry-by-hand": lambda: good + line(extra),
            }[how]()
            got = summary(read(fresh("damaged.ledger", data)))
            check(case["name"], same(got, want), f"expected {want}, got {got}")
            if "refused" in want:
                refused = ask(command, "ledger-append", {"ledger": str(folder / "damaged.ledger"), "kind": "evidence", "body": {}, "wait_ms": 500})
                check(case["name"] + ": and nothing can be appended to it", refused == {"refused": "corrupt"}, str(refused))

        # More damage: each case is a whole file with the answer a reader must give.
        for case in more["damage"]:
            data, want = case["file"].encode("utf-8"), case["expect"]
            path = fresh("more.ledger", data)
            got = summary(read(path))
            check(case["name"], same(got, want), f"expected {want}, got {got}")
            if "refused" in want:
                refused = ask(command, "ledger-append", {"ledger": str(path), "kind": "evidence", "body": {}, "wait_ms": 500})
                check(case["name"] + ": and nothing can be appended to it", refused == {"refused": "corrupt"} and path.read_bytes() == data
                      and not pathlib.Path(str(path) + ".lock").exists(), f"answered {refused}; file {'unchanged' if path.read_bytes() == data else 'changed'}")

        # An entry of a kind no rule gives a meaning: written, kept, and followed like any other.
        other = more["unlisted_kind"]
        path = fresh("other-kind.ledger", good)
        answer = ask(command, "ledger-append", dict(other["append"], ledger=str(path), wait_ms=2000))
        check("an entry of an unlisted kind is appended", answer == {"appended": other["identity"]} and path.read_bytes() == other["file"].encode("utf-8"), str(answer))
        path = fresh("other-kind.ledger", other["file"].encode("utf-8"))
        answer = read(path)
        entries = entries_of(answer)
        check("an entry of an unlisted kind is kept by the reader", entries is not None and answer.get("torn") is False
              and [e.get("kind") for e in entries][-1:] == [other["append"]["kind"]] and len(entries) == 4
              and entries[-1].get("body") == other["append"]["body"], str(summary(answer)))
        answer = ask(command, "ledger-append", dict(other["then"]["append"], ledger=str(path), wait_ms=2000))
        check("an append after an entry of an unlisted kind works", isinstance(answer, dict) and "appended" in answer
              and path.read_bytes() == other["then"]["file"].encode("utf-8"), str(answer))

        # An entry as deep as a ledger allows: written, and followed like any other.
        deepest = more["deepest"]
        path = fresh("deepest.ledger", good)
        answer = ask(command, "ledger-append", dict(deepest["append"], ledger=str(path), wait_ms=2000))
        check("an entry nested 64 levels deep is appended", answer == {"appended": deepest["identity"]} and path.read_bytes() == deepest["file"].encode("utf-8"), str(answer)[:200])
        answer = ask(command, "ledger-append", dict(deepest["then"]["append"], ledger=str(path), wait_ms=2000))
        check("an append after an entry nested 64 levels deep works", isinstance(answer, dict) and "appended" in answer
              and path.read_bytes() == deepest["then"]["file"].encode("utf-8"), str(answer)[:200])

        # The depth limit is on the whole request, not on its body alone (issue 210).
        path = fresh("deep-beside.ledger", good)
        request = {"ledger": str(path), "kind": "note", "body": {}, "wait_ms": 2000}
        before = path.read_bytes()
        answer = ask(command, "ledger-append", DeepOutside(request, 64))
        check("an append request nested 64 levels deep outside its body is appended",
              isinstance(answer, dict) and "appended" in answer and path.read_bytes() != before, str(answer)[:200])
        before = path.read_bytes()
        answer = ask(command, "ledger-append", DeepOutside(request, 65))
        check("an append request nested 65 levels deep outside its body is a bad request",
              answer == {"refused": "bad-request"} and path.read_bytes() == before, str(answer)[:200])

        # Requests that are not requests: refused, and nothing written.
        def req(case: dict, **more_fields):
            asked = dict(case["request"], **more_fields)
            return Deep(asked, case["body_levels"]) if "body_levels" in case else asked

        for case in more["bad_requests"]:
            absent = folder / "bad-request.ledger"
            if absent.exists():
                absent.unlink()
            answer = ask(command, "ledger-append", req(case, ledger=str(absent), wait_ms=500))
            check(f"a request to append with {case['name']} is refused, new ledger", answer == {"refused": "bad-request"} and not absent.exists()
                  and not pathlib.Path(str(absent) + ".lock").exists(), f"answered {answer}; file {'written' if absent.exists() else 'not written'}")
            existing = fresh("bad-request-existing.ledger", good)
            answer = ask(command, "ledger-append", req(case, ledger=str(existing), wait_ms=500))
            check(f"a request to append with {case['name']} is refused, existing ledger", answer == {"refused": "bad-request"} and existing.read_bytes() == good
                  and not pathlib.Path(str(existing) + ".lock").exists(), f"answered {answer}; file {'unchanged' if existing.read_bytes() == good else 'changed'}")
            # The request is judged before the lock is taken and the ledger read: bad-request before locked and corrupt.
            damaged = next(d["file"].encode("utf-8") for d in more["damage"] if d["expect"].get("refused") == "corrupt")
            spoilt = fresh("bad-request-corrupt.ledger", damaged)
            answer = ask(command, "ledger-append", req(case, ledger=str(spoilt), wait_ms=500))
            check(f"a request to append with {case['name']} is refused, corrupt ledger", answer == {"refused": "bad-request"} and spoilt.read_bytes() == damaged, f"answered {answer}")
            held = fresh("bad-request-held.ledger", good)
            pathlib.Path(str(held) + ".lock").write_text("held by the judge\n", encoding="ascii")
            answer = ask(command, "ledger-append", req(case, ledger=str(held), wait_ms=300))
            check(f"a request to append with {case['name']} is refused, held lock", answer == {"refused": "bad-request"} and held.read_bytes() == good, f"answered {answer}")
            pathlib.Path(str(held) + ".lock").unlink()

        # A held lock.
        held = fresh("held.ledger", good)
        lock = pathlib.Path(str(held) + ".lock")
        marker = b"held by the judge\n"
        lock.write_bytes(marker)
        started = monotonic()
        refused = ask(command, "ledger-append", {"ledger": str(held), "kind": "evidence", "body": {}, "wait_ms": HELD_WAIT_MS})
        elapsed_ms = (monotonic() - started) * 1000
        # Allow for the kernel's millisecond clock. The marker stays held for the whole request.
        waited = elapsed_ms + 20 >= HELD_WAIT_MS
        unchanged = held.read_bytes() == good
        try:
            observed_marker = lock.read_bytes()
        except FileNotFoundError:
            observed_marker = None
        intact = observed_marker == marker
        check("a held lock refuses an append", refused == {"refused": "locked"} and waited and unchanged and intact,
              f"answered {refused} after {elapsed_ms:.1f} ms on a {HELD_WAIT_MS} ms wait; "
              f"ledger unchanged: {unchanged}; marker intact: {intact}")
        # A wrong answer may already have removed the fixture's marker.
        lock.unlink(missing_ok=observed_marker is None)

        # What the request took beyond its wait is what this kernel needs to start on this machine, now.
        check(FOLLOWED, *follows(command, folder / "followed.ledger", good, last_id, 0.1 + 4 * max(0.0, elapsed_ms - HELD_WAIT_MS) / 1000))

        # A folder the kernel cannot write: no lock is ever seen held, so the wait ends in not-writable (issue 209).
        sealed = folder / "not-writable"
        sealed.mkdir()
        try:
            why_not = seal(sealed)
            if why_not is None:
                target = sealed / "sealed.ledger"
                try:
                    answer = ask(command, "ledger-append", {"ledger": str(target), "kind": "evidence", "body": {}, "wait_ms": 300})
                except Exited as err:
                    # Here alone an exit above 0 is the wrong answer the check looks for: a kernel that takes a folder it
                    # cannot write for a failure of its own, where the format asks for a refusal.
                    answer = f"no answer: {err}"
                check("an append in a folder that cannot be written is not-writable", answer == {"refused": "not-writable"}
                      and not target.exists() and not pathlib.Path(str(target) + ".lock").exists(), f"answered {answer}")
        finally:
            sealed.chmod(0o755)  # restored, so that the temporary folder can be removed
        if why_not is not None:
            skipped.append(("an append in a folder that cannot be written is not-writable", why_not))

        # A lock another writer is just removing: the folder can be written, so waiting would clear it (issue 255).
        leaving = fresh("leaving.ledger", good)
        lock = pathlib.Path(str(leaving) + ".lock")
        with being_removed(lock) as why_not:
            if why_not is None:
                before = sorted(p.name for p in folder.iterdir())
                answer = ask(command, "ledger-append", {"ledger": str(leaving), "kind": "evidence", "body": {}, "wait_ms": 0})
                left = sorted(p.name for p in folder.iterdir())
                check(BEING_REMOVED, answer == {"refused": "locked"} and leaving.read_bytes() == good and left == before,
                      f"answered {answer}; files before {before} and after {left}")
        if why_not is not None:
            skipped.append((BEING_REMOVED, why_not))

        limit = file_size_limit(len(good) + 7)
        if limit is None:
            skipped.append((SHORT_WRITE, "this system cannot limit how large a file the kernel writes"))
        else:
            check(SHORT_WRITE, *short_write(command, folder / "short.ledger", good, last_id, limit))

        # Two writers at once.
        shared = folder / "shared.ledger"
        each = 20
        writers: list[subprocess.Popen] = []
        try:
            for n in range(2):
                writers.append(subprocess.Popen([sys.executable, str(pathlib.Path(__file__).resolve()), "--write", str(shared), str(n), str(each), "--"]
                                                + command))
            codes = [w.wait(timeout=300) for w in writers]
        finally:  # a writer already started is not left running when its peer could not start or finish
            cleanup_error = None
            for w in writers:
                try:
                    if w.poll() is None:
                        w.kill()
                        w.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired) as err:
                    cleanup_error = err
            if cleanup_error is not None:
                raise Unfinished(f"could not reap a writer: {cleanup_error}") from cleanup_error
        if any(code not in (0, WRITER_MISMATCH) for code in codes):
            raise Unfinished(f"a writer did not finish: exit codes {codes}")
        answer = read(shared)
        entries = entries_of(answer) or []
        bodies = [entry.get("body") for entry in entries]
        seen = sorted(json.dumps([body.get("writer"), body.get("n")]) for body in bodies if isinstance(body, dict))
        check("two kernels appending at once lose nothing", codes == [0, 0] and isinstance(answer, dict) and answer.get("torn") is False
              and len(seen) == len(bodies) and seen == sorted(json.dumps([w, n]) for w in range(2) for n in range(each))
              and not pathlib.Path(str(shared) + ".lock").exists(),
              f"exit codes {codes}, {len(seen)} entries")

    rejected = []
    for name, ok, detail in results:
        if ok:
            print(f"match    {name}")
        else:
            rejected.append(name)
            print(f"MISMATCH {name}: {detail}")
    for name, why in skipped:
        print(f"SKIPPED  {name}: {why}")
    unfinished = 1 if stopped.reason else 0
    if unfinished:
        print(f"UNFINISHED after {len(results)} checks: {stopped.reason}")
    print(json.dumps({"checks": len(results), "matched": len(results) - len(rejected),
                      "all_matched": not rejected and not unfinished and bool(results),
                      "unfinished": unfinished, "rejected": rejected, "skipped": [name for name, _ in skipped]}))
    if unfinished or not results:
        return 2
    return 1 if rejected else 0


def seal(folder: pathlib.Path) -> str | None:
    """Take write permission from `folder`; None when it then refuses this judge too, otherwise why the check of an
    unwritable folder cannot be set up here. The caller gives the permission back."""
    folder.chmod(0o555)
    try:
        (folder / "probe").write_bytes(b"")  # the folder must refuse this judge too, or nothing is shown
    except PermissionError:
        return None
    (folder / "probe").unlink()
    return "this system lets this user write a folder without write permission (a superuser, or no POSIX permissions)"



BEING_REMOVED = "an append whose lock another writer is just removing is locked, not not-writable"


@contextlib.contextmanager
def being_removed(path: pathlib.Path):
    """Hold a new file at `path` in the state Windows gives a file that is marked for removal and still open: its name
    is taken, creating it fails with a permission error, and many ways of looking do not find it (issue 255). Gives None
    once creating it has failed in that way for this judge, otherwise why it cannot be set up here. Whether it can be
    seen is not asked: this judge's own way of looking finds it where a kernel's may not. The file is gone when this
    ends."""
    if sys.platform != "win32":
        yield "only Windows keeps the name of a file that is being removed"
        return
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                     wintypes.DWORD, wintypes.HANDLE]
    kernel32.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    delete, share_all, create_new, disposition = 0x00010000, 0x7, 1, 4
    handle = kernel32.CreateFileW(str(path), delete, share_all, None, create_new, 0, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise OSError(f"could not create {path.name}: Windows error {ctypes.get_last_error()}")
    try:
        mark = ctypes.c_ubyte(1)
        if not kernel32.SetFileInformationByHandle(handle, disposition, ctypes.byref(mark), ctypes.sizeof(mark)):
            raise OSError(f"could not mark {path.name} for removal: Windows error {ctypes.get_last_error()}")
        try:
            path.open("x").close()
            path.unlink()
            shown = "this system lets a file be created again while it is being removed"
        except PermissionError:
            shown = None
        except FileExistsError:
            shown = "this system says that a file being removed exists"
        yield shown
    finally:
        kernel32.CloseHandle(handle)


def sealing_works() -> bool:
    """Whether the unwritable-folder check can be set up on this system, so that it counts among the checks."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = pathlib.Path(tmp) / "sealed"
        folder.mkdir()
        try:
            return seal(folder) is None
        finally:
            folder.chmod(0o755)


def not_canonical(entry: dict) -> bytes:
    """A well-formed line whose payload is valid JSON for the entry but not in canonical form."""
    raw = json.dumps(entry, sort_keys=False, separators=(", ", ": ")).encode("utf-8")
    return b"dodona1 %d %s " % (len(raw), hashlib.sha256(raw).hexdigest().encode("ascii")) + raw + b"\n"


def writer() -> int:
    """Used by the two-writers check: append a run of entries through the kernel."""
    try:
        at = sys.argv.index("--write")
        path, who, count = sys.argv[at + 1], int(sys.argv[at + 2]), int(sys.argv[at + 3])
        command = sys.argv[sys.argv.index("--", at) + 1:]
        for n in range(count):
            answer = ask(command, "ledger-append", {"ledger": path, "kind": "evidence", "body": {"writer": who, "n": n}, "wait_ms": 5000})
            if not isinstance(answer, dict) or "appended" not in answer:
                print(f"writer {who} gave up at entry {n}: the kernel answered {answer}")
                return WRITER_MISMATCH
    except Exception as err:  # no answer to judge, which is not a wrong one: exit 2, never 1
        print(f"writer did not finish: {type(err).__name__}: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(writer() if "--write" in sys.argv else main())
