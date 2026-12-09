'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const { resolve } = require('node:path');
const test = require('node:test');

const guidePath = 'docs/writing-a-provider.md';
const references = [
  { name: 'configuration', link: 'configuration.md', path: 'docs/configuration.md', marker: '# Configuration reference: `dodona.toml`' },
  { name: 'lock', link: '../protocol/lock.schema.json', path: 'protocol/lock.schema.json', schema: 'lock' },
  { name: 'policy', link: '../protocol/policy.schema.json', path: 'protocol/policy.schema.json', schema: 'policy' },
];

function referenceRows(guide) {
  const prose = [];
  let marker = '';
  let comment = false;
  for (const line of guide.split('\n')) {
    const fence = line.match(/^ {0,3}(`{3,}|~{3,})([^`\n]*)$/);
    if (marker) {
      if (fence && fence[1][0] === marker[0] && fence[1].length >= marker.length && !fence[2].trim()) marker = '';
    } else if (!comment && line.trimStart().startsWith('<') && !line.trimStart().startsWith('<!--')) {
      assert.fail('raw HTML blocks can hide provider references');
    } else if (comment || line.includes('<!--')) {
      for (const boundary of line.matchAll(/<!--|-->/g)) {
        if (boundary[0] === (comment ? '-->' : '<!--')) comment = !comment;
      }
    } else if (fence) {
      marker = fence[1];
      prose.push('');
    } else {
      prose.push(line);
    }
  }
  const heading = '\n## Where to look for the exact shape\n';
  const sections = prose.join('\n').split(heading);
  assert.equal(sections.length, 2, 'the provider guide needs exactly one visible reference section');
  const rows = sections[1].split('\n## ')[0].trim().split('\n');
  assert.match(rows[1] || '', /^\|\s*:?-+:?\s*\|\s*:?-+:?\s*\|$/,
    'the provider reference table needs a visible delimiter row');
  return rows.slice(2).map(row => /^\|[^|]*\|\s*\[[^\]`]+\]\(([^)\s]+)\)[^|]*\|\s*$/.exec(row)?.[1]);
}

function checkReferences(guide, read) {
  const links = referenceRows(guide);
  for (const reference of references) {
    assert.ok(links.includes(reference.link), `missing ${reference.name} reference in the provider guide`);
    const text = read(reference.path);
    if (reference.marker) {
      assert.ok(text.split('\n').includes(reference.marker), `missing ${reference.name} reference heading`);
    } else {
      const schema = JSON.parse(text);
      assert.ok(schema.required.includes(reference.schema), `wrong ${reference.name} reference schema`);
    }
  }
}

test('configuration, lock and policy each have a reference', () => {
  const root = resolve(__dirname, '../..');
  const read = path => fs.readFileSync(resolve(root, path), 'utf8');
  const guide = read(guidePath);
  checkReferences(guide, read);
  for (const { name, link } of references) {
    const finding = { message: `missing ${name} reference in the provider guide` };
    const plain = guide.replaceAll(`](${link})`, ']()');
    const syntax = `[${link.split('/').pop()}](${link})`;
    assert.ok(guide.includes(syntax), `the fixture needs the published ${name} link`);
    const literal = guide.replaceAll(syntax, `\`${syntax}\``);
    assert.throws(() => checkReferences(plain, read), finding);
    assert.throws(() => checkReferences(literal, read), finding);
    const hidden = guide.split('\n').map(line => line.includes(syntax) ? ['<?', line, '?>'].join('\n') : line).join('\n');
    assert.throws(() => checkReferences(hidden, read), /raw HTML blocks can hide provider references/);
  }
});
