# Run 9: every model, after the repairs of issue 27

2026-11-18. Job `e679b77f658b468f8f87a0e424144f5a` on the shared Oracle queue, sent from commit `6ec2b62` on branch `model-repairs` by `tools/check_models.py --batch --dumps` through the stage-0 host: every case of the nine models and the two state lists, 121 runs in one job, which completed and listed every case sent. 119 cases, every one matched. The executor measured the checker it ran: tla2tools.jar sha256 `936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88`, the upstream release 1.7.4. Every output and exit code is kept and hashed in [runs/index.json](../records/), and the repository checks judge them again. Run from a development machine, not CI; CI repeats every case on each change to main. Outputs: [runs/run-9/](./).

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

**`assurance`** (11 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 24,696 / 12,348 |
| `reach_proven` | violation | violation of NeverProven |  |
| `reach_shown` | violation | violation of NeverShown |  |
| `mutant_average` | violation | violation of WeakestLink |  |
| `mutant_ignore_unreported` | violation | violation of WeakestLink |  |
| `mutant_unknown_defect_counts` | violation | violation of NonVacuitySound |  |
| `mutant_empty_is_shown` | violation | violation of NonVacuitySound |  |
| `mutant_always_nothing` | violation | violation of WeakestLink |  |
| `mutant_fold_skips_middle` | violation | violation of WeakestLink |  |
| `mutant_observed_above_sampled` | violation | violation of WeakestLink |  |
| `mutant_failed_reported_none_planted` | violation | violation of NonVacuitySound |  |

**`attempts`** (19 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 6,648 / 6,648 |
| `design_claims_self` | no-violation | no-violation | 6,648 / 6,648 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `reach_shopped` | violation | violation of NeverShopped | 12 / 12 |
| `reach_retried_across_change` | violation | violation of NeverRetriedAcrossChange | 72 / 72 |
| `reach_capped_by_limit` | violation | violation of NeverCappedByLimit | 108 / 108 |
| `mutant_latest_only` | violation | violation of WorstCounts | 12 / 12 |
| `mutant_open_ignored` | violation | violation of WorstCounts | 11 / 11 |
| `mutant_close_latest_open` | violation | violation of WorstCounts | 37 / 37 |
| `mutant_filed_at_close` | violation | violation of WorstCounts | 21 / 21 |
| `mutant_flag_does_not_cap` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_flag_missed` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_cap_on_shopping_only` | violation | violation of RetryIsCapped | 108 / 108 |
| `mutant_retried_only_on_same_target` | violation | violation of RetryIsCapped | 43 / 43 |
| `mutant_retried_hidden` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_change_hides_history` | violation | violation of HistoryIsKept | 7 / 7 |
| `mutant_cap_raises` | violation | violation of RetryIsCapped | 12 / 12 |
| `mutant_cap_line_wide` | violation | violation of RetryIsCapped | 43 / 43 |
| `mutant_limit_off_by_one` | violation | violation of RetryIsCapped | 108 / 108 |

**`decisions`** (8 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 2,312 / 360 |
| `reach_flagged` | violation | violation of NeverFlagged | 9 / 9 |
| `mutant_identities_without_names` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_gone_is_not_flagged` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_refresh_on_edit` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_first_name_only` | violation | violation of FlagIsExact | 10 / 10 |
| `mutant_ungoverned_edit_flags` | violation | violation of FlagIsExact | 11 / 11 |
| `mutant_sticky_flag` | violation | violation of FlagIsExact | 59 / 59 |

**`liveness`** (5 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 606 / 260 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 570 / 260 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 564 / 260 |
| `mutant_no_resubmit_after_error` | temporal-violation | temporal violation | 576 / 260 |
| `mutant_resubmits_unsupported` | temporal-violation | temporal violation | 651 / 260 |

**`planner`** (13 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 82,796 / 38,166 |
| `design_file` | no-violation | no-violation | 98,745 / 48,725 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 86 / 59 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 541 / 297 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 59 |
| `mutant_no_deps` | violation | violation of NoWrongReuse | 85 / 58 |
| `mutant_closure_two_passes` | violation | violation of NoWrongReuse | 88 / 60 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 60 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 587 / 317 |
| `mutant_build_key_omits_compiler` | violation | violation of NoWrongReuse | 97 / 66 |
| `mutant_test_without_build` | violation | violation of NoWrongReuse | 551 / 304 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 10 / 10 |
| `mutant_plan_nothing` | violation | violation of PlanComplete |  |

**`platforms`** (16 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 24,577 / 4,096 |
| `design_stand_in_forbidden` | no-violation | no-violation | 24,577 / 4,096 |
| `design_not_claimed` | no-violation | no-violation | 24,577 / 4,096 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 15 / 15 |
| `reach_self_conflict` | violation | violation of NeverSelfConflict | 19 / 19 |
| `mutant_always_stand_in` | violation | violation of StatusMatches | 2 / 2 |
| `mutant_stand_in_unverified` | violation | violation of StatusMatches | 2 / 2 |
| `mutant_stand_in_unclaimed` | violation | violation of StatusMatches | 15 / 15 |
| `mutant_verified_globally` | violation | violation of StatusMatches | 146 / 80 |
| `mutant_stand_in_always_passed` | violation | violation of StatusMatches | 87 / 66 |
| `mutant_other_overrides_own` | violation | violation of StatusMatches | 21 / 21 |
| `mutant_self_disagreement_ignored` | violation | violation of StatusMatches | 19 / 19 |
| `mutant_latest_only_filed` | violation | violation of StatusMatches | 19 / 19 |
| `mutant_stand_in_not_reported` | violation | violation of StandInIsReported | 15 / 15 |
| `mutant_one_platform_reproduces` | violation | violation of ReproMatches | 2 / 2 |
| `mutant_disagreement_ignored` | violation | violation of ReproMatches | 19 / 19 |

**`tree`** (15 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1,293,440 / 111,456 |
| `design_floor_two` | no-violation | no-violation | 1,293,440 / 111,456 |
| `reach_delivered` | violation | violation of NeverDelivered | 4,267 / 1,679 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 17,853 / 4,830 |
| `mutant_remove_keeps_confirmation` | violation | violation of ConfirmationMatches | 2,718 / 1,266 |
| `mutant_add_keeps_confirmation` | violation | violation of ConfirmationMatches | 556 / 408 |
| `mutant_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 554 / 406 |
| `mutant_unconfirmed_delivered` | violation | violation of DeliveryMatches | 81 / 81 |
| `mutant_delivered_ignores_child` | violation | violation of DeliveryMatches | 401 / 325 |
| `mutant_soft_child_is_delivered` | violation | violation of DeliveryMatches | 3,483 / 1,470 |
| `mutant_ignores_floor` | violation | violation of DeliveryMatches | 185 / 177 |
| `mutant_floor_applied_to_each_child` | violation | violation of DeliveryMatches | 17,853 / 4,830 |
| `mutant_floor_counts_root_only` | violation | violation of DeliveryMatches | 17,853 / 4,830 |
| `mutant_count_kept_on_remove` | violation | violation of DeliveryMatches | 4,347 / 1,794 |
| `mutant_count_misses_child_edit` | violation | violation of DeliveryMatches | 24,887 / 7,017 |

**Every state, both kernels.** The same day, on a development machine, `tools/check_states.py` compared both kernels as merged for issue 27, and again on 2026-11-19 as merged on branch kernel-host after they began to host providers (decision 0033), with the model on every state the two dump models of this job wrote out: 71,744 of the evidence model and 78,894 of the intent model, no differences for either kernel. The record, `run-9-kernel-on-every-state` in [runs/index.json](../records/), hashes the comparisons' output and every source file of both kernels, so it stops counting when either kernel changes. Outputs: [runs/run-9/every-state/](every-state/).
