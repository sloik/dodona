# Static checks

Linters that read the code without running it, one for each language and format the repository holds. They run on pull requests that are neither [document-only nor drafts](../.github/site/README.md#pull-request-check-selection) and on every push to `main` in [lint.yml](../.github/workflows/lint.yml). Each push to `main` has a run of its own that the next push does not cancel; a pull request's run is replaced by its next one. [Decision 0037](../decisions/0037-static-analysis-runs-in-ci-for-each-language.md) says why, and which rules are left for later. Checks that are this project's own, such as files that parse, links that resolve and workflows that are safe, are in [gap-checks.md](gap-checks.md).

| Job | Tool and version | Rules | What it reads |
|---|---|---|---|
| `lint (Python and workflows)` | ruff 0.17.6 | [ruff.toml](../ruff.toml) | every Python file |
| `lint (Python and workflows)` | ruff 0.17.6 | `A005` alone: no file has the name of one of Python's own modules ([decision 0089](../decisions/0089-a-pull-requests-planted-defect-run-may-be-cited-when-git-shows-its-files.md)). No setting, `noqa` comment or ignored path of the repository counts here | the name of every Python file |
| `lint (Python and workflows)` | git and awk, as the runner has them | no link, no submodule and no compiled file is tracked. Each could run in the place of one of Python's modules, and ruff reads none of them (decision 0089) | the mode and the name of every tracked path |
| `lint (Python and workflows)` | actionlint 1.7.12, built with Go 1.27.5 and run with the runner image's shellcheck | [.github/actionlint.yaml](../.github/actionlint.yaml) | `.github/workflows/` |
| `lint (Python and workflows)` | zizmor 1.32.0 | [.github/zizmor.yml](../.github/zizmor.yml) | `.github/workflows/` |
| `lint (JavaScript)` | ESLint 10.17.0 | [eslint.config.mjs](../eslint.config.mjs) | `kernel2/`, and each of its files with one planted defect in it |
| `lint (gap checks can fail)` | [tools/check_gap_controls.py](../tools/check_gap_controls.py) | [tools/gap-controls.json](../tools/gap-controls.json) | every gap check of `tools/check_repo.py`, each in a copy with one change that it has to refuse ([gap checks](gap-checks.md)) |
| `lint (Rust, macos)`, `(linux)`, `(windows)` | Clippy from Rust 1.100.0 | default lints with warnings treated as errors | `kernel/` |
| `lint` | none | every job above succeeded | the results of the jobs above |

On the full route, the last job, `lint`, needs the classifier and every job above and passes only if each one succeeded; a job that failed, was skipped or was cancelled fails it. **`lint` is the single name `main`'s ruleset requires for this workflow**, so a job or a matrix entry can be renamed, added or removed without leaving a required check waiting for ever. A new lint job must be added to the `needs` of `lint`, with its own result variable and success test in the aggregate Bash step. The lint workflow rejects `continue-on-error` on jobs and steps so a failure reaches the aggregate and the ruleset.

The repository checker reads jobs in both workflow extensions with the existing hash-pinned YAML wheel. It verifies the pin and unpacks the wheel outside the checkout before importing the reader. It reserves the `lint` check name for the aggregate job and refuses ambiguous computed names that could resolve to `lint`. The parsed job map also accounts for quoted, anchored, commented and flow-style dependency jobs. [GitHub guidance on required check names](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).

ruff and zizmor are installed from [.github/lint-tools.txt](../.github/lint-tools.txt), which pins each version with the hash of every file published for it. actionlint is built at its tag with Go, whose checksum database verifies what it fetches. The JavaScript lint installs ESLint with `npm ci` from the [tooling manifest](../.github/eslint/package.json) and its [dependency lock](../.github/eslint/package-lock.json). The lock records the exact versions and package integrity hashes. The lint job runs the installed executable from the tooling directory. zizmor is given the job's read-only token, so that it can ask GitHub whether each pinned commit belongs to the action it names.

[.editorconfig](../.editorconfig) tells editors what the repository checks already require: UTF-8 and line feeds. It leaves the kit's data and the saved run outputs alone, because their bytes are hashed as they are.

## Running them before a push

From the root of the repository, with the same versions:

```
python -m pip install --no-deps --require-hashes -r .github/lint-tools.txt
ruff check .
ruff check --isolated --ignore-noqa --no-respect-gitignore --target-version py312 --select A005 --config "lint.flake8-builtins.strict-checking = true" .
git ls-files --stage | awk '$1 !~ /^100/ || /\.(pyc|pyd|pyw|so)"?$/ { print "not a plain file, or one that no check reads: " $0; found = 1 } END { exit found || !NR }'
zizmor .github/workflows
actionlint
npm ci --prefix .github/eslint --ignore-scripts --no-audit --no-fund
node .github/eslint/node_modules/eslint/bin/eslint.js kernel2
rustup toolchain install 1.100.0 --profile minimal --component clippy --no-self-update
cargo +1.100.0 clippy --locked --all-targets --manifest-path kernel/Cargo.toml -- -D warnings
```

A rule is turned off only for the exact place it excuses, with its reason beside it: a `# noqa` comment on the line for ruff, a line and column in `.github/zizmor.yml` for zizmor. The retained `fnmatch` import in `tools/metrics.py` carries the F401 waiver on its own line. ESLint checks no-redeclare throughout the second kernel. A zizmor exception named by position stops matching once lines above it move, and the job then fails until the position is updated. Every rule left off is listed under "Left for later" in decision 0037 until it is turned on.

The ESLint configuration reads `.js`, `.mjs` and `.cjs` files under `kernel2/`. It also reads `kernel2/defects.json`, makes each planted copy of the second kernel in memory, and refuses one that doesn't parse, uses a name that doesn't exist or assigns to a constant (`no-undef`, `no-const-assign`). For both lists the processor requires nonempty text with exactly one starting position. For instance, `aa` in `aaa` would give a choice of two edits, so lint stops and names the defect. A planted defect has to give a wrong answer that a judge notices. Such a copy only stops, and the planted-defect runner would say so hours later. Three copies that are broken on purpose are looked at first, and if one isn't found, the lint fails.

The Linux repository job also validates both kernels' native status replies and newly appended evidence. The semantic conformance checks run on Linux, macOS and Windows. [Project status schema](../protocol/project-status.schema.json) · [Project evidence schema](../protocol/project-evidence.schema.json).

`tools/check_repo.py` checks this workflow too: `gap_lint_aggregate_needs_every_job` requires `lint` to need every other job, evaluate its result even after failure or cancellation, omit it only on successful document selection and test every needed job’s result in its Bash step, and `gap_workflows_are_safe` requires each checkout step to set a literal false `persist-credentials` input in its `with` mapping. It reads both workflow extensions and nested `action.yml` or `action.yaml` composite manifests in the local actions subdirectory of [`.github`](../.github). External action references require commit pins, and local references must identify a parsed file in that inventory. The check refuses the `workflow_run` trigger.

The repository checker keeps a list of the names required by the `main` ruleset. It follows candidate jobs, their `needs` chains, repository-local reusable workflows and reachable composite actions. In those paths, jobs and steps must omit `continue-on-error`. An unmatched required name, unresolved dependency or unauditable reusable call fails the check. The checker runs offline, so [a scheduled run on `main`](../.github/site/required_checks.py) asks GitHub which checks it requires and fails if the two differ. [GitHub workflow failure handling](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax). [Gap checks](gap-checks.md) · [GitHub action metadata](https://docs.github.com/en/actions/reference/workflows-and-actions/metadata-syntax).

The planted-defect jobs assign the strategy’s shard index and total to step environment variables. The runner receives each value as one quoted argument. The four former line-based exclusions for the shard commands have been removed, so moving a workflow step leaves its scan coverage intact. The Node qualification installs its pinned runtime after the regular repository checks.

The actionlint configuration declares the two Ubuntu 26.04 hosted image
labels until the pinned linter recognizes them. The ARM image runs the model
status and self-status checks within the evidence platform of the model ledger.
