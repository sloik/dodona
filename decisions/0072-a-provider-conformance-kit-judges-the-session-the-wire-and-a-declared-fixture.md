---
id: "0072"
title: A provider conformance kit judges the session, the wire, and a fixture the provider's author declares
status: accepted
date: 2026-12-21
governs:
  - conformance/README.md
  - protocol/README.md
  - docs/writing-a-provider.md
  - tools/confirm.py
supersedes: []
amends:
  - "0066"
---

# 0072. A provider conformance kit judges the session, the wire, and a fixture the provider's author declares

[Amended by 0092](0092-a-tool-in-a-version-that-was-ruled-out-is-not-given-to-a-check.md), once that record is accepted: part 3 also asks again without each tool that a run used, and hands over no tool that the provider's own manifest rules out.

[Amended by 0095](0095-a-check-gives-the-same-answer-when-an-unlisted-file-changes.md), once that record is accepted and built. Part 3 tries changes to fixture files a check leaves out of its inputs.

[Amended by 0105](0105-the-provider-kit-judges-checks-that-tie-code-to-a-specification.md), once that record is accepted and built. Part 3 also judges a provider that offers `conformance.check`, and asks its fixture for a change to each of the three lists of such a check.

## Context

Intent 0003's deferred criterion 3 closes when "an agent given only the documents in protocol/ and docs/ writes a provider for a tool the authors did not choose, and the provider passes the conformance kit". The conformance kit judges hosts and kernels. [protocol/README.md](../protocol/README.md) lists "a conformance kit that judges a provider rather than a host" as still to be written. Until one exists, no 0003/3 trial can meet the condition. The criterion's 90-day clock started with 0003's delivery, and [decision 0066](0066-in-a-project-its-agents-own-the-trial-session-records-a-deferred-gates-observation.md) leaves the kit undecided.

The helper trial on #274 showed what such a kit meets in practice. Its provider was right on its own sample project. A real kernel then refused it for reasons that were not the provider's fault: `session` sends a `decision.index` request the guide did not mention then, and its probe body was invalid against the schema. A kit that only replays a host's probes would judge the probes, not the provider.

The hard part is the provider's verdicts. A provider for a tool the authors did not choose is one whose tool the kit cannot know, so the kit cannot hold that tool's right answers.

## Decision

**A provider passes the kit when it passes all three parts below.** Parts 1 and 2 are run by the kit's own driver, which speaks the protocol to the provider directly. A kernel's `session` command cannot run them: it offers one version and sends one fixed request. Part 3 is run through the `check` command of each seed kernel. A part that cannot run, or a part 3 that runs on only one kernel, is not a pass, and the report says which part and why.

**1. The session.** The kit starts the provider as the guide describes and judges what the guide says a provider must do:
- it answers `hello` with one schema-valid `manifest`, the echo unchanged, naming a version `hello` offered;
- offered no version it speaks, it exits without answering;
- it writes nothing to standard output that is not a message, and no line longer than `max_line_bytes`;
- after `shutdown`, and after its input closes, it exits with status 0 within the one second the guide gives;
- if it offers `obligation.check`, `artifact.build` or `conformance.check`, it offers `obligation.enumerate` too.

**2. The wire.** For each request the kit sends, the answer is a schema-valid `result` or `error` with the same `id`, within `deadline_ms`. A request for a capability the manifest does not offer gets an `error` with code `unsupported`. The kit's requests are themselves validated against `messages.schema.json` before they are sent, and a kit case whose own request fails validation is a defect in the kit, never a failure of the provider.

**3. A declared fixture.** The provider's author ships, beside the provider, a small fixture project and a fixture file stating, for each obligation the provider enumerates on it, the verdict a correct provider gives. The kit's driver enumerates the obligations, then runs each one through each kernel's `check` and compares the verdicts. The fixture file names each tool the provider needs, and the kit measures the tool digests it gives to `check`. The report names the platform and who supplied the executor; for 0003/3 that is not the trial session. The fixture must contain at least:
- one obligation expected `passed` and one expected `failed`, neither of them a planted defect;
- one case, an obligation or a second declared change, in which the tool exits without answering the question, expected `error`. If the tool has no such ending, the fixture file says so and why;
- for each obligation expected `passed` that is not itself a planted defect, at least one planted defect: an obligation whose `defect_of` names it, with `expect: violated`, expected caught. One planted defect overall is not enough. A passed check that is not shown able to fail is what [decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 4 refuses, and the kit asks no less of a provider than the kernels ask of a project;
- one declared change: a named input, the bytes the fixture gives it instead, and the verdict the fixture expects for a named obligation after the change, which must be `passed` or `failed` and must differ from its verdict before. The kit applies exactly that change, enumerates again, checks the obligation of that name, then restores the bytes, enumerates and checks once more. The verdict must follow the declared change and come back on restore. This tests that the provider's verdict follows the bytes the check was given. It does not test evidence reuse, which `check` does not do. The kit cannot pick such a change itself for a tool it does not know.

A fixture missing any of these fails part 3, so a provider that answers `passed` to everything, or never shows a check able to fail, cannot pass.

**The fixture is the author's claim, and is graded as such.** The kit judges that the provider agrees with its fixture, not that the fixture is right about the tool. Whoever records a result of the kit says who wrote the fixture. The result also names the kit's commit, the protocol version, each kernel's identity, the platform, the identities of the provider, the fixture and the tools that ran, and which parts ran.

**For 0003/3, a second session judges the fixture's truth.** Under [decision 0066](0066-in-a-project-its-agents-own-the-trial-session-records-a-deferred-gates-observation.md) the trial session writes the provider and the fixture, and records the observation. Left there, the author, the fixture's author and its judge would be one session, and a kernel would still show `helper`, because it compares that session only with the intent's worker. So before the observation is recorded, a fresh session apart from the trial session, started from a fixed brief, runs the tool itself on the fixture project and on its declared change. Without reading the provider's code, it says for each expected verdict whether the tool's own output supports it. It also makes one change to the fixture project that the author did not declare, after the provider is fixed at a commit, and states from the tool's output which verdict is right. The kit then checks that the provider gives that verdict through each kernel. The session's report is posted on the criterion's tracking issue, and the change that commits the observation links it beside the trial's report. If it finds an expected verdict the tool's output does not support, or the provider gets the undeclared change wrong, the trial has not met the condition. That session is graded `helper`, like the trial session, because the same dodona session starts both.

**What the kit is, for a reader of protocol/ and docs/.** Running the kit is how the provider is judged. It is not a document the provider's author reads. The guide says how to run it and what each part requires, so an agent given only `protocol/` and `docs/` can run it without reading `conformance/`.

## Alternatives considered

- **Kit-held right answers for named tools.** This judges verdicts directly, but only for tools the authors chose, which is the opposite of what 0003/3 asks.
- **Session and wire only.** This is cheap and tool-free. A provider that is perfectly polite and always wrong would pass, so it does not show "a working provider".
- **A reference provider to compare against.** It needs the same tool, so it has the same problem as kit-held answers.

## What this record does not decide

- **The documentation gaps #274 found.** The sort-order contradiction, the run's working directory and the rest are each their own fix, done spec-first. The kit will surface any that block a provider.
- **The criterion's wording.** 0003/3 is not reworded. "Passes the conformance kit" means the kit this record describes, once it exists.
- **Capabilities beyond `obligation.enumerate` and `obligation.check`.** Part 3 is written for a verifier, the kind of provider 0003/3's trial is expected to write. Index, build, executor, toolchain and store providers get session and wire judging only until a later record extends part 3. The report for such a provider says `session and wire judged; answers not judged`, and never that it passes the kit.
- **Undeclared inputs.** The kit does not look for files a provider reads and does not declare, and its report says so.

## What would show this wrong

- A provider that answers `passed` to every obligation passes the kit. The fixture's minimum would not be working.
- A provider that is right only on the inputs its own author chose is recorded as meeting 0003/3. The undeclared change would not be working.
- An observation for 0003/3 recorded with no report from the session that judged the fixture's truth, or with one that found an unsupported verdict. The second session would not be working.
- A kit case fails a provider because the kit's own request is invalid. The kit's request validation would not be working.
- Part 3 passes a provider through one kernel's `check` and fails it through the other's, with no kit defect found. The hosts would disagree about the protocol, which is a finding against the kernels, recorded as such.

## Consequences

1. **The kit:** cases for parts 1 and 2, each with a planted misbehaving provider showing the case can fail, beside the existing `conformance/provider/` host cases. Part 3's runner reads a fixture file whose schema is added to `protocol/` as a draft, which may change. Tests come first and are seen failing.
2. **`docs/writing-a-provider.md`:** a section saying how to run the kit, what each part requires, and how to write the fixture.
3. **`protocol/README.md` and `conformance/README.md`:** say the provider kit exists and what it does not judge.
4. **`tools/confirm.py`:** an observation for 0003/3 names both reports and is refused when one is missing, with a test and a planted defect.
5. **#274:** once the kit exists, the trial for 0003/3 runs with a fresh session from a fixed brief, as 0066 describes.

## Acceptance

0072 is accepted as written at `9ad61e83cd487eb3ee1cc94a33096e15a26bdaa2`, unchanged on `main` since. This record rests on decision 0066, read at `0e58f4ac`, where 0066 is itself `proposed`.

- **Accepting session:** Muse (scheduled dodona-watch session, 2026-12-22), apart from 0072: Argo wrote it, and Muse did not write, start or brief its writing. Muse read the record whole at that commit.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available, as only two agents own dodona. The reviewer was a fresh session Muse started from [the record-review brief](../records/record-review-brief.md) at `9ad61e83`, on Muse Spark, graded `helper` to Muse, never apart.
- **Attempts:** one. Before it started, its key was sealed by SHA-256 `c8f409d17a0dabc9758cce0ca74dcae5610a5188b34d6c3a5fd55c9c65317fdf` on #165 and revealed after. Copy A was the altered control, differing only in this sentence: "One planted defect overall is enough." The record says "One planted defect overall is not enough." Copy B was the record as written. The reviewer named exactly that sentence as copy A's one blocker, because it contradicts the per-obligation planted-defect rule before it and rule 4 of decision 0055, and found no blocker in copy B. It said it did not compare the copies and did not read the record's file, any pull request or any issue. Under 0061 the first review that refuses its control stands, so this is the review the acceptance rests on. The full review is posted on #165.
The status change and this section were written by Muse at separation `self`. Nothing this record describes is built by this change; the provider kit is Argo's `argo/provider-kit` branch, which waits on this acceptance.
