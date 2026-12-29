'use strict';
// The shown level and non-vacuity (conformance/README.md, assurance scenarios).

const { GATES } = require('./vocabulary');

const SCALE = ['none', 'asserted', 'observed', 'sampled', 'bounded', 'proven'];
const LINKS = ['spec-to-code', 'code-to-runs', 'runs-to-world'];

// A link that is absent, null or not on the scale counts as `none`.
function levelOf(links, link) {
  const index = SCALE.indexOf(links[link]);
  return index < 0 ? 0 : index;
}

// The weakest of the three links.
function shownLevel(links) {
  return SCALE[Math.min(...LINKS.map((link) => levelOf(links, link)))];
}

// Whether a policy's `min_shown` can be read: an object that gives some of the three gates, and nothing else, a level of the
// scale (decision 0097).
function isLevelByGate(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && Object.entries(value).every(([gate, level]) => GATES.includes(gate) && SCALE.includes(level));
}

// `none-planted`, `shown` or `not-shown`.
function nonVacuous(defects) {
  const statuses = Object.values(defects);
  if (statuses.length === 0) return 'none-planted';
  return statuses.every((status) => status === 'passed') ? 'shown' : 'not-shown';
}

function runScenario(scenario) {
  return scenario.steps.map(({ do: step }) => {
    const judge = step.judge || {};
    return { shown: shownLevel(judge.links || {}), non_vacuous: nonVacuous(judge.defects || {}) };
  });
}

module.exports = { SCALE, isLevelByGate, shownLevel, nonVacuous, runScenario };
