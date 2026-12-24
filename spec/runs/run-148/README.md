# Run 148 — planted defects of 34 reachability properties in twelve models

2026-12-15. Twelve jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --only <model>` through the stage-0 host; each completed and listed every case sent, and every case matched: 186 cases, 33 of them new. The new `unreach_` cases are planted defects of reachability cases that had none, as decision 0055's non-vacuity rule requires: variants in which the behaviour a `reach_` case shows cannot happen, so each must search its whole bounded space with no violation, and its reachability check must then fail. Each one explored real states, not only its initial states (counts below). Changing these models' files also replaces the runs that supported C8 to C12, C15 to C17, C19, C22, C24, C26, C27, C31, C34 and C35, which this run now supports. The defects were written by helper sessions briefed by Argo and reviewed by Argo (`helper`); this run and record are Argo's (`self`).

**`decisions`** (9 cases; job `59d5ccf36fec4c758f4a28bc6fc440cb`; claims C16)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 2312 / 360 |
| `reach_flagged` | violation | violation of NeverFlagged | 9 / 9 |
| `unreach_flagged_flag_never_raised` | no-violation | no-violation | 2312 / 360 |
| `mutant_identities_without_names` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_gone_is_not_flagged` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_refresh_on_edit` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_first_name_only` | violation | violation of FlagIsExact | 10 / 10 |
| `mutant_ungoverned_edit_flags` | violation | violation of FlagIsExact | 11 / 11 |
| `mutant_sticky_flag` | violation | violation of FlagIsExact | 59 / 59 |

**`liveness`** (8 cases; job `000cfecf88494d22aad5d6ddaf0a8a42`; claims C22)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1026 / 430 |
| `reach_unsupported` | violation | violation of NeverUnsupported | 17 / 15 |
| `unreach_unsupported_unsupported_never_completes` | no-violation | no-violation | 933 / 385 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 954 / 430 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 942 / 430 |
| `mutant_no_resubmit_after_error` | temporal-violation | temporal violation | 966 / 430 |
| `mutant_resubmits_unsupported` | temporal-violation | temporal violation | 1071 / 430 |
| `mutant_gives_up_on_error` | violation | violation of AnswerIsRight | 32 / 28 |

**`assurance`** (13 cases; job `b895de852ef845b8a641c91f04178324`; claims C19, C24, C31)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 24696 / 12348 |
| `reach_proven` | violation | violation of NeverProven | — |
| `unreach_proven_proven_shown_as_bounded` | no-violation | no-violation | 24696 / 12348 |
| `reach_shown` | violation | violation of NeverShown | — |
| `unreach_shown_shown_reported_not_shown` | no-violation | no-violation | 24696 / 12348 |
| `mutant_average` | violation | violation of WeakestLink | — |
| `mutant_ignore_unreported` | violation | violation of WeakestLink | — |
| `mutant_unknown_defect_counts` | violation | violation of NonVacuitySound | — |
| `mutant_empty_is_shown` | violation | violation of NonVacuitySound | — |
| `mutant_always_nothing` | violation | violation of WeakestLink | — |
| `mutant_fold_skips_middle` | violation | violation of WeakestLink | — |
| `mutant_observed_above_sampled` | violation | violation of WeakestLink | — |
| `mutant_failed_reported_none_planted` | violation | violation of NonVacuitySound | — |

**`tree-depth`** (5 cases; job `f7986d18bbc2436fabbe08a5bf6f9087`; claims C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 22904 / 2808 |
| `mutant_direct_child_count` | violation | violation of DeliveryMatches | 1205 / 447 |
| `mutant_grandchild_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 157 / 111 |
| `reach_delivered_soft_middle` | violation | violation of NeverDeliveredSoftMiddle | 2265 / 695 |
| `unreach_delivered_soft_middle_never_confirmed` | no-violation | no-violation | 17288 / 2160 |

**`tree`** (16 cases; job `dda2053f3a0640c7a21dc4544b6841be`; claims C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1293440 / 111456 |
| `design_floor_two` | no-violation | no-violation | 1293440 / 111456 |
| `reach_delivered` | violation | violation of NeverDelivered | 4267 / 1679 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 17853 / 4830 |
| `unreach_delivered_kid_never_passes` | no-violation | no-violation | 475808 / 49536 |
| `mutant_remove_keeps_confirmation` | violation | violation of ConfirmationMatches | 2718 / 1266 |
| `mutant_add_keeps_confirmation` | violation | violation of ConfirmationMatches | 556 / 408 |
| `mutant_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 554 / 406 |
| `mutant_unconfirmed_delivered` | violation | violation of DeliveryMatches | 81 / 81 |
| `mutant_delivered_ignores_child` | violation | violation of DeliveryMatches | 401 / 325 |
| `mutant_soft_child_is_delivered` | violation | violation of DeliveryMatches | 3483 / 1470 |
| `mutant_ignores_floor` | violation | violation of DeliveryMatches | 185 / 177 |
| `mutant_floor_applied_to_each_child` | violation | violation of DeliveryMatches | 17853 / 4830 |
| `mutant_floor_counts_root_only` | violation | violation of DeliveryMatches | 17853 / 4830 |
| `mutant_count_kept_on_remove` | violation | violation of DeliveryMatches | 4347 / 1794 |
| `mutant_count_misses_child_edit` | violation | violation of DeliveryMatches | 24887 / 7017 |

**`touch-collisions`** (8 cases; job `09ebf09dd6a0410ba37fd7e6ba18a3b5`; claims C27)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 18338 / 7110 |
| `mutant_raw_paths` | violation | violation of ReportExact | 4932 / 3118 |
| `mutant_count_aliases_twice` | violation | violation of ReportExact | 4893 / 3096 |
| `mutant_start_before_report` | violation | violation of CollisionShownBeforeWork | 4953 / 3118 |
| `reach_report_aliases` | violation | violation of NeverReportAliases | 4932 / 3118 |
| `unreach_report_aliases_unreported` | no-violation | no-violation | 18338 / 7110 |
| `reach_start_disjoint` | violation | violation of NeverStartDisjoint | 4935 / 3121 |
| `unreach_start_disjoint_never_starts` | no-violation | no-violation | 18320 / 7098 |

**`varying-samples`** (9 cases; job `e59c761bcb664d5882170b033e285942`; claims C26)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 6877 / 5905 |
| `mutant_first_agreement` | violation | violation of ReportCoverage | 14 / 11 |
| `mutant_count_replay` | violation | violation of ReportCoverage | 830 / 671 |
| `mutant_count_unavailable` | violation | violation of ReportCoverage | 932 / 759 |
| `mutant_ignore_threshold` | violation | violation of ReportMatches | 1033 / 850 |
| `reach_complete_pass` | violation | violation of NeverCompletePass | 918 / 745 |
| `unreach_complete_pass_never_summarized` | no-violation | no-violation | 6421 / 5449 |
| `reach_complete_fail` | violation | violation of NeverCompleteFail | 1033 / 850 |
| `unreach_complete_fail_never_summarized` | no-violation | no-violation | 6421 / 5449 |

**`platforms`** (18 cases; job `e64292f5b7d14d9b9d65f12f3dae8ad9`; claims C15)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 24577 / 4096 |
| `design_stand_in_forbidden` | no-violation | no-violation | 24577 / 4096 |
| `design_not_claimed` | no-violation | no-violation | 24577 / 4096 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 15 / 15 |
| `unreach_stand_in_platforms_never_agree` | no-violation | no-violation | 16801 / 3136 |
| `reach_self_conflict` | violation | violation of NeverSelfConflict | 19 / 19 |
| `unreach_self_conflict_one_verdict_per_platform` | no-violation | no-violation | 2917 / 729 |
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

**`reference-policy`** (12 cases; job `9ae63523cf6f4f8ea9c05e9772bee455`; claims C17)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 2688 / 960 |
| `mutant_ignore_bound` | violation | violation of ComparisonExact | 874 / 510 |
| `mutant_ignore_obligation` | violation | violation of ComparisonExact | 869 / 505 |
| `mutant_ignore_provider` | violation | violation of ComparisonExact | 879 / 512 |
| `mutant_follow_working` | violation | violation of ComparisonExact | 869 / 505 |
| `mutant_missing_is_same` | violation | violation of ComparisonExact | 49 / 49 |
| `reach_pass_against_weakening` | violation | violation of NeverPassAgainstWeakening | 1018 / 564 |
| `unreach_pass_against_weakening_weakened_pass_withheld` | no-violation | no-violation | 2682 / 958 |
| `reach_match_protected` | violation | violation of NeverMatchProtected | 169 / 169 |
| `unreach_match_protected_protected_match_withheld` | no-violation | no-violation | 2544 / 912 |
| `reach_report_unavailable` | violation | violation of NeverReportUnavailable | 49 / 49 |
| `unreach_report_unavailable_unavailable_withheld` | no-violation | no-violation | 1968 / 720 |

**`attempts`** (23 cases; job `61d63eddcc1d4592a775b54a0ddc3d23`; claims C35)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 6648 / 6648 |
| `design_claims_self` | no-violation | no-violation | 6648 / 6648 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `unreach_agreed_no_clean_agreement` | no-violation | no-violation | 4999 / 4999 |
| `reach_shopped` | violation | violation of NeverShopped | 12 / 12 |
| `unreach_shopped_no_shopping` | no-violation | no-violation | 5112 / 5112 |
| `reach_retried_across_change` | violation | violation of NeverRetriedAcrossChange | 72 / 72 |
| `unreach_retried_across_change_no_agreement_after_old_failure` | no-violation | no-violation | 5779 / 5779 |
| `reach_capped_by_limit` | violation | violation of NeverCappedByLimit | 108 / 108 |
| `unreach_capped_by_limit_no_cap_by_limit` | no-violation | no-violation | 4316 / 4316 |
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

**`executor-boundary`** (36 cases; job `b4c443d3e3514ba58c83a7542b740252`; claims C11, C12)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 960 / 496 |
| `mutant_misroute` | violation | violation of DispatchUsesConfiguration | 9 / 9 |
| `mutant_fallback` | violation | violation of DispatchUsesConfiguration | 18 / 18 |
| `mutant_hide_unavailable` | violation | violation of UnavailableIsVisible | 18 / 18 |
| `mutant_rewrite_platform` | violation | violation of EvidenceRequiresReportedIdentity | 36 / 36 |
| `mutant_rewrite_tool` | violation | violation of EvidenceRequiresReportedIdentity | 37 / 37 |
| `mutant_lose_handle` | violation | violation of RejectionKeepsHandle | 427 / 235 |
| `reach_fresh_success` | violation | violation of NoFreshSuccess | 37 / 37 |
| `unreach_fresh_success_withhold_fresh_match` | no-violation | no-violation | 912 / 480 |
| `reach_other_configured_endpoint` | violation | violation of NoOtherConfiguredEndpoint | 10 / 10 |
| `unreach_other_configured_endpoint_single_endpoint` | no-violation | no-violation | 480 / 248 |
| `reach_unavailable` | violation | violation of NoUnavailable | 18 / 18 |
| `unreach_unavailable_always_available` | no-violation | no-violation | 776 / 312 |
| `reach_platform_mismatch` | violation | violation of NoPlatformMismatch | 38 / 38 |
| `unreach_platform_mismatch_withhold_platform_mismatch` | no-violation | no-violation | 720 / 416 |
| `reach_tool_mismatch` | violation | violation of NoToolMismatch | 35 / 35 |
| `unreach_tool_mismatch_withhold_tool_mismatch` | no-violation | no-violation | 512 / 336 |
| `reach_absent_tool` | violation | violation of NoAbsentTool | 35 / 35 |
| `unreach_absent_tool_withhold_absent_tool` | no-violation | no-violation | 512 / 336 |
| `reach_recovered_success` | violation | violation of NoRecoveredSuccess | 604 / 372 |
| `unreach_recovered_success_withhold_recovered_match` | no-violation | no-violation | 920 / 488 |
| `reach_present_tool_mismatch` | violation | violation of NoPresentToolMismatch | 39 / 39 |
| `unreach_present_tool_mismatch_withhold_present_tool_mismatch` | no-violation | no-violation | 720 / 416 |
| `mutant_rewrite_present_tool` | violation | violation of PresentToolEvidenceMatches | 37 / 37 |
| `mutant_accept_mismatch` | violation | violation of MismatchReportsError | 36 / 36 |
| `restart_design` | no-violation | no-violation | 36 / 28 |
| `assumption_executor_loses_deduplication` | violation | violation of AtMostOneStart | 20 / 17 |
| `mutant_change_key` | violation | violation of SameSubmission | 20 / 17 |
| `mutant_forget_submission` | violation | violation of PreparationSurvives | 4 / 4 |
| `mutant_resubmit_saved` | violation | violation of SavedHandleIsPolled | 25 / 21 |
| `reach_before_accept` | violation | violation of NoCompletionAfterPreAcceptRestart | 35 / 27 |
| `unreach_before_accept_never_settle` | no-violation | no-violation | 35 / 27 |
| `reach_before_save` | violation | violation of NoCompletionAfterUnrecordedAcceptRestart | 36 / 28 |
| `unreach_before_save_never_settle` | no-violation | no-violation | 35 / 27 |
| `reach_after_save` | violation | violation of NoCompletionAfterSavedHandleRestart | 32 / 25 |
| `unreach_after_save_never_settle` | no-violation | no-violation | 35 / 27 |

**`planner`** (29 cases; job `d4abd5ef9ee243328f806ac8a3a171c7`; claims C8, C9, C10)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 460449 / 206997 |
| `design_definition_chain_other` | no-violation | no-violation | 445644 / 201046 |
| `design_definition_diamond_edit` | no-violation | no-violation | 460449 / 206997 |
| `design_definition_diamond_other` | no-violation | no-violation | 445644 / 201046 |
| `design_file` | no-violation | no-violation | 309400 / 157702 |
| `design_file_chain_edit_other` | no-violation | no-violation | 606299 / 310301 |
| `design_file_chain_other_edit` | no-violation | no-violation | 589517 / 301175 |
| `design_file_chain_other_other` | no-violation | no-violation | 330329 / 169993 |
| `design_file_diamond_edit_edit` | no-violation | no-violation | 206121 / 93080 |
| `design_file_diamond_edit_other` | no-violation | no-violation | 399161 / 180416 |
| `design_file_diamond_other_edit` | no-violation | no-violation | 367390 / 165915 |
| `design_file_diamond_other_other` | no-violation | no-violation | 225025 / 102554 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 86 / 59 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 541 / 297 |
| `unreach_all_current_plan_never_emptied` | no-violation | no-violation | 1270484 / 570202 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 59 |
| `mutant_no_deps` | violation | violation of NoWrongReuse | 85 / 58 |
| `mutant_closure_two_passes` | violation | violation of NoWrongReuse | 88 / 60 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 87 / 60 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 587 / 317 |
| `mutant_build_key_omits_compiler` | violation | violation of NoWrongReuse | 97 / 66 |
| `mutant_test_without_build` | violation | violation of NoWrongReuse | 549 / 302 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 10 / 10 |
| `mutant_plan_nothing` | violation | violation of PlanComplete | — |
| `mutant_lookup_wrong_key` | violation | violation of TestUsesCurrentArtifact | 2778 / 1381 |
| `reach_test_with_competing_artifact` | violation | violation of NeverTestedCurrentWithCompetingArtifact | 2778 / 1381 |
| `unreach_test_with_competing_artifact_competing_test_withheld` | no-violation | no-violation | 1308666 / 584484 |
| `reach_eight_steps` | violation | violation of NeverReachesEightSteps | 334307 / 151747 |
| `unreach_eight_steps_stops_at_seven` | no-violation | no-violation | 334306 / 151746 |
