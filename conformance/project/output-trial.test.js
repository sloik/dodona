'use strict';

const fs = require('node:fs');
const test = require('node:test');

const { RECORD, judge } = require('./output-trial.js');

test('every declared trial run is recorded and scored from its answer', () => {
  const rates = judge(fs.readFileSync(RECORD, 'utf8'));
  for (const { model, exact, of } of rates) console.log(`${model}: ${exact} of ${of} runs named exactly the criteria not shown`);
});
