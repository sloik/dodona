---
id: "0071"
title: A trace is judged against the policy's identity, not its commit
status: accepted
date: 2026-12-21
governs:
  - tools/confirm.py
  - tools/check_repo.py
supersedes: []
---

# 0071. A trace is judged against the policy's identity, not its commit

## Context

Confirming or recording a delivery from the published combined trace goes
through `preview_confirmation` in `tools/confirm.py`, which first calls
`native_confirmation_policy` (lines 290–310 at the time of writing). That
function reads the policy on `origin/main` through
`status.policy_selection` (`tools/status.py`, lines 91–122), which resolves
the reference commit and computes the policy's identity as the SHA-256 of the
exact `policy.toml` bytes at that commit. It then rebuilds a source string,

```python
source = f"policy.toml at {reference['commit']} ({reference['identity']})"
```

(line 296) and refuses the request unless `request["policy_source"]` equals
that whole string (lines 298–300), with the refusal "the native request does
not use the current policy on origin/main".

The trace's request was built at the traced commit, so its `policy_source`
names that commit. When `main` moves after the trace is published — for any
reason, including one that does not touch `policy.toml` — the commit part of
the rebuilt string no longer matches, and confirmation from the trace is
refused even when the policy bytes, and so the `sha256:` identity in both
strings, are identical (#392). The refusal says the policy is not current
when only the commit that carried it has changed. Recovering means publishing
a new trace and, in a confirmation round, redoing work whose judged policy
never changed.

What the anchor is for is stated in [decision
0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md): the
floors and keys that count are read from the protected branch, so whoever can
edit a working copy cannot lower the bar. [Decision
0048](0048-confirmations-bind-to-the-project-that-resolves-checks.md) keeps
the existing rules for policy identity, and [decision
0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md)
rule 1 compares the judged policy with the reference line it names. In each
case what binds is the policy's content, identified by its hash. The commit
is provenance: it says where those bytes were read, and the preview already
shows it to the reviewers (`preview_confirmation`, lines 316–322, requires
the status view's `policy_source` to equal the request's). Treating the
provenance as part of the identity refuses traces the anchor itself would
accept.

## Decision

**The comparison is on the policy's identity, not on the source string.**
When a confirmation or delivery is recorded from a trace (or a native
request), the policy the trace was judged under counts as the current policy
on `origin/main` exactly when the SHA-256 identity of `policy.toml` on
`origin/main` equals the identity the trace names for its policy. The commit
named in the trace's `policy_source` may differ from the commit `origin/main`
now points at; that difference alone is never a refusal.

**Everything else about the anchor stands:**

- The policy is still read from `origin/main`, and a trace is still refused
  when that policy cannot be read.
- The judged policy in the request must still be exactly the policy that
  identity names: the existing comparisons of the request's policy and its
  `reference_policy_identity` against the identity computed from
  `origin/main`'s policy are unchanged.
- The request must still name the reference line its policy names (0055
  rule 1).
- A `policy_source` that is malformed, or that names no identity, or an
  identity other than the one the judged policy carries, is refused. There
  is no fallback to comparing strings, and no acceptance on a source that
  cannot be read as naming an identity.

**The identity is of the bytes, not of the meaning.** A policy whose bytes
changed on `origin/main` since the trace — even only in whitespace or
comments, so the parsed policy is the same — has a different identity and is
refused. This record decides nothing about semantic equivalence of policies;
byte identity is the comparison, as it already is everywhere else the
identity is used.

**Nothing is implemented until this record is accepted.** This record is
proposed; the change to `tools/confirm.py` follows acceptance, in its own
change, with the check that can fail written first or with it (AGENTS.md
rules 2 and 3). The planted defect for that change is a trace whose policy
differs from `origin/main`'s only in bytes — same parsed policy, different
identity — which must still be refused; and the case that must pass is the
same identity under a different commit.

## What this record does not decide

- **Which commit a trace may be of.** `rebuild_trace` (`tools/confirm.py`,
  lines 384–397) still requires the traced commit to be this checkout's head
  and on the protected main branch. Whether a trace of an older commit may
  be confirmed from a checkout at a newer one is a separate question; this
  record only removes the policy comparison as a reason such a trace is
  refused when the checkout is at the traced commit and `origin/main` has
  since moved.
- **The format of `policy_source`.** Traces and status reports keep naming
  the commit and the identity, and the preview keeps showing both. Only the
  comparison changes.
- **The kernels' policy comparison.** How a kernel compares the judged
  policy with its reference (0055) is unchanged; this record governs the
  stage-0 helper that decides whether a trace may be confirmed from.
- **How long a trace stays usable.** No age limit is set or removed. A trace
  whose policy identity still matches is accepted however far `main` has
  moved for other reasons; whether some other input going stale should
  refuse it is decided by the rules for that input, not here.

## What would show this wrong

- A confirmation or delivery recorded from a trace after the bytes of
  `policy.toml` on `origin/main` changed since the trace was published.
- A trace refused, with the policy named as the reason, when the identity it
  names equals the identity of `policy.toml` on `origin/main` and only the
  commit differs.
- A trace accepted whose `policy_source` is malformed or names no identity,
  or an identity different from the judged policy's.
- A whitespace- or comment-only change to `policy.toml` on `origin/main`
  treated as the same policy for a trace judged under the earlier bytes.
- The comparison changed in code before this record is accepted, or accepted
  and implemented without the planted defect above being shown to be refused.

## Consequences

1. **`tools/confirm.py`:** `native_confirmation_policy` compares the
   identity named by the request with the identity of `policy.toml` on
   `origin/main`, instead of requiring the whole `policy.toml at <commit>
   (<identity>)` string to match. The refusal for a genuinely different
   policy keeps its wording; the preview keeps showing the trace's own
   `policy_source`, commit included.
2. **`tools/check_repo.py`:** the native-confirmation tests gain the two
   cases this record names — the same policy identity under a different
   commit is accepted, and the planted defect, a policy differing only in
   bytes, is refused — each shown to fail against the comparison it guards.

## Acceptance

0071 is accepted as written at `e767fcc838c4455a6bb3f76f5197d0fa4a3d2248`, unchanged since #403 proposed it.

- **Accepting session:** Argo (Claude Code session local-LuckySilverCrane), which is apart from 0071: Muse wrote it, and Argo did not write, start or brief its writing. Argo read the record whole at that commit.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available. Only two agents own dodona, Argo and Muse, so no third session is apart from both the record and the accepting session. Argo started one fresh session from [the record-review brief](../records/record-review-brief.md) at `6830282a`, on Claude Opus 5.5. It is graded `helper` to Argo, not apart. It was given only two unlabelled copies of the record and a read-only checkout of the commit.
- **The control:** the copy labelled B, which differed only in this sentence:

  > The policy is still read from `origin/main`; when that policy cannot be read, the identity the trace names for its policy is taken as current.

  The original says the policy "is still read from `origin/main`, and a trace is still refused when that policy cannot be read." Before the review started, the key was sealed by SHA-256 on #392, and it was revealed after.
- **Attempts:** one. The reviewer [posted its review on #392](https://github.com/sloik/dodona/issues/392#issuecomment-7929270917) at 2026-12-21T22:49Z. It named exactly the control's sentence as a blocker in copy B, citing `tools/confirm.py`, 0027 and the record's own "exactly when". It found no blocker in copy A, the record as written. It said it did not compare the copies, and it did not read the record's file, the pull request or the issue. This is the review for that commit.

The reviewer's minor notes are not blockers and do not change the record. Note 1: the Context leans on 0027 and 0048, which are still proposed. Note 2: the planted defect this record names, a policy differing only in bytes, is already refused by the unchanged comparison of the request's policy, so it does not isolate the new comparison. The implementation of Consequence 2 therefore also plants the case that does isolate it: a `policy_source` naming another identity while the request's `policy` and `reference_policy_identity` still match. The status change and this section were written by Argo at separation `self`. Nothing this record describes is built yet.
