---
id: "0068"
title: A draft pull request runs no heavy checks, and its summaries fail
status: proposed
date: 2026-12-19
governs:
  - .github/workflows/checks.yml
  - .github/workflows/lint.yml
  - .github/workflows/metrics-self-test.yml
  - tools/check_repo.py
supersedes: []
---

# 0068. A draft pull request runs no heavy checks, and its summaries fail

## Context

A pull request often gets several pushes before it is ready for review. Each push starts a full run of about 1,000 runner-minutes, and the next push cancels it. Over about 27.5 hours, cancelled pull request runs used up to about 4,700 runner-minutes (#380, a `helper` review, not verified counts). Only 1 of the last 60 pull requests was opened as a draft.

The PR workflows listen for the default `pull_request` events: opened, synchronize and reopened. So marking a draft ready for review starts no run today.

## Decision

**A draft pull request runs only the classifier and the repository checks.** The planted-defect shards, the three platforms, lint and the metrics self-test don't run.

**Its required summaries fail, never skip.** They name the draft as the reason. GitHub treats a skipped required check as passing, so a skip would let a draft's summaries look green. A draft can't be merged in any case, and a failing summary keeps that true if it is marked ready without a run.

**Marking a pull request ready for review starts the full run.** The PR workflows add `ready_for_review` to their `pull_request` event types.

**Agents open work in progress as drafts.** They mark a pull request ready once it is complete and its local checks pass. That is a working convention, recorded on #165, not a check.

## What this record does not decide

- **How results are reused.** [Decision 0067](0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md) covers that.
- **Anything after a pull request is ready.** That run is unchanged.

## What would show this wrong

- A draft whose required summaries show success or skipped.
- A pull request marked ready that starts no full run.
- A pull request merged without a full run at its final head.

## Consequences

1. **Workflows:** a draft gate on the heavy jobs, failing summaries for drafts, and `ready_for_review` in the event types.
2. **`tools/check_repo.py`:** a guard that each PR workflow lists `ready_for_review` and that no draft summary can skip. Planted controls show each part can fail.
3. **#165:** the draft convention for agents.
