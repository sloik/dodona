const test = require('node:test');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const read = (name) => readFileSync(join(__dirname, name));
const json = (name) => JSON.parse(read(name));
const digest = (name) => 'sha256:' + createHash('sha256').update(read(name)).digest('hex');

test('both kernels derive every protected intent status', () => {
  const expected = json('expected.json');
  const rust = json('rust.json');
  const javascript = json('javascript.json');
  assert.deepEqual(rust, javascript);
  assert.equal(digest('policy.toml'), expected.policy);
  assert.equal(rust.policy_source, `policy.toml at ${expected.commit} (${expected.policy})`);
  assert.equal(digest('model.ledger'), expected.ledger);
  assert.equal(rust.ledger.torn, false);
  assert.deepEqual(Object.keys(rust.report.intents).sort(), expected.intents);
  assert.deepEqual(Object.keys(rust.coverage.intents).sort(), expected.intents);
  assert.deepEqual(Object.keys(rust.report.obligations).sort(), expected.obligations);
  for (const obligation of Object.values(rust.report.obligations)) {
    assert.equal(obligation.status, 'passed');
  }
});
