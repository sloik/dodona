# Working in this repository

dodona is built by agents, for agents. These rules bind anyone, human or model, who changes this repository.

See [Work in progress](CONTRIBUTING.md#work-in-progress) for how to announce a contribution and coordinate overlapping work.

1. **Read first:** [ARCHITECTURE.md](ARCHITECTURE.md), [MODEL.md](MODEL.md), then [decisions/README.md](decisions/README.md).
2. **A change of direction is a decision record.** Propose one by adding a record with status `proposed`. Only the project owner moves a record to `accepted`.
3. **Specification before implementation.** No kernel or provider code is added without the model property or conformance scenario that judges it, and a planted defect showing the check can fail.
4. **Only a pass is a pass.** Never describe anything as verified, checked or passing unless the check ran to completion and the run is recorded. Until a ledger exists, runs are recorded in [spec/CLAIMS.md](spec/CLAIMS.md). A check that is queued, timed out, skipped or could not start is reported as exactly that.
5. **Name no tool in the kernel.** Tools, languages and formats live in providers and in configuration.
6. **Portability rules apply now** ([decision 0009](decisions/0009-platform-order-and-portability-rules.md)): no shell scripts, no launchers for tools, no absolute paths, no platform-specific assumptions in anything committed.
7. **Do not weaken a check to make it pass.** A failing check is information about the design; record it and raise it.
8. **Do not grant yourself an exception, and do not overstate who checked your work.** A check you did yourself is `self`; a checker you started and briefed is `helper` ([decision 0024](decisions/0024-separation-is-graded-not-enforced.md)). If a check cannot be made to pass, say so and ask the owner of the intent. Whoever does the work never approves a change to what the work is judged against ([decision 0020](decisions/0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md)).
9. **Nothing site-specific is committed outside `.github/`:** no machine names, private paths or credentials anywhere, and no reference to where checks run except in this repository's own site binding under `.github/` ([decision 0023](decisions/0023-stage-0-checks-run-in-ci-with-disposable-helpers.md)).
10. **Before pushing, run `python3 tools/check_repo.py` and the [documentation preflight](docs/gap-checks.md#check-before-opening-a-pull-request).** Fill in the [PR template](.github/pull_request_template.md). Use the checker from current `main` and the committed PR head, and submit the same body file you used in preflight. Fix ordinary findings before opening the PR. A finding that says the change affects how changes are judged requires a recorded owner decision. Report that finding as a failure while it is red.
11. **A gap that is found becomes a check.** When you find something that could be wrong without anyone noticing, add a check for it to `tools/check_repo.py` (or, for documents that drift from the code, `tools/check_docs.py`), see it fail, list it in [docs/gap-checks.md](docs/gap-checks.md), and only then fix the gap.
12. **Check [docs/doc-map.toml](docs/doc-map.toml) when planning changed and new paths.** Update a document named by each affected rule. Where the existing description still applies, explain why in a commit message using `Docs-unchanged: <rule id>: <reason>` for the reviewer. If a new path needs a new or extended rule, plan for owner review when scoping the change. Fill in both `## Verified` and `## Not verified` in the PR description.
