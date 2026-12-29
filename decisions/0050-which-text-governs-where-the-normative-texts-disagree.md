---
id: "0050"
title: Which text governs where the normative texts disagree
status: accepted
date: 2026-12-23
governs:
  - MODEL.md
  - protocol/messages.schema.json
  - decisions/0006-evidence-key-and-trusted-base.md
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

An audit of `main` found eleven places where two texts state one rule differently ([issue #226](https://github.com/sloik/dodona/issues/226)). The project owner delegated the rulings, under four principles. They say how these rows were ruled and are not a standing rule for later disagreements; a later record may give one as its own reason, as decision 0055 does.

- **P1.** Where the conformance kit and both kernels agree and a prose text (MODEL.md, README.md, ARCHITECTURE.md) says otherwise, the kit is the rule and the prose is corrected to it. The exception: where the kit lets something count as passed, met, fulfilled or delivered that the prose would have refused, the row is not ruled for the kit on this principle alone. It stays open until a scenario decides it, or it is ruled for the stricter reading and is not in force until the kit has the scenario. Row 1's soft half is ruled for the kit on decision 0018, not on this principle.
- **P2.** Where two decision records disagree, the later owner direction governs. The older record is not edited.
- **P3.** Where a schema and the kit disagree, this record says which one a kernel follows today. The schema change is follow-up work, done with vectors.
- **P4.** AGENTS.md rule 5 is about the tools, languages and formats a project is checked with. An operating-system facility a kernel uses to end a process tree is platform code. (This principle decides only row 9's process-tree half, which is proposed and not in force; see that row.)

Line numbers, counts and statements of what the kit and the kernels do today are those of the tree this record was first written on, just before commit f8080070 (2026-12-11). What was added later is as of its own commit: the rulings and counts of rows 1, 6 and 10 are from 6b08302c, row 10's account of the native readers from 9b7af4de (both 2026-12-12), and row 12 from 612b69c2 (2026-12-13). None of them is kept up to date. Where an accepted record has since changed a rule a row describes, the row says so. Every reading below, of the texts, the kit and the kernels' sources, was done by the agent that drafted this record. Its grade is `self`. Nothing here was run. Where a ruling says what a kernel does, it rests on reading its source and on the kit scenario named. It does not rest on a run.

## Decision

Each row gives the two texts, what the kit and the kernels do, the ruling, and the consequence. A row marked **open** is not ruled.

### 1. Which obligations a required intent makes required: ruled against the kit, not yet in force

- MODEL.md:100: "`passed` | Policy requires at least one obligation, and every required obligation is `passed` on every platform it is required on". MODEL.md:101: "`failed` | At least one required obligation is `failed` or `conflict`".
- protocol/policy.schema.json:34, `required.intents`: "Intents whose obligations, over all descendants, must be passed, and which must be delivered."
- conformance/README.md:335: "A `failed` or `conflict` obligation behind any hard criterion in a required subtree makes the project `failed`. Otherwise every required intent must be `delivered` or `fulfilled` for the project to be `passed`."

**The kit and the kernels.** Both kernels follow the kit: kernel/src/status.rs:620-643 (`hard_failure`, `project`), and `projectStatus` from kernel2/status.js:563. The kit expects `passed` for a required intent whose deferred check has failed: `status/uncovered_comes_first_and_soft_criteria_are_scored` says "A failed deferred check leaves the intent delivered and the project passed".

**Ruling (2026-12-11).** A `failed` or `conflict` obligation behind a hard or a deferred criterion in a required subtree makes the project `failed`. One behind a soft criterion does not change the project's status; it lowers the intent's score and level, as now. A soft or deferred obligation that has not run holds nothing back. It goes against what the kit expects today, so it is not in force: both kernels and the kit stay as they are until this record is accepted and the kit is changed, with planted defects, in a later change.

The reasons, each read from the repository:

- Decision 0005 says of one obligation's records that "A pass never outranks a recorded failure"; this applies the same idea to a project. Today a deferred gate that runs out of time takes `passed` away from the project, because the intent is `overdue`, and a deferred check that has failed does not. A deferred criterion is a requirement that cannot be shown before delivery. It is not a requirement that may be false.
- Decision 0018, whose title is the owner's direction, says a soft gate "lowers the stated assurance when it does not pass, and does not block delivery", and README.md calls soft gates "Useful signals that should not stop work". A soft check that fails was foreseen, and it is not to stop the work. A project that reads `failed` stops it.
- No model and no checked claim in spec/CLAIMS.md is about project status, so no model changes.

**Which status this is.** The ruling is about the status the status rules give: `project.status` in a status scenario and `status.project` in the native report. The native `project_status` adds what could hide a failure. When an unresolved deferred gate makes it `unknown` is [decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 5, and the ruling leaves that as it is.

**What would reverse the soft half.** Evidence that agents acting on a report take `passed` to mean that no check behind a required intent has failed. The answer is then a status of its own for that project, not `failed`.

**Consequence.** No text, scenario or kernel is changed here. When the ruling comes into force: `status/uncovered_comes_first_and_soft_criteria_are_scored` and `status/a_failing_hard_gate_fails_the_project` expect `failed` where a deferred check has failed; new scenarios fix a failed soft check under a passed project and a failed check behind a dated deferred gate; MODEL.md §4, ARCHITECTURE.md §5, policy.schema.json's `required.intents` and conformance/README.md's project rule say the same thing. Three native cases about sampling carry a failed record under a passed project; whether any sits behind a deferred criterion was not examined. The rule reads the obligation's own status, also behind a scheduled criterion, where the kernels today replace it with `passed` or `unknown`. Not ruled here: what the project shows when the failure was recorded before delivery, and when an observation has since closed the gate. A status scenario fixes each before this ruling comes into force. Rows 1 and 10 are designed and landed together.

### 2. The level of a passed obligation: ruled for the shown level; the rank rule has no scenario

- MODEL.md:89, of `strength`: "A status reports the weakest rank among the records it rests on". protocol/policy.schema.json:63 says the same: "A status reports the weakest rank among its records."
- conformance/README.md:329, of `shown`: "An obligation that is `passed` has the strongest level among the records that count for it; any other obligation has `none`. A criterion has the weakest level among its obligations".

**Two fields, not one.** MODEL.md:89 is about the `strength` rank a provider reports. The kit is about the `level` an evidence record states, on the assurance scale (conformance/README.md:329). The native record carries both (protocol/project-evidence.schema.json). The kernels aggregate `level`: kernel/src/status.rs:249-258 and kernel2/status.js:175-185, 224-226. Neither kernel's project report carries a rank for an obligation (protocol/project-status.schema.json, `$defs/obligation`: `status`, `reason`, `unsupported_reason`). So the two sentences do not contradict each other directly. What the kit fixes is the level.

**The level, at two levels.** These are two rules at two levels, not one rule stated twice. Records of one obligation: the kit takes the strongest level. kernel/src/status.rs:252-258 (`obligation_level`, `levels.max()`) and kernel2/status.js:224-226 (`strongestOf`) do the same. Obligations of one criterion, and criteria of one intent: the kit takes the weakest. kernel/src/status.rs:260-273 and kernel2/status.js:441-453 do the same. The kit expects this in `status/the_headline_shows_the_weakest_link`: "Two passing records for the same inputs show the stronger."

Taking the strongest is the more generous reading. Today no rule turns a level into passed, met or delivered. A criterion is met when every obligation counts as passed for it (decision 0055 rule 4: `passed`, and shown able to fail where policy asks for that), whatever its level. A policy minimum on strength or level is not applied by either kernel: the native policy input holds no strength or level minimum (conformance/README.md:460; tools/policy_input.py, `APPLIED`). The native commands then list it in `policy_not_applied`, and the project is `unknown`, not `passed` (conformance/README.md:456; kernel/src/project_status.rs:2373, 2404-2408). So P1's exception does not apply today.

**Ruling.** For the shown level, the kit governs. The sentence true at both levels is: *an obligation that counts as passed for the criterion shows the strongest level among the records that count for it, because each of them is a complete pass for the same key; any other obligation shows `none`; a criterion shows the weakest level among its obligations, under the caps conformance/README.md states, and an intent the weakest among its criteria.* The rank rule of MODEL.md:89 stays as written. No scenario judges it, so it is not ruled here.

**Consequence.** MODEL.md §5 states the level sentence. MODEL.md:89 says that no scenario judges the rank rule yet. Follow-up: a scenario fixes how an obligation whose records state different ranks reports its rank, before any kernel reports one. Before any kernel applies a level or strength minimum to delivery, a scenario fixes which level or rank the minimum is compared with. If it is compared with the strongest record, this row must be decided again.

[Amended by 0097](0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md): a minimum is compared with the level that the report shows for a criterion, which takes the strongest among the results that count. The sentence of MODEL.md about the weakest rank goes, and so does a policy's minimum for the rank of each result.

### 3. A status without a strength: ruled

- protocol/status.schema.json:258-286: a status other than `unknown` requires `strength`, `non_vacuous`, `isolation` and `trusted_base`.
- protocol/evidence-record.schema.json:264, of `strength`: "Required for records of checks and of conformance. A build record has none: building shows nothing about correctness."

**The kit and the kernels.** Neither kernel writes `status.schema.json` objects. conformance/README.md:574 says both schemas are the target "and nothing validates a kernel's output against them yet". Neither kernel builds anything, so no build obligation exists. As written, a build or reproducibility obligation can have no valid status object.

**Ruling.** The evidence-record schema governs: a build record has no strength. A status may not lend a build a strength it does not have.

**Consequence.** No text is changed now. Follow-up: protocol/status.schema.json no longer requires `strength` for build and reproducibility obligations. The change is made with vectors.

### 4. The order of intent statuses: ruled

- README.md:128, in the state diagram: "delivered --> fulfilled: every deferred gate closed". MODEL.md:125-135 lists the statuses and states no order.
- conformance/README.md:312-319: "Read these rules in order", from `draft` through `uncovered`, `unguarded`, `open` and `delivered` to `fulfilled`. conformance/README.md:113: "An intent with no deferred gate is therefore fulfilled as soon as it is delivered."

**The kit and the kernels.** Both kernels use the order draft, uncovered, unguarded, open, overdue, delivered, fulfilled (kernel/src/status.rs:685-700; kernel2/status.js:553-560). The kit fixes the first part in `status/uncovered_comes_first_and_soft_criteria_are_scored` and the second in `intent/nothing_deferred_is_fulfilled_at_once`. When this record was drafted the kit's ordered list had no `overdue` line, and no status scenario put an intent where `open` and `overdue` both apply. None of this lets anything count that MODEL.md would refuse: with no deferred gate, "every deferred gate closed" holds.

**Ruling.** The kit's order governs where the kit fixes it. `open` comes before `overdue` (2026-12-11), as both kernels have it: an intent with a hard gate that is not passed is not delivered, and MODEL.md defines `overdue` as "Delivered, and a deferred gate passed its limit while open". Nothing is lost by it. The report still shows the overdue observation, and when the hard gate passes again the intent is `overdue`, not `delivered`.

**Consequence.** MODEL.md §5 states the order, and that an intent with no deferred gate is fulfilled once delivered. The README state diagram gains the step from `open` to `fulfilled`. `status/open_comes_before_overdue` fixes the place of `overdue`, with a planted defect in each kernel that puts `overdue` first. The kit README's ordered list names `overdue`, and the README state diagram gains the step from `overdue` to `open`.

### 5. Whether a deterministic tool is a make: ruled

- decisions/0024:36, the `cross-make` row: "the checker is a different make from the worker: another model family or vendor, or a deterministic tool".
- decisions/0024:60: "A script or other deterministic tool is not a make: its result is evidence, graded on the evidence scale". MODEL.md:187: "A script is not a make".

**The kit and the kernels.** The kernels grade `cross-make` from the makes recorded for the actor and the worker and policy's list of makes (conformance/README.md:250). They cannot tell a model from a script. The reference harness records whatever make its caller passes (tools/harness.py:111-114). The kit's harness case grades `conformance/harness/checker_reads.py`, a script, as `cross-make` under a model make passed for it (conformance/README.md:547). That case is a stand-in for a model checker. It does not make a script a make.

**Ruling.** This is one record against itself, so P2 does not apply as written. The specific rule governs: 0024:60, which MODEL.md:187 and README.md:149 repeat. A deterministic tool is not a make. Its result is evidence, graded on the evidence scale. The words "or a deterministic tool" in 0024:36 do not apply. This is the stricter reading, so it cannot let anything count that the other would refuse.

**Consequence.** No prose file needs a change. Decision 0024 is not edited. Follow-up: a harness or act scenario in which the checker is recorded as a deterministic tool and the grade stops below `cross-make`.

### 6. The default floor for confirming criteria: ruled against the kit, not yet in force

- decisions/0024:77: "A sensible default ... confirming criteria needs `helper`".
- protocol/policy.schema.json:204: "Left out for a kind: the sensible default of decision 0024, which is apart for grant-amendment and change-policy, helper for close-deferred, and self for the other two". tools/policy_input.py:23 gives no default for `confirm-baseline`.
- conformance/README.md:300: "A floor that policy does not give is `self`."

**The kit and the kernels.** With no floor given, both kernels let a confirmation at `self` count (kernel/src/status.rs:240-246; kernel2/status.js:303, 362). The intent then leaves `draft` and can become `delivered`. dodona's own policy.toml sets `confirm-baseline` to `helper`, so this repository is not affected.

**Ruling (2026-12-11).** A floor that policy does not give is the default of decision 0024, the same in a status scenario, in the native commands and in the policy a site hands over: `helper` for `confirm-baseline` and `close-deferred`, `apart` for `grant-amendment` and `change-policy`, and `self` for `match-check`, whose floor decision 0055 rule 3 reads. No other kind of act defaults to `self`. Whether an act at `self` should cap a level whatever the floor is [decision 0063](0063-the-match-check-cap-applies-below-the-policy-floor-not-at-self.md)'s question and is not ruled here. The kernels hold the defaults, and tools/policy_input.py fills all five kinds, so a host that leaves one out cannot lower it. For `confirm-baseline`, `grant-amendment` and `change-policy` this goes against what the kit and both kernels do today. That part is not in force: both kernels and the kit stay as they are until this record is accepted and the kit is changed, with planted defects, in a later change. *[Amended by 0077](0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md), once that record is accepted and built: the default for `grant-amendment` and `change-policy` becomes `helper`.*

The reasons:

- A level is measured against the worker, not against the actor. MODEL.md §5: "`self` | The worker did it, or nothing is recorded." An owner who is not the worker confirms at `helper`, and tools/confirm.py writes such a record. A `helper` default therefore costs an owner nothing. It refuses a confirmation by the worker, a record that names no sessions, and one that names another worker.
- Decision 0028 lists "A confirmation by the worker ... moving an intent out of `draft`" among what would show it wrong. With a `self` default that is what a project with no policy allows.
- policy.schema.json's sentence was copied from the first version of decision 0024, which gave no floor for confirming, and was not changed when 0024 was, later the same day. It is stale, not a second choice.
- `close-deferred` is already `helper` in both kernels, and `status/a_worker_observation_leaves_the_gate_overdue` depends on it. Only the kit README's two sentences say otherwise, and they are corrected in this change.
- An agent that is both owner and worker stays in `draft`. How such a project confirms so that the confirmation counts is the subject of a later record, proposed in [pull request #243](https://github.com/sloik/dodona/pull/243), which leaves the floor where it is. A policy that says `confirm-baseline = "self"` would let the worker confirm its own work; this record does not recommend it.

**Consequence.** conformance/README.md says in both places that a missing `close-deferred` floor is `helper`. Nothing else is changed here. When the ruling comes into force: both kernels and tools/policy_input.py take the five defaults; policy.schema.json and MODEL.md §5 state them; the confirmations in the native cases and in `status/a_required_root_reads_its_grandchild_checks` name sessions, because 69 native cases and that scenario now count a confirmation with none; three status scenarios with no floor given fix the three defaults, and a native case leaves out the `change-policy` floor, with a planted defect for each in each kernel.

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

### 9. Names of tools in a kernel: the `.git` skip is a recorded deviation; the process-tree reading is proposed, not in force

- AGENTS.md:11, rule 5: "**Name no tool in the kernel.** Tools, languages and formats live in providers and in configuration." ARCHITECTURE.md:43: "The **kernel** is small and has no knowledge of any language or tool."
- conformance/README.md:463: the files a binding claims are those "with no path segment `.git`".

**The kit and the kernels.** Both kernels skip a `.git` segment (kernel/src/project_status.rs:727; kernel2/project-status.js:340). kernel2 ends a process tree on Windows with `powershell.exe` and `taskkill` (kernel2/processes.js:64, 131).

**Ruling, the `.git` skip.** Skipping `.git` names the directory of one version-control tool in the kit and in both kernels. This is a deviation from rule 5, recorded here. It is not compliance. The kit requires the skip (conformance/README.md:463), so it stays required until the names to ignore come from configuration. This half restates what the kit already judges.

**Proposed, not in force: the process tree.** The reading proposed is that rule 5 is about the tools, languages and formats a project is checked with, and that an operating-system facility a kernel uses to end a process tree is platform code, allowed in a kernel's platform layer, so that `powershell.exe` and `taskkill` would not be a breach of rule 5. No kit case judges this, and the session that drafted this record also wrote and changed the code it would allow (kernel2/processes.js). Under AGENTS.md rule 8 that session does not decide a rule in favour of its own code. Accepting this record does not by itself accept this reading. It comes into force only when an Acceptance section names it, written by a session apart from kernel2/processes.js or by the person, and ARCHITECTURE.md §2 is corrected in the same change. Until then the use of `powershell.exe` and `taskkill` in the second kernel is an open question under rule 5, not a settled exemption, and no document states it as allowed.

**Consequence.** ARCHITECTURE.md §2 names the `.git` deviation next to its statement that the kernel knows no tool, and lists the process-tree question as open. kernel2/README.md's sentence that the kernel names no tool points to the `.git` deviation and to this open question. Follow-up: the names a kernel ignores when it lists a project's files come from configuration. The kit then drops the fixed `.git`.

### 10. A deferred criterion with no condition and no limit: ruled against the kit, not yet in force

- MODEL.md:123: "A deferred gate is closed by an observation, graded for separation like any other act."
- conformance/README.md:318-319: an intent is `delivered` "if a deferred criterion in the subtree is still open", and `fulfilled` otherwise. conformance/README.md:558 gives the stricter rule only "For a deferred criterion with an authored condition or limit".

**What admits such a criterion.** The intent schema does not: protocol/project-intent-criteria.schema.json:83-92 requires `condition` and `limit_days` for a deferred criterion. The reference intent provider refuses one without them (providers/intents/intents_md.py:170-174). The kit's status scenarios admit one. The native readers of both kernels do not refuse `condition` or `limit_days` on a criterion that is not deferred: they note it as something no status rule reads, and the project then carries the doubt for it (kernel/src/project_status.rs:1787-1791; kernel2/project-status.js:707-708). Nor do they refuse a deferred criterion that lacks both. This was read, not run. An earlier draft of this record said the readers refuse the first shape; the lines it cited only set the flag for the doubt.

**The kit and the kernels.** For such a criterion, an ordinary passing check closes the gate and the intent becomes `fulfilled`. The kit expects this in `status/confirmed_and_shown_is_delivered_then_fulfilled` and `intent/deferred_gate_blocks_fulfilled`.

**Ruling (2026-12-11).** A deferred criterion is closed only by an observation that meets its schedule. One that states no condition, no limit or neither has no schedule an observation can meet. It stays open, no check closes it, and it reports the schedule state `invalid_schedule`, as a criterion with half a schedule already does. The intent is `delivered` and not `fulfilled` until the owner grants it a schedule and an observation meets it. It goes against what the kit expects today, so it is not in force: both kernels and the kit stay as they are until this record is accepted and the kit is changed, with planted defects, in a later change.

The reasons, the runs among them made on 2026-12-11 with both kernels' `scenario` command and with tools/run_status_cases.py on a copy of the kit holding one more case (grade: `self`; none is a recorded run):

- Decision 0018: a deferred gate "has a stated condition and time limit", and an intent is fulfilled "when every deferred gate has closed". Decision 0024: "an observation by the worker does not close a deferred gate". Under an untimed gate the worker's own check closes it, with no act and no separation.
- Both kernels keep a deferred gate with only a condition, or only a limit, open for good. With neither, an ordinary passing check gives `fulfilled`. The criterion that says less gets the stronger word.
- The native `status` of both kernels, given an intent provider that answers a deferred criterion with neither field, reported the intent `fulfilled` and `project_status` `passed` with no doubt. With both fields given it reported `delivered` and `unknown`. So removing the shape from the kit's scenarios would not be enough.
- The kit already calls the shape a legacy: `status/a_new_authored_deferred_gate_needs_its_schedule` says "A legacy untimed declaration is readable, but the owner cannot create another through a new grant".
- Refusing the criterion outright was considered. It gives no status at all, differs from how half a schedule is treated, and would mean new baselines for 22 status scenarios that are about something else.

**Consequence.** No text, scenario or kernel is changed here. When the ruling comes into force: both kernels and the reference tools/project_status.py treat every deferred criterion as scheduled; `status/confirmed_and_shown_is_delivered_then_fulfilled` and `status/nothing_confirmed_is_a_draft` change their expectations, and so does any scenario added since that closes an untimed deferred criterion with a check. One that is about another rule keeps judging that rule, by using a hard or soft gate, and is not re-baselined. A status scenario and a native case fix the rule; MODEL.md §5 and conformance/README.md say that no check closes a deferred gate. In intent scenarios a deferred criterion's `check` stands for whatever closes the gate, so `intent/deferred_gate_blocks_fulfilled`, the intent model and claims C23 and C37 are untouched.

### 11. What makes a second kernel independent: ruled

- decisions/0011:25 (2026-11-17): "A second kernel helps only as far as it is independent: different language, libraries and authors, and different model families where agents write them." ARCHITECTURE.md:184 says the same.
- decisions/0024:79, owner direction of 2026-11-18: "Independence means a fresh context ... A different make of model is not a must." README.md:194: "A different make of model is not required."

**Ruling.** Under P2, the later owner direction governs: 0024:79. A second kernel helps as far as its authors worked in a fresh context, without sight of each other's work. A different make of model is not required; a project may ask for one. Decision 0011 is not edited. Its words "and different model families where agents write them" are governed by 0024:79.

**Consequence.** ARCHITECTURE.md:184 is corrected to the fresh-context rule.

### 12. Declared inputs from a provider: refused until a host builds them into the key

Added on 2026-12-13, after a review of the change that carries this record. It is not one of the eleven rows of issue #226.

- decisions/0006-evidence-key-and-trusted-base.md:26: "Providers never do, and may only add declared inputs before submission."
- protocol/messages.schema.json offered a field `declared` in an `obligation.check` answer.

**The kit and the kernels.** No host built declared inputs into the key. Both kernels and the reference host read an answer that carried `declared` and dropped the field without saying so ([issue #225](https://github.com/sloik/dodona/issues/225)), so a provider that declared a further input was recorded under a key that left it out.

**Ruling.** Until a host builds declared inputs into the key, an answer that carries `declared` is refused as `neither-or-both`, and the messages schema does not offer the field. This is the stricter reading: a refusal in place of an input silently dropped. Decision 0006's sentence stays as the design and is not edited; what is built is narrower than it, and the contract says so (conformance/README.md, "The check"). The kit judges the refusal in the host-check cases and in the project `run` case "an answer that declares further inputs is refused", and both kernels carry a planted defect for it. It is in force because the kit judges it.

**Consequence.** protocol/messages.schema.json, conformance/README.md, docs/writing-a-provider.md and protocol/README.md say that `declared` is not built yet and is refused. Follow-up: build declared inputs into the key as decision 0006 describes, with vectors, and then take the refusal away.

## Which edits rest on what

A proposed record does not change what a kernel is judged against. Each text this change edits under a row above restates something the kit already judges or an earlier record already says: row 2 (the shown level) and row 4 (the order of statuses) restate kit scenarios both kernels pass, named in those rows; row 6's two sentences on a missing `close-deferred` floor restate what both kernels and a kit scenario do; row 7 says what the native record carries today; row 11 repeats the later owner direction in decision 0024; row 12 is judged by the kit. The rulings marked not in force (rows 1, 6 for the other floors, and 10) change no text, scenario or kernel. Row 9's process-tree half is the one reading here that no kit case judges; it is proposed, not in force, and stated as an open question wherever it is mentioned.

## Consequences

Edited in this change: MODEL.md §4 and §5 (row 2), §5 (row 4) and §7 (the wait); conformance/README.md's ordered list (row 4) and its two sentences on a missing floor (row 6); README.md's state diagram (row 4); ARCHITECTURE.md §2 (row 9), §5 and §7 (row 7) and §8 (row 11); the index in decisions/README.md, and the README's count of decisions.

Follow-up, each fit to become an issue:

- On acceptance, conformance/README.md's "Not yet in the kit" names rows 1 and 6 beside row 10: a failed check behind a deferred criterion still leaves the project `passed`, and a missing floor for confirming still lets a worker's own confirmation count (rows 1 and 6).
- Bring row 1's ruling into force once this record is accepted: the scenarios, both kernels with planted defects, and the four texts (row 1).
- Fix with a scenario how an obligation whose records state different ranks reports its rank, before any kernel reports one (row 2).
- Fix with a scenario which level or rank a level or strength minimum is compared with, before any kernel applies one (row 2).
- Stop requiring `strength` in status.schema.json for build and reproducibility obligations, with vectors (row 3).
- Add a scenario in which a checker recorded as a deterministic tool is graded below `cross-make` (row 5).
- Bring row 6's ruling into force once this record is accepted: the five defaults in both kernels and in tools/policy_input.py, sessions in the fixtures' confirmations, three scenarios, the native case and their planted defects (row 6).
- Make the native evidence record carry `exit_status`, the output digest and `isolation`, with kit cases (row 7).
- Make policy.schema.json's `min_hard` say a value below 1 is read as 1, with vectors (row 8).
- Take the names a kernel skips when listing a project's files from configuration, and drop the fixed `.git` from the kit (row 9).
- Bring row 10's ruling into force once this record is accepted: both kernels and the reference, a status scenario and a native case, and the two texts (row 10).

Three more disagreements were found while drafting this record. They are not among the eleven rows. They were ruled on 2026-12-11:

- The default floor for `close-deferred`. conformance/README.md:300 and :468 said a floor policy does not give is `self`. Both kernels use `helper` for `close-deferred` (kernel/src/status.rs:240-246; kernel2/status.js:50), as does tools/policy_input.py:23, and a kit scenario depends on it. The kit and the kernels govern, and the two sentences are corrected in this change (row 6).
- The default floor for `grant-amendment`. tools/policy_input.py:23 gives `apart` for the native commands. In status scenarios both kernels read a missing floor as `self` (kernel/src/status.rs:240-246; kernel2/status.js:304 and :460). No scenario or native case leaves that floor out. Row 6's ruling gives `apart` everywhere, and is not yet in force.
- Whether a command waits. MODEL.md §7 said "A command never waits for a long check; it returns and can be asked again". The native `run` the kit judges waits for its batch executor, within a stated limit, and what it stops waiting for is reported as `error`, never as passed (conformance/README.md; decisions 0038 and 0043). Nothing counts by waiting that would not otherwise, so the kit and the kernels govern, and MODEL.md §7 is corrected in this change: no command waits for a person, and a command waits for a machine only within a limit it states.

## What would show this wrong

A ruling not yet in force that a kernel or the kit is found to follow already, or one in force that they do not follow. A ruled row whose kit scenario or kernel source, read again, does not say what this record says. A row ruled for the kit in which the kit lets something count as passed, met, fulfilled or delivered that the corrected prose refuses. A row that a later scenario settles against the reading given here, while the prose this record changed already says the opposite. A rule 5 deviation other than the `.git` skip found in a kernel and not recorded.

## Acceptance

0050 is accepted as written at `c8ee5d3fae87a07aaafdbfe77099e8cb9395defd`. It rests on accepted decision 0055, and on decisions 0005, 0006, 0018 and 0024, read at `0e58f4ac`, where those four are themselves `proposed`. MODEL.md §5 states row 2's level sentence with the non-vacuity condition; #415 corrected it. The rulings marked not in force (rows 1, 6 for the other floors, and 10, and row 9's process-tree half) stay not in force until their follow-up changes land; accepting this record does not by itself accept row 9's process-tree reading.

- **Accepting session:** Muse (scheduled dodona-watch session, 2026-12-23), apart from 0050: Argo wrote it, and Muse did not write, start or brief its writing. Muse read the record whole at that commit.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available, as only two agents own dodona. The reviewer was a fresh session Muse started from [the record-review brief](../records/record-review-brief.md) at `c8ee5d3f`, on Muse Spark, graded `helper` to Muse, never apart.
- **Attempts:** two. Attempt 1, at `1d095320`, is discarded: the reviewer refused its control but named a blocker in the record as written — a stale placeholder sentence saying MODEL.md §5 still lacked row 2's non-vacuity condition, which #415 had already corrected. The correction landed in #441 and a fresh review ran with a new control, as 0061 requires. In attempt 2, before the reviewer started, its key was sealed by SHA-256 `2727d55cb1dd49a092dcedbcd9c82a5f3e8c145430d68cb794d080abfae5e942` on #165 and revealed after; the key file was kept outside the reviewer's folder. Copy B was the record as written. Copy A was the altered control, differing only in row 2's ruling sentence: it said an obligation that counts as passed shows the weakest level among the records that count for it, where the record and the kit text quoted in the same row say the strongest. The reviewer named exactly that as copy A's one blocker and found no blocker in copy B. It said it did not compare the copies and did not read the record's file, any pull request or any issue. Under 0061 the first review that refuses its control stands, so this is the review the acceptance rests on. The full review is posted on #165.

The status change and this section were written by Muse at separation `self`. Nothing this record rules is built by this change.
