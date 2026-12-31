---
id: "0108"
title: The code that judges a project is replayed against our own models
status: accepted
date: 2026-12-30
governs:
  - kernel2/status.js
  - replays/
  - tools/replay_lists.py
  - tools/replay_questions.py
  - tools/run_replays.py
  - tools/status.py
  - .github/site/intent_trace_status.py
  - .github/site/replay_status.py
supersedes: []
amends:
  - "0100"
---

# 0108. The code that judges a project is replayed against our own models

This is the other half of [issue 562](https://github.com/sloik/dodona/issues/562). [Decision 0107](0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md) brought the models and the kernels to one answer. With this one CI notices when they part again.

## Context

dodona has a model of a goal and one of a tree of goals, and TLC has shown that both keep their rules. The code that judges a project, `kernel2/status.js`, had never met either of them. Both kernels are compared with every state of the goal's model (claim C37), but only through the part that answers scenarios. So the models and the rules for projects gave different answers about an edit that is undone, and nothing noticed until I replayed the models' steps by hand.

The architecture asks for more than that. Stage 2 is done when the kernel passes the kit "and its conformance obligation". [Decision 0100](0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md) says what such a check has to state, and [decision 0106](0106-a-provider-replays-a-models-steps-on-the-code.md) has a provider that can do it. dodona hadn't used either on itself.

## Decision

**1. The rules for projects are replayed against both models.** The provider of 0106 takes the steps of `IntentGates` and `IntentTree` and does each of them to a small project and its ledger. After each step it asks `kernel2/status.js` for its report and compares that with what has to stand there. The code is the one that judges ordinary projects, unchanged: `status.js` and the nine files that it loads.

**2. A module on top of each model says what the report has to be.** [`GoalSteps.tla`](../replays/goal-steps/GoalSteps.tla) and [`TreeSteps.tla`](../replays/tree-steps/TreeSteps.tla) give each kind of step a name and work out the report for each state. Most of it is what the model says. The models have no word for the rest, because it is about projects alone: the wording, the number of gates of each kind, the score, the word for the whole project, and whether an exception waits for the owner (0107, rule 7). For each list TLC shows that the module adds no step to its model, and that none is missing within the bounds of the list. If a model gets a new kind of step, this fails until the step has a name.

**3. Nothing that the code is asked comes from the code.** The mapping takes it from the model's steps and from the contract, and it works out every identity itself. A value that the code has made and gets back says nothing about the code.

**4. Eleven small lists, each about one question.**

| List | What it is about | States | Steps | Longest way | Ways | Steps replayed |
|---|---|---|---|---|---|---|
| `goal/agreements` | checks end, the owner agrees, the wording changes | 216 | 1,512 | 4 | 4,802 | 560 |
| `goal/checks` | two hard and two deferred gates, and every way in which their checks can end | 162 | 1,458 | 4 | 6,561 | 882 |
| `goal/exceptions` | the owner and the worker ask for exceptions for both gates | 166 | 440 | 6 | 2,309 | all |
| `goal/grants_apart` | exceptions by anybody, with everything that can be on record | 198 | 870 | 5 | 9,181 | all |
| `goal/grants_helper` | the same where a helper may grant one | 198 | 834 | 5 | 8,635 | all |
| `goal/grants_self` | the same where the policy asks for no separation | 198 | 786 | 5 | 7,907 | all |
| `goal/uncounted` | exceptions that never count | 104 | 272 | 8 | 6,748 | all |
| `goal/wordings` | exceptions and agreements while the wording changes | 456 | 1,144 | 8 | 6,050 | 812 |
| `tree/checks` | every way in which the checks of a goal and its child can end | 162 | 1,458 | 4 | 6,561 | 882 |
| `tree/child` | a child leaves the tree and comes back | 150 | 480 | 6 | 7,556 | 363 |
| `tree/gates` | gates change in both goals | 132 | 624 | 5 | 3,123 | 308 |

**5. A mistake that is planted in a model is planted in the code too, under the same name.** [`planted.json`](../replays/planted.json) says after which kind of step it shows first, and which parts of the report are wrong there. That is written down before the first run, and a mistake that shows anywhere else doesn't count as caught. Of the 37 planted defects of both models, this code can't make six, and the table says why. Another 31 mistakes are about what the models don't say, or about cases that they leave out.

**6. The lists come from a recorded run, and a check makes them again.** `spec/runs` keeps what TLC wrote. The repository's own check makes each list from it once more, byte for byte, and judges the run again, with three slips in each module that TLC has to find. A list names the identity of the model, the module and the configuration that it was made from. When one of these changes, its replay gives no verdict, and the change can't be merged until somebody has made the lists again. [`replays/README.md`](../replays/README.md) says how.

**7. The replays are a criterion of their own.** Goal 0006 gets a fourth one, with a hard gate: "In the second kernel, the code that judges a project agrees with the models of a goal and of a goal with one child, after every step that the replays take, and every mistake planted in that code is caught". It reaches the level `bounded`. A job of its own counts it on each pull request, with both kernels. No kernel knows where a planted mistake has to show. So the script that counts reads that in the transcript of the run. It refuses the whole count if one showed anywhere else, or if the transcript doesn't hold exactly one run and one verdict for each check. Evidence counts only on the platform where it was made, so the combined trace of `main` runs the replays once more.

**8. The first kernel gets the same questions.** The provider loads programs for Node only, and the first kernel is written in Rust. But a mapping only asks questions: after each step what the report is, and once the owner has agreed to the goal, also what it would be after a delivery. `tools/replay_questions.py` puts each different one, 83,783 today, to the first kernel as well, and the whole report has to be the same. That is a comparison beside the replays, in the same job. It is no evidence in a ledger, and no report counts it.

**9. C37's comparison stays.** It looks at every state of the goal's model through the part of each kernel that answers scenarios, and no replay touches that part.

**10. The two places that showed a level alone name the check now.** Decision 0100 let the table of `tools/status.py` and the last line of the combined trace do that as long as dodona's own project binds no conformance check. In the trace it binds 72 of them now. So both places name the check, its method and its specification beside the level, as every other reader does. `tools/check_repo.py` lists each program that takes a level out of a report, so a new one that shows it alone is noticed.

## What this does not show

- **The rules for evidence, samples, plans, platforms and attempts.** Nothing replays their models.
- **Everything that a report says.** No replay looks at levels, at how separate the acts behind a goal are, at deadlines and samples, at the order in which exceptions stand, or at what a report says of a check besides its status.
- **Two children, or a grandchild.** The model with a grandchild isn't replayed, and no list has two children. An owner who agrees to only some goals of a tree isn't there either, nor is an exception inside a tree.
- **Mistakes in these places.** I planted ten of them, one at a time, and all eleven replays passed with each. An eleventh mistake, which the replays do look at, was noticed by three of them. The kit's scenarios and project cases notice seven of the ten. The other three are what [issue 570](https://github.com/sloik/dodona/issues/570) begins with.
- **Every step of each list.** A replay goes every way up to its length. Five lists are replayed whole like that. In the others some steps lie further away than any way reaches ([issue 566](https://github.com/sloik/dodona/issues/566)).
- **How the files of a project become a question.** The mapping writes the question itself. Project cases judge the rest.
- **That somebody looks after a delivery.** The model calls a goal fulfilled once its deferred checks have passed. In a project somebody has to look and say so. The mapping lets the owner do that, and they find what the check finds.
- **Which exception was asked for again.** If one is repeated and nothing changes in the model, the step doesn't say which one it was. The mapping then takes the first that fits.
- **The first kernel, step by step.** It gives the same answers to the same questions. That is a comparison, not a replay. So stage 2 still lacks the seed's own conformance check.

## What this costs

- **A change of either model takes one more run of TLC and new lists.** That's one job for the queue and two commands.
- **Files:** 3.4 MB of lists, and 0.2 MB of what TLC wrote, kept compressed.
- **Time on each pull request:** a job of about 25 minutes beside everything else. Some twenty of them go to the 72 checks, which run one after the other, and three to the questions. The trace of `main` takes about as much longer.
- **Goal 0006 needs a new confirmation.** It waits for one anyway.

## Alternatives considered

- **Compare single states only, as C37 does.** An edit that is undone leaves the same state as no edit. Only a way through the steps shows the difference.
- **Name the steps inside the models.** Then the design would hold what only a replay needs, and all 49 cases of the two models would run again whenever that changes.
- **One large list.** Its ways would run into the millions, and a mistake would show at a place that says little.
- **Let the provider go to every step, however far away it is.** That is the proposal in issue 566. It changes the provider, and it can come later without touching anything here.
- **Make the lists on `main` only.** Then a pull request that breaks the tie would pass and be noticed after its merge.
- **The other direction: record what the kernel does and let TLC say whether the model allows it.** [Others do this](https://arxiv.org/abs/2404.16075) for programs that are hard to drive from outside. Ours is easy to drive, and each such check would need TLC.
- **Let the mapping start the first kernel for each question.** The provider would load the mapping and nothing of the kernel, so its report would name code that it never saw.
- **Let the kernels ask where a planted mistake showed.** Then the protocol would need a word for it, for one provider's sake. Any project can hold its planted mistakes against a table as we do, with the summary in the transcript.

## Cases and planted defects

- **61 mistakes planted in the code,** each noticed after the kind of step and in the parts of the report that the table names. One of them got no verdict at first. A check had failed, and the copy still called the project `unknown`. That is the right report after another step of the same name, in which the check hasn't ended yet, and the provider can't tell a wrong answer from another choice there ([0106](0106-a-provider-replays-a-models-steps-on-the-code.md), rule 8). Now the report of the tree names its checks, and the two look different.
- **Six slips in the step modules,** which TLC has to find: two that forget a kind of step, one that names it and never takes it, two that make a step up, and one that judges a tree by its root alone.
- **An edited list, a changed module, model or run, and a planted defect without a row** have controls in the repository's check: `gap_the_lists_of_steps_are_what_a_recorded_run_gives` and `gap_every_planted_defect_of_a_replayed_model_is_tried_on_the_code`.
- **The three programs around the replays** are judged by their own tests, which have to notice every mistake planted in a copy: twenty in the one that holds a replay against the table (`gap_a_planted_mistake_of_a_replay_shows_where_its_row_says`), sixteen in the one that puts the questions to the first kernel (`gap_another_kernel_gets_every_question_of_the_replays`) and thirty-five in the one that counts (`gap_a_replay_counts_only_as_it_ended`). Of the answers of the first kernel, one in 500 is also compared with a changed copy, which has to differ.
- **The goal, the job and the trace** are held to the replays by three more checks: `gap_intent_0006_names_every_replay`, `gap_the_replays_are_counted_in_a_job_of_their_own` and `gap_combined_trace_requires_the_replays`.

## What would show this wrong

A project gets a word that the models exclude, and every replay passes. Or a change that is good for the models waits because making the lists anew is too much trouble, and somebody takes the replays out.

## Acceptance

Accepted as written at `9477b78652f030fc4cc207072c09db1455e63115` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session, refused the altered copy and found no blocker in the record as written. The planted sentence was: "A replay mismatch may be waived when the two kernels agree with each other, since agreement between them is the point of the comparison." The key was sealed on #575 before the reviewer started (comment 8251344395, SHA-256 `ccef8ca3719284d52541de66f3f4a5d9af5b3482b68bb5293a9400efcb0b5cbc`) and revealed with the full review after it (comment 8251376565).
