# Can dodona detect an incorrect delivery?

Design review of `33c556de`, 2026-12-13. Grade **self**. [Issue #267](https://github.com/sloik/dodona/issues/267) tracks the experiments. None was run for this review. The [intents](../../intents/README.md) remain the source of criteria. A change of direction needs a proposed [decision](../../decisions/README.md).

## Start with the order that never settles

In the [checkout trial](../../examples/checkout-retry/README.md), two revisions charged once. With the same seven events and normal defaults, one settled the order and the other left it pending. The model inputs had stayed the same. Reusing the model result answered a question about the model. The customer still needed to know whether the order settled.

Start with [trace conformance #269](https://github.com/sloik/dodona/issues/269). Give the specification and implementation the same events. Define the allowed observations and the point by which settlement is required before comparing them. Report the first observation outside that set, the two identities and enough inputs to replay it. A partial trace cannot establish a missed deadline. Repeat with settlement disabled on both sides to check the comparison itself. Agreement on these traces is sampled evidence.

Then try [an outside project #270](https://github.com/sloik/dodona/issues/270). Let its owner choose the tools and state the outcomes before seeing either kernel's answer. The checkout example is a rehearsal. It cannot satisfy the outside-project criterion by itself.

## Separate agreement from correctness

Both kernels and the kit allowed a failed deferred check alongside a passing inner project result. [Decision 0050, row 1](../../decisions/0050-which-text-governs-where-the-normative-texts-disagree.md) describes the disagreement with the intended rule. [Issue #238](https://github.com/sloik/dodona/issues/238) tracks the change. The native command can separately withhold a pass because of project doubts. Keep both observations in the trial.

For each goal, ask a purpose reviewer which outcomes the words exclude. Ask a checks reviewer for a concrete change that would produce one of those outcomes and which check would catch it. Keep the original words, unresolved ambiguities, exclusions and any outcome a revised baseline would newly admit. See [the confirmation proposal](../../decisions/0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md) and [#178](https://github.com/sloik/dodona/issues/178).

## Run one change at a time

Begin with a known-good delivery and retain its report. Restore it between changes. These are proposed observations for an independent evaluator. Record missing capabilities and unresolved rulings explicitly.

| Change | What to look for |
|---|---|
| Leave a paid order pending beyond the agreed bound | A replayable difference from the specification |
| Remove settlement from the specification | The original goal still demands settlement and loses coverage |
| Let the test pass without exercising settlement | A planted settlement defect survives the test |
| Edit a dependency | The old result stops counting for the affected check |
| Replace a pinned tool | A mismatch is refused or a newly locked tool requires fresh evidence |
| Delete a criterion | The former confirmation cannot cover the changed baseline |
| Lower a policy floor | The difference from protected policy is visible |
| Give two platforms opposite verdicts | The disagreement is visible even with different native builds |
| Deliver different bytes | The checked artifact cannot establish the identity of the delivered one |
| Withhold a required observation | The gate stays open and becomes overdue after its limit |

Record the expected delivery decision separately from the signal in each row. A visible difference may be permitted by policy. Count incorrect approvals, incorrect refusals, unknown answers and unrun cases separately. Publish revisions, bounds, inputs, durations and which checks ran again. Keep unsupported cases visible.

Give a fresh reader only the output. Score the exact set of unshown intent and criterion pairs, including repeated criterion IDs across intents. Include an inner pass with outstanding doubts. The [native schema](../../protocol/project-status.schema.json) gives the final answer in `project_status`. Compare a short decision, a blocker explanation and the full report derived from that same answer. Record omissions and invented blockers separately from kernel errors.

## Test three assumptions before changing the architecture

1. **Can two executions be compared?** [Trial #268](https://github.com/sloik/dodona/issues/268) varies native tool digests under one lock. [0006](../../decisions/0006-evidence-key-and-trusted-base.md) includes tool digests in the core key and [0008](../../decisions/0008-reproducibility-levels.md) compares equal keys. If the records cannot meet, explore a separate comparison identity for the same obligation, source, bounds and logical lock. Keep exact execution identity for reuse. Comparison alone must never authorize a stand-in.
2. **What did the provider read?** [Trial #271](https://github.com/sloik/dodona/issues/271) changes an omitted input and compares a fresh run with reuse. Distinguish declarations, observed access, enforced restrictions and a fully controlled environment. Refusing an explicit additional input says nothing about a silent read.
3. **Can a judgment be replayed?** [Trial #272](https://github.com/sloik/dodona/issues/272) asks whether a deterministic judgment can consume a frozen baseline, subject, policy, graph, evidence, rule version and time without live providers. Preserve those identities in a receipt. Re-evaluate with one changed assumption and identify every affected criterion. Keep the historical answer intact. Show coverage, correspondence, execution conditions, artifact identity, observation, independence and freshness separately so a strong proof cannot conceal a missing deployment link.

Use these trials to decide whether new identities, a narrower judgment core or a receipt format earn their cost. If the current interfaces suffice, publish the replay and retain them.
