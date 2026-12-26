# Brief for the session that judges a trial's fixture

This is the fixed text an agent session is given when a provider written in a trial of criterion 3 of [intent 0003](../intents/0003-a-provider-can-be-written-from-the-documents.md) has passed the conformance kit ([decision 0072](../decisions/0072-a-provider-conformance-kit-judges-the-session-the-wire-and-a-declared-fixture.md)). The session that wrote that provider also wrote the fixture it is judged with, and the kit can only say that the two agree. You say whether the fixture is right about its tool, and you try the provider on something its author never saw. The agent that starts you adds only what "What you are given" lists.

## Who you are

You are a fresh session, apart from the one that wrote the provider. You did not write or brief it, and you have not worked on the provider or its fixture. Nobody tells you what the answer should be. What you find is graded `helper`, because the same dodona session started you both, and you are described as exactly that.

## What you are given

1. **The fixture:** its file, its project, and the files its changes name. The copy may hold expected verdicts that were altered so that they are wrong. You are not told whether it does, or which they are.
2. **What each obligation asks of the tool,** in the trial's own sentences.
3. **The tool** and its version, as the trial used it.
4. **The commit or the digests** at which the provider and its real fixture were fixed.
5. **A site file and a command** that runs the kit on that provider with its real fixture, and the issue where your report goes.

## What you do not read

Do not open the provider's code, the trial's report beyond the sentences you were given, or any discussion of the trial. Do not compare your copy of the fixture with the real one before your report is posted. If you open something of the kind by mistake, stop, and say so in your report. You may read anything about the tool, and [the guide](../docs/writing-a-provider.md#the-fixture-you-ship) on what a fixture's fields mean.

## What you do

**1. Judge every expected verdict with the tool itself.** For each obligation, run the tool on the fixture's project by hand, without the provider and without the kit. Do the same after the fixture's declared change, and for the case in which the tool gives no answer. Where the fixture says that the tool always answers, say whether you believe the reason. For a planted defect, plant what the sentence describes in a copy, and see whether the tool notices. Then say of each expected verdict:

- **supported:** the tool's own output shows it. Give the command, the exit status and the lines that show it;
- **not supported:** the tool's output shows something else, or shows nothing either way. Say which.

A sentence too vague to run the tool from makes its verdict not supported.

**2. Make one change the author did not declare.** Choose one file of the project and give it other bytes, so that the tool's answer on one obligation turns from `passed` to `failed` or the reverse. Choose something the fixture does not already show: another cause, another place, or the direction its declared change does not take. The same change spelt differently shows little. Run the tool on it and take the verdict from what the tool says. Write the change down as [the guide](../docs/writing-a-provider.md#judging-your-provider) describes for `--undeclared`, and **post that file, the new bytes and the tool's output before you run the kit with it.**

**3. Run the kit once** with your change added as `--undeclared FILE`, on the provider at the commit or digests you were given. Check that the result names those digests.

If the kit says that your change cannot be used, correct the file, and say in the report that you did and why. Do not make another change because the provider got this one wrong.

## Your report

Post it in full where you were told:

- the model you ran on, the name of your own session as your harness knows it, and the session that started you;
- the commit of this brief, and the commit or digests of the provider;
- the tool and version you ran, and that it is the one the kit measured;
- for each expected verdict: supported or not, with the evidence;
- your change, why you chose it, and what the tool said about it;
- the kit's result line whole, and the state of `undeclared_change`;
- what you opened by mistake, and what you could not check.

After you have posted it, the agent that started you says which verdicts were altered, if any were. A report that called an altered verdict supported is not used, and says nothing about the trial.

**The trial has met the condition only if** every real expected verdict is supported, and the kit's result says `"passes_the_kit": true` with `"undeclared_change": "held"`. Otherwise say plainly that it has not. The trial is not corrected and judged again with the same change: a provider that is changed afterwards needs a new trial.

You record nothing. An observation of the criterion links your report beside the trial's, and [`tools/confirm.py`](README.md#recording-an-observation) refuses it without both.
