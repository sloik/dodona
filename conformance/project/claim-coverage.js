'use strict';

const assert = require('node:assert/strict');

const CLAIMS = 'spec/CLAIMS.md';
const SCENARIOS = 'conformance/project/claim-scenarios.json';
const MODEL = /^Modelled in `([\w-]+\/[\w-]+\.tla)`$/u;
const SCENARIO_SECTIONS = new Map([
  ['Checked against the seed kernel', 'seed'],
  ['Shown by the conformance kit, not by a model', 'sampled'],
]);

function claimRows(text) {
  const rows = new Map();
  let section = '';
  let fence = '';
  let comment = false;
  for (const line of text.split(/\r?\n/u)) {
    if (!fence && (comment || line.trimStart().startsWith('<!--'))) {
      comment = !line.includes('-->');
      continue;
    }
    const marker = /^ {0,3}(`{3,}|~{3,})/u.exec(line)?.[1];
    if (fence) {
      if (marker?.[0] === fence[0] && marker.length >= fence.length && line.trim() === marker) fence = '';
      continue;
    }
    if (marker) {
      fence = marker;
      continue;
    }
    const heading = /^## (.+)$/u.exec(line);
    if (heading) section = heading[1];
    const claim = /^ {0,3}\|\s*(C\d+)\s*\|/u.exec(line)?.[1];
    if (!claim) continue;
    assert.ok(!rows.has(claim), `${claim}: duplicate claim row`);
    const cells = line.trim().slice(1).replace(/\|$/u, '').split(/(?<!\\)\|/u).map((cell) => cell.trim());
    assert.equal(cells.length, 6, `${claim}: expected six cells in the claim row`);
    rows.set(claim, { section, support: cells[3] });
  }
  assert.ok(rows.size > 0, 'the claim inventory contains no rows');
  return rows;
}

function stripModelComments(text) {
  const outside = /"(?:\\[^\r\n]|[^"\\\r\n])*"|\\\*[^\r\n]*|\(\*/gu;
  const inside = /\(\*|\*\)/gu;
  const output = [];
  let depth = 0;
  let offset = 0;
  while (offset < text.length) {
    const pattern = depth > 0 ? inside : outside;
    pattern.lastIndex = offset;
    const token = pattern.exec(text);
    const prefix = text.slice(offset, token?.index ?? text.length);
    output.push(depth > 0 ? prefix.replace(/[^\r\n]/gu, '') : prefix);
    if (!token) break;
    offset = pattern.lastIndex;
    const value = token[0];
    if (value === '(*') depth += 1;
    else if (value === '*)') depth -= 1;
    output.push(value.startsWith('"') ? value : ' ');
  }
  assert.equal(depth, 0, 'unclosed model comment');
  return output.join('');
}

function sourcePath(path) {
  return typeof path === 'string' && /^(conformance|kernel2|spec|tools)\/[\w./-]+$/u.test(path)
    && path.split('/').every((part) => part && part !== '.' && part !== '..');
}

function checkReference(claim, reference, read) {
  assert.ok(sourcePath(reference.path), `${claim}: invalid scenario source`);
  const label = `${claim}: ${reference.path}`;
  const text = read(reference.path);
  if (Object.hasOwn(reference, 'line')) {
    assert.ok(typeof reference.line === 'string' && reference.line.length > 0, `${label}: no named source line`);
    assert.ok(text.split(/\r?\n/u).some((line) => line.trim() === reference.line),
      `${label}: missing ${reference.line}`);
    return;
  }
  const fixture = JSON.parse(text);
  if (Object.hasOwn(reference, 'scenario')) {
    assert.equal(fixture.name, reference.scenario, `${label}: different scenario name`);
    assert.equal(fixture.claim, claim, `${label}: scenario belongs to another claim`);
    return;
  }
  const entries = fixture[reference.collection];
  assert.ok(Array.isArray(entries), `${label}: missing catalogue ${reference.collection}`);
  const match = reference.match;
  const fields = match && typeof match === 'object' && !Array.isArray(match) ? Object.entries(match) : [];
  assert.ok((typeof match === 'string' && match.length > 0) || fields.length > 0, `${label}: no scenario selector`);
  const selected = typeof match === 'string'
    ? entries.filter((entry) => entry === match)
    : entries.filter((entry) => entry && typeof entry === 'object'
      && fields.every(([key, value]) => Object.hasOwn(entry, key) && entry[key] === value));
  assert.equal(selected.length, 1, `${label}: expected exactly one scenario ${JSON.stringify(match)}`);
}

function checkClaimCoverage(read) {
  const rows = claimRows(read(CLAIMS));
  const sources = JSON.parse(read(SCENARIOS));
  const counts = { modeled: 0, seed: 0, sampled: 0 };
  const supported = { seed: new Set(), sampled: new Set() };
  for (const [claim, row] of rows) {
    const model = MODEL.exec(row.section);
    if (model) {
      const file = `spec/${model[1]}`;
      const declarations = stripModelComments(read(file));
      const properties = modelProperties(claim, row);
      for (const property of properties) {
        const definition = new RegExp(`^[ \\t]*${property}[ \\t]*(?:\\([^\\r\\n]*\\)[ \\t]*)?==`, 'mu');
        assert.match(declarations, definition, `${claim}: missing ${property} in ${file}`);
      }
      counts.modeled += 1;
    } else {
      const kind = SCENARIO_SECTIONS.get(row.section);
      assert.ok(kind, `${claim}: no model or scenario section`);
      const references = sources[kind]?.[claim];
      assert.ok(Array.isArray(references) && references.length > 0, `${claim}: no named scenario`);
      for (const reference of references) checkReference(claim, reference, read);
      counts[kind] += 1;
      supported[kind].add(claim);
    }
  }
  for (const [kind, claims] of Object.entries(supported)) {
    assert.deepEqual(Object.keys(sources[kind]).sort(), [...claims].sort(), `${kind}: scenario catalogue differs from the claim rows`);
  }
  return counts;
}

function modelProperties(claim, row) {
  const properties = [...row.support.matchAll(/`(\w+)`/gu)].map((item) => item[1]);
  assert.ok(properties.length > 0, `${claim}: no model property is named`);
  return properties;
}

const PLANTED = /^(?:mutant|assumption|unreach)_/u;

function checkClaimDefects(read) {
  const rows = claimRows(read(CLAIMS));
  const cases = new Map();
  const missing = [];
  let modeled = 0;
  for (const [claim, row] of rows) {
    const model = MODEL.exec(row.section);
    if (!model) continue;
    const directory = model[1].split('/')[0];
    if (!cases.has(directory)) {
      const expected = JSON.parse(read(`spec/${directory}/expected.json`));
      assert.ok(Array.isArray(expected.cases), `spec/${directory}/expected.json: no case list`);
      cases.set(directory, expected.cases);
    }
    const properties = new Set(modelProperties(claim, row));
    // Every property the claim names needs its own planted defect: a claim resting on several
    // properties is not shown able to fail by a defect of only one of them.
    const planted = new Set(cases.get(directory).filter((item) => item && typeof item === 'object'
      && typeof item.config === 'string' && PLANTED.test(item.config)).map((item) => item.of));
    const unplanted = [...properties].filter((property) => !planted.has(property));
    if (unplanted.length > 0) missing.push(`${claim} (${directory}: ${unplanted.join(', ')})`);
    modeled += 1;
  }
  assert.ok(modeled > 0, 'the claim inventory contains no modelled claims');
  assert.deepEqual(missing, [], `modelled claims without a planted defect of their property: ${missing.join('; ')}`);
  return { modeled };
}

module.exports = { CLAIMS, SCENARIOS, checkClaimCoverage, checkClaimDefects };
