# dodona data model

Status: **draft 0.4**. This file defines the terms the [architecture](ARCHITECTURE.md) uses, and it is wider than what is built. Both seed kernels implement the parts the [conformance kit](conformance/README.md) judges: obligation status from the ledger (section 4); intent status, gates, confirmation, amendments, evidence levels and separation grades (section 5); and the `run` and `status` commands (section 7). Not built: decision, artifact and tool nodes; build and reproducibility obligations; and the agent commands other than `run` and `status`. Field-level schemas live in [protocol/](protocol/README.md).

## 1. Nodes

Every node has a **name** (stable, how it is referred to) and an **identity** (a content hash, how change is detected), except where noted.

| Node | Name | Identity | Comes from |
|---|---|---|---|
| Intent | Its id | Hash of its baseline: statement, criteria, gates, limits, links to checks and children. Worked out by the kernel | The intent owner, through an intent provider |
| Amendment | Its id | Hash of the record | The intent owner |
| Definition | Path or symbol, scoped by the binding that indexed it | Hash of content, as the language provider defines content | `definition.index`, or the file-level fallback |
| Specification | A definition whose role is to state what must hold | Same as a definition | `definition.index` for the specification language |
| Decision | Its id | Hash of the record | `decision.index` |
| Obligation | Binding name plus a provider-chosen locator | Hash of binding and name, and for a planted defect also of the check it belongs to. Stable across edits of the files | `obligation.enumerate` |
| Artifact | Producing obligation plus output path | Hash of content | `artifact.build` |
| Tool | Name and version | Hash of the canonical tree listing | `tool.resolve` |
| Record | None | Hash of its canonical encoding | The kernel |
| Policy | None | Hash of the policy file | The project owner |

A specification is not a different kind of thing from a definition. Specifications are indexed, hashed and depended on like any other definition; the word names a role in an obligation.

## 2. Edges

| Edge | From → to | Meaning |
|---|---|---|
| `breaks-into` | Intent → intent | The child is part of delivering the parent |
| `checked-by` | Criterion of an intent → obligation, through a gate | The obligation is how the criterion is shown |
| `amends` | Amendment → intent | A recorded change to criteria or gates |
| `depends-on` | Definition → definition | Changing the target can change the meaning of the source |
| `governs` | Decision → definition name | The decision constrains this definition; records the identity at the time of writing |
| `supersedes` | Decision → decision | The older decision no longer applies |
| `specified-by` | Obligation → definitions | The specification side of an obligation |
| `targets` | Obligation → definitions or artifacts | What is being checked |
| `produced-by` | Artifact → obligation | The build that produced it |
| `requires` | Tool → tool | A tool that needs another to run |
| `evidences` | Record → obligation | A check that ran |

The **closure** of a definition is everything reachable from it over `depends-on`. An obligation's inputs are the closures of everything it is `specified-by` and `targets`, plus for each artifact the inputs of the obligation that produced it.

## 3. Obligations

An obligation is one question with a yes or no answer: *do these targets satisfy this specification, as judged by this provider with this configuration?*

Obligations are **enumerated by providers**, not invented by the kernel, because only the provider knows what its tool can do separately: one model with one configuration, one lemma, one test, one build target. Any provider offering `obligation.check`, `artifact.build` or `conformance.check` must also offer `obligation.enumerate`. The one exception is `reproducibility` obligations, which the kernel derives from policy and the records it holds. The kernel asks each binding for its obligations and receives, for each:

| Field | Meaning |
|---|---|
| `name` | Stable locator within the binding. Survives edits to the content |
| `specified_by`, `targets` | Definition or artifact names. Without `targets`, it targets each of its inputs that neither `specified_by` nor `mapping` names |
| `mapping` | For an obligation of the kind `conformance`, and only there: the files that say which part of the code stands for which part of the specification. They count in the key, and the report names them |
| `kind` | What the answer is about: `check` for files that the project runs or delivers, `specification` for a specification alone, `conformance` for whether code behaves as a specification says, `build` or `reproducibility`. It is part of the key |
| `expect` | `holds` or `violated` |
| `defect_of` | For a planted defect, and only there: the obligation whose check it must break, one that the same provider gives in the same answer |
| `config` | Bounds, flags, seeds, worker counts and limits |
| `inputs` | The files a check of it may read. The kernel gives the check these and no others. Without them, it may read every file the kernel named in its question |

**Planted defects are obligations.** An obligation with `expect: violated` passes when the checker finds the violation it names. Its `defect_of` field ties it to the obligation it guards, and its key says which one that is, so it can't vouch for a check that its own tool never ran ([decision 0102](decisions/0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md)). This is how dodona's own rule, that a check must be shown able to fail, becomes something the kernel tracks instead of a habit.

**Build is an obligation too.** `artifact.build` produces artifact nodes under an obligation of kind `build`. Anything that consumes the artifact depends on that obligation's inputs, so changing the compiler invalidates the tests of what it compiled.

## 4. Status

A **check** is one attempt to decide an obligation; it consists of one or more tool **runs** and ends in one of six verdicts, defined in [the architecture](ARCHITECTURE.md#5-verdicts-status-and-evidence). Status is what the kernel derives from the ledger.

**Ledger entries**

| Entry | Written | Holds |
|---|---|---|
| Submission | Once per check, before its first run is sent to an executor; updated with each run's handle as the executor accepts it | Obligation, core key, target platform, executor, handles |
| Evidence record | When a check ends `passed` or `failed` | Everything in the [record schema](protocol/evidence-record.schema.json) |
| Outcome | When a check ends `unavailable`, `error` or `unsupported` | The submission it closes, the verdict, a reason code, the log |

A submission with no closing entry is `pending`. Only evidence records are reusable. Outcome entries are what give `unknown` its reason.

**Status is per platform.** Policy names the platforms on which each obligation is required; the default is the platform of the executor bound to it. In the rules below, "the current key" means the core key computed now together with the platform being asked about. A record from a different platform counts only as a *stand-in*: when the provider claims platform independence, the same core key has been checked on at least two platforms with agreeing results and no platform has the other verdict for it, and policy accepts that ([decision 0032](decisions/0032-a-stand-in-is-verified-for-its-own-key-and-any-disagreement-withdraws-it.md)). A status resting on a stand-in says so.

**Obligation status**

| Status | Rule |
|---|---|
| `passed` | At least one reusable record for the current key, all of them `passed` |
| `failed` | At least one reusable record for the current key, all of them `failed` |
| `conflict` | Reusable records for the current key disagree |
| `unknown` | No reusable record for the current key. Carries a reason: `never-run`, `pending`, `unavailable`, `error`, `unsupported`. For `unavailable` and `error` it also says what stopped the check and who said so, in `undecided` ([decision 0080](decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)) |

Each status also reports:

- `strength`, of an obligation that is `passed`: what the results that its level can come from say about their evidence, the strongest first. Each gives the provider's name for its kind of evidence (its evidence class, such as proof, bounded model check, test) together with a **rank** the provider picks from a list the kernel owns: `exhaustive` (all inputs), `bounded` (all inputs within stated bounds), `sampled` (some inputs), `documented` (no check, only a written mapping). A rank maps onto the evidence scale as: exhaustive, `proven`; bounded, `bounded`; sampled, `sampled`; documented, `asserted`. The rank in a provider's manifest is a ceiling, and a result claiming more is refused. Policy asks for no rank. It asks for a level, by a criterion's gate ([decision 0097](decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md))
- `non_vacuous`: `shown` if this obligation has at least one planted defect, an obligation whose `defect_of` names it, and every one is itself `passed`; `not-shown` if any is not; `none-planted` if there are none, which is not `shown`. An obligation that is itself a planted defect carries no `non_vacuous`: it is the showing, and is not asked for defects of its own. With `minimum.non_vacuity` true an obligation counts as passed for a criterion only when it is `passed` and `shown`; with it absent or false `non_vacuous` is reported and nothing is held back ([decision 0055](decisions/0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 4)
- `reach`: how far the result looked: whether the search finished, and what the provider states about it, such as a depth or a number of cases. It is the provider's own word, shown and not judged, and `not-stated` where the provider gives none. A pass that says it did not finish is refused ([decision 0080](decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md))
- `trusted_base`: what the results that count take for granted: every text in their own lists, and whether each of them has a list. The report gives the list of each provider once, beside the obligations. They are the providers' own words, shown and not judged ([decision 0093](decisions/0093-a-report-names-what-its-results-take-for-granted.md))
- `isolation`: the strongest isolation level among the results that count, each of which keeps the weakest level among its runs. It is the executors' own word. Where the policy sets `minimum.isolation`, a pass below it counts for no criterion, and `run` checks it again ([decision 0094](decisions/0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md))

A rerun never replaces a record. It adds one, and disagreement becomes `conflict`. A conflict is cleared only by a change of inputs or by an explicit, recorded decision to retire named records.

**Project status** is relative to the policy in force:

| Status | Rule |
|---|---|
| `passed` | Policy requires something, every intent it requires is `delivered` or `fulfilled`, and none of the reasons for `failed` holds. Every obligation behind a hard criterion of a required intent is then `passed` on every platform it is required on, at or above the level, non-vacuity and isolation that policy asks for |
| `failed` | At least one obligation behind a hard or a deferred criterion of a required intent is `failed` or `conflict` |
| `unknown` | Otherwise, with the list of obligations that are not yet decided |
| `nothing-required` | Policy requires no obligation. Never shown as a pass |

A required intent counts here with all its descendants. The obligation's own status decides, also when an observation has closed the deferred criterion it is behind. A failure behind a soft criterion lowers the intent's score and level and does not change the project's status. A soft or deferred obligation that has not run holds nothing back ([decision 0050](decisions/0050-which-text-governs-where-the-normative-texts-disagree.md) row 1).

The result also names the policy identity it was judged against, and whether that policy differs from the reference policy ([decision 0014](decisions/0014-policy-is-separate-from-configuration.md)).

## 5. Intent, gates and assurance

This is the layer that answers the question dodona exists for: *was what was defined actually built and delivered, and how sure is that?* ([0017](decisions/0017-intent-in-plain-words-broken-down.md) to [0020](decisions/0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md))

**Intent.** A statement in plain words, such as a problem, a feature or a story, with an owner and a list of criteria. It may break into child intents. Each intent declares what it expects to touch, so independent intents can be worked on in parallel and colliding ones are reported. A check that touches something its intent did not declare is reported as an undeclared touch.

**Baseline.** An intent's identity covers everything that sets the bar: its statement, criteria, the gate of each criterion, time limits, sample sizes and thresholds, the links from criteria to checks, and its set of children. A check's name usually says whether it is a planted defect, and of which check; where it doesn't, the identity covers that as well ([decision 0104](decisions/0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md)). A time limit is a length of time counted from delivery, not a date, so no clock takes part in the identity; the due date shown in a report is worked out from the recorded delivery. The owner **confirms** an intent by a record that names that identity and the confirmer. The confirmed identity is the baseline. A confirmation is of that exact wording. After a direct edit to any of those parts the intent is a `draft` until the owner confirms what it says now. If it says again what the owner confirmed earlier, that confirmation counts again ([decision 0107](decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md)). A separate amendment the owner grants under the applicable floor may instead change the effective gate while keeping the confirmed baseline. It counts under that baseline and under no other. A granted change to an observation schedule keeps the first delivery as the start of the window and requires a new observation bound to the effective criterion and grant. An intent that has never been confirmed is a `draft` and can never be delivered.

**Gate.** How a criterion is tied to the obligations that check it:

| Gate | Blocks delivery | When it is checked |
|---|---|---|
| Hard (default) | Yes | Before delivery |
| Soft | No; lowers stated assurance | Before delivery |
| Deferred | No; blocks *fulfilled* | After delivery, by a stated limit, typically on a live system |

Policy sets the floor that an owner's choices cannot go below without it showing: the minimum number or share of hard gates, the longest limit a deferred gate may have, the minimum number of runs and agreement for a check on something that varies, and the least separation at which each kind of act takes effect. A deferred gate is closed only by an observation that meets its schedule, graded for separation like any other act. No check closes it. One that states no condition, no limit or neither has no schedule an observation can meet, and nor has one with an empty condition or a limit too long for an exact due date: it stays open and reports the schedule state `invalid_schedule` ([decision 0050](decisions/0050-which-text-governs-where-the-normative-texts-disagree.md) row 10, [decision 0075](decisions/0075-a-schedule-covers-a-deferred-criterion-nothing-checks.md)).

**Intent status**, always derived:

| Status | Rule |
|---|---|
| `draft` | Not confirmed by its owner, or changed since it was |
| `uncovered` | At least one criterion has no obligation. A deferred one is covered without any by a schedule that an observation can meet ([decision 0075](decisions/0075-a-schedule-covers-a-deferred-criterion-nothing-checks.md)) |
| `unguarded` | No hard gate anywhere in the intent or its descendants; or, for the root of a tree, fewer than policy demands counted over the whole tree ([decision 0030](decisions/0030-the-hard-gate-floor-is-counted-over-the-tree.md)). Never becomes delivered |
| `open` | Covered and guarded; at least one hard gate is not passed, or a hard criterion is below the level policy demands |
| `delivered` | Every hard gate passed at the demanded level. Reports the open deferred gates |
| `fulfilled` | Delivered, and every deferred gate closed |
| `overdue` | Delivered, and a deferred gate passed its limit while open |

The rules are read in order, and the first that applies is the status: `draft`, `uncovered`, `unguarded`, `open`, `overdue`, then `delivered` or `fulfilled`. `open` comes before `overdue`: an intent with a hard gate that is not passed is not delivered, whatever its deferred gates show, and the report still shows each overdue observation ([decision 0050](decisions/0050-which-text-governs-where-the-normative-texts-disagree.md)). An intent with no deferred gate is `fulfilled` as soon as it is delivered.

A parent needs its children delivered and its own criteria met. Gate counts and scores are totalled over all descendants, so moving a criterion into a child changes nothing in the total. A tree in which any intent is unguarded is itself unguarded.

An intent with no criteria and no children is allowed. It has zero hard gates and is `unguarded` once confirmed.

**The status word is never reported alone.** Every result for an intent leads with the same line, in this order:

```
delivered · gates: 4 hard, 1 soft, 1 deferred (open, due 2027-01-31)
          · shown: bounded (weakest evidence link: specification → code)
          · agreed: criteria confirmed by <who>; checks matched to criteria by <who>
          · separation: helper (claims apart), 0 of 6 acts apart or better; weakest: grant-amendment
          · attempts: 1
          · exceptions: 1
```

**Two kinds of link.** Between plain words and a running system there are links of two different kinds, and dodona never mixes them into one figure.

*Judgement links* can only ever be someone's word. dodona records whose word, and grades how separate that party was from the work.

| Link | Whose word |
|---|---|
| Intent → criteria: do the criteria say what was meant? | The owner, by confirming the baseline |
| Criterion → check: does this check really test this criterion? | A named reviewer |

dodona cannot judge either of these, and says so. What it can do is make sure the answer is on record, tied to an exact identity, with its separation graded.

*Evidence links* have a level from one scale, strongest first:

`proven` > `bounded` > `sampled` > `observed` > `asserted` > `none`

| Link | Source of the level |
|---|---|
| Specification → code | The rank of the checking or conformance evidence. If only a specification was checked, nothing is reported for this link. A level that conformance evidence gave is never shown alone: the check, its method and its specification stand beside it ([decision 0100](decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md)) |
| Code → what runs | Whether the delivered artifact is, by identity, the one that was checked |
| What runs → the world | Deferred gates: `observed`, with how many observations and by whom |

Every evidence link is always evaluated. One with nothing reported is `none`; a link can be declared not applicable only in the baseline, where the owner confirmed it. So far a kernel reads that for the first one: a criterion with `specification-code` in its `not_applicable` is about the specification itself ([decision 0099](decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)). A result measured over several runs is `sampled` with its count, so one run is `sampled (1 of 1)` and reads as what it is.

A criterion's **shown** level is its weakest evidence link. For the specification → code link, an obligation that counts as passed for the criterion (`passed`, and shown able to fail where policy asks for that) has the strongest level among the records that count for it, because each of them is a complete pass for the same key. Where policy asks for a minimum isolation, only the records that reach it are taken. Any other obligation has `none`. A criterion has the weakest level among its obligations, under the caps the [conformance kit](conformance/README.md) states, and an intent the weakest among its criteria ([decision 0050](decisions/0050-which-text-governs-where-the-normative-texts-disagree.md)). An intent's score is a count: criteria that have what their gate calls for and whose shown level is at or above what policy demands for that gate, out of all criteria. The report names each one that only its level keeps out, with the checks and the rules that keep it there ([decision 0097](decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md)).

**Separation.** How separate the party behind an act was from the work ([0024](decisions/0024-separation-is-graded-not-enforced.md)). dodona cannot enforce independence, so it grades it:

`self` < `helper` < `apart` < `tested` < `cross-make` < `credentialed`

| Level | In one line |
|---|---|
| `self` | The worker did it, or nothing is recorded. The default |
| `helper` | Someone else, but started, briefed or informed by the worker |
| `apart` | A fresh session that saw only the thing to judge and the criteria, briefed by someone other than the worker |
| `tested` | `apart`, and given a known-wrong and a known-right case unlabelled, it rejected the one and accepted the other |
| `cross-make` | `tested`, and a different make from the worker by policy's list of makes. A script is not a make |
| `credentialed` | `cross-make`, signed with a credential the worker cannot create. Not available yet |

**A claim is not a grade.** The grade is the level the record supports, capped by who stands behind its facts: facts that are only `declared`, including by the party that did the work, earn `helper` at most; facts `attested` by a harness whose key is listed in protected policy earn up to `cross-make`; the top level needs a credential the worker cannot create. A capped grade is shown with its claim, as `helper (claims apart)`. The kernel works out the source of each fact; a record cannot say how well supported it is. **Nothing can attest yet, so today the highest grade is `helper`.**

The worker is the whole party in control of the work: an orchestrating agent, the sub-agents it starts and any role it gives itself.

Separation is graded for the acts that rest on someone's word:

| Act | Below policy's floor |
|---|---|
| Confirming an intent's criteria and gates | The intent stays a `draft` |
| Saying that a check tests a criterion | The criterion is capped at `asserted` |
| Granting an amendment | The amendment is recorded and does not take effect |
| Closing a deferred gate by observation | The gate stays open |
| Changing policy | The change does not take effect |

A floor that policy does not give is `helper` for confirming, for closing a deferred gate, for granting an amendment and for changing policy, and `self` for saying that a check tests a criterion ([decision 0077](decisions/0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md)). A floor that policy gives is read as it stands. A change of policy is approved under the policy it changes: the reference policy's floor counts, never the new one's ([decision 0074](decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)). The approval names both policies, and a later act ends it that approves another change or refuses this one, at whatever level ([decision 0084](decisions/0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md)). A level is measured against the worker, so an owner who is not the worker, with a session of their own, confirms at `helper`. An act where the identity or the session of either side is empty is at `self`: it names nobody to be separate from ([decision 0076](decisions/0076-an-empty-identity-earns-no-separation.md)).

The result of a check anyone can run again from locked inputs is graded on the evidence scale, not here; saying that it tests the criterion is still an act, and is graded. Separation is a separate axis: it is never multiplied into the evidence level. The kernel works out which acts there must be, and one with no record is at `self`. The headline shows the weakest separation among them, which act that is, and a count of acts at `apart` or better out of the number there must be. A criterion whose pairing with a check is below the floor policy sets for `match-check` is at most `asserted`; a pairing at `self` is below every floor above `self`, and a floor of `self` caps nothing ([decision 0063](decisions/0063-the-match-check-cap-applies-below-the-policy-floor-not-at-self.md)). The pairing's level is shown either way, so a level above `asserted` resting on an act at `self` reads as what it is.

Trying again is recorded: a checker takes a ticket before each attempt, an attempt with no result counts as a failure, and the worst result on the current target counts. A pass after any earlier attempt along the same line that did not pass is flagged as retried, and the count is shown. A pass after a failure on unchanged work is graded no higher than `helper`. After a change the pass keeps its grade until the line has had as many failures as policy allows, two by default; from then on every retried pass is capped too, because a kernel cannot tell a real fix from a trivial change made to get a fresh try ([decision 0031](decisions/0031-an-agreement-after-a-real-change-keeps-its-grade-up-to-a-limit.md)). The result itself is judged on the current target.

**Amendment.** Any difference from the baseline: a changed criterion, gate, limit, sample size, threshold, link to a check, or child. Granted only by the intent owner, recorded with what changed, why, by whom and at what separation, never erased. An amended criterion is at most `asserted` for the part amended. An amendment takes effect only at or above the separation floor policy sets; `apart` is the recommended floor.

## 6. Trusted base

One list, referred to from everywhere else. A report gives what its providers and results add to it ([decision 0093](decisions/0093-a-report-names-what-its-results-take-for-granted.md)). The kernel's own assumptions are the same for every report, so they stand only here.

Assumed by the kernel's design:

1. A provider's verdict is correct for the inputs it was given.
2. A provider declares every input its result depends on.
3. Equal identities mean equal content.
4. The input copy handed to a run is not altered while the run uses it.
5. The executor ran the tools it reported, on the platform it reported, with the isolation it reported.
6. The ledger keeps what was written and does not alter it.
7. The kernel itself, and the seed it was built from, behave as specified.
8. Each pinned tool is what its upstream published.
9. The specification states the property that was actually intended.
10. Whoever can change policy is authorised to.
11. An intent's owner is who the record says, and an owner confirming criteria has read them.
12. A reviewer who says a check tests a criterion is right.
13. A declared separation level is true, and a harness that attests to one is honest and controls its own key.
14. A provider or an executor leaves no process running outside its own process group (on Unix) or job (on Windows). A host ends every process inside them when it returns. On Unix, a process that starts a session of its own leaves the group. It can outlive the host, and no host ends it ([conformance kit](conformance/README.md#session)).

Declared by each provider in its manifest, for example: the model checker is correct, the language runtime under it is correct, the foreign-function shell is not covered by the proof.

Reported per record, for example: this proof used these axioms; this run was not isolated.

Assumptions 1, 2 and 5 are not left as pure trust. The executor's report is compared with the lock, and a second run under the same key can expose a wrong verdict as a conflict. No run checks the word about isolation, but [the executor kit](conformance/README.md#how-an-executor-is-judged) can show that it was broken. A second platform can do the same only when both give the check the same key. None of that removes the assumption; it makes violations more likely to be seen. A file or environment variable outside the declared inputs can still change the verdict without changing the key. An old pass may then be used again ([issue 426](https://github.com/sloik/dodona/issues/426)).

[Decision 0095](decisions/0095-a-check-gives-the-same-answer-when-an-unlisted-file-changes.md) gives the provider kit a way to expose some such mistakes. The kit tries one unlisted fixture file at a time. It repeats the same check and compares the verdict and the runs the provider asks for. It does not vary environment variables or network access. A pass leaves the assumption in place.

## 7. Agent interface

A sketch, to be replaced by schemas. Every command takes and returns structured data, never prompts, and can be run repeatedly with the same result. No command waits for a person. A command waits for a machine only within a limit it states, and what it stops waiting for is reported as unfinished, never as passed. The native `run` waits for its batch executor at least the longest `wall_ms` in the batch plus 60 seconds, or a site's floor, and at most 24 hours; a batch not answered by then gives each of its checks the verdict `error` ([conformance kit](conformance/README.md#how-a-projects-run-is-judged), [decision 0038](decisions/0038-a-site-can-set-a-minimum-batch-wait.md)). With a resumable executor ([decision 0043](decisions/0043-recover-submissions-by-key-and-handle.md)) `run` asks about each open submission once and returns, and a check still running stays unresolved until `run` is asked again.

Of the commands below, both kernels have `run` and `status`; the others are not built. Both kernels also answer commands this sketch does not list, through which the kit judges them: `scenario`, `canonical`, `key`, `path`, `path-set`, `states`, `ledger-append`, `ledger-read`, `check` and `session` ([conformance kit](conformance/README.md)).

| Command | Does | Returns |
|---|---|---|
| `resolve` | Reads configuration, produces or verifies the lock | Lock identity, anything unresolvable per platform |
| `index` | Asks providers for definitions, decisions and obligations | Graph summary and every rejected path or file with a reason code |
| `status` | Derives status from the graph and ledger | Project status; per intent: status, score, weakest link, amendments, self-granted first; per obligation: status, reason, strength, non-vacuity |
| `plan` | Works out what is stale | Ordered obligations to run, each with why it is stale |
| `run` | Submits planned obligations to executors | Counts of what was checked, reused and refused, and the status report; with a resumable executor, the submissions still open |
| `explain` | Traces one result | Its key structure, records, trusted base, and the decisions governing its targets |
| `review` | Lists decisions whose governed definitions changed | Decision, name, old and new identity |
| `reproduce` | Compares records with one core key across platforms | Agreement, disagreement or `unknown` per obligation |

Errors carry a stable code, the node concerned, and no information that exists only as prose.
