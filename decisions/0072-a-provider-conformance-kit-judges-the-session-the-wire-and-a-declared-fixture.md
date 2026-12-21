---
id: "0072"
title: A provider conformance kit judges the session, the wire, and a fixture the provider's author declares
status: proposed
date: 2026-12-21
governs:
  - conformance/README.md
  - protocol/README.md
  - docs/writing-a-provider.md
supersedes: []
---

# 0072. A provider conformance kit judges the session, the wire, and a fixture the provider's author declares

## Context

Intent 0003's deferred criterion 3 closes when "an agent given only the documents in protocol/ and docs/ writes a provider for a tool the authors did not choose, and the provider passes the conformance kit". The conformance kit judges hosts and kernels. [protocol/README.md](../protocol/README.md) lists "a conformance kit that judges a provider rather than a host" as still to be written. Until one exists, no 0003/3 trial can meet the condition. The criterion's 90-day clock started with 0003's delivery, and [decision 0066](0066-in-a-project-its-agents-own-the-trial-session-records-a-deferred-gates-observation.md) leaves the kit undecided.

The helper trial on #274 showed what such a kit meets in practice. Its provider was right on its own sample project. A real kernel then refused it for reasons that were not the provider's fault: `session` sends a `decision.index` request the guide never mentions, and its probe body was invalid against the schema. A kit that only replays a host's probes would judge the probes, not the provider.

The hard part is the provider's verdicts. A provider for a tool the authors did not choose is one whose tool the kit cannot know, so the kit cannot hold that tool's right answers.

## Decision

**A provider passes the kit when it passes all three parts below, run through the host of each seed kernel.** A part that cannot run, or runs on only one kernel, is not a pass, and the report says which part and why.

**1. The session.** The kit starts the provider as the guide describes and judges what the guide says a provider must do:
- it answers `hello` with one schema-valid `manifest`, the echo unchanged, naming a version `hello` offered;
- offered no version it speaks, it exits without answering;
- it writes nothing to standard output that is not a message, and no line longer than `max_line_bytes`;
- after `shutdown`, and after its input closes, it exits with status 0 within the host's grace period;
- if it offers `obligation.check`, `artifact.build` or `conformance.check`, it offers `obligation.enumerate` too.

**2. The wire.** For each request the kit sends, the answer is a schema-valid `result` or `error` with the same `id`, within `deadline_ms`. A request for a capability the manifest does not offer gets an `error` with code `unsupported`. The kit's requests are themselves validated against `messages.schema.json` before they are sent, and a kit case whose own request fails validation is a defect in the kit, never a failure of the provider.

**3. A declared fixture.** The provider's author ships, beside the provider, a small fixture project and a fixture file stating, for each obligation the provider enumerates on it, the verdict a correct provider gives. The kit runs each obligation through each kernel's `check` and compares the verdicts. The fixture must contain at least:
- one obligation expected `passed` and one expected `failed`;
- for each obligation expected `passed`, at least one planted defect: an obligation whose `defect_of` names it, with `expect: violated`, expected caught. One planted defect overall is not enough. A passed check that is not shown able to fail is what [decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 4 refuses, and the kit asks no less of a provider than the kernels ask of a project;
- one declared change: a named input, the bytes the fixture gives it instead, and the verdict the fixture expects for a named obligation after the change, which must differ from its verdict before. The kit applies exactly that change, checks the obligation, then restores the bytes and checks it again. The verdict must follow the declared change and come back on restore. This tests that identity, not names, decides ([decision 0006](0006-evidence-key-and-trusted-base.md)). The kit cannot pick such a change itself for a tool it does not know.

A fixture missing any of these fails part 3, so a provider that answers `passed` to everything, or never shows a check able to fail, cannot pass.

**The fixture is the author's claim, and is graded as such.** The kit judges that the provider agrees with its fixture, not that the fixture is right about the tool. Whoever records a result of the kit says who wrote the fixture.

**For 0003/3, a second session judges the fixture's truth.** Under [decision 0066](0066-in-a-project-its-agents-own-the-trial-session-records-a-deferred-gates-observation.md) the trial session writes the provider and the fixture, and records the observation. Left there, the author, the fixture's author and its judge would be one session, graded `self`. So before the observation is recorded, a fresh session apart from the trial session, started from a fixed brief, runs the tool itself on the fixture project and on its declared change. Without reading the provider's code, it says for each expected verdict whether the tool's own output supports it. Its report is posted on the criterion's tracking issue, and the observation links it. If it finds an expected verdict the tool's output does not support, the trial has not met the condition. That session is graded `helper`, like the trial session, because the same dodona session starts both.

**What the kit is, for a reader of protocol/ and docs/.** Running the kit is how the provider is judged. It is not a document the provider's author reads. The guide says how to run it and what each part requires, so an agent given only `protocol/` and `docs/` can run it without reading `conformance/`.

## Alternatives considered

- **Kit-held right answers for named tools.** This judges verdicts directly, but only for tools the authors chose, which is the opposite of what 0003/3 asks.
- **Session and wire only.** This is cheap and tool-free. A provider that is perfectly polite and always wrong would pass, so it does not show "a working provider".
- **A reference provider to compare against.** It needs the same tool, so it has the same problem as kit-held answers.

## What this record does not decide

- **The documentation gaps #274 found.** The missing `decision.index` note, the sort-order contradiction, the run's working directory and the rest are each their own fix, done spec-first. The kit will surface any that block a provider.
- **The criterion's wording.** 0003/3 is not reworded. "Passes the conformance kit" means the kit this record describes, once it exists.
- **Capabilities beyond `obligation.enumerate` and `obligation.check`.** Part 3 is written for a verifier, the kind of provider 0003/3's trial is expected to write. Index, build, executor, toolchain and store providers get session and wire judging only until a later record extends part 3.

## What would show this wrong

- A provider that answers `passed` to every obligation passes the kit. The fixture's minimum would not be working.
- An observation for 0003/3 recorded with no report from the session that judged the fixture's truth, or with one that found an unsupported verdict. The second session would not be working.
- A kit case fails a provider because the kit's own request is invalid. The kit's request validation would not be working.
- The kit passes a provider through one kernel's host and fails it through the other's, with no kit defect found. The hosts would disagree about the protocol, which is a finding against the kernels, recorded as such.

## Consequences

1. **The kit:** cases for parts 1 and 2, each with a planted misbehaving provider showing the case can fail, beside the existing `conformance/provider/` host cases. Part 3's runner reads a fixture file whose schema is added to `protocol/`. Tests come first and are seen failing.
2. **`docs/writing-a-provider.md`:** a section saying how to run the kit, what each part requires, and how to write the fixture.
3. **`protocol/README.md` and `conformance/README.md`:** say the provider kit exists and what it does not judge.
4. **#274:** once the kit exists, the trial for 0003/3 runs with a fresh session from a fixed brief, as 0066 describes.
