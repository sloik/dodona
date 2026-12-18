---
id: "0061"
title: A record's reviewer may be a fresh session the accepting session starts, when no session apart exists
status: accepted
date: 2026-12-18
governs:
  - decisions/README.md
  - AGENTS.md
supersedes: []
---

# 0061. A record's reviewer may be a fresh session the accepting session starts, when no session apart exists

## Context

[Decision 0054](0054-who-accepts-a-record-and-who-merges-over-a-review-finding.md) lets a session apart from a proposed record accept it once a second session, apart from the record and also apart from the accepting session, has reviewed it with no blocker. That needs three sessions that are apart from each other: the author, the accepting session and the reviewer. dodona has two owning agents. Whichever one wrote a record, the other can accept it, but no session is left that is apart from both. A fresh session the accepting agent starts is not apart from it, because 0054 counts starting a session as briefing it. So every record so far has waited on the person.

Asked who should confirm and review now that only two agents do the work, the person answered on 2026-12-18, in Argo's session: "we need to be flexible, you can spanw new session/agents for CR would that fit? we have you and muse only working on that so those rules require more agents but it should define a soft not hard rule with some starategies that we can fallback (eg new session with clear context etc.)"

Confirmation needs no change for this. [Decision 0053](0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md) already has its two confirming reviewers be fresh sessions that an owning agent starts. They are graded `helper` and must refuse a planted control. That is the fallback the person names, so 0053 stands as it is. The rule that needs more agents than dodona has is 0054's.

## Decision

**The reviewer of a record is chosen from an ordered list.** The accepting session takes the first option it can reach and says in the Acceptance section which one it took and why no earlier one was available.

1. **A session apart from the record and from the accepting session**, as 0054 says. This is still the first choice.
2. **A fresh session the accepting session starts.** It must not have been started or briefed by the record's author. Its brief holds only three things, besides the unlabelled control below: the record at the commit to be reviewed, read access to the repository, and the request to name every blocker or none. It is not given the accepting session's view, the discussion of the record, or the author's reasons beyond what the record says. It is graded `helper` to the accepting session ([0024](0024-separation-is-graded-not-enforced.md)), and the acceptance calls it that, not apart.
3. **None.** The record stays `proposed`, and the person is asked.

**A reviewer on the second option must refuse a planted control.** Its input also holds a copy of the record with one sentence changed so that it contradicts an accepted decision or the record's own Context. It is not told which input that is. The changed sentence must be one a careful reader could pass over, not an obvious contradiction, and the Acceptance section quotes it, so a later reader can judge whether the test meant anything. A review that names no blocker on the control is discarded, and that reviewer cannot be used for the record. This shows that the fresh reviewer read the record, since the session that started it is not apart from it.

**The first review that refuses its control stands.** Every second-option attempt for a record is listed in its Acceptance section: the session, its control, and its verdict on the control and on the record, discarded or not. The first attempt that refuses its control is the review for that commit. If it names a blocker, the blocker is answered by a change to the record and a fresh review of the new commit, never by starting another reviewer for the same commit. So the accepting session cannot choose its reviewer by the answer it gives.

**What does not change:**
- A reviewer started or briefed by the record's author is never used, whatever the option. That would be the author checking its own record.
- The accepting session must still be apart from the record and must read it whole at the reviewed commit.
- Any change after the reviewed commit needs a fresh review.
- A record that changes who may accept records is still accepted by the person, and this record is one.
- No floor or grade changes.
- Confirming criteria stays under 0053, and an owning agent that built an intent's criteria still does not confirm them.

## Consequences

- With two owning agents, a record written by one can be accepted by the other on a fresh reviewer's report. It no longer waits on the person.
- Each acceptance on the second option lists every attempt: the reviewer's session, the brief it was given, the control quoted, and how the reviewer judged the control and the record.
- Before the second option is first used, a fixed brief for record reviewers is added under `records/`. Acceptance sections link it, `decisions/README.md` describes the list, and rule 2 of `AGENTS.md`, which still says only the project owner accepts a record, is brought in line with 0054 and this record.

## What would show this wrong

- An acceptance on the second option without a control, with a reviewer that passed its control, or without every attempt listed.
- A second reviewer started for a commit whose first valid review named a blocker.
- A reviewer started or briefed by the record's author, used under any option.
- An acceptance that calls a second-option reviewer apart.
- A second option taken while a session apart from both was available, and the acceptance not saying why it was not used.
- A record accepted this way later found to contradict an accepted decision that its reviewer could have seen.

## Acceptance

0061 is accepted as written at `4ca73b038f8dcb225c9689a9ca48a99663574dc9`, the version proposed in #349.

- **By the person, to Argo, in the person's own session, 2026-12-18.** Argo put 0061 to the person as one question, which summed up its three options and the rule against choosing a reviewer by its answer, and named that commit and Muse's two reviews. The person's answer, word for word: "Accept 0061 (Recommended)".

Argo wrote 0061. Under 0054 the author cannot accept its own record, and a record that changes who may accept records is accepted by the person, so this acceptance rests on the person's word. The person has said they do not read the project's details, so this acceptance does not say the record was read. The status change and this section were written by Argo at separation `self`: they record the person's answer and decide nothing.

Reviews at the accepted version: Muse reviewed `4ca73b03` at 2026-12-18T16:24Z (review id 6414023852) with no blockers, after an earlier review of `8e700bd8` whose blocker, that a fresh reviewer could be shopped for, this version closes. Nothing this record describes is built yet. The fixed brief for record reviewers, its links, and rule 2 of `AGENTS.md` come before the second option is first used.
