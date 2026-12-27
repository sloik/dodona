"""Judge a provider on the session, the wire and its answers (decision 0072). Stage-0 helper (decision 0023).

    python conformance/provider/run_provider_kit.py [--deadline-ms N] [--fixture FILE --site FILE [--undeclared FILE]] -- <provider command>
    python conformance/provider/run_provider_kit.py --shipped
    python conformance/provider/run_provider_kit.py --fixture FILE
    python conformance/provider/run_provider_kit.py --self-test

The other judges of the conformance kit judge a kernel or a host. This one judges a provider. It runs parts 1 and 2 with
its own driver, which speaks the protocol to the provider directly as docs/writing-a-provider.md describes it: a
kernel's `session` command offers one version and sends one fixed request, so it cannot. RULES lists what is judged.

- Session: one session ended by `shutdown`, one ended by closing the provider's input, in which the kit spells its
  messages another way, and one whose `hello` offers only a version nobody speaks.
- Wire: a request for every capability of the protocol, so those the manifest does not offer are asked for too, then
  the offered ones again under a line limit so small that an answer may not fit.

- Answers: the verdicts of a verifier, compared with those its author's fixture expects, through both seed kernels
  (provider_answers.py). It is run only with a fixture and a site file, which names this machine's kernels, executor and
  tools. Without them the result says `session and wire judged; answers not judged`.

Only a provider that passes all three parts passes the kit, and the result then says `"passes_the_kit": true`. An
indexer, a builder or another provider that offers no `obligation.check` never does: part 3 judges verifiers only. The
result also names the kit's commit, the protocol version, the platform, the provider with the digest of each file its
command names, and for part 3 the kernels, the executor and who supplied it, the fixture and the tools. It says how
the kit tried unlisted fixture files (decision 0095). The fixture is its author's claim: whoever records a
result says who wrote it.

Every message the kit sends is first validated against protocol/messages.schema.json. One that does not fit is a
defect of the kit: it is reported as that, is never sent, and says nothing about the provider.

The provider is started in a private temporary folder that holds the files the requests name. An argument of its
command that names a file is made absolute first; nothing else about the command is changed. However a session ends,
every process in the provider's process group (on Unix) or job (on Windows) is ended before the next begins.

Each rule ends `held`, `BROKEN` or `NOT RUN`, and only `held` is a pass. The exit status is 0 if every rule of the parts
asked for held, 1 if the provider broke a rule, and 2 if it broke none but a rule was not run, the two kernels disagreed,
or the kit itself is at fault.

`--shipped` judges every provider program in providers/, each as above, and its exit status is the worst: 1 if any broke
a rule, else 2 if any was not judged whole, none was found, or a file there might be a provider that nobody judged.

`--fixture FILE` alone judges a provider's fixture and starts nothing: whether it claims enough for part 3 to mean something
(conformance/provider/provider_fixture.py lists the rules). A complete one is `fixture complete; no provider was run`.

`--undeclared FILE` hands in one change to the fixture's project that its author did not declare, in the shape of the
fixture's own `change`, with the verdict that is right after it. The provider must give that verdict through each kernel. It
is what a second session does before a trial of a provider counts. A result says whether it was asked for.

`--self-test` judges the kit with conformance/provider/planted_provider.py: each case of kit-cases.json names every
rule that must be reported broken, with its reason, and every rule that must be reported not run. The result must name
what was judged with what, and no process of the provider may be left running. It also judges each planted fixture of
fixture-cases.json, which names every rule that must be reported broken, and part 3 with the planted verifier, site and
second host of answer-cases.json. No real kernel or tool is needed for it.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import contextlib
from functools import cache
import hashlib
import json
import os
import pathlib
import platform
import queue
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import host  # noqa: E402
import provider_host  # noqa: E402
import provider_answers  # noqa: E402
import provider_fixture  # noqa: E402
import run_provider_cases as observing  # noqa: E402  the session's one request, a host's answer, and the fixture's stop

PLANTS = ROOT / "conformance" / "provider"
WINDOWS = sys.platform == "win32"
AT_ONCE = max(1, min(3, (os.cpu_count() or 1) - 1))  # cases of part 3 at a time: one processor stays free, since some rules have a time limit
PROTOCOL, NOBODYS = "0.2", "9999.0"  # the version the kernels offer, and one no provider speaks
MAX_LINE = 1 << 20  # what a kernel announces unless told otherwise
LEAST_LINE = 1024  # the smallest limit the schema lets a hello announce
GRACE_SECONDS = 1.0  # the one second the guide gives (docs/writing-a-provider.md, "The session")
PLATFORM = {"os": "linux", "arch": "x86_64"}  # named in requests only: nothing is run
NEEDS_ENUMERATE = ("obligation.check", "artifact.build", "conformance.check")
UNREAD = "is not read by this check"
SESSION, WIRE, FIXTURE = "session", "wire", "fixture"
PARTS = {SESSION: "session", WIRE: "wire", FIXTURE: "answers"}  # each part, and what a result says it judged
UNDECLARED = "undeclared"  # not a part: one more rule, judged only when such a change is handed in
# Every rule, the part it belongs to, and what it says. A part passes when all of its rules held.
RULES = {
    "manifest": (SESSION, "answers hello with one schema-valid manifest, in time"),
    "echo": (SESSION, "returns the echo unchanged"),
    "offered-version": (SESSION, "names a protocol version hello offered"),
    "no-common-version": (SESSION, "offered no version it speaks, exits without answering"),
    "only-messages": (SESSION, "writes nothing to standard output that is not a message of its own to send"),
    "line-limit": (SESSION, "writes no line longer than max_line_bytes"),
    "exit-after-shutdown": (SESSION, "after shutdown says nothing more and exits with status 0 within one second"),
    "exit-after-close": (SESSION, "after its input closes says nothing more and exits with status 0 within one second"),
    "enumerate-too": (SESSION, "offers obligation.enumerate if it offers a check, a build or a conformance check"),
    "answer": (WIRE, "answers every request once, with a schema-valid error or result for the capability asked"),
    "same-id": (WIRE, "answers under the id of the request"),
    "in-time": (WIRE, "answers within deadline_ms"),
    "unsupported": (WIRE, "refuses a capability it does not offer with the code unsupported"),
    **{rule: (FIXTURE, words) for rule, words in provider_answers.RULES.items()},
    "undeclared": (UNDECLARED, provider_answers.UNDECLARED),
}


class Report:
    """What was found about each rule. A rule nothing exercised was not run, and is not held."""

    def __init__(self, asked: tuple[str, ...] = (SESSION, WIRE)):
        self.asked = asked  # the parts this run was to judge
        self.broken: dict[tuple[str, str], str] = {}
        self.held: set[str] = set()
        self.missed: dict[str, str] = {}
        self.defects: list[str] = []
        self.disagreements: list[str] = []  # where the kernels answered differently: never told as the provider's
        self.named: dict = {"name": None, "version": None}  # as its manifest gives them, once one was read
        self.evidence: dict = {}  # what part 3 was run with

    def rules(self) -> list[str]:
        return [rule for rule, (part, _) in RULES.items() if part in self.asked]

    def state(self, rule: str) -> str:
        if any(broken == rule for broken, _ in self.broken):
            return "BROKEN"
        return "held" if rule in self.held and rule not in self.missed else "NOT RUN"

    def parts(self) -> dict:
        """Each part's verdict. One that was not asked for was not run, and a part that was not run is not a pass."""
        found = {}
        for part in PARTS:
            states = {self.state(rule) for rule, (of, _) in RULES.items() if of == part}
            found[part] = ("not-run" if part not in self.asked else "failed" if "BROKEN" in states
                           else "not-run" if "NOT RUN" in states or self.defects or self.disagreements and part == FIXTURE else "passed")
        return found

    def judged(self) -> str:
        """What this report judged, in one sentence. A part with a rule that was not run counts as judged only if another
        of its rules was broken, for then its verdict is known."""
        def listed(names: list[str]) -> str:
            return ", ".join(names[:-2] + [" and ".join(names[-2:])])
        parts = self.parts()
        done = [PARTS[part] for part in PARTS if parts[part] != "not-run"]
        rest = [PARTS[part] for part in PARTS if parts[part] == "not-run"]
        apart = {"NOT RUN": ["undeclared change not judged"]}.get(self.state(UNDECLARED), ["undeclared change judged"]) if UNDECLARED in self.asked else []
        return "; ".join([listed(done) + " judged"] * bool(done) + [listed(rest) + " not judged"] * bool(rest) + apart)

    def exit_status(self) -> int:
        if self.defects:
            return 2
        states = {self.state(rule) for rule in self.rules()}
        return 1 if "BROKEN" in states else 2 if "NOT RUN" in states or self.disagreements or not states else 0


class Broken(Exception):
    """The provider broke a rule, and the session it was in is over."""

    def __init__(self, rule: str, reason: str, detail: str = ""):
        super().__init__(f"{rule}: {reason}")
        self.rule, self.reason, self.detail = rule, reason, detail


class KitDefect(Exception):
    """The kit did something wrong. Nothing about the provider follows from it."""


class CouldNotRun(Exception):
    """A case could not be run or observed. It is not a pass, and not the provider's failure either."""


def schema_errors(value, shape: dict, schemas: dict, here: str) -> list[str]:
    """Where `value` breaks `shape`, for the keywords the message schemas use (the jsonschema package is not needed
    here). A keyword this reader does not know is itself an error, so a schema that grows one is not passed unread.
    `$` ends a pattern at the end of the text, not before a last line feed as Python reads it, and true is not 1."""
    known = {"$ref", "type", "const", "enum", "required", "properties", "patternProperties", "additionalProperties",
             "items", "minItems", "uniqueItems", "minProperties", "minLength", "maxLength", "minimum", "pattern",
             "allOf", "oneOf", "anyOf", "not", "if", "then", "else", "description", "title", "default", "$schema",
             "$id", "$defs", "$comment", "examples"}
    errors = [f"the schema keyword {key} {UNREAD}" for key in shape if key not in known]
    if "$ref" in shape:
        file, _, pointer = shape["$ref"].partition("#")
        file = file or here
        target = schemas[file]
        for part in [part for part in pointer.split("/") if part]:
            target = target[part]
        errors += schema_errors(value, target, schemas, file)
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    kinds = {"object": isinstance(value, dict), "array": isinstance(value, list), "string": isinstance(value, str),
             "boolean": isinstance(value, bool), "null": value is None, "number": number,
             "integer": number and float(value).is_integer()}
    if "type" in shape:
        wanted = shape["type"] if isinstance(shape["type"], list) else [shape["type"]]
        if not any(kinds[kind] for kind in wanted):
            return errors + [f"{value!r} is not of type {shape['type']}"]
    if "const" in shape and not observing.same(value, shape["const"]):
        errors.append(f"{value!r} is not {shape['const']!r}")
    if "enum" in shape and not any(observing.same(value, one) for one in shape["enum"]):
        errors.append(f"{value!r} is not one of the listed values")
    if isinstance(value, str):
        if len(value) < shape.get("minLength", 0) or len(value) > shape.get("maxLength", len(value)):
            errors.append(f"{value!r} has a length outside the schema's bounds")
        if "pattern" in shape and not re.search(re.sub(r"(?<!\\)\$$", r"\\Z", shape["pattern"]), value):
            errors.append(f"{value!r} does not match the schema's pattern")
    if number and "minimum" in shape and value < shape["minimum"]:
        errors.append(f"{value!r} is below the minimum")
    if isinstance(value, dict):
        errors += [f"'{key}' is a required property" for key in shape.get("required", []) if key not in value]
        if len(value) < shape.get("minProperties", 0):
            errors.append("the object has too few properties")
        properties, patterned = shape.get("properties", {}), shape.get("patternProperties", {})
        for key, item in value.items():
            matched = [pattern for pattern in patterned if re.search(pattern, key)]
            for pattern in matched:
                errors += [f"{key}: {e}" for e in schema_errors(item, patterned[pattern], schemas, here)]
            if key in properties:
                errors += [f"{key}: {e}" for e in schema_errors(item, properties[key], schemas, here)]
            elif not matched and shape.get("additionalProperties") is False:
                errors.append(f"'{key}' is not allowed")
            elif not matched and isinstance(shape.get("additionalProperties"), dict):
                errors += [f"{key}: {e}" for e in schema_errors(item, shape["additionalProperties"], schemas, here)]
    if isinstance(value, list):
        if len(value) < shape.get("minItems", 0):
            errors.append("the list has too few items")
        if shape.get("uniqueItems") and len({json.dumps(item, sort_keys=True) for item in value}) != len(value):
            errors.append("the list repeats an item")
        if "items" in shape:
            for place, item in enumerate(value):
                errors += [f"{place}: {e}" for e in schema_errors(item, shape["items"], schemas, here)]
    if "if" in shape:
        chosen = "then" if not schema_errors(value, shape["if"], schemas, here) else "else"
        errors += schema_errors(value, shape.get(chosen, {}), schemas, here)
    if "not" in shape and not schema_errors(value, shape["not"], schemas, here):
        errors.append("it matches a shape the schema forbids")
    for branch in shape.get("allOf", []):
        errors += schema_errors(value, branch, schemas, here)
    if "oneOf" in shape:
        found = [schema_errors(value, branch, schemas, here) for branch in shape["oneOf"]]
        if sum(not e for e in found) != 1:
            errors.append("it matches no single branch: " + "; ".join(min(found, key=len)))
    if "anyOf" in shape and all(schema_errors(value, branch, schemas, here) for branch in shape["anyOf"]):
        errors.append("it matches no branch")
    return errors


@cache
def schemas() -> dict:
    return {path.name: json.loads(path.read_text(encoding="utf-8")) for path in sorted((ROOT / "protocol").glob("*.schema.json"))}


def misfits(message: dict) -> list[str]:
    """Where a message breaks the shape protocol/messages.schema.json gives its type."""
    shape = {"$ref": f"#/$defs/{'manifest_message' if message['type'] == 'manifest' else message['type']}"}
    found = schema_errors(message, shape, schemas(), "messages.schema.json")
    unread = [error for error in found if error.endswith(UNREAD)]
    if unread:
        raise KitDefect(f"the kit cannot read the protocol's schemas: {unread[0]}")
    return found


def compact(message: dict) -> bytes:
    """A message as host.Session.send spells it, without its line feed."""
    return json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Lines(queue.Queue):
    """What provider_host.read_lines hands over, with two things it does not say: the longest line so far, and
    whether the output ended in the middle of one."""
    longest = 0
    unended = False

    def put(self, item, *args, **kwargs):
        kind, raw = item
        self.longest = max(self.longest, len(raw))
        self.unended = self.unended or (kind == "closed" and bool(raw))
        super().put(item, *args, **kwargs)


class Conversation(host.Session):
    """One session the kit holds with the provider. The writing, framing and strict reading are host.Session's; its
    opening is not used, because it offers one version, announces one limit and validates nothing."""

    def __init__(self, provider: list[str], folder: str, max_line: int, hello_ms: int, reordered: bool = False):
        self.max_line, self.hello_ms, self.reordered = max_line, hello_ms, reordered
        self.lines = Lines()
        self.transcript: list = []
        self.writer = None
        self.answered: set[str] = set()
        self.count = 40  # so that no id is the provider's own count of requests
        self.until = 0.0
        self.ended = False
        log = {"bytes": 0, "kept": b"", "truncated": False}
        try:
            self.tree = provider_host.Tree(provider, cwd=folder)
        except OSError as err:
            raise CouldNotRun(f"the provider could not be started: {type(err).__name__}: {err.strerror}") from err
        self.readers = [threading.Thread(target=provider_host.read_lines, args=(self.tree.proc.stdout, max_line, self.lines), daemon=True),
                        threading.Thread(target=provider_host.drain, args=(self.tree.proc.stderr, 65536, log), daemon=True)]
        for reader in self.readers:
            reader.start()

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        try:
            self.end()
        except CouldNotRun:
            if kind is None:
                raise

    def end(self) -> None:
        """End every process of the provider, and read what it wrote to the last byte. Once."""
        if self.ended:
            return
        self.ended = True
        self.tree.end()
        for reader in self.readers:
            reader.join(5)
        if self.writer is not None:
            self.writer.join(1)
        busy = any(thread.is_alive() for thread in (*self.readers, self.writer) if thread is not None)
        if busy:  # closing a pipe another thread is blocked on can hang
            raise CouldNotRun("the provider's output was still held open after its process group was ended")
        for pipe in (self.tree.proc.stdin, self.tree.proc.stdout, self.tree.proc.stderr):
            with contextlib.suppress(OSError):
                pipe.close()

    def say(self, message: dict, deadline_ms: int) -> None:
        """Send one message, whose answer is due `deadline_ms` from now. One that breaks the protocol is not sent."""
        wrong = misfits(message)
        if wrong:
            raise KitDefect(f"the kit's own {message['type']} for {message.get('capability', 'the session')} does not fit "
                            f"protocol/messages.schema.json: {wrong[0]}")
        if len(compact(message)) > self.max_line:
            raise KitDefect(f"the kit's own {message['type']} is longer than the limit it announced")
        self.deadline_s = deadline_ms / 1000
        self.until = time.monotonic() + self.deadline_s
        if self.reordered:  # the same message to any reader of JSON, with the keys in another order
            message = json.loads(json.dumps(message, sort_keys=True))
        try:
            self.send(message)
        except host.Refused as err:
            if str(err) == "deadline":
                raise Broken("in-time", "stops-reading", "the provider did not read the request in time") from None
            # The provider is gone. What it wrote before it went is still to be read, and says more than that.

    def hear(self, silence: str) -> dict:
        """The provider's next message, or the rule it broke: `silence` is the rule broken when nothing came in time."""
        self.deadline_s = max(0.0, self.until - time.monotonic())
        try:
            message = self.receive()
        except host.Refused as err:
            reason = str(err)
            if reason == "deadline":
                raise Broken(silence, reason, "nothing came before the deadline") from None
            if reason == "closed" and self.lines.unended:
                raise Broken("only-messages", "unended-line", "the output ended in the middle of a line") from None
            if reason == "closed":
                raise Broken("manifest" if silence == "manifest" else "answer", reason, "the provider closed its output") from None
            if reason == "too-long":
                raise Broken("line-limit", reason, f"a line was longer than the {self.max_line} bytes hello announced") from None
            raise Broken("only-messages", reason, "a line could not be read as a message") from None
        if message["type"] in ("hello", "request", "shutdown"):
            raise Broken("only-messages", "not-a-providers-message", f"a {message['type']} is the kernel's to send")
        if message["type"] not in ("manifest", "result", "error"):
            raise Broken("only-messages", "not-a-message", f"the protocol has no message of type {message['type']!r}")
        return message

    def hello(self, version: str) -> None:
        self.say({"type": "hello", "protocol": [version], "limits": {"max_line_bytes": self.max_line, "deadline_ms": self.hello_ms},
                  "echo": provider_host.ECHO}, self.hello_ms)

    def open(self) -> dict:
        """The opening exchange, and the manifest it gave."""
        self.hello(PROTOCOL)
        message = self.hear("manifest")
        if message["type"] != "manifest":
            raise Broken("manifest", "not-a-manifest", f"hello was answered with a {message['type']}")
        wrong = misfits(message)
        if wrong:
            raise Broken("manifest", "not-schema-valid", wrong[0])
        if message["echo"] != provider_host.ECHO:
            raise Broken("echo", "changed", f"sent {provider_host.ECHO!r}, got {message['echo']!r}")
        if message["manifest"]["protocol"] != PROTOCOL:
            raise Broken("offered-version", "not-offered", f"offered {PROTOCOL}, got {message['manifest']['protocol']}")
        return message["manifest"]

    def request(self, capability: str, body: dict, deadline_ms: int, offered: bool) -> dict:
        """Ask one thing and judge the answer. `offered` says whether the manifest offers the capability."""
        self.count += 1
        ident = f"kit-{self.count}"
        self.say({"type": "request", "id": ident, "deadline_ms": deadline_ms, "capability": capability, "body": body}, deadline_ms)
        message = self.hear("in-time")
        self.unasked(message)
        wrong = misfits(message)
        if wrong:
            raise Broken("answer", "not-schema-valid", f"{capability}: {wrong[0]}")
        if message["id"] != ident:
            raise Broken("same-id", "wrong-id", f"asked {capability} as {ident!r}, answered {message['id']!r}")
        self.answered.add(ident)
        if not offered and message["type"] == "result":
            raise Broken("unsupported", "answered", f"{capability} is not in the manifest and got a result")
        if not offered and message["code"] != "unsupported":
            raise Broken("unsupported", "another-code", f"{capability} is not in the manifest and got {message['code']!r}")
        if message["type"] == "result" and message["capability"] != capability:
            raise Broken("answer", "wrong-capability", f"asked for {capability}, got a result for {message['capability']}")
        return message

    def unasked(self, message: dict) -> None:
        """A second manifest, or a second answer to a request that had one."""
        if message["type"] == "manifest":
            raise Broken("manifest", "second-manifest", "hello was already answered")
        if message.get("id") in self.answered:
            raise Broken("answer", "answered-twice", f"request {message['id']!r} was already answered")

    def leave(self, rule: str) -> list[Broken]:
        """End the session as `rule` says, and judge how the provider leaves: all it still wrote, then its exit."""
        if rule == "exit-after-shutdown":
            self.say({"type": "shutdown"}, int(GRACE_SECONDS * 1000))
        else:
            with contextlib.suppress(OSError):
                self.tree.proc.stdin.close()
        try:
            status = self.tree.proc.wait(timeout=GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            status = None
        self.end()
        found = []
        self.until = 0.0  # everything it wrote has been read: nothing is waited for
        while True:
            try:
                message = self.hear("nothing")
                self.unasked(message)
                found.append(Broken(rule, "said-more", f"a {message['type']} came after the session was over"))
            except Broken as err:
                if err.reason in ("closed", "deadline"):  # the end of its output
                    break
                found.append(err)
        if status is None:
            found.append(Broken(rule, "still-running", f"it had not exited {GRACE_SECONDS:g} s later"))
        elif status != 0:
            found.append(Broken(rule, f"status-{status}", f"it exited with status {status}"))
        return found


def ask_body(capability: str, files: list[dict], tools: list[str]) -> dict:
    """What the kit asks of a capability: well-formed, about files that exist, and of no use to any tool. Nothing here
    stores, starts or cancels anything if it is carried out."""
    digest = observed_identity(b"no such thing")
    paths = [file["path"] for file in files]
    start = {"op": "start", "inputs": files, "platform": PLATFORM,
             "tools": [{"name": name, "version": "0", "digest": digest} for name in tools],
             "obligation": {"binding": "kit", "name": paths[0], "kind": "check", "specified_by": paths[:1], "targets": paths[1:2],
                            "expect": "holds", "config": {}}}
    if capability in ("intent.index", "decision.index", "definition.index"):
        return {"binding": "kit", "files": files}
    if capability == "obligation.enumerate":
        return {"binding": "kit", "files": files, "definitions": [
            {"name": file["path"], "identity": file["identity"], "depends_on": [], "granularity": "file", "files": [file["path"]]}
            for file in files]}
    if capability == "obligation.check":
        return start
    if capability == "artifact.build":
        return {**start, "obligation": {**start["obligation"], "kind": "build"}}
    if capability == "conformance.check":
        return {**start, "obligation": {**start["obligation"], "kind": "conformance"}, "mapping": files[:1]}
    if capability == "run.submit":
        return {"op": "poll", "handle": "kit-no-such-run"}
    if capability == "tool.resolve":
        return {"name": "kit-no-such-tool", "constraint": "=0", "platform": PLATFORM}
    if capability == "store.blob":
        return {"op": "get", "identity": digest, "into": "kit/blob"}
    raise KitDefect(f"the kit has no request for the capability {capability}")


def run_result(check: str, described: dict, output: dict) -> dict:
    """The report of a run that exited without saying anything, for the run a provider described."""
    return {"op": "run.result", "check": check, "run": 1, "report": {
        "handle": "kit-run", "end": "exited", "exit_status": 1, "platform": described["platform"], "tools_ran": described["tools"],
        "isolation": "none", "captured_output": output, "outputs": []}}


def observed_identity(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Judge:
    """Every session held with one provider, and what each showed."""

    def __init__(self, provider: list[str], hello_ms: int, request_ms: int, folder: str, asked: tuple[str, ...] = (SESSION, WIRE)):
        self.provider, self.folder = provider, folder
        self.hello_ms, self.request_ms = hello_ms, request_ms
        self.report = Report(asked)
        self.manifest: dict | None = None
        self.manifest_bytes = 0
        self.files = [self.place(f"kit/file-{number:02}.txt", f"file {number}\n") for number in range(64)]
        self.output = self.place("kit/captured.log", "")

    def place(self, path: str, text: str) -> dict:
        target = pathlib.Path(self.folder, path)
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
        return {"path": path, "identity": observed_identity(text.encode("utf-8"))}

    def talk(self, max_line: int = MAX_LINE, reordered: bool = False) -> Conversation:
        return Conversation(self.provider, self.folder, max_line, self.hello_ms, reordered)

    def step(self, rules: list[str], work) -> str:
        """One piece of the judging. The rules it judges are held only if it came to its end, and then only where it
        reported none of them broken. Gives why it did not come to its end, or nothing."""
        why = ""
        try:
            work()
        except Broken as err:
            self.broke(err)
            why = f"the session ended first ({err})"
        except CouldNotRun as err:
            why = str(err)
        except Exception as err:  # the kit's own failure, whatever it is, is never told as the provider's
            self.report.defects.append(str(err) if isinstance(err, KitDefect) else f"{type(err).__name__}: {err}")
            why = "the kit is at fault"
        for rule in rules:
            if why:
                self.report.missed.setdefault(rule, why)
            else:
                self.report.held.add(rule)
        return why

    def broke(self, *found: Broken) -> None:
        for err in found:
            self.report.broken.setdefault((err.rule, err.reason), err.detail)

    def run(self) -> Report:
        self.step(["manifest", "echo", "offered-version", "enumerate-too", "exit-after-shutdown"], self.whole_session)
        self.step(["no-common-version"], self.no_common_version)
        if self.manifest is None:
            for rule in self.report.rules():
                if rule not in self.report.held:
                    self.report.missed.setdefault(rule, "no session could be opened")
            return self.report
        self.step(["exit-after-close"], self.closed_input)
        self.step(["answer", "same-id", "in-time", "unsupported", "only-messages"], self.every_capability)
        self.step(["line-limit"], self.under_a_small_limit)
        return self.report

    def answers(self, fixture: pathlib.Path, site: pathlib.Path, undeclared: pathlib.Path | None) -> None:
        """Part 3. What it could not come to is not run, whatever ended it."""
        why = self.step([], lambda: self.compare(fixture, site, undeclared))
        for rule in [*provider_answers.RULES, UNDECLARED]:
            if rule not in self.report.held:
                self.report.missed.setdefault(rule, why or "it was not come to")

    def compare(self, fixture: pathlib.Path, site: pathlib.Path, undeclared: pathlib.Path | None) -> None:
        if self.manifest is None:
            with self.talk() as talk:
                self.manifest = talk.open()
                self.report.named = {name: self.manifest[name] for name in ("name", "version")}
        with tempfile.TemporaryDirectory(prefix="dodona-provider-answers-", ignore_cleanup_errors=True) as folder:
            provider_answers.Answers(self.provider, self.manifest, fixture, site, pathlib.Path(folder).resolve(), platform=this_platform(),
                                     deadline_ms=self.request_ms, report=self.report, enumerate_in=self.enumerate_in, misfits=fixture_misfits,
                                     identity=observed_identity, undeclared=undeclared, change_misfits=change_misfits).run()

    def enumerate_in(self, folder: str, body: dict) -> dict:
        """What the provider enumerates in `folder`, or the code of its error."""
        with Conversation(self.provider, folder, MAX_LINE, self.hello_ms) as talk:
            talk.open()
            message = talk.request("obligation.enumerate", body, self.request_ms, "obligation.enumerate" in self.offered())
            self.broke(*talk.leave("exit-after-shutdown"))
        return message["body"] if message["type"] == "result" else {"code": message["code"]}

    def offered(self) -> list[str]:
        return [item["capability"] for item in self.manifest["capabilities"]]

    def tools(self) -> list[str]:
        return sorted({tool["name"] for tool in self.manifest.get("tools", [])}, key=lambda name: name.encode("utf-16-be", "surrogatepass"))

    def whole_session(self) -> None:
        with self.talk() as talk:
            self.manifest = talk.open()
            self.report.named = {name: self.manifest[name] for name in ("name", "version")}
            self.manifest_bytes = talk.lines.longest
            needing = [name for name in NEEDS_ENUMERATE if name in self.offered()]
            if needing and "obligation.enumerate" not in self.offered():
                self.broke(Broken("enumerate-too", "missing", f"it offers {', '.join(needing)} and not obligation.enumerate"))
            self.ask_as_a_kernel(talk)
            self.broke(*talk.leave("exit-after-shutdown"))

    def ask_as_a_kernel(self, talk: Conversation) -> None:
        """The one request a kernel's session sends."""
        asked = observing.session_request(self.request_ms)
        talk.request(asked["capability"], asked["body"], self.request_ms, asked["capability"] in self.offered())

    def closed_input(self) -> None:
        with self.talk(reordered=True) as talk:
            talk.open()
            self.ask_as_a_kernel(talk)
            self.broke(*talk.leave("exit-after-close"))

    def no_common_version(self) -> None:
        """Offered only a version nobody speaks, it must exit, with any status, having written nothing."""
        with self.talk() as talk:
            talk.hello(NOBODYS)
            try:
                kind, raw = talk.lines.get(timeout=max(0.0, talk.until - time.monotonic()))
            except queue.Empty:
                raise Broken("no-common-version", "still-running", "it neither exited nor closed its output in time") from None
            if kind != "closed" or raw:
                raise Broken("no-common-version", "answered", f"offered only {NOBODYS}, it wrote {raw[:200]!r}")
            try:
                talk.tree.proc.wait(timeout=max(0.0, talk.until - time.monotonic()))
            except subprocess.TimeoutExpired:
                raise Broken("no-common-version", "still-running", "it closed its output and did not exit in time") from None

    def every_capability(self) -> None:
        self.converse(schemas()["common.schema.json"]["$defs"]["capability"]["enum"], MAX_LINE)

    def under_a_small_limit(self) -> None:
        """Twice what the manifest needs, or the least the schema allows, and requests as large as that lets them be."""
        self.converse(self.offered(), max(LEAST_LINE, 2 * self.manifest_bytes, *(self.length(name, 2) for name in self.offered())))

    def length(self, capability: str, count: int) -> int:
        return len(compact({"type": "request", "id": "kit-00", "deadline_ms": self.request_ms, "capability": capability,
                            "body": ask_body(capability, self.files[:count], self.tools())}))

    def converse(self, capabilities: list[str], max_line: int) -> None:
        """Ask for each capability in turn, in one session as long as the provider keeps the rules, and in a new one
        for the rest when it breaks one. An exchange that ends early shows nothing about the rules it had yet to
        judge, whatever the other exchanges showed: those are not run, never held."""
        todo = list(capabilities)
        while todo:
            with self.talk(max_line) as talk:
                talk.open()
                try:
                    while todo:
                        asked = todo.pop(0)
                        self.exchange(talk, asked)
                    self.broke(*talk.leave("exit-after-shutdown"))
                except Broken as err:
                    self.broke(err)
                    # The small limit is announced to judge the lines' length; the rest is judged without it.
                    unshown = ["line-limit"] if max_line < MAX_LINE else ["answer", "same-id", "in-time"]
                    for rule in unshown + ([] if asked in self.offered() else ["unsupported"]):
                        self.report.missed.setdefault(rule, f"the exchange for {asked} ended first ({err})")

    def exchange(self, talk: Conversation, capability: str) -> None:
        count = 2
        while talk.max_line < MAX_LINE and count < len(self.files) and self.length(capability, count + 1) <= talk.max_line:
            count += 1
        offered = capability in self.offered()
        message = talk.request(capability, ask_body(capability, self.files[:count], self.tools()), self.request_ms, offered)
        # A provider that asks for a run is given its report, once.
        if offered and talk.max_line == MAX_LINE and message["type"] == "result" and "next" in message["body"]:
            talk.request(capability, run_result(message["id"], message["body"]["next"], self.output), self.request_ms, offered)


def judge(provider: list[str], hello_ms: int, request_ms: int, fixture: pathlib.Path | None = None, site: pathlib.Path | None = None,
          asked: tuple[str, ...] = (SESSION, WIRE), undeclared: pathlib.Path | None = None) -> Report:
    """Judge the parts asked for. Part 3 needs a fixture and a site file, and takes a change its author did not declare."""
    asked += () if undeclared is None else (UNDECLARED,)
    try:
        with tempfile.TemporaryDirectory(prefix="dodona-provider-kit-", ignore_cleanup_errors=True) as folder:
            judge = Judge(provider, hello_ms, request_ms, folder, asked)
            if SESSION in asked:
                judge.run()
            if FIXTURE in asked and (judge.manifest is not None or SESSION not in asked):
                judge.answers(fixture, site, undeclared)
            return judge.report
    except OSError as err:
        report = Report(asked)
        report.defects.append(f"no folder could be made for the provider: {err.strerror}")
        return report


def kit_revision() -> dict:
    """The commit this kit is from, and whether its files differ from that commit. None where git cannot say."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(ROOT), *args], env=env, check=True, capture_output=True, text=True, timeout=30).stdout.strip()

    try:
        if git("rev-parse", "--show-prefix"):  # a copy inside some other repository, whose commit says nothing of it
            return {"commit": None, "changed": None}
        return {"commit": git("rev-parse", "--verify", "HEAD"),
                "changed": bool(git("status", "--porcelain", "--", "tools", "protocol", "conformance"))}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "changed": None}


def this_platform() -> dict:
    """The platform the provider ran on, in the protocol's words where it has them."""
    system, machine = platform.system().lower(), platform.machine().lower()
    return {"os": {"darwin": "macos"}.get(system, system), "arch": {"arm64": "aarch64", "amd64": "x86_64"}.get(machine, machine)}


def provider_files(command: list[str]) -> dict:
    """The command and the digest of every file it names, by name only: a folder says where somebody works."""
    files = [word for word in command if os.path.isfile(word)]
    return {"command": [os.path.basename(word) if word in files or os.path.isabs(word) else word for word in command],
            "files": [{"file": os.path.basename(word), "identity": observed_identity(pathlib.Path(word).read_bytes())} for word in files]}


def result(provider: dict, report: Report) -> dict:
    """What a record of this run must say (decision 0072): what was judged, with what, and what was not."""
    parts = report.parts()
    rules = report.rules()
    states = [report.state(rule) for rule in rules]
    unnamed = {} if FIXTURE in report.asked else {name: "no fixture and site were given" for name in ("kernels", "fixture", "tools")}
    passes = all(verdict == "passed" for verdict in parts.values()) and report.exit_status() == 0  # the undeclared change too, if asked for
    return {"judged": report.judged(), "passes_the_kit": passes, "parts": parts,
            "undeclared_change": report.state(UNDECLARED) if UNDECLARED in report.asked else "not asked for",
            "provider": {**report.named, **provider}, "protocol": PROTOCOL, "platform": this_platform(), "kit": kit_revision(),
            "undeclared_inputs": "not looked for", **report.evidence, "not_named": unnamed, "kernels_disagree": report.disagreements,
            "rules": len(rules), "held": states.count("held"), "broken": [list(pair) for pair in report.broken],
            "not_run": [rule for rule in rules if report.state(rule) == "NOT RUN"], "kit_defects": len(report.defects)}


def from_anywhere(command: list[str]) -> list[str]:
    """The command with every argument that names a file made absolute, as it is started in another folder."""
    return [os.path.abspath(word) if os.path.isfile(word) else word for word in command]


def result_problems(said: dict, case: dict) -> list[str]:
    """Where the result of a planted case says too much, or leaves out what a record of it needs."""
    found = []
    if said["passes_the_kit"] is not False or said["parts"][FIXTURE] != "not-run":
        found.append("the result says a provider passes the kit while part 3 was not run")
    if "judged" in case and said["judged"] != case["judged"]:
        found.append(f"the result says {said['judged']!r}, expected {case['judged']!r}")
    planted = {"file": "planted_provider.py", "identity": observed_identity((PLANTS / "planted_provider.py").read_bytes())}
    if planted not in said["provider"]["files"]:
        found.append(f"the result does not identify the provider's file: {said['provider']}")
    if case["exit"] == 0 and (said["provider"]["name"], said["provider"]["version"]) != ("planted", "0"):
        found.append(f"the result does not name the provider: {said['provider']}")
    text = json.dumps(said)
    if any(json.dumps(str(folder))[1:-1] in text for folder in (PLANTS, pathlib.Path(sys.executable).parent)):
        found.append("the result says where the files lie")
    return found


def planted_case(case: dict, hello_ms: int, request_ms: int, tmp: pathlib.Path) -> tuple[list[str], list[str]]:
    """Run the kit on one planted provider in its private folder: what the kit got wrong, and what was not observed."""
    nonce = secrets.token_hex(16)
    pidfile = tmp / "pids"
    wrong: list[str] = []
    env = {"DODONA_TEST_PIDFILE": str(pidfile), **observing.fixture_env(tmp, nonce)}
    command = [sys.executable, str(PLANTS / "planted_provider.py"), case["mode"]]

    def work():
        before = {name: os.environ.get(name) for name in env}
        os.environ.update(env)
        try:
            report = judge(command, hello_ms, request_ms)
        finally:
            for name, value in before.items():
                if value is None:
                    del os.environ[name]
                else:
                    os.environ[name] = value
        if report.defects:
            wrong.append(f"the kit found itself at fault: {report.defects}")
        found, wanted = sorted(map(list, report.broken)), sorted(case["breaks"])
        if found != wanted:
            wrong.append(f"reported broken: {found}, expected {wanted} {list(report.broken.values())}")
        unrun = [rule for rule in report.rules() if report.state(rule) == "NOT RUN"]
        if unrun != case.get("not_run", []):
            wrong.append(f"reported not run: {unrun}, expected {case.get('not_run', [])}")
        if report.exit_status() != case["exit"]:
            wrong.append(f"exit status {report.exit_status()}, expected {case['exit']} {report.missed}")
        wrong.extend(result_problems(result(provider_files(command), report), case))
        deadline = time.monotonic() + observing.OBSERVE_SECONDS
        return observing.read_pids(pidfile), deadline

    try:
        survived, unfinished = observing.watch_fixture(tmp, nonce, work)
    except observing.Unobserved as err:
        return wrong, [str(err)]
    return wrong + survived, unfinished


def change_misfits(value) -> list[str]:
    """Where a change breaks the shape that schema gives a fixture's own."""
    return fixture_misfits(value, schemas()[provider_fixture.SCHEMA]["$defs"]["change"])


def fixture_misfits(value, shape: dict | None = None) -> list[str]:
    """Where a fixture breaks protocol/provider-fixture.schema.json."""
    found = schema_errors(value, shape or schemas()[provider_fixture.SCHEMA], schemas(), provider_fixture.SCHEMA)
    unread = [error for error in found if error.endswith(UNREAD)]
    if unread:
        raise KitDefect(f"the kit cannot read the fixture's schema: {unread[0]}")
    return found


def judge_fixture(path: pathlib.Path) -> int:
    """Judge one fixture file and say what it lacks. Nothing is started, so nothing is said about any provider."""
    report = provider_fixture.judge(path, fixture_misfits)[1]
    states = {rule: report.state(rule) for rule in provider_fixture.RULES}
    for rule, words in provider_fixture.RULES.items():
        print(f"{states[rule]:8} {rule}: {words}")
        for detail in report.broken.get(rule, []):
            print(f"           {detail}")
    complete = report.exit_status() == 0
    judged = f"fixture {'complete' if complete else 'not complete'}; no provider was run"
    print(judged)
    named = provider_fixture.named(path, report, observed_identity)
    print(json.dumps({"judged": judged, "passes_the_kit": False, "fixture": named, "kit": kit_revision(), "rules": len(states),
                      "held": list(states.values()).count("held"), "broken": sorted(report.broken),
                      "not_run": [rule for rule, state in states.items() if state == "NOT RUN"]}))
    return report.exit_status()


def fixture_cases(spec: dict) -> tuple[dict[str, str], dict[str, str]]:
    """Judge every planted fixture: by name, the cases that did not come out as expected, and those that did not finish."""
    wrong, unfinished = {}, {}
    for case in spec["cases"]:
        try:
            with tempfile.TemporaryDirectory(prefix="dodona-provider-fixture-", ignore_cleanup_errors=True) as tmp:
                report = provider_fixture.judge(provider_fixture.lay_out(spec, case, pathlib.Path(tmp).resolve()), fixture_misfits)[1]
        except (OSError, KitDefect) as err:
            unfinished[case["name"]] = f"{type(err).__name__}: {err}"
            continue
        if sorted(report.broken) != sorted(case["breaks"]) or (report.exit_status() == 0) != (not case["breaks"]):
            wrong[case["name"]] = f"reported broken: {report.broken}, expected {case['breaks']}, with exit status {report.exit_status()}"
    return wrong, unfinished


def planted_site(tmp: pathlib.Path, case: dict) -> pathlib.Path:
    """The site file of one case of answer-cases.json: the reference host, a second host over it, the planted executor and ruler."""
    host_file, site_file = str(ROOT / "tools" / "host.py"), str(PLANTS / "planted_site.py")
    reference, planted = {"command": [sys.executable, host_file], "path": host_file}, [sys.executable, site_file]
    second = case.get("second", "agrees")
    tools = [*case.get("tools", [{"name": "ruler", "version": "1", "path": str(PLANTS / "planted_ruler.py")}]),
             *({"name": name, "version": "0", "path": str(tmp / folder)} for name, folder in case.get("folders", {}).items())]
    path = tmp / "site.json"
    path.write_text(json.dumps({
        "kernels": {"first": reference, "second": reference if second == "first" else {"command": [*planted, "host", second], "path": site_file}},
        "executor": {"command": [*planted, "executor", case.get("executor", "runs")], "supplied_by": "the provider kit's own cases"},
        "tools": [tool | {"version": case.get("versions", {}).get(tool["name"], tool["version"])} for tool in tools]}), encoding="utf-8")
    return path


def planted_change(spec: dict, case: dict, tmp: pathlib.Path) -> pathlib.Path | None:
    """The file of the change one case hands in, in a folder apart from the fixture, or None."""
    if "undeclared" not in case:
        return None
    for name, text in spec["files"].items():
        (tmp / name).parent.mkdir(exist_ok=True)
        (tmp / name).write_bytes(text.encode("utf-8"))
    path = tmp / "apart" / "change.json"
    if case["undeclared"] is not None:
        path.write_text(json.dumps({**spec["change"], **case["undeclared"]}), encoding="utf-8")
    return path


def answer_case(spec: dict, fixtures: dict, case: dict) -> tuple[str, str]:
    """Judge part 3 with one planted case, in a folder of its own: how it did not come out as expected, and why it did not finish."""
    whole = case.get("whole", False)
    command = [sys.executable, str(PLANTS / "planted_verifier.py"), case["mode"]]
    try:
        with tempfile.TemporaryDirectory(prefix="dodona-provider-answer-case-", ignore_cleanup_errors=True) as folder:
            tmp = pathlib.Path(folder).resolve()
            fixture = provider_fixture.lay_out(fixtures, case.get("edit", {}), tmp)
            report = judge(command, spec["deadline_ms"], spec["deadline_ms"], fixture, planted_site(tmp, case), tuple(PARTS) if whole else (FIXTURE,),
                           planted_change(spec["undeclared"], case, tmp))
    except OSError as err:
        return "", f"{type(err).__name__}: {err}"
    if report.defects:
        return "", f"the kit found itself at fault: {report.defects}"
    said = result(provider_files(command), report)
    found = {"breaks": sorted(said["broken"]), "not_run": said["not_run"], "exit": report.exit_status(), "disagree": bool(said["kernels_disagree"]),
             "passes_the_kit": said["passes_the_kit"], "says": {key: said.get(key) for key in case.get("says", {})}}
    wanted = {"breaks": sorted(case["breaks"]), "not_run": case.get("not_run", []), "exit": case["exit"], "disagree": case.get("disagree", False),
              "passes_the_kit": whole, "says": case.get("says", {})}
    lacking = [key for key in ("kernels", "executor", "fixture", "tools") if whole and not said.get(key)]
    if lacking or whole and said["judged"] != "session, wire and answers judged" + ("; undeclared change judged" if "undeclared" in case else ""):
        return f"the result of a provider that passes says {said['judged']!r} and does not name {lacking}", ""
    if found != wanted or case.get("because", "") not in report.missed.get(next(iter(wanted["not_run"]), ""), ""):
        return f"found {found}, expected {wanted} {report.broken} {report.missed}", ""
    return "", ""


def answer_cases(spec: dict, fixtures: dict) -> tuple[dict[str, str], dict[str, str]]:
    """Judge part 3 with every planted case: by name, those that did not come out as expected, and those that did not finish.
    The control is judged on all three parts, since only a provider that passes them all passes the kit."""
    wrong, unfinished = {}, {}
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        for case, (mismatch, unseen) in zip(spec["cases"], pool.map(lambda one: answer_case(spec, fixtures, one), spec["cases"])):
            name = case.get("name", case["mode"])
            if unseen:
                unfinished[name] = unseen
            elif mismatch:
                wrong[name] = mismatch
    return wrong, unfinished


def self_test() -> int:
    spec = json.loads((PLANTS / "kit-cases.json").read_text(encoding="utf-8"))
    rejected: list[str] = []
    unfinished = 0
    for case in spec["cases"]:
        name = case["mode"]
        with tempfile.TemporaryDirectory(prefix="dodona-provider-kit-case-", ignore_cleanup_errors=True) as tmp:
            wrong, unseen = planted_case(case, spec["hello_ms"], spec["request_ms"], pathlib.Path(tmp))
        if unseen:
            unfinished += 1
            print(f"UNFINISHED {name}: " + "; ".join(unseen + wrong))
        elif wrong:
            rejected.append(name)
            print(f"MISMATCH {name}: " + "; ".join(wrong))
        else:
            print(f"match    {name}")
    fixtures = json.loads((PLANTS / "fixture-cases.json").read_text(encoding="utf-8"))
    answers = json.loads((PLANTS / "answer-cases.json").read_text(encoding="utf-8"))
    total = len(spec["cases"]) + len(fixtures["cases"]) + len(answers["cases"])
    for kind, cases, (mismatched, unseen) in (("fixture", fixtures["cases"], fixture_cases(fixtures)),
                                              ("answers", answers["cases"], answer_cases(answers, fixtures))):
        for name in [case.get("name", case.get("mode")) for case in cases]:
            state, why = (("UNFINISHED", f": {unseen[name]}") if name in unseen else ("MISMATCH", f": {mismatched[name]}") if name in mismatched
                          else ("match   ", ""))
            print(f"{state} {kind}, {name}{why}")
        unfinished += len(unseen)
        rejected += [f"{kind}, {name}" for name in mismatched]
    print(json.dumps({"cases": total, "matched": total - len(rejected) - unfinished,
                      "all_matched": bool(total) and not rejected and not unfinished,
                      "unfinished": unfinished, "rejected": rejected}))
    return 2 if unfinished or not total else 1 if rejected else 0


def tell(provider: dict, report: Report) -> None:
    for rule in report.rules():
        words, state = RULES[rule][1], report.state(rule)
        print(f"{state:8} {rule}: {words}")
        for (broken, reason), detail in report.broken.items():
            if broken == rule:
                print(f"           {reason}: {detail}")
        if state == "NOT RUN":
            print(f"           {report.missed.get(rule, 'nothing exercised it')}")
    for defect in report.defects:
        print(f"KIT DEFECT {defect}")
    for told in report.disagreements:
        print(f"KERNELS DISAGREE {told}")
    said = result(provider, report)
    lacking = " and ".join(PARTS[part] for part, verdict in said["parts"].items() if verdict != "passed")
    print(said["judged"] + (". The provider passes the kit." if said["passes_the_kit"]
                            else f". This is not a pass of the kit: {lacking or 'the undeclared change'} did not pass."))
    print(json.dumps(said))


def there(folder: pathlib.Path) -> list[pathlib.Path]:
    """Everything in `folder` at any depth that is not a folder, but for what Python writes when it runs a file there. A link
    is listed wherever it leads, so that one to nothing or to a folder is not passed over."""
    return [path for path in sorted(folder.rglob("*")) if (path.is_symlink() or not path.is_dir())
            and "__pycache__" not in path.relative_to(folder).parts]


def source(path: pathlib.Path) -> str:
    """The text of a file, with what is not text replaced; nothing if it cannot be read."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def imports(path: pathlib.Path) -> set[pathlib.Path]:
    """The files `path` imports by name from its own folder or one below or above it, read from its syntax: not a mention in
    a text, not an import under a condition written as false, and no module of Python itself. A file that is not Python
    imports nothing."""
    try:
        waiting: list[ast.AST] = [ast.parse(source(path))]
    except (SyntaxError, ValueError):
        return set()
    found = set()
    while waiting:
        node = waiting.pop()
        if isinstance(node, ast.If) and isinstance(node.test, ast.Constant):
            waiting += node.body if node.test.value else node.orelse
            continue
        waiting += ast.iter_child_nodes(node)
        names = []
        if isinstance(node, ast.Import):
            names = [(path.parent, alias.name.split(".")) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = path.parents[max(node.level - 1, 0)] if node.level <= len(path.parents) else path.parent
            module = node.module.split(".") if node.module else []
            names = [(base, module)] * bool(module) + [(base, [*module, alias.name]) for alias in node.names]
        for base, parts in names:
            if getattr(node, "level", 0) == 0 and parts[0] in sys.stdlib_module_names:
                continue
            found |= {base.joinpath(*parts).with_suffix(".py"), base.joinpath(*parts, "__init__.py")}
    return found - {path}


def accounted(folder: pathlib.Path) -> tuple[list[pathlib.Path], set[pathlib.Path]]:
    """The programs to judge in `folder`, and the files those import, directly or through one another. A program is a Python
    file that can be run and is not a test. One is left out as a helper only when a judged program imports it and it says
    nothing of a manifest, however that word is quoted. So two that only import each other are both judged."""
    python = [path for path in there(folder) if path.suffix == ".py" and not path.name.startswith("test_")]
    reads = {path: imports(path) & set(python) for path in python}
    programs = [path for path in python if "__main__" in source(path)]
    used = set().union(*reads.values()) if reads else set()
    judged = {path for path in programs if path not in used or re.search(r"""["']manifest["']""", source(path))}
    while True:
        helpers, waiting = set(), list(judged)
        while waiting:
            for path in reads[waiting.pop()] - helpers:
                helpers.add(path)
                waiting.append(path)
        missed = [path for path in programs if path not in judged and path not in helpers]
        if not missed:
            return [path for path in programs if path in judged], helpers
        judged.update(missed)


def shipped(folder: pathlib.Path = ROOT / "providers") -> list[list[str]]:
    """The command of every provider program in `folder`, so that a new one is judged without being listed anywhere."""
    return [[sys.executable, str(path)] for path in accounted(folder)[0]]


def unaccounted(folder: pathlib.Path = ROOT / "providers") -> list[pathlib.Path]:
    """The files in `folder` that may be providers nobody judged: neither judged nor imported by one that is, no Python test
    (`test_*.py`), and no document or data (`.md`, `.json`, `.toml`)."""
    judged, helpers = accounted(folder)
    return [path for path in there(folder) if path not in helpers and path not in judged and (not path.is_file()
            or not (path.suffix in (".md", ".json", ".toml") or path.suffix == ".py" and path.name.startswith("test_")))]


def short(path: pathlib.Path) -> str:
    """A path as it reads inside providers/, or its last two names."""
    folder = ROOT / "providers"
    return path.relative_to(folder).as_posix() if path.is_relative_to(folder) else "/".join(path.parts[-2:])


def judge_each(commands: list[list[str]], deadline_ms: int, left_out: tuple[pathlib.Path, ...] | list[pathlib.Path] = ()) -> int:
    """Judge every provider and say what each broke. Neither one that broke a rule nor one not judged is hidden by the next,
    and a file that may be a provider nobody judged leaves the run unfinished."""
    ends = []
    for command in commands:
        provider = provider_files(command)
        print(f"== {short(pathlib.Path(command[1]))}")
        report = judge(from_anywhere(command), deadline_ms, deadline_ms)
        tell(provider, report)
        ends.append(report.exit_status())
    for path in left_out:
        print(f"NOT JUDGED {short(path)}: it is neither a Python program that can be run, nor a test, a document, data or imported by one that was judged")
    print(json.dumps({"providers": len(ends), "held_every_rule": ends.count(0), "broke_a_rule": ends.count(1), "not_judged_whole": ends.count(2),
                      "files_not_accounted_for": len(left_out)}))
    return 1 if 1 in ends else 2 if 2 in ends or not ends or left_out else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--deadline-ms", type=int, default=10000)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--shipped", action="store_true")
    parser.add_argument("--fixture", type=pathlib.Path)
    parser.add_argument("--site", type=pathlib.Path)
    parser.add_argument("--undeclared", type=pathlib.Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if args.undeclared is not None and (args.fixture is None or args.site is None):
        print(__doc__)
        return 2
    if args.fixture is not None and args.site is None and not command and not args.shipped and not args.self_test:
        return judge_fixture(pathlib.Path(os.path.abspath(args.fixture)))
    if (args.fixture is None) != (args.site is None) or args.fixture is not None and (not command or args.shipped or args.self_test):
        print(__doc__)
        return 2
    if args.self_test and not command and not args.shipped:
        return self_test()
    if args.shipped and not command and not args.self_test and args.deadline_ms >= 1:
        return judge_each(shipped(), args.deadline_ms, unaccounted())
    if args.self_test or args.shipped or not command or args.deadline_ms < 1:
        print(__doc__)
        return 2
    provider = provider_files(command)  # what is about to be judged, before it runs
    if args.fixture is None:
        report = judge(from_anywhere(command), args.deadline_ms, args.deadline_ms)
    else:
        report = judge(from_anywhere(command), args.deadline_ms, args.deadline_ms, pathlib.Path(os.path.abspath(args.fixture)),
                       pathlib.Path(os.path.abspath(args.site)), tuple(PARTS),
                       None if args.undeclared is None else pathlib.Path(os.path.abspath(args.undeclared)))
    tell(provider, report)
    return report.exit_status()


if __name__ == "__main__":
    sys.exit(main())
