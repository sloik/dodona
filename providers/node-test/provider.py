"""A provider for Node's built-in test runner (decision 0035). The second real provider.

It speaks the provider protocol on standard input and output and offers two capabilities: listing a project's
tests as obligations, and checking one. It never runs a test. It describes the run a check needs, and is later
handed what the run printed, which it reads.

What it reads: each file its binding gives it that is named `test.js` or ends in `.test.js` is a test file; every
file may declare one top-level `test(...)` call with a literal name at the start of a line. A test file in which
none is found, and one with another ending (`.test.mjs`, `.test.ts`), is refused by name, so that nobody takes its
silence for a check (decision 0081).
A check reads every file the binding gives (a test may read any of them), so each obligation's inputs are all of
them.

Planted defects (decision 0056): a test file `X.test.js` may have a sidecar `X.test.defects.json` beside it, a
JSON array of entries `{name, test, file, find, replace}`. The sidecar counts only if the binding gives it: a
sidecar the binding does not match is never read. Each well-formed entry is an obligation
`X.test.js::TEST::defect:NAME` that expects `violated`, with `defect_of` naming the test's own obligation. Its run
copies the binding's files into a fresh folder and runs the test on that unchanged copy first; only if it passes
does it replace `find`, which must occur exactly once, in the copy of `file`, and run the test again. The source
files are never changed. The defect is caught (`passed`) only when the clean copy passed and the test then
failed in its own code or in that of its cases (subtests), and in no other way: not because a module could not be
loaded, a hook failed or time ran out, and not in a way that shows nobody whose failure it is (decision 0081).

    python providers/node-test/provider.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

NAME, VERSION, PROTOCOL = "dodona.node-test", "0.6.0", "0.2"
STRENGTH = {"class": "test", "rank": "sampled"}
WALL_MS = 120_000
OUTPUT_BYTES = 8_388_608  # the run's `output_bytes`, and the most either stream of one of the runner's two runs may print
TEXT_BYTES = 1_048_576  # what the runner passes on of each of these streams
TEST_FILE = re.compile(r"(?:.*/)?(?:test|[^/]+\.test)\.js")
OTHER_TEST_FILE = re.compile(r"(?:.*/)?(?:test|[^/]+\.test)\.[cm]?[jt]sx?")  # named like one, but with another ending
SIDECAR = re.compile(r"((?:.*/)?[^/]+\.test)\.defects\.json")  # X.test.defects.json, beside X.test.js
FIELDS = {"name", "test", "file", "find", "replace"}
# The packages an installer put into the project, as a tool (decision 0088), and what a run may say of a path inside a tool.
PACKAGES, INSTALLED = "node-packages", "node_modules"
NAMEABLE = re.compile(r"[A-Za-z0-9._-]+")
# How a run gets them. Node looks for a package only in a folder of this name above the file that asks, so a runner links it into the
# folder the test runs in, and takes the link away again before anything is deleted there. A run can name only a file of a tool, so
# the last argument is any file in that folder, and `packages_from` has the runner go up from it. That text stands before a runner
# only if the check has the tool. On Windows the link is a junction, which needs no right.
LINKS = """
const beside = (dir) => path.join(dir, '""" + INSTALLED + """');
const link = (dir) => { if (typeof packages === 'string') fs.symlinkSync(packages, beside(dir), 'junction'); };
const unlink = (dir) => {
  if (typeof packages !== 'string') return;
  try { fs.unlinkSync(beside(dir)); } catch (err) { if (err.code !== 'ENOENT') throw err; }
};
"""
# The runner of a test with packages: the plain command, with the link beside it. It ends as that command ends, or with 2.
WITH_PACKAGES = " ".join(("""
const fs = require('fs'), path = require('path'), cp = require('child_process');
""" + LINKS + """
link('.');
const done = cp.spawnSync(process.execPath, ['--test', '--test-reporter=tap', '--', process.argv[1]], {stdio: 'inherit'});
unlink('.');
process.exitCode = done.status === null ? 2 : done.status;
""").split())
# Node's words when it finds no package of a name, and the code it gives that. A file by its path is the binding's to claim.
NO_PACKAGE = re.compile(r"Cannot find (?:package|module) '(?!\.{0,2}[\\/]|[A-Za-z]:[\\/])[^']+'")
NO_MODULE = re.compile(r"code: '(?:ERR_)?MODULE_NOT_FOUND'")
# What the runner of a planted defect prints first, on a line of its own.
SPEAKS = "dodona-defect: "
STALE, CLEAN_FAILED, RAN = SPEAKS + "stale", SPEAKS + "clean-copy-failed", SPEAKS + "ran "
# The runner of a planted defect, passed to `node --eval`. Its arguments: the test file, the sidecar, the entry's
# place in it, then every file of the binding. It copies them into a fresh folder keeping their relative paths.
# If `find` does not occur exactly once in the copy of `file` it prints STALE and exits 3. Otherwise it runs the
# test on the unchanged copy; unless that run exits 0 with one top-level result, a pass of the named test, it
# prints CLEAN_FAILED and exits 4: a copy the test fails on before any change (a file the test reads that the
# binding leaves out, say) cannot show that the change was caught (#297). Only then does it copy the files again
# into a second fresh folder, so that the defect run sees nothing the clean run wrote (#301), replace there the one
# occurrence of `find` (bytes, taken literally) and run the test again. Then it prints RAN with what was reported of
# that run, and exits with its status, or with 2 if it did not end by itself. In every case its own line comes
# first, and after it what the last run printed, cut to TEXT_BYTES a stream. If it cannot finish, it exits 2.
#
# Both runs are made the same way, so that the replacement is all they differ in: each has a folder for temporary
# files of its own, each keeps whole stack traces, each is stopped if it prints more than OUTPUT_BYTES. Node gives a
# stopped run a status as if the test had failed, so that status isn't used: such a run didn't end by itself. `reporter`
# is handed to Node's test runner as a module of its own and says one thing at the end, or nothing: how many
# top-level results there were, the last one's name, whether it is ok and whether it is marked (skip, todo or an
# expected failure), how many tests and cases there were and how many of these were skipped (decision 0080), and
# the distinct failures. A failure below a result that counts as none (it is ok, or marked
# TODO) is left out. Each is Node's word for its kind, and where it was made: "loading" if the error or one of its
# causes comes from Node's module loader, else the class whose `run` in Node's test runner called the code that made
# it (`Test` for a test or a case, `TestHook` for a hook), else null. The loader and that `run` are told by their
# frames in the error's stack, below the message, which might hold anything. An error that compared values with
# functions reaches a reporter as Node's text about it alone, so its stack is read from there.
#
# It is one line of printable ASCII without / \ ~ @ $ % or two dots, because the host refuses an argument holding
# any of them that is not an input path.
DEFECT_RUNNER = " ".join(("""
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
const argv = process.argv.slice(1), test = argv[0], files = argv.slice(3);
const entry = JSON.parse(fs.readFileSync(argv[1], 'utf8'))[Number(argv[2])];
const dirs = [], nl = String.fromCharCode(10), slash = String.fromCharCode(47);
""" + LINKS + """
const reporter = async function* (source) {
  const codes = ['MODULE_NOT_FOUND', 'ERR_MODULE_NOT_FOUND', 'ERR_REQUIRE_ESM'], inspected = Symbol.for('nodejs.util.inspect.custom');
  const frame = '^ {4}at (?:.*[ (])?', loader = new RegExp(frame + 'node:internal.modules.');
  const run = new RegExp('^ {4}at (?:async )?([A-Za-z]+)[.]run [(]node:internal.test_runner.');
  const stack = (error) => {
    const text = typeof error.stack === 'string' ? error.stack : typeof error[inspected] === 'function' ? String(error[inspected]()) : '';
    const message = typeof error.message === 'string' ? error.message : '', at = text.indexOf(message);
    const lines = text.slice(at < 0 ? 0 : at + message.length).split(String.fromCharCode(10));
    const is = (line) => line.startsWith(' '.repeat(4) + 'at ');
    const end = lines.findLastIndex(is) + 1, start = lines.findLastIndex((line, n) => n < end && !is(line)) + 1;
    return lines.slice(start, end);
  };
  const where = (error) => {
    let made = null;
    for (let depth = 0; depth < 8 && typeof error === 'object' && error !== null; depth += 1, error = error.cause) {
      const frames = stack(error), first = frames.findIndex((line) => run.test(line));
      if (codes.includes(error.code) || frames.slice(0, first < 0 ? frames.length : first).some((line) => loader.test(line))) return 'loading';
      if (depth === 0 && first >= 0) made = run.exec(frames[first])[1];
    }
    return made;
  };
  const told = {results: 0, name: null, ok: null, marked: null, tests: 0, skipped: 0}, found = [];
  for await (const {type, data} of source) {
    if (type !== 'test:pass' && type !== 'test:fail') continue;
    const ok = type === 'test:pass';
    if (data.details.type !== 'suite') { told.tests += 1; told.skipped += Number(data.skip !== undefined); }
    if (data.nesting === 0) {
      told.results += 1; told.name = data.name; told.ok = ok;
      told.marked = [data.skip, data.todo, data.expectFailure].some((mark) => mark !== undefined);
    }
    if (ok || data.todo !== undefined) {
      while (found.length > 0 && found[found.length - 1].nesting > data.nesting) found.pop();
    } else {
      const {failureType, cause} = data.details.error;
      found.push({nesting: data.nesting, failure: JSON.stringify([String(failureType), where(cause)])});
    }
  }
  told.failures = Array.from(new Set(found.map((one) => one.failure)), (failure) => JSON.parse(failure));
  yield JSON.stringify(told);
};
const stage = () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-defect-'));
  dirs.push(dir);
  fs.mkdirSync(path.join(dir, 'tmp'));
  for (const file of files) {
    const copy = path.join(dir, 'work', file);
    fs.mkdirSync(path.dirname(copy), {recursive: true});
    fs.copyFileSync(file, copy);
  }
  link(path.join(dir, 'work'));
  return dir;
};
const run = (dir) => {
  const tmp = path.join(dir, 'tmp'), report = path.join(dir, 'report');
  const done = cp.spawnSync(process.execPath, ['--stack-trace-limit=100000', '--test',
    '--test-reporter=data:text' + slash + 'javascript,' + encodeURIComponent('export default ' + reporter), '--test-reporter-destination=' + report,
    '--test-reporter=spec', '--test-reporter-destination=stdout', '--', test],
    {cwd: path.join(dir, 'work'), env: Object.assign({}, process.env, {TMPDIR: tmp, TEMP: tmp, TMP: tmp}), maxBuffer: """ + str(OUTPUT_BYTES) + """});
  try { done.told = JSON.parse(fs.readFileSync(report, 'utf8')); } catch (err) { done.told = {}; }
  if (done.error || done.status === null) done.status = 2;
  return done;
};
const say = (line, done) => {
  fs.writeSync(1, line + nl);
  [done.stdout, done.stderr].forEach((text, n) => { if (text) fs.writeSync(n + 1, text.subarray(0, """ + str(TEXT_BYTES) + """)); });
};
let status = 2;
try {
  const dir = stage();
  if (!files.includes(entry.file)) throw new Error('the defect names a file the run was not given');
  const text = fs.readFileSync(path.join(dir, 'work', entry.file)), find = Buffer.from(entry.find, 'utf8');
  const at = text.indexOf(find);
  if (at < 0 || text.indexOf(find, at + 1) >= 0) {
    say('""" + STALE + """', {});
    status = 3;
  } else {
    const clean = run(dir), {results, name, ok, marked} = clean.told;
    if (clean.status !== 0 || results !== 1 || name !== entry.test || !ok || marked) {
      say('""" + CLEAN_FAILED + """', clean);
      status = 4;
    } else {
      const fresh = stage();
      fs.writeFileSync(path.join(fresh, 'work', entry.file), Buffer.concat([text.subarray(0, at),
                                                                            Buffer.from(entry.replace, 'utf8'),
                                                                            text.subarray(at + find.length)]));
      const done = run(fresh);
      say('""" + RAN + """' + JSON.stringify(done.told), done);
      status = done.status;
    }
  }
} catch (err) {
  fs.writeSync(2, String(err) + nl);
  status = 2;
} finally {
  for (const dir of dirs) unlink(path.join(dir, 'work'));
  for (const dir of dirs) fs.rmSync(dir, {recursive: true, force: true});
}
process.exitCode = status;
""").split())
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
            if OTHER_TEST_FILE.fullmatch(path):
                rejected.append({"name": path, "code": "not-js", "detail": "a test file's name ends in .js; this one is not read as a test"})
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
        if not names:
            rejected.append({"name": path, "code": "no-test",
                             "detail": "no line of this file starts with test( and a name in quotes"})
            continue
        name, = names
        if name == path:
            rejected.append({"name": path, "code": "name-is-file",
                             "detail": "Node can report this file name when no test runs"})
            continue
        # Nothing here tells which files a test loads, so neither list is written: its check may read every file of the
        # binding, and all of them but the test file are its targets (decision 0086).
        obligations.append({"name": f"{path}::{name}", "kind": "check", "specified_by": [path], "expect": "holds",
                            "config": {"file": path, "test": name}})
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


def file_among(packages: pathlib.Path) -> str | None:
    """The first file by name that a run can name in the folder of packages: one at its top, or a package's own description."""
    for entry in sorted(packages.iterdir(), key=lambda each: each.name) if packages.is_dir() else ():
        if NAMEABLE.fullmatch(entry.name):
            if entry.is_file():
                return entry.name
            if (entry / "package.json").is_file():
                return entry.name + "/package.json"
    return None


def packages_from(file: str) -> str:
    """What a runner starts with, to take that file off the end of its arguments and find the folder it is in."""
    up = 1 + file.count("/")
    return "const packages = " + "require('path').dirname(" * up + "process.argv.pop()" + ")" * up + "; "


def cannot_check(reason: str) -> dict:
    """No run would help. The check is asked again once its files or its tools are others."""
    return {"final": {"verdict": "unsupported", "reason": reason}}


def describe_run(body: dict) -> dict:
    config = body["obligation"]["config"]
    ahead, packages = "", []
    if any(tool["name"] == PACKAGES for tool in body["tools"]):
        if any(f["path"].startswith(INSTALLED + "/") for f in body["inputs"]):
            return cannot_check("installed-files-claimed")
        file = file_among(pathlib.Path(INSTALLED))
        if file is None:
            return cannot_check("no-nameable-package")
        ahead, packages = packages_from(file), ["${tool:" + PACKAGES + "}/" + file]
    if "defect" in config:
        sidecar = config["file"][:-len(".js")] + ".defects.json"
        entries = strict_json(pathlib.Path(sidecar).read_text(encoding="utf-8"))
        place, = [i for i, entry in enumerate(entries) if entry == config["defect"]]
        args = ["--eval", ahead + DEFECT_RUNNER, "--", config["file"], sidecar, str(place), *(f["path"] for f in body["inputs"]), *packages]
    elif packages:
        args = ["--eval", ahead + WITH_PACKAGES, "--", config["file"], *packages]
    else:
        args = ["--test", "--test-reporter=tap", "--", config["file"]]
    return {"next": {"program": {"tool": "node", "path": "bin/node"},
                     "args": args,
                     "inputs": body["inputs"], "outputs": [], "limits": {"wall_ms": WALL_MS, "output_bytes": OUTPUT_BYTES},
                     "platform": body["platform"],
                     # Only the tools this run uses: a site may pin others, which this run neither needs nor runs.
                     "tools": [{"name": t["name"], "digest": t["digest"]} for t in body["tools"] if t["name"] in ("node", PACKAGES)]}}


# A top-level result in the runner's TAP text: a case's stands deeper, and what a test prints stands behind a #.
TOP_LEVEL = re.compile(r"(not ok|ok) [0-9]+ - (.*)")
PLAN, COUNT = re.compile(r"1\.\.[0-9]+"), re.compile(r"# (tests|skipped) ([0-9]+)")
# Node's words for a failure that lies in the code of a test or a case, and for one that only tells of another failure.
OWN_KINDS = {"testCodeFailure", "uncaughtException", "unhandledRejection"}
TELLS_OF_ANOTHER = {"subtestsFailed", "cancelledByParent"}


def printed_lines(path: str) -> list[str]:
    """The lines as the runner ended them. Python's text mode and splitlines also break at characters a message may hold."""
    return [line.removesuffix("\r") for line in pathlib.Path(path).read_bytes().decode("utf-8", errors="replace").split("\n")]


def counted(lines: list[str]) -> dict:
    """Node's own count of the tests and cases of a run, and of those it skipped. It stands below the last plan line of the
    TAP text. What a test prints stands above that line, behind a #, and what it throws is indented."""
    plans = [at for at, line in enumerate(lines) if PLAN.fullmatch(line)]
    return {said.group(1): int(said.group(2)) for line in lines[plans[-1]:] if (said := COUNT.fullmatch(line))} if plans else {}


def told_of_run(line: str) -> dict:
    """What the runner says about a run of the copy with the defect, or nothing if this isn't its line."""
    try:
        told = json.loads(line.removeprefix(RAN)) if line.startswith(RAN) else {}
    except ValueError:
        return {}
    return told if isinstance(told, dict) else {}


def not_noticed(failures: list[list]) -> str | None:
    """Why a test that failed does not show that its own code noticed the defect, or None if it does (decision 0081).

    Each failure is Node's word for its kind and where it was made. All of them count, because a test can trip over
    what a failed hook, a time limit or a missing module left behind, and that is not noticing. A load failure is
    named first, then one that is known not to be the test's own, then one that shows nobody whose it is."""
    said = [(kind, where) for kind, where in failures if kind not in TELLS_OF_ANOTHER]
    if any(where == "loading" for _, where in said):
        return "defect-broke-loading"
    if not said or any(kind not in OWN_KINDS or where not in ("Test", None) for kind, where in said):
        return "not-the-tests-own-failure"
    return "failure-untraceable" if any(where is None for _, where in said) else None


def interpret(obligation: dict, report: dict) -> dict:
    """Require exactly one top-level result naming the test and agreeing with the exit status.

    A test's own run is read from Node's TAP text. The run of a planted defect is read from what its runner says, and
    `passed` means that the defect was caught. A result says how many tests and cases there were and how many of them
    Node skipped (decision 0080). A test that fails ends where it throws, so its failure isn't a finished look at the
    file. The run of a planted defect has to show one failure or none, and either way it has shown it."""
    status = report.get("exit_status")
    if type(status) is not int:
        status = -1
    lines = printed_lines(report["captured_output"]["path"])
    config = obligation["config"]
    name, planted = config["test"], "defect" in config
    told: dict = {}
    if planted:
        # The runner speaks before it passes on anything a test printed, so its line is the first that looks like one.
        line = next((line for line in lines if line.startswith(SPEAKS)), "")
        told = told_of_run(line)
        count = told.get("results", 0)
        single = count == 1 and told.get("name") == name and not told.get("marked")
        ok = told.get("ok")
    else:
        line = ""
        tops = [result for text in lines if (result := TOP_LEVEL.fullmatch(text))]
        count = len(tops)
        single = count == 1 and tops[0].group(2) == name
        ok = single and tops[0].group(1) == "ok"

    ran = {what: told[what] for what in ("tests", "skipped") if type(told.get(what)) is int} if planted else counted(lines)

    def final(verdict: str, reason: str | None = None) -> dict:
        reach = {"finished": planted or verdict == "passed", "stated": ran}
        return {"final": {"verdict": verdict, **({"reason": reason} if reason else {"strength": STRENGTH, "reach": reach}),
                          "summary": {"exit_status": status, "top_level_results": count}}}

    def lacks_a_package() -> bool:
        """Whether Node found no package of some name. Then the run says nothing about the test, even if the test itself asked."""
        return any(NO_MODULE.search(text) for text in lines) and any(NO_PACKAGE.search(text) for text in lines)

    if (line, status) == (STALE, 3):
        return final("error", "stale-defect")
    if (line, status) == (CLEAN_FAILED, 4):
        return final("error", "package-not-found" if lacks_a_package() else "clean-copy-failed")
    if not planted and not (single and ok) and lacks_a_package():
        return final("error", "package-not-found")
    if name == config["file"] or not single:
        # No test of this name ran, another ran, the file did not load, or a result carries a directive such as
        # # SKIP or # TODO. A file that fails to load is reported under the file's name, not the test's.
        return final("error", "not-this-test")
    if ok and status == 0:
        return final("failed" if planted else "passed")  # a planted defect survived
    if not ok and status == 1:
        if not planted:
            return final("failed")
        reason = not_noticed(told["failures"])
        return final("error", reason) if reason else final("passed")
    return final("error", "result-and-exit-disagree")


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
        "tools": [{"name": "node", "constraint": ">=22"}, {"name": PACKAGES, "constraint": ">=0", "in_project": INSTALLED}],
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
