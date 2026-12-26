# Seed kernel

A small first kernel, written from [the conformance kit](../conformance/README.md) and [the ledger format](../protocol/ledger.md). It is not a usable dodona: it hosts one provider session or one check at a time ([decision 0033](../decisions/0033-a-kernel-hosts-providers.md)), and runs one project's checks through a site's executor (decision 0034), but has no agent interface. Passing the kit is sampled evidence, not a proof.

It uses the standard library only. Unsafe operating-system calls in `proc.rs` end a process group on Unix or a job object on Windows, and ask whether any process of it is left. On Windows, `project_status.rs` queries the volume and file number of an open file.

Native evidence records the submitted key and canonical digest of each accepted run report in order. It includes the measured capture digest when a report names one. Retained ledgers without these receipts remain readable.

A batch run with `submission_executor` flushes each batch's keyed preparations before starting its executor. A failed append withholds that batch. With `executor_transport: "session"`, the run requires a configured `ledger_writer` command and records each acknowledgment before polling. It resumes a saved handle and permits a fresh key after confirmed loss of the exact old handle. The lost-acknowledgment mutation checks that recovery reuses the prepared entry and the original job. The [native restart probe](../conformance/README.md#how-a-projects-run-is-judged) also checks that a mismatched platform or tool digest is rejected before the verifier sees the report, and that matching reports for the same handles can still complete.

Project runs save the reason of an unsupported answer, or `no-reason-given`, with the same input-identity check and ledger append used for evidence. The report keeps the obligation unknown and exposes the stable reason code. On later runs a matching key is skipped and reported in `known_unsupported`, unless the check has a current result and still owes a varying criterion a sample; an edit that changes the key allows the check to run. A check that was started and gave no answer leaves an `undecided` entry with the reason and who stated it, and is tried again by the next run ([decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)). The receipt judge also catches a native plant that turns an executor error into a durable unsupported reason.

## Commands

The kernel reads one JSON value on standard input, takes the command as its one argument, and prints one JSON object.

| Command | Does |
|---|---|
| `scenario` | Judges a sequence of steps of any kind in the kit: evidence, intent, plan, assurance, tree, attempts, platforms, decisions, acts, status |
| `states` | Judges independent evidence or intent states given in one input |
| `canonical` | Gives the canonical encoding of a value and its hash, or refuses it |
| `key` | Gives the core key of an evidence record from its preimage, or refuses it |
| `path`, `path-set` | Checks one path given as hexadecimal bytes; lists the paths in a set that collide |
| `ledger-read` | Reads a ledger file: its entries and whether its ending was torn, or `corrupt` and the line |
| `ledger-append` | Adds one entry to a ledger file, or refuses with `locked`, `not-writable`, `corrupt` or `bad-request` |
| `session --deadline-ms N --max-line N --max-log N -- <provider>` | Holds one session with the provider command and reports `ok` or the reason it failed. Reads no input |
| `check` | Takes one obligation through the provider command to a verdict, giving each run to the executor command, or refuses the check with the reason |
| `status` | Reports the status of a whole project from its project file, its providers and its ledgers, or refuses it with the reason. Runs nothing |
| `run` | Does what `status` does, checks every obligation with no current result through its provider and the executor command in batches, records the verdicts in the run's ledger, and reports as `status` does, with `counts` and `not_answered`; or refuses with the reason |

A refusal the contract names is an answer, with exit status 0. Anything else the kernel cannot handle (an unknown command or kind, input of the wrong shape, a file it cannot read or write) prints nothing on standard output and ends with a status that is not 0.

The input is read by `json.rs` without recursion, with a set of the keys seen in each object, so the time to read an object grows with its size (80,000 distinct keys take a fraction of a second; the unit tests judge that growth against an eighth-size read on the same machine, so a slow machine alone does not fail them), and is refused if it nests deeper than the canonical encoding allows: 64 levels, the outermost object or array the first, and 128 for `scenario` and `states`, whose judged scenarios carry ledger entries (`json::DEPTH`, `json::SCENARIO_DEPTH`). Depth is judged once the whole text is read, after every other refusal, and nothing deeper than the limit is kept, so a text nested 100,000 levels deep is refused (`too-deep` from `canonical` and `key`, `bad-input` from `check`, `status` and `run`, `bad-request` from `ledger-append`, status 2 with one line on standard error from the others) and never runs out of stack.

The kernel answers every step. A step that has nothing to act on changes nothing: finishing a run that is not in flight, closing a ticket that is not open, naming a criterion, obligation, definition, child, key, platform or intent the scenario does not have, or carrying a gate, verdict, status or level that does not exist. An exception asked for in such a step is reported as not taking effect, at `self`.

## One copy of each rule

- Grading an act is `acts::grade`. Acts scenarios report it; status scenarios count with it.
- The hard-gate floor a policy states is `intent::hard_gate_floor`: absent or below 1 is 1, and a value that is not a whole number refuses the scenario (issue 237). Intent, tree and status scenarios and the `states` command all read it there.
- The floor an act must reach is `acts::floor`: the one policy states or, for a kind it leaves out, the default of [decision 0077](../decisions/0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md). The status rules and the change-of-policy rule both read it there.
- The status of an obligation from the verdicts that count is `evidence::status`, for evidence scenarios, `states` and status scenarios.
- Standalone intent scenarios and `states` use `intent.rs`. The status scenario uses the same criterion check and folds the individual results over each subtree in `status.rs`. A criterion that nothing checks is never met.
- The planner scenario can record an artifact digest for a producer's current key. A consumer that asks for an artifact receives the digest under the producer's current key. The kit reads the selected staged file to check the bytes. [Planner scenarios](../conformance/README.md).
- `tree.rs` validates the parent links in a tree scenario, counts hard gates over each subtree and removes a branch with all its descendants.
- The separation levels are `acts::LEVELS`; the assurance scale is `assurance::SCALE`. The level a status report shows for an intent is on that scale, and an exception in it is graded by `acts::grade` like every other act.
- Identity, core keys and hexadecimal are in `canonical.rs`. A preimage with a field that the definition does not have is refused as `unknown-field`, at every level the definition closes: the top level, `inputs` (which allows names that start with `x-`), `provider`, and each entry of `inputs.tools` and `inputs.artifacts` (`canonical::unknown_field`). In status scenarios an evidence record whose preimage cannot be keyed is rejected, and an entry that is not a record at all is neither counted nor rejected.
- An act record that is malformed is graded `self`. So is one in which the `id` or the `session` of the actor or of the worker is empty, because it names nobody to be separate from; its claim is kept ([decision 0076](../decisions/0076-an-empty-identity-earns-no-separation.md)). Nothing above `helper` is granted unless the check value also covers `kind`, `target`, `result` and `lineage`.

## Hosting providers

`session` and `check` follow conformance/README.md, "How a host is judged" and "Host checks". The provider and the executor are commands the kernel is given; it names no tool. Each is started as the root of a process tree (`proc.rs`), and the tree is ended on every way out, including a panic. Standard output is read by a thread in chunks and cut into lines that are never held beyond the limit; standard input is written by a thread of its own, so that sending has a deadline too; standard error is drained all the time and kept up to its cap (`wire.rs`). The kernel waits on a monotonic clock, never on a pipe. A `run.result` frame that exceeds the advertised UTF-8 byte limit is refused before it is queued for writing. Every session it opens — `session`, `check` and a project run alike — refuses as `bad-manifest` a manifest naming a protocol version other than the `0.2` its `hello` offered (`session::manifest_ok`, issue 335).

JSON from a provider or an executor is read by `jsonread.rs`, without recursion, so a line nested a million deep is read to its end without running out of stack and then refused as too deep: strictly in a check and for an executor's report (the canonical encoding's refusals, in the order they occur in the text, and the depth measured only once the line is read), as plain JSON in a session (a fraction reads as null, the last of a repeated key stands). Nothing deeper than 64 is kept, and a repeated key is found in a set, not by comparing it with every earlier one.

The host's own input, the manifest, the shape of an answer, the numbered rules for a run and the rules for a final are pure functions in `host.rs` (`read_input`, `manifest`, `shape`, `run_fault`, `final_verdict`), each rule on its own line in the contract's order. `shape`, which a check and a run's checks both use, refuses an answer that carries `declared` as `neither-or-both`: no host builds a provider's further inputs into the key. The executor is started in `root` as the root of a process tree of its own, ended when it returns, and waited for the run's `wall_ms` and a minute more, at most 24 hours; its report is its first line, ended by a line feed alone. At most 16 MiB of its output is read, counted up to and including that line feed (`host::REPORT_CAP`, `host::first_line`, used by a check and by a run's batches alike): an executor whose line feed does not come within it is read no further and ended at once, which is `error` for the check, or for every check of the batch. After `shutdown` a provider has a second to exit and is then ended, its answer standing. On Windows a process that cannot be put in a job of its own, or let run once it is in it, is ended and the command fails: nothing runs unconfined. Where the contract leaves a choice: a check reads lines of at most 1 MiB; a manifest that declares no strength for `obligation.check` has no ceiling, so any `passed` or `failed` is above it; a check whose input is not JSON at all is refused as `bad-input`, like one that is JSON but not an object.


### Directory output backend

The site can build the separate native output reader with `cargo build --locked --manifest-path kernel/output-reader/Cargo.toml --target-dir kernel/target/output-reader`. The seed crate keeps its standard-library-only build. The reader opens the source root from its working directory. With `retain DIRECTORY` it also opens a fresh destination before emitting `{"type":"ready"}`. The site waits for that message before launching a tool that can write under the source root. The same support crate builds the separate recoverable ledger writer described in [the ledger protocol](../protocol/ledger.md#proposed-recoverable-writer-exchange).

Each request is one JSON line with `type` set to `measure`, a per-session increasing integer `id`, a relative `path`, and an optional boolean `optional`. A reply carries that request id. A transport failure or an unexpected id ends the reader session. Replies are `measured` with ordered entry paths, kinds and file identities, `absent` for an optional missing directory, or `error`. In retention mode the reader exits after one request. The caller publishes the destination only after a complete success. The backend enforces a 4 KiB input frame, 16,384 entries and 64 MiB of file content per tree. Windows enumerates on the open directory handle through the system directory cursor. The Windows build uses the Foundation and File System bindings from `windows-sys` 0.101 in the separate reader crate. The host still checks the portable manifest and the complete provider frame separately.

The reader streams file bytes through `sha2` 0.11. It encodes each digest byte as two lowercase hexadecimal digits after `sha256:`, including leading zeroes. The kernel starts the configured `output_reader` before any provider and verifies the returned entry list against the executor's report. The reader tests exercise the held-directory boundary, the child process handshake and exact file identities. The site and host contract follows [decision 0040](../decisions/0040-directory-output-reads-use-held-roots.md).

## A project's status

The native report uses the policy hard-gate floor at each root. Every child needs one hard gate in its own subtree. The report includes the root, counts and floor behind a child's verdict. A failed hard check in a required subtree fails the project. An undefined descendant leaves a project doubt. [Tree floor decision](../decisions/0030-the-hard-gate-floor-is-counted-over-the-tree.md).

`status` follows conformance/README.md, "How a project's status is judged", step by step, in `project_status.rs` ([decision 0034](../decisions/0034-a-kernel-runs-a-project-and-reports-its-status.md)). It answers every input with one JSON object and exit status 0, a refusal included. The first rule broken gives the reason and nothing after it is done: every provider's code and every claimed file is read before any provider is started, and a session that said `hello` always ends with `shutdown` and every process of the provider ended.

It holds no status rules of its own. The scenario it judged is run through `status::run`, the code of the `scenario` command, and the report is its last result. Sessions use the check's reading (`wire.rs`, `host::manifest`); ledgers are read by `ledger-read`'s code, so a ledger is exactly as strict here as there. A provider that cannot be confined to a process tree of its own is `provider-not-started`. A claimed file whose name is outside UTF-8 is `unreadable-file`. The kernel compares ledger identity by device and file number on Unix, by volume and file number on Windows, and by resolved path on other systems. On Windows the kernel compares full 128-bit file numbers with both handles open. If either handle cannot supply an identity, it compares resolved paths.

An obligation that leaves out `inputs` may read every file its binding claimed ([decision 0086](../decisions/0086-an-answer-may-leave-its-file-lists-out-and-a-key-holds-one-digest-for-each-list.md)). All such obligations of one answer share one list in memory (`Files`), and the digest of that list is worked out once, not once for each check.

Project status can explain an unknown obligation using the latest `unsupported` or `undecided` record for its exact writer, platform and key. It shows how far a result looked as its provider stated it, or `not-stated`. A project with no ledger entries still has a final status report. If the scenario produces no final report, the kernel refuses with `status-unavailable` before using its coverage. The same guard applies when `run` judges the reread ledgers.

## A project's run

The single-check and project hosts validate [directory outputs](../protocol/README.md#directory-outputs) in `host.rs`. They enumerate the retained tree and hash every file as a stream before forwarding its report. A mismatch ends the check in error.

`run` follows conformance/README.md, "How a project's run is judged", in `project_status.rs` ([decision 0034](../decisions/0034-a-kernel-runs-a-project-and-reports-its-status.md)), with standard input, refusals, output and exit status as for `status`. Its own fields (`ledger`, `executor`, `transcript`) are checked first, on their spelling and then on the files, before anything is read or any process started. It reads the project with `status`'s code, keeping the session of each binding that lists `obligation.check` open for the whole run, and plans from `status`'s report: only `unknown` is checked. Each check runs on its binding's own session under the host check rules (`host.rs`), with request ids counted per session; a reason that says a session broke refuses the whole run, and nothing is recorded. The runs open checks ask for go to the executor as one batch, its first line read strictly once it has exited, its output has ended and its input was written whole, all under one deadline. Before recording, every input is read again; the verdicts that stand are appended in one append under the ledger's lock, after the ledger's path is checked again under that lock, and a failed write is cut back. The ledgers are then read again and judged, and the transcript, if asked for, is written as a new file of every message that crossed the wire, `shutdown` included once it was written.

What `run` ends is what it owns: each provider's and each batch's process group (Unix) or job (Windows), as `status` and `check` do. It promises nothing about a process that leaves its group or job, and the threads reading or writing a pipe such a process holds are left after a bounded wait.

Every process tree the kernel starts (`proc.rs`) is ended first and then confirmed gone, with one bound of 60 seconds that starts once ending was attempted ([Ending what a host started](../conformance/README.md#ending-what-a-host-started), [decision 0051](../decisions/0051-a-host-reports-a-teardown-it-cannot-confirm.md)). On Unix the root process is collected and the process group is asked whether any member is left (`kill` with signal 0 until it answers that there is none); on Windows the job is asked how many active processes it holds until it holds none. Anything still there is ended again before the next look. An ending that cannot be confirmed within the bound is `teardown`, and only where the ending was otherwise good: a session answers `{"outcome":"error","reason":"teardown"}`; a check answers the verdict `error` with the reason `teardown`, and ends at once, without asking the provider, when its executor is the one not confirmed gone; `status` refuses with `teardown`. `run` ends its kept sessions and the output reader before it records, and refuses with `teardown`, recording nothing, when one of them cannot be confirmed ended; a batch executor not confirmed gone gives its checks `error` with the reason `teardown`, which `check_retries` does not retry, and the run records its other checks and then refuses with `teardown`, naming them; a ledger writer not confirmed gone turns a confirmed append into a `teardown` refusal, its entries staying. Nothing in a request or the environment can make an ending unconfirmed: the unit tests do it through `proc::testing`, which is compiled into tests alone, and each mapping has a test seen failing without it (the table in `proc.rs`). Opens are not made race-free against someone changing the project's files while it runs.

The optional `batch_wait_floor_ms` extends the wait for the executor within the existing 24-hour cap. The kernel checks the floor before opening any provider and sends each run with its original limits.

The optional retry budget restarts only checks with transient outcomes in the same project run. See decision 0041.

## The ledger

`ledger-append` refuses a request with no `kind` that is a non-empty string, or with no `body`, or whose entry would nest deeper than 64 levels, before it touches anything. Its request is read by `jsonread.rs`, as strictly as any other command's input, and the depth of the body measured on the text, so a body nested thousands deep is refused like one nested 65 deep, and costs no stack; only a request no deeper than 64 is read as other commands read theirs. A request nested deeper than 64 levels outside its body is refused too: the depth is counted over the whole request. Otherwise it takes the lock file, reads the ledger, cuts off a torn ending, writes the new line, syncs the file, and only then removes the lock. The lock is removed on every way out, including errors. A lock left by a kernel that crashed stays, as the format says. Syncing the directory after the file is first created is not done: the standard library has no portable way.

## Build and judge

The [Rust lint job](../docs/static-checks.md) uses Rust 1.100.0 and treats Clippy warnings as errors. [Run 21](../spec/runs/run-21/every-state/) records the comparison of both kernels against retained model states after the Rust lint fixes.

From the repository root (on Windows the executable ends in `.exe`):

```text
cargo build --release --manifest-path kernel/Cargo.toml
cargo test --manifest-path kernel/Cargo.toml
python3 tools/run_kit.py -- kernel/target/release/dodona-kernel scenario
python3 tools/run_vectors.py -- kernel/target/release/dodona-kernel canonical
python3 tools/run_path_vectors.py -- kernel/target/release/dodona-kernel path path-set
python3 tools/run_key_vectors.py -- kernel/target/release/dodona-kernel key
python3 tools/run_ledger_cases.py -- kernel/target/release/dodona-kernel
python3 tools/run_provider_cases.py -- kernel/target/release/dodona-kernel session
python3 tools/run_check_cases.py -- kernel/target/release/dodona-kernel check
python3 tools/run_status_cases.py --kernel node kernel2/dodona-kernel2.js -- kernel/target/release/dodona-kernel status
python3 tools/run_run_cases.py --jobs 2 --kernel node kernel2/dodona-kernel2.js --status "kernel/target/release/dodona-kernel status" -- kernel/target/release/dodona-kernel run
python3 tools/kit_adequacy.py
```

`defects.json` lists defects to plant in this kernel, one text replacement each. The text has to be in its file exactly once. `tools/kit_adequacy.py` plants them one at a time in a copy and reports whether the kit rejects each. Beside them, `unit_defects` lists the 41 unit-witnessed planted defects: the teardown mappings no kit case can judge, since decision 0051 forbids a fault input in a request (issue 253), the two issue-210 searches, comparing or searching every earlier key of a wide object, which only the timing tests can judge, and one that makes a project's status build a report after every step only to keep the last, which no kit case can judge because a kit case judges answers, not how long they take, and two about a ledger lock that is being removed, a state only Windows keeps, so elsewhere no kit case can judge them (issue 255), and five about why a check has no answer ([decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)): a batch that is not answered in time, which takes more than a minute to come about; a check that never started and one whose executor may still run, which need a run that is stopped halfway; and two about which entry only repeats the last one, judged on the ledger's own function. Each names the unit test that must reject it. The planter runs that test alone on the planted copy, on both runs, after it passed on the unchanged copy, and counts it in `unit_caught`, separately from the kit catches, so C20 keeps its meaning. The table at the end of `src/proc.rs` lists the same places and their tests. `tools/check_states.py --planted kernel:NAME` plants one of them and requires the every-state comparison with a dump model to reject it; `spec/kernel/dump-defects.json` and `spec/intent/dump-defects.json` say which. "a lone failure counts as a pass" was added for the evidence dump, which holds no state where the other defects on the `states` path could show.

A defect with a `witness` names the exact judge and case that must reject the planted kernel on both runs. The repository checker also requires every planted defect to match source text. The validation witnesses cover run description shape, attachment shape and type, and refusal of invalid project status input. The output-list witness requires a completed mismatch when the list-shape guard is removed. Later directory checks enumerate output entries without assuming the value is a list.

When the policy omits the hard-gate floor, the [intent case](../conformance/kernel/intent/a_policy_without_a_floor_has_a_floor_of_one.json) must reject a zero default in the shared calculation. The [tree case](../conformance/kernel/tree/a_policy_without_a_floor_has_a_floor_of_one.json) must also reject a tree that discards the default when it passes the floor to its own status calculation. Both cases leave a confirmed soft-only root unguarded even after its check passes.

The collision scenarios resolve shared definitions from a supplied complete index and hold work until collisions have been published. [Collision scenarios](../conformance/README.md#collisions-scenarios).

Native project status and run report binding-scoped collisions and unresolved touch references when a definition index is configured. For a criterion with project scopes they credit only the scope of the project's own name and bind the configuration and scopes into its baseline; eight planted defects, each with a named status case, guard that rule ([decision 0048](../decisions/0048-confirmations-bind-to-the-project-that-resolves-checks.md)). A criterion's `not_applicable` is carried into the judged criterion as a set (each distinct member once, sorted by its canonical text; not a list is `bad-answer`) and into the baseline as given (`status::criterion_view`), so adding, removing or changing it voids a confirmation; no rule honours it yet and its project doubt stays (issue 249). [Native project cases](../conformance/README.md).

Status includes the authored condition and limit in the deferred criterion’s baseline. No check closes a deferred criterion: its observation stays open after ordinary passing evidence, and one that states no schedule an observation can meet reports `invalid_schedule`. Without a check, only a schedule that can be met covers it ([decision 0075](../decisions/0075-a-schedule-covers-a-deferred-criterion-nothing-checks.md)). A failed or conflicting check behind it makes the project `failed`, whatever the observation shows. Its deadline uses the first matching owner delivery and a caller-supplied UTC clock. Once confirmed, the schedule names the confirming act and first delivery by identity. An eligible observation records its exact target, time and separation before the dated gate closes. A qualifying owner grant can revise the effective condition or limit. The schedule keeps its first delivery, publishes the effective criterion, and requires a fresh observation recorded after the grant.

The project status raises the doubt that a deferred gate's clock has not started or cannot run only for a schedule that is `unrecorded`, `clock_missing`, `policy_blocked` or `invalid_schedule`, read from the report's schedule states. A `pending` gate raises no doubt, and an `overdue` one is left to the status rules. Unresolved runs that must agree, and criteria that declare what no status rule reads, are doubts of their own ([contract](../conformance/README.md#how-a-projects-status-is-judged)). The planted defects that raise the doubt for a pending gate and drop it for an unrecorded one name the native cases that catch them.

The project status compares the policy with the reference on the line it names ([decision 0055](../decisions/0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rules 1 and 2). It raises the doubt that the policy was not compared with the reference it names when the policy's `reference` (`main` when left out) is not the request's `reference_line`, when the request names no line, or when the comparison is unavailable, a null reference identity or none given. Otherwise, when the comparison is `differs`, it raises the doubt that no change of policy counts unless the owner's ledger holds an agreed `change-policy` act whose target is the identity of the change, made of the judged policy's identity and the reference's, graded at or above the `change-policy` floor of the reference policy, which the request hands over as `reference_policy` under the identity it names ([decision 0074](../decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)). Without that policy no act counts, and one with another shape or identity is `bad-input`. A later act that agrees to another change, or refuses this one, ends the approval at any level ([decision 0084](../decisions/0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md)); the report shows the identity to name as `change_identity`. No act is not an act at `self`. One request gives at most one of the two, after the doubt about criteria no status rule reads and before the amendment and ledger doubts. Twenty-eight planted defects, each with a named status case, guard the rules.

The varying scenarios count distinct terminal results and compare agreement with the declared threshold after every slot is filled. [Varying scenarios](../conformance/README.md#varying-scenarios). The live status baseline includes the declared binding and counts. An ordinary verdict leaves the varying link open. The configured minimum run count and exact agreement percentage govern whether the sample can start. Status judges recorded assignment and result entries against the current sample target. The run command writes assignments before dispatch and keeps the accepted result with its execution receipts.

Model plants name their executable mismatch witnesses in the manifest. A shared plant uses `model_witnesses` to associate additional model cases with scenarios. Every named witness must reject on both runs. The persistent executor judge also plants acceptance of an extra field on a finished reply.
The [bounded restart model](../spec/CLAIMS.md#modelled-in-executor-boundaryexecutorrestarttla) links three plants to abandoning the prepared submission, replay with a different key and resubmission despite a saved handle.

## Unicode tables

The checked-in tables use Unicode 15.1.0. To regenerate them, put the five official data files named in the table header in a directory and run:

```text
python3 tools/gen_unicode_tables.py <data-directory>
```

The header records the SHA-256 digest of every input. One test is ignored by default because it needs a file that is not in the repository: the full Unicode normalization test reads `NormalizationTest.txt` from the directory named by `DODONA_UCD_DIR`:

```text
cargo test --manifest-path kernel/Cargo.toml normalization_conformance -- --ignored
```

Intent status puts self-graded amendment grants first and preserves ledger order within each group. The status kit checks grant order, the counted flag and whether the required acts verify independence.

The project status and run fixtures keep an unresolved authored amendment visible as a project doubt, including after the run rereads the ledger. The reconfirmation scenarios preserve exact grants in history while judging the current baseline.

Native status applies an exact owner-granted gate delta to a confirmed baseline in ledger order. The kit checks grant order, atomicity, refusals, authority and the effect on assurance.

The varying-criterion mutation names the direct kernel scenario that rejects reusing an ordinary pass. The native status fixture also exercises this rule.

A ledger append can supply `if_previous` to preserve the reviewed head. The comparison runs under the ledger lock. The ledger judge's stale-head case checks that a refused append preserves the bytes. [Ledger format](../protocol/ledger.md).

The direct amendment scenario rejects a move to a deferred gate when the grant supplies no schedule.

Project status emits the current assurance level for every effective criterion in `criterion_levels`. `shown` gives the lowest of these levels, and `weakest_criterion` in it names the first criterion at that level, not the one criterion that is shown. A declared observation reports `asserted` assurance. A criterion with any pairing below the policy's `match-check` floor shows at most `asserted` (decision 0055 rule 3); a pairing with no agreed match-check act is at `self`, and a floor of `self` caps nothing (decision 0063). Every obligation that is not itself a planted defect reports `non_vacuous` (`shown`, `not-shown` or `none-planted`) from the obligations whose `defect_of` names it; with `minimum.non_vacuity` on, a passed obligation counts for a criterion only when it is `shown`, and a planted defect obligation is not asked for defects of its own (decision 0055 rule 4).

Native project status and run can compare the canonical identity of the accepted policy input with a supplied reference. The conformance cases keep policy drift visible alongside a passing result and preserve an unavailable reference. The input can bind the full authored file identity even when it contains unapplied fields.

The executor-routing plants redirect work to the alternate fixture executor. The receipt judge checks both executor logs for ordinary dispatch and for a batch that does not finish.
