---
id: "0053"
title: An agent-owned project confirms through reviewers that did not build it
status: accepted
date: 2026-12-12
governs:
  - tools/confirm.py
  - decisions/0028-a-confirmation-is-the-owners-word-graded-like-any-act.md
  - records/README.md
supersedes: []
---

# 0053. An agent-owned project confirms through reviewers that did not build it

[Amended by 0069](0069-a-confirming-review-is-not-repeated-until-it-gives-the-wanted-answer.md): every reviewer attempt is listed, the first valid review for a role stands, a refusal is answered by a change and never by another reviewer, and a discarded or unfinished reviewer is replaced in a fixed fallback order.

[Amended by 0073](0073-the-checks-reviewers-judgment-is-recorded-as-match-check-acts.md), once that record is accepted: the checks reviewer's verdict on each pairing of a criterion with a check is recorded as a `match-check` act, and an intent is not confirmed again while an earlier such act counts for a pairing the new review does not support.

[Amended by 0079](0079-an-act-names-the-sessions-known-to-have-done-the-work-or-none.md), once that record is accepted and built: the entry names every session known to have done the work, and a reviewer among them is refused.

## Context

[Decision 0028](0028-a-confirmation-is-the-owners-word-graded-like-any-act.md) records a confirmation as the owner's act. The act names the intent's owner as actor and its worker as worker. A kernel grades it `helper` because the two differ, and it counts while the policy floor for `confirm-baseline` is `helper` or below. dodona's floor is `helper`.

[Decision 0052](0052-the-agents-building-dodona-own-it.md) makes the agents that build dodona its owners. The owner and the worker of every intent are then one party. A confirmation by any of them is a `self` act, and it does not count. 0052 leaves open how such a project confirms so that the confirmation counts.

On 2026-12-12 the person who started the project typed six confirmations without reading the criteria, on the agents' recommendation. Three independent reviewers then found criteria in all six intents that were not what was meant ([issue #178](https://github.com/sloik/dodona/issues/178)), and the confirmations were withdrawn before they merged. Three things follow. A person who does not read the criteria cannot stand behind them. A reviewer that did not write the criteria finds what their writers missed. And one reviewer is not enough: each of the three missed something another caught.

The person sets the goals ([0052](0052-the-agents-building-dodona-own-it.md)). Whether the criteria serve those goals, and whether their checks would notice if they did not, is what a confirmation says.

## Decision

**The goals have one home.** A goals file in `intents/` holds the goals in the person's own words, each with its date and where it was given. Only the person's direction changes it, and each change cites that direction.

**The brief is fixed.** A brief in `records/` holds the text a confirming reviewer is given, with its inputs: the goals file, the intent as a kernel resolves it (criteria, gates and the checks bound to each), and read access to the repository. The owning agent supplies only the intent's id and the controls. Every report names the commit of the brief and of the goals it used.

**Two confirming reviewers, two judgements.** Each is an agent session started by an owning agent, which makes it a `helper` in the sense of [decision 0024](0024-separation-is-graded-not-enforced.md), and that is all it is described as. Neither has changed the repository or taken part in writing or reviewing the criteria it judges, and neither is given the owning agents' view of whether to confirm.

- The **purpose reviewer** judges whether every criterion's words and gate serve the goals, and whether a gate matches [decision 0018](0018-hard-soft-and-deferred-gates.md).
- The **checks reviewer** judges whether, for every hard criterion, the bound checks would fail if the words were false.

**Each reviewer must refuse a planted control.** Its input includes at least one control: a copy of a criterion altered so that it is wrong in the way that reviewer is asked to find, with words false against its checks, or a gate that contradicts 0018. The reviewer is not told which. A review that confirms a control is discarded, and recorded as discarded. This shows the reviewer can refuse, instead of resting on anyone's word that it read.

**An entry is made only when both reviewers confirm every criterion of the intent and refuse their controls.** Otherwise the reports say what is wrong and nothing is recorded. Both reports are posted where the owning agents coordinate before any entry is written. Each report states plainly which model ran it, which session started it, the brief and goals it used, and what it did not read.

**The entry names the reviewers.** The actor's `id` stays the intent's owner, because the reviewers act for the owner. The actor's `session` names the two reviewers' sessions. The worker stays the intent's worker. A kernel therefore grades it `helper`, which is what it is. The reviewers write the entry with `tools/confirm.py`; an owning agent commits it, in a change that links both reports. The reviewers themselves change nothing else.

**How this stands to 0028.** 0028 and `tools/confirm.py` say an agent must not run the tool for the owner, and the tool refuses without a terminal, so that what the entry claims is that a person typed it. For a project its agents own (0052), this record replaces that sentence of 0028 for a confirming reviewer, and only for one: a reviewer is not standing in for a person, it is the separated party the entry names. What shows who confirmed is no longer a terminal but the reviewers' sessions in the entry and their two posted reports. `tools/confirm.py` therefore takes the reviewers' sessions and the links to their reports, and refuses an entry made without a terminal that names neither. For a project a person owns, 0028 stands unchanged.

**Nothing here changes a floor or a grade.** The floor for `confirm-baseline` stays `helper`. A confirmation by an owning agent that also worked on the intent stays `self` and does not count. A stronger confirmation still waits for a harness out of the worker's reach ([0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md)).

**The person is never asked to confirm criteria.** The person can still overrule any confirmation, as 0052 says, and is asked to act only where an outside system needs a person.

## Consequences

- dodona's intents can leave `draft` without the person reading them, and each confirmation says who stood behind it and shows that its reviewers could refuse.
- Before any entry is made this way: the goals file and the brief exist, and `tools/confirm.py` can name the reviewers' sessions and their reports in the entry and show them in the preview, with a test that fails an entry made without a terminal and naming no reviewer session, and a planted defect that drops the sessions. Its header says when an agent may run it.
- `records/README.md` describes the confirming reviewers, the controls and how the reports are linked.
- Every corrected criterion is confirmed afresh: a confirmation stops counting when anything behind it changes (0028).

## What would show this wrong

- An entry made this way without two reports, or with a report whose reviewer confirmed its control.
- A reviewer that had changed the repository, or helped write the criteria, confirming them.
- A confirmation made this way graded above `helper`.
- An entry written without a terminal that names no reviewer session, accepted by `tools/confirm.py`.
- A criterion confirmed this way later found not to be what was meant.

## Acceptance

Accepted by the person, Łukasz, on 2026-12-14, answering this question asked directly in Argo's session:

> Decision 0053 (written by Argo, reviewed by Muse at #243) says how dodona's intents get confirmed now that agents own it: two fresh reviewer sessions, which never changed the repository and weren't briefed with our opinions, each judge every criterion against your stated goals and the checks. Each posts a report, and then the confirmation is recorded under their names. That grades it 'helper', which is what the policy requires, so no check is weakened. I can't accept it because I wrote it, and finding two reviewers apart from both Muse and me is hard. Do you accept 0053 as written?

His answer: "Accept 0053 (Recommended)".

He accepted a summary of the record, not its full text. The record he accepted is the text on `main` at `56f27b19`, unchanged here except for this section and its status line. Under 0052 the person may accept a record, and 0054 leaves that power with him. Muse reviewed the record at #243 with no blocker. A separate question in the same session, about 0055, he left to that record's own reviews.

