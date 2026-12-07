'use strict';

const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const { join, sep } = require('node:path');
const test = require('node:test');

const sourcePath = 'evidence/intent-schema-source.json';
const validationPath = 'evidence/intent-schema-validation.json';
const schemaPath = /^protocol\/[^/]+\.schema\.json$/;
const intentPath = /^(?:examples\/(?:[^/]+\/)*)?intents\/[0-9][^/]*\.md$/;
const requiredInputs = [
  'protocol/project-intent.schema.json',
  'protocol/project-intent-criteria.schema.json',
  'protocol/project-amendment.schema.json',
  'protocol/messages.schema.json',
  'docs/writing-a-provider.md',
  'intents/0006-intent-to-delivery-is-traceable.md',
];

function identity(contents) {
  return `sha256:${crypto.createHash('sha256').update(contents).digest('hex')}`;
}

function stagedFiles(directory, recursive = false) {
  if (!fs.existsSync(directory)) return [];
  return fs.readdirSync(directory, { recursive, withFileTypes: true })
    .filter(entry => entry.isFile())
    .map(entry => join(entry.parentPath, entry.name).split(sep).join('/'));
}

function checkValidation(read, schemas, intents) {
  const sourceBytes = read(sourcePath);
  const source = JSON.parse(sourceBytes);
  const validation = JSON.parse(read(validationPath));
  assert.match(source.commit, /^[a-f0-9]{40}$/);
  assert.equal(source.validator, 'jsonschema==4.26.0');
  for (const path of requiredInputs) {
    assert.ok(Object.hasOwn(source.inputs, path), `missing validated input ${path}`);
  }
  for (const [path, digest] of Object.entries(source.inputs)) {
    assert.equal(identity(read(path)), digest, `validated bytes changed for ${path}`);
  }
  const sources = Object.keys(source.inputs);
  assert.deepEqual(sources.filter(path => schemaPath.test(path)).sort(), schemas, 'staged schema inventory differs');
  assert.deepEqual(sources.filter(path => intentPath.test(path)).sort(), intents, 'staged intent inventory differs');
  assert.ok(Number.isSafeInteger(validation.amendments) && validation.amendments > 0, 'no validated amendments');
  assert.deepEqual(validation, {
    source: identity(sourceBytes),
    schemas: schemas.length,
    intents: intents.length,
    amendments: validation.amendments,
  });
}

test('project intent and amendment formats validate under their schemas', () => {
  const read = path => fs.readFileSync(path);
  const schemas = stagedFiles('protocol').filter(path => schemaPath.test(path)).sort();
  const intents = [...stagedFiles('intents'), ...stagedFiles('examples', true)]
    .filter(path => intentPath.test(path)).sort();
  checkValidation(read, schemas, intents);
  const schema = 'protocol/project-intent.schema.json';
  const changed = path => path === schema ? Buffer.concat([read(path), Buffer.from('\n')]) : read(path);
  assert.throws(() => checkValidation(changed, schemas, intents), /validated bytes changed/);
  const source = JSON.parse(read(sourcePath));
  delete source.inputs[schema];
  const omitted = path => path === sourcePath ? Buffer.from(JSON.stringify(source)) : read(path);
  assert.throws(() => checkValidation(omitted, schemas, intents), /missing validated input/);
  const extraIntent = [...intents, 'examples/intents/0001-extra.md'].sort();
  assert.throws(() => checkValidation(read, schemas, extraIntent), /staged intent inventory differs/);
});
