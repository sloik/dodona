---
id: "0089"
title: A pull request's planted-defect run may be cited when git shows its files
status: accepted
date: 2026-12-26
governs:
  - .github/site/README.md
  - .github/site/cite_run.py
  - .github/site/intent_trace_status.py
  - .github/site/mutation_status.py
  - .github/site/reconcile_trace.py
  - .github/site/shard_tree.py
  - .github/workflows/checks.yml
  - .github/workflows/lint.yml
  - .github/workflows/trace-reconciliation.yml
  - conformance/project/mutation-receipt.test.js
  - conformance/project/self-grant-evidence.test.js
  - docs/gap-checks.md
  - tools/check_repo.py
supersedes: []
amends:
  - "0067"
---

# 0089. A pull request's planted-defect run may be cited when git shows its files

## Context

[Decision 0067](0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md) lets a run cite an earlier one over the same inputs instead of planting every defect again. It leaves pull requests out: "A pull request's run is never a candidate, because a pull request can change the workflow that vouches for it."

So a change to a kernel is planted twice over the same files, first in the pull request and then by the push that merges it. Every push that follows before that one has ended plants them once more ([issue 519](https://github.com/sloik/dodona/issues/519)).

From what the shards themselves recorded between 24 December 2026, 23:30 UTC and 26 December, 17:00 UTC:

- 19 runs planted all defects to the end. Nine of them did it over files and tools that an earlier complete run had covered. That took 158 of 325 machine hours.
- In all nine cases the first of these runs was a pull request's.

0067's reason is right, and this record keeps it. What a run says about itself is still not believed. But three facts let git answer in its place:

- **GitHub runs a pull request on a merge of its head with `main`.** Afterwards it names only the head. The receipts name the merge, but the run wrote them itself.
- **What vouches for a run is among its inputs.** The workflow, the list of inputs, and every script that builds the tree, computes the digest or verifies a citation are listed files (0067). Whoever knows which listed files a run had knows these too.
- **A run can have met another branch than `main`.** A pull request's base can be changed, and one branch can serve several pull requests.

## Decision

**1. Where the lookup goes.** It walks back through `main`'s first parents from the commit checked out, as long as the listed files stay the same. At each commit it looks at the push to `main`, and then at the runs that the pull request merged there had made before, the newest first. A pull request begins with its own earlier runs. The nearest run that planted its own defects and succeeded is the one candidate. That is 0067's rule for a push, and it now holds for a pull request too.

**2. When a pull request's run may be cited.** Only if git shows that it ran the listed files of the commit that cites:

- Nobody can say for certain which merge it ran. So each one it can have been is made again: the head with every commit of `main` that it doesn't hold, and with the newest one that it does. All of them have to give exactly these listed files.
- No listed file under `.github/` may differ in any of these commits of `main`. So a pull request that changes the workflow, or a script that vouches for a run, can't vouch for itself. Such a change is planted again on `main`.
- None of these merges held a file, listed or not, that neither that commit of `main` nor the commit that took the head in holds. A pull request can add a file in one head and take it out in the next. In the run of the first it can have stood in for a module that a script imports (rule 8).
- Every pull request that had been opened from the branch by then goes into `main`, and its base was never another branch or rewritten.

**3. Everything else in 0067 stays.** The run is this repository's `checks.yml`, from one of its own branches. It succeeded with all its shards and both summaries. Its receipts carry the same digest, tools included, and reconcile again from their logs. Citations don't chain, and a manual run cites nothing.

**4. A miss in a pull request's run counts now,** if the run can have had these files. 0067 left it out only because such a run could never be cited. The lookup asks about the runs at every commit that a pull request has brought into `main`, and about the citing one's own, for as long as GitHub keeps what they found. So a miss counts at an earlier commit of the branch as well, if `main` has held other files in between, and if the pull request came from a fork.

**5. A citation names two commits:** `commit`, which the receipts name, and `head`, which GitHub names. For a push they are the same. The commit that ran may also be the very one that cites: as long as `main` doesn't move, GitHub runs a head on the same merge again. So the two checks that read the receipts for intents 0005 and 0006 no longer ask for another commit. They still hold the receipts, the logs and the citation to one commit and one digest. The trace asks for everything above once more before it counts a cited run, and it binds the run with its event and both commits.

**6. The lookup and the trace may read pull requests** (`pull-requests: read`). They still write nothing.

**7. A run counts its own shards or cited ones, in every attempt.** All jobs of a run can be run again, and what the earlier attempts left is still there. If one of them planted the defects itself, the lookup cites nothing, even if all that is left is what a failed shard had found. If one of them cited and this one doesn't, a note takes the place of the old citation. Until now such a run could end red with nothing wrong ([issue 481](https://github.com/sloik/dodona/issues/481)).

**8. What plants the defects, and what vouches for them, runs among listed files only.** Python looks for a module beside the script before it looks into its own library. So a file that nobody had listed, with the name `argparse.py` for example, could run in a shard before the checkout was removed, and no digest showed it. The same goes for the job that looks for a run to cite, and for the two summaries, which compare the judges' reports, reconcile the logs and verify a citation. While only pushes to `main` were cited, such a file stood in `main` for everyone to see. A pull request can add it in one head and take it out again in the next, and the run of the first would then vouch for the merge.

So each of these jobs first copies the listed files out of the commit under test, and starts every script in that copy. The script that makes the copy runs from a folder that holds only it and the module it needs, both taken from the same commit. One job stays in the checkout on purpose: it judges the unchanged kernels among all files, and the summaries compare the shards with it. For that job there is the third point of rule 2.

No such file may get into `main` either, since other scripts do run in a checkout of it. The repository check refuses:

- every link and every submodule, whatever its name, because Python takes a link to a folder for a package;
- every compiled file, and any other kind that Python could load and no check here reads;
- a file or folder beside a script with the name of one of Python's own modules, of a library that a script imports, or of a module that these look for and go on without;
- a module that stands in two places, in two folders or as a file and a folder in one;
- any module in the first folder, where a program without a file starts.

This check runs in the checkout itself, so some of these files could take it over. Lint looks for those as well, with programs that no file of the checkout can take over: ruff for the names of Python's own modules, and git for links, submodules and compiled files.

## What this does not settle

- **Squash merges, rebase merges and fast-forwards.** After the first two, the pull request's head isn't in `main`'s history. After the third, no commit of `main` merges it. Nothing is cited then, and the shards run as they do today. If the branch had taken `main` in before such a fast-forward, the commits that `main` pointed to until then stand beside its line. Its first parents no longer say what a run met, so from then on nothing at all is cited, as long as GitHub lists a push of one of those commits. This has not happened in this repository.
- **Scripts that run in a checkout of `main`.** The collectors of the evidence, the trace and the repository check do. Rule 8 keeps out of `main` what would run in the place of a module. It can't do more: whoever gets a harmful change past the review doesn't need such a file, because these scripts are no listed files and can be changed themselves.
- **A push that comes while `main` itself still plants.** After a squash merge, or a change to the workflow, `main` has to plant for itself. Whatever is merged before that run has ended finds nothing to cite and plants as well. So nothing should be merged in that time.
- **A pull request that changes a judge, or the tool that plants the defects.** Its run can be cited. The run on `main` would use the same changed tool and say the same, so planting again would show nothing new. The review of the change has to judge it.
- **Somebody who may change `main`'s own rules.** Nothing in this repository stops them.
- **A miss at a commit that isn't in `main`'s history,** because its pull request isn't merged, was squashed or rebased, or because the branch was rewritten before the merge. It isn't looked for, just as a run there can't be cited.
- **A miss in a pull request that went into another branch than `main` when it ran.** Its run met a commit of that branch, and the lookup tries only merges with `main`. To find such a miss, it would have to ask GitHub for the base of every failed run, which is hundreds of questions each time. None of the 349 pull requests until 27 December 2026 goes into another branch.
- **Deleted runs.** Whoever can delete a run deletes its miss as well.
- **Old misses, and misses that finish after the lookup.** Both limits of 0067 stay.

## Alternatives considered

- **Believe the receipts.** They name the merge that ran. But the run writes them, and that is what 0067 objects to.
- **Allow a merge only when the branch holds the newest `main`.** Then there is only one merge to look at. But every other merge asks for a new head, and every new head plants all defects again.
- **Merge nothing until `main`'s run has ended.** This is what we do today. It avoids the repeats of later pushes, but not the one after the merge itself, and each merge costs nearly two hours of waiting.

## Consequences

The tests come first and are seen to fail.

1. **`cite_run.py` and `shard_tree.py`:** the walk, the questions to git, the misses, and the folder that the scripts run from. Each rule above has a test, those about git in a real repository, and each is taken out once to see that a test objects.
2. **`reconcile_trace.py` and `intent_trace_status.py`:** a cited run may be a push to `main` or a pull request's run, with both commits. Anything else is refused as before.
3. **`tools/check_repo.py`:** only the lookup may read other runs and their pull requests, and it may write nothing. The trace's permissions are held to the same. A lookup that cites nothing has to leave its note, even when it runs out of time. The shard's first step, the lookup and the steps of both summaries are run among files that would take over the script if it ran in the checkout, and each is also run there, to see that this would be noticed. Another check refuses such files in the repository, holds both lint commands to their text, and tries the one that asks git on every kind it has to refuse.
4. **The two checks that read the receipts:** each loses the one line that asked for another commit. A test tries both, and every defect planted in their evidence, on a run's own receipts and on cited ones. Until now nothing had tried them on a citation.
5. **The [site guide](../.github/site/README.md) and [docs/gap-checks.md](../docs/gap-checks.md)** say what may be cited.

This change touches listed files under `.github/`, so by rule 2 it is planted again on `main` when it is merged. The merges after it are the first that can save anything.

## What would show this wrong

- A cited run whose shards had other files than the commit that cites it.
- A planted defect counted as caught through such a citation, which a fresh run of the citing commit doesn't catch.
- A cited run of a pull request that changed the workflow or a listed script under `.github/`.
- A path in `main` that Python takes for a module the importing script didn't mean, and that neither lint nor the repository check refuses.
- A push that merges a pull request with a merge commit, over files that this pull request's last complete run had, and that plants them all again although nothing in the list above stood in the way.

## Acceptance

Accepted as written at `69148925cba30eaed5de3bcbdba9b0f928fa5e20` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/531-named` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "So a pull request that changes the workflow, or a script that vouches for a run, can vouch for itself." The key was sealed on #165 before the reviewer started (comment 8127095623, SHA-256 `b6565f62d389e8dc847f472e7bfb80cc76670774c1397e99ee1173844c52dee9`) and revealed with the full review after it.
