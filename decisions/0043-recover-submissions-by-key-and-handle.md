---
id: "0043"
title: Recover submissions by key and handle
status: proposed
date: 2026-12-01
governs:
  - kernel/src/project_status.rs
  - kernel/src/project_status/resumable_executor.rs
  - kernel2/project-run.js
  - kernel2/resumable-executor.js
  - tools/project_run.py
  - protocol/ledger.md
  - protocol/README.md
  - conformance/README.md
supersedes: []
---

# 0043. Recover submissions by key and handle

## Context

[Decision 0007](0007-execution-backend-is-separate-from-the-verifier.md) calls for journalling a submission before sending it. The current batch executor answers once, after its batch. An interrupted reply leaves the kernel unable to distinguish a request the backend never accepted from one it still owns.

## Decision

A resumable executor is bound to an identity that survives the kernel. Before sending a request, append and flush a `submission` preparation with the logical run key, unique submission key, immutable request identity and executor identity. Append the executor's handle when it acknowledges acceptance. Keep the same submission key while acceptance is uncertain. Replaying a preparation through the same executor yields the original handle if it already accepted the key. A restart with a recorded handle polls that handle. A temporarily unreachable executor leaves the submission open.

A terminal loss requires an answer from the bound executor that the earlier submission ended without a usable result. A poll returns `{state: "lost", handle}` only when the executor has recorded that terminal transition for the exact requested handle. An unknown handle and a disconnected or unavailable executor leave the submission unresolved. A reused submission key with different run bytes is refused as `submission-conflict` while the first submission remains intact. A new attempt after a confirmed loss has its own submission key. It uses only current inputs and the same configured executor. A recovered result must pass the original report and input checks before evidence is written. The old logical run key and the backend handle still identify the earlier work.

The batch run command opts into preparation records by setting `submission_executor` to the configured executor's SHA-256 identity. A preparation has exactly `phase` (the value `prepared`), `run_key`, `executor`, `request_identity` and `submission_key`. The request identity hashes the exact batch item as sent. The submission key hashes the canonical object `{executor, request_identity}`. Repeated preparations for an unchanged batch item carry the same key. If the append fails, the batch is withheld.

The opt-in `executor_transport: "session"` uses the project's executor command as a provider and requires `submission_executor`. In the opening manifest that provider announces `x-run-submit-store`, the persistent identity of the store that owns its submission keys and handles. The host compares it with the configured `submission_executor` before reading the submission journal or sending a submit or poll. Ordinary process replacement preserves the store identity. Another store, or a missing identity, refuses the session. The site remains responsible for choosing and trusting the provider that reports the identity. Acknowledgment appends the preparation's fields with `phase: "accepted"` and the nonempty `handle`. A matching terminal loss appends the same fields with `phase: "lost"`. After confirmed loss, the next key hashes `{executor, request_identity, after_lost}`, where `after_lost` is the prior submission key. The host polls once per planned round. A still-running or unreachable executor leaves the check unresolved and retains its prepared or accepted state for the next invocation.

The current batch executor has no durable handle interface. An interruption probe can test the pre-send journal requirement against it. The native session probe exercises polling a restored handle and confirmed loss. It reconstructs the tested verifier requests after each restart. The two-round case starts a fresh provider session after the second submission is pending. It checks that both original handles are polled, the provider receives both reports in order, and one evidence record binds the two receipts. It assumes the provider reconstructs the same run descriptions on replay. Unattended scheduling and a provider whose descriptions change on restart require additional cases.

## What would show this wrong

The backend receives a request before the preparation is durable. A restart changes the submission key while acceptance is unknown, sends again despite a durable handle, or classifies a missing reply as loss. An earlier input key or a report from a different executor earns current verification credit.
