---
id: "0001"
title: An agent can find out whether what was defined was built and delivered, and how sure that is
owner: project owner
worker: the agents building dodona
parent: ""
touches:
  - everything
criteria: [{"id": "2", "words": "dodona's own repository is judged by a dodona kernel, with every intent here reporting a status both kernels derive identically", "gate": "hard", "checked_by": "Both native kernels derive the exact protected intent inventory from the sealed model ledger. See intents/README.md.", "checks": ["out/self-status/self-status.test.js*"]}, {"id": "3", "words": "A less capable agent, given only dodona's output, correctly reports which criteria of a sample project are not shown", "gate": "deferred", "checked_by": "Output-only sample trials exercised both native reports and the compact reader. The reader lists project-wide intent and criterion pairs, but neither 1B model completed an exact answer. See docs/reviews/2026-12-06-output-only-criteria.md.", "condition": "a sample project with criteria not shown is given to a less capable agent with only dodona's output, and it names exactly those criteria", "limit_days": 90}, {"id": "4", "words": "A project outside this repository is judged with tools chosen by someone else", "gate": "deferred", "checked_by": "Not yet covered", "condition": "someone other than dodona's authors runs dodona on a project of theirs with tools they chose, and its report agrees with what their own checks show", "limit_days": 90}]
---

# 0001. An agent can find out whether what was defined was built and delivered, and how sure that is

An AI agent, possibly not a very capable one, is given work described in plain words. When it says the work is done, nobody should have to take its word for it. dodona is the thing that can be asked instead: it knows what was defined, what has been shown, how strongly, and what is still only claimed.

It must work with whatever decision format, checking tools and compilers a project chooses, on macOS, Linux and Windows, and it must be built using itself.

This intent is delivered only when every child, 0002 to 0006, is delivered. That is not a criterion of its own, because nothing a kernel reads could check it. It is the tree rule every kernel applies (MODEL.md §5): a child that is a draft, uncovered, unguarded or open keeps its parent from being delivered, and the parent counts its children's gates and score. An overdue child is a delivered one, so it does not hold its parent back. The rule is claim C34, judged by the property DeliveryMatches of the tree model, whose planted defect that ignores the child is caught, and by the status scenario in which a grandchild that is still a draft keeps the root open until it is confirmed.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 2 | dodona's own repository is judged by a dodona kernel, with every intent here reporting a status both kernels derive identically | hard | checks named `out/self-status/self-status.test.js*`. Both native kernels derive the exact protected intent inventory from the sealed model ledger. See intents/README.md. |  |
| 3 | A less capable agent, given only dodona's output, correctly reports which criteria of a sample project are not shown | deferred | nothing a kernel reads yet. Output-only sample trials exercised both native reports and the compact reader. The reader lists project-wide intent and criterion pairs, but neither 1B model completed an exact answer. See docs/reviews/2026-12-06-output-only-criteria.md. | within 90 days of delivery: a sample project with criteria not shown is given to a less capable agent with only dodona's output, and it names exactly those criteria |
| 4 | A project outside this repository is judged with tools chosen by someone else | deferred | nothing a kernel reads yet. Not yet covered | within 90 days of delivery: someone other than dodona's authors runs dodona on a project of theirs with tools they chose, and its report agrees with what their own checks show |
<!-- end of criteria -->
