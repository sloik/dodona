---
id: "0102"
title: A planted defect is of a check in its own provider's answer
status: accepted
date: 2026-12-27
governs:
  - MODEL.md
  - conformance/README.md
  - conformance/project/cases.json
  - conformance/provider/provider_fixture.py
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

The protocol has always said that this name belongs to the same binding, and that it stands there exactly when `violated` is expected. The provider kit refuses an answer that breaks this. But a project doesn't know whether its provider went through the kit, and no kernel looked. So a check could count as shown able to fail though it never was, and a project could be `passed` because of it ([issue 537](https://github.com/sloik/dodona/issues/537)):

- **The planted defect of another binding.** The kernels look the name up in the whole project. If the linter's provider names a check of the tests, the linter's planted defect shows the test.
- **A planted defect that expects `holds`.** Then it is `passed` when nobody notices the defect.
- **A new name for an old result.** `defect_of` wasn't in the key. If a provider names another check, the old result counts for that one, and nothing runs again.
- **Planted defects that name each other.** A planted defect isn't asked whether it can fail. If a check says that it is a planted defect of its own planted defect, neither is asked, and a goal that rests on the check is met.

Other mistakes showed nothing false, but nobody heard of them either. If the name is misspelt, the check stays `none-planted`.

The providers that come with dodona make none of these mistakes. Whoever writes a provider for another tool can.

## Decision

1. **`defect_of` names an obligation of the same answer** to `obligation.enumerate`. The order doesn't matter. Any other name refuses the project with `unknown-obligation`.

   **The names lead to a check.** The obligation may be a planted defect too: a second defect shows that the first is found for the right reason, and one of dodona's own model checks is such a one. It counts for no check. But from one planted defect to the next, the names have to come to an obligation that isn't one. If they go round in a circle, the project is refused with `unknown-obligation` as well, also when the defect that they began with is no part of the circle.

   **One exception,** so that one broken check doesn't take the whole report away: the name may stand in the answer's `rejected`. Then the planted defect keeps its own result and shows nothing. If any binding gives a check of that name, the project is refused all the same, because the defect would show that one.
2. **`expect` is `violated` with a `defect_of`, and `holds` without one.** Anything else is `bad-answer`, also a third word: until now a misspelt one was taken for `holds`.
3. **The key of a planted defect says whose it is.** In a key, `obligation` is the identity of `{"binding", "name"}`. For a planted defect that object also holds `defect_of`. So a result counts only for the check that it was made for. The key of every other check stays as it is.

## What this costs

- **Every planted defect runs once more,** because its key changes. All other results of a project stay. Until the planted defects have run, a policy that asks for them holds back the checks they belong to. dodona's own model checks all run again, because `tools/host.py` counts in their keys.
- **A provider that breaks rule 1 or 2 gets no report** until it is corrected. The message names the obligation and what is wrong with it.

## What this does not settle

- **Whether the defect is a good one.** A provider can plant something that has little to do with what the check is about. The kernel only knows that the check noticed it. Its key holds the check's name, not the check's own files and settings. So if a provider doesn't list what both of them read among the planted defect's inputs, the defect isn't run again when the check changes.
- **A second defect that isn't caught.** Then the first one may have been found for the wrong reason. The report says that the second failed, and the check still counts as shown.
- **A goal that rests only on planted defects.** It is met when they pass, even if the check itself never ran. That was so before, and one of dodona's own goals does it on purpose. But a confirmation covers only the names of a goal's checks. If one of them becomes a planted defect under the same name, the goal still counts it ([issue 539](https://github.com/sloik/dodona/issues/539)).
- **A misspelt field.** Both kernels read past a field that the protocol doesn't know. If a provider writes `reject` for `rejected`, nobody hears of a check that it couldn't make ([issue 540](https://github.com/sloik/dodona/issues/540)).
- **What else a key leaves out.** The `kind` of an obligation isn't in it. If two files have the same text, the key doesn't say which of them is in `specified_by` and which in `targets`. That only matters when a provider takes these from a file that it doesn't list among the check's inputs.

## Alternatives considered

- **Look for the name only among the checks of the same binding, and refuse nothing.** That closes the hole. But a wrong name would still go unnoticed.
- **Refuse a planted defect of a planted defect.** This record said so at first. But the protocol allows it, and dodona's own project was refused.
- **Refuse a planted defect whose check is rejected.** The rule would be shorter. But as soon as one test file can't be read, the project would have no report at all.
- **Give `defect_of` a field of its own in the key.** The lists of a key's fields are closed, in three programs and two schemas, and all of them would have to change. The identity can hold it without that.

## Consequences

The cases come first and are seen to fail.

1. **Twenty status cases:** each way to name a wrong check, a name that comes later in the answer, a planted defect of a planted defect, a circle and a way into one, a rejected check, three ways to break rule 2, the order of the refusals, and a key written out by hand.
2. **Twenty planted defects for each kernel,** one for each part of the rules that could be left out or turned round.
3. **One run case** in which a planted defect is checked and its result shows the check.
4. **`tools/host.py` makes keys too,** for dodona's older report on its model checks. It shares the function with the reference, so the two can't differ.
5. **The provider kit's rule about a fixture follows.** It refused a planted defect of a planted defect in the small project that a provider's author writes. Now the names only have to come to an obligation that isn't one, as in rule 1.
6. **Claim C37** needs a recorded run, because its files change.

## What would show this wrong

- A check counts as shown able to fail, and its own provider's answer holds no planted defect of it.
- Nobody asks whether a check can fail, because planted defects name each other.
- A result that was made for one check counts for another.
- A provider that keeps to the protocol is refused.

## Acceptance

Accepted as written at `2490a662c41ca155491c496face0f790dbfee48a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/kernel-four` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "`expect` is `holds` with a `defect_of`, and `violated` without one." The key was sealed on #165 before the reviewer started (comment 8150766008, SHA-256 `472b1b4469e0393c38f11c220f4b99ca60044deae96bb7d07090182aba690a0b`) and revealed with the full review after it (comment 8150840097).
