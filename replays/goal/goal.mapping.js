'use strict';
// The steps of the intent model on the code that judges a project, kernel2/status.js.
//
// Nobody tells a kernel that something has happened. It sees the project as it is now, and the ledger. So a step of the model
// changes one of these two here, and after each step the code judges both anew, as it does for a project. The mapping keeps
// nothing of what the code has said: `seen` reads all of it from the answer about the present state.
const crypto = require('node:crypto');
const { isDeepStrictEqual } = require('node:util');
const { baselineOf, runScenario, validate } = require('../../kernel2/status.js');
const { canonicalText, identityOf } = require('../../kernel2/identity.js');

const HERE = { writer: 'kernel-a', platform: 'p1' };
const OWNER = 'owner-1', WORKER = 'worker-1', AT_WORK = { id: WORKER, session: 's-work' };
const DELIVERED_AT = 1800000000, SEEN_AT = DELIVERED_AT + 60, NOW = DELIVERED_AT + 120;
const LATER = { condition: 'Look at it in use.', limit_days: 30 }; // what a deferred criterion says besides its gate
const HARNESS = 'harness-1', KEY = identityOf('the key of the harness').slice('sha256:'.length);

// --- the project -------------------------------------------------------------------------------------------------------
const criterion = (name, gate) => ({ gate, checked_by: [`check-${name}`], ...(gate === 'deferred' ? LATER : {}) });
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
const baseline = (run) => baselineOf(run.goal, run.obligations);
const act = (run, kind, target, done) => ({ kind: 'act', body: { ticket: `t-${run.ledger.length}`, kind, target, result: 'agreed', lineage: { intent: 'i1', kind }, worker: AT_WORK, ...done } });
// How much an act shows of being done apart from the work.
const DONE = {
  apart: (id) => ({ actor: { id, session: 's-apart', started_by: HARNESS }, brief: { issued_by: 'kernel', content: identityOf('the brief') },
    given: [{ role: 'criteria', content: identityOf('the criteria') }], fresh_context: true, transcript: identityOf('the transcript') }),
  helper: (id) => ({ actor: { id, session: 's-apart' } }),
  self: (id) => ({ actor: { id, session: AT_WORK.session } }),
  missing: (id) => ({ actor: { id, session: '' } }),
};
const attested = (body) => {
  const covers = Object.keys(body).sort();
  return { ...body, attestation: { harness: HARNESS, key: HARNESS, covers, mac: crypto.createHmac('sha256', Buffer.from(KEY, 'hex')).update(canonicalText({ covers, fields: body })).digest('hex') } };
};
const moved = (name, from, to) => {
  const of = (gate) => ({ gate, ...Object.fromEntries(Object.keys(LATER).map((field) => [field, gate === 'deferred' ? canonicalText(LATER[field]) : 'null'])) });
  const was = of(from), is = of(to);
  return Object.keys(was).filter((field) => was[field] !== is[field]).map((field) => ({ what: `criteria/${name}/${field}`, from: was[field], to: is[field] }));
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
const judged = (run, ledger = run.ledger) => ask({ self: HERE, as_of: NOW, amendments: [], obligations: run.obligations, intents: { i1: run.goal },
    policy: { min_hard_gates: run.policy.min_hard_gates, required: ['i1'], trusted_writers: [], attestors: { [HARNESS]: KEY }, makes: [],
      floors: { 'confirm-baseline': 'helper', 'match-check': 'self', 'grant-amendment': run.policy.grant_floor } },
    steps: [...ledger, { kind: 'note', body: {} }].map((append) => ({ do: { append } })) });
const inForce = (run, { intents: { i1 } }) => Object.fromEntries(Object.entries(run.goal.criteria).map(([name, { gate }]) => [name, i1.amended_criteria?.[name]?.gate ?? gate]));
// A deferred criterion is met by somebody who looks after the delivery, and who finds what its check finds. A delivery names the
// agreement that it goes by, so without one the word stays as it is.
const afterwards = (run, said) => {
  const target = baseline(run), agreed = run.ledger.find(({ body }) => body.kind === 'confirm-baseline' && body.target === target);
  if (agreed === undefined) return said.intents.i1.status;
  const ledger = [...run.ledger, { kind: 'delivery', body: { intent: 'i1', baseline: target, confirmation: identityOf(agreed.body), delivered_at: DELIVERED_AT } }];
  for (const [name, { binding }] of Object.entries(judged(run, ledger).intents.i1.deferred_schedule ?? {})) {
    if (said.obligations[`check-${name}`].status !== 'passed') continue;
    const looked = { intent: 'i1', baseline: target, criterion: name, criterion_identity: binding.criterion_identity, delivery: binding.delivery, grant: binding.grant, observed_at: SEEN_AT };
    ledger.push(act(run, 'close-deferred', identityOf(looked), { ...DONE.apart(OWNER), observed_at: SEEN_AT }));
  }
  return judged(run, ledger).intents.i1.status;
};
const different = (list) => new Set(list.filter((one, at) => !list.slice(0, at).some((other) => isDeepStrictEqual(other, one))));

// Which exception a step asks for: the one that is new in the model's record. If the same one was asked for before, the model
// forgets who has agreed to anything after it. Several may fit then, and to the model that is one and the same step.
const wanted = (before, after) => {
  const old = [...before.amendments], made = [...after.amendments].find((one) => !old.some((other) => isDeepStrictEqual(other, one)));
  const again = (one) => isDeepStrictEqual(one.under, before.gate) && one.to !== before.report.gates[one.crit]
    && isDeepStrictEqual(new Map(after.since), new Map([...before.since].map(([asked, agreed]) => [asked, isDeepStrictEqual(asked, one) ? new Set() : agreed])));
  const found = made ?? old.find(again);
  if (found === undefined) throw new Error('the step does not say which exception it asks for');
  return found;
};

module.exports = {
  start: ({ gate, chk, policy }) => {
    const run = { policy, versions: 0, ledger: [], obligations: {}, asked: new Map(), goal: { owner: OWNER, worker: WORKER, children: [],
      criteria: Object.fromEntries(Object.entries(gate).map(([name, one]) => [name, criterion(name, one)])) } };
    Object.entries(chk).forEach(([name, verdict]) => checkEnds(run, name, verdict));
    return run;
  },
  actions: {
    CheckEnds: (run, before, after) => {
      const name = changed(before.chk, after.chk);
      checkEnds(run, name, after.chk[name]);
    },
    OwnerAgrees: (run) => { run.ledger.push(act(run, 'confirm-baseline', baseline(run), DONE.apart(OWNER))); },
    GateIsEdited: (run, before, after) => {
      const name = changed(before.gate, after.gate);
      run.goal.criteria[name] = criterion(name, after.gate[name]);
    },
    ExceptionIsAskedFor: (run, before, after) => {
      const { crit, to, by, recorded, source, under } = wanted(before, after), who = by === 'owner' ? OWNER : WORKER, ticket = `gate-${run.ledger.length}`;
      // It says that the owner grants it, whoever writes it down. Who that was stands in the act.
      const amendment = { name: ticket, intent: 'i1', ticket, granted_by: OWNER, reason: 'It need not hold back the release.', changes: moved(crit, inForce(run, judged(run))[crit], to) };
      const entry = act(run, 'grant-amendment', identityOf({ baseline: baseline(run), amendment }), { ...DONE[recorded](who), ticket, amendment });
      run.ledger.push(source === 'attested' ? { ...entry, body: attested(entry.body) } : entry);
      run.asked.set(ticket, { crit, to, by, recorded, source, under });
    },
  },
  seen: (run) => {
    const said = judged(run), { status, gates, exceptions } = said.intents.i1, delivered = status === 'delivered' || status === 'fulfilled';
    return {
      chk: Object.fromEntries(Object.keys(run.goal.criteria).map((name) => [name, said.obligations[`check-${name}`].status])),
      report: { confirmed: status !== 'draft', gates: inForce(run, said), hard: gates.hard, delivered, fulfilled: delivered && afterwards(run, said) === 'fulfilled',
        exceptions: different(exceptions.records.map(({ ticket, separation, counted }) => ({ ...run.asked.get(ticket), separation, counts: counted }))),
        waits: (said.project.amendments_pending ?? 0) > 0 },
    };
  },
};
