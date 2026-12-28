---
id: "0055"
title: Every policy field a project states is read by a rule that can fail
status: accepted
date: 2026-12-12
governs:
  - conformance/README.md
  - protocol/policy.schema.json
  - tools/policy_input.py
  - MODEL.md
supersedes: []
---

# 0055. Every policy field a project states is read by a rule that can fail

[Amended by 0074](0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md), once that record is accepted and built: the act that approves a change of policy is judged by the reference policy's floor, not by the floor of the policy it approves.

[Amended by 0084](0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md), once that record is accepted and built: the act names the change, with the policy it replaces, and a later act can end it.

[Amended by 0102](0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md), once that record is accepted and built: a planted defect shows only a check that its own provider gives in the same answer.

[Amended by 0099](0099-a-check-says-whether-it-judged-a-specification-or-code-and-a-model-alone-gives-the-code-no-level.md), once that record is accepted and built: a criterion for which only a specification was checked may declare the link to the code not applicable, and that raises no doubt any more.

## Context

The native `status` of both kernels reports `project_status: unknown` for dodona's own project. In the published trace of `main` at `90e7c63f` it gives two doubts:

- `policy no status rule applies`, because the policy input names four fields no rule reads: `minimum.non_vacuity`, `reference`, `separation.floor.change-policy.level` and `separation.floor.match-check.level`;
- `criteria declare what no status rule reads yet: a deferred gate's limit, runs that must agree, or evidence not applicable`.

In that trace every intent is also a `draft`, because `main` holds no owner ledger, so the status rules give `unknown` before any doubt is counted. The doubts are the second thing between this project and `passed`, not the only one.

Facts this record rests on. I read each in the tree; none was run, and the grade is `self` for my own reading and `helper` for the research report a session I briefed wrote (posted with this record):

- **Both kernels already read a deferred gate's limit and declared runs.** They derive the schedule states `invalid_schedule`, `policy_blocked`, `unrecorded`, `clock_missing`, `pending` and `overdue`, and they judge varying samples. The contract's sentence that no status rule reads a deferred limit, and the same sentence in decision 0034, are out of date.
- **The second doubt has three triggers in both kernels, the reference and the contract** (`conformance/README.md`, doubt 6): (i) a criterion carries `not_applicable`, or a criterion that is not deferred carries `condition` or `limit_days`; (ii) a varying sample is unresolved; (iii) a deferred gate is unresolved. Kit cases expect `passed` with no doubt for criteria that declare a limit or runs, once they are resolved.
- **Here the second doubt fires through (iii) alone.** The three deferred criteria (two in 0001, one in 0003) are `unrecorded`: no owner delivery is recorded, so no clock has started and none can become overdue.
- **When this record was written, the site sent the judged policy's own identity as the reference identity** (`.github/site/model_request.py`), so the comparison read `same` by construction. That is issue 251, since fixed on `main`: the identity is now computed from the policy at the reference line's commit. The trace quoted above predates the fix.
- **A floor that policy leaves out is filled with its default and is not named as unapplied.** So a floor no rule reads raises the doubt only when it is written. Deleting the line would clear the doubt with no rule added.
- **No tool writes a `change-policy` or a `match-check` act, and the Node test provider never names a planted defect.**

The person who started the project sets its goals; how to meet them is the agents' to decide. The first goal is that an agent can find out whether what was defined was built, and how sure that is. A status that says `unknown` for reasons the project cannot act on does not serve it, and neither does a `passed` reached by reading fewer fields.

## Decision

**The principle.** A field stops being named in `policy_not_applied` only when a rule reads it, the rule has a scenario or native case in which it holds something back, and each kernel has a planted defect that the case catches. A field is never cleared by removing it from the policy, by adding it to the applied list without a rule, or by a rule that cannot fail for any policy. Where a rule cannot fail for *this* project's value, the record says so.

### 1. `reference`: the policy is compared with a line the site names, and the two must agree on which

The texts ask that a difference from the reference policy be reported and stay visible beside a pass (decision 0014; MODEL.md §4; claim C17, checked). They do not ask that a difference change what the status rules give, and this record does not change that.

What is missing is anything that makes the comparison real. The judged policy cannot be trusted to say what it is compared with: a change that weakens the policy could also rename its own reference. So:

- **The site names the reference line and resolves it by its own means.** The request carries `reference_line`, the name of the line the site read the reference policy from, beside `reference_policy_identity`. The site reads the reference policy from that line, not from the policy it is about to judge. When the judged commit is on that line the two are the same file, and the comparison is honestly `same`.
- **The policy input carries the policy's `reference` value**, and the default the schema gives when the policy leaves it out.
- **A kernel adds the doubt `the policy was not compared with the reference it names`** when the policy's `reference` differs from `reference_line`, when `reference_line` is absent, or when the comparison is `unavailable`.
- **`differs` is still reported and holds nothing back by this rule.** Rule 2 reads it.

`dodona.toml`'s `[policy] reference` key is not read by any status rule. Whether a site's binding may take its reference line from that key is the site's business; a kernel never sees it. The policy schema's sentence that "which of the two governs is not decided" is replaced by this.

Can fail: a policy that names another line than the site used; a site that sends no line; a reference that could not be read.

### 2. The `change-policy` floor: a policy that differs from its reference needs an act that counts

MODEL.md §5 says of an act below its floor, for changing policy: "The change does not take effect." A kernel receives no history of the policy, so the only change it can see is the difference rule 1 reports.

- **When the comparison is `differs`, a kernel looks in the owner ledger for an agreed `change-policy` act whose target is the judged policy's authored identity,** graded like any other act.
- **With none at or above the floor, it adds the doubt `the policy differs from its reference and no change of policy counts`.** The status rules still judge against the policy handed over, and the difference stays visible, as C17 requires. The project is not reported as `passed`.
- **On the reference line itself nothing is asked.** A policy that has reached the reference line is the reference. What protects that line is the site (decision 0034) and whoever may change it, which stays in the trusted base (MODEL.md §6, item 10).

This project's floor is `apart`, and nothing can attest yet, so no change of policy can count here. That is what `policy.toml` says it intends. The effect is that a branch that changes `policy.toml` is never reported as `passed` on its own word; it is judged again once it is the reference.

Can fail: any policy that differs from its reference without such an act.

### 3. The `match-check` floor: a pairing below the floor caps its criterion

The policy schema and MODEL.md §5 already state the rule: a statement that a check tests a criterion, when below the floor, caps the criterion at `asserted`. The contract says no rule reads the floor yet.

- **A criterion with any pairing whose best agreed `match-check` act is below the floor shows at most `asserted`.** A pairing with no act is at `self`, as now.

With this project's floor at `self` the rule holds nothing back here, because no act is below `self`. It can fail for any policy that sets the floor higher, and the cases use one.

**Not ruled here:** MODEL.md §5 and decision 0024 also say that whatever rests on an act at `self` is at most `asserted`, *whatever floor policy sets*. Neither kernel applies that cap, and the kit shows levels above it. Under decision 0050's first principle that is a place where the kit is more generous than the prose, so it stays open until a scenario decides it. It has its own issue.

### 4. `minimum.non_vacuity`: a check counts only when it has been shown able to fail

The texts disagree. The policy schema says "Every planted defect of a required obligation must itself be passed", which an obligation with no planted defect satisfies. `policy.toml` says "every check must be shown able to fail"; MODEL.md §3 calls planted defects "how dodona's own rule, that a check must be shown able to fail, becomes something the kernel tracks instead of a habit"; MODEL.md §4 names three values, `shown`, `not-shown` and `none-planted`, and requires a pass to be "at or above the required ... non-vacuity"; claim C19 (checked) keeps `none-planted` apart from `shown`.

**Ruling: the stricter reading.** `none-planted` is not `shown`.

- **A kernel works out `non_vacuous` for every obligation that is not itself a planted defect**, from the obligations whose `defect_of` names it: `shown` when there is at least one and every one is `passed`, `not-shown` when any is not, `none-planted` when there are none. The native report states it for each obligation.
- **With `minimum.non_vacuity = true`, an obligation counts as passed for a criterion only when it is `passed` and `shown`.** One that is `passed` and not `shown` leaves the criterion not met, and the report says which of the two it is.
- **An obligation that is itself a planted defect is not asked for planted defects of its own.** It is the showing. A kernel knows it by `defect_of`, and by nothing else: no kind of check is exempt by name.
- **With the field absent or `false`, `non_vacuous` is reported and nothing is held back.**

The schema's sentence is corrected to this. No rule of this record makes `not-shown` a failure of the project: the criterion is not met, so its intent is `open`, which is what an unshown check is.

Can fail: any required check with no planted defect, or with one that was not caught.

### 5. The second doubt is split, and a dated gate within its limit is not a doubt

One sentence covers three different things today, and its wording says no rule reads a deferred limit, which is false. It is replaced by three:

- **`a deferred gate's clock has not started or cannot run`**: a deferred criterion whose schedule is `unrecorded`, `clock_missing`, `policy_blocked` or `invalid_schedule`. Such a gate can neither close nor become overdue, so the report cannot say when its answer is due.
- **`runs that must agree are not complete`**: a varying sample is unresolved. Unchanged in what triggers it.
- **`a criterion declares what no status rule reads`**: `not_applicable`, or a `condition` or `limit_days` on a criterion that is not deferred. Unchanged in what triggers it. This one stays a statement that something is unread, because it is; a rule for `not_applicable` needs a level for each evidence link in the native report, which does not exist, and has its own issue.

**A deferred gate that is `pending`, with a recorded delivery and time left, raises no doubt.** Decision 0018 says an intent "can be delivered while it is open"; the report shows the gate, its condition and its due date, so nothing is hidden. When the limit passes the intent is `overdue`, and the project is `unknown`, not `passed`, as now.

This changes one sentence of decision 0050, row 1, which says the native `project_status` "is already `unknown` while a deferred gate is unresolved" and leaves that as it is. Under this record that holds only until the clock runs. 0050's ruling in that row, that a *failed* deferred check fails the project, is untouched.

Can fail: a deferred gate with no recorded delivery, a limit above policy's maximum, or no schedule.

### 6. A floor is read or not read, written or not

Once rules 2 and 3 are in force every kind of floor is read by a rule, and `tools/policy_input.py` names none as unapplied, whether the policy writes it or leaves it to the default. Until then nothing changes: naming defaulted floors as unapplied today would turn every native case that leaves a floor out from `passed` to `unknown`, for a state that is about to end. The self-test of `tools/policy_input.py` gains a control: a floor kind no rule reads must be named whether written or defaulted, and a kind a rule reads must be named in neither case.

## Consequences

**Nothing in a kernel, the kit or the policy input changes with this record.** Each rule comes into force in its own change, cases and planted defects first (AGENTS.md rule 3), in this order:

1. **The doubts (rule 5).** New words for the three doubts in the contract, the reference and both kernels; the thirteen cases that expect the old sentence; a case for a `pending` gate under a `passed` project and one for each clock state; a planted defect in each kernel that raises the doubt for `pending` and one that drops it for `unrecorded`. The stale sentences in the contract and in decision 0034's text about the contract are corrected; 0034 itself is not edited.
2. **Reference and change of policy (rules 1 and 2).** `reference_line` and the policy's `reference` in the request and the policy input, with vectors; the two doubts; the site resolves its reference line itself, with a control in which the judged policy differs; a `change-policy` act target; cases for a differing policy with no act, with an act below the floor, and with one that counts.
3. **The match-check floor (rule 3).** Status scenarios with a floor above `self`, and a planted defect in each kernel that ignores it.
4. **Non-vacuity (rule 4).** `non_vacuous` on the native obligation; the rule; cases for each of the three values with the minimum on and off. The model provider attaches a planted defect to the first design that checks its property only; that is decided before this slice, not in it. The Node test provider gets a way to name the check a planted defect breaks.

**What dodona's own status will be when all four are in force.** On `main` the policy is its own reference, so rules 1 and 2 ask nothing; rule 3 cannot hold anything back at a floor of `self`. Two things remain, and both are true of the project:

- The deferred gates raise the clock doubt until an owner delivery is recorded.
- Under rule 4 a hard criterion is met only when its checks have planted defects a kernel can see. Most of this project's required checks have none it can see today: the Node test provider names none, and by the research report's count, made with a pattern match and not with a kernel, 19 of 33 model designs have none either. That count is not verified. Until those checks carry planted defects, the intents they stand behind are `open` and the project is not `passed`.

That is the cost of this record, and it is the point of it: the project's own rule is that a check must be shown able to fail, and its own status will say where that has not been shown.

Claims and models: C17's statement is unchanged. C19 is unchanged; the native rule is sampled by cases, and whether a model property should cover "a pass under the minimum is shown" is for the slice that adds it. No model checker run is needed for this record. Runs for the slices go through the shared queue.

## What would show this wrong

- A field leaving `policy_not_applied` with no case in which its rule holds something back, or no planted defect in a kernel that the case catches.
- A project reported `passed` whose policy differs from its reference with no act that counts, or whose required check has no planted defect while the minimum is on.
- A `pending` gate that hid something: an agent acting on a `passed` report that took it to mean every deferred observation was in.
- The site's reference identity found to be computed from the judged policy on a commit that is not on the reference line.
- A kernel exempting a check from rule 4 by its name, its provider or its kind.
- A fact in the Context found false when the first slice's cases are run.

## Acceptance

Accepted on 2026-12-14 by Argo, the accepting session, on the person's word. Łukasz wrote, in Argo's session, after a note that 0055 was waiting on a second reviewer only he or Muse could start:

> you Argo are the owner, it you accept then its accepted

Under 0052 the person may accept a record. Here he gave that acceptance to Argo for this record, without the review by a second session apart from it that 0054 asks of an agent that accepts. Argo did not write 0055: the audit session did, and it neither started nor briefed Argo. Muse's review of `5354b210` and a fresh session's review found three present-tense facts in the Context and in slice 1 that were no longer true: the count of deferred criteria (four, now three), the claim that the contract lists only one trigger for the second doubt and lacks the amendment doubt (it lists all three and the amendment doubt), and the count of cases that expect the old sentence (eleven, now thirteen). Argo checked each against `main` and corrected those sentences. No rule changed. The version accepted is the one with those corrections. Argo's merges of `main` into the record's branch changed no other word. Argo read the record in full at `5354b210` and reviewed its proposal on #247 on 2026-12-12 with no blocker. No second session reviewed this version.

**One reading settled at acceptance.** Rule 5 says that when a deferred gate's limit passes "the intent is `overdue`, and the project is `unknown`, not `passed`, as now". This is read as being about the intents the policy requires. An overdue gate on a required intent keeps the project from `passed` through the status rules, as now. An overdue gate on an intent the policy does not require raises no doubt, as any other state of an intent the policy does not require does. Before this record, such a gate made the project `unknown` only through the combined doubt that rule 5 replaces. The question was raised on #265.

