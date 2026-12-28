---
id: "0092"
title: A tool in a version that was ruled out is not given to a check
status: accepted
date: 2026-12-27
governs:
  - conformance/README.md
  - conformance/project/
  - conformance/provider/
  - docs/configuration.md
  - docs/writing-a-provider.md
  - protocol/project-status.schema.json
  - protocol/provider-manifest.schema.json
  - tools/use.py
supersedes: []
amends:
  - "0034"
  - "0072"
---

# 0092. A tool in a version that was ruled out is not given to a check

## Context

A provider's manifest names the tools it works with, and for each a `constraint` on its version. A project's `[[tool]]` states one too. No kernel reads either of them ([issue 485](https://github.com/sloik/dodona/issues/485)). `dodona.node-test` asks for Node `>=22`. With a site file that gave Node's version as `20.1.0`, a kernel ran its checks, and their passes counted.

Such a result is bound to the exact bytes of the tool, so it is never taken for one of another version. What nobody does is compare what was said to be acceptable with what was used.

A provider can look at the version itself and answer `unsupported`, and [the guide](../docs/writing-a-provider.md) advised it. `tools/use.py site` refuses a tool outside its provider's constraint. Neither is enough. A provider may forget to look, a site file can be written in another way, and it is the kernel that says what counts.

## Decision

**1. A check gets a tool only if its provider accepts the version, and so does the project.** The version is the one that the site states. The provider accepts what the `constraint` beside that tool in its manifest accepts. The project accepts what the `constraint` of every `[[tool]]` with that name accepts, and a tool that the project doesn't name has no such limit. A manifest with no `constraint` beside a tool sets none either: [the schema](../protocol/provider-manifest.schema.json) asks for one, and [the provider kit](../conformance/README.md#how-a-provider-is-judged) reports that it is missing. Both follow [the grammar on the configuration page](../docs/configuration.md#version-constraints).

A tool that stands in the project ([decision 0088](0088-installed-packages-are-a-tool-that-stands-in-the-projects-own-folder.md)) has no version of its own, and the site states `0`. So the `constraint` beside it in the manifest is not compared.

**2. A tool that isn't given counts as one that the site doesn't have.** It is left out of the key and out of what the provider is told. What follows from that is there already: the provider sees that the tool is missing and answers `unsupported`, and a run that names it all the same is refused (`tool-not-in-key`).

Nothing about the version is written into a ledger. Each `status` and each `run` compares anew, so it works in both directions:

- **A pass that was recorded with this tool doesn't count** while the site states a version that is ruled out.
- **The same pass counts again** as soon as the site states one that fits. Nothing has to run, and no old note says that the check can't be made.

A provider that answers `unsupported` because of the version leaves just such a note, under a key that doesn't hold the version. So the guide no longer advises that.

**3. A site may state a floor instead of a version,** such as `>=21.0.13`. dodona's own site does so for Java and Node, whose builds change without notice. A floor stands for that version and every later one, so a constraint accepts it only if it accepts all of them: `>=17` does, `>=17,<26` and `=21.0.13` don't.

**4. What can't be compared isn't given.** No constraint accepts a version that breaks the grammar, such as `v24.23.0` or `21.0.13+11`, and a constraint that breaks it, such as `*`, accepts no version. A site then has to state the version in numbers, `24.23.0`. A `constraint` that isn't text at all is refused where it stands: a manifest that holds one is `bad-manifest`. So is a manifest whose `in_project` isn't text or is empty, because that field decides whether the constraint beside it is compared. In the project's file every `[[tool]]` has a `name` and a `constraint`, both text, or the file is `bad-project`.

**5. The report says which tools were not given, and why.** `status` and `run` get the field `not_given`. It has one entry for each binding, tool and constraint that ruled the tool out: `binding`, `tool`, the `version` that the site states, the `constraint`, and `by`, which is `provider` or `project`. A tool that the site doesn't have at all isn't in it.

**6. Numbers are compared by their digits, whatever their length.** A program that reads them into a number of its own may round a long one or refuse it.

**7. The provider kit judges a provider by the same rules** ([0072](0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md), part 3). Both verifiers shipped here failed the third of these when it was written:

- **A constraint outside the grammar breaks the manifest's schema,** so its author hears of it from the kit and not from a project where no check gets the tool.
- **A tool that the provider's own manifest rules out isn't handed over.** The answers are not run then. The site file is the reason, and not the provider.
- **Each tool that a run used is left out once** (the rule `without-a-tool`). Two checks are asked again without it, one that is expected to pass and one that is expected to fail. The provider may say that it has no answer, or reach the expected verdict in another way. A run with the missing tool breaks the rule, and so does the other verdict. Where the tool stands in the project a check may also fail, because a project may lack it.

## What this does not settle

- **Whether the stated version is true.** The site states it, and nobody asks the tool. A result stays bound to the tool's digest, as before.
- **Whether the constraint is right.** It is the word of whoever wrote it.
- **Versions with letters,** such as release candidates. They have no order here.
- **A tool that the manifest doesn't name.** No constraint speaks of it, and a run can't use it (`undeclared-tool`).
- **Which version a resolver should pick.** Nothing resolves yet.

## Alternatives considered

- **Refuse the project.** One tool out of range would take the answer from every check, also from those that never use it.
- **Let the kernel note `unsupported` in the ledger.** The version stands in no key. After somebody has corrected it, the note would still be the current one, and the check would be skipped from then on.
- **Put the version into the key.** Every key would change once. Later a mere correction of its spelling would void results, although the tool is the same.
- **Count the result and raise a doubt where nothing can be compared.** The doubt would hold back the whole project while every check says `passed`. It takes the same thing to end it, a version in numbers. One rule is easier to keep than two in three programs.
- **Leave it to the providers.** Then what a manifest states is worth something only where its author also wrote code that looks.

## Consequences

- For a tool whose version fits, no key changes, and every recorded result stays.
- A site that states a version with letters loses the results of the checks that use this tool until it states one in numbers. The report names it.
- The kit judges the grammar pair by pair through `not_given`, and both directions of point 2 with one recorded pass.
- `tools/use.py site` goes on refusing such a tool, now also for the project's constraint, because the best moment to say so is before the first run. It refuses a constraint that can't be read as well. Before, it only said so.

## What would show this wrong

- A check that counts as `passed` while the site states a version that its provider or the project rules out.
- A check that stays `unsupported`, or has to run again, although the site states the right version again.
- A tool in `not_given` that a check got, or one that was ruled out and isn't there.
- A provider or a site in use that can't state a version in numbers.
- A sound provider that breaks `without-a-tool`, for example because its tool has another task than its checks.

## Acceptance

Accepted as written at `2490a662c41ca155491c496face0f790dbfee48a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/kernel-four` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "The same pass counts again only after the check has run again with a version that fits." The key was sealed on #165 before the reviewer started (comment 8150766008, SHA-256 `3e7d3b80e80cc6aaf6c71ee30cb60a453943af110dbf5c9f25a78be20ab6cc89`) and revealed with the full review after it (comment 8150828229).
