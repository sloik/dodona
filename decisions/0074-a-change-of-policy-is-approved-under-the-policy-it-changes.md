---
id: "0074"
title: A change of policy is approved under the policy it changes
status: accepted
date: 2026-12-23
governs:
  - conformance/README.md
  - protocol/README.md
  - MODEL.md
supersedes: []
amends:
  - "0055"
---

# 0074. A change of policy is approved under the policy it changes

[Amended by 0084](0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md), once that record is accepted and built: the act names the change, with the policy it replaces, and a later act can end it. So most old approvals no longer count for a way back to an older policy.

## Context

[Decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 2 asks for an approving act when the policy a status is judged under differs from the reference policy. The act is of kind `change-policy`, its target is the judged policy's identity, and it counts at or above "the floor". The kit's contract reads that as the floor of the **judged** policy, the one that holds the change ([conformance/README.md](../conformance/README.md), the project doubt `the policy differs from its reference and no change of policy counts`).

So a change can lower the bar for its own approval. In a trial, a policy lowered its `change-policy` floor from `apart` to `self`. The worker then approved it alone, and both kernels reported the project as `passed`. With the floor left at `apart`, the same kind of act did not count ([issue 430](https://github.com/sloik/dodona/issues/430); graded `helper`). The report still said that the policy differs from its reference, and writing the act needs access to the owner's ledger.

Both kernels follow the contract, so this is a fault in the rule. A kernel also could not do better with what it is given: a request names the reference policy by its identity only, and an identity does not say what the floor was.

## Decision

**An act that approves a change of policy is judged by the reference policy, the one in force before the change.** The floor it must reach is the reference policy's `change-policy` floor. A floor has two parts, the least level and, where the policy states one, the least source of the facts, and the act must reach both. Whatever else a policy may say about who can approve, such as which attestors are trusted, is read from the reference policy too when such an act is graded. Nothing in the judged policy takes part. Everything else about the status is still judged under the policy handed over, as 0055 says.

**The site hands over the reference policy itself.** Beside `reference_policy_identity`, the request carries `reference_policy`: the reference policy in the form the judged policy is handed over in, from the same read of the reference line. A kernel works out its identity and stops with `bad-input` when that is not the `reference_policy_identity` in the request, when no such identity is given, or when the policy does not have the shape a judged policy must have. A site therefore cannot name one reference and hand over the floor of another by mistake.

**The reference policy carries its own `authored_identity`,** the digest of the full reference file, whenever the judged policy carries one. It belongs to the identity a kernel works out, so a site that leaves it out of `reference_policy` alone gets `bad-input`. A site that leaves it out of the named identity too never sees the two policies compare as the same, which can hold a project back and never passes it by itself.

**What happens in each case:**

| Case | Result |
|---|---|
| The two policies are the same | Nothing is asked, as now |
| They differ, and an act reaches the reference's floor | The change counts, as now |
| They differ, and an act reaches only the judged policy's floor | It does not count. The doubt `the policy differs from its reference and no change of policy counts` stays |
| They differ, and the request holds no `reference_policy` | No act can count, because the floor is unknown. The same doubt stays |
| They differ, and the reference's floor asks for `attested` or `checked` facts | No act can count today, because a request names no attestor and an act's facts are only declared. The same doubt stays |
| The reference states no `change-policy` floor | The floor is `helper`, the default of [decision 0077](0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md) |
| The reference is missing or cannot be read | 0055 rule 1's doubt, as now. This includes a project's first policy, until it is on the reference line |

**A change that raises the floor needs only the reference's floor.** The stricter floor applies from the moment the new policy is the reference. Asking for the higher of the two would let a proposal set the terms of its own approval, which is the fault this record removes, only in the other direction.

**A reference without a floor gets the default of any policy without one.** [Decision 0077](0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md) makes that `helper`. If 0077 is not accepted, it stays `apart`, as [decision 0024](0024-separation-is-graded-not-enforced.md) and row 6 of [decision 0050](0050-which-text-governs-where-the-normative-texts-disagree.md) say, and no act can reach that today.

## What this does not show

- **That the reference line is protected.** Whoever can change that line can change the policy without any act, as 0055 says. The site protects it.
- **That the owner's ledger is protected.** An act is graded by what it declares. Someone who can write the ledger can still declare an act at `helper`, so a reference floor of `helper` or below stops less than one of `apart`.
- **That an approval is used once.** The act names the policy it approves and not the policy it replaces. When the reference line has moved on, an old approval still counts for a change back to that older policy, if it reaches the present reference's floor. That was so before this record. The default of 0077 is one that a helper reaches, so it can happen in every project that states no floor. It needs a rule of its own ([issue 444](https://github.com/sloik/dodona/issues/444)).
- **That a weaker policy is harmless before it is approved.** The intents are still judged under it, and only the project's status is held back.

## Alternatives considered

- **The stricter of the two floors.** It also closes the hole, but a change that raises the floor above what anyone can reach could then never be approved.
- **Only the floor in the request, not the whole policy.** It is smaller. A kernel could not check it against the reference's identity, though, and any later field about who may approve would need another field in the request.
- **Refuse every policy that lowers the floor.** A project may have a good reason to lower it. What matters is that the reason is approved under the old bar.
- **Leave it.** The report does show the difference, but its status says `passed`, and that is what gets acted on.

## What would show this wrong

- A project reported as `passed` whose policy differs from its reference, where no approving act reaches the reference's floor.
- A field of the judged policy that changes whether the act approving that policy counts.
- A request whose `reference_policy` does not match its `reference_policy_identity`, judged without an error.
- A site that sends the judged policy as its own reference on a commit that is not on the reference line.
- A change that raises the floor and is refused although its act reaches the reference's floor.

## Consequences

Everything below comes with the change that builds this record. Until that has merged, both kernels and the kit follow 0055 rule 2 as it stands. The cases come first, and the ones that ask for something new are seen to fail.

1. **The kit:** the contract's request shape and that doubt, `tools/project_status.py`, and a native case for each row of the table and for each `bad-input`. The trial's case, a floor lowered from `apart` to `self` and approved at `self`, is the first.
2. **Both kernels,** each with planted defects: one reads the judged policy's floor, one takes the stricter of the two, one treats a missing `reference_policy` as `self`, one reads a missing floor as `self`, one leaves the floor's fact source unread, and one skips the identity check. The floor's level and its fact source are the only things about who may approve that a native status reads from a policy today, and for each there is a case where the judged policy says something else. A policy file can also name the attestors it trusts, and no status is given them. The change that makes a status read such a field adds with it the case where the two policies differ in that field, and a planted defect that reads it from the judged policy.
3. **This repository's site** sends `reference_policy`, and with either policy the fact source its file asks for, as `change_policy_source`. Before, that part of a floor was only listed among the fields that no rule reads, and the reference's list isn't looked at. The check that every status request names its reference line also asks for it, so that a builder that forgets it is noticed.
4. **[MODEL.md](../MODEL.md) §5 and [protocol/README.md](../protocol/README.md)** say which policy's floor counts.

This project's own status does not change: its floor is `apart` in both places, and nothing can attest `apart` yet.

## Acceptance

Accepted as written at `15fea4388208790753436663af581432c78ceae8` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/0080-build` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "**An act that approves a change of policy is judged by the judged policy, the one that holds the change.**" The key was sealed on #165 before the reviewer started (comment 8102592701, SHA-256 `8683746299aff002842ee214dbc9dfb31e24d98d121d461837aecc474b4b6cdb`) and revealed with the full review after it.
