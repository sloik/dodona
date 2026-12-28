# Provider protocol

Draft **0.2**. The native project commands implement obligation enumeration, checks and intent indexing. The schemas also describe planned capabilities. Below version 1.0 there is no compatibility promise between versions.

A provider is a separate program ([decision 0003](../decisions/0003-providers-are-separate-processes.md)). The kernel starts it and the two exchange JSON messages over standard input and output.

## Framing

- UTF-8, one message per line, delimited by a single line-feed byte. A carriage return before it is a protocol error, as is a byte-order mark.
- A maximum line length, announced by the kernel in `hello` as `max_line_bytes`, counted in encoded bytes without the line-feed. A provider checks a line's length before writing it and never prints a longer one: an answer that would not fit becomes a short `error` with the request's `id` and code `internal`, its `detail` saying the answer exceeds `max_line_bytes`, which ends the session like any other `error` and says why in the log (an `error` too long for its own `detail` is shortened the same way, keeping its code), and a manifest that would not fit, having no request `id` to answer under, is not sent at all — the provider exits without answering, as it does when no offered version is one it speaks.
- Standard error is drained continuously, capped in size, stored as a log attachment and never interpreted.
- Bulk data, such as tool trees, build outputs and blobs, never travels in a message. It is passed as files in a working directory private to the run.
- The opening exchange includes an echo test with non-ASCII and control characters, so an encoding fault ends the session before any work is done.

## Session

1. The kernel sends `hello` with the protocol versions it speaks and its limits.
2. The provider answers with its [manifest](provider-manifest.schema.json), naming one of the versions `hello` offered; offered no version it speaks, it exits without answering.
3. The kernel sends requests, each with an `id` and a deadline. The provider answers each with a result or an error carrying the same `id`. The kernel drives; the provider never initiates.
4. The kernel sends `shutdown`, or closes the stream and terminates the provider's whole process tree.
   When a write times out, the Python reference host stops the provider tree and waits for the pending write before closing the input stream.
   The reference host also waits for each reader to finish before closing its pipe, for both standard output and standard error.

A line that is no message of this protocol, a mismatched `id`, an answer that arrives after its deadline and an `error` message in place of an answer end the session; a check in flight in it is `refused`, with no verdict, and a project run is refused whole. A manifest or an index that [the contract](../conformance/README.md#host-checks-rules-a-schema-cannot-express) refuses, for its shape or for a field that its schema does not name ([decision 0103](../decisions/0103-a-field-that-nobody-knows-in-a-providers-message-is-refused.md)), ends the session too, and the project gets no report. A `next` or `final` that is refused costs only its own check: that has no verdict, and a run goes on with the others. A provider that cannot decide a check says so in a `final`. A recorded enumeration result retains each obligation's declared `inputs` as sent. The stage-0 host copies the obligation before separating those paths from its internal representation and supplying the matching file references to a check.

## Capabilities

| Capability | Request carries | Result carries |
|---|---|---|
| `intent.index` | Intent and amendment files, and the obligations every binding enumerated | Intents: the whole text, owner, worker, criteria with the obligations that check each, gates, children, what each touches, and for a criterion with project scopes the scopes and the authored patterns each link matched (the schema requires `patterns` on every link of a scoped criterion and forbids them otherwise). A criterion without scopes can name in `unmatched` the authored patterns that match no obligation, so that the report can ([decision 0082](../decisions/0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md)); amendments |
| `decision.index` | Decision files | Decision nodes: status, governed names, supersedes |
| `definition.index` | Claimed files | Definitions: name, identity, dependencies, granularity, materialising files |
| `obligation.enumerate` | A binding and its indexed definitions | Obligations: name, specified-by, targets, kind, expectation, planted-defect link, configuration, the files a check may read |
| `obligation.check` | One obligation with its inputs materialised | A run description, or a final verdict with evidence |
| `artifact.build` | A build obligation with its inputs materialised | A run description, or final output identities |
| `conformance.check` | A specification, an implementation or artifact, a mapping | A run description, or a final verdict with method and trusted base |
| `run.submit` | `submit` with a key and run description, or `poll` and `cancel` with a handle | The accepted handle or the current outcome |
| `tool.resolve` | Tool name, constraint, platform | Version, tree digest, requirements, upstream source; on request, the tree |
| `store.blob` | An identity, or a file | A file, or an identity |

## Checks that need tools

Verifiers, builders and conformance checkers never start tools ([decision 0007](../decisions/0007-execution-backend-is-separate-from-the-verifier.md)). The exchange is a loop:

1. The kernel sends the obligation.
2. The provider answers `next` with a **run description**, or `final` with a verdict.
3. For `next`, the kernel submits the run to the configured executor, waits for it by handle, and sends the provider the exit status and the output files.
4. Back to step 2.

A directory result uses the held-root contract from [decision 0040](../decisions/0040-directory-output-reads-use-held-roots.md). For `check` and project `run`, `output_reader` supplies the exact backend command as an argument list. The host opens the retained-output root before it starts a provider and rejects an unmeasured directory.

A complete run-result request must fit the byte limit announced in `hello`, excluding its terminating line feed. Hosts encode the frame as compact UTF-8 JSON. The host refuses an oversized frame as `too-long` before writing it.

Every run in the loop is recorded in the evidence. The evidence key is fixed by what the host was given before the first run. Every run in a check may name only tools and inputs already in the key; anything else ends the check in `error`. A provider cannot declare further inputs yet. [Decision 0006](../decisions/0006-evidence-key-and-trusted-base.md) allows it before the first run is submitted; no host builds a declared input into a key, so until one does a host refuses an answer that carries `declared` as `neither-or-both`.

A **run description** (see [messages.schema.json](messages.schema.json)) names: the program as an exact file inside a pinned tool tree, the argument list, the input files, the declared outputs, limits, the target platform, and the tool digests expected. The executor's final report names the platform and tool digests it actually ran; any difference is an `error`. Both have to be measured where the run takes place. A platform copied from the request or from a settings file can never differ from the one asked for, so a run on another machine would go unnoticed ([issue 544](https://github.com/sloik/dodona/issues/544)). The reference host reads the site executor's platform only when a run needs it, so importing the host does not need the site binding.

## Schemas

| File | Describes |
|---|---|
| [common.schema.json](common.schema.json) | Identities, names, platforms, verdicts, status, strength, isolation, capability names |
| [provider-manifest.schema.json](provider-manifest.schema.json) | What a provider announces |
| [project-evidence.schema.json](project-evidence.schema.json) | The body of an evidence entry appended by native project `run`, with ordered run receipts, how the runs were isolated, and definitions for recorded sample assignments and results |
| [stage0-evidence.schema.json](stage0-evidence.schema.json) | The body of a retained evidence entry written by the Stage-0 model host, including recorded tool measurements when present |
| [evidence-record.schema.json](evidence-record.schema.json) | The richer draft evidence entry. Check and conformance records require `strength`. Build records omit it |
| [provider-fixture.schema.json](provider-fixture.schema.json) | Draft: the small project a verifier's author ships beside it, and the verdict a correct provider gives for each obligation there. [How to write one](../docs/writing-a-provider.md#the-fixture-you-ship) |
| [act-record.schema.json](act-record.schema.json) | One act of judgement, with what is needed to grade how separate the actor was from the work |
| [messages.schema.json](messages.schema.json) | Every line on the wire: hello, the manifest answer, request, result, error and shutdown envelopes; the request and result body of every capability; the run description and the executor's report; what the indexers and enumeration return |
| [project-amendment.schema.json](project-amendment.schema.json) | A recorded amendment delta, its reason, grantor and judgment ticket. The intent provider result refers to this schema. |
| [project-intent.schema.json](project-intent.schema.json) | The decoded front matter of a project intent and its touched paths. The Markdown source reader also checks layout and the displayed table. |
| [project-intent-criteria.schema.json](project-intent-criteria.schema.json) | The decoded `criteria` value in a project intent file, including the ASCII digits in criterion IDs, fields for deferred gates, sample counts keyed by varying check pattern and check patterns scoped by project name (decision 0048) |
| [lock.schema.json](lock.schema.json) | The lock: providers and tools pinned to exact versions, one digest and entry point per platform, upstream source, requirement closure |
| [policy.schema.json](policy.schema.json) | What must pass: required obligations and intents, the least level that a criterion has to show, by its gate, whether a check must be shown able to fail, the gate floor, acceptable providers, executors and record origins, the separation floor per kind of act (one left out takes the default of [decision 0077](../decisions/0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md)) including the minimum run count and agreement percentage for varying samples |
| [project-status.schema.json](project-status.schema.json) | The implemented native project status output and refusal, with the judged scenario, the strength behind each pass, what keeps a criterion below the level policy asks for, per-link progress and unresolved varying samples, optional binding-scoped touch reports, coverage and stated project verdict |
| [status.schema.json](status.schema.json) | The draft agent-facing status report, with its error object and codes. A passed project report identifies the policy it was judged against. An obligation may say which `kind` of record decides it: a decided check states its strength, of code or of a specification alone, a build never does, and one that gives no kind is held to what a check must state |

The implemented project status report exposes `deferred_unresolved` for a project with a deferred criterion. It is true while an observation remains open, also one whose criterion states no schedule. The per-criterion schedule reports the delivery, due time and deadline state, and `invalid_schedule` where the criterion states no schedule that an observation can meet. `status.project` is `failed` when a check behind a hard or a deferred criterion of a required intent has failed or conflicts, whatever the observation shows. Once confirmed, the schedule also identifies the confirming act, criterion and selected delivery. A closed schedule reports the observer, observation identity, time and separation. The [ledger format](ledger.md) defines delivery records.

A status can show `weakest_link: null` when its evidence level is `none` and no link is known. A recorded separation act names its fact source. When the report uses the default `self` level and has no act to name, the source can be `null`.

Native reports provide `criterion_levels`, the current level of each effective criterion. `shown` gives the lowest of these levels, and `weakest_criterion` in it names the first criterion at that level, not the one criterion that is shown. Older reports call that key `criterion`. A declared observation reports `asserted` assurance. Older reports can omit the map. `no_code_checked` names each criterion for which no check looked at code, with the level that its checks reach and whether its owner has confirmed that it is about the specification itself ([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)). Without that confirmation the criterion's level is `none`.

A native status or run request can include `reference_policy_identity`. The kernel computes the identity of the accepted status-policy object from its canonical encoding. The optional `policy_comparison` includes the computed identity, the supplied reference and the comparison, and where the two differ `change_identity`, the identity of the change from one to the other. The site supplies the reference. If it provides `policy.authored_identity`, the canonical comparison includes that identity of the full authored file. Policy doubts for unapplied fields still apply. Beside it the request carries `reference_line`, a string: the name of the line the site read the reference policy from, never taken from the judged policy ([decision 0055](../decisions/0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 1). The policy carries `reference`, the line it names, `main` when it leaves it out. A request whose line differs from the policy's, that names no line, or whose comparison is unavailable (a null reference identity, or none given) is doubted; a policy that differs from its reference is doubted unless the owner's ledger holds an agreed `change-policy` act whose target is `policy_comparison.change_identity`, graded at or above the reference policy's `change-policy` floor (rule 2), and no later act of that kind agrees to another change or refuses this one ([decision 0084](../decisions/0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md)). An act that names only the judged policy, as acts did before decision 0084, approves nothing. For that the request carries `reference_policy`, the reference policy in the form the judged policy has, read together with its identity: a kernel refuses one whose identity is not `reference_policy_identity`, and without one no act counts ([decision 0074](../decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)). No schema in this folder describes the status request; [conformance/README.md](../conformance/README.md#how-a-projects-status-is-judged) gives its shape.

Two documents sit beside the schemas: the [configuration reference](../docs/configuration.md) for `dodona.toml`, and [writing a provider](../docs/writing-a-provider.md), a walkthrough with a worked session whose every JSON line validates against these schemas.

Written beside the schemas: the [canonical encoding](canonical-encoding.md), the [path check](path-check.md) and the [digest of a tool tree](tool-tree-digest.md), each with test vectors in the conformance kit, and the [ledger file](ledger.md), whose exact bytes the kit holds. Still to be written or decided: the bodies of ledger entries other than evidence and acts (the ledger file keeps an entry of any kind, and a submission or an outcome has no schema), the agent interface beyond `status` (the shapes of `resolve`, `index`, `plan`, `run`, `explain`, `review` and `reproduce`), the file format and location of the lock, and the file format of the policy (dodona's own `policy.toml` is TOML with the keys of the policy schema, which is not yet a decision: [configuration](../docs/configuration.md#policy)). **A kit judges a provider**, `conformance/provider/run_provider_kit.py`, in three parts ([decision 0072](../decisions/0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md), [how to run it](../docs/writing-a-provider.md#judging-your-provider)): its session and its messages, against this document and these schemas, and its verdicts, against a fixture the provider's author ships, through both seed kernels. A result that says `session, wire and answers judged` covers all three. Whether the fixture itself is right it cannot tell. The rules below about what a run may name are judged only as far as the fixture's checks reach them, by the kernels, which refuse such a run. CI judges both seed kernels with the conformance kit. The native project status and evidence shapes have executable schema checks for both kernels. A provider receives a named capture only after the host remeasures its bytes. The richer status and evidence formats remain targets. [Current conformance scope](../conformance/README.md#not-yet-in-the-kit).

## Rules a schema cannot express

A schema is a first filter. [The provider kit](../conformance/README.md#how-a-provider-is-judged) holds a message to all of it. A kernel looks at the shape of what it reads, and refuses a field that the schema does not name ([decision 0103](../decisions/0103-a-field-that-nobody-knows-in-a-providers-message-is-refused.md)). It also holds to these rules. A breach refuses the check or ends the session, with no verdict and with the reason the [conformance kit](../conformance/README.md#host-checks-rules-a-schema-cannot-express) names:

- **Wire parsing is as strict as the canonical encoding.** A message with a repeated key, a number that is not an integer, a lone surrogate, or nesting deeper than 64 levels is refused. When the check host gives a reason, it reads the whole line. A UTF-8 line that breaks off inside a value is `malformed` even if a decoder reached its depth limit first. Only a line with no other fault gets `too-deep` ([reading in a check](../conformance/README.md#host-checks-rules-a-schema-cannot-express)).
- **Every path passes the [path check](path-check.md)**, not only the pattern in the schema. A program path must lie inside the tool tree it names. The same holds for the starting directory of a run and for the path part of a `${tool:NAME}/PATH` argument.
- **A tool is one the provider declared.** A run description that names a tool missing from the provider's manifest, in its program or in an argument, is refused.
- **A run reads what its check is about, and nothing outside.** A run description must list as inputs every file its obligation names, and must target the platform the check was asked for. An argument that contains a character that can start or join a path (`/`, `\`, `~`, `@`, `$`, `%`, or `..`) must be, exactly and as a whole, one of the run's input files or one file of a declared tool. A word that is not a file may hold printable ASCII characters only, so a look-alike of `/` or `..` is refused too. The stage-0 host allows no environment variables, and no output may have the name of an input. So a path hidden inside an option, such as `-config=/etc/passwd` or `-I..`, is refused because of its characters, whatever the option is. A plain word that happens to be the name of some other file cannot be told apart from an option, and whether a run actually reads the files it was given cannot be seen from its description at all; confining the run to its own files is the executor's job.
- **The verdict is the provider's reading.** The host checks that a verdict rests on a run that exited, within the strength declared. Whether exit status 1 means a failure or a violation found as expected is the provider's to say, and a provider that reads it wrongly is wrong in a way no host can see. That is why a provider is part of the trusted base of every result it gives.
- **A run's inputs are in the key.** A run description that lists an input the check was not given is refused.
- **Every file is re-hashed.** The identity a provider gives for a file is recomputed from its bytes.
- **An answer matches its request**: same `id`, same capability, and an `id` that was asked.
- **A verdict rests on a run.** A final `passed` or `failed` with no run behind it is refused.
- **Strength has a ceiling.** A result may not claim a stronger rank than the provider's manifest declares.
- **A run that did not exit ends the check.** A run that timed out, was cancelled or exceeded a limit ends the check in `error`; the provider is not asked to interpret it.
- **Every run uses only what is in the key.** What an earlier run of the same check produced reaches the provider in that run's report, never as an input of a later run ([host rule 9](../conformance/README.md#host-checks-rules-a-schema-cannot-express)).
- **A provider cannot confirm an intent or grant an exception.** Those come only from act records with tickets the kernel issued.
- **Each run of a check is submitted under its own key**, which includes its number, so a repeated run is never answered from an earlier one.

## Tool trees

A tool is pinned as a whole tree. How the digest of a tree is computed, and which trees have none, is in [tool-tree-digest.md](tool-tree-digest.md), with vectors. A check request may carry the listing of a tool tree, if every name in it passes the path check. The stage-0 host's tool descriptors currently carry the digest alone.

A draft lock entry lists one pin for each exact platform it covers. The offline fixtures check the full platform object, including whether `libc` or `emulated_on` is present. The platform schema requires `emulated_on` to differ from `arch`. [Draft lock schema](lock.schema.json).

The Stage-0 generator writes draft locks from a publisher executable, a verified ZIP matching a complete staged tree, or a verified TAR member that constitutes a single-program tree. The TAR pin records `archive_member` alongside the publisher checksum and canonical tree digest. The schema check validates locks with each pin form produced by the generator. [Configuration example](../docs/configuration.md#generate-a-draft-lock-from-staged-releases).

### Directory outputs

A run can declare `"directory": true` on an output rooted at its relative `path` in the staged run. A report for it gives the declared path, the workspace-relative `stored` location, `directory: true`, the complete `entries` list and its `identity`. Entries give their path relative to that directory. An entry of kind `file` also gives the identity of its bytes. Kind `directory` names a subdirectory, including an empty one. A directory with no entries has an empty listing. The identity is the canonical identity of `{"directory": 1, "entries": LIST}` with entries sorted by the canonical path order. The portable path check and collision rule apply. Links and other file kinds have no directory-output identity.

An optional directory may be absent. A missing required directory, changed tree, duplicate directory result or result for an undeclared directory is a run error. The host measures the stored tree before forwarding it to the provider. The local executor retains the fully measured tree in its output area.

## The ledger

What a kernel records, it appends to one file. The format, what counts as an entry cut short and what counts as damage, and how two kernels take turns, are in [ledger.md](ledger.md). The conformance kit holds the exact bytes.

## How far a check looked

A final `passed` or `failed` can carry `reach` ([decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)): `finished`, which is `true` if the tool looked at everything it was asked to, and `stated`, a map from names the provider chooses to whole numbers or strings, such as `depth`, `states`, `cases` or `seed`. A `passed` with `finished: false` is refused with `unfinished-pass`. A `failed` can be unfinished, because a counterexample stands however much was left to search. A kernel reads `finished` and nothing else. It keeps `reach` in the evidence and shows it in the report word for word. A result without it is shown as `not-stated`, never as finished.

A provider can say what its results take for granted, in `trusted_base` ([decision 0093](../decisions/0093-a-report-names-what-its-results-take-for-granted.md)): a list of texts, none of them empty. The manifest needs one, and it holds for every result. A final can have one of its own for what this result adds, such as the axioms a proof used. A kernel keeps the final's list in the evidence word for word. The report gives the manifest's list with the binding, and the lists of the results that count with their check. `stated` is `false` there when one of those results has no list, so that nobody reads a missing list as an empty one. No rule judges by them.

## Rules for every message

- Paths are relative, use `/`, and pass the normative path check.
- Commands are argument lists. No message carries a string meant for a shell.
- Sets are sorted as the [canonical encoding](canonical-encoding.md) sorts keys, so equal content encodes identically in every language.
- Numbers are integers. No floating point takes part in any identity.
- No wall-clock time takes part in any identity.

The run command saves a current provider's unsupported reason in the project ledger, or `no-reason-given`. An unknown obligation can report that scheduling reason for the exact current key. Later runs skip a current note and count the skip as `known_unsupported`. For a check that was started and gave no answer, the run command saves an `undecided` entry with the reason and who stated it. The report shows both, and the next run tries the check again ([decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)). Evidence reuse and newly attempted checks have their own counts. [The ledger](ledger.md) defines the record and [the project status schema](project-status.schema.json) defines the report fields.

[Decision 0043](../decisions/0043-recover-submissions-by-key-and-handle.md) describes how the kernel can recover a `run.submit` request before and after the executor supplies its handle. A missing reply leaves acceptance uncertain. The batch host can record its preparations when `submission_executor` identifies the configured executor. The native run command opts into the resumable transport with `executor_transport: "session"` and requires a `ledger_writer` command for [recoverable appends](ledger.md#proposed-recoverable-writer-exchange). The opening manifest must name the configured `submission_executor` as `x-run-submit-store` before sending any submission or poll. Each planned round polls once. The executor returns the original handle on a repeated key with the same run description. It returns `submission-conflict` if that key names different bytes. A poll returns `{state: "lost", handle}` when the executor has recorded terminal loss of that exact handle. An `unknown-handle` error, an unavailable executor or a dropped response leaves the prior submission unresolved.

A native intent headline lists agreed grant records with self-graded grants first. Every record gives the ticket, target, actor, separation and whether it counts. The separation summary reports verified independence when every required confirmation and matching act reaches `apart` or better.

An authored gate grant carries its full `amendment` in the owner act. Its target is the canonical identity of the confirmed `baseline` and the retained `amendment`. Native `judged` includes provider proposals when supplied and the owner acts read from the ledger. The project report counts remaining unjudged deltas. An identical provider copy or the same delta on the opening and closing acts of one ticket contributes no extra count. An older opaque grant remains report-only. A grant exactly bound to an earlier confirmed baseline stays in the ledger. A later qualifying owner confirmation of the current baseline settles a structurally supported historical delta for the same intent and worker. Both confirmations must have a valid act shape, a nonempty ticket and a SHA-256 baseline target. Supported criterion changes name `criteria/<id>/gate`, `criteria/<id>/condition`, or `criteria/<id>/limit_days`. Gate values use their plain names. Schedule values are strings containing canonical JSON for a nonempty condition, a positive safe integer limit, or `null` to represent an absent field. The grant applies atomically against the effective previous values. The intent report exposes changed criterion views in `amended_criteria`. A changed dated schedule retains its delivery and binds its latest grant. An observation can close it only if its ledger record follows both the delivery and the grant.
