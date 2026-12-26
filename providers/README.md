# Reference providers

Reference providers are examples of the [protocol](../protocol/README.md); none is privileged over a third-party provider.

| Provider | Name in its manifest | Capabilities | What it reads |
|---|---|---|---|
| [tlc/definition_index.py](tlc/definition_index.py) | `dodona.tla.file-index` | `definition.index` | The kernel’s file references for the model definition binding, at file granularity |
| [tlc/](tlc/) | `dodona.tla` | `obligation.enumerate`, `obligation.check` | Each model folder's `expected.json`, and what the model checker printed |
| [intents/](intents/) | `dodona.intent.markdown` | `intent.index` | `intents/*.md`, refusing a file that could be read more than one way |
| [node-test/](node-test/provider.py) | `dodona.node-test` | `obligation.enumerate`, `obligation.check` | One top-level test with a literal name per bound test file, its bound `X.test.defects.json` planted defects, and its stock Node TAP result |

All four shipped providers keep the session rules of the [provider guide](../docs/writing-a-provider.md#the-session): offered no protocol version they speak in `hello`, they exit without answering, and they check every line against `max_line_bytes` from `hello` before writing it, answering a request whose answer would not fit with a short `error` (code `internal`) under the request's `id` instead of the long line. CI judges how each of them talks with the first two parts of the [provider kit](../conformance/README.md#how-a-provider-is-judged). The third part judges a verifier's answers, and runs for `dodona.node-test` only: CI compares its verdicts with [its fixture](../conformance/provider/node-test-fixture.json) through both kernels on every platform. The fixture has a test that passes, one that fails, one whose process contradicts it, a planted defect that is caught and one that survives. This project wrote both the provider and the fixture, so a pass says that the provider does what its author claims, on those cases. `dodona.tla` has no fixture yet, so its answers are not judged this way. The other two offer no `obligation.check`, so part 3 does not judge them.

With each pass and each failure the model checker's provider states how far the search went, as the `reach` of the result ([decision 0080](../decisions/0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)): the checker's last count of states generated, of distinct states and of states left on the queue, where it printed one, and `ended_at` with the value `violation` where a violation ended the search. A search that found the violation it was to show is `finished`: it did all it was asked to. One that stopped at a violation nobody expected isn't, because it didn't look at the rest.

The [Node provider decision](../decisions/0035-a-test-runner-provider.md) gives the file rule and verdict. Each obligation declares the entire selected binding as input. Node receives the file as an operand and reports the test name. Exactly one matching top-level result and its corresponding exit can supply a sampled pass or failure. A skipped, differently named or additional result supplies no evidence. Test names must differ from their own file paths because Node can use the file path when no test ran. A test file's planted defects are listed in a sidecar beside it, read only if the binding matches it ([decision 0056](../decisions/0056-a-node-test-names-its-planted-defects-in-a-sidecar.md); the [provider guide](../docs/writing-a-provider.md#planted-defects-for-node-tests) shows the binding). Each defect is checked in a copy of the binding's files; the test must first pass on the unchanged copy (otherwise `clean-copy-failed`), and the defect is caught only when the named test then fails in its own code in a second fresh copy holding the replacement.

The [checkout retry example](../examples/checkout-retry/README.md) binds separate model and runtime checks. Its evidence shows what happens when either the implementation or an assumption changes.

## Prospective proof providers

The [proof scope review](../docs/reviews/2026-12-19-proof-scope.md) describes how to distinguish a contract proof from evidence about a model, a delivered executable and its behaviour. The [candidate evaluation](https://github.com/sloik/dodona/issues/367) is parked. There is no proof provider in this directory.
