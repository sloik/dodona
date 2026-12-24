# Run 159 — every retained state again, after a floor left out of a policy gets the default decision 0050 gives it

2026-12-23. The same comparison as runs 142 to 158, on the same retained dumps (Model checks run 49077509117; member digests verified against run 158's provenance), rerun by Argo (`self`) after both kernels gained row 6 of [decision 0050](../../../decisions/0050-which-text-governs-where-the-normative-texts-disagree.md): a floor that policy leaves out is `helper` for `confirm-baseline` and `close-deferred`, `apart` for `grant-amendment` and `change-policy`, and `self` for `match-check`. The intent model has one floor, for exceptions, and its settings state it. The evidence model has none. So no default is used here and this run does not judge them; the kit's scenarios and status cases do. It shows that what the models do cover has not changed. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, by this many differing states:
- **first kernel:** 15,104, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 34,064, 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, these differ from run 158: `kernel/src/acts.rs`, `kernel/src/project_status.rs`, `kernel/src/status.rs`, `kernel2/acts.js`, `kernel2/project-status.js`, `kernel2/status.js`. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v26.10.0, and the checker on Python 3.15.2. The record is in [`runs/run-159`](every-state/complete.txt).
