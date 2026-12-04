'use strict';

function validDeclaration(value) {
  const { runs, agree } = value ?? {};
  return Number.isSafeInteger(runs) && Number.isSafeInteger(agree)
    && agree >= 1 && agree <= runs && Object.keys(value).length === 2;
}

function validate(scenario) {
  if (!validDeclaration(scenario.declaration)) {
    throw new Error('varying sample needs a valid runs and agreement declaration');
  }
}

function runScenario(scenario) {
  const { runs, agree } = scenario.declaration;
  const slots = new Map();
  let observed = 0;
  let passed = 0;
  let inconsistent = false;
  let published;
  const pending = { runs: 0, agree: 0, verdict: 'pending' };
  return scenario.steps.map((step) => {
    const action = step?.do ?? {};
    if (published) return published;

    if (Object.hasOwn(action, 'observe')) {
      const { slot, outcome } = action.observe ?? {};
      if (Number.isSafeInteger(slot) && slot >= 1 && slot <= runs && (outcome === 'passed' || outcome === 'failed')) {
        const previous = slots.get(slot);
        if (previous === undefined) {
          observed += 1;
          passed += Number(outcome === 'passed');
        } else if (previous !== outcome) {
          inconsistent = true;
        }
        slots.set(slot, outcome);
      }
    } else if (action.summarize && typeof action.summarize === 'object' && !Array.isArray(action.summarize)) {
      if (inconsistent) published = { runs: 0, agree: 0, verdict: 'conflict' };
      else if (observed === runs) published = { runs: observed, agree: passed, verdict: passed >= agree ? 'passed' : 'failed' };
    }
    return published ?? pending;
  });
}

module.exports = { runScenario, validate, validDeclaration };
