'use strict';

const test = require('node:test');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { checkClaimRuns } = require('./claim-coverage.js');

test('every modelled claim has a run bound to its criterion', () => {
  const counts = checkClaimRuns((path) => readFileSync(resolve(__dirname, '../..', path), 'utf8'));
  console.log(JSON.stringify(counts));
});
