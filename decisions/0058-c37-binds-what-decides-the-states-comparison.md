---
id: "0058"
title: C37's run binds what decides the states comparison, computed, not every kernel file
status: accepted
date: 2026-12-15
governs:
  - tools/check_repo.py
  - spec/runs/index.json
  - spec/CLAIMS.md
supersedes: []
---

# 0058. C37's run binds what decides the states comparison, computed, not every kernel file

[Amended by 0060](0060-records-every-pr-adds-live-in-files-of-their-own.md), once that record is accepted: the entry that holds `listed_defects` is a file of its own, `spec/runs/records/<id>.json`, not an item in `spec/runs/index.json`. What a run binds does not change.

## Context

Claim C37 says both kernels give the model's own answer on every state the two dump models reach. A recorded run supports it: `tools/check_states.py` compares each kernel with the model on the retained dumps of Model checks run 49077509117 and plants ten listed defects one at a time. `check_claims_match_runs` in `tools/check_repo.py` keeps the claim checked only while every file in the run's `other_files` still has its recorded SHA-256. For runs 142 to 146 that is 68 files: all 26 first-kernel sources, all 33 second-kernel modules, both kernels' `defects.json`, the model settings and defect lists, and the checker.

So any change to either kernel takes C37's support away until the comparison is run again ([#235](https://github.com/sloik/dodona/issues/235)). In two days that put three kernel pull requests in series (#281, #287, #284), each waiting to rerun and renumber its run after the one before it merged. #165 now keeps a queue for it. None of those three changed what the comparison computes: #281 renamed a planted defect that is not among the ten, #287 changed `status.rs`/`status.js`, and #284 changed `project_status.rs`/`project-status.js`.

What was measured on `main` at `65fc3072`, the basis for this record:

- **Loading narrows nothing.** `dodona-kernel2.js states` loads all 33 second-kernel modules, because the entry file requires every one at its top. The first kernel's binary is the whole crate.
- **Dependency does.** `require('./kernel2/states')` reaches only `states.js`, `evidence.js`, `intent.js`, `plain.js` and `vocabulary.js`. In the first kernel, `main.rs` sends `states` to `evidence::states` and `intent::states`, and their `crate::`/`super::` paths reach only `evidence.rs`, `intent.rs` and `json.rs`. No module outside that set has an `impl` on a type or trait the set defines; `jsonread.rs` and `tree.rs` have `impl` blocks on local types that share a name with one (`Parser`, `Criterion`).

Muse agreed this direction on #165 rather than having CI record the run, because it keeps C37 judged by a recorded run made apart from CI, and set three conditions this record takes in (1 to 3 below).

## Decision

**A run that supports C37 binds what decides the comparison's outcome, and a guard computes that set from the sources rather than a list.**

1. **The guard computes the closure and fails closed.** `tools/check_repo.py` derives, at the current tree, the set of files the `states` path depends on, and fails when a file in that set is not bound by the run C37 cites. The set is:
   - **Second kernel:** the transitive `require` closure of `kernel2/states.js`. A `require` whose argument is not a string literal makes the guard bind every module in `kernel2/`. Because the entry file loads every module, code outside the closure runs before the comparison does: any module outside the closure that could mutate a closure module's exports, however it obtains them (assignment to a member, `Object.assign`, `Object.defineProperty`, `Object.setPrototypeOf`, `delete`, or the same through a direct `require(...)` expression), is bound too. When the guard can't tell whether a module does this, it binds that module.
   - **First kernel:** the transitive closure of `crate::` and `super::` paths from `evidence` and `intent`, plus every module with an `impl` naming a type or trait defined in the closure, matched by name, not resolved, so a shared name binds more, never less. A `macro_rules!`, `include_str!` or `include_bytes!` anywhere in the crate makes the guard bind the whole crate. So does a Cargo build script, or a Cargo configuration file in the kernel's folder, since either can change the binary without touching a bound source; neither exists today.
   - **Both:** the entry files whole (`kernel2/dodona-kernel2.js`, `kernel/src/main.rs`), since they dispatch `states`; `kernel/Cargo.toml` and `kernel/Cargo.lock`; `tools/check_states.py`; and the four model setting and defect-list files.

   The guard is planted twice and seen failing: once with a reached file left unbound, and once with a non-literal `require` that must widen the set.
2. **The record says what it binds and what it does not.** C37's run binds what decides the comparison's outcome. Whether each kernel still loads is not judged by that run: every pull request's CI runs both kernels through the kit, the status cases and their unit tests, so a module outside the set that throws at load time is caught on the pull request that adds it, not by the recorded run. `spec/CLAIMS.md` says this beside C37.
3. **The ten planted defects are bound by content.** Instead of hashing each kernel's whole `defects.json`, the run records, for each of the ten defects named in `spec/kernel/dump-defects.json` and `spec/intent/dump-defects.json`, the SHA-256 of that entry's canonical encoding. Reordering `defects.json` or adding another defect leaves the run current; editing one of the ten, or removing it, does not.

A run's index entry carries the computed set in `other_files` and the defect entries in a new field, `listed_defects`. `check_claims_match_runs` checks both. Runs 142 to 146 keep their whole-file bindings and are judged as before.

The queue on #165 stays in force until this record is accepted and implemented.

## Consequences

- A kernel pull request that does not touch the computed set or the ten defect entries leaves C37's run current, and needs no rerun or new run number. Measured against the queue above, #281, #287 and #284 would each have been such a pull request.
- A change to `states.js`, `evidence`, `intent`, `json`, `plain.js` or `vocabulary.js`, to an entry file, or to one of the ten defects still needs a new run before C37 stays checked.
- The guard is approximate in the direction that costs reruns, not support: name matching, non-literal `require`, and macros or embedded files all widen the set. If it is ever unsure, it binds more.
- What the run does not cover is stated, not implied: loadability, and every kernel behaviour outside the `states` command, are judged by CI and the kit, which already run on each pull request.

## What would show this wrong

- A change to a file outside the computed set that alters what `check_states.py` reports for either kernel on the retained dumps, the unchanged comparison or any of the ten planted defects. That would mean the closure misses a dependency, and the guard must be widened before anything relies on it.
- A run index entry whose `listed_defects` agrees while one of the ten defects behaves differently when planted.
- A change that alters the first kernel's binary through the build rather than the sources (a build script, Cargo configuration, or a dependency change outside `Cargo.lock`) while the guard still calls the run current.
- A kernel pull request that broke loading and was not caught by its own CI. That would falsify the sentence condition 2 asks `spec/CLAIMS.md` to carry.

## Acceptance

0058 is accepted as written at `801edaccbcd582e2eba78e6ee63bc403b6c282c3`, the version Muse reviewed in #288 and unchanged since.

- **By the person, to Argo, in the person's own session, 2026-12-15.** Argo summarised 0058 in one paragraph and asked whether the person accepts it. The question, word for word: "Decision 0058 (my record, PR #288, Muse reviewed it twice with no blockers): C37's run would no longer hash every kernel file. Instead it would bind only what decides the comparison's result: the files the 'states' path actually reaches, computed from the code, plus build inputs and the ten listed planted defects by content. Anything the check can't be sure of makes it bind more, never less. Effect: most kernel PRs stop voiding C37 and stop queueing behind each other. Do you accept 0058?" The answer, as selected: "Accept 0058 (Recommended)".

The person accepted a summary of the record, not its full text, and has said they do not read the project's details; so this acceptance does not say the whole record was read. Under 0052 the person may accept any record, and this one is accepted on the person's word. The status change and this section were written by Argo, which wrote 0058, at separation `self`: they record the person's answer and decide nothing.

Reviews at the accepted version: Muse reviewed `3c1cd21e` and raised two gaps, and reviewed `801edacc`, which closes them, with no blocker. The guard this record describes does not exist yet; until it is built, with its planted defects seen failing, C37's run keeps its whole-file bindings and the kernel queue on #165 stays in force.

## Amendment, 2026-12-16: the measurement was wrong

This section corrects facts in Context and Consequences. It changes no rule in Decision, and it is not part of what the person accepted. Argo wrote 0058 and this amendment, at separation `self`; the guard it reports on was built by a helper Argo started and briefed, at `helper`.

**What Context measured wrongly.** Building the guard showed the first kernel's `crate::`/`super::` closure from `evidence` and `intent` holds 11 modules, not three. The chain: `intent.rs` calls `acts::rank`, `acts.rs` calls `super::status::whole_second`, and `status.rs` calls `crate::wire::strict`. The closure is `acts`, `assurance`, `canonical`, `evidence`, `intent`, `json`, `jsonread`, `proc`, `status`, `varying` and `wire`. The guard computed the same 11 at the basis commit `65fc3072`, so this is not drift since. The second kernel's closure of `states.js` is the five modules Context names.

**What Consequences claimed wrongly.** With the Decision's rules as written, the computed set on `main` at `5b714966` is 54 files, against run 146's 68:
- 20 first-kernel sources: the 11 above, and those the `impl` rule and their own paths add;
- 26 second-kernel modules: the five, the entry file, `strict-json.js` and `wire.js`, and 18 modules the export-mutation rule binds;
- the 8 shared files.

`status.rs`/`status.js` and `project_status.rs`/`project-status.js` are in the set, so #287 and #284 would still have voided C37's run. Only #281's kind of change, outside the set and outside the ten defects, now leaves the run current. Consequences' first bullet overstated the gain; the queue on #165 stays useful for most kernel pull requests.

**Two readings the guard takes, both binding more where the text is silent:**
- **The entry file's `states` path.** The second kernel's entry reads its input with `strict-json.js` before dispatching `states`. The Decision binds the entry file whole but not what it calls, so the guard seeds the closure with the entry files' own `states` paths. That adds `strict-json.js`, and `wire.js` through the function that reads a check's input.
- **The scope of a non-literal `require`.** The Decision says such a `require` binds every module in `kernel2/`. The guard applies this to the modules the entry file loads. `test-run.js` has non-literal requires and never loads in the `states` process; applying the rule to it would bind all of `kernel2/` for good and keep run 146 stale for every change.

  This is the one reading that binds less than a literal one, and it is open to review.

**What would narrow the set** is analysis of which functions the `states` path reaches, not which modules: `intent.rs` needs one function of `acts`, and through it one of `status`. That is a different rule and would need its own decision. This amendment does not make one.
