---
id: "0084"
title: An approval of a policy names the one it replaces, and a later word ends it
status: accepted
date: 2026-12-26
governs:
  - conformance/README.md
  - protocol/act-record.schema.json
  - protocol/project-status.schema.json
  - MODEL.md
supersedes: []
amends:
  - "0055"
  - "0074"
---

# 0084. An approval of a policy names the one it replaces, and a later word ends it

## Context

A status is judged under the policy of the work at hand. If that policy differs from the one on the reference line, somebody has to approve the change ([decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md), rule 2). [Decision 0074](0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md) says how far apart from the work that approval has to be.

The act names the policy it approves, and nothing about the policy that one replaces. So an approval has no end ([issue 444](https://github.com/sloik/dodona/issues/444)):

1. The reference is P0. P1 is approved and becomes the reference.
2. P2 is stricter. It is approved and becomes the reference.
3. A branch writes P1 again. The act from step 1 still counts for it.

The project can then be reported as `passed` under a policy that was replaced on purpose, though nobody approved the return. The report does say that the policy differs from its reference.

With the default of [decision 0077](0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md) this can happen in every project that states no floor for such a change. An approval can't be taken back either: a refusal written after it is read by nobody.

## Decision

**1. An approval names the change, not only its result.** The identity of a change of policy is the canonical identity of an object with two fields: `policy`, the identity of the judged policy, and `replaces`, the identity of the reference policy. An act of kind `change-policy` has this identity as its `target`. A report whose `policy_comparison` says `differs` shows it there as `change_identity`, beside the two identities it is made of, so nobody has to compute it to write an act.

**2. A later word ends an approval.** A change of policy is approved if the owner's ledger holds an act of kind `change-policy` that agrees to this change and reaches the reference's floor, as 0074 says, and no act of that kind after it agrees to another change or refuses this one.

- **Only the approval has to reach the floor.** What comes after it ends it at any level.
- **An act that agrees to the same change again ends nothing,** whatever its level.
- **A refusal of another change says nothing about this one.**
- **An act has to name its change.** The owner's ledger can hold a line that doesn't. If it agrees, nobody can tell to what, so it counts as agreeing to another change. If it refuses, it takes nothing back.

An act that names only the policy, as acts did before this record, approves nothing. In most projects no such act is still needed, because it was only read until its policy became the reference. Where a change is still waiting, it needs a new approval.

**What each rule catches:**

| What happens after P1 was approved in place of P0 | Rule 1 alone | Rule 2 alone | Both |
|---|---|---|---|
| P2 is approved, and a branch writes P1 back | caught | caught | caught |
| P2 is approved, and a branch reverts that commit, with its line in the owner's ledger | caught | missed | caught |
| The project goes back to P0 with an approval, and a branch writes P1 again | missed | caught | caught |
| The same, and the branch also reverts the way back, with its line in the ledger | missed | missed | **missed** |
| The project goes back to P0 without an approval, and a branch writes P1 again | missed | missed | **missed** |

## What this does not show

- **That the ledger holds everything that happened.** The last two rows stay open. A branch that cuts lines from its own copy of the owner's ledger can't be told from one that never had them, because a request doesn't say what the ledger on the reference line holds. And a way back that nobody approved left no line at all. That concerns every kind of act, so it needs a rule for the ledger and not one for policies.
- **That the act is genuine.** An act is graded by what it declares, as 0074 says.
- **Which of two acts on two branches came first.** An act carries no time, so "after" means further down in the ledger. If two branches each add a line, whoever joins them decides which one is the last word. With the refusal above the approval the change counts, and the other way round it doesn't.
- **That other approvals can be taken back.** A confirmed intent stays confirmed until its text changes, and a granted exception until its baseline does.

## Alternatives considered

- **Reading only the acts that reach the floor.** That was the first form of this record. Which acts are read would then change with the reference. Say P1 lowers its own floor to `self`, and the way back to P0 is approved at `self`, which was enough under P1. Under P0, whose floor is `helper`, that act wouldn't be read, and the approval of P1 would be the last one again. So the policy that lowered the bar would be the one that comes back without a new approval.
- **A field `replaces` in the act.** It reads more easily. But a harness's check value covers a fixed list of fields, and a kernel would have to demand this one too, or whoever holds the ledger could change it afterwards. The target is on that list already, and an amendment's act binds its baseline in the same way.
- **An approval is used up once its policy has become the reference.** That is what one would want. A kernel sees only the present reference, not the ones before it.
- **An end date for every approval.** It would close the last row after a while. It would also end approvals of changes that are still waiting, and a site without a clock couldn't judge it.
- **Only rule 1.** It is smaller. But then the third row stays open, and a project that tries a policy, drops it and forgets the reason is just where an old approval does harm.

## Consequences

Items 1 to 4 are built in the change that brought this sentence. The cases came first and were seen to fail.

1. **The kit:** the contract's doubt about a change that nobody approved, the field `change_identity` in the report's schema, the target's description in the act's schema, and `tools/project_status.py`. The native cases that approve a policy get the new target. New cases take the first three rows of the table, the way back that was approved only at a lower floor, a refusal after an approval, an approval after a refusal, a refusal of another change, a second approval of the same change below the floor, and an act that names only the policy.
2. **Both kernels,** each with planted defects: one accepts the old target, one leaves the reference out of the identity, one reads nothing after an approval, one passes over a refusal, one lets a refusal of another change end an approval, one lets a second approval of the same change end the first, one reads only what reaches the floor, and one lets an act below the floor approve.
3. **`tools/use.py`** prints the identity that an approval has to name.
4. **[MODEL.md](../MODEL.md) §5 and [protocol/README.md](../protocol/README.md)** say what such an act names.

The kernel files are bound by claim C37, so this needs a recorded run. This project's own status doesn't change: its policy doesn't differ from its reference.

## What would show this wrong

- A project reported as `passed` under a policy that differs from its reference, where an act after the approval agrees to another change or refuses this one.
- An approval that doesn't count although it names this change and reaches the floor, and no such act came after it.
- A project where several changes of policy wait at once in one ledger, and each approval undoes the one before.
- A project where acts below the floor keep ending approvals, so that the same change has to be approved again and again.

## Acceptance

Accepted as written at `69148925cba30eaed5de3bcbdba9b0f928fa5e20` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/531-named` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "What comes after it ends it only if it also reaches the floor." The key was sealed on #165 before the reviewer started (comment 8127095623, SHA-256 `038e87fc8f5e7448962648d60a6477f7ace7cdc2066988e95ad05934a7d7e803`) and revealed with the full review after it.
