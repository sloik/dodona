# The digest of a tool tree

A pin covers the whole tree of a tool ([decision 0008](../decisions/0008-reproducibility-levels.md)). Two implementations that accept the same listing compute the same digest. Which listings the reference accepts can depend on its [Unicode tables](#the-names-in-a-tree).

## The listing

A tree is described by a **listing**: one item for each file and each symbolic link in it, at any depth. Directories are not listed; an empty directory is not part of a tree.

| Field | Meaning |
|---|---|
| `path` | The path inside the tree, relative, with `/`. [What it may hold](#the-names-in-a-tree) is said below |
| `kind` | `file`, `program` (a file the owner may execute) or `link` (a symbolic link) |
| `identity` | For `file` and `program`: `sha256:` and the hash of the bytes. Absent for a link |
| `target` | For `link`: the link's text exactly as stored. Absent otherwise |

The items are sorted by `path`, as the [canonical encoding](canonical-encoding.md) sorts keys.

## The names in a tree

A name in a tree passes the [path check](path-check.md), with three exceptions ([decision 0090](../decisions/0090-a-name-inside-a-tool-may-be-long-hold-a-colon-and-differ-from-another-only-in-case.md)):

- It may be of any length: rules 3 and 6 don't hold.
- It may hold a `:`. The rest of rule 7 holds.
- Two paths that differ only in case are two paths.

The path check is there for names that people and agents write and that every platform has to store. The names in a tool are written by its installer, for one platform. What a run or an answer names inside a tool passes the whole path check all the same. So a file whose name is too long or holds a `:` counts in the digest, and no run can name it. A message can't carry a listing that holds such a name.

The [project path check](path-check.md#unicode-version) specifies Unicode 15.1. For a tool tree the reference uses the Unicode tables of the Python that runs it (`unicodedata.unidata_version`). They govern case conversion for device names, normalization, which characters are assigned (rules 10 to 12) and which link names match when case or normalization is ignored.

An older Python may refuse a name that contains a newly assigned character. A newer Python may find a link the older one missed and refuse a tree because that link leads out. Either refusal leaves the tree without a digest. If both accept the listing, they encode the original names and targets unchanged.

## The digest

The digest of the tree is `sha256:` and the hash of the canonical encoding of `{"tree": 1, "items": [...]}` with the items in that order.

## What makes a tree unusable

A tree is refused, and has no digest, if:

- a path breaks a rule that holds here, or stands in the listing twice;
- a link's target is not UTF-8;
- a link's target starts with `/` or a drive letter (`C:/lib`, `C:lib` or `c:`), or contains a `\`, which Windows reads as a `/`. A drive prefix is an ASCII letter of either case followed by one colon. Two or more colons, as in `B::Deparse.3pm` or `B:::`, keep it a name.
- a link's target leads outside the tree from where the link is. That is read in both ways: from the text of the target alone, and followed step by step, where `..` after another link goes up from where that link leads. The starting link counts as the first. The target of the 64th link is still read. If a 65th link would be needed, the way counts as leading nowhere, as does a ring. It is followed four times, because a disk decides under which names it finds a link. Upper and lower case may matter to it or not, and so may a letter and its accent being written apart. The tree is refused if the link leads out on any of these four kinds of disk. A disk that takes two links for one can't hold both, so on such a disk neither is there;
- it contains anything that is not a regular file or a symbolic link (a device, a socket, a named pipe);
- it is empty.

A listing holds every file and link in the tree, so one that cannot be made whole is no listing. When a tree is read from disk and a directory in it cannot be listed, or a file or link in it cannot be examined or read, the tree is refused (`tools/tooltree.py` gives the reason `unreadable`) rather than digested without the part it could not read.

## What is left out, on purpose

Owner, group, timestamps and permission bits other than "the owner may execute" take no part, and neither do a file's extended attributes or its resource fork on macOS. On a platform with no such bit, `kind` comes from the listing the tree was pinned with, not from the file system.

## Vectors

`conformance/vectors/tool-tree.json` holds listings with their digests, and listings that must be refused, with the reason and the path that it is about. `tools/tooltree.py` is the reference; the repository checks confirm it agrees with the vectors. No kernel computes this yet, and the site's pins still name single files ([decision 0026](../decisions/0026-the-first-host-and-status-are-stage-0-helpers.md)).
