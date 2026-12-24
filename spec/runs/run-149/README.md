# Run 149 — tree models after decision 0059

2026-12-16. Two jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --only <model>` through the stage-0 host from branch `argo/0059-for-field`; each completed and listed every case sent, and every case matched: 22 cases, 1 of them new. Under decision 0059 five of the tree model's planted defects now name `design_floor_two`, the check whose constants (`MinHard = 2`) they run under, and the new `unreach_delivered_floor_two_kid_never_passes` is the planted defect of `reach_delivered_floor_two`, which had none. The tree-depth model did not change; it is run again so that C34 cites one run number whose every run is current. This run replaces run 148 for C34 (runs `run-148-tree` and `run-148-tree-depth` are marked superseded). The provider change, the new case and the repository checks were written by a helper session briefed by Argo and reviewed by Argo (`helper`); this run and record are Argo's (`self`).

**`tree`** (17 cases; job `1e64acbf81a843e0b35ff85d359c2c23`; claims C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1293440 / 111456 |
| `design_floor_two` | no-violation | no-violation | 1293440 / 111456 |
| `reach_delivered` | violation | violation of NeverDelivered | 4267 / 1679 |
| `reach_delivered_floor_two` | violation | violation of NeverDelivered | 17853 / 4830 |
| `unreach_delivered_kid_never_passes` | no-violation | no-violation | 475808 / 49536 |
| `unreach_delivered_floor_two_kid_never_passes` | no-violation | no-violation | 475808 / 49536 |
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

**`tree-depth`** (5 cases; job `deeb0c1757984c92af4f3cb93b18b8ff`; claims C34)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 22904 / 2808 |
| `mutant_direct_child_count` | violation | violation of DeliveryMatches | 1205 / 447 |
| `mutant_grandchild_edit_keeps_confirmation` | violation | violation of ConfirmationMatches | 157 / 111 |
| `reach_delivered_soft_middle` | violation | violation of NeverDeliveredSoftMiddle | 2265 / 695 |
| `unreach_delivered_soft_middle_never_confirmed` | no-violation | no-violation | 17288 / 2160 |
