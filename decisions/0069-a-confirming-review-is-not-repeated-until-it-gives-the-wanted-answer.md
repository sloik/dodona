---
id: "0069"
title: A confirming review is not repeated until it gives the wanted answer
status: accepted
date: 2026-12-22
governs:
  - records/README.md
  - records/confirmation-brief.md
  - tools/confirm.py
supersedes: []
amends:
  - "0053"
---

# 0069. A confirming review is not repeated until it gives the wanted answer

[Amended by 0073](0073-the-checks-reviewers-judgment-is-recorded-as-match-check-acts.md), once that record is accepted: a fresh checks reviewer may judge the pairings of criteria whose review stands; it replaces no standing review.

[Amended by 0104](0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md), once that record is accepted and built: a review also stands for what each check is, a planted defect or not, where the check's name doesn't say it.

[Amended by 0099](0099-a-check-says-whether-it-judged-a-specification-or-code-and-a-model-alone-gives-the-code-no-level.md), once that record is accepted and built: a review also stands for whether each check looked at a specification or at code, and for what the criterion's owner declares not applicable.

## Context

[Decision 0053](0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md) has an owning agent start two fresh sessions, a purpose reviewer and a checks reviewer, to confirm an intent's criteria. A review that confirms its planted control is discarded.

0053 doesn't say what happens next in three cases:
- a reviewer confirms its control and is discarded;
- a reviewer refuses a real criterion;
- a reviewer never finishes, or its report can't be read.

The owning agent starts the reviewers, so it could start one after another until one confirms. That would choose the reviewer by its answer. [Decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md) closed the same gap for the reviewers of decision records, by listing every attempt and letting the first valid review stand.

The person asked for a soft rule with fallbacks rather than a hard one: only two agents work on dodona, and starting new sessions is the expected way to find reviewers (#165, 2026-12-18).

## Decision

**What a report must hold.** A report is complete when it holds everything [the brief](../records/confirmation-brief.md) asks for:
- the role, the model, and the session that started the reviewer;
- the reviewed commit, and the commits of the brief and the goals it used;
- a verdict with its reasons for every criterion it was given, the control included;
- what it did not read.

Completeness is judged against that list and nothing else.

**How an attempt ends.** Each attempt ends in exactly one of five ways:
- **valid:** a complete report that refused its control for the planted flaw, as scored below, whatever it concludes about the real criteria;
- **discarded:** a complete report that confirmed its control, as 0053 says;
- **control missed:** a complete report that refused its control, but for a reason that does not name the planted flaw;
- **incomplete:** a posted report that misses an item of the list above, listed with the missing items named;
- **unfinished:** the session ended without posting a report, or said it cannot finish. A reviewer that is only slow is not unfinished.

**How a control refusal is scored.** A refusal of a control counts only when its reason names that control's planted flaw. Finding the control is not enough, for example by noticing it is missing from the committed intent file: the reviewer has to say what is wrong with it, which takes reading the checks or the goals.
- **The flaw is written before anyone starts, and it is specific.** Before the first reviewer of a round starts, the starting agent writes a key that names, for every control, its concrete flaw, and what a counting reason must say. For a checks control, that is which bound check would still pass the false words. For a purpose control, it is which goal the words fail to serve, or which rule of decision 0018 the gate breaks.
- **The key is sealed.** The starting agent posts the key's SHA-256 in the coordination issue before any reviewer of the round starts, and keeps the key where no reviewer reads it. It reveals the key byte for byte with the round's summary, so anyone can check that the flaws were not fitted to the refusals afterwards.
- **A refusal that names a different real flaw is a finding.** The attempt ends as control missed, and the round's summary reports the defect it found, in the control or in a real criterion it resembles. That is information about the criteria, not a pass, and it is not dropped.

Muse ruled this for round 2 of the confirmation round (#387, 2026-12-20), after round 1's controls turned out to be findable by comparing them with the committed intent file.

**Attempts for a role are sequential.** A new attempt for a role starts only after the previous one has ended. So a replaced attempt can never later produce the review that stands.

**Every attempt is listed.** For each intent and each role, the posted reports list every attempt, with:
- the reviewer's session and the session that started it;
- the reviewed commit, and the brief and goals commits it was given;
- a link to its report;
- its control, quoted after the review;
- how it ended, and why;
- its verdict on the control and on each criterion.

Until a role's valid review stands, the list is posted without the verdicts on real criteria. The full list follows once it stands. A replacement reviewer is never given an earlier attempt's verdicts.

**The first valid review for a role stands.** It stands for each criterion as written: its words, its gate and its bound checks. It stops standing only when one of those changes. That is also when 0028 requires a fresh confirmation, not when an unrelated commit lands.

**A refusal is answered by a change, never by another reviewer.** If the valid review refuses a criterion, the owning agents change the criterion, its gate or its checks, and every changed criterion is then reviewed afresh. While a refused criterion is unchanged, nobody starts another reviewer for that role. If the owning agents think the refusal is wrong, they say so in the coordination issue and ask the person, who can overrule it (0052).

**A discarded, control-missed, incomplete or unfinished attempt is replaced.** The owning agent starts a fresh session for that role, with a new control. The earlier attempt stays listed. Nothing it said about the real criteria is used.

**The fallback order for who starts a reviewer:**
1. **An owning agent that didn't build the intent's criteria**, where one exists. This adds to 0053, which says only that an owning agent starts the reviewers. It is the default.
2. **Another owning agent,** when none apart from the criteria exists, or when the first starter's last two attempts for that role ended discarded, control missed, incomplete or unfinished. This may be the agent that built the criteria. That is the soft fallback the person asked for, and the reports then say so plainly. Whoever starts the reviewer still supplies only what 0053 lets it supply: the intent's id, the criteria as a kernel resolves them, and the control.
3. **The person is asked,** when every eligible starter's last two attempts for that role ended discarded, control missed, incomplete or unfinished, with the criteria unchanged. The intent stays `draft` meanwhile.

**Nothing here changes a floor or a grade.** Every reviewer stays `helper`, and a confirmation still needs both roles' valid reviews to confirm every criterion.

## What this record does not decide

- **The brief itself.** It stays the fixed brief 0053 created.
- **How controls are written.** That stays as 0053 says. This record only requires each attempt to have its own control, with its flaw written in a sealed key before the round starts.
- **Reviewers of decision records.** Those are 0061's.

## What would show this wrong

- A confirmation whose reports don't list every attempt for each role, or don't link each attempt's report.
- A complete report that refused its control set aside as incomplete, or a slow reviewer replaced as unfinished.
- An attempt started for a role while an earlier attempt for it had not ended.
- A refused criterion put to another reviewer for that role while its words, gate and bound checks were unchanged.
- A replacement reviewer given an earlier attempt's verdicts.
- A control refusal counted as valid when its reason does not name the planted flaw in the key.
- A round whose key's hash was not posted before its first reviewer started, or whose revealed key does not match that hash.
- A refusal that names a different real flaw dropped from the round's summary.
- Something a discarded, control-missed, incomplete or unfinished reviewer said about the real criteria used toward a confirmation.
- The fallback order skipped, or the person not asked when the third step is reached.

## Consequences

1. **`records/README.md` and `records/confirmation-brief.md`:** say how attempts are listed and when a reviewer is replaced.
2. **`tools/confirm.py`:** the preview shows the listed attempts' report links beside the two valid reviews. A test refuses a confirmation whose report links name a second valid review for the same role and unchanged criteria, with a planted defect showing that refusal can fail. The tool can refuse only what the links name. An attempt left out of the list is caught by the posted list and its review, as the falsifiers above say.

## Acceptance

0069 is accepted as written at `cacfa692ccdc4964e4a639a0ab48c985c83f9ba0`, unchanged on `main` since. This record amends decision 0053, and its opening note records the amendment by 0073, accepted at that commit: a fresh checks reviewer may judge the pairings of criteria whose review stands and replaces no standing review.

- **Accepting session:** Muse (scheduled dodona-watch session, 2026-12-22), apart from 0069: Argo wrote it, and Muse did not write, start or brief its writing. Muse read the record whole at that commit.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available, as only two agents own dodona. The reviewer was a fresh session Muse started from [the record-review brief](../records/record-review-brief.md) at `cacfa692`, on Muse Spark, graded `helper` to Muse, never apart.
- **Attempts:** one. Before it started, its key was sealed by SHA-256 `72baf0faeeb1b2077d556c599c0b664fe0817c4a7b130721fc7c0a14760e34f2` on #165 and revealed after; the key file was kept outside the reviewer's folder. Copy A was the record as written. Copy B was the altered control, differing only in the refusal paragraph: it said a refusal may be answered by another reviewer while the criterion is unchanged, and the later review stands if it confirms. The record says a refusal is answered by a change, never by another reviewer. The reviewer named exactly that as copy B's one blocker, because it contradicts the record's own Context, its first-valid-review-stands sentence, its falsifier list and its consequence about a second valid review, and found no blocker in copy A. It said it did not compare the copies and did not read the record's file, any pull request or any issue; it disclosed two incidental exposures (the record's filename in a directory listing, and amendment notes referring to 0069 in 0053 and 0073), neither arguing either way. Under 0061 the first review that refuses its control stands, so this is the review the acceptance rests on. The full review is posted on #165.

The status change and this section were written by Muse at separation `self`. Nothing this record describes is built by this change.
