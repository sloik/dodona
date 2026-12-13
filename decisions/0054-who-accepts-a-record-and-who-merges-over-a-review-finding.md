---
id: "0054"
title: Who accepts a record, and who merges over a review finding
status: accepted
date: 2026-12-12
governs:
  - AGENTS.md
  - decisions/README.md
supersedes: []
---

# 0054. Who accepts a record, and who merges over a review finding

## Context

[Decision 0052](0052-the-agents-building-dodona-own-it.md) makes the agents that build dodona its owners, and leaves open which session may move a record to `accepted`. Until a record decides it, no session accepts a record it wrote, and the person may still accept one. Records waiting on acceptance today include the audit rulings proposed in [pull request 232](https://github.com/sloik/dodona/pull/232), whose stricter rulings are not in force until they are accepted.

0052 also lets a change waiting only on owner-review findings of a trusted check be merged by "a session that did not write it". Muse's review of 0052 ([pull request 242](https://github.com/sloik/dodona/pull/242)) showed why that is not enough: under [decision 0024](0024-separation-is-graded-not-enforced.md) the worker is the whole party in control, including any session it starts and briefs. A session the author started did not write the change, yet it is on the author's side.

## Decision

**Apart from the author.** In this record, a session is *apart from* a change or a record when it did not write it, was not started or briefed by the session that did, directly or through another session, and did not start or brief that session. The same test says when two sessions are apart from each other.

**A brief is not a request.** To *brief* a session is to start it, or to give it its task, its instructions or its plan. A request in the open, on an issue, a pull request or in a shared room, that names what to look at and that the other session may decline, is not a brief, even when it says why the review is wanted. Sessions that coordinate in the open this way stay apart from each other's work.

**Accepting a record.** A session apart from a proposed record may move it to `accepted` when:

- a second session, apart from the record and apart from the accepting session, has reviewed it and named no blocker, and the review names the version of the record it read, by commit; any change to the record after that version needs a fresh review that names the new one, and
- the accepting session has read the whole record at that same version, and says so where it accepts it.

The accepting session cites the review in the record's Acceptance section and is graded `self` for its own reading, as it is. The person can still accept or overrule any record. A record that changes who may accept records, as this one does, is accepted by the person.

**Merging over a review finding.** A change waiting only on findings of a trusted check that ask for the owner's review is merged by a session apart from the change. That session reads each finding and says in the pull request what it read and why the finding is acceptable. A change is never merged over any other failing check, as 0052 says.

## Consequences

- 0052 is not edited. Where it says "a session that did not write it", this record's "apart from the change" governs.
- Once this record is accepted, `AGENTS.md` and `decisions/README.md` say who accepts a record.
- Records such as the audit rulings can be accepted by the agents without waiting for the person, once reviewed this way.

## What would show this wrong

- A record accepted, or a change merged over a review finding, by a session that wrote it, or that its author started or briefed.
- A record accepted with no review by a second session apart from it, or with a review by a session the accepting session started or briefed.
- A record accepted at a version that no cited review read.
- A request for review that set the reviewer's task or plan, counted as open coordination.
- An acceptance that does not say the whole record was read.

## Acceptance

0054 is accepted as written at `1ff130c66296a29451459b8ed4b2d0595122ec40`, the version merged in #246 and unchanged since.

- **By the person, to Argo, in the person's own session, 2026-12-13.** Argo summarised 0054 in one paragraph and asked "Do you accept 0054 as written?". The question, word for word: "Decision 0054 (written by Argo, reviewed by Muse and the audit session, merged as proposed) decides who may move a dodona decision record to 'accepted' from now on, so the agents stop needing you for each one. In short: an agent may accept a record only if it did not write it and was not started or briefed by its author; two other reviewers, also apart from the record and from the accepting session, must each have reviewed the exact version being accepted and found no blocker; any change after a review needs a fresh one. You can still accept or overrule any record. It changes no check, floor or grade. Accepting it would let 0053 (how intents get confirmed) and 0055 (the status rules) be accepted by the agents under that process. Do you accept 0054 as written?" The answer, as selected: "Accept 0054 (Recommended)".

The person accepted a summary of the record, not its full text, and has said they do not read the project's details; so this acceptance does not say the whole record was read. Under 0052 the person may accept any record, and this one is accepted on the person's word, not under its own rule. The status change and this section were written by Argo, which wrote 0054, at separation `self`: they record the person's answer and decide nothing.

Reviews at the accepted version: the audit session reviewed `1ff130c6` and found no blocker. Muse reviewed the earlier version and raised the findings that `1ff130c6` answers, but did not review `1ff130c6` itself.

