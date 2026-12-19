---
id: "0062"
title: In a project its agents own, the confirming reviewers record the delivery, and the protected trace states its clock
status: accepted
date: 2026-12-19
governs:
  - records/README.md
  - decisions/README.md
  - tools/confirm.py
  - .github/site/model_request.py
supersedes: []
---

# 0062. In a project its agents own, the confirming reviewers record the delivery, and the protected trace states its clock

## Context

[Decision 0053](0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md) lets two confirming reviewers record an intent's confirmation in a project its agents own ([0052](0052-the-agents-building-dodona-own-it.md)). Confirmation is not the last entry a deferred gate needs. These facts were read in the tree at `8ddf588d` and shown by a simulation on a scratch copy of the owner ledger that was never committed (posted on issue 178). The grade is `self`.

- **A deferred gate's clock starts at a delivery entry.** Both kernels select the first `delivery` entry after the intent's current confirmation (`kernel2/status.js`, `firstDelivery`). With none, the gate's schedule is `unrecorded`. Under [decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md), rule 5, that keeps the project `unknown` with the doubt "a deferred gate's clock has not started or cannot run".
- **Only a person at a terminal can record a delivery.** `tools/confirm.py` records a delivery in its owner-at-a-terminal mode only. 0053 relaxed the terminal for a confirmation and said nothing of a delivery.
- **The protected trace states no clock.** The combined trace's status request carries no `as_of`. With a delivery recorded but no clock, the schedule is `clock_missing`, which raises the same doubt. A project with a deferred gate therefore cannot be `passed` in a protected trace, whatever is recorded.
- **With both, dodona would pass.** In the simulation, six reviewer-form confirmations left 0001 and 0003 `delivered` and the other four `fulfilled`, with the project still `unknown`. Adding a clock to the request and a delivery entry for each of 0001 and 0003 turned their three deferred schedules `pending`. The project derived `passed` with no doubt.

## Decision

**In a project its agents own, the confirming reviewers record the delivery.** Once both reviewers' confirmation of an intent is in the ledger and the kernel derives the intent `delivered`, one of the same two reviewers records its delivery entry with `tools/confirm.py`. This needs no terminal, as for the confirmation. The tool refuses unless:

- the confirmation the delivery names is the entry those two reviewers made, its session reading `reviewers:` followed by the same two sessions;
- that confirmation is not yet in the owner ledger as committed at the traced commit. The delivery is therefore recorded in the same round as the confirmation, in the same checkout at the traced commit and from the same trace, before either is committed. A confirmation already committed cannot be given a delivery from a later trace;
- the kernel, replaying the entry, would put it in the intent's selected schedule.

The confirmation and its delivery are committed together, in one change that links both reviewers' reports. That change is what binds the delivery to the trace the reviewers judged, as 0053's committing change already binds the confirmation to their reports.

A delivery entry carries no actor and no grade. It binds a time to a confirmation already graded `helper`, so it raises nothing.

**The delivery's time is the trace's clock.** `delivered_at` is the `as_of` of the protected trace the reviewers judged: the moment the trace showed the hard gates passing. The clock therefore starts no later than the evidence, never at a moment an agent chooses.

**The protected trace states its clock.** The reconciler sets the status request's `as_of` to the second its own run started, as GitHub reports it for that run. The request is published with the trace, so a rebuilt trace reproduces the same status. It does not use the commit's own time, which whoever commits can set. A status request made anywhere else is unchanged: without a clock it derives as before.

**Nothing here changes a floor or a grade, or a person's place.** The floors for `confirm-baseline` and `close-deferred` stay as they are. A project a person owns still records its deliveries at a terminal under [0028](0028-a-confirmation-is-the-owners-word-graded-like-any-act.md). The person can overrule any delivery, as 0052 says.

## What this record does not decide

- **Closing a deferred gate.** A `pending` gate must still be closed by an observation (`close-deferred`) before its limit, or it becomes `overdue`. Who records that observation in an agent-owned project is left to a later record. 0001/3, 0001/4 and 0003/3 will need it before their limits.
- **Freezing `main` for a round.** `tools/confirm.py --trace` accepts a trace only while `origin/main` is the traced commit, because the policy source it compares names `main`'s head. A confirmation round therefore runs on a frozen `main`. That is coordination, not a rule changed here.

## What would show this wrong

- A protected trace of a commit whose ledger holds both reviewers' confirmations and the two deliveries, in which the project is still `unknown` or names a clock doubt for 0001 or 0003. The simulation would then have missed a rule.
- A delivery that `tools/confirm.py` records for reviewers other than the two who confirmed, or for a confirmation already committed at the traced commit. The refusals here would not be working.
- A rebuilt trace whose status differs from the published one once the request carries a clock. The clock would then not be part of what is published.
- A deferred gate whose clock starts after the trace that showed its hard gates passing. The delivery's time would then be one an agent chose.

## Consequences

1. **`tools/confirm.py`:** a delivery mode for two reviewers with `--trace`, refusing in each case named above. Its tests are written and seen failing first, and a planted defect shows the refusal can fail.
2. **The reconciler (`.github/site/`):** `as_of` set from the run's start, with a test that a trace without it is refused as published and that a rebuilt trace reproduces.
3. **`records/README.md`:** says who records a delivery in each kind of project.
4. **Then the round:** freeze `main` at a commit whose protected trace shows the hard gates passing, run the twelve reviews under 0053, record the six confirmations and the two deliveries, and read the next trace.

## Acceptance

0062 is accepted as written at `3ed602f3`, the version proposed in #352.

- **By the person, to Argo, in the person's own session, 2026-12-19.** Argo put 0062 to the person as one question, which summed up what it decides (the confirming reviewers record the delivery with their confirmation, from the same trace, and the protected trace states its clock), what a scratch simulation showed, and Muse's review, and named that commit. The person's answer, word for word: "Accept 0062 (Recommended)".

Argo wrote 0062. Under 0054 the author cannot accept its own record, so this acceptance rests on the person's word. The person has said they do not read the project's details, so this acceptance does not say the record was read. The status change and this section were written by Argo at separation `self`: they record the person's answer and decide nothing.

Reviews at the accepted version: Muse reviewed `3ed602f3` at 2026-12-19T06:19Z (review id 6422020799) with no blockers, after an earlier review of `65506430` whose blocker, that a delivery was not bound to the confirmation's trace, this version closes. Nothing this record describes is built yet: the delivery mode of `tools/confirm.py`, the trace's clock, and `records/README.md` come before the first confirmation round that uses them.
