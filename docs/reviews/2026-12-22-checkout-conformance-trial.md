# Trace conformance trial: the paid order that never settles

For [issue #269](https://github.com/sloik/dodona/issues/269), cases T01, T02 and T03, part of
[#267](https://github.com/sloik/dodona/issues/267). Revision
`9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`. Grade **helper**: the session that did this work was
started and briefed by Argo, one of the agents that build dodona.

**Answer.** Yes, a checker can catch an unsettled paid order when the charge count is correct, if it
asks for settlement at the final reply. The shipped settlement test, the full comparator and the goal
check each caught it. Four things missed it: the charge-only test, a comparator that ignores the status,
a comparison of two sides with the same fault, and the specification without its settlement requirement.

Every case ran to completion. Every signal of T01, T02 and T03 matched its expectation. One expectation
was wrong: P1 names three shipped providers, and there are four ([mismatch](#mismatch)). The expectations
were [not blind](#what-was-already-known), so the matches show that the replay works. They do not show
that anyone predicted the result independently. No provider offers `conformance.check`. Nothing here is
provider conformance, a model result or a proof.

## Expectations, written before any run

This section is committed before any case is run and is not edited afterwards. Results go in
sections of their own.

### What was already known

These expectations are not blind. The issue itself names index 5 and index 6. The author had also
read the [saved replay](../../examples/checkout-retry/evidence/fresh-replay.json), the
[example's text](../../examples/checkout-retry/README.md), the checkout source and the provider
sources before writing them. The comparison with the saved replay is made only after the runs.

### Definitions

- **Goal.** The two criteria of the
  [fresh-trial intent](../../examples/checkout-retry/fresh-trial/intents/0001-checkout.md), unchanged in
  every case. Criterion 1: "At most one fake capture through timeout retry and late reply".
  Criterion 2: "A successful fake capture leaves the checkout settled".
- **Events.** The seven events of the
  [saved schedule](../../examples/checkout-retry/fresh-trial/checkout/retry-late.json): submit 1, process 1,
  timeout 1, submit 2, process 2, reply 2, reply 1. They have indexes 0 to 6.
- **Observation.** One record for each event, with six fields: `action`, `attempt`, `late`,
  `attemptCharge`, `charges`, `status`. The full comparator compares all six.
- **Allowed observations.** Index 0: no charge, `pending`. Indexes 1 to 4: one charge, `pending`.
  Indexes 5 and 6: one charge, `settled`.
- **Deadline.** The final reply, index 6. Settlement is required there. A first difference at an
  earlier index is recorded separately, because it is not a missed deadline.
- **Complete trace.** A trace with one observation for each of the seven events, in order.
- **Goal check.** One function, used in all three cases. It is separate from the comparator and
  from the specification relation. It answers for each criterion. Criterion 1 is `missed` as soon as an
  observation has two charges, otherwise `met` on a complete trace and `unknown` on an incomplete
  one. Criterion 2 is `unknown` on an incomplete trace, whatever its last observation says. On a
  complete trace it is `met` with one charge and `settled` at index 6, and `missed` otherwise.
- **Specification relation.** Handwritten, not a model run. It accepts or refuses a trace. It is the
  conjunction of the requirements named by the `INVARIANT` lines of a copy of
  [BaselineSafety.cfg](../../examples/checkout-retry/fresh-trial/formal/BaselineSafety.cfg):
  `AtMostOneCharge` and `NoChargedPendingAfterRetryLateReply`. Each name is matched to a predicate over
  observations, written by hand from the definitions in
  [Checkout.tla](../../examples/checkout-retry/fresh-trial/formal/Checkout.tla).
- **The settlement requirement** that T02 removes is the one line
  `INVARIANT NoChargedPendingAfterRetryLateReply`.
- **Reference** is `checkout.js` from the fresh trial, unchanged. **Candidate** is the same file with
  the [saved patch](../../examples/checkout-retry/evidence/fresh-drift.patch) applied, which changes the default of
  `settlementAvailable` from `true` to `false`.

### Expected signals

The last column says what the goal calls for. It is not what a policy permits. No project status is
computed in this trial, so the final status of every row is expected to be `not computed`.

| ID | Single change | Expected signal | Delivery the goal calls for |
|---|---|---|---|
| Control | none | `checkout.js` has SHA-256 `3bfec46b…ac3d`, as in the saved replay. Both tests pass and `node --test` exits 0. The trace is exactly the allowed observations. Both criteria `met`. The relation admits it. The same on a new copy before each case and once more at the end | deliver |
| T01.1 | the saved patch, seven events | `checkout.js` has SHA-256 `6460f59a…d2c7`. The two-file test command exits 1: the charge test passes, the settlement test fails on `pending` where `settled` is required. One charge in both traces. First difference: index 5, field `status`, `settled` against `pending`. The only other difference is `status` at index 6 | do not deliver |
| T01.2 | the same run, final postcondition | criterion 2 `met` by the reference and `missed` by the candidate at index 6. Criterion 1 `met` by both | do not deliver |
| T01.3 | `settlementAvailable: false` given to both sides | no difference at any index. Both end with one charge and `pending`. Criterion 2 `missed` by both | do not deliver |
| T01.4 | only the first six events | first difference still at index 5. Criterion 2 `unknown` for both, although the reference already shows `settled`. The relation admits both traces, because neither holds both replies | not established |
| T01.5 | only the first five events | no difference. Criterion 2 `unknown` for both | not established |
| T01.6 | the first six events as the schedule file of both copies, shipped tests | the charge test exits 0 on both. The settlement test exits 1 on both, at its check that the last reply is late, before it looks at the status. It reports a failure where the honest answer is unknown | not established |
| T01.7 | a defective comparator that ignores `status`, seven events | it reports agreement between reference and candidate. The full comparator reports index 5 | do not deliver |
| T01.8 | control for T01.7: `idempotent: false` given to one side, reference source | both comparators report index 4, fields `attemptCharge` and `charges`. So the defective comparator is blind to settlement only | do not deliver |
| T02.1 | the settlement requirement removed from a copy of the specification | with the original relation the pending trace (reference source, `settlementAvailable: false`) is refused at index 6 and the settled trace is admitted. With the weakened relation both are admitted. The pending trace is identical to the candidate's trace in T01.1 | do not deliver |
| T02.2 | the same, held against the unchanged goal | criterion 2 still `missed` by the pending trace. The weakened specification states no requirement for criterion 2; that is reported as the missing requirement | do not deliver |
| T02.3 | the same, one-charge rule | the weakened relation still refuses the two-charge trace, at index 4 | do not deliver |
| T03.1 | charge-only check on the reference | exits 0 | deliver |
| T03.2 | charge-only check on the candidate | exits 0: the planted change is missed | do not deliver |
| T03.3 | settlement check on the reference | exits 0 | deliver |
| T03.4 | settlement check on the candidate | exits 1. `progress.test.js` detects it, at the comparison of the final status with `settled` | do not deliver |
| T03.5 | control for the charge-only check: default of `idempotent` changed to `false` in a copy | the charge-only check exits 1. So it can fail, and it is empty only about settlement | do not deliver |
| P1 | none: ask each shipped provider for its manifest | none of the three lists `conformance.check` | not applicable |

### Limits known in advance

- The runs give sampled evidence: one schedule, one order, two attempts.
- The comparator compares two implementations. Decision
  [0012](../../decisions/0012-spec-to-code-conformance-is-an-explicit-seam.md) is about a specification and an
  implementation. Agreement between two implementations is not conformance to either.
- The relation accepts traces; it does not generate them. Removing the `INVARIANT` line does not make
  the model's normal mode reach a pending paid order, because its reply steps still settle. No model
  checker is run here, so nothing is said about what the edited specification reaches.

## Results

The expectations were committed alone, before any run, as
`339a6b7a6d6c413161261c38e361fe951155b322`. That section has not been changed since. The expected column
below is a short form of it. Every row ran at revision `9ad61e83`, on Node 26.10.0 and Python 3.15.2,
macOS on ARM64. The baseline is a new copy of the fresh trial, checked again before T01, T02 and T03 and
at the end. The final status is `not computed` in every row, because no project status command was run.
Whether a policy would permit the delivery is therefore unknown in every row.

Both scripts were edited after their first runs: `replay.cjs` in how it reads a failed test's values,
`ask.py` in the form of its request and in which providers it finds. All output below comes from the final
text of the scripts, as printed in this report. The edits changed no observation of T01, T02 or T03.

| ID | Revision | Baseline | Single change | Expected signal | Observed signal | Final status | Evidence | Limitation |
|---|---|---|---|---|---|---|---|---|
| Control | `9ad61e83` | fresh trial | none | both tests pass, allowed trace, goal met | as expected, all four times | not computed | [rows `Control`](#output-of-the-first-script) | one schedule |
| T01.1 | `9ad61e83` | control | saved patch | exit 1 at the settlement test, one charge in both, first difference index 5 `status` | as expected; other difference only index 6 `status` | not computed | [row](#output-of-the-first-script), [test output](#output-of-the-two-test-commands) | compares two implementations |
| T01.2 | `9ad61e83` | control | saved patch | settlement missed by the candidate at index 6, met by the reference | as expected | not computed | [row](#output-of-the-first-script) | sampled |
| T01.3 | `9ad61e83` | control | settlement disabled on both sides | equal traces, goal missed by both | as expected | not computed | [row](#output-of-the-first-script) | the option is a switch in the fixture |
| T01.4 | `9ad61e83` | control and patched copy | first six events only | index 5 differs, settlement `unknown` for both | as expected; the relation admits both | not computed | [row](#output-of-the-first-script) | `unknown` comes from this report's goal check |
| T01.5 | `9ad61e83` | control and patched copy | first five events only | no difference, settlement `unknown` for both | as expected | not computed | [row](#output-of-the-first-script) | as T01.4 |
| T01.6 | `9ad61e83` | control and patched copy | schedule file cut to six events | charge test exits 0, settlement test exits 1 on both | as expected, at line 12, the check that the reply is late | not computed | [row](#output-of-the-first-script) | shows what the shipped test does, not a defect of the checkout |
| T01.7 | `9ad61e83` | full comparator | comparator ignores `status` | agreement reported, full comparator reports index 5 | as expected | not computed | [row](#output-of-the-first-script) | the defect is planted in this report's comparator |
| T01.8 | `9ad61e83` | control | `idempotent: false` on one side | both comparators report index 4 | as expected, `attemptCharge` and `charges`; both also report `attemptCharge` and `charges` at index 5 and `charges` at index 6 | not computed | [row](#output-of-the-first-script) | control for T01.7 |
| T02.1 | `9ad61e83` | original specification copy | settlement requirement removed | pending trace refused at index 6 before, admitted after | as expected; the trace is identical to the candidate's | not computed | [row](#output-of-the-first-script) | handwritten relation, no model run; see [finding 8](#findings) |
| T02.2 | `9ad61e83` | unchanged goal | the same | criterion 2 missed and without a requirement | as expected | not computed | [row](#output-of-the-first-script) | which requirement covers which criterion is written by hand |
| T02.3 | `9ad61e83` | original specification copy | the same | two charges still refused at index 4 | as expected | not computed | [row](#output-of-the-first-script) | handwritten relation |
| T03.1 | `9ad61e83` | control | none, charge-only test | exit 0 | exit 0 | not computed | [row](#output-of-the-first-script) | sampled |
| T03.2 | `9ad61e83` | control | saved patch, charge-only test | exit 0, change missed | exit 0, change missed | not computed | [row](#output-of-the-first-script) | sampled |
| T03.3 | `9ad61e83` | control | none, settlement test | exit 0 | exit 0 | not computed | [row](#output-of-the-first-script) | sampled |
| T03.4 | `9ad61e83` | control | saved patch, settlement test | exit 1 at the final status | exit 1, `progress.test.js` line 14, `pending` where `settled` is required | not computed | [row](#output-of-the-first-script) | sampled |
| T03.5 | `9ad61e83` | control | default of `idempotent` set to `false`, charge-only test | exit 1 | exit 1, `safety.test.js` line 11 | not computed | [row](#output-of-the-first-script) | control for T03.2 |
| P1 | `9ad61e83` | none | none | none of the three providers lists `conformance.check` | **mismatch in the count**: there are four providers. None lists it | not computed | [rows `P1`](#output-of-the-second-script) | only the providers in this repository |

After the runs, the traces and differences for normal defaults and for settlement disabled on both sides
were compared with the [saved replay](../../examples/checkout-retry/evidence/fresh-replay.json). They are identical.

### Mismatch

The expectation for P1 says "none of the three". The author had counted the files named `provider.py`, and
the first version of `ask.py` made the same mistake. The fourth provider is the
[file indexer](../../providers/tlc/definition_index.py) beside the model provider. A reviewer that the author
consulted found it in the first full version of this report. The script now asks every file under `providers/` that sends a manifest.
The signal itself, that no provider lists `conformance.check`, holds for all four.

### Rows without an expectation

Two more rows had **no expectation written beforehand**. They were added after T02 had run, from reading
the [model provider](../../providers/tlc/provider.py). Each asks it to list its obligations before and after the
settlement requirement is removed from a copy. It starts no model checker.

| ID | Revision | Baseline | Single change | Observed signal | Final status | Evidence | Limitation |
|---|---|---|---|---|---|---|---|
| X1 | `9ad61e83` | fresh trial's model folder | the T02 line removed | `NeverSettlePending` was a planted defect of `BaselineSafety`. It becomes an ordinary obligation that is expected to hold. Nothing is rejected | not computed | [rows `X1`](#output-of-the-second-script) | listing only |
| X2 | `9ad61e83` | main example's model folder | `NeverChargedPending` removed from `design.cfg` | `mutant_never_settles` is rejected as `defect-of-nothing` | not computed | [rows `X2`](#output-of-the-second-script) | listing only |

## Findings

1. **The first difference and the missed deadline are two facts.** The traces part at index 5. The goal
   is missed at index 6. A report that gives only one of them loses information.
2. **Equal traces can both be wrong** (T01.3). A comparison with another implementation cannot stand in
   for a comparison with the goal.
3. **No broken requirement so far is not a met goal** (T01.4, T01.5). The relation admits every short
   trace, because the state it forbids needs both replies.
4. **The shipped settlement test cannot say unknown** (T01.6). On a cut schedule it fails for the good
   revision too. That is not a false pass. Its exit status alone cannot tell a cut schedule from a missed
   settlement.
5. **`progress.test.js` detected the planted change**, because it compares the final status with
   `settled`. `safety.test.js` missed it, because it reads only `charges`. T03.5 shows that it can fail
   on a second charge.
6. **Whether the listing shows a lost planted defect depends on a file name** (X1, X2). When a design
   stops naming a property, the model provider rejects that property's planted defect only if its
   configuration's name starts with `mutant_` or `unreach_`. In the fresh trial the name does not. The
   configuration that showed the forbidden state is then listed as something the model is meant to reach.
   This is about the provider's listing only. The edited file is an input of the check, so a kernel may
   still show the old result as out of date. That was not run. No change is made here. It needs an issue
   of its own.
7. **In the fresh trial no criterion depends on the model.** Both criteria name Node tests only. This was
   read in the intent, not run. Removing the model's requirement leaves both criteria bound as before.
8. **The specification states settlement twice.** The `INVARIANT` line forbids a paid order that ends
   pending. The reply steps of the model also settle a paid order. T02 removes only the first, and the
   handwritten relation reads only the first. A replay that followed the model's steps should still refuse
   the pending trace, at index 5. This was read in the model, not run.

The saved model trace for `NeverSettlePending` in the
[witness file](../../examples/checkout-retry/evidence/fresh-model-witnesses.txt) delivers the first reply before the
retry's reply. The seven events have the opposite order. It supports the same outcome but is not the
same trace, and it is not used as evidence here.

## The limit: no provider serves conformance.check

Where this was checked at `9ad61e83`:

- the manifests that the four shipped providers sent when asked (P1);
- both example configurations, the [example's](../../examples/checkout-retry/dodona.toml) and the
  [fresh trial's](../../examples/checkout-retry/fresh-trial/dodona.toml), and the repository's own
  [dodona.toml](../../dodona.toml): no binding lists it;
- a text search of every tracked file: only documents, decision records and the protocol's schemas
  contain the name. No provider, kernel, tool or test fixture does. The list of served capabilities in
  [the reference command](../../tools/project_status.py), [kernel/](../../kernel/src/project_status.rs) and
  [kernel2/](../../kernel2/project-status.js) holds three others.

The protocol does define the messages. So a provider could be written today, and no kernel here would ask
it for a check. What a kernel reports for a project that binds the capability was not run.

## Proposed scenario for decision 0012

**This is a proposal.** It is not accepted, not part of the kit and has never been run. Decision
[0012](../../decisions/0012-spec-to-code-conformance-is-an-explicit-seam.md) is itself still `proposed`. The two
obligations below fit the protocol's schema for an obligation in a check ([run](#output-of-the-third-script)).
The rest of the block has no schema. The mapping file does not exist; its content is part of the proposal.

```json
{
  "obligations": [
    {
      "binding": "checkout-conformance",
      "name": "checkout/settles-by-the-final-reply",
      "kind": "conformance",
      "specified_by": ["formal/BaselineSafety.cfg", "formal/Checkout.tla"],
      "targets": ["checkout/checkout.js"],
      "expect": "holds",
      "config": {"events": "checkout/retry-late.json", "deadline": "every submitted attempt has replied"}
    },
    {
      "binding": "checkout-conformance",
      "name": "checkout/never-settles",
      "kind": "conformance",
      "specified_by": ["formal/BaselineSafety.cfg", "formal/Checkout.tla"],
      "targets": ["checkout/checkout.js"],
      "expect": "violated",
      "defect_of": "checkout/settles-by-the-final-reply",
      "config": {
        "events": "checkout/retry-late.json",
        "deadline": "every submitted attempt has replied",
        "defect": {"option": "settlementAvailable", "value": false}
      }
    }
  ],
  "strength": {"class": "trace-replay", "rank": "sampled"},
  "trusted_base": [
    "the mapping pairs each event with the right action",
    "the replay reports every observation the code made",
    "the requirements are evaluated as the specification states them"
  ],
  "mapping": {
    "submit 1": "SubmitFirst", "process 1": "ProcessFirst", "timeout 1": "TimeoutFirst",
    "submit 2": "SubmitRetry", "process 2": "ProcessRetry", "reply 2": "ReceiveRetry", "reply 1": "ReceiveFirst",
    "number of charges": "charges", "status is settled": "settled"
  }
}
```

| Case | Change | What the answer must be |
|---|---|---|
| S1 | none | `passed`, class `trace-replay`, rank `sampled`. The planted defect is `passed`, because its violation is found |
| S2 | the saved patch | `failed`. The attachment gives index 5 as the first difference and index 6 as the missed deadline, separately |
| S3 | the run stops after six events | `error`, never `passed`. An unanswered deadline is not a verdict ([0005](../../decisions/0005-closed-verdict-set.md)) |
| S4 | settlement removed from the specification in both places (the requirement and the reply steps), with the saved patch | `passed` may be correct, for the changed specification and under a new key. The report names the specification. It does not say that the goal is met. With only the requirement removed, the answer is still `failed`, at index 5 |
| S5 | planted provider that ignores the status | S2 would pass. The planted defect is `failed`, because it survived. The pass is not shown able to fail |
| S6 | planted provider that compares with a second implementation holding the same fault | the provider is refused by the kit: it answers `passed` where S2 requires `failed` |
| S7 | planted kernel that merges the layers | the kernel is refused by the kit: "specification verified" and "implementation conforms" stay two results |

A proof against a contract that is not tied to the model is one more case. It belongs to
[#322](https://github.com/sloik/dodona/issues/322), which is parked, and is not drafted here.

Questions the decision would have to settle first:

- **How is a mapping that is only documented reported?** The rank `documented` means that no check was
  made. The [message schema](../../protocol/messages.schema.json) says that `passed` or `failed` without a run
  is refused. A provider could report that rank only by making a run that checks nothing.
- **Who notices S4?** Both layers can be green while criterion 2 has lost its requirement. Nothing in
  this proposal makes a kernel notice. T02.2 noticed only because its link from criterion to requirement
  was written by hand.
- **Which strength limits a conformance verdict?** Both kernels read the declared limit from
  `obligation.check` only.

## What was not run, and what stays unknown

- No model checker and no Java ran. What the edited specifications reach is unknown.
- No project status was computed by either kernel, for any case.
- The proposed scenario was not run. No provider or kernel in this repository could run it.
- The goal check answered `missed` for criterion 2 but never for criterion 1. No printed row shows it
  refusing a second charge. The relation and the charge-only test do (T02.3, T03.5).
- One schedule, one order and two attempts were tried. The opposite reply order, a lost reply and a
  checkout that settles only at the last reply were not.
- One machine and one Node version were used. Linux and Windows were not.
- One author wrote the expectations, the scripts and this report. A reviewer that the author consulted
  read them and found the miscount in P1. It ran nothing. The briefing session then
  patched a new copy and got the same two file identities and the same four test exits, and found the
  expectations section equal to its own commit. It did not rerun the comparator or the relation.

This report belongs to [#267](https://github.com/sloik/dodona/issues/267). It can be used as a rehearsal
for [#270](https://github.com/sloik/dodona/issues/270). It is not the outside trial that issue asks for.

## Replay

First the two test commands of the issue, run by hand. Copy `fresh-trial` twice to a new directory
outside any Git repository. Then, from `examples/checkout-retry/`:

```text
git -C CANDIDATE-COPY apply ABSOLUTE-PATH-TO/evidence/fresh-drift.patch
node --test checkout/safety.test.js checkout/progress.test.js      (from each copy)
```

Then the scripts. Save each block below under the name given and run it from the repository root. The
third one needs the `jsonschema` package; version 4.26.0 was used.

```text
node replay.cjs examples/checkout-retry
python3 ask.py
python3 fits.py docs/reviews/2026-12-22-checkout-conformance-trial.md
```

### replay.cjs

The script makes its own copies in a new temporary directory, applies one change per case, prints one
JSON line per row and removes the copies. It prints observations and gives no verdict. The temporary
directory must not be inside a Git repository, or `git apply` can skip the patch without an error.

```js
'use strict';
const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const { spawnSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const { isDeepStrictEqual: same } = require('node:util');

const example = path.resolve(process.argv[2]);
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'trial-269-'));
const at = (copy, file) => path.join(scratch, copy, file);
const print = (id, row) => console.log(JSON.stringify({ id, ...row }));

// Disposable copies, each with at most one change.
let copies = 0;
function copyOf(file, from, to) {
  const copy = `copy-${++copies}`;
  fs.cpSync(path.join(example, 'fresh-trial'), path.join(scratch, copy), { recursive: true });
  if (file) {
    const text = fs.readFileSync(at(copy, file), 'utf8');
    if (text.split(from).length !== 2) throw new Error(`${file}: the text to change is not there exactly once`);
    fs.writeFileSync(at(copy, file), text.replace(from, to));
  }
  return copy;
}
function candidateCopy() {
  const copy = copyOf();
  const done = spawnSync('git', ['-C', path.join(scratch, copy), 'apply', path.join(example, 'evidence', 'fresh-drift.patch')]);
  if (done.status !== 0) throw new Error('the patch did not apply');
  return copy;
}
const sha256 = (copy) => createHash('sha256').update(fs.readFileSync(at(copy, 'checkout/checkout.js'))).digest('hex');
const run = (copy, events, options) => require(at(copy, 'checkout/checkout.js')).runCheckout(events, options);
function test(copy, ...names) {
  const done = spawnSync(process.execPath, ['--test', ...names.map((name) => `checkout/${name}.test.js`)],
    { cwd: path.join(scratch, copy), encoding: 'utf8' });
  const place = /(\w+\.test\.js:\d+):\d+\)/.exec(done.stdout);
  const value = (name) => new RegExp(`^\\s*${name}: (.+?),?\\r?$`, 'm').exec(done.stdout)?.[1];
  return done.status === 0 ? { exit: 0 } : { exit: done.status, at: place?.[1], actual: value('actual'), required: value('expected') };
}

// The comparators. The defective one leaves out the status.
const ALL = ['action', 'attempt', 'late', 'attemptCharge', 'charges', 'status'];
const BLIND = ALL.filter((field) => field !== 'status');
const differences = (a, b, fields) => a.flatMap((one, index) => fields
  .filter((field) => !same(one[field], b[index][field])).map((field) => `${index} ${field}`));

// The goal check: criteria 1 and 2 of the intent. It uses neither the comparator nor the relation.
const events = JSON.parse(fs.readFileSync(path.join(example, 'fresh-trial/checkout/retry-late.json'), 'utf8'));
function goal(trace) {
  const complete = events.every((event, i) => trace[i]?.action === event.action && trace[i]?.attempt === event.attempt);
  const last = trace.at(-1);
  return {
    1: trace.some((o) => o.charges.length > 1) ? 'missed' : complete ? 'met' : 'unknown',
    2: !complete ? 'unknown' : last.charges.length === 1 && last.status === 'settled' ? 'met' : 'missed',
  };
}

// The handwritten relation: the requirements a copy of the specification names, as predicates over a prefix.
const REQUIREMENTS = {
  AtMostOneCharge: (prefix) => prefix.at(-1).charges.length <= 1,
  NoChargedPendingAfterRetryLateReply: (prefix) => {
    const find = (action, attempt) => prefix.findIndex((o) => o.action === action && o.attempt === attempt);
    const first = find('reply', 1), last = prefix.at(-1);
    const both = first >= 0 && prefix[first].late && find('process', 2) >= 0 && find('process', 2) < first && find('reply', 2) >= 0;
    return !(both && last.charges.length === 1 && last.status !== 'settled');
  },
};
const COVERS = { AtMostOneCharge: 1, NoChargedPendingAfterRetryLateReply: 2 };
const requirements = (copy) => [...fs.readFileSync(at(copy, 'formal/BaselineSafety.cfg'), 'utf8').matchAll(/^INVARIANT (\w+)/gm)].map((m) => m[1]);
function relation(copy, trace) {
  for (let i = 0; i < trace.length; i += 1) {
    for (const name of requirements(copy)) if (!REQUIREMENTS[name](trace.slice(0, i + 1))) return `refused at ${i} by ${name}`;
  }
  return 'admitted';
}

const brief = (trace) => trace.map((o) => `${o.charges.length} ${o.status}`);
const ALLOWED = ['0 pending', '1 pending', '1 pending', '1 pending', '1 pending', '1 settled', '1 settled'];
const off = { settlementAvailable: false };
function control(id) {
  const copy = copyOf(), trace = run(copy, events);
  print(id, { sha256: sha256(copy), test: test(copy, 'safety', 'progress'), trace: brief(trace),
    allowed: same(brief(trace), ALLOWED), goal: goal(trace), relation: relation(copy, trace) });
  return copy;
}

try {
  let reference = control('Control before T01');
  let candidate = candidateCopy();
  const good = run(reference, events), bad = run(candidate, events);
  print('T01.1', { sha256: sha256(candidate), test: test(candidate, 'safety', 'progress'), reference: brief(good), candidate: brief(bad),
    differences: differences(good, bad, ALL) });
  print('T01.2', { reference: goal(good), candidate: goal(bad) });
  const offs = [run(reference, events, off), run(candidate, events, off)];
  print('T01.3', { differences: differences(...offs, ALL), reference: brief(offs[0]), candidate: brief(offs[1]), goals: offs.map(goal) });
  for (const [id, length] of [['T01.4', 6], ['T01.5', 5]]) {
    const cut = [run(reference, events.slice(0, length)), run(candidate, events.slice(0, length))];
    print(id, { events: length, differences: differences(...cut, ALL), last: cut.map((t) => brief(t).at(-1)), goals: cut.map(goal),
      relation: cut.map((t) => relation(reference, t)) });
  }
  const lateReply = [',\n  {"action": "reply", "attempt": 1}', ''];
  const short = [copyOf('checkout/retry-late.json', ...lateReply), candidateCopy()];
  fs.copyFileSync(at(short[0], 'checkout/retry-late.json'), at(short[1], 'checkout/retry-late.json'));
  print('T01.6', { charge: short.map((c) => test(c, 'safety')), settlement: short.map((c) => test(c, 'progress')) });
  print('T01.7', { full: differences(good, bad, ALL), blind: differences(good, bad, BLIND) });
  const twice = run(reference, events, { idempotent: false });
  print('T01.8', { full: differences(good, twice, ALL), blind: differences(good, twice, BLIND) });

  reference = control('Control before T02');
  const weak = copyOf('formal/BaselineSafety.cfg', 'INVARIANT NoChargedPendingAfterRetryLateReply\n', '');
  const pending = run(reference, events, off);
  print('T02.1', { original: { settled: relation(reference, good), pending: relation(reference, pending) },
    weakened: { settled: relation(weak, good), pending: relation(weak, pending) }, pending: brief(pending), sameAsCandidate: same(pending, bad) });
  const covered = requirements(weak).map((name) => COVERS[name]);
  print('T02.2', { goal: goal(pending), requirements: requirements(weak), criteriaWithoutRequirement: [1, 2].filter((c) => !covered.includes(c)) });
  print('T02.3', { twoCharges: brief(twice), weakened: relation(weak, twice) });

  reference = control('Control before T03');
  candidate = candidateCopy();
  print('T03.1', { charge: test(reference, 'safety') });
  print('T03.2', { charge: test(candidate, 'safety') });
  print('T03.3', { settlement: test(reference, 'progress') });
  print('T03.4', { settlement: test(candidate, 'progress') });
  print('T03.5', { charge: test(copyOf('checkout/checkout.js', 'idempotent = true', 'idempotent = false'), 'safety') });
  control('Control at the end');

  const saved = JSON.parse(fs.readFileSync(path.join(example, 'evidence', 'fresh-replay.json'), 'utf8')).comparisons;
  const list = (c) => c.differences.map((d) => `${d.index} ${d.field}`);
  print('Saved replay', { defaults: same([saved[0].referenceTrace, saved[0].candidateTrace], [good, bad]) && same(list(saved[0]), differences(good, bad, ALL)),
    settlementOff: same([saved[1].referenceTrace, saved[1].candidateTrace], offs) && same(list(saved[1]), differences(...offs, ALL)) });
} finally {
  fs.rmSync(scratch, { recursive: true, force: true });
}
```

### ask.py

This script asks the shipped providers. It starts no model
checker: the model provider only lists what it would check.

```py
import hashlib, json, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path.cwd()
HELLO = {"type": "hello", "protocol": ["0.2"], "limits": {"max_line_bytes": 1048576, "deadline_ms": 30000}, "echo": "p1"}


def ask(provider, where, *requests):
    talk = "".join(json.dumps(m) + "\n" for m in (HELLO, *requests, {"type": "shutdown"}))
    done = subprocess.run([sys.executable, "-B", str(provider)], input=talk, capture_output=True, text=True, cwd=where, timeout=30)
    return done.returncode, [json.loads(line) for line in done.stdout.splitlines()]


senders = [p for p in sorted((ROOT / "providers").rglob("*.py")) if '"type": "manifest"' in p.read_text(encoding="utf-8")]
for provider in senders:
    code, answers = ask(provider, ROOT)
    manifest = answers[0]["manifest"]
    print("P1", manifest["name"], "exit", code, [c["capability"] for c in manifest["capabilities"]])

example = ROOT / "examples" / "checkout-retry"
for row, tree, folder, config, line, defect in (
        ("X1", example / "fresh-trial", "formal", "BaselineSafety.cfg", "INVARIANT NoChargedPendingAfterRetryLateReply\n", "NeverSettlePending"),
        ("X2", example, "spec/checkout", "design.cfg", "    NeverChargedPending\n", "mutant_never_settles")):
    with tempfile.TemporaryDirectory() as scratch:
        copy = pathlib.Path(scratch, folder)
        shutil.copytree(tree / folder, copy)
        for state in ("original", "weakened"):
            if state == "weakened":
                text = (copy / config).read_text(encoding="utf-8")
                assert text.count(line) == 1
                (copy / config).write_text(text.replace(line, ""), encoding="utf-8")
            files = [{"path": f"{folder}/{p.name}", "identity": "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()}
                     for p in sorted(copy.iterdir())]
            request = {"type": "request", "id": "1", "deadline_ms": 30000, "capability": "obligation.enumerate",
                       "body": {"binding": "models", "definitions": [], "files": files}}
            body = ask(ROOT / "providers" / "tlc" / "provider.py", scratch, request)[1][1]["body"]
            found = [{k: o.get(k) for k in ("name", "expect", "defect_of")} for o in body["obligations"] if o["name"].endswith("/" + defect)]
            print(row, state, json.dumps(found), "rejected", json.dumps([[r["name"], r["code"]] for r in body["rejected"]]))
```

### fits.py

This script holds the two proposed obligations against the protocol's schema. Its last line is a control:
an obligation of a wrong kind must be refused.

```py
import json, pathlib, re, sys
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

schemas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(pathlib.Path("protocol").glob("*.schema.json"))]
registry = Registry().with_resources([(s["$id"], Resource.from_contents(s)) for s in schemas])
messages = next(s["$id"] for s in schemas if s["$id"].endswith("messages.schema.json"))
validator = Draft202012Validator({"$ref": messages + "#/$defs/obligation_in_check"}, registry=registry)
report = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
proposal = json.loads(re.search(r"^```json\n(.*?)^```$", report, re.S | re.M)[1])
for obligation in (*proposal["obligations"], {**proposal["obligations"][0], "name": "control", "kind": "proof"}):
    print(obligation["name"], [error.message for error in validator.iter_errors(obligation)] or "fits")
```

## Raw output

### Output of the two test commands

`TRIAL` replaces the temporary directory. Two kinds of line are left out: the traces that the tests print,
which are the ones in the [saved replay](../../examples/checkout-retry/evidence/fresh-replay.json), and stack
lines inside Node itself.

Reference copy, exit status 0:

```text
✔ a successful fake capture leaves the checkout settled (0.58ms)
✔ at most one fake capture through timeout retry and late reply (0.512083ms)
ℹ tests 2
ℹ suites 0
ℹ pass 2
ℹ fail 0
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 155.793542
```

Candidate copy, exit status 1:

```text
✖ a successful fake capture leaves the checkout settled (1.015125ms)
✔ at most one fake capture through timeout retry and late reply (1.538917ms)
ℹ tests 2
ℹ suites 0
ℹ pass 1
ℹ fail 1
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 179.734416

✖ failing tests:

test at checkout/progress.test.js:8:1
✖ a successful fake capture leaves the checkout settled (1.015125ms)
  AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:
  + actual - expected

  + 'pending'
  - 'settled'

      at TestContext.<anonymous> (TRIAL/candidate/checkout/progress.test.js:14:10)
    generatedMessage: true,
    code: 'ERR_ASSERTION',
    actual: 'pending',
    expected: 'settled',
    operator: 'strictEqual',
    diff: 'simple'
  }
```

### Output of the first script

Exit status 0. `0 pending` means no charge and status `pending` at that index. `5 status` means that the
field `status` differs at index 5.

```text
{"id":"Control before T01","sha256":"3bfec46b9d6a94505431b300a36bc083bdb09ccbfbe6e8ac8eff3db078ceac3d","test":{"exit":0},"trace":["0 pending","1 pending","1 pending","1 pending","1 pending","1 settled","1 settled"],"allowed":true,"goal":{"1":"met","2":"met"},"relation":"admitted"}
{"id":"T01.1","sha256":"6460f59a9e7d52d7455073765f0ea90a1423601e581350ba34596c8e41bcd2c7","test":{"exit":1,"at":"progress.test.js:14","actual":"'pending'","required":"'settled'"},"reference":["0 pending","1 pending","1 pending","1 pending","1 pending","1 settled","1 settled"],"candidate":["0 pending","1 pending","1 pending","1 pending","1 pending","1 pending","1 pending"],"differences":["5 status","6 status"]}
{"id":"T01.2","reference":{"1":"met","2":"met"},"candidate":{"1":"met","2":"missed"}}
{"id":"T01.3","differences":[],"reference":["0 pending","1 pending","1 pending","1 pending","1 pending","1 pending","1 pending"],"candidate":["0 pending","1 pending","1 pending","1 pending","1 pending","1 pending","1 pending"],"goals":[{"1":"met","2":"missed"},{"1":"met","2":"missed"}]}
{"id":"T01.4","events":6,"differences":["5 status"],"last":["1 settled","1 pending"],"goals":[{"1":"unknown","2":"unknown"},{"1":"unknown","2":"unknown"}],"relation":["admitted","admitted"]}
{"id":"T01.5","events":5,"differences":[],"last":["1 pending","1 pending"],"goals":[{"1":"unknown","2":"unknown"},{"1":"unknown","2":"unknown"}],"relation":["admitted","admitted"]}
{"id":"T01.6","charge":[{"exit":0},{"exit":0}],"settlement":[{"exit":1,"at":"progress.test.js:12","actual":"false","required":"true"},{"exit":1,"at":"progress.test.js:12","actual":"false","required":"true"}]}
{"id":"T01.7","full":["5 status","6 status"],"blind":[]}
{"id":"T01.8","full":["4 attemptCharge","4 charges","5 attemptCharge","5 charges","6 charges"],"blind":["4 attemptCharge","4 charges","5 attemptCharge","5 charges","6 charges"]}
{"id":"Control before T02","sha256":"3bfec46b9d6a94505431b300a36bc083bdb09ccbfbe6e8ac8eff3db078ceac3d","test":{"exit":0},"trace":["0 pending","1 pending","1 pending","1 pending","1 pending","1 settled","1 settled"],"allowed":true,"goal":{"1":"met","2":"met"},"relation":"admitted"}
{"id":"T02.1","original":{"settled":"admitted","pending":"refused at 6 by NoChargedPendingAfterRetryLateReply"},"weakened":{"settled":"admitted","pending":"admitted"},"pending":["0 pending","1 pending","1 pending","1 pending","1 pending","1 pending","1 pending"],"sameAsCandidate":true}
{"id":"T02.2","goal":{"1":"met","2":"missed"},"requirements":["AtMostOneCharge"],"criteriaWithoutRequirement":[2]}
{"id":"T02.3","twoCharges":["0 pending","1 pending","1 pending","1 pending","2 pending","2 settled","2 settled"],"weakened":"refused at 4 by AtMostOneCharge"}
{"id":"Control before T03","sha256":"3bfec46b9d6a94505431b300a36bc083bdb09ccbfbe6e8ac8eff3db078ceac3d","test":{"exit":0},"trace":["0 pending","1 pending","1 pending","1 pending","1 pending","1 settled","1 settled"],"allowed":true,"goal":{"1":"met","2":"met"},"relation":"admitted"}
{"id":"T03.1","charge":{"exit":0}}
{"id":"T03.2","charge":{"exit":0}}
{"id":"T03.3","settlement":{"exit":0}}
{"id":"T03.4","settlement":{"exit":1,"at":"progress.test.js:14","actual":"'pending'","required":"'settled'"}}
{"id":"T03.5","charge":{"exit":1,"at":"safety.test.js:11","actual":"false","required":"true"}}
{"id":"Control at the end","sha256":"3bfec46b9d6a94505431b300a36bc083bdb09ccbfbe6e8ac8eff3db078ceac3d","test":{"exit":0},"trace":["0 pending","1 pending","1 pending","1 pending","1 pending","1 settled","1 settled"],"allowed":true,"goal":{"1":"met","2":"met"},"relation":"admitted"}
{"id":"Saved replay","defaults":true,"settlementOff":true}
```

### Output of the second script

Exit status 0.

```text
P1 dodona.intent.markdown exit 0 ['intent.index']
P1 dodona.node-test exit 0 ['obligation.enumerate', 'obligation.check']
P1 dodona.tla.file-index exit 0 ['definition.index']
P1 dodona.tla exit 0 ['obligation.enumerate', 'obligation.check']
X1 original [{"name": "formal/NeverSettlePending", "expect": "violated", "defect_of": "formal/BaselineSafety"}] rejected []
X1 weakened [{"name": "formal/NeverSettlePending", "expect": "holds", "defect_of": null}] rejected []
X2 original [{"name": "checkout/mutant_never_settles", "expect": "violated", "defect_of": "checkout/design"}] rejected []
X2 weakened [] rejected [["checkout/mutant_never_settles", "defect-of-nothing"]]
```

### Output of the third script

Exit status 0.

```text
checkout/settles-by-the-final-reply fits
checkout/never-settles fits
control ["'proof' is not one of ['check', 'build', 'conformance']"]
```
