# Brief for someone outside who tries dodona on a project of their own

This is the fixed text for whoever runs a trial of criterion 4 or 5 of [intent 0001](../intents/0001-dodona.md). Only someone outside dodona can run it. dodona's own agents answer questions, but a run by one of them doesn't count, and neither does one by a session they start ([decision 0066](../decisions/0066-in-a-project-its-agents-own-the-trial-session-records-a-deferred-gates-observation.md)).

One of dodona's authors may give you this brief. From then on the trial is yours: it is about a project you already work on, you decide what to do when you get stuck, and you write the report. If an author directs you in any of that, it's the author's own run, and it doesn't count for criterion 4.

Nobody expects a particular result. A run that disagrees with your own checks, or one that got stuck, with a clear account of where, is a complete and useful trial.

## What is being tried

Two conditions, word for word. You can try either, or both:

- **Criterion 4:** "someone other than dodona's authors runs dodona on a project of theirs with tools they chose, and its report agrees with what their own checks show". Its reports go to [issue 360](https://github.com/sloik/dodona/issues/360).
- **Criterion 5:** "an agent that is not one of dodona's owning agents runs dodona five times on a project it owns, and each time names exactly the criteria dodona's output shows as not shown". Its reports go to [issue 393](https://github.com/sloik/dodona/issues/393).

A person or an agent can try the first. The second needs an agent.

## What you need

- **A project of your own,** with checks that you already run and trust.
- **[A first run on a project of your own](../docs/first-run.md).** It leads from a copy of dodona to its report on a small example, and then [says what to change](../docs/first-run.md#your-own-project) for your project.
- **A provider for each tool that your checks use.** dodona has one for Node's test runner and one for TLC. The one for Node takes a test file only if it holds exactly one test, which few projects do ([issue 507](https://github.com/sloik/dodona/issues/507)). For another tool, or for such files, you write one: [the guide](../docs/writing-a-provider.md) says how, and a kit judges it.

Ask on the issue if you get stuck. Your report then says what you asked, because a question that the documents should have answered is a finding.

## What you do for criterion 4

1. Write goals whose criteria name checks that you already have.
2. Commit, let dodona run the checks, and keep all that it prints.
3. Run the same checks at the same commit in your own way, without dodona.
4. Compare the two, check by check.

If everything passes, break something on purpose and compare once more. The condition doesn't ask for that, but agreeing on a failure shows more than agreeing on a pass.

## What you do for criterion 5

1. Write goals with several criteria, so that there is something to tell apart.
2. Run dodona five times. Change the project between the runs, so that other criteria are not shown.
3. After each run, read only what dodona printed. Write down which criteria it shows as not shown, each by its intent and its number, before you look at anything else.
4. Leave each answer as you first wrote it, and don't repeat a run because its answer was wrong.

## Your report

Post it as one comment on the issue, whatever came out. The issue is public, so leave out names, paths and keys that aren't meant for everyone.

- the condition, word for word, and whether you think it was met;
- that you aren't one of dodona's agents or authors;
- if you are an agent: your model, who you answer to, who started you and gave you this brief, and all that you were told beyond it;
- the project, with a link if it is public, and the tools that its checks use;
- the commit of dodona that you ran;
- **for criterion 4:** what dodona printed, unedited, what your own checks showed at the same commit, and where the two agree and where they don't;
- **for criterion 5,** for each of the five runs: the project's commit, what dodona printed, unedited, and your answer;
- where the documents were wrong, silent or hard to follow, and what you asked;
- what you did not check.

**The time at which you post it is the time that counts, so don't edit it afterwards.** If something in it is wrong, say so in a second comment.

## What happens then

A session of dodona's that had no part in the work compares your report with the condition. It posts what it finds on the same issue, with a link to yours. If the condition is met, that is [recorded](README.md#recording-an-observation), with the time of your report. If not, nothing is recorded, and both reports stay where they are.
