---
id: "0081"
title: A Node test's cases count as its own, and a test file without a test is refused
status: accepted
date: 2026-12-25
governs:
  - providers/node-test/provider.py
  - docs/writing-a-provider.md
supersedes: []
amends:
  - "0035"
  - "0056"
---

# 0081. A Node test's cases count as its own, and a test file without a test is refused

[Amended by 0085](0085-each-node-test-file-is-one-check-and-its-verdict-is-nodes-own.md), once that record is accepted: a test file in which no line shows a test is no longer refused but run, and its run says whether it holds one.

## Context

[Decision 0035](0035-a-test-runner-provider.md) allows one top-level test per evidence file. A file with several cases keeps them as subtests of that one test:

```js
test('adds', async (t) => {
  await t.test('nothing', () => assert.equal(add(0, 0), 0));
  await t.test('two numbers', () => assert.equal(add(1, 2), 3));
});
```

Whoever brings tests written with `describe` and `it` ends up with this form. Two fresh sessions did, while they tried the first-run page ([issue 482](https://github.com/sloik/dodona/issues/482)). Three things then go wrong.

**A planted defect that a case notices ends in an error** ([issue 491](https://github.com/sloik/dodona/issues/491)). Node gives the test itself the `failureType` `subtestsFailed`, and gives `testCodeFailure` to the case, one level down. [Decision 0056](0056-a-node-test-names-its-planted-defects-in-a-sidecar.md) reads only the test's own result, and names `subtestsFailed` as an example of what isn't the test's own failure. So such a test can never be shown able to fail. Under a policy with `non_vacuity = true` its criterion stays open, however good the test is.

**A planted defect that nothing noticed can count as caught.** 0056 rules out a test that failed because a file couldn't be loaded, and one that failed in any way but in its own code. It reads both from the text Node prints, and that text doesn't always tell. If a hook fails, a case runs out of time or a case can't load its module, the test often trips over what is missing then. It fails in its own code, only that is read, and the defect counts as caught. The same happens if the test's code wraps the load failure in an error of its own.

**A test file in which the provider finds no test is never mentioned** ([issue 487](https://github.com/sloik/dodona/issues/487)). A file with two tests is refused, and the report names it. A file with none, for example one whose tests all stand inside a `describe`, gives no obligation and no refusal. Its author sees a report without that file in it, and can take that for "checked". The same goes for a file called `x.test.mjs` or `x.test.ts`.

This project's own evidence has none of the three: every test file holds one test, and no test has cases. Its first-run page does gain. The second test there has two cases, and only with rule 1 can the page plant a mistake for it ([issue 489](https://github.com/sloik/dodona/issues/489)).

## Decision

**1. Every failure in the test counts, its own and those of its cases, at every depth.** The first row that fits decides:

| What failed | The check |
|---|---|
| Something couldn't be loaded | `error`, `defect-broke-loading` |
| Something that isn't the code of the test or of a case: a hook, say, or a time limit | `error`, `not-the-tests-own-failure` |
| Something, and nothing shows whose failure it is | `error`, `failure-untraceable` |
| Only the code of the test or of its cases | `passed`: the defect was caught |

Two kinds of result aren't read. One only points to another failure (`subtestsFailed`, `cancelledByParent`). The other stands below a result that Node doesn't count as a failure, because that one is marked `todo` or is expected to fail. If nothing is left to read, the check is `not-the-tests-own-failure`.

**2. Node is asked, and its printed report isn't read.** For both runs of a planted defect, the provider's runner hands Node a reporter of its own. Node gives a reporter every result, with the error itself. The reporter says two things about each failure: Node's word for its kind (`failureType`), and where the error was made. The second is told by the calls listed in the error's stack trace, from the innermost outwards, up to the first one in which Node's test runner runs something:

- **It couldn't be loaded** if one of the calls before that is in Node's module loader, or if the error has the code of a module that is missing or can't be loaded that way. This holds for the error and for what it names as its cause, up to eight deep.
- **It is the code of the test or of a case** if what the test runner runs there is a test (`Test.run`), and Node's word for the kind is `testCodeFailure`, `uncaughtException` or `unhandledRejection`.
- **It is a hook's** if what it runs is a hook (`TestHook.run`).
- **Nothing shows whose it is** if there is no such call, or no stack trace at all.

Only the calls are read, below the message, so no text in a message can pass for one.

**3. The two runs differ in the replacement and in nothing else.** Both are made by the same command, and each gets a fresh copy and an empty folder for temporary files. A run that prints more than 8 MiB is stopped, as under 0056, and counts for nothing. 0056 takes it to have no exit status then. But Node's test runner catches the signal and ends with 1, as if the test had failed, so the provider's runner now goes by the stop itself.

**4. A test file in which the provider finds no test is refused by name**, with the code `no-test`. A test file is, as in 0035, one named `test.js` or ending in `.test.js`. One named like it that ends in `.mjs`, `.cjs`, `.jsx`, `.ts`, `.mts`, `.cts` or `.tsx` instead is refused with the code `not-js`. Any other name is no test file here: not `x.test.json`, and not `x.Test.js` either, because letter case counts.

Everything else in 0056 stays: the clean copy passes first, the one top-level result names the test, and the exit status is 1. An ordinary check of a test is read as before, from the printed report.

## What gets looser, and what stricter

Rule 1 is looser where only cases failed: a result that was an error can now count. The guard is the one that a test without cases has. The test passed on the unchanged copy first, and after the replacement nothing failed but its own code.

Everything else is stricter, and rule 2 has a price. Node doesn't always note which test some code belongs to. A failure in such code ended in `caught` until now in some cases. It is `failure-untraceable` now:

- an error thrown in a timer, a callback, an event's listener, a stream or a worker, or handed to `done`;
- something thrown that isn't an error, such as a string;
- a plan that isn't met (`t.plan`), and what `Promise.any` rejects with;
- any failure, if the project switches stack traces off or formats them in its own way.

An own failure beside it doesn't help, because the other one could be a hook's. The remedy is in the test: let it wait for the work and assert on the outcome, for example with `await assert.doesNotReject(…)`. Or plant a mistake that gives a wrong answer and doesn't throw.

Two smaller prices. An error that is made while a module loads and thrown later looks like a load failure. And a test that depends on how long a stack trace is, already fails on the unchanged copy, because rule 2 needs whole ones.

Rule 4 is stricter. A project whose binding takes in a test file without a readable test could pass until now. It gets a doubt and is `unknown`, until the file has a test of that form or `match` leaves it out. A project that brings many files written with `describe` has to name the ones it has adapted. That is the price of a report that leaves nothing out, and a file with two tests costs the same already.

## What this does not settle

- **Cases that are skipped.** A test whose cases are all skipped still passes, as under 0035. A planted defect shows it, because then nothing notices the defect.
- **Why a file was refused.** The report names the file and drops the provider's reason ([issue 486](https://github.com/sloik/dodona/issues/486)).
- **Tests inside a `describe`** stay unread, as under 0035.

## Alternatives considered

- **Go on reading the printed report.** The first version of this record did, with more rules for reading it. A session I had started to look for holes found several, and each new rule left the next one. What the report doesn't say can't be read out of it: a hook's failure and a test's own can look the same there.
- **Let the test's own failure decide, and read the cases only if it has none.** The first version did that too. But the test's own failure is often what a failed hook, a time limit or a missing module leads to.
- **Count a failure that shows nobody whose it is.** Nothing in timers and callbacks would be lost. But a hook that rejects from a timer looks the same, and so does a module that fails in an `await` of its own while it is loaded. Both would count as noticing the defect.
- **Count `subtestsFailed` as it is.** It's simpler. A hook that fails, a case that runs out of time or a module that no longer loads would then count. 0056 rules that out for a test without cases.
- **Make every case an obligation of its own.** That is the exact form: each case would have its own result and its own planted defects. But a case gets its name while the file runs, and 0035 lists only names that can be read without running anything.
- **Mention a file without a test and don't refuse it.** An answer to `obligation.enumerate` holds obligations and refusals, and nothing weaker. A new kind of remark would change the protocol and both kernels.

## What would show this wrong

- A planted defect counted as caught although something couldn't be loaded, a hook failed, time ran out, or nothing shows whose failure it was.
- A test that asserts in its own function or in a case's, waits for the work it starts, and still doesn't get its planted defect counted.
- A text that a test prints or puts into a message, and that changes the answer.
- A supported version of Node that names the calls in another way. No planted defect would count there any more, so it would be noticed. For this record, 176 ways for a test to pass or fail under a planted defect were tried on five versions, from 22.0.0 to a preview of 27. Each ended as the rules say. The provider from before answers 140 of them otherwise: it counts 27 as caught though nothing shows it, and refuses 64 that the test did catch.
- A file with a name that rule 4 lists, and that neither an obligation nor a refusal names.

## Acceptance

Accepted as written at `51977b2afae9ddeaa1e4f675f041618049a2580a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "A planted defect also counts as caught when a hook failed, as long as a case also failed in its own code." The key was sealed on #165 before the reviewer started (comment 8221825744, SHA-256 `3c9d7899a4aeac15c4de8d0e4bb7e16da719f9995fc10103031f324539f22eb3`) and revealed with the full review after it.
