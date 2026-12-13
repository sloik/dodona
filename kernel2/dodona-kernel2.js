#!/usr/bin/env node
'use strict';
// The second dodona kernel. Reads standard input, prints one JSON object.
//
//     node dodona-kernel2.js scenario | canonical | key | path | path-set | states | ledger-append | ledger-read | check | status | run
//     node dodona-kernel2.js session --deadline-ms N --max-line N --max-log N -- <provider command>
//
// The rules are pure functions. This file reads the kernel's own input and output;
// session.js, check.js and the modules they use start and talk to the commands a
// host is given (a provider, an executor), and ledger-file.js keeps the ledger file.

const fs = require('node:fs');
const { runScenario } = require('./scenario');
const { judgeStates } = require('./states');
const { canonicalize } = require('./canonical');
const { checkPath, findCollisions } = require('./paths');
const { coreKey } = require('./identity');
const ledgerFile = require('./ledger-file');
const strictJson = require('./strict-json');
const { plain } = require('./plain');
const { runSession } = require('./session');
const { runCheck } = require('./check');
const { projectStatus } = require('./project-status');
const { projectRun } = require('./project-run');
const { MAX_DEPTH: WIRE_DEPTH } = require('./wire');

// How deep a command's input may nest (conformance/README.md, "How a kernel is judged";
// issue 210): 64 levels, as the wire counts them, for every command but `scenario` and
// `states`, which read 128, since a judged scenario carries whole ledger entries of up
// to 64 levels inside its steps.
const SCENARIO_DEPTH = 128;

function decodeText(bytes) {
  try {
    return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes);
  } catch (error) {
    return null;
  }
}

// Reads an input as strictly as the canonical encoding writes: bytes that are not
// UTF-8, a repeated key, or a number that is not an integer make the whole input
// refused, and the command stops with a status other than 0. So does input nested deeper
// than `maxDepth`, judged after every other problem of the text.
function readInput(bytes, maxDepth) {
  const text = decodeText(bytes);
  if (text === null) throw new Error('input is not UTF-8');
  const read = strictJson.read(text, { maxDepth });
  if (read.refused !== undefined) throw new Error(`input refused: ${read.refused}`);
  return plain(read.value);
}

// The check command's input, or null when it is not JSON at all or nests deeper than
// the wire's 64 levels: the check refuses that, as any input without its shape, with `bad-input`.
function readCheckInput(bytes) {
  try {
    return readInput(bytes, WIRE_DEPTH);
  } catch (error) {
    return null;
  }
}

function parseHex(text) {
  if (typeof text !== 'string' || text.length % 2 !== 0 || !/^[0-9a-fA-F]*$/.test(text)) {
    throw new Error('hex must be an even number of hexadecimal digits');
  }
  return Buffer.from(text, 'hex');
}

const commands = {
  scenario: (bytes) => runScenario(readInput(bytes, SCENARIO_DEPTH)),
  states: (bytes) => judgeStates(readInput(bytes, SCENARIO_DEPTH)),
  canonical: (bytes) => {
    const text = decodeText(bytes);
    return text === null ? { refused: 'not-json' } : canonicalize(text, { maxDepth: WIRE_DEPTH });
  },
  path: (bytes) => checkPath(parseHex(readInput(bytes, WIRE_DEPTH).hex)),
  key: (bytes) => {
    const text = decodeText(bytes);
    return text === null ? { refused: 'not-json' } : coreKey(text);
  },
  // No limit here: the append itself measures the depth of the whole request
  // (ledger.tooDeep), its outermost object at level 1, and answers a request nested deeper
  // than a reader reads `bad-request`, as the contract asks of this command.
  'ledger-append': (bytes) => ledgerFile.append(readInput(bytes)),
  'ledger-read': (bytes) => ledgerFile.read(readInput(bytes, WIRE_DEPTH)),
  'path-set': (bytes) => ({ collisions: findCollisions(readInput(bytes, WIRE_DEPTH).paths) }),
  check: (bytes) => runCheck(readCheckInput(bytes)),
  // Reads its own input: whatever it is given, it answers with one object and exits 0.
  status: (bytes) => projectStatus(bytes),
  // As status: whatever it is given, it answers with one object and exits 0.
  run: (bytes) => projectRun(bytes),
};

// Commands that read no standard input, given the rest of the command line.
const noInput = {
  session: (argv) => runSession(argv),
};

const USAGE = 'usage: dodona-kernel2.js scenario | canonical | key | path | path-set | states | ledger-append | ledger-read | check | status | run\n'
  + '       dodona-kernel2.js session --deadline-ms N --max-line N --max-log N -- <provider command>\n';

// The status a command ends with when its answer could not be written in full: never 0,
// so a caller that reads the status alone does not take an answer nobody received for one,
// and not 2, which means input the command could not handle (issue 207).
const NOT_WRITTEN = 1;

// The status to end with once the write of the answer is done: `code`, unless it failed.
function statusAfterWrite(error, code) {
  return error ? NOT_WRITTEN : code;
}

// A failed write of the answer is also reported as an event on standard output (EPIPE when
// whatever read it has gone). Without this it would be an uncaught crash; with it, the
// exit is deliberate.
process.stdout.on('error', (error) => process.exit(statusAfterWrite(error, 0)));

// Prints the answer, then ends the process: a process a provider left behind and that
// was ended must not keep this one waiting on a stream it held. Every command's answer
// is printed here.
function finish(answer, code) {
  const text = answer === undefined ? '' : `${JSON.stringify(answer)}\n`;
  process.stdout.write(text, (error) => process.exit(statusAfterWrite(error, code)));
}

function fail(error) {
  process.stderr.write(`error: ${error.message}\n`, () => process.exit(2));
}

function main() {
  const name = process.argv[2];
  // Only a command's own name counts: `constructor` or `toString` names no command.
  if (Object.hasOwn(noInput, name)) {
    Promise.resolve().then(() => noInput[name](process.argv.slice(3))).then((answer) => finish(answer, 0), fail);
    return;
  }
  const command = Object.hasOwn(commands, name) ? commands[name] : undefined;
  if (command === undefined) {
    process.stderr.write(USAGE);
    process.exitCode = 2;
    return;
  }
  let answer;
  try {
    answer = command(fs.readFileSync(0));
  } catch (error) {
    fail(error);
    return;
  }
  if (answer instanceof Promise) {
    answer.then((value) => finish(value, 0), fail);
    return;
  }
  finish(answer, 0);
}

main();
