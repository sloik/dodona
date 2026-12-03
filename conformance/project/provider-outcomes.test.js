'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');

test('each provider fixture meets its declared outcome on each applicable platform', () => {
  const basis = JSON.parse(readFileSync('evidence/source.json'));
  const catalogue = JSON.parse(readFileSync('evidence/providers/catalog.json'));
  assert.equal(catalogue.commit, basis.commit);
  assert.deepEqual(Object.keys(catalogue.platforms).sort(), ['linux', 'macos', 'windows']);

  for (const [platform, expected] of Object.entries(catalogue.platforms)) {
    assert.deepEqual(Object.keys(expected).sort(), ['check', 'session']);
    for (const [suite, { lines, footer, faults, controls }] of Object.entries(expected)) {
      assert.ok(faults > 0 && controls > 0);
      assert.equal(faults + controls, footer.matched);
      assert.equal(footer.cases, lines.length);
      assert.equal(lines.filter((line) => line.startsWith('match    ')).length, footer.matched);
      for (const engine of ['reference', 'rust', 'javascript']) {
        const label = `${platform}/${engine}-${suite}`;
        const log = readFileSync(`evidence/providers/${label}.log`, 'utf8');
        assert.ok(log.endsWith('\n'), `${label} is missing the complete footer line`);
        const [source, ...rest] = log.replace(/\r\n/gu, '\n').slice(0, -1).split('\n');
        assert.equal(source, `source ${basis.commit} ${platform} ${engine} ${suite}`, `${label} names a different producer or checkout`);
        const observed = JSON.parse(rest.pop());
        assert.deepEqual(observed, footer, `${label} has an incomplete or wrong tally`);
        assert.deepEqual(rest, lines, `${label} did not match the declared case names and dispositions`);
      }
    }
  }
});
