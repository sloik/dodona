---
id: "0070"
title: A review apart answers an owner-review finding, and any owning session may merge
status: proposed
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
