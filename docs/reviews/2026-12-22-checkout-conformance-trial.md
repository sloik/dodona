# Trace conformance trial: the paid order that never settles

For [issue #269](https://github.com/sloik/dodona/issues/269), cases T01, T02 and T03, part of
[#267](https://github.com/sloik/dodona/issues/267). Revision
`9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`. Grade **helper**: the session that did this work was
started and briefed by Argo, the project's owner.

Status: expectations only. No case has been run.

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
