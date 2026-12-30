# Architecture claims

Each claim the architecture makes, the check that could show it false, and whether that check has run.

The [claim coverage check](../conformance/project/claim-coverage.test.js) reads the named model properties and the [scenario catalogue](../conformance/project/claim-scenarios.json). This sampled check verifies the references used by intent 0002 criterion 1. The statuses below still depend on their recorded model runs and conformance evidence.

Status values:

- **checked**: every case of the check ran to completion with the expected outcome, including its planted defects, against the model files as they are now. The run is listed under [Recorded runs](#recorded-runs) and in [runs/index.json](runs/index.json); the repository checks fail if a claim is marked checked and its model files have changed since.
- **modelled, unchecked**: a model exists; no completed run of every case, its planted defects included, is recorded for the files as they are now.
- **sampled by the kit**: no model checks the claim; the named tools run the listed cases on every change. It says those cases gave the expected answers on the kernels judged. It does not say the claim holds beyond them, and it is never counted as checked.
- **not yet modelled**: the claim is only prose so far.

What a `checked` status means here, and no more:

- **Many of these properties still restate a rule.** A second review on 2026-11-18 found that most properties in seven rewritten models restated their own definitions ([log](../docs/reviews/2026-11-18-rewritten-models.md)). Issue 27 repaired six of them: each keeps a specification, stated over the history of events or every record, apart from a kernel working from what it stores, and adds planted defects for the direction a property did not check. Where the two sides still compute the same thing from equal values, the section says so under **What still restates the rule**; there `checked` means the rule is written down exactly and each planted defect listed is caught, not that the rule is right.
- A bounded model check shows a property for the bounds in the configuration, not for all sizes. Each section states its bounds.
- Apart from [the ledger's own](#modelled-in-ledgerledgerwritestla), the models have one kernel and a ledger that keeps what it is given. Their hashes are abstract and never collide.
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

Bounds: one intent with two or three criteria (hard and deferred), at most two wordings agreed to, at most one or two amendments, three separation levels.

This model is narrow. It takes a recorded separation level as given and checks only what the kernel does with it; whether the level is true is outside it. `DeliveredSound`, `DeliveredGuarded` and `FulfilledSound` can only catch a kernel that computes the report wrongly. `DeliveredConfirmed`, `GateProvenance`, `AgreementStands` and `AmendmentStands` compare what the kernel finds under the key of a wording with the wordings that the owner agreed to and the amendments as they were granted. Not covered: child intents, the text of criteria, assurance levels, time limits, checks that vary between runs, an amendment asked for while the intent is a draft, and what a project still has to settle about an amendment for an earlier wording. That last rule stands in no model, only in the [status scenarios](../conformance/README.md#status-scenarios).

The model was rewritten on 2026-11-17 to add the baseline, the unguarded rule and graded separation, and on 2026-12-29 so that an agreement belongs to a wording and an amendment to its agreement ([decision 0107](../decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md)). Runs 3 and 4 were of versions before the first of these changes, runs 6 to 153 of versions before the second. None of them supports a current claim.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C23 | An intent is never reported delivered with a hard gate not passed, nor fulfilled with a deferred gate open | [0018](../decisions/0018-hard-soft-and-deferred-gates.md) | `DeliveredSound`, `FulfilledSound` | A hard gate whose check has not run is treated as passed; an open deferred gate does not block fulfilment | **checked**, run 178 |
| C25 | While an intent is confirmed, a gate differs from the baseline only through an amendment on record that took effect under this wording, and only the owner's amendments take effect. Such an amendment stands for as long as the intent has that wording, and again when the wording comes back | [0020](../decisions/0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md), [0107](../decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md) | `GateProvenance`, `AmendmentStands`, `OnlyOwnerAmends` | A gate is edited and the intent stays confirmed; the worker's amendment takes effect; an amendment goes on under the next wording; an edit, the same agreement given again or an agreement to another wording ends an amendment | **checked**, run 178 |
| C28 | Amendments are live rules: a sufficiently separate owner's amendment can open the way to delivery, and one below the floor cannot | [0020](../decisions/0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md) | `NeverDeliveredByAmendment` is violated in [the reachability case](intent/reach_delivered_by_amendment.cfg) and holds in [the weak-grantor case](intent/floor_blocks_weak_grantor.cfg) | (reachability) | **checked**, run 178 |
| C29 | An intent is never reported delivered in a wording that the owner has not agreed to. An agreement counts for as long as the intent has that wording, and again when the wording comes back. A later agreement takes nothing from an earlier one | [0017](../decisions/0017-intent-in-plain-words-broken-down.md), [0107](../decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md) | `DeliveredConfirmed`, `AgreementStands` | An unconfirmed intent is reported delivered; an edit ends the agreement to the wording it changes; only the last agreement counts | **checked**, run 178 |
| C30 | An intent with fewer hard gates than policy demands is never reported delivered. Children are not modelled. Every configuration sets `MinHard = 1`, so the model shows this only for an intent with no hard gate, not for a higher floor | [0018](../decisions/0018-hard-soft-and-deferred-gates.md) | `DeliveredGuarded` | An intent with no hard gate is reported delivered | **checked**, run 178 |
| C33 | An act with no separation recorded is graded `self`, as is the worker granting to itself; an amendment below policy's floor does not take effect; the level reported is the level used | [0024](../decisions/0024-separation-is-graded-not-enforced.md) | `DefaultIsLowest`, `WorkerIsSelf`, `FloorHolds`, `LevelShown` | Nothing recorded treated as a high level; the worker keeps the level it wrote down; an amendment below the floor takes effect; a higher level shown than recorded | **checked**, run 178 |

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
| C24 | The shown level of a criterion is the weakest of its evidence links. Native reports expose the level of each effective criterion, including the cap applied after an amendment, the level that each of its checks reaches for it before any cap, and for each check that has passed the class and the rank of every result that its level can come from ([decision 0097](../decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md)). The model covers three links and no amendment; the native reports, the cap after an amendment and what a result says about its strength are judged by kit scenarios, not by `WeakestLink` | [0019](../decisions/0019-assurance-is-stated-per-link.md) | `WeakestLink` | The links are averaged; the level is always the lowest; the middle link is skipped; the kernel's scale puts observed above sampled | **checked**, run 148 |
| C31 | A link with nothing reported counts as none and never raises the level. In a native report that holds for the link from the specification to the code: a criterion with a check of a specification, and none that looked at code, shows `none` until its owner has confirmed that it isn't about code ([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)). The model has no kind of check and no such declaration, so kit scenarios judge that part, not `WeakestLink` | [0019](../decisions/0019-assurance-is-stated-per-link.md) | `WeakestLink` | A link nobody reported is left out | **checked**, run 148 |
| C19 | A check is reported as shown able to fail exactly when it has planted defects and every one was caught; with none planted it says so, and with one missed it says that | [data model](../MODEL.md#3-obligations) | `NonVacuitySound` | A planted defect that never ran counts as caught; a check with none planted is reported as shown; a check whose planted defect was missed is reported as having none | **checked**, run 148 |

## Modelled in `tree/IntentTree.tla`

Bounds: a root and one child, two criteria each, hard or soft, with every choice of gates at the start and one criterion of each whose gate is edited; floors of one and two hard gates; any number of edits, additions, removals and agreements. One level of children; no exceptions, no deferred gates; the owner always agrees to every intent of the tree at once.

**Settled (repair, 2026-11-18; decision 0030).** The data model counts an intent's gates over its descendants, and decision 0017 says moving a criterion into a child loses nothing. So the policy's number is counted over the whole tree, and a child is not held to it on its own; every intent in the tree, each child included, must have at least one hard gate. Holding each child to the policy's number is a planted defect.

**How the properties get their content.** The specification keeps every tree that the owner agreed to, as it stood. It calls a tree confirmed when each of its intents has a wording that it had in one of them, and counts gates from the tree as it is. The kernel keeps the key of each single wording agreed to, and a running count of hard gates per intent, updated on each change. The properties say the kernel's confirmation and delivery are exactly the ones the specification calls for, both ways.

**What still restates the rule.** Both sides use the same test of whether every hard gate passes, so a kernel that judged a passing gate wrongly would be wrong on both sides.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C34 | A tree is delivered exactly when it is confirmed, the whole tree counts at least the hard gates policy demands, every intent has a hard gate in its subtree, and every hard gate passes. It is confirmed exactly while each of its intents has a wording, its own gates and its children, that the owner has agreed to. So adding or removing a child, or changing a gate, needs confirming again unless it brings back what was agreed to. In a native report a hard criterion that shows less than policy asks of hard ones doesn't pass either ([decision 0097](../decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md)). The model has no levels, so kit scenarios judge that part (C38), not `DeliveryMatches` | [0030](../decisions/0030-the-hard-gate-floor-is-counted-over-the-tree.md), [0107](../decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md) | `ConfirmationMatches`, `DeliveryMatches` | A child is removed or added, or a gate edited, and the confirmation stays; an edit or a removal ends an agreement for good; only the last agreement counts; agreements from different times don't add up to a confirmed tree; an unconfirmed tree is delivered; the root is delivered whatever its child is; a child with no hard gate counts as delivered; the floor is ignored, applied to each child, or counted without the child; the running count keeps a removed child or misses a child's edit | **checked**, run 178 |

The [fixed three-node model](tree-depth/GrandchildTree.tla) extends the counting evidence to depth two: a chain of three intents with one criterion each, hard or soft, a floor of two, and any number of gate edits and agreements. It has no additions or removals; only the model above judges those.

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
| C37 | Both kernels give the model's own answer on every state the two dump models reach: the status of each obligation, and for an intent whether it is delivered or fulfilled and how each exception request is graded | [0025](../decisions/0025-the-first-seed-kernel.md) | `tools/check_states.py` over the model checker's list of states; recorded from a development machine, and repeated in CI on every change to main. The run binds what decides the comparison's outcome ([0058](../decisions/0058-c37-binds-what-decides-the-states-comparison.md)): the files the `states` path depends on, computed by `tools/check_repo.py`, and the ten listed defects, by content in a run's `listed_defects` or, as runs 142 to 147 do, by each kernel's whole `defects.json`. Whether each kernel still loads is not judged by that run: every pull request's CI runs both kernels through the kit, the status cases and their unit tests, so a module outside that set that throws at load time is caught on the pull request that adds it | Runs 142, 143, 144, 145, 146, 147, 150, 154, 155, 156, 157, 158, 159, 160, 161, 162, 163, 164, 165, 166, 167, 168, 170, 171, 172, 173, 174, 175, 176, 177 and 179 planted ten listed defects one at a time, two in the evidence model and eight in the intent model, four of each kernel's ([kernel/dump-defects.json](kernel/dump-defects.json), [intent/dump-defects.json](intent/dump-defects.json)); each made between 404 and 34,064 states disagree, after the unchanged copy agreed on every state. The earlier five-defect run in the [review](../docs/reviews/2026-11-17-kit-and-seed.md) was never recorded and is not relied on | **checked**, run 179 |

Earlier comparisons keep their original input bundles. The comparison ties the code to the models for all states within the bounds of the dump models, which are smaller than the main ones: for evidence, two obligations, one run in flight and at most three records; for intents, two criteria and one exception. It says nothing about what the models do not cover.

## Shown by the conformance kit, not by a model

These claims are not checked by a model. The named tools exercise the available kernels and repository entry points on every change. That is evidence at the level `sampled`: it shows the cases that were tried. None of these counts as checked.

| # | Claim | Decision | Exercised by | What that does and does not show | Status |
|---|---|---|---|---|---|
| C7 | The same content has the same identity on every platform, and a path is accepted on all platforms or none | [0004](../decisions/0004-definition-identity-comes-from-the-language-provider.md), [0009](../decisions/0009-platform-order-and-portability-rules.md) | `tools/run_vectors.py`, `tools/run_path_vectors.py`, `tools/path_differential.py` | The vectors and random paths that were tried, on macOS, Linux and Windows. Not every content or path. Only the kernels that were judged. The [protected run at 526267c](https://github.com/sloik/dodona/actions/runs/47040792729) completed the vectors and random path comparisons on all three platforms. The intent 0004 hard count samples Linux and macOS vectors | sampled by the kit |
| C13 | No malformed, late or out-of-order provider message leads to a pass | [0003](../decisions/0003-providers-are-separate-processes.md) | `tools/run_provider_cases.py`, `tools/run_check_cases.py` | Both kernels and the stage-0 reference hosts, against a provider and a checker that break one rule at a time, judged from what the provider and the executor record of what the host sent them, against what the contract says it must send; a host written to forge those records is not caught ([decision 0033](../decisions/0033-a-kernel-hosts-providers.md)). Late and out-of-order messages across several requests in flight are not covered, nor is a process that deliberately leaves the provider's process group or job | sampled by the kit |
| C14 | Adding a platform to the lock changes no existing entry | [0008](../decisions/0008-reproducibility-levels.md) | `tools/check_repo.py` | The staged resolver extends a generated lock with a second platform. It refuses to drop or replace an old pin or change its upstream source, the entry version or the dependency closure. The predecessor and destination are preserved on refusal. The cases use staged fixture releases. | sampled by the kit |
| C20 | The conformance kit rejects kernels with known defects. Each kernel's manifest lists its own ([first](../kernel/defects.json), [second](../kernel2/defects.json)). Beside those, it lists unit-witnessed planted defects no kit case can judge, each caught by the unit test it names and counted separately, never in this claim's numbers. The earlier [serial inventories at `9225a1b`](#serial-planted-defect-inventories-at-9225a1b) had named catches for 275 in the first kernel and 319 in the second. | [0011](../decisions/0011-self-hosting-through-a-verified-seed.md) | `tools/kit_adequacy.py`, `kernel2/plant.js` | Earlier reports credited 216 and 244 catches respectively and could count judge crashes as catches. The later serial runs required a named judge rejection for every defect and reported zero unfinished cases. Coverage extends to defects listed by the authors and reviewers. | sampled by the kit |
| C36 | A separation level is never shown without its weakest source, and a fact not covered by a valid attestation is treated as declared | [0024](../decisions/0024-separation-is-graded-not-enforced.md) | `tools/run_kit.py`, `tools/run_attest_check.py`, `tools/run_harness_check.py` | Kernels grading act records: check values written into the kit, others made at test time, and records a reference harness signs after really starting a checker. The key is a published fixture, and the reference harness reads it from a file the working agent could read too, so nothing real is vouched for | sampled by the kit |
| C21 | Two independent kernels agree on real project states, and any disagreement is reported as a conflict | [0011](../decisions/0011-self-hosting-through-a-verified-seed.md) | `tools/kernel_differential.py`, `tools/run_kit.py` | Two kernels, in Rust and JavaScript, the second written without sight of the first, give the same full answers on every scenario and on reshuffled ones. Not on real project states at scale, and a disagreement is reported by the tool, not yet by a kernel as a conflict. Each kernel was written in a fresh context, without sight of the other, with one exception recorded in the README: while the hosts were reworked, the first kernel's author was shown a list quoting lines of the second kernel's host code; both authors are the same make of AI model as the kit's, which a project may or may not want | sampled by the kit |
| C32 | Intent status reports self-graded grants first, whether each grant counts and whether independence is verified | [0019](../decisions/0019-assurance-is-stated-per-link.md), [0020](../decisions/0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md) | `tools/run_kit.py` | Both kernels expose the grant order and whether each grant meets the floor. The verified-independence control uses a fixture key. The named plants omit the ordering or report verified independence with weaker acts | sampled by the kit |
| C38 | A criterion below the level that policy asks of its gate isn't counted as met, and the report says what keeps it there | [0097](../decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md) | `tools/run_kit.py`, `tools/run_status_cases.py` | Both kernels, with policies that name every level of the scale for hard and deferred gates and some of them for soft ones, and with each thing that can lower a level: an accepted exception, a match below the policy's floor, an observation, a sample, and checks that looked at no code. The cases state the level of each result themselves. Whether a provider's level is right for what it did isn't shown | sampled by the kit |
| C39 | The result of a conformance check counts only for the specification, the mapping and the code it was made with, each in its own role, and shows no more than its provider offers for such checks | [0100](../decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md) | `tools/run_status_cases.py`, `tools/run_run_cases.py`, `tools/run_check_cases.py` | Both kernels: with a mapping whose text changed after the pass, with two files that hold the same text and change places between each two of the three roles, with a role that has no file, with a file in two roles, and with a rank or a class that the provider offers only for the other kind of check. Whether a mapping pairs the right things isn't shown. A report names its files, and whoever confirms the goal has to look | sampled by the kit |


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

## Modelled in `ledger/LedgerWrites.tla`

Two kernels and a stranger append to one ledger file, as [the ledger's format](../protocol/ledger.md) describes it. Every part of an append is a step of its own: take the lock, read, cut torn bytes off, write a piece of the line, write the rest, flush, let go of the lock, answer. A kernel can die between any two steps, and a write or a flush can fail. The power can go at any moment. The disk then holds any state that the file has had since it was last flushed. The bounds are three appends in all, two deaths or power losses, and one failed write or flush.

| # | Claim | Decision | Property | Planted defect that must fail | Status |
|---|---|---|---|---|---|
| C18 | A record no trusted kernel wrote is never reused; a torn ledger write never changes a status silently. An entry that a kernel has confirmed stays, and no crash, failed write or second writer makes a ledger that a reader has to refuse. A conditional append stands directly behind the entry that its caller named | [0015](../decisions/0015-ledger-integrity-and-record-trust.md) | `OnlyWholeAndOwn`, `CutOffIsSaid`, `ToldIsKept`, `NeverCorrupt`, `RefusedForAReason`, `GuardIsKept` | Count a stranger's entry, or one whose line isn't finished. Read past a torn ending without a word. Confirm an entry before it is flushed, or after its write failed. After a failed write cut one line too many off, or leave the piece. Append without the lock, from what was read before it was taken, or behind torn bytes. Ignore the entry that the caller named | **checked**, run 169 |

What a caller was told, which lines a kernel wrote to their end and what went wrong are recorded beside the file. The properties compare what a reader makes of the file with that. **What still restates the rule:** `GuardIsKept` compares the two entries that the kernel compares itself. A stranger's entry never counts here because the stranger signs with a name of its own.

**The claim rests on four assumptions.** A case for each breaks it, and the claim then fails:

- Nobody removes the lock file of a kernel that still writes (`assumption_clear_a_live_lock`).
- After a power loss the disk holds a beginning of what was written, never the end of a line without its middle (`assumption_disk_keeps_a_later_piece`).
- Once the content of a new ledger is flushed, the disk also keeps its name (`assumption_disk_forgets_a_new_file`). No kernel here flushes the folder.
- Nobody who may write the file signs with an accepted kernel's name (`assumption_stranger_takes_the_name`).

**A limit that the model shows:** a reader doesn't take the lock. So it can count an entry that is written and not flushed yet, and a power loss can take that entry away again (`reach_seen_and_lost`). Its writer had not confirmed it.

The model leaves out how long an append waits for the lock, the recoverable writer of [decision 0047](../decisions/0047-serialise-recoverable-ledger-writes.md), an append of several entries at once, a stranger leaving a partial line, and bytes that somebody changes in the middle of the file. The kit judges the last of these.

**The kit samples the same claim on both kernels.** `tools/run_ledger_cases.py` damages a ledger in each listed way, cuts it at every byte of its last entry, lets two kernels write at once and lets an append wait while another entry is written. Status scenarios bring records from another writer, from another platform and with a key that does not match. A crash in the middle of a write is imitated by cutting the file, not caused. A unit test in each kernel gives an append a disk whose flush fails. [The coverage index](../conformance/kernel/index.json) names what stands for each planted defect of the model.

## Not yet modelled

For executor restart, the bounded model covers the three crash points above. Confirmed loss and replacement, recovery across repeated restarts, and interleaving several logical submissions remain open formal questions.

## Recorded runs

### Run 1: `kernel/EvidenceReuse.tla`, 2026-11-17

Checker: TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802), from tla2tools 1.7.4, one worker. Model files (SHA-256): `EvidenceReuse.tla` `3d4b878a24d6e96d925b4c7d0406041eb42648974db8a59b4792a2d480312c20`, `MC.tla` `85f57a901972d333d7939e49da4d89a91851c09c6cd26e1a0b6ec060b5b56c8c`. The checker and the runtime under it are not pinned by digest yet.

13 of 14 cases matched. **The main design case did not complete** in this run; see run 2.

| Case | Expected | Result | States generated / distinct | Match |
|---|---|---|---|---|
| `design` | no violation | **did not complete**: the checker ran out of its disk allowance after 2,581,743 distinct states, with 310,237 still to explore and no violation found so far | 17,611,514 / 2,581,743 | no |
| `design_three_hashes` | no violation | no violation, search complete | 1,660,815 / 202,428 | yes |
| `design_flaky` | no violation | no violation, search complete | 315,212 / 38,704 | yes |
| `reach_pass` | `NeverPassed` violated | violated | 68 / 37 | yes |
| `reach_fail` | `NeverFailed` violated | violated | 88 / 47 | yes |
| `reach_reuse` | `NeverReusedAfterChange` violated | violated | 249 / 130 | yes |
| `reach_conflict` | `NeverConflict` violated | violated | 274 / 134 | yes |
| `mutant_key_omits_tool` | `Sound` violated | violated | 230 / 120 | yes |
| `mutant_complete_with_current_key` | `Sound` violated | violated | 223 / 117 | yes |
| `mutant_complete_with_current_key_consistent` | `Consistent` violated | violated | 2,904 / 1,190 | yes |
| `mutant_unavailable_is_pass` | `Provenance` violated | violated | 61 / 33 | yes |
| `mutant_pass_outranks_fail` | `NoPassOverFail` violated | violated | 274 / 134 | yes |
| `assumption_undeclared_dep` | `Sound` violated | violated | 266 / 140 | yes |
| `assumption_flaky_provider` | `Sound` violated | violated | 33 / 16 | yes |

Every violation ended with the checker's exit code 12 and every completed search with 0. The incomplete case ended with 255.

What this run establishes: C4, C5 and C6, which need only the small instance or a violation. For C1 to C3 it establishes that each planted defect is caught, and that the properties hold on the small three-hash instance; it does not establish them at the main bounds.

### Run 2: the main design case, 2026-11-17

Same checker, same `EvidenceReuse.tla` and `MC.tla` as run 1, with root module `MCDesign.tla` (SHA-256 `0506b653fb859765ffbbb46ce34e713137826240c571361ba9792228eff3439b`) and `design.cfg` (`c214becbb3978d011b9d1f890f9f84d967858aeede311d85fcf46ec0edaaa451`). The bounds are unchanged. The only difference from run 1 is a state view that leaves out the history variable `changed`, which none of the checked properties read and no action uses to decide anything else; the reasoning is in `MCDesign.tla`.

| Case | Expected | Result | States generated / distinct | Match |
|---|---|---|---|---|
| `design` | no violation of `TypeOK`, `Sound`, `Provenance`, `Consistent`, `NoPassOverFail` | no violation, search complete, depth 33 | 12,599,304 / 1,540,096 | yes |

With run 1, all 14 cases of this model matched. C1 to C6 were checked on that basis, for the bounds and assumptions stated at the top of this file, and for the model only.

The soundness of using a state view was an argument, not something the checker verified. Run 5 repeats the case without the view, so nothing rests on that argument any more.

### Run 3: `intent/IntentGates.tla`, 2026-11-17 (superseded)

**This run was of an earlier version of the model. The model has since been rewritten, so this run supports no current claim.** It is kept as a record.

Checker: TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802), one worker. Model files (SHA-256): `IntentGates.tla` `164207df042124401ac7e40852621eb6ef8d25eec9ff9f2b983da53216039cfa`, `MC.tla` `858ad6b8f3cbb0b0efae74ac7a6dc208b248a3b955de0b5866b68d7cf1e7f9a5`.

All 13 cases matched.

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_separate_owner` | no violation | no violation, search complete | 11,989 / 999 |
| `design_same_party_strict` | no violation | no violation, search complete | 7,129 / 594 |
| `design_same_party_lenient` | no violation | no violation, search complete | 11,989 / 999 |
| `strict_blocks_self_amendment` | no violation | no violation, search complete | 7,129 / 594 |
| `reach_delivered` | `NeverDelivered` violated | violated | 15 / 14 |
| `reach_fulfilled` | `NeverFulfilled` violated | violated | 160 / 86 |
| `reach_delivered_by_amendment` | `NeverDeliveredByAmendment` violated | violated | 22 / 20 |
| `mutant_worker_can_amend` | `OnlyOwnerAmends` violated | violated | 20 / 14 |
| `mutant_self_counts` | `NoSelfWhenIndependent` violated | violated | 8 / 8 |
| `mutant_hide_self` | `SelfShown` violated | violated | 8 / 8 |
| `mutant_silent_change` | `GateProvenance` violated | violated | 14 / 14 |
| `mutant_delivered_ignores_unknown` | `DeliveredSound` violated | violated, in the initial state | not reported by the checker |
| `mutant_deferred_as_passed` | `FulfilledSound` violated | violated | 15 / 14 |

A defect in the judge, found by this run: `tools/check_models.py` at first reported `mutant_delivered_ignores_unknown` as a mismatch. The checker had found the right property violated, and words a violation in the very first state differently. The judge was corrected to accept that wording for the named property only, with tests that a different or longer property name is still rejected. The mismatch was a fault in the judge, not in the model or the expectation.

This model is narrow, as said above. "Checked" here means these few rules hold in a model that takes the declared gates and the identities of the parties as given.

### Run 4: `intent/IntentGates.tla` as rewritten, 2026-11-17

Checker: TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802), one worker. Model files (SHA-256): `IntentGates.tla` `5896839e889b178ed042599f8b2a7bf2f790dcc2f897832bd5f6c844b30dd166`, `MC.tla` `54684b83b7db18a142623ec57e894d8caea05181c6958966161d5a4dc064f266`.

All 17 cases matched: 4 searches completed with no violation, 3 behaviours were shown reachable, and each of the 10 planted defects was caught by the property aimed at it.

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_three_criteria` | no violation | no violation, search complete | 22,134,628 / 1,494,450 |
| `design_two_criteria` | no violation | no violation, search complete | 12,170,818 / 969,246 |
| `design_low_floor` | no violation | no violation, search complete | 14,153,698 / 1,018,818 |
| `floor_blocks_weak_grantor` | no violation | no violation, search complete | 15,997,906 / 1,122,660 |
| `reach_delivered` | `NeverDelivered` violated | violated | 237 / 137 |
| `reach_fulfilled` | `NeverFulfilled` violated | violated | 4,617 / 1,255 |
| `reach_delivered_by_amendment` | `NeverDeliveredByAmendment` violated | violated | 297 / 169 |
| `mutant_worker_can_amend` | `OnlyOwnerAmends` violated | violated | 59 / 39 |
| `mutant_worker_keeps_level` | `WorkerIsSelf` violated | violated | 59 / 39 |
| `mutant_below_floor_counts` | `FloorHolds` violated | violated | 55 / 35 |
| `mutant_missing_is_apart` | `DefaultIsLowest` violated | violated | 79 / 59 |
| `mutant_hide_level` | `LevelShown` violated | violated | 55 / 35 |
| `mutant_edit_keeps_confirmation` | `GateProvenance` violated | violated | 51 / 35 |
| `mutant_draft_delivers` | `DeliveredConfirmed` violated | violated | 2 / 2 |
| `mutant_unguarded_delivers` | `DeliveredGuarded` violated | violated | 56 / 36 |
| `mutant_delivered_ignores_unknown` | `DeliveredSound` violated | violated | 6 / 6 |
| `mutant_deferred_as_passed` | `FulfilledSound` violated | violated | 15 / 13 |

This model is narrow, as said above. "Checked" here means these rules hold in a small model that takes a recorded separation level as given; whether a recorded level is true is outside it.

### Run 5: the main design case without a state view, 2026-11-17

Same checker and the same `EvidenceReuse.tla` and `MC.tla` as run 1; `design.cfg` (SHA-256 `5f767efdef33fd97ff843ae08cea81f6bce6d35150856d51faf0a9f76e4ce9b0`) at the main bounds with no state view. It could not complete before because one of the checker's working files exceeded the size allowed to a job; the project now has its own allowance.

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no violation of `TypeOK`, `Sound`, `Provenance`, `Consistent`, `NoPassOverFail` | no violation, search complete, depth 34 | 27,385,032 / 3,575,936 |

C1 to C3 now rest on runs 1 and 5. The state view and its module have been removed from the repository; run 2 is kept as a record.

### Run 6: every model, in CI, 2026-11-17

The first complete run by the project's own workflow, on its own runner: [run 44164593817](https://github.com/sloik/dodona/actions/runs/44164593817), commit `a4862ea`. All cases went to the executor as one job. Checker: TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802), one worker. The model files are identified by hash in [runs/index.json](runs/index.json), and the checker's raw output for every case is under `runs/run-6/`.

**75 of 75 cases matched.** Every earlier run is superseded by this one.

A second job then ran the seed kernel over the model checker's lists of states: **71,744 states of the evidence model and 78,894 of the intent model, with no difference.**

Two earlier attempts at this run stopped partway, at a limit on the space a job may use: first the model checker's leftover working files, then a list of states that was too large. Every case that ran in them matched. Neither is counted.

**`assurance`** (8 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 24,696 / 12,348 |
| `reach_proven` | violation | violation of NeverProven | not reported |
| `reach_shown` | violation | violation of NeverShown | not reported |
| `mutant_average` | violation | violation of WeakestLink | not reported |
| `mutant_ignore_unreported` | violation | violation of WeakestLink | not reported |
| `mutant_unknown_defect_counts` | violation | violation of NonVacuitySound | not reported |
| `mutant_empty_is_shown` | violation | violation of NonVacuitySound | not reported |
| `mutant_always_nothing` | violation | violation of NotUnderstated | not reported |

**`attempts`** (7 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 412 / 182 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `reach_shopped` | violation | violation of NeverShopped | 11 / 11 |
| `mutant_latest_only` | violation | violation of WorstCounts | 11 / 11 |
| `mutant_open_ignored` | violation | violation of WorstCounts | 10 / 10 |
| `mutant_flag_does_not_cap` | violation | violation of ShoppingIsFlagged | 11 / 11 |
| `mutant_flag_missed` | violation | violation of ShoppingIsFlagged | 11 / 11 |

**`decisions`** (4 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 82 / 18 |
| `reach_flagged` | violation | violation of NeverFlagged | 5 / 5 |
| `mutant_identities_without_names` | violation | violation of FlagIsExact | 5 / 5 |
| `mutant_gone_is_not_flagged` | violation | violation of FlagIsExact | 5 / 5 |

**`intent`** (18 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_three_criteria` | no-violation | no-violation | 48,990,988 / 2,964,114 |
| `design_two_criteria` | no-violation | no-violation | 59,977,018 / 3,803,598 |
| `design_low_floor` | no-violation | no-violation | 76,469,914 / 4,032,666 |
| `floor_blocks_weak_grantor` | no-violation | no-violation | 34,565,536 / 2,224,908 |
| `reach_delivered` | violation | violation of NeverDelivered | 285 / 185 |
| `reach_fulfilled` | violation | violation of NeverFulfilled | 12,729 / 2,167 |
| `reach_delivered_by_amendment` | violation | violation of NeverDeliveredByAmendment | 393 / 265 |
| `mutant_worker_can_amend` | violation | violation of OnlyOwnerAmends | 59 / 39 |
| `mutant_worker_keeps_level` | violation | violation of WorkerIsSelf | 59 / 39 |
| `mutant_below_floor_counts` | violation | violation of FloorHolds | 55 / 35 |
| `mutant_missing_is_apart` | violation | violation of DefaultIsLowest | 79 / 59 |
| `mutant_hide_level` | violation | violation of LevelShown | 55 / 35 |
| `mutant_edit_keeps_confirmation` | violation | violation of GateProvenance | 51 / 35 |
| `mutant_draft_delivers` | violation | violation of DeliveredConfirmed | 2 / 2 |
| `mutant_unguarded_delivers` | violation | violation of DeliveredGuarded | 88 / 68 |
| `mutant_delivered_ignores_unknown` | violation | violation of DeliveredSound | 6 / 6 |
| `mutant_deferred_as_passed` | violation | violation of FulfilledSound | 15 / 13 |
| `mutant_declared_counts_in_full` | violation | violation of DeclaredIsCapped | 55 / 35 |

**`kernel`** (14 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 27,385,032 / 3,575,936 |
| `design_three_hashes` | no-violation | no-violation | 1,660,815 / 202,428 |
| `design_flaky` | no-violation | no-violation | 315,212 / 38,704 |
| `reach_pass` | violation | violation of NeverPassed | 68 / 37 |
| `reach_fail` | violation | violation of NeverFailed | 88 / 47 |
| `reach_reuse` | violation | violation of NeverReusedAfterChange | 249 / 130 |
| `reach_conflict` | violation | violation of NeverConflict | 274 / 134 |
| `mutant_key_omits_tool` | violation | violation of Sound | 230 / 120 |
| `mutant_complete_with_current_key` | violation | violation of Sound | 223 / 117 |
| `mutant_complete_with_current_key_consistent` | violation | violation of Consistent | 2,904 / 1,190 |
| `mutant_unavailable_is_pass` | violation | violation of Provenance | 61 / 33 |
| `mutant_pass_outranks_fail` | violation | violation of NoPassOverFail | 274 / 134 |
| `assumption_undeclared_dep` | violation | violation of Sound | 266 / 140 |
| `assumption_flaky_provider` | violation | violation of Sound | 33 / 16 |

**`liveness`** (3 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 452 / 191 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 416 / 191 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 292 / 139 |

**`planner`** (8 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 108,736 / 15,968 |
| `design_file` | no-violation | no-violation | 685,760 / 99,488 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 259 / 99 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 692 / 329 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 258 / 98 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 258 / 98 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 714 / 338 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 38 / 33 |

**`platforms`** (7 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 217 / 81 |
| `design_stand_in_forbidden` | no-violation | no-violation | 217 / 81 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 58 / 34 |
| `mutant_always_stand_in` | violation | violation of StandInIsEarned | 2 / 2 |
| `mutant_stand_in_unverified` | violation | violation of StandInIsEarned | 2 / 2 |
| `mutant_one_platform_reproduces` | violation | violation of ReproSound | 2 / 2 |
| `mutant_disagreement_ignored` | violation | violation of ReproSound | 14 / 14 |

**`tree`** (6 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 341,312 / 28,512 |
| `reach_delivered` | violation | violation of NeverDelivered | 1,710 / 943 |
| `mutant_remove_keeps_confirmation` | violation | violation of ShapeIsConfirmed | 1,642 / 929 |
| `mutant_add_keeps_confirmation` | violation | violation of ShapeIsConfirmed | 498 / 465 |
| `mutant_delivered_ignores_children` | violation | violation of TreeSound | 147 / 147 |
| `mutant_soft_child_is_delivered` | violation | violation of TreeSound | 2,163 / 1,134 |

### Run 7, kernel: the kernel again, on run 6's states

2026-11-18. The seed kernel was extended, so its agreement with the two dump models was measured again on the state lists run 6 wrote out: 71,744 and 78,894 states, no difference. The second kernel agrees on the same states. No model was run for this.

### Run 7: three of the rewritten models

2026-11-18. The planner, platforms and tree models as rewritten after the review, run through the shared queue from a development machine: platforms and tree in job `8d41ae3f84254c84b62384ef67d84fbc`, the planner in job `f1e82dbabf9d42e0940ed943d1e3a3ae` after one of its defect cases was found to compare values of two kinds and was corrected. Both jobs completed. Outputs: [runs/run-7/](runs/run-7/). The other four rewritten models ran in run 8.

**`planner`** (10 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 19,951 / 8,988 |
| `design_file` | no-violation | no-violation | 29,378 / 15,161 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 60 / 40 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 321 / 172 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 61 / 40 |
| `mutant_no_deps` | violation | violation of NoWrongReuse | 59 / 39 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 61 / 41 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 354 / 186 |
| `mutant_test_without_build` | violation | violation of NoWrongReuse | 330 / 178 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 8 / 8 |

**`platforms`** (12 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 2,917 / 729 |
| `design_stand_in_forbidden` | no-violation | no-violation | 2,917 / 729 |
| `design_not_claimed` | no-violation | no-violation | 2,917 / 729 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 15 / 15 |
| `mutant_always_stand_in` | violation | violation of StandInIsEarned | 2 / 2 |
| `mutant_stand_in_unverified` | violation | violation of StandInIsEarned | 2 / 2 |
| `mutant_stand_in_unclaimed` | violation | violation of StandInIsEarned | 15 / 15 |
| `mutant_stand_in_always_passed` | violation | violation of StandInIsEarned | 80 / 60 |
| `mutant_other_overrides_own` | violation | violation of OwnRecordDecides | 20 / 20 |
| `mutant_stand_in_not_reported` | violation | violation of StandInIsReported | 15 / 15 |
| `mutant_one_platform_reproduces` | violation | violation of ReproSound | 2 / 2 |
| `mutant_disagreement_ignored` | violation | violation of ReproSound | 20 / 20 |

**`tree`** (10 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 341,312 / 28,512 |
| `design_floor_two` | no-violation | no-violation | 341,312 / 28,512 |
| `reach_delivered` | violation | violation of NeverDelivered | 1,710 / 943 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 10,531 / 3,482 |
| `mutant_remove_keeps_confirmation` | violation | violation of ShapeIsConfirmed | 1,642 / 929 |
| `mutant_add_keeps_confirmation` | violation | violation of ShapeIsConfirmed | 498 / 465 |
| `mutant_delivered_ignores_children` | violation | violation of TreeSound | 147 / 147 |
| `mutant_soft_child_is_delivered` | violation | violation of TreeSound | 2,163 / 1,134 |
| `mutant_ignores_floor` | violation | violation of TreeGuarded | 51 / 51 |
| `mutant_floor_counts_root_only` | violation | violation of TreeComplete | 10,531 / 3,482 |

### Run 8: every model, through the provider

2026-11-18. [CI run 44201829244](https://github.com/sloik/dodona/actions/runs/44201829244) on commit `216076c`. The first run in which dodona's own provider described the checks: 94 cases of the nine models as one job on the shared queue, which completed; 94 matched. The executor measured the checker it ran, and it is byte for byte the upstream release 1.7.4. The verdicts were written to a ledger by the seed kernel, which then reported the status of this project: `draft` for every intent and `unknown` for the project, because nothing is confirmed and the tools were not pinned when it ran. The four models below had no completed run before this one. Outputs: [runs/run-8/](runs/run-8/).

**`assurance`** (8 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 24,696 / 12,348 |
| `reach_proven` | violation | violation of NeverProven |  |
| `reach_shown` | violation | violation of NeverShown |  |
| `mutant_average` | violation | violation of WeakestLink |  |
| `mutant_ignore_unreported` | violation | violation of WeakestLink |  |
| `mutant_unknown_defect_counts` | violation | violation of NonVacuitySound |  |
| `mutant_empty_is_shown` | violation | violation of NonVacuitySound |  |
| `mutant_always_nothing` | violation | violation of NotUnderstated |  |

**`attempts`** (11 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1,236 / 516 |
| `design_claims_self` | no-violation | no-violation | 1,236 / 516 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `reach_shopped` | violation | violation of NeverShopped | 12 / 12 |
| `reach_retried_across_change` | violation | violation of NeverRetriedAcrossChange | 64 / 47 |
| `mutant_latest_only` | violation | violation of WorstCounts | 12 / 12 |
| `mutant_open_ignored` | violation | violation of WorstCounts | 11 / 11 |
| `mutant_flag_does_not_cap` | violation | violation of ShoppingIsCapped | 12 / 12 |
| `mutant_flag_missed` | violation | violation of ShoppingIsCapped | 12 / 12 |
| `mutant_cap_raises` | violation | violation of ShoppingIsCapped | 12 / 12 |
| `mutant_change_hides_history` | violation | violation of HistoryIsKept | 7 / 7 |

**`decisions`** (6 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 704 / 108 |
| `reach_flagged` | violation | violation of NeverFlagged | 9 / 9 |
| `mutant_identities_without_names` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_gone_is_not_flagged` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_refresh_on_edit` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_first_name_only` | violation | violation of FlagIsExact | 10 / 10 |

**`liveness`** (5 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 606 / 260 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 570 / 260 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 564 / 260 |
| `mutant_no_resubmit_after_error` | temporal-violation | temporal violation | 576 / 260 |
| `mutant_resubmits_unsupported` | temporal-violation | temporal violation | 651 / 260 |

### Run 9: every model, after the repairs of issue 27

2026-11-18. Job `e679b77f658b468f8f87a0e424144f5a` on the shared Oracle queue, sent from commit `6ec2b62` on branch `model-repairs` by `tools/check_models.py --batch --dumps` through the stage-0 host: every case of the nine models and the two state lists, 121 runs in one job, which completed and listed every case sent. 119 cases, every one matched. The executor measured the checker it ran: tla2tools.jar sha256 `936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88`, the upstream release 1.7.4. Every output and exit code is kept and hashed in [runs/index.json](runs/index.json), and the repository checks judge them again. Run from a development machine, not CI; CI repeats every case on each change to main. Outputs: [runs/run-9/](runs/run-9/).

**`kernel`** (14 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 27,385,032 / 3,575,936 |
| `design_three_hashes` | no-violation | no-violation | 1,660,815 / 202,428 |
| `design_flaky` | no-violation | no-violation | 315,212 / 38,704 |
| `reach_pass` | violation | violation of NeverPassed | 68 / 37 |
| `reach_fail` | violation | violation of NeverFailed | 88 / 47 |
| `reach_reuse` | violation | violation of NeverReusedAfterChange | 249 / 130 |
| `reach_conflict` | violation | violation of NeverConflict | 274 / 134 |
| `mutant_key_omits_tool` | violation | violation of Sound | 230 / 120 |
| `mutant_complete_with_current_key` | violation | violation of Sound | 223 / 117 |
| `mutant_complete_with_current_key_consistent` | violation | violation of Consistent | 2,904 / 1,190 |
| `mutant_unavailable_is_pass` | violation | violation of Provenance | 61 / 33 |
| `mutant_pass_outranks_fail` | violation | violation of NoPassOverFail | 274 / 134 |
| `assumption_undeclared_dep` | violation | violation of Sound | 266 / 140 |
| `assumption_flaky_provider` | violation | violation of Sound | 33 / 16 |

**`intent`** (18 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_three_criteria` | no-violation | no-violation | 48,990,988 / 2,964,114 |
| `design_two_criteria` | no-violation | no-violation | 59,977,018 / 3,803,598 |
| `design_low_floor` | no-violation | no-violation | 76,469,914 / 4,032,666 |
| `floor_blocks_weak_grantor` | no-violation | no-violation | 34,565,536 / 2,224,908 |
| `reach_delivered` | violation | violation of NeverDelivered | 285 / 185 |
| `reach_fulfilled` | violation | violation of NeverFulfilled | 12,729 / 2,167 |
| `reach_delivered_by_amendment` | violation | violation of NeverDeliveredByAmendment | 393 / 265 |
| `mutant_worker_can_amend` | violation | violation of OnlyOwnerAmends | 59 / 39 |
| `mutant_worker_keeps_level` | violation | violation of WorkerIsSelf | 59 / 39 |
| `mutant_below_floor_counts` | violation | violation of FloorHolds | 55 / 35 |
| `mutant_missing_is_apart` | violation | violation of DefaultIsLowest | 79 / 59 |
| `mutant_hide_level` | violation | violation of LevelShown | 55 / 35 |
| `mutant_edit_keeps_confirmation` | violation | violation of GateProvenance | 51 / 35 |
| `mutant_draft_delivers` | violation | violation of DeliveredConfirmed | 2 / 2 |
| `mutant_unguarded_delivers` | violation | violation of DeliveredGuarded | 88 / 68 |
| `mutant_delivered_ignores_unknown` | violation | violation of DeliveredSound | 6 / 6 |
| `mutant_deferred_as_passed` | violation | violation of FulfilledSound | 15 / 13 |
| `mutant_declared_counts_in_full` | violation | violation of DeclaredIsCapped | 55 / 35 |

**`assurance`** (11 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 24,696 / 12,348 |
| `reach_proven` | violation | violation of NeverProven |  |
| `reach_shown` | violation | violation of NeverShown |  |
| `mutant_average` | violation | violation of WeakestLink |  |
| `mutant_ignore_unreported` | violation | violation of WeakestLink |  |
| `mutant_unknown_defect_counts` | violation | violation of NonVacuitySound |  |
| `mutant_empty_is_shown` | violation | violation of NonVacuitySound |  |
| `mutant_always_nothing` | violation | violation of WeakestLink |  |
| `mutant_fold_skips_middle` | violation | violation of WeakestLink |  |
| `mutant_observed_above_sampled` | violation | violation of WeakestLink |  |
| `mutant_failed_reported_none_planted` | violation | violation of NonVacuitySound |  |

**`attempts`** (19 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 6,648 / 6,648 |
| `design_claims_self` | no-violation | no-violation | 6,648 / 6,648 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `reach_shopped` | violation | violation of NeverShopped | 12 / 12 |
| `reach_retried_across_change` | violation | violation of NeverRetriedAcrossChange | 72 / 72 |
| `reach_capped_by_limit` | violation | violation of NeverCappedByLimit | 108 / 108 |
| `mutant_latest_only` | violation | violation of WorstCounts | 12 / 12 |
| `mutant_open_ignored` | violation | violation of WorstCounts | 11 / 11 |
| `mutant_close_latest_open` | violation | violation of WorstCounts | 37 / 37 |
| `mutant_filed_at_close` | violation | violation of WorstCounts | 21 / 21 |
| `mutant_flag_does_not_cap` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_flag_missed` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_cap_on_shopping_only` | violation | violation of RetryIsCapped | 108 / 108 |
| `mutant_retried_only_on_same_target` | violation | violation of RetryIsCapped | 43 / 43 |
| `mutant_retried_hidden` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_change_hides_history` | violation | violation of HistoryIsKept | 7 / 7 |
| `mutant_cap_raises` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_cap_line_wide` | violation | violation of RetryIsCapped | 43 / 43 |
| `mutant_limit_off_by_one` | violation | violation of RetryIsCapped | 108 / 108 |

**`decisions`** (8 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 2,312 / 360 |
| `reach_flagged` | violation | violation of NeverFlagged | 9 / 9 |
| `mutant_identities_without_names` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_gone_is_not_flagged` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_refresh_on_edit` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_first_name_only` | violation | violation of FlagIsExact | 10 / 10 |
| `mutant_ungoverned_edit_flags` | violation | violation of FlagIsExact | 11 / 11 |
| `mutant_sticky_flag` | violation | violation of FlagIsExact | 59 / 59 |

**`liveness`** (5 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 606 / 260 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 570 / 260 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 564 / 260 |
| `mutant_no_resubmit_after_error` | temporal-violation | temporal violation | 576 / 260 |
| `mutant_resubmits_unsupported` | temporal-violation | temporal violation | 651 / 260 |

**`planner`** (13 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 82,796 / 38,166 |
| `design_file` | no-violation | no-violation | 98,745 / 48,725 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 86 / 59 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 541 / 297 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 59 |
| `mutant_no_deps` | violation | violation of NoWrongReuse | 85 / 58 |
| `mutant_closure_two_passes` | violation | violation of NoWrongReuse | 88 / 60 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 60 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 587 / 317 |
| `mutant_build_key_omits_compiler` | violation | violation of NoWrongReuse | 97 / 66 |
| `mutant_test_without_build` | violation | violation of NoWrongReuse | 551 / 304 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 10 / 10 |
| `mutant_plan_nothing` | violation | violation of PlanComplete |  |

**`platforms`** (16 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 24,577 / 4,096 |
| `design_stand_in_forbidden` | no-violation | no-violation | 24,577 / 4,096 |
| `design_not_claimed` | no-violation | no-violation | 24,577 / 4,096 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 15 / 15 |
| `reach_self_conflict` | violation | violation of NeverSelfConflict | 19 / 19 |
| `mutant_always_stand_in` | violation | violation of StatusMatches | 2 / 2 |
| `mutant_stand_in_unverified` | violation | violation of StatusMatches | 2 / 2 |
| `mutant_stand_in_unclaimed` | violation | violation of StatusMatches | 15 / 15 |
| `mutant_verified_globally` | violation | violation of StatusMatches | 146 / 80 |
| `mutant_stand_in_always_passed` | violation | violation of StatusMatches | 87 / 66 |
| `mutant_other_overrides_own` | violation | violation of StatusMatches | 21 / 21 |
| `mutant_self_disagreement_ignored` | violation | violation of StatusMatches | 19 / 19 |
| `mutant_latest_only_filed` | violation | violation of StatusMatches | 19 / 19 |
| `mutant_stand_in_not_reported` | violation | violation of StandInIsReported | 15 / 15 |
| `mutant_one_platform_reproduces` | violation | violation of ReproMatches | 2 / 2 |
| `mutant_disagreement_ignored` | violation | violation of ReproMatches | 19 / 19 |

**`tree`** (15 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1,293,440 / 111,456 |
| `design_floor_two` | no-violation | no-violation | 1,293,440 / 111,456 |
| `reach_delivered` | violation | violation of NeverDelivered | 4,267 / 1,679 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 17,853 / 4,830 |
| `mutant_remove_keeps_confirmation` | violation | violation of ConfirmationMatches | 2,718 / 1,266 |
| `mutant_add_keeps_confirmation` | violation | violation of ConfirmationMatches | 556 / 408 |
| `mutant_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 554 / 406 |
| `mutant_unconfirmed_delivered` | violation | violation of DeliveryMatches | 81 / 81 |
| `mutant_delivered_ignores_child` | violation | violation of DeliveryMatches | 401 / 325 |
| `mutant_soft_child_is_delivered` | violation | violation of DeliveryMatches | 3,483 / 1,470 |
| `mutant_ignores_floor` | violation | violation of DeliveryMatches | 185 / 177 |
| `mutant_floor_applied_to_each_child` | violation | violation of DeliveryMatches | 17,853 / 4,830 |
| `mutant_floor_counts_root_only` | violation | violation of DeliveryMatches | 17,853 / 4,830 |
| `mutant_count_kept_on_remove` | violation | violation of DeliveryMatches | 4,347 / 1,794 |
| `mutant_count_misses_child_edit` | violation | violation of DeliveryMatches | 24,887 / 7,017 |

**Every state, both kernels.** The same day, on a development machine, `tools/check_states.py` compared both kernels as merged for issue 27, and again on 2026-11-19 as merged on branch kernel-host after they began to host providers (decision 0033), with the model on every state the two dump models of this job wrote out: 71,744 of the evidence model and 78,894 of the intent model, no differences for either kernel. The record, `run-9-kernel-on-every-state` in [runs/index.json](runs/index.json), hashes the comparisons' output and every source file of both kernels, so it stops counting when either kernel changes. Outputs: [runs/run-9/every-state/](runs/run-9/every-state/).

### Run 10: the repaired liveness model

2026-11-18. Job `acb93c9df63b43d7b29da7f4908c8d4e` on the shared Oracle queue, sent from branch `model-repairs` by `tools/check_models.py --batch --only liveness`: 7 cases in one job, which completed and listed every case sent; every one matched. The checker was measured as tla2tools 1.7.4. It replaces run 9 for this model, which ran before liveness gained `AnswerIsRight`. Outputs: [runs/run-10/](runs/run-10/).

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1,026 / 430 |
| `reach_unsupported` | violation | violation of NeverUnsupported | 17 / 15 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 954 / 430 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 942 / 430 |
| `mutant_no_resubmit_after_error` | temporal-violation | temporal violation | 966 / 430 |
| `mutant_resubmits_unsupported` | temporal-violation | temporal violation | 1,071 / 430 |
| `mutant_gives_up_on_error` | violation | violation of AnswerIsRight | 32 / 28 |

### Run 11: both kernels on the retained model states

On 2026-11-21, both kernels at `9967ca9` agreed with the model on all 71,744 evidence states and all 78,894 intent states. The four comparisons used the retained state lists from completed model runs. Their model sources, settings and comparison tool matched the artifact's original inputs. Run 11 records the original model outputs, both kernel source identities and the new comparison results. [Comparison job](https://github.com/sloik/dodona/actions/runs/44899354441/job/136831864935) · [Recorded outputs](runs/run-11/every-state/).

### Run 12 — both kernels after preserving literal status names

On 2026-11-21, both kernels at `b0c0bbf` agreed with the model on all 71,744 evidence states and all 78,894 intent states per kernel. The hosted reviewer job compared the updated JavaScript status rules and both kernels against the same retained outputs used for Run 11. The models, settings and comparison tool matched the original completed shared-queue run. [Comparison job](https://github.com/sloik/dodona/actions/runs/44904165465/job/136846114856) · [Recorded outputs](runs/run-12/every-state/).

### Run 13 — both kernels after restoring a status mutation

On 2026-11-21, both kernels at `a5c9068` agreed with the model on all 71,744 evidence states and all 78,894 intent states per kernel. The comparison reused the completed state lists from Run 11. Its 107 input digests match the draft with the repaired mutation and anchor check. [Comparison job](https://github.com/sloik/dodona/actions/runs/44920837364/job/136896303543) · [Recorded outputs](runs/run-13/every-state/).

### Not a run: the first attempt at the rewritten models

A job with every case of the seven rewritten models was stopped by the queue part of the way, when the planner model outgrew the space a job is allowed. Thirty cases of four models had finished by then and each showed what it was expected to. They are not recorded as a run and no claim rests on them: a job that did not complete proves nothing here, whatever it left behind. The planner model has since been bounded by depth.

### Run 14 — both kernels with named conformance results

On 2026-11-21, both kernels at `f34dd36` agreed with the model on all 71,744 evidence states and all 78,894 intent states per kernel. The comparison reused the completed state lists from Run 11. Its 108 input digests match the draft with typed conformance results. [Comparison job](https://github.com/sloik/dodona/actions/runs/44921672613/job/136898858728) · [Recorded outputs](runs/run-14/every-state/).

### Run 15 — both kernels after revising the planted conformance fixtures

On 2026-11-22, both kernels at `fac60b1` agreed on all 71,744 retained evidence states and 78,894 retained intent states per kernel. The comparison checked the SHA-256 of the original completed model artifact, both retained dumps and the input files. This comparison is self and generated no model states. [Completed source run](https://github.com/sloik/dodona/actions/runs/44626497885) · [Recorded comparison](runs/run-15/every-state/).

### Run 16 — both kernels after adding exact validation witnesses

On 2026-11-22, both kernels at `09e94ff` agreed on all 71,744 retained evidence states and 78,894 retained intent states per kernel. The comparison checked the archived model artifact and both retained dumps against their recorded SHA-256 digests. The model inputs and comparison tool match the producer commit. This comparison is self and generated no model states. [Completed source run](https://github.com/sloik/dodona/actions/runs/44626497885) · [Recorded comparison](runs/run-16/every-state/).

### Run 17 — native run candidates on retained states

On 2026-11-26, both staged native run kernels agreed on each of the 71,744 evidence states and 78,894 intent states. The retained dumps from the completed model job match the original Run 16 dump hashes byte for byte. The source workflow's subsequent transcript validation failed. This self comparison produced no new model states. [Source workflow](https://github.com/sloik/dodona/actions/runs/45069190821) · [Comparison record](runs/run-17/every-state/).

The same staged kernels each matched all 103 local project-run cases, without skips. Removing reuse of a current passing result from each kernel separately gave 44 named mismatches and zero unfinished cases per plant. These included `a current result is reused` and `everything current sends nothing`. The 70 JavaScript run-module tests passed. These are self checks. The production model workflow still uses the stage-0 host.

The hosted Rust shard at `3e15459` caught 33 of 34 assigned defects. The numeric manifest version plant was stale after transcript recording inserted a line into its source anchor. The expanded repository anchor check reproduced that failure. After refreshing the plant, an isolated self shard caught one of one with no unfinished defects. Both replays named `status-judge: a manifest whose version is a number`. The repaired head still needs the full hosted gate. [Original shard](https://github.com/sloik/dodona/actions/runs/45814973890/job/139895949254).

### Run 18 — status validation on a retained ledger

On 2026-11-26, after the JavaScript status validation change, both kernels again agreed on all 71,744 evidence states and 78,894 intent states. The dumps from the successful source workflow match the Run 17 dump hashes. This self comparison used the retained dumps. [Source workflow](https://github.com/sloik/dodona/actions/runs/45819303936) · [Comparison record](runs/run-18/every-state/).

The JavaScript status command timed out at 90 seconds on a 425-entry ledger before the change. After the change it finished in 14.58 seconds on the same machine and produced the same JSON report as Rust for all 121 obligations. A focused unit test caught the extra preimage reads on the original code. After the change, all 150 scenario, 253 project-status and 103 project-run cases matched. These were local self checks.

The isolated wrong-key plant was caught on both judge replays. The named scenarios were `status/a_preimage_that_cannot_be_keyed_is_rejected` and `status/evidence_counts_only_for_the_inputs_it_states`. The shard finished with one catch and zero unfinished defects.

In a self replay, both native run commands submitted 121 cases to a stand-in for the site's queue. The stand-in matched the command, working directory and input hashes for each case to the successful workflow's raw model artifact. Each kernel filed all 121 verdicts as passing and then reused all 121 without submitting another batch or changing the ledger. With the stand-in unavailable, each reported 121 unavailable runs, left all 121 current obligations unknown and preserved the ledger bytes. The schema judge accepted all 1,512 messages in the six transcripts. [Archived model outputs](https://github.com/sloik/dodona/actions/runs/45819303936/artifacts/15122115095).

### Run 19 — optional batch wait floor

On 2026-11-26 both kernels agreed on all 71,744 evidence states and 78,894 intent states after the batch wait change. This self comparison used the same retained dumps as Run 18. [Comparison record](runs/run-19/every-state/).

The prior successful collection took 39 minutes and 24 seconds. The previous native wait for a batch with a 30-minute maximum individual limit was 31 minutes. The JavaScript control reproduced that shorter wait. Removing the new floor from the Rust scheduler reproduced it in the Rust control. The repository check also failed on the old reference. The revised implementations apply a longer floor and preserve the original wait when the floor is shorter. The controls keep the day limit when a run states no limit. [Prior collection](https://github.com/sloik/dodona/actions/runs/45819303936/job/139916265665).

The Python reference and both kernels matched all 108 project-run cases, with zero skips and zero unfinished. The original implementations accepted five invalid floor requests. All three revised commands refused them before sending a provider request or starting an executor.

### Run 20 — Evidence reuse and intent delivery, every state

On 2026-11-27, both kernels agreed on all 71,744 evidence states and 78,894 intent states after the duplicate JavaScript object predicate was removed. This self comparison used the retained dumps from the successful hosted native workflow. The receipt records the dump and source identities. [Comparison record](runs/run-20/every-state/) · [Hosted source run](https://github.com/sloik/dodona/actions/runs/45872164786).

### Run 21 — Evidence reuse and intent delivery, every state

On 2026-11-27, both kernels agreed on all 71,744 evidence states and 78,894 intent states after the Rust lint fixes. This self comparison used the same Oracle dumps as Run 20, as kept by the subsequent successful workflow. [Comparison record](runs/run-21/every-state/) · [Hosted source run](https://github.com/sloik/dodona/actions/runs/45922081260).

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

### Run 22 — a hard gate held by a grandchild

On 2026-11-27, the four cases of the fixed root, child and grandchild model completed with TLC 1.7.4 and one worker. Each node had one hard or soft criterion, the floor was two, and the search allowed at most three gate edits or confirmations. The design completed at native exit 0 after examining 2,808 distinct states at depth 7. The direct-child count plant violated `DeliveryMatches`. The plant that kept confirmation after editing a grandchild violated `ConfirmationMatches`. Both completed at native exit 12. The reachability case reached a `NeverDeliveredSoftMiddle` violation at native exit 12, showing that the soft middle intent can be delivered when the grandchild supplies its hard gate. These are self results. The bounds hold the parent relations fixed. [Recorded outputs](runs/run-22/tree-depth/).

### Run 23 — retained states after adding parent links

Both kernels agreed on all 71,744 evidence states and 78,894 intent states after the tree scenario changes. This self comparison used the same retained dumps as Run 21. [Comparison record](runs/run-23/every-state/).

### Run 24 — planner artifact observations at eight steps

On 2026-11-27, all 26 planner cases matched with TLC 1.7.4 and one worker. The 12 design searches completed with zero queued states at depth nine, counting the initial state. They cover both dependency shapes and all initial-action partitions for both granularities. Earlier combined searches stopped when their workspace ran out of disk.

The wrong-key mutation ran a test on artifact 1 after a build with the current compiler had produced artifact 2. It violated `TestUsesCurrentArtifact` at native exit 12. The unmutated competing-artifact case used artifact 2 in the corresponding four-step trace. A separate trace reached eight actions. The plan-nothing plant violated `PlanComplete` in its initial state at native exit 12, as graded by the project's existing classifier. These are self results. [Saved outputs](runs/run-24/planner/).

### Run 25 — retained states after applying native tree verdicts

Both kernels agreed on all 71,744 evidence states and 78,894 intent states after changing the native project verdict. The comparisons reused the retained dumps with their Run 23 hashes and used newly built source. They were self checks. The bounded state sets contain evidence and standalone intent states. The project and kernel conformance fixtures exercise the new tree verdicts. [Comparison record](runs/run-25/every-state/).

### Run 46 — retained states after validating directory outputs

Both kernels agreed on all 71,744 evidence states and 78,894 intent states after adding directory output validation. These self comparisons replayed the retained model dumps. The native project run cases separately judge directory outputs, including a changed retained file which a planted bypass sent to the provider. [Comparison record](runs/run-46/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 48 — retained states after output overlap and provider framing changes

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in self comparisons of the retained model dumps. The project conformance cases separately check canonical caseless directory overlap and the host conformance cases check the complete provider frame near and above its byte limit. [Comparison record](runs/run-48/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 49 — retained states after switching directory measurements to held roots

Both kernels agreed on 71,744 evidence states and 78,894 intent states from the retained model dumps in four self comparisons. The bounded states concern evidence and intents. The directory output and frame cases are judged separately in project conformance. [Comparison record](runs/run-49/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 50 — retained states after correlating the directory reader replies

Both kernels agreed on 71,744 evidence states and 78,894 intent states from the retained model dumps in four self comparisons. The stale reply, link handling and exact provider frame sizes are checked separately by the conformance kit. [Comparison record](runs/run-50/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 51 — retained states after making Rust output-list handling safe

Both kernels agreed on 71,744 evidence states and 78,894 intent states from the retained model dumps in four self comparisons. The host conformance judge separately checks the malformed output list. [Comparison record](runs/run-51/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 52 — retained states after making JavaScript output-list handling safe

Both kernels agreed on 71,744 evidence states and 78,894 intent states from the retained model dumps in four self comparisons. The host conformance judge separately checks the malformed output list and provider shutdown. [Comparison record](runs/run-52/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 53 — retained states after preserving accepted executor receipts

Both kernels agreed on 71,744 evidence states and 78,894 intent states from the retained model dumps in four self comparisons. The executor receipt and captured output rules are judged separately by host and project conformance. [Comparison record](runs/run-53/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 54 — retained states after streaming capture verification

Both kernels agreed on 71,744 evidence states and 78,894 intent states from the retained model dumps in four self comparisons. The host checks separately cover captures over 64 MiB and malformed capture references. [Comparison record](runs/run-54/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 71 — retained states after adding bounded native retries

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native run judge separately checks the retry budget. [Comparison record](runs/run-71/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 72 — retained states after revalidating retry inputs

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native run judge separately checks that an edited input stops a retry under its old key. [Comparison record](runs/run-72/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 73 — retained states after reading unsupported reasons

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native status judge separately checks the keyed scheduling reason. [Comparison record](runs/run-73/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 74 — retained states after writing unsupported reasons

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native run judge separately checks the scheduling record and its readback. [Comparison record](runs/run-74/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 75 — retained states after skipping known unsupported keys

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native run judge separately checks reuse of a scheduling record across invocations and renewed dispatch on an input edit. [Comparison record](runs/run-75/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 76 — retained states after journalling submission preparations

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The crash probes separately test whether the ledger contains the exact preparation when the executor receives a batch. [Comparison record](runs/run-76/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 77 — retained states after adding the JavaScript resumable executor

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native JavaScript restart probe separately exercises the executor transport. [Comparison record](runs/run-77/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 78 — retained states after adding the Rust resumable executor

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native restart probe separately exercises the executor transport and rejects the lost-run plant in both kernels. [Comparison record](runs/run-78/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 80 — retained states after fixing retry freshness

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native run judge separately checks that an excluded input stays out when restored and that an earlier retry cannot make a later start use stale input. [Comparison record](runs/run-80/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 81 — retained states after combining durable submissions with retry freshness

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. [Comparison record](runs/run-81/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 83 — retained states after enforcing the finished executor reply schema

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. [Comparison record](runs/run-83/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 85 — retained states after validating finished reports in the resumable transport

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. [Comparison record](runs/run-85/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 86 — retained states after binding resumable sessions to their durable store

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. [Comparison record](runs/run-86/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 87 — retained states after integrating the recoverable ledger writer

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. [Comparison record](runs/run-87/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Checker-host continuation replay

On 2026-12-01, the checker fixture sent a verdict under the preceding continuation's request ID after two completed runs. The native hosts refused it with `wrong-id`. Their planted variants accepted it and the judge rejected both replays per kernel. The matched positive control sent the verdict under the current request ID. The judge compared both executor requests and returned reports for the replay and its control. [Checker-host cases](../conformance/provider/check-cases.json).

### Native restart between two checker runs

On 2026-12-01, both native kernels matched all three restart cases locally. In the two-round case the first invocation left two accepted submissions and no verdict. A fresh kernel polled both original handles, passed the reports to a restarted provider in order and appended one evidence entry binding the original run keys, report identities and captured output identities. A third invocation sent no executor work and left the ledger bytes unchanged. Both planted kernels resubmitted the second run and failed the new case on both replays. The case uses a persistent fixture and a provider that reconstructs its run description. [Restart probe](../conformance/project/probe_native_executor_resume.py).

### Source-bound mutation receipts

On 2026-12-01, a local replay reconciled the 16 retained shards from revision `1f9a80b`. The replay added source lines from that archived run's recorded revision. The new form returned 282 named Rust catches and 326 named JavaScript catches, with distinct SHA-256 identities for the exact manifest and each replayed shard. An omitted source line was refused for each language. An isolated Node test of the receipts earned sampled credit for intent 0005 criterion 3 in both kernels. A changed source invalidated the old credit, and both a wrong source and altered shard bytes failed on recheck. The consumer ran in a local replay project. [Original run](https://github.com/sloik/dodona/actions/runs/46619997109).

### Run 88 — retained states after adding the final conformance evidence checks

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. [Comparison record](runs/run-88/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 89 — retained states after adding the intent headline fields

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Two independent conformance scenarios judge exception order and the verified-independence flag. [Comparison record](runs/run-89/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 90 — retained states after preserving unresolved amendment doubts

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Two project scenarios separately judge whether an unresolved authored amendment blocks an apparent project pass before and after the ledger reread. [Comparison record](runs/run-90/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 26 — complete samples for varying checks

On 2026-11-27, all seven configurations matched with TLC2 2.19 (rev `5a47802`, from `tla2tools` 1.7.4) and one worker. The design completed at native exit 0 with 5,905 distinct states at depth six and zero states left on the queue. Reporting early, counting replays and counting unavailable replies each violated `ReportCoverage` at native exit 12. Bypassing the threshold violated `ReportMatches` at native exit 12. The two reachability cases reached a complete passing sample and a complete failing sample at native exit 12. These are self results for one fixed declaration. The original draft stopped at native exit 76 because the pending report was a string and a produced report was a record. The recorded run uses a single report shape. [Saved outputs](runs/run-26/varying-samples/).

### Run 27 — collisions before work

On 2026-11-27, all six configurations matched with TLC2 2.19 (rev `5a47802`, from `tla2tools` 1.7.4) and one worker. The design completed at native exit 0 with 7,110 distinct states at depth eleven and zero states left on the queue. Comparing only literal paths and counting aliases of one intent twice each violated `ReportExact` at native exit 12. Starting work before the report violated `CollisionShownBeforeWork` at native exit 12. Separate reachability cases exercised different references to the same definition and the start of work on disjoint declarations. These self results use a fixed complete definition index. [Saved outputs](runs/run-27/touch-collisions/).

### Run 91 — retained states after recording the owner amendment delta

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The project fixture separately exercises a retained owner grant after its provider omits the delta. [Comparison record](runs/run-91/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 92 — retained states after reconciling retained ticket closures

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The open and close scenario separately checks one pending delta per exact ticket and amendment pair. The Stage-0 project run preserves a newly visible unresolved grant after its final ledger read. [Comparison record](runs/run-92/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 93 — retained states after exact baseline reconfirmation

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The reconfirmation scenarios distinguish complete historical acts from unbound or malformed owner records. [Comparison record](runs/run-93/every-state/) · [Retained model workflow](https://github.com/sloik/dodona/actions/runs/45930407855).

### Run 103 — retained states with native sample and collision witnesses

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The conformance scenarios for C26 and C27 separately judge sampling and collision behavior for bounded inputs. [Comparison record](runs/run-103/every-state/).

### Run 108 — retained states with exact owner grants and restored model witnesses

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The tested tree combines the restored native model witnesses with the exact owner grant and reconfirmation rules. [Comparison record](runs/run-108/every-state/).

### Run 122 — retained states with an explicit refusal for a missing final report

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The native status mutation separately checked that empty ledgers still require a report. [Comparison record](runs/run-122/every-state/).

### Run 123 — retained states with live collision reports and the final report guard

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The candidate combines live binding-scoped collision reports with the exact owner-grant and final-report rules. [Comparison record](runs/run-123/every-state/).

### Run 124 — retained states with live varying declarations

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The scenario and native project cases separately judge the declared counts and keep an unsampled criterion open. [Comparison record](runs/run-124/every-state/).

### Run 125 — retained states with exact sample assignments and results

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The scenario and native project cases separately judge assignment scope, replayed receipts and completed sample agreement. [Comparison record](runs/run-125/every-state/).

### Run 126 — retained states with durable sample dispatch

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Native run fixtures inspect recorded assignments before dispatch and distinguish successive slots from retries. [Comparison record](runs/run-126/every-state/).

### Run 127 — retained states with exact sample policy floors

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Scenario and native fixtures distinguish the exact count and agreement boundaries and refuse below-policy plans. [Comparison record](runs/run-127/every-state/).

### Run 128 — retained states with confirmed deferred schedules

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Scenario and native fixtures distinguish edited schedules and leave a dated observation open through ordinary passing evidence. [Comparison record](runs/run-128/every-state/).

### Run 129 — retained states with owner delivery deadlines

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Scenario and native project cases judge the first current delivery, caller clock, policy maximum and deadline equality. [Comparison record](runs/run-129/every-state/).

### Run 130 — retained states with guarded owner delivery recording

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Ledger and terminal cases separately exercise the current confirmation, a stale reviewed head and duplicate delivery. [Comparison record](runs/run-130/every-state/).

### Run 131 — retained states with scoped dated observations

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Scenario and native fixtures distinguish the selected delivery, the observation window and the applicable authority and source floors. [Comparison record](runs/run-131/every-state/).

### Run 132 — retained states with amended observation schedules

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Scenario, native project and terminal cases judge effective schedule changes and require a fresh observation. [Comparison record](runs/run-132/every-state/).

### Run 133 — retained states with per-criterion assurance

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The scenario and native readout expose each effective criterion level and preserve the asserted grade of a declared observation. [Comparison record](runs/run-133/every-state/).

### Run 134 — retained states with native policy comparison

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Native status and run distinguish matches, drift and unavailable references and keep the comparison after a ledger reread. [Comparison record](runs/run-134/every-state/).

### Run 135 — retained states with exact authored policy identity

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. Native comparison shows authored-policy changes even when the fields currently applied remain equal. [Comparison record](runs/run-135/every-state/).

### Run 136 — comparison with a protected reference policy

TLC 1.7.4 used one worker in all nine configurations. The design finished with 960 distinct states, depth four and zero states left on the queue. Five planted defects reached `ComparisonExact`. Three reachability controls reached their named invariants for an equal policy, an unavailable reference and a pass with visible drift. Each control completed with native exit 12. These are self results. [Saved outputs](runs/run-136/reference-policy/).

### Run 137 — configured executor and reported identity

The bounded design, including the present-tool invariant, completed with 496 distinct states, 960 states generated and maximum depth 8. Eight planted configurations produced their expected invariant counterexamples. Eight reach controls completed with their expected witnesses. The matching retained-handle trace passed through a rejected report, then accepted a matching report on the same handle. The present and absent tool digest traces exercise distinct conditions. See the [cases](executor-boundary/expected.json) and [recorded outputs](runs/run-137/executor-boundary/).

- `ExecutorBoundary.tla` SHA-256 `a0cba30bffcc99d59be373d29f0ed52724d3ac8029f8cebb2d18f7cd2774570a`.
- `ExecutorToolReach.tla` SHA-256 `0186d2157edca0a11c6a531b873925d4e582f33eb8c3a1fcb75ca40ba94dbf07`.

The local native fixture run on 6 December 2026 accepted both unchanged kernels. Each kernel's misrouting and fallback plants were rejected twice on their named run fixture, which recorded a batch on the alternate executor each time. This is a self check.

### Run 138 — durable executor recovery after one restart

All 25 configurations matched. The existing 17 executor-boundary cases returned the expected outcomes again. The restart design completed at native exit 0 with 36 states generated, 28 distinct states and maximum depth nine. No states remained on the queue.

Three kernel defect configurations and one executor assumption control returned native exit 12 at their named invariants. The executor control has the same key and handle after restart and records two physical starts. The three reachability configurations each returned native exit 12 at their completion witness. The settled handle is the original handle in all three traces.

This self check used TLC 1.7.4 with one worker. It checks the bounded model. [Cases](executor-boundary/expected.json) · [Recorded outputs](runs/run-138/executor-boundary/).

### Run 139 — retained states with the final project status report

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using retained dumps. The JavaScript project reader renders its final report after applying every ledger entry. Scenario comparisons still judge each step. [Comparison record](runs/run-139/every-state/).

### Run 140 — retained states with scoped criteria

Both kernels agreed on all 71,744 evidence states and 78,894 intent states in four self comparisons using the same retained dumps as run 139. The project reader now credits only the judged project's scope for a scoped criterion, and a scoped baseline binds the configuration and scopes ([decision 0048](../decisions/0048-confirmations-bind-to-the-project-that-resolves-checks.md)). The dump models have no scoped criteria, so this shows the change leaves every modelled state as it was. [Comparison record](runs/run-140/every-state/).

### Run 141 — the kernel and intent models with planted defects of C5 and C28

2026-12-12. Two jobs on the shared Oracle queue, sent from the owner's development machine by `tools/check_models.py --batch --only <model>` through the stage-0 host; each completed and listed every case sent, and every case matched. The new `unreach_` cases are planted defects of the reachability cases `reach_reuse` (C5) and `reach_delivered_by_amendment` (C28): variants in which the behaviour cannot happen, so each must search its whole bounded space with no violation. `reach_reuse` and its defect use the model's small instance. Three earlier jobs ended `resource_exhausted` (workspace output limit) and are not evidence: `101d76408a4a4dabbfe10365284fe8c5` (both models), `fd66e8b1d8e847799689c88c2aaa66ce` (kernel), `d3f5041cd5404deab926ba94cc7a386c` (the C5 defect on the main instance). Run from a development machine, not CI. Outputs: [runs/run-141/](runs/run-141/).

**`kernel`** (15 cases; job `50e55272d836430a88ce7bc199a3754a`, commit `525b800c`)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 27,385,032 / 3,575,936 |
| `design_three_hashes` | no-violation | no-violation | 1,660,815 / 202,428 |
| `design_flaky` | no-violation | no-violation | 315,212 / 38,704 |
| `reach_pass` | violation | violation of NeverPassed | 68 / 37 |
| `reach_fail` | violation | violation of NeverFailed | 88 / 47 |
| `reach_reuse` | violation | violation of NeverReusedAfterChange | 158 / 66 |
| `reach_conflict` | violation | violation of NeverConflict | 274 / 134 |
| `mutant_key_omits_tool` | violation | violation of Sound | 230 / 120 |
| `mutant_complete_with_current_key` | violation | violation of Sound | 223 / 117 |
| `mutant_complete_with_current_key_consistent` | violation | violation of Consistent | 2,904 / 1,190 |
| `mutant_unavailable_is_pass` | violation | violation of Provenance | 61 / 33 |
| `mutant_pass_outranks_fail` | violation | violation of NoPassOverFail | 274 / 134 |
| `assumption_undeclared_dep` | violation | violation of Sound | 266 / 140 |
| `assumption_flaky_provider` | violation | violation of Sound | 33 / 16 |
| `unreach_reuse_rerun_after_change` | no-violation | no-violation | 30,296 / 4,240 |

**`intent`** (19 cases; job `77ec558389b442c2ab96c9fb2283a017`, commit `418d1865`)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_three_criteria` | no-violation | no-violation | 48,990,988 / 2,964,114 |
| `design_two_criteria` | no-violation | no-violation | 59,977,018 / 3,803,598 |
| `design_low_floor` | no-violation | no-violation | 76,469,914 / 4,032,666 |
| `floor_blocks_weak_grantor` | no-violation | no-violation | 34,565,536 / 2,224,908 |
| `reach_delivered` | violation | violation of NeverDelivered | 285 / 185 |
| `reach_fulfilled` | violation | violation of NeverFulfilled | 12,729 / 2,167 |
| `reach_delivered_by_amendment` | violation | violation of NeverDeliveredByAmendment | 393 / 265 |
| `mutant_worker_can_amend` | violation | violation of OnlyOwnerAmends | 59 / 39 |
| `mutant_worker_keeps_level` | violation | violation of WorkerIsSelf | 59 / 39 |
| `mutant_below_floor_counts` | violation | violation of FloorHolds | 55 / 35 |
| `mutant_missing_is_apart` | violation | violation of DefaultIsLowest | 79 / 59 |
| `mutant_hide_level` | violation | violation of LevelShown | 55 / 35 |
| `mutant_edit_keeps_confirmation` | violation | violation of GateProvenance | 51 / 35 |
| `mutant_draft_delivers` | violation | violation of DeliveredConfirmed | 2 / 2 |
| `mutant_unguarded_delivers` | violation | violation of DeliveredGuarded | 88 / 68 |
| `mutant_delivered_ignores_unknown` | violation | violation of DeliveredSound | 6 / 6 |
| `mutant_deferred_as_passed` | violation | violation of FulfilledSound | 15 / 13 |
| `mutant_declared_counts_in_full` | violation | violation of DeclaredIsCapped | 55 / 35 |
| `unreach_delivered_by_amendment_never_applies` | no-violation | no-violation | 48,518,596 / 2,959,740 |

### Run 142 — every retained state, with the planted defects of C37

2026-12-13. `tools/check_states.py` at `main` `33c556de` (after #262), run on a development machine by Argo (`self`). The states come from the `dodona-kept` artifact of Model checks run 49077509117 (main at `2074b8a6`), the model checker's own dumps: the same 71,744 evidence and 78,894 intent states as runs 139 and 140, with the same digests. The dump models and their settings are unchanged between those commits. Only the kernels ran here, built from the recorded sources.

Both unchanged kernels agreed with the model on every state of both models. Then each defect listed for a model was planted, one at a time, in a fresh copy of its kernel. The unchanged copy was required to agree first, and the defective copy had to disagree on at least one state. All ten did:
- **evidence:** first kernel 15,104 states; second kernel 34,064;
- **intent, in both kernels alike:** 11,349 (draft is delivered), 404 (deferred gate ignored), 34,020 (floor ignored) and 4,860 (a declared claim counted in full).

Like run 140, this binds every kernel source file by its hash, so any later change to a kernel takes C37's support away until the comparison is run again (issue 235's open question). [Comparison record](runs/run-142/every-state/).

### Run 143 — every retained state again, after the session probe gained its binding

2026-12-14. The same comparison as run 142, the same retained dumps (Model checks run 49077509117), rerun by Argo (`self`) on a development machine after #275 changed the session probe in both kernels. Both unchanged kernels agreed with the model on every state of both models, and each of the ten listed defects was caught by the same number of states as in run 142. The kernel source hashes record the kernels with #275's change. [Comparison record](runs/run-143/every-state/).

### Run 144 — every retained state again, after a planted defect was renamed

2026-12-14. The same comparison as runs 142 and 143, the same retained dumps (Model checks run 49077509117), rerun by Muse (`self`) after one defect in `kernel2/defects.json` was renamed to what it plants (#256), which changed a file run 143 binds by hash. No kernel source changed. Both unchanged kernels agreed with the model on every state of both models (71,744 evidence and 78,894 intent states), and each of the ten listed defects was caught by the same number of states as in runs 142 and 143. The first kernel was built with the CI-pinned Rust 1.100.0. [Comparison record](runs/run-144/every-state/).

### Run 145 — every retained state again, after the match-check floor gained its cap

2026-12-15 (rerun on the final merged sources). The same comparison as runs 142 and 143, the same retained dumps (Model checks run 49077509117, member digests verified against run 144's provenance), rerun by Muse (`self`) after decision 0055 rule 3 capped a criterion at `asserted` while any pairing is below the `match-check` floor, changing `kernel/src/status.rs`, `kernel2/status.js` and both defect manifests, which run 143 binds by hash. Both unchanged kernels agreed with the model on every state of both models (71,744 evidence and 78,894 intent states), and each of the ten listed defects was caught by the same number of states as in runs 142 and 143. The first kernel was built with the CI-pinned Rust 1.100.0. [Comparison record](runs/run-145/every-state/).

### Run 146 — every retained state again, after slice 1 of decision 0055

2026-12-15. The same comparison as runs 142 to 145, on the same retained dumps (Model checks run 49077509117; their digests match the source hashes those runs record), rerun by Argo (`self`) on a development machine after slice 1 of decision 0055 split the criteria doubt, changing `kernel/src/project_status.rs`, `kernel2/project-status.js` and both kernels' `defects.json`. Those four are the only inputs whose hashes differ from run 145. Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 145: 15,104, 34,064, 11,349, 404, 34,020 and 4,860 for the first kernel, and 11,349, 404, 34,020 and 4,860 for the second. This slice's run was first recorded as run 145 on its own branch, before #287 took that number; under the queue agreed on #165, the number belongs to the recording, so it is 146. The record is in [`runs/run-146`](runs/run-146/every-state/complete.txt).

### Run 147 — every retained state again, after slice 4 of decision 0055

2026-12-15. The same comparison as runs 142 to 146, on the same retained dumps (Model checks run 49077509117; member digests verified against run 146's provenance), rerun by Muse (`self`) after slice 4 of decision 0055 added the non-vacuity minimum (rule 4) in both kernels and one planted defect to each kernel's `defects.json`. Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 146: 15,104, 34,064, 11,349, 404, 34,020 and 4,860 for the first kernel, and 11,349, 404, 34,020 and 4,860 for the second. The first kernel was built with the CI-pinned Rust 1.100.0. The record is in [`runs/run-147`](runs/run-147/every-state/complete.txt).

### Run 148 — planted defects of 34 reachability properties in twelve models

2026-12-15. Twelve jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --only <model>` through the stage-0 host; each completed and listed every case sent, and every case matched: 186 cases, 33 of them new. The new `unreach_` cases are planted defects of reachability cases that had none, as decision 0055's non-vacuity rule requires: variants in which the behaviour a `reach_` case shows cannot happen, so each must search its whole bounded space with no violation, and its reachability check must then fail. Each one explored real states, not only its initial states (counts below). Changing these models' files also replaces the runs that supported C8 to C12, C15 to C17, C19, C22, C24, C26, C27, C31, C34 and C35, which this run now supports. The defects were written by helper sessions briefed by Argo and reviewed by Argo (`helper`); this run and record are Argo's (`self`).

**`decisions`** (9 cases; job `59d5ccf36fec4c758f4a28bc6fc440cb`; claims C16)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 2312 / 360 |
| `reach_flagged` | violation | violation of NeverFlagged | 9 / 9 |
| `unreach_flagged_flag_never_raised` | no-violation | no-violation | 2312 / 360 |
| `mutant_identities_without_names` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_gone_is_not_flagged` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_refresh_on_edit` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_first_name_only` | violation | violation of FlagIsExact | 10 / 10 |
| `mutant_ungoverned_edit_flags` | violation | violation of FlagIsExact | 11 / 11 |
| `mutant_sticky_flag` | violation | violation of FlagIsExact | 59 / 59 |

**`liveness`** (8 cases; job `000cfecf88494d22aad5d6ddaf0a8a42`; claims C22)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1026 / 430 |
| `reach_unsupported` | violation | violation of NeverUnsupported | 17 / 15 |
| `unreach_unsupported_unsupported_never_completes` | no-violation | no-violation | 933 / 385 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 954 / 430 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 942 / 430 |
| `mutant_no_resubmit_after_error` | temporal-violation | temporal violation | 966 / 430 |
| `mutant_resubmits_unsupported` | temporal-violation | temporal violation | 1071 / 430 |
| `mutant_gives_up_on_error` | violation | violation of AnswerIsRight | 32 / 28 |

**`assurance`** (13 cases; job `b895de852ef845b8a641c91f04178324`; claims C19, C24, C31)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 24696 / 12348 |
| `reach_proven` | violation | violation of NeverProven | — |
| `unreach_proven_proven_shown_as_bounded` | no-violation | no-violation | 24696 / 12348 |
| `reach_shown` | violation | violation of NeverShown | — |
| `unreach_shown_shown_reported_not_shown` | no-violation | no-violation | 24696 / 12348 |
| `mutant_average` | violation | violation of WeakestLink | — |
| `mutant_ignore_unreported` | violation | violation of WeakestLink | — |
| `mutant_unknown_defect_counts` | violation | violation of NonVacuitySound | — |
| `mutant_empty_is_shown` | violation | violation of NonVacuitySound | — |
| `mutant_always_nothing` | violation | violation of WeakestLink | — |
| `mutant_fold_skips_middle` | violation | violation of WeakestLink | — |
| `mutant_observed_above_sampled` | violation | violation of WeakestLink | — |
| `mutant_failed_reported_none_planted` | violation | violation of NonVacuitySound | — |

**`tree-depth`** (5 cases; job `f7986d18bbc2436fabbe08a5bf6f9087`; claims C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 22904 / 2808 |
| `mutant_direct_child_count` | violation | violation of DeliveryMatches | 1205 / 447 |
| `mutant_grandchild_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 157 / 111 |
| `reach_delivered_soft_middle` | violation | violation of NeverDeliveredSoftMiddle | 2265 / 695 |
| `unreach_delivered_soft_middle_never_confirmed` | no-violation | no-violation | 17288 / 2160 |

**`tree`** (16 cases; job `dda2053f3a0640c7a21dc4544b6841be`; claims C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1293440 / 111456 |
| `design_floor_two` | no-violation | no-violation | 1293440 / 111456 |
| `reach_delivered` | violation | violation of NeverDelivered | 4267 / 1679 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 17853 / 4830 |
| `unreach_delivered_kid_never_passes` | no-violation | no-violation | 475808 / 49536 |
| `mutant_remove_keeps_confirmation` | violation | violation of ConfirmationMatches | 2718 / 1266 |
| `mutant_add_keeps_confirmation` | violation | violation of ConfirmationMatches | 556 / 408 |
| `mutant_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 554 / 406 |
| `mutant_unconfirmed_delivered` | violation | violation of DeliveryMatches | 81 / 81 |
| `mutant_delivered_ignores_child` | violation | violation of DeliveryMatches | 401 / 325 |
| `mutant_soft_child_is_delivered` | violation | violation of DeliveryMatches | 3483 / 1470 |
| `mutant_ignores_floor` | violation | violation of DeliveryMatches | 185 / 177 |
| `mutant_floor_applied_to_each_child` | violation | violation of DeliveryMatches | 17853 / 4830 |
| `mutant_floor_counts_root_only` | violation | violation of DeliveryMatches | 17853 / 4830 |
| `mutant_count_kept_on_remove` | violation | violation of DeliveryMatches | 4347 / 1794 |
| `mutant_count_misses_child_edit` | violation | violation of DeliveryMatches | 24887 / 7017 |

**`touch-collisions`** (8 cases; job `09ebf09dd6a0410ba37fd7e6ba18a3b5`; claims C27)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 18338 / 7110 |
| `mutant_raw_paths` | violation | violation of ReportExact | 4932 / 3118 |
| `mutant_count_aliases_twice` | violation | violation of ReportExact | 4893 / 3096 |
| `mutant_start_before_report` | violation | violation of CollisionShownBeforeWork | 4953 / 3118 |
| `reach_report_aliases` | violation | violation of NeverReportAliases | 4932 / 3118 |
| `unreach_report_aliases_unreported` | no-violation | no-violation | 18338 / 7110 |
| `reach_start_disjoint` | violation | violation of NeverStartDisjoint | 4935 / 3121 |
| `unreach_start_disjoint_never_starts` | no-violation | no-violation | 18320 / 7098 |

**`varying-samples`** (9 cases; job `e59c761bcb664d5882170b033e285942`; claims C26)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 6877 / 5905 |
| `mutant_first_agreement` | violation | violation of ReportCoverage | 14 / 11 |
| `mutant_count_replay` | violation | violation of ReportCoverage | 830 / 671 |
| `mutant_count_unavailable` | violation | violation of ReportCoverage | 932 / 759 |
| `mutant_ignore_threshold` | violation | violation of ReportMatches | 1033 / 850 |
| `reach_complete_pass` | violation | violation of NeverCompletePass | 918 / 745 |
| `unreach_complete_pass_never_summarized` | no-violation | no-violation | 6421 / 5449 |
| `reach_complete_fail` | violation | violation of NeverCompleteFail | 1033 / 850 |
| `unreach_complete_fail_never_summarized` | no-violation | no-violation | 6421 / 5449 |

**`platforms`** (18 cases; job `e64292f5b7d14d9b9d65f12f3dae8ad9`; claims C15)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 24577 / 4096 |
| `design_stand_in_forbidden` | no-violation | no-violation | 24577 / 4096 |
| `design_not_claimed` | no-violation | no-violation | 24577 / 4096 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 15 / 15 |
| `unreach_stand_in_platforms_never_agree` | no-violation | no-violation | 16801 / 3136 |
| `reach_self_conflict` | violation | violation of NeverSelfConflict | 19 / 19 |
| `unreach_self_conflict_one_verdict_per_platform` | no-violation | no-violation | 2917 / 729 |
| `mutant_always_stand_in` | violation | violation of StatusMatches | 2 / 2 |
| `mutant_stand_in_unverified` | violation | violation of StatusMatches | 2 / 2 |
| `mutant_stand_in_unclaimed` | violation | violation of StatusMatches | 15 / 15 |
| `mutant_verified_globally` | violation | violation of StatusMatches | 146 / 80 |
| `mutant_stand_in_always_passed` | violation | violation of StatusMatches | 87 / 66 |
| `mutant_other_overrides_own` | violation | violation of StatusMatches | 21 / 21 |
| `mutant_self_disagreement_ignored` | violation | violation of StatusMatches | 19 / 19 |
| `mutant_latest_only_filed` | violation | violation of StatusMatches | 19 / 19 |
| `mutant_stand_in_not_reported` | violation | violation of StandInIsReported | 15 / 15 |
| `mutant_one_platform_reproduces` | violation | violation of ReproMatches | 2 / 2 |
| `mutant_disagreement_ignored` | violation | violation of ReproMatches | 19 / 19 |

**`reference-policy`** (12 cases; job `9ae63523cf6f4f8ea9c05e9772bee455`; claims C17)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 2688 / 960 |
| `mutant_ignore_bound` | violation | violation of ComparisonExact | 874 / 510 |
| `mutant_ignore_obligation` | violation | violation of ComparisonExact | 869 / 505 |
| `mutant_ignore_provider` | violation | violation of ComparisonExact | 879 / 512 |
| `mutant_follow_working` | violation | violation of ComparisonExact | 869 / 505 |
| `mutant_missing_is_same` | violation | violation of ComparisonExact | 49 / 49 |
| `reach_pass_against_weakening` | violation | violation of NeverPassAgainstWeakening | 1018 / 564 |
| `unreach_pass_against_weakening_weakened_pass_withheld` | no-violation | no-violation | 2682 / 958 |
| `reach_match_protected` | violation | violation of NeverMatchProtected | 169 / 169 |
| `unreach_match_protected_protected_match_withheld` | no-violation | no-violation | 2544 / 912 |
| `reach_report_unavailable` | violation | violation of NeverReportUnavailable | 49 / 49 |
| `unreach_report_unavailable_unavailable_withheld` | no-violation | no-violation | 1968 / 720 |

**`attempts`** (23 cases; job `61d63eddcc1d4592a775b54a0ddc3d23`; claims C35)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 6648 / 6648 |
| `design_claims_self` | no-violation | no-violation | 6648 / 6648 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `unreach_agreed_no_clean_agreement` | no-violation | no-violation | 4999 / 4999 |
| `reach_shopped` | violation | violation of NeverShopped | 12 / 12 |
| `unreach_shopped_no_shopping` | no-violation | no-violation | 5112 / 5112 |
| `reach_retried_across_change` | violation | violation of NeverRetriedAcrossChange | 72 / 72 |
| `unreach_retried_across_change_no_agreement_after_old_failure` | no-violation | no-violation | 5779 / 5779 |
| `reach_capped_by_limit` | violation | violation of NeverCappedByLimit | 108 / 108 |
| `unreach_capped_by_limit_no_cap_by_limit` | no-violation | no-violation | 4316 / 4316 |
| `mutant_latest_only` | violation | violation of WorstCounts | 12 / 12 |
| `mutant_open_ignored` | violation | violation of WorstCounts | 11 / 11 |
| `mutant_close_latest_open` | violation | violation of WorstCounts | 37 / 37 |
| `mutant_filed_at_close` | violation | violation of WorstCounts | 21 / 21 |
| `mutant_flag_does_not_cap` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_flag_missed` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_cap_on_shopping_only` | violation | violation of RetryIsCapped | 108 / 108 |
| `mutant_retried_only_on_same_target` | violation | violation of RetryIsCapped | 43 / 43 |
| `mutant_retried_hidden` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_change_hides_history` | violation | violation of HistoryIsKept | 7 / 7 |
| `mutant_cap_raises` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_cap_line_wide` | violation | violation of RetryIsCapped | 43 / 43 |
| `mutant_limit_off_by_one` | violation | violation of RetryIsCapped | 108 / 108 |

**`executor-boundary`** (36 cases; job `b4c443d3e3514ba58c83a7542b740252`; claims C11, C12)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 960 / 496 |
| `mutant_misroute` | violation | violation of DispatchUsesConfiguration | 9 / 9 |
| `mutant_fallback` | violation | violation of DispatchUsesConfiguration | 18 / 18 |
| `mutant_hide_unavailable` | violation | violation of UnavailableIsVisible | 18 / 18 |
| `mutant_rewrite_platform` | violation | violation of EvidenceRequiresReportedIdentity | 36 / 36 |
| `mutant_rewrite_tool` | violation | violation of EvidenceRequiresReportedIdentity | 37 / 37 |
| `mutant_lose_handle` | violation | violation of RejectionKeepsHandle | 427 / 235 |
| `reach_fresh_success` | violation | violation of NoFreshSuccess | 37 / 37 |
| `unreach_fresh_success_withhold_fresh_match` | no-violation | no-violation | 912 / 480 |
| `reach_other_configured_endpoint` | violation | violation of NoOtherConfiguredEndpoint | 10 / 10 |
| `unreach_other_configured_endpoint_single_endpoint` | no-violation | no-violation | 480 / 248 |
| `reach_unavailable` | violation | violation of NoUnavailable | 18 / 18 |
| `unreach_unavailable_always_available` | no-violation | no-violation | 776 / 312 |
| `reach_platform_mismatch` | violation | violation of NoPlatformMismatch | 38 / 38 |
| `unreach_platform_mismatch_withhold_platform_mismatch` | no-violation | no-violation | 720 / 416 |
| `reach_tool_mismatch` | violation | violation of NoToolMismatch | 35 / 35 |
| `unreach_tool_mismatch_withhold_tool_mismatch` | no-violation | no-violation | 512 / 336 |
| `reach_absent_tool` | violation | violation of NoAbsentTool | 35 / 35 |
| `unreach_absent_tool_withhold_absent_tool` | no-violation | no-violation | 512 / 336 |
| `reach_recovered_success` | violation | violation of NoRecoveredSuccess | 604 / 372 |
| `unreach_recovered_success_withhold_recovered_match` | no-violation | no-violation | 920 / 488 |
| `reach_present_tool_mismatch` | violation | violation of NoPresentToolMismatch | 39 / 39 |
| `unreach_present_tool_mismatch_withhold_present_tool_mismatch` | no-violation | no-violation | 720 / 416 |
| `mutant_rewrite_present_tool` | violation | violation of PresentToolEvidenceMatches | 37 / 37 |
| `mutant_accept_mismatch` | violation | violation of MismatchReportsError | 36 / 36 |
| `restart_design` | no-violation | no-violation | 36 / 28 |
| `assumption_executor_loses_deduplication` | violation | violation of AtMostOneStart | 20 / 17 |
| `mutant_change_key` | violation | violation of SameSubmission | 20 / 17 |
| `mutant_forget_submission` | violation | violation of PreparationSurvives | 4 / 4 |
| `mutant_resubmit_saved` | violation | violation of SavedHandleIsPolled | 25 / 21 |
| `reach_before_accept` | violation | violation of NoCompletionAfterPreAcceptRestart | 35 / 27 |
| `unreach_before_accept_never_settle` | no-violation | no-violation | 35 / 27 |
| `reach_before_save` | violation | violation of NoCompletionAfterUnrecordedAcceptRestart | 36 / 28 |
| `unreach_before_save_never_settle` | no-violation | no-violation | 35 / 27 |
| `reach_after_save` | violation | violation of NoCompletionAfterSavedHandleRestart | 32 / 25 |
| `unreach_after_save_never_settle` | no-violation | no-violation | 35 / 27 |

**`planner`** (29 cases; job `d4abd5ef9ee243328f806ac8a3a171c7`; claims C8, C9, C10)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 460449 / 206997 |
| `design_definition_chain_other` | no-violation | no-violation | 445644 / 201046 |
| `design_definition_diamond_edit` | no-violation | no-violation | 460449 / 206997 |
| `design_definition_diamond_other` | no-violation | no-violation | 445644 / 201046 |
| `design_file` | no-violation | no-violation | 309400 / 157702 |
| `design_file_chain_edit_other` | no-violation | no-violation | 606299 / 310301 |
| `design_file_chain_other_edit` | no-violation | no-violation | 589517 / 301175 |
| `design_file_chain_other_other` | no-violation | no-violation | 330329 / 169993 |
| `design_file_diamond_edit_edit` | no-violation | no-violation | 206121 / 93080 |
| `design_file_diamond_edit_other` | no-violation | no-violation | 399161 / 180416 |
| `design_file_diamond_other_edit` | no-violation | no-violation | 367390 / 165915 |
| `design_file_diamond_other_other` | no-violation | no-violation | 225025 / 102554 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 86 / 59 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 541 / 297 |
| `unreach_all_current_plan_never_emptied` | no-violation | no-violation | 1270484 / 570202 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 59 |
| `mutant_no_deps` | violation | violation of NoWrongReuse | 85 / 58 |
| `mutant_closure_two_passes` | violation | violation of NoWrongReuse | 88 / 60 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 60 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 587 / 317 |
| `mutant_build_key_omits_compiler` | violation | violation of NoWrongReuse | 97 / 66 |
| `mutant_test_without_build` | violation | violation of NoWrongReuse | 549 / 302 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 10 / 10 |
| `mutant_plan_nothing` | violation | violation of PlanComplete | — |
| `mutant_lookup_wrong_key` | violation | violation of TestUsesCurrentArtifact | 2778 / 1381 |
| `reach_test_with_competing_artifact` | violation | violation of NeverTestedCurrentWithCompetingArtifact | 2778 / 1381 |
| `unreach_test_with_competing_artifact_competing_test_withheld` | no-violation | no-violation | 1308666 / 584484 |
| `reach_eight_steps` | violation | violation of NeverReachesEightSteps | 334307 / 151747 |
| `unreach_eight_steps_stops_at_seven` | no-violation | no-violation | 334306 / 151746 |

### Run 149 — tree models after decision 0059

2026-12-16. Two jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --only <model>` through the stage-0 host from branch `argo/0059-for-field`; each completed and listed every case sent, and every case matched: 22 cases, 1 of them new. Under decision 0059 five of the tree model's planted defects now name `design_floor_two`, the check whose constants (`MinHard = 2`) they run under, and the new `unreach_delivered_floor_two_kid_never_passes` is the planted defect of `reach_delivered_floor_two`, which had none. The tree-depth model did not change; it is run again so that C34 cites one run number whose every run is current. This run replaces run 148 for C34 (runs `run-148-tree` and `run-148-tree-depth` are marked superseded). The provider change, the new case and the repository checks were written by a helper session briefed by Argo and reviewed by Argo (`helper`); this run and record are Argo's (`self`).

**`tree`** (17 cases; job `1e64acbf81a843e0b35ff85d359c2c23`; claims C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1293440 / 111456 |
| `design_floor_two` | no-violation | no-violation | 1293440 / 111456 |
| `reach_delivered` | violation | violation of NeverDelivered | 4267 / 1679 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 17853 / 4830 |
| `unreach_delivered_kid_never_passes` | no-violation | no-violation | 475808 / 49536 |
| `unreach_delivered_floor_two_kid_never_passes` | no-violation | no-violation | 475808 / 49536 |
| `mutant_remove_keeps_confirmation` | violation | violation of ConfirmationMatches | 2718 / 1266 |
| `mutant_add_keeps_confirmation` | violation | violation of ConfirmationMatches | 556 / 408 |
| `mutant_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 554 / 406 |
| `mutant_unconfirmed_delivered` | violation | violation of DeliveryMatches | 81 / 81 |
| `mutant_delivered_ignores_child` | violation | violation of DeliveryMatches | 401 / 325 |
| `mutant_soft_child_is_delivered` | violation | violation of DeliveryMatches | 3483 / 1470 |
| `mutant_ignores_floor` | violation | violation of DeliveryMatches | 185 / 177 |
| `mutant_floor_applied_to_each_child` | violation | violation of DeliveryMatches | 17853 / 4830 |
| `mutant_floor_counts_root_only` | violation | violation of DeliveryMatches | 17853 / 4830 |
| `mutant_count_kept_on_remove` | violation | violation of DeliveryMatches | 4347 / 1794 |
| `mutant_count_misses_child_edit` | violation | violation of DeliveryMatches | 24887 / 7017 |

**`tree-depth`** (5 cases; job `deeb0c1757984c92af4f3cb93b18b8ff`; claims C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 22904 / 2808 |
| `mutant_direct_child_count` | violation | violation of DeliveryMatches | 1205 / 447 |
| `mutant_grandchild_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 157 / 111 |
| `reach_delivered_soft_middle` | violation | violation of NeverDeliveredSoftMiddle | 2265 / 695 |
| `unreach_delivered_soft_middle_never_confirmed` | no-violation | no-violation | 17288 / 2160 |

### Run 150 — every retained state again, after slice 2 of decision 0055

2026-12-16. The same comparison as runs 142 to 147, on the same retained dumps (Model checks run 49077509117; member digests verified against run 147's provenance), rerun by a helper session Argo started and briefed (`helper`) after slice 2 of decision 0055 changed `kernel/src/project_status.rs` and `kernel2/project-status.js` and added planted defects to each kernel's `defects.json`; none of the ten listed defects changed. Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 147: 15,104, 34,064, 11,349, 404, 34,020 and 4,860 for the first kernel, and 11,349, 404, 34,020 and 4,860 for the second. It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`, not each kernel's whole `defects.json`. The first kernel was built with the CI-pinned Rust 1.100.0, the second run on Node v24.22.1, and the checker on Python 3.12.3. The record is in [`runs/run-150`](runs/run-150/every-state/complete.txt).

### Run 151 — attempts and platforms after decision 0059

2026-12-16. Two jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --only <model>` through the stage-0 host from branch `argo/306-planted-defects`; each completed and listed every case sent, and every case matched: 41 cases, none new. Under decision 0059 three existing planted defects now name the check whose constants they run under: `attempts/mutant_cap_raises` names `design_claims_self`, `platforms/mutant_always_stand_in` names `design_stand_in_forbidden`, and `platforms/mutant_stand_in_unclaimed` names `design_not_claimed`, each of which had no planted defect (issue 306). This run replaces run 148 for C35 and C15 (runs `run-148-attempts` and `run-148-platforms` are marked superseded). The `for` entries were written by a helper session briefed by Argo and reviewed by Argo (`helper`); this run and record are Argo's (`self`).

**`attempts`** (23 cases; job `141edc1f04344ac1879a1b3b4b8af220`; claims C35)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 6648 / 6648 |
| `design_claims_self` | no-violation | no-violation | 6648 / 6648 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `unreach_agreed_no_clean_agreement` | no-violation | no-violation | 4999 / 4999 |
| `reach_shopped` | violation | violation of NeverShopped | 12 / 12 |
| `unreach_shopped_no_shopping` | no-violation | no-violation | 5112 / 5112 |
| `reach_retried_across_change` | violation | violation of NeverRetriedAcrossChange | 72 / 72 |
| `unreach_retried_across_change_no_agreement_after_old_failure` | no-violation | no-violation | 5779 / 5779 |
| `reach_capped_by_limit` | violation | violation of NeverCappedByLimit | 108 / 108 |
| `unreach_capped_by_limit_no_cap_by_limit` | no-violation | no-violation | 4316 / 4316 |
| `mutant_latest_only` | violation | violation of WorstCounts | 12 / 12 |
| `mutant_open_ignored` | violation | violation of WorstCounts | 11 / 11 |
| `mutant_close_latest_open` | violation | violation of WorstCounts | 37 / 37 |
| `mutant_filed_at_close` | violation | violation of WorstCounts | 21 / 21 |
| `mutant_flag_does_not_cap` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_flag_missed` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_cap_on_shopping_only` | violation | violation of RetryIsCapped | 108 / 108 |
| `mutant_retried_only_on_same_target` | violation | violation of RetryIsCapped | 43 / 43 |
| `mutant_retried_hidden` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_change_hides_history` | violation | violation of HistoryIsKept | 7 / 7 |
| `mutant_cap_raises` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_cap_line_wide` | violation | violation of RetryIsCapped | 43 / 43 |
| `mutant_limit_off_by_one` | violation | violation of RetryIsCapped | 108 / 108 |

**`platforms`** (18 cases; job `256a830c0e7b49c0b31e9ec48a7bfe0d`; claims C15)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 24577 / 4096 |
| `design_stand_in_forbidden` | no-violation | no-violation | 24577 / 4096 |
| `design_not_claimed` | no-violation | no-violation | 24577 / 4096 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 15 / 15 |
| `unreach_stand_in_platforms_never_agree` | no-violation | no-violation | 16801 / 3136 |
| `reach_self_conflict` | violation | violation of NeverSelfConflict | 19 / 19 |
| `unreach_self_conflict_one_verdict_per_platform` | no-violation | no-violation | 2917 / 729 |
| `mutant_always_stand_in` | violation | violation of StatusMatches | 2 / 2 |
| `mutant_stand_in_unverified` | violation | violation of StatusMatches | 2 / 2 |
| `mutant_stand_in_unclaimed` | violation | violation of StatusMatches | 15 / 15 |
| `mutant_verified_globally` | violation | violation of StatusMatches | 146 / 80 |
| `mutant_stand_in_always_passed` | violation | violation of StatusMatches | 87 / 66 |
| `mutant_other_overrides_own` | violation | violation of StatusMatches | 21 / 21 |
| `mutant_self_disagreement_ignored` | violation | violation of StatusMatches | 19 / 19 |
| `mutant_latest_only_filed` | violation | violation of StatusMatches | 19 / 19 |
| `mutant_stand_in_not_reported` | violation | violation of StandInIsReported | 15 / 15 |
| `mutant_one_platform_reproduces` | violation | violation of ReproMatches | 2 / 2 |
| `mutant_disagreement_ignored` | violation | violation of ReproMatches | 19 / 19 |

### Run 152 — planner after decision 0059

2026-12-17. One job on the shared Oracle queue, sent from the owner's development machine by `tools/check_models.py --batch --only planner` through the stage-0 host from branch `argo/306-planner-defects`; it completed and listed every case sent, and every case matched: 40 cases, 11 of them new. Each of the eleven planner designs that had no planted defect (issue 306) now has a `direct_deps_only` mutant run under that design's own constants and naming it with `for` (decision 0059); the defect's key follows only direct dependencies, and each was caught as a violation of `NoWrongReuse`. The mutants are registered as model witnesses of the existing direct-dependency plants in both kernels and covered by `plan/dependency_two_levels_away` and `plan/dependency_two_levels_away_by_file`. This run replaces run 148 for C8, C9 and C10 (`run-148-planner` is marked superseded). The cases were written by a helper session briefed by Argo and reviewed by Argo (`helper`); this run and record are Argo's (`self`).

**`planner`** (40 cases; job `9c60fb9e93f64f4a8febecfcc1325810`; claims C8, C9, C10)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 460449 / 206997 |
| `design_definition_chain_other` | no-violation | no-violation | 445644 / 201046 |
| `design_definition_diamond_edit` | no-violation | no-violation | 460449 / 206997 |
| `design_definition_diamond_other` | no-violation | no-violation | 445644 / 201046 |
| `design_file` | no-violation | no-violation | 309400 / 157702 |
| `design_file_chain_edit_other` | no-violation | no-violation | 606299 / 310301 |
| `design_file_chain_other_edit` | no-violation | no-violation | 589517 / 301175 |
| `design_file_chain_other_other` | no-violation | no-violation | 330329 / 169993 |
| `design_file_diamond_edit_edit` | no-violation | no-violation | 206121 / 93080 |
| `design_file_diamond_edit_other` | no-violation | no-violation | 399161 / 180416 |
| `design_file_diamond_other_edit` | no-violation | no-violation | 367390 / 165915 |
| `design_file_diamond_other_other` | no-violation | no-violation | 225025 / 102554 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 86 / 59 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 541 / 297 |
| `unreach_all_current_plan_never_emptied` | no-violation | no-violation | 1270484 / 570202 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 59 |
| `mutant_no_deps` | violation | violation of NoWrongReuse | 85 / 58 |
| `mutant_closure_two_passes` | violation | violation of NoWrongReuse | 88 / 60 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 60 |
| `mutant_direct_deps_only_chain_other` | violation | violation of NoWrongReuse | 27 / 25 |
| `mutant_direct_deps_only_diamond_edit` | violation | violation of NoWrongReuse | 119 / 77 |
| `mutant_direct_deps_only_diamond_other` | violation | violation of NoWrongReuse | 28 / 26 |
| `mutant_fallback_direct_deps_only_chain_edit_edit` | violation | violation of NoWrongReuse | 197 / 116 |
| `mutant_fallback_direct_deps_only_chain_edit_other` | violation | violation of NoWrongReuse | 48 / 46 |
| `mutant_fallback_direct_deps_only_chain_other_edit` | violation | violation of NoWrongReuse | 19 / 19 |
| `mutant_fallback_direct_deps_only_chain_other_other` | violation | violation of NoWrongReuse | 42 / 34 |
| `mutant_fallback_direct_deps_only_diamond_edit_edit` | violation | violation of NoWrongReuse | 198 / 116 |
| `mutant_fallback_direct_deps_only_diamond_edit_other` | violation | violation of NoWrongReuse | 49 / 47 |
| `mutant_fallback_direct_deps_only_diamond_other_edit` | violation | violation of NoWrongReuse | 20 / 20 |
| `mutant_fallback_direct_deps_only_diamond_other_other` | violation | violation of NoWrongReuse | 43 / 35 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 587 / 317 |
| `mutant_build_key_omits_compiler` | violation | violation of NoWrongReuse | 97 / 66 |
| `mutant_test_without_build` | violation | violation of NoWrongReuse | 549 / 302 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 10 / 10 |
| `mutant_plan_nothing` | violation | violation of PlanComplete | — |
| `mutant_lookup_wrong_key` | violation | violation of TestUsesCurrentArtifact | 2778 / 1381 |
| `reach_test_with_competing_artifact` | violation | violation of NeverTestedCurrentWithCompetingArtifact | 2778 / 1381 |
| `unreach_test_with_competing_artifact_competing_test_withheld` | no-violation | no-violation | 1308666 / 584484 |
| `reach_eight_steps` | violation | violation of NeverReachesEightSteps | 334307 / 151747 |
| `unreach_eight_steps_stops_at_seven` | no-violation | no-violation | 334306 / 151746 |

### Run 153 — the kernel and intent models after decision 0059

2026-12-18. Two jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --dumps --only <model>` through the stage-0 host from branch `argo/306-intent-kernel-defects` at `9f853ce4`. Each completed and listed every case sent, and every case matched: 40 cases, 6 of them new. These are the nine checks of these two models that had no planted defect (issue 306). Each now has one that names it with `for` and runs under its constants (decision 0059):
- **Re-credited:** in the intent model `mutant_worker_can_amend` names `design_low_floor` and eight mutants name `design_two_criteria`; in the kernel model `mutant_pass_outranks_fail` names `design_flaky`.
- **New mutant:** the kernel model's `mutant_complete_with_current_key_three_hashes` is for `design_three_hashes`.
- **New `unreach_` cases:** one each for the kernel model's `reach_pass`, `reach_fail` and `reach_conflict`, and the intent model's `reach_delivered` and `reach_fulfilled`. In each, the behaviour its reach case shows cannot happen, so it searched its whole bounded space with no violation.

Three things about this run:
- **Two cases are larger than any design.** The two new main-instance kernel defects, which never file a passing (or failing) record, searched 6,078,720 distinct states, more than `design`.
- **The dumps are unchanged.** Each job also wrote its dump model's states (`dump.cfg`), and their SHA-256 match the retained dumps C37 compares against (`23a548fe…`, `cf49fa62…`). The four new `Mutant` values leave the dump models' states unchanged; those dumps are not kept here.
- **What it replaces:** this run replaces run 141 for C1 to C6, C23, C25, C28 to C30 and C33. `run-141-kernel` and `run-141-intent` are marked superseded.

The cases and this run were written and run by a helper session Argo started and briefed (`helper`); nobody else has reviewed them yet.

**`kernel`** (19 cases; job `57cbfa622cc0464a950fc41fc93ea857`; claims C1 to C6)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 27,385,032 / 3,575,936 |
| `design_three_hashes` | no-violation | no-violation | 1,660,815 / 202,428 |
| `design_flaky` | no-violation | no-violation | 315,212 / 38,704 |
| `reach_pass` | violation | violation of NeverPassed | 68 / 37 |
| `reach_fail` | violation | violation of NeverFailed | 88 / 47 |
| `reach_reuse` | violation | violation of NeverReusedAfterChange | 158 / 66 |
| `reach_conflict` | violation | violation of NeverConflict | 274 / 134 |
| `mutant_key_omits_tool` | violation | violation of Sound | 230 / 120 |
| `mutant_complete_with_current_key` | violation | violation of Sound | 223 / 117 |
| `mutant_complete_with_current_key_consistent` | violation | violation of Consistent | 2,904 / 1,190 |
| `mutant_complete_with_current_key_three_hashes` | violation | violation of Sound | 187 / 86 |
| `mutant_unavailable_is_pass` | violation | violation of Provenance | 61 / 33 |
| `mutant_pass_outranks_fail` | violation | violation of NoPassOverFail | 274 / 134 |
| `assumption_undeclared_dep` | violation | violation of Sound | 266 / 140 |
| `assumption_flaky_provider` | violation | violation of Sound | 33 / 16 |
| `unreach_reuse_rerun_after_change` | no-violation | no-violation | 30,296 / 4,240 |
| `unreach_pass_pass_never_filed` | no-violation | no-violation | 50,676,232 / 6,078,720 |
| `unreach_fail_fail_never_filed` | no-violation | no-violation | 50,676,232 / 6,078,720 |
| `unreach_conflict_pass_outranks_fail` | no-violation | no-violation | 315,212 / 38,704 |

**`intent`** (21 cases; job `624b4a09aa384f1a83c15c05b60a144b`; claims C23, C25, C28, C29, C30, C33)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_three_criteria` | no-violation | no-violation | 48,990,988 / 2,964,114 |
| `design_two_criteria` | no-violation | no-violation | 59,977,018 / 3,803,598 |
| `design_low_floor` | no-violation | no-violation | 76,469,914 / 4,032,666 |
| `floor_blocks_weak_grantor` | no-violation | no-violation | 34,565,536 / 2,224,908 |
| `reach_delivered` | violation | violation of NeverDelivered | 285 / 185 |
| `reach_fulfilled` | violation | violation of NeverFulfilled | 12,729 / 2,167 |
| `reach_delivered_by_amendment` | violation | violation of NeverDeliveredByAmendment | 393 / 265 |
| `mutant_worker_can_amend` | violation | violation of OnlyOwnerAmends | 59 / 39 |
| `mutant_worker_keeps_level` | violation | violation of WorkerIsSelf | 59 / 39 |
| `mutant_below_floor_counts` | violation | violation of FloorHolds | 55 / 35 |
| `mutant_missing_is_apart` | violation | violation of DefaultIsLowest | 79 / 59 |
| `mutant_hide_level` | violation | violation of LevelShown | 55 / 35 |
| `mutant_edit_keeps_confirmation` | violation | violation of GateProvenance | 51 / 35 |
| `mutant_draft_delivers` | violation | violation of DeliveredConfirmed | 2 / 2 |
| `mutant_unguarded_delivers` | violation | violation of DeliveredGuarded | 88 / 68 |
| `mutant_delivered_ignores_unknown` | violation | violation of DeliveredSound | 6 / 6 |
| `mutant_deferred_as_passed` | violation | violation of FulfilledSound | 15 / 13 |
| `mutant_declared_counts_in_full` | violation | violation of DeclaredIsCapped | 55 / 35 |
| `unreach_delivered_by_amendment_never_applies` | no-violation | no-violation | 48,518,596 / 2,959,740 |
| `unreach_delivered_hard_pass_never_seen` | no-violation | no-violation | 48,990,988 / 2,964,114 |
| `unreach_fulfilled_deferred_pass_never_seen` | no-violation | no-violation | 48,990,988 / 2,964,114 |

### Run 154 — every retained state again, after the kernel and intent models changed

2026-12-18. The same comparison as runs 142 to 150, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 150's provenance). It was rerun by a helper session Argo started and briefed (`helper`), because run 153 replaced run 141, which run 150 needs. No kernel source changed since run 150. Each kernel's `defects.json` changed, but none of the ten listed defects did. Run 153's jobs wrote both dump models' states again from the changed models, with the same digests as the retained dumps.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 150:
- **first kernel:** 15,104, 34,064, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.22.1, and the checker on Python 3.12.3. The record is in [`runs/run-154`](runs/run-154/every-state/complete.txt).

### Run 155 — every retained state again, after the hosts learned to refuse an unoffered protocol version

2026-12-19. The same comparison as runs 142 to 154, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 154's provenance), rerun by Muse (`self`) after issue 335 made every host refuse a manifest naming a protocol version `hello` did not offer, changing `kernel/src/host.rs`, `kernel/src/session.rs`, `kernel2/host-rules.js` and `kernel2/session.js`, and adding planted defects for that refusal to each kernel's `defects.json`; none of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 154:
- **first kernel:** 15,104, 34,064, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.22.1, and the checker on Python 3.12.3. The record is in [`runs/run-155`](runs/run-155/every-state/complete.txt).

### Run 156 — every retained state again, after the wide-object timing tests learned to judge growth

2026-12-19. The same comparison as runs 142 to 155, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 155's provenance), rerun by Muse (`self`) after issue 256 made the wide-object timing tests in `kernel/src/json.rs` and `kernel/src/jsonread.rs` judge growth against an eighth-size read, and `kernel/defects.json` gained the two issue-210 searches as `unit_defects`; no parser behaviour changed, and none of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 155:
- **first kernel:** 15,104, 34,064, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.22.1, and the checker on Python 3.12.3. The record is in [`runs/run-156`](runs/run-156/every-state/complete.txt).

### Run 157 — every retained state again, after a project's status stopped building a report after every step

2026-12-19. The same comparison as runs 142 to 156, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 156's provenance), rerun by Argo (`self`) after `kernel/src/status.rs` gained `status::last`, which applies every step but builds only the final report, and `kernel/src/project_status.rs` used it for a project's status. That call had taken about 100 s on the trace's 1,848 ledger entries, past the trace's 120 s limit; on `5b714966`'s saved request the fixed kernel answers in 1.6 s with byte-identical output. A unit test checks the final report against the report after each step for every step of all 87 kit status cases, and `kernel/defects.json` gained a unit-witnessed planted defect that restores a report after every step. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 156:
- **first kernel:** 15,104, 34,064, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, only `kernel/src/status.rs` and `kernel/src/project_status.rs` differ from run 156. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.22.1, and the checker on Python 3.12.15. The record is in [`runs/run-157`](runs/run-157/every-state/complete.txt).

### Run 158 — every retained state again, after a failed deferred check fails the project

2026-12-23. The same comparison as runs 142 to 157, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 157's provenance), rerun by Argo (`self`) after `kernel/src/status.rs` and `kernel2/status.js` gained rows 1 and 10 of [decision 0050](../decisions/0050-which-text-governs-where-the-normative-texts-disagree.md). Row 1 is about a project's status and row 10 about the schedule of a deferred criterion. The dump models have no project and no schedule, so this run does not judge the two rows. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 157: `kernel/src/status.rs`, `kernel2/status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v26.10.0, and the checker on Python 3.15.2. The record is in [`runs/run-158`](runs/run-158/every-state/complete.txt).

### Run 159 — every retained state again, after a floor left out of a policy gets the default decision 0050 gives it

2026-12-23. The same comparison as runs 142 to 158, on the same retained dumps (Model checks run 49077509117; member digests verified against run 158's provenance), rerun by Argo (`self`) after both kernels gained row 6 of [decision 0050](../decisions/0050-which-text-governs-where-the-normative-texts-disagree.md): a floor that policy leaves out is `helper` for `confirm-baseline` and `close-deferred`, `apart` for `grant-amendment` and `change-policy`, and `self` for `match-check`. The intent model has one floor, for exceptions, and its settings state it. The evidence model has none. So no default is used here and this run does not judge them; the kit's scenarios and status cases do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 158: `kernel/src/acts.rs`, `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel2/acts.js`, `kernel2/project-status.js`, `kernel2/status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v26.10.0, and the checker on Python 3.15.2. The record is in [`runs/run-159`](runs/run-159/every-state/complete.txt).

### Run 160 — every retained state again, after an append tells a busy lock from a folder that cannot be written

2026-12-24. The same comparison as runs 142 to 159, on the same retained dumps (Model checks run 49077509117; member digests verified against run 159's provenance), rerun by Argo (`self`) after the fix for [#255](https://github.com/sloik/dodona/issues/255) in both kernels: an append that was refused its lock file for permission, and never saw the lock, now asks whether the folder takes another new file before it answers `not-writable`. No state of either model has a lock in it, so this run does not judge the fix; each kernel's unit test does, and on Windows a ledger case. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 159: `kernel/src/ledger.rs`, `kernel2/ledger-file.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v26.10.0, and the checker on Python 3.15.2. The record is in [`runs/run-160`](runs/run-160/every-state/complete.txt).

### Run 161 — every retained state again, after a `min_hard_gates` that is not a whole number is refused

2026-12-24. The same comparison as runs 142 to 160, on the same retained dumps (Model checks run 49077509117; member digests verified against run 160's provenance), rerun by Muse (`self`) after both kernels gained issue 237's ruling: a `min_hard_gates` that is not a whole number makes an intent, tree or status scenario invalid and is refused whole, as in the `states` command, and a status policy that gives none has the floor 1. The dump settings state the intent model's floor as a whole number and the evidence model has none, so no refusal or default is used here and this run does not judge them; the kit's scenarios, the input cases and the unit tests do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 160: `kernel/src/intent.rs`, `kernel/src/main.rs`, `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel/src/tree.rs`, `kernel2/intent.js`, `kernel2/status.js`, `kernel2/tree.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.22.1, and the checker on Python 3.12.3. The record is in [`runs/run-161`](runs/run-161/every-state/complete.txt).

### Run 162 — every retained state again, after decisions 0076 and 0082

2026-12-26. The same comparison as runs 142 to 161, on the same retained dumps (Model checks run 49077509117; member digests verified against run 161's provenance), rerun by Argo (`self`) after both kernels gained three changes:
- [decision 0076](../decisions/0076-an-empty-identity-earns-no-separation.md): an act where an identity or a session is empty grades `self`;
- [decision 0082](../decisions/0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md): a report says why something was refused, missed or left without an answer;
- a goal file that its provider refuses keeps the provider's reason (issue 486).

The models' requests say who asks and which separation is claimed, and name no identity or session. Their reports hold no reasons. So none of the three is used here and this run does not judge them; the kit's scenarios, status cases and run cases do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 161: `kernel/src/acts.rs`, `kernel/src/project_status.rs`, `kernel2/acts.js`, `kernel2/project-run.js`, `kernel2/project-status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-162`](runs/run-162/every-state/complete.txt).

### Run 163 — every retained state again, after decisions 0074, 0075, 0077 and 0080

2026-12-26. The same comparison as runs 142 to 162, on the same retained dumps (Model checks run 49077509117; member digests verified against run 162's provenance), rerun by Argo (`self`) after both kernels gained four changes:
- [decision 0074](../decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md): an approval of a changed policy has to reach the floor of the policy before the change;
- [decision 0075](../decisions/0075-a-schedule-covers-a-deferred-criterion-nothing-checks.md): a schedule covers a deferred criterion that nothing checks only if an observation can still meet it;
- [decision 0077](../decisions/0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md): a floor that nobody stated is `helper` for an exception and for a change of policy;
- [decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md): a check that ended without an answer leaves a record that says why, and a result says how far it looked.

The models' requests state the floor for an amendment, give a deferred criterion neither a condition nor a limit, and compare no policies. No record in them says how far it looked or that a check ended without an answer. So none of the four is used here and this run does not judge them; the kit's scenarios, status cases and run cases do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 162: `kernel/src/acts.rs`, `kernel/src/host.rs`, `kernel/src/ledger.rs`, `kernel/src/project_status.rs`, `kernel/src/project_status/resumable_executor.rs`, `kernel/src/status.rs`, `kernel2/acts.js`, `kernel2/check.js`, `kernel2/host-rules.js`, `kernel2/ledger-file.js`, `kernel2/project-run.js`, `kernel2/project-status.js`, `kernel2/resumable-executor.js`, `kernel2/status.js`, `kernel2/vocabulary.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-163`](runs/run-163/every-state/complete.txt).

### Run 164 — every retained state again, after decisions 0086 and 0087

2026-12-26. The same comparison as runs 142 to 163, on the same retained dumps (Model checks run 49077509117; member digests verified against run 163's provenance), rerun by Argo (`self`) after both kernels gained two changes:
- [decision 0086](../decisions/0086-an-answer-may-leave-its-file-lists-out-and-a-key-holds-one-digest-for-each-list.md): a provider's answer may leave its lists of files out, and a key holds one digest for each list;
- [decision 0087](../decisions/0087-two-stars-in-a-pattern-stand-for-any-number-of-folders.md): two stars in a pattern stand for any number of folders.

Both belong to `status` and `run`, the commands that read a project. The comparison asks the kernels for neither, so this run does not judge the two decisions; the kit's status cases, run cases and key vectors do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 163: `kernel/src/project_status.rs`, `kernel2/project-status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-164`](runs/run-164/every-state/complete.txt).

### Run 165 — every retained state again, after decision 0084 and issue 500

2026-12-26. The same comparison as runs 142 to 164, on the same retained dumps (Model checks run 49077509117; member digests verified against run 164's provenance), rerun by Argo (`self`) after both kernels gained two changes:
- [decision 0084](../decisions/0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md): an approval of a policy names the one it replaces, and a later word ends it;
- issue 500: a report calls the weakest criterion of an intent by that name.

The models compare no policies, and the comparison doesn't read which criterion a report names. So neither change is used here and this run does not judge them; the kit's status cases and the planted defects do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 164: `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel2/project-status.js`, `kernel2/status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-165`](runs/run-165/every-state/complete.txt).

### Run 166 — every retained state again, after decision 0101

2026-12-27. The same comparison as runs 142 to 165, on the same retained dumps (Model checks run 49077509117; member digests verified against run 165's provenance), rerun by Argo (`self`) after both kernels gained [decision 0101](../decisions/0101-two-bindings-may-check-the-same-file.md): two bindings may check the same file, and the refusal of a name that is there twice says who gave it.

The models have no bindings and no files, and the comparison reads no project. So the change is not used here and this run does not judge it; the kit's status cases, a run case and the planted defects do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 165: `kernel/src/project_status.rs`, `kernel2/project-status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-166`](runs/run-166/every-state/complete.txt).

### Run 167 — every retained state again, after decisions 0092, 0093, 0094 and 0102 and issues 237 and 530

2026-12-27. The same comparison as runs 142 to 166, on the same retained dumps (Model checks run 49077509117; member digests verified against run 166's provenance), rerun by Argo (`self`) after both kernels gained these changes:
- [decision 0092](../decisions/0092-a-tool-in-a-version-that-was-ruled-out-is-not-given-to-a-check.md): a tool in a version that its provider or the project ruled out is not given to a check;
- [decision 0093](../decisions/0093-a-report-names-what-its-results-take-for-granted.md): a report names what its results take for granted;
- [decision 0094](../decisions/0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md): a result keeps how its runs were isolated, and a policy can ask for more;
- [decision 0102](../decisions/0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md): a planted defect is of a check in its own provider's answer, and its key says whose it is;
- issue 237: the first kernel leaves the ledger usable after an append that failed halfway;
- issue 530: both kernels give the same reason for a text that they refuse.

The models have no versions, no such lists, no isolation and no check that is planted to fail for another one. The comparison appends nothing to a ledger, and every text that it reads is sound. So none of the changes is used here and this run does not judge them; the kit's cases and the planted defects do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 55 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 55, these differ from run 166: `kernel/src/canonical.rs`, `kernel/src/host.rs`, `kernel/src/json.rs`, `kernel/src/jsonread.rs`, `kernel/src/ledger.rs`, `kernel/src/main.rs`, `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel2/host-rules.js`, `kernel2/project-run.js`, `kernel2/project-status.js`, `kernel2/status.js`, `kernel2/strict-json.js`, `kernel2/vocabulary.js`, `tools/check_states.py`. One is new: `kernel/src/versions.rs`. The comparison's own script now counts overlapping places too, before it plants a mistake in one. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-167`](runs/run-167/every-state/complete.txt).

### Run 168 — every retained state again, after what two readers found in decisions 0094 and 0102

2026-12-28. The same comparison as runs 142 to 167, on the same retained dumps (Model checks run 49077509117; member digests verified against run 167's provenance), rerun by Argo (`self`) after both kernels gained these changes:
- [decision 0094](../decisions/0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md): of a check that passed, only the results that reach the policy's isolation minimum decide its level and its reach, and a failed sample fills its slot whatever its isolation;
- [decision 0102](../decisions/0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md): the first kernel follows planted defects in the order of the answer, as the second one does.

The models have no isolation, no samples and no check that is planted to fail for another one. So none of the changes is used here and this run does not judge them; the kit's cases and the planted defects do. It shows that what the models describe is still decided as before.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 55 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 55, these differ from run 167: `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel2/project-run.js`, `kernel2/status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-168`](runs/run-168/every-state/complete.txt).

### Run 169 — the ledger file through crashes, failed writes and power losses

2026-12-28. One job on the shared Oracle queue, sent from the owner's development machine by `tools/check_models.py --batch --only ledger` through the stage-0 host from branch `argo/235-ledger-model`. It ran on aarch64, as the job measured and the checker's own output says. It completed and listed every case sent, and every case matched: 28 cases, all of them new. The design was searched to its end: 144,516 distinct states, 28 steps deep. Each of the eleven planted defects breaks one property. Four cases break an assumption, and the claim fails in each. Six reachability cases show that what the properties speak of does happen in the model, and each of them has a planted defect of its own. The model, this run and this record are Argo's (`self`).

**`ledger`** (28 cases; job `6a7c908760f84e9a8e0871d164b29efd`; claim C18)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 531901 / 144516 |
| `mutant_tell_before_flush` | violation | violation of ToldIsKept | 3753 / 1421 |
| `mutant_tell_a_failure` | violation | violation of ToldIsKept | 3807 / 1451 |
| `mutant_undo_too_much` | violation | violation of ToldIsKept | 113139 / 33087 |
| `mutant_no_lock` | violation | violation of NeverCorrupt | 23749 / 8095 |
| `mutant_read_before_lock` | violation | violation of NeverCorrupt | 2518 / 1024 |
| `mutant_append_behind_torn` | violation | violation of NeverCorrupt | 25035 / 8621 |
| `mutant_count_the_torn_entry` | violation | violation of OnlyWholeAndOwn | 211 / 140 |
| `mutant_count_a_stranger` | violation | violation of OnlyWholeAndOwn | 7 / 7 |
| `mutant_hide_the_torn_end` | violation | violation of CutOffIsSaid | 747 / 397 |
| `mutant_leave_the_piece` | violation | violation of RefusedForAReason | 11996 / 4473 |
| `mutant_ignore_the_guard` | violation | violation of GuardIsKept | 2336 / 984 |
| `assumption_clear_a_live_lock` | violation | violation of NeverCorrupt | 5572 / 2203 |
| `assumption_disk_keeps_a_later_piece` | violation | violation of NeverCorrupt | 752 / 400 |
| `assumption_disk_forgets_a_new_file` | violation | violation of ToldIsKept | 13338 / 4268 |
| `assumption_stranger_takes_the_name` | violation | violation of OnlyWholeAndOwn | 7 / 7 |
| `reach_seen_and_lost` | violation | violation of NoSeenEntryLost | 6582 / 2309 |
| `unreach_seen_and_lost_readers_wait_for_the_flush` | no-violation | no-violation | 1525742 / 410944 |
| `reach_torn_end_healed` | violation | violation of NoTornEndHealed | 88065 / 26967 |
| `unreach_torn_end_healed_never_heal` | no-violation | no-violation | 477054 / 128170 |
| `reach_two_told` | violation | violation of NoTwoTold | 182567 / 52494 |
| `unreach_two_told_tell_only_one` | no-violation | no-violation | 510579 / 138203 |
| `reach_refusal_for_a_change` | violation | violation of NoRefusalForAChange | 301 / 192 |
| `unreach_refusal_for_a_change_ignore_the_guard` | no-violation | no-violation | 714107 / 188800 |
| `reach_line_lost_to_the_power` | violation | violation of NoLineLostToThePower | 1923 / 844 |
| `unreach_line_lost_to_the_power_power_loss_keeps_all` | no-violation | no-violation | 359781 / 130778 |
| `reach_guarded_append_after_a_failure` | violation | violation of NoGuardedAppendAfterAFailure | 150106 / 44028 |
| `unreach_guarded_append_after_a_failure_give_up_after_a_failure` | no-violation | no-violation | 385740 / 108698 |

### Run 170 — every retained state again, after a test was added beside the first kernel's ledger code

2026-12-28. The same comparison as runs 142 to 168, on the same retained dumps (Model checks run 49077509117; member digests verified against run 168's provenance), rerun by Argo (`self`). The first kernel gained one test for [issue 235](https://github.com/sloik/dodona/issues/235): an entry that was written before the lock was held stays, and the new one follows it. The test stands in the same file as the ledger's code, and this measurement binds whole files. No other line of a bound file changed, so this run only shows that the record matches the files as they are now.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 55 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 55, only `kernel/src/ledger.rs` differs from run 168. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-170`](runs/run-170/every-state/complete.txt).

### Run 171 — every retained state again, so that the run's own list names every file it binds

2026-12-28. The same comparison as runs 142 to 168, on the same retained dumps (Model checks run 49077509117; member digests verified against run 168's provenance), rerun by Argo (`self`). No file that it binds has changed since run 168.

A run writes down the files it was made with, in `input-files.sha256.txt`. The measuring script had taken that list over from the run before, so the lists of runs 167 and 168 don't name `kernel/src/versions.rs`, which their records bind. Both were made with the right file: the measured commits hold it with the hash that the records give. But nothing compared the two, and now [a repository check](../docs/gap-checks.md) does. The script asks the repository for the files, so this run's own list names all 55 that it binds.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 55 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-171`](runs/run-171/every-state/complete.txt).

### Run 172 — every retained state again, after decision 0103

2026-12-28. The same comparison as runs 142 to 171, on the same retained dumps (Model checks run 49077509117; member digests verified against run 171's provenance), rerun by Argo (`self`) after both kernels gained [decision 0103](../decisions/0103-a-field-that-nobody-knows-in-a-providers-message-is-refused.md): a field that nobody knows in a provider's message, or in the platform that a site names, is refused.

The comparison starts no provider and names no site. So none of the changes is used here and this run does not judge them; the kit's cases and the planted defects do. It shows that what the models describe is still decided as before. The second kernel's new file, `kernel2/fields.js`, is not among the files bound: the comparison doesn't use it, and it can't change what the comparison uses ([decision 0058](../decisions/0058-c37-binds-what-decides-the-states-comparison.md)).

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 56 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 56, these differ from run 171: `kernel/src/host.rs`, `kernel/src/main.rs`, `kernel/src/project_status.rs`, `kernel/src/project_status/resumable_executor.rs`, `kernel2/check.js`, `kernel2/host-rules.js`, `kernel2/project-status.js`. New among them: `kernel/src/fields.rs`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-172`](runs/run-172/every-state/complete.txt).

### Run 173 — every retained state again, after decision 0104

2026-12-28. The same comparison as runs 142 to 172, on the same retained dumps (Model checks run 49077509117; member digests verified against run 172's provenance), rerun by Argo (`self`) after both kernels gained [decision 0104](../decisions/0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md): a confirmation covers what each check is, and not only its name. The first kernel's ledger has one more test, for claim C18.

In the models, a confirmation covers a goal's gates, and no check is planted in another one. So none of the changes is used here and this run does not judge them; the kit's cases and the planted defects do. It shows that what the models describe is still decided as before.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 56 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 56, these differ from run 172: `kernel/src/ledger.rs`, `kernel/src/status.rs`, `kernel2/status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-173`](runs/run-173/every-state/complete.txt).

### Run 174 — every retained state again, after decision 0099

2026-12-28. The same comparison as runs 142 to 173, on the same retained dumps (Model checks run 49077509117; member digests verified against run 173's provenance), rerun by Argo (`self`) after both kernels gained [decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md): a check says whether it judged a specification or code, and a model alone gives the code no level.

In the models, a check has no kind and a criterion no declaration, and this comparison looks at no criterion's level. So none of the changes is used here and this run does not judge them; the kit's cases and the planted defects do. It shows that what the models describe is still decided as before.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 56 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 56, these differ from run 173: `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel2/project-run.js`, `kernel2/project-status.js`, `kernel2/status.js`, `kernel2/vocabulary.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-174`](runs/run-174/every-state/complete.txt).

### Run 175 — every retained state again, after decision 0097

2026-12-28. The same comparison as runs 142 to 174, on the same retained dumps (Model checks run 49077509117; member digests verified against run 174's provenance), rerun by Argo (`self`) after both kernels gained [decision 0097](../decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md): a policy asks for a level by gate, and a report shows where each level comes from.

In the models, no policy asks for a level, and this comparison looks at no check's strength and no criterion's level. So none of the changes is used here and this run does not judge them; the kit's cases and the planted defects do. It shows that what the models describe is still decided as before.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 56 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 56, these differ from run 174: `kernel/src/assurance.rs`, `kernel/src/intent.rs`, `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel2/host-rules.js`, `kernel2/project-status.js`, `kernel2/status.js`, `kernel2/vocabulary.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-175`](runs/run-175/every-state/complete.txt).

### Run 176 — every retained state again, after decision 0100

2026-12-29. The same comparison as runs 142 to 175, on the same retained dumps (Model checks run 49077509117; member digests verified against run 175's provenance), rerun by Argo (`self`) after both kernels gained [decision 0100](../decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md): a conformance check ties code to its specification, and names the files that map them.

In the models, a check has no kind and names no files. This comparison uses two of the changed files: `json.rs`, which reads each state and writes each answer, and `vocabulary.js`. It calls nothing that was added there: the test whether a list is sorted, and the table that says which capability checks which kind. So this run judges none of the decision's rules; the kit's cases and the planted defects do. It shows that what the models describe is still decided as before.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 56 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 56, these differ from run 175: `kernel/src/fields.rs`, `kernel/src/host.rs`, `kernel/src/json.rs`, `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel2/canonical.js`, `kernel2/check.js`, `kernel2/host-rules.js`, `kernel2/project-run.js`, `kernel2/project-status.js`, `kernel2/vocabulary.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-176`](runs/run-176/every-state/complete.txt).

### Run 177 — every retained state again, after the last parts of decision 0100

2026-12-29. The same comparison as runs 142 to 176, on the same retained dumps (Model checks run 49077509117; member digests verified against run 176's provenance), rerun by Argo (`self`) after both kernels gained two more parts of [decision 0100](../decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md): a report gives the level that each check reaches for a criterion, and the refusal of a list out of order names the list and the first file out of place.

The comparison uses none of the four files that changed. The rules that it asks for stand in `evidence.rs` and `intent.rs`, and in `evidence.js` and `intent.js`. So this run judges neither part; the kit's cases and the planted defects do. It shows that what the models describe is still decided as before.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 56 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 56, these differ from run 176: `kernel/src/host.rs`, `kernel/src/status.rs`, `kernel2/host-rules.js`, `kernel2/status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-177`](runs/run-177/every-state/complete.txt).

### Run 178 — the intent and tree models after decision 0107

2026-12-29. Three jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --only <model>`, for the intent model with `--dumps`, through the stage-0 host from branch `argo/0107-wording`. They ran on aarch64, as each job measured and the checker's own output says. Each completed and listed every case sent, and every case matched: 54 cases, 11 of them new.

In all three models an agreement belongs to a wording now, and in the intent model an amendment belongs to the agreement it was granted under ([decision 0107](../decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md)). Until then an edit ended the confirmation for good, and an amendment went on under the next wording that the owner agreed to. The rules that judge a project did neither.

- **New in the intent model:** `design_two_wordings`, `mutant_edit_ends_agreement`, `mutant_last_agreement_only`, `mutant_edit_ends_amendments`, `mutant_agreeing_again_ends_amendments`, `mutant_other_agreement_ends_amendments` and `mutant_amendment_outlives_its_wording`. The first is a design for two criteria that goes up to two amendments and two agreements. The others are planted defects.
- **New in the tree model:** `mutant_edit_ends_agreement`, `mutant_removal_ends_agreement`, `mutant_last_agreement_only` and `mutant_agreed_only_as_a_whole`, all planted defects. The tree-depth model has no new case.
- **The largest search:** `design_low_floor` of the intent model, 9,499,519 states generated and 423,630 distinct. Every design was searched to its end.
- **A new list of states:** the job of the intent model also wrote its dump model's states (`dump.cfg`), 47,466 of them, against which C37 compares both kernels. The list isn't kept here for its size. Its SHA-256 is `7e337484329bdbfabba7e00904c8f2ed43b2b555f4d3196c7a390098367e70dc`.
- **What it replaces:** run 153 for C23, C25, C28 to C30 and C33, and run 149 for C34. `run-153-intent`, `run-149-tree` and `run-149-tree-depth` are marked superseded, and so are the entries of the earlier list of states, `run-9-intent-dump` and `run-11-intent-retained-dump`.

The changes to the models, this run and this record are Argo's (`self`).

**`intent`** (28 cases; job `f8e1d02683c2448387487d937c6bd1fd`; claims C23, C25, C28, C29, C30, C33)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_three_criteria` | no-violation | no-violation | 4,390,768 / 70,551 |
| `design_two_criteria` | no-violation | no-violation | 4,936,735 / 174,258 |
| `design_two_wordings` | no-violation | no-violation | 6,737,284 / 260,037 |
| `design_low_floor` | no-violation | no-violation | 9,499,519 / 423,630 |
| `floor_blocks_weak_grantor` | no-violation | no-violation | 2,594,512 / 53,055 |
| `reach_delivered` | violation | violation of NeverDelivered | 194 / 143 |
| `reach_fulfilled` | violation | violation of NeverFulfilled | 11,348 / 1,175 |
| `reach_delivered_by_amendment` | violation | violation of NeverDeliveredByAmendment | 283 / 209 |
| `mutant_worker_can_amend` | violation | violation of OnlyOwnerAmends | 60 / 43 |
| `mutant_worker_keeps_level` | violation | violation of WorkerIsSelf | 48 / 31 |
| `mutant_below_floor_counts` | violation | violation of FloorHolds | 74 / 43 |
| `mutant_missing_is_apart` | violation | violation of DefaultIsLowest | 68 / 51 |
| `mutant_hide_level` | violation | violation of LevelShown | 74 / 43 |
| `mutant_edit_keeps_confirmation` | violation | violation of GateProvenance | 42 / 25 |
| `mutant_edit_ends_agreement` | violation | violation of AgreementStands | 495 / 377 |
| `mutant_last_agreement_only` | violation | violation of AgreementStands | 7,247 / 4,191 |
| `mutant_edit_ends_amendments` | violation | violation of AmendmentStands | 132,703 / 15,399 |
| `mutant_agreeing_again_ends_amendments` | violation | violation of AmendmentStands | 2,780 / 1,961 |
| `mutant_other_agreement_ends_amendments` | violation | violation of AmendmentStands | 153,685 / 22,981 |
| `mutant_amendment_outlives_its_wording` | violation | violation of GateProvenance | 7,324 / 4,259 |
| `mutant_draft_delivers` | violation | violation of DeliveredConfirmed | 2 / 2 |
| `mutant_unguarded_delivers` | violation | violation of DeliveredGuarded | 77 / 60 |
| `mutant_delivered_ignores_unknown` | violation | violation of DeliveredSound | 6 / 6 |
| `mutant_deferred_as_passed` | violation | violation of FulfilledSound | 13 / 11 |
| `mutant_declared_counts_in_full` | violation | violation of DeclaredIsCapped | 44 / 27 |
| `unreach_delivered_by_amendment_never_applies` | no-violation | no-violation | 4,390,768 / 70,551 |
| `unreach_delivered_hard_pass_never_seen` | no-violation | no-violation | 4,390,768 / 70,551 |
| `unreach_fulfilled_deferred_pass_never_seen` | no-violation | no-violation | 4,390,768 / 70,551 |

**`tree`** (21 cases; job `b1e6582e4389488ab733a705c4366b29`; claim C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1,907,744 / 165,888 |
| `design_floor_two` | no-violation | no-violation | 1,907,744 / 165,888 |
| `reach_delivered` | violation | violation of NeverDelivered | 3,421 / 1,337 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 11,828 / 3,063 |
| `unreach_delivered_kid_never_passes` | no-violation | no-violation | 700,448 / 73,728 |
| `unreach_delivered_floor_two_kid_never_passes` | no-violation | no-violation | 700,448 / 73,728 |
| `mutant_remove_keeps_confirmation` | violation | violation of ConfirmationMatches | 2,092 / 899 |
| `mutant_add_keeps_confirmation` | violation | violation of ConfirmationMatches | 499 / 354 |
| `mutant_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 498 / 353 |
| `mutant_edit_ends_agreement` | violation | violation of ConfirmationMatches | 4,074 / 1,494 |
| `mutant_removal_ends_agreement` | violation | violation of ConfirmationMatches | 10,131 / 2,711 |
| `mutant_last_agreement_only` | violation | violation of ConfirmationMatches | 17,178 / 4,109 |
| `mutant_agreed_only_as_a_whole` | violation | violation of ConfirmationMatches | 70,641 / 12,204 |
| `mutant_unconfirmed_delivered` | violation | violation of DeliveryMatches | 77 / 69 |
| `mutant_delivered_ignores_child` | violation | violation of DeliveryMatches | 361 / 293 |
| `mutant_soft_child_is_delivered` | violation | violation of DeliveryMatches | 2,749 / 1,116 |
| `mutant_ignores_floor` | violation | violation of DeliveryMatches | 173 / 149 |
| `mutant_floor_applied_to_each_child` | violation | violation of DeliveryMatches | 11,828 / 3,063 |
| `mutant_floor_counts_root_only` | violation | violation of DeliveryMatches | 11,828 / 3,063 |
| `mutant_count_kept_on_remove` | violation | violation of DeliveryMatches | 3,496 / 1,430 |
| `mutant_count_misses_child_edit` | violation | violation of DeliveryMatches | 16,669 / 4,459 |

**`tree-depth`** (5 cases; job `1e6c460262e24b1a80a133c1dde30778`; claim C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 552,968 / 55,296 |
| `mutant_direct_child_count` | violation | violation of DeliveryMatches | 865 / 279 |
| `mutant_grandchild_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 157 / 84 |
| `reach_delivered_soft_middle` | violation | violation of NeverDeliveredSoftMiddle | 1,545 / 421 |
| `unreach_delivered_soft_middle_never_confirmed` | no-violation | no-violation | 32,840 / 3,456 |

### Run 179 — every state again, with a new list for the intent model

2026-12-29. The same comparison as runs 142 to 177, rerun by Argo (`self`) after [decision 0107](../decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md): an agreement belongs to a wording, and an exception to its agreement. The intent model says so now, so it has another list of states, which [run 178](#run-178--the-intent-and-tree-models-after-decision-0107) wrote. The evidence model's list is the retained one of the runs before (Model checks run 49077509117; its digest verified against run 177's provenance).

The new list is shorter, 47,466 states where there were 78,894. It asks the kernels nothing new and leaves out nothing: put as questions, both lists hold the same 2,754, because several states of the model lead to the same question. Whether an intent is confirmed and which gates are in force is handed to the kernel with each state, so this comparison doesn't judge the new rule. The kit's scenarios and planted defects do.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 47,466 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 6,773, 260, 20,412 and 2,916;
- **second kernel:** 34,064, 6,773, 260, 20,412 and 2,916.

It binds what decision 0058 computes: the 56 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 56, these differ from run 177: `kernel/src/intent.rs`, `kernel/src/tree.rs`, `kernel2/intent.js`, `kernel2/tree.js`, `tools/check_states.py`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.23.0, and the checker on Python 3.12.3. The record is in [`runs/run-179`](runs/run-179/every-state/complete.txt).

### Run 180 — the steps of the intent and tree models

2026-12-30. One job with every case of both modules of steps, sent by `tools/check_models.py --batch --only goal-steps --only tree-steps` from branch `argo/0108-replays`. It ran on aarch64, as the job measured and the checker's own output says. It completed and listed every case sent, and every case matched: 17 cases.

[`GoalSteps.tla`](../replays/goal-steps/GoalSteps.tla) and [`TreeSteps.tla`](../replays/tree-steps/TreeSteps.tla) take the two models as they stand. They give each kind of step a name and work out what a report has to say in each state ([decision 0108](../decisions/0108-the-code-that-judges-a-project-is-replayed-against-our-own-models.md)). The checker wrote each list of steps beside its result.

- **Eleven lists,** each searched to its end. In each the module adds no step to its model (`NoneAdded`) and leaves none out within its bounds (`NoneMissing`), and the model's own properties hold.
- **Six slips** that are planted in the modules. The checker found each of them: a kind of step that is forgotten or never taken, a step that no model has, and a tree judged by its root alone.
- **No claim rests on this run.** The lists in [`replays/`](../replays/README.md) are made from it, and with these the second kernel's rules for projects are replayed. What the replays compare, and what they leave out, stands in the decision.

The modules, this run and this record are Argo's (`self`).

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `goal-steps/agreements` | no-violation | no-violation | 1,514 / 216 |
| `goal-steps/checks` | no-violation | no-violation | 1,459 / 162 |
| `goal-steps/exceptions` | no-violation | no-violation | 447 / 166 |
| `goal-steps/grants_apart` | no-violation | no-violation | 871 / 198 |
| `goal-steps/grants_helper` | no-violation | no-violation | 835 / 198 |
| `goal-steps/grants_self` | no-violation | no-violation | 787 / 198 |
| `goal-steps/uncounted` | no-violation | no-violation | 273 / 104 |
| `goal-steps/wordings` | no-violation | no-violation | 1,145 / 456 |
| `goal-steps/slip_forgets_the_edits` | violation | violation of NoneMissing | stopped at a first state |
| `goal-steps/slip_loses_the_edits` | violation | violation of NoneMissing | stopped at a first state |
| `goal-steps/slip_makes_a_step_up` | violation | violation of NoneAdded | stopped at a first state |
| `tree-steps/checks` | no-violation | no-violation | 1,459 / 162 |
| `tree-steps/child` | no-violation | no-violation | 481 / 150 |
| `tree-steps/gates` | no-violation | no-violation | 625 / 132 |
| `tree-steps/slip_forgets_the_child` | violation | violation of NoneMissing | stopped at a first state |
| `tree-steps/slip_forgets_what_is_below` | violation | violation of RootIsTheTree | 9 / 7 |
| `tree-steps/slip_makes_a_step_up` | violation | violation of NoneAdded | stopped at a first state |
