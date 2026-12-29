# Formal models

On 17 November 2026, the evidence model's [Run 2](https://github.com/sloik/dodona/commit/37b82ec4f823176252c63b8745e20d62df3324d4) completed the design case left unfinished by Run 1. The intent model's [Run 3](https://github.com/sloik/dodona/commit/ef34657292b4de665694283a7c7ccab2fcadb0ad) recorded 13 matching cases. Both records precede [the first seed-kernel commit](https://github.com/sloik/dodona/commit/682041f0aeae9e0d87c4bbeb6ac9cde7ad0bf0c8). [Seven more models followed later that day](https://github.com/sloik/dodona/commit/13e928c7c6c8c7a540e0650b42ce6265950f3f5b). TLA+ is the initial binding ([decision 0013](../decisions/0013-initial-binding-for-kernel-models.md)).

| Model | Covers |
|---|---|
| [kernel/EvidenceReuse.tla](kernel/EvidenceReuse.tla) | When a recorded result may be reused, under edits, tool changes, lost runs, results arriving after an edit, and a provider that can be wrong |
| [intent/IntentGates.tla](intent/IntentGates.tla) | When an intent may be reported delivered or fulfilled, and that a gate changes only through an owner's recorded amendment, with self-granted ones always marked and blocked where an independent approver is required |
| [planner/Planner.tla](planner/Planner.tla) | What is rerun after a change and which artifact a test consumes |
| [assurance/Assurance.tla](assurance/Assurance.tla) | The shown level as the weakest link, and when a check counts as shown able to fail |
| [tree/IntentTree.tla](tree/IntentTree.tla) | A parent intent and its children |
| [tree-depth/GrandchildTree.tla](tree-depth/GrandchildTree.tla) | A grandchild contributes a hard gate to its ancestors’ subtrees |
| [varying-samples/VaryingSamples.tla](varying-samples/VaryingSamples.tla) | A reported rate uses the declared number of distinct completed samples and the declared agreement threshold |
| [touch-collisions/TouchCollisions.tla](touch-collisions/TouchCollisions.tla) | Shared definition identities are reported before work starts |
| [attempts/Attempts.tla](attempts/Attempts.tla) | Trying a judgement again until it agrees |
| [platforms/Platforms.tla](platforms/Platforms.tla) | Results on more than one platform, and when one may stand in for another |
| [decisions/Decisions.tla](decisions/Decisions.tla) | A decision flagged when what it governs changes |
| [liveness/Liveness.tla](liveness/Liveness.tla) | Every obligation is eventually decided, under stated assumptions |
| [executor-boundary/ExecutorBoundary.tla](executor-boundary/ExecutorBoundary.tla) | Configured executor selection, report identity, retained handles, and [journal recovery across a restart](executor-boundary/ExecutorRestart.tla) |
| [reference-policy/ReferencePolicy.tla](reference-policy/ReferencePolicy.tla) | A change to the working policy stays visible alongside its verdict, and an unavailable protected reference stays visible |
| [ledger/LedgerWrites.tla](ledger/LedgerWrites.tla) | What two kernels that append to one ledger file leave behind when they die, a write fails or the power goes |

Each case looks at its model alone, and the provider says so with the kind `specification`. A criterion that rests on such cases and nothing else shows no level until its owner has confirmed that it is about the models ([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)). What ties the code to them comes next.

## Checking the kernel against the models

`kernel/MCDump.tla` and `intent/MCDump.tla` are the same models with one more variable holding the model's own answer in each state. The model checker writes out every state it reaches, and `tools/check_states.py` requires the kernel to give that answer for every one. That ties the code to the model for all states within the model's bounds, not a sample.

To show that this comparison can fail, `tools/check_states.py --planted KERNEL:NAME` plants one defect from that kernel's `defects.json` in a copy of the kernel. The text to replace must be nonempty and start at exactly one position. For instance, `aba` in `ababa` has two starting positions, so the tool reports `STALE` before building. It requires the unchanged copy to agree on every state and the defective copy to differ on at least one. Exit 0 means caught and 1 means missed. Exit 2 means nothing was shown: the defect could not be planted, the copy did not build, or the comparison did not finish. `kernel/dump-defects.json` and `intent/dump-defects.json` list the defects each dump should catch, with the reachable state that should show each one. A defect that lets a pass outrank a fail is left out: the evidence dump never holds both verdicts under one key, so it could only be missed.

## Indexing the model files

The model definition binding uses [a file-level provider](../providers/tlc/definition_index.py). Each claimed file gives one definition named by its path with the content identity already measured by the kernel. This provider works on the references in the request and omits semantic dependencies. The checker that produces evidence is bound separately. Like the other shipped providers, both the file index and the model checker provider exit without answering when `hello` offers no protocol version they speak, and check every line against `max_line_bytes` from `hello` before writing it: an answer that would not fit becomes a short `error` with code `internal` under the request's `id`, never a longer line. [Provider guide](../docs/writing-a-provider.md#example-definitionindex).

## Running a model

Each model directory has an `expected.json` listing every configuration, the outcome it must produce, and why. A model counts as checked only when **every** case matches: the design configurations find no violation, every planted defect is caught by the named property, and every reachability case is reached. A reachability case can have its own planted defect, an `unreach_` configuration: a variant in which the behaviour it looks for cannot happen, which must find no violation, so the reachability check is shown able to fail. The exit code decides: a run that ends any other way counts as neither outcome. A design run on its own proves little, because a property that cannot fail also passes.

A planted defect is a defect of one check. A `mutant_` case is credited to the first design configuration in `expected.json` that checks the property in its `of`, and an `unreach_` case to the first reachability case with the same `of` ([decision 0056](../decisions/0056-a-node-test-names-its-planted-defects-in-a-sidecar.md)). A case may instead name its check with `"for": "<config>"`, the configuration's file name without `.cfg`. The named case must be one it could be credited to without `for`, in the same model; anything else is refused `defect-of-nothing`. It must also run under the named check's constants: every constant the named configuration assigns, the defect's configuration assigns the same value, apart from those whose names begin `Mutant`, and the check it would otherwise be credited to must keep a defect of its own. `tools/check_repo.py` checks both ([decision 0059](../decisions/0059-a-model-planted-defect-may-name-the-check-it-is-for.md)).

The model provider knows a planted defect by its `mutant_` or `unreach_` name. A case with any other name says it with `"planted": true`. Without the word, a case that breaks nothing a design checks is listed as an ordinary check that something can happen, and nobody is told that it used to guard something. With it, the case is refused `defect-of-nothing`. Any other value is refused `planted-not-understood`, and so is the word on a case that must find no violation, unless that is an `unreach_` case. `"for"` works only on a `mutant_` or `unreach_` case, and is refused `for-not-followed` on any other. The models here may not use the word `planted`, which `tools/check_repo.py` does not follow: it refuses the word, and any case that must show a violation, breaks nothing a design checks and is not named `reach_`.

`tools/check_models.py` runs every case through an executor you name in a site file and judges the results; `--replay` judges outputs you already have, and `--runs` judges what `tools/host.py collect` saved. A collection needs a folder without earlier outputs, and its job counts only if it ran on the platform that the site asks for, by the job's own measurement ([issue 544](https://github.com/sloik/dodona/issues/544)). With `--runs`, a record in which no check was sent passes only if it holds the plan a collection writes, naming what was run and what was reused; a record without one, an empty file included, is refused with exit 1. It never starts the model checker itself. A case expected to hold matches only when the run ended with no error, nothing left on its queue and at least one distinct state found: a run that reached no state, as with an initial predicate that is false, checked nothing. Where the model checker runs is a site choice ([decision 0007](../decisions/0007-execution-backend-is-separate-from-the-verifier.md)): run the pinned tool with the listed arguments through whatever executor your site uses. A run that did not finish is not a pass.

The model-checker provider lists the input files of each obligation. The provider and runner identities form part of its evidence key, so changing either requires fresh results before those obligations can be reused. With each pass and each failure the provider also says how far the search went and whether it was finished ([decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)). The [providers' page](../providers/README.md) lists the counts. [Decision 0034](../decisions/0034-a-kernel-runs-a-project-and-reports-its-status.md) describes the move from the helper to the kernel.

The model workflow runs the project's obligations through the first kernel. Every push to protected main starts the workflow to produce a receipt for that revision. Unchanged model obligations can reuse earlier evidence when their keys still match. The second kernel reads the resulting ledger under the same protected policy. The workflow requires agreement between those reports and a current passing result for every case in the model inventory. Newly run cases also need matching commands, inputs, captured output and expected outcomes, and a report that names the machine which the checker names in its own output. The separate dump plan keeps its own keys, tool measurements and completion checks. Both kernels continue to be compared against every state in the two dumps. Before keeping the ledger for the next run, the workflow checks the complete ledger and validates every evidence body against either the native project schema or the retained Stage-0 schema. The ledger is read without rewriting its entries.

## Claims

[CLAIMS.md](CLAIMS.md) maps each architecture claim to the check behind it and records whether that check has actually run.

A second phase checks Dodona's own derived status after the model ledger is
sealed. Both kernels read the sealed ledger, and the check counts only when
the reports agree and cover the protected intent and model inventories. Its
evidence goes into a separate ledger. Only the model ledger is carried over
for model reuse, so the self-status check never depends on its own result.
