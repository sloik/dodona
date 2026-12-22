---
id: "0060"
title: Records that most pull requests add live in files of their own, so two pull requests do not edit the same lines
status: proposed
date: 2026-12-17
governs:
  - spec/runs/
  - spec/CLAIMS.md
  - tools/check_repo.py
  - tools/metrics.py
  - docs/gap-checks.md
supersedes: []
amends:
  - "0058"
---

# 0060. Records that most pull requests add live in files of their own, so two pull requests do not edit the same lines

## Context

Four shared places are appended to at the end by most pull requests:

- `GAP_CHECKS` in `tools/check_repo.py`: every new gap check (rule 11);
- the check table in `docs/gap-checks.md`: every new gap check;
- the "Recorded runs" section at the end of `spec/CLAIMS.md`: every recorded run;
- the `runs` list in `spec/runs/index.json`: 127 entries on `0044ac04`, 136 on `0e14f7a1`, every recorded run.

Two open pull requests that each add one of these conflict as soon as either merges. The second then needs a merge of `main`, a fresh review of that merge commit, and a full CI restart of about 1.5–2 hours. On 16–17 December that happened at least six times: #307/#310, #311 twice, #312, #308 and #309 ([#317](https://github.com/sloik/dodona/issues/317)). Authors have begun placing new entries away from the end to dodge it. That spreads the problem without removing it.

Who reads them, on `0e14f7a1`:

- **`spec/runs/index.json`** is read by `tools/check_repo.py`, in three places, and by no other tool: the claim check and the guards of the runs that support claims. It also holds an `about` text that explains its fields. [Decision 0058](0058-c37-binds-what-decides-the-states-comparison.md) puts `listed_defects` there and governs the file, and `docs/doc-map.toml` exempts it by name.
- **The `### Run <n>` headings under "Recorded runs"** are what `tools/metrics.py` counts as recorded: a claim marked `checked` by a run with no such heading cannot be measured. Ten sections there are not runs, and run 7 has two sections.

Every one of the 93 runs has both an account and at least one entry. Saved outputs already sit in a folder for each run under `spec/runs/`: `run-<n>/`, or a longer name for runs 1 to 5. Of the 136 entries, 23 give no digests for their outputs. All 23 are superseded.

## Decision

- **A recorded run's entry is one file.** Each entry now in `spec/runs/index.json` moves unchanged to `spec/runs/records/<id>.json`, where `<id>` is the entry's `id` (for example `run-151-attempts`). What reads the index today reads every file in that folder. It refuses a file whose name is not its `id`, two files with one `id`, and a file that is not such an entry. The `about` text moves to `spec/runs/README.md`, below the text already there. In both texts, only what speaks of the index changes, to say that the files in the new folder hold what the index held. `spec/runs/index.json` is removed. This amends 0058 in one point: where the entry that holds `listed_defects` is kept. What a run binds does not change.
- **A run's account is one file.** The section or sections of each `### Run <n>` move to `spec/runs/run-<n>/README.md`, under a first heading `# Run <n>`, in the order they have now. The folder is made if the run has none, and existing output folders stay where they are. The words, tables and digests do not change. Two things may: the level of a heading, and the target of a link, so that each link reaches what it reached before. Links from elsewhere to a moved section change their target the same way.
- **There is no list of runs.** The folders are the index. `spec/CLAIMS.md` keeps "Recorded runs" with one sentence saying where the accounts are, and the ten sections that are not runs. A new run adds nothing there, so two new runs have no line in common, whatever their numbers. Run numbers are claimed on the coordination issue as now.
- **A run counts as recorded when its account exists.** `tools/metrics.py` takes the recorded runs from the files `spec/runs/run-<n>/README.md` whose first heading names that same run, instead of from headings in `spec/CLAIMS.md`. A claim marked `checked` by a run with no account still cannot be measured. The repository check requires an account for every entry and an entry for every account, as is the case today, so that neither can be added alone without notice.
- **Check lists are sorted.** `GAP_CHECKS` and the `docs/gap-checks.md` check table are sorted by check name, and a gap check refuses either list out of order, with a planted control. New checks then land where their names fall. Two new checks conflict only when no existing name lies between theirs.
- **The move is a pure move.** In the pull request that makes it, every claim that is `checked` stays checked, citing the same run. Every recorded digest is byte-for-byte unchanged. `tools/metrics.py` reports the same numbers and the same identities before and after: it has none for a run, and sorting changes no check's name.

## Consequences

- **Changing what the claim check reads changes what claims are judged against.** This record needs acceptance under 0054 before anything is built. The changes to `tools/metrics.py` and to `docs/doc-map.toml`, which must exempt the new files instead of the old one, are each reported for owner review. Under [decision 0070](0070-a-review-apart-answers-an-owner-review-finding-and-any-owning-session-merges.md) a review from a session apart answers those findings, naming the exact head commit and each finding, and any owning session may then merge.
- **One other record names the removed file in its header.** 0058 governs `spec/runs/index.json`, and the documentation check refuses a governed path that does not exist. The pull request that removes the file changes that one line of 0058's header to the new folder. This record governs the folder `spec/runs/`, which stays.
- **History stays where it is.** Existing `spec/runs/run-<n>/` output folders don't move. The pull request adds `records/` and the per-run `README.md` files beside them.
- **`spec/CLAIMS.md` no longer shows the runs in one place.** A reader finds a run from the claim that cites it or by opening `spec/runs/`. A sorted list was considered and dropped: a new run is numbered above every other, so two pull requests would both add their line after the same last one, and conflict every time.
- **Sorting `GAP_CHECKS` is a large reorder.** The pull request that sorts it must show the metrics identity comparison explicitly, so that a renamed or dropped check cannot hide inside the reorder. The metrics self-test plants one of its defects by two names that are neighbours in today's list, so that fixture changes in the same pull request and must still be caught.
- **It does not remove every conflict.** Two pull requests that change the same claim's row, the same model or the same kernel still conflict, as they should. Only conflicts that come purely from adding at the same place go away.

## What would show this wrong

- Two pull requests started from the same `main`, each adding one recorded run, with the next two free numbers, and one gap check, with an existing name between the two, still conflict when merged one after the other.
- After the move, a claim that was checked is no longer checked, a digest changed, a link reaches something else than before, or `tools/metrics.py` reports a different count or identity.
- A run's account or its entry is added without the other, and no check says so.
