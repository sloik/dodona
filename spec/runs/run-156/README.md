# Run 156 — every retained state again, after the wide-object timing tests learned to judge growth

2026-12-19. The same comparison as runs 142 to 155, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 155's provenance), rerun by Muse (`self`) after issue 256 made the wide-object timing tests in `kernel/src/json.rs` and `kernel/src/jsonread.rs` judge growth against an eighth-size read, and `kernel/defects.json` gained the two issue-210 searches as `unit_defects`; no parser behaviour changed, and none of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 155:
- **first kernel:** 15,104, 34,064, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.22.1, and the checker on Python 3.12.3. The record is in [`runs/run-156`](every-state/complete.txt).
