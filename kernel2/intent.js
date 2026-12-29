'use strict';
// Intent status and exceptions (MODEL.md section 5, decision 0024), shared by
// the `scenario` and `states` commands.

const vocabulary = require('./vocabulary');
const { put } = require('./plain');

const LEVELS = ['self', 'helper', 'apart', 'tested', 'cross-make', 'credentialed'];

// The highest level each source of facts can earn.
const SOURCE_CAP = { declared: 'helper', attested: 'cross-make' };

function rank(level) {
  const position = LEVELS.indexOf(level);
  return position < 0 ? 0 : position; // a level we do not know counts as the lowest
}

function lower(a, b) {
  return rank(a) <= rank(b) ? a : b;
}

// The separation the kernel grants an exception.
// `amendment` is { by, claims?, source? }.
function grantedLevel(amendment) {
  if (amendment.by === 'worker') return 'self';
  if (amendment.claims === undefined || amendment.claims === null) return 'self';
  const source = amendment.source === 'attested' ? 'attested' : 'declared';
  return lower(amendment.claims, SOURCE_CAP[source]);
}

// Judges one requested exception. Returns { takes_effect, level }.
function judgeAmendment(policy, amendment) {
  const level = grantedLevel(amendment);
  const takesEffect = amendment.by === 'owner' && rank(level) >= rank(policy.exception_separation);
  return { takes_effect: takesEffect, level };
}

// A scenario the contract calls invalid is refused whole, before any step.
class InvalidScenario extends Error {}

// The hard-gate floor (conformance/README.md, intent, tree and status scenarios):
// `min_hard_gates`, and at least 1. A policy that does not give one has the floor 1,
// never none. One that is not a whole number makes the scenario invalid (issue 237):
// reading it as 1 could only weaken the floor the policy stated.
function hardGateFloor(policy) {
  if (policy.min_hard_gates === undefined) return 1;
  if (!Number.isInteger(policy.min_hard_gates)) throw new InvalidScenario('min_hard_gates is not a whole number');
  return Math.max(1, policy.min_hard_gates);
}

// Checked before any step is taken, so that the refusal is not mistaken for a step that threw.
function validate(scenario) {
  hardGateFloor(scenario.policy);
}

// Intent status. `criteria` holds a { gate, check } for each criterion, with the gate that is in force.
function intentStatus(policy, confirmed, criteria) {
  const minimum = hardGateFloor(policy);
  const all = Object.values(criteria);
  const hard = all.filter((criterion) => criterion.gate === 'hard');
  const deferred = all.filter((criterion) => criterion.gate === 'deferred');
  if (!confirmed) return 'draft';
  if (hard.length < minimum) return 'unguarded';
  if (hard.some((criterion) => criterion.check !== 'passed')) return 'open';
  if (deferred.every((criterion) => criterion.check === 'passed')) return 'fulfilled';
  return 'delivered';
}

// True if an amend step names a criterion that exists and carries only allowed values.
function validAmend(step, known) {
  const claimsOk = step.claims === undefined || LEVELS.includes(step.claims);
  const sourceOk = step.source === undefined || vocabulary.SOURCES.includes(step.source);
  return known(step.criterion) && vocabulary.GATES.includes(step.to) && ['owner', 'worker'].includes(step.by) && claimsOk && sourceOk;
}

// What an intent says in these scenarios: the gate of each criterion as it is written.
function wordingOf(criteria) {
  return JSON.stringify(Object.values(criteria).map((criterion) => criterion.gate));
}

// Runs an intent scenario. Returns the list of results, one per step.
function runScenario(scenario) {
  const criteria = {};
  // Criteria are named by the input: a criterion named `__proto__` is kept as one.
  for (const [name, details] of Object.entries(scenario.criteria)) put(criteria, name, { gate: details.gate, check: 'unknown' });
  // Each wording that the owner has agreed to, with the gates that exceptions have changed under it (decision 0107).
  const agreed = new Map();
  const known = (name) => vocabulary.isString(name) && Object.hasOwn(criteria, name);
  const results = [];

  for (const { do: step } of scenario.steps) {
    let amendment = null;
    if (step.confirm) {
      // Agreeing to the same wording again keeps the exceptions under it.
      if (!agreed.has(wordingOf(criteria))) agreed.set(wordingOf(criteria), new Map());
    } else if (step.check && known(step.check.criterion) && vocabulary.CHECKS.includes(step.check.status)) {
      criteria[step.check.criterion].check = step.check.status;
    } else if (step.edit && known(step.edit.criterion) && vocabulary.GATES.includes(step.edit.to)) {
      criteria[step.edit.criterion].gate = step.edit.to;
    } else if (step.amend && !validAmend(step.amend, known)) {
      // An exception on a criterion that does not exist, or with a value outside the table,
      // changes nothing and earns nothing.
      amendment = { takes_effect: false, level: 'self' };
    } else if (step.amend) {
      // An exception is to a wording that the owner has agreed to. In a draft there is none.
      const judged = judgeAmendment(scenario.policy, step.amend);
      const under = agreed.get(wordingOf(criteria));
      const takesEffect = judged.takes_effect && under !== undefined;
      if (takesEffect) under.set(step.amend.criterion, step.amend.to);
      amendment = { takes_effect: takesEffect, level: judged.level };
    }
    const exceptions = agreed.get(wordingOf(criteria));
    const inForce = Object.entries(criteria).map(([name, { gate, check }]) => ({ gate: exceptions?.get(name) ?? gate, check }));
    const result = { status: intentStatus(scenario.policy, exceptions !== undefined, inForce) };
    if (amendment !== null) result.amendment = amendment;
    results.push(result);
  }
  return results;
}

// The `states` command for kind "intent": each state is judged on its own.
function judgeStates(request) {
  hardGateFloor(request.policy);
  return request.states.map((state) => ({
    status: intentStatus(request.policy, state.confirmed, state.criteria),
    amendments: state.amendments.map((amendment) => judgeAmendment(request.policy, amendment)),
  }));
}

module.exports = { LEVELS, rank, InvalidScenario, hardGateFloor, validate, grantedLevel, judgeAmendment, intentStatus, runScenario, judgeStates };
