'use strict';
// The `run` command (conformance/README.md, "How a project's run is judged").
//
// The run command takes the status command's input with `ledger`, `executor` and,
// where wanted, `transcript`. These are checked first, before the status command's own
// checks of step 1 (those that need `root` only when it is a folder), and so before any
// provider's code is read or any provider started. Every rule broken here is `bad-input`.

const fs = require('node:fs');
const path = require('node:path');
const unicode = require('./unicode');
const { isObject } = require('./wire');
const { compareUnits } = require('./canonical');
const { identityOf } = require('./identity');
const rules = require('./host-rules');
const { isReason, isolationRank, weakestIsolation, CHECKED_UNDER } = require('./vocabulary');
const {
  answerProblem, shapeProblem, runKey, isRegularFile, fileIdentity, reportEnding, openOutputReader, readReport, firstLineReader,
} = require('./check');
const processes = require('./processes');
const crypto = require('node:crypto');
const ledgerFile = require('./ledger-file');
const { executeResumable, preparationOf } = require('./resumable-executor');

// How long the executor is waited for (step 12): the longest `wall_ms` of the batch
// plus a minute, at least the site floor and at most a day.
const EXECUTOR_MARGIN_MS = 60000;
const EXECUTOR_MOST_MS = 24 * 60 * 60 * 1000;
const {
  readInput, isRelative, checkInput, isDirectory, fileId, stepsOf, snapshotOf, endSession, teardownStop, reportOf, rereadOf, canonicalSet, Stop,
} = require('./project-status');

// The statuses that are a current result: reused, nothing sent for them.
const CURRENT = ['passed', 'failed', 'conflict'];
// A reason that says the session itself broke: every check on it is in doubt, and the
// whole run is refused with it (step 11). Any other reason refuses one check.
// `teardown` is listed deliberately, with another meaning (decision 0051): the host could
// not confirm a kept session's processes gone when it ended them, a fault on the host's
// side that can be tried again, not a fault of the provider. It refuses the run all the
// same, before anything is recorded (step 13).
const SESSION_BROKE = ['deadline', 'closed', 'framing', 'too-long', 'encoding', 'malformed', 'not-an-integer', 'duplicate-key',
  'too-deep', 'wrong-id', 'wrong-capability', 'unexpected', 'provider-error', 'teardown'];
// What a checked obligation can end as, in the order `counts` gives them.
const OUTCOMES = ['passed', 'failed', 'error', 'unavailable', 'unsupported', 'refused'];

function isString(value) {
  return typeof value === 'string';
}

function own(object, key) {
  return isObject(object) && Object.hasOwn(object, key) ? object[key] : undefined;
}

function refuse(detail) {
  throw new Stop('bad-input', detail);
}

// A path as a disk that ignores case and Unicode normalization compares names: NFC of
// the case-folded NFC. (unicode.caselessKey is NFD-based, for the path check's
// collisions, and is not this rule.)
function diskName(text) {
  return unicode.fromCodePoints(unicode.nfc(unicode.fold(unicode.nfc(unicode.toCodePoints(text)))));
}

// True when a segment of a relative path ends in an ASCII dot or space: a name some
// disks store without that ending, so that it would write over another path's file.
function endsInDotOrSpace(rel) {
  return rel.split('/').some((segment) => segment.endsWith('.') || segment.endsWith(' '));
}

// True unless a step of the path, looked at without following it, is a symbolic link.
// A step that is not there, or cannot be looked at, ends the walk: what lies beyond it is
// no link, and reading or appending then finds it absent or unreadable, as the status
// command reads the owner's ledger.
function reachedWithoutLink(root, rel) {
  for (const step of stepsOf(root, rel)) {
    let status;
    try {
      status = fs.lstatSync(step);
    } catch (error) {
      return true;
    }
    if (status.isSymbolicLink()) return false;
  }
  return true;
}

// Why the transcript cannot be written as a new file in a folder that is there, reached
// without a link, or null. Every folder on its way must be shown to be a folder, and the
// transcript itself must be shown not to be there: a link to nothing is there.
function transcriptPlaceProblem(root, rel) {
  const steps = stepsOf(root, rel);
  for (const step of steps.slice(0, -1)) {
    let status;
    try {
      status = fs.lstatSync(step);
    } catch (error) {
      return `is not in a folder that is there (${error.code || error.message})`;
    }
    if (status.isSymbolicLink()) return 'is reached through a link';
    if (!status.isDirectory()) return 'is not in a folder';
  }
  try {
    fs.lstatSync(steps[steps.length - 1]);
  } catch (error) {
    return error.code === 'ENOENT' ? null : `cannot be shown not to be there (${error.code || error.message})`;
  }
  return 'is already there: a transcript is written only as a new file';
}

// The run command's own fields, checked before the status command's step 1.
function checkRunInput(asked) {
  if (!isObject(asked)) refuse('the input is not one JSON object read strictly');
  const ledgers = own(asked, 'ledgers');
  const ledger = own(asked, 'ledger');
  const ownerRel = own(asked, 'owner_ledger');
  if (!Array.isArray(ledgers) || !ledgers.every(isString)) refuse('ledgers is not a list of strings');
  if (!isRelative(ledger)) refuse('ledger is not a relative path');
  // Membership is by the path as given: what this run records is what the next run reads.
  if (!ledgers.includes(ledger)) refuse('ledger is not one of ledgers');
  // An entry holds no time, so the ledger read last counts as the latest, and what this run says has to be in it (decision 0080).
  if (ledgers.indexOf(ledger) !== ledgers.length - 1) refuse('ledger must stand once in ledgers, at the end: the last one read says what happened last');
  if (!isRelative(ownerRel)) refuse('owner_ledger is not a relative path');
  // The ledger written and the owner's it must not be: each spelt as no disk would alter it.
  if (endsInDotOrSpace(ledger) || endsInDotOrSpace(ownerRel)) refuse('ledger or owner_ledger has a segment ending in a dot or a space');
  if (diskName(ledger) === diskName(ownerRel)) refuse("ledger names the owner's ledger, as a disk that ignores case and normalization compares names");
  const executor = own(asked, 'executor');
  // A command none of whose words holds a NUL, which no program's arguments can carry.
  if (!Array.isArray(executor) || executor.length === 0 || !executor.every((word) => isString(word) && !word.includes('\u0000'))) {
    refuse('executor is not a non-empty list of strings without NUL');
  }
  for (const field of ['output_reader', 'ledger_writer']) {
    const command = own(asked, field);
    if (command !== undefined && (!Array.isArray(command) || command.length === 0
      || !command.every((word) => isString(word) && !word.includes('\u0000')))) {
      refuse(`${field} is not a non-empty list of strings without NUL`);
    }
  }
  if (Object.hasOwn(asked, 'batch_wait_floor_ms')) {
    const floor = asked.batch_wait_floor_ms;
    if (!Number.isSafeInteger(floor) || floor < 1 || floor > EXECUTOR_MOST_MS) {
      refuse('batch_wait_floor_ms must be an integer from 1 to 86400000');
    }
  }
  if (Object.hasOwn(asked, 'submission_executor')
      && (!isString(asked.submission_executor) || !/^sha256:[0-9a-f]{64}(?![\s\S])/.test(asked.submission_executor))) {
    refuse('submission_executor must be a SHA-256 identity');
  }
  if (Object.hasOwn(asked, 'executor_transport')
      && (asked.executor_transport !== 'session' || !Object.hasOwn(asked, 'submission_executor'))) {
    refuse('executor_transport must be session and requires submission_executor');
  }
  if (asked.executor_transport === 'session' && asked.ledger_writer === undefined) {
    refuse('executor_transport session requires ledger_writer');
  }
  if (Object.hasOwn(asked, 'check_retries')) {
    if (!Number.isSafeInteger(asked.check_retries) || asked.check_retries < 0 || asked.check_retries > 8) {
      refuse('check_retries must be an integer from 0 to 8');
    }
  }
  const given = Object.hasOwn(asked, 'transcript');
  const transcript = asked.transcript;
  if (given) {
    if (!isRelative(transcript)) refuse('transcript is not a relative path');
    // The transcript, and every path it is compared with, spelt as no disk would alter it.
    const project = own(asked, 'project');
    const spelt = [transcript, ...ledgers.filter(isRelative), ...(isRelative(project) ? [project] : [])];
    if (spelt.some(endsInDotOrSpace)) refuse('with a transcript, the transcript, a ledger or the project file has a segment ending in a dot or a space');
    // No ledger, no ledger's lock (the owner's included), not the project file.
    const taken = [...ledgers, ownerRel].flatMap((rel) => [rel, `${rel}.lock`]);
    if (isString(project)) taken.push(project);
    const name = diskName(transcript);
    const clash = taken.find((rel) => diskName(rel) === name);
    if (clash !== undefined) refuse(`transcript names ${JSON.stringify(clash)}, as a disk that ignores case and normalization compares names`);
  }
  // What needs the disk, only once root is a folder: otherwise the status command's own
  // step 1 refuses it, and no path is ever resolved against the working folder.
  const root = own(asked, 'root');
  if (!isString(root) || !isDirectory(root)) return;
  if (!reachedWithoutLink(root, ledger)) refuse('ledger is reached through a link');
  const ledgerId = fileId(path.join(root, ledger));
  if (ledgerId !== null && ledgerId === fileId(path.join(root, ownerRel))) {
    refuse("ledger is the owner's ledger, as the operating system identifies files");
  }
  if (given) {
    const problem = transcriptPlaceProblem(root, transcript);
    if (problem !== null) refuse(`transcript ${problem}`);
  }
}

// Step 1 of the run command: its own fields, then the status command's step 1. Returns
// what that gives, the code digest of each provider by name; throws a Stop otherwise.
function preflight(asked) {
  checkRunInput(asked);
  return checkInput(asked);
}

// Step 10, the plan, from what the status command's steps 2 to 10 judged: the status
// rules' own report says which obligation has a current result. Each obligation the
// providers listed is either reused (passed, failed or conflict) or to be checked
// (unknown without a current unsupported reason, or passed below the policy's isolation minimum: decision 0094, rule 6),
// taken sorted by binding and then name. A name both listed and rejected is checked as listed; a rejected name not
// listed is never checked, and only counted.
function plannedSamples(report) {
  const planned = new Map();
  for (const id of Object.keys(report.intents ?? {}).sort(compareUnits)) {
    const criteria = report.intents[id].varying_samples ?? {};
    for (const criterion of Object.keys(criteria).sort(compareUnits)) {
      for (const [name, sample] of Object.entries(criteria[criterion])) {
        if (sample.verdict !== 'pending' || typeof sample.target !== 'string' || planned.has(name)) continue;
        let slot = 1;
        for (const done of sample.completed) {
          if (done !== slot) break;
          slot += 1;
        }
        planned.set(name, { target: sample.target, slot });
      }
    }
  }
  return planned;
}

function planOf(snapshot) {
  const listed = [...snapshot.obligations.listed].sort((a, b) => compareUnits(a.binding, b.binding) || compareUnits(a.name, b.name));
  const check = [];
  const reused = [];
  let knownUnsupported = 0;
  const samples = plannedSamples(snapshot.report);
  const minimum = isolationRank(own(snapshot.judged.policy, 'min_isolation'));
  for (const { binding, name } of listed) {
    const entry = own(snapshot.report.obligations, name);
    const status = own(entry, 'status');
    // The report names every obligation judged, as its own entry. One it lacks (such as a
    // name the report's object could not hold as its own key) is a fault here, never a
    // reason to check or to reuse.
    if (!CURRENT.includes(status) && status !== 'unknown') {
      throw new Error(`the status report gives no status of its own for the listed obligation ${JSON.stringify(name)}`);
    }
    const below = status === 'passed' && isolationRank(own(entry, 'isolation')) < minimum;
    if (below || (samples.has(name) && own(entry, 'reason') !== 'unsupported')) check.push({ binding, name });
    else if (CURRENT.includes(status)) reused.push({ binding, name, status });
    else if (own(entry, 'reason') === 'unsupported') knownUnsupported += 1;
    else check.push({ binding, name });
  }
  return { obligations: listed.length, check, reused, known_unsupported: knownUnsupported, not_checkable: snapshot.obligations.unchecked,
    ...(samples.size ? { samples } : {}) };
}

// `counts`, once each planned check has its outcome, in the order the checks were taken.
// With nothing to check, `countsOf(plan, [])` is the whole of it.
// Each outcome is read by its position, so a hole in the list (which `every` and `filter`
// would pass over) is a missing outcome, never one counted as nothing.
function countsOf(plan, outcomes) {
  const checked = plan.check.length;
  const given = Array.isArray(outcomes) && outcomes.length === checked
    && plan.check.every((_, at) => Object.hasOwn(outcomes, at) && OUTCOMES.includes(outcomes[at]));
  if (!given) throw new Error('every planned check needs exactly one outcome');
  const counts = { obligations: plan.obligations, reused: plan.reused.length, known_unsupported: plan.known_unsupported, checked };
  for (const outcome of OUTCOMES) counts[outcome] = 0;
  for (let at = 0; at < checked; at += 1) counts[outcomes[at]] += 1;
  counts.not_checkable = plan.not_checkable.length;
  return counts;
}

// `not_answered` (decision 0082 rule 3): each check of this run without a verdict, under the outcome `counts` has for
// it. A check that was refused, or that its run or the report of it ended, gives the host's reason. One that its
// provider's own final ended gives that final's words, `said`, under a name of its own, so that nothing a provider says
// can stand as the host's. An outcome the host changed after the final, because a file had changed, is not what the
// provider spoke of.
function notAnswered(ends, outcomes) {
  const entries = [];
  for (const [at, end] of ends.entries()) {
    const ended = outcomes[at];
    if (ended === 'passed' || ended === 'failed') continue;
    const entry = { binding: end.binding, name: end.name, ended };
    if (ended === end.outcome) {
      if (end.said !== undefined) entry.provider_reason = end.said;
      else if (end.reason !== undefined) entry.reason = end.reason;
    }
    entries.push(entry);
  }
  return canonicalSet(entries);
}

// Steps 1 to 10. The providers are asked as the status command asks them, except that
// the session of every binding that lists a capability to check with stays open after its answer
// (step 5 of the run), whether or not anything of it is planned: `sessions`, in the
// order the bindings were asked, each with what its checks start from. Whoever is given
// them ends them with closeSessions; a refusal before that ends them here.
async function planRun(asked, record = null) {
  const digests = preflight(asked);
  const sessions = [];
  try {
    const snapshot = await snapshotOf(asked, digests, sessions, record);
    return { digests, snapshot, plan: planOf(snapshot), sessions };
  } catch (error) {
    throw await afterClosing(error, sessions);
  }
}

// Ends every kept session: shutdown, a moment to exit, every process ended. The list is
// emptied first, so no session is ended twice, and each is then ended in turn, in the
// order the bindings were asked, whether or not one before it could be. Anything that
// throws while ending one is thrown afterwards, together, as one AggregateError naming
// each binding and process. Otherwise a session whose teardown cannot be confirmed
// (decision 0051; on Windows, the process table) refuses with `teardown`, naming the first.
async function closeSessions(sessions) {
  const failures = [];
  const unconfirmed = [];
  for (const session of sessions.splice(0)) {
    try {
      const ended = await endSession(session.wire, session.child);
      if (!processes.confirmed(ended)) unconfirmed.push({ binding: session.binding.name, ended });
    } catch (error) {
      failures.push({ binding: session.binding.name, pid: session.child.pid, error });
    }
  }
  if (failures.length === 0 && unconfirmed.length > 0) {
    throw teardownStop(`binding ${unconfirmed[0].binding}`, unconfirmed[0].ended);
  }
  if (failures.length > 0) {
    const said = failures.map((failure) => `${failure.binding} (process ${failure.pid}): ${failure.error && failure.error.message}`);
    const error = new AggregateError(failures.map((failure) => failure.error), `kept sessions not all ended: ${said.join('; ')}`);
    error.failures = failures;
    throw error;
  }
}

// On a refusal: every kept session ended, and the refusal given as it was. A failure to
// end them does not take its place; it rides along as the refusal's `cleanup`.
async function afterClosing(error, sessions) {
  try {
    await closeSessions(sessions);
  } catch (cleanup) {
    if (error !== null && typeof error === 'object') error.cleanup = cleanup;
  }
  return error;
}

// Step 11: checks on the sessions kept at step 5. A step of a check is one of
//   {outcome: 'next', number, run_key, run}       a run to be given to the executor
//   {outcome: 'final', verdict, strength, said}    the final, as the provider gave it; `said`, its words where it has a string
//   {outcome: 'refused', reason}                   this check ends with no verdict
// and a reason that says the session broke is thrown as a Stop: the whole run is refused.

// The obligation as enumerated, without `inputs` and with its binding: each own field
// copied as data, whatever its name.
function asEnumerated(item, binding) {
  const out = {};
  const put = (key, value) => Object.defineProperty(out, key, { value, enumerable: true, writable: true, configurable: true });
  for (const key of Object.keys(item)) if (key !== 'inputs') put(key, item[key]);
  put('binding', binding);
  return out;
}

// The start of a check of `name` on its binding's kept session: its inputs are F, the
// obligation's own `inputs` with the identities the enumeration request gave them; its
// tools and platform those the session was kept with.
function startBody(session, name) {
  const item = session.obligations.find((each) => each.name === name);
  if (item === undefined) throw new Error(`${JSON.stringify(name)} was not enumerated on binding ${session.binding.name}`);
  const files = new Map(session.request.files.map((file) => [file.path, file.identity]));
  const inputs = item.inputs.map((rel) => ({ path: rel, identity: files.get(rel) }));
  return { op: 'start', obligation: asEnumerated(item, session.binding.name), inputs, tools: session.tools, platform: session.platform };
}

function brokeOff(session, reason) {
  if (!SESSION_BROKE.includes(reason)) throw new Error(`${reason} is not a reason a session breaks with`);
  session.broken = reason;
  throw new Stop(reason, `binding ${session.binding.name}: the session broke`);
}

// One request of a check on its session, under the session's next id, and what its
// answer makes of the check, by the host checks' rules.
async function exchange(check, body) {
  const { session } = check;
  if (session.broken !== undefined) throw new Error(`binding ${session.binding.name}: the session has already broken (${session.broken})`);
  // A provider speaks only to answer. Anything it sent while the session waited idle, a
  // whole message or part of one, is `unexpected`, and nothing more is sent to it.
  if (session.wire.hasMore()) brokeOff(session, 'unexpected');
  const id = String(session.next_id);
  session.next_id += 1;
  if (check.start_id === null) check.start_id = id;
  const deadline = session.deadline_ms;
  const sent = await session.wire.send({ type: 'request', id, deadline_ms: deadline, capability: check.capability, body }, performance.now() + deadline);
  if (sent !== null) brokeOff(session, sent);
  const answer = await session.wire.next(performance.now() + deadline);
  if (answer.reason !== undefined) brokeOff(session, answer.reason);
  const wrong = answerProblem(answer.message, id, check.capability);
  if (wrong !== null) brokeOff(session, wrong);
  const reply = answer.message.body;
  const shape = shapeProblem(reply);
  if (shape !== null) return { outcome: 'refused', reason: shape };
  if ('final' in reply) {
    const problem = rules.finalProblem(reply.final, check.rules);
    if (problem !== null) return { outcome: 'refused', reason: problem };
    const { verdict, strength, reason, reach, trusted_base: granted } = reply.final;
    const result = { outcome: 'final', verdict, strength };
    if (reach !== undefined) result.reach = reach;
    if (granted !== undefined) result.granted = granted;
    if (verdict === 'unsupported' && isReason(reason)) result.reason = reason;
    if (verdict !== 'passed' && verdict !== 'failed' && isString(reason)) result.said = reason;
    return result;
  }
  const problem = rules.runProblem(reply.next, check.rules);
  if (problem !== null) return { outcome: 'refused', reason: problem };
  check.rules.runs += 1;
  const number = check.rules.runs;
  return { outcome: 'next', number, run_key: runKey(check.key, number, reply.next), run: reply.next };
}

// The kept session of a planned obligation's binding, or null where its check can't be put to it: the binding doesn't list the
// capability for its kind, the manifest doesn't offer it, or nobody puts that kind to a check yet (decision 0100, rule 1).
function takingSession(sessions, { binding, name }) {
  const session = sessions.find((each) => each.binding.name === binding);
  const kind = session?.obligations.find((item) => item.name === name)?.kind;
  return session?.checks_under.includes(CHECKED_UNDER.get(kind)) ? session : null;
}

// Starts the check of one planned obligation on its binding's kept session. Where no
// session takes it, it is refused, and nothing is sent.
async function startCheck(sessions, planned, root, retry) {
  const session = takingSession(sessions, planned);
  if (session === null) return { check: null, step: { outcome: 'refused', reason: 'check-not-offered' } };
  const body = startBody(session, planned.name);
  if (retry && !stillTheSame(root, body.inputs)) return null;
  const capability = CHECKED_UNDER.get(body.obligation.kind);
  const check = {
    session,
    name: planned.name,
    capability,
    start_id: null,
    key: identityOf({ obligation: body.obligation, inputs: body.inputs }),
    rules: {
      platform: session.platform,
      declared: rules.declaredTools(session.manifest),
      given: new Map(session.tools.map((tool) => [tool.name, tool.digest])),
      inputs: new Map(body.inputs.map((input) => [input.path, input.identity])),
      named: rules.namedFiles(body.obligation),
      runs: 0,
      ceiling: rules.ceilingOf(session.manifest, capability),
      isRegularFile: (relative) => isRegularFile(root, relative),
      identityOf: (relative) => fileIdentity(root, relative),
    },
  };
  return { check, step: await exchange(check, body) };
}

// Step 12: batches.

function batchWait(runs, floorMs = 0) {
  let longest = 0;
  for (const { run } of runs) {
    const wall = isObject(run.limits) ? run.limits.wall_ms : undefined;
    if (!Number.isSafeInteger(wall)) return EXECUTOR_MOST_MS;
    longest = Math.max(longest, wall, 0);
  }
  return Math.min(Math.max(longest + EXECUTOR_MARGIN_MS, floorMs), EXECUTOR_MOST_MS);
}

// What the executor's answer to one batch gives each run of it, in the batch's order:
// `{report}` to be read as the host checks read one, or `{verdict, reason}` for its check,
// the reason being the host's (decision 0080). The
// executor's outcome is `{each}` from one on the session transport (resumable-executor.js: this
// kernel makes it, and nothing an executor prints becomes it), `{timedOut: true}`, `{overCap: true}` (its first line, line feed
// included, longer than 16 MiB: it answered and broke the format, so error, never
// unavailable; issue 211), `{teardown: true}` (its processes could not be confirmed gone,
// whatever it answered: error with the reason `teardown`, never passed, and never retried;
// decision 0051), `{answer}` (one object read strictly from its first line, the
// executor having exited with 0), or anything else (it could not start, exited otherwise,
// or printed nothing that can be read).
function batchReports(runs, outcome) {
  const all = (verdict, reason) => runs.map(() => ({ verdict, reason }));
  if (isObject(outcome) && outcome.teardown === true) return all('error', 'teardown');
  if (isObject(outcome) && outcome.timedOut === true) return all('error', 'batch-timed-out');
  if (isObject(outcome) && outcome.overCap === true) return all('error', 'batch-report-mismatch');
  if (isObject(outcome) && Array.isArray(outcome.each)) return outcome.each;
  const answer = isObject(outcome) ? outcome.answer : undefined;
  if (!isObject(answer) || answer.ended !== true || !Array.isArray(answer.reports)) return all('unavailable', 'executor-unavailable');
  const keys = new Set(runs.map((run) => run.run_key));
  const reports = new Map();
  for (const item of answer.reports) {
    if (!isObject(item) || !isString(item.run_key) || !keys.has(item.run_key) || !Object.hasOwn(item, 'report')) return all('error', 'batch-report-mismatch');
    if (reports.has(item.run_key)) return all('error', 'batch-report-mismatch');
    reports.set(item.run_key, item.report);
  }
  return runs.map((run) => (reports.has(run.run_key) ? { report: reports.get(run.run_key) } : { verdict: 'error', reason: 'run-missing' }));
}

// The executor command for one batch (step 12), in `root`, in a process group (job) of its
// own, which is ended on every way out. Its answer is taken only once, within `waitMs`,
// the batch has been written to it whole, it has exited, and its standard output has
// come to its end. Only the first line is kept, and only up to 16 MiB with its line feed
// (issue 211); what follows it is read and dropped. An output that fails, or is closed
// without coming to its end, is no answer. Returns what checkAll expects of `execute`:
// `{overCap: true}` as soon as the output passes 16 MiB with no line feed (the executor is
// ended then, not waited for); `{timedOut: true}` when that did not all
// happen in time; `{answer}` when it exited with 0 and its first line is one object read
// strictly (ended by a line feed alone, no byte-order mark, no fraction, no key twice);
// `{}` when it could not start, could not be given the batch, exited otherwise, or
// printed nothing that can be read; and `{teardown: true}`, whatever else, when its
// processes could not be confirmed gone (`end` reports so). `start` and `end` are
// processes.start and processes.endTree unless a test gives others.
async function executeBatch(executor, root, batch, waitMs, { start = processes.start, end = processes.endTree } = {}) {
  const child = start(executor, root);
  if (child.pid === undefined) {
    await child.exited;
    return {};
  }
  let timer;
  let outcome;
  let ended;
  try {
    let overflowed;
    const over = new Promise((resolve) => {
      overflowed = () => resolve('over');
    });
    const output = firstLineReader(child.stdout, () => overflowed());
    child.stderr.on('data', () => {});
    // 'eof' once the output has come to its end; 'broken' if it fails or closes first.
    const outputClosed = new Promise((resolve) => {
      let ended = false;
      child.stdout.once('end', () => {
        ended = true;
        resolve('eof');
      });
      child.stdout.once('error', () => resolve('broken'));
      child.stdout.once('close', () => resolve(ended ? 'eof' : 'broken'));
    });
    const written = new Promise((resolve) => {
      child.stdin.once('error', () => resolve(false));
      child.stdin.end(`${JSON.stringify(batch)}\n`, (error) => resolve(!error));
    });
    const deadline = new Promise((resolve) => {
      timer = setTimeout(() => resolve('timed-out'), waitMs);
    });
    const done = Promise.all([written, child.exited, outputClosed]).then(([whole, , output]) => (!whole ? 'not-written' : output !== 'eof' ? 'not-read' : 'done'));
    const how = await Promise.race([done, deadline, over]);
    if (output.over()) outcome = { overCap: true };
    else if (how === 'timed-out') outcome = { timedOut: true };
    else if (how !== 'done' || child.exitCode !== 0) outcome = {};
    else {
      const answer = readReport(output.first());
      outcome = answer === null ? {} : { answer };
    }
  } finally {
    clearTimeout(timer);
    ended = await end(child);
  }
  // Whatever the executor answered, a batch whose processes are not confirmed gone gives
  // every check in it `error` (decision 0051).
  return processes.confirmed(ended) ? outcome : { teardown: true };
}

// Every planned check, from its start to its end, on the sessions kept at step 5: the
// runs every open check asks for at one time form one batch, given to `execute(batch,
// waitMs)` once; each report is read and passed back to its provider one at a time, in
// the order the checks were started; a check that asks for another run gets it in the
// next batch. Returns, in the order of the plan, each check's end: `{binding, name,
// outcome}` with `outcome` a verdict or `refused`, and for a provider's final its
// `strength` as given. A retry excluded at its start leaves a null slot. A session
// that breaks refuses the whole run (a Stop is thrown).
async function checkAll(sessions, plan, root, execute, floorMs = 0, reader = null, retry = false) {
  const ends = plan.check.map(() => null);
  const open = [];
  for (const [index, planned] of plan.check.entries()) {
    const started = await startCheck(sessions, planned, root, retry);
    if (started === null) continue;
    open.push({ index, planned, ...started, end: null, receipts: [], words: [] });
  }
  const endOf = (record) => {
    const { step } = record;
    if (step.outcome === 'final') {
      record.end = { outcome: step.verdict, strength: step.strength };
      if (step.reason !== undefined) record.end.reason = step.reason;
      if (step.said !== undefined) record.end.said = step.said;
      if (step.verdict === 'passed' || step.verdict === 'failed') {
        record.end.runs = record.receipts;
        // Decision 0094, rule 3: a check is kept apart only as far as the weakest of its runs.
        record.end.isolation = weakestIsolation(record.words);
        if (step.reach !== undefined) record.end.reach = step.reach;
        if (step.granted !== undefined) record.end.granted = step.granted;
      }
    } else if (step.outcome === 'refused') record.end = { outcome: 'refused', reason: step.reason };
  };
  open.forEach(endOf);
  for (;;) {
    const waiting = open.filter((record) => record.end === null);
    if (waiting.length === 0) break;
    const runs = waiting.map((record) => {
      const assignment = plan.assignments?.get(record.planned.name);
      const key = record.step.run_key;
      return { number: record.step.number, run_key: assignment ? identityOf({ assignment, run_key: key }) : key, run: record.step.run };
    });
    const given = batchReports(runs, await execute({ runs }, batchWait(runs, floorMs)));
    for (let at = 0; at < waiting.length; at += 1) {
      const record = waiting[at];
      const ending = given[at].verdict !== undefined ? given[at] : await reportEnding(given[at].report, record.step.run, reader, root);
      if (ending !== null) {
        // Only the host gives a reason here: a provider's final is not read on this path.
        record.end = { outcome: ending.verdict, reason: ending.reason };
        continue;
      }
      const report = given[at].report;
      const { number, run_key: key } = runs[at];
      record.step = await exchange(record.check, { op: 'run.result', check: record.check.start_id, run: number, report });
      const receipt = { number, key, report: identityOf(report) };
      if (Object.hasOwn(report, 'captured_output')) receipt.output = report.captured_output.identity;
      if (Number.isSafeInteger(report.exit_status)) receipt.exit_status = report.exit_status;
      record.receipts.push(receipt);
      record.words.push(report.isolation);
      endOf(record);
    }
  }
  for (const { index, planned, end } of open) {
    ends[index] = { binding: planned.binding, name: planned.name, ...end };
  }
  return ends;
}

// A check that ended because its batch executor could not be confirmed gone (decision
// 0051, step 12): a result of its own, which no automatic retry takes, since the processes
// of that attempt may still be running against the same inputs. Only the host sets it: a
// provider's words for an `error` are kept as `said`, never as the reason.
function endedByTeardown(end) {
  return end !== null && end.outcome === 'error' && end.reason === 'teardown';
}

// What the ledger says of a check that ended without a verdict: `unsupported` (decision
// 0042), `undecided` (decision 0080), or nothing (null): for a check that never started,
// and one whose executor could not be confirmed gone. A provider's words are its reason
// only if they are a stable token.
function explanationOf(end) {
  if (end.outcome === 'unsupported') return { kind: 'unsupported', says: { reason: end.reason ?? 'no-reason-given' } };
  if (end.reason === 'check-not-offered' || endedByTeardown(end)) return null;
  const stated = end.reason === undefined && isReason(end.said);
  const reason = stated ? end.said : end.reason ?? 'no-reason-given';
  return { kind: 'undecided', says: { outcome: end.outcome === 'unavailable' ? 'unavailable' : 'error', reason, by: stated ? 'provider' : 'host' } };
}

// Step 13: recording.

// The level an evidence entry states, from the final's rank as the host checks read it.
const LEVEL_OF_RANK = { documented: 'asserted', sampled: 'sampled', bounded: 'bounded', exhaustive: 'proven' };
const LEDGER_WAIT_MS = 60000;

// Each input read again (following links, as the kit notes) only if it is a regular file.
function stillTheSame(root, inputs) {
  return inputs.every(({ path: rel, identity }) => {
    try {
      const where = path.join(root, rel);
      if (!fs.statSync(where).isFile()) return false;
      return `sha256:${crypto.createHash('sha256').update(fs.readFileSync(where)).digest('hex')}` === identity;
    } catch (error) {
      return false;
    }
  });
}

// Keep accepted verdicts, and why a check has none, for the inputs measured: the key of a
// check whose inputs changed no longer names what was checked, so nothing is kept under it.
// Append records together in check order. Return each check's outcome for countsOf.
function recordVerdicts(asked, sessions, snapshot, ends, { waitMs = LEDGER_WAIT_MS, io = fs, release, assignments } = {}) {
  const { root, site } = asked;
  const outcomes = [];
  const entries = [];
  for (const end of ends) {
    const why = end.outcome === 'passed' || end.outcome === 'failed' ? null : explanationOf(end);
    if (why === null && end.outcome !== 'passed' && end.outcome !== 'failed') {
      outcomes.push(end.outcome);
      continue;
    }
    const session = sessions.find((each) => each.binding.name === end.binding);
    if (!stillTheSame(root, startBody(session, end.name).inputs)) {
      outcomes.push(why?.kind === 'undecided' ? end.outcome : 'error');
      continue;
    }
    outcomes.push(end.outcome);
    const { preimage } = own(snapshot.judged.obligations, end.name);
    const identity = {
      obligation: end.name,
      preimage,
      core_key: identityOf(preimage),
      platform: `${site.platform.os}/${site.platform.arch}`,
      writer: site.writer,
    };
    if (why !== null) {
      entries.push({ kind: why.kind, body: { ...identity, ...why.says } });
    } else {
      entries.push({
        kind: 'evidence',
        body: {
          ...identity,
          verdict: end.outcome,
          strength: end.strength,
          level: LEVEL_OF_RANK[end.strength.rank],
          ...(end.reach === undefined ? {} : { reach: end.reach }),
          ...(end.granted === undefined ? {} : { trusted_base: end.granted }),
          isolation: end.isolation,
          runs: end.runs,
        },
      });
      const assignment = assignments?.get(end.name);
      // Decision 0094, rule 7: what a sample is taken for includes the minimum, so a pass below it is none of its results. A failure is one.
      const counts = end.outcome === 'failed' || isolationRank(end.isolation) >= isolationRank(own(snapshot.judged.policy, 'min_isolation'));
      if (assignment && end.runs.length > 0 && counts) {
        const receipt = identityOf({ assignment, runs: end.runs });
        entries.push({ kind: 'sample-result', body: { assignment, writer: site.writer, receipt, verdict: end.outcome } });
      }
    }
  }
  const pending = appendRunEntries(asked, entries, { waitMs, io, release });
  return pending === undefined ? outcomes : pending.then(() => outcomes);
}

function appendRunEntries(asked, entries, { waitMs = LEDGER_WAIT_MS, io = fs, release } = {}) {
  if (entries.length === 0) return;
  const { root } = asked;
  // Asked before the folders are made, and again under the ledger's lock.
  const problem = () => ledgerProblem(root, asked.ledger, asked.owner_ledger);
  const early = problem();
  if (early !== null) throw new Stop('ledger-not-written', early);
  if (asked.ledger_writer !== undefined) {
    return ledgerFile.appendRecoverable(root, asked.ledger, asked.ledger_writer, asked.site.deadline_ms, entries, waitMs, problem)
      .catch((error) => { throw new Stop('ledger-not-written', `${asked.ledger}: ${error.code || error.message}`); })
      .then((written) => requireAppend(asked.ledger, written));
  }
  let written;
  try {
    written = ledgerFile.appendAll(path.join(root, asked.ledger), entries, waitMs, { check: problem, io, release });
  } catch (error) {
    throw new Stop('ledger-not-written', `${asked.ledger}: ${error.code || error.message}`);
  }
  requireAppend(asked.ledger, written);
}

async function bookSamples(asked, sessions, plan, options) {
  const assignments = new Map();
  if (!plan.samples?.size) return assignments;
  const problem = ledgerProblem(asked.root, asked.ledger, asked.owner_ledger);
  if (problem !== null) throw new Stop('ledger-not-written', problem);
  const bookings = [];
  for (const planned of plan.check) {
    const { name } = planned;
    const sample = plan.samples.get(name);
    if (!sample || takingSession(sessions, planned) === null) continue;
    const body = { ...sample, writer: asked.site.writer };
    const identity = identityOf(body);
    assignments.set(name, identity);
    bookings.push({ kind: 'sample-assignment', body });
  }
  await appendRunEntries(asked, bookings, options);
  return assignments;
}

function requireAppend(relative, written) {
  if (written.refused === 'teardown') {
    // The writer not confirmed gone (decision 0051): the run is refused, and what the writer
    // confirmed appended stays, as after a refusal at step 14.
    // Only a confirmed append is turned into teardown (ledger-file.js); a writer's refusal stands.
    throw new Stop('teardown', `${relative}: its entries were appended; ${written.detail}`);
  }
  if (written.refused === 'not-unlocked') {
    // Only what was seen is said: the append under the lock, then a lock not released.
    const held = written.held;
    const under = held.appended !== undefined ? 'its entries were written and flushed'
      : held.rolled_back === true ? `not written (${held.detail}), and cut back` : `not written (${held.refused}${held.detail ? `: ${held.detail}` : ''})`;
    throw new Stop('ledger-not-written', `${relative}: ${under}; the lock could not be released: ${written.detail}`);
  }
  if (written.refused !== undefined) {
    const said = [written.refused, written.detail, written.rolled_back === false ? 'the ledger could not be cut back to what it held' : null];
    throw new Stop('ledger-not-written', `${relative}: ${said.filter(Boolean).join('; ')}`);
  }
}

function prepareSubmissions(asked, batch, options) {
  const executor = asked.submission_executor;
  if (executor === undefined) return;
  const entries = batch.runs.map((request) => ({ kind: 'submission', body: preparationOf(executor, request) }));
  return appendRunEntries(asked, entries, options);
}

// Why the run's ledger may not be written now, or null. Each step of its path is looked
// at without following it: one that is not there ends the walk (what is missing will be
// made); a link, a step on the way that is not a folder, a ledger that is there and not a
// regular file, or any other error in looking is a reason. So is the same file as the
// owner's ledger, as the operating system identifies files, when its identity cannot be
// read for any reason but its absence.
function ledgerProblem(root, ledgerRel, ownerRel) {
  const steps = stepsOf(root, ledgerRel);
  for (let at = 0; at < steps.length; at += 1) {
    let status;
    try {
      status = fs.lstatSync(steps[at]);
    } catch (error) {
      if (error.code === 'ENOENT') break;
      return `${ledgerRel} cannot be looked at (${error.code || error.message})`;
    }
    if (status.isSymbolicLink()) return `${ledgerRel} is reached through a link`;
    const last = at === steps.length - 1;
    if (!last && !status.isDirectory()) return `${ledgerRel} has a step that is not a folder`;
    if (last && !status.isFile()) return `${ledgerRel} is not a regular file`;
  }
  const identity = (rel) => {
    try {
      const status = fs.statSync(path.join(root, rel), { bigint: true });
      return { id: `${status.dev}:${status.ino}` };
    } catch (error) {
      return error.code === 'ENOENT' ? { id: null } : { problem: `${rel}: its identity cannot be read (${error.code || error.message})` };
    }
  };
  const ledgerId = identity(ledgerRel);
  if (ledgerId.problem !== undefined) return ledgerId.problem;
  if (ledgerId.id === null) return null;
  const ownerId = identity(ownerRel);
  if (ownerId.problem !== undefined) return ownerId.problem;
  return ownerId.id === ledgerId.id ? `${ledgerRel} is the owner's ledger` : null;
}

// Steps 1 to 14, composed: the plan on the sessions kept at step 5, the checks with their
// batches given to the site's executor (`execute`, executeBatch with the input's
// `executor` unless a test gives another), the verdicts recorded, the kept sessions
// ended (before the verdicts are recorded, so that none is recorded after a teardown that
// could not be confirmed, decision 0051), then the ledgers read again and the output made as the status command makes it,
// with `counts`. A refusal up to the recording ends every kept session before it is
// given; a refusal at step 14 comes after the recording, which stays. The providers are
// not asked again for the report. With `transcript`, every message sent to a provider and
// read from one, on every session, is kept in order, and once the run reports it is
// written there as a new file; one that cannot be is `transcript-not-written`, the
// verdicts staying recorded. A run refused before it reports writes no transcript.
async function runProject(asked, { execute, plan: planStage = planRun, waitMs, io, release } = {}) {
  const dispatch = execute || ((batch, wait) => executeBatch(asked.executor, asked.root, batch, wait));
  const transcript = Object.hasOwn(asked ?? {}, 'transcript') ? [] : null;
  const record = transcript === null ? null : (to, message) => transcript.push({ to, message });
  const run = async (batch, wait) => {
    if (asked.executor_transport === 'session') {
      const journal = {
        read() {
          const problem = ledgerProblem(asked.root, asked.ledger, asked.owner_ledger);
          if (problem !== null) throw new Stop('ledger-not-written', problem);
          const read = ledgerFile.read({ ledger: path.join(asked.root, asked.ledger) });
          if (read.refused) throw new Stop('ledger-not-written', 'the submission journal is corrupt');
          return read.entries;
        },
        append(body) {
          return appendRunEntries(asked, [{ kind: 'submission', body }], { waitMs, io, release });
        },
      };
      return executeResumable(asked, batch, journal, record);
    }
    await prepareSubmissions(asked, batch, { waitMs, io, release });
    return dispatch(batch, wait);
  };
  let reader = null;
  if (Object.hasOwn(asked ?? {}, 'output_reader')) {
    preflight(asked);
    reader = await openOutputReader(asked.output_reader, asked.root);
    if (reader === null) throw new Stop('output-reader-not-ready', 'the configured backend did not open the project root');
  }
  try {
    const { snapshot, plan, sessions } = await planStage(asked, record);
    let ends;
    let outcomes;
    try {
      const assignments = await bookSamples(asked, sessions, plan, { waitMs, io, release });
      const checkRound = (checks, retry = false) => checkAll(sessions, { check: checks, assignments }, asked.root, run, asked.batch_wait_floor_ms, reader, retry);
      ends = await checkRound(plan.check);
      let eligible = ends.map((_, index) => index);
      for (let round = 0; round < (asked.check_retries ?? 0); round += 1) {
        const retry = eligible.filter((index) => {
          const end = ends[index];
          return ['error', 'unavailable'].includes(end.outcome) && !endedByTeardown(end);
        });
        if (retry.length === 0) break;
        const checkedAgain = await checkRound(retry.map((index) => plan.check[index]), true);
        eligible = retry.filter((index, at) => {
          const replacement = checkedAgain[at];
          if (replacement === null) return false;
          ends[index] = replacement;
          return true;
        });
      }
      // Step 13 begins by ending every kept session and the output reader: a teardown that
      // cannot be confirmed refuses the run before anything is recorded (decision 0051).
      const held = [...sessions];
      await closeSessions(sessions);
      if (reader !== null) {
        const ended = await reader.close();
        if (!processes.confirmed(ended)) throw teardownStop('the output reader', ended);
      }
      outcomes = await recordVerdicts(asked, held, snapshot, ends, { waitMs, io, release, assignments });
      // A check ended by a batch executor not confirmed gone leaves the run unfinished: what
      // else it reached is recorded above, and the run then refuses, naming that check.
      const torn = ends.filter(endedByTeardown);
      if (torn.length > 0) {
        const named = torn.map((end) => `${end.binding}/${end.name}`).join(', ');
        throw new Stop('teardown', `${named}: its batch executor could not be confirmed gone; not retried, nothing recorded for it`);
      }
    } catch (failure) {
      const refusal = await afterClosing(failure, sessions);
      throw refusal;
    }
    const counts = countsOf(plan, outcomes);
    const output = { ...reportOf(asked, rereadOf(asked, snapshot)), counts, not_answered: notAnswered(ends, outcomes) };
    if (transcript !== null) writeTranscript(asked.root, asked.transcript, transcript);
    return output;
  } finally {
    if (reader !== null) await reader.close();
  }
}

// The transcript as a new file: its place judged again as at step 1, then created only if
// nothing is there (no link followed at its last step), written whole and flushed.
function writeTranscript(root, rel, messages) {
  const problem = transcriptPlaceProblem(root, rel);
  if (problem !== null) throw new Stop('transcript-not-written', `${rel} ${problem}`);
  const bytes = Buffer.from(`${JSON.stringify(messages)}\n`, 'utf8');
  let descriptor;
  try {
    descriptor = fs.openSync(path.join(root, rel), fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL);
  } catch (error) {
    throw new Stop('transcript-not-written', `${rel}: ${error.code || error.message}`);
  }
  try {
    let done = 0;
    while (done < bytes.length) {
      const wrote = fs.writeSync(descriptor, bytes, done, bytes.length - done, done);
      if (!(wrote > 0)) throw new Error(`a write made no progress (${wrote})`);
      done += wrote;
    }
    fs.fsyncSync(descriptor);
  } catch (error) {
    fs.closeSync(descriptor);
    descriptor = null;
    try {
      fs.unlinkSync(path.join(root, rel)); // the file this run created, not left half written
    } catch (ignored) {
      // gone already
    }
    throw new Stop('transcript-not-written', `${rel}: ${error.code || error.message}`);
  } finally {
    if (descriptor !== null) fs.closeSync(descriptor);
  }
}

// The `run` command: bytes of standard input to the one object it prints, its output or
// `{refused, detail}`, as the status command answers. Any other failure is thrown, and
// the command ends with a status other than 0.
async function projectRun(bytes) {
  try {
    return await runProject(readInput(bytes));
  } catch (error) {
    if (error instanceof Stop) return { refused: error.reason, detail: error.detail };
    throw error;
  }
}

// The bytes of standard input to `{ready: digests}`, or the refusal the command would print.
function preflightBytes(bytes) {
  try {
    return { ready: preflight(readInput(bytes)) };
  } catch (error) {
    if (error instanceof Stop) return { refused: error.reason, detail: error.detail };
    throw error;
  }
}

module.exports = {
  preflight, preflightBytes, diskName, planOf, countsOf, planRun, closeSessions, afterClosing, startCheck, exchange, SESSION_BROKE,
  checkAll, batchWait, executeBatch, recordVerdicts, notAnswered, runProject, projectRun,
};
