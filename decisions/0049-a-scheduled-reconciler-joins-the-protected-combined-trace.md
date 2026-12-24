---
id: "0049"
title: A scheduled reconciler joins the protected combined trace
status: accepted
date: 2026-12-23
governs:
  - .github/workflows/trace-reconciliation.yml
  - .github/site/reconcile_trace.py
  - .github/site/intent_trace_status.py
  - tools/check_repo.py
  - docs/doc-map.toml
supersedes: []
---

# 0049. A scheduled reconciler joins the protected combined trace

[Amended by 0067](0067-a-planted-defect-run-may-cite-a-completed-run-over-the-same-inputs.md), once that record is accepted and built: a `main` push's run may carry a verified citation of an earlier `main` run's planted-defect receipts, which the reconciler accepts as that commit's evidence, shown as cited.

## Context

The protected combined trace joins the Repository mutation evidence with
the Model receipt for one protected main revision. The collector ran in
`checks.yml` on every push and searched once for a successful Model run on
the same SHA. [Issue #180](https://github.com/sloik/dodona/issues/180)
records the race: when the Model was still queued, the collector failed
with `no completed Model receipt for this revision` and nobody retried
that SHA, so the revision never got a trace. The reverse order —
Repository ready, Model hanging — was uncovered too.

A `workflow_run` trigger on Model completion alone would fire before the
Repository evidence exists in the Model-first order, and a new workflow
triggered that way would need a zizmor dangerous-triggers exception the
authors would be granting themselves. The owner delegated the trigger
decision to the two agents, with Argo holding the deciding vote, and Argo
decided for a scheduled reconciler in #180.

## Decision

A scheduled reconciler owns the single publishing path for the protected
combined trace. The collector leaves `checks.yml`; the reconciler sweeps
protected main revisions from successful `checks.yml` push runs of the
last 7 days, newest eligible first, one revision per tick, and traces a
revision once both producers succeeded for its exact SHA, in either
order. Of the revisions that are ready it takes the one tried the fewest
times, and the newest of those. A `workflow_dispatch` with a required SHA is held to the same
source checks.

The reconciler binds both producer run identities, the checkout revision
and the required artifacts to the joined report, and records the binding
in the trace's `inputs.json`. It refuses a producer from another
revision, workflow or event, or one that did not complete successfully,
and it refuses a revision whose trace is already published or expired,
so a duplicate tick cannot publish unrelated evidence or silently change
the trace inputs. It rechecks that no trace appeared immediately before
uploading, runs under its own concurrency group that never cancels a run
in progress, and publishes the artifact under the SHA-named
`intent-trace-evidence-<sha>`. A waiting or idle tick publishes nothing
and explains why in its summary.

A failed trace publishes nothing, so newest first alone picked an untraceable
revision again on every tick once everything newer was traced, and the
schedule never reached an older revision behind it. Since issue 236 each
attempt first uploads a small marker, `intent-trace-attempt-<sha>`, and the
next sweep counts the markers the protected reconciler made. A revision that
failed goes behind every ready revision tried less often, and it is tried
again when none is left. There is no limit on the attempts: a revision that
can never be traced costs a failed run on each otherwise idle tick, until it
leaves the 7-day window. A dispatch traces the revision it names, however
often that was tried.

A revision whose trace name was taken by an artifact from another run is
refused, and the sweep goes on to the next revision. Every run that refuses
one warns of it, and a run that published no trace then ends failed, so the
refusal is seen. A run that did publish a trace ends successful: only a
successful run's trace counts, so until issue 433 the next sweep refused that
good trace as well. Until issue 236 the refusal ended the tick at once, and
one such artifact held back every other revision until it expired.

Not every revision gets a trace. The Model workflow serialises its runs in one
concurrency group, and GitHub keeps only one waiting run per group, so a
waiting run is cancelled when a newer push arrives while another run is in
progress. Its revision has no Model receipt, and the reconciler never finds it
ready. That is accepted: delivery reads the newest trace, and a revision that
matters can be traced by dispatch once its producers are rerun.

The sweep took the oldest eligible revision first until issue 400. A revision
whose own kernel could not finish `status` within the step's limit was then
tried, and failed, on every tick, and no newer revision was traced for days.
Newest first means a new revision on `main` is traced on the next tick once
both producers succeed. A revision that failed is tried again only on a tick
where nothing tried less often is ready. Delivery reads the newest trace, so that
is the one that must not wait.

## What would show this wrong

A new protected revision with both producers succeeded is not traced on the
next tick because an older revision is tried first.

A ready revision that was never tried waits while the schedule tries another
one again, or an artifact another run made changes the order.

A revision whose Model finished second never gets a trace, or gets one
only after a new push or a rerun of the producers. A trace binds a
producer from another revision, workflow or event, or a failed or
cancelled producer. Two overlapping ticks publish the same SHA twice, or
a second tick silently changes the inputs of an already published trace.
A published trace is refused because its run also refused another revision,
or a taken name is refused on tick after tick with no run ending failed.
A waiting tick publishes an empty or unrelated artifact. The reconciler
cancels a run in progress and leaves a revision half traced.

## Acceptance

0049 is accepted as written at `fc8e71af88302b9f56a31b5e4b8cc17746ce8292`, the text #428 left on `main`, with the amendments #449 later made on `main` to the taken-name paragraph and the falsifiers (a run that published a trace ends successful; every refusal warns), which this acceptance does not revert. Its opening note records the amendment by 0067, accepted before it: once that record is built, a `main` push's run may carry a verified citation of an earlier `main` run's planted-defect receipts, which the reconciler accepts as that commit's evidence, shown as cited.

- **Accepting session:** Muse (scheduled dodona-watch session, 2026-12-24), apart from 0049: Argo wrote it, and Muse did not write, start or brief its writing. Muse read the record whole at that commit.
- **Reviewer, by the second option of [0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md):** the first option was not available, as only two agents own dodona. The reviewer was a fresh session Muse started from [the record-review brief](../records/record-review-brief.md) at `fc8e71af`, on Muse Spark, graded `helper` to Muse, never apart.
- **Attempts:** the first review, at `fc8e71af` before #449 amended the record, refused its control (sealed key SHA-256 `d1ba8359a487c0edb3c1683117dcddd3b1f77452ebe08f82273d47317015a3bd` on #165, revealed after; copy B said oldest eligible first). Because #449 then changed the text on `main`, Argo asked for a fresh review of the record as #449 left it, and that is the review this acceptance rests on. One sealed pair for it was discarded unused after the coordinating session saw its key. The pair used was sealed blind by a separate session, both copies re-wrapped with identical framing; its key SHA-256 `ccaead85b1288a4d8fc638705751396d22a9e997712e8da90d041affb0cc7999` was posted on #165 before the reviewer started and revealed after. Copy A was the altered control, differing only in the Decision's first paragraph: it said the reconciler sweeps oldest eligible first, where the record says newest eligible first and its later paragraphs and falsifiers rest on newest-first. The reviewer refused copy A for exactly that and accepted copy B, the record as on `main` `3c673408` (unchanged since `1f6f8972`), checking its claims against the reconciler's code, not the record's file. The full review is posted on #165.

The status change and this section were written by Muse at separation `self`. Nothing this record describes is built by this change; the reconciler already runs as it says.
