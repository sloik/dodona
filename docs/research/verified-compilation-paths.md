# Verified compilation paths for a future dodona kernel

Desk study for [#373](https://github.com/sloik/dodona/issues/373) · sources read 2026-12-22 · grade: `helper` (started and briefed by Argo)

No route studied here can replace the two seed kernels today. Each one proves some links between a rule and the running file, and leaves others to trust. The links left open are mostly the same everywhere: from the TLA+ model to the contract, and from the compiler's output to the file that runs on each platform. dodona's kit can judge both kinds of link by running a kernel, whatever it is written in. That is testing, not proof, and the build itself is not yet covered.

**No toolchain is chosen here.** A choice needs its own review and a decision by the owner. The recommendations below use the criteria of [decision 0064](../../decisions/0064-qualifying-verification-technologies.md), which is still proposed. Nothing was installed, built or run. [#321](https://github.com/sloik/dodona/issues/321) and [#322](https://github.com/sloik/dodona/issues/322) stay parked, and nothing here commits to [stage 4](../../ARCHITECTURE.md). For background, see [Which verification technologies could help dodona?](verification-technologies.md).

## Sources

| Project | Revision read | Newest release |
|---|---|---|
| [CakeML](https://github.com/CakeML/cakeml/tree/8ab7d35868745b1f523dc3a1641302be67e35d33), with its Dafny compiler | `8ab7d35`, 2026-12-20 | [`v3757`](https://github.com/CakeML/cakeml/releases/tag/v3757), 2026-12-10 |
| [Verified Dafny paper](https://arxiv.org/abs/2512.05262v1) | arXiv 2512.05262v1, 2025-12-04 | |
| [F*](https://github.com/FStarLang/FStar/tree/d669095b615eb63ef3e012d0b4f92ddafca85778) | `d669095`, 2026-12-22 | [`v2026.12.20`](https://github.com/FStarLang/FStar/releases/tag/v2026.12.20) |
| [KaRaMeL](https://github.com/FStarLang/karamel/tree/6bc14d556ac33e559688b5e4cf0806987dc836c3), F* to C | `6bc14d5`, 2026-12-22 | too old to be useful (2018) |
| [Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) | `3237c14`, 2026-12-17 | none |
| [seL4 website](https://github.com/seL4/website/tree/c7ab2ca97e96e9a9f004509b6f41e13f63a1805b) and [documentation](https://github.com/seL4/docs/tree/97021d2f0b9458703d2254a34553a57f1f2ec3a1) | `c7ab2ca`, `97021d2` | |
| [Ironclad](https://github.com/microsoft/Ironclad/tree/2fe4dcdc323b92e93f759cc3e373521366b7f691) and its [OSDI 2014 paper](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-hawblitzel.pdf) | `2fe4dcd`, 2023-06-03 | |

## The rule

One rule turns the verdicts that count for an obligation into its status. A conflict is never a pass.

| Verdicts that count | Status |
|---|---|
| None | `unknown` |
| All `passed` | `passed` |
| All `failed` | `failed` |
| Some of each | `conflict` |

- **Model:** `Status` and `NoPassOverFail` in [`EvidenceReuse.tla`](../../spec/kernel/EvidenceReuse.tla). [Claim C4](../../spec/CLAIMS.md) records a completed check on a small instance. It is bounded, not a proof for every size.
- **First seed:** `status` in [`evidence.rs`](../../kernel/src/evidence.rs), used everywhere.
- **Second seed:** the rule is written twice. `judgeObligation` in [`evidence.js`](../../kernel2/evidence.js) answers evidence scenarios and model states. `obligationStatus` in [`status.js`](../../kernel2/status.js) answers the project report.

`status` and `obligationStatus` differ on other input. Given a word that is not a verdict, the first skips it and the second reports a conflict. This does no harm in the project report, because both kernels drop such records before the rule. In evidence scenarios the first seed passes attempts without a result into the rule on purpose. So a contract has to state its precondition, for example "every verdict is `passed` or `failed`", and each caller has to meet it. Choosing which records count is a separate rule. So are reading JSON, hashing, the ledger file and running providers. A proof of this one rule covers none of them.

## The rule traced through each route

**P**: upstream states a machine-checked proof. **T**: tested. **A**: assumed or trusted. Proofs are upstream's claims; I read the statements and did not check them.

| Link | Both seeds | CakeML | Dafny subset to CakeML | F* extraction | Rattle |
|---|---|---|---|---|---|
| Model to contract | T | A | A | A | A |
| Contract to source | T; no formal contract | P, if written and proved in HOL4; the [translator](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/translator/README.md#L1) produces its own proof | P for the parsed program; the [front end is untrusted](https://arxiv.org/abs/2512.05262v1) | P, trusting F* and Z3 | P for the [intermediate program](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#L7-L11); [front end trusted](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#L21-L22) |
| Compiler | T | [P](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/proofs/compilerProofScript.sml#L315-L334), to machine code | [P](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/dafny/proofs/dafny_compilerProofScript.sml#L179-L190) to CakeML, then as CakeML | A | [P](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/backend/refinement/README.md#L3-L9), without foreign code. The compiler you run [is itself not verified](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#L21) |
| Runtime | T | A for the C part | A for the C part | A | P for its own; A with foreign code |
| Linker | T | A: the [system C compiler](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/how-to.md#L49-L51) | A, the same | A | P for its own link |
| Output bytes | T, if the tested file is the one that ships | A: the theorem assumes the code is [installed in memory](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/proofs/compilerProofScript.sml#L326-L332) | A, the same | A | P, against a model |
| Target | T on each platform | A: machine model, foreign calls, enough memory | A, the same | A | A: [one processor family and Linux 6.18](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/backend/refinement/README.md#L19-L32) |

### Where each proof ends

- **Both seeds.** There is no proof. Every link is judged by running the kernel.
- **CakeML.** The theorem allows the program to [stop early when resources run out](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/proofs/compilerProofScript.sml#L292-L307). A second version removes this under a space condition. It ends before the C file for system calls and before the final link.
- **Dafny subset.** The compiler theorem ends at a CakeML program. Upstream says that the CakeML compiler then carries it to machine code. I did not find one theorem in the repository that joins the two.
- **F\*.** It ends at the F* source. Three sources point the same way. A [2026 research paper on F* extraction](https://arxiv.org/abs/2602.19973v2) says extraction is "unverified and part of the trusted computing base". The [paper on the F\*-to-C tool](https://arxiv.org/abs/1703.00053v6), in its 2018 version, calls the tool unverified and its theory proved by hand, and the tool's page still says [formalized on paper](https://github.com/FStarLang/karamel/blob/6bc14d556ac33e559688b5e4cf0806987dc836c3/README.md#L22-L24). The project's own [test findings](https://github.com/FStarLang/FStar/blob/d669095b615eb63ef3e012d0b4f92ddafca85778/tests/extraction/backends/FINDINGS.md#L56-L69) list cases, some still open in the current pipeline, where F* proves one value and the extracted program [gives a different one](https://github.com/FStarLang/FStar/blob/d669095b615eb63ef3e012d0b4f92ddafca85778/tests/extraction/backends/FINDINGS.md#L16).
- **Rattle.** It goes furthest, to the bytes of the executable, for programs with no foreign code. It allows a [stack overflow at any call](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/backend/refinement/README.md#L11-L17), so a program that aborts at once satisfies the theorem.

### Judging the links that remain

| Open link | How dodona could judge it |
|---|---|
| Model to contract | Give the new kernel every state the model reached, and compare answers. Have someone other than the author read the contract |
| Contract that says too little | Planted defects. A weak contract still proves; the kit does not read the contract |
| Runtime, linker, foreign code | Run the kit on the shipped file, not on a development build |
| Output bytes | Record the digest of the file that was judged, and ship that file. Build it twice, on separate machines, and compare. dodona's own [build obligations are not built](../../MODEL.md) |
| Target | Repeat all of it on each supported platform |

## A verified compiler does not verify its input

Suppose the rule is written with the defect `pass_outranks_fail`, so that a conflict reads `passed`.

| Route | What happens |
|---|---|
| CakeML, rule not proved | The wrong rule compiles, and the executable is faithfully wrong. The compiler theorem still holds |
| F*, rule proved | The defect is refused at the source. A later extraction fault could still bring it back |
| Any route, with a contract that forgets conflicts | Everything proves, and the answer is wrong |

So "verified compiler" and "verified rule" are two claims, with two pieces of evidence. The [proof scope review](../reviews/2026-12-19-proof-scope.md) has more cases.

## What each route needs

| | Both seeds | CakeML | Dafny subset | F* | Rattle |
|---|---|---|---|---|---|
| Language | Rust with its standard library; JavaScript | [A subset of Standard ML](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/README.md#L4-L9) | [Booleans, integers, strings, arrays, methods, loops](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/dafny/dafny_astScript.sml). No data types or modules. The rule fits, since [strings can be compared](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/dafny/semantics/dafny_semanticPrimitivesScript.sml#L233-L237) | Full language at the source; each target takes less | A Rust dialect with an [incomplete library](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md#L277-L282) |
| Platforms | CI has macOS, Linux and Windows jobs, and some Linux arm64 jobs. **Windows arm64: no job found** | [x64 and arm8 archives](https://github.com/CakeML/cakeml/releases/tag/v3757). The Makefile inside says Linux, macOS and Windows. **Windows arm64: unknown** | As CakeML | The checker ships for [all six pairs](https://github.com/FStarLang/FStar/releases/tag/v2026.12.20). For compiled programs, OCaml has [no Windows arm64 port](https://github.com/FStarLang/FStar/blob/d669095b615eb63ef3e012d0b4f92ddafca85778/INSTALL.md#L202-L206) | [x86-64 Linux only](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#L25) |
| Bootstrapping | Rust and Node toolchains, taken as given | [Compiled inside the logic](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/bootstrap/compilation/arm8/README.md#L1-L5), for x64 and arm8 | A [Dafny fork](https://github.com/dnezam/dafny/tree/6eb1ed63544a2e22c151db9b575f4308b8f329b0), last changed 2025-12-09, writes the input | An OCaml or C toolchain | [Cargo builds the proof checker](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bootstrap/README.md#L5-L18), then the compiler builds itself |
| Foreign calls | Operating system calls in both | Through a C file, modelled in the theorem. I found no call in [the supplied file](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/bootstrap/compilation/x64/basis_ffi.c) that starts a process | Can only [print](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/compiler/dafny/dafny_astScript.sml#L83-L99); no input statement | Hand-written OCaml or C, trusted | Allowed, but the proof then stops at the intermediate program. The library [cannot start a process](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md#L278) |
| Licence | Not reviewed here | [BSD-3-Clause](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/LICENSE) | BSD-3-Clause; Dafny is [MIT](https://github.com/dafny-lang/dafny/blob/712989041064ea1ede0622aa7df810a67042490d/LICENSE.txt) | [Apache-2.0](https://github.com/FStarLang/FStar/blob/d669095b615eb63ef3e012d0b4f92ddafca85778/LICENSE); KaRaMeL [Apache-2.0 and MIT](https://github.com/FStarLang/karamel/blob/6bc14d556ac33e559688b5e4cf0806987dc836c3/README.md#L81-L83) | [Apache-2.0](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/LICENSE) with [notices](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/NOTICE) |
| Cost | Two code bases, about 23,000 lines of Rust and 18,000 of JavaScript, tests included | Full build [about 20 hours and 16 GB](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/build-instructions.sh#L41-L42). Programs default to [1 GiB each of heap and stack](https://github.com/CakeML/cakeml/blob/8ab7d35868745b1f523dc3a1641302be67e35d33/how-to.md#L164) | As CakeML; proof effort by hand | Unknown | Build [4 to 6 hours on 12 cores, 32 GiB](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#L53-L60) |
| Main gap | No proof | Processes, file locks and hashing need new code | No input, so it cannot be a kernel | The step after the proof | Platforms and maintenance |

A dodona kernel starts provider processes, locks a ledger file and hashes its inputs. None of the four routes offers all of that with a proof. The realistic shape is therefore a small proved core inside an ordinary program, which leaves the ordinary part as it is today.

## What the routes share

Two checks count twice only where they do not fail together.

| Shared part | Who shares it |
|---|---|
| The reading of the model | Every route, both seeds and the kit. A wrong reading passes everywhere |
| The kit and its Python runner | Every kernel that is judged by it |
| Rust toolchain | First seed, Anneal's capture, and Rattle's proof checker |
| System C compiler or linker | CakeML, Dafny and F* outputs. The first seed: unknown, not checked |
| F* and Z3 | An F* provider and an F* kernel. Such a provider must not be the only judge of such a kernel |
| HOL4 | CakeML and the Dafny subset. Neither seed uses it |
| Operating system and hardware | Everything on that platform |

CakeML shares least with the seeds. That is its strongest argument.

### Catching a planted wrong verdict

Plant `pass_outranks_fail` in the candidate, and build it in full. The checker must not be the author, must work from the shipped file, and must use the kit as it stands. It then needs these comparisons:

1. The scenario [`conflict_is_not_a_pass`](../../conformance/kernel/evidence/conflict_is_not_a_pass.json), through [`run_kit.py`](../../tools/run_kit.py). It must fail on the planted build and pass on the clean one.
2. Every state that the bounded model reached, through [`check_states.py`](../../tools/check_states.py). This is the strongest link to the model.
3. Random inputs against **each** seed, through [`kernel_differential.py`](../../tools/kernel_differential.py). Agreement is not correctness, but a difference must be explained.
4. The status cases, because a kernel can hold the rule twice, as the second seed does. The ledger, key, path and run cases, because a right rule with a wrong hash still gives a wrong answer.
5. The full list of planted defects, as for [the first seed](../../kernel/defects.json), and [`kit_adequacy.py`](../../tools/kit_adequacy.py).

Plant a second defect after the proof ends, for example in the C file or the linked output. A proof cannot see that one. If the comparisons miss it, they are too weak for the claim. For a check by the author's own helper, the grade is `helper` ([decision 0024](../../decisions/0024-separation-is-graded-not-enforced.md)).

## Two precedents for describing assurance

**seL4** gives its claims per configuration. Its list names [binary correctness for the 32-bit Arm configurations](https://github.com/seL4/docs/blob/97021d2f0b9458703d2254a34553a57f1f2ec3a1/projects/sel4/verified-configurations.md#L84-L103), and does not name it for 64-bit Arm, RISC-V or x86-64. The [assumptions](https://github.com/seL4/website/blob/c7ab2ca97e96e9a9f004509b6f41e13f63a1805b/Verification/assumptions.html#L34-L115) sit on one page: assembly, hardware, boot code and more. The compiler and linker [need no trust](https://github.com/seL4/website/blob/c7ab2ca97e96e9a9f004509b6f41e13f63a1805b/Verification/assumptions.html#L119-L122) where binary verification applies and the right settings are used. The exact settings are unknown to me.

**Ironclad** proved the assembly code, so it [assumed nothing about the compiler](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-hawblitzel.pdf). It kept a small trusted assembler and linker. Its authors name wrong specifications as the most likely way for errors to enter, and list their own verification tools as trusted. It reports about three person-years for about 6,500 lines of implementation. The repository was last changed in 2023.

For dodona this suggests four habits. State a claim per platform and per link. Print the assumptions beside it. Say which tools are trusted. Prefer checking the output over trusting the tool that made it.

## Recommendation for each route

The questions are the five in decision 0064.

| Question | Both seeds | CakeML | Dafny subset | F* | Rattle |
|---|---|---|---|---|---|
| Who maintains it? | This project | Active this month; support commitments unknown | Lives in CakeML; the needed Dafny fork is a year old | Active, weekly releases; commitments unknown | [Nobody](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md#L3) |
| What could produce a false pass? | The same mistake in both; a gap in the kit | A wrong contract; C code; the linker | The same, and the front end | Z3, the F* checker, extraction | Front end, new proof checker, the unverified compiler executable, [known holes](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#L51-L59) |
| Can another party reproduce it? | Yes, from this repository | In principle; not tried | In principle; not tried | Not tried | Documented; not tried |
| Can a consumer tell what was checked? | Yes: kit, states, defects | Yes, if they read HOL4 | Partly | At the source only | Yes; it prints its axioms |
| Can dodona use it? | In use | Not on Windows arm64, as far as known | No | Not on Windows arm64 with OCaml | No |

| Route | Advice | Reason |
|---|---|---|
| Keep both seeds | **Pursue** | They run today, are written in different languages, and are what every other route would be judged against |
| CakeML | **Defer** | The best evidence after the source, on two processor families, and the least shared with the seeds. It lacks an answer for Windows arm64 and for processes and locks. First question later: one pure rule, not a kernel |
| Dafny subset | **Reject** at this revision | It reads no input, so it cannot be a kernel. The paper proves verification conditions by hand, for two methods. Look again if it gains input, data types and automation |
| F* | **Defer** | Consider it first as a provider for source proofs. For a kernel, the unproved step comes after the proof, and the project's own tests show it can change results |
| Rattle | **Reject** at this revision | Unmaintained, one platform, and no way to start a process. [#368](https://github.com/sloik/dodona/issues/368) keeps the detailed investigation. I found no maintained successor in one search. A successor starts from nothing |

**The seeds stay in every case.** Decision 0064 asks a new kernel to be compared with both. A verified kernel is therefore a third kernel, not a replacement, until the owner decides otherwise. The cost is real: each change of a rule is made twice, each planted defect is kept twice, and both run on every platform. A third kernel adds to that and removes nothing at first. How many hours this takes has not been measured.

Before any trial: decision 0064 accepted, a named role and platform, an owner for upkeep, and a review of the toolchain on its own.

## What stays unknown

- CakeML and the Dafny subset on Windows arm64.
- One theorem from Dafny source to machine code.
- Build cost of F*, and the size of any proof effort for dodona's rules.
- Support commitments of CakeML and F*.
- The compiler settings for seL4's binary verification.
- Whether a maintained successor to Rattle exists.
- Licence review of the seeds' toolchains, and of anything a kernel would ship.
