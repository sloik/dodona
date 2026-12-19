# Which verification technologies could help dodona?

Research snapshot, 2026-12-19 · [tracking issue #371](https://github.com/sloik/dodona/issues/371)

Start with two questions. Can a provider tell an agent exactly what a proof covers? If a kernel were written with verified tools, how much of its answer could still be wrong? The first question leads to [Anneal's receipts](https://github.com/sloik/dodona/issues/372). The second leads to [comparing compilation paths](https://github.com/sloik/dodona/issues/373). Both can be studied while the existing kernels continue to serve as the baseline.

This is a reading of published work. No candidate was built, benchmarked or qualified here. The licence column points to upstream terms for the named project. A distribution review would also need the selected version, bundled libraries, generated code and redistribution terms.

## Evidence a provider could bring back

| Technology and source | What the result covers and where trust remains | Next question for dodona | Licence sources |
|---|---|---|---|
| [Google Anneal](https://github.com/google/anneal/tree/694bbfacf0d2e21181de4801a125525951070bff) | Lean proofs over a captured Rust intermediate program. The capture, semantics and receipt construction matter. Upstream calls it alpha and says automated reporting of the full review surface is in progress. | Study the receipt now. Which assumptions can a program read, and which require a person to interpret them? | [BSD-2-Clause, Apache-2.0 or MIT, with separate notices](https://github.com/google/anneal/blob/694bbfacf0d2e21181de4801a125525951070bff/README.md#license) |
| [Verus](https://verus-lang.github.io/verus/guide/) | Checks Rust implementations against specifications. A proof depends on the translation, solver and trusted declarations. A mistaken contract can still be satisfied. | In the [parked Rust trial](https://github.com/sloik/dodona/issues/321), how would a reviewer trace a contract to the governing rule? | [MIT](https://github.com/verus-lang/verus/blob/main/LICENSE) |
| [AWS Kani](https://github.com/model-checking/kani) | Checks a Rust harness with symbolic inputs. Harness assumptions, unwinding and completeness checks determine the scope. | Record the bounds and what happened when a bound was insufficient. Keep the existing trial prerequisites. | [MIT and Apache-2.0 notices](https://github.com/model-checking/kani#license) |
| [Dafny](https://dafny.org/) | Checks source contracts using a verifier. Compiler correctness is a separate question. | Could the same contract serve a provider and a kernel experiment? Check language coverage before assuming the two routes coincide. | [MIT and component notices](https://github.com/dafny-lang/dafny/blob/master/LICENSE.txt) |

### A receipt worth comparing

Suppose two revisions ask whether a function returns the right result. The second revision disallows an axiom used by the first proof. If the calculation and its inputs are identical, the old receipt can still describe that calculation. The second policy cannot credit it. If the axiom was removed from the prover's inputs, even the calculation changed.

[Evidence reuse](https://github.com/sloik/dodona/issues/339) and [input completeness](https://github.com/sloik/dodona/issues/271) address different parts of this example. For [proof reporting](https://github.com/sloik/dodona/issues/369), compare the statement, subject, assumptions, checker and configuration side by side. Mark any missing field unknown. A readable receipt alone cannot establish [the link to the model](https://github.com/sloik/dodona/issues/322).

## Routes from a specification to a running kernel

| Technology and source | What the result covers and where trust remains | Next question for dodona | Licence sources |
|---|---|---|---|
| [Anthropic Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) | Conditional executable proofs against a machine model. Foreign calls can limit the proof to an intermediate program. The preview is unmaintained and documents soundness problems. | Keep [provider](https://github.com/sloik/dodona/issues/367) and [kernel](https://github.com/sloik/dodona/issues/368) trials parked. Reassess a successor independently. | [Apache-2.0 with exceptions](https://github.com/anthropics/rattle/blob/main/NOTICE) |
| [CakeML](https://cakeml.org/) | A verified compiler can compile itself. Preservation of source behaviour still leaves the source rule and its external environment to justify. | Compare the bootstrap chain with keeping both seeds. The [verified Dafny route](https://research.chalmers.se/en/publication/550353) covers a research subset. Which parts of a status rule fit? | [BSD-3-Clause](https://github.com/CakeML/cakeml/blob/master/LICENSE) |
| [F*](https://github.com/FStarLang/FStar) | Checks specifications with dependent types and solver assistance. Extraction and downstream compilation introduce further obligations. | Consider a source proof provider first. For a kernel, identify which extraction steps have evidence for the selected target. | [Apache-2.0 and accompanying notices](https://github.com/FStarLang/FStar/blob/master/LICENSE) |
| [CompCert](https://compcert.org/) | Preserves specified C behaviour through verified compilation stages. The input program, external functions and remaining build steps still need scrutiny. | Use as a comparison for compiler evidence. Identify the exact artifact covered before relating it to shipped bytes. | [Inria non-commercial terms or separate AbsInt agreement](https://github.com/AbsInt/CompCert/blob/master/LICENSE) |

## Examples of how to explain a claim

| Precedent | Lesson and limit | Licence sources |
|---|---|---|
| [Microsoft Research Ironclad and IronFleet](https://www.microsoft.com/en-us/research/project/ironclad/) | Ironclad traces application behaviour through a software stack. IronFleet addresses distributed safety and liveness. Use the distinction to ask whether a claim includes progress. These historical projects are examples for review. | [Ironclad repository terms](https://github.com/microsoft/Ironclad/blob/main/LICENSE) |
| [seL4](https://sel4.systems/Verification/proofs) | Study the chain of refinement to binary code for covered configurations. Read the [assumptions](https://sel4.systems/Verification/assumptions) alongside each claim. An operating system kernel and dodona's decision logic have different obligations. | [Kernel](https://github.com/seL4/seL4/blob/master/LICENSE.md) and [proofs](https://github.com/seL4/l4v/blob/master/LICENSE.md) carry file-specific terms. |

## When to revisit

Update the affected row on a relevant release, soundness finding, change of maintenance or successor announcement. Record a date and source. For each proposed use, follow the [qualification discussion](https://github.com/sloik/dodona/issues/371) and record evidence for that revision, role and target. Except where noted, maintenance commitments, independent replay, platform coverage and cost remain unassessed. A new name or a shared codebase carries no prior approval.

For concrete failure cases, see the [proof scope review](../reviews/2026-12-19-proof-scope.md). Neither investigation changes the delivery sequence.
