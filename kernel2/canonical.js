'use strict';
// The canonical encoding (protocol/canonical-encoding.md): RFC 8785 restricted
// to integers. `canonicalize` is a pure function from text to a decision.

const crypto = require('node:crypto');
const strictJson = require('./strict-json');

// Compares two strings as sequences of UTF-16 code units. JavaScript's own
// string comparison does exactly that; it is written out to make the rule visible.
function compareUnits(a, b) {
  const length = Math.min(a.length, b.length);
  for (let i = 0; i < length; i += 1) {
    const difference = a.charCodeAt(i) - b.charCodeAt(i);
    if (difference !== 0) return difference;
  }
  return a.length - b.length;
}

// Whether a list of strings is sorted as the encoding sorts keys, and holds each only once.
function isSortedSet(list) {
  return list.every((item, at) => at === 0 || compareUnits(list[at - 1], item) < 0);
}

const SHORT_ESCAPES = { 0x08: '\\b', 0x09: '\\t', 0x0a: '\\n', 0x0c: '\\f', 0x0d: '\\r', 0x22: '\\"', 0x5c: '\\\\' };

function encodeString(text) {
  let out = '"';
  for (const character of text) {
    const code = character.codePointAt(0);
    if (SHORT_ESCAPES[code] !== undefined) out += SHORT_ESCAPES[code];
    else if (code < 0x20) out += `\\u${code.toString(16).padStart(4, '0')}`;
    else out += character;
  }
  return `${out}"`;
}

// The canonical text of a value the strict reader returned. Containers are written with a
// stack of their own, not by recursion, so a value of any depth is written whole and the
// command that asked for it decides what to do with the depth (issue 210).
function encode(value) {
  const out = [];
  // Each frame: the members still to write, as [key or null, value], and where it is.
  const stack = [];
  const open = (member) => {
    if (Array.isArray(member)) {
      out.push('[');
      stack.push({ close: ']', members: member.map((item) => [null, item]), next: 0 });
      return;
    }
    if (member instanceof Map) {
      out.push('{');
      const keys = [...member.keys()].sort(compareUnits);
      stack.push({ close: '}', members: keys.map((key) => [key, member.get(key)]), next: 0 });
      return;
    }
    if (member === null) out.push('null');
    else if (member === true) out.push('true');
    else if (member === false) out.push('false');
    else if (typeof member === 'bigint') out.push(member.toString());
    else out.push(encodeString(member));
  };
  open(value);
  while (stack.length > 0) {
    const frame = stack[stack.length - 1];
    if (frame.next === frame.members.length) {
      out.push(frame.close);
      stack.pop();
      continue;
    }
    const [key, member] = frame.members[frame.next];
    if (frame.next > 0) out.push(',');
    frame.next += 1;
    if (key !== null) out.push(`${encodeString(key)}:`);
    open(member);
  }
  return out.join('');
}

// Returns { canonical, sha256 } or { refused }. `options.maxDepth`, where given, refuses a
// text nested deeper as `too-deep` (protocol/canonical-encoding.md, rule 8); a command sets
// it, while a value this kernel builds itself is encoded at any depth.
function canonicalize(text, options = {}) {
  const read = strictJson.read(text, options);
  if (read.refused !== undefined) return { refused: read.refused };
  const canonical = encode(read.value);
  const sha256 = crypto.createHash('sha256').update(Buffer.from(canonical, 'utf8')).digest('hex');
  return { canonical, sha256 };
}

module.exports = { canonicalize, compareUnits, isSortedSet, encode };
