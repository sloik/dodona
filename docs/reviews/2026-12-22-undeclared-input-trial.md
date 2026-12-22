# Undeclared input trial: can an old pass survive a change that fails a fresh run?

Case T04 of [issue #271](https://github.com/sloik/dodona/issues/271), part of
[#267](https://github.com/sloik/dodona/issues/267), for the combined report in
[#270](https://github.com/sloik/dodona/issues/270). Revision
`9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`. Grade **helper**: one agent, started
and briefed by Argo, wrote the fixture, ran it and wrote this report.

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
