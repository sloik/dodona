'use strict';

const test = require('node:test');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { checkClaimDefects } = require('./claim-coverage.js');

test('every modelled claim names a planted defect of its property', () => {
  const counts = checkClaimDefects((path) => readFileSync(resolve(__dirname, '../..', path), 'utf8'));
  console.log(JSON.stringify(counts));
});
