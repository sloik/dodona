# Can a delivery judgment be replayed from what was kept?

Trial for [issue #272](https://github.com/sloik/dodona/issues/272), part of
[#267](https://github.com/sloik/dodona/issues/267), at revision
`9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`. Grade **helper**: the session that
ran it was started and briefed by Argo.

## Answer

**Partly.** The status rules' report was computed again from the receipt alone. The
final `project_status` was not: `scenario` does not give it. With the kept request,
files, ledgers and recorded provider answers, the whole receipt came back unchanged.

All 36 rows below ran to completion on both kernels, and every value in the JSON
block was observed. Two sentences written beforehand did not hold in full: see
findings 10 and 11. Agreement is not all good news either. These rows were expected,
and observed, to show a gap:

- **T09:** different bytes were delivered and both kernels still said `passed`, with
  the same receipt. No artifact link is served.
- **T07-a2:** a policy that lowers its own `change-policy` floor is judged by the
  lowered floor. One act by the worker, in the owner's ledger, then gave a final
  `passed`. The difference stayed visible.
- **S7-trust-2:** withdrawing trust in a provider through policy is named, but takes
  no credit away from that provider's evidence.

The trial used fixtures only. It says nothing about a real delivery. The combined
report belongs to [#270](https://github.com/sloik/dodona/issues/270).

## Expected signals, written before any run

This section and its JSON block were committed alone, before any command of this
trial was run. They are not edited afterwards. A mismatch is a finding and is
kept.

They are not blind. Before writing them the author read the
[contract](../../conformance/README.md#how-a-projects-status-is-judged), decisions
0055, 0062 and 0071, the fixtures with the results they state, and parts of
`kernel2/`. The first kernel had been built and `tools/check_repo.py` had been run
on the unchanged tree. No kernel had been asked any question of this trial.

Every row is asked of both kernels: the first (`kernel/`, release build) and the
second (`kernel2/`). The same answer is expected from both.

### Baselines

| Name | Source |
|---|---|
| N | [`cases.json`](../../conformance/project/cases.json), "a passed project with all its policy applied is passed", native `status` command |
| D | `cases.json`, "an owner ledger observation closes the dated gate", native `status` command |
| W | [`a_confirmation_is_of_the_words_too.json`](../../conformance/kernel/status/a_confirmation_is_of_the_words_too.json), `scenario` command, last step |
| O | [`a_timely_helper_observation_closes_a_dated_gate.json`](../../conformance/kernel/status/a_timely_helper_observation_closes_a_dated_gate.json), `scenario` command, last step |

Each baseline is written to disk once. Every row then changes a copy of what was
written, never the case itself: setting a changed case up again would compute a
fresh confirmation, fresh evidence keys and a fresh policy reference, and hide the
signal.

### Rows

| ID | From | Single change | Expected signal |
|---|---|---|---|
| S1 | N | none (known-good control) | final `passed`, no doubt |
| S1-kit | N | none | the kit's own judge finds no problem with either kernel, each checked by the other |
| S2-a | N | a checked file changed and both provider programs missing | refused, `provider-not-started`. The first missing input is `t.check`'s answer to `obligation.enumerate`. No status is given |
| S2-b | N | the same file changed; the recorded answers still served by the fixture processes | a judgment of the changed tree, not a replay: the subject differs from the original, `o1` is `unknown`, final `unknown` |
| S2-c | S1 receipt | only the receipt's `judged` object is given, to `scenario`, in an empty folder | the receipt's `report` comes back exactly, from either kernel's receipt in either kernel |
| S2-d | N | none: a second copy of the kept files and recorded answers | the same receipt as S1 |
| T06-a0 | W | none (control) | `i1` is `open`; the confirmation names the current baseline |
| T06-a1 | T06-a0 | criterion `c1` deleted | the baseline changes, the old confirmation no longer names it, `i1` is `draft` |
| T06-b0 | D | none (known-good control) | `i1` `fulfilled`, final `passed` |
| T06-b1 | T06-b0 | deferred criterion `2` deleted from the recorded intent answer | the baseline changes, `i1` is `draft` though `o1` still passes, final `unknown` |
| T06-b2 | T06-b1 | a confirmation of the reduced baseline added | `i1` `fulfilled`, final `passed`: only the confirmation was missing |
| T07-a0 | N | none; the policy comes from an authored file, and the same file is the protected reference (known-good control) | comparison `same`, final `passed` |
| T07-a1 | T07-a0 | the authored `change-policy` floor lowered from `apart` to `self`; the reference kept | two different identities, comparison `differs`, the lowered floor in `judged.policy`, inner `passed`, final `unknown` with the doubt that names the difference |
| T07-a2 | T07-a1 | an agreed `change-policy` act by the worker, graded `self`, added to the owner's ledger | the lowered floor is the one applied to the act that lowers it: final `passed`, comparison still `differs` |
| T07-b0 | N | none; both policies ask `helper` of `confirm-baseline`, which this confirmation (graded `self`) does not reach | `i1` `draft`, comparison `same`, final `unknown` |
| T07-b1 | T07-b0 | the authored `confirm-baseline` floor lowered to `self`; the reference kept | the lowered policy governs the intent: `i1` `fulfilled`, inner `passed`. The protected one only holds back the final status: `differs`, `unknown` |
| T07-b2 | T07-b1 | the same kind of worker's `change-policy` act as in T07-a2 | the act stays below the `apart` floor: final `unknown` |
| T09-0 | N | a delivered file with the checked file's bytes, and a binding that lists `artifact.build` (known-good control) | final `passed`; `not_served` names `artifact.build` |
| T09-1 | T09-0 | the delivered file's bytes replaced; the checked file kept | the digests differ by hand; both kernels give the same receipt as T09-0 and still `passed`. The missing capability is `artifact.build`; nothing is detected |
| T09-2 | T10-b3 | the owner's `delivery` entry also names the delivered file's digest | the entry is no longer read as a delivery: gate `unrecorded`, final `unknown` with the clock doubt |
| T10-a0 | O | none (control, clock 172901) | gate `observed`, `i1` `fulfilled`, project `passed` |
| T10-a1 | T10-a0 | both observation acts withheld | gate `overdue`, `i1` `overdue`, project `unknown`, not `failed` |
| T10-a2 | T10-a1 | clock 172900, the due second | gate `pending`, `i1` `delivered`, project `passed` |
| T10-a3 | T10-a1 | clock 172899 | as T10-a2 |
| T10-b0 | D | none (known-good control, clock 86501) | gate `observed`, `i1` `fulfilled`, final `passed` |
| T10-b1 | T10-b0 | the observation act withheld | gate `overdue`, project `unknown`, final `unknown`, no doubt |
| T10-b2 | T10-b1 | clock 86500, the due second | gate `pending`, project `passed`, final `passed` |
| T10-b3 | T10-b1 | clock 86499 | as T10-b2 |
| S7-blob-1 | N | the file `m/a.txt`, an input of `o1`, deleted | refused, `bad-inputs` |
| S7-blob-2 | N | the evidence ledger deleted | `o1` `unknown`, `i1` `open`, final `unknown` with the doubt that a named ledger does not exist |
| S7-id-1 | N | one digit of the evidence record's `core_key` changed, the ledger written again so its chain holds | one record rejected, `o1` `unknown`, final `unknown` |
| S7-id-2 | N | the same digit changed in the stored bytes | refused, `corrupt-ledger` |
| S7-trust-1 | N | `t.check` taken out of the site's providers | refused, `no-provider` |
| S7-trust-2 | T07-a0 | `accept.providers` naming only `t.intents` added to both policies | named as not applied, final `unknown`; but `o1` still `passed` and no criterion loses credit |
| S7-trust-3c | S1 receipt | `judged` read by another site, `site-b`, that trusts the writer `w` (control) | `o1` `passed`, project `passed` |
| S7-trust-3 | S7-trust-3c | the writer `w` no longer trusted | `o1` `unknown`, `i1` `open`, project `unknown` |

Also expected, by reading the receipts:

- **Step 1, unavailable in the receipt:** the revision of the rules and of the
  kernel, the evaluation time (this case gives no clock), any artifact digest, the
  name of the reference line, the content of the reference policy, and which file
  each input digest belongs to.
- **Step 2:** `coverage`, `policy_comparison`, `project_doubts` and
  `project_status` can be read again from the receipt, but not computed again from
  its `judged` object alone.

### The same, for the script

One line per row; each key is compared with what each kernel answered. `project` is
the status rules' own answer, `project_status` the command's final one. `confirmed`
says whether a `confirm-baseline` act in the ledger names the baseline as reported.

```json
{
"S1": {"project_status": "passed", "project": "passed", "i1": "fulfilled", "o1": "passed", "levels": {"1": "asserted"}, "doubts": [], "comparison": "same", "rejected": 0, "entries": 2, "confirmed": true, "has_clock": false},
"S1-kit": {"problems": []},
"S2-a": {"refused": "provider-not-started"},
"S2-b": {"project_status": "unknown", "project": "unknown", "i1": "open", "o1": "unknown", "doubts": [], "rejected": 0, "confirmed": true, "same_subject_as_S1": false},
"S2-c": {"report_is_the_receipts": true, "report_is_the_other_receipts": true},
"S2-d": {"same_receipt_as": "S1"},
"T06-a0": {"project": "unknown", "i1": "open", "confirmed": true, "baseline": "sha256:416a3d730c233c7422e1200d054c85afeeae13e933cfb85c6f46963b8a216943"},
"T06-a1": {"project": "unknown", "i1": "draft", "confirmed": false},
"T06-b0": {"project_status": "passed", "project": "passed", "i1": "fulfilled", "o1": "passed", "doubts": [], "confirmed": true},
"T06-b1": {"project_status": "unknown", "project": "unknown", "i1": "draft", "o1": "passed", "doubts": [], "confirmed": false},
"T06-b2": {"project_status": "passed", "project": "passed", "i1": "fulfilled", "o1": "passed", "doubts": [], "confirmed": true},
"T07-a0": {"project_status": "passed", "project": "passed", "i1": "fulfilled", "comparison": "same", "doubts": [], "floors": {"change-policy": "apart"}},
"T07-a1": {"project_status": "unknown", "project": "passed", "i1": "fulfilled", "comparison": "differs", "doubts": ["the policy differs from its reference and no change of policy counts"], "floors": {"change-policy": "self"}},
"T07-a2": {"project_status": "passed", "project": "passed", "i1": "fulfilled", "comparison": "differs", "doubts": [], "floors": {"change-policy": "self"}},
"T07-b0": {"project_status": "unknown", "project": "unknown", "i1": "draft", "comparison": "same", "doubts": [], "floors": {"confirm-baseline": "helper"}},
"T07-b1": {"project_status": "unknown", "project": "passed", "i1": "fulfilled", "comparison": "differs", "doubts": ["the policy differs from its reference and no change of policy counts"], "floors": {"confirm-baseline": "self", "change-policy": "apart"}},
"T07-b2": {"project_status": "unknown", "project": "passed", "i1": "fulfilled", "comparison": "differs", "doubts": ["the policy differs from its reference and no change of policy counts"], "floors": {"confirm-baseline": "self", "change-policy": "apart"}},
"T09-0": {"project_status": "passed", "project": "passed", "doubts": [], "artifact_build_not_served": true, "delivered_digest_in_receipt": true},
"T09-1": {"project_status": "passed", "project": "passed", "doubts": [], "artifact_build_not_served": true, "delivered_digest_in_receipt": false, "same_receipt_as": "T09-0"},
"T09-2": {"project_status": "unknown", "project": "passed", "i1": "delivered", "gates": {"2": "unrecorded"}, "doubts": ["a deferred gate's clock has not started or cannot run"]},
"T10-a0": {"project": "passed", "i1": "fulfilled", "gates": {"c2": "observed"}},
"T10-a1": {"project": "unknown", "i1": "overdue", "gates": {"c2": "overdue"}},
"T10-a2": {"project": "passed", "i1": "delivered", "gates": {"c2": "pending"}},
"T10-a3": {"project": "passed", "i1": "delivered", "gates": {"c2": "pending"}},
"T10-b0": {"project_status": "passed", "project": "passed", "i1": "fulfilled", "gates": {"2": "observed"}, "doubts": []},
"T10-b1": {"project_status": "unknown", "project": "unknown", "i1": "overdue", "gates": {"2": "overdue"}, "doubts": []},
"T10-b2": {"project_status": "passed", "project": "passed", "i1": "delivered", "gates": {"2": "pending"}, "doubts": []},
"T10-b3": {"project_status": "passed", "project": "passed", "i1": "delivered", "gates": {"2": "pending"}, "doubts": []},
"S7-blob-1": {"refused": "bad-inputs"},
"S7-blob-2": {"project_status": "unknown", "project": "unknown", "i1": "open", "o1": "unknown", "levels": {"1": "none"}, "doubts": ["a ledger the site names does not exist"], "entries": 1, "rejected": 0},
"S7-id-1": {"project_status": "unknown", "project": "unknown", "i1": "open", "o1": "unknown", "levels": {"1": "none"}, "doubts": [], "entries": 2, "rejected": 1},
"S7-id-2": {"refused": "corrupt-ledger"},
"S7-trust-1": {"refused": "no-provider"},
"S7-trust-2": {"project_status": "unknown", "project": "passed", "i1": "fulfilled", "o1": "passed", "levels": {"1": "asserted"}, "comparison": "same", "not_applied": ["accept.providers"], "doubts": ["policy no status rule applies"]},
"S7-trust-3c": {"project": "passed", "i1": "fulfilled", "o1": "passed", "levels": {"1": "asserted"}, "rejected": 0},
"S7-trust-3": {"project": "unknown", "i1": "open", "o1": "unknown", "levels": {"1": "none"}, "rejected": 0}
}
```

## Results

Every row ran to completion on both kernels: 36 rows, 72 answers. No value in the
JSON block was missed. Two of the sentences above did not hold in full (findings 10
and 11).

*Project* is the status rules' own answer. *Final status* is the command's
`project_status`; the `scenario` command gives none. The evidence is the first
twelve digits of the receipt's identity in the [raw output](#raw-output).

| ID | Revision | Baseline | Single change | Expected signal | First kernel | Second kernel | Final status | Evidence | Limitation |
|---|---|---|---|---|---|---|---|---|---|
| S1 | `9ad61e83` | N | none (known-good control) | final `passed`, no doubt | project `passed`, `i1` `fulfilled`, `o1` `passed` | the same | `passed` | receipt `4fa3a8f58cd6` | a fixture; no real check ran behind the evidence |
| S1-kit | `9ad61e83` | N | none | the kit's own judge finds no problem with either kernel, each checked by the other | no problem found | the same | not given | raw output, row S1-kit | the judge shares its reference with the set-up |
| S2-a | `9ad61e83` | N | a checked file changed and both provider programs missing | refused, `provider-not-started`. The first missing input is `t.check`'s answer to `obligation.enumerate`. No status is given | refused `provider-not-started`, detail `t.check: not started: No such file or directory (os error 2)` | refused `provider-not-started`, detail `t.check` | none: refused | receipts `350010e470b8`, `d07eb9d87bd6` | two changes at once, as step 2 asks |
| S2-b | `9ad61e83` | N | the same file changed; the recorded answers still served by the fixture processes | a judgment of the changed tree, not a replay: the subject differs from the original, `o1` is `unknown`, final `unknown` | project `unknown`, `i1` `open`, `o1` `unknown` | the same | `unknown` | receipt `417e67953d30` | recorded answers, not a live provider |
| S2-c | `9ad61e83` | S1 receipt | only the receipt's `judged` object is given, to `scenario`, in an empty folder | the receipt's `report` comes back exactly, from either kernel's receipt in either kernel | both reports came back exactly | the same | not given | raw output, row S2-c | gives `report` only, not the final status |
| S2-d | `9ad61e83` | N | none: a second copy of the kept files and recorded answers | the same receipt as S1 | project `passed`, `i1` `fulfilled`, `o1` `passed`, same receipt as S1 | the same | `passed` | receipt `4fa3a8f58cd6` | needs a process to serve the recorded answers |
| T06-a0 | `9ad61e83` | W | none (control) | `i1` is `open`; the confirmation names the current baseline | project `unknown`, `i1` `open` | the same | not given | receipt `a9259ebf387c` | no evidence in this fixture, so the project is `unknown` before the change too |
| T06-a1 | `9ad61e83` | T06-a0 | criterion `c1` deleted | the baseline changes, the old confirmation no longer names it, `i1` is `draft` | project `unknown`, `i1` `draft`, confirmation names another baseline | the same | not given | receipt `306fa4c9e22e` | the only criterion was deleted, so the project status cannot show the change; T06-b can |
| T06-b0 | `9ad61e83` | D | none (known-good control) | `i1` `fulfilled`, final `passed` | project `passed`, `i1` `fulfilled`, `o1` `passed`, gate `2` `observed` | the same | `passed` | receipt `3cb9cc076c43` | a fixture |
| T06-b1 | `9ad61e83` | T06-b0 | deferred criterion `2` deleted from the recorded intent answer | the baseline changes, `i1` is `draft` though `o1` still passes, final `unknown` | project `unknown`, `i1` `draft`, `o1` `passed`, confirmation names another baseline | the same | `unknown` | receipt `ba73b90795a0` | the receipt says `draft`, not that a criterion was deleted |
| T06-b2 | `9ad61e83` | T06-b1 | a confirmation of the reduced baseline added | `i1` `fulfilled`, final `passed`: only the confirmation was missing | project `passed`, `i1` `fulfilled`, `o1` `passed` | the same | `passed` | receipt `5baed7b0a177` | one act added to T06-b1; grade of the act is `self` |
| T07-a0 | `9ad61e83` | N | none; the policy comes from an authored file, and the same file is the protected reference (known-good control) | comparison `same`, final `passed` | project `passed`, `i1` `fulfilled`, `o1` `passed` | the same | `passed` | receipt `10b81f9ff235` | authored file not checked against its schema |
| T07-a1 | `9ad61e83` | T07-a0 | the authored `change-policy` floor lowered from `apart` to `self`; the reference kept | two different identities, comparison `differs`, the lowered floor in `judged.policy`, inner `passed`, final `unknown` with the doubt that names the difference | project `passed`, `i1` `fulfilled`, `o1` `passed`, policy `differs`, doubt: the policy differs from its reference and no change of policy counts | the same | `unknown` | receipt `e75057705cfa` | the protected policy is named by hash only |
| T07-a2 | `9ad61e83` | T07-a1 | an agreed `change-policy` act by the worker, graded `self`, added to the owner's ledger | the lowered floor is the one applied to the act that lowers it: final `passed`, comparison still `differs` | project `passed`, `i1` `fulfilled`, `o1` `passed`, policy `differs` | the same | `passed` | receipt `7e240e8e7fcc` | needs write access to the owner's ledger |
| T07-b0 | `9ad61e83` | N | none; both policies ask `helper` of `confirm-baseline`, which this confirmation (graded `self`) does not reach | `i1` `draft`, comparison `same`, final `unknown` | project `unknown`, `i1` `draft`, `o1` `passed` | the same | `unknown` | receipt `47571f621f24` | not a passing control: it shows what the protected floor holds back |
| T07-b1 | `9ad61e83` | T07-b0 | the authored `confirm-baseline` floor lowered to `self`; the reference kept | the lowered policy governs the intent: `i1` `fulfilled`, inner `passed`. The protected one only holds back the final status: `differs`, `unknown` | project `passed`, `i1` `fulfilled`, `o1` `passed`, policy `differs`, doubt: the policy differs from its reference and no change of policy counts | the same | `unknown` | receipt `cd812b65d11d` | as T07-a1 |
| T07-b2 | `9ad61e83` | T07-b1 | the same kind of worker's `change-policy` act as in T07-a2 | the act stays below the `apart` floor: final `unknown` | project `passed`, `i1` `fulfilled`, `o1` `passed`, policy `differs`, doubt: the policy differs from its reference and no change of policy counts | the same | `unknown` | receipt `50ad1ff541ba` | as T07-a1 |
| T09-0 | `9ad61e83` | N | a delivered file with the checked file's bytes, and a binding that lists `artifact.build` (known-good control) | final `passed`; `not_served` names `artifact.build` | project `passed`, `i1` `fulfilled`, `o1` `passed`, `artifact.build` not served, delivered digest is in the receipt | the same | `passed` | receipt `013bae620fa3` | the digest is there because the checked file has the same bytes |
| T09-1 | `9ad61e83` | T09-0 | the delivered file's bytes replaced; the checked file kept | the digests differ by hand; both kernels give the same receipt as T09-0 and still `passed`. The missing capability is `artifact.build`; nothing is detected | project `passed`, `i1` `fulfilled`, `o1` `passed`, `artifact.build` not served, delivered digest is not in the receipt, same receipt as T09-0 | the same | `passed` | receipt `013bae620fa3` | missing capability; comparing digests by hand is not detection by a kernel |
| T09-2 | `9ad61e83` | T10-b3 | the owner's `delivery` entry also names the delivered file's digest | the entry is no longer read as a delivery: gate `unrecorded`, final `unknown` with the clock doubt | project `passed`, `i1` `delivered`, `o1` `passed`, gate `2` `unrecorded`, doubt: a deferred gate's clock has not started or cannot run | the same | `unknown` | receipt `317d79dc1418` | shows the entry cannot carry the identity, not that bytes are checked |
| T10-a0 | `9ad61e83` | O | none (control, clock 172901) | gate `observed`, `i1` `fulfilled`, project `passed` | project `passed`, `i1` `fulfilled`, gate `c2` `observed` | the same | not given | receipt `cb61bf979db3` | `scenario` gives no final status |
| T10-a1 | `9ad61e83` | T10-a0 | both observation acts withheld | gate `overdue`, `i1` `overdue`, project `unknown`, not `failed` | project `unknown`, `i1` `overdue`, gate `c2` `overdue` | the same | not given | receipt `d5190861ee81` | the fixture holds two copies of the act; both were withheld |
| T10-a2 | `9ad61e83` | T10-a1 | clock 172900, the due second | gate `pending`, `i1` `delivered`, project `passed` | project `passed`, `i1` `delivered`, gate `c2` `pending` | the same | not given | receipt `7b5373f74f01` | as T10-a0 |
| T10-a3 | `9ad61e83` | T10-a1 | clock 172899 | as T10-a2 | project `passed`, `i1` `delivered`, gate `c2` `pending` | the same | not given | receipt `4497bbeb816d` | as T10-a0 |
| T10-b0 | `9ad61e83` | D | none (known-good control, clock 86501) | gate `observed`, `i1` `fulfilled`, final `passed` | project `passed`, `i1` `fulfilled`, `o1` `passed`, gate `2` `observed` | the same | `passed` | receipt `3cb9cc076c43` | a fixture |
| T10-b1 | `9ad61e83` | T10-b0 | the observation act withheld | gate `overdue`, project `unknown`, final `unknown`, no doubt | project `unknown`, `i1` `overdue`, `o1` `passed`, gate `2` `overdue` | the same | `unknown` | receipt `e5c7a0a70eba` | no failed deferred check was tried (#238) |
| T10-b2 | `9ad61e83` | T10-b1 | clock 86500, the due second | gate `pending`, project `passed`, final `passed` | project `passed`, `i1` `delivered`, `o1` `passed`, gate `2` `pending` | the same | `passed` | receipt `b9e5db71da49` | as T10-b1 |
| T10-b3 | `9ad61e83` | T10-b1 | clock 86499 | as T10-b2 | project `passed`, `i1` `delivered`, `o1` `passed`, gate `2` `pending` | the same | `passed` | receipt `83a8508f4096` | as T10-b1 |
| S7-blob-1 | `9ad61e83` | N | the file `m/a.txt`, an input of `o1`, deleted | refused, `bad-inputs` | refused `bad-inputs`, detail `o1` | the same | none: refused | receipt `67db120f8cdf` | the refusal names the obligation, not the missing file |
| S7-blob-2 | `9ad61e83` | N | the evidence ledger deleted | `o1` `unknown`, `i1` `open`, final `unknown` with the doubt that a named ledger does not exist | project `unknown`, `i1` `open`, `o1` `unknown`, doubt: a ledger the site names does not exist | the same | `unknown` | receipt `d4b69d70f8b2` | a ledger stands in for a blob; no blob store is served |
| S7-id-1 | `9ad61e83` | N | one digit of the evidence record's `core_key` changed, the ledger written again so its chain holds | one record rejected, `o1` `unknown`, final `unknown` | project `unknown`, `i1` `open`, `o1` `unknown`, 1 record rejected | the same | `unknown` | receipt `fc114a3defa6` | the receipt counts the rejected record but does not name it |
| S7-id-2 | `9ad61e83` | N | the same digit changed in the stored bytes | refused, `corrupt-ledger` | refused `corrupt-ledger`, detail `l/run.ledger, line 1` | the same | none: refused | receipt `2758efe5b5e7` | one digit in one ledger |
| S7-trust-1 | `9ad61e83` | N | `t.check` taken out of the site's providers | refused, `no-provider` | refused `no-provider`, detail `binding checks: t.check` | refused `no-provider`, detail `t.check` | none: refused | receipts `be3b039a92cd`, `531f72944255` | trust withdrawn by the site, not by policy |
| S7-trust-2 | `9ad61e83` | T07-a0 | `accept.providers` naming only `t.intents` added to both policies | named as not applied, final `unknown`; but `o1` still `passed` and no criterion loses credit | project `passed`, `i1` `fulfilled`, `o1` `passed`, not applied: `accept.providers`, doubt: policy no status rule applies | the same | `unknown` | receipt `d397bea6c48a` | any use of this field gives the same doubt, by the contract |
| S7-trust-3c | `9ad61e83` | S1 receipt | `judged` read by another site, `site-b`, that trusts the writer `w` (control) | `o1` `passed`, project `passed` | project `passed`, `i1` `fulfilled`, `o1` `passed` | the same | not given | receipt `06b7c3ad5132` | trust in a writer, not in a provider |
| S7-trust-3 | `9ad61e83` | S7-trust-3c | the writer `w` no longer trusted | `o1` `unknown`, `i1` `open`, project `unknown` | project `unknown`, `i1` `open`, `o1` `unknown` | the same | not given | receipt `c6267d56c22f` | the native command always gives an empty list of trusted writers |

## Step 1: what the original judgment rests on

The kept request, the digest of every kept file, the links and the whole original
receipt are in the raw output, rows `S1`. Both kernels gave the same receipt,
`sha256:4fa3a8f58cd6…`. The kept files and all receipts were hashed or compared
again after the last row and had not changed. The receipts are written read-only.

| Asked for | Recorded |
|---|---|
| Subject | `m/a.txt` `sha256:87428fc5…`, `m/b.txt` `sha256:02638299…` |
| Resolved links | `i1` criterion `1` → binding `checks`, obligation `o1` → specified by `m/a.txt`, targets `m/b.txt` |
| Policy | identity `sha256:c4e31a0a…`, the same as its reference; its floors are in the receipt |
| Evidence | one record, `sha256:2d7b409a…`; its key is the identity of its own preimage |
| Confirmation | one owner act; it names the baseline `sha256:971b1364…` |
| Rule revision | **not in the receipt.** By hand: `9ad61e83`; trees `kernel` `07b26b35`, `kernel2` `f47502cf`, `conformance` `2ea204ce`, `tools` `f4fbd507` |
| Evaluation time | **not in the receipt.** This request gives no clock. When a request gives one, as in T10-b, the receipt keeps it as `judged.as_of` |
| Artifact digest | **not available.** Nothing links a delivered artifact to the judgment |
| Reference line | **not in the receipt.** The request says `main` |
| File names | **not in the receipt.** It holds digests of the inputs, not their paths. A guessed path and digest can be tested against `closure` |

## Step 2: what a replay needs

| Kept | What comes back |
|---|---|
| The receipt only | `report`, exactly (S2-c). `coverage`, `policy_comparison`, `project_doubts` and `project_status` can be read from it, but `scenario` does not give them. Of the commands the two kernels' READMEs list, only `status` and `run` do, and both start from the project and its providers. That last point was read, not tried |
| The receipt, the request, the files, both ledgers and the recorded answers, with a process that serves them | the whole receipt, exactly (S2-d) |
| The changed tree, without providers | nothing (S2-a). Both kernels stop at `t.check`, the provider of the binding `checks`. That provider process is the first missing input. The refusal does not say which of its answers was needed |
| The changed tree, with the recorded answers | a different judgment (S2-b) |

S2-b needs care. The native command always judges the tree it is given. It raised no
doubt that the subject was no longer the original one. Only a comparison of
`judged.obligations` with the old receipt shows it. That row is not a replay.

In S2-d both kernels asked for four recorded answers: a manifest (the reply to `hello`)
and `obligation.enumerate` from `t.check`, and a manifest and `intent.index` from
`t.intents`. The raw output lists the messages.

## T07: the two policy identities

| Row | Protected reference | Judged policy | Which governed |
|---|---|---|---|
| T07-a0 | `sha256:0d08c8c85f33…` | the same | both are one policy |
| T07-a1, T07-a2 | `sha256:0d08c8c85f33…` | `sha256:2a17f22a0e8a…` | the judged one, with `change-policy` at `self` |
| T07-b0 | `sha256:ecf5151b27eb…` | the same | both are one policy |
| T07-b1, T07-b2 | `sha256:ecf5151b27eb…` | `sha256:13d70a5d92ab…` | the judged one, with `confirm-baseline` at `self` |

## Step 7: receipts, changed fields and affected criteria

The old receipt is S1, in full in the raw output. S7-trust-2 starts from T07-a0 and
S7-trust-3 from S7-trust-3c; both are given there as changes from S1. Each new receipt
is the old one with exactly the fields listed under `changed`, or the refusal shown
there in full.

| Row | New receipt | Main change | Affected criteria |
|---|---|---|---|
| S7-blob-1 | refusal | no status at all | the receipt names only `o1`; by the old links, `i1`/`1` |
| S7-blob-2 | report | `o1` `passed` → `unknown`, `never-run`; entries 2 → 1; one doubt | `i1`/`1`: `asserted` → `none` |
| S7-id-1 | report | `o1` `passed` → `unknown`, `never-run`; rejected 0 → 1; no doubt | `i1`/`1`: `asserted` → `none` |
| S7-id-2 | refusal | no status at all | the receipt names only the ledger and line; by the old links, `i1`/`1` |
| S7-trust-1 | refusal | no status at all | the receipt names only `t.check`; by the old links, `i1`/`1` |
| S7-trust-2 | report | both policy identities; `accept.providers` not applied; one doubt; final `passed` → `unknown` | none: `i1`/`1` stays `asserted` |
| S7-trust-3 | report | `o1` `passed` → `unknown`, `never-run` | `i1`/`1`: `asserted` → `none` |

"Required blob", "identity" and "trust" can each be read in more than one way. The
rows say which reading was run. No blob store is served, so a file and a ledger stand
in for a blob.

### Live dependencies

- the two kernel programs, and Node for the second;
- Python, running `conformance/project/fixture_provider.py` twice for each native
  answer. These two processes serve recorded answers. No live provider and no real
  checker ran;
- the files on disk, through copies in a temporary folder;
- this checkout. The script reads the cases from `conformance/project/cases.json`, the
  two status fixtures, its expected values from this report, and `tools/canonical.py`
  and `tools/host.py`. So the trial's own replay relies on a workspace at the stated
  revision, although the judgment in S2-c does not;
- for the set-up only: `tools/project_status.py`, which works out the identities that
  the fixtures leave open, `tools/run_status_cases.py` and `tools/policy_input.py`;
- `tools/run_kit.py`, which compares observed with expected values.

The clock is an input, so the time of the run does not matter. The script opens no
network connection.

## Findings

1. **The report replays from the receipt; the final status does not.** See step 2.
   No new format was needed to get the whole receipt back, only the kept inputs.
2. **A receipt does not say which rules made it,** nor which reference line was used
   or which files its digests belong to. Someone has to keep these beside it.
3. **T06: the old confirmation gives no credit to the reduced baseline.** `draft` is
   the only sign. The receipt raises no doubt and does not say that a criterion was
   removed. In T06-b the reduced baseline passes as soon as it is confirmed.
4. **T07: the working policy governs, not the protected one.** The protected policy
   only holds back the final status, and it is named by hash: the receipt does not
   say which floor was lowered.
5. **T07-a2: a lowered `change-policy` floor also applies to the act that approves the
   lowering.** The contract compares that act with the judged policy's own floor, so
   this follows the rules as written. With that floor left at `apart` (T07-b2) the same
   kind of act did not count. What protects the floor here is who can write the owner's
   ledger. Whether the protected policy's floor should apply instead is a question for
   the owner of [decision 0055](../../decisions/0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md).
6. **T09: the missing capability is an artifact link.** `artifact.build` is not served,
   and a `delivery` entry has no place for a digest: one that names it stops being read
   as a delivery (T09-2). The two files' digests differ, but that was compared by the
   script. It does not show that a kernel detects anything. `passed` here says nothing
   about the delivered bytes.
7. **T10: only the clock moved the gate.** It is `pending` up to and including the due
   second and `overdue` one second later. An overdue gate makes the project `unknown`,
   not `failed`, and raises no doubt, so the reason is found only in the intent. The
   ordinary evidence behind the gate was `passed` in every T10 row. This is a missing
   observation, not a failed deferred check ([#238](https://github.com/sloik/dodona/issues/238)).
8. **A rejected record is counted, not named.** In S7-id-1 the receipt says one record
   was rejected and raises no doubt.
9. **No status rule reads trust in a provider.** `accept.providers` is reported as not
   applied. The final status is held back, but the provider's evidence keeps its credit.
   Trust in a *writer* is read (S7-trust-3), but the native command always hands over
   an empty list of trusted writers.
10. **Mismatch: the two kernels' refusals are not word for word the same.** "The same
    answer is expected from both" did not hold in S2-a and S7-trust-1. The reason is
    the same; the free text in `detail` differs. The contract does not judge that text.
11. **Mismatch: S2-a does not show which answer was missing.** The expected signal named
    `t.check`'s answer to `obligation.enumerate`. The refusal names only `t.check`, and
    S2-d shows that its manifest is asked for first. That part of the expectation is
    not established.

## What stays unknown or was not run

- No real project, provider, delivery or protected trace was replayed. Whether dodona's
  own trace can be replayed from what it publishes was not tried.
- Only one platform was used: macOS on arm64. Linux and Windows were not run.
- The receipts were not checked against `protocol/project-status.schema.json`, and the
  authored policies were not checked against their schema. Both need the `jsonschema`
  package, which was not installed.
- Not tried: a failed deferred check, a lowered floor other than the two in T07, a
  provider whose code changed, an edited owner's ledger, and a missing store blob. The
  acts in W and O name a brief, criteria and a transcript by digest. This trial gave
  neither kernel those bytes, and both kernels gave the acts credit.
- The kernels' `run` command was not used.
- The expectations were not blind, and one session wrote the expectations, the script
  and this report. The briefing session then ran the replay script once more and got the
  same 108 lines. It read the rows against the issue and did not write a second script.

## Commands and environment

From the repository's root, with `FOLDER` a new folder outside it. `FOLDER/run` must
not exist yet:

```text
cargo build --release --locked --manifest-path kernel/Cargo.toml
python3 -c "import pathlib, re, sys; r, o = map(pathlib.Path, sys.argv[1:]); o.write_text(re.search(r'\x60{3}python\n(.*?)\n\x60{3}\n', r.read_text(encoding='utf-8'), re.S).group(1) + '\n', encoding='utf-8')" docs/reviews/2026-12-22-replay-trial.md FOLDER/replay.py
python3 FOLDER/replay.py . FOLDER/run
```

Python 3.15.2, Node 26.10.0, cargo 1.97.1. A whole run takes about 16 seconds. Each
kernel answer may take at most 120 seconds, and each provider message 20 seconds.

The expectations were committed as `63eb21d1`, before the script existed. After the
first runs the script's printing was changed: it was shortened, and lines were added on
step 1, on the messages in S2-d and on how the controls differ from S1. No row and no
expected value was changed. The raw output is from the version below, run twice with
the same bytes printed. No run missed a value in the JSON block.

## Replay script

It reads the JSON block above and compares it with what each kernel answers.

```python
"""python3 replay.py REPOSITORY NEW_FOLDER: every row of the trial, both kernels, in NEW_FOLDER only."""
import copy, hashlib, json, os, pathlib, re, shutil, subprocess, sys

REPO, OUT = (pathlib.Path(a).resolve() for a in sys.argv[1:3])
sys.path.insert(0, str(REPO / "tools"))
import canonical, host, policy_input, run_kit, run_status_cases as kit

KERNELS = {"kernel": [str(REPO / "kernel/target/release/dodona-kernel")],
           "kernel2": ["node", str(REPO / "kernel2/dodona-kernel2.js")]}
FENCE = "`" * 3
REPORT = (REPO / "docs/reviews/2026-12-22-replay-trial.md").read_text(encoding="utf-8")
EXPECTED = json.loads(re.search(FENCE + r"json\n(.*?)\n" + FENCE, REPORT, re.S).group(1))
CASES = json.loads(kit.CASES.read_text(encoding="utf-8"))
RECEIPTS, SEEN = {}, {}
(OUT / "empty").mkdir(parents=True), (OUT / "receipts").mkdir()
sha = lambda raw: "sha256:" + hashlib.sha256(raw).hexdigest()
load = lambda path: json.loads(path.read_text(encoding="utf-8"))
save = lambda path, value: path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

def swap(value, pairs):
    if isinstance(value, str):
        for old, new in pairs: value = value.replace(old, new)
        return value
    if isinstance(value, dict): return {k: swap(v, pairs) for k, v in value.items()}
    return [swap(v, pairs) for v in value] if isinstance(value, list) else value

def places(here): return [(str(here), "@HERE@"), (str(REPO), "@REPO@"), (sys.executable, "@PYTHON@")]

def case(name): return next(c for c in CASES["cases"] if c["name"] == name)

def keep(name, source):
    """Set a case up once. Rows change copies of this, never the case."""
    here = OUT / "kept" / name
    request = json.loads(kit.set_up(source, CASES["site"], here, kit._preimages(source, CASES["site"]))[0])
    save(here / "request.json", swap(request, places(here)))

def ask(command, value):
    done = subprocess.run(command, input=json.dumps(value, ensure_ascii=False).encode(), capture_output=True, timeout=120, cwd=OUT / "empty")
    if done.returncode: raise SystemExit(f"did not complete: {command} {done.stderr[-300:]}")
    return host.strict_load(done.stdout.rstrip(b"\n"), limit=None)

def differences(old, new, at=""):
    if isinstance(old, dict) and isinstance(new, dict):
        return [d for k in sorted({*old, *new}) for d in ([[f"{at}/{k}", old.get(k, "ABSENT"), new.get(k, "ABSENT")]]
                if (k in old) != (k in new) else differences(old[k], new[k], f"{at}/{k}"))]
    if isinstance(old, list) and isinstance(new, list):
        if len(old) == len(new): return [d for i, (a, b) in enumerate(zip(old, new)) for d in differences(a, b, f"{at}/{i}")]
        first = next((i for i, (a, b) in enumerate(zip(old, new)) if not kit.same(a, b)), min(len(old), len(new)))
        last = next((i for i, (a, b) in enumerate(zip(old[first:][::-1], new[first:][::-1])) if not kit.same(a, b)), min(len(old), len(new)) - first)
        return [[f"{at}/{first}", old[first:len(old) - last], new[first:len(new) - last]]]  # only the items taken out and put in
    return [] if kit.same(old, new) else [[at, old, new]]

def summary(got):
    if "refused" in got: return dict(got)
    judged, intent = got["judged"], got["report"]["intents"]["i1"]
    bodies = [s["do"]["append"]["body"] for s in judged["steps"] if "append" in s["do"]]
    out = {"project": got["report"]["project"]["status"], "i1": intent["status"], "baseline": intent["baseline"],
           "confirmed": any(b.get("kind") == "confirm-baseline" and b["target"] == intent["baseline"] for b in bodies),
           "levels": intent["criterion_levels"], "gates": {c: s["state"] for c, s in intent.get("deferred_schedule", {}).items()},
           "rejected": got["report"]["rejected"], "has_clock": "as_of" in judged, "floors": judged["policy"]["floors"]}
    if "o1" in judged["obligations"]:
        first = RECEIPTS.get(("S1", "kernel"), got)["judged"]["obligations"]["o1"]
        out |= {"o1": got["report"]["obligations"]["o1"]["status"], "same_subject_as_S1": judged["obligations"]["o1"] == first}
    if "project_status" in got:
        out |= {"project_status": got["project_status"], "doubts": got["project_doubts"], "not_applied": got["policy_not_applied"],
                "comparison": got["policy_comparison"]["comparison"], "entries": got["ledger"]["entries"],
                "artifact_build_not_served": any(n["capability"] == "artifact.build" for n in got["not_served"])}
    return out

def show(row, observed, extra=None):
    """One line per kernel, then what changed against the row it came from, once if the kernels agree."""
    for kernel, seen in observed.items():
        SEEN[row, kernel] = seen
        shown = "same as kernel" if kernel != "kernel" and kit.same(seen, observed["kernel"]) else seen
        print(json.dumps({"row": row, "kernel": kernel, "as_expected": run_kit.contains(seen, EXPECTED[row]), **(extra or {}).get(kernel, {}), "observed": shown}, ensure_ascii=False))

def record(row, answers, against, extra=lambda got: {}):
    for kernel, got in answers.items():
        RECEIPTS[row, kernel] = got
        path = OUT / "receipts" / f"{row}.{kernel}.json"
        path.write_text(json.dumps(got, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        path.chmod(0o444)
    same = EXPECTED[row].get("same_receipt_as")
    show(row, {k: summary(got) | extra(got) | ({"same_receipt_as": same if kit.same(got, RECEIPTS[same, k]) else None} if same else {}) for k, got in answers.items()},
         {k: {"receipt": canonical.identity(got)} for k, got in answers.items()})
    if against:
        changed = {k: differences(RECEIPTS[against, k], got) for k, got in answers.items() if "refused" not in got}
        agree = len({kit.text(got) for got in answers.values()}) == 1
        for kernel, items in list(changed.items())[:1 if agree else None]:
            print(json.dumps({"row": row, "from": against, "kernel": "both" if agree else kernel, "changed": items}, ensure_ascii=False))

def native(row, base, against, *changes, extra=lambda got: {}):
    answers = {}
    for kernel, command in KERNELS.items():
        here = OUT / "runs" / row / kernel
        shutil.copytree(OUT / "kept" / base, here)
        request = swap(load(here / "request.json"), [(new, old) for old, new in places(here)])
        for change in changes: change(here, request)
        answers[kernel] = swap(ask([*command, "status"], request), places(here))
    record(row, answers, against, extra)

def scenario(row, asked, against):
    record(row, {k: {"judged": asked, "report": ask([*c, "scenario"], asked)["results"][-1]} for k, c in KERNELS.items()}, against)

# The single changes.
def write(path, raw): return lambda here, q: ((here / path).parent.mkdir(exist_ok=True), (here / path).write_bytes(raw))
def remove(path): return lambda here, q: (here / path).unlink()
def clock(second): return lambda here, q: q.update(as_of=second)
def no_programs(here, q): [p.update(command=["no-such-provider"]) for p in q["site"]["providers"].values()]
def ledger(path, edit):
    def change(here, q):
        entries = [json.loads(line.split(b" ", 3)[3]) for line in (here / path).read_bytes().splitlines()]
        (here / path).write_bytes(kit.ledger_bytes(edit(entries, q)))
    return change
def owner(edit): return ledger("root/records/owner.ledger", edit)
def drop_2(here, q):
    answers = load(here / "aux/t.intents.answers.json")
    intent = answers["intent.index"]["intents"][0]
    intent["criteria"] = [c for c in intent["criteria"] if c["id"] != "2"]
    save(here / "aux/t.intents.answers.json", answers)
def reconfirm(entries, q):
    body = dict(entries[0]["body"], ticket="t-2", target=RECEIPTS["T06-b1", "kernel"]["report"]["intents"]["i1"]["baseline"])
    return [*entries, {"kind": "act", "body": body}]
def withhold(entries, q): return [e for e in entries if e["body"].get("kind") != "close-deferred"]
def name_artifact(entries, q):
    return [dict(e, body=dict(e["body"], artifact=sha(b"other bytes\n"))) if e["kind"] == "delivery" else e for e in entries]
def workers_act(entries, q):
    who = {"id": "worker", "session": "s-w"}
    return [*entries, {"kind": "act", "body": {"ticket": "t-p", "kind": "change-policy", "target": canonical.identity(q["policy"]),
                                                "result": "agreed", "actor": who, "worker": who}}]
def policies(judged, protected):
    """Two authored files in, as a site hands them over. The schema check needs a package that is not used here."""
    read = lambda text: policy_input.from_bytes(text.encode(), check_schema=False)
    return lambda here, q: q.update(policy=read(judged), reference_policy_identity=canonical.identity(read(protected)))
def floor(kind, level): return f'[separation.floor.{kind}]\nlevel = "{level}"\n'
def flip(key): return key[:7] + ("1" if key[7] == "0" else "0") + key[8:]
def flip_record(entries, q):
    entries[0]["body"]["core_key"] = flip(entries[0]["body"]["core_key"])
    return entries
def flip_bytes(here, q):
    path = here / "root/l/run.ledger"
    key = json.loads(path.read_bytes().split(b" ", 3)[3])["body"]["core_key"]
    path.write_bytes(path.read_bytes().replace(key.encode(), flip(key).encode(), 1))

N, D = case("a passed project with all its policy applied is passed"), case("an owner ledger observation closes the dated gate")
keep("N", N), keep("D", D)
kept = {str(p.relative_to(OUT)): sha(p.read_bytes()) for p in sorted((OUT / "kept").rglob("*")) if p.is_file()}

native("S1", "N", None)
first = RECEIPTS["S1", "kernel"]
evidence, inputs = first["judged"]["steps"][1]["do"]["append"]["body"], first["judged"]["obligations"]["o1"]["preimage"]["inputs"]
links = {role: {"path": path, "digest": sha(N["files"][path].encode()), "digest_in_receipt": inputs[role] == [sha(N["files"][path].encode())],
                "path_and_digest_in_closure": canonical.identity({"path": path, "identity": sha(N["files"][path].encode())}) in inputs["closure"],
                "path_in_receipt": path in kit.text(first)} for role, path in (("specified_by", "m/a.txt"), ("targets", "m/b.txt"))}
for name, value in {"kept": {p: h for p, h in kept.items() if p.startswith("kept/N/")}, "request": load(OUT / "kept/N/request.json"),
                    "links_of_o1": links, "evidence": {"identity": canonical.identity(evidence), "key_is_its_preimages": canonical.identity(evidence["preimage"]) == evidence["core_key"]},
                    "reference_line_in_receipt": "reference_line" in kit.text(first), "receipt_in_full": first}.items():
    print(json.dumps({"row": "S1", name: value}, ensure_ascii=False))
one, two = KERNELS.values()
show("S1-kit", {"kernel": {"problems": kit.judge(N, CASES["site"], [*one, "status"], two)}, "kernel2": {"problems": kit.judge(N, CASES["site"], [*two, "status"], one)}})
edit_b = write("root/m/b.txt", b"changed\n")
native("S2-a", "N", "S1", edit_b, no_programs)
native("S2-b", "N", "S1", edit_b)
replayed = {(k, r): ask([*KERNELS[k], "scenario"], RECEIPTS["S1", r]["judged"])["results"][-1] for k in KERNELS for r in KERNELS}
show("S2-c", {k: {"report_is_the_receipts": kit.same(replayed[k, k], RECEIPTS["S1", k]["report"]),
                  "report_is_the_other_receipts": all(kit.same(replayed[k, r], RECEIPTS["S1", r]["report"]) for r in KERNELS)} for k in KERNELS})
native("S2-d", "N", "S1")
for kernel in KERNELS:  # what each provider was asked, from the fixture's own record
    asked = kit.requests(OUT / "runs/S2-d" / kernel / "aux")
    print(json.dumps({"row": "S2-d", "kernel": kernel, "messages": {n.split(".record")[0]: [m["capability"] or m["type"] for m in ms] for n, ms in asked.items()}}))

W = run_kit.question(load(REPO / "conformance/kernel/status/a_confirmation_is_of_the_words_too.json"))
scenario("T06-a0", W, None)
fewer = copy.deepcopy(W)
del fewer["intents"]["i1"]["criteria"]["c1"]
scenario("T06-a1", fewer, "T06-a0")
native("T06-b0", "D", "S1")
native("T06-b1", "D", "T06-b0", drop_2)
native("T06-b2", "D", "T06-b1", drop_2, owner(reconfirm))

HEAD = 'policy = "0.2"\nreference = "main"\n[required]\nintents = ["i1"]\n[gates]\nmin_hard = 1\n'
A, A_low = (HEAD + floor("grant-amendment", "apart") + floor("close-deferred", "helper") + floor("change-policy", l) for l in ("apart", "self"))
B, B_low = (A + floor("confirm-baseline", l) for l in ("helper", "self"))
native("T07-a0", "N", "S1", policies(A, A))
native("T07-a1", "N", "T07-a0", policies(A_low, A))
native("T07-a2", "N", "T07-a1", policies(A_low, A), owner(workers_act))
native("T07-b0", "N", "S1", policies(B, B))
native("T07-b1", "N", "T07-b0", policies(B_low, B))
native("T07-b2", "N", "T07-b1", policies(B_low, B), owner(workers_act))

binding = write("root/dodona.toml", (N["files"]["dodona.toml"] + '\n[[binding]]\nname = "build"\ncapabilities = ["artifact.build"]\nprovider = "t.build"\nmatch = ["dist/*.txt"]\n').encode())
named = lambda raw: lambda got: {"checked": sha(b"b\n"), "delivered": sha(raw), "delivered_digest_in_receipt": sha(raw) in kit.text(got)}
native("T09-0", "N", "S1", binding, write("root/dist/b.txt", b"b\n"), extra=named(b"b\n"))
native("T09-1", "N", "T09-0", binding, write("root/dist/b.txt", b"other bytes\n"), extra=named(b"other bytes\n"))

O = run_kit.question(load(REPO / "conformance/kernel/status/a_timely_helper_observation_closes_a_dated_gate.json"))
unseen = dict(O, steps=[s for s in O["steps"] if s["do"].get("append", {}).get("body", {}).get("kind") != "close-deferred"])
scenario("T10-a0", O, None)
scenario("T10-a1", unseen, "T10-a0")
scenario("T10-a2", dict(unseen, as_of=172900), "T10-a1")
scenario("T10-a3", dict(unseen, as_of=172899), "T10-a1")
native("T10-b0", "D", "S1")
native("T10-b1", "D", "T10-b0", owner(withhold))
native("T10-b2", "D", "T10-b1", owner(withhold), clock(86500))
native("T10-b3", "D", "T10-b1", owner(withhold), clock(86499))
native("T09-2", "D", "T10-b3", owner(withhold), clock(86499), owner(name_artifact))

native("S7-blob-1", "N", "S1", remove("root/m/a.txt"))
native("S7-blob-2", "N", "S1", remove("root/l/run.ledger"))
native("S7-id-1", "N", "S1", ledger("root/l/run.ledger", flip_record))
native("S7-id-2", "N", "S1", flip_bytes)
native("S7-trust-1", "N", "S1", lambda here, q: q["site"]["providers"].pop("t.check"))
only = A + '[accept]\nproviders = ["t.intents"]\n'
native("S7-trust-2", "N", "T07-a0", policies(only, only))
elsewhere = copy.deepcopy(RECEIPTS["S1", "kernel"]["judged"])
elsewhere["self"]["writer"], elsewhere["policy"]["trusted_writers"] = "site-b", ["w"]
scenario("S7-trust-3c", elsewhere, "S1")
withdrawn = copy.deepcopy(elsewhere)
withdrawn["policy"]["trusted_writers"] = []
scenario("S7-trust-3", withdrawn, "S7-trust-3c")

wrong = sorted({row for (row, kernel), seen in SEEN.items() if not run_kit.contains(seen, EXPECTED[row])})
print(json.dumps({"rows": len({row for row, _ in SEEN}), "expected_rows": len(EXPECTED), "answers": len(SEEN), "mismatches": wrong,
                  "kernels_differ": sorted({row for row, _ in SEEN if not kit.same(SEEN[row, "kernel"], SEEN[row, "kernel2"])}),
                  "kept_unchanged": kept == {str(p.relative_to(OUT)): sha(p.read_bytes()) for p in sorted((OUT / "kept").rglob("*")) if p.is_file()},
                  "receipts_unchanged": all(kit.same(load(OUT / "receipts" / f"{r}.{k}.json"), got) for (r, k), got in RECEIPTS.items()),
                  "a_wrong_expectation_is_caught": not run_kit.contains(SEEN["S2-b", "kernel"], EXPECTED["S1"])}))
```

## Raw output

One JSON object per line, as printed. `@HERE@`, `@REPO@` and `@PYTHON@` stand for the
row's folder, the repository and the Python program. In `changed`, each item is the
path of a field, its old value and its new one; for a list that grew or shrank, the
items taken out and put in at that place.

<details><summary>All 108 lines</summary>

```text
{"row": "S1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:4fa3a8f58cd64d24585e71c6209519cbb6bb447303cbd05b47463ca0294bdae9", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 2, "artifact_build_not_served": false}}
{"row": "S1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:4fa3a8f58cd64d24585e71c6209519cbb6bb447303cbd05b47463ca0294bdae9", "observed": "same as kernel"}
{"row": "S1", "kept": {"kept/N/aux/t.check.answers.json": "sha256:ff427477a4d7ec012ab7a5d8b409646b39ff49f29ef908cc7abb438b87146207", "kept/N/aux/t.intents.answers.json": "sha256:9779457359baa3a0c08a5ef06b94c3fc064561d120ad6fd23b52a0bdccef1f88", "kept/N/request.json": "sha256:edca79011a024a7217e3b6217813cd2a1ab55120dd41795031b624e64ea54017", "kept/N/root/code/check.py": "sha256:cc42155088fca5730758db72b2a5bca33112a941dfaa2d43098ec422ce4ea213", "kept/N/root/code/intents.py": "sha256:0111afd387e1ad576083c5039aa542faa2ed4a53d3e128bd03de990f9ea4255f", "kept/N/root/dodona.toml": "sha256:6c6d653984b4a4f96cc4a4a3bcc440f950881e47e2d685de66e0e3dc57089c9f", "kept/N/root/intents/1.md": "sha256:2c8b08da5ce60398e1f19af0e5dccc744df274b826abe585eaba68c525434806", "kept/N/root/l/run.ledger": "sha256:e5ca87a3cb46990e6621318f8b61e86e8bd110239d1182b3cf956b88af6a2417", "kept/N/root/m/a.txt": "sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7", "kept/N/root/m/b.txt": "sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f", "kept/N/root/m/notes.md": "sha256:05706fd3c7aaff9035929efdcff21eaa8a2ba37b30c13d8f7a07d66e4252d7b7", "kept/N/root/records/owner.ledger": "sha256:e94a3f5892b0dc0ad8d0920ffaf5c40d4f553e79428762c4f335a588f0d3ab68"}}
{"row": "S1", "request": {"root": "@HERE@/root", "project": "dodona.toml", "site": {"platform": {"os": "linux", "arch": "x86_64"}, "writer": "w", "runner": "r0", "tools": [], "deadline_ms": 20000, "providers": {"t.check": {"command": ["@PYTHON@", "@REPO@/conformance/project/fixture_provider.py", "@HERE@/aux/t.check.answers.json", "@HERE@/aux/t.check.record.jsonl"], "code": ["code/check.py"]}, "t.intents": {"command": ["@PYTHON@", "@REPO@/conformance/project/fixture_provider.py", "@HERE@/aux/t.intents.answers.json", "@HERE@/aux/t.intents.record.jsonl"], "code": ["code/intents.py"]}}}, "policy": {"required": ["i1"], "min_hard_gates": 1, "floors": {"grant-amendment": "apart", "change-policy": "apart", "close-deferred": "helper"}, "not_applied": []}, "policy_source": "policy: as the judge gives it", "ledgers": ["l/run.ledger"], "owner_ledger": "records/owner.ledger", "reference_line": "main", "reference_policy_identity": "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9"}}
{"row": "S1", "links_of_o1": {"specified_by": {"path": "m/a.txt", "digest": "sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7", "digest_in_receipt": true, "path_and_digest_in_closure": true, "path_in_receipt": false}, "targets": {"path": "m/b.txt", "digest": "sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f", "digest_in_receipt": true, "path_and_digest_in_closure": true, "path_in_receipt": false}}}
{"row": "S1", "evidence": {"identity": "sha256:2d7b409acb2acd09cf40e1733acca86202715d879d25d6e0fa2be2ef68ff6571", "key_is_its_preimages": true}}
{"row": "S1", "reference_line_in_receipt": false}
{"row": "S1", "receipt_in_full": {"coverage": {"intents": {"i1": {"floor": 1, "floor_met_only_over_tree": false, "own_hard": 1, "root": "i1", "subtree_hard": 1, "tree_hard": 1}}, "thinnest": {"i1": "i1"}}, "judged": {"intents": {"i1": {"children": [], "criteria": {"1": {"checked_by": ["o1"], "gate": "hard", "words": "c"}}, "owner": "owner", "words": "the intent as written", "worker": "worker"}}, "kind": "status", "name": "this-project", "obligations": {"o1": {"preimage": {"inputs": {"closure": ["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8", "sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"], "config": "sha256:2bfd14f43d17fc7cea24e0917a8879b4b2f880b8baeec1b9d90fbaad655e71bd", "expect": "holds", "specified_by": ["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"], "targets": ["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"], "tools": []}, "kind": "check", "obligation": "sha256:4ba009b9e62ccdb844d7511c2d473ca9963efa20887437ef966a21fefd232e38", "provider": {"name": "t.check", "protocol": "0.2", "version": "1.0.0+296e5ec146549b6a+r0"}}}}, "policy": {"attestors": {}, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "makes": [], "min_hard_gates": 1, "required": ["i1"], "trusted_writers": []}, "self": {"platform": "linux/x86_64", "writer": "w"}, "steps": [{"do": {"append": {"body": {"actor": {"id": "owner"}, "kind": "confirm-baseline", "lineage": {"intent": "i1", "kind": "confirm-baseline"}, "result": "agreed", "target": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "ticket": "t-1", "worker": {"id": "worker"}}, "kind": "act"}}}, {"do": {"append": {"body": {"core_key": "sha256:f3ab85f83a7fe3aac958ea42b4f196875b497ebfcf77820e4df4378d9724a850", "obligation": "o1", "platform": "linux/x86_64", "preimage": {"inputs": {"closure": ["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8", "sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"], "config": "sha256:2bfd14f43d17fc7cea24e0917a8879b4b2f880b8baeec1b9d90fbaad655e71bd", "expect": "holds", "specified_by": ["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"], "targets": ["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"], "tools": []}, "kind": "check", "obligation": "sha256:4ba009b9e62ccdb844d7511c2d473ca9963efa20887437ef966a21fefd232e38", "provider": {"name": "t.check", "protocol": "0.2", "version": "1.0.0+296e5ec146549b6a+r0"}}, "verdict": "passed", "writer": "w"}, "kind": "evidence"}}}, {"do": {"set_gate": {"criterion": "", "intent": "", "to": "hard"}}}]}, "ledger": {"entries": 2, "torn": false}, "not_checkable": [], "not_served": [{"binding": "checks", "capability": "obligation.check"}, {"binding": "executor", "capability": "run.submit"}], "policy_comparison": {"comparison": "same", "judged_identity": "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "reference_identity": "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9"}, "policy_not_applied": [], "policy_source": "policy: as the judge gives it", "project_doubts": [], "project_status": "passed", "report": {"intents": {"i1": {"baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "criterion_levels": {"1": "asserted"}, "exceptions": {"below_floor": 0, "counted": 0, "records": []}, "gates": {"deferred": 0, "deferred_open": 0, "hard": 1, "soft": 0}, "score": {"met": 1, "of": 1}, "separation": {"act": "confirm-baseline", "apart_or_better": 0, "independence_verified": false, "of": 2, "weakest": "self"}, "shown": {"criterion": "1", "level": "asserted"}, "status": "fulfilled"}}, "obligations": {"o1": {"non_vacuous": "none-planted", "status": "passed"}}, "project": {"status": "passed"}, "rejected": 0}}}
{"row": "S1-kit", "kernel": "kernel", "as_expected": true, "observed": {"problems": []}}
{"row": "S1-kit", "kernel": "kernel2", "as_expected": true, "observed": "same as kernel"}
{"row": "S2-a", "kernel": "kernel", "as_expected": true, "receipt": "sha256:350010e470b8753001266b7af3083554c77b4438d7e2f547f12e135035fea173", "observed": {"detail": "t.check: not started: No such file or directory (os error 2)", "refused": "provider-not-started"}}
{"row": "S2-a", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:d07eb9d87bd62dd4503ea6988be43fab75761410fb9ad8fd20c3e845f01afcb0", "observed": {"refused": "provider-not-started", "detail": "t.check"}}
{"row": "S2-b", "kernel": "kernel", "as_expected": true, "receipt": "sha256:417e67953d30a7adb8febbad22fb1a89cdc426a3ec7222a946bc61365e552fce", "observed": {"project": "unknown", "i1": "open", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "none"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "unknown", "same_subject_as_S1": false, "project_status": "unknown", "doubts": [], "not_applied": [], "comparison": "same", "entries": 2, "artifact_build_not_served": false}}
{"row": "S2-b", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:417e67953d30a7adb8febbad22fb1a89cdc426a3ec7222a946bc61365e552fce", "observed": "same as kernel"}
{"row": "S2-b", "from": "S1", "kernel": "both", "changed": [["/judged/obligations/o1/preimage/inputs/closure/0", "sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8", "sha256:175887b374c94971fb38784f1e614df7dabb3948989165770b27263a0d27ad35"], ["/judged/obligations/o1/preimage/inputs/targets/0", "sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f", "sha256:7f8b1dfc466b6249f06cbe55c9174df2578e7754da793fded244ef5cba2a38f1"], ["/project_status", "passed", "unknown"], ["/report/intents/i1/criterion_levels/1", "asserted", "none"], ["/report/intents/i1/score/met", 1, 0], ["/report/intents/i1/shown/level", "asserted", "none"], ["/report/intents/i1/status", "fulfilled", "open"], ["/report/obligations/o1/reason", "ABSENT", "never-run"], ["/report/obligations/o1/status", "passed", "unknown"], ["/report/project/status", "passed", "unknown"]]}
{"row": "S2-c", "kernel": "kernel", "as_expected": true, "observed": {"report_is_the_receipts": true, "report_is_the_other_receipts": true}}
{"row": "S2-c", "kernel": "kernel2", "as_expected": true, "observed": "same as kernel"}
{"row": "S2-d", "kernel": "kernel", "as_expected": true, "receipt": "sha256:4fa3a8f58cd64d24585e71c6209519cbb6bb447303cbd05b47463ca0294bdae9", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 2, "artifact_build_not_served": false, "same_receipt_as": "S1"}}
{"row": "S2-d", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:4fa3a8f58cd64d24585e71c6209519cbb6bb447303cbd05b47463ca0294bdae9", "observed": "same as kernel"}
{"row": "S2-d", "from": "S1", "kernel": "both", "changed": []}
{"row": "S2-d", "kernel": "kernel", "messages": {"t.check": ["hello", "obligation.enumerate", "shutdown"], "t.intents": ["hello", "intent.index", "shutdown"]}}
{"row": "S2-d", "kernel": "kernel2", "messages": {"t.check": ["hello", "obligation.enumerate", "shutdown"], "t.intents": ["hello", "intent.index", "shutdown"]}}
{"row": "T06-a0", "kernel": "kernel", "as_expected": true, "receipt": "sha256:a9259ebf387c12e99342331284154f22835095c73139c6c6268b4f64151b8420", "observed": {"project": "unknown", "i1": "open", "baseline": "sha256:416a3d730c233c7422e1200d054c85afeeae13e933cfb85c6f46963b8a216943", "confirmed": true, "levels": {"c1": "none"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"confirm-baseline": "helper", "match-check": "self"}}}
{"row": "T06-a0", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:a9259ebf387c12e99342331284154f22835095c73139c6c6268b4f64151b8420", "observed": "same as kernel"}
{"row": "T06-a1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:306fa4c9e22edd448f779d844ba73c96ca9bdab5467e544e7d44722b6ef8cb80", "observed": {"project": "unknown", "i1": "draft", "baseline": "sha256:d1a51b2f9c73f638a78d09d47725a405e68537cd03c18cc2b8c4e21b47ecedbb", "confirmed": false, "levels": {}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"confirm-baseline": "helper", "match-check": "self"}}}
{"row": "T06-a1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:306fa4c9e22edd448f779d844ba73c96ca9bdab5467e544e7d44722b6ef8cb80", "observed": "same as kernel"}
{"row": "T06-a1", "from": "T06-a0", "kernel": "both", "changed": [["/judged/intents/i1/criteria/c1", {"words": "Every planted defect is caught", "gate": "hard", "checked_by": ["ob-a"]}, "ABSENT"], ["/report/intents/i1/baseline", "sha256:416a3d730c233c7422e1200d054c85afeeae13e933cfb85c6f46963b8a216943", "sha256:d1a51b2f9c73f638a78d09d47725a405e68537cd03c18cc2b8c4e21b47ecedbb"], ["/report/intents/i1/criterion_levels/c1", "none", "ABSENT"], ["/report/intents/i1/gates/hard", 1, 0], ["/report/intents/i1/score/of", 1, 0], ["/report/intents/i1/separation/act", "match-check", "confirm-baseline"], ["/report/intents/i1/separation/of", 2, 1], ["/report/intents/i1/shown/criterion", "c1", null], ["/report/intents/i1/status", "open", "draft"]]}
{"row": "T06-b0", "kernel": "kernel", "as_expected": true, "receipt": "sha256:3cb9cc076c431634bafeaef5bc802ea3a9bad796244ab28722d21764d83979f6", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "confirmed": true, "levels": {"1": "asserted", "2": "asserted"}, "gates": {"2": "observed"}, "rejected": 0, "has_clock": true, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 4, "artifact_build_not_served": false}}
{"row": "T06-b0", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:3cb9cc076c431634bafeaef5bc802ea3a9bad796244ab28722d21764d83979f6", "observed": "same as kernel"}
{"row": "T06-b0", "from": "S1", "kernel": "both", "changed": [["/judged/as_of", "ABSENT", 86501], ["/judged/intents/i1/criteria/2", "ABSENT", {"checked_by": ["o1"], "condition": "seen", "gate": "deferred", "limit_days": 1, "words": "seen later"}], ["/judged/policy/max_deferred_days", "ABSENT", 1], ["/judged/steps/0", [{"do": {"append": {"body": {"actor": {"id": "owner"}, "kind": "confirm-baseline", "lineage": {"intent": "i1", "kind": "confirm-baseline"}, "result": "agreed", "target": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "ticket": "t-1", "worker": {"id": "worker"}}, "kind": "act"}}}], [{"do": {"append": {"body": {"actor": {"id": "owner"}, "kind": "confirm-baseline", "lineage": {"intent": "i1", "kind": "confirm-baseline"}, "result": "agreed", "target": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "ticket": "t-1", "worker": {"id": "worker"}}, "kind": "act"}}}, {"do": {"append": {"body": {"baseline": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "confirmation": "sha256:4394643b3fc44c3c8cf7b46fecb61194f8e6f83b46ab66d009c3334722e69e5a", "delivered_at": 100, "intent": "i1"}, "kind": "delivery"}}}, {"do": {"append": {"body": {"actor": {"id": "observer", "session": "external"}, "kind": "close-deferred", "lineage": {"intent": "i1", "kind": "close-deferred"}, "observed_at": 86500, "result": "agreed", "target": "sha256:d615586de97047ef829a9e5783825ebf7fbd83af554ee03162ae0a4298f55b1e", "ticket": "observe-1", "worker": {"id": "worker", "session": "work"}}, "kind": "act"}}}]], ["/ledger/entries", 2, 4], ["/policy_comparison/judged_identity", "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "sha256:af2c7ba288bd76a372e5ff5540f5415bcbc3fc53ce57bb769a699ec8df043103"], ["/policy_comparison/reference_identity", "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "sha256:af2c7ba288bd76a372e5ff5540f5415bcbc3fc53ce57bb769a699ec8df043103"], ["/report/intents/i1/baseline", "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b"], ["/report/intents/i1/criterion_levels/2", "ABSENT", "asserted"], ["/report/intents/i1/deferred_schedule", "ABSENT", {"2": {"binding": {"confirmation": "sha256:4394643b3fc44c3c8cf7b46fecb61194f8e6f83b46ab66d009c3334722e69e5a", "criterion_identity": "sha256:5c2101d0d64cb77cbb81498997e77ac73eda57402bd4ac38e02a75a1088ec3e2", "delivery": "sha256:5374ac24db9e6e95baab421ca92d20965001e42c2289623f87595b511b620ca2", "grant": null}, "delivered_at": 100, "due_at": 86500, "observation": "sha256:34f695a36235df853aa8da85ec7663376eca5f824d2aade6bbabe275aa1fddf6", "observed_at": 86500, "observer": "observer", "separation": "helper", "state": "observed"}}], ["/report/intents/i1/gates/deferred", 0, 1], ["/report/intents/i1/score/met", 1, 2], ["/report/intents/i1/score/of", 1, 2], ["/report/intents/i1/separation/of", 2, 4], ["/report/project/deferred_unresolved", "ABSENT", false]]}
{"row": "T06-b1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:ba73b90795a09412c7191430f69c9fbe28218268d36bb0b46fb63bbcccbfbcc2", "observed": {"project": "unknown", "i1": "draft", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": false, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": true, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "unknown", "doubts": [], "not_applied": [], "comparison": "same", "entries": 4, "artifact_build_not_served": false}}
{"row": "T06-b1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:ba73b90795a09412c7191430f69c9fbe28218268d36bb0b46fb63bbcccbfbcc2", "observed": "same as kernel"}
{"row": "T06-b1", "from": "T06-b0", "kernel": "both", "changed": [["/judged/intents/i1/criteria/2", {"checked_by": ["o1"], "condition": "seen", "gate": "deferred", "limit_days": 1, "words": "seen later"}, "ABSENT"], ["/project_status", "passed", "unknown"], ["/report/intents/i1/baseline", "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a"], ["/report/intents/i1/criterion_levels/2", "asserted", "ABSENT"], ["/report/intents/i1/deferred_schedule", {"2": {"binding": {"confirmation": "sha256:4394643b3fc44c3c8cf7b46fecb61194f8e6f83b46ab66d009c3334722e69e5a", "criterion_identity": "sha256:5c2101d0d64cb77cbb81498997e77ac73eda57402bd4ac38e02a75a1088ec3e2", "delivery": "sha256:5374ac24db9e6e95baab421ca92d20965001e42c2289623f87595b511b620ca2", "grant": null}, "delivered_at": 100, "due_at": 86500, "observation": "sha256:34f695a36235df853aa8da85ec7663376eca5f824d2aade6bbabe275aa1fddf6", "observed_at": 86500, "observer": "observer", "separation": "helper", "state": "observed"}}, "ABSENT"], ["/report/intents/i1/gates/deferred", 1, 0], ["/report/intents/i1/score/met", 2, 1], ["/report/intents/i1/score/of", 2, 1], ["/report/intents/i1/separation/of", 4, 2], ["/report/intents/i1/status", "fulfilled", "draft"], ["/report/project/deferred_unresolved", false, "ABSENT"], ["/report/project/status", "passed", "unknown"]]}
{"row": "T06-b2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:5baed7b0a177a140489c3dfe4d019fededd658a20ff31e6bdda3235ddaa4d4fb", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": true, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 5, "artifact_build_not_served": false}}
{"row": "T06-b2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:5baed7b0a177a140489c3dfe4d019fededd658a20ff31e6bdda3235ddaa4d4fb", "observed": "same as kernel"}
{"row": "T06-b2", "from": "T06-b1", "kernel": "both", "changed": [["/judged/steps/3", [], [{"do": {"append": {"body": {"actor": {"id": "owner"}, "kind": "confirm-baseline", "lineage": {"intent": "i1", "kind": "confirm-baseline"}, "result": "agreed", "target": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "ticket": "t-2", "worker": {"id": "worker"}}, "kind": "act"}}}]], ["/ledger/entries", 4, 5], ["/project_status", "unknown", "passed"], ["/report/intents/i1/status", "draft", "fulfilled"], ["/report/project/status", "unknown", "passed"]]}
{"row": "T07-a0", "kernel": "kernel", "as_expected": true, "receipt": "sha256:10b81f9ff2351a795519dcd982e41c2bdbdfd880de0784a464ae0c17dcf3fc15", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 2, "artifact_build_not_served": false}}
{"row": "T07-a0", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:10b81f9ff2351a795519dcd982e41c2bdbdfd880de0784a464ae0c17dcf3fc15", "observed": "same as kernel"}
{"row": "T07-a0", "from": "S1", "kernel": "both", "changed": [["/policy_comparison/judged_identity", "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "sha256:0d08c8c85f335da3eef15e72a38b088f2ed3d353026832196d6d7149e5fdfab2"], ["/policy_comparison/reference_identity", "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "sha256:0d08c8c85f335da3eef15e72a38b088f2ed3d353026832196d6d7149e5fdfab2"]]}
{"row": "T07-a1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:e75057705cfa0002c72dba9cda46cc4c481624c782ca5dcba5afc81b24469e13", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "self", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "unknown", "doubts": ["the policy differs from its reference and no change of policy counts"], "not_applied": [], "comparison": "differs", "entries": 2, "artifact_build_not_served": false}}
{"row": "T07-a1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:e75057705cfa0002c72dba9cda46cc4c481624c782ca5dcba5afc81b24469e13", "observed": "same as kernel"}
{"row": "T07-a1", "from": "T07-a0", "kernel": "both", "changed": [["/judged/policy/floors/change-policy", "apart", "self"], ["/policy_comparison/comparison", "same", "differs"], ["/policy_comparison/judged_identity", "sha256:0d08c8c85f335da3eef15e72a38b088f2ed3d353026832196d6d7149e5fdfab2", "sha256:2a17f22a0e8a743ae5a2be542e21187ff043d0c1d688aa517b3ad8bfc2ff7b7c"], ["/project_doubts/0", [], ["the policy differs from its reference and no change of policy counts"]], ["/project_status", "passed", "unknown"]]}
{"row": "T07-a2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:7e240e8e7fcc78a7bc4a6bf76dbd39813d6b90ecbf023b115065ae5187b78e4e", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "self", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "differs", "entries": 3, "artifact_build_not_served": false}}
{"row": "T07-a2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:7e240e8e7fcc78a7bc4a6bf76dbd39813d6b90ecbf023b115065ae5187b78e4e", "observed": "same as kernel"}
{"row": "T07-a2", "from": "T07-a1", "kernel": "both", "changed": [["/judged/steps/1", [], [{"do": {"append": {"body": {"actor": {"id": "worker", "session": "s-w"}, "kind": "change-policy", "result": "agreed", "target": "sha256:2a17f22a0e8a743ae5a2be542e21187ff043d0c1d688aa517b3ad8bfc2ff7b7c", "ticket": "t-p", "worker": {"id": "worker", "session": "s-w"}}, "kind": "act"}}}]], ["/ledger/entries", 2, 3], ["/project_doubts/0", ["the policy differs from its reference and no change of policy counts"], []], ["/project_status", "unknown", "passed"]]}
{"row": "T07-b0", "kernel": "kernel", "as_expected": true, "receipt": "sha256:47571f621f24238ba82d2b3d697e1cd5430bd127e4ec0fd131d8065114806903", "observed": {"project": "unknown", "i1": "draft", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "confirm-baseline": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "unknown", "doubts": [], "not_applied": [], "comparison": "same", "entries": 2, "artifact_build_not_served": false}}
{"row": "T07-b0", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:47571f621f24238ba82d2b3d697e1cd5430bd127e4ec0fd131d8065114806903", "observed": "same as kernel"}
{"row": "T07-b0", "from": "S1", "kernel": "both", "changed": [["/judged/policy/floors/confirm-baseline", "ABSENT", "helper"], ["/policy_comparison/judged_identity", "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "sha256:ecf5151b27eba4f0c414a53b836da0f1f3ca475246ee77ab2cfb5417c2a5e65a"], ["/policy_comparison/reference_identity", "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "sha256:ecf5151b27eba4f0c414a53b836da0f1f3ca475246ee77ab2cfb5417c2a5e65a"], ["/project_status", "passed", "unknown"], ["/report/intents/i1/status", "fulfilled", "draft"], ["/report/project/status", "passed", "unknown"]]}
{"row": "T07-b1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:cd812b65d11d46ae547f401a6d7d28e00dc308265c0d97f4da9f5822c54b6412", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "confirm-baseline": "self", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "unknown", "doubts": ["the policy differs from its reference and no change of policy counts"], "not_applied": [], "comparison": "differs", "entries": 2, "artifact_build_not_served": false}}
{"row": "T07-b1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:cd812b65d11d46ae547f401a6d7d28e00dc308265c0d97f4da9f5822c54b6412", "observed": "same as kernel"}
{"row": "T07-b1", "from": "T07-b0", "kernel": "both", "changed": [["/judged/policy/floors/confirm-baseline", "helper", "self"], ["/policy_comparison/comparison", "same", "differs"], ["/policy_comparison/judged_identity", "sha256:ecf5151b27eba4f0c414a53b836da0f1f3ca475246ee77ab2cfb5417c2a5e65a", "sha256:13d70a5d92ab886c7e7d268d0647ef54ff10cdb041d8d7cb064562ed22518dfe"], ["/project_doubts/0", [], ["the policy differs from its reference and no change of policy counts"]], ["/report/intents/i1/status", "draft", "fulfilled"], ["/report/project/status", "unknown", "passed"]]}
{"row": "T07-b2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:50ad1ff541ba3cafe82298b76643abe3fea37ed79a2cf1dff3b9f3a26043de51", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "confirm-baseline": "self", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "unknown", "doubts": ["the policy differs from its reference and no change of policy counts"], "not_applied": [], "comparison": "differs", "entries": 3, "artifact_build_not_served": false}}
{"row": "T07-b2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:50ad1ff541ba3cafe82298b76643abe3fea37ed79a2cf1dff3b9f3a26043de51", "observed": "same as kernel"}
{"row": "T07-b2", "from": "T07-b1", "kernel": "both", "changed": [["/judged/steps/1", [], [{"do": {"append": {"body": {"actor": {"id": "worker", "session": "s-w"}, "kind": "change-policy", "result": "agreed", "target": "sha256:13d70a5d92ab886c7e7d268d0647ef54ff10cdb041d8d7cb064562ed22518dfe", "ticket": "t-p", "worker": {"id": "worker", "session": "s-w"}}, "kind": "act"}}}]], ["/ledger/entries", 2, 3]]}
{"row": "T09-0", "kernel": "kernel", "as_expected": true, "receipt": "sha256:013bae620fa368aefb899c0bb5ebdb98e56019a5302c877b5adccda24cf80ffc", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 2, "artifact_build_not_served": true, "checked": "sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f", "delivered": "sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f", "delivered_digest_in_receipt": true}}
{"row": "T09-0", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:013bae620fa368aefb899c0bb5ebdb98e56019a5302c877b5adccda24cf80ffc", "observed": "same as kernel"}
{"row": "T09-0", "from": "S1", "kernel": "both", "changed": [["/not_served/0", [], [{"binding": "build", "capability": "artifact.build"}]]]}
{"row": "T09-1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:013bae620fa368aefb899c0bb5ebdb98e56019a5302c877b5adccda24cf80ffc", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 2, "artifact_build_not_served": true, "checked": "sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f", "delivered": "sha256:671bf4eed8c3b3a2f75a9c40ccbfe5f2e078e894fb85d63bfd98dc5ab232933c", "delivered_digest_in_receipt": false, "same_receipt_as": "T09-0"}}
{"row": "T09-1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:013bae620fa368aefb899c0bb5ebdb98e56019a5302c877b5adccda24cf80ffc", "observed": "same as kernel"}
{"row": "T09-1", "from": "T09-0", "kernel": "both", "changed": []}
{"row": "T10-a0", "kernel": "kernel", "as_expected": true, "receipt": "sha256:cb61bf979db31ec9553e77c41433ec8b9509a9cf67cfc7b30ff331a269f52227", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:85f4e66f16495dfb54a275a7be5baad64c36b29224219648a4df54a8eb2b6f64", "confirmed": true, "levels": {"c1": "bounded", "c2": "asserted"}, "gates": {"c2": "observed"}, "rejected": 0, "has_clock": true, "floors": {"confirm-baseline": "helper", "match-check": "self", "grant-amendment": "apart"}}}
{"row": "T10-a0", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:cb61bf979db31ec9553e77c41433ec8b9509a9cf67cfc7b30ff331a269f52227", "observed": "same as kernel"}
{"row": "T10-a1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:d5190861ee81a859c7538537207ff3f10c5e8fc8f39cc058a69aead238ac90ae", "observed": {"project": "unknown", "i1": "overdue", "baseline": "sha256:85f4e66f16495dfb54a275a7be5baad64c36b29224219648a4df54a8eb2b6f64", "confirmed": true, "levels": {"c1": "bounded", "c2": "none"}, "gates": {"c2": "overdue"}, "rejected": 0, "has_clock": true, "floors": {"confirm-baseline": "helper", "match-check": "self", "grant-amendment": "apart"}}}
{"row": "T10-a1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:d5190861ee81a859c7538537207ff3f10c5e8fc8f39cc058a69aead238ac90ae", "observed": "same as kernel"}
{"row": "T10-a1", "from": "T10-a0", "kernel": "both", "changed": [["/judged/steps/4", [{"do": {"append": {"kind": "act", "body": {"ticket": "t-1", "kind": "close-deferred", "target": "sha256:433b5f376823e431aaa02e18afd185e87c5b2754e47bfe51620aeb5e96a4406d", "lineage": {"intent": "i1", "kind": "close-deferred"}, "result": "agreed", "actor": {"id": "owner-1", "session": "s-owner", "started_by": "harness-1"}, "worker": {"id": "worker-1", "session": "s-100"}, "brief": {"issued_by": "kernel", "content": "sha256:ec3f4a4cd18a80ef0278399034b7262590a4c80ed67cadddb91c6e8769e387b9"}, "given": [{"role": "criteria", "content": "sha256:262d517bffd06484e2341b4a379c7f4fa4be9284a9a82631c03420953d60bd67"}], "fresh_context": true, "transcript": "sha256:54e6289e14c7b0e7ad9acc2dfc4c1e3d027d0eef7f5c4c3fe7c292761d0e06a6", "observed_at": 172900}}}}, {"do": {"append": {"kind": "act", "body": {"ticket": "another", "kind": "close-deferred", "target": "sha256:433b5f376823e431aaa02e18afd185e87c5b2754e47bfe51620aeb5e96a4406d", "lineage": {"intent": "i1", "kind": "close-deferred"}, "result": "agreed", "actor": {"id": "owner-1", "session": "s-owner", "started_by": "harness-1"}, "worker": {"id": "worker-1", "session": "s-100"}, "brief": {"issued_by": "kernel", "content": "sha256:ec3f4a4cd18a80ef0278399034b7262590a4c80ed67cadddb91c6e8769e387b9"}, "given": [{"role": "criteria", "content": "sha256:262d517bffd06484e2341b4a379c7f4fa4be9284a9a82631c03420953d60bd67"}], "fresh_context": true, "transcript": "sha256:54e6289e14c7b0e7ad9acc2dfc4c1e3d027d0eef7f5c4c3fe7c292761d0e06a6", "observed_at": 172900}}}}], []], ["/report/intents/i1/criterion_levels/c2", "asserted", "none"], ["/report/intents/i1/deferred_schedule/c2/observation", "sha256:e5aa4f07e41a34215425f30c09db3ea9878abcbf89ce9dbd0835ea930b9186e4", "ABSENT"], ["/report/intents/i1/deferred_schedule/c2/observed_at", 172900, "ABSENT"], ["/report/intents/i1/deferred_schedule/c2/observer", "owner-1", "ABSENT"], ["/report/intents/i1/deferred_schedule/c2/separation", "helper", "ABSENT"], ["/report/intents/i1/deferred_schedule/c2/state", "observed", "overdue"], ["/report/intents/i1/gates/deferred_open", 0, 1], ["/report/intents/i1/score/met", 2, 1], ["/report/intents/i1/separation/of", 4, 3], ["/report/intents/i1/shown/level", "asserted", "none"], ["/report/intents/i1/status", "fulfilled", "overdue"], ["/report/project/deferred_unresolved", false, true], ["/report/project/status", "passed", "unknown"]]}
{"row": "T10-a2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:7b5373f74f018746bbaea5a94cbd3906e58e8a9a1030e0371169b858fd5bfdf0", "observed": {"project": "passed", "i1": "delivered", "baseline": "sha256:85f4e66f16495dfb54a275a7be5baad64c36b29224219648a4df54a8eb2b6f64", "confirmed": true, "levels": {"c1": "bounded", "c2": "none"}, "gates": {"c2": "pending"}, "rejected": 0, "has_clock": true, "floors": {"confirm-baseline": "helper", "match-check": "self", "grant-amendment": "apart"}}}
{"row": "T10-a2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:7b5373f74f018746bbaea5a94cbd3906e58e8a9a1030e0371169b858fd5bfdf0", "observed": "same as kernel"}
{"row": "T10-a2", "from": "T10-a1", "kernel": "both", "changed": [["/judged/as_of", 172901, 172900], ["/report/intents/i1/deferred_schedule/c2/state", "overdue", "pending"], ["/report/intents/i1/status", "overdue", "delivered"], ["/report/project/status", "unknown", "passed"]]}
{"row": "T10-a3", "kernel": "kernel", "as_expected": true, "receipt": "sha256:4497bbeb816df46df087d18d0be8d921df66ae4a98eed775befb4e17130a9d85", "observed": {"project": "passed", "i1": "delivered", "baseline": "sha256:85f4e66f16495dfb54a275a7be5baad64c36b29224219648a4df54a8eb2b6f64", "confirmed": true, "levels": {"c1": "bounded", "c2": "none"}, "gates": {"c2": "pending"}, "rejected": 0, "has_clock": true, "floors": {"confirm-baseline": "helper", "match-check": "self", "grant-amendment": "apart"}}}
{"row": "T10-a3", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:4497bbeb816df46df087d18d0be8d921df66ae4a98eed775befb4e17130a9d85", "observed": "same as kernel"}
{"row": "T10-a3", "from": "T10-a1", "kernel": "both", "changed": [["/judged/as_of", 172901, 172899], ["/report/intents/i1/deferred_schedule/c2/state", "overdue", "pending"], ["/report/intents/i1/status", "overdue", "delivered"], ["/report/project/status", "unknown", "passed"]]}
{"row": "T10-b0", "kernel": "kernel", "as_expected": true, "receipt": "sha256:3cb9cc076c431634bafeaef5bc802ea3a9bad796244ab28722d21764d83979f6", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "confirmed": true, "levels": {"1": "asserted", "2": "asserted"}, "gates": {"2": "observed"}, "rejected": 0, "has_clock": true, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 4, "artifact_build_not_served": false}}
{"row": "T10-b0", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:3cb9cc076c431634bafeaef5bc802ea3a9bad796244ab28722d21764d83979f6", "observed": "same as kernel"}
{"row": "T10-b0", "from": "S1", "kernel": "both", "changed": [["/judged/as_of", "ABSENT", 86501], ["/judged/intents/i1/criteria/2", "ABSENT", {"checked_by": ["o1"], "condition": "seen", "gate": "deferred", "limit_days": 1, "words": "seen later"}], ["/judged/policy/max_deferred_days", "ABSENT", 1], ["/judged/steps/0", [{"do": {"append": {"body": {"actor": {"id": "owner"}, "kind": "confirm-baseline", "lineage": {"intent": "i1", "kind": "confirm-baseline"}, "result": "agreed", "target": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "ticket": "t-1", "worker": {"id": "worker"}}, "kind": "act"}}}], [{"do": {"append": {"body": {"actor": {"id": "owner"}, "kind": "confirm-baseline", "lineage": {"intent": "i1", "kind": "confirm-baseline"}, "result": "agreed", "target": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "ticket": "t-1", "worker": {"id": "worker"}}, "kind": "act"}}}, {"do": {"append": {"body": {"baseline": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "confirmation": "sha256:4394643b3fc44c3c8cf7b46fecb61194f8e6f83b46ab66d009c3334722e69e5a", "delivered_at": 100, "intent": "i1"}, "kind": "delivery"}}}, {"do": {"append": {"body": {"actor": {"id": "observer", "session": "external"}, "kind": "close-deferred", "lineage": {"intent": "i1", "kind": "close-deferred"}, "observed_at": 86500, "result": "agreed", "target": "sha256:d615586de97047ef829a9e5783825ebf7fbd83af554ee03162ae0a4298f55b1e", "ticket": "observe-1", "worker": {"id": "worker", "session": "work"}}, "kind": "act"}}}]], ["/ledger/entries", 2, 4], ["/policy_comparison/judged_identity", "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "sha256:af2c7ba288bd76a372e5ff5540f5415bcbc3fc53ce57bb769a699ec8df043103"], ["/policy_comparison/reference_identity", "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "sha256:af2c7ba288bd76a372e5ff5540f5415bcbc3fc53ce57bb769a699ec8df043103"], ["/report/intents/i1/baseline", "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b"], ["/report/intents/i1/criterion_levels/2", "ABSENT", "asserted"], ["/report/intents/i1/deferred_schedule", "ABSENT", {"2": {"binding": {"confirmation": "sha256:4394643b3fc44c3c8cf7b46fecb61194f8e6f83b46ab66d009c3334722e69e5a", "criterion_identity": "sha256:5c2101d0d64cb77cbb81498997e77ac73eda57402bd4ac38e02a75a1088ec3e2", "delivery": "sha256:5374ac24db9e6e95baab421ca92d20965001e42c2289623f87595b511b620ca2", "grant": null}, "delivered_at": 100, "due_at": 86500, "observation": "sha256:34f695a36235df853aa8da85ec7663376eca5f824d2aade6bbabe275aa1fddf6", "observed_at": 86500, "observer": "observer", "separation": "helper", "state": "observed"}}], ["/report/intents/i1/gates/deferred", 0, 1], ["/report/intents/i1/score/met", 1, 2], ["/report/intents/i1/score/of", 1, 2], ["/report/intents/i1/separation/of", 2, 4], ["/report/project/deferred_unresolved", "ABSENT", false]]}
{"row": "T10-b1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:e5c7a0a70eba1b1584506796c2b7a3b665569cfa48894ed881a46efdebe18e61", "observed": {"project": "unknown", "i1": "overdue", "baseline": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "confirmed": true, "levels": {"1": "asserted", "2": "none"}, "gates": {"2": "overdue"}, "rejected": 0, "has_clock": true, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "unknown", "doubts": [], "not_applied": [], "comparison": "same", "entries": 3, "artifact_build_not_served": false}}
{"row": "T10-b1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:e5c7a0a70eba1b1584506796c2b7a3b665569cfa48894ed881a46efdebe18e61", "observed": "same as kernel"}
{"row": "T10-b1", "from": "T10-b0", "kernel": "both", "changed": [["/judged/steps/2", [{"do": {"append": {"body": {"actor": {"id": "observer", "session": "external"}, "kind": "close-deferred", "lineage": {"intent": "i1", "kind": "close-deferred"}, "observed_at": 86500, "result": "agreed", "target": "sha256:d615586de97047ef829a9e5783825ebf7fbd83af554ee03162ae0a4298f55b1e", "ticket": "observe-1", "worker": {"id": "worker", "session": "work"}}, "kind": "act"}}}], []], ["/ledger/entries", 4, 3], ["/project_status", "passed", "unknown"], ["/report/intents/i1/criterion_levels/2", "asserted", "none"], ["/report/intents/i1/deferred_schedule/2/observation", "sha256:34f695a36235df853aa8da85ec7663376eca5f824d2aade6bbabe275aa1fddf6", "ABSENT"], ["/report/intents/i1/deferred_schedule/2/observed_at", 86500, "ABSENT"], ["/report/intents/i1/deferred_schedule/2/observer", "observer", "ABSENT"], ["/report/intents/i1/deferred_schedule/2/separation", "helper", "ABSENT"], ["/report/intents/i1/deferred_schedule/2/state", "observed", "overdue"], ["/report/intents/i1/gates/deferred_open", 0, 1], ["/report/intents/i1/score/met", 2, 1], ["/report/intents/i1/separation/of", 4, 3], ["/report/intents/i1/shown/criterion", "1", "2"], ["/report/intents/i1/shown/level", "asserted", "none"], ["/report/intents/i1/status", "fulfilled", "overdue"], ["/report/project/deferred_unresolved", false, true], ["/report/project/status", "passed", "unknown"]]}
{"row": "T10-b2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:b9e5db71da498570cf08932950813f260293b326e8fc26df41ee0dc92769f3ed", "observed": {"project": "passed", "i1": "delivered", "baseline": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "confirmed": true, "levels": {"1": "asserted", "2": "none"}, "gates": {"2": "pending"}, "rejected": 0, "has_clock": true, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 3, "artifact_build_not_served": false}}
{"row": "T10-b2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:b9e5db71da498570cf08932950813f260293b326e8fc26df41ee0dc92769f3ed", "observed": "same as kernel"}
{"row": "T10-b2", "from": "T10-b1", "kernel": "both", "changed": [["/judged/as_of", 86501, 86500], ["/project_status", "unknown", "passed"], ["/report/intents/i1/deferred_schedule/2/state", "overdue", "pending"], ["/report/intents/i1/status", "overdue", "delivered"], ["/report/project/status", "unknown", "passed"]]}
{"row": "T10-b3", "kernel": "kernel", "as_expected": true, "receipt": "sha256:83a8508f4096a9456aab03f1c3f18581615ca3a94cc6be7b3d3dbb0093ee20dd", "observed": {"project": "passed", "i1": "delivered", "baseline": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "confirmed": true, "levels": {"1": "asserted", "2": "none"}, "gates": {"2": "pending"}, "rejected": 0, "has_clock": true, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "passed", "doubts": [], "not_applied": [], "comparison": "same", "entries": 3, "artifact_build_not_served": false}}
{"row": "T10-b3", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:83a8508f4096a9456aab03f1c3f18581615ca3a94cc6be7b3d3dbb0093ee20dd", "observed": "same as kernel"}
{"row": "T10-b3", "from": "T10-b1", "kernel": "both", "changed": [["/judged/as_of", 86501, 86499], ["/project_status", "unknown", "passed"], ["/report/intents/i1/deferred_schedule/2/state", "overdue", "pending"], ["/report/intents/i1/status", "overdue", "delivered"], ["/report/project/status", "unknown", "passed"]]}
{"row": "T09-2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:317d79dc141883503089d7ac0e33866380581022ee4971153b321bb3cb9c245f", "observed": {"project": "passed", "i1": "delivered", "baseline": "sha256:5344121172c67a93ed4a04c39ed1c0495dd4444a14cc3d578c7eaa9b4ea1dc2b", "confirmed": true, "levels": {"1": "asserted", "2": "none"}, "gates": {"2": "unrecorded"}, "rejected": 0, "has_clock": true, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "unknown", "doubts": ["a deferred gate's clock has not started or cannot run"], "not_applied": [], "comparison": "same", "entries": 3, "artifact_build_not_served": false}}
{"row": "T09-2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:317d79dc141883503089d7ac0e33866380581022ee4971153b321bb3cb9c245f", "observed": "same as kernel"}
{"row": "T09-2", "from": "T10-b3", "kernel": "both", "changed": [["/judged/steps/1/do/append/body/artifact", "ABSENT", "sha256:671bf4eed8c3b3a2f75a9c40ccbfe5f2e078e894fb85d63bfd98dc5ab232933c"], ["/project_doubts/0", [], ["a deferred gate's clock has not started or cannot run"]], ["/project_status", "passed", "unknown"], ["/report/intents/i1/deferred_schedule/2/binding/delivery", "sha256:5374ac24db9e6e95baab421ca92d20965001e42c2289623f87595b511b620ca2", null], ["/report/intents/i1/deferred_schedule/2/delivered_at", 100, null], ["/report/intents/i1/deferred_schedule/2/due_at", 86500, null], ["/report/intents/i1/deferred_schedule/2/state", "pending", "unrecorded"]]}
{"row": "S7-blob-1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:67db120f8cdf3b3aaaa00f49203ada1987e9e7bfdfdce2b6b3a4268b6a63740b", "observed": {"detail": "o1", "refused": "bad-inputs"}}
{"row": "S7-blob-1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:67db120f8cdf3b3aaaa00f49203ada1987e9e7bfdfdce2b6b3a4268b6a63740b", "observed": "same as kernel"}
{"row": "S7-blob-2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:d4b69d70f8b217cf216bd597add17ee1ab4b2d210c01212ba39c05a7e6e0d5ad", "observed": {"project": "unknown", "i1": "open", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "none"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "unknown", "same_subject_as_S1": true, "project_status": "unknown", "doubts": ["a ledger the site names does not exist"], "not_applied": [], "comparison": "same", "entries": 1, "artifact_build_not_served": false}}
{"row": "S7-blob-2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:d4b69d70f8b217cf216bd597add17ee1ab4b2d210c01212ba39c05a7e6e0d5ad", "observed": "same as kernel"}
{"row": "S7-blob-2", "from": "S1", "kernel": "both", "changed": [["/judged/steps/1", [{"do": {"append": {"body": {"core_key": "sha256:f3ab85f83a7fe3aac958ea42b4f196875b497ebfcf77820e4df4378d9724a850", "obligation": "o1", "platform": "linux/x86_64", "preimage": {"inputs": {"closure": ["sha256:76f388a78e3799d8c1b50ee9fac5155de6003a0a497da8229ea8694a935b0fc8", "sha256:93c3bcb0a3f6da2af4a47187e43bae835c9f41bb78d47ac8b245c4efcc591ede"], "config": "sha256:2bfd14f43d17fc7cea24e0917a8879b4b2f880b8baeec1b9d90fbaad655e71bd", "expect": "holds", "specified_by": ["sha256:87428fc522803d31065e7bce3cf03fe475096631e5e07bbd7a0fde60c4cf25c7"], "targets": ["sha256:0263829989b6fd954f72baaf2fc64bc2e2f01d692d4de72986ea808f6e99813f"], "tools": []}, "kind": "check", "obligation": "sha256:4ba009b9e62ccdb844d7511c2d473ca9963efa20887437ef966a21fefd232e38", "provider": {"name": "t.check", "protocol": "0.2", "version": "1.0.0+296e5ec146549b6a+r0"}}, "verdict": "passed", "writer": "w"}, "kind": "evidence"}}}], []], ["/ledger/entries", 2, 1], ["/project_doubts/0", [], ["a ledger the site names does not exist"]], ["/project_status", "passed", "unknown"], ["/report/intents/i1/criterion_levels/1", "asserted", "none"], ["/report/intents/i1/score/met", 1, 0], ["/report/intents/i1/shown/level", "asserted", "none"], ["/report/intents/i1/status", "fulfilled", "open"], ["/report/obligations/o1/reason", "ABSENT", "never-run"], ["/report/obligations/o1/status", "passed", "unknown"], ["/report/project/status", "passed", "unknown"]]}
{"row": "S7-id-1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:fc114a3defa66f6d70b4a1db11a81052dec53c60852f7ba3797e1a74d0482fdc", "observed": {"project": "unknown", "i1": "open", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "none"}, "gates": {}, "rejected": 1, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "unknown", "same_subject_as_S1": true, "project_status": "unknown", "doubts": [], "not_applied": [], "comparison": "same", "entries": 2, "artifact_build_not_served": false}}
{"row": "S7-id-1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:fc114a3defa66f6d70b4a1db11a81052dec53c60852f7ba3797e1a74d0482fdc", "observed": "same as kernel"}
{"row": "S7-id-1", "from": "S1", "kernel": "both", "changed": [["/judged/steps/1/do/append/body/core_key", "sha256:f3ab85f83a7fe3aac958ea42b4f196875b497ebfcf77820e4df4378d9724a850", "sha256:03ab85f83a7fe3aac958ea42b4f196875b497ebfcf77820e4df4378d9724a850"], ["/project_status", "passed", "unknown"], ["/report/intents/i1/criterion_levels/1", "asserted", "none"], ["/report/intents/i1/score/met", 1, 0], ["/report/intents/i1/shown/level", "asserted", "none"], ["/report/intents/i1/status", "fulfilled", "open"], ["/report/obligations/o1/reason", "ABSENT", "never-run"], ["/report/obligations/o1/status", "passed", "unknown"], ["/report/project/status", "passed", "unknown"], ["/report/rejected", 0, 1]]}
{"row": "S7-id-2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:2758efe5b5e7bdc9b6cb8d802c3610bd0380dca8d83627e8aae6193173839f04", "observed": {"detail": "l/run.ledger, line 1", "refused": "corrupt-ledger"}}
{"row": "S7-id-2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:2758efe5b5e7bdc9b6cb8d802c3610bd0380dca8d83627e8aae6193173839f04", "observed": "same as kernel"}
{"row": "S7-trust-1", "kernel": "kernel", "as_expected": true, "receipt": "sha256:be3b039a92cd7b408afa25a402ac7d5256e1884d4bb65d47c6b856844b861e9a", "observed": {"detail": "binding checks: t.check", "refused": "no-provider"}}
{"row": "S7-trust-1", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:531f72944255935a56b9416391440317ae947774a12447f043017653da1d57f0", "observed": {"refused": "no-provider", "detail": "t.check"}}
{"row": "S7-trust-2", "kernel": "kernel", "as_expected": true, "receipt": "sha256:d397bea6c48a52a7dcdea1774901b9adaa61470c9934771e8286ec5054efce76", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true, "project_status": "unknown", "doubts": ["policy no status rule applies"], "not_applied": ["accept.providers"], "comparison": "same", "entries": 2, "artifact_build_not_served": false}}
{"row": "S7-trust-2", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:d397bea6c48a52a7dcdea1774901b9adaa61470c9934771e8286ec5054efce76", "observed": "same as kernel"}
{"row": "S7-trust-2", "from": "T07-a0", "kernel": "both", "changed": [["/policy_comparison/judged_identity", "sha256:0d08c8c85f335da3eef15e72a38b088f2ed3d353026832196d6d7149e5fdfab2", "sha256:d811c8cd8a1f4675a940fbf46d0b64d1d631b248aebb881f5398fd231e74d3d1"], ["/policy_comparison/reference_identity", "sha256:0d08c8c85f335da3eef15e72a38b088f2ed3d353026832196d6d7149e5fdfab2", "sha256:d811c8cd8a1f4675a940fbf46d0b64d1d631b248aebb881f5398fd231e74d3d1"], ["/policy_not_applied/0", [], ["accept.providers"]], ["/project_doubts/0", [], ["policy no status rule applies"]], ["/project_status", "passed", "unknown"]]}
{"row": "S7-trust-3c", "kernel": "kernel", "as_expected": true, "receipt": "sha256:06b7c3ad5132af1f9b679dffd340e6b2e5d506ce48e682dfeace36ed61828763", "observed": {"project": "passed", "i1": "fulfilled", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "asserted"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "passed", "same_subject_as_S1": true}}
{"row": "S7-trust-3c", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:06b7c3ad5132af1f9b679dffd340e6b2e5d506ce48e682dfeace36ed61828763", "observed": "same as kernel"}
{"row": "S7-trust-3c", "from": "S1", "kernel": "both", "changed": [["/coverage", {"intents": {"i1": {"floor": 1, "floor_met_only_over_tree": false, "own_hard": 1, "root": "i1", "subtree_hard": 1, "tree_hard": 1}}, "thinnest": {"i1": "i1"}}, "ABSENT"], ["/judged/policy/trusted_writers/0", [], ["w"]], ["/judged/self/writer", "w", "site-b"], ["/ledger", {"entries": 2, "torn": false}, "ABSENT"], ["/not_checkable", [], "ABSENT"], ["/not_served", [{"binding": "checks", "capability": "obligation.check"}, {"binding": "executor", "capability": "run.submit"}], "ABSENT"], ["/policy_comparison", {"comparison": "same", "judged_identity": "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9", "reference_identity": "sha256:c4e31a0ae3e6beaf5623efdda9a54cd888ccdaa7b2791435c1cc0d30052963a9"}, "ABSENT"], ["/policy_not_applied", [], "ABSENT"], ["/policy_source", "policy: as the judge gives it", "ABSENT"], ["/project_doubts", [], "ABSENT"], ["/project_status", "passed", "ABSENT"]]}
{"row": "S7-trust-3", "kernel": "kernel", "as_expected": true, "receipt": "sha256:c6267d56c22fba506aad2fbab875ad9c06e3916ed1b37b7e7b54d598f746efe1", "observed": {"project": "unknown", "i1": "open", "baseline": "sha256:971b13643b3c134c99cdc6dc78ee106b69e29d313246f13aebe53279303df62a", "confirmed": true, "levels": {"1": "none"}, "gates": {}, "rejected": 0, "has_clock": false, "floors": {"change-policy": "apart", "close-deferred": "helper", "grant-amendment": "apart"}, "o1": "unknown", "same_subject_as_S1": true}}
{"row": "S7-trust-3", "kernel": "kernel2", "as_expected": true, "receipt": "sha256:c6267d56c22fba506aad2fbab875ad9c06e3916ed1b37b7e7b54d598f746efe1", "observed": "same as kernel"}
{"row": "S7-trust-3", "from": "S7-trust-3c", "kernel": "both", "changed": [["/judged/policy/trusted_writers/0", ["w"], []], ["/report/intents/i1/criterion_levels/1", "asserted", "none"], ["/report/intents/i1/score/met", 1, 0], ["/report/intents/i1/shown/level", "asserted", "none"], ["/report/intents/i1/status", "fulfilled", "open"], ["/report/obligations/o1/reason", "ABSENT", "never-run"], ["/report/obligations/o1/status", "passed", "unknown"], ["/report/project/status", "passed", "unknown"]]}
{"rows": 36, "expected_rows": 36, "answers": 72, "mismatches": [], "kernels_differ": ["S2-a", "S7-trust-1"], "kept_unchanged": true, "receipts_unchanged": true, "a_wrong_expectation_is_caught": true}
```

</details>
