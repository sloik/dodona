'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const test = require('node:test');
const { CLAIMS, INTENT, SCENARIOS, checkClaimCoverage, checkClaimDefects, checkClaimRuns } = require('./claim-coverage.js');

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

const TOY_DEFECTS = ['toy/mutant_*', 'toy/unreach_*', 'toy/assumption_*'];
const TOY_RUNS = ['toy/design*', 'toy/reach_*', 'toy/assumption_*'];

// A toy model: one design checking Safe and Live, unless a test gives its own; expectations default
// to what each kind of case must show. The toy intent binds TOY_DEFECTS to criterion 2 and TOY_RUNS to 3.
function fabricated(cases, extraRows = [],
  { defects = TOY_DEFECTS, runs = TOY_RUNS, design = 'INVARIANT Safe\nPROPERTY Live\n' } = {}) {
  const expect = (item) => item.expect ?? (/^(?:design|unreach_)/u.test(item.config) ? 'no-violation' : 'violation');
  const listed = [{ config: 'design.cfg' }, ...cases].map((item) => ({ ...item, expect: expect(item) }));
  const criteria = [{ id: '2', words: 'toy', gate: 'hard', checks: defects }, { id: '3', words: 'toy', gate: 'hard', checks: runs }];
  const files = new Map([
    [INTENT, `---\nid: "0002"\ncriteria: ${JSON.stringify(criteria)}\n---\n`],
    ['spec/toy/design.cfg', design],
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
    ['spec/toy/expected.json', JSON.stringify({ cases: listed })],
  ]);
  for (const item of cases) if (!files.has(`spec/toy/${item.config}`)) files.set(`spec/toy/${item.config}`, 'INVARIANT Other\n');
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

test('a planted defect or broken assumption of each modelled property is accepted where the criterion binds it', () => {
  const cases = [{ config: 'mutant_unsafe.cfg', of: 'Safe' }, { config: 'assumption_done.cfg', of: 'NeverDone' }];
  assert.deepEqual(checkClaimDefects(fabricated(cases)), { modeled: 2 });
  assert.throws(() => checkClaimDefects(fabricated(cases, [], { defects: ['toy/mutant_*'] })),
    /without a planted defect.*C2 \(toy: NeverDone\)/u);
});

test('a claim naming several properties needs a planted defect of each one', () => {
  const both = ['| C3 | Toy pair | none | `Safe` and `Live` hold | checked | run 1 |'];
  const some = [{ config: 'mutant_unsafe.cfg', of: 'Safe' }, { config: 'assumption_done.cfg', of: 'NeverDone' }];
  assert.throws(() => checkClaimDefects(fabricated(some, both)), /without a planted defect.*C3 \(toy: Live\)/u);
  assert.deepEqual(checkClaimDefects(fabricated([...some, { config: 'mutant_dead.cfg', of: 'Live' }], both)), { modeled: 3 });
});

test('a planted defect the model provider would reject shows nothing', () => {
  const reach = { config: 'reach_done.cfg', of: 'NeverDone' };
  // No design checks the property the mutant breaks.
  assert.throws(() => checkClaimDefects(fabricated([reach, { config: 'mutant_unsafe.cfg', of: 'Safe' }], [],
    { design: 'PROPERTY Live\n' })), /without a planted defect.*C1 \(toy: Safe\)/u);
  // It names a check the model does not have (decision 0059).
  assert.throws(() => checkClaimDefects(fabricated([reach, { config: 'mutant_unsafe.cfg', of: 'Safe', for: 'design_absent' }])),
    /without a planted defect.*C1 \(toy: Safe\)/u);
  // A reachability defect that shows a violation, or that has no reachability case of its property.
  const safe = { config: 'mutant_unsafe.cfg', of: 'Safe' };
  assert.throws(() => checkClaimDefects(fabricated([safe, reach, { config: 'unreach_done.cfg', of: 'NeverDone', expect: 'violation' }])),
    /without a planted defect.*C2 \(toy: NeverDone\)/u);
  assert.throws(() => checkClaimDefects(fabricated([safe, { config: 'unreach_done.cfg', of: 'NeverDone' }])),
    /without a planted defect.*C2 \(toy: NeverDone\)/u);
  // The same cases, each accepted.
  assert.deepEqual(checkClaimDefects(fabricated([reach, { config: 'mutant_unsafe.cfg', of: 'Safe', for: 'design' },
    { config: 'unreach_done.cfg', of: 'NeverDone' }])), { modeled: 2 });
});

test('a modelled claim needs a run its criterion binds', () => {
  const cases = [{ config: 'reach_done.cfg', of: 'NeverDone' }];
  assert.deepEqual(checkClaimRuns(fabricated(cases)), { modeled: 2 });
  // The only case showing NeverDone is one the criterion does not bind.
  assert.throws(() => checkClaimRuns(fabricated([{ config: 'shown_done.cfg', of: 'NeverDone' }])),
    /without a run bound to intent 0002 criterion 3: C2 \(toy: NeverDone\)/u);
  assert.throws(() => checkClaimRuns(fabricated(cases, [], { runs: ['toy/reach_*'] })),
    /without a run bound to intent 0002 criterion 3: C1 \(toy: Safe\)/u);
  // A design that does not check the property is not its run; a broken assumption of it is.
  assert.throws(() => checkClaimRuns(fabricated(cases, [], { design: 'PROPERTY Live\n' })), /C1 \(toy: Safe\)/u);
  assert.deepEqual(checkClaimRuns(fabricated([...cases, { config: 'assumption_unsafe.cfg', of: 'Safe' }], [],
    { design: 'PROPERTY Live\n' })), { modeled: 2 });
  // A planted defect is not a run.
  assert.throws(() => checkClaimRuns(fabricated([...cases, { config: 'mutant_unsafe.cfg', of: 'Safe' }], [],
    { runs: [...TOY_RUNS, 'toy/mutant_*'], design: 'PROPERTY Live\n' })), /C1 \(toy: Safe\)/u);
});
