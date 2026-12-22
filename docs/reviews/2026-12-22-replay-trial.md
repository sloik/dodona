# Can a delivery judgment be replayed from what was kept?

Trial for [issue #272](https://github.com/sloik/dodona/issues/272), part of
[#267](https://github.com/sloik/dodona/issues/267), at revision
`9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`. Grade **helper**: the session that
ran it was started and briefed by Argo.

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
