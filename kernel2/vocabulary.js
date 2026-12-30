'use strict';
// The values the conformance tables allow. A step carrying any other value changes nothing.

function isString(value) {
  return typeof value === 'string';
}

// A stable word for why a check has no answer (protocol/ledger.md).
function isReason(value) {
  return isString(value) && /^[a-z]/.test(value) && !/[^a-z0-9-]/.test(value);
}

// How far a result says it looked (decision 0080): whether the search was finished, and
// what the provider states about it, as names with whole numbers or strings.
function isReach(value) {
  const isMap = (of) => of !== null && typeof of === 'object' && !Array.isArray(of);
  return isMap(value) && Object.keys(value).length === 2 && typeof value.finished === 'boolean' && isMap(value.stated)
    && Object.values(value.stated).every((stated) => isString(stated) || Number.isSafeInteger(stated));
}

// What a result or a provider takes for granted (decision 0093, rule 2): texts, none of them empty.
function isGranted(value) {
  return Array.isArray(value) && value.every((text) => isString(text) && text !== '');
}

// What an executor says about how far it kept a run apart (decision 0094), the weakest word first.
// A missing or unknown word promises nothing.
const ISOLATION = ['none', 'best-effort', 'enforced'];
const isolationRank = (word) => Math.max(0, ISOLATION.indexOf(word));
const weakestIsolation = (words) => ISOLATION[Math.min(...words.map(isolationRank))];
const strongestIsolation = (words) => ISOLATION[Math.max(...words.map(isolationRank))];

// How strong a result of its class is, the weakest rank first (decision 0012).
const RANKS = ['documented', 'sampled', 'bounded', 'exhaustive'];

// What the answer of an obligation is about (decision 0099). A `check` and a `conformance` looked at code.
const KINDS = ['check', 'specification', 'build', 'conformance'];
const CODE_KINDS = ['check', 'conformance'];
// The capability under which each kind is checked (decision 0100, rule 1). Nobody puts a build to a check yet.
const CHECKED_UNDER = new Map([['check', 'obligation.check'], ['specification', 'obligation.check'], ['conformance', 'conformance.check']]);
const CHECKING = [...new Set(CHECKED_UNDER.values())];
// What a file can be to an obligation that names it: part of the specification, of what ties the two sides, or of what is judged.
const ROLES = ['specified_by', 'mapping', 'targets'];
// The evidence links that a criterion can declare not applicable. The first is the only one that a status rule reads.
const LINKS = ['specification-code', 'code-runs', 'runs-world'];

module.exports = {
  isString,
  isReason,
  isReach,
  isGranted,
  isolationRank,
  weakestIsolation,
  strongestIsolation,
  ISOLATION,
  RANKS,
  KINDS,
  CODE_KINDS,
  CHECKED_UNDER,
  CHECKING,
  ROLES,
  LINKS,
  GATES: ['hard', 'soft', 'deferred'],
  CHECKS: ['unknown', 'passed', 'failed', 'conflict'],
  VERDICTS: ['passed', 'failed'],
  OUTCOMES: ['error', 'unavailable'],
  STATED_BY: ['host', 'provider'],
  RESULTS: ['agreed', 'refused'],
  SOURCES: ['declared', 'attested'],
  BACKENDS: ['up', 'down'],
};
