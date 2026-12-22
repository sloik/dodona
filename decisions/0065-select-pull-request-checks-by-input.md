---
id: "0065"
title: Select pull request checks by the inputs that changed
status: proposed
date: 2026-12-19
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
