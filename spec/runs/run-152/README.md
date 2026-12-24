# Run 152 — planner after decision 0059

2026-12-17. One job on the shared Oracle queue, sent from the owner's development machine by `tools/check_models.py --batch --only planner` through the stage-0 host from branch `argo/306-planner-defects`; it completed and listed every case sent, and every case matched: 40 cases, 11 of them new. Each of the eleven planner designs that had no planted defect (issue 306) now has a `direct_deps_only` mutant run under that design's own constants and naming it with `for` (decision 0059); the defect's key follows only direct dependencies, and each was caught as a violation of `NoWrongReuse`. The mutants are registered as model witnesses of the existing direct-dependency plants in both kernels and covered by `plan/dependency_two_levels_away` and `plan/dependency_two_levels_away_by_file`. This run replaces run 148 for C8, C9 and C10 (`run-148-planner` is marked superseded). The cases were written by a helper session briefed by Argo and reviewed by Argo (`helper`); this run and record are Argo's (`self`).

**`planner`** (40 cases; job `9c60fb9e93f64f4a8febecfcc1325810`; claims C8, C9, C10)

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
| `mutant_direct_deps_only_chain_other` | violation | violation of NoWrongReuse | 27 / 25 |
| `mutant_direct_deps_only_diamond_edit` | violation | violation of NoWrongReuse | 119 / 77 |
| `mutant_direct_deps_only_diamond_other` | violation | violation of NoWrongReuse | 28 / 26 |
| `mutant_fallback_direct_deps_only_chain_edit_edit` | violation | violation of NoWrongReuse | 197 / 116 |
| `mutant_fallback_direct_deps_only_chain_edit_other` | violation | violation of NoWrongReuse | 48 / 46 |
| `mutant_fallback_direct_deps_only_chain_other_edit` | violation | violation of NoWrongReuse | 19 / 19 |
| `mutant_fallback_direct_deps_only_chain_other_other` | violation | violation of NoWrongReuse | 42 / 34 |
| `mutant_fallback_direct_deps_only_diamond_edit_edit` | violation | violation of NoWrongReuse | 198 / 116 |
| `mutant_fallback_direct_deps_only_diamond_edit_other` | violation | violation of NoWrongReuse | 49 / 47 |
| `mutant_fallback_direct_deps_only_diamond_other_edit` | violation | violation of NoWrongReuse | 20 / 20 |
| `mutant_fallback_direct_deps_only_diamond_other_other` | violation | violation of NoWrongReuse | 43 / 35 |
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
