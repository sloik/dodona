# Run 157 — every retained state again, after a project's status stopped building a report after every step

2026-12-19. The same comparison as runs 142 to 156, on the same retained dumps (Model checks run 49077509117; archive and member digests verified against run 156's provenance), rerun by Argo (`self`) after `kernel/src/status.rs` gained `status::last`, which applies every step but builds only the final report, and `kernel/src/project_status.rs` used it for a project's status. That call had taken about 100 s on the trace's 1,848 ledger entries, past the trace's 120 s limit; on `5b714966`'s saved request the fixed kernel answers in 1.6 s with byte-identical output. A unit test checks the final report against the report after each step for every step of all 87 kit status cases, and `kernel/defects.json` gained a unit-witnessed planted defect that restores a report after every step. None of the ten listed defects changed.

Both unchanged kernels agreed with the model on every state of both models: 71,744 in the evidence model and 78,894 in the intent model, with 0 differences. All ten listed planted defects were caught, each by the same number of differing states as in runs 142 to 156:
- **first kernel:** 15,104, 34,064, 11,349, 404, 34,020 and 4,860;
- **second kernel:** 11,349, 404, 34,020 and 4,860.

It binds what decision 0058 computes: the 54 files the `states` path depends on, and the ten listed defects by content in `listed_defects`. Of those 54, only `kernel/src/status.rs` and `kernel/src/project_status.rs` differ from run 156. The first kernel was built with the CI-pinned Rust 1.100.0, the second ran on Node v24.22.1, and the checker on Python 3.12.15. The record is in [`runs/run-157`](every-state/complete.txt).
