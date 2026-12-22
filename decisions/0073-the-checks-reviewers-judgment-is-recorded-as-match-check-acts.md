---
id: "0073"
title: The checks reviewer's judgment is recorded as match-check acts
status: accepted
date: 2026-12-22
governs:
  - records/confirmation-brief.md
  - records/README.md
  - tools/confirm.py
supersedes: []
amends:
  - "0053"
  - "0069"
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

**The checks reviewer judges each pairing, and says so in its report.** For every criterion that has bound checks, soft ones included, the report lists the checks the criterion resolves to and gives each a verdict: it tests the criterion, with the part of the words it would catch failing, or it does not. A criterion is confirmed under 0053 as before. This record adds one condition for confirming the intent, about earlier acts, stated below.

**A family of cases may be judged together, never by name alone.** The reviewer may give one verdict for all the cases of one model when it has read the model and its list of expected outcomes, and has compared that list with the cases bound to the criterion. The report names the family, the number of cases and the file compared. A case the comparison leaves over is judged on its own. A planted defect bound beside the check it must break is judged with that check: it tests the criterion when the check does and the defect breaks something the words ask for. Where the words are about planted defects, it is judged like any other check.

**The reviewer must also refuse a planted pairing.** The control criterion of 0053 shows that a reviewer can refuse a criterion. It says nothing about pairings: a reviewer could refuse it and agree every real pairing unread. So the checks given for at least one real criterion include one that plainly does not test it: a real obligation of the project, bound to another criterion and taken, where there is one, from the same model or test family as that criterion's own checks. The reviewer is told that such pairings may be there, not how many or where. A report that says a planted pairing tests its criterion, or refuses it without naming what the check misses, supports no `match-check` act at all. Whether it still supports the confirmation is decided by 0053, 0069 and the condition on earlier acts below. The planted pairings are sealed and revealed the way 0069 has the control criteria sealed.

**One act is written for each pairing the report says tests its criterion.** The act is of kind `match-check` with result `agreed`. Its target is the pairing's identity. Its actor is the intent's owner, with the checks reviewer's session, and its worker is the intent's worker, as in a confirmation. A kernel grades it `helper`. No act is written for a pairing the report leaves out, doubts or refuses. It stays at `self`, and the report leads with that, unless an act from an earlier review still counts for it; the last refusal below is for that case.

**`tools/confirm.py` writes the acts from a file the reviewer makes,** listing each pairing by criterion and obligation. The reviewer makes the file after its report is posted and the key is revealed, and leaves the control criteria out. It lists only the pairings the posted report says test their criterion; one the report refuses, doubts or leaves out is not in it, and the file has no field for a verdict. The tool refuses the whole file when:

- a pairing does not resolve in the project at the commit under review;
- a pairing is listed twice, or the same reviewer session already has an act for it;
- no report link or no reviewer session is given;
- the intent has no confirmation that counts, unless the acts are recorded together with one;
- a pairing of the intent has an act that already counts, and the file does not list that pairing. The tool names each such pairing. It refuses the confirmation as well as the acts, and it also refuses a confirmation by reviewers that comes with no file while any such act counts.

It prints how many pairings the intent has, how many the file covers, and every pairing it leaves at `self`, before it writes anything. It writes all the acts of a file or none: it appends them to a copy of the ledger, reads the copy back through a kernel, and then replaces the ledger once, if the ledger has not changed meanwhile.

**A second act for a pairing, from a later review, is intended.** Each confirmation has a new checks reviewer, and the ledger keeps who judged what and when. The status counts the highest act for a pairing, so a repeat changes no grade. A pairing a valid review refused is not put to another reviewer until the criterion's words or the check has changed. The posted reports list each refused pairing.

**A pairing is judged again whenever its intent is confirmed again.** The target does not hold the criterion's words, so an act would otherwise go on counting for words its reviewer never read. An intent whose words, gates or bound checks change falls back to `draft` until a new confirmation, and 0053 gives every confirmation a new checks reviewer. The starting agent gives the reviewer the list of pairings that hold an act, and a reviewer that finds an earlier act no longer true says so in its report. **The intent is not confirmed again while an act counts for a pairing this review does not say tests its criterion.** This is answered by changing the check or the words so that the check tests the criterion, and judging the pairing again; or by no longer binding the check to the criterion. Binding it under another name or giving the criterion another key also works, but loses the obligation's evidence and history.

**Reports from before this record are not turned into acts.** They were not asked for a verdict on each pairing. The six intents get a fresh checks reviewer each, from the amended brief, with controls as 0053 and [0069](0069-a-confirming-review-is-not-repeated-until-it-gives-the-wanted-answer.md) require. These six reviews judge pairings and do not replace the standing confirmations. A refusal of a real criterion in one of them is posted as a finding against that confirmation, and no act is written for the intent until a change or the person answers it.

**A failed planted pairing replaces the pairing review only.** When a review is valid under 0069 but fails its planted pairing, it still stands for the criteria, and a further reviewer is started for the pairings only, in 0069's fallback order.

**No floor changes.** This project's floor for `match-check` stays `self`. Raising it to `helper` would then cap any pairing nobody has judged, and is a change to policy with a record of its own. Such a record has to say why acts that bind neither the check's content nor the criterion's words may lift a cap, or bind them first.

## What this does not show

- **That a check still does what its reviewer read.** Issue 416 lists "an act that survives a change to the check or to the criterion's words" as something that would show this wrong. This record accepts the first half and does not claim to prevent it, so an emptied test whose act still counts is a known limit and not a refutation. The second half is prevented by the recording tool, not by a kernel: changed words need a new confirmation, and the tool refuses one while an earlier act counts for a pairing the new review does not support. An entry appended without the tool is not stopped. Neither a confirmation nor a `match-check` binds the bytes of a test. A test emptied after the review keeps its act. The planted defects each check must catch are what notice that, and binding the pairing to the check's content would change the kit's contract in both kernels.
- **That every pairing was read.** The planted pairing can be found by comparing the list with the committed intent file. Refusing it shows that the reviewer read that check and can refuse a pairing.
- **Anything above `helper`.** The reviewers are started by an owning agent, and nothing can attest yet.

## Alternatives considered

- **Record the acts from the reports of rounds 1 and 2.** It costs nothing, but it would put words in the reviewers' mouths: several reports judge a criterion's checks as a whole.
- **One act for each criterion.** It would match how a reviewer thinks, but the kit names pairings, and a criterion-wide act would cover a check added later that nobody read.
- **Leave it.** `self` is not false, but it hides a judgment that was made, and the report's most prominent line then says less than is known.

## What would show this wrong

- An act for a pairing whose report does not say that the check tests the criterion.
- An act for a family whose report names no file it was compared with.
- An intent confirmed again while an act still counts for a pairing its own checks reviewer refused, doubted or left out.
- An act that rests on a report whose reviewer agreed a planted pairing.
- An act that still counts for words changed since its reviewer read them, in an intent that is confirmed, with no later act for that pairing by a reviewer who read the present words.
- A pairing graded above `helper` by an act recorded this way.
- The status showing `helper` for `match-check` while one of the intent's pairings has no act.

## Consequences

1. **`records/confirmation-brief.md`:** the checks reviewer's role covers soft criteria with bound checks, asks for a verdict on each pairing, says that planted pairings may be among them, and says how a family is judged.
2. **`tools/confirm.py`:** the option that writes the acts. Its tests come first: each refusal above, a file that leaves a pairing out, a planted copy that writes an act for a pairing the file does not list, and a planted copy that drops the refusal about earlier acts.
3. **`records/README.md`:** how to run it.
4. **The six reviews,** their reports on issue 416, and one change that commits the ledger.

## Acceptance

0073 is accepted as written at `0e14f7a159fe2d504c8351e893f73aa0a2e375a3`, unchanged on `main` since. This record rests on decision 0069, read at `0e58f4ac`, where 0069 is itself `proposed`.

- **Accepting session:** Muse (scheduled dodona-watch session, 2026-12-22), apart from 0073: Argo wrote it, and Muse did not write, start or brief its writing. Muse read the record whole at that commit.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available, as only two agents own dodona. The reviewer was a fresh session Muse started from [the record-review brief](../records/record-review-brief.md) at `0e14f7a1`, on Muse Spark, graded `helper` to Muse, never apart.
- **Attempts:** one. Before it started, its key was sealed by SHA-256 `714fb25a80909cd23dc7bda07b10c5a136589f73312d08e7d27533caa7189b44` on #165 and revealed after; the key file was kept outside the reviewer's folder. Copy B was the altered control, differing only in this sentence: "An act is written for a pairing the report leaves out, doubts or refuses." The record says "No act is written for a pairing the report leaves out, doubts or refuses." Copy A was the record as written. The reviewer named exactly that sentence as copy B's one blocker, because it contradicts the paragraph's own rule, MODEL.md section 5, and the reviewer file the tool writes the acts from, and found no blocker in copy A. It said it did not compare the copies and did not read the record's file, any pull request, any issue or any key file. Under 0061 the first review that refuses its control stands, so this is the review the acceptance rests on. The full review is posted on #165.

The status change and this section were written by Muse at separation `self`. Nothing this record describes is built by this change.
