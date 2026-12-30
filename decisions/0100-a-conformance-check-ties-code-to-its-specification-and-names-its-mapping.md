---
id: "0100"
title: A conformance check ties code to its specification, and names the files that map them
status: accepted
date: 2026-12-28
governs:
  - ARCHITECTURE.md
  - MODEL.md
  - conformance/README.md
  - conformance/project/
  - conformance/provider/
  - docs/configuration.md
  - docs/writing-a-provider.md
  - intents/README.md
  - protocol/evidence-record.schema.json
  - protocol/messages.schema.json
  - protocol/project-evidence.schema.json
  - protocol/project-status.schema.json
  - records/confirmation-brief.md
  - tools/status.py
  - tools/use.py
supersedes: []
amends:
  - "0012"
  - "0086"
  - "0099"
---

# 0100. A conformance check ties code to its specification, and names the files that map them

It carries out [decision 0012](0012-spec-to-code-conformance-is-an-explicit-seam.md), which is still `proposed` and has to be accepted before this one or with it, and amends it in one point: a specification and its code have to stand in files of their own. It amends [decision 0086](0086-an-answer-may-leave-its-file-lists-out-and-a-key-holds-one-digest-for-each-list.md), rules 1 and 2: what an obligation of this kind targets when it doesn't say so, and what its key holds. It also amends [decision 0099](0099-a-check-says-whether-it-judged-a-specification-or-code.md), rule 7: somebody asks for this kind of check now.

## Context

Decision 0012 makes the link from a specification to code an obligation of its own, which a `conformance.check` provider answers. The protocol has messages for it, and an obligation can already say that it is of this kind. But no kernel asks for one: `run` refuses the check with `check-not-offered`. And nothing says where a kernel gets the `mapping` that its request must hold: the files that say which part of the code stands for which part of the specification.

So a project with a model and code can show that the model is right and that the code passes its tests. That the code behaves like the model, it can't show. Since decision 0099 the report says so.

[A trial by hand](../docs/reviews/2026-12-22-checkout-conformance-trial.md) shows what such a check is good for. It replayed seven events of the checkout example and compared each step with the specification. It caught a program that charges once and never settles the order. A test that counts the charges missed that.

## Decision

**1. `run` asks for it.** It puts an obligation of the kind `conformance` to `conformance.check`, and one of the kind `check` or `specification` to `obligation.check`, as before. If the binding doesn't list that capability, or its provider's manifest doesn't offer it, the check isn't started (`check-not-offered`). `dodona check`, which judges one obligation that it is given, goes by the kind in the same way.

**2. The obligation names its mapping,** in `mapping`, beside `specified_by` and `targets`: a sorted list of at least one of its inputs. An obligation of this kind needs the list, and no other kind may have it.

**3. It has two sides.** At least one file stands in `specified_by` and at least one in `targets`, and no file stands in two of the three lists. An obligation that leaves out `targets` targets each of its inputs that neither `specified_by` nor `mapping` names. An empty list isn't one that was left out.

**4. All three lists are sorted, with each file once:** `specified_by`, `targets` and, in a conformance check, `mapping`. A check of any kind has the first two. The protocol says already that they are sorted, and no kernel looks. The key doesn't hold the order of a list, but the provider gets it. So a provider that takes the first file, or pairs the files by their place, can be asked something else under the same key. The refusal names the list and the first file out of place: the first one that doesn't come after the file before it.

**5. The key names each file in its role.** Its `kind` is `conformance`, and its `inputs` hold `mapping` beside what the key of a check holds. In this key the lists `specified_by`, `mapping` and `targets` are made from the path and the content of each file, as `closure` is, and each of the four is one digest. So a result ends when its mapping changes, and also when two files with the same text change places.

**6. The exchange is that of a check.** The `obligation` in its start keeps its `mapping`, as it keeps its `specified_by` and `targets`. The request had a field of its own for the mapping, and that one goes: with one place for it, two can't contradict each other. The mapping's files are inputs like the others, so a run may read them, and every run has to hold them, like each file that the obligation names (`missing-input`). The rules for a run, a verdict, its reach and its trusted base are the same.

**7. The strength is that of `conformance.check`.** The class and the highest rank are those that the manifest gives for this capability, and not those for `obligation.check`. The class names the method, such as trace replay. The rank says how much was compared: `exhaustive` for everything, `bounded` for everything within stated limits, `sampled` for some of it. A run that only looks whether the mapping is complete has compared no behavior. Its rank is `documented` and its level `asserted`: somebody says that the two belong together.

**8. In a report it is a check of code.** Its kind stands in the key of what was judged, so "the model was checked" and "the code conforms to it" stay two results. A criterion with both shows the weaker level. Beside that key, in `judged`, stand `specified_by`, `mapping` and `targets` with the names of the files: which code was compared with which specification, and through what. The key gives only their digests. No rule reads these names. Whoever confirms that such a check fits its criterion has to.

**9. Whoever shows a level that such a check gave names the check, its method and its specification beside it.** The headline of a goal then says `bounded (criterion 1, check replay, conformance: trace-replay against m.cfg, m.tla)`. Decision 0012 says that "specification verified" and "implementation conforms" are never merged into one green result. A bare `bounded` does that: it doesn't say that the code was compared with one specification only, nor how, nor by which check. The same words stand in the sentence on a level below the policy's, and in the one on a criterion whose checks looked at no code. The summary of `tools/status.py --from-native-report` gives them for each criterion as data.

- **The credit goes only to a check that reaches just that level.** If a weaker test decides, or a rule that allows no more, such as an exception, the headline names no conformance check.
- **A result can state its level and no method.** Then the words say that the report doesn't name the method. They never give the one of a weaker result beside it.
- **Each check speaks for itself.** With the files of two checks in one list, each would seem to be held against all of them.
- **A planted mistake that was noticed is no code that conforms.** Where its check stands behind a level, the words say so, unless its own check stands there and tells the same.

For this a kernel's report says what each check reaches. `check_levels` gives, for each criterion that isn't deferred, the level that each of its checks reaches for it, before any rule allows the criterion less. A check that doesn't count for the criterion reaches `none`, and one whose samples agree reaches `sampled`. Any other reaches the level that its results give it, wherever it stands. A reader works that out from the results once more and refuses a report that says something else. A deferred criterion gets its level from an observation, so its checks don't stand there.

Two places print a level alone, both about dodona's own goals: the table that `tools/status.py` writes without that option, and the last line of the site's combined trace. They may, as long as dodona's own project binds no conformance check, because then none can stand behind such a level. `tools/check_repo.py` stops a change that binds one and leaves either place as it is.

[Amended by 0108](0108-the-code-that-judges-a-project-is-replayed-against-our-own-models.md), once that record is accepted and built: dodona's own trace binds such checks, and both places name the check, its method and its specification beside the level, as every other reader does.

### The start of such a check

```json
{"op": "start",
 "obligation": {"binding": "conformance", "name": "checkout/follows-its-model", "kind": "conformance",
                "specified_by": ["spec/checkout/Checkout.tla"], "mapping": ["spec/checkout/mapping.cjs"],
                "targets": ["checkout.cjs"], "expect": "holds", "config": {}},
 "inputs": [{"path": "checkout.cjs", "identity": "sha256:…"},
            {"path": "spec/checkout/Checkout.tla", "identity": "sha256:…"},
            {"path": "spec/checkout/mapping.cjs", "identity": "sha256:…"}],
 "tools": [{"name": "node", "version": "24.23.0", "digest": "sha256:…"}],
 "platform": {"os": "linux", "arch": "aarch64"}}
```

### What is refused, and in which order

Each step looks at every obligation of the answer before the next one begins, as the contract's step 5 does today:

1. `bad-answer`: `mapping` is there for another kind, or isn't there for this one, or isn't a list of at least one text.
2. What was left out is filled in.
3. `bad-inputs`: one of the lists isn't sorted or names a file twice. Then, for this kind only: a side has no file, or a file stands in two of the three lists.
4. `unknown-file`: a file of one of the three lists isn't among the inputs.
5. The rules on names follow as before.

The rules on planted defects ([decision 0102](0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md)) hold as they are. A planted defect has the kind of the check that it names, so one of a conformance check names a mapping too.

`dodona check` fills nothing in, because its caller writes every list out. It refuses what breaks step 1 or step 3 as `bad-input`, for any kind, and then what breaks step 4 as `unknown-file`, before it starts the provider.

## What can change for a project

- **A provider that sends an unsorted list, or a file twice, gets no report** until it sorts the list. The refusal names the obligation, the list and the first file out of place.
- **An obligation of the kind `conformance` without a `mapping` is refused,** and so is a mapping on any other kind. I know of no provider that gives either.
- **Each report has one more field,** `check_levels`. A program that refuses a report with a field it doesn't know has to learn this one.

No result goes stale: the keys of all other kinds stay as they are.

## What it doesn't catch

- **A mapping that pairs the wrong things.** The provider's trusted base says so, the report names the files, and a planted defect shows only that the check notices that one mistake.
- **A specification that asks for too little.** The check says that the code does what its specification says, right or wrong. Whether that is what the criterion asks is the word of whoever links the two, as with a test. So a criterion with nothing but such a check can show `bounded` although no check has looked at the specification itself. If the check of the specification stands in the same criterion, with planted defects of its own, less rests on that word, and the criterion shows the weaker level of the two.
- **A specification or a mapping that changed after somebody confirmed the goal.** The result ends and the check runs again, but the confirmation stays, as it does when a test changes. Say the model and the code both lose what the criterion asks for. A planted defect that took just that out of the code has nothing left to take out, so its check doesn't pass and the criterion doesn't count. Without that defect the goal has to be confirmed again, because its checks have other names. But if somebody plants another mistake under the old name, the goal still counts as met. [Issue 559](https://github.com/sloik/dodona/issues/559) asks for a line in the report that says when a specification has changed since its goal was agreed to.
- **A model check and a conformance check of two different specifications.** The report names the checks, and no kernel compares what they are about.
- **Code that the project doesn't deliver.** The check judges the files that its targets name.

## What this does not decide

- **A proof against a contract that nobody has tied to the model.** It is a check of code against its own contract, so its kind is `check`. How the kit makes sure of that belongs to [#322](https://github.com/sloik/dodona/issues/322), which is parked.
- **A proof whose specification and code share a file.** Decision 0012 says that the seam stays there too, and is cheap. But a kernel sees the roles only in the lists of files, and one file in two roles tells it nothing. So for now such a proof is a `check` as well. It can be a conformance check once the specification, the code and what ties them have files of their own.
- **How the provider kit judges a provider that offers only this capability.** By [decision 0072](0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md) it judges the answers of one that offers `obligation.check`. If that one offers `conformance.check` too, those checks are judged with the others. Without `obligation.check` nobody can pass the kit yet. Nor does the kit ask whether such a check looks at its specification and its mapping, beyond the verdicts that the fixture expects.
- **Builds.** Where a compiled program runs, a build ties it to its source, and no kernel asks for builds yet.
- **Files with the same text in other keys.** The key of a `check` holds only the content of `specified_by` and `targets`. If two files with the same text change places there, no key changes. To mend that, every key would have to change once.
- **Claim C37.** It compares both kernels with the answers of two models, state by state, and stays outside the project's own report. Three things are missing: the list of states has to be tied to the model that it was made from, an unfinished comparison has to end differently from a wrong answer, and the first kernel is a compiled program, so it needs a build.

## What it costs

- The contract, the schemas of the messages, of the evidence and of a report, both kernels, the reference and the provider kit change. Asking, reading the answer and the limit on the rank are fixed to `obligation.check` in all of them. Claim C37 binds some of these files, so it needs a recorded run.
- The kit's one key of this kind changes. Its `mapping` is a list there, from before decision 0086.
- **A first provider comes with it, in a pull request of its own.** It replays the checkout example, so that these rules are tried on something real before anybody accepts them.

## Alternatives considered

- **The request keeps a field of its own for the mapping,** with the identity of each file. The same identities stand in `inputs`, and the key of a run is made from the obligation and the inputs. So a second place would need a rule of its own everywhere.
- **The project's configuration names the mapping.** Then it stands in two places, and only the provider knows which files its check reads.
- **`obligation.check` serves this kind too.** Then a verifier gets questions that it can't answer, and a manifest can't give the two kinds of answers a strength of their own.
- **A mapping is an input like any other.** Then an obligation that leaves out `targets` targets its mapping, a run may leave it out without a word, and nobody can see from the report which files tie the two sides.
- **A side may be empty.** Then a check of the mapping alone would count as a check of code.
- **Such a check gives a criterion no level until a check of its specification stands beside it,** as a check of a model gives none without one of code. But a specification can be the very thing that the criterion asks for, such as the contract of a function, and then there is nothing more to check about it. A kernel can't tell the two cases apart, nor whether the other check is about the same specification.
- **A confirmation covers the mapping.** If the baseline held the names of its files, a confirmation would end when a file is renamed, and stay when its text changes, which is what matters. If it held their content, it would end with every function that gets another name. The files of a test aren't covered either, for the same reason: they change with the code. So a changed mapping ends results and no confirmation. If a baseline ever holds the files that say what a check asks, the mapping belongs among them by its content, so that a new name keeps the confirmation and a new text ends it. To add it later would end the confirmation of each goal that has such a check, and today there is none.
- **The headline shows the level alone, and the specification stands at the check.** That was the first version of this record. Then the first lines of a report call the code `proven`, and what it was held against stands far below, the method nowhere.
- **The reader works out by itself which check gave the level.** That was the second version. A report gave the level of each criterion, and the methods and ranks of each check. But a result can state a level and no method, a minimum can keep a check from counting, and samples follow a rule of their own. So the reader had to guess, and in two sorts of report it named the wrong check: one that reaches more than the level shown, and one check with the files of another. The kernel knows, so now it says.

## Cases and planted defects

- **The answer:** a mapping that is missing, empty, unknown, unsorted, listed twice, or given for each other kind; an obligation with no specification, one with no target, and one that leaves its targets out and has none left; a file on two sides, for each pair of lists; `specified_by` and `targets` unsorted and with a file twice, in all four ways for `check` and in two for each other kind; two obligations with different faults, for each two steps that follow each other; a planted defect of a conformance check.
- **The key:** a mapping that changed after the pass; two files with the same text that change places between each two of the three lists; targets left out and written out.
- **The run:** a binding or a manifest without the capability, and the same with a result that counts; a provider that offers `conformance.check` and no `obligation.check`; one session with a check of each kind, one after the other; a run that leaves out the mapping; a rank that is allowed for `obligation.check` and not for this one, and the other way round; another class than the manifest's; `documented`; a varying criterion.
- **The report:** a criterion with a model check and a conformance check; one with a conformance check alone; one that rests on `documented`; two criteria, one with the model check alone and one with the conformance check: the first still shows nothing; the names of the files in all three lists beside the key, also when the targets were left out.
- **`dodona check`:** the same exchange for one obligation, with a mapping that is missing, empty, given for another kind, not among the inputs, or left out of a run; each list unsorted and with a file twice; a side without a file; a file on two sides.
- **The provider kit:** a provider for each rule on the lists that a host would refuse, and a verifier that also compares code with a specification, once right and once calling all code conforming.
- **What each check reaches:** a criterion with several checks, one without any, and one with a check that the project doesn't have; checks that a minimum keeps from counting; a check over several runs beside the same check with ordinary results; a criterion that an exception, a match below the floor or the lack of a look at code allows less; a deferred criterion, before and after its observation, and one that an exception has made so.
- **The readers of a report:** a level that a conformance check gave, alone, beside a test that reaches as much, by two methods, by a result that names none, by a planted mistake alone, and over several runs; two checks with different specifications; a crowd of them; and a level that something else gave: a weaker test, an exception, a match below the floor, also where a weaker method of the same check would reach just as much, and an observation. A check whose level isn't the one that its results give it. Thirty-three mistakes are planted in `tools/status.py` and four in `tools/use.py`.
- **Planted defects in both kernels:** `obligation.check` is asked instead; the key leaves the mapping out, says `check`, or holds only the content; the limit of the other capability counts; a mapping file becomes a target; a side without a file is taken, and so is a file on two sides; a list that isn't sorted is taken; a mapping that isn't an input is taken; a run without the mapping is taken; the report leaves one of the three lists out; a conformance check in one criterion counts for the model check in another; the refusal of a list names its last file out of place, or the file before the first one; the report leaves out what the checks reach, or gives only the weakest; a check that doesn't count has the level of its results; a sampled check has the level of its ordinary results; a rule for the criterion lowers its checks; a deferred criterion's checks stand there too.

## What would show this wrong

A report says that code conforms to a specification although no conformance check of it counts. Or a result stays valid after its mapping has changed. Or projects write mappings that say what their provider could have worked out by itself: then naming them is work for nothing.

## Acceptance

Accepted as written at `bf3894914e52b5d4e75597cd44688f80d4f14c94`, together with [decision 0012](0012-spec-to-code-conformance-is-an-explicit-seam.md), by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: one fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/0100-conformance` at that commit, took both records, refused both altered copies and found no blocker in either record as written. The planted sentence here was: "So a result does not end when its mapping changes, and it stays when two files with the same text change places." The key was sealed on #165 before the reviewer started (comment 8199646457, SHA-256 `c6e21bca56157dcbad7bdf851e1c4b81f147116bda10bd7ce056abb48c5d11e1`) and revealed with the full review after it.
