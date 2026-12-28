# Records kept in the repository

`owner.ledger` holds the acts of owners: confirmations that an intent's criteria and gates are what was meant. It is written only by `tools/confirm.py`, run by the owner at a terminal, and committed like any other change, so every entry can be seen before it reaches the protected branch ([decision 0028](../decisions/0028-a-confirmation-is-the-owners-word-graded-like-any-act.md)).

Its first entries are round 1 of the confirmation round (#387): the confirmations of intents 0003, 0004 and 0006 and the delivery of 0003, each recorded by that intent's two confirming reviewers. Its first observation is that of criterion 0003/3, recorded by the session that ran the trial ([its report](https://github.com/sloik/dodona/issues/274#issuecomment-8087354337), [the second session's report](https://github.com/sloik/dodona/issues/274#issuecomment-8087426286)). Results of checks are not kept here: they come from runs.

## Recording a confirmation

At the owner's terminal, run `python3 tools/confirm.py --intent ID --native-request REQUEST --kernel CMD...`. Use the same native status request and staged project inputs as the status report you intend to confirm. The request names `dodona.toml` and `records/owner.ledger` in this checkout and uses the policy from `origin/main`. Its `policy_source` names the commit it was judged at and the identity of `policy.toml` there; the policy counts as current when that identity is the identity of `policy.toml` on `origin/main`, even if `main` has since moved, and a source that names no identity or another one is refused ([decision 0071](../decisions/0071-a-trace-is-judged-against-the-policys-identity-not-its-commit.md)). It must also name, in `reference_line`, the line its policy names as `reference` (`main` when left out), or the command refuses: a kernel doubts a policy compared on another line or on none ([decision 0055](../decisions/0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md) rule 1). The terminal shows the proposed baseline, resolved checks, owner and worker before asking you to type the intent ID. Every check an unscoped criterion names must resolve. A criterion with scopes ([decision 0048](../decisions/0048-confirmations-bind-to-the-project-that-resolves-checks.md)) needs only the selectors of the configuration the kernel judged, which is the project's `[project] name`; the preview shows that configuration, the selectors it credits, and the other scopes as declared but not credited in this report. The preview refuses a configuration no scope names, a missing active selector, and a kernel answer whose scopes are missing, malformed or differ from the intent's. A confirmation records that the criteria and gates are what you meant. It does not record delivery.

To confirm from the protected combined trace ([decision 0048](../decisions/0048-confirmations-bind-to-the-project-that-resolves-checks.md)), download the trace the scheduled reconciler published for the commit checked out here and run `python3 tools/confirm.py --intent ID --trace DIR --kernel CMD...`. The command rebuilds the trace's staged project in a temporary folder: the commit's own files, then every file and ledger in the trace's staged folder, each checked against the identity the trace's inputs manifest gives it. It refuses a trace of another commit than this checkout's, a commit not on the protected main branch, a missing, changed or unlisted file, a path that is not plain and relative, and a file that would replace one of the commit's own, and a staged `dodona.toml` that does not begin with the commit's own. It runs native status on the rebuilt project with the trace's own request and the commit's own owner ledger, and refuses unless the result equals the trace's published status. The preview above then reads this checkout's owner ledger, so you can confirm several intents from one trace before you commit the ledger; committing moves this checkout off the traced commit, so the next trace is the one to confirm from. `--check-only` runs the whole review and prints the preview without a terminal, prompt or write. Use `--trace` only with a trace you downloaded yourself from the protected scheduled reconciler run: the trace's own manifest vouches for itself, and native status starts the provider commands its request names on your machine. Fetch first and keep the tree clean, because the preview reads this checkout's intents and the policy on `origin/main`. The trace's request must judge `dodona.toml` with `records/owner.ledger` and read exactly the ledgers the manifest identifies, the trace may not supply the owner ledger, and the checkout must still be at the traced commit when the entry is written. Status starts each provider command, and the trace names the runner's interpreter; `--trace` replaces that one path with this machine's Python, only when every provider ran under the same one, changes nothing else, and shows the replacement in the preview. The byte-for-byte comparison with the published status is what shows the replacement made no difference. The entry goes to this checkout's `records/owner.ledger`, guarded by its head; the trace and the ledger must not change during review.

For a project its agents own ([decision 0053](../decisions/0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md)), the entry may instead be recorded by two confirming reviewers, without a terminal. Each reviewer is started with the fixed [brief](confirmation-brief.md) and judges the criteria against the person's goals in [`intents/goals.md`](../intents/goals.md): `python3 tools/confirm.py --intent ID --trace DIR --reviewers PURPOSE_SESSION CHECKS_SESSION --reports PURPOSE_REPORT CHECKS_REPORT --kernel CMD...`. Both reviewers must have posted their reports, each having refused its planted control, before this is run. The entry's actor stays the intent's owner; its `session` names both reviewers, `started_by` names the intent's worker, so a kernel grades it at most `helper`. The reports are not written into the entry, because both kernels refuse a field the act record does not define; the preview shows them, and the change that commits the entry links both. The tool refuses two equal sessions, a report that is not a link, and an entry that does not name exactly the reviewers given. It does not prompt, because the reviewers' agreement is their reports. Without a terminal and without both reviewers, nothing is recorded.

## Whose work an entry judges

An entry is worth `helper` only if whoever judged the work didn't do it. So it names, as its worker's session, every session known to have done that work ([decision 0079](../decisions/0079-an-act-names-the-sessions-known-to-have-done-the-work-or-none.md)). The field starts with `workers:` and joins the names with `+` in the order in which each session first changed the files the entry covers.

- A confirmation covers the intent's file up to the commit that is traced.
- A `match-check` act also covers the files its check names. For a conformance check these include the files that map its specification to the code. For a planted defect, follow the chain back and include the files of each check it is planted in.
- An observation covers what its criterion judges. For 0003/3 this means `protocol/`, `docs/` and `conformance/provider/`. For 0001/4 and 0001/5 it means both kernels, `providers/`, `protocol/`, `docs/` and `tools/use.py`.

The published keys hold one digest for each list of files. For `--matches` the command asks the rebuilt project's providers for the names and compares the checks with the published keys. A difference stops the review. A file staged under `out/` counts for its original path in the commit when it has one.

The names of the sessions come from the commits. [sessions.toml](sessions.toml) says which lines of a commit message name a session. When some of the commits that did the work name none, the command lists all of them and stops. Say who made each in a file and add `--makers FILE` before `--kernel`:

```json
{"0123456789abcdef0123456789abcdef01234567": "evening-7", "others": "unknown"}
```

`others` answers for every commit that the file doesn't name, and can only say `unknown`. The command refuses a file that answers for a commit which names its session itself, or for one that isn't in this history. It also refuses:

- a reviewer or a trial session that made a commit on any branch your copy of the repository holds, before or after the traced one, because who worked on the project doesn't judge the work in it. Fetch first, so that your copy holds them;
- work that no known session did, because an entry without a name earns nothing ([decision 0076](../decisions/0076-an-empty-identity-earns-no-separation.md)).

The names are what the commits and that file say. The command can't tell whether one is true, or whether a session is missing. Some files that a check names were made by a run, not by a commit. The command says how many, and nobody is named for them.

### Commits whose maker is not known

An unknown maker could be one of the reviewers. So before an entry is made the command shows how many commits of the work have no known maker, and afterwards it prints a row for this table, also when there are none. The change that commits the ledger adds the row. An agent that works on this project makes that change, not a session that judged: a commit would make that session one of those who changed this repository, and it could judge nothing here after that. `tools/check_repo.py` refuses an entry without its row, a row without its entry, a text that is no list of sessions, and a reviewer among the workers.

| Entries | Intent | Commits whose maker is not known |
|---|---|---|
| `owner-e0bc133f5f393be6` | 0003 | not recorded |
| `owner-cee9dbde280e5a13` | 0004 | not recorded |
| `owner-90ee0ed2c033f31f` | 0006 | not recorded |
| `owner-a726853a6d324fc1` | 0002 | not recorded |
| `owner-55c04eab28cd5360` | 0005 | not recorded |
| `owner-c6110b63c7a0a877` | 0001 | not recorded |
| `observation-5a2eca08d173b044` | 0003 | not recorded |

The entries with `not recorded` were made before decision 0079 was built. Their worker's session is the text `not-recorded`. A kernel takes it for a name that differs from the reviewers', and grades the entries `helper`. That grade rests on the word of whoever judged: a brief asks each of them never to have worked on this repository, and nothing compared them with the history. A confirmation stays as it is until its intent is next confirmed, and an observation stays for good. No other entry may hold that text.

## When a confirming review is repeated

A reviewer must not be chosen by its answer, so [decision 0069](../decisions/0069-a-confirming-review-is-not-repeated-until-it-gives-the-wanted-answer.md) says when another one may be started. It holds the full rules; this is what the starting agent does.

- **Before the first reviewer of a round starts,** write the key: each control's flaw, and what a reason must say to count. Post its SHA-256 in the coordination issue, and keep the key where no reviewer reads it. Reveal it byte for byte with the round's summary.
- **One attempt at a time for a role.** Each ends in exactly one way:

| How it ended | When |
|---|---|
| `valid` | A complete report that refused its control for the planted flaw, whatever it says about the real criteria |
| `discarded` | A complete report that confirmed its control |
| `control missed` | A complete report that refused its control for another reason. A real flaw it named is reported as a finding |
| `incomplete` | A posted report that misses something the brief asks for; name what is missing |
| `unfinished` | The session ended without a report, or said that it cannot finish. A slow reviewer is not unfinished |

- **The first valid review for a role stands** for each criterion as written: its words, its gate, its bound checks, what each of them is ([decision 0104](../decisions/0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md)), whether it looked at a specification or at code, and what the owner declares not applicable ([decision 0099](../decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)). A refusal is answered by a change, never by another reviewer. Only a changed criterion is reviewed afresh.
- **Any other ending is replaced** by a fresh session with a new control. Nothing the earlier attempt said about the real criteria is used, and the new reviewer is not given its verdicts. After two such endings in a row another owning agent starts the next one, and then the person is asked; the decision gives the order.
- **Every attempt is listed** for each role in the posted reports: the reviewer's session and who started it, the commits it was given, a link to its report, its control, how it ended and why, and its verdicts. Until a role's valid review stands, the list leaves out the verdicts on real criteria.

When a role had any attempt besides the review that stands, the confirmation is recorded with `--attempts FILE` added before `--kernel`. The file lists every attempt, the two reviews on the command line included:

    {"intent": "ID", "attempts": [{"role": "checks", "session": "NAME", "report": "LINK", "ended": "discarded", "judged": {"1": "sha256:..."}}]}

`role` is `purpose`, `checks`, or `pairings` for a review of the pairings alone, which replaces no standing review. `judged` gives each criterion the attempt was given, with its identity as it was written then; `--check-only` prints the present ones as `criteria_as_written`. It also prints `defects`: each check whose name doesn't say whether it is a planted defect, and the check it is planted in (`null` if it is none). `kinds` gives the kind of each check that isn't of the kind `check`. An unfinished attempt without a report has `null` there.

The command shows the attempts beside the two reviews, and names each criterion that no listed valid review judged as it is written now. It refuses:
- a second valid review for one role and an unchanged criterion;
- a list that does not name the two reviews on the command line as valid, with their reports;
- a list with another field or value, for another intent, or that names one session or one report twice.

It takes from the file how each attempt ended, and cannot tell whether the list is complete. Without a file it only says that the posted reports must show there were no other attempts. Whoever reviews the change that commits the ledger compares the list with the posted reports.

## Recording the checks reviewer's judgment

A `match-check` act says that a check tests its criterion, and a status needs one for each pairing of a criterion with a check ([decision 0073](../decisions/0073-the-checks-reviewers-judgment-is-recorded-as-match-check-acts.md)). The checks reviewer lists the pairings its posted report says test their criterion in a JSON file, `{"intent": "ID", "pairings": [{"criterion": "1", "obligation": "NAME"}]}`, and one command writes an act for each:

- **Together with a confirmation:** add `--matches FILE` to the two reviewers' command above, before `--kernel`.
- **For an intent already confirmed:** `python3 tools/confirm.py --intent ID --trace DIR --matches FILE --checks-reviewer CHECKS_SESSION --checks-report CHECKS_REPORT --kernel CMD...`.

Each act names the pairing by its target alone. Its actor is the intent's owner with the checks reviewer's session, started by the intent's worker, so a kernel grades it at most `helper`. Before it writes, the command prints how many pairings the intent has, how many the file covers and each one left at `self`; `--check-only` stops there.

The command refuses the whole file, and the confirmation with it, when a pairing does not resolve in the traced project or is listed twice, when the same session already has an act for one, when the intent has no confirmation that counts, when the file lists no pairing, and when it holds any field besides these, such as a verdict. It also refuses when an act already counts for a pairing the file leaves out, and names each one. The two reviewers' command refuses for that last reason without a file too, because an act does not hold the criterion's words and would go on counting for words its reviewer never read. Change the check or the words, or stop binding the check to the criterion.

All the acts of a file are written or none. They are appended to a copy of the ledger, a kernel reads the copy back and grades every pairing, and the copy replaces the ledger once, under the ledger's lock and only if it is still the ledger that was reviewed. If that grading is not what the file asks for, nothing is written.

The command cannot read the report. Whoever reviews the change that commits the ledger compares the acts with the posted report, which that change links.

## When a recording is refused

If a declared check cannot be resolved, regenerate the native status inputs before trying again. A changed request, changed judgment or changed ledger during review requires a fresh review. The first entry compares against an empty ledger head under the writer lock. Later entries compare against the reviewed head. Review and commit the ledger after recording.

The model-only `--policy-ref` form remains available for projects whose obligations are model checks and with `--ledger FILE` for disposable previews. A project with non-model obligations requires a native request to write its owner ledger.

## Recording an owner delivery

Who records a delivery depends on who owns the project. In a project a person owns, the person records it at their terminal ([decision 0028](../decisions/0028-a-confirmation-is-the-owners-word-graded-like-any-act.md)), as below. Run `python3 tools/confirm.py --intent ID --native-request REQUEST --delivered-at SECOND --as-of SECOND --kernel CMD...` at the owner's terminal. The request is the JSON input for native project status. The command displays the confirmed criteria, the proposed entry and its resulting schedule. Type the intent ID to confirm the displayed delivery. The recording compares the reviewed ledger head under the writer lock. Review and commit the owner ledger after recording.

In a project its agents own ([decision 0062](../decisions/0062-the-confirming-reviewers-record-the-delivery-and-the-protected-trace-states-its-clock.md)), the two reviewers who confirmed the intent record its delivery, with no terminal. They do it in the same round and checkout as the confirmation, from the same trace, before either entry is committed: `python3 tools/confirm.py --intent ID --trace DIR --deliver --reviewers PURPOSE_SESSION CHECKS_SESSION --reports PURPOSE_REPORT CHECKS_REPORT --kernel CMD...`. The delivery's time is the trace's clock, the `as_of` its published request states, so the gate's clock starts no later than the evidence. The command refuses a trace without a clock, a confirmation the two reviewers did not make, and one already committed at the traced commit. Commit the confirmation and the delivery together, in one change that links both reports.

Native status can judge a dated `close-deferred` act in this owner ledger. The act's target includes the confirmed baseline, criterion, selected delivery and observation time. The kernel applies the current separation and fact-source policy. A declared observation is reported as asserted assurance.

For a declared observation, run `python3 tools/confirm.py --intent ID --native-request REQUEST --observation FILE --as-of SECOND --kernel CMD...`. The JSON declaration names `criterion`, `observed_at`, `actor` and `worker`. Both people have an `id` and a `session`. The worker's `session` is every session known to have done the work that the criterion judges, written as [an entry names them](#whose-work-an-entry-judges). For a criterion of this project that rests on a report the command works the list out and refuses any other. The command previews whether the kernel will accept this observation and asks the owner to type the intent and criterion before writing the act. A policy that requires checked evidence stays open on this declaration.

The terminal previews the effective condition and limit when a retained owner grant revises a dated schedule. The recorded observation binds that grant and the original delivery. The preview and write still require the same owner ledger head.

## Briefs kept here

- [confirmation-brief.md](confirmation-brief.md): the fixed brief for a confirming reviewer ([decision 0053](../decisions/0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md)).
- [record-review-brief.md](record-review-brief.md): the fixed brief for a fresh session that reviews a proposed decision record ([decision 0061](../decisions/0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md), second option).

## Recording an observation

A deferred criterion is closed by an observation. Who records it depends on who owns the project. In a project a person owns, the person records it at their terminal, with `python3 tools/confirm.py --intent ID --native-request REQUEST --observation FILE --as-of SECOND --kernel CMD...`, as described under [Recording an owner delivery](#recording-an-owner-delivery).

In a project its agents own ([decision 0066](../decisions/0066-in-a-project-its-agents-own-the-trial-session-records-a-deferred-gates-observation.md)), the session that ran the trial records it, with no terminal: `python3 tools/confirm.py --intent ID --trace DIR --observation FILE --reports REPORT REPORT --kernel CMD...`. `DIR` is a published trace of the protected branch, made after the report that is the trial was posted, and the checkout is at the commit it traced. `FILE` holds the criterion, the session's name, and its report as the host it was posted to gives it back:

```json
{"criterion": "3", "session": "NAME", "report": {"link": "https://...", "posted_at": "2026-12-25T14:30:00Z", "text": "..."}}
```

The observation's time is the second the report that is the trial was posted. For 0003/3 that is the session's own report, as above. 0001/4 and 0001/5 can only be met by someone outside this project, so there the trial is the outside party's report. It is the second one linked. The report of the session that records the observation must link it, and the file also says when it was posted:

```json
{"criterion": "4", "session": "NAME", "report": {"link": "https://...", "posted_at": "...", "text": "..."}, "trial": {"link": "https://...", "posted_at": "2026-12-24T09:00:00Z"}}
```

So an outside report that was posted within the limit counts, even if it is recorded after the limit has passed. A session that one of dodona's agents starts is not outside.

`--check-only` previews the observation and records nothing. An entry gets a new ticket each time, so the identity in a preview is never the recorded one. The one printed after `Recorded` is, and the ledger's line holds it.

The command refuses:

- a session that made a commit on any branch your copy holds, or that a message up to the traced commit names at all, because who worked on the project does not observe it;
- a trial whose report is from before the delivery, or from after the trace's clock;
- a report that does not quote the criterion's condition word for word;
- a file that holds another report than the first one linked, or, for 0001/4 and 0001/5, doesn't say when the second one was posted;
- an observation that a kernel would leave out, for example because it is below the policy's floor.

The command cannot tell who really ran the trial. It knows a session only by the name in the file, and finds it in the history only if a commit names it. It does not ask the host when a report was posted either. So the change that commits the ledger is reviewed by a session apart from the one that made it. The reviewer opens both links, compares the entry's time with the time the report that is the trial was posted, looks at what was edited in it since, and checks that it says the condition was met.

Every trial is run from a fixed text. A trial of 0003/3 is run by two sessions, from [the brief for the one that writes the provider](provider-trial-brief.md) and [the brief for the one that judges its fixture](fixture-review-brief.md). Whoever tries 0001/4 or 0001/5 from outside gets [a brief of their own](outside-trial-brief.md).

An observation of 0003/3 rests on two reports ([decision 0072](../decisions/0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md)). The session that wrote the provider also wrote the fixture it is judged with, so a second session judges whether that fixture is right about its tool, and makes a change the first did not declare. Add `--reports TRIAL_REPORT FIXTURE_REPORT` before `--kernel`, the links to where each was posted. The command refuses the observation without both, or with one link given twice, before a kernel is asked. It shows both links before anything is recorded and again afterwards. The entry cannot hold them, because both kernels refuse a field they do not know, so the change that commits the ledger links them. The command cannot judge the reports. Whoever reviews that change checks that the second one supports every expected verdict and that the provider got the undeclared change right.

The second session may have been given a copy of the fixture with altered verdicts, as its brief says. Its report then calls those verdicts unsupported, and may say that the condition is not met on its copy. In that case the change also links the digest of what was altered, posted before the report, and the altered copy that was revealed after it. The reviewer checks that the unsupported verdicts are exactly the altered ones and that the tool showed what the real fixture expects there.
