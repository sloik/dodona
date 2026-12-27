---
id: "0096"
title: A planted defect is judged by the cases it names
status: accepted
date: 2026-12-27
governs:
  - conformance/README.md
  - docs/gap-checks.md
  - kernel/defects.json
  - kernel2/defects.json
  - kernel2/plant.js
  - tools/check_repo.py
  - tools/kit_adequacy.py
  - tools/run_check_cases.py
  - tools/run_kit.py
  - tools/run_run_cases.py
  - tools/run_status_cases.py
supersedes: []
---

# 0096. A planted defect is judged by the cases it names

## Context

A planted defect shows that the kit can fail: a kernel with the defect in it has to be rejected. Until now a planted kernel went to one judge after another until one of them rejected it, and then that whole judge ran again. The record of the run listed every case that had rejected it both times.

One run over all 1,377 planted defects took [28 hours of machine time](https://github.com/sloik/dodona/actions/runs/52097818253), and its longest job 134 minutes. A change of a kernel, a judge or the kit needs such a run in its pull request, and often another one on `main`. Nearly all of the time goes into cases that have nothing to do with the defect at hand ([issue 531](https://github.com/sloik/dodona/issues/531)).

915 of the 1,377 named the case that has to notice them. For the other 462 any rejection counted, whatever its reason.

## Decision

1. **Every planted defect of a kernel names at least one case that has to notice it.** The repository check refuses one that names none. A defect that only a unit test can notice names that test, as before.
2. **It is judged by the cases it names, and by no others.** If one of them accepts the planted kernel, the defect is not caught, whatever else rejects it. The runner then puts the planted kernel to the whole kit, only to say what does reject it. One rule for the first kernel stays: a scenario that covers the defect's modelled case has to reject it. If the defect names none of these scenarios, the runner asks for all of them.
3. **Each of these cases gets the same question three times:** about the planted kernel, about the unchanged one, and about the planted one again. It has to reject, accept and reject. If its judge doesn't finish, skips a case it was asked for, rejects the unchanged kernel or doesn't reject the second time, nothing was shown, and the defect counts as unfinished.
4. **A run of some cases is never a pass.** The judges of the scenarios, the host checks, the project status and the project run can run single cases, because they have most of them. The report of such a run names its cases and never says that all matched, and the run never ends with exit 0. Only the two runners of planted defects ask for one. The other judges still run whole, and only the named case counts.
5. **Each job still puts the unchanged kernel to the whole kit first.** If a judge rejects it or doesn't finish, the job judges no planted defect.
6. **The record of a run lists the cases that were asked for and rejected the defect.** It no longer lists what else rejected it.

## What this gives up

- **A run doesn't say what else would notice a defect.** No check here reads that: the counts of evidence and the combined trace look for named cases. To learn it for one defect, leave out its name and judge it alone, as the [contract](../conformance/README.md) describes.
- **A name that has become wrong costs a run.** The defect is then reported as missed, although another case may reject it. That is intended: the named case is the one that the defect tests.

## Alternatives considered

- **Use single cases only for the second pass.** The record would stay as it was. But a run would still take about 18 of the 28 hours, because most of the time goes into the first pass.
- **Ask about the unchanged kernel only once, for all named cases together.** That is another question than the planted kernel gets. A judge that rejects whatever it is asked for alone would then make every defect look caught.
- **Plant a sample in each run.** Then no run could say any more that the kit rejects every listed defect. That is claim C20 in [CLAIMS.md](../spec/CLAIMS.md).
- **Use more machines.** That shortens the wait and not the work.

## Consequences

1. In [a hosted trial](https://github.com/sloik/dodona/actions/runs/52133281592) a run over all planted defects took 4 hours of machine time instead of 28, and its longest job 21 minutes instead of 134.
2. Each of the 462 defects got a case that had rejected it twice in the last complete run. In the trial all 1,377 were caught, each by every case it names.
3. Whoever adds a planted defect has to name its case. The contract says how to find it.
4. Both runners and the four judges have tests for these rules. Mistakes planted in each of these programs were seen to make them fail.

## What would show this wrong

- A case gives another answer alone than in a whole run of its judge.
- A planted defect counts as caught, and a case that it names accepts it.
- Somebody, or a check, takes a run of some cases for a pass.
- A check or a reader needs to know what else rejected a defect, and the record can't say.
- A run over all planted defects still takes more than half of the time it took before.

## Acceptance

Accepted as written at `69148925cba30eaed5de3bcbdba9b0f928fa5e20` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/531-named` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "If one of them accepts the planted kernel, the defect is still caught if something else rejects it." The key was sealed on #165 before the reviewer started (comment 8127095623, SHA-256 `f1fb7638df6ccd94f90103b3ffbefa7f704f7a21031b4e25cf91fdf126035daa`) and revealed with the full review after it.
