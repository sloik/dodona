---
id: "0085"
title: Each Node test file is one check, and its verdict is Node's own
status: accepted
date: 2026-12-26
governs:
  - conformance/provider/node-test-fixture.json
  - docs/first-run.md
  - docs/writing-a-provider.md
  - providers/README.md
  - providers/node-test/provider.py
supersedes: []
amends:
  - "0035"
  - "0056"
  - "0081"
---

# 0085. Each Node test file is one check, and its verdict is Node's own

## Context

[Decision 0035](0035-a-test-runner-provider.md) makes a check of a test file only if its name ends in `.test.js` and it holds exactly one top-level `test('…')`. That suits dodona's own evidence, which was written for it, and almost nobody else's ([issue 507](https://github.com/sloik/dodona/issues/507)). In five public projects, on 26 December 2026:

| Project | Test files, by rule 1 below | Checks under 0035 |
|---|---|---|
| undici | 470 | 1 |
| fastify | 206 | 36 |
| pino | 58 | 9 |
| nodejs.org | 38 | 0 |
| marked | 7 | 0 |

For the other files the report says nothing, or that they were refused. Each refusal is a doubt, so such a project can't pass, whatever its goals ask for. 0001/4 asks for a trial on exactly such a project.

**One check for every test** was looked at first. Two measurements speak against it:

- **Many tests can't be read from the text.** They stand in a loop, a condition or a function, a helper makes them, or their name holds a `#`. In 91 of the 747 files that load `node:test` and hold tests, a reader of lines sees only some of them, and in 43 none.
- **It costs one run of the whole file for every test,** because a run belongs to one check. For fastify that is about 1,760 runs instead of 206. Running a test alone is no way out. One that needs an earlier test of its file fails alone, and then dodona contradicts the project's own run.

**One check for every file** needs one run for the file and no name from it. And its verdict can be compared with what the project's own `node --test` says.

## Decision

**1. Every test file is one check.** A bound file that ends in `.js`, `.mjs` or `.cjs` is a test file if it is named `test` or `X.test` before that ending, or if it loads `node:test`, by any of the ways a script has. A script that only names it, as in a list of settings, isn't one. Whether a test file really holds a test is what its run says.

Two kinds of file are refused by name, so that nobody takes the report's silence for a check:

- one named like a test that ends in `.jsx`, `.ts`, `.mts`, `.cts` or `.tsx`, with the code `not-js`, as under [0081](0081-a-node-tests-cases-count-as-its-own-and-a-test-file-without-a-test-is-refused.md);
- one whose name Node reads as a pattern, with `name-is-pattern`. `node --test -- [ab].test.js` runs `a.test.js` if there is one, and its result would count for the other file.

0081's rule 4 also refuses a file in which the provider finds no test (`no-test`). That ends here.

**2. The check is called `FILE`, or `FILE::NAME` if the file shows just one test.** It does if exactly one of its lines starts with a call of `test`, `it`, `describe` or `suite`, and that call is `test('NAME', …)`, with the name in plain quotes. A name that Node prints in another way doesn't count (one with a `#`, a backslash or a control character), and neither does the file's own.

**3. A check runs its file once, as 0035 does,** with `node --test --test-reporter=tap -- FILE`. The first row that fits decides:

| What Node reports | The check |
|---|---|
| A test or a case passed, nothing failed, the exit status is 0, and for `FILE::NAME` exactly one top-level test of this name is there and passed | `passed` |
| A package wasn't found ([0088](0088-installed-packages-are-a-tool-that-stands-in-the-projects-own-folder.md)) | `error`, `package-not-found` |
| For `FILE::NAME`: no test of this name, more than one, or one that is marked | `error`, `not-this-test` |
| A test ran, something failed, and the exit status is 1 | `failed` |
| No test ran, or all that did are marked | `error`, `no-test-ran` |
| Anything else | `error`, `result-and-exit-disagree` |

**Marked** means skipped, to do or expected to fail. A test that is marked, or stands in something marked, says nothing about the file. How many were skipped or are to do stands in the result, as its `reach`.

**What fails outside every test is a failure of the file:** an error after the last test, a failing hook at the top level, an exit status that the file sets. Node reports it under the file's own name. If there is nothing else, no test ran.

**4. A planted mistake names the test that has to notice it.** The sidecar of [0056](0056-a-node-test-names-its-planted-defects-in-a-sidecar.md) may stand beside any test file: `X.defects.json` beside `X.js`, `X.mjs` or `X.cjs`. If two test files share that `X`, nothing tells whose it is, and it is refused with `defects-of-two-files`. An entry's `test` is the name of a top-level test or suite. A name that no line shows may still be right, so the run decides that too.

The provider's runner runs the whole file twice, as under 0056:

- **On the unchanged copy** the file has to end with exit status 0, and the one top-level result that carries the name has to have passed, unmarked. Otherwise the check is an `error`, `clean-copy-failed`. If no result carries the name, or more than one, it is `defect-test-unknown`.
- **On the copy with the mistake** only that result decides, with its own cases, by 0081's table. What the file's other tests do says nothing about it.

Node hands a reporter the cases of a test right before the test itself, in the order in which they are written, also if they run at the same time. That tells which failure belongs to which top-level test.

## What changes for a file with one test

Its check keeps its name, and it passes in the cases in which it passed before. Two results change:

- **It may hold more tests, which no line shows.** That was an `error` under 0035. Now all of them have to pass, and the one that gives the check its name has to be there.
- **It may fail after its test,** through a late error or an exit status of its own. That was an `error` too, because result and exit status disagreed. Now it is `failed`, as `node --test` says.

## What it costs

- **A criterion can name a file with several tests, but not one test in it.** Whoever needs that puts the test into a file of its own.
- **A second test in a file changes the name of its check** from `FILE::NAME` to `FILE`. A criterion that asks for the old name gets a doubt, because no check matches it. Naming every check after its file would avoid that. But then a criterion on a file with one test would go on passing after that test was replaced by another, and today it doesn't.
- **A test that is skipped isn't missed,** as long as another one in the file passed. Only the number in the result shows it.
- **A helper that loads `node:test` gets a check as well,** for example one that uses only its mocks. No test runs in it, so the check ends in `no-test-ran`. That matters only to a criterion whose pattern takes it in. A refusal would be worse: the project would stay in doubt for as long as its tests need that file.
- **So does a file written for another test library.** 11 of pino's 58 test files use `tape`. Node finds no test of its own in them, and the check says so.
- **A test can fail because an earlier test in its file failed first** and left something behind. A planted mistake counts as noticed then, although the named test didn't look at it. Whoever wants more certainty puts the test into a file of its own.

## What this does not settle

- **A test file that doesn't say so.** If a file's name isn't like a test's and it gets `test` from a module of the project instead of `node:test`, the report doesn't mention it.
- **TypeScript and JSX.** Node runs some of these files itself. Which ones depends on its version and on the project's settings.

## Alternatives considered

- **Go on refusing a file in which no line shows a test.** fastify and pino each have a test file that loads its tests from another file. The refusal would keep both projects in doubt, for files that hold tests.
- **Run one test of a file by its name,** with `--test-name-pattern`. The pattern `/^adds$/` also runs a case called `adds` in another suite. And a test that needs an earlier one fails alone.
- **Write the file's name so that Node doesn't read a pattern in it.** Then such files would need a runner of their own instead of the plain command. None of the 779 files above has such a name.

## Consequences

Each case was written first and seen to fail.

1. **Which files are checks, and what they are called,** for names, endings and ways to write a test, on every platform.
2. **How a file can end:** with tests that fail, run out of time, are skipped or to do, with suites that are empty or break, with failing hooks and late errors, and with a process that ends inside a test. Each is a real file, run with Node and judged as the table says.
3. **Reports that this Node doesn't write,** because another version does or because results, count and exit status don't agree.
4. **Planted mistakes in a file with several tests:** noticed by the named test, only by another, by a case of a suite, or beside a test that can't load a module.
5. **The kit's fixture** has such a file, and both kernels host it on every platform.

`gap_a_test_file_is_judged_as_a_whole` plants a mistake for each of these rules in the provider and requires the case beside it to fail.

**What was tried by hand** with the finished provider and Node 24.23.0 on macOS (`self`): every test file of [pino at `1cb7c3aeab`](https://github.com/pinojs/pino/tree/1cb7c3aeab) and [fastify at `683453c473`](https://github.com/fastify/fastify/tree/683453c473), with their packages installed. Of the 264 checks, 249 passed and 2 failed, and `node --test FILE` ended the same way each time. 13 got no answer: 11 of pino's files use `tape`, and 2 of fastify's need a bundle that has to be built first.

Neither kernel changes. A project that uses the Node provider gets new keys once, because the provider's own files change.

## What would show this wrong

- A file for which `node --test` reports a failure and the check says `passed`, or one that passes there with a test in it and doesn't pass here.
- A file that loads `node:test` and that the report doesn't mention.
- A planted mistake that counts as noticed although the test it names passed, or failed for something other than its own code.
- A project whose criteria need single tests and that can't reasonably split its files.

## Acceptance

Accepted as written at `330ae3e905d0fc92f364357ef75bdd2dd8057d82` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/ordinary-projects` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "A test or a case passed, even if another test in the file failed, and the exit status is 0" The key was sealed on #165 before the reviewer started (comment 8113868766, SHA-256 `d1f8490b2d859e3df5ed47b3b19bc3fe3c1b1bca14946763716212ca81bb1323`) and revealed with the full review after it.
