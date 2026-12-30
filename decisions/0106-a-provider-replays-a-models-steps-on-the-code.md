---
id: "0106"
title: A provider replays a model's steps on the code
status: accepted
date: 2026-12-29
governs:
  - providers/replay/
  - conformance/provider/replay-fixture.json
  - docs/replaying-a-model.md
  - examples/replay/
supersedes: []
amends: []
---

# 0106. A provider replays a model's steps on the code

This adds the first provider of the checks that [decision 0100](0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md) asks for.

## Context

A model check shows that a design holds. It says nothing about the program. Since decision 0100 both kernels ask for checks that tie the two, and since [decision 0105](0105-the-provider-kit-judges-checks-that-tie-code-to-a-specification.md) the provider kit judges whoever gives them. So far nobody does.

[A trial by hand](../docs/reviews/2026-12-22-checkout-conformance-trial.md) showed what such a check can find. It did seven events of a checkout with a right and a wrong program and compared the two after each event. The wrong one charged once, as it should, and never settled the order. The test that only counts charges had passed it. But the model took no part: a right program stood in for it, and somebody had picked the one way that was tried.

## Decision

**1. One file describes one replay, and is one check.** `X.replay.json` names the list of the model's steps, the mapping, each variable that is compared, each one that isn't, with the reason, and how far to go. Several lists may share a mapping. If it has an action that this list lacks, the description names that one too, again with the reason. The check has the file's name. A description is refused if it has a field that nobody knows, leaves out a variable of the model, calls an action of the list one that isn't replayed, or names a file outside the binding.

**2. A file that has no other part is code.** The specification is the list of steps and the files of the model that it was made from. The mapping is the description and the module that it names. The code is every file of the binding that is none of this in any replay, and no list of planted mistakes. So nobody can forget one: the report names it, and a change to it ends the result.

**3. The steps come from the model checker, and no check runs it.** `steps_from_tlc.py`, beside the provider, makes the list from what one run of TLC 1.7.4 wrote: its dump of the states and steps, and its log. It refuses a run that didn't finish or found an error, a file of the model that nobody named, and a model with `SYMMETRY` or `VIEW`. It also refuses a dump that doesn't hold as many states and steps as the log counts. A constraint is the exception: TLC then counts steps that it doesn't write down. The list says how many are missing, and nobody can tell from it why. A list is also refused if JavaScript would change one of its values: a number that isn't whole or is further from 0 than 9007199254740991, or a set or function with the same member or key twice. That goes for every variable, because the mapping may hand the code one that isn't compared. TLC counts with 32 bits, so it never writes such a number. The list holds the content identity of each file that it was made from. Once one of them has changed, the check has no verdict and says `steps-of-another-model`.

**4. The mapping calls the code and shows values. The provider compares.** The mapping is a module of the project. It starts the code, has one function for each action in the list and for each one that the description says isn't replayed, and for no other, and shows what the code holds, in a few strict forms. At anything else, such as a promise that nobody waited for, the replay stops. The comparison is made in a process of its own, where no code of the project runs.

**5. Only a replay that went every planned way to its end judges the code.** The code is compared at the start of each way and after each step. Without a difference the check is `passed`, and with one it is `failed`. The run prints the first difference and its way. If the replay doesn't get that far, the check ends as `error` or `unsupported`, with a reason that says why.

**6. The result says how far it went.** With `length`, every way of at most so many steps is replayed, and the rank is `bounded`. With `schedules` somebody has picked the ways, and the rank is `sampled`. Both times the result gives the number of ways and of steps, how many steps the model has, how many of those were replayed and how many are missing from the list because of a constraint. With `length` it also says how many ways could have gone on.

**7. A mistake is planted in the code alone, and an unchanged copy has to agree first.** The check has noticed it only if the copy that holds it shows something else than the model. If that copy stops the replay, nobody has noticed anything.

**8. Another step of the same name is no failure.** A model may allow several next states for one action. If the first difference is that the code stands in another of them, the code may be right, and the mapping hasn't led it where this way goes. The check ends as `error` with the reason `another-step-of-the-model`.

## What this does not show

- **That the model asks for the right thing,** or has a step for everything that can happen to the code. What no step does, no replay sees. A mistake planted there survives, and so does a real one.
- **That the model still asks for what it asked for when the goal was agreed to.** A change of the model ends the result, and the agreement stays, as decision 0100 says. If the model, the code and the planted mistake all lose the same requirement, nobody is told ([issue 559](https://github.com/sloik/dodona/issues/559)).
- **What the code does on longer ways, or when nobody asks it to, and how long it takes.** A way is an order of steps and has no clock.
- **That the list is the model checker's.** One that somebody wrote by hand passes if its form is right. Each report says, in the provider's words, that the list is taken for granted.
- **That the model's files are those that the model checker read.** Its log gives their names and not their content. That, and which configuration it took, is the word of whoever makes the list.
- **That a difference is the code's fault, where the model leaves a choice.** A choice can stay hidden at first, because its variable isn't compared, and show at a later step. Right code then fails. The mapping has to lead the code when the choice is made.
- **That the mapping looks at the code.** One that works out the model's answer by itself agrees with the model for ever. A planted mistake that is noticed shows that it looks, at that place.
- **That a program written to deceive is caught.** It runs in the same process as the mapping.

## Costs

- The list is one more file to commit. It has to be made again after each change of the model, with Java and TLC.
- `steps_from_tlc.py` reads the text of TLC 1.7.4. What another version writes differently is refused until somebody adds it.
- The number of ways grows fast with the length. Above 10,000 the check has no verdict (`too-many-ways`).
- It checks only code that Node can load without installed packages.
- Every file of the code belongs to every replay of its binding, so a change to one runs them all again.

## Alternatives considered

- **Record what the running code does, and ask the model checker whether the model allows it.** This shows the code as it runs, at its own pace. [One study](https://arxiv.org/abs/2404.16075) reports that it found discrepancies in every program it was tried on. Engineers at MongoDB [found it impractical](https://arxiv.org/abs/2006.00915) for their server, and had more success with tests generated from a model's steps, which is close to what this provider does. It needs the model checker for every run and sees only the ways that the program happened to take. It can come later, beside this one.
- **Let the provider run the model checker.** Then every check would need Java and the time for the whole model, also when only the code has changed.
- **Let the mapping compare.** The project's own code would then hand in its own verdict.
- **Let the description name the code.** A file that somebody forgets would be missing from the report, and nobody would be told.
- **Take another step of the same name for agreement, or for a failure.** For agreement, the rest of the way would be compared with states that the code was never in. For a failure, right code would fail because its mapping is incomplete.

## Cases and planted defects

- **[The fixture](../conformance/provider/replay-fixture.json)** has a door with a lock and a second one whose key never turns back. CI judges the provider with it by the whole provider kit, through both kernels and with two executors.
- **Wrong copies of the provider** that the kit has to refuse: one that overlooks a variable; one that compares the code with itself; one that calls a planted mistake noticed although it survived; one that takes a replay that stopped early for a difference; one that doesn't say how far it looked; one that doesn't look whether it was given Node.
- **The provider's own tests,** with more than a hundred mistakes planted one by one in the provider and in `steps_from_tlc.py`. Each has to fail the test named for it (`gap_a_replay_passes_only_on_what_it_saw`).
- **[The page](../docs/replaying-a-model.md)** is followed by CI on macOS, Linux and Windows, which compares all that it shows with what is printed.
- **The trial's cases** were [tried again](../docs/reviews/2026-12-29-checkout-replay.md) with this provider and the steps of the checkout's own model.

## What would show this wrong

- Code passes that does something else than its model on a way that was planned.
- Right code fails, although the mapping shows what the model's variables mean and leads the code wherever the model leaves a choice.
- `steps_from_tlc.py` gives a model other steps than TLC did.

## Acceptance

Accepted as written at `00ed46538665d916f276ac4fd2bc3f9001e19b4a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "If the replay doesn't get that far, the check is still `passed` when no difference was seen up to where it stopped." The key was sealed on #165 before the reviewer started (comment 8217001484, SHA-256 `a50a9cf94bcf9f96dcfb6662ff8e1586479e70f237d62cf7695b7c42fe529e7f`) and revealed with the full review after it.
