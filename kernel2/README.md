# kernel2

A second dodona kernel, written in JavaScript for Node.js (20 or later) using only Node's built-in modules. There are no packages, no build step and no lock file.

It is an independent implementation: it was written from the project's documents and its conformance kit alone, without reading the first kernel (`kernel/`, in Rust), the reference path check or the model files under `spec/`. If it and the first kernel ever disagree on an input that both pass the kit, the kit is missing a scenario.

It does what the kit can judge: obligation and intent status, the planner, assurance, trees, attempts, platforms, decisions, the canonical encoding and the path check, and, as a host, a provider session and one check taken through a provider and an executor to a verdict ([decision 0033](../decisions/0033-a-kernel-hosts-providers.md)), and the status of a whole project from its project file, its providers and its ledgers ([decision 0034](../decisions/0034-a-kernel-runs-a-project-and-reports-its-status.md)). It is not a usable dodona.

The `key` command refuses with `unknown-field` any field the core-key preimage definition closes: at the top level, in `provider`, and in each entry of `inputs.tools` and `inputs.artifacts`, `x-` names included. Only `inputs` accepts names that start with `x-`, as the record schema does. The same check decides whether status counts an evidence record.

Native evidence records the submitted key and canonical digest of each accepted run report in order. It includes the measured capture digest when a report names one. Retained ledgers without these receipts remain readable.

A batch run with `submission_executor` flushes each batch's keyed preparations before starting its executor. A failed append withholds that batch. With `executor_transport: "session"`, the run requires a configured `ledger_writer` command and records each acknowledgment before polling. It resumes a saved handle and permits a fresh key after confirmed loss of the exact old handle. The native probe catches continued polling of a confirmed lost handle. The lost-acknowledgment mutation checks that recovery reuses the prepared entry and the original job. The [native restart probe](../conformance/README.md#how-a-projects-run-is-judged) also checks that a mismatched platform or tool digest is rejected before the verifier sees the report, and that matching reports for the same handles can still complete.

Project runs save valid unsupported reasons with the same input-identity check and ledger append used for evidence. The report keeps the obligation unknown and exposes the stable reason code. On later runs a matching key is skipped and reported in `known_unsupported`; an edit that changes the key allows the check to run. The project-run judge also catches a native plant that turns an executor error into a durable unsupported reason.

## Running it

Each command reads standard input and prints one JSON object, except `session`, which reads nothing.

    node kernel2/dodona-kernel2.js scenario     one conformance scenario
    node kernel2/dodona-kernel2.js canonical    a JSON text, to its canonical form and hash
    node kernel2/dodona-kernel2.js path         {"hex": "..."} to accepted or refused
    node kernel2/dodona-kernel2.js path-set     {"paths": [...]} to the colliding pairs
    node kernel2/dodona-kernel2.js states       single states, as tools/check_states.py sends them
    node kernel2/dodona-kernel2.js check        one check, from a provider to a verdict (conformance/README.md, "Host checks")
    node kernel2/dodona-kernel2.js run          run a project's checks and record completed verdicts;
    node kernel2/dodona-kernel2.js status       a project's status (conformance/README.md, "How a project's status is judged");
                                                it answers every input with one object and exits 0, a refusal included
    node kernel2/dodona-kernel2.js session --deadline-ms N --max-line N --max-log N -- <provider command>
                                                one provider session (conformance/README.md, "Session")

Every command reads input nested at most 64 levels deep, counted as the wire counts them, except `scenario` and `states`, which read 128 (issue 210). Deeper input is refused the way the command refuses input it cannot read: `canonical` and `key` answer `too-deep`, `check` `bad-input`, `status` and `run` `bad-input`, `ledger-append` `bad-request` (its depth counted over the whole request, the outermost object at level 1, so depth outside `body` counts too), and the others exit 2. The strict reader, the conversion to plain values and the canonical writer each keep a stack of their own, so a text 100,000 levels deep is refused, not a stack overflow.

Every command prints its answer through one function. If that write fails, for example because whatever read the output has gone, the command exits 1 on purpose: never 0, and not 2, which means input the command could not handle (issue 207). `test.js` starts `canonical` and `check` with their output already closed and requires that exit with nothing on standard error.

The provider and the executor are commands the kernel is given; it names no tool. To end every process a provider or an executor started, the kernel starts each in a process group of its own on Linux and macOS and ends the group. On Windows, where Node can make no job object, it ends first: `taskkill /T` on the command while the command still holds its id, then the command itself, before anything is read. Only then does it confirm, from the process table (`Get-CimInstance Win32_Process`): it ends what the table shows below the command and reads again, until nothing started from the command is left, since a process keeps its parent's id after the parent has exited. A process counts as below another only if it was created after it, so a reused id cannot bring in an unrelated process. Confirming has one total bound of 60 seconds, apart from any deadline ([decision 0051](../decisions/0051-a-host-reports-a-teardown-it-cannot-confirm.md)). `endTree` never throws for a teardown it cannot confirm: it reports why (`not-read`: the table could not be read in time or at all; `exit-status`: the reader exited other than 0; `empty`: it gave no process; `survived`: a process was still there when the bound ran out; `out-of-time`), and each caller answers `teardown` in place of a good ending: a session `{"outcome": "error", "reason": "teardown"}`, a check the verdict `error` with the reason `teardown`, the status and run commands the refusal `teardown`, a batch executor `error` with the reason `teardown` for every check of its batch, which no automatic retry (`check_retries`) takes: the run records what else it reached and then refuses with `teardown`, naming those checks. A reason reached before stands. On Linux and macOS the group is ended by one signal and nothing is read, so a teardown there is always confirmed.

The Windows teardown cannot be made to fail by any kit case without a fault input in a request, which decision 0051 forbids. `test.js` judges it with the system `processes.js` confirms against replaced inside the module (`useSystem`, for tests only): a scripted table that cannot be read in time, exits other than 0, comes back empty or keeps a survivor; the order of ending and reading; the one bound, on a fake clock; a session and a check with real processes whose table cannot be read; and a chain whose middle process exits while the table is read. The three planted defects decision 0051 names (a session reporting `ok` after a failed teardown, the table read before the tree is ended, confirming past its bound), one more for each place a check or a session executor maps its teardown to an answer (the executor's, the provider's and the output reader's, each failing alone), and the status command's and the run's places (a provider after its answer, the ledger writer, the output reader, and a batch executor's `teardown` that no retry takes) are 13 of the 15 unit-witnessed planted defects in `defects.json`, under `unit_defects` (issue 253). The other two are about a ledger lock that is being removed, a state only Windows keeps (issue 255). Each names the test in `test.js` or `test-run.js` that must reject it; `plant.js` plants it in a copy and runs that test alone, on both runs, after it passed on the unchanged copy, and counts it in `unit_caught`, separately from the kit catches, so a defect only a unit test rejects is still a miss by the kit and C20 keeps its meaning. What `taskkill /T` does to a real tree is assumed, not observed: on macOS and Linux the Windows path runs only against the scripted table.

The other session and check tests in `test.js` judge what is answered, with real providers and executors, and confirm against a table that can be read (`quietTable`). On Windows they used to depend on how fast the machine lists its processes: one hosted run took longer than the bound and turned a test of the protocol red (issue 334). The real table now has one test of its own. It ends a real process and the one that process started, requires both to be gone, and prints how long the confirmation took, or why there was none. It accepts an unconfirmed teardown only when the table could not be read (`not-read`) or read in time (`out-of-time`) and the whole bound was spent, which is the answer decision 0051 asks for then; a table that fails at once, a survivor or a process still running fails it. What the `session` and `check` commands answer when the teardown must be confirmed is judged in `test.js` on Linux and macOS, and on Windows by the provider and check judges.

Both hosts refuse as `bad-manifest` a manifest naming a protocol version other than the `0.2` their `hello` offered — a check through `manifestProblem` in `host-rules.js`, a `decision.index` session through `manifestProblem` in `session.js` (issue 335). Both hosts judge a provider's answer to `obligation.check` with one function (`shapeProblem` in `check.js`). The answer must carry exactly one of `next` and `final`, and never `declared`. A provider cannot declare inputs of its own because no host builds them into the key, so such an answer is refused as `neither-or-both` (issue 225).

Both hosts read an executor's output through one reader (`firstLineReader` in `check.js`): up to and including its first line feed, and never more than 16 MiB, the line feed counted (issue 211). An output that passes the cap with no line feed is not read further. The executor's process group is ended then, and the check, or every check in the batch, is `error`. Lines a provider writes ahead of the host, for example while the host waits up to a day for an executor, are held to 64 lines or 16 MiB. After that, the provider's output is paused until the host reads them, so none is dropped and the wait cannot fill memory. No kit case judges that bound; `test-run.js` does.

For directory outputs, `check` and `run` start the supplied `output_reader` command before any provider. The reader holds the project root and remeasures the retained tree. The kernel checks the portable entry list and tree identity against the executor report. The host checks a complete `run.result` frame against the advertised UTF-8 byte limit before any bytes are sent. The run transcript records the frame only after it has been admitted for writing.

## Judging it

From the repository root:

    python3 tools/run_kit.py -- node kernel2/dodona-kernel2.js scenario
    python3 tools/run_vectors.py -- node kernel2/dodona-kernel2.js canonical
    python3 tools/run_path_vectors.py -- node kernel2/dodona-kernel2.js path path-set
    python3 tools/run_harness_check.py -- node kernel2/dodona-kernel2.js scenario
    node --test kernel2/test.js
    node kernel2/test-normalization.js .ucd
    python3 tools/run_attest_check.py -- node kernel2/dodona-kernel2.js scenario
    python3 tools/run_provider_cases.py -- node kernel2/dodona-kernel2.js session
    python3 tools/run_check_cases.py -- node kernel2/dodona-kernel2.js check
    python3 tools/run_status_cases.py --jobs 3 --kernel <the first kernel> -- node kernel2/dodona-kernel2.js status
    node kernel2/plant.js
    node --test kernel2/test-plant.js

The unit tests that start the host assert its exit status before reading the answer, so a host failure is reported with the status and the stderr cause instead of as a JSON parse error on empty stdout.

The `run` command uses the status command's project snapshot, keeps only checking provider sessions open and records completed verdicts in the selected ledger. The project-run judge compares its report with the subsequent `status` report and verifies that current results are reused. Focused tests for the scheduling and ledger paths run with `node --test kernel2/test-run.js`.

The planner scenario can record an artifact digest for a producer's current key. A consumer that asks for an artifact receives the digest under the producer's current key. The kit reads the selected staged file to check the bytes. [Planner scenarios](../conformance/README.md).

The tree scenario runner validates parent links before answering any step. It counts hard gates through each subtree and forgets every descendant when a branch is removed. The intent and tree scenarios share one hard-gate floor: `min_hard_gates`, at least 1. A policy that gives no `min_hard_gates` has the floor 1, in status scenarios too; one that is not a whole number makes the scenario invalid and is refused whole.

The single-check and project hosts share the [directory output check](../protocol/README.md#directory-outputs). It enumerates the retained tree and hashes each file before passing its report to the provider. A mismatch ends the check in error.

A site can set `batch_wait_floor_ms` in the run request to extend the wait for the executor. The kernel applies the 24-hour cap and preserves the run limits supplied by the provider.

Each status report validates the preimage of an evidence record once, then applies the existing obligation, writer, platform and key rules to select records for each obligation. The unit suite checks both the bounded validation work and the rejected-record count.

The status scenario reads each intent's confirmation, then folds counts, open work and hard failures from leaves to roots. Each root applies the policy's hard-gate floor. A child uses the floor of one in its own subtree. The project and run reports expose the coverage behind that verdict. The floor an act must reach is `floorFor` in `acts.js`: the one the policy states or, for a kind it leaves out, the default of [decision 0077](../decisions/0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md). `gradeAct` in the same file puts an act at `self` when the `id` or the `session` of either party is empty, and keeps the claim its facts make ([decision 0076](../decisions/0076-an-empty-identity-earns-no-separation.md)). [Status scenarios](../conformance/README.md#status-scenarios).

`plant.js` copies the kernel, plants defects from `defects.json` one at a time, and judges each copy: the kit defects by the judges, and the `unit_defects` by the unit test each names, counted separately as `unit_caught` beside the kit's `caught` (issue 253). Changes to a host or project status module go to the judge for that module first. A rejection counts when the judge reports a complete tally and the same named case rejects on replay. The scenario judge counts `scenarios`, the ledger judge counts `checks`, and the core-key, canonical and path judges count `vectors`. Host-check and status count `judged` with skips tallied separately. The remaining judges count `cases`. If only the unit tests reject a copy, the kit reports a miss. A copy that cannot load is broken. The worker restores each mutation and removes its temporary copy. The CLI supervisor owns the batch directory, removes it after the worker exits and publishes the worker's summary after cleanup. A worker crash, invalid completion receipt or cleanup failure returns 2. The supervisor records ownership before admitting the worker. The [kit recovery command](../conformance/README.md#recovering-a-stopped-batch) can reclaim its work after both processes exit. `test-plant.js` exercises the judge logic with fake subprocesses and the supervisor with live test workers.

The status judge uses the first kernel's `scenario` command to recompute the report. Build the first kernel in release mode from the repository's `kernel/` directory, or name its executable with `DODONA_OTHER_KERNEL`. `DODONA_STATUS_JOBS` controls case concurrency and defaults to three. `node kernel2/plant.js FILE...` tries the defects in the named files. The runner starts its judges through `DODONA_PYTHON` when set, or through `python3` on Unix and `python` on Windows.

The repository checker detects missing source anchors from `defects.json`. For example, the cross-platform assurance defect changes the evidence supplied to the level calculation while keeping the literal obligation name as an own property.

A defect with a `witness` must produce a repeated rejection from that exact judge and case. The validation witnesses cover a held ledger lock, a provider deadline and project status input. A different named rejection leaves the defect uncaught. The host witnesses also require a completed mismatch when run-description validation is removed and when the provider child survives shutdown. The cleanup mutation anchors on the provider shutdown sequence because the directory reader has its own cleanup.

The collision scenarios resolve shared definitions from a supplied complete index and hold work until collisions have been published. [Collision scenarios](../conformance/README.md#collisions-scenarios).

Native project status and run report binding-scoped collisions and unresolved touch references when a definition index is configured. For a criterion with project scopes they credit only the scope of the project's own name and bind the configuration and scopes into its baseline; eight planted defects, each with a named status case, guard that rule ([decision 0048](../decisions/0048-confirmations-bind-to-the-project-that-resolves-checks.md)). [Native project cases](../conformance/README.md).

Status includes the authored condition and limit in the deferred criterion’s baseline. No check closes a deferred criterion: its observation stays open after ordinary passing evidence, and one that states no schedule an observation can meet reports `invalid_schedule`. Without a check, only a schedule that can be met covers it ([decision 0075](../decisions/0075-a-schedule-covers-a-deferred-criterion-nothing-checks.md)). A failed or conflicting check behind it makes the project `failed`, whatever the observation shows. Its deadline uses the first matching owner delivery and a caller-supplied UTC clock. Once confirmed, the schedule names the confirming act and first delivery by identity. An eligible observation records its exact target, time and separation before the dated gate closes. A qualifying owner grant can revise the effective condition or limit. The schedule keeps its first delivery, publishes the effective criterion, and requires a fresh observation recorded after the grant.

The project status raises the doubt that a deferred gate's clock has not started or cannot run only for a schedule that is `unrecorded`, `clock_missing`, `policy_blocked` or `invalid_schedule`, read from the report's schedule states. A `pending` gate raises no doubt, and an `overdue` one is left to the status rules. Unresolved runs that must agree, and criteria that declare what no status rule reads, are doubts of their own ([contract](../conformance/README.md#how-a-projects-status-is-judged)). The planted defects that raise the doubt for a pending gate and drop it for an unrecorded one name the native cases that catch them.

The project status compares the policy with the reference on the line it names ([decision 0055](../decisions/0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rules 1 and 2). It raises the doubt that the policy was not compared with the reference it names when the policy's `reference` (`main` when left out) is not the request's `reference_line`, when the request names no line, or when the comparison is unavailable, a null reference identity or none given. Otherwise, when the comparison is `differs`, it raises the doubt that no change of policy counts unless the owner's ledger holds an agreed `change-policy` act whose target is the judged identity, graded at or above the `change-policy` floor of the reference policy, which the request hands over as `reference_policy` under the identity it names ([decision 0074](../decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)). Without that policy no act counts, and one with another shape or identity is `bad-input`. No act is not an act at `self`. One request gives at most one of the two, after the doubt about criteria no status rule reads and before the amendment and ledger doubts. Eighteen planted defects, each with a named status case, guard the rules.

The varying scenarios count distinct terminal results and compare agreement with the declared threshold after every slot is filled. [Varying scenarios](../conformance/README.md#varying-scenarios). The live status baseline includes the declared binding and counts. An ordinary verdict leaves the varying link open. The configured minimum run count and exact agreement percentage govern whether the sample can start. Status judges recorded assignment and result entries against the current sample target. The run command writes assignments before dispatch and keeps the accepted result with its execution receipts.

Model plants name their executable mismatch witnesses in the manifest. A shared plant uses `model_witnesses` to associate additional model cases with scenarios. Every named witness must reject on both runs. The persistent executor judge also plants acceptance of an extra field on a finished reply.
The [bounded restart model](../spec/CLAIMS.md#modelled-in-executor-boundaryexecutorrestarttla) links three plants to abandoning the prepared submission, replay with a different key and resubmission despite a saved handle.

The optional retry budget restarts only checks with transient outcomes in the same project run. See decision 0041.

Project status can explain an unknown obligation using the latest unsupported record for its exact writer, platform and key.

## Unicode

The path rules are pinned to Unicode 15.1. The kernel does not use Node's `normalize`, case conversion or Unicode property classes, because those follow whatever Unicode the platform carries. `unicode-tables.js` is generated by `gen-unicode-tables.js` from the official data files; its header names the version and the SHA-256 of each source file.

    node kernel2/gen-unicode-tables.js <directory with the Unicode 15.1.0 data files>

The data files are not committed. `test-normalization.js` runs every line of `NormalizationTest.txt` through the kernel's NFC and NFD.

## Layout

One module per area (`evidence.js`, `intent.js`, `plan.js`, `assurance.js`, `tree.js`, `attempts.js`, `platforms.js`, `decisions.js`, `canonical.js`, `strict-json.js`, `paths.js`, `unicode.js`). The host is `session.js` and `check.js`, with `wire.js` (reading messages), `processes.js` (starting and ending commands) and `host-rules.js` (the rules of a check, pure functions). The rules are pure functions. `project-status.js` is the `status` command: it reads the project and its ledgers, hosts a session with each provider through the host modules, and computes its report with the same status rules as `scenario`. Only `dodona-kernel2.js`, `ledger-file.js`, `project-status.js` and the host modules read or write. The `scenario` and `states` commands call the same rule functions. The status rules use one object predicate for evidence records and scenario inputs. [Run 20](../spec/runs/run-20/every-state/) records the retained-state comparison after that consolidation. Input is read into own data properties (`plain.js`). Every map a scenario kind or the `status` and `run` commands build keyed by a name from the input is written with `plain.js`'s `put` as an own data property. Lookups that could reach an inherited member, such as the plan's obligations and definitions, the scenario kind and the command name, read only own properties. So `__proto__`, `constructor` or `toString` is an ordinary name for a definition, an obligation, a criterion, a key or a platform. A few membership tests still use `in`: comparing evidence inputs, and attestation fields in acts. There an inherited member gives the same answer as a missing name. The evidence and platforms scenarios named in issue 204 judge this in the kit. The intent criteria map, the plan's reads, the scenario kind and the command name are judged by unit tests in `test.js`, each with an in-test planted copy that brings the fault back.

Project `status` applies all ledger entries in order and renders only the final report. The public `scenario` command still renders a report after each step. The first-report defect stops project status after the first step. The native status judge must reject it when two ledgers are read in order.

The JavaScript planted-defect runner accepts `--shard INDEX COUNT`, with zero-based positions in the full manifest. Each shard runs the unchanged baseline and repeats every credited named rejection. Its summary marks the selected inventory only. The repository workflow requires all JavaScript shards to succeed. The runner tests compare the eight shards against a full serial fixture inventory by name. A planted omission at position 8 made this comparison fail.

The lock-wait defect has a named held-lock witness. The judge keeps its lock in place through the requested wait and checks the refusal timing and the ledger bytes.

The hosted mutation shards use `plant.js --shard INDEX COUNT --witness-log FILE`
to retain one JSON record per named catch and a completion footer. Each
record keeps its witness names as an array, including names with commas.

With `--judged FILE` a shard also keeps what every judge reported for the unchanged kernel: its closing report and the
lines that name its cases. `--unchanged-only --judged FILE` does that and plants nothing. A judge that skips a case
because a file is absent still passes, with fewer cases, so the workflow compares such files ([decision 0067](../decisions/0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md)).

The status kit checks amendment grant order, each grant’s counted flag and verified independence for the required confirmation and matching acts.

The project status and run fixtures keep an unresolved authored amendment visible as a project doubt, including after the run rereads the ledger. The reconfirmation scenarios preserve exact grants in history while judging the current baseline.

Native status applies an exact owner-granted gate delta to a confirmed baseline in ledger order. The kit checks grant order, atomicity, refusals, authority and the effect on assurance.

The varying-criterion mutation names the direct kernel scenario that rejects reusing an ordinary pass. The native status fixture also exercises this rule.

`ledger-append` answers only after its entry is written whole and flushed. A write that comes back short is carried on, and a write that fails or makes no progress cuts the file back to the entries it held. The command then answers nothing and exits 2 (protocol/ledger.md, "Appending"). The kit has no case for a short write, so `test.js` judges it, with an in-test planted copy that takes one short write for the whole entry. Once its wait is spent, an append answers `locked` if the lock was seen held at any attempt, and `not-writable` if every attempt to create the lock failed with a permission error and no lock was ever seen: a folder that cannot be written, which no waiting clears (issue 209). The run command's appends report the same reason under `ledger-not-written`. A ledger append can supply `if_previous` to preserve the reviewed head. The comparison runs under the ledger lock. [Ledger format](../protocol/ledger.md).

The direct amendment scenario rejects a move to a deferred gate when the grant supplies no schedule.

Project status emits the current assurance level for every effective criterion in `criterion_levels`. A criterion's `not_applicable` must be a list (`bad-answer` otherwise). Each distinct member is carried once into the judged criterion, sorted by its canonical text. The scenario's baseline carries it as given, so a confirmation covers it. No status rule honours it yet, and its project doubt stays (issue 249). A declared observation reports `asserted` assurance. A criterion with any pairing below the policy's `match-check` floor shows at most `asserted` (decision 0055 rule 3); a pairing with no agreed match-check act is at `self`, and a floor of `self` caps nothing (decision 0063). Every obligation that is not itself a planted defect reports `non_vacuous` (`shown`, `not-shown` or `none-planted`) from the obligations whose `defect_of` names it; with `minimum.non_vacuity` on, a passed obligation counts for a criterion only when it is `shown`, and a planted defect obligation is not asked for defects of its own (decision 0055 rule 4).

The self-status parity test reads both native reports and their exact policy and ledger bytes. It rejects matching reports that omit an intent and checks both the model inventory and the protected policy identity.

Native project status and run can compare the canonical identity of the accepted policy input with a supplied reference. The conformance cases keep policy drift visible alongside a passing result and preserve an unavailable reference. The input can bind the full authored file identity even when it contains unapplied fields.

The executor-routing plants redirect work to the alternate fixture executor. The receipt judge checks both executor logs for ordinary dispatch and for a batch that does not finish.
