'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { inventory, suites } = require('./vector-inventory.js');

test('both kernels match the committed vectors on Linux and macOS', () => {
  const { commit } = JSON.parse(readFileSync('evidence/source.json'));
  assert.match(commit, /^[a-f0-9]{40}(?:[a-f0-9]{24})?$/u);
  for (const suite of Object.keys(suites)) {
    const { count, digest } = inventory(suite);
    const expected = { vectors: count, matched: count, all_matched: true, unfinished: 0, rejected: [] };
    for (const platform of ['linux', 'macos']) {
      for (const kernel of ['rust', 'javascript']) {
        const name = `${platform}/${kernel}-${suite}.log`;
        const raw = readFileSync(`evidence/vectors/${name}`, 'utf8');
        assert.ok(raw.endsWith('\n'), `${name} is missing the complete footer line`);
        const [header, result, ...extra] = raw.slice(0, -1).split(/\r?\n/u);
        assert.equal(extra.length, 0, `${name} has additional results`);
        assert.deepEqual(JSON.parse(header), { commit, platform, kernel, suite, vectors: digest },
          `${name} names a different checkout, vector file or producer`);
        assert.deepEqual(JSON.parse(result), expected, `${name} did not match every vector`);
      }
    }
  }
});
