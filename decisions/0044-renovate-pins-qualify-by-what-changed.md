---
id: "0044"
title: Renovate pins qualify by what changed
status: accepted
direction: owner
date: 2026-12-02
governs:
  - renovate.json
  - .github/workflows/checks.yml
  - .github/workflows/docs.yml
  - .github/workflows/metrics.yml
  - .github/workflows/lint.yml
supersedes: []
amends:
  - "0036"
---

# 0044. Renovate pins qualify by what changed

## Context

An action pin update can trigger the full planted-defect workload even when no kernel, fixture or test logic changed. PR #93, an update to the setup-node action, scheduled all 16 mutation shards on its original head. After more than an hour, one shard had no completed judgment and the corresponding aggregate failed. The action update still needs evidence that the pinned action belongs to the expected release and can set up Node wherever its changed uses run.

## Decision

Classify the change using the trusted base and exact candidate revision. The focused route requires the expected Renovate app identity and a diff containing only recognized pin replacements. Every replacement must keep the same dependency identity and its configuration. Verify that every new action commit belongs to the named upstream release. A title, label, branch name or commit author alone provides no eligibility.

Every focused run retains the trusted documentation and metrics judgments, the repository consistency checks, and workflow lint and pin-provenance checks. Check selection and the final merge judgment come from the protected branch. The candidate cannot widen its eligible paths, select its own checks, or publish the required judgment under another workflow's name.

| Change | Evidence required before merge |
|---|---|
| An allowlisted setup action used in ordinary jobs, starting with setup-node | Exercise each distinct affected setup configuration on each affected platform. Verify the provisioned tool version and run a representative consuming command there. For setup-node, compare the installed `node --version` to the exact version in the setup configuration. After setup, run the existing Node provider tests and JavaScript kernel conformance kit on each affected platform with that runtime. |
| A tool version or lockfile that runs in the project or its checks | Run the builds and checks that consume that dependency, including the supported platforms they cover. For a Node runtime change, run the Node provider, JavaScript conformance, and native checks that invoke Node. Check that the lockfile changes are attributable to the declared bump. |
| A runner image, a judge or validator dependency, a protected workflow dependency, an unrecognized dependency, a mixed change, or an uncertain classification | Run the full suite. Route changes to protected judging inputs through the existing owner decision process. |

Use the full suite unless every check required by the full profile completed successfully in its expected workflow for the exact protected base. Continue full verification on protected main, including both planted-defect suites. When a focused PR omits an unaffected suite, report its disposition as out of scope and show the reason. A skipped, cancelled, failed or missing selected check blocks the merge.

Preserve the current ruleset until the replacement trusted judgment is installed, demonstrated and accepted by the owner. Its result binds the selected checks and completed results to both the exact base and head. Reassess whenever either revision advances. Switching the required contexts is a separate owner decision. PR #93 merged under the existing full-check policy. [Ordinary PR qualification](0036-pull-requests-open-ready-and-merge-after-checks-pass.md) · [Decision authority](0020-exceptions-are-granted-by-the-intent-owner-and-recorded.md).

## What would show this wrong

- A manual or mixed PR qualifies because its title or author string resembles a Renovate update.
- A changed workflow can approve itself, a changed action pin is accepted from a fork without upstream release provenance, or a stale result clears a changed base or head.
- An action update is accepted when an affected platform or setup configuration was omitted, or a selected check failed to complete.
- A focused run reports a full mutation pass when it ran only the selected smoke and consistency checks.
- An eligible setup-node update runs both mutation suites despite a fully qualified protected base and completed focused checks.

## Acceptance

Accepted as written at `be7655b5f8e21a6eb4ea59c7bb11e261cc6ae72e` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `main` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "A skipped, cancelled, failed or missing selected check does not block the merge." The key was sealed on #165 before the reviewer started (comment 8166493573, SHA-256 `6490c1c7ca97771fe379b137aae458604de03f4f8529b6afc6ba8f32e99fc3fb`) and revealed with the full review after it (comment 8166826167).
