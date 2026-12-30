'use strict';
// Unit tests for the pure functions. Run: node --test kernel2/test.js

const test = require('node:test');
const assert = require('node:assert/strict');

const strictJson = require('./strict-json');
const { canonicalize, compareUnits } = require('./canonical');
const unicode = require('./unicode');
const { checkPath, findCollisions } = require('./paths');
const evidence = require('./evidence');
const intent = require('./intent');
const plan = require('./plan');
const assurance = require('./assurance');
const tree = require('./tree');
const attempts = require('./attempts');
const platforms = require('./platforms');
const acts = require('./acts');
const status = require('./status');
const identity = require('./identity');
const ledger = require('./ledger');
const crypto = require('node:crypto');
const decisions = require('./decisions');
const { judgeStates } = require('./states');

const bytes = (text) => Buffer.from(text, 'utf8');

test('strict reader refuses what JSON.parse would let through', () => {
  assert.equal(strictJson.read('{"a":1,"a":2}').refused, 'duplicate-key');
  assert.equal(strictJson.read('{"a":1,"\\u0061":2}').refused, 'duplicate-key');
  assert.equal(strictJson.read('[1.0]').refused, 'not-an-integer');
  assert.equal(strictJson.read('[1e3]').refused, 'not-an-integer');
  assert.equal(strictJson.read('["\\ud83d"]').refused, 'invalid-string');
  assert.equal(strictJson.read('["\\ude00\\ud83d"]').refused, 'invalid-string');
  assert.equal(strictJson.read('[9007199254740992]').refused, 'integer-out-of-range');
  assert.equal(strictJson.read('[01]').refused, 'not-json');
  assert.equal(strictJson.read('[1,]').refused, 'not-json');
  assert.equal(strictJson.read('').refused, 'not-json');
  assert.equal(strictJson.read('[1.5, x]').refused, 'not-json'); // syntax beats the number
  // Not JSON, whatever was wrong before; otherwise the first fault in reading order (issue 530).
  for (const [text, reason] of [['{"a":1,"a":2', 'not-json'], ['["\\ud83d', 'not-json'], ['{"a":1,"a":1.5}', 'duplicate-key'],
    ['{"a":1,"a":{"b":["\\ud83d"]}}', 'duplicate-key'], ['{"a":1.5,"a":1}', 'not-an-integer'], ['["\\ud83d",1.5]', 'invalid-string']]) {
    assert.equal(strictJson.read(text).refused, reason, text);
  }
});

test('core key: a preimage is an object, and a set holds texts only (issue 530)', () => {
  for (const text of ['[]', '0', 'null', '"x"']) assert.deepEqual(identity.coreKey(text), { refused: 'not-an-object' }, text);
  for (const set of ['[null]', '[1]', '["a",1]', '[["a"],["b"]]']) {
    assert.deepEqual(identity.coreKey(`{"inputs":{"targets":${set}}}`), { refused: 'unsorted-set' }, set);
  }
});

test('canonical form sorts keys by UTF-16 code units', () => {
  assert.equal(compareUnits('～', '😀') > 0, true);
  assert.equal(canonicalize('{"b":1,"a":[true,null]}').canonical, '{"a":[true,null],"b":1}');
  assert.equal(canonicalize('{"\\uff5e":1,"\\ud83d\\ude00":2}').canonical, '{"😀":2,"～":1}');
});

test('canonical strings are escaped as RFC 8785 says', () => {
  assert.equal(canonicalize('["\\u0001\\u001f\\n\\/\\u007f"]').canonical, '["\\u0001\\u001f\\n/\u007f"]');
});

test('canonical hash is the SHA-256 of the text', () => {
  assert.equal(canonicalize('{}').sha256, '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a');
});

test('normalisation and case folding', () => {
  const codes = unicode.toCodePoints;
  assert.deepEqual(unicode.nfd(codes('é')), [0x65, 0x301]);
  assert.deepEqual(unicode.nfc(codes('é')), [0xe9]);
  assert.deepEqual(unicode.nfd(codes('한')), [0x1112, 0x1161, 0x11ab]); // Hangul by arithmetic
  assert.deepEqual(unicode.nfc([0x1112, 0x1161, 0x11ab]), [0xd55c]);
  assert.equal(unicode.isNfc('Å'), false); // singleton
  assert.equal(unicode.caselessKey('Straße'), unicode.caselessKey('STRASSE'));
  assert.notEqual(unicode.caselessKey('ı'), unicode.caselessKey('i'));
  assert.equal(unicode.isAssigned(0x378), false);
  assert.equal(unicode.isAssigned(0x41), true);
});

test('path check applies the rules in order', () => {
  const check = (text) => checkPath(bytes(text));
  assert.deepEqual(check('a/b.txt'), { accepted: true });
  assert.deepEqual(checkPath(Buffer.from([0x61, 0xff])), { refused: 'not-utf8' });
  assert.deepEqual(check(''), { refused: 'empty' });
  assert.deepEqual(check('a'.repeat(201)), { refused: 'too-long' });
  assert.deepEqual(check('a//b'), { refused: 'empty-segment' });
  assert.deepEqual(check('a/../b'), { refused: 'dot-segment' });
  assert.deepEqual(check('a'.repeat(101)), { refused: 'segment-too-long' });
  assert.deepEqual(check('a:b'), { refused: 'forbidden-character' });
  assert.deepEqual(check('a.'), { refused: 'trailing-dot-or-space' });
  assert.deepEqual(check(' a'), { refused: 'leading-space' });
  assert.deepEqual(check('Nul.txt'), { refused: 'reserved-name' });
  assert.deepEqual(check('COM²'), { refused: 'reserved-name' });
  assert.deepEqual(check('com10'), { accepted: true });
  assert.deepEqual(check('é'), { refused: 'not-nfc' });
  assert.deepEqual(check('͸'), { refused: 'unassigned-character' });
});

test('path sets collide when equal after folding', () => {
  assert.deepEqual(findCollisions(['README.md', 'readme.md', 'other']), [['README.md', 'readme.md']]);
  assert.deepEqual(findCollisions(['ı', 'i']), []);
});

test('obligation status', () => {
  const current = { definitions: { d: 'a' }, tool: 't' };
  const entry = (verdict, inputs = { d: 'a' }, tool = 't') => ({ obligation: 'o', inputs, tool, verdict });
  const judge = (records, running = [], outcomes = []) => evidence.judgeObligation('o', ['d'], current, { records, running, outcomes });
  assert.equal(judge([entry('passed')]).status, 'passed');
  assert.equal(judge([entry('failed')]).status, 'failed');
  assert.equal(judge([entry('passed'), entry('failed')]).status, 'conflict');
  assert.equal(judge([entry('passed', { d: 'b' })]).reason, 'never-run');
  assert.equal(judge([entry('passed', { d: 'a' }, 'other')]).status, 'unknown');
  assert.equal(judge([], [{ obligation: 'o', inputs: { d: 'a' }, tool: 't' }]).pending, true);
  assert.equal(judge([entry('passed')], [{ obligation: 'o', inputs: { d: 'a' }, tool: 't' }]).pending, false);
  assert.equal(judge([], [], [{ obligation: 'o', inputs: { d: 'a' }, tool: 't', outcome: 'unavailable' }]).reason, 'unavailable');
});

test('intent status and exceptions', () => {
  const policy = { exception_separation: 'apart', min_hard_gates: 1 };
  const criteria = (gate, check) => ({ c1: { gate: 'hard', check: 'passed' }, c2: { gate, check } });
  assert.equal(intent.intentStatus(policy, false, criteria('hard', 'passed')), 'draft');
  assert.equal(intent.intentStatus(policy, true, criteria('hard', 'unknown')), 'open');
  assert.equal(intent.intentStatus(policy, true, criteria('deferred', 'unknown')), 'delivered');
  assert.equal(intent.intentStatus(policy, true, criteria('deferred', 'passed')), 'fulfilled');
  assert.equal(intent.intentStatus(policy, true, { c1: { gate: 'soft', check: 'passed' } }), 'unguarded');
  // Absent or below 1 is the floor 1; not a whole number is refused (issue 237).
  assert.equal(intent.hardGateFloor({}), 1);
  assert.equal(intent.hardGateFloor({ min_hard_gates: 0 }), 1);
  assert.equal(intent.hardGateFloor({ min_hard_gates: -3 }), 1);
  assert.equal(intent.hardGateFloor({ min_hard_gates: 3 }), 3);
  for (const wrong of ['2', true, null, 1.5, [], {}]) {
    assert.throws(() => intent.hardGateFloor({ min_hard_gates: wrong }), intent.InvalidScenario);
  }
  const { runScenario } = require('./scenario');
  for (const kind of ['intent', 'tree', 'status']) {
    const scenario = { kind, policy: { exception_separation: 'helper', min_hard_gates: '2' },
      criteria: {}, root: { gate: 'hard' }, children: {}, obligations: {}, intents: {},
      self: { writer: 'w', platform: 'p' }, steps: [{ do: {} }] };
    assert.throws(() => runScenario(scenario), intent.InvalidScenario, kind);
  }
  assert.throws(() => intent.judgeStates({ policy: { min_hard_gates: '2' }, states: [] }), intent.InvalidScenario);
  assert.deepEqual(intent.judgeAmendment(policy, { by: 'owner', claims: 'cross-make', source: 'declared' }), { takes_effect: false, level: 'helper' });
  assert.deepEqual(intent.judgeAmendment(policy, { by: 'owner', claims: 'credentialed', source: 'attested' }), { takes_effect: true, level: 'cross-make' });
  assert.deepEqual(intent.judgeAmendment(policy, { by: 'worker', claims: 'apart', source: 'attested' }), { takes_effect: false, level: 'self' });
  assert.deepEqual(intent.judgeAmendment({ exception_separation: 'self' }, { by: 'owner' }), { takes_effect: true, level: 'self' });
});

test('planner follows dependencies and file identity', () => {
  const definitions = { a: { depends_on: ['b'] }, b: { depends_on: ['c'] }, c: { depends_on: [] } };
  assert.deepEqual(plan.reachable(definitions, ['a']), ['a', 'b', 'c']);
  assert.deepEqual(plan.reachable(definitions, ['c']), ['c']);
});

test('shown level is the weakest link', () => {
  assert.equal(assurance.shownLevel({ 'spec-to-code': 'proven', 'code-to-runs': 'bounded', 'runs-to-world': 'sampled' }), 'sampled');
  assert.equal(assurance.shownLevel({ 'spec-to-code': 'proven', 'code-to-runs': 'proven', 'runs-to-world': null }), 'none');
  assert.equal(assurance.nonVacuous({}), 'none-planted');
  assert.equal(assurance.nonVacuous({ a: 'passed', b: 'unknown' }), 'not-shown');
  assert.equal(assurance.nonVacuous({ a: 'passed' }), 'shown');
});

test('tree status', () => {
  const policy = { min_hard_gates: 1 };
  const node = (gate, check) => ({ gate, check });
  const status = (p, confirmed, root, children) => tree.treeStatus(p, confirmed, root, new Map(
    children.map((child, n) => [String(n), { parent: 'root', ...child }]),
  ));
  assert.equal(status(policy, true, node('hard', 'passed'), [node('hard', 'passed')]), 'delivered');
  assert.equal(status(policy, true, node('hard', 'passed'), [node('hard', 'unknown')]), 'open');
  assert.equal(status(policy, true, node('hard', 'passed'), [node('soft', 'passed')]), 'unguarded');
  assert.equal(status(policy, false, node('hard', 'passed'), []), 'draft');
  assert.equal(status(policy, true, node('soft', 'passed'), []), 'unguarded');
  assert.equal(status(policy, true, node('soft', 'passed'), [node('hard', 'passed')]), 'delivered');
  // The floor is counted over the whole tree, not held against each child.
  const two = { min_hard_gates: 2 };
  assert.equal(status(two, true, node('hard', 'passed'), [node('hard', 'passed')]), 'delivered');
  assert.equal(status(two, true, node('hard', 'passed'), []), 'unguarded');
  assert.equal(status({ min_hard_gates: 0 }, true, node('soft', 'passed'), []), 'unguarded');
  // A string gate other than exactly hard or soft counts as hard; a gate that is not a string changes nothing.
  assert.equal(tree.gateCountsAs('soft'), 'soft');
  assert.equal(tree.gateCountsAs('Hard'), 'hard');
  assert.equal(tree.gateCountsAs('deferred'), 'hard');
  assert.equal(tree.gateCountsAs(1), null);
  const run = (...steps) => tree.runScenario({ policy, root: { gate: 'hard' }, children: {}, steps: [{ do: { confirm: {} } }, ...steps.map((step) => ({ do: step }))] });
  assert.deepEqual(run({ edit: { node: 'root', to: 'deferred' } }).map((r) => r.status), ['open', 'open']); // already counts as hard
  assert.deepEqual(run({ edit: { node: 'root', to: 'Soft' } }).map((r) => r.status), ['open', 'open']);
  assert.deepEqual(run({ add: { child: 'k', gate: 'deferred' } }, { confirm: {} }).map((r) => r.status), ['open', 'draft', 'open']);
  assert.deepEqual(run({ add: { child: 'k', gate: null } }, { edit: { node: 'root', to: ['soft'] } }).map((r) => r.status), ['open', 'open', 'open']);
  // Starting gates follow the same rule; one that is not a string makes the scenario invalid.
  const start = (rootGate, childGate) => ({ kind: 'tree', policy, root: { gate: rootGate }, children: { k: { gate: childGate } }, steps: [{ do: { confirm: {} } }] });
  const { runScenario } = require('./scenario');
  assert.deepEqual(runScenario(start('Soft', 'deferred')).results, [{ status: 'open' }]);
  assert.deepEqual(runScenario(start('hard', 'soft')).results, [{ status: 'unguarded' }]);
  assert.throws(() => runScenario(start('hard', 1)), tree.InvalidScenario);
  assert.throws(() => runScenario(start(null, 'hard')), tree.InvalidScenario);
});

test('attempts: refusal then agreement is shopping', () => {
  const taken = (...states) => states.map((state, target) => ({ state, target: 0, ticket: String(target) }));
  assert.equal(attempts.overallResult([]), 'none');
  assert.equal(attempts.overallResult(taken('agreed', 'open')), 'refused');
  assert.equal(attempts.isShopped(taken('refused', 'agreed')), true);
  assert.equal(attempts.isShopped(taken('agreed', 'refused')), false);
  assert.deepEqual(attempts.judge(taken('refused', 'agreed'), 0, 'apart'),
    { result: 'refused', shopped: true, cap: 'helper', attempts: 2, retried: true, granted: 'helper' });
  assert.equal(attempts.grantedLevel('self', true), 'self'); // the cap never raises
});

test('attempts: a retry after a change keeps its grade up to the limit on refusals', () => {
  const taken = (...pairs) => pairs.map(([state, target], index) => ({ state, target, ticket: `t${index}` }));
  const once = taken(['refused', 0], ['agreed', 1]);
  assert.equal(attempts.notAgreed(once), 1);
  assert.deepEqual(attempts.judge(once, 1, 'apart', 2),
    { result: 'agreed', shopped: false, cap: null, attempts: 2, retried: true, granted: 'apart' });
  assert.deepEqual(attempts.judge(once, 1, 'apart', 1),
    { result: 'agreed', shopped: false, cap: 'helper', attempts: 2, retried: true, granted: 'helper' });
  const twice = taken(['refused', 0], ['refused', 1], ['agreed', 2]);
  assert.equal(attempts.judge(twice, 2, 'apart', 2).cap, 'helper');
  assert.equal(attempts.judge(twice, 2, 'apart', 3).cap, null);
  // Not retried: no cap, however many refusals.
  assert.equal(attempts.judge(taken(['refused', 0], ['refused', 1]), 1, 'apart', 1).cap, null);
  // An open attempt is not agreed and counts toward the limit.
  assert.equal(attempts.judge(taken(['open', 0], ['agreed', 1]), 1, 'apart', 1).cap, 'helper');
  assert.equal(attempts.refusalLimit({}), 2);
  assert.equal(attempts.refusalLimit({ refusals_before_cap: 3 }), 3);
  // Any other value makes the scenario invalid, refused whole and not stepped through.
  const { runScenario } = require('./scenario');
  for (const wrong of [0, -1, 1.5, '2', null, true, [2]]) {
    assert.throws(() => runScenario({ kind: 'attempts', refusals_before_cap: wrong, steps: [{ do: { take: { as: 't' } } }] }), attempts.InvalidScenario);
  }
});

test('platforms: verified claim, reproducibility', () => {
  const record = (entries) => new Map(Object.entries(entries).map(([key, byPlatform]) => [key,
    new Map(Object.entries(byPlatform).map(([platform, verdicts]) => [platform, new Set(verdicts)]))]));
  const recorded = record({ k1: { p1: ['passed'], p2: ['passed'] }, k2: { p1: ['passed'] } });
  assert.equal(platforms.claimVerified(recorded, 'k1'), true);
  assert.equal(platforms.claimVerified(recorded, 'k2'), false); // another key agreeing verifies nothing
  assert.equal(platforms.claimVerified(record({ k1: { p1: ['passed'], p2: ['failed'] } }), 'k1'), false);
  assert.equal(platforms.claimVerified(record({ k1: { p1: ['failed'], p2: ['failed'] } }), 'k1'), true);
  assert.equal(platforms.claimVerified(record({ k1: { p1: ['passed', 'failed'], p2: ['passed'], p3: ['passed'] } }), 'k1'), false);
  // A disagreement on one key does not void another key's claim.
  assert.equal(platforms.claimVerified(record({ k1: { p1: ['passed'], p2: ['passed'] }, k2: { p1: ['passed'], p2: ['failed'] } }), 'k1'), true);
  assert.equal(platforms.reproducibility(recorded, 'k1'), 'agrees');
  assert.equal(platforms.reproducibility(recorded, 'k2'), 'unknown');
  assert.equal(platforms.reproducibility(record({ k: { p1: ['passed', 'failed'] } }), 'k'), 'differs');
});

test('decisions follow the names, not the content', () => {
  const names = new Map([['n1', 'c'], ['n2', 'a']]);
  assert.equal(decisions.isFlagged(names, ['n1'], new Map([['n1', 'a']])), true);
  assert.equal(decisions.isFlagged(names, ['n1'], new Map([['n1', 'c']])), false);
  assert.equal(decisions.isFlagged(names, ['n1', 'n2'], new Map([['n1', 'c'], ['n2', 'b']])), true);
  assert.equal(decisions.isFlagged(new Map(), ['n1'], new Map([['n1', 'a']])), true);
});

const KEY = '6b65792d666f722d7468652d6b69742d6f6e6c792d6e6f742d612d736563726574';
const policy = { attestors: { h: KEY }, makes: [['a/x'], ['b/y']] };
const record = () => ({
  ticket: 't', kind: 'match-check', target: 'sha256:00',
  actor: { id: 'c', session: 's2', started_by: 'h', make: { vendor: 'b', family: 'y' } },
  worker: { id: 'w', session: 's1', make: { vendor: 'a', family: 'x' } },
  brief: { issued_by: 'kernel', content: 'sha256:01' },
  given: [{ role: 'work', content: 'sha256:02' }],
  fresh_context: true,
  transcript: 'sha256:03',
});
const attest = (rec, covers) => {
  const fields = {};
  for (const name of covers) fields[name] = rec[name];
  const mac = crypto.createHmac('sha256', Buffer.from(KEY, 'hex')).update(canonicalize(JSON.stringify({ covers, fields })).canonical).digest('hex');
  return { ...rec, attestation: { harness: 'h', key: 'h', covers, mac } };
};
const ALL = ['actor', 'worker', 'brief', 'given', 'fresh_context', 'transcript'];

test('acts: a claim alone earns helper, a vouched record earns its level', () => {
  assert.deepEqual(acts.gradeAct(record(), policy), { claims: 'apart', level: 'helper', source: 'declared' });
  assert.deepEqual(acts.gradeAct(attest(record(), ALL), policy), { claims: 'apart', level: 'helper', source: 'declared' }); // does not bind what was judged
  const bound = { ...record(), kind: 'match-check', result: 'agreed', lineage: { intent: 'i', kind: 'match-check' } };
  assert.deepEqual(acts.gradeAct(attest(bound, [...ALL, 'kind', 'lineage', 'result', 'target', 'ticket'].sort()), policy), { claims: 'apart', level: 'apart', source: 'attested' });
});

test('acts: a bad mac, an unlisted key or an uncovered field vouches for nothing', () => {
  const good = attest(record(), ALL);
  assert.equal(acts.gradeAct({ ...good, attestation: { ...good.attestation, mac: '0'.repeat(64) } }, policy).level, 'helper');
  assert.equal(acts.gradeAct({ ...good, attestation: { ...good.attestation, key: 'other' } }, policy).level, 'helper');
  assert.equal(acts.gradeAct(attest(record(), ALL.filter((name) => name !== 'transcript')), policy).level, 'helper');
});

test('acts: the worker is never separate, a missing started_by is not "started"', () => {
  const same = record();
  same.actor.id = 'w';
  assert.equal(acts.gradeAct(same, policy).claims, 'self');
  const unstarted = record();
  delete unstarted.actor.started_by;
  assert.equal(acts.gradeAct(unstarted, policy).claims, 'helper');
});

test('acts: tested needs the known items among given', () => {
  const rec = record();
  rec.known_bad = { wrong: 'sha256:w', right: 'sha256:r', supplied_by: 'owner', criterion: 'c', rejected_wrong: true, accepted_right: true };
  assert.equal(acts.factsOf(rec, policy).tested, false);
  rec.given.push({ role: 'known-wrong', content: 'sha256:w' }, { role: 'known-right', content: 'sha256:r' });
  assert.equal(acts.factsOf(rec, policy).tested, true);
  assert.equal(acts.claimedLevel(acts.factsOf(rec, policy)), 'cross-make');
});

test('core keys: sets must be sorted, the platform stays out', () => {
  const preimage = (inputs) => JSON.stringify({ obligation: 'sha256:a', kind: 'check', inputs, provider: { name: 'p', version: '1', protocol: '0.2' } });
  assert.equal(identity.coreKey(preimage({ targets: ['sha256:a', 'sha256:b'] })).core_key.startsWith('sha256:'), true);
  assert.deepEqual(identity.coreKey(preimage({ targets: ['sha256:b', 'sha256:a'] })), { refused: 'unsorted-set' });
  assert.deepEqual(identity.coreKey(preimage({ closure: ['sha256:a', 'sha256:a'] })), { refused: 'unsorted-set' });
  assert.deepEqual(identity.coreKey(preimage({ platform: {} })), { refused: 'platform-in-core-key' });
});

test('status: baseline and pairing targets are identities of their objects', () => {
  const intent = { owner: 'o', worker: 'w', children: ['b', 'a'], criteria: { c: { gate: 'hard', checked_by: ['y', 'x'] } } };
  const same = { ...intent, children: ['a', 'b'], criteria: { c: { gate: 'hard', checked_by: ['x', 'y'] } } };
  assert.equal(status.baselineOf(intent, {}), status.baselineOf(same, {}));
  assert.notEqual(status.baselineOf(intent, {}), status.baselineOf({ ...intent, owner: 'p' }, {}));
  assert.equal(status.pairingTarget('i', 'c', 'o', {}), identity.identityOf({ intent: 'i', criterion: 'c', obligation: 'o' }));
});

test('ledger: entries chain, a torn tail is dropped, damage is refused with a line number', () => {
  const first = ledger.encodeEntry({ previous: null, kind: 'evidence', body: { n: 1 } });
  const second = ledger.encodeEntry({ previous: first.identity, kind: 'act', body: { n: 2 } });
  const whole = Buffer.concat([first.line, second.line]);
  const read = ledger.readLedger(whole);
  assert.equal(read.entries.length, 2);
  assert.equal(read.torn, false);
  const torn = ledger.readLedger(whole.subarray(0, whole.length - 5));
  assert.equal(torn.entries.length, 1);
  assert.equal(torn.torn, true);
  assert.deepEqual(ledger.readLedger(Buffer.concat([second.line, first.line])), { refused: 'corrupt', at: 1 });
  assert.deepEqual(ledger.readLedger(Buffer.concat([first.line, Buffer.from('junk\n')])), { refused: 'corrupt', at: 2 });
  assert.equal(ledger.readLedger(Buffer.alloc(0)).entries.length, 0);
});

test('states: one rule for scenarios and states', () => {
  const evidenceAnswer = judgeStates({
    kind: 'evidence',
    obligations: { o: { depends_on: ['d'] } },
    states: [{ definitions: { d: 'a' }, tool: 't', records: [], running: [{ obligation: 'o', inputs: { d: 'a' }, tool: 't' }] }],
  });
  assert.deepEqual(evidenceAnswer, { results: [{ o: { status: 'unknown', pending: true } }] });
  const intentAnswer = judgeStates({
    kind: 'intent',
    policy: { exception_separation: 'apart', min_hard_gates: 1 },
    states: [{ confirmed: true, criteria: { c: { gate: 'hard', check: 'passed' }, e: { gate: 'deferred', check: 'unknown' } }, amendments: [{ by: 'worker' }] }],
  });
  assert.deepEqual(intentAnswer, { results: [{ status: 'delivered', amendments: [{ takes_effect: false, level: 'self' }] }] });
});

test('status: the level shown is the weakest criterion, an exception counts only from the owner at the floor', () => {
  const pre = (target) => ({ obligation: 'sha256:a', kind: 'check', inputs: { targets: [target] }, provider: { name: 'p', version: '1', protocol: '0.2' } });
  const self = { writer: 'k', platform: 'p1' };
  const evidenceBody = (name, preimage, extra) => ({
    obligation: name, preimage, core_key: identity.identityOf(preimage), platform: 'p1', verdict: 'passed', writer: 'k', ...extra,
  });
  const scenario = {
    self,
    policy: { min_hard_gates: 1, required: [], trusted_writers: [], floors: { 'grant-amendment': 'helper' }, attestors: {}, makes: [] },
    obligations: { a: { preimage: pre('sha256:1') }, b: { preimage: pre('sha256:2') } },
    intents: { i: { owner: 'o', worker: 'w', children: [], criteria: { c1: { gate: 'hard', checked_by: ['a'] }, c2: { gate: 'soft', checked_by: ['b'] } } } },
    steps: [
      { do: { append: { kind: 'evidence', body: evidenceBody('a', pre('sha256:1'), { level: 'proven' }) } } },
      { do: { append: { kind: 'evidence', body: evidenceBody('b', pre('sha256:2'), { level: 'bounded' }) } } },
      { do: { append: { kind: 'evidence', body: evidenceBody('b', pre('sha256:2'), {}) } } },
    ],
  };
  const results = status.runScenario(scenario);
  assert.deepEqual(results[0].intents.i.shown, { level: 'none', weakest_criterion: 'c2' });
  assert.deepEqual(results[1].intents.i.shown, { level: 'bounded', weakest_criterion: 'c2' });
  assert.deepEqual(results[2].intents.i.shown, { level: 'bounded', weakest_criterion: 'c2' }); // the strongest record counts
  assert.deepEqual(results[2].intents.i.exceptions, { counted: 0, below_floor: 0, records: [] });
});

test('status validates each ledger record once per report', () => {
  const provider = { name: 'p', version: '1', protocol: '0.2' };
  const preimage = { obligation: 'sha256:a', kind: 'check', inputs: {}, provider };
  let reads = 0;
  const accepted = {
    obligation: 'a', platform: 'p1', verdict: 'passed', writer: 'k', core_key: identity.identityOf(preimage),
    preimage: { ...preimage, get provider() { reads += 1; return provider; } },
  };
  const wrongKey = { ...accepted, preimage: { ...preimage, obligation: 'sha256:other' }, verdict: 'failed' };
  const entries = [accepted, wrongKey].map((body) => ({ kind: 'evidence', body }));
  const details = { preimage };
  const state = { obligations: { a: details }, intents: {}, policy: { required: [], trusted_writers: [] },
    self: { writer: 'k', platform: 'p1' } };

  const single = status.report(state, entries);
  const readsForOneObligation = reads;
  reads = 0;
  const many = status.report({ ...state, obligations: { a: details, b: details, c: details } }, entries);
  assert.ok(readsForOneObligation > 0 && readsForOneObligation <= 2); // hash and check the encoding
  assert.equal(reads, readsForOneObligation);
  assert.equal(single.rejected, 1);
  assert.equal(many.rejected, 1);
  assert.deepEqual(many.obligations, {
    a: { status: 'passed', reach: 'not-stated', strength: [], trusted_base: { items: [], stated: false }, isolation: 'none', non_vacuous: 'none-planted' },
    b: { status: 'unknown', reason: 'never-run', non_vacuous: 'none-planted' },
    c: { status: 'unknown', reason: 'never-run', non_vacuous: 'none-planted' },
  });
});

test('status final-only mode validates retained evidence only once', () => {
  const provider = { name: 'p', version: '1', protocol: '0.2' };
  const preimage = { obligation: 'sha256:a', kind: 'check', inputs: {}, provider };
  let reads = 0;
  const body = {
    obligation: 'a', platform: 'p1', verdict: 'passed', writer: 'k', core_key: identity.identityOf(preimage),
    preimage: { ...preimage, get provider() { reads += 1; return provider; } },
  };
  const accepted = { do: { append: { kind: 'evidence', body } } };
  const wrongKey = { ...body, preimage: { ...preimage, obligation: 'sha256:other' }, verdict: 'failed' };
  const rejected = { do: { append: { kind: 'evidence', body: wrongKey } } };
  const scenario = {
    kind: 'status', obligations: { a: { preimage } }, intents: {}, self: { writer: 'k', platform: 'p1' },
    policy: { required: [], trusted_writers: [] }, steps: [accepted, rejected, { do: {} }],
  };

  status.runScenario({ ...scenario, steps: [accepted] });
  const singleReportReads = reads;
  assert.ok(singleReportReads > 0);
  reads = 0;
  const everyReport = status.runScenario(scenario);
  assert.equal(everyReport.length, 3);
  assert.equal(everyReport[0].rejected, 0);
  assert.equal(everyReport[2].rejected, 1);
  assert.ok(reads > singleReportReads);

  reads = 0;
  assert.deepEqual(status.runScenario(scenario, { finalOnly: true }), [everyReport[2]]);
  assert.equal(reads, singleReportReads);
});

test('the safety net does not fire on any scenario of the kit', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const { runScenario } = require('./scenario');
  const written = [];
  const original = process.stderr.write;
  process.stderr.write = (text) => { written.push(String(text)); return true; };
  let count = 0;
  try {
    const base = path.join(process.env.DODONA_ROOT || path.join(__dirname, '..'), 'conformance', 'kernel');
    for (const kind of fs.readdirSync(base)) {
      if (!fs.statSync(path.join(base, kind)).isDirectory()) continue;
      for (const file of fs.readdirSync(path.join(base, kind))) {
        const scenario = JSON.parse(fs.readFileSync(path.join(base, kind, file), 'utf8'));
        // Give the kernel only what the judge gives it: each step's `do`, not what is expected.
        runScenario({ ...scenario, steps: scenario.steps.map((step) => ({ do: step.do })) });
        count += 1;
      }
    }
  } finally {
    process.stderr.write = original;
  }
  assert.ok(count > 90);
  assert.deepEqual(written, []);
});

test('the safety net fires, and says so, when a step throws', () => {
  const { runScenario } = require('./scenario');
  const written = [];
  const original = process.stderr.write;
  process.stderr.write = (text) => { written.push(String(text)); return true; };
  try {
    const poisoned = { get criterion() { throw new Error('boom'); }, to: 'soft' };
    const result = runScenario({ kind: 'intent', policy: { exception_separation: 'self', min_hard_gates: 1 },
      criteria: { c: { gate: 'hard' } }, steps: [{ do: { confirm: {} } }, { do: { edit: poisoned } }] });
    assert.equal(result.results.length, 2);
  } finally {
    process.stderr.write = original;
  }
  assert.ok(written.length > 0);
});

test('acts: a malformed record is self; the check value must bind what was judged', () => {
  assert.equal(acts.isMalformed({ actor: { id: 'a', session: 's' }, worker: { id: 'w' } }), true); // no worker session
  assert.equal(acts.isMalformed({ ...record(), fresh_context: 'yes' }), true);
  assert.equal(acts.isMalformed({ ...record(), brief: { issued_by: 'other', content: 'x' }, given: [{ role: 'other', content: 'x' }] }), false);
  assert.deepEqual(acts.gradeAct({ ...record(), transcript: 7 }, policy), { claims: 'self', level: 'self', source: 'declared' });
  const unbound = attest(record(), ALL); // covers the facts' fields but not kind, target, result, lineage
  assert.equal(acts.gradeAct(unbound, policy).level, 'helper');
  const bound = attest(record(), [...ALL, 'kind', 'lineage', 'result', 'target', 'ticket'].sort());
  assert.equal(acts.gradeAct({ ...bound, lineage: { intent: 'i', kind: 'match-check' } }, policy).level, 'helper'); // lineage not in the record when signed
});

test('acts: a key that is not even-length lowercase hex names no key; covers must be sorted', () => {
  const cover = [...ALL, 'kind', 'lineage', 'result', 'target', 'ticket'].sort();
  const rec = { ...record(), kind: 'match-check', result: 'agreed', lineage: { intent: 'i', kind: 'match-check' } };
  const good = attest(rec, cover);
  assert.equal(acts.gradeAct(good, policy).level, 'apart');
  assert.equal(acts.gradeAct(good, { ...policy, attestors: { h: 'ABCD' } }).level, 'helper');
  assert.equal(acts.gradeAct(good, { ...policy, attestors: { h: '' } }).level, 'helper');
  const shuffled = attest(rec, [...cover].reverse());
  assert.equal(acts.gradeAct(shuffled, policy).level, 'helper');
});

test('ledger: strict lines, any non-empty kind, no partial reads', () => {
  const first = ledger.encodeEntry({ previous: null, kind: 'note', body: { n: 1 } });
  assert.equal(ledger.readLedger(first.line).entries[0].kind, 'note');
  const text = first.line.toString('utf8');
  assert.deepEqual(ledger.readLedger(Buffer.from(text.replace('dodona1 ', 'dodona1  '))), { refused: 'corrupt', at: 1 });
  assert.deepEqual(ledger.readLedger(Buffer.from(text.replace('dodona1 ', 'dodona2 '))), { refused: 'corrupt', at: 1 });
  assert.deepEqual(ledger.readLedger(Buffer.from(text.replace(/ (\d+) /, (match, length) => ` 0${length} `))), { refused: 'corrupt', at: 1 });
  assert.deepEqual(ledger.readLedger(Buffer.from('\n')), { refused: 'corrupt', at: 1 });
  assert.deepEqual(ledger.readLedger(Buffer.from(`${text.replace(/[0-9a-f]{64}/, (digest) => digest.toUpperCase())}`)), { refused: 'corrupt', at: 1 });
  const nullPayload = Buffer.from(`dodona1 4 ${crypto.createHash('sha256').update('null').digest('hex')} null\n`);
  assert.deepEqual(ledger.readLedger(nullPayload), { refused: 'corrupt', at: 1 });
});

test('core keys: every set, unknown fields and a platform anywhere', () => {
  const preimage = (top, inputs) => JSON.stringify({ obligation: 'sha256:a', kind: 'check', inputs, provider: { name: 'p', version: '1', protocol: '0.2' }, ...top });
  assert.deepEqual(identity.coreKey(preimage({}, { declared: ['sha256:b', 'sha256:a'] })), { refused: 'unsorted-set' });
  assert.deepEqual(identity.coreKey(preimage({}, { mapping: ['sha256:a', 'sha256:a'] })), { refused: 'unsorted-set' });
  assert.deepEqual(identity.coreKey(preimage({ platform: null }, {})), { refused: 'platform-in-core-key' });
  assert.deepEqual(identity.coreKey(preimage({ surprise: 1 }, {})), { refused: 'unknown-field' });
});

test('a step with a value of the wrong type changes nothing', () => {
  const { runScenario } = require('./scenario');
  const same = (kind, scenario, good, bad) => {
    const a = runScenario({ kind, ...scenario, steps: [{ do: good }] }).results;
    const b = runScenario({ kind, ...scenario, steps: [{ do: good }, { do: bad }] }).results;
    assert.deepEqual(b[1].plan === undefined ? b[1] : { plan: b[1].plan }, a[0].plan === undefined ? a[0] : { plan: a[0].plan });
  };
  same('attempts', {}, { take: { as: 't1' } }, { take: { as: 0 } });
  same('plan', { granularity: 'definition', definitions: { d: { depends_on: [], file: 'f' } }, obligations: { o: { targets: ['d'] } }, start: { content: { d: 'a' }, tools: {} } },
    { run: { obligation: 'o' } }, { edit: { definition: 'd', to: -1 } });
  const evidence = { obligations: { o: { depends_on: ['d'] } }, start: { definitions: { d: 'a' }, tool: 't', backend: 'up' } };
  same('evidence', evidence, { submit: { obligation: 'o', as: 'j' } }, { submit: { obligation: 'o', as: false } });
  same('evidence', evidence, { submit: { obligation: 'o', as: 'j' } }, { edit: { definition: 'd', to: true } });
});

test('status: an evidence entry with a wrongly typed field is not a record and is not rejected', () => {
  const pre = { obligation: 'sha256:a', kind: 'check', inputs: { targets: ['sha256:1'] }, provider: { name: 'p', version: '1', protocol: '0.2' } };
  const body = (extra) => ({ obligation: 'a', preimage: pre, core_key: 'sha256:wrong', platform: 'p1', verdict: 'passed', writer: 'k', ...extra });
  const scenario = (entry) => ({ self: { writer: 'k', platform: 'p1' }, policy: { min_hard_gates: 1, required: [], trusted_writers: [], floors: {}, attestors: {}, makes: [] },
    obligations: { a: { preimage: pre } }, intents: {}, steps: [{ do: { append: { kind: 'evidence', body: entry } } }] });
  assert.equal(status.runScenario(scenario(body({}))).at(-1).rejected, 1);
  for (const wrong of [{ platform: true }, { writer: 0 }, { obligation: [] }, { core_key: null }, { preimage: 'x' }]) {
    assert.equal(status.runScenario(scenario(body(wrong))).at(-1).rejected, 0);
  }
});

test('status: an obligation named __proto__ is kept as its own name in the report', () => {
  const { plain } = require('./plain');
  const { runScenario } = require('./scenario');
  const name = '__proto__';
  const pre = { obligation: 'sha256:a', kind: 'check', inputs: { targets: ['sha256:1'] }, provider: { name: 'p', version: '1', protocol: '0.2' } };
  const scenario = {
    kind: 'status',
    self: { writer: 'k', platform: 'p1' },
    policy: { min_hard_gates: 1, required: [], trusted_writers: [], floors: {}, attestors: {}, makes: [] },
    // A computed key: a literal `__proto__:` would set the prototype and define nothing.
    obligations: { [name]: { preimage: pre } },
    intents: { i: { owner: 'o', worker: 'w', children: [], criteria: { c: { gate: 'hard', checked_by: [name] } } } },
    steps: [{ do: { append: { kind: 'evidence', body: { obligation: name, preimage: pre, core_key: identity.identityOf(pre), platform: 'p1', verdict: 'passed', writer: 'k' } } } }],
  };
  // Written out and read back as the status command reads what it judged.
  const read = strictJson.read(JSON.stringify(scenario));
  assert.equal(read.refused, undefined);
  const last = runScenario(plain(read.value)).results.at(-1);
  assert.ok(Object.hasOwn(last.obligations, name));
  assert.equal(JSON.stringify(last.obligations), '{"__proto__":{"status":"passed","reach":"not-stated","strength":[],"trusted_base":{"items":[],"stated":false},"isolation":"none","non_vacuous":"none-planted"}}');
  assert.deepEqual(last.intents.i.score, { met: 1, of: 1 });
  assert.equal(last.intents.i.shown.level, 'asserted');
});

test('evidence: the reason is the attempt asked for last, not the one that ended last', () => {
  const steps = [
    { submit: { obligation: 'o', as: 'j1' } }, { backend: { to: 'down' } }, { submit: { obligation: 'o', as: 'j2' } },
    { lose: { run: 'j1' } }, { backend: { to: 'up' } }, { submit: { obligation: 'o', as: 'j3' } }, { lose: { run: 'j3' } },
  ];
  const scenario = { obligations: { o: { depends_on: ['d'] } }, start: { definitions: { d: 'a' }, tool: 't', backend: 'up' }, steps: steps.map((step) => ({ do: step })) };
  assert.deepEqual(evidence.runScenario(scenario).map((result) => result.o.reason),
    ['pending', 'pending', 'pending', 'unavailable', 'unavailable', 'pending', 'error']);
});

// The host: reading provider messages, the rules of a check, and a session and a check
// held with providers and an executor written here in JavaScript, so no other language
// is needed to run these tests.

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { parseLine } = require('./wire');
const hostRules = require('./host-rules');
const { parseArguments, manifestProblem: sessionManifestProblem, ECHO: SESSION_ECHO } = require('./session');
const { runKey, reportEnding } = require('./check');

const sha = (text) => `sha256:${crypto.createHash('sha256').update(text).digest('hex')}`;

test('strict reading reads any depth whole, and judges depth after every other problem', () => {
  assert.deepEqual(strictJson.read('['.repeat(65) + ']'.repeat(65), { maxDepth: 64 }), { refused: 'too-deep' });
  assert.ok(strictJson.read('['.repeat(64) + ']'.repeat(64), { maxDepth: 64 }).value !== undefined);
  assert.deepEqual(strictJson.read('['.repeat(1000000) + ']'.repeat(1000000), { maxDepth: 64 }), { refused: 'too-deep' });
  assert.deepEqual(strictJson.read('['.repeat(100000), { maxDepth: 64 }), { refused: 'not-json' });
  assert.deepEqual(strictJson.read(`{"a":${'['.repeat(70)}${']'.repeat(70)},"a":1}`, { maxDepth: 64 }), { refused: 'duplicate-key' });
  assert.deepEqual(strictJson.read(`{"a":[[{"b":1.5}]]}`, { maxDepth: 64 }), { refused: 'not-an-integer' });
  assert.ok(strictJson.read('['.repeat(65) + ']'.repeat(65)).value !== undefined);
});

test('a line is read in the order the contract gives', () => {
  const line = (text) => Buffer.from(text, 'utf8');
  assert.deepEqual(parseLine(line('{"type":"x"}\r'), false), { reason: 'framing' });
  assert.deepEqual(parseLine(Buffer.concat([Buffer.from([0xef, 0xbb, 0xbf]), line('{"type":"x"}')]), false), { reason: 'framing' });
  assert.deepEqual(parseLine(Buffer.from([0x7b, 0xff, 0x7d]), false), { reason: 'encoding' });
  assert.deepEqual(parseLine(line('[1]'), false), { reason: 'malformed' });
  assert.deepEqual(parseLine(line('{"type":1}'), false), { reason: 'malformed' });
  assert.deepEqual(parseLine(line('not json'), true), { reason: 'malformed' });
  assert.deepEqual(parseLine(line('{"type":"x","type":"y"}'), true), { reason: 'duplicate-key' });
  assert.deepEqual(parseLine(line('{"type":"x","n":1.0}'), true), { reason: 'not-an-integer' });
  assert.deepEqual(parseLine(line(`{"type":"x","v":${'['.repeat(64)}${']'.repeat(64)}}`), true), { reason: 'too-deep' });
  assert.deepEqual(parseLine(line('{"type":"x","b":{"c":[{"d":1,"d":2}]}}'), true), { reason: 'duplicate-key' });
  assert.deepEqual(parseLine(line('{"type":"x","n":9007199254740992}'), true), { reason: 'not-an-integer' });
  assert.deepEqual(parseLine(line('{"type":"x","s":"\\ud800"}'), true), { reason: 'encoding' });
  assert.deepEqual(parseLine(line(`{"type":"x","v":${'['.repeat(64)}${']'.repeat(64)},"type":"y"}`), true), { reason: 'duplicate-key' });
  assert.deepEqual(parseLine(line('{"type":"x","type":"y","n":1.5}'), false), { message: { type: 'y', n: 1.5 } });
  assert.deepEqual(parseLine(line('{"type":"x","n":7}'), true), { message: { type: 'x', n: 7 } });
});

const PLATFORM = { os: 'linux', arch: 'aarch64', libc: 'gnu' };
const A = { path: 'a.txt', identity: sha('a\n') };

function aCheck(changes = {}) {
  return {
    platform: PLATFORM, declared: new Set(['checker']), given: new Map([['checker', `sha256:${'c'.repeat(64)}`]]),
    inputs: new Map([['a.txt', A.identity]]), named: ['a.txt'], runs: 0,
    ceiling: { class: 'test', rank: 'bounded' }, isRegularFile: () => true, identityOf: () => null, ...changes,
  };
}

function aRun(changes = {}) {
  return {
    program: { tool: 'checker', path: 'bin/checker' }, args: ['--lib', '${tool:checker}/lib/rules.jar', 'a.txt'],
    inputs: [A], outputs: [], limits: { wall_ms: 1000, output_bytes: 1000 }, platform: PLATFORM,
    tools: [{ name: 'checker', digest: `sha256:${'c'.repeat(64)}` }], cwd: 'work', ...changes,
  };
}

test('a run that keeps every rule is accepted, and each rule refuses with its reason', () => {
  assert.equal(hostRules.runProblem(aRun(), aCheck()), null);
  assert.equal(hostRules.runProblem(aRun(), aCheck({ runs: 8 })), 'too-many-runs');
  assert.equal(hostRules.runProblem(aRun(), aCheck({ runs: 7 })), null);
  for (const broken of [{ args: 'a.txt' }, { inputs: {} }, { outputs: undefined }, { tools: [{ name: 'checker' }] }, { program: { tool: 'checker' } },
    { platform: 'linux' }, { cwd: 7 }, { limits: { wall_ms: '1' } }]) {
    assert.equal(hostRules.runProblem(aRun(broken), aCheck()), 'bad-description', JSON.stringify(broken));
  }
  assert.equal(hostRules.runProblem(null, aCheck()), 'bad-description');
  assert.equal(hostRules.runProblem(aRun({ platform: { os: 'linux', arch: 'aarch64' } }), aCheck()), 'platform-mismatch');
  assert.equal(hostRules.runProblem(aRun({ args: ['${tool:checker}/a:${tool:shell}/b'] }), aCheck()), 'undeclared-tool');
  assert.equal(hostRules.runProblem(aRun(), aCheck({ declared: new Set(['checker', 'shell']), given: new Map() })), 'tool-not-in-key');
  assert.equal(hostRules.runProblem(aRun({ tools: [{ name: 'checker', digest: 'sha256:x' }] }), aCheck()), 'tool-digest-mismatch');
  assert.equal(hostRules.runProblem(aRun({ tools: [] }), aCheck()), 'tool-not-in-run');
  assert.equal(hostRules.runProblem(aRun({ program: { tool: 'checker', path: 'bin/../x' } }), aCheck()), 'bad-path');
  assert.equal(hostRules.runProblem(aRun({ cwd: 'CON' }), aCheck()), 'bad-path');
  assert.equal(hostRules.runProblem(aRun({ args: ['-o%TEMP%', 'a.txt'] }), aCheck()), 'bad-path');
  assert.equal(hostRules.runProblem(aRun({ args: ['${tool:checker}/lib/x=/etc/passwd', 'a.txt'] }), aCheck()), 'bad-path');
  assert.equal(hostRules.runProblem(aRun({ args: ['café', 'a.txt'] }), aCheck()), 'bad-path');
  assert.equal(hostRules.runProblem(aRun({ env: { A: 'b' } }), aCheck()), 'env-not-allowed');
  assert.equal(hostRules.runProblem(aRun({ env: {} }), aCheck()), 'env-not-allowed');
  assert.equal(hostRules.runProblem(aRun({ env: null }), aCheck()), 'env-not-allowed');
  assert.equal(hostRules.runProblem(aRun({ outputs: [{ path: 'a.txt' }] }), aCheck()), 'output-overwrites-input');
  assert.equal(hostRules.runProblem(aRun({ outputs: [{ path: 'A.Txt' }] }), aCheck()), 'output-overwrites-input');
  assert.equal(hostRules.runProblem(aRun({ outputs: [{ path: 'B.TXT' }] }), aCheck({ inputs: new Map([['a.txt', A.identity], ['b.txt', A.identity]]) })), 'output-overwrites-input');
  assert.equal(hostRules.runProblem(aRun({ outputs: [{ path: 'out.txt' }] }), aCheck()), null);
  assert.equal(hostRules.runProblem(aRun({ inputs: [A, { path: 'b.txt', identity: A.identity }] }), aCheck()), 'input-not-in-key');
  assert.equal(hostRules.runProblem(aRun({ inputs: [{ path: 'a.txt', identity: sha('b') }] }), aCheck()), 'identity-mismatch');
  assert.equal(hostRules.runProblem(aRun({ args: ['a.txt\u0000x'] }), aCheck()), 'bad-arguments');
  assert.equal(hostRules.runProblem(aRun({ args: [1] }), aCheck()), 'bad-arguments');
  assert.equal(hostRules.runProblem(aRun({ args: ['-I${tool:checker}/x\u0000', 'a.txt'] }), aCheck()), 'bad-arguments');
  assert.equal(hostRules.runProblem(aRun({ inputs: [], args: [] }), aCheck()), 'missing-input');
});

test('every tool an argument names is found, with or without a file after it', () => {
  assert.deepEqual(hostRules.toolsNamed({ program: { tool: 'p' }, args: ['${tool:a}', 'x${tool:b}/f:${tool:c}/g', 7] }), ['p', 'a', 'b', 'c']);
  assert.deepEqual(hostRules.toolsNamed({ program: { tool: 'p' }, args: [] }), ['p']);
});

test('a final is checked in the contract order', () => {
  const ran = aCheck({ runs: 1 });
  const passed = { verdict: 'passed', strength: { class: 'test', rank: 'bounded' } };
  assert.equal(hostRules.finalProblem(passed, ran), null);
  assert.equal(hostRules.finalProblem({ ...passed, strength: { class: 'test', rank: 'sampled' } }, ran), null);
  assert.equal(hostRules.finalProblem('passed', ran), 'bad-final');
  assert.equal(hostRules.finalProblem({ ...passed, attachments: { path: 'e.txt' } }, ran), 'bad-final');
  assert.equal(hostRules.finalProblem({ ...passed, attachments: [{ path: 'e.txt' }] }, ran), 'bad-final');
  assert.equal(hostRules.finalProblem({ ...passed, attachments: [{ path: '../x', identity: 'sha256:0' }] }, ran), 'bad-path');
  assert.equal(hostRules.finalProblem({ ...passed, attachments: [{ path: 'e.txt', identity: 'sha256:0' }] }, aCheck({ runs: 1, isRegularFile: () => false })), 'bad-path');
  assert.equal(hostRules.finalProblem({ ...passed, attachments: [{ path: 'e.txt', identity: 'sha256:0' }] }, ran), 'identity-mismatch');
  assert.equal(hostRules.finalProblem({ ...passed, attachments: [{ path: 'e.txt', identity: 'sha256:0' }] }, aCheck({ runs: 1, identityOf: () => 'sha256:0' })), null);
  assert.equal(hostRules.finalProblem({ verdict: 'unavailable' }, ran), 'bad-verdict');
  assert.equal(hostRules.finalProblem({ verdict: 'unsupported' }, aCheck()), null);
  assert.equal(hostRules.finalProblem({ verdict: 'error' }, aCheck()), null);
  assert.equal(hostRules.finalProblem(passed, aCheck()), 'verdict-without-run');
  assert.equal(hostRules.finalProblem({ verdict: 'failed', strength: { class: 'test', rank: 'exhaustive' } }, ran), 'strength-above-ceiling');
  assert.equal(hostRules.finalProblem({ verdict: 'passed' }, ran), 'strength-above-ceiling');
  assert.equal(hostRules.finalProblem(passed, aCheck({ runs: 1, ceiling: null })), 'strength-above-ceiling');
  assert.equal(hostRules.finalProblem({ verdict: 'failed', strength: { class: 'proof', rank: 'bounded' } }, ran), 'strength-class-mismatch');
  assert.equal(hostRules.finalProblem({ verdict: 'passed', strength: { rank: 'bounded' } }, ran), 'strength-class-mismatch');
});

test('a report ends the check unless the run exited as described', async () => {
  const run = aRun();
  const report = { end: 'exited', platform: PLATFORM, tools_ran: run.tools };
  assert.equal(await reportEnding(report, run), null);
  assert.deepEqual(await reportEnding(null, run), { verdict: 'error', reason: 'run-report-mismatch' });
  assert.deepEqual(await reportEnding({ ...report, end: 'cancelled' }, run), { verdict: 'error', reason: 'cancelled' });
  assert.deepEqual(await reportEnding({ ...report, end: 'unavailable' }, run), { verdict: 'unavailable', reason: 'executor-unavailable' });
  assert.deepEqual(await reportEnding({ ...report, platform: { os: 'linux', arch: 'aarch64' } }, run), { verdict: 'error', reason: 'run-report-mismatch' });
  assert.deepEqual(await reportEnding({ ...report, tools_ran: [] }, run), { verdict: 'error', reason: 'run-report-mismatch' });
});

test('each run has its own key, which includes its number', () => {
  const description = aRun();
  assert.notEqual(runKey('sha256:c', 1, description), runKey('sha256:c', 2, description));
  assert.equal(runKey('sha256:c', 1, description), identity.identityOf({ check: 'sha256:c', run: 1, description: identity.identityOf(description) }));
});

test('the session command takes the limits and the provider as the contract gives them', () => {
  assert.deepEqual(parseArguments(['--deadline-ms', '5', '--max-line', '6', '--max-log', '7', '--', 'p', '--x']),
    { deadlineMs: 5, maxLine: 6, maxLog: 7, provider: ['p', '--x'] });
  assert.equal(parseArguments(['--deadline-ms', '5', '--max-line', '6', '--', 'p']), null);
  assert.equal(parseArguments(['--deadline-ms', '5', '--max-line', '6', '--max-log', '7', '--']), null);
});

// A provider and an executor in JavaScript, started with the Node that runs the tests.
const PROVIDER = `
const rl = require('node:readline').createInterface({ input: process.stdin });
const mode = process.argv[1];
const send = (m, end = '\\n') => process.stdout.write(JSON.stringify(m) + end);
let start;
rl.on('line', (text) => {
  const m = JSON.parse(text);
  if (m.type === 'hello') {
    send({ type: 'manifest', echo: m.echo, manifest: { protocol: '0.2', capabilities: [{ capability: 'obligation.check', strength: { class: 'test', rank: 'bounded' } }], tools: [{ name: 'checker' }], trusted_base: [] } }, mode === 'cr' ? '\\r\\n' : '\\n');
  } else if (m.type === 'request' && m.capability === 'decision.index') {
    send({ type: 'result', id: m.id, capability: m.capability, body: { decisions: [] } });
  } else if (m.type === 'request' && m.body.op === 'start') {
    start = m.body;
    send({ type: 'result', id: m.id, capability: m.capability, body: { next: { program: { tool: 'checker', path: 'bin/c' }, args: ['a.txt'],
      inputs: start.inputs, outputs: [], limits: { wall_ms: 1000, output_bytes: 10 }, platform: start.platform,
      tools: start.tools.map((t) => ({ name: t.name, digest: t.digest })) } } });
  } else if (m.type === 'request') {
    send({ type: 'result', id: m.id, capability: m.capability, body: { final: { verdict: m.body.report.exit_status === 0 ? 'passed' : 'failed', strength: { class: 'test', rank: 'bounded' } } } });
  } else if (m.type === 'shutdown') {
    process.exit(0);
  }
});`;

const EXECUTOR = `
let text = '';
process.stdin.on('data', (d) => { text += d; });
process.stdin.on('end', () => {
  const asked = JSON.parse(text);
  process.stdout.write(JSON.stringify({ handle: 'h', end: 'exited', exit_status: Number(process.argv[1]), platform: asked.run.platform,
    isolation: 'best-effort', outputs: [], tools_ran: asked.run.tools, captured_output: { path: 'a.txt', identity: asked.run.inputs[0].identity } }) + '\\n');
});`;

const KERNEL = path.join(__dirname, 'dodona-kernel2.js');

// The host answers with one JSON object and status 0. Anything else is the
// host failing — a throw ends it with status 2, the cause on stderr and
// empty stdout — and the failure must name that cause instead of surfacing
// as a JSON parse error that hides it (#200).
function hostAnswer(run) {
  assert.equal(run.status, 0,
    `host exited with status ${run.status}${run.signal ? ` (signal ${run.signal})` : ''}: ${run.stderr}`);
  return JSON.parse(run.stdout);
}

test('a host failure is reported with its status and stderr, not as a JSON error', () => {
  assert.throws(
    () => hostAnswer({ status: 2, signal: null, stdout: '', stderr: 'error: boom\n' }),
    /status 2: error: boom/);
  assert.deepEqual(
    hostAnswer({ status: 0, signal: null, stdout: '{"outcome":"ok"}\n', stderr: '' }),
    { outcome: 'ok' });
});

const sessionArguments = (mode) => ['--deadline-ms', '5000', '--max-line', '65536', '--max-log', '100', '--',
  process.execPath, '-e', PROVIDER, mode];

// The tests below judge what a session and a check answer, with real providers and
// executors. On Windows a right answer also needs the process table to be read within the
// confirm bound, and a hosted machine once took longer than that and turned the first of
// them red (issue 334). So they confirm against a table that can be read (`quietTable`), the
// real one has a test of its own ("teardown: a real tree is ended"), and what an unreadable
// one does to an answer is judged by the teardown tests.
function hostSession(mode) {
  return underSystem(quietTable(), () => require('./session').runSession(sessionArguments(mode)));
}

test('a session with a provider that keeps the protocol is ok, and one carriage return ends it', async () => {
  assert.deepEqual(await hostSession('well'), { outcome: 'ok', log_bytes: 0, log_truncated: false });
  assert.equal((await hostSession('cr')).reason, 'framing');
});

async function hostCheck(exitStatus, changes = {}, answer = (asked) => underSystem(quietTable(), () => require('./check').runCheck(asked))) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-check-'));
  try {
    fs.writeFileSync(path.join(root, 'a.txt'), 'a\n');
    const asked = {
      root, provider: [process.execPath, '-e', PROVIDER, 'well'], executor: [process.execPath, '-e', EXECUTOR, String(exitStatus)],
      obligation: { binding: 'b', name: 'o', kind: 'check', specified_by: ['a.txt'], targets: ['a.txt'], expect: 'holds', config: {} },
      inputs: [A], tools: [{ name: 'checker', version: '1', digest: `sha256:${'c'.repeat(64)}` }], platform: PLATFORM, deadline_ms: 5000, ...changes,
    };
    return await answer(asked);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test('a check is taken through the provider and the executor to the provider\'s verdict', async () => {
  assert.deepEqual(await hostCheck(0), { outcome: 'verdict', verdict: 'passed', reach: 'not-stated' });
  assert.deepEqual(await hostCheck(1), { outcome: 'verdict', verdict: 'failed', reach: 'not-stated' });
  assert.deepEqual(await hostCheck(0, { inputs: [] }), { outcome: 'refused', reason: 'unknown-file' });
});

test('the session and check commands give the answers of the functions behind them', async () => {
  const session = (mode) => hostAnswer(spawnSync(process.execPath, [KERNEL, 'session', ...sessionArguments(mode)], { encoding: 'utf8' }));
  const check = (exitStatus, changes) => hostCheck(exitStatus, changes,
    (asked) => hostAnswer(spawnSync(process.execPath, [KERNEL, 'check'], { input: JSON.stringify(asked), encoding: 'utf8' })));
  // These answers stand whatever becomes of the teardown.
  assert.equal(session('cr').reason, 'framing');
  assert.deepEqual(await check(0, { inputs: [] }), { outcome: 'refused', reason: 'unknown-file' });
  // These also need the teardown confirmed. A command reads the real table and takes no
  // stand-in, so on Windows they are left to the provider and check judges.
  if (process.platform === 'win32') return;
  assert.deepEqual(session('well'), { outcome: 'ok', log_bytes: 0, log_truncated: false });
  assert.deepEqual(await check(0), { outcome: 'verdict', verdict: 'passed', reach: 'not-stated' });
  assert.deepEqual(await check(1), { outcome: 'verdict', verdict: 'failed', reach: 'not-stated' });
});

test('the host\'s own input and a checking manifest have their shapes', () => {
  const good = { root: 'r', provider: ['p'], executor: ['e'], obligation: { kind: 'check', specified_by: ['a'], targets: [] }, inputs: [A],
    tools: [{ name: 'checker', digest: 'd' }], platform: PLATFORM, deadline_ms: 1 };
  assert.equal(hostRules.inputProblem(good), null);
  for (const broken of [{ root: 1 }, { provider: [] }, { executor: [1] }, { obligation: { kind: 'check', specified_by: ['a'] } }, { inputs: [{ path: 'a' }] },
    { tools: [{ name: 'c' }] }, { platform: [] }, { deadline_ms: 0 }, { deadline_ms: 1.5 }]) {
    assert.equal(hostRules.inputProblem({ ...good, ...broken }), 'bad-input', JSON.stringify(broken));
  }
  const manifest = { protocol: '0.2', capabilities: [{ capability: 'obligation.check', strength: { class: 'test', rank: 'bounded' } }], tools: [{ name: 'checker' }], trusted_base: ['t'] };
  assert.equal(hostRules.manifestProblem(manifest), null);
  assert.equal(hostRules.manifestProblem({ ...manifest, capabilities: [{ capability: 'obligation.check' }] }), null);
  // A manifest naming a version hello did not offer is refused (issue 335),
  // in a check and in a decision.index session alike.
  assert.equal(sessionManifestProblem({ type: 'manifest', echo: SESSION_ECHO, manifest: { protocol: '0.2' } }), null);
  assert.equal(sessionManifestProblem({ type: 'manifest', echo: SESSION_ECHO, manifest: { protocol: '0.3' } }), 'bad-manifest');
  assert.equal(sessionManifestProblem({ type: 'manifest', echo: SESSION_ECHO, manifest: {} }), 'bad-manifest');
  for (const broken of [{ protocol: '0.3' }, { protocol: undefined }, { capabilities: {} }, { capabilities: ['obligation.check'] }, { capabilities: [{ capability: 'x' }, { capability: 'x' }] },
    { capabilities: [{ capability: 'obligation.check', strength: { class: 'test', rank: 'certain' } }] },
    { capabilities: [{ capability: 'obligation.check', strength: { rank: 'bounded' } }] },
    { capabilities: [...manifest.capabilities, { capability: 'conformance.check', strength: { class: 'test', rank: 'certain' } }] },
    { capabilities: [{ capability: 'conformance.check', strength: null }] },
    { tools: ['checker'] }, { tools: [{ name: 'a/b' }] }, { tools: undefined },
    { trusted_base: undefined }, { trusted_base: null }, { trusted_base: 't' }, { trusted_base: ['t', 1] }, { trusted_base: [''] }]) {
    assert.equal(hostRules.manifestProblem({ ...manifest, ...broken }), 'bad-manifest', JSON.stringify(broken));
  }
});

test('an obligation names its files in lists that fit its kind (decision 0100)', () => {
  const asked = (obligation) => hostRules.inputProblem({ root: 'r', provider: ['p'], executor: ['e'], obligation, inputs: [A],
    tools: [{ name: 'checker', digest: 'd' }], platform: PLATFORM, deadline_ms: 1 });
  const check = { kind: 'check', specified_by: ['a', 'b'], targets: ['b', 'c'] }; // an ordinary check may name one file on both sides
  const compares = { kind: 'conformance', specified_by: ['a'], mapping: ['b'], targets: ['c', 'd'] };
  for (const right of [check, { ...check, kind: 'specification' }, { ...check, specified_by: [], targets: [] }, compares]) assert.equal(asked(right), null, JSON.stringify(right));
  assert.deepEqual(hostRules.namedFiles(compares), ['a', 'b', 'c', 'd']);
  const refused = [
    ...['build', 'unknown', 'constructor', undefined].map((kind) => [{ ...check, kind }, null]),
    [{ ...check, mapping: ['a'] }, null], [{ ...check, mapping: undefined }, null],
    [{ ...compares, mapping: [] }, null], [{ ...compares, mapping: 'b' }, null], [{ ...compares, mapping: ['b', 1] }, null], [{ kind: 'conformance', specified_by: ['a'], targets: ['c'] }, null],
    ...[check, compares].flatMap((good) => ['specified_by', 'targets'].flatMap((role) => [['y', 'x'], ['x', 'x'], ['w', 'z', 'x', 'a']]
      .map((files) => [{ ...good, [role]: files }, `\`${role}\` is not sorted, or holds a file twice: x is the first out of place`]))),
    [{ ...compares, mapping: ['y', 'x'] }, '`mapping` is not sorted, or holds a file twice: x is the first out of place'],
    // Sorted by code point, and not by UTF-16.
    [{ ...compares, specified_by: ['\u{e000}', '\u{10000}'] }, '`specified_by` is not sorted, or holds a file twice: \u{10000} is the first out of place'],
    [{ ...compares, specified_by: [] }, '`specified_by` holds no file'], [{ ...compares, targets: [] }, '`targets` holds no file'],
    [{ ...compares, mapping: ['a', 'b'] }, '`specified_by` and `mapping` both hold a'], [{ ...compares, targets: ['a', 'c'] }, '`specified_by` and `targets` both hold a'],
    [{ ...compares, targets: ['b', 'c'] }, '`mapping` and `targets` both hold b'],
  ];
  for (const [obligation, fault] of refused) {
    assert.equal(asked(obligation), 'bad-input', JSON.stringify(obligation));
    if (fault === null) assert.ok(!['check', 'conformance'].includes(obligation.kind) || !hostRules.mappingFitsTheKind(obligation), JSON.stringify(obligation));
    else assert.equal(hostRules.faultOfLists(obligation), fault);
  }
});

test('a report is read strictly, as one line', () => {
  const { readReport, executorWait } = require('./check');
  assert.deepEqual(readReport(Buffer.from('{"end":"exited","exit_status":0}\n')), { end: 'exited', exit_status: 0 });
  assert.equal(readReport(Buffer.from('{"end":"exited","exit_status":0.0}\n')), null);
  assert.equal(readReport(Buffer.from('{"end":"exited","end":"exited"}\n')), null);
  assert.equal(readReport(Buffer.from('{"end":"exited"}\r\n')), null);
  assert.equal(readReport(Buffer.from('{"end":"exited"}')), null);
  assert.equal(readReport(Buffer.from('\n{"end":"exited"}\n')), null);
  assert.deepEqual(readReport(Buffer.from('{"end":"exited"}\nanything after\n')), { end: 'exited' });
  assert.equal(readReport(Buffer.from('')), null);
  assert.equal(readReport(Buffer.from('[]')), null);
  assert.equal(executorWait({ limits: { wall_ms: 2147483648 } }), 24 * 60 * 60 * 1000);
  assert.equal(executorWait({ limits: { wall_ms: 1000 } }), 61000);
  assert.equal(executorWait({}), 24 * 60 * 60 * 1000);
});

test('an attachment is a regular file reached through no link', { skip: process.platform === 'win32' }, () => {
  const { isRegularFile } = require('./check');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-attach-'));
  try {
    fs.mkdirSync(path.join(root, 'd'));
    fs.writeFileSync(path.join(root, 'd', 'f.txt'), 'x');
    fs.symlinkSync(path.join(root, 'd'), path.join(root, 'link'));
    fs.symlinkSync(path.join(root, 'd', 'f.txt'), path.join(root, 'flink'));
    assert.equal(isRegularFile(root, 'd/f.txt'), true);
    assert.equal(isRegularFile(root, 'link/f.txt'), false);
    assert.equal(isRegularFile(root, 'flink'), false);
    assert.equal(isRegularFile(root, 'd'), false);
    assert.equal(isRegularFile(root, 'missing'), false);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('the processes below a command are found through parents that have gone, never through a reused id', () => {
  const { below } = require('./processes');
  const e = (pid, parent, created) => ({ pid, parent, created: BigInt(created) });
  const pids = (found) => found.map((entry) => entry.pid);
  // 10 is the command, started at 100; 11 and 12 below it; 13 belongs to someone else.
  const table = [e(11, 10, 110), e(12, 11, 120), e(13, 99, 50)];
  assert.deepEqual(pids(below(table, 10, 100n, true)), [11, 12]);
  // A process created before the command cannot be below it, whatever parent id it names.
  assert.deepEqual(pids(below([e(14, 10, 90)], 10, 100n, false)), []);
  // The command has exited and its id was taken at 200 by 10': what 10' started is not the command's.
  assert.deepEqual(pids(below([e(10, 5, 200), e(11, 10, 110), e(15, 10, 210), e(16, 15, 220)], 10, 100n, true)), [11]);
});

// Decision 0051, issue 200: ending first, one bound for confirming, and `teardown` in
// place of a crash. On Windows the second kernel ends a tree from the process table; no
// kit case can make that teardown fail without a fault input, which the decision forbids,
// so these tests replace the system processes.js confirms against (`useSystem`) with a
// world they script. Nothing here reaches a real process but the providers and executors
// the session and check tests start themselves, which their fake system ends for real.

// A scripted Windows: `procs` maps an id to { parent, created (in milliseconds of the fake
// clock) }; `calls` logs what the teardown did, in order. Ending a tree takes the process
// and everything below it as the world is at that moment, as `taskkill /T` is documented
// to (an assumption about the real command, not observed here). Each read of the table
// costs `readMs` of the fake clock, runs `beforeRead` (the world changing while the read
// stalls) and gives `failure` instead of a table when one is set. A process in `stays`
// cannot be ended. A teardown that runs on past `boundMs` plus three reads is stopped
// with an error, so that a teardown without a bound fails a test instead of hanging it.
function scriptedWindows({ procs, readMs = 1000, failure = null, stays = [], beforeRead = () => {}, boundMs = 60000 }) {
  const world = new Map(Object.entries(procs).map(([pid, entry]) => [Number(pid), entry]));
  const calls = [];
  const reads = [];
  let clock = 0;
  const step = (ms) => {
    clock += ms;
    if (clock > boundMs + 3 * readMs) throw new Error(`the teardown ran on to ${clock} ms of a ${boundMs} ms bound`);
  };
  const end = (pid) => {
    if (!stays.includes(pid)) world.delete(pid);
  };
  const system = {
    endTree(pid, limitMs) {
      calls.push(`end-tree ${pid}`);
      const doomed = new Set([pid]);
      let grew = true;
      while (grew) {
        grew = false;
        for (const [id, entry] of world) {
          if (!doomed.has(id) && doomed.has(entry.parent)) {
            doomed.add(id);
            grew = true;
          }
        }
      }
      assert.ok(limitMs > 0, 'ending has a limit of its own');
      for (const id of doomed) end(id);
    },
    kill(pid) {
      calls.push(`kill ${pid}`);
      end(pid);
    },
    readTable(limitMs) {
      calls.push('read');
      reads.push({ at: clock, limitMs });
      beforeRead(world, reads.length);
      if (failure !== null) {
        step(Math.min(readMs, limitMs));
        return failure;
      }
      if (readMs > limitMs) {
        step(limitMs);
        return { failure: 'not-read', detail: 'timed out' };
      }
      step(readMs);
      return { table: [...world].map(([pid, entry]) => ({ pid, parent: entry.parent, created: BigInt(entry.created) })) };
    },
    now: () => clock,
    pause: async (ms) => step(ms),
    // Creation times are in the same fake milliseconds, the world being older than 1000.
    fileTimeNow: () => BigInt(1000 + clock),
  };
  return { system, world, calls, reads, clock: () => clock };
}

// A child of the scripted world: 10, started at 100 and still running.
const scriptedChild = (pid = 10, startedAt = 100n) => ({ pid, startedAt, hasExited: false, exited: Promise.resolve() });

async function teardownIn(processes, scripted, child = scriptedChild()) {
  const restore = processes.useSystem(scripted.system);
  try {
    return await processes.endTree(child);
  } finally {
    restore();
  }
}

// The witnesses the planted copies below are put to. Each fails with its own message.
const ENDS_FIRST = 'the tree is ended before the table is first read';
const STAYS_IN_BOUND = 'confirming stays within its one bound';
const NO_OK_AFTER_FAILED_TEARDOWN = 'a session that was ok is not ok after a teardown that cannot be confirmed';

async function witnessEndsFirst(processes) {
  // The table cannot be read in time: the tree was still ended, first, and that is reported.
  const scripted = scriptedWindows({ procs: { 10: { parent: 1, created: 100 }, 11: { parent: 10, created: 110 } }, readMs: 90000 });
  const report = await teardownIn(processes, scripted);
  const firstRead = scripted.calls.indexOf('read');
  assert.ok(firstRead > 0 && scripted.calls.slice(0, firstRead).includes('end-tree 10') && scripted.calls.slice(0, firstRead).includes('kill 10'),
    `${ENDS_FIRST}: ${scripted.calls.join(', ')}`);
  assert.deepEqual([report.confirmed, report.why], [false, 'not-read']);
  assert.equal(scripted.world.has(11), false, 'what the child started is ended, though the table was never read');
}

async function witnessStaysInBound(processes) {
  // 11 cannot be ended: every read is given no more than what is left of one 60 s bound,
  // the reads stop when it is spent, and the survivor is reported.
  const scripted = scriptedWindows({ procs: { 10: { parent: 1, created: 100 }, 11: { parent: 10, created: 110 } }, readMs: 7000, stays: [11] });
  let report;
  try {
    report = await teardownIn(processes, scripted);
  } catch (error) {
    assert.fail(`${STAYS_IN_BOUND}: ${error.message}`);
  }
  const bound = processes.CONFIRM_BOUND_MS;
  assert.ok(scripted.reads.every((read) => read.limitMs <= bound - read.at) && scripted.clock() <= bound,
    `${STAYS_IN_BOUND}: reads ${JSON.stringify(scripted.reads)}, ended at ${scripted.clock()} ms`);
  assert.ok(scripted.reads.length >= 2, 'the table was read again after the survivor was ended');
  assert.deepEqual([report.confirmed, report.why], [false, 'survived']);
}

test('teardown: the tree is ended before the table is read, and a reader that times out is reported, not thrown', async () => {
  await witnessEndsFirst(require('./processes'));
});

test('teardown: each way the table cannot be read is reported as itself', async () => {
  const processes = require('./processes');
  for (const why of ['not-read', 'exit-status', 'empty']) {
    const scripted = scriptedWindows({ procs: { 10: { parent: 1, created: 100 } }, failure: { failure: why, detail: why } });
    const report = await teardownIn(processes, scripted);
    assert.deepEqual(report, { confirmed: false, why, detail: why });
    assert.deepEqual(scripted.calls.slice(0, 3), ['end-tree 10', 'kill 10', 'read'], why);
  }
  // The real reader tells the three apart from what its command did.
  const { windowsTable } = processes;
  const timedOut = Object.assign(new Error('spawnSync powershell.exe ETIMEDOUT'), { code: 'ETIMEDOUT' });
  assert.equal(windowsTable(5, () => ({ error: timedOut, status: null, stdout: '' })).failure, 'not-read');
  assert.equal(windowsTable(5, () => ({ error: Object.assign(new Error('ENOENT'), { code: 'ENOENT' }), status: null })).failure, 'not-read');
  assert.equal(windowsTable(5, () => ({ status: 1, stdout: '4 0 0\n' })).failure, 'exit-status');
  assert.equal(windowsTable(5, () => ({ status: 0, stdout: 'not a table\n' })).failure, 'empty');
  assert.deepEqual(windowsTable(5, () => ({ status: 0, stdout: '4 0 0\r\n10 4 133000000000000000\n' })).table,
    [{ pid: 4, parent: 0, created: 0n }, { pid: 10, parent: 4, created: 133000000000000000n }]);
  let given;
  windowsTable(1234.7, (command, args, options) => {
    given = options.timeout;
    return { status: 0, stdout: '4 0 0\n' };
  });
  assert.equal(given, 1234, 'a read is given what is left of the bound');
});

test('teardown: a survivor after the table is read again is teardown, within the one bound', async () => {
  await witnessStaysInBound(require('./processes'));
});

test('teardown: a tree that ends is confirmed, and what was started below it in the meantime is ended too', async () => {
  const processes = require('./processes');
  // 12, and 13 below it, are started from 10 while the first read stalls, after the tree
  // was ended; 99's process 20 is no one's here.
  const procs = { 10: { parent: 1, created: 100 }, 20: { parent: 99, created: 50 } };
  const scripted = scriptedWindows({
    procs,
    beforeRead: (world, n) => {
      if (n === 1) {
        world.set(12, { parent: 10, created: 120 });
        world.set(13, { parent: 12, created: 130 });
      }
    },
  });
  const report = await teardownIn(processes, scripted);
  assert.deepEqual(report, { confirmed: true });
  assert.deepEqual([...scripted.world.keys()], [20], 'only what was not started from the child is left');
});

test('teardown: a chain whose middle process has gone before the table is read', async () => {
  const processes = require('./processes');
  const { below } = processes;
  // 10 started 11, which started 12. Once 11 has gone, the table cannot link 12 to 10:
  // nothing a read shows is below 10.
  assert.deepEqual(below([{ pid: 10, parent: 1, created: 100n }, { pid: 12, parent: 11, created: 120n }], 10, 100n, false), []);
  // The middle process exits while the first read stalls. Ending first, `taskkill /T` on
  // 10 reached 12 through 11 before that; the read finds nothing left.
  const chain = () => ({ 10: { parent: 1, created: 100 }, 11: { parent: 10, created: 110 }, 12: { parent: 11, created: 120 } });
  const middleGoes = (world, n) => {
    if (n === 1) world.delete(11);
  };
  const scripted = scriptedWindows({ procs: chain(), beforeRead: middleGoes });
  assert.deepEqual(await teardownIn(processes, scripted), { confirmed: true });
  assert.equal(scripted.world.has(12), false, 'the grandchild is ended');
  // The order this rests on: read first, and the same world leaves 12 running, unseen.
  let damaged = null;
  const readFirst = require('./defects.json').unit_defects
    .find((defect) => defect.name === 'teardown: the process table is read before the tree is ended');
  plantedCopy(readFirst.file, readFirst.find, readFirst.replace, (copy) => {
    damaged = require(copy);
  });
  const late = scriptedWindows({ procs: chain(), beforeRead: middleGoes });
  await teardownIn(damaged, late);
  assert.equal(late.world.has(12), true, 'reading first loses the grandchild');
});

// A system that ends real processes as Unix does and reads its table with `readTable`: the
// sessions and checks put under it start real providers and executors, and none is left running.
function standIn(readTable) {
  const ending = (pid) => {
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
    readTable,
    now: () => performance.now(),
    pause: async () => {},
    fileTimeNow: () => require('./processes').fileTimeNow(),
  };
}

// A table that can never be read.
function unreadableTable(why = 'not-read') {
  return standIn(() => ({ failure: why, detail: `the scripted table is ${why}` }));
}

// A table with nothing in it that was started from here: every teardown is confirmed at its first read.
function quietTable() {
  return standIn(() => ({ table: [{ pid: 4, parent: 0, created: 0n }] }));
}

// What `run` gives with `system` in place of the one endTree confirms against.
async function underSystem(system, run) {
  const restore = require('./processes').useSystem(system);
  try {
    return await run();
  } finally {
    restore();
  }
}

async function sessionWith(runSession, providerArgs, deadline = '5000') {
  return runSession(['--deadline-ms', deadline, '--max-line', '65536', '--max-log', '100', '--', process.execPath, '-e', ...providerArgs]);
}

async function witnessNoOkAfterFailedTeardown(runSession) {
  const processes = require('./processes');
  const restore = processes.useSystem(unreadableTable());
  let answer;
  try {
    answer = await sessionWith(runSession, [PROVIDER, 'well']);
  } finally {
    restore();
  }
  assert.ok(answer.outcome === 'error' && answer.reason === 'teardown', `${NO_OK_AFTER_FAILED_TEARDOWN}: ${JSON.stringify(answer)}`);
}

test('teardown: a session that was ok answers teardown when its table cannot be read; another reason stands', async () => {
  const { runSession } = require('./session');
  await witnessNoOkAfterFailedTeardown(runSession);
  const processes = require('./processes');
  const restore = processes.useSystem(unreadableTable('empty'));
  try {
    assert.equal((await sessionWith(runSession, [PROVIDER, 'cr'])).reason, 'framing');
    assert.equal((await sessionWith(runSession, ["process.stdin.on('data', () => process.stdout.write('[1]\\n'))"])).reason, 'malformed');
    assert.equal((await sessionWith(runSession, ['process.stdin.resume()'], '300')).reason, 'deadline');
  } finally {
    restore();
  }
  // With a table that can be read, the same session is ok.
  assert.equal((await underSystem(quietTable(), () => sessionWith(runSession, [PROVIDER, 'well']))).outcome, 'ok');
});

test('teardown: a check whose verdict was reached is not passed after a teardown that cannot be confirmed', async () => {
  const { runCheck } = require('./check');
  const processes = require('./processes');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-teardown-'));
  try {
    fs.writeFileSync(path.join(root, 'a.txt'), 'a\n');
    const asked = (provider = 'well') => ({
      root, provider: [process.execPath, '-e', PROVIDER, provider], executor: [process.execPath, '-e', EXECUTOR, '0'],
      obligation: { binding: 'b', name: 'o', kind: 'check', specified_by: ['a.txt'], targets: ['a.txt'], expect: 'holds', config: {} },
      inputs: [A], tools: [{ name: 'checker', version: '1', digest: `sha256:${'c'.repeat(64)}` }], platform: PLATFORM, deadline_ms: 5000,
    });
    assert.deepEqual(await underSystem(quietTable(), () => runCheck(asked())), { outcome: 'verdict', verdict: 'passed', reach: 'not-stated' }, 'the control: with a table, passed');
    const restore = processes.useSystem(unreadableTable('exit-status'));
    try {
      assert.deepEqual(await runCheck(asked()), { outcome: 'verdict', verdict: 'error', reason: 'teardown' });
      // A refusal reached before the teardown stands.
      assert.deepEqual(await runCheck(asked('cr')), { outcome: 'refused', reason: 'framing' });
    } finally {
      restore();
    }
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

// A ledger writer that answers `open` with busy, or holds the lock and confirms the commit.
const LEDGER_WRITER = `
const crypto = require('node:crypto');
const mode = process.argv[1];
let buffered = '';
let opened = false;
const send = (m) => process.stdout.write(JSON.stringify(m) + '\\n');
process.stdin.on('data', (data) => {
  buffered += data;
  if (!opened && buffered.includes('\\n')) {
    opened = true;
    if (mode === 'busy') send({ type: 'busy' });
    else send({ type: 'held', snapshot: 'sha256:' + crypto.createHash('sha256').update('').digest('hex') });
  }
});
process.stdin.on('end', () => {
  if (mode !== 'busy') send({ type: 'committed' });
});`;

// Issue 255: on Windows a lock being removed refuses its name and cannot be seen. Whether the folder
// takes another file tells that apart from a folder that cannot be written.
test('ledger: a lock that is refused and unseen is held when its folder takes another file', () => {
  const { takeLock } = require('./ledger-file');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-unseen-'));
  const lock = path.join(root, 'run.ledger.lock');
  const refusing = (which) => ({
    openSync: (file, flag) => {
      if (which(file)) throw Object.assign(new Error('refused'), { code: 'EPERM' });
      return fs.openSync(file, flag);
    },
  });
  try {
    assert.deepEqual(takeLock(lock, 0, refusing((file) => file === lock)), { refused: 'locked' });
    assert.deepEqual(fs.readdirSync(root), [], 'nothing is left behind');
    assert.deepEqual(takeLock(lock, 0, refusing(() => true)), { refused: 'not-writable' });
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('teardown: a ledger writer\'s refusal stands; teardown replaces only an append it confirmed', async () => {
  const processes = require('./processes');
  const { appendRecoverable } = require('./ledger-file');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-writer-'));
  const restore = processes.useSystem(unreadableTable());
  try {
    const append = (mode) => appendRecoverable(root, 'run.ledger', [process.execPath, '-e', LEDGER_WRITER, mode], 5000,
      [{ kind: 'note', body: {} }], 100, () => null);
    assert.deepEqual(await append('busy'), { refused: 'locked' }, 'a refusal reached first stands');
    const confirmedAppend = await append('commit');
    assert.equal(confirmedAppend.refused, 'teardown');
    assert.equal(confirmedAppend.written.appended.length, 1, 'what the writer confirmed is kept');
  } finally {
    restore();
    fs.rmSync(root, { recursive: true, force: true });
  }
});

// Each place a check maps a teardown to its answer, alone (review of #232: the
// executor's and the provider's mappings covered for each other while every teardown of
// a check failed at once). The system below ends real processes as unreadableTable does,
// and confirms every teardown from a table that shows none of them, except the teardowns
// numbered in `failing` (counted from 1, in the order they happen), whose table cannot
// be read. A check's teardowns happen in this order: its executor's after each run, the
// provider's, then the output reader's.
function tableFailingAt(failing) {
  let reads = 0;
  const system = {
    ...unreadableTable(),
    readTable: () => {
      reads += 1;
      return failing.includes(reads) ? { failure: 'not-read', detail: `teardown ${reads} is scripted unreadable` }
        : { table: [{ pid: 1, parent: 0, created: 0n }] };
    },
  };
  return { system, count: () => reads };
}

// An output reader that is ready and asked nothing: the check's reports name no directory.
const IDLE_READER = "process.stdout.write('{\"type\":\"ready\"}\\n'); process.stdin.resume(); process.stdin.on('end', () => process.exit(0));";

const NO_PASS_AFTER_EXECUTOR = 'a check is not passed after its executor could not be confirmed gone';
const NO_PASS_AFTER_PROVIDER = 'a check is not passed after its provider could not be confirmed gone';
const NO_PASS_AFTER_READER = 'a check is not passed after its output reader could not be confirmed gone';
const NO_ANSWER_AFTER_SESSION_EXECUTOR = 'a session executor\'s batch is not answered after it could not be confirmed gone';

// One check with one run, its output reader idle, under `failing`: passed when every
// teardown is confirmed (the control), the answer `teardown` when one of the three is not.
async function witnessCheckTeardown(runCheck, message, failing) {
  const processes = require('./processes');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-teardown-'));
  try {
    fs.writeFileSync(path.join(root, 'a.txt'), 'a\n');
    const asked = {
      root, provider: [process.execPath, '-e', PROVIDER, 'well'], executor: [process.execPath, '-e', EXECUTOR, '0'],
      output_reader: [process.execPath, '-e', IDLE_READER],
      obligation: { binding: 'b', name: 'o', kind: 'check', specified_by: ['a.txt'], targets: ['a.txt'], expect: 'holds', config: {} },
      inputs: [A], tools: [{ name: 'checker', version: '1', digest: `sha256:${'c'.repeat(64)}` }], platform: PLATFORM, deadline_ms: 5000,
    };
    const under = async (scripted) => {
      const restore = processes.useSystem(scripted.system);
      try {
        return await runCheck(asked);
      } finally {
        restore();
      }
    };
    const control = tableFailingAt([]);
    assert.deepEqual(await under(control), { outcome: 'verdict', verdict: 'passed', reach: 'not-stated' }, 'the control: every teardown confirmed, passed');
    assert.equal(control.count(), 3, 'the executor, the provider and the reader are each ended once');
    const scripted = tableFailingAt(failing);
    const answer = await under(scripted);
    assert.deepEqual(answer, { outcome: 'verdict', verdict: 'error', reason: 'teardown' }, `${message}: ${JSON.stringify(answer)}`);
    assert.equal(scripted.count(), 3, 'every process is still ended');
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

const witnessExecutorTeardown = (module) => witnessCheckTeardown(module.runCheck, NO_PASS_AFTER_EXECUTOR, [1]);
const witnessProviderTeardown = (module) => witnessCheckTeardown(module.runCheck, NO_PASS_AFTER_PROVIDER, [2]);
const witnessReaderTeardown = (module) => witnessCheckTeardown(module.runCheck, NO_PASS_AFTER_READER, [3]);

test('teardown: a check whose executor alone cannot be confirmed gone is not passed', async () => {
  await witnessExecutorTeardown(require('./check'));
});

test('teardown: a check whose provider alone cannot be confirmed gone is not passed', async () => {
  await witnessProviderTeardown(require('./check'));
});

test('teardown: a check whose output reader alone cannot be confirmed gone is not passed', async () => {
  await witnessReaderTeardown(require('./check'));
});

// An executor on the session transport that opens and is asked nothing (a batch of no runs).
const SESSION_EXECUTOR = `
const rl = require('node:readline').createInterface({ input: process.stdin });
rl.on('line', (text) => {
  const m = JSON.parse(text);
  if (m.type === 'hello') {
    process.stdout.write(JSON.stringify({ type: 'manifest', echo: m.echo, manifest: { protocol: '0.2', name: 'e', version: '1',
      capabilities: [{ capability: 'run.submit' }], tools: [], trusted_base: [], 'x-run-submit-store': process.argv[1] } }) + '\\n');
  } else if (m.type === 'shutdown') process.exit(0);
});`;

async function witnessSessionExecutorTeardown(module) {
  const processes = require('./processes');
  const store = `sha256:${'e'.repeat(64)}`;
  const asked = { root: os.tmpdir(), executor: [process.execPath, '-e', SESSION_EXECUTOR, store], submission_executor: store, site: { deadline_ms: 5000 } };
  const journal = { read: () => [], append: async () => {} };
  const ended = { each: [] };
  assert.deepEqual(await underSystem(quietTable(), () => module.executeResumable(asked, { runs: [] }, journal, null)), ended, 'the control: confirmed, answered');
  const restore = processes.useSystem(unreadableTable());
  let answer;
  try {
    answer = await module.executeResumable(asked, { runs: [] }, journal, null);
  } finally {
    restore();
  }
  assert.deepEqual(answer, { teardown: true }, `${NO_ANSWER_AFTER_SESSION_EXECUTOR}: ${JSON.stringify(answer)}`);
}

test('teardown: an executor on the session transport not confirmed gone gives its batch teardown, whatever it answered', async () => {
  await witnessSessionExecutorTeardown(require('./resumable-executor'));
});

// A real process and one it started, both waiting for nothing, ended by `endTree`: its
// report, how long it took, and which of the two still run.
const WAITING = 'setInterval(() => {}, 1000)';
const STARTS_ONE = `const below = require('node:child_process').spawn(process.execPath, ['-e', '${WAITING}'], { stdio: 'ignore' });
process.stdout.write(below.pid + '\\n');
${WAITING};`;

function isRunning(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return error.code !== 'ESRCH';
  }
}

async function endRealTree(processes, settleMs = 5000) {
  const child = processes.start([process.execPath, '-e', STARTS_ONE], process.cwd());
  const below = await new Promise((resolve, reject) => {
    child.stdout.once('data', (data) => resolve(Number(String(data).trim())));
    child.once('exit', () => reject(new Error('the process ended before it said what it started')));
  });
  const began = performance.now();
  const report = await processes.endTree(child);
  const took = Math.round(performance.now() - began);
  // A process that was ended may stay listed until its parent, or the system in its place, has read its end.
  const until = performance.now() + settleMs;
  while ([child.pid, below].some(isRunning) && performance.now() < until) await processes.pause(50);
  const running = [child.pid, below].filter(isRunning);
  // Ended here without the code under test: a tree left running would keep this test's
  // own process waiting, and the run would show a time limit and not the failure.
  for (const pid of running) {
    try {
      process.kill(pid, 'SIGKILL');
    } catch (error) {
      if (error.code !== 'ESRCH') throw error;
    }
  }
  return { report, took, running };
}

// What is wrong with a real teardown, or null. A table that took the whole bound to read is
// the one failure to confirm that is no defect: decision 0051 asks for exactly that answer.
function realTeardownProblem({ report, took, running }, bound) {
  if (running.length > 0) return `still running after the teardown: ${running.length} of 2`;
  if (report.confirmed) return null;
  const slow = ['not-read', 'out-of-time'].includes(report.why) && took >= bound - 100;
  return slow ? null : `both are gone, but after ${took} ms the answer was ${report.why}: ${report.detail}`;
}

test('teardown: a real tree is ended, and confirmed unless reading the real table takes the whole bound', async (t) => {
  const processes = require('./processes');
  const ended = await endRealTree(processes);
  // Shown on every run: the first measurements of what decision 0051 calls a guess.
  t.diagnostic(`real teardown on ${process.platform}: ${ended.report.confirmed ? 'confirmed' : ended.report.why} after ${ended.took} ms`);
  assert.equal(realTeardownProblem(ended, processes.CONFIRM_BOUND_MS), null);
});

test('teardown: the real tree\'s judge refuses a tree left running and a table that fails at once', async () => {
  const processes = require('./processes');
  const bound = processes.CONFIRM_BOUND_MS;
  const answer = (why, took, running = []) => ({ report: { confirmed: why === null, why, detail: '' }, took, running });
  assert.equal(realTeardownProblem(answer(null, 300), bound), null);
  assert.equal(realTeardownProblem(answer('not-read', bound), bound), null);
  assert.match(realTeardownProblem(answer('not-read', 300), bound), /not-read/);
  assert.match(realTeardownProblem(answer('exit-status', bound), bound), /exit-status/);
  assert.match(realTeardownProblem(answer('survived', bound), bound), /survived/);
  assert.match(realTeardownProblem(answer(null, 300, [5]), bound), /still running/);
  // The real thing: a system that ends nothing and says that nothing is left.
  const lazy = { ...quietTable(), endTree: () => {}, kill: () => {} };
  const ended = await underSystem(lazy, () => endRealTree(processes, 100));
  assert.match(realTeardownProblem(ended, bound), /still running after the teardown: 2 of 2/);
});

// The planted defects of teardown are listed in defects.json as `unit_defects` (issue 253):
// no kit case can make a teardown fail without a fault input in a request, which decision
// 0051 forbids, so each names the teardown test above that must reject it, and plant.js
// plants it in a copy and runs that test alone, counted separately from the kit catches.
// The first three are the ones decision 0051 names; the others, one for each place a check
// or an executor maps its teardown to an answer, were added after the review of #232 found
// those places witnessed by nothing. The run's and the status command's places are listed
// the same way, with their witnesses in test-run.js.

test('the status command reads its input as one JSON object, with at most one line feed after it', () => {
  const { readInput } = require('./project-status');
  assert.deepEqual(readInput(bytes('{"a":1}')), { a: 1 });
  assert.deepEqual(readInput(bytes('{"a":1}\n')), { a: 1 });
  assert.equal(readInput(bytes('{"a":1}\n\n')), null);
  assert.equal(readInput(bytes('{"a":1}\r\n')), null);
  assert.equal(readInput(bytes('{"a":1} ')), null);
  assert.equal(readInput(bytes(' {"a":1}')), null);
  assert.equal(readInput(bytes('{"a":1,"a":2}')), null);
  assert.equal(readInput(bytes('{"a":1.5}')), null);
  assert.equal(readInput(bytes(`{"a":${'['.repeat(64)}${']'.repeat(64)}}`)), null);
  assert.deepEqual(readInput(bytes(`{"a":${'['.repeat(63)}${']'.repeat(63)}}`)).a.length, 1);
});

test('relative paths and match patterns of the status command', () => {
  const { isRelative, isPattern, segmentMatches, pathMatches } = require('./project-status');
  for (const ok of ['a', 'a/b.txt', '.git/x', 'a..b']) assert.equal(isRelative(ok), true, ok);
  for (const bad of ['', '/a', 'a/', 'a//b', './a', 'a/../b', 'c:x', 'a\\b', 'a\u0000b', 7]) assert.equal(isRelative(bad), false, String(bad));
  for (const ok of ['m/*.txt', 'intents/[0-9]*.md', '[---]', 'é/*', '**', '**/a', 'a/**', 'a/**/b', '**/**', '*a*', '*[*-*]*']) assert.equal(isPattern(ok), true, ok);
  for (const bad of ['', '/m', 'm/../x', 'a:b', '[9-0]', '[a]', '[a-]]', 'a\\b', '[é-z]', '[a-b', 'a]', 'a**', '**a', 'a/b**c', '***', 'a/***/b', '**[a-b]', '[a-b]**']) assert.equal(isPattern(bad), false, bad);
  assert.equal(segmentMatches('*.txt', 'a.txt'), true);
  assert.equal(segmentMatches('*.txt', '.txt'), true);
  assert.equal(segmentMatches('*.txt', 'a.txt2'), false);
  assert.equal(segmentMatches('[0-9]*', '7x'), true);
  assert.equal(segmentMatches('[0-9]*', 'x7'), false);
  assert.equal(segmentMatches('a*b*c', 'aXbYbc'), true);
  assert.equal(segmentMatches('?', '?'), true);
  assert.equal(segmentMatches('*', '😀'), true);
  assert.equal(segmentMatches('[a-z]', '😀'), false);
  // `**` as a plain recursion, the way it is defined: any number of whole segments, none included.
  const defined = (pattern, parts) => {
    if (pattern.length === 0) return parts.length === 0;
    if (pattern[0] === '**') return [...parts, null].some((_, i) => defined(pattern.slice(1), parts.slice(i)));
    return parts.length > 0 && segmentMatches(pattern[0], parts[0]) && defined(pattern.slice(1), parts.slice(1));
  };
  const lists = (segments, most) => {
    let last = [[]];
    const all = [];
    for (let i = 0; i < most; i += 1) {
      last = last.flatMap((list) => segments.map((segment) => [...list, segment]));
      all.push(...last);
    }
    return all;
  };
  const paths = lists(['a', 'b', 'ab'], 5);
  for (const pattern of lists(['**', 'a', '*', '*b'], 4)) {
    for (const parts of paths) {
      assert.equal(pathMatches(pattern.join('/'), parts.join('/')), defined(pattern, parts), `${pattern.join('/')} against ${parts.join('/')}`);
    }
  }
});

test('the two lists of files an obligation may leave out', () => {
  const { fillLists } = require('./project-status');
  const every = ['a', 'b', 'c'];
  const filled = (item) => {
    fillLists(item, every);
    return [item.inputs, item.targets];
  };
  assert.deepEqual(filled({ specified_by: ['b'] }), [every, ['a', 'c']]);
  assert.deepEqual(filled({ specified_by: [] }), [every, every]);
  assert.deepEqual(filled({ specified_by: ['a'], inputs: ['a', 'c'] }), [['a', 'c'], ['c']]);
  assert.deepEqual(filled({ specified_by: ['a'], targets: ['b'] }), [every, ['b']]);
  // What is given is not left out: an empty list stays empty, and null is refused by a later rule.
  assert.deepEqual(filled({ specified_by: ['a'], inputs: [], targets: [] }), [[], []]);
  assert.deepEqual(filled({ specified_by: ['a'], inputs: null }), [null, []]);
  // Inputs that are left out are the request's own list, by which one closure serves all such checks.
  assert.equal(filled({ specified_by: ['a'] })[0], every);
});

test('the project file is read in the subset of TOML the contract allows', () => {
  const { readProject, Stop } = require('./project-status');
  const read = (text) => {
    try {
      return readProject(bytes(text));
    } catch (error) {
      if (error instanceof Stop) return error.reason;
      throw error;
    }
  };
  const good = '# c\n[project]\nname = "p"   # n\n\n[[binding]]\nname = "b"\nprovider = "x"\ncapabilities = [ "obligation.enumerate" ,"y" ]\nmatch = []\n';
  assert.deepEqual(read(good), [{ name: 'b', provider: 'x', capabilities: ['obligation.enumerate', 'y'], match: [] }]);
  assert.deepEqual(read('[[binding]]\n__proto__ = "z"\nname = "b"\nprovider = "x"\ncapabilities = []\n')[0].name, 'b');
  for (const bad of ['﻿[project]\n', '[project]\n[project]\n', 'name = "p"\n', '[project]\nname = "p"\nname = "q"\n', '[project]\nname = \'p\'\n',
    '[project]\nname = "a\\"b"\n', '[project]\nn = 1\n', '[project]\n name = "p"\n', '[project]\nname = "p"\r\n', '[project]\nname = "p"\t# c\n',
    '[project]\nname = "p"# c\n', '[other]\n', '[[binding]]\nname = "b"\ncapabilities = []\n', '[[binding]]\nname = "b"\nprovider = "x"\ncapabilities = "c"\n',
    '[[binding]]\nname = "b"\nprovider = "x"\ncapabilities = []\nmatch = ["a:b"]\n', '[project]\nname = "\u0085"\n', '[project]\nkey2 = "v"\n',
    '[[binding]]\nname = "b"\nprovider = "x"\ncapabilities = []\n[[binding]]\nname = "b"\nprovider = "y"\ncapabilities = []\n']) {
    assert.equal(read(bad), 'bad-project', JSON.stringify(bad));
  }
  assert.deepEqual(read('[project]\nname = "a #   b" # c  \n'), []);
});

test('coverage: where each intent tree\'s hard gates sit', () => {
  const { coverageOf } = require('./project-status');
  const intent = (gates, children = []) => ({ children, criteria: Object.fromEntries(gates.map((gate, at) => [String(at), { gate }])) });
  const intents = new Map([['r', intent(['hard', 'soft'], ['a', 'b', 'ghost'])], ['a', intent(['Hard', 'deferred'])], ['b', intent([])]]);
  const parent = new Map([['a', 'r'], ['b', 'r'], ['ghost', 'r']]);
  const coverage = coverageOf(intents, parent, 2);
  assert.deepEqual(coverage.intents.r, { own_hard: 1, subtree_hard: 2, root: 'r', tree_hard: 2, floor: 2, floor_met_only_over_tree: false });
  assert.deepEqual(coverage.intents.a, { own_hard: 1, subtree_hard: 1, root: 'r', tree_hard: 2, floor: 2, floor_met_only_over_tree: true });
  assert.deepEqual(coverage.thinnest, { r: 'b' });
});

// A copy of one kernel module with one text replaced, loaded beside the real modules: the
// planted-defect form for a fault no kit case judges yet. The needle must be found exactly
// once, so a plant that changes nothing cannot pass.
function plantedCopy(file, needle, replacement, body) {
  const source = fs.readFileSync(path.join(__dirname, file), 'utf8');
  assert.equal(source.split(needle).length, 2, `the needle ${needle} is in ${file} once`);
  const damaged = source.replace(needle, replacement)
    .replace(/require\('\.\/([^']+)'\)/g, (whole, name) => `require(${JSON.stringify(path.join(__dirname, name))})`);
  const where = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-planted-'));
  try {
    fs.writeFileSync(path.join(where, file), damaged);
    return body(path.join(where, file));
  } finally {
    fs.rmSync(where, { recursive: true, force: true });
  }
}

// Issue 204: a name from the input never reaches an object's prototype.
const MEMBER_NAMES = ['__proto__', 'constructor', 'toString', 'hasOwnProperty', 'valueOf'];

// An intent whose only hard criterion is named `name`; confirmed and passed, it is fulfilled.
function intentNamed(name) {
  const criteria = {};
  Object.defineProperty(criteria, name, { value: { gate: 'hard' }, enumerable: true });
  return {
    policy: { exception_separation: 'helper', min_hard_gates: 1 }, criteria,
    steps: [{ do: { confirm: true } }, { do: { check: { criterion: name, status: 'passed' } } }],
  };
}

test('intent: a criterion named like an object member is an ordinary criterion', () => {
  for (const name of MEMBER_NAMES) {
    assert.deepEqual(intent.runScenario(intentNamed(name)), [{ status: 'open' }, { status: 'fulfilled' }], name);
  }
});

test('planted: an intent criteria map written by assignment loses a criterion named __proto__', () => {
  plantedCopy('intent.js', "put(criteria, name, { gate: details.gate, check: 'unknown' })", "criteria[name] = { gate: details.gate, check: 'unknown' }", (file) => {
    assert.deepEqual(require(file).runScenario(intentNamed('__proto__')), [{ status: 'unguarded' }, { status: 'unguarded' }]);
  });
});

test('evidence and platforms: names like object members are reported under their names', () => {
  for (const name of MEMBER_NAMES) {
    const obligations = {};
    Object.defineProperty(obligations, name, { value: { depends_on: [name] }, enumerable: true });
    const definitions = {};
    Object.defineProperty(definitions, name, { value: 'a', enumerable: true });
    const results = evidence.runScenario({
      obligations, start: { definitions, tool: 't', backend: 'up' },
      steps: [{ do: { submit: { obligation: name, as: 'j' } } }, { do: { complete: { run: 'j', verdict: 'passed' } } },
        { do: { edit: { definition: name, to: 'b' } } }],
    });
    assert.deepEqual(results.map((result) => Object.hasOwn(result, name) && result[name].status), ['unknown', 'passed', 'unknown'], name);
    const states = judgeStates({ kind: 'evidence', obligations, states: [{ definitions, tool: 't', records: [], running: [] }] }).results;
    assert.deepEqual(Object.entries(states[0]), [[name, { status: 'unknown', pending: false }]], name);
    const judged = platforms.runScenario({ keys: [name], platforms: [name], steps: [{ do: { record: { key: name, platform: name, verdict: 'failed' } } }] });
    assert.equal(JSON.stringify(judged[0].status), JSON.stringify({ [name]: { [name]: 'failed' } }), name);
  }
});

test('scenario: a kind named like an object member is an unknown kind', () => {
  const { runScenario } = require('./scenario');
  for (const kind of MEMBER_NAMES) assert.throws(() => runScenario({ kind, steps: [] }), /unknown scenario kind/, kind);
});

test('planted: a scenario kind looked up by inheritance answers a kind named constructor', () => {
  plantedCopy('scenario.js', 'Object.hasOwn(runners, scenario.kind) ? runners[scenario.kind] : undefined', 'runners[scenario.kind]', (file) => {
    assert.deepEqual(require(file).runScenario({ kind: 'constructor', steps: [] }), { results: [] });
  });
});

// The command line names a command; a name an object inherits is no command.
function kernelCommand(script, name) {
  return spawnSync(process.execPath, [script, name], { input: '{}', encoding: 'utf8' });
}

test('command: a command named like an object member is no command', () => {
  for (const name of ['constructor', 'toString', '__proto__']) {
    const run = kernelCommand(path.join(__dirname, 'dodona-kernel2.js'), name);
    assert.equal(run.status, 2, `${name}: ${run.stdout}${run.stderr}`);
    assert.equal(run.stdout, '', name);
    assert.match(run.stderr, /^usage:/, name);
  }
});

test('planted: a command looked up by inheritance runs a command named constructor', () => {
  plantedCopy('dodona-kernel2.js', 'if (Object.hasOwn(noInput, name)) {', 'if (noInput[name] !== undefined) {', (file) => {
    const run = kernelCommand(file, 'constructor');
    assert.equal(run.status, 0, run.stderr);
    assert.equal(run.stdout, '[]\n');
  });
});

// A plan whose obligation is the artifact of one the scenario does not define.
function planWithArtifactOf(source) {
  return {
    definitions: { d: { depends_on: [] } }, obligations: { o: { targets: ['d'], artifact_of: source } },
    start: { content: { d: 'a' }, tools: {} }, steps: [{ do: { run: { obligation: 'o' } } }],
  };
}

test('plan: an undefined obligation named like an object member is as undefined as any other', () => {
  assert.throws(() => plan.runScenario(planWithArtifactOf('zz')));
  for (const name of MEMBER_NAMES) assert.throws(() => plan.runScenario(planWithArtifactOf(name)), name);
});

test('planted: a plan read through inheritance takes constructor for a defined obligation', () => {
  plantedCopy('plan.js', 'own(scenario.obligations, obligation)', 'scenario.obligations[obligation]', (file) => {
    assert.deepEqual(require(file).runScenario(planWithArtifactOf('constructor')), [{ plan: ['o'], ran: false }]);
  });
});

// Issue 227: a core-key preimage is closed at every level except `inputs`, which the record
// schema opens to names that start `x-` (conformance/README.md, "Core keys").
function preimageWith(change) {
  const kit = path.join(process.env.DODONA_ROOT || path.join(__dirname, '..'), 'conformance');
  const vectors = JSON.parse(fs.readFileSync(path.join(kit, 'vectors', 'core-key.json'), 'utf8'));
  const preimage = structuredClone(vectors.accept[0].preimage);
  change(preimage);
  return JSON.stringify(preimage);
}

test('core key: an x- name is open inside the inputs only', () => {
  assert.ok(identity.coreKey(preimageWith(() => {})).core_key);
  assert.ok(identity.coreKey(preimageWith((preimage) => { preimage.inputs['x-note'] = 'n'; })).core_key);
  assert.deepEqual(identity.coreKey(preimageWith((preimage) => { preimage.provider['x-note'] = 'n'; })), { refused: 'unknown-field' });
  assert.deepEqual(identity.coreKey(preimageWith((preimage) => { preimage['x-note'] = 'n'; })), { refused: 'unknown-field' });
});

test('planted: the inputs closed to x- names refuses a preimage the record schema allows', () => {
  plantedCopy('identity.js', 'hasUnknownField(inputs, INPUT_FIELDS, true)', 'hasUnknownField(inputs, INPUT_FIELDS)', (copy) => {
    assert.deepEqual(require(copy).coreKey(preimageWith((preimage) => { preimage.inputs['x-note'] = 'n'; })), { refused: 'unknown-field' });
  });
});

test('planted: the provider open to x- names keys a preimage the definition closes', () => {
  plantedCopy('identity.js', '!(extensions && key.startsWith(\'x-\'))', '!key.startsWith(\'x-\')', (copy) => {
    assert.ok(require(copy).coreKey(preimageWith((preimage) => { preimage.provider['x-note'] = 'n'; })).core_key);
  });
});

// Issue 206. protocol/ledger.md, "Appending": "A kernel reports a result to anyone only after the
// entry behind it has been written." A write that comes back short is not the whole entry.
const ledgerFile = require('./ledger-file');
const ledgerIo = (writeSync) => ({
  openSync: fs.openSync, ftruncateSync: fs.ftruncateSync, fsyncSync: fs.fsyncSync, closeSync: fs.closeSync, writeSync,
});
// Writes at most `most` bytes a call; after `calls` calls, writes nothing more.
const writesShort = (most, calls = Infinity) => {
  let made = 0;
  return (descriptor, bytes, offset, length, position) => {
    made += 1;
    return made > calls ? 0 : fs.writeSync(descriptor, bytes, offset, Math.min(length, most), position);
  };
};

function withLedger(body) {
  const where = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-ledger-'));
  try {
    const file = path.join(where, 'l.ledger');
    assert.ok(ledgerFile.append({ ledger: file, kind: 'note', body: { n: 0 }, wait_ms: 1000 }).appended);
    return body(file, fs.readFileSync(file));
  } finally {
    fs.rmSync(where, { recursive: true, force: true });
  }
}

test('ledger-append: a write that comes back short is carried on until the entry is whole', () => {
  withLedger((file) => {
    const answer = ledgerFile.append({ ledger: file, kind: 'note', body: { text: 'a'.repeat(300) }, wait_ms: 1000 }, { io: ledgerIo(writesShort(7)) });
    assert.ok(answer.appended);
    const read = ledgerFile.read({ ledger: file });
    assert.equal(read.torn, false);
    assert.deepEqual(read.entries.map((entry) => entry.body), [{ n: 0 }, { text: 'a'.repeat(300) }]);
  });
});

test('ledger-append: a write that stops short reports nothing and leaves the ledger as it was', () => {
  withLedger((file, whole) => {
    const request = { ledger: file, kind: 'note', body: { text: 'a'.repeat(300) }, wait_ms: 1000 };
    assert.throws(() => ledgerFile.append(request, { io: ledgerIo(writesShort(30, 1)) }), /the entry was not written/);
    assert.deepEqual(fs.readFileSync(file), whole);
    assert.equal(fs.existsSync(`${file}.lock`), false);
  });
});

test('ledger-append: a flush that fails reports nothing, and what was written is cut off and flushed', () => {
  withLedger((file, whole) => {
    const done = [];
    const io = {
      ...ledgerIo(fs.writeSync),
      ftruncateSync: (descriptor, length) => { done.push('cut'); fs.ftruncateSync(descriptor, length); },
      fsyncSync: (descriptor) => {
        done.push('flush');
        if (done.length === 1) throw new Error('EIO');
        fs.fsyncSync(descriptor);
      },
    };
    assert.throws(() => ledgerFile.append({ ledger: file, kind: 'note', body: { n: 1 }, wait_ms: 1000 }, { io }), /the entry was not written: EIO/);
    assert.deepEqual(done, ['flush', 'cut', 'flush']);
    assert.deepEqual(fs.readFileSync(file), whole);
    assert.equal(fs.existsSync(`${file}.lock`), false);
  });
});

test('planted: ledger-append takes one short write for the whole entry', () => {
  plantedCopy('ledger-file.js', '    while (bytes && written < bytes.length) {\n', '    if (bytes && written < bytes.length) {\n', (copy) => {
    withLedger((file) => {
      const request = { ledger: file, kind: 'note', body: { text: 'a'.repeat(300) }, wait_ms: 1000 };
      assert.ok(require(copy).append(request, { io: ledgerIo(writesShort(30, 1)) }).appended, 'the damaged copy says it appended');
      const read = ledgerFile.read({ ledger: file });
      assert.deepEqual([read.entries.length, read.torn], [1, true], 'but the ledger holds only a torn ending after the first entry');
    });
  });
});

// Starts the kernel with its standard output on a pipe whose reading end is closed before
// the request is sent, and resolves to how it ended and what it wrote on standard error.
function answerNobodyReads(command, request) {
  const { spawn } = require('node:child_process');
  return new Promise((resolve) => {
    const child = spawn(process.execPath, [KERNEL, command], { stdio: ['pipe', 'pipe', 'pipe'] });
    let stderr = '';
    child.stderr.on('data', (data) => { stderr += data; });
    child.stdout.destroy();
    setTimeout(() => child.stdin.end(request), 200);
    child.on('exit', (code, signal) => resolve({ code, signal, stderr }));
  });
}

test('a command whose answer cannot be written exits 1 on purpose, never 0 (issue 207)', async () => {
  // canonical answers at once; check answers after a promise (a refusal: no provider is asked).
  for (const [command, request] of [['canonical', '{}'], ['check', '{}']]) {
    const ended = await answerNobodyReads(command, request);
    assert.deepEqual(ended, { code: 1, signal: null, stderr: '' }, `${command}: a deliberate exit with no crash report`);
  }
});

// A folder the test makes unwritable, given to `body`, its permission given back after;
// null where this system lets the test write it anyway (a superuser, no POSIX permissions).
function withUnwritableFolder(body) {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-ro-'));
  try {
    fs.chmodSync(folder, 0o555);
    try {
      fs.writeFileSync(path.join(folder, 'probe'), '');
      return null;
    } catch (error) {
      return body(folder);
    }
  } finally {
    fs.chmodSync(folder, 0o755);
    fs.rmSync(folder, { recursive: true, force: true });
  }
}

test('ledger-append: a folder that cannot be written is not-writable, and a held lock is still locked (issue 209)', (t) => {
  const done = withUnwritableFolder((folder) => {
    const file = path.join(folder, 'l.ledger');
    const request = { ledger: file, kind: 'note', body: 1, wait_ms: 50 };
    assert.deepEqual(ledgerFile.append(request), { refused: 'not-writable' });
    assert.deepEqual(ledgerFile.appendAll(file, [{ kind: 'note', body: 1 }], 50), { refused: 'not-writable' });
    assert.deepEqual(fs.readdirSync(folder), [], 'no ledger and no lock left');
    return true;
  });
  if (done === null) t.skip('this system lets the test write a folder it made unwritable');
  withLedger((file) => {
    fs.writeFileSync(`${file}.lock`, '');
    try {
      assert.deepEqual(ledgerFile.append({ ledger: file, kind: 'note', body: 1, wait_ms: 50 }), { refused: 'locked' });
    } finally {
      fs.rmSync(`${file}.lock`);
    }
  });
});

test('depth: the canonical encoding refuses past its limit and writes any depth without recursion (issue 210)', () => {
  const nested = (levels) => `${'['.repeat(levels)}1${']'.repeat(levels)}`;
  assert.equal(canonicalize(nested(64), { maxDepth: 64 }).canonical, nested(64));
  assert.deepEqual(canonicalize(nested(65), { maxDepth: 64 }), { refused: 'too-deep' });
  assert.deepEqual(canonicalize(nested(100000), { maxDepth: 64 }), { refused: 'too-deep' });
  // Depth is judged last: a key repeated in a text too deep is still duplicate-key.
  assert.deepEqual(canonicalize(`{"a":1,"a":2,"b":${nested(64)}}`, { maxDepth: 64 }), { refused: 'duplicate-key' });
  // A value this kernel builds itself is written at any depth, by a stack of its own.
  const deep = `{"k":${nested(100000)},"a":[{"z":1,"b":2}]}`;
  assert.equal(canonicalize(deep).canonical, `{"a":[{"b":2,"z":1}],"k":${nested(100000)}}`);
  assert.deepEqual(identity.coreKey(`{"inputs":{"x-a":${nested(63)}}}`).refused, 'too-deep');
  assert.equal(identity.coreKey(`{"inputs":{"x-a":${nested(62)}}}`).refused, undefined);
  assert.deepEqual(identity.coreKey(nested(100000)), { refused: 'too-deep' });
});

test('baseline: a criterion\'s not_applicable is part of what the owner confirms (issue 249)', () => {
  const intentWith = (extra) => ({ owner: 'o', words: 'w', children: [], criteria: { c: { words: 's', gate: 'hard', checked_by: ['o1'], ...extra } } });
  const without = status.baselineOf(intentWith({}), {});
  const declared = status.baselineOf(intentWith({ not_applicable: [{ binding: 'b', obligation: 'o1' }] }), {});
  assert.notEqual(declared, without, 'adding the declaration changes the baseline');
  assert.notEqual(status.baselineOf(intentWith({ not_applicable: [] }), {}), without, 'an empty declaration is a declaration');
  assert.equal(declared, identity.identityOf({ owner: 'o', words: 'w', children: [],
    criteria: { c: { words: 's', gate: 'hard', checked_by: ['o1'], not_applicable: [{ binding: 'b', obligation: 'o1' }] } } }));
});

test('ledger-append: depth is counted over the whole request, its outermost object at level 1 (issue 210)', () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'kernel2-depth-'));
  try {
    // An extra member holding n nested arrays puts the request at depth n + 1; the body is {}.
    const request = (n, name) => JSON.parse(
      `{"kind":"k","body":{},"ledger":${JSON.stringify(path.join(folder, name))},"x":${'['.repeat(n)}${']'.repeat(n)}}`);
    assert.match(ledgerFile.append(request(63, 'at-64')).appended, /^sha256:[0-9a-f]{64}$/, 'depth 64 is appended');
    assert.deepEqual(ledgerFile.append(request(64, 'at-65')), { refused: 'bad-request' }, 'depth 65 outside the body is a bad request');
    assert.equal(fs.existsSync(path.join(folder, 'at-65')), false, 'nothing is written');
  } finally {
    fs.rmSync(folder, { recursive: true, force: true });
  }
});

test('versions: one of millions of numbers is compared like any other', () => {
  const { accepts } = require('./versions');
  const long = `1${'.0'.repeat(5000000)}`;
  assert.equal(accepts('>=1', long), true, 'as the version');
  assert.equal(accepts(`=${long}`, '1.0'), true, 'as the constraint');
  assert.equal(accepts('>=1', `${long}.x`), false, 'with a letter at its end');
});
