"""Runs a project's checks through a provider, an executor and a kernel.

Stage-0 helper (decision 0026). This is the first time the pieces are joined:
a provider lists obligations and describes the runs it needs, the site's
executor performs them as one job, the provider interprets what came back, and
a kernel writes the results to a ledger and reports status.

It is in two halves, because the executor and the kernel may live on
different machines:

    python tools/host.py plan     --ledger FILE --dumps-from DIR --writer NAME --out PLAN [--policy-ref REF] --kernel CMD...
    python tools/host.py collect  --site FILE --out DIR [--plan PLAN] [--dumps]
    python tools/host.py conclude --runs DIR --ledger FILE --writer NAME --kernel CMD...

and, as the reference a kernel's `check` command is judged against (decision 0033):

    python tools/host.py check    < INPUT.json

`plan` reads the ledger kept from earlier runs and asks a kernel which checks
still have a current result; only the others are sent.

`collect` needs the executor. It asks the provider what to run, has it run,
and saves what came back. `conclude` needs a kernel. It gives the provider the
saved results, checks what the provider says against the rules a schema cannot
express, and records the verdicts.

The host enforces: an answer matches its request; every file a provider names is hashed again; each run of a check has its own key; a verdict rests on a run; a
result does not claim more strength than the manifest declares; a program lies
inside a tool the provider declared and the check was given, with the digest
it was given; a result states the class of strength the manifest declares; a
check asks for at most eight runs; every path passes the path check; a run
that did not exit ends the check in error. Every message of a session is kept
in a transcript, so it can be validated against the schemas afterwards.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import pathlib
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import uuid

# An integer of any length is read whole, so that a long one is not-an-integer, never refused as malformed.
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import message_schemas  # noqa: E402
import pathcheck  # noqa: E402
import provider_host  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RANKS = ["documented", "sampled", "bounded", "exhaustive"]
# A provider states how strong its check is by rank; the status report speaks in levels of the assurance scale.
LEVEL_OF_RANK = {"documented": "asserted", "sampled": "sampled", "bounded": "bounded", "exhaustive": "proven"}
# The capability under which each kind of obligation is checked (decision 0100, rule 1). Nobody puts a build to a check yet.
CHECKED_UNDER = {"check": "obligation.check", "specification": "obligation.check", "conformance": "conformance.check"}
# What a file can be to an obligation that names it: part of the specification, of what ties the two sides, or of what is judged.
ROLES = ("specified_by", "mapping", "targets")
# The platform this site asks its executor to run checks on, as the site's own file states it (AGENTS.md rule 9). Where
# a job did run, the job measures: a report and the evidence name that, and it must be the platform asked for (issue 544).
_PLATFORM = None


def platform() -> dict:
    """The site executor's platform, read on first use: importing this host must not need the site binding
    (issue 256), so a checkout without `.github/site/executor.json` can still import it."""
    global _PLATFORM
    if _PLATFORM is None:
        _PLATFORM = json.loads((ROOT / ".github" / "site" / "executor.json").read_text(encoding="utf-8"))["platform"]
    return _PLATFORM


def __getattr__(name):
    if name == "PLATFORM":
        return platform()
    raise AttributeError(name)
# Characters that can start or join a path, or make a program read one: a separator, the parent
# directory, a home directory, an argument file, a variable.
PATHLIKE = re.compile(r"[/\\~@$%]|\.\.|[^\x20-\x7e]")  # look-alikes of / and .. are outside printable ASCII
TOOL_FILE = re.compile(r"\$\{tool:([A-Za-z0-9._-]+)\}/([A-Za-z0-9._/-]+)")
TOOL_NAME = re.compile(r"\$\{tool:([^}]*)\}")  # every mention of a tool in an argument, with or without a file after it
MAX_LINE = 1 << 20
MAX_RUNS = 8  # a check may ask for this many runs and no more
# The most of an executor's output a host reads, counted up to and including the line feed that ends its report
# (conformance/README.md; issue 211). An executor that writes more before that line feed has given no report.
REPORT_CAP = 16 << 20


class Oversized(Exception):
    """An executor wrote more than REPORT_CAP bytes before its report's line feed: it was not read further."""


def exchange_capped(proc, payload: bytes, timeout: float) -> bytes:
    """Give an executor its input and read its output as `communicate` would, but keep only the first line, ended
    by its line feed (or all of it, when there is no line feed), and stop reading once that passes REPORT_CAP:
    raises Oversized then, and subprocess.TimeoutExpired when the executor does not exit and close its output in
    time. What follows the first line feed is read and dropped, so that an executor is never blocked on a full pipe."""
    import time
    deadline = time.monotonic() + timeout
    kept = bytearray()
    state = {"over": False, "line": False}

    def feed():
        try:
            proc.stdin.write(payload)
            proc.stdin.close()
        except (OSError, ValueError):
            pass

    def drain_errors():
        try:
            while proc.stderr.read(1 << 16):
                pass
        except (OSError, ValueError):
            pass

    def drain():
        try:
            while True:
                chunk = proc.stdout.read1(1 << 16)
                if not chunk:
                    return
                if state["line"]:
                    continue
                at = chunk.find(b"\n")
                kept.extend(chunk if at < 0 else chunk[:at + 1])
                state["line"] = at >= 0
                if len(kept) > REPORT_CAP:
                    state["over"] = True
                    return
        except (OSError, ValueError):
            return

    threads = [threading.Thread(target=work, daemon=True) for work in (feed, drain_errors, drain)]
    for thread in threads:
        thread.start()
    threads[2].join(max(0.0, deadline - time.monotonic()))
    if state["over"]:
        raise Oversized()
    if threads[2].is_alive():
        raise subprocess.TimeoutExpired(proc.args, timeout)
    try:
        proc.wait(max(0.0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        raise subprocess.TimeoutExpired(proc.args, timeout) from None
    return bytes(kept)


# The refusals of a message for its shape. A kernel says no more than this word (decision 0103).
OF_A_SHAPE = ("bad-manifest", "bad-description", "bad-final", "neither-or-both")


class Refused(Exception):
    """The provider broke a rule. The reason is a stable code; `detail` says more, for a reader, where there is more to say."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.detail = detail


def file_ref(path: pathlib.Path, root: pathlib.Path) -> dict:
    return {"path": path.relative_to(root).as_posix(), "identity": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}


class Session:
    """One provider process, with the rules about messages applied to it."""

    def __init__(self, argv: list[str], cwd: pathlib.Path, transcript: list, deadline_s: float = 60, deadline_ms: int | None = None):
        import queue
        import threading
        self.tree = provider_host.Tree(argv) if cwd == pathlib.Path.cwd() else self._start(argv, cwd)
        self.lines: "queue.Queue" = queue.Queue()
        # The deadline as given, in whole milliseconds, is what hello and every request carry; never rounded.
        self.deadline_ms = deadline_ms if deadline_ms is not None else int(deadline_s * 1000)
        deadline_s = self.deadline_ms / 1000
        self.transcript, self.deadline_s, self.next_id = transcript, deadline_s, 0
        self.writer: threading.Thread | None = None
        log = {"bytes": 0, "kept": b"", "truncated": False}
        proc = self.tree.proc
        self.readers = (
            (threading.Thread(target=provider_host.read_lines, args=(proc.stdout, MAX_LINE, self.lines), daemon=True), proc.stdout),
            (threading.Thread(target=provider_host.drain, args=(proc.stderr, 65536, log), daemon=True), proc.stderr),
        )
        for reader, _ in self.readers:
            reader.start()
        echo = "héllo ☃ \u0001\u001f end"
        try:
            self.send({"type": "hello", "protocol": ["0.2"], "limits": {"max_line_bytes": MAX_LINE, "deadline_ms": self.deadline_ms}, "echo": echo})
            answer = self.receive()
            if answer.get("type") != "manifest" or answer.get("echo") != echo:
                raise Refused("bad-manifest")
            self.manifest = answer.get("manifest")
            if not manifest_has_its_shape(self.manifest):
                raise Refused("bad-manifest", message_schemas.unknown_field("manifest", self.manifest) or "")
        except Refused:
            self.close()  # shutdown is sent at the end of every session, and no provider is left behind
            raise

    @staticmethod
    def _start(argv, cwd):
        import os
        here = os.getcwd()
        os.chdir(cwd)
        try:
            return provider_host.Tree(argv)
        finally:
            os.chdir(here)

    def send(self, message: dict) -> None:
        try:
            line = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except UnicodeEncodeError:
            raise Refused("encoding") from None  # a lone surrogate the provider sent cannot be passed on
        if message.get("body", {}).get("op") == "run.result" and len(line) > MAX_LINE:
            raise Refused("too-long")
        self.transcript.append({"to": "provider", "message": message})
        data = line + b"\n"
        import threading
        failed: list = []

        def write():
            try:
                self.tree.proc.stdin.write(data)
                self.tree.proc.stdin.flush()
            except (OSError, ValueError):
                failed.append(True)
        writer = threading.Thread(target=write, daemon=True)
        self.writer = writer
        writer.start()
        writer.join(self.deadline_s)
        if writer.is_alive():
            raise Refused("deadline")  # a provider that stops reading cannot hold the host past the deadline
        if failed:
            raise Refused("closed")

    def receive(self) -> dict:
        import queue
        try:
            kind, raw = self.lines.get(timeout=self.deadline_s)
        except queue.Empty:
            raise Refused("deadline") from None
        if kind != "line":
            raise Refused("closed" if kind == "closed" else "too-long")
        if raw.startswith(b"\xef\xbb\xbf") or raw.endswith(b"\r"):
            raise Refused("framing")
        message = strict_load(raw)
        if not isinstance(message, dict) or not isinstance(message.get("type"), str):
            raise Refused("malformed")
        self.transcript.append({"to": "kernel", "message": message})
        return message

    def ask(self, capability: str, body: dict) -> dict:
        """Send one request and return the body of its result."""
        self.next_id += 1
        ident = str(self.next_id)
        self.send({"type": "request", "id": ident, "deadline_ms": self.deadline_ms, "capability": capability, "body": body})
        answer = self.receive()
        if answer.get("id") != ident:
            raise Refused("wrong-id")
        if answer.get("type") == "error":
            raise Refused("provider-error")
        if answer.get("type") != "result" or not isinstance(answer.get("body"), dict):
            raise Refused("unexpected")
        if answer.get("capability") != capability:
            raise Refused("wrong-capability")
        self.last_request = ident
        return answer["body"]

    def close(self) -> None:
        try:
            if self.writer is None or not self.writer.is_alive():
                self.send({"type": "shutdown"})
                self.tree.proc.wait(timeout=1)  # a provider is given a moment to exit on its own
        except (Refused, subprocess.TimeoutExpired):
            pass
        self.tree.end()
        for reader, pipe in self.readers:
            reader.join(timeout=1)
            if not reader.is_alive():  # close can block on a buffered stream still being read
                pipe.close()
        if self.writer is not None:
            self.writer.join(timeout=1)
            if self.writer.is_alive():
                return  # closing a buffered stream while its writer is blocked can hang
        try:
            self.tree.proc.stdin.close()
        except OSError:
            pass  # the provider stopped reading; close still releases the underlying pipe


def depth(value) -> int:
    """How deep objects and lists nest, without recursion, so no depth crashes the reader."""
    deepest, todo = 0, [(value, 0)]
    while todo:
        here, level = todo.pop()
        if isinstance(here, (dict, list)):
            level += 1
            deepest = max(deepest, level)
            todo.extend((v, level) for v in (here.values() if isinstance(here, dict) else here))
    return deepest


def no_repeats(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate-key")
        out[key] = value
    return out


def no_fractions(text):
    raise ValueError("not-an-integer")


def safe_integer(text):
    value = int(text)
    if abs(value) > 2 ** 53 - 1:
        raise ValueError("not-an-integer")  # beyond this, a number cannot be read the same everywhere
    return value


def half_pair(value) -> bool:
    """Whether a string anywhere in the value holds half of a UTF-16 pair. Without recursion."""
    todo = [value]
    while todo:
        here = todo.pop()
        if isinstance(here, str):
            if any(0xD800 <= ord(c) <= 0xDFFF for c in here):
                return True
        elif isinstance(here, dict):
            todo.extend(here.keys())
            todo.extend(here.values())
        elif isinstance(here, list):
            todo.extend(here)
    return False


def not_json(text):
    raise ValueError("malformed")  # NaN and Infinity are not JSON, whatever Python's reader allows


# What a check calls each reason of the canonical encoding (conformance/README.md, "Reading in a check").
WIRE_REASONS = {"not-json": "malformed", "duplicate-key": "duplicate-key", "not-an-integer": "not-an-integer",
                "integer-out-of-range": "not-an-integer", "invalid-string": "encoding"}


def strict_load(raw: bytes, limit: int | None = 64):
    """Read one JSON text as the canonical encoding writes it, or raise Refused with the reason. Nesting deeper
    than `limit` is `too-deep`; with no limit, only what the reader cannot hold is. Which fault of several gives the
    reason is rule 10 of the encoding, and it is looked for only in a text that is refused."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("encoding") from None
    try:
        value = json.loads(text, object_pairs_hook=no_repeats, parse_float=no_fractions, parse_int=safe_integer, parse_constant=not_json)
    except (ValueError, RecursionError) as err:
        fallback = "too-deep" if isinstance(err, RecursionError) else "malformed"
    else:
        if not half_pair(value):
            if limit is not None and depth(value) > limit:
                raise Refused("too-deep")
            return value
        fallback = "encoding"
    # The decoder can stop early, even before an error that takes precedence over depth.
    reason = canonical.fault(text)
    raise Refused(WIRE_REASONS[reason] if reason else fallback)


TOOL_NAME_TEXT = re.compile(r"[A-Za-z0-9._-]+")


def takes_for_granted(value) -> bool:
    """Whether this is a list of what a provider takes for granted (decision 0093, rule 2): texts, none of them empty."""
    return isinstance(value, list) and all(isinstance(text, str) and text != "" for text in value)


def manifest_has_its_shape(manifest) -> bool:
    # The manifest must name the protocol version hello offered, 0.2 (issue 335).
    if not isinstance(manifest, dict) or manifest.get("protocol") != "0.2" or not isinstance(manifest.get("capabilities"), list):
        return False
    if message_schemas.unknown_field("manifest", manifest):
        return False  # what it says would go unread (decision 0103)
    names = []
    for item in manifest["capabilities"]:
        if not isinstance(item, dict) or not isinstance(item.get("capability"), str):
            return False
        names.append(item["capability"])
        strength = item.get("strength")
        if item["capability"] in CHECKED_UNDER.values() and "strength" in item:  # given as null is given
            if not isinstance(strength, dict) or not isinstance(strength.get("class"), str) or strength.get("rank") not in RANKS:
                return False
    if len(names) != len(set(names)) or not takes_for_granted(manifest.get("trusted_base")):
        return False
    tools = manifest.get("tools")  # a manifest without a list of tools is not read as declaring none
    return isinstance(tools, list) and all(isinstance(t, dict) and isinstance(t.get("name"), str) and TOOL_NAME_TEXT.fullmatch(t["name"])
                                           and isinstance(t.get("constraint", ""), str)
                                           and ("in_project" not in t or isinstance(t["in_project"], str) and t["in_project"] != "") for t in tools)


def description_has_its_shape(run) -> bool:
    def objects(value, *fields):
        return isinstance(value, list) and all(isinstance(v, dict) and all(isinstance(v.get(f), str) for f in fields) for v in value)
    if not isinstance(run, dict) or message_schemas.unknown_field("next", run):
        return False  # a field that nobody knows would go unread (decision 0103)
    program = run.get("program")
    return (isinstance(program, dict) and isinstance(program.get("tool"), str) and isinstance(program.get("path"), str)
            and isinstance(run.get("args"), list) and objects(run.get("inputs"), "path", "identity") and objects(run.get("outputs"), "path")
            and all(all(key not in output or type(output[key]) is bool for key in ("directory", "optional"))
                    for output in run["outputs"])
            and objects(run.get("tools"), "name", "digest") and isinstance(run.get("platform"), dict)
            and ("cwd" not in run or isinstance(run["cwd"], str))
            and ("limits" not in run or (isinstance(run["limits"], dict) and all(type(v) is int for v in run["limits"].values()))))


def declared_strength(manifest: dict, capability: str) -> dict | None:
    for item in manifest["capabilities"]:
        if item["capability"] == capability and "strength" in item:
            return item["strength"]
    return None


def ceiling(manifest: dict, capability: str) -> str | None:
    strength = declared_strength(manifest, capability)
    return strength["rank"] if strength else None


def run_key(check_key: str, number: int, description: dict) -> str:
    """The key one run of a check is submitted under. It includes the run's number,
    so a second run with the same description is never answered from the first."""
    return canonical.identity({"check": check_key, "run": number, "description": canonical.identity(description)})


def plain_file(root: pathlib.Path, relative: str, maximum: int | None = 64 * 1024 * 1024) -> bool:
    """A regular file within the given size limit, reached without following links."""
    import os
    import stat
    here = root
    for part in relative.split("/"):
        here = here / part
        try:
            mode = os.lstat(here).st_mode
        except OSError:
            return False
        if stat.S_ISLNK(mode):
            return False
    info = os.lstat(here)
    return stat.S_ISREG(info.st_mode) and (maximum is None or info.st_size <= maximum)


def rehash(item: dict, root: pathlib.Path) -> None:
    """A provider's word for what a file contains is never taken: the bytes are hashed again."""
    path = root / item["path"]
    if not path.is_file() or "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() != item.get("identity"):
        raise Refused("identity-mismatch")


class DirectoryReader:
    """The configured backend holds its roots from readiness until the caller closes it."""

    def __init__(self, command: list[str], root: pathlib.Path, *, retain: pathlib.Path | None = None):
        argv = command if retain is None else [*command, "retain", str(retain)]
        self.tree = provider_host.Tree(argv, cwd=root, new_group=retain is None)
        self.lines: queue.Queue = queue.Queue()
        self.log = {"bytes": 0, "kept": b"", "truncated": False}
        self.retain = retain is not None
        self.closed = False
        self.next_id = 0
        self.reading = threading.Thread(target=provider_host.read_lines,
                                        args=(self.tree.proc.stdout, 8 << 20, self.lines), daemon=True)
        self.logging = threading.Thread(target=provider_host.drain,
                                        args=(self.tree.proc.stderr, 4096, self.log), daemon=True)
        self.reading.start()
        self.logging.start()
        try:
            if self.receive() != {"type": "ready"}:
                raise Refused("output-reader-not-ready")
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.tree.end()
        self.reading.join(timeout=1)
        self.logging.join(timeout=1)
        for stream in (self.tree.proc.stdin, self.tree.proc.stdout, self.tree.proc.stderr):
            stream.close()

    def receive(self):
        try:
            kind, raw = self.lines.get(timeout=30)
        except queue.Empty as err:
            raise Refused("output-reader-deadline") from err
        if kind != "line" or raw.startswith(b"\xef\xbb\xbf") or raw.endswith(b"\r"):
            raise Refused("bad-output-reader-reply")
        try:
            return strict_load(raw)
        except Refused as err:
            raise Refused("bad-output-reader-reply") from err

    def measure(self, path: str, *, optional: bool = False) -> dict | None:
        if not isinstance(path, str) or pathcheck.check(path.encode("utf-8", errors="surrogatepass")) is not None:
            raise Refused("bad-output-directory")
        if self.closed:
            raise Refused("output-reader-closed")
        self.next_id += 1
        request = {"type": "measure", "id": self.next_id, "path": path, "optional": optional}
        line = json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            self.tree.proc.stdin.write(line)
            self.tree.proc.stdin.flush()
            answer = self.receive()
            if not isinstance(answer, dict) or type(answer.get("id")) is not int or answer["id"] != self.next_id:
                raise Refused("output-reader-mismatched-reply")
        except (OSError, ValueError) as err:
            self.close()
            raise Refused("output-reader-closed") from err
        except Refused:
            self.close()
            raise
        if self.retain:
            try:
                if self.tree.proc.wait(timeout=5) != 0:
                    raise Refused("output-reader-failed")
            except subprocess.TimeoutExpired as err:
                raise Refused("output-reader-deadline") from err
        if optional and answer == {"type": "absent", "id": self.next_id}:
            return None
        if answer == {"type": "error", "id": self.next_id}:
            raise Refused("bad-output-directory")
        if (set(answer) != {"type", "id", "entries"} or answer["type"] != "measured"
                or not isinstance(answer["entries"], list)):
            self.close()
            raise Refused("bad-output-reader-reply")
        entries = answer["entries"]
        paths = []
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                raise Refused("bad-output-directory")
            relative = entry["path"]
            if pathcheck.check(relative.encode("utf-8", errors="surrogatepass")) is not None:
                raise Refused("bad-output-directory")
            if entry.get("kind") == "file":
                if (set(entry) != {"path", "kind", "identity"} or not isinstance(entry["identity"], str)
                        or re.fullmatch(r"sha256:[0-9a-f]{64}", entry["identity"]) is None):
                    raise Refused("bad-output-directory")
            elif entry.get("kind") != "directory" or set(entry) != {"path", "kind"}:
                raise Refused("bad-output-directory")
            paths.append(relative)
        if len(set(paths)) != len(paths) or paths != canonical.sort_set(paths) or pathcheck.collisions(paths):
            raise Refused("bad-output-directory")
        return {"entries": entries, "identity": canonical.identity({"directory": 1, "entries": entries})}


def check_captured_output(report: dict, root: pathlib.Path) -> None:
    """Verify the bytes the executor names before the provider sees the report."""
    if "captured_output" not in report:
        return
    capture = report["captured_output"]
    if (not isinstance(capture, dict) or set(capture) - {"path", "identity", "name"}
            or not isinstance(capture.get("path"), str) or not isinstance(capture.get("identity"), str)
            or ("name" in capture and (not isinstance(capture["name"], str) or not 1 <= len(capture["name"]) <= 512))):
        raise Refused("bad-report-capture")
    relative = capture["path"]
    if pathcheck.check(relative.encode("utf-8", errors="surrogatepass")) is not None or not plain_file(root, relative, maximum=None):
        raise Refused("bad-path")
    with (root / relative).open("rb") as captured:
        digest = hashlib.file_digest(captured, "sha256").hexdigest()
    if "sha256:" + digest != capture["identity"]:
        raise Refused("identity-mismatch")


def check_output_directories(run: dict, report: dict, reader: DirectoryReader | None) -> None:
    declared = [item for item in run.get("outputs", []) if item.get("directory") is True]
    expected = {item["path"]: item.get("optional") is True for item in declared}
    if len(expected) != len(declared) or (expected and reader is None):
        raise Refused("run-output-mismatch")
    outputs = report.get("outputs", [])
    if not isinstance(outputs, list):
        if expected:
            raise Refused("run-output-mismatch")
        return

    checked = set()
    for item in outputs:
        if not isinstance(item, dict):
            if expected:
                raise Refused("run-output-mismatch")
            continue
        path = item.get("path")
        named = isinstance(path, str) and path in expected
        if item.get("directory") is not True:
            if named or "directory" in item:
                raise Refused("run-output-mismatch")
            continue
        if not named or path in checked or set(item) != {"path", "stored", "identity", "directory", "entries"}:
            raise Refused("run-output-mismatch")
        if reader is None or reader.measure(item["stored"]) != {"entries": item["entries"], "identity": item["identity"]}:
            raise Refused("run-output-mismatch")
        checked.add(path)
    if any(not optional and path not in checked for path, optional in expected.items()):
        raise Refused("run-output-mismatch")


def ascii_lower(text: str) -> str:
    """Lower-case ASCII letters only: rule 8 folds no other case."""
    return text.translate(str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"))


def check_run_description(run: dict, manifest: dict, known_inputs: dict[str, str], known_tools: dict[str, str],
                          platform: dict | None = None, named_files: set[str] | None = None) -> None:
    """The rules a run description must keep before anything is executed.
    `known_tools` gives the digest of each tool the check was given: the ones its result is keyed by.
    `platform` is the platform the check was asked for; `named_files` the files its obligation names."""
    if not description_has_its_shape(run):
        raise Refused("bad-description")
    if platform is not None and run.get("platform") != platform:
        raise Refused("platform-mismatch")  # a run must target the platform the check was asked for
    declared = {t["name"] for t in manifest.get("tools", [])}
    program = run.get("program", {})
    named = [program.get("tool")] + [name for a in run.get("args", []) if isinstance(a, str) for name in TOOL_NAME.findall(a)]
    if any(tool not in declared for tool in named):
        raise Refused("undeclared-tool")
    if any(tool not in known_tools for tool in named):
        raise Refused("tool-not-in-key")  # declared, but not among the tools this check was given
    if any(tool not in {t.get("name") for t in run.get("tools", [])} for tool in named):
        raise Refused("tool-not-in-run")  # a tool the run uses is pinned in its own tools, or its digest is never checked
    # Each rule is checked over every entry before the next rule.
    if any(not isinstance(item, dict) or item.get("name") not in known_tools for item in run.get("tools", [])):
        raise Refused("tool-not-in-key")
    if any(item.get("digest") != known_tools.get(item["name"]) for item in run.get("tools", [])):
        raise Refused("tool-digest-mismatch")  # the run would use another tool than the one the result is keyed by
    placed = [m for a in run.get("args", []) if isinstance(a, str) for m in TOOL_FILE.findall(a)]
    for path in ([program.get("path", "")] + [f.get("path", "") for f in run.get("inputs", []) + run.get("outputs", [])]
                 + [path for _, path in placed] + ([run["cwd"]] if "cwd" in run else [])):
        if pathcheck.check(str(path).encode("utf-8", errors="surrogatepass")) is not None:
            raise Refused("bad-path")
    # Arguments by allowlist, not by looking for what is forbidden: that can never be complete.
    # An argument with any character that can start or join a path must be, exactly, one of the
    # run's input files or one file of a declared tool. Anything else is a word: an option, a number.
    inputs = {f.get("path") for f in run.get("inputs", [])}
    for arg in run.get("args", []):
        text = str(arg)
        if text in inputs or TOOL_FILE.fullmatch(text) or "\x00" in text:
            continue  # a NUL byte is refused below, under its own reason
        if PATHLIKE.search(text):
            raise Refused("bad-path")  # an argument may name only the run's own files, and only as a whole argument
    if "env" in run:
        raise Refused("env-not-allowed")  # a variable can change what a program loads; any env field is refused, whatever its value
    taken = {ascii_lower(p) for p in inputs | set(known_inputs)}
    for output in run["outputs"]:
        path = ascii_lower(output["path"])
        if path in taken:
            raise Refused("output-overwrites-input")
        if output.get("directory") is True:
            folded = pathcheck.fold(output["path"])
            if any(key == folded or key.startswith(folded + "/")
                   for key in map(pathcheck.fold, inputs | set(known_inputs))):
                raise Refused("output-overwrites-input")
    if any(item["path"] not in known_inputs for item in run.get("inputs", [])):
        raise Refused("input-not-in-key")
    if any(known_inputs[item["path"]] is not None and item.get("identity") != known_inputs[item["path"]] for item in run.get("inputs", [])):
        raise Refused("identity-mismatch")
    if not isinstance(run.get("args"), list) or not all(isinstance(a, str) and "\x00" not in a for a in run["args"]):
        raise Refused("bad-arguments")
    if named_files is not None and not named_files <= {f.get("path") for f in run.get("inputs", [])}:
        raise Refused("missing-input")  # a run must be given every file its obligation names


def reach_has_its_shape(reach) -> bool:
    """How far a result says it looked (decision 0080): whether the search was finished, and what the provider states
    about it, as names with whole numbers or strings."""
    return (isinstance(reach, dict) and set(reach) == {"finished", "stated"} and isinstance(reach["finished"], bool)
            and isinstance(reach["stated"], dict) and all(type(value) in (int, str) for value in reach["stated"].values()))


def check_final(final: dict, manifest: dict, capability: str, runs_done: int, root: pathlib.Path = ROOT) -> None:
    """The rules a final answer must keep."""
    if not isinstance(final, dict) or message_schemas.unknown_field("final", final):
        raise Refused("bad-final")
    attachments = final.get("attachments", [])
    if not isinstance(attachments, list) or not all(isinstance(a, dict) and isinstance(a.get("path"), str) and isinstance(a.get("identity"), str) for a in attachments):
        raise Refused("bad-final")
    if "reach" in final and not reach_has_its_shape(final["reach"]) or "trusted_base" in final and not takes_for_granted(final["trusted_base"]):
        raise Refused("bad-final")
    # Each rule is checked over every attachment before the next rule.
    for item in attachments:
        if pathcheck.check(item["path"].encode("utf-8", errors="surrogatepass")) is not None or not plain_file(root, item["path"]):
            raise Refused("bad-path")
    for item in attachments:
        rehash(item, root)
    if final.get("verdict") not in ("passed", "failed", "error", "unsupported"):
        raise Refused("bad-verdict")
    if final["verdict"] in ("passed", "failed"):
        if runs_done == 0:
            raise Refused("verdict-without-run")
        strength = final.get("strength")
        top, got = ceiling(manifest, capability), strength.get("rank") if isinstance(strength, dict) else None
        if got not in RANKS or top is None or RANKS.index(got) > RANKS.index(top):
            raise Refused("strength-above-ceiling")
        if final["strength"].get("class") != declared_strength(manifest, capability).get("class"):
            raise Refused("strength-class-mismatch")  # a test is not a proof, whatever its rank
        if final["verdict"] == "passed" and "reach" in final and not final["reach"]["finished"]:
            raise Refused("unfinished-pass")  # a tool that stopped early has shown nothing about the rest


# How a run can be cut short, in the protocol's words for an executor's report: each is the host's reason (decision 0080).
CUT_SHORT = ("timed-out", "cancelled", "limit-exceeded")


def verdict_of(driven: dict) -> str:
    """The verdict of a check that was driven to its end. Only the executor's report makes one `unavailable`: the mark
    stands outside the final, so no reason that a provider gives can set it."""
    return "unavailable" if driven.get("unavailable") else driven["final"]["verdict"]


def check_steps(session: Session, obligation: dict, inputs: list[dict], tools: list[dict], platform: dict,
                root: pathlib.Path = ROOT, *, reader: DirectoryReader | None = None):
    """Take one obligation through start, runs and final, one run at a time: a generator that yields
    `(number, description, run_key)` for each run it needs and is sent the executor's report for it, and returns
    `{"final", "runs", "run_keys"}` (with `"unavailable": True` when the executor said so, and `"by_provider": True` when
    the final is the provider's own). Refused as the host checks say. Several of these can be advanced side by side, so
    that their runs go to the executor together."""
    known, named = {f["path"]: f["identity"] for f in inputs}, named_files(obligation)
    if not named <= set(known):
        raise Refused("unknown-file")  # an obligation names a file the check was not given
    capability = CHECKED_UNDER[obligation["kind"]]
    known_tools = {t["name"]: t["digest"] for t in tools}
    check_key = canonical.identity({"obligation": obligation, "inputs": inputs})
    keys: list[str] = []
    body = session.ask(capability, {"op": "start", "obligation": obligation, "inputs": inputs, "tools": tools, "platform": platform})
    check_id, runs = session.last_request, 0
    while True:
        # Nothing stands beside a run or a final, so what a provider says there is refused and not dropped without a word: its
        # further inputs, for example (issue 225, decision 0103).
        if set(body) not in ({"next"}, {"final"}):
            raise Refused("neither-or-both")
        if "final" in body:
            check_final(body["final"], session.manifest, capability, runs, root)
            return {"final": body["final"], "runs": runs, "run_keys": keys, "by_provider": True}
        if runs >= MAX_RUNS:
            raise Refused("too-many-runs")  # refused when the next run is asked for, before it starts
        if not description_has_its_shape(body["next"]):
            raise Refused("bad-description")
        check_run_description(body["next"], session.manifest, known, known_tools, platform, named)
        keys.append(run_key(check_key, runs + 1, body["next"]))
        report = yield (runs + 1, body["next"], keys[-1])
        runs += 1
        end = report.get("end")
        if end != "exited":
            # Only the executor's report makes a check unavailable, so the mark is kept outside the final,
            # where nothing a provider says can set it.
            reason = "executor-unavailable" if end == "unavailable" else end if end in CUT_SHORT else "run-report-mismatch"
            return {"final": {"verdict": "error", "reason": reason}, "runs": runs, "run_keys": keys, "unavailable": end == "unavailable"}
        # What the executor says ran must be what was asked for: another platform or another tool is an
        # error, never a result (protocol/messages.schema.json, run_report).
        # Compared as JSON text, so that names of any type sort without failing.
        asked_tools = sorted(json.dumps([t.get("name"), t.get("digest")]) for t in body["next"].get("tools", []))
        ran = report.get("tools_ran")
        ran_tools = (sorted(json.dumps([t.get("name"), t.get("digest")]) for t in ran)
                     if isinstance(ran, list) and all(isinstance(t, dict) for t in ran) else None)
        if report.get("platform") != body["next"].get("platform") or ran_tools != asked_tools:
            return {"final": {"verdict": "error", "reason": "run-report-mismatch"}, "runs": runs, "run_keys": keys}
        try:
            check_output_directories(body["next"], report, reader)
            check_captured_output(report, root)
        except (Refused, OSError):
            return {"final": {"verdict": "error", "reason": "run-output-mismatch"}, "runs": runs, "run_keys": keys}
        body = session.ask(capability, {"op": "run.result", "check": check_id, "run": runs, "report": report})


def drive_check(session: Session, obligation: dict, inputs: list[dict], tools: list[dict], report_for,
                root: pathlib.Path = ROOT, *, reader: DirectoryReader | None = None) -> dict:
    """Take one obligation through start, runs and final. `report_for(run_number, description)` returns
    the executor's report for a run, or None if there is none yet, in which case the description is returned."""
    steps = check_steps(session, obligation, inputs, tools, platform(), root, reader=reader)
    try:
        number, description, key = next(steps)
        while True:
            report = report_for(number, description)
            if report is None:
                return {"pending": description, "run_key": key}
            number, description, key = steps.send(report)
    except StopIteration as done:
        return done.value


# What the provider said it could not make into a check, last time it was asked. A run is not
# green while this is not empty: a case that cannot be checked is not a case that passed.
REFUSED_BY_PROVIDER: list[str] = []
DECLARED_INPUTS: dict = {}  # obligation name -> the paths its checks may read, as the provider listed them


RANGE_END = r"[!-.0-9;-Z^-~]"  # printable ASCII but / : [ \\ ]
PATTERN_SEGMENT = re.compile(rf"(?:[^\[\]\\*:]|\*|\[{RANGE_END}-{RANGE_END}\])+")


def pattern_ok(pattern) -> bool:
    """A match pattern as the project file may hold it: a relative path whose segments are not empty, `.` or
    `..`, hold no backslash or colon, hold two stars next to each other only as the whole segment `**`, and use `[` only
    as a range `[a-b]` of two printable ASCII characters other than `/`, `:`, `[`, `\\` and `]`, a no later than b."""
    if not isinstance(pattern, str) or not pattern or pattern.startswith("/"):
        return False
    for seg in pattern.split("/"):
        if seg in ("", ".", "..") or not PATTERN_SEGMENT.fullmatch(seg) or ("**" in seg and seg != "**"):
            return False
        for low, high in re.findall(r"\[(.)-(.)\]", seg):
            if low > high:
                return False
    return True


def segment_matches(pattern: str, name: str) -> bool:
    """One path segment against one pattern segment: `*` is any run of characters, `[a-b]` one character from a
    to b, anything else itself. There is no `?` and no escape; `**` is path_matches' own. The pattern is one pattern_ok accepts.
    The cost is the length of the pattern times the length of the name, whatever the number of stars: the matcher
    keeps the set of positions in the pattern that the name read so far can have reached, and never tries a split twice."""
    tokens: list[tuple[str, str, str]] = []
    at = 0
    while at < len(pattern):
        if pattern[at] == "*":
            tokens.append(("*", "", ""))
            at += 1
        elif pattern[at] == "[":
            tokens.append(("[", pattern[at + 1], pattern[at + 3]))
            at += 5
        else:
            tokens.append(("c", pattern[at], pattern[at]))
            at += 1

    def settle(position: int, into: set[int]) -> None:
        into.add(position)
        while position < len(tokens) and tokens[position][0] == "*":  # a star may match nothing
            position += 1
            into.add(position)

    reached: set[int] = set()
    settle(0, reached)
    for char in name:
        following: set[int] = set()
        for position in reached:
            if position == len(tokens):
                continue
            kind, low, high = tokens[position]
            if kind == "*":
                settle(position, following)  # one more character for the star, and whatever follows it
            elif low <= char <= high:
                settle(position + 1, following)
        reached = following
        if not reached:
            return False
    return len(tokens) in reached


def path_matches(pattern: str, rel: str) -> bool:
    """A path against a pattern, both split at `/`: a segment `**` stands for any number of whole segments, none
    included, and every other segment for one that segment_matches accepts. The cost is the number of the pattern's
    segments times the number of the path's: `reached` holds how many of the path's segments the pattern read so far
    can have taken, and no split is tried twice."""
    parts = rel.split("/")
    reached = {0}
    for segment in pattern.split("/"):
        if segment == "**":
            reached = set(range(min(reached), len(parts) + 1))
        else:
            reached = {at + 1 for at in reached if at < len(parts) and segment_matches(segment, parts[at])}
        if not reached:
            return False
    return len(parts) in reached


def is_junction(path) -> bool:
    """A Windows junction, a link that is_symlink does not report."""
    check = getattr(pathlib.Path(path), "is_junction", None)
    return bool(check and check())


class Unreadable(Exception):
    """A folder or file under the root that cannot be read: a listing without it would look whole."""


def regular_files(root: pathlib.Path) -> list[str]:
    """Every regular file under root by relative path, reached without a link (a junction included) at any step, none
    with a segment `.git`. Entries are told apart by what the folder listing says of them, not by following them; a
    folder it walks that cannot be listed raises Unreadable. A file found this way that cannot be read is found
    unreadable when it is read."""
    found, todo = [], [pathlib.Path(root)]
    while todo:
        here = todo.pop()
        try:
            entries = list(os.scandir(here))
        except OSError as err:
            raise Unreadable(f"{here}: {err}") from None
        for entry in entries:
            if entry.name == ".git" or entry.is_symlink() or is_junction(entry.path):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    todo.append(pathlib.Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    found.append(pathlib.Path(entry.path).relative_to(root).as_posix())
            except OSError as err:
                raise Unreadable(f"{entry.path}: {err}") from None
    return found


def claimed(root: pathlib.Path, patterns: list[str]) -> list[str]:
    """The regular files under root, by relative path, that one of the patterns matches."""
    return sorted({rel for rel in regular_files(root) if any(path_matches(pattern, rel) for pattern in patterns)})


def binding(name: str) -> dict:
    """A binding of the project file, by name."""
    project = tomllib.loads((ROOT / "dodona.toml").read_text(encoding="utf-8"))
    return next(b for b in project["binding"] if b["name"] == name)


def list_project(session: Session, root: pathlib.Path) -> tuple[list[dict], list[dict]]:
    files = [file_ref(root / p, root) for p in claimed(root, binding("kernel-models")["match"])]
    body = session.ask("obligation.enumerate", {"binding": "kernel-models", "definitions": [], "files": files})
    if unknown := message_schemas.unknown_field("obligation.enumerate", body):
        raise Refused("bad-answer", unknown)
    paths = [f["path"] for f in files]
    DECLARED_INPUTS.clear()
    obligations = []
    for wire_obligation in body["obligations"]:
        # Keep the recorded provider message intact when making the host's internal obligation.
        o = dict(wire_obligation, binding="kernel-models")
        fill_lists(o, paths)
        declared = o.pop("inputs")
        if not isinstance(declared, list) or not all(isinstance(p, str) for p in declared) \
                or declared != sorted(set(declared)) or not set(declared) <= set(paths):
            raise Refused("bad-inputs")
        DECLARED_INPUTS[o.get("name")] = declared
        obligations.append(o)
    REFUSED_BY_PROVIDER[:] = sorted(r.get("name", "?") for r in body.get("rejected", []))
    names = [o["name"] for o in obligations]
    if len(names) != len(set(names)):
        raise Refused("duplicate-obligation")
    return obligations, files


def floor_digest(tool: dict) -> str:
    """The digest a result's key holds for a tool accepted from a floor version on: the floor itself, so that a newer
    build does not make results stale, and a change of floor does."""
    return hashlib.sha256(f"{tool['name']}>={tool['floor']}".encode("utf-8")).hexdigest()


def version_tuple(text) -> tuple | None:
    found = re.fullmatch(r"([0-9]+(?:\.[0-9]+)*)", text or "")
    return tuple(int(x) for x in found.group(1).split(".")) if found else None


def lock_tools() -> tuple[list[dict], dict]:
    """The tools as this site's pins give them (not yet a lock: decision 0026). A tool that is not pinned yet has a digest of zeros,
    which no measurement can equal, so nothing recorded in that state counts later. A tool pinned by a floor version has the
    floor's digest."""
    lock = json.loads((ROOT / ".github" / "site" / "pins.json").read_text(encoding="utf-8"))
    pinned = {t["name"]: t for t in lock["tools"]}
    return [{"name": n, "version": pinned[n]["version"],
             "digest": "sha256:" + (floor_digest(pinned[n]) if pinned[n].get("floor") else (pinned[n]["sha256"] or "0" * 64))}
            for n in sorted(pinned)], pinned


def tool_faults(pinned: dict, measured: dict, versions: dict) -> tuple[list, list]:
    """The tools not measured, and those measured to be other than pinned: for a floor, a version that cannot be read or is
    below the floor. Neither ever lets a run become a verdict."""
    unmeasured = [n for n in sorted(pinned) if not measured.get(pinned[n]["file"])]
    mismatched = []
    for n in sorted(pinned):
        tool = pinned[n]
        if tool.get("floor"):
            seen, floor = version_tuple(versions.get(tool["file"])), version_tuple(tool["floor"])
            # The floor or any later version, a new major release included: an upgrade of the site's tool neither
            # stops the checks nor makes their results stale (the key holds the floor); each result records the
            # version it ran on, outside the key, so a difference a new version makes stays visible.
            if seen is None or floor is None or seen < floor:
                mismatched.append(n)
        elif tool["sha256"] is not None and measured.get(tool["file"]) != tool["sha256"]:
            mismatched.append(n)
    return unmeasured, mismatched


def named_files(obligation: dict) -> set[str]:
    """Every file that an obligation names, in whatever role."""
    return {path for role in ROLES for path in obligation.get(role, [])}


def mapping_fits_the_kind(obligation: dict) -> bool:
    """A conformance check names at least one file that ties its two sides, and no other kind has such a list (decision 0100, rule 2)."""
    if obligation.get("kind") != "conformance":
        return "mapping" not in obligation
    mapping = obligation.get("mapping")
    return isinstance(mapping, list) and mapping != [] and all(isinstance(path, str) for path in mapping)


def fault_of_lists(obligation: dict) -> str | None:
    """What is wrong with the lists of files that an obligation names, or None (decision 0100, rules 3 and 4). None has been left out."""
    lists = {role: obligation[role] for role in ROLES if role in obligation}
    for role, paths in lists.items():
        if paths != canonical.sort_set(paths):
            first = next(path for before, path in itertools.pairwise(paths) if [before, path] != canonical.sort_set([before, path]))
            return f"`{role}` is not sorted, or holds a file twice: {first} is the first out of place"
    if obligation["kind"] == "conformance":
        for role, paths in lists.items():
            if not paths:
                return f"`{role}` holds no file"
        for one, other in itertools.combinations(lists, 2):
            if both := canonical.sort_set(set(lists[one]) & set(lists[other])):
                return f"`{one}` and `{other}` both hold {both[0]}"
    return None


def fill_lists(obligation: dict, files: list[str]) -> None:
    """The two lists an obligation may leave out (decision 0086), as if its provider had written them: without `inputs` its
    check may read every file the request listed, and without `targets` it targets each of its inputs that has no other role
    (decision 0100). Where `inputs` is no list of paths there is nothing to take the targets from, and it is refused next."""
    inputs = obligation.setdefault("inputs", files)
    if "targets" not in obligation:
        named = named_files(obligation)
        paths = isinstance(inputs, list) and all(isinstance(path, str) for path in inputs)
        obligation["targets"] = [path for path in inputs if path not in named] if paths else []


def set_digest(members) -> str:
    """What a key holds for a list of files: the identity of the list, sorted and each member once (decision 0086)."""
    return canonical.identity(canonical.sort_set(list(members)))


def key_lists(obligation: dict, files: list[dict]) -> dict:
    """What a key holds for each list of files, given all the files that a check may read, with their identities. In `closure` a file
    is its name and its content: renaming or swapping two files is a change. In the key of a conformance check that is so in each role
    (decision 0100, rule 5); in any other key a role holds the content alone."""
    placed = {file["path"]: canonical.identity({"path": file["path"], "identity": file["identity"]}) for file in files}
    content = {file["path"]: file["identity"] for file in files}
    in_a_role = placed if obligation["kind"] == "conformance" else content
    lists = {role: set_digest(in_a_role[path] for path in obligation[role] if path in in_a_role) for role in ROLES if role in obligation}
    return {**lists, "closure": set_digest(placed.values())}


def question(binding: str, obligation: dict) -> str:
    """What a key says of the obligation itself: its binding, its name and, for a planted defect, whose check it must break (decision 0102)."""
    of = {"defect_of": obligation["defect_of"]} if "defect_of" in obligation else {}
    return canonical.identity({"binding": binding, "name": obligation["name"], **of})


def preimage(obligation: dict, inputs: list[dict], tools: list[dict], manifest: dict) -> dict:
    """The inputs a result depends on (conformance/vectors/core-key.json)."""
    return {"obligation": question(obligation["binding"], obligation), "kind": obligation["kind"],
            "inputs": {**key_lists(obligation, inputs), "tools": [{"name": t["name"], "digest": t["digest"]} for t in tools],
                       "config": canonical.identity(obligation["config"]), "expect": obligation["expect"]},
            # The version a provider states is its word; its code is what ran. Both are in the key.
            "provider": {"name": manifest["name"], "version": f"{manifest['version']}+{provider_code()}+{runner_code()}", "protocol": manifest["protocol"]}}


def named(place: dict) -> str:
    """A platform as evidence names it: the operating system and the architecture."""
    return f"{place['os']}/{place['arch']}"


def platform_name() -> str:
    """The name of the platform this site asks for."""
    return named(platform())


def job_says(folder: pathlib.Path, name: str) -> dict | None:
    """One of the files in which a job's driver says what it measured or did; None if it isn't there or can't be read in one way only."""
    try:
        said = strict_load((folder / name).read_bytes())
    except (OSError, Refused):
        return None
    return said if isinstance(said, dict) else None


def where_it_ran(folder: pathlib.Path) -> dict | None:
    """The platform that a job measured, from its own file; None if that names no system or no architecture (issue 544)."""
    said = job_says(folder, "platform.json") or {}
    return said if all(isinstance(said.get(part), str) and said[part] for part in ("os", "arch")) else None


def saved_runs(folder: pathlib.Path) -> dict:
    """What `collect` saved. The platform is read from the job's own file each time, so no copy of it can say something else (issue 544)."""
    return {**json.loads((folder / "runs.json").read_text(encoding="utf-8")), "platform": where_it_ran(folder / "outputs")}


def runner_code() -> str:
    """A digest of the code that sends runs and judges what a provider says: a change to its rules makes earlier
    results stop counting, as a change to the provider does."""
    files = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in ("tools/host.py", ".github/site/batch_driver.py")}
    return canonical.identity(files)[len("sha256:"):][:16]


def provider_code() -> str:
    """A digest of every file of the provider, so a change to its code makes its results stop counting."""
    folder = ROOT / "providers" / "tlc"
    files = {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(folder.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
    return canonical.identity(files)[len("sha256:"):][:16]


def inputs_of(obligation: dict, files: list[dict]) -> list[dict]:
    """The files the provider said a check of this obligation may read."""
    wanted = set(DECLARED_INPUTS[obligation["name"]])
    return [f for f in files if f["path"] in wanted]


def collect(args) -> int:
    site = json.loads(args.site.read_text(encoding="utf-8"))
    out = args.out
    if (out / "outputs").exists():
        raise SystemExit(f"{out / 'outputs'} holds what an earlier collection brought back, and its files could pass for this one's: name a new folder")
    out.mkdir(parents=True, exist_ok=True)
    transcript: list = []
    where = site["tool_files"]
    tools, _ = lock_tools()
    chosen = json.loads(args.plan.read_text(encoding="utf-8")) if args.plan else None
    session = Session([sys.executable, str(ROOT / "providers" / "tlc" / "provider.py")], ROOT, transcript)
    try:
        obligations, files = list_project(session, ROOT)
        if chosen is not None:
            obligations = [o for o in obligations if o["name"] in set(chosen["run"])]
        pending = []
        for obligation in obligations:
            got = drive_check(session, obligation, inputs_of(obligation, files), tools, lambda n, d: None)
            if "pending" not in got:
                raise Refused("verdict-without-run")
            pending.append({"obligation": obligation, "run": got["pending"], "run_key": got["run_key"]})
    finally:
        session.close()
    bundle = pathlib.Path(tempfile.mkdtemp(prefix="dodona-collect-")) / "bundle"
    shutil.copytree(ROOT / "spec", bundle / "spec", ignore=shutil.ignore_patterns("runs", "*.md", "expected.json"))
    shutil.copy(ROOT / ".github" / "site" / "batch_driver.py", bundle / "batch_driver.py")
    cases = []
    for item in pending:
        run = item["run"]
        try:
            argv = [where[f"{run['program']['tool']}/{run['program']['path']}"]]
            argv += [TOOL_FILE.sub(lambda m: where[f"{m.group(1)}/{m.group(2)}"], arg) for arg in run["args"]]
        except KeyError as err:
            raise SystemExit(f"this site has no file for {err}; add it to tool_files") from None
        cases.append({"name": item["obligation"]["name"], "cwd": run.get("cwd", "."), "argv": argv})
    if args.dumps:
        # Not obligations yet: two models also write out every state they reach, for tools/check_states.py.
        for config in sorted(ROOT.glob("spec/*/dump.cfg")):
            if chosen is not None and config.parent.name not in chosen["dumps_run"]:
                continue
            folder = config.parent.relative_to(ROOT).as_posix()
            cases.append({"name": f"{config.parent.name}/dump", "cwd": folder, "keep": ["states.dump"],
                          "argv": [where["java/bin/java"], "-cp", where["tla2tools/tla2tools.jar"], "tlc2.TLC"] + DUMP_ARGS})
    if not cases:
        # Everything has a current result. Nothing is sent, and nothing new will be recorded.
        print("nothing to run: every check has a current result")
        job = {"reachable": True, "complete": True, "exit": None, "measured": {}, "versions": {}, "fetched": None}
    else:
        job = send_job(site, bundle, cases)
    reachable, complete, measured = job["reachable"], job["complete"], job["measured"]
    if reachable and job["fetched"] is not None:
        shutil.copytree(job["fetched"], out / "outputs")
    (out / "runs.json").write_text(json.dumps({"reachable": reachable, "complete": complete, "queue_exit": job["exit"], "sent": len(cases), "plan": chosen, "pending": pending, "measured": measured, "versions": job["versions"],
                                               "executor": site.get("executor_name", "site")}, indent=1) + "\n", encoding="utf-8")
    (out / "transcript-collect.json").write_text(json.dumps(transcript, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"obligations": len(pending), "reachable": reachable, "complete": complete}))
    return 0


# How many times one job is asked for, under its one request key, before it is reported as it stands (issue 345).
JOB_ATTEMPTS = 3
# How long to wait before asking again, so a queue that is restarting has time to answer (issue 345).
JOB_RETRY_PAUSE_SECONDS = 60


def send_job(site: dict, bundle: pathlib.Path, cases: list[dict]) -> dict:
    """Send cases to the site's executor as one job. The only place a job is sent from.

    A job counts as complete only if the executor's own client says it ended
    well AND the driver's end marker lists exactly the cases that were sent.
    Either alone is not enough: a queue can stop a job after its files are
    written, and files can be left by a job that was stopped. What each case
    printed and how it ended must have come back too, and the job must say which
    platform it ran on, which the driver measures. The site's command gets the
    name of the platform it needs as `{platform}` (issue 544).

    Each job gets one random request key, given to the site's command as
    `{request_key}`. Asking again under the same key returns the same job,
    queued, running or finished, never a new one. When the client's wait is
    lost (it exits other than 0 and no end marker was fetched), the fetched
    files are cleared and the same command is run again under the same key, up
    to JOB_ATTEMPTS times in all, so a job the queue kept and finished is
    collected instead of its cases ending cancelled. A job that ended badly on
    the queue is only reported again: no new work is started. Each ask again
    waits JOB_RETRY_PAUSE_SECONDS first, so a queue that is restarting has
    time to answer. A command
    without `{request_key}` is run once, since running it again would start
    new work. The rule for complete above is unchanged and applies to the last
    attempt.
    """
    where = site["tool_files"]
    dest = bundle.parent / "fetched"
    shutil.copy(ROOT / ".github" / "site" / "batch_driver.py", bundle / "batch_driver.py")
    _, pinned = lock_tools()
    versions = sorted({where[tool["file"]] for tool in pinned.values() if tool.get("floor") and tool["file"] in where})
    (bundle / "manifest.json").write_text(json.dumps({"out": "out", "cases": cases, "measure": sorted(set(where.values())), "versions": versions},
                                                     indent=1), encoding="utf-8")
    # Nothing in the bundle changes after this: a second ask under the same key must send the same inputs.
    values = {"source": str(bundle), "dest": str(dest), "timeout": str(site.get("batch_timeout_seconds", 3600)),
              "request_key": uuid.uuid4().hex, "platform": platform_name()}
    command = [part.format(**values) for part in site["batch_command"]]
    keyed = any("{request_key}" in part for part in site["batch_command"])
    print(f"sending {len(cases)} runs to the executor as one job", flush=True)
    for attempt in range(1, JOB_ATTEMPTS + 1):
        try:
            done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
            code, said = done.returncode, (done.stderr or done.stdout)[-300:].strip()
        except OSError as err:
            code, said = None, str(err)
            break  # nothing was started, so there is no job to ask for again
        fetched_now = dest / "out" if (dest / "out").exists() else dest
        if code == 0 or not keyed or (fetched_now / "complete.json").exists() or attempt == JOB_ATTEMPTS:
            break
        print(f"the executor's client exited with {code} and nothing marked the job ended; asking again for the same job "
              f"under its request key (attempt {attempt + 1} of {JOB_ATTEMPTS})", flush=True)
        shutil.rmtree(dest, ignore_errors=True)  # a client fetches only into a destination that is not there
        time.sleep(JOB_RETRY_PAUSE_SECONDS)
    fetched = dest / "out" if (dest / "out").exists() else dest
    reachable = fetched.exists() and any(fetched.glob("*/*.exit"))
    if not reachable:
        print("the executor returned nothing:", said)
    seen, seen_versions = job_says(fetched, "measured.json") or {}, job_says(fetched, "versions.json") or {}
    ran_on = where_it_ran(fetched)
    if ran_on and ran_on != platform():
        print(f"the job was given to a machine that says {ran_on}, and this site asks for {platform()}")
    marked = (job_says(fetched, "complete.json") or {}).get("cases") == [c["name"] for c in cases]
    whole = all((fetched / f"{case['name']}{kind}").is_file() for case in cases for kind in (".txt", ".exit"))
    complete = bool(reachable and code == 0 and marked and whole and ran_on)
    if reachable and not complete:
        print(f"the job did not end well (the executor's client exited with {code}; end marker {'present' if marked else 'missing'}; "
              f"outputs {'all there' if whole else 'missing'}; where it ran {'said' if ran_on else 'not said'}); nothing from it will be taken as a result")
    return {"reachable": bool(reachable), "complete": complete, "exit": code, "fetched": fetched, "platform": ran_on,
            "measured": {name: seen.get(path) for name, path in where.items()},
            "versions": {name: seen_versions.get(path) for name, path in where.items() if path in seen_versions}}


def job_tool_faults(runs: dict) -> tuple[list, list]:
    """The tools of a job not measured, and those measured to be other than pinned, from what the job recorded."""
    _, pinned = lock_tools()
    versions = runs.get("versions", {})
    return tool_faults(pinned, runs.get("measured", {}), versions if isinstance(versions, dict) else {})


def job_fault(runs: dict) -> str | None:
    """Why nothing from this job may be judged, measured against this site's pins; None if it may."""
    unmeasured, mismatched = job_tool_faults(runs)
    return proves_nothing(runs, unmeasured, mismatched)


def proves_nothing(runs: dict, unmeasured: list, mismatched: list) -> str | None:
    """Why no run of this job may become a verdict, or None if the job can be read."""
    if not runs.get("reachable"):
        return "unavailable"
    if not runs.get("complete"):
        return "job-incomplete"  # a job stopped part of the way proves nothing, whatever it left behind
    if runs.get("platform") != platform():
        return "platform-mismatch"  # a result from another platform does not count for this one
    if unmeasured:
        return "tool-unmeasured"  # never to be confused with a tool that is merely not pinned
    if mismatched:
        return "tool-mismatch"
    return None


def kernel(command: list[str], sub: str, payload: dict) -> dict:
    done = subprocess.run(command + [sub], input=json.dumps(payload).encode("utf-8"), capture_output=True, timeout=600)
    if done.returncode != 0:
        raise RuntimeError(f"the kernel exited with {done.returncode} on {sub}: {done.stderr.decode('utf-8', 'replace')[-200:]}")
    return json.loads(done.stdout.decode("utf-8"))


# How a dump model is run. Part of what a list of states depends on.
DUMP_ARGS = ["-workers", "1", "-config", "dump.cfg", "-dump", "states", "MCDump.tla"]


def dump_key(model_dir: pathlib.Path) -> str:
    """What a list of states written out by a dump model depends on: its files, how it is run, the pinned tools,
    and the code that runs it."""
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(model_dir.iterdir()) if p.suffix in (".tla", ".cfg")}
    return canonical.identity({"files": files, "args": DUMP_ARGS, "tools": lock_tools()[0], "runner": runner_code()})


def plan(args) -> int:
    """Decide what must run, from the ledger kept from earlier runs. The kernel decides; this only asks.

    An obligation is reused when the kernel reports it passed or failed from records that count:
    written by this writer, on this platform, under the key of the inputs as they are now. Anything
    else (never run, an error, a conflict, a record under an old key) runs again.
    """
    import status as status_tool  # the same scenario the status report is worked out from
    entries = status_tool.read_ledgers([args.ledger] if args.ledger.exists() else [], args.kernel)
    if entries is None:
        print("the kept ledger is damaged; everything runs again")
        entries = []
    policy, _ = status_tool.anchored_policy(args.policy_ref)
    asked = status_tool.scenario([e for e in entries if e.get("kind") == "evidence"], args.writer, policy)
    report = kernel(args.kernel, "scenario", asked)["results"][-1] if asked["steps"] else {"obligations": {}}
    current = sorted(n for n, o in report["obligations"].items() if o["status"] in ("passed", "failed"))
    every = sorted(asked["obligations"])
    dumps_kept = json.loads((args.dumps_from / "dumps.json").read_text(encoding="utf-8")) if (args.dumps_from / "dumps.json").exists() else {}
    dumps = {d.parent.name: dump_key(d.parent) for d in sorted(ROOT.glob("spec/*/dump.cfg"))}
    session = Session([sys.executable, str(ROOT / "providers" / "tlc" / "provider.py")], ROOT, [])
    try:
        list_project(session, ROOT)
    finally:
        session.close()
    chosen = {"run": [n for n in every if n not in current], "reuse": current, "ledger_entries": len(entries),
              "refused_by_provider": list(REFUSED_BY_PROVIDER),
              "dumps_run": sorted(m for m, k in dumps.items() if dumps_kept.get(m) != k or not (args.dumps_from / m / "dump.states.dump").exists()),
              "dumps_reuse": sorted(m for m, k in dumps.items() if dumps_kept.get(m) == k and (args.dumps_from / m / "dump.states.dump").exists()),
              "dump_keys": dumps}
    args.out.write_text(json.dumps(chosen, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"run": len(chosen["run"]), "reuse": len(chosen["reuse"]), "dumps_run": chosen["dumps_run"], "dumps_reuse": chosen["dumps_reuse"]}))
    return 0


def conclude(args) -> int:
    if not args.runs.resolve().is_relative_to(ROOT):
        raise SystemExit("the saved runs must be inside the project directory, where the provider can read them by relative path")
    runs = saved_runs(args.runs)
    transcript: list = []
    tools, pinned = lock_tools()
    measured = runs["measured"]
    unmeasured, mismatched = job_tool_faults(runs)
    # The key is made from what was measured to have run; for a floor tool, from its floor, once its version is checked.
    ran = [{"name": n, "digest": "sha256:" + (floor_digest(pinned[n]) if pinned[n].get("floor") else (measured.get(pinned[n]["file"]) or "0" * 64))}
           for n in sorted(pinned)]
    unpinned = [n for n in sorted(pinned) if pinned[n]["sha256"] is None and not pinned[n].get("floor")]
    session = Session([sys.executable, str(ROOT / "providers" / "tlc" / "provider.py")], ROOT, transcript)
    counts = {"passed": 0, "failed": 0, "error": 0, "unavailable": 0, "unsupported": 0, "refused": 0, "reused": 0}
    try:
        obligations, files = list_project(session, ROOT)
        stored = {item["obligation"]["name"]: item for item in runs["pending"]}
        reused = set((runs.get("plan") or {}).get("reuse", []))
        for obligation in obligations:
            name = obligation["name"]
            if name in reused:
                counts["reused"] += 1  # its record from an earlier run still counts; nothing new is written
                continue
            inputs = inputs_of(obligation, files)
            # The key is made from what was measured to have run, so a result made with a tool
            # the lock does not pin can never be taken for one made with the pinned tool.
            made_with = preimage(obligation, inputs, ran, session.manifest)

            def report_for(number, description, name=name):
                nothing = proves_nothing(runs, unmeasured, mismatched)
                if nothing:
                    return {"end": nothing}
                if name not in stored or stored[name]["run"] != description:
                    raise Refused("run-changed")
                expected = run_key(canonical.identity({"obligation": obligation, "inputs": inputs}), number, description)
                if stored[name].get("run_key") != expected:
                    raise Refused("run-key-mismatch")  # what was executed was not submitted for this run of this check
                captured = args.runs / "outputs" / f"{name}.txt"
                status = args.runs / "outputs" / f"{name}.exit"
                if not captured.exists() or not status.exists() or status.read_text().strip() == "did-not-start":
                    return {"end": "no-output"}
                return {"handle": name, "end": "exited", "exit_status": int(status.read_text().strip()), "platform": runs["platform"],
                        "tools_ran": ran, "isolation": "best-effort", "outputs": [],
                        "captured_output": {"path": captured.resolve().relative_to(ROOT).as_posix(),
                                            "identity": "sha256:" + hashlib.sha256(captured.read_bytes()).hexdigest()}}
            try:
                got = drive_check(session, obligation, inputs, tools, report_for)
            except Refused as err:
                counts["refused"] += 1
                kernel(args.kernel, "ledger-append", {"ledger": str(args.ledger), "kind": "outcome", "wait_ms": 5000,
                                                       "body": {"obligation": name, "verdict": "error", "reason": "provider-" + str(err)}})
                continue
            final = got["final"]
            verdict = verdict_of(got)
            counts[verdict] += 1
            if verdict in ("passed", "failed"):
                key = kernel(args.kernel, "key", made_with)["core_key"]
                body = {"obligation": name, "preimage": made_with, "core_key": key, "platform": named(runs["platform"]), "verdict": verdict,
                        "writer": args.writer, "level": LEVEL_OF_RANK.get(final["strength"]["rank"], "asserted"), "strength": final["strength"], "summary": final.get("summary", {}),
                        **{field: final[field] for field in ("reach", "trusted_base") if field in final},
                        "executor": runs["executor"], "unpinned_tools": unpinned,
                        # What the job found, outside the key: a tool pinned by a floor keeps its results across builds.
                        "tools_measured": {n: {"digest": measured.get(pinned[n]["file"]), "version": runs.get("versions", {}).get(pinned[n]["file"])}
                                           for n in sorted(pinned)}}
                kernel(args.kernel, "ledger-append", {"ledger": str(args.ledger), "kind": "evidence", "body": body, "wait_ms": 5000})
            else:
                kernel(args.kernel, "ledger-append", {"ledger": str(args.ledger), "kind": "outcome", "wait_ms": 5000,
                                                       "body": {"obligation": name, "verdict": verdict, "reason": final.get("reason", "")}})
    finally:
        session.close()
    (args.runs / "transcript-conclude.json").write_text(json.dumps(transcript, indent=1) + "\n", encoding="utf-8")
    counts.update(unpinned_tools=unpinned, mismatched_tools=mismatched, unmeasured_tools=unmeasured, job_complete=bool(runs.get("complete")))
    print(json.dumps(counts))
    return 0


def check(args) -> int:
    """One obligation through a provider, each run sent to an executor command: the host rules on their own.

    Reads {"root", "provider", "obligation", "inputs", "tools", "platform", "executor", "deadline_ms"} on
    standard input and prints {"outcome": "verdict", "verdict": V} or {"outcome": "refused", "reason": R}
    (conformance/README.md, "Host checks"). The reference for tools/run_check_cases.py.
    """
    global _PLATFORM
    try:
        asked = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError:
        asked = None
    if not isinstance(asked, dict):
        print(json.dumps({"outcome": "refused", "reason": "bad-input"}))
        return 0

    def report_for(number, description):
        given = {"number": number, "run_key": run_key(check_key, number, description), "run": description}
        wall = description.get("limits", {}).get("wall_ms")
        # At least wall_ms plus 60 seconds, and 24 hours at most; with no wall_ms, the 24 hours.
        wait = min(wall / 1000 + 60, 86_400) if isinstance(wall, int) else 86_400
        # The executor runs in a process group (Unix) or job (Windows) of its own, and everything in it is
        # ended when it returns, so a run cannot leave work behind it.
        try:
            tree = Session._start(asked["executor"], root)  # started in the project's root
        except OSError:
            return {"end": "executor-failed"}
        try:
            out = exchange_capped(tree.proc, json.dumps(given).encode("utf-8"), wait)
            # The report is read as a message is: its first line, ended by a line feed alone.
            line = out.split(b"\n", 1)[0]
            if b"\n" not in out or line.endswith(b"\r") or line.startswith(b"\xef\xbb\xbf"):
                raise Refused("framing")
            report = strict_load(line)
        except subprocess.TimeoutExpired:
            return {"end": "timed-out"}
        except (OSError, Refused, Oversized):
            return {"end": "executor-failed"}  # more than REPORT_CAP before the line feed is no report: an error
        finally:
            tree.end()
        return report if tree.proc.returncode == 0 and isinstance(report, dict) else {"end": "executor-failed"}

    def strings(value):
        return isinstance(value, list) and all(isinstance(v, str) for v in value)

    def can_be_checked(obligation):  # nothing is filled in here, so what a provider may leave out has to be there
        return (isinstance(obligation, dict) and isinstance(obligation.get("kind"), str) and obligation["kind"] in CHECKED_UNDER
                and strings(obligation.get("specified_by")) and strings(obligation.get("targets"))
                and mapping_fits_the_kind(obligation) and fault_of_lists(obligation) is None)
    shaped = (isinstance(asked.get("root"), str) and strings(asked.get("provider")) and asked["provider"] and strings(asked.get("executor"))
              and asked["executor"] and can_be_checked(asked.get("obligation")) and isinstance(asked.get("inputs"), list)
              and all(isinstance(i, dict) and isinstance(i.get("path"), str) and isinstance(i.get("identity"), str) for i in asked["inputs"])
              and isinstance(asked.get("tools"), list)
              and all(isinstance(t, dict) and isinstance(t.get("name"), str) and isinstance(t.get("digest"), str) for t in asked["tools"])
              and isinstance(asked.get("platform"), dict) and type(asked.get("deadline_ms")) is int and asked["deadline_ms"] > 0)
    command = asked.get("output_reader")
    if "output_reader" in asked and (not strings(command) or not command or any("\x00" in word for word in command)):
        shaped = False
    if shaped and message_schemas.unknown_field("platform", asked["platform"], message_schemas.PLATFORM):
        shaped = False  # a run would have to name it and may hold no such field (decision 0103)
    if not shaped:
        print(json.dumps({"outcome": "refused", "reason": "bad-input"}))  # before the provider is started
        return 0
    root = pathlib.Path(asked["root"]).resolve()
    _PLATFORM = asked["platform"]
    check_key = canonical.identity({"obligation": asked["obligation"], "inputs": asked["inputs"]})
    if not named_files(asked["obligation"]) <= {f["path"] for f in asked["inputs"]}:
        print(json.dumps({"outcome": "refused", "reason": "unknown-file"}))  # before the provider is started
        return 0
    session = None
    reader = None
    said: list = []
    try:
        if command is not None:
            try:
                reader = DirectoryReader(command, root)
            except OSError as err:
                raise Refused("output-reader-not-ready") from err
        session = Session(asked["provider"], root, said, deadline_ms=asked.get("deadline_ms", 60000))
        driven = drive_check(session, asked["obligation"], asked["inputs"], asked["tools"], report_for, root, reader=reader)
        verdict = verdict_of(driven)
        answer = {"outcome": "verdict", "verdict": verdict}
        if verdict in ("passed", "failed"):
            answer["reach"] = driven["final"].get("reach", "not-stated")  # how far it looked, as its provider says (decision 0080)
    except Refused as err:
        answer = {"outcome": "refused", "reason": str(err)}
        heard = [entry["message"] for entry in said if entry["to"] == "kernel"]
        if str(err) in OF_A_SHAPE and heard and (fault := message_schemas.first_fault(heard[-1])):
            answer["detail"] = fault[:300]  # for whoever has to mend the provider. No judge reads it
    finally:
        try:
            if session is not None:
                session.close()
        finally:
            if reader is not None:
                reader.close()
    print(json.dumps(answer))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    one = sub.add_parser("collect")
    one.add_argument("--site", type=pathlib.Path, required=True)
    one.add_argument("--out", type=pathlib.Path, required=True)
    one.add_argument("--dumps", action="store_true", help="also have each model that has a dump.cfg write out its states")
    one.add_argument("--plan", type=pathlib.Path, help="run only what this plan says has no current result")
    three = sub.add_parser("plan")
    three.add_argument("--ledger", type=pathlib.Path, required=True, help="the ledger kept from earlier runs; may be absent")
    three.add_argument("--dumps-from", type=pathlib.Path, required=True, help="where lists of states kept from earlier runs are")
    three.add_argument("--writer", required=True)
    three.add_argument("--out", type=pathlib.Path, required=True)
    three.add_argument("--policy-ref", default="origin/main")
    three.add_argument("--kernel", nargs=argparse.REMAINDER, required=True)
    two = sub.add_parser("conclude")
    two.add_argument("--runs", type=pathlib.Path, required=True)
    two.add_argument("--ledger", type=pathlib.Path, required=True)
    two.add_argument("--writer", required=True)
    two.add_argument("--kernel", nargs=argparse.REMAINDER, required=True)
    sub.add_parser("check", help="one obligation through a provider, runs sent to an executor command; reads JSON on standard input")
    args = ap.parse_args()
    return {"collect": collect, "conclude": conclude, "plan": plan, "check": check}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
