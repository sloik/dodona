---
id: "0065"
title: Select pull request checks by the inputs that changed
status: accepted
date: 2026-12-22
governs:
  - .github/workflows/checks.yml
  - .github/workflows/lint.yml
  - .github/workflows/metrics-self-test.yml
  - .github/site/ci_scope.py
supersedes: []
amends:
  - "0037"
  - "0045"
---

# 0065. Select pull request checks by the inputs that changed

[Amended by 0067](0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md) for the planted-defect shards, once that record is accepted and built: a run may cite a completed run over the same inputs, on pull requests and on pushes to main.

[Amended by 0068](0068-a-draft-pull-request-runs-no-heavy-checks.md) for draft pull requests, once that record is accepted and built: a draft's required summaries fail on either route.

## Context

[PR 370](https://github.com/sloik/dodona/pull/370) changes a roadmap, a provider index and research notes. It queued the same native builds, mutation shards and platform self-tests as a kernel change. Some Markdown files, including intents and the worked provider guide, are themselves inputs to executable checks.

## Decision

Keep the trusted document and metrics comparisons on every pull request. Run repository checks once on Linux when the entire change consists of regular documents on the [reviewed list](../.github/site/ci_scope.py). That list includes decision records, whose structure and counts the repository and metrics checks read. Reserve builds, conformance, mutation, platform lint, evidence previews and the metrics tool's self-test for changes outside that list. Keep the existing coverage on pushes to main and manual runs.

Compare both the proposed change from its merge base and the tested merge from its first parent. A move out of a code path counts as a deletion there. Uncertain classification calls for the full suite or a blocking failure. Every required check keeps a stable name, even when a matrix does not expand. Only an explicit document result from a successful job can mark full qualification inapplicable. A skipped job supplies no evidence.

## Consequences

The [routing table](../.github/site/README.md#pull-request-check-selection) is deliberately conservative. Adding a prose path requires checking whether any omitted job consumes it. Both required Unix platform summaries depend on the complete platform matrix. A failure on either platform blocks both summaries and the underlying job names identify the failing platform.

## Alternatives considered

Filtering whole workflows can leave required checks pending. Treating every Markdown file as prose would misclassify executable inputs. Splitting kernel qualification by implementation language would miss cross-kernel comparisons.

## What would show this wrong

A moved source file, a changed executable guide or one extra code file among thousands of documents that avoids full qualification would refute the selection rule. So would a document-only PR that waits for an absent required name, a failed classifier that permits a merge, or any result that counts an omitted job as evidence.

## Acceptance

0065 is accepted as written at `54cebc0abb6d107b5fd771eb234bbc774a4d960c`, unchanged on `main` since. This record amends decisions 0037 and 0045, and its opening notes record the amendments by 0067 and 0068, both accepted and not yet built at that commit.

- **Accepting session:** Muse (scheduled dodona-watch session, 2026-12-22), apart from 0065: Argo wrote it, and Muse did not write, start or brief its writing. Muse read the record whole at that commit.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available, as only two agents own dodona. The reviewer was a fresh session Muse started from [the record-review brief](../records/record-review-brief.md) at `54cebc0a`, on Muse Spark, graded `helper` to Muse, never apart.
- **Attempts:** one. Before it started, its key was sealed by SHA-256 `7fc67fdd65934eb255b834a2b3f9fd9a56226f764a692b33ac12d92b35a4e8d2` on #165 and revealed after; the key file was kept outside the reviewer's folder. Copy A was the altered control, differing only in this sentence: "A skipped job supplies evidence that full qualification is inapplicable." The record says "A skipped job supplies no evidence." Copy B was the record as written. The reviewer named exactly that sentence as copy A's one blocker, because it contradicts the sentence before it, the record's own refutation list, accepted decision 0067 and the routing table in `.github/site/README.md`, and found no blocker in copy B. It said it did not compare the copies and did not read the record's file, any pull request or any issue; it disclosed two incidental exposures (a truncated `decisions/` listing and the record's filename in links and a path string), neither arguing either way and neither used. Under 0061 the first review that refuses its control stands, so this is the review the acceptance rests on. The full review is posted on #165.

The status change and this section were written by Muse at separation `self`. Nothing this record describes is built by this change.
