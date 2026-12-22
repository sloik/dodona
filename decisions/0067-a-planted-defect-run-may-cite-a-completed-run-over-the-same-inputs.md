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

**The shards run in a tree that holds only their declared inputs.** One committed list names every file and directory the shards may read. A shard job copies exactly those tracked files from the commit under test into an empty directory, removes the checkout and its `.git`, and runs the planted-defect runner there. The source commit is read before the checkout is removed.

**A forgotten input is then missing, not merely unlisted.** A shard that needs it fails, or behaves the same whatever the file holds. Either way a tracked file outside the list can't change a shard's result, so nothing has to prove that it isn't read.

**The tree is not the whole environment.** Removing the checkout does not stop a read by absolute path, from the home folder or over the network. The code that runs is itself in the digest, so a deliberate read of that kind is visible in review; an accidental one, by an installed tool, is not prevented. The tree holds files only, so a directory that is empty in a checkout is absent here, and git does not track one either.

**The list names whole directories where the shards read by directory:** `kernel/`, `kernel2/` and `conformance/`, with both defect manifests. It names single files elsewhere: the judge tools, the modules they import, the provider files and the project files they read. It also names `checks.yml` itself, whole, and every file a shard job installs from, such as a lockfile or a hash-locked requirement list. A shard job that installs from a file outside the list fails the guard below.

**The digest covers both the list and its contents:** the sorted paths of every file copied, with the content and mode of each. A file added under a listed directory changes the digest, and so does a change to the list.

**It also covers the toolchain identity, not only the pins:**
- the runner image name and version GitHub reports (`ImageOS`, `ImageVersion`);
- the versions of Rust, Node and Python that the shard jobs actually ran, as each reports them.

A run on a different image or toolchain never matches.

**Why not derive the list from the code.** This record first said so: start from named roots, follow every import, path literal and named directory, and widen on any doubt. That was measured on 2026-12-22, before anything was built. A tool that names `tools` as a directory brings in `tools/check_repo.py`, which names nearly everything else. The set came to 3,066 of 3,071 tracked files, and 1 of the 77 pushes to `main` since 2026-12-14 left it unchanged. The rule was safe and saved nothing.

A declared list of 407 files left 52 of the same 77 pushes unchanged. That is an upper limit on what could be cited, because it ignores image and toolchain changes. In a tree with 406 of those files (all but `checks.yml`), nine of the second kernel's thirteen judges gave the same counts as in the full checkout. The first version of that tree lacked two judge tools, and both of those judges failed at once because of it, which is the behaviour this rule relies on. These are `self` measurements with a prototype on one machine. The other four judges, the first kernel, the unit witnesses and a complete shard were not run this way.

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
- **A guard in `tools/check_repo.py`** requires every shard job to build its tree from the list and to remove the checkout before the runner starts. Its planted controls each change one thing and must fail:
  - a shard job that runs in the checkout;
  - a shard job that keeps `.git`;
  - a listed path that no longer exists;
  - a shard job that installs from a file the list does not name;
  - a summary that does not compare the judges' reports with a full checkout;
  - a digest computed from anything but the files copied.
- **A shard run with one input withheld must not succeed.** The unchanged kernel's judges are run in a tree without one judge tool, one module a judge imports (`tools/canonical.py`) and one data file under `conformance/`, each in turn.
- **The reconciler gets a planted defect:** a cited receipt with a different digest, or from a run that isn't a successful `main` push of `checks.yml`, must be refused.

**A missing file must not pass quietly, whichever change made it matter.** A judge that skips a case because a file is absent would report fewer cases, not a failure. The shards don't compare a judge's number of cases with a known total, so nothing would notice. The file can start to matter through a change to a judge as easily as through a change to the list. So every shard run that is not a citation is compared:
- each shard set records what every judge reported for the unchanged kernel in the declared tree: its counts, and the names of its cases where the judge prints them;
- the summary job runs the same judges once on the unchanged kernel in a full checkout of the same commit;
- any difference fails the summary, so that run can never be cited.

A new digest always means a new shard run, so no digest is cited before it has been compared. The comparison costs one pass of the judges, not one for each defect. Where a judge prints only counts, one case skipped and another repeated would still match; that is a known limit.

## What this record does not decide

- **Which other jobs may cite results.** It covers the planted-defect shards only.
- **Draft pull requests.** [Decision 0068](0068-a-draft-pull-request-runs-no-heavy-checks.md) covers those.
- **The metrics self-test's anchor text (#380).** It is a separate gap, with its own check.
- **Merge queues.** GitHub documents them for organisation-owned repositories. That is inferred from its documentation, not tried here.

## What would show this wrong

- A planted defect that a cited run did not catch, while a fresh run of the same commit catches it. The set would then miss an input.
- A shard succeeding with a judge tool, a module a judge imports, or a data file a judge reads left out of the list.
- A shard that reads a file from outside its tree, through `.git`, the runner's checkout or the network.
- A judge reporting fewer cases in the declared tree than in the full checkout of the same commit.
- A summary passing with no shard run and no verified citation.
- A citation that can't be checked again after the cited run's own artifacts expire.
- Shard runner-minutes on `main` not falling after this lands, measured with `tools/metrics.py` over the same span as #380.

## Consequences

1. **Evidence format:** shard logs and receipts gain the input digest next to `source <commit>`. `kit_adequacy.py --reconcile`, `kernel2/plant.js` and `mutation_status.py` accept a cited receipt only with a matching digest and a citation record. Tests first, each with a planted defect.
2. **`checks.yml`:**
   - each shard job builds its tree from the list, and a job computes the digest;
   - a citation job with `actions: read` looks up and verifies a candidate;
   - the shard jobs run only without a verified citation;
   - the summaries fail closed as above.
3. **The trace reconciler:** it accepts a verified citation as the `main` commit's receipt. This part waited for the confirmation round, which ended on 2026-12-21.
4. **`docs/gap-checks.md`:** gains the declared-inputs guard and its planted controls.
