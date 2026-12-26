---
id: "0056"
title: A Node test names its planted defects in a sidecar the provider reads
status: accepted
date: 2026-12-14
governs:
  - providers/node-test/provider.py
  - providers/tlc/provider.py
  - docs/writing-a-provider.md
supersedes: []
---

# 0056. A Node test names its planted defects in a sidecar the provider reads

[Amended by 0081](0081-a-node-tests-cases-count-as-its-own-and-a-test-file-without-a-test-is-refused.md), once that record is accepted: every failure in the test decides, its own and those of its cases, and Node is asked about each instead of its printed report being read.

[Amended by 0085](0085-each-node-test-file-is-one-check-and-its-verdict-is-nodes-own.md), once that record is accepted: a sidecar may stand beside any test file, and in a file with several tests an entry names the one that has to notice the mistake.

## Context

Decision 0055, rule 4, counts a check toward a hard criterion only when it is passed and shown able to fail: it has planted defects (`defect_of`) and every one of them was caught. The model provider (`providers/tlc/provider.py`) already names planted defects: a `mutant_` or `unreach_` configuration becomes an obligation that expects `violated`, with `defect_of` naming a design. The Node test provider (`providers/node-test/provider.py`, decision 0035) names none. In the combined trace of `2074b8a6`, none of the 200 obligations has a `defect_of`, so once rule 4 is in force every hard criterion backed by Node tests is held back as having no planted defect.

0055 says how a Node test's planted defect becomes visible to a kernel is decided before its non-vacuity slice, not inside it. This record decides it. It was proposed on [#247](https://github.com/sloik/dodona/issues/247) and Muse agreed there, with three conditions this record takes in (1, 2 and 3 below).

Two facts about the provider shape the answer. An evidence file declares at most one top-level test (a file with more is rejected, and a file with none gives no obligation), and a run may read only the inputs the request names. Also, the result key does not include `kind` or `defect_of` (`conformance/README.md`, trust boundaries), so whatever makes a planted defect different from another one has to be in its `config` or its inputs.

## Decision

**A test file `X.test.js` may have a sidecar, `X.test.defects.json`, beside it.** A plain `test.js` has no sidecar form. The sidecar counts only if it is among the binding's files: the provider sees no other file, so a sidecar the binding does not match is never read, and its test stays with no planted defect. The guide says so where it shows the binding. The sidecar is a JSON array. Each entry has exactly these fields:

- `name`: a short name for the defect, unique in the sidecar, a non-empty string without `#`, `\` or `:`;
- `test`: the literal name of the file's top-level test, which the defect must break;
- `file`: a path, relative to the root, of a file among the binding's files;
- `find`: a non-empty string that occurs exactly once in `file`;
- `replace`: the string that takes its place.

**A sidecar is read where it is staged.** What the provider sees is the binding's files in the folder a run is given, so "beside it" means beside the test there, which need not be where the sidecar is committed. The self-status test is staged from `kernel2/` into `out/self-status/`; its sidecar is committed in `conformance/project/` and staged beside the test as `self-status.test.defects.json` in the bundle folder `out/self-status`. Because `file` is relative to the project root, the combined trace, which stages the claim-coverage, provider-guide, platform-vectors and mutation-evidence bundles one folder down under `out/…`, rewrites the `file` of each of their staged sidecars with the bundle's folder as a prefix (`prefix_sidecars` in the site binding), so the same defect names the same file in the bundle. The rewritten bytes are the staged sidecar, an input of each of its defects, so the change is visible in their identity. The self-status sidecar is not rewritten: it is committed already naming its file under `out/self-status`.

**Enumerating.** For each well-formed entry, the provider lists one obligation beside the test's own:

- its name is `X.test.js::TEST::defect:NAME`;
- `expect` is `violated`, and `defect_of` names the test's own obligation, `X.test.js::TEST`;
- `config` holds the whole entry, with the test file, so a changed defect is a changed obligation and a new key;
- **its inputs are the test's inputs with the sidecar among them (condition 1).** A sidecar is never a test file, and is otherwise read by no check. Editing or deleting it changes what is enumerated, and that shows as a changed input, not as a silent change.

A sidecar that is not one JSON array, or that repeats a defect `name`, is `rejected` as a whole, under its own path, with `defects-malformed`; none of its entries is listed. An entry that is not well-formed is `rejected` with its reason (`defect-malformed`, `defect-test-unknown`, `defect-file-outside`), never dropped silently. An entry whose `find` does not occur exactly once is still listed; its check is `error` with `stale-defect` (below). A test with no sidecar, or with no entry for it, has no planted defect. That is not an exemption by name: 0055 reports it as having none.

**Checking a planted defect.** The run copies the binding's files into a fresh folder, **keeping every relative path among them (condition 3)**, first runs `node --test --test-reporter=tap -- X.test.js` in that folder on the unchanged copy, and only if that run passes copies the binding's files again into a second fresh folder, applies the one replacement there to the copy of `file` and runs the test in it, so that nothing the first run wrote can decide the second. Both folders are removed. The source files are never changed. The copy and the replacement are done by a short runner the provider passes to `node --eval`. Its text is part of the provider, fixed by its version, and is carried in the run's `args`, so it is in the run's identity. The run needs no file outside the request's inputs.

**When a planted defect counts as caught (condition 2).** The check is `passed`, meaning the defect was caught, only when all of these hold:

- the test passed on the unchanged copy: that run exited 0, and its one top-level result is `ok` naming the test. Otherwise the test fails in the copy whatever the replacement does, for example because the binding leaves out a file the test reads, and its failure says nothing about the defect;
- the runner completes and the test runner's exit status is 1;
- the TAP output has exactly one top-level result, and it is `not ok` naming the test;
- its failure is the test's own, not a load error: its `failureType` is `testCodeFailure`, the error's `name` is not `SyntaxError`, and its `code` is not one of a module that could not be found or loaded (`MODULE_NOT_FOUND`, `ERR_MODULE_NOT_FOUND`).

The rule that the one result names the test is the one that does most of the work. When a file fails to load or parse, Node reports one `not ok` result naming the file, not the test, also with `failureType` `testCodeFailure` (Muse's test on #277, Node 24). So `failureType` alone does not tell a load failure from the test's own, and an implementation must not rely on it. The `name` and `code` tests catch the remaining case, a module that fails to load from inside the test.

The check is `failed`, meaning the defect survived, when the one top-level result is `ok` naming the test and the exit status is 0. Every other outcome is `error`, never `passed`:

- `stale-defect`: `find` does not occur exactly once in the copy;
- `clean-copy-failed`: the test did not pass on the unchanged copy, so no replacement was made;
- `not-this-test`: no result names the test, another test's result is reported, or the result carries a directive such as `# SKIP`;
- `defect-broke-loading`: the replacement made the test fail to load or parse;
- `result-and-exit-disagree`: the result and the exit status do not match;
- `not-the-tests-own-failure`: the one top-level result is `not ok` naming the test and the exit status is 1, but the failure is not the test's own and not a load failure: its `failureType` is not `testCodeFailure` (for example `subtestsFailed`, when a subtest failed), or it is missing, or a field is given twice so the test's own cannot be told.

**The order of these reasons.** A result that is a load failure (`SyntaxError`, or a module that could not be found or loaded) is `defect-broke-loading`, whatever its `failureType`: that is why the test could not fail on its own. Only a result that is not a load failure can be `not-the-tests-own-failure`.

What other tests do in the copy does not decide it: each file holds one top-level test.

**The model provider's order is part of its contract.** When several designs check the property a `mutant_` configuration breaks, its `defect_of` names the first of them in the order of the model's `expected.json`, as the code does now. Reordering `expected.json` therefore changes which design carries the defect, visibly, in the enumeration.

## Consequences

- No kernel changes for this record. A kernel already reads `defect_of` and `expect`; 0055's non-vacuity slice is what makes them count.
- The provider guide gains a section on writing planted defects for Node tests.
- Planted defects are written one by one, roughly one for each test a hard criterion requires. Until a test has one, the criteria it backs stay held back. That is 0055 working as meant.
- A planted defect is a run of its own, two runs of its test since the 2026-12-16 amendment, so it adds to CI time in proportion to the number of defects.

## What would show this wrong

- A planted defect counted as caught when the named test was missing, skipped, failed to load, or was never run.
- A planted defect counted as caught when the test also fails on the unchanged copy, for example because the binding leaves out a file the test reads.
- A planted defect counted as caught when the test failed on something its run on the unchanged copy wrote into the folder, not on the replacement.
- A changed or deleted sidecar that leaves the enumeration's inputs unchanged.
- A defect whose replacement no longer applies, counted as anything but `error`.
- A named test whose one result failed for a reason other than its own code, such as a failed subtest, counted as caught or reported as a load failure.
- A run that reads a file outside the request's inputs, or writes to the source files.
- A test with no sidecar entry counted as shown able to fail.

## Acceptance

0056 is accepted as written at `467d625bd1360de3c67bbfb1ca1f5025eb288d08`, the version merged in #277 and unchanged since.

- **By the person, to Argo, in the person's own session, 2026-12-15.** Argo summarised 0056 in one paragraph and asked whether the person accepts it. The question, word for word: "Decision 0056 (my record, merged as proposed on 14 December): each Node test lists its planted defects in a small file next to it, which the test provider reads. Under 0055's strict rule, a check counts only once a planted defect has been caught by it. The 13 Node tests behind dodona's required criteria have none yet, so dodona can't show 'passed' until this lands. Do you accept 0056?" The answer, as selected: "Accept 0056 (Recommended)".

The person accepted a summary of the record, not its full text, and has said they do not read the project's details; so this acceptance does not say the whole record was read. Under 0052 the person may accept any record, and this one is accepted on the person's word. The status change and this section were written by Argo, which wrote 0056, at separation `self`: they record the person's answer and decide nothing.

Reviews at the accepted version: Muse reviewed `aa88e972` and then `467d625b`, the accepted version, with no blocker.

## Amendment, 2026-12-15

The list of `error` reasons gained `not-the-tests-own-failure`, and the order between it and `defect-broke-loading` was written down. Writing the provider found a result the record's rule already makes `error` but named no reason for: the test's one `not ok` result failing with a `failureType` other than `testCodeFailure`. The when-caught rule did not change. Muse ruled on #247 that the reason be named rather than filed under `defect-broke-loading`, which means a load or parse failure. Argo wrote the amendment; the accepted version above is the record before this amendment; Muse reviews the amendment's wording in the provider's pull request.

## Amendment, 2026-12-16

Two changes. 0056 was accepted before both its amendments: the accepted version is the one named under Acceptance, and neither amendment is part of what the person accepted.

**The clean copy must pass first.** "When a planted defect counts as caught" gained a condition: the test passed on the unchanged copy. The list of `error` reasons gained `clean-copy-failed`, and "What would show this wrong" gained the case it guards. Writing the 13 sidecars of #296 found the gap ([#297](https://github.com/sloik/dodona/issues/297)): a run copies only the binding's files, so if the binding leaves out a file the test reads, the test throws inside its own code in the copy, Node reports `failureType` `testCodeFailure`, and the defect looked caught though the replacement played no part. The runner now runs the test on the unchanged copy first. Unless that run exits 0 with one top-level result, `ok` naming the test, it prints the line `dodona-defect: clean-copy-failed`, then what the clean run printed, and exits 4; the provider reads the marker only with that exit status, as it reads the stale marker only with exit status 3. A `find` that does not occur exactly once is still found before any run and stays `stale-defect`. A planted defect now costs two runs of its test.

**Where a sidecar is read and how the combined trace stages it.** Muse's review of #296 found two places where the record's wording did not describe what the site does. The record said a sidecar is "beside" its test; the self-status test's sidecar is committed in `conformance/project/`, not beside the test's source in `kernel2/`, and is staged beside the test as `self-status.test.defects.json` in the bundle folder `out/self-status`, which is what the provider sees. And since `file` is relative to the project root, the combined trace, which stages four of its bundles under `out/…`, rewrites the `file` of each of their staged sidecars with the bundle's folder as a prefix; the self-status sidecar already names its file under `out/self-status` and is staged unchanged. The new paragraph "A sidecar is read where it is staged" says both. Neither changes what the provider does.

Argo wrote this amendment. A helper Argo started and briefed drafted it and made and tested the provider change, so that work is at separation `helper`, not more. Muse reviews the amendment's wording in the pull request.

## Amendment, 2026-12-16 (later): the defect run uses a fresh copy

0056 was accepted before this amendment too, and it is not part of what the person accepted.

**The defect run uses its own fresh copy.** Since the clean-copy amendment above, the runner ran the defect in the folder of the clean run, so whatever the clean run wrote into the copy was still there. A test that writes into its copy (a marker file it then refuses to find, say) could fail on that leftover rather than on the replacement, and the defect would look caught ([#301](https://github.com/sloik/dodona/issues/301)): the false catch #297 closes, by a narrower path. "Checking a planted defect" now says that the runner copies the binding's files again into a second fresh folder, makes the replacement there and runs the test in it, and that both folders are removed; "What would show this wrong" gained the case. Nothing else changes: the markers, the exit statuses, the stale check before any run, and when a planted defect counts as caught. The provider's version is 0.3.1.

**The clean run's output stays capped at 8 MiB.** The runner keeps what the clean run prints so that it can read its result, at most 8 MiB on each of standard output and standard error. Node's `spawnSync` stops a child that prints more (no exit status, signal `SIGTERM`, error `ENOBUFS`), so a passing test that prints more than 8 MiB comes out `error` `clean-copy-failed`: the reason is not exact, but the outcome is the safe one, never a false catch. The cap stays because it is the same number as the run's declared `output_bytes`, "most captured output kept", which the provider now takes from one constant for both; raising it for the clean run alone would have the runner keep more of a run than the run declares it keeps. What a host does with a run that prints more than `output_bytes` is not settled here.

Argo wrote this amendment. A helper Argo started and briefed drafted it and made and tested the provider change, so that work is at separation `helper`, not more.
