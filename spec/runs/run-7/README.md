# Run 7

## Run 7, kernel: the kernel again, on run 6's states

2026-11-18. The seed kernel was extended, so its agreement with the two dump models was measured again on the state lists run 6 wrote out: 71,744 and 78,894 states, no difference. The second kernel agrees on the same states. No model was run for this.

## Run 7: three of the rewritten models

2026-11-18. The planner, platforms and tree models as rewritten after the review, run through the shared queue from a development machine: platforms and tree in job `8d41ae3f84254c84b62384ef67d84fbc`, the planner in job `f1e82dbabf9d42e0940ed943d1e3a3ae` after one of its defect cases was found to compare values of two kinds and was corrected. Both jobs completed. Outputs: [runs/run-7/](./). The other four rewritten models ran in run 8.

**`planner`** (10 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_definition` | no-violation | no-violation | 19,951 / 8,988 |
| `design_file` | no-violation | no-violation | 29,378 / 15,161 |
| `file_costs_reruns` | violation | violation of NoNeedlessRerun | 60 / 40 |
| `reach_all_current` | violation | violation of NeverAllCurrent | 321 / 172 |
| `mutant_direct_deps_only` | violation | violation of NoWrongReuse | 61 / 40 |
| `mutant_no_deps` | violation | violation of NoWrongReuse | 59 / 39 |
| `mutant_fallback_direct_deps_only` | violation | violation of NoWrongReuse | 61 / 41 |
| `mutant_key_omits_producer` | violation | violation of NoWrongReuse | 354 / 186 |
| `mutant_test_without_build` | violation | violation of NoWrongReuse | 330 / 178 |
| `mutant_plan_everything` | violation | violation of NoNeedlessRerun | 8 / 8 |

**`platforms`** (12 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_stand_in_allowed` | no-violation | no-violation | 2,917 / 729 |
| `design_stand_in_forbidden` | no-violation | no-violation | 2,917 / 729 |
| `design_not_claimed` | no-violation | no-violation | 2,917 / 729 |
| `reach_stand_in` | violation | violation of NeverStoodIn | 15 / 15 |
| `mutant_always_stand_in` | violation | violation of StandInIsEarned | 2 / 2 |
| `mutant_stand_in_unverified` | violation | violation of StandInIsEarned | 2 / 2 |
| `mutant_stand_in_unclaimed` | violation | violation of StandInIsEarned | 15 / 15 |
| `mutant_stand_in_always_passed` | violation | violation of StandInIsEarned | 80 / 60 |
| `mutant_other_overrides_own` | violation | violation of OwnRecordDecides | 20 / 20 |
| `mutant_stand_in_not_reported` | violation | violation of StandInIsReported | 15 / 15 |
| `mutant_one_platform_reproduces` | violation | violation of ReproSound | 2 / 2 |
| `mutant_disagreement_ignored` | violation | violation of ReproSound | 20 / 20 |

**`tree`** (10 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 341,312 / 28,512 |
| `design_floor_two` | no-violation | no-violation | 341,312 / 28,512 |
| `reach_delivered` | violation | violation of NeverDelivered | 1,710 / 943 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 10,531 / 3,482 |
| `mutant_remove_keeps_confirmation` | violation | violation of ShapeIsConfirmed | 1,642 / 929 |
| `mutant_add_keeps_confirmation` | violation | violation of ShapeIsConfirmed | 498 / 465 |
| `mutant_delivered_ignores_children` | violation | violation of TreeSound | 147 / 147 |
| `mutant_soft_child_is_delivered` | violation | violation of TreeSound | 2,163 / 1,134 |
| `mutant_ignores_floor` | violation | violation of TreeGuarded | 51 / 51 |
| `mutant_floor_counts_root_only` | violation | violation of TreeComplete | 10,531 / 3,482 |
