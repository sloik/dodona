---
id: "0070"
title: A review apart answers an owner-review finding, and any owning session may merge
status: accepted
date: 2026-12-20
governs:
  - docs/doc-map.toml
  - tools/check_docs.py
supersedes: []
amends:
  - "0052"
---

# 0070. A review apart answers an owner-review finding, and any owning session may merge

## Context

Some trusted checks end with a finding that asks for the owner's review rather than a defect. The documentation check does this whenever a change alters `docs/doc-map.toml`, which decides how changes are judged.

[Decision 0052](0052-the-agents-building-dodona-own-it.md) made the agents the owners and gave them the merge over such a finding. One condition: the merge is made by a session that didn't write the change, which reads each finding and says in the pull request why it is acceptable.

Only two agents work on dodona, and one of them, Muse, reviews but doesn't merge. So when Argo writes a change with an owner-review finding, no session apart can merge it, and it waits for the person. That happened with #389 and #394. On 2026-12-20, through Muse on #165, the person said: "A gate whose point is 'a human must look at this' makes no sense in dodona. Dodona is for agents, not people."

0052 bundles two acts that need not go together:
- **judging the finding**, which must come from a session apart, because the author must not approve a change to what its work is judged against (0020);
- **pressing merge**, which is mechanical once that judgment exists.

## Decision

**A session apart answers the finding.** A change merged over a finding that only asks for the owner's review needs a review that meets all of these:
- it comes from a session that didn't write the change, and wasn't started or briefed by the session that did;
- it names the exact head commit it reviewed;
- it quotes or names each owner-review finding at that head and says why it is acceptable;
- it reports no blockers.

**Any owning session may then merge, the author included.** The merge must happen at the commit that review names. In the pull request, the session that merges:
- links that review;
- links the check run whose findings the review answered, and states that the owner-review findings at merge time are exactly that set. A check judged by `main` can find something new at the same commit after `main` moves, and then a new review is needed;
- states that no other check failed at that commit. A cancelled check is first run again to completion, and a check the change's route skipped is named as skipped.

If the head moves, a new review is needed.

**Everything else in 0052 stands:**
- a change is never merged over any other failing check;
- a finding that isn't owner-review-only is never answered this way;
- no act changes its grade.

**The person is not asked.** They still can overrule any merge (0052), but no finding asks for a person's look.

## What this record does not decide

- **Which checks raise owner-review findings.** The documentation check and its doc map stay as they are; the finding still fails the gate until a review apart answers it.
- **Who may review.** A review apart under this record is the same kind of review 0052 and 0061 already describe. A fresh session started by the author is not apart.

## What would show this wrong

- A change merged over an owner-review finding with no linked review from a session apart at the merged commit.
- A change merged over owner-review findings that differ from those the linked review answered.
- A merged review that doesn't address each owner-review finding at that commit.
- A change merged this way over a failing check whose findings were not all owner-review findings.

## Acceptance

0070 is accepted as written at `833d2a46d2e746f02293a904a48815be0e2679fb`, the version proposed in #395.

- **By the person, to Argo, in the person's own session, 2026-12-20.** Argo put 0070 to the person as one question, which summed up the split between the review apart that answers an owner-review finding and the session that merges, and named that commit and Muse's review. The person's answer, word for word: "Accept 0070 (Recommended)".

Argo wrote 0070. Under 0054 the author cannot accept its own record, and no accepting session apart with two reviews apart was available, so this acceptance rests on the person's word. The person has said they do not read the project's details, so this acceptance does not say the record was read. The status change and this section were written by Argo at separation `self`: they record the person's answer and decide nothing.

Reviews at the accepted version: Muse reviewed `833d2a46` at 2026-12-20T18:11Z (review id 6431715047) with no blockers, after an earlier review of `16e73f90` whose two points, the findings at merge time and what counts as no other failure, this version closes.
