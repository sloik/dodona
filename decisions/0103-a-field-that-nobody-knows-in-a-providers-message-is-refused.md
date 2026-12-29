---
id: "0103"
title: A field that nobody knows in a provider's message is refused
status: accepted
date: 2026-12-28
governs:
  - conformance/README.md
  - protocol/messages.schema.json
  - protocol/provider-manifest.schema.json
  - tools/message_schemas.py
supersedes: []
amends:
  - "0003"
---

# 0103. A field that nobody knows in a provider's message is refused

## Context

[Decision 0003](0003-providers-are-separate-processes.md) says that every message is validated against the published schema. The contract said the opposite two days later: a field that it doesn't name is ignored. No record explains that. So a kernel takes the fields it needs and passes over all others.

Only [the provider kit](../conformance/README.md#how-a-provider-is-judged) asks the schemas. An author who runs it hears of a misspelt field. A project that uses the provider doesn't ([issue 540](https://github.com/sloik/dodona/issues/540)).

That matters wherever a field left out says something. The misspelt one then makes the result better than the provider meant it:

| Field | Where | What goes unsaid |
|---|---|---|
| `rejected` | the answers to `obligation.enumerate` and `intent.index` | a check that the provider couldn't make, or an intent that it couldn't read |
| `amendments` | the answer to `intent.index` | an exception that nobody has judged yet |
| `unmatched` | a criterion | a pattern in the intent file that matches no check |
| `varying` | a criterion's link to a check | that one pass isn't enough, because the check doesn't answer the same each time ([decision 0018](0018-hard-soft-and-deferred-gates.md)) |
| `not_applicable` | a criterion | evidence that the owner has declared not applicable since the goal was confirmed |
| `constraint` | a tool in the manifest | which versions the provider rules out ([decision 0092](0092-a-tool-in-a-version-that-was-ruled-out-is-not-given-to-a-check.md)) |
| `reach` | a check's final answer | that a search which found nothing hadn't finished ([decision 0080](0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)) |

With each of them a project can be `passed` that isn't with the right spelling. The kit's new cases show it for both kernels as they were before this record. Decision 0003 names just that as what would show it wrong: a malformed message that leads to a pass.

## Decision

**1. A message from a provider holds the fields that its schema names, and no others.** That goes for each object in it, however deep: in the manifest, in the answers to `definition.index`, `obligation.enumerate` and `intent.index`, and in what a check answers (`next` or `final`). A field whose name starts with `x-` may stand where the schema allows one, and is passed over.

The platform that a site states is held to its schema's fields too (`bad-input`). A run has to name that platform word for word. So a further field there would have every run refused, and the provider would get the blame.

**2. The refusal is the one that a wrong shape gives today:** `bad-manifest`, `bad-answer`, `bad-description` or `bad-final`. A field beside `next` or `final` is `neither-or-both`, as `declared` has been until now. For a manifest and an index the message also names the field and where it stands, so an author finds a misspelt word without running the kit. If the message has several faults, it names one of them. The refusal of a single check stays one word. The provider kit says which field that is, because the reference host adds it in a `detail` that no judge reads.

**3. Where names are data, nothing is refused.** That is `config`, which belongs to the provider, `scopes`, whose fields are names of projects, `stated` in a `reach`, and the fields of a `summary`. An `env` in a run is refused as a whole, as before.

**4. Nothing else that the schemas ask for changes here.** A manifest with no `constraint` beside a tool still sets no limit (0092, rule 1). An answer that leaves `amendments` or `rejected` out still means that there are none. A deferred criterion without its condition or its limit keeps the word that it has today. All of these are read on purpose.

**5. The kit has a case for each object, and a repository check compares three lists:** the objects and fields that the schemas name, the ones that each kernel knows, and the cases. So a field or an object added to a schema can't be forgotten in one of the programs.

## What this costs

- **Nobody I could measure is refused.** I ran the checks of six projects and kept every message. The 181 messages come from seven providers, and agents had written four of those from the guide alone. dodona's own project gave 246 more. No message holds a field that no schema names. An eighth provider, which an agent had written [for `buf lint`, from the documents alone](https://github.com/sloik/dodona/issues/274#issuecomment-8087354337), went through this change's provider kit. Its messages fit the schemas, and both kernels reach the verdicts that its fixture expects. It fails that kit for a reason older than this change: it doesn't say how far its checks looked ([decision 0080](0080-a-check-that-ended-without-an-answer-leaves-a-record-that-says-why.md)).
- **Two of these providers leave `constraint` out.** That is why rule 4 doesn't go further.
- **A provider that uses a new field is refused by an older kernel,** which passed over it until now. Providers and kernels of one checkout belong together, and a project pins both. For an optional field that a newer protocol adds, the author has to know which dodona the project uses.
- **The kernels hold the names of the fields,** a second time beside the schemas. Rule 5 keeps the lists together.

## What this does not settle

- **`dodona.toml`.** A field that no rule reads is passed over there too. I misspelt one name at a time in the file of 366 project cases. A table is refused, and so is every field that a binding or a tool needs. Only `match`, `requires`, and the `config` and `name` of the project are read past, and in no case did that make a result better. So this record leaves that file alone.
- **The frame around a message:** `type`, `id`, `capability` and `body`. Each of them must be there and right, so a misspelt one is refused already. A further field beside them is still passed over, and nothing it says is acted on.
- **A kernel's `session`** ([decision 0033](0033-a-kernel-hosts-providers.md)). It judges the exchange and not what is said in it, so it goes on taking a manifest and an answer with a further field.
- **The answer to `decision.index`.** No kernel asks for it in a project yet. Only the provider kit judges it.
- **What an executor says about a run.** Its reports have rules of their own ([decision 0043](0043-recover-submissions-by-key-and-handle.md)).
- **A field that is spelt right and says something wrong.** That stays the provider's word.

## Alternatives considered

- **A doubt instead of a refusal.** The report would show everything else, and the project couldn't be `passed`. But the kernel doesn't know what was misspelt, so it can't say which of the results in the report are too good. A wrong type is refused already, and the cure is the same: one word in the provider.
- **Only the seven fields above.** It is the smallest change. My first list had six of them. The cases for this record showed the seventh, `varying`, and the next one would be missed the same way.
- **Ask for `rejected` and `amendments` too, as the schema does for an index of intents.** Once a misspelt name is refused, a list that isn't there can only mean that the provider has nothing to say. The contract allows it on purpose.
- **Everything that the schemas ask for.** That is what 0003 says. It would turn 0092's rule around, and it would refuse projects whose report says today what is missing.
- **Let the kernels ask the schemas.** They would need a program that reads JSON Schema, and both kernels have none on purpose. The Python reference does ask them, with the same reader as the provider kit.
- **Leave it to the kit.** That is how it was. Nothing tells a project whether its provider went through the kit.

## What would show this wrong

- A message with a field that no schema names, and a result that counts all the same.
- A provider that keeps the schemas and is refused under rule 1.
- Providers that stop using optional fields because an older kernel might refuse them.

## Consequences

Each case comes first and is seen to fail.

1. **Both kernels** hold the fields of each object and refuse what rule 1 says, each with a planted defect for each object. The kernels' files are bound by claim C37, so this needs a recorded run.
2. **The reader of the schemas** moves from the provider kit into a module of its own, and the reference asks it too.
3. **The contract** loses its sentence that a field it doesn't name is ignored, for messages from a provider.
4. **[The guide](../docs/writing-a-provider.md)** says it where it describes the messages, and [the configuration page](../docs/configuration.md) names it among the rules that can make a newer dodona judge the same project differently.
5. **0003 gets a note** that points here.
6. **dodona's older commands** (`tools/host.py`, `tools/status.py`) take their list of checks by rule 1 as well.
7. **The provider kit** sees every refusal for a message's shape before a project does, also where a host compares two parts of an index ([issue 545](https://github.com/sloik/dodona/issues/545)).

## Acceptance

Accepted as written at `d39b9acbe25d8eae6a8a2fe1582fab970df8932c` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as on `argo/540-whole-answers` at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "1. A message from a provider holds the fields that its schema names, and a field that its schema doesn't name is passed over." The key was sealed on #165 before the reviewer started (comment 8180857014, SHA-256 `3f00c1a8f64d8a7efed544f52244924d22f43477c7013b53e5414bb502ca88c1`) and revealed with the full review after it.
