'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

// The staged copies live under out/mutation-evidence/ in the combined trace,
// so resolve the evidence relative to this file, not the working directory.
const root = join(__dirname, '..', '..');

function read(name) {
  return readFileSync(join(root, 'evidence', name));
}

function json(name) {
  return JSON.parse(read(name));
}

function digest(bytes) {
  return `sha256:${createHash('sha256').update(bytes).digest('hex')}`;
}

test('the checked source has a named catch for each planted defect', () => {
  const expected = json('source.json');
  assert.match(expected.commit, /^[a-f0-9]{40}(?:[a-f0-9]{24})?$/u);
  assert.ok(Number.isInteger(expected.shards) && expected.shards > 0);
  for (const kernel of ['rust', 'javascript']) {
    const manifest = read(`${kernel}/defects.json`);
    const receipt = json(`${kernel}/receipt.json`);
    assert.equal(receipt.kernel, kernel);
    assert.equal(receipt.commit, expected.commit);
    assert.equal(receipt.manifest, digest(manifest));
    const listed = JSON.parse(manifest);
    const definitions = listed.defects;
    const names = definitions.map(({ name }) => name).sort();
    assert.ok(names.length > 0 && new Set(names).size === names.length);
    assert.equal(receipt.defects, names.length);
    assert.equal(receipt.caught, names.length);
    // The unit-witnessed defects (issue 253) are counted beside the kit's, never in it.
    const unitDefinitions = listed.unit_defects ?? [];
    const unitNames = unitDefinitions.map(({ name }) => name).sort();
    assert.ok(unitNames.length > 0 && new Set([...names, ...unitNames]).size === names.length + unitNames.length);
    assert.equal(receipt.unit_defects, unitNames.length);
    assert.equal(receipt.unit_caught, unitNames.length);
    assert.deepEqual(Object.keys(receipt.unit_witnesses).sort(), unitNames);
    for (const defect of unitDefinitions) {
      assert.deepEqual(receipt.unit_witnesses[defect.name], [`unit: ${defect.unit_witness}`],
        `missing unit witness for ${defect.name}`);
    }
    assert.equal(receipt.all_caught, true);
    assert.deepEqual(Object.keys(receipt.witnesses).sort(), names);
    assert.equal(Object.keys(receipt.shards).length, expected.shards);
    const ran = new Set();
    for (let index = 0; index < expected.shards; index += 1) {
      const file = `shard-${index}.log`;
      const raw = read(`${kernel}/${file}`);
      assert.equal(receipt.shards[file], digest(raw));
      const [source, inputs] = raw.toString('utf8').split('\n', 2);
      assert.equal(source, `source ${expected.commit}`);
      assert.match(inputs, /^inputs sha256:[a-f0-9]{64}$/u);
      ran.add(inputs.slice('inputs '.length));
    }
    // One digest of the files and the toolchain every shard ran, or none when they differ (decision 0067).
    assert.equal(receipt.inputs, ran.size === 1 ? [...ran][0] : null);
    for (const defect of definitions) {
      const witnesses = receipt.witnesses[defect.name];
      assert.ok(Array.isArray(witnesses) && witnesses.length > 0, `missing witnesses for ${defect.name}`);
      const required = [defect.witness, ...Object.values(defect.model_witnesses ?? {})].filter(Boolean);
      for (const witness of required) {
        assert.ok(witnesses.includes(witness), `missing ${witness} for ${defect.name}`);
      }
    }
  }
});
