'use strict';

const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const test = require('node:test');

const guide = 'docs/writing-a-provider.md';
const sourcePath = 'evidence/source.json';
const validationPath = 'evidence/guide-validation.json';

function identity(bytes) {
  return `sha256:${crypto.createHash('sha256').update(bytes).digest('hex')}`;
}

function checkValidation(read, schemas) {
  const sourceBytes = read(sourcePath);
  const source = JSON.parse(sourceBytes);
  const report = JSON.parse(read(validationPath));
  assert.match(source.commit, /^[a-f0-9]{40}$/);
  assert.equal(source.validator, 'jsonschema==4.26.0');
  assert.deepEqual(Object.keys(source.inputs).sort(), [guide, ...schemas].sort());
  assert.ok(schemas.includes('protocol/messages.schema.json'), 'the wire schema must be in the validated inventory');
  for (const [path, digest] of Object.entries(source.inputs)) {
    assert.equal(identity(read(path)), digest, `validated bytes changed for ${path}`);
  }
  const examples = read(guide).toString('utf8').split('\n').filter(line => line.startsWith('{')).length;
  assert.ok(examples > 0);
  assert.deepEqual(report, { source: identity(sourceBytes), examples, schemas: schemas.length, problems: 0 });
}

test('all provider message forms have schema-valid examples', () => {
  const read = path => fs.readFileSync(path);
  const paths = fs.readdirSync('protocol').filter(name => name.endsWith('.schema.json'));
  const schemas = paths.map(name => `protocol/${name}`);
  checkValidation(read, schemas);
  const changedGuide = path => path === guide ? Buffer.concat([read(path), Buffer.from('\n')]) : read(path);
  assert.throws(() => checkValidation(changedGuide, schemas), /validated bytes changed/);
  const wrongReport = path => path === validationPath ? Buffer.from('{}') : read(path);
  assert.throws(() => checkValidation(wrongReport, schemas));
});
