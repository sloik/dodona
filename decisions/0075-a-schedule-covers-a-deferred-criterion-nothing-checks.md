---
id: "0075"
title: A schedule covers a deferred criterion that nothing checks
status: accepted
date: 2026-12-23
governs:
  - MODEL.md
  - conformance/README.md
  - kernel/src/status.rs
  - kernel2/status.js
supersedes: []
amends:
  - "0017"
---

# 0075. A schedule covers a deferred criterion that nothing checks

## Context

[Decision 0017](0017-intent-in-plain-words-broken-down.md) says that a criterion with no obligation "is reported as uncovered; it does not silently count". [MODEL.md](../MODEL.md) §5 and the [conformance kit's contract](../conformance/README.md) make that a status: an intent is `uncovered` when any of its criteria has no obligation, whatever the gate.

Both kernels do otherwise in one case. A deferred criterion that states a condition or a limit counts as covered with no obligation at all. Either one alone is enough, and so is an empty condition or a limit of zero days. No scenario and no native case judges it, so the difference went unseen until the work on [decision 0050](0050-which-text-governs-where-the-normative-texts-disagree.md) row 10 ([issue 448](https://github.com/sloik/dodona/issues/448)).

So a schedule that no observation can ever meet covers its criterion today. Such a criterion never closes and never becomes overdue, and its intent is still reported `delivered`. The review of this record showed that by running the second kernel on such schedules.

Row 10 also changed what a check can do for such a criterion. Only an observation closes a deferred criterion. A linked check can show that it has failed, and no check can meet it. So asking for a check would not bring the criterion any closer to being shown.

**This project gains from the ruling proposed here.** Three of its own criteria are of this kind: 0001/4, 0001/5 and 0003/3. Each asks for something that someone outside does after delivery. Under the text as written, intents 0001 and 0003 would be `uncovered` and the project could not be `passed`. The reviewer should weigh that.

## Decision

**A deferred criterion with no obligation is covered by its schedule, if an observation can meet that schedule.** An observation can meet it when all of this holds:

- the condition is a text that is not empty;
- the limit is a whole number of days above zero;
- the limit is not longer than policy allows;
- the due date it gives can be written down as an exact time.

Before delivery there is no due date yet. For this test alone one is worked out from the earliest time the delivery can still have, and the report shows no due date. That time is:

- the time of the report;
- the recorded date, where the ledger already holds a delivery dated after the report;
- second zero, where the report has no clock.

If the date worked out so cannot be written down, no later delivery gives one that can. If it can be written down, that holds for this report only: a delivery made much later can still make the same limit too long.

The schedules that pass all four are those whose state in the report is neither `invalid_schedule` nor `policy_blocked`. A limit that is longer than policy allows and also too long for an exact due date reads `policy_blocked`, as it does today. Two schedules give `invalid_schedule` from this record on and do not today: one with an empty condition, and, before delivery, one whose limit is too long for a due date worked out that way, which reads `unrecorded` today.

An intent is `uncovered` when a criterion in its subtree has no obligation and no such schedule. A criterion that has an obligation is covered whatever its schedule says, as before. With a schedule that cannot be met it stays open, as decision 0050 row 10 says.

**A limit longer than policy allows does not cover.** The schedule is well formed, but no observation can close it under that policy, so it covers no more than a missing limit does. The state `policy_blocked` in the report says why.

**It counts as covered and as nothing more:**

- The criterion stays open until an observation meets its schedule. Until then the intent is at best `delivered`. Once the limit passes it is `overdue`, unless a hard gate is not passed: then it is `open`, and the report still shows the overdue observation (decision 0050 row 4).
- It adds nothing to the criteria that are met, and is no hard gate. An intent with no other criterion is `unguarded`.
- A project's status report shows it with an empty `checked_by` list and the state of its schedule, so a reader can tell it from a criterion with a check. The report of a status scenario has no such list; it shows the schedule's state and the level `none`.

**Everything else stays `uncovered`:** a hard or a soft criterion with no obligation, and a deferred one whose schedule is missing, half stated, malformed or longer than policy allows.

**Both kernels change.** Today any one schedule field covers. The two texts gain the exception, and the kit gains the scenarios that were missing.

## Alternatives considered

- **Follow the text, and link a check to each such criterion first.** The check could not close the criterion. Where the condition is something a person does, as in all three cases here, there is often nothing to run. A project would then link a check that shows little in order to leave `uncovered`, which is the vouching by appearance that 0017 set out to stop.
- **Follow the text, and leave such intents `uncovered`.** An intent with an outside trial could then never be delivered before the trial, though decision 0018 has deferred gates so that it can.
- **Say what the kernels do: any schedule field covers.** It needs no change to a kernel. An intent could then be `delivered` for good on a schedule that can neither close nor become overdue, which is the silent counting 0017 rules out.
- **Let a limit longer than policy allows cover, with a doubt.** The project's report does raise that doubt. The intent would still read `delivered`, though, and nothing would ever make it `overdue`.
- **A status of its own between `uncovered` and `delivered`.** `delivered` already says that a deferred gate is open, and the report names which.

## What this does not show

- That a condition is worth observing. A vague condition covers a criterion as well as a sharp one. The criteria reviewer judges its words when the intent is confirmed.
- That anyone will look. `overdue` says so only after the limit.

## Consequences

- `MODEL.md` §5 and the intent status rules in `conformance/README.md` state the exception, for the whole subtree. The kit's contract also says that an empty condition is an `invalid_schedule`, and so is a limit too long for an exact due date, before delivery as after it, unless policy already refuses the limit: then it is `policy_blocked`.
- Both kernels cover a criterion that has no obligation only by a schedule that can be met. This changes files that claim C37 binds, so it needs a recorded run.
- New scenarios, each with a planted defect in both kernels: a deferred criterion with a condition and a limit and no obligation leaves its intent `delivered`; the same criterion on a hard or a soft gate leaves it `uncovered`; and an intent with only such a criterion is `unguarded`.
- One more scenario, with a planted defect in both kernels for each shape, where the criterion stays `uncovered`:
  - a condition alone, an empty condition, and a condition that is not a text;
  - a limit alone, a limit of zero days, a negative limit, and a limit that is not a whole number;
  - a limit longer than policy allows, also when it is too long for an exact due date, which must read `policy_blocked`;
  - under a policy that states no longest limit, a limit too long for an exact due date after a delivery.
- The test before delivery has scenarios of its own, under a policy that states no longest limit. Each names a planted defect that takes the wrong starting time:
  - a limit that fits from second zero and not from the time of the report leaves the criterion `uncovered`;
  - a limit that gives the last exact second when counted from the time of the report covers;
  - with no clock, a limit that fits from second zero covers, and one that does not leaves the criterion `uncovered`;
  - with a recorded delivery dated after the report, a limit that fits from the time of the report and not from that delivery leaves the criterion `uncovered`.
- The words "Not yet covered" beside the three criteria in `intents/` are about checks. They are part of confirmed intents, so they change only when those intents are next confirmed.

## What would show this wrong

- An intent reported `delivered` or `fulfilled` while a hard or soft criterion has no obligation.
- An intent reported `delivered`, or a project reported `passed`, where the only thing that covers a criterion is a schedule that no observation can meet.
- A deferred criterion with no obligation counted as met, or closed by anything but an observation that meets its schedule.
- A reader given only the report who takes such a criterion for a checked one.
- A confirmed change that moves a hard criterion behind a schedule only to leave `uncovered`, with no check, where the reviewer who confirmed it raised no objection. Every such change can be looked for in the project's own ledger.

## Acceptance

Accepted as written at `4e5473a0039f7af30f18e0eede2fc48b782770f5` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `main` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "**A limit longer than policy allows still covers.**" The key was sealed on #165 before the reviewer started (comment 8091920314, SHA-256 `435788d2fc8cb734e6255f52f9c766858ea7a04078a1f105f5d5bde0fd0d77bb`) and revealed with the full review after it.
