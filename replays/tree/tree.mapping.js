'use strict';
// The steps of the tree model on the code that judges a project, kernel2/status.js: a goal and its child, each with the criteria
// `a` and `b`. As in ../goal/goal.mapping.js, a step changes the project or the ledger, and the code judges both anew.
const { baselineOf, runScenario, validate } = require('../../kernel2/status.js');
const { identityOf } = require('../../kernel2/identity.js');

const HERE = { writer: 'kernel-a', platform: 'p1' };
const OWNER = { id: 'owner-1', session: 's-owner' }, WORKER = { id: 'worker-1', session: 's-work' };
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

// The project's goals as they are written now.
const goals = ({ present, gates }) => Object.fromEntries((present ? ['root', 'kid'] : ['root']).map((goal) => [goal, {
  owner: OWNER.id, worker: WORKER.id, children: goal === 'root' && present ? ['kid'] : [],
  criteria: Object.fromEntries(gates.filter(([[of]]) => of === goal).map(([[, criterion], gate]) => [criterion, { gate, checked_by: [`check-${goal}-${criterion}`] }])),
}]));
const answers = new Map();
const ask = (question) => { // once each, as in the other mapping
  const text = JSON.stringify(question);
  if (!answers.has(text)) {
    validate(question);
    answers.set(text, runScenario(question, { finalOnly: true })[0]);
  }
  return answers.get(text);
};
const judged = (run) => ask({ self: HERE, amendments: [], obligations: run.obligations, intents: goals(run),
    policy: { min_hard_gates: run.policy.min_hard_gates, required: ['root'], trusted_writers: [], attestors: {}, makes: [], floors: { 'confirm-baseline': 'helper', 'match-check': 'self' } },
    steps: [...run.ledger, { kind: 'note', body: {} }].map((append) => ({ do: { append } })) }).intents;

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
        run.ledger.push({ kind: 'act', body: { ticket: `t-${run.ledger.length}`, kind: 'confirm-baseline', target: baselineOf(goal, run.obligations), result: 'agreed',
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
    const said = judged(run);
    const ofEach = (say) => Object.fromEntries(Object.entries(said).map(([goal, one]) => [goal, say(one)]));
    return { report: { confirmed: ofEach(({ status }) => status !== 'draft'), hard: ofEach(({ gates }) => gates.hard), delivered: ['delivered', 'fulfilled'].includes(said.root.status) } };
  },
};
