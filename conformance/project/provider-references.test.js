'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');

const guidePath = 'docs/writing-a-provider.md';
const references = [
  { name: 'configuration', link: 'configuration.md', path: 'docs/configuration.md', marker: '# Configuration reference: `dodona.toml`' },
  { name: 'lock', link: '../protocol/lock.schema.json', path: 'protocol/lock.schema.json', schema: 'lock' },
  { name: 'policy', link: '../protocol/policy.schema.json', path: 'protocol/policy.schema.json', schema: 'policy' },
];

function checkReferences(guide, read) {
  const heading = '\n## Where to look for the exact shape\n';
  const sections = guide.split(heading);
  assert.equal(sections.length, 2, 'the provider guide needs exactly one reference section');
  const rows = sections[1].split('\n## ')[0].split('\n').filter(line => line.startsWith('| '));
  for (const reference of references) {
    assert.ok(rows.some(row => row.includes(`](${reference.link})`)), `missing ${reference.name} reference in the provider guide`);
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
  const read = path => fs.readFileSync(path, 'utf8');
  const guide = read(guidePath);
  checkReferences(guide, read);
  for (const { name, link } of references) {
    const altered = guide.replaceAll(`](${link})`, ']()');
    assert.throws(() => checkReferences(altered, read), {message: `missing ${name} reference in the provider guide`});
  }
});
