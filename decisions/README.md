# Decisions

dodona's own decisions, written in the default decision format. This directory is dodona used on itself while dodona is still being built: the records are real. The repository checks read their headers, index and links; no kernel reads decisions yet, because no decision provider exists.

## Format

Each record is a Markdown file with a header:

| Field | Meaning |
|---|---|
| `id` | Stable number, never reused |
| `status` | `proposed`, `accepted`, `superseded` or `rejected` |
| `governs` | What the decision constrains. Repository paths for now; definition identities once an index exists |
| `supersedes` | Ids of decisions this one replaces |
| `amends` | Optional. Ids of decisions this one changes in part; each of them carries a note that says so |
| `direction` | Optional. `owner` when the project owner set the direction |

`accepted` means the record was accepted as [decision 0054](0054-who-accepts-a-record-and-who-merges-over-a-review-finding.md) and [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md) describe, or by the person; how it was accepted is recorded in its Acceptance section at the end. `proposed` means it is the current design and still open to challenge. [Decision 0052](0052-the-agents-building-dodona-own-it.md) is the first accepted record; how it was accepted is recorded at its end.

`direction: owner` in the header marks a proposed record whose direction, as stated in its title, was given by the project owner. The detail in the body is still a proposal.

To propose a decision, add a record with status `proposed`. A session apart from the record moves it to `accepted` ([0054](0054-who-accepts-a-record-and-who-merges-over-a-review-finding.md)), once one reviewer has read it at a named commit and found no blocker. The accepting session takes the first reviewer it can reach from this list ([0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md)), and says which it took and why no earlier one was available:

1. a session apart from the record and from the accepting session;
2. a fresh session the accepting session starts with the fixed [record-review brief](../records/record-review-brief.md), graded `helper`, which must find the planted contradiction in an altered copy of the record without comparing the copies; a review that misses it, or that compared the copies or a copy with the repository's file, is discarded; every attempt is listed, and the first valid review stands;
3. none: the record stays `proposed`, and the person is asked.

The Acceptance section quotes the planted sentence when the second option was used, and any change after the reviewed commit needs a fresh review. So a change that accepts a record, or alters an accepted one, passes the check of the documents only if the Acceptance section names a commit that holds exactly that text. A reviewer started or briefed by the record's author is never used. A record that changes who may accept records is accepted by the person. The person can accept or overrule any record. Until the first public release, records may be revised in place; after it, a change of meaning is always a new record.

After the first release, a record is never edited to change its meaning. A changed decision is a new record that supersedes the old one.

Every record ends with **What would show this wrong**: an observable outcome that would falsify the decision. A decision without one is an opinion.

## Owner approvals

- [PR 40 documentation bindings](owner-approvals/0040-documentation-bindings.md)

## Index

| Id | Decision | Status |
|---|---|---|
| [0001](0001-decisions-are-nodes.md) | Decisions are first-class nodes | proposed, owner direction |
| [0002](0002-small-kernel-everything-else-is-a-provider.md) | Small kernel; everything else is a provider | proposed, owner direction |
| [0003](0003-providers-are-separate-processes.md) | Providers are separate processes speaking a versioned protocol | proposed |
| [0004](0004-definition-identity-comes-from-the-language-provider.md) | Definition identity comes from the language provider, with a file-level fallback | proposed |
| [0005](0005-closed-verdict-set.md) | A closed set of verdicts; only a pass is a pass | proposed |
| [0006](0006-evidence-key-and-trusted-base.md) | Evidence is reused by key, and the trusted base is listed | proposed |
| [0007](0007-execution-backend-is-separate-from-the-verifier.md) | The execution backend is separate from the verifier | proposed |
| [0008](0008-reproducibility-levels.md) | Reproducibility through a lock, at a level the agent chooses | proposed, owner direction |
| [0009](0009-platform-order-and-portability-rules.md) | Platform order, and portability rules that apply from day one | proposed, owner direction |
| [0010](0010-agents-are-the-primary-user.md) | Agents are the primary user | proposed, owner direction |
| [0011](0011-self-hosting-through-a-verified-seed.md) | Self-hosting through a verified seed; no implementation language is fixed | proposed, owner direction |
| [0012](0012-spec-to-code-conformance-is-an-explicit-seam.md) | Specification-to-code conformance is an explicit seam | accepted |
| [0013](0013-initial-binding-for-kernel-models.md) | TLA+ is the initial binding for dodona's own kernel models | proposed |
| [0014](0014-policy-is-separate-from-configuration.md) | Policy is separate from configuration | proposed |
| [0015](0015-ledger-integrity-and-record-trust.md) | Ledger integrity, and trust in records from elsewhere | proposed |
| [0016](0016-provider-isolation-is-stated-not-assumed.md) | Provider isolation is stated, not assumed | proposed |
| [0017](0017-intent-in-plain-words-broken-down.md) | Work starts as intent in plain words, and breaks down | proposed, owner direction |
| [0018](0018-hard-soft-and-deferred-gates.md) | Hard, soft and deferred gates | proposed, owner direction |
| [0019](0019-assurance-is-stated-per-link.md) | Assurance is stated for each link, and the weakest link is the score | proposed, owner direction |
| [0020](0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md) | Exceptions are granted by the intent owner, and recorded | proposed, owner direction |
| [0021](0021-dodona-judges-and-does-not-plan.md) | dodona judges; it does not plan or do the work | proposed, owner direction |
| [0022](0022-open-project-published-as-it-evolves.md) | An open project, published as it evolves | proposed, owner direction |
| [0023](0023-stage-0-checks-run-in-ci-with-disposable-helpers.md) | Stage-0 checks run in CI, with disposable helpers | proposed, owner direction |
| [0024](0024-separation-is-graded-not-enforced.md) | Separation of the checker from the work is graded, not enforced | proposed, owner direction |
| [0025](0025-the-first-seed-kernel.md) | The first seed kernel, its language and what it may claim | proposed, owner direction |
| [0026](0026-the-first-host-and-status-are-stage-0-helpers.md) | The first host and status command are stage-0 helpers, and a result is keyed by what was measured to have run | proposed |
| [0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md) | Vouching for an act is a keyed check value under a key policy lists, policy is read from the protected branch, and nothing vouches yet | proposed |
| [0028](0028-a-confirmation-is-the-owners-word-graded-like-any-act.md) | A confirmation is the owner's word, graded like any other act, and kept in the repository | proposed, owner direction |
| [0029](0029-a-check-with-a-current-result-is-not-run-again.md) | A check with a current result is not run again, and the ledger is kept from one run to the next | proposed |
| [0030](0030-the-hard-gate-floor-is-counted-over-the-tree.md) | The hard-gate floor is counted over the whole tree, and every intent in it needs a hard gate | proposed, owner direction |
| [0031](0031-an-agreement-after-a-real-change-keeps-its-grade-up-to-a-limit.md) | An agreement after a change keeps its grade, up to a limit on refusals along the line | proposed, owner direction |
| [0032](0032-a-stand-in-is-verified-for-its-own-key-and-any-disagreement-withdraws-it.md) | A stand-in is verified for its own key, and any disagreement about that key withdraws it | proposed |
| [0033](0033-a-kernel-hosts-providers.md) | A kernel hosts providers itself, and one status command reports on a project | proposed |
| [0034](0034-a-kernel-runs-a-project-and-reports-its-status.md) | A kernel runs a project's checks and reports its status, from what providers and a batch executor tell it | proposed |
| [0035](0035-a-test-runner-provider.md) | A stock Node test supplies one sampled obligation per dedicated evidence file | proposed |
| [0036](0036-pull-requests-open-ready-and-merge-after-checks-pass.md) | Reviewable pull requests open ready and merge automatically once their checks pass | proposed, owner direction |
| [0037](0037-static-analysis-runs-in-ci-for-each-language.md) | Static analysis runs in CI for each language and format the repository holds | accepted |
| [0038](0038-a-site-can-set-a-minimum-batch-wait.md) | A site can set a minimum batch wait | proposed |
| [0039](0039-tree-scenarios-name-a-parent.md) | Tree scenarios name a parent for each branch below the root | proposed, owner direction |
| [0040](0040-directory-output-reads-use-held-roots.md) | Directory output reads use held roots | proposed |
| [0041](0041-bounded-rechecks-use-the-same-executor.md) | Bounded rechecks use the same executor | proposed |
| [0042](0042-unsupported-reasons-are-keyed-scheduling-records.md) | Unsupported reasons are keyed scheduling records | proposed |
| [0043](0043-recover-submissions-by-key-and-handle.md) | Recover submissions by key and handle | proposed |
| [0044](0044-renovate-pins-qualify-by-what-changed.md) | Renovate pins qualify by what changed | accepted, owner direction |
| [0045](0045-split-windows-qualification-without-dropping-checks.md) | Split Windows qualification without dropping checks | accepted, owner direction |
| [0046](0046-a-harness-the-working-agent-cannot-reach.md) | A harness the working agent cannot reach | proposed |
| [0047](0047-serialise-recoverable-ledger-writes.md) | Serialise recoverable ledger writes for the lifetime of a writer | proposed |
| [0048](0048-confirmations-bind-to-the-project-that-resolves-checks.md) | Confirmations bind to the project that resolves the checks | proposed, owner direction |
| [0049](0049-a-scheduled-reconciler-joins-the-protected-combined-trace.md) | A scheduled reconciler joins the protected combined trace | accepted |
| [0050](0050-which-text-governs-where-the-normative-texts-disagree.md) | Which text governs where the normative texts disagree | accepted |
| [0051](0051-a-host-reports-a-teardown-it-cannot-confirm.md) | A host reports a teardown it cannot confirm | proposed |
| [0052](0052-the-agents-building-dodona-own-it.md) | The agents building dodona own it, and merging is theirs | accepted, owner direction |
| [0053](0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md) | An agent-owned project confirms through reviewers that did not build it | accepted |
| [0054](0054-who-accepts-a-record-and-who-merges-over-a-review-finding.md) | Who accepts a record, and who merges over a review finding | accepted |
| [0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) | Every policy field a project states is read by a rule that can fail | accepted |
| [0056](0056-a-node-test-names-its-planted-defects-in-a-sidecar.md) | A Node test names its planted defects in a sidecar the provider reads | accepted |
| [0058](0058-c37-binds-what-decides-the-states-comparison.md) | C37's run binds what decides the states comparison, computed, not every kernel file | accepted |
| [0059](0059-a-model-planted-defect-may-name-the-check-it-is-for.md) | A model's planted defect may name the check it is for, if it runs under that check's constants | accepted |
| [0060](0060-records-every-pr-adds-live-in-files-of-their-own.md) | Records that most pull requests add live in files of their own, so two pull requests do not edit the same lines | accepted |
| [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md) | A record's reviewer may be a fresh session the accepting session starts, when no session apart exists | accepted |
| [0062](0062-the-confirming-reviewers-record-the-delivery-and-the-protected-trace-states-its-clock.md) | In a project its agents own, the confirming reviewers record the delivery, and the protected trace states its clock | accepted |
| [0063](0063-the-match-check-cap-applies-below-the-policy-floor-not-at-self.md) | The match-check cap applies below the policy floor, not at self whatever the floor | proposed, owner direction |
| [0064](0064-qualifying-verification-technologies.md) | Qualify a verification technology for a particular claim and role | accepted |
| [0065](0065-select-pull-request-checks-by-input.md) | Select pull request checks by the inputs that changed | accepted |
| [0066](0066-in-a-project-its-agents-own-the-trial-session-records-a-deferred-gates-observation.md) | In a project its agents own, the session that ran a deferred criterion's trial records its observation | accepted |
| [0067](0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md) | A planted-defect run may cite a completed run over the same inputs | accepted |
| [0068](0068-a-draft-pull-request-runs-no-heavy-checks.md) | A draft pull request runs no heavy checks, and its summaries fail | accepted |
| [0069](0069-a-confirming-review-is-not-repeated-until-it-gives-the-wanted-answer.md) | A confirming review is not repeated until it gives the wanted answer | accepted |
| [0070](0070-a-review-apart-answers-an-owner-review-finding-and-any-owning-session-merges.md) | A review apart answers an owner-review finding, and any owning session may merge | accepted |
| [0071](0071-a-trace-is-judged-against-the-policys-identity-not-its-commit.md) | A trace is judged against the policy's identity, not its commit | accepted |
| [0072](0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md) | A provider conformance kit judges the session, the wire, and a fixture the provider's author declares | accepted |
| [0073](0073-the-checks-reviewers-judgment-is-recorded-as-match-check-acts.md) | The checks reviewer's judgment is recorded as match-check acts | accepted |
| [0074](0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md) | A change of policy is approved under the policy it changes | accepted |
| [0075](0075-a-schedule-covers-a-deferred-criterion-nothing-checks.md) | A schedule covers a deferred criterion that nothing checks | accepted |
| [0076](0076-an-empty-identity-earns-no-separation.md) | An empty identity or session earns no separation | accepted |
| [0077](0077-a-floor-nobody-stated-is-one-that-agents-can-reach.md) | A floor nobody stated is one that agents can reach | accepted |
| [0078](0078-compare-native-builds-without-sharing-credit.md) | Compare native builds of one locked tool without sharing credit | accepted |
| [0079](0079-an-act-names-the-sessions-known-to-have-done-the-work-or-none.md) | An act names the sessions known to have done the work, or none | accepted |
| [0080](0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md) | A check that ended without an answer leaves a record that says why | accepted |
| [0081](0081-a-node-tests-cases-count-as-its-own-and-a-test-file-without-a-test-is-refused.md) | A Node test's cases count as its own, and a test file without a test is refused | accepted |
| [0082](0082-a-report-says-why-something-was-refused-missed-or-left-without-an-answer.md) | A report says why something was refused, missed or left without an answer | accepted |
| [0084](0084-an-approval-of-a-policy-names-the-one-it-replaces-and-a-later-word-ends-it.md) | An approval of a policy names the one it replaces, and a later word ends it | accepted |
| [0085](0085-each-node-test-file-is-one-check-and-its-verdict-is-nodes-own.md) | Each Node test file is one check, and its verdict is Node's own | accepted |
| [0086](0086-an-answer-may-leave-its-file-lists-out-and-a-key-holds-one-digest-for-each-list.md) | An answer may leave its file lists out, and a key holds one digest for each list | accepted |
| [0087](0087-two-stars-in-a-pattern-stand-for-any-number-of-folders.md) | Two stars in a pattern stand for any number of folders | accepted |
| [0088](0088-installed-packages-are-a-tool-that-stands-in-the-projects-own-folder.md) | Installed packages are a tool that stands in the project's own folder | accepted |
| [0089](0089-a-pull-requests-planted-defect-run-may-be-cited-when-git-shows-its-files.md) | A pull request's planted-defect run may be cited when git shows its files | accepted |
| [0090](0090-a-name-inside-a-tool-may-be-long-hold-a-colon-and-differ-from-another-only-in-case.md) | A name inside a tool may be long, hold a colon, and differ from another only in case | accepted |
| [0091](0091-every-gap-check-is-shown-able-to-fail-by-a-change-that-stands-outside-it.md) | Every gap check is shown able to fail by a change that stands outside it | accepted |
| [0092](0092-a-tool-in-a-version-that-was-ruled-out-is-not-given-to-a-check.md) | A tool in a version that was ruled out is not given to a check | accepted |
| [0093](0093-a-report-names-what-its-results-take-for-granted.md) | A report names what its results take for granted | accepted |
| [0094](0094-a-result-keeps-how-its-runs-were-isolated-and-a-policy-can-ask-for-more.md) | A result keeps how its runs were isolated, and a policy can ask for more | accepted |
| [0095](0095-a-check-gives-the-same-answer-when-an-unlisted-file-changes.md) | A check gives the same answer when an unlisted file changes | accepted |
| [0096](0096-a-planted-defect-is-judged-by-the-cases-it-names.md) | A planted defect is judged by the cases it names | accepted |
| [0097](0097-a-policy-asks-for-a-level-by-gate-and-a-report-shows-where-each-level-comes-from.md) | A policy asks for a level by gate, and a report shows where each level comes from | accepted |
| [0099](0099-a-check-says-whether-it-judged-a-specification-or-code.md) | A check says whether it judged a specification or code, and a model alone gives the code no level | accepted |
| [0100](0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md) | A conformance check ties code to its specification, and names the files that map them | accepted |
| [0101](0101-two-bindings-may-check-the-same-file.md) | Two bindings may check the same file | accepted |
| [0102](0102-a-planted-defect-is-of-a-check-in-its-own-providers-answer.md) | A planted defect is of a check in its own provider's answer | accepted |
| [0103](0103-a-field-that-nobody-knows-in-a-providers-message-is-refused.md) | A field that nobody knows in a provider's message is refused | accepted |
| [0104](0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md) | A confirmation covers what each check is, and not only its name | accepted |
| [0105](0105-the-provider-kit-judges-checks-that-tie-code-to-a-specification.md) | The provider kit judges checks that tie code to a specification | accepted |
| [0106](0106-a-provider-replays-a-models-steps-on-the-code.md) | A provider replays a model's steps on the code | accepted |
| [0107](0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md) | An agreement belongs to a wording, and an exception to its agreement | accepted |
| [0108](0108-the-code-that-judges-a-project-is-replayed-against-our-own-models.md) | The code that judges a project is replayed against our own models | proposed |
