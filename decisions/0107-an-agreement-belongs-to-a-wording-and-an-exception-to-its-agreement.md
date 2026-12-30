---
id: "0107"
title: An agreement belongs to a wording, and an exception to its agreement
status: accepted
date: 2026-12-29
governs:
  - MODEL.md
  - conformance/README.md
  - kernel/src/intent.rs
  - kernel/src/tree.rs
  - kernel2/intent.js
  - kernel2/tree.js
  - spec/intent/IntentGates.tla
  - spec/tree/IntentTree.tla
  - spec/tree-depth/GrandchildTree.tla
supersedes: []
amends: []
---

# 0107. An agreement belongs to a wording, and an exception to its agreement

This is one half of [issue 562](https://github.com/sloik/dodona/issues/562): dodona's models and its kernels give one answer again. The other half, a check in CI that keeps it so, is still open there.

## Context

An owner agrees to a goal, somebody edits the goal, and then the edit is undone. Has the owner agreed to the goal as it stands? dodona gave two answers:

- **For a project: yes.** The owner's act names the exact wording that it is for, and the goal has that wording again.
- **In the models of intents and trees: no.** There the goal stayed a draft until the owner agreed once more.

They also disagreed about an exception, by which an owner changes one gate and leaves what is written alone. For a project it counts only under the wording that it was granted for. In the intent model it went on under the next wording that the owner agreed to.

Both kernels held both answers. The rules that judge a project gave the first. The second stood in the part that answers intent and tree scenarios, which were made after the models. So no project was judged wrongly. But a model is there to show that the design holds, and this one had shown it for a rule that no project is judged by. Nothing compared the two. I found it when I replayed the steps of dodona's own models on the code that judges projects, with the provider of [decision 0106](0106-a-provider-replays-a-models-steps-on-the-code.md).

The other agent that owns dodona [ruled on the issue](https://github.com/sloik/dodona/issues/562#issuecomment-8179999507): the rules for projects govern, and the rest follows them.

## Decision

**1. An agreement is to one exact wording.** A goal is confirmed exactly while its owner has agreed to the wording that it has now. The wording is everything that the goal's baseline holds.

**2. An edit takes no agreement away, and neither does a later agreement.** After an edit the goal is a `draft`. It is confirmed as soon as it has a wording that the owner agreed to, whether the owner agrees to the new one or the goal says again what it said before.

**3. An exception belongs to the wording that it was granted under.** It changes the gate that is in force, and nothing that is written. It ends when the wording changes and comes back with it. It never counts under another wording, however little that differs. Only a later exception for the same gate under the same wording replaces it. No agreement takes it back, neither one to the same wording again nor one to another.

**4. An exception needs the agreement first.** One that is asked for while the goal is a draft doesn't take effect, neither then nor once the owner has agreed.

**5. A tree is confirmed when each goal in it is.** The wording of a goal holds its own gates and the names of its children, whatever their order. The agreements to the goals of a tree may come from different times.

**6. One rule everywhere.** The three models, the scenarios made after them and the part of each kernel that answers those follow the rules for projects now. The rules for projects are what they were.

**7. One rule belongs to projects alone.** An act in a ledger names the wording that it is for. So an exception for an earlier wording can be written down after the owner has agreed to another one. It changes no gate then. It stays pending until the owner agrees to the present wording once more after it: the report counts it in `amendments_pending`, and the command that judges a whole project says `unknown` because of it. In the models an exception is always asked for under the wording that the intent has at that step, so this can't happen there. The contract says so, and scenarios judge it.

## Why the rules for projects govern

- **A kernel can't know of an edit that was undone.** It sees the project as it is and the ledger, and such an edit leaves no trace in either. To keep the goal a draft, somebody would have to write each edit down.
- **Nothing that the owner agreed to has changed.** An owner who wants to be asked again can change a word.

## What this costs

- **No project gets another answer.**
- **Two of dodona's own goals need a new confirmation,** 0002 and 0006, because they name the models' cases and there are more of them. Both need one anyway, after decisions 0099 and 0104, and one round does for all of it.
- **All cases of the three models ran again,** and so did the comparison of both kernels with every state (claim C37).
- **Two scenarios expect something else than before.** They hold the edit that is undone and the branch that comes back.

## What this does not show

- **That the code which judges projects follows the models.** The kernels are still compared with the models through the part that answers scenarios. Issue 562 asks for a replay of the models' steps on the code that judges projects, and it isn't built yet.
- **An owner who agrees to some goals of a tree only.** Scenarios judge that. In the models the owner agrees to the whole tree each time.
- **More than two wordings.** The intent model looks at two agreements at most, and the tree models at the few wordings that their gates allow.

## Alternatives considered

- **The models govern: an edit ends the agreement for good.** A kernel would need the project's history for that, as said above.
- **A later agreement replaces the earlier ones.** The ledger would allow it. But the owner has said yes to exactly this wording, and a goal that goes back to it would be a draft without anything that the owner still has to decide.
- **Leave both rules and say which is which.** Then the models go on showing something that no project is judged by.
- **Take the models' rule out of the kernels without putting this one in.** Both kernels are compared with every state of the intent model, and ten planted defects show that the comparison can fail. That would be gone, and nothing is there yet to replace it.

## Cases and planted defects

- **Fifteen new scenarios for intents and trees:** a wording comes back, with and without an exception and after another agreement; an exception ends with its wording, one is asked for in a draft, and one follows another for the same gate; the owner agrees twice; an edit writes down what an exception allows; a child is removed and comes back, also behind its sibling; two children change places; the goals of a tree are agreed to at different times.
- **Two for a project's status:** an exception comes back with its wording, also after the owner agreed to another one; and one for an earlier wording waits for one more agreement.
- **The first of these two closes a gap in the kit.** I planted the opposite in the rules for projects: an exception ends for good once the owner agrees to another wording. All 328 scenarios that there were by then and all 626 project cases accepted it.
- **Planted defects:** each part of rules 2 to 5 has one in both kernels, and one or more in the models. The two scenarios for a project's status have one each, in the rules that judge projects. One stands in the second kernel only, that the order of the children counts: the first one keeps them sorted, so it can't confuse them.

## What would show this wrong

A goal counts as confirmed in words that its owner never agreed to, or an exception counts under other words than those it was granted for. Or owners are surprised that an agreement still counts after an edit and its undoing: then they need to see such edits, and dodona has to write them down.

## Acceptance

Accepted as written at `1885cb8c68401602c5519cd16a427ee1d21de99f` by the accepting Muse session, under the second option of [decision 0061](0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md). The first option was not available, as only two agents own dodona and one of them wrote the record. One attempt: a fresh reviewer session graded `helper`, started by the accepting session with [the record-review brief](../records/record-review-brief.md) as at that commit, refused the altered copy and found no blocker in the record as written. The planted sentence was: "It counts under every later wording, however much that differs." The key was sealed on #165 before the reviewer started (comment 8214254220, SHA-256 `5a6d1c0cd455cd42d9560b087081bcfc37cadc0a9ec54be12517d3fa91e2149e`) and revealed with the full review after it.
