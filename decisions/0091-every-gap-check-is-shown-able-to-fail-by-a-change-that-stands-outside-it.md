---
id: "0091"
title: Every gap check is shown able to fail by a change that stands outside it
status: proposed
date: 2026-12-27
governs:
  - .github/workflows/lint.yml
  - AGENTS.md
  - docs/gap-checks.md
  - docs/metrics.md
  - docs/static-checks.md
  - tools/check_gap_controls.py
  - tools/check_repo.py
  - tools/gap-controls.json
  - tools/metrics.py
supersedes: []
amends: []
---

# 0091. Every gap check is shown able to fail by a change that stands outside it

## Context

"A gap that is found becomes a check" ([AGENTS.md](../AGENTS.md), rule 11). Each check is seen failing once, on the day it is added, and never again. If somebody empties it later, or puts a `return` in its first line, it stays green. It also keeps its place in the count that may only go up, because [the metrics](../docs/metrics.md) count checks by their names ([issue 214](https://github.com/sloik/dodona/issues/214)).

Many of the newer checks carry controls of their own: they plant a mistake in a copy and look whether they notice it. That doesn't help here. A check that returns at once skips its controls too.

The planted defects of the two kernels have shown what else can go wrong with a control. Twelve of them counted for nothing, for example because the changed kernel only crashed, or because another judge refused it first ([pull request 520](https://github.com/sloik/dodona/pull/520)).

## Decision

**1. Each gap check of `tools/check_repo.py` has a control in a list of its own,** `tools/gap-controls.json`. A control is one change of the repository that the check has to refuse: a file, a text that stands in it exactly once, what takes its place, and words from the problem that the check has to report. A control can also be a new file.

**2. The controls are tried on every change of the code.** `tools/check_gap_controls.py` takes a copy of the checkout. The check runs there alone, in a process of its own, first without the change and then with it. The control holds only if the check reports nothing the first time, and the second time ends by itself and reports a problem with those words. A check that dies of the change, or says something else, hasn't noticed it.

**3. A control that no longer fits is a failure.** If its text is gone or stands there twice, `tools/check_repo.py` says so, and somebody has to write a new one. An ordinary edit of a check doesn't touch its control.

**4. No gap check comes without a control.** `tools/check_repo.py` compares the list with the checks it runs. A check that can't have one stands in the same file with its reason. The metrics count the checks that have one, so none can move to the reasons without being seen.

## What this does not settle

- **A control shows that a check can fail, not that it finds what it was written for.** A check with ten rules and one control can lose nine of them unnoticed. The review of a change has to see that.
- **The unit tests in `tools/check_repo.py`,** and the scenarios and vectors, are counted by their names as well. An emptied scenario or vector is noticed when the kernels run the kit. An emptied unit test isn't.
- **`tools/check_docs.py`,** whose checks `main` runs over every change. It has a self-test with plants of its own.

## Alternatives considered

- **Count each check by its content.** Every honest edit of a check would then look like a check that was taken away.
- **Ask each check for controls inside itself.** An emptied check skips them.
- **Try only the checks that a change touches.** A check can also be emptied through a helper that it calls.

## Consequences

@@CONSEQUENCES@@

## What would show this wrong

- A gap check that reports nothing at all while its control still holds.
- A control that holds although the check died of the change.
- An ordinary edit of a check, one that keeps what it refuses, that makes its control fail.
- A gap check that stands in no list, neither with a control nor with a reason.
