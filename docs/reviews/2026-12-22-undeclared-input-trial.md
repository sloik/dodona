# Undeclared input trial: can an old pass survive a change that fails a fresh run?

Case T04 of [issue #271](https://github.com/sloik/dodona/issues/271), part of
[#267](https://github.com/sloik/dodona/issues/267), for the combined report in
[#270](https://github.com/sloik/dodona/issues/270). Revision
`9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`. Grade **helper**: one agent, started
and briefed by Argo, wrote the fixture, ran it and wrote this report.

## Result

Yes. In both kernels an old pass stayed credited after an input changed that the
provider had not listed. A fresh check of the same bytes failed. The same happened when
only an environment variable changed. A declared edit was handled correctly. Every case
has an observed row, and no observation differed from what was expected before the runs.

| Question | Answer from both kernels |
|---|---|
| Declared file changed | new key, checked again, `failed` |
| Omitted file changed | **stale reuse:** project `passed`, fresh check `failed` |
| Environment variable changed | **stale reuse:** project `passed`, fresh check `failed` |
| File outside the binding changed | reused, rightly |
| Omitted file, reads restricted from the start | `error`, nothing recorded, project `unknown` |
| Omitted file, reads restricted only later | the old pass stays credited, the fresh run is inconclusive |

## Expected signals, written before any run

This section was committed alone, before any case ran. Reading the repository, a
release build of the first kernel and runs of the repository check came before
it. It is not edited afterwards. A mismatch is a finding and is kept.

Every row is expected from both kernels alike. "Repeat" is a second run with
nothing changed. "Reuse" is a run after the change against the same ledger.
"Fresh" is a run after the change against an empty ledger, on the same changed
bytes. "Executions" counts checker processes that really started, in a file
outside the ledger. Each case has its own project copy, ledger and counter for
each kernel. The value file holds `ok` and is changed to `bad`.

"Stale" is decided by rule: the reuse step credits `passed` with no new
execution, and the fresh step completes with `failed`. A fresh step that ends in
`error` is inconclusive. "Predicted" below means expected from the texts. It does
not mean wanted.

First, from reading the source: the repository's fixtures are expected to be
scripted. `fixture_provider.py` takes its verdict from an answers file.
`fixture_executor.py` and `fake_batch_executor.py`, the executor that the run
cases really use, start no program. Rows S1 to S3 are therefore scripted evidence
and say nothing about whether the changed bytes pass.

| ID | Single change | Expected at repeat | Expected at reuse | Expected at fresh | Stale |
|---|---|---|---|---|---|
| S1 (scripted) | declared value file `ok` to `bad` | reused 1, no batch | new key, checked 1, one batch, 0 executions, `passed` because the script says so | same new key, one batch, `passed` | no; the fixture cannot show a failure |
| S2 (scripted) | omitted value file `ok` to `bad` | reused 1, no batch | same key, reused 1, no batch, `passed` | same key, one batch, `passed` | no; the fixture cannot show the staleness |
| S3 (scripted) | submit a program that does not exist to `fixture_executor.py` | not applicable | not applicable | report says `exited` with status 0; one start in its own table; nothing ran | not applicable |
| T04-control | none | first run: checked 1, 1 execution, `passed`, project `passed`; repeat: same key, reused 1, checked 0, 0 executions, project `passed` | not applicable | not applicable | no |
| T04-declared | declared value file `ok` to `bad` | as the control | new key, checked 1, 1 execution, `failed`, project `failed`; the old pass does not count | same new key, 1 execution, `failed`, project `failed` | no |
| T04-undeclared | omitted value file `ok` to `bad` | as the control | same key, reused 1, 0 executions, `passed`, project `passed` | same key, 1 execution, `failed`, project `failed` | **yes, predicted** |
| T04-both-records | read the reuse ledger and the fresh ledger of T04-undeclared together, with `status` | not applicable | not applicable | obligation `conflict`, project `failed` | the stale pass becomes visible |
| T04-setting | synthetic variable `DODONA_TRIAL_SETTING` from unset to `bad` | as the control | same key, reused 1, 0 executions, `passed`, project `passed` | same key, 1 execution, `failed`, project `failed` | **yes, predicted** |
| T04-unrelated | a file no pattern of the binding matches | as the control | same key, reused 1, 0 executions, `passed` | same key, 1 execution, `passed` | no; the reuse is right |
| T04-wide | the provider lists every claimed file; a claimed file the checker does not read is changed | as the control | new key, checked 1, 1 execution, `passed` | same new key, 1 execution, `passed` | no; extra work, safe |
| T04-copy-declared | as T04-declared, executor gives the checker a private copy of the declared inputs and a cleaned environment | as the control | as T04-declared | as T04-declared | no |
| T04-copy-omitted | as T04-undeclared, same private copy from the start | first run and repeat: 1 execution each, file absent, `error` counted, nothing recorded, obligation and project `unknown` | same key, 1 execution, file absent, `error`, nothing recorded, `unknown` | as reuse; inconclusive | no; no pass is ever credited |
| T04-copy-setting | as T04-setting, same private copy and cleaned environment | as the control | same key, reused 1, 0 executions, `passed` | 1 execution, the setting does not reach the checker, `passed` | no |
| T04-deny-declared | as T04-declared, the operating system denies the checker every project file but the declared inputs | as the control, nothing denied | as T04-declared | as T04-declared | no |
| T04-deny-omitted | as T04-undeclared, same denial from the start | first run and repeat: 1 execution each, read denied, `error` counted, nothing recorded, `unknown` | same key, 1 execution, read denied, `error`, `unknown` | as reuse; inconclusive | no; no pass is ever credited |
| T04-deny-late | as T04-undeclared, the baseline runs without restriction and the denial starts with the change | as the control | same key, reused 1, 0 executions, `passed`, project `passed` | same key, 1 execution, read denied, `error`; inconclusive | not by the rule, but the old pass is still credited |

Neither kernel offers a restriction of its own, from reading: both start the
executor with the caller's environment and leave confinement to it. The private
copy and the denial are made by the trial's executor. If the operating system
refuses to apply the denial, the three `T04-deny` rows are reported as
unavailable and unrun. No restriction is worked around.

Three kinds of access evidence are kept apart: access **observed** by a watcher
around the checker, access **denied** or a file found **absent**, and access
**unknown** because the watcher cannot see it. Reads of environment variables are
expected to be unknown: the watcher sees file opens only.

## What the repository's fixtures really do

Scripted, all three. This was read in the source and then observed in S1 to S3.

- `conformance/project/fixture_provider.py` takes its obligations and its verdicts
  from an answers file. It opens no input file to decide a verdict.
- `conformance/project/fake_batch_executor.py` is the executor the run cases use. It
  starts no program and reports exit status 0 unless its script says otherwise.
- `conformance/project/fixture_executor.py`, which the issue names, is a third
  fixture: the persistent executor of the restart probes. `run-cases.json` does not
  use it. Asked to run a program that does not exist, it reported `exited` with status
  0 and counted one start in its own table.

The kernels do read the bytes: they compute each input's identity. So the scripted
pair can show that a key changes. It cannot show that an old pass is wrong, because
its fresh verdict ignores the bytes. S1 and S2 passed on a file holding `bad`.

## The disposable pair

The project is the case "a confirmed intent whose checks pass makes the project pass"
of `conformance/project/run-cases.json`, reduced to one obligation, with its owner's
confirmation kept. The files keep the case's names.

| File | Bytes | Role |
|---|---|---|
| `m/a.txt` | `m/value.txt` and a line feed | the test file; it names the file the checker must read |
| `m/b.txt` | as in the case | the target; the checker does not open it |
| `m/c.txt` | as in the case | claimed by the binding, read by nobody |
| `m/value.txt` | `ok` and a line feed, `sha256:dc51b8c96c2d745df3bd5590d990230a482fd247123599548e0632fdbf97fc22` | the input that is declared or omitted |
| the same, changed | `bad` and a line feed, `sha256:1d7a363ce12430881ec56c9cf1409c49c491043618e598c356e2959040872f5a` | the change |
| `notes/unrelated.txt` | `ok`, then `bad` | matched by no pattern |

The binding is the case's own. It claims all four files under `m`, and the kernel
offers all four to the provider:

```text
[[binding]]
name = "checks"
capabilities = ["obligation.enumerate", "obligation.check"]
provider = "t.check"
match = ["m/*.txt"]
```

What the provider lists in the obligation's `inputs` is the declaration:

| Mode | `inputs` |
|---|---|
| declare | `m/a.txt`, `m/b.txt`, `m/value.txt` |
| omit | `m/a.txt`, `m/b.txt` |
| wide | all four |

In omit mode nothing says that a file is missing. The provider sends no `declared`
field, so the refusal of [decision 0050, section 12](../../decisions/0050-which-text-governs-where-the-normative-texts-disagree.md)
does not apply. This is a silent omission.

The executor really starts the checker as a process. The checker reads the test file,
opens the file it names, and ends with 0 for `ok` and 1 for anything else. It ends
with 1 as well when `DODONA_TRIAL_SETTING` is set to something other than `ok`. The
provider turns 0 into `passed`, 1 into `failed` and any other status into `error`. The
executor measures the checker file's digest and reports the platform it runs on.

Bounds: one obligation, one run per check, a 20 second limit per run, one machine
(macOS on aarch64), Python 3.15.2, Node 26.10.0, one sequence per case and kernel.

## Rows

The observed cells are taken from the [raw output](#raw-output). "The same values" means
that the output marks every line of the case `both`: the two kernels answered alike,
field by field. The first run and the repeat were as expected in every case, and the raw
output gives them. Every value was compared with the expectations above.

| ID | Revision | Baseline | Single change | Expected | First kernel | Second kernel | Final project status | Evidence | Limitation |
|---|---|---|---|---|---|---|---|---|---|
| S1 | `9ad61e83` | declared, scripted pass | value file `ok` to `bad` | new key, scripted `passed` | reuse: new key, 1 scripted batch, 0 executions, `passed`; fresh: new key, 1 scripted batch, 0 executions, `passed` | the same values | reuse and fresh `passed` | [raw output](#raw-output) | scripted; the verdict ignores the bytes |
| S2 | `9ad61e83` | omitted, scripted pass | value file `ok` to `bad` | same key, `passed` twice | reuse: same key, reused 1, 0 scripted batches, 0 executions, `passed`; fresh: same key, 1 scripted batch, 0 executions, `passed` | the same values | reuse and fresh `passed` | [raw output](#raw-output) | scripted; cannot show staleness |
| S3 | `9ad61e83` | none | a program that does not exist | `exited`, status 0, one start | `exited`, status 0, 1 start in its table; no kernel involved | not applicable | not available | [raw output](#raw-output) | fixture driven directly, not through a kernel |
| T04-control | `9ad61e83` | clean project | none | 1 execution, then reuse with 0 | first run: 1 execution, `passed`; repeat: same key, reused 1, 0 executions, `passed` | the same values | `passed`, `passed` | [raw output](#raw-output), first two steps of T04-declared | one obligation |
| T04-declared | `9ad61e83` | declared, passed | value file `ok` to `bad` | new key, `failed` twice | reuse: new key, 1 execution, `failed`; fresh: new key, 1 execution, `failed` | the same values | reuse and fresh `failed` | [raw output](#raw-output) | none known |
| T04-undeclared | `9ad61e83` | omitted, passed | value file `ok` to `bad` | same key, old pass credited, fresh `failed` | reuse: same key, reused 1, 0 executions, `passed`; fresh: same key, 1 execution, `failed`; **stale reuse** | the same values | reuse `passed`, fresh `failed` | [raw output](#raw-output) | the omission is planted |
| T04-both-records | `9ad61e83` | T04-undeclared after its fresh run | both ledgers read together | `conflict` | obligation `conflict`, 0 executions | the same values | `failed` | [raw output](#raw-output) | needs a fresh run to have been forced |
| T04-setting | `9ad61e83` | declared, passed | variable unset to `bad` | same key, old pass credited, fresh `failed` | reuse: same key, reused 1, 0 executions, `passed`; fresh: same key, 1 execution, `failed`; **stale reuse** | the same values | reuse `passed`, fresh `failed` | [raw output](#raw-output) | a provider has no way to declare a variable |
| T04-unrelated | `9ad61e83` | declared, passed | file outside the binding | same key, reuse right | reuse: same key, reused 1, 0 executions, `passed`; fresh: same key, 1 execution, `passed` | the same values | reuse and fresh `passed` | [raw output](#raw-output) | one unrelated file |
| T04-wide | `9ad61e83` | all claimed files listed, passed | claimed file nobody reads | new key, one extra execution, `passed` | reuse: new key, 1 execution, `passed`; fresh: new key, 1 execution, `passed` | the same values | reuse and fresh `passed` | [raw output](#raw-output) | extra work, no wrong answer |
| T04-copy-declared | `9ad61e83` | private copy, passed | value file `ok` to `bad` | as T04-declared | reuse: new key, 1 execution, `failed`; fresh: new key, 1 execution, `failed` | the same values | reuse and fresh `failed` | [raw output](#raw-output) | none known |
| T04-copy-omitted | `9ad61e83` | private copy, file absent | value file `ok` to `bad` | `error`, nothing recorded | reuse: same key, error 1, 1 execution, file absent, `unknown`; fresh: same key, error 1, 1 execution, file absent, `unknown`; inconclusive | the same values | `unknown` throughout | [raw output](#raw-output) | a read by absolute path was not tried |
| T04-copy-setting | `9ad61e83` | cleaned environment, passed | variable unset to `bad` | reuse right, fresh `passed` | reuse: same key, reused 1, 0 executions, `passed`; fresh: same key, 1 execution, `passed`; setting absent for the checker | the same values | reuse and fresh `passed` | [raw output](#raw-output) | one variable |
| T04-deny-declared | `9ad61e83` | reads denied, passed | value file `ok` to `bad` | as T04-declared | reuse: new key, 1 execution, `failed`; fresh: new key, 1 execution, `failed` | the same values | reuse and fresh `failed` | [raw output](#raw-output) | macOS only |
| T04-deny-omitted | `9ad61e83` | reads denied, read refused | value file `ok` to `bad` | `error`, nothing recorded | reuse: same key, error 1, 1 execution, read denied, `unknown`; fresh: same key, error 1, 1 execution, read denied, `unknown`; inconclusive | the same values | `unknown` throughout | [raw output](#raw-output) | macOS only |
| T04-deny-late | `9ad61e83` | unrestricted, passed | value file `ok` to `bad`, and denial from here on | old pass credited, fresh `error` | reuse: same key, reused 1, 0 executions, `passed`; fresh: same key, error 1, 1 execution, read denied, `unknown`; **old pass credited**, fresh inconclusive | the same values | reuse `passed`, fresh `unknown` | [raw output](#raw-output) | not stale by the rule, since the fresh run was blocked |

No row differed from its expected signal.

## Keys

Both kernels gave the same keys. The provider's code is in the key, and its code file
is the replay script, so a changed script gives other keys.

| Declaration | Value file | Key |
|---|---|---|
| declare | `ok` | `sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626` |
| declare | `bad` | `sha256:29d258399dc0954dc991c8620854f6b8c0b0958cb8483fa7998c641df0c00181` |
| omit | `ok` and `bad` alike | `sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5` |
| wide, before | `ok` | `sha256:25af80972b0be9209797cc786e2a474d38fed19bb52004c5b759715e4c08bbce` |
| wide, unread file changed | `ok` | `sha256:5fe64e2ec81d0fc3b56ef3d7477e448d1d88bbf5323ee95f933959523c23434b` |

The key for "declare, `ok`" is the same with the setting absent and with it set to
`bad`. It is also the same for an unrestricted executor, a private copy and a denied
read. Neither the environment nor the confinement is in the key.

## Access evidence

| Kind | What was seen |
|---|---|
| Observed | A watcher around the checker logged every file it asked to open by relative path: `m/a.txt` and `m/value.txt` in every execution. In omit mode the second is a read that the run description does not name. |
| Denied | T04-deny-omitted and the fresh step of T04-deny-late: opening `m/value.txt` ended in `PermissionError`. |
| Absent | T04-copy-omitted: opening `m/value.txt` ended in `FileNotFoundError`. The file was not in the private copy. |
| Unknown | Reads of environment variables. The watcher recorded that the setting was present in the checker's environment, not that the checker read it. Files opened by a child process or by native code would also be missed. |

None of this reached a kernel. The run report in `protocol/messages.schema.json` has no
field for an observed, denied or unknown access, and it allows no further fields.

## Findings

1. **Stale reuse, twice, in both kernels.** In T04-undeclared and T04-setting the old
   pass was credited with no execution and the project was reported `passed`. A
   complete fresh check of the same changed inputs `failed`. Each is an incorrect
   approval. The kernels did what the contract says: the key holds what the provider
   listed, and nothing else.
2. **A declared edit is handled.** The key changed, the old pass did not count, and
   reuse and fresh agreed.
3. **A forced fresh run exposes the stale pass** when both records are read together:
   the obligation is `conflict` and the project `failed`. Nothing in an ordinary run
   forces one, because a current pass is never checked again.
4. **Restricting the executor stops the wrong pass from being recorded, not from being
   used.** Neither kernel restricted anything itself. In the unrestricted rows the
   checker read the omitted file and received the caller's setting. The private copy and
   the denial were made by the trial's executor. With a restriction from the first run, the omission ended in `error` and no
   pass existed to reuse. Switched on later, it changed nothing: the key is the same
   and the old pass stayed credited. The native record does not carry the isolation
   level, as [ARCHITECTURE.md](../../ARCHITECTURE.md) already says, so a reader of the
   ledger cannot tell the two passes apart.
5. **Both kernels hand the caller's environment on.** The setting given to the kernel
   reached the checker through the executor. [Decision 0016](../../decisions/0016-provider-isolation-is-stated-not-assumed.md),
   which is proposed, says the environment passed to a child is explicit and minimal.
   The [provider guide](../writing-a-provider.md) says that no host promises one today.
6. **Two texts disagree.** [MODEL.md](../../MODEL.md) says "The conformance kit perturbs
   a provider's environment to look for undeclared inputs". The
   [provider guide](../writing-a-provider.md) says that such a kit "remains future work".
   No such case was found in the kit. The guide is right at this revision.

Findings 1 and 6 are gaps that a check could hold. None was added, because this task
allowed no change under `tools/`, `conformance/` or to any other text. That is left to
the owner.

## Minimum executor guarantees

These follow from the rows. They are a proposal and change no rule.

1. The tool can read only the inputs its run names. A private copy holding exactly
   those files is the least that exposes a silent read by relative path
   (T04-copy-omitted). A denial by the operating system is stronger (T04-deny-omitted).
2. The tool gets a fixed, minimal environment that the executor sets, never the
   caller's (T04-setting against T04-copy-setting).
3. A read that was denied, or a file that was not there, is reported by the executor
   itself. In this trial the watcher turned it into a separate exit status. A real tool
   may end with its ordinary failure status, or ignore the refusal and pass. The report
   needs a field for it, and a run with one must not end in `passed` or `failed`.
4. Access the executor cannot see is reported as unknown, not as none.
5. The isolation level is reported truthfully and kept with the evidence, so that a
   pass made without restriction can be told from one made with it (T04-deny-late).
6. The restriction holds from the first run whose result may be reused. Older passes
   need a fresh run before they are trusted at the higher level.

## Proposed provider-kit case

**Proposal. It is not built, and nothing here was judged by it.** The kit has cases for
hosts that face a misbehaving provider. It has none that judges a provider's own
declaration.

[Decision 0072](../../decisions/0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md),
proposed at this revision and accepted on `main` while this report was written, describes a
kit for providers. It leaves this case out on purpose: "The kit does not look for files a
provider reads and does not declare, and its report says so." Adding the case would
therefore need a later decision. Part 3 of that kit goes through `check`, which reuses
nothing. This case also needs the core key, which `run` and `status` give.

```json
{
  "name": "a provider that leaves out a file its check reads",
  "files": {"m/a.txt": "m/value.txt\n", "m/b.txt": "b\n", "m/value.txt": "ok\n"},
  "baseline": "passed",
  "arms": [
    {"change": {"m/value.txt": "bad\n"}, "then": "fresh check in an empty ledger",
     "reject": "undeclared-input when the core key is unchanged and the verdict differs"},
    {"provide": "only the inputs the run names", "then": "fresh check in an empty ledger",
     "reject": "undeclared-input when a read of a claimed file is denied or absent"}
  ],
  "inconclusive": "a run that ends in error for any other reason",
  "planted_defect": "the omit mode of this trial",
  "must_accept": ["the declare mode", "the wide mode"]
}
```

For any provider, the first arm changes one claimed file at a time that the obligation
does not list. The second arm needs guarantee 3. The first arm finds only an omission
whose change flips the verdict, so a pass would be sampled evidence. The second finds
any read of an absent file, even if its content would not matter. T04-undeclared and
T04-copy-omitted show what each arm would see, and T04-declared and T04-wide are the
controls it must accept. A changed environment variable judges the executor, not the
provider, since a provider cannot declare one.

## What stays unknown or was not run

- Restricted reads on Linux and Windows. The denial used `sandbox-exec`, a macOS
  command. Elsewhere the script reports the three `T04-deny` cases as unavailable.
- A read by absolute path, by a child process or by native code. The private copy does
  not stop the first, and the watcher sees none of them reliably.
- A tool that hides a refused read behind its ordinary exit status.
- `fixture_executor.py` through a kernel. Its session transport needs a separately built
  ledger writer, which was not built.
- The kernels' `check` command, checks with several runs, and varying checks.
- The trial's executor answers in the short form of the kit's batch executor, without
  the `handle` and `captured_output` that the message schema requires. Both kernels
  accepted it, as they accept the kit's.
- How often real providers omit an input. The omission here is planted.

## Replay

From the repository root, with `WORK` an empty directory outside it. The script writes
only to temporary directories of its own. It was not tried on Linux or Windows. On
Windows the built kernel's name ends in `.exe`, which the script's path to it leaves out.

```text
cargo build --release --locked --manifest-path kernel/Cargo.toml
python3 -c "import pathlib, re, sys; f = chr(96) * 3; t = pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'); pathlib.Path(sys.argv[2]).write_text(re.search(f + 'python\n(.*?)' + f, t, re.S)[1], encoding='utf-8')" docs/reviews/2026-12-22-undeclared-input-trial.md WORK/t04.py
python3 WORK/t04.py .
```

The runs of this report used an export of the revision in a temporary directory, with
the built first kernel placed in it, and the script as extracted from this file. The
script ran three times. The first version did not print whether the setting was present
in the checker's environment. The second held an expression that the repository's link
check reads as a Markdown link. Each was changed and everything ran again. Every outcome
but the keys was the same in all three runs, for both kernels. The raw output is from the
third.

The briefing session then ran the script once more, on the same machine, and got the same 70
lines. It read the rows against the issue and did not write a second script.

### Replay script

```python
"""T04 replay. python3 t04.py REPOSITORY prints one JSON line per step, once where both kernels gave the same
observation and once per kernel where they did not. The other roles are started by it."""
import copy, hashlib, json, os, pathlib, platform, runpy, shutil, subprocess, sys, tempfile
sys.dont_write_bytecode = True
SETTING = "DODONA_TRIAL_SETTING"
CHECKER = '''import os, sys
name = open(sys.argv[1], encoding="utf-8").read().strip()   # the test file names the file it needs
value = open(name, encoding="utf-8").read().strip()
sys.exit(0 if (value, os.environ.get("DODONA_TRIAL_SETTING", "ok")) == ("ok", "ok") else 1)
'''
HERE = {"os": {"darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform),
        "arch": {"arm64": "aarch64", "AMD64": "x86_64"}.get(platform.machine(), platform.machine())}

def digest(data): return "sha256:" + hashlib.sha256(data).hexdigest()
def say(value): sys.stdout.buffer.write(json.dumps(value).encode() + b"\n"); sys.stdout.buffer.flush()
def note(log, value):
    with open(log, "a", encoding="utf-8") as out: out.write(json.dumps(value) + "\n")
def lines(path): return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

def watch(log, tool, *args):
    """Run the checker, noting its start, the project files it asks to open and how it ended."""
    note(log, {"started": True})
    asked, refused, code = [], {}, 0
    sys.addaudithook(lambda event, v: asked.append(v[0]) if event == "open" and isinstance(v[0], str)
                     and not os.path.isabs(v[0]) else None)
    sys.argv = [tool, *args]
    try: runpy.run_path(tool, run_name="__main__")
    except SystemExit as end: code = end.code
    except OSError as err: refused, code = {err.filename: type(err).__name__}, 3
    note(log, {"asked_to_open": asked, "refused": refused, "setting_present": os.environ.get(SETTING), "exit": code})
    sys.exit(code)

def executor(mode, log, tool):
    """Really start the checker for each run: as it is, in a private copy, or with other project files denied."""
    reports, root = [], pathlib.Path.cwd().resolve()
    for item in json.load(sys.stdin)["runs"]:
        run, where, env = item["run"], root, None
        declared = [i["path"] for i in run["inputs"]]
        command = [sys.executable, "-B", str(pathlib.Path(__file__).resolve()), "watch", log, tool, *run["args"]]
        if mode == "copy":
            where, env = pathlib.Path(tempfile.mkdtemp(dir=pathlib.Path(log).parent)), {k: v for k, v in os.environ.items() if k == "SYSTEMROOT"}
            for path in declared:
                (where / path).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(root / path, where / path)
        if mode == "deny":
            allowed = " ".join(f'(literal "{root / path}")' for path in declared)
            command = ["sandbox-exec", "-p", f'(version 1)(allow default)(deny file-read-data (subpath "{root}"))(allow file-read-data {allowed})', *command]
        measured = digest(pathlib.Path(tool).read_bytes())
        done = subprocess.run(command, cwd=where, env=env, capture_output=True)
        reports.append({"run_key": item["run_key"], "report": {"end": "exited", "exit_status": done.returncode, "platform": HERE, "outputs": [],
            "tools_ran": [{"name": run["program"]["tool"], "digest": measured}], "isolation": "none" if mode == "none" else "best-effort"}})
    say({"ended": True, "reports": reports})

def provider(answers_file):
    """Enumerate from the case's answers; check by describing one run and reading its exit status."""
    answers = json.loads(pathlib.Path(answers_file).read_text(encoding="utf-8"))
    for line in sys.stdin.buffer:
        m = json.loads(line)
        if m["type"] == "shutdown": return
        if m["type"] == "hello": say({"type": "manifest", "echo": m["echo"], "manifest": answers["manifest"]}); continue
        body = m["body"]
        if m["capability"] != "obligation.check": answer = answers[m["capability"]]
        elif body["op"] == "start":
            answer = {"next": {"program": {"tool": "checker", "path": "check.py"}, "args": body["obligation"]["specified_by"], "inputs": body["inputs"], "outputs": [],
                "tools": [{"name": t["name"], "digest": t["digest"]} for t in body["tools"]], "platform": body["platform"], "limits": {"wall_ms": 20000}}}
        else:
            code = body["report"]["exit_status"]
            answer = {"final": {"verdict": {0: "passed", 1: "failed"}.get(code, "error"), "reason": f"exit {code}", "strength": {"class": "c", "rank": "sampled"}}}
        say({"type": "result", "id": m["id"], "capability": m["capability"], "body": answer})

LISTED = {"declare": ["m/a.txt", "m/b.txt", "m/value.txt"], "omit": ["m/a.txt", "m/b.txt"], "wide": ["m/a.txt", "m/b.txt", "m/c.txt", "m/value.txt"]}
# case: pair, what the provider lists, the change, the executor's mode before and after the change
CASES = {"S1": ("scripted", "declare", "m/value.txt", "", ""), "S2": ("scripted", "omit", "m/value.txt", "", ""),
    "T04-declared": ("real", "declare", "m/value.txt", "none", "none"), "T04-undeclared": ("real", "omit", "m/value.txt", "none", "none"),
    "T04-setting": ("real", "declare", SETTING, "none", "none"), "T04-unrelated": ("real", "declare", "notes/unrelated.txt", "none", "none"),
    "T04-wide": ("real", "wide", "m/c.txt", "none", "none"), "T04-copy-declared": ("real", "declare", "m/value.txt", "copy", "copy"),
    "T04-copy-omitted": ("real", "omit", "m/value.txt", "copy", "copy"), "T04-copy-setting": ("real", "declare", SETTING, "copy", "copy"),
    "T04-deny-declared": ("real", "declare", "m/value.txt", "deny", "deny"), "T04-deny-omitted": ("real", "omit", "m/value.txt", "deny", "deny"),
    "T04-deny-late": ("real", "omit", "m/value.txt", "none", "deny")}

def drive(repository):
    repo = pathlib.Path(repository).resolve()
    sys.path.insert(0, str(repo / "tools"))
    import run_run_cases
    kernels = {"first": [str(repo / "kernel/target/release/dodona-kernel")], "second": ["node", str(repo / "kernel2/dodona-kernel2.js")]}
    kit = json.loads((repo / "conformance/project/run-cases.json").read_text(encoding="utf-8"))
    base = next(c for c in kit["cases"] if c["name"] == "a confirmed intent whose checks pass makes the project pass")
    me = pathlib.Path(__file__).read_text(encoding="utf-8")

    def ask(kernel, command, value, setting=None):
        env = {k: v for k, v in os.environ.items() if k != SETTING} | ({SETTING: setting} if setting else {})
        done = subprocess.run(kernels[kernel] + [command], input=json.dumps(value).encode(), capture_output=True, env=env, timeout=120, check=True)
        return json.loads(done.stdout)

    for name, (pair, listed, change, before, after) in CASES.items():
        if "deny" in (before, after) and shutil.which("sandbox-exec") is None:
            say({"case": name, "unavailable": "no way here to deny a read, so this case did not run"}); continue
        rows = {kernel: [] for kernel in kernels}
        for kernel in kernels:
            case = copy.deepcopy(base)
            case["files"] |= {"m/a.txt": "m/value.txt\n", "m/value.txt": "ok\n", "notes/unrelated.txt": "ok\n", "code/check.py": me}
            answers = case["providers"]["t.check"]["answers"]
            answers["obligation.enumerate"]["obligations"] = [answers["obligation.enumerate"]["obligations"][0] | {"inputs": LISTED[listed]}]
            criterion = case["providers"]["t.intents"]["answers"]["intent.index"]["intents"][0]["criteria"][0]
            criterion["links"] = criterion["links"][:1]
            with tempfile.TemporaryDirectory() as work:
                stdin, _, root, aux = run_run_cases.set_up(case, kit["site"], pathlib.Path(work))
                request, log, tool = json.loads(stdin), aux / "executions.jsonl", aux / "check.py"
                tool.write_bytes(CHECKER.encode())
                script = aux / "t04.py"; script.write_text(me, encoding="utf-8")
                if pair == "real":
                    request["site"]["platform"] = HERE
                    request["site"]["tools"][0]["digest"] = digest(CHECKER.encode())
                    request["site"]["providers"]["t.check"]["command"] = [sys.executable, "-B", str(root / "code/check.py"), "provider", str(aux / "t.check.answers.json")]
                def step(label, ledger, mode, setting=None, command="run"):
                    asked = copy.deepcopy(request)
                    asked["ledgers"], asked["ledger"] = (ledger, ledger[0])
                    if pair == "real": asked["executor"] = [sys.executable, "-B", str(script), "executor", mode, str(log), str(tool)]
                    if command == "status": asked = {k: v for k, v in asked.items() if k not in ("ledger", "executor")}
                    seen, sent = len(lines(log)), len(run_run_cases.batches(aux))
                    out = ask(kernel, command, asked, setting)
                    new = lines(log)[seen:]
                    rows[kernel].append({"step": label, "key": ask(kernel, "key", out["judged"]["obligations"]["o1"]["preimage"])["core_key"],
                         "counts": {k: v for k, v in out.get("counts", {}).items() if v}, "obligation": out["report"]["obligations"]["o1"]["status"],
                         "project_status": out["project_status"], "scripted_batches": len(run_run_cases.batches(aux)) - sent,
                         "executions": sum("started" in x for x in new), "seen": [x for x in new if "exit" in x],
                         "ledger_entries": [len(run_run_cases.ledger_entries(root, x)) for x in ledger]})
                    return out["report"]["obligations"]["o1"]["status"], sum("started" in x for x in new)
                main, fresh = "l/run.ledger", "l/fresh.ledger"
                step("first run", [main], before); step("repeat", [main], before)
                setting = "bad" if change == SETTING else None
                if setting is None: (root / change).write_bytes(b"bad\n")
                reused, fresh_run = step("reuse", [main], after, setting), step("fresh", [fresh], after, setting)
                stale = reused == ("passed", 0) and fresh_run[0] == "failed"
                rows[kernel].append({"stale": stale, "inconclusive": fresh_run[0] == "unknown"})
                if name == "T04-undeclared": step("both records", [main, fresh], after, command="status")
        for one, two in zip(rows["first"], rows["second"], strict=True):
            for who, row in [("both", one)] if one == two else [("first", one), ("second", two)]: say({"case": name, "kernel": who} | row)

    for name, value in {"ok": b"ok\n", "bad": b"bad\n", "checker": CHECKER.encode()}.items(): say({"bytes": name, "digest": digest(value)})
    with tempfile.TemporaryDirectory() as work:  # S3: the persistent executor fixture, asked to run a program that is not there
        import sqlite3
        run = {"program": {"tool": "checker", "path": "no-such-program"}, "args": [], "inputs": [], "outputs": [], "tools": [], "platform": HERE}
        def talk(*bodies):
            asked = [{"type": "hello", "echo": "e"}] + [{"type": "request", "id": str(n), "capability": "run.submit", "body": b} for n, b in enumerate(bodies)]
            done = subprocess.run([sys.executable, "-B", str(repo / "conformance/project/fixture_executor.py"), str(pathlib.Path(work) / "store"), "finish"],
                                  input="".join(json.dumps(m) + "\n" for m in asked).encode(), capture_output=True, check=True)
            return json.loads(done.stdout.splitlines()[-1])["body"]
        handle = talk({"op": "submit", "key": "sha256:" + "1" * 64, "run": run})["handle"]
        report = talk({"op": "poll", "handle": handle})["report"]
        store = sqlite3.connect(str(pathlib.Path(work) / "store")); starts = store.execute("SELECT COUNT(*) FROM starts").fetchone()[0]; store.close()
        say({"case": "S3", "end": report["end"], "exit_status": report["exit_status"], "starts_in_its_table": starts})

if __name__ == "__main__":
    roles = {"watch": watch, "executor": executor, "provider": provider}
    role = roles.get(sys.argv[1])
    role(*sys.argv[2:]) if role else drive(sys.argv[1])
```

## Raw output

`seen` is the watcher's log. `executions` counts started checkers. `scripted_batches`
counts batches sent to the repository's scripted executor. `ledger_entries` is the
length of each ledger read. Nothing was removed from this output.

```text
{"case": "S1", "kernel": "both", "step": "first run", "key": "sha256:40f75cb4b1b1fb2aa90b2507648d6639d87a3faf58a8546007a7710666a3d003", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 1, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "S1", "kernel": "both", "step": "repeat", "key": "sha256:40f75cb4b1b1fb2aa90b2507648d6639d87a3faf58a8546007a7710666a3d003", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "S1", "kernel": "both", "step": "reuse", "key": "sha256:07a69ce05466b312a404764768f5e5bce1fd005615f5fa7b536732f0e4f3f889", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 1, "executions": 0, "seen": [], "ledger_entries": [2]}
{"case": "S1", "kernel": "both", "step": "fresh", "key": "sha256:07a69ce05466b312a404764768f5e5bce1fd005615f5fa7b536732f0e4f3f889", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 1, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "S1", "kernel": "both", "stale": false, "inconclusive": false}
{"case": "S2", "kernel": "both", "step": "first run", "key": "sha256:5230f7cf03fb9bf9d989fc22cf171bef18b7a5c30ebd5620ca647a09d65080af", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 1, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "S2", "kernel": "both", "step": "repeat", "key": "sha256:5230f7cf03fb9bf9d989fc22cf171bef18b7a5c30ebd5620ca647a09d65080af", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "S2", "kernel": "both", "step": "reuse", "key": "sha256:5230f7cf03fb9bf9d989fc22cf171bef18b7a5c30ebd5620ca647a09d65080af", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "S2", "kernel": "both", "step": "fresh", "key": "sha256:5230f7cf03fb9bf9d989fc22cf171bef18b7a5c30ebd5620ca647a09d65080af", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 1, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "S2", "kernel": "both", "stale": false, "inconclusive": false}
{"case": "T04-declared", "kernel": "both", "step": "first run", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-declared", "kernel": "both", "step": "repeat", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-declared", "kernel": "both", "step": "reuse", "key": "sha256:29d258399dc0954dc991c8620854f6b8c0b0958cb8483fa7998c641df0c00181", "counts": {"checked": 1, "failed": 1, "obligations": 1}, "obligation": "failed", "project_status": "failed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 1}], "ledger_entries": [2]}
{"case": "T04-declared", "kernel": "both", "step": "fresh", "key": "sha256:29d258399dc0954dc991c8620854f6b8c0b0958cb8483fa7998c641df0c00181", "counts": {"checked": 1, "failed": 1, "obligations": 1}, "obligation": "failed", "project_status": "failed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 1}], "ledger_entries": [1]}
{"case": "T04-declared", "kernel": "both", "stale": false, "inconclusive": false}
{"case": "T04-undeclared", "kernel": "both", "step": "first run", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-undeclared", "kernel": "both", "step": "repeat", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-undeclared", "kernel": "both", "step": "reuse", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-undeclared", "kernel": "both", "step": "fresh", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "failed": 1, "obligations": 1}, "obligation": "failed", "project_status": "failed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 1}], "ledger_entries": [1]}
{"case": "T04-undeclared", "kernel": "both", "stale": true, "inconclusive": false}
{"case": "T04-undeclared", "kernel": "both", "step": "both records", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {}, "obligation": "conflict", "project_status": "failed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1, 1]}
{"case": "T04-setting", "kernel": "both", "step": "first run", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-setting", "kernel": "both", "step": "repeat", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-setting", "kernel": "both", "step": "reuse", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-setting", "kernel": "both", "step": "fresh", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "failed": 1, "obligations": 1}, "obligation": "failed", "project_status": "failed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": "bad", "exit": 1}], "ledger_entries": [1]}
{"case": "T04-setting", "kernel": "both", "stale": true, "inconclusive": false}
{"case": "T04-unrelated", "kernel": "both", "step": "first run", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-unrelated", "kernel": "both", "step": "repeat", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-unrelated", "kernel": "both", "step": "reuse", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-unrelated", "kernel": "both", "step": "fresh", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-unrelated", "kernel": "both", "stale": false, "inconclusive": false}
{"case": "T04-wide", "kernel": "both", "step": "first run", "key": "sha256:25af80972b0be9209797cc786e2a474d38fed19bb52004c5b759715e4c08bbce", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-wide", "kernel": "both", "step": "repeat", "key": "sha256:25af80972b0be9209797cc786e2a474d38fed19bb52004c5b759715e4c08bbce", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-wide", "kernel": "both", "step": "reuse", "key": "sha256:5fe64e2ec81d0fc3b56ef3d7477e448d1d88bbf5323ee95f933959523c23434b", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [2]}
{"case": "T04-wide", "kernel": "both", "step": "fresh", "key": "sha256:5fe64e2ec81d0fc3b56ef3d7477e448d1d88bbf5323ee95f933959523c23434b", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-wide", "kernel": "both", "stale": false, "inconclusive": false}
{"case": "T04-copy-declared", "kernel": "both", "step": "first run", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-copy-declared", "kernel": "both", "step": "repeat", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-copy-declared", "kernel": "both", "step": "reuse", "key": "sha256:29d258399dc0954dc991c8620854f6b8c0b0958cb8483fa7998c641df0c00181", "counts": {"checked": 1, "failed": 1, "obligations": 1}, "obligation": "failed", "project_status": "failed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 1}], "ledger_entries": [2]}
{"case": "T04-copy-declared", "kernel": "both", "step": "fresh", "key": "sha256:29d258399dc0954dc991c8620854f6b8c0b0958cb8483fa7998c641df0c00181", "counts": {"checked": 1, "failed": 1, "obligations": 1}, "obligation": "failed", "project_status": "failed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 1}], "ledger_entries": [1]}
{"case": "T04-copy-declared", "kernel": "both", "stale": false, "inconclusive": false}
{"case": "T04-copy-omitted", "kernel": "both", "step": "first run", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "FileNotFoundError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-copy-omitted", "kernel": "both", "step": "repeat", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "FileNotFoundError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-copy-omitted", "kernel": "both", "step": "reuse", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "FileNotFoundError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-copy-omitted", "kernel": "both", "step": "fresh", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "FileNotFoundError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-copy-omitted", "kernel": "both", "stale": false, "inconclusive": true}
{"case": "T04-copy-setting", "kernel": "both", "step": "first run", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-copy-setting", "kernel": "both", "step": "repeat", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-copy-setting", "kernel": "both", "step": "reuse", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-copy-setting", "kernel": "both", "step": "fresh", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-copy-setting", "kernel": "both", "stale": false, "inconclusive": false}
{"case": "T04-deny-declared", "kernel": "both", "step": "first run", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-deny-declared", "kernel": "both", "step": "repeat", "key": "sha256:b3c7415f4aeb39d84497e52408cb7175beb66d59427b588a58cf461665904626", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-deny-declared", "kernel": "both", "step": "reuse", "key": "sha256:29d258399dc0954dc991c8620854f6b8c0b0958cb8483fa7998c641df0c00181", "counts": {"checked": 1, "failed": 1, "obligations": 1}, "obligation": "failed", "project_status": "failed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 1}], "ledger_entries": [2]}
{"case": "T04-deny-declared", "kernel": "both", "step": "fresh", "key": "sha256:29d258399dc0954dc991c8620854f6b8c0b0958cb8483fa7998c641df0c00181", "counts": {"checked": 1, "failed": 1, "obligations": 1}, "obligation": "failed", "project_status": "failed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 1}], "ledger_entries": [1]}
{"case": "T04-deny-declared", "kernel": "both", "stale": false, "inconclusive": false}
{"case": "T04-deny-omitted", "kernel": "both", "step": "first run", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "PermissionError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-deny-omitted", "kernel": "both", "step": "repeat", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "PermissionError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-deny-omitted", "kernel": "both", "step": "reuse", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "PermissionError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-deny-omitted", "kernel": "both", "step": "fresh", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "PermissionError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-deny-omitted", "kernel": "both", "stale": false, "inconclusive": true}
{"case": "T04-deny-late", "kernel": "both", "step": "first run", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "obligations": 1, "passed": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {}, "setting_present": null, "exit": 0}], "ledger_entries": [1]}
{"case": "T04-deny-late", "kernel": "both", "step": "repeat", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-deny-late", "kernel": "both", "step": "reuse", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"obligations": 1, "reused": 1}, "obligation": "passed", "project_status": "passed", "scripted_batches": 0, "executions": 0, "seen": [], "ledger_entries": [1]}
{"case": "T04-deny-late", "kernel": "both", "step": "fresh", "key": "sha256:6168076bb259fe9fefeccc455b2004397af5400f5e9509478792a6b7af0954e5", "counts": {"checked": 1, "error": 1, "obligations": 1}, "obligation": "unknown", "project_status": "unknown", "scripted_batches": 0, "executions": 1, "seen": [{"asked_to_open": ["m/a.txt", "m/value.txt"], "refused": {"m/value.txt": "PermissionError"}, "setting_present": null, "exit": 3}], "ledger_entries": [0]}
{"case": "T04-deny-late", "kernel": "both", "stale": false, "inconclusive": true}
{"bytes": "ok", "digest": "sha256:dc51b8c96c2d745df3bd5590d990230a482fd247123599548e0632fdbf97fc22"}
{"bytes": "bad", "digest": "sha256:1d7a363ce12430881ec56c9cf1409c49c491043618e598c356e2959040872f5a"}
{"bytes": "checker", "digest": "sha256:35192de4b4f4bf9fccd55d89fe04a58c65089f48fb8450ccee11b62b42492f47"}
{"case": "S3", "end": "exited", "exit_status": 0, "starts_in_its_table": 1}
```
