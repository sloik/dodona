'use strict';

// The output-only trial of intent 0001 criterion 3 (output_trial.py beside it writes the record).
// Nothing the record says about a score is trusted: each run is scored afresh from its answer.

const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const path = require('node:path');

// Beside this file, not under the working directory: the combined trace stages the trial under
// out/output-trial/ and runs it from the trace root (#398).
const RECORD = path.join(__dirname, 'output-trial.record.json');
const MIN_RUNS = 5;
const DIGEST = /^sha256:[0-9a-f]{64}$/u;

function identity(text) {
  return `sha256:${crypto.createHash('sha256').update(text, 'utf8').digest('hex')}`;
}

// What the model was given: the question, then dodona's output.
function prompt(record) {
  return `${record.question}\n\nDodona output:\n${record.output}`;
}

// The pairs of a list of {intent, criterion} objects, or null if it is anything else.
function pairsOf(value) {
  if (!Array.isArray(value)) return null;
  const pairs = [];
  for (const item of value) {
    if (item === null || typeof item !== 'object' || Array.isArray(item)) return null;
    const keys = Object.keys(item).sort();
    if (keys.length !== 2 || keys[0] !== 'criterion' || keys[1] !== 'intent') return null;
    if (typeof item.intent !== 'string' || typeof item.criterion !== 'string') return null;
    pairs.push(`${item.intent}/${item.criterion}`);
  }
  return pairs;
}

// The criteria not shown, as dodona's output names them.
function expected(output) {
  const parsed = JSON.parse(output);
  assert.ok(parsed && typeof parsed === 'object' && !Array.isArray(parsed), 'the output must be one object');
  assert.deepEqual(Object.keys(parsed), ['criteria_not_shown'], 'the output must name only the criteria not shown');
  const pairs = pairsOf(parsed.criteria_not_shown);
  assert.ok(pairs !== null && pairs.length > 0, 'the sample project must have criteria not shown');
  assert.equal(new Set(pairs).size, pairs.length, 'the output repeats a criterion');
  return new Set(pairs);
}

// An answer is exact when the whole answer, or the one fenced block it consists of, is one JSON value:
// a list of {intent, criterion} objects, or an object whose only field is such a list, naming each
// criterion not shown once and nothing else.
function exact(answer, wanted) {
  let body = answer.trim();
  const fenced = /^```(?:json)?\n([\s\S]*?)\n?```$/u.exec(body);
  if (fenced !== null) body = fenced[1];
  let value;
  try {
    value = JSON.parse(body);
  } catch {
    return false;
  }
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    const fields = Object.values(value);
    if (fields.length !== 1) return false;
    [value] = fields;
  }
  const pairs = pairsOf(value);
  return pairs !== null && pairs.length === wanted.size && new Set(pairs).size === pairs.length
    && pairs.every(pair => wanted.has(pair));
}

// Judges the record and returns each model's rate of exact answers.
function judge(raw) {
  const record = JSON.parse(raw);
  assert.equal(record.grade, 'self', 'whoever ran the trial grades it self');
  assert.ok(typeof record.question === 'string' && record.question.length > 0, 'the record must state its question');
  assert.ok(typeof record.output === 'string', 'the record must hold the output the models were given');
  const wanted = expected(record.output);
  assert.ok(typeof record.temperature === 'number' && record.temperature > 0, 'each run must sample');
  assert.ok(Number.isInteger(record.max_tokens) && record.max_tokens > 0, 'the record must state its token limit');
  assert.ok(Array.isArray(record.models) && record.models.length > 0, 'the record must name its models');
  const text = prompt(record);
  const names = new Set();
  const rates = [];
  for (const model of record.models) {
    assert.ok(typeof model.model === 'string' && model.model.length > 0, 'each model must be named');
    assert.ok(!names.has(model.model), `model ${model.model} is listed twice`);
    names.add(model.model);
    assert.match(model.weights, DIGEST, `model ${model.model} must name the digest of its weights`);
    assert.ok(typeof model.less_capable === 'string' && model.less_capable.trim().length > 0,
      `model ${model.model} must say why it counts as less capable`);
    assert.ok(Number.isInteger(model.runs_declared) && model.runs_declared >= MIN_RUNS,
      `model ${model.model} must declare at least ${MIN_RUNS} runs`);
    assert.ok(Array.isArray(model.runs), `model ${model.model} must list its runs`);
    assert.equal(model.runs.length, model.runs_declared, `model ${model.model} lists other runs than it declares`);
    const seeds = new Set();
    let hits = 0;
    for (const run of model.runs) {
      assert.ok(Number.isInteger(run.seed) && !seeds.has(run.seed), `model ${model.model} repeats or lacks a seed`);
      seeds.add(run.seed);
      assert.equal(run.prompt, identity(text), `a run of ${model.model} was not given the recorded output`);
      assert.equal(typeof run.answer, 'string', `a run of ${model.model} has no answer`);
      if (exact(run.answer, wanted)) hits += 1;
    }
    rates.push({ model: model.model, exact: hits, of: model.runs.length, seeds });
  }
  // Only a request the endpoint refused before it was sent is left out, and each one is listed.
  assert.ok(Array.isArray(record.not_sent), 'the record must list the requests that were never sent');
  const leftOut = new Set();
  for (const left of record.not_sent) {
    const rate = rates.find(entry => entry.model === left.model);
    assert.ok(rate !== undefined && Number.isInteger(left.seed) && !rate.seeds.has(left.seed)
      && typeof left.reason === 'string' && left.reason.length > 0, 'a request left out must name its model, seed and reason');
    const key = `${left.model}\u0000${left.seed}`;
    assert.ok(!leftOut.has(key), `a request of ${left.model} is left out twice with one seed`);
    leftOut.add(key);
  }
  return rates.map(({ model, exact, of }) => ({ model, exact, of }));
}

module.exports = { MIN_RUNS, RECORD, exact, expected, judge, prompt };
