---
id: "0090"
title: A name inside a tool may be long, hold a colon, and differ from another only in case
status: accepted
date: 2026-12-27
governs:
  - conformance/vectors/tool-tree.json
  - protocol/path-check.md
  - protocol/tool-tree-digest.md
  - tools/pathcheck.py
  - tools/tooltree.py
  - tools/use.py
supersedes: []
amends:
  - "0009"
---

# 0090. A name inside a tool may be long, hold a colon, and differ from another only in case

## Context

dodona measures a tool by a digest over its whole folder ([protocol/tool-tree-digest.md](../protocol/tool-tree-digest.md)). It refuses the folder if one name in it breaks the [path check](../protocol/path-check.md), which was made for a project's own files. So some ordinary tools have no digest, and a check that needs one of them has no answer ([issue 524](https://github.com/sloik/dodona/issues/524)).

I counted which rules real tools break, in 193 folders and archives with about 515,000 files and links (`self`, 26 December 2026):

| Rule | Who breaks it |
|---|---|
| 3: a path has at most 200 bytes | `node_modules` as pnpm fills it in two projects ([zustand](https://github.com/pmndrs/zustand), [ufo](https://github.com/unjs/ufo)), Apple's Command Line Tools and Xcode's developer folder, one of 151 packages from Homebrew |
| 6: a part of it has at most 100 bytes | the same two `node_modules`, and the same package from Homebrew |
| 7: no `:` | the manual pages in both of Apple's folders, 16,712 names, and those of a Linux system |
| No two names differ only in case | Python 3.12.16 that stands alone, in both its Linux builds, with 25 pairs of terminal descriptions such as `2621A` and `2621a` |
| Every other rule | none of them |

Since [decision 0088](0088-installed-packages-are-a-tool-that-stands-in-the-projects-own-folder.md) a project's installed packages are such a tool. So this is about more than rare tools: in a larger project that installs with pnpm on Linux or macOS, no test that loads a package has an answer.

The path check has two reasons. Every platform has to be able to store a project's files, and people and agents write their names. Neither holds inside a tool. Its installer writes the names, for one platform, and a lock pins one digest for each platform.

## Decision

**1. A name inside a tool gets three exceptions.** The path check drops both length limits, permits `:` under rule 7 and keeps paths that differ only in case. The other rules still apply. The same path twice is still refused.

**2. Only the digest follows this.** What a run or an answer names has to pass the whole path check, as before: a program, a `${tool:NAME}/PATH`, an output, an attachment. So a file whose name is too long or holds a colon counts in the digest, and no run can name it. A message can't carry a listing that holds such a name either, and no host sends a listing today. Two files whose names differ only in case can both be named.

**3. A link that leads out of the tree stays refused, and now also if it does so through another link.** What is behind it isn't measured. Until now only the link's own text was read. But `..` after a link goes up from where that link leads. So a chain of links could leave the folder although each text on its own stays inside. Both readings count now, because not every platform follows a link in the same way.

Under which names a link is found depends on the disk. On most disks of Linux only the same name finds it. Those of Macs also find it when a letter and its accent are written apart, and those of Macs and of Windows machines usually ignore case. So the way is followed four times, with case counting or not and an accent apart counting or not, and a link that leads out on any of the four is refused. Without that, a test could read a file beside the tool and still count as passed after the file had changed. Two smaller corrections belong here: a letter and two colons in front, as in `B::Deparse.3pm`, are a name and no Windows drive, and a link whose text isn't UTF-8 is refused by name instead of ending the program.

**4. Accepted listings keep their digests.** With the same Unicode tables, a listing that had a digest keeps it unless it holds a chain as in rule 3. I compared both rules on 173 of the folders above, with one stand-in for the bytes of every file. 160 have the same digest as before, 3 have their first one, and 10 have none either way, because a link leads out. The four kinds of disk came last. In 29 trees with 17,000 links they refuse no link that was taken without them. Among these are Apple's platform folder for macOS, ten folders on a Linux disk, and three stand-alone Pythons for Linux that each hold 25 pairs of names which differ only in case.

## What this does not settle

- **A tool with a link that leads out of it.** It has no digest, as before. Xcode's developer folder has five such links, `usr/bin/altool` for one, and stays refused. npm links the packages of a workspace from `node_modules` to folders beside it, so that `node_modules` is refused too.
- **A name that breaks one of the other rules.** Such a tool gets no digest, and `tools/use.py` says which name it is. None of the 193 has one. If one turns up, that is a reason to look at that rule.
- **Links on Windows.** Their text often holds a backslash, and such a link is refused even if it stays inside the tool. Nobody has tried a tool with links there.
- **Agreement across Unicode versions.** The kernels carry the [project path check's Unicode 15.1 tables](../protocol/path-check.md#unicode-version). The tool-tree reference uses the tables of the Python running it for case, normalization, assigned characters and link lookup. Two versions that accept a listing give it the same digest. Either one may refuse a listing that the other accepts.
- **The archives of a release.** `tools/resolve_staged_lock.py`, which writes dodona's own draft lock, still holds the names in an archive to the whole path check.

## Alternatives considered

- **Drop the path check for tools altogether.** That accepts more than any of these tools needs, and it can't be taken back without breaking somebody's project.
- **Other limits on length.** Each file system has its own, so a tool that is installed is within them. A number here would only be one more thing to get wrong.
- **Leave such files out of the digest.** Then two different folders could have the same one.
- **Ask for shorter names.** pnpm has a setting for it, and that is what we have advised until now. Apple's tools have none, and everybody would first have to find out.

## Consequences

The tests come first and are seen to fail.

1. **The vectors** give digests or exact refusals. The second kernel's encoder supplied the new digests. The repository check removes each retained path refusal in turn, restores the old length, colon and case restrictions and changes how links are followed, including the limit of 64. It checks an empty tree, duplicate path and unsupported file kind directly. It supplies invalid UTF-8 in a path and in a link target in memory. Some listings are deliberate inputs to `digest()` that `listing()` cannot produce from a directory, including an empty path, an empty or dot segment and the same path twice.
2. **One vector changes sides:** "two names that differ only in case" was refused and is accepted. So the metrics check shows it once as taken away.
3. **`tools/use.py`** no longer leaves such packages out, and its words for the other rules stay.
4. **No kernel changes.** None of them computes this digest.

What was tried by hand with the finished code (`self`): both pnpm projects from the table, installed without any setting on Linux. In each, a test that loads an installed package passed and its planted mistake was noticed. One more line in that package left both without a result, until the line was taken away again. The larger names were in use: in one project the package itself stood in a folder whose name has 120 bytes. The packages of the other project had the same digest on Linux and on macOS.

I also compared the reference with Unicode 15.0, 16.0 and 17.0 (`self`). All three agreed on the listings in the vector file. Two further examples differed. Unicode 15.0 refused a name containing U+1FAE9 as unassigned. The newer tables accepted it. For the reverse case I used two links, written here as JSON strings. `"a/\u0264"` points to `".."` and `"go"` points to `"a/\ua7cb/.."`. Only the newer tables fold U+A7CB to U+0264. On a disk that ignores case, following `go` then leads out of the tree. Only the older reference gave that listing a digest.

## What would show this wrong

- Two different folders with the same digest.
- A tool that had a digest before and has another now.
- A tool with a digest although a link in it leads to a file outside.
- A run that names a file whose name breaks the path check.

## Acceptance

Accepted as written at `69148925cba30eaed5de3bcbdba9b0f928fa5e20` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/531-named` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "The path check drops both length limits, permits `:` under rule 7 and refuses paths that differ only in case." The key was sealed on #165 before the reviewer started (comment 8127095623, SHA-256 `fc7c3987b03f0f0068f377cf25fefc71fae9fd9e7d6a3ab6961bd088c839aae2`) and revealed with the full review after it.
