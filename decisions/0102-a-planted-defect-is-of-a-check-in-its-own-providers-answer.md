---
id: "0102"
title: A planted defect is of a check in its own provider's answer
status: proposed
date: 2026-12-27
governs:
  - MODEL.md
  - conformance/README.md
  - conformance/project/cases.json
  - docs/writing-a-provider.md
  - kernel/src/project_status.rs
  - kernel2/project-status.js
  - protocol/messages.schema.json
  - tools/host.py
  - tools/project_status.py
supersedes: []
amends:
  - "0006"
  - "0055"
---

# 0102. A planted defect is of a check in its own provider's answer

## Context

A policy can ask that a check counts only once it was shown able to fail ([decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md), rule 4). A provider shows that with a planted defect: one more obligation, which expects `violated` and names the check in `defect_of`. If the check notices the defect, the planted defect is `passed`, and the check counts as `shown`.

The protocol has always said that this name belongs to the same binding, and that it stands there exactly when `violated` is expected. No kernel looked. So a check could count as shown able to fail though it never was, and a project could be `passed` because of it ([issue 537](https://github.com/sloik/dodona/issues/537)):

- **The planted defect of another binding.** The kernels look the name up in the whole project. If the linter's provider names a check of the tests, the linter's planted defect shows the test.
- **A planted defect that expects `holds`.** Then it is `passed` when nobody notices the defect.
- **A new name for an old result.** `defect_of` wasn't in the key. If a provider names another check, the old result counts for that one, and nothing runs again.

Other mistakes showed nothing false, but nobody heard of them either. If the name is misspelt, the check stays `none-planted`.

The two providers that come with dodona make none of these mistakes. Whoever writes a provider for another tool can.

## Decision

1. **`defect_of` names a check of the same answer,** that is, an obligation in the same answer to `obligation.enumerate` that is no planted defect itself. The order doesn't matter. Any other name refuses the project with `unknown-obligation`.

   There is one exception, so that one broken check doesn't take the whole report away. The name may stand in the answer's `rejected`. Then the planted defect keeps its own result and shows nothing. If another binding gives a check of that name, the project is refused all the same, because the defect would show that one.
2. **An obligation has `defect_of` exactly when it expects `violated`.** One without the other is `bad-answer`.
3. **The key of a planted defect says whose it is.** In a key, `obligation` is the identity of `{"binding", "name"}`. For a planted defect that object also holds `defect_of`. So a result counts only for the check that it was made for. The key of every other check stays as it is.

## What this costs

- **Every planted defect runs once more,** because its key changes. All other results stay. Until they have run, a policy that asks for planted defects holds back the checks they belong to.
- **A provider that breaks rule 1 or 2 gets no report** until it is corrected. The message names the obligation and what is wrong with it.

## What this does not settle

- **Whether the defect is a good one.** A provider can plant something that has little to do with what the check is about. The kernel only knows that the check noticed it.
- **What else a key leaves out.** The `kind` of an obligation isn't in it. If two files have the same text, the key doesn't say which of them is in `specified_by` and which in `targets`. That only matters when a provider takes these from a file that it doesn't list among the check's inputs.

## Alternatives considered

- **Look for the name only among the checks of the same binding, and refuse nothing.** That closes the hole. But a wrong name would still go unnoticed.
- **Refuse a planted defect whose check is rejected.** The rule would be shorter. But as soon as one test file can't be read, the project would have no report at all.
- **Give `defect_of` a field of its own in the key.** The lists of a key's fields are closed, in three programs and two schemas, and all of them would have to change. The identity can hold it without that.

## Consequences

The cases come first and are seen to fail.

1. **Fifteen status cases:** each way to name a wrong check, a name that comes later in the answer, a rejected check, both halves of rule 2, the order of the refusals, and a key written out by hand.
2. **Fourteen planted defects for each kernel,** one for each part of the rules that could be left out or turned round.
3. **One run case** in which a planted defect is checked and its result shows the check.
4. **dodona's own model checks** get their keys from `tools/host.py`. It uses the same function as the reference, so the two can't differ.
5. **Claim C37** needs a recorded run, because its files change.

## What would show this wrong

- A check counts as shown able to fail, and its own provider's answer holds no planted defect of it.
- A result that was made for one check counts for another.
- A provider that keeps to the protocol is refused.
