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
const INTENT = 'intents/0002-kernel-design-is-checked.md';

function caseName(directory, item) {
  return `${directory}/${item.config.replace(/\.cfg$/u, '')}`;
}

function caseList(read, directory) {
  const expected = JSON.parse(read(`spec/${directory}/expected.json`));
  assert.ok(Array.isArray(expected.cases), `spec/${directory}/expected.json: no case list`);
  for (const item of expected.cases) {
    assert.ok(item && typeof item === 'object' && typeof item.config === 'string' && typeof item.expect === 'string',
      `spec/${directory}/expected.json: a case without config and expect`);
  }
  return expected.cases;
}

// A design is a configuration that must show no violation and is not a planted defect of a reachability case.
function isDesign(item) {
  return item.expect === 'no-violation' && !item.config.startsWith('unreach_');
}

function checksProperty(read, directory, item, property) {
  return read(`spec/${directory}/${item.config}`).split(/\s+/u).includes(property);
}

// The planted cases the model-checker provider accepts as obligations, by the provider's own rules
// (providers/tlc/provider.py): a mutant_ needs a design that checks the property it breaks; an unreach_
// must show no violation and needs a reachability case of its property; a named check (`for`, decision
// 0059) must be one of those. A case the provider rejects never runs, so it shows nothing.
function acceptedPlanted(read, directory, cases) {
  const accepted = [];
  for (const item of cases) {
    if (!PLANTED.test(item.config)) continue;
    let guards = [];
    if (item.config.startsWith('unreach_')) {
      if (item.expect !== 'no-violation') continue;
      guards = cases.filter((other) => other.config.startsWith('reach_') && other.expect === 'violation'
        && other.of === item.of);
    } else if (item.config.startsWith('mutant_')) {
      guards = cases.filter((other) => isDesign(other) && checksProperty(read, directory, other, item.of));
    } else {
      // The provider accepts every broken-assumption case: it shows that something can happen.
      accepted.push(item);
      continue;
    }
    if ('for' in item) guards = guards.filter((other) => other.config.replace(/\.cfg$/u, '') === item.for);
    if (guards.length > 0) accepted.push(item);
  }
  return accepted;
}

function modelledClaims(read) {
  const claims = [];
  for (const [claim, row] of claimRows(read(CLAIMS))) {
    const model = MODEL.exec(row.section);
    if (model) claims.push({ claim, directory: model[1].split('/')[0], properties: modelProperties(claim, row) });
  }
  assert.ok(claims.length > 0, 'the claim inventory contains no modelled claims');
  return claims;
}

function checkClaimDefects(read) {
  const patterns = criterionPatterns(read, '2');
  const accepted = new Map();
  const missing = [];
  const claims = modelledClaims(read);
  for (const { claim, directory, properties } of claims) {
    if (!accepted.has(directory)) {
      accepted.set(directory, acceptedPlanted(read, directory, caseList(read, directory))
        .filter((item) => patterns.some((pattern) => pattern.test(caseName(directory, item)))));
    }
    // Every property the claim names needs its own planted defect, one this criterion binds and the
    // provider accepts and so runs: a claim resting on several properties is not shown able to fail by
    // a defect of only one of them.
    const planted = new Set(accepted.get(directory).map((item) => item.of));
    const unplanted = [...new Set(properties)].filter((property) => !planted.has(property));
    if (unplanted.length > 0) missing.push(`${claim} (${directory}: ${unplanted.join(', ')})`);
  }
  assert.deepEqual(missing, [], `modelled claims without a planted defect of their property that the provider accepts: ${missing.join('; ')}`);
  return { modeled: claims.length };
}

function globPattern(pattern) {
  return new RegExp(`^${pattern.split('*').map((piece) => piece.replace(/[.+?^${}()|[\]\\]/gu, '\\$&')).join('.*')}$`, 'u');
}

// The checks intent 0002 binds to one of its criteria, read from the intent's own front matter.
function criterionPatterns(read, id) {
  const line = read(INTENT).split(/\r?\n/u).find((item) => item.startsWith('criteria: '));
  assert.ok(line, `${INTENT}: no criteria`);
  const criterion = JSON.parse(line.slice('criteria: '.length)).find((item) => item.id === id);
  assert.ok(criterion && Array.isArray(criterion.checks) && criterion.checks.length > 0, `${INTENT}: criterion ${id} binds no checks`);
  return criterion.checks.map(globPattern);
}

// A modelled claim's run is a model case bound to intent 0002 criterion 3 that exercises one of its
// properties: a design that checks it, or a reachability or assumption case of it. Every property the
// claim names needs one, so a claim checked only by a case the criterion does not bind fails here.
function checkClaimRuns(read) {
  const patterns = criterionPatterns(read, '3');
  const lists = new Map();
  const missing = [];
  const claims = modelledClaims(read);
  for (const { claim, directory, properties } of claims) {
    if (!lists.has(directory)) lists.set(directory, caseList(read, directory));
    const bound = lists.get(directory).filter((item) => patterns.some((pattern) => pattern.test(caseName(directory, item))));
    const unrun = [...new Set(properties)].filter((property) => !bound.some((item) => (isDesign(item)
      ? checksProperty(read, directory, item, property)
      : /^(?:reach|assumption)_/u.test(item.config) && item.expect === 'violation' && item.of === property)));
    if (unrun.length > 0) missing.push(`${claim} (${directory}: ${unrun.join(', ')})`);
  }
  assert.deepEqual(missing, [], `modelled claims without a run bound to intent 0002 criterion 3: ${missing.join('; ')}`);
  return { modeled: claims.length };
}

module.exports = { CLAIMS, INTENT, SCENARIOS, acceptedPlanted, caseList, checkClaimCoverage, checkClaimDefects, checkClaimRuns };
