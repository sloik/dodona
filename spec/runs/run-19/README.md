# Run 19 — optional batch wait floor

On 2026-11-26 both kernels agreed on all 71,744 evidence states and 78,894 intent states after the batch wait change. This self comparison used the same retained dumps as Run 18. [Comparison record](every-state/).

The prior successful collection took 39 minutes and 24 seconds. The previous native wait for a batch with a 30-minute maximum individual limit was 31 minutes. The JavaScript control reproduced that shorter wait. Removing the new floor from the Rust scheduler reproduced it in the Rust control. The repository check also failed on the old reference. The revised implementations apply a longer floor and preserve the original wait when the floor is shorter. The controls keep the day limit when a run states no limit. [Prior collection](https://github.com/sloik/dodona/actions/runs/45819303936/job/139916265665).

The Python reference and both kernels matched all 108 project-run cases, with zero skips and zero unfinished. The original implementations accepted five invalid floor requests. All three revised commands refused them before sending a provider request or starting an executor.
