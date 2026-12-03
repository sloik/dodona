'use strict';

const test = require('node:test');
const { inventory, suites } = require('./vector-inventory.js');

test('the canonical encoding and path suites have vectors', () => {
  for (const suite of Object.keys(suites)) {
    inventory(suite);
  }
});
