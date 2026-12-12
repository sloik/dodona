'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const test = require('node:test');
const { CLAIMS, SCENARIOS, checkClaimCoverage, checkClaimDefects } = require('./claim-coverage.js');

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

function fabricated(cases, extraRows = []) {
  const files = new Map([
    [CLAIMS, [
      '## Modelled in `toy/Toy.tla`',
      '',
      '| Id | Claim | Decision | Property | Status | Run |',
      '|---|---|---|---|---|---|',
      '| C1 | Toy claim | none | `Safe` holds | checked | run 1 |',
      '| C2 | Toy reachability | none | `NeverDone` must be violated | (reachability) | run 1 |',
      ...extraRows,
      '',
    ].join('\n')],
    ['spec/toy/expected.json', JSON.stringify({ cases })],
  ]);
  return (path) => {
    assert.ok(files.has(path), path);
    return files.get(path);
  };
}

test('a modelled claim with no planted defect of its property is refused', () => {
  const reach = { config: 'reach_done.cfg', of: 'NeverDone' };
  const safe = { config: 'mutant_unsafe.cfg', of: 'Safe' };
  assert.throws(() => checkClaimDefects(fabricated([safe, reach])), /without a planted defect.*C2 \(toy: NeverDone\)/u);
  assert.throws(() => checkClaimDefects(fabricated([reach, { config: 'design.cfg', of: 'Safe' }])),
    /C1 \(toy: Safe\); C2 \(toy: NeverDone\)/u);
  assert.throws(() => checkClaimDefects(fabricated([{ config: 'mutant_other.cfg', of: 'Other' }])),
    /C1 \(toy: Safe\); C2/u);
});

test('a planted defect or broken assumption of each modelled property is accepted', () => {
  const cases = [{ config: 'mutant_unsafe.cfg', of: 'Safe' }, { config: 'assumption_done.cfg', of: 'NeverDone' }];
  assert.deepEqual(checkClaimDefects(fabricated(cases)), { modeled: 2 });
});

test('a claim naming several properties needs a planted defect of each one', () => {
  const both = ['| C3 | Toy pair | none | `Safe` and `Live` hold | checked | run 1 |'];
  const some = [{ config: 'mutant_unsafe.cfg', of: 'Safe' }, { config: 'assumption_done.cfg', of: 'NeverDone' }];
  assert.throws(() => checkClaimDefects(fabricated(some, both)), /without a planted defect.*C3 \(toy: Live\)/u);
  assert.deepEqual(checkClaimDefects(fabricated([...some, { config: 'mutant_dead.cfg', of: 'Live' }], both)), { modeled: 3 });
});
