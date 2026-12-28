'use strict';
// Checks that the judges can fail. Copies kernel2/ to a temporary directory and puts
// the unchanged copy to ALL the judges. Then it plants each defect from defects.json in
// the copy, one at a time, and judges it by the cases that the defect names
// (issue 531). The manifest's `unit_defects` are a second class
// (issue 253): no kit case can judge them, so each names a unit test as its
// witness, that test alone is run on the planted copy, and its catches are
// counted separately (`unit_caught`), never inside the kit's `caught`, so
// that what the kit catches keeps its meaning.
//
//     node kernel2/plant.js [FILE...]
//     node kernel2/plant.js --shard INDEX COUNT [--witness-log FILE] [--judged FILE]
//     node kernel2/plant.js --unchanged-only --judged FILE
//
// --judged keeps, in a new file, what every judge reported for the unchanged copy: its closing report and the lines
// that name its cases. A judge that skips a case because a file is absent still passes, with fewer cases, so two such
// files are compared (decision 0067). --unchanged-only stops there and plants nothing.
//
// With FILE names (such as project-status.js), only the defects planted in those files
// are tried; the unchanged copy is still put to every judge first. A shard uses
// zero-based manifest positions and reports only whether its own subset was caught.
//
// Per defect it prints
//   caught      each case that the defect names rejected the defective copy, accepted it with the
//               defect taken out, and rejected it again with the defect back in. Their judge gets the
//               same question each time and ends with a complete report; those cases are printed.
//               Without the second answer a judge that rejects whatever it is asked for alone would
//               catch every defect. A defect that names no case goes to one judge after the other, and
//               the first that rejects it, twice and on a case it named both times, has caught it,
//   caught provisionally
//               another auxiliary judge exited 1 both times. These judges name no case the runner
//               can compare, so the catch is not shown to be on the same case and stays
//               provisional for issue 41. It is counted separately in `caught_provisionally`.
//               A provisional rejection with no mismatch is also counted in
//               `caught_without_mismatch`,
//   UNFINISHED  a judge or the unit tests did not finish (could not start, were signalled or ran
//               out of time, printed no complete report, broke, or exited other than 0 or 1), or
//               a rejection did not repeat on the same case: nothing was shown either way (issue 41),
//   MISSED      a case that the defect names accepted it, and the line says what else rejects it; or the
//               defect names none, and every judge accepted it or only the unit tests (node --test) did not,
//   STALE       the text to replace was not found exactly once (nothing planted),
//   BROKEN      the defective copy does not even load, so nothing was learned.
// A unit defect prints `caught by unit test` when its named test, which passed on the
// unchanged copy, rejects the planted copy on both runs; MISSED by unit test, STALE,
// BROKEN and UNFINISHED mean the same as above, for that test.
// Then a JSON summary. Exit status 0 only if every defect of both classes was caught; 2 if anything did not
// finish, the defect list could not be read, or the copy could not be made or removed; 1 otherwise.
//
// The CLI supervisor creates the run's temporary directory. The worker's copy is under that
// directory. A surviving supervisor removes it even if the worker crashes. It publishes the
// worker's summary after cleanup. After a hard stop, tools/recover_plant_batches.py reclaims owned work.

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { fork, spawnSync } = require('node:child_process');
const { isDeepStrictEqual } = require('node:util');
const strictJson = require('./strict-json');

const root = path.resolve(__dirname, '..');

const UNIT_TESTS = 'node --test';

// The judges are Python programs. Windows installs Python as `python`, not `python3`.
const PYTHON = process.env.DODONA_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');

// The status judge recomputes each report with another kernel's `scenario` command, so
// that this kernel does not certify its own report: the first kernel's, built where its
// own build puts it, or the program DODONA_OTHER_KERNEL names.
const OTHER_KERNEL = process.env.DODONA_OTHER_KERNEL
  || path.join(root, 'kernel', 'target', 'release', process.platform === 'win32' ? 'dodona-kernel.exe' : 'dodona-kernel');
// How many status cases are judged at once.
const STATUS_JOBS = process.env.DODONA_STATUS_JOBS || '3';

// Each judge: a name, the tool, the tool's own arguments before `--`, and the
// arguments after `node <kernel>`. Reporting judges end with a structured footer. `count` names the total
// used for that judge. Host-check and status count their skips separately. A judge that `chooses` can run
// only the cases it is given (`--only`, issue 531). These four have most of the cases.
const JUDGES = [
  { name: 'run_kit', tool: 'run_kit.py', args: ['scenario'], count: 'scenarios', chooses: true },
  { name: 'run_ledger_cases', tool: 'run_ledger_cases.py', args: [], count: 'checks' },
  { name: 'run_key_vectors', tool: 'run_key_vectors.py', args: ['key'], count: 'vectors' },
  { name: 'run_attest_check', tool: 'run_attest_check.py', args: ['scenario'], count: 'cases' },
  { name: 'run_input_cases', tool: 'run_input_cases.py', args: [], count: 'cases' },
  { name: 'run_harness_check', tool: 'run_harness_check.py', args: ['scenario'], count: 'cases' },
  { name: 'run_vectors', tool: 'run_vectors.py', args: ['canonical'], count: 'vectors' },
  { name: 'run_path_vectors', tool: 'run_path_vectors.py', args: ['path', 'path-set'], count: 'vectors' },
  { name: 'run_provider_cases', tool: 'run_provider_cases.py', args: ['session'], count: 'cases' },
  { name: 'run_check_cases', tool: 'run_check_cases.py', args: ['check'], count: 'judged', chooses: true },
  { name: 'run_status_cases', tool: 'run_status_cases.py', before: ['--jobs', STATUS_JOBS, '--kernel', OTHER_KERNEL], args: ['status'], count: 'judged', chooses: true },
  { name: 'run_run_cases', tool: 'run_run_cases.py', before: ['--run-receipts', '--kernel', OTHER_KERNEL], args: ['run'], count: 'judged', chooses: true },
  { name: 'native-executor-recovery', directory: 'conformance/project', tool: 'probe_native_executor_resume.py', args: ['run'], count: 'cases' },
];

// Which judges a defect in a host module is put to first: the ones meant to catch it,
// because the others are slow. Every judge is still run before a defect is called missed.
const FIRST_JUDGES = {
  'check.js': ['run_check_cases', 'run_provider_cases'],
  'host-rules.js': ['run_check_cases', 'run_provider_cases'],
  'session.js': ['run_provider_cases', 'run_check_cases'],
  'wire.js': ['run_provider_cases', 'run_check_cases'],
  'processes.js': ['run_provider_cases', 'run_check_cases'],
  'project-status.js': ['run_status_cases'],
  'versions.js': ['run_status_cases'],
  'project-run.js': ['run_run_cases'],
  'resumable-executor.js': ['native-executor-recovery'],
};

function judgesFor(file) {
  const first = FIRST_JUDGES[file] || [];
  return [...first.map((name) => JUDGES.find((judge) => judge.name === name)), ...JUDGES.filter((judge) => !first.includes(judge.name))];
}

// Did the process run to its own end? spawnSync reports a process that could not start, outgrew
// its buffer or ran out of time in `error`, and one ended by a signal in `signal`.
function ended(run) {
  return !run.error && !run.signal && Number.isInteger(run.status);
}

// Does the copy load? Asks it to canonicalise `{}`; that loads every module. null if the
// question could not be put (node did not start, or was ended from outside).
function loads(copy, spawn = spawnSync) {
  const run = spawn('node', [path.join(copy, 'dodona-kernel2.js'), 'canonical'], { input: '{}', encoding: 'utf8' });
  if (!ended(run)) return null;
  return run.status === 0 && (run.stdout || '').includes('"canonical":"{}"');
}

// Read a reporting judge's final tally. A rejection carries its exact case names.
// A missing, malformed or incomplete tally, a contradictory exit status, or stderr leaves the judge unfinished.
// So does a tally of other cases than the ones in `only`, when a judge was to run just these, one that skipped a case it
// was asked for, and a tally of some cases when it was to run all. `accepted` says that none of the cases in `only` rejected
// the copy.
function scenarioVerdict(run, count = 'scenarios', only = null) {
  const unfinished = { verdict: 'unfinished' };
  if (!ended(run) || (run.stderr || '') !== '') return unfinished;
  const lines = (run.stdout || '').trimEnd().split(/\r?\n/);
  let report;
  try {
    report = strictJson.read(lines[lines.length - 1]).value;
  } catch {
    return unfinished;
  }
  if (!(report instanceof Map) || report.get('unfinished') !== 0n) return unfinished;
  if (report.has('only') !== (only !== null)) return unfinished;
  if (only !== null && !(Array.isArray(report.get('only')) && isDeepStrictEqual([...report.get('only')].sort(), [...only].sort()))) return unfinished;
  const total = report.get(count);
  const matched = report.get('matched');
  const rejected = report.get('rejected');
  if (typeof total !== 'bigint' || typeof matched !== 'bigint' || total < 1n || matched < 0n || matched > total
      || !Array.isArray(rejected) || BigInt(rejected.length) !== total - matched
      || rejected.some((name) => typeof name !== 'string' || name.trim() === '')
      || new Set(rejected).size !== rejected.length) return unfinished;
  if (count === 'judged') {
    const cases = report.get('cases');
    const skipped = report.get('skipped');
    if (typeof skipped !== 'bigint' || skipped < 0n || cases !== total + skipped) return unfinished;
  }
  if (only !== null && total !== BigInt(only.length)) return unfinished;
  if (only === null && run.status === 0 && rejected.length === 0 && report.get('all_matched') === true) return { verdict: 'passed' };
  if (run.status === 1 && rejected.length > 0 && report.get('all_matched') === false) return { verdict: 'rejected', cases: rejected };
  if (only !== null && run.status === 2 && rejected.length === 0 && report.get('all_matched') === false) return { verdict: 'accepted' };
  return unfinished;
}

// Another judge's verdict. Each exits 0 when the kernel passes and 1 when it finds the kernel wrong;
// any other ending, a traceback or a full disk means the judge itself did not finish its work.
function auxiliaryVerdict(run) {
  if (!ended(run)) return { verdict: 'unfinished' };
  if (run.status === 0) return { verdict: 'passed' };
  const stdout = run.stdout || '';
  const stderr = run.stderr || '';
  if (run.status !== 1 || stderr.includes('Traceback (most recent call last)')
      || (stdout + stderr).includes('No space left on device')) return { verdict: 'unfinished' };
  return { verdict: 'rejected', mismatch: /MISMATCH/.test(stdout) };
}

// Runs one judge on the copy, or with `only` just these of its cases, which the judge reads from its standard input.
function runJudge(judge, copy, spawn, judged = null, only = null) {
  const some = only === null ? [] : ['--only'];
  const run = spawn(PYTHON, [path.join(judge.directory ?? 'tools', judge.tool), ...some, ...(judge.before || []), '--', 'node', path.join(copy, 'dodona-kernel2.js'), ...judge.args], {
    cwd: root,
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
    ...(only === null ? {} : { input: JSON.stringify(only) }),
  });
  const verdict = judge.count ? scenarioVerdict(run, judge.count, only) : auxiliaryVerdict(run);
  if (judged !== null && verdict.verdict === 'passed') {
    const lines = run.stdout.trimEnd().split(/\r?\n/);
    judged[judge.name] = { cases: lines.slice(0, -1).sort(), report: JSON.parse(lines[lines.length - 1]) };
  }
  return verdict;
}

// Puts the copy to the judges one at a time, then to its unit tests. Returns
//   { outcome: 'clean' }                                    every judge and the unit tests accepted it,
//   { outcome: 'rejected', name, mismatch, cases }          the first judge that rejected it (cases are the
//                                                           scenarios, ledger checks, vectors or cases that rejected it),
//   { outcome: 'unfinished', name, why }                    a judge did not finish, or with `replay` its
//                                                           rejection did not happen again on the same case.
// With `replay`, a judge that rejects the copy is run once more, on the cases that rejected it if it can, and only a
// rejection that repeats counts.
// In `judged`, when it is given, each judge that accepted the copy leaves its report.
function judgeCopy(copy, judges = JUDGES, { replay = false, spawn = spawnSync, judged = null } = {}) {
  const notFinished = (name) => ({ outcome: 'unfinished', name, why: 'did not finish' });
  const unsteady = (name) => ({ outcome: 'unfinished', name, why: 'did not reject again on replay' });
  for (const judge of judges) {
    const first = runJudge(judge, copy, spawn, judged);
    if (first.verdict === 'unfinished') return notFinished(judge.name);
    if (first.verdict === 'passed') continue;
    if (judge.count) {
      let cases = first.cases;
      if (replay) {
        const again = runJudge(judge, copy, spawn, null, judge.chooses ? first.cases : null);
        cases = again.verdict === 'rejected' ? first.cases.filter((name) => again.cases.includes(name)) : [];
        if (cases.length === 0) return unsteady(judge.name);
      }
      return { outcome: 'rejected', name: judge.name, mismatch: true, cases };
    }
    let mismatch = first.mismatch;
    if (replay) {
      const again = runJudge(judge, copy, spawn);
      if (again.verdict !== 'rejected') return unsteady(judge.name);
      mismatch = mismatch && again.mismatch;
    }
    return { outcome: 'rejected', name: judge.name, mismatch, cases: [] };
  }
  // Last: the unit tests of the copy, run against the repository's kit files. They are not a judge
  // of the kit, so a defect only they reject is reported as missed by the kit.
  const tests = spawn('node', ['--test', path.join(copy, 'test.js')], { env: { ...process.env, DODONA_ROOT: root }, encoding: 'utf8' });
  if (!ended(tests)) return notFinished(UNIT_TESTS);
  if (tests.status !== 0) return { outcome: 'rejected', name: UNIT_TESTS, mismatch: false, cases: [] };
  return { outcome: 'clean' };
}

// The cases that a defect names, each as `judge: case`.
function namedCases(defect) {
  const named = Object.values(defect.model_witnesses ?? {});
  if (Object.hasOwn(defect, 'witness')) named.push(defect.witness);
  return [...new Set(named)];
}

// Those of one judge, as the judge itself names them.
function casesOf(judge, named) {
  const prefix = `${judge.name}: `;
  return named.filter((name) => name.startsWith(prefix)).map((name) => name.slice(prefix.length));
}

// Puts the copy to the named cases. Their judge gets the same question three times: about the planted copy, about the copy with
// the defect taken out, and about the planted copy again. `takenOut` runs a function while the defect is out. Returns the cases
// that rejected the planted copy both times in `rejecting`, or the outcome 'unfinished' for a judge that did not finish, that
// rejects the unchanged copy too, or whose rejection did not happen again on any of its cases (issue 41).
function judgeByName(copy, named, spawn, takenOut) {
  const rejecting = [];
  for (const judge of JUDGES) {
    const asked = casesOf(judge, named);
    if (asked.length === 0) continue;
    const ask = () => runJudge(judge, copy, spawn, null, judge.chooses ? asked : null);
    const runs = [ask(), takenOut(ask), ask()];
    const unfinished = (why) => ({ outcome: 'unfinished', name: judge.name, why });
    if (runs.some(({ verdict }) => verdict === 'unfinished')) return unfinished('did not finish');
    if (runs[1].verdict === 'rejected') return unfinished('rejects the unchanged copy too');
    const [first, second] = [runs[0], runs[2]].map((run) => asked.filter((name) => run.verdict === 'rejected' && run.cases.includes(name)));
    const cases = first.filter((name) => second.includes(name));
    if (cases.length === 0 && first.length + second.length > 0) return unfinished('did not reject again on replay');
    rejecting.push(...cases.map((name) => `${judge.name}: ${name}`));
  }
  return { outcome: 'judged', rejecting };
}

// The verdict on one planted copy, counted in `counts`. If a case that the defect names accepts the copy, the defect is
// missed whatever else rejects it, and the whole kit is asked only to say what does.
function judgeDefect(copy, defect, counts, spawn, records, takenOut) {
  const load = loads(copy, spawn);
  if (load === null) {
    counts.unfinished += 1;
    return 'UNFINISHED (the copy could not be started)';
  }
  if (!load) {
    counts.broken += 1;
    return 'BROKEN';
  }
  const named = namedCases(defect);
  let missing = [];
  if (named.length) {
    const asked = judgeByName(copy, named, spawn, takenOut);
    if (asked.outcome === 'unfinished') {
      counts.unfinished += 1;
      return `UNFINISHED (${asked.name} ${asked.why})`;
    }
    missing = named.filter((name) => !asked.rejecting.includes(name));
    if (missing.length === 0) {
      counts.caught += 1;
      if (records) records.push({ defect: defect.name, witnesses: asked.rejecting });
      return `caught (${asked.rejecting.join(', ')})`;
    }
  }
  const result = judgeCopy(copy, judgesFor(defect.file), { replay: true, spawn });
  if (result.outcome === 'clean') {
    counts.missed += 1;
    return 'MISSED';
  }
  // Anything that did not finish, the unit tests included, is unfinished before it can be missed: a unit-test
  // run that was signalled, timed out or could not start showed nothing either way.
  if (result.outcome === 'unfinished') {
    counts.unfinished += 1;
    return `UNFINISHED (${result.name} ${result.why})`;
  }
  if (result.name === UNIT_TESTS) {
    // Every judge of the kit accepted the copy and only the unit tests rejected it.
    counts.missed += 1;
    return 'MISSED by the kit (only node --test rejects it)';
  }
  if (missing.length) {
    counts.missed += 1;
    return `MISSED (the named witnesses did not reject on both runs: ${missing.join(', ')}; rejected by ${result.name}: ${result.cases.slice(0, 4).join(', ')})`;
  }
  if (result.cases.length) {
    counts.caught += 1;
    if (records) {
      records.push({ defect: defect.name, witnesses: result.cases.map((name) => `${result.name}: ${name}`) });
    }
    return `caught (${result.name}: ${result.cases.join(', ')})`;
  }
  // An auxiliary judge names no case the runner can compare between the two runs, so its catch is provisional
  // for issue 41: it repeated its exit 1, not shown to be on the same case.
  counts.caught_provisionally += 1;
  if (result.mismatch) return `caught provisionally (${result.name}, no case named)`;
  counts.caught_without_mismatch += 1;
  return `caught provisionally (${result.name} exited 1 without a mismatch)`;
}

// One named unit test of the copy, run alone: 'passed', 'rejected' or 'unfinished'.
// The witness is `file: test name`; the name is matched whole, and the TAP tally must
// name exactly that one test passing or failing. A skipped test showed nothing.
function runUnitWitness(copy, witness, spawn = spawnSync) {
  const split = witness.indexOf(': ');
  const file = witness.slice(0, split);
  const name = witness.slice(split + 2);
  const pattern = `^${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`;
  const run = spawn('node', ['--test', '--test-reporter=tap', `--test-name-pattern=${pattern}`, path.join(copy, file)],
    { env: { ...process.env, DODONA_ROOT: root }, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
  if (!ended(run)) return 'unfinished';
  const out = run.stdout || '';
  if (run.status === 0 && out.includes(`ok 1 - ${name}`) && out.includes('# pass 1') && out.includes('# fail 0')) return 'passed';
  if (run.status === 1 && out.includes(`not ok 1 - ${name}`) && out.includes('# pass 0') && out.includes('# fail 1')) return 'rejected';
  return 'unfinished';
}

// The verdict on one planted unit defect, counted in `counts` (the unit counts, kept
// apart from the kit's). Its named test passed on the unchanged copy before this.
function judgeUnitDefect(copy, defect, counts, spawn, records) {
  const load = loads(copy, spawn);
  if (load === null) {
    counts.unfinished += 1;
    return 'UNFINISHED (the copy could not be started)';
  }
  if (!load) {
    counts.broken += 1;
    return 'BROKEN';
  }
  const first = runUnitWitness(copy, defect.unit_witness, spawn);
  if (first === 'unfinished') {
    counts.unfinished += 1;
    return `UNFINISHED (unit test ${defect.unit_witness} did not finish)`;
  }
  if (first === 'passed') {
    counts.missed += 1;
    return `MISSED by unit test (${defect.unit_witness} accepts it)`;
  }
  const again = runUnitWitness(copy, defect.unit_witness, spawn);
  if (again !== 'rejected') {
    counts.unfinished += 1;
    return `UNFINISHED (unit test ${defect.unit_witness} did not reject again on replay)`;
  }
  counts.caught += 1;
  if (records) records.push({ defect: defect.name, witnesses: [`unit: ${defect.unit_witness}`] });
  return `caught by unit test (${defect.unit_witness})`;
}

// Compare the first and last starts. Splitting would count 'aa' in 'aaa' only once.
function plantedText(original, { find, replace }) {
  const at = original.indexOf(find);
  if (!find || at < 0 || at !== original.lastIndexOf(find)) return null;
  return original.slice(0, at) + replace + original.slice(at + find.length);
}

// Runs the batch and returns the exit status. Every argument is for tests; the defaults are the real run.
function main({
  spawn = spawnSync,
  source = __dirname,
  tmp = os.tmpdir(),
  only = process.argv.slice(2),
  otherKernel = OTHER_KERNEL,
  log = console.log,
  emitSummary = (summary) => log(JSON.stringify(summary)),
  copyTree = (from, to) => fs.cpSync(from, to, { recursive: true }),
  remove = removeTree,
  pause = sleep,
} = {}) {
  if (!fs.existsSync(otherKernel)) {
    log(`no kernel to recompute status reports with at ${otherKernel}: build the first kernel, or name one in DODONA_OTHER_KERNEL; nothing was planted`);
    return 2;
  }
  const counts = { caught: 0, missed: 0, stale: 0, broken: 0, unfinished: 0, caught_provisionally: 0, caught_without_mismatch: 0 };
  const unitCounts = { caught: 0, missed: 0, stale: 0, broken: 0, unfinished: 0 };
  let defects = [];
  let unitDefects = [];
  let shard = null;
  let unchangedOnly = false;
  let judgedFile = null;
  const records = [];
  let inventoryCount = 0;
  let unitInventoryCount = 0;
  let finished = false;
  let baselineRejected = false;
  let cleanedUp = true;
  let copy = null;
  try {
    // A list that is missing or cannot be read leaves the run unfinished; nothing is copied or planted.
    let listed;
    try {
      listed = readDefects(path.join(source, 'defects.json'));
      inventoryCount = listed.defects.length;
      unitInventoryCount = listed.unitDefects.length;
      if (only[0] === '--unchanged-only') {
        if (only.length !== 3 || only[1] !== '--judged' || !only[2]) throw new Error('expected --unchanged-only --judged FILE');
        unchangedOnly = true;
        judgedFile = only[2];
      } else if (only.some((arg) => ['--shard', '--witness-log', '--judged', '--unchanged-only'].includes(arg) || arg.startsWith('--shard='))) {
        const bounds = only.slice(1, 3);
        const [index, count] = bounds.map(Number);
        const files = shardFiles(only.slice(3));
        if (files === null || only[0] !== '--shard' || bounds.length !== 2 || !bounds.every((arg) => /^\d+$/.test(arg))
            || !(0 <= index && index < count && count <= inventoryCount)) {
          throw new Error('expected --shard INDEX COUNT [--witness-log FILE] [--judged FILE] with 0 <= INDEX < COUNT <= the number of listed defects');
        }
        shard = { index, count, witnessLog: files['--witness-log'] ?? null };
        judgedFile = files['--judged'] ?? null;
      }
    } catch (err) {
      log(`UNFINISHED: the defect list could not be read: ${err && err.message ? err.message : err}; nothing was planted`);
      return summarise();
    }
    if (unchangedOnly) {
      // Nothing is planted, so nothing is selected.
    } else if (shard) {
      defects = listed.defects.filter((_, position) => position % shard.count === shard.index);
      unitDefects = listed.unitDefects.filter((_, position) => position % shard.count === shard.index);
    } else {
      defects = only.length === 0 ? listed.defects : listed.defects.filter((defect) => only.includes(defect.file));
      unitDefects = only.length === 0 ? listed.unitDefects : listed.unitDefects.filter((defect) => only.includes(defect.file));
    }
    // Made inside the cleanup's reach, so a copy that fails part of the way is removed too.
    copy = fs.mkdtempSync(path.join(tmp, 'kernel2-plant-'));
    copyTree(source, copy);
    const judged = judgedFile === null ? null : {};
    const baseline = judgeCopy(copy, JUDGES, { spawn, judged });
    if (judged !== null && baseline.outcome === 'clean') {
      fs.writeFileSync(judgedFile, `${JSON.stringify(judged, null, 1)}\n`, { encoding: 'utf8', flag: 'wx' });
    }
    if (baseline.outcome === 'unfinished') {
      log(`the unchanged copy could not be judged: ${baseline.name} ${baseline.why}; nothing was planted`);
    } else if (baseline.outcome === 'rejected') {
      log(`the unchanged copy is rejected by ${baseline.name}; nothing was planted`);
      baselineRejected = true;
      finished = true;
    } else if (unitBaseline()) {
      for (const defect of defects) {
        const file = path.join(copy, defect.file);
        const original = fs.readFileSync(file, 'utf8');
        const planted = plantedText(original, defect);
        let verdict;
        if (planted === null) {
          verdict = 'STALE';
          counts.stale += 1;
        } else {
          const takenOut = (ask) => {
            fs.writeFileSync(file, original);
            try {
              return ask();
            } finally {
              fs.writeFileSync(file, planted);
            }
          };
          try {
            fs.writeFileSync(file, planted);
            verdict = judgeDefect(copy, defect, counts, spawn, shard?.witnessLog ? records : null, takenOut);
          } finally {
            // The next defect, and the removal, must find the file as it was.
            fs.writeFileSync(file, original);
          }
        }
        log(`${verdict.padEnd(26)} ${defect.name}`);
      }
      for (const defect of unitDefects) {
        const file = path.join(copy, defect.file);
        const original = fs.readFileSync(file, 'utf8');
        const planted = plantedText(original, defect);
        let verdict;
        if (planted === null) {
          verdict = 'STALE';
          unitCounts.stale += 1;
        } else {
          try {
            fs.writeFileSync(file, planted);
            verdict = judgeUnitDefect(copy, defect, unitCounts, spawn, shard?.witnessLog ? records : null);
          } finally {
            fs.writeFileSync(file, original);
          }
        }
        log(`${verdict.padEnd(26)} ${defect.name}`);
      }
      finished = true;
    }
  } catch (err) {
    log(`UNFINISHED: the run stopped: ${err && err.message ? err.message : err}`);
  } finally {
    if (copy !== null) cleanedUp = removeCopy(copy, remove, log, pause);
  }
  return summarise();

  // Every distinct unit witness must pass on the unchanged copy first, or a rejection
  // of the planted copy would show nothing. False when one did not; nothing is planted.
  function unitBaseline() {
    for (const witness of new Set(unitDefects.map((defect) => defect.unit_witness))) {
      const verdict = runUnitWitness(copy, witness, spawn);
      if (verdict === 'passed') continue;
      if (verdict === 'unfinished') {
        unitCounts.unfinished += 1;
        log(`the unchanged copy's unit test ${witness} did not finish; nothing was planted`);
      } else {
        log(`the unchanged copy is rejected by its unit test ${witness}; nothing was planted`);
        baselineRejected = true;
        finished = true;
      }
      return false;
    }
    return true;
  }

  function summarise() {
    const all = finished && cleanedUp && !baselineRejected && counts.caught === defects.length
      && unitCounts.caught === unitDefects.length && defects.length + unitDefects.length > 0;
    const report = {
      defects: defects.length, ...counts,
      unit_defects: unitDefects.length, unit_caught: unitCounts.caught, unit_missed: unitCounts.missed,
      unit_stale: unitCounts.stale, unit_broken: unitCounts.broken, unit_unfinished: unitCounts.unfinished,
      all_caught: only.length === 0 && all, finished, cleaned_up: cleanedUp,
    };
    if (unchangedOnly) {
      report.unchanged_passed = finished && cleanedUp && !baselineRejected;
      emitSummary(report);
      if (report.unchanged_passed) return 0;
      return finished && cleanedUp ? 1 : 2;
    }
    if (shard) {
      Object.assign(report, {
        shard_index: shard.index, shard_count: shard.count, inventory_count: inventoryCount,
        unit_inventory_count: unitInventoryCount, shard_caught: all,
      });
    }
    if (all && shard?.witnessLog) {
      try {
        fs.writeFileSync(shard.witnessLog, [...records, report].map((record) => JSON.stringify(record)).join('\n') + '\n',
          { encoding: 'utf8', flag: 'wx' });
      } catch (error) {
        log(`UNFINISHED: the shard receipt could not be written (${error.message})`);
        return 2;
      }
    }
    emitSummary(report);
    if (all) return 0;
    if (!finished || !cleanedUp || counts.unfinished > 0 || unitCounts.unfinished > 0
        || counts.caught_provisionally > 0) return 2;
    return 1;
  }
}

// The files a shard is told to write, by option, or null when the words are not such options, each at most once.
function shardFiles(words) {
  const files = {};
  for (let at = 0; at < words.length; at += 2) {
    const [option, file] = words.slice(at, at + 2);
    if (!['--witness-log', '--judged'].includes(option) || !file || option in files) return null;
    files[option] = file;
  }
  return files;
}

// The defect lists: an object whose `defects` is the kit's list and whose `unit_defects`,
// when present, is the unit-witnessed list (issue 253). Each entry has a non-empty name, a
// relative file inside the copy, and the text to find and to put in its place; a unit entry
// also names its witness test as `file: test name`. Anything else throws.
function readDefects(file) {
  const manifest = JSON.parse(fs.readFileSync(file, 'utf8'));
  const defects = manifest !== null && typeof manifest === 'object' ? manifest.defects : undefined;
  if (!Array.isArray(defects)) throw new Error(`${path.basename(file)} has no list of defects`);
  const unitDefects = manifest.unit_defects === undefined ? [] : manifest.unit_defects;
  if (!Array.isArray(unitDefects)) throw new Error(`${path.basename(file)} has no list of unit defects`);
  unitDefects.forEach((defect, number) => {
    const fields = defect !== null && typeof defect === 'object' ? defect : {};
    const witness = typeof fields.unit_witness === 'string' ? fields.unit_witness : '';
    const split = witness.indexOf(': ');
    const witnessFile = split > 0 ? witness.slice(0, split) : '';
    if (!['name', 'file', 'find', 'replace', 'unit_witness'].every((key) => typeof fields[key] === 'string')
        || fields.name === '' || fields.find === '' || fields.file === '' || path.isAbsolute(fields.file)
        || fields.file.split(/[\\/]/).includes('..') || split <= 0 || witness.slice(split + 2).trim() === ''
        || path.isAbsolute(witnessFile) || witnessFile.split(/[\\/]/).includes('..')) {
      throw new Error(`unit defect ${number} in ${path.basename(file)} is malformed`);
    }
  });
  defects.forEach((defect, number) => {
    const fields = defect !== null && typeof defect === 'object' ? defect : {};
    const strings = ['name', 'file', 'find', 'replace'].every((key) => typeof fields[key] === 'string');
    const validWitness = !Object.hasOwn(fields, 'witness') || (typeof fields.witness === 'string' && fields.witness.trim() !== '');
    const shared = fields.model_witnesses;
    const validShared = !Object.hasOwn(fields, 'model_witnesses')
      || (shared !== null && typeof shared === 'object' && !Array.isArray(shared)
        && Object.entries(shared).every(([name, witness]) => name.trim() && typeof witness === 'string' && witness.trim()));
    if (!strings || !validWitness || !validShared || fields.name === '' || fields.find === '' || fields.file === '' || path.isAbsolute(fields.file)
        || fields.file.split(/[\\/]/).includes('..')) {
      throw new Error(`defect ${number} in ${path.basename(file)} is malformed`);
    }
  });
  return { defects, unitDefects };
}

const REMOVE_ATTEMPTS = 3;
const WORKER_ARGUMENT = '--dodona-plant-worker';
const BATCH_MARKER = 'batch-owner.json';

function removeTree(directory) {
  fs.rmSync(directory, { recursive: true, force: true });
}

function recordBatchOwner(owned, worker = null) {
  const marker = path.join(owned, BATCH_MARKER);
  const pending = path.join(owned, 'batch-owner.next');
  const record = { schema: 1, batch: path.basename(owned), supervisor: process.pid, worker };
  fs.writeFileSync(pending, JSON.stringify(record), { encoding: 'utf8', mode: 0o600, flag: 'wx' });
  fs.renameSync(pending, marker);
}

function startBatchWorker(work, only) {
  return fork(__filename, [WORKER_ARGUMENT, work, ...only], {
    stdio: ['inherit', 'inherit', 'inherit', 'ipc'],
  });
}

function workerResult(worker) {
  return new Promise((resolve) => {
    let receipt;
    let received = 0;
    let error;
    worker.on('message', (message) => { receipt = message; received += 1; });
    worker.once('error', (failure) => { error = failure; });
    worker.once('close', (status, signal) => resolve({ status, signal, error, receipt, received }));
  });
}

async function runOwnedBatch(owned, only, startWorker) {
  const work = path.join(owned, 'work');
  const worker = startWorker(work, only);
  const result = workerResult(worker);
  if (!Number.isInteger(worker.pid)) return result;
  try {
    recordBatchOwner(owned, worker.pid);
    fs.mkdirSync(work, { mode: 0o700 });
    worker.send('start', (error) => {
      if (error) worker.kill();
    });
  } catch (error) {
    worker.kill();
    return { ...await result, error };
  }
  return result;
}

function receiptMatchesExit(receipt, status, only) {
  if (!receipt || receipt.status !== status || ![0, 1, 2].includes(status)) return false;
  const summary = receipt.summary;
  if (summary === null) return status === 2;
  if (!summary || !Number.isInteger(summary.defects) || !Number.isInteger(summary.caught)
      || !Number.isInteger(summary.unit_defects) || !Number.isInteger(summary.unit_caught)
      || ![summary.finished, summary.cleaned_up, summary.all_caught].every((value) => typeof value === 'boolean')) {
    return false;
  }
  if (status === 0 && only[0] === '--unchanged-only') {
    return summary.unchanged_passed === true && summary.finished && summary.cleaned_up && !summary.all_caught;
  }
  if (status === 0) {
    const isShard = only[0] === '--shard';
    const expectedSummary = isShard
      ? summary.shard_caught === true && summary.shard_index === Number(only[1]) && summary.shard_count === Number(only[2])
      : summary.all_caught === (only.length === 0);
    return expectedSummary && summary.finished && summary.cleaned_up
      && summary.defects + summary.unit_defects > 0 && summary.caught === summary.defects
      && summary.unit_caught === summary.unit_defects;
  }
  return !summary.all_caught && summary.shard_caught !== true;
}

async function supervise({
  only = process.argv.slice(2),
  tmp = os.tmpdir(),
  startWorker = startBatchWorker,
  log = console.log,
  remove = removeTree,
  pause = sleep,
} = {}) {
  let owned;
  let result;
  try {
    owned = fs.mkdtempSync(path.join(tmp, 'dodona-plant-batch-'));
    recordBatchOwner(owned);
    result = await runOwnedBatch(owned, only, startWorker);
  } catch (error) {
    result = { error };
  }
  if (owned && !removeCopy(owned, remove, log, pause)) return 2;
  if (result.error || result.signal || result.received !== 1
      || !receiptMatchesExit(result.receipt, result.status, only)) {
    const cause = result.error?.message || result.signal || `exit ${result.status}`;
    log(`UNFINISHED: the planted-defect worker produced no valid completion receipt (${cause})`);
    return 2;
  }
  if (result.receipt.summary !== null) log(JSON.stringify(result.receipt.summary));
  return result.status;
}

function runBatchWorker(tmp, only) {
  let summary = null;
  const status = main({ tmp, only, emitSummary: (report) => { summary = report; } });
  process.exitCode = status;
  process.send({ status, summary }, (error) => {
    if (error) process.exitCode = 2;
    if (process.connected) process.disconnect();
  });
}

// Removes this run's own copy, the exact directory it made and nothing else, trying a bounded number of times
// (a file a virus scanner or indexer holds open on Windows is let go soon after). True only once the directory
// is gone; a copy still there after the last attempt leaves the run unfinished.
function removeCopy(copy, remove, log, pause) {
  let last = null;
  for (let attempt = 1; attempt <= REMOVE_ATTEMPTS; attempt += 1) {
    try {
      remove(copy);
      if (!fs.existsSync(copy)) return true;
      last = new Error('the directory is still there');
    } catch (err) {
      last = err;
    }
    if (attempt < REMOVE_ATTEMPTS) pause(100 * attempt);
  }
  log(`UNFINISHED: the temporary copy ${copy} could not be removed after ${REMOVE_ATTEMPTS} attempts: ${last && last.message ? last.message : last}`);
  return false;
}

// The worker and the supervisor both use this bounded removal retry.
function sleep(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

module.exports = {
  JUDGES, REMOVE_ATTEMPTS, UNIT_TESTS, auxiliaryVerdict, judgeCopy, loads, main, plantedText, readDefects,
  runUnitWitness, scenarioVerdict, supervise,
};

if (require.main === module) {
  const [mode, tmp, ...only] = process.argv.slice(2);
  if (mode === WORKER_ARGUMENT && typeof process.send === 'function') {
    process.exitCode = 2;
    process.once('message', (command) => {
      if (command === 'start') runBatchWorker(tmp, only);
      else if (process.connected) process.disconnect();
    });
  } else {
    supervise().then((status) => { process.exitCode = status; });
  }
}
