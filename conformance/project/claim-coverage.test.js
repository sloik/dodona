'use strict';

const test = require('node:test');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { checkClaimCoverage } = require('./claim-coverage.js');

test('every architecture claim names a real model property or scenario', () => {
  const counts = checkClaimCoverage((path) => readFileSync(resolve(__dirname, '../..', path), 'utf8'));
  console.log(JSON.stringify(counts));
});
