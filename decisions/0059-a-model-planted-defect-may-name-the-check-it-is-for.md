---
id: "0059"
title: A model's planted defect may name the check it is for, if it runs under that check's constants
status: accepted
date: 2026-12-16
governs:
  - providers/tlc/provider.py
  - tools/check_repo.py
supersedes: []
---

# 0059. A model's planted defect may name the check it is for, if it runs under that check's constants

## Context

Decision 0055, rule 4, counts a check toward a hard criterion only when it has planted defects (obligations whose `defect_of` names it) and every one was caught. The model provider (`providers/tlc/provider.py`) works out `defect_of` from the property alone: a `mutant_` configuration is a defect of the first design in `expected.json` whose configuration lists the property the case names in `of`, and an `unreach_` configuration of the first reachability case with the same `of`. Decision 0056 made that order part of the provider's contract.

When two checks in one model check the same property under different constants, every defect lands on the first. Nothing written for the second can count for it. On `main` at `cdd87e2e` this leaves 25 model obligations `none-planted` ([#306](https://github.com/sloik/dodona/issues/306)). Six of them are named by intent 0006's criterion 1, so that criterion cannot earn `bounded`. The protected Model run therefore fails at `.github/site/model_results.py`, and no combined trace can be published.

Some of these checks already have defects that run under exactly their constants, credited to a sibling that runs under others. Measured on `main` by comparing each case's `CONSTANTS`, setting aside the switch that plants the defect:

| Check | Its constants | Defects already under those constants | Credited today to |
|---|---|---|---|
| `tree/design_floor_two` | `MinHard = 2` | `mutant_ignores_floor`, `mutant_floor_applied_to_each_child`, `mutant_floor_counts_root_only`, `mutant_count_kept_on_remove`, `mutant_count_misses_child_edit` | `tree/design` (`MinHard = 1`) |
| `intent/design_low_floor` | two criteria, `MinSep = "self"` | `mutant_worker_can_amend` | `intent/design_three_criteria` |
| `intent/design_two_criteria` | two criteria, `MinSep = "apart"` | eight, including `mutant_draft_delivers` and `mutant_deferred_as_passed` | `intent/design_three_criteria` |
| `attempts/design_claims_self` | as `design`, claims self | `mutant_cap_raises` | `attempts/design` |
| `platforms/design_stand_in_forbidden`, `design_not_claimed` | their own | `mutant_always_stand_in`, `mutant_stand_in_unclaimed` | `platforms/design_stand_in_allowed` |

A rule that simply credited each defect to the check whose constants it shares would take credit away as well as give it. `intent/design_three_criteria` has no `mutant_` under its own constants: nine of its eleven run under `design_two_criteria`'s or `design_low_floor`'s, and the other two (`mutant_below_floor_counts`, `mutant_hide_level`) under constants no design uses. That rule would leave it `none-planted`, so it is not the one proposed here. Under this record it keeps every defect no case moves.

## Decision

- **A `mutant_` or `unreach_` case in `expected.json` may name the check it is for, with `"for": "<config>"`**, the named case's configuration file name without `.cfg`. The provider then sets `defect_of` to that check instead of the first.
- **The named case must be one the defect could be of without `for`.** For a `mutant_`, a design configuration in the same model that checks the property in `of`. For an `unreach_`, a reachability case in the same model with the same `of`. Anything else is rejected `defect-of-nothing`, as a defect of nothing is today.
- **A case that names its check must run under that check's constants.** Every constant the named configuration assigns, the defect's configuration assigns the same value, apart from the one that plants the defect (a constant whose name begins `Mutant`). `tools/check_repo.py` checks this for every case with `for`, and a planted control (a `for` naming a check with other constants) is refused. This is what makes the credit honest: the defect shows that this check, under its own constants, can fail.
- **Without `for`, nothing changes.** 0056's first-in-order rule stands, and no defect moves unless a case names where it goes.

## Consequences

- **Moving a defect takes it from where it was.** Each case with `for` must leave the check it leaves with at least one defect of its own, or that check becomes `none-planted`. The kernels already report that through `non_vacuous`, so it can't happen unseen.
- **A check that has no defect under its constants still needs one written.** On the intent 0006 path that is `tree/reach_delivered_floor_two` and `intent/reach_delivered`, `intent/reach_fulfilled`: an `unreach_` for each, naming it.
- **`expected.json` changes void the runs that bind it.** The `intent` model's `expected.json` is bound by C37's run, so its cases go through the kernel queue; `tree`, `attempts` and `platforms` do not.
- **New `mutant_` cases still need their kernel scenario** or a stated reason, as every model case does. Moving an existing one by `for` adds no case.

## What would show this wrong

- A defect named for a check whose constants it does not share, accepted by the repository check.
- A check that loses its last defect to a `for` and is still counted.
- A `for` naming a case in another model, a case that does not check the property, or a `mutant_` naming a reachability case, accepted by the provider.

## Acceptance

0059 is accepted as written at `29c5907bf24990b9a0cae61e91818fb76ca57f4a`, the version proposed in #307.

- **By the person, to Argo, in the person's own session, 2026-12-16.** Argo had said Muse was the only qualifying reviewer and offered to put 0059 to the person as one question. The person's message, word for word: "you accept 0059, I give you my approval".

Argo wrote 0059. Under 0054 the author cannot accept its own record, so this acceptance rests on the person's word, not on Argo's: under 0052 the person may accept any record. The person has said they do not read the project's details, so this acceptance does not say the record was read. The status change and this section were written by Argo at separation `self`: they record the person's answer and decide nothing.

Reviews at the accepted version: Muse reviewed `29c5907b`, the accepted version, at 2026-12-16T13:06Z (review id 6371765107), with no blockers, before the acceptance commit. An earlier version of this section said no session apart from Argo had reviewed it and that Muse had not; that was wrong. Nothing this record describes is built yet; the provider change, the repository check and its planted control come next, with tests first, and each implementing PR is reviewed as usual.
