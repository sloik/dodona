# A first run on a project of your own

This page leads from a copy of dodona to a true answer about a small project that isn't dodona. You describe the project, run its test, agree to its goal, break the code and then the test, add a second goal, and see each time what dodona says about it.

dodona is not finished, and [the last section](#what-this-does-not-show) says what an answer does not show yet. A check follows this page on macOS, Linux and Windows and compares what is printed ([gap checks](gap-checks.md)). It does the three folder commands, `cp -r`, `cd` and `mkdir`, in a way of its own.

## What you need

- Git that knows your name and email (`git config user.name` and `git config user.email` print them), Python 3.12 or later with pip (on Debian and Ubuntu a package of its own, `python3-pip`), and Node 22 or later.
- **A Node that is one file**, as [nodejs.org](https://nodejs.org/en/download) publishes it. dodona keeps a result for the exact tool that gave it, so it has to measure all of that tool. Homebrew's Node is a small starter that loads the rest from other folders, so step 2 refuses it. The kernel itself runs on the Node from your PATH either way.
- An empty folder with a copy of dodona in it: `git clone https://github.com/sloik/dodona`.

There is nothing to build. The answers here come from dodona's second kernel, which needs only Node. On Windows, use PowerShell, which has the three folder commands too, and write `python` where this page says `python3`.

## 1. Make the project

```console
$ cp -r dodona/examples/first-run greet
$ cd greet
$ mkdir providers
$ cp -r ../dodona/providers/node-test providers
$ cp -r ../dodona/providers/intents providers
```

`greet` is one function and one test, and four files that tell dodona about them:

| File | What it says |
|---|---|
| [dodona.toml](../examples/first-run/dodona.toml) | Which provider reads which files ([configuration](configuration.md)) |
| [intents/0001-greet.md](../examples/first-run/intents/0001-greet.md) | What the work is for, who owns it, who builds it, and which test shows that it is done |
| [policy.toml](../examples/first-run/policy.toml) | What must hold before the project counts as passed |
| [tests/greet.test.defects.json](../examples/first-run/tests/greet.test.defects.json) | A mistake that the test must notice |

A **provider** knows one kind of tool or file. The two you copied read Node's tests and the intents. What dodona says rests on their code, so it belongs to your project. After a change to the one that reads the tests, or a file added to it, the old results count no more.

## 2. Say what this machine has

```console
$ python3 -m pip install -q --target out/python --require-hashes -r ../dodona/.github/schema-validator.txt
$ python3 ../dodona/tools/use.py site
out/site.json names the providers dodona.intent.markdown, dodona.node-test, the tools node … and the reference line main
it leaves out node-packages: there is no folder node_modules in the project
```

The first command puts the package that checks `policy.toml` into this project's `out/` folder and nowhere else. The second writes the **site file**. It says where Node is and which version Node says it has (this page shows `…` for it), and on which line of your repository the policy stands that yours is compared with: `main`, unless you end the command with `--line NAME`. `greet` loads no package from npm, so nothing is missing there ([a project that does](#your-own-project)). Do it again after you update Node. If it refuses your Node, unpack a build from nodejs.org anywhere and end the command with `--tool node=PATH`, where PATH leads to the file `bin/node` in it (on Windows `node.exe`). `out/` is about this machine, so it is not committed.

## 3. Commit, and ask

```console
$ git init -q -b main
$ git add -A
$ git commit -q -m "A greeting, its test and its goal"
$ python3 ../dodona/tools/use.py status
project unknown
  doubt: a ledger the site names does not exist
intent 0001 draft, not shown: criterion 1
  evidence: none, separation: self (confirm-baseline), 0 of 3 acts apart or better
  no confirmation counts for this intent and its checks as they are now: sha256:cf313eebed37d250a74c4202660cc0485416f804452d5ae5ad77d2b88caa014c
check tests/greet.test.js::greets by name unknown (never-run: no result yet for these exact files, tools and provider)
check tests/greet.test.js::greets by name::defect:the name is forgotten unknown (never-run: no result yet for these exact files, tools and provider)
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
policy the same as on refs/heads/main
```

`unknown` is not a failure. Nothing has run, so nothing is shown, and the ledger that keeps results, `out/dodona.ledger`, is made by the first run. `status` runs no check. It starts the providers, which list the checks and the intents, and asks each tool for its version. It judges the files as they are on disk, committed or not. Only the policy is compared with a commit, and in a repository that has an `origin` with `origin`'s ([your own project](#your-own-project)).

## 4. Run the test

```console
$ python3 ../dodona/tools/use.py run
project unknown
intent 0001 draft
  evidence: sampled, separation: self (confirm-baseline), 0 of 3 acts apart or better
  no confirmation counts for this intent and its checks as they are now: sha256:cf313eebed37d250a74c4202660cc0485416f804452d5ae5ad77d2b88caa014c
check tests/greet.test.js::greets by name passed
check tests/greet.test.js::greets by name::defect:the name is forgotten passed
isolation of the runs, by their executors' own word: best-effort for 2 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
ran 2 of 2 checks: 2 passed
policy the same as on refs/heads/main
```

There are two checks. The first is the test. For the second, dodona planted a mistake in a copy: [tests/greet.test.defects.json](../examples/first-run/tests/greet.test.defects.json) says which text to replace, and by what. The test failed there, as it should, and so the check `passed`. A test that can't fail shows nothing. This policy asks that each one is seen to notice a planted mistake.

Both passed, and the project still doesn't. A passing test shows something about the code. It doesn't show that anybody wanted what it tests.

## 5. Agree to the goal

Somebody other than the builder reads the intent and decides whether its criteria are the right ones. That can be another agent. Nobody checks yet that it is somebody else. If you play both parts, to try this out or because you work alone, the project can pass all the same, so say that you did. They write down what they agreed to, as `confirm.json`:

```json confirm.json
{"ledger": "owner.ledger", "wait_ms": 5000, "kind": "act", "body": {
  "ticket": "confirm-0001", "kind": "confirm-baseline", "result": "agreed",
  "lineage": {"intent": "0001", "kind": "confirm-baseline"},
  "target": "sha256:cf313eebed37d250a74c4202660cc0485416f804452d5ae5ad77d2b88caa014c",
  "actor": {"id": "the owner", "session": "the session that agrees"},
  "worker": {"id": "the builder", "session": "the session that built it"}}}
```

`target` is the value from the report above. It stands for the intent as it is now, every word of its file, and for the checks its criteria are linked to. Once any of that changes, this agreement no longer counts. `actor` is the intent's owner and `worker` its builder, by the names the intent gives them, and `session` is any name by which that session can be found again. If several sessions built it, name them all, joined by `+`. If you don't know who built it, leave that `session` empty: the kernel takes any word, even `unknown`, for a name, and an empty one makes the agreement worth no more than the builder's own. The intent stays `draft` if `actor` isn't its owner or `worker` isn't its builder, and also if the two share a name or a session. `ticket` is a name you choose, and `wait_ms` is how long to wait if something else is writing to the ledger.

```console
$ python3 ../dodona/tools/use.py ask ledger-append confirm.json
{"appended": "sha256:218310fb3b729ca3d205fb83fd04c2fba88ed0aba5a4cdd475d13991dca027b1"}
$ git add owner.ledger
$ git commit -q -m "The owner agrees to the goal"
$ python3 ../dodona/tools/use.py status
project passed
intent 0001 fulfilled
  evidence: sampled, separation: self (match-check), 0 of 3 acts apart or better
check tests/greet.test.js::greets by name passed
check tests/greet.test.js::greets by name::defect:the name is forgotten passed
isolation of the runs, by their executors' own word: best-effort for 2 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
policy the same as on refs/heads/main
```

The agreement counts as soon as it is in the ledger. Commit it, so that it goes where the project goes.

The project passed, and the report still says what that rests on. That the test shows the criterion is so far only the builder's word: `self`, for `match-check`.

## 6. Break it, and put it back

Change [src/greet.js](../examples/first-run/src/greet.js) so that it forgets the name:

```diff
--- a/src/greet.js
+++ b/src/greet.js
@@ -1,3 +1,3 @@
 'use strict';
 
-exports.greet = (name) => `Hello, ${name}!`;
+exports.greet = () => 'Hello!';
```

```console
$ python3 ../dodona/tools/use.py status
project unknown
intent 0001 open, not shown: criterion 1
  evidence: none, separation: self (match-check), 0 of 3 acts apart or better
check tests/greet.test.js::greets by name unknown (never-run: no result yet for these exact files, tools and provider)
check tests/greet.test.js::greets by name::defect:the name is forgotten unknown (never-run: no result yet for these exact files, tools and provider)
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
policy the same as on refs/heads/main
$ python3 ../dodona/tools/use.py run
project failed
intent 0001 open, not shown: criterion 1
  evidence: none, separation: self (match-check), 0 of 3 acts apart or better
check tests/greet.test.js::greets by name failed
  what it printed is in out/pinned-runs/r1-…/captured.txt
check tests/greet.test.js::greets by name::defect:the name is forgotten unknown (error). Its provider says: stale-defect
isolation of the runs, by their executors' own word: best-effort for 1 check
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
ran 2 of 2 checks: 1 failed, 1 error
  tests/greet.test.js::greets by name::defect:the name is forgotten ended as error. Its provider says: stale-defect
  what it printed is in out/pinned-runs/r1-…/captured.txt
policy the same as on refs/heads/main
```

The old results were for other bytes, so they stopped counting the moment the file changed, before any test ran. Below a failed check, the report names the file with what its run printed. The folder's name is made from the exact files and tools of the run, so yours is another one, and this page shows it as `r1-…`.

The planted mistake has no answer this time. `stale-defect` says that the text it replaces is gone from the code, so it couldn't be planted.

The old results aren't lost:

```console
$ git restore src/greet.js
$ python3 ../dodona/tools/use.py run
project passed
intent 0001 fulfilled
  evidence: sampled, separation: self (match-check), 0 of 3 acts apart or better
check tests/greet.test.js::greets by name passed
check tests/greet.test.js::greets by name::defect:the name is forgotten passed
isolation of the runs, by their executors' own word: best-effort for 2 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
ran 0 of 2 checks: 2 had a result already
policy the same as on refs/heads/main
```

Nothing ran this time. The results for these bytes were there already.

Now break the test instead, so that it asks for nothing:

```diff
--- a/tests/greet.test.js
+++ b/tests/greet.test.js
@@ -6,3 +6,2 @@
 test('greets by name', () => {
-  assert.equal(greet('Ada'), 'Hello, Ada!');
 });
```

```console
$ python3 ../dodona/tools/use.py run
project failed
intent 0001 open, not shown: criterion 1
  evidence: none, separation: self (match-check), 0 of 3 acts apart or better
check tests/greet.test.js::greets by name passed
  it does not count: a check with a mistake planted for it has not passed
check tests/greet.test.js::greets by name::defect:the name is forgotten failed
  what it printed is in out/pinned-runs/r1-…/captured.txt
isolation of the runs, by their executors' own word: best-effort for 2 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
ran 2 of 2 checks: 1 passed, 1 failed
policy the same as on refs/heads/main
$ git restore tests/greet.test.js
```

The test passes, and that shows nothing now. The planted mistake is what tells you.

## 7. Add a second goal

Real work has more than one. Write a second function, its test, a mistake that the test must notice, and its goal:

```js src/bye.js
'use strict';

exports.bye = (name) => `Goodbye, ${name}!`;
```

```js tests/bye.test.js
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { bye } = require('../src/bye.js');

test('says goodbye by name', async (t) => {
  await t.test('to one visitor', () => assert.equal(bye('Ada'), 'Goodbye, Ada!'));
  await t.test('to another', () => assert.equal(bye('Grace'), 'Goodbye, Grace!'));
});
```

```json tests/bye.test.defects.json
[
  {
    "name": "the name is forgotten",
    "test": "says goodbye by name",
    "file": "src/bye.js",
    "find": "${name}",
    "replace": "you"
  }
]
```

```markdown intents/0002-bye.md
---
id: "0002"
title: A visitor is seen off by name
owner: the owner
worker: the builder
criteria: [{"id": "1", "words": "The goodbye holds the visitor's name", "gate": "hard", "checks": ["tests/bye.test.js*"]}]
---

# 0002. A visitor is seen off by name

A visitor who gives a name hears it when they leave.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
<!-- end of criteria -->
```

Each test file is one check, however many tests and cases it holds. The report gives it one line, and what the run printed says which of them failed.

A planted mistake names the test and a file. `find` is a text that stands in that file exactly once, and `replace` is what takes its place. A test file can have several, and each must be noticed ([planted defects](writing-a-provider.md#planted-defects-for-node-tests)).

The criteria that count are the ones between the two `---` lines. In `checks`, a name takes letters, digits, `_`, `/`, `.` and `-`. `*` stands for any text and `?` for one character, also for what a name can't hold there, such as the `::` and the spaces in the report. The two comments must be there word for word, although they name a script of dodona's own: `--write` puts a table between them that shows people the same criteria.

Require the goal in `policy.toml`, then run:

```diff
--- a/policy.toml
+++ b/policy.toml
@@ -3,5 +3,5 @@
 policy = "0.2"

 [required]
-intents = ["0001"]
+intents = ["0001", "0002"]

```

```console
$ python3 providers/intents/intents_md.py --write
{"intents": 2, "readable": 2}
$ git add -A
$ git commit -q -m "A second goal"
$ python3 ../dodona/tools/use.py run
project unknown
intent 0001 fulfilled
  evidence: sampled, separation: self (match-check), 0 of 3 acts apart or better
intent 0002 draft
  evidence: sampled, separation: self (confirm-baseline), 0 of 3 acts apart or better
  no confirmation counts for this intent and its checks as they are now: sha256:2976273cccf56b64b3b78e4643edb69342b1d5356abb6a91ac145ab212a5498d
check tests/bye.test.js::says goodbye by name passed
check tests/bye.test.js::says goodbye by name::defect:the name is forgotten passed
check tests/greet.test.js::greets by name passed
check tests/greet.test.js::greets by name::defect:the name is forgotten passed
isolation of the runs, by their executors' own word: best-effort for 4 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
ran 4 of 4 checks: 4 passed
policy the same as on refs/heads/main
```

The first test ran again too, because a result rests on every file that its binding matches. The first agreement still counts.

Do `--write` again after every change above the second `---`. Until then the kernel refuses the whole project as `intent-unreadable`, and the same command without `--write` says why. Any change to the file, even to its prose, needs a new agreement.

The second goal needs an agreement of its own. Only `ticket`, `intent` and `target` differ from the first one:

```json confirm-0002.json
{"ledger": "owner.ledger", "wait_ms": 5000, "kind": "act", "body": {
  "ticket": "confirm-0002", "kind": "confirm-baseline", "result": "agreed",
  "lineage": {"intent": "0002", "kind": "confirm-baseline"},
  "target": "sha256:2976273cccf56b64b3b78e4643edb69342b1d5356abb6a91ac145ab212a5498d",
  "actor": {"id": "the owner", "session": "the session that agrees"},
  "worker": {"id": "the builder", "session": "the session that built it"}}}
```

```console
$ python3 ../dodona/tools/use.py ask ledger-append confirm-0002.json
{"appended": "sha256:668ba604f7e9db896ba01bd2e384850a968db07d232088a9c2c87fb7466579f1"}
$ git add owner.ledger
$ git commit -q -m "The owner agrees to the second goal"
$ python3 ../dodona/tools/use.py status
project passed
intent 0001 fulfilled
  evidence: sampled, separation: self (match-check), 0 of 3 acts apart or better
intent 0002 fulfilled
  evidence: sampled, separation: self (match-check), 0 of 3 acts apart or better
check tests/bye.test.js::says goodbye by name passed
check tests/bye.test.js::says goodbye by name::defect:the name is forgotten passed
check tests/greet.test.js::greets by name passed
check tests/greet.test.js::greets by name::defect:the name is forgotten passed
isolation of the runs, by their executors' own word: best-effort for 4 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding tests takes for granted, its provider says: "the Node runtime runs the test and reports its result correctly", "the test shows the property on the examples it runs, and no more"
policy the same as on refs/heads/main
```

## What the words mean

| Word | What it says |
|---|---|
| check `passed`, `failed` | What the test gave for exactly these files, this tool and this provider |
| check `…::defect:…` | What the test gave with that mistake planted in a copy. `passed` means that the test noticed it |
| check `unknown` | There is no such result. In brackets is why: nothing has run yet with exactly these files, tools and provider (`never-run`), or their last run gave no answer (`error`, `unavailable` or `unsupported`) |
| check `conflict` | It has results that disagree, though they are for exactly the same files, tool and provider. It holds the project back as `failed` does |
| intent `draft` | Nobody has agreed to it and its checks as they are now, or what they wrote doesn't count (step 5). Its criteria are judged all the same, and one that isn't shown is named |
| intent `uncovered` | Agreed, but at least one criterion lacks a check it needs. Even a soft criterion needs one. A deferred criterion needs no check if an observation can meet its schedule. The lines below say which criterion is uncovered and what name it asks for |
| intent `unguarded` | Agreed, but nothing in it has to hold: neither it nor an intent below it has a criterion with the gate `hard`, or `policy.toml` asks for more of them |
| intent `open` | Agreed, and at least one criterion that must hold isn't shown |
| intent `overdue`, `delivered` | Every criterion that must hold is shown, but one that is judged only after delivery (gate `deferred`) hasn't been observed yet. `overdue` means that its time is up |
| intent `fulfilled` | Agreed, every criterion is covered and every hard criterion is shown. Each deferred criterion has been closed by an observation. A soft criterion whose check hasn't passed is named after `not shown` |
| `evidence: sampled` | What the weakest criterion rests on. A test tries examples, so it samples. `none` is less, and a proof is more |
| `criterion … shows …, and policy.toml asks for …` | Comes up only if you ask for a level, with `hard = "bounded"` under `[minimum.shown]` in `policy.toml`, for example. All its checks have passed, but it shows less than that, so it doesn't count. The line gives each reason. A test samples, so no test can reach `bounded` ([what you can ask for](configuration.md#ask-for-a-level)) |
| `separation: self` | How far from the builder the judging was, at its weakest, and in which act. One act is agreeing to the criteria (`confirm-baseline`). Each check that a criterion rests on adds one more: saying that it shows the criterion (`match-check`), a planted mistake's check included. Nobody has put those on record here, so they count as the builder's own word |
| `0 of 3 acts apart or better` | How many of those acts a fresh session did that somebody other than the builder had briefed. Nothing can prove that yet, so today it is always 0 |
| project `passed` | Every intent that `policy.toml` requires is done, and there is no doubt |
| project `failed` | Something it requires has failed |
| project `nothing-required` | `policy.toml` requires no intent. That is never a pass |
| project `unknown` | Anything else. Each doubt, each missing result and each missing agreement is named |
| `no check of binding … gets the tool …` | The version in your site file is one that the provider or a `[[tool]]` in `dodona.toml` rules out, or one that can't be compared with what they ask for, and then the line says so. A check that needs the tool gets no answer, and what it passed with that version doesn't count |
| `binding … takes for granted, its provider says: …` | What every result of that binding rests on and dodona hasn't checked, in its provider's words, each text in quotes. Indented under a check, it is about the results of that check. The line says so if another result that counts there doesn't say what it takes for granted |
| `isolation of the runs, by their executors' own word: …` | How much of your machine the runs could reach, and for how many checks. A check stands here with the strongest word among its results. With `best-effort`, each run behind that result started in a folder of its own with only its inputs in it, and got few variables of your environment. It could still open a file by its full path, or use the network. `none` promises nothing. If you put `isolation = "best-effort"` under `[minimum]` in `policy.toml`, a pass with less doesn't count, each run checks it again, and a line under its check says so |
| `policy the same as on …` | Where the policy was read that yours was compared with: `refs/heads/` is your own copy, `refs/remotes/origin/` is `origin`'s as last fetched. If it says `compared with nothing`, a doubt says so too, and the project doesn't pass. The same goes for `not the same`, unless somebody approved the change in `owner.ledger`. The line then says so, and [you should look at the change yourself](#what-this-does-not-show) |

If several of an intent's words fit, it gets the one that stands first in this table. Other words come up in other projects. [MODEL.md](../MODEL.md) has them all.

`status` and `run` exit with 0 for `passed`, 1 for `failed` and 2 for everything else, so a script can go on only when it's `passed`.

## Your own project

Do step 1 under another name, put your own files in place of `src/` and `tests/`, write your goals into `intents/` as step 7 does, `--write` included, and go on from step 2. If your project exists already, copy `dodona.toml` and `policy.toml` into it, add the lines of `.gitattributes` and `.gitignore` to yours or copy the two files if you have none, copy the two providers into its `providers/`, and write its goals the same way. `test_provider.py` can stay out: it only tests dodona's provider. In `dodona.toml`, change the name and what each binding matches.

- **The policy's line.** Your `policy.toml` is compared with the one committed on `main`. If the repository has an `origin`, that is `origin`'s `main` as you last fetched it. So commit the policy there before you ask, and push it if there is an `origin`; until then the project can't be `passed`. To try dodona without pushing anything, work in a clone of your project and take its `origin` away there, with `git remote remove origin`. A clone that holds only one branch, as many build services make it, has to fetch `main` too, and the report gives the command. If your line has another name, say it in two places: `reference = "master"` at the top of `policy.toml`, and `--line master` at the end of the command that writes the site file. The policy alone can't choose what it is compared with. If the two are `not the same` and git sees no change, an editor has written Windows line ends: delete `policy.toml` and get it back with `git checkout policy.toml`.
- **Tests.** Each test file is one check, and its verdict is what `node --test` says about the file. A test file ends in `.js`, `.mjs` or `.cjs`, and it's named like `add.test.js` or loads `node:test`. If just one line in it starts a test, as `test('a name', …)`, the check is called `FILE::a name`, and otherwise `FILE`. So a criterion can name a file with several tests, but not one test in it. A skipped test counts for nothing. A check gets no answer if no test ran in its file, which the report calls `no-test-ran`, or if the test it is called after didn't run, which it calls `not-this-test`. A test file that ends in `.ts` or `.jsx` is refused by name. **The report says nothing about a test file that no binding matches**, such as `tests/x.test.mjs` where `match` holds `tests/*.js`. So look for each of your test files in the report. If a criterion `asks for` a name that no check has, compare its `checks` with the names in the report.
- **Planted mistakes.** `X.test.defects.json` stands beside `X.test.js`, and `match` must name it too. Without one, a test passes and shows nothing. The report says so under each such test that a criterion rests on, because this `policy.toml` asks for planted mistakes. If you take `[minimum]` out of it, no test needs one, the report is silent about it, and an emptied test still brings the project to `passed`.
- **What a test loads.** Each test runs in a folder that holds only the files its binding matches and a link to `node_modules`, for two minutes at most. They run one after another, and dodona waits up to a day for all of them. So `match` must name everything the test loads, `package.json` included, and also what git ignores, such as files that a build step has written. If a test fails here and passes with `node --test`, it has most likely asked for a file that `match` doesn't name, and what it printed says for which. `src/*.js` leaves out the files in deeper folders, and `src/**/*.js` takes them too.
- **File names.** A file whose name breaks one of [the rules for paths](../protocol/path-check.md) stops every test of its binding. A part of a path that is longer than 100 bytes does, and so does a `?` or a `:`. The report names the file or the folder: rename it, or leave it out of `match`. Two files whose names differ only in capital letters are refused at once, because on a Mac or on Windows a test could read one for the other.
- **Installed packages.** The tests find what npm, pnpm or Yarn put into the project's own `node_modules`. So install first, and then write the site file. If you do it the other way round, `status` tells you to write it again. What's installed belongs to every result: once a file in there is added, removed or changed, all tests have to run again. That goes for a test that writes there, too, and then no test of that run has a result. So let your tools keep their caches elsewhere. The command leaves the folder out, and says why, if a link in it leads out of it, as those of npm's workspaces do, or if a name in it breaks one of [the few rules for names in a tool](../protocol/tool-tree-digest.md#the-names-in-a-tree). A test that ends as `package-not-found` asked for a package that isn't there or was left out. What the run printed holds Node's own words, with the package's name. Tests that load no package run all the same. No binding may match a file in `node_modules`.
- **Parts.** When a file changes, all tests of its binding have to run again. To keep two parts apart, give each a binding. A file that both need, such as a helper or `package.json`, stands in both, and when it changes, both parts run again. A test file stands in one of them only. In both, its check would be there twice, and dodona would refuse the project.
- **A model of your design.** If you have one in TLA+, a check can go its ways with your code and compare the two: [Check code against its model](replaying-a-model.md).
- **Another tool,** such as a linter or another way to run tests. It gets a binding of its own, which may name the same files as the one with the tests. And it needs a provider of its own: [writing a provider](writing-a-provider.md), and how to [use it on a project](writing-a-provider.md#using-it-on-a-project).

## What this does not show

- **Who agreed.** The names of the sessions are the word of whoever wrote them. Nobody checks that they are two, so one agent could write both and bring a project to `passed` alone.
- **That the results are real.** `out/dodona.ledger` keeps them, and whoever can write there can add one by hand, with `ask ledger-append`. Whoever can change `providers/` can have a failure reported as a pass. So run the checks in a fresh clone that the builder can't write to, and look at every change in `providers/`.
- **That nobody lowered the bar.** The policy is compared with the one on `main`: `origin`'s if there is an `origin`, and otherwise your own copy's, as here. Whoever can change that line can change the policy. So can whoever changes `policy.toml` and writes an approval into `owner.ledger`. `main`'s policy says how far apart from the work that approval has to be ([decision 0074](../decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)), and if it says nothing, as here, it has to come from somebody else. It holds for that one change: a later approval of another change, or a refusal of this one, ends it ([decision 0084](../decisions/0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md)). But only the approval itself says who gave it. So look at the change yourself when the report says that an approval let it count.
- **That a test asks for enough.** An agreement holds for the goal and for the names of its checks, not for what is in a test. If somebody takes a case out, or empties one of several tests in a file, only a planted mistake that nothing else notices shows it. Whoever may change a test can also change its planted mistakes.
- **That two kernels agree.** One kernel gave these answers. dodona's own are given by two. To ask the first one, [build it](../kernel/README.md#build-and-judge) and let `kernel` in the site file be a list with its path.
- **Anything after delivery.** A criterion can also be judged once the work is in use. How that is written is in [the intents' own page](../intents/README.md).

If something here isn't as the page says, [an issue](https://github.com/sloik/dodona/issues) with what you ran and what you saw helps most.

If you've run dodona on a project of your own, you can do something that dodona's own agents can't. Two of its criteria are still open because only someone outside can meet them, and [a short brief](../records/outside-trial-brief.md) says what to report.
