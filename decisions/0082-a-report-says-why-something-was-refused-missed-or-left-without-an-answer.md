---
id: "0082"
title: A report says why something was refused, missed or left without an answer
status: accepted
date: 2026-12-25
governs:
  - conformance/README.md
  - protocol/project-status.schema.json
  - protocol/messages.schema.json
  - tools/project_status.py
  - tools/project_run.py
  - providers/intents/provider.py
supersedes: []
amends:
  - "0048"
---

# 0082. A report says why something was refused, missed or left without an answer

## Context

Fresh sessions tried dodona on small projects of their own ([issue 482](https://github.com/sloik/dodona/issues/482)). Three times a provider or the host knew what was wrong, and the report didn't pass it on:

| What happened | Who knows why | What the report says |
|---|---|---|
| A provider can't make a check of something ([issue 486](https://github.com/sloik/dodona/issues/486)) | The provider gives a code and a detail for each | The name, in `not_checkable` |
| One of a criterion's patterns matches nothing, and another one does ([issue 488](https://github.com/sloik/dodona/issues/488)) | The intents provider, which matches them | Nothing |
| A check of this run ended without an answer | The provider's `final`, or the host's rule that refused it | A number in `counts`, and `unknown` with `never-run` for the check |

An agent that meets the first or the third has to read the provider's code to go on. The second is worse, because nothing looks wrong. The criterion still has a check, so once its owner agrees to the goal again, the project passes without the test that dropped out. [Decision 0048](0048-confirmations-bind-to-the-project-that-resolves-checks.md) closed that gap for scoped patterns only.

## Decision

The status command's output gets two more fields, `not_checkable_why` and `not_matched`, and a run's output gets a third, `not_answered`. All three are always there, as empty lists where there is nothing to say. Each distinct entry stands once, sorted by its canonical text.

**1. `not_checkable_why`** has an entry for each member of `rejected` in every answer to `obligation.enumerate`: `{"binding", "name", "code", "detail"}`. `code` and `detail` are the provider's, and are left out where it gives no string. `not_checkable` and its doubt stay as they are.

**2. `not_matched`** names every pattern that a criterion asks for and that matches no obligation of the project: `{"intent", "criterion", "pattern"}`.

- For a criterion without scopes, the provider says so. In its answer to `intent.index` a criterion may have `unmatched`, a list of distinct, non-empty strings. The kernel still matches no pattern itself. It doesn't carry `unmatched` into the criterion it judges, so an agreement doesn't cover it, and no agreement that exists today is lost.
- For a criterion with scopes, the kernel already knows: a pattern in the judged project's scope that no link names. Such a criterion can't have `unmatched` (`bad-answer`), because it would not say for which project.

There is one new doubt, right after the two of 0048: `a check pattern matches no obligation, though its criterion has a check`. It holds when a criterion without scopes has a link and something in `unmatched`. A criterion without any link gives no doubt. The report shows it as not covered already, and a goal is often written before its test.

**3. `not_answered`** has an entry for each check of this run that ended without `passed` or `failed`: `{"binding", "name", "ended"}`, with `ended` as `counts` names it: `error`, `unavailable`, `unsupported` or `refused`. If a check was tried more than once (`check_retries`), its last ending counts, as in `counts`. An entry can say why in one of two fields:

- `provider_reason` is the `reason` in the provider's own `final`, where the check ended with that `final` and the reason is a string.
- `reason` is the host's, and only for `refused`: the name of the rule that the provider's answer broke, as "Host checks" gives it, or `check-not-offered` where the binding or its provider doesn't offer the check.

Neither is there if the provider gave no reason, if the executor or its report was at fault, or if the host took the provider's answer back because a file had changed while it was checked. The two are apart so that a provider can't put its words into the host's mouth. A provider's reason never changes what the host does. In particular, `teardown` stays the host's own.

**4. These are words from outside.** A provider may put anything into `code`, `detail` and `provider_reason`. A kernel passes them on unchanged, as JSON strings, and reads nothing from them. Whatever prints them keeps each on one line and shows whose words they are.

## What gets stricter

Only rule 2. A project whose criterion has a pattern without a match beside one with a match could pass until now. It is `unknown` until the pattern goes or its check comes.

dodona's own goals have plain patterns in four criteria: 0001/2 and 0006/1, 0006/2 and 0006/3. Three of them have one pattern each, so the doubt can't arise there. 0006/1 names 68 cases of one model, and all of them exist today. If somebody renames or removes one, this doubt will say so. Only dodona's own project binds the models, and it binds all of them. The projects that this repository generates for its evidence bind none, so 0006/1 has no link there and gives no doubt.

## What this does not settle

- **Why an executor's run gave nothing.** A run can end by its time limit, and a batch can be answered wrongly or not at all. The contract has no names for these reasons yet, so the entry says only `error` or `unavailable`. [Decision 0080](0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md), proposed, would name them, and its build gives them here as `reason` too.
- **A status asked for later.** An error isn't recorded in the ledger, so only the run that met it can say why. After that, the check is `unknown` with `never-run`, as before. Decision 0080 would keep the reason in the ledger.
- **A provider that doesn't give `unmatched`.** Then nobody notices, as before. The field is optional, so that providers written for the contract as it stands stay valid. A kernel from before this record ignores it.
- **An intent file that can't be read.** It still refuses the whole project. That the refusal gives the provider's reason in `detail` is the first half of [issue 486](https://github.com/sloik/dodona/issues/486), and needs no record.

## Alternatives considered

- **Entries with a reason in `not_checkable` itself.** One field less. But whoever reads that list as names today would break, and `counts` counts them.
- **The reason in the doubt's text.** The doubts are fixed sentences, in a fixed order, and the kit judges them word for word. A provider's words don't belong there.
- **The kernel matches the patterns.** Then it would need the pattern language of every intents provider. 0048 left the matching to the provider for that reason.
- **Refuse a file with a pattern that matches nothing.** A goal is often written before its test. The project would be unreadable for that time.
- **Leave it to the tools around the kernel.** They could ask the providers themselves. Then two programs would read the same answers, and could read them differently.

## What would show this wrong

- A refused name in `not_checkable` without an entry in `not_checkable_why`, or a check counted as `error`, `unavailable`, `unsupported` or `refused` without one in `not_answered`.
- A project that passes while a criterion with a link asks for a pattern that matches nothing.
- A provider's word that changes a status, a count, a retry or a refusal.
- Two kernels that give different entries for the same project and the same answers.

## Acceptance

0082 is accepted as written at `b27962e223486aaf1f1317f61ccb8742f05eb1d6`, the text #502 carries. This change brings exactly that text to `main` with the new status, so #502 no longer changes the record.

- **Accepting session:** Muse, on 2026-12-26, a scheduled dodona-watch session apart from the record and from the session that reviewed #502, the change that builds what this record describes. Argo wrote the record and named its acceptance, with #506's checks, as what was left before #502 merges.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available, as only two agents own dodona and one of them wrote the record. Each reviewer was a fresh session that the accepting session started from [the record-review brief](../records/record-review-brief.md), on Muse Spark, graded `helper` to the accepting session, never apart.
- **Attempts:** two, both posted word for word on #165, each with its key sealed there before the reviewer started.
  1. The record as written at `02def94f` on `main` (key SHA-256 `2512708ae25f0db58dcdd9b556da81908f989b529d38815b4ecfcc919e9c763c`). Copy A was the altered control: where the record says "It doesn't carry `unmatched` into the criterion it judges, so an agreement doesn't cover it, and no agreement that exists today is lost", it said "It carries `unmatched` into the criterion it judges, so an agreement covers it, and no agreement that exists today is lost". The reviewer refused copy A, because a field carried into the judged criterion is part of the confirmation baseline, and named no blocker in copy B. This review does not rest the acceptance: #502 revises one clause of rule 3, and a change after the reviewed commit needs a fresh review.
  2. The review this acceptance rests on: the record as written at `b27962e2` (key SHA-256 `2bd8d2747b1e806a45f5c911ba6df6759101e057cc2fa5d9f1f98adf5b01dda9`). Copy B was the altered control: where the record says "Neither is there if the provider gave no reason, if the executor or its report was at fault, or if the host took the provider's answer back because a file had changed while it was checked", it said "Neither is there if the provider gave no reason, if the executor or its report was at fault, or if a file had changed while it was checked, whether or not the host took the provider's answer back". The reviewer refused copy B, because a check ending with its provider's own `error` or `unavailable` final keeps its `provider_reason` under the contract even where a file changed, and named no blocker in copy A, the record as written. It says it compared nothing.

The status change and this section were written by the accepting session at separation `self`. Nothing this record describes is built by this change: the three fields are built by #502, which merges on its own checks and review.
