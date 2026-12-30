"""A provider that replays a model's steps on the code (decision 0100). It ties code to its specification.

It speaks the provider protocol on standard input and output and offers two capabilities: listing a project's replays as
obligations of the kind `conformance`, and checking one. It never runs the model checker and never runs the code itself. The page
docs/replaying-a-model.md in dodona's repository leads through an example, and decision 0106 gives the rules.

What it reads: each file `X.replay.json` of its binding describes one replay and is one check, named after the file:

    {"steps": "formal/Design.steps.json",         the steps of the model, written by steps_from_tlc.py
     "mapping": "conformance/checkout.mapping.js", the module that ties the model's words to the code's
     "compared": ["charges", "settled"],           the variables of the model that the code can show
     "not_compared": {"retry": "why not"},         every other variable, each with the reason
     "length": 7}                                  replay every way through the model of at most so many steps

In the place of `length` there may be `schedules`, a list of ways, each a list of the model's actions in their order. Then only
those are replayed, and the result is a sample. Several lists may share a mapping. If it has an action that this list lacks, the
description names it in `not_replayed`, again with the reason: {"Refund": "refund.replay.json replays it"}.

The mapping is a module that exports `start(state)`, which starts the code and gives back whatever stands for that run,
`actions`, an object with one function `(run, before, after)` for each action in the list or in `not_replayed`, and `seen(run)`,
which gives back an object with the compared variables as the code shows them now. It may export `stop(run)`, which is called at
the end of a way.
The states are objects of the model's variables. A set of the model is a `Set`, a sequence an array, a record an object, a
function a `Map` and a model value `Symbol.for(NAME)`. A number is a whole one and at most 9007199254740991 away from 0.
JavaScript takes a larger one for another number, so a list that holds one is refused. `seen` gives its values in these forms and in no
other: at a promise, an object of a class, or a field that a list of the fields lacks, the replay stops, because what it passed over
nobody would know. Two equal objects in a `Set` are two members, and no set of a model has the same member twice.

A replay calls `start` for each way, does the way's actions one after the other, and compares what the code shows at the start
and after each action with what the model says there. All ways run in one process, so `start` has to undo what a module keeps for
itself. The code passes if there is no difference, and only if every planned way was replayed to its end. What the code does when
nobody asks it to, and what it does on ways that the model doesn't have, no replay shows. Nor does it judge whether the model
asks for the right thing.

Planted defects: beside `X.replay.json` there may be `X.replay.defects.json`, a JSON array of entries `{name, file, find, replace}`.
Each is a further obligation that expects `violated`. Its run replays an unchanged copy first, which must agree with the model,
then a copy in which the one occurrence of `find` in `file` is replaced. The defect is noticed if the code then differs from the
model. If it stops the replay in another way, nobody has noticed it.

    python providers/replay/provider.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import steps_from_tlc  # noqa: E402  it writes the list of steps, and says whether something is one

NAME, VERSION, PROTOCOL = "dodona.replay", "0.1.0", "0.2"
KIND, CAPABILITY, CLASS = "conformance", "conformance.check", "trace-replay"
WALL_MS = 120_000
OUTPUT_BYTES = 8_388_608
TEXT_BYTES = 1_048_576  # what the runner passes on of what the code printed
MOST_WAYS = 10_000
DESCRIPTION = re.compile(r"(.+)\.replay\.json")
FIELDS, EITHER, DEFECT = {"steps", "mapping", "compared", "not_compared"}, ({"length"}, {"schedules"}), {"name", "file", "find", "replace"}
SPEAKS = "dodona-replay: "
# What the runner says came of a replay. Only the two judge the code, and only with the numbers that say how far the replay went.
JUDGES = ("same", "different")
OUTCOMES = (*JUDGES, "action-not-in-the-model", "action-not-mapped", "another-step-of-the-model", "mapping-does-not-load", "mapping-shows-other-variables",
            "replay-cut-short", "replay-stopped", "stale-defect")
STATED = ("ways", "steps", "model_steps", "model_steps_replayed", "left_out", "ways_cut_off")
MAX_LINE_BYTES: int | None = None

# Runs the mapping and the code, in a process of its own: what it reports is only what the code showed, one line for each way, and
# the comparison is made where no code of the project runs. Its arguments are the mapping, the plan and the file it reports to.
DRIVE = """async (argv) => {
  const fs = require('fs'), url = require('url'), nl = String.fromCharCode(10);
  const plan = JSON.parse(fs.readFileSync(argv[1], 'utf8')), tell = (what) => fs.appendFileSync(argv[2], JSON.stringify(what) + nl);
  const each = (record, make) => Object.fromEntries(Object.entries(record).map(([key, one]) => [key, make(one)]));
  const live = (v) => {
    if (v === null || typeof v !== 'object') return v;
    if ('set' in v) return new Set(v.set.map(live));
    if ('sequence' in v) return v.sequence.map(live);
    if ('record' in v) return each(v.record, live);
    if ('function' in v) return new Map(v.function.map((pair) => pair.map(live)));
    return Symbol.for(v.model_value);
  };
  const said = (v) => {
    if (typeof v === 'string' || typeof v === 'boolean' || Number.isSafeInteger(v)) return v;
    if (typeof v === 'symbol' && Symbol.keyFor(v) !== undefined) return {model_value: Symbol.keyFor(v)};
    const made = typeof v === 'object' && v !== null ? Object.getPrototypeOf(v) : undefined, own = made === undefined ? 0 : Reflect.ownKeys(v).length;
    if (made === Array.prototype && own === v.length + 1) return {sequence: Array.from(v, said)};
    if (made === Set.prototype && own === 0) return {set: Array.from(v, said)};
    if (made === Map.prototype && own === 0) return {function: Array.from(v, (pair) => pair.map(said))};
    if ((made === Object.prototype || made === null) && own === Object.keys(v).length) return {record: each(v, said)};
    throw new Error('the mapping shows a value that no model has: ' + (made ? made.constructor.name : String(v)));
  };
  const state = (n) => live({record: Object.fromEntries(plan.variables.map((name, at) => [name, plan.states[n][at]]))});
  let at = {};
  try {
    const found = await import(url.pathToFileURL(argv[0]).href), mapping = found.default === undefined ? found : found.default;
    tell({actions: Object.keys(mapping.actions).sort()});
    for (const [n, way] of plan.ways.entries()) {
      at = {way: n, step: 0};
      const run = await mapping.start(state(way.first)), seen = [said(await mapping.seen(run))];
      for (const step of way.steps) {
        at.step += 1;
        const [before, action, after] = plan.next[step];
        await mapping.actions[action](run, state(before), state(after));
        seen.push(said(await mapping.seen(run)));
      }
      if (mapping.stop !== undefined) await mapping.stop(run);
      tell({seen});
    }
    tell({ended: true});
  } catch (err) {
    tell({threw: String(err && err.stack ? err.stack : err).slice(0, 2000), way: at.way, step: at.step});
  }
  process.exit(0);
}"""

# The runner, passed to `node --eval`. Its arguments: the description, the place of a planted defect in its list or the word `none`,
# then every file of the binding. It prints one line that starts with SPEAKS and holds what came of each replay, then what the code
# printed, and exits with 0. It exits with 2 if it can't get that far. On Windows a folder can't be removed while a program that the
# code left behind still works in it, so the runner tries again for ten seconds and then ends with an error. It does that by itself,
# because Node 22 and Node 24.0 give up at the first try there, whatever `maxRetries` says. A pipe that doesn't wait for its reader
# takes only a part of a long text at once, or nothing for a moment, so the runner writes on until all of it is out. Like the host
# asks of an argument, the runner is one line of printable ASCII without / \ ~ @ $ % or two dots.
RUNNER = " ".join(("""
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
const nl = String.fromCharCode(10), [description, place] = process.argv.slice(1), files = process.argv.slice(3), dirs = [];
const read = (file) => JSON.parse(fs.readFileSync(file, 'utf8'));
const told = read(description), model = read(told.steps), on = new Map();
model.next.forEach(([from], n) => on.set(from, (on.get(from) || []).concat([n])));
const following = (state) => on.get(state) || [];
const ways = [];
let cut = 0;
const walk = (first, steps, state) => {
  const open = following(state), stop = steps.length === told.length;
  if (stop && open.length > 0) cut += 1;
  if (stop || open.length === 0) ways.push({first, steps});
  else open.forEach((n) => walk(first, steps.concat([n]), model.next[n][2]));
};
const chosen = (first, actions) => actions.reduce((begun, action) => begun.flatMap(({steps, state}) =>
  following(state).filter((n) => model.next[n][1] === action).map((n) => ({steps: steps.concat([n]), state: model.next[n][2]}))), [{steps: [], state: first}]);
model.first.forEach((first) => {
  if (told.schedules === undefined) walk(first, [], first);
  else told.schedules.forEach((actions) => chosen(first, actions).forEach(({steps}) => ways.push({first, steps})));
});
const canon = (v) => {
  if (v === null || typeof v !== 'object') return JSON.stringify(v);
  if ('set' in v) return 'set ' + JSON.stringify(v.set.map(canon).sort());
  if ('model_value' in v) return 'model value ' + v.model_value;
  const pairs = 'sequence' in v ? v.sequence.map((one, n) => [n + 1, one]) : 'record' in v ? Object.entries(v.record) : v.function;
  return 'function ' + JSON.stringify(pairs.map((pair) => JSON.stringify(pair.map(canon))).sort());
};
const stage = (name, defect) => {
  const dir = path.join(dirs[0], name), work = path.join(dir, 'work');
  fs.mkdirSync(path.join(dir, 'tmp'), {recursive: true});
  for (const file of files) {
    fs.mkdirSync(path.dirname(path.join(work, file)), {recursive: true});
    fs.copyFileSync(file, path.join(work, file));
  }
  if (defect) {
    const text = fs.readFileSync(path.join(work, defect.file)), find = Buffer.from(defect.find, 'utf8'), at = text.indexOf(find);
    if (at < 0 || text.indexOf(find, at + 1) >= 0) return null;
    fs.writeFileSync(path.join(work, defect.file), Buffer.concat([text.subarray(0, at), Buffer.from(defect.replace, 'utf8'), text.subarray(at + find.length)]));
  }
  return dir;
};
const word = (v) => {
  if (v === null || typeof v !== 'object') return typeof v === 'boolean' ? String(v).toUpperCase() : JSON.stringify(v);
  if ('model_value' in v) return v.model_value;
  if ('set' in v) return '{' + v.set.map(word).join(', ') + '}';
  if ('sequence' in v) return '<<' + v.sequence.map(word).join(', ') + '>>';
  if ('record' in v) return '[' + Object.entries(v.record).map(([key, one]) => key + ' |-> ' + word(one)).join(', ') + ']';
  return '(' + v.function.map(([from, to]) => word(from) + ' :> ' + word(to)).join(', ') + ')';
};
const sentence = (one) => {
  if (one.outcome === 'same') return 'no difference (ways: ' + one.ways + ', steps: ' + one.steps + ')';
  if (one.variables === undefined) return one.outcome + ['action', 'step', 'threw'].filter((key) => one[key] !== undefined).map((key) => ', ' + key + ' ' + one[key]).join('');
  return (one.after === 0 ? 'at the start' : 'after step ' + one.after + ' of ' + one.way.length + ', ' + one.way[one.after - 1]) +
    one.variables.map((it) => ', the model says ' + it.variable + ' = ' + it.model + ' and the code shows ' + it.code).join('') +
    (one.outcome === 'different' ? '' : ', which is what the model says after another step of this name') + '. The way: ' + one.way.join(', ');
};
const printed = [];
const replay = (name, defect) => {
  const dir = stage(name, defect);
  if (dir === null) return {outcome: 'stale-defect'};
  const plan = path.join(dir, 'plan'), report = path.join(dir, 'report'), tmp = path.join(dir, 'tmp');
  fs.writeFileSync(plan, JSON.stringify({variables: model.variables, states: model.states, next: model.next, ways}));
  const done = cp.spawnSync(process.execPath, ['--eval', '(' + drive + ')(process.argv.slice(1))', '--', path.join(dir, 'work', told.mapping), plan, report],
    {cwd: path.join(dir, 'work'), env: Object.assign({}, process.env, {TMPDIR: tmp, TEMP: tmp, TMP: tmp}), maxBuffer: """ + str(OUTPUT_BYTES) + """});
  printed.push(done.stdout, done.stderr);
  const lines = fs.existsSync(report) ? fs.readFileSync(report, 'utf8').split(nl).slice(0, -1).map((line) => JSON.parse(line)) : [];
  return !done.error && done.status === 0 ? judge(lines) : {outcome: 'replay-cut-short'};
};
const judge = (lines) => {
  const names = new Set(model.next.map((step) => step[1]).concat(Object.keys(told.not_replayed || {}))), counts = {ways: ways.length, steps: ways.reduce((sum, way) => sum + way.steps.length, 0),
    model_steps: model.next.length, model_steps_replayed: new Set(ways.flatMap((way) => way.steps)).size, left_out: model.left_out, ways_cut_off: cut};
  const threw = lines.find((line) => line.threw !== undefined);
  if (lines.length === 0 || (threw && threw.way === undefined)) return {outcome: 'mapping-does-not-load', threw: threw && threw.threw};
  const {actions} = lines[0], unknown = actions.find((name) => !names.has(name)), missing = Array.from(names).find((name) => !actions.includes(name));
  if (missing !== undefined) return {outcome: 'action-not-mapped', action: missing};
  if (unknown !== undefined) return {outcome: 'action-not-in-the-model', action: unknown};
  if (threw) return {outcome: 'replay-stopped', threw: threw.threw, step: threw.step, way: ways[threw.way].steps.map((n) => model.next[n][1])};
  const shown = lines.filter((line) => line.seen !== undefined).map((line) => line.seen);
  if (shown.length !== ways.length || lines[lines.length - 1].ended !== true || shown.some((seen, n) => seen.length !== ways[n].steps.length + 1)) return {outcome: 'replay-cut-short', ways: shown.length};
  const places = told.compared.map((name) => [name, model.variables.indexOf(name)]);
  const differs = (seen, state) => places.filter(([name, at]) => canon(seen.record[name]) !== canon(model.states[state][at]));
  let first = null;
  for (const [n, seen] of shown.entries()) {
    const states = [ways[n].first].concat(ways[n].steps.map((step) => model.next[step][2]));
    if (seen.some((one) => JSON.stringify(Object.keys(one.record || {}).sort()) !== JSON.stringify(told.compared.concat([]).sort()))) return {outcome: 'mapping-shows-other-variables'};
    const at = seen.findIndex((one, k) => differs(one, states[k]).length > 0);
    if (at >= 0 && (first === null || at < first.at)) first = {n, at, states, seen};
  }
  if (first === null) return Object.assign({outcome: 'same'}, counts);
  const {n, at, states, seen} = first, actionsOf = ways[n].steps.map((step) => model.next[step][1]);
  const other = at > 0 && following(states[at - 1]).some((step) => model.next[step][1] === actionsOf[at - 1] && differs(seen[at], model.next[step][2]).length === 0);
  const cutText = (value) => word(value).slice(0, 2000);
  return Object.assign({outcome: other ? 'another-step-of-the-model' : 'different', after: at, way: actionsOf, variables: differs(seen[at], states[at]).map(([name, place]) =>
    ({variable: name, model: cutText(model.states[states[at]][place]), code: cutText(seen[at].record[name])})),
    differs_after: seen.map((one, k) => k).filter((k) => differs(seen[k], states[k]).length > 0)}, counts);
};
const drive = """ + DRIVE + """;
const wait = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
const write = (to, bytes) => {
  for (let at = 0; at < bytes.length;) {
    try {
      at += fs.writeSync(to, bytes, at, bytes.length - at);
    } catch (err) {
      if (err.code !== 'EAGAIN') throw err;
      wait(10);
    }
  }
};
const remove = (dir) => {
  const end = performance.now() + 10000;
  for (;;) {
    let why = new Error('the folder ' + dir + ' is still there');
    try {
      fs.rmSync(dir, {recursive: true, force: true});
      if (fs.lstatSync(dir, {throwIfNoEntry: false}) === undefined) return;
    } catch (err) { why = err; }
    if (performance.now() > end) throw why;
    wait(100);
  }
};
let status = 2;
try {
  dirs.push(fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-replay-')));
  const came = {sampled: told.schedules !== undefined, clean: replay('clean', null)};
  if (place !== 'none' && came.clean.outcome === 'same') came.planted = replay('planted', read(description.slice(0, -5) + '.defects.json')[Number(place)]);
  write(1, Buffer.from('""" + SPEAKS + """' + JSON.stringify(came) + nl));
  ['clean', 'planted'].filter((name) => came[name]).forEach((name) => write(1, Buffer.from('the ' + name + ' copy: ' + sentence(came[name]) + nl)));
  printed.forEach((text) => { if (text) write(2, text.subarray(0, """ + str(TEXT_BYTES) + """)); });
  status = 0;
} finally {
  dirs.forEach(remove);
  process.exitCode = status;
}
""").split())
assert RUNNER.isascii() and RUNNER.isprintable() and not re.search(r"[/\\~@$%]|\.\.", RUNNER), "the host refuses an argument like this"


class Unusable(Exception):
    """A description or the list it names can't be read as one. `code` is the reason that the project is told."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


def accept_hello(hello) -> bool:
    """Take the session terms from hello: True when a manifest may be sent."""
    global MAX_LINE_BYTES
    if not isinstance(hello, dict) or hello.get("type") != "hello":
        return False
    offered, limits = hello.get("protocol"), hello.get("limits")
    limit = limits.get("max_line_bytes") if isinstance(limits, dict) else None
    if not isinstance(offered, list) or PROTOCOL not in offered or type(limit) is not int or limit < 1:
        return False
    MAX_LINE_BYTES = limit
    return True


def send(message: dict) -> None:
    line = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if MAX_LINE_BYTES is not None and len(line) > MAX_LINE_BYTES:  # an answer that doesn't fit becomes a short error under the same id
        ident = message.get("id")
        if not isinstance(ident, str) or not ident:
            raise SystemExit(0)
        line = json.dumps({"type": "error", "id": ident, "code": "internal", "detail": "the answer exceeds max_line_bytes"}).encode("utf-8")
        if len(line) > MAX_LINE_BYTES:
            raise SystemExit(0)
    sys.stdout.buffer.write(line + b"\n")
    sys.stdout.buffer.flush()


def read():
    line = sys.stdin.buffer.readline()
    return json.loads(line.decode("utf-8")) if line else None


def by_name(paths) -> list[str]:
    return sorted(set(paths), key=lambda path: path.encode("utf-16-be"))


def strict_json(path: str, code: str):
    """The JSON in a file. One that repeats a key is refused, because a later reader might take the other one of the two."""
    def pairs(items):
        if len({key for key, _ in items}) != len(items):
            raise ValueError("a key is repeated")
        return dict(items)
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"), object_pairs_hook=pairs)
    except (OSError, ValueError) as err:
        raise Unusable(code, f"{path}: {err}") from err


def texts(value) -> bool:
    return isinstance(value, list) and all(isinstance(one, str) and one for one in value)


def reasons(value) -> bool:
    return isinstance(value, dict) and all(isinstance(why, str) and why.strip() for why in value.values())


def description_in(path: str, files: list[str]) -> dict:
    told = strict_json(path, "replay-malformed")
    if not isinstance(told, dict) or not FIELDS <= set(told) or set(told) - FIELDS - {"not_replayed"} not in EITHER:  # one of the two, and nothing else
        raise Unusable("replay-malformed", "a replay has the fields steps, mapping, compared, not_compared and one of length and schedules")
    if not isinstance(told["steps"], str) or not isinstance(told["mapping"], str):
        raise Unusable("replay-malformed", "steps and mapping are paths")
    if not texts(told["compared"]) or not told["compared"] or not reasons(told["not_compared"]):
        raise Unusable("replay-malformed", "compared names at least one variable, and not_compared gives a reason for each of the others")
    if not reasons(told.get("not_replayed", {})):
        raise Unusable("replay-malformed", "not_replayed gives a reason for each action that it names")
    if type(told.get("length", 1)) is not int or told.get("length", 1) < 1:
        raise Unusable("replay-malformed", "length is a whole number above 0")
    if "schedules" in told and not (isinstance(told["schedules"], list) and told["schedules"] and all(texts(way) and way for way in told["schedules"])):
        raise Unusable("replay-malformed", "schedules holds at least one way, and each way at least one action")
    if lacking := [named for named in (told["steps"], told["mapping"]) if named not in files]:
        raise Unusable("replay-file-outside", f"{lacking[0]} is not among the binding's files")
    return told


def steps_in(path: str) -> dict:
    model = strict_json(path, "steps-malformed")
    if not steps_from_tlc.is_a_list(model):
        raise Unusable("steps-malformed", f"{path} is no list that steps_from_tlc.py writes")
    return model


def defects_beside(path: str, code: list[str], files: list[str]) -> tuple[list[tuple[int, dict]], list[dict]]:
    """The well-formed planted defects of a replay, each with its place in the list, and what was refused."""
    sidecar = path.removesuffix(".json") + ".defects.json"
    if sidecar not in files:
        return [], []
    try:
        entries = strict_json(sidecar, "defects-malformed")
        names = [entry["name"] for entry in entries if isinstance(entry, dict) and "name" in entry] if isinstance(entries, list) else None
        if names is None or len({json.dumps(name) for name in names}) != len(names):
            raise Unusable("defects-malformed", "the list is one JSON array, and no name in it is repeated")
    except Unusable as err:
        return [], [{"name": sidecar, "code": err.code, "detail": err.detail}]
    listed, rejected = [], []
    for place, entry in enumerate(entries):
        if not isinstance(entry, dict) or set(entry) != DEFECT or not all(isinstance(value, str) for value in entry.values()) or not entry["name"] or not entry["find"] or ":" in entry["name"]:
            rejected.append({"name": f"{sidecar}:{place + 1}", "code": "defect-malformed", "detail": "an entry has exactly the texts name, file, find and replace, and only replace may be empty"})
        elif entry["file"] not in code:
            rejected.append({"name": f"{sidecar}:{place + 1}", "code": "defect-outside-the-code", "detail": "a defect is planted in the code, not in the specification or the mapping"})
        else:
            listed.append((place, entry))
    return listed, rejected


def enumerate_obligations(body: dict) -> dict:
    files = by_name(file["path"] for file in body["files"])
    replays, rejected, roles = [], [], {path for path in files if path.endswith(".replay.defects.json")}
    rejected.extend({"name": path, "code": "defects-without-a-replay", "detail": f"there is no {of} among the binding's files"}
                    for path in files if path in roles and (of := path.removesuffix(".defects.json") + ".json") not in files)
    for path in files:
        if not DESCRIPTION.fullmatch(path):
            continue
        roles.add(path)
        try:
            told = description_in(path, files)
            roles.update({told["steps"], told["mapping"]})
            model = steps_in(told["steps"])
            made_from = [file["path"] for file in model["made_from"]]
            roles.update(made_from)
            if lacking := [named for named in made_from if named not in files]:
                raise Unusable("replay-file-outside", f"{told['steps']} was made from {lacking[0]}, which is not among the binding's files")
            if sorted([*told["compared"], *told["not_compared"]]) != sorted(model["variables"]):
                raise Unusable("variables-not-told", f"compared and not_compared together name each variable of the model once: {', '.join(model['variables'])}")
            if both := [action for _, action, _ in model["next"] if action in told.get("not_replayed", {})]:
                raise Unusable("action-is-replayed", f"not_replayed names {both[0]}, and {told['steps']} has steps of that name")
        except Unusable as err:
            rejected.append({"name": path, "code": err.code, "detail": err.detail})
        else:
            replays.append((path, by_name([*made_from, told["steps"]]), by_name([path, told["mapping"]])))
    code, obligations = [path for path in files if path not in roles], []
    for path, specified_by, mapping in replays:
        if not code:
            rejected.append({"name": path, "code": "no-code", "detail": "every file of the binding belongs to a specification or a mapping, and none is left to be the code"})
            continue
        own = {"name": path, "kind": KIND, "specified_by": specified_by, "mapping": mapping, "targets": code, "expect": "holds", "config": {"replay": path}}
        planted, refused = defects_beside(path, code, files)
        obligations.append(own)
        rejected.extend(refused)
        obligations.extend({**own, "name": f"{path}::defect:{entry['name']}", "expect": "violated", "defect_of": path, "config": {"replay": path, "defect": entry}} for _, entry in planted)
    return {"obligations": obligations, "rejected": rejected}


def ways_through(model: dict, told: dict) -> int:
    """How many ways a replay has to go, counted without going them."""
    on: dict[int, list] = {}
    for start, action, end in model["next"]:
        on.setdefault(start, []).append((action, end))
    if "schedules" in told:
        count = 0
        for way in told["schedules"]:
            at = dict.fromkeys(model["first"], 1)
            for wanted in way:
                then: dict[int, int] = {}
                for state, ways in at.items():
                    for action, end in on.get(state, []):
                        if action == wanted:
                            then[end] = then.get(end, 0) + ways
                at = then
            if not at:
                raise Unusable("no-such-way", " then ".join(way))
            count += sum(at.values())
        return count
    ended, at = 0, dict.fromkeys(model["first"], 1)
    for _ in range(told["length"]):
        then = {}
        for state, ways in at.items():
            if state not in on:
                ended += ways
            for _, end in on.get(state, []):
                then[end] = then.get(end, 0) + ways
        at = then
        if ended + sum(at.values()) > MOST_WAYS:
            break
    return ended + sum(at.values())


def cannot_check(reason: str, detail: str = "") -> dict:
    """No run would help. The check is asked again once its files or its tools are others."""
    return {"final": {"verdict": "unsupported", "reason": reason, **({"summary": {"detail": detail}} if detail else {})}}


def describe_run(body: dict) -> dict:
    config, files = body["obligation"]["config"], [file["path"] for file in body["inputs"]]
    if "node" not in [tool["name"] for tool in body["tools"]]:
        return cannot_check("tool-not-given")
    try:
        told = description_in(config["replay"], files)
        model = steps_in(told["steps"])
        identity = {file["path"]: file["identity"] for file in body["inputs"]}
        if others := [file["path"] for file in model["made_from"] if identity.get(file["path"]) != file["identity"]]:
            return cannot_check("steps-of-another-model", f"{others[0]} has changed since {told['steps']} was made from it")
        if ways_through(model, told) > MOST_WAYS:
            return cannot_check("too-many-ways", f"a replay goes at most {MOST_WAYS} ways; give a smaller length")
        place = "none"
        if "defect" in config:
            entries = strict_json(config["replay"].removesuffix(".json") + ".defects.json", "defects-malformed")
            place, = [str(at) for at, entry in enumerate(entries) if entry == config["defect"]]
    except Unusable as err:
        return cannot_check(err.code, err.detail)
    return {"next": {"program": {"tool": "node", "path": "bin/node"}, "args": ["--eval", RUNNER, "--", config["replay"], place, *files],
                     "inputs": body["inputs"], "outputs": [], "limits": {"wall_ms": WALL_MS, "output_bytes": OUTPUT_BYTES}, "platform": body["platform"],
                     "tools": [{"name": tool["name"], "digest": tool["digest"]} for tool in body["tools"] if tool["name"] == "node"]}}


def came_of_it(report: dict) -> dict:
    """What the runner says came of the replays, or nothing if it didn't get that far. It speaks before it passes on what the code printed."""
    if report.get("exit_status") != 0:
        return {}
    for line in pathlib.Path(report["captured_output"]["path"]).read_bytes().decode("utf-8", errors="replace").split("\n"):
        if line.startswith(SPEAKS):
            try:
                came = json.loads(line.removeprefix(SPEAKS))
            except ValueError:
                return {}
            return came if isinstance(came, dict) and isinstance(came.get("sampled"), bool) else {}
    return {}


def replayed(came: dict, copy: str) -> dict:
    """What came of the replay on one copy. Agreement and difference without every number are those of a replay that was cut short."""
    one = came.get(copy)
    known = isinstance(one, dict) and one.get("outcome") in OUTCOMES
    if known and one["outcome"] in JUDGES:
        known = all(type(one.get(name)) is int and one[name] >= 0 for name in STATED) and one["ways"] > 0
    return one if known else {"outcome": "replay-cut-short"}


def interpret(obligation: dict, report: dict) -> dict:
    """The verdict on a finished run. Only a replay that went every planned way to its end says that the code agrees or differs, and a defect
    is noticed only in a copy of code that agrees without it."""
    came, planted = came_of_it(report), "defect" in obligation["config"]
    judged = replayed(came, "clean")
    if planted and judged["outcome"] in JUDGES:
        judged = replayed(came, "planted") if judged["outcome"] == "same" else {"outcome": "clean-copy-differs"}
    verdict = {"same": "failed" if planted else "passed", "different": "passed" if planted else "failed"}.get(judged["outcome"], "error")
    stated = {name: judged[name] for name in STATED if name in judged}
    found = {name: judged[name] for name in ("after", "way", "variables", "differs_after", "threw", "step", "action") if name in judged}
    return {"final": {"verdict": verdict, "summary": {"outcome": judged["outcome"], **({"found": found} if found else {})},
                      **({"reason": judged["outcome"]} if verdict == "error" else
                         {"strength": {"class": CLASS, "rank": "sampled" if came["sampled"] else "bounded"}, "reach": {"finished": True, "stated": stated}})}}


def main() -> int:
    hello = read()
    if not hello:
        return 1
    if not accept_hello(hello):
        return 0  # no version in common, or no line limit stated: exit without answering
    send({"type": "manifest", "echo": hello.get("echo", ""), "manifest": {
        "protocol": PROTOCOL, "name": NAME, "version": VERSION,
        "capabilities": [{"capability": "obligation.enumerate", "determinism": "deterministic"},
                         {"capability": CAPABILITY, "determinism": "deterministic", "strength": {"class": CLASS, "rank": "bounded"}}],
        "tools": [{"name": "node", "constraint": ">=22"}],
        "trusted_base": ["the list of a model's steps is what the model checker gave for the files that the list names",
                         "the model asks for what the project's goals ask for",
                         "the mapping calls the code as each action of the model says, and shows what the code holds",
                         "the Node runtime runs the code and the comparison correctly"]}})
    started: dict[str, dict] = {}
    while True:
        message = read()
        if message is None or message.get("type") == "shutdown":
            return 0
        body, capability = message.get("body", {}), message.get("capability")
        try:
            if capability == "obligation.enumerate":
                answer = enumerate_obligations(body)
            elif capability == CAPABILITY and body.get("op") == "start":
                started[message["id"]] = body["obligation"]
                answer = describe_run(body)
            elif capability == CAPABILITY and body.get("op") == "run.result":
                answer = interpret(started[body["check"]], body["report"])
            else:
                send({"type": "error", "id": message.get("id"), "code": "unsupported", "detail": "not something this provider does"})
                continue
        except (KeyError, OSError, ValueError, Unusable) as err:
            send({"type": "error", "id": message.get("id"), "code": "invalid-request", "detail": f"{type(err).__name__}: {err}"})
            continue
        send({"type": "result", "id": message["id"], "capability": capability, "body": answer})


if __name__ == "__main__":
    sys.exit(main())
