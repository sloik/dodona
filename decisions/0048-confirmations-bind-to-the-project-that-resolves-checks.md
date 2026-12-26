---
id: "0048"
title: Confirmations bind to the project that resolves the checks
status: proposed
direction: owner
date: 2026-12-09
governs:
  - protocol/project-intent-criteria.schema.json
  - providers/intents/intents_md.py
  - tools/confirm.py
  - records/README.md
supersedes: []
---

# 0048. Confirmations bind to the project that resolves the checks

[Amended by 0082](0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md), once that record is accepted: the report names every pattern that matches nothing, and a pattern without scopes gives a doubt too where another pattern of its criterion has a match.

## Context

[Decision 0028](0028-a-confirmation-is-the-owners-word-graded-like-any-act.md)
binds the owner's confirmation to an exact baseline. The confirmation
preview currently requires every authored selector to resolve in one native
status request. This catches an accidentally missing check. The standalone
and combined evidence projects stage some checks at different paths, and an
intent now lists a selector for each project.

The protected report at `9dd54395` counts intent 0002/1 at sampled assurance
in both projects. The standalone and combined configurations resolve
different check paths and derive different baselines. The owner preview
refuses the combined report because it cannot resolve the standalone
selector. [Issue #178](https://github.com/sloik/dodona/issues/178) records
the refusal. [Standalone report](https://github.com/sloik/dodona/actions/runs/48259312718/artifacts/16270341606) ·
[Combined report](https://github.com/sloik/dodona/actions/runs/48259312718/artifacts/16269627313)

## Decision

Allow an intent to declare check selectors for named project configurations.
Require every selector declared for the selected configuration to resolve
there. Require the report and the review display to name that configuration
and show the selected selectors and their resolved checks. Show the other
declared configurations without assigning their checks credit in this
report. An unknown configuration or an absent required selector refuses
confirmation. An intent without scoped selectors retains the existing
all-selectors requirement.

The confirmation baseline binds the authored scope declarations, the
identity of the selected configuration and the exact resolved links. Changing the
configuration, a scope declaration or a required link requires a new
confirmation. Keep the existing rules for policy identity, ledger head,
obligation preimages and evidence reuse.

The owner reviews the same native request and staged project inputs the
protected report used. Those inputs must be reproducible and identified
by the published evidence. A downloaded status summary alone cannot
authorize an entry. The existing terminal confirmation and ledger-head
comparison still apply. Delivery and dated observations remain separate
acts and retain their existing gates.

This proposal changes neither the current selector rules nor any owner
record. Before implementation, express the scope rule in the intent
contract, add a conformance case both kernels must pass, and plant a
defect in each native implementation that the case catches.

## What would show this wrong

Either native kernel accepts a missing active selector because a different
configuration supplies a match. A standby configuration's passing result
counts in the current report. A confirmation remains current after a
scope, configuration or required link changes. A replaced artifact or
a mismatched policy or ledger head survives the owner's review. The
protected combined and standalone reports cannot each be reviewed with
their exact resolved links.
