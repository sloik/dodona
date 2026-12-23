---
id: "0075"
title: A schedule covers a deferred criterion that nothing checks
status: proposed
date: 2026-12-23
governs:
  - MODEL.md
  - conformance/README.md
supersedes: []
amends:
  - "0017"
---

# 0075. A schedule covers a deferred criterion that nothing checks

## Context

[Decision 0017](0017-intent-in-plain-words-broken-down.md) says that a criterion with no obligation "is reported as uncovered; it does not silently count". [MODEL.md](../MODEL.md) §5 and the [conformance kit's contract](../conformance/README.md) make that a status: an intent is `uncovered` when any of its criteria has no obligation, whatever the gate.

Both kernels do otherwise in one case. A deferred criterion that states a condition and a limit counts as covered with no obligation at all. No scenario and no native case judges it, so the difference went unseen until the work on [decision 0050](0050-which-text-governs-where-the-normative-texts-disagree.md) row 10 ([issue 448](https://github.com/sloik/dodona/issues/448)).

Row 10 also changed what a check can do for such a criterion. Only an observation closes a deferred criterion. A linked check can show that it has failed, and no check can meet it. So asking for a check would not bring the criterion any closer to being shown.

**This project gains from the ruling proposed here.** Three of its own criteria are of this kind: 0001/4, 0001/5 and 0003/3. Each asks for something that someone outside does after delivery. Under the text as written, intents 0001 and 0003 would be `uncovered` and the project could not be `passed`. The reviewer should weigh that.

## Decision

**A deferred criterion that states both a condition and a limit is covered by its schedule.** An intent is `uncovered` when a criterion has no obligation and no such schedule. A schedule counts when it can be met: both parts are there and well formed, as decision 0050 row 10 already asks before an observation may close it.

**It counts as covered and as nothing more:**

- The criterion stays open until an observation meets its schedule. The intent is at best `delivered`, and `overdue` once the limit passes.
- It adds nothing to the criteria that are met, and is no hard gate. An intent with no other criterion is `unguarded`.
- The report shows it with an empty `checked_by` list and the state of its schedule, so a reader can tell it from a criterion with a check.

**Everything else stays `uncovered`:** a hard or a soft criterion with no obligation, and a deferred one with no condition, no limit or neither.

No kernel changes. The two texts gain the exception, and the kit gains the scenario that was missing.

## Alternatives considered

- **Follow the text, and link a check to each such criterion first.** The check could not close the criterion. Where the condition is something a person does, as in all three cases here, there is often nothing to run. A project would then link a check that shows little in order to leave `uncovered`, which is the vouching by appearance that 0017 set out to stop.
- **Follow the text, and leave such intents `uncovered`.** An intent with an outside trial could then never be delivered before the trial, though decision 0018 has deferred gates so that it can.
- **A status of its own between `uncovered` and `delivered`.** `delivered` already says that a deferred gate is open, and the report names which.

## What this does not show

- That a condition is worth observing. A vague condition covers a criterion as well as a sharp one. The criteria reviewer judges its words when the intent is confirmed.
- That anyone will look. `overdue` says so only after the limit.

## Consequences

- `MODEL.md` §5 and the intent status rules in `conformance/README.md` state the exception.
- New scenarios, each with a planted defect in both kernels: a deferred criterion with a condition and a limit and no obligation leaves its intent `delivered`; the same criterion on a hard or a soft gate leaves it `uncovered`; and an intent with only such a criterion is `unguarded`.
- The words "Not yet covered" beside the three criteria in `intents/` are about checks. They are part of confirmed intents, so they change only when those intents are next confirmed.

## What would show this wrong

- An intent reported `delivered` or `fulfilled` while a hard or soft criterion has no obligation.
- A deferred criterion with no obligation counted as met, or closed by anything but an observation that meets its schedule.
- A reader given only the report who takes such a criterion for a checked one.
- Projects moving hard criteria behind a schedule to leave `uncovered` without any check, with no reviewer objecting.
