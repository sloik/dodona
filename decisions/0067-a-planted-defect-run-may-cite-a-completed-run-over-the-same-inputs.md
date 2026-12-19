---
id: "0067"
title: A planted-defect run may cite a completed run over the same inputs
status: proposed
date: 2026-12-19
governs:
  - .github/workflows/checks.yml
  - tools/kit_adequacy.py
  - .github/site/mutation_status.py
  - tools/check_repo.py
supersedes: []
amends:
  - "0065"
---

# 0067. A planted-defect run may cite a completed run over the same inputs

## Context

The 16 planted-defect shards take about 92% of a full `checks.yml` run, roughly 940 of 1,005–1,047 runner-minutes. Over about 27.5 hours, 9 pushes to `main` used about 9,300 runner-minutes, as much as every pull request together. CI is compute-bound: jobs wait an hour or more for a runner.

Many of those shard runs repeat a run that already finished on the same inputs:
- **On `main`:** 3 of those 9 pushes changed only prose (`536d0fa0`, `e37f292a`, `4a60c672`), so their shard inputs were byte-identical to their parent's. [Decision 0065](0065-select-pull-request-checks-by-input.md) keeps full coverage on every push to `main`, so each ran the shards again.
- **On pull requests:** a change to `.github/site/`, a decision tool or a workflow the shards don't read still runs both shard sets.

These figures come from a `helper` review (#380). Part of that review was run locally. They are not verified counts.

Two facts shape the rule:
- **A shard receipt names one commit.** `kit_adequacy.py --reconcile --commit` requires every shard log to start `source <commit>`, the checkout's own commit. `mutation_status.py` reconciles with that commit. So a receipt from another commit can't be counted today without a change to the evidence format.
- **A hand-written list of "files a job doesn't read" goes wrong.** #380 found `docs/gap-checks.md` on 0065's prose list while the metrics self-test reads fixed text in it. Any reuse rule keyed on such a list repeats that mistake.

## Decision

**A shard result is keyed by a digest of the shard inputs, not by a commit or a route.** The shard input set is computed from the repository, as [decision 0058](0058-c37-binds-what-decides-the-states-comparison.md) computes what C37 binds. It includes:
- the import closure of `tools/kit_adequacy.py` and `kernel2/plant.js`;
- both kernels, both defect manifests and the conformance kit;
- `checks.yml`, toolchain pins and lockfiles.

Anything the computation can't classify counts as an input. The digest covers the content of every input, so a file the computation missed changes nothing only if it truly isn't read. Any doubt makes the set bigger, never smaller.

**A run may cite a completed run instead of running the shards.** It cites a named run whose shard sets both finished successfully and whose receipts carry the same digest. With no match, it runs the shards. A cited receipt is evidence from that named, completed run, recorded with its run ID and commit. A skipped or cancelled shard never counts, and neither does a run that didn't finish.

**On `main`, the candidate is the first parent.** It is resolved back to the nearest first-parent ancestor with its own successful shard result. On a pull request, the candidate is the newest such result on `main`. This reverses 0065's sentence "Keep the existing coverage on pushes to main" for the planted-defect shards only. The three platforms, conformance and every other job still run on every push to `main`.

**The rule is checked before it is relied on.** It needs:
- **A guard in `tools/check_repo.py`:** the computed input set must contain every file the shards read. Planted controls show it fails when one is left out, starting with a file under `kernel2/` and the workflow itself.
- **A planted defect for the reconciler:** a receipt cited with a different digest must be refused.

## What this record does not decide

- **Which other jobs may cite results.** It covers the planted-defect shards only.
- **Draft pull requests.** [Decision 0068](0068-a-draft-pull-request-runs-no-heavy-checks.md) covers those.
- **Merge queues.** GitHub documents them for organisation-owned repositories. That is inferred from its documentation, not tried here.

## What would show this wrong

- A planted defect that a cited run did not catch, while a fresh run of the same commit catches it. The digest would then miss an input.
- A guard that stays green with a shard input left out of the computed set.
- A cited receipt from a run that didn't finish, or whose digest differs.
- Shard runner-minutes on `main` not falling after this lands, measured with `tools/metrics.py` over the same span as #380.

## Consequences

1. **Evidence format:** shard logs and receipts gain the input digest next to `source <commit>`. `kit_adequacy.py --reconcile` and `mutation_status.py` accept a cited receipt only with a matching digest and the cited run's ID. Tests first, with a planted defect.
2. **`checks.yml`:** a step computes the digest and looks for a matching completed run. The shard jobs run only without one, and the summaries still always report.
3. **The trace reconciler:** it already reads each `main` commit's own receipt, so it must accept a cited one with the same checks. The confirmation round needs a stable reconciler. So this part lands only after the round's freeze commit, not before.
4. **`docs/gap-checks.md`:** gains the input-set guard.
