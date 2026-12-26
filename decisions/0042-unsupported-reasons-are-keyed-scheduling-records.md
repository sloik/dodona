---
id: "0042"
title: Unsupported reasons are keyed scheduling records
status: proposed
date: 2026-12-01
governs:
  - kernel/src/status.rs
  - kernel/src/project_status.rs
  - kernel/src/ledger.rs
  - kernel2/status.js
  - kernel2/project-run.js
  - protocol/ledger.md
  - protocol/project-status.schema.json
supersedes: []
---

# 0042. Unsupported reasons are keyed scheduling records

## Context

The liveness model distinguishes a check that cannot run from a transient failure. The reason must remain visible for that exact check. [Decision 0005](0005-closed-verdict-set.md) reserves reusable verification evidence for passed and failed outcomes.

## Decision

An `unsupported` ledger entry is a scheduling record with the obligation, core key, preimage, platform, writer and a stable reason. Only the local writer and exact platform and current canonical key can supply this reason. When more than one such record matches, report the latest. An accepted verification result takes precedence. A changed key leaves the reason behind with the old inputs.

Decision [0080](0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md), proposed, would add a second kind of record, `undecided`, and report the latest of either kind. It would also record an unsupported answer whose reason is missing or malformed, with the reason `no-reason-given`. It applies once it is accepted and built.

An obligation with only an unsupported record still has status `unknown`. The report gives `reason: unsupported` and the stable code in `unsupported_reason`. This record cannot contribute verification evidence or assurance. A run records an accepted unsupported final when it carries a valid reason token and every input still has the identity under which the check ran. A reason that is missing or malformed leaves the unsupported verdict counted without a scheduling record. A changed or unreadable input makes a recordable unsupported final an error and withholds its record. Append scheduling records with evidence under the same ledger lock, in check order. A later run uses the status report to skip a listed obligation that is still unknown with a current unsupported reason. Report these skips in `known_unsupported`. This count is distinct from checks attempted in the run and from reused evidence. If any input changes the key, the old note stays in the ledger and the new key can be checked. Recovery of work in flight is a separate concern.

## What would show this wrong

A record with the wrong writer, platform, key or reason shape changes a report. A current record disappears on a ledger read or continues to apply after a change of key. An unsupported record yields verification credit or overrides a current accepted result.
