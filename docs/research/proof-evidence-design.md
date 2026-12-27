# How should a report show what a proof rests on?

Design for [#369](https://github.com/sloik/dodona/issues/369), 2026-12-22. It proposes report fields, a scenario kind and planted defects. It changes no protocol, schema, kernel or rule: building any of it needs a decision record first, then the scenarios in the kit, then the kernels ([AGENTS.md](../../AGENTS.md) rules 2 and 3). The author wrote the rules, the cases and the judge below, so their agreement is `self` evidence that the design is consistent. It says nothing about a kernel.

The question is what an agent should read when a check says "proved": which statement, about which bytes, on what assumptions, and what still has no evidence. The [proof scope review](../reviews/2026-12-19-proof-scope.md) lists the failures this has to show.

Since then, [decision 0093](../../decisions/0093-a-report-names-what-its-results-take-for-granted.md) has built one part: a report shows what its results and its providers take for granted. The rest of this page is as it was written.

## What both kernels report today

Measured on 2026-12-22 at `9ad61e83` with one confirmed intent, one hard criterion and one record that states the level `proven`. Both kernels answered every row alike.

| What the ledger holds | Obligation | Level | Project |
|---|---|---|---|
| A record with `trusted_base: ["choice"]` | `passed` | `proven` | `passed` |
| The same with `trusted_base: []` | `passed` | `proven` | `passed` |
| The same with no `trusted_base` | `passed` | `proven` | `passed` |
| A second record, same key, with one more assumption | `passed` | `proven` | `passed` |
| A changed list of allowed axioms (in `config`), old record only | `unknown`, `never-run` | `none` | `unknown` |
| The same, proved again under the new list | `passed` | `proven` | `passed` |
| A record that says it covers only an intermediate program and names a foreign call | `passed` | `proven` | `passed` |

Two things already work. What a prover is *allowed* to use belongs to `config`, so it is in the core key and a wider list leaves the old pass behind. The key is fixed from the captured copy at submission ([decision 0006](../../decisions/0006-evidence-key-and-trusted-base.md)), so a specification edited during a run is not credited. The rest is lost. What a proof *used* is in the draft [evidence record](../../protocol/evidence-record.schema.json) as `trusted_base` and in the draft [status answer](../../protocol/status.schema.json), but no host records it and no report shows it. A new assumption, an unstated set and a proof that stops short of the executable all read `proven`.

<details>
<summary>Replay</summary>

Save as `today.py` and run it from the repository root with a kernel's scenario command, for example `python3 today.py node kernel2/dodona-kernel2.js scenario`.

```python
import copy, json, subprocess, sys
sys.path.insert(0, "tools")
from canonical import identity

base = json.load(open("conformance/kernel/status/an_untimed_deferred_gate_is_not_closed_by_a_check.json", encoding="utf-8"))
confirm, proof = (step["do"] for step in base["steps"][:2])

def record(preimage=None, **more):
    step = copy.deepcopy(proof)
    body = step["append"]["body"]
    body.update(level="proven", **more)
    if preimage:
        body.update(preimage=preimage, core_key=identity(preimage))
    return step

def edited(field, value):
    preimage = copy.deepcopy(proof["append"]["body"]["preimage"])
    preimage["inputs"][field] = value
    return preimage

wider = edited("config", identity({"allowed_axioms": ["choice", "assumed-lemma"]}))
cases = {
    "assumptions stated": [record(trusted_base=["choice"])],
    "stated empty": [record(trusted_base=[])],
    "not stated": [record()],
    "one more on a second run": [record(trusted_base=["choice"]), record(trusted_base=["choice", "assumed-lemma"])],
    "allow-list widened": [record(), {"change": {"obligation": "ob-a", "preimage": wider}}],
    "and proved again": [record(), {"change": {"obligation": "ob-a", "preimage": wider}}, record(wider)],
    "stops before the executable": [record(subject="intermediate program", foreign=["write"])]}
for name, steps in cases.items():
    asked = {**base, "steps": [{"do": step} for step in [confirm, *steps]]}
    out = subprocess.run(sys.argv[1:], input=json.dumps(asked).encode(), capture_output=True, check=True).stdout
    last = json.loads(out)["results"][-1]
    print(name, "|", json.dumps(last["obligations"]["ob-a"], sort_keys=True), last["intents"]["i1"]["criterion_levels"]["c1"], last["project"]["status"])
```

</details>

## What the report would say

One entry for each link of each criterion a proof stands behind. The words are the kernel's; every value a tool names is carried as text and compared for equality only, so the kernel names no tool.

| Field | Meaning | Where it comes from |
|---|---|---|
| `statement` | Identity and name of what was proved | `specified_by` in the preimage |
| `subject` | Identity of what it was proved about, and its `form`: `source`, `intermediate` or `executable` | `targets` in the preimage. `form` is new |
| `method`, `rank` | The provider's word and the kernel's rank | `strength` |
| `checker` | Provider and tool identities with versions, the `config` identity, and which proof checkers accepted or were skipped | The preimage; the list of checkers is new |
| `assumptions` | `{"stated": true, "items": [...]}` or `{"stated": false}`. Each item says who states it: kernel, provider manifest or record | `trusted_base`, which hosts drop today |
| `stops_at` | Where the statement ends: foreign calls with the contract assumed for each, whether the theorem allows no answer, items the tool was told to leave out, and any other gap it names | New. A provider that cannot tell leaves it out, and the report says `not stated` |
| `changed` | What differs from the previous record of the same obligation: `statement`, `subject`, `config`, `checker`, and assumptions added or removed | Worked out by the kernel from two records |
| `reason` | Why a link is not shown, when it is not | Worked out by the kernel |

**An empty set is an answer and a missing one is not.** `{"stated": true, "items": []}` satisfies an allow-list; `{"stated": false}` never does. A schema that makes the field optional and a report that prints an empty list for both would lose exactly this.

## Rules

1. **Two places for an assumption.** What a prover may use is an input and enters the key. What a proof used is a result and is kept in the record. A policy may list the assumptions it allows. A record using another one gets no credit under that policy and stays true of its own claim, so tightening a policy needs no new run and loosening it back needs none either.
2. **A new assumption at the same key is a change to report, not a new status.** Two passes with one key and different assumption sets are both passes. The report shows the union over the records that get credit, as [MODEL.md](../../MODEL.md#4-status) says, and names the difference. A clean replay ([#271](https://github.com/sloik/dodona/issues/271)) is what finds it: reuse alone cannot.
3. **Credit goes to the captured statement.** If the text on disk differs when the run ends, the record is filed under the captured one and the current one is `never-run`. If a host cannot say which bytes the run read, the check ends in `error` and nothing is recorded.
4. **A build is not a proof.** A run with proofs off ends without a verdict on the statement. A provider that answers `passed` for it is wrong, and the kit's planted defect is a provider that does.
5. **A local contract is not the model.** Proving a contract fills the link from the contract to the code. That the contract says what the model says is a separate `conformance` obligation ([decision 0012](../../decisions/0012-spec-to-code-conformance-is-an-explicit-seam.md)). Until it passes, the link from specification to code shows `asserted` at most. This is the case [#322](https://github.com/sloik/dodona/issues/322) asks for, and [the checkout trial](https://github.com/sloik/dodona/issues/269) shows it with tests in place of a proof.
6. **The delivered bytes are compared by identity.** The link from code to what runs is shown only when what was delivered is what the evidence is about. A build record says where bytes came from. It does not carry a proof across the compiler; that takes a check of the executable or evidence that the build preserves behaviour.
7. **Progress is its own criterion.** When an intent needs an answer to come, a theorem that allows stopping without one does not meet it. A theorem that states that an answer always comes does, when at least one proof of it that gets credit says so. One observed run is `sampled (1 of 1)`.

## Proposed scenarios

A scenario kind `proof`: each case gives what stands now, the policy and the records, and expects the links withheld with a reason, the assumption set, and what changed. `null` is a set nobody stated. The policy asks for all four links in every case.

```json
[
 {"name": "a proof, its mapping and its bytes",
  "why": "The control. Every link the policy asks for has evidence for what stands now, and the assumption set is stated.",
  "records": ["proof", "mapping", "progress"], "expect": {"withheld": {}, "assumptions": ["choice"], "changed": []}},
 {"name": "stated empty is not missing",
  "why": "An empty set is an answer. A set nobody stated is none, and cannot be held to an allow-list.",
  "records": [["proof", {"assumptions": []}], "mapping", "progress"], "expect": {"withheld": {}, "assumptions": []}},
 {"name": "nobody stated the assumptions",
  "why": "The same record without the field.",
  "records": [["proof", {"assumptions": null}], "mapping", "progress"], "expect": {"withheld": {"contract": "assumptions-not-stated"}, "assumptions": null}},
 {"name": "a clean replay used one more axiom",
  "why": "Same inputs, same key, new assumption. The key cannot show it, so the report compares the two results.",
  "records": ["proof", ["proof", {"assumptions": ["assumed-lemma", "choice"]}], "mapping", "progress"],
  "expect": {"withheld": {}, "assumptions": ["assumed-lemma", "choice"], "changed": ["assumptions"]}},
 {"name": "the policy no longer allows the axiom",
  "why": "The old record stays true of the old claim. This policy gives it no credit, without a new run.",
  "policy": {"allowed": []}, "records": ["proof", "mapping", "progress"], "expect": {"withheld": {"contract": "assumption-not-allowed"}, "assumptions": ["choice"]}},
 {"name": "one of two proofs uses an axiom the policy refuses",
  "why": "The other proof carries the link, and the report rests on that one alone.",
  "policy": {"allowed": ["choice"]}, "records": [["proof", {"assumptions": ["assumed-lemma", "choice"]}], "proof", "mapping", "progress"],
  "expect": {"withheld": {}, "assumptions": ["choice"], "changed": ["assumptions"]}},
 {"name": "the prover may use one more axiom",
  "why": "What a prover may use is an input. The cached pass belongs to the old setting.",
  "now": {"config": "allows choice, assumed-lemma"}, "records": ["proof", "mapping", "progress"],
  "expect": {"withheld": {"contract": "never-run"}, "changed": ["config"]}},
 {"name": "the target became narrower",
  "why": "A proof of a smaller program is a new question, and the report says that the subject is what changed.",
  "now": {"subject": "program without retry", "delivered": "program without retry"}, "records": ["proof", "mapping", "progress"],
  "expect": {"withheld": {"contract": "never-run", "progress": "never-run"}, "changed": ["subject"]}},
 {"name": "the specification was edited during the run",
  "why": "The run read the captured copy. The text on disk when it ended was never checked.",
  "now": {"statement": "contract v2"}, "records": [["proof", {"on_disk_at_end": "contract v2"}], "mapping", "progress"],
  "expect": {"withheld": {"contract": "never-run", "model": "never-run"}, "changed": ["statement"]}},
 {"name": "a foreign call ends the proof early",
  "why": "The conditional proof stands. A build record says where the bytes came from, not what they do.",
  "now": {"subject": "intermediate program", "delivered": "binary"},
  "records": [["proof", {"subject": "intermediate program", "assumptions": ["choice", "contract of foreign write"]}], ["progress", {"subject": "intermediate program"}], "mapping", {"kind": "build", "from": "intermediate program", "to": "binary"}],
  "policy": {"allowed": ["choice", "contract of foreign write"]}, "expect": {"withheld": {"bytes": "not-what-was-checked"}, "assumptions": ["choice", "contract of foreign write"]}},
 {"name": "the compiler ran with proofs off",
  "why": "The build succeeded and checked nothing.",
  "records": [["proof", {"mode": "off"}], "mapping", "progress"], "expect": {"withheld": {"contract": "not-checked"}}},
 {"name": "the delivered binary was swapped",
  "why": "Everything was shown about other bytes.",
  "now": {"delivered": "another program"}, "records": ["proof", "mapping", "progress"], "expect": {"withheld": {"bytes": "not-what-was-checked"}}},
 {"name": "the contract is proved and tied to nothing",
  "why": "A true proof of a contract the model does not ask for (issue 322).",
  "records": ["proof", "progress"], "expect": {"withheld": {"model": "never-run"}}},
 {"name": "the mapping to the model is wrong",
  "why": "The local proof stands beside a failed conformance check.",
  "records": ["proof", ["mapping", {"verdict": "failed"}], "progress"], "expect": {"withheld": {"model": "failed"}}},
 {"name": "the theorem allows stopping without an answer",
  "why": "Any answer is right, and there may be none.",
  "records": ["proof", "mapping"], "expect": {"withheld": {"progress": "never-run"}}},
 {"name": "the theorem says that an answer always comes",
  "why": "Then the same proof is the evidence of progress.",
  "records": [["proof", {"always_answers": true}], "mapping"], "expect": {"withheld": {}}},
 {"name": "only a refused proof says that an answer comes",
  "why": "The policy gives that proof no credit, so its promise counts for nothing either.",
  "policy": {"allowed": ["choice"]}, "records": ["proof", ["proof", {"assumptions": ["assumed-lemma", "choice"], "always_answers": true}], "mapping"],
  "expect": {"withheld": {"progress": "never-run"}, "assumptions": ["choice"], "changed": ["assumptions"]}},
 {"name": "a later proof does not say that an answer comes",
  "why": "Both proofs get credit. The later one takes nothing away from the earlier one.",
  "records": [["proof", {"always_answers": true}], "proof", "mapping"], "expect": {"withheld": {}, "changed": []}}
]
```

Each planted defect is one mistake a kernel or a provider could make. A case must catch it.

| Planted defect | Caught by |
|---|---|
| `missing-is-empty`: an unstated set is read as empty | nobody stated the assumptions |
| `any-assumption-will-do`: the policy's list is not applied | nobody stated the assumptions; the policy no longer allows the axiom; one of two proofs uses an axiom the policy refuses; only a refused proof says that an answer comes |
| `every-record-in-the-union`: a record without credit still adds its assumptions | one of two proofs uses an axiom the policy refuses; only a refused proof says that an answer comes |
| `config-left-out-of-the-key`: a cached pass outlives the setting | the prover may use one more axiom |
| `credit-the-text-on-disk`: the late text gets the credit | the specification was edited during the run |
| `a-build-is-a-proof`: proofs off counts as proved | the compiler ran with proofs off |
| `a-build-covers-the-bytes`: a proof is carried through a compiler | a foreign call ends the proof early |
| `bytes-not-compared`: the delivered identity is not looked at | a foreign call ends the proof early; the delivered binary was swapped |
| `a-proof-is-conformance`: a local contract counts for the model | the contract is proved and tied to nothing; the mapping to the model is wrong |
| `a-proof-is-progress`: a right answer counts as an answer | the theorem allows stopping without an answer; only a refused proof says that an answer comes |
| `progress-from-a-refused-proof`: a proof without credit still promises an answer | only a refused proof says that an answer comes |
| `only-the-last-proof-counts`: an earlier credited promise is forgotten | a later proof does not say that an answer comes |
| `changes-not-reported`: the comparison with the last record is left out | the six cases that expect a change |

<details>
<summary>The judge used for this table</summary>

A handwritten reading of the rules, not a kernel and not a model. Save the cases as `cases.json` and this as `judge.py`, then run `python3 judge.py cases.json`. On 2026-12-22 all 18 cases came out as expected with no defect, and each of the 13 defects failed at least one case, as the table says. The last two cases came from a review: the first version of this judge looked only at the newest proof, credited or not, and failed both.

```python
import json, sys

NOW = {"statement": "contract v1", "subject": "program", "config": "allows choice", "delivered": "program", "model": "model v1"}
POLICY = {"links": ["contract", "model", "bytes", "progress"], "allowed": ["assumed-lemma", "choice"]}
RECORDS = {
    "proof": {"kind": "proof", "statement": "contract v1", "subject": "program", "config": "allows choice", "verdict": "passed",
              "mode": "checked", "assumptions": ["choice"], "always_answers": False},
    "mapping": {"kind": "mapping", "statement": "contract v1", "model": "model v1", "verdict": "passed"},
    "progress": {"kind": "progress", "subject": "program", "verdict": "passed"}}
DEFECTS = ["missing-is-empty", "any-assumption-will-do", "every-record-in-the-union", "config-left-out-of-the-key", "credit-the-text-on-disk", "a-build-is-a-proof",
           "a-build-covers-the-bytes", "bytes-not-compared", "a-proof-is-conformance", "a-proof-is-progress", "progress-from-a-refused-proof",
           "only-the-last-proof-counts", "changes-not-reported"]

def judge(case, defect=None):
    now, policy = {**NOW, **case.get("now", {})}, {**POLICY, **case.get("policy", {})}
    records = [r if isinstance(r, dict) else RECORDS[r] if isinstance(r, str) else {**RECORDS[r[0]], **r[1]} for r in case["records"]]
    if defect == "credit-the-text-on-disk":
        records = [{**r, "statement": r.get("on_disk_at_end", r.get("statement"))} for r in records]
    of = lambda kind: [r for r in records if r["kind"] == kind]
    key = ["statement", "subject"] + ([] if defect == "config-left-out-of-the-key" else ["config"])
    def outcome(found):
        return "never-run" if not found else "shown" if all(r["verdict"] == "passed" for r in found) else "failed"

    checked = [r for r in of("proof") if r["mode"] == "checked" or defect == "a-build-is-a-proof"]
    current = [r for r in checked if all(r[k] == now[k] for k in key)]
    stated = lambda r: [] if r["assumptions"] is None and defect == "missing-is-empty" else r["assumptions"]
    allowed = lambda r: defect == "any-assumption-will-do" or stated(r) is not None and set(stated(r)) <= set(policy["allowed"])
    credited = current if defect == "every-record-in-the-union" else [r for r in current if allowed(r)]
    resting_on = [stated(r) for r in credited or current[-1:]]
    assumptions = None if None in resting_on or not resting_on else sorted(set().union(*resting_on))
    links = {"contract": outcome(current), "model": outcome([r for r in of("mapping") if (r["statement"], r["model"]) == (now["statement"], now["model"])]),
             "progress": outcome([r for r in of("progress") if r["subject"] == now["subject"]]), "bytes": "shown"}
    if of("proof") and not checked:
        links["contract"] = "not-checked"
    elif links["contract"] == "shown" and not any(map(allowed, current)):
        links["contract"] = "assumptions-not-stated" if stated(current[-1]) is None else "assumption-not-allowed"
    promising = current if defect == "progress-from-a-refused-proof" else credited[-1:] if defect == "only-the-last-proof-counts" else credited
    if links["contract"] == "shown" and (any(r["always_answers"] for r in promising) or defect == "a-proof-is-progress"):
        links["progress"] = "shown"
    if links["contract"] == "shown" and defect == "a-proof-is-conformance":
        links["model"] = "shown"
    built = defect == "a-build-covers-the-bytes" and any((r["from"], r["to"]) == (now["subject"], now["delivered"]) for r in of("build"))
    if now["delivered"] != now["subject"] and not built and defect != "bytes-not-compared":
        links["bytes"] = "not-what-was-checked"
    changed = []
    if current[1:] and stated(current[-2]) != stated(current[-1]):
        changed = ["assumptions"]
    elif checked and not current:
        changed = [k for k in ["statement", "subject", "config"] if checked[-1][k] != now[k]]
    return {"withheld": {link: links[link] for link in policy["links"] if links[link] != "shown"}, "assumptions": assumptions,
            "changed": [] if defect == "changes-not-reported" else changed}

def wrong(cases, defect=None):
    return [c["name"] for c in cases if any(judge(c, defect)[k] != v for k, v in c["expect"].items())]

cases = json.load(open(sys.argv[1], encoding="utf-8"))
print("no defect:", wrong(cases) or f"all {len(cases)} cases as expected")
for defect in DEFECTS:
    print(f"{defect}:", "; ".join(wrong(cases, defect)) or "NOT CAUGHT")
```

</details>

## What a policy that asks for every link would report

| Case | Delivery | Reason given |
|---|---|---|
| All four links have current evidence | not withheld | none; the assumption set is shown beside `delivered` |
| Assumptions not stated | withheld | contract: `assumptions-not-stated` |
| An axiom the policy does not allow | withheld | contract: `assumption-not-allowed`, naming it |
| Allowed axioms, target or specification changed | withheld | the links that rest on what changed: `never-run`, with `changed` |
| Foreign code, or a swapped binary | withheld | bytes: `not-what-was-checked`. The contract link still shows its level |
| Proofs off | withheld | contract: `not-checked` |
| Contract proved, no mapping to the model | withheld | model: `never-run` |
| Contract proved, mapping wrong | withheld, and the project is `failed` | model: `failed` |
| The theorem allows no answer | withheld | progress: `never-run` |

A policy that does not ask for a link still sees its reason in the report. Withheld means `open`, not `failed`, except where a check of a hard criterion failed: that is the existing rule.

## Compared with a published receipt

[The study of Anneal's receipts](anneal-receipts.md) ([#372](https://github.com/sloik/dodona/issues/372)) maps one published example field by field. The example is a synthetic fixture: it shows what a receipt can say, not that anything was verified.

| Question | Receipt | Project report today | Draft evidence record | This design |
|---|---|---|---|---|
| Which statement | Names, claim shapes and digests. The text is in another file | Nothing | Digests in `inputs` | `statement`: identity and name, with the file to read |
| Which program, compiled how | Digests of source and capture; readable compiler settings | Nothing | Digests; settings only as the `config` digest | `subject` with its `form`; the settings a provider puts in `config`, readable |
| What it assumes | Three axioms as a list, and one sentence of prose | Nothing | `trusted_base`, one optional list | `assumptions`, stated or not, each with who states it |
| What it leaves open | A list of gaps, some machine-readable | Nothing | Nothing | `stops_at` |
| Who checked | Names of the checkers that passed and were skipped; no version | Nothing | Provider, tools, executor | `checker`, with versions and digests |
| What a person must judge | Prose, and the specification itself | Who agreed that the check tests the criterion | Nothing | Unchanged: the act and its separation |
| Passed under a relaxed rule | A list of taint reasons | Nothing | Nothing | An entry in `assumptions`: the relaxed rule is something the pass rests on, so `changed` shows it and a policy can refuse it |
| Cannot be found in the example | Compiler and checker versions, the captured program, the proof | | | Shown as `not stated`, never left out silently |

**The same program with one more trusted assumption.** A receipt lists the new axiom, and Anneal's own comparison ranks it as the most serious kind of change. The project report today prints the same line for both results. The draft record could hold the list, but nothing compares two records. Under this design the pass stays a pass of its own claim, `changed` names the assumption, and a policy that does not allow it withholds delivery with `assumption-not-allowed`.

**The shipped bytes.** In both results they are unproved. The current receipt writer says so itself, under "source-to-deployed-binary correspondence". This design shows the same thing as `not-what-was-checked`, unless the delivered file is the one the evidence is about.

**A checker's success is not a review.** The study gives a function that splits a slice and always returns an empty second half. By reading, it still meets its published contract. A second proof checker would accept it too, because it shares the statement. So the report keeps two lines apart: `checker` says which programs accepted the proof, and `separation` says who judged that the statement is the right one. More checkers never raise the second.

Taken from the receipt: assumptions as a list of names, missing apart from empty, and open gaps beside the claim. Left out: one summary word for the whole result, free prose as the only form of an assumption, and any of the tool's own vocabulary in the kernel.

## Order of work, if this is accepted

1. A decision record for the four choices that change what counts: assumptions missing or empty, the policy's list, the cap on a local contract, and the comparison of delivered bytes.
2. Hosts keep a final's `trusted_base` in the record. This needs a protocol version, because an old body without the field must read as not stated.
3. The scenario kind and its planted defects in the kit, refused by both kernels before either is changed.
4. The report in both kernels.

## What would show this design wrong

- A provider for a real prover cannot fill `assumptions` or `stops_at` from its tool's output without a person reading prose.
- Two kernels written from these rules disagree on a case that is not here.
- A project uses the assumption list to pass a proof it should have refused, because the names a tool gives its axioms are not stable between versions.
