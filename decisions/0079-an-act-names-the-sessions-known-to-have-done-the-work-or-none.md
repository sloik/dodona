---
id: "0079"
title: An act names the sessions known to have done the work, or none
status: proposed
date: 2026-12-24
governs:
  - tools/confirm.py
  - records/README.md
supersedes: []
amends:
  - "0024"
  - "0053"
---

# 0079. An act names the sessions known to have done the work, or none

## Context

An act on the ledger names two sides: the actor, and the worker whose work it judges, each with an identity and a session. [Decision 0024](0024-separation-is-graded-not-enforced.md) grades the act `helper` only when both differ, and says that a missing fact counts against the level.

`tools/confirm.py` writes the text `not-recorded` as the worker's session, in confirmations and in match-check acts. That text admits that the fact is missing. A kernel can't know that. It sees a text that differs from the reviewers' session, and grades the act `helper` ([issue 469](https://github.com/sloik/dodona/issues/469)). [Decision 0076](0076-an-empty-identity-earns-no-separation.md) makes an empty session earn nothing, and doesn't reach this text, because it isn't empty.

**This project gains from the gap.** All six confirmations in its owner's ledger carry the text, and its floor for them is `helper`. Graded `self`, all six intents would be `draft`. This record is written by a session that works on this project, so it says so here.

The worker here is "the agents building dodona". That is a party of many sessions over weeks, so there is no single session to name. The history knows part of the answer: a commit can name the session that made it. On 2026-12-24, between 7 and 24 commits to each intent's file named one, and 3 to 9 named none.

dodona is still being built. A rule that would put this project back to `draft` before its tools can record the fact would stop the work that builds them.

## Decision

**1. A session field holds sessions or nothing.** No tool of this project writes a word there that stands for "unknown". Where nothing is known the field is empty, and 0076 grades the act `self`.

**2. Where the worker is a party, its session is every session known to have done the work the act judges.** For a confirmation that is the work on the intent: its file, at every commit up to the baseline confirmed. For a match-check act it is that and the work on the check: the files its obligation names. For an observation of a deferred criterion, as [0066](0066-in-a-project-its-agents-own-the-trial-session-records-a-deferred-gates-observation.md) proposes it, it is the work on what the criterion judges: the tool names those files beside the rule that says whose reports the observation rests on. The sessions are written as `workers:` and the names joined by `+`, in order, as the reviewers' sessions already are.

**3. The tool collects them, and the agent that starts the reviewers adds what it knows.** The tool reads the names that the commits give. A commit that names no session is shown by its identity, and the tool asks who made it. The answer is a session, or `unknown`. Which line of a commit names its session is configuration, because each agent's harness writes its own. A harness that has no name for its sessions can use any one plain name for the length of a sitting.

**4. A reviewer who is among the workers is refused.** The tool stops before a kernel is asked. That is what 0053 already demands of a reviewer, and today nothing compares the two.

**5. An unknown maker is shown and doesn't stop the entry, as long as at least one session is known.** The number of commits whose maker is unknown is shown before the entry is made. It is written beside the entry in `records/README.md`, also when it is zero, because the ledger alone would show a clean `helper`. The act then says: these reviewers are none of the sessions we know of. It doesn't say more than that, and neither may a text about it.

**6. From now on a commit names its session.** The check that compares a change with `main` refuses a commit to an intent, or to a file that an intent's checks name, that gives none. So the number of unknown makers can only stay or fall.

**7. The six confirmations already made stay as they are until each intent is next confirmed.** This is an interim rule. It ends for an intent with its next confirmation, and any change of an intent's criteria already asks for one. Until then `records/README.md` says, beside each, that the worker's session was never recorded and that `helper` rests on the reviewers' word alone. A repository check counts the entries with the old text and refuses a seventh.

## What this makes weaker

**Rule 5 reads 0024 less strictly than its words.** 0024 says a missing fact counts against the level, and an unknown maker is a missing fact: a reviewer could be that maker. By its words, one such commit would leave every confirmation at `self`, for good, because a commit already made can't be given a name. This record lets the act reach `helper` with the gap shown beside it. This project gains from that, as it gains from rule 7. The strict reading is the alternative to choose if the gain weighs more than the way out.

What stays: a reviewer declares in its report that it never worked on this repository (0053), and an act with no known session earns nothing.

## What this does not settle

- **The names stay declared.** An agent can leave out a session it knows of, or name one that never was. Only a harness out of the worker's reach could show otherwise ([decision 0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md)).
- **A kernel doesn't compare the lists.** It sees two texts that differ. An entry written by another tool, with a reviewer among its workers, is graded `helper`. Closing that needs a list in the act record and a change in both kernels. It is worth a record of its own once this one shows that the lists can be filled.
- **A session is not a mind.** Two sessions of one model, started by one agent, differ here and may still make the same mistake. 0024 has higher levels for that.

## Alternatives considered

- **A reserved word that kernels read as missing.** It is the smallest change, and honest about the old entries. It turns all six intents to `draft` on the day it is built, with no way back until a tool can record sessions. The order should be the other way round: first the tool, then stricter reading.
- **Leave the session empty from now on.** Honest too, and for this project it means that no confirmation can count. The fact is partly known, so leaving it out would say less than we know.
- **Name only the session that started the reviewers.** One session is easy to record. It would hide that others wrote the criteria, and a reviewer among those others would pass.
- **A list in the act record now.** This is where it should end. The record's fields are closed in both kernels, and claim C37 binds their sources, so it costs two kernels, scenarios and a recorded run before anything has shown that the lists are useful.
- **Confirm all six again as soon as the tool can.** It costs twelve reviewer sessions and changes no answer about the intents themselves. An intent that needs a new confirmation gets the better record with it.

## What would show this wrong

- An entry made after this is built whose worker's session is a text that names no session.
- An entry whose reviewers include a session that worked on what it judges.
- Commits whose maker is `unknown` that keep being made, so that the lists say less each time.
- A seventh entry with the old text, or a text that calls the six old confirmations separate without saying what is missing.

## Consequences

Nothing below is built, and until this record is accepted the tool writes what it writes today. Each check comes first and is seen to fail.

1. **`tools/confirm.py`** collects the sessions, asks about commits without one, refuses a reviewer among the workers, and writes the list or nothing. Tests cover each refusal, with a planted copy that drops it.
2. **`tools/check_repo.py`** counts the old text in the owner's ledger, and refuses an entry made under rule 5 without its number in `records/README.md`. The check on new commits goes where a change is compared with `main`, because a shallow copy of the repository has no history to read.
3. **`records/README.md`** and the briefs for reviewers say what the worker's session means and what it doesn't show.
4. **Projects that use dodona** keep writing the field themselves. The guide tells them what to put there, and that an empty one earns nothing.
