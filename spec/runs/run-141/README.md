# Run 141 — the kernel and intent models with planted defects of C5 and C28

2026-12-12. Two jobs on the shared Oracle queue, sent from the owner's development machine by `tools/check_models.py --batch --only <model>` through the stage-0 host; each completed and listed every case sent, and every case matched. The new `unreach_` cases are planted defects of the reachability cases `reach_reuse` (C5) and `reach_delivered_by_amendment` (C28): variants in which the behaviour cannot happen, so each must search its whole bounded space with no violation. `reach_reuse` and its defect use the model's small instance. Three earlier jobs ended `resource_exhausted` (workspace output limit) and are not evidence: `101d76408a4a4dabbfe10365284fe8c5` (both models), `fd66e8b1d8e847799689c88c2aaa66ce` (kernel), `d3f5041cd5404deab926ba94cc7a386c` (the C5 defect on the main instance). Run from a development machine, not CI. Outputs: [runs/run-141/](./).

**`kernel`** (15 cases; job `50e55272d836430a88ce7bc199a3754a`, commit `525b800c`)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 27,385,032 / 3,575,936 |
| `design_three_hashes` | no-violation | no-violation | 1,660,815 / 202,428 |
| `design_flaky` | no-violation | no-violation | 315,212 / 38,704 |
| `reach_pass` | violation | violation of NeverPassed | 68 / 37 |
| `reach_fail` | violation | violation of NeverFailed | 88 / 47 |
| `reach_reuse` | violation | violation of NeverReusedAfterChange | 158 / 66 |
| `reach_conflict` | violation | violation of NeverConflict | 274 / 134 |
| `mutant_key_omits_tool` | violation | violation of Sound | 230 / 120 |
| `mutant_complete_with_current_key` | violation | violation of Sound | 223 / 117 |
| `mutant_complete_with_current_key_consistent` | violation | violation of Consistent | 2,904 / 1,190 |
| `mutant_unavailable_is_pass` | violation | violation of Provenance | 61 / 33 |
| `mutant_pass_outranks_fail` | violation | violation of NoPassOverFail | 274 / 134 |
| `assumption_undeclared_dep` | violation | violation of Sound | 266 / 140 |
| `assumption_flaky_provider` | violation | violation of Sound | 33 / 16 |
| `unreach_reuse_rerun_after_change` | no-violation | no-violation | 30,296 / 4,240 |

**`intent`** (19 cases; job `77ec558389b442c2ab96c9fb2283a017`, commit `418d1865`)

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
| `unreach_delivered_by_amendment_never_applies` | no-violation | no-violation | 48,518,596 / 2,959,740 |
