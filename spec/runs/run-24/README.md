# Run 24 — planner artifact observations at eight steps

On 2026-11-27, all 26 planner cases matched with TLC 1.7.4 and one worker. The 12 design searches completed with zero queued states at depth nine, counting the initial state. They cover both dependency shapes and all initial-action partitions for both granularities. Earlier combined searches stopped when their workspace ran out of disk.

The wrong-key mutation ran a test on artifact 1 after a build with the current compiler had produced artifact 2. It violated `TestUsesCurrentArtifact` at native exit 12. The unmutated competing-artifact case used artifact 2 in the corresponding four-step trace. A separate trace reached eight actions. The plan-nothing plant violated `PlanComplete` in its initial state at native exit 12, as graded by the project's existing classifier. These are self results. [Saved outputs](planner/).
