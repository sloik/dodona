# Run 8: every model, through the provider

2026-11-18. [CI run 44201829244](https://github.com/sloik/dodona/actions/runs/44201829244) on commit `216076c`. The first run in which dodona's own provider described the checks: 94 cases of the nine models as one job on the shared queue, which completed; 94 matched. The executor measured the checker it ran, and it is byte for byte the upstream release 1.7.4. The verdicts were written to a ledger by the seed kernel, which then reported the status of this project: `draft` for every intent and `unknown` for the project, because nothing is confirmed and the tools were not pinned when it ran. The four models below had no completed run before this one. Outputs: [runs/run-8/](./).

**`assurance`** (8 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 24,696 / 12,348 |
| `reach_proven` | violation | violation of NeverProven |  |
| `reach_shown` | violation | violation of NeverShown |  |
| `mutant_average` | violation | violation of WeakestLink |  |
| `mutant_ignore_unreported` | violation | violation of WeakestLink |  |
| `mutant_unknown_defect_counts` | violation | violation of NonVacuitySound |  |
| `mutant_empty_is_shown` | violation | violation of NonVacuitySound |  |
| `mutant_always_nothing` | violation | violation of NotUnderstated |  |

**`attempts`** (11 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1,236 / 516 |
| `design_claims_self` | no-violation | no-violation | 1,236 / 516 |
| `reach_agreed` | violation | violation of NeverAgreed | 5 / 5 |
| `reach_shopped` | violation | violation of NeverShopped | 12 / 12 |
| `reach_retried_across_change` | violation | violation of NeverRetriedAcrossChange | 64 / 47 |
| `mutant_latest_only` | violation | violation of WorstCounts | 12 / 12 |
| `mutant_open_ignored` | violation | violation of WorstCounts | 11 / 11 |
| `mutant_flag_does_not_cap` | violation | violation of ShoppingIsCapped | 12 / 12 |
| `mutant_flag_missed` | violation | violation of ShoppingIsCapped | 12 / 12 |
| `mutant_cap_raises` | violation | violation of ShoppingIsCapped | 12 / 12 |
| `mutant_change_hides_history` | violation | violation of HistoryIsKept | 7 / 7 |

**`decisions`** (6 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 704 / 108 |
| `reach_flagged` | violation | violation of NeverFlagged | 9 / 9 |
| `mutant_identities_without_names` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_gone_is_not_flagged` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_refresh_on_edit` | violation | violation of FlagIsExact | 9 / 9 |
| `mutant_first_name_only` | violation | violation of FlagIsExact | 10 / 10 |

**`liveness`** (5 cases)

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 606 / 260 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 570 / 260 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 564 / 260 |
| `mutant_no_resubmit_after_error` | temporal-violation | temporal violation | 576 / 260 |
| `mutant_resubmits_unsupported` | temporal-violation | temporal violation | 651 / 260 |
