# The ledger file

Draft **0.1**. The ledger is where a kernel keeps what it has seen: results of checks, and acts of judgement. This document fixes its form on disk, so that two kernels can read each other's ledgers and so that damage is noticed.

## An entry

An entry is an object with three fields:

| Field | Meaning |
|---|---|
| `previous` | The identity of the entry before it, or null for the first |
| `kind` | A name for what the entry is: any non-empty string. `evidence`, `act`, `unsupported`, `undecided`, sample records and owner-ledger `delivery` entries take part in native status. Readers preserve other kinds for later use. |
| `body` | The content. Its shape depends on the kind |

An evidence body written by project `run` follows the [native schema](project-evidence.schema.json). The older model host recorded an executor, provider summary and unpinned tools in its [Stage-0 evidence body](stage0-evidence.schema.json). It later recorded measured tool files and versions as well. A retained ledger can contain both kinds of body under `evidence`. Newly appended native bodies identify each accepted report by its run number, submitted key and canonical report digest. A receipt for a report with a capture also holds the digest measured at handoff. Earlier native entries can omit these receipts. Status still judges their existing core keys.

A `delivery` entry in the owner ledger gives the intent, confirmed baseline, confirmation digest and delivery time as a whole UTC second. The first matching entry after the confirming act starts the deferred deadline. [Delivery body schema](project-evidence.schema.json#/$defs/delivery).

An entry has exactly these three fields. An object with a fourth field, or without one of the three, is not an entry, and neither is anything that is not an object.

The **identity** of an entry is the identity of that object under the [canonical encoding](canonical-encoding.md). Because each entry names the one before it, changing, removing or reordering any entry breaks every identity after it.

## On disk

The ledger is one file. Each entry is one line:

```
dodona1 <length> <checksum> <payload>
```

- `dodona1` is the format marker.
- `<payload>` is the canonical encoding of the entry, in UTF-8. It contains no line feed, because the encoding escapes them.
- `<length>` is the number of bytes in the payload, in decimal, with no sign and no leading zero.
- `<checksum>` is the SHA-256 of the payload, as 64 lowercase hexadecimal digits.
- The four parts are separated by single spaces and the line ends with one line feed. Nothing else is allowed: no carriage return, no blank lines.

So a line is exactly `dodona1`, one space, the length, one space, 64 lowercase hexadecimal digits, one space, the payload, and a line feed. Two spaces, a tab, a byte-order mark, an empty line, bytes after the payload, an uppercase digit in the checksum, or another first word each make the line corrupt.

## Reading

1. A file that does not exist, or is empty, has no entries.
2. If the file does not end with a line feed, the bytes after the last line feed are a **torn** final entry: a write that did not finish. They are ignored, and the reader says the ledger was torn. Nothing else about the file is excused by this.
3. Every complete line must be well formed, have the right length and checksum, hold a payload that is exactly the canonical encoding of an entry, nested no deeper than 64 levels (the entry itself is the first; a list or an object inside it adds one), and name the identity of the line before it as `previous`. The length and the checksum are both compared with the payload; neither stands in for the other. `previous` must be exactly the identity of the entry before, not of an earlier one, and null in the first entry only. An entry of a kind the reader gives no meaning is read like any other. The first line that fails makes the whole ledger **corrupt**: the reader refuses it and says which line, counting from 1. A corrupt ledger is never read in part. The depth limit is there so that every reader can read every entry. What carries entries further nests deeper: the scenario a status command judged is read up to 128 levels by a kernel's `scenario` command (conformance/README.md), and a status report is read by the judges without a limit.

A torn ending is the mark of a crash and is safe to drop. Anything else wrong is the mark of something having altered the file, and is not.

## Appending

1. Take the lock: create the file `<ledger>.lock` in a way that fails if it already exists. If it exists, wait and try again, up to the time the caller allows, then refuse with `locked`. On some systems, creating the lock file while another kernel is removing it fails with a permission error instead of "already exists"; a kernel treats both as the lock being held and tries again until its wait runs out. Found on Windows, where one of two kernels writing at once gave up. When the wait is spent, the answer is `locked` if the lock was seen held at any attempt (creating it failed because it already exists, or the lock file was found to exist after a permission failure). A lock that is being removed can refuse its name and not be seen (found on Windows, issue 255), so when every attempt failed with a permission error and the lock was never seen held, the kernel asks whether the same folder takes another new file, which it removes again. (A kernel that is stopped between the two, or that cannot remove the file, leaves it there: an empty file named `.dodona-`, a process number and a time, which no kernel reads.) If it does, the lock was held and the answer is `locked`. If it does not, the folder cannot be written, which no waiting clears, so the refusal is `not-writable`: a caller told `locked` would wait and try again for ever (issue 209). Nothing is written either way.
2. Read the ledger. If it is corrupt, release the lock and refuse with `corrupt`.
3. If the caller supplied `if_previous`, compare it with the last whole entry's identity, using null for an empty ledger. A changed identity or a torn tail returns `changed` and preserves the exact file bytes. For an unconditional append, cut any torn bytes off first.
4. Build the entry with `previous` set to the identity of the last entry, write its line, and make sure it has reached the disk. If a write stops partway through, continue it. If the write or the flush fails, cut the file back to the end of the last whole entry it held before the append and flush that change before releasing the lock. The caller gets no answer and the command exits unsuccessfully. A torn tail already discarded stays discarded. If the cut or its flush also fails, the state of the file is uncertain and the command must still give no answer.
5. Release the lock by removing the lock file.

The caller supplies `kind` and `body`. An optional `if_previous` must be null or a canonical SHA-256 identity. A malformed guard is `bad-request` before the lock is taken. A request with no `kind` that is a string, with no `body`, or whose entry would nest deeper than 64 levels (so that no reader could read it), is refused with `bad-request` and nothing is written: no entry, no file and no lock left behind. The request is judged before the lock is taken and the ledger read, so `bad-request` comes before `locked` and `corrupt`, and a request nested too deep to be read at all is `bad-request` too. The kernel supplies `previous`; a caller cannot choose it. A kernel reports a result to anyone only after the entry behind it has been written.

A lock file left behind by a kernel that crashed stays until someone removes it. That is deliberate: a kernel cannot tell a crashed writer from a slow one. [Decision 0047](../decisions/0047-serialise-recoverable-ledger-writes.md) proposes a separate recoverable writer that holds an operating-system lock for the duration of a write.

## Proposed recoverable writer exchange

A run enables this exchange with `ledger_writer`, a nonempty argument list supplied by the site. Native session transport requires it. The batch path and the reference host can use it for their existing records. A successful activation leaves a directory at `<ledger>.lock` with a stable `guard` file. All writers of that ledger need the configured backend once that directory exists. A pre-existing legacy lock file causes the new backend to refuse the open.

The configured writer starts in the project root and receives one LF-terminated JSON object with `type: "open"`, the relative `ledger` name and a nonnegative `wait_ms`. After taking the lock it replies with `type: "held"` and the SHA-256 `snapshot` of the exact current ledger bytes, including any torn tail. It reports `type: "busy"` when the wait expires or `type: "refused"` with a reason when the file or lock cannot be used. An absent ledger has the identity of empty bytes.

The host reads and validates the ledger and checks permission and freshness under the held lock. It can close its input to abandon the transaction. To commit, it sends an LF-terminated JSON object with `type: "commit"`, the `snapshot` it read and the number `bytes` of the following UTF-8 ledger lines, then sends those exact bytes and closes input. The writer validates the complete frame and the snapshot before touching the ledger. It takes the retained boundary from the last LF of the old bytes. It replies with `type: "committed"` only after writing and syncing, or `type: "refused"` when it could not establish completion. A failed rollback is reported separately from a confirmed refusal. If the reply is lost, the host reports an unconfirmed append and a later run reads the journal again before deciding how to continue.

## What the file does not protect

The chain and the checksums show that a ledger has not been damaged or edited in the middle. They do not show who wrote it. Anyone who can write the file can append a well-formed entry. Whether an entry counts depends on its content: an evidence record counts only if its key matches the inputs it states and its writer is one the reader accepts; an act counts above the lowest levels only if a harness the policy names has vouched for it. Those rules are in [the data model](../MODEL.md) and the conformance kit.

Two limits show only when the power goes. A reader doesn't take the lock, so it can see an entry that is written and not on the disk yet, and that entry can be gone afterwards. No caller had been told that it is written. And a kernel makes sure that the content of a new ledger reaches the disk, not the folder that holds its name. A file system that keeps the two apart can lose a new ledger with its first entries, confirmed ones included. [The model of these rules](../spec/CLAIMS.md#modelled-in-ledgerledgerwritestla) states both.

## Why a check has no answer

Entries of two kinds say why a check ended without a verdict. They give no verification credit, and a current accepted verdict takes precedence over both.

An `unsupported` entry says that the provider cannot express or check the obligation. It carries exactly six fields in its body. `obligation`, `core_key`, `writer`, `platform` and `reason` are strings, and `preimage` is the canonical core-key input object. The reason starts with an ASCII lowercase letter and otherwise uses only lowercase letters, digits and hyphens. A later run skips the current unsupported key and counts it in `known_unsupported`. A check that has a current result and still owes a varying criterion a sample is not skipped. A changed key can be checked. The run command writes the entry beside evidence under the same ledger lock for an accepted unsupported final whose keyed inputs still match. If the final has no reason of that form, the entry's reason is `no-reason-given`. See [decision 0042](../decisions/0042-unsupported-reasons-are-keyed-scheduling-records.md) and, for the missing reason, [decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md).

An `undecided` entry says that a check was started and gave no answer ([decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)). It carries the same six fields and two more: `outcome`, which is `error` or `unavailable`, and `by`, which is `host` or `provider` and names who stated the reason. The next run tries the check again. [The conformance kit](../conformance/README.md#how-a-projects-run-is-judged) lists the host's reasons and says which endings leave no entry.

Status reads the latest entry of either kind that has the shape above and comes from the current writer and platform for the exact current core key. Within a ledger the later line is the later entry. An entry holds no time, so between ledgers their order in the list decides: the entry of the ledger that is read later is the later one. A run therefore has to list its own ledger last. An entry of another shape, or under a key that is not its own preimage's, explains nothing.

A repeat adds nothing. Before it appends an entry of either kind, the run command looks at the latest entry of either kind in that ledger for the same obligation, writer, platform and key. If that entry is of the same kind and states the same `reason`, and for `undecided` also the same `outcome` and `by`, nothing is appended for the check. So the ledger says that a check has no answer and why, not how often it was tried. If two executors take turns and fail for different reasons, each run does append an entry, because the latest one has to say why the check has no answer now.

## Submission preparation and recovery

[Decision 0043](../decisions/0043-recover-submissions-by-key-and-handle.md) specifies keyed preparation records before submission and later records for an acknowledged handle and its confirmed loss. Batch runs can opt in by setting `submission_executor`. These records coordinate sending and recovery. Evidence still comes from a validated result. The batch interruption probe tests the preparation boundary. In session transport, `accepted` and `lost` entries carry the preparation fields and the handle. The exact accepted handle lets either native host resume polling. Only a matching loss permits deriving a new submission key.

## Test cases

`conformance/ledger/cases.json` describes ledgers and what a reader must make of them, including a torn ending at every possible byte and each kind of corruption. `conformance/ledger/more-damage.json` gives more damaged ledgers, each as a whole file, and requests to append that must be refused. `tools/run_ledger_cases.py` builds the files itself, byte for byte, from the reference encoding, so a kernel's output is compared with something no kernel produced.


## Recorded varying samples

A `sample-assignment` names the exact sample target, planned slot and writer. The target binds the intent baseline, effective criterion, obligation core key, platform and confirming owner act. It also binds the effective gate grant when there is one, and the policy's isolation minimum when that is above `none` ([decision 0094](../decisions/0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md)). An assignment must appear after its authorization. A `sample-result` binds a terminal verdict and execution receipt identity to that assignment and writer. Before counting it, status checks the current target, ledger order and writer. A repeated identical result cannot fill another slot. A receipt used for two slots or contradictory results for one slot makes the sample conflict. The run booker retains an identical assignment once under the ledger lock. Execution keys include the assignment identity. Terminal verdicts with execution receipts write their sample results together with ordinary evidence. A pass whose runs had less isolation than the minimum writes only the evidence, and its slot stays open for a later run. A failure writes its sample result whatever its isolation.
