# This repository's site binding

Where dodona's own model checks run, for this repository only ([decision 0023](../../decisions/0023-stage-0-checks-run-in-ci-with-disposable-helpers.md)). It is not part of dodona's design; another site supplies its own files.

| File | Holds |
|---|---|
| [executor.json](executor.json) | The command that sends one job of model-checker cases to the shared queue, its time limit (`batch_timeout_seconds`, at most the queue's hour), the seconds of work each job is planned to hold (`batch_target_seconds`, half that), the table of case seconds the plan uses (`case_seconds`), how long the kernel waits for a whole batch (`native_batch_wait_floor_ms`, six hours: three jobs at the queue's limit with time to wait behind other projects' work, inside the models job's twelve), the platform the checks are asked to run on, and where the checker's files are on the executor. `tools/host.py` takes its `PLATFORM` from this file's `platform` and sends it with each job and in the status request, so no tool outside `.github/` names this site's platform. The queue has machines of two kinds, and a job whose command names `aarch64` stays on that kind, so the command ends in `{platform}`. The evidence names the platform that the job measured ([issue 544](https://github.com/sloik/dodona/issues/544)) |
| [pins.json](pins.json) | The digest the executor must measure for each of those files before a result from it is accepted, and where each digest came from |
| [batch_driver.py](batch_driver.py) | Runs the cases of one job one after another inside the executor, writing each case's output, exit status and the seconds it took. A case gets only those variables of the job that the driver names. It refuses to run outside a job of the queue. It also measures its machine, sends that back as `platform.json`, and starts nothing on another platform than the one its command names |
| [kernel_executor.py](kernel_executor.py) | Sends batches from the kernel's `run` command to the site's executor and returns reports from their recorded outcomes. A batch goes out as several queue jobs, one after another, each planned at about `batch_target_seconds` by the case seconds in the table, packed longest first; a job that fails, times out, lacks its end marker or one of its files, or doesn't say where it ran gives `cancelled` to its own runs only (issue 327). Only what a run prints comes back from the queue, and nothing there holds a run to a memory limit. So a run that declares an output or sets that limit is not sent and ends `unavailable`, with the reason. Its docstring states the estimation and packing rule |
| [case-seconds.json](case-seconds.json) | How long each model case took, by program, working directory and arguments, used only to group cases into jobs. A case it does not know is estimated at 60 s. It is not one of the runner files `model_request.py` binds into requests, so refreshing it re-runs nothing: copy over it the file of the same name that the executor writes, with what the driver measured, beside the kept outputs of a complete model run (the `model-run` upload), and only when that file's `complete` is true — the executor writes it false when a run was cancelled or a run's seconds were not recorded, so a partial batch cannot refresh the table unnoticed |
| [queue_session.py](queue_session.py) | An opt-in executor session that recovers a single queue job by submission key or handle |
| [queue_observation.py](queue_observation.py) | A manually dispatched feasibility check for reading manager start records on the protected runner |
| [claim_coverage_status.py](claim_coverage_status.py) | Stages claim support from the exact checkout and records the intent 0002 sampled coverage check |
| [output_trial_status.py](output_trial_status.py) | Stages the output trial record, its check and intent 0001 alone, and records the sampled evidence for the soft criterion 0001/3 |
| [model_request.py](model_request.py) | Prepares the policy at the workflow's push commit and builds native `run` and `status` requests. It registers the file-level model index separately from the evidence-producing checker. The request's `reference_policy_identity` is read with its own `git show`, apart from the judged policy, from `policy.toml` at the reference commit, reduced as the judged one is. The workflow names that commit in `DODONA_REFERENCE_COMMIT`: the models workflow the pushed commit and the trace workflow the protected commit it traces, since a commit pushed to the reference line is the reference at that point; without it, `origin/main`. The judged policy never names it. The policy itself goes beside its identity as `reference_policy`, from the same read: an approval of a changed policy is judged by it ([decision 0074](../../decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)). When the commit or its policy cannot be read the identity is `null`, which a kernel reports as `unavailable`, never the judged policy's own identity, and no policy is handed over. Beside it the request names the line, `reference_line` = `main` (decision 0055 rule 1): the line's name, not the `origin/main` ref it is read through, so that it matches the policy's own `reference`. Every request names `main`, a pull request's included, so a branch that edits `policy.toml` reads `differs` and its status is held back by rule 2 until it is on the line. `mutation_status.py` sends the same line, identity and policy for every evidence project (mutation, self-grant, claim coverage, intent schema, vectors, provider guide); where its checkout has no `origin/main` and no `DODONA_REFERENCE_COMMIT`, as on a pull request, the identity is `null` and those statuses carry rule 1's doubt, which none of them reads. |
| [model_results.py](model_results.py) | Checks the protected policy identity, the complete intent and model inventories, and the raw outcome of every newly run case. It also compares the platform in each report with the machine that the checker names in the first line of its own output, so a report that only repeats the site's platform is refused ([issue 544](https://github.com/sloik/dodona/issues/544)) |
| [self_status.py](self_status.py) | Seals the protected model ledger and checks that the derived self-status result counts for its linked criterion |
| [intent_trace_status.py](intent_trace_status.py) | Reconstructs the protected self-status inputs and joins the model, self-status, trace sample, claim-coverage, provider-guide, platform-vector and mutation-evidence ledgers. A result about the provider guide, the platform vectors, the mutation evidence or the output trial counts only if its key was made from exactly the files staged here for its binding. A key holds one digest for them ([decision 0086](../../decisions/0086-an-answer-may-leave-its-file-lists-out-and-a-key-holds-one-digest-for-each-list.md)), so a changed file, one missing or one too many is refused |
| [reconcile_trace.py](reconcile_trace.py) | Binds both successful producer runs of one protected revision to the joined trace and refuses a different source, a failed producer, or a revision whose trace is already published. An artifact named like a revision's trace counts only when the protected reconciler made it; one from any other run is refused, so it can neither pass as the trace nor block the real one silently (#197). Its `fetch` command is the owner's side: it downloads one revision's trace only when the protected reconciler run published it (this repository's reconciliation workflow on main, by schedule or dispatch, completed successfully), the revision was part of that run and is on origin/main, and the bytes match the published sha256 digest; it unpacks into a new directory and refuses members that are not plain relative paths or regular files |
| [test_reconcile_trace.py](test_reconcile_trace.py) | Exercises both producer bindings, both trace states, the bind command, and the fetch command's run, ancestry, digest and unpacking refusals |
| [trace_counts.py](trace_counts.py) | The criteria, levels and score that the joined report has to give intents 0003 to 0006. A deferred criterion counts exactly as its gate in the report allows: once an observation in the owner's ledger has closed it, and not before. The script judges 0001 and 0002 criterion by criterion. `tools/check_repo.py` compares this with what a kernel says of the intents and the ledger as committed, every check passed, and refuses an intent that is in neither list |
| [test_kernel_executor.py](test_kernel_executor.py) | Exercises the batch executor against a fake queue, which logs each job it is sent and can fail one job of a split batch. The fixture hashes the exact input bytes it writes on each platform |
| [local-executor.json](local-executor.json) | The Node program and version floor for this site's test executor |
| [local_executor.py](local_executor.py) | Stages the bound inputs and reports the exact Node runtime result. A run that declares a single file or sets a memory limit is not started and ends `unavailable`, with the reason. One that names another program than `bin/node`, or another file of the tool, ends `cancelled`. It says `best-effort` of a run, and `none` where the folder for temporary files lies inside the project ([decision 0094](../../decisions/0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md)) |
| [test_local_executor.py](test_local_executor.py) | Checks the local executor's inputs, pin and missing-tool behavior, that a run it cannot do as asked is not started, and what it says about isolation |
| [shard-inputs.json](shard-inputs.json) | Every file and directory a planted-defect shard may read |
| [shard_tree.py](shard_tree.py) | Builds the tree a shard runs in, gives one digest for its files and toolchain, and compares the judges' reports |
| [test_shard_tree.py](test_shard_tree.py) | Checks the tree, the digest and what the comparison refuses |
| [cite_run.py](cite_run.py) | Looks for a completed run over the same inputs to cite, and verifies such a citation |
| [test_cite_run.py](test_cite_run.py) | Checks which run may be cited, what counts as a miss and what is refused |
| [withhold_inputs.py](withhold_inputs.py) | Sees that a shard with one declared input missing does not succeed |
| [test_withhold_inputs.py](test_withhold_inputs.py) | Checks what counts as noticed |
| [test_node_project.py](test_node_project.py) | Exercises a pass, failure and provider-reported skip through both kernels. Verifies the exact run counts, including zero previously recorded unsupported results, ledger reuse, and recorded capture digests against retained bytes |
| [judge_provider_answers.py](judge_provider_answers.py) | Judges the Node provider on all three parts of the [provider kit](../../conformance/README.md#how-a-provider-is-judged), with both built kernels and the Node installed here. There are three rounds: with the local executor, with the kit's [executor for any tool](../../conformance/provider/pinned_executor.py), and with that one again on a project whose code loads an installed package ([decision 0088](../../decisions/0088-installed-packages-are-a-tool-that-stands-in-the-projects-own-folder.md)). The local executor takes no argument that names a file of a tool, so it can't run the third. Up to three judgements run at the same time. Copies of the provider with one change must each be refused for the rule they break and the reason. The first two rounds have six: three with one wrong verdict, one that doesn't say how far it looked, one that doesn't look whether it was given Node, and one that crashes when a test did not run. The third has two: a test gets no link to the installed packages, or a planted copy gets none |
| [renovate_preview.py](renovate_preview.py) | Previews the check selection for an exact setup-node pin update with verified Renovate metadata, upstream release evidence and a qualified base |
| [renovate_shadow.py](renovate_shadow.py) | Reads the exact PR, upstream release and protected workflow results for the preview |
| [required_checks.py](required_checks.py) | Asks GitHub which checks `main` requires, and fails if they aren't the ones `tools/check_repo.py` guards ([issue 496](https://github.com/sloik/dodona/issues/496)) |
| [test_renovate_shadow.py](test_renovate_shadow.py) | Checks evidence provenance and refusal of stale events |
| [check_node_runtime.py](check_node_runtime.py) | Checks the installed Node executable against the exact shared fixture version |
| [vector_kernel.py](vector_kernel.py) | Builds the Rust seed from the checked-out source in a fresh Cargo target and records its executable digest and source tree |
| [vector_receipts.py](vector_receipts.py) | Runs a canonical or path judge and records its completed result with the checkout, measured platform, committed judge, kernel identity and exact vector file |
| [vector_status.py](vector_status.py) | Stages Linux, macOS and Windows vector inputs independently of the project configuration and counts the three hard criteria of intent 0004 in the standalone report |
| [test_renovate_preview.py](test_renovate_preview.py) | Exercises focused selection and refusal of ambiguous, mixed and unsupported inputs using committed Git fixtures |

The Renovate preview is a local assessment for [decision 0044](../../decisions/0044-renovate-pins-qualify-by-what-changed.md). It uses the pinned YAML reader. The caller supplies exact GitHub PR metadata, an `actions/setup-node` publisher tag mapped to its commit, and a qualification receipt containing the exact `base` SHA and `push_evidence_complete` result. The preview returns the exact supported runner labels and check selection. It has no connection to required workflow results or merge permission.

From the repository root, use a Python environment with the pinned reader to run the preview fixtures.

```console
python -m pip install --no-index --require-hashes -r .github/yaml-reader.txt
python .github/site/test_renovate_preview.py
```

The [qualification preview workflow](../workflows/renovate-shadow.yml) runs on a schedule or by manual dispatch on this repository's protected main and looks up open Renovate PRs from that checkout. It rechecks branch protection against GitHub before reporting. It publishes the selected profile in the run summary. No check or merge uses that profile as an approval. A closed or advanced PR, stale base, loss of protection, unavailable evidence or incomplete result selects full qualification. A job of its own in that workflow [asks GitHub which checks `main` requires](required_checks.py) and fails if that isn't the list this repository goes by, or if `main` has lost its protection. So when the ruleset changes, change `REQUIRED_CHECK_NAMES` in `tools/check_repo.py` and `WORKFLOWS` in `renovate_shadow.py` with it.

The repo-checks workflow may contain additional uses of setup-node. A change to a counted evidence job's setup, to multiple uses, or to a setup step shared with an unrecognized job through a YAML alias selects full qualification. A focused preview requires that the active branch rulesets name exactly the GitHub Actions contexts that [renovate_shadow.py](renovate_shadow.py) lists. The preview checks the current branch and rules through read-only endpoints and selects full qualification if it detects classic protection, required workflows, missing evidence or a different context or App.

The local executor measures the runtime's Node version, operating system and architecture. It also measures glibc when available on Linux. A request for a different platform is unavailable. It uses the configured floor's key only when the running version satisfies that floor. The qualification fixture uses this local executor. The platform matrix and the mutation and vector evidence jobs install the same exact Node version pinned in [Repository checks](../workflows/checks.yml). Each checks the installed version before running its consumers. The JavaScript conformance kit and Node provider tests use the verified version. On Windows, this setup and these tests run in the [project partition](../../decisions/0045-split-windows-qualification-without-dropping-checks.md).

To run staged Node from a generated draft lock, give the local executor a site configuration of this form.

```json
{
  "node_lock": {
    "path": "lock.json",
    "tree": "staged-node",
    "platform": {"os": "windows", "arch": "x86_64"}
  }
}
```

Paths are relative to this configuration file. For a TAR member pin, also supply `archive` with the local publisher TAR path. The executor verifies the published checksum and selected member against the staged executable before checking the copied tree. Choose either `node_lock` or the `programs` and `pins` form. Use the same exact platform in the project request's `site.platform`. For `site.tools`, give Node's exact version from its lock entry and the digest from the selected platform pin. The executor stages a copy and probes the exact entry using the run environment. For a ZIP pin, it relies on the lock for publisher provenance and measures every staged file using the pin's program list. The local executor checks the copied tree before each run and again before accepting its output. It supports the OS and architecture pairs reported by the runtime probe, with GNU libc where reported. Pins that require musl or an emulated host have no matching runtime in this executor. A broken lock binding refuses the batch. Both native project commands exercise and reuse floor-pinned and lock-pinned results separately.

The child environment contains a limited set of runtime variables, including the Windows system root under the upper-case key Python uses. The executor tests also check that ambient Node options are excluded and include the captured test output when a pass or timeout is missing.

For a directory-producing run, pass the built native output reader as the local executor's argument after its site configuration. The site fixture uses the binary built by the repository matrix. Before starting the tool, the reader opens the run's source root and each fresh retention destination. After the tool exits it copies through those held roots and hashes exactly the retained stream, including entries for empty subdirectories. Missing optional directories are omitted. Missing required directories, a failed backend or invalid output cancel the report. An unavailable backend prevents starting a run that declares a directory. A run that declares a single file is never started: only whole directories come back from here, so it ends `unavailable`, with the reason. Retainers inherit the executor process group or job. The executor publishes the staged directory only after all copies finish. An interrupted staging directory has a `.pending-` prefix and is never named in a report. The reference host opens a separate reader on the project before the execution and checks the retained bytes before forwarding the report.

Executor reports use the measured digest for a fixed pin and the site's floor key when the measured version meets that floor. The fake-queue tests check that a mismatched request cannot change either reported key.

The driver applies the provider's individual wall limit when supplied. It records a timeout before continuing to the next case. The executor reports it only after the queue has confirmed completion of the batch. Partial kept artifacts are discarded and the case output remains available for diagnosis.

Each job is sent with a request key of its own, a random value `tools/host.py` puts in place of `{request_key}` in `batch_command`, which passes it to the queue client as `--request-key`. The queue keeps a job when the client's wait is lost, as when its broker restarts while the job runs, and asking again with the same key returns that job, queued, running or finished, instead of starting a new one. So when the client exits other than 0 and no end marker was fetched, `send_job` clears the fetch destination and waits a minute, so a broker that is restarting can answer, and runs the same command again under the same key, at most three attempts in all, printing a line for each. Nothing in the job's bundle changes between attempts, since the queue refuses a key that already binds other inputs. A job collected this way is judged by the usual rule: complete only if the client exits 0 and the end marker lists exactly the cases sent. A job that ended badly on the queue is only reported again; it is not new work. The three attempts are a minute apart, so a broker that is still restarting after the last of them leaves the job's cases cancelled as before. A site command without `{request_key}` is run once, as running it again would start a new job. The local executor (`local-executor.json`) runs cases on the CI machine without a queue and has no `batch_command`, so it takes no request key. Issue [345](https://github.com/sloik/dodona/issues/345).

For a separate resumable executor trial, configure the site-local queue client,
socket, worker Python and an enrolled queue job under `queue_session`. The
enrollment supplies the job's `id`, `project` and manifest `digest`. The adapter
checks the matching row against its Linux process's real and effective UID before
advertising the store identity. Configure that identity as `submission_executor`
and choose `executor_transport: "session"` for the trial. A queue operator's read
access to another principal's job cannot admit that namespace.

The session stages one run with its full immutable description and uses its
submission key as an explicit queue request key. It returns the admitted job ID
as the handle. Polling a completed job requires both the matching fetched row
and the driver completion marker before the adapter publishes the captured
output. Queued and running jobs leave the handle open. The adapter reports loss
only for the bound handle and an explicitly terminal unsuccessful queue state.
An unavailable queue, a missing capture or an expired output leaves the report
unresolved. The protected Model workflow continues to select the batch adapter.

The site executor tests exercise a lost acknowledgment and recovery with a
persistent queue double. The repeated handle and the captured result alone
would also occur under a deliberately repeated start. The test rejects that
case by consulting the double's start record. A protected executor trial needs
its own worker-side observation. [Recovery work item](https://github.com/sloik/dodona/issues/157).

The native workflow input reads `policy.toml` from the protected push commit. It can validate the policy and record the commit and digest with the reduced policy. Each request compares that artifact with its own checkout before it can start a provider. Both requests use the same writer, policy, tool pins and ledger. The site's two-hour minimum batch wait allows time for queue admission ahead of the one-hour queue job limit and preserves each case's own limit.

The model result gate requires a current pass for every case listed in the protected models and agreement between the two native reports. It pairs each newly run case with its transcript and recomputes the key of its captured output. The ordinary model judge checks each exit and expected outcome. A run that reuses every result still needs the full current inventory and agreement.

The model, mutation and self-status checks compare a run's answer with the status command's in every field that both have. Only a run reports `counts` and `not_answered`, so these two stay out of the comparison. If a kernel refuses the mutation or the combined trace request, the message quotes the refusal's detail, so it stays on one line.

The dump plan contains only state-dump work. It reuses a dump when its existing key matches and the state file is still present. The model obligations are planned by native `run`.

The protected workflow builds a static ARM64 seed and checks the archive digest before invoking it on the project runner. The digest travels as the plan job's output, not in the artifact beside the seed, so replacing the archive cannot replace its digest too ([issue 236](https://github.com/sloik/dodona/issues/236)). It keeps the native ledger, captured outputs and both provider transcripts with the run. The hosted comparison reads that ledger with the second kernel and validates those transcripts before publishing the next retained ledger. The verifier accepts a native run report with an integer zero for `known_unsupported` and also accepts retained reports from before that counter was added. The checked model report also requires each authored case for intent 0006 criterion 1 to resolve to a current pass and contribute to its bounded assurance. An omitted link or a lower derived level refuses the report before the ledger is kept.

The Windows kernel job produces and uploads the provider judge logs. Each log records the checkout, measured platform, engine and suite. The counting job waits for both Windows jobs and the full Linux and macOS jobs to pass. It verifies the installed Node version against `DODONA_NODE_FIXTURE_VERSION` before reading evidence. The pull request run uploads `conformance-evidence-preview`; the protected push uploads `counted-mutation-evidence` for issue 7.

The workflow downloads each named receipt and keeps each shard log in its own artifact directory for the current checkout. The [mutation evidence collector](mutation_status.py) reconstructs the receipts against the committed manifests, then stages the Node checks of the receipts and modeled defect witnesses. Each receipt counts the manifest's unit-witnessed defects beside the kit catches, with their own named witnesses (issue 253). It uses the actual intent files and validates the policy from the protected push checkout. The Rust kernel writes the sampled evidence and both native status commands must read the same result. The kept artifact contains the source identity, run and status reports, ledger, transcript and the captured test bytes for all three checks and their planted defects. [Source and artifact controls](test_mutation_status.py). The platform jobs keep their six [named provider judge logs](provider_receipts.py). The consumer checks the source, outcomes and declared skips from all three platforms before counting criterion 2.


The full Linux and macOS jobs and the Windows kernel job publish separate
`vector-evidence-<platform>` archives. Each contains the Rust build record
and one receipt per kernel and vector family. The producer checks its source
and the built executable before and after the judge. The consumer reconciles
the retained build record and the committed judge and JavaScript source
identities with all four receipts. The hard-criterion counting job starts after the Linux
and macOS matrix and the Windows kernel job, and downloads those three exact
archives. Its protected push artifact is `counted-platform-vector-evidence`.
Its pull request artifact is `platform-vector-evidence-preview`.

The protected combined trace also downloads the three Linux, macOS and Windows
archives from its own Repository run. It stages the inputs under `out/platform-vectors/`
and records the three hard criteria in a separate sample ledger. Both status
readers must retain the current source identity and the exact obligation
preimages. The combined artifact retains the native run and status, ledger,
source manifest, provider transcript and captures under `platform-vectors/`.

The [provider guide evidence job](guide_status.py) stages the committed guide,
schemas and reference documents. It validates every worked wire message with
the pinned JSON Schema validator and binds the result to the staged input
hashes. The Rust kernel records the two sampled checks and both native status
commands read the result. The pull request preview keeps
`provider-guide-evidence-preview`. The protected push keeps
`counted-provider-guide-evidence`. A separate authoring exercise follows
protected delivery.

The protected combined trace runs the same guide validator on its own
checkout and stages the guide checks under `out/provider-guide/`. This keeps
their inputs separate from the schema-check binding. It records the two hard
criteria in a separate sample ledger.
Both combined status readers must count the exact guide manifest and
validation bytes at sampled assurance. The trace archives those inputs,
the native run and status, the provider captures, and the ledger identity.

The conformance evidence job also keeps the [self-grant status sample](self_grant_status.py) for intent 0006 criterion 2. It reruns the selected sound status cases in both native kernels and reconciles the required named witnesses from the same checkout's Rust and JavaScript mutation archives. The `self-grant-evidence` artifact contains the input manifest, sound case observations, provider capture, native run and status, ledger, and transcript. This artifact and the Linux schema sample describe their own ledgers and scores. The staged evidence directory holds `self-grant-source.json` and `intent-schema-source.json` as separate manifests. Each archive still carries its own manifest as `source.json`.

The Linux qualification job runs the [intent schema evidence producer](intent_schema_status.py) with the pinned validator and Node runtime. It stages the committed intent files and worked amendment, seals their schema and validator input identities, and records the result through the native kernels. The `intent-schema-evidence` archive retains the 0006 criterion 3 sample, its validation receipt and the matching run, status, ledger and transcript.

The Repository workflow stages the current claim inventory and the case references in the conformance catalogue. The claim coverage check reads the committed model properties and named scenarios through the Node provider. A script that a claim only names is staged with `.txt` after its name: under its own name the provider could take it for one more test ([decision 0085](../../decisions/0085-each-node-test-file-is-one-check-and-its-verdict-is-nodes-own.md)), and the count refuses a check that it doesn't expect. A job of its own, Count claim and output trial evidence, makes this count and the output trial's at the start of a run. Both read nothing that another job makes, so they don't wait for the planted defects. The `claim-coverage-evidence` artifact carries the source identities, native run and status, ledger, transcript and capture. The project also stages, for every model the inventory names, its `expected.json` and its configurations, and intent 0002 itself: the claim defects check reads which planted cases criterion 2 binds and the model provider accepts, and the claim runs check reads which cases criterion 3 binds. The three checks give intent 0002 criteria 1, 2 and 3 sampled evidence. Criterion 2 also keeps the planted-defect model cases, and criterion 3 keeps its model runs. While a modelled claim has no planted defect of its property, or a property of it has no bound run, the matching check fails and this step refuses to count the criteria.

The protected Repository workflow counts all three intent 0006 criteria in one report on hosted Linux ARM. A scheduled reconciler sweeps protected main revisions, newest eligible first, so a revision whose trace cannot finish never holds newer ones back ([issue 400](https://github.com/sloik/dodona/issues/400)), and traces a revision once both producers succeeded for its exact SHA, in either order. Each attempt first uploads a marker, `intent-trace-attempt-<sha>`, and of the ready revisions the sweep takes the one tried the fewest times, the newest of those, so a revision whose trace failed doesn't hold older ones back either ([issue 236](https://github.com/sloik/dodona/issues/236)). The reconciler binds both producer run identities to the joined report and records them in its inputs, refuses a producer from another revision, workflow, event, or one that did not complete successfully, binds the run whose planted defects a Repository run cites, and publishes the SHA-named trace once, after rechecking that no trace appeared while it counted. A revision whose trace name an artifact from another run took is refused while the sweep goes on to the next one ([issue 236](https://github.com/sloik/dodona/issues/236)). Every run that refuses one warns of it, and a run that published no trace then ends failed so the refusal is seen. A run that did publish one ends successful, because only a successful run's trace counts and the next sweep would refuse it otherwise ([issue 433](https://github.com/sloik/dodona/issues/433)). A waiting tick publishes nothing and says so in its summary. Every push to protected main starts the Model workflow so the reconciler can find that revision's receipt, including after fixture-only changes. The Model workflow keeps one concurrency group that never cancels a run in progress, so two runs never extend the kept ledger at once. GitHub holds only one waiting run per group, though, so when a third push arrives while a run is in progress, the waiting run is cancelled. Its revision then has no Model receipt and gets no trace (66f8ed63 on 2026-12-21, after three merges within a minute; [issue 236](https://github.com/sloik/dodona/issues/236)). The reconciler's schedule is hourly, but GitHub started it only three times on 2026-12-21, so a trace that matters is still started by dispatch. The two samples execute through one Node binding with both sets of inputs, so their start identifiers are distinct in the combined transcript. Each sample keeps its own source manifest. Both native status readers then evaluate the sampled ledger together with the original Model ledger. A missing current Model result, a mismatched sample or a disagreement between the readers stops the combined report. The `intent-trace-evidence-<sha>` artifact keeps the fresh sample ledger and transcript, the source manifests and the combined status. It also publishes the exact staged project the combined status judged (decision 0048 slice 4): every staged file that differs from the protected commit and every ledger byte under `staged/<path>`, their identities in `inputs.json` beside both producer run identities, and the final native `request.json` reading exactly those ledgers, so the owner can rebuild the project from the commit archive plus the published bytes. Only `dodona.toml` may extend a commit file, and the trace never supplies `records/owner.ledger`; a staged file replacing another commit file stops publication. The published request states the trace's clock (decision 0062): the reconciler reads the second its own run started, as GitHub reports it, and passes it as `DODONA_TRACE_STARTED_AT`. The final status request carries it as `as_of`, so a delivery recorded from the trace takes its time from it, never from the commit's own time. Without that variable the trace refuses before it reads anything, and a request without a whole-second `as_of` is never published. Only commits from that change on publish a clocked trace, since the reconciler runs the traced commit's own scripts. The job runs the two Node checks and the native status readers. Model evidence comes from the sealed ledger.

The native model requests use the canonical identity of the status policy decoded from the verified protected-commit artifact as their reference. The reduced policy includes the SHA-256 identity of the original file, so an unapplied authored field still affects the comparison. The kernel compares that identity with the policy input it accepted. Model and self-status verification require both identities to match the protected policy.

The model job stages both native status reports, the protected policy bytes, and the sealed model ledger as inputs to a Node obligation. The local executor admits Node only. The kernel reuses each model result and records one passing check, and one caught planted defect for each entry of the check's sidecar, in a separate ledger. The other kernel reads both ledgers and must reproduce the combined report. The counted result must lift intent 0001 criterion 2 from no credit to sampled credit, and its effective check links must resolve to the one passing self-status obligation and its caught planted defects. The artifact includes the sealed inputs, the new ledger, and its transcript.

The protected combined trace fetches the successful Model artifact for its checkout. It reconstructs the seven self-status inputs, the sidecar among them, and compares their bytes with the producer's bundle. It checks the original producer result before staging the self-status ledger. The final status requests read the model, self-status and both fresh sample ledgers together. Both kernels must agree, and criterion 0001/2 must retain sampled credit from the exact self-status obligation preimage. Missing input, a different revision or a changed preimage stops publication. The uploaded trace pairs the native report with the identities and bytes of its staged files and input ledgers and with the request that judged them.

The Repository workflow also records the output trial: intent 0001 alone, so that its children's criteria do not join its score, with the trial record, its check and the check's planted defect. Criterion 0001/3 is a soft gate, so the trial's rate never decides delivery; the check fails only on a record that is missing, short or inconsistent, and prints each model's rate. The combined trace stages the same inputs under `out/output-trial`, judges them in a project of their own that reads only intent 0001, and must count the fresh sample for 0001/3, linking it and its planted defect exactly, as a soft gate at `sampled`.

The combined trace stages the exact inputs of the claim-coverage check under `out/claim-coverage` and runs it separately from the other Node samples. The staged paths keep ownership of the original model files with the model binding. Both readers must count the fresh claim results for criteria 0002/1, 0002/2 and 0002/3 against the same obligation preimages. Criterion 0002/2 must link the claim defects sample and each of its planted defects once, and otherwise only passing planted-defect model cases from outside `out/claim-coverage`. Criterion 0002/3 must link the claim runs sample and each of its planted defects once, and otherwise only passing model run cases from outside `out/claim-coverage`. The combined artifact retains the separate claim ledger, transcript, source manifest and captured output.

The combined trace stages the exact inputs of the mutation evidence checks under `out/mutation-evidence/` and runs all three intent 0005 criteria separately from the other Node samples. It reconstructs both kernels' mutation receipts against the committed manifests and shard logs, and reads the provider judge logs from all three platforms. The staged paths keep ownership of the original model files with the model binding, so the staged copies of the model expectation files and kernel scenarios live under the mutation root. Both readers must count all three criteria at sampled assurance on one revision against the same obligation preimages. A wrong-revision receipt, a missing provider result, an obligation that did not pass or credit given by another check stops publication. The provider guide, platform vector and mutation readers also refuse an obligation preimage without input targets, with a message that names the evidence. The combined artifact retains the separate mutation ledger, transcript, source manifest and captured output.


## What a planted-defect shard may read

A shard runs in a tree that holds only the files [shard-inputs.json](shard-inputs.json) lists, as they are in the commit under test. The checkout and its `.git` are removed before the runner starts ([decision 0067](../../decisions/0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md)). So a file nobody listed is not there, and it can't change a result unnoticed. If a judge starts to need another file, its shard fails, and the file belongs in the list.

The script that builds this tree runs from a folder of its own. The folder holds only the script and the one module it needs, both taken from the commit. Python looks for a module beside the script before it looks into its own library. So if the script ran in the checkout, a file beside it that nobody listed, with the name `argparse.py` for example, would run in the shard as well, and no digest would show it ([decision 0089](../../decisions/0089-a-pull-requests-planted-defect-run-may-be-cited-when-git-shows-its-files.md)).

What vouches for the shards runs in such a tree too. The job that looks for a run to cite and the two summaries build it first, and start every script in it with `--checkout`, which names the checkout to ask git about. The evidence collectors and the trace run in a checkout of `main`. So nothing there may run in the place of a module that a script imports: no file or folder with such a name, no link, no submodule and no compiled file. Lint and `gap_no_file_stands_in_for_a_module` refuse them.

- **What the digest covers.** `shard_tree.py build` writes the commit, the digest of the files as written, the runner's image, the versions of Rust, Node and Python, and `inputs`, one digest of the files and all of those. Each shard's log gives it on its second line, `inputs sha256:...`, after `source <commit>`, and the mutation receipt repeats it. When the shards of one kernel did not all run the same inputs, for example on two runner images, they still count, and the receipt's `inputs` is `null`.
- **A file that is missing without an error.** A judge that skips a case because a file is absent still passes, with fewer cases. So each shard keeps what every judge reported for the unchanged kernel. The job `Unchanged kernels in the full checkout` runs the same judges once with every file present. The two summaries compare them, and any difference fails them.
- **That this can fail.** The same job builds the tree without one judge tool, without `tools/canonical.py` and without one scenario, in turn. Each run must fail or report something else.
- **What is kept.** Every shard uploads `shard-outcome-<kernel>-<shard>-<attempt>`, whether it passed or not: its inputs, the judges' reports and all it printed. The comparison uses the last attempt of each shard.

Not prevented: a read by absolute path, from the home folder or over the network. A judge that prints only counts can skip one case and repeat another unnoticed.

## When a run cites another run's planted defects

The planted defects are most of the work of a full run, and many runs repeat them over inputs that did not change. So the job `Look for a run to cite` runs first (decisions [0067](../../decisions/0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md) and [0089](../../decisions/0089-a-pull-requests-planted-defect-run-may-be-cited-when-git-shows-its-files.md)). It measures its own machine, builds the same tree as a shard, and looks at one run, the nearest that planted its own defects and succeeded:

| This run | Where it looks |
|---|---|
| A push to `main` | Back through `main`'s first parents, as long as the listed files are the same. At each commit: its push, then what the pull request merged there had run before |
| A pull request | The same, beginning with its own earlier runs |
| A manual run | Nowhere. It always plants every defect |

GitHub names only the head of a pull request's run, not the merge that ran. Such a run is passed over unless git shows which files it had:

- The head, merged with each commit of `main` it can have met, always gives exactly the listed files of the commit that cites.
- None of those commits of `main` differs in a listed file under `.github/`. So a pull request can't vouch for itself with a changed workflow or script.
- None of those merges held a file, listed or not, that neither that commit of `main` nor the merge into `main` holds. So a pull request that adds a file and takes it out again after a full run plants once more.
- Every pull request that had been opened from that branch when the run began goes into `main`, and its base was never changed or rewritten.

After a squash or a rebase merge, the head isn't in `main`'s history. After a fast-forward, no commit of `main` merges it. In all three cases nothing of that pull request is cited.

`cite_run.py` cites the run only if all of this holds:

- Its receipts carry the same `inputs` digest. This is compared before any log is fetched.
- Its logs and receipts are still kept, arrive as they were uploaded, and reconcile again.
- No completed miss over that digest is on record: no push or manual run on `main`, and no run at a commit that a pull request has brought into `main`, finished a shard in any attempt that printed `MISSED` or `MISLABELLED`. For a pull request, its own earlier runs count too. It doesn't matter what other files `main` has held since. This is looked up last. A shard that failed in the planting and does not say what it found stops the citation too, if its run can have had these files.

In every other case the shards run, and the job says why in its summary. If the job itself fails, they run as well.

**What a citing run leaves.** It keeps the cited receipts and logs as its own artifact, `cited-planted-defects`, with `citation.json`: this commit, its digest and toolchain, and the cited run's number, attempt, commit and head. The commit is what the receipts name: for a pull request that is the merge that ran, and the head is what GitHub names. Nothing in the receipts or logs is rewritten, so they still name the commit that ran. The two planted-defect summaries pass over the skipped shards only when the lookup succeeded in the same run and `cite_run.py check` accepts the artifact again. The collectors of the mutation and self-grant evidence read that artifact in place of the run's own shards, and refuse a run that has both.

**When all jobs of a run are run again.** GitHub keeps what the earlier attempts left. So a lookup that cites nothing puts a note, `no-citation.json`, in the place of an earlier citation. And if an earlier attempt planted the defects itself, the lookup cites nothing, even if only a failed shard's findings are left. Otherwise the run would have both, and end red with nothing wrong. A lookup that runs out of time leaves the note as well. One that never gets a machine leaves an old citation where it is, and running all jobs once more replaces it.

**In the trace.** The reconciler asks GitHub again for the cited run and for a miss that was on record when the citing run looked, and asks git again about a pull request's run. It then binds the cited run beside the two producers, under `cited`. A trace whose shards were cited from any other run is refused.

**When GitHub doesn't answer.** It gives up on a question that takes it about ten seconds, and an answer can break off. Then the lookup and the trace ask twice more. What GitHub refuses isn't asked again. A list that changes while it is read, such as the jobs of a run that is still going, is read again, twice at most, and never used as it is.

**Known limits.**

- A miss older than 90 days cannot be found, because GitHub no longer keeps it. Whoever can delete a run deletes its miss as well.
- A miss that finishes after the lookup does not undo that citation, but stops the next one.
- A miss isn't looked for if its pull request was squashed or rebased, or went into another branch than `main` when it ran.
- If `main` is ever moved onto a branch that had merged it, without a merge commit, nothing is cited any more: what `main` pointed to before then stands beside its line. The lookup names such a commit.
- The lookup and its tests need git 2.38 or newer, for `git merge-tree --write-tree`.

To see a digest's result fresh, start the workflow by hand.

## Planted defects of the Node checks

Each Node check behind a required criterion has a sidecar beside its test that names its planted defects ([decision 0056](../../decisions/0056-a-node-test-names-its-planted-defects-in-a-sidecar.md)). Every collector here stages the sidecar with the test and adds it to the binding's `match`, since the provider reads only the binding's files; the self-status sidecar is kept in `conformance/project/` and staged into `out/self-status/`. A planted defect is an obligation of its own, `<check>::defect:<name>`, that expects a violation, and its run must end in the test's own assertion failure.

The counters read the expected defects from the staged sidecar bytes, not from the report. A criterion counts only when its check passed and each of those defects was caught: a passed obligation whose preimage expects `violated`. The criterion's `checks` pattern ends in `*`, so it links the check and its defects, and the counters require exactly that set; the score still counts each criterion once. A missing, extra or uncaught defect, a sidecar with none, or a defect that does not expect a violation refuses. In the combined trace a bundle sits under `out/`, and a sidecar's `file` is relative to the project root, so the trace restages each sidecar with the bundle's folder in its file paths; the claim-coverage manifest therefore leaves the sidecars out. Each defect's captured output is kept beside its check's as `criterion-N-defect-K.txt`.

## Re-running jobs no runner started

GitHub's hosted macOS runners often never start a queued job. Twenty minutes or more later GitHub cancels it, and the whole run fails ([issue #318](https://github.com/sloik/dodona/issues/318)). [Re-run abandoned jobs](../workflows/rerun-abandoned-jobs.yml) runs on protected main every fifteen minutes, or by dispatch for one run ID. It judges the runs of the four workflows with a macOS job (Repository checks, Static analysis, the Metrics tool self-test and First run) that failed in the last 12 hours. The judge, [`rerun_abandoned.py`](rerun_abandoned.py), reads only the API's run and job records; nothing from a run is checked out or run. The job holds `actions: write` and `contents: read`, and the workflow grants nothing else.

A run's failed jobs are re-run, once, with `gh run rerun --failed`, only when all of these hold:

- The run concluded `failure` on its first attempt. A run abandoned again on a later attempt is left for a person, and the summary says so.
- Every job that did not succeed or was skipped is one no runner ever started: `cancelled`, with an empty `runner_name`, `runner_id` 0 and an empty `steps` list. Otherwise it is a summary job (`lint`, `checks (windows)`, `planted defects (first kernel)` or `planted defects (second kernel)`) that ran, failed only at its first step, the gate testing the results of the jobs it needs, and needs only jobs that succeeded or were abandoned, at least one abandoned. A job that ran and failed stops the re-run.
- For a pull request, the run belongs to a pull request of this repository that is still open, and no newer run of the same workflow exists for the branch. Re-running a replaced run would cancel the newer one, since a pull request's runs share a concurrency group that cancels.

Just before each re-run, the workflow rechecks with the same lookups (`rerun_abandoned.py recheck`) that the run is still a completed first attempt, that its pull request is still open and that no newer run has replaced it since the judge looked; otherwise it leaves the run alone and says why. Each run is judged on its own: a run the API cannot answer for, such as one deleted in the window, is named in the summary and skipped, the others are still judged and re-run, and the judging step fails at the end.

A run that a person cancels, or that a newer push to the same pull request replaces, concludes `cancelled`. Its queued jobs show exactly the abandoned shape. At job level the API cannot tell a deliberate cancellation from a runner that never started; only the run's conclusion does. All 18 first attempts with an abandoned job that were re-run by hand from 15 to 16 December concluded `failure`, so a run that concluded `cancelled` is never re-run. If GitHub ever ended an abandoned run `cancelled`, it would be left for a person; if it ever ended a deliberately cancelled run `failure`, that run would be re-run once.

The summary lists each judged run, its unsuccessful jobs with conclusion, runner and step count, the decision and the reason. The workflow uses a schedule, not `workflow_run`: `tools/check_repo.py` and zizmor refuse that trigger, as for the trace reconciler ([decision 0049](../../decisions/0049-a-scheduled-reconciler-joins-the-protected-combined-trace.md)). `gap_abandoned_runs_are_rerun_once` holds the workflow to these limits, keeps the judge's summary table in step with the workflow files, and replays recorded shapes through the judge.

## How the work went

`process_metrics.py` measures this repository's pull requests from the GitHub API, numbers only (issue #320). It reports, for each PR merged in a window:
- hours from opening to merge;
- CI runs on the branch while it was open, and re-run attempts;
- jobs that never got a runner, by the same test as `rerun_abandoned.py`, over every attempt of each run, leaving out runs cancelled as a whole (a newer push cancels the older run, whose queued jobs look the same);
- merge commits on the branch, which are mostly the base merged in;
- review rounds, and hours to the first review.

It also gives the median and worst of each, as Markdown: `python3 .github/site/process_metrics.py --repository OWNER/NAME [--days N] [--until ISO]`. It judges nothing, ratchets nothing, and no kernel reads it. It is the data a weekly note on the process can be written from. Its tests, `test_process_metrics.py`, run offline on recorded API shapes and are part of `tools/check_repo.py`.

## Historical start observation

Dispatch [Static checks on the project runner](../workflows/oracle-static.yml) from protected main and set `observe_historical_queue_job` to true.
The repository's observation enrollment secret contains only the ID, project and manifest digest of one completed queue job whose captures and exits have been matched to a protected Model archive. The socket secret selects the existing local queue socket. The runner must authenticate as the enrolled job's owner.

The probe reads the admitted unit's manager records during the job's submitted-to-completed interval. It requires a matched start and success with the same boot and manager job ID, plus an invocation ID on success. A second attempt, even if it later failed, makes the probe unresolved. The log records whether the owner and start pair matched and gives a redacted diagnostic for the stopping stage. A journal access refusal, an empty interval and an incomplete manager pair have separate diagnostics. The journal process uses the C locale for stable diagnostic text. Raw journal records and enrollment values stay private. [systemd journal field reference](https://www.freedesktop.org/software/systemd/man/257/systemd.journal-fields.html)

This dispatch establishes whether the runner can read a historical observation. Live restart qualification has its own observation interval and a duplicate-start control.

## Pull request check selection

[Decision 0065](../../decisions/0065-select-pull-request-checks-by-input.md) proposes two routes, and [decision 0068](../../decisions/0068-a-draft-pull-request-runs-no-heavy-checks.md) a third for drafts, which is decided first. Each affected workflow runs [the same classifier](ci_scope.py) on a hosted Linux runner. The trusted document and metrics comparisons run independently in both cases.

| Change | Repository checks | Other work |
|---|---|---|
| Only the root README, CONTRIBUTING, provider or decision index, numbered decision records, Markdown directly under docs/reviews or docs/research, or the metrics, static checks and gap checks guides | Once on Linux | Skip platform builds, mutation shards and the judges of the unchanged kernels, evidence previews, linters, metrics self-tests and [the first-run page](../workflows/first-run.yml) |
| Any other path, including a mixed edit, provider guide, specification, intent, tool, workflow or unknown file | Full platform suite | Existing full qualification. The first-run page is followed on Linux and Windows, and on macOS only on `main`, whose runners are few |
| Any change, while the pull request is a draft | Once on Linux | Skip the same work as the prose route. The required summaries run and fail, naming the draft, so a draft can never look qualified. Marking it ready for review starts the run its change needs |
| Main push or manual run | Existing checks for that event | No reduction, except that a push may cite the planted defects of an earlier one, as a pull request may (see above) |

A draft's failed summaries belong to that run and are not re-run: a re-run reads the same event and fails again. When the classifier cannot tell whether a pull request is a draft, it fails, and so do the summaries. Converting a ready pull request back to a draft starts no run, so results from while it was ready stay visible, green ones included, until the next push.

A successful classifier compares both committed diffs with rename detection off. The merge commit is built on the current tip of the base branch, so the classifier takes that tip from the merge's first parent, requires the pull request's recorded base to be its ancestor, and compares merge-base to head and first parent to merge; a recorded base that is not an ancestor selects full work. A shallow checkout, empty diff, ambiguous merge base, unexpected parent, non-regular file or executable mode selects full work. A Git error fails the job. The checks workflow also requires the document route to finish the repository checks before releasing its dependants.

The required summaries use stable job names. They skip only after successful document selection. On all other routes a failed or skipped worker cannot satisfy its summary. The Linux and macOS summaries require the complete two-platform matrix. Windows still requires both completion markers. The two shard summaries still reconcile their receipts, after comparing the judges' reports with those of the full checkout, or verify the citation that stands in for them. The abandoned-run judge tracks those dependencies. The first-run page has a summary too, `first run`, which the ruleset doesn't require yet: every open pull request needs that job first. A skipped summary produces no qualification evidence. See [GitHub's required check guidance](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/troubleshooting-required-status-checks).
