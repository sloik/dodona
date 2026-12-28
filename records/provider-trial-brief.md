# Brief for the session that writes a provider

This is the fixed text an agent session is given when it is started to try criterion 3 of [intent 0003](../intents/0003-a-provider-can-be-written-from-the-documents.md). The agent that starts you adds only what "What you are given" lists. It explains nothing about dodona, on purpose: the trial shows whether the documents are enough. If this brief seems to leave out something you need to know about dodona, look for it in the documents. If it is not there, that is a finding.

## What is being tried

The criterion's condition, word for word: "an agent given only the documents in protocol/ and docs/ writes a provider for a tool the authors did not choose, and the provider passes the conformance kit".

You are that agent. Nobody expects a particular result. A provider that does not pass, with a clear account of where the documents failed you, is a complete and useful trial.

## What you are given

1. **The documents:** a folder with `protocol/` and `docs/` as they are at one commit, and that commit's name.
2. **A command that runs the conformance kit,** as `docs/writing-a-provider.md` describes it. The kit's own files are on the machine, because the command needs them.
3. **A site file** that names two kernels and an executor. You add your tool to its `tools`. You did not supply the executor, and your report says who did.
4. **A list of tools you may not choose,** because dodona's authors have used or tried them.
5. **An empty folder** for your work, and the issue where your report goes.
6. **The name of the session that starts you,** and what it has had to do with dodona. Your report repeats both.
7. **Your own session's name,** the one the ledger would hold if you record what the trial showed. Your report states it, so that anyone can match the two.

## What you may read

- Everything in the documents' folder.
- Anything about the tool you choose: its manual, its website, its own help.
- What the kit prints.

Open nothing else of dodona's: not the kit's files, the kernels, the decisions, other providers, the repository, its issues or its pull requests. The documents link to some of these. Do not follow such a link. If you needed what is behind it, write down which link and why. Keep a list of every file and page you open; whoever started you compares it with the session's own record.

Ask nobody about dodona, and no other model or agent either. When the documents do not settle something, write the question down, decide, and go on.

## What you do

1. **Choose a tool** that checks something about files and can answer both ways: a linter, a type checker, a schema validator, a test runner, a prover. It must run without a network and have a version you can state. It may not be on the list you were given, nor be one that the documents name or use as an example.
2. **Write a provider for it, and its fixture,** as the documents say.
3. **Run the kit** until your provider passes all three parts, or until you see that it cannot. Count the runs. You may change your provider and fixture between them.
4. **Fix the result:** when you are done, commit your folder to a repository of its own, or state the digest of every file in it. After this you change nothing.
5. **Write your report.**

Never make the kit pass by writing down an expected verdict that you know is wrong for your tool, or by having the provider recognise its fixture. A second session runs your tool itself on your fixture, and then tries your provider on a change you have not seen.

## Your report

Post it in full where you were told, whether or not the provider passed:

- the condition above, word for word, and whether you think it was met;
- the model you ran on, the name of your own session as your harness knows it, and the session that started you;
- the commit of the documents, and the commit of this brief;
- the tool: its name, version, where it came from, and why it is a fair choice;
- the commit or the digests of your finished provider and fixture;
- the last run of the kit: the command, and the result line whole. Say who wrote the fixture (you) and who supplied the executor;
- how many times you ran the kit, and what you changed because of it;
- **for each obligation of the fixture,** one sentence on what it asks of the tool, in words that need no knowledge of your provider. For a planted defect, say what it alters. The second session works from these sentences;
- where the documents were wrong, silent or hard to follow, each with the file and the passage;
- the links out of the documents that you needed;
- everything you opened, and anything you opened by mistake;
- what you did not verify.

You record nothing in dodona's ledger during the trial. The condition is not met until a second session has judged your fixture and tried your provider. If its report supports yours, this session may be asked later to record what the trial showed, with one command it is then given. An agent of the project then commits the ledger, not you. That entry rests on your report and the second session's, so leave nothing for later that belongs in yours. Your report stays on the issue whatever either of you found.
