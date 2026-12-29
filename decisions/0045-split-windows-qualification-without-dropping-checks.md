---
id: "0045"
title: Split Windows qualification without dropping checks
status: accepted
direction: owner
date: 2026-12-02
governs:
  - .github/workflows/checks.yml
supersedes: []
amends:
  - "0036"
---

# 0045. Split Windows qualification without dropping checks

[Amended by 0065](0065-select-pull-request-checks-by-input.md) for pull requests containing only designated documents. The full route keeps the existing checks.

## Context

Several full Windows jobs hit their 30-minute cap. The same check suite sometimes finishes on that runner, but the native JavaScript project run, checker hosting and status checks account for much of the variance. In #95 the local Node executor started three seconds before the cap and was cancelled. [Issue #96](https://github.com/sloik/dodona/issues/96).

## Decision

Split Windows after the two-kernel differential comparison. Run the jobs concurrently from the same commit, with checkout, seed and output reader built independently in each. Both jobs use the same step list with explicit participation for both phases. A failure in either part leaves the other part running. Keep every Windows case, command, expected result and individual deadline. Give both jobs the existing 30-minute job limit.

The stable required `checks (windows)` name belongs to an aggregate. It reads both job results separately and requires a completion marker from the last successful step of each job. A cancelled job can be missing from a combined matrix result. [Hosted example](https://github.com/stats-forge/github-stats-forge/actions/runs/40772040230). The aggregate runs after both jobs even if one fails, is cancelled or is skipped. Linux and macOS retain their full existing route and their own required names. Selecting focused Renovate qualification remains governed by decision 0044.

## What would show this wrong

- Either original Windows command is missing, runs with different arguments, or is no longer exercised by the split.
- The aggregate passes after a component fails, is skipped, or never completes.
- A failure on another platform changes the Windows judgment.
- The split still cannot finish the two Windows jobs under their limits on the exact candidate.

## Acceptance

Accepted as written at `be7655b5f8e21a6eb4ea59c7bb11e261cc6ae72e` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `main` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "The aggregate runs after both jobs only if both of them succeed." The key was sealed on #165 before the reviewer started (comment 8166493573, SHA-256 `25f160a879dd51af88367b0bac967651f06f85ef23fbaa9ace647310c3bd58f5`) and revealed with the full review after it (comment 8166835444).
