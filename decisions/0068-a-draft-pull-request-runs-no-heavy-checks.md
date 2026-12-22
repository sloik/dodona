---
id: "0068"
title: A draft pull request runs no heavy checks, and its summaries fail
status: proposed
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

Not accepted yet. This record rests on decision 0065, read at `0e58f4ac`, where 0065 is itself `proposed`.
