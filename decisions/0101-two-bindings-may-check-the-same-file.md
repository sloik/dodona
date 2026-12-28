---
id: "0101"
title: Two bindings may check the same file
status: accepted
date: 2026-12-27
governs:
  - conformance/README.md
  - conformance/project/cases.json
  - conformance/project/run-cases.json
  - docs/configuration.md
  - kernel/src/project_status.rs
  - kernel2/project-status.js
  - tools/project_status.py
supersedes: []
amends:
  - "0004"
  - "0087"
---

# 0101. Two bindings may check the same file

## Context

Each binding of a project names the files that its tool reads. If two bindings name one file for the same capability, the whole project is refused with `overlapping-bindings`. The rule comes from [decision 0004](0004-definition-identity-comes-from-the-language-provider.md), which is about definitions: a name in a language has one identity, so only one provider may read it from a file. The three programs apply the rule to all that they ask a provider for, so also to `obligation.enumerate`, the list of checks.

For checks that reason doesn't hold, and the rule refuses ordinary projects ([issue 536](https://github.com/sloik/dodona/issues/536)). Tests and a linter read the same sources. Two groups of tests use the same helper file. dodona then says, for example, `src/greet.js is claimed by tests and lint for obligation.enumerate`, and gives no report at all. The ways around it are to leave one tool out, to write one provider that runs both, or to keep two copies of the shared file.

Nothing else needs the rule for checks. The name of a check is there only once in a project. Its key holds its binding and its name, the content of the files that it reads itself, and its own provider. So two checks that read one file are as separate as two that don't.

## Decision

1. **Any number of bindings may claim a file for `obligation.enumerate`.** For every other capability that a kernel serves, a file belongs to one binding, and a second claim is `overlapping-bindings` as before. Today that is `definition.index` and `intent.index`. A capability that is served later follows the strict rule too, unless a decision says otherwise.
2. **Nothing else about a check changes.** A binding gets the files that its own `match` takes. A check keeps its own files, key, provider and results. When a shared file changes, every check that reads it has to run again, whichever binding it belongs to.
3. **The name of a check stays unique in the whole project.** If two bindings give the same name, that is `duplicate-obligation` as before, and the message now names both. So a provider that names its checks after their files, as the one for Node tests does, can't check a test file in two bindings.

## What this gives up

- **A file that two bindings take by mistake is no longer refused.** If both have the same provider, and it names its checks after their files, each name is there twice, and that is still refused. A file without checks, such as a helper, only makes more checks run again when it changes. In every other case the report lists the checks of both.

## What this does not settle

- **Which files are text.** A manifest may say so in `text_files`, and no program reads that yet. Whoever builds a rule on it has to say what holds when two providers of one file disagree.
- **Whose check a planted defect breaks.** A provider says it with `defect_of`, and the kernels look for that name in the whole project. So a planted defect of one binding can show a check of another one able to fail, whether or not the two share a file. That was so before this record, and [issue 537](https://github.com/sloik/dodona/issues/537) is about it.
- **Names that keep apart by themselves.** dodona doesn't put the binding in front of a check's name. A provider has to choose names that no other tool gives, such as `lint/…`, and [the guide](../docs/writing-a-provider.md) says so.

## Alternatives considered

- **Let the project list the files that may be shared.** The two `match` lines say it already. A second list would only be one more thing to forget.
- **Drop the rule for every capability.** Two providers could then give one definition two identities, and a goal that touches the definition would have to say which one it means. Two readers could find different goals in one file.
- **Let dodona put the binding into every check's name.** Then no two bindings could give the same name. But all checks would be called something else, and every goal and every agreement that names one would have to be written again.

## Consequences

The cases come first and are seen to fail.

1. **No key changes,** and no project that has a report today is refused.
2. **Status cases.** The two that asked for the refusal with `obligation.enumerate` ask for it with `intent.index`. Four are new: the refusal for `definition.index`; a file that is read by the checks of two bindings, once named and once brought in by `**`; and one test file in two bindings of the same provider.
3. **One run case is new:** two bindings whose checks read the same file, in one batch.
4. **Three new planted defects for each kernel:** one refuses the shared file as before, and the other two let two bindings share definitions or goals.
5. **Claim C37** needs a recorded run, because its files change.

## What would show this wrong

- A check of one binding gets a file, a key or a verdict that belongs to the other one.
- Two bindings read one file by mistake, and nothing in the report shows it.
- A rule needs to know which binding a checked file belongs to.

## Acceptance

Accepted as written at `38635a9e06c2bbdf9ba334603202b151a8ca0457` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/536-shared-files` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "The name of a check stays unique in its binding." The key was sealed on #165 before the reviewer started (comment 8142904059, SHA-256 `9bbf72f0ead969c0cc899c6ff24af25526f82eef5db2d70fcfe37916257f5105`) and revealed with the full review after it.
