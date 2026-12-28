---
id: "0079"
title: An act names the sessions known to have done the work, or none
status: accepted
date: 2026-12-24
governs:
  - tools/confirm.py
  - tools/sessions.py
  - records/sessions.toml
  - records/README.md
  - renovate.json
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

**3. The tool collects them, and the agent that starts the reviewers adds what it knows.** The tool reads the names that the commits give. A commit that names no session is shown by its identity, and the tool asks who made it. The answer is a session, or `unknown`. Which line of a commit names its session is configuration, because each agent's harness writes its own. A harness that has no name for its sessions can use any one plain name for the length of a sitting. A service that makes changes which no agent chose or wrote, such as an update bot, gives its own name. An agent names its session, whatever program it commits with.

**4. A reviewer who is among the workers is refused.** So is one who made any other commit that the tool can see, on whatever branch and also after the state that is judged. The tool stops before a kernel is asked. That is what 0053 already demands of a reviewer, and today nothing compares the two. With rule 6 it also follows that a session which judged doesn't commit the entry: its commit would rule it out of every later one. An agent that works on the project commits it, as the brief for a confirming reviewer already says.

**5. An unknown maker is shown and doesn't stop the entry, as long as at least one session is known.** The number of commits whose maker is unknown is shown before the entry is made. It is written beside the entry in `records/README.md`, also when it is zero, because the ledger alone would show a clean `helper`. The act then says: these reviewers are none of the sessions we know of. It doesn't say more than that, and neither may a text about it.

**6. From now on a commit names its session.** The check that compares a change with `main` refuses a commit that changes a file itself and names none. It asks this for every file, not only for the ones an entry judges today. Which files a check names is known only after a run, and rule 4 needs every session that changed this repository. A commit made before the rule reached its branch isn't asked. So the number of unknown makers can only stay or fall.

**7. Entries made before this is built stay as they are.** There were six confirmations when this record was written, and more entries have been made since with the tool as it was. For a confirmation this is an interim rule. It ends with the next confirmation of that intent, and any change of an intent's criteria already asks for one. An observation is made once, so it keeps the text. `records/README.md` says, beside each of these entries, that the worker's session was never recorded and that `helper` rests on the word of whoever judged. A repository check names them one by one and refuses the old text in any other.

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
- An entry made after this is built that holds the old text, or a text that calls the older entries separate without saying what is missing.

## Consequences

Each check below came first and was seen to fail. All of it reaches `main` in one change, and only once this record is accepted.

1. **`tools/confirm.py`** collects the sessions, asks about commits that name none, refuses a reviewer who changed this repository, and writes the list. It refuses an entry about work that no known session did, which would be graded `self`. Tests cover each refusal, with planted copies that drop them.
2. **`tools/sessions.py`** reads the names from the history, and [`records/sessions.toml`](../records/sessions.toml) says which lines of a commit message give one.
3. **`tools/check_docs.py`**, which compares a change with `main`, asks each commit for its session. That can't be done in `tools/check_repo.py`, because a shallow copy of the repository has no history to read. The two files that rule 6 is read with now count as deciding how a change is judged, so a change to them needs a review by a session apart from its author.
4. **`tools/check_repo.py`** holds the owner's ledger and the table in [`records/README.md`](../records/README.md) together: a list of names in every act, or nothing; one row for each entry; the old text only in the entries made before this; and no reviewer among the workers.
5. **`records/README.md`** and the briefs for reviewers say what the worker's session means and what it doesn't show. The briefs ask each reviewer for the name its harness knows it by.
6. **Projects that use dodona** write the field themselves. [The guide](../docs/first-run.md) says what to put there and that an empty one earns nothing.
7. **[`renovate.json`](../renovate.json)** puts `Session: renovate` into each commit of the update bot. Without that line, the check in 3 would refuse every update it proposes, and nobody could add it without rewriting the bot's commit.

## Acceptance

Accepted as written at `64b1dc28891503db99ad08f7e9b18dfd6a5dea6a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/0079-stack` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "5. An unknown maker is shown and doesn't stop the entry, even when no session is known." The key was sealed on #165 before the reviewer started (comment 8142904059, SHA-256 `53a40c8f575e493829d62edc8b4601fe61cb988d74f782460a27a940b7c3eea1`) and revealed with the full review after it.
