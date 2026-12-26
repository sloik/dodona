'use strict';
// A batch-shaped interface to a provider with durable submit and poll operations.

const { identityOf } = require('./identity');
const { checkPath } = require('./paths');
const { Wire, isObject } = require('./wire');
const processes = require('./processes');
const { endSession, openHello, recordOn, Stop, MAX_LINE_BYTES, MAX_LOG_BYTES } = require('./project-status');

const CAPABILITY = 'run.submit';
// A run whose executor could not be reached or did not say how it stands.
const UNREACHABLE = { verdict: 'unavailable', reason: 'executor-unavailable' };

function preparationOf(executor, request, afterLost = null) {
  const binding = { executor, request_identity: identityOf(request) };
  const submissionKey = identityOf(afterLost === null ? binding : { ...binding, after_lost: afterLost });
  return { phase: 'prepared', run_key: request.run_key, ...binding, submission_key: submissionKey };
}

function recover(executor, request, entries) {
  let afterLost = null;
  for (;;) {
    const preparation = preparationOf(executor, request, afterLost);
    const preparedId = identityOf(preparation);
    let prepared = false;
    let handle = null;
    let lost = false;
    for (const { kind, body } of entries) {
      if (kind !== 'submission' || !isObject(body) || body.submission_key !== preparation.submission_key) continue;
      if (identityOf(body) === preparedId) {
        prepared = true;
        continue;
      }
      if (!prepared || typeof body.handle !== 'string' || body.handle.length === 0) continue;
      if (identityOf(body) === identityOf({ ...preparation, phase: 'accepted', handle: body.handle })) {
        if (handle !== null && handle !== body.handle) throw new Stop('bad-submission-ledger', 'one submission has conflicting handles');
        handle = body.handle;
      }
      if (handle !== null && identityOf(body) === identityOf({ ...preparation, phase: 'lost', handle })) lost = true;
    }
    if (!lost) return { preparation, prepared, handle };
    afterLost = preparation.submission_key;
  }
}

async function exchange(wire, deadline, id, body) {
  if (wire.hasMore()) throw new Stop('unexpected', CAPABILITY);
  const sent = await wire.send({ type: 'request', id, deadline_ms: deadline, capability: CAPABILITY, body }, performance.now() + deadline);
  if (sent !== null) throw new Stop(sent, CAPABILITY);
  const received = await wire.next(performance.now() + deadline);
  if (received.reason !== undefined) throw new Stop(received.reason, CAPABILITY);
  const reply = received.message;
  if (reply.id !== id) throw new Stop('wrong-id', CAPABILITY);
  if (reply.type === 'error') {
    if (reply.code === 'unavailable' || reply.code === 'unknown-handle') return null;
    throw new Stop('provider-error', CAPABILITY);
  }
  if (reply.type !== 'result' || reply.capability !== CAPABILITY || !isObject(reply.body)) throw new Stop('unexpected', CAPABILITY);
  return reply.body;
}

function fields(value, required, optional = []) {
  return isObject(value) && required.every((key) => Object.hasOwn(value, key))
    && Object.keys(value).every((key) => required.includes(key) || optional.includes(key));
}

function digest(value) {
  return typeof value === 'string' && /^sha256:[0-9a-f]{64}(?![\s\S])/.test(value);
}

function path(value) {
  return typeof value === 'string' && checkPath(Buffer.from(value)).accepted;
}

function file(value) {
  return fields(value, ['path', 'identity'], ['name']) && path(value.path) && digest(value.identity)
    && (!Object.hasOwn(value, 'name') || (typeof value.name === 'string' && value.name.length > 0 && [...value.name].length <= 512));
}

function output(value) {
  if (value?.directory !== true) return file(value);
  return fields(value, ['directory', 'path', 'stored', 'identity', 'entries'])
    && path(value.path) && path(value.stored) && digest(value.identity)
    && Array.isArray(value.entries) && value.entries.every((entry) => {
      if (entry?.kind === 'file') return fields(entry, ['kind', 'path', 'identity']) && path(entry.path) && digest(entry.identity);
      return entry?.kind === 'directory' && fields(entry, ['kind', 'path']) && path(entry.path);
    });
}

function platform(value) {
  const arches = ['x86_64', 'aarch64'];
  return fields(value, ['arch', 'os'], ['libc', 'emulated_on'])
    && ['linux', 'macos', 'windows'].includes(value.os) && arches.includes(value.arch)
    && (!Object.hasOwn(value, 'libc') || ['gnu', 'musl'].includes(value.libc))
    && (!Object.hasOwn(value, 'emulated_on') || (arches.includes(value.emulated_on) && value.emulated_on !== value.arch));
}

// Keep historical batch reports compatible. Session replies use the current contract.
function finishedReport(value, handle) {
  return fields(value, ['handle', 'end', 'platform', 'tools_ran', 'isolation', 'captured_output', 'outputs'], ['exit_status'])
    && value.handle === handle && ['exited', 'timed-out', 'cancelled', 'limit-exceeded', 'unavailable'].includes(value.end)
    && (Object.hasOwn(value, 'exit_status') ? Number.isSafeInteger(value.exit_status) : value.end !== 'exited')
    && ['enforced', 'best-effort', 'none'].includes(value.isolation) && platform(value.platform)
    && Array.isArray(value.tools_ran) && value.tools_ran.every((tool) => fields(tool, ['name', 'digest'])
      && typeof tool.name === 'string' && digest(tool.digest))
    && file(value.captured_output) && Array.isArray(value.outputs) && value.outputs.every(output);
}

// Each run of the batch, submitted if it was not yet and asked after once. Returns `{each}`: what
// each came to, in the batch's order, as batchReports gives it: `{report}`, or the host's reason
// why there is none (decision 0080).
async function executeResumable(asked, batch, journal, record) {
  const child = processes.start(asked.executor, asked.root);
  if (child.pid === undefined) {
    await child.exited;
    return {};
  }
  const wire = new Wire(child, { maxLine: MAX_LINE_BYTES, maxLog: MAX_LOG_BYTES, strict: true });
  if (record !== null) recordOn(wire, record);
  const deadline = asked.site.deadline_ms;
  const each = [];
  let nextId = 0;
  const ask = (body) => exchange(wire, deadline, String(++nextId), body);
  let ended;
  try {
    const manifest = await openHello(wire, deadline, CAPABILITY);
    if (!manifest.capabilities.some((item) => item.capability === CAPABILITY)) throw new Stop('bad-manifest', CAPABILITY);
    if (manifest['x-run-submit-store'] !== asked.submission_executor) {
      throw new Stop('executor-mismatch', 'the executor opened a different submission store');
    }
    for (const request of batch.runs) {
      const recovered = recover(asked.submission_executor, request, journal.read());
      const { preparation, prepared } = recovered;
      let { handle } = recovered;
      if (!prepared) await journal.append(preparation);
      if (handle === null) {
        const accepted = await ask({ op: 'submit', key: preparation.submission_key, run: request.run });
        if (accepted !== null) {
          if (typeof accepted.handle !== 'string' || accepted.handle.length === 0 || Object.keys(accepted).length !== 1) {
            throw new Stop('unexpected', 'executor acceptance has no usable handle');
          }
          handle = accepted.handle;
          await journal.append({ ...preparation, phase: 'accepted', handle });
        }
      }
      const result = handle === null ? null : await ask({ op: 'poll', handle });
      let ending = UNREACHABLE;
      if (result !== null && result.state === 'lost' && result.handle === handle && Object.keys(result).length === 2) {
        await journal.append({ ...preparation, phase: 'lost', handle });
        ending = { verdict: 'error', reason: 'lost' };
      } else if (result !== null && result.state === 'finished' && Object.keys(result).length === 2 && finishedReport(result.report, handle)) {
        ending = { report: result.report };
      } else if (result !== null && result.state === 'running' && Object.keys(result).length === 1) {
        ending = { verdict: 'unavailable', reason: 'still-running' };
      } else if (result !== null) {
        throw new Stop('unexpected', 'executor poll did not answer for its handle');
      }
      each.push(ending);
    }
  } catch (error) {
    if (!(error instanceof Stop) || !['closed', 'deadline'].includes(error.reason)) throw error;
    while (each.length < batch.runs.length) each.push(UNREACHABLE);
  } finally {
    ended = await endSession(wire, child);
  }
  // An executor not confirmed gone gives every check of the batch `error` (decision 0051).
  if (!processes.confirmed(ended)) return { teardown: true };
  return { each };
}

module.exports = { executeResumable, preparationOf };
