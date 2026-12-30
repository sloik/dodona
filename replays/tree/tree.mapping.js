'use strict';
// The steps of the tree model on the code that judges a project, kernel2/status.js: a goal and its child, each with the criteria
// `a` and `b`. As in ../goal/goal.mapping.js, a step changes the project or the ledger, the code judges both anew, and nothing
// that goes into a question comes from the code.
const crypto = require('node:crypto');
const { runScenario, validate } = require('../../kernel2/status.js');

const HERE = { writer: 'kernel-a', platform: 'p1' };
const OWNER = { id: 'owner-1', session: 's-owner' }, WORKER = { id: 'worker-1', session: 's-work' };

// The canonical text of a value, and its identity (protocol/canonical-encoding.md). Every text here is ASCII, every number whole.
const textOf = (value) => (Array.isArray(value) ? `[${value.map(textOf).join()}]` : value === null || typeof value !== 'object' ? JSON.stringify(value)
  : `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${textOf(value[key])}`).join()}}`);
const identityOf = (value) => `sha256:${crypto.createHash('sha256').update(textOf(value)).digest('hex')}`;
const each = (record, make) => Object.fromEntries(Object.entries(record).map(([name, one]) => [name, make(name, one)]));

const changed = (before, after) => { // a function of the model with the keys <<GOAL, CRITERION>>
  const was = new Map([...before].map(([key, value]) => [key.join(), value]));
  return [...after].find(([key, value]) => was.get(key.join()) !== value);
};

// A check judges something that it has not seen before, so no older result is about it. Only `unknown` leaves no result.
const checkEnds = (run, [goal, criterion], verdict) => {
  run.versions += 1;
  const content = identityOf(`version ${run.versions}`), obligation = `check-${goal}-${criterion}`;
  const preimage = { obligation: identityOf(obligation), kind: 'check', provider: { name: 'example.checker', version: '1.0.0', protocol: '0.2' },
    inputs: { specified_by: [], targets: [content], closure: [content], tools: [], config: identityOf('its settings'), expect: 'holds' } };
  run.obligations[obligation] = { preimage };
  if (verdict === 'unknown') return;
  run.ledger.push({ kind: 'evidence', body: { obligation, preimage, core_key: identityOf(preimage), ...HERE, verdict, level: 'bounded',
    ...(verdict === 'passed' ? { reach: { finished: true, stated: {} } } : {}) } });
};

// The project's goals as they are written now, and what an owner agrees to in each.
const goals = ({ present, gates }) => Object.fromEntries((present ? ['root', 'kid'] : ['root']).map((goal) => [goal, {
  owner: OWNER.id, worker: WORKER.id, words: `What ${goal} is.`, children: goal === 'root' && present ? ['kid'] : [],
  criteria: Object.fromEntries(gates.filter(([[of]]) => of === goal).map(([[, name], gate]) => [name, { words: `What ${name} asks for.`, gate, checked_by: [`check-${goal}-${name}`] }])),
}]));
const baseline = ({ owner, words, children, criteria }) => identityOf({ owner, words, children, criteria });

const answers = new Map();
const ask = (question) => { // once each, as in the other mapping
  const text = JSON.stringify(question);
  if (!answers.has(text)) {
    validate(question);
    answers.set(text, runScenario(question, { finalOnly: true })[0]);
  }
  return answers.get(text);
};

module.exports = {
  start: ({ present, gate, chk, policy }) => {
    const run = { policy, present, gates: [...gate], versions: 0, ledger: [], obligations: {} };
    chk.forEach((verdict, criterion) => checkEnds(run, criterion, verdict));
    return run;
  },
  actions: {
    CheckEnds: (run, before, after) => { checkEnds(run, ...changed(before.chk, after.chk)); },
    OwnerAgrees: (run) => { // to each goal by itself
      for (const [intent, goal] of Object.entries(goals(run))) {
        run.ledger.push({ kind: 'act', body: { ticket: `t-${run.ledger.length}`, kind: 'confirm-baseline', target: baseline(goal), result: 'agreed',
          lineage: { intent, kind: 'confirm-baseline' }, actor: OWNER, worker: WORKER } });
      }
    },
    GateIsEdited: (run, before, after) => { run.gates = [...after.gate]; },
    ChildComesOrGoes: (run, before, after) => {
      run.present = after.present;
      if (run.present) ['a', 'b'].forEach((criterion) => checkEnds(run, ['kid', criterion], 'unknown'));
    },
  },
  seen: (run) => {
    const now = goals(run);
    const { intents, obligations, project } = ask({ self: HERE, amendments: [], obligations: run.obligations, intents: now,
      policy: { min_hard_gates: run.policy.min_hard_gates, required: ['root'], trusted_writers: [], attestors: {}, makes: [], floors: { 'confirm-baseline': 'helper', 'match-check': 'self' } },
      steps: [...run.ledger, { kind: 'note', body: {} }].map((append) => ({ do: { append } })) });
    return { report: {
      wording: each(intents, (goal, one) => (one.baseline === baseline(now[goal]) ? each(now[goal].criteria, (name, { gate }) => gate) : 'another wording')),
      confirmed: each(intents, (goal, { status }) => status !== 'draft'),
      checks: each(now, (goal, { criteria }) => each(criteria, (name, { checked_by: [check] }) => obligations[check].status)),
      gates: each(intents, (goal, { gates }) => gates), score: each(intents, (goal, { score }) => score),
      delivered: each(intents, (goal, { status }) => status === 'fulfilled'), // no gate here is deferred, so none can be left open
      project: project.status,
    } };
  },
};
