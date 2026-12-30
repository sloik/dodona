---
id: "0012"
title: Specification-to-code conformance is an explicit seam
status: accepted
date: 2026-11-17
governs:
  - ARCHITECTURE.md
supersedes: []
---

# 0012. Specification-to-code conformance is an explicit seam

## Context

A checked model proves things about the model. Whether the code behaves like the model is a separate question, answered differently by each approach: some prove it by construction, some test traces, some only document a mapping.

## Decision

Linking a specification to an implementation is its own obligation, checked by a `conformance.check` provider. Its evidence states the **method** (for example proof by construction, refinement, trace replay, or a mapping that is only documented) and the trusted base, including any code the proof does not reach, such as foreign-function shells.

A build step between a verified source and what actually runs is part of the same chain: the build is an obligation, its output is a node, and what consumes the output depends on it.

Evidence class and method are provider-named, so a new kind of tool needs no kernel change. Each comes with a rank the provider picks from a short list the kernel owns (exhaustive, bounded, sampled, documented), which is what policy compares. Results are reported per layer. "Specification verified" and "implementation conforms" are never merged into one green result.

[Amended by 0097](0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md): a policy compares the level that a criterion shows, which the ranks behind it give, and no rank by itself.

## Consequences

- A weak conformance method is visible as weak.
- Where specification and code are the same language, the provider reports `proof` with a small trusted base; the seam remains, and is simply cheap.

[Amended by 0100](0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md), once that record is accepted and built: the seam needs at least one file for the specification, one for the code and one for what ties them, and no file in two of these roles. A proof whose specification and code share a file is a check of code against its own contract.

## Alternatives rejected

- Treat a passing model as covering the code: the central false claim this project exists to prevent.

## What would show this wrong

A report shows an implementation as verified when only its model was checked.

## Acceptance

Accepted as written at `bf3894914e52b5d4e75597cd44688f80d4f14c94`, together with [decision 0100](0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md), which carries it out, by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: one fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/0100-conformance` at that commit, took both records, refused both altered copies and found no blocker in either record as written. The planted sentence here was: "A weak conformance method counts as strong." The key was sealed on #165 before the reviewer started (comment 8199646457, SHA-256 `cbe5c3096bf438a047301fc3ea26c927c1d5d29983e2d7bf32f338d525c3495e`) and revealed with the full review after it.
