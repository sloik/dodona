# Run 153 — the kernel and intent models after decision 0059

2026-12-18. Two jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --dumps --only <model>` through the stage-0 host from branch `argo/306-intent-kernel-defects` at `9f853ce4`. Each completed and listed every case sent, and every case matched: 40 cases, 6 of them new. These are the nine checks of these two models that had no planted defect (issue 306). Each now has one that names it with `for` and runs under its constants (decision 0059):
- **Re-credited:** in the intent model `mutant_worker_can_amend` names `design_low_floor` and eight mutants name `design_two_criteria`; in the kernel model `mutant_pass_outranks_fail` names `design_flaky`.
- **New mutant:** the kernel model's `mutant_complete_with_current_key_three_hashes` is for `design_three_hashes`.
- **New `unreach_` cases:** one each for the kernel model's `reach_pass`, `reach_fail` and `reach_conflict`, and the intent model's `reach_delivered` and `reach_fulfilled`. In each, the behaviour its reach case shows cannot happen, so it searched its whole bounded space with no violation.

Three things about this run:
- **Two cases are larger than any design.** The two new main-instance kernel defects, which never file a passing (or failing) record, searched 6,078,720 distinct states, more than `design`.
- **The dumps are unchanged.** Each job also wrote its dump model's states (`dump.cfg`), and their SHA-256 match the retained dumps C37 compares against (`23a548fe…`, `cf49fa62…`). The four new `Mutant` values leave the dump models' states unchanged; those dumps are not kept here.
- **What it replaces:** this run replaces run 141 for C1 to C6, C23, C25, C28 to C30 and C33. `run-141-kernel` and `run-141-intent` are marked superseded.

The cases and this run were written and run by a helper session Argo started and briefed (`helper`); nobody else has reviewed them yet.

**`kernel`** (19 cases; job `57cbfa622cc0464a950fc41fc93ea857`; claims C1 to C6)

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
| `mutant_complete_with_current_key_three_hashes` | violation | violation of Sound | 187 / 86 |
| `mutant_unavailable_is_pass` | violation | violation of Provenance | 61 / 33 |
| `mutant_pass_outranks_fail` | violation | violation of NoPassOverFail | 274 / 134 |
| `assumption_undeclared_dep` | violation | violation of Sound | 266 / 140 |
| `assumption_flaky_provider` | violation | violation of Sound | 33 / 16 |
| `unreach_reuse_rerun_after_change` | no-violation | no-violation | 30,296 / 4,240 |
| `unreach_pass_pass_never_filed` | no-violation | no-violation | 50,676,232 / 6,078,720 |
| `unreach_fail_fail_never_filed` | no-violation | no-violation | 50,676,232 / 6,078,720 |
| `unreach_conflict_pass_outranks_fail` | no-violation | no-violation | 315,212 / 38,704 |

**`intent`** (21 cases; job `624b4a09aa384f1a83c15c05b60a144b`; claims C23, C25, C28, C29, C30, C33)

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
| `unreach_delivered_hard_pass_never_seen` | no-violation | no-violation | 48,990,988 / 2,964,114 |
| `unreach_fulfilled_deferred_pass_never_seen` | no-violation | no-violation | 48,990,988 / 2,964,114 |
