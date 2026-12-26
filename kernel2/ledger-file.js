'use strict';
// The ledger on disk (protocol/ledger.md, "Appending"): lock, read, cut a torn
// tail, write, flush to disk, unlock. Works the same on macOS, Linux and Windows.

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const processes = require('./processes');
const { Wire } = require('./wire');
const ledger = require('./ledger');
const { identityOf } = require('./identity');
const { latestExplanation } = require('./status');

// Errors that mean "the lock is held (or Windows is busy with it)", so try again.
const BUSY = ['EEXIST', 'EPERM', 'EACCES', 'EBUSY'];
// Of those, the permission failures: on some systems a lock being removed by another
// kernel gives one, and so does a folder that cannot be written.
const DENIED = ['EPERM', 'EACCES'];

function pause(milliseconds) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, milliseconds);
}

// True if one failed attempt saw the lock held: it already existed, or, after a
// permission failure, a lock file is there.
function seenHeld(error, lockPath) {
  if (!DENIED.includes(error.code)) return true;
  return fs.existsSync(lockPath);
}

// True if the lock's folder takes another new file, which is removed again. A lock that Windows
// is just removing refuses its name and cannot be seen (issue 255): this tells it apart from a
// folder that cannot be written.
function takesANewFile(lockPath, io) {
  const probe = path.join(path.dirname(lockPath), `.dodona-${process.pid}-${process.hrtime.bigint()}`);
  let descriptor;
  try {
    descriptor = io.openSync(probe, 'wx');
  } catch {
    return false;
  }
  try {
    releaseLock(descriptor, probe);
  } catch {
    // The folder took the file, which is the answer; one that cannot be removed does no harm.
  }
  return true;
}

// Creates the lock file exclusively, retrying until `waitMs` has passed.
// Returns { descriptor }, or, once the wait is spent, { refused: 'locked' } if the lock was
// seen held at any attempt or its folder takes another new file, and { refused: 'not-writable' }
// if every attempt failed with a permission error, no lock was ever seen and the folder takes no
// other file either: it cannot be written, which no waiting clears (protocol/ledger.md, step 1;
// issue 209). `io` is node:fs unless a test gives another.
function takeLock(lockPath, waitMs, io = fs) {
  const deadline = Date.now() + waitMs;
  let held = false;
  for (;;) {
    try {
      return { descriptor: io.openSync(lockPath, 'wx') };
    } catch (error) {
      if (!BUSY.includes(error.code)) throw error;
      if (seenHeld(error, lockPath)) held = true;
    }
    if (!held && Date.now() >= deadline) held = takesANewFile(lockPath, io);
    if (Date.now() >= deadline) return { refused: held ? 'locked' : 'not-writable' };
    pause(5);
  }
}

// Removes the lock file. Windows may briefly refuse, so try a few times.
function releaseLock(descriptor, lockPath) {
  fs.closeSync(descriptor);
  for (let attempt = 0; ; attempt += 1) {
    try {
      fs.unlinkSync(lockPath);
      return;
    } catch (error) {
      if (attempt >= 50 || !BUSY.includes(error.code)) throw error;
      pause(10);
    }
  }
}

function readBytes(path) {
  try {
    return fs.readFileSync(path);
  } catch (error) {
    if (error.code === 'ENOENT') return Buffer.alloc(0);
    throw error;
  }
}

// Opens `path`, cuts it to `truncateTo` when given, writes all of `bytes` (at `truncateTo`, or
// where the file's flag puts them) and flushes it to disk. A write can come back short (a full
// disk, a quota, a file size limit): the rest is written by further writes, and a write that makes
// no progress throws, so nothing is taken as written that is not. `io` is node:fs unless a test gives another.
function syncedWrite(path, flag, bytes, truncateTo, io = fs) {
  const descriptor = io.openSync(path, flag);
  try {
    if (truncateTo !== undefined) io.ftruncateSync(descriptor, truncateTo);
    let written = 0;
    while (bytes && written < bytes.length) {
      const count = io.writeSync(descriptor, bytes, written, bytes.length - written, truncateTo === undefined ? null : truncateTo + written);
      if (!Number.isSafeInteger(count) || count <= 0) throw new Error(`a write made no progress (${count})`);
      written += count;
    }
    io.fsyncSync(descriptor);
  } finally {
    io.closeSync(descriptor);
  }
}

// { ledger, kind, body, wait_ms } to { appended } or { refused: locked, not-writable, corrupt or bad-request }.
// A result is reported only after the entry behind it has been written (protocol/ledger.md,
// "Appending"): a write that fails, or comes back short and cannot be finished, cuts the file back
// to the whole entries it held and throws, so the command answers nothing and exits other than 0.
function append(request, { io = fs } = {}) {
  // A request with no string kind, no body, or no ledger name is refused and writes nothing.
  if (typeof request.kind !== 'string' || request.kind === '' || request.body === undefined || typeof request.ledger !== 'string') {
    return { refused: 'bad-request' };
  }
  const guarded = Object.hasOwn(request, 'if_previous');
  if (guarded && request.if_previous !== null
    && (typeof request.if_previous !== 'string' || !/^sha256:[0-9a-f]{64}$/.test(request.if_previous))) {
    return { refused: 'bad-request' };
  }
  // A request nested deeper than 64 levels, counted over the whole request with its outermost
  // object at level 1, is refused, wherever the depth lies (issue 210). The entry is the
  // request's kind and body one level down, as they are in the request, so this also keeps
  // out an entry nested deeper than a reader reads (protocol/ledger.md).
  if (ledger.tooDeep(request)) return { refused: 'bad-request' };
  try {
    ledger.encodeEntry({ previous: null, kind: request.kind, body: request.body });
  } catch (error) {
    return { refused: 'bad-request' };
  }
  const path = request.ledger;
  const waitMs = Number(request.wait_ms) || 0;
  const lockPath = `${path}.lock`;
  const taken = takeLock(lockPath, waitMs);
  if (taken.refused !== undefined) return { refused: taken.refused };
  const lock = taken.descriptor;
  try {
    const read = ledger.readLedger(readBytes(path));
    if (read.refused) return { refused: 'corrupt' };
    if (guarded && (read.torn || read.last !== request.if_previous)) return { refused: 'changed' };
    const entry = ledger.encodeEntry({ previous: read.last, kind: request.kind, body: request.body });
    if (read.torn) syncedWrite(path, 'r+', null, read.keep);
    try {
      syncedWrite(path, 'a', entry.line, undefined, io);
    } catch (failure) {
      try {
        syncedWrite(path, 'r+', null, read.keep, io);
      } catch (undo) {
        throw new Error(`the entry was not written (${failure.message}), and the ledger could not be cut back: ${undo.message}`, { cause: undo });
      }
      throw new Error(`the entry was not written: ${failure.message}`, { cause: failure });
    }
    return { appended: entry.identity };
  } finally {
    releaseLock(lock, lockPath);
  }
}

// Writes `bytes` at `at` and on, as many writes as it takes: a write that makes no
// progress fails. Throws on any failure.
function writeWhole(io, descriptor, bytes, at) {
  let done = 0;
  while (done < bytes.length) {
    const wrote = io.writeSync(descriptor, bytes, done, bytes.length - done, at + done);
    if (!Number.isSafeInteger(wrote) || wrote <= 0) throw new Error(`a write made no progress (${wrote})`);
    done += wrote;
  }
}

// Several entries, [{kind, body}], appended in order under one lock, as one write: the
// folders on the way made, the lock taken (waited for up to `waitMs`), `check()` asked
// again under the lock (a reason it gives refuses, before the ledger is read), an ending
// cut short cut off, each entry chained to the one before it, every byte written at its
// place and the file flushed to disk, the lock released. If cutting, writing or flushing
// fails, the file is cut back to the whole entries it held and flushed again under the
// same lock, so a refused append leaves none of its entries; `rolled_back` says whether
// that was done. { appended: [identities] }, or { refused: 'locked', 'not-writable', 'corrupt', 'unsafe'
// or 'not-written', detail, rolled_back }. An entry that cannot be encoded throws before
// anything is written. `io` is node:fs unless a test gives another.
//
// Where the cleanup ends: the lock is released last. If that fails, the answer is
// { refused: 'not-unlocked', detail, held }, where `held` is what was done under the lock
// (an append whose entries are written and flushed, or a refusal with its rolled_back),
// as far as it was seen; nothing further is undone, and the lock file may remain.
function appendAll(path, entries, waitMs, { check = () => null, io = fs, release = releaseLock } = {}) {
  fs.mkdirSync(require('node:path').dirname(path), { recursive: true });
  const lockPath = `${path}.lock`;
  const taken = takeLock(lockPath, waitMs);
  if (taken.refused !== undefined) return { refused: taken.refused };
  const held = taken.descriptor;
  let done;
  try {
    done = appendHeld(path, entries, check, io);
  } catch (failure) {
    try {
      release(held, lockPath);
    } catch (unlock) {
      failure.message = `${failure.message}; and the lock not released: ${unlock.message}`;
    }
    throw failure;
  }
  try {
    release(held, lockPath);
  } catch (unlock) {
    return { refused: 'not-unlocked', detail: unlock.message, held: done };
  }
  return done;
}

function appendHeld(path, entries, check, io) {
  {
    const unsafe = check();
    if (unsafe !== null) return { refused: 'unsafe', detail: unsafe };
    const before = ledger.readLedger(readBytes(path));
    if (before.refused !== undefined) return { refused: 'corrupt' };
    const { bytes, identities } = pack(before, entries);
    if (bytes.length === 0) return { appended: identities };
    const whole = before.keep;
    const descriptor = io.openSync(path, fs.constants.O_RDWR | fs.constants.O_CREAT);
    try {
      try {
        if (before.torn === true) io.ftruncateSync(descriptor, whole);
        writeWhole(io, descriptor, bytes, whole);
        io.fsyncSync(descriptor);
        return { appended: identities };
      } catch (failure) {
        try {
          io.ftruncateSync(descriptor, whole);
          io.fsyncSync(descriptor);
        } catch (undo) {
          return { refused: 'not-written', detail: `${failure.message}; and not cut back: ${undo.message}`, rolled_back: false };
        }
        return { refused: 'not-written', detail: failure.message, rolled_back: true };
      }
    } finally {
      io.closeSync(descriptor);
    }
  }
}

// Whether the last entry that says why this check has no answer says the same, so that a
// repeat would tell nothing new (decision 0080). The ledger read is the one that is held.
function alreadySaid(before, kind, body) {
  const last = latestExplanation(before.entries, body.obligation, body.preimage, body);
  return last?.kind === kind && ['outcome', 'reason', 'by'].every((field) => last.body[field] === body[field]);
}

function pack(before, entries) {
  const lines = [];
  const identities = [];
  let previous = before.last;
  let retained;
  for (const { kind, body } of entries) {
    if (kind === 'sample-assignment') {
      retained ??= new Set(before.entries.filter((entry) => entry.kind === 'sample-assignment').map((entry) => identityOf(entry.body)));
      const key = identityOf(body);
      if (retained.has(key)) continue;
      retained.add(key);
    }
    if ((kind === 'undecided' || kind === 'unsupported') && alreadySaid(before, kind, body)) continue;
    const entry = ledger.encodeEntry({ previous, kind, body });
    lines.push(entry.line);
    identities.push(entry.identity);
    previous = entry.identity;
  }
  return { bytes: Buffer.concat(lines), identities };
}

// The configured worker owns the lock and disk write. The host checks and packs
// against the same snapshot before sending a commit and ending its input. The writer
// and everything it started are then ended, always. A writer whose teardown cannot be
// confirmed (decision 0051) turns a confirmed append into { refused: 'teardown', detail,
// written }, `written` the append, since what it confirmed appended stays; a refusal the
// writer had reached already stands as it is.
async function appendRecoverable(root, relative, command, deadline, entries, waitMs, check) {
  const child = processes.start(command, root);
  let written;
  let ended;
  try {
    written = await talkToWriter(child, root, relative, deadline, entries, waitMs, check);
  } finally {
    await Promise.race([child.exited, processes.pause(100)]);
    ended = await processes.endTree(child);
  }
  if (written.refused === undefined && !processes.confirmed(ended)) {
    return { refused: 'teardown', detail: `the ledger writer could not be confirmed gone (${ended && ended.why}: ${ended && ended.detail})`, written };
  }
  return written;
}

async function talkToWriter(child, root, relative, deadline, entries, waitMs, check) {
  const wire = new Wire(child, { maxLine: 4096, maxLog: 0, strict: true });
  const unconfirmed = { refused: 'unconfirmed', detail: 'the ledger writer did not confirm the append' };
  try {
    const openUntil = performance.now() + waitMs + deadline;
    await wire.send({ type: 'open', ledger: relative, wait_ms: waitMs }, openUntil);
    const opened = await wire.next(openUntil);
    if (opened.message?.type === 'busy') return { refused: 'locked' };
    if (opened.message?.type !== 'held') {
      return { refused: 'not-written', detail: opened.message?.reason ?? opened.reason ?? 'unexpected writer reply' };
    }
    const unsafe = check();
    if (unsafe !== null) return { refused: 'unsafe', detail: unsafe };
    const data = readBytes(path.join(root, relative));
    const snapshot = `sha256:${crypto.createHash('sha256').update(data).digest('hex')}`;
    if (opened.message.snapshot !== snapshot) return { refused: 'not-written', detail: 'ledger snapshot changed' };
    const before = ledger.readLedger(data);
    if (before.refused !== undefined) return { refused: 'corrupt' };
    const { bytes, identities } = pack(before, entries);
    if (bytes.length === 0) return { appended: identities };
    const commitUntil = performance.now() + deadline;
    if (await wire.send({ type: 'commit', snapshot, bytes: bytes.length }, commitUntil)) return unconfirmed;
    if (await wire.sendBytes(bytes, commitUntil)) return unconfirmed;
    wire.close();
    const { message } = await wire.next(commitUntil);
    if (message?.type === 'committed' && Object.keys(message).length === 1) return { appended: identities };
    if (message?.type === 'refused' && typeof message.reason === 'string' && message.reason !== 'unconfirmed') {
      return { refused: 'not-written', detail: message.reason };
    }
    return unconfirmed;
  } finally {
    wire.close();
  }
}

// { ledger } to { entries, torn } or { refused, at }.
function read(request) {
  const result = ledger.readLedger(readBytes(request.ledger));
  if (result.refused) return { refused: 'corrupt', at: result.at };
  return { entries: result.entries, torn: result.torn };
}

module.exports = { append, appendAll, appendRecoverable, read, takeLock };
