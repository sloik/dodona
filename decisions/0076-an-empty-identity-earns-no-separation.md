---
id: "0076"
title: An empty identity or session earns no separation
status: proposed
date: 2026-12-24
governs:
  - MODEL.md
  - conformance/README.md
  - kernel/src/acts.rs
  - kernel2/acts.js
supersedes: []
amends:
  - "0024"
---

# 0076. An empty identity or session earns no separation

## Context

[Decision 0024](0024-separation-is-graded-not-enforced.md) grades how separate an act was from the work it judges. The first step up the scale, `helper`, needs a fact: the actor is not the worker, by identity and by session. A fact that is missing counts against the level.

An empty identity is treated today as a fact that is present. An intent that names no worker has the empty worker `""`. A `confirm-baseline` act that also names an empty worker, with a session of its own, matches that intent, and its actor and session differ from the empty ones, so the act grades `helper` and meets the default floor for confirming ([issue 459](https://github.com/sloik/dodona/issues/459)). An intent that never says who did the work can therefore show a confirmation as separate from the worker.

The same hole is open through the session. With both identities named and different, an act whose actor session or worker session is empty still grades `helper` in both kernels today, although 0024 asks for a different actor **and session** on record. A session left out entirely is already graded `self`, as malformed; an empty one earns more than a missing one.

Nothing on record supports either. Granting an amendment is already refused when the intent's worker is empty, so one kind of act treats an unnamed worker as no one to be separate from, and another treats it as someone the actor is separate from.

## Decision

**An act where either identity or either session is empty grades `self`.** The two identities are the worker the act is judged against and the actor who performed the act, and each side also has a session. If any of the four is the empty string, or is not given where the record allows it to be left out, no separation is earned, whatever the other side, the brief, the attempts or the make say. The claim, where the record makes one, is still kept and shown, as 0024 provides; it is not counted as the grade.

Separation is a comparison, and an empty identity names nobody to compare, as an empty session names no sitting to compare. A different session from nobody's session, a session different from an empty one, and a brief nobody issued show nothing about who did the work. `self` is also what 0024 gives an act with nothing recorded, and an empty identity or session records nothing about that side of the comparison.

**The floor then does what it does with any `self` act.** Where policy sets a floor above `self` for that kind of act, the act does not take effect: an intent confirmed only by such an act stays a draft, an exception granted by such an act is not granted, a deferred gate closed by such an act stays open, and a change of policy approved by such an act is not approved. Where the floor is `self`, the act takes effect as before, graded `self`.

**A confirmation already on a ledger that relied on this stops counting.** Grades are worked out when a ledger is read, not stored in it, so no entry is rewritten or removed: the entry stays as history, and the act it records grades `self` from the change on. An intent whose only confirmation met its floor through an empty identity returns to draft in the report until a confirmation names both the worker and the confirmer and meets the floor. The same holds for the other kinds of act: what such an act held up is shown as not held up, from the first report after the change, with no act of anyone's in between. Nothing already reported is recalled; a reader who kept an older report holds a report made under the old grading, and the new report is the one that says what holds now.

A project whose intents never named a worker feels this all at once: every intent confirmed through the empty worker returns to draft at the first report after the change. The way out is to name the worker, then confirm again.

Naming the worker afterwards does not repair the old act. A confirmation binds to the baseline it confirmed, and the worker is part of what the act was judged against; the repair is a new act that names both identities, not a reading of the old one as if it had.

## Alternatives considered

- **Refuse the act, as granting an amendment is refused today.** A confirmation naming an empty worker would then be no act at all, rather than an act at `self`. But 0024 counts the acts there must be and gives a missing act `self`, so refusing and grading `self` reach the same floor; grading keeps the act, its claim and its attempts on record, where a refusal would leave a gap a reader cannot tell from an act nobody performed. The amendment refusal stays as it is until a record of its own settles whether it too becomes a grade.
- **Grade it `helper`, and say so in the report.** The grade would still meet the default floor for confirming, so an intent with no named worker would still be confirmed as separate from nobody. A note beside a grade that takes effect does not undo the taking effect.
- **Require every intent to name a worker.** That is a wider change: an intent may be written before anyone is assigned to it, and naming a worker who did not do the work would earn separation against a fiction. This record settles only what an empty identity earns, which is nothing, whenever it appears.
- **Let a confirmation already on a ledger keep counting.** Its grade would then depend on when it was written, and two ledgers with the same entries would report differently according to their age. A grade is worked out from the entries; keeping the old answer for old entries makes the report a history of the grading rules rather than a statement of what holds.

## What this does not show

- That a named worker did the work, or that a named actor is who the record says. Identities are declared until a harness can attest (0024); this record removes only the case where there is no identity to declare.
- That two different names are two different parties. One party under two names still grades `helper` on declared facts, as 0024 states plainly.

## Consequences

- `MODEL.md` and the separation rules in `conformance/README.md` state that an empty identity or an empty session on either side grades `self`, for every kind of act the scale applies to.
- Both kernels grade such an act `self`. This changes files that claim C37 binds, so it needs a recorded run, taken when the change is made and not while another kernel change is waiting on its own run.
- New scenarios, each with a planted defect in both kernels: a confirmation of an intent with an empty worker, by an actor with its own session, grades `self` and the intent stays a draft under the default floor; the same confirmation under a floor of `self` takes effect graded `self`; an act whose actor identity is empty grades `self` however its session differs; an act with both identities named and different but an empty session on either side grades `self`; and a ledger holding a confirmation that met its floor only through an empty identity reports the intent as a draft.
- The case "an empty worker identity cannot authorize an authored gate change" keeps its answer, and gains the confirmation form of the same shape beside it, so the two kinds of act are judged by cases of the same shape.

## What would show this wrong

- An act graded above `self` where the worker's or the actor's identity or session is empty or not given.
- An intent reported as confirmed, an exception as granted, a deferred gate as closed or a change of policy as approved, where the only act that met the floor did so through an empty identity.
- A ledger entry rewritten or removed to make such an act count, or a report that grades the same entries differently according to when they were written.
- A project that cannot name its worker for a reason this record did not weigh, and so cannot confirm an intent at any floor above `self`, where naming a worker is not open to it.
