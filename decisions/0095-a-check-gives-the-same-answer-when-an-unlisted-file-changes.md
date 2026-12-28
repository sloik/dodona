---
id: "0095"
title: A check gives the same answer when an unlisted file changes
status: accepted
date: 2026-12-27
governs:
  - conformance/provider/
  - conformance/README.md
  - docs/writing-a-provider.md
  - MODEL.md
supersedes: []
amends:
  - "0072"
---

# 0095. A check gives the same answer when an unlisted file changes

## Context

The [input trial](../docs/reviews/2026-12-22-undeclared-input-trial.md#proposed-provider-kit-case) changed a file a check read and its provider did not list. The key stayed the same. A project used an old pass where a fresh check failed ([issue 426](https://github.com/sloik/dodona/issues/426)).

An executor can give a tool just the files of its run. The provider itself can still read a setting from the project, use it to pick an option for that run or use it to decide the verdict. [Decision 0072](0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md) leaves undeclared inputs outside the provider kit. A fixture already gives us some files we can try.

## Decision

Add the rule `unlisted` to part 3 of 0072. It applies to each obligation of the fixture, including a planted defect and a check expected to end in `error`.

1. Keep the obligation as enumerated on the original project, with the file lists filled in as [0086](0086-an-answer-may-leave-its-file-lists-out-and-a-key-holds-one-digest-for-each-list.md) says. Keep the verdict and the ordered run descriptions each kernel saw. An omitted `inputs` list names every file the fixture gave the provider.
2. In the kit's private copy, take **one fixture file at a time** outside those inputs. Ask the first kernel again with that file absent and the second with that file holding different bytes. Put its bytes back after each trial, also when a trial stops early. Keep the check and its inputs fixed throughout. Enumerating again could change the question.
3. Compare each answer with the **same kernel's** answer before the trial. A different verdict, including a refusal in place of a verdict, breaks the rule with `another-verdict`. A different sequence of run descriptions breaks it with `another-run`, even when the verdict is the same. Name the obligation and file. A tool that could not be run, a kernel that stopped or an unavailable comparison leaves the rule unjudged. The kit still distinguishes a failure of its own from a provider's mistake.
4. Say in `undeclared_inputs` what was tried. Where every obligation lists every fixture file, the rule holds without another check and the result says why. A part that could not be judged cannot earn a pass.

The change handed in for `--undeclared` still has its own verdict and its own rule. It asks a different question about a file the provider may have listed.

## Limits

This samples the provider's behaviour on the fixture. The kit observes verdicts and requested runs. It cannot say which files a process opened. A difference may also come from a provider or tool that varies between runs. A read that changes neither answer goes unnoticed, as does a tool's optional read of a file the executor never gives it. Other files, environment variables, network access, executor isolation and the reuse of old results are outside this rule. It changes no key and grants no isolation level.

## Alternatives considered

- **Change every unlisted file together.** Two settings that used to match can still match after both disappear or both get the same other bytes. Small fixtures let us change them separately.
- **Remove the file only.** A provider may use a default when it is absent. Conversely, changing the bytes alone misses a provider that only asks whether the file exists.
- **Compare verdicts only.** A provider can change a time limit and still get the same answer on its small fixture.

## What would show this wrong

- The kit accepts a verifier whose verdict depends on the presence or contents of an unlisted fixture file, or whose requested limit changes under one of the trials.
- It refuses a verifier for reading a listed input, including one covered by an omitted list.
- A stopped trial earns a pass, changes the author's files or leaves a later check with different bytes.

## Acceptance

Accepted as written at `2490a662c41ca155491c496face0f790dbfee48a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/kernel-four` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "Compare each answer with the other kernel's answer before the trial." The key was sealed on #165 before the reviewer started (comment 8150766008, SHA-256 `a672fc7fdf4e7355f67c6f7b05c308fd00ad1c19328a052470e9bb40936fa529`) and revealed with the full review after it (comment 8150837468).
