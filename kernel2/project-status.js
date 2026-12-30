'use strict';
// The `status` command: the status of a whole project from its project file, its
// providers and its ledgers (conformance/README.md, "How a project's status is
// judged"; decision 0034). It runs nothing.
//
// In:  one JSON object on standard input (the contract gives its fields).
// Out: {"judged", "report", "coverage", "policy_source", "ledger", "not_served",
//       "not_checkable", "not_checkable_why", "not_matched", "not_given", "trusted_base",
//       "policy_not_applied", "project_doubts", "project_status"},
//      or {"refused": REASON, "detail": TEXT}. Either way the command exits 0.
//
// The steps run in the contract's order; the first rule broken gives the reason and
// nothing after it is done. The report is what this kernel's own status rules, the
// code behind its `scenario` command, give as the last result for the scenario it
// judged. The providers are commands the site names; the kernel names no tool.

const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const strictJson = require('./strict-json');
const { plain } = require('./plain');
const { compareUnits, isSortedSet } = require('./canonical');
const { identityOf, canonicalText } = require('./identity');
const ledgerFormat = require('./ledger');
const processes = require('./processes');
const { Wire, isObject, MAX_DEPTH } = require('./wire');
const { validDeclaration, validPolicy } = require('./varying');
const { ISOLATION, KINDS, LINKS, CHECKING, ROLES } = require('./vocabulary');
const { isLevelByGate } = require('./assurance');
const hostRules = require('./host-rules');
const { unknownField } = require('./fields');
const { ECHO } = require('./session');
const { runScenario } = require('./scenario');
const versions = require('./versions');
const { floorFor, gradeAct } = require('./acts');

const PROTOCOL = '0.2';
const MAX_LINE_BYTES = 1048576;
const MAX_LOG_BYTES = 1048576;
const MOST_DEADLINE_MS = 86400000;
const SERVED = ['definition.index', 'obligation.enumerate', 'intent.index'];
const SHARED = 'obligation.enumerate'; // any number of bindings may check a file; all else that is served reads it for one binding (decision 0101)
const LEVELS = ['self', 'helper', 'apart', 'tested', 'cross-make', 'credentialed'];
const FLOOR_KINDS = ['confirm-baseline', 'match-check', 'grant-amendment', 'close-deferred', 'change-policy'];
const POLICY_FIELDS = ['floors', 'min_hard_gates', 'not_applied', 'required'];
// The step that names nothing, so that a project with an empty ledger has a report too.
const NOTHING = { do: { set_gate: { intent: '', criterion: '', to: 'hard' } } };

const DOUBTS = {
  policy: 'policy no status rule applies',
  children: 'a required intent has an undefined descendant',
  unchecked: 'obligations the provider could not make into checks',
  unknownScope: 'a scoped criterion declares no scope for this project',
  unresolvedScope: 'a scoped check pattern matches no obligation in this project',
  unmatched: 'a check pattern matches no obligation, though its criterion has a check',
  clock: "a deferred gate's clock has not started or cannot run",
  runs: 'runs that must agree are not complete',
  unread: 'a criterion declares what no status rule reads',
  notCompared: 'the policy was not compared with the reference it names',
  changeUncounted: 'the policy differs from its reference and no change of policy counts',
  amendments: 'an authored amendment has no native status judgement',
  torn: 'a ledger ends in an entry cut short',
  absent: 'a ledger the site names does not exist',
};

// A rule broken: the reason, and a detail for a person.
class Stop extends Error {
  constructor(reason, detail = '') {
    super(reason);
    this.reason = reason;
    this.detail = detail;
  }
}

function isString(value) {
  return typeof value === 'string';
}

function isStrings(value) {
  return Array.isArray(value) && value.every(isString);
}

function own(object, key) {
  return isObject(object) && Object.hasOwn(object, key) ? object[key] : undefined;
}

// Sets a key as an own data property, so a name such as `__proto__` is kept as data.
function put(object, key, value) {
  Object.defineProperty(object, key, { value, enumerable: true, writable: true, configurable: true });
  return object;
}

// Sorted as the canonical encoding sorts keys, by UTF-16 code units, each member once.
function sortedSet(items) {
  return [...new Set(items)].sort(compareUnits);
}

// A list of JSON values as a set: each distinct value, told apart by its canonical text,
// once, sorted by that text as the canonical encoding sorts keys (issue 249).
function canonicalSet(values) {
  const distinct = new Map(Object.values(values).map((value) => [canonicalText(value), value]));
  return [...distinct.keys()].sort(compareUnits).map((text) => distinct.get(text));
}

function sha256Hex(bytes) {
  return crypto.createHash('sha256').update(bytes).digest('hex');
}

// A path that is relative: not empty, not starting with `/`, no `\`, no `:` and no NUL,
// and no segment that is empty, `.` or `..`.
function isRelative(rel) {
  return isString(rel) && rel !== '' && !rel.startsWith('/') && !rel.includes('\\') && !rel.includes(':') && !rel.includes('\u0000')
    && rel.split('/').every((segment) => segment !== '' && segment !== '.' && segment !== '..');
}

function stepsOf(root, rel) {
  const steps = [];
  let at = root;
  for (const part of rel.split('/')) {
    at = path.join(at, part);
    steps.push(at);
  }
  return steps;
}

// How `rel` is reached from the root, looking at each step without following it:
// 'link' if a step is a symbolic link; 'missing' if a step is not there or cannot be
// looked at (a path such a step of which is not shown to be a regular file); otherwise
// 'file' or 'other' by what the last step is.
function reach(root, rel) {
  const steps = stepsOf(root, rel);
  for (let i = 0; i < steps.length; i += 1) {
    let status;
    try {
      status = fs.lstatSync(steps[i]);
    } catch (error) {
      return 'missing';
    }
    if (status.isSymbolicLink()) return 'link';
    if (i === steps.length - 1) return status.isFile() ? 'file' : 'other';
  }
  return 'other';
}

// The input (step 0): one JSON object, from its first byte to its last or followed by
// exactly one line feed, read as a check reads JSON. Null when it cannot be read.
function readInput(bytes) {
  let body = bytes;
  if (body.length > 0 && body[body.length - 1] === 0x0a) body = body.subarray(0, body.length - 1);
  if (body.length === 0 || body[0] !== 0x7b || body[body.length - 1] !== 0x7d) return null;
  let text;
  try {
    text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(body);
  } catch (error) {
    return null;
  }
  const read = strictJson.read(text, { maxDepth: MAX_DEPTH });
  if (read.refused !== undefined || !(read.value instanceof Map)) return null;
  return plain(read.value);
}

function isPolicyIdentity(value) {
  return isString(value) && value.length === 71 && /^sha256:[0-9a-f]{64}$/u.test(value);
}

// The fields that say which fact source an observation and a change of policy have to have.
const SOURCES_ASKED = ['deferred_observation_source', 'change_policy_source'];

// Step 1, the policy as the site hands it over: why it cannot be read, or null.
function policyProblem(policy) {
  if (!isObject(policy) || Object.keys(policy).filter((key) => !['varying', 'max_deferred_days', ...SOURCES_ASKED, 'authored_identity', 'non_vacuity', 'min_isolation', 'min_shown', 'reference'].includes(key)).sort().join(',') !== POLICY_FIELDS.join(',')) {
    return 'the policy must be an object holding exactly required, min_hard_gates, floors and not_applied';
  }
  if (Object.hasOwn(policy, 'max_deferred_days') && (!Number.isSafeInteger(policy.max_deferred_days) || policy.max_deferred_days < 1)) {
    return 'policy.max_deferred_days is not a positive whole number';
  }
  for (const field of SOURCES_ASKED) {
    if (Object.hasOwn(policy, field) && !['declared', 'attested', 'checked'].includes(policy[field])) {
      return `policy.${field} is not declared, attested or checked`;
    }
  }
  if (Object.hasOwn(policy, 'authored_identity') && !isPolicyIdentity(policy.authored_identity)) {
    return 'policy.authored_identity is not a SHA-256 identity';
  }
  if (Object.hasOwn(policy, 'varying') && !validPolicy(policy.varying)) return 'policy.varying has invalid sampling floors';
  if (Object.hasOwn(policy, 'non_vacuity') && typeof policy.non_vacuity !== 'boolean') return 'policy.non_vacuity is not true or false';
  if (Object.hasOwn(policy, 'min_isolation') && !ISOLATION.includes(policy.min_isolation)) return 'policy.min_isolation is not none, best-effort or enforced';
  if (Object.hasOwn(policy, 'min_shown') && !isLevelByGate(policy.min_shown)) return 'policy.min_shown maps hard, soft and deferred to levels of the scale';
  if (Object.hasOwn(policy, 'reference') && !isString(policy.reference)) return 'policy.reference is not a string';
  if (!isStrings(policy.required)) return 'policy.required is not a list of strings';
  if (!Number.isSafeInteger(policy.min_hard_gates) || policy.min_hard_gates < 0) return 'policy.min_hard_gates is not a whole number of at least 0';
  const floors = policy.floors;
  if (!isObject(floors) || !Object.entries(floors).every(([kind, level]) => FLOOR_KINDS.includes(kind) && LEVELS.includes(level))) {
    return 'policy.floors maps kinds of act to levels on the scale';
  }
  if (!isStrings(policy.not_applied) || !isSortedSet(policy.not_applied)) return 'policy.not_applied is not a sorted list of strings, each once';
  return null;
}

function siteHasShape(site) {
  if (!isObject(site)) return false;
  const platform = own(site, 'platform');
  const tools = own(site, 'tools');
  const providers = own(site, 'providers');
  const deadline = own(site, 'deadline_ms');
  return isString(own(site, 'writer')) && isString(own(site, 'runner'))
    && isObject(platform) && isString(own(platform, 'os')) && isString(own(platform, 'arch'))
    && Array.isArray(tools) && tools.every((tool) => ['name', 'version', 'digest'].every((field) => isString(own(tool, field))))
    && isObject(providers) && Object.values(providers).every((provider) => {
      const command = own(provider, 'command');
      // A command none of whose words holds a NUL, which no program's arguments can carry.
      return isStrings(command) && command.length > 0 && command.every((word) => !word.includes('\u0000')) && isStrings(own(provider, 'code'));
    })
    && Number.isSafeInteger(deadline) && deadline >= 1 && deadline <= MOST_DEADLINE_MS;
}

function isDirectory(root) {
  try {
    return fs.statSync(root).isDirectory();
  } catch (error) {
    return false;
  }
}

function comparePolicy(policy, reference) {
  const identity = identityOf(policy);
  const comparison = reference === null ? 'unavailable' : (identity === reference ? 'same' : 'differs');
  // Decision 0084: what an approval of this change has to name. Both policies are in it, so it says which one is replaced.
  const change = comparison === 'differs' ? { change_identity: identityOf({ policy: identity, replaces: reference }) } : {};
  return { judged_identity: identity, reference_identity: reference, comparison, ...change };
}

// Step 1. Returns the code digest of each provider, by name.
function checkInput(asked) {
  if (!isObject(asked)) throw new Stop('bad-input', 'the input is not one JSON object read strictly');
  const ledgers = own(asked, 'ledgers');
  const shaped = ['root', 'project', 'policy_source', 'owner_ledger'].every((field) => isString(own(asked, field)))
    && isStrings(ledgers) && isRelative(asked.project) && isRelative(asked.owner_ledger) && ledgers.every(isRelative)
    && siteHasShape(own(asked, 'site'));
  if (!shaped) throw new Stop('bad-input', 'the input does not have the shape the contract gives');
  // Every run has to name this platform and may hold no such field, so no check could be answered (decision 0103).
  const unread = unknownField('next.platform', asked.site.platform, 'site.platform');
  if (unread !== null) throw new Stop('bad-input', unread);
  if (Object.hasOwn(asked, 'as_of') && (!Number.isSafeInteger(asked.as_of) || asked.as_of < 0)) {
    throw new Stop('bad-input', 'as_of is not a whole UTC second');
  }
  const problem = policyProblem(own(asked, 'policy'));
  if (problem !== null) throw new Stop('bad-input', problem);
  if (Object.hasOwn(asked, 'reference_line') && !isString(asked.reference_line)) {
    throw new Stop('bad-input', 'reference_line is not a string');
  }
  const reference = own(asked, 'reference_policy_identity');
  if (Object.hasOwn(asked, 'reference_policy_identity') && reference !== null && !isPolicyIdentity(reference)) {
    throw new Stop('bad-input', 'reference_policy_identity needs a SHA-256 identity or null');
  }
  if (Object.hasOwn(asked, 'reference_policy')) { // decision 0074: the policy that identity names, in the form the judged one has
    const wrong = policyProblem(asked.reference_policy);
    if (wrong !== null) throw new Stop('bad-input', `the reference policy: ${wrong}`);
    if (reference !== identityOf(asked.reference_policy)) throw new Stop('bad-input', 'reference_policy is not the policy reference_policy_identity names');
  }
  const root = asked.root;
  if (!isDirectory(root)) throw new Stop('bad-input', 'root is not a directory');
  const providers = Object.entries(asked.site.providers).sort(([a], [b]) => compareUnits(a, b));
  for (const [name, provider] of providers) {
    if (new Set(provider.code).size !== provider.code.length) throw new Stop('bad-input', `${name}: a code path listed twice`);
    for (const rel of provider.code) {
      if (!isRelative(rel) || reach(root, rel) !== 'file') throw new Stop('bad-input', `${name}: code path ${JSON.stringify(rel)} is not a regular file under root reached without a link`);
    }
  }
  // Then every provider's code is read, before any provider is started.
  const digests = new Map();
  for (const [name, provider] of providers) {
    const files = {};
    for (const rel of provider.code) {
      try {
        put(files, rel, sha256Hex(fs.readFileSync(path.join(root, rel))));
      } catch (error) {
        throw new Stop('unreadable-file', `${rel}: ${error.code || error.message}`);
      }
    }
    digests.set(name, identityOf(files).slice('sha256:'.length, 'sha256:'.length + 16));
  }
  return digests;
}

// Step 2. The project file, in the subset of TOML the contract allows.

const HEADER = /^(?:\[(project|policy)\]|\[\[(binding|platform|tool)\]\])$/;
const STRING = '"[^"\\\\]*"';
const VALUE = new RegExp(`^(${STRING}|\\[ *(?:${STRING}(?: *, *${STRING})*)? *\\])( +#.*)? *$`, 's');
const KEY = /^([a-z_]+) = (.*)$/s;
const FORBIDDEN = /[\u0000-\u0009\u000b-\u001f\u007f-\u009f]/;
const STRINGS = /"[^"\\]*"/g;
// A pattern segment: any character but `[`, `]`, `\`, `*` and `:`; `*`; or a range of
// two printable ASCII characters other than `/`, `:`, `[`, `\` and `]`.
const RANGE_END = '[!-.0-9;-Z^-~]';
const PATTERN_SEGMENT = new RegExp(`^(?:[^\\[\\]\\\\*:]|\\*|\\[${RANGE_END}-${RANGE_END}\\])+$`, 'u');
// A whole segment that stands for any number of a path's segments; two stars stand next to each other nowhere else.
const ANY_SEGMENTS = '**';
const RANGE = /\[(.)-(.)\]/g;

function isPattern(pattern) {
  if (!isString(pattern) || pattern === '' || pattern.startsWith('/')) return false;
  return pattern.split('/').every((segment) => segment !== '.' && segment !== '..' && PATTERN_SEGMENT.test(segment)
    && (segment === ANY_SEGMENTS || !segment.includes(ANY_SEGMENTS))
    && [...segment.matchAll(RANGE)].every(([, low, high]) => low.codePointAt(0) <= high.codePointAt(0)));
}

function readProjectFile(raw) {
  let text;
  try {
    text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(raw);
  } catch (error) {
    throw new Stop('bad-project', 'not UTF-8');
  }
  if (text.startsWith('\ufeff')) throw new Stop('bad-project', 'a byte-order mark');
  const singles = new Set();
  const arrays = { binding: [], platform: [], tool: [] };
  let here = null;
  let project = null;
  text.split('\n').forEach((line, index) => {
    const number = index + 1;
    if (FORBIDDEN.test(line)) throw new Stop('bad-project', `line ${number}: a carriage return, tab or control character`);
    if (/^ *$/.test(line) || /^ *#/.test(line)) return;
    const header = HEADER.exec(line);
    if (header !== null) {
      if (header[1] !== undefined) {
        if (singles.has(header[1])) throw new Stop('bad-project', `line ${number}: [${header[1]}] is given twice`);
        singles.add(header[1]);
        here = new Map();
        if (header[1] === 'project') project = here;
      } else {
        here = new Map();
        arrays[header[2]].push(here);
      }
      return;
    }
    const pair = KEY.exec(line);
    const value = pair === null ? null : VALUE.exec(pair[2]);
    if (value === null) throw new Stop('bad-project', `line ${number}: not in the subset of TOML a kernel reads`);
    if (here === null || here.has(pair[1])) throw new Stop('bad-project', `line ${number}: a key before any header, or given twice`);
    const written = value[1];
    here.set(pair[1], written.startsWith('[') ? (written.match(STRINGS) || []).map((item) => item.slice(1, -1)) : written.slice(1, -1));
  });
  const bindings = arrays.binding.map((table) => ({
    name: table.get('name'), provider: table.get('provider'), capabilities: table.get('capabilities'), match: table.has('match') ? table.get('match') : [],
  }));
  for (const binding of bindings) {
    if (!isString(binding.name) || !isString(binding.provider) || !Array.isArray(binding.capabilities) || !Array.isArray(binding.match)) {
      throw new Stop('bad-project', 'a binding needs a name, a provider and a list of capabilities, and match is a list');
    }
    if (!binding.match.every(isPattern)) throw new Stop('bad-project', `binding ${binding.name}: a match pattern outside the pattern language`);
  }
  if (new Set(bindings.map((binding) => binding.name)).size !== bindings.length) throw new Stop('bad-project', 'two bindings have one name');
  const tools = arrays.tool.map((table) => ({ name: table.get('name'), constraint: table.get('constraint') }));
  if (!tools.every((tool) => isString(tool.name) && isString(tool.constraint))) throw new Stop('bad-project', 'a tool needs a name and a constraint, both text');
  // The project's name selects a scoped criterion's patterns (decision 0048).
  const name = project !== null && isString(project.get('name')) ? project.get('name') : null;
  return { bindings, tools, projectName: name };
}

function readProject(raw) {
  return readProjectFile(raw).bindings;
}

// Step 4. Files a binding claims.

// Every regular file under the root, by relative path, reached without a link at any
// step and with no segment `.git`. Entries are told apart by what the listing says.
function regularFiles(root) {
  const found = [];
  const todo = [''];
  while (todo.length > 0) {
    const rel = todo.pop();
    let entries;
    try {
      entries = fs.readdirSync(rel === '' ? root : path.join(root, rel), { withFileTypes: true });
    } catch (error) {
      throw new Stop('unreadable-file', `${rel || '.'}: ${error.code || error.message}`);
    }
    for (const entry of entries) {
      if (entry.name === '.git' || entry.isSymbolicLink()) continue;
      const child = rel === '' ? entry.name : `${rel}/${entry.name}`;
      if (entry.isDirectory()) todo.push(child);
      else if (entry.isFile()) found.push(child);
    }
  }
  return found;
}

// One segment of a pattern against one segment of a path: `*` is any run of
// characters, `[a-b]` one character from a to b, anything else itself.
function segmentMatches(pattern, name) {
  const tokens = [];
  const chars = [...pattern];
  for (let i = 0; i < chars.length; i += 1) {
    if (chars[i] === '*') tokens.push({ star: true });
    else if (chars[i] === '[') {
      tokens.push({ low: chars[i + 1].codePointAt(0), high: chars[i + 3].codePointAt(0) });
      i += 4;
    } else tokens.push({ code: chars[i].codePointAt(0) });
  }
  const codes = [...name].map((character) => character.codePointAt(0));
  // can[j]: the tokens so far match the first j characters.
  let can = codes.map(() => false).concat(false);
  can[0] = true;
  for (const token of tokens) {
    const next = can.map(() => false);
    if (token.star) {
      let reached = false;
      for (let j = 0; j < can.length; j += 1) {
        reached = reached || can[j];
        next[j] = reached;
      }
    } else {
      for (let j = 0; j < codes.length; j += 1) {
        if (!can[j]) continue;
        const code = codes[j];
        next[j + 1] = token.code !== undefined ? code === token.code : token.low <= code && code <= token.high;
      }
    }
    can = next;
  }
  return can[codes.length];
}

function pathMatches(pattern, rel) {
  const parts = rel.split('/');
  // can[j]: the pattern's segments so far match the first j segments of the path.
  let can = parts.map(() => false).concat(false);
  can[0] = true;
  for (const segment of pattern.split('/')) {
    if (segment === ANY_SEGMENTS) {
      const first = can.indexOf(true);
      can = can.map((_, j) => first !== -1 && j >= first);
    } else can = can.map((_, j) => j > 0 && can[j - 1] && segmentMatches(segment, parts[j - 1]));
  }
  return can[parts.length];
}

function claimedFiles(root, files, patterns) {
  return files.filter((rel) => patterns.some((pattern) => pathMatches(pattern, rel))).sort(compareUnits).map((rel) => {
    try {
      return { path: rel, identity: `sha256:${sha256Hex(fs.readFileSync(path.join(root, rel)))}` };
    } catch (error) {
      throw new Stop('unreadable-file', `${rel}: ${error.code || error.message}`);
    }
  });
}

// Steps 5 and 7: one session with a provider, one request, as in a check.

function answerProblem(message, id, capability) {
  if (message.id !== id) return 'wrong-id';
  if (message.type === 'error') return 'provider-error';
  if (message.type !== 'result' || !isObject(message.body)) return 'unexpected';
  if (message.capability !== capability) return 'wrong-capability';
  return null;
}

async function openHello(wire, deadline, subject) {
  const until = () => performance.now() + deadline;
  const helloSent = await wire.send({ type: 'hello', protocol: [PROTOCOL], limits: { max_line_bytes: MAX_LINE_BYTES, deadline_ms: deadline }, echo: ECHO }, until());
  if (helloSent !== null) throw new Stop(helloSent, subject);
  const opening = await wire.next(until());
  if (opening.reason !== undefined) throw new Stop(opening.reason, subject);
  if (opening.message.type !== 'manifest' || opening.message.echo !== ECHO) throw new Stop('bad-manifest', 'no manifest, or its echo differs');
  const manifest = own(opening.message, 'manifest');
  if (hostRules.manifestProblem(manifest) !== null) {
    const unknown = unknownField('manifest', manifest);
    throw new Stop('bad-manifest', unknown === null ? 'the manifest does not have its shape' : `${subject}: ${unknown}`);
  }
  if (!isString(own(manifest, 'name')) || !isString(own(manifest, 'version')) || own(manifest, 'protocol') !== PROTOCOL) {
    throw new Stop('bad-manifest', 'name and version must be strings, and protocol the one hello offered, 0.2');
  }
  return manifest;
}

async function converse(wire, binding, deadline, capability, body) {
  const until = () => performance.now() + deadline;
  const manifest = await openHello(wire, deadline, binding.provider);
  if (manifest.name !== binding.provider) {
    throw new Stop('provider-mismatch', `binding ${binding.name} names ${binding.provider}, the provider says ${manifest.name}`);
  }
  const requestSent = await wire.send({ type: 'request', id: '1', deadline_ms: deadline, capability, body }, until());
  if (requestSent !== null) throw new Stop(requestSent, capability);
  const answer = await wire.next(until());
  if (answer.reason !== undefined) throw new Stop(answer.reason, capability);
  const problem = answerProblem(answer.message, '1', capability);
  if (problem !== null) throw new Stop(problem, capability);
  return { manifest, body: answer.message.body };
}

// shutdown at the end of every session, a moment to exit, and every process ended.
// Answers how the teardown went (processes.endTree): it never throws for one that cannot
// be confirmed, and its caller says what that makes of its answer.
async function endSession(wire, child) {
  wire.post({ type: 'shutdown' });
  wire.close();
  await Promise.race([child.exited, processes.pause(1000)]);
  return processes.endTree(child);
}

// The refusal for a process not confirmed gone after an answer was read (decision 0051):
// a fault on the host's side, which a later status or run can try again.
function teardownStop(subject, ended) {
  return new Stop('teardown', `${subject}: its processes could not be confirmed gone (${ended && ended.why}: ${ended && ended.detail})`);
}

// One session, one request. The session ends here, after its answer or on any rule
// broken, unless `keep` is given and the answer was read: then `keep` is handed the
// open session, whose next request takes id 2, and whoever holds it ends it (the run
// command, for the checks of a binding that lists a capability to check with).
// With `record` (the run command's transcript), every message this wire writes to the
// provider, while its input is still open to take it, and every message read from it
// that decodes, is handed to `record(to, message)` as it happens: 'provider' or 'kernel'.
function recordOn(wire, record) {
  const writable = () => !wire.closed && wire.child.stdin.writable && !wire.child.stdin.destroyed;
  const copy = (message) => JSON.parse(JSON.stringify(message));
  const send = wire.send.bind(wire);
  const post = wire.post.bind(wire);
  const next = wire.next.bind(wire);
  wire.send = (message, until) => {
    const onWrite = writable() ? () => record('provider', copy(message)) : null;
    return send(message, until, onWrite);
  };
  wire.post = (message) => {
    if (writable()) record('provider', copy(message));
    return post(message);
  };
  wire.next = async (until) => {
    const got = await next(until);
    if (got.message !== undefined) record('kernel', copy(got.message));
    return got;
  };
}

// What the provider's manifest takes for granted in all its results is added to `granted`
// (decision 0093, rule 5).
async function ask(root, site, binding, capability, body, granted, keep = null, record = null) {
  const child = processes.start(site.providers[binding.provider].command, root);
  if (child.pid === undefined) {
    await child.exited;
    throw new Stop('provider-not-started', binding.provider);
  }
  const wire = new Wire(child, { maxLine: MAX_LINE_BYTES, maxLog: MAX_LOG_BYTES, strict: true });
  if (record !== null) recordOn(wire, record);
  let answer = null;
  let ended = { confirmed: true };
  try {
    const read = await converse(wire, binding, site.deadline_ms, capability, body);
    const unknown = unknownField(capability, read.body); // decision 0103
    if (unknown !== null) throw new Stop('bad-answer', `binding ${binding.name}: ${unknown}`);
    answer = read;
  } finally {
    if (keep === null || answer === null) ended = await endSession(wire, child);
    else keep({ binding, wire, child, manifest: answer.manifest, next_id: 2 });
  }
  // Reached only with an answer: a reason the session broke with is thrown above, and stands.
  if (!processes.confirmed(ended)) throw teardownStop(`binding ${binding.name}`, ended);
  granted.push({ binding: binding.name, provider: binding.provider, items: sortedSet(answer.manifest.trusted_base) });
  return answer;
}

function byName(a, b) {
  return compareUnits(a.name, b.name);
}

// Step 5 and 6. Obligations and their keys.

function isPlanted(item) {
  return Object.hasOwn(item, 'defect_of');
}

function obligationHasShape(item) {
  return isObject(item) && isString(own(item, 'name')) && item.name !== '' && KINDS.includes(own(item, 'kind'))
    && isStrings(own(item, 'specified_by')) && (!Object.hasOwn(item, 'targets') || isStrings(item.targets)) && isString(own(item, 'expect'))
    && isObject(own(item, 'config')) && (!isPlanted(item) || isString(item.defect_of));
}

// The two lists an obligation may leave out, as if its provider had written them (decision
// 0086): without `inputs` its check may read every file the request listed, and without
// `targets` it targets each of its inputs that has no other role (decision 0100).
function fillLists(item, every) {
  if (!Object.hasOwn(item, 'inputs')) item.inputs = every;
  if (!Object.hasOwn(item, 'targets')) {
    const named = new Set(hostRules.namedFiles(item));
    item.targets = isStrings(item.inputs) ? item.inputs.filter((rel) => !named.has(rel)) : []; // no list of paths is refused next
  }
}

// Decision 0092. The site's tools that a check of this binding is given, in the site's
// order: those the provider's manifest names, less each one that a constraint rules out,
// the provider's own or the project's. Every constraint that did so goes to `ruledOut`.
function toolsGiven(site, binding, manifest, declared, ruledOut) {
  return site.tools.filter((tool) => {
    const entries = manifest.tools.filter((entry) => entry.name === tool.name);
    // A tool that stands in the project has no version of its own (decision 0088).
    const limits = entries.filter((entry) => Object.hasOwn(entry, 'constraint') && !Object.hasOwn(entry, 'in_project'))
      .map((entry) => ({ constraint: entry.constraint, by: 'provider' }))
      .concat(declared.filter((entry) => entry.name === tool.name).map((entry) => ({ constraint: entry.constraint, by: 'project' })));
    const against = entries.length > 0 ? limits.filter((limit) => !versions.accepts(limit.constraint, tool.version)) : [];
    ruledOut.push(...against.map((limit) => ({ binding: binding.name, tool: tool.name, version: tool.version, ...limit })));
    return entries.length > 0 && against.length === 0;
  });
}

// `kept`, given only by the run command, is a list each session of a binding that lists a
// capability to check with is added to as soon as its answer is read, so that whoever holds
// the list can end it on any later refusal as well as at the end of the run.
async function obligationsOf(root, site, digests, { bindings, tools: declared }, claims, granted, kept = null, record = null) {
  const found = new Map();
  const listed = [];
  const refused = [];
  const ruledOut = [];
  const withoutCheck = []; // planted defects whose check their own binding rejects
  for (const binding of bindings.filter((b) => b.capabilities.includes('obligation.enumerate')).sort(byName)) {
    const files = claims.get(binding.name);
    const identities = new Map(files.map((file) => [file.path, file.identity]));
    const request = { binding: binding.name, definitions: [], files };
    let session = null;
    const keep = kept !== null && CHECKING.some((capability) => binding.capabilities.includes(capability)) ? (held) => {
      session = held;
      kept.push(held);
    } : null;
    const { manifest, body } = await ask(root, site, binding, 'obligation.enumerate', request, granted, keep, record);
    const items = own(body, 'obligations');
    const rejected = Object.hasOwn(body, 'rejected') ? body.rejected : [];
    if (!Array.isArray(items) || !Array.isArray(rejected) || !rejected.every((entry) => isString(own(entry, 'name')))
      || !items.every(obligationHasShape)) {
      throw new Stop('bad-answer', `binding ${binding.name}: the answer does not have the shape the contract gives`);
    }
    for (const item of items) { // decision 0100
      if (!hostRules.mappingFitsTheKind(item)) {
        throw new Stop('bad-answer', `binding ${binding.name}: ${item.name} is of the kind \`${item.kind}\`. An obligation names at least one file in \`mapping\` if it is a \`conformance\` check, and has no such field otherwise`);
      }
    }
    for (const item of items) { // decision 0102
      if (item.expect !== (isPlanted(item) ? 'violated' : 'holds')) {
        throw new Stop('bad-answer', `binding ${binding.name}: ${item.name} expects \`${item.expect}\`. It must be \`violated\` with a \`defect_of\`, and \`holds\` without one`);
      }
    }
    const every = files.map((file) => file.path);
    for (const item of items) fillLists(item, every);
    for (const item of items) {
      if (!isStrings(item.inputs) || !isSortedSet(item.inputs) || !item.inputs.every((rel) => identities.has(rel))) {
        throw new Stop('bad-inputs', `${item.name}: \`inputs\` is no sorted list of files that its binding claims, or holds one twice`);
      }
    }
    for (const item of items) { // decision 0100
      const fault = hostRules.faultOfLists(item);
      if (fault !== null) throw new Stop('bad-inputs', `${item.name}: ${fault}`);
    }
    for (const item of items) {
      const inputs = new Set(item.inputs);
      if (!hostRules.namedFiles(item).every((rel) => inputs.has(rel))) throw new Stop('unknown-file', item.name);
    }
    // Decision 0102: a planted defect is of another obligation of this answer. If the answer rejects that one, the defect shows nothing.
    const names = new Set(items.map((item) => item.name));
    const rejectedNames = new Set(rejected.map((entry) => entry.name));
    for (const item of items.filter((planted) => isPlanted(planted) && !names.has(planted.defect_of))) {
      if (!rejectedNames.has(item.defect_of)) {
        throw new Stop('unknown-obligation', `${item.name} is a planted defect of ${item.defect_of}, and binding ${binding.name} gives no such check`);
      }
      withoutCheck.push({ name: item.name, of: item.defect_of, by: binding.name });
    }
    const version = `${manifest.version}+${digests.get(binding.provider)}+${site.runner}`;
    const given = toolsGiven(site, binding, manifest, declared, ruledOut);
    // Decision 0086: a key holds one digest for each list of files, the identity of the sorted list.
    const contentsOf = (paths) => identityOf(sortedSet(paths.map((rel) => identities.get(rel))));
    const closureOf = (paths) => identityOf(sortedSet(paths.map((rel) => identityOf({ path: rel, identity: identities.get(rel) }))));
    let everyClosure = null; // worked out once, for all the obligations that may read every file
    for (const item of items) {
      if (found.has(item.name)) {
        const first = listed.find((o) => o.name === item.name).binding;
        throw new Stop('duplicate-obligation', `${item.name} is given ${first === binding.name ? 'twice by ' : `by ${first} and by `}${binding.name}`);
      }
      if (item.inputs === every && everyClosure === null) everyClosure = closureOf(every);
      // The key of a conformance check names each file in its role, so two files with the same text can't change places unseen (decision 0100, rule 5).
      const compares = item.kind === 'conformance';
      const roleOf = compares ? closureOf : contentsOf;
      found.set(item.name, {
        preimage: {
          // A planted defect's key also says whose check it must break (decision 0102).
          obligation: identityOf({ binding: binding.name, name: item.name, ...(isPlanted(item) ? { defect_of: item.defect_of } : {}) }),
          kind: item.kind,
          inputs: {
            specified_by: roleOf(item.specified_by),
            ...(compares ? { mapping: roleOf(item.mapping) } : {}),
            targets: roleOf(item.targets),
            closure: item.inputs === every ? everyClosure : closureOf(item.inputs),
            tools: given.map((tool) => ({ name: tool.name, digest: tool.digest })),
            config: identityOf(item.config),
            expect: item.expect,
          },
          provider: { name: manifest.name, version, protocol: manifest.protocol },
        },
        // Decision 0055 rule 4: a planted defect names the obligation it guards, and the
        // status rules read it from what is judged.
        ...(isPlanted(item) ? { defect_of: item.defect_of } : {}),
        // Decision 0100 rule 8: which code was compared with which specification, and through what. The key has only digests of these.
        ...(compares ? Object.fromEntries(ROLES.map((role) => [role, item[role]])) : {}),
      });
      listed.push({ binding: binding.name, name: item.name });
    }
    if (session !== null) {
      // What the checks on this session start from (step 11): the request as sent, the
      // obligations as enumerated, the provider as measured, the site's platform as given.
      // A check's inputs are F, its own obligation's `inputs` taken from request.files,
      // never every file the binding claims.
      Object.assign(session, {
        request,
        obligations: items,
        provider: { name: manifest.name, version, protocol: manifest.protocol },
        code: digests.get(binding.provider),
        tools: given.map((tool) => ({ name: tool.name, version: tool.version, digest: tool.digest })),
        platform: site.platform,
        deadline_ms: site.deadline_ms,
        checks_under: CHECKING.filter((capability) => binding.capabilities.includes(capability) && manifest.capabilities.some((entry) => entry.capability === capability)),
      });
    }
    // Decision 0082 rule 1: the provider's own words, unchanged. Nothing here reads them.
    for (const entry of rejected) {
      const why = { binding: binding.name, name: entry.name };
      for (const key of ['code', 'detail']) if (isString(own(entry, key))) why[key] = entry[key];
      refused.push(why);
    }
  }
  for (const { name, of, by } of withoutCheck) {
    const giver = listed.find((o) => o.name === of);
    if (giver) throw new Stop('unknown-obligation', `${name} is a planted defect of ${of}, which binding ${by} rejects and binding ${giver.binding} gives`);
  }
  const settled = new Set(); // From one planted defect to the next, the names must come to a check (decision 0102).
  for (const first of found.keys()) {
    const walk = new Set();
    let name = first;
    while (!settled.has(name) && found.has(name) && isPlanted(found.get(name))) {
      if (walk.has(name)) throw new Stop('unknown-obligation', `following \`defect_of\` from ${name} leads back to it, and never to a check`);
      walk.add(name);
      name = found.get(name).defect_of;
    }
    for (const passed of walk) settled.add(passed);
  }
  // Decision 0099: a planted defect is about the same thing as the check it is planted in. Nobody knows what one is about that its provider rejects.
  for (const [name, { preimage, defect_of: of }] of found) {
    const check = found.get(of);
    if (check !== undefined && check.preimage.kind !== preimage.kind) {
      throw new Stop('bad-answer', `${name} is of the kind \`${preimage.kind}\`, and ${of}, in which it is planted, is of the kind \`${check.preimage.kind}\``);
    }
  }
  listed.sort((a, b) => compareUnits(a.binding, b.binding) || compareUnits(a.name, b.name));
  return { found, listed, unchecked: sortedSet(refused.map((why) => why.name)), why: canonicalSet(refused), notGiven: canonicalSet(ruledOut) };
}

// Step 7. Intents.

function isPerson(value) {
  return isString(own(value, 'id'));
}

function varyingLinks(links) {
  const varying = new Map();
  for (const link of links) {
    if (!isString(own(link, 'binding')) || !isString(own(link, 'obligation'))) return null;
    if (!Object.hasOwn(link, 'varying')) continue;
    const { varying: plan, binding, obligation } = link;
    if (!validDeclaration(plan)) return null;
    const { runs, agree } = plan;
    const prior = varying.get(obligation);
    if (prior && (prior.binding !== binding || prior.runs !== runs || prior.agree !== agree)) return null;
    varying.set(obligation, { binding, runs, agree });
  }
  return Object.fromEntries(varying);
}

// Decision 0048: a scoped criterion maps project names to distinct patterns, and each of its links names the
// authored patterns it matched, all from those scopes. A criterion without scopes carries no link patterns.
// Decision 0082: only it may name the authored patterns that matched nothing; for a scoped one the links say it already.
function scopedLinksShaped(criterion) {
  const patterns = (items) => Array.isArray(items) && items.every((x) => isString(x) && x !== '') && new Set(items).size === items.length;
  const distinct = (items) => patterns(items) && items.length > 0;
  if (!Object.hasOwn(criterion, 'scopes')) {
    return (!Object.hasOwn(criterion, 'unmatched') || patterns(criterion.unmatched))
      && !criterion.links.some((link) => isObject(link) && Object.hasOwn(link, 'patterns'));
  }
  if (Object.hasOwn(criterion, 'unmatched')) return false;
  const scopes = criterion.scopes;
  if (!isObject(scopes) || Object.keys(scopes).length === 0) return false;
  const declared = new Set();
  for (const [name, authored] of Object.entries(scopes)) {
    if (name === '' || !distinct(authored)) return false;
    authored.forEach((pattern) => declared.add(pattern));
  }
  return criterion.links.every((link) => distinct(own(link, 'patterns')) && link.patterns.every((pattern) => declared.has(pattern)));
}

// The links that a criterion declares not applicable (decision 0099): at least one, each of them known and there once.
function isDeclaration(links) {
  return Array.isArray(links) && links.length > 0 && links.every((link) => LINKS.includes(link)) && new Set(links).size === links.length;
}

function intentHasShape(it) {
  return isObject(it) && isString(own(it, 'name')) && it.name !== '' && isString(own(it, 'text'))
    && isPerson(own(it, 'owner')) && (!Object.hasOwn(it, 'worker') || isPerson(it.worker))
    && Array.isArray(own(it, 'children')) && it.children.every((child) => isString(child) && child !== '')
    && Array.isArray(own(it, 'criteria')) && it.criteria.every((criterion) => isObject(criterion)
      && isString(own(criterion, 'id')) && criterion.id !== '' && isString(own(criterion, 'statement'))
      && isString(own(criterion, 'gate')) && Array.isArray(own(criterion, 'links'))
      && varyingLinks(criterion.links) !== null && scopedLinksShaped(criterion)
      && (!Object.hasOwn(criterion, 'not_applicable') || isDeclaration(criterion.not_applicable)));
}

function definitionHasShape(item) {
  const identity = own(item, 'identity');
  return isString(own(item, 'name')) && item.name !== '' && isString(identity) && identity.length === 71
    && /^sha256:[0-9a-f]{64}$/.test(identity) && ['file', 'module', 'definition'].includes(own(item, 'granularity'))
    && isStrings(own(item, 'depends_on')) && isStrings(own(item, 'files')) && item.files.length > 0;
}

async function definitionsOf(root, site, bindings, claims, granted, record) {
  const selected = bindings.filter((binding) => binding.capabilities.includes('definition.index')).sort(byName);
  if (selected.length === 0) return null;
  const indexed = [];
  for (const binding of selected) {
    const name = binding.name;
    const files = claims.get(name);
    const { body } = await ask(root, site, binding, 'definition.index', { binding: name, files }, granted, null, record);
    const definitions = own(body, 'definitions');
    const rejected = own(body, 'rejected');
    if (!Array.isArray(definitions) || !definitions.every(definitionHasShape) || !Array.isArray(rejected)
      || !rejected.every((item) => isString(own(item, 'path')) && item.path !== '')) {
      throw new Stop('bad-answer', `binding ${name}: malformed definition index`);
    }
    const names = new Set(definitions.map((item) => item.name));
    const claimedFiles = new Set(files.map((file) => file.path));
    const materialised = new Set(definitions.flatMap((item) => item.files));
    if (names.size !== definitions.length || [...materialised].some((file) => !claimedFiles.has(file))) {
      throw new Stop('bad-answer', `binding ${name}: duplicate definition or unclaimed file`);
    }
    if (rejected.length > 0 || materialised.size !== claimedFiles.size) {
      throw new Stop('definition-index-incomplete', `binding ${name}: some claimed files have no complete definition index`);
    }
    for (const definition of definitions.toSorted(byName)) {
      indexed.push({ binding: name, definition: definition.name, files: definition.files });
    }
  }
  return indexed;
}

function touchReport(definitions, touches) {
  const declarations = [...touches.keys()].sort().flatMap((intent) =>
    sortedSet(touches.get(intent)).map((reference) => ({ intent, reference })));
  const unresolved = new Set(declarations);
  const collisions = [];
  for (const definition of definitions) {
    const claimants = new Set();
    for (const declaration of declarations) {
      const { intent, reference } = declaration;
      const prefix = reference.endsWith('/') ? reference : `${reference}/`;
      if (reference === definition.definition || definition.files.some((file) => file === reference || file.startsWith(prefix))) {
        claimants.add(intent);
        unresolved.delete(declaration);
      }
    }
    if (claimants.size > 1) {
      collisions.push({ binding: definition.binding, definition: definition.definition, intents: [...claimants] });
    }
  }
  return { collisions, unresolved: [...unresolved] };
}

// A file its provider refused, for a person: the path, then the provider's own code and words, which nobody else knows.
function refusedFile(entry) {
  const said = [own(entry, 'code'), own(entry, 'detail')].filter((word) => isString(word) && word !== '');
  return said.length > 0 ? `${entry.path} (${said.join(': ')})` : entry.path;
}

async function intentsOf(root, site, bindings, listed, claims, granted, record, requireTouches, projectName = null) {
  const answers = [];
  const authored = [];
  for (const binding of bindings.filter((b) => b.capabilities.includes('intent.index')).sort(byName)) {
    const { body } = await ask(root, site, binding, 'intent.index', { binding: binding.name, files: claims.get(binding.name), obligations: listed }, granted, null, record);
    const items = own(body, 'intents');
    const rejected = Object.hasOwn(body, 'rejected') ? body.rejected : [];
    const amendments = Object.hasOwn(body, 'amendments') ? body.amendments : [];
    if (!Array.isArray(items) || !Array.isArray(amendments) || !Array.isArray(rejected) || !rejected.every((entry) => isString(own(entry, 'path')) && entry.path !== '')
      || !items.every((item) => intentHasShape(item) && (Object.hasOwn(item, 'touches')
        ? isStrings(item.touches) && item.touches.every((reference) => reference !== '') : !requireTouches))) {
      throw new Stop('bad-answer', `binding ${binding.name}: the answer does not have the shape the contract gives`);
    }
    if (rejected.length > 0) throw new Stop('intent-unreadable', rejected.map(refusedFile).join(', '));
    answers.push(...items);
    for (const amendment of amendments) authored.push(amendment);
  }
  for (const it of answers) {
    if (new Set(it.criteria.map((criterion) => criterion.id)).size !== it.criteria.length) throw new Stop('duplicate-criterion', it.name);
  }
  const known = new Set(listed.map((o) => JSON.stringify([o.binding, o.name])));
  for (const it of answers) {
    for (const criterion of it.criteria) {
      for (const link of criterion.links) {
        if (!known.has(JSON.stringify([link.binding, link.obligation]))) {
          throw new Stop('unknown-link', `${it.name} criterion ${criterion.id}: ${link.binding}/${link.obligation}`);
        }
      }
    }
  }
  const intents = new Map();
  let unknownScope = false;
  let unresolvedScope = false;
  let unmatched = false;
  const missing = []; // decision 0082 rule 2: the patterns that match no obligation of this project
  for (const it of answers) {
    if (intents.has(it.name)) throw new Stop('duplicate-intent', it.name);
    const criteria = {};
    for (const criterion of it.criteria) {
      // Decision 0048: only the judged project's scope earns credit, and every pattern in it must resolve.
      let links = criterion.links;
      let lost = own(criterion, 'unmatched') ?? [];
      if (lost.length > 0 && links.length > 0) unmatched = true;
      const scoped = Object.hasOwn(criterion, 'scopes');
      if (scoped) {
        const active = projectName !== null && Object.hasOwn(criterion.scopes, projectName) ? criterion.scopes[projectName] : null;
        if (active === null) {
          unknownScope = true;
          links = [];
        } else {
          lost = active.filter((pattern) => !criterion.links.some((link) => link.patterns.includes(pattern)));
          if (lost.length > 0) unresolvedScope = true;
          links = links.filter((link) => link.patterns.some((pattern) => active.includes(pattern)));
        }
      }
      for (const pattern of lost) missing.push({ intent: it.name, criterion: criterion.id, pattern });
      const item = { words: criterion.statement, gate: criterion.gate, checked_by: sortedSet(links.map((link) => link.obligation)) };
      for (const key of ['condition', 'limit_days']) {
        if (Object.hasOwn(criterion, key)) item[key] = criterion[key];
      }
      // Carried into the baseline the owner confirms, so a confirmation covers it and a change
      // to it voids the confirmation (issue 249).
      if (Object.hasOwn(criterion, 'not_applicable')) item.not_applicable = sortedSet(criterion.not_applicable);
      const varying = varyingLinks(links);
      if (Object.keys(varying).length > 0) item.varying = varying;
      if (scoped) {
        item.configuration = projectName ?? '';
        const scopes = {};
        for (const name of sortedSet(Object.keys(criterion.scopes))) put(scopes, name, sortedSet(criterion.scopes[name]));
        item.scopes = scopes;
      }
      put(criteria, criterion.id, item);
    }
    intents.set(it.name, {
      owner: it.owner.id, worker: Object.hasOwn(it, 'worker') ? it.worker.id : '', children: sortedSet(it.children), words: it.text, criteria,
    });
  }
  const parent = new Map();
  for (const [name, it] of intents) {
    for (const child of it.children) {
      if (parent.has(child)) throw new Stop('two-parents', child);
      parent.set(child, name);
    }
  }
  for (const name of intents.keys()) {
    const seen = new Set([name]);
    let here = name;
    while (parent.has(here)) {
      here = parent.get(here);
      if (seen.has(here)) throw new Stop('intent-cycle', name);
      seen.add(here);
    }
  }
  const touches = new Map(answers.map((item) => [item.name, item.touches ?? []]));
  return { intents, parent, touches, authored, unknownScope, unresolvedScope, unmatched, missing: canonicalSet(missing) };
}

// Step 8. Ledgers.

// 'present', 'absent' (nothing there, every step before it entered, no link to
// nothing), or 'unreadable' (a link to nothing at any step, a folder that cannot be
// entered, or any other error). Only a clean absence is read as no entries.
function ledgerState(root, rel) {
  for (const step of stepsOf(root, rel)) {
    try {
      fs.statSync(step);
    } catch (error) {
      if (error.code !== 'ENOENT') return 'unreadable';
      try {
        fs.lstatSync(step);
      } catch (inner) {
        return inner.code === 'ENOENT' ? 'absent' : 'unreadable';
      }
      return 'unreadable'; // a link to nothing
    }
  }
  return 'present';
}

function fileId(where) {
  try {
    const status = fs.statSync(where, { bigint: true });
    return `${status.dev}:${status.ino}`;
  } catch (error) {
    return null;
  }
}

function isRegular(where) {
  try {
    return fs.statSync(where).isFile();
  } catch (error) {
    return null;
  }
}

function readLedger(root, rel) {
  const state = ledgerState(root, rel);
  if (state === 'unreadable') throw new Stop('unreadable-file', `${rel}: a link to nothing or a folder that cannot be entered on the way`);
  if (state === 'absent') return { entries: [], torn: false, absent: true };
  const where = path.join(root, rel);
  const regular = isRegular(where);
  if (regular === null) throw new Stop('unreadable-file', rel);
  if (!regular) throw new Stop('corrupt-ledger', `${rel} is not a file`);
  let bytes;
  try {
    bytes = fs.readFileSync(where);
  } catch (error) {
    throw new Stop('unreadable-file', `${rel}: ${error.code || error.message}`);
  }
  const read = ledgerFormat.readLedger(bytes);
  if (read.refused !== undefined) throw new Stop('corrupt-ledger', `${rel}, line ${read.at}`);
  return { entries: read.entries, torn: read.torn, absent: false };
}

function ownerReachedWithoutLink(root, rel) {
  for (const step of stepsOf(root, rel)) {
    let status;
    try {
      status = fs.lstatSync(step);
    } catch (error) {
      return true; // cannot be looked at; reading it then finds it absent or unreadable
    }
    if (status.isSymbolicLink()) return false;
  }
  return true;
}

function entriesOf(root, ownerRel, ledgers) {
  if (!ownerReachedWithoutLink(root, ownerRel)) throw new Stop('owner-ledger-link', ownerRel);
  const ownerState = ledgerState(root, ownerRel);
  if (ownerState === 'unreadable') throw new Stop('unreadable-file', `${ownerRel}: a folder on its way cannot be entered`);
  if (ownerState === 'present' && isRegular(path.join(root, ownerRel)) !== true) throw new Stop('owner-ledger-link', ownerRel);
  const sources = ownerState === 'present' ? [{ rel: ownerRel, owner: true }] : [];
  const seen = ownerState === 'present' ? [fileId(path.join(root, ownerRel))] : [];
  // A file already read, the owner's ledger included, however its path is spelt, is not read again.
  for (const rel of ledgers) {
    const present = ledgerState(root, rel) === 'present';
    const id = present ? fileId(path.join(root, rel)) : null;
    if (present && id !== null && seen.includes(id)) continue;
    sources.push({ rel, owner: false });
    if (present && id !== null) seen.push(id);
  }
  let entries = [];
  let torn = false;
  const absent = [];
  for (const source of sources) {
    const read = readLedger(root, source.rel);
    if (read.absent && !source.owner) absent.push(source.rel);
    // Owner acts and delivery times come from the owner's ledger alone.
    entries = entries.concat(read.entries.filter((entry) => (['act', 'delivery'].includes(entry.kind)) === source.owner));
    torn = torn || read.torn;
  }
  return { entries, note: { entries: entries.length, torn }, absent };
}

// Step 11. Coverage: where each intent tree's hard gates sit.
function coverageOf(intents, parent, floor, report = null) {
  const parentOf = (name) => (parent.has(name) ? parent.get(name) : null);
  const rootOf = (name) => {
    let here = name;
    while (parentOf(here) !== null) here = parentOf(here);
    return here;
  };
  const reportedHard = (name) => (Object.hasOwn(report.intents, name) ? report.intents[name].gates.hard : 0);
  const ownHard = new Map();
  for (const [name, it] of intents) {
    const count = report === null
      ? Object.values(it.criteria).filter((criterion) => criterion.gate !== 'soft' && criterion.gate !== 'deferred').length
      : reportedHard(name) - it.children.reduce((sum, child) => sum + reportedHard(child), 0);
    ownHard.set(name, count);
  }
  const below = (name) => {
    const found = new Set();
    const todo = [name];
    while (todo.length > 0) {
      const here = todo.pop();
      if (found.has(here) || !intents.has(here)) continue;
      found.add(here);
      todo.push(...intents.get(here).children);
    }
    return found;
  };
  const subtreeHard = (name) => [...below(name)].reduce((sum, here) => sum + ownHard.get(here), 0);
  const out = {};
  for (const name of intents.keys()) {
    const root = rootOf(name);
    const subtree = subtreeHard(name);
    const tree = subtreeHard(root);
    put(out, name, {
      own_hard: ownHard.get(name), subtree_hard: subtree, root, tree_hard: tree, floor,
      floor_met_only_over_tree: name !== root && subtree < floor && tree >= floor,
    });
  }
  const thinnest = {};
  for (const name of [...intents.keys()].sort(compareUnits)) {
    const root = out[name].root;
    const best = Object.hasOwn(thinnest, root) ? thinnest[root] : null;
    if (best === null || out[name].own_hard < out[best].own_hard) put(thinnest, root, name);
  }
  return { intents: out, thinnest };
}

// What this kernel's `scenario` command answers for the scenario, as its last result:
// the scenario is written out and read back as that command reads its input.
function ownReport(judged) {
  const read = strictJson.read(JSON.stringify(judged));
  if (read.refused !== undefined) throw new Error(`the judged scenario cannot be read back: ${read.refused}`);
  const { results } = runScenario(plain(read.value), { finalOnly: true });
  return results[results.length - 1];
}

function objectOf(map) {
  const out = {};
  for (const [key, value] of map) put(out, key, value);
  return out;
}

// Steps 2 to 10, after step 1 has given the code digests: what was read, asked and
// judged, from which the status command makes its output and the run command its plan.
// `kept` as in obligationsOf: the status command gives none, and every session ends
// after its answer.
async function snapshotOf(asked, digests, kept = null, record = null) {
  const root = asked.root;
  const site = asked.site;
  // Step 2.
  const how = reach(root, asked.project);
  if (how !== 'file') throw new Stop('bad-project', 'the project file is not a regular file reached without a link');
  let raw;
  try {
    raw = fs.readFileSync(path.join(root, asked.project));
  } catch (error) {
    throw new Stop('unreadable-file', `${asked.project}: ${error.code || error.message}`);
  }
  const project = readProjectFile(raw);
  const { bindings, projectName } = project;
  // Step 3.
  const notServed = [];
  for (const binding of bindings) {
    for (const capability of sortedSet(binding.capabilities)) {
      if (!SERVED.includes(capability)) notServed.push({ binding: binding.name, capability });
    }
  }
  notServed.sort((a, b) => compareUnits(a.binding, b.binding) || compareUnits(a.capability, b.capability));
  const served = bindings.filter((binding) => binding.capabilities.some((capability) => SERVED.includes(capability)));
  for (const binding of served) {
    if (!Object.hasOwn(site.providers, binding.provider)) throw new Stop('no-provider', binding.provider);
  }
  // Step 4.
  const claims = new Map();
  if (served.length > 0) {
    const files = regularFiles(root);
    for (const binding of served) claims.set(binding.name, claimedFiles(root, files, binding.match));
  }
  for (const capability of SERVED.filter((c) => c !== SHARED)) {
    const owners = new Map();
    for (const binding of served.filter((b) => b.capabilities.includes(capability))) {
      for (const file of claims.get(binding.name)) {
        if (owners.has(file.path)) throw new Stop('overlapping-bindings', `${file.path} is claimed by ${owners.get(file.path)} and ${binding.name} for ${capability}`);
        owners.set(file.path, binding.name);
      }
    }
  }
  const granted = [];
  const definitions = await definitionsOf(root, site, bindings, claims, granted, record);
  // Steps 5 to 7.
  const obligations = await obligationsOf(root, site, digests, project, claims, granted, kept, record);
  const { intents, parent, touches, authored, unknownScope, unresolvedScope, unmatched, missing } = await intentsOf(
    root, site, bindings, obligations.listed, claims, granted, record, definitions !== null, projectName,
  );
  // Step 8.
  const read = entriesOf(root, asked.owner_ledger, asked.ledgers);
  // Step 9.
  const policy = {
    min_hard_gates: Math.max(asked.policy.min_hard_gates, 1),
    required: asked.policy.required,
    trusted_writers: [],
    floors: asked.policy.floors,
    attestors: {},
    makes: [],
    ...(Object.hasOwn(asked.policy, 'varying') ? { varying: asked.policy.varying } : {}),
    ...(Object.hasOwn(asked.policy, 'max_deferred_days') ? { max_deferred_days: asked.policy.max_deferred_days } : {}),
    ...(Object.hasOwn(asked.policy, 'deferred_observation_source')
      ? { deferred_observation_source: asked.policy.deferred_observation_source } : {}),
    ...(Object.hasOwn(asked.policy, 'non_vacuity') ? { non_vacuity: asked.policy.non_vacuity } : {}),
    ...(Object.hasOwn(asked.policy, 'min_isolation') ? { min_isolation: asked.policy.min_isolation } : {}),
    ...(Object.hasOwn(asked.policy, 'min_shown') ? { min_shown: asked.policy.min_shown } : {}),
  };
  // Step 10.
  const judged = {
    kind: 'status',
    name: 'this-project',
    self: { writer: site.writer, platform: `${site.platform.os}/${site.platform.arch}` },
    policy,
    obligations: objectOf(obligations.found),
    intents: objectOf(intents),
    ...(authored.length > 0 ? { amendments: authored } : {}),
    ...(Object.hasOwn(asked, 'as_of') ? { as_of: asked.as_of } : {}),
    steps: [...read.entries.map((entry) => ({ do: { append: { kind: entry.kind, body: entry.body } } })), NOTHING],
  };
  const report = ownReport(judged);
  const touchCollisions = definitions === null ? null : touchReport(definitions, touches);
  return {
    judged, report, policy, obligations, granted, intents, parent, unknownScope, unresolvedScope, unmatched, missing, read, notServed, touchCollisions,
  };
}

function requiredTreeHasUndefinedChild(required, intents) {
  const seen = new Set();
  const todo = required.filter((name) => intents.has(name));
  while (todo.length > 0) {
    const name = todo.pop();
    if (seen.has(name)) continue;
    seen.add(name);
    if (!intents.has(name)) return true;
    for (const child of intents.get(name).children) todo.push(child);
  }
  return false;
}

// The schedule states in which a deferred gate can neither close nor become overdue (decision 0055, rule 5).
// A `pending` gate, with a recorded delivery and time left, is not among them; an `overdue` one is judged by the
// status rules.
const CLOCK_STATES = new Set(['unrecorded', 'clock_missing', 'policy_blocked', 'invalid_schedule']);

function clockUnresolved(report) {
  return Object.values(report.intents ?? {}).some((intent) => Object.values(intent?.deferred_schedule ?? {})
    .some((schedule) => CLOCK_STATES.has(schedule?.state)));
}

// Whether a criterion declares what no status rule reads: a schedule although its gate isn't deferred, or links that don't
// apply. The rules read one such declaration: the first link alone, on a criterion that the report names because nobody
// looked at code for it (decision 0099 rule 8).
function declaresUnread(criterion, named) {
  const scheduled = Object.hasOwn(criterion, 'condition') || Object.hasOwn(criterion, 'limit_days');
  if (scheduled && criterion.gate !== 'deferred') return true;
  return Object.hasOwn(criterion, 'not_applicable') && !(named && criterion.not_applicable.every((link) => link === LINKS[0]));
}

function anyUnread(intents, report) {
  return [...intents].some(([id, { criteria }]) => Object.entries(criteria)
    .some(([name, criterion]) => declaresUnread(criterion, Object.hasOwn(report.intents[id].no_code_checked ?? {}, name))));
}

// The line a policy names as its reference when it leaves `reference` out (protocol/policy.schema.json).
const DEFAULT_REFERENCE = 'main';

// Decision 0055 rule 1: the policy was not compared, for real, with the reference on the line it names: the site
// read its reference from another line or names none, or the comparison is unavailable, whether the reference
// identity is null or not given at all.
function notCompared(asked, comparison) {
  const named = Object.hasOwn(asked.policy, 'reference') ? asked.policy.reference : DEFAULT_REFERENCE;
  return !Object.hasOwn(asked, 'reference_line') || asked.reference_line !== named
    || comparison === null || comparison.comparison === 'unavailable';
}

// Decision 0055 rule 2: the policy differs from its reference and the owner's ledger holds no agreed change-policy
// act whose target is the identity of the change, at or above the change-policy floor. The reference policy alone says
// what that floor is and how the act is graded, and without one no act counts (decision 0074). A later act that agrees
// to another change, or refuses this one, ends the approval at any level (decision 0084). Read only when rule 1 holds
// nothing back: one request gives at most one of the two.
function changeUncounted(asked, comparison, entries) {
  if (comparison === null || comparison.comparison !== 'differs') return false;
  const reference = own(asked, 'reference_policy');
  if (reference === undefined) return true;
  // A policy in this form names no attestor, so an act's facts are declared, and a floor that asks for better is not reached.
  if (Object.hasOwn(reference, 'change_policy_source') && reference.change_policy_source !== 'declared') return true;
  const floor = LEVELS.indexOf(floorFor(reference.floors, 'change-policy'));
  let approved = false;
  for (const { kind, body } of entries) {
    if (kind !== 'act' || !isObject(body) || body.kind !== 'change-policy') continue;
    const thisChange = body.target === comparison.change_identity;
    // An act that agrees to this change once more takes nothing back.
    if (body.result === 'agreed') approved = thisChange && (approved || LEVELS.indexOf(levelOf(body, reference)) >= floor);
    else if (body.result === 'refused' && thisChange) approved = false;
  }
  return !approved;
}

// An act's level as the status rules grade it; a record that cannot be understood earns nothing.
function levelOf(record, policy) {
  try {
    return gradeAct(record, policy).level;
  } catch (error) {
    return 'self';
  }
}

// The output, from a snapshot: doubts, coverage (step 11) and the status as stated.
function reportOf(asked, {
  judged, report, policy, obligations, granted, intents, parent, unknownScope, unresolvedScope, unmatched, missing, read, notServed, touchCollisions,
}) {
  const doubts = [];
  if (asked.policy.not_applied.length > 0) doubts.push(DOUBTS.policy);
  if (requiredTreeHasUndefinedChild(policy.required, intents)) doubts.push(DOUBTS.children);
  if (obligations.unchecked.length > 0) doubts.push(DOUBTS.unchecked);
  if (unknownScope) doubts.push(DOUBTS.unknownScope);
  if (unresolvedScope) doubts.push(DOUBTS.unresolvedScope);
  if (unmatched) doubts.push(DOUBTS.unmatched);
  if (clockUnresolved(report)) doubts.push(DOUBTS.clock);
  if (report.project.varying_unresolved === true) doubts.push(DOUBTS.runs);
  if (anyUnread(intents, report)) doubts.push(DOUBTS.unread);
  const comparison = Object.hasOwn(asked, 'reference_policy_identity')
    ? comparePolicy(asked.policy, asked.reference_policy_identity) : null;
  if (notCompared(asked, comparison)) doubts.push(DOUBTS.notCompared);
  else if (changeUncounted(asked, comparison, read.entries)) doubts.push(DOUBTS.changeUncounted);
  if (report.project.amendments_pending > 0) doubts.push(DOUBTS.amendments);
  if (read.note.torn) doubts.push(DOUBTS.torn);
  if (read.absent.length > 0) doubts.push(DOUBTS.absent);
  const status = report.project.status;
  return {
    judged,
    report,
    coverage: coverageOf(intents, parent, policy.min_hard_gates, report), // step 11
    policy_source: asked.policy_source,
    ...(comparison !== null && { policy_comparison: comparison }),
    ledger: read.note,
    not_served: notServed,
    not_checkable: obligations.unchecked,
    not_checkable_why: obligations.why,
    not_matched: missing,
    not_given: obligations.notGiven,
    trusted_base: canonicalSet(granted),
    policy_not_applied: asked.policy.not_applied,
    project_doubts: doubts,
    project_status: doubts.length > 0 && (status === 'passed' || status === 'nothing-required') ? 'unknown' : status,
    ...(touchCollisions != null && { touch_collisions: touchCollisions }),
  };
}

// The run command's step 14: the ledgers read again as at step 8, and what is judged and
// its report made again from them; nothing else asked again, no provider started.
function rereadOf(asked, snapshot) {
  const read = entriesOf(asked.root, asked.owner_ledger, asked.ledgers);
  const steps = read.entries.map((one) => ({ do: { append: { kind: one.kind, body: one.body } } }));
  steps.push(NOTHING);
  const judged = { ...snapshot.judged, steps };
  return { ...snapshot, judged, report: ownReport(judged), read };
}

async function judge(asked) {
  const digests = checkInput(asked); // step 1
  return reportOf(asked, await snapshotOf(asked, digests));
}

// The command: bytes of standard input to the one object it prints.
async function projectStatus(bytes) {
  try {
    return await judge(readInput(bytes));
  } catch (error) {
    if (error instanceof Stop) return { refused: error.reason, detail: error.detail };
    throw error;
  }
}

module.exports = {
  projectStatus, readInput, isRelative, isPattern, segmentMatches, pathMatches, readProject, fillLists, coverageOf, Stop,
  // Reused by the run command's checks of its own input (project-run.js).
  checkInput, isDirectory, fileId, stepsOf,
  // Reused by its plan: the same steps 2 to 10 and the same output.
  snapshotOf, reportOf, endSession, teardownStop, rereadOf, openHello, recordOn, canonicalSet, MAX_LINE_BYTES, MAX_LOG_BYTES,
};
