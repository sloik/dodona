'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const test = require('node:test');
const { CLAIMS, SCENARIOS, checkClaimCoverage } = require('./claim-coverage.js');

function read(path) {
  return readFileSync(path, 'utf8');
}

function withFile(path, text) {
  return (name) => name === path ? text : read(name);
}

function changeClaim(id, replacement) {
  const claims = read(CLAIMS);
  const original = claims.split('\n').find((line) => line.startsWith(`| ${id} |`));
  assert.ok(original, id);
  return withFile(CLAIMS, claims.replace(original, replacement(original)));
}

test('the repository claim inventory resolves as written', () => {
  const counts = checkClaimCoverage(read);
  assert.ok(counts.modeled > 0 && counts.seed > 0 && counts.sampled > 0);
});

test('a modeled claim needs a property named in its own module', () => {
  for (const [property, reason] of [['', /C1: no model property is named/u],
    ['`AbsentFromEvidenceReuse`', /C1: missing AbsentFromEvidenceReuse/u]]) {
    const changed = changeClaim('C1', (row) => row.replace('`Sound`', property));
    assert.throws(() => checkClaimCoverage(changed), reason);
  }
});

test('an operator written in a nested model comment is not a definition', () => {
  const file = 'spec/kernel/EvidenceReuse.tla';
  const original = read(file);
  const changed = original.replace(/^Sound[ \t]*==/mu, 'OmittedSound ==');
  assert.notEqual(changed, original);
  const comment = '(* outer comment (* nested *)\nSound == TRUE\n*)\n';
  assert.throws(() => checkClaimCoverage(withFile(file, comment + changed)), /C1: missing Sound/u);
});

test('a runner can exist without the specific sampled scenario', () => {
  const name = 'def test_adding_a_platform_retains_the_existing_pin(self):';
  const file = 'tools/check_repo.py';
  const changed = read(file).replace(name, 'def test_some_other_platform_case(self):');
  assert.throws(() => checkClaimCoverage(withFile(file, changed)), /C14: .*missing def test_adding_a_platform/u);
});

test('a kernel scenario must belong to the claim it supports', () => {
  const catalogues = JSON.parse(read(SCENARIOS));
  catalogues.sampled.C32 = catalogues.sampled.C18;
  const changed = withFile(SCENARIOS, JSON.stringify(catalogues));
  assert.throws(() => checkClaimCoverage(changed), /C32: .*scenario belongs to another claim/u);
});

test('a duplicate live claim fails and a fenced example is ignored', () => {
  const duplicate = changeClaim('C1', (row) => `${row}\n${row}`);
  assert.throws(() => checkClaimCoverage(duplicate), /C1: duplicate claim row/u);
  const fenced = changeClaim('C1', (row) => `~~~~markdown\n## Not yet modelled\n${row}\n~~~~\n${row}`);
  assert.deepEqual(checkClaimCoverage(fenced), checkClaimCoverage(read));
  const commented = changeClaim('C1', (row) => `<!--\n## Not yet modelled\n${row}\n-->\n${row}`);
  assert.deepEqual(checkClaimCoverage(commented), checkClaimCoverage(read));
});
