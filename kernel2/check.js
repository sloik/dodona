'use strict';
// One check taken from a provider to a verdict (conformance/README.md, "Host checks").
//
// In:  {"root", "provider": [argv], "obligation", "inputs", "tools", "platform", "executor": [argv], "deadline_ms"}
// Out: {"outcome": "verdict", "verdict": V}, with "reach" beside a passed or a failed one, or {"outcome": "refused", "reason": R}; a
// verdict reached before a teardown that could not be confirmed (processes.js) is given as
// {"outcome": "verdict", "verdict": "error", "reason": "teardown"}, never as itself.
//
// The provider and the executor are commands the kernel is given; it names neither.

const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { isDeepStrictEqual } = require('node:util');
const processes = require('./processes');
const strictJson = require('./strict-json');
const { plain } = require('./plain');
const { identityOf } = require('./identity');
const { checkPath } = require('./paths');
const { caselessKey } = require('./unicode');
const { Wire, isObject, MAX_DEPTH } = require('./wire');
const rules = require('./host-rules');
const { ECHO } = require('./session');
const { VERDICTS } = require('./vocabulary');

const PROTOCOL = '0.2';
const MAX_LINE_BYTES = 1048576;
const MAX_LOG_BYTES = 1048576;
const MAX_REPORT_BYTES = 16 * 1048576;
const MAX_ATTACHMENT_BYTES = 64 * 1048576;
// How long the host waits for the executor: the run's own wall limit and a margin, and
// never more than a day, which is also the wait when the run states no limit. A run it
// stops waiting for ends as timed-out.
const EXECUTOR_MARGIN_MS = 60000;
const EXECUTOR_MOST_MS = 24 * 60 * 60 * 1000;

function refused(reason) {
  return { outcome: 'refused', reason };
}

function verdict(value) {
  return { outcome: 'verdict', verdict: value };
}

// A provider's own verdict. A result shows how far the check looked, word for word, or
// that its provider doesn't say (decision 0080).
function decided(final) {
  const answer = verdict(final.verdict);
  if (VERDICTS.includes(final.verdict)) answer.reach = final.reach === undefined ? 'not-stated' : final.reach;
  return answer;
}

// What a check answers in place of its verdict when a process it started could not be
// confirmed gone (decision 0051): a fault on the host's side, never a pass.
function teardown() {
  return { outcome: 'verdict', verdict: 'error', reason: 'teardown' };
}

// The files the obligation names.
function namedFiles(obligation) {
  return [...obligation.specified_by, ...obligation.targets];
}

// True if `relative` names, from the root, through no symbolic link at any step, a
// regular file within the given size limit. The path has passed the path check.
function isRegularFile(root, relative, maximumBytes = MAX_ATTACHMENT_BYTES) {
  const parts = relative.split('/');
  let at = root;
  try {
    for (let i = 0; i < parts.length; i += 1) {
      at = path.join(at, parts[i]);
      const last = i === parts.length - 1;
      const status = fs.lstatSync(at);
      if (status.isSymbolicLink()) return false;
      if (!last && !status.isDirectory()) return false;
      if (last && !(status.isFile() && status.size <= maximumBytes)) return false;
    }
    return true;
  } catch (error) {
    return false;
  }
}

// The identity of a regular file's bytes under the root, or null. Opened without
// following a link and without waiting, and looked at again once open.
function fileIdentity(root, relative, maximumBytes = MAX_ATTACHMENT_BYTES) {
  const flags = fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0) | (fs.constants.O_NONBLOCK || 0);
  let handle;
  try {
    handle = fs.openSync(path.join(root, relative), flags);
    const status = fs.fstatSync(handle);
    if (!status.isFile() || status.size > maximumBytes) return null;
    const hash = crypto.createHash('sha256');
    const buffer = Buffer.alloc(65536);
    let read;
    let total = 0;
    while ((read = fs.readSync(handle, buffer, 0, buffer.length, null)) > 0) {
      total += read;
      if (total > maximumBytes) return null;
      hash.update(buffer.subarray(0, read));
    }
    return `sha256:${hash.digest('hex')}`;
  } catch (error) {
    return null;
  } finally {
    if (handle !== undefined) fs.closeSync(handle);
  }
}

// The reason an answer to request `id` is refused, or null.
function answerProblem(message, id) {
  if (message.id !== id) return 'wrong-id';
  if (message.type === 'error') return 'provider-error';
  if (message.type !== 'result') return 'unexpected';
  if (message.capability !== 'obligation.check') return 'wrong-capability';
  if (!isObject(message.body)) return 'unexpected';
  return null;
}

// The reason an answer's body has the wrong shape, or null: it must carry exactly one of
// `next` and `final`, and never `declared`. A provider cannot declare inputs of its own,
// since no host builds them into the key, so such an answer is refused rather than read
// with the field dropped (issue 225). Both are `neither-or-both`.
function shapeProblem(body) {
  if (Object.hasOwn(body, 'declared')) return 'neither-or-both';
  if (Object.hasOwn(body, 'next') === Object.hasOwn(body, 'final')) return 'neither-or-both';
  return null;
}

// The key a run is submitted under: its check, its number and its description.
function runKey(checkKey, number, description) {
  return identityOf({ check: checkKey, run: number, description: identityOf(description) });
}

function sameTools(ran, described) {
  const pairs = (tools) => (Array.isArray(tools) ? tools : []).map((tool) => (isObject(tool) ? [tool.name, tool.digest] : [null, null]))
    .sort((a, b) => (String(a[0]) < String(b[0]) ? -1 : String(a[0]) > String(b[0]) ? 1 : 0));
  return Array.isArray(ran) && identityOf(pairs(ran)) === identityOf(pairs(described));
}

// The supplied command announces readiness only after it has opened its root.
async function openOutputReader(command, root) {
  let child;
  try {
    child = processes.start(command, root);
  } catch (error) {
    return null;
  }
  const wire = new Wire(child, { maxLine: 8 * 1048576, maxLog: 4096, strict: true });
  let closed = null;
  // Ends the reader once, and answers how its teardown went (processes.endTree), the
  // same answer every time it is asked again.
  const close = async () => {
    if (closed !== null) return closed;
    closed = (async () => {
      wire.close();
      await Promise.race([child.exited, processes.pause(1000)]);
      return processes.endTree(child);
    })();
    return closed;
  };
  const ready = await wire.next(performance.now() + 30000);
  if (!isDeepStrictEqual(ready.message, { type: 'ready' })) {
    await close();
    return null;
  }
  let nextId = 0;
  const measure = async (stored) => {
    if (closed !== null || typeof stored !== 'string' || !checkPath(Buffer.from(stored)).accepted) return null;
    const until = performance.now() + 30000;
    nextId += 1;
    if (await wire.send({ type: 'measure', id: nextId, path: stored }, until) !== null) {
      await close();
      return null;
    }
    const { message } = await wire.next(until);
    if (message?.id !== nextId) {
      await close();
      return null;
    }
    if (message.type === 'error' && Object.keys(message).length === 2) return null;
    if (message.type !== 'measured' || Object.keys(message).length !== 3 || !Array.isArray(message.entries)) {
      await close();
      return null;
    }
    const folded = new Set();
    let last = null;
    for (const entry of message.entries) {
      if (!isObject(entry) || typeof entry.path !== 'string' || !checkPath(Buffer.from(entry.path)).accepted
        || (last !== null && last >= entry.path)) return null;
      const key = caselessKey(entry.path);
      if (folded.has(key)) return null;
      folded.add(key);
      last = entry.path;
      const size = Object.keys(entry).length;
      if (entry.kind === 'directory' && size === 2) continue;
      if (entry.kind !== 'file' || size !== 3 || typeof entry.identity !== 'string' || entry.identity.length !== 71
        || !/^sha256:[0-9a-f]{64}$/.test(entry.identity)) return null;
    }
    return message.entries;
  };
  return { measure, close };
}

async function validOutputDirectories(run, report, reader) {
  const expected = new Map();
  // The run-description rule requires a list before dispatch.
  const declared = Array.isArray(run.outputs) ? run.outputs : [];
  for (const output of declared) {
    if (output.directory !== true) continue;
    if (expected.has(output.path)) return false;
    expected.set(output.path, output.optional === true);
  }
  if (expected.size > 0 && reader === null) return false;
  const outputs = Object.hasOwn(report, 'outputs') ? report.outputs : [];
  if (!Array.isArray(outputs)) return expected.size === 0;

  const checked = new Set();
  for (const item of outputs) {
    if (!isObject(item)) {
      if (expected.size > 0) return false;
      continue;
    }
    const named = expected.has(item.path);
    if (item.directory !== true) {
      if (named || Object.hasOwn(item, 'directory')) return false;
      continue;
    }
    if (!named || checked.has(item.path)
      || Object.keys(item).length !== 5 || !Array.isArray(item.entries)) return false;
    const entries = reader === null ? null : await reader.measure(item.stored);
    if (entries === null || !isDeepStrictEqual(entries, item.entries)
      || identityOf({ directory: 1, entries }) !== item.identity) return false;
    checked.add(item.path);
  }
  return [...expected].every(([name, optional]) => optional || checked.has(name));
}

// Older executors can omit a capture. Check the bytes whenever a capture is present.
function validCapturedOutput(root, report) {
  if (!Object.hasOwn(report, 'captured_output')) return true;
  const capture = report.captured_output;
  return isObject(capture) && typeof capture.path === 'string' && typeof capture.identity === 'string'
    && Object.keys(capture).every((key) => ['path', 'identity', 'name'].includes(key))
    && (!Object.hasOwn(capture, 'name') || (typeof capture.name === 'string'
      && capture.name.length > 0 && capture.name.length <= 1024 && [...capture.name].length <= 512))
    && checkPath(Buffer.from(capture.path)).accepted && isRegularFile(root, capture.path, Infinity)
    && fileIdentity(root, capture.path, Infinity) === capture.identity;
}

// The ends of a run that was cut short, in the protocol's words, each of them the host's reason.
const CUT_SHORT = ['timed-out', 'cancelled', 'limit-exceeded'];

// How a report ends the check, as `{verdict, reason}` with the host's reason (decision 0080),
// or null if the run exited as it was described and the provider is to be told. `report` is
// null when the executor gave none that can be read.
async function reportEnding(report, run, reader = null, root = '.') {
  const error = (reason) => ({ verdict: 'error', reason });
  if (!isObject(report)) return error('run-report-mismatch');
  if (report.end === 'unavailable') return { verdict: 'unavailable', reason: 'executor-unavailable' };
  if (CUT_SHORT.includes(report.end)) return error(report.end);
  if (report.end !== 'exited') return error('run-report-mismatch');
  if (identityOf(report.platform === undefined ? null : report.platform) !== identityOf(run.platform)) return error('run-report-mismatch');
  if (!sameTools(report.tools_ran, run.tools)) return error('run-report-mismatch');
  if (!await validOutputDirectories(run, report, reader) || !validCapturedOutput(root, report)) return error('run-output-mismatch');
  return null;
}

// A report read strictly, as messages are read: the first line, ended by a line feed
// alone, holding one object; or null. A carriage return before the line feed, an empty
// first line or no line feed at all is no report.
function readReport(bytes) {
  const end = bytes.indexOf(0x0a);
  if (end <= 0) return null;
  const line = bytes.subarray(0, end);
  if (line[line.length - 1] === 0x0d || (line.length >= 3 && line[0] === 0xef && line[1] === 0xbb && line[2] === 0xbf)) return null;
  let text;
  try {
    text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(line);
  } catch (error) {
    return null;
  }
  const read = strictJson.read(text, { maxDepth: MAX_DEPTH });
  if (read.refused !== undefined || !(read.value instanceof Map)) return null;
  return plain(read.value);
}

// Reads an executor's standard output up to and including its first line feed, and no
// further than MAX_REPORT_BYTES of it, the line feed counted (issue 211). What follows the
// line feed is read and dropped. If no line feed comes within the cap, nothing is kept,
// `onOver` is called once, and the rest is dropped as it comes: the caller ends the
// executor. `first()` is what was kept (the first line with its line feed, or what came of
// it), `over()` whether the cap was passed.
function firstLineReader(stream, onOver = () => {}) {
  const kept = [];
  let size = 0;
  let state = 'reading'; // then 'line' once the line feed came, or 'over'
  stream.on('data', (data) => {
    if (state !== 'reading') return;
    const at = data.indexOf(0x0a);
    const take = at < 0 ? data.length : at + 1;
    // Without a line feed in hand, the cap's last byte must still be free for one.
    const room = at < 0 ? MAX_REPORT_BYTES - 1 : MAX_REPORT_BYTES;
    if (size + take > room) {
      state = 'over';
      kept.length = 0;
      onOver();
      return;
    }
    kept.push(take === data.length ? data : data.subarray(0, take));
    size += take;
    if (at >= 0) state = 'line';
  });
  return { first: () => Buffer.concat(kept), over: () => state === 'over' };
}

function executorWait(run) {
  const wall = isObject(run.limits) ? run.limits.wall_ms : undefined;
  return Number.isSafeInteger(wall) && wall > 0 ? Math.min(wall + EXECUTOR_MARGIN_MS, EXECUTOR_MOST_MS) : EXECUTOR_MOST_MS;
}

// Gives one run to the executor and returns { report, ended }: its report, or null, and
// how its teardown went (processes.endTree). Every process the executor started is ended
// once it has answered, or once the host stops waiting.
async function execute(executor, root, asked) {
  const child = processes.start(executor, root);
  let overflowed;
  const over = new Promise((resolve) => {
    overflowed = () => resolve('over');
  });
  const output = firstLineReader(child.stdout, () => overflowed());
  child.stderr.on('data', () => {});
  const ended = new Promise((resolve) => child.stdout.once('close', resolve));
  child.stdin.end(`${JSON.stringify(asked)}\n`);
  let timer;
  const stopped = new Promise((resolve) => {
    timer = setTimeout(() => resolve('timed-out'), executorWait(asked.run));
  });
  // An output past the cap is not read further: the executor is ended at once.
  const how = await Promise.race([child.exited.then(() => 'exited'), stopped, over]);
  clearTimeout(timer);
  if (how === 'exited') await Promise.race([ended, over, processes.pause(1000)]);
  const torn = await processes.endTree(child);
  const reportOf = () => {
    if (output.over()) return null;
    if (how === 'timed-out') return { end: 'timed-out' };
    if (child.exitCode !== 0) return null;
    return readReport(output.first());
  };
  return { report: reportOf(), ended: torn };
}

async function converse(wire, request, reader) {
  const deadline = request.deadline_ms;
  const waitFor = () => wire.next(performance.now() + deadline);
  const send = (message) => wire.send(message, performance.now() + deadline);
  const helloSent = await send({ type: 'hello', protocol: [PROTOCOL], limits: { max_line_bytes: MAX_LINE_BYTES, deadline_ms: deadline }, echo: ECHO });
  if (helloSent !== null) return refused(helloSent);
  const opening = await waitFor();
  if (opening.reason !== undefined) return refused(opening.reason);
  const hello = opening.message;
  if (hello.type !== 'manifest' || hello.echo !== ECHO) return refused('bad-manifest');
  const badManifest = rules.manifestProblem(hello.manifest);
  if (badManifest !== null) return refused(badManifest);
  const check = {
    platform: request.platform,
    declared: rules.declaredTools(hello.manifest),
    given: new Map(request.tools.map((tool) => [tool.name, tool.digest])),
    inputs: new Map(request.inputs.map((input) => [input.path, input.identity])),
    named: namedFiles(request.obligation),
    runs: 0,
    ceiling: rules.ceilingOf(hello.manifest),
    isRegularFile: (relative) => isRegularFile(request.root, relative),
    identityOf: (relative) => fileIdentity(request.root, relative),
  };
  const checkKey = identityOf({ obligation: request.obligation, inputs: request.inputs });
  let sent = 1;
  const startId = String(sent);
  const startSent = await send({ type: 'request', id: startId, deadline_ms: deadline, capability: 'obligation.check',
    body: { op: 'start', obligation: request.obligation, inputs: request.inputs, tools: request.tools, platform: request.platform } });
  if (startSent !== null) return refused(startSent);
  for (;;) {
    const answer = await waitFor();
    if (answer.reason !== undefined) return refused(answer.reason);
    const wrong = answerProblem(answer.message, String(sent));
    if (wrong !== null) return refused(wrong);
    const body = isObject(answer.message.body) ? answer.message.body : {};
    const shape = shapeProblem(body);
    if (shape !== null) return refused(shape);
    if ('final' in body) {
      const problem = rules.finalProblem(body.final, check);
      return problem === null ? decided(body.final) : refused(problem);
    }
    const problem = rules.runProblem(body.next, check);
    if (problem !== null) return refused(problem);
    check.runs += 1;
    const number = check.runs;
    const { report, ended } = await execute(request.executor, request.root, { number, run_key: runKey(checkKey, number, body.next), run: body.next });
    // An executor not confirmed gone ends the check here, the provider not asked.
    if (!processes.confirmed(ended)) return teardown();
    const ending = await reportEnding(report, body.next, reader, request.root);
    if (ending !== null) return verdict(ending.verdict);
    sent += 1;
    const resultSent = await send({ type: 'request', id: String(sent), deadline_ms: deadline, capability: 'obligation.check',
      body: { op: 'run.result', check: startId, run: number, report } });
    if (resultSent !== null) return refused(resultSent);
  }
}

async function runCheck(request) {
  const badInput = rules.inputProblem(request);
  if (badInput !== null) return refused(badInput);
  const given = new Set(request.inputs.map((input) => input.path));
  if (!namedFiles(request.obligation).every((file) => given.has(file))) return refused('unknown-file');
  const reader = request.output_reader === undefined ? null : await openOutputReader(request.output_reader, request.root);
  if (request.output_reader !== undefined && reader === null) return refused('output-reader-not-ready');
  let answer;
  let providerEnded;
  let readerEnded = { confirmed: true };
  try {
    const child = processes.start(request.provider, request.root);
    const wire = new Wire(child, { maxLine: MAX_LINE_BYTES, maxLog: MAX_LOG_BYTES, strict: true });
    try {
      answer = await converse(wire, request, reader);
    } finally {
      wire.post({ type: 'shutdown' });
      wire.close();
      await Promise.race([child.exited, processes.pause(1000)]);
      providerEnded = await processes.endTree(child);
    }
  } finally {
    if (reader !== null) readerEnded = await reader.close();
  }
  // A verdict stands only if every process the check started is confirmed gone; a
  // refusal already reached stands whatever the teardown.
  if (answer.outcome === 'verdict' && !(processes.confirmed(providerEnded) && processes.confirmed(readerEnded))) return teardown();
  return answer;
}

module.exports = { runCheck, runKey, reportEnding, openOutputReader, answerProblem, shapeProblem, readReport, firstLineReader, isRegularFile, executorWait, fileIdentity, namedFiles };
