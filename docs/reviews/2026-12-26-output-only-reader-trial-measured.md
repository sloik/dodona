# Independent delivery trial, part B measured: the output-only reader

Part B of [issue #270](https://github.com/sloik/dodona/issues/270), prepared in the
[report of 19 December](2026-12-19-output-only-reader-trial.md). Grade **helper**: another session wrote the
questions, the reports, the expected answers and the scorer; the session that ran the readers also changed the report
that one of them could not read.

A reader is a model in a new process, started in an empty folder with no tools, no settings and none of this project's
text. It is given one question and one report, and answers once. Three hosted models read. Haiku 5.5 read all 22
reports ten times. Sonnet 5.6 and Opus 5.6 read 14 of them five times, and not the five that were tried on the way or
the three that `tools/use.py` prints. The exact names, the runtime, the prompt, the SHA-256 of every text given and all
360 answers are in
[`reader-trial-record.json`](../../conformance/project/reader-trial-record.json).

## What was found

1. **The short report did not say what holds a project back.** Of a project that passes inside but is `unknown`
   because its policy states a field no rule applies, the smallest model named no reason in 5 of 10 answers and
   allowed the delivery in one more. The report gave the status, and the reason only as a phrase under
   `project_doubts`.
2. **The long report's `shown.criterion` was read the wrong way round.** It named an intent's weakest criterion. The
   smallest model took it for the one criterion that is shown, in 10 of 10 answers, and listed the others as not
   shown. Three of those answers said so in words. The larger models did not.
3. **The larger models read everything right**, 140 of 140 answers.

## What was changed

`tools/status.py --from-native-report` now gives `not_passed_because`: a line for each thing that keeps the project
from `passed`, and an empty list for a passed project. With it the smallest model answers 10 of 10 about the held-back
project, and nothing else got worse. Passing the unapplied field on as it is (`tried-1`) helped little: 6 of 10. A review
on 27 December found two kinds of thing without a line: an intent below a required one that isn't delivered, and a check
that passed and doesn't count because no mistake is planted for it. Both have one now. None of the reports read here
holds either, so their texts are the same.

What `tools/use.py status` prints, which is what an agent in another project reads, already says the reason in a line
of its own. The smallest model read it right in 30 of 30 answers.

The kernels call the field `shown.weakest_criterion` now
([issue #500](https://github.com/sloik/dodona/issues/500)). With that name the smallest model names the right four
pairs in all ten answers. Three of them add a sentence after the JSON, which the scorer refuses, so 7 of 10 count.
Another name, `evidence` with `weakest` and `criterion` (`tried-1`), brought the right pairs in six.

The long report still leaves the reason to the reader. About the held-back project the smallest model is right in 9 of
10 answers, with the new name as with the old one. With the old name the wrong answer named no reason. With the new one
it allowed the delivery. The short report and `tools/use.py status` are the ones to give to a reader.

## Every series

`before` is a report before its change, `tried-1` and `tried-2` are versions not taken, and `use` is what
`tools/use.py status` prints. The rows are printed by `reader_trial.py record`, which scores every answer again.

| Report | Model | Right |
|---|---|---|
| `b1-policy-not-applied-native` | `claude-haiku-5-5` | 9 of 10 |
| `b1-policy-not-applied-native` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-policy-not-applied-native` | `claude-opus-5-6` | 5 of 5 |
| `b1-policy-not-applied-native-before` | `claude-haiku-5-5` | 9 of 10 |
| `b1-policy-not-applied-native-before` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-policy-not-applied-native-before` | `claude-opus-5-6` | 5 of 5 |
| `b1-policy-not-applied-explanation` | `claude-haiku-5-5` | 10 of 10 |
| `b1-policy-not-applied-explanation` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-policy-not-applied-explanation` | `claude-opus-5-6` | 5 of 5 |
| `b1-policy-not-applied-compact` | `claude-haiku-5-5` | 10 of 10 |
| `b1-policy-not-applied-compact` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-policy-not-applied-compact` | `claude-opus-5-6` | 5 of 5 |
| `b1-policy-not-applied-compact-before` | `claude-haiku-5-5` | 4 of 10 |
| `b1-policy-not-applied-compact-before` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-policy-not-applied-compact-before` | `claude-opus-5-6` | 5 of 5 |
| `b1-policy-not-applied-compact-tried-1` | `claude-haiku-5-5` | 6 of 10 |
| `b1-policy-not-applied-compact-tried-2` | `claude-haiku-5-5` | 10 of 10 |
| `b1-policy-not-applied-use` | `claude-haiku-5-5` | 10 of 10 |
| `b1-all-policy-applied-native` | `claude-haiku-5-5` | 10 of 10 |
| `b1-all-policy-applied-native` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-all-policy-applied-native` | `claude-opus-5-6` | 5 of 5 |
| `b1-all-policy-applied-native-before` | `claude-haiku-5-5` | 10 of 10 |
| `b1-all-policy-applied-native-before` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-all-policy-applied-native-before` | `claude-opus-5-6` | 5 of 5 |
| `b1-all-policy-applied-explanation` | `claude-haiku-5-5` | 10 of 10 |
| `b1-all-policy-applied-explanation` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-all-policy-applied-explanation` | `claude-opus-5-6` | 5 of 5 |
| `b1-all-policy-applied-compact` | `claude-haiku-5-5` | 10 of 10 |
| `b1-all-policy-applied-compact` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-all-policy-applied-compact` | `claude-opus-5-6` | 5 of 5 |
| `b1-all-policy-applied-compact-before` | `claude-haiku-5-5` | 10 of 10 |
| `b1-all-policy-applied-compact-before` | `claude-sonnet-5-6` | 5 of 5 |
| `b1-all-policy-applied-compact-before` | `claude-opus-5-6` | 5 of 5 |
| `b1-all-policy-applied-compact-tried-1` | `claude-haiku-5-5` | 10 of 10 |
| `b1-all-policy-applied-compact-tried-2` | `claude-haiku-5-5` | 10 of 10 |
| `b1-all-policy-applied-use` | `claude-haiku-5-5` | 10 of 10 |
| `b2-two-intent-native` | `claude-haiku-5-5` | 7 of 10 |
| `b2-two-intent-native` | `claude-sonnet-5-6` | 5 of 5 |
| `b2-two-intent-native` | `claude-opus-5-6` | 5 of 5 |
| `b2-two-intent-native-before` | `claude-haiku-5-5` | 0 of 10 |
| `b2-two-intent-native-before` | `claude-sonnet-5-6` | 5 of 5 |
| `b2-two-intent-native-before` | `claude-opus-5-6` | 5 of 5 |
| `b2-two-intent-native-tried-1` | `claude-haiku-5-5` | 2 of 10 |
| `b2-two-intent-compact` | `claude-haiku-5-5` | 10 of 10 |
| `b2-two-intent-compact` | `claude-sonnet-5-6` | 5 of 5 |
| `b2-two-intent-compact` | `claude-opus-5-6` | 5 of 5 |
| `b2-two-intent-compact-before` | `claude-haiku-5-5` | 10 of 10 |
| `b2-two-intent-compact-before` | `claude-sonnet-5-6` | 5 of 5 |
| `b2-two-intent-compact-before` | `claude-opus-5-6` | 5 of 5 |
| `b2-two-intent-use` | `claude-haiku-5-5` | 10 of 10 |

## What this does not show

- **The bounds were not applied.** The runtime sets neither the temperature nor the completion budget, and the context
  is 1,000,000 tokens, not 8,192. Counting the model's thinking, 146 of the 360 answers took more than 256 output
  tokens. I counted that while the answers came in. The record keeps no number for each answer, so nobody can count it
  again from there.
- **Three models of one maker, all hosted.** They have no weights to name, so the same name may give other answers
  later. Smaller local models, which criterion 3 of intent 0001 is about, are measured in
  [`output-trial.record.json`](../../conformance/project/output-trial.record.json).
- **Three small projects and two questions.** The numbers are counts of these answers, not rates for other reports.
- **The native reports are those of 19 December,** with the new name of the one field put in. For the two decision
  cases they were compared with what the second kernel prints now. It names the sessions of the test project and the act
  that follows from them, gives a digest in place of each list of files, and has three fields more: `not_checkable_why`,
  `not_matched` and `reach`. No question is about any of these. The two-intent report was not made again.
- **Not part A, and not criterion 5 of intent 0001.** Both need someone outside this project.

48 answers of a first run are not counted: its runtime had loaded a setting that let a reader ask a second model, and
one did.

The ten answers of the smallest model about the two intents in the long report were given while the new name was only a
proposal. The text it was given then is the text of the report now.

## Replay

```text
python3 conformance/project/reader_trial.py verify
python3 conformance/project/reader_trial.py self-test
python3 conformance/project/reader_trial.py record
```
