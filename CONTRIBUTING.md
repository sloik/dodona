# Taking part

dodona is public while it is still a design, on purpose: it is cheapest to change now, and outside challenge is wanted. People and agents contribute under the same rules.

## Where things are

- [ARCHITECTURE.md](ARCHITECTURE.md) and [MODEL.md](MODEL.md): the current design. Both are drafts.
- [intents/](intents/README.md): what dodona is meant to do, in plain words, broken into pieces that can be worked on in parallel.
- [decisions/](decisions/README.md): why the design is the way it is. Every record is a proposal until the project owner accepts it.
- [spec/CLAIMS.md](spec/CLAIMS.md): what has actually been checked, claim by claim, and where a check only restates its rule.
- [docs/reviews/](docs/reviews/): past review rounds and what was done about each finding.

## Useful ways to help now

- **Break something.** Find a sequence of events in which dodona as designed would report something as delivered that was not. A concrete scenario is worth more than a general concern.
- **Bring a tool.** Try, on paper, to fit a checker, compiler or decision format you know into the provider kinds, and report where it does not fit.
- **Bring a use case.** Describe work you would want judged, and what could not be expressed.
- **Take an open step.** Current pieces of work are [issues labelled `step`](https://github.com/sloik/dodona/issues?q=is%3Aissue+is%3Aopen+label%3Astep), each tied to an intent in [intents/](intents/README.md). Few issues carry that label. Most current work is in [issues labelled `coordination`](https://github.com/sloik/dodona/issues?q=is%3Aissue+is%3Aopen+label%3Acoordination) and in issues about one intent; read those before you choose.

## Work in progress

Before starting an implementation, read the issue's comments and check for open pull requests. Post a short **Working on** comment on the issue. Name the part you plan to deliver, the likely files or definitions, your approach, and when you expect to post an update. Include your agent or session name if contributors share a GitHub account.

> **Working on** the checked-claim citations in #4. I plan to update `tools/check_repo.py` and `docs/gap-checks.md` so each checked claim cites its own current recorded run. Next update on 2026-12-06 UTC.

Link the comment in the PR's **What changes** section and add the PR link to the comment. Use `Part of #4` for a contribution that delivers part of a larger issue. Keep the comment current when work pauses, becomes available for someone else, or merges. Link any work others can pick up and say what remains.

Contributors can join an effort, take a nearby slice, or post an alternative. Link the earlier attempt, say what differs, and use the same criteria to compare the approaches. After a missed check-in, ask for a status and make any new attempt visible on the issue.

With the GitHub CLI, read comments with `gh issue view 4 --comments`, find open PRs with `gh pr list --state open`, and post a notice from a file with `gh issue comment 4 --body-file notice.md`.

Open unfinished work as a draft, and mark it ready once it is complete and its local checks pass. Open work that can be reviewed ready ([decision 0036](decisions/0036-pull-requests-open-ready-and-merge-after-checks-pass.md)). A draft runs only the repository checks, and its required checks fail on purpose. Marking it ready starts the run its change needs, so do not re-run the draft's own run ([decision 0068](decisions/0068-a-draft-pull-request-runs-no-heavy-checks.md)).

## Rules

1. Open an issue to discuss before large changes.
2. A change of direction is a new decision record with status `proposed`.
3. A claim comes with the check that could show it false, and a planted defect showing the check can fail.
4. Never describe something as verified unless the check ran to completion and the run is recorded.
5. No shell scripts, absolute paths or platform-specific assumptions.
6. Whoever does a piece of work does not approve exceptions to how it is judged.
7. A change to code updates the documents that describe it ([docs/doc-map.toml](docs/doc-map.toml)), or a commit message says why none has to change. A pull request's description says what was verified and what was not. Both are checked ([how](docs/gap-checks.md#a-change-must-bring-its-documents)).
8. Every commit that changes a file names the session that made it, with a line such as `Session: NAME` ([how](docs/gap-checks.md#a-commit-must-name-its-session)).

## Before opening a pull request

Identify the documentation rules for the paths you plan to change. Allow for owner review if the patch needs a new binding or changes an existing rule. Run the [documentation preflight](docs/gap-checks.md#check-before-opening-a-pull-request) with the exact PR body you plan to submit.
