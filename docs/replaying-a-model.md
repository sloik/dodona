# Check code against its model

You have a model in TLA+ that TLC has checked, and a program that should do what the model says. This page leads to a check that ties the two. It goes the ways that the model has, does each step with the program, and compares what the program holds with what the model says, at the start and after every step. The example is a door with a lock.

The page takes [a first run](first-run.md) for granted and doesn't explain the report again. Why the check works like this is in [decision 0106](../decisions/0106-a-provider-replays-a-models-steps-on-the-code.md).

## What you need

- What [a first run](first-run.md#what-you-need) asks for, and an empty folder with a copy of dodona in it.
- For your own model, Java and TLC 1.7.4: the `tla2tools.jar` of [its release](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4). You need them once for each change of the model, and never for the check itself. The example brings what TLC wrote.
- For your own program, Node must be able to load it without any package from npm.

## 1. Take the example

```console
$ cp -r dodona/examples/replay door
$ cd door
$ mkdir providers
$ cp -r ../dodona/providers/replay providers
$ cp -r ../dodona/providers/intents providers
```

There is a model and a program, and nothing ties them yet:

| File | What it is |
|---|---|
| [formal/Door.tla](../examples/replay/formal/Door.tla), [formal/Door.cfg](../examples/replay/formal/Door.cfg) | The model. Its variables are `open` and `locked`, and its actions are `Open`, `Close`, `Lock` and `Unlock` |
| [tlc/](../examples/replay/tlc) | What TLC wrote when it checked the model, and once more for a change that you make in step 7 |
| [door.js](../examples/replay/door.js) | The program: a class with the calls `push`, `pull` and `turnKey` |
| [dodona.toml](../examples/replay/dodona.toml) | Which provider reads which files. The binding `replays` holds the model, the program and all that you write below |
| [intents/0001-door.md](../examples/replay/intents/0001-door.md) | The goal. It asks for the check `door.replay.json*` |

## 2. Write down the model's steps

TLC can write every state and every step of a model into a file. This is how, with the place where you keep `tla2tools.jar` in the third line:

```text
mkdir out
cd formal
java -cp tla2tools.jar tlc2.TLC -workers 1 -metadir ../out -dump dot,actionlabels ../out/Door.dot -config Door.cfg Door.tla > ../out/Door.txt
cd ..
```

`out/Door.dot` then holds the states and the steps, and `out/Door.txt` what TLC printed. The example brings both files in `tlc`, so you can go on without TLC. For your own model, name the two in `out` instead. The provider has a program that makes a list of them:

```console
$ python3 providers/replay/steps_from_tlc.py --dump tlc/Door.dot --log tlc/Door.txt --model formal/Door.tla --config formal/Door.cfg --out formal/Door.steps.json
formal/Door.steps.json: 3 states, 4 steps
```

```text formal/Door.steps.json
{
 "made_from": [
  {"path": "formal/Door.cfg", "identity": "sha256:14fbccfb7d515958752b05110acac2e0ebd088eab639c58fc2ec90588aea4e20"},
  {"path": "formal/Door.tla", "identity": "sha256:afce32fca9b36165627bca8b6a0bdeb6b96d412d164c10babcae6cef7baf2cee"}
 ],
 "variables": ["locked", "open"],
 "first": [0],
 "left_out": 0,
 "states": [
  [false, false],
  [true, false],
  [false, true]
 ],
 "next": [
  [0, "Lock", 1],
  [0, "Open", 2],
  [1, "Unlock", 0],
  [2, "Close", 0]
 ]
}
```

The model has three states, numbered from 0. The door is closed and unlocked in the first one, and `[0, "Lock", 1]` leads from there to the locked door.

The program makes a list only from a complete run without an error, and only if the dump holds as many states and steps as TLC counted. Only a model with a constraint is [different](#your-own-project). Name each file of the model with a `--model` of its own. The program compares them with the files that TLC says it read. It can't see which configuration TLC took, or whether you have changed a file since. So run it right after TLC. Commit the list with the model: the same model gives the same list on every machine, so anybody can make it again and compare.

## 3. Tie the model's words to the program

```js door.mapping.js
'use strict';
// Which call of the door each action of formal/Door.tla is, and what the door shows of the model's variables.
const { Door } = require('./door.js');

exports.start = () => new Door();
exports.actions = {
  Open: (door) => door.push(),
  Close: (door) => door.pull(),
  Lock: (door) => door.turnKey(),
  Unlock: (door) => door.turnKey(),
};
exports.seen = (door) => ({ open: door.open, locked: door.locked });
```

This file is the **mapping**. It exports:

- `start(state)`: starts the program in a first state of the model and gives back whatever stands for this run. All ways are gone in one process, so it also has to undo what a module keeps for itself.
- `actions`: a function `(run, before, after)` for each action in the list, and for nothing else unless [the description says so](#your-own-project). `before` and `after` are the model's states around this step.
- `seen(run)`: what the program holds now, for each variable that is compared.
- `stop(run)`, if you need it: called at the end of each way.

Each of them may be `async`. The mapping only calls the program and shows what it holds. The comparison is made in another process, where no code of yours runs. Values look like this, in `state`, `before` and `after` as well as in what `seen` gives back:

| In the model | In the mapping |
|---|---|
| `7`, `"text"`, `TRUE` | `7`, `'text'`, `true` |
| a set `{1, 2}` | `new Set([1, 2])` |
| a sequence `<<1, 2>>` | `[1, 2]` |
| a record `[on \|-> TRUE]` | `{ on: true }` |
| a function `(1 :> 5 @@ 3 :> 6)` | `new Map([[1, 5], [3, 6]])` |
| a model value `red` | `Symbol.for('red')` |

If `seen` gives back anything else, such as `undefined`, a promise inside its object or an object of a class, the check stops there and says so.

A number has to be whole and at most 9007199254740991 away from 0. JavaScript takes a larger one for another number, so a list of steps that holds one is refused, whether you compare that variable or not. TLC never writes one, because it counts with 32 bits.

## 4. Say what to replay

```json door.replay.json
{
 "steps": "formal/Door.steps.json",
 "mapping": "door.mapping.js",
 "compared": ["locked", "open"],
 "not_compared": {},
 "length": 4
}
```

This file is the check, and the check has its name. `compared` and `not_compared` together name each variable of the model once. One that the program can't show stands in `not_compared` with the reason, such as `{"clock": "the program asks the operating system for the time"}`.

`length` asks for every way of up to four steps, and a pass is then `bounded`. The number of ways grows fast with the length, and a check goes 10,000 at most. You can also name the ways yourself, with `"schedules": [["Open", "Close"], ["Lock", "Unlock"]]` in the place of `length`. Then a pass is a sample, as it is with a test.

```json door.replay.defects.json
[
 {"name": "the key never turns back", "file": "door.js", "find": "this.locked = !this.locked", "replace": "this.locked = true"}
]
```

This is a mistake that the check has to notice, planted in a copy of the program. The example's `policy.toml` asks for at least one. A mistake planted in the model or in the mapping is refused.

## 5. Ask

```console
$ python3 -m pip install -q --target out/python --require-hashes -r ../dodona/.github/schema-validator.txt
$ python3 ../dodona/tools/use.py site
out/site.json names the providers dodona.intent.markdown, dodona.replay, the tools node … and the reference line main
$ git init -q -b main
$ git add -A
$ git commit -q -m "A door, its model, and what ties them"
$ python3 ../dodona/tools/use.py run
project unknown
intent 0001 draft
  evidence: bounded (criterion 1, check door.replay.json, conformance: trace-replay against formal/Door.cfg, formal/Door.steps.json, formal/Door.tla), separation: self (confirm-baseline), 0 of 3 acts apart or better
  no confirmation counts for this intent and its checks as they are now: sha256:73670101f29bb9b27faf6bb086f5cba3dd22638e3ee20528569599997a08be8f
check door.replay.json passed
  compares door.js with its specification in formal/Door.cfg, formal/Door.steps.json, formal/Door.tla, through door.mapping.js, door.replay.json
check door.replay.json::defect:the key never turns back passed
isolation of the runs, by their executors' own word: best-effort for 2 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding replays takes for granted, its provider says: "the Node runtime runs the code and the comparison correctly", "the list of a model's steps is what the model checker gave for the files that the list names", "the mapping calls the code as each action of the model says, and shows what the code holds", "the model asks for what the project's goals ask for"
ran 2 of 2 checks: 2 passed
policy the same as on refs/heads/main
```

Both checks passed, and the evidence is `bounded`. Behind that word stand the criterion it belongs to, the check that earned it, the method, and the files of the specification. The line that begins with `compares` names the files on both sides and the ones between them. Whoever agrees to the goal should read those, and the mapping above all: that it calls the right things is only its author's word. The goal is still a `draft`, because nobody has agreed to it yet. That goes as in [step 5 of a first run](first-run.md#5-agree-to-the-goal). Until then the project is `unknown`, and the command ends with status 2.

## 6. Break the program

Take a line out of `door.js`, so that the door doesn't close any more:

```diff
--- a/door.js
+++ b/door.js
@@ -13,3 +13,2 @@
   pull() {
-    this.open = false;
   }
```

```console
$ python3 ../dodona/tools/use.py run
project failed
intent 0001 draft, not shown: criterion 1
  evidence: none, separation: self (confirm-baseline), 0 of 3 acts apart or better
  no confirmation counts for this intent and its checks as they are now: sha256:73670101f29bb9b27faf6bb086f5cba3dd22638e3ee20528569599997a08be8f
check door.replay.json failed
  compares door.js with its specification in formal/Door.cfg, formal/Door.steps.json, formal/Door.tla, through door.mapping.js, door.replay.json
  what it printed is in out/pinned-runs/r1-…/captured.txt
check door.replay.json::defect:the key never turns back unknown (error). Its provider says: clean-copy-differs
isolation of the runs, by their executors' own word: best-effort for 1 check
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding replays takes for granted, its provider says: "the Node runtime runs the code and the comparison correctly", "the list of a model's steps is what the model checker gave for the files that the list names", "the mapping calls the code as each action of the model says, and shows what the code holds", "the model asks for what the project's goals ask for"
ran 2 of 2 checks: 1 failed, 1 error
  door.replay.json::defect:the key never turns back ended as error. Its provider says: clean-copy-differs
  what it printed is in out/pinned-runs/r1-…/captured.txt
policy the same as on refs/heads/main
```

The first of the two files that the report names holds this:

```text out/pinned-runs/r1-…/captured.txt
dodona-replay: {"sampled":false,"clean":{"outcome":"different","after":2,"way":["Open","Close","Lock","Unlock"],"variables":[{"variable":"open","model":"FALSE","code":"TRUE"}],"differs_after":[2,3,4],"ways":4,"steps":16,"model_steps":4,"model_steps_replayed":4,"left_out":0,"ways_cut_off":4}}
the clean copy: after step 2 of 4, Close, the model says open = FALSE and the code shows TRUE. The way: Open, Close, Lock, Unlock
```

The first line is for the provider. The second one gives the first difference and the way it was found on. The planted mistake has no verdict this time: `clean-copy-differs` says that the program was wrong before anything was planted.

```console
$ git restore door.js
```

## 7. Give the model the step that is missing

Plant another mistake, a door that opens although it's locked:

```diff
--- a/door.replay.defects.json
+++ b/door.replay.defects.json
@@ -1,3 +1,4 @@
 [
- {"name": "the key never turns back", "file": "door.js", "find": "this.locked = !this.locked", "replace": "this.locked = true"}
+ {"name": "the key never turns back", "file": "door.js", "find": "this.locked = !this.locked", "replace": "this.locked = true"},
+ {"name": "a locked door opens", "file": "door.js", "find": "if (!this.locked) this.open = true;", "replace": "this.open = true;"}
 ]
```

```console
$ python3 ../dodona/tools/use.py run
project failed
intent 0001 draft, not shown: criterion 1
  evidence: none, separation: self (confirm-baseline), 0 of 4 acts apart or better
  no confirmation counts for this intent and its checks as they are now: sha256:73a914357aaa286257c7c9ba2c61de2e1e55c9acfabfd82d98573291cc68ad7d
check door.replay.json passed
  compares door.js with its specification in formal/Door.cfg, formal/Door.steps.json, formal/Door.tla, through door.mapping.js, door.replay.json
  it does not count: a check with a mistake planted for it has not passed
check door.replay.json::defect:a locked door opens failed
  what it printed is in out/pinned-runs/r1-…/captured.txt
check door.replay.json::defect:the key never turns back passed
isolation of the runs, by their executors' own word: best-effort for 3 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding replays takes for granted, its provider says: "the Node runtime runs the code and the comparison correctly", "the list of a model's steps is what the model checker gave for the files that the list names", "the mapping calls the code as each action of the model says, and shows what the code holds", "the model asks for what the project's goals ask for"
ran 3 of 3 checks: 2 passed, 1 failed
policy the same as on refs/heads/main
```

The check didn't notice it. The model says that a locked door can't be opened, but it has no step for somebody who tries. So no way pushes a locked door. **A replay sees only what the model has a step for.** Give the model that step. It changes nothing:

```diff
--- a/formal/Door.tla
+++ b/formal/Door.tla
@@ -8,6 +8,7 @@
 Close  == open /\ open' = FALSE /\ UNCHANGED locked
 Lock   == ~open /\ ~locked /\ locked' = TRUE /\ UNCHANGED open
 Unlock == locked /\ locked' = FALSE /\ UNCHANGED open
+Push   == locked /\ UNCHANGED <<open, locked>>

-Next == Open \/ Close \/ Lock \/ Unlock
+Next == Open \/ Close \/ Lock \/ Unlock \/ Push

 Spec == Init /\ [][Next]_<<open, locked>>
```

The list was made from the old model, so a check would now have no verdict and say `steps-of-another-model`. Run TLC again and make the list anew. For the example, what TLC wrote is in `tlc` too:

```console
$ python3 providers/replay/steps_from_tlc.py --dump tlc/DoorWithPush.dot --log tlc/DoorWithPush.txt --model formal/Door.tla --config formal/Door.cfg --out formal/Door.steps.json
formal/Door.steps.json: 3 states, 5 steps
```

The mapping needs the new action. Somebody pushes, as before:

```diff
--- a/door.mapping.js
+++ b/door.mapping.js
@@ -9,4 +9,5 @@
   Close: (door) => door.pull(),
   Lock: (door) => door.turnKey(),
   Unlock: (door) => door.turnKey(),
+  Push: (door) => door.push(),
 };
```

```console
$ python3 ../dodona/tools/use.py run
project unknown
intent 0001 draft
  evidence: bounded (criterion 1, check door.replay.json, conformance: trace-replay against formal/Door.cfg, formal/Door.steps.json, formal/Door.tla), separation: self (confirm-baseline), 0 of 4 acts apart or better
  no confirmation counts for this intent and its checks as they are now: sha256:73a914357aaa286257c7c9ba2c61de2e1e55c9acfabfd82d98573291cc68ad7d
check door.replay.json passed
  compares door.js with its specification in formal/Door.cfg, formal/Door.steps.json, formal/Door.tla, through door.mapping.js, door.replay.json
check door.replay.json::defect:a locked door opens passed
check door.replay.json::defect:the key never turns back passed
isolation of the runs, by their executors' own word: best-effort for 3 checks
binding intents takes for granted, its provider says: "the intent files are read as the repository holds them"
binding replays takes for granted, its provider says: "the Node runtime runs the code and the comparison correctly", "the list of a model's steps is what the model checker gave for the files that the list names", "the mapping calls the code as each action of the model says, and shows what the code holds", "the model asks for what the project's goals ask for"
ran 3 of 3 checks: 3 passed
policy the same as on refs/heads/main
```

Now both mistakes are noticed.

## Your own project

- **The files.** Take the example's `dodona.toml`, `policy.toml`, `.gitignore`, `.gitattributes` and goal, and put your own names into `match` and into the goal's `checks`. `match` has to take the model, the list, the mapping, the description, the planted mistakes and every file that the program loads. A check gets only these files. Whatever has no other part in a replay counts as the program, and all checks of the binding run again when one of those files changes. So give two programs a binding each.
- **Several checks.** Each file that ends in `.replay.json` is one. They may share a list or a mapping. If a mapping has an action that one of the lists lacks, the description with that list names it, with the reason: `"not_replayed": {"Refund": "refund.replay.json replays it"}`.
- **A large model.** If its list has far more steps than a replay reaches, make several small lists, each from a configuration of its own. `model_steps` and `model_steps_replayed`, which the run prints, say how many there are and how many were replayed.
- **An action with a parameter.** `Pay(order)` stands in the list as `Pay`, once for each two states that it leads between. `before` and `after` show which order it is, and the mapping has to call the program for that one. If they don't show it, paying either one does the same in the model, and the mapping may take any of them. It's the same with an action that can end in several ways. If the first difference is that the program did another step of that name, the check has no verdict and says `another-step-of-the-model`, because the program may be right. If the choice shows only later, in a variable that you don't compare, the check fails. So let the mapping lead the program at the step where the choice is made. And compare whatever shows which choice it was. If you don't, a wrong answer can look like the right one after another choice, and a planted mistake that should be noticed gets no verdict.
- **A model that comes to an end.** TLC calls a state without a next step a deadlock and stops with an error. If your model may end, put `CHECK_DEADLOCK FALSE` into its configuration.
- **A model with a constraint** (`CONSTRAINT` or `ACTION_CONSTRAINT`). TLC counts what lies outside and doesn't write it down. The list says in `left_out` how much that is. A step that is missing for another reason counts there too, and nobody can tell the two apart. A program that goes there is told as different, although the model may allow it.
- **A model with `SYMMETRY` or `VIEW`.** The program that makes the list refuses it, because TLC then leaves states out that a way needs. Take a configuration without them.
- **Time.** A check has two minutes for all its ways. If that isn't enough, lower `length`.
- **Hundreds of files on Windows.** The names of all files of the binding stand on one command line, and there a line holds at most 32,767 characters. If they don't fit, the run doesn't start, and its `captured.txt` says that something is too long. Then let `match` take fewer files.
- **No verdict.** The report gives the reason, and [the table of reasons](writing-a-provider.md#reason-and-rejected-codes) says what each one means.

## What this does not show

- **That the model asks for the right thing.** The model on this page didn't at first.
- **Ways that the model doesn't have, and longer ones.** Nor does it show what the program does when nobody asks it to.
- **When something happens.** A way is an order of steps and has no clock. That an answer comes within a second needs a test of its own.
- **That the list is TLC's.** The check compares the files that the list says it was made from, and takes the rest on trust. Whoever can change the list can take a step out. Make it again and compare.
- **That the mapping is honest.** One that works out the model's answer by itself and never calls the program passes. A planted mistake that is noticed shows that it looks, at that place. And a program that is written to deceive can do it, since it runs in the same process as the mapping.
