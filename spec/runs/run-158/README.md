# Run 158 — every retained state again, after a failed deferred check fails the project

2026-12-23. The same comparison as runs 142 to 157, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 157's provenance), rerun by Argo (`self`) after `kernel/src/status.rs` and `kernel2/status.js` gained rows 1 and 10 of [decision 0050](../../../decisions/0050-which-text-governs-where-the-normative-texts-disagree.md). Row 1 is about a project's status and row 10 about the schedule of a deferred criterion. The dump models have no project and no schedule, so this run does not judge the two rows. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 157: `kernel/src/status.rs`, `kernel2/status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v26.10.0, and the checker on Python 3.15.2. The record is in [`runs/run-158`](every-state/complete.txt).
