---
id: "0088"
title: Installed packages are a tool that stands in the project's own folder
status: accepted
date: 2026-12-26
governs:
  - conformance/README.md
  - conformance/provider/pinned_executor.py
  - conformance/provider/provider_answers.py
  - docs/first-run.md
  - docs/writing-a-provider.md
  - protocol/provider-fixture.schema.json
  - protocol/provider-manifest.schema.json
  - providers/node-test/provider.py
  - tools/use.py
supersedes: []
amends: []
---

# 0088. Installed packages are a tool that stands in the project's own folder

## Context

A run gets a folder with the files its check declared, and nothing else. That is right, because a result has to stand for exactly the files it came from. But the tests of nearly every Node project load packages that npm installed, and Node looks for a package only in a `node_modules` folder above the file that asks for it. Such a test ends in `error`, with `Cannot find module` ([issue 515](https://github.com/sloik/dodona/issues/515)).

Binding the installed files works only for a very small install. dodona claims no link, so pnpm's layout is left out. Every run would copy all the files, and a run that plants a mistake names each of them on its command line, which an operating system keeps short.

A tool is what fits. It is measured whole, its digest stands in every key, and the provider guide already calls a library a tool.

What was tried on 26 December 2026 with Node 24 on macOS (`self`): a project with three packages, 609 installed files, and two tests, each run in a folder that held only the project's own files.

| How the packages were offered | A test that uses `require` | A test that uses `import` |
|---|---|---|
| Not at all, as today | `Cannot find module` | `Cannot find package` |
| `NODE_PATH` names their folder | passes | `Cannot find package` |
| A link called `node_modules` in the run's folder | passes | passes |

Node's own guide says the same: [`NODE_PATH` is not part of resolving `import`](https://nodejs.org/docs/latest-v24.x/api/esm.html), and it points to links instead.

## Decision

**1. The folder of installed packages is a tool called `node-packages`.** It is measured whole, like any tool that is a folder. When a package is added, removed, updated or edited, the results of every check that got this tool count no more. A list of what should be installed, such as `package-lock.json`, isn't enough: npm says itself that [an edited package can go unnoticed there](https://github.com/npm/cli/blob/latest/docs/lib/content/configuring-npm/package-lock-json.md).

**2. A provider's manifest says that such a tool stands in the project.** Its entry in `tools` gets the field `in_project`, a path from the project's folder, here `node_modules`. `tools/use.py site` takes the tool from there and from nowhere else. It has no version of its own, so the site states `0`; its digest says what is in it.

A project may have no such folder, an empty one, or one that can't be measured whole. The site then leaves the tool out and says why, and the checks run without it, as they do today. Once the folder can be used, `status` and `run` say so until the site is written again. To find that out they measure the folder each time, as they do with every tool of the site. In the same way, a fixture names the tool only if its project has it.

The kit puts the tool into its own copy of the fixture's project. So it refuses a manifest that names a place outside a project, a fixture with a file of its own at that place, above it or in it, and a fixture with two such tools of which one stands in the other.

**3. The provider's own runner makes the link.** A run can name a tool only by a file in it. So the provider names the first file in the folder that a run may name, such as `.package-lock.json`, and the runner finds the folder from that. It links the folder into the run's as `node_modules`, starts `node --test` as before, takes the link away and passes on what was printed and the exit status. In a run that plants a mistake, both copies of the project get the link. If a test has put something of its own in the link's place, the runner leaves it there, and it goes with the run's folder. On Windows the link is a junction, which needs no special rights.

Two cases end as `unsupported` without a run: the binding matches `node_modules` itself or files in it, in upper or lower case, where the link would have to stand (`installed-files-claimed`), and the folder holds no file that a run may name (`no-nameable-package`).

**4. The kit's executor measures each tool of a batch twice, however many runs use it:** before the first run that lists it and after the last run of the batch. Until now it did so around every run. If a tool has changed, every run that listed it is `cancelled`, however it had ended, and names up to five files that differ in each such tool. A run that had no result anyway still says why. This costs something:

- A tool that one run changed can be started by the next. All of them are cancelled then, but they have run.
- `use.py run` hands over all open checks as one batch. So one test that writes into the packages takes the results of all the others with it.

A change that is put back before the last measurement goes unnoticed. Within one run that was so before.

It is about time. Measuring 14,940 files (150 MB) took 2.0 seconds on Linux. In a project with 463 checks, twice for every run would be half an hour.

**5. A missing package has a reason of its own, `package-not-found`,** also when the clean copy fails because of one. A report passes on only the reason ([decision 0082](0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md)). `run` says beside it where the output of each run is kept, and Node's words there name the package.

## What this does not settle

- **Workspaces.** Their links lead out of `node_modules` into the project, and a tool may hold no such link. The site leaves the folder out and names the first one. On Windows an installer makes junctions, and those are measured as if they were folders, so there it can work.
- **Packages installed in a part of the project,** as in `part/node_modules`. Only the folder at the root is linked.
- **Files that a package reads elsewhere.** Node follows the link, so a package sees its real place in the project's folder. If it looks further up from there, for a `package.json` or a settings file, it finds the project's own, and no key holds that. The run is `best-effort` isolated today, and it stays so.
- **A run that is ended** because it took too long or printed too much. If it was to plant a mistake, its two copies stay in the system's temporary folder, as before, now with a link in each. The executor removes its own folder, and a link in there is taken away, not followed.
- **Packages of other languages.** For Python this works today if they are installed into an interpreter that stands alone. A provider for another language can use `in_project` in the same way.

## Alternatives considered

- **`NODE_PATH`.** It helps `require` only.
- **Copy the packages into each run's folder.** Nothing could then be changed by a test. But it means 14,940 files for each of 463 checks.
- **Every package a tool of its own.** A manifest names its tools before it has seen a project, so it can't list them.
- **`--preserve-symlinks`.** Packages would then see the link instead of their real place. But a package made of native code can fail to load under it, and the tests would no longer run as the project runs them.
- **Make the link in the executor.** Then the executor would have to know about Node, and every other executor as well.
- **Refuse the site when the folder can't be measured.** A project with workspaces has checks today that need no package. They would be lost.

## Consequences

Each case was written first and seen to fail.

1. **A test with an installed package comes to its verdict through the command, a kernel and the executor.** Without the package it ends as `package-not-found`. After an edit in an installed file its result counts no more.
2. **`require` and `import`,** each in a test, in one that catches a planted mistake and in one that misses it, for the provider alone and for the kit's fixture through both kernels, on every platform.
3. **The clean-up leaves the installed files alone:** the runner's, the executor's, and the executor's after it ended a run. A test that put a folder or a file of its own in the link's place keeps its verdict.
4. **One changed tool takes back every run that listed it, however that had ended, and no other.** Each tool is measured twice, however many runs use it.
5. **The site** with the folder, without it, with an empty one, with a link that leads out, with one that can be used only later, and where the folder is itself a link.
6. **The kit's copy of the project,** with each place that rule 2 refuses.

`gap_installed_packages_reach_a_test` and `gap_pinned_executor_refusals_can_fail` plant a mistake for each of the first five and require the case beside it to fail. The sixth is in the kit's own cases, which it runs with `--self-test`.

What was tried by hand with the finished code on macOS (`self`): the same three packages, 611 to 615 files and links, installed by npm with and without a lock file, by pnpm and by Yarn 1. Each time a test and its planted mistake passed, and neither counted after one more line in an installed file.

Neither kernel changes. A project that uses the Node provider gets new keys once, because the provider's own files change.

## What would show this wrong

- A result that still counts after a file in an installed package has changed.
- An installed file that a run's clean-up removes or changes, on any platform.
- A test that passes with `node --test` in the project and fails here only because of where its packages stand.

## Acceptance

Accepted as written at `330ae3e905d0fc92f364357ef75bdd2dd8057d82` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/ordinary-projects` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "When a package is added, removed, updated or edited, the results of every check that got this tool still count." The key was sealed on #165 before the reviewer started (comment 8113868766, SHA-256 `f265a5ad5576b4cbf532993162f32d2058e7058e7971e03db2815292919ee014`) and revealed with the full review after it.

A limit this record does not name, named here at acceptance (Argo, #521 comment 8103702407): `node_modules` is left out when a folder name in it has more than 100 bytes or a path more than 200, and pnpm makes names of up to 120 characters on Linux and macOS, so in a larger pnpm project a test that loads a package still gets no answer; nothing passes wrongly. The workaround until it changes is to delete `node_modules` and reinstall with `pnpm install --config.virtual-store-dir-max-length=60`. The rule itself is to get a record of its own, 0090, in round three (#524).
