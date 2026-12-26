---
id: "0077"
title: A floor nobody stated is one that agents can reach
status: accepted
date: 2026-12-24
governs:
  - MODEL.md
  - conformance/README.md
  - protocol/policy.schema.json
supersedes: []
amends:
  - "0024"
  - "0050"
---

# 0077. A floor nobody stated is one that agents can reach

## Context

A policy can leave out the least separation an act needs. [Decision 0024](0024-separation-is-graded-not-enforced.md) then asks for `apart` to grant an exception and to approve a change of policy, and [decision 0050](0050-which-text-governs-where-the-normative-texts-disagree.md) row 6 made both kernels hold that default.

In a project's status no act can reach `apart`. That level needs a harness whose key policy lists, and the native status has no place for such a key yet. So in a project that never stated these two floors, no exception takes effect and no act can approve a change of policy. Decision 0024 says so and calls it intended: "the strict reading of refusing by default".

The person who sets the direction said on 2026-12-24 that dodona is for projects run by agents, or where agents have the authority to decide, and that it treats agents as first class. A default that no agent can meet takes a decision away from them, in a project where nobody chose that. [Issue 458](https://github.com/sloik/dodona/issues/458) asks for a ruling.

The same person added that dodona is still being built, and that a rule which treats it as finished blocks the work that would finish it. A compiler has to run before it can compile itself. `apart` is such a rule today: it is the right aim, and the parts it stands on do not exist yet.

## Decision

**The default floor for `grant-amendment` and for `change-policy` is `helper`.** That is now the default for four of the five kinds of act. `match-check` keeps `self`.

**A floor that policy states is read as it stands.** A project that wants `apart` writes `apart`, and it holds as strictly as today, with nothing able to reach it until a harness can attest.

**`apart` stays the aim, and this default is for the time until it can be met.** The question is opened again when all of this exists: a harness that can attest ([issue 26](https://github.com/sloik/dodona/issues/26)), a place in policy for its key, a native status that reads that key, and a recorded run in which an act reaches `apart`.

**The default does not change by itself.** When those parts exist, `helper` stays the default until another record changes it. A default that grew stricter on its own would undo exceptions that already count.

**The worker alone still cannot do either.** An act by the worker, or one that does not show another identity and another session, is at `self` and below the floor.

**The way out for a project that is held back:**

| The reference policy | What a project can do |
|---|---|
| States no `change-policy` floor | An act at `helper` approves the change |
| States `apart` | No act can approve a change today. Whoever controls the reference line can still put the new policy there. The two policies are then the same and no act is asked for, as [decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) says. Until then the project's status carries the doubt that its policy differs |

## What this makes weaker

- **A worker can start its own helper, and that helper's act then counts** in a project that stated no floor. The helper can grant an exception or approve a weaker policy. Today neither can happen there.
- **An act is graded by what it declares.** Whoever can write the owner's ledger can declare a second identity and session that never existed. At `helper` nothing stands behind that but the record, and at `apart` a harness would.
- **Exceptions that were recorded and had no effect can start to count,** in a project with no stated floor whose ledger holds one at `helper`. Its status can then change with no new record. The change that builds this must say so where a project reads about upgrading.

What still holds: the grade is shown as `helper`, an amended criterion is at most `asserted`, the exception stays on record with its reason, and a project that wants more writes one line.

## Alternatives considered

- **Keep `apart` and only explain it in the report.** The explanation is worth having in any case, and issue 458 asks for it separately. Alone, it tells an agent that a decision it holds cannot be made until it edits the policy, and that edit needs an approval that cannot be given either.
- **`helper` for exceptions, `apart` for a change of policy.** A change of policy reaches further, so there is a case for the stricter one. But a project held at `apart` cannot approve the change that would state another floor, which is the harder of the two traps.
- **No default: a policy must state every floor.** This makes the choice visible, but a new project would get no status until it had answered questions it has no experience with yet. Decision 0024 wants a sensible default for exactly that project.
- **`apart` as soon as something can attest, `helper` until then.** A ledger would then give one status today and another later, with no change in the project.

## What would show this wrong

- A project with no stated floor where an act at `self` grants an exception or approves a change of policy.
- A project that states `apart` where an act at `helper` does either.
- Projects that never stated a floor and are `passed` because of exceptions granted by helpers their workers started, where the owner did not know. Every such exception is in the owner's ledger, so they can be counted.

## Consequences

Items 1 to 3 come with the change that builds this record. Until that has merged, both kernels and the kit keep `apart`. The cases come first and are seen to fail.

1. **The kit:** the scenario `a_missing_grant_floor_is_apart` is replaced by one where a missing floor lets an exception at `helper` take effect and refuses one at `self`. A second states `apart` and refuses the one at `helper`. The native cases do the same for a change of policy: the one that refuses an act at `self` with no floor stated keeps its answer and changes its reason, the one that refuses an act at `helper` is turned round, and one that states `apart` refuses it.
2. **Both kernels and `tools/policy_input.py`** take the new default, each kernel with a planted defect for each way to get it wrong: `self`, and the old `apart`. The kernel files are bound by claim C37, so this needs a recorded run.
3. **The texts:** [MODEL.md](../MODEL.md) §5, [conformance/README.md](../conformance/README.md) and the description in [protocol/policy.schema.json](../protocol/policy.schema.json), with the repository check that holds these texts and the tool to the same five defaults.
4. **[Decision 0074](0074-a-change-of-policy-is-approved-under-the-policy-it-changes.md)** gives a reference that states no `change-policy` floor the default of this record.

This project's own status does not change: its [policy](../policy.toml) states all five floors, and `apart` for these two. That is the same trap, stated by hand, so no exception and no change of policy can be approved here today. Whether this project should state `helper` until the parts above exist is not ruled here. It would gain from that, so it needs a change of its own that says so, approved by a session other than its author's.

## Acceptance

Accepted as written at `15fea4388208790753436663af581432c78ceae8` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/0080-build` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "**The default floor for `grant-amendment` and for `change-policy` is `self`.**" The key was sealed on #165 before the reviewer started (comment 8102592701, SHA-256 `357d0df7054171e04b5a04d70d74a66aa67604472ad00bfd030bb1a8e19ae124`) and revealed with the full review after it.
