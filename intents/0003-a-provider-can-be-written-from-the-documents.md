---
id: "0003"
title: Someone outside can write a provider from the documents alone
owner: project owner
worker: the agents building dodona
parent: "0001"
touches:
  - protocol/
criteria: [{"id": "1", "words": "Every message of every capability has a schema and a worked example", "gate": "hard", "checked_by": "The counted check binds the guide and schemas to the result from pinned validation of each message form.", "checks": ["conformance/project/provider-wire-examples.test.js*", "out/provider-guide/conformance/project/provider-wire-examples.test.js*"], "scopes": {"dodona-provider-guide": ["conformance/project/provider-wire-examples.test.js*"], "dodona-trace-provider-guide": ["out/provider-guide/conformance/project/provider-wire-examples.test.js*"], "dodona": ["out/provider-guide/conformance/project/provider-wire-examples.test.js*"]}}, {"id": "2", "words": "The configuration, the lock and policy each have a reference", "gate": "hard", "checked_by": "The counted check reads the reference table in the guide and the named configuration, lock and policy files.", "checks": ["conformance/project/provider-references.test.js*", "out/provider-guide/conformance/project/provider-references.test.js*"], "scopes": {"dodona-provider-guide": ["conformance/project/provider-references.test.js*"], "dodona-trace-provider-guide": ["out/provider-guide/conformance/project/provider-references.test.js*"], "dodona": ["out/provider-guide/conformance/project/provider-references.test.js*"]}}, {"id": "3", "words": "An agent with no other context writes a working provider for a tool the authors did not choose", "gate": "deferred", "checked_by": "Not yet covered; needs a kernel", "condition": "an agent given only the documents in protocol/ and docs/ writes a provider for a tool the authors did not choose, and the provider passes the conformance kit", "limit_days": 90}]
---

# 0003. Someone outside can write a provider from the documents alone

A person or agent who has never spoken to the authors can plug in their own decision format, checker or compiler using only what is in the repository.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | Every message of every capability has a schema and a worked example | hard | checks named `conformance/project/provider-wire-examples.test.js*`, `out/provider-guide/conformance/project/provider-wire-examples.test.js*`; in project `dodona`: `out/provider-guide/conformance/project/provider-wire-examples.test.js*`; in project `dodona-provider-guide`: `conformance/project/provider-wire-examples.test.js*`; in project `dodona-trace-provider-guide`: `out/provider-guide/conformance/project/provider-wire-examples.test.js*`. The counted check binds the guide and schemas to the result from pinned validation of each message form. |  |
| 2 | The configuration, the lock and policy each have a reference | hard | checks named `conformance/project/provider-references.test.js*`, `out/provider-guide/conformance/project/provider-references.test.js*`; in project `dodona`: `out/provider-guide/conformance/project/provider-references.test.js*`; in project `dodona-provider-guide`: `conformance/project/provider-references.test.js*`; in project `dodona-trace-provider-guide`: `out/provider-guide/conformance/project/provider-references.test.js*`. The counted check reads the reference table in the guide and the named configuration, lock and policy files. |  |
| 3 | An agent with no other context writes a working provider for a tool the authors did not choose | deferred | nothing a kernel reads yet. Not yet covered; needs a kernel | within 90 days of delivery: an agent given only the documents in protocol/ and docs/ writes a provider for a tool the authors did not choose, and the provider passes the conformance kit |
<!-- end of criteria -->
