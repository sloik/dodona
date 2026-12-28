---
id: "0064"
title: Qualify a verification technology for a particular claim and role
status: accepted
date: 2026-12-19
governs:
  - ARCHITECTURE.md
  - MODEL.md
supersedes: []
---

# 0064. Qualify a verification technology for a particular claim and role

## Context

A checker can establish a contract about an intermediate program while leaving the compiler and the delivered executable outside the proof. A compiler can preserve the behaviour of a program that implements the wrong rule. Either result is useful when its scope is clear. Neither alone answers whether a kernel makes the decisions its model requires.

## Decision

Anyone can study a published technique. Before proposing a trial that would rely on a new technology for a provider or a kernel, record the candidate revision, role, target, intended claim and exclusions in the tracking issue. Apply the same maturity questions to both roles. Cite dated evidence for each answer. A description from the author alone cannot establish independent reproduction.

| Question | Evidence to record |
|---|---|
| Who maintains the candidate? | Supported releases, compatibility commitments, defect reporting and a history of addressing soundness findings |
| What could produce a false pass? | Independent review of the relevant path, known limitations, fixes and repeatable regression evidence for defects affecting the claim |
| Can another party reproduce the result? | Pinned checker, compiler, libraries, target semantics, flags and inputs, clean replay results, artifact identities and an explanation of any differences |
| Can a consumer tell what was checked? | A machine-readable record or a demonstrable mapping to one, with the statement, subject, proof mode, assumptions, unchecked boundaries and failure outcomes |
| Can the project use it? | Supported environments, terms for using and distributing the required components, measured time and resource needs, and how an agent can distinguish a completed check from an incomplete one |

Ask a reviewer apart from the work to assess the evidence. Record the actual [separation](0024-separation-is-graded-not-enforced.md), reasons and disposition for each role. Missing evidence, an unresolved soundness problem affecting the claim or an unmet requirement keeps that role on hold. Record what would warrant reconsideration. A favourable assessment permits a trial proposal only. The existing specification, planted defect and review rules still apply.

### Provider

Identify the obligation, the inputs that invalidate evidence and the strongest statement the provider can report. Preserve the difference between a local contract and [conformance to the model](0012-spec-to-code-conformance-is-an-explicit-seam.md). Keep tool-specific knowledge outside the kernel. A provider with limited target support can only speak for the identified targets.

### Kernel

Apply the shared questions again to the kernel claim. In addition, explain how to judge the implementation against the model, exercise the same conformance kit and planted defects, and compare its answers with both seed kernels. Account for the bootstrap compiler, runtime, host, foreign calls, linker and distributed bytes on the [supported platforms](0009-platform-order-and-portability-rules.md). Identify dependencies shared with its checker and how an independent comparison could detect a wrong verdict. A qualified provider earns no presumption of kernel suitability.

### Reconsideration

Reopen the affected assessment when maintenance ends, a soundness finding calls a result into question, or the relevant inputs, target or claim change. Identify which earlier evidence might be affected. A successor needs its own assessment even if it shares a name or code. Preserve the old assessment and its scope.

## Consequences

The [research backlog](https://github.com/sloik/dodona/issues/371) can compare designs without adopting a dependency. This proposal selects no technology, changes no current delivery gate and adds no protocol field. A trial requires its own scope and review. A change of direction requires a decision record.

## Alternatives considered

- Qualify a product once for every use. This hides differences between proving a function and trusting the system that reports delivery.
- Require qualification before reading research. This would prevent learning from a documented failure in an abandoned project.

## What would show this wrong

Take two assessments with the same tool version and source program. One targets a checked executable and the other relies on an unverified foreign call. If the checklist permits the second assessment to inherit the executable claim, it fails to distinguish the two scopes. If a candidate can satisfy the kernel questions by replaying its own provider verdict with no outside comparison, the independence requirement is inadequate.

Conversely, try applying the questions to an independently reproducible provider for one bounded property. If a reviewer must supply whole-kernel evidence to recommend that limited trial, the role split has failed.

## Acceptance

Accepted as written at `51bd079162f49efa9301cc7544d122955b0b54fd` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `main` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "A favourable assessment permits adopting the technology for that role." The key was sealed on #165 before the reviewer started (comment 8150766008, SHA-256 `9fbede3657cfc06aff00762597059000e8b66e5d44941b2d6baa8675a4585d38`) and revealed with the full review after it (comment 8150842738).
