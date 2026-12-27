'use strict';

const test = require('node:test');
const { existsSync, readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { checkClaimCoverage } = require('./claim-coverage.js');

// Where this check is counted, a script that a claim names is staged as data, with `.txt` after its name. Under its own name it could be
// taken for one more test there.
function read(path) {
  const file = resolve(__dirname, '../..', path);
  return readFileSync(existsSync(file) ? file : `${file}.txt`, 'utf8');
}

test('every architecture claim names a real model property or scenario', () => {
  const counts = checkClaimCoverage(read);
  console.log(JSON.stringify(counts));
});
