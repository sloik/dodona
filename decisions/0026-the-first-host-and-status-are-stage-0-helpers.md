---
id: "0026"
title: The first host and status command are stage-0 helpers, and a result is keyed by what was measured to have run
status: proposed
date: 2026-11-17
governs:
  - tools/host.py
  - tools/status.py
  - providers/tlc/
  - .github/site/pins.json
supersedes: []
---

# 0026. The first host and status command are stage-0 helpers, and a result is keyed by what was measured to have run

[Decision 0034](0034-a-kernel-runs-a-project-and-reports-its-status.md) amends this decision for the kernel's `status` and `run` commands.

## Context

A kernel could work out status from a scenario, and a model checker ran in CI, but the two had never met: no provider spoke the protocol for real, nothing was written to a ledger, and no status was derived for dodona itself. Joining them needs a program that starts a provider, has runs executed, and passes results to a kernel. The seed kernels do none of that ([0025](0025-the-first-seed-kernel.md)).

## Decision

**Where the host lives, for now.** `tools/host.py` and `tools/status.py` are stage-0 helpers in the sense of [0023](0023-stage-0-checks-run-in-ci-with-disposable-helpers.md): Python, standard library only, disposable. They decide nothing about status. The host carries messages and enforces the rules about them; every identity, every ledger line and every status comes from a kernel. When a kernel can host providers itself, these two files go.

**Two halves.** The host is split into `collect`, which needs the executor, and `conclude`, which needs a kernel, because in this repository's own CI they are different machines. Everything `collect` learned is saved as files, and `conclude` refuses a run whose description differs from the one that was executed.

**The first provider.** `providers/tlc/` drives the model checker dodona already used. It describes runs and interprets their output; it never starts anything. A configuration that must show a violation is a planted defect when a design configuration checks the property it breaks, and is otherwise a check that something can happen, which holds when the violation is found. One function reads the checker's output, shared with the older tool, so the two cannot disagree.

**A result is keyed by what was measured.** The executor measures the digest of each tool file it ran. The key of an evidence record is built from those measurements, not from what was asked for. Status builds the key it looks for from the lock. So a result made with a tool the lock does not pin, or pins differently, is in the ledger and never counts. A tool pinned differently from what was measured ends every run of the job as `tool-mismatch` before the provider is asked anything.

**Pins used by the Stage-0 runs.** The site keeps a list of the files its executor must be measured to run, `.github/site/pins.json`. It is written by hand and pins single files. The lock of [0008](0008-reproducibility-levels.md) pins whole tool trees by a digest verified against upstream. The Stage-0 executor measures the Java launcher file and uses the runtime provided by the site.

The Stage-0 reference generator writes draft locks for staged single-file releases, complete ZIP trees, and executable TAR members. The local executor can run Node under a generated exact platform pin. Model jobs use their separate site pins. [Staged lock generation](../docs/configuration.md#generate-a-draft-lock-from-staged-releases).

**Three ways a job proves nothing.** The executor measures its tools before the first run and writes a marker after the last. A job counts as finished only if the queue's own client reports a clean end and the marker is there; either alone is not enough, because a queue can stop a job after its files are written. Every job is sent from one function, which the older model tool uses too. If the job did not finish, and every run of it ends as `job-incomplete`, whatever outputs it left. If a measurement is missing the runs end as `tool-unmeasured`. If a measurement differs from a pin they end as `tool-mismatch`. None of these reaches the provider, and none can become a verdict.

**Schemas for current outputs.** The [Stage-0 evidence schema](../protocol/stage0-evidence.schema.json) describes the evidence bodies written by the Stage-0 model host. The [project evidence schema](../protocol/project-evidence.schema.json) describes the entries native project `run` appends. The [project status schema](../protocol/project-status.schema.json) describes the report native `status` emits. CI validates retained model evidence bodies against their respective schemas and exercises both native schemas against both kernels. The richer [evidence record](../protocol/evidence-record.schema.json) and [agent-facing status](../protocol/status.schema.json) remain protocol drafts.

The staged release resolver writes locks in the [draft schema](../protocol/lock.schema.json) for exact releases already selected and staged. The local executor consumes a matching generated Node pin. Stage-0 model jobs use the site file pins described above.

**Protocol changes this forced.** A run description may give the directory a program starts in, and may name a file of a tool in an argument as `${tool:NAME}/PATH`; a tool tree need not be placed in the working directory; a check request carries the link from a planted defect to what it must break. Three rules were added to those a schema cannot express, each with a case in `conformance/provider/check-cases.json`.

*Amended by [decision 0033](0033-a-kernel-hosts-providers.md), proposed: a kernel is to take over hosting providers and the status command from these helpers. Until its second step, CI still runs `tools/host.py` and `tools/status.py`. `tools/host.py check` stays as a reference the kit is checked against.*

## Consequences

- dodona's own status is now worked out by a kernel in CI and published with each run. It is `draft` for every intent, because nobody has confirmed the criteria through an act a kernel can read, and the project is `unknown`. That is the honest answer, and making it better is the owner's act, not the agent's.
- Criteria are tied to obligations by a `checks` line in an intent's front matter. Only two criteria of one intent have one. The rest are checked by things that are not yet obligations.
- The host's rules are tested by a provider that breaks them one at a time. The host itself is not a kernel and passing these cases says nothing about a future kernel's host.
- Two stage-0 programs now sit between the provider and the kernel. Anything they get wrong is not caught by the conformance kit, which judges kernels.

- Ledger entries are not signed. A ledger file counts as the record of the writer it names, so whoever can write a ledger file can write results into it, and `tools/status.py --ledger FILE` will count them. The CI ledger is trusted because only a run on `main` writes it, not because of anything in its entries. Signing entries needs a key out of the worker's reach, the same as for acts ([issue 26](https://github.com/sloik/dodona/issues/26)).

## What would show this wrong

- A result recorded with one tool counting as evidence after the lock pins another.
- A provider that breaks a listed rule and still gets a verdict recorded as passed.
- The host working out a status, an identity or a ledger line itself instead of asking a kernel.
- The two halves disagreeing about what was run and a verdict being recorded anyway.
