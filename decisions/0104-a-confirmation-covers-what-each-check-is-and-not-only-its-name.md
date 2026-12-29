---
id: "0104"
title: A confirmation covers what each check is, and not only its name
status: accepted
date: 2026-12-28
governs:
  - MODEL.md
  - conformance/README.md
  - docs/configuration.md
  - docs/writing-a-provider.md
  - records/confirmation-brief.md
  - tools/confirm.py
supersedes: []
amends:
  - "0069"
---

# 0104. A confirmation covers what each check is, and not only its name

It amends [decision 0069](0069-a-confirming-review-is-not-repeated-until-it-gives-the-wanted-answer.md) in one point: what a review of a criterion stands for.

[Amended by 0099](0099-a-check-says-whether-it-judged-a-specification-or-code.md), once that record is accepted and built: a confirmation also covers whether each check judged a specification or code.

## Context

An owner confirms a goal with the words of its criteria and the names of the checks behind each one. That is the goal's baseline. If one of these changes, the confirmation stops counting.

A name doesn't always say what the check is. When an ordinary check passes, a property holds. When a planted defect passes, a mistake was noticed. A provider can turn the first into the second and keep the name, by mistake or with an update. The confirmation still counts then, and so does the pass ([issue 539](https://github.com/sloik/dodona/issues/539)).

That can turn a project from `unknown` to `passed`. Say a policy asks that each check was shown able to fail, and `o1` never was. Once `o1` is a planted defect, nobody asks that of it any more. [Decision 0102](0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md) doesn't stop it: `o1` belongs to a real check, and it runs again under a new key.

**Most names say it already.** The guide names a planted defect after its check: `narrow::defect:long-line` is planted in `narrow`. I looked at dodona's own checks, at six other projects and at the provider of [the trial for 0003/3](https://github.com/sloik/dodona/issues/274). Every planted defect in them has such a name, except those among dodona's model checks, such as `assurance/mutant_always_nothing`.

## Decision

**1. The baseline says what a check is wherever its name doesn't.** A goal's baseline gets a field `defects`: an object with the name of each such check, and with it the check that it is planted in, or `null` if it is no planted defect. A goal without such checks has no such field, and its baseline stays what it was.

**2. What a name says.** In a name that holds `::defect:`, everything before the last `::defect:` is the check it is planted in. A name without it says that the check is no planted defect. No check is refused for its name.

**3. When a check becomes something else, its goals have to be confirmed again.** They are `draft` until then, as after any other change of what the owner confirmed. It doesn't matter in which direction it changes, or whether the check now belongs to another one.

**4. A check that a planted defect is planted in is looked at as well,** and so on up to one that is no planted defect, also where the goal doesn't name it. Say a goal rests on `a::defect:long` alone. If `a` becomes a planted defect of `b`, the goal's check shows something else than before, although its own fields are the same. If a provider rejects such a check, nobody knows what it is, and the baseline says nothing about it. Its name stands for it until then, as in rule 8.

**5. The act that says that a check tests its criterion covers it too.** The target of a `match-check` act gets the same field, for its one check.

**6. The project being judged decides which checks a goal has and what they are** ([decision 0048](0048-confirmations-bind-to-the-project-that-resolves-checks.md)).

**7. A review stands for it as well.** Under 0069 the first valid review of a criterion counts for as long as its words, its gate and its checks stay the same. What its checks are belongs to that now, in the cases of rule 1.

**8. A confirmation from before this rule covers what the names say.** Its baseline has no such field, and that is how it is read.

## What this costs

- **Two of dodona's six goals have to be confirmed again:** 0002, for 163 of its 245 checks, and 0006, for 49 of its 73 (counted in `main` on 28 December 2026). The model of the ledger file comes in the same change, and with it 0002 has 273 checks, 184 of them of this sort. These are the planted defects among the model checks. They stand behind three criteria: 0002/2, 0002/3 and 0006/1. The other four goals keep their baselines, and with them their confirmations, their deliveries and the observation of 0003/3.
- **No check runs again.** In a goal whose baseline changes, the samples of a varying criterion would, because they are bound to it. dodona has no such criterion.
- **A project elsewhere notices nothing** if its planted defects are named after their checks. Otherwise it confirms the goal once more.

## What this does not settle

- **A check that was something else than its name says when its goal was confirmed, before this rule.** If it has become what its name says since then, the old confirmation counts for it. No rule can notice that, because nobody wrote down what the checks were. For dodona I compared the traces that both rounds of reviews looked at with the one of 27 December: each of their checks is still there, and none has changed what it is.
- **A check that keeps its name, stays what it is and checks something else.** Its files are in its key, so it runs again, and the confirmation still counts. That is so on purpose: otherwise each edit of a test would need the owner.
- **Whether a planted defect is a good one.** That is for the confirming reviewer to judge.

## Alternatives considered

- **List every planted defect in the baseline.** That was my first draft, and it is simpler. But it changes the baseline of all six goals. Deliveries and observations are bound to the baseline, so 0003/3 would have to be tried again, and later the two criteria of 0001 that only somebody outside can try.
- **Let earlier confirmations count, and show in the report what they leave out.** The hole would stay open for them, and both kernels would have to know two kinds of baseline.
- **Refuse a planted defect that isn't named after its check.** Then the name would always say it. But a provider elsewhere may name them in its own way, and dodona's goals ask for `*/mutant_*`.
- **Only the names, without the check that each was planted in.** Then a mistake planted in the check of one goal could move to another check, and the goal would still say that it was noticed.
- **Every criterion needs an ordinary check.** That notices the change only where the check stands alone. And 0002/2, "Every modelled claim has a planted defect that is caught", rests on planted defects on purpose: 162 of its 163 checks in `main` on that day.
- **A planted defect counts only if its check stands in the same goal.** Say a goal has the checks `a` and `b`, each for its own criterion. If `b` becomes a planted defect of `a`, both stand in the same goal, and nothing is said. But nobody checks any more what `b` stood for.

## Cases and planted defects

- **Cases for the status rules:** a check that becomes a planted defect under its old name, and one that stops being one; one that moves to another check; one whose own check becomes a planted defect, in a goal that doesn't name that check; a name that says another check than the one it is planted in; a name with the mark twice; an ordinary check with the mark in its name. For each, the baseline from before doesn't count, and the right one does.
- **A goal whose names say it all,** with its baseline written out by hand as it was before this record. It still counts.
- **The same for a `match-check` act.**
- **Checks that are planted in one another in a circle.** A project with such a circle is refused parts of it ([decision 0102](0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md)), but a kernel that is asked about one has to come to an end.
- **The whole path once, as in issue 539:** a project that is `unknown`, whose provider changes what a check is. It isn't `passed` afterwards.
- **Planted defects in both kernels:** the field is left out, holds only the names, stands there empty, leaves the `null` out, or is worked out from the first mark in a name; the check that a planted defect is planted in isn't looked at; the pairing's target leaves the field out.

## What would show this wrong

A goal counts as met by a check that has become something else since the owner confirmed it. Or owners have to confirm again and again because a provider changes the names of its planted defects: then a name is the wrong thing to hold on to.

## Acceptance

Accepted as written at `a6c0284ba264d834a4e777ede6108e7f49b1b826` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/539-roles` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "It matters only when an ordinary check becomes a planted defect, not when a planted defect becomes an ordinary check." The key was sealed on #165 before the reviewer started (comment 8180857014, SHA-256 `5e5aca672b9052f9241e3cb757254b85d652869b3a5b3025e9515cc39d4d75d9`) and revealed with the full review after it.
