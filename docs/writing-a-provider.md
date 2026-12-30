# Writing a provider

Status: **draft 0.2**, written against the [protocol schemas](../protocol/README.md). Both native kernels currently enumerate and check obligations and read intents through the project commands. The guide also includes draft exchanges for other capabilities. The repository checks which message forms have examples and validates every example against [messages.schema.json](../protocol/messages.schema.json).

This page is for someone who has never spoken to the authors. If something you need is missing, that is a gap in the documents. Please report it as one.

## What a provider is

A provider is a program the kernel starts and talks to over standard input and output ([decision 0003](../decisions/0003-providers-are-separate-processes.md)). It can be written in any language that reads and writes text. It supplies one or more **capabilities**, such as turning a decision file into a decision node, or checking whether a specification holds.

The kernel decides what is asked and when. The provider only answers. A provider never starts a tool itself: when a check needs a tool, the provider describes the run and the kernel hands it to an executor ([decision 0007](../decisions/0007-execution-backend-is-separate-from-the-verifier.md)).

The capabilities, and who offers them:

| Capability | Offered by | You answer with |
|---|---|---|
| `intent.index` | An intent format | Intents, with criteria, gates and children; amendments |
| `decision.index` | A decision format | Decisions: status, what each governs, what it supersedes |
| `definition.index` | A language | Definitions: name, identity, dependencies, files |
| `obligation.enumerate` | Any provider that checks, builds or tests conformance | The separate questions your tool can answer |
| `obligation.check` | A verifier | A run to make, or a verdict |
| `artifact.build` | A builder | A run to make, or the build outputs |
| `conformance.check` | A conformance checker | A run to make, or a verdict with its method |
| `run.submit` | An executor | A handle for a run, then its progress and report |
| `tool.resolve` | A toolchain | An exact tool tree for a platform |
| `store.blob` | A store | A file, or the identity of a file |

If you offer `obligation.check`, `artifact.build` or `conformance.check`, you must also offer `obligation.enumerate`.

## The session

1. The kernel starts your program and sends one line, `hello`: the protocol versions it speaks, its limits, and a test string (the echo). The `deadline_ms` in `hello` is the time you have to answer it with your manifest, counted from when the kernel sent the line; a manifest that arrives after it is too late and the session ends before any work is done.
2. You answer with one line, `manifest`: your name and version, the protocol version you chose, what you offer, the tools you need, and what a result from you assumes. The version you name must name one of the versions `hello` offered; in a project run a manifest naming any other version is refused (`bad-manifest`) and the session ends, and a single check and a `decision.index` session refuse it the same way. If none of them is a version you speak, do not send a manifest at all: exit without answering, and the host records the session as closed with no work done — there is no error message for this case, because no version has been agreed to speak it in. Return the echo string unchanged. A provider that mangles it is stopped before any work is done.
3. The kernel sends requests. Each has an `id` and a `deadline_ms`, the time you have to answer, counted from when the kernel sent the line. You answer each with a `result` or an `error` carrying the same `id`. You never speak first.
4. The kernel sends `shutdown`, or closes your input. Then send nothing more and exit with status 0, promptly: the host gives you up to one second after `shutdown` and then ends the whole process tree. Anything you send after `shutdown` is unexpected and does not change any answer already given.
5. Your exit code is not a message. Exiting with status 0 after `shutdown` or after your input closes is the clean end above; exiting at any other time, with any status, simply ends the session — a check in progress ends `refused`, with no verdict, a broken session in a project run refuses the whole run, and no verdict is read from the code. If you cannot decide a check, say so in a `final` (below), not by exiting.

Rules of the road, all from [the protocol README](../protocol/README.md):

- One JSON message per line, UTF-8, ended by a single line-feed. No carriage return, no byte-order mark: the host refuses both as `framing`. So read and write bytes. On Windows, Python's `print` adds a carriage return, and `sys.stdin` can be read in another encoding, which changes the echo (`bad-manifest`). In Python, read each message with `for line in sys.stdin.buffer:` and send one with `sys.stdout.buffer.write(line + b"\n"); sys.stdout.buffer.flush()`. Without the flush the host waits for your message until the deadline. Never print a line longer than `max_line_bytes` from `hello`, counted in encoded bytes without the line-feed: check a line's length before writing it. An answer that would not fit is not printed at all; send instead a short `error` with the request's `id` and code `internal`, saying in `detail` that the answer exceeds `max_line_bytes`. The host still takes that as a broken session (`provider-error`, [below](#an-example-a-verifier)), but its log then says why. If a check's `final` is what grew too long, shorten its `summary` and `attachments`, or answer the verdict `error` with a `reason`: that ends one check and not the run. The same check covers an `error` whose `detail` would make it too long: shorten it to that same short `error`, keeping its code. A manifest that would not fit has no request `id` to answer under, so exit without answering, as when no offered version is one you speak; and if even the short `error` would not fit, exit without answering rather than print the long line.
- Standard error is for your logs. It is kept, capped, and never read as a message.
- Do not put anything on standard output that is not a message.
- A message holds the fields that [its schema](#where-to-look-for-the-exact-shape) names, and no others. A field that you misspell is refused, not passed over ([decision 0103](../decisions/0103-a-field-that-nobody-knows-in-a-providers-message-is-refused.md)). For your manifest and for an index, the refusal says which field it is and where it stands. For a check's own answer it is one word, such as `bad-final`, and [the provider kit](#judging-your-provider) names the field. No kernel asks for `decision.index` in a project yet, so only the kit judges that answer. A field of your own needs a name that begins with `x-`, and may stand only in the manifest, in a capability and in an entry of `tools`.
- A line that is no message, an answer with another `id`, an answer after its deadline (`deadline`) and an `error` end the session. The check then open is `refused`, with no verdict, and in a project run the whole run is refused and writes no evidence. A manifest or an index that is refused leaves the project without a report. A `next` or `final` that is refused costs only its own check: that has no verdict, and a run goes on with the others.
- Bulk data never travels in a message. Files are named by relative path, inside the working directory of the request, together with their identity (a `sha256:` hash of the bytes). Paths use `/`, are relative, and may not contain `.` or `..` segments.
- Lists that are sets are sorted by their UTF-16 code units, the order the [canonical encoding](../protocol/canonical-encoding.md) uses for keys; for ASCII this is byte order. Numbers are integers. Commands are argument lists, never a string for a shell. No clock reading takes part in anything the kernel hashes.
- Hashing structured values uses the canonical encoding (`protocol/canonical-encoding.md`). You rarely need it: the kernel computes the keys, and you only report identities of files and definitions.

### What the manifest fields do today

Three manifest fields are declarations no host acts on yet. State them
honestly, but do not rely on a consequence:

- **`determinism`** (`deterministic`, `seeded` or `nondeterministic`) says
  whether equal inputs give equal results. Today no host reads `determinism`:
  nothing is refused, retried or recorded differently because of it.
- **`max_reproducibility`** (`verdict`, `evidence` or `artifact`) is the
  highest reproducibility level the provider claims to support. Today
  no host reads `max_reproducibility`: a binding may ask for a higher level
  than you declare, and leaving the field out sets no default a host
  enforces. The level a binding asks for is in
  [configuration.md](configuration.md).
- **`trusted_base`** in the manifest lists the standing assumptions every
  result from you rests on. The list has to be there, and may be empty. A
  final's own `trusted_base` lists the assumptions specific to that result,
  and the evidence keeps it. Leaving that one out isn't the same as an empty
  list: an empty one says that the result rests on nothing more than your
  manifest's list, and a missing one says nothing. An empty text in either is
  refused. A report shows both and judges neither: yours under your binding,
  as your manifest has it now, and a result's own under its check
  ([decision 0093](../decisions/0093-a-report-names-what-its-results-take-for-granted.md)).
  The two are not combined with each other, so put an assumption in the list
  that describes it. What has a version belongs in each result's own list,
  with the version, as in "macOS SDK 27.2, not measured". Then a new version
  shows in the next result, and an old result keeps what it was made with.

**`tools`** lists what your runs may use. The list has to be there too, and may
be empty. A tool's name holds only letters, digits, dots, underscores and
hyphens, so that `${tool:NAME}` can't hide a path. A manifest that breaks either
rule is refused (`bad-manifest`), and so is one that lists a capability twice.

**A tool that stands in the project** has the field `in_project` in its entry
in `tools` ([decision 0088](../decisions/0088-installed-packages-are-a-tool-that-stands-in-the-projects-own-folder.md)):
the folder, from the project's root, where an installer puts it. For the
packages of npm that is `node_modules`. [The command for a
project](#using-it-on-a-project) takes the tool from there and from nowhere
else. A project may not have that folder. Then `tools` in the request leaves the
tool out, and you answer without it: run the check as far as it goes, and let
the `reason` say what was missing.

## An example: a verifier

The provider in this example is imaginary. It is called `example.verifier.widthcheck` and checks that no line of a text file is longer than a limit. It uses one tool, `widthcheck`. The messages are shown one at a time; each box is one line on the wire, written as compact JSON with no spaces outside strings, as hosts send it.

**1. Kernel to provider: hello.** The echo string contains non-ASCII and control characters, written as JSON escapes.

```json
{"type":"hello","protocol":["0.2"],"limits":{"max_line_bytes":1048576,"deadline_ms":10000},"echo":"héllo ☃ \u0001\u001f end"}
```

**2. Provider to kernel: the manifest.** It sits inside a `manifest` message that repeats the echo. The manifest is described by [provider-manifest.schema.json](../protocol/provider-manifest.schema.json). Here the provider says what it offers, that its checking is exhaustive over the lines of a file, that it needs the tool `widthcheck` at version 1.2 or later, and what its results assume. Write a `constraint` as in the project's configuration ([Version constraints](configuration.md#version-constraints)). In a project your checks get the tool only in a version that it accepts.

```json
{"type":"manifest","echo":"héllo ☃ \u0001\u001f end","manifest":{"protocol":"0.2","name":"example.verifier.widthcheck","version":"0.1.0","capabilities":[{"capability":"obligation.enumerate","determinism":"deterministic"},{"capability":"obligation.check","determinism":"deterministic","strength":{"class":"width-scan","rank":"exhaustive"}}],"tools":[{"name":"widthcheck","constraint":">=1.2"}],"trusted_base":["widthcheck counts characters correctly"]}}
```

**3. Kernel to provider: enumerate.** The project has bound this provider, as the binding `widths`, to two files: a rule file and a text file. The language provider has already indexed them at file level. The kernel passes the definitions and the files, which are in the working directory.

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"obligation.enumerate","body":{"binding":"widths","definitions":[{"name":"docs/intro.txt","identity":"sha256:34a04005bcaf206eec990bd9637d9fdb6725e0a0c0d4aebf003f17f4c956eb5c","depends_on":[],"granularity":"file","files":["docs/intro.txt"]},{"name":"rules/width.cfg","identity":"sha256:d4f02eaafd1a9e9de7d10972ca8e47fa7a985825c3c9c1e249c72683cb3e4f19","depends_on":[],"granularity":"file","files":["rules/width.cfg"]}],"files":[{"path":"docs/intro.txt","identity":"sha256:34a04005bcaf206eec990bd9637d9fdb6725e0a0c0d4aebf003f17f4c956eb5c"},{"path":"rules/width.cfg","identity":"sha256:d4f02eaafd1a9e9de7d10972ca8e47fa7a985825c3c9c1e249c72683cb3e4f19"}]}}
```

**4. Provider to kernel: one obligation.** Only you know what your tool can answer separately; here, one question per text file. `name` is a locator inside the binding that survives edits to the content. It may be there only once in the whole project, and another tool may check the same files ([decision 0101](../decisions/0101-two-bindings-may-check-the-same-file.md)). So put something in front that only your checks have, as `width/` here. `config` holds everything that could change the answer: the kernel hashes it into the key. A real provider would also enumerate a planted defect, an obligation with `expect` set to `violated` and a `defect_of` naming this one, so the kernel can show the check is able to fail. The two fields go together, and `defect_of` names another obligation of this answer. If it names a check of another binding, or if one field stands there without the other, or if `expect` holds any word but `holds` and `violated`, the kernel refuses the project and says which obligation is wrong. A planted defect may have one of its own, which shows that the first is found for the right reason. It shows nothing about your check. Planted defects that only name each other, or themselves, are refused too. If you have to reject the check itself, its planted defect may stay and shows nothing ([decision 0102](../decisions/0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md)). What you cannot turn into an obligation goes in `rejected` with a [code](#reason-and-rejected-codes). Its `name` leads a reader to it: the definition or, where there is none, a file as `PATH` or one entry of a file as `PATH:NUMBER`, as the shipped Node test provider does.

```json
{"type":"result","id":"1","capability":"obligation.enumerate","body":{"obligations":[{"name":"width/docs/intro.txt","kind":"check","specified_by":["rules/width.cfg"],"targets":["docs/intro.txt"],"expect":"holds","config":{"max_columns":80},"inputs":["docs/intro.txt","rules/width.cfg"]}]}}
```

**5. Kernel to provider: check.** The obligation comes back with its binding. The tool is already pinned and unpacked at `tools/widthcheck`, with the digest the lock records. `op` says this is the start of a check.

```json
{"type":"request","id":"2","deadline_ms":60000,"capability":"obligation.check","body":{"op":"start","obligation":{"binding":"widths","name":"width/docs/intro.txt","kind":"check","specified_by":["rules/width.cfg"],"targets":["docs/intro.txt"],"expect":"holds","config":{"max_columns":80}},"inputs":[{"path":"docs/intro.txt","identity":"sha256:34a04005bcaf206eec990bd9637d9fdb6725e0a0c0d4aebf003f17f4c956eb5c"},{"path":"rules/width.cfg","identity":"sha256:d4f02eaafd1a9e9de7d10972ca8e47fa7a985825c3c9c1e249c72683cb3e4f19"}],"tools":[{"name":"widthcheck","version":"1.2.0","digest":"sha256:28c66bbc4e7ec2364490efd88fba85548b5779434bb4252643db9371af5d1e12","root":"tools/widthcheck"}],"platform":{"os":"macos","arch":"aarch64"}}}
```

**6. Provider to kernel: next, a run description.** The provider does not start the tool. It says exactly what to run: a program that is a file inside the pinned tool tree, an argument list, the input files, the outputs it expects, limits, the platform, and the tool digests it expects. The width checker reads both the input and the rule file and writes to its fixed report path. Times are in milliseconds, sizes in bytes.

```json
{"type":"result","id":"2","capability":"obligation.check","body":{"next":{"program":{"tool":"widthcheck","path":"bin/widthcheck"},"args":["--max","80","--rules","rules/width.cfg","docs/intro.txt"],"inputs":[{"path":"docs/intro.txt","identity":"sha256:34a04005bcaf206eec990bd9637d9fdb6725e0a0c0d4aebf003f17f4c956eb5c"},{"path":"rules/width.cfg","identity":"sha256:d4f02eaafd1a9e9de7d10972ca8e47fa7a985825c3c9c1e249c72683cb3e4f19"}],"outputs":[{"path":"out/report.txt"}],"limits":{"wall_ms":20000,"output_bytes":65536},"platform":{"os":"macos","arch":"aarch64"},"tools":[{"name":"widthcheck","digest":"sha256:28c66bbc4e7ec2364490efd88fba85548b5779434bb4252643db9371af5d1e12"}]}}}
```

**7. The kernel and the executor.** This part is between the kernel and the executor provider, not you. It is shown so you know what the report you get back contains. The kernel records the submission, then submits the run under a key:

```json
{"type":"request","id":"e1","deadline_ms":10000,"capability":"run.submit","body":{"op":"submit","key":"sha256:e67d23e7820c49a8051dac2831f38290f5e72f66c8db5079eeb60d82f14894c0","run":{"program":{"tool":"widthcheck","path":"bin/widthcheck"},"args":["--max","80","--rules","rules/width.cfg","docs/intro.txt"],"inputs":[{"path":"docs/intro.txt","identity":"sha256:34a04005bcaf206eec990bd9637d9fdb6725e0a0c0d4aebf003f17f4c956eb5c"},{"path":"rules/width.cfg","identity":"sha256:d4f02eaafd1a9e9de7d10972ca8e47fa7a985825c3c9c1e249c72683cb3e4f19"}],"outputs":[{"path":"out/report.txt"}],"limits":{"wall_ms":20000,"output_bytes":65536},"platform":{"os":"macos","arch":"aarch64"},"tools":[{"name":"widthcheck","digest":"sha256:28c66bbc4e7ec2364490efd88fba85548b5779434bb4252643db9371af5d1e12"}]}}}
```

```json
{"type":"result","id":"e1","capability":"run.submit","body":{"handle":"run-0001"}}
```

The kernel polls the executor with the handle returned by `submit`. These messages follow the draft `run.submit` schema.

```json
{"type":"request","id":"e2","deadline_ms":10000,"capability":"run.submit","body":{"op":"poll","handle":"run-0001"}}
```

When the run has ended, the answer carries the platform and tool digests actually run. The kernel compares them with what was asked.

```json
{"type":"result","id":"e2","capability":"run.submit","body":{"state":"finished","report":{"handle":"run-0001","end":"exited","exit_status":0,"platform":{"os":"macos","arch":"aarch64"},"tools_ran":[{"name":"widthcheck","digest":"sha256:28c66bbc4e7ec2364490efd88fba85548b5779434bb4252643db9371af5d1e12"}],"isolation":"best-effort","captured_output":{"path":"out/captured.log","identity":"sha256:836ff184e7b41b1e13cb5fd89fa1de98dbbab99e9d2918913ff43b86a5c7c213"},"outputs":[{"path":"out/report.txt","identity":"sha256:762069bc07a6e1b5df123a5ae7bd91c10daa04694fbaa17fba0cd6a8dcce8f22"}]}}}
```

If the executor is still running the job, it answers the same poll with `running`.

```json
{"type":"result","id":"e2","capability":"run.submit","body":{"state":"running"}}
```

In that branch, the kernel can poll again or ask to cancel the run. This example shows a cancellation with an empty captured log and no output files.

```json
{"type":"request","id":"e3","deadline_ms":10000,"capability":"run.submit","body":{"op":"cancel","handle":"run-0001"}}
{"type":"result","id":"e3","capability":"run.submit","body":{"state":"cancelled","report":{"handle":"run-0001","end":"cancelled","platform":{"os":"macos","arch":"aarch64"},"tools_ran":[{"name":"widthcheck","digest":"sha256:28c66bbc4e7ec2364490efd88fba85548b5779434bb4252643db9371af5d1e12"}],"isolation":"best-effort","captured_output":{"path":"out/captured.log","identity":"sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},"outputs":[]}}}
```

If the executor confirms that a previously acknowledged run was lost, its poll reply names the same handle. The kernel records that loss before preparing a new attempt. An outage or an unknown handle does not confirm loss. See [decision 0043](../decisions/0043-recover-submissions-by-key-and-handle.md).

```json
{"type":"result","id":"e2","capability":"run.submit","body":{"state":"lost","handle":"run-0001"}}
```

The walkthrough continues with the `finished` answer above.

**8. Kernel to provider: the run result.** The kernel passes the report to you as a request with `op` set to `run.result`. The output files are now in your working directory at the paths the report gives. `run.result` carries no obligation: its body holds only `check`, the `id` of the `start` request that began this check, `run`, which run of that check this is counting from 1, and the `report`. So keep your own state, keyed by the `start` request's `id` — the obligation, its config and whatever else interpreting the report needs — from `start` until you answer `final`. Several checks may be in flight in one session, and their `run.result` requests may arrive in any order relative to each other; the `check` field, not arrival order, says which state a report belongs to. The `run.result` request has its own new `id` (here `"3"`, while `check` is `"2"`): answer it under its own `id`, not the `check` id. That state does not survive the session: if your process ends before `final`, nothing resumes it in place. A host that resumes a check in a new session sends `start` again first, and may replay earlier run reports in order before the pending one, so rebuild the state from that `start` rather than expecting the old map to be there.

```json
{"type":"request","id":"3","deadline_ms":60000,"capability":"obligation.check","body":{"op":"run.result","check":"2","run":1,"report":{"handle":"run-0001","end":"exited","exit_status":0,"platform":{"os":"macos","arch":"aarch64"},"tools_ran":[{"name":"widthcheck","digest":"sha256:28c66bbc4e7ec2364490efd88fba85548b5779434bb4252643db9371af5d1e12"}],"isolation":"best-effort","captured_output":{"path":"out/captured.log","identity":"sha256:836ff184e7b41b1e13cb5fd89fa1de98dbbab99e9d2918913ff43b86a5c7c213"},"outputs":[{"path":"out/report.txt","identity":"sha256:762069bc07a6e1b5df123a5ae7bd91c10daa04694fbaa17fba0cd6a8dcce8f22"}]}}}
```

**9. Provider to kernel: final.** You read `out/report.txt`, and decide. Here the file is within the limit. The verdict is one of `passed`, `failed`, `error` or `unsupported`; the kernel alone writes the evidence record and derives the obligation's status. Give a `strength` for `passed` and `failed`: your class of evidence and its rank: `exhaustive` when the check covers every input the claim speaks of, `bounded` when it covers every input within bounds you state, `sampled` for some inputs, and `documented` for no check, only a written mapping. A checker that reads all the code and is known to pass over some of it, as a type checker does with untyped code, is `bounded`; say what it passes over in your manifest's `trusted_base`. Say how far your tool looked in `reach`: `finished` is `true` if it looked at everything it was asked to, and `stated` holds the numbers or words that tell a reader how much that was, under names you choose. Attach what someone would need to audit the verdict later; for a `failed` verdict, the counterexample or diagnostic goes in `attachments`.

```json
{"type":"result","id":"3","capability":"obligation.check","body":{"final":{"verdict":"passed","strength":{"class":"width-scan","rank":"exhaustive"},"reach":{"finished":true,"stated":{"lines":42}},"trusted_base":[],"summary":{"lines_scanned":42,"longest_line":78},"attachments":[{"path":"out/report.txt","identity":"sha256:762069bc07a6e1b5df123a5ae7bd91c10daa04694fbaa17fba0cd6a8dcce8f22"}]}}}
```

Had the check needed another run, you would have answered `next` again with a second run description instead of `final`. Then the loop repeats from step 7.

**10. Kernel to provider: shutdown.** Then exit.

```json
{"type":"shutdown"}
```

**When you cannot decide a check,** answer `final` with the verdict `unsupported` and a `reason` if your tool cannot express or check this obligation, or with the verdict `error` and a `reason` if it did not reach an answer, for example because the tool said "unknown". Neither needs a run behind it. Both leave the other checks of the run alone. Both reasons are kept in the ledger for that exact key if they have the form of [a reason code](#reason-and-rejected-codes), and later reports show them. Without such a reason the ledger and the reports say `no-reason-given`. After `unsupported` the next run leaves the check out. After `error` it tries the check again. The run's report passes your `reason` on, in `not_answered` under `provider_reason`.

**An `error` message is not a verdict.** It says that you could not handle the request at all, and it carries the request's `id`. Whatever its code, a host takes it as a broken session (`provider-error`): the check ends `refused`, with no verdict, and a project run or status command is refused whole. The code and `detail` are for the log.

```json
{"type":"error","id":"2","code":"invalid-request","detail":"the obligation names a file that is not in the working directory"}
```

## Rules for checks that need tools

These apply to `obligation.check`, `artifact.build` and `conformance.check`.

- **Describe, never run.** The program is a path inside a pinned tool tree. The tools you may name are the ones in the request's `tools` list, which come from the lock.
- **The request fixes the key.** A run may name only the tools and inputs the request gave you. A provider cannot add an input of its own yet: the design allows it before the first run is submitted ([decision 0006](../decisions/0006-evidence-key-and-trusted-base.md)), but no host builds a declared input into the key, so an answer that carries a `declared` field is refused (`neither-or-both`), like an answer with any other field beside `next` or `final`, and not read with the field dropped. Anything else a run names ends the check in `error`.
- **Which input list counts.** Three lists do three jobs. The `inputs` you enumerate are the most a check may read: sorted paths among the binding's files, including every path in `specified_by`, `targets` and `mapping`. Sort these three too, and name each file once: anything else is refused (`bad-inputs`), and the refusal names the first file out of place. The start request repeats exactly that list, with identities, beside an obligation that no longer carries `inputs`, and the whole list counts in the key. A run's `inputs` is the part of that list you stage for that run: the same identities, nothing added (`input-not-in-key`, `identity-mismatch`), and every file present that `specified_by`, `targets` or `mapping` names (`missing-input`). Any other enumerated input may be left out of a run; a pathlike argument then cannot name it and the executor is not given it. Leaving a file out of a run does not remove it from the key, so enumerate only files whose change should invalidate the result.
- **You may leave `inputs` and `targets` out** ([decision 0086](../decisions/0086-an-answer-may-leave-its-file-lists-out-and-a-key-holds-one-digest-for-each-list.md)). Without `inputs`, the check may read every file of the request. Without `targets`, it targets each of its inputs that neither `specified_by` nor `mapping` names. Do this if you can't tell which files a check reads, as with most test runners. Your whole answer is one line of at most 1,048,576 bytes, and with every file listed in every check, 100 source and 100 test files are already too many. If you can tell, write the lists: a change to any other file then leaves the result alone.
- **Definition names do not reach the check.** Enumerate receives definitions, but the check request carries none, and every entry in `specified_by` and `targets` must be one of the obligation's `inputs` paths: an entry that is not is refused as `unknown-file`, before anything runs. So when a definition is finer than a file — `area.sheet#rate`, say — do not put its name in `specified_by` or `targets`; put the files that materialise it there instead, and list those same paths in `inputs`. At file granularity the definition's name already is its path, which is why the examples above can use it in both places. When two definitions in one file need separate obligations, carry the definition name in `config`, where it is hashed into the key and comes back with the obligation at check time; nothing else in the check request tells them apart. For `mapping` all of this holds too.
- **A check can take several runs.** Every run is recorded in the evidence.
- **A run that exits is yours to interpret, whatever its exit status; a run that timed out, was cancelled or went over a limit ends the check in `error` and you are not asked.** The report says how the run ended (`exited`, `timed-out`, `cancelled` or `limit-exceeded`) and the exit status. If the tool answered "unknown", the verdict is `error`, not `passed`. The same goes for a file the tool could not read. A linter often reports that as one more finding, with the exit status of a broken rule, though it applied no rule there: tell the two apart by what the finding says. The verdict is `failed` only where the question is whether the file can be read, as for a compiler. Only a check that ran to completion and found what the obligation expects is `passed` ([decision 0005](../decisions/0005-closed-verdict-set.md)).
- **An obligation that expects a violation** (`expect` is `violated`, a planted defect) is `passed` only when your check ran to completion and found the violation it names. If the check ran to completion and did not find that violation — the defect survived — the verdict is `failed`, with `strength`, not `error`: the check answered, and its answer is that it cannot catch this defect. A violation of something else is not the named one and does not pass the defect. Reserve `error` for a check that could not answer: the run did not complete, the defect could not be planted as described, or the output does not show whether the named violation occurred.
- **Say what your check looks at, in its `kind`.** Give `check` if it looks at files that the project runs or delivers, as a test, a linter or a type checker does. Give `conformance` if it compares code with a specification, as described under conformance checks below. Give `specification` if it looks at a specification alone, such as a model of the system. What a model shows holds for the model and says nothing about the code. So a criterion that has such a check, and none that looks at code, shows no level until its owner has confirmed that it isn't about code ([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)). A planted defect has the kind of its check. The kind is part of the key and of what an owner confirms: if your provider starts to give another one, those checks run again, and each goal that names them has to be confirmed again.
- **Name a planted defect after its check.** Call it `CHECK::defect:NAME`, where `CHECK` is the obligation in its `defect_of`. Then every report, and every goal that an owner confirms, says what it is by the name alone. Any other name works too: what the owner confirms then also holds which check it is planted in ([decision 0104](../decisions/0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md)). Whatever its name, a check that turns into a planted defect, stops being one or moves to another check ends the confirmation of each goal that rests on it.
- **How a planted defect reaches the tool.** A planted defect is its own obligation, enumerated beside the check it guards, and its `config` describes the defect: the kernel hashes `config` into the key, so a different defect is a different check. Its inputs are the original files, at their original identities — no mutated copy is staged as an input, because a run may name only the inputs the request gave it, and the source files are never changed. The run plants it: either an input the tool reads already selects the defect (a mutant configuration among the inputs), or the run copies the inputs and changes the copy before the tool sees it ([how, for a tool that only reads files](#planting-a-defect-for-a-tool-that-only-reads-files)). A mutant configuration is a file of the project that selects the defect, and is listed like any other input. A second copy of a checked file with the defect already in it may not stand in for the original: list the original, and let the run make the change. Enumerating a defect is not mandatory for a check to pass; but where the policy sets `minimum.non_vacuity`, a passed check with no planted defect caught does not count toward its criterion, and everywhere else its assurance is reported `none-planted` rather than `shown`.
- **Builds** answer `final` with `outputs`: each output file by relative path and identity, and whether the build is `deterministic`. A build's kind is `build`.
- **Conformance checks** say whether code behaves as a specification says ([decision 0100](../decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md)). An obligation of the kind `conformance` is put to `conformance.check`, and one of the kind `check` or `specification` to `obligation.check`. It names a third list, `mapping`: the files that say which part of the code stands for which part of the specification. No other kind may have it (`bad-answer`). At least one file has to stand in each of the three lists, and none in two of them (`bad-inputs`). The `class` in your `strength` is the method you use, such as trace replay. Its rank says how much you compared. If your check only looks whether the mapping is complete, nobody has compared any behavior, and the rank is `documented`. A report names the files of all three lists, because your result is worth no more than the specification and the mapping are. Say in your `trusted_base` what you take from them. If you only compare the code with the specification, say that too: whether the specification asks for the right thing is then somebody's word. The provider kit changes one file of each list and wants to see the check fail, so [your fixture](#the-fixture-you-ship) says how.

The [conformance kit](../conformance/README.md#host-checks-rules-a-schema-cannot-express) requires a host to apply these limits. The code in brackets is the refusal the host records.

- **Nesting.** A message nested deeper than 64 levels is refused, after the line is read whole (`too-deep`). The `limits` in `hello` hold only `max_line_bytes` and `deadline_ms`, so this limit is not announced there.
- **Runs.** A check may ask for at most eight runs. A request for a ninth is refused (`too-many-runs`).
- **Arguments.** An argument that holds any of `/`, `\`, `~`, `@`, `$`, `%`, `..`, or a character outside printable ASCII must be, exactly and whole, one of the run's input paths or one `${tool:NAME}/PATH` (`bad-path`). A run description has no `env` field (`env-not-allowed`).
- **Output paths are fixed, and `cwd` is allowed.** You cannot pass an output path to the tool: an argument holding `/` must be exactly, and whole, a run input or a `${tool:NAME}/PATH` file, and a declared output is neither, so `out/report.txt` as an argument — or hidden in an option, as `-o=out/report.txt` — is refused (`bad-path`). That is why the examples' tools write to a fixed path the provider already knows and declares in `outputs`: pick a tool, or a wrapper inside its tree, whose output path is fixed. The one exception is a bare file name with no path character, which passes as a plain word; it then lands in the directory the program starts in. No output may have the name of an input of the run or of the check (`output-overwrites-input`). A run description may carry `cwd`: `cwd` is allowed, as the directory the program starts in, relative to the run's working directory, and the working directory itself when absent. It passes the path check like every other path (`bad-path` for `..`), and the executor starts the program there, so name a directory that exists among the staged inputs, as the TLC provider's model folder does. Declared output paths stay relative to the run's working directory, not to `cwd`, so a tool that writes `report.txt` in its starting directory is declared with that directory in front of the name, as `out/report.txt` is when the starting directory is `out`.
- **The run's working directory is private to that run, and no field names it.** No field names the run's working directory: not in the start request, not in the run description, and not in the report, so you neither choose it nor learn where it is, and there is no field to ask for a different one. Everything you name for a run — its inputs, its declared outputs and its `cwd` — is a relative path inside it. The program may make files and folders there. The executor stages that run's inputs in a directory private to that run, so several checks in one session do not share it, and neither do several runs of one check: the same fixed `out/report.txt` is a different file in each run, and nothing an earlier run left there is present for the next one beyond the inputs staged for it. A declared file output comes back, if at all, as a file reference the report names, exactly as `captured_output` does, and a directory output's `stored` location is likewise a path the executor chooses for that run and names in the report — read the path and identity from the report, not from a path you expect. Nothing makes the named path the declared one: no host today checks that the named path is the declared one. The provider kit's executor returns each file you declare, under a path that ends with the declared one. This repository's own two executors return none, so a run that declares a file ends `unavailable` there (both shipped providers declare `outputs: []` and read `captured_output`). So, if a report does name a declared file output, read it while answering that `run.result`, and check its identity against the report before you rely on it or attach it; do not keep the path and expect its bytes to stay yours while another check runs.
- **Tools.** Every tool a run names — the program's tool and each `${tool:NAME}` in an argument — must be declared in the manifest: a tool the manifest does not declare is refused (`undeclared-tool`). It must also be among the tools the check was given: a declared tool that is not among the tools the check was given is refused (`tool-not-in-key`), as is a named tool not listed in the run's own `tools` (`tool-not-in-run`), because the executor pins and reports the digest of the tools the run lists. Every entry of the run's `tools` must likewise be a tool the check was given, with the digest it was given: an entry naming another tool is `tool-not-in-key`, and an entry stating a different digest is `tool-digest-mismatch`. An entry holds a `name` and a `digest` and nothing else. The request says more of each tool, such as its `version`, so take those two from there and don't hand the entry back whole (`bad-description`). The refusal comes before anything runs, and there is no way to ask for another tool mid-check: the tools in the request are the tools the check has, so declare every tool the check may need in the manifest.
- **A tool you were not given.** A declared tool can be missing from a check's `tools`, because the site has not pinned it or because its version was ruled out (the next point). Look before you describe a run: naming it anyway is refused (`tool-not-in-key`) and says nothing about why. Answer `final` with the verdict `unsupported` and a `reason` of your own, such as `tool-not-given`. The tools are part of the key, so the check is asked again once the tool is there. The [provider kit](#judging-your-provider) leaves out each tool of your runs once, to see that you do. The verdict `unavailable` is not yours to give (`bad-verdict`): it comes only from an executor that could not be reached.
- **A tool in a version you cannot use.** Say which ones you can use with the `constraint` beside the tool in your manifest. A kernel holds the version that the site states against it, and against the project's own `[[tool]]` of that name. If one of them rules it out, your check isn't given the tool ([decision 0092](../decisions/0092-a-tool-in-a-version-that-was-ruled-out-is-not-given-to-a-check.md)). The same goes for a constraint outside [the grammar](configuration.md#version-constraints), such as `*`: it accepts no version, and the provider kit refuses such a manifest. A site may state a floor such as `>=22`, and then `>=22,<26` rules the tool out, because it doesn't accept every later version. If a constraint can't say what you need, judge by what the tool does or prints in a run, such as its own version line. Don't answer `unsupported` because of the version in the request: it isn't part of the key, so your answer would still stand after somebody has corrected the site file.
- **Entry point.** No entry point is given to a check provider: the request's `tools` carry name, version and digest, with `root` where the host places the tree in your working directory and a `listing`, where given, names the tree's files and which of them are programs — but neither says which file to start. An `entry` in the lock, or in a `tool.resolve` result, is not forwarded to the check. Name the program path yourself in the run description, from the tool you were written for, as the shipped providers do (`bin/node`, `bin/java`); a listing can confirm that path is in the tree, but it does not choose it for you.
- **Runtimes.** The program and the file it runs may belong to different tools. When your checker needs a runtime, name the runtime as the program's tool and name the other tool's file in an argument, as `${tool:checker}/lib/checker.jar` beside a program in the `runtime` tool. Declare both tools in the manifest, so both can be among the tools the check is given, and list both in the run's `tools` with the digests they were given, so the executor pins and reports both. Nothing supplies a runtime you did not name this way: a run starts exactly the program it describes. The program may be a link, as `bin/python3` is in many builds of Python, if it leads to a file of the same tree.
- **Environment.** You cannot set the tool's environment, and that does not make it empty: no host promises any particular environment for a run today. The executor chooses what the tool inherits, and the choice is in neither the run key nor the executor's report, so a result must not depend on it. Three traps follow. `PYTHONHASHSEED` is not set for you, so a Python tool's hash order can vary from run to run; sort output yourself. `HOME` may be the real user's home or may be absent, so reading it is reading an undeclared input. If your tool can't work without a home or a cache folder, as `go test` can't, start it from a runner that makes them in the run's folder. A Python tool importing its input modules writes `__pycache__` beside them unless you pass `-B`. Your own provider process today inherits the host caller's environment whole, so do not read it either.
- **Network.** No rule keeps a run from the network, and no report says what a run fetched there. That is an undeclared input, so a result must not depend on it. If your tool can fetch something by itself, turn that off by its own option, or start it from a runner that sets `HTTPS_PROXY` to an address nobody serves.
- **Strength.** A `passed` or `failed` verdict rests on at least one run (`verdict-without-run`). Its `strength` has a rank no higher than the manifest declares for the capability that was asked, `obligation.check` or `conformance.check` (`strength-above-ceiling`), and the same `class` as the manifest gives there (`strength-class-mismatch`). Declare the strength you will report in the manifest: a manifest whose `obligation.check` or `conformance.check` declares no `strength` is accepted, but then for that capability every `passed` or `failed` verdict is refused (`strength-above-ceiling`), because there is no ceiling for its rank to sit under.
- **Reach.** A tool that can stop early, at a time limit, a depth or a number of cases, may still exit with success. Read from its output whether it finished. If it did, state `finished: true` and what it covered. If it stopped early and found nothing, answer `error` with a reason such as `search-not-finished`: a `passed` with `finished: false` is refused (`unfinished-pass`). If it stopped early with a counterexample, answer `failed` with `finished: false`. If your tool can't tell you whether it finished, it can't give a pass. A run that was cut short by the executor never reaches you: the host records why ([decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)). The kernel does not check your numbers and compares them with nothing; it shows them beside the result. A result without `reach` still counts for now and is shown as `not-stated`, and [the provider kit](../conformance/README.md#how-a-provider-is-judged) reports it.
- **Captured output.** The report's `captured_output` is not one of the declared outputs: you do not declare it in the run description, and it does not appear in the report's `outputs` list. The executor names it separately, by path and identity, and the host verifies those bytes before you see the report, so you may read it in `run.result` like a declared output. It is what the program printed. No rule says how an executor joins standard output with standard error; the kit's own puts standard output first. So have your answer readable either way: print it as one line you can recognise. Its identity is the output digest in the evidence record. A file the tool wrote that is neither a declared output nor the captured output is not named in the report, so do not rely on reading it back.
- **Attachments.** An attachment need not be a declared output: any regular file in your working directory may be attached, including the captured output, as long as it is reached without a link, is at most 64 MiB, and its bytes have the identity it states (`bad-path`, `identity-mismatch`).
- **Waiting.** The host waits for a run at least its `limits.wall_ms` plus 60 seconds and at most 24 hours. A run that states no `wall_ms` is waited for 24 hours.
- **Choosing `wall_ms`.** You choose `wall_ms` for each run you describe; no host or kernel picks it for you, and the schema requires it. Size it for the slowest legitimate run of your tool on the inputs the request gave you, with room for a loaded machine. Too small and the run ends `timed-out`, which ends the check in `error` without asking you — a slow-but-right tool then proves nothing. Too large and a hung tool holds the check for that long (the host's wait is capped at 24 hours however large a value you state), so a generous bound is paid for in every hang. The shipped providers state fixed values chosen this way: 120 seconds for a Node test file, 30 minutes for a TLC model check.

## Example: intent.index

The kernel sends the claimed intent files and the obligations already enumerated
by the project's bindings. The example uses the Markdown intent provider and
the `widths` binding above. Save the following file as the intent named in the
request. The displayed bytes end with a line feed.

```text
---
id: "0001"
title: The introduction stays readable
owner: documentation reviewer
worker: documentation writer
parent: ""
touches:
  - docs/intro.txt
criteria: [{"id":"1","words":"No line exceeds 80 columns","gate":"hard","checks":["width/docs/intro.txt"]}]
---

# The introduction stays readable

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | No line exceeds 80 columns | hard | checks named `width/docs/intro.txt` |  |
<!-- end of criteria -->
```

The provider returns the original text, the owner and worker, and the criterion
linked to the exact obligation. Empty amendment and rejection lists mean there
are no amendments or unreadable files in this exchange. The kernel computes the
baseline identity and derives status from recorded acts and results.

`unmatched` lists the check patterns of a criterion that match none of the
obligations given, here none. The kernel matches no patterns, so only you can
say this. The report then names each of them in `not_matched`, and a project
whose criterion has a check beside such a pattern doesn't pass ([decision
0082](../decisions/0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md)).
Leave `unmatched` out for a criterion with `scopes`: the `patterns` on its
links tell it already, for each project apart.

`not_applicable` hands on what the owner declared about a criterion: the evidence
links that don't apply to it. Give a list of at least one of
`specification-code`, `code-runs` and `runs-world`, each of them once; any other
word is refused. With `specification-code` a criterion is about the specification
itself, so a model alone can give it a level once its owner has confirmed that
([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)).
No rule reads the other two yet, and a criterion that names one of them keeps its
project from passing. Leave the field out where nothing was declared.

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"intent.index","body":{"binding":"intents","files":[{"path":"intents/0001-intro.md","identity":"sha256:611296b209c65ef130aae2e646816e72487018d633982eec7ce54c8e6bc38e5e"}],"obligations":[{"binding":"widths","name":"width/docs/intro.txt"}]}}
{"type":"result","id":"1","capability":"intent.index","body":{"intents":[{"name":"0001","file":"intents/0001-intro.md","statement":"The introduction stays readable","text":"---\nid: \"0001\"\ntitle: The introduction stays readable\nowner: documentation reviewer\nworker: documentation writer\nparent: \"\"\ntouches:\n  - docs/intro.txt\ncriteria: [{\"id\":\"1\",\"words\":\"No line exceeds 80 columns\",\"gate\":\"hard\",\"checks\":[\"width/docs/intro.txt\"]}]\n---\n\n# The introduction stays readable\n\n<!-- criteria: written by tools/intents.py from the front matter; do not edit -->\n| # | Criterion | Gate | Checked by | Observed after delivery |\n|---|---|---|---|---|\n| 1 | No line exceeds 80 columns | hard | checks named `width/docs/intro.txt` |  |\n<!-- end of criteria -->\n","owner":{"id":"documentation reviewer"},"criteria":[{"id":"1","statement":"No line exceeds 80 columns","gate":"hard","links":[{"binding":"widths","obligation":"width/docs/intro.txt"}],"unmatched":[]}],"children":[],"touches":["docs/intro.txt"],"worker":{"id":"documentation writer"}}],"amendments":[],"rejected":[]}}
```

### An authored amendment

A provider that reports an authored amendment can return this alternative
response to the same `intent.index` request. The returned intent keeps its
original gate. The amendment records that prior gate and the proposed new
gate, reason, grantor and ticket. The ticket names the corresponding
[judgment act](../protocol/act-record.schema.json), which supplies the facts
a kernel grades.

```json
{"type":"result","id":"1","capability":"intent.index","body":{"intents":[{"name":"0001","file":"intents/0001-intro.md","statement":"The introduction stays readable","text":"---\nid: \"0001\"\ntitle: The introduction stays readable\nowner: documentation reviewer\nworker: documentation writer\nparent: \"\"\ntouches:\n  - docs/intro.txt\ncriteria: [{\"id\":\"1\",\"words\":\"No line exceeds 80 columns\",\"gate\":\"hard\",\"checks\":[\"width/docs/intro.txt\"]}]\n---\n\n# The introduction stays readable\n\n<!-- criteria: written by tools/intents.py from the front matter; do not edit -->\n| # | Criterion | Gate | Checked by | Observed after delivery |\n|---|---|---|---|---|\n| 1 | No line exceeds 80 columns | hard | checks named `width/docs/intro.txt` |  |\n<!-- end of criteria -->\n","owner":{"id":"documentation reviewer"},"criteria":[{"id":"1","statement":"No line exceeds 80 columns","gate":"hard","links":[{"binding":"widths","obligation":"width/docs/intro.txt"}],"unmatched":[]}],"children":[],"touches":["docs/intro.txt"],"worker":{"id":"documentation writer"}}],"amendments":[{"name":"width-limit-advisory","intent":"0001","changes":[{"what":"criteria/1/gate","from":"hard","to":"soft"}],"reason":"The introduction width check is advisory for this release.","granted_by":"documentation reviewer","ticket":"width-limit-advisory-grant"}],"rejected":[]}}
```

For a gate move, record the original gate in the intent. Save the complete delta under `amendment` on the owner ledger act, after confirmation and with the same ticket, intent and worker. The target is the canonical identity of the confirmed `baseline` and saved `amendment`. The saved delta stays effective if the provider later omits it. A matching refusal or a grant below the policy floor leaves the original gate in force. A provider-only proposal, a different copy under the same ticket or an unsupported delta remains a project doubt. A move to `deferred` needs an observation condition and time limit.

## Example: definition.index

A language provider names each definition, gives its identity, lists what it depends on, says how fine its granularity was, and names the files that materialise it ([decision 0004](../decisions/0004-definition-identity-comes-from-the-language-provider.md)). The identity must depend on content alone. A file you cannot read goes in `rejected` with a reason code; nothing is dropped silently.

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"definition.index","body":{"binding":"sheets","files":[{"path":"src/area.sheet","identity":"sha256:35137c536e268997095b9eb31cfa0cfe536d00dbf6126486e63c05dc35261154"},{"path":"src/broken.sheet","identity":"sha256:ba09ef587fd2742c341694074f8ea0ab5d42499bb193246b46c7cc185308fadf"}]}}
```

```json
{"type":"result","id":"1","capability":"definition.index","body":{"definitions":[{"name":"area.sheet#rate","identity":"sha256:45e84635bc4803c5cc5d456c798a13d37a7fd184f76b012b01c01676d5ce46c0","depends_on":[],"granularity":"definition","files":["src/area.sheet"]},{"name":"area.sheet#total","identity":"sha256:d92c6a81b2ff50096bcda80885427d1f59a25b5f483f7055523504925d16ab23","depends_on":["area.sheet#rate"],"granularity":"definition","files":["src/area.sheet"]}],"rejected":[{"path":"src/broken.sheet","code":"parse-error","detail":"line 3: unexpected end of formula"}]}}
```

### File-level definitions

If your tool has no finer index — you cannot name definitions inside a file — index at file level instead. This fallback is not specific to any one tool or language: any provider may offer `definition.index` this way, and it needs no tool and does not read the files' contents, because the request already supplies each claimed file's identity.

For a file-level index, give exactly one definition per claimed file, covering every claimed file once: `name` is the file path exactly, `identity` is copied from the request's file reference for that path, `depends_on` is `[]`, `granularity` is `"file"`, and `files` is `[path]`. Return the definitions in path order and `rejected` as `[]`: there is nothing to parse, so no claimed file is rejected for its contents. The host refuses a duplicate definition name or a materialising file that was not claimed (`bad-answer`), and an index that leaves a claimed file out, or rejects one, is incomplete (`definition-index-incomplete`), so the one-per-file shape above is the whole answer. The `widths` files from the verifier example, indexed this way:

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"definition.index","body":{"binding":"widths","files":[{"path":"docs/intro.txt","identity":"sha256:34a04005bcaf206eec990bd9637d9fdb6725e0a0c0d4aebf003f17f4c956eb5c"},{"path":"rules/width.cfg","identity":"sha256:d4f02eaafd1a9e9de7d10972ca8e47fa7a985825c3c9c1e249c72683cb3e4f19"}]}}
{"type":"result","id":"1","capability":"definition.index","body":{"definitions":[{"name":"docs/intro.txt","identity":"sha256:34a04005bcaf206eec990bd9637d9fdb6725e0a0c0d4aebf003f17f4c956eb5c","depends_on":[],"granularity":"file","files":["docs/intro.txt"]},{"name":"rules/width.cfg","identity":"sha256:d4f02eaafd1a9e9de7d10972ca8e47fa7a985825c3c9c1e249c72683cb3e4f19","depends_on":[],"granularity":"file","files":["rules/width.cfg"]}],"rejected":[]}}
```

The cost is granularity, not correctness. The identity changes whenever any byte of the file changes, however small the edit, and `depends_on: []` records no semantic dependencies, so a change in another file never changes this definition's identity; a check that reads both files must name both among its own inputs. The name is scoped by the binding that indexed it, so it means that path in that binding, not a definition inside the file.

## Example: decision.index

A decision provider maps its own status words onto `proposed`, `accepted`, `superseded` and `rejected`. `governs` names definitions, with the identity each had when the decision was written. When that identity changes, the kernel flags the decision for review.

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"decision.index","body":{"binding":"decisions","files":[{"path":"decisions/0001-flat-rate.md","identity":"sha256:86ae35d58a6aa3b5742df94ef9d7162219f0106a911ae1954c1f0604aaec805d"}]}}
```

```json
{"type":"result","id":"1","capability":"decision.index","body":{"decisions":[{"name":"0001","identity":"sha256:86ae35d58a6aa3b5742df94ef9d7162219f0106a911ae1954c1f0604aaec805d","file":"decisions/0001-flat-rate.md","title":"Use a flat rate","status":"accepted","governs":[{"name":"area.sheet#rate","identity":"sha256:45e84635bc4803c5cc5d456c798a13d37a7fd184f76b012b01c01676d5ce46c0"}],"supersedes":[]}],"rejected":[]}}
```

`intent.index` follows the same pattern. Its result is described in [messages.schema.json](../protocol/messages.schema.json) under `res_intent_index`.

## Example: store.blob

This exchange illustrates the draft message schema. The file `out/message.txt` contains the five bytes `hello`. A `put` request stores the file and returns its content identity.

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"store.blob","body":{"op":"put","file":"out/message.txt"}}
{"type":"result","id":"1","capability":"store.blob","body":{"identity":"sha256:2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"}}
```

A `get` request uses that identity and gives the destination path in `into`. The result names the retrieved file.

```json
{"type":"request","id":"2","deadline_ms":30000,"capability":"store.blob","body":{"op":"get","identity":"sha256:2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824","into":"work/message.txt"}}
{"type":"result","id":"2","capability":"store.blob","body":{"file":"work/message.txt"}}
```

## Example: tool.resolve

These draft messages use a synthetic release. Its only file is the program `bin/sheetc`, with the bytes `fixture sheetc` followed by a line feed. The toolchain returns the published digest of those bytes and the [digest of the tree listing](../protocol/tool-tree-digest.md). The request's `tree_into` names the destination for the tree.

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"tool.resolve","body":{"name":"sheetc","constraint":"=1.0.0","platform":{"os":"linux","arch":"x86_64"},"tree_into":"tools/sheetc"}}
{"type":"result","id":"1","capability":"tool.resolve","body":{"resolved":{"name":"sheetc","version":"1.0.0","platform":{"os":"linux","arch":"x86_64"},"digest":"sha256:31b45b96ab37d93b6eb6e9327768f2e59b1e36bcdc8207a9901bb53593a085a5","requires":[],"upstream":{"source":"https://example.com/sheetc/1.0.0/linux-x86_64/sheetc","published_digest":"sha256:08249184cb7b2bea25821a755fb3bf075c49dbfc9e8971644a74dddcead646b1"},"entry":"bin/sheetc","tree":"tools/sheetc"}}}
```

The same release has no Windows build in this example.

```json
{"type":"request","id":"2","deadline_ms":30000,"capability":"tool.resolve","body":{"name":"sheetc","constraint":"=1.0.0","platform":{"os":"windows","arch":"x86_64"},"tree_into":"tools/sheetc"}}
{"type":"result","id":"2","capability":"tool.resolve","body":{"unresolved":{"code":"no-build-for-platform"}}}
```

## Example: artifact.build

This draft exchange uses the pinned `sheetc` tree above. The fixture's configuration, source and output files contain `format=object`, `area: 12` and `fixture object` respectively, each followed by a line feed.

The kernel starts the build obligation. The builder describes a run that reads the two inputs and declares the tool’s fixed output `out/demo.o`.

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"artifact.build","body":{"op":"start","obligation":{"binding":"builds","name":"build/demo","kind":"build","specified_by":["rules/demo.cfg"],"targets":["src/demo.sheet"],"expect":"holds","config":{}},"inputs":[{"path":"rules/demo.cfg","identity":"sha256:58be2095a5f2dd75c3d6e928154de473bfdf982165e8e2eef4e25a0995485452"},{"path":"src/demo.sheet","identity":"sha256:b9a1815f4f1bcba0585246c9f3bc224dd3ef84d3d6efc6a95c27e76ef2112eb5"}],"tools":[{"name":"sheetc","digest":"sha256:31b45b96ab37d93b6eb6e9327768f2e59b1e36bcdc8207a9901bb53593a085a5","version":"1.0.0","root":"tools/sheetc"}],"platform":{"os":"linux","arch":"x86_64"}}}
{"type":"result","id":"1","capability":"artifact.build","body":{"next":{"program":{"tool":"sheetc","path":"bin/sheetc"},"args":["--rules","rules/demo.cfg","src/demo.sheet"],"inputs":[{"path":"rules/demo.cfg","identity":"sha256:58be2095a5f2dd75c3d6e928154de473bfdf982165e8e2eef4e25a0995485452"},{"path":"src/demo.sheet","identity":"sha256:b9a1815f4f1bcba0585246c9f3bc224dd3ef84d3d6efc6a95c27e76ef2112eb5"}],"outputs":[{"path":"out/demo.o"}],"limits":{"wall_ms":20000,"output_bytes":65536},"platform":{"os":"linux","arch":"x86_64"},"tools":[{"name":"sheetc","digest":"sha256:31b45b96ab37d93b6eb6e9327768f2e59b1e36bcdc8207a9901bb53593a085a5"}]}}}
```

The kernel returns the executor's report under the original check ID. The builder returns a successful build with the output identity and its determinism declaration. The captured log is empty.

```json
{"type":"request","id":"2","deadline_ms":30000,"capability":"artifact.build","body":{"op":"run.result","check":"1","run":1,"report":{"handle":"build-0001","end":"exited","exit_status":0,"platform":{"os":"linux","arch":"x86_64"},"tools_ran":[{"name":"sheetc","digest":"sha256:31b45b96ab37d93b6eb6e9327768f2e59b1e36bcdc8207a9901bb53593a085a5"}],"isolation":"best-effort","captured_output":{"path":"out/captured.log","identity":"sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},"outputs":[{"path":"out/demo.o","identity":"sha256:6cb54a97f497e7b39f196e09ff5a80126822b5a948c307aeb9c91401b4d86a52"}]}}}
{"type":"result","id":"2","capability":"artifact.build","body":{"final":{"verdict":"passed","outputs":[{"path":"out/demo.o","identity":"sha256:6cb54a97f497e7b39f196e09ff5a80126822b5a948c307aeb9c91401b4d86a52"}],"deterministic":true}}}
```

## Conformance check example

A provider that does this for a whole model is in [providers/replay](../providers/README.md), and [its page](replaying-a-model.md) shows a project that uses it. This draft exchange replays one `activate` transition from an initial value of `false`. The files and tool are synthetic. The provider declares `trace-replay` at the `sampled` rank in its manifest.

### Mapping files

The specification says `activate: enabled := true` and the implementation says `activate: power := true`. The mapping file says `enabled -> power`. Each file ends with a line feed. The obligation names each file in its role, and the kernel sends all three in `inputs`. The checker includes all three in the run's inputs. The tool writes to its fixed report path.

```json
{"type":"request","id":"1","deadline_ms":30000,"capability":"conformance.check","body":{"op":"start","obligation":{"binding":"replay","name":"power/activate","kind":"conformance","specified_by":["spec/power.spec"],"mapping":["map/power.map"],"targets":["src/power.impl"],"expect":"holds","config":{"event":"activate","initial":false}},"inputs":[{"path":"map/power.map","identity":"sha256:8eb30fddebbc4fcd923028af8b181d71044e665af5b93d8fc3b8b70c7762ad89"},{"path":"spec/power.spec","identity":"sha256:f74cadc42cd18f983b9ddb34f7cc5ecada36c60b47cd9367da9b302c06099d64"},{"path":"src/power.impl","identity":"sha256:7aa21f553c6fd2b84b6fd4599f4ab11180340c53c4a68e29637c300592558450"}],"tools":[{"name":"replaycheck","version":"1.0.0","root":"tools/replaycheck","digest":"sha256:25ad79c15d863f065b8b1a5e6c6f99098500fb478fa9417cea976c1d4aee5a03"}],"platform":{"os":"linux","arch":"x86_64"}}}
{"type":"result","id":"1","capability":"conformance.check","body":{"next":{"program":{"tool":"replaycheck","path":"bin/replaycheck"},"args":["--event","activate","--initial","false","--spec","spec/power.spec","--impl","src/power.impl","--map","map/power.map"],"inputs":[{"path":"map/power.map","identity":"sha256:8eb30fddebbc4fcd923028af8b181d71044e665af5b93d8fc3b8b70c7762ad89"},{"path":"spec/power.spec","identity":"sha256:f74cadc42cd18f983b9ddb34f7cc5ecada36c60b47cd9367da9b302c06099d64"},{"path":"src/power.impl","identity":"sha256:7aa21f553c6fd2b84b6fd4599f4ab11180340c53c4a68e29637c300592558450"}],"outputs":[{"path":"out/replay.txt"}],"limits":{"wall_ms":20000,"output_bytes":65536},"platform":{"os":"linux","arch":"x86_64"},"tools":[{"name":"replaycheck","digest":"sha256:25ad79c15d863f065b8b1a5e6c6f99098500fb478fa9417cea976c1d4aee5a03"}]}}}
```

### Evidence from the replay

The tool tree contains one program, whose fixture bytes are `fixture replaycheck` followed by a line feed. The executor's report names the tool digest, an empty captured log and a replay file containing `activate: enabled false -> true | power false -> true` followed by a line feed.

The kernel sends that report in `run.result`, where `check` names the original start request. The checker returns `passed` for the replayed transition, attaches the replay file and states what this result assumes about the replay adapter.

```json
{"type":"request","id":"2","deadline_ms":30000,"capability":"conformance.check","body":{"op":"run.result","check":"1","run":1,"report":{"handle":"replay-0001","end":"exited","exit_status":0,"platform":{"os":"linux","arch":"x86_64"},"tools_ran":[{"name":"replaycheck","digest":"sha256:25ad79c15d863f065b8b1a5e6c6f99098500fb478fa9417cea976c1d4aee5a03"}],"isolation":"best-effort","captured_output":{"path":"out/captured.log","identity":"sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},"outputs":[{"path":"out/replay.txt","identity":"sha256:febb3aa928812dfbcdc1ff16e8c3efb37a0c98371419bda6eac39bdb58d16b26"}]}}}
{"type":"result","id":"2","capability":"conformance.check","body":{"final":{"verdict":"passed","strength":{"class":"trace-replay","rank":"sampled"},"trusted_base":["the replay adapter reports the implementation's power state after activate"],"attachments":[{"path":"out/replay.txt","identity":"sha256:febb3aa928812dfbcdc1ff16e8c3efb37a0c98371419bda6eac39bdb58d16b26"}]}}}
```

## Planted defects for Node tests

Where the policy sets `minimum.non_vacuity`, a check counts toward a hard criterion only when it has been shown able to fail: it has planted defects, obligations with `expect` set to `violated` and a `defect_of` naming it, and each of them was caught. Without that setting a check counts without them. The reference Node test provider, `dodona.node-test`, reads a test's planted defects from a sidecar file ([decision 0056](../decisions/0056-a-node-test-names-its-planted-defects-in-a-sidecar.md)). A sidecar stands beside its test file and is called like it, with `.defects.json` in place of the ending: `add.test.defects.json` beside `add.test.js`.

**A sidecar counts only if the binding matches it.** The provider sees only the binding's files, so a sidecar the binding's `match` does not select is never read, and its test stays with no planted defect. A pattern such as `tests/*.test.js` does not select the sidecar `settlement.test.defects.json` beside `examples/checkout-retry/tests/settlement.test.js`; name the sidecars too. For the [checkout example](../examples/checkout-retry/dodona.toml):

```toml
[[binding]]
name = "checkout-tests"
provider = "dodona.node-test"
capabilities = ["obligation.enumerate", "obligation.check"]
match = ["checkout.cjs", "tests/*.cjs", "tests/*.test.js", "tests/*.test.defects.json"]
```

The sidecar is one JSON array. Each entry has exactly five string fields: `name`, unique in the sidecar, non-empty and without `#`, `\` or `:`; `test`, the name of the top-level test or suite that has to notice the mistake; `file`, a path among the binding's files; `find`, a non-empty text that occurs exactly once in `file`; and `replace`, the text that takes its place.

That sidecar could read:

```text
[{"name": "paid retry left unsettled", "test": "a paid retry settles and a late reply leaves it settled", "file": "checkout.cjs", "find": "const SETTLE_PAID_RETRY = true;", "replace": "const SETTLE_PAID_RETRY = false;"}]
```

Each well-formed entry is an obligation beside the test file's own, called like that one with `::defect:NAME` after it, with the whole entry in its `config` and the sidecar among its inputs. A sidecar that is not one JSON array, or repeats a name, is rejected whole (`defects-malformed`), and so is one that stands beside two test files (`defects-of-two-files`); a bad entry is rejected with its reason (`defect-malformed`, `defect-test-unknown`, `defect-file-outside`). The check copies the binding's files into a fresh folder, keeping their relative paths, and runs the test file on that unchanged copy first. Only if it passes there, with the entry's test in it, does the check copy the files again into a second fresh folder, make the one replacement there and run the file again, so that nothing the clean run wrote can decide the defect run; both folders are removed afterwards and the source files are never changed. If the project has [installed packages](first-run.md#your-own-project), each copy gets a link to them, which is taken away before the folder is removed. The check keeps at most 8 MiB of each of the clean run's output streams, the same number as the run's `output_bytes`; a clean run that prints more is stopped and comes out `clean-copy-failed`. The defect is caught (`passed`) only when the clean copy passed, the entry's test then failed, and everything that failed in it was its own code or that of its cases ([decision 0081](../decisions/0081-a-node-tests-cases-count-as-its-own-and-a-test-file-without-a-test-is-refused.md)). A defect that this test does not notice is `failed`, whatever the other tests of its file do ([decision 0085](../decisions/0085-each-node-test-file-is-one-check-and-its-verdict-is-nodes-own.md)). A `find` that no longer occurs exactly once is `error` (`stale-defect`), as is any other outcome: `clean-copy-failed` (the file did not pass on the unchanged copy, most often because the binding leaves out a file a test reads; add that file to the binding's `match`), `defect-test-unknown` (no test of that name ran, or more than one), `not-this-test`, `defect-broke-loading` (the test or a case could not load or parse something), `not-the-tests-own-failure` (a hook failed, for example, or a case ran out of time), `failure-untraceable` (nothing shows whose failure it was) or `result-and-exit-disagree`.

**Let the test wait for what it starts.** Node cannot say which test an error belongs to when it is thrown in a timer, a callback, an event's listener, a stream or a worker, when it is a string and not an error, or when a plan is not met. Such a failure ends in `failure-untraceable`, even beside one of the test's own, because a hook's can look the same. Wait for the work in the test and assert on the outcome, for example with `await assert.doesNotReject(…)`, or plant a mistake that gives a wrong answer and does not throw.

## Reason and rejected codes

A final `reason` (for `error` and `unsupported`) and a `rejected[].code`
are stable machine-readable values: lowercase words joined by hyphens.
They are **not a closed list** to pick from. A provider coins the value
that names its own situation, keeps it stable once shipped (a reader may
match on it), and puts the human explanation in `detail` or `summary`,
never only in the code. A report passes on the `code` and the `detail` of each
refused definition, in `not_checkable_why`, and a run's report a final's
`reason`, in `not_answered` ([decision
0082](../decisions/0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md)).
It leaves out the `summary` of a check that ended without a verdict, so choose
a `reason` that tells the reader enough to go on.
Reuse a value below when it means the same thing;
coin a new one rather than stretching a value to a second meaning. The
host does not interpret a provider's reason beyond carrying it: an
`unsupported` reason is recorded as the scheduling reason for that exact
key, and an `error` reason as the reason why the check has no answer. So the
same situation must keep the same reason: a record is matched by its key, and
a new word for an old failure looks like news in the ledger. An answer whose
reason is missing or is not such a word is recorded as `no-reason-given`. Error-message `code` values are different: that list is closed
in the schema (`invalid-request`, `unsupported`, `unavailable`,
`submission-conflict`, `unknown-handle`, `internal`).

Values the shipped providers emit, registered here so the same situation
gets the same name:

| Value | Where | Means |
|---|---|---|
| `not-an-intent` | intents `rejected` | The path is not `intents/` followed by a number and `.md` |
| `read-more-than-one-way` | intents `rejected` | The intent file reads more than one way |
| `no-id` | intents `rejected` | The front matter gives no `id` |
| `not-js` | node-test `rejected` | A file named like a test that ends in `.jsx`, `.ts`, `.mts`, `.cts` or `.tsx`, not in `.js`, `.mjs` or `.cjs` |
| `name-is-pattern` | node-test `rejected` | A test file whose name Node reads as a pattern, such as `[id].test.js`, so that it might run another file |
| `defect-that-removes-nothing` | tlc `rejected` | A planted defect whose removal changes nothing |
| `defect-of-nothing` | tlc `rejected` | A planted defect of no obligation |
| `for-not-followed` | tlc `rejected` | `"for"` on a case not named `mutant_` or `unreach_`, where it would be ignored |
| `planted-not-understood` | tlc `rejected` | `"planted"` with a value other than `true`, or on a case that must find no violation and is not an `unreach_` case |
| `not-this-test` | node-test final `reason` | The test the check is named after is not among the results, is there twice, or is marked as skipped, to do or expected to fail |
| `no-test-ran` | node-test final `reason` | No test ran in the file, or all that did are marked |
| `result-and-exit-disagree` | node-test final `reason` | The reported result and the exit status disagree |
| `did-not-complete` | tlc final `reason` | The tool did not complete |
| `defects-malformed` | node-test and replay `rejected` | A sidecar that is not one JSON array, or repeats a name, rejected whole |
| `defect-malformed` | node-test and replay `rejected` | A sidecar entry that is not well-formed |
| `defects-of-two-files` | node-test `rejected` | A sidecar beside two test files, such as `X.defects.json` beside `X.js` and `X.mjs` |
| `defect-test-unknown` | node-test `rejected`, node-test final `reason` | A sidecar entry naming no top-level test of the file, or a name that not exactly one of them has |
| `defect-file-outside` | node-test `rejected` | A sidecar entry naming a file outside the binding |
| `stale-defect` | node-test and replay final `reason` | A planted defect's `find` no longer occurs exactly once |
| `defect-broke-loading` | node-test final `reason` | With the defect planted, the test or a case could not load or parse something |
| `not-the-tests-own-failure` | node-test final `reason` | Something failed that is not the test's own code or a case's: a hook, for example, or a time limit |
| `failure-untraceable` | node-test final `reason` | The test failed, and nothing shows whose failure it was |
| `clean-copy-failed` | node-test final `reason` | The clean copy could not be made or run (from #298) |
| `package-not-found` | node-test final `reason` | Node found no package of a name that the test or its code asks for. What Node printed names it |
| `installed-files-claimed` | node-test final `reason` | The binding matches `node_modules` itself or files in it, in upper or lower case, where the link to the installed packages has to stand |
| `no-nameable-package` | node-test final `reason` | The folder of installed packages holds neither a file at its top nor a package with a `package.json` that a run could name |
| `replay-malformed` | replay `rejected` | A description that isn't JSON, lacks a field, has one that nobody knows, or holds a value that no replay can use |
| `steps-malformed` | replay `rejected` | The list of steps isn't one that `steps_from_tlc.py` writes |
| `replay-file-outside` | replay `rejected` | The list, the mapping or a file of the model isn't among the binding's files |
| `variables-not-told` | replay `rejected` | `compared` and `not_compared` together don't name each variable of the model once |
| `action-is-replayed` | replay `rejected` | `not_replayed` names an action that the list of steps has |
| `no-code` | replay `rejected` | Every file of the binding belongs to a model or a mapping, so none is left to be the code |
| `defects-without-a-replay` | replay `rejected` | A list of planted mistakes whose description isn't there |
| `defect-outside-the-code` | replay `rejected` | A mistake planted in a file that isn't the code: the model, the list or the mapping, for example |
| `steps-of-another-model` | replay final `reason` | A file of the model has changed since the list of steps was made from it. Make the list again |
| `too-many-ways` | replay final `reason` | The replay would have to go more than 10,000 ways. Give a smaller `length`, or `schedules` |
| `no-such-way` | replay final `reason` | `schedules` names a way that the model doesn't have |
| `clean-copy-differs` | replay final `reason` | The code differs from the model before anything is planted, so nobody can tell whether the planted mistake was noticed |
| `mapping-does-not-load` | replay final `reason` | The mapping or the code that it loads can't be loaded, or it exports no `actions` |
| `action-not-mapped` | replay final `reason` | The mapping has no function for an action that the list of steps or `not_replayed` names |
| `action-not-in-the-model` | replay final `reason` | The mapping has a function for an action that neither the list of steps nor `not_replayed` names |
| `mapping-shows-other-variables` | replay final `reason` | `seen` gives back other variables than `compared` names |
| `replay-stopped` | replay final `reason` | The code or the mapping threw an error, or `seen` gave back a value that no model has. What the run printed says which |
| `replay-cut-short` | replay final `reason` | The replay ended before it had gone every way, or it was cut off. The code ended the process, for example, the time was up, or more than 8 MB were printed |
| `another-step-of-the-model` | replay final `reason` | The code shows what the model says after another step of the same name than this way asks for. The code may be right. Let the mapping steer it by `after` |

## Where to look for the exact shape

| You need | Look at |
|---|---|
| Every message and every field | [messages.schema.json](../protocol/messages.schema.json). The definitions named `req_` and `res_` followed by the capability, with dots as underscores, are the request and result bodies |
| The manifest | [provider-manifest.schema.json](../protocol/provider-manifest.schema.json) |
| Names, verdicts, platforms, strength | [common.schema.json](../protocol/common.schema.json) |
| What gets pinned for your tools | [lock.schema.json](../protocol/lock.schema.json) |
| The evidence body native project `run` writes after a completed check | [project-evidence.schema.json](../protocol/project-evidence.schema.json) |
| The richer draft evidence record | [evidence-record.schema.json](../protocol/evidence-record.schema.json) |
| How a project is configured to use you | [configuration.md](configuration.md) |
| What the project requires to pass | [policy.schema.json](../protocol/policy.schema.json) and the [policy configuration](configuration.md#policy) |

## Testing an implementation

A kernel's `session` command, like the reference `tools/provider_host.py`, holds one session with your provider ([conformance kit, "Session"](../conformance/README.md#session)). After your manifest it always sends the same single request, `{"type":"request","id":"1","deadline_ms":D,"capability":"decision.index","body":{"binding":"decisions","files":[]}}` with D the deadline it was given, and it answers `ok` only when you return a `result` for `decision.index`. A provider that does not offer `decision.index`, such as a pure verifier, rightly answers that request with the error code `unsupported`, and the session then ends `{"outcome": "error", "reason": "provider-error"}`: that outcome says the probe was not served, not that your provider broke a session rule.

### Judging your provider

The provider kit judges a provider rather than a host ([decision 0072](../decisions/0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md)). Give it the command that starts your provider. It needs Python and no kernel:

```text
python conformance/provider/run_provider_kit.py -- python my_provider.py
```

The kit starts your provider many times, each time in a private folder that is not the one you are in. It makes an argument that names a file absolute first; nothing else in the command may depend on the folder. `--deadline-ms N` sets the time it announces for `hello` and for every request, 10 seconds unless you say otherwise. It has three parts:

- **The session** and **the wire** are the rules in the table. They are about how your provider talks, not whether it is right.
- **Your answers**, judged for a verifier only: your verdicts are compared with those [the fixture you ship](#the-fixture-you-ship) expects, through both seed kernels. It is run when you give it `--fixture` and `--site`. Without them the report says `"fixture": "not-run"` and `"passes_the_kit": false`, and `session and wire judged; answers not judged`.

Only a provider that passes all three parts passes the kit. One that offers neither `obligation.check` nor `conformance.check` never does, because nothing judges the answers of an indexer or a builder yet. Both kernels ask for each check under the capability of its kind. If you offer both capabilities, your fixture has to show both kinds of check.

| Rule | Part | What it requires |
|---|---|---|
| `manifest` | session | `hello` is answered in time with one `manifest` that fits its schema and lists no capability twice, and never with a second. One session spells its messages with the keys in another order: read them as JSON, not as text |
| `echo` | session | The echo comes back unchanged |
| `offered-version` | session | The manifest names a version `hello` offered |
| `no-common-version` | session | Offered only versions you do not speak, you write nothing and exit before the deadline, with any status. Read `protocol` in `hello`; do not answer with your own version regardless |
| `only-messages` | session | Every byte on standard output belongs to a whole message a provider may send: a `manifest`, a `result` or an `error`. No banner, no log line, no carriage return, no byte-order mark, no repeated key, no fraction, no nesting deeper than 64 levels |
| `line-limit` | session | No line is longer than the `max_line_bytes` that `hello` announced. The kit announces a small one, twice the length of your manifest or 1024 bytes if that is more. Your manifest fits. When an answer would not, send the short `error` described in [the session](#the-session). The kit judges the length of the line you send, not the code of that `error` |
| `exit-after-shutdown` | session | After `shutdown` you send nothing more and exit with status 0 within one second |
| `exit-after-close` | session | The same when your input closes without a `shutdown` |
| `enumerate-too` | session | If you offer `obligation.check`, `artifact.build` or `conformance.check`, you offer `obligation.enumerate` |
| `answer` | wire | Every request gets one answer: a `result` for the capability asked, or an `error`, that fits the schema. Exiting is no answer. The parts of an index also have to fit each other. No definition is listed twice. A check gets one plan in a criterion, and no plan asks for more agreeing runs than it has. A link names only patterns of its criterion's scopes, and every scope has a name. A planted defect is of the same `kind` as the check it is planted in. Each list of files in an obligation is sorted, with no file twice and none that you weren't given. A conformance check has a file in each of its three lists, and none in two of them |
| `same-id` | wire | The answer carries the request's `id`. The kit's ids are not a count from 1 |
| `in-time` | wire | The answer comes within the request's `deadline_ms` |
| `unsupported` | wire | A request for a capability your manifest does not offer gets an `error` with the code `unsupported` |
| `fixture` | answers | Your fixture keeps [every rule of a fixture](#the-fixture-you-ship) and fits your manifest. It names the manifest's tools. For each of `obligation.check` and `conformance.check` that you offer it has a check that passes and one that fails, neither of them a planted defect. It has the field `conformance` if you offer `conformance.check`, and only then |
| `enumerated` | answers | You enumerate exactly the obligations your fixture lists, once each, with `defect_of` where it says so. You reject nothing, and each list of files is as the rule `answer` asks. You offer the capability that each check's kind needs, or no project could run it. The files that the fixture's field `conformance` names stand in the lists it says |
| `verdicts` | answers | Each obligation gets the expected verdict through each kernel. A run a kernel refuses is no verdict. If a kernel refuses your answer for its shape, the kit names the field or the place |
| `reach` | answers | Every `passed` and `failed` says how far the check looked, in the final's `reach` ([the rules for checks](#rules-for-checks-that-need-tools) say what to put there). The kit judges that it is there, not whether it is true |
| `without-a-tool` | answers | Asked again without one of the tools that its runs used, your provider asks for no run with that tool and gives no false verdict. Among the checks whose runs used the tool, the kit asks one that should pass and one that should fail, of each kind you offer. The answer to give is `unsupported` ([rules for checks](#rules-for-checks-that-need-tools)). `error` is taken too, and so is the expected verdict if you reach it in another way. If the tool stands in the project, `failed` is taken as well: a test may rightly fail in a project that lacks what it loads |
| `unanswered` | answers | When the tool exits without answering, you answer `error`, after a run. A fixture that says why its tool always answers leaves this out, and the result quotes the reason |
| `follows-change` | answers | After the declared change the verdict is the one stated, and with the bytes back it is the first one again |
| `each-list` | answers, if you offer `conformance.check` | The conformance check that your fixture names is `failed` after a change to its specification, to its mapping or to its code, each made alone. If it still passes, it never looked at that list. `error` is no answer here either. It has to be the same check after the change: of the kind `conformance`, no planted defect, and with the same three lists |
| `unlisted` | answers | The verdict and the runs you ask for stay the same when a fixture file outside this check's inputs disappears or its bytes change |
| `undeclared` | only with `--undeclared` | After a change your fixture does not declare, the verdict is the one stated by whoever made it |

The kit asks for every capability of the protocol, whether you offer it or not. Its requests are well-formed, name small text files that exist in the folder, and mean nothing to your tool: an `error` such as `invalid-request` is a good answer, and so is a `result` that lists nothing. The request for `intent.index` lists two checks, as a host's does, and a link may name them. If you answer a check with `next`, the kit runs nothing; it sends back the report of a run that exited with status 1 and printed nothing, and you must answer that too.

To have your answers judged, name what your machine has in a site file. It needs two different kernels, and the kit says which part of the file it can't use:

```text
{
  "kernels": {
    "first": {"command": ["kernel/target/release/dodona-kernel"], "path": "kernel/target/release/dodona-kernel"},
    "second": {"command": ["node", "kernel2/dodona-kernel2.js"], "path": "kernel2"}
  },
  "executor": {"command": ["my-executor"], "supplied_by": "who set it up"},
  "tools": [{"name": "ruler", "version": "1", "path": "tools/ruler"}]
}
```

```text
python conformance/provider/run_provider_kit.py --fixture my_fixture/fixture.json --site site.json -- python my_provider.py
```

The kit measures the `path` of each kernel and tool: a file by its bytes, a folder by its [tree digest](../protocol/tool-tree-digest.md). Name a kernel's whole folder if it is more than one file. The `version` of a tool must be one that the `constraint` in your manifest accepts, because no project would give your checks another. If it isn't, the answers are `NOT RUN`, and the report names the version and the constraint. The executor is one that a project's run could use: it gets `{"runs": [{"number", "run_key", "run"}]}` on standard input and prints `{"ended": true, "reports": [{"run_key", "report"}]}` on one line, with the digest of the tool it really ran. The kit works on a copy of your fixture's project and never changes yours.

If you have no executor, use the kit's own: `["python", "conformance/provider/pinned_executor.py", "/full/path/to/site.json"]`, where the last word is this same site file. It runs any tool the file names, and then the `path` of each tool must be a full path. Six things to know:

- A tool that is a single file holds only that file, so the last part of your `program` path must be its name. Name the whole folder of a tool that is more than one file.
- A program must be one that your platform can start by itself. For a script, name its runtime as the program and the script as `${tool:NAME}/PATH`. A library is a tool too. A folder can't be an argument, so name one file of it, and let your script find the folder from that.
- Your run finds its declared inputs and nothing else. What it prints comes back with standard output first and standard error after it, and so does each file you declared as an output. A declared file that is missing and not `optional` ends the check in `error`. So does anything at its place that is no plain file, such as a link or a folder, `optional` or not.
- Your run is over when its program ends. What the program started and left running is ended then, and a file it was still writing comes back half done.
- A run that keeps a folder or sets `memory_bytes` ends `unavailable`, because this executor can do neither.
- It measures each tool before the first run that uses it and after the last. If a run changed one, every run that listed it is `cancelled`, however it had ended, and says which files are different. So keep caches out of your tools.

**A change you did not declare.** You wrote the fixture, so agreeing with it shows little about files you never saw. Someone else can add `--undeclared FILE` to the command above, once your provider is fixed at a commit. The file holds one change in the shape of the fixture's own `change`, and `becomes` names a file beside it:

```text
{"input": "wide.txt", "becomes": "wide-2.txt", "obligation": "wide", "verdict": "passed"}
```

They take the verdict from the tool's own output, never from your provider. It must be `passed` or `failed`, and another verdict than your fixture expects before the change. The bytes must be none that your fixture already gives that file. A file that breaks this leaves the rule `NOT RUN` and says why: it is their mistake, not yours. The result says under `undeclared_change` whether the rule held, or `not asked for`. If it was asked for and did not hold, your provider does not pass the kit.

Each rule ends `held`, `BROKEN` with the reason, or `NOT RUN`. A rule about something that you don't offer is `n/a`: the kit doesn't ask it and says why. The exit status is 0 when every rule that was asked held, 1 when your provider broke one, and 2 when it broke none but something was not run. What is not yours is never told as yours. A run that did not take place, a run that keeps a folder (the kit cannot read one yet), a report that leaves out a file your run declared and that is not `optional`, or a kernel that stopped, leaves the rule `NOT RUN`. A line starting `KERNELS DISAGREE` means that the two kernels gave another verdict or took another number of runs. The kit does not ask again to see which answer holds, so this is a finding against the kernels unless your provider or its tool does not answer the same question the same way twice: run the kit again before you report it. A line starting `KIT DEFECT` is a finding against the kit; please report it.

The last line is the result, as JSON. Beside the rules it names the kit's commit, the protocol version, the platform, and your provider: the name and version of its manifest and the digest of each file its command names. When your answers were judged it also names the kernels, the executor and who supplied it, the fixture's files and the tools, each with its digest. `asked_without` names each tool that was left out once, with the checks that were asked again. A tool that no run used isn't there. `not_asked` names each rule about something that you don't offer, with the reason. Keep the result whole when you record a run, and say who wrote the fixture. The kit's `commit` is `null` when its files are a copy and not a checkout: then write down yourself which commit they are from.

**Files outside the inputs.** If the limit for `wide.txt` comes from `limit.txt`, put both files in the fixture and list both in that check's `inputs`. Otherwise changing the limit can leave an old pass in force. Omitting `inputs` includes every file given to your provider.

The kit tries one unlisted fixture file at a time. In a private copy it asks the first kernel again with that file absent and the second with different bytes. It compares each kernel with its own first answer. A different verdict breaks `unlisted` with `another-verdict`. Changing even one option in a requested run breaks it with `another-run`, even if the verdict stays the same. The result's `undeclared_inputs` says what was tried or why there was nothing to try. If a trial cannot finish, it earns no pass. It does not vary environment variables or network access. The kit cannot tell which files your tool opened.

The kit judges a provider only on what its fixture exercises: a wrong verdict in a case your fixture does not hold goes unnoticed. Without a fixture it does not judge whether your verdicts are right or whether the runs you describe would be accepted ([Rules for checks that need tools](#rules-for-checks-that-need-tools)). It never judges a whole project's run.

### Planting a defect for a tool that only reads files

A linter, a type checker or a compiler reads files and reports on them. It can't change one first, and a run is one program with an argument list, with no shell between. So a provider for such a tool brings a small program of its own, the *runner*, and a runtime to start it, unless the tool can run a script itself. The runner:

1. copies the run's inputs into a new folder in its working directory, keeping their relative paths;
2. runs the tool there on the unchanged copy. If the obligation the defect belongs to would not be `passed` there, the defect shows nothing, and the runner says so. A finding that belongs to another obligation does not count;
3. copies the inputs again into a second new folder, and makes the one replacement there. If the text to replace is not there exactly once, the runner says that the defect no longer fits the file;
4. runs the tool on the second copy, prints what it found, and removes both folders.

Your provider reads that output and answers `passed` only if the tool named the violation the defect should cause. The other endings in steps 2 and 3 are `error`, not `failed`: the question was not answered.

Give the runner a tool name and a version of its own. Then the checker's tree stays as its publisher made it, and its `version` still says which checker ran. The site pins each tree, and an argument can name a file in any tool of the run. For a checker `ruler`, a runner `ruler-runner` and a runtime `python`:

```text
"program": {"tool": "python", "path": "bin/python3"},
"args": ["-I", "${tool:ruler-runner}/run.py", "${tool:ruler}/bin/ruler", "narrow.txt", "defects.json", "long-line"]
```

Here `narrow.txt` is the file under check, and `defects.json` is a file of the project that says what to replace for the defect `long-line`. Both are inputs of the run. The Node test provider keeps such a file beside each test ([decision 0056](../decisions/0056-a-node-test-names-its-planted-defects-in-a-sidecar.md)). Its runtime takes a script as an argument, so its runner needs no tree.

A tool that reads more files needs them all in the copy. Give the runner the path of every input, each as an argument of its own, as the Node test provider does. No rule limits how many there are, but an operating system limits how long a command line may be. Where that is too short, the runner can copy all that is in its folder when it starts.

### The fixture you ship

A verifier can keep every rule above and still be always wrong. So its author ships a fixture beside it: a small project, and a file that says which verdict a correct provider gives for each obligation there. The shape is [provider-fixture.schema.json](../protocol/provider-fixture.schema.json), a draft that may change. For a tool `ruler` that measures lines, with the folders `project` and `changed` beside the file:

```text
{
  "format": "0.1",
  "project": "project",
  "binding": "widths",
  "files": ["narrow.txt", "wide.txt"],
  "tools": ["ruler"],
  "obligations": [
    {"name": "narrow", "verdict": "passed"},
    {"name": "narrow::defect:long-line", "verdict": "passed", "defect_of": "narrow"},
    {"name": "wide", "verdict": "failed"}
  ],
  "change": {"input": "wide.txt", "becomes": "changed/wide.txt", "obligation": "wide", "verdict": "passed"},
  "unanswered": {"input": "narrow.txt", "becomes": "changed/not-text.txt", "obligation": "narrow", "verdict": "error"}
}
```

- `obligations` lists every obligation your provider enumerates on the project, with its final verdict. For a planted defect, `passed` means that it was caught. One your tool misses may be listed as `failed`, beside another of the same obligation that is caught.
- `tools` names each tool of your manifest. One that [stands in the project](#what-the-manifest-fields-do-today) may be left out, because a project may lack it. If you name it, the kit copies it to its place in the fixture's project. That place has to be in the project, and neither a file of yours nor another such tool may stand there.
- `change` gives one input other bytes, those of the file `becomes` names. The verdict on the obligation must then be the one stated, and must come back when the bytes are restored. This shows that your verdict follows the bytes the check was given. The kit asks your provider to enumerate again after every change, and the obligation must still be there.
- `unanswered` shows a tool that exits without answering the question, which must end in `error`. Leave it out if an obligation of the list already does. If your tool has no such ending, write `{"impossible_because": "..."}` and say why. If your tool writes its report only when it has an answer, declare that file `optional` and answer `error` yourself when it is missing. A file that is not `optional` and does not come back leaves the rule `NOT RUN`.
- `conformance` is for a provider that offers `conformance.check`, and no other fixture may have it. It names one [conformance check](#rules-for-checks-that-need-tools) that is expected `passed`, and for each of its three lists one file and the bytes that make the check fail.

Say that the specification `limit.txt` gives the number of cells a line may take, and the mapping `cell.txt` says how many cells one character takes. Then `narrow-conforms` compares the code `narrow.txt` with that limit, and its fixture has:

```text
"conformance": {"obligation": "narrow-conforms",
                "specified_by": {"input": "limit.txt", "becomes": "changed/limit.txt"},
                "mapping": {"input": "cell.txt", "becomes": "changed/cell.txt"},
                "targets": {"input": "narrow.txt", "becomes": "changed/too-long.txt"}}
```

The kit makes each change alone, and the check has to be `failed` after each ([decision 0105](../decisions/0105-the-provider-kit-judges-checks-that-tie-code-to-a-specification.md)). Without this, a provider could look at the code alone, hold it against a limit of its own, and still give every verdict that its fixture expects. So choose bytes with which your check really finds a difference: a lower limit, wider characters, a longer line. A mapping that no longer loads ends in `error`, and shows only that you read it.

Judge the file with:

```text
python conformance/provider/run_provider_kit.py --fixture my_fixture/fixture.json
```

| Rule | What it asks of the fixture |
|---|---|
| `readable` | It is a plain file with one JSON object of at most 1 MiB, with no repeated key and no fraction |
| `shape` | It fits its schema. An unknown field is refused, so a misspelt one is not passed over |
| `paths` | Every path passes the [path check](../protocol/path-check.md), and no two project files differ only in a way some disks ignore |
| `files` | Every file it names is there, reached through no link |
| `names` | No obligation is listed twice, and `defect_of` names a listed obligation. That may be a planted defect too, if following `defect_of` from there ends at an obligation that is not one |
| `one-passed` | An obligation that is not a planted defect is expected `passed` |
| `one-failed` | An obligation that is not a planted defect is expected `failed` |
| `one-unanswered` | An obligation or the second change is expected `error`, or the file says why none can be, and not both |
| `shown-to-fail` | Each obligation expected `passed` has a planted defect of its own that is expected caught. One for the whole fixture is not enough |
| `changes` | Each change names a listed file and a listed obligation, gives other bytes than those already there, and expects another verdict than before. `change` leads to `passed` or `failed`. The check that `conformance` names is expected `passed` and is no planted defect |

The exit status is 0 when every rule held and 1 when one was broken. A complete fixture is reported as `fixture complete; no provider was run`: nothing was started, and it says nothing about your provider. The fixture is your own claim. The kit cannot tell whether the verdicts you expect are the right ones for your tool.

### Using it on a project

`tools/use.py`, the command [a first run](first-run.md) shows, runs a project with your provider too.

**Where it goes.** Copy the provider's folder into the project's `providers/` and leave the fixture out. Its program has to be called `provider.py`, because the command starts that name, with Python. A provider in another language can't be used with it yet. Every file in the folder counts as the provider's code, the runner included.

**What it reads.** In the project's `dodona.toml`, `provider` is the name your manifest gives, and `match` names the files ([configuration](configuration.md)). They may be files that another binding checks already. Leave out of `match` what you don't want checked. A file that your provider rejects is a doubt, and with a doubt no project is `passed`.

**What it passes over.** dodona knows only the checks you name, so it can't tell that a test file is missing from them. One provider took files called `*Tests.swift`. A test class in a file with another name was left out, and the report said nothing. So look into each file that may hold a test, not only at its name, and put one that you can't run into `rejected` with a reason. Then let your test tool run everything once and compare its number of tests with yours.

**Where its tools are.** The command takes each tool from the PATH, or from where you say it is, and asks it for its version with `--version`. It refuses a version outside the [`constraint`](configuration.md#version-constraints) in your manifest or in the project's `[[tool]]`. It asks again before each status and each run, so a tool that was updated in place has its new version at once. A tool that can't answer needs its version from you: a runner, a `.jar`, or a program without `--version`, as Go's is. So does one that says more than numbers and dots, such as `24.0.0-rc.1`. That version stays until you write the site file again. The paths your provider names start where you point: if it starts `bin/python3`, name the folder that holds `bin`. A compiled runner is named by its binary. Build that outside `providers/`, for example into `out/`, and again after every change to its source. Nothing compares the two, so without a new build the old one runs. A tool that [stands in the project](#what-the-manifest-fields-do-today) is taken from there and has no version. If it isn't there or can't be measured whole, the site file leaves it out, and the command says why.

```console
$ python3 ../dodona/tools/use.py site --tool python=/opt/python --tool ruler=/opt/ruler --tool ruler-runner=providers/ruler/runner --tool-version ruler-runner=1.0
```

A tool counts only if it can be measured whole. Homebrew's Python and a virtual environment load the rest of themselves from other folders. A build that stands alone does not, such as the folder that `uv python install` makes.

**A test tool that the project installs,** such as Vitest, stands in `node_modules`, and a run starts in a folder of its own that has none. The shipped [Node test provider](../providers/node-test/provider.py) shows a way:

1. Its manifest names two tools, `node` and one with `"in_project": "node_modules"`.
2. A run can name a file of a tool and not its folder. So one argument is any file in there, as `${tool:node-packages}/PATH`. `file_among` takes the first one that stands at the top of the folder or is the `package.json` of a package there, with a name that an argument may hold.
3. Its runner goes up from that file to the folder, and makes a link to it that is called `node_modules` in the folder where the tests run. There they find each package, and a runner of yours would find `node_modules/vitest/vitest.mjs`. It takes the link away before anything is deleted there.
4. For a planted mistake it makes two copies of the files, one as they are and one with the change, and the same link in both.

It hands its runner to `node --eval` as text, and that text may hold none of the characters that [an argument may not](#rules-for-checks-that-need-tools). A runner that is a tool of its own, like `ruler-runner` above, has no such limit.

**A compiler** rests on more than its own folder, and each check builds with it from nothing. For a Swift package on a Mac:

1. `/usr/bin/swift` only starts the compiler that Xcode has selected. `xcrun --find swift` names that one. Its tool is the folder `usr` that holds `bin/swift`.
2. The system's headers and XCTest stand elsewhere, in the folder that `xcrun --show-sdk-platform-path` names. Make it a second tool, so that a new SDK makes the old results stale. That folder has no program called `macos-platform` to report its version. Give `use.py site` the SDK version with `--tool-version macos-platform=VERSION`. As above, a run names one file of it, `${tool:macos-platform}/Developer/SDKs/MacOSX.sdk/SDKSettings.json`, and the runner goes up from there. Xcode's whole folder `Developer` can't be a tool, because a link in it leads out.
3. The build asks `xcrun` for that folder again. So let the runner compare the two, and answer with an error if they differ.
4. What is left can't be recorded as a tool: `xcrun` itself, the runner's own Python, the system's libraries. Let the runner print their versions, and name each in the `trusted_base` of the final, such as "macOS 27.2, not measured". The report shows that list under its check. A new version still doesn't make an old result stale.
5. Every run starts in a folder of its own that holds nothing but its inputs. So each check builds the whole package, and a planted mistake builds it twice. With one check for each test file, a small package took nine minutes, where `swift test` takes seconds.
6. The files of a test target compile together. So a check for one test file still needs all files of its target as inputs, and a change in any of them makes its result stale. One check for each test target is quicker, and says less about what failed.
7. Give the build a home and caches inside the run's folder. Otherwise a result rests on what an earlier build has left behind.

Go on with [step 3 of the page](first-run.md#3-commit-and-ask).

### Other checks

Use the [canonical encoding](../protocol/canonical-encoding.md) and
[path check](../protocol/path-check.md) vectors for identities and paths.
The [conformance kit](../conformance/README.md) describes the native project
commands and the cases they exercise. See [decision 0095](../decisions/0095-a-check-gives-the-same-answer-when-an-unlisted-file-changes.md)
for the limits of the provider kit's file trials.
