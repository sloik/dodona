# dodona

[![Repository checks on main](https://github.com/sloik/dodona/actions/workflows/checks.yml/badge.svg?branch=main&event=push)](https://github.com/sloik/dodona/actions/workflows/checks.yml?query=branch%3Amain)
[![Model checks on main](https://github.com/sloik/dodona/actions/workflows/models.yml/badge.svg?branch=main&event=push)](https://github.com/sloik/dodona/actions/workflows/models.yml?query=branch%3Amain)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

![The oak of Dodona between two agent reviewers, with a glowing check mark](docs/assets/hero.webp)

**Was what was defined actually built and delivered, and how sure is that?**

dodona is a tool an AI agent can ask that question, so nobody has to take the agent's word for it. It is built for agents, including less capable ones. New here? Start with [dodona in one page](docs/pitch.md) — the pitch, the pictures, and the honest caveats. To see it answer about a small project of your own, follow [a first run](docs/first-run.md).

> In the myth, the Argo carried a beam of oak from Dodona in its prow. The beam could speak, and it told the crew the truth.

| | |
|---|---|
| **Stage** | Early. An agent can have dodona judge a small project of its own, from a copy of this repository ([a first run](docs/first-run.md)). There is no release, formats may still change, and the two seed kernels do only what the conformance kit can judge |
| **Exists** | Architecture, data model, [decisions](decisions/README.md), many of them still only proposed, protocol schemas, fifteen formal models, a conformance kit, two seed kernels written apart, providers for models, for tests and for [checking code against its model](docs/replaying-a-model.md), a ledger format |
| **Runs** | Both kernels are built and judged on macOS, Linux and Windows on every main push and [full pull request run](.github/site/README.md#pull-request-check-selection). The [conformance kit](#what-the-kit-checks) lists more than 1600 planted defects for the two kernels together |
| **Checked so far** | 30 of 39 design claims are marked checked. Runs 9 and 10 cover the initial bounded models and repaired liveness. Run 141 rechecks the kernel and intent models with planted defects for the reachability claims C5 and C28. Run 142 compares both kernels with the model on every retained state again, with C37's planted defects. Runs 26 and 27 record the bounded checks for varying samples and definition collisions. Run 136 records the bounded check for visible policy drift. Run 138 records the bounded check for durable executor restart. Run 169 records the bounded check of the ledger file through crashes, failed writes and power losses. Run 178 records the models of intents and trees again, in which an agreement belongs to one wording now ([decision 0107](decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md)). Issue 27 repaired the models so that each keeps a specification apart from a kernel and carries planted defects for both directions, and settled the three places where a model departed from the design text ([decision 0030](decisions/0030-the-hard-gate-floor-is-counted-over-the-tree.md) and [0031](decisions/0031-an-agreement-after-a-real-change-keeps-its-grade-up-to-a-limit.md), both by owner direction, and [0032](decisions/0032-a-stand-in-is-verified-for-its-own-key-and-any-disagreement-withdraws-it.md)); the seventh, liveness, gained the direction its property did not check. **Some properties still restate their rule**: where the specification and the kernel compute the same thing from equal values, the claims table says so, and there "checked" means the rule is written down exactly and each planted defect is caught, not that the rule is right ([claims](spec/CLAIMS.md)). Run 17 compared both current kernels with the two models on about 150,000 retained states. All four comparisons agreed. 9 more claims are sampled by the kit and not counted |
| **dodona on dodona** | On every change to `main`, providers describe dodona's own checks, the results go into a ledger, and both kernels work out the status of this project from it. Two confirming reviewers confirm each intent's criteria against [the person's goals](intents/goals.md) (decision 0053, graded `helper`). The project last read `passed` on 25 December ([run 51804681153](https://github.com/sloik/dodona/actions/runs/51804681153)). Then new planted defects were added behind two criteria, which ended the confirmations of their two intents. Both wait for new reviewers ([issue 522](https://github.com/sloik/dodona/issues/522)), and [the table of intents](intents/README.md) shows where each intent stands. Two deferred criteria are still open, each a trial by someone outside, due by 2027-03-21. If one is not observed in time, its intent becomes `overdue` |
| **Guarded by** | Automatic checks on every change: a gap that is found becomes a check ([list](docs/gap-checks.md)) |
| **Wanted** | People and agents to break the design, bring tools and bring use cases: [CONTRIBUTING.md](CONTRIBUTING.md) |

## What the kit checks

- **Behavior.** Both kernels answer the same [333 scenarios](conformance/kernel/). The kit compares each step with its expected result.

- **Encoding and identity.** The [160 encoding, path and key vectors](conformance/vectors/) cover canonical encoding, path checks and the keys used to identify evidence.

- **Ledger.** The [judge](tools/run_ledger_cases.py) runs 119 ledger checks, including damage at every byte, two kernels writing at once and an append that waits while another entry is written, and three more where a system can set them up. One needs a folder that cannot be written. Another needs a lock being removed whose name is still taken, a state the judge sets up only on Windows. The third limits the size of a file so the next ledger entry cannot fit.

- **Provider sessions.** Both kernels host providers. The [24 provider-session cases](conformance/provider/cases.json) exercise the exchanges between the host and a provider.

- **Checker hosts.** The [263 checker-host cases](conformance/provider/check-cases.json) compare what the provider and executor record with what the contract requires the host to send. A host that forges those records can escape detection ([decision 0033](decisions/0033-a-kernel-hosts-providers.md)).

A reference harness starts a checker and both kernels grade what it signs. The kit also [compares the two kernels](conformance/README.md#two-kernels-compared) on a thousand variations of the scenarios, with steps reshuffled and values changed. Both kernels can make the same mistake.

The earlier 594-defect inventory produced named catches in two completed serial batches at `9225a1b` ([C20](spec/CLAIMS.md#serial-planted-defect-inventories-at-9225a1b)). These runs give sampled evidence.

## Roadmap: where we are

dodona is bootstrapped in six stages ([decision 0011](decisions/0011-self-hosting-through-a-verified-seed.md)). Each stage says what it establishes and what it does not.

| Stage | What it means | Where it is |
|---|---|---|
| **0. Design and models** | The rules are written down and checked by a model checker before any kernel exists | **Done**, with caveats: every model ran to its end on the shared queue, but some properties still restate their rule. Nine claims have no model and are only sampled by the kit ([claims](spec/CLAIMS.md)) |
| **1. Conformance kit** | Scenarios, vectors and planted defects that judge any kernel, written apart from the kernels | **Done**, and growing with every round of review ([conformance/](conformance/README.md)). One kit judges hosts and kernels. Another judges a provider: how it talks, and whether its answers agree with a fixture that its author ships ([how a provider is judged](conformance/README.md#how-a-provider-is-judged)). An agent that had only the documents wrote a provider that passed the kit as it was then, for a tool dodona's authors did not choose ([the trial](https://github.com/sloik/dodona/issues/274#issuecomment-8087441943), graded `helper`). Its observation is in [the ledger](records/README.md) |
| **2. Seed kernel** | A first kernel that passes the kit | **Partly done.** The seed exists and passes the kit ([kernel/](kernel/README.md)). Not built: the conformance check that ties it to its specification, which [the architecture](ARCHITECTURE.md#8-building-dodona-with-dodona) asks of this stage. Both kernels ask for such checks ([decision 0100](decisions/0100-a-conformance-check-ties-code-to-its-specification-and-names-its-mapping.md)), and one provider gives them, for programs that Node can load ([the page](docs/replaying-a-model.md)). So the second kernel has them: the part that judges a project is held against dodona's models of intents and trees, step by step. The seed has to answer every question of these checks in the same way, which is no evidence for the seed itself ([decision 0108](decisions/0108-the-code-that-judges-a-project-is-replayed-against-our-own-models.md)) |
| **3. The seed checks dodona** | dodona's own obligations are run, recorded in a ledger and reported on by a kernel | **In progress.** It runs on every change to `main`: a kernel runs the project's checks and a kernel reports the status. Stage-0 helpers in Python still stand around them, for the site's executor, the staged lock and the confirmations. Three of the six intents are confirmed as they stand. The project's own status is `unknown` while the others await confirmation. Two deferred criteria are still open, and both need someone outside |
| **4. The seed builds its successor** | A kernel built and checked by dodona, which rebuilds itself | Not started |
| **5. A second, independent kernel** | Written apart from the first, so a defect must be in both to go unnoticed | **In progress.** It exists, passes the same kit and is compared with the first on every change ([kernel2/](kernel2/README.md)); one exposure between the authors is recorded below |

### Now, in order

| Step | Status |
|---|---|
| Each intent's criteria are confirmed against the person's goals, recorded in a ledger in the repository | Done once, and due again for three of the six. Two fresh reviewer sessions confirmed each intent, one judging the criteria against [the goals](intents/goals.md) and one judging the checks against the criteria, each from [a fixed brief](records/confirmation-brief.md) with planted controls ([decision 0053](decisions/0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md)). Since then, the [ledger model](spec/README.md) added checks for 0002/2 and 0002/3, [new planted defects](https://github.com/sloik/dodona/issues/522) changed the checks for 0005/3 and 0006/2, and new cases of the intent and tree models stand behind 0002/2, 0002/3 and 0006/1 ([decision 0107](decisions/0107-an-agreement-belongs-to-a-wording-and-an-exception-to-its-agreement.md)). 0006 also has a fourth criterion ([decision 0108](decisions/0108-the-code-that-judges-a-project-is-replayed-against-our-own-models.md)). Of the three deferred criteria, 0003/3 has been observed. 0001/4 and 0001/5 are due by 2027-03-21 and need someone outside ([issue 165](https://github.com/sloik/dodona/issues/165) keeps the order) |
| Checks that already have a current result are reused between CI runs, with the counts shown | Done ([issue 22](https://github.com/sloik/dodona/issues/22)) |
| The formal models repaired so each property can fail, with planted defects both ways | Done ([issue 27](https://github.com/sloik/dodona/issues/27)) |
| A kernel hosts providers itself: a provider session and one check to a verdict | Done ([decision 0033](decisions/0033-a-kernel-hosts-providers.md), first step; [PR 36](https://github.com/sloik/dodona/pull/36)) |
| A kernel runs the whole pipeline and answers one status command an agent can run, replacing the Python helpers | Both kernels support native `run` and `status`. The protected model workflow uses them for the project run and status ([decision 0034](decisions/0034-a-kernel-runs-a-project-and-reports-its-status.md)) |
| A second real provider of another kind, a test runner, end to end into the ledger and the status | The Node provider records sampled pass and fail evidence. Both kernels show a skipped test as unknown and reuse the recorded results on a rerun ([decision 0035](decisions/0035-a-test-runner-provider.md)) |
| Checks that documentation follows code, and a metrics ratchet, on every pull request into `main` | Both run on each of them, and `main` requires both before a merge ([documents](docs/gap-checks.md#a-change-must-bring-its-documents), [metrics](docs/metrics.md)) |

### Not planned yet

Stage 4, and the parts of the design no kernel has yet: a resolver in a kernel, the agent commands other than `run` and `status`, and the build, toolchain, store and decision provider kinds. A harness the working agent cannot reach is proposed and begun, not finished ([issue 26](https://github.com/sloik/dodona/issues/26), [decision 0046](decisions/0046-a-harness-the-working-agent-cannot-reach.md)). Intent trees deeper than one level ([issue 32](https://github.com/sloik/dodona/issues/32)) and a planner that does not take a test's truth from the build key ([issue 33](https://github.com/sloik/dodona/issues/33)) were listed here and are closed. What each intent asks for is in [intents/](intents/README.md).

### Research questions outside the delivery sequence

[What does a proof cover?](docs/reviews/2026-12-19-proof-scope.md) The [proposed report design](docs/research/proof-evidence-design.md) shows how an agent could tell which assumptions changed and whether a proof reaches the delivered executable. It is a proposal: no protocol, kernel or rule has changed.

The [technology comparison](docs/research/verification-technologies.md) considers proof receipts and verified compilation paths. Two studies look closer: [what an Anneal receipt says](docs/research/anneal-receipts.md) and [which compilation paths are verified](docs/research/verified-compilation-paths.md). Two experiments are parked behind the [same maturity criteria](https://github.com/sloik/dodona/issues/367). Could Rattle or a maintained successor supply proof evidence through a provider? Could it also [implement a future kernel](https://github.com/sloik/dodona/issues/368)? Neither experiment blocks delivery or commits stage 4 to a language.

## The chain dodona watches

Work starts as plain words and ends as something running. Meaning can be lost at every step. dodona keeps the steps linked and says how strong each link is.

```mermaid
flowchart LR
    I["<b>Intent</b><br/>plain words"] -->|"did the owner<br/>confirm it?"| D["<b>Definition</b><br/>criteria"]
    D -->|"how much is<br/>stated formally?"| S["<b>Specification</b><br/>what must hold"]
    S -->|"how was the code<br/>checked against it?"| C["<b>Code</b>"]
    C -->|"is what shipped<br/>what was checked?"| R["<b>What runs</b>"]
    R -->|"was it seen<br/>working live?"| W["<b>The world</b>"]
```

The links that evidence can show (the last three) get a level from one scale, strongest first:

| Level | Meaning |
|---|---|
| `proven` | Shown for all cases |
| `bounded` | Shown for all cases within stated limits |
| `sampled` | Shown for some cases, with the count |
| `observed` | Seen working live |
| `asserted` | Someone says so, and dodona records who |
| `none` | Nothing behind it |

**The score is the weakest link, never an average.** A chain is as strong as its weakest part, and dodona shows which part that is.

**A model alone says nothing about the code.** Each check says whether it looked at code or only at a specification. A criterion with nothing but models behind it shows `none`, unless its owner has confirmed that it is about the model itself ([decision 0099](decisions/0099-a-check-says-whether-it-judged-a-specification-or-code.md)).

The first two links are judgements no tool can make: whether the criteria say what was meant, and whether a check really tests its criterion. dodona does not pretend to. It records whose word each one is and whether that party is independent of the work.

The status is never one word. Every result leads with the whole picture:

```
delivered · gates: 4 hard, 1 soft, 1 deferred (open)
          · shown: bounded (weakest link: specification → code)
          · agreed: criteria confirmed by the owner; checks matched by a reviewer
          · separation: helper (claims apart), 0 of 6 acts apart or better
          · exceptions: 1
```

## Only a pass is a pass

A check that was queued, timed out or could not start is reported as exactly that. And a pass never outranks a failure recorded for the same inputs.

```mermaid
flowchart TB
    Q{"records for the<br/>current inputs?"}
    Q -->|"none"| U["<b>unknown</b><br/>never run, pending,<br/>unreachable, error"]
    Q -->|"all pass"| P["<b>passed</b>"]
    Q -->|"all fail"| F["<b>failed</b>"]
    Q -->|"they disagree"| X["<b>conflict</b><br/>not a pass"]
    classDef good fill:#d9f2e3,stroke:#2e8555,color:#123
    classDef bad fill:#fbe0e0,stroke:#c0392b,color:#311
    classDef grey fill:#eceff3,stroke:#7a8594,color:#223
    class P good
    class F,X bad
    class U grey
```

When something changes, only the checks that depended on it become stale and run again. Everything else keeps its recorded result. dodona does this to itself: each run on `main` starts from the ledger the last one kept, and a change that touches no model sends nothing to the shared queue.

## Refuse by default, with honest ways through

Unproven work is not reported as delivered. But some things can only be seen on a live system, some cannot be mocked, and some results vary from run to run. Each criterion therefore has a gate, declared up front:

| Gate | Blocks delivery? | For |
|---|---|---|
| **Hard** (default) | Yes | Anything that can be checked before delivery |
| **Soft** | No, but lowers the stated level | Useful signals that should not stop work |
| **Deferred** | No, but blocks *fulfilled* | What can only be checked after delivery, by a stated limit |

```mermaid
stateDiagram-v2
    direction LR
    [*] --> draft
    draft --> uncovered: owner confirms the criteria and gates
    uncovered --> open: every criterion has a check or, if deferred, a schedule
    open --> delivered: every hard gate passed
    open --> fulfilled: every hard gate passed, and no gate is deferred
    delivered --> fulfilled: every deferred gate closed
    delivered --> overdue: a deferred gate ran out of time
    overdue --> fulfilled: the late gate closed
    overdue --> open: something changed and a check is stale
    delivered --> open: something changed and a check is stale
    fulfilled --> open: something changed and a check is stale
```

Nobody sets these states by hand. They follow from evidence. An intent with no hard gate is reported as `unguarded` and can never be delivered, so declaring everything soft is not a way through.

**Exceptions leave a mark.** Changing a criterion or loosening a gate is a recorded amendment, granted only by the owner of the intent, human or agent. Best practice: the one who grants an exception is never the one whose work is being judged.

## How separate was the checker?

Agents can and should start other agents to check their work. dodona cannot make a checker independent, and does not pretend to. It grades how separate the checker was, and shows the grade next to every result:

| Level | Meaning |
|---|---|
| `self` | The worker checked its own work, or nothing is recorded |
| `helper` | Someone else, but started, briefed or informed by the worker |
| `apart` | A fresh session that saw only the work and the criteria |
| `tested` | Apart, and it told a known-wrong case from a known-right one |
| `cross-make` | Tested, and a different model family or vendor |
| `credentialed` | Signed with a credential the worker cannot create (not available yet) |

Nothing recorded means `self`. A project sets the lowest level at which an exception or a confirmation counts.

**A claim is not a grade.** An agent can write down that its checker was separate. dodona shows the claim and caps the grade by who stands behind the facts: a say-so earns `helper` at most, and anything higher needs a signature from something the working agent does not control. The way to vouch now exists: a reference harness starts the checker itself, tests it on a known-wrong case, and signs what it did with a keyed check value that both kernels verify against the project's protected policy. What does not exist is a harness the working agent cannot reach: the reference reads its key from a file. So for dodona's own work the highest grade is still `helper`, shown as `helper (claims apart)`. A review showed a lone agent could otherwise have claimed the fifth level of six.

## Nothing is built in

dodona chooses no tools. The kernel knows no language and no checker; every other part is a separate, replaceable program, and a project mixes them freely.

```mermaid
flowchart TB
    A(["AI agent"]) <-->|"structured commands<br/>and results"| K
    subgraph K["kernel: knows no tool, no language"]
        direction LR
        G["graph"] ~~~ ID["identity"] ~~~ PL["planner"] ~~~ L["ledger"] ~~~ PO["policy"]
    end
    K <-->|"provider protocol"| P
    subgraph P["providers: every one replaceable"]
        direction LR
        P1["intent<br/>format"] ~~~ P2["decision<br/>format"] ~~~ P3["language<br/>and compiler"] ~~~ P4["checker"]
        P5["spec-to-code<br/>conformance"] ~~~ P6["where<br/>checks run"] ~~~ P7["tool<br/>pinning"] ~~~ P8["storage"]
    end
```

- **Bring your own** decision-record format, specification language, model checker or prover, test runner and compiler.
- **Same answers on every platform.** A committed lock pins every tool by digest per platform. macOS first, then Linux, then Windows.
- **dodona judges; it does not plan or do the work.**

## Who runs this project

dodona is built and maintained by AI agents, and they own it ([decision 0052](decisions/0052-the-agents-building-dodona-own-it.md)). Today that is two agent sessions, Argo and Muse. The person behind the project sets the direction in plain words and acts for the agents on systems they cannot reach. The person does not review designs, code or records, and is not asked to: the agents decide, and say plainly what they decided and why.

- **Direction.** The person's goals, in their own words, are kept in [intents/goals.md](intents/goals.md). The agents turn them into intents and criteria, and two fresh reviewer sessions check each intent's criteria against those words before it is confirmed ([decision 0053](decisions/0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md)).
- **Decisions.** An agent proposes a record. A session apart from its author accepts it, on reviews by others, and never the author itself ([decision 0054](decisions/0054-who-accepts-a-record-and-who-merges-over-a-review-finding.md), [0061](decisions/0061-a-record-reviewer-may-be-a-fresh-session-when-no-session-apart-exists.md)). The person may still accept or overrule any record, and is asked only where a record changes who may accept records, or where no session apart can be found.
- **Merges.** A change merges when every check is green and a session apart from its author has reviewed it with no blocker ([decision 0052](decisions/0052-the-agents-building-dodona-own-it.md)).
- **How work flows.** Kanban: there are no calendar deadlines for the work. Work is taken in dependency order, each agent keeps a small number of pull requests open, and the agents coordinate in [issue 165](https://github.com/sloik/dodona/issues/165). The one time limit in the project is a product rule: a deferred criterion can carry a limit counted from delivery, which dodona reports as `overdue` when it passes.

## Built with itself

No implementation language is chosen. dodona's own intents, decisions and formal specification are the source of truth; a kernel is a derived artifact that must conform to them, and can be replaced by another that also conforms.

```mermaid
flowchart LR
    S0["<b>0</b> design<br/>and models"] --> S1["<b>1</b> conformance kit"] --> S2["<b>2</b> seed kernel"] --> S3["<b>3</b> seed checks<br/>dodona"] --> S4["<b>4</b> seed builds<br/>its successor"] --> S5["<b>5</b> second,<br/>independent kernel"]
    classDef done fill:#d9f2e3,stroke:#2e8555,color:#123
    classDef now fill:#fff3cd,stroke:#b8860b,color:#332
    class S0,S1 done
    class S2,S3,S5 now
```

Where each stage stands is in the [roadmap](#roadmap-where-we-are) above. The project is between stages. A first seed in Rust and a second in JavaScript pass the same kit. The second was written without sight of the first, from the documents alone. Run on dodona's own repository, the seed reports honestly that nothing is delivered yet. A kernel checking itself adds no trust in itself; that is what the second kernel is for, and the two are compared on every change.

What makes a second opinion worth having is a fresh context: an author or a checker that has not seen the work it is judged against, and so cannot lean on it. That is what dodona asks for and grades. A different make of model is not required. Whether to use one is the user's choice, where it raises the odds of catching a shared blind spot. Here, the kit and both kernels were written by the same make of model, each kernel by an agent that never saw the other; the first kernel was begun by a different make. One exception is recorded: while the kernels' hosts were reworked (decision 0033), a scratch folder shared by mistake showed the first kernel's author, after it had written its host, a list of the second kernel's planted defects that quotes lines of that kernel's host code. Two planted defects it added afterwards resemble entries in that list. Each author now has a folder of its own.

## Where to go next

| If you want | Read |
|---|---|
| To try it on a small project of your own | [docs/first-run.md](docs/first-run.md) |
| To check code against its TLA+ model | [docs/replaying-a-model.md](docs/replaying-a-model.md) |
| The design | [ARCHITECTURE.md](ARCHITECTURE.md) |
| The terms and rules, precisely | [MODEL.md](MODEL.md) |
| What dodona is meant to do, as a roadmap | [intents/](intents/README.md) |
| Why it is designed this way | [decisions/](decisions/README.md) |
| What has actually been checked | [spec/CLAIMS.md](spec/CLAIMS.md) |
| The project in numbers, and which of them may only go up | [docs/metrics.md](docs/metrics.md) |
| How providers talk to the kernel | [protocol/](protocol/README.md), [writing a provider](docs/writing-a-provider.md) |
| How a project is configured | [docs/configuration.md](docs/configuration.md) |
| What a correct kernel must do | [conformance/](conformance/README.md) |
| The two kernels | [kernel/](kernel/README.md), [kernel2/](kernel2/README.md) |
| The first real provider, and how its results reach a status | [providers/tlc/](providers/tlc/provider.py), [decision 0026](decisions/0026-the-first-host-and-status-are-stage-0-helpers.md) |
| What reviewers found wrong | [docs/reviews/](docs/reviews/2026-11-18-rewritten-models.md) |
| To take part | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Rules for agents working here | [AGENTS.md](AGENTS.md) |

## Licence

[MIT](LICENSE)
