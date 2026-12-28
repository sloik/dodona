'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { readdirSync, readFileSync } = require('node:fs');
const { join } = require('node:path');

// The staged copies live under out/mutation-evidence/ in the combined trace,
// so resolve the inventory relative to this file, not the working directory.
const root = join(__dirname, '..', '..');

function json(path) {
  return JSON.parse(readFileSync(join(root, path), 'utf8'));
}

function modeledDefects() {
  const cases = new Map();
  for (const family of readdirSync(join(root, 'spec'))) {
    for (const { config } of json(`spec/${family}/expected.json`).cases) {
      if (!config.startsWith('mutant_')) continue;
      assert.match(config, /^mutant_.+\.cfg$/u);
      const name = `${family}/${config.slice(0, -4)}`;
      assert.ok(!cases.has(name), `duplicate model defect ${name}`);
      cases.set(name, []);
    }
  }
  assert.ok(cases.size > 0, 'the model inventory contains no defects');
  return cases;
}

function scenariosFor(cases) {
  for (const group of readdirSync(join(root, 'conformance', 'kernel'), { withFileTypes: true })) {
    if (!group.isDirectory()) continue;
    for (const file of readdirSync(join(root, 'conformance', 'kernel', group.name))) {
      const fixture = json(`conformance/kernel/${group.name}/${file}`);
      assert.equal(fixture.kind, group.name);
      assert.equal(file, `${fixture.name}.json`);
      for (const name of fixture.covers) {
        cases.get(name)?.push(`${group.name}/${fixture.name}`);
      }
    }
  }
}

test('every modeled defect has a witnessed native scenario', () => {
  const cases = modeledDefects();
  scenariosFor(cases);
  const index = json('conformance/kernel/index.json');
  for (const name of cases.keys()) {
    assert.ok(!Object.hasOwn(index.not_covered, name), `model defect ${name} is listed as uncovered`);
  }

  for (const kernel of ['rust', 'javascript']) {
    const rust = kernel === 'rust';
    const { defects, unit_defects: unitDefects } = json(`evidence/${kernel}/defects.json`);
    const { witnesses, unit_witnesses: unitWitnesses } = json(`evidence/${kernel}/receipt.json`);
    const covered = new Set();
    for (const defect of defects) {
      const registered = [[defect.model_case, defect.witness], ...Object.entries(defect.model_witnesses ?? {})];
      for (const [model, witness] of registered) {
        if (!cases.has(model) || !witnesses[defect.name]?.includes(witness)) continue;
        const expected = cases.get(model).map((scenario) => rust ? scenario : `run_kit: ${scenario}`);
        if (Object.hasOwn(index.project_runs, model)) {
          expected.push(`${rust ? 'run-receipts-judge' : 'run_run_cases'}: ${index.project_runs[model]}`);
        }
        if (Object.hasOwn(index.project_statuses ?? {}, model)) {
          expected.push(`${rust ? 'status-judge' : 'run_status_cases'}: ${index.project_statuses[model]}`);
        }
        if (Object.hasOwn(index.native_executor_runs, model)) {
          expected.push(`${rust ? 'native-executor-recovery-judge' : 'native-executor-recovery'}: ${index.native_executor_runs[model]}`);
        }
        if (Object.hasOwn(index.ledger_cases, model)) {
          expected.push(`${rust ? 'ledger-judge' : 'run_ledger_cases'}: ${index.ledger_cases[model]}`);
        }
        if (expected.includes(witness)) covered.add(model);
      }
    }
    // Nothing shows some defects from outside. In each kernel a unit test rejects those.
    for (const { name, model_case: model, unit_witness: witness } of unitDefects) {
      if (Object.hasOwn(index.unit_tests, model ?? '') && unitWitnesses[name]?.includes(`unit: ${witness}`)) covered.add(model);
    }
    const missing = [...cases.keys()].filter((name) => !covered.has(name));
    assert.deepEqual(missing, [], `${kernel} has no observed native witness for ${missing.join(', ')}`);
  }
});
