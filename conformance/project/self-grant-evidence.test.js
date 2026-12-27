'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');

const catalogue = 'conformance/project/self-grant-evidence.json';
const cases = 'conformance/project/cases.json';
const families = ['rust', 'javascript'];

function json(path) {
  return JSON.parse(readFileSync(path));
}

function identity(path) {
  return 'sha256:' + createHash('sha256').update(readFileSync(path)).digest('hex');
}

test('self-grants stay visible and below-floor grants do not count', () => {
  const planned = json(catalogue);
  const source = json('evidence/self-grant-source.json');
  assert.match(source.commit, /^[a-f0-9]{40}(?:[a-f0-9]{24})?$/u);
  for (const path of [catalogue, cases, ...planned.kit]) {
    assert.equal(source.inputs[path], identity(path), path);
  }

  const observation = json('evidence/self-grant-observation.json');
  assert.equal(observation.source, identity('evidence/self-grant-source.json'));
  assert.deepEqual(Object.keys(observation.matched).sort(), [...families].sort());
  const selected = [...planned.kit, planned.project];
  assert.equal(new Set(selected).size, 3);

  // A run may cite the shards of an earlier run over the same inputs (decisions 0067 and 0089). The receipt then names the
  // commit that ran, which is this one if the same commit runs again, and one digest joins the two. Without a citation the
  // shards ran this very commit.
  const { citation } = source;
  assert.ok(citation === null || (/^sha256:[a-f0-9]{64}$/u.test(citation.inputs) && Number.isInteger(citation.run_id)));
  const ran = citation === null ? source.commit : citation.commit;
  for (const family of families) {
    assert.deepEqual(observation.matched[family], selected);
    const stem = 'evidence/' + family;
    const manifest = stem + '/defects.json';
    const receipt = json(stem + '/receipt.json');
    assert.equal(receipt.kernel, family);
    assert.equal(receipt.commit, ran);
    assert.ok(citation === null || receipt.inputs === citation.inputs);
    assert.equal(receipt.manifest, identity(manifest));
    assert.equal(receipt.all_caught, true);

    const definitions = json(manifest).defects;
    const witnesses = Object.entries(planned.plants[family]);
    assert.equal(witnesses.length, selected.length);
    for (const [plant, witness] of witnesses) {
      assert.equal(definitions.filter(({ name }) => name === plant).length, 1, plant);
      const observed = receipt.witnesses[plant];
      assert.ok(Array.isArray(observed) && observed.includes(witness), family + ': ' + plant);
    }
  }
});
