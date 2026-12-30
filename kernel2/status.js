'use strict';
// The whole-project report (conformance/README.md, status scenarios).

const { identityOf, canonicalText, coreKey } = require('./identity');
const strictJson = require('./strict-json');
const vocabulary = require('./vocabulary');
const { SCALE, isLevelByGate } = require('./assurance');
const { floorFor, gradeAct, isMalformed } = require('./acts');
const { LEVELS, rank, hardGateFloor } = require('./intent');
const { projectSample, validDeclaration, policyViolations } = require('./varying');

const CONFIRM = 'confirm-baseline';
const MATCH = 'match-check';

function sortedCopy(list) {
  return [...list].sort();
}

const SCHEDULE_FIELDS = ['condition', 'limit_days'];
const SCOPE_FIELDS = ['configuration', 'scopes'];
// In a check's name: what stands before the last one is the check that it is planted in (decision 0104 rule 2).
const DEFECT_MARK = '::defect:';

function hasSchedule(criterion) {
  return SCHEDULE_FIELDS.some((key) => Object.hasOwn(criterion, key));
}

// Only an observation that meets its schedule closes a deferred criterion. One that states no
// schedule has none to meet, and stays open (decision 0050 row 10).
function deferred(criterion) {
  return criterion.gate === 'deferred';
}

function wholeSecond(value) {
  return Number.isSafeInteger(value) && value >= 0;
}

function firstDelivery(ledger, confirmation, intent, baseline) {
  if (confirmation === undefined) return null;
  const start = ledger.findIndex((entry) => entry.kind === 'act' && entry.body === confirmation);
  const target = identityOf(confirmation);
  const entry = ledger.slice(start + 1).find(({ kind, body }) => kind === 'delivery'
    && Object.keys(body).length === 4 && body.intent === intent && body.baseline === baseline
    && body.confirmation === target && wholeSecond(body.delivered_at));
  return entry?.body ?? null;
}

function closeDeferred(ledger, index, state, scope, schedule) {
  const subject = {
    intent: scope.id, baseline: scope.baseline, criterion: scope.name,
    criterion_identity: schedule.binding.criterion_identity, delivery: schedule.binding.delivery,
    grant: schedule.binding.grant,
  };
  const floor = rank(floorFor(state.policy.floors, 'close-deferred'));
  const source = Object.hasOwn(state.policy, 'deferred_observation_source') ? state.policy.deferred_observation_source : 'declared';
  let accepted = null;
  const after = Math.max(index, scope.grant ?? index);
  for (const { kind, body } of ledger.slice(after + 1)) {
    if (kind !== 'act' || !isObject(body) || body.kind !== 'close-deferred' || body.result !== 'agreed'
      || body.lineage?.intent !== scope.id || body.lineage.kind !== 'close-deferred'
      || isMalformed(body) || typeof body.actor?.id !== 'string' || body.actor.id === ''
      || typeof body.worker?.id !== 'string' || body.worker.id !== scope.intent.worker) continue;
    const at = body.observed_at;
    if (!wholeSecond(at) || at < schedule.delivered_at || at > schedule.due_at || at > state.as_of
      || body.target !== identityOf({ ...subject, observed_at: at })) continue;
    const separation = levelFor(body, scope.intent, state.policy);
    if (rank(separation) < floor || (source !== 'declared' && !(source === 'attested' && rank(separation) >= rank('apart')))) continue;
    if (accepted === null || rank(separation) > rank(accepted.separation)
      || (separation === accepted.separation && at < accepted.observed_at)) {
      accepted = { observed_at: at, separation, observer: body.actor.id, observation: identityOf(body) };
    }
  }
  return accepted;
}

// The state of a deferred criterion's schedule. Its due date has to be a second that can be written down exactly. Where no
// delivery has happened yet, that is tried from the earliest time one can still have, and no due date is reported (decision
// 0075). `first` is the first delivery on record, `delivered` the same unless it is dated after the report.
function deferredSchedule(criterion, first, delivered, asOf, maximum) {
  const valid = typeof criterion.condition === 'string' && criterion.condition !== ''
    && wholeSecond(criterion.limit_days) && criterion.limit_days > 0;
  let due = null;
  let state;
  if (!valid) state = 'invalid_schedule';
  else if (wholeSecond(maximum) && maximum > 0 && criterion.limit_days > maximum) state = 'policy_blocked';
  else {
    const seconds = BigInt(first ?? asOf ?? 0) + BigInt(criterion.limit_days) * 86400n;
    if (seconds > BigInt(Number.MAX_SAFE_INTEGER)) state = 'invalid_schedule';
    else if (delivered === null) state = 'unrecorded';
    else {
      due = Number(seconds);
      if (asOf === null) state = 'clock_missing';
      else state = asOf > due ? 'overdue' : 'pending';
    }
  }
  return { state, delivered_at: delivered, due_at: due };
}

function criterionView(criterion, gate = criterion.gate) {
  const fields = { words: typeof criterion.words === 'string' ? criterion.words : '', gate, checked_by: sortedCopy(criterion.checked_by) };
  if (Object.hasOwn(criterion, 'varying')) fields.varying = criterion.varying;
  // Decision 0048: a scoped criterion's baseline binds the judged project and the authored scopes.
  for (const key of SCOPE_FIELDS) {
    if (Object.hasOwn(criterion, key)) fields[key] = criterion[key];
  }
  for (const key of SCHEDULE_FIELDS) {
    if (Object.hasOwn(criterion, key)) fields[key] = criterion[key];
  }
  // Issue 249: the evidence links the owner declares not applicable are part of what the
  // owner confirms, exactly as the scenario gives them. Decision 0099 says what one of them changes.
  if (Object.hasOwn(criterion, 'not_applicable')) fields.not_applicable = criterion.not_applicable;
  return fields;
}

function sampleDeclaration(plan) {
  if (isObject(plan) && typeof plan.binding === 'string' && plan.binding !== '' && Object.keys(plan).length === 3) {
    const { runs, agree } = plan;
    return validDeclaration({ runs, agree }) ? { runs, agree } : null;
  }
  return validDeclaration(plan) ? plan : null;
}

// The check that a name says its own is planted in, or null where it says that it is no planted defect.
function toldByName(name) {
  const at = name.lastIndexOf(DEFECT_MARK);
  return at < 0 ? null : name.slice(0, at);
}

// The kind that a check's preimage gives, or null where it gives none that is text.
function kindOf(obligation) {
  const kind = isObject(obligation.preimage) ? obligation.preimage.kind : null;
  return typeof kind === 'string' ? kind : null;
}

// What these checks are, and the ones that they are planted in, wherever their names don't say it. `defects` gives for each
// the check it is planted in, or null for no planted defect (decision 0104). `kinds` gives the kind of each that isn't
// `check` (decision 0099). Of a check that the project doesn't have they say nothing. A field that would be empty is left
// out, so a goal with nothing but checks of code that are what their names say keeps the baseline it had before.
function checksUnsaid(names, obligations) {
  const defects = {};
  const kinds = {};
  const seen = new Set();
  const left = [...names];
  while (left.length > 0) {
    const name = left.pop();
    if (seen.has(name) || !Object.hasOwn(obligations, name)) continue;
    seen.add(name);
    const of = typeof obligations[name].defect_of === 'string' ? obligations[name].defect_of : null;
    if (of !== toldByName(name)) put(defects, name, of);
    const kind = kindOf(obligations[name]);
    if (kind !== 'check') put(kinds, name, kind);
    if (of !== null) left.push(of);
  }
  return { ...(Object.keys(defects).length > 0 ? { defects } : {}), ...(Object.keys(kinds).length > 0 ? { kinds } : {}) };
}

// The baseline of an intent: the identity of everything that sets its bar.
function baselineOf(intent, obligations) {
  const criteria = {};
  for (const [name, criterion] of Object.entries(intent.criteria)) {
    put(criteria, name, criterionView(criterion));
  }
  const checks = Object.values(intent.criteria).flatMap((criterion) => criterion.checked_by);
  return identityOf({ owner: intent.owner, words: typeof intent.words === 'string' ? intent.words : '', children: sortedCopy(intent.children), criteria,
    ...checksUnsaid(checks, obligations) });
}

// Decision 0099 rule 3: a criterion has a check that isn't one of code, and none that looked at code. A planted defect shows
// that its check notices a mistake, not that the code has none. Of a check that the project doesn't have nobody knows it.
function noLookAtCode(criterion, obligations) {
  const checks = criterion.checked_by.filter((name) => Object.hasOwn(obligations, name)).map((name) => obligations[name]);
  const ofCode = (check) => vocabulary.CODE_KINDS.includes(kindOf(check));
  return checks.some((check) => !ofCode(check)) && !checks.some((check) => ofCode(check) && typeof check.defect_of !== 'string');
}

function needsSample(criterion, obligation) {
  return Object.hasOwn(criterion, 'varying') && (!isObject(criterion.varying) || Object.hasOwn(criterion.varying, obligation));
}

// The target of an act that says a check tests a criterion.
function pairingTarget(intentId, criterion, obligation, obligations) {
  return identityOf({ intent: intentId, criterion, obligation, ...checksUnsaid([obligation], obligations) });
}

// The level an act record is graded at for an intent: as in acts scenarios,
// but `self` if its worker is not the intent's worker.
function levelFor(record, intent, policy) {
  try {
    if (!record.worker || record.worker.id !== intent.worker) return 'self';
    return gradeAct(record, policy).level;
  } catch (error) {
    return 'self'; // a record that cannot be understood earns nothing
  }
}

// A gate nobody can read is hard: a mistake in writing a gate can only make delivery harder.
function effectiveGate(gate) {
  return vocabulary.GATES.includes(gate) ? gate : 'hard';
}

function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

const RECORD_FIELDS = ['obligation', 'platform', 'writer', 'core_key', 'preimage'];

// An evidence entry is a record only if its body is an object with a verdict of
// passed or failed and all the named fields, and is no pass that states how far it looked
// without saying that it finished (decision 0080). Anything else is neither counted nor rejected.
function isRecord(entry) {
  const body = entry.body;
  return entry.kind === 'evidence' && isObject(body) && vocabulary.VERDICTS.includes(body.verdict)
    && RECORD_FIELDS.every((field) => (field === 'preimage' ? isObject(body[field]) : typeof body[field] === 'string'))
    && !isUnfinishedPass(body);
}

function isUnfinishedPass(body) {
  return body.verdict === 'passed' && Object.hasOwn(body, 'reach') && !(isObject(body.reach) && body.reach.finished === true);
}

// A record is rejected if its core key is not the identity of its own preimage,
// or its preimage is one that must be refused (an unsorted set, a platform in the key).
function isRejected(body) {
  try {
    return rejectedOrThrow(body);
  } catch (error) {
    return true; // a preimage that cannot be keyed
  }
}

function rejectedOrThrow(body) {
  return body.core_key !== identityOf(body.preimage) || coreKey(JSON.stringify(body.preimage)).refused !== undefined;
}

// The level an evidence record states; `asserted` if it states none or one off the scale.
function statedLevel(body) {
  return SCALE.includes(body.level) ? body.level : 'asserted';
}

// The weakest and the strongest of some levels on the assurance scale.
function weakestOf(levels) {
  return levels.reduce((a, b) => (SCALE.indexOf(b) < SCALE.indexOf(a) ? b : a));
}
function strongestOf(levels) {
  return levels.reduce((a, b) => (SCALE.indexOf(b) > SCALE.indexOf(a) ? b : a));
}
function isBelow(level, asked) {
  return SCALE.indexOf(level) < SCALE.indexOf(asked);
}

// The evidence records that count for one obligation.
function countingRecords(name, preimage, records, state) {
  const current = identityOf(preimage);
  const writers = [state.self.writer, ...state.policy.trusted_writers];
  return records
    .filter((body) => body.obligation === name
      && writers.includes(body.writer)
      && body.platform === state.self.platform
      && body.core_key === current);
}

// Status of one obligation from the records that count for it.
function obligationStatus(records) {
  const verdicts = records.map((body) => body.verdict);
  if (verdicts.length === 0) return { status: 'unknown', reason: 'never-run' };
  if (verdicts.every((verdict) => verdict === 'passed')) return { status: 'passed' };
  if (verdicts.every((verdict) => verdict === 'failed')) return { status: 'failed' };
  return { status: 'conflict' };
}

// What an entry that explains a missing verdict holds: `unsupported` (decision 0042) has
// six fields, `undecided` (decision 0080) eight. An entry of another shape explains nothing.
function explains({ kind, body }) {
  if (!isObject(body) || !vocabulary.isReason(body.reason)) return false;
  if (kind === 'unsupported') return Object.keys(body).length === 6;
  return kind === 'undecided' && Object.keys(body).length === 8
    && vocabulary.OUTCOMES.includes(body.outcome) && vocabulary.STATED_BY.includes(body.by);
}

// The entry that says why `name` has no verdict: the latest of either kind for its current
// key, by the writer scheduling this invocation on this platform.
function latestExplanation(ledger, name, preimage, self) {
  const key = identityOf(preimage);
  return ledger.findLast((entry) => explains(entry)
    && typeof entry.body.writer === 'string' && entry.body.writer === self.writer
    && typeof entry.body.platform === 'string' && entry.body.platform === self.platform
    && entry.body.obligation === name && entry.body.core_key === key
    && isObject(entry.body.preimage) && !isRejected(entry.body));
}

// How far the result looked that an obligation shows: the reach of the latest record that
// gives its level, word for word, or that none is stated (decision 0080).
function statedReach(records) {
  const level = strongestOf(records.map(statedLevel));
  const { reach } = records.findLast((body) => statedLevel(body) === level);
  return vocabulary.isReach(reach) ? reach : 'not-stated';
}

// What the results that count take for granted (decision 0093, rule 3): every text in their own
// lists, and whether each of them has a list. One of another shape says nothing.
function grantedBy(records) {
  const lists = records.map((body) => body.trusted_base).filter(vocabulary.isGranted);
  return { items: sortedCopy(new Set(lists.flat())), stated: lists.length === records.length };
}

// What the records that a pass has its level from say about their strength (decision 0097, rule 5): each class with its rank
// once, the strongest rank first, and those of one rank by class. A record that gives no such pair adds nothing.
function strengthsOf(records) {
  const stated = records.map((body) => body.strength)
    .filter((strength) => isObject(strength) && typeof strength.class === 'string' && vocabulary.RANKS.includes(strength.rank));
  return vocabulary.RANKS.toReversed().flatMap((word) => sortedCopy(new Set(stated.filter((strength) => strength.rank === word).map((strength) => strength.class)))
    .map((name) => ({ class: name, rank: word })));
}

// Whether an obligation's results, or one of them, reach the policy's minimum (decision 0094, rule 5).
function isolatedEnough(judged, policy) {
  return vocabulary.isolationRank(judged.isolation) >= vocabulary.isolationRank(policy.min_isolation);
}

// The records that decide which level and which reach an obligation shows: of a pass those that
// reach the policy's isolation minimum, where there are any (decision 0094, rule 5).
function decidingRecords(status, records, policy) {
  const enough = status === 'passed' ? records.filter((body) => isolatedEnough(body, policy)) : [];
  return enough.length > 0 ? enough : records;
}

// The level an obligation shows: the strongest of the records that decide it if it passed, otherwise none.
function obligationLevel(status, records) {
  return status === 'passed' ? strongestOf(records.map(statedLevel)) : 'none';
}

function timingValue(field, encoded) {
  const { value } = strictJson.read(encoded, { maxDepth: 0 });
  if (value === null && encoded === 'null') return null;
  if (field === 'condition' && typeof value === 'string' && value.length > 0) {
    return canonicalText(value) === encoded ? value : undefined;
  }
  if (field === 'limit_days' && typeof value === 'bigint' && value > 0n) {
    return String(value) === encoded ? Number(value) : undefined;
  }
  return undefined;
}

function validScheduleChange(before, current) {
  if (current.gate !== 'deferred') return !hasSchedule(current);
  if (!hasSchedule(current)) return before.gate === 'deferred' && !hasSchedule(before);
  return typeof current.condition === 'string' && current.condition.length > 0
    && wholeSecond(current.limit_days) && current.limit_days > 0;
}

function criterionChanges(delta, intent, effective) {
  if (!Array.isArray(delta.changes) || delta.changes.length === 0) return null;
  const edits = new Map();
  const seen = new Set();
  for (const change of delta.changes) {
    if (!isObject(change) || Object.keys(change).length !== 3 || typeof change.what !== 'string'
      || typeof change.from !== 'string' || typeof change.to !== 'string' || change.from === change.to
      || seen.has(change.what)) return null;
    const path = /^criteria\/([^/]+)\/(gate|condition|limit_days)(?![\s\S])/u.exec(change.what);
    if (!path) return null;
    seen.add(change.what);
    const [, id, field] = path;
    const parse = field === 'gate'
      ? (value) => vocabulary.GATES.includes(value) ? value : undefined
      : (value) => timingValue(field, value);
    const before = parse(change.from);
    const after = parse(change.to);
    if (before === undefined || after === undefined) return null;
    // Historical deltas are checked for shape without applying them to today's baseline.
    if (!intent) continue;
    if (!Object.hasOwn(intent.criteria, id)) return null;
    const current = edits.get(id) ?? criterionView(effective.get(id) ?? intent.criteria[id]);
    if ((Object.hasOwn(current, field) ? current[field] : null) !== before) return null;
    if (after === null) delete current[field];
    else current[field] = after;
    edits.set(id, current);
  }
  for (const [id, current] of edits) {
    if (!validScheduleChange(effective.get(id) ?? intent.criteria[id], current)) return null;
  }
  return edits;
}

function retainsAmendment({ kind, body }) {
  return kind === 'act' && isObject(body) && body.kind === 'grant-amendment' && Object.hasOwn(body, 'amendment');
}

function amendmentCount(proposals, ledger) {
  const key = (ticket, delta) => identityOf([typeof ticket === 'string' ? ticket : null, delta]);
  const saved = new Set(ledger.filter(retainsAmendment).map(({ body }) => key(body.ticket, body.amendment)));
  return saved.size + proposals.filter((delta) => !saved.has(key(delta?.ticket, delta))).length;
}

function historyConfirmation(body, id, intent, policy, confirmationFloor) {
  return body?.kind === CONFIRM && body.result === 'agreed'
    && typeof body.target === 'string' && /^sha256:[0-9a-f]{64}(?![\s\S])/u.test(body.target)
    && typeof body.ticket === 'string' && body.ticket.length > 0
    && !isMalformed(body)
    && body.lineage?.intent === id && body.lineage.kind === CONFIRM
    && body.actor?.id === intent.owner && body.worker?.id === intent.worker
    && rank(levelFor(body, intent, policy)) >= rank(confirmationFloor);
}

function amendmentEffects(ledger, id, intent, baseline, policy) {
  const effects = { criteria: new Map(), criterionSources: new Map(), tickets: new Set(), applied: new Map(), resolved: 0 };
  const confirmationFloor = floorFor(policy.floors, CONFIRM);
  const grantFloor = floorFor(policy.floors, 'grant-amendment');
  for (const [index, entry] of ledger.entries()) {
    if (!retainsAmendment(entry)) continue;
    const act = entry.body;
    const delta = act.amendment;
    if (typeof act.ticket !== 'string' || act.ticket === '') continue;
    effects.tickets.add(act.ticket);
    if (!isObject(delta) || delta.ticket !== act.ticket || delta.intent !== id
      || Object.keys(delta).length !== 6 || typeof delta.name !== 'string' || !delta.name
      || !intent.owner || !intent.worker
      || typeof delta.reason !== 'string' || delta.granted_by !== intent.owner
      || !['agreed', 'refused'].includes(act.result)) continue;
    const closes = ledger.filter(({ kind, body }) => kind === 'act' && body?.kind === 'grant-amendment'
      && body.ticket === act.ticket && ['agreed', 'refused'].includes(body.result));
    if (closes.length !== 1 || isMalformed(act) || act.lineage?.intent !== id || act.lineage.kind !== 'grant-amendment'
      || act.actor.id !== intent.owner || act.worker.id !== intent.worker) continue;
    if (act.target !== identityOf({ baseline, amendment: delta })) {
      const earlier = ledger.slice(0, index).some(({ kind, body }) => kind === 'act'
        && historyConfirmation(body, id, intent, policy, confirmationFloor)
        && typeof body.target === 'string' && body.target !== baseline
        && act.target === identityOf({ baseline: body.target, amendment: delta }));
      const later = ledger.slice(index + 1).some(({ kind, body }) => kind === 'act' && body?.target === baseline
        && historyConfirmation(body, id, intent, policy, confirmationFloor));
      if (later && earlier && criterionChanges(delta, null, null)) effects.resolved += 1;
      continue;
    }
    const hadConfirmation = ledger.slice(0, index).some(({ kind, body }) => kind === 'act'
      && body?.kind === CONFIRM && body.result === 'agreed' && body.lineage?.intent === id && body.target === baseline
      && body.actor?.id === intent.owner && rank(levelFor(body, intent, policy)) >= rank(confirmationFloor));
    if (!hadConfirmation) continue;
    const changes = criterionChanges(delta, intent, effects.criteria);
    if (!changes) continue;
    effects.resolved += 1;
    const grade = levelFor(act, intent, policy);
    if (act.result === 'agreed' && rank(grade) >= rank(grantFloor)) {
      for (const [id, criterion] of changes) {
        effects.criteria.set(id, criterion);
        effects.criterionSources.set(id, index);
      }
      effects.applied.set(act, grade);
    }
  }
  return effects;
}

function judgeIntent(id, intent, obligations, levels, ledger, state) {
  const policy = state.policy;
  const baseline = baselineOf(intent, state.obligations);
  // Every agreed act record in the ledger; an entry whose body is not an object takes part in no rule.
  const agreed = ledger.filter((entry) => entry.kind === 'act' && isObject(entry.body) && entry.body.result === 'agreed')
    .map((entry) => entry.body);
  // Those that name this intent in their lineage.
  const acts = agreed.filter((act) => isObject(act.lineage) && act.lineage.intent === id);

  // The acts that would confirm the intent but for the floor, at their levels.
  const confirmations = acts
    .filter((act) => act.kind === CONFIRM && act.target === baseline && (act.actor || {}).id === intent.owner);
  const confirmLevels = confirmations.map((act) => levelFor(act, intent, policy));
  const floor = floorFor(policy.floors, CONFIRM);
  const confirmation = confirmations.find((_, index) => rank(confirmLevels[index]) >= rank(floor));
  const confirmed = confirmation !== undefined;

  const effects = amendmentEffects(ledger, id, intent, baseline, policy);
  // Checks of this intent's criteria. Descendant totals are folded separately.
  const varyingSamples = {};
  const scheduledReports = {};
  const observations = [];
  let deferredKnown = false;
  let deferredUnresolved = false;
  const selected = firstDelivery(ledger, confirmation, id, baseline);
  const deliveryIndex = ledger.findIndex((entry) => entry.body === selected);
  const first = selected?.delivered_at ?? null;
  const delivered = first !== null && state.as_of !== null && first > state.as_of ? null : first;
  let varyingUnresolved = false;
  const trusted = [state.self.writer, ...(policy.trusted_writers || [])];
  // Decision 0055 rule 4: with the non-vacuity minimum on, a passed obligation counts
  // for a criterion only when it is shown. A planted defect obligation carries no
  // non_vacuous and is not held back: it is the showing.
  // Decision 0094 rule 5: nor does a pass below the isolation minimum count. A sample
  // holds only results that reached it (rule 7), so there the check's own results decide nothing.
  const heldBack = (obligation, state, sampled) => state === 'passed' && Object.hasOwn(obligations, obligation)
    && ((policy.non_vacuity === true && obligations[obligation].non_vacuous !== undefined
        && obligations[obligation].non_vacuous !== 'shown')
      || (!sampled && !isolatedEnough(obligations[obligation], policy)));
  const all = Object.entries(intent.criteria).map(([name, original]) => {
    const criterion = effects.criteria.get(name) ?? original;
    const amendedAt = effects.criterionSources.get(name);
    const liveSchedule = deferred(criterion);
    deferredKnown ||= deferred(original) || liveSchedule;
    let observed = false;
    let canBeMet = false;
    if (liveSchedule) {
      const details = deferredSchedule(criterion, first, delivered, state.as_of, policy.max_deferred_days);
      canBeMet = !['invalid_schedule', 'policy_blocked'].includes(details.state);
      if (confirmation !== undefined) {
        details.binding = {
          confirmation: identityOf(confirmation),
          criterion_identity: identityOf(criterionView(criterion)),
          delivery: selected === null ? null : identityOf(selected),
          grant: amendedAt === undefined ? null : identityOf(ledger[amendedAt].body),
        };
        if (deliveryIndex >= 0 && delivered !== null && details.due_at !== null && state.as_of !== null) {
          const observation = closeDeferred(ledger, deliveryIndex, state, { id, intent, baseline, name, grant: amendedAt }, details);
          if (observation !== null) {
            Object.assign(details, observation, { state: 'observed' });
            observations.push(observation.separation);
            observed = true;
          }
        }
      }
      put(scheduledReports, name, details);
    }
    deferredUnresolved ||= liveSchedule && !observed;
    const samples = {};
    if (Object.hasOwn(criterion, 'varying')) {
      const confirmedAt = ledger.findIndex((entry) => entry.kind === 'act' && entry.body === confirmation);
      const start = Math.max(confirmedAt, amendedAt ?? confirmedAt) + 1;
      for (const obligation of criterion.checked_by.filter((name) => needsSample(criterion, name))) {
        const declaration = sampleDeclaration(criterion.varying?.[obligation]);
        const violations = declaration ? policyViolations(declaration, Object.hasOwn(policy, 'varying') ? policy.varying : {}) : [];
        const preimage = state.obligations[obligation]?.preimage;
        const key = preimage ? coreKey(JSON.stringify(preimage)).core_key : undefined;
        const target = confirmed && typeof state.self.platform === 'string' && key !== undefined && declaration && violations.length === 0
          ? identityOf({ intent: id, baseline, criterion: name, criterion_identity: identityOf(criterionView(criterion)),
            obligation, core_key: key, platform: state.self.platform, confirmation: identityOf(confirmation),
            grant: amendedAt === undefined ? null : identityOf(ledger[amendedAt].body),
            // Decision 0094 rule 7: with a minimum, a result from before it is one of another sample.
            ...(vocabulary.isolationRank(policy.min_isolation) > 0 ? { min_isolation: policy.min_isolation } : {}) }) : null;
        const sample = projectSample(target, declaration, ledger.slice(start),
          (writer) => typeof writer === 'string' && writer !== '' && trusted.includes(writer));
        if (violations.length) sample.policy_violations = violations;
        put(samples, obligation, sample);
      }
      const reported = Object.values(samples);
      if (reported.length > 0) put(varyingSamples, name, samples);
      varyingUnresolved ||= reported.length === 0 || reported.some((sample) => sample.verdict === 'pending');
    }
    const verdicts = criterion.checked_by.map((obligation) => {
      if (!needsSample(criterion, obligation)) return statusOf(obligations, obligation);
      const { verdict } = samples[obligation];
      return verdict === 'pending' ? 'unknown' : verdict;
    });
    // Read from the checks themselves: an open or closed observation hides no failure.
    const failing = verdicts.some((verdict) => verdict === 'failed' || verdict === 'conflict');
    // A schedule that an observation can meet covers a criterion that nothing checks; without one it is uncovered (decision 0075).
    const states = liveSchedule && (canBeMet || verdicts.length > 0) ? [observed ? 'passed' : 'unknown']
      : verdicts.map((verdict, i) => (heldBack(criterion.checked_by[i], verdict, needsSample(criterion, criterion.checked_by[i])) ? 'unknown' : verdict));
    // What its gate calls for: something checks it and every obligation counts as passed for it, or an observation has closed it.
    const passing = states.length > 0 && states.every((state) => state === 'passed');
    return { name, gate: effectiveGate(criterion.gate), passing, states, failing };
  });
  const uncovered = all.some((criterion) => criterion.states.length === 0);

  // Separation pairings: the best agreed match-check level for each criterion and obligation
  // that checks it; a pairing with no such act is at `self`.
  const matchFloor = floorFor(policy.floors, MATCH);
  const matchByCriterion = new Map();
  for (const [name, criterion] of Object.entries(intent.criteria)) {
    matchByCriterion.set(name, criterion.checked_by.map((obligation) => {
      const target = pairingTarget(id, name, obligation, state.obligations);
      const levels = agreed.filter((act) => act.kind === MATCH && act.target === target).map((act) => levelFor(act, intent, policy));
      return highest(levels);
    }));
  }

  // The level shown: the weakest criterion, each the weakest of its obligations. A criterion
  // with any pairing below the match-check floor shows at most `asserted` (decision 0055 rule 3).
  // After all of that, one that nobody looked at code for shows `none`, unless its owner has confirmed that it is about
  // the specification itself. The report names it with the level that it has otherwise (decision 0099).
  const noCodeChecked = {};
  // What each obligation reaches for its criterion, before anything allows the criterion less (decision 0100, rule 9). An
  // observation gives a deferred criterion its level, so none stands here.
  const checkLevels = {};
  const belowMatchFloor = (name) => (matchByCriterion.get(name) ?? []).some((pairing) => rank(pairing) < rank(matchFloor));
  const criterionLevels = Object.keys(intent.criteria).sort().map((name) => {
    const criterion = effects.criteria.get(name) ?? intent.criteria[name];
    const own = criterion.checked_by.map((obligation) => {
      if (deferred(criterion)) return 'none';
      // Held back by a minimum, an obligation shows no level for its criterion.
      const effective = needsSample(criterion, obligation)
        ? (varyingSamples[name]?.[obligation]?.verdict === 'passed' ? 'passed' : 'unknown')
        : statusOf(obligations, obligation);
      if (heldBack(obligation, effective, needsSample(criterion, obligation))) return 'none';
      if (needsSample(criterion, obligation)) return varyingSamples[name]?.[obligation]?.verdict === 'passed' ? 'sampled' : 'none';
      return Object.hasOwn(levels, obligation) ? levels[obligation] : 'none';
    });
    if (!deferred(criterion)) put(checkLevels, name, Object.fromEntries(criterion.checked_by.map((obligation, i) => [obligation, own[i]])));
    const level = Object.hasOwn(scheduledReports, name) && scheduledReports[name].state === 'observed' ? 'asserted'
      : (own.length === 0 ? 'none' : weakestOf(own));
    const capped = effects.criteria.has(name) ? weakestOf([level, 'asserted']) : level;
    const reached = belowMatchFloor(name) ? weakestOf([capped, 'asserted']) : capped;
    if (deferred(criterion) || !noLookAtCode(criterion, state.obligations)) return { name, level: reached };
    const declared = confirmed && Array.isArray(criterion.not_applicable) && criterion.not_applicable.includes(vocabulary.LINKS[0]);
    put(noCodeChecked, name, { level: reached, declared });
    return { name, level: declared ? reached : 'none' };
  });
  const shownLevel = criterionLevels.length === 0 ? 'none' : weakestOf(criterionLevels.map((item) => item.level));
  const shown = {
    level: shownLevel,
    weakest_criterion: (criterionLevels.find((item) => item.level === shownLevel) || { name: null }).name,
  };
  const levelsByCriterion = Object.fromEntries(criterionLevels.map(({ name, level }) => [name, level]));

  // A criterion that has what its gate calls for is met at the level that the policy asks of that gate, compared with the one
  // that the report shows. Below it the report says what keeps it there: each check that reaches less for it, and each rule
  // that allows it less whatever its checks reach. Of one that lacks something else the report says that already (decision 0097).
  const belowMinimum = {};
  for (const item of all) {
    const { name } = item;
    const level = levelsByCriterion[name];
    const asked = policy.min_shown?.[item.gate] ?? 'none';
    item.met = item.passing && !isBelow(level, asked);
    if (!item.passing || item.met) continue;
    const criterion = effects.criteria.get(name) ?? intent.criteria[name];
    const closed = deferred(criterion);
    const checks = {};
    for (const [obligation, reached] of closed ? [] : Object.entries(checkLevels[name])) {
      if (isBelow(reached, asked)) put(checks, obligation, reached);
    }
    const rules = [
      ['exception', 'asserted', effects.criteria.has(name)],
      ['match-check', 'asserted', belowMatchFloor(name)],
      ['observation', 'asserted', closed],
      ['varying', 'sampled', !closed && criterion.checked_by.some((obligation) => needsSample(criterion, obligation))],
      ['no-code-checked', 'none', Object.hasOwn(noCodeChecked, name) && !noCodeChecked[name].declared],
    ];
    put(belowMinimum, name, { level, asked, checks,
      capped_by: rules.filter(([, allowed, holds]) => holds && isBelow(allowed, asked)).map(([word]) => word) });
  }

  // Keep the ledger order within each group of agreed grants.
  const grantFloor = floorFor(policy.floors, 'grant-amendment');
  const label = (value) => (typeof value === 'string' ? value : null);
  const grants = acts.filter((act) => act.kind === 'grant-amendment').map((act) => {
    const actor = label((act.actor || {}).id);
    const separation = levelFor(act, intent, policy);
    return {
      ticket: label(act.ticket), target: label(act.target), actor, separation,
      counted: (Object.hasOwn(act, 'amendment') || effects.tickets.has(act.ticket)) ? effects.applied.has(act)
        : actor !== null && actor === intent.owner && rank(separation) >= rank(grantFloor),
    };
  });
  grants.sort((left, right) => Number(left.separation !== 'self') - Number(right.separation !== 'self'));
  const counted = grants.filter((record) => record.counted).length;
  const exceptions = { counted, below_floor: grants.length - counted, records: grants };

  const gates = {
    hard: all.filter((c) => c.gate === 'hard').length,
    soft: all.filter((c) => c.gate === 'soft').length,
    deferred: all.filter((c) => c.gate === 'deferred').length,
    // Its observation alone closes a deferred criterion, whatever level that gives it.
    deferred_open: all.filter((c) => c.gate === 'deferred' && !c.passing).length,
  };
  const score = { met: all.filter((c) => c.met).length, of: all.length };

  // Separation: one confirmation, and one match for each criterion and obligation that checks it.
  const matchLevels = [...matchByCriterion.values()].flat();
  const confirmLevel = highest(confirmLevels);
  const grantsAndObservations = [
    ...Array.from(effects.applied.values(), (level) => ({ kind: 'grant-amendment', level })),
    ...observations.map((level) => ({ kind: 'close-deferred', level })),
  ];
  const everyLevel = [confirmLevel, ...matchLevels, ...grantsAndObservations.map(({ level }) => level)];
  const weakest = everyLevel.reduce((a, b) => (rank(b) < rank(a) ? b : a));
  const separation = {
    weakest,
    act: confirmLevel === weakest ? CONFIRM : (matchLevels.includes(weakest) ? MATCH
      : grantsAndObservations.find(({ level }) => level === weakest).kind),
    apart_or_better: everyLevel.filter((level) => rank(level) >= rank('apart')).length,
    of: everyLevel.length,
    independence_verified: rank(weakest) >= rank('apart'),
  };
  const open = !confirmed || all.some((c) => c.gate === 'hard' && !c.met);
  // A failed or conflicting check behind a hard or a deferred gate fails the project; one
  // behind a soft gate does not (decision 0050 row 1).
  const failed = all.some((c) => (c.gate === 'hard' || c.gate === 'deferred') && c.failing);
  return { baseline, gates, score, shown, levelsByCriterion, checkLevels, noCodeChecked, belowMinimum, exceptions, separation, confirmed, uncovered, open, failed, amendmentsResolved: effects.resolved, varyingSamples, varyingUnresolved, scheduledReports, deferredKnown, deferredUnresolved, amendedCriteria: effects.criteria,
    overdue: Object.values(scheduledReports).some((item) => item.state === 'overdue'), unguarded: false, complete: false };
}

// The highest of some levels; `self` if there are none.
function highest(levels) {
  return levels.reduce((a, b) => (rank(b) > rank(a) ? b : a), LEVELS[0]);
}

// The status of an obligation; one the scenario does not define is unknown.
function statusOf(obligations, name) {
  return Object.hasOwn(obligations, name) ? obligations[name].status : 'unknown';
}

// The defined intents in postorder, from leaves towards their roots.
function treeOrder(intents) {
  const parents = new Map();
  const remaining = new Map(Object.keys(intents).map((name) => [name, 0]));
  for (const name of [...remaining.keys()].sort()) {
    for (const child of intents[name].children) {
      if (!remaining.has(child) || parents.has(child)) continue;
      parents.set(child, name);
      remaining.set(name, remaining.get(name) + 1);
    }
  }
  const order = [...remaining.keys()].filter((name) => remaining.get(name) === 0);
  for (const name of order) {
    if (!parents.has(name)) continue;
    const parent = parents.get(name);
    const left = remaining.get(parent) - 1;
    remaining.set(parent, left);
    if (left === 0) order.push(parent);
  }
  return { parents, order };
}

function includeChild(parent, child) {
  for (const count of ['hard', 'soft', 'deferred', 'deferred_open']) parent.gates[count] += child.gates[count];
  parent.score.met += child.score.met;
  parent.score.of += child.score.of;
  for (const flag of ['uncovered', 'open', 'unguarded', 'failed', 'overdue']) parent[flag] ||= child[flag];
}

function treeStatus(intent, minimum) {
  if (!intent.confirmed) return 'draft';
  if (intent.uncovered) return 'uncovered';
  if (intent.unguarded || intent.gates.hard < minimum) return 'unguarded';
  if (!intent.complete || intent.open) return 'open';
  if (intent.overdue) return 'overdue';
  return intent.gates.deferred_open > 0 ? 'delivered' : 'fulfilled';
}

// The project status from the intent reports over their respective subtrees.
function projectStatus(policy, reports) {
  if (policy.required.length === 0) return 'nothing-required';
  const failing = policy.required.some((id) => Object.hasOwn(reports, id) && reports[id].failed);
  if (failing) return 'failed';
  // A required intent the scenario does not define counts as not delivered.
  if (policy.required.every((id) => Object.hasOwn(reports, id) && ['delivered', 'fulfilled'].includes(reports[id].status))) return 'passed';
  return 'unknown';
}

// Sets a key as an own data property, so an obligation named `__proto__` is kept as data.
function put(object, key, value) {
  Object.defineProperty(object, key, { value, enumerable: true, writable: true, configurable: true });
}

function report(state, ledger) {
  const amendmentTotal = amendmentCount(state.amendments || [], ledger);
  const checked = ledger.filter(isRecord).map(({ body }) => ({ body, rejected: isRejected(body) }));
  const usable = checked.filter(({ rejected }) => !rejected).map(({ body }) => body);
  const obligations = {};
  const levels = {};
  for (const [name, details] of Object.entries(state.obligations)) {
    const records = countingRecords(name, details.preimage, usable, state);
    const judged = obligationStatus(records);
    const deciding = decidingRecords(judged.status, records, state.policy);
    if (judged.status === 'unknown') {
      const last = latestExplanation(ledger, name, details.preimage, state.self);
      if (last?.kind === 'unsupported') Object.assign(judged, { reason: 'unsupported', unsupported_reason: last.body.reason });
      else if (last !== undefined) Object.assign(judged, { reason: last.body.outcome, undecided: { reason: last.body.reason, by: last.body.by } });
    } else if (judged.status !== 'conflict') judged.reach = statedReach(deciding);
    if (judged.status === 'passed') judged.strength = strengthsOf(deciding);
    if (judged.status !== 'unknown') {
      judged.trusted_base = grantedBy(records);
      judged.isolation = vocabulary.strongestIsolation(records.map((body) => body.isolation));
    }
    put(obligations, name, judged);
    put(levels, name, obligationLevel(judged.status, deciding));
  }
  // Decision 0055 rule 4: non_vacuous for every obligation that is not itself a planted
  // defect, from the obligations whose defect_of names it. A planted defect obligation
  // carries no non_vacuous: it is the showing, and is not asked for defects of its own.
  for (const [name, details] of Object.entries(state.obligations)) {
    if (typeof details.defect_of === 'string') continue;
    const defects = Object.entries(state.obligations)
      .filter(([, other]) => other.defect_of === name)
      .map(([other]) => obligations[other]);
    obligations[name].non_vacuous = defects.length === 0 ? 'none-planted'
      : (defects.every((defect) => defect.status === 'passed' && isolatedEnough(defect, state.policy)) ? 'shown' : 'not-shown');
  }
  const reports = {};
  const { parents, order } = treeOrder(state.intents);
  for (const [id, intent] of Object.entries(state.intents)) {
    put(reports, id, judgeIntent(id, intent, obligations, levels, ledger, state));
  }
  for (const id of order) {
    const judged = reports[id];
    judged.complete = true;
    judged.unguarded ||= judged.gates.hard === 0;
    if (parents.has(id)) includeChild(reports[parents.get(id)], judged);
  }
  const shown = {};
  for (const [id, judged] of Object.entries(reports)) {
    const minimum = parents.has(id) ? 1 : hardGateFloor(state.policy);
    judged.status = treeStatus(judged, minimum);
    put(shown, id, {
      status: judged.status, baseline: judged.baseline, gates: judged.gates, score: judged.score, shown: judged.shown, exceptions: judged.exceptions, separation: judged.separation,
      criterion_levels: judged.levelsByCriterion,
      check_levels: judged.checkLevels,
      ...(Object.keys(judged.noCodeChecked).length ? { no_code_checked: judged.noCodeChecked } : {}),
      ...(Object.keys(judged.belowMinimum).length ? { below_minimum: judged.belowMinimum } : {}),
      ...(judged.amendedCriteria.size ? { amended_criteria: Object.fromEntries(judged.amendedCriteria) } : {}),
      ...(Object.keys(judged.scheduledReports).length ? { deferred_schedule: judged.scheduledReports } : {}),
      ...(Object.keys(judged.varyingSamples).length ? { varying_samples: judged.varyingSamples } : {}),
    });
  }
  const rejected = checked.filter((record) => record.rejected).length;
  const project = { status: projectStatus(state.policy, reports) };
  if (Object.values(reports).some((item) => item.deferredKnown)) {
    project.deferred_unresolved = Object.values(reports).some((item) => item.deferredUnresolved);
  }
  if (Object.values(state.intents).some((intent) => Object.values(intent.criteria).some((criterion) => Object.hasOwn(criterion, 'varying')))) {
    project.varying_unresolved = Object.values(reports).some((item) => item.varyingUnresolved);
  }
  if (amendmentTotal > 0) {
    const resolved = Object.values(reports).reduce((sum, item) => sum + item.amendmentsResolved, 0);
    project.amendments_pending = amendmentTotal - resolved;
  }
  return { obligations, intents: shown, project, rejected };
}

// Fills in the parts of an intent a scenario may leave out.
function withDefaults(intents) {
  for (const intent of Object.values(intents)) {
    intent.children = intent.children || [];
    intent.criteria = intent.criteria || {};
    for (const criterion of Object.values(intent.criteria)) criterion.checked_by = criterion.checked_by || [];
  }
  return intents;
}

// Checked before any step is taken, so that the refusal is not mistaken for a step that threw.
function validate(scenario) {
  hardGateFloor(scenario.policy);
  // Read as `none`, a minimum that is no word of the scale would ask for nothing (decision 0094).
  if (Object.hasOwn(scenario.policy, 'min_isolation') && !vocabulary.ISOLATION.includes(scenario.policy.min_isolation)) {
    throw new Error('min_isolation is not none, best-effort or enforced');
  }
  if (Object.hasOwn(scenario.policy, 'min_shown') && !isLevelByGate(scenario.policy.min_shown)) {
    throw new Error('min_shown maps hard, soft and deferred to levels of the scale');
  }
}

function runScenario(scenario, { finalOnly = false } = {}) {
  const state = {
    self: scenario.self,
    as_of: wholeSecond(scenario.as_of) ? scenario.as_of : null,
    amendments: Array.isArray(scenario.amendments) ? scenario.amendments : [],
    policy: { trusted_writers: [], required: [], ...scenario.policy },
    obligations: JSON.parse(JSON.stringify(scenario.obligations || {})),
    intents: withDefaults(JSON.parse(JSON.stringify(scenario.intents || {}))),
  };
  const ledger = [];
  const results = [];
  for (const [index, { do: step }] of scenario.steps.entries()) {
    if (step.append && typeof step.append.kind === 'string' && isObject(step.append.body)) ledger.push({ kind: step.append.kind, body: step.append.body });
    else if (step.change && typeof step.change.obligation === 'string' && Object.hasOwn(state.obligations, step.change.obligation) && isObject(step.change.preimage)) state.obligations[step.change.obligation].preimage = step.change.preimage;
    else if (step.set_gate && typeof step.set_gate.intent === 'string' && typeof step.set_gate.criterion === 'string' && vocabulary.GATES.includes(step.set_gate.to) && Object.hasOwn(state.intents, step.set_gate.intent) && Object.hasOwn(state.intents[step.set_gate.intent].criteria, step.set_gate.criterion)) state.intents[step.set_gate.intent].criteria[step.set_gate.criterion].gate = step.set_gate.to;
    if (!finalOnly || index === scenario.steps.length - 1) results.push(report(state, ledger));
  }
  return results;
}

module.exports = { baselineOf, pairingTarget, levelFor, report, validate, runScenario, latestExplanation };
