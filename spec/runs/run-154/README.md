# Run 154 — every retained state again, after the kernel and intent models changed

2026-12-18. The same comparison as runs 142 to 150, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 150's provenance). It was rerun by a helper session Argo started and briefed (`helper`), because run 153 replaced run 141, which run 150 needs. No kernel source changed since run 150. Each kernel's `defects.json` changed, but none of the ten listed defects did. Run 153's jobs wrote both dump models' states again from the changed models, with the same digests as the retained dumps.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 150:
- **first kernel:** 15,104, 34,064, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.22.1, and the checker on Python 3.12.3. The record is in [`runs/run-154`](every-state/complete.txt).
