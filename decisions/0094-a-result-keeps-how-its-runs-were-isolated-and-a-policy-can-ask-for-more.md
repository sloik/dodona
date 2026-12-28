---
id: "0094"
title: A result keeps how its runs were isolated, and a policy can ask for more
status: accepted
date: 2026-12-27
governs:
  - conformance/README.md
  - conformance/project/
  - conformance/provider/
  - ARCHITECTURE.md
  - MODEL.md
  - docs/configuration.md
  - protocol/policy.schema.json
  - protocol/project-evidence.schema.json
  - protocol/project-status.schema.json
  - tools/policy_input.py
  - tools/use.py
supersedes: []
---

# 0094. A result keeps how its runs were isolated, and a policy can ask for more

## Context

A check's key is made from the files that its provider lists. If a run reads something else, its result can change while the key stays the same, and dodona then uses an old pass that no longer holds ([issue 426](https://github.com/sloik/dodona/issues/426)). How easily a run gets at something else depends on the executor that starts it. That's why each of its reports has to say `enforced`, `best-effort` or `none`.

That word is worth nothing today:

- **Both kernels drop it.** The evidence doesn't have it, so nobody can tell later which pass was made with what.
- **A policy can't ask for it.** `minimum.isolation` is reported as not applied, and the project stays `unknown`.
- **Nothing says what it promises** in a way that a test could refute. [Decision 0016](0016-provider-isolation-is-stated-not-assumed.md) describes the three words in a sentence and was never accepted. One executor of this repository said `best-effort`, which includes a cleaned environment, and handed on every variable that it had.

## Decision

1. **What an executor promises with each word,** for one run:
   - `none`: nothing. The run may have started in the project's own folder.
   - `best-effort`: three things.
     - The run starts in a folder that was made for it alone. That folder holds the run's inputs, as files with the bytes that their identities name, and nothing else. A link isn't such a file: a program that follows it is somewhere else.
     - No folder above it is the project's or holds one of its files, except the executor's own program. So a tool that looks upwards for its settings finds none of the project's.
     - Of the environment it gets `PATH`, `HOME`, `LANG`, `TMPDIR`, `TEMP`, `TMP` and `SYSTEMROOT`, and what the system adds by itself.

     Everything else is neither hidden nor watched: files under an absolute path, the home folder, the folders of other runs, the network and the clock.
   - `enforced`: the same three things, and the rest can't be reached. Reading or writing fails outside the run's folder, its tools and what the system needs to start them. So does a connection to the network.
2. **It is the executor's word.** A kernel passes it on and checks nothing about it. An executor that can't keep a promise for a run says a weaker word for that run. A missing or unknown word counts as `none`.
3. **The evidence keeps it.** `isolation` is the weakest level among the runs of that check. It isn't part of the key.
4. **The report shows it** for each check for which results count: the strongest level among them. So it says that at least one of them was made with this much.
5. **A policy can ask for a minimum.** With `minimum.isolation`, a pass below it counts for no criterion, and the pass of a planted defect's check below it shows nothing. Nor does it lend a check its strength: once another pass reaches the minimum, the level and the reach that are shown come from such passes alone. A failure or a conflict counts whatever its level. `none` asks for nothing.
6. **`run` checks such a pass again,** once in each run, as it does with a check that ended in an error. Without that, a pass from before the policy would hold its criterion back until one of its files changes. Through a resumable executor ([decision 0043](0043-recover-submissions-by-key-and-handle.md)) this doesn't work yet: the request stays the same, so the old report comes back. A run that timed out has the same problem there ([issue 542](https://github.com/sloik/dodona/issues/542)).
7. **The minimum is part of what a sample is taken for.** A criterion on something that varies counts several results of one check. With a minimum, those from before it don't count towards that criterion, and a new pass counts only if it reaches the minimum. A failure is a result of the sample whatever its level. Otherwise a policy that asks for more would pass a project that fails without it, and an executor could make failures vanish by saying `none`.
8. **The kit judges an executor.** It has one start a program that looks around and prints what it finds, and compares that with the word in the report. It can show that a promise was broken. It can't show that one is always kept, and least of all `enforced`.
9. **`tools/use.py` prints** how many checks have which level, and names each check that the minimum holds back or that each run repeats because of it.

## What this does not decide

- **Finding what a run read.** No level says that. A provider whose own process reads a file that it doesn't list is another case: no executor sees it, and the provider kit has to look for it.
- **A list of what was denied or wasn't there.** A file that a tool looked for and didn't find can matter as much as one that it read.
- **Environment variables as inputs.** A check can't list one. `PATH`, `HOME` and `LANG` reach every run and are in no key.
- **How to enforce it on each system.** No executor here says `enforced`.
- **Which rank or level another minimum is compared with.** [Decision 0050](0050-which-text-governs-where-the-normative-texts-disagree.md) leaves that open for `minimum.strength_rank` and `minimum.shown`, and so does this record.

## Alternatives considered

- **The level is part of the key.** Then a strict run and a loose one would never meet, and nobody would see that they disagree. Each better executor would also make every old result stale.
- **The report shows the weakest level,** as MODEL.md puts it. The ledger only grows, so one old pass would hold a check back until its inputs change, however well it is run afterwards.
- **A result made with `none` is refused.** An executor that promises nothing is honest. Whether that is enough is for the policy to say.
- **A missing word counts as `best-effort`.** Then every executor that forgets it would promise something.
- **The kernel makes the folder and starts the run.** An executor can stand on another machine or behind a queue, and a kernel starts no tool.
- **Watching what a run reads.** It would say more than any promise. It needs another mechanism on each system, and some tools don't run under it. It can come later and give a word of its own.

## Consequences

- Every result from before this record shows `none`. None goes stale, and no status changes until a policy sets a minimum.
- dodona's own policy sets none for now. Its results on `main` would all have to be made again first.
- Schemas, the contract, both kernels, the reference and the policy's reader change. C37 binds some of these files, so the change needs a recorded run of that claim.
- `minimum.isolation` leaves `policy_not_applied` only with the rule, its cases and the planted defects of both kernels ([decision 0055](0055-every-policy-field-a-project-states-is-read-by-a-rule-that-can-fail.md)).
- Assumption 5 of [MODEL.md](../MODEL.md#6-trusted-base) also covers this word.
- New cases, each with a planted defect in both kernels:
  - the word is lost between a report and the evidence, or between the evidence and the report of the project;
  - the strongest run of a check is kept instead of the weakest;
  - a missing or unknown word is taken for a promise;
  - the level of a result that doesn't count is shown;
  - a pass below the minimum counts for a criterion, for a sample or as the showing of a planted defect, or one planted defect at the minimum is enough where a check has two;
  - a pass below the minimum lends its level or its reach to a check that another pass has brought to the minimum;
  - a failure is hidden because it is below the minimum, also where it is one of a sample's results;
  - a sample taken for a weaker minimum counts;
  - a pass below the minimum isn't checked again, or is checked again within the same run;
  - a pass at the minimum is checked again.
- New executors for the kit, each of which has to be caught: one that starts a run in the project or below it, hands on every variable, adds a file, a link or an empty folder, leaves something from the run before, keeps a folder for each key, runs an input with other bytes, or says `enforced` while a file outside can be read. And some that keep their word, which the kit must not refuse: one that hands on fewer variables, and one whose run may look at nothing above its folder.

## What would show this wrong

- The result of a `best-effort` run changes because of a project file that the run didn't list and that its tool found without an absolute path.
- A project sets a minimum that its executor never reaches, each run repeats all its checks, and the report doesn't say why.
- Every project ends up with the same word, and nobody ever asks for more.

## Acceptance

Accepted as written at `2490a662c41ca155491c496face0f790dbfee48a` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/kernel-four` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "`isolation` is the strongest level among the runs of that check." The key was sealed on #165 before the reviewer started (comment 8150766008, SHA-256 `16b182c45de3fb54666e8512888a1ce60bb95604b7802821f7d50c0ddff80835`) and revealed with the full review after it (comment 8150835431).
