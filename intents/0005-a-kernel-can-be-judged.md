---
id: "0005"
title: A kernel can be judged by something that is not a kernel
owner: project owner
worker: the agents building dodona
parent: "0001"
touches:
  - conformance/
criteria: [{"id": "1", "words": "Every modelled defect has a scenario that a kernel repeating it fails", "gate": "hard", "checked_by": "The conformance index names scenario mappings and outstanding model cases. See intents/README.md for the coverage limit."}, {"id": "2", "words": "A deliberately misbehaving provider exists and every case ends in error", "gate": "hard", "checked_by": "Both native kernels and the reference host matched all applicable session and checker cases at main 1f9a80b. See intents/README.md for the controls and Windows exclusions."}, {"id": "3", "words": "Kernels with known defects are rejected by the kit, and the fraction is reported", "gate": "hard", "checked_by": "On main 1f9a80b the kit rejected 282 of 282 Rust plants and 326 of 326 JavaScript plants across 16 completed shards."}]
---

# 0005. A kernel can be judged by something that is not a kernel

Before any kernel exists, there is a body of scenarios that says what a correct one must do, written without reference to any implementation.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | Every modelled defect has a scenario that a kernel repeating it fails | hard | nothing a kernel reads yet. The conformance index names scenario mappings and outstanding model cases. See intents/README.md for the coverage limit. |  |
| 2 | A deliberately misbehaving provider exists and every case ends in error | hard | nothing a kernel reads yet. Both native kernels and the reference host matched all applicable session and checker cases at main 1f9a80b. See intents/README.md for the controls and Windows exclusions. |  |
| 3 | Kernels with known defects are rejected by the kit, and the fraction is reported | hard | nothing a kernel reads yet. On main 1f9a80b the kit rejected 282 of 282 Rust plants and 326 of 326 JavaScript plants across 16 completed shards. |  |
<!-- end of criteria -->
