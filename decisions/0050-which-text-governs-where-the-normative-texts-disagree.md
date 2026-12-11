---
id: "0050"
title: Which text governs where the normative texts disagree
status: proposed
date: 2026-12-11
governs:
  - MODEL.md
  - ARCHITECTURE.md
  - README.md
  - conformance/README.md
  - protocol/policy.schema.json
  - protocol/status.schema.json
  - protocol/evidence-record.schema.json
  - protocol/project-evidence.schema.json
  - protocol/project-intent-criteria.schema.json
  - AGENTS.md
  - decisions/0011-self-hosting-through-a-verified-seed.md
  - decisions/0024-separation-is-graded-not-enforced.md
supersedes: []
---

# 0050. Which text governs where the normative texts disagree

## Context

An audit of `main` found eleven places where two texts state one rule differently ([issue #226](https://github.com/sloik/dodona/issues/226)). The project owner delegated the rulings, under four principles:

- **P1.** Where the conformance kit and both kernels agree and a prose text (MODEL.md, README.md, ARCHITECTURE.md) says otherwise, the kit is the rule and the prose is corrected to it. The exception: where the kit lets something count as passed, met, fulfilled or delivered that the prose would have refused, the row is not ruled for the kit. It stays open until a scenario decides it.
- **P2.** Where two decision records disagree, the later owner direction governs. The older record is not edited.
- **P3.** Where a schema and the kit disagree, this record says which one a kernel follows today. The schema change is follow-up work, done with vectors.
- **P4.** AGENTS.md rule 5 is about the tools, languages and formats a project is checked with. An operating-system facility a kernel uses to end a process tree is platform code.

Line numbers below are those of the tree this record was written on. Every reading below, of the texts, the kit and the kernels' sources, was done by the agent that drafted this record. Its grade is `self`. Nothing here was run. Where a ruling says what a kernel does, it rests on reading its source and on the kit scenario named. It does not rest on a run.

## Decision

Each row gives the two texts, what the kit and the kernels do, the ruling, and the consequence. A row marked **open** is not ruled.

### 1. Which obligations a required intent makes required: open

- MODEL.md:100: "`passed` | Policy requires at least one obligation, and every required obligation is `passed` on every platform it is required on". MODEL.md:101: "`failed` | At least one required obligation is `failed` or `conflict`".
- protocol/policy.schema.json:34, `required.intents`: "Intents whose obligations, over all descendants, must be passed, and which must be delivered."
- conformance/README.md:335: "A `failed` or `conflict` obligation behind any hard criterion in a required subtree makes the project `failed`. Otherwise every required intent must be `delivered` or `fulfilled` for the project to be `passed`."

**The kit and the kernels.** Both kernels follow the kit: kernel/src/status.rs:620-643 (`hard_failure`, `project`), and `projectStatus` from kernel2/status.js:563. The kit expects `passed` for a required intent whose deferred check has failed: `status/uncovered_comes_first_and_soft_criteria_are_scored` says "A failed deferred check leaves the intent delivered and the project passed".

**Ruling: open.** Under the policy schema, and under MODEL.md §4 if every obligation behind a required intent is a required obligation, that project is not passed. The kit counts it as passed. That is P1's exception, so the row is not ruled for the kit. Two scenarios would decide it. The first is the existing one, kept or changed. The second is a status scenario that does not exist yet: a required intent whose hard criteria pass and whose one soft criterion has a `failed` obligation, with the project status the owner expects.

**Consequence.** No text is changed. Follow-up: the owner decides the expected project status of those two scenarios. MODEL.md §4 and policy.schema.json:34 are then corrected, or the kit is.

### 2. The level of a passed obligation: ruled for the shown level; the rank rule has no scenario

- MODEL.md:89, of `strength`: "A status reports the weakest rank among the records it rests on". protocol/policy.schema.json:63 says the same: "A status reports the weakest rank among its records."
- conformance/README.md:329, of `shown`: "An obligation that is `passed` has the strongest level among the records that count for it; any other obligation has `none`. A criterion has the weakest level among its obligations".

**Two fields, not one.** MODEL.md:89 is about the `strength` rank a provider reports. The kit is about the `level` an evidence record states, on the assurance scale (conformance/README.md:329). The native record carries both (protocol/project-evidence.schema.json). The kernels aggregate `level`: kernel/src/status.rs:249-258 and kernel2/status.js:175-185, 224-226. Neither kernel's project report carries a rank for an obligation (protocol/project-status.schema.json, `$defs/obligation`: `status`, `reason`, `unsupported_reason`). So the two sentences do not contradict each other directly. What the kit fixes is the level.

**The level, at two levels.** These are two rules at two levels, not one rule stated twice. Records of one obligation: the kit takes the strongest level. kernel/src/status.rs:252-258 (`obligation_level`, `levels.max()`) and kernel2/status.js:224-226 (`strongestOf`) do the same. Obligations of one criterion, and criteria of one intent: the kit takes the weakest. kernel/src/status.rs:260-273 and kernel2/status.js:441-453 do the same. The kit expects this in `status/the_headline_shows_the_weakest_link`: "Two passing records for the same inputs show the stronger."

Taking the strongest is the more generous reading. Today no rule turns a level into passed, met or delivered. A criterion is met when every obligation is `passed`, whatever its level (conformance/README.md:327). A policy minimum on strength or level is not applied by either kernel: the native policy input holds only `required`, `min_hard_gates`, `floors` and `not_applied` (conformance/README.md:460; tools/policy_input.py:25-28). The native commands then list it in `policy_not_applied`, and the project is `unknown`, not `passed` (conformance/README.md:456; kernel/src/project_status.rs:2373, 2404-2408). So P1's exception does not apply today.

**Ruling.** For the shown level, the kit governs. The sentence true at both levels is: *a `passed` obligation shows the strongest level among the records that count for it, because each of them is a complete pass for the same key; any other obligation shows `none`; a criterion shows the weakest level among its obligations, and an intent the weakest among its criteria.* The rank rule of MODEL.md:89 stays as written. No scenario judges it, so it is not ruled here.

**Consequence.** MODEL.md §5 states the level sentence. MODEL.md:89 says that no scenario judges the rank rule yet. Follow-up: a scenario fixes how an obligation whose records state different ranks reports its rank, before any kernel reports one. Before any kernel applies a level or strength minimum to delivery, a scenario fixes which level or rank the minimum is compared with. If it is compared with the strongest record, this row must be decided again.

### 3. A status without a strength: ruled

- protocol/status.schema.json:258-286: a status other than `unknown` requires `strength`, `non_vacuous`, `isolation` and `trusted_base`.
- protocol/evidence-record.schema.json:264, of `strength`: "Required for records of checks and of conformance. A build record has none: building shows nothing about correctness."

**The kit and the kernels.** Neither kernel writes `status.schema.json` objects. conformance/README.md:574 says both schemas are the target "and nothing validates a kernel's output against them yet". Neither kernel builds anything, so no build obligation exists. As written, a build or reproducibility obligation can have no valid status object.

**Ruling.** The evidence-record schema governs: a build record has no strength. A status may not lend a build a strength it does not have.

**Consequence.** No text is changed now. Follow-up: protocol/status.schema.json no longer requires `strength` for build and reproducibility obligations. The change is made with vectors.

### 4. The order of intent statuses: ruled, except for `overdue`

- README.md:128, in the state diagram: "delivered --> fulfilled: every deferred gate closed". MODEL.md:125-135 lists the statuses and states no order.
- conformance/README.md:312-319: "Read these rules in order", from `draft` through `uncovered`, `unguarded`, `open` and `delivered` to `fulfilled`. conformance/README.md:113: "An intent with no deferred gate is therefore fulfilled as soon as it is delivered."

**The kit and the kernels.** Both kernels use the order draft, uncovered, unguarded, open, overdue, delivered, fulfilled (kernel/src/status.rs:685-700; kernel2/status.js:553-560). The kit fixes the first part in `status/uncovered_comes_first_and_soft_criteria_are_scored` and the second in `intent/nothing_deferred_is_fulfilled_at_once`. The kit's ordered list has no `overdue` line. No status scenario found while drafting this record puts an intent where `open` and `overdue` both apply. None of this lets anything count that MODEL.md would refuse: with no deferred gate, "every deferred gate closed" holds.

**Ruling.** The kit's order governs where the kit fixes it. Where `overdue` sits is open.

**Consequence.** MODEL.md §5 states the order, and that an intent with no deferred gate is fulfilled once delivered. The README state diagram gains the step from `open` to `fulfilled`. Follow-up: a status scenario in which a delivered intent with an overdue gate also has a hard gate that is no longer passed. Follow-up: the kit README's ordered list names `overdue`.

### 5. Whether a deterministic tool is a make: ruled

- decisions/0024:36, the `cross-make` row: "the checker is a different make from the worker: another model family or vendor, or a deterministic tool".
- decisions/0024:60: "A script or other deterministic tool is not a make: its result is evidence, graded on the evidence scale". MODEL.md:187: "A script is not a make".

**The kit and the kernels.** The kernels grade `cross-make` from the makes recorded for the actor and the worker and policy's list of makes (conformance/README.md:250). They cannot tell a model from a script. The reference harness records whatever make its caller passes (tools/harness.py:111-114). The kit's harness case grades `conformance/harness/checker_reads.py`, a script, as `cross-make` under a model make passed for it (conformance/README.md:547). That case is a stand-in for a model checker. It does not make a script a make.

**Ruling.** This is one record against itself, so P2 does not apply as written. The specific rule governs: 0024:60, which MODEL.md:187 and README.md:149 repeat. A deterministic tool is not a make. Its result is evidence, graded on the evidence scale. The words "or a deterministic tool" in 0024:36 do not apply. This is the stricter reading, so it cannot let anything count that the other would refuse.

**Consequence.** No prose file needs a change. Decision 0024 is not edited. Follow-up: a harness or act scenario in which the checker is recorded as a deterministic tool and the grade stops below `cross-make`.

### 6. The default floor for confirming criteria: open

- decisions/0024:77: "A sensible default ... confirming criteria needs `helper`".
- protocol/policy.schema.json:204: "Left out for a kind: the sensible default of decision 0024, which is apart for grant-amendment and change-policy, helper for close-deferred, and self for the other two". tools/policy_input.py:23 gives no default for `confirm-baseline`.
- conformance/README.md:300: "A floor that policy does not give is `self`."

**The kit and the kernels.** With no floor given, both kernels let a confirmation at `self` count (kernel/src/status.rs:240-246; kernel2/status.js:303, 362). The intent then leaves `draft` and can become `delivered`. dodona's own policy.toml sets `confirm-baseline` to `helper`, so this repository is not affected.

**Ruling: open.** Under 0024:77 such an intent stays a `draft`. The kit lets it count. That is P1's exception, and the schema's sentence misstates the decision it cites. A status scenario would decide it: a policy with no `confirm-baseline` floor, and a confirmation whose actor is the intent's worker, so that it grades `self`. Decision 0024 expects `draft`. The kit today gives a confirmed intent.

**Consequence.** No text is changed. Follow-up: the owner decides that scenario's expected status. policy.schema.json:204 is then corrected, or the kit and both kernels are.

### 7. What a record carries: ruled

- ARCHITECTURE.md:133: "Every record, including every pass, also carries the exit status and the digest of the raw output it was derived from". ARCHITECTURE.md:165: "Every record states the isolation level its providers and tools ran under".
- protocol/project-evidence.schema.json, the record the native `run` writes: it requires `obligation`, `preimage`, `core_key`, `platform`, `verdict`, `writer`, `strength` and `level`, allows `runs`, and has no `exit_status` and no `isolation`. Each item of `runs` holds the digest of the executor's report, which contains the exit status, and an optional digest of the captured output.

**The kit and the kernels.** Both kernels write the native record, and the kit judges it (conformance/README.md:486; docs/writing-a-provider.md names the schema). conformance/README.md:574 says the richer evidence-record schema is the target. Nothing passes because the fields are missing. A policy isolation minimum is not applied, so it is listed in `policy_not_applied` and the project is `unknown` (row 2).

**Ruling.** The kit and the native schema govern what a record carries today. ARCHITECTURE.md keeps the design, and says what is built.

**Consequence.** ARCHITECTURE.md §5 and §7 say that the native record carries no exit status of its own, only a digest of each executor report, that its runs and output digest are optional, and that it does not carry the isolation level. Follow-up: the native record carries `exit_status`, the output digest and `isolation`, with kit cases.

### 8. A hard-gate minimum of zero: ruled

- protocol/policy.schema.json:96-100, `min_hard`: `"minimum": 0`.
- conformance/README.md:110: "`min_hard_gates` is at least 1. A lower value is treated as 1." conformance/README.md:468 says the same for the native commands.

**The kit and the kernels.** Both kernels read a lower value as 1 (kernel/src/status.rs:752; kernel2/intent.js:39, kernel2/status.js:606, kernel2/project-status.js:996). This is the stricter reading.

**Ruling.** Under P3, a kernel follows the kit today: a value below 1 is read as 1.

**Consequence.** No text is changed now. Follow-up: policy.schema.json either sets `"minimum": 1` or says that a lower value is read as 1, with vectors.

### 9. Names of tools in a kernel: ruled, as a recorded deviation

- AGENTS.md:11, rule 5: "**Name no tool in the kernel.** Tools, languages and formats live in providers and in configuration." ARCHITECTURE.md:43: "The **kernel** is small and has no knowledge of any language or tool."
- conformance/README.md:463: the files a binding claims are those "with no path segment `.git`".

**The kit and the kernels.** Both kernels skip a `.git` segment (kernel/src/project_status.rs:727; kernel2/project-status.js:340). kernel2 ends a process tree on Windows with `powershell.exe` and `taskkill` (kernel2/processes.js:64, 131).

**Ruling.** Rule 5 is about the tools, languages and formats a project is checked with. An operating-system facility a kernel uses to end a process tree is platform code. It is allowed in a kernel's platform layer, and `powershell.exe` and `taskkill` are not a breach of rule 5. Skipping `.git` is different: it names the directory of one version-control tool in the kit and in both kernels. This is a deviation from rule 5, recorded here. It is not compliance. The skip stays required until the names to ignore come from configuration.

**Consequence.** ARCHITECTURE.md §2 names the deviation next to its statement that the kernel knows no tool. Follow-up: the names a kernel ignores when it lists a project's files come from configuration. The kit then drops the fixed `.git`.

### 10. A deferred criterion with no condition and no limit: open

- MODEL.md:123: "A deferred gate is closed by an observation, graded for separation like any other act."
- conformance/README.md:318-319: an intent is `delivered` "if a deferred criterion in the subtree is still open", and `fulfilled` otherwise. conformance/README.md:558 gives the stricter rule only "For a deferred criterion with an authored condition or limit".

**What admits such a criterion.** The intent schema does not: protocol/project-intent-criteria.schema.json:83-92 requires `condition` and `limit_days` for a deferred criterion. The reference intent provider refuses one without them (providers/intents/intents_md.py:170-174). The kit's status scenarios admit one. The native readers of both kernels refuse `condition` or `limit_days` on a criterion that is not deferred (kernel/src/project_status.rs:1697-1701; kernel2/project-status.js:707-708). From that reading, they do not refuse a deferred criterion that lacks both. This was read, not run.

**The kit and the kernels.** For such a criterion, an ordinary passing check closes the gate and the intent becomes `fulfilled`. The kit expects this in `status/confirmed_and_shown_is_delivered_then_fulfilled` and `intent/deferred_gate_blocks_fulfilled`.

**Ruling: open.** MODEL.md would keep the gate open until an observation. The kit counts the intent as fulfilled. That is P1's exception. Two cases would decide it. The first is a native status case in which an intent provider answers a deferred criterion with neither `condition` nor `limit_days`: the kernel refuses the answer, or keeps the gate open. The second is the owner's expected status for the two scenarios above.

**Consequence.** No text is changed. Follow-up: those two cases, and then MODEL.md §5 or the kit corrected to the owner's answer.

### 11. What makes a second kernel independent: ruled

- decisions/0011:25 (2026-11-17): "A second kernel helps only as far as it is independent: different language, libraries and authors, and different model families where agents write them." ARCHITECTURE.md:184 says the same.
- decisions/0024:79, owner direction of 2026-11-18: "Independence means a fresh context ... A different make of model is not a must." README.md:194: "A different make of model is not required."

**Ruling.** Under P2, the later owner direction governs: 0024:79. A second kernel helps as far as its authors worked in a fresh context, without sight of each other's work. A different make of model is not required; a project may ask for one. Decision 0011 is not edited. Its words "and different model families where agents write them" are governed by 0024:79.

**Consequence.** ARCHITECTURE.md:184 is corrected to the fresh-context rule.

## Consequences

Edited in this change: MODEL.md §4 and §5 (row 2) and §5 (row 4); README.md's state diagram (row 4); ARCHITECTURE.md §2 (row 9), §5 and §7 (row 7) and §8 (row 11); the index in decisions/README.md, and the README's count of decisions.

Follow-up, each fit to become an issue:

- Decide the project status when a required intent is delivered while a soft or deferred obligation behind it has failed, and fix it with a status scenario (row 1).
- Fix with a scenario how an obligation whose records state different ranks reports its rank, before any kernel reports one (row 2).
- Fix with a scenario which level or rank a level or strength minimum is compared with, before any kernel applies one (row 2).
- Stop requiring `strength` in status.schema.json for build and reproducibility obligations, with vectors (row 3).
- Add a status scenario in which `open` and `overdue` both apply, and name `overdue` in the kit's ordered list (row 4).
- Add a scenario in which a checker recorded as a deterministic tool is graded below `cross-make` (row 5).
- Decide the default `confirm-baseline` floor with a status scenario, and correct policy.schema.json:204 or the kernels (row 6).
- Make the native evidence record carry `exit_status`, the output digest and `isolation`, with kit cases (row 7).
- Make policy.schema.json's `min_hard` say a value below 1 is read as 1, with vectors (row 8).
- Take the names a kernel skips when listing a project's files from configuration, and drop the fixed `.git` from the kit (row 9).
- Decide what a kernel does with a deferred criterion that has no condition and no limit, with a native status case (row 10).

Two more disagreements were found while drafting this record. They are not among the eleven rows and are not ruled here:

- The default floor for `close-deferred`. conformance/README.md:300 and :468 say a floor policy does not give is `self`. Both kernels use `helper` for `close-deferred` (kernel/src/status.rs:240-246; kernel2/status.js:50), as does tools/policy_input.py:23.
- The default floor for `grant-amendment`. tools/policy_input.py:23 gives `apart` for the native commands. In status scenarios, kernel2/status.js:304 and :460 read a missing floor as `self`.

## What would show this wrong

A ruled row whose kit scenario or kernel source, read again, does not say what this record says. A row ruled for the kit in which the kit lets something count as passed, met, fulfilled or delivered that the corrected prose refuses. An open row that a later scenario settles against the reading given here, while the prose this record changed already says the opposite. A rule 5 deviation other than the `.git` skip found in a kernel and not recorded.
