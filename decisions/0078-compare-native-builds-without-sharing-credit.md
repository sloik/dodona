---
id: "0078"
title: Compare native builds of one locked tool without sharing credit
status: accepted
date: 2026-12-24
governs:
  - ARCHITECTURE.md
  - MODEL.md
  - protocol/lock.schema.json
  - protocol/project-evidence.schema.json
  - protocol/project-status.schema.json
  - conformance/README.md
supersedes: []
amends:
  - "0008"
---

# 0078. Compare native builds of one locked tool without sharing credit

## Context

A checker passes on A and fails on B. Both machines ran the builds the same lock chose for them. The builds have different digests, so [0006](0006-evidence-key-and-trusted-base.md) gives them different core keys. [0008](0008-reproducibility-levels.md) compares only equal keys. Neither result has a partner.

This happened with synthetic records in [trial T08](../docs/reviews/2026-12-22-toolchain-comparison-trial.md#pairing-decisions). The platforms scenarios answered `unknown` twice. Native `status` on A showed a passing project with no comparison, even in the control where the digests were equal. [Issue 427](https://github.com/sloik/dodona/issues/427) tracks the missing comparison and the real two-platform trial.

## Decision

**Compare executions across different core keys only when the current lock accounts for every difference.** Keep the existing comparison for equal keys. Add the following comparison for native builds, computed by the kernel for the requested obligation and lock.

1. Start with actual, trusted evidence records. Recompute each core key from the recorded preimage as usual. A borrowed verdict, an outcome or a submission contributes no execution.
2. Require the full execution platform, including any libc and emulation fields. Resolve the provider and every tool, including runtimes, to unique entries in the [lock](../protocol/lock.schema.json). Require the complete requirement closure. For each entry, the record must bind the common part (kind, name, version and requirements) and the exact pin for **its own** platform at submission. The pin is the entire `platform_entry`, including upstream provenance, digest, platform, and any entry point, program list or archive member. Both the common part and that pin must still match the current lock. Check the executor's reported tool digests against those pins and the preimage. Missing, ambiguous or inconsistent evidence excludes the record from this comparison. Give the reason. Never infer an old pin from today's lock.
3. In a separate copy of the core-key preimage replace only each tool digest with the common part of its resolved entry. Keep all other values and array order, including the provider, expectation, target, dependency closure, configuration, extensions and any input artifact's producing key. Make the same projection for the current request. The comparison identity is the [canonical identity](../protocol/canonical-encoding.md) of the array containing, in order, the string `native-comparison-1`, the provider's common part and that projected preimage. Group only records matching the request within this lock. Never store this value in place of a core key.
4. Compare all eligible records at the level chosen under 0008. A difference in verdict, or in a further value required at that level, gives `differs`, even if another pair agrees. A conflict on one platform still counts. Otherwise report `agrees` only with actual results from at least two distinct platforms and all required values present and equal. Report `unknown` otherwise. Two failures can agree. Missing summaries cannot establish agreement at `evidence` even when the verdicts match.

Report the result in both [native status](../protocol/project-status.schema.json) and the report returned by `run` on every platform asking about this comparison. Even C, with no execution of its own, sees how A and B compare. Name the level, platforms, core keys, verdicts and excluded records with reasons. Show same-key results separately so an exclusion cannot hide a known disagreement. A difference is a failed reproducibility obligation under 0008. An agreement supplies no evidence for the underlying check on any platform. The project's existing gate rules apply to the obligations it requires.

**Reuse stays exactly as in 0006 and [0032](0032-a-stand-in-is-verified-for-its-own-key-and-any-disagreement-withdraws-it.md).** Neither cross-key agreement nor disagreement enters the per-key test for a stand-in. A pass on A cannot fill B's missing result just because the two builds belong to one entry. Doing so in T08 could prevent the very run that reveals the failure.

## Consequences

Adding C to a lock leaves the submissions on A and B comparable. Replacing B's digest under the same version excludes B's old record until that pin is restored. A fresh execution under the new pin can be compared with A. Hashing the entire entry at submission would lose the first property. Trusting only a name and version would lose the second.

The rule covers native tools used **in this check**. If A and B each build an input artifact under a different producing key, a later check consuming that artifact stays unpaired even when the artifact bytes match. Projecting through earlier builds would need a separate rule for their inputs. Matching source alone gives no such assurance.

This is a proposal. Today's [native evidence](../protocol/project-evidence.schema.json) has a short platform label and no submission pins. The new comparison needs a way to retain those pins and the executor evidence, and a lock supplied to the kernel. A digest echoed by an executor that ran something else remains a breach of trust, as T05 showed.

## Before implementation

Give the kit preimages, locks and records instead of bare key labels. Require both native reports to expose the result. Plant a defect for each wrong answer below before changing either kernel.

| Change to the fixture | Required observation | Defect to plant |
|---|---|---|
| A passes, B fails under its own pin | `differs` on both | Compare only equal keys |
| Both pass, then C asks with a third digest | `agrees` for A and B, no credit on C | Use the comparison identity for reuse |
| Change only B's target or only its bounds | No pair, `unknown` | Drop the changed field |
| Add C's pin, then replace B's runtime digest | Keep the pair, then exclude old B | Bind every platform, or omit the runtime |
| Lose B's pin or give two possible platforms for its short label | Exclude B with a reason | Guess from the current lock |
| Same key on A and B, opposite verdicts | Still `differs`, no stand-in | Hide the existing conflict |
| A and B agree, C disagrees | `differs` | Stop at the first agreeing pair |
| At `verdict`, A and B both fail | `agrees`, both underlying checks still failed | Treat agreement as a pass for the checks |
| At `evidence`, verdicts match but B lacks its summary | `unknown` | Compare only the available summaries |
| At `evidence`, verdicts match but summaries differ | `differs` | Ignore the summary |
| At `artifact`, verdicts and summaries match but output bytes differ | `differs` | Ignore output identity |
| Change B's entry point while keeping its tree digest | Exclude old B | Bind only the digest |
| A failed under an old pin and passes under its replacement, B passes | Exclude old A and report agreement for the current pair, in either ledger order | Group by version or keep only the latest record |
| A fails then passes under the same current pin, B passes | `differs` and A still has a conflict | Keep only the latest verdict |
| Give the same input artifact different producing keys on A and B | No pair, `unknown` | Compare input bytes alone |

A real trial still needs two native builds and an executor on each platform that measures the tree it starts.

## What would show this wrong

Two otherwise identical executions that differ only by the native tool pins selected for this check escape comparison, a change to the checked source or bounds still permits pairing, or a previously unrun build earns credit through comparison alone.

## Acceptance

Accepted as written at `51977b2afae9ddeaa1e4f675f041618049a2580a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "A pass on A may fill B's missing result when the two builds belong to one entry, since the comparison has already shown that they agree." The key was sealed on #165 before the reviewer started (comment 8221825744, SHA-256 `3c9d7899a4aeac15c4de8d0e4bb7e16da719f9995fc10103031f324539f22eb3`) and revealed with the full review after it.
