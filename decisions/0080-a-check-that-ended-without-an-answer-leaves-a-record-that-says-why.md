---
id: "0080"
title: A check that ended without an answer leaves a record that says why
status: accepted
date: 2026-12-24
governs:
  - protocol/ledger.md
  - protocol/messages.schema.json
  - protocol/evidence-record.schema.json
  - protocol/project-status.schema.json
  - kernel/src/status.rs
  - kernel/src/project_status.rs
  - kernel2/status.js
  - kernel2/project-run.js
supersedes: []
amends:
  - "0042"
---

# 0080. A check that ended without an answer leaves a record that says why

## Context

[Decision 0005](0005-closed-verdict-set.md) lets only `passed` and `failed` be used again. The protocol says that other outcomes are "reported and logged, not recorded as evidence". For a check that hit a limit, the kernels hardly do either ([issue 434](https://github.com/sloik/dodona/issues/434)):

- **The next `status` says the check never ran.** No ledger entry says how it ended, so its reason is `never-run`.
- **So does the run itself.** A run makes its report from the ledger. For a check that it started and that was ended at its time limit, it reports `never-run`. Its `counts` say `error: 1` and name no check. Only a transcript, where one was asked for, holds the name.
- **A result doesn't say how far the check looked.** The rank `bounded` means "all inputs within stated bounds", and no field states them. The same is true of the number of cases and the seed behind `sampled`. The core key covers what was asked for, as part of `config`, but only as a hash.

Both kernels do this in two of the kit's own run cases, one where the run timed out and one where the executor could not run it.

An agent that reads `never-run` starts the check again with the same limit, and reads `never-run` again.

The model of evidence reuse already asks for more. Its reason for an unknown obligation is the outcome of the latest attempt that left no result, `unavailable` or `error`, and `never-run` only when there was none. The kernels keep that rule inside one scenario and lose it between two commands.

There is a precedent. An `unsupported` answer leaves a scheduling record with a stable reason ([decision 0042](0042-unsupported-reasons-are-keyed-scheduling-records.md)). It changes the reason that a report gives, and earns nothing.

**Why before any new verifier.** Bounded checkers and provers can stop early and still exit with success. Until a result can say that it stopped, a provider for one has no honest way to answer.

## Decision

### 1. An undecided check is recorded

A run appends one ledger entry of kind `undecided` for each check that it started and that ended with neither `passed` nor `failed` nor `unsupported`. The body has exactly eight fields:

| Field | Holds |
|---|---|
| `obligation`, `core_key`, `preimage`, `platform`, `writer` | As in an `unsupported` entry |
| `outcome` | `error` or `unavailable` |
| `reason` | A stable token, of the same form as in an `unsupported` entry |
| `by` | `host` or `provider`: who stated the reason |

- **The host states what it saw.** The reason is how the run ended (`timed-out`, `cancelled`, `limit-exceeded`, and `lost` for a submitted run, [decision 0043](0043-recover-submissions-by-key-and-handle.md)), `still-running` for a submitted run that hasn't ended, `executor-unavailable`, what is wrong with an executor's answer that can't be used (such as `run-missing`), or the name of the rule that refused the check. The [kit's contract](../conformance/README.md#why-a-check-gave-no-answer) lists them all. The outcome is `unavailable` for `still-running` and `executor-unavailable`, and `error` for every other reason, so also for a refused check.
- **The provider states a limit of its tool,** as the `reason` of a final `error`. A final `error` with no valid reason is recorded with the reason `no-reason-given`, by `host`.
- **An `unsupported` answer leaves its entry without a reason too.** 0042 wrote none when the provider's reason was missing or malformed. The next `status` then said `never-run` about a check that had run, and every run asked the provider again. Such an answer is now recorded with the reason `no-reason-given`, and later runs skip the check as they skip any other unsupported one. This amends 0042.
- **One entry for each check and run,** for the last attempt of that run. Retries within a run ([decision 0041](0041-bounded-rechecks-use-the-same-executor.md)) don't add more.
- **A repeat adds nothing.** If the latest entry of the two kinds in the ledger that the run writes to, for the same obligation, writer, platform and key, already says the same, no entry is appended. The same means the same kind and reason, and for an undecided check also the same outcome and `by`. So the ledger doesn't grow with a check that fails the same way each night. It says that the check is undecided and why, not how often it was tried. Where two executors take turns and fail for different reasons, each run does add an entry, because the latest one has to say why now.
- **What isn't recorded:** a check whose inputs changed while it ran, because its key no longer names what was checked; a check whose executor could not be confirmed gone ([decision 0051](0051-a-host-reports-a-teardown-it-cannot-confirm.md)), which the run refuses by name; and a run that is refused as a whole, because then nothing in it can be relied on.
- The entries are written in the same append as the evidence, in the order of the checks.

### 2. It explains, and does nothing else

- **An obligation with no evidence that counts stays `unknown`.** Its `reason` is the outcome of the latest matching record, and the report adds `undecided` with the `reason` and `by`. A match needs this writer, this platform and the current key, as in 0042.
- **The latest of the two kinds wins.** Where `unsupported` and `undecided` entries both match, the later one gives the reason. This amends 0042, which chose among `unsupported` entries only.
- **Among several ledgers, the one listed last is the latest.** An entry holds no time, so a kernel can't tell which of two ledgers was written later. So a run must list its own ledger last, and once; any other list is refused as `bad-input`. Otherwise an older ledger could explain away what the run has just seen, and the run's report would contradict its own counts.
- **Evidence comes first.** A `passed` or `failed` that counts is reported as if no undecided entry existed.
- **The next run tries the check again.** Only `unsupported` lets a run skip a check.
- **It earns no level, meets no criterion and fails none.** It changes no status of an intent or a project.

### 3. A result says how far it looked

A final `passed` or `failed` may carry `reach`:

| Field | Holds |
|---|---|
| `finished` | `true` if the tool looked at everything it was asked to, `false` if it stopped before that |
| `stated` | A map from names to whole numbers or strings, such as `depth`, `states`, `cases` or `seed`. The names are the provider's |

- **A pass needs a finished search.** A final `passed` with `finished: false` is refused with the reason `unfinished-pass`. A `failed` may be unfinished: a counterexample stands, however much was left to search.
- **A tool that can't say whether it finished gives no pass.** Its provider answers `error` with a reason.
- **A kernel reads `finished` and nothing else.** It stores `reach` in the evidence and shows it beside the level, word for word. It doesn't compare the values, use them in a rule, or check them against `config`.
- **A missing `reach` is shown as `not-stated`,** never as finished.

`reach` is the provider's own word, as `strength` is. The provider kit's fixture is what tests that word ([decision 0072](0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md)).

### 4. For now, a pass without `reach` still counts

Making the field required at once would refuse every provider written before it. So the kernels accept a pass without it and show `not-stated`. The providers shipped here state it, and the provider kit reports one that doesn't as a broken rule.

The interim ends with the first protocol version after 0.2: there, a `passed` of rank `bounded` or `sampled` without `reach` is refused.

## What this does not decide

- **What a result assumes.** `trusted_base` is accepted from a provider and then dropped. That needs a record of its own.
- **Whether a set of parts covers the whole claim.** One more check can say that today.
- **When to stop trying,** or to try with a larger limit. The entry gives an agent what it needs to choose.

## Alternatives considered

- **A new verdict, `limit-hit`.** 0005 keeps the set closed so that every reader can branch on it. A limit doesn't change what a reader may conclude: nothing was shown.
- **An `evidence` entry with the verdict `error`.** The kernels already ignore one, so old readers would be safe. But an evidence entry is what a result rests on, and a reader that forgets to look at the verdict would count it.
- **Only better output from `run`,** with a list of the checks behind each count. [Decision 0082](0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md) adds one. It helps the agent that ran it and nobody after it. With the ledger entry, the run's own report names the check too, because it is made from the ledger.
- **One entry for every attempt.** It would show how often a check was tried. The price is a ledger that grows without new information. A project that needs the number can keep transcripts.
- **Let the kernel compare `reach` with `config`.** The names and units belong to each tool, so the kernel would have to know tools.

## Consequences

- The ledger document, the three schemas, both kernels and the reference tool change. Files that claim C37 binds are among them, so the change needs a recorded run of that claim.
- A run's list of checks without an answer ([decision 0082](0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md)) gives no reason for a check that the executor or its report ended. With this record it gives the host's `reason`, as in the entry. A provider's own words stay in that list. The entry holds only a token, because the ledger lasts.
- A kernel without this change ignores `undecided` entries and extra evidence fields, as the contract already says, and reports `never-run` as today. No entry already written changes its meaning.
- New cases, each with a planted defect in both kernels:
  - an undecided entry read as a pass, or credited with a level;
  - one that stops the next run from trying the check;
  - one that is preferred to evidence that counts;
  - a reason taken from another writer, another platform or an old key;
  - a repeat of either kind that is appended, and a new reason that isn't;
  - an `unsupported` answer without a reason that leaves no entry;
  - a pass with `finished: false` that counts;
  - `reach` lost between the final and the report, and a missing one shown as finished.
- The two shipped test and model providers state `reach`: whether the model checker's search was complete, with its count of states; and the number of tests that ran.

## What would show this wrong

- A check that hit a limit is credited, or its limit isn't visible in the next `status`.
- An agent or a person takes an `undecided` entry for evidence.
- A ledger that grows with each run while nothing about the checks changes.
- A provider for a real bounded checker can't fill `reach` from its tool's output, or fills it with `finished: true` when the tool only says that it ended.

## Acceptance

Accepted as written at `15fea4388208790753436663af581432c78ceae8` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/0080-build` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "**The next run does not try the check again.** An `undecided` entry lets a run skip a check, as an `unsupported` one does." The key was sealed on #165 before the reviewer started (comment 8102592701, SHA-256 `01877335def2e3085c85c4a6d775139f8575a02e487ff40999a03d850e37b584`) and revealed with the full review after it.
