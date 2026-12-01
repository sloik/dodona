---
id: "0004"
title: The same project gives the same answers on every platform
owner: project owner
worker: the agents building dodona
parent: "0001"
touches:
  - conformance/vectors
  - protocol/
criteria: [{"id": "1", "words": "The canonical encoding and the path check exist as test vectors", "gate": "hard", "checked_by": "Canonical encoding and path vectors in the conformance kit."}, {"id": "2", "words": "The vectors give identical results on macOS and Linux", "gate": "hard", "checked_by": "Both kernels matched 25 encoding and 71 path vectors on macOS and Linux at main 7e16f19. See intents/README.md."}, {"id": "3", "words": "The vectors give identical results on Windows", "gate": "deferred", "checked_by": "Both kernels matched the same vectors on Windows at main 7e16f19. The required post-delivery observation is still pending. See intents/README.md.", "condition": "both kernels run the vectors on Windows and give the same results as on macOS and Linux", "limit_days": 30}]
---

# 0004. The same project gives the same answers on every platform

What is set up on one operating system gives the same results on another: macOS first, then Linux, then Windows.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | The canonical encoding and the path check exist as test vectors | hard | nothing a kernel reads yet. Canonical encoding and path vectors in the conformance kit. |  |
| 2 | The vectors give identical results on macOS and Linux | hard | nothing a kernel reads yet. Both kernels matched 25 encoding and 71 path vectors on macOS and Linux at main 7e16f19. See intents/README.md. |  |
| 3 | The vectors give identical results on Windows | deferred | nothing a kernel reads yet. Both kernels matched the same vectors on Windows at main 7e16f19. The required post-delivery observation is still pending. See intents/README.md. | within 30 days of delivery: both kernels run the vectors on Windows and give the same results as on macOS and Linux |
<!-- end of criteria -->
