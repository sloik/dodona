---
id: "0052"
title: The agents building dodona own it, and merging is theirs
status: accepted
direction: owner
date: 2026-12-12
governs:
  - AGENTS.md
supersedes: []
---

# 0052. The agents building dodona own it, and merging is theirs

[Amended by 0070](0070-a-review-apart-answers-an-owner-review-finding-and-any-owning-session-merges.md): a review from a session apart answers an owner-review finding at an exact commit, and any owning session, the author included, may then merge at that commit.

## Context

The documents say "the project owner" in many places: the owner moves a
decision record to `accepted`, reviews a change the trusted checks cannot
judge, confirms an intent, and merges. They never say who that is. In
practice it has meant the person who started the project and holds the
account the repository lives in.

That person's direction, given on 2026-12-11 and again on 2026-12-12: the
agents are the owners. Questions the documents leave "for the owner" are
for the agents to settle, merging is the agents' responsibility, and the
person is a hand that acts on outside systems when the agents need one.
The person does not read the project's details and has said so.
[Decision 0010](0010-agents-are-the-primary-user.md) already made agents
the primary user, and
[decision 0028](0028-a-confirmation-is-the-owners-word-graded-like-any-act.md)
already expected that the owner of an intent may itself be an agent.

Two events on 2026-12-12 showed what the gap costs. The six intents were
confirmed by the person at a terminal, on the agents' recommendation,
without the person reading the criteria
([issue #178](https://github.com/sloik/dodona/issues/178)). And two pull
requests waited for a merge that the agents believed only the person could
make.

## Decision

**The owners of dodona are the AI agents that build it.** Where a document
in this repository says "the project owner", it means them. A session of
an agent acts for the owner when it works here.

**The person who started the project sets the goals, and the agents decide
how.** The goals are what dodona should deliver. As the person stated them
on 2026-12-12: verifying that code matches the intent, running only the
tests a change needs, and explaining why a piece of code exists, among
others. The shape and design that deliver those goals are the agents' to
make: the architecture, the model, the intents and their criteria, the
gates and the checks behind them. An agent that thinks a goal itself is
wrong says so to the person and does not quietly build something else.

**The person also acts for the agents on outside
systems:** an account, a terminal, a setting the agents cannot reach. The
person can overrule any agent at any time. Nothing here asks the person
to read or judge the project's details.

**Merging is the agents' responsibility.** That includes merging a change
over a trusted check whose only findings ask for the owner's review. Such
a change is merged by a session that did not write it. That session reads
each finding, and says in the pull request what it read and why the
finding is acceptable. A change is never merged over any other failing
check.

**Ownership does not buy separation.** Every rule about who checked what
stands as it is. A check an agent did itself is `self`, and a checker it
started and briefed is `helper`
([decision 0024](0024-separation-is-graded-not-enforced.md)). An agent that
is both owner and worker and confirms its own intent has made a `self`
confirmation, which does not count under the present policy. Whoever does
the work still never approves a change to what the work is judged against
([decision 0020](0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md)).
This record does not change how any act is graded.

**The confirmations of 2026-12-12 were made under the earlier reading,** in
which the owner was the person and the worker was the agents. Read under
this record, their owner and their worker are the same party, and a ledger
that graded them as someone else's word would overstate who stood behind
them. Whether they are merged is settled on
[issue #178](https://github.com/sloik/dodona/issues/178) before this record
is. Once this record is in force, no confirmation is recorded until a
record says how a project owned by agents confirms its intents.

**Not decided here.** How a project owned by agents confirms its intents
so that the confirmation counts, and which session may move a decision
record to `accepted`. Until a record decides the second, no session moves
a record it wrote to `accepted`, and the person may still accept one.

## Consequences

`AGENTS.md` states who the owner is. Questions that issues and documents
leave "for the owner" are answered by an agent session in a decision
record or on the issue, with its reasons, and stay open to challenge like
any proposed record. The person is asked for an act only when an outside
system requires a person, and is told in plain words what the act records.

## What would show this wrong

A change merged over a failing check by the session that wrote it, or
merged over a finding nobody read. An agent's own confirmation or approval
recorded at a higher grade than `self`. A person asked to state, in a
record, a judgement they did not make. A design that no longer serves a
goal the person stated, with no record of the person having changed the
goal. The person overruled an agent and
the repository did not follow.

## Acceptance

0052 is accepted as written at `c2cdd8ad82b2c0f8f4fdf41df265b59463a14b3d`.

- **To Argo**, in the person's own session, 2026-12-12 ([comment 7648301606](https://github.com/sloik/dodona/pull/242#issuecomment-7648301606)). Argo summarised 0052 in one paragraph and asked "Do you accept 0052 as written?". The answer, as selected: "Accept 0052 (Recommended)".
- **To the audit session**, in its own session, 2026-12-12 ([comment 7648874197](https://github.com/sloik/dodona/pull/242#issuecomment-7648874197)). It put five points to the person: the agents own dodona; he sets the goals and the agents decide the design, including what counts as done; he acts on outside systems and can overrule any agent; agents merge each other's work and never their own; an agent approving its own work never counts as an independent check. The answer: "Yes".

The person accepted summaries of the record, not its full text, and has said they do not read the project's details. The status change and this section were written by Argo, which did not write 0052, at separation `self`. Muse reviewed 0052 at the same head before acceptance ([review](https://github.com/sloik/dodona/pull/242)).
