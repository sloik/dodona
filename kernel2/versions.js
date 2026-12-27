'use strict';
// Versions of tools, and the constraints on them (docs/configuration.md, "Version
// constraints"; decision 0092). Numbers are compared by their digits, whatever their
// length: a JavaScript number would lose the last ones.

const VERSION = /^[0-9]+(?:\.[0-9]+)*$/;
const CLAUSE = /^(=|>=|<)([0-9]+(?:\.[0-9]+)*)$/;

// Below 0 if the first version is the earlier one, above 0 if it is the later one, and 0
// if both are the same. A number that one of them lacks is zero.
function order(one, other) {
  const [mine, theirs] = [one, other].map((version) => version.split('.').map((number) => number.replace(/^0+/, '')));
  for (let at = 0; at < Math.max(mine.length, theirs.length); at += 1) {
    const [here, there] = [mine[at] ?? '', theirs[at] ?? ''];
    if (here.length !== there.length) return here.length - there.length;
    if (here !== there) return here < there ? -1 : 1;
  }
  return 0;
}

// Whether a constraint accepts what a site gives as a tool's version. `>=` and a version
// stands for that one and every later one, and all of them have to be accepted. Nothing
// outside the grammar is accepted, and nothing outside it accepts.
function accepts(constraint, version) {
  const floor = version.startsWith('>=');
  const lowest = floor ? version.slice(2) : version;
  const clauses = constraint.split(',').map((clause) => CLAUSE.exec(clause));
  if (!VERSION.test(lowest) || clauses.includes(null)) return false;
  return clauses.every(([, operator, limit]) => {
    const place = order(lowest, limit);
    if (operator === '>=') return place >= 0;
    return !floor && (operator === '=' ? place === 0 : place < 0);
  });
}

module.exports = { accepts, order };
