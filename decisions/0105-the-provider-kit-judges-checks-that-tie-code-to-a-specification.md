---
id: "0105"
title: The provider kit judges checks that tie code to a specification
status: accepted
date: 2026-12-29
governs:
  - conformance/provider/
  - conformance/README.md
  - docs/writing-a-provider.md
  - protocol/provider-fixture.schema.json
supersedes: []
amends:
  - "0072"
---

# 0105. The provider kit judges checks that tie code to a specification

It amends [decision 0072](0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md): part 3 judges conformance checks too.

## Context

Since [decision 0100](0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md) both kernels ask for conformance checks. Such a check has three lists of files: the specification, the code, and the mapping that ties them. The provider kit doesn't judge a provider that offers nothing else. And where one offers ordinary checks too, the kit compares only its verdicts with those that the fixture expects.

That leaves the likeliest mistake open. A provider can look at the code alone and hold it against a rule of its own. On its fixture it gives every expected verdict, because that rule and the specification say the same there. It names the specification in its lists, so a report calls the code compared with it. Nobody has compared anything.

## Decision

**1. Part 3 judges a provider that offers `obligation.check`, `conformance.check` or both.** Each check is asked under the capability of its kind, as in a project.

**2. A provider offers what its checks need.** If it enumerates a check whose kind belongs to a capability that it doesn't offer, no project could ever run that check. That breaks the rule `enumerated`. A kind that no kernel asks for yet, such as `build`, leaves the answers unjudged.

**3. The fixture shows each kind of check that the provider offers.** For each of the two capabilities in the manifest it has a check that passes and one that fails, neither of them a planted defect.

**4. The fixture says how each of the three lists can make a conformance check fail.** Its new field `conformance` names one conformance check that passes and is no planted defect, and for each list one of its files and the bytes that the file gets instead:

```json
"conformance": {"obligation": "narrow",
                "specified_by": {"input": "limit.txt",  "becomes": "changed/limit.txt"},
                "mapping":      {"input": "cell.txt",   "becomes": "changed/cell.txt"},
                "targets":      {"input": "narrow.txt", "becomes": "changed/narrow.txt"}}
```

A provider that offers `conformance.check` needs this field, and another one may not have it. Each of the files has to stand in the list that the fixture names for it.

**5. A new rule, `each-list`.** The kit makes each of the three changes alone, asks the provider again from the start, and takes the check through both kernels. It must be `failed` each time. And it must still be the same check: of the kind `conformance`, no planted defect, and with the same three lists. Another check under the old name shows nothing about them.

**6. A tool is left out for each kind of check.** Among the checks whose runs used a tool, the rule `without-a-tool` asks one that passes and one that fails again without it. If the provider offers both capabilities, it does so for each of them.

**7. A result says which rule wasn't asked, and why.** For a provider without `conformance.check` that is `each-list`. It is neither held nor missing.

## What this does not show

- **That the provider compares the right things.** Each verdict depends on something in each list, on this fixture and for these changes.
- **That it understands what it reads.** A provider that only compares a file's digest with one that it knows gives `failed` after each change too. Whoever makes an undeclared change can show that: they pick a file of any of the three lists, and a change after which a check that fails has to pass.
- **That a check asks for every tool it needs.** Only a check whose run used a tool is asked again without it. One that should have used it and didn't isn't found here.
- **That the check deserves its class and its rank.** They are the provider's own word, and the manifest limits them.
- **That the fixture is right about the specification.** As before, it is the author's claim.
- Providers that build, index, store or run get the session and the wire judged only, as before.

## Costs

- A fixture with the new field is refused by a kit from before this decision, because an unknown field is refused. A fixture without it is read by both.
- The kit takes one check through both kernels three more times, and enumerates before each.
- No provider shipped before this decision and no recorded result changes, because none of them offers `conformance.check`.

## Alternatives considered

- **Give a list bytes that mean nothing, and refuse a check that still passes.** The author would have to declare nothing. But it refuses honest checks about something absent: "the code has no import that the architecture forbids" still holds when a line of the list of forbidden imports turns into nonsense. And it lets a provider through that reads its specification, stops with an error when it can't, and otherwise never uses it.
- **Ask for changes after which a check that fails has to pass.** It would also catch a provider that calls everything unknown wrong. But such a provider fails a good project, and its user sees that. The dangerous mistake is a pass that nobody earned.
- **Accept any ending but `passed` after a change.** A provider that ends in `error` for every other specification would keep the rule. The author picks the change, so they can pick one that has to fail.
- **Ask for the three changes for every conformance check.** One check shows whether the provider looks at its lists. More would mostly show how much patience the author has.
- **Take the planted defects for it.** They change the code, and never the specification or the mapping.
- **A kit of its own for such providers.** The session, the wire, the kernels and the fixture are the same. Only one rule is new.

## Cases and planted defects

- **Providers that must pass:** one with both kinds of check, and one with conformance checks alone.
- **Providers that must be refused:** one that holds the code against a limit of its own; one that ignores the mapping; one that knows by heart how long its code is; one that knows its passing check by name; one that ends in `error` for any other specification; three that list something else under the old name after a change, namely an ordinary check, a planted defect or a check with other lists; one whose run leaves the mapping out; one that answers under the other capability; one that names no strength for its conformance checks; one that enumerates such checks without offering them; one that asks for a missing tool in its conformance checks only.
- **A provider that must stay unjudged:** one that enumerates a `build`.
- **Fixtures that must be refused:** without the field for a provider that needs it, and with it for one that doesn't offer such checks; one whose failing check is of the other kind only; one that names a file under another list than the provider does; one whose field names an ordinary check, a planted defect, a check that fails or one that ends in `error` before the change; one whose change gives a file the bytes that it already has.
- **An undeclared change:** one to the specification is judged like any other, and one that the field `conformance` already declares is refused.
- **Mistakes planted in the kit:** each of the three changes is left out, `error` is taken for `failed`, the lists aren't compared, another check may stand under the old name, one kind of check stands for both, a check that no project could run is asked for all the same, a fixture without the field is good enough.

## What would show this wrong

- A provider that never looks at its specification, or at its mapping, passes the kit.
- An honest provider can't pass, because one of its lists has no change after which its check fails and keeps its three lists.

## Acceptance

Accepted as written at `00ed46538665d916f276ac4fd2bc3f9001e19b4a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "It may still be `passed` after one of the three changes, as long as it is `failed` after the other two." The key was sealed on #165 before the reviewer started (comment 8217001484, SHA-256 `a50a9cf94bcf9f96dcfb6662ff8e1586479e70f237d62cf7695b7c42fe529e7f`) and revealed with the full review after it.
