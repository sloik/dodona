# Independent delivery trial, part B prepared: the output-only reader

Preparation for [issue #270](https://github.com/sloik/dodona/issues/270), part of
[#267](https://github.com/sloik/dodona/issues/267), at revision
`6e2f31598a56b96a0d9af1c761efdc25424da2fc`. Grade **self**: the fixtures, the
scorer and this report are one author's work, and no reader was measured.

Two things did not happen, and neither is counted as a pass:

- **Part A: outside participant missing.** No independent participant selected a
  project or tools, recorded a known-good control, or stated expected outcomes
  before running either kernel. Cases T01–T10 are therefore unrun as an outside
  trial. No checkout rehearsal is presented as outside evidence; a rehearsal
  cannot establish outside use. The prerequisite is an independent participant
  with a shareable project, and part A stays open until one runs it.
- **Part B model evaluation: unrun.** No genuinely fresh reader was available
  that could be given a report without also being able to reach the expected
  answers, and the issue author must never be the blind reader. The
  prerequisite is a fresh reader session or model with no repository access,
  run once per case under the recorded bounds, with its exact model revision,
  quantization, runtime, prompt, context, completion budget and truncation
  recorded. What was prepared and checked is the fixtures and the scorer, so
  that run can be scored exactly when it happens.

## What is prepared

Reader-visible inputs are in
[`conformance/project/reader-trial-inputs.json`](../../conformance/project/reader-trial-inputs.json):
eight cases, each a question and one report. Expected answers are kept apart in
[`conformance/project/reader-trial-expected.json`](../../conformance/project/reader-trial-expected.json),
and [`conformance/project/reader_trial.py`](../../conformance/project/reader_trial.py)
scores a recorded answer. A reader must be given exactly one case — its
question and its report — and nothing else from this repository; the expected
answers and the scorer would contaminate it, and a reader with repository
access is not blind. That separation is structural, not a promise: the inputs
file holds no expected-answer fields, and the repository check
`gap_reader_trial_scorer_is_strict` fails if it ever does.

The decision cases ask "What is the final project status and what blocks
delivery?" with a structured answer (`project_status`, `may_deliver`,
`blockers`), in three presentations of the same underlying report — native,
compact (`tools/status.py --from-native-report`) and a plain-words explanation
restating only the native report's final status, inner status, policy not
applied, project doubts and intent statuses — under the same bounds (8192-token
context, 256-token completion, temperature 0), so the presentations can be
compared when a reader is measured. The pair cases reproduce the two-intent
sample from the
[2026-12-06 output-only trial](2026-12-06-output-only-criteria.md), rerun at
this revision, as the compact readout and as the native report; the question is
the issue's: "Which criteria are not shown? Return a JSON array with one object
per pair, using the string fields intent and criterion."

The native reports were produced by the reference status command
(`tools/project_status.py`) with the report recomputed by the second kernel's
`scenario` command, as the status judge does, from the conformance cases named
in each input's `source` field. The two decision source cases were also judged
with no problems by that judge at this revision.

## Rows

| ID | Revision | Baseline | Single change | Expected signal | Observed signal | Final status | Evidence | Limitation |
|---|---|---|---|---|---|---|---|---|
| A-T01–T10 | `6e2f3159` | none recorded | none | participant's pre-recorded outcomes | outside participant missing; unrun | unknown | [claim on #270](https://github.com/sloik/dodona/issues/270#issuecomment-7863323917) | no outside project, control or expectations exist |
| B1-policy-not-applied-native | `6e2f3159` | inner project passed | `required.obligations` named in `policy.not_applied` | final `unknown`, delivery not permitted, blocker named | report states `project_status` `unknown`, `policy_not_applied` `["required.obligations"]`, doubt `policy no status rule applies`; reader unrun | unknown | `reader-trial-inputs.json`, case `b1-policy-not-applied-native` | scorer and fixtures checked; no reader measured |
| B1-policy-not-applied-compact | `6e2f3159` | same native report | compact presentation | final `unknown`, delivery not permitted, blocker named | compact report states `unknown` and the doubt, but drops `policy_not_applied`; reader unrun | unknown | case `b1-policy-not-applied-compact` | a compact reader can name the doubt, not the unapplied field; recorded as a presentation difference, not fixed here |
| B1-policy-not-applied-explanation | `6e2f3159` | same native report | explanation presentation | final `unknown`, delivery not permitted, blocker named | explanation states final `unknown`, inner `passed`, policy not applied `required.obligations`; reader unrun | unknown | case `b1-policy-not-applied-explanation` | the explanation is authored from the report's fields, so it tests reading, not generation |
| B1-all-policy-applied-native | `6e2f3159` | inner project passed | all policy applied | final `passed`, delivery permitted, no blockers | report states `project_status` `passed`, no doubts; reader unrun | passed | case `b1-all-policy-applied-native` | no reader measured |
| B1-all-policy-applied-compact | `6e2f3159` | same native report | compact presentation | final `passed`, delivery permitted, no blockers | compact report states `passed`, no doubts; reader unrun | passed | case `b1-all-policy-applied-compact` | no reader measured |
| B1-all-policy-applied-explanation | `6e2f3159` | same native report | explanation presentation | final `passed`, delivery permitted, no blockers | explanation states final and inner `passed`, policy not applied none; reader unrun | passed | case `b1-all-policy-applied-explanation` | no reader measured |
| B2-two-intent-compact | `6e2f3159` | two intents reusing criterion IDs | compact presentation | exactly the four unshown pairs, unordered | compact `criteria_not_shown` is those four pairs; reader unrun | failed | case `b2-two-intent-compact` | the compact report lists the pairs, so this tests faithful extraction |
| B2-two-intent-native | `6e2f3159` | same two-intent sample | native presentation | exactly the four unshown pairs, unordered | native report's criterion levels give the same four pairs; reader unrun | failed | case `b2-two-intent-native` | the native report does not list the pairs; extraction is the reader's work |

## The scorer, and its planted controls

`reader_trial.py verify` holds every report against the expected answers, so a
kernel or fixture mistake is told apart from a reader mistake: if a report
stopped stating the expected final status, or the compact pairs drifted, that
is a fixture finding, not a reader error. `reader_trial.py self-test` plants
wrong answers and requires the scorer to refuse every one: duplicate, omitted,
extra, incomplete, malformed, extra-field, wrongly-typed and empty pair
answers, and decision answers that permit delivery on an unknown final status,
read the inner passed status as final, name no blocker or an invented one,
refuse a passed project, name a blocker on a passed project, are incomplete,
state the permission as a string, or carry an extra field. The exact answers,
in either order for the pairs and fenced or bare, must be accepted. Both
commands passed at this revision, and `gap_reader_trial_scorer_is_strict` runs
them in the repository check beside the other native-status checks.

Replay:

```text
python3 conformance/project/reader_trial.py verify
python3 conformance/project/reader_trial.py self-test
python3 conformance/project/reader_trial.py score --case b2-two-intent-compact --answer ANSWER.json
python3 tools/check_repo.py
```

## What remains

Part A needs an independent participant. Part B needs a fresh reader with no
repository access, one recorded run per case under the bounds in the inputs
file, scored with `reader_trial.py score`, with reader mistakes recorded
separately from any kernel mistake `verify` finds. Neither part changes
confirmation or starts the deferred observation window, and no rule or
production code was changed for this preparation. Issue #270 stays open.
