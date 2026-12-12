'use strict';

const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const suites = {
  canonical: ['canonical.json', ['accept', 'reject']],
  path: ['paths.json', ['accept', 'reject', 'reject_bytes', 'collisions']],
};

function readVectorInput(path, encoding) {
  return readFileSync(join(__dirname, '..', '..', path), encoding);
}

function inventory(suite) {
  const [file, groups] = suites[suite];
  const raw = readVectorInput(`conformance/vectors/${file}`);
  const vectors = JSON.parse(raw);
  let count = 0;
  for (const group of groups) {
    const cases = vectors[group];
    assert.ok(Array.isArray(cases) && cases.length > 0, `${suite} vector group ${group} is empty`);
    count += cases.length;
  }
  return { count, digest: `sha256:${createHash('sha256').update(raw).digest('hex')}` };
}

const tree = /^[a-f0-9]{40}(?:[a-f0-9]{24})?$/u;
const digestIdentity = /^sha256:[a-f0-9]{64}$/u;

function receiptLine(line, name) {
  const value = JSON.parse(line);
  assert.equal(JSON.stringify(value), line, `${name} receipt line is not compact unique JSON`);
  return value;
}

function rustBuild(platform, commit, kernelTree) {
  const name = `${platform}/rust-build.json`;
  const raw = readVectorInput(`evidence/vectors/${name}`, 'utf8');
  assert.ok(raw.endsWith('\n'), `${name} is missing the complete build record`);
  const result = receiptLine(raw.slice(0, -1), name);
  assert.match(result.binary, digestIdentity, `${name} has no executable digest`);
  assert.deepEqual(result, { commit, platform, kernel_tree: kernelTree, binary: result.binary },
    `${name} names a different checkout, platform or Rust source tree`);
  return result.binary;
}

// Each platform set is checked by its own evidence file, which declares one test, so the criterion
// for one set cannot pass on the receipts of another.
function matchEveryVector(platforms) {
  const { commit, judges, rust_tree: rustTree, javascript_tree: javascriptTree } = JSON.parse(readVectorInput('evidence/source.json'));
  for (const id of [commit, rustTree, javascriptTree]) {
    assert.match(id, tree);
  }
  assert.deepEqual(Object.keys(judges).sort(), Object.keys(suites).sort());
  const builds = Object.fromEntries(platforms.map((platform) => [platform, rustBuild(platform, commit, rustTree)]));
  for (const suite of Object.keys(suites)) {
    const { count, digest } = inventory(suite);
    assert.match(judges[suite], digestIdentity);
    const expected = { vectors: count, matched: count, all_matched: true, unfinished: 0, rejected: [] };
    for (const platform of platforms) {
      for (const kernel of ['rust', 'javascript']) {
        const name = `${platform}/${kernel}-${suite}.log`;
        const raw = readVectorInput(`evidence/vectors/${name}`, 'utf8');
        assert.ok(raw.endsWith('\n'), `${name} is missing the complete footer line`);
        const [header, result, ...extra] = raw.slice(0, -1).split(/\r?\n/u);
        assert.equal(extra.length, 0, `${name} has additional results`);
        const runtime = kernel === 'rust' ? builds[platform] : javascriptTree;
        assert.deepEqual(receiptLine(header, name), { commit, platform, kernel, suite, vectors: digest, judge: judges[suite], runtime },
          `${name} names a different checkout, vector file or producer`);
        assert.deepEqual(receiptLine(result, name), expected, `${name} did not match every vector`);
      }
    }
  }
}

module.exports = { inventory, matchEveryVector, readVectorInput, suites };
