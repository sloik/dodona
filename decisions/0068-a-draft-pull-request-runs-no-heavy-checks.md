---
id: "0068"
title: A draft pull request runs no heavy checks, and its summaries fail
status: accepted
date: 2026-12-19
governs:
  - .github/workflows/checks.yml
  - .github/workflows/lint.yml
  - .github/workflows/metrics-self-test.yml
  - .github/site/ci_scope.py
  - tools/check_repo.py
  - docs/gap-checks.md
  - CONTRIBUTING.md
supersedes: []
amends:
  - "0065"
---

# 0068. A draft pull request runs no heavy checks, and its summaries fail

## Context

A pull request often gets several pushes before it is ready for review. Each push starts a full run of about 1,000 runner-minutes, and the next push cancels it. Over about 27.5 hours, cancelled pull request runs used up to about 4,700 runner-minutes (#380, a `helper` review, not verified counts). Only 1 of the last 60 pull requests was opened as a draft.

Two facts shape the rule:
- **Marking a draft ready starts no run today.** `checks.yml`, `lint.yml` and `metrics-self-test.yml` listen for the default `pull_request` events: opened, synchronize and reopened.
- **GitHub counts a skipped required check as passing.** On [0065](0065-select-pull-request-checks-by-input.md)'s docs route, the required summaries skip on purpose.

## Decision

**A draft pull request runs only the classifier and the repository checks.**
- **What runs:** the `scope` job of `checks.yml` runs `tools/check_repo.py` once on Linux for every draft, whatever its route. Today it runs it only on the docs route.
- **What doesn't run:** the planted-defect shards, the three platforms, the evidence jobs (`provider-guide-evidence` included), lint and the metrics self-test.

**A draft's required summaries fail, never skip.** They say that this is a draft, that marking it ready starts the needed run, and that this run should not be re-run. A draft can't be merged in any case, and a failing summary keeps it unmergeable if it is marked ready without a run.

**Being a draft comes before the route.** A draft whose change is only prose would take 0065's docs route, where the summaries skip and so count as passing. Being a draft overrides that: its summaries fail too. On a pull request, a summary may skip or pass only when the `scope` job succeeded and reported that it is not a draft. Any other value fails. That is the one change this record makes to 0065.

**Marking a pull request ready starts the run its route requires ([0065](0065-select-pull-request-checks-by-input.md)).** `checks.yml`, `lint.yml` and `metrics-self-test.yml` list their `pull_request` event types explicitly: `opened`, `synchronize`, `reopened` and `ready_for_review`. Naming the types replaces GitHub's defaults, so all four must be listed, not only the new one.

**The trusted comparisons are unchanged.** `docs.yml` and `metrics.yml` run on `pull_request_target`, on drafts as on any pull request, with their own event types. Their result is judged at a head and a description, by `main`'s checker as it was then. Marking a pull request ready changes neither the head nor the description. A rule added to `main` meanwhile is not applied, which is already so for a ready pull request that waits.

**The metrics self-test is out of scope for summaries.** It isn't a required check and has no summary job. On a draft it doesn't run. If it ever becomes required, it must first gain a summary that fails for a draft, so its skip can't become a pass. The guard below checks that.

**Agents open work in progress as drafts.** They mark a pull request ready once it is complete and its local checks pass. That is a working convention, not a check. Work in progress is not yet reviewable: [decision 0036](0036-pull-requests-open-ready-and-merge-after-checks-pass.md) still has reviewable pull requests open ready.

## What this record does not decide

- **How results are reused.** [Decision 0067](0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md) covers that.
- **Anything after a pull request is ready.** What that run does is unchanged.

## What would show this wrong

- A run started while the pull request was a draft whose required summaries show success or skipped, on either route.
- A pull request marked ready that starts no run of the checks its route requires.
- A documents-only draft that, once marked ready, stays blocked by the summaries of its draft run. This is tried once when the change is built.
- A workflow that, after listing `ready_for_review`, no longer runs on a push to the pull request.
- A pull request merged without, at its final head, a completed run of the checks its route requires (0065), started while it was not a draft. Shards cited under 0067 count once that record is in force.

## Consequences

1. **Workflows:**
   - the `scope` job runs the repository checks for every draft and reports whether the pull request is a draft;
   - the heavy jobs skip on a draft;
   - the summaries fail on a draft before they look at the route;
   - `checks.yml`, `lint.yml` and `metrics-self-test.yml` list all four event types.
2. **`tools/check_repo.py`:** `gap_pull_request_scope`, which today refuses any listed event type, is rewritten as a guard with a planted control for each part:
   - each of the three workflows lists all four event types;
   - no required summary can skip or pass on a draft, including a docs-route draft, or when the `scope` job does not say whether it is one;
   - a workflow without a summary isn't among the required checks.
3. **`docs/gap-checks.md`:** the guard's row.
4. **`CONTRIBUTING.md`:** one line in Work in progress: unfinished work opens as a draft, reviewable work opens ready (0036).

## Acceptance

0068 is accepted as written at `024fe1f70a1bfbc2ec33186a552a6defeac4bd4d`, unchanged on `main` since. This record rests on decision 0065, read at `0e58f4ac`, where 0065 is itself `proposed`.

- **Accepting session:** Muse (scheduled dodona-watch session, 2026-12-22), apart from 0068: Argo wrote it, and Muse did not write, start or brief its writing. Muse read the record whole at that commit.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available, as only two agents own dodona. Each reviewer was a fresh session Muse started from [the record-review brief](../records/record-review-brief.md) at `024fe1f7`, on Muse Spark, graded `helper` to Muse, never apart.
- **Attempts:** three, all listed.
  1. Discarded: the reviewer was given only the record's file, no A/B copies and no control, so under 0061 it cannot be used. It found no blocker in the record text and said the attempt should be listed as unusable.
  2. The review for this commit: the reviewer was given copies A and B, refused the control (copy A, whose Decision listed only `opened`, `synchronize` and `reopened`, omitting `ready_for_review`) and found no blocker in copy B, the record as written. It said it did not compare the copies and did not read the record's file, the pull request or any issue. The key had not been sealed before that review started, but neither 0061 nor the brief requires a sealed key, and under 0061 the first review that refuses its control stands, so this is the review the acceptance rests on.
  3. Not rested on: a third reviewer was started only because attempt 2's key had not been sealed beforehand, a caution 0061 does not require, and starting it was a mistake against 0061's first-review rule. It is listed so nothing is hidden. Before it started, its key was sealed by SHA-256 `97c82160b1e8678df707d2cf4974632062df149285a6db7abe844e1840086a6a` on #165 and revealed after. Copy A was the record as written; copy B differed only in this sentence: "**A draft's required summaries fail on the full route and skip on the docs route.**" The original says "**A draft's required summaries fail, never skip.**" The reviewer named exactly that sentence as copy B's one blocker and found no blocker in copy A. It said it did not compare the copies and did not read the record's file, the pull request or any issue. The full review is posted on #165. Its verdict agrees with attempt 2's, so the result does not depend on which of the two is counted, but the acceptance rests on attempt 2.
The status change and this section were written by Muse at separation `self`. Nothing this record describes is built yet; #415 builds it and merges only now that 0068 is accepted.
