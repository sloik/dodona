---
id: "0046"
title: A harness the working agent cannot reach
status: proposed
date: 2026-12-08
governs:
  - tools/harness.py
  - tools/attest.py
  - tools/run_harness_check.py
  - conformance/harness/boundary.py
  - conformance/harness/boundary_check.py
  - conformance/README.md
supersedes: []
---

# 0046. A harness the working agent cannot reach

## Context

[Decision 0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md) gives the
mechanism for vouching — a keyed check value over what a harness observed — and
says what does not exist: a harness out of the working agent's reach. The
reference harness in `tools/harness.py` does the mechanics, but it reads its
key from a file and takes on the caller's word who the worker is, who wrote
the brief, who supplied the known cases and which make of model each side is.
Run by the working agent on its own work it would turn every claim into an
attested one. [Issue 26](https://github.com/sloik/dodona/issues/26) is that gap.

dodona is for agents like Muse. Muse is not only a contributor to dodona; Muse
is an intended user of it. An agent like Muse needs to be able to ask dodona
whether what was defined was actually built and delivered, and how sure that
is, and to get a status it can act on — without being able to forge the
evidence or the signing key. That framing changes the shape of the answer:
the harness cannot be a program the requesting agent runs, however carefully
written. It has to be a service the agent can invoke and a status the agent
can read, in a trust domain the agent cannot enter, inspect or rewrite.

## Decision

**The harness is a separate trust domain, not a program the worker runs.**
It runs on a separate machine, or as a separate service, or as a CI job with
a secret the working session cannot read. It shares no filesystem, no
environment, no credentials and no network path back to the working session
with the worker. The checker runs there, in a fresh, empty directory, with an
almost empty environment, holding only the material the harness gave it. The
signing key is never in that directory or environment.

For dodona itself, Argo's review of PR #164 records the starting proposal:
a separately administered service, administered by the owner through a
credential the working sessions cannot use, is the simplest. A
protected-branch job under the shared `sloik` account is insufficient to
establish the boundary: that account can change repository configuration
and workflow code, so it could push a workflow change that exfiltrates the
secret. A separate CI setup could qualify if it enforces the same
independent control over the signer, the verifier and the workflow. Until
such a service exists, no record for dodona earns above `helper` on the
strength of this decision.

**The key lives only in the harness domain.** It is a CI secret or a service
secret, never a file in the repository, never a file the working session can
read, never passed on a command line or in an environment to the working
session, and never written to a log. Its name is the one the protected policy
lists ([0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md)).
Rotating it, and revoking a compromised one, are owner acts and are out of
scope for the first slice.

**The ticket comes from the kernel or the owner, never from the worker.**
A requesting agent — including an agent like Muse that is both the requester
and the worker whose work is being judged — asks only by ticket id. It does
not choose the checker, the brief, the known cases, the worker identity or
either make. The ticket is issued by the kernel or the owner, and it names,
by content hash, the work, the criteria, the brief, the known-wrong and
known-right cases, the worker id and session, the brief issuer, the known-case
supplier and both makes, and it pins the checker identity. The ticket must
bind every role the checker receives: a ticket that names only the work, or
that omits any required binding, or that names no checker, is refused,
however good the hashes it does name are. The harness fetches that material from a source the
working agent cannot write — the protected branch, or a ticket store the
kernel owns — and refuses the ticket if any hash does not match, or if any
part of it arrived from the worker. A ticket is bound to exactly those inputs:
changed work gets a new ticket, and an attestation for one ticket never
carries over to another.

For dodona itself, start with an owner-issued ticket, in the harness's
owner-controlled, write-restricted store (Argo's review of PR #164). The
working agent can submit a request and read the graded status. A kernel
running under the working agent's identity can prepare a request, while
issuance stays with the owner. Kernel issuance later is only for a kernel
running inside the trusted domain, and the proposal can describe it then.

**The harness starts the checker itself and signs only what it observed.**
It starts the checker, first on the known-wrong and known-right cases and
then on the real work, in strict mode: a checker that did not finish with
exit 0 and a last line of `agreed` or `refused` is never read as a refusal.
It keeps the full transcript — everything the checker printed, and its exit
code — in a store the working agent cannot write. The act record carries only
the identity (the hash) of that transcript, and the harness will serve a
transcript by identity only when it matches the identity it retained. The
transcript a record names must be the transcript of the execution that
produced the signature: a record whose transcript matches a second,
merely deterministic run of the same checker does not show the harness
retained what it signed. The
signed result is the verdict the harness's own `ask` calls returned for
the real work, captured alongside the transcript from those same calls
— never the record's own claim of its result — and the known-case
outcomes are the verdicts of the harness's own known-case runs. The
checker it starts is the checker the ticket pins: the pin is compared,
after the run, with the identity the harness observed for the command
of every call it made — the known-wrong and known-right controls and
the real work — and the make it was told for the checker it started,
and a ticket naming one checker and an execution naming another is
refused, in id or in make, on any call: a checker swapped only for the
real work is refused even when its verdict is the same as the pinned
checker's. The signed record's actor must agree with the identity the
harness observed for the real work, in id and in make, so a record
whose actor names another make is refused even though its check value
still verifies. The pin is issued
for the checker the ticket names before the run, and the comparison uses
the command the harness's own calls actually started; the positive case
and the tickets naming another checker are judged through the same
acceptance check, so a positive case that compared the checker that ran
with itself would pass a checker the ticket never pinned. The harness never signs a result, a transcript, a brief or a known case
supplied by the worker, by the requester, or by any file or argument outside
its own observation. A supplied result is refused, not signed.

**The agent gets a status it can act on, and nothing else.** The signed act
record goes to the ledger, and the kernel's status command reports it, graded
against the policy read from the protected branch, with the separation level,
the weakest link and the count of acts `apart` or better. That grade comes
from a separate grading result from the trusted kernel, bound to the ticket,
to the transcript identity, and to the exact identity of the record it
grades — the ticket and transcript alone do not identify the signed
verdict or the other signed fields the grader judged, so a grading for
one record never carries to a different record for the same ticket and
transcript — and delivery rests on it: with no such grading
the status reads grade `none` and not delivered, and a policy floor above
the earned grade blocks delivery. The requesting agent
reads that status; it does not read the key, the transcript store or the
harness host. Asking again with the same ticket returns the same signed
record: the agent cannot run the checker again until it agrees, and attempts
are counted along the line of the thing judged ([0024](0024-separation-is-graded-not-enforced.md)).

**The caller view is Intent 0001.** An agent like Muse is the intended user
of dodona ([intents/0001-dodona.md](../intents/0001-dodona.md)): it must be
able to find out whether what was defined was built and delivered, and how
sure that is. That is the caller's view of this boundary, and it is what the
boundary is judged by, not an afterthought. The requesting agent asks only
by ticket id, and what it gets back must let it act: the status must
identify what was delivered, the assurance it earned, and which evidence
is still missing — from dodona's output alone, as Intent 0001 criterion 3
requires of a less capable agent given only that output. A status that
names delivered work without naming its assurance and its missing evidence
is not a status the caller can act on, and neither is one the caller can
only read with the key or the transcript store. So the caller view carries
identities only — the ticket, the transcript identity, the key name — never
the key and never the transcript bytes, and a ticket with no signed record
reads `unknown` and names the missing evidence, instead of passing as
delivered. A record present but insufficient is shown as such: its grade
and its missing evidence are named, and it does not count as delivered —
the raw verdict alone is not an action-ready answer. The grade is never
read from the record itself: it comes from a separate grading result
from the trusted kernel, bound to the ticket, to the transcript identity
and to the exact identity of the record it grades. With no such grading the view reads
grade `none` and not delivered and names the missing grading; with a
grading bound to another ticket or record it does the same and names the
broken binding; and a policy floor above the earned grade blocks delivery
and is named in the missing evidence, so a caller that needs `cross-make`
is not told `tested` delivered it. This framing changes two design choices: the harness cannot be
a program the requesting agent runs, however carefully written, because
the requesting agent is often also the worker; and the ticket cannot be
issued by the requesting agent for the same reason — it is issued by the
kernel or the owner, from material the working agent cannot write.

**What this slice does not build.** The first slice is this decision and a
conformance slice for the boundary, under `conformance/harness/`, using only
the kit's synthetic key. It does not build the separate service or CI job, it
does not put a real key anywhere, and it does not raise any policy floor:
until a real harness exists, the highest grade anything can earn is still
`helper`, as [0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md)
says. The conformance slice shows, with a synthetic key and transcript, that
the boundary refuses an externally supplied result or transcript, and that a
check value alone does not catch it — a record re-signed with the same key
still verifies, so the transcript the harness retained is what catches it.
It also shows that the boundary refuses a ticket that omits any required
binding or the checker identity, that the positive case is bound to the
transcript of the execution that produced the signature, that the pinned
checker is compared with the checker that actually ran — the ticket
prepared before the run from the intended command, the command captured
for every call that ran, the pin required to match the real-work call
and both controls, and the signed actor required to agree with the
observed identity in id and make, with the mismatch cases driven
through the same acceptance check — that a record's
result is judged against the verdicts the harness's own `ask` calls
returned, and that a caller
view names the grade and missing evidence and does not read an insufficient
record as delivered — delivery resting on a trusted grading bound to the
ticket, transcript and exact record, with a policy floor above the earned grade blocking
it. The ordinary checks workflow runs the boundary check
(`conformance/harness/boundary_check.py`), so a broken fixture cannot pass
CI unnoticed. Argo's review of PR #164 (2026-12-08) records the answers
above on the signing domain, the owner-issued ticket and the starting
proposal for dodona itself, and asked for these four tightenings; Argo's
re-review of the same PR (2026-12-08) asked for the three above, and
Argo's second re-review (2026-12-08) asked for two more: the positive
case to consult the issued ticket through one acceptance path, and the
grading to bind to the exact record identity. Argo's third re-review
(2026-12-09) asked for one more: the command captured for every call,
the pin required to match the real-work call and both controls, the
observed make derived from the harness-side execution identity, and the
signed actor required to agree with it. This slice is the tightened
one. Decision 0046 remains `proposed`: only the
owner can accept it.

## What stays untrusted

- Steering a checker through the thing it is given to judge, such as a
  comment planted in the work, cannot be told apart from content
  ([0024](0024-separation-is-graded-not-enforced.md)).
- The ticket issuer is trusted: a kernel or owner that issues a ticket for
  material the worker wrote has vouched for the worker's word.
- The harness host itself is the trusted base, and the shared key means
  whoever can check a value could have made it ([0027](0027-vouching-is-a-keyed-check-value-and-nothing-vouches-yet.md)).
  The kernel that verifies the value must also be out of the working agent's
  reach wherever a higher grade is to mean anything. `credentialed` stays
  unavailable.
- A checker that agrees with everything is caught only by the known-wrong
  case, and two checkers of similar make share blind spots.

## What would show this wrong

- A signed record whose result or transcript came from the worker, the
  requester, or any source other than a checker the harness itself started,
  and which a kernel grades above `helper`.
- A ticket issued by, or material fetched from a source writable by, the
  working agent, counting towards a grade above `helper`.
- A ticket that omits a required binding, or names no checker, counting
  towards a grade above `helper`.
- A record whose transcript is the transcript of a different execution
  from the one that produced its signature, counting towards a grade
  above `helper`.
- A record whose checker differs from the checker the ticket pins, counting
  towards a grade above `helper`.
- A harness acceptance that compared the checker that ran with itself,
  rather than with the checker the ticket pins, counting towards a grade
  above `helper`.
- A checker swapped only for the real-work call, its verdict unchanged,
  counting towards a grade above `helper`.
- A signed record whose actor names a make other than the one the
  harness observed for the checker that ran, counting towards a grade
  above `helper`.
- A record whose result differs from the verdict the harness's own `ask`
  calls returned for that execution, counting towards a grade above
  `helper`.
- A caller status that reads delivered without a trusted grading bound to
  the ticket, transcript and exact record, or with a policy floor above the earned grade.
- A caller status that names delivered work without naming the grade it
  earned and the evidence still missing, or that reads a record present
  but insufficient as delivered.
- The signing key readable from the working session, from the repository,
  from a log, or from the checker it was given to.
- A changed work, brief or known case reusing an attestation made for
  different inputs.
- A requesting agent able to run the checker again until it agrees and have
  the later agreement count as if it were the first attempt.
- A status the requesting agent reads that names delivered work without
  naming the assurance it earned and the evidence still missing, or that
  the agent can only read with the key or the transcript store.
