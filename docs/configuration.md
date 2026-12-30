# Configuration reference: `dodona.toml`

Status: **draft 0.2**. **Both kernels read the part of this file their `run` and `status` commands need** ([what they read](../conformance/README.md)); no kernel resolves a lock from it yet, and a stage-0 helper drafts one from staged releases ([below](#generate-a-draft-lock-from-staged-releases)). What follows records what the repository's own [dodona.toml](../dodona.toml) uses and what the architecture documents imply. Where something is undecided, this page says "not decided" and does not guess.

Configuration states **intent**: which provider handles which files, which tools are wanted, and where the policy file is. It is separate from two other things:

- the **lock**, which pins exact versions and digests and is generated ([lock.schema.json](../protocol/lock.schema.json), [decision 0008](../decisions/0008-reproducibility-levels.md));
- the **policy**, which says what must pass ([policy.schema.json](../protocol/policy.schema.json), [decision 0014](../decisions/0014-policy-is-separate-from-configuration.md)).

The file lies in the root of the project. It holds no absolute paths and no shell fragments, and no platform-specific value outside a labelled per-platform section ([architecture section 6](../ARCHITECTURE.md#6-reproducibility), [decision 0009](../decisions/0009-platform-order-and-portability-rules.md)). What a per-platform section looks like, beyond `[[platform]]` below, is not decided. What the kernel does with a key it does not know (ignore it or refuse) is not decided.

## How the file is written

It is written in a small part of TOML. If anything else stands in it, no check gets an answer: a kernel stops with `bad-project`, and `tools/use.py site` names the line. Step 2 of [the contract](../conformance/README.md#how-a-projects-status-is-judged) has the exact rules.

- **Text:** UTF-8 without a byte-order mark. No line holds a carriage return, a tab or another control character, not even a comment. So on Windows too the file needs the line ends of Linux and macOS, as `* text=auto eol=lf` in `.gitattributes` gives them.
- **Lines:** each is empty, a comment, a header, or a key with its value. The headers are `[project]`, `[policy]`, `[[binding]]`, `[[platform]]` and `[[tool]]`.
- **Values:** a text in double quotes, or a list of such texts that ends on the line it starts on. No text holds `"` or `\`, so paths are written with `/`.

| A kernel reads | It refuses, although TOML allows it |
|---|---|
| `name = "unit"` | `name="unit"`, `name = 'unit'`, `"name" = "unit"`, and spaces in front of the line |
| `config = "0.2"` | `config = 0.2`, `config = true` |
| `match = ["src/*.js", "tests/*.js"] # the code` | `match = [` with the texts on the next lines, `match = ["src/*.js",]` |
| `[[binding]]` | `[[ binding ]]`, `[[binding]] # tests`, `[binding]`, `[binding.unit]` |

## `[project]`

| Key | Type | Meaning | Default |
|---|---|---|---|
| `name` | string | The project's name | None. Required |
| `config` | string | Version of this file format, such as `"0.2"` | None. Required |
| `eol` | string | The line-ending convention for text files. The only value in use is `"lf"`. A text file that breaks it is an error and is never silently changed | Not decided |
| `bom` | string | Whether a text file may start with a byte-order mark. The only value in use is `"forbidden"` | Not decided |

Which files are text is declared by the provider that claims them (its manifest field `text_files`), not here.

## `[[platform]]`

One table per platform, in **support order** ([decision 0009](../decisions/0009-platform-order-and-portability-rules.md)). The lock covers these platforms. A platform listed here that a pinned tool has no build for makes the obligations that need it `unsupported` there, visibly.

| Key | Type | Meaning | Default |
|---|---|---|---|
| `os` | string | `macos`, `linux` or `windows` | None. Required |
| `arch` | string | `aarch64` or `x86_64` | None. Required |
| `libc` | string | `gnu` or `musl`. Meaningful on Linux | Not decided |

These are the values of the platform object in [common.schema.json](../protocol/common.schema.json), except that `emulated_on` is something a run reports and is never configured. The `platform` in the site file holds the same fields. A kernel refuses any other there (`bad-input`) and says which one it is ([decision 0103](../decisions/0103-a-field-that-nobody-knows-in-a-providers-message-is-refused.md)).

## `[[binding]]`

A binding attaches one provider, for a set of its capabilities, to the files it claims. A project has any number of them, and capabilities are bound separately, so one provider can index definitions while another builds.

| Key | Type | Meaning | Default |
|---|---|---|---|
| `name` | string | The binding's name. Obligations are named by binding and locator, and definitions are scoped by the binding that indexed them, so it must be unique | None. Required |
| `capabilities` | array of strings | Capabilities this binding uses from the provider. Each is a name from the [capability list](../protocol/common.schema.json) | None. Required |
| `provider` | string | The provider's name, as in its manifest and in the lock. The value `"@site"` means the binding is made outside the repository, by the site that runs the project. It is used for the executor and the toolchain | None. Required |
| `match` | array of strings | Which files the binding claims. Patterns are relative paths with `/`, in the style of `decisions/[0-9]*.md` | See below |
| `reproducibility` | string | `verdict`, `evidence` or `artifact`. The level the binding's obligations are held to ([decision 0008](../decisions/0008-reproducibility-levels.md)) | `verdict` |

Details:

- **`match`** is needed for capabilities that read files: `intent.index`, `decision.index`, `definition.index` and `obligation.enumerate`, `obligation.check`, `artifact.build`, `conformance.check`. It is left out for `run.submit`, `tool.resolve` and `store.blob`. A pattern matches a relative path segment by segment. In a segment, `*` is any run of characters other than `/`, and `[0-9]` is one character in that range. The segment `**` stands for any number of folders, also none: `src/**/*.js` takes the `.js` files in `src` itself and in every folder below it ([decision 0087](../decisions/0087-two-stars-in-a-pattern-stand-for-any-number-of-folders.md)). Next to other characters, as in `src/**.js`, two stars are refused. There is no `?` and no escape (decision 0034). Only regular files are claimed, never a link. The name of a claimed file has to pass the [path check](../protocol/path-check.md): no run takes a name that breaks one of its rules, so one such file stops every check that reads it. `tools/use.py` names the file and the rule, and refuses two files whose names differ only in case. A pattern that starts with `**` also takes what an installer put into the project's folder, such as `node_modules/`, so start with a folder of your own.
- **Two bindings may check the same file**, for example one with tests and one with a linter ([decision 0101](../decisions/0101-two-bindings-may-check-the-same-file.md)). When the file changes, every check that reads it has to run again. For every other capability that dodona uses today, a file belongs to one binding. A second claim is an error at resolve time ([decision 0004](../decisions/0004-definition-identity-comes-from-the-language-provider.md)).
- **A file no binding claims** gets file identity: the hash of its bytes, with dependencies as declared in configuration. How dependencies of such a file are declared in configuration is not decided.
- **A binding that lists `obligation.check`, `artifact.build` or `conformance.check`** must also list `obligation.enumerate`, and the provider must offer both.
- **`reproducibility`** above what the provider's manifest allows (`max_reproducibility`) is not checked against the manifest today: no host reads `max_reproducibility`, so a level above the declared maximum, or a manifest that declares none, resolves and runs. Making it an error at resolve time is the design, not the current behaviour. Choosing a level per obligation, rather than per binding, is not decided.
- **A binding for `run.submit`** names an executor. There is no fallback to another executor. If the one named cannot be reached, the verdict is `unavailable`. A fallback would be an explicit, recorded configuration choice, and no key for it is decided.
- **Per-binding options** passed to a provider, such as the bounds of a checker, are not decided. For now a provider takes them from what it returns in `config` for each obligation.

Dodona's own `kernel-models.index` binding uses the file-level model index provider, `dodona.tla.file-index`. Its separate `kernel-models` binding uses `dodona.tla` for listing and checking obligations. [Reference providers](../providers/README.md).

## `[[tool]]`

A tool wanted by the project, or required by another tool. A tool is a directory tree, pinned in the lock by its digest.

| Key | Type | Meaning | Default |
|---|---|---|---|
| `name` | string | The tool's name | None. Required |
| `constraint` | string | Which versions are acceptable. See the grammar below | None. Required |
| `requires` | array of strings | Names of other tools this one needs, such as a language runtime. Each must have its own `[[tool]]` | Empty |

The lock records the whole closure: the tool, what it requires, what those require. How `requires` here relates to the `requires` a toolchain provider returns from `tool.resolve`, and which wins if they differ, is not decided. A provider's manifest states a constraint for each tool it uses as well. Where both name a tool, both hold ([below](#version-constraints)).

### Version constraints

A **version** is one or more non-negative whole numbers separated by dots, such as `17`, `1.7.4` or `17.0.9`. Compare two versions number by number from the left, treating a missing number as 0. So `17` equals `17.0.0`, and `1.10` is later than `1.9`. Zeros in front of a number don't count, and a number may have any length. Versions with letters in them (such as release candidates) are not decided.

A **constraint** is one or more clauses separated by commas. A version satisfies it when it satisfies every clause (comma means *and*). A clause is an operator immediately followed by a version:

```
constraint = clause { "," clause }
clause     = operator version
operator   = "=" | ">=" | "<"
version    = number { "." number }
```

| Constraint | Accepts |
|---|---|
| `=1.7.4` | Exactly 1.7.4 |
| `>=17` | 17 and anything later |
| `>=1.2,<2` | From 1.2 up to, not including, 2 |

There is no *or*, no wildcard and no spaces. Which version the resolver picks when several satisfy the constraint is not decided. Whatever it picks is written to the lock as an exact version and does not change until the project asks to resolve again.

**No check of a project gets a tool in a version that was ruled out** ([decision 0092](../decisions/0092-a-tool-in-a-version-that-was-ruled-out-is-not-given-to-a-check.md)). In `status` and `run`, a kernel holds the version that the site states against the constraint beside the tool in the provider's manifest, and against that of every `[[tool]]` with its name. If one of them doesn't accept it, the checks of that provider go without the tool. A pass that was made with it doesn't count, and counts again once the site states a version that fits. The report's field `not_given` names the tool and each constraint that ruled it out.

- **What can't be compared is ruled out too:** a version with letters in it, and a constraint outside this grammar, such as `*`. State the version in numbers, `24.23.0` and not `v24.23.0`. No version in numbers stands for a release candidate: `24.0.0-rc.1` comes before 24.0.0, so `24.0.0` would be another version.
- **A site may state a floor,** such as `>=17`, where a tool is updated without notice. It stands for 17 and every later version, so `>=17` accepts it, and `>=17,<26` doesn't.
- **A tool that stands in the project** ([decision 0088](../decisions/0088-installed-packages-are-a-tool-that-stands-in-the-projects-own-folder.md)) has no version, and the site states `0`. Only the project's own constraint is held against that.

The version is the site's word: no kernel asks the tool. `tools/use.py site` asks it, prints what it says, and refuses a tool that would be ruled out. It takes an answer only if that is numbers and dots alone, but for letters in front, such as `v24.23.0`. For any other you state the version.

### Generate a draft lock from staged releases

`python tools/resolve_staged_lock.py RELEASES.json LOCK.json` writes a draft 0.2 lock for exact releases that have already been selected and staged. Paths are relative to the release declaration. Supply the publisher's executable, a ZIP with its complete staged tree, or a self-contained executable verified against one member of a publisher TAR. On a filesystem with an owner-execute bit, set that bit on the staged programs.

For example, stage the official Windows x64 release of Node 24.22.3 at `node-win-x64/node.exe` beside this declaration. Copy the SHA-256 from the publisher's release checksum list. [Node 24.22.3 checksums](https://nodejs.org/dist/v24.22.3/SHASUMS256.txt)

```json
{
  "entries": [
    {
      "kind": "tool",
      "name": "node",
      "version": "24.22.3",
      "requires": [],
      "platforms": [
        {
          "platform": {"os": "windows", "arch": "x86_64"},
          "tree": "node-win-x64",
          "entry": "node.exe",
          "upstream": {
            "source": "https://nodejs.org/dist/v24.22.3/win-x64/node.exe",
            "published_digest": "sha256:86fc4785327db5f5c7558dc6156c543b433c313e813a222e088086222ab4afa6"
          }
        }
      ]
    }
  ]
}
```

List direct tool dependencies by name in `requires`. Each tool must have its own entry and an exact pin for each platform that needs it. Use the full platform object, including `libc` and `emulated_on` where they apply. An emulating host must have a different architecture. The generator checks the bytes against the supplied checksum, computes the tree digest, and writes the full dependency closure. Choose an output outside the staged trees and distinct from the release declaration and any publisher archives, including other names for the same file. The generator runs offline and replaces the output atomically after all checks pass. [Draft lock schema](../protocol/lock.schema.json)

For a platform extension, use `python tools/resolve_staged_lock.py --preserve PREVIOUS.json RELEASES.json LOCK.json`. Supply the complete set of staged releases and choose an output path distinct from the generated predecessor. The new lock must retain every previous exact version, requirement closure, platform digest and upstream source. A refusal leaves both files intact.

For a ZIP release, add an `archive` object to the platform pin. Give `path` as the local ZIP path, `root` as the directory inside the ZIP that contains the entire release (or an empty string for a flat ZIP), and `programs` as the paths of the executable files relative to that root. Use the publisher's ZIP checksum in `upstream.published_digest`. The pin's `entry` must be one of `programs`.

The resolver hashes the ZIP and reads its files as data. Each staged file must match the corresponding ZIP file by path and bytes. Missing, added or changed files are refused. Only regular files are supported in this ZIP profile. Empty directories take no part in the tool-tree identity. The declared program paths are written in canonical order to the resulting pin so the listing can be measured consistently across filesystems. An archive-backed pin's upstream checksum identifies the ZIP, and the pin digest identifies its canonical file tree.

The Windows x64 ZIP of ripgrep 15.1.0 is a worked example. Use `ripgrep-15.1.0-x86_64-pc-windows-msvc` as `root`, `rg.exe` as `entry`, and `["rg.exe"]` as `programs`. The lock check matched all 13 staged files against the publisher ZIP. Its canonical tree identity was `sha256:8741c7556eb9513e3ae35b9035a05c23e9d6431990e5f161b0b32ffae570f57d`. [Publisher releases and checksum](https://github.com/BurntSushi/ripgrep/releases/tag/15.1.0).

For a self-contained TAR member, put the executable at `entry` in its own staged tree. Set `archive` to an object with `path` for the local publisher TAR and `member` for the exact regular executable path inside it. The published checksum covers the TAR. The resolver reads and hashes the named member, verifies its bytes against the entire staged one-program tree, and writes its source path as `archive_member` in the pin. It refuses a missing member, a repeated name or a link at the selected path.

The site configures the exact tool and platform for a project run. The [Node site binding](../.github/site/README.md) verifies the staged runtime before executing a copy.

## `[policy]`

Points at the policy. The policy itself, what must pass and how strongly, lives in its own file so that the agent doing the work does not set the bar ([decision 0014](../decisions/0014-policy-is-separate-from-configuration.md)).

| Key | Type | Meaning | Default |
|---|---|---|---|
| `path` | string | Relative path of the policy file | Not decided. With no policy file, project status is `nothing-required`, never a pass |
| `reference` | string | The line of the project (`"main"` in the repository's file) whose policy is the reference policy. The kernel reports any difference between the policy in force and it, and an approval of the change has to reach the reference policy's `change-policy` floor ([decision 0074](../decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)) and to name both policies ([decision 0084](../decisions/0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md)) | `main` ([decision 0014](../decisions/0014-policy-is-separate-from-configuration.md)) |
| `exception_separation` | string | The least separation level at which an exception takes effect: one of `self`, `helper`, `apart`, `tested`, `cross-make`, `credentialed` | Not decided |

One thing here is unsettled, and one is settled for the kernels:

- `exception_separation` is a policy value, and decision 0014 says policy is kept apart from configuration. The policy schema carries the same thing as `separation.floor.grant-amendment`. Which file governs when both say something is not decided.
- `reference` appears in this file and as a field of the policy schema. [Decision 0055](../decisions/0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 1 settles what a kernel reads: the policy's `reference` (`main` when left out), compared with the line the site says it read the reference policy from. This file's key is read by no status rule; whether a site's binding takes its reference line from it is the site's business.

How policy is protected from the agent it constrains is not decided. The format of the policy file, whether TOML with the keys of [policy.schema.json](../protocol/policy.schema.json) or JSON, is not decided; the file name `policy.toml` suggests the former.

### Ask for a level

A policy can say how strong the evidence behind a criterion has to be, by the criterion's gate ([decision 0097](../decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md)):

```toml
[minimum.shown]
hard = "bounded"
soft = "sampled"
```

The words are the levels of a report, the weakest first: `none`, `asserted`, `observed`, `sampled`, `bounded`, `proven`. A criterion that shows less than its gate asks for isn't counted in the score, and a hard one keeps its intent `open`. Its checks stay `passed`, and `run` doesn't repeat them. The report names each such criterion in `below_minimum`, with what keeps it there: the checks that reach less, and the rules that allow no more. Where many checks do, the line that `tools/use.py` prints names the five weakest and counts the rest. A gate that you leave out asks for nothing, and so does `none`.

Some levels can't be reached, whatever the checks are:

- **A criterion on something that varies** shows `sampled` at most.
- **A deferred criterion** shows `none` until an observation closes it, and `asserted` after that. A higher level only keeps the deferred criteria out of the score. It keeps no intent from being `fulfilled`. `tools/use.py` says so when a policy asks for one.
- **A criterion with an accepted exception**, or with a match below the policy's floor, shows `asserted` at most.
- **A criterion that no check of code stands behind** shows `none` until its owner has confirmed that it isn't about code. After that it shows what its checks reach.

### When a newer dodona judges the same project differently

A changed rule can move a project's status although nothing in the project changed. Each such change from decision 0074 on is listed here.

| What changed | What it can move | How to keep it as it was |
|---|---|---|
| A check can say whether code behaves as a specification says, with the kind `conformance`. It names the files that map one onto the other, and `run` asks for it if its provider offers `conformance.check`. And the lists `specified_by` and `targets` of every check have to be sorted, with each file once. The protocol asked for that already, and no kernel looked ([decision 0100](../decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md)) | A project gets no report if a provider gives one of these lists unsorted or names a file twice (`bad-inputs`), gives an obligation of the kind `conformance` without a `mapping`, or gives a `mapping` to one of another kind (`bad-answer`). The refusal names the obligation and, for a list, the first file out of place. No result ends | It can't be kept. Sort the lists in the provider. If that changes the provider, its checks run again |
| A policy's `minimum.shown` is applied: a criterion counts only at the level that the policy asks of its gate. No rule read that field. `minimum.strength_rank`, which no rule read either, is gone ([decision 0097](../decisions/0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md)) | A project whose policy sets `minimum.shown` was always `unknown`. It can be `passed` now, but only if each hard criterion shows the level that is asked for. If one shows less, its intent is `open`, and the report says why. A policy with `minimum.strength_rank` is refused, so its project gets no report | Take `minimum.shown` out of the policy. Without it, or with `none`, no level holds anything back. `minimum.strength_rank` can't be kept. If you need what it asked for, [ask for a level](#ask-for-a-level) |
| A check says whether it looked at code, with the kind `check`, or at a specification alone, such as a model, with the kind `specification`. A criterion with a check of a specification, and none that looked at code, shows no level. It showed the level of the model ([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)) | Once a provider says `specification` for a check, as the model checker's provider in this repository now does, that check runs again, and each goal that names it is a `draft` until it is confirmed again. A project whose only doubt was that such a criterion declares `specification-code` not applicable is `passed` now. An obligation of the kind `build` or `conformance` isn't checked any more. A project gets no report (`bad-answer`) if a provider gives a kind that the protocol doesn't know, a planted defect of another kind than its check, or a criterion whose `not_applicable` isn't a list of known links, each once | Nothing moves as long as your providers say `check` for all their checks and no goal declares anything. If a criterion is about the specification itself, write `"not_applicable": ["specification-code"]` into it and confirm the goal. It shows the level of its models again then |
| A confirmation covers what each check is, and not only its name. Where a name doesn't say whether the check is a planted defect, and of which check, the goal's baseline says it ([decision 0104](../decisions/0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md)) | A goal with a planted defect that isn't called `CHECK::defect:NAME` is a `draft` until it is confirmed again. Results stay valid, except the samples of a criterion with `varying`. From then on a goal also becomes a `draft` when one of its checks turns into a planted defect or back | It can't be kept. Confirm the goal again, once. New names wouldn't help, because a confirmation covers the names too |
| A provider's message holds only the fields that its schema names, and so does the platform in the site file. A kernel passed over any other ([decision 0103](../decisions/0103-a-field-that-nobody-knows-in-a-providers-message-is-refused.md)) | A project gets no report if a provider's manifest or index, or the site's platform, holds another field: `status` and `run` answer `bad-manifest`, `bad-answer` or `bad-input`, and say which field it is. A check whose own answer holds one is refused, so it has no answer. One way to get there is a run that hands back an entry of the request's `tools` whole, with its `version` | It can't be kept. Correct the name or take the field out. If that changes a provider, its checks run again |
| A policy's `minimum.isolation` is applied, and a result keeps how its runs were isolated. No rule read that field ([decision 0094](../decisions/0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md)) | A project whose policy sets it was always `unknown`. It can be `passed` now, but only on results whose runs had that much isolation. Results from before don't say, so they count as `none`, and each `run` checks them again until one has enough | Take the field out of the policy. Without it, or with `none`, nothing is held back |
| A provider's manifest has to list what the provider takes for granted, in `trusted_base`. No host noticed when the list was missing, or held an entry that is no text or an empty one ([decision 0093](../decisions/0093-a-report-names-what-its-results-take-for-granted.md)) | A project with such a provider gets no report: `status` and `run` answer `bad-manifest`. A result whose own list holds such an entry is refused with `bad-final`, so its check has no answer | It can't be kept. Add the list to the manifest. It may be empty. That changes the provider, so its checks run again |
| No check gets a tool in a version that its provider or a `[[tool]]` rules out, or in one that can't be compared. The version wasn't read ([decision 0092](../decisions/0092-a-tool-in-a-version-that-was-ruled-out-is-not-given-to-a-check.md)) | A pass that was made with such a tool stops counting, and a check that needs it has no answer, so a project that was `passed` is `unknown`. The report names the tool in `not_given`. A project file in which a `[[tool]]` lacks a name or a constraint is refused, and so is a provider whose constraint is no text | It can't be kept. State the version in numbers in the site file, use another version or change the constraint. The old pass counts again then, without a new run |
| A planted defect belongs to a check that its own provider gives in the same answer, and its key says to which. The name was looked up in the whole project, and wasn't in the key ([decision 0102](../decisions/0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md)) | The result of each planted defect stops counting once. A project was `passed` and is `unknown` until they have run, if its policy asks for planted defects or one of its goals rests on one. A project is refused if a provider names a check that it neither gives nor rejects, if its planted defects name each other in a circle, if it gives only one of `violated` and `defect_of`, or if `expect` holds a third word | It can't be kept. Run the checks again, which runs only the planted defects, or correct the provider |
| The key of a result holds one digest for each list of a check's files. It held the files themselves ([decision 0086](../decisions/0086-an-answer-may-leave-its-file-lists-out-and-a-key-holds-one-digest-for-each-list.md)) | Every result on record stops counting once, so a project that was `passed` is `unknown` | It can't be kept. Run the checks again |
| An approval of a changed policy names the change, which is the new policy and the one it replaces, and a later act of kind `change-policy` can end it. It named only the new policy, and nothing ended it ([decision 0084](../decisions/0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md)) | A project whose policy differs from its reference was `passed` and is `unknown` when its approval names only the policy, or when a later act agrees to another change or refuses this one | It can't be kept. Approve the change again. The report gives the identity to name as `change_identity` |
| A pattern that matches no check is a doubt if its criterion has a check from another one. The report didn't mention it ([decision 0082](../decisions/0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md)) | A project with such a criterion was `passed` and is `unknown` | It can't be kept. Add the check, or correct the pattern or take it out, which changes the intent, so its owner confirms it again |
| The two floors `grant-amendment` and `change-policy`, where the policy states none, are `helper`. They were `apart`, which no act can reach yet ([decision 0077](../decisions/0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md)) | An exception, or an approval of a changed policy, that is on record at `helper` and had no effect starts to count. The status report lists every exception with its separation and whether it counts | State both floors at `apart` in the policy, with `level = "apart"` under `[separation.floor.grant-amendment]` and `[separation.floor.change-policy]` |
| An act counts as `self` if an identity or a session in it is empty, on the worker's side or on that of the one who acts. An empty one counted as somebody else ([decision 0076](../decisions/0076-an-empty-identity-earns-no-separation.md)) | A confirmation, an exception, an approval of a changed policy or an observation that closes a deferred criterion stops counting if it reached its floor only that way. A confirmed intent is a `draft` then | Act again with both sides named. Or state the floor `self` for that kind of act, which asks for no separation at all |
| A deferred criterion that nothing checks is covered only by a schedule that an observation can meet. Any one of its fields was enough before ([decision 0075](../decisions/0075-a-schedule-covers-a-deferred-criterion-nothing-checks.md)) | An intent with a deferred criterion that links no check, and states only a condition, only a limit, an empty condition or a limit longer than policy allows, was `delivered` and is `uncovered` | It can't be kept. State both a condition and a limit that policy allows, or link a check. Either changes the intent, so its owner confirms it again |
| An approval of a changed policy has to reach the floor of the reference policy, and counts only when the status request hands that policy over as `reference_policy`. Before, the changed policy's own floor was read ([decision 0074](../decisions/0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)) | A project whose policy differs from its reference was `passed` and is `unknown` when the approval reached only the new policy's floor, or when the site doesn't send `reference_policy` | It can't be kept. Have the site send `reference_policy`, and approve the change at the reference's floor or put the new policy on the reference line |

Five more decisions touch these rules and move nothing that was on record. [Decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md) added entries and fields that no older ledger has. [Decision 0087](../decisions/0087-two-stars-in-a-pattern-stand-for-any-number-of-folders.md) gave a meaning to `**`, which was refused. [Decision 0088](../decisions/0088-installed-packages-are-a-tool-that-stands-in-the-projects-own-folder.md) lets a manifest say that a tool stands in the project, which none could say before. [Decision 0101](../decisions/0101-two-bindings-may-check-the-same-file.md) lets two bindings check the same file, for which the whole project was refused. [Decision 0107](../decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md) wrote down what these rules did already: when an edit is undone, the confirmation of the earlier wording counts again.

A new version of a provider isn't listed. Its own files are part of every key, so its checks always have to run again.

## Things in the repository's file that are only comments

The repository's `dodona.toml` says no implementation is bound. The kernel's language is a binding to be chosen when a seed is built ([decision 0011](../decisions/0011-self-hosting-through-a-verified-seed.md)). No key for it exists.

## A complete small example

This one shows the parts and does not run. A smaller one that does is in [examples/first-run](../examples/first-run/dodona.toml), and [a first run](first-run.md) goes through it.

```toml
[project]
name = "example"
config = "0.2"
eol = "lf"
bom = "forbidden"

[[platform]]
os = "linux"
arch = "x86_64"

[[binding]]
name = "widths.index"
capabilities = ["definition.index"]
provider = "example.language.text"
match = ["docs/*.txt", "rules/*.cfg"]

[[binding]]
name = "widths"
capabilities = ["obligation.enumerate", "obligation.check"]
provider = "example.verifier.widthcheck"
match = ["rules/*.cfg"]
reproducibility = "verdict"

[[tool]]
name = "widthcheck"
constraint = ">=1.2,<2"

[[binding]]
name = "executor"
capabilities = ["run.submit"]
provider = "@site"

[[binding]]
name = "toolchain"
capabilities = ["tool.resolve"]
provider = "@site"

[policy]
path = "policy.toml"
reference = "main"
```

The repository's own `self-status` binding names the files from which its
status check derives evidence. It enumerates no obligation before the input
bundle exists. Once present, the test and every named input become part of the
obligation's evidence key.

The policy input helper hashes the exact authored policy file before reporting its reduced status-policy object. Native policy comparison includes this identity, so a change to an unapplied obligation or provider list remains visible. The site binds the protected reference to the source file it read.
