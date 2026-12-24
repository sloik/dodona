# Architecture claims

Each claim the architecture makes, the check that could show it false, and whether that check has run.

The [claim coverage check](../conformance/project/claim-coverage.test.js) reads the named model properties and the [scenario catalogue](../conformance/project/claim-scenarios.json). This sampled check verifies the references used by intent 0002 criterion 1. The statuses below still depend on their recorded model runs and conformance evidence.

Status values:

- **checked**: every case of the check ran to completion with the expected outcome, including its planted defects, against the model files as they are now. The run's account is `spec/runs/run-<n>/README.md`, and its entries in [runs/records/](runs/records/) hold the hash of every file it was run on; the repository checks fail if a claim is marked checked and its model files have changed since.
- **modelled, unchecked**: a model exists; no completed run of every case, its planted defects included, is recorded for the files as they are now.
- **sampled by the kit**: no model checks the claim; the named tools run the listed cases on every change. It says those cases gave the expected answers on the kernels judged. It does not say the claim holds beyond them, and it is never counted as checked.
- **not yet modelled**: the claim is only prose so far.

What a `checked` status means here, and no more:

- **Many of these properties still restate a rule.** A second review on 2026-11-18 found that most properties in seven rewritten models restated their own definitions ([log](../docs/reviews/2026-11-18-rewritten-models.md)). Issue 27 repaired six of them: each keeps a specification, stated over the history of events or every record, apart from a kernel working from what it stores, and adds planted defects for the direction a property did not check. Where the two sides still compute the same thing from equal values, the section says so under **What still restates the rule**; there `checked` means the rule is written down exactly and each planted defect listed is caught, not that the rule is right.
- A bounded model check shows a property for the bounds in the configuration, not for all sizes. Each section states its bounds.
- The models have one kernel, a ledger that keeps what it is given, and abstract hashes that never collide.
- Nothing here says anything about an implementation. That is a separate conformance obligation ([decision 0012](../decisions/0012-spec-to-code-conformance-is-an-explicit-seam.md)).

## Modelled in `kernel/EvidenceReuse.tla`

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C1 | Given a provider that is correct and declares all its inputs: a reported pass means the obligation holds for the current inputs, and a reported failure means it does not, under any interleaving of edits, tool changes, lost runs and completions | [0006](../decisions/0006-evidence-key-and-trusted-base.md) | `Sound` | Key leaves out the tool digest; result filed under the key at completion | **checked**, run 153 |
| C2 | Every reusable record was produced by a run that completed; an unreachable backend never produces one | [0005](../decisions/0005-closed-verdict-set.md) | `Provenance` | Unavailable recorded as passed | **checked**, run 153 |
| C3 | With a correct provider, no evidence key ever holds both a pass and a failure | [0006](../decisions/0006-evidence-key-and-trusted-base.md) | `Consistent` | Result filed under the key at completion | **checked**, run 153 |
| C4 | Even with a provider that can be wrong, a pass is never reported while a failure is recorded for the same key | [0005](../decisions/0005-closed-verdict-set.md) | `NoPassOverFail`, small instance | With conflicting records, the pass wins | **checked**, run 153 |
| C5 | The design does reuse records after a change that does not affect them, so C1 is not satisfied by rerunning everything | [0006](../decisions/0006-evidence-key-and-trusted-base.md) | Reachability: `NeverReusedAfterChange` must be violated | (reachability) | **checked**, run 153 |
| C6 | C1 depends on two trusted-base assumptions: complete declared inputs, and a correct provider. Removing either breaks it | [0006](../decisions/0006-evidence-key-and-trusted-base.md) | `Sound` must be violated in both cases | (the broken assumption is the check) | **checked**, run 153 |
C6 does not show the assumptions hold. It shows they are load-bearing, which is why they are in the [trusted base](../MODEL.md#6-trusted-base).

## Modelled in `intent/IntentGates.tla`

Bounds: one intent with two or three criteria (hard and deferred), at most one or two amendments, three separation levels.

This model is narrow. It takes a recorded separation level as given and checks only what the kernel does with it; whether the level is true is outside it. `DeliveredSound`, `DeliveredConfirmed`, `DeliveredGuarded` and `FulfilledSound` can only catch a kernel that computes the report wrongly. `GateProvenance` does not require the amendment to come before the change. Not covered: child intents, the text of criteria, assurance levels, time limits and checks that vary between runs.

The model was rewritten on 2026-11-17 to add the baseline, the unguarded rule and graded separation. Runs 3 and 4 were of earlier versions and support no current claim. Run 6 is of the current version, in which a level that is only declared counts as `helper` at most.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C23 | An intent is never reported delivered with a hard gate not passed, nor fulfilled with a deferred gate open | [0018](../decisions/0018-hard-soft-and-deferred-gates.md) | `DeliveredSound`, `FulfilledSound` | A hard gate whose check has not run is treated as passed; an open deferred gate does not block fulfilment | **checked**, run 153 |
| C25 | While an intent is confirmed, a gate differs from the baseline only through an amendment on record that took effect, and only the owner's amendments take effect | [0020](../decisions/0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md) | `GateProvenance`, `OnlyOwnerAmends` | A gate is edited and the intent stays confirmed; the worker's amendment takes effect | **checked**, run 153 |
| C28 | Amendments are live rules: a sufficiently separate owner's amendment can open the way to delivery, and one below the floor cannot | [0020](../decisions/0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md) | `NeverDeliveredByAmendment` is violated in [the reachability case](intent/reach_delivered_by_amendment.cfg) and holds in [the weak-grantor case](intent/floor_blocks_weak_grantor.cfg) | (reachability) | **checked**, run 153 |
| C29 | An intent the owner has not confirmed, or that was edited since, is never reported delivered | [0017](../decisions/0017-intent-in-plain-words-broken-down.md) | `DeliveredConfirmed` | An unconfirmed intent is reported delivered | **checked**, run 153 |
| C30 | An intent with fewer hard gates than policy demands is never reported delivered. Children are not modelled. Every configuration sets `MinHard = 1`, so the model shows this only for an intent with no hard gate, not for a higher floor | [0018](../decisions/0018-hard-soft-and-deferred-gates.md) | `DeliveredGuarded` | An intent with no hard gate is reported delivered | **checked**, run 153 |
| C33 | An act with no separation recorded is graded `self`, as is the worker granting to itself; an amendment below policy's floor does not take effect; the level reported is the level used | [0024](../decisions/0024-separation-is-graded-not-enforced.md) | `DefaultIsLowest`, `WorkerIsSelf`, `FloorHolds`, `LevelShown` | Nothing recorded treated as a high level; the worker keeps the level it wrote down; an amendment below the floor takes effect; a higher level shown than recorded | **checked**, run 153 |

## Modelled in `planner/Planner.tla`

Bounds: five definitions, two of them in one file, with a dependency chain or diamond. Two hash values, one build target, a repinnable compiler and test runner, and every behaviour of at most eight steps. Builds always complete successfully.

The design searches both dependency shapes for each granularity. It divides the possible first actions into source edits and other actions. File granularity also divides the second actions into these groups. Each group is included for every preceding choice. Later steps use the ordinary action rules.

**How the properties get their content.** The specification follows dependencies to closure, and the kernel follows them in a fixed number of passes. Each build assigns a fresh artifact identity and records its source and compiler provenance. A test records the identity it used and the source and compiler it needed when it ran. `TestUsesCurrentArtifact` compares that provenance with the recorded need without consulting the key index. The lookup defect keeps the current-key guard and selects the older artifact from another compiler.

**What still restates the rule.** For a check and a build, the key and truth use the same identities once the index finds the right closure. The model assumes a build reads its true dependencies and records their identities faithfully. `PlanComplete` follows from `NoWrongReuse` for the design's plan, and the planted planner that plans too little makes it fail.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C9 | Nothing stale is reused, including what is stale through a dependency of a dependency of a dependency; with per-definition identity nothing current is rerun; and everything without a result resting on the current inputs is planned. A test is run only on the artifact built from the current inputs | [0002](../decisions/0002-small-kernel-everything-else-is-a-provider.md) | `NoWrongReuse`, `NoNeedlessRerun`, `PlanComplete`, `TestUsesCurrentArtifact` | The key follows too few dependencies, the test uses the latest artifact without a current build or looks up the wrong artifact despite having a current build, and the planner reruns everything or plans nothing | **checked**, run 152 |
| C8 | File-level fallback identity never causes a wrong reuse and plans everything that needs it. It does cause extra reruns, and that is shown too | [0004](../decisions/0004-definition-identity-comes-from-the-language-provider.md) | `NoWrongReuse` and `PlanComplete` with file identity; `NoNeedlessRerun` must be violated there | The fallback misses a dependency of a dependency | **checked**, run 152 |
| C10 | Changing a build tool makes what it built stale, and makes checks of what it built stale | [data model](../MODEL.md#3-obligations) | `NoWrongReuse` | A build's key leaves out the compiler; a test's key leaves out the build that produced what it tests | **checked**, run 152 |

## Modelled in `assurance/Assurance.tla`

Every combination of three links, each with one of six levels or unreported, and two planted defects, each passed, failed, unknown or absent.

**How the properties get their content (repair, 2026-11-18).** The specification takes the weakest of the three links as a set. The kernel goes along the chain one link at a time, keeping the weaker of what it has and the next link, and reads the scale from its own table. The kernel answers with a level's name, read on the true scale. The properties say the two always agree, and that what the kernel reports about planted defects is what the specification says in every case, in both directions.

**What still restates the rule.** The report about planted defects is the same expression on both sides; only its planted defects give it content. This is still a pure rule: the specification and the kernel are two ways of writing it, and the model is meant to show they agree, once a run is recorded and that each way of getting the kernel's version wrong is caught. It cannot show the rule is the right one.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C24 | The shown level of a criterion is the weakest of its evidence links. Native reports expose the level of each effective criterion, including the cap applied after an amendment. The model covers three links and no amendment; the native reports and the cap after an amendment are judged by kit scenarios, not by `WeakestLink` | [0019](../decisions/0019-assurance-is-stated-per-link.md) | `WeakestLink` | The links are averaged; the level is always the lowest; the middle link is skipped; the kernel's scale puts observed above sampled | **checked**, run 148 |
| C31 | A link with nothing reported counts as none and never raises the level | [0019](../decisions/0019-assurance-is-stated-per-link.md) | `WeakestLink` | A link nobody reported is left out | **checked**, run 148 |
| C19 | A check is reported as shown able to fail exactly when it has planted defects and every one was caught; with none planted it says so, and with one missed it says that | [data model](../MODEL.md#3-obligations) | `NonVacuitySound` | A planted defect that never ran counts as caught; a check with none planted is reported as shown; a check whose planted defect was missed is reported as having none | **checked**, run 148 |

## Modelled in `tree/IntentTree.tla`

Bounds: a root and one child, two criteria each, hard or soft; floors of one and two hard gates; at most six changes of shape or confirmations. One level of children; no exceptions, no deferred gates.

**Settled (repair, 2026-11-18; decision 0030).** The data model counts an intent's gates over its descendants, and decision 0017 says moving a criterion into a child loses nothing. So the policy's number is counted over the whole tree, and a child is not held to it on its own; every intent in the tree, each child included, must have at least one hard gate. Holding each child to the policy's number is a planted defect.

**How the properties get their content.** The specification decides confirmation from the order of events (the last confirmation came after the last change of shape) and counts gates from the tree as it is. The kernel keeps one flag, cleared on each change, and a running count of hard gates per intent, updated on each change. The properties say the kernel's confirmation and delivery are exactly the ones the specification calls for, both ways.

**What still restates the rule.** Both sides use the same test of whether every hard gate passes, so a kernel that judged a passing gate wrongly would be wrong on both sides.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C34 | A tree is delivered exactly when it is confirmed since its last change of shape, the whole tree counts at least the hard gates policy demands, every intent has a hard gate in its subtree, and every hard gate passes. Adding or removing a child, or changing a gate, needs confirming again | [0030](../decisions/0030-the-hard-gate-floor-is-counted-over-the-tree.md) | `ConfirmationMatches`, `DeliveryMatches` | A child is removed or added, or a gate edited, and the confirmation stays; an unconfirmed tree is delivered; the root is delivered whatever its child is; a child with no hard gate counts as delivered; the floor is ignored, applied to each child, or counted without the child; the running count keeps a removed child or misses a child's edit | **checked**, run 149 |

The [fixed three-node model](tree-depth/GrandchildTree.tla) extends the counting evidence to depth two under the bounds of [Run 22](runs/run-22/README.md#run-22--a-hard-gate-held-by-a-grandchild). The baseline confirmation and delivery claim still uses Run 9 for additions and removals.

## Modelled in `attempts/Attempts.tla`

Bounds: at most three attempts and two changes of target; the history of events kept in full. Attempts made without taking a ticket leave no record and are outside the model.

**Settled (repair, 2026-11-18; owner direction, decision 0031).** The data model capped only unchanged work; decision 0024 said a trivial change must not reset the count. The owner chose: shopping on the same target is capped at helper; after a change of target a retried agreement keeps its grade until the line has as many attempts that did not agree as policy allows (two by default), and is capped from then on. The result starts again on a new target. Capping every retry, and ignoring the limit, are planted defects.

**How the properties get their content.** The specification is stated over the history of events in the order they happened. The kernel works from its records, one per ticket, updated in place. The properties say the kernel's answers from its records are the ones the history calls for. A kernel that closes the wrong ticket, files an attempt under the target it has when it closes, or forgets attempts when the target changes, is caught even though its answers are computed by the right rule.

**What still restates the rule.** Given records that mirror the history, the result, shopping and retrying are the same expressions on both sides; their content is in how the records are kept. Retrying is worked out from the attempts as they stand, so closing an earlier open attempt as agreed clears the flag.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C35 | On the current target the worst result counts and an attempt left open is a failure. Along the whole line, whatever happened to the target, every attempt is counted, and an agreement after any earlier attempt that did not agree, as the attempts stand now, is reported as retried. It is graded helper at most when shopped on the same target, or when the line has reached the policy's limit of attempts that did not agree; never above what it claimed | [0031](../decisions/0031-an-agreement-after-a-real-change-keeps-its-grade-up-to-a-limit.md) | `WorstCounts`, `RetryIsCapped`, `HistoryIsKept` | Only the latest attempt counts; an open attempt is ignored; the wrong ticket is closed; an attempt is filed under the target at closing; retrying is not reported, or only on the same target; shopping is not flagged; the cap is ignored, applied to every retry, applied without the limit, or one refusal late; the cap raises a level; a change of target forgets attempts | **checked**, run 151 |

## Modelled in `platforms/Platforms.tla`

Bounds: two sets of inputs and three platforms; each platform may record each verdict once, so a platform can disagree with itself.

**Settled (repair, 2026-11-18): the claim is verified for each key.** The data model and the architecture say a result stands in for another platform only when the same key agrees on at least two platforms; decision 0008 says only "checked on two". The model had decided "verified" once for everything, so one key's agreement let another key's single record stand in. That is now a planted defect.

**How the properties get their content.** The specification is stated over every record ever made. The kernel works from what it has filed for each key and platform, updated one record at a time. The properties say every status, every report of a stand-in and every reproducibility answer is the one the records call for.

**What still restates the rule.** Unless a record is filed wrongly, the kernel's store equals what the records say, and status, verification and reproducibility are the same expressions on both sides. Their content is in the filing (one planted defect) and in each planted defect of the rule being caught. Any disagreement about the key, a platform's with itself included, cancels verification, even where two other platforms agree. That is stricter than "two agreeing platforms" read alone, and is now written down as [decision 0032](../decisions/0032-a-stand-in-is-verified-for-its-own-key-and-any-disagreement-withdraws-it.md).

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C15 | A platform's own records decide its status, and both verdicts are a conflict. A status with no record of its own exists only when policy allows stand-ins, the provider claims platform independence and that key has one verdict on at least two platforms; it is then that verdict, reported as a stand-in. Reproducibility differs on any disagreement, a platform's with itself included, agrees with at least two agreeing platforms, and is otherwise unknown | [0008](../decisions/0008-reproducibility-levels.md) | `StatusMatches`, `StandInIsReported`, `ReproMatches` | A record always stands in; stands in unverified, unclaimed, or verified by another key; a stand-in is always passed; another platform's record overrides a platform's own; a platform with both verdicts is passed; only the latest verdict is filed; a stand-in is not reported; one platform alone reproduces; a disagreement is ignored | **checked**, run 151 |

## Modelled in `decisions/Decisions.tla`

Bounds: three names, two of them governed by one decision; two contents and absence. No renaming.

The model keeps what the decision was last reviewed against apart from what the kernel has stored, so a kernel that quietly updates its stored value is caught. **Repair, 2026-11-18:** planted defects now flag too much as well as too little, so both halves of "exactly" are shown able to fail.

**What still restates the rule.** In the design, what the kernel has stored always equals what the decision was reviewed against, so `FlagIsExact` comes down to that equality; its content is in the planted defects.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C16 | A decision is flagged exactly when some name it governs no longer has the content the decision was last reviewed against, including when the name is gone, and whether or not the old content exists elsewhere | [0001](../decisions/0001-decisions-are-nodes.md) | `FlagIsExact` | The kernel tracks contents without names; a name that disappears is not flagged; the stored content is refreshed on every edit; only the first governed name is watched; a name it does not govern flags it; the flag stays after the content is changed back | **checked**, run 148 |

## Modelled in `liveness/Liveness.tla`

Bounds: one obligation, which can or cannot be checked, fixed from the start; at most two edits, two outages and two runs that end without finishing.

**The claim holds only under five assumptions, and they carry most of its weight**: the kernel keeps submitting whatever has no answer; the backend comes back after an outage; a run in flight ends, and once the allowed number of errors and losses is used up every run that is started completes with its answer; edits, outages, errors and losses each happen only a bounded number of times; and the kernel can tell that a run was lost. The third is stronger than "a run ends one way or another", and the model's header now says so. A run that hangs silently for ever is outside the model. The native run command can retry within a caller-supplied budget. Its finite recovery cases exercise exact keys and outcomes. The native run command writes a keyed unsupported reason to the project ledger. Status reads it back, and later runs stop dispatching that key while it still applies. The project-run judge rejects four native defects from these transitions: no retry after unavailable or error, redispatch of a current unsupported key, and treating an error as unsupported. Each witness is a finite trace. Recovery of a lost in-flight submission still needs a durable executor handle and evidence that the earlier submission ended. Continuous scheduling of unfinished work also remains open.

**Repair (issue 27, 2026-11-18).** `EventuallyAnswered` says an answer comes; it accepted a kernel that gives up early by calling a retryable failure "unsupported", since that is an answer too. `AnswerIsRight` checks the other direction: "unsupported" is given only for an obligation that cannot be checked, with a planted defect that gives up on an error. **What still restates the rule:** the only thing of the kernel's that `EventuallyAnswered` tests is which outcomes it tries again after; fairness and the bounds do the rest. `AnswerIsRight` restates how the model's `Complete` decides an answer; its content is the planted defect. That `EventuallyAnswered` accepts the give-up defect is argued from the model (a run that errs has no fairness, so it may give up), not run as a case.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C22 | Under those assumptions, the one obligation in the model eventually has a verdict or the stated reason that it cannot be checked, that then stays, and the stated reason is given only when it is true | [0007](../decisions/0007-execution-backend-is-separate-from-the-verifier.md) | `EventuallyAnswered`, `AnswerIsRight` | After finding the backend down, after a lost run, or after an error, the kernel never tries again; an obligation that cannot be checked is submitted again and again; an error is reported as unsupported | **checked**, run 148 |

## Checked against the seed kernel

| # | Claim | Decision | Check | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C37 | Both kernels give the model's own answer on every state the two dump models reach: the status of each obligation, and for an intent whether it is delivered or fulfilled and how each exception request is graded | [0025](../decisions/0025-the-first-seed-kernel.md) | `tools/check_states.py` over the model checker's list of states; recorded from a development machine, and repeated in CI on every change to main. The run binds what decides the comparison's outcome ([0058](../decisions/0058-c37-binds-what-decides-the-states-comparison.md)): the files the `states` path depends on, computed by `tools/check_repo.py`, and the ten listed defects, by content in a run's `listed_defects` or, as runs 142 to 147 do, by each kernel's whole `defects.json`. Whether each kernel still loads is not judged by that run: every pull request's CI runs both kernels through the kit, the status cases and their unit tests, so a module outside that set that throws at load time is caught on the pull request that adds it | Runs 142, 143, 144, 145, 146, 147, 150, 154, 155, 156, 157, 158 and 159 planted ten listed defects one at a time, two in the evidence model and eight in the intent model, four of each kernel's ([kernel/dump-defects.json](kernel/dump-defects.json), [intent/dump-defects.json](intent/dump-defects.json)); each made between 404 and 34,064 states disagree, after the unchanged copy agreed on every state. The earlier five-defect run in the [review](../docs/reviews/2026-11-17-kit-and-seed.md) was never recorded and is not relied on | **checked**, run 159 |

Earlier comparisons keep their original input bundles. The comparison ties the code to the models for all states within the bounds of the dump models, which are smaller than the main ones: for evidence, two obligations, one run in flight and at most three records; for intents, two criteria and one exception. It says nothing about what the models do not cover.

## Shown by the conformance kit, not by a model

These claims are not checked by a model. The named tools exercise the available kernels and repository entry points on every change. That is evidence at the level `sampled`: it shows the cases that were tried. None of these counts as checked.

| # | Claim | Decision | Exercised by | What that does and does not show | Status |
|---|---|---|---|---|---|
| C7 | The same content has the same identity on every platform, and a path is accepted on all platforms or none | [0004](../decisions/0004-definition-identity-comes-from-the-language-provider.md), [0009](../decisions/0009-platform-order-and-portability-rules.md) | `tools/run_vectors.py`, `tools/run_path_vectors.py`, `tools/path_differential.py` | The vectors and random paths that were tried, on macOS, Linux and Windows. Not every content or path. Only the kernels that were judged. The [protected run at 526267c](https://github.com/sloik/dodona/actions/runs/47040792729) completed the vectors and random path comparisons on all three platforms. The intent 0004 hard count samples Linux and macOS vectors | sampled by the kit |
| C13 | No malformed, late or out-of-order provider message leads to a pass | [0003](../decisions/0003-providers-are-separate-processes.md) | `tools/run_provider_cases.py`, `tools/run_check_cases.py` | Both kernels and the stage-0 reference hosts, against a provider and a checker that break one rule at a time, judged from what the provider and the executor record of what the host sent them, against what the contract says it must send; a host written to forge those records is not caught ([decision 0033](../decisions/0033-a-kernel-hosts-providers.md)). Late and out-of-order messages across several requests in flight are not covered, nor is a process that deliberately leaves the provider's process group or job | sampled by the kit |
| C14 | Adding a platform to the lock changes no existing entry | [0008](../decisions/0008-reproducibility-levels.md) | `tools/check_repo.py` | The staged resolver extends a generated lock with a second platform. It refuses to drop or replace an old pin or change its upstream source, the entry version or the dependency closure. The predecessor and destination are preserved on refusal. The cases use staged fixture releases. | sampled by the kit |
| C18 | A record no trusted kernel wrote is never reused; a torn ledger write never changes a status silently | [0015](../decisions/0015-ledger-integrity-and-record-trust.md) | `tools/run_ledger_cases.py`, `tools/run_kit.py` | A ledger damaged in each listed way, cut at every byte of its last entry, and written by two kernels at once; and status scenarios with records from another writer, another platform and a key that does not match. A crash in the middle of a write is imitated by cutting the file, not caused | sampled by the kit |
| C20 | The conformance kit rejects kernels with known defects. The current manifests list 451 in the first kernel and 496 in the second. Beside those, each manifest lists unit-witnessed planted defects no kit case can judge (32 in the first kernel, 13 in the second), each caught by the unit test it names and counted separately, never in this claim's numbers. The earlier [serial inventories at `9225a1b`](#serial-planted-defect-inventories-at-9225a1b) had named catches for 275 in the first kernel and 319 in the second. | [0011](../decisions/0011-self-hosting-through-a-verified-seed.md) | `tools/kit_adequacy.py`, `kernel2/plant.js` | Earlier reports credited 216 and 244 catches respectively and could count judge crashes as catches. The later serial runs required a named judge rejection for every defect and reported zero unfinished cases. Coverage extends to defects listed by the authors and reviewers. | sampled by the kit |
| C36 | A separation level is never shown without its weakest source, and a fact not covered by a valid attestation is treated as declared | [0024](../decisions/0024-separation-is-graded-not-enforced.md) | `tools/run_kit.py`, `tools/run_attest_check.py`, `tools/run_harness_check.py` | Kernels grading act records: check values written into the kit, others made at test time, and records a reference harness signs after really starting a checker. The key is a published fixture, and the reference harness reads it from a file the working agent could read too, so nothing real is vouched for | sampled by the kit |
| C21 | Two independent kernels agree on real project states, and any disagreement is reported as a conflict | [0011](../decisions/0011-self-hosting-through-a-verified-seed.md) | `tools/kernel_differential.py`, `tools/run_kit.py` | Two kernels, in Rust and JavaScript, the second written without sight of the first, give the same full answers on every scenario and on reshuffled ones. Not on real project states at scale, and a disagreement is reported by the tool, not yet by a kernel as a conflict. Each kernel was written in a fresh context, without sight of the other, with one exception recorded in the README: while the hosts were reworked, the first kernel's author was shown a list quoting lines of the second kernel's host code; both authors are the same make of AI model as the kit's, which a project may or may not want | sampled by the kit |
| C32 | Intent status reports self-graded grants first, whether each grant counts and whether independence is verified | [0019](../decisions/0019-assurance-is-stated-per-link.md), [0020](../decisions/0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md) | `tools/run_kit.py` | Both kernels expose the grant order and whether each grant meets the floor. The verified-independence control uses a fixture key. The named plants omit the ordering or report verified independence with weaker acts | sampled by the kit |


The previous PR 40 Rust run reached its three-hour limit without a tally. The JavaScript run completed, but counted one ledger defect when the judge exited without a mismatch. The Rust inventory now runs in eight shards and requires all of them to complete successfully. The inventories remain 275 Rust and 319 JavaScript defects. [Cancelled Rust job](https://github.com/sloik/dodona/actions/runs/44937841949/job/136948287145) · [Earlier JavaScript job](https://github.com/sloik/dodona/actions/runs/44937841949/job/136948286911).

On 2026-11-22, a local Rust shard containing one defect completed with one catch and reported only shard success. The held-lock JavaScript defect reproduced the old judge's cleanup failure. With the fixture repair, the same defect produced a named held-lock mismatch and a completed 110-case tally. Both unchanged kernels matched all 110 ledger and 253 project-status cases, and the reference matched all 103 project-run cases. The repository's new controls failed before their corresponding fixes and the full repository checker then completed successfully. These are self checks for PR 40. Full hosted mutation results and issue 41's named evidence remain pending.

In the PR 49 follow-up, two local ledger controls reproduced the reused path and the writer deadline conflict. The JavaScript unreleased-lock defect completed with 39 named ledger mismatches. The lock-not-taken defect reached the named held-lock mismatch, then a concurrent writer exited without an answer. The stricter judge kept that run unfinished. The earlier tree-gate mutation produced a mismatch and a separate process failure. Targeting the edit produced exactly the intended mismatch in a completed 150-scenario run. Full named mutation coverage remains pending. [Prior Rust shard results](https://github.com/sloik/dodona/actions/runs/44938518645) · [Prior JavaScript job](https://github.com/sloik/dodona/actions/runs/44940416870/job/136956155202).

At `09e94ff`, all 14 formerly unfinished mutations from the preceding hosted run (eight Rust and six JavaScript) completed two local judge replays each. Both replays for each mutation rejected the case named in its manifest and reported zero unfinished cases. The original mutations could crash, outlive the judge deadline, or produce a response the judge could not read. The revised mutations preserve the intended violation and return a response the judge can evaluate. Runner controls also reject a repeated mismatch from an unrelated case. These are self checks. A complete hosted inventory remains pending. [Prior hosted run](https://github.com/sloik/dodona/actions/runs/44994764410).

### Lint and shard controls

On 2026-11-26, the old lint guard accepted the three planted settings that suppressed a failed dependency, the aggregate or a lint step. The tightened guard rejected all three. The JavaScript runner's eight-shard test matched all 19 named fixture defects to the serial fixture and failed when position 8 was deliberately omitted. All 54 runner tests passed after restoring the source. The JavaScript aggregate's exact command exited 0 with a success result and 1 with failure, cancellation or skip results. These are local self checks; the aggregate command probe supplied the result strings directly.

## Modelled in `varying-samples/VaryingSamples.tla`

The specification counts distinct completed identities in an observation journal. The model's reporting transition uses incremental counters. Each case fixes one declaration with three planned samples, two required agreements and up to four deliveries. Identical replays and unavailable replies can occur before the report.

| # | Claim | Decision | Property or check | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C26 | A varying check is never reported from fewer runs than it declared. The report carries the observed count and agreement, with the verdict set by the declared threshold | [0018](../decisions/0018-hard-soft-and-deferred-gates.md) | `ReportCoverage`, `ReportMatches` | Summarize after the first agreement, count the same identity again, count an unavailable reply, or report a pass below the declared threshold | **checked**, run 148 |

The [varying scenarios](../conformance/README.md#varying-scenarios) judge completion, replays, unavailable results and the agreement threshold in both kernels using preassigned slots. The native project fixtures bind the declared counts and keep an unsampled criterion open through run and status. Recorded sample results can close a confirmed gate when the current targets and all assigned slots match. Policy floors constrain the declared run count and agreement exactly, including where floating-point arithmetic would round up.

## Modelled in `touch-collisions/TouchCollisions.tla`

The specification compares every pair of declared references against a complete index. The reporting transition uses a reverse index populated in any scan order. The two intents may each declare any subset of four paths to two definitions.

| # | Claim | Decision | Property or check | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C27 | Two intents that touch the same definition are reported as colliding before work starts | [0017](../decisions/0017-intent-in-plain-words-broken-down.md) | `ReportExact`, `CollisionShownBeforeWork` | Compare literal paths, count two aliases from one intent as two claimants, or start work before showing a collision | **checked**, run 148 |

The [collision scenarios](../conformance/README.md#collisions-scenarios) exercise alias resolution, distinct intent claimants and work-start ordering in both kernels using a supplied complete index.

## Modelled in `executor-boundary/ExecutorBoundary.tla`

The model follows a request to one of two configured endpoints. It can observe unavailability or receive up to two reports. A report that changes the platform or tool identity is refused before it produces evidence. A valid reply can still settle the original handle after reconnecting and rejecting a mismatched reply.

| # | Claim | Decision | Property or check | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C11 | A check runs on the configured executor. A mismatch between requested and reported tools or platform gives no check evidence. | [0007](../decisions/0007-execution-backend-is-separate-from-the-verifier.md) | `DispatchUsesConfiguration`, `EvidenceRequiresReportedIdentity`, `MismatchReportsError`, `UnavailableIsVisible`, `RejectionKeepsHandle` | Misroute, fall back silently, accept unavailable, substitute reported identities, or discard a retained handle after rejecting its reply | **checked**, run 148 |

The [project-run scenarios](../conformance/README.md#how-a-projects-run-is-judged) exercise C11 at the executor boundary. Batch cases distinguish an unavailable executor from a report with a different platform or tool digest. The native session probe checks that a mismatched report for a saved handle reaches neither the verifier nor the evidence ledger, and that both kernels can still finish using matching reports for the original handles. The two session plants in each kernel replace one reported field with the requested value.

## Modelled in `reference-policy/ReferencePolicy.tla`

The model fixes one protected policy and allows five working policies, up to two edits and one evidence observation. It varies the bound, required obligations, allowed providers and reference availability. A pass at the working bound can coexist with a visible difference.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C17 | A change to the working policy remains visible when the working policy permits a pass, and an unavailable reference is reported as unavailable | [0014](../decisions/0014-policy-is-separate-from-configuration.md) | `ComparisonExact` | Ignore the bound, required obligations or allowed providers. Follow the editable policy as the reference. Report an unavailable reference as equal. | **checked**, run 148 |

The [native status fixtures](../conformance/README.md#how-a-projects-status-is-judged) exercise the corresponding comparisons in both kernels. The obligation and provider fixtures test visibility of the authored changes while applicability of those fields is still reported as policy doubt.

Decision 0055 slice 2 (rules 1 and 2) changed what two of the fixtures that `conformance/kernel/index.json` binds to this model's cases expect, and kept their names. In "a lower sampling floor remains visibly different from the reference" (bound to `reach_pass_against_weakening`, `mutant_ignore_bound` and `mutant_follow_working`) the report still says `passed` with the comparison `differs`, which is what the model's `report.passed` and `report.comparison` stand for; the project's stated status is now `unknown`, with the doubt that the policy differs from its reference and no change of policy counts, because the owner ledger holds no `change-policy` act. In "an explicit unavailable policy reference has no identity" (bound to `mutant_missing_is_same` and `reach_report_unavailable`) the comparison is still reported as `unavailable`; the stated status is now `unknown` instead of `nothing-required`, with the doubt that the policy was not compared with the reference it names. The model does not model the stated status, so C17's statement is unchanged and the model was not touched; the two "changed authored … remain visible" fixtures also carry rule 2's doubt now, and their expectations, `unknown` already, still hold.

## Modelled in `executor-boundary/ExecutorRestart.tla`

The model follows one logical submission with a fixed request, one executor and one restart. The executor retains its key-to-handle association and completed results. The kernel can crash before the executor accepts the request, after acceptance but before the returned handle is saved, or after the handle is saved. The model tracks actual executor starts separately from returned handles. Its executor assumption control breaks deduplication to show how the same key and handle can hide a second start. The recovery cases each require a reachable completion for the original handle. The bounds exclude confirmed loss and replacement, multiple submissions and eventual progress.

| # | Claim | Decision | Property or check | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C12 | A run is not submitted twice and not lost across a kernel restart, within the bounds below: one submission, one restart, no confirmed loss, and an executor that keeps its key-to-handle association, so that it does not start a second run under one key | [0007](../decisions/0007-execution-backend-is-separate-from-the-verifier.md) | `AtMostOneStart`, `SameSubmission`, `PreparationSurvives`, `SavedHandleIsPolled` | Replay with a different key, lose the prepared submission, or resubmit instead of polling a saved handle. An executor assumption control starts twice under one key | **checked**, run 148 |

## Not yet modelled

For executor restart, the bounded model covers the three crash points above. Confirmed loss and replacement, recovery across repeated restarts, and interleaving several logical submissions remain open formal questions.

## Recorded runs

The account of run `<n>` is `spec/runs/run-<n>/README.md`, and [runs/README.md](runs/README.md) says what is kept beside it. The sections below are not runs.

### Not a run: the first attempt at the rewritten models

A job with every case of the seven rewritten models was stopped by the queue part of the way, when the planner model outgrew the space a job is allowed. Thirty cases of four models had finished by then and each showed what it was expected to. They are not recorded as a run and no claim rests on them: a job that did not complete proves nothing here, whatever it left behind. The planner model has since been bounded by depth.

### Individual case wall limit

On 2026-11-26 a self qualification ran the site driver from `16a6074` with three cases in one batch. The one-millisecond control reported `timed-out` and could not be credited by the model judge. The next `assurance/design` case completed with exit 0 and no violation. The planted `assurance/mutant_always_nothing` case completed with exit 12 and named `WeakestLink`. The batch completed with native exit 0 and its end marker listed all three cases. Both tool measurements met the site's pins.

The local site tests caught the original missing wall limit and the original loss of the timeout report. The driver test discarded a partial kept file and preserved the next case's output. The executor test kept the timeout and the next case's exit separate, and reported cancellation when the complete-batch marker was removed. The production workflow cutover still needs its full qualification.

### Protected policy for native model requests

On 2026-11-26 the site builder validated the policy at its exact checkout commit and prepared both native requests with that policy and the same ledger. The unit tests refused changes to the policy artifact and a different checkout. A working-copy substitution and a comparison that confused a boolean with a number each failed the tests when planted.

Both kernels gave identical status reports on the 425-entry retained ledger. They listed the same 121 current model obligations, all unknown under the new runner key. This self check used retained evidence and started no model checker. [Source ledger](https://github.com/sloik/dodona/actions/runs/45819303936/artifacts/15121911961).

### Native model result gate

On 2026-11-26 the Rust run command filed 121 verdicts through a stand-in that matched every submitted case to the successful archived model run. The JavaScript status command read the resulting ledger independently. The site gate accepted all 121 cases after checking their descriptions, input identities, captured bytes, exits and expected outcomes. The second run reused all 121 with zero submissions and preserved the ledger bytes. The schema judge accepted all 504 transcript messages across the two runs. This self replay used archived model output. [Archived model output](https://github.com/sloik/dodona/actions/runs/45819303936/artifacts/15122115095).

The eight site tests covered fresh and reused verdicts, exact inventory, ledger agreement, missing reports, timeouts, wrong inputs and raw output. Isolated plants removing the exact inventory, captured digest or expected outcome check each failed its named test.

An unavailable-client control used the workflow candidate `4d72c85` and the ordinary queue client pointed at an absent socket. The client returned unavailable exit 75 with no job or native exit. The kernel reported 121 unavailable checks and zero passes, and the ledger bytes were unchanged. The independently read status had 121 unknown results, and the native result gate refused to keep the ledger. All 252 provider messages validated. This self check exercised the unavailable path for the exact candidate.

### Completed named defect inventory at `0c3a46f`

Both required aggregates and all 16 shards completed successfully on 2026-11-22. A self reconciliation compared the named rejections in every shard log to its exact manifest slice at that commit. Every name appeared once in the assigned shard, and each shard's reported catch count matched its slice, with zero unfinished defects. Rust caught 275 of 275 and JavaScript caught 319 of 319. The JavaScript receipts also report successful cleanup. The JavaScript shard jobs took about 36 to 45 minutes each. The later [serial inventories](#serial-planted-defect-inventories-at-9225a1b) ran separately. The hosted aggregate failure, cancellation and skip controls are recorded in issue 58. [Repository run](https://github.com/sloik/dodona/actions/runs/45069190690) · [Issue 41](https://github.com/sloik/dodona/issues/41) · [Issue 58](https://github.com/sloik/dodona/issues/58).

### Serial planted-defect inventories at `9225a1b`

On 2026-11-27 the exact Rust inventory of 275 defects finished before the exact JavaScript inventory of 319 defects began. Both CLI commands exited 0 after cleaning their owned scratch. Each inventory name has a named judge witness, in manifest order. Neither run had unfinished defects. The [serial witness record](../docs/reviews/2026-11-27-serial-defect-witnesses.md) preserves the per-defect evidence, timestamps and input and transcript hashes. Separation is `self`. A later Windows portability fix changed how the supervisor reads the end of the receipt pipe. It kept the manifests, judges and recorded serial inputs fixed.

The worker-crash controls produced an unfinished result and removed only the interrupted worker's copy when its supervisor survived. Removing the supervisor's cleanup made those controls fail. Killing both processes left an owned directory and no success summary in each fixture. Recovery after that hard stop is tracked in [issue 71](https://github.com/sloik/dodona/issues/71).

### Provider transcript replay of `0c3a46f`

The model job completed with 121 of 121 cases matching their expected outcomes. In the downstream job both kernels agreed on all 71,744 retained evidence states and 78,894 retained intent states per kernel. The downstream job still failed. Its schema judge found two enumeration messages missing required `inputs` among 736 recorded messages. The failed workflow did not publish a ledger for subsequent runs to reuse. [Model workflow](https://github.com/sloik/dodona/actions/runs/45069190821).

On 2026-11-26, the original transcripts reproduced both schema errors. The new repository probe also failed on the original host. With the host repair it passed along with the 162 repository unit tests. In a self replay, collection produced the same 121 pending requests, with the same run keys, as the archived run. Concluding from the archived output reported 121 passing obligations and no errors or refusals. The schema judge accepted all 736 newly recorded messages. This replay used the retained outputs and did not submit model computation.

### Checker-host continuation replay

On 2026-12-01, the checker fixture sent a verdict under the preceding continuation's request ID after two completed runs. The native hosts refused it with `wrong-id`. Their planted variants accepted it and the judge rejected both replays per kernel. The matched positive control sent the verdict under the current request ID. The judge compared both executor requests and returned reports for the replay and its control. [Checker-host cases](../conformance/provider/check-cases.json).

### Native restart between two checker runs

On 2026-12-01, both native kernels matched all three restart cases locally. In the two-round case the first invocation left two accepted submissions and no verdict. A fresh kernel polled both original handles, passed the reports to a restarted provider in order and appended one evidence entry binding the original run keys, report identities and captured output identities. A third invocation sent no executor work and left the ledger bytes unchanged. Both planted kernels resubmitted the second run and failed the new case on both replays. The case uses a persistent fixture and a provider that reconstructs its run description. [Restart probe](../conformance/project/probe_native_executor_resume.py).

### Source-bound mutation receipts

On 2026-12-01, a local replay reconciled the 16 retained shards from revision `1f9a80b`. The replay added source lines from that archived run's recorded revision. The new form returned 282 named Rust catches and 326 named JavaScript catches, with distinct SHA-256 identities for the exact manifest and each replayed shard. An omitted source line was refused for each language. An isolated Node test of the receipts earned sampled credit for intent 0005 criterion 3 in both kernels. A changed source invalidated the old credit, and both a wrong source and altered shard bytes failed on recheck. The consumer ran in a local replay project. [Original run](https://github.com/sloik/dodona/actions/runs/46619997109).
