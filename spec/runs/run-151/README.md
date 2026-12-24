# Run 151 — attempts and platforms after decision 0059

2026-12-16. Two jobs on the shared Oracle queue, one per model, sent from the owner's development machine by `tools/check_models.py --batch --only <model>` through the stage-0 host from branch `argo/306-planted-defects`; each completed and listed every case sent, and every case matched: 41 cases, none new. Under decision 0059 three existing planted defects now name the check whose constants they run under: `attempts/mutant_cap_raises` names `design_claims_self`, `platforms/mutant_always_stand_in` names `design_stand_in_forbidden`, and `platforms/mutant_stand_in_unclaimed` names `design_not_claimed`, each of which had no planted defect (issue 306). This run replaces run 148 for C35 and C15 (runs `run-148-attempts` and `run-148-platforms` are marked superseded). The `for` entries were written by a helper session briefed by Argo and reviewed by Argo (`helper`); this run and record are Argo's (`self`).

**`attempts`** (23 cases; job `141edc1f04344ac1879a1b3b4b8af220`; claims C35)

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

**`platforms`** (18 cases; job `256a830c0e7b49c0b31e9ec48a7bfe0d`; claims C15)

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
