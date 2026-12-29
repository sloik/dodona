# Check code against its model

You have a model in TLA+ that TLC has checked, and a program that should do what the model says. This page leads to a check that ties the two: it goes the ways that the model has, does each step with the program, and compares what the program holds with what the model says, at the start and after every step. The example is a door with a lock.

It takes the page [a first run](first-run.md) for granted and doesn't explain the report again. Why the check works like this is in [decision 0106](../decisions/0106-a-provider-replays-a-models-steps-on-the-code.md).

## What you need

- What [a first run](first-run.md#what-you-need) asks for, and an empty folder with a copy of dodona in it.
- A program that Node can load without any package from npm.
- Java and TLC 1.7.4, the `tla2tools.jar` of [its release](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4). You need them once for each change of the model, and not for the check itself.

## 1. Take the example

```console
$ cp -r dodona/examples/replay door
$ cd door
$ mkdir out
$ mkdir providers
$ cp -r ../dodona/providers/replay providers
$ cp -r ../dodona/providers/intents providers
```

There is a model and a program, and nothing ties them yet:

| File | What it is |
|---|---|
| [formal/Door.tla](../examples/replay/formal/Door.tla), [formal/Door.cfg](../examples/replay/formal/Door.cfg) | The model. Its variables are `open` and `locked`, and its actions are `Open`, `Close`, `Lock` and `Unlock` |
| [door.js](../examples/replay/door.js) | The program: a class with the calls `push`, `pull` and `turnKey` |
| [dodona.toml](../examples/replay/dodona.toml) | Which provider reads which files. The binding `replays` holds the model, the program and all that you write below |
| [intents/0001-door.md](../examples/replay/intents/0001-door.md) | The goal. It asks for the check `door.replay.json*` |

## 2. Write down the model's steps

TLC can write every state and every step of a model into a file. The first command below does that and keeps what TLC prints, and the last one makes a list of both:

```text
cd formal
java -cp tla2tools.jar tlc2.TLC -workers 1 -metadir ../out -dump dot,actionlabels ../out/Door.dot -config Door.cfg Door.tla > ../out/Door.txt
cd ..
python3 providers/replay/steps_from_tlc.py --dump out/Door.dot --log out/Door.txt --model formal/Door.tla --config formal/Door.cfg --out formal/Door.steps.json
```

It says `formal/Door.steps.json: 3 states, 4 steps`, and this is the list. You can go on without TLC and copy it from here:

```json formal/Door.steps.json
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

Name each file of the model with a `--model` of its own. The program compares them with the files that TLC says it read. It makes a list only from a complete run without an error, and only if the dump holds as many states and steps as TLC counted. Commit the list with the model. The same model gives the same list on every machine, so anybody can make it again and compare.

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

This file is called the **mapping**. It exports:

- `start(state)`: starts the program in the model's first state and gives back whatever stands for this run. All ways are gone in one process, so it also has to undo what a module keeps for itself.
- `actions`: a function `(run, before, after)` for each action of the model, and for nothing else. `before` and `after` are the model's states around this step. Where the model leaves open what an action does, such as whether a message arrives, `after` says how it ends this time, and the function has to see to it that the program goes that way.
- `seen(run)`: what the program holds now, for each variable that is compared.
- `stop(run)`, if you need it: called at the end of each way.

Each of them may be `async`. The mapping shows what the program holds and compares nothing. The comparison is made in another process, where no code of yours runs. Values are written like this, in both directions:

| In the model | In the mapping |
|---|---|
| `7`, `"text"`, `TRUE` | `7`, `'text'`, `true` |
| a set `{1, 2}` | `new Set([1, 2])` |
| a sequence `<<1, 2>>` | `[1, 2]` |
| a record `[on \|-> TRUE]` | `{ on: true }` |
| a function `(1 :> 5 @@ 3 :> 6)` | `new Map([[1, 5], [3, 6]])` |
| a model value `red` | `Symbol.for('red')` |

If `seen` gives back anything else, such as a promise, `undefined` or an object of a class, the check stops there and says so.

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

This file is the check, and the check has its name. `compared` and `not_compared` together name each variable of the model once. One that the program can't show stands in `not_compared` with a reason, such as `{"clock": "the program asks the operating system for the time"}`.

`length` asks for every way of up to four steps. What passes then is `bounded`. The number of ways grows fast with the length, and a check goes 10,000 at most. In its place you can name the ways yourself, with `"schedules": [["Open", "Close"], ["Lock", "Unlock"]]`. That is a sample, as a test is.

```json door.replay.defects.json
[
 {"name": "the key never turns back", "file": "door.js", "find": "this.locked = !this.locked", "replace": "this.locked = true"}
]
```

That is a mistake which the check has to notice, planted in a copy. It has to be one in the program. A mistake in the model or in the mapping is refused.

## 5. Ask

```console
$ python3 -m pip install -q --target out/python --require-hashes -r ../dodona/.github/schema-validator.txt
$ python3 ../dodona/tools/use.py site
$ git init -q -b main
$ git add -A
$ git commit -q -m "A door, its model, and what ties them"
$ python3 ../dodona/tools/use.py run
```

Both checks passed, and the evidence is `bounded`. The line that begins with `compares` names the files on each side and the ones between them. Whoever agrees to the goal should read those, the mapping above all: that it calls the right things is its author's word. The goal is still a `draft`, because nobody has agreed to it. That goes as in [step 5 of a first run](first-run.md#5-agree-to-the-goal).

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
```

The file that the report names for `door.replay.json` holds this line, with the first difference and the way that leads to it:

```text
the clean copy: after step 2 of 4, Close
```

The planted mistake has no answer this time. `clean-copy-differs` says that the program was wrong before anything was planted, so nobody can tell what noticed what.

```console
$ git restore door.js
```

## 7. Give the model the step that is missing

Plant another mistake, a door that opens although it is locked:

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
```

Nobody noticed it. The model says that a locked door can't be opened, and it has no step for somebody who tries. So no way through it ever pushes a locked door. **A replay sees only what the model has a step for.** Give the model that step, one that changes nothing:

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

Now the list belongs to another model. If you ask at once, the check has no verdict and says `steps-of-another-model`. So make the list again as in step 2. It has one step more:

```diff
--- a/formal/Door.steps.json
+++ b/formal/Door.steps.json
@@ -1,7 +1,7 @@
 {
  "made_from": [
   {"path": "formal/Door.cfg", "identity": "sha256:14fbccfb7d515958752b05110acac2e0ebd088eab639c58fc2ec90588aea4e20"},
-  {"path": "formal/Door.tla", "identity": "sha256:afce32fca9b36165627bca8b6a0bdeb6b96d412d164c10babcae6cef7baf2cee"}
+  {"path": "formal/Door.tla", "identity": "sha256:4ca66fc47b40cc2bdd15b5a03ebf08a00ce7b044142def8454bc4bf3f19ab0ce"}
  ],
  "variables": ["locked", "open"],
  "first": [0],
@@ -14,6 +14,7 @@
  "next": [
   [0, "Lock", 1],
   [0, "Open", 2],
+  [1, "Push", 1],
   [1, "Unlock", 0],
   [2, "Close", 0]
  ]
```

And the mapping needs the new action. Somebody pushes, as before:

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
```

## Your own project

- **The files.** `match` has to take the model, the list, the mapping, the description, the planted mistakes and every file that the program loads. A check gets only these files. Those that have no other part are the program, and every check of the binding runs again when one of them changes. So give two programs a binding each.
- **More than one check.** Each file that ends in `.replay.json` is one. Two of them may share a list or a mapping.
- **A model with `CONSTRAINT`.** TLC counts what lies outside, and doesn't write it down. The list says in `left_out` how much that is. A program that leaves the constraint is told as different, although the model may allow it.
- **A model with `SYMMETRY` or `VIEW`.** It is refused, because TLC then leaves out states that a way needs. Use a configuration without them.
- **Several next states for one action.** If the program does another step of the same name than the way asks for, the check says `another-step-of-the-model` and gives no verdict. The program may be right. The mapping has to steer it by `after`.
- **No verdict.** Whatever else ends a check without a verdict has a name in the report. [The table of reasons](writing-a-provider.md#reason-and-rejected-codes) says what each means.

## What this does not show

- **That the model asks for the right thing.** This page's own model didn't at first.
- **Ways that the model doesn't have, and longer ones.** Nor does it show what the program does when nobody asks it to.
- **When something happens.** A way is an order of steps and has no clock. That an answer comes within a second needs a test of its own.
- **That the list is TLC's.** The check knows the files it was made from and takes the rest on trust. Whoever can change the list can take a step out. Make it again and compare.
- **That the mapping is honest.** One that works out the model's answer by itself, and never calls the program, passes. The planted mistakes show that it looks. And a program that is written to deceive can do so, since it runs in the same process as the mapping.
