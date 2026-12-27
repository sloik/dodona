'use strict';
// Versions of tools, and the constraints on them (docs/configuration.md, "Version
// constraints"; decision 0092). Numbers are compared by their digits, whatever their
// length: a JavaScript number would lose the last ones.

// The numbers of a version, each without the zeros in front of it, so that '' is zero. Null
// where the text is no version. One pattern over the whole text would need more stack for each
// further number, and a version of a few million of them would end the kernel.
function numbers(version) {
  const found = version.split('.');
  return found.every((number) => /^[0-9]+$/.test(number)) ? found.map((number) => number.replace(/^0+/, '')) : null;
}

// Below 0 if the first version is the earlier one, above 0 if it is the later one, and 0
// if both are the same. A number that one of them lacks is zero.
function order(one, other) {
  for (let at = 0; at < Math.max(one.length, other.length); at += 1) {
    const [here, there] = [one[at] ?? '', other[at] ?? ''];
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
  const lowest = numbers(floor ? version.slice(2) : version);
  if (lowest === null) return false;
  return constraint.split(',').every((clause) => {
    const operator = ['>=', '=', '<'].find((sign) => clause.startsWith(sign));
    const limit = operator === undefined ? null : numbers(clause.slice(operator.length));
    if (limit === null) return false;
    const place = order(lowest, limit);
    if (operator === '>=') return place >= 0;
    return !floor && (operator === '=' ? place === 0 : place < 0);
  });
}

module.exports = { accepts };
