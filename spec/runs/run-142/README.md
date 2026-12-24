# Run 142 — every retained state, with the planted defects of C37

2026-12-13. `tools/check_states.py` at `main` `33c556de` (after #262), run on a development machine by Argo (`self`). The states come from the `dodona-kept` artifact of Model checks run 49077509117 (main at `2074b8a6`), the model checker's own dumps: the same 71,744 evidence and 78,894 intent states as runs 139 and 140, with the same digests. The dump models and their settings are unchanged between those commits. Only the kernels ran here, built from the recorded sources.

Both unchanged kernels agreed with the model on every state of both models. Then each defect listed for a model was planted, one at a time, in a fresh copy of its kernel. The unchanged copy was required to agree first, and the defective copy had to disagree on at least one state. All ten did:
- **evidence:** first kernel 15,104 states; second kernel 34,064;
- **intent, in both kernels alike:** 11,349 (draft is delivered), 404 (deferred gate ignored), 34,020 (floor ignored) and 4,860 (a declared claim counted in full).

Like run 140, this binds every kernel source file by its hash, so any later change to a kernel takes C37's support away until the comparison is run again (issue 235's open question). [Comparison record](every-state/).
