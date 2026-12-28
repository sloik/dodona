---
id: "0097"
title: A policy asks for a level by gate, and a report shows where each level comes from
status: proposed
date: 2026-12-28
governs:
  - MODEL.md
  - conformance/README.md
  - conformance/kernel/
  - conformance/project/
  - docs/configuration.md
  - intents/README.md
  - protocol/policy.schema.json
  - protocol/project-status.schema.json
  - protocol/status.schema.json
  - tools/policy_input.py
  - tools/status.py
  - tools/use.py
supersedes: []
amends:
  - "0050"
---

# 0097. A policy asks for a level by gate, and a report shows where each level comes from

It amends [decision 0050](0050-which-text-governs-where-the-normative-texts-disagree.md), row 2: that row left open which of several results a minimum is compared with.

## Context

A policy can hold two minimums for the strength of evidence, and no kernel applies either. A project that sets one is told so and stays `unknown`.

- **`minimum.shown`** gives the least level that a criterion needs, by its gate. [Decision 0019](0019-assurance-is-stated-per-link.md) and MODEL.md already say what it means: a hard criterion below it keeps the intent `open`, and the score counts the criteria that reach it.
- **`minimum.strength_rank`** gives the least rank of each single result. No decision asks for it. It would need its own answers for a criterion on something that varies, for the check of a planted defect, and for whether `run` repeats a pass that is too weak. The minimum for isolation has those three answers ([decision 0094](0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md)), and it needs them, because running a check again can raise its isolation. A rank belongs to the way a provider checks, and another run doesn't raise it. And a result's level is made from its rank, so the first minimum already says what the second one is for.

MODEL.md and the policy's schema say that a minimum is compared with the weakest of several results. The level of a criterion takes the strongest among the results that count, because each of them is a complete pass for the same key.

A report shows the level of each criterion, but not where it comes from. For each result a provider states a **class** in its own words, such as `test`, and a **rank**: `exhaustive`, `bounded`, `sampled` or `documented`. Both are in the evidence and stop there. If a policy held a criterion back for its level, nobody could see which check is the weak one.

## Decision

**1. A criterion counts as met only at the level that the policy asks of its gate.** `minimum.shown.hard`, `.soft` and `.deferred` are compared with the level that the report shows for the criterion, after everything that lowers it. The gate is the one in force, so an accepted exception changes the minimum too. A gate that nobody can read is hard here as well. A gate without a minimum asks for nothing, and so does the minimum `none`.

**2. What follows from it is what MODEL.md says.** No criterion below its minimum is counted in the score. A hard one also keeps the intent `open`. A deferred one is still closed by its observation alone, so its minimum never keeps an intent from being `fulfilled`.

**3. Nothing else changes.** The check behind such a criterion stays `passed`. Its result still counts as a sample and as the showing of a planted defect, and `run` doesn't repeat it. A failure or a conflict counts as before.

**4. `minimum.strength_rank` goes away.** What reads the policy for a kernel (`tools/policy_input.py`) refuses one that has it, and the message names `minimum.shown`. A kernel never sees the field.

**5. The report shows `strength` for each check for which results count:** each class and rank among them once, the strongest first, and those of one rank in the order of their class. Two results for one key can differ here. A provider may state less than its manifest allows, and the key holds the provider's files, not what the manifest says. The draft `status.schema.json`, which no kernel writes yet, has a field of that name for one class with the weakest rank. It gets the same form.

**6. The report says what keeps a criterion below its minimum.** `below_minimum` names each criterion that would be met if the policy asked for no level. For each it gives the level, the level asked for, and everything that alone would keep it there:

   - the checks that reach less for this criterion;
   - an accepted exception, which allows `asserted` at most;
   - a match below the policy's floor, which allows no more either;
   - an observation, which gives `asserted`;
   - a check on something that varies, which allows `sampled` at most;
   - that no check looked at code ([decision 0099](0099-a-check-says-whether-it-judged-a-specification-or-code.md)), which gives `none`.

A criterion that isn't met for another reason is not named there. The report says already what it lacks.

**7. `tools/use.py` prints that,** and it names a minimum that nothing can reach today: one above `asserted` for deferred criteria.

**8. Three sentences of MODEL.md about ranks go:** that policy sets minimums by rank, that a result claiming more than the manifest is lowered to it, and that a status reports the weakest rank. No kernel, case or rule of the contract ever did any of them. A result that claims more is refused (`strength-above-ceiling`), and that stays. The third sentence also stands in two schemas, where rules 4 and 5 remove it.

## What a minimum can't be reached by

The configuration page says this next to the field:

- **A criterion on something that varies** shows `sampled` at most.
- **A deferred criterion** shows `none` until an observation closes it, and `asserted` after that, whatever checks stand behind it. MODEL.md names the level `observed` for what is seen in use, but a project's report has no level for that link yet. So a higher minimum for deferred criteria only keeps them out of the score.
- **A criterion with an accepted exception,** or with a match below the policy's floor, shows `asserted` at most.
- **A criterion that no check of code stands behind** shows `none` until its owner has confirmed that it isn't about code. After that it shows what its checks reach.

## What can change for a project

- **A policy that sets `minimum.shown`** kept its project `unknown`. Now the project can pass. Or an intent is `open`, and the report says which criterion shows too little and why.
- **A policy that sets `minimum.strength_rank`** kept its project `unknown` too. Now it is refused, with the word to use instead.
- **For every other project no status changes.** No key changes either, and no result goes stale.

dodona's own policy sets neither.

## What this gives up

**An exception under a high minimum.** An accepted exception lowers its criterion to `asserted`. If the policy asks for more of hard criteria, an exception on one that stays hard keeps the intent `open` until the changed criterion stands in the intent itself and is confirmed there. A match below the policy's floor does the same until a better one is on record.

## What this doesn't decide

- **Whether a test that stands beside a model has anything to do with it.** Decision 0099 lets the kind of a check say what it looked at. A check that ties the two together is a piece of its own.
- **The other two evidence links,** what runs and the world. A project's report has no level for them today.
- **What a provider could reach.** The report doesn't say before the first run that a provider's manifest allows less than the policy asks for.

## Alternatives considered

- **Keep both minimums.** Then two fields hold back the same criterion for the same reason, and the second one needs the three answers named above.
- **Keep only the minimum for each result.** It can't tell a hard criterion from a soft one. One test behind a soft criterion would ask the project to give up its minimum everywhere.
- **Compare the weakest result.** The ledger only grows, so one old pass would hold a criterion back until a file changes, and the report would show another level than the one that was compared.
- **A minimum only lowers the score.** Then a hard criterion below it would be delivered, and MODEL.md says that it isn't.
- **Name every criterion below its minimum,** also one whose check never ran. Then each unfinished project would get a second list of what its first one says.

## Cases and planted defects

- **Cases for the level:** a hard, a soft and a deferred criterion, each one level below its minimum and each exactly at it; one with a minimum only for other gates; one whose gate nobody can read; one whose gate an accepted exception has changed; one that only an exception or a match below the floor brings under its minimum; a deferred one that an observation closes below its minimum; a child whose hard criterion holds its parent `open`; one with no look at code, before and after its owner's declaration counts.
- **Cases for the reasons:** one held back by each of the six of rule 6, one by two of them at once, and one that isn't met anyway.
- **Cases for the strength:** two results for one key with different strengths; two classes of one rank; a result that doesn't count; a failure beside a pass.
- **Cases for the policy:** one with `minimum.strength_rank`; one with an empty `minimum.shown`; a gate or a level that no rule knows, which each kernel refuses.
- **In a project:** one that is held back only by a level, with the same policy on its reference line; `run` finds nothing to run for it.
- **Planted defects in both kernels:** a criterion below its minimum is counted in the score, or a hard one doesn't hold the intent back; a deferred one below its minimum stays open although its observation meets the schedule; the minimum of another gate is read, or that of the gate from before an accepted exception; the level is compared before something lowers it; `run` repeats the check behind such a criterion; the weakest strength stands first, one of two is left out, or that of a result that doesn't count is shown; a reason of rule 6 is left out, or named where it isn't one; a criterion that isn't met anyway is named; an unknown gate or level is taken for no minimum.
- **A mistake planted in the reader of the policy,** which its own tests notice: a policy with `minimum.strength_rank` is accepted.

Claim C37 binds some of these files, so it needs a recorded run.

## What would show this wrong

- A project needs a strong result for one check whatever criterion it stands behind, and can't say so.
- A criterion is held back by its level, and somebody who has only the report can't tell what to improve.
