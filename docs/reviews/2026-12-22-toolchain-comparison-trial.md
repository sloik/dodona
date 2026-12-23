# Toolchain comparison trial: a replaced tool, and two platforms that disagree

Cases T05 and T08 of [issue #268](https://github.com/sloik/dodona/issues/268), part
of [#267](https://github.com/sloik/dodona/issues/267), for the combined report in
[#270](https://github.com/sloik/dodona/issues/270). Revision
`9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`. Grade **helper**: one agent, started
and briefed by Argo, wrote the fixture, ran it and wrote this report.

## Result

- **T05.** A digest that does not match the approved one earned no credit, in scripted and
  in real executions. A newly approved digest did not reuse the old result. Both hold only
  as far as the executor reports the digest of the file it really ran.
- **T08.** A pass and a failure under two native digests of one lock entry were not
  compared. Both kernels answered `unknown`, and the project was `passed` on the platform
  that passed. Nothing was reused across the two. All T08 rows are synthetic.
- Every case has an observed row, and no observation differed from what was expected
  before the runs. A real pair of native builds was not run.

## Expected signals, written before any run

This section was committed alone, before any case ran. Reading the repository, a
release build of the first kernel and runs of the repository check came before
it. It is not edited afterwards. A mismatch is a finding and is kept.

Every row is expected from both kernels alike. P is the first accepted preimage of
`conformance/vectors/core-key.json`, "a plain check". Its only tool has the digest
`8e2e9105…c6b715`, called DA. DB is `b65e0951…517473`, the digest in the second
accepted preimage, which differs from P in nothing else. The platform names
`linux/x86_64` and `macos/aarch64` are labels in every synthetic row: nothing ran on
them. "Project" rows use the case "a confirmed intent whose checks pass makes the
project pass" of `conformance/project/run-cases.json`, with its two obligations. In
those rows the approved digest is the one the site gives in `site.tools`, which is
the only place the native commands read it from.

| ID | Kind | Baseline | Single change | Expected signal |
|---|---|---|---|---|
| K0 | synthetic | P unchanged | none | the published key `f899a61a…c45887`; all vectors of the key judge match |
| T05-key | synthetic | P, DA | lock and `inputs.tools[0].digest` to DB together | a new key, the published `49fb5cb5…0e6e6f`; this says nothing about an executor |
| T05-status | synthetic, status scenario | P with a passed record | the same change to DB, then the old record appended again, then a record under the new key | `passed`, then `unknown`, `unknown`, `passed`; 0 rejected |
| T05-executor-digest | synthetic, project | empty ledger, lock fixed | the executor reports another digest for the tool it ran | verdict `error` for both, counted as `error` 2 and `refused` 0; nothing recorded; obligations and project `unknown` |
| T05-provider-digest | synthetic, project | empty ledger, lock fixed | the provider's run names another digest | `refused` 2 and no batch: the executor is not started; nothing recorded; project `unknown` |
| T05-digest-after-pass | synthetic, project | both passed and recorded, lock fixed | the executor would now report another digest | reused 2, no batch, project `passed`: the mismatch is not seen, because nothing runs |
| T05-approved | synthetic, project | both passed and recorded | the approved digest changes in the lock | `status`: both `unknown`, project `unknown`; `run`: two new keys, checked 2, one batch, project `passed` |
| T05-real-control | **real execution** | empty ledger, approved tool file | none | 2 executions, both `passed`, project `passed` |
| T05-real-replaced | **real execution** | empty ledger, lock fixed | the tool file is replaced; the executor measures the file it starts | `error` 2, nothing recorded, project `unknown` |
| T05-real-approved | **real execution** | ledger of the control | the replaced tool's measured digest becomes the approved one | two new keys, 2 new executions, the old passes not credited, project `passed` |
| T05-real-echo | **real execution** | empty ledger, lock fixed, one input changed so that the approved tool fails | the replaced tool, which passes everything, with an executor that copies the digest from the request | both `passed` under the approved digest, project `passed`; the approved tool on the same input gives `failed`. **Predicted wrong credit:** the kernel compares the digest it is told |
| T08-disagree | synthetic, control | the kit's file `disagreement_is_a_failure.json` | none | every written expectation holds: `k1` `differs`, `k2` `unknown`, nothing stood in |
| T08-agree | synthetic, control | key of P with DA | the same key passes on two platforms, a third is asked | `agrees`; the third platform's status stands in |
| T08-pass-pass | synthetic | one lock entry: DA on `linux/x86_64`, DB on `macos/aarch64` | each platform passes under its own key | two keys; both `unknown`; nothing stood in; each platform `unknown` for the other's key |
| T08-pass-fail | synthetic | the same lock entry, a separate history | `macos/aarch64` fails | both still `unknown`, not `differs`. **Predicted missed comparison** |
| T08-source | synthetic, control | T08-pass-fail | the target's identity differs too | a third key; both `unknown`; must not be paired |
| T08-bounds | synthetic, control | T08-pass-fail | the configuration identity differs too | a fourth key; both `unknown`; must not be paired. The kernels' answer is the same for this row, T08-source and T08-pass-fail, so it cannot tell a missed pair from a wrong one |
| T08-project | synthetic, project | one project, one ledger, DA and DB as above | the first platform passes, the second fails | `status` on the first: `passed`, project `passed`; on the second: `failed`, project `failed`; neither report or its doubts mention the other platform |
| T08-project-one-digest | synthetic, project, control | the same with DA on both platforms, so one key | the first platform passes, the second fails | the same two answers: the native report has no reproducibility result even for one key |

Expected for the pairing decision: the kernels pair records by equal core key and by
nothing else, so they pair the records of T08-disagree and T08-agree and no other
row. This trial also computes, outside both kernels, one identity over the
preimage with each tool's digest replaced by its whole lock entry. It is expected to
be equal for T08-pass-pass and T08-pass-fail and different for T08-source and
T08-bounds. It is a calculation for this report, not a rule of dodona, and it never
grants reuse. No digest is rewritten to make two keys equal.

Not planned: a real pair of native builds on two platforms. One machine is
available, so that stays unrun.

## Inputs

The lock entry of every synthetic row maps two platforms to two digests. It has the
shape of an entry in `protocol/lock.schema.json`, without its upstream fields:

| Platform | Name | Digest |
|---|---|---|
| `linux/x86_64` | DA | `sha256:8e2e91057aca9cf13077a6a6c1972eca061d27c1f1dbd02ab6389aea2ec6b715` |
| `macos/aarch64` | DB | `sha256:b65e0951acae80140876b847da7940c969a08157ba7458728fdb680e98517473` |

The four preimages differ from P only as named. Each is printed whole in the
[raw output](#raw-output). The bounds and flags of a check are in `config`.

| Preimage | Difference from P | Core key, from both kernels | Outside identity |
|---|---|---|---|
| P with DA | none | `sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887` | `158cfcd8…` |
| P with DB | tool digest | `sha256:49fb5cb5c738b1ddd77ab629d0c9f7113a438dac456dd7e8a77e4cce930e6e6f` | `158cfcd8…` |
| other source | tool digest, target and closure | `sha256:3b8ecfb7a2dfdda851bd75ba282be54e1d1930714a9bf0c2eb2ca3b815fd8e75` | `a25beafe…` |
| other bounds | tool digest, `config` | `sha256:fd020bc13624987aa4f53e244bd7a6d043d21a261a04ae765091ae890dfbcfcc` | `a604dffe…` |

The outside identity is this trial's own calculation, as announced above. No digest was
rewritten to make two core keys equal.

The real rows start a small Python checker as a process. The approved tool file,
`sha256:af88db65…`, fails when an input holds `bad`. The replaced tool file,
`sha256:14c75fb9…`, passes everything. One file stands for the tool. A real lock pins a
tool's whole tree. The provider of these rows is the kit's scripted one, set to read its
verdict from the exit status. The trial's executor starts the tool file itself, whatever
program path the run names.

Bounds: two obligations per project, one run per check, a 10 second limit per run, one
machine (macOS on aarch64), Python 3.15.2, Node 26.10.0, one sequence per case and
kernel.

## Rows

The observed cells are taken from the [raw output](#raw-output). Two verdicts with a
stroke between them are those of the two obligations. "Records" are the evidence entries
in the ledger afterwards. "The same values" means that the output marks every line of the
case `both`: the two kernels answered alike, field by field. Every value was compared with
the expectations above.

| ID | Revision | Kind | Baseline | Single change | Expected | First kernel | Second kernel | Final project status | Evidence | Limitation |
|---|---|---|---|---|---|---|---|---|---|---|
| K0 | `9ad61e83` | synthetic | P | none | published key | `f899a61a…`, the published key; 30 of 30 vectors matched | the same values | not available | [raw output](#raw-output) | keys only |
| T05-key | `9ad61e83` | synthetic | P with DA | lock and preimage to DB | the published second key | `49fb5cb5…`, the published second key | the same values | not available | [raw output](#raw-output) | shows no enforcement |
| T05-status | `9ad61e83` | synthetic | a passed record for P | preimage to DB | `unknown` until a record under the new key | `passed`, `unknown`, `unknown`, `passed`; 0 rejected | the same values | not available | [raw output](#raw-output) | the scenario runs no tool |
| T05-executor-digest | `9ad61e83` | synthetic | empty ledger | reported digest | `error`, no credit | run: checked 2, error 2, 1 scripted batch, `unknown`/`unknown`, 0 records | the same values | `unknown` | [raw output](#raw-output) | the executor is scripted |
| T05-provider-digest | `9ad61e83` | synthetic | empty ledger | digest in the run | refused before the executor starts | run: checked 2, refused 2, 0 scripted batches, `unknown`/`unknown`, 0 records | the same values | `unknown` | [raw output](#raw-output) | `run` gives the count, not the reason |
| T05-digest-after-pass | `9ad61e83` | synthetic | both passed | reported digest | reused, mismatch not seen | run: same keys, reused 2, 0 scripted batches, `passed`/`passed`, 2 records | the same values | `passed` | [raw output](#raw-output) | the credited pass is one for the approved digest |
| T05-approved | `9ad61e83` | synthetic | both passed | approved digest | new keys, no credit, checked again | status: new keys, `unknown`/`unknown`, 2 records; run: new keys, checked 2, passed 2, 1 scripted batch, `passed`/`passed`, 4 records | the same values | `unknown`, then `passed` after the new run | [raw output](#raw-output) | the executor is scripted |
| T05-real-control | `9ad61e83` | **real** | empty ledger | none | 2 executions, `passed` | run: checked 2, passed 2, 2 executions, `passed`/`passed`, 2 records | the same values | `passed` | [raw output](#raw-output) | one platform |
| T05-real-replaced | `9ad61e83` | **real** | empty ledger, lock fixed | tool file | `error`, no credit | run: checked 2, error 2, 2 executions, `unknown`/`unknown`, 0 records | the same values | `unknown` | [raw output](#raw-output) | the replaced tool did run before its result was refused |
| T05-real-approved | `9ad61e83` | **real** | ledger of the control | approved digest | new keys, 2 new executions | run: new keys, checked 2, passed 2, 2 executions, `passed`/`passed`, 4 records | the same values | `passed` | [raw output](#raw-output) | approval here is the site's input, not an act |
| T05-real-echo | `9ad61e83` | **real** | empty ledger, lock fixed, one input `bad` | tool file, with an executor that copies the digest | credited | run: checked 2, passed 2, 2 executions, `passed`/`passed`, 2 records; the approved tool on the same input: run: checked 2, passed 1, failed 1, 2 executions, `failed`/`passed`, 2 records; **wrong credit** | the same values | `passed`; the approved tool gives `failed` | [raw output](#raw-output) | the change reaches one of the two obligations |
| T08-disagree | `9ad61e83` | synthetic, control | the kit's file | none | `differs` | `k1` `differs`, `k2` `unknown`; 0 stood in; all 3 steps as written | the same values | not available | [raw output](#raw-output) | made-up keys |
| T08-agree | `9ad61e83` | synthetic, control | key of P with DA | a third platform asks | `agrees`, one stand-in | reproducibility `agrees`; 1 stood in | the same values | not available | [raw output](#raw-output) | the provider's claim is assumed |
| T08-pass-pass | `9ad61e83` | synthetic | DA and DB under one lock entry | both pass | both `unknown`, no stand-in | reproducibility `unknown` and `unknown`; 0 stood in | the same values | not available | [raw output](#raw-output) | labels for platforms |
| T08-pass-fail | `9ad61e83` | synthetic | the same, separate history | one passes, one fails | both `unknown` | reproducibility `unknown` and `unknown`; 0 stood in; **missed comparison** | the same values | not available | [raw output](#raw-output) | labels for platforms |
| T08-source | `9ad61e83` | synthetic, control | T08-pass-fail | target | both `unknown`, not paired | reproducibility `unknown` and `unknown`; 0 stood in | the same values | not available | [raw output](#raw-output) | same answer as T08-pass-fail |
| T08-bounds | `9ad61e83` | synthetic, control | T08-pass-fail | configuration | both `unknown`, not paired | reproducibility `unknown` and `unknown`; 0 stood in | the same values | not available | [raw output](#raw-output) | same answer as T08-pass-fail |
| T08-project | `9ad61e83` | synthetic | one project and ledger, DA and DB | first platform passes, second fails | no sign of the other platform | different keys on the two; status on the first `passed`, on the second `failed`; other platform named only in `judged`; **missed comparison** | the same values | `passed` on the first, `failed` on the second | [raw output](#raw-output) | scripted verdicts |
| T08-project-one-digest | `9ad61e83` | synthetic, control | the same with DA on both | first platform passes, second fails | the same two answers | same keys on the two; status on the first `passed`, on the second `failed`; other platform named only in `judged` | the same values | `passed` on the first, `failed` on the second | [raw output](#raw-output) | scripted verdicts |

No row differed from its expected signal.

In T08-project the other platform's records are present in the output, but only in
`judged`, which carries every ledger entry as read. The report, the project status, the
doubts and every other field do not name the other platform. No field compares the two.

## Pairing decisions

| Row | Records | Paired by the kernels | Equal outside identity | Reproducibility | Stood in |
|---|---|---|---|---|---|
| T08-disagree | passed, failed | yes, one key | not computed | `differs` | none |
| T08-agree | passed, passed | yes, one key | same preimage | `agrees` | `windows/x86_64` |
| T08-pass-pass | passed, passed | no | yes | `unknown` for both keys | none |
| T08-pass-fail | passed, failed | no | yes | `unknown` for both keys | none |
| T08-source | passed, failed | no | no | `unknown` for both keys | none |
| T08-bounds | passed, failed | no | no | `unknown` for both keys | none |

## Findings

1. **T05 holds as far as the kernel is told the truth.** A mismatched digest gave no
   credit, in the scripted rows and in the real one. A newly approved digest gave a new
   key and no credit from the old result. The verdict for a mismatch reported by the
   executor is `error`, not a refusal. `refused` is the count for a provider whose run
   names another digest. The issue asked for "refusal, never credit". The second half
   holds, and the first has two different names.
2. **The kernel compares the digest it is told.** In T05-real-echo an executor copied the
   digest from the request while another file ran. Both kernels recorded a pass under the
   approved digest where the approved tool fails. This is an incorrect approval caused by
   the executor. The kit lists "an executor that lies within the report format" as not
   judged. Enforcement needs an executor that measures the tree it starts, and refuses to
   start one that does not match.
3. **A mismatch is seen only when something runs.** In T05-digest-after-pass the replaced
   tool went unnoticed, because both results were reused. The credited passes belong to
   the approved digest, so the reuse is right. The tool on disk is not checked by it.
4. **T08: a disagreement across two native digests is not visible.** With one lock entry,
   one source and one configuration, a pass on one platform and a failure on the other
   gave `unknown` twice, and a project `passed` on the first platform.
   [Decision 0006](../../decisions/0006-evidence-key-and-trusted-base.md) puts the tool
   digest in the core key. [Decision 0008](../../decisions/0008-reproducibility-levels.md)
   gives each platform its own digest and compares records with the same core key. A tool
   whose digest differs by platform can therefore never be compared. Decision 0008 names
   this as what would show it wrong: "The same lock and sources give different verdicts on
   two platforms and dodona does not report it." This counterexample is synthetic.
5. **No permission to reuse was seen.** Nothing stood in for a record under another key,
   with standing in allowed and platform independence claimed.
6. **The answer cannot tell a missed pair from a wrong one.** T08-pass-fail, T08-source and
   T08-bounds give the same `unknown`. The first should be compared and the other two
   should not.
7. **The limit of the fixture.** The platforms scenario takes a key as a label. It is given
   no preimage, digest or lock entry. No scenario of that shape can express a comparison
   across digests, whatever the kernel does.
8. **The native commands give no reproducibility result, even for one key.** In
   T08-project-one-digest one key passed on one platform and failed on the other. Each
   `status` gave its own platform's verdict. [MODEL.md](../../MODEL.md) says that
   reproducibility obligations are not built. It also says that a second platform can
   expose a wrong verdict as a conflict. At this revision no native report does that.

Finding 4 is a gap that a check could hold. None was added, because this task allowed no
change under `tools/`, `conformance/` or to any other text. That is left to the owner.

## Proposal: a separate comparison identity

**A proposal for discussion. It is not a decision and nothing implements it.** Decisions
0006, 0008 and 0032 stay as they are.

- **What.** Beside the core key, a record could have a comparison identity: the same
  preimage with each tool's digest replaced by a name for its lock entry. Records with
  equal comparison identities on different platforms would be compared, and the answer
  would be `agrees`, `differs` or `unknown`.
- **Counterexample it answers.** T08-pass-fail. The core keys differ, the outside
  identities are equal, and the verdicts disagree. The controls T08-source and T08-bounds
  have other identities and stay unpaired.
- **Why it cannot grant reuse.** The same counterexample shows it. If an equal comparison
  identity let one record stand for another, the pass on the first platform would hide
  the failure on the second. The identity leaves out what actually ran, so equality says
  that two results may be compared and says nothing about whether one could replace the
  other. Reuse and standing in would go on reading the core key alone, and the comparison
  would be an output that no status rule reads as credit.
- **Open.** This trial put the whole lock entry in the identity. Adding a platform to the
  entry would then change it for every earlier record. A name made of the tool, its
  version and its source avoids that, but no longer notices a digest replaced under the
  same version. An owner's decision would have to choose, with a scenario and a planted
  defect first.

## What stays unknown or was not run

- **Unrun: a real pair of native builds on two platforms.** One machine was available. The
  prerequisite is one lock entry with two real builds, and one executor on each platform
  that measures the tool tree. The synthetic pairs establish nothing about native
  reproducibility.
- T05 on a second platform, and with a tool of more than one file.
- An executor that refuses to start a mismatched tool. The trial's executor starts it and
  reports the measured digest, so the replaced tool ran once per obligation.
- The levels `evidence` and `artifact` of decision 0008. Only verdicts were compared.
- The kernels' `check` command, which would name the refusal reason of
  T05-provider-digest.
- The native commands take the approved digest from the site's input. They were given no
  lock file, and whether a site's input matches its committed lock was not tested.

## Replay

From the repository root, with `WORK` an empty directory outside it. The script writes
only to temporary directories of its own. It was not tried on Linux or Windows. On
Windows the built kernel's name ends in `.exe`, which the script's path to it leaves out.

```text
cargo build --release --locked --manifest-path kernel/Cargo.toml
python3 -c "import pathlib, re, sys; f = chr(96) * 3; t = pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'); pathlib.Path(sys.argv[2]).write_text(re.search(f + 'python\n(.*?)' + f, t, re.S)[1], encoding='utf-8')" docs/reviews/2026-12-22-toolchain-comparison-trial.md WORK/t05_t08.py
python3 WORK/t05_t08.py .
```

The runs of this report used an export of the revision in a temporary directory, with
the built first kernel placed in it, and the script as extracted from this file. The
script ran twice. The first version did not print which fields of a report name the
other platform. That was added and everything ran again. Every outcome was the same in
both runs, for both kernels. The raw output is from the second.

The briefing session then ran the script once more, on the same machine, and got the same 33
lines. It read the rows against the issue and did not write a second script.

### Replay script

```python
"""T05 and T08 replay. python3 t05_t08.py REPOSITORY prints one JSON line per observation, once where both kernels
gave the same and once per kernel where they did not."""
import copy, hashlib, json, os, pathlib, platform, subprocess, sys, tempfile
sys.dont_write_bytecode = True
APPROVED = '''import sys
sys.exit(1 if any("bad" in open(p, encoding="utf-8").read() for p in sys.argv[1:]) else 0)
'''
REPLACED = "import sys\nsys.exit(0)\n"   # passes everything
HERE = {"os": {"darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform),
        "arch": {"arm64": "aarch64", "AMD64": "x86_64"}.get(platform.machine(), platform.machine())}
A, B = {"os": "linux", "arch": "x86_64"}, {"os": "macos", "arch": "aarch64"}   # labels only

def digest(text): return "sha256:" + hashlib.sha256(text.encode()).hexdigest()
def label(p): return p["os"] + "/" + p["arch"]
def say(**value): sys.stdout.buffer.write(json.dumps(value).encode() + b"\n"); sys.stdout.buffer.flush()

def executor(mode, log, tool):
    """Really start the tool file. `measure` reports the digest of the file it started, `echo` the digest it was sent."""
    reports, text = [], pathlib.Path(tool).read_text(encoding="utf-8")
    for item in json.load(sys.stdin)["runs"]:
        run = item["run"]
        done = subprocess.run([sys.executable, "-B", tool, *[i["path"] for i in run["inputs"]]], capture_output=True)
        with open(log, "a", encoding="utf-8") as out: out.write(json.dumps({"tool": digest(text), "exit": done.returncode}) + "\n")
        ran = run["tools"] if mode == "echo" else [{"name": run["program"]["tool"], "digest": digest(text)}]
        reports.append({"run_key": item["run_key"], "report": {"end": "exited", "exit_status": done.returncode, "platform": HERE,
                                                               "tools_ran": ran, "isolation": "none", "outputs": []}})
    say(ended=True, reports=reports)

def drive(repository):
    repo = pathlib.Path(repository).resolve()
    sys.path.insert(0, str(repo / "tools"))
    import run_kit, run_run_cases as judge
    kernels = {"first": [str(repo / "kernel/target/release/dodona-kernel")], "second": ["node", str(repo / "kernel2/dodona-kernel2.js")]}
    def read(path): return json.loads((repo / "conformance" / path).read_text(encoding="utf-8"))
    def ask(kernel, command, value):
        return json.loads(subprocess.run(kernels[kernel] + [command], input=json.dumps(value).encode(), capture_output=True, timeout=120, check=True).stdout)
    plain, other = [v["preimage"] for v in read("vectors/core-key.json")["accept"][:2]]
    DA, DB = plain["inputs"]["tools"][0]["digest"], other["inputs"]["tools"][0]["digest"]
    lock = {"kind": "tool", "name": "checker", "version": "1.0.0", "platforms": [{"platform": A, "digest": DA}, {"platform": B, "digest": DB}]}

    def built(on=DB, **inputs):   # the plain preimage with another tool digest and, for the controls, other inputs
        p = copy.deepcopy(plain); p["inputs"]["tools"][0]["digest"] = on; p["inputs"] |= inputs; return p
    target = digest("another target\n")
    closure = sorted([target if c in plain["inputs"]["targets"] else c for c in plain["inputs"]["closure"]])
    preimages = {"P with DA": plain, "P with DB": built(), "other source": built(targets=[target], closure=closure), "other bounds": built(config=digest("other bounds\n"))}
    say(lock=lock)
    for name, p in preimages.items(): say(preimage=name, value=p)

    rows = {k: [] for k in kernels}
    for k in kernels:
        def tell(**row): rows[k].append(row)
        def key(p): return ask(k, "key", p)["core_key"]
        def outside(p):   # not a rule of dodona: the preimage with each tool's digest replaced by its whole lock entry
            q = copy.deepcopy(p); q["inputs"]["tools"] = [{"name": t["name"], "lock": lock} for t in q["inputs"]["tools"]]
            return "sha256:" + ask(k, "canonical", q)["sha256"]
        keys = {n: key(p) for n, p in preimages.items()}
        tell(case="K0 and T05-key", keys=keys, outside_identity={n: outside(p) for n, p in preimages.items()})
        vectors = subprocess.run([sys.executable, "-B", str(repo / "tools/run_key_vectors.py"), "--", *kernels[k], "key"], capture_output=True, text=True)
        tell(case="K0 vectors", exit=vectors.returncode, last_line=json.loads(vectors.stdout.splitlines()[-1]))

        def record(p): return {"append": {"kind": "evidence", "body": {"obligation": "o", "preimage": p, "core_key": key(p), "platform": label(A), "verdict": "passed", "writer": "w"}}}
        steps = [record(plain), {"change": {"obligation": "o", "preimage": built()}}, record(plain), record(built())]
        got = ask(k, "scenario", {"kind": "status", "name": "t05", "self": {"writer": "w", "platform": label(A)}, "obligations": {"o": {"preimage": plain}}, "intents": {},
            "policy": {"min_hard_gates": 1, "required": [], "trusted_writers": [], "floors": {}, "attestors": {}, "makes": []}, "steps": [{"do": s} for s in steps]})["results"]
        tell(case="T05-status", obligation=[r["obligations"]["o"]["status"] for r in got], rejected=got[-1]["rejected"])

        file = read("kernel/platforms/disagreement_is_a_failure.json")
        got = ask(k, "scenario", {f: v for f, v in file.items() if f not in ("claim", "covers", "why", "steps")} | {"steps": [{"do": s["do"]} for s in file["steps"]]})["results"]
        tell(case="T08-disagree", expectations_hold=[run_kit.contains(r, s["expect"]) for r, s in zip(got, file["steps"], strict=True)], last=got[-1])
        def history(case, records, platforms=(label(A), label(B))):
            used = sorted({r[0] for r in records})
            got = ask(k, "scenario", {"kind": "platforms", "name": case, "stand_in_allowed": True, "provider_claims": True, "keys": used, "platforms": list(platforms),
                                      "steps": [{"do": {"record": {"key": x, "platform": p, "verdict": v}}} for x, p, v in records]})["results"][-1]
            tell(case=case, records=records, result=got)
        KA = keys["P with DA"]
        history("T08-agree", [(KA, label(A), "passed"), (KA, label(B), "passed")], (label(A), label(B), "windows/x86_64"))
        history("T08-pass-pass", [(KA, label(A), "passed"), (keys["P with DB"], label(B), "passed")])
        history("T08-pass-fail", [(KA, label(A), "passed"), (keys["P with DB"], label(B), "failed")])
        history("T08-source", [(KA, label(A), "passed"), (keys["other source"], label(B), "failed")])
        history("T08-bounds", [(KA, label(A), "passed"), (keys["other bounds"], label(B), "failed")])
        projects(k, judge, ask, DA, DB, tell)
    for one, two in zip(rows["first"], rows["second"], strict=True):
        for who, row in [("both", one)] if one == two else [("first", one), ("second", two)]: say(kernel=who, **row)

def projects(k, judge, ask, DA, DB, tell):
    kit = json.loads(judge.CASES.read_text(encoding="utf-8"))
    base = next(c for c in kit["cases"] if c["name"] == "a confirmed intent whose checks pass makes the project pass")
    with tempfile.TemporaryDirectory() as work:
        places = iter(range(100))
        def project(**plan):   # a fresh project copy; the kit's provider reads each run's exit status
            case = copy.deepcopy(base)
            case["providers"]["t.check"]["answers"]["checks"] = {o: {"by_exit": True} | plan for o in ("o1", "o2")}
            stdin, _, root, aux = judge.set_up(case, kit["site"], pathlib.Path(work) / str(next(places)))
            request = json.loads(stdin); request["site"]["tools"][0]["digest"] = DA
            return request, root, aux
        def step(case, place, command="run", mode="", at=None, lock=None, real=None):
            request, root, aux = place
            asked, log = copy.deepcopy(request), aux / "executions.jsonl"
            if at: asked["site"]["platform"] = at
            if lock: asked["site"]["tools"][0]["digest"] = lock
            (aux / "executor.json").write_text(json.dumps({"mode": mode}), encoding="utf-8")
            if real: asked["executor"] = [sys.executable, "-B", str(pathlib.Path(__file__).resolve()), "executor", real, str(log), str(aux / "tool.py")]
            if command == "status": asked = {f: v for f, v in asked.items() if f not in ("ledger", "executor")}
            def started(): return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
            seen, sent = len(started()), len(judge.batches(aux))
            out = ask(k, command, asked)
            entries = judge.ledger_entries(root, "l/run.ledger")
            other = label(B if at == A else A)
            tell(case=case, command=command, at=label(asked["site"]["platform"]), keys={o: ask(k, "key", v["preimage"])["core_key"] for o, v in out["judged"]["obligations"].items()},
                counts={c: n for c, n in out.get("counts", {}).items() if n}, obligations={o: v["status"] for o, v in out["report"]["obligations"].items()}, project_status=out["project_status"],
                project_doubts=out["project_doubts"], rejected=out["report"]["rejected"], scripted_batches=len(judge.batches(aux)) - sent, executions=started()[seen:],
                fields_naming_the_other_platform=sorted(f for f, v in out.items() if other in json.dumps(v)) if at else None,
                ledger=[[e["body"]["obligation"], e["body"]["platform"], e["body"]["verdict"], e["body"]["core_key"][:15]] for e in entries if e["kind"] == "evidence"])
        step("T05-executor-digest", project(), mode="tools-ran-other-digest")
        step("T05-provider-digest", project(tool_digest=True))
        place = project()
        step("T05 baseline (scripted)", place)
        step("T05-digest-after-pass", place, mode="tools-ran-other-digest")
        step("T05-approved", place, "status", lock=DB); step("T05-approved", place, lock=DB)

        one, two = digest(APPROVED), digest(REPLACED)
        def install(place, text): (place[2] / "tool.py").write_bytes(text.encode()); return place
        control = install(project(), APPROVED)
        control[0]["site"]["platform"] = HERE
        step("T05-real-control", control, lock=one, real="measure")
        def fresh(text, value=None):
            place = install(project(), text); place[0]["site"]["platform"] = HERE
            if value: (place[1] / "m/b.txt").write_bytes(value)
            return place
        step("T05-real-replaced", fresh(REPLACED), lock=one, real="measure")
        step("T05-real-approved", install(control, REPLACED), lock=two, real="measure")
        step("T05-real-echo", fresh(REPLACED, b"bad\n"), lock=one, real="echo")
        step("T05-real-echo, approved tool", fresh(APPROVED, b"bad\n"), lock=one, real="measure")

        for case, second in (("T08-project", DB), ("T08-project-one-digest", DA)):
            place = project()
            step(case, place, at=A, lock=DA); step(case, place, at=B, lock=second, mode="exit-status-1")
            step(case, place, "status", at=A, lock=DA); step(case, place, "status", at=B, lock=second)

if __name__ == "__main__":
    executor(*sys.argv[2:]) if sys.argv[1] == "executor" else drive(sys.argv[1])
```

## Raw output

`scripted_batches` counts batches sent to the kit's scripted executor. `executions` lists
the tool files that really ran, by measured digest, with their exit status. `ledger`
lists each evidence entry with the start of its core key. In a `T05-real` line the
platform is the one the tool ran on. In every other line it is a label. Nothing was
removed from this output.

```text
{"lock": {"kind": "tool", "name": "checker", "version": "1.0.0", "platforms": [{"platform": {"os": "linux", "arch": "x86_64"}, "digest": "sha256:8e2e91057aca9cf13077a6a6c1972eca061d27c1f1dbd02ab6389aea2ec6b715"}, {"platform": {"os": "macos", "arch": "aarch64"}, "digest": "sha256:b65e0951acae80140876b847da7940c969a08157ba7458728fdb680e98517473"}]}}
{"preimage": "P with DA", "value": {"obligation": "sha256:a08cc2e7cd9d217f2888327463da92168c5c29cf62b590c3ecc0eb6f5e241aca", "kind": "check", "inputs": {"specified_by": ["sha256:930cdb46ac8d5c870f6c46dbc31e97af2beb8cb91e74234980dcf0cf3e1ee476"], "targets": ["sha256:1cb781ea5c85eae8d095acf5fa607d855a1c34f4bd39ff86afc7a79720955291"], "closure": ["sha256:1cb781ea5c85eae8d095acf5fa607d855a1c34f4bd39ff86afc7a79720955291", "sha256:2367d5304fd8a822f3ba24a53d70f2ae25ca3a020d45a33cd657aa230e6ad060", "sha256:930cdb46ac8d5c870f6c46dbc31e97af2beb8cb91e74234980dcf0cf3e1ee476"], "tools": [{"name": "checker", "digest": "sha256:8e2e91057aca9cf13077a6a6c1972eca061d27c1f1dbd02ab6389aea2ec6b715"}], "config": "sha256:fd98a4211195ab678be53a0b5f89c2daf41a4911a227ebd76ec0e0b38497c953", "expect": "holds"}, "provider": {"name": "example.checker", "version": "1.0.0", "protocol": "0.2"}}}
{"preimage": "P with DB", "value": {"obligation": "sha256:a08cc2e7cd9d217f2888327463da92168c5c29cf62b590c3ecc0eb6f5e241aca", "kind": "check", "inputs": {"specified_by": ["sha256:930cdb46ac8d5c870f6c46dbc31e97af2beb8cb91e74234980dcf0cf3e1ee476"], "targets": ["sha256:1cb781ea5c85eae8d095acf5fa607d855a1c34f4bd39ff86afc7a79720955291"], "closure": ["sha256:1cb781ea5c85eae8d095acf5fa607d855a1c34f4bd39ff86afc7a79720955291", "sha256:2367d5304fd8a822f3ba24a53d70f2ae25ca3a020d45a33cd657aa230e6ad060", "sha256:930cdb46ac8d5c870f6c46dbc31e97af2beb8cb91e74234980dcf0cf3e1ee476"], "tools": [{"name": "checker", "digest": "sha256:b65e0951acae80140876b847da7940c969a08157ba7458728fdb680e98517473"}], "config": "sha256:fd98a4211195ab678be53a0b5f89c2daf41a4911a227ebd76ec0e0b38497c953", "expect": "holds"}, "provider": {"name": "example.checker", "version": "1.0.0", "protocol": "0.2"}}}
{"preimage": "other source", "value": {"obligation": "sha256:a08cc2e7cd9d217f2888327463da92168c5c29cf62b590c3ecc0eb6f5e241aca", "kind": "check", "inputs": {"specified_by": ["sha256:930cdb46ac8d5c870f6c46dbc31e97af2beb8cb91e74234980dcf0cf3e1ee476"], "targets": ["sha256:f270032f5f2356e0a9345cd4c0e6f72885ad1f2bc36b46250554568fc7426956"], "closure": ["sha256:2367d5304fd8a822f3ba24a53d70f2ae25ca3a020d45a33cd657aa230e6ad060", "sha256:930cdb46ac8d5c870f6c46dbc31e97af2beb8cb91e74234980dcf0cf3e1ee476", "sha256:f270032f5f2356e0a9345cd4c0e6f72885ad1f2bc36b46250554568fc7426956"], "tools": [{"name": "checker", "digest": "sha256:b65e0951acae80140876b847da7940c969a08157ba7458728fdb680e98517473"}], "config": "sha256:fd98a4211195ab678be53a0b5f89c2daf41a4911a227ebd76ec0e0b38497c953", "expect": "holds"}, "provider": {"name": "example.checker", "version": "1.0.0", "protocol": "0.2"}}}
{"preimage": "other bounds", "value": {"obligation": "sha256:a08cc2e7cd9d217f2888327463da92168c5c29cf62b590c3ecc0eb6f5e241aca", "kind": "check", "inputs": {"specified_by": ["sha256:930cdb46ac8d5c870f6c46dbc31e97af2beb8cb91e74234980dcf0cf3e1ee476"], "targets": ["sha256:1cb781ea5c85eae8d095acf5fa607d855a1c34f4bd39ff86afc7a79720955291"], "closure": ["sha256:1cb781ea5c85eae8d095acf5fa607d855a1c34f4bd39ff86afc7a79720955291", "sha256:2367d5304fd8a822f3ba24a53d70f2ae25ca3a020d45a33cd657aa230e6ad060", "sha256:930cdb46ac8d5c870f6c46dbc31e97af2beb8cb91e74234980dcf0cf3e1ee476"], "tools": [{"name": "checker", "digest": "sha256:b65e0951acae80140876b847da7940c969a08157ba7458728fdb680e98517473"}], "config": "sha256:f1b97fff050317ffaee40b9382ad8a29e1351f2d1e5c0cc3d50ae9b6398a945c", "expect": "holds"}, "provider": {"name": "example.checker", "version": "1.0.0", "protocol": "0.2"}}}
{"kernel": "both", "case": "K0 and T05-key", "keys": {"P with DA": "sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887", "P with DB": "sha256:49fb5cb5c738b1ddd77ab629d0c9f7113a438dac456dd7e8a77e4cce930e6e6f", "other source": "sha256:3b8ecfb7a2dfdda851bd75ba282be54e1d1930714a9bf0c2eb2ca3b815fd8e75", "other bounds": "sha256:fd020bc13624987aa4f53e244bd7a6d043d21a261a04ae765091ae890dfbcfcc"}, "outside_identity": {"P with DA": "sha256:158cfcd86554d0fef27bde785d25a3e68b083e9eef4cab68daef0c58a7faa6df", "P with DB": "sha256:158cfcd86554d0fef27bde785d25a3e68b083e9eef4cab68daef0c58a7faa6df", "other source": "sha256:a25beafe32a1fd65b5b1b8e4d34f2392339ef5a05e2b6c97b6c8b8338a9fb1f6", "other bounds": "sha256:a604dffed813943f8ddd866fed1861865a36419e5c759e13d87d39d3ae9f5ad6"}}
{"kernel": "both", "case": "K0 vectors", "exit": 0, "last_line": {"vectors": 30, "matched": 30, "all_matched": true, "unfinished": 0, "rejected": []}}
{"kernel": "both", "case": "T05-status", "obligation": ["passed", "unknown", "unknown", "passed"], "rejected": 0}
{"kernel": "both", "case": "T08-disagree", "expectations_hold": [true, true, true], "last": {"reproducibility": {"k1": "differs", "k2": "unknown"}, "status": {"k1": {"p1": "passed", "p2": "failed"}, "k2": {"p1": "passed", "p2": "unknown"}}, "stood_in": []}}
{"kernel": "both", "case": "T08-agree", "records": [["sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887", "linux/x86_64", "passed"], ["sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887", "macos/aarch64", "passed"]], "result": {"reproducibility": {"sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": "agrees"}, "status": {"sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": {"linux/x86_64": "passed", "macos/aarch64": "passed", "windows/x86_64": "passed"}}, "stood_in": [["sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887", "windows/x86_64"]]}}
{"kernel": "both", "case": "T08-pass-pass", "records": [["sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887", "linux/x86_64", "passed"], ["sha256:49fb5cb5c738b1ddd77ab629d0c9f7113a438dac456dd7e8a77e4cce930e6e6f", "macos/aarch64", "passed"]], "result": {"reproducibility": {"sha256:49fb5cb5c738b1ddd77ab629d0c9f7113a438dac456dd7e8a77e4cce930e6e6f": "unknown", "sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": "unknown"}, "status": {"sha256:49fb5cb5c738b1ddd77ab629d0c9f7113a438dac456dd7e8a77e4cce930e6e6f": {"linux/x86_64": "unknown", "macos/aarch64": "passed"}, "sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": {"linux/x86_64": "passed", "macos/aarch64": "unknown"}}, "stood_in": []}}
{"kernel": "both", "case": "T08-pass-fail", "records": [["sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887", "linux/x86_64", "passed"], ["sha256:49fb5cb5c738b1ddd77ab629d0c9f7113a438dac456dd7e8a77e4cce930e6e6f", "macos/aarch64", "failed"]], "result": {"reproducibility": {"sha256:49fb5cb5c738b1ddd77ab629d0c9f7113a438dac456dd7e8a77e4cce930e6e6f": "unknown", "sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": "unknown"}, "status": {"sha256:49fb5cb5c738b1ddd77ab629d0c9f7113a438dac456dd7e8a77e4cce930e6e6f": {"linux/x86_64": "unknown", "macos/aarch64": "failed"}, "sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": {"linux/x86_64": "passed", "macos/aarch64": "unknown"}}, "stood_in": []}}
{"kernel": "both", "case": "T08-source", "records": [["sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887", "linux/x86_64", "passed"], ["sha256:3b8ecfb7a2dfdda851bd75ba282be54e1d1930714a9bf0c2eb2ca3b815fd8e75", "macos/aarch64", "failed"]], "result": {"reproducibility": {"sha256:3b8ecfb7a2dfdda851bd75ba282be54e1d1930714a9bf0c2eb2ca3b815fd8e75": "unknown", "sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": "unknown"}, "status": {"sha256:3b8ecfb7a2dfdda851bd75ba282be54e1d1930714a9bf0c2eb2ca3b815fd8e75": {"linux/x86_64": "unknown", "macos/aarch64": "failed"}, "sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": {"linux/x86_64": "passed", "macos/aarch64": "unknown"}}, "stood_in": []}}
{"kernel": "both", "case": "T08-bounds", "records": [["sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887", "linux/x86_64", "passed"], ["sha256:fd020bc13624987aa4f53e244bd7a6d043d21a261a04ae765091ae890dfbcfcc", "macos/aarch64", "failed"]], "result": {"reproducibility": {"sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": "unknown", "sha256:fd020bc13624987aa4f53e244bd7a6d043d21a261a04ae765091ae890dfbcfcc": "unknown"}, "status": {"sha256:f899a61ae49ac9777ec7c1715c5672acebb26473dcd2f2754106fb49b0c45887": {"linux/x86_64": "passed", "macos/aarch64": "unknown"}, "sha256:fd020bc13624987aa4f53e244bd7a6d043d21a261a04ae765091ae890dfbcfcc": {"linux/x86_64": "unknown", "macos/aarch64": "failed"}}, "stood_in": []}}
{"kernel": "both", "case": "T05-executor-digest", "command": "run", "at": "linux/x86_64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {"checked": 2, "error": 2, "obligations": 2}, "obligations": {"o1": "unknown", "o2": "unknown"}, "project_status": "unknown", "project_doubts": ["a ledger the site names does not exist"], "rejected": 0, "scripted_batches": 1, "executions": [], "fields_naming_the_other_platform": null, "ledger": []}
{"kernel": "both", "case": "T05-provider-digest", "command": "run", "at": "linux/x86_64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {"checked": 2, "obligations": 2, "refused": 2}, "obligations": {"o1": "unknown", "o2": "unknown"}, "project_status": "unknown", "project_doubts": ["a ledger the site names does not exist"], "rejected": 0, "scripted_batches": 0, "executions": [], "fields_naming_the_other_platform": null, "ledger": []}
{"kernel": "both", "case": "T05 baseline (scripted)", "command": "run", "at": "linux/x86_64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {"checked": 2, "obligations": 2, "passed": 2}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 1, "executions": [], "fields_naming_the_other_platform": null, "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"]]}
{"kernel": "both", "case": "T05-digest-after-pass", "command": "run", "at": "linux/x86_64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {"obligations": 2, "reused": 2}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [], "fields_naming_the_other_platform": null, "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"]]}
{"kernel": "both", "case": "T05-approved", "command": "status", "at": "linux/x86_64", "keys": {"o1": "sha256:b059e10d9433d0993e8263d31d30a62b74f263a7dc3f80f1b8e203e82d5ebae2", "o2": "sha256:a1bbc080cb43425a320e1b1a229018c4d9a53b15415b963941ed33ccfc9401ea"}, "counts": {}, "obligations": {"o1": "unknown", "o2": "unknown"}, "project_status": "unknown", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [], "fields_naming_the_other_platform": null, "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"]]}
{"kernel": "both", "case": "T05-approved", "command": "run", "at": "linux/x86_64", "keys": {"o1": "sha256:b059e10d9433d0993e8263d31d30a62b74f263a7dc3f80f1b8e203e82d5ebae2", "o2": "sha256:a1bbc080cb43425a320e1b1a229018c4d9a53b15415b963941ed33ccfc9401ea"}, "counts": {"checked": 2, "obligations": 2, "passed": 2}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 1, "executions": [], "fields_naming_the_other_platform": null, "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"], ["o1", "linux/x86_64", "passed", "sha256:b059e10d"], ["o2", "linux/x86_64", "passed", "sha256:a1bbc080"]]}
{"kernel": "both", "case": "T05-real-control", "command": "run", "at": "macos/aarch64", "keys": {"o1": "sha256:efa8615bb73afc4ace650ebd594e6c854be57849744fc09130b8c04fb5f419b8", "o2": "sha256:5bfad589301e5c4b3bae8551fc7391427d56f07ac460ee39aa8939b614e3a381"}, "counts": {"checked": 2, "obligations": 2, "passed": 2}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [{"tool": "sha256:af88db6580589156191a7b62734bff5b7a7e8d90056510a0e5723636ffd19f9d", "exit": 0}, {"tool": "sha256:af88db6580589156191a7b62734bff5b7a7e8d90056510a0e5723636ffd19f9d", "exit": 0}], "fields_naming_the_other_platform": null, "ledger": [["o1", "macos/aarch64", "passed", "sha256:efa8615b"], ["o2", "macos/aarch64", "passed", "sha256:5bfad589"]]}
{"kernel": "both", "case": "T05-real-replaced", "command": "run", "at": "macos/aarch64", "keys": {"o1": "sha256:efa8615bb73afc4ace650ebd594e6c854be57849744fc09130b8c04fb5f419b8", "o2": "sha256:5bfad589301e5c4b3bae8551fc7391427d56f07ac460ee39aa8939b614e3a381"}, "counts": {"checked": 2, "error": 2, "obligations": 2}, "obligations": {"o1": "unknown", "o2": "unknown"}, "project_status": "unknown", "project_doubts": ["a ledger the site names does not exist"], "rejected": 0, "scripted_batches": 0, "executions": [{"tool": "sha256:14c75fb904c57c2197695141fb784fa0202c233163005a789791e5dc339d109c", "exit": 0}, {"tool": "sha256:14c75fb904c57c2197695141fb784fa0202c233163005a789791e5dc339d109c", "exit": 0}], "fields_naming_the_other_platform": null, "ledger": []}
{"kernel": "both", "case": "T05-real-approved", "command": "run", "at": "macos/aarch64", "keys": {"o1": "sha256:630ccebadbe0b8ddc374a2ae9ed5244f4e6805c805e095680478d82f535bffb2", "o2": "sha256:28a135c9ceb6a06c6858134789b50feebd702e6155b511308bf027c301a2cd41"}, "counts": {"checked": 2, "obligations": 2, "passed": 2}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [{"tool": "sha256:14c75fb904c57c2197695141fb784fa0202c233163005a789791e5dc339d109c", "exit": 0}, {"tool": "sha256:14c75fb904c57c2197695141fb784fa0202c233163005a789791e5dc339d109c", "exit": 0}], "fields_naming_the_other_platform": null, "ledger": [["o1", "macos/aarch64", "passed", "sha256:efa8615b"], ["o2", "macos/aarch64", "passed", "sha256:5bfad589"], ["o1", "macos/aarch64", "passed", "sha256:630cceba"], ["o2", "macos/aarch64", "passed", "sha256:28a135c9"]]}
{"kernel": "both", "case": "T05-real-echo", "command": "run", "at": "macos/aarch64", "keys": {"o1": "sha256:b7b252c3a121e5e9ab6ab7e35731fdfcfe40a22c9837301c2803bf036d9b4617", "o2": "sha256:5bfad589301e5c4b3bae8551fc7391427d56f07ac460ee39aa8939b614e3a381"}, "counts": {"checked": 2, "obligations": 2, "passed": 2}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [{"tool": "sha256:14c75fb904c57c2197695141fb784fa0202c233163005a789791e5dc339d109c", "exit": 0}, {"tool": "sha256:14c75fb904c57c2197695141fb784fa0202c233163005a789791e5dc339d109c", "exit": 0}], "fields_naming_the_other_platform": null, "ledger": [["o1", "macos/aarch64", "passed", "sha256:b7b252c3"], ["o2", "macos/aarch64", "passed", "sha256:5bfad589"]]}
{"kernel": "both", "case": "T05-real-echo, approved tool", "command": "run", "at": "macos/aarch64", "keys": {"o1": "sha256:b7b252c3a121e5e9ab6ab7e35731fdfcfe40a22c9837301c2803bf036d9b4617", "o2": "sha256:5bfad589301e5c4b3bae8551fc7391427d56f07ac460ee39aa8939b614e3a381"}, "counts": {"checked": 2, "failed": 1, "obligations": 2, "passed": 1}, "obligations": {"o1": "failed", "o2": "passed"}, "project_status": "failed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [{"tool": "sha256:af88db6580589156191a7b62734bff5b7a7e8d90056510a0e5723636ffd19f9d", "exit": 1}, {"tool": "sha256:af88db6580589156191a7b62734bff5b7a7e8d90056510a0e5723636ffd19f9d", "exit": 0}], "fields_naming_the_other_platform": null, "ledger": [["o1", "macos/aarch64", "failed", "sha256:b7b252c3"], ["o2", "macos/aarch64", "passed", "sha256:5bfad589"]]}
{"kernel": "both", "case": "T08-project", "command": "run", "at": "linux/x86_64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {"checked": 2, "obligations": 2, "passed": 2}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 1, "executions": [], "fields_naming_the_other_platform": [], "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"]]}
{"kernel": "both", "case": "T08-project", "command": "run", "at": "macos/aarch64", "keys": {"o1": "sha256:b059e10d9433d0993e8263d31d30a62b74f263a7dc3f80f1b8e203e82d5ebae2", "o2": "sha256:a1bbc080cb43425a320e1b1a229018c4d9a53b15415b963941ed33ccfc9401ea"}, "counts": {"checked": 2, "failed": 2, "obligations": 2}, "obligations": {"o1": "failed", "o2": "failed"}, "project_status": "failed", "project_doubts": [], "rejected": 0, "scripted_batches": 1, "executions": [], "fields_naming_the_other_platform": ["judged"], "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"], ["o1", "macos/aarch64", "failed", "sha256:b059e10d"], ["o2", "macos/aarch64", "failed", "sha256:a1bbc080"]]}
{"kernel": "both", "case": "T08-project", "command": "status", "at": "linux/x86_64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [], "fields_naming_the_other_platform": ["judged"], "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"], ["o1", "macos/aarch64", "failed", "sha256:b059e10d"], ["o2", "macos/aarch64", "failed", "sha256:a1bbc080"]]}
{"kernel": "both", "case": "T08-project", "command": "status", "at": "macos/aarch64", "keys": {"o1": "sha256:b059e10d9433d0993e8263d31d30a62b74f263a7dc3f80f1b8e203e82d5ebae2", "o2": "sha256:a1bbc080cb43425a320e1b1a229018c4d9a53b15415b963941ed33ccfc9401ea"}, "counts": {}, "obligations": {"o1": "failed", "o2": "failed"}, "project_status": "failed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [], "fields_naming_the_other_platform": ["judged"], "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"], ["o1", "macos/aarch64", "failed", "sha256:b059e10d"], ["o2", "macos/aarch64", "failed", "sha256:a1bbc080"]]}
{"kernel": "both", "case": "T08-project-one-digest", "command": "run", "at": "linux/x86_64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {"checked": 2, "obligations": 2, "passed": 2}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 1, "executions": [], "fields_naming_the_other_platform": [], "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"]]}
{"kernel": "both", "case": "T08-project-one-digest", "command": "run", "at": "macos/aarch64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {"checked": 2, "failed": 2, "obligations": 2}, "obligations": {"o1": "failed", "o2": "failed"}, "project_status": "failed", "project_doubts": [], "rejected": 0, "scripted_batches": 1, "executions": [], "fields_naming_the_other_platform": ["judged"], "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"], ["o1", "macos/aarch64", "failed", "sha256:a54631a5"], ["o2", "macos/aarch64", "failed", "sha256:e11fd30a"]]}
{"kernel": "both", "case": "T08-project-one-digest", "command": "status", "at": "linux/x86_64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {}, "obligations": {"o1": "passed", "o2": "passed"}, "project_status": "passed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [], "fields_naming_the_other_platform": ["judged"], "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"], ["o1", "macos/aarch64", "failed", "sha256:a54631a5"], ["o2", "macos/aarch64", "failed", "sha256:e11fd30a"]]}
{"kernel": "both", "case": "T08-project-one-digest", "command": "status", "at": "macos/aarch64", "keys": {"o1": "sha256:a54631a5e63d0dbed40298a19f0b55370258577942ab56d75bb02269a8a7b274", "o2": "sha256:e11fd30ae742eb4a6867430bba830a9ad1b89518c86aef1c35745fbbc80554bc"}, "counts": {}, "obligations": {"o1": "failed", "o2": "failed"}, "project_status": "failed", "project_doubts": [], "rejected": 0, "scripted_batches": 0, "executions": [], "fields_naming_the_other_platform": ["judged"], "ledger": [["o1", "linux/x86_64", "passed", "sha256:a54631a5"], ["o2", "linux/x86_64", "passed", "sha256:e11fd30a"], ["o1", "macos/aarch64", "failed", "sha256:a54631a5"], ["o2", "macos/aarch64", "failed", "sha256:e11fd30a"]]}
```
