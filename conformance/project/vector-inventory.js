'use strict';

const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const suites = {
  canonical: ['canonical.json', ['accept', 'reject']],
  path: ['paths.json', ['accept', 'reject', 'reject_bytes', 'collisions']],
};

function readVectorInput(path, encoding) {
  return readFileSync(join(__dirname, '..', '..', path), encoding);
}

function inventory(suite) {
  const [file, groups] = suites[suite];
  const raw = readVectorInput(`conformance/vectors/${file}`);
  const vectors = JSON.parse(raw);
  let count = 0;
  for (const group of groups) {
    const cases = vectors[group];
    assert.ok(Array.isArray(cases) && cases.length > 0, `${suite} vector group ${group} is empty`);
    count += cases.length;
  }
  return { count, digest: `sha256:${createHash('sha256').update(raw).digest('hex')}` };
}

module.exports = { inventory, readVectorInput, suites };
