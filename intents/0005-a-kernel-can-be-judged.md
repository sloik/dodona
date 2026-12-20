---
id: "0005"
title: A kernel can be judged by something that is not a kernel
owner: project owner
worker: the agents building dodona
parent: "0001"
touches:
  - conformance/
criteria: [{"id": "1", "words": "Every modelled defect has a scenario that a kernel repeating it fails", "gate": "hard", "checked_by": "Each modeled defect must have a current named native catch in both kernels. See intents/README.md", "checks": ["conformance/project/model-witnesses.test.js*", "out/mutation-evidence/conformance/project/model-witnesses.test.js*"], "scopes": {"dodona-mutation-evidence": ["conformance/project/model-witnesses.test.js*"], "dodona-trace-mutation-evidence": ["out/mutation-evidence/conformance/project/model-witnesses.test.js*"], "dodona": ["out/mutation-evidence/conformance/project/model-witnesses.test.js*"]}}, {"id": "2", "words": "A deliberately misbehaving provider exists, and every case ends with its declared outcome: each fault in a refusal or an error, each control completing", "gate": "hard", "checked_by": "Each applicable misbehaving provider case must give its declared refusal or error. The controls must also complete. See intents/README.md", "checks": ["conformance/project/provider-outcomes.test.js*", "out/mutation-evidence/conformance/project/provider-outcomes.test.js*"], "scopes": {"dodona-mutation-evidence": ["conformance/project/provider-outcomes.test.js*"], "dodona-trace-mutation-evidence": ["out/mutation-evidence/conformance/project/provider-outcomes.test.js*"], "dodona": ["out/mutation-evidence/conformance/project/provider-outcomes.test.js*"]}}, {"id": "3", "words": "Every planted defect in each kernel is caught, each kit defect by the kit and each unit defect by the unit test it names, and the fraction is reported", "gate": "hard", "checked_by": "Current mutation receipts are compared with the checked source and exact shard logs. See intents/README.md", "checks": ["conformance/project/mutation-receipt.test.js*", "out/mutation-evidence/conformance/project/mutation-receipt.test.js*"], "scopes": {"dodona-mutation-evidence": ["conformance/project/mutation-receipt.test.js*"], "dodona-trace-mutation-evidence": ["out/mutation-evidence/conformance/project/mutation-receipt.test.js*"], "dodona": ["out/mutation-evidence/conformance/project/mutation-receipt.test.js*"]}}]
---

# 0005. A kernel can be judged by something that is not a kernel

Before any kernel exists, there is a body of scenarios that says what a correct one must do, written without reference to any implementation.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | Every modelled defect has a scenario that a kernel repeating it fails | hard | checks named `conformance/project/model-witnesses.test.js*`, `out/mutation-evidence/conformance/project/model-witnesses.test.js*`; in project `dodona`: `out/mutation-evidence/conformance/project/model-witnesses.test.js*`; in project `dodona-mutation-evidence`: `conformance/project/model-witnesses.test.js*`; in project `dodona-trace-mutation-evidence`: `out/mutation-evidence/conformance/project/model-witnesses.test.js*`. Each modeled defect must have a current named native catch in both kernels. See intents/README.md |  |
| 2 | A deliberately misbehaving provider exists, and every case ends with its declared outcome: each fault in a refusal or an error, each control completing | hard | checks named `conformance/project/provider-outcomes.test.js*`, `out/mutation-evidence/conformance/project/provider-outcomes.test.js*`; in project `dodona`: `out/mutation-evidence/conformance/project/provider-outcomes.test.js*`; in project `dodona-mutation-evidence`: `conformance/project/provider-outcomes.test.js*`; in project `dodona-trace-mutation-evidence`: `out/mutation-evidence/conformance/project/provider-outcomes.test.js*`. Each applicable misbehaving provider case must give its declared refusal or error. The controls must also complete. See intents/README.md |  |
| 3 | Every planted defect in each kernel is caught, each kit defect by the kit and each unit defect by the unit test it names, and the fraction is reported | hard | checks named `conformance/project/mutation-receipt.test.js*`, `out/mutation-evidence/conformance/project/mutation-receipt.test.js*`; in project `dodona`: `out/mutation-evidence/conformance/project/mutation-receipt.test.js*`; in project `dodona-mutation-evidence`: `conformance/project/mutation-receipt.test.js*`; in project `dodona-trace-mutation-evidence`: `out/mutation-evidence/conformance/project/mutation-receipt.test.js*`. Current mutation receipts are compared with the checked source and exact shard logs. See intents/README.md |  |
<!-- end of criteria -->
