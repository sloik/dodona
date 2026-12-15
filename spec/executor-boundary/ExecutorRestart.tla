--------------------------- MODULE ExecutorRestart ----------------------------
EXTENDS Naturals, Sequences

CONSTANT Fault
VARIABLE state

Missing == "none"
Original == "key"
Replacement == "other-key"
Keys == {Original, Replacement}
Handle(key) == IF key = Original THEN "handle" ELSE "other-handle"
Handles == {Handle(Original), Handle(Replacement)}
Started(key) == \E i \in 1..Len(state.starts): state.starts[i] = key

Init ==
    state = [prepared |-> FALSE,
             key |-> Missing,
             reply |-> Missing,
             saved |-> Missing,
             starts |-> <<>>,
             completed |-> {},
             settled |-> Missing,
             online |-> TRUE,
             cut |-> Missing,
             recoveredBy |-> Missing]

Prepare ==
    /\ state.online
    /\ ~state.prepared
    /\ state' = [state EXCEPT !.prepared = TRUE, !.key = Original]

Submit ==
    LET key == IF Fault = "change-key" /\ state.cut = "before-save"
               THEN Replacement ELSE state.key
        repeatedStart == Fault = "duplicate-start" /\ state.cut = "before-save"
    IN /\ state.online
       /\ key \in Keys
       /\ state.reply = Missing
       /\ state.settled = Missing
       /\ (state.saved = Missing \/ (Fault = "resubmit-saved" /\ state.cut = "after-save" /\ state.recoveredBy = Missing))
       /\ state' = [state EXCEPT
                        !.reply = Handle(key),
                        !.starts = IF Started(key) /\ ~repeatedStart THEN @ ELSE Append(@, key),
                        !.recoveredBy = IF state.cut # Missing THEN "submit" ELSE @]

PersistReply ==
    /\ state.online
    /\ state.reply \in Handles
    /\ state.saved = Missing
    /\ state' = [state EXCEPT !.saved = state.reply]

Crash ==
    /\ state.online
    /\ state.prepared
    /\ state.settled = Missing
    /\ state.cut = Missing
    /\ state' = [state EXCEPT
                     !.online = FALSE,
                     !.cut = IF state.saved # Missing THEN "after-save"
                             ELSE IF Len(state.starts) > 0 THEN "before-save"
                             ELSE "before-accept",
                     !.reply = Missing,
                     !.key = IF Fault = "forget-submission" THEN Missing ELSE @,
                     !.saved = IF Fault = "forget-submission" THEN Missing ELSE @]

Restart ==
    /\ ~state.online
    /\ state' = [state EXCEPT !.online = TRUE]

Complete(key) ==
    /\ Started(key)
    /\ Handle(key) \notin state.completed
    /\ state' = [state EXCEPT !.completed = @ \cup {Handle(key)}]

\* Each "never-settle-" fault never settles after a restart at one cut, so the reach_ case for
\* that cut can find no completion. Each is a planted defect of that reachability case.
NeverSettles ==
    \/ Fault = "never-settle-before-accept" /\ state.cut = "before-accept"
    \/ Fault = "never-settle-before-save" /\ state.cut = "before-save"
    \/ Fault = "never-settle-after-save" /\ state.cut = "after-save"

Poll ==
    /\ ~NeverSettles
    /\ state.online
    /\ state.settled = Missing
    /\ state.saved \in state.completed
    /\ state' = [state EXCEPT
                     !.settled = state.saved,
                     !.recoveredBy = IF state.cut # Missing /\ @ = Missing THEN "poll" ELSE @]

Next ==
    \/ Prepare
    \/ Submit
    \/ PersistReply
    \/ Crash
    \/ Restart
    \/ \E key \in Keys: Complete(key)
    \/ Poll

Spec == Init /\ [][Next]_state

TypeOK ==
    state \in [prepared: BOOLEAN,
               key: Keys \cup {Missing},
               reply: Handles \cup {Missing},
               saved: Handles \cup {Missing},
               starts: UNION {[1..length -> Keys] : length \in 0..2},
               completed: SUBSET Handles,
               settled: Handles \cup {Missing},
               online: BOOLEAN,
               cut: {"before-accept", "before-save", "after-save", Missing},
               recoveredBy: {"submit", "poll", Missing}]

AtMostOneStart == Len(state.starts) <= 1

SameSubmission ==
    /\ \A i \in 1..Len(state.starts): state.starts[i] = Original
    /\ state.settled \in {Missing, Handle(Original)}

PreparationSurvives ==
    state.prepared /\ state.settled = Missing => state.key = Original

SavedHandleIsPolled ==
    state.cut = "after-save" => state.recoveredBy \in {Missing, "poll"}

NoCompletionAfterPreAcceptRestart ==
    ~(state.cut = "before-accept" /\ state.recoveredBy = "submit" /\ state.settled = Handle(Original))

NoCompletionAfterUnrecordedAcceptRestart ==
    ~(state.cut = "before-save" /\ state.recoveredBy = "submit" /\ state.settled = Handle(Original))

NoCompletionAfterSavedHandleRestart ==
    ~(state.cut = "after-save" /\ state.recoveredBy = "poll" /\ state.settled = Handle(Original))

=============================================================================
