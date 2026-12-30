# Intents

What dodona is meant to do, in plain words. This directory is dodona used on itself while dodona is still being built: the intents are real, and their status is derived by a seed kernel and stated honestly.

The goals these intents answer to are in [goals.md](goals.md), in the person's own words; a confirming reviewer judges every criterion against them ([decision 0053](../decisions/0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md)).

Each intent has an owner, the worker whose work it judges, criteria, and for each criterion a gate ([data model](../MODEL.md#5-intent-gates-and-assurance)). Children can be worked on in parallel where they touch different things.

| Id | Intent | Parent | Status today (worked out by a seed kernel) |
|---|---|---|---|
| [0001](0001-dodona.md) | An agent can find out whether what was defined was built and delivered, and how sure that is | | open |
| [0002](0002-kernel-design-is-checked.md) | The kernel's rules are checked before any kernel is written | 0001 | draft |
| [0003](0003-a-provider-can-be-written-from-the-documents.md) | Someone outside can write a provider from the documents alone | 0001 | fulfilled |
| [0004](0004-same-answers-on-every-platform.md) | The same project gives the same answers on every platform | 0001 | fulfilled |
| [0005](0005-a-kernel-can-be-judged.md) | A kernel can be judged by something that is not a kernel | 0001 | draft |
| [0006](0006-intent-to-delivery-is-traceable.md) | The path from an intent to what was delivered can be traced and scored | 0001 | draft |

Each intent's criteria and gates were confirmed in [`records/owner.ledger`](../records/owner.ledger), by two confirming reviewers each (decision 0053), graded `helper`. Round 1 confirmed 0003, 0004 and 0006, and round 2 confirmed 0001, 0002 and 0005 ([issue 387](https://github.com/sloik/dodona/issues/387)). A confirmation covers the words, the gates, the names of the checks and what each check is, where its name doesn't say it. On 25 December the tests behind 0005/3 and 0006/2 got new planted defects, which are checks with names of their own, so 0005 and 0006 are `draft` until they are confirmed again ([issue 522](https://github.com/sloik/dodona/issues/522)). 0002 is `draft` for the same reason: the cases of the [ledger model](../spec/README.md) are new checks behind 0002/2 and 0002/3. 0002 and 0006 also rest on planted defects of dodona's models, whose names don't say what they are planted in, so their next confirmation says it for each of them ([decision 0104](../decisions/0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md)). It also says for each model that it looked at a specification and not at code ([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)). And the models of intents and trees have more cases since [decision 0107](../decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md), behind 0002/2, 0002/3 and 0006/1. 0006 has a fourth criterion since [decision 0108](../decisions/0108-the-code-that-judges-a-project-is-replayed-against-our-own-models.md). 0001 is `open` because of these three.

The [status rules](../conformance/README.md#status-scenarios) consider the intent and its descendants. `draft` means that no confirmation covers the intent as it stands now. After checking coverage and the number of hard gates, the kernel reports `open` if a descendant lacks confirmation or a hard criterion remains unmet. A hard criterion can remain unmet although all its checks have passed: the policy may ask for a higher level than it shows ([decision 0097](../decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md)). dodona's own policy asks for none.

Once those requirements are met, the kernel looks at the deferred criteria.

- `fulfilled` means that no deferred criterion remains open. A soft criterion can go unmet. In the kit, a failed soft check leaves the intent [`fulfilled` with 1 of 2 criteria met](../conformance/kernel/status/a_failing_soft_gate_leaves_the_project_passed.json).
- `delivered` means that at least one deferred criterion is open and none is overdue. A recorded delivery gives a valid schedule its start time. The kit shows an intent [`delivered` while the delivery is `unrecorded`](../conformance/kernel/status/a_schedule_covers_a_deferred_criterion_nothing_checks.json).

The observations for 0001/4 and 0001/5 are due by 2027-03-21, or the intent becomes `overdue`. 0003/3 was observed on 26 December. On every change to `main` a seed kernel derives the status from a ledger of real results, and the run's summary shows it ([how](../decisions/0026-the-first-host-and-status-are-stage-0-helpers.md)).

Each intent's criteria are kept as one line of JSON in its front matter, with the gate and the name patterns of the checks behind each, and for a deferred gate what is to be observed after delivery and within how many days; the table in the file is written from that line by `tools/intents.py --write`, and the repository checks refuse a file whose table differs or that holds anything else a reader might take for criteria.

In `checks`, a name takes letters, digits, `_`, `/`, `.` and `-`. `*` stands for any text and `?` for one character. A name with anything else is refused, and the refusal says which character it was. Write `*` in its place, for example for the `::` that many test tools put between a file and its test.

The project commands obtain intents from the Markdown provider. The provider shares its reader with `tools/intents.py`, so the command-line check and the provider apply the same rules to criteria and their displayed table. A project that only copied the provider has no `tools/intents.py`. There, `providers/intents/intents_md.py --write` writes the table, and a file with an outdated table is refused with that command. The command-line check fails when it finds no intent file at all, since then it read nothing, and its summary counts zero readable intents then, never a negative number.

Add `"not_applicable": ["specification-code"]` to a criterion that is about a specification and not about code, as criterion 1 of 0006 is. With nothing but checks of a specification behind it, a criterion shows no level. With this declaration it shows the level that they reach, once the intent is confirmed with it. The criteria table shows the declaration ([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)).

Add `"varying": {"quality/*": {"runs": 5, "agree": 4}}` to a criterion to require five runs, of which four must agree, for every obligation matched by `quality/*`. List the same pattern in `checks`. Each varying pattern must match an obligation, and overlapping varying patterns must agree on both counts for every shared obligation. The criteria table shows the counts. Owner confirmation includes the matched obligation, its binding and the counts in the baseline.

Add `"scopes": {"dodona": ["conformance/x.test.js*"], "dodona-trace": ["out/trace/conformance/x.test.js*"]}` to a criterion whose check is staged at a different path in another project configuration. Each key is a project name. Each scope lists distinct patterns from `checks`, and every pattern in `checks` must belong to a scope. The criteria table shows each scope with its patterns. The provider repeats the scopes and names, on each link, the patterns it matched. Both kernels credit only the scope of the project they judge, doubt a project no scope names or an active pattern that matches nothing, and bind the project and its scopes into the confirmation baseline ([decision 0048](../decisions/0048-confirmations-bind-to-the-project-that-resolves-checks.md)). Intents 0002 to 0005 declare scopes for their paired checks, and the confirmation preview reads them ([records](../records/README.md)).

The condition and limit of a dated observation enter the baseline the owner confirms. A result from a linked check leaves the dated observation open. The deadline runs from the first recorded owner delivery that matches the current confirmation.

An attached child can be fulfilled with one hard gate in its subtree. Promoting it makes it a root, with the full policy floor. The status report names the root and shows the count against that floor. The child's own confirmation and check identities still match if only the parent link changed. [Tree floor decision](../decisions/0030-the-hard-gate-floor-is-counted-over-the-tree.md).

The project intent schema describes the decoded front matter and refers to the criterion schema for the JSON list. Write touched paths as indented items under `touches:`. The reader uses the same list for the provider output and refuses an inline value or list items under any other field. The Markdown reader also checks plain text, number spelling, repeated keys, unique criterion IDs and agreement with the displayed table. The provider's `intent.index` result uses a separate wire schema. [Project intent schema](../protocol/project-intent.schema.json), [Criterion schema](../protocol/project-intent-criteria.schema.json), [Protocol messages](../protocol/messages.schema.json).

Each intent has an issue where work on it is discussed: [0001](https://github.com/sloik/dodona/issues/3), [0002](https://github.com/sloik/dodona/issues/4), [0003](https://github.com/sloik/dodona/issues/5), [0004](https://github.com/sloik/dodona/issues/6), [0005](https://github.com/sloik/dodona/issues/7), [0006](https://github.com/sloik/dodona/issues/8). Current pieces of work carry the [`step` label](https://github.com/sloik/dodona/issues?q=is%3Aissue+label%3Astep).

## Status report evidence for intent 0001

The Stage-0 ledger status uses the policy file from the exact selected reference commit when it can read it. Its JSON `policy_comparison` names the SHA-256 identity of the bytes used, the working file identity and the reference commit and file identity. The working file comparison is byte-for-byte and reports `same`, `differs` or `unavailable`. When the reference cannot be read, the command identifies the working file as the policy used and reports the comparison as unavailable.

In one hosted Linux replay, native Rust status and the pinned JavaScript report judge produced the same final report from the original completed ledger with 304 intact entries. All six intents were `draft` with shown level `none`. The project and all 121 obligations were `unknown`. The retained ZIP for artifact `14716281818` has SHA-256 `679000c44b2b1520c945b9cecc587fd634cd95427843322246541eaaeab11b0e`. [Status source](https://github.com/sloik/dodona/commit/3da9675066aa15fa8ac2ee11817d675d2be2007d) · [Replay proof](https://github.com/sloik/dodona/commit/e9ff9697ee6049e9533728dcdc8f492dc75c3216) · [Completed replay job](https://github.com/sloik/dodona/actions/runs/44925244772/job/136909783778) · [Replay archive](https://github.com/sloik/dodona/actions/runs/44925244772/artifacts/14716281818).

The earlier main run used stage-0 Python assembly and the Rust `scenario` command. It counted 121 `passed` obligations on that run's original inputs. [Historical main run](https://github.com/sloik/dodona/actions/runs/44626497885) · [Historical archive](https://github.com/sloik/dodona/actions/runs/44626497885/artifacts/14582487546).

## Conformance evidence for intent 0005

On main `1f9a80b`, the reference host and both native kernels matched all 22
session cases on macOS, Linux and Windows. The session inventory contains 17
expected errors and five success controls. Each host matched all 140 checker
cases on macOS and Linux and all 137 applicable cases on Windows. The three
Windows exclusions are declared in the checker case inventory. Each executed
case completed, including the expected refusals and error verdicts.
[Repository run](https://github.com/sloik/dodona/actions/runs/46619997109)

The same run rejected all 282 Rust plants and 326 JavaScript plants. All 16
shards finished, and every caught name matched the corresponding manifest.
The conformance index now names witnesses for 82 of 82 modelled defects. Five liveness defects use named project-run or restart cases in both native kernels. The planner scenario checks which staged bytes a test receives when two compiler keys have results for the same source. The expanded mutation inventory awaits hosted results.
[Rust aggregate](https://github.com/sloik/dodona/actions/runs/46619997109/job/142572705360) ·
[JavaScript aggregate](https://github.com/sloik/dodona/actions/runs/46619997109/job/142573228783)

The dedicated evidence report reads the checkout's intent definitions and policy. Criterion 1 links a named catch in each native kernel to every modeled defect. Criterion 3 checks the complete source-bound mutation receipts, including their caught fractions. Criterion 2 checks every named provider outcome and the declared skips from all three platforms. Since [PR 185](https://github.com/sloik/dodona/pull/185), the protected combined trace also stages these checks under `out/mutation-evidence/` and runs all three criteria of intent 0005 on one revision.

## Platform vector evidence for intent 0004

At main `526267c`, the Rust and JavaScript kernels each matched all 25
canonical encoding vectors and 71 path vectors, with zero unfinished cases
on every platform. The four vector steps ran in the macOS and Linux full jobs
and in the separate Windows kernel job. This Windows result precedes intent
delivery.
[macOS](https://github.com/sloik/dodona/actions/runs/47040792729/job/144028324738) ·
[Linux](https://github.com/sloik/dodona/actions/runs/47040792729/job/144028324670) ·
[Windows kernel](https://github.com/sloik/dodona/actions/runs/47040792729/job/144028324630)

The native platform evidence project runs three sampled checks. One reads both
committed vector catalogues. One verifies the four source-bound receipts from
each of Linux and macOS, and one the four from the Windows kernel job, so
criterion 3 cannot pass on the Linux and macOS receipts. All three criteria
are hard: the Windows receipts exist on every run, so nothing about them
waits for delivery. The pull request count is a preview. The protected push
retains the native run and status, ledger, trace and captured checks.

The text status report lists self-graded grants first and says which grants count. The text view escapes control characters in ticket and actor labels. It shows whether the required confirmation and matching acts verify independence.

## Read the protected combined trace

The combined trace counts the three hard platform-vector criteria of intent
0004. Its separate ledger records checks against the Linux, macOS and Windows
receipts from the same protected run. The two native readers must count all
three from the same obligation preimages.

The combined trace includes fresh claim samples for intent 0002 criteria 1 and 2. Criterion 2 checks that each modelled claim names a planted-defect case of its own property. Its source manifest identifies the staged copies of the claim inventory, named scenarios, model inputs and model case lists. Both readers must count each result from the same preimage. Criterion 2 also links the planted-defect model cases from the model ledger. The claim defects check fails today for C5 and C28, so neither project counts the claim samples until those claims have planted defects.

The `intent-trace-evidence-<sha>` artifact reports the protected model evidence,
the sampled self-status result for criterion 0001/2, and the sampled trace
checks and the replays for intent 0006 together. The trace reconstructs the sealed inputs
from the successful Model run for the same revision. Both native kernels
must agree on the combined report and reproduce the self-status obligation
with its original preimage. Missing or mismatched inputs stop publication.
The artifact's `inputs.json` identifies the revision, the ledgers read to
derive `status.json`, and both producer run identities bound to that revision.

## Find criteria without current evidence

Run `python3 tools/status.py --from-native-report STATUS.json` on a completed native status or run report from either kernel. The compact JSON preserves the project status, policy source, any native policy comparison and doubts. The top-level `criteria_not_shown` lists all effective criteria without supporting evidence as `{"intent": "…", "criterion": "…"}` pairs, ordered by intent and criterion ID. A fully shown project has an empty list. Add `--unshown-only` to emit a JSON object containing just the top-level list. Each intent in the full readout also lists its own criterion IDs. The readout shows the current wording, reported evidence level, check verdicts, sample progress and observation schedule where available. Where a criterion has conformance checks, `conformance` names each of them with the level that it reaches for the criterion, its methods and the files of its specification, because that level says only how the code compares with those files. It names no method for a check that reaches nothing, nor for one whose level comes from a result that names none ([decision 0100](../decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md), rule 9). Where the report says that a tool was not given to any check, `not_given` repeats it word for word: a check that needs this tool has no result ([decision 0092](../decisions/0092-a-tool-in-a-version-that-was-ruled-out-is-not-given-to-a-check.md)).

An ordinary criterion needs current passing results for every effective check link, and, where the policy's non-vacuity minimum is on, each such check shown able to fail by a passed planted defect (decision 0055 rule 4); a passed check that is not shown leaves the criterion not met and at level `none`, so it is listed. So does a passed check whose runs had less isolation than the policy's minimum ([decision 0094](../decisions/0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md)). The ledger view of `tools/status.py` carries each obligation's `defect_of` and the policy's `minimum.non_vacuity` and `minimum.isolation` into the scenario it judges, so it holds a criterion back the same way the native commands do. It doesn't say which check that is: `tools/use.py` does, and so does `tools/status.py --from-native-report`. A criterion can also have all it needs and still show less than the policy's `minimum.shown` asks of its gate ([decision 0097](../decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md)). It isn't met either, so it is listed, and `below_minimum` says beside it which checks reach too little and which rules allow no more. The readout works out from the checks, the rules and the policy what a report has to say about the level of each criterion, what its checks reach and `below_minimum`. It refuses a report that says something else, and one whose headline, score or status doesn't fit these levels. A report from before `check_levels` is only held against the most that the rules allow. It takes the rest at the report's word, such as the counts for each gate, the single samples and the times of an observation. The ledger view hands that minimum on too. It names the conformance checks behind a level as the readout does, in its table and with `--json`, and reports nothing if the kernel doesn't say what each check reaches while such checks are there. It reports nothing at all where a constraint rules out a tool that the site pins, because its keys hold every pinned tool. A varying link uses its assigned sample verdict. A dated deferred criterion uses its observation record. Earlier reports may omit criterion levels. Read child intents separately when their scores contribute to a parent's total. [Output-only trial evidence](../docs/reviews/2026-12-06-output-only-criteria.md).

Criterion 2 of intent 0001 links the self-status obligation. The test reads both kernels' reports of the sealed model ledger and checks that every intent from the protected checkout has a derived status. The combined report awards credit after the kernel records that check. Draft intents can meet this criterion because the test measures whether their status was derived.
