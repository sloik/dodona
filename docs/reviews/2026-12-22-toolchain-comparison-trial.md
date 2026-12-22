# Toolchain comparison trial: a replaced tool, and two platforms that disagree

Cases T05 and T08 of [issue #268](https://github.com/sloik/dodona/issues/268), part
of [#267](https://github.com/sloik/dodona/issues/267), for the combined report in
[#270](https://github.com/sloik/dodona/issues/270). Revision
`9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`. Grade **helper**: one agent, started
and briefed by Argo, wrote the fixture, ran it and wrote this report.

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
