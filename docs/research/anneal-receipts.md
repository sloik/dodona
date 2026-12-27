# What an Anneal receipt says, and what dodona can take from it

Desk study for [#372](https://github.com/sloik/dodona/issues/372) · sources read 2026-12-22 · grade: `helper` (started and briefed by Argo)

A receipt is useful to dodona when it lets a program answer three questions: what was claimed, what was assumed, and who checked it. Anneal's receipt answers the second, and much of the third, better than dodona's records do today. It answers the first with names and digests, so a reader still has to open the specification. It cannot say whether the specification is the right one.

Anneal was not installed or run. **An example in upstream documentation or tests is not a recorded dodona run**, and nothing here is evidence for any dodona claim. This study adds no dependency and does not change [#321](https://github.com/sloik/dodona/issues/321). For the wider survey, see [Which verification technologies could help dodona?](verification-technologies.md).

## Sources

| Source | Revision |
|---|---|
| [google/anneal](https://github.com/google/anneal/tree/b48680f96e7e18eeb8599077df5e528f2752927a), default branch | `b48680f`, 2026-12-21 |
| Newest release seen | prerelease [`anneal-v0.2.0-alpha.19`](https://github.com/google/anneal/releases/tag/anneal-v0.2.0-alpha.19), 2026-12-16 |
| The example, [`zerocopy_split_at`](https://github.com/google/anneal/tree/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at) | same commit |

Upstream calls the tool [alpha, without a completed independent audit of its trusted base](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/docs/alpha.md#L11-L26), and says not to rely on it as a soundness guarantee.

**The example is synthetic.** Among the receipt files at this revision, it is the only one I found that comes with its specification and source. The others are test vectors for the format. Upstream's own test calls it [a checked-in synthetic fixture with placeholder audit digests](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/integration.rs#L455-L463). It shows the shape of a receipt. It does not show that this function was ever verified.

## The example, traced into its receipt

The function splits a byte slice in two without a bounds check: [`split_at_unchecked`](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/src/byte_slice.rs). "Unknown" means that I could not find the value in the published files.

| Question | What the [receipt](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json) holds | What is missing |
|---|---|---|
| Statement | [Names](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json#L93-L97): `Proof.verify`, `Spec.specs`, `Expected.claim`. [Claim shapes](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json#L141-L166): safety for all valid inputs, and termination. Digests of the specification | The text of the statement. It is in [`Spec.lean`](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/Spec.lean#L15-L51), whose digest matches the receipt |
| Rust compilation settings | [Readable values](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json#L63-L81): edition 2021, `x86_64-unknown-linux-gnu`, panic abort, optimisation level 0, overflow checks off, no `cfg` | Compiler version: no field found in [`SuccessReceipt`](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/cargo-anneal/src/core/inspect/schema.rs#L555-L697). The repository [pins one](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/toolchain-epoch-lock.json#L7) |
| Captured representation | [`capture_sha256`](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json#L15), which matches the published file | **Unknown.** The published [`capture.json`](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/capture.json) is a stub that holds only a profile version |
| Proof | A theorem name and a placeholder digest | **Unknown.** No proof file is published for this example |
| Assumptions | [One sentence](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json#L87-L89) on the experimental semantics, and [three axioms](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json#L102-L106) | See the note on the real writer below |
| Unsupported cases | [Four gaps](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json#L158-L163) that the claim leaves open | A list of refused constructs. Upstream [refuses them before a proof](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/docs/alpha.md#L199-L212) and documents them in prose |
| Checker identity | [`kernelsPassed: ["lean4"]`](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/receipt.json#L108-L117), audit mode `strict`, replay done | Version or digest of the checker, and the version of Anneal: no field found for a run with the pinned toolchain |

I compared digests by hand. The published source, specification and stub capture match the receipt. The digests of the request, the capture tool's binary and the model are repeated digits (`1111…`, `2222…`, `3333…`), so they identify nothing.

Two differences from a real receipt matter:

- The current writer always adds the assumption ["intact compiler and verification environment"](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/cargo-anneal/src/verify.rs#L7607-L7608) and always lists as deferred ["source-to-deployed-binary correspondence"](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/cargo-anneal/src/verify.rs#L7720-L7721). The fixture has neither.
- The specification lists the [optimiser, code generator, linker and timing](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/lean/Trusted/Framework/Instances.lean#L125-L129) as unverified. The fixture's receipt omits those four.

A smaller example does publish its [statement and proof](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/cargo-anneal/assets/scalar/Proof.lean), for a function that returns zero. It is a different example, and I found no published receipt for it.

## Mapping to dodona

"Protocol" is the [final verdict message](../../protocol/messages.schema.json) and the [provider manifest](../../protocol/provider-manifest.schema.json). "Draft" is the [draft evidence record](../../protocol/evidence-record.schema.json). "Real" is what both kernels [append](../../protocol/project-evidence.schema.json) and [report](../../protocol/project-status.schema.json) today. All receipt fields are JSON, but some hold prose that a program can only compare as text.

| Receipt field | Data or prose | Protocol | Draft | Real |
|---|---|---|---|---|
| `status`, `taint_reasons` | data | `verdict` (no taint) | `verdict` | `verdict`; report `status` |
| `sources`, specification digests | data | inputs of the request | `inputs.specified_by`, `targets`, `closure` | same, in the preimage |
| Theorem, claim shapes, function path | data | none | `summary`, defined by the provider | none |
| `configuration` | data | configuration sent to the provider | `inputs.config`, a digest only | same digest |
| `capture_sha256` | data | `attachments` | `attachments` | none |
| `model_manifest_sha256` | data | tool pins | `inputs.tools`, if the bundle is pinned as a tool | same |
| `axioms` | data | `trusted_base` | `trusted_base` | **dropped** |
| `assumptions` | prose | `trusted_base` | `trusted_base` | **dropped** |
| `gaps`, `deferred` | data, prose | none | none | none |
| `census` | data | none | none | none |
| `kernelsPassed`, `kernelsSkipped`, `auditMode` | data | none | `summary` | `strength` names a class only |
| `elaboration_sandbox` | data | none | `isolation`, set by the host | none |
| `spec_warnings` | data with prose | none | `summary` | none |
| `timing_ms` | data | none | none | none |

When this was written, a host accepted both `trusted_base` lists and dropped them. A person reading a dodona project report therefore saw `passed`, and could not see an axiom. Since [decision 0093](../../decisions/0093-a-report-names-what-its-results-take-for-granted.md) a report shows both lists.

### Unmapped fields, for #369

These have no dedicated place in dodona's draft record. They were reported to [#369](https://github.com/sloik/dodona/issues/369), and [its design](proof-evidence-design.md) says where each would go.

1. The exact claim: theorem name, claim shapes, and the function it is about.
2. What was in scope and left out: selected and unselected items.
3. What the claim leaves open: gaps and deferred links.
4. Which checkers passed, which were skipped, and their versions. The receipt also lacks the versions.
5. The captured program as its own identity, apart from the source.
6. Axioms apart from standing assumptions, and an empty list apart from a missing one. The draft's `trusted_base` is one optional list of strings.
7. Compilation settings that a person can read. A digest shows that something changed, and does not show what.
8. Taint: a result that passed under a relaxed rule.

I found no receipt field that names a governing model. In dodona, an obligation can list the model as an input, under `specified_by`, and the core key then depends on it. Nothing labels that input as the model, and nothing reports it when it is left out. The draft's `inputs.mapping` names files that connect implementation to specification, and no kernel writes it.

## Two hypothetical changes

### A trusted assumption changes; the program does not

Suppose a project stops accepting the axiom `Classical.choice`.

| Case | Reuse ([#339](https://github.com/sloik/dodona/issues/339)) | Fresh evidence ([#271](https://github.com/sloik/dodona/issues/271)) | Still open ([#322](https://github.com/sloik/dodona/issues/322)) |
|---|---|---|---|
| Only the policy changes. The prover's inputs are identical | The old receipt still describes the old calculation. It cannot be credited under the new policy | A proof without the axiom | Whether the contract follows from the model |
| The allowed list is an input to the prover | Nothing. The configuration digest changes, so the core key changes | A run under the new key | Same |
| The axiom changes inside a file that nobody declared | A stale pass would be served, wrongly | A fresh run beside the reused answer exposes the omitted input | Same |

Anneal can apply the first case offline, because [`inspect` accepts a list of allowed axioms](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/cargo-anneal/src/core/inspect/schema.rs#L176-L197). Comparing two receipts marks [a new assumption](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/cargo-anneal/src/core/inspect/diff.rs#L409-L419) as the most serious kind of change. dodona cannot do either today, because the list is not recorded.

### The model changes; the local contract does not

First, a word that misleads. Anneal's `model_manifest_sha256` identifies its [trusted Rust semantics](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/cargo-anneal/src/core/inspect/diff.rs#L815-L833). It is not a project's governing model.

Suppose dodona's TLA+ model changes a rule, while the Rust function and its Lean contract stay the same.

- **Reuse:** the whole receipt. No field in it changes, because no input of the proof changed.
- **Fresh evidence:** that the contract still expresses the model. This is a review, or a `conformance.check` run. If the obligation declares the model file as an input, the core key changes and the old pass stops counting. If it does not, the old pass is served in silence. That is the omitted input of #271.
- **Still open:** "the implementation follows the model". A proof against a local contract does not close it. #322 stays parked on its current terms.

If Anneal's own semantics change instead, the proof must run again. Anneal's comparison reports that as a change of identity, one step below a loss of assurance.

## A counterexample

This is an illustration, made by reading. Nothing was run.

The example's [postcondition](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/tests/fixtures/zerocopy_split_at/Spec.lean#L19-L25) receives the returned value `r` and never uses it. It says that caller memory is unchanged, and that `mid` plus `len - mid` equals `len`. The second part already follows from the precondition `mid ≤ len`. Now change the body:

```rust
(<[u8]>::get_unchecked(self, ..mid), <[u8]>::get_unchecked(self, mid..mid))
```

The second half is wrong: it is always empty. The framework [also requires a valid returned value](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/lean/Trusted/Framework.lean#L265-L268): [right type, inside caller memory, initialised, and no overlapping mutable borrows](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/trusted/lean/Trusted/Framework/Instances.lean#L232-L255). A shared first half and an empty shared slice appear to meet all of that. I found nothing else that ties the result to the arguments. By this reading a proof could succeed, and the receipt would show the same claim, the same axioms and no warning. Only the source and capture digests would differ.

What each reader would see:

| Reader | Sees |
|---|---|
| Lean, and any further proof checker | A correct proof of the stated theorem |
| A program reading the receipt | Verified, no taint, no specification warning |
| dodona's project report today | `passed`, with a level that describes the method and not the statement |
| A person reading `Spec.lean` | `r` is unused |
| A run that compares outputs with the model | The wrong second half |

Upstream does not hide this. Its threat model says that judging whether a specification is strong enough is ["a human-review responsibility"](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/THREAT_MODEL.md#L237-L252). Whether this revision would accept the fixture at all is unknown.

## Which checks are independent

"Independent" here means that whoever wrote the proof cannot decide the answer.

| Check | Independent of the proof's author? | Still shared |
|---|---|---|
| Lean checks the proof again | Yes | The same Lean that elaborated it, the statement, the captured program, the Rust semantics |
| A second proof checker, such as [`con-ron`](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/docs/trust/auditing-and-comparator.md#L13-L34) | Yes, and a separate implementation | Statement, capture, semantics, exported file. It does [not check that the target theorem is present](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/docs/trust/auditing-and-comparator.md#L268-L276). In the example only `lean4` passed |
| Anneal's audit of axioms and theorem type | Yes | Anneal's own code and Lean |
| `cargo anneal inspect` | Yes | The receipt itself. Upstream says it does [not authenticate receipts](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/docs/alpha.md#L783-L811) |
| Reading the specification | Only if the reader is not the author | The specification text |
| `conformance.check` against dodona's model | Yes, if someone else builds it | `rustc`, the operating system, and the project's reading of the model. It uses none of Anneal's parts |

The first three rows share the statement, the capture step and the semantics. A mistake in any of these passes all three, and `inspect` only reads what they wrote. Upstream [says the same](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/docs/how-anneal-earns-trust.md#L53-L62). More proof checkers reduce one risk and leave that one untouched. The last two rows cover it. In dodona's terms, a reviewer that the author started and briefed is `helper`, not independent ([decision 0024](../../decisions/0024-separation-is-graded-not-enforced.md)).

A receipt is also about one capture profile. A production build [can compile a different program](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/docs/trust-model.md#L660-L666). dodona cannot close that link today either: its [build obligations are not built](../../MODEL.md).

## Recommendations

These are inputs for #369. None changes a schema or a decision.

| Reporting idea | Advice | Reason |
|---|---|---|
| Axioms as a list of names | **Adopt** | A policy can test them without running the proof again. dodona already has `trusted_base` and only has to record it |
| Missing apart from empty | **Adopt** | "No axioms" and "nobody said" need opposite responses |
| Gaps stated beside the claim | **Adopt** | A reader sees where the proof stops. This is the best idea in the receipt |
| Comparing two results, with loss of assurance ranked first | **Adapt** | #369 asks for this. Compare the fields that a provider declares comparable. The kernel must not know any tool's vocabulary |
| Claim shape and subject | **Adapt** | Carry them as provider data with a digest and a link to the text. Never let a name stand in for the statement |
| Where each shown field came from | **Adapt** | [`anneal-statement`](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/tools/anneal-statement/README.md#L24-L31) labels every field by source. dodona needs fewer labels: recorded, claimed by the provider, unknown |
| Readable compilation settings | **Adapt** | Keep the digest in the key and show the values from the configuration |
| Names of the checkers that passed | **Adapt** | Record name, version and digest. A name alone does not identify a program |
| Proof result apart from containment | **Adapt** | Upstream [plans this split](https://github.com/google/anneal/blob/b48680f96e7e18eeb8599077df5e528f2752927a/docs/extending/build-systems-and-receipts.md#L222-L231). dodona's draft already has `isolation`, set by the host |
| Free-text assumptions | **Leave out** as the only form | Rewording looks like a new assumption, and a program cannot judge it |
| One summary word for the whole result | **Leave out** | `selected_unit_verified` reads as more than it says. The counterexample earns it too |
| Anneal's field names and tiers in the kernel | **Leave out** | The kernel [names no tool](../../AGENTS.md). They belong in a provider |
| Anneal as a dependency | **Leave out** | Out of scope here. It is alpha software for one platform, and [decision 0064](../../decisions/0064-qualifying-verification-technologies.md), still proposed, asks for more than this study shows |

## What stays unknown

- The captured program and proof behind the example.
- The compiler, Lean and Anneal versions for the example.
- Whether a receipt from a real run has been published with all its inputs. I found none at this revision.
- Whether the changed body would pass, because nothing was run.
- How often the receipt schema changes, and any promise of stability.
