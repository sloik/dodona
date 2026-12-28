'use strict';
// Tests of the run command's first parts (project-run.js): its additions to step 1, and
// the plan of step 10. Run alone: node --test kernel2/test-run.js
//
// Each refusal starts from an input that is accepted (the control) and breaks one rule,
// so that rule alone stands between it and acceptance: a guard removed turns its test
// red. Guards are removed for real, in a disposable copy, at the end.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const {
  preflight, preflightBytes, diskName, planOf, countsOf, planRun, closeSessions, afterClosing, startCheck, exchange, checkAll, batchWait,
  executeBatch, recordVerdicts, notAnswered, runProject,
} = require('./project-run');
const { runKey, shapeProblem, firstLineReader } = require('./check');
const crypto = require('node:crypto');
const { Stop, projectStatus } = require('./project-status');
const ledgerFile = require('./ledger-file');
const { identityOf } = require('./identity');

const noLinks = process.platform === 'win32';

// A project with one provider's code, a folder for the run's ledger and one for the
// owner's; no ledger exists yet.
function project() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-run-'));
  fs.mkdirSync(path.join(root, 'code'));
  fs.writeFileSync(path.join(root, 'code', 'check.py'), 'print(1)\n');
  fs.writeFileSync(path.join(root, 'dodona.toml'), '[project]\n');
  fs.writeFileSync(path.join(root, 'm.txt'), 'm\n');
  fs.mkdirSync(path.join(root, 'l'));
  fs.mkdirSync(path.join(root, 'records'));
  return root;
}

function input(root, change = {}) {
  return {
    root,
    project: 'dodona.toml',
    site: {
      platform: { os: 'linux', arch: 'x86_64' },
      writer: 'w',
      runner: 'r0',
      tools: [],
      providers: { 't.check': { command: ['provider'], code: ['code/check.py'] } },
      deadline_ms: 1000,
    },
    policy: { required: [], min_hard_gates: 1, floors: {}, not_applied: [] },
    policy_source: 'policy.toml',
    ledgers: ['l/run.ledger'],
    owner_ledger: 'records/owner.ledger',
    ledger: 'l/run.ledger',
    executor: ['executor'],
    transcript: 'l/transcript.json',
    ...change,
  };
}

function outcome(asked, run = preflight) {
  try {
    run(asked);
    return 'ready';
  } catch (error) {
    if (error instanceof Stop) return error.reason;
    throw error;
  }
}

function withProject(body) {
  const root = project();
  try {
    body(root);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test('names compare as NFC of the case-folded NFC', () => {
  assert.equal(diskName('Records/Owner.Ledger'), diskName('records/owner.ledger'));
  assert.equal(diskName('records/ownér.ledger'), diskName('records/ownér.ledger'));
  assert.equal(diskName('straße'), diskName('STRASSE'));
  assert.equal(diskName('É'), 'é'); // composed again after folding
  assert.notEqual(diskName('records/owner.ledger'), diskName('records/owner.ledger.lock'));
});

test('the control: a run input with and without a transcript is accepted', () => {
  withProject((root) => {
    const digests = preflight(input(root));
    assert.deepEqual([...digests.keys()], ['t.check']);
    assert.match(digests.get('t.check'), /^[0-9a-f]{16}$/);
    const without = input(root);
    delete without.transcript;
    assert.equal(outcome(without), 'ready');
    // A ledger listed second, and one already there, are fine.
    fs.writeFileSync(path.join(root, 'l', 'run.ledger'), '');
    assert.equal(outcome(input(root, { ledgers: ['l/a.ledger', 'l/run.ledger'] })), 'ready');
  });
});

test('ledger: the last of ledgers, relative, and never the owner\'s by name', () => {
  withProject((root) => {
    const owner = 'records/owner.ledger';
    for (const [change, why] of [
      [{ ledgers: 5 }, 'ledgers that are not a list'],
      [{ ledgers: ['l/run.ledger', 7] }, 'a ledger that is not a string'],
      [{ ledger: 'l/other.ledger' }, 'a ledger not listed among the ledgers'],
      [{ ledgers: ['l/run.ledger', 'l/other.ledger'] }, "the run's ledger listed before another"],
      [{ ledgers: ['l/run.ledger', 'l/other.ledger', 'l/run.ledger'] }, "the run's ledger listed first and last"],
      [{ ledger: undefined }, 'no ledger'],
      [{ ledger: '/l/run.ledger', ledgers: ['/l/run.ledger'] }, 'a ledger that is not relative'],
      [{ ledger: owner, ledgers: [owner] }, "the owner's ledger, not yet written"],
      [{ ledger: 'Records/owner.ledger', ledgers: ['Records/owner.ledger'] }, "the owner's ledger in other case"],
      [{ ledger: 'records/ownér.ledger', ledgers: ['records/ownér.ledger'], owner_ledger: 'records/ownér.ledger' },
        "the owner's ledger in the other Unicode form"],
      [{ owner_ledger: 7 }, 'an owner ledger that is not a string'],
    ]) {
      const asked = input(root, change);
      if (change.ledger === undefined && Object.hasOwn(change, 'ledger')) delete asked.ledger;
      assert.equal(outcome(asked), 'bad-input', why);
    }
  });
});

test('ledger: never the owner\'s as the operating system identifies files', () => {
  withProject((root) => {
    fs.writeFileSync(path.join(root, 'records', 'owner.ledger'), '');
    fs.linkSync(path.join(root, 'records', 'owner.ledger'), path.join(root, 'l', 'run.ledger'));
    assert.equal(outcome(input(root)), 'bad-input', 'a hard link to the owner\'s ledger');
  });
  withProject((root) => {
    // The same bytes in another file are another ledger.
    fs.writeFileSync(path.join(root, 'records', 'owner.ledger'), '');
    fs.writeFileSync(path.join(root, 'l', 'run.ledger'), '');
    assert.equal(outcome(input(root)), 'ready');
  });
});

test('ledger: reached without a link', { skip: noLinks }, () => {
  withProject((root) => {
    fs.mkdirSync(path.join(root, 'real'));
    fs.symlinkSync(path.join(root, 'real'), path.join(root, 'lk'));
    assert.equal(outcome(input(root, { ledger: 'lk/run.ledger', ledgers: ['lk/run.ledger'] })), 'bad-input', 'behind a linked folder');
    fs.writeFileSync(path.join(root, 'real', 'run.ledger'), '');
    fs.symlinkSync(path.join(root, 'real', 'run.ledger'), path.join(root, 'l', 'run.ledger'));
    assert.equal(outcome(input(root)), 'bad-input', 'itself a link');
  });
});

test('executor: a non-empty list of strings, none holding a NUL', () => {
  withProject((root) => {
    for (const executor of [undefined, [], 'executor', [7], ['run\u0000x'], ['a', 'b\u0000']]) {
      const asked = input(root, { executor });
      if (executor === undefined) delete asked.executor;
      assert.equal(outcome(asked), 'bad-input', JSON.stringify(executor));
    }
    assert.equal(outcome(input(root, { executor: ['', 'x'] })), 'ready', 'an empty word is still a string');
  });
});

test('transcript: by name, no ledger, no ledger\'s lock and not the project file', () => {
  withProject((root) => {
    for (const [transcript, change, why] of [
      [null, {}, 'given, and not a path'],
      ['', {}, 'empty'],
      ['trans\u0000cript.json', {}, 'a NUL'],
      ['l/../t.json', {}, 'a dot segment'],
      ['l/run.ledger', {}, 'a ledger'],
      ['l/RUN.ledger', {}, 'a ledger in other case'],
      ['l/run.ledger.lock', {}, "a ledger's lock"],
      ['l/run.ledger.LOCK', {}, "a ledger's lock in other case"],
      ['l/a.ledger', { ledgers: ['l/a.ledger', 'l/run.ledger'] }, 'another ledger'],
      ['records/owner.ledger', {}, "the owner's ledger"],
      ['records/owner.ledger.lock', {}, "the owner's ledger's lock"],
      ['l/rún.ledger', { ledgers: ['l/rún.ledger'], ledger: 'l/rún.ledger' }, 'a ledger in the other Unicode form'],
      ['l/PROJ.toml', { project: 'l/proj.toml' }, 'the project file in other case'],
    ]) {
      assert.equal(outcome(input(root, { transcript, ...change })), 'bad-input', why);
    }
  });
});

test('transcript: a new file in a folder that is there', () => {
  withProject((root) => {
    assert.equal(outcome(input(root, { transcript: 'm.txt' })), 'bad-input', 'a file that is there');
    assert.equal(outcome(input(root, { transcript: 'nowhere/t.json' })), 'bad-input', 'a folder that is not there');
    assert.equal(outcome(input(root, { transcript: 'm.txt/t.json' })), 'bad-input', 'under a file');
    assert.equal(outcome(input(root, { transcript: 'l' })), 'bad-input', 'a folder');
    assert.equal(outcome(input(root, { transcript: 't.json' })), 'ready', 'at the root');
  });
});

test('transcript: reached without a link, and a link to nothing is there', { skip: noLinks }, () => {
  withProject((root) => {
    fs.mkdirSync(path.join(root, 'real'));
    fs.symlinkSync(path.join(root, 'real'), path.join(root, 'lk'));
    assert.equal(outcome(input(root, { transcript: 'lk/t.json' })), 'bad-input', 'behind a linked folder');
    fs.symlinkSync(path.join(root, 'missing'), path.join(root, 'l', 't.json'));
    assert.equal(outcome(input(root, { transcript: 'l/t.json' })), 'bad-input', 'a link to nothing');
  });
});

test('the run\'s fields come before the status command\'s step 1', { skip: noLinks || process.getuid?.() === 0 }, () => {
  withProject((root) => {
    // Status step 1 alone: root not a folder, and no path resolved against the working folder.
    assert.equal(outcome(input('')), 'bad-input');
    assert.equal(outcome(input('', { transcript: 'm.txt' })), 'bad-input');
    // A code file that cannot be read is unreadable-file at the status command's step 1 ...
    fs.chmodSync(path.join(root, 'code', 'check.py'), 0o000);
    try {
      assert.equal(outcome(input(root)), 'unreadable-file');
      // ... but a run field broken as well is found first.
      assert.equal(outcome(input(root, { executor: [] })), 'bad-input');
      assert.equal(outcome(input(root, { transcript: 'm.txt' })), 'bad-input');
      assert.equal(outcome(input(root, { ledger: 'l/other.ledger' })), 'bad-input');
    } finally {
      fs.chmodSync(path.join(root, 'code', 'check.py'), 0o644);
    }
  });
});

test('the bytes of standard input to ready or a refusal', () => {
  withProject((root) => {
    assert.equal(preflightBytes(Buffer.from('{"root":')).refused, 'bad-input');
    assert.equal(preflightBytes(Buffer.from('[]')).refused, 'bad-input');
    const refused = preflightBytes(Buffer.from(JSON.stringify(input(root, { executor: [] }))));
    assert.deepEqual(Object.keys(refused), ['refused', 'detail']);
    assert.ok(preflightBytes(Buffer.from(`${JSON.stringify(input(root))}\n`)).ready instanceof Map);
  });
});

test('a segment ending in a dot or a space: always in the ledgers written and excluded, with a transcript in all it is compared with', () => {
  withProject((root) => {
    const without = (change) => {
      const asked = input(root, change);
      delete asked.transcript;
      return outcome(asked);
    };
    // Always: the run's ledger and the owner's.
    for (const ledger of ['l/run.ledger.', 'l/run.ledger ', 'l./run.ledger', 'l /run.ledger']) {
      assert.equal(without({ ledger, ledgers: [ledger] }), 'bad-input', JSON.stringify(ledger));
    }
    for (const owner of ['records/owner.ledger.', 'records/owner.ledger ', 'records./owner.ledger']) {
      assert.equal(without({ owner_ledger: owner }), 'bad-input', JSON.stringify(owner));
    }
    // With a transcript: it, every ledger listed and the project file.
    for (const [change, why] of [
      [{ transcript: 'l/t.json.' }, 'the transcript'],
      [{ transcript: 'l/t.json ' }, 'the transcript, a space'],
      [{ ledgers: ['x/other.ledger.', 'l/run.ledger'] }, 'another ledger listed'],
      [{ ledgers: ['x /other.ledger', 'l/run.ledger'] }, 'another ledger listed, a folder'],
      [{ project: 'dodona.toml.' }, 'the project file'],
      [{ project: 'p /dodona.toml' }, 'the project file, a folder'],
    ]) {
      assert.equal(outcome(input(root, change)), 'bad-input', why);
    }
    // Without a transcript, the other ledgers listed and the project are not judged so.
    assert.equal(without({ ledgers: ['x/other.ledger.', 'l/run.ledger'] }), 'ready');
    assert.equal(without({ project: 'dodona.toml.' }), 'ready');
    // A dot or a space elsewhere in a segment is fine.
    for (const ledger of ['l/.run.ledger', 'l/run..ledger', 'l/run ledger', 'l/ run.ledger']) {
      assert.equal(outcome(input(root, { ledger, ledgers: [ledger] })), 'ready', JSON.stringify(ledger));
    }
    assert.equal(outcome(input(root, { transcript: 'l/.t.json' })), 'ready');
  });
});

test('planted: a run ledger ending in a dot is let through once only the owner\'s is judged', () => {
  const damaged = planted('endsInDotOrSpace(ledger) || endsInDotOrSpace(ownerRel)', 'endsInDotOrSpace(ownerRel)').preflight;
  withProject((root) => {
    const asked = input(root, { ledger: 'l/run.ledger.', ledgers: ['l/run.ledger.'] });
    delete asked.transcript;
    assert.equal(outcome(asked), 'bad-input');
    assert.equal(outcome(asked, damaged), 'ready');
  });
});

test('planted: with a transcript, a project file ending in a dot is let through once it is not spelt-checked', () => {
  const damaged = planted('...(isRelative(project) ? [project] : [])', '').preflight;
  withProject((root) => {
    const asked = input(root, { project: 'dodona.toml.' });
    assert.equal(outcome(asked), 'bad-input');
    assert.equal(outcome(asked, damaged), 'ready');
  });
});

// A copy of project-run.js with one guard removed, loaded beside the real modules. The
// needle must be found exactly once, so a plant that changes nothing cannot pass.
function planted(needle, replacement) {
  const source = fs.readFileSync(path.join(__dirname, 'project-run.js'), 'utf8');
  assert.equal(source.split(needle).length, 2, `the needle ${needle} is in project-run.js once`);
  const damaged = source.replace(needle, replacement)
    .replace(/require\('\.\/([^']+)'\)/g, (whole, name) => `require(${JSON.stringify(path.join(__dirname, name))})`);
  const where = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-planted-'));
  try {
    fs.writeFileSync(path.join(where, 'project-run.js'), damaged);
    return require(path.join(where, 'project-run.js'));
  } finally {
    fs.rmSync(where, { recursive: true, force: true });
  }
}

test('planted: comparing the owner\'s ledger by exact path lets another spelling through', () => {
  const damaged = planted('diskName(ledger) === diskName(ownerRel)', 'ledger === ownerRel').preflight;
  withProject((root) => {
    const asked = input(root, { ledger: 'Records/owner.ledger', ledgers: ['Records/owner.ledger'] });
    assert.equal(outcome(asked), 'bad-input');
    assert.equal(outcome(asked, damaged), 'ready');
  });
});

test('planted: a transcript checked against ledgers but not their locks takes the owner\'s lock', () => {
  const damaged = planted('[rel, `${rel}.lock`]', '[rel]').preflight;
  withProject((root) => {
    const asked = input(root, { transcript: 'records/owner.ledger.lock' });
    assert.equal(outcome(asked), 'bad-input');
    assert.equal(outcome(asked, damaged), 'ready');
  });
});

// Step 10, the plan. A snapshot as the status command's steps 2 to 10 leave it, given
// as listed (not yet sorted), rejected and the status rules' report.
function snapshotWith(listed, statuses, unchecked = [], policy = {}) {
  const obligations = {};
  for (const [name, status] of Object.entries(statuses)) obligations[name] = status === 'unknown' ? { status, reason: 'never-run' } : { status };
  return { judged: { policy }, obligations: { listed, unchecked }, report: { obligations } };
}

const MIXED = snapshotWith(
  [{ binding: 'zeta', name: 'a1' }, { binding: 'alpha', name: 'z1' }, { binding: 'alpha', name: 'c1' }, { binding: 'alpha', name: 'b1' }, { binding: 'zeta', name: 'z2' }],
  { a1: 'passed', z1: 'unknown', c1: 'conflict', b1: 'failed', z2: 'unknown' },
  ['ghost', 'z2'],
);

const MIXED_PLAN = {
  obligations: 5,
  check: [{ binding: 'alpha', name: 'z1' }, { binding: 'zeta', name: 'z2' }],
  reused: [{ binding: 'alpha', name: 'b1', status: 'failed' }, { binding: 'alpha', name: 'c1', status: 'conflict' }, { binding: 'zeta', name: 'a1', status: 'passed' }],
  known_unsupported: 0,
  not_checkable: ['ghost', 'z2'],
};

test('plan: a pass below the isolation minimum is checked again, a failure and a conflict are not', () => {
  const names = ['none', 'less', 'enough', 'more', 'failed', 'conflict'];
  const words = { none: undefined, less: 'none', enough: 'best-effort', more: 'enforced', failed: 'none', conflict: 'none' };
  const checked = (policy) => {
    const statuses = Object.fromEntries(names.map((name) => [name, ['failed', 'conflict'].includes(name) ? name : 'passed']));
    const snapshot = snapshotWith(names.map((name) => ({ binding: 'b', name })), statuses, [], policy);
    for (const name of names) if (words[name]) snapshot.report.obligations[name].isolation = words[name];
    return planOf(snapshot).check.map(({ name }) => name);
  };
  assert.deepEqual(checked({ min_isolation: 'best-effort' }), ['less', 'none']);
  assert.deepEqual(checked({ min_isolation: 'enforced' }), ['enough', 'less', 'none']);
  assert.deepEqual(checked({ min_isolation: 'none' }), []);
  assert.deepEqual(checked({}), []);
});

test('plan: unknown is checked, passed, failed and conflict reused, by binding and then name', () => {
  assert.deepEqual(planOf(MIXED), MIXED_PLAN);
  // A name both listed and rejected is checked as listed; one only rejected is only counted.
  const counts = countsOf(planOf(MIXED), ['passed', 'refused']);
  assert.deepEqual(Object.keys(counts), ['obligations', 'reused', 'known_unsupported', 'checked', 'passed', 'failed', 'error', 'unavailable', 'unsupported', 'refused', 'not_checkable']);
  assert.deepEqual(counts, { obligations: 5, reused: 3, known_unsupported: 0, checked: 2, passed: 1, failed: 0, error: 0, unavailable: 0, unsupported: 0, refused: 1, not_checkable: 2 });
  assert.throws(() => countsOf(planOf(MIXED), []), /exactly one outcome/);
  assert.throws(() => countsOf(planOf(MIXED), ['passed', 'maybe']), /exactly one outcome/);
});

test('counts: every planned check has an outcome given at its own place', () => {
  const plan = planOf(MIXED); // two checks
  // Holes: `every` and `filter` pass over them, so a list with none given looked complete.
  for (const outcomes of [new Array(2), [, 'passed'], ['passed', ,], Object.assign(new Array(2), { 1: 'failed' })]) { // eslint-disable-line no-sparse-arrays
    assert.equal(outcomes.length, 2);
    assert.throws(() => countsOf(plan, outcomes), /exactly one outcome/, JSON.stringify(outcomes));
  }
  for (const outcomes of [{ length: 2, 0: 'passed', 1: 'passed' }, 'pp', undefined, ['passed', 'passed', 'passed'], ['passed', undefined]]) {
    assert.throws(() => countsOf(plan, outcomes), /exactly one outcome/, String(outcomes));
  }
  // The same outcomes in either order give the same counts, in the contract's key order.
  const counted = countsOf(plan, ['unsupported', 'unavailable']);
  assert.deepEqual(counted, countsOf(plan, ['unavailable', 'unsupported']));
  assert.deepEqual(Object.entries(counted), [['obligations', 5], ['reused', 3], ['known_unsupported', 0], ['checked', 2], ['passed', 0], ['failed', 0], ['error', 0],
    ['unavailable', 1], ['unsupported', 1], ['refused', 0], ['not_checkable', 2]]);
});

test('plan: a listed obligation the report gives no status of its own is a fault, not a plan', () => {
  const listed = [{ binding: 'b', name: 'o1' }, { binding: 'b', name: 'o2' }];
  assert.throws(() => planOf(snapshotWith(listed, { o1: 'passed' })), /no status of its own/, 'missing');
  assert.throws(() => planOf(snapshotWith(listed, { o1: 'passed', o2: 'maybe' })), /no status of its own/, 'not a status');
  // A name an ordinary assignment cannot make an own key of: the report has no entry for it.
  const report = { obligations: {} };
  report.obligations.__proto__ = { status: 'passed' };
  assert.equal(Object.hasOwn(report.obligations, '__proto__'), false);
  assert.throws(() => planOf({ judged: { policy: {} }, obligations: { listed: [{ binding: 'b', name: '__proto__' }], unchecked: [] }, report }), /no status of its own/);
  // Given as its own key, the same name is planned as any other.
  const own = { obligations: JSON.parse('{"__proto__": {"status": "unknown", "reason": "never-run"}}') };
  assert.deepEqual(planOf({ judged: { policy: {} }, obligations: { listed: [{ binding: 'b', name: '__proto__' }], unchecked: [] }, report: own }).check, [{ binding: 'b', name: '__proto__' }]);
});

test('plan: nothing listed, and everything current, check nothing', () => {
  const none = planOf(snapshotWith([], {}));
  assert.deepEqual(none, { obligations: 0, check: [], reused: [], known_unsupported: 0, not_checkable: [] });
  assert.deepEqual(countsOf(none, []), { obligations: 0, reused: 0, known_unsupported: 0, checked: 0, passed: 0, failed: 0, error: 0, unavailable: 0, unsupported: 0, refused: 0, not_checkable: 0 });
  const current = planOf(snapshotWith([{ binding: 'b', name: 'o1' }, { binding: 'b', name: 'o2' }], { o1: 'passed', o2: 'failed' }, ['gone']));
  assert.deepEqual(current.check, []);
  assert.deepEqual(countsOf(current, []), { obligations: 2, reused: 2, known_unsupported: 0, checked: 0, passed: 0, failed: 0, error: 0, unavailable: 0, unsupported: 0, refused: 0, not_checkable: 1 });
});

test('planted: an unknown status taken as current is never checked', () => {
  const damaged = planted("const CURRENT = ['passed', 'failed', 'conflict'];", "const CURRENT = ['passed', 'failed', 'conflict', 'unknown'];");
  assert.deepEqual(damaged.planOf(MIXED).check, []);
  assert.notDeepEqual(damaged.planOf(MIXED), MIXED_PLAN);
});

test('planted: a conflict taken as no current result is checked again', () => {
  const damaged = planted('if (CURRENT.includes(status)) reused.push',
    "if (CURRENT.includes(status) && status !== 'conflict') reused.push");
  const plan = damaged.planOf(MIXED);
  assert(plan.check.some(({ name }) => name === 'c1'));
  assert.notDeepEqual(plan, MIXED_PLAN);
});

test('planted: obligations taken by name alone come out of binding order', () => {
  const damaged = planted('compareUnits(a.binding, b.binding) || compareUnits(a.name, b.name)', 'compareUnits(a.name, b.name)');
  assert.notDeepEqual(damaged.planOf(MIXED), MIXED_PLAN);
});

// A provider that answers from a file: its manifest, and an enumeration per binding.
const PROVIDER = `'use strict';
const fs = require('node:fs');
const config = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const send = (message) => process.stdout.write(JSON.stringify(message) + '\\n');
const starts = {};
let buffer = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => {
  buffer += chunk;
  for (let at = buffer.indexOf('\\n'); at >= 0; at = buffer.indexOf('\\n')) {
    const message = JSON.parse(buffer.slice(0, at));
    buffer = buffer.slice(at + 1);
    if (config.log) {
      const seen = { pid: process.pid, type: message.type, id: message.id, binding: message.body && message.body.binding };
      fs.appendFileSync(config.log, JSON.stringify(seen) + '\\n');
    }
    if (message.type === 'hello') send({ type: 'manifest', echo: message.echo, manifest: config.manifest });
    else if (message.type === 'request' && message.capability === 'obligation.check') {
      // Each obligation's answers in turn, by the name its start gave.
      const body = message.body;
      if (body.op === 'start') starts[message.id] = body.obligation.name;
      const name = body.op === 'start' ? body.obligation.name : starts[body.check];
      send({ type: 'result', id: message.id, capability: 'obligation.check', body: config.checks[name].shift() });
    } else if (message.type === 'request') send({ type: 'result', id: message.id, capability: message.capability, body: config.answers[message.body.binding] });
    else if (message.type === 'shutdown') process.exit(0);
  }
});
process.stdin.on('end', () => process.exit(0));
`;

function obligation(name, file) {
  return { name, kind: 'check', specified_by: [file], targets: [file], expect: 'holds', config: {}, inputs: [file] };
}

test('plan through the status command\'s own steps and status rules', async () => {
  const root = project();
  try {
    fs.mkdirSync(path.join(root, 'm'));
    fs.mkdirSync(path.join(root, 'n'));
    fs.writeFileSync(path.join(root, 'm', 'a.txt'), 'a\n');
    fs.writeFileSync(path.join(root, 'n', 'b.txt'), 'b\n');
    fs.writeFileSync(path.join(root, 'dodona.toml'), '[project]\nname = "p"\n\n'
      + '[[binding]]\nname = "zeta"\nprovider = "t.check"\ncapabilities = ["obligation.enumerate", "obligation.check"]\nmatch = ["m/*.txt"]\n\n'
      + '[[binding]]\nname = "alpha"\nprovider = "t.check"\ncapabilities = ["obligation.enumerate", "obligation.check"]\nmatch = ["n/*.txt"]\n');
    fs.writeFileSync(path.join(root, 'code', 'provider.js'), PROVIDER);
    fs.writeFileSync(path.join(root, 'code', 'answers.json'), JSON.stringify({
      manifest: { protocol: '0.2', name: 't.check', version: '1.0.0', capabilities: [{ capability: 'obligation.enumerate' }, { capability: 'obligation.check' }], tools: [], trusted_base: [] },
      answers: {
        zeta: { obligations: [obligation('a1', 'm/a.txt'), obligation('z2', 'm/a.txt')], rejected: [{ name: 'z2' }, { name: 'ghost' }] },
        alpha: { obligations: [obligation('z1', 'n/b.txt'), obligation('c1', 'n/b.txt'), obligation('b1', 'n/b.txt')] },
      },
    }));
    const site = input(root).site;
    const asked = input(root, {
      transcript: undefined,
      site: { ...site, deadline_ms: 20000, providers: { 't.check': { command: [process.execPath, path.join(root, 'code', 'provider.js'), path.join(root, 'code', 'answers.json')], code: ['code/provider.js'] } } },
    });
    delete asked.transcript;

    // Nothing recorded yet: everything listed is checked, by binding and then name.
    const first = await planRun(asked);
    await closeSessions(first.sessions);
    assert.deepEqual(first.plan.check, [
      { binding: 'alpha', name: 'b1' }, { binding: 'alpha', name: 'c1' }, { binding: 'alpha', name: 'z1' },
      { binding: 'zeta', name: 'a1' }, { binding: 'zeta', name: 'z2' }]);
    assert.deepEqual(first.plan.not_checkable, ['ghost', 'z2']);

    // Verdicts under each obligation's own key, as a run records them.
    const record = (name, verdict) => {
      const preimage = first.snapshot.judged.obligations[name].preimage;
      const body = { obligation: name, preimage, core_key: identityOf(preimage), platform: 'linux/x86_64', verdict, writer: 'w' };
      assert.ok(ledgerFile.append({ ledger: path.join(root, 'l', 'run.ledger'), kind: 'evidence', body, wait_ms: 1000 }).appended);
    };
    record('a1', 'passed');
    record('b1', 'failed');
    record('c1', 'passed');
    record('c1', 'failed');

    const second = await planRun(asked);
    await closeSessions(second.sessions);
    assert.deepEqual(second.plan.check, [{ binding: 'alpha', name: 'z1' }, { binding: 'zeta', name: 'z2' }]);
    assert.deepEqual(second.plan.reused, [
      { binding: 'alpha', name: 'b1', status: 'failed' }, { binding: 'alpha', name: 'c1', status: 'conflict' }, { binding: 'zeta', name: 'a1', status: 'passed' }]);
    assert.deepEqual(countsOf(second.plan, ['passed', 'error']),
      { obligations: 5, reused: 3, known_unsupported: 0, checked: 2, passed: 1, failed: 0, error: 1, unavailable: 0, unsupported: 0, refused: 0, not_checkable: 2 });

    // The status command, after its split, reports from the same steps what the plan read.
    const status = await projectStatus(Buffer.from(JSON.stringify(asked)));
    assert.equal(status.refused, undefined, status.detail);
    assert.deepEqual(status.report.obligations, second.snapshot.report.obligations);
    assert.deepEqual(status.not_checkable, ['ghost', 'z2']);
    assert.deepEqual(status.ledger, { entries: 4, torn: false });
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('project status requests only the final report for a retained ledger', async (context) => {
  const root = project();
  const runner = require('./status');
  const runScenario = runner.runScenario;
  const rendered = [];
  context.mock.method(runner, 'runScenario', (scenario, options) => {
    const results = runScenario(scenario, options);
    rendered.push(results.length);
    return results;
  });
  try {
    for (const obligation of ['a', 'b']) {
      const entry = { ledger: path.join(root, 'l', 'run.ledger'), kind: 'evidence', body: { obligation } };
      assert.ok(ledgerFile.append(entry).appended);
    }
    const status = await projectStatus(Buffer.from(JSON.stringify(input(root))));
    assert.equal(status.refused, undefined, status.detail);
    assert.equal(status.judged.steps.length, 3);
    assert.deepEqual(status.report, runScenario(status.judged).at(-1));
    assert.deepEqual(rendered, [1]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

// Step 5 of the run: the sessions kept for checks.

const CHECKER = { name: 'checker', version: '1', digest: `sha256:${'c'.repeat(64)}` };
const MANIFEST = {
  protocol: '0.2', name: 't.check', version: '1.0.0',
  capabilities: [{ capability: 'obligation.enumerate' }, { capability: 'obligation.check', strength: { class: 'c', rank: 'bounded' } }],
  tools: [{ name: 'checker' }],
  trusted_base: ['the machine'],
};

// A project of `bindings` ([name, capabilities, folder]) answered from `answers`, each
// message its providers read logged; the run's input for it.
function sessionProject(root, bindings, answers, checks = {}) {
  fs.writeFileSync(path.join(root, 'dodona.toml'), bindings.map(([name, capabilities, folder]) => `[[binding]]\nname = "${name}"\nprovider = "t.check"\n`
    + `capabilities = [${capabilities.map((c) => `"${c}"`).join(', ')}]\nmatch = ["${folder}/*.txt"]\n`).join('\n'));
  for (const [, , folder] of bindings) {
    fs.mkdirSync(path.join(root, folder), { recursive: true });
    fs.writeFileSync(path.join(root, folder, 'a.txt'), `${folder}\n`);
  }
  fs.writeFileSync(path.join(root, 'code', 'provider.js'), PROVIDER);
  const log = path.join(root, 'messages.log');
  fs.writeFileSync(path.join(root, 'code', 'answers.json'), JSON.stringify({ manifest: MANIFEST, answers, log, checks }));
  const site = input(root).site;
  const asked = input(root, {
    site: {
      ...site,
      tools: [{ name: 'other', version: '2', digest: `sha256:${'d'.repeat(64)}` }, CHECKER],
      deadline_ms: 20000,
      providers: { 't.check': { command: [process.execPath, path.join(root, 'code', 'provider.js'), path.join(root, 'code', 'answers.json')], code: ['code/provider.js'] } },
    },
  });
  delete asked.transcript;
  return { asked, log };
}

// What each provider process read, by process, in order.
function messagesByProcess(log) {
  const by = new Map();
  for (const line of fs.readFileSync(log, 'utf8').split('\n').filter(Boolean)) {
    const seen = JSON.parse(line);
    if (!by.has(seen.pid)) by.set(seen.pid, []);
    by.get(seen.pid).push(seen);
  }
  return by;
}

function processOf(by, binding) {
  const found = [...by.entries()].filter(([, seen]) => seen.some((m) => m.type === 'request' && m.binding === binding));
  assert.equal(found.length, 1, `one process was asked for ${binding}`);
  return found[0];
}

test('the run keeps the enumeration session of a checking binding, as it was; a list-only binding\'s ends at once', async () => {
  const root = project();
  let sessions = [];
  try {
    const zeta = { obligations: [obligation('a1', 'm/a.txt')], rejected: [] };
    const { asked, log } = sessionProject(root, [['zeta', ['obligation.enumerate', 'obligation.check'], 'm'], ['alpha', ['obligation.enumerate'], 'n']],
      { zeta, alpha: { obligations: [obligation('b1', 'n/a.txt')] } });
    const ran = await planRun(asked);
    sessions = ran.sessions;
    // One session kept, the checking binding's, though nothing of it need be reused or not.
    assert.equal(sessions.length, 1);
    const [kept] = sessions;
    assert.equal(kept.binding.name, 'zeta');
    assert.equal(kept.next_id, 2);
    assert.deepEqual(kept.manifest, MANIFEST);
    assert.deepEqual(kept.request, {
      binding: 'zeta', definitions: [], files: [{ path: 'm/a.txt', identity: `sha256:${crypto.createHash('sha256').update('m\n').digest('hex')}` }],
    });
    assert.deepEqual(kept.obligations, zeta.obligations);
    assert.equal(kept.code, ran.digests.get('t.check'));
    assert.deepEqual(kept.provider, { name: 't.check', version: `1.0.0+${kept.code}+r0`, protocol: '0.2' });
    assert.deepEqual(kept.provider, ran.snapshot.judged.obligations.a1.preimage.provider);
    assert.deepEqual(kept.tools, [CHECKER]);
    assert.equal(kept.platform, asked.site.platform);
    assert.deepEqual(kept.checks_under, ['obligation.check']);
    assert.equal(kept.child.hasExited, false, 'the kept provider is still running');

    let by = messagesByProcess(log);
    assert.equal(by.size, 2);
    const [keptPid, keptSeen] = processOf(by, 'zeta');
    assert.equal(keptPid, kept.child.pid);
    assert.deepEqual(keptSeen.map((m) => [m.type, m.id]), [['hello', undefined], ['request', '1']], 'no shutdown yet');
    const [, listSeen] = processOf(by, 'alpha');
    assert.deepEqual(listSeen.map((m) => m.type), ['hello', 'request', 'shutdown'], 'the list-only session ended at once');

    // Ended by whoever holds it, once.
    await closeSessions(sessions);
    assert.deepEqual(sessions, []);
    await kept.child.exited;
    assert.equal(kept.child.hasExited, true);
    by = messagesByProcess(log);
    assert.deepEqual(by.get(keptPid).map((m) => m.type), ['hello', 'request', 'shutdown']);
    await closeSessions(sessions);
    assert.deepEqual(messagesByProcess(log).get(keptPid).map((m) => m.type), ['hello', 'request', 'shutdown']);

    // The status command keeps nothing: every session it starts ends after its answer.
    const before = new Set(by.keys());
    const status = await projectStatus(Buffer.from(JSON.stringify(asked)));
    assert.equal(status.refused, undefined, status.detail);
    const after = [...messagesByProcess(log)].filter(([pid]) => !before.has(pid));
    assert.equal(after.length, 2);
    for (const [, seen] of after) assert.deepEqual(seen.map((m) => m.type), ['hello', 'request', 'shutdown']);
  } finally {
    await closeSessions(sessions);
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('a refusal after a session was kept ends it before the refusal is given', async () => {
  for (const [why, answers, reason] of [
    ['a later binding\'s answer', { m: { obligations: [obligation('a1', 'm/a.txt')] }, z: { obligations: 5 } }, 'bad-answer'],
    ['the kept binding\'s own answer', { m: { obligations: [{ ...obligation('a1', 'm/a.txt'), inputs: ['m/nope.txt'] }] }, z: { obligations: [] } }, 'bad-inputs'],
  ]) {
    const root = project();
    try {
      const { asked, log } = sessionProject(root, [['m', ['obligation.enumerate', 'obligation.check'], 'm'], ['z', ['obligation.enumerate'], 'z']], answers);
      await assert.rejects(planRun(asked), (error) => error instanceof Stop && error.reason === reason, why);
      const [, seen] = processOf(messagesByProcess(log), 'm');
      assert.deepEqual(seen.map((m) => m.type), ['hello', 'request', 'shutdown'], why);
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  }
});

// A kept session standing in for a real one: ending it logs to `calls`, and fails when
// `fails` is set, as reading the process table can on Windows. No process is behind it.
function standIn(name, calls, fails = false) {
  return {
    binding: { name },
    wire: {
      post(message) {
        calls.push(`${name}:${message.type}`);
        if (fails) throw new Error(`${name} could not be ended`);
      },
      close() {
        calls.push(`${name}:close`);
      },
    },
    child: { pid: undefined, exited: Promise.resolve() },
  };
}

test('closing: a session that cannot be ended stops none after it, and the failures are thrown together, in order', async () => {
  const calls = [];
  const sessions = [standIn('a', calls, true), standIn('b', calls), standIn('c', calls, true)];
  await assert.rejects(closeSessions(sessions), (error) => {
    assert.ok(error instanceof AggregateError);
    assert.deepEqual(error.errors.map((each) => each.message), ['a could not be ended', 'c could not be ended']);
    assert.deepEqual(error.failures.map((each) => each.binding), ['a', 'c']);
    assert.match(error.message, /a \(process undefined\): a could not be ended; c \(process undefined\): c could not be ended/);
    return true;
  });
  assert.deepEqual(calls, ['a:shutdown', 'b:shutdown', 'b:close', 'c:shutdown'], 'each tried once, in order');
  assert.deepEqual(sessions, []);
  // Claimed once: closing again tries nothing.
  await closeSessions(sessions);
  assert.deepEqual(calls, ['a:shutdown', 'b:shutdown', 'b:close', 'c:shutdown']);
});

test('closing on a refusal: the refusal is given as it was, with the failure to end a session beside it', async () => {
  const calls = [];
  const stop = new Stop('bad-answer', 'binding z: the answer does not have the shape the contract gives');
  const given = await afterClosing(stop, [standIn('a', calls, true), standIn('b', calls)]);
  assert.equal(given, stop);
  assert.equal(given.reason, 'bad-answer');
  assert.equal(given.detail, 'binding z: the answer does not have the shape the contract gives');
  assert.ok(given.cleanup instanceof AggregateError);
  assert.deepEqual(given.cleanup.failures.map((each) => each.binding), ['a']);
  assert.deepEqual(calls, ['a:shutdown', 'b:shutdown', 'b:close']);
  // With every session ended, nothing rides along.
  const clean = await afterClosing(new Stop('bad-inputs', 'a1'), [standIn('c', calls)]);
  assert.equal(Object.hasOwn(clean, 'cleanup'), false);
});

test('planted: stopping at the first session that cannot be ended leaves the rest running', async () => {
  const damaged = planted('      failures.push({ binding: session.binding.name, pid: session.child.pid, error });', '      throw error;');
  const calls = [];
  await assert.rejects(damaged.closeSessions([standIn('a', calls, true), standIn('b', calls)]), /a could not be ended/);
  assert.deepEqual(calls, ['a:shutdown'], 'b was never tried');
});

test('planted: a kept session never handed to its holder is left running after a refusal', async () => {
  // The plant gives the refusal without ending the kept sessions, and hands this test
  // the very sessions it left open, so that the test, not a process id, ends them.
  const damaged = planted('    throw await afterClosing(error, sessions);', '    error.leftOpen = sessions;\n    throw error;');
  const root = project();
  let left = [];
  try {
    const { asked, log } = sessionProject(root, [['m', ['obligation.enumerate', 'obligation.check'], 'm'], ['z', ['obligation.enumerate'], 'z']],
      { m: { obligations: [obligation('a1', 'm/a.txt')] }, z: { obligations: 5 } });
    let refusal = null;
    try {
      left = (await damaged.planRun(asked)).sessions; // not expected: the run must refuse
    } catch (error) {
      refusal = error;
      if (Array.isArray(error.leftOpen)) left = error.leftOpen;
    }
    assert.ok(refusal instanceof Stop && refusal.reason === 'bad-answer', String(refusal));
    assert.equal(left.length, 1);
    const [pid, seen] = processOf(messagesByProcess(log), 'm');
    assert.equal(left[0].child.pid, pid, 'the session left open is the provider that was asked');
    assert.equal(left[0].child.hasExited, false, 'left running');
    assert.deepEqual(seen.map((m) => m.type), ['hello', 'request'], 'no shutdown was sent');
  } finally {
    // Whatever was asserted, the plant's leftover is ended (shutdown, a moment to exit,
    // its own process group) and waited for before its folder is removed.
    try {
      const children = left.map((session) => session.child);
      await closeSessions(left);
      const bound = new Promise((resolve) => setTimeout(resolve, 5000).unref());
      await Promise.race([Promise.all(children.map((child) => child.exited)), bound]);
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  }
});

// Step 11: checks on kept sessions, with a wire that stands in for a provider. Each
// answer is made from the request it answers; no process is behind it.

const FILE_A = { path: 'm/a.txt', identity: `sha256:${'a'.repeat(64)}` };
const FILE_B = { path: 'm/b.txt', identity: `sha256:${'b'.repeat(64)}` };
const PLATFORM = { os: 'linux', arch: 'x86_64' };

function keptSession(binding, answers, change = {}, pending = false) {
  const sent = [];
  const wire = {
    hasMore() {
      return pending;
    },
    async send(message) {
      sent.push(message);
      return null;
    },
    async next() {
      const answer = answers.shift();
      return answer === undefined ? { reason: 'deadline' } : answer(sent[sent.length - 1]);
    },
  };
  return {
    binding: { name: binding },
    wire,
    sent,
    child: { pid: undefined, exited: Promise.resolve() },
    manifest: MANIFEST,
    next_id: 2,
    request: { binding, definitions: [], files: [FILE_A, FILE_B] },
    obligations: [obligation('a1', 'm/a.txt'), { ...obligation('a2', 'm/b.txt'), expect: 'violated', defect_of: 'a1' }],
    provider: { name: 't.check', version: '1.0.0+0123456789abcdef+r0', protocol: '0.2' },
    tools: [CHECKER],
    platform: PLATFORM,
    deadline_ms: 1000,
    checks_under: ['obligation.check'],
    ...change,
  };
}

const answering = (body) => (request) => ({ message: { type: 'result', id: request.id, capability: 'obligation.check', body } });
const RUN = {
  program: { tool: 'checker', path: 'bin/check' }, args: ['m/a.txt'], inputs: [FILE_A], outputs: [], tools: [{ name: 'checker', digest: CHECKER.digest }], platform: PLATFORM,
};
const FINAL = { verdict: 'passed', strength: { class: 'c', rank: 'bounded' } };

test('a check starts on its binding\'s kept session with what it was kept with, and its own inputs only', async () => {
  const session = keptSession('zeta', [answering({ next: RUN }), answering({ final: FINAL })]);
  const { check, step } = await startCheck([session], { binding: 'zeta', name: 'a1' }, os.tmpdir());
  assert.equal(session.sent.length, 1);
  const [start] = session.sent;
  assert.deepEqual({ ...start, body: undefined }, { type: 'request', id: '2', deadline_ms: 1000, capability: 'obligation.check', body: undefined });
  const enumerated = obligation('a1', 'm/a.txt');
  delete enumerated.inputs;
  assert.deepEqual(start.body, { op: 'start', obligation: { ...enumerated, binding: 'zeta' }, inputs: [FILE_A], tools: [CHECKER], platform: PLATFORM });
  assert.equal(Object.hasOwn(start.body.obligation, 'inputs'), false);
  assert.equal(start.body.tools, session.tools, 'the tools the session was kept with');
  assert.equal(start.body.platform, session.platform, 'the site\'s own platform object');
  // A run that keeps every host rule is the next step, under its own run key.
  const key = identityOf({ obligation: start.body.obligation, inputs: start.body.inputs });
  assert.deepEqual(step, { outcome: 'next', number: 1, run_key: runKey(key, 1, RUN), run: RUN });
  assert.equal(check.start_id, '2');
  assert.equal(session.next_id, 3);
  // The run's result passed back, and a final within the manifest's ceiling, its strength as given.
  const final = await exchange(check, { op: 'run.result', check: check.start_id, run: 1, report: { end: 'exited' } });
  assert.deepEqual(final, { outcome: 'final', verdict: 'passed', strength: { class: 'c', rank: 'bounded' } });
  assert.equal(session.sent[1].id, '3');
  // An enumerated field beyond the ones read (defect_of) is carried as it was.
  const other = keptSession('zeta', [answering({ next: { ...RUN, args: ['m/b.txt'], inputs: [FILE_B] } })]);
  await startCheck([other], { binding: 'zeta', name: 'a2' }, os.tmpdir());
  assert.equal(other.sent[0].body.obligation.defect_of, 'a1');
  assert.deepEqual(other.sent[0].body.inputs, [FILE_B]);
});

test('checks on two bindings take each its own session and its own ids', async () => {
  const first = keptSession('alpha', [answering({ next: RUN }), answering({ next: RUN })]);
  const second = keptSession('zeta', [answering({ next: RUN })]);
  const sessions = [first, second];
  await startCheck(sessions, { binding: 'zeta', name: 'a1' }, os.tmpdir());
  await startCheck(sessions, { binding: 'alpha', name: 'a1' }, os.tmpdir());
  await startCheck(sessions, { binding: 'alpha', name: 'a1' }, os.tmpdir());
  assert.deepEqual(second.sent.map((m) => [m.id, m.body.obligation.binding]), [['2', 'zeta']]);
  assert.deepEqual(first.sent.map((m) => [m.id, m.body.obligation.binding]), [['2', 'alpha'], ['3', 'alpha']]);
  assert.deepEqual([first.next_id, second.next_id], [4, 3]);
});

test('a binding that does not check, or whose manifest does not offer it, is refused with nothing sent', async () => {
  const offering = keptSession('alpha', []);
  const unoffered = keptSession('zeta', [], { checks_under: [] });
  for (const planned of [{ binding: 'listonly', name: 'a1' }, { binding: 'zeta', name: 'a1' }]) {
    assert.deepEqual(await startCheck([offering, unoffered], planned, os.tmpdir()), { check: null, step: { outcome: 'refused', reason: 'check-not-offered' } });
  }
  assert.deepEqual([offering.sent, unoffered.sent], [[], []]);
  assert.deepEqual([offering.next_id, unoffered.next_id], [2, 2]);
});

test('a conformance check is asked for under its own capability, and held to the strength given for that one (decision 0100)', async () => {
  const compares = { ...obligation('c1', 'm/a.txt'), kind: 'conformance', mapping: ['m/b.txt'], inputs: ['m/a.txt', 'm/b.txt', 'm/c.txt'], targets: ['m/c.txt'] };
  const manifest = { ...MANIFEST, capabilities: [...MANIFEST.capabilities, { capability: 'conformance.check', strength: { class: 'replay', rank: 'sampled' } }] };
  const files = [FILE_A, FILE_B, { path: 'm/c.txt', identity: `sha256:${'3'.repeat(64)}` }];
  const both = { checks_under: ['obligation.check', 'conformance.check'], manifest, obligations: [obligation('a1', 'm/a.txt'), compares], request: { binding: 'zeta', definitions: [], files } };
  const under = (capability, body) => (request) => ({ message: { type: 'result', id: request.id, capability, body } });
  const run = { ...RUN, inputs: files };
  const start = async (answers, change = {}) => {
    const session = keptSession('zeta', answers, { ...both, ...change });
    return { session, ...await startCheck([session], { binding: 'zeta', name: 'c1' }, os.tmpdir()) };
  };
  for (const [strength, ends] of [[{ class: 'replay', rank: 'sampled' }, { outcome: 'final', verdict: 'passed', strength: { class: 'replay', rank: 'sampled' } }],
    [{ class: 'replay', rank: 'bounded' }, { outcome: 'refused', reason: 'strength-above-ceiling' }], [{ class: 'c', rank: 'sampled' }, { outcome: 'refused', reason: 'strength-class-mismatch' }]]) {
    const { session, check, step } = await start([under('conformance.check', { next: run }), under('conformance.check', { final: { verdict: 'passed', strength } })]);
    assert.equal(step.outcome, 'next');
    assert.deepEqual(await exchange(check, { op: 'run.result', check: '2', run: 1, report: {} }), ends);
    assert.deepEqual(session.sent.map((m) => m.capability), ['conformance.check', 'conformance.check']);
    assert.deepEqual(session.sent[0].body.obligation.mapping, ['m/b.txt']);
  }
  // A run holds the mapping like every other file that the obligation names.
  assert.deepEqual((await start([under('conformance.check', { next: { ...run, inputs: [files[0], files[2]] } })])).step, { outcome: 'refused', reason: 'missing-input' });
  await assert.rejects(start([under('obligation.check', { next: run })]), (error) => error instanceof Stop && error.reason === 'wrong-capability');
  // Whoever offers one of the two is not asked under the other.
  assert.deepEqual((await start([], { checks_under: ['obligation.check'] })).step, { outcome: 'refused', reason: 'check-not-offered' });
  const comparing = keptSession('zeta', [], { ...both, checks_under: ['conformance.check'] });
  assert.deepEqual((await startCheck([comparing], { binding: 'zeta', name: 'a1' }, os.tmpdir())).step, { outcome: 'refused', reason: 'check-not-offered' });
});

test('a rule broken refuses one check; the session goes on', async () => {
  for (const [body, reason, runsBefore] of [
    [{}, 'neither-or-both'],
    [{ next: RUN, final: FINAL }, 'neither-or-both'],
    [{ final: FINAL }, 'verdict-without-run', 0],
    [{ next: { ...RUN, env: {} } }, 'env-not-allowed'],
    [{ next: { ...RUN, platform: { os: 'linux', arch: 'arm64' } } }, 'platform-mismatch'],
    [{ next: { ...RUN, inputs: [FILE_B], args: ['m/b.txt'] } }, 'input-not-in-key'],
    [{ next: RUN }, 'too-many-runs', 8],
    [{ final: { verdict: 'passed', strength: { class: 'c', rank: 'exhaustive' } } }, 'strength-above-ceiling', 1],
    [{ final: { verdict: 'unavailable' } }, 'bad-verdict'],
  ]) {
    const session = keptSession('zeta', [answering({ next: RUN }), answering(body)]);
    const { check } = await startCheck([session], { binding: 'zeta', name: 'a1' }, os.tmpdir());
    if (runsBefore !== undefined) check.rules.runs = runsBefore;
    assert.deepEqual(await exchange(check, { op: 'run.result', check: '2', run: 1, report: {} }), { outcome: 'refused', reason }, JSON.stringify(body));
    assert.equal(session.broken, undefined);
    assert.equal(session.next_id, 4);
  }
});

test('a session that breaks refuses the whole run, and is not used again', async () => {
  for (const [answer, reason] of [
    [() => ({ message: { type: 'result', id: '9', capability: 'obligation.check', body: { next: RUN } } }), 'wrong-id'],
    [(request) => ({ message: { type: 'error', id: request.id } }), 'provider-error'],
    [(request) => ({ message: { type: 'result', id: request.id, capability: 'obligation.enumerate', body: { next: RUN } } }), 'wrong-capability'],
    [(request) => ({ message: { type: 'result', id: request.id, capability: 'obligation.check', body: 5 } }), 'unexpected'],
    [() => ({ reason: 'deadline' }), 'deadline'],
    [() => ({ reason: 'closed' }), 'closed'],
  ]) {
    const session = keptSession('zeta', [answer]);
    await assert.rejects(startCheck([session], { binding: 'zeta', name: 'a1' }, os.tmpdir()), (error) => error instanceof Stop && error.reason === reason);
    assert.equal(session.broken, reason);
    await assert.rejects(startCheck([session], { binding: 'zeta', name: 'a1' }, os.tmpdir()), /already broken/);
    assert.equal(session.sent.length, 1, 'nothing more is sent on it');
  }
});

test('a provider that spoke while its session was idle breaks it, and nothing is sent', async () => {
  const { PassThrough } = require('node:stream');
  const { Wire } = require('./wire');
  for (const [unsolicited, what] of [
    ['{"type":"result","id":"2","capability":"obligation.check","body":{"next":{}}}\n', 'a whole message, even one that looks like the answer'],
    ['{"type":"res', 'part of a message'],
  ]) {
    const child = { stdout: new PassThrough(), stderr: new PassThrough(), stdin: new PassThrough() };
    const written = [];
    child.stdin.on('data', (data) => written.push(data));
    const wire = new Wire(child, { maxLine: 1048576, maxLog: 1048576, strict: true });
    child.stdout.write(unsolicited);
    await new Promise((resolve) => setImmediate(resolve));
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(wire.hasMore(), true, what);
    const session = keptSession('zeta', [], { wire });
    await assert.rejects(startCheck([session], { binding: 'zeta', name: 'a1' }, os.tmpdir()), (error) => error instanceof Stop && error.reason === 'unexpected', what);
    assert.equal(session.broken, 'unexpected');
    assert.equal(session.next_id, 2, 'no id taken');
    assert.deepEqual(written, [], `nothing written to the provider: ${what}`);
  }
  // With nothing waiting, the answer to the request is read as before.
  const quiet = keptSession('zeta', [answering({ next: RUN })], {}, false);
  assert.equal((await startCheck([quiet], { binding: 'zeta', name: 'a1' }, os.tmpdir())).step.outcome, 'next');
});

test('planted: a session that is not looked at before sending takes an unsolicited frame for its answer', async () => {
  const damaged = planted("  if (session.wire.hasMore()) brokeOff(session, 'unexpected');\n", '');
  const pending = () => keptSession('zeta', [answering({ next: RUN })], {}, true);
  const kept = pending();
  await assert.rejects(startCheck([kept], { binding: 'zeta', name: 'a1' }, os.tmpdir()), (error) => error instanceof Stop && error.reason === 'unexpected');
  assert.equal(kept.sent.length, 0);
  const missed = pending();
  assert.equal((await damaged.startCheck([missed], { binding: 'zeta', name: 'a1' }, os.tmpdir())).step.outcome, 'next');
  assert.equal(missed.sent.length, 1, 'the damaged copy sent a request');
});

test('planted: every claimed file given as a check\'s inputs, not its own', async () => {
  const damaged = planted('item.inputs.map((rel) => ({ path: rel, identity: files.get(rel) }))', 'session.request.files');
  const session = keptSession('zeta', [answering({ next: RUN })]);
  await damaged.startCheck([session], { binding: 'zeta', name: 'a1' }, os.tmpdir());
  assert.notDeepEqual(session.sent[0].body.inputs, [FILE_A]);
});

// Step 12: batches, with an executor that answers from a script and records each batch.

const RUN_B = { ...RUN, args: ['m/b.txt'], inputs: [FILE_B] };
const EXITED = { end: 'exited', platform: PLATFORM, tools_ran: [{ name: 'checker', digest: CHECKER.digest }] };
const PLAN_TWO = { check: [{ binding: 'alpha', name: 'a1' }, { binding: 'zeta', name: 'a2' }] };

// Two sessions answering in turn, every message they are sent logged in one order.
function twoSessions(alphaAnswers, zetaAnswers) {
  const order = [];
  const sessions = [keptSession('alpha', alphaAnswers), keptSession('zeta', zetaAnswers)];
  for (const session of sessions) {
    const send = session.wire.send;
    session.wire.send = async (message) => {
      order.push([session.binding.name, message.id, message.body.op]);
      return send(message);
    };
  }
  return { sessions, order };
}

// An executor answering each batch with `answer(runs)`, the batches it was given kept.
function scripted(answer) {
  const batches = [];
  const execute = async (batch, waitMs) => {
    batches.push({ batch, waitMs });
    return answer(batch.runs, batches.length);
  };
  return { execute, batches };
}

const reportsFor = (runs, report = EXITED) => ({ answer: { ended: true, reports: runs.map((run) => ({ run_key: run.run_key, report })) } });

test('batches: two bindings, two rounds, reports in any order, passed back in the order the checks started', async () => {
  const { sessions, order } = twoSessions(
    [answering({ next: RUN }), answering({ next: RUN }), answering({ final: FINAL })],
    [answering({ next: RUN_B }), answering({ final: { verdict: 'failed', strength: { class: 'c', rank: 'sampled' } } })],
  );
  // Each run its own valid report, told apart by fields a host does not judge, and the
  // reports given in reverse: each must reach the check whose run_key it names.
  // A check keeps the weakest word of its own runs, and each receipt its run's exit status (decision 0094).
  const reportOf = (round, at) => ({ ...EXITED, exit_status: 10 * round + at, log: `round ${round} run ${at}`, isolation: round === 1 ? 'enforced' : 'best-effort' });
  const { execute, batches } = scripted((runs, round) => ({
    answer: { ended: true, reports: runs.map((run, at) => ({ run_key: run.run_key, report: reportOf(round, at) })).reverse() },
  }));
  const ends = await checkAll(sessions, PLAN_TWO, os.tmpdir(), execute);
  const receipt = (batch, at) => {
    const sent = batches[batch].batch.runs[at];
    return { number: sent.number, key: sent.run_key, report: identityOf(reportOf(batch + 1, at)), exit_status: 10 * (batch + 1) + at };
  };
  assert.deepEqual(ends, [
    { binding: 'alpha', name: 'a1', outcome: 'passed', strength: { class: 'c', rank: 'bounded' }, runs: [receipt(0, 0), receipt(1, 0)], isolation: 'best-effort' },
    { binding: 'zeta', name: 'a2', outcome: 'failed', strength: { class: 'c', rank: 'sampled' }, runs: [receipt(0, 1)], isolation: 'enforced' },
  ]);
  // One executor call per round: both first runs, in the order the checks started; then alpha's second.
  assert.deepEqual(batches.map(({ batch }) => batch.runs.map((run) => run.number)), [[1, 1], [2]]);
  assert.deepEqual(batches[0].batch.runs.map((run) => run.run), [RUN, RUN_B]);
  assert.equal(batches[0].waitMs, 24 * 60 * 60 * 1000, 'no wall_ms: a day');
  assert.deepEqual(order, [
    ['alpha', '2', 'start'], ['zeta', '2', 'start'],
    ['alpha', '3', 'run.result'], ['zeta', '3', 'run.result'],
    ['alpha', '4', 'run.result'],
  ]);
  // The batch's first run was alpha's, its second zeta's; alpha's second round was alone.
  assert.deepEqual(sessions[0].sent[1].body, { op: 'run.result', check: '2', run: 1, report: reportOf(1, 0) });
  assert.deepEqual(sessions[1].sent[1].body, { op: 'run.result', check: '2', run: 1, report: reportOf(1, 1) });
  assert.deepEqual(sessions[0].sent[2].body, { op: 'run.result', check: '2', run: 2, report: reportOf(2, 0) });
  // Each run's key is its own check's, from what that check was started with.
  const keyOf = (start, number, run) => runKey(identityOf({ obligation: start.body.obligation, inputs: start.body.inputs }), number, run);
  assert.deepEqual(batches[0].batch.runs.map((run) => run.run_key), [keyOf(sessions[0].sent[0], 1, RUN), keyOf(sessions[1].sent[0], 1, RUN_B)]);
  assert.deepEqual(batches[1].batch.runs.map((run) => run.run_key), [keyOf(sessions[0].sent[0], 2, RUN)]);
  assert.notEqual(batches[0].batch.runs[0].run_key, batches[0].batch.runs[1].run_key);
});

test('batches: two checks on one kept session take its ids in turn, each report to its own check', async () => {
  const session = keptSession('alpha', [
    answering({ next: RUN }),
    answering({ next: RUN_B }),
    answering({ final: FINAL }),
    answering({ final: { verdict: 'failed', strength: { class: 'c', rank: 'sampled' } } }),
  ]);
  const reportFor = (at) => ({ ...EXITED, exit_status: at, log: `run ${at}`, ...(at === 0 ? { isolation: 'best-effort' } : {}) });
  const { execute, batches } = scripted((runs) => ({
    answer: { ended: true, reports: runs.map((run, at) => ({ run_key: run.run_key, report: reportFor(at) })).reverse() },
  }));
  const ends = await checkAll([session], { check: [{ binding: 'alpha', name: 'a1' }, { binding: 'alpha', name: 'a2' }] }, os.tmpdir(), execute);
  const receipt = (at) => ({ number: 1, key: batches[0].batch.runs[at].run_key, report: identityOf(reportFor(at)), exit_status: at });
  assert.deepEqual(ends, [
    { binding: 'alpha', name: 'a1', outcome: 'passed', strength: { class: 'c', rank: 'bounded' }, runs: [receipt(0)], isolation: 'best-effort' },
    { binding: 'alpha', name: 'a2', outcome: 'failed', strength: { class: 'c', rank: 'sampled' }, runs: [receipt(1)], isolation: 'none' },
  ]);
  assert.equal(batches.length, 1);
  assert.deepEqual(batches[0].batch.runs.map((run) => run.run), [RUN, RUN_B]);
  assert.deepEqual(session.sent.map((message) => [message.id, message.body.op, message.body.op === 'start' ? message.body.obligation.name : message.body.check]),
    [['2', 'start', 'a1'], ['3', 'start', 'a2'], ['4', 'run.result', '2'], ['5', 'run.result', '3']]);
  assert.deepEqual(session.sent[2].body, { op: 'run.result', check: '2', run: 1, report: reportFor(0) });
  assert.deepEqual(session.sent[3].body, { op: 'run.result', check: '3', run: 1, report: reportFor(1) });
  assert.equal(session.next_id, 6);
});

test('batches: an answer that is no answer, or that breaks the batch, ends every check in it; one run\'s gap ends its own', async () => {
  const run = (answer) => {
    const { sessions, order } = twoSessions([answering({ next: RUN }), answering({ final: FINAL })], [answering({ next: RUN_B }), answering({ final: FINAL })]);
    return checkAll(sessions, PLAN_TWO, os.tmpdir(), scripted(answer).execute).then((ends) => ({ ends: ends.map((end) => end.outcome), sent: order.length }));
  };
  for (const [answer, outcomes, why] of [
    [() => ({ timedOut: true }), ['error', 'error'], 'not answered in time'],
    [() => ({ overCap: true }), ['error', 'error'], 'a first line longer than 16 MiB (issue 211)'],
    [() => ({ teardown: true }), ['error', 'error'], 'its processes not confirmed gone (decision 0051)'],
    [() => ({}), ['unavailable', 'unavailable'], 'could not start, or exited otherwise'],
    [() => ({ answer: [] }), ['unavailable', 'unavailable'], 'not an object'],
    [(runs) => ({ answer: { ended: false, reports: reportsFor(runs).answer.reports } }), ['unavailable', 'unavailable'], 'did not end'],
    [() => ({ answer: { ended: 1, reports: [] } }), ['unavailable', 'unavailable'], 'ended is not true'],
    [() => ({ answer: { ended: true, reports: {} } }), ['unavailable', 'unavailable'], 'reports not a list'],
    [(runs) => ({ answer: { ended: true, reports: [...reportsFor(runs).answer.reports, { run_key: 'sha256:other', report: EXITED }] } }), ['error', 'error'], 'a run not in the batch'],
    [(runs) => ({ answer: { ended: true, reports: [...reportsFor(runs).answer.reports, reportsFor(runs).answer.reports[0]] } }), ['error', 'error'], 'a run twice'],
    [(runs) => ({ answer: { ended: true, reports: [{ run_key: runs[0].run_key }] } }), ['error', 'error'], 'an item without a report'],
    [(runs) => ({ answer: { ended: true, reports: [5, ...reportsFor(runs).answer.reports] } }), ['error', 'error'], 'an item not an object'],
    [(runs) => ({ answer: { ended: true, reports: [{ run_key: runs[1].run_key, report: EXITED }] } }), ['error', 'passed'], 'one run without a report'],
    [(runs) => ({ answer: { ended: true, reports: [{ run_key: runs[0].run_key, report: 'exited' }, { run_key: runs[1].run_key, report: EXITED }] } }), ['error', 'passed'], 'a report not an object'],
    [(runs) => ({ answer: { ended: true, reports: [{ run_key: runs[0].run_key, report: { end: 'unavailable' } }, { run_key: runs[1].run_key, report: EXITED }] } }), ['unavailable', 'passed'], 'a run the executor could not run'],
    [(runs) => ({ answer: { ended: true, reports: [{ run_key: runs[0].run_key, report: { end: 'timed-out' } }, { run_key: runs[1].run_key, report: EXITED }] } }), ['error', 'passed'], 'a run that timed out'],
    [(runs) => reportsFor(runs, { ...EXITED, platform: { os: 'linux', arch: 'arm64' } }), ['error', 'error'], 'another platform'],
    [(runs) => reportsFor(runs, { ...EXITED, tools_ran: [{ name: 'checker', digest: `sha256:${'e'.repeat(64)}` }] }), ['error', 'error'], 'other tools'],
  ]) {
    const { ends, sent } = await run(answer);
    assert.deepEqual(ends, outcomes, why);
    // Only the runs whose report was read as exited were passed back.
    assert.equal(sent, 2 + outcomes.filter((outcome) => outcome === 'passed').length, why);
  }
});

test('batches: a check gets at most eight runs; the ninth it asks for refuses it', async () => {
  const session = keptSession('alpha', Array.from({ length: 9 }, () => answering({ next: RUN })));
  const { execute, batches } = scripted((runs) => reportsFor(runs));
  const ends = await checkAll([session], { check: [{ binding: 'alpha', name: 'a1' }] }, os.tmpdir(), execute);
  assert.deepEqual(ends, [{ binding: 'alpha', name: 'a1', outcome: 'refused', reason: 'too-many-runs' }]);
  assert.deepEqual(batches.map(({ batch }) => batch.runs[0].number), [1, 2, 3, 4, 5, 6, 7, 8]);
});

test('batches: a check refused at its start, or by a rule, takes no run; a session that breaks refuses all', async () => {
  // Not offered, and a final with no run: neither is in any batch.
  const { sessions } = twoSessions([answering({ final: FINAL })], []);
  sessions[1].checks_under = [];
  const { execute, batches } = scripted((runs) => reportsFor(runs));
  assert.deepEqual(await checkAll(sessions, PLAN_TWO, os.tmpdir(), execute), [
    { binding: 'alpha', name: 'a1', outcome: 'refused', reason: 'verdict-without-run' },
    { binding: 'zeta', name: 'a2', outcome: 'refused', reason: 'check-not-offered' },
  ]);
  assert.equal(batches.length, 0, 'nothing to run, no executor');
  // alpha's answer to its report has the wrong id: the run is refused, and zeta is sent nothing more.
  const broken = twoSessions([answering({ next: RUN }), () => ({ message: { type: 'result', id: '9', capability: 'obligation.check', body: { final: FINAL } } })],
    [answering({ next: RUN_B }), answering({ final: FINAL })]);
  await assert.rejects(checkAll(broken.sessions, PLAN_TWO, os.tmpdir(), scripted((runs) => reportsFor(runs)).execute),
    (error) => error instanceof Stop && error.reason === 'wrong-id');
  assert.deepEqual(broken.order, [['alpha', '2', 'start'], ['zeta', '2', 'start'], ['alpha', '3', 'run.result']]);
});

test('batches: the wait is the longest wall_ms, below 0 read as 0, and 60 seconds more, at most a day', () => {
  const runWith = (wall) => ({ run: wall === undefined ? {} : { limits: { wall_ms: wall } } });
  assert.equal(batchWait([runWith(1000), runWith(5000)]), 65000);
  assert.equal(batchWait([runWith(-5)]), 60000);
  assert.equal(batchWait([runWith(1000), runWith(undefined)]), 24 * 60 * 60 * 1000);
  assert.equal(batchWait([runWith(24 * 60 * 60 * 1000)]), 24 * 60 * 60 * 1000);
  assert.equal(batchWait([runWith(1.5)]), 24 * 60 * 60 * 1000);
});

test('batches: a site floor can extend the batch wait', () => {
  const run = { run: { limits: { wall_ms: 1_800_000 } } };
  assert.equal(batchWait([run], 3_660_000), 3_660_000);
  assert.equal(batchWait([run], 1), 1_860_000);
  assert.equal(batchWait([{ run: {} }], 3_660_000), 86_400_000);
});

// Step 12's executor command, with a stand-in for the process: no command is started.
// `act(child)` plays the executor once it has been started; `stall` holds its standard
// input unread, `fail` breaks it. Ending it reports `ending` (processes.endTree's answer).
function standInExecutor(act, { stall = false, fail = false, starts = true, ending = { confirmed: true } } = {}) {
  const { PassThrough, Writable } = require('node:stream');
  const started = [];
  const ended = [];
  const start = (argv, cwd) => {
    if (!starts) return { pid: undefined, exited: Promise.resolve() };
    const child = { pid: 4242, stdout: new PassThrough(), stderr: new PassThrough(), exitCode: null, received: [] };
    child.exited = new Promise((resolve) => {
      child.exit = (code) => {
        child.exitCode = code;
        resolve();
      };
    });
    child.stdin = new Writable({
      write(chunk, encoding, callback) {
        child.received.push(chunk);
        if (stall) return;
        callback(fail ? new Error('EPIPE') : null);
      },
    });
    child.stdin.on('error', () => {});
    started.push({ argv, cwd, child });
    setImmediate(() => act(child));
    return child;
  };
  const end = async (child) => {
    ended.push(child);
    return ending;
  };
  return { start, end, started, ended };
}

const ANSWER_LINE = '{"ended":true,"reports":[]}\n';
const answers = (...writes) => (child) => {
  for (const write of writes) {
    if (write === 'eof') child.stdout.end();
    else if (typeof write === 'number') child.exit(write);
    else child.stdout.write(write);
  }
};

test('executor: the batch written whole, the command exited and its output closed, the first line taken', async () => {
  const batch = { runs: [{ number: 1, run_key: 'sha256:k', run: RUN }] };
  const fake = standInExecutor(answers('{"ended":tr', `ue,"reports":[]}\n{"later": 1.5}\n${'x'.repeat(1 << 20)}\nnot json\n`, 'eof', 0));
  const got = await executeBatch(['run-batch', '--flag'], 'the-root', batch, 1000, fake);
  assert.deepEqual(got, { answer: { ended: true, reports: [] } }, 'lines after the first are not read');
  assert.deepEqual(fake.started.map(({ argv, cwd }) => [argv, cwd]), [[['run-batch', '--flag'], 'the-root']]);
  assert.equal(Buffer.concat(fake.started[0].child.received).toString('utf8'), `${JSON.stringify(batch)}\n`);
  assert.deepEqual(fake.ended, [fake.started[0].child], 'its own process group ended, once');
});

test('executor: what does not all happen in time is a timeout', async () => {
  for (const [act, options, why] of [
    [answers(ANSWER_LINE, 0), {}, 'its output kept open (by a process it started)'],
    [answers(ANSWER_LINE, 'eof'), {}, 'it does not exit'],
    [answers(ANSWER_LINE, 'eof', 0), { stall: true }, 'it does not read the batch'],
  ]) {
    const fake = standInExecutor(act, options);
    assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 40, fake), { timedOut: true }, why);
    assert.equal(fake.ended.length, 1, why);
  }
});

test('executor: no start, a broken input, another exit status or an unreadable first line is no answer', async () => {
  const notStarted = standInExecutor(() => {}, { starts: false });
  assert.deepEqual(await executeBatch(['nothing-here'], 'the-root', { runs: [] }, 1000, notStarted), {});
  assert.deepEqual(notStarted.ended, [], 'nothing of its own to end');
  for (const [act, options, why] of [
    [answers(ANSWER_LINE, 'eof', 0), { fail: true }, 'the batch could not be written'],
    [answers(ANSWER_LINE, 'eof', 1), {}, 'exit status 1'],
    [answers('{"ended":true,"reports":[]}\r\n', 'eof', 0), {}, 'a carriage return'],
    [answers(Buffer.from('﻿{"ended":true,"reports":[]}\n', 'utf8'), 'eof', 0), {}, 'a byte-order mark'],
    [answers('{"ended":true,"reports":[],"n":1.5}\n', 'eof', 0), {}, 'a fraction'],
    [answers('{"ended":true,"ended":true,"reports":[]}\n', 'eof', 0), {}, 'a key twice'],
    [answers('\n{"ended":true,"reports":[]}\n', 'eof', 0), {}, 'an empty first line'],
    [answers('{"ended":true,"reports":[]}', 'eof', 0), {}, 'no line feed'],
    [answers('[]\n', 'eof', 0), {}, 'not an object'],
    [answers('', 'eof', 0), {}, 'nothing at all'],
  ]) {
    const fake = standInExecutor(act, options);
    assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 1000, fake), {}, why);
    assert.equal(fake.ended.length, 1, why);
  }
});

// A first line of `bytes` bytes, its line feed included, in 1 MiB pieces.
function firstLineOf(bytes) {
  const shell = '{"ended":true,"reports":[],"pad":""}\n';
  const line = `{"ended":true,"reports":[],"pad":"${'x'.repeat(bytes - shell.length)}"}\n`;
  const pieces = [];
  for (let at = 0; at < line.length; at += 1048576) pieces.push(line.slice(at, at + 1048576));
  return pieces;
}

test('executor: a first line of up to 16 MiB is read, a longer one is over the cap; an output that fails or closes early is no answer', async () => {
  // Exactly 16 MiB, the line feed counted, is read whole (issue 211).
  const atCap = standInExecutor(answers(...firstLineOf(16 * 1048576), 'more after it\n', 'eof', 0));
  const got = await executeBatch(['run-batch'], 'the-root', { runs: [] }, 5000, atCap);
  assert.equal(got.answer && got.answer.pad.length, 16 * 1048576 - '{"ended":true,"reports":[],"pad":""}\n'.length);
  assert.equal(atCap.ended.length, 1);
  // One byte more is over the cap: not read further, and the executor is ended without
  // being waited for (it never exits here, and the wait is far longer than the test).
  const overCap = standInExecutor(answers(...firstLineOf(16 * 1048576 + 1)));
  const started = Date.now();
  assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 60000, overCap), { overCap: true });
  assert.ok(Date.now() - started < 30000, 'not waited for');
  assert.equal(overCap.ended.length, 1);
  // Past the cap with no line feed at all is the same.
  const noLineFeed = standInExecutor(answers('x'.repeat(16 * 1048576), 'eof', 0));
  assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 5000, noLineFeed), { overCap: true });
  for (const [act, why] of [
    // The whole first line is read first, so only the way the output ends tells.
    [(child) => {
      child.stdout.write(ANSWER_LINE);
      setImmediate(() => {
        child.stdout.destroy(new Error('EIO'));
        child.exit(0);
      });
    }, 'an output that fails after a whole first line'],
    [(child) => {
      child.stdout.write(ANSWER_LINE);
      setImmediate(() => {
        child.stdout.destroy();
        child.exit(0);
      });
    }, 'an output closed without coming to its end'],
  ]) {
    const fake = standInExecutor(act);
    assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 1000, fake), {}, why);
    assert.equal(fake.ended.length, 1, why);
  }
  // A failed output with no exit: the common deadline wins.
  const hung = standInExecutor((child) => {
    child.stdout.write(ANSWER_LINE);
    setImmediate(() => child.stdout.destroy(new Error('EIO')));
  });
  assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 40, hung), { timedOut: true });
  assert.equal(hung.ended.length, 1);
});

test('executor: a batch whose processes cannot be confirmed gone is teardown, whatever it answered (decision 0051)', async () => {
  const unconfirmed = { confirmed: false, why: 'not-read', detail: 'the table could not be read in time' };
  for (const [ending, why] of [[unconfirmed, 'a report that does not confirm'], [null, 'no report at all']]) {
    const fake = standInExecutor(answers(ANSWER_LINE, 'eof', 0), { ending });
    assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 1000, fake), { teardown: true }, why);
    assert.equal(fake.ended.length, 1, `${why}: ended once`);
  }
  const confirmed = standInExecutor(answers(ANSWER_LINE, 'eof', 0));
  assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 1000, confirmed), { answer: { ended: true, reports: [] } });
});

test('closing: a kept session whose processes cannot be confirmed gone refuses with teardown; a refusal reached first stands', async () => {
  const processes = require('./processes');
  const unreadable = {
    endTree() {},
    kill() {},
    readTable: () => ({ failure: 'empty', detail: 'no process' }),
    now: () => 0,
    pause: async () => {},
    fileTimeNow: () => 0n,
  };
  // Stand-ins with an id, so that their teardown is confirmed against the system above; no process is behind them.
  const withId = (name, calls) => ({ ...standIn(name, calls), child: { pid: 4243, startedAt: 0n, hasExited: false, exited: Promise.resolve() } });
  const restore = processes.useSystem(unreadable);
  try {
    const calls = [];
    const sessions = [withId('a', calls), withId('b', calls)];
    await assert.rejects(closeSessions(sessions), (error) => {
      assert.ok(error instanceof Stop, String(error));
      assert.equal(error.reason, 'teardown');
      assert.match(error.detail, /binding a: .*empty: no process/);
      return true;
    });
    assert.deepEqual(calls, ['a:shutdown', 'a:close', 'b:shutdown', 'b:close'], 'every session is still ended');
    const stop = new Stop('deadline', 'binding z: the session broke');
    const given = await afterClosing(stop, [withId('c', calls)]);
    assert.equal(given.reason, 'deadline', 'the reason the run had reached stands');
    assert.equal(given.cleanup.reason, 'teardown');
  } finally {
    restore();
  }
});

test('planted: an answer taken before the command\'s output has closed', async () => {
  const damaged = planted('Promise.all([written, child.exited, outputClosed])', "Promise.all([written, child.exited, 'eof'])");
  const kept = () => standInExecutor(answers(ANSWER_LINE, 0));
  assert.deepEqual(await executeBatch(['run-batch'], 'the-root', { runs: [] }, 40, kept()), { timedOut: true });
  assert.deepEqual(await damaged.executeBatch(['run-batch'], 'the-root', { runs: [] }, 40, kept()), { answer: { ended: true, reports: [] } });
});

// Step 13: recording, on small files in a folder of the test's own.

const sha = (text) => `sha256:${crypto.createHash('sha256').update(text).digest('hex')}`;
const PRE_A1 = { obligation: 'sha256:o1', kind: 'check', inputs: { n: 1 } };
const PRE_A2 = { obligation: 'sha256:o2', kind: 'check', inputs: { n: 2 } };
const PRE_A3 = { obligation: 'sha256:o3', kind: 'check', inputs: { n: 3 } };

// A root with m/a.txt and m/b.txt, a kept session keyed on their bytes, and the run's input.
function recordingProject(body) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-record-'));
  try {
    fs.mkdirSync(path.join(root, 'm'));
    fs.mkdirSync(path.join(root, 'records'));
    fs.writeFileSync(path.join(root, 'm', 'a.txt'), 'a\n');
    fs.writeFileSync(path.join(root, 'm', 'b.txt'), 'b\n');
    const session = keptSession('alpha', [], {
      obligations: [obligation('a1', 'm/a.txt'), obligation('a2', 'm/b.txt'), obligation('a3', 'm/b.txt')],
      request: { binding: 'alpha', definitions: [], files: [{ path: 'm/a.txt', identity: sha('a\n') }, { path: 'm/b.txt', identity: sha('b\n') }] },
    });
    const asked = { root, ledger: 'l/run.ledger', owner_ledger: 'records/owner.ledger', site: { writer: 'w', platform: PLATFORM } };
    const snapshot = { judged: { obligations: { a1: { preimage: PRE_A1 }, a2: { preimage: PRE_A2 }, a3: { preimage: PRE_A3 } } } };
    return body({ root, session, asked, snapshot, ledger: path.join(root, 'l', 'run.ledger') });
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

const RECORDED_RUN = { number: 1, key: identityOf(RUN), report: identityOf(EXITED) };
const ENDS = [
  { binding: 'alpha', name: 'a1', outcome: 'passed', strength: { class: 'c', rank: 'bounded' }, runs: [RECORDED_RUN] },
  { binding: 'alpha', name: 'a2', outcome: 'failed', strength: { class: 'c', rank: 'documented' }, runs: [RECORDED_RUN] },
  { binding: 'alpha', name: 'a3', outcome: 'unsupported' },
  { binding: 'zeta', name: 'z1', outcome: 'refused', reason: 'check-not-offered' },
];

// Decisions 0080 and 0082 rule 3. The kit judges the same through whole runs; here each ending stands alone.
test('not answered: the host\'s reason for what it ended, the provider\'s words for its own final, nothing where neither gave one', () => {
  const end = (name, outcome, more = {}) => ({ binding: 'alpha', name, outcome, ...more });
  const ends = [
    end('a', 'passed', { strength: { class: 'c', rank: 'bounded' }, runs: [RECORDED_RUN] }),
    end('b', 'unsupported', { reason: 'no-build', said: 'no-build' }),
    end('c', 'refused', { reason: 'bad-verdict' }),
    end('d', 'error', { said: 'teardown' }),
    end('e', 'error'),
    end('f', 'unsupported', { reason: 'no-build', said: 'no-build' }),
    end('g', 'unavailable', { reason: 'executor-unavailable' }),
    end('h', 'failed', { strength: { class: 'c', rank: 'bounded' }, runs: [RECORDED_RUN] }),
    end('i', 'error', { reason: 'timed-out' }),
  ];
  // A file of `f` and one of `h` had changed when they were read again: the host made both an error, and nobody gave words for that.
  const outcomes = ['passed', 'unsupported', 'refused', 'error', 'error', 'error', 'unavailable', 'error', 'error'];
  assert.deepEqual(notAnswered(ends, outcomes), [
    { binding: 'alpha', ended: 'error', name: 'd', provider_reason: 'teardown' },
    { binding: 'alpha', ended: 'error', name: 'e' },
    { binding: 'alpha', ended: 'error', name: 'f' },
    { binding: 'alpha', ended: 'error', name: 'h' },
    { binding: 'alpha', ended: 'error', name: 'i', reason: 'timed-out' },
    { binding: 'alpha', ended: 'refused', name: 'c', reason: 'bad-verdict' },
    { binding: 'alpha', ended: 'unavailable', name: 'g', reason: 'executor-unavailable' },
    { binding: 'alpha', ended: 'unsupported', name: 'b', provider_reason: 'no-build' },
  ]);
});

const evidence = (name, preimage, verdict, strength, level) => ({
  obligation: name, preimage, core_key: identityOf(preimage), platform: 'linux/x86_64', verdict, writer: 'w', strength, level, runs: [RECORDED_RUN],
});

const unsupported = (name, preimage, reason) => ({ obligation: name, preimage, core_key: identityOf(preimage), platform: 'linux/x86_64', writer: 'w', reason });

test('recording: each verdict one entry, in order, in one append; nothing for a check that never started', () => {
  recordingProject(({ session, asked, snapshot, ledger }) => {
    assert.deepEqual(recordVerdicts(asked, [session], snapshot, ENDS), ['passed', 'failed', 'unsupported', 'refused']);
    const read = ledgerFile.read({ ledger });
    assert.equal(read.torn, false);
    assert.deepEqual(read.entries.map((entry) => [entry.kind, entry.body]), [
      ['evidence', evidence('a1', PRE_A1, 'passed', { class: 'c', rank: 'bounded' }, 'bounded')],
      ['evidence', evidence('a2', PRE_A2, 'failed', { class: 'c', rank: 'documented' }, 'asserted')],
      ['unsupported', unsupported('a3', PRE_A3, 'no-reason-given')],
    ]);
    assert.equal(fs.existsSync(`${ledger}.lock`), false, 'the lock released');
  });
  recordingProject(({ root, session, asked, snapshot }) => {
    assert.deepEqual(recordVerdicts(asked, [session], snapshot, ENDS.slice(3)), ['refused']);
    assert.equal(fs.existsSync(path.join(root, 'l')), false, 'nothing kept: no folder made, no file, no lock');
  });
});

const undecided = (name, preimage, outcome, reason, by) => ({
  obligation: name, preimage, core_key: identityOf(preimage), platform: 'linux/x86_64', writer: 'w', outcome, reason, by,
});

// Decision 0080. Two of these endings no kit case brings about: a batch that is not answered in
// time takes a minute, and an executor that cannot be confirmed gone needs a broken system.
test('recording: why a check has no answer and who says so; nothing for one that never started or may still run', () => {
  const left = (outcome, more, spoil = () => {}) => recordingProject(({ root, session, asked, snapshot, ledger }) => {
    spoil(root);
    const outcomes = recordVerdicts(asked, [session], snapshot, [{ binding: 'alpha', name: 'a1', outcome, ...more }]);
    return [outcomes[0], fs.existsSync(ledger) ? ledgerFile.read({ ledger }).entries.map(({ kind, body }) => [kind, body]) : []];
  });
  const says = (outcome, reason, by) => [['undecided', undecided('a1', PRE_A1, outcome, reason, by)]];
  assert.deepEqual(left('error', { reason: 'batch-timed-out' }), ['error', says('error', 'batch-timed-out', 'host')]);
  assert.deepEqual(left('unavailable', { reason: 'executor-unavailable' }), ['unavailable', says('unavailable', 'executor-unavailable', 'host')]);
  assert.deepEqual(left('refused', { reason: 'bad-final' }), ['refused', says('error', 'bad-final', 'host')]);
  assert.deepEqual(left('error', { said: 'too-many-states' }), ['error', says('error', 'too-many-states', 'provider')]);
  assert.deepEqual(left('error', { said: 'Too many states.' }), ['error', says('error', 'no-reason-given', 'host')]);
  assert.deepEqual(left('error', {}), ['error', says('error', 'no-reason-given', 'host')]);
  // The host's words from a provider are the provider's, and mean nothing of what they mean for the host.
  assert.deepEqual(left('error', { said: 'teardown' }), ['error', says('error', 'teardown', 'provider')]);
  assert.deepEqual(left('error', { said: 'check-not-offered' }), ['error', says('error', 'check-not-offered', 'provider')]);
  assert.deepEqual(left('error', { reason: 'teardown' }), ['error', []]);
  assert.deepEqual(left('refused', { reason: 'check-not-offered' }), ['refused', []]);
  // `reason` is there for an unsupported verdict only if the provider's words are a stable token.
  assert.deepEqual(left('unsupported', { said: 'no-build', reason: 'no-build' }), ['unsupported', [['unsupported', unsupported('a1', PRE_A1, 'no-build')]]]);
  assert.deepEqual(left('unsupported', { said: 'No.' }), ['unsupported', [['unsupported', unsupported('a1', PRE_A1, 'no-reason-given')]]]);
  // The key of a check whose file changed no longer names what was checked. How it ended stands as it was counted.
  const change = (root) => fs.writeFileSync(path.join(root, 'm', 'a.txt'), 'changed\n');
  assert.deepEqual(left('refused', { reason: 'bad-final' }, change), ['refused', []]);
  assert.deepEqual(left('unavailable', { reason: 'executor-unavailable' }, change), ['unavailable', []]);
  assert.deepEqual(left('unsupported', { said: 'No.' }, change), ['error', []]);
});

test('ledger: why a check has no answer is written only if the last word on it says otherwise', () => {
  const left = (...entries) => recordingProject(({ ledger }) => {
    for (const entry of entries) assert.equal(ledgerFile.appendAll(ledger, [entry], 1000).refused, undefined);
    return ledgerFile.read({ ledger }).entries.length;
  });
  const whole = { ...PRE_A1, inputs: { targets: ['sha256:1'] }, provider: { name: 'p', version: '1', protocol: '0.2' } };
  const said = (outcome, reason, by) => ({ kind: 'undecided', body: undecided('a1', whole, outcome, reason, by) });
  const late = said('error', 'timed-out', 'host');
  const cannot = (reason) => ({ kind: 'unsupported', body: unsupported('a1', whole, reason) });
  assert.equal(left(late, late), 1);
  assert.equal(left(late, said('unavailable', 'timed-out', 'host')), 2, 'another outcome');
  assert.equal(left(late, said('error', 'cancelled', 'host')), 2, 'another reason');
  assert.equal(left(late, said('error', 'timed-out', 'provider')), 2, 'said by another');
  assert.equal(left(late, cannot('timed-out'), late), 3, 'an unsupported entry came between');
  assert.equal(left(cannot('no-build'), cannot('no-build')), 1);
  assert.equal(left(cannot('no-build'), cannot('no-tool')), 2, 'unsupported for another reason');
  assert.equal(left(cannot('timed-out'), late, cannot('timed-out')), 3, 'an undecided entry came between');
  assert.equal(left(late, { kind: 'evidence', body: { obligation: 'a1' } }, late), 2, 'evidence says nothing about why');
});

test('batches: the host says why a batch gave a check no report', async () => {
  const ends = async (outcome) => {
    const { sessions } = twoSessions([answering({ next: RUN }), answering({ final: FINAL })], [answering({ next: RUN_B }), answering({ final: FINAL })]);
    return (await checkAll(sessions, PLAN_TWO, os.tmpdir(), scripted(outcome).execute)).map((end) => [end.outcome, end.reason]);
  };
  const both = (outcome, reason) => [[outcome, reason], [outcome, reason]];
  assert.deepEqual(await ends(() => ({ timedOut: true })), both('error', 'batch-timed-out'));
  assert.deepEqual(await ends(() => ({ overCap: true })), both('error', 'batch-report-mismatch'));
  assert.deepEqual(await ends(() => ({ teardown: true })), both('error', 'teardown'));
  assert.deepEqual(await ends(() => ({})), both('unavailable', 'executor-unavailable'));
  assert.deepEqual(await ends(() => ({ answer: { ended: true, reports: [] } })), both('error', 'run-missing'));
});

test('recording: an input changed or gone since it was keyed makes its verdict an error, not recorded', () => {
  recordingProject(({ root, session, asked, snapshot, ledger }) => {
    fs.writeFileSync(path.join(root, 'm', 'a.txt'), 'changed\n');
    fs.rmSync(path.join(root, 'm', 'b.txt'));
    assert.deepEqual(recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2)), ['error', 'error']);
    assert.equal(fs.existsSync(ledger), false);
  });
  recordingProject(({ root, session, asked, snapshot, ledger }) => {
    fs.writeFileSync(path.join(root, 'm', 'b.txt'), 'changed\n');
    assert.deepEqual(recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2)), ['passed', 'error']);
    assert.deepEqual(ledgerFile.read({ ledger }).entries.map((entry) => entry.body.obligation), ['a1'], 'only a1, whose own input is a.txt');
  });
});

test('recording: an ending cut short is cut off; a corrupt or locked ledger is not written', () => {
  const ledgerCode = require('./ledger');
  recordingProject(({ session, asked, snapshot, ledger }) => {
    fs.mkdirSync(path.dirname(ledger));
    const first = ledgerFile.append({ ledger, kind: 'note', body: { n: 1 }, wait_ms: 1000 });
    assert.ok(first.appended);
    const torn = ledgerCode.encodeEntry({ previous: first.appended, kind: 'note', body: { n: 2 } }).line.subarray(0, 20);
    fs.appendFileSync(ledger, torn);
    assert.equal(ledgerFile.read({ ledger }).torn, true);
    recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2));
    const read = ledgerFile.read({ ledger });
    assert.equal(read.torn, false);
    assert.deepEqual(read.entries.map((entry) => entry.kind), ['note', 'evidence', 'evidence']);
  });
  recordingProject(({ session, asked, snapshot, ledger }) => {
    fs.mkdirSync(path.dirname(ledger));
    fs.writeFileSync(ledger, 'not a ledger\n');
    assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2)), (error) => error instanceof Stop && error.reason === 'ledger-not-written');
    assert.equal(fs.readFileSync(ledger, 'utf8'), 'not a ledger\n', 'left as it was');
    assert.equal(fs.existsSync(`${ledger}.lock`), false);
  });
  recordingProject(({ session, asked, snapshot, ledger }) => {
    fs.mkdirSync(path.dirname(ledger));
    fs.writeFileSync(`${ledger}.lock`, '');
    assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2), { waitMs: 30 }),
      (error) => error instanceof Stop && error.reason === 'ledger-not-written');
    assert.equal(fs.existsSync(ledger), false);
    assert.equal(fs.existsSync(`${ledger}.lock`), true, 'a lock that is not ours is left alone');
  });
});

test('recording: the run\'s ledger, become the owner\'s or reached through a link, is not written', { skip: noLinks }, () => {
  recordingProject(({ root, session, asked, snapshot, ledger }) => {
    fs.mkdirSync(path.dirname(ledger));
    fs.writeFileSync(path.join(root, 'records', 'owner.ledger'), '');
    fs.linkSync(path.join(root, 'records', 'owner.ledger'), ledger);
    assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2)), (error) => error instanceof Stop && error.reason === 'ledger-not-written');
    assert.equal(fs.readFileSync(path.join(root, 'records', 'owner.ledger'), 'utf8'), '');
  });
  recordingProject(({ root, session, asked, snapshot }) => {
    fs.mkdirSync(path.join(root, 'elsewhere'));
    fs.symlinkSync(path.join(root, 'elsewhere'), path.join(root, 'l'));
    assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2)), (error) => error instanceof Stop && error.reason === 'ledger-not-written');
    assert.deepEqual(fs.readdirSync(path.join(root, 'elsewhere')), []);
  });
});

// The run's batch append, with file operations that write short, fail or cannot undo.
const ioWith = (changes) => ({
  openSync: fs.openSync, ftruncateSync: fs.ftruncateSync, writeSync: fs.writeSync, fsyncSync: fs.fsyncSync, closeSync: fs.closeSync, ...changes,
});
const TWO = [{ kind: 'evidence', body: { n: 1 } }, { kind: 'evidence', body: { n: 2 } }];

// A ledger holding one whole entry, and a torn ending after it when `torn`.
function heldLedger(body, torn = false) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-append-'));
  try {
    const ledger = path.join(root, 'run.ledger');
    const first = ledgerFile.append({ ledger, kind: 'note', body: { n: 0 }, wait_ms: 1000 });
    const whole = fs.readFileSync(ledger);
    if (torn) fs.appendFileSync(ledger, 'dodona1 9');
    return body({ ledger, whole, first: first.appended });
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test('batch append: writes that come back short are carried on at the right place', () => {
  heldLedger(({ ledger }) => {
    let calls = 0;
    const io = ioWith({
      writeSync: (descriptor, bytes, offset, length, position) => {
        calls += 1;
        return fs.writeSync(descriptor, bytes, offset, Math.min(length, 7), position);
      },
    });
    const got = ledgerFile.appendAll(ledger, TWO, 1000, { io });
    assert.equal(got.appended.length, 2);
    assert.ok(calls > 2, 'more than one write');
    const read = ledgerFile.read({ ledger });
    assert.deepEqual(read.entries.map((entry) => entry.body), [{ n: 0 }, { n: 1 }, { n: 2 }]);
    assert.equal(read.torn, false);
  });
});

test('batch append: a write or flush that fails leaves the ledger as it was, its entries whole', () => {
  for (const [why, changes, torn] of [
    ['a write that makes no progress', { writeSync: () => 0 }],
    ['a write that fails after part was written', (() => {
      let first = true;
      return {
        writeSync: (descriptor, bytes, offset, length, position) => {
          if (!first) throw Object.assign(new Error('EIO'), { code: 'EIO' });
          first = false;
          return fs.writeSync(descriptor, bytes, offset, Math.min(length, 30), position);
        },
      };
    })()],
    ['a flush that fails after every byte was written', (() => {
      let first = true;
      return {
        fsyncSync: (descriptor) => {
          if (first) {
            first = false;
            throw new Error('EIO on fsync');
          }
          return fs.fsyncSync(descriptor);
        },
      };
    })()],
    ['a failure after a torn ending was cut', { writeSync: () => { throw new Error('ENOSPC'); } }, true],
  ]) {
    heldLedger(({ ledger, whole }) => {
      const io = ioWith(changes);
      const done = [];
      const watched = {
        ...io,
        ftruncateSync: (descriptor, length) => { io.ftruncateSync(descriptor, length); done.push('cut'); },
        fsyncSync: (descriptor) => { io.fsyncSync(descriptor); done.push('flushed'); },
      };
      const got = ledgerFile.appendAll(ledger, TWO, 1000, { io: watched });
      assert.deepEqual(done.slice(-2), ['cut', 'flushed'], `${why}: the cut is on the disk too`);
      assert.equal(got.refused, 'not-written', why);
      assert.equal(got.rolled_back, true, why);
      assert.deepEqual(fs.readFileSync(ledger), whole, `${why}: only the whole entry it held`);
      assert.equal(fs.existsSync(`${ledger}.lock`), false, why);
    }, torn);
  }
});

test('batch append: an undo that cannot be done is said, and the run is refused', () => {
  heldLedger(({ ledger }) => {
    const io = ioWith({
      writeSync: () => { throw new Error('EIO'); },
      ftruncateSync: () => { throw new Error('EROFS'); },
    });
    const got = ledgerFile.appendAll(ledger, TWO, 1000, { io });
    assert.deepEqual([got.refused, got.rolled_back], ['not-written', false]);
    assert.match(got.detail, /EIO.*not cut back: EROFS/);
  });
  recordingProject(({ session, asked, snapshot }) => {
    const io = ioWith({ fsyncSync: () => { throw new Error('EIO'); } });
    assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2), { io }),
      (error) => error instanceof Stop && error.reason === 'ledger-not-written' && /could not be cut back/.test(error.detail));
  });
});

test('batch append: the target is judged again once the lock is held, before the ledger is read', () => {
  heldLedger(({ ledger, whole }) => {
    let lockHeld = null;
    const got = ledgerFile.appendAll(ledger, TWO, 1000, {
      check: () => {
        lockHeld = fs.existsSync(`${ledger}.lock`);
        return 'it has become the owner\'s ledger';
      },
      io: ioWith({ openSync: () => { throw new Error('opened after a refusal'); } }),
    });
    assert.deepEqual(got, { refused: 'unsafe', detail: 'it has become the owner\'s ledger' });
    assert.equal(lockHeld, true);
    assert.deepEqual(fs.readFileSync(ledger), whole);
    assert.equal(fs.existsSync(`${ledger}.lock`), false);
  });
});

test('batch append: an entry written before the lock was held stays, and is followed', () => {
  heldLedger(({ ledger, first }) => {
    const other = require('./ledger').encodeEntry({ previous: first, kind: 'note', body: { n: 'other' } });
    // `check` is asked as soon as the lock is held. A kernel that had read the ledger before that would write over this entry.
    const got = ledgerFile.appendAll(ledger, TWO, 1000, { check: () => { fs.appendFileSync(ledger, other.line); return null; } });
    assert.equal(got.appended.length, 2);
    const { entries, torn } = ledgerFile.read({ ledger });
    assert.deepEqual(entries.map((entry) => entry.body), [{ n: 0 }, { n: 'other' }, { n: 1 }, { n: 2 }]);
    assert.deepEqual([entries[2].previous, torn], [other.identity, false]);
  });
});

test('planted: a short write taken as the whole of it', () => {
  const source = fs.readFileSync(path.join(__dirname, 'ledger-file.js'), 'utf8');
  const needle = '    done += wrote;\n';
  assert.equal(source.split(needle).length, 2);
  const where = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-planted-'));
  try {
    const damaged = source.replace(needle, '    done = bytes.length;\n')
      .replace(/require\('\.\/([^']+)'\)/g, (whole, name) => `require(${JSON.stringify(path.join(__dirname, name))})`);
    fs.writeFileSync(path.join(where, 'ledger-file.js'), damaged);
    const plantedFile = require(path.join(where, 'ledger-file.js'));
    heldLedger(({ ledger }) => {
      const io = ioWith({ writeSync: (descriptor, bytes, offset, length, position) => fs.writeSync(descriptor, bytes, offset, Math.min(length, 7), position) });
      assert.ok(plantedFile.appendAll(ledger, TWO, 1000, { io }).appended, 'the damaged copy says it appended');
      assert.notEqual((ledgerFile.read({ ledger }).entries || []).length, 3, 'but the ledger does not hold the entries');
    });
  } finally {
    fs.rmSync(where, { recursive: true, force: true });
  }
});

test('planted: verdicts recorded without reading the inputs again', () => {
  const damaged = planted('if (!stillTheSame(root, startBody(session, end.name).inputs)) {', 'if (false) {');
  recordingProject(({ root, session, asked, snapshot, ledger }) => {
    fs.writeFileSync(path.join(root, 'm', 'a.txt'), 'changed\n');
    assert.deepEqual(damaged.recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 1)), ['passed']);
    assert.equal(ledgerFile.read({ ledger }).entries.length, 1, 'the damaged copy recorded it');
  });
});

test('planted: a run reported twice taken as reported once', async () => {
  const damaged = planted("    if (reports.has(item.run_key)) return all('error', 'batch-report-mismatch');\n", '');
  const answer = (runs) => ({ answer: { ended: true, reports: [...reportsFor(runs).answer.reports, reportsFor(runs).answer.reports[0]] } });
  const ends = async (module) => {
    const { sessions } = twoSessions([answering({ next: RUN }), answering({ final: FINAL })], [answering({ next: RUN_B }), answering({ final: FINAL })]);
    return (await module.checkAll(sessions, PLAN_TWO, os.tmpdir(), scripted(answer).execute)).map((end) => end.outcome);
  };
  assert.deepEqual(await ends({ checkAll }), ['error', 'error']);
  assert.deepEqual(await ends(damaged), ['passed', 'passed']);
});

// Steps 1 to 14 composed, with a real provider process and a scripted executor.

const RUN_M = {
  program: { tool: 'checker', path: 'bin/check' }, args: ['m/a.txt'], inputs: [{ path: 'm/a.txt', identity: sha('m\n') }], outputs: [],
  tools: [{ name: 'checker', digest: CHECKER.digest }], platform: PLATFORM,
};

function runFixture(root) {
  return sessionProject(root, [['zeta', ['obligation.enumerate', 'obligation.check'], 'm']],
    { zeta: { obligations: [obligation('a1', 'm/a.txt'), obligation('a2', 'm/a.txt')], rejected: [{ name: 'ghost' }] } },
    { a1: [{ next: RUN_M }, { final: FINAL }], a2: [{ next: RUN_M }, { final: { verdict: 'failed', strength: { class: 'c', rank: 'sampled' } } }] });
}

const COUNT_ZERO = { known_unsupported: 0, passed: 0, failed: 0, error: 0, unavailable: 0, unsupported: 0, refused: 0 };

function countsAddUp(counts) {
  assert.equal(counts.reused + counts.known_unsupported + counts.checked, counts.obligations, 'reuse, known unsupported and checks add up to the obligations');
  assert.equal(['passed', 'failed', 'error', 'unavailable', 'unsupported', 'refused'].reduce((sum, key) => sum + counts[key], 0), counts.checked,
    'the verdicts and refusals add up to the checks');
}

function everyProcessShutDown(log) {
  for (const [pid, seen] of messagesByProcess(log)) assert.equal(seen[seen.length - 1].type, 'shutdown', `process ${pid}`);
}

test('run: checked, recorded and reported as the status command reports; a second run reuses exactly what is recorded', async () => {
  const root = project();
  try {
    const { asked, log } = runFixture(root);
    const first = scripted((runs) => reportsFor(runs));
    const out = await runProject(asked, { execute: first.execute });
    assert.deepEqual(out.counts, { obligations: 2, reused: 0, checked: 2, ...COUNT_ZERO, passed: 1, failed: 1, not_checkable: 1 });
    assert.deepEqual(first.batches.map(({ batch }) => batch.runs.length), [2]);
    assert.deepEqual([out.report.obligations.a1.status, out.report.obligations.a2.status], ['passed', 'failed']);
    assert.deepEqual(out.ledger, { entries: 2, torn: false });
    // Its report is what the status command reports straight after.
    const { counts, not_answered: silent, ...reported } = out;
    countsAddUp(counts);
    assert.deepEqual(silent, []);
    assert.deepEqual(reported, await projectStatus(Buffer.from(JSON.stringify(asked))));
    everyProcessShutDown(log);
    // Again: everything current is reused, nothing is sent to the executor, nothing more recorded.
    const second = scripted((runs) => reportsFor(runs));
    const again = await runProject(asked, { execute: second.execute });
    assert.equal(second.batches.length, 0);
    assert.deepEqual(again.counts, { obligations: 2, reused: 2, checked: 0, ...COUNT_ZERO, not_checkable: 1 });
    const { counts: againCounts, not_answered: silentAgain, ...reportedAgain } = again;
    assert.deepEqual(silentAgain, []);
    countsAddUp(againCounts);
    assert.deepEqual(reportedAgain, reported);
    everyProcessShutDown(log);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('run: no verdict from the executor is recorded as none, with the reason, and the counts still add up', async () => {
  const root = project();
  try {
    const { asked, log } = runFixture(root);
    const out = await runProject(asked, { execute: scripted(() => ({})).execute });
    assert.deepEqual(out.counts, { obligations: 2, reused: 0, checked: 2, ...COUNT_ZERO, unavailable: 2, not_checkable: 1 });
    countsAddUp(out.counts);
    assert.deepEqual(out.not_answered, ['a1', 'a2'].map((name) => ({ binding: 'zeta', name, ended: 'unavailable', reason: 'executor-unavailable' })));
    const { entries } = ledgerFile.read({ ledger: path.join(root, 'l', 'run.ledger') });
    assert.deepEqual(entries.map(({ kind, body }) => [kind, body.obligation, body.outcome, body.reason, body.by]),
      ['a1', 'a2'].map((name) => ['undecided', name, 'unavailable', 'executor-unavailable', 'host']));
    everyProcessShutDown(log);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('run: a ledger that turns corrupt before the report refuses at step 14, and what was recorded stays', async () => {
  const root = project();
  try {
    const { asked, log } = runFixture(root);
    asked.ledgers.unshift('l/other.ledger');
    const { execute } = scripted((runs) => {
      fs.writeFileSync(path.join(root, 'l', 'other.ledger'), 'not a ledger\n');
      return reportsFor(runs);
    });
    await assert.rejects(runProject(asked, { execute }), (error) => error instanceof Stop && error.reason === 'corrupt-ledger');
    assert.deepEqual(ledgerFile.read({ ledger: path.join(root, 'l', 'run.ledger') }).entries.map((entry) => entry.body.obligation), ['a1', 'a2']);
    everyProcessShutDown(log);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('transcript: every message both ways, in order, as the provider took and gave them, written as a new file', async () => {
  const root = project();
  try {
    const { asked, log } = runFixture(root);
    asked.transcript = 'transcript.json';
    const out = await runProject(asked, { execute: scripted((runs) => reportsFor(runs)).execute });
    assert.deepEqual([out.counts.passed, out.counts.failed], [1, 1]);
    const kept = JSON.parse(fs.readFileSync(path.join(root, 'transcript.json'), 'utf8'));
    assert.deepEqual(kept.map((entry) => [entry.to, entry.message.type, entry.message.id]), [
      ['provider', 'hello', undefined], ['kernel', 'manifest', undefined],
      ['provider', 'request', '1'], ['kernel', 'result', '1'],
      ['provider', 'request', '2'], ['kernel', 'result', '2'],
      ['provider', 'request', '3'], ['kernel', 'result', '3'],
      ['provider', 'request', '4'], ['kernel', 'result', '4'],
      ['provider', 'request', '5'], ['kernel', 'result', '5'],
      ['provider', 'shutdown', undefined],
    ]);
    // What it says went to the provider is what the provider logged taking, shutdown included.
    const [, seen] = processOf(messagesByProcess(log), 'zeta');
    const brief = (message) => [message.type, message.id, message.body && message.body.binding];
    assert.deepEqual(kept.filter((entry) => entry.to === 'provider').map((entry) => brief(entry.message)), seen.map((m) => [m.type, m.id, m.binding]));
    // And each answer is the provider's own, as it was scripted.
    assert.deepEqual(kept[5].message.body, { next: RUN_M });
    assert.deepEqual(kept[11].message.body, { final: { verdict: 'failed', strength: { class: 'c', rank: 'sampled' } } });
    assert.deepEqual(kept[4].message.body.inputs, [{ path: 'm/a.txt', identity: sha('m\n') }]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('transcript: a file there by the time it is written refuses the run, and the verdicts stay recorded', async () => {
  const root = project();
  try {
    const { asked, log } = runFixture(root);
    asked.transcript = 'transcript.json';
    const { execute } = scripted((runs) => {
      fs.writeFileSync(path.join(root, 'transcript.json'), 'someone else\'s');
      return reportsFor(runs);
    });
    await assert.rejects(runProject(asked, { execute }), (error) => error instanceof Stop && error.reason === 'transcript-not-written');
    assert.equal(fs.readFileSync(path.join(root, 'transcript.json'), 'utf8'), 'someone else\'s', 'not written over');
    assert.deepEqual(ledgerFile.read({ ledger: path.join(root, 'l', 'run.ledger') }).entries.map((entry) => entry.body.verdict), ['passed', 'failed']);
    everyProcessShutDown(log);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('transcript: a run refused before it reports writes none', async () => {
  const root = project();
  try {
    const { asked } = runFixture(root);
    asked.transcript = 'transcript.json';
    asked.ledgers.unshift('l/other.ledger');
    const { execute } = scripted((runs) => {
      fs.writeFileSync(path.join(root, 'l', 'other.ledger'), 'not a ledger\n');
      return reportsFor(runs);
    });
    await assert.rejects(runProject(asked, { execute }), (error) => error instanceof Stop && error.reason === 'corrupt-ledger');
    assert.equal(fs.existsSync(path.join(root, 'transcript.json')), false);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('recording: the target judged again: a ledger not a regular file, a step not a folder, a step not to be looked at', () => {
  const refusedWith = (pattern) => (error) => error instanceof Stop && error.reason === 'ledger-not-written' && pattern.test(error.detail);
  recordingProject(({ root, session, asked, snapshot }) => {
    fs.mkdirSync(path.join(root, 'l', 'run.ledger'), { recursive: true });
    assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2)), refusedWith(/not a regular file/));
  });
  recordingProject(({ root, session, asked, snapshot }) => {
    fs.writeFileSync(path.join(root, 'l'), 'a file where a folder belongs');
    assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2)), refusedWith(/not a folder/));
  });
  if (process.platform !== 'win32' && process.getuid?.() !== 0) {
    recordingProject(({ root, session, asked, snapshot }) => {
      fs.mkdirSync(path.join(root, 'l'));
      fs.chmodSync(path.join(root, 'l'), 0o000);
      try {
        assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2)), refusedWith(/cannot be looked at/));
      } finally {
        fs.chmodSync(path.join(root, 'l'), 0o755);
      }
    });
  }
  // An input that is no longer a regular file is not read: its verdict is an error.
  recordingProject(({ root, session, asked, snapshot }) => {
    fs.rmSync(path.join(root, 'm', 'a.txt'));
    fs.mkdirSync(path.join(root, 'm', 'a.txt'));
    assert.deepEqual(recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 1)), ['error']);
  });
});

test('recording: a lock that cannot be released is said, with what was seen done under it', () => {
  recordingProject(({ session, asked, snapshot, ledger }) => {
    const release = (descriptor) => {
      fs.closeSync(descriptor);
      throw new Error('EPERM on unlink');
    };
    assert.throws(() => recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 2), { release }),
      (error) => error instanceof Stop && error.reason === 'ledger-not-written'
        && /its entries were written and flushed; the lock could not be released: EPERM on unlink/.test(error.detail));
    assert.equal(ledgerFile.read({ ledger }).entries.length, 2, 'the entries are not undone');
  });
  heldLedger(({ ledger, whole }) => {
    const got = ledgerFile.appendAll(ledger, TWO, 1000, {
      io: ioWith({ writeSync: () => 0 }),
      release: (descriptor) => {
        fs.closeSync(descriptor);
        throw new Error('EPERM on unlink');
      },
    });
    assert.equal(got.refused, 'not-unlocked');
    assert.deepEqual([got.held.refused, got.held.rolled_back], ['not-written', true]);
    assert.deepEqual(fs.readFileSync(ledger), whole);
  });
});

// The `run` command itself, started as the run judge starts it: its input on standard
// input, one object on standard output, exit status 0.

// An executor that answers each run of its batch with a report of the run as described.
const EXECUTOR = `'use strict';
const fs = require('node:fs');
const batch = JSON.parse(fs.readFileSync(0, 'utf8'));
const reports = batch.runs.map((item) => ({ run_key: item.run_key, report: { end: 'exited', platform: item.run.platform, tools_ran: item.run.tools } }));
process.stdout.write(JSON.stringify({ ended: true, reports }) + '\\n');
`;

function command(name, input, cwd) {
  const { spawnSync } = require('node:child_process');
  const done = spawnSync(process.execPath, [path.join(__dirname, 'dodona-kernel2.js'), name], { input, cwd, timeout: 60000 });
  assert.equal(done.status, 0, `${name} exits 0: ${done.stderr}`);
  const text = done.stdout.toString('utf8');
  assert.ok(text.endsWith('\n') && text.indexOf('\n') === text.length - 1, 'one line');
  return JSON.parse(text);
}

test('the run command refuses input it cannot take before any provider is started', () => {
  const root = project();
  try {
    const { asked, log } = runFixture(root);
    for (const [input, why] of [
      [Buffer.from(JSON.stringify({ ...asked, executor: [] })), 'an executor that is no command'],
      [Buffer.from(JSON.stringify({ ...asked, ledger: 'l/other.ledger' })), 'a ledger not among the ledgers'],
      [Buffer.from(JSON.stringify({ ...asked, transcript: 'dodona.toml' })), 'a transcript over the project file'],
      [Buffer.from('{"root":'), 'no JSON object'],
    ]) {
      const answer = command('run', input, root);
      assert.deepEqual(Object.keys(answer), ['refused', 'detail'], why);
      assert.equal(answer.refused, 'bad-input', why);
    }
    assert.equal(fs.existsSync(log), false, 'no provider was started');
    assert.equal(fs.existsSync(path.join(root, 'l', 'run.ledger')), false);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('the run command checks, records and reports as status does, with counts', () => {
  const root = project();
  try {
    const { asked, log } = runFixture(root);
    fs.writeFileSync(path.join(root, 'code', 'executor.js'), EXECUTOR);
    asked.executor = [process.execPath, path.join(root, 'code', 'executor.js')];
    asked.transcript = 'transcript.json';
    const out = command('run', Buffer.from(JSON.stringify(asked)), root);
    assert.deepEqual(Object.keys(out), ['judged', 'report', 'coverage', 'policy_source', 'ledger', 'not_served', 'not_checkable',
      'not_checkable_why', 'not_matched', 'not_given', 'trusted_base', 'policy_not_applied', 'project_doubts', 'project_status', 'counts', 'not_answered']);
    assert.deepEqual(out.trusted_base, [{ binding: 'zeta', provider: 't.check', items: ['the machine'] }]);
    assert.deepEqual(out.counts, { obligations: 2, reused: 0, checked: 2, ...COUNT_ZERO, passed: 1, failed: 1, not_checkable: 1 });
    const { counts, not_answered: silent, ...reported } = out;
    countsAddUp(counts);
    assert.deepEqual(silent, []);
    const status = command('status', Buffer.from(JSON.stringify(asked)), root);
    assert.deepEqual(reported, status);
    assert.equal(JSON.parse(fs.readFileSync(path.join(root, 'transcript.json'), 'utf8')).length, 13);
    everyProcessShutDown(log);
    // Again, without the transcript (one is written once, to a new file): nothing left to check.
    delete asked.transcript;
    const again = command('run', Buffer.from(JSON.stringify(asked)), root);
    assert.deepEqual(again.counts, { obligations: 2, reused: 2, checked: 0, ...COUNT_ZERO, not_checkable: 1 });
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('answers: one of next and final, and nothing beside it (issue 225, decision 0103)', () => {
  assert.equal(shapeProblem({ next: {} }), null);
  assert.equal(shapeProblem({ final: {} }), null);
  for (const body of [{}, { next: {}, final: {} }, { next: {}, declared: [] }, { final: {}, declared: [] }, { declared: ['a.txt'] },
    { next: {}, other: 1 }, { final: {}, 'x-note': null }]) {
    assert.equal(shapeProblem(body), 'neither-or-both', JSON.stringify(body));
  }
});

test('an executor\'s output is read up to its first line feed and 16 MiB at most, the line feed counted (issue 211)', () => {
  const { PassThrough } = require('node:stream');
  const MiB16 = 16 * 1048576;
  const feed = (...pieces) => {
    const stream = new PassThrough();
    let overs = 0;
    const reader = firstLineReader(stream, () => { overs += 1; });
    for (const piece of pieces) stream.emit('data', Buffer.from(piece));
    return { first: reader.first().toString('latin1'), over: reader.over(), overs };
  };
  const exact = feed('a'.repeat(MiB16 - 1), '\nafter\n');
  assert.deepEqual([exact.first.length, exact.over, exact.overs], [MiB16, false, 0], 'exactly 16 MiB with its line feed is read');
  assert.deepEqual(feed('a'.repeat(MiB16), '\n'), { first: '', over: true, overs: 1 }, 'one byte more is over the cap, and nothing is kept');
  assert.deepEqual(feed('a'.repeat(MiB16 - 1)), { first: 'a'.repeat(MiB16 - 1), over: false, overs: 0 }, 'short of the cap, still waiting');
  const once = feed('a'.repeat(MiB16), 'more', 'and more\n');
  assert.deepEqual([once.over, once.overs], [true, 1], 'told once, the rest dropped');
  assert.deepEqual(feed('{"a":1}\nsecond line\n'), { first: '{"a":1}\n', over: false, overs: 0 }, 'what follows the line feed is not kept');
});

test('wire: lines a provider writes ahead of the host are held to a bound, then read in order (issue 211)', async () => {
  const { PassThrough } = require('node:stream');
  const { Wire, QUEUE_MOST_LINES } = require('./wire');
  const child = { stdout: new PassThrough(), stderr: new PassThrough(), stdin: new PassThrough() };
  const wire = new Wire(child, { maxLine: 1024, maxLog: 1024, strict: true });
  const total = QUEUE_MOST_LINES * 4;
  for (let n = 0; n < total; n += 1) child.stdout.write(`{"type":"note","n":${n}}\n`);
  child.stdout.end();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(wire.items.length, QUEUE_MOST_LINES, 'no more than the bound is held');
  assert.equal(wire.hasMore(), true);
  for (let n = 0; n < total; n += 1) {
    const { message } = await wire.next(performance.now() + 1000);
    assert.equal(message && message.n, n, 'every line, in order');
    assert.ok(wire.items.length <= QUEUE_MOST_LINES);
  }
  assert.deepEqual(await wire.next(performance.now() + 1000), { reason: 'closed' });
});

// Decision 0051 at the status command and the run: each place either maps a teardown
// that cannot be confirmed to its answer, witnessed alone (review of #232: these places
// were witnessed by nothing). On Unix every teardown is confirmed, so the system that
// processes.js confirms against is replaced (`useSystem`, for tests only) by one that ends
// real processes as Unix does and reads a table that shows none of them, except for the
// processes `fails(pid)` names, whose table cannot be read.
function tableFailingFor(fails) {
  const processes = require('./processes');
  let current = null;
  const ending = (pid) => {
    current = pid;
    for (const target of [-pid, pid]) {
      try {
        process.kill(target, 'SIGKILL');
      } catch (error) {
        // already gone
      }
    }
  };
  return {
    endTree: ending,
    kill: ending,
    readTable: () => (fails(current) ? { failure: 'not-read', detail: `the scripted table is not read for ${current}` }
      : { table: [{ pid: 1, parent: 0, created: 0n }] }),
    now: () => performance.now(),
    pause: async () => {},
    fileTimeNow: () => processes.fileTimeNow(),
  };
}

async function underSystem(system, act) {
  const restore = require('./processes').useSystem(system);
  try {
    return await act();
  } finally {
    restore();
  }
}

// What a call refused with: the Stop's reason, or null when it answered.
async function stopOf(act) {
  try {
    await act();
    return null;
  } catch (error) {
    if (error instanceof Stop) return error;
    throw error;
  }
}

const NO_STATUS_AFTER_TEARDOWN = 'the status command does not answer after a provider could not be confirmed gone';
const WRITER_TEARDOWN_IS_TEARDOWN = 'a ledger writer not confirmed gone after its append refuses the run with teardown';
const NO_RECORD_AFTER_READER_TEARDOWN = 'a run records nothing after its output reader could not be confirmed gone';
const NO_RETRY_AFTER_TEARDOWN = 'a check whose batch executor could not be confirmed gone is not retried, and nothing is recorded as passed for it';
const RUN_SAYS_TEARDOWN = 'a run with a check ended by teardown refuses with teardown, naming it, after recording the rest';

async function witnessStatusTeardown(module) {
  const root = project();
  try {
    const { asked } = runFixture(root);
    const bytes = Buffer.from(JSON.stringify(asked));
    const control = await module.projectStatus(bytes);
    assert.equal(control.refused, undefined, `the control: ${control.detail}`);
    const answer = await underSystem(tableFailingFor(() => true), () => module.projectStatus(bytes));
    assert.equal(answer.refused, 'teardown', `${NO_STATUS_AFTER_TEARDOWN}: ${JSON.stringify(answer.refused ?? Object.keys(answer))}`);
    assert.match(answer.detail, /binding zeta: .*not-read/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test('teardown: the status command refuses with teardown when a provider cannot be confirmed gone after its answer', async () => {
  await witnessStatusTeardown(require('./project-status'));
});

// A ledger writer that holds the lock of an empty ledger and confirms the commit.
const COMMITTING_WRITER = `
const crypto = require('node:crypto');
let buffered = '';
let opened = false;
const send = (m) => process.stdout.write(JSON.stringify(m) + '\\n');
process.stdin.on('data', (data) => {
  buffered += data;
  if (!opened && buffered.includes('\\n')) {
    opened = true;
    send({ type: 'held', snapshot: 'sha256:' + crypto.createHash('sha256').update('').digest('hex') });
  }
});
process.stdin.on('end', () => send({ type: 'committed' }));`;

async function witnessWriterTeardown(module) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-writer-'));
  try {
    fs.mkdirSync(path.join(root, 'm'));
    fs.mkdirSync(path.join(root, 'l'));
    fs.mkdirSync(path.join(root, 'records'));
    fs.writeFileSync(path.join(root, 'm', 'a.txt'), 'a\n');
    fs.writeFileSync(path.join(root, 'm', 'b.txt'), 'b\n');
    const session = keptSession('alpha', [], {
      request: { binding: 'alpha', definitions: [], files: [{ path: 'm/a.txt', identity: sha('a\n') }, { path: 'm/b.txt', identity: sha('b\n') }] },
    });
    const asked = {
      root, ledger: 'l/run.ledger', owner_ledger: 'records/owner.ledger', ledger_writer: [process.execPath, '-e', COMMITTING_WRITER],
      site: { writer: 'w', platform: PLATFORM, deadline_ms: 5000 },
    };
    const snapshot = { judged: { obligations: { a1: { preimage: PRE_A1 }, a2: { preimage: PRE_A2 } } } };
    assert.deepEqual(await module.recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 1)), ['passed'], 'the control: confirmed, recorded');
    const stop = await underSystem(tableFailingFor(() => true), () => stopOf(() => module.recordVerdicts(asked, [session], snapshot, ENDS.slice(0, 1))));
    assert.equal(stop && stop.reason, 'teardown', `${WRITER_TEARDOWN_IS_TEARDOWN}: ${stop && `${stop.reason}: ${stop.detail}`}`);
    assert.match(stop.detail, /^l\/run\.ledger: its entries were appended; the ledger writer could not be confirmed gone/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test('teardown: a ledger writer not confirmed gone after a confirmed append refuses the run with teardown, not ledger-not-written', async () => {
  await witnessWriterTeardown(require('./project-run'));
});

// An output reader that is ready and asked nothing, and says its process id first.
const PID_READER = "require('node:fs').writeFileSync(process.argv[1], String(process.pid)); process.stdout.write('{\"type\":\"ready\"}\\n'); "
  + "process.stdin.resume(); process.stdin.on('end', () => process.exit(0));";

async function witnessReaderRunTeardown(module) {
  const ran = async (fails) => {
    const root = project();
    try {
      const { asked } = runFixture(root);
      const pidFile = path.join(root, 'reader.pid');
      asked.output_reader = [process.execPath, '-e', PID_READER, pidFile];
      const readerPid = () => (fs.existsSync(pidFile) ? Number(fs.readFileSync(pidFile, 'utf8')) : null);
      let out = null;
      const stop = await underSystem(tableFailingFor((pid) => fails && pid === readerPid()),
        () => stopOf(async () => {
          out = await module.runProject(asked, { execute: scripted((runs) => reportsFor(runs)).execute });
        }));
      const ledger = path.join(root, 'l', 'run.ledger');
      return { stop, out, entries: fs.existsSync(ledger) ? ledgerFile.read({ ledger }).entries.length : 0 };
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  };
  const control = await ran(false);
  assert.ok(control.stop === null && control.entries === 2, `the control: ${control.stop && control.stop.detail}`);
  const torn = await ran(true);
  assert.ok(torn.stop !== null && torn.stop.reason === 'teardown' && torn.entries === 0,
    `${NO_RECORD_AFTER_READER_TEARDOWN}: ${torn.stop ? `${torn.stop.reason}: ${torn.stop.detail}` : 'reported'}, ${torn.entries} entries`);
  assert.match(torn.stop.detail, /^the output reader: /);
}

test('teardown: a run whose output reader cannot be confirmed gone refuses with teardown and records nothing', async () => {
  await witnessReaderRunTeardown(require('./project-run'));
});

// The ruling on decision 0051 (review of #232): a check whose batch executor could not be
// confirmed gone ends `error` with the reason `teardown`, which automatic retries do not
// take. a1 is passed in the first batch; a2 asks for a second run, whose batch is
// `second`, and has more answers ready for a retry. With `{}` (no answer) a2 is retried
// and passes: the control, showing the retry is there to be taken.
function retryFixture(root) {
  const more = [{ next: RUN_M }, { next: RUN_M }, { next: RUN_M }, { final: FINAL }];
  const { asked } = sessionProject(root, [['zeta', ['obligation.enumerate', 'obligation.check'], 'm']],
    { zeta: { obligations: [obligation('a1', 'm/a.txt'), obligation('a2', 'm/a.txt')], rejected: [] } },
    { a1: [{ next: RUN_M }, { final: FINAL }], a2: more });
  return { ...asked, check_retries: 1 };
}

async function witnessNoRetryAfterTeardown(module) {
  const ran = async (second) => {
    const root = project();
    try {
      const asked = retryFixture(root);
      const executor = scripted((runs, n) => (n === 2 ? second : reportsFor(runs)));
      const stop = await stopOf(() => module.runProject(asked, { execute: executor.execute }));
      const ledger = path.join(root, 'l', 'run.ledger');
      const entries = fs.existsSync(ledger) ? ledgerFile.read({ ledger }).entries : [];
      return { stop, batches: executor.batches.length, recorded: entries.map((entry) => `${entry.body.obligation}:${entry.body.verdict}`) };
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  };
  const control = await ran({});
  assert.deepEqual(control, { stop: null, batches: 3, recorded: ['a1:passed', 'a2:passed'] }, 'the control: an unavailable batch is retried');
  const torn = await ran({ teardown: true });
  assert.ok(torn.batches === 2 && !torn.recorded.some((entry) => entry.startsWith('a2:')),
    `${NO_RETRY_AFTER_TEARDOWN}: ${torn.batches} batches, recorded ${JSON.stringify(torn.recorded)}`);
  assert.deepEqual(torn.recorded, ['a1:passed'], 'what else the run reached is recorded');
  assert.ok(torn.stop !== null && torn.stop.reason === 'teardown' && /zeta\/a2/.test(torn.stop.detail),
    `${RUN_SAYS_TEARDOWN}: ${torn.stop ? `${torn.stop.reason}: ${torn.stop.detail}` : 'reported'}`);
}

test('teardown: a check whose batch executor cannot be confirmed gone is not retried; the run records the rest and refuses with teardown', async () => {
  await witnessNoRetryAfterTeardown(require('./project-run'));
});

// The planted defects of teardown at the status command and the run, one for each place
// above, are listed in defects.json as `unit_defects` (issue 253), each naming the teardown
// test above that must reject it; plant.js plants it in a copy and runs that test alone,
// counted separately from the kit catches, since no kit case can make a teardown fail
// without a fault input in a request (decision 0051).
