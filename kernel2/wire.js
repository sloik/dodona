'use strict';
// Reading and writing provider messages (protocol/README.md, "Framing";
// conformance/README.md, "Reading" and "Reading in a check").
//
// One message per line, ended by a single line feed. A line is checked, in this
// order: longer than the limit is `too-long` (found while it arrives, so it is never
// held whole); a carriage return before the line feed or a byte-order mark is
// `framing`; bytes that are not UTF-8 are `encoding`; text that is not one JSON
// object with a string `type` is `malformed`. Read strictly, as in a check, a
// repeated key at any depth is `duplicate-key`; a number with a fraction or an
// exponent, or an integer beyond 2^53 - 1, is `not-an-integer`; half of a UTF-16
// pair is `encoding`; and, judged after the line is read whole, nesting deeper than
// 64 is `too-deep`. The provider closing its output is `closed`; a wait, or a send,
// that outlasts its deadline is `deadline`.
//
// Standard error is read all the time; only the first `maxLog` bytes are kept.

const strictJson = require('./strict-json');
const { plain } = require('./plain');

const MAX_DEPTH = 64;
// How much a provider may have written ahead of what the host has read: complete lines
// waiting are kept up to this many, or this many bytes, and then its output is paused
// until the host reads, so a provider that writes while the host waits for an executor
// (up to a day) cannot fill memory (issue 211). Nothing is dropped: the lines are read
// in order once the host asks for them, and a provider that sent them unasked is still
// found out (hasMore).
const QUEUE_MOST_LINES = 64;
const QUEUE_MOST_BYTES = 16 * 1048576;
const BOM = Buffer.from([0xef, 0xbb, 0xbf]);

// What a strict reading refuses, as the reason a host reports.
const STRICT_REASONS = {
  'not-json': 'malformed',
  'duplicate-key': 'duplicate-key',
  'not-an-integer': 'not-an-integer',
  'integer-out-of-range': 'not-an-integer',
  'invalid-string': 'encoding',
  'too-deep': 'too-deep',
};

function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

// One complete line, without its line feed, to { message } or { reason }.
function parseLine(line, strict) {
  if (line.length > 0 && line[line.length - 1] === 0x0d) return { reason: 'framing' };
  if (line.subarray(0, 3).equals(BOM)) return { reason: 'framing' };
  let text;
  try {
    text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(line);
  } catch (error) {
    return { reason: 'encoding' };
  }
  let message;
  if (strict) {
    const read = strictJson.read(text, { maxDepth: MAX_DEPTH });
    if (read.refused !== undefined) return { reason: STRICT_REASONS[read.refused] };
    if (!(read.value instanceof Map)) return { reason: 'malformed' };
    message = plain(read.value);
  } else {
    try {
      message = JSON.parse(text);
    } catch (error) {
      return { reason: 'malformed' };
    }
  }
  if (!isObject(message) || typeof message.type !== 'string') return { reason: 'malformed' };
  return { message };
}

class Wire {
  constructor(child, { maxLine, maxLog, strict }) {
    this.child = child;
    this.maxLine = maxLine;
    this.maxLog = maxLog;
    this.strict = strict;
    this.partial = [];
    this.partialBytes = 0;
    this.items = []; // complete lines, or { reason } for a line found too long
    this.itemBytes = 0; // the bytes of the lines in `items`
    this.paused = false; // the provider's output is paused while `items` is full
    this.stopped = false; // after a line too long nothing more is taken
    this.ended = false;
    this.closed = false;
    this.waiters = [];
    this.log = [];
    this.logKept = 0;
    this.logBytes = 0;
    child.stdout.on('data', (data) => this.take(data));
    child.stdout.on('end', () => {
      this.ended = true;
      this.wake();
    });
    child.stdout.on('close', () => {
      this.ended = true;
      this.wake();
    });
    child.stderr.on('data', (data) => this.keepLog(data));
  }

  keepLog(data) {
    this.logBytes += data.length;
    const room = this.maxLog - this.logKept;
    if (room > 0) {
      const kept = data.subarray(0, room);
      this.log.push(kept);
      this.logKept += kept.length;
    }
  }

  take(data) {
    if (this.stopped) return;
    let from = 0;
    while (from < data.length) {
      const end = data.indexOf(0x0a, from);
      const piece = data.subarray(from, end === -1 ? data.length : end);
      if (this.partialBytes + piece.length > this.maxLine) {
        this.items.push({ reason: 'too-long' });
        this.stopped = true;
        this.partial = [];
        this.partialBytes = 0;
        break;
      }
      if (end === -1) {
        this.partial.push(piece);
        this.partialBytes += piece.length;
        break;
      }
      const line = Buffer.concat([...this.partial, piece]);
      this.items.push({ line });
      this.itemBytes += line.length;
      this.partial = [];
      this.partialBytes = 0;
      from = end + 1;
    }
    if (!this.paused && this.full()) {
      this.paused = true;
      this.child.stdout.pause();
    }
    this.wake();
  }

  // True when as much is waiting to be read as the host keeps.
  full() {
    return this.items.length >= QUEUE_MOST_LINES || this.itemBytes >= QUEUE_MOST_BYTES;
  }

  wake() {
    const waiters = this.waiters;
    this.waiters = [];
    for (const resolve of waiters) resolve();
  }

  // Resolves at the next change, or at `until` (a performance.now() time), whichever is first.
  change(until) {
    return new Promise((resolve) => {
      const timer = setTimeout(resolve, Math.max(0, Math.min(until - performance.now(), 2147483647)));
      this.waiters.push(() => {
        clearTimeout(timer);
        resolve();
      });
    });
  }

  // The next message, to { message } or { reason }. `until` is a performance.now() time.
  async next(until) {
    for (;;) {
      if (this.items.length > 0) {
        const item = this.items.shift();
        if (item.line !== undefined) this.itemBytes -= item.line.length;
        if (this.paused && !this.full()) {
          this.paused = false;
          this.child.stdout.resume();
        }
        return item.reason !== undefined ? { reason: item.reason } : parseLine(item.line, this.strict);
      }
      if (this.ended) return { reason: 'closed' };
      if (performance.now() >= until) return { reason: 'deadline' };
      await this.change(until);
    }
  }

  // True when the provider has written anything not yet read.
  hasMore() {
    return this.items.length > 0 || this.partialBytes > 0;
  }

  // Sends one message. Resolves to null once the provider has taken it all, or to
  // `deadline` if it has not by `until`, or `too-long` before writing an oversized
  // run result. A provider that has gone is left to reading.
  async send(message, until = Infinity, onWrite = null) {
    if (this.closed) return null;
    let line;
    try {
      line = JSON.stringify(message);
    } catch (error) {
      return null;
    }
    if (message.body?.op === 'run.result' && Buffer.byteLength(line) > this.maxLine) return 'too-long';
    return this.sendBytes(`${line}\n`, until, onWrite);
  }

  async sendBytes(bytes, until, onWrite = null) {
    if (this.closed) return null;
    let accepted;
    try {
      accepted = this.child.stdin.write(bytes);
    } catch (error) {
      return null;
    }
    onWrite?.();
    if (accepted || this.child.stdin.destroyed) return null;
    const drained = await new Promise((resolve) => {
      const done = (value) => {
        clearTimeout(timer);
        this.child.stdin.off('drain', onDrain);
        this.child.stdin.off('close', onDrain);
        resolve(value);
      };
      const onDrain = () => done(true);
      const timer = setTimeout(() => done(false), Math.max(0, Math.min(until - performance.now(), 2147483647)));
      this.child.stdin.on('drain', onDrain);
      this.child.stdin.on('close', onDrain);
    });
    return drained ? null : 'deadline';
  }

  // Sends without waiting: for shutdown, after which the provider is ended anyway.
  post(message) {
    if (this.closed) return;
    try {
      this.child.stdin.write(`${JSON.stringify(message)}\n`);
    } catch (error) {
      // the provider has gone
    }
  }

  close() {
    this.closed = true;
    try {
      this.child.stdin.end();
    } catch (error) {
      // already closed
    }
  }

  logSummary() {
    return { log_bytes: this.logBytes, log_truncated: this.logBytes > this.maxLog };
  }
}

module.exports = { Wire, parseLine, isObject, MAX_DEPTH, QUEUE_MOST_LINES };
