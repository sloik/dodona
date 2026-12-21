---
id: "0060"
title: Records that most pull requests add live in files of their own, so two pull requests do not edit the same lines
status: proposed
date: 2026-12-17
governs:
  - spec/runs/index.json
  - spec/CLAIMS.md
  - tools/check_repo.py
  - tools/metrics.py
  - docs/gap-checks.md
supersedes: []
---

# 0060. Records that most pull requests add live in files of their own, so two pull requests do not edit the same lines

## Context

Four shared places are appended to at the end by most pull requests:

- `GAP_CHECKS` in `tools/check_repo.py`: every new gap check (rule 11);
- the check table in `docs/gap-checks.md`: every new gap check;
- the "Recorded runs" section at the end of `spec/CLAIMS.md`: every recorded run;
- the `runs` list in `spec/runs/index.json`: 127 entries on `0044ac04`, every recorded run.

Two open pull requests that each add one of these conflict as soon as either merges. The second then needs a merge of `main`, a fresh review of that merge commit, and a full CI restart of about 1.5–2 hours. On 16–17 December that happened at least six times: #307/#310, #311 twice, #312, #308 and #309 ([#317](https://github.com/sloik/dodona/issues/317)). Authors have begun placing new entries away from the end to dodge it. That spreads the problem without removing it.

Only `tools/check_repo.py` (the claim check) and `tools/metrics.py` read `spec/runs/index.json`. Each run's outputs already sit in a folder of their own (`spec/runs/run-<n>/<model>/`), and no output folder holds a file beyond those its entry lists.

## Decision

- **A recorded run is one file.** Each entry now in `spec/runs/index.json` moves unchanged to `spec/runs/records/<id>.json`, where `<id>` is the entry's `id` (for example `run-151-attempts`). The claim check and `tools/metrics.py` read every file in that folder. A file whose name is not its `id`, two files with one `id`, or a stray file is refused. `spec/runs/index.json` is removed.
- **A run's account is one file.** The prose and case table of each `### Run <n>` section move unchanged to `spec/runs/run-<n>/README.md`. In `spec/CLAIMS.md`, "Recorded runs" keeps one line per run, `### Run <n>` and a link, sorted by number. Two pull requests that each add a run still add a line to the same list, but at different places in it, so they conflict only when their run numbers are adjacent. Run numbers are claimed on the coordination issue as now.
- **Check lists are sorted.** `GAP_CHECKS` and the `docs/gap-checks.md` check table are sorted by check name, and a gap check refuses either list out of order, with a planted control. New checks then land where their names fall.
- **The move is a pure move.** In the pull request that makes it, every claim that is `checked` stays checked, citing the same run. Every recorded digest is byte-for-byte unchanged. `tools/metrics.py` reports the same numbers before and after, apart from the identities of the moved items.

## Consequences

- **Changing what the claim check reads changes what claims are judged against.** This record needs acceptance under 0054 before anything is built. The change to `tools/metrics.py` also trips the metrics workflow's rule that a change to the tool is reported for owner review. Under 0052, a session apart from the author merges over that finding.
- **History stays where it is.** Existing `spec/runs/run-<n>/` output folders don't move. The pull request adds `records/` and the per-run `README.md` files beside them.
- **The list of runs in `spec/CLAIMS.md` is still a shared list.** Sorted, it conflicts only for adjacent run numbers. If that still causes conflicts, the next step is to drop the list and let the folders be the index.
- **Sorting `GAP_CHECKS` is a large reorder.** The pull request that sorts it must show the metrics identity comparison explicitly, so that a renamed or dropped check cannot hide inside the reorder.
- **It does not remove every conflict.** Two pull requests that change the same claim's row, the same model or the same kernel still conflict, as they should. Only conflicts that come purely from adding at the same place go away.

## What would show this wrong

- Two pull requests started from the same `main`, each adding one recorded run (with distinct, non-adjacent numbers) and one gap check, still conflict when merged one after the other.
- After the move, a claim that was checked is no longer checked, a digest changed, or `tools/metrics.py` reports a different count.
