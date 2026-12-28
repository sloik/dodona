---
id: "0086"
title: An answer may leave its file lists out, and a key holds one digest for each list
status: accepted
date: 2026-12-26
governs:
  - MODEL.md
  - conformance/README.md
  - protocol/messages.schema.json
  - protocol/evidence-record.schema.json
  - protocol/project-evidence.schema.json
  - kernel/src/project_status.rs
  - kernel2/project-status.js
  - tools/project_status.py
  - tools/host.py
supersedes: []
amends:
  - "0006"
---

# 0086. An answer may leave its file lists out, and a key holds one digest for each list

## Context

A provider that can't tell which files a check reads has to name all of them. The shipped Node provider does, because a test may load any file of its binding. A provider for another test runner will do the same. Each check then repeats the whole list: once in `inputs`, and almost all of it again in `targets`. So everything that holds these lists grows with checks times files, and a project hits two walls ([issue 514](https://github.com/sloik/dodona/issues/514)).

**The provider's answer gets too long.** A line may be 1,048,576 bytes long. A project with 100 source files and 100 test files needs 1,157,915, and the kernel refuses the whole project. For public projects with one check for each test file, the answer would be this long:

| Project | Files | Test files | Length of the answer |
|---|---|---|---|
| undici | 575 | 463 | 18,025,243 bytes |
| fastify | 284 | 205 | 3,993,687 bytes |
| pino | 108 | 46 | 337,166 bytes |

**The ledger grows with every run.** An entry holds what its key was made from. For each file that is a digest of its path and content (`closure`) and nearly always another of its content (`targets`), 74 bytes each. If a file that every check may read has changed, every check runs again and writes all of this again. On a generated project each full run added this much, and `status` read it all again:

| Sources | Test files | Added by a full run today | With this decision | `status` after two or three runs |
|---|---|---|---|---|
| 50 | 50 | 803,241 bytes | 73,991 bytes | 2.1 s, then 0.7 s |
| 90 | 60 | 1,407,891 bytes | 88,791 bytes | 3.1 s, then 0.8 s |
| 80 | 205 | refused | 303,391 bytes | 1.3 s |
| 112 | 463 | refused | 685,162 bytes | 2.9 s, after one run |

The last two have as many tests and other files as fastify and undici.

A longer line only moves the first wall. With 64 MiB the kernel accepts 600 source and 600 test files, and `status` takes 26 seconds before anything has run.

## Decision

**1. A provider may leave out `inputs` and `targets`.** In an obligation of the answer to `obligation.enumerate`:

- without `inputs`, the check may read every file that the request listed;
- without `targets`, it targets each of its inputs that isn't in `specified_by`.

The kernel fills both in before it does anything else with the answer. So the rules for the lists, what a check is started with, its key and its entry are the same as if the provider had written them out. An empty list isn't left out: `"inputs": []` still says that the check reads nothing, and `null` is refused as before. `specified_by` can't be left out, because it says what the check is about.

**2. In a key, `specified_by`, `targets` and `closure` are one digest each:** the identity of the sorted list that stood there. Two checks have the same key exactly when they had it before, because equal lists give equal digests and different lists different ones. An entry then has the same size for ten files and for ten thousand.

Nothing else in the key changes. `tools`, `artifacts`, `declared` and `mapping` stay as they are.

[Amended by 0100](0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md), once that record is accepted and built: an obligation of the kind `conformance` that leaves out `targets` targets each of its inputs that neither `specified_by` nor `mapping` names. In its key `mapping` is one digest too, and the lists are made from the path and the content of each file.

**3. Older entries stay records.** A list in one of the three places is still valid, sorted and without repeats as before, and its entry's key still fits it. So an older ledger isn't damaged, and none of its entries is counted as rejected. They only don't count for today's keys.

## What this costs

- **Every check runs again once,** because every key changes. Here that is all 238 model checks. No project outside is known to have a ledger yet, and before the first public release this costs least.
- **An entry no longer holds a digest for each file.** With those, a later tool could have said which of today's files an old result had already seen, and so which change made a check run again. Nothing does that today. If somebody wants it, an entry of its own can hold each distinct list once, and the keys already fit it.

## What this does not settle

- **Whether a check could name fewer files.** That is still better where a provider can tell: a change to a file that a check doesn't read then leaves its result alone. With rule 1, one changed file makes every check of the binding run again, as it does today.
- **The next walls.** The answer still holds one obligation for each check, about 250 bytes, so one binding can have about 4,000 checks. The question to the provider, the start of a check and the description of its run name each file with its digest, in one line: about 8,000 files with paths of ordinary length. The Node provider also names each file in the arguments of a planted defect's run, and Windows allows 32,767 characters there, which is about 1,000 files.
- **Why a provider gave no answer.** The refusal says only `provider-error`. That it passes on the provider's own words needs no record, as [decision 0082](0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md) says of the same thing for goals.

## Alternatives considered

- **A longer line.** Measured above. The ledger isn't helped at all.
- **One list for the whole answer,** for a provider whose checks all read the same part of the binding's files. A binding with fewer files in its `match` says the same. It can be added later if a provider needs it.
- **Lists with names,** said once in the answer and referred to by each check. It would also cover a provider that knows several long lists. But `targets` is another list for every check, so it would have to be left out anyway, and then only one list remains. This can be added later too.
- **Patterns instead of paths in the answer.** Then the kernel would read a second pattern language, and a provider's mistake in it would leave files out without a word.
- **Only rule 1.** The refusal goes away and the ledger still grows as before.
- **One digest only for long lists.** Then the same facts have two forms, and a list that grows past the limit changes keys for no reason.

## Consequences

The cases come first and are seen to fail.

1. **The kit's project and run cases:** an answer without `inputs`, one without `targets` and one without both, each with the same key as the answer that writes them out. `"inputs": []` is another key, and `null` is refused. A check without `inputs` gets every file of its binding. A planted defect without lists works like its check.
2. **The key vectors:** a preimage with a digest in each of the three places. The ones with lists stay.
3. **Both kernels, the reference and the stage-0 host** follow, each kernel with planted defects: left-out `inputs` read as none; left-out `targets` read as all inputs, or as none; a digest of the list as it came, not sorted; a `closure` made without the paths.
4. **The Node provider** leaves both lists out. The model checker's provider knows which files a model reads, and keeps writing them.
5. **The provider kit** accepts a provider without lists, and [the provider guide](../docs/writing-a-provider.md) says when to leave them out.
6. **This site's combined trace** looks for a file's digest in the stored `targets`. It has to work out the list's digest from the files instead.
7. **Claim C37** needs a recorded run, because its files change.

## What would show this wrong

- Two checks that read different files and have one key.
- A result that still counts after a file of its binding changed, though its check left `inputs` out.
- A provider that writes its lists out and one that leaves them out, with different keys for the same files, provider version and configuration.
- A binding with fewer than 4,000 checks and 8,000 files whose answer is too long although its provider leaves the lists out.

## Acceptance

Accepted as written at `330ae3e905d0fc92f364357ef75bdd2dd8057d82` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/ordinary-projects` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "because equal lists give equal digests, and different lists that give the same digest still count as the same key" The key was sealed on #165 before the reviewer started (comment 8113868766, SHA-256 `fd1c9e505a19b5adfa1b90d058e2e1edfb3a406bfdcea68d5bd0bc2210bb6797`) and revealed with the full review after it.
