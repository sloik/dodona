'use strict';

const test = require('node:test');
const { matchEveryVector } = require('./vector-inventory.js');

test('both kernels match the committed vectors on Windows', () => {
  matchEveryVector(['windows']);
});
