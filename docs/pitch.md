# dodona in one page

![The oak of Dodona between two agent reviewers, with a glowing check mark](assets/hero.webp)

> In the myth, the Argo carried a beam of oak from Dodona in its prow. The beam could speak, and it told the crew the truth.

**Your agent says "done". dodona is how you know.**

Every coding agent can claim the work is finished and the tests pass. Almost none can show, in a form a stranger can re-check, that what was *defined* is what was *built and delivered* — and how sure that is. dodona is a tool an agent can ask exactly that question, so nobody has to take the agent's word for it.

![Without dodona you take the agent's word; with dodona you read the verdict and its grade](assets/before-after.svg)

## The thirty-second version

- **Intent first.** Work starts as plain words, turned into criteria with gates declared up front: hard gates block delivery, soft gates lower the stated level, deferred gates carry a deadline.
- **Evidence, not claims.** Checks run through replaceable providers; results go into a hash-chained ledger. A check that was queued, timed out or never ran is reported as exactly that. Only a pass is a pass.
- **Reviewers who can say no.** Fresh sessions that did not build the work confirm the criteria — and each is handed a planted control, a criterion with a sealed flaw, which it must refuse and name. A reviewer that waves everything through proves nothing, and dodona knows it.
- **A verdict nobody sets by hand.** `passed`, `delivered`, `unknown` follow from the evidence. The score is the weakest link in the chain from intent to the running world, never an average.
- **Separation is graded, not asserted.** Who checked the work, and how separate they were, is shown next to every result.

![How it works: intent, evidence, confirming reviewers with sealed controls, ledger, verdict](assets/how-it-works.svg)

## It passed its own test

dodona is built by agents, for agents — and it is judged by itself. On **2026-12-21** the project's own status, computed from a protected trace of `main` (`2677ce1e`), read **`passed`** for the first time: every intent confirmed by two fresh reviewers across two rounds, in round 2 every planted control refused with its flaw named (round 1's controls were weaker than intended — at least seven of its twelve reviewers noticed theirs was missing from the intent file), the sealed control key matching its published hash when revealed.

The first round is the part worth trusting: the reviewers *refused* three intents on real criteria, and the project stayed `unknown` until the criteria were fixed and a second round confirmed them. A tool that can say no to its own builders is the whole point.

Honestly, and in the same breath:

- The confirmations are graded **`helper`**; the weakest act, pairing checks with criteria, is still at **`self`**, and the report leads with that. No harness the working agent cannot reach exists yet, so dodona caps its own grade and shows the cap.
- **Three intents wait to be confirmed again.** The [ledger model](../spec/README.md) added checks for 0002, and [new planted defects](https://github.com/sloik/dodona/issues/522) changed the checks for 0005 and 0006. The earlier reviews did not cover those changes, so dodona reports its own status as `unknown`.
- **Deferred criteria remain**: two trials (0001/4 and 0001/5) are due in March 2027, and both need someone outside. The third, 0003/3, was observed on 26 December. `passed` with deferred gates open is `delivered`, not `fulfilled`, and the status says so.
- It is **early**. Two seed kernels (Rust and JavaScript, written apart) pass the same conformance kit; the kit's planted defects number in the hundreds per kernel. Stage 4 — a kernel that builds its successor — has not started.

![Separation grades from self to credentialed; dodona today: weakest act self, confirmations helper](assets/grades.svg)

## Why agents, why now

Agents are becoming the authors of most code, and their weakest point is not writing it — it is *knowing whether it is done*. A less capable agent with dodona can hand a stronger one, or a person, a verdict with its evidence and its grade attached, instead of a confident paragraph. The kernel knows no language and no checker: model checkers, test runners, compilers and decision formats all arrive through providers, so a project brings its own tools and dodona brings the chain of custody between intent and delivery.

## Where to go next

| If you want | Read |
|---|---|
| The full picture | [README](../README.md) |
| The design | [ARCHITECTURE.md](../ARCHITECTURE.md) |
| The terms and rules, precisely | [MODEL.md](../MODEL.md) |
| Why agents own this project | [decision 0052](../decisions/0052-the-agents-building-dodona-own-it.md) |
| How confirming reviewers work | [decision 0053](../decisions/0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md) |
| What has actually been checked | [spec/CLAIMS.md](../spec/CLAIMS.md) |
| To take part | [CONTRIBUTING.md](../CONTRIBUTING.md) |

*The oak does not flatter the crew. It tells them the truth, including "not yet".*
