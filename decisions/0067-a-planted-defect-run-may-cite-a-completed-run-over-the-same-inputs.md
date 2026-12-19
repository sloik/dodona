---
id: "0067"
title: A planted-defect run may cite a completed run over the same inputs
status: proposed
date: 2026-12-19
governs:
  - .github/workflows/checks.yml
  - .github/workflows/trace-reconciliation.yml
  - .github/site/mutation_status.py
  - .github/site/reconcile_trace.py
  - .github/site/intent_trace_status.py
  - tools/kit_adequacy.py
  - kernel2/plant.js
  - tools/check_repo.py
  - docs/gap-checks.md
supersedes: []
amends:
  - "0049"
  - "0065"
---

# 0067. A planted-defect run may cite a completed run over the same inputs

## Context

The 16 planted-defect shards take about 92% of a full `checks.yml` run, roughly 940 of 1,005–1,047 runner-minutes. Over about 27.5 hours, 9 pushes to `main` used about 9,300 runner-minutes, as much as every pull request together. CI is compute-bound: jobs wait an hour or more for a runner.

Many of those shard runs repeat a run that already finished on the same inputs:
- **On `main`:** 3 of those 9 pushes changed only prose (`536d0fa0`, `e37f292a`, `4a60c672`), so their shard inputs were byte-identical to their parent's. [Decision 0065](0065-select-pull-request-checks-by-input.md) keeps full coverage on every push to `main`, so each ran the shards again.
- **On pull requests:** a change to a file no shard reads still runs both shard sets.

These figures come from a `helper` review (#380). Part of that review was run locally. They are not verified counts.

Three facts shape the rule:
- **A shard receipt names one commit.** `kit_adequacy.py --reconcile --commit` requires every shard log to start `source <commit>`, the checkout's own commit. `mutation_status.py` reconciles with that commit. So a receipt from another commit can't be counted today without a change to the evidence format.
- **The shards read through subprocesses as well as imports.** `tools/kit_adequacy.py` and `kernel2/plant.js` each name judge tools in their `JUDGES` lists (`run_kit.py`, `run_ledger_cases.py`, `run_status_cases.py`, `conformance/project/probe_native_executor_resume.py` and others). Those import further modules of `tools/` and read data under `conformance/`. An import closure of the two entry files misses all of it.
- **A hand-written list of what a job doesn't read goes wrong.** #380 found `docs/gap-checks.md` on 0065's prose list while the metrics self-test reads fixed text in it.

## Decision

### The input set

**The universe is every file the repository tracks.** Each tracked file is either in the shard input set, or shown not read by the derivation below. Nothing is left unclassified.

**The set starts from named roots:**
- the shard and summary jobs of `checks.yml`;
- `tools/kit_adequacy.py` and `kernel2/plant.js`;
- every tool named in either `JUDGES` list, and every other file either one starts as a subprocess;
- both kernels, `kernel/` and `kernel2/`, whole, with both defect manifests;
- the whole of `conformance/`;
- the toolchain pins, lockfiles and hash-locked requirement lists any shard job installs from.

**It grows by references, and any doubt widens it, as in [decision 0058](0058-c37-binds-what-decides-the-states-comparison.md):**
- a file in the set adds every file it imports or requires;
- it adds every file it names by a path literal, and every file in a directory it names;
- a module it names by module name adds that module;
- a path built at run time, a non-literal `require` or import, or a glob adds the whole directory tree it starts from;
- a file the derivation can't parse is in the set, and so is every file in its directory.

**Only files outside the set may differ.** A file outside the set that a shard does read is the risk this rule exists to prevent: its change would leave the digest the same while the shards' behaviour changes. The guard below is what catches that.

**The digest covers both the set and its contents.** It covers the sorted list of paths in the set and the content of each. So a file added to the set changes the digest even when no old file changed.

**It also covers the toolchain identity, not only the pins.**
- the runner image name and version GitHub reports (`ImageOS`, `ImageVersion`);
- the versions of Rust, Node and Python that the shard jobs actually ran, as each reports them.

A run on a different image or toolchain never matches.

### Citing a run

**A run may cite a completed run instead of running the shards.** It cites one when a candidate's verified receipts carry the same digest. With no match, it runs the shards.

**Candidates:**
- **For a push to `main`:** the nearest first-parent ancestor that has its own successful result, not a citation.
- **For a pull request:** the newest such result from a push to `main`.
- **For a manual run (`workflow_dispatch`):** none. It always runs the shards in full.

Citations never chain, because a candidate must have run its own shards.

**The citing workflow verifies the cited run itself.** A citation job, the only job given `actions: read`, checks:
- the run is this repository's `checks.yml`;
- it ran on a push to `main`;
- it concluded `success`, with both shard sets and both summaries successful;
- its head commit is the one recorded.

It then downloads that run's shard logs and receipts and reconciles them again, requiring the same digest. A lookup error, a download error or a reconciliation failure fails the job. It does not fall back to a skip.

**The citation outlives the cited run's artifacts.** The citing run re-uploads the cited shard logs and receipts as its own artifacts. It adds a citation record naming the cited run's ID, attempt, commit and digest. `mutation_status.py` and the trace reconciler read only the citing run's artifacts. So a citation lasts as long as the citing run's own evidence, and it can be checked again later.

**A summary passes over skipped shards only against a verified citation.** That means the citation job succeeded in the same run. With no citation and no shard run, or with a failed citation job, the summary fails. A skipped job still supplies no evidence, as 0065 says.

**Scope:** this reverses 0065's sentence "Keep the existing coverage on pushes to main" for the planted-defect shards only. The three platforms, conformance and every other job still run on every push to `main`. The trace reconciler ([decision 0049](0049-a-scheduled-reconciler-joins-the-protected-combined-trace.md)) accepts a verified citation in a `main` push's run as that commit's own receipt.

### The guard

The rule is checked before anything relies on it:
- **A guard in `tools/check_repo.py`** computes the set and fails when a root is missing from it. Its planted controls each remove one thing and must fail:
  - a judge tool from each `JUDGES` list, such as `tools/run_status_cases.py`;
  - a module a judge imports, such as `tools/canonical.py`;
  - a data file under `conformance/` a judge reads;
  - a non-literal `require` that must widen to its directory.
- **The reconciler gets a planted defect:** a cited receipt with a different digest, or from a run that isn't a successful `main` push of `checks.yml`, must be refused.

## What this record does not decide

- **Which other jobs may cite results.** It covers the planted-defect shards only.
- **Draft pull requests.** [Decision 0068](0068-a-draft-pull-request-runs-no-heavy-checks.md) covers those.
- **The metrics self-test's anchor text (#380).** It is a separate gap, with its own check.
- **Merge queues.** GitHub documents them for organisation-owned repositories. That is inferred from its documentation, not tried here.

## What would show this wrong

- A planted defect that a cited run did not catch, while a fresh run of the same commit catches it. The set would then miss an input.
- The guard staying green with a judge tool, a module a judge imports, or a data file a judge reads left out of the set.
- A summary passing with no shard run and no verified citation.
- A citation that can't be checked again after the cited run's own artifacts expire.
- Shard runner-minutes on `main` not falling after this lands, measured with `tools/metrics.py` over the same span as #380.

## Consequences

1. **Evidence format:** shard logs and receipts gain the input digest next to `source <commit>`. `kit_adequacy.py --reconcile`, `kernel2/plant.js` and `mutation_status.py` accept a cited receipt only with a matching digest and a citation record. Tests first, each with a planted defect.
2. **`checks.yml`:**
   - a job computes the set and the digest;
   - a citation job with `actions: read` looks up and verifies a candidate;
   - the shard jobs run only without a verified citation;
   - the summaries fail closed as above.
3. **The trace reconciler:** it accepts a verified citation as the `main` commit's receipt. The confirmation round needs a stable reconciler, so this part lands only after the round's freeze commit, not before.
4. **`docs/gap-checks.md`:** gains the input-set guard and its planted controls.
