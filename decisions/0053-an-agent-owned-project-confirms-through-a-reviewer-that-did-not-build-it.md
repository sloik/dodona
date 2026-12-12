---
id: "0053"
title: An agent-owned project confirms through a reviewer that did not build it
status: proposed
date: 2026-12-12
governs:
  - tools/confirm.py
  - records/README.md
supersedes: []
---

# 0053. An agent-owned project confirms through a reviewer that did not build it

## Context

[Decision 0028](0028-a-confirmation-is-the-owners-word-graded-like-any-act.md) records a confirmation as the owner's act. The act names the intent's owner as actor and its worker as worker. A kernel grades it `helper` because the two differ, and it counts while the policy floor for `confirm-baseline` is `helper` or below. dodona's floor is `helper`.

[Decision 0052](0052-the-agents-building-dodona-own-it.md) makes the agents that build dodona its owners. The owner and the worker of every intent are then one party. A confirmation by any of them is a `self` act, and it does not count. 0052 leaves open how such a project confirms so that the confirmation counts.

On 2026-12-12 the person who started the project typed six confirmations without reading the criteria, on the agents' recommendation. Three independent reviewers then found criteria in all six intents that were not what was meant ([issue #178](https://github.com/sloik/dodona/issues/178)), and the confirmations were withdrawn before they merged. Two things follow. A person who does not read the criteria cannot stand behind them. And a reviewer that did not write the criteria can find what their writers missed.

The person sets the goals ([0052](0052-the-agents-building-dodona-own-it.md)). Whether the criteria serve those goals is what a confirmation says.

## Decision

**A confirmation in a project its agents own is made by a confirming reviewer.** It is an agent session that:

- has made no change to the repository and took no part in writing or reviewing the criteria it confirms;
- is started and briefed by one of the owning agents, which makes it a `helper` in the sense of [decision 0024](0024-separation-is-graded-not-enforced.md), and is described as nothing more;
- is given the goals in the person's own words, the intent as a kernel resolves it (criteria, gates, the checks bound to each), and read access to the repository, and is not given the owning agents' view of whether to confirm.

**It confirms an intent only when it judges, for every criterion, that the words serve the goals and the bound checks would fail if the words were false.** Otherwise it reports what is wrong and records nothing. Its report, confirming or not, is posted where the owning agents coordinate before any entry is written.

**The entry names the reviewer.** The actor's `id` stays the intent's owner, because the reviewer acts for the owner. The actor's `session` names the reviewer's session, and the entry is committed in a change whose description links the reviewer's report. The worker stays the intent's worker. A kernel therefore grades it `helper`, which is what it is: someone other than the worker, started and briefed by the worker, says so.

**The reviewer runs `tools/confirm.py` itself.** In an agent-owned project, an agent at that terminal is not confirming for the owner; it is the owner's reviewer. The terminal requirement of 0028 stays, and the command gains a way to name the reviewer's session in the entry, shown in the preview.

**Nothing here changes a floor or a grade.** The floor for `confirm-baseline` stays `helper`. A confirmation by an owning agent that also worked on the intent stays `self` and does not count. A stronger confirmation still waits for a harness out of the worker's reach ([0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md)).

**The person is never asked to confirm criteria.** The person can still overrule any confirmation, as 0052 says, and is asked to act only where an outside system needs a person.

## Consequences

- dodona's intents can leave `draft` without the person reading them, and each confirmation says who stood behind it.
- `tools/confirm.py` needs a way to put the reviewer's session in the entry and show it in the preview, with a test and a planted defect that drops it, before any entry is made this way.
- `records/README.md` describes the confirming reviewer and how its report is linked.
- Every corrected criterion is confirmed afresh: a confirmation stops counting when anything behind it changes (0028).

## What would show this wrong

- An entry made this way whose session is not a reviewer that meets the conditions above, or whose report is missing.
- A reviewer that had changed the repository, or helped write the criteria, confirming them.
- A confirmation made this way graded above `helper`.
- A confirmed criterion later found not to be what was meant, where the report shows the reviewer did not check it against the goals or its checks.
