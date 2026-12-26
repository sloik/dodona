"""A provider for Node's built-in test runner (decision 0035). The second real provider.

It speaks the provider protocol on standard input and output and offers two capabilities: listing a project's
tests as obligations, and checking one. It never runs a test. It describes the run a check needs, and is later
handed what the run printed, which it reads.

What it reads: each file its binding gives it that is named `test.js` or ends in `.test.js` is a test file; every
file may declare one top-level `test(...)` call with a literal name at the start of a line.
A check reads every file the binding gives (a test may read any of them), so each obligation's inputs are all of
them.

Planted defects (decision 0056): a test file `X.test.js` may have a sidecar `X.test.defects.json` beside it, a
JSON array of entries `{name, test, file, find, replace}`. The sidecar counts only if the binding gives it: a
sidecar the binding does not match is never read. Each well-formed entry is an obligation
`X.test.js::TEST::defect:NAME` that expects `violated`, with `defect_of` naming the test's own obligation. Its run
copies the binding's files into a fresh folder and runs the test on that unchanged copy first; only if it passes
does it replace `find`, which must occur exactly once, in the copy of `file`, and run the test again. The source
files are never changed. The defect is caught (`passed`) only when the clean copy passed and the defected copy's
one top-level result is the named test's own failure, not a load error.

    python providers/node-test/provider.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

NAME, VERSION, PROTOCOL = "dodona.node-test", "0.4.0", "0.2"
STRENGTH = {"class": "test", "rank": "sampled"}
WALL_MS = 120_000
OUTPUT_BYTES = 8_388_608  # the run's `output_bytes`, and what the runner keeps of each clean-run stream
TEST_FILE = re.compile(r"(?:.*/)?(?:test|[^/]+\.test)\.js")
SIDECAR = re.compile(r"((?:.*/)?[^/]+\.test)\.defects\.json")  # X.test.defects.json, beside X.test.js
FIELDS = {"name", "test", "file", "find", "replace"}
STALE = "dodona-defect: stale"
CLEAN_FAILED = "dodona-defect: clean-copy-failed"
# The runner of a planted defect, passed to `node --eval`. Its arguments: the test file, the sidecar, the entry's
# place in it, then every file of the binding. It copies them into a fresh folder keeping their relative paths.
# If `find` does not occur exactly once in the copy of `file` it prints STALE and exits 3. Otherwise it runs the
# test on the unchanged copy, keeping what that run prints; unless it exits 0 with one top-level result, `ok`
# naming the test, it prints CLEAN_FAILED, then what the clean run printed, and exits 4: a copy the test fails on
# before any change (a file the test reads that the binding leaves out, say) cannot show that the change was
# caught (#297). It keeps at most OUTPUT_BYTES of each of the clean run's output streams, the run's own
# `output_bytes`: a clean run that prints more is stopped and counts as failed. Only then does it copy the files
# again into a second fresh folder, so that the defect run sees nothing the clean run wrote (#301), replace there
# the one occurrence of `find` (bytes, taken literally), run the test and exit with the test runner's status. Both
# folders are removed. If it cannot finish, it exits 2. It is one line of printable ASCII without / \ ~ @ $ % or two dots, because the host
# refuses an argument holding any of them that is not an input path.
DEFECT_RUNNER = " ".join(("""
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
const argv = process.argv.slice(1), test = argv[0], files = argv.slice(3);
const entry = JSON.parse(fs.readFileSync(argv[1], 'utf8'))[Number(argv[2])];
const dirs = [], nl = String.fromCharCode(10);
const stage = () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-defect-'));
  dirs.push(dir);
  for (const file of files) {
    const copy = path.join(dir, file);
    fs.mkdirSync(path.dirname(copy), {recursive: true});
    fs.copyFileSync(file, copy);
  }
  return dir;
};
const run = (dir, stdio) => cp.spawnSync(process.execPath, ['--test', '--test-reporter=tap', '--', test],
                                         {cwd: dir, stdio, maxBuffer: """ + str(OUTPUT_BYTES) + """});
let status = 2;
try {
  const dir = stage();
  if (!files.includes(entry.file)) throw new Error('the defect names a file the run was not given');
  const target = path.join(dir, entry.file), text = fs.readFileSync(target), find = Buffer.from(entry.find, 'utf8');
  const at = text.indexOf(find);
  if (at < 0 || text.indexOf(find, at + 1) >= 0) {
    fs.writeSync(1, '""" + STALE + """' + nl);
    status = 3;
  } else {
    const clean = run(dir, 'pipe'), out = clean.stdout || Buffer.alloc(0), err = clean.stderr || Buffer.alloc(0);
    const tops = String(out).split(nl).filter((line) => line.startsWith('ok ') || line.startsWith('not ok '));
    if (clean.status !== 0 || tops.length !== 1 || tops[0] !== 'ok 1 - ' + entry.test) {
      fs.writeSync(1, '""" + CLEAN_FAILED + """' + nl);
      fs.writeSync(1, out);
      fs.writeSync(2, err);
      status = 4;
    } else {
      const fresh = stage();
      fs.writeFileSync(path.join(fresh, entry.file), Buffer.concat([text.subarray(0, at),
                                                                    Buffer.from(entry.replace, 'utf8'),
                                                                    text.subarray(at + find.length)]));
      const done = run(fresh, 'inherit');
      status = done.status === null ? 2 : done.status;
    }
  }
} catch (err) {
  fs.writeSync(2, String(err) + String.fromCharCode(10));
  status = 2;
} finally {
  for (const dir of dirs) fs.rmSync(dir, {recursive: true, force: true});
}
process.exitCode = status;
""").split())
LOAD_ERRORS = {"MODULE_NOT_FOUND", "ERR_MODULE_NOT_FOUND"}
# A top-level call: `test(` at the start of a line, then a quoted literal, then a comma.
CALL = re.compile(r"""test\((['"])((?:\\.|(?!\1)[^\\\n])*)\1\s*,""")
ESCAPES = {"\\'": "'", '\\"': '"', "\\\\": "\\"}


MAX_LINE_BYTES: int | None = None


def accept_hello(hello) -> bool:
    """Take the session terms from hello: True when a manifest may be sent.

    False means exit without answering: hello offered no version this provider
    speaks (there is no agreed version to speak an error in), or it did not
    state the line limit every line it prints must fit.
    """
    global MAX_LINE_BYTES
    if not isinstance(hello, dict) or hello.get("type") != "hello":
        return False
    offered, limits = hello.get("protocol"), hello.get("limits")
    limit = limits.get("max_line_bytes") if isinstance(limits, dict) else None
    if not isinstance(offered, list) or PROTOCOL not in offered:
        return False
    if type(limit) is not int or limit < 1:
        return False
    MAX_LINE_BYTES = limit
    return True


def send(message: dict) -> None:
    line = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if MAX_LINE_BYTES is not None and len(line) > MAX_LINE_BYTES:
        # Never print a line longer than max_line_bytes from hello. An answer
        # that would not fit becomes a short error under the same id, keeping
        # an error's own code; a line with no id to answer under, such as the
        # manifest, is not sent at all and the session ends without answering.
        ident = message.get("id")
        if not isinstance(ident, str) or not ident:
            raise SystemExit(0)
        code = message.get("code") if message.get("type") == "error" else "internal"
        if code not in ("invalid-request", "unsupported", "unavailable", "internal"):
            code = "internal"
        line = json.dumps({"type": "error", "id": ident, "code": code,
                           "detail": "the answer exceeds max_line_bytes"},
                          ensure_ascii=False).encode("utf-8")
        if len(line) > MAX_LINE_BYTES:
            line = json.dumps({"type": "error", "id": ident, "code": code},
                              ensure_ascii=False).encode("utf-8")
        if len(line) > MAX_LINE_BYTES:
            raise SystemExit(0)
    sys.stdout.buffer.write(line + b"\n")
    sys.stdout.buffer.flush()


def read():
    line = sys.stdin.buffer.readline()
    return json.loads(line.decode("utf-8")) if line else None


def literal(raw: str) -> str | None:
    """The value of a quoted literal's body, or None if it uses an escape other than \\' \\" \\\\."""
    out, i = [], 0
    while i < len(raw):
        if raw[i] == "\\":
            pair = raw[i:i + 2]
            if pair not in ESCAPES:
                return None
            out.append(ESCAPES[pair])
            i += 2
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


def tests_in(text: str) -> tuple[list[str], list[dict]]:
    """The names of the top-level tests in a file, and what was refused, with a reason each."""
    names, rejected = [], []
    # Lines as JavaScript ends them: str.splitlines also breaks at a form feed, a vertical tab and other controls.
    for number, line in enumerate(re.split("\r\n|[\n\r\u2028\u2029]", text), 1):
        if not line.startswith("test("):
            continue
        m = CALL.match(line)
        name = literal(m.group(2)) if m else None
        if name is None:
            rejected.append({"line": number, "code": "name-not-literal", "detail": "a test named by anything but one plain string literal"})
        elif not name.strip() or "#" in name or "\\" in name:
            # The runner's TAP output escapes # and \ in names; a name holding them could not be told apart.
            rejected.append({"line": number, "code": "name-unreadable", "detail": "an empty name, or one holding # or \\"})
        elif name in names:
            rejected.append({"line": number, "code": "name-twice", "detail": f"the name {name!r} is used twice in the file"})
        else:
            names.append(name)
    twice = {r["detail"] for r in rejected if r["code"] == "name-twice"}
    names = [n for n in names if f"the name {n!r} is used twice in the file" not in twice]  # neither copy is checked
    return names, rejected


def strict_json(text: str):
    """JSON with no repeated key and no NaN or Infinity: what a later reader might take differently is refused."""
    def pairs(items):
        if len({key for key, _ in items}) != len(items):
            raise ValueError("a key is repeated")
        return dict(items)

    def constant(word):
        raise ValueError(f"{word} is not JSON")
    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def entry_problem(entry, test: str | None, files: list[str]) -> tuple[str, str] | None:
    """Why one sidecar entry is not a well-formed planted defect of `test`, or None if it is."""
    if not isinstance(entry, dict) or set(entry) != FIELDS:
        return "defect-malformed", "an entry has exactly the fields name, test, file, find and replace"
    if not all(isinstance(entry[key], str) for key in FIELDS):
        return "defect-malformed", "every field of an entry is a string"
    if not entry["name"] or any(c in entry["name"] for c in "#\\:"):
        return "defect-malformed", "a defect name is a non-empty string without # \\ or :"
    if not entry["find"]:
        return "defect-malformed", "find is a non-empty string"
    if test is None or entry["test"] != test:
        return "defect-test-unknown", "the entry does not name the top-level test of its test file"
    if entry["file"] not in files:
        return "defect-file-outside", "the entry's file is not among the binding's files"
    return None


def defects(sidecar: str, tests: dict[str, str], files: list[str]) -> tuple[list[dict], list[dict]]:
    """The well-formed entries of one sidecar the binding gives, and what was refused, with a reason each."""
    path = SIDECAR.fullmatch(sidecar).group(1) + ".js"
    try:
        entries = strict_json(pathlib.Path(sidecar).read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError):
        entries = None
    names = [e["name"] for e in entries if isinstance(e, dict) and isinstance(e.get("name"), str)] \
        if isinstance(entries, list) else []
    if not isinstance(entries, list) or len(set(names)) != len(names):
        return [], [{"name": sidecar, "code": "defects-malformed",
                     "detail": "a sidecar is one JSON array, and no defect name in it is repeated"}]
    listed, rejected = [], []
    for number, entry in enumerate(entries, 1):
        problem = entry_problem(entry, tests.get(path), files)
        if problem:
            rejected.append({"name": f"{sidecar}:{number}", "code": problem[0], "detail": problem[1]})
        else:
            listed.append(entry)
    return listed, rejected


def enumerate_obligations(body: dict) -> dict:
    files = sorted((f["path"] for f in body["files"]), key=lambda path: path.encode("utf-16-be"))
    obligations, rejected = [], []
    for path in files:
        if not TEST_FILE.fullmatch(path):
            continue
        names, refused = tests_in(pathlib.Path(path).read_text(encoding="utf-8"))
        if refused:
            rejected.extend({"name": f"{path}:{item['line']}", "code": item["code"], "detail": item["detail"]}
                            for item in refused)
            continue
        if len(names) > 1:
            rejected.append({"name": path, "code": "multiple-tests",
                             "detail": "an evidence file must declare one top-level test"})
            continue
        if names:
            name, = names
            if name == path:
                rejected.append({"name": path, "code": "name-is-file",
                                 "detail": "Node can report this file name when no test runs"})
                continue
            obligations.append({"name": f"{path}::{name}", "kind": "check", "specified_by": [path],
                                "targets": [file for file in files if file != path], "expect": "holds",
                                "config": {"file": path, "test": name}, "inputs": files})
    # Planted defects, each beside its test's own obligation. Only a sidecar among the binding's files is read.
    tests = {o["config"]["file"]: o["config"]["test"] for o in obligations}
    planted: dict[str, list[dict]] = {}
    for sidecar in files:
        if SIDECAR.fullmatch(sidecar):
            listed, refused = defects(sidecar, tests, files)
            planted[SIDECAR.fullmatch(sidecar).group(1) + ".js"] = listed
            rejected.extend(refused)
    with_defects = []
    for own in obligations:
        with_defects.append(own)
        for entry in planted.get(own["config"]["file"], []):
            with_defects.append({**own, "name": f"{own['name']}::defect:{entry['name']}", "expect": "violated",
                                 "defect_of": own["name"], "config": {**own["config"], "defect": entry}})
    return {"obligations": with_defects, "rejected": rejected}


def describe_run(body: dict) -> dict:
    config = body["obligation"]["config"]
    if "defect" in config:
        sidecar = config["file"][:-len(".js")] + ".defects.json"
        entries = strict_json(pathlib.Path(sidecar).read_text(encoding="utf-8"))
        place, = [i for i, entry in enumerate(entries) if entry == config["defect"]]
        args = ["--eval", DEFECT_RUNNER, "--", config["file"], sidecar, str(place), *(f["path"] for f in body["inputs"])]
    else:
        args = ["--test", "--test-reporter=tap", "--", config["file"]]
    return {"next": {"program": {"tool": "node", "path": "bin/node"},
                     "args": args,
                     "inputs": body["inputs"], "outputs": [], "limits": {"wall_ms": WALL_MS, "output_bytes": OUTPUT_BYTES},
                     "platform": body["platform"],
                     # Only the tool this run uses: a site may pin others, which this run neither needs nor runs.
                     "tools": [{"name": t["name"], "digest": t["digest"]} for t in body["tools"] if t["name"] == "node"]}}


TOP_LEVEL = re.compile(r"(not ok|ok) [0-9]+ - (.*)")
PLAN, COUNT = re.compile(r"1\.\.[0-9]+"), re.compile(r"# (tests|skipped) ([0-9]+)")
# A field of a top-level result's diagnostic block: two spaces in, so never a subtest's or a multi-line value's.
FIELD = re.compile(r"  ([A-Za-z][A-Za-z0-9_]*): (.*)")


def scalar(raw: str) -> str:
    """A one-line YAML value as Node's TAP reporter writes it: quoted with ' or ", or plain."""
    if len(raw) >= 2 and raw[0] == raw[-1] == "'":
        return raw[1:-1].replace("''", "'")
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        try:
            return json.loads(raw)
        except ValueError:
            return raw
    return raw


def failure_kind(lines: list[str], at: int) -> str:
    """Why the result on line `at` failed: "own" in the test's own code, "loading" a file or module, or "other".

    A load failure is named first: matching it and another kind, it is why the test could not fail on its own.
    A field given twice cannot be the test's own failure, since it cannot be told which value is the test's."""
    fields: dict[str, list[str]] = {}
    if lines[at + 1:at + 2] == ["  ---"]:
        for line in lines[at + 2:]:
            if line == "  ...":
                break
            if field := FIELD.fullmatch(line):
                fields.setdefault(field.group(1), []).append(scalar(field.group(2)))
    if "SyntaxError" in fields.get("name", []) or LOAD_ERRORS & set(fields.get("code", [])):
        return "loading"
    if any(len(values) > 1 for values in fields.values()):
        return "other"
    return "own" if fields.get("failureType") == ["testCodeFailure"] else "other"


def counted(lines: list[str]) -> dict:
    """Node's own count of the tests and cases of a run, and of those it skipped. It stands below the last plan line of the
    TAP text. What a test prints stands above that line, behind a #, and what it throws is indented."""
    plans = [at for at, line in enumerate(lines) if PLAN.fullmatch(line)]
    return {said.group(1): int(said.group(2)) for line in lines[plans[-1]:] if (said := COUNT.fullmatch(line))} if plans else {}


def interpret(obligation: dict, report: dict) -> dict:
    """Require exactly one top-level TAP result naming the test and agreeing with the exit status.

    For a planted defect, `passed` means the defect was caught: the clean copy passed, and then the named test
    failed in its own code.

    A result says how many tests and cases there were and how many of them Node skipped (decision 0080). A test that
    fails ends where it throws, so its failure isn't a finished look at the file. The run of a planted defect has to
    show one failure or none, and either way it has shown it."""
    text = pathlib.Path(report["captured_output"]["path"]).read_text(encoding="utf-8", errors="replace")
    status = report.get("exit_status")
    if type(status) is not int:
        status = -1
    lines = text.splitlines()
    tops = [(at, result) for at, line in enumerate(lines) if (result := TOP_LEVEL.fullmatch(line))]
    config = obligation["config"]
    name = config["test"]
    summary = {"exit_status": status, "top_level_results": len(tops)}

    def decided(verdict: str) -> dict:
        reach = {"finished": "defect" in config or verdict == "passed", "stated": counted(lines)}
        return {"final": {"verdict": verdict, "strength": STRENGTH, "reach": reach, "summary": summary}}

    if "defect" in config and lines[:1] == [STALE] and status == 3:
        # The runner prints this before any test runs and exits 3; a test printing it would not exit 3.
        return {"final": {"verdict": "error", "reason": "stale-defect", "summary": summary}}
    if "defect" in config and lines[:1] == [CLEAN_FAILED] and status == 4:
        # The runner prints this, then what the clean copy printed, and exits 4; a test printing it would not exit 4.
        return {"final": {"verdict": "error", "reason": "clean-copy-failed", "summary": summary}}
    if name == config["file"] or len(tops) != 1 or tops[0][1].group(2) != name:
        # No test of this name ran, another ran, the file did not load, or a result carries a directive such as
        # # SKIP or # TODO. A file that fails to load is reported under the file's name, not the test's.
        return {"final": {"verdict": "error", "reason": "not-this-test", "summary": summary}}
    (at, top), = tops
    if "defect" in config:
        if top.group(1) == "ok" and status == 0:
            return decided("failed")  # the defect survived
        if top.group(1) == "not ok" and status == 1:
            kind = failure_kind(lines, at)
            if kind == "own":
                return decided("passed")
            reason = "defect-broke-loading" if kind == "loading" else "not-the-tests-own-failure"
            return {"final": {"verdict": "error", "reason": reason, "summary": summary}}
    elif top.group(1) == "ok" and status == 0:
        return decided("passed")
    elif top.group(1) == "not ok" and status == 1:
        return decided("failed")
    return {"final": {"verdict": "error", "reason": "result-and-exit-disagree", "summary": summary}}


def main() -> int:
    hello = read()
    if not hello:
        return 1
    if not accept_hello(hello):
        return 0  # no version in common, or no line limit stated: exit without answering
    send({"type": "manifest", "echo": hello.get("echo", ""), "manifest": {
        "protocol": PROTOCOL, "name": NAME, "version": VERSION,
        "capabilities": [{"capability": "obligation.enumerate", "determinism": "deterministic"},
                         {"capability": "obligation.check", "determinism": "deterministic", "strength": STRENGTH}],
        "tools": [{"name": "node", "constraint": ">=22"}],
        "trusted_base": ["the test shows the property on the examples it runs, and no more",
                         "the Node runtime runs the test and reports its result correctly"]}})
    started: dict[str, dict] = {}
    while True:
        message = read()
        if message is None or message.get("type") == "shutdown":
            return 0
        body, capability = message.get("body", {}), message.get("capability")
        try:
            if capability == "obligation.enumerate":
                answer = enumerate_obligations(body)
            elif capability == "obligation.check" and body.get("op") == "start":
                started[message["id"]] = body["obligation"]
                answer = describe_run(body)
            elif capability == "obligation.check" and body.get("op") == "run.result":
                answer = interpret(started[body["check"]], body["report"])
            else:
                send({"type": "error", "id": message.get("id"), "code": "unsupported", "detail": "not something this provider does"})
                continue
        except (KeyError, OSError, ValueError) as err:
            send({"type": "error", "id": message.get("id"), "code": "invalid-request", "detail": f"{type(err).__name__}: {err}"})
            continue
        send({"type": "result", "id": message["id"], "capability": capability, "body": answer})


if __name__ == "__main__":
    sys.exit(main())
