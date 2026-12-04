'use strict';

const { identityOf } = require('./identity');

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

class Sample {
  constructor({ runs, agree }) {
    this.runs = runs;
    this.agree = agree;
    this.slots = new Map();
    this.observed = 0;
    this.passed = 0;
    this.inconsistent = false;
  }

  observe(slot, outcome) {
    if (Number.isSafeInteger(slot) && slot >= 1 && slot <= this.runs && (outcome === 'passed' || outcome === 'failed')) {
      const previous = this.slots.get(slot);
      if (previous === undefined) {
        this.observed += 1;
        this.passed += Number(outcome === 'passed');
      } else if (previous !== outcome) {
        this.inconsistent = true;
      }
      this.slots.set(slot, outcome);
    }
  }

  verdict() {
    if (this.inconsistent) return 'conflict';
    if (this.observed === this.runs) return this.passed >= this.agree ? 'passed' : 'failed';
    return 'pending';
  }
}

function projectSample(target, declaration, ledger, trustedWriter) {
  const sample = new Sample(declaration ?? { runs: 1, agree: 1 });
  const assignments = new Map();
  const receipts = new Map();
  for (const { kind, body } of target === null ? [] : ledger) {
    if (body === null || typeof body !== 'object' || Array.isArray(body) || !trustedWriter(body.writer)) continue;
    if (kind === 'sample-assignment' && Object.keys(body).length === 3 && body.target === target) {
      if (Number.isSafeInteger(body.slot) && body.slot >= 1 && body.slot <= sample.runs) assignments.set(identityOf(body), body);
    } else if (kind === 'sample-result' && Object.keys(body).length === 4) {
      const assignment = assignments.get(body.assignment);
      if (!assignment || assignment.writer !== body.writer || typeof body.receipt !== 'string'
        || !/^sha256:[0-9a-f]{64}(?![\s\S])/u.test(body.receipt) || !['passed', 'failed'].includes(body.verdict)) continue;
      const previous = receipts.get(body.receipt);
      sample.inconsistent ||= previous !== undefined && previous !== assignment.slot;
      receipts.set(body.receipt, assignment.slot);
      sample.observe(assignment.slot, body.verdict);
    }
  }
  const verdict = sample.verdict();
  if (verdict === 'conflict') return { target, completed: [], runs: 0, agree: 0, verdict };
  return { target, completed: [...sample.slots.keys()].sort((a, b) => a - b), runs: sample.observed, agree: sample.passed, verdict };
}

function runScenario(scenario) {
  const sample = new Sample(scenario.declaration);
  let published;
  const pending = { runs: 0, agree: 0, verdict: 'pending' };
  return scenario.steps.map((step) => {
    const action = step?.do ?? {};
    if (published) return published;

    if (Object.hasOwn(action, 'observe')) {
      const { slot, outcome } = action.observe ?? {};
      sample.observe(slot, outcome);
    } else if (action.summarize && typeof action.summarize === 'object' && !Array.isArray(action.summarize)) {
      const verdict = sample.verdict();
      if (verdict === 'conflict') published = { runs: 0, agree: 0, verdict };
      else if (verdict !== 'pending') published = { runs: sample.observed, agree: sample.passed, verdict };
    }
    return published ?? pending;
  });
}

module.exports = { runScenario, validate, validDeclaration, projectSample };
