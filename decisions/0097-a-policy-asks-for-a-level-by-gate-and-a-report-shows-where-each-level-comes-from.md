---
id: "0097"
title: A policy asks for a level by gate, and a report shows where each level comes from
status: accepted
date: 2026-12-28
governs:
  - ARCHITECTURE.md
  - MODEL.md
  - conformance/README.md
  - conformance/kernel/
  - conformance/project/
  - docs/configuration.md
  - intents/README.md
  - protocol/common.schema.json
  - protocol/policy.schema.json
  - protocol/project-status.schema.json
  - protocol/status.schema.json
  - spec/CLAIMS.md
  - tools/policy_input.py
  - tools/status.py
  - tools/use.py
supersedes: []
amends:
  - "0012"
  - "0014"
  - "0050"
---

# 0097. A policy asks for a level by gate, and a report shows where each level comes from

It amends three decisions:

- [0050](0050-which-text-governs-where-the-normative-texts-disagree.md), row 2, left open which of several results a minimum is compared with.
- [0012](0012-spec-to-code-conformance-is-an-explicit-seam.md) says that a policy compares ranks. From now on it compares levels.
- [0014](0014-policy-is-separate-from-configuration.md) lets a policy name "the minimum evidence class". From now on it names a least level for each gate instead.

## Context

A policy can hold two minimums for the strength of evidence, and no kernel applies either. A project that sets one is told so and stays `unknown`.

- **`minimum.shown`** gives the least level that a criterion needs, by its gate. [Decision 0019](0019-assurance-is-stated-per-link.md) and MODEL.md already say what it means: a hard criterion below it keeps the intent `open`, and the score counts the criteria that reach it.
- **`minimum.strength_rank`** gives the least rank of each single result. Decisions 0012 and 0014 ask for something like it, and no decision says how it works. It would need its own answers for a criterion on something that varies, for the check of a planted defect, and for whether `run` repeats a pass that is too weak. The minimum for isolation has those three answers ([decision 0094](0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md)), and it needs them, because running a check again can raise its isolation. A rank belongs to the way a provider checks, and another run doesn't raise it. And a result's level is made from its rank, so the first minimum already says what the second one is for.

MODEL.md and the policy's schema say that a minimum is compared with the weakest of several results. The level of a criterion takes the strongest among the results that count, because each of them is a complete pass for the same key.

A report shows the level of each criterion, but not where it comes from. For each result a provider states a **class** in its own words, such as `test`, and a **rank**: `exhaustive`, `bounded`, `sampled` or `documented`. Both are in the evidence and stop there, although [ARCHITECTURE.md](../ARCHITECTURE.md) says that the class is always shown. If a policy held a criterion back for its level, nobody could see which check is the weak one.

## Decision

**1. A criterion counts as met only at the level that the policy asks of its gate.** What it needed until now comes first: it has a check, and each of its checks counts as passed for it. A deferred one needs an observation that closes it instead, whatever its checks say. Then `minimum.shown.hard`, `.soft` or `.deferred` is compared with the level that the report shows for it, after everything that lowers that level. The gate is the one in force, so an accepted exception changes the minimum too. A gate that nobody can read is hard here as well. A gate without a minimum asks for nothing, and so does the minimum `none`.

**2. What follows from it is what MODEL.md says.** No criterion below its minimum is counted in the score. A hard one also keeps the intent `open`. Whether a deferred one is still open depends on its observation alone. So its minimum keeps no intent from being `fulfilled`, and the report doesn't count it among the open ones.

**3. Nothing else changes.** The check behind such a criterion stays `passed`, and `run` doesn't repeat it. A sample's result still fills its slot, and the pass of a planted defect still shows that a check can fail. A failure or a conflict counts as before.

**4. `minimum.strength_rank` goes away.** What reads the policy for a kernel (`tools/policy_input.py`) refuses one that has it, and the message names `minimum.shown`. If something else is wrong with that policy too, the message says that first. A kernel never sees the field. If the policy of the reference line still has it, and nothing else is wrong there, `tools/use.py` reports without a comparison and says why. So the project stays `unknown` until that line has the new policy, but whoever removes the field gets a report meanwhile. An empty `[minimum]` that is left over asks for nothing, and so does an empty `[minimum.shown]`.

**5. The report shows `strength` for each check that has passed:** the class and the rank of every pass that its level can come from, each pair once, the strongest rank first, and those of one rank in the order of their class.

   - **Which passes those are** is settled already: they are the ones that `reach` is taken from. Once some of them reach the policy's minimum for isolation, only they count. A stronger pass that isn't isolated enough would explain a level that the check doesn't have.
   - **Two passes for one key can differ.** A provider may state less than its manifest allows, and the key holds the provider's files, not what the manifest says.
   - **A pass that states no strength adds nothing,** and neither does one with a rank that nobody knows. So the list can be empty, and it stands there all the same. The pass and its level count as before.
   - **The level decides, not the rank.** An evidence entry holds both. The levels of a report come from the first and `strength` from the second, and no kernel compares the two.
   - **A failed check has none.** The class of a failure lends no level, so it explains nothing here.
   - **The draft `status.schema.json`,** which no kernel writes yet, has a field of that name for one class with the weakest rank. It asks for one even of a build, which has none (decision 0050, row 3). It gets the same list.

**6. The report says what keeps a criterion below its minimum.** An intent has `below_minimum` where it has something to say, and it names each criterion that lacks nothing but the level. For each it gives the `level`, the level `asked` for, and what lies behind it. At least one of these two holds something:

- **`checks`** gives each check that reaches less for this criterion than the policy asks, with the level it reaches. For one on something that varies that is the level of its sample, never that of an ordinary result. For a deferred criterion it is empty, because the level of one never comes from a check.
- **`capped_by`** lists what allows the criterion no more than a level below the one asked, whatever its checks reach, in this order:

| Word | What it says | Allows at most |
|---|---|---|
| `exception` | An accepted exception has changed the criterion | `asserted` |
| `match-check` | A match of one of its checks is below the policy's floor | `asserted` |
| `observation` | An observation has closed it | `asserted` |
| `varying` | One of its checks is on something that varies. That check stands in `checks` too | `sampled` |
| `no-code-checked` | No check looked at code, and no declaration of its owner counts ([decision 0099](0099-a-check-says-whether-it-judged-a-specification-or-code.md)) | `none` |

Each cause is named by itself, also where another one would be enough. So whoever mends one of them sees what is left. A deferred criterion can have the first three, never the last two. A criterion that lacks something else is not named: the report says already what that is.

**7. `tools/use.py` prints that,** and it names a minimum that nothing can reach today: one above `asserted` for deferred criteria.

**8. The texts follow.** Three sentences of MODEL.md about ranks go: that policy sets minimums by rank, that a result claiming more than the manifest is lowered to it, and that a status reports the weakest rank. No kernel, case or rule of the contract ever did any of them. A result that claims more is refused (`strength-above-ceiling`), and that stays. The third sentence also stands in two schemas, where rules 4 and 5 remove it. Where MODEL.md and ARCHITECTURE.md say what `passed` needs, "evidence class" and "strength" become "level".

## What a minimum can't be reached by

The configuration page says this next to the field:

- **A criterion on something that varies** shows `sampled` at most.
- **A deferred criterion** shows `none` until an observation closes it, and `asserted` after that, whatever checks stand behind it. MODEL.md names the level `observed` for what is seen in use, but a project's report has no level for that link yet. So a higher minimum for deferred criteria only keeps them out of the score.
- **A criterion with an accepted exception,** or with a match below the policy's floor, shows `asserted` at most.
- **A criterion that no check of code stands behind** shows `none` until its owner has confirmed that it isn't about code. After that it shows what its checks reach.

## What can change for a project

- **A policy that sets `minimum.shown`** kept its project `unknown`. Now the project can pass. Or an intent is `open`, and the report says which criterion shows too little and why.
- **A policy that sets `minimum.strength_rank`** kept its project `unknown` too. Now it is refused, with the word to use instead.
- **A policy that takes the minimum away or lowers it** isn't the one on the reference line any more. The report says so as for any other change of policy, and without an approval the project stays `unknown`.
- **For every other project no status changes.** No key changes either, and no result goes stale.

dodona's own policy sets neither.

## What this gives up

**An exception under a high minimum.** An accepted exception lowers its criterion to `asserted`. If the policy asks for more of hard criteria, an exception on one that stays hard keeps the intent `open` until the changed criterion stands in the intent itself and is confirmed there. A match below the policy's floor does the same until a better one is on record.

## What this doesn't decide

- **Whether a test that stands beside a model has anything to do with it.** Decision 0099 lets the kind of a check say what it looked at. A check that ties the two together is a piece of its own.
- **The other two evidence links,** what runs and the world. A project's report has no level for them today.
- **What a provider could reach.** The report doesn't say before the first run that a provider's manifest allows less than the policy asks for.
- **Whether a stated level is right.** A host makes it from the rank that the provider gave. An entry that states another one is taken at its word, as before.

## Alternatives considered

- **Keep both minimums.** Then two fields hold back the same criterion for the same reason, and the second one needs the three answers named above.
- **Keep only the minimum for each result.** It can't tell a hard criterion from a soft one. One test behind a soft criterion would ask the project to give up its minimum everywhere.
- **Compare the weakest result.** The ledger only grows, so one old pass would hold a criterion back until a file changes, and the report would show another level than the one that was compared.
- **A minimum only lowers the score.** Then a hard criterion below it would be delivered, and MODEL.md says that it isn't.
- **Name every criterion below its minimum,** also one whose check never ran. Then each unfinished project would get a second list of what its first one says.

## Cases and planted defects

- **Cases for the level:** a hard, a soft and a deferred criterion, each one level below its minimum and each exactly at it; one with a minimum only for other gates; one whose gate nobody can read; one whose gate an accepted exception has changed; one that only an exception or a match below the floor brings under its minimum; a deferred one that an observation closes below its minimum, with checks and with none; a child whose hard criterion holds its parent `open`; one with no look at code, before and after its owner's declaration counts.
- **Cases for the reasons:** one held back by each word of rule 6 and by a check, alone; an exception on a criterion that no check looked at code for, which are two reasons; a completed sample beside a plain check that is too weak, and beside one that isn't; a sampled check whose ordinary result is stronger or weaker than its sample; a cap that is exactly the level asked for; a deferred one that an exception changed and an observation closed; a criterion that isn't met anyway, because a check has failed or never ran, its sample isn't complete, or its observation came too late.
- **Cases for the strength:** two passes for one key with different strengths; the same strength twice; two classes of one rank; a strong pass below the minimum for isolation beside a weaker one that reaches it, and one alone; a pass without a strength, and one with a rank that nobody knows; one whose level isn't the one that its rank gives; one that doesn't count; a failure alone and beside a pass.
- **Cases for the policy:** one with `minimum.strength_rank`, alone, beside another fault, and on the reference line alone; one with an empty `minimum` and one with an empty `minimum.shown`; a gate or a level that no rule knows, which each kernel refuses.
- **In a project:** one that is held back only by a level, with the same policy on its reference line; `run` finds nothing to run for it. One whose own policy asks for less than its reference line, or for nothing: the two differ, and it isn't `passed`.
- **Planted defects in both kernels:** a criterion below its minimum is counted in the score, or a hard one doesn't hold the intent back; a deferred one below its minimum stays open although its observation meets the schedule; the minimum of another gate is read, or that of the gate from before an accepted exception; the level is compared before something lowers it; `run` repeats the check behind such a criterion; the weakest strength stands first, one of two is left out, or that of a result that doesn't count is shown; a reason of rule 6 is left out, or named where it isn't one; a check is given with another level than the one it reaches for the criterion; a criterion that isn't met anyway is named; an unknown gate or level is taken for no minimum.
- **A mistake planted in the reader of the policy,** which its own tests notice: a policy with `minimum.strength_rank` is accepted.

Two sentences of the contract say that a criterion which nothing checks is never met and shows `none`. Since [decision 0075](0075-a-schedule-covers-a-deferred-criterion-nothing-checks.md) an observation can close one. Both are corrected.

**Claims.** No model has a level that a policy asks for, so the claims page gets one that the kit samples: C38, a criterion below the level that policy asks of its gate isn't counted as met, and the report says what keeps it there. C34 says exactly when a tree is delivered, and its row names this condition too. C37 binds some of these files, so it needs a recorded run.

## What would show this wrong

- A project needs a strong result for one check whatever criterion it stands behind, and can't say so.
- A criterion is held back by its level, and somebody who has only the report can't tell what to improve.

## Acceptance

Accepted as written at `3d6a0fba7a620233e314ef069dab8f3ada0be80c` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/0097-minimum` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "Whether a deferred one is still open depends on its level alone, and a deferred criterion below its minimum stays open until its level rises." The key was sealed on #165 before the reviewer started (comment 8193166405, SHA-256 `d6931a4c3452a30701e99535cdd7e3dcc1f42e83be6b4c0953a4021673807fae`) and revealed with the full review after it.
