# Run 138 — durable executor recovery after one restart

All 25 configurations matched. The existing 17 executor-boundary cases returned the expected outcomes again. The restart design completed at native exit 0 with 36 states generated, 28 distinct states and maximum depth nine. No states remained on the queue.

Three kernel defect configurations and one executor assumption control returned native exit 12 at their named invariants. The executor control has the same key and handle after restart and records two physical starts. The three reachability configurations each returned native exit 12 at their completion witness. The settled handle is the original handle in all three traces.

This self check used TLC 1.7.4 with one worker. It checks the bounded model. [Cases](../../executor-boundary/expected.json) · [Recorded outputs](executor-boundary/).
