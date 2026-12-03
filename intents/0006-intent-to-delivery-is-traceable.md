---
id: "0006"
title: The path from an intent to what was delivered can be traced and scored
owner: project owner
worker: the agents building dodona
parent: "0001"
touches:
  - MODEL.md
  - spec/
criteria: [{"id": "1", "words": "Intent status, gates, assurance and amendments are modelled, with a planted defect for each rule", "gate": "hard", "checked_by": "Runs 9, 26 and 27 in spec/CLAIMS.md record bounded checks and planted defects for C23 through C27. Native conformance for varying samples and collisions remains open."}, {"id": "2", "words": "A self-granted exception is always shown first and never counts where an independent approver is required", "gate": "hard", "checked_by": "Run 9 in spec/CLAIMS.md checked self-grant grading and the separation floor in C33. Both kernels sample C32 and show self-graded grants first, with each record showing whether it counts."}, {"id": "3", "words": "The intent and amendment formats have schemas", "gate": "hard", "checked_by": "The pinned check validates the decoded project intent files and the worked amendment against its own schema and the provider result. Native application of authored amendment deltas remains unshown."}]
---

# 0006. The path from an intent to what was delivered can be traced and scored

For any intent, dodona can show each link from the plain words to the running system, how strong each link is, and every exception that was granted on the way.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | Intent status, gates, assurance and amendments are modelled, with a planted defect for each rule | hard | nothing a kernel reads yet. Runs 9, 26 and 27 in spec/CLAIMS.md record bounded checks and planted defects for C23 through C27. Native conformance for varying samples and collisions remains open. |  |
| 2 | A self-granted exception is always shown first and never counts where an independent approver is required | hard | nothing a kernel reads yet. Run 9 in spec/CLAIMS.md checked self-grant grading and the separation floor in C33. Both kernels sample C32 and show self-graded grants first, with each record showing whether it counts. |  |
| 3 | The intent and amendment formats have schemas | hard | nothing a kernel reads yet. The pinned check validates the decoded project intent files and the worked amendment against its own schema and the provider result. Native application of authored amendment deltas remains unshown. |  |
<!-- end of criteria -->
