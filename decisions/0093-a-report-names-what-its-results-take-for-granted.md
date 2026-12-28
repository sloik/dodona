---
id: "0093"
title: A report names what its results take for granted
status: accepted
date: 2026-12-27
governs:
  - conformance/README.md
  - conformance/project/
  - MODEL.md
  - docs/writing-a-provider.md
  - protocol/common.schema.json
  - protocol/messages.schema.json
  - protocol/project-evidence.schema.json
  - protocol/project-status.schema.json
  - protocol/provider-manifest.schema.json
  - tools/use.py
supersedes: []
---

# 0093. A report names what its results take for granted

## Context

A provider can say what its results rest on and what it can't show. Its manifest does that for all of them, and a final answer for one. Both lists are called `trusted_base`. Both kernels accept them and drop them ([issue 434](https://github.com/sloik/dodona/issues/434)), although [MODEL.md](../MODEL.md#6-trusted-base) says that every status reports the assumptions under it.

Two cases show what that costs:

- **A prover** accepts a theorem that uses an axiom nobody proved. The report says `proven`, as it does for a theorem without one ([measured](../docs/research/proof-evidence-design.md#what-both-kernels-report-today)).
- **A compiler** uses parts of the machine that its provider can't pin. An agent wrote a provider for a Swift package on a Mac. Its manifest says that the system's SDK and XCTest aren't measured. The project was `passed`, and no reader of the report could see that a new SDK would leave every old result standing.

[The design for proofs](../docs/research/proof-evidence-design.md) asks for more than this. Here is the part that every provider needs.

## Decision

1. **A result's own list is kept.** The evidence of a `passed` or `failed` check has `trusted_base` if the final has it, word for word, as it has `reach`.
2. **A list holds texts, and none of them is empty.** That goes for the list in a final, if it has one, and for the one in a manifest, which always has one. A final that breaks this is `bad-final`, and a manifest `bad-manifest`. The schema of a manifest asked for the list before, but no host noticed when it was missing.
3. **The report gives the list of each check** for which results count, so of one that is `passed`, `failed` or in `conflict`. Its `trusted_base` has two fields. `items` has every text that those results give, sorted, each once. `stated` is `false` if one of them has no such list.
4. **A missing list isn't an empty one.** An empty list says that this result takes nothing for granted beyond what its provider always does. A missing list says nothing.
5. **The report gives the list of each provider** that it asked, as its manifest has it now, with the binding that names the provider. It isn't mixed into the lists of the checks, so a reader can tell what always holds from what one result adds. It isn't copied into the ledger either: a provider's code is part of the core key, so no result counts beside the list of another version.
6. **They are shown and not judged.** No list changes a status, a level or what a policy asks for. A kernel compares the texts for equality and reads nothing else in them.
7. **`tools/use.py` prints them** as their provider's word, each list in one line and each text in quotes. The line of a check says so if another result that counts has no list. Without a text there is no line. `--json` has everything.

## What this does not decide

- **Whether a policy may allow or forbid an assumption.** The texts are free, and two providers can name one thing in two ways. That is worth a rule once a provider for a prover exists ([#321](https://github.com/sloik/dodona/issues/321), [#367](https://github.com/sloik/dodona/issues/367)).
- **What changed between two results** of one check. Both are in the ledger.
- **What an executor takes for granted,** such as a run that isn't isolated. A status asks no executor. What one has to guarantee is a question of its own ([#426](https://github.com/sloik/dodona/issues/426)).
- **The kernel's own assumptions.** MODEL.md lists them, and they are the same for every report.

## Alternatives considered

- **One list for each check that joins all three levels,** as MODEL.md puts it. Each check would repeat its provider's list, and the one line that differs would be hard to find. MODEL.md's row on `trusted_base` changes with this record.
- **A missing list counts as an empty one.** Then every provider written before this record would claim that its results take nothing for granted.
- **The list of the one result that gives the level,** as for `reach`. Two results that count can rest on different things, and the check rests on both. In a conflict that can be the reason why they differ.
- **A result without a list is refused.** That would refuse those providers too. For a test tool there is often nothing to add to the manifest's list, and a check with `stated: false` says as much.
- **What can't be pinned makes a result count for less.** Every tool rests on something. A rule that lowers the level for saying so would teach providers to stay silent.

## Consequences

- Schemas, the contract, both kernels, the reference and the provider guide change. C37 binds some of these files, so the change needs a recorded run of that claim.
- An entry written before this record has no list, so its check shows `stated: false`. No result goes stale.
- A provider whose manifest has no list is refused now. The provider kit has always refused it.
- The guide tells authors to pin what they can as a tool, and to name the version of what they can't: "macOS SDK 27.2, not measured" says more than "the SDK isn't measured", and the next result shows when it has changed.
- New cases, each with a planted defect in both kernels:
  - a missing list shown as an empty one;
  - a list lost between the final and the evidence, or between the evidence and the report;
  - two results that count, of which only the last one's list is shown;
  - a list taken from a result that doesn't count: an old key, another writer, another platform;
  - one provider's list shown under another binding, or mixed into the lists of its checks;
  - a check that loses its pass or its level because it has a list;
  - a list of another shape that is accepted, in a final, in a manifest or in the ledger.

## What would show this wrong

- A reader takes a listed assumption for something that dodona checked.
- The lists grow so long, or stay so alike, that nobody reads them.
- A provider for a real prover can't fill the list from what its tool prints.

## Acceptance

Accepted as written at `2490a662c41ca155491c496face0f790dbfee48a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/kernel-four` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "A missing list counts as an empty one." The key was sealed on #165 before the reviewer started (comment 8150766008, SHA-256 `206bca97abc4f17e51ca8a266b527d3d193b1046ae4a9cb663c62b9e3edb3999`) and revealed with the full review after it (comment 8150832794).
