---
id: "0087"
title: Two stars in a pattern stand for any number of folders
status: accepted
date: 2026-12-26
governs:
  - conformance/README.md
  - conformance/project/cases.json
  - docs/configuration.md
  - kernel/src/project_status.rs
  - kernel2/project-status.js
  - tools/host.py
supersedes: []
amends: []
---

# 0087. Two stars in a pattern stand for any number of folders

## Context

A binding's `match` says which files are its own. A pattern and a path need the same number of segments, and `*` stays within one. So a project with files at three depths needs three patterns, and a new folder one level deeper needs a fourth.

[docs/configuration.md](../docs/configuration.md) says that there is no `**`. But a kernel doesn't refuse one: it reads it as `*`. `src/**/*.js` then takes the files exactly one folder below `src`, and leaves out those in `src` itself and all that are deeper. Nobody is told ([issue 516](https://github.com/sloik/dodona/issues/516)).

That is the wrong way to fail. A file that is left out isn't part of any key, so a check goes on counting after that file has changed. And whoever writes the file will try `**` first, because the shell, git, most build tools and most editors know it.

## Decision

**1. A segment that is exactly `**` stands for any number of whole segments, also for none.** `src/**/*.js` takes the `.js` files in `src` itself and in every folder below it. `src/**` takes every file below `src`. `**/*.test.js` takes such files anywhere, also at the top.

**2. Two stars beside anything else in a segment are refused** as `bad-project`: `src/**.js`, `a**/b`. Tools read these in different ways, and in dodona they would mean no more than `*`.

**3. Everything else stays.** `*` and `[a-b]` don't cross a `/`. No pattern takes a link, or anything below a folder named `.git`. A file that two bindings take for the same capability is `overlapping-bindings`, also when `**` brought it in. ([Amended by 0101](0101-two-bindings-may-check-the-same-file.md), once that record is accepted and built: any number of bindings may take a file for `obligation.enumerate`.)

## What this does not settle

- **Leaving files out.** `**/*.js` also takes what an installer put into the project's folder, such as other people's packages. A pattern that starts with a folder of its own, such as `src/**/*.js`, avoids that. Whether a binding can name what it doesn't want is a question for another record.
- **A file that no pattern takes.** Nobody is told about it, with `**` or without.

## Alternatives considered

- **Refuse `**` for good.** Honest, and easy to build. But then each depth needs its own pattern, and a folder that somebody adds one level deeper is left out without a word. That is the same silence again.
- **`*` crosses a `/`.** Then `src/*.js` would take more files than it does today, and projects that exist would change.
- **`src/**` doesn't take a file that is itself called `src`.** Rule 1 says that it does, since `**` can stand for nothing. An exception for this would be one more rule for a case that hardly comes up.

## Consequences

The cases come first and are seen to fail.

1. **Fifteen project cases.** `**` stands first, in the middle, last and twice in one pattern, and takes files at depth zero to three. The check in each case names the files that have to be taken, and a second binding claims those that must not be, so a kernel that takes too few or too many is refused. A link and a `.git` folder below `**` stay out. Two bindings overlap through `**`. Two or three stars beside other characters are refused in each place of a segment. Thirteen `**` against 45 folders are answered in the usual time.
2. **Both kernels and `tools/host.py`.** Planted defects in each kernel: `**` stands for exactly one segment, for at least one, or for one at most; last in a pattern it needs at least one; it may stand beside other characters; three stars may be a segment. The kernels' own tests and the repository check compare the matcher with a plain recursive definition on all short patterns and paths.
3. **[docs/configuration.md](../docs/configuration.md) and [docs/first-run.md](../docs/first-run.md)** explain it.
4. **Claim C37** needs a recorded run, because its files change.

No project in this repository uses `**`, so no key changes here.

## What would show this wrong

- A file that another tool's `**` takes at some depth and that dodona leaves out without saying so.
- A pattern without `**` that takes other files than before.
- A project file that a kernel accepts although two stars stand beside something else in a segment.

## Acceptance

Accepted as written at `330ae3e905d0fc92f364357ef75bdd2dd8057d82` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/ordinary-projects` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "**1. A segment that is exactly `**` stands for any number of whole segments, but never for none.**" The key was sealed on #165 before the reviewer started (comment 8113868766, SHA-256 `d4bcce69326c4c0ad46326786135d02c1248c9e1009f53cd7a147e120d4a0bd5`) and revealed with the full review after it.
