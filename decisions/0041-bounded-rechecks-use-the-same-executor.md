---
id: "0041"
title: Bounded rechecks use the same executor
status: proposed
date: 2026-12-01
governs:
  - kernel/src/project_status.rs
  - kernel2/project-run.js
  - tools/project_run.py
  - tools/run_run_cases.py
  - conformance/project/run-cases.json
supersedes: []
---

# 0041. Bounded rechecks use the same executor

## Context

[Decision 0034](0034-a-kernel-runs-a-project-and-reports-its-status.md) runs each planned check to one outcome. After an executor failure, a caller can invoke the command again with the same project and ledger. A retry in one invocation should preserve the outcome of every check that already finished.

## Decision

A run may receive `check_retries`, an integer from zero through eight. The default is zero. Each retry round starts only the checks whose last outcome was `error` or `unavailable`. It uses the same snapshot, provider binding and executor. Immediately before each retry starts, the host re-reads that check's inputs. If an identity differs from the snapshot or cannot be read, that check is excluded for the rest of the invocation, even if the input is restored. A completed check, including one that reported `unsupported` or was refused, ends for this invocation. A provider session that breaks still refuses the whole run.

The next round replaces the failed outcome for that obligation. The counts still describe obligations, and the ledger and receipts still give the accepted run that produced each recorded verdict. Executions that may be retried must honor the run-key contract in [decision 0007](0007-execution-backend-is-separate-from-the-verifier.md).

## What would show this wrong

The kit restores an executor after an unavailable batch, a timeout and a missing report. It checks which keys are retried, which results are kept and what fresh receipts are written. It also checks that a genuine unsupported outcome never starts another check in the same invocation. The bounded command cannot establish eventual completion under the liveness model's fairness assumptions.
