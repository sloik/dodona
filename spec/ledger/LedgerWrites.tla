----------------------------- MODULE LedgerWrites -----------------------------
\* One ledger file that two kernels append to, as protocol/ledger.md describes it. A kernel can die
\* between any two steps, a write can fail, and the power can go at any moment. The question is what
\* a reader makes of the file afterwards. Claim C18.
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
    Appends,    \* how many appends are begun in all, a stranger's included
    Deaths,     \* how often a kernel dies or the power goes
    Failures,   \* how often a write or a flush fails
    Looks,      \* how often somebody reads the ledger and remembers what counted
    Mutant      \* "none", or the planted defect

VARIABLES
    file,       \* the ledger: its whole lines, the append whose bytes stand behind the last line feed, and whether a whole line is spoiled
    since,      \* every state of the file since the last flush, which is what a power loss can leave
    lock,       \* who made the lock file, or that it was left behind
    step,       \* how far each kernel is with its append
    job,        \* what each kernel appends, and what it read before
    used,       \* how many appends, deaths, failures and looks there were
    told,       \* the appends whose caller heard that they are written
    wrote,      \* the appends whose line a kernel wrote to its end
    disturbed,  \* whether a kernel died, the power went, or an undoing failed
    cutOff,     \* whether a kernel died inside a line and nobody has written since
    seen        \* what counted when somebody looked

vars == <<file, since, lock, step, job, used, told, wrote, disturbed, cutOff, seen>>

Kernels == {"first", "second"}
Free == "free"
Left == "left behind"
NoGuard == Appends + 1
Ids == 1..Appends
Empty == [lines |-> <<>>, torn |-> 0, spoiled |-> FALSE]
NoJob == [id |-> 0, guard |-> NoGuard, after |-> 0, length |-> 0, glued |-> FALSE, healed |-> FALSE, failedBefore |-> FALSE, refused |-> "no"]
Last(f) == IF f.lines = <<>> THEN 0 ELSE f.lines[Len(f.lines)].id
LinesOf(f) == {f.lines[i] : i \in 1..Len(f.lines)}

\* What a reader says of the file (protocol/ledger.md, "Reading").
Chained(f) == \A i \in 1..Len(f.lines): f.lines[i].after = IF i = 1 THEN 0 ELSE f.lines[i - 1].id
Says ==
    [corrupt |-> file.spoiled \/ ~Chained(file),
     torn    |-> file.torn # 0 /\ Mutant # "hide-the-torn-end",
     counts  |-> {l.id : l \in {m \in LinesOf(file) : m.by = "kernel" \/ Mutant = "count-a-stranger"}}
                 \cup (IF Mutant = "count-the-torn-entry" /\ file.torn # 0 THEN {file.torn} ELSE {})]

Init ==
    /\ file = Empty
    /\ since = {Empty}
    /\ lock = Free
    /\ step = [k \in Kernels |-> "idle"]
    /\ job = [k \in Kernels |-> NoJob]
    /\ used = [appends |-> 0, deaths |-> 0, failures |-> 0, looks |-> 0]
    /\ told = {}
    /\ wrote = {}
    /\ disturbed = FALSE
    /\ cutOff = FALSE
    /\ seen = {}

Becomes(f) == file' = f /\ since' = since \cup {f}
Goes(k, to) == step' = [step EXCEPT ![k] = to]
Reads(j) == [j EXCEPT !.after = Last(file), !.length = Len(file.lines)]

\* A caller asks for an append. It may look at the ledger first and name the last entry it saw.
Ask(k) ==
    /\ step[k] = "idle"
    /\ used.appends < Appends
    /\ \E guard \in {NoGuard, Last(file)}:
           job' = [job EXCEPT ![k] = Reads([NoJob EXCEPT !.id = used.appends + 1, !.guard = guard])]
    /\ used' = [used EXCEPT !.appends = @ + 1]
    /\ Goes(k, "wants")
    /\ UNCHANGED <<file, since, lock, told, wrote, disturbed, cutOff, seen>>

Take(k) ==
    /\ step[k] = "wants"
    /\ lock = Free \/ Mutant = "no-lock"
    /\ lock' = k
    /\ Goes(k, "holds")
    /\ UNCHANGED <<file, since, job, used, told, wrote, disturbed, cutOff, seen>>

Refusal(k) ==
    IF file.spoiled THEN "corrupt"
    ELSE IF Mutant = "never-heal" /\ file.torn # 0 THEN "torn"
    ELSE IF Mutant = "give-up-after-a-failure" /\ used.failures > 0 THEN "changed"
    ELSE IF job[k].guard = NoGuard \/ Mutant = "ignore-the-guard" THEN "no"
    ELSE IF job[k].guard # Last(file) THEN "changed"
    ELSE IF file.torn # 0 THEN "torn"
    ELSE "no"

Read(k) ==
    /\ step[k] = "holds"
    /\ LET new == IF Mutant = "read-before-lock" THEN job[k] ELSE Reads(job[k])
       IN job' = [job EXCEPT ![k] = [new EXCEPT !.refused = Refusal(k), !.failedBefore = used.failures > 0]]
    /\ Goes(k, IF Refusal(k) # "no" THEN "leaves" ELSE IF file.torn # 0 /\ Mutant # "append-behind-torn" THEN "cuts" ELSE "writes")
    /\ UNCHANGED <<file, since, lock, used, told, wrote, disturbed, cutOff, seen>>

CutTorn(k) ==
    /\ step[k] = "cuts"
    /\ Becomes([file EXCEPT !.torn = 0])
    /\ job' = [job EXCEPT ![k].healed = TRUE]
    /\ cutOff' = FALSE
    /\ Goes(k, "writes")
    /\ UNCHANGED <<lock, used, told, wrote, disturbed, seen>>

WritePart(k) ==
    /\ step[k] = "writes"
    /\ job' = [job EXCEPT ![k].glued = file.torn # 0]
    /\ Becomes([file EXCEPT !.torn = job[k].id])
    /\ cutOff' = FALSE
    /\ Goes(k, "half")
    /\ UNCHANGED <<lock, used, told, wrote, disturbed, seen>>

\* The rest of the line and its line feed. Behind torn bytes that nobody cut off, the line is whole and wrong.
WriteRest(k) ==
    /\ step[k] = "half"
    /\ Becomes(IF job[k].glued THEN [file EXCEPT !.torn = 0, !.spoiled = TRUE]
               ELSE [file EXCEPT !.torn = 0, !.lines = Append(@, [id |-> job[k].id, after |-> job[k].after, by |-> "kernel"])])
    /\ wrote' = wrote \cup {job[k].id}
    /\ Goes(k, "whole")
    /\ UNCHANGED <<lock, job, used, told, disturbed, cutOff, seen>>

Flush(k) ==
    /\ step[k] = "whole"
    /\ since' = {file}
    /\ Goes(k, "safe")
    /\ UNCHANGED <<file, lock, job, used, told, wrote, disturbed, cutOff, seen>>

\* The disk is full, or the flush fails. The kernel cuts the file back to what it found.
Fail(k) ==
    /\ step[k] \in {"half", "whole"}
    /\ used.failures < Failures
    /\ used' = [used EXCEPT !.failures = @ + 1]
    /\ Goes(k, IF Mutant = "leave-the-piece" THEN "leaves" ELSE IF Mutant = "tell-a-failure" THEN "safe" ELSE "undoes")
    /\ UNCHANGED <<file, since, lock, job, told, wrote, disturbed, cutOff, seen>>

Undo(k) ==
    /\ step[k] = "undoes"
    /\ Becomes([file EXCEPT !.torn = 0, !.lines = SubSeq(@, 1, IF Mutant = "undo-too-much" /\ job[k].length > 0 THEN job[k].length - 1 ELSE job[k].length)])
    /\ Goes(k, "undone")
    /\ UNCHANGED <<lock, job, used, told, wrote, disturbed, cutOff, seen>>

FlushUndo(k) ==
    /\ step[k] = "undone"
    /\ since' = {file}
    /\ Goes(k, "leaves")
    /\ UNCHANGED <<file, lock, job, used, told, wrote, disturbed, cutOff, seen>>

UndoFails(k) ==
    /\ step[k] \in {"undoes", "undone"}
    /\ disturbed' = TRUE
    /\ Goes(k, "leaves")
    /\ UNCHANGED <<file, since, lock, job, used, told, wrote, cutOff, seen>>

Release(k) ==
    /\ step[k] \in {"safe", "leaves"}
    /\ lock' = IF lock = k THEN Free ELSE lock
    /\ Goes(k, IF step[k] = "safe" THEN "tells" ELSE "idle")
    /\ UNCHANGED <<file, since, job, used, told, wrote, disturbed, cutOff, seen>>

Tell(k) ==
    /\ step[k] = "tells" \/ (Mutant = "tell-before-flush" /\ step[k] = "whole")
    /\ ~(Mutant = "tell-only-one" /\ told # {})
    /\ told' = told \cup {job[k].id}
    /\ IF step[k] = "tells" THEN Goes(k, "idle") ELSE UNCHANGED step
    /\ UNCHANGED <<file, since, lock, job, used, wrote, disturbed, cutOff, seen>>

\* The process ends. Whatever it wrote stays, and so does its lock file.
Die(k) ==
    /\ step[k] # "idle"
    /\ used.deaths < Deaths
    /\ used' = [used EXCEPT !.deaths = @ + 1]
    /\ disturbed' = TRUE
    /\ cutOff' = (cutOff \/ step[k] = "half")
    /\ lock' = IF lock = k THEN Left ELSE lock
    /\ job' = [job EXCEPT ![k] = NoJob]
    /\ Goes(k, "idle")
    /\ UNCHANGED <<file, since, told, wrote, seen>>

\* The power goes. Of what was not flushed, any earlier state of the file can be left, and the lock file is there or not.
\* The assumption is that bytes reach the disk in order, so that an unfinished line is a beginning and never a middle.
PowerLoss ==
    /\ used.deaths < Deaths
    /\ used' = [used EXCEPT !.deaths = @ + 1]
    /\ \E left \in IF Mutant = "power-loss-keeps-all" THEN {file} ELSE IF Mutant = "disk-forgets-a-new-file" THEN since \cup {Empty} ELSE since:
          \E spoiled \in {left.spoiled} \cup (IF Mutant = "disk-keeps-a-later-piece" /\ Cardinality(since) > 1 THEN {TRUE} ELSE {}):
              /\ file' = [left EXCEPT !.spoiled = spoiled]
              /\ since' = {[left EXCEPT !.spoiled = spoiled]}
    /\ lock' \in {Free, IF lock = Free THEN Free ELSE Left}
    /\ step' = [k \in Kernels |-> "idle"]
    /\ job' = [k \in Kernels |-> NoJob]
    /\ disturbed' = TRUE
    /\ cutOff' = FALSE
    /\ UNCHANGED <<told, wrote, seen>>

\* Somebody removes a lock file that was left behind, or the system frees the lock of a dead process.
ClearLock ==
    /\ lock = Left \/ (Mutant = "clear-a-live-lock" /\ lock \in Kernels)
    /\ lock' = Free
    /\ UNCHANGED <<file, since, step, job, used, told, wrote, disturbed, cutOff, seen>>

\* Somebody who is no accepted kernel appends a well-formed entry, under a name of their own.
Stranger ==
    /\ used.appends < Appends
    /\ lock = Free
    /\ file.torn = 0
    /\ ~file.spoiled
    /\ used' = [used EXCEPT !.appends = @ + 1]
    /\ LET new == [file EXCEPT !.lines = Append(@, [id |-> used.appends + 1, after |-> Last(file), by |-> IF Mutant = "stranger-takes-the-name" THEN "kernel" ELSE "stranger"])]
       IN file' = new /\ since' = {new}
    /\ UNCHANGED <<lock, step, job, told, wrote, disturbed, cutOff, seen>>

\* Somebody asks for the status. A reader doesn't take the lock.
Look ==
    /\ used.looks < Looks
    /\ Mutant = "readers-wait-for-the-flush" => since = {file}
    /\ used' = [used EXCEPT !.looks = @ + 1]
    /\ seen' = seen \cup Says.counts
    /\ UNCHANGED <<file, since, lock, step, job, told, wrote, disturbed, cutOff>>

Next ==
    \/ \E k \in Kernels:
          \/ Ask(k) \/ Take(k) \/ Read(k) \/ CutTorn(k) \/ WritePart(k) \/ WriteRest(k) \/ Flush(k)
          \/ Fail(k) \/ Undo(k) \/ FlushUndo(k) \/ UndoFails(k) \/ Release(k) \/ Tell(k) \/ Die(k)
    \/ PowerLoss
    \/ ClearLock
    \/ Stranger
    \/ Look

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
TypeOK ==
    /\ file.torn \in 0..Appends
    /\ file.spoiled \in BOOLEAN
    /\ \A l \in LinesOf(file): l.id \in Ids /\ l.after \in 0..Appends /\ l.by \in {"kernel", "stranger"}
    /\ file \in since
    /\ lock \in Kernels \cup {Free, Left}
    /\ step \in [Kernels -> {"idle", "wants", "holds", "cuts", "writes", "half", "whole", "safe", "undoes", "undone", "leaves", "tells"}]
    /\ told \subseteq Ids
    /\ wrote \subseteq Ids
    /\ seen \subseteq Ids

\* Nothing that a caller was told is ever missing, whatever happened since.
ToldIsKept == told \subseteq Says.counts

\* No crash and no second writer makes a ledger that a reader has to refuse.
NeverCorrupt == ~Says.corrupt

\* Only what an accepted kernel wrote to its end counts.
OnlyWholeAndOwn == Says.counts \subseteq wrote

\* An entry that a dying kernel left unfinished is reported.
CutOffIsSaid == cutOff => Says.torn

\* An append that names the last entry is refused for torn bytes only if something went wrong before. A write that failed and was undone leaves none.
RefusedForAReason == \A k \in Kernels: job[k].refused = "torn" => disturbed

\* An append whose caller named the last entry stands directly behind that entry.
GuardIsKept == \A k \in Kernels: step[k] \in {"whole", "safe", "tells"} /\ job[k].guard # NoGuard => job[k].after = job[k].guard

\* Reachability: each of these must be violated.
NoTornEndHealed == \A k \in Kernels: ~(step[k] = "tells" /\ job[k].healed)
NoTwoTold == Cardinality(told) < 2
NoRefusalForAChange == \A k \in Kernels: ~(job[k].refused = "changed" /\ ~disturbed)
NoLineLostToThePower == used.failures > 0 \/ wrote \subseteq {l.id : l \in LinesOf(file)}
NoGuardedAppendAfterAFailure == \A k \in Kernels: ~(step[k] = "tells" /\ job[k].guard # NoGuard /\ job[k].failedBefore /\ ~disturbed)
\* A limit of the design: a reader can see an entry before it is flushed, and a power loss can take it.
NoSeenEntryLost == used.failures > 0 \/ seen \subseteq Says.counts
=============================================================================
