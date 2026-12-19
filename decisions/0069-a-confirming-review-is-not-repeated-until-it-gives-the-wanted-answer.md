---
id: "0069"
title: A confirming review is not repeated until it gives the wanted answer
status: proposed
date: 2026-12-19
governs:
  - records/README.md
  - records/confirmation-brief.md
  - tools/confirm.py
supersedes: []
amends:
  - "0053"
---

# 0069. A confirming review is not repeated until it gives the wanted answer

## Context

[Decision 0053](0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md) has an owning agent start two fresh sessions, a purpose reviewer and a checks reviewer, to confirm an intent's criteria. A review that confirms its planted control is discarded.

0053 doesn't say what happens next in three cases:
- a reviewer confirms its control and is discarded;
- a reviewer refuses a real criterion;
- a reviewer never finishes, or its report can't be read.

The owning agent starts the reviewers, so it could start one after another until one confirms. That would choose the reviewer by its answer. [Decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md) closed the same gap for the reviewers of decision records, by listing every attempt and letting the first valid review stand.

The person asked for a soft rule with fallbacks rather than a hard one: only two agents work on dodona, and starting new sessions is the expected way to find reviewers (#165, 2026-12-18).

## Decision

**Every attempt is listed.** For each intent and each role, the posted reports list every reviewer session started, with:
- the brief and goals commits it was given;
- its control, quoted after the review;
- its verdict on the control and on each criterion;
- whether it was discarded and why.

A later reader can then see whether a reviewer was chosen by its answer.

**The first valid review for a role stands.** A review is valid when it refused its control and its report is complete. For that intent, at that commit, it is the review for its role.

**A refusal is answered by a change, never by another reviewer.** If the valid review refuses a criterion, the owning agents change the criterion, its gate or its checks. Every changed criterion is then reviewed afresh at the new commit, as 0028 requires. They don't start another reviewer for the same role at the same commit. If the owning agents think the refusal is wrong, they say so in the coordination issue and ask the person, who can overrule it (0052).

**A discarded or unfinished review is replaced.** When a reviewer confirms its control, it is discarded, as 0053 says. When it doesn't finish or its report can't be read, it is unfinished. Either way, the owning agent starts a fresh session for that role, with a new control. The discarded or unfinished attempt stays listed. Nothing a discarded or unfinished reviewer said about the real criteria is used.

**The fallback order:**
1. **A fresh session started by an owning agent** that didn't build the intent's criteria, as 0053 says. This is the default.
2. **A fresh session started by the other owning agent,** when the first built the criteria or has started two discarded or unfinished reviewers for that role in a row. A run of failures may come from how the reviewers are started, so another starter is tried.
3. **The person is asked,** when two fresh sessions from each starter have been discarded or left unfinished for the same role at the same commit. The intent stays `draft` meanwhile.

**Nothing here changes a floor or a grade.** Every reviewer stays `helper`, and a confirmation still needs both roles' valid reviews to confirm every criterion.

## What this record does not decide

- **The brief itself.** It stays the fixed brief 0053 created.
- **How controls are written.** That stays as 0053 says. This record only requires each attempt to have its own control.
- **Reviewers of decision records.** Those are 0061's.

## What would show this wrong

- A confirmation whose reports don't list every attempt for each role.
- A second reviewer started for a role at a commit whose first valid review refused a criterion.
- Something a discarded or unfinished reviewer said used toward a confirmation.
- The fallback order skipped, or the person not asked when the third step is reached.

## Consequences

1. **`records/README.md` and `records/confirmation-brief.md`:** say how attempts are listed and when a reviewer is replaced.
2. **`tools/confirm.py`:** the preview shows the listed attempts' report links beside the two valid reviews. A test refuses a confirmation whose report links name a second valid review for the same role at the same commit, with a planted defect showing that refusal can fail.
