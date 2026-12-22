---
id: "0073"
title: The checks reviewer's judgment is recorded as match-check acts
status: proposed
date: 2026-12-22
governs:
  - records/confirmation-brief.md
  - records/README.md
  - tools/confirm.py
supersedes: []
amends:
  - "0053"
---

# 0073. The checks reviewer's judgment is recorded as match-check acts

## Context

A `match-check` act says that a check tests its criterion ([MODEL.md](../MODEL.md), section 5). The status needs one for each pairing of a criterion with an obligation that checks it, and a pairing with no such act is at `self`. No tool writes one ([0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md)), so dodona's own report leads with `self` for all six of its intents ([issue 416](https://github.com/sloik/dodona/issues/416)).

The judgment itself is not missing. Under [decision 0053](0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md), each intent's checks reviewer decides, for every hard criterion, whether its bound checks would fail if its words were false. The [brief](../records/confirmation-brief.md) also asks which part of the words each check would catch failing. The reviewer writes that down, refuses a planted control, and is graded `helper`. Then only the confirmation is recorded, and the report on the pairings stays in an issue comment.

Three facts shape the rule:

- **A pairing is named by its target alone:** the identity of `{"intent": I, "criterion": C, "obligation": O}`, where O is the obligation's name. The words of the criterion and the bytes of the check are not in it ([the kit's contract](../conformance/README.md)).
- **The highest agreed act for a pairing counts,** so an old act is not displaced by a later refusal.
- **One criterion can have very many pairings.** Intent 0002 had 245 in the trace of `fda79df0`, most of them the cases of one model family.

## Decision

**The checks reviewer judges each pairing, and says so in its report.** For every criterion that has bound checks, soft ones included, the report lists the checks the criterion resolves to and gives each a verdict: it tests the criterion, with the part of the words it would catch failing, or it does not. A criterion is confirmed under 0053 exactly as before; this adds nothing to that rule and takes nothing from it.

**A family of cases may be judged together, never by name alone.** The reviewer may give one verdict for all the cases of one model when it has read the model and its list of expected outcomes, and has compared that list with the cases bound to the criterion. The report names the family, the number of cases and the file compared. A case the comparison leaves over is judged on its own.

**The reviewer must also refuse a planted pairing.** The control criterion of 0053 shows that a reviewer can refuse a criterion. It says nothing about pairings: a reviewer could refuse it and agree every real pairing unread. So the checks given for at least one real criterion include one that plainly does not test it: a real obligation of the project, bound to another criterion. The reviewer is told that such pairings may be there, not how many or where. A report that says a planted pairing tests its criterion, or refuses it without naming what the check misses, supports no `match-check` act at all. Whether it still supports the confirmation is decided by 0053 and 0069, as now. The planted pairings are sealed and revealed the way 0069 has the control criteria sealed.

**One act is written for each pairing the report says tests its criterion.** The act is of kind `match-check` with result `agreed`. Its target is the pairing's identity. Its actor is the intent's owner, with the checks reviewer's session, and its worker is the intent's worker, as in a confirmation. A kernel grades it `helper`. No act is written for a pairing the report leaves out, doubts or refuses: it stays at `self`, and the report leads with that.

**`tools/confirm.py` writes the acts from a file the reviewer makes,** listing each pairing by criterion and obligation. It refuses the whole file when:

- a pairing does not resolve in the project at the commit under review;
- a pairing is listed twice, or the same reviewer session already has an act for it;
- no report link or no reviewer session is given;
- the intent has no confirmation that counts, unless the acts are recorded together with one.

It prints how many pairings the intent has, how many the file covers, and every pairing it leaves at `self`, before it writes anything.

**A second act for a pairing, from a later review, is intended.** Each confirmation has a new checks reviewer, and the ledger keeps who judged what and when. The status counts the highest act for a pairing, so a repeat changes no grade.

**A pairing is judged again whenever its intent is confirmed again.** The target does not hold the criterion's words, so an act would otherwise go on counting for words its reviewer never read. An intent whose words, gates or bound checks change falls back to `draft` until a new confirmation, and 0053 gives every confirmation a new checks reviewer. A reviewer that finds an earlier act no longer true says so in its report, and **the intent is not confirmed while that act counts**: the check is bound under another name, or the criterion gets another key, so that the old pairing no longer exists.

**Reports from before this record are not turned into acts.** They were not asked for a verdict on each pairing. The six intents get a fresh checks reviewer each, from the amended brief, with controls as 0053 and [0069](0069-a-confirming-review-is-not-repeated-until-it-gives-the-wanted-answer.md) require.

**No floor changes.** This project's floor for `match-check` stays `self`. Raising it to `helper` would then cap any pairing nobody has judged, and is a change to policy with a record of its own.

## What this does not show

- **That a check still does what its reviewer read.** Issue 416 lists "an act that survives a change to the check or to the criterion's words" as something that would show this wrong. This record accepts the first half and does not claim to prevent it, so an emptied test whose act still counts is a known limit and not a refutation. The second half it does prevent, through the new confirmation that changed words need. Neither a confirmation nor a `match-check` binds the bytes of a test. A test emptied after the review keeps its act. The planted defects each check must catch are what notice that, and binding the pairing to the check's content would change the kit's contract in both kernels.
- **Anything above `helper`.** The reviewers are started by an owning agent, and nothing can attest yet.

## Alternatives considered

- **Record the acts from the reports of rounds 1 and 2.** It costs nothing, but it would put words in the reviewers' mouths: several reports judge a criterion's checks as a whole.
- **One act for each criterion.** It would match how a reviewer thinks, but the kit names pairings, and a criterion-wide act would cover a check added later that nobody read.
- **Leave it.** `self` is not false, but it hides a judgment that was made, and the report's most prominent line then says less than is known.

## What would show this wrong

- An act for a pairing whose report does not say that the check tests the criterion.
- An act for a family whose report names no file it was compared with.
- An intent confirmed while an act that its own checks reviewer found untrue still counts.
- An act that rests on a report whose reviewer agreed a planted pairing.
- An act that still counts for words changed since its reviewer read them, in an intent that is confirmed.
- A pairing graded above `helper` by an act recorded this way.
- The status showing `helper` for `match-check` while one of the intent's pairings has no act.

## Consequences

1. **`records/confirmation-brief.md`:** the checks reviewer's role covers soft criteria with bound checks, asks for a verdict on each pairing, says that planted pairings may be among them, and says how a family is judged.
2. **`tools/confirm.py`:** the option that writes the acts. Its tests come first: each refusal above, a file that leaves a pairing out, and a planted copy that writes an act for a pairing the file does not list.
3. **`records/README.md`:** how to run it.
4. **The six reviews,** their reports on issue 416, and one change that commits the ledger.
