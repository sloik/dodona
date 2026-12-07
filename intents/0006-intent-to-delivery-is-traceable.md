---
id: "0006"
title: The path from an intent to what was delivered can be traced and scored
owner: project owner
worker: the agents building dodona
parent: "0001"
touches:
  - MODEL.md
  - spec/
criteria: [{"id": "1", "words": "Intent status, gates, assurance and amendments are modelled, with a planted defect for each rule", "gate": "hard", "checked_by": "Runs 9, 26 and 27 in spec/CLAIMS.md record bounded checks and planted defects for C23 through C27. Both kernels exercise varying sample counts and agreement and report collisions in native status and run. Reporting before real implementation work remains unverified."}, {"id": "2", "words": "A self-granted exception is always shown first and never counts where an independent approver is required", "gate": "hard", "checked_by": "Run 9 in spec/CLAIMS.md checked self-grant grading and the separation floor in C33. Both kernels sample C32 and show self-graded grants first, with each record showing whether it counts. The named sample reruns the two status fixtures and the authored gate case under both kernels, then checks the exact mutation witnesses for all three.", "checks": ["conformance/project/self-grant-evidence.test.js*"]}, {"id": "3", "words": "The intent and amendment formats have schemas", "gate": "hard", "checks": ["conformance/project/intent-schema.test.js*"], "checked_by": "The named sample validates the committed intent files and the worked amendment against its own schema and the provider result. Native cases apply supported owner-bound gate and dated schedule changes and preserve applied amendments through the ledger reread. Unjudged amendments still appear as project doubts."}]
---

# 0006. The path from an intent to what was delivered can be traced and scored

For any intent, dodona can show each link from the plain words to the running system, how strong each link is, and every exception that was granted on the way.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | Intent status, gates, assurance and amendments are modelled, with a planted defect for each rule | hard | nothing a kernel reads yet. Runs 9, 26 and 27 in spec/CLAIMS.md record bounded checks and planted defects for C23 through C27. Both kernels exercise varying sample counts and agreement and report collisions in native status and run. Reporting before real implementation work remains unverified. |  |
| 2 | A self-granted exception is always shown first and never counts where an independent approver is required | hard | checks named `conformance/project/self-grant-evidence.test.js*`. Run 9 in spec/CLAIMS.md checked self-grant grading and the separation floor in C33. Both kernels sample C32 and show self-graded grants first, with each record showing whether it counts. The named sample reruns the two status fixtures and the authored gate case under both kernels, then checks the exact mutation witnesses for all three. |  |
| 3 | The intent and amendment formats have schemas | hard | checks named `conformance/project/intent-schema.test.js*`. The named sample validates the committed intent files and the worked amendment against its own schema and the provider result. Native cases apply supported owner-bound gate and dated schedule changes and preserve applied amendments through the ledger reread. Unjudged amendments still appear as project doubts. |  |
<!-- end of criteria -->
