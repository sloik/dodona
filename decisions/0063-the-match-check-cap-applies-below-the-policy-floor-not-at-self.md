---
id: "0063"
title: The match-check cap applies below the policy floor, not at self whatever the floor
status: proposed
direction: owner
date: 2026-12-19
governs:
  - MODEL.md
  - decisions/0024-separation-is-graded-not-enforced.md
  - conformance/README.md
supersedes: []
---

# 0063. The match-check cap applies below the policy floor, not at self whatever the floor

## Context

Two texts disagreed, and issue 250 kept the disagreement open on purpose. MODEL.md §5 said "Anything resting on an act at `self` is at most `asserted`, whatever floor policy sets", and decision [0024](0024-separation-is-graded-not-enforced.md) said the same in its Cap bullet. Both kernels, the conformance contract and decision [0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 3 applied the narrower rule: a criterion is capped at `asserted` while any pairing of it with a check is below the policy's `match-check` floor. A pairing with no agreed `match-check` act is at `self`, so a floor of `self` capped nothing, and the published trace of this project showed `sampled` and `bounded` while every pairing stood at `self`. Decision 0055 named this "not ruled here" and left it to its own issue; decision [0050](0050-which-text-governs-where-the-normative-texts-disagree.md) kept the row open until a scenario or a ruling decided it.

The wider cap was measured before this record was written, by applying it to both kernels in a scratch checkout and running the kit. A new status scenario expecting `asserted` for a passed `bounded` check with no `match-check` act under a floor of `self` failed on both kernels as they stand (222 of 223 scenarios matched on each, the new one the only mismatch). With the cap applied, 12 of the 223 kit scenarios changed their shown levels — 36 expected fields, every one a level above `asserted` becoming `asserted`, or the headline criterion changing on the tie that creates. In a real project the effect is wider than in the kit: no tool writes a `match-check` act today, so every pairing is at `self`, and every criterion showing above `asserted` would drop to `asserted` until such acts exist and are recorded for each pairing.

Argo, the owner with the deciding vote, ruled on 2026-12-19 (coordination issue 165): correct the prose. The cap applies below the policy's `match-check` floor, as both kernels already do; MODEL.md §5 and decision 0024 change to say so. The reasons given were the two facts above — no tool writes `match-check` acts, so the wider cap would drop every shown level to `asserted` and re-baseline the scenarios — and that this strictness belongs in each project's policy, where dodona's other floors live. Because the ruling narrows a written rule, it is recorded here as a decision that amends 0024, not as a quiet text edit.

## Decision

**The cap is the floor's, and only the floor's.** A criterion with any pairing whose best agreed `match-check` act is below the policy's `match-check` floor shows at most `asserted`. A pairing at `self` is below every floor above `self`, so a project that sets the floor at `helper` or higher gets exactly the wider cap for pairings nobody stands behind. A project that sets the floor at `self`, or leaves it out, asks for no cap, and a passed check may show above `asserted` while its pairing stands at `self`.

**Nothing is hidden by this.** The pairing's level is still graded, still counted among the acts there must be, and still shown in the separation headline, weakest act and count included. What changes is only which text governs the shown level: the floor a project states, not a cap above every floor.

**The texts are brought into line in the same change.** MODEL.md §5 and decision 0024's Cap bullet now state the floor rule and say plainly that a floor of `self` caps nothing. The conformance contract already stated it and now names this record. A status scenario, `a_pairing_at_self_is_capped_only_below_the_floor`, pins the ruled behaviour beside the existing floor scenario: under a floor of `self` a passed `bounded` check with no `match-check` act shows `bounded` with the pairing reported at `self`, and each kernel carries a planted defect that applies the wider cap, which that scenario catches. No kernel behaviour changes; the kernels already did this.

**What does not change:**

- Decision 0055 rule 3 stands as written; this record settles the question it left open, in the direction its rule already took.
- The other acts keep their floors and their effects: a confirmation below its floor leaves the intent a draft, a grant below its floor does not take effect, an observation below its floor leaves the gate open, a policy change below its floor does not take effect.
- An amended criterion is still at most `asserted` for the part amended.
- Separation is still graded and never multiplied into the evidence level, and an act with no record is still at `self`.

## Consequences

- A project that wants nobody's-word pairings held to `asserted` sets `match-check` floor `helper` or above in its policy and pays for it there, visibly, instead of every project paying by default while no tool can write the act that would lift the cap.
- This project's own policy floor for `match-check` is `self`, so its trace may keep showing `sampled` and `bounded` with every pairing at `self`; the separation headline says so beside those levels. Raising this project's floor is a policy change for the owner, not a consequence smuggled in by this record.
- When a tool starts writing `match-check` acts, nothing here needs revisiting: the acts lift pairings above `self`, and a floor above `self` then caps only the pairings still below it.
- The kit gains one scenario and each kernel one planted defect; no scenario is re-baselined and no shown level anywhere changes.

## What would show this wrong

- A criterion capped at `asserted` for a pairing at `self` under a floor of `self`, in either kernel or in the contract's words.
- A criterion showing above `asserted` while a pairing of it is below the floor policy sets.
- A pairing at `self` missing from the separation headline, or counted as apart or better.
- MODEL.md, decision 0024 and the conformance contract stating different caps again.
