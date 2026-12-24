# Run 4: `intent/IntentGates.tla` as rewritten, 2026-11-17

Checker: TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802), one worker. Model files (SHA-256): `IntentGates.tla` `5896839e889b178ed042599f8b2a7bf2f790dcc2f897832bd5f6c844b30dd166`, `MC.tla` `54684b83b7db18a142623ec57e894d8caea05181c6958966161d5a4dc064f266`.

All 17 cases matched: 4 searches completed with no violation, 3 behaviours were shown reachable, and each of the 10 planted defects was caught by the property aimed at it.

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design_three_criteria` | no violation | no violation, search complete | 22,134,628 / 1,494,450 |
| `design_two_criteria` | no violation | no violation, search complete | 12,170,818 / 969,246 |
| `design_low_floor` | no violation | no violation, search complete | 14,153,698 / 1,018,818 |
| `floor_blocks_weak_grantor` | no violation | no violation, search complete | 15,997,906 / 1,122,660 |
| `reach_delivered` | `NeverDelivered` violated | violated | 237 / 137 |
| `reach_fulfilled` | `NeverFulfilled` violated | violated | 4,617 / 1,255 |
| `reach_delivered_by_amendment` | `NeverDeliveredByAmendment` violated | violated | 297 / 169 |
| `mutant_worker_can_amend` | `OnlyOwnerAmends` violated | violated | 59 / 39 |
| `mutant_worker_keeps_level` | `WorkerIsSelf` violated | violated | 59 / 39 |
| `mutant_below_floor_counts` | `FloorHolds` violated | violated | 55 / 35 |
| `mutant_missing_is_apart` | `DefaultIsLowest` violated | violated | 79 / 59 |
| `mutant_hide_level` | `LevelShown` violated | violated | 55 / 35 |
| `mutant_edit_keeps_confirmation` | `GateProvenance` violated | violated | 51 / 35 |
| `mutant_draft_delivers` | `DeliveredConfirmed` violated | violated | 2 / 2 |
| `mutant_unguarded_delivers` | `DeliveredGuarded` violated | violated | 56 / 36 |
| `mutant_delivered_ignores_unknown` | `DeliveredSound` violated | violated | 6 / 6 |
| `mutant_deferred_as_passed` | `FulfilledSound` violated | violated | 15 / 13 |

This model is narrow, as said above. "Checked" here means these rules hold in a small model that takes a recorded separation level as given; whether a recorded level is true is outside it.
