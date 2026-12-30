'use strict';
// The steps of the intent model on the code that judges a project, kernel2/status.js.
//
// Nobody tells a kernel that something has happened. It sees the project as it is now, and the ledger. So a step of the model
// changes one of these two here, and after each step the code judges both anew, as it does for a project.
//
// What goes into a question comes from the model's steps and from the contract (conformance/README.md), and never from an
// answer. The mapping works out every identity itself, because a value that the code has made says nothing about the code.
const crypto = require('node:crypto');
const { isDeepStrictEqual } = require('node:util');
const { runScenario, validate } = require('../../kernel2/status.js');

const HERE = { writer: 'kernel-a', platform: 'p1' };
const OWNER = 'owner-1', WORKER = 'worker-1', AT_WORK = { id: WORKER, session: 's-work' };
const DELIVERED_AT = 1800000000, SEEN_AT = DELIVERED_AT + 60, NOW = DELIVERED_AT + 120;
const LATER = { condition: 'Look at it in use.', limit_days: 30 }; // what a deferred criterion says besides its gate
const HARNESS = 'harness-1';

// The canonical text of a value, and its identity (protocol/canonical-encoding.md). Every text here is ASCII, every number whole.
const textOf = (value) => (Array.isArray(value) ? `[${value.map(textOf).join()}]` : value === null || typeof value !== 'object' ? JSON.stringify(value)
  : `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${textOf(value[key])}`).join()}}`);
const hashOf = (text) => crypto.createHash('sha256').update(text).digest('hex');
const identityOf = (value) => `sha256:${hashOf(textOf(value))}`;
const KEY = hashOf('the key of the harness');
const each = (record, make) => Object.fromEntries(Object.entries(record).map(([name, one]) => [name, make(name, one)]));

// --- the project -------------------------------------------------------------------------------------------------------
const written = (name, gate) => ({ words: `What ${name} asks for.`, gate, checked_by: [`check-${name}`], ...(gate === 'deferred' ? LATER : {}) });
const baseline = ({ owner, words, children, criteria }) => identityOf({ owner, words, children, criteria }); // everything that an owner agrees to
const changed = (before, after) => Object.keys(after).find((name) => before[name] !== after[name]);

// A check judges something that it has not seen before, so no older result is about it. Only `unknown` leaves no result.
const checkEnds = (run, name, verdict) => {
  run.versions += 1;
  const content = identityOf(`version ${run.versions}`), obligation = `check-${name}`;
  const preimage = { obligation: identityOf(name), kind: 'check', provider: { name: 'example.checker', version: '1.0.0', protocol: '0.2' },
    inputs: { specified_by: [], targets: [content], closure: [content], tools: [], config: identityOf('its settings'), expect: 'holds' } };
  run.obligations[obligation] = { preimage };
  if (verdict === 'unknown') return;
  run.ledger.push({ kind: 'evidence', body: { obligation, preimage, core_key: identityOf(preimage), ...HERE, verdict, level: 'bounded',
    ...(verdict === 'passed' ? { reach: { finished: true, stated: {} } } : {}) } });
};

// --- the ledger --------------------------------------------------------------------------------------------------------
const act = (place, kind, target, done) => ({ kind: 'act', body: { ticket: `t-${place}`, kind, target, result: 'agreed', lineage: { intent: 'i1', kind }, worker: AT_WORK, ...done } });
// How much an act shows of being done apart from the work.
const DONE = {
  apart: (id) => ({ actor: { id, session: 's-apart', started_by: HARNESS }, brief: { issued_by: 'kernel', content: identityOf('the brief') },
    given: [{ role: 'criteria', content: identityOf('the criteria') }], fresh_context: true, transcript: identityOf('the transcript') }),
  helper: (id) => ({ actor: { id, session: 's-apart' } }),
  self: (id) => ({ actor: { id, session: AT_WORK.session } }),
  missing: (id) => ({ actor: { id, session: '' } }),
};
const attested = (body) => {
  const covers = Object.keys(body).sort(), mac = crypto.createHmac('sha256', Buffer.from(KEY, 'hex')).update(textOf({ covers, fields: body })).digest('hex');
  return { ...body, attestation: { harness: HARNESS, key: HARNESS, covers, mac } };
};
const moved = (name, from, to) => {
  const of = (gate) => ({ gate, ...each(LATER, (field, one) => (gate === 'deferred' ? textOf(one) : 'null')) }), was = of(from), is = of(to);
  return Object.keys(was).filter((field) => was[field] !== is[field]).map((field) => ({ what: `criteria/${name}/${field}`, from: was[field], to: is[field] }));
};

// Which exception a step asks for: the one that is new in the model's record. If the same one was asked for before, the model
// forgets who has agreed to anything after it. Several may fit then, and to the model that is one and the same step.
const asked = ({ crit, to, by, recorded, source, under }) => ({ crit, to, by, recorded, source, under });
const wanted = (before, after) => {
  const old = [...before.amendments], made = [...after.amendments].find((one) => !old.some((other) => isDeepStrictEqual(other, one)));
  const again = (one) => isDeepStrictEqual(one.under, before.gate) && one.to !== before.report.in_force[one.crit]
    && isDeepStrictEqual(new Map(after.since), new Map([...before.since].map(([other, agreed]) => [other, isDeepStrictEqual(other, one) ? new Set() : agreed])));
  const found = made ?? old.find(again);
  if (found === undefined) throw new Error('the step does not say which exception it asks for');
  return asked(found);
};

// --- what the code says -------------------------------------------------------------------------------------------------
// The command that judges a project asks these rules once and ends. So they get the same question only once here too.
const answers = new Map();
const ask = (question) => {
  const text = JSON.stringify(question);
  if (!answers.has(text)) {
    validate(question);
    answers.set(text, runScenario(question, { finalOnly: true })[0]);
  }
  return answers.get(text);
};
const judged = (run, ledger) => ask({ self: HERE, as_of: NOW, amendments: [], obligations: run.obligations, intents: { i1: run.goal },
  policy: { min_hard_gates: run.policy.min_hard_gates, required: ['i1'], trusted_writers: [], attestors: { [HARNESS]: KEY }, makes: [],
    floors: { 'confirm-baseline': 'helper', 'match-check': 'self', 'grant-amendment': run.policy.grant_floor } },
  steps: [...ledger, { kind: 'note', body: {} }].map((append) => ({ do: { append } })) });

// What the code says once the owner has delivered the goal and looked after it. At a deferred criterion they find what its check
// finds. An observation names the criterion that is in force and the exception that put it there, and both come from the model.
const afterwards = (run) => {
  const target = baseline(run.goal), agreed = run.ledger.find(({ body }) => body.kind === 'confirm-baseline' && body.target === target);
  if (agreed === undefined) return judged(run, run.ledger).intents.i1.status; // a delivery has to name an agreement
  const delivery = { intent: 'i1', baseline: target, confirmation: identityOf(agreed.body), delivered_at: DELIVERED_AT };
  const ledger = [...run.ledger, { kind: 'delivery', body: delivery }], { chk, report } = run.model;
  const counting = [...report.exceptions].filter(({ counts }) => counts).map(asked);
  for (const [name, gate] of Object.entries(report.in_force)) {
    if (gate !== 'deferred' || chk[name] !== 'passed') continue;
    const grant = run.requests.findLast(({ exception }) => exception.crit === name && counting.some((one) => isDeepStrictEqual(one, exception)));
    const looked = { intent: 'i1', baseline: target, criterion: name, criterion_identity: identityOf(written(name, gate)), delivery: identityOf(delivery),
      grant: grant === undefined ? null : identityOf(grant.body), observed_at: SEEN_AT };
    ledger.push(act(ledger.length, 'close-deferred', identityOf(looked), { ...DONE.apart(OWNER), observed_at: SEEN_AT }));
  }
  return judged(run, ledger).intents.i1.status;
};

// The exceptions as the report shows them. Each act has one record, with its own target and actor, and the sums are over these.
const shown = (run, { counted, below_floor: below, records }) => {
  const left = [...records];
  const list = run.requests.map(({ exception, body }) => {
    const at = left.findIndex(({ ticket, target, actor }) => ticket === body.ticket && target === body.target && actor === body.actor.id);
    const [record] = at < 0 ? [{ separation: 'no record', counted: false }] : left.splice(at, 1);
    return { ...exception, separation: record.separation, counts: record.counted };
  });
  if (left.length > 0) list.push('a record of no act');
  if (counted !== records.filter((record) => record.counted).length || counted + below !== records.length) list.push('a wrong sum');
  return new Set(list.filter((one, at) => !list.slice(0, at).some((other) => isDeepStrictEqual(other, one))));
};

const actions = {
  CheckEnds: (run, before, after) => {
    const name = changed(before.chk, after.chk);
    checkEnds(run, name, after.chk[name]);
  },
  OwnerAgrees: (run) => { run.ledger.push(act(run.ledger.length, 'confirm-baseline', baseline(run.goal), DONE.apart(OWNER))); },
  GateIsEdited: (run, before, after) => {
    const name = changed(before.gate, after.gate);
    run.goal.criteria[name] = written(name, after.gate[name]);
  },
  ExceptionIsAskedFor: (run, before, after) => {
    const exception = wanted(before, after), { crit, to, by, recorded, source } = exception, ticket = `gate-${run.ledger.length}`;
    // It says that the owner grants it, whoever writes it down. Who that was stands in the act.
    const amendment = { name: ticket, intent: 'i1', ticket, granted_by: OWNER, reason: 'It need not hold back the release.', changes: moved(crit, before.report.in_force[crit], to) };
    const done = { ...DONE[recorded](by === 'owner' ? OWNER : WORKER), ticket, amendment };
    const { kind, body } = act(run.ledger.length, 'grant-amendment', identityOf({ baseline: baseline(run.goal), amendment }), done);
    const entry = { kind, body: source === 'attested' ? attested(body) : body };
    run.ledger.push(entry);
    run.requests.push({ exception, body: entry.body });
  },
};

module.exports = {
  start: (model) => {
    const run = { model, policy: model.policy, versions: 0, ledger: [], obligations: {}, requests: [],
      goal: { owner: OWNER, worker: WORKER, words: 'What the goal is.', children: [], criteria: each(model.gate, written) } };
    Object.entries(model.chk).forEach(([name, verdict]) => checkEnds(run, name, verdict));
    return run;
  },
  // `run.model` is what the model says now. Only `afterwards` reads it, for what the owner puts on record.
  actions: each(actions, (name, take) => (run, before, after) => {
    take(run, before, after);
    run.model = after;
  }),
  seen: (run) => {
    const { obligations, project, intents: { i1 } } = judged(run, run.ledger), gates = each(run.goal.criteria, (name, { gate }) => gate);
    const amended = each(i1.amended_criteria ?? {}, (name, one) => (isDeepStrictEqual(one, written(name, one.gate)) ? one.gate : 'another criterion'));
    return {
      chk: each(run.goal.criteria, (name) => obligations[`check-${name}`].status),
      report: {
        wording: i1.baseline === baseline(run.goal) ? gates : 'another wording', confirmed: i1.status !== 'draft',
        in_force: { ...gates, ...amended }, gates: i1.gates, score: i1.score,
        delivered: ['delivered', 'fulfilled'].includes(i1.status), fulfilled_at_once: i1.status === 'fulfilled', fulfilled: afterwards(run) === 'fulfilled',
        project: project.status, exceptions: shown(run, i1.exceptions), waits: (project.amendments_pending ?? 0) > 0,
      },
    };
  },
};
