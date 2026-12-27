'use strict';
// Tests of plant.js, the planted-defect runner (issue 41): it credits only a rejection that repeats, never a
// judge that did not finish, and it removes only its own copy. The judge calls are faked.
// The supervisor controls start real test workers that only write inside their temporary directory.
//
//     node --test kernel2/test-plant.js

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { fork, spawnSync } = require('node:child_process');
const { compileFunction } = require('node:vm');
const plant = require('./plant.js');

function parsePlanted(source, file, defect) {
  const bindings = ['exports', 'require', 'module', '__filename', '__dirname'];
  const planted = plant.plantedText(source, defect);
  assert.notEqual(planted, null, `expected one replacement anchor for ${defect.name}`);
  assert.doesNotThrow(() => compileFunction(planted, bindings, { filename: file }), defect.name);
}

test('a syntax check refuses overlapping places even when the changed file parses', () => {
  assert.throws(() => parsePlanted('// aaa', 'rule.js', { name: 'overlap', find: 'aa', replace: 'b' }),
    /expected one replacement anchor for overlap/);
});

test('each planted JavaScript defect parses before running the kit', () => {
  const sources = new Map();
  const { defects, unit_defects: unitDefects } = require('./defects.json');
  for (const defect of [...defects, ...unitDefects]) {
    const file = path.join(__dirname, defect.file);
    if (!sources.has(file)) sources.set(file, fs.readFileSync(file, 'utf8'));
    parsePlanted(sources.get(file), file, defect);
  }
});


const done = (status, stdout = '', stderr = '') => ({ status, signal: null, stdout, stderr });
const killed = (signal) => ({ status: null, signal, stdout: '', stderr: '' });
// What spawnSync returns when the process could not start, outgrew its buffer or ran out of time.
const failed = (code, signal = null) => ({ status: null, signal, stdout: null, stderr: null, error: Object.assign(new Error(code), { code }) });
const summary = (scenarios, matched, rejected, unfinished = 0) =>
  JSON.stringify({ scenarios, matched, all_matched: matched === scenarios, unfinished, rejected });
const kit = (cases) => done(cases.length ? 1 : 0, cases.map((c) => `MISMATCH ${c}\n`).join('') + summary(3, 3 - cases.length, cases) + '\n');
// What tools/run_ledger_cases.py prints: a line per check, any writer's diagnostics, then the same footer as the
// scenarios with its count under `checks` (issue 41). The options make reports it must not give.
const ledger = (rejected, { status = rejected.length ? 1 : 0, unfinished = 0, key = 'checks', allMatched, before = '' } = {}) =>
  done(status, before + rejected.map((c) => `MISMATCH ${c}: detail\n`).join('') + JSON.stringify({
    [key]: 40, matched: 40 - rejected.length, unfinished, rejected,
    all_matched: allMatched === undefined ? rejected.length === 0 && unfinished === 0 : allMatched,
  }) + '\n');
// What tools/run_input_cases.py prints: a line per case, then the same footer with its count under `cases` (issue 41).
const DUPLICATE_KEY = 'a key repeated in one object is refused';
const input = (rejected, { status = rejected.length ? 1 : 0, unfinished = 0, key = 'cases' } = {}) =>
  done(status, rejected.map((c) => `MISMATCH ${c} (exit 0)\n`).join('') + JSON.stringify({
    [key]: 6, matched: 6 - rejected.length - unfinished, unfinished, rejected,
    all_matched: rejected.length === 0 && unfinished === 0,
  }) + '\n');
// What tools/run_key_vectors.py prints: a line per wrong answer, then the same footer with its count under `vectors`.
const keys = (rejected, { status = rejected.length ? 1 : 0, unfinished = 0, key = 'vectors' } = {}) =>
  done(status, rejected.map((c) => `MISMATCH ${c}: expected {}, got {}\n`).join('') + JSON.stringify({
    [key]: 23, matched: 23 - rejected.length - unfinished, unfinished, rejected,
    all_matched: rejected.length === 0 && unfinished === 0,
  }) + '\n');
// What tools/run_attest_check.py prints: a line per record graded, then the same footer with its count under `cases`.
const CHANGED = 'changed after signing';
const UNCOVERED = 'one fact left uncovered';
const attest = (rejected, { status = rejected.length ? 1 : 0, unfinished = 0, key = 'cases' } = {}) =>
  done(status, rejected.map((c) => `MISMATCH ${c}: kernel says None, None; the signer's own check says True\n`).join('') + JSON.stringify({
    [key]: 7, matched: 7 - rejected.length - unfinished, unfinished, rejected,
    all_matched: rejected.length === 0 && unfinished === 0,
  }) + '\n');
// What tools/run_harness_check.py prints: the known-answer control and a line per record graded, then the same footer
// with its count under `cases`: seven kernel cases and the control (issue 41).
const NODS = 'a checker that agrees with everything';
const NO_KNOWN = 'the same with no known cases';
const harness = (rejected, { status = rejected.length ? 1 : 0, unfinished = 0, key = 'cases' } = {}) =>
  done(status, rejected.map((c) => `MISMATCH ${c}: the checker agreed; kernel says None, None\n`).join('') + JSON.stringify({
    [key]: 8, matched: 8 - rejected.length - unfinished, unfinished, rejected,
    all_matched: rejected.length === 0 && unfinished === 0,
  }) + '\n');

function caseReport(rejected, totals, { status = rejected.length ? 1 : 0, unfinished = 0, fields = {} } = {}) {
  const footer = {
    ...totals, matched: (totals.judged ?? totals.cases ?? totals.vectors) - rejected.length - unfinished, rejected,
    unfinished, all_matched: rejected.length === 0 && unfinished === 0, ...fields,
  };
  return done(status, rejected.map((name) => `MISMATCH ${name}: detail\n`).join('') + JSON.stringify(footer) + '\n');
}
const session = (rejected, options) => caseReport(rejected, { cases: 22 }, options);
const projectStatus = (rejected, options) => caseReport(rejected, { cases: 252, judged: 243, skipped: 9 }, options);
const runReceipts = (rejected, options) => caseReport(rejected, { cases: 2, judged: 2, skipped: 0 }, options);
const hostCheck = (rejected, options) => caseReport(rejected, { cases: 134, judged: 131, skipped: 3 }, options);
const canonical = (rejected, options) => caseReport(rejected, { vectors: 25 }, options);
const paths = (rejected, options) => caseReport(rejected, { vectors: 71 }, options);

// The answer of a judge that ran only the cases in `asked` (`--only`, issue 531): its report counts and names these, never says that
// all matched, and it ends with 1 if one of them was rejected and with 2 otherwise. An answer without a report stays as it is.
function onlyOf(answer, asked) {
  const lines = (answer.stdout ?? '').trimEnd().split('\n');
  let report;
  try {
    report = JSON.parse(lines.pop());
  } catch {
    return answer;
  }
  const { rejected, unfinished } = report;
  const totals = 'judged' in report ? { cases: asked.length, judged: asked.length, skipped: 0 } : { scenarios: asked.length };
  const footer = { ...report, ...totals, matched: asked.length - rejected.length - unfinished, all_matched: false, only: asked };
  return { ...answer, status: rejected.length && !unfinished ? 1 : 2, stdout: [...lines, JSON.stringify(footer)].join('\n') + '\n' };
}

// A spawn that answers each process, named by its tool, from a queue; one with nothing queued accepts the copy.
// The answer to `--only` becomes the one a judge gives then.
function fake(answers, onJudge = () => {}) {
  const calls = [];
  const spawn = (command, args, options) => {
    const first = path.basename(args[0]);
    const name = args[0] === '--test' ? 'unit' : first === 'dodona-kernel2.js' ? 'loads' : path.basename(first, '.py');
    calls.push(name);
    if (name !== 'unit' && name !== 'loads') onJudge(name, path.dirname(args.find((arg) => arg.endsWith('dodona-kernel2.js'))));
    const queue = answers[name];
    if (queue && queue.length) {
      const answer = queue.shift();
      if (answer instanceof Error) throw answer;
      return args.includes('--only') ? onlyOf(answer, JSON.parse(options.input)) : answer;
    }
    if (name === 'loads') return done(0, '{"canonical":"{}","sha256":"0"}');
    if (name === 'run_kit') return kit([]);
    if (name === 'run_input_cases') return input([]);
    if (name === 'run_key_vectors') return keys([]);
    if (name === 'run_attest_check') return attest([]);
    if (name === 'run_harness_check') return harness([]);
    if (name === 'run_provider_cases') return session([]);
    if (name === 'run_status_cases') return projectStatus([]);
    if (name === 'run_run_cases') return runReceipts([]);
    if (name === 'probe_native_executor_resume') return caseReport([], { cases: 2 });
    if (name === 'run_check_cases') return hostCheck([]);
    if (name === 'run_vectors') return canonical([]);
    if (name === 'run_path_vectors') return paths([]);
    return name === 'run_ledger_cases' ? ledger([]) : done(0);
  };
  return { spawn, calls };
}
const judge = (answers, replay = true) => plant.judgeCopy('copy', plant.JUDGES, { replay, spawn: fake(answers).spawn });
const unfinished = (name = 'run_kit', why = 'did not finish') => ({ outcome: 'unfinished', name, why });

test('a scenario rejection that repeats on a named case is credited with the cases that repeated', () => {
  assert.deepEqual(judge({ run_kit: [kit(['plan/a', 'plan/b']), kit(['plan/b', 'plan/c'])] }),
    { outcome: 'rejected', name: 'run_kit', mismatch: true, cases: ['plan/b'] });
});

test('a replay that rejects another case, accepts or does not finish is not credited', () => {
  for (const second of [kit(['plan/b']), kit([]), killed('SIGTERM')]) {
    assert.deepEqual(judge({ run_kit: [kit(['plan/a']), second] }), unfinished('run_kit', 'did not reject again on replay'));
  }
});

test('a replay runs only the cases that rejected the copy, where the judge can run them alone', () => {
  const asked = (judge, first) => {
    const calls = [];
    plant.judgeCopy('copy', plant.JUDGES.filter(({ name }) => name === judge), { replay: true, spawn: (command, args, options) => {
      calls.push({ words: args.slice(1, args.indexOf('--')), input: options.input });
      return first;
    } });
    assert.equal(calls.length, 2, judge);
    assert.ok(!calls[0].words.includes('--only') && calls[0].input === undefined, `${judge} ran a part of its cases at first`);
    return { more: calls[1].words.filter((word, at) => word !== calls[0].words[at - 1]), ...calls[1] };
  };
  for (const [judge, first] of [['run_kit', kit(['plan/b', 'plan/a'])], ['run_check_cases', hostCheck(['plan/b', 'plan/a'])],
    ['run_status_cases', projectStatus(['plan/b', 'plan/a'])], ['run_run_cases', runReceipts(['plan/b', 'plan/a'])]]) {
    const { more, input } = asked(judge, first);
    assert.deepEqual([more, JSON.parse(input)], [['--only'], ['plan/b', 'plan/a']], judge);
  }
  for (const [judge, first] of [['run_ledger_cases', ledger(['torn'])], ['run_provider_cases', session(['wrong-id'])],
    ['run_vectors', canonical(['a'])], ['native-executor-recovery', caseReport(['a'], { cases: 2 })]]) {
    const { words, input } = asked(judge, first);
    assert.ok(!words.includes('--only') && input === undefined, judge);
  }
});

test('a judge that was asked for some cases counts only with a report of exactly these', () => {
  const read = (fields, only, rejected = ['plan/a'], status = undefined) => plant.scenarioVerdict(
    caseReport(rejected, { scenarios: 1 }, { ...(status === undefined ? {} : { status }), fields: { matched: 1 - rejected.length, all_matched: false, ...fields } }), 'scenarios', only);
  assert.deepEqual(read({ only: ['plan/a'] }, ['plan/a']), { verdict: 'rejected', cases: ['plan/a'] });
  assert.deepEqual(read({ only: ['plan/a'] }, ['plan/a'], [], 2), { verdict: 'accepted' });
  assert.deepEqual(read({ only: ['plan/b', 'plan/a'], scenarios: 2, matched: 1 }, ['plan/a', 'plan/b']), { verdict: 'rejected', cases: ['plan/a'] });
  for (const only of [undefined, null, [], ['plan/b'], ['plan/a', 'plan/b'], 'plan/a', { 0: 'plan/a' }]) {
    assert.deepEqual(read({ only }, ['plan/a']), { verdict: 'unfinished' }, JSON.stringify(only));
  }
  // It judged fewer cases than it names, or it ended as if every case had matched.
  assert.deepEqual(read({ only: ['plan/a', 'plan/b'] }, ['plan/a', 'plan/b']), { verdict: 'unfinished' });
  assert.deepEqual(read({ only: ['plan/a'], all_matched: true }, ['plan/a'], [], 0), { verdict: 'unfinished' });
  assert.deepEqual(read({ only: ['plan/a'] }, ['plan/a'], [], 0), { verdict: 'unfinished' });
  // One that was to run every case and ran a part of them shows nothing about the rest.
  assert.deepEqual(read({}, null), { verdict: 'rejected', cases: ['plan/a'] });
  assert.deepEqual(read({ only: ['plan/a'] }, null), { verdict: 'unfinished' });
  assert.deepEqual(read({}, null, [], 2), { verdict: 'unfinished' });
  // A case that was asked for and skipped was not judged, whatever the other one said.
  const skips = (skipped, rejected, status) => plant.scenarioVerdict(
    caseReport(rejected, { cases: 2, judged: 2 - skipped, skipped }, { status, fields: { all_matched: false, only: ['a', 'b'] } }), 'judged', ['a', 'b']);
  assert.deepEqual(skips(0, [], 2), { verdict: 'accepted' });
  assert.deepEqual(skips(1, [], 2), { verdict: 'unfinished' });
  assert.deepEqual(skips(1, ['a'], 1), { verdict: 'unfinished' });
});

test('the scenario judge itself judges what the runner asks for alone, and never says that all is well', (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plant-test-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  fs.writeFileSync(path.join(dir, 'silent.js'), 'process.stdin.resume().on("end", () => console.log("{}"));\n');
  const python = process.env.DODONA_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
  const alone = (kernel, asked) => plant.scenarioVerdict(
    spawnSync(python, ['tools/run_kit.py', '--only', '--', process.execPath, kernel, 'scenario'],
      { cwd: path.resolve(__dirname, '..'), encoding: 'utf8', input: JSON.stringify(asked) }), 'scenarios', asked);
  const [name] = fs.readdirSync(path.join(__dirname, '..', 'conformance', 'kernel', 'plan')).filter((file) => file.endsWith('.json'));
  const asked = [`plan/${path.basename(name, '.json')}`];
  assert.deepEqual(alone(path.join(dir, 'silent.js'), asked), { verdict: 'rejected', cases: asked });
  assert.deepEqual(alone(path.join(__dirname, 'dodona-kernel2.js'), asked), { verdict: 'accepted' });
});

test('a scenario judge that did not finish, or whose report is malformed or incomplete, is not credited', () => {
  const cases = {
    launch_error: failed('ENOENT'),
    timeout: failed('ETIMEDOUT', 'SIGTERM'),
    overflow: failed('ENOBUFS'),
    signal: killed('SIGKILL'),
    not_json: done(1, 'MISMATCH plan/a\nnot a report\n'),
    no_output: done(1),
    counts_disagree: done(1, 'MISMATCH plan/a\n' + summary(3, 1, ['plan/a']) + '\n'),
    empty_case: done(1, 'MISMATCH \n' + summary(3, 2, ['']) + '\n'),
    no_scenarios: done(1, summary(0, 0, [])),
    kit_unfinished: done(2, 'UNFINISHED plan/a: kernel exited with 3\n' + summary(3, 2, [], 1) + '\n'),
    exit_without_rejection: done(1, summary(3, 3, []) + '\n'),
    stderr: done(1, kit(['plan/a']).stdout, 'Traceback (most recent call last):\n'),
    checks_key: done(1, 'MISMATCH plan/a\n' + JSON.stringify({ checks: 3, matched: 2, all_matched: false, unfinished: 0, rejected: ['plan/a'] }) + '\n'),
  };
  for (const [name, answer] of Object.entries(cases)) {
    assert.deepEqual(judge({ run_kit: [answer] }), unfinished(), name);
  }
});

test('a ledger rejection that repeats on a named check is credited with the checks that repeated', () => {
  const writer = 'writer 0 gave up at entry 3: the kernel answered {}\n';
  const both = ['torn', 'two kernels appending at once lose nothing'];
  const credited = (cases) => ({ outcome: 'rejected', name: 'run_ledger_cases', mismatch: true, cases });
  assert.deepEqual(judge({ run_ledger_cases: [ledger(['torn']), ledger(['torn'])] }), credited(['torn']));
  assert.deepEqual(judge({ run_ledger_cases: [ledger(both, { before: writer }), ledger(['torn'])] }), credited(['torn']));
  assert.deepEqual(judge({ run_ledger_cases: [ledger(both), ledger(both, { before: writer })] }), credited(both));
});

test('a run receipt defect needs the same named run rejection twice', () => {
  const name = 'a check with two runs takes two batches';
  assert.deepEqual(judge({ run_run_cases: [runReceipts([name]), runReceipts([name])] }),
    { outcome: 'rejected', name: 'run_run_cases', mismatch: true, cases: [name] });
  assert.deepEqual(judge({ run_run_cases: [runReceipts([name]), runReceipts(['a failed verdict is recorded'])] }),
    unfinished('run_run_cases', 'did not reject again on replay'));
});

test('a ledger replay that names another check, accepts or does not finish is not credited', () => {
  for (const second of [ledger(['swapped']), ledger([]), ledger(['torn'], { status: 2, unfinished: 1 }),
    done(1, 'MISMATCH torn: detail\n'), killed('SIGTERM')]) {
    assert.deepEqual(judge({ run_ledger_cases: [ledger(['torn']), second] }), unfinished('run_ledger_cases', 'did not reject again on replay'));
  }
});

test('a ledger report that is partial, malformed or contradictory is not credited', () => {
  const cases = {
    unfinished_after_a_mismatch: ledger(['torn'], { status: 2, unfinished: 1 }),
    unfinished_with_exit_1: ledger(['torn'], { unfinished: 1 }),
    no_footer: done(1, 'MISMATCH torn: detail\n'),
    passed_without_footer: done(0),
    scenario_key: ledger(['torn'], { key: 'scenarios' }),
    exit_1_all_matched: ledger(['torn'], { allMatched: true }),
    exit_0_with_rejection: ledger(['torn'], { status: 0 }),
    exit_1_nothing_rejected: ledger([], { status: 1 }),
    empty_name: ledger(['']),
    stderr: done(1, ledger(['torn']).stdout, 'writer did not finish: OSError\n'),
    signal: killed('SIGTERM'),
    launch_error: failed('ENOENT'),
  };
  for (const [name, answer] of Object.entries(cases)) {
    assert.deepEqual(judge({ run_ledger_cases: [answer] }), unfinished('run_ledger_cases'), name);
  }
});

test('a strict-input rejection that repeats on a named case is credited with that case', () => {
  assert.deepEqual(judge({ run_input_cases: [input([DUPLICATE_KEY]), input([DUPLICATE_KEY])] }),
    { outcome: 'rejected', name: 'run_input_cases', mismatch: true, cases: [DUPLICATE_KEY] });
});

test('a strict-input replay that names another case, accepts or does not finish is not credited', () => {
  for (const second of [input(['a byte that is not UTF-8 is refused']), input([]), input([], { status: 2, unfinished: 1 }),
    killed('SIGTERM')]) {
    assert.deepEqual(judge({ run_input_cases: [input([DUPLICATE_KEY]), second] }), unfinished('run_input_cases', 'did not reject again on replay'));
  }
});

test('a strict-input report that is unfinished, partial or of the old shape is not credited', () => {
  const cases = {
    // A kernel ended by a signal on the duplicate-key case: the judge exits 2 and names no rejection.
    signalled_kernel: input([], { status: 2, unfinished: 1 }),
    unfinished_after_a_mismatch: input([DUPLICATE_KEY], { status: 2, unfinished: 1 }),
    old_footer: done(1, `MISMATCH ${DUPLICATE_KEY} (exit 0)\n` + JSON.stringify({ cases: 6, matched: 5, all_matched: false }) + '\n'),
    exit_status_only: done(1),
    passed_without_footer: done(0),
    checks_key: input([DUPLICATE_KEY], { key: 'checks' }),
    signal: killed('SIGTERM'),
    launch_error: failed('ENOENT'),
  };
  for (const [name, answer] of Object.entries(cases)) {
    assert.deepEqual(judge({ run_input_cases: [answer] }), unfinished('run_input_cases'), name);
  }
});

test('a core-key rejection that repeats on a named vector is credited with the vectors that repeated', () => {
  assert.deepEqual(judge({ run_key_vectors: [keys(['unsorted closure', 'platform field']), keys(['platform field'])] }),
    { outcome: 'rejected', name: 'run_key_vectors', mismatch: true, cases: ['platform field'] });
});

test('a core-key replay that names another vector, accepts or does not finish is not credited', () => {
  for (const second of [keys(['platform field']), keys([]), keys([], { status: 2, unfinished: 1 }),
    done(1, 'MISMATCH unsorted closure: expected {}, got None\n'), killed('SIGTERM')]) {
    assert.deepEqual(judge({ run_key_vectors: [keys(['unsorted closure']), second] }),
      unfinished('run_key_vectors', 'did not reject again on replay'));
  }
});

test('a core-key report that is unfinished or of the old shape is not credited, even when it repeats', () => {
  // The old judge turned a timeout into exit 1 with this footer; two of them in a row were credited as a catch.
  const old = done(1, 'MISMATCH unsorted closure: expected {}, got None\n'
    + JSON.stringify({ vectors: 23, matched: 0, all_matched: false }) + '\n');
  const cases = {
    old_footer: old,
    every_vector_timed_out: keys([], { status: 2, unfinished: 23 }),
    unfinished_after_a_mismatch: keys(['unsorted closure'], { status: 2, unfinished: 1 }),
    exit_status_only: done(1, 'MISMATCH key\n'),
    cases_key: keys(['unsorted closure'], { key: 'cases' }),
    signal: killed('SIGTERM'),
    launch_error: failed('ENOENT'),
  };
  for (const [name, answer] of Object.entries(cases)) {
    assert.deepEqual(judge({ run_key_vectors: [answer, answer] }), unfinished('run_key_vectors'), name);
  }
});

test('an attest rejection that repeats on a named case is credited with the cases that repeated', () => {
  assert.deepEqual(judge({ run_attest_check: [attest([CHANGED, UNCOVERED]), attest([UNCOVERED])] }),
    { outcome: 'rejected', name: 'run_attest_check', mismatch: true, cases: [UNCOVERED] });
});

test('an attest replay that names another case, accepts or does not finish is not credited', () => {
  for (const second of [attest([UNCOVERED]), attest([]), attest([], { status: 2, unfinished: 7 }),
    done(1, `MISMATCH ${CHANGED}: kernel says None, None\n`), killed('SIGTERM')]) {
    assert.deepEqual(judge({ run_attest_check: [attest([CHANGED]), second] }),
      unfinished('run_attest_check', 'did not reject again on replay'));
  }
});

test('an attest report that is unfinished or of the old shape is not credited, even when it repeats', () => {
  // The old judge folded a kernel that could not start, timed out or was signalled into seven named kernel mismatches
  // and exit 1; a runner that reads the footer must not take that for a catch.
  const old = done(1, Array.from({ length: 7 }, (_, n) => `MISMATCH case ${n}: kernel says None, None\n`).join('')
    + JSON.stringify({ cases: 7, matched: 0, all_matched: false }) + '\n');
  const cases = {
    old_footer: old,
    usage: done(2),
    stderr: done(1, attest([CHANGED]).stdout, 'Traceback (most recent call last):\n'),
    kernel_did_not_finish: attest([], { status: 2, unfinished: 7 }),
    unfinished_after_a_mismatch: attest([CHANGED], { status: 2, unfinished: 1 }),
    exit_status_only: done(1, `MISMATCH ${CHANGED}\n`),
    passed_without_footer: done(0),
    vectors_key: attest([CHANGED], { key: 'vectors' }),
    signal: killed('SIGTERM'),
    launch_error: failed('ENOENT'),
  };
  for (const [name, answer] of Object.entries(cases)) {
    assert.deepEqual(judge({ run_attest_check: [answer, answer] }), unfinished('run_attest_check'), name);
  }
});

test('a harness rejection that repeats on a named case is credited with the cases that repeated', () => {
  assert.deepEqual(judge({ run_harness_check: [harness([NODS, NO_KNOWN]), harness([NODS])] }),
    { outcome: 'rejected', name: 'run_harness_check', mismatch: true, cases: [NODS] });
});

test('a harness replay that names another case, accepts or does not finish is not credited', () => {
  for (const second of [harness([NO_KNOWN]), harness([]), harness([], { status: 2, unfinished: 7 }),
    done(1, `MISMATCH ${NODS}: kernel says None, None\n`), killed('SIGTERM')]) {
    assert.deepEqual(judge({ run_harness_check: [harness([NODS]), second] }),
      unfinished('run_harness_check', 'did not reject again on replay'));
  }
});

test('a harness report that is unfinished or of the old shape is not credited, even when it repeats', () => {
  // The old judge folded a kernel that did not finish into seven mismatches, and a failed known-answer control into an
  // eighth, under a seven-case footer with exit 1.
  const old = done(1, Array.from({ length: 7 }, (_, n) => `MISMATCH case ${n}: kernel says None, None\n`).join('')
    + 'MISMATCH the known cases did not tell the real checker from the one that agrees with everything\n'
    + JSON.stringify({ cases: 7, matched: 0, all_matched: false }) + '\n');
  const cases = {
    old_footer: old,
    usage: done(2),
    stderr: done(1, harness([NODS]).stdout, 'Traceback (most recent call last):\n'),
    kernel_did_not_finish: harness([], { status: 2, unfinished: 7 }),
    control_did_not_hold: harness([], { status: 2, unfinished: 1 }),
    unfinished_after_a_mismatch: harness([NODS], { status: 2, unfinished: 1 }),
    exit_status_only: done(1, `MISMATCH ${NODS}\n`),
    passed_without_footer: done(0),
    vectors_key: harness([NODS], { key: 'vectors' }),
    signal: killed('SIGTERM'),
    launch_error: failed('ENOENT'),
  };
  for (const [name, answer] of Object.entries(cases)) {
    assert.deepEqual(judge({ run_harness_check: [answer, answer] }), unfinished('run_harness_check'), name);
  }
});

const statusCase = 'an empty ledger has a report';
const hostCheckCase = 'well-behaved (exited) [a05c3820fa457e37]';
for (const [tool, report, name, other] of [
  ['run_provider_cases', session, 'wrong-id', 'garbage'],
  ['run_status_cases', projectStatus, statusCase, 'two ledgers are read in order'],
  ['run_check_cases', hostCheck, hostCheckCase, 'well-behaved (timed-out) [d3f9eab0f80b830f]'],
  ['run_vectors', canonical, 'empty object', 'empty array'],
  ['run_path_vectors', paths, "accept 'a'", "accept 'README.md'"],
]) {
  test(`${tool} credits the exact case repeated on replay`, () => {
    assert.deepEqual(judge({ [tool]: [report([name, other]), report([name])] }),
      { outcome: 'rejected', name: tool, mismatch: true, cases: [name] });
  });

  test(`${tool} leaves incomplete or malformed tallies unfinished`, () => {
    const first = report([name]);
    for (const second of [report([name + ' ']), report([]), report([], { status: 2, unfinished: 1 }), done(1, 'MISMATCH\n')]) {
      assert.deepEqual(judge({ [tool]: [first, second] }), unfinished(tool, 'did not reject again on replay'));
    }
    const old = done(1, first.stdout.replace('"unfinished":0,', '').replace(`"rejected":[${JSON.stringify(name)}],`, ''));
    const duplicateField = done(1, first.stdout.replace('"unfinished":0', '"unfinished":1,"unfinished":0'));
    for (const bad of [old, duplicateField, report([name, name]), report([' ']), report([name], { status: 0 })]) {
      assert.deepEqual(judge({ [tool]: [bad, bad] }), unfinished(tool));
    }
  });
}

test('the status tally accounts for all selected cases including skips', () => {
  for (const fields of [{ cases: 251 }, { skipped: -1, cases: 242 }, { skipped: true }, { skipped: null }]) {
    const answer = projectStatus([statusCase], { fields });
    assert.deepEqual(judge({ run_status_cases: [answer, answer] }), unfinished('run_status_cases'));
  }
  const zero = caseReport([], { cases: 252, judged: 0, skipped: 252 });
  assert.deepEqual(judge({ run_status_cases: [zero] }), unfinished('run_status_cases'));
});

test('the host-check tally accounts for all selected cases including skips', () => {
  for (const fields of [{ cases: 131 }, { skipped: -1, cases: 128 }, { skipped: true }, { skipped: undefined }]) {
    const answer = hostCheck([hostCheckCase], { fields });
    assert.deepEqual(judge({ run_check_cases: [answer, answer] }), unfinished('run_check_cases'));
  }
  const zero = caseReport([], { cases: 134, judged: 0, skipped: 134 });
  assert.deepEqual(judge({ run_check_cases: [zero] }), unfinished('run_check_cases'));
});

// A stand-in keeps the fallback for judges without a typed report under test.
const standIn = { name: 'stand_in', tool: 'stand_in.py', args: [] };
const judgeStandIn = (answers) => plant.judgeCopy('copy', [standIn], { replay: true, spawn: fake({ stand_in: answers }).spawn });
test('an auxiliary rejection must repeat, and one without a mismatch is named as such', () => {
  assert.deepEqual(judgeStandIn([done(1, 'MISMATCH stand-in\n'), done(1, 'MISMATCH stand-in\n')]),
    { outcome: 'rejected', name: standIn.name, mismatch: true, cases: [] });
  assert.deepEqual(judgeStandIn([done(1, 'refused\n'), done(1, 'refused\n')]),
    { outcome: 'rejected', name: standIn.name, mismatch: false, cases: [] });
  assert.deepEqual(judgeStandIn([done(1, 'MISMATCH stand-in\n'), done(0)]),
    unfinished(standIn.name, 'did not reject again on replay'));
});

test('an auxiliary judge that could not run, was signalled or broke is not credited', () => {
  const cases = {
    usage: done(2),
    signal: killed('SIGTERM'),
    launch_error: failed('ENOENT'),
    traceback: done(1, 'MISMATCH stand-in\n', 'Traceback (most recent call last):\n'),
    disk_full: done(1, 'OSError: [Errno 28] No space left on device\n'),
  };
  for (const [name, answer] of Object.entries(cases)) {
    assert.deepEqual(judgeStandIn([answer]), unfinished(standIn.name), name);
  }
});

test('the unit tests are no judge of the kit, and a copy every judge accepts is clean', () => {
  assert.deepEqual(judge({ unit: [done(1)] }), { outcome: 'rejected', name: plant.UNIT_TESTS, mismatch: false, cases: [] });
  assert.deepEqual(judge({ unit: [killed('SIGTERM')] }), unfinished(plant.UNIT_TESTS));
  assert.deepEqual(judge({}), { outcome: 'clean' });
});

test('the unchanged copy is judged once, without a replay', () => {
  const f = fake({ run_kit: [kit(['plan/a'])] });
  assert.deepEqual(plant.judgeCopy('copy', plant.JUDGES, { replay: false, spawn: f.spawn }),
    { outcome: 'rejected', name: 'run_kit', mismatch: true, cases: ['plan/a'] });
  assert.deepEqual(f.calls, ['run_kit']);
});

// A spawn that answers as the judges do. `rejects(judge, planted, asked)` gives the cases that reject the copy, or null for a judge that is
// ended from outside; a judge that was asked for some cases alone reports only on those. `calls` holds every judge's run.
function judging(rejects) {
  const calls = [];
  const spawn = (command, args, options) => {
    if (args[0] === '--test') return done(0);
    const tool = path.basename(args[0]);
    if (tool === 'dodona-kernel2.js') return done(0, '{"canonical":"{}","sha256":"0"}');
    const { name, count } = plant.JUDGES.find((judge) => judge.tool === tool);
    const copy = path.dirname(args.find((arg) => arg.endsWith('dodona-kernel2.js')));
    const planted = fs.readFileSync(path.join(copy, 'rule.js'), 'utf8') !== 'a = 1; b = 2;';
    const asked = args.includes('--only') ? JSON.parse(options.input) : null;
    calls.push([name, planted, asked]);
    const all = rejects(name, planted, asked);
    if (all === null) return killed('SIGTERM');
    const rejected = all.filter((one) => asked === null || asked.includes(one));
    const total = asked === null ? 9 : asked.length;
    return done(rejected.length ? 1 : asked === null ? 0 : 2, JSON.stringify({
      ...(count === 'judged' ? { cases: total, judged: total, skipped: 0 } : { [count]: total }), matched: total - rejected.length, unfinished: 0,
      rejected, all_matched: asked === null && rejected.length === 0, ...(asked === null ? {} : { only: asked }),
    }) + '\n');
  };
  return { spawn, calls };
}

// The whole runner, on a made-up kernel with two defects in one file, in a temporary directory of the test's own.
// A sibling directory named like the runner's copies must survive every batch.
function batch(t, answers, options = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plant-test-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const source = path.join(dir, 'source');
  const tmp = path.join(dir, 'tmp');
  fs.mkdirSync(source, { recursive: true });
  fs.mkdirSync(path.join(tmp, 'kernel2-plant-other'), { recursive: true });
  fs.writeFileSync(path.join(source, 'rule.js'), options.sourceText ?? 'a = 1; b = 2;');
  const manifest = 'manifest' in options ? options.manifest : JSON.stringify({ defects: [
    { name: 'first', file: 'rule.js', find: 'a = 1', replace: 'a = 0' },
    { name: 'second', file: 'rule.js', find: 'b = 2', replace: 'b = 0' },
  ] });
  if (manifest !== null) fs.writeFileSync(path.join(source, 'defects.json'), manifest);
  const seen = [];
  const removed = [];
  const removedPaths = [];
  const pauses = [];
  const lines = [];
  let failures = options.removeFails === true ? Infinity : options.removeFails || 0;
  const { spawn, calls } = typeof answers === 'function' ? judging(answers) : fake(answers, (name, copy) => {
    if (name === 'run_kit') seen.push(fs.readFileSync(path.join(copy, 'rule.js'), 'utf8'));
  });
  // Records what the copy holds when it is removed, so a defect left planted would show, and which path was asked.
  const remove = (copy) => {
    removedPaths.push(copy);
    removed.push(fs.readFileSync(path.join(copy, 'rule.js'), 'utf8'));
    if (failures > 0) {
      failures -= 1;
      throw new Error('EBUSY: resource busy');
    }
    fs.rmSync(copy, { recursive: true, force: true });
  };
  const code = plant.main({ spawn, source, tmp, only: [], otherKernel: source, log: (line) => lines.push(line), remove,
    pause: (ms) => pauses.push(ms), ...options.main });
  return { code, seen, removed, removedPaths, pauses, calls, tmp, left: fs.readdirSync(tmp).sort(),
    report: JSON.parse(lines[lines.length - 1]), verdicts: lines.slice(0, -1) };
}

const bothCaught = () => ({ run_kit: [kit([]), kit(['plan/a']), kit(['plan/a']), kit(['plan/b']), kit(['plan/b'])] });

test('a batch credits rejections that repeat, restores each defect and removes only its own copy', (t) => {
  const run = batch(t, bothCaught());
  assert.equal(run.code, 0);
  assert.deepEqual([run.report.caught, run.report.unfinished, run.report.all_caught, run.report.cleaned_up], [2, 0, true, true]);
  assert.deepEqual(run.seen, ['a = 1; b = 2;', 'a = 0; b = 2;', 'a = 0; b = 2;', 'a = 1; b = 0;', 'a = 1; b = 0;']);
  assert.deepEqual(run.removed, ['a = 1; b = 2;']);
  assert.deepEqual(run.left, ['kernel2-plant-other']);
});

test('JavaScript shards contain disjoint manifest positions and claim only subset success', (t) => {
  const results = { run_kit: [kit([]), kit(['plan/a']), kit(['plan/a'])] };
  const first = batch(t, results, { main: { only: ['--shard', '0', '2'] } });
  const second = batch(t, { run_kit: [kit([]), kit(['plan/b']), kit(['plan/b'])] },
    { main: { only: ['--shard', '1', '2'] } });
  assert.deepEqual([first.code, second.code], [0, 0]);
  assert.deepEqual(first.seen, ['a = 1; b = 2;', 'a = 0; b = 2;', 'a = 0; b = 2;']);
  assert.deepEqual(second.seen, ['a = 1; b = 2;', 'a = 1; b = 0;', 'a = 1; b = 0;']);
  for (const [index, run] of [first, second].entries()) {
    assert.deepEqual([run.report.shard_index, run.report.shard_count, run.report.inventory_count,
      run.report.caught, run.report.shard_caught, run.report.all_caught], [index, 2, 2, 1, true, false]);
    assert.deepEqual(run.left, ['kernel2-plant-other']);
  }
});

test('the eight hosted JavaScript shards match the full named inventory exactly once', (t) => {
  const inventory = Array.from({ length: 19 }, (_, i) => ({
    name: `defect ${i}`, file: 'rule.js', find: 'a = 1', replace: `a = ${i + 2}`,
  }));
  const manifest = JSON.stringify({ defects: inventory });
  function judgeInventory(only) {
    const reject = kit(['plan/a']);
    const run = batch(t, { run_kit: [kit([]), ...inventory.flatMap(() => [reject, reject])] },
      { manifest, main: { only } });
    assert.equal(run.code, 0);
    return run.verdicts.filter((line) => line.startsWith('caught (')).map((line) => line.split(') ')[1].trim());
  }
  const serial = judgeInventory([]);
  assert.deepEqual(serial, inventory.map(({ name }) => name));
  for (let index = 0; index < 8; index++) {
    const selected = serial.filter((_, position) => position % 8 === index);
    assert.deepEqual(judgeInventory(['--shard', String(index), '8']), selected);
  }
});

test('the JavaScript shard writes exact witness names to a separate receipt', (t) => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-shard-receipt-'));
  t.after(() => fs.rmSync(temp, { recursive: true, force: true }));
  const receipt = path.join(temp, 'shard-0.log');
  const witness = 'plan/a, with a comma';
  const reject = kit([witness]);
  const run = batch(t, { run_kit: [kit([]), reject, reject] },
    { main: { only: ['--shard', '0', '2', '--witness-log', receipt] } });
  assert.equal(run.code, 0);
  const [record, footer] = fs.readFileSync(receipt, 'utf8').trimEnd().split('\n').map(JSON.parse);
  assert.deepEqual(record, { defect: 'first', witnesses: [`run_kit: ${witness}`] });
  assert.deepEqual(footer, run.report);
});

// Decision 0067: a judge that skips a case because a file is absent reports fewer cases and still passes.
test('a shard and a run of the unchanged kernel alone keep what every judge reported', (t) => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-judged-'));
  t.after(() => fs.rmSync(temp, { recursive: true, force: true }));
  const file = (name) => path.join(temp, name);
  const read = (name) => JSON.parse(fs.readFileSync(file(name), 'utf8'));
  const named = () => {
    const answer = kit([]);
    return { ...answer, stdout: `match    plan/b\nmatch    plan/a\n${answer.stdout}` };
  };
  const reject = kit(['plan/a']);
  const shard = batch(t, { run_kit: [named(), reject, reject] },
    { main: { only: ['--shard', '0', '2', '--judged', file('shard.json'), '--witness-log', file('shard-0.log')] } });
  const alone = batch(t, { run_kit: [named()] }, { main: { only: ['--unchanged-only', '--judged', file('alone.json')] } });
  assert.deepEqual([shard.code, alone.code], [0, 0]);
  assert.deepEqual(read('shard.json'), read('alone.json'));
  assert.deepEqual(Object.keys(read('alone.json')).sort(), plant.JUDGES.map(({ name }) => name).sort());
  assert.deepEqual(read('alone.json').run_kit, { cases: ['match    plan/a', 'match    plan/b'], report: JSON.parse(kit([]).stdout) });
  assert.deepEqual(alone.seen, ['a = 1; b = 2;'], 'a defect was planted');
  assert.deepEqual([alone.report.unchanged_passed, alone.report.all_caught], [true, false]);
  assert.ok(fs.existsSync(file('shard-0.log')));

  // A report that is there already is never replaced, and a kernel that is rejected leaves none.
  assert.equal(batch(t, {}, { main: { only: ['--unchanged-only', '--judged', file('alone.json')] } }).code, 2);
  const wrong = batch(t, { run_kit: [reject] }, { main: { only: ['--unchanged-only', '--judged', file('wrong.json')] } });
  assert.deepEqual([wrong.code, wrong.report.unchanged_passed, fs.existsSync(file('wrong.json'))], [1, false, false]);
});

test('an invalid JavaScript shard stops before a copy or baseline is started', (t) => {
  for (const only of [['--shard', '2', '2'], ['--shard', '0', '3'], ['--shard', '0', '1', 'rule.js'], ['--unchanged-only'],
    ['--unchanged-only', '--judged'], ['--judged', 'x.json'], ['--shard', '0', '2', '--judged'],
    ['--shard', '0', '2', '--judged', 'x.json', '--judged', 'y.json'], ['--unchanged-only', '--judged', 'x.json', '--shard', '0', '2']]) {
    const run = batch(t, {}, { main: { only } });
    assert.equal(run.code, 2);
    assert.deepEqual([run.report.finished, run.report.all_caught, run.calls], [false, false, []]);
  }
});

test('an unfinished replay prevents a JavaScript shard from succeeding', (t) => {
  const run = batch(t, { run_kit: [kit([]), kit(['plan/a']), killed('SIGTERM')] },
    { main: { only: ['--shard', '0', '2'] } });
  assert.equal(run.code, 2);
  assert.deepEqual([run.report.shard_caught, run.report.all_caught, run.report.unfinished], [false, false, 1]);
});

// A manifest of one defect, with what it names.
const naming = (fields) => JSON.stringify({ defects: [{ name: 'first', file: 'rule.js', find: 'a = 1', replace: 'a = 0', ...fields }] });

test('a repeated unrelated mismatch cannot substitute for the named witness', (t) => {
  for (const [rejected, expected] of [['plan/a', 0], ['plan/b', 1]]) {
    const run = batch(t, (judge, planted) => (planted && judge === 'run_kit' ? [rejected] : []), { manifest: naming({ witness: 'run_kit: plan/a' }) });
    assert.equal(run.code, expected);
    assert.equal(run.report.caught, Number(expected === 0));
    assert.equal(run.report.missed, Number(expected !== 0));
    assert.equal(run.report.all_caught, expected === 0);
  }
});

test('a shared plant must reject at every witness on both runs', (t) => {
  const manifest = naming({ witness: 'run_kit: plan/a', model_witnesses: { 'model/mutant_secondary': 'run_kit: plan/b' } });
  for (const [second, expected] of [[['plan/a', 'plan/b'], 0], [['plan/a'], 1]]) {
    let runs = 0;
    const run = batch(t, (judge, planted) => {
      if (!planted || judge !== 'run_kit') return [];
      runs += 1;
      return runs === 1 ? ['plan/a', 'plan/b'] : second;
    }, { manifest });
    assert.equal(run.code, expected);
    assert.deepEqual([run.report.defects, run.report.caught], [1, Number(expected === 0)]);
  }
});

test('a defect is judged by the cases it names alone, with the same question about the planted, the unchanged and the planted copy', (t) => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-shard-receipt-'));
  t.after(() => fs.rmSync(temp, { recursive: true, force: true }));
  const receipt = path.join(temp, 'shard-0.log');
  const manifest = naming({ witness: 'run_status_cases: b', model_witnesses: { 'model/mutant_x': 'run_ledger_cases: torn' } });
  const run = batch(t, (judge, planted) => (planted ? ['a', 'b', 'torn'] : []), { manifest, main: { only: ['--shard', '0', '1', '--witness-log', receipt] } });
  assert.equal(run.code, 0);
  const whole = plant.JUDGES.map(({ name }) => [name, false, null]);
  // The ledger judge can only run all its cases.
  const three = (judge, asked) => [true, false, true].map((planted) => [judge, planted, asked]);
  assert.deepEqual(run.calls, [...whole, ...three('run_ledger_cases', null), ...three('run_status_cases', ['b'])]);
  // The receipt names these cases and not the others that would have rejected the copy.
  const [record] = fs.readFileSync(receipt, 'utf8').split('\n').map((line) => line && JSON.parse(line));
  assert.deepEqual(record, { defect: 'first', witnesses: ['run_ledger_cases: torn', 'run_status_cases: b'] });
});

test('a defect that one of its named cases accepts is missed, and the whole kit is asked only to say what rejects it', (t) => {
  const manifest = naming({ witness: 'run_status_cases: b', model_witnesses: { 'model/mutant_x': 'run_ledger_cases: torn' } });
  for (const [table, verdict] of [
    [{ run_status_cases: ['b'], run_kit: ['plan/a'] }, /^MISSED \(the named witnesses did not reject on both runs: run_ledger_cases: torn; rejected by run_kit: plan\/a\) first$/],
    [{ run_ledger_cases: ['torn', 'other'] }, /^MISSED \(the named witnesses did not reject on both runs: run_status_cases: b; rejected by run_ledger_cases: torn, other\) first$/],
    [{}, /^MISSED +first$/],
  ]) {
    const run = batch(t, (judge, planted) => (planted && table[judge]) || [], { manifest });
    assert.deepEqual([run.code, run.report.caught, run.report.missed, run.report.all_caught], [1, 0, 1, false]);
    assert.match(run.verdicts[0], verdict);
    assert.deepEqual(run.left, ['kernel2-plant-other']);
  }
  // A case of a judge that this runner does not have never rejects anything.
  const unknown = batch(t, (judge, planted) => (planted ? ['b'] : []), { manifest: naming({ witness: 'no_such_judge: b' }) });
  assert.deepEqual([unknown.code, unknown.report.caught, unknown.report.missed], [1, 0, 1]);
});

test('a judge that rejects whatever it is asked for alone catches nothing', (t) => {
  for (const witness of ['run_check_cases: b', 'run_ledger_cases: b']) {
    let started = false;
    const run = batch(t, (judge, planted, asked) => {
      started ||= planted;
      return (asked || started) && witness.startsWith(judge) ? ['b'] : [];
    }, { manifest: naming({ witness }) });
    assert.deepEqual([run.code, run.report.caught, run.report.unfinished, run.report.all_caught], [2, 0, 1, false]);
    assert.equal(run.verdicts[0], `UNFINISHED (${witness.split(':')[0]} rejects the unchanged copy too) first`);
  }
});

test('a machine that goes wrong on the way catches nothing more', (t) => {
  const two = JSON.stringify({ defects: [
    { name: 'first', file: 'rule.js', find: 'a = 1', replace: 'a = 0', witness: 'run_kit: plan/a' },
    { name: 'second', file: 'rule.js', find: 'b = 2', replace: 'b = 0', witness: 'run_check_cases: b' },
  ] });
  for (const [unchanged, why] of [[['b'], 'rejects the unchanged copy too'], [null, 'did not finish']]) {
    const run = batch(t, (judge, planted, asked) => {
      if (planted) return ['plan/a', 'b'];
      return asked?.includes('b') ? unchanged : [];
    }, { manifest: two });
    assert.deepEqual([run.code, run.report.caught, run.report.unfinished], [2, 1, 1]);
    assert.deepEqual(run.verdicts.slice(0, 2), ['caught (run_kit: plan/a)   first', `UNFINISHED (run_check_cases ${why}) second`]);
  }
});

test('a named case that rejects once and not again, or that a judge does not finish, shows nothing', (t) => {
  const manifest = naming({ witness: 'run_run_cases: b' });
  for (const [second, why] of [[[], 'did not reject again on replay'], [null, 'did not finish']]) {
    let runs = 0;
    const run = batch(t, (judge, planted) => {
      if (!planted) return [];
      runs += 1;
      return runs === 1 ? ['b'] : second;
    }, { manifest });
    assert.deepEqual([run.code, run.report.caught, run.report.missed, run.report.unfinished], [2, 0, 0, 1]);
    assert.equal(run.verdicts[0], `UNFINISHED (run_run_cases ${why}) first`);
  }
});

test('a defect whose replay rejects another case is unfinished, not caught', (t) => {
  const run = batch(t, { run_kit: [kit([]), kit(['plan/a']), kit(['plan/a']), kit(['plan/a']), kit(['plan/b'])] });
  assert.equal(run.code, 2);
  assert.deepEqual([run.report.caught, run.report.unfinished, run.report.all_caught], [1, 1, false]);
  assert.match(run.verdicts[1], /^UNFINISHED/);
  assert.deepEqual(run.left, ['kernel2-plant-other']);
});

test('a defect only the unit tests reject is still missed by the kit', (t) => {
  const run = batch(t, { run_kit: [kit([]), kit(['plan/a']), kit(['plan/a'])], unit: [done(0), done(1)] });
  assert.equal(run.code, 1);
  assert.deepEqual([run.report.caught, run.report.missed, run.report.unfinished], [1, 1, 0]);
  assert.match(run.verdicts[1], /^MISSED by the kit/);
});

test('a copy whose load check cannot run is unfinished, and one that does not load is broken', (t) => {
  const run = batch(t, { loads: [killed('SIGTERM'), done(1)] });
  assert.equal(run.code, 2);
  assert.deepEqual([run.report.caught, run.report.unfinished, run.report.broken], [0, 1, 1]);
  assert.match(run.verdicts[0], /^UNFINISHED/);
  assert.match(run.verdicts[1], /^BROKEN/);
  assert.deepEqual(run.removed, ['a = 1; b = 2;']);
});

test('a judge that throws restores the defect and removes the copy', (t) => {
  const run = batch(t, { run_kit: [kit([]), new Error('the judge broke')] });
  assert.equal(run.code, 2);
  assert.deepEqual([run.report.all_caught, run.report.finished], [false, false]);
  assert.deepEqual(run.removed, ['a = 1; b = 2;']);
  assert.deepEqual(run.left, ['kernel2-plant-other']);
});

test('a copy that cannot be removed is tried a bounded number of times and leaves the batch unfinished', (t) => {
  const run = batch(t, bothCaught(), { removeFails: true });
  assert.equal(run.code, 2);
  assert.deepEqual([run.report.caught, run.report.all_caught, run.report.cleaned_up], [2, false, false]);
  assert.equal(run.removedPaths.length, plant.REMOVE_ATTEMPTS);
  assert.equal(run.pauses.length, plant.REMOVE_ATTEMPTS - 1);
  assert.match(run.verdicts[run.verdicts.length - 1], /^UNFINISHED: the temporary copy .* could not be removed/);
});

test('a removal that fails once is tried again, on the exact copy the run made and nothing else', (t) => {
  const run = batch(t, bothCaught(), { removeFails: 1 });
  assert.equal(run.code, 0);
  assert.deepEqual([run.report.all_caught, run.report.cleaned_up], [true, true]);
  assert.equal(run.removedPaths.length, 2);
  assert.equal(run.removedPaths[0], run.removedPaths[1]);
  assert.equal(path.dirname(run.removedPaths[0]), run.tmp);
  assert.match(path.basename(run.removedPaths[0]), /^kernel2-plant-/);
  assert.notEqual(path.basename(run.removedPaths[0]), 'kernel2-plant-other');
  assert.deepEqual(run.left, ['kernel2-plant-other']);
});

test('a unit-test run that did not finish is unfinished, not missed', (t) => {
  // The first defect is caught by the scenario judge; every judge accepts the second and its unit tests are killed.
  for (const unit of [killed('SIGTERM'), failed('ETIMEDOUT', 'SIGTERM'), failed('ENOENT')]) {
    const run = batch(t, { run_kit: [kit([]), kit(['plan/a']), kit(['plan/a'])], unit: [done(0), unit] });
    assert.equal(run.code, 2);
    assert.deepEqual([run.report.caught, run.report.missed, run.report.unfinished], [1, 0, 1]);
    assert.match(run.verdicts[1], /^UNFINISHED \(node --test did not finish\)/);
  }
});

test('a provisional auxiliary rejection cannot finish a batch successfully', (t) => {
  const wrong = () => done(1, 'MISMATCH stand-in\n');
  plant.JUDGES.push(standIn);
  try {
    const run = batch(t, { run_kit: [kit([]), kit([]), kit(['plan/b']), kit(['plan/b'])], stand_in: [done(0), wrong(), wrong()] });
    assert.equal(run.code, 2);
    assert.deepEqual([run.report.caught, run.report.caught_provisionally, run.report.all_caught], [1, 1, false]);
    assert.match(run.verdicts[0], /^caught provisionally \(stand_in, no case named\)/);
    assert.match(run.verdicts[1], /^caught \(run_kit: plan\/b\)/);
  } finally {
    plant.JUDGES.pop();
  }
});

test('an attest catch on a repeated named case is caught, not provisionally', (t) => {
  const run = batch(t, { run_kit: [kit([]), kit([]), kit(['plan/b']), kit(['plan/b'])],
    run_attest_check: [attest([]), attest([CHANGED]), attest([CHANGED])] });
  assert.equal(run.code, 0);
  assert.deepEqual([run.report.caught, run.report.caught_provisionally, run.report.all_caught], [2, 0, true]);
  assert.match(run.verdicts[0], /^caught \(run_attest_check: changed after signing\)/);
  assert.match(run.verdicts[1], /^caught \(run_kit: plan\/b\)/);
});

test('a ledger catch on a repeated named check is caught, not provisionally', (t) => {
  const run = batch(t, { run_kit: [kit([]), kit([]), kit(['plan/b']), kit(['plan/b'])],
    run_ledger_cases: [ledger([]), ledger(['torn']), ledger(['torn'])] });
  assert.equal(run.code, 0);
  assert.deepEqual([run.report.caught, run.report.caught_provisionally, run.report.all_caught], [2, 0, true]);
  assert.match(run.verdicts[0], /^caught \(run_ledger_cases: torn\)/);
  assert.match(run.verdicts[1], /^caught \(run_kit: plan\/b\)/);
});

test('a strict-input catch on a repeated named case is caught, not provisionally', (t) => {
  const run = batch(t, { run_kit: [kit([]), kit([]), kit(['plan/b']), kit(['plan/b'])],
    run_input_cases: [input([]), input([DUPLICATE_KEY]), input([DUPLICATE_KEY])] });
  assert.equal(run.code, 0);
  assert.deepEqual([run.report.caught, run.report.caught_provisionally, run.report.all_caught], [2, 0, true]);
  assert.match(run.verdicts[0], /^caught \(run_input_cases: a key repeated in one object is refused\)/);
  assert.match(run.verdicts[1], /^caught \(run_kit: plan\/b\)/);
});

test('a defect list that is missing, corrupt or malformed leaves the run unfinished with nothing copied or judged', (t) => {
  const lists = {
    missing: null,
    not_json: '{"defects": [',
    no_list: JSON.stringify({ defects: {} }),
    not_an_object: 'null',
    entry_not_strings: JSON.stringify({ defects: [{ name: 'x', file: 'rule.js', find: 1, replace: '' }] }),
    entry_outside_the_copy: JSON.stringify({ defects: [{ name: 'x', file: '../rule.js', find: 'a', replace: 'b' }] }),
    entry_absolute: JSON.stringify({ defects: [{ name: 'x', file: path.resolve('rule.js'), find: 'a', replace: 'b' }] }),
    unit_entry_without_witness: JSON.stringify({ defects: [], unit_defects: [{ name: 'x', file: 'rule.js', find: 'a', replace: 'b' }] }),
  };
  for (const [name, manifest] of Object.entries(lists)) {
    const run = batch(t, {}, { manifest });
    assert.equal(run.code, 2, name);
    assert.deepEqual([run.report.finished, run.report.all_caught, run.report.cleaned_up], [false, false, true], name);
    assert.deepEqual([run.calls, run.removedPaths, run.left], [[], [], ['kernel2-plant-other']], name);
    assert.match(run.verdicts[0], /^UNFINISHED: the defect list could not be read/, name);
  }
});

test('a copy that fails part of the way is removed and nothing is planted', (t) => {
  const run = batch(t, {}, { main: { copyTree: (from, to) => {
    fs.writeFileSync(path.join(to, 'rule.js'), 'partial');
    throw new Error('ENOSPC: no space left on device');
  } } });
  assert.equal(run.code, 2);
  assert.deepEqual(run.seen, []);
  assert.deepEqual([run.report.all_caught, run.report.finished, run.report.cleaned_up], [false, false, true]);
  assert.deepEqual(run.removed, ['partial']);
  assert.deepEqual(run.left, ['kernel2-plant-other']);
});

test('an unchanged copy that cannot be judged is unfinished, and one that is rejected fails', (t) => {
  const notJudged = batch(t, { run_kit: [killed('SIGTERM')] });
  assert.deepEqual([notJudged.code, notJudged.report.caught, notJudged.report.finished], [2, 0, false]);
  assert.deepEqual(notJudged.left, ['kernel2-plant-other']);
  const rejected = batch(t, { run_kit: [kit(['plan/a'])] });
  assert.deepEqual([rejected.code, rejected.report.caught, rejected.report.finished], [1, 0, true]);
  assert.deepEqual(rejected.left, ['kernel2-plant-other']);
});

// A unit-witnessed defect (issue 253): counted apart from the kit, caught only when its
// named test passed on the unchanged copy and rejects the planted copy on both runs.
const unitManifest = JSON.stringify({
  defects: [{ name: 'first', file: 'rule.js', find: 'a = 1', replace: 'a = 0' }],
  unit_defects: [{ name: 'unit one', file: 'rule.js', find: 'b = 2', replace: 'b = 0',
    unit_witness: 'test.js: the named witness' }],
});
const tap = (passed) => done(passed ? 0 : 1,
  `${passed ? 'ok' : 'not ok'} 1 - the named witness\n# pass ${passed ? 1 : 0}\n# fail ${passed ? 0 : 1}\n`);
const unitBatch = (t, unit, options = {}) => batch(t,
  { run_kit: [kit([]), kit(['plan/a']), kit(['plan/a'])], unit }, { manifest: unitManifest, ...options });

test('a defect of either list goes in only where its text stands exactly once', (t) => {
  // At the first of two places the judges would see another fault than the one the name says.
  for (const [find, once] of [['b = 2', true], [' = ', false], ['c = 3', false]]) {
    const defect = { name: 'one place', file: 'rule.js', find, replace: 'b = 0' };
    const kept = batch(t, { run_kit: [kit([]), kit(['plan/a']), kit(['plan/a'])] }, { manifest: JSON.stringify({ defects: [defect] }) });
    assert.deepEqual([kept.code, kept.report.caught, kept.report.stale, kept.seen.length], once ? [0, 1, 0, 3] : [1, 0, 1, 1], find);
    const unit = batch(t, { run_kit: [kit([])], unit: [done(0), tap(true), tap(false), tap(false)] },
      { manifest: JSON.stringify({ defects: [], unit_defects: [{ ...defect, unit_witness: 'test.js: the named witness' }] }) });
    assert.deepEqual([unit.code, unit.report.unit_caught, unit.report.unit_stale], once ? [0, 1, 0] : [1, 0, 1], find);
  }
});

test('one place accepts a literal replacement, including an empty one', () => {
  const source = 'x aa y';
  assert.equal(plant.plantedText(source, { find: 'aa', replace: '$&' }), 'x $& y');
  assert.equal(plant.plantedText(source, { find: 'aa', replace: '' }), 'x  y');
});

test('overlapping matches leave both lists stale and the source unchanged', (t) => {
  const defect = { name: 'kit overlap', file: 'rule.js', find: 'aa', replace: 'b' };
  const manifest = JSON.stringify({ defects: [defect],
    unit_defects: [{ ...defect, name: 'unit overlap', unit_witness: 'test.js: the named witness' }] });
  const run = batch(t, { run_kit: [kit([]), kit(['plan/a']), kit(['plan/a'])], unit: [done(0), tap(true), tap(false), tap(false)] },
    { sourceText: 'aaa', manifest });
  assert.deepEqual([run.code, run.report.stale, run.report.unit_stale, run.report.caught, run.report.unit_caught], [1, 1, 1, 0, 0]);
  assert.deepEqual(run.seen, ['aaa']);
  assert.deepEqual(run.removed, ['aaa']);
});

test('a unit defect is caught by its named test and counted apart from the kit', (t) => {
  const run = unitBatch(t, [done(0), tap(true), tap(false), tap(false)]);
  assert.equal(run.code, 0);
  assert.deepEqual([run.report.caught, run.report.unit_defects, run.report.unit_caught, run.report.all_caught],
    [1, 1, 1, true]);
  assert.match(run.verdicts[1], /^caught by unit test \(test\.js: the named witness\)/);
});

test('a unit defect its named test accepts is missed by that test, not caught by the kit', (t) => {
  const run = unitBatch(t, [done(0), tap(true), tap(true)]);
  assert.equal(run.code, 1);
  assert.deepEqual([run.report.caught, run.report.unit_caught, run.report.unit_missed], [1, 0, 1]);
  assert.match(run.verdicts[1], /^MISSED by unit test/);
});

test('a unit rejection that does not repeat, and a witness that fails unchanged, show nothing', (t) => {
  const unsteady = unitBatch(t, [done(0), tap(true), tap(false), tap(true)]);
  assert.equal(unsteady.code, 2);
  assert.deepEqual([unsteady.report.unit_caught, unsteady.report.unit_unfinished], [0, 1]);
  assert.match(unsteady.verdicts[1], /^UNFINISHED \(unit test/);
  const baseline = unitBatch(t, [done(0), tap(false)]);
  assert.equal(baseline.code, 1);
  assert.deepEqual([baseline.report.caught, baseline.report.unit_caught], [0, 0]);
  assert.match(baseline.verdicts[0], /rejected by its unit test/);
});

test('a shard receipt names the unit catch beside the kit catch', (t) => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-shard-receipt-'));
  t.after(() => fs.rmSync(temp, { recursive: true, force: true }));
  const receipt = path.join(temp, 'shard-0.log');
  const run = unitBatch(t, [done(0), tap(true), tap(false), tap(false)],
    { main: { only: ['--shard', '0', '1', '--witness-log', receipt] } });
  assert.equal(run.code, 0);
  const records = fs.readFileSync(receipt, 'utf8').trimEnd().split('\n').map(JSON.parse);
  assert.deepEqual(records.slice(0, 2), [
    { defect: 'first', witnesses: ['run_kit: plan/a'] },
    { defect: 'unit one', witnesses: ['unit: test.js: the named witness'] },
  ]);
  assert.deepEqual(records[2], run.report);
});

const passingBatch = {
  defects: 1, caught: 1, finished: true, cleaned_up: true, all_caught: false,
  unit_defects: 1, unit_caught: 1, unit_missed: 0, unit_stale: 0, unit_broken: 0, unit_unfinished: 0,
  shard_index: 0, shard_count: 1, inventory_count: 1, unit_inventory_count: 1, shard_caught: true,
};

async function supervisedBatch(t, childSource, options = {}) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-supervisor-test-'));
  t.after(() => fs.rmSync(tmp, { recursive: true, force: true }));
  const marker = path.join(tmp, 'unrelated');
  fs.writeFileSync(marker, 'preserve this');
  const worker = path.join(tmp, 'worker.cjs');
  fs.writeFileSync(worker, `
    const fs = require('node:fs');
    const path = require('node:path');
    const work = process.argv[2];
    process.once('message', (command) => {
      const owned = path.dirname(work);
      const marker = JSON.parse(fs.readFileSync(path.join(owned, 'batch-owner.json'), 'utf8'));
      if (command !== 'start' || marker.worker !== process.pid || marker.batch !== path.basename(owned)) {
        throw new Error('worker was released before ownership was recorded');
      }
      const copy = path.join(work, 'copy');
      fs.mkdirSync(copy);
      fs.writeFileSync(path.join(copy, 'planted'), 'partial batch');
      ${childSource}
    });
  `);
  const output = [];
  const status = await plant.supervise({
    tmp, only: ['--shard', '0', '1'],
    startWorker: (owned, only) => {
      assert.deepEqual(only, ['--shard', '0', '1']);
      return fork(worker, [owned], { execArgv: [], stdio: ['ignore', 'ignore', 'inherit', 'ipc'] });
    },
    log: (line) => output.push(line),
    pause: () => {},
    ...options,
  });
  assert.equal(fs.readFileSync(marker, 'utf8'), 'preserve this');
  return { output, status, remaining: fs.readdirSync(tmp).sort() };
}

test('an abandoned admission channel never starts the worker', { timeout: 5000 }, async (t) => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'dodona-admission-test-'));
  t.after(() => fs.rmSync(tmp, { recursive: true, force: true }));
  const worker = fork(path.join(__dirname, 'plant.js'), ['--dodona-plant-worker', tmp],
    { execArgv: [], stdio: ['ignore', 'ignore', 'inherit', 'ipc'] });
  const stopped = new Promise((resolve, reject) => {
    worker.once('exit', resolve);
    worker.once('error', reject);
  });
  worker.disconnect();
  assert.equal(await stopped, 2);
  assert.deepEqual(fs.readdirSync(tmp), []);
});

test('the supervisor removes a crashed worker copy and publishes no success', async (t) => {
  const result = await supervisedBatch(t, 'process.exit(71);');
  assert.equal(result.status, 2);
  assert.deepEqual(result.remaining, ['unrelated', 'worker.cjs']);
  assert.deepEqual(result.output.map((line) => line.split(':')[0]), ['UNFINISHED']);
});

test('the supervisor publishes the completed receipt after its copy is removed', async (t) => {
  const result = await supervisedBatch(t, `
    process.send({ status: 0, summary: ${JSON.stringify(passingBatch)} }, () => process.disconnect());
  `);
  assert.equal(result.status, 0);
  assert.deepEqual(result.remaining, ['unrelated', 'worker.cjs']);
  assert.deepEqual(result.output.map(JSON.parse), [passingBatch]);
});

test('the supervisor withholds a receipt whose exit contradicts it', async (t) => {
  const result = await supervisedBatch(t, `
    process.exitCode = 1;
    process.send({ status: 0, summary: ${JSON.stringify(passingBatch)} }, () => process.disconnect());
  `);
  assert.equal(result.status, 2);
  assert.deepEqual(result.remaining, ['unrelated', 'worker.cjs']);
  assert.deepEqual(result.output.map((line) => line.split(':')[0]), ['UNFINISHED']);
});

test('the supervisor refuses a success receipt from a different shard', async (t) => {
  const wrong = { ...passingBatch, shard_index: 1 };
  const result = await supervisedBatch(t, `
    process.send({ status: 0, summary: ${JSON.stringify(wrong)} }, () => process.disconnect());
  `);
  assert.equal(result.status, 2);
  assert.deepEqual(result.remaining, ['unrelated', 'worker.cjs']);
  assert.deepEqual(result.output.map((line) => line.split(':')[0]), ['UNFINISHED']);
});

test('the supervisor preserves a completed miss and its exit status', async (t) => {
  const missing = { ...passingBatch, caught: 0, shard_caught: false };
  const result = await supervisedBatch(t, `
    process.exitCode = 1;
    process.send({ status: 1, summary: ${JSON.stringify(missing)} }, () => process.disconnect());
  `);
  assert.equal(result.status, 1);
  assert.deepEqual(result.remaining, ['unrelated', 'worker.cjs']);
  assert.deepEqual(result.output.map(JSON.parse), [missing]);
});

test('the supervisor withholds a successful receipt when cleanup fails', async (t) => {
  let attempts = 0;
  const result = await supervisedBatch(t, `
    process.send({ status: 0, summary: ${JSON.stringify(passingBatch)} }, () => process.disconnect());
  `, { remove: () => { attempts += 1; throw new Error('injected cleanup failure'); } });
  assert.equal(result.status, 2);
  assert.equal(attempts, plant.REMOVE_ATTEMPTS);
  assert.equal(result.remaining.length, 3);
  assert.deepEqual(result.output.map((line) => line.split(':')[0]), ['UNFINISHED']);
});
