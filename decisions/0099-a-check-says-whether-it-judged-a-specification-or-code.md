---
id: "0099"
title: A check says whether it judged a specification or code, and a model alone gives the code no level
status: accepted
date: 2026-12-28
governs:
  - MODEL.md
  - conformance/README.md
  - conformance/kernel/
  - conformance/project/
  - docs/configuration.md
  - docs/writing-a-provider.md
  - intents/README.md
  - protocol/evidence-record.schema.json
  - protocol/messages.schema.json
  - protocol/project-evidence.schema.json
  - protocol/project-intent-criteria.schema.json
  - protocol/project-status.schema.json
  - protocol/status.schema.json
  - providers/intents/intents_md.py
  - providers/intents/provider.py
  - providers/tlc/provider.py
  - records/confirmation-brief.md
  - tools/confirm.py
  - tools/use.py
supersedes: []
amends:
  - "0055"
  - "0069"
  - "0104"
---

# 0099. A check says whether it judged a specification or code, and a model alone gives the code no level

It amends [decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md), rule 5: one of the doubts named there goes for one case. It also amends [decision 0104](0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md): what a check is includes its kind, so a confirmation covers that too. And it amends [decision 0069](0069-a-confirming-review-is-not-repeated-until-it-gives-the-wanted-answer.md): a review stands for the kinds and for the owner's declaration as well.

## Context

[Decision 0012](0012-spec-to-code-conformance-is-an-explicit-seam.md) names the false claim that dodona exists to prevent: a report shows an implementation as verified when only its model was checked. Today a report can do that. The results of a model checker reach it like all others. A criterion with nothing else behind it shows the level `bounded`, and no word says that nobody looked at code.

- **MODEL.md has the right rule already.** The link from the specification to the code is always evaluated, and it is `none` if nothing is reported for it. An owner can declare it not applicable, in the baseline that they confirm.
- **No kernel can apply it.** An obligation doesn't say whether its answer is about a specification or about code, and its files don't tell either: a Node test names its own test file as its specification.
- **Nobody can write the owner's declaration.** The messages have a place for it, `not_applicable`, and a confirmation covers it. But the reader of the intent files refuses it, and no status rule reads it. A project whose own provider sends one stays `unknown`, with the doubt `a criterion declares what no status rule reads`.

In this repository's whole report it concerns 1 criterion of 19: criterion 1 of intent 0006, with 68 model checks and nothing else behind it. In the report of the model run alone there are two more, criteria 2 and 3 of intent 0002. Their words are about models, so here the level misleads nobody. In a project with a model and code it would.

## Decision

**1. The kind of an obligation says what its answer is about.** A provider may now give the kind `specification`: the answer is about a specification and says nothing about code. The kind `check` says that it is about files that the project runs or delivers. The word is the provider's own. The model checker's provider in this repository says `specification` from this change on.

**2. The kind stands in the key,** where every key says `check` today. So a provider that changes its word gets a new key, and an old pass doesn't change its meaning. The key of a `check` stays what it was.

**3. A level for the code needs a check that looked at code.** That is one of the kind `check`, or `conformance` once a kernel asks for it, that is no planted defect. A planted defect shows that a check notices a mistake. Whether the code has one, it doesn't say. If a criterion has a check of any other kind and none that looked at code, its shown level is `none`. A build is no such check either. Otherwise the level is worked out as before, also for a criterion that rests on nothing but planted defects of checks of code. Only the checks count that the criterion has in the project being judged ([decision 0048](0048-confirmations-bind-to-the-project-that-resolves-checks.md)): a check of code in another scope gives this one no level.

**4. An owner can say that a criterion is about the specification itself.** The criterion in the intent file then holds `"not_applicable": ["specification-code"]`, and its level is worked out as before, also when the list names another link beside this one. That counts only while the baseline that holds it is confirmed, by an act that confirms it today under the policy's floor. Until then the level stays `none`. The reader and the provider of the intent files hand the list on, and the table of criteria shows it.

**5. The report shows both.** `no_code_checked` names each criterion that rule 3 concerns, with the level that its checks reach and whether the owner's declaration counts. `tools/use.py` says it in a sentence. The kind of each check stands in the report already, in the key of what was judged.

**6. What contradicts itself is refused** as `bad-answer`:
   - a `not_applicable` that isn't a list of at least one link, each once, out of `specification-code`, `code-runs` and `runs-world`. Today a kernel drops a repeated entry without a word, and the message schema allows one, and an empty list;
   - a kind that the protocol doesn't know;
   - a planted defect of another kind than the check that it names. If its provider rejects that check, there is no kind to compare. This is asked last, once each name is known to stand there only once.

**7. Only the kinds `check` and `specification` are put to `obligation.check`.** For `build` and `conformance` nobody offers a check yet (`check-not-offered`), and no sample is booked for one. `dodona check`, which judges one obligation that it is given, does what it is told.

[Amended by 0100](0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md), once that record is accepted and built: an obligation of the kind `conformance` is put to `conformance.check`, by `run` and by `dodona check`.

**8. The doubt goes for one case only:** a list that holds `specification-code` alone, on a criterion that `no_code_checked` names. It goes there also before the declaration is confirmed, because then the intent is a draft and says so. No rule reads the other two links, and beside a check of code this one has no meaning. If another criterion or another field gives cause for the same doubt, it stays.

**9. What an exception or an observation changes counts first.** Which gate a criterion has, and whether an observation has closed it, is settled as before. Rules 3 and 4 are asked after that. A deferred criterion that an observation has closed still shows `asserted`, because somebody looked at the thing itself, and `no_code_checked` names no criterion whose gate is `deferred`.

**10. A confirmation covers the kind of each check.** Otherwise a provider could turn `specification` into `check` under the same name, and the criterion would have its level without a word from the owner. A goal's baseline gets a field `kinds`: an object with the name of each check whose kind isn't `check`, and with it the kind. It covers the same checks as the field `defects` of decision 0104, so also the ones that planted defects are planted in. A goal without such checks has no such field, and its baseline stays what it was. The target of a `match-check` act gets the same field for its one check, and a review under [decision 0069](0069-a-confirming-review-is-not-repeated-until-it-gives-the-wanted-answer.md) stands for the kinds as well. It also stands for the declaration of rule 4.

## What can change for a project

A criterion's checks decide whether it is met, as before. Nothing changes for a project whose providers say `check` for all their checks and whose goals declare nothing. Otherwise:

- **A criterion with nothing but checks of a specification shows `none`.** Its level comes back once its owner declares rule 4 or a check of code joins it.
- **A goal is a `draft` until it is confirmed again,** once its provider says `specification` for one of its checks. Those checks run again.
- **A project that is `unknown` only because of a declaration** as in rule 8 becomes `passed`.
- **A check of the kind `build` or `conformance` doesn't run any more,** and an old result doesn't count for it, because its key says another kind. A criterion that rests on one isn't met. I know of no provider that gives one.
- **A project gets no report** if its provider gives one of the answers of rule 6.

## What it doesn't catch

- **A provider that calls the check of a model `check`.** Nobody but the provider knows. The guide says which word to use, and the provider kit can't tell.
- **Whether a test beside a model has anything to do with it.** A criterion with a model check and a unit test shows the weaker level of the two. That the code behaves like the model is another question, and only a conformance check would answer it.
- **An owner who declares it wrongly.** That is the owner's word, like the rest of a baseline.

## What it costs

- **Two of dodona's six goals have to be confirmed again,** 0002 and 0006, for the same three criteria as after decision 0104: 0002/2, 0002/3 and 0006/1. One round after both changes does for both.
- **All 266 model checks run again once on `main`,** about two hours, because their key says another kind.
- **Criterion 1 of 0006 shows `none`** until somebody has confirmed the goal with its declaration. The goal's status doesn't depend on the level.
- **What this repository's own trace is held to changes.** The scripts that judge the model run and the combined trace of `main` refuse a report in which criterion 1 of 0006 shows another level than `bounded`. After this change it shows `none` until the goal is confirmed again, and a confirmation needs a trace. So the scripts would keep away the very trace that ends this. They now ask for what they were there to protect: the checks of the criterion reach `bounded`, and it shows that level if the declaration counts and `none` if it doesn't.
- **The cases with `not_applicable` change,** and one scenario. They give entries that the message schema refuses, and one gives an entry twice.
- **The report's schema has no place for a declaration** on a criterion whose gate an exception has changed, although both kernels already print one there. It gets that place.
- **The contract, the schemas** of the messages, the evidence, the report and the intent files, both kernels and the reference change. Claim C37 binds some of these files, so it needs a recorded run.

## Alternatives considered

- **The kernel works it out from the files.** It would guess, and take a test for a model or the other way round.
- **Only a note in the report, and the level stays.** The headline would go on saying too much. And a policy that asks for `bounded` would be content with a model.
- **A word in the provider's manifest.** One provider can have both: in a language with proofs, one proof is about a model and another about the code that is compiled.
- **A new field beside the kind.** Then two words could contradict each other.
- **The kind stays out of the key.** A provider could then turn an old pass about a model into one about code, and nothing would run again.
- **The kind stays out of the confirmation.** The check would run again under its new key and pass, and the criterion would show the level of a check of code that its owner never saw.
- **A planted defect of a check of code counts as a look at code.** Say a criterion rests on a model and on the planted defects of a test, but not on the test itself. If the test fails, the criterion doesn't notice, and the report would still say that code was looked at.

## Cases and planted defects

- **Cases for the level:** a criterion with only model checks; the same with the declaration confirmed, not confirmed, and confirmed below the policy's floor or by somebody else; the confirmed declaration beside another link, and another link alone; one with a test beside the model check, with and without the declaration; one with a planted defect of a test beside the model check, and one with nothing but such planted defects; one with a model check and a build; one with scopes, a model check in the scope that is judged and a test in the other; one with no check at all, and one whose check the project doesn't have; a deferred one that an observation has closed, and one whose schedule is open; a gate that an exception has changed from `deferred` to `hard`, and back; one whose model check failed; one whose check doesn't say its kind.
- **Cases for the declaration:** each of the other two links, alone and beside `specification-code`; an unknown link, an empty list, a link given twice; a project that is `unknown` for this doubt alone; the same with a second criterion that gives the same doubt for another field; the declaration beside a check of code, on a criterion without checks and on a deferred one.
- **Cases for the kind:** an unknown one; a planted defect of another kind; one whose check is rejected; obligations of the kinds `build` and `conformance` under a binding that offers `obligation.check`; a pass from before its provider changed the word.
- **Cases for the confirmation:** a check that turns from `specification` to `check` under its old name, and back; the same for the target of a `match-check` act; a goal whose checks are all of the kind `check`, with its baseline as before.
- **From the intent file to the report:** the real criterion 1 of 0006 with its declaration, before and after its goal is confirmed. The shipped provider has to give what the reader of the intent files reads, and both refuse each wrong list.
- **Planted defects in both kernels:** the kind is ignored; the key says `check` for each kind; a declaration that nobody confirmed counts; a declaration counts although it names another link; a declaration counts although code was checked; a planted defect counts as a look at code; a criterion without checks counts as one about a specification; the checks of another scope count; the doubt goes for every link; `obligation.check` is asked about an obligation of the kind `conformance`; `no_code_checked` lacks a criterion or gives another level; the baseline or the pairing's target leaves the kinds out.

## What would show this wrong

A report gives a criterion a level although only a model was checked and no owner declared anything. Or owners have to declare it for nearly every criterion: then the default is the wrong way round.

## Acceptance

Accepted as written at `d24266a986ecddb8785f02d1e7de77fb8d8f371c` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/0099-kinds` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "If a criterion has a check of any other kind and none that looked at code, its shown level is worked out as before." The key was sealed on #165 before the reviewer started (comment 8180857014, SHA-256 `d8e9b3fbff5463396a33dbe03032027c0315d765794a2ec80e570367586fd0fe`) and revealed with the full review after it.
