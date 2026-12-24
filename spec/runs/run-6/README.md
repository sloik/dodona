# Run 6: every model, in CI, 2026-11-17

The first complete run by the project's own workflow, on its own runner: [run 44164593817](https://github.com/sloik/dodona/actions/runs/44164593817), commit `a4862ea`. All cases went to the executor as one job. Checker: TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802), one worker. The model files are identified by hash in [runs/index.json](../records/), and the checker's raw output for every case is under `runs/run-6/`.

**75 of 75 cases matched.** Every earlier run is superseded by this one.

A second job then ran the seed kernel over the model checker's lists of states: **71,744 states of the evidence model and 78,894 of the intent model, with no difference.**

Two earlier attempts at this run stopped partway, at a limit on the space a job may use: first the model checker's leftover working files, then a list of states that was too large. Every case that ran in them matched. Neither is counted.

**`assurance`** (8 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 24,696 / 12,348 |
| `reach_proven` | violation | violation of NeverProven | not reported |
| `reach_shown` | violation | violation of NeverShown | not reported |
| `mutant_average` | violation | violation of WeakestLink | not reported |
| `mutant_ignore_unreported` | violation | violation of WeakestLink | not reported |
| `mutant_unknown_defect_counts` | violation | violation of NonVacuitySound | not reported |
| `mutant_empty_is_shown` | violation | violation of NonVacuitySound | not reported |
| `mutant_always_nothing` | violation | violation of NotUnderstated | not reported |

**`attempts`** (7 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 412 / 182 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `reach_shopped` | violation | violation of NeverShopped | 11 / 11 |
| `mutant_latest_only` | violation | violation of WorstCounts | 11 / 11 |
| `mutant_open_ignored` | violation | violation of WorstCounts | 10 / 10 |
| `mutant_flag_does_not_cap` | violation | violation of ShoppingIsFlagged | 11 / 11 |
| `mutant_flag_missed` | violation | violation of ShoppingIsFlagged | 11 / 11 |

**`decisions`** (4 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 82 / 18 |
| `reach_flagged` | violation | violation of NeverFlagged | 5 / 5 |
| `mutant_identities_without_names` | violation | violation of FlagIsExact | 5 / 5 |
| `mutant_gone_is_not_flagged` | violation | violation of FlagIsExact | 5 / 5 |

**`intent`** (18 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_three_criteria` | no-violation | no-violation | 48,990,988 / 2,964,114 |
| `design_two_criteria` | no-violation | no-violation | 59,977,018 / 3,803,598 |
| `design_low_floor` | no-violation | no-violation | 76,469,914 / 4,032,666 |
| `floor_blocks_weak_grantor` | no-violation | no-violation | 34,565,536 / 2,224,908 |
| `reach_delivered` | violation | violation of NeverDelivered | 285 / 185 |
| `reach_fulfilled` | violation | violation of NeverFulfilled | 12,729 / 2,167 |
| `reach_delivered_by_amendment` | violation | violation of NeverDeliveredByAmendment | 393 / 265 |
| `mutant_worker_can_amend` | violation | violation of OnlyOwnerAmends | 59 / 39 |
| `mutant_worker_keeps_level` | violation | violation of WorkerIsSelf | 59 / 39 |
| `mutant_below_floor_counts` | violation | violation of FloorHolds | 55 / 35 |
| `mutant_missing_is_apart` | violation | violation of DefaultIsLowest | 79 / 59 |
| `mutant_hide_level` | violation | violation of LevelShown | 55 / 35 |
| `mutant_edit_keeps_confirmation` | violation | violation of GateProvenance | 51 / 35 |
| `mutant_draft_delivers` | violation | violation of DeliveredConfirmed | 2 / 2 |
| `mutant_unguarded_delivers` | violation | violation of DeliveredGuarded | 88 / 68 |
| `mutant_delivered_ignores_unknown` | violation | violation of DeliveredSound | 6 / 6 |
| `mutant_deferred_as_passed` | violation | violation of FulfilledSound | 15 / 13 |
| `mutant_declared_counts_in_full` | violation | violation of DeclaredIsCapped | 55 / 35 |

**`kernel`** (14 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 27,385,032 / 3,575,936 |
| `design_three_hashes` | no-violation | no-violation | 1,660,815 / 202,428 |
| `design_flaky` | no-violation | no-violation | 315,212 / 38,704 |
| `reach_pass` | violation | violation of NeverPassed | 68 / 37 |
| `reach_fail` | violation | violation of NeverFailed | 88 / 47 |
| `reach_reuse` | violation | violation of NeverReusedAfterChange | 249 / 130 |
| `reach_conflict` | violation | violation of NeverConflict | 274 / 134 |
| `mutant_key_omits_tool` | violation | violation of Sound | 230 / 120 |
| `mutant_complete_with_current_key` | violation | violation of Sound | 223 / 117 |
| `mutant_complete_with_current_key_consistent` | violation | violation of Consistent | 2,904 / 1,190 |
| `mutant_unavailable_is_pass` | violation | violation of Provenance | 61 / 33 |
| `mutant_pass_outranks_fail` | violation | violation of NoPassOverFail | 274 / 134 |
| `assumption_undeclared_dep` | violation | violation of Sound | 266 / 140 |
| `assumption_flaky_provider` | violation | violation of Sound | 33 / 16 |

**`liveness`** (3 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 452 / 191 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 416 / 191 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 292 / 139 |

**`planner`** (8 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 108,736 / 15,968 |
| `design_file` | no-violation | no-violation | 685,760 / 99,488 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 259 / 99 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 692 / 329 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 258 / 98 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 258 / 98 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 714 / 338 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 38 / 33 |

**`platforms`** (7 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 217 / 81 |
| `design_stand_in_forbidden` | no-violation | no-violation | 217 / 81 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 58 / 34 |
| `mutant_always_stand_in` | violation | violation of StandInIsEarned | 2 / 2 |
| `mutant_stand_in_unverified` | violation | violation of StandInIsEarned | 2 / 2 |
| `mutant_one_platform_reproduces` | violation | violation of ReproSound | 2 / 2 |
| `mutant_disagreement_ignored` | violation | violation of ReproSound | 14 / 14 |

**`tree`** (6 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 341,312 / 28,512 |
| `reach_delivered` | violation | violation of NeverDelivered | 1,710 / 943 |
| `mutant_remove_keeps_confirmation` | violation | violation of ShapeIsConfirmed | 1,642 / 929 |
| `mutant_add_keeps_confirmation` | violation | violation of ShapeIsConfirmed | 498 / 465 |
| `mutant_delivered_ignores_children` | violation | violation of TreeSound | 147 / 147 |
| `mutant_soft_child_is_delivered` | violation | violation of TreeSound | 2,163 / 1,134 |
