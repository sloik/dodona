# Replays of dodona's own models

dodona has a model of a goal, [IntentGates.tla](../spec/intent/IntentGates.tla), and one of a goal with a child, [IntentTree.tla](../spec/tree/IntentTree.tla). TLC has shown that both keep their rules. The replays here show that the code that judges a project does what they say. That code is `kernel2/status.js` with the nine files that it loads, unchanged.

Each replay goes many ways through a model. It does every step of a way to a small project and its ledger, and after each one it compares the report with what the model says there. [Check code against its model](../docs/replaying-a-model.md) explains the method, and [decision 0108](../decisions/0108-the-code-that-judges-a-project-is-replayed-against-our-own-models.md) says what these replays show and what they don't.

## What lies where

| Files | What they are |
|---|---|
| [goal-steps/GoalSteps.tla](goal-steps/GoalSteps.tla), [tree-steps/TreeSteps.tla](tree-steps/TreeSteps.tla) | A module on top of each model. It gives every kind of step a name and says what the report has to show |
| `goal-steps/*.cfg`, `tree-steps/*.cfg` and `expected.json` beside them | One configuration for each list of steps, and the slips: small mistakes in the modules that TLC has to find |
| `goal/*.steps.json`, `tree/*.steps.json` | The lists. A program makes them from a recorded run of TLC, and nobody edits them |
| `goal/*.replay.json`, `tree/*.replay.json` | One check each: which list, how far to go, and what isn't compared or replayed, with the reason |
| [goal/goal.mapping.js](goal/goal.mapping.js), [tree/tree.mapping.js](tree/tree.mapping.js) | How each step is done to a project, and where the report says what the model says |
| `goal/*.replay.defects.json`, `tree/*.replay.defects.json` | The mistakes that are planted in the code, one at a time |
| [planted.json](planted.json) | After which step each of these mistakes shows first, and which parts of the report are wrong there |

In what a goal's report has to say, `deferred_open` counts every deferred gate. That is right because a replay reads the report before anything is delivered. The mapping asks separately what it would be after a delivery.

A list is small on purpose. Each one is about one question, so a mistake shows near the start of a way and in the place that says the most.

## When a replay fails

The run prints the first difference: the way to it, the variables that differ, and both values. Either the code or the model is wrong. The table and the lists are not the place to mend it.

If the code has gained a file or lost one, or a planted mistake no longer finds its text, the check says that instead.

## When a model, a module or a configuration changes

The check then has no verdict, and says `steps-of-another-model`. The lists have to be made again. That takes one job for the model checker, sent through an executor of your own ([how](../spec/README.md#running-a-model)), and one command more:

```text
python3 tools/check_models.py --site SITE --batch --only goal-steps --only tree-steps --save OUT
python3 tools/replay_lists.py --record OUT --run NUMBER --note "Which job it was, and why."
```

The second one keeps what TLC wrote as a run under `spec/runs`, in the place of the one before, and makes every list from it. It writes nothing unless each case ended as it has to. If only the program that makes the lists has changed, `python3 tools/replay_lists.py --write` is enough.

Without a word behind it, `python3 tools/replay_lists.py` says whether every list is still what the recorded run gives. `tools/check_repo.py` asks the same.

## When a model gets a new planted defect

It needs a row in `planted.json`, under the same name. The row says one of two things:

- **The code can make this mistake.** Plant it in the replay whose list is about it, and name that replay, the kind of step after which the mistake shows first, and the parts of the report that are wrong there. If two defects of a model come to the same mistake in the code, `same_mistake_as` names the other one.
- **The code can't make it.** Then `not_planted` says why.

Write down where the mistake has to show before you run it. Then this command runs that one mistake and compares the place. Without `--only` it runs every replay with all its mistakes, which takes some minutes:

```text
python3 tools/run_replays.py --only NAME
```

If the mistake shows somewhere else, find out why before you correct the row.

## What the replays count for

They are the checks behind criterion 4 of [goal 0006](../intents/0006-intent-to-delivery-is-traceable.md). [A job at this repository's site](../.github/site/README.md) counts them on each pull request and puts their questions to the first kernel too. The combined trace of `main` runs them once more. A planted mistake counts there only if it shows first where its row says.

A new replay counts once the criterion names it, with a `*` behind its path for the mistakes that are planted beside it. That changes the goal, so the goal has to be confirmed again.

## How far a replay goes

`length` is as large as 10,000 ways allow. That is the most that the provider goes in one check. Some lists are replayed whole that way. Of the others a part of the steps lies further away than any way reaches ([issue 566](https://github.com/sloik/dodona/issues/566)). Each result says how many steps the list has and how many were taken.

## The first kernel

The provider loads programs for Node only, and the first kernel is written in Rust. But a mapping only asks questions: after each step what the report is, and once the owner has agreed to the goal, also what it would be after a delivery. Both kernels take these questions in the same form. So this command writes all of them down, puts each different one to another kernel, and compares the whole report:

```text
python3 tools/replay_questions.py -- KERNEL
```
