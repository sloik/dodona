# The checkout trial once more, with the model's own steps

The [trial of 22 December](2026-12-22-checkout-conformance-trial.md) ended with seven cases, S1 to S7. For each it said what a provider that compares code with its model has to answer. There was no such provider then. This report puts the cases to `dodona.replay` ([decision 0106](../../decisions/0106-a-provider-replays-a-models-steps-on-the-code.md)), on 29 December 2026. Grade **self**: the session that wrote the provider made the project and ran the cases.

## Answer

Each check gave the verdict that the trial asked for. Two things differ from its table:

- **S2: a missed deadline isn't told apart.** The trial wanted an attachment with two facts, the first difference and the deadline that was missed. The provider prints the first difference and the way that leads to it. Its ways are orders of steps, so it knows no deadline.
- **S4: a requirement can go without anybody noticing.** It takes three changes: settling goes from the model, it goes from the program, and another mistake is planted under the old name. Then dodona still calls the goal `fulfilled`. The trial's table says that a report must not say so. Decisions [0100](../../decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md) and [0104](../../decisions/0104-a-confirmation-covers-what-each-check-is-and-not-only-its-name.md) leave this open on purpose: whoever agrees to a goal agrees to its checks by name, and not to what is in their files.

## The project

The program and the model are the trial's own: [checkout.js](../../examples/checkout-retry/fresh-trial/checkout/checkout.js), [Checkout.tla](../../examples/checkout-retry/fresh-trial/formal/Checkout.tla) and [BaselineSafety.cfg](../../examples/checkout-retry/fresh-trial/formal/BaselineSafety.cfg). TLC 1.7.4 ran on the project's shared queue for the model and for the two changed ones of S4 (job `9ff5fa0080274cc9a9eb43e8960ea925`). Each run ended without an error. The model has 14 states and 14 steps.

This is the mapping:

```js
const { runCheckout } = require('../checkout/checkout.js');
const event = (action, attempt) => (events) => { events.push({ action, attempt }); };

exports.start = () => [];
exports.actions = {
  SubmitFirst: event('submit', 1),
  ProcessFirst: event('process', 1),
  TimeoutFirst: event('timeout', 1),
  SubmitRetry: event('submit', 2),
  ProcessRetry: event('process', 2),
  ReceiveRetry: event('reply', 2),
  ReceiveFirst: event('reply', 1),
};
exports.seen = (events) => {
  const last = runCheckout(events).at(-1) ?? { charges: [], status: 'pending' };
  return { charges: last.charges.length, settled: last.status === 'settled' };
};
```

There are two checks. `every-way.replay.json` goes every way of up to seven steps. `late-reply.replay.json` goes only the way that the trial went. Both compare `charges` and `settled` and give a reason for each of the model's four other variables. For both, the same two mistakes are planted in the program: it never settles (`settlementAvailable = false`), and it charges twice (`idempotent = false`). The goal has one criterion for each check, and the policy asks that each check was shown able to fail.

## What came out

| Case | What was changed | The two checks | The project |
|---|---|---|---|
| S1 | Nothing | Both `passed`. The first is `bounded`: 5 ways, 28 steps, and all 14 of the model's. The second is `sampled`: 1 way, 7 steps. All planted mistakes were noticed | `passed`, once the goal was agreed to |
| S2 | The program never settles | Both `failed`. On the trial's way the first difference comes after the sixth step, `ReceiveRetry`: the model says `settled = TRUE`, and the code shows `FALSE`. That is the trial's index 5. Every way together show it earlier, on a way of three steps | `failed` |
| S3 | The program ends its process at the last event | Both `error`, `replay-cut-short` | `unknown` |
| S3 | The program throws at the last event | Both `error`, `replay-stopped` | `unknown` |
| S4 | The model changes, and its list of steps doesn't | Both `unsupported`, `steps-of-another-model`, and the planted mistakes too | `unknown` |
| S4 | The requirement goes from the configuration, and the program never settles | Both `failed`, at the same steps as in S2 | `failed` |
| S4 | Settling goes from the model as well, and the program never settles | Both `passed`, under new keys. The report names the model's files | `unknown`: nothing was planted, so neither counts |
| S4 | Settling goes from the model as well, and the program still settles | Both `failed`. The model says `settled = FALSE`, and the code shows `TRUE` | `failed` |
| S5 | The provider ignores `settled` | Both `passed`, and the planted mistake "never settles" is `failed` for both | `failed` |
| S6 | The provider compares the code with itself | The [provider kit](../../conformance/README.md#how-a-provider-is-judged) refuses it, on a project of its own (a door and its model). The check passes there on a program that should fail. [judge_provider_answers.py](../../.github/site/judge_provider_answers.py) showed that on the same day, on Linux and through both kernels | |
| S7 | A kernel takes the check of a model for a check of the code | The kernels' own kit refuses it. The scenario is [a_model_alone_gives_the_code_no_level](../../conformance/kernel/status/a_model_alone_gives_the_code_no_level.json), and a mistake of this kind is planted in each kernel. This was not run again for this report: [run 52286571278](https://github.com/sloik/dodona/actions/runs/52286571278) of 28 December, on the branch of decision 0099, caught both | |

In S2, S3 and the last three rows of S4 no mistake was planted, so that the check speaks for itself.

## Who notices when a requirement goes?

The trial left this question open. Here the goal was agreed to first, and then the files changed:

| What changed | What dodona says of the goal |
|---|---|
| Settling goes from the model and from the program | `open`. The planted mistake "never settles" has nothing left to change (`stale-defect`), so neither check counts |
| That planted mistake goes too | `draft`. These aren't the checks that were agreed to |
| Another mistake is planted under its name instead | `fulfilled` |
| Only the requirement goes from the model's configuration | `fulfilled`. The model and the program both settle as before, and the check compares only those two |

So a planted mistake makes it harder to lose a requirement quietly, and it doesn't rule that out. If a change touches the model, the program and the planted mistakes at once, somebody should read it. [Issue 559](https://github.com/sloik/dodona/issues/559) asks for a line in the report that says when a specification has changed since its goal was agreed to.

## What was not tried

- One Mac and one version of Node (24.23.0) ran S1 to S5. The second kernel ran the checks. Then both kernels and the reference were asked for a report on these results. In each of the 13 projects all three gave the same answer.
- The program keeps the state of each attempt to itself, so four of the model's six variables were not compared.
- The first trial had not tried the replies in the opposite order. That order is among the five ways here. A lost reply isn't, because the model has no step for it.
- In S1 to S6 the provider's files had these SHA-256 digests: `provider.py` `5c34239a0efb40f6ad34f7530afefd5d30dd8fdef714b7d7a941521e6e678195`, `steps_from_tlc.py` `3051fa55ba418deff2eb9307f02a0bdb42417d5df57984af530c1928ca4c5a6b`.
