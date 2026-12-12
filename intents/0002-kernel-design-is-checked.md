---
id: "0002"
title: The kernel's rules are checked before any kernel is written
owner: project owner
worker: the agents building dodona
parent: "0001"
touches:
  - spec/
criteria: [{"id": "1", "words": "Every claim in spec/CLAIMS.md has a model or scenario", "gate": "hard", "checks": ["conformance/project/claim-coverage.test.js*", "out/claim-coverage/conformance/project/claim-coverage.test.js*"], "checked_by": "The staged claim inventory resolves each row to its model property or named scenario", "scopes": {"dodona-claim-coverage": ["conformance/project/claim-coverage.test.js*"], "dodona-trace-claim-coverage": ["out/claim-coverage/conformance/project/claim-coverage.test.js*"], "dodona": ["out/claim-coverage/conformance/project/claim-coverage.test.js*"]}}, {"id": "2", "words": "Every modelled claim has a planted defect that is caught", "gate": "hard", "checks": ["*/mutant_*", "*/assumption_*", "*/unreach_*", "planner/file_costs_reruns", "conformance/project/claim-defects.test.js*", "out/claim-coverage/conformance/project/claim-defects.test.js*"], "checked_by": "Every planted-defect case of every model, as obligations of the model-checker provider, and the staged claim inventory, which names for each modelled claim a planted-defect case of its own property", "scopes": {"dodona-claim-coverage": ["conformance/project/claim-defects.test.js*"], "dodona-trace-claim-coverage": ["out/claim-coverage/conformance/project/claim-defects.test.js*"], "dodona": ["*/mutant_*", "*/assumption_*", "*/unreach_*", "planner/file_costs_reruns", "out/claim-coverage/conformance/project/claim-defects.test.js*"]}}, {"id": "3", "words": "Every modelled claim has a completed, recorded run", "gate": "hard", "checks": ["*/design*", "*/reach_*", "executor-boundary/restart_design", "intent/floor_blocks_weak_grantor"], "checked_by": "Every design case of every model, as obligations of the model-checker provider"}]
---

# 0002. The kernel's rules are checked before any kernel is written

The rules that decide what counts as shown must themselves be shown to be sound, and each check must be seen to fail when the rule is broken.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | Every claim in spec/CLAIMS.md has a model or scenario | hard | checks named `conformance/project/claim-coverage.test.js*`, `out/claim-coverage/conformance/project/claim-coverage.test.js*`; in project `dodona`: `out/claim-coverage/conformance/project/claim-coverage.test.js*`; in project `dodona-claim-coverage`: `conformance/project/claim-coverage.test.js*`; in project `dodona-trace-claim-coverage`: `out/claim-coverage/conformance/project/claim-coverage.test.js*`. The staged claim inventory resolves each row to its model property or named scenario |  |
| 2 | Every modelled claim has a planted defect that is caught | hard | checks named `*/mutant_*`, `*/assumption_*`, `*/unreach_*`, `planner/file_costs_reruns`, `conformance/project/claim-defects.test.js*`, `out/claim-coverage/conformance/project/claim-defects.test.js*`; in project `dodona`: `*/mutant_*`, `*/assumption_*`, `*/unreach_*`, `planner/file_costs_reruns`, `out/claim-coverage/conformance/project/claim-defects.test.js*`; in project `dodona-claim-coverage`: `conformance/project/claim-defects.test.js*`; in project `dodona-trace-claim-coverage`: `out/claim-coverage/conformance/project/claim-defects.test.js*`. Every planted-defect case of every model, as obligations of the model-checker provider, and the staged claim inventory, which names for each modelled claim a planted-defect case of its own property |  |
| 3 | Every modelled claim has a completed, recorded run | hard | checks named `*/design*`, `*/reach_*`, `executor-boundary/restart_design`, `intent/floor_blocks_weak_grantor`. Every design case of every model, as obligations of the model-checker provider |  |
<!-- end of criteria -->
