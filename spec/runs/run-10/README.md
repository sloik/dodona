# Run 10: the repaired liveness model

2026-11-18. Job `acb93c9df63b43d7b29da7f4908c8d4e` on the shared Oracle queue, sent from branch `model-repairs` by `tools/check_models.py --batch --only liveness`: 7 cases in one job, which completed and listed every case sent; every one matched. The checker was measured as tla2tools 1.7.4. It replaces run 9 for this model, which ran before liveness gained `AnswerIsRight`. Outputs: [runs/run-10/](./).

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no-violation | no-violation | 1,026 / 430 |
| `reach_unsupported` | violation | violation of NeverUnsupported | 17 / 15 |
| `mutant_no_resubmit_after_unavailable` | temporal-violation | temporal violation | 954 / 430 |
| `mutant_no_resubmit_after_loss` | temporal-violation | temporal violation | 942 / 430 |
| `mutant_no_resubmit_after_error` | temporal-violation | temporal violation | 966 / 430 |
| `mutant_resubmits_unsupported` | temporal-violation | temporal violation | 1,071 / 430 |
| `mutant_gives_up_on_error` | violation | violation of AnswerIsRight | 32 / 28 |
