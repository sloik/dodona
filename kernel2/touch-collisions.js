'use strict';
const { isObject } = require('./wire');

function names(value) {
  return Array.isArray(value) && value.every((name) => typeof name === 'string' && name !== '');
}

function namedLists(scenario, field) {
  const value = scenario[field];
  if (!isObject(value) || Object.entries(value).some(([name, items]) => name === '' || !names(items))) {
    throw new Error(`${field} must map names to lists of names`);
  }
  return new Map(Object.entries(value));
}

function indexedClaims(scenario) {
  const index = namedLists(scenario, 'index');
  const intents = namedLists(scenario, 'intents');
  const claimants = new Map();
  for (const [intent, references] of intents) {
    for (const reference of references) {
      if (!index.has(reference)) throw new Error(`the definition index has no entry for ${reference}`);
      for (const definition of index.get(reference)) {
        if (!claimants.has(definition)) claimants.set(definition, new Set());
        claimants.get(definition).add(intent);
      }
    }
  }
  return claimants;
}

function validate(scenario) {
  if (!Array.isArray(scenario.steps)) throw new Error('steps must be a list');
  indexedClaims(scenario);
}

function runScenario(scenario) {
  const collisions = [...indexedClaims(scenario)].filter(([, intents]) => intents.size > 1).map(([definition]) => definition).sort();
  let published = false;
  let working = false;
  return scenario.steps.map((step) => {
    const action = isObject(step) && isObject(step.do) ? Object.entries(step.do) : [];
    if (!working && action.length === 1 && isObject(action[0][1])) {
      const [verb] = action[0];
      if (verb === 'publish') published = true;
      if (verb === 'start' && (collisions.length === 0 || published)) working = true;
    }
    return { published, collisions: published ? collisions : [], working };
  });
}

module.exports = { runScenario, validate };
