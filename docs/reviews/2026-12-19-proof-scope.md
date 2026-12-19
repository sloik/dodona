# What would a successful proof tell a dodona user?

Research plan, 2026-12-19. This review reads [Rattle's published design](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) and [threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md). No toolchain was run. The cases below propose questions for future checks. They change no protocol, gate or acceptance rule.

## Start with the claim

Suppose an agent asks whether a program returns a result. Its contract constrains any result it returns. A theorem that permits an immediate abort on stack exhaustion can hold even when the agent never gets an answer. The agent needs to see both the contract and what evidence of progress exists.

[Decision 0012](../../decisions/0012-spec-to-code-conformance-is-an-explicit-seam.md) proposes a separate check tying a specification to an implementation. [MODEL.md](../../MODEL.md#6-trusted-base) describes the assumptions behind a result. The seed project reports do not yet expose all of that information.

The first design task is to put two reports side by side for the same program. Identify the statement proved, the definitions and tools used, the assumptions added or removed, and where the proof ends. Say which delivery criterion still lacks evidence. An absent list of assumptions tells the reader less than a recorded empty list.

## Cases to design before adopting a prover

| Change | What the agent should learn |
|---|---|
| Prove a weaker contract while holding the model fixed | The local proof can stand. The connection to the model remains open ([#322](https://github.com/sloik/dodona/issues/322)). |
| Change an allowed axiom and retain the cache | Compare with a clean replay. The earlier proof belongs to the old assumptions ([#271](https://github.com/sloik/dodona/issues/271)). |
| Edit a specification during a run | Only the captured inputs can receive credit. If their identity is uncertain, withhold credit. |
| Introduce a foreign call | Show the assumed contract. In Rattle the proof then stops at the intermediate representation. A claim about executable bytes needs separate evidence. |
| Disable proofs or substitute the shipped binary | Distinguish an unchecked build from a checked build whose identity differs from what shipped. Neither establishes the requested proof about the shipped bytes. |
| Allow resource exhaustion before the first result | Keep the progress criterion open until evidence addresses it. One observed run shows only that instance. |

Track these cases in [#369](https://github.com/sloik/dodona/issues/369). They can be designed without a particular prover. A future implementation starts with a scenario and a planted defect that the scenario catches.

## When to reconsider the toolchain

Rattle describes an unmaintained preview with known soundness problems. Both experiments remain parked. [#367](https://github.com/sloik/dodona/issues/367) holds the shared checklist for maintenance, soundness review, reproducibility, target support and inspectable evidence. Revisit on a maintained release, a successor announcement or a material change in those conditions. Record the exact revision and supporting evidence. If maintenance ends, reassess. A successor starts with no inherited approval.

Clearing the checklist would permit two separate proposals.

1. **Provider.** Can a separate process report one checked contract, its assumptions and its subject through the protocol? Keep tool knowledge in that process. Evaluate any claim of model conformance separately.
2. **[Kernel feasibility](https://github.com/sloik/dodona/issues/368).** Could the language express a pure status rule whose contract is independently tied to the model? Then account for the remaining host, storage, bootstrap and platform obligations. A candidate would still face the same conformance kit and comparison with both seeds. A provider built on the same checker cannot by itself supply independent judgement of the kernel.

The existing [Rust prover trial](https://github.com/sloik/dodona/issues/321) keeps its own prerequisites. Any change of direction needs a proposed decision.

The [wider comparison](../research/verification-technologies.md) places these questions alongside other proof providers and compilation paths.
