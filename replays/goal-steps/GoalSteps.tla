------------------------------ MODULE GoalSteps ------------------------------
(***************************************************************************)
(* The steps of the intent model, written out for a replay on the code     *)
(* that judges a project (decision 0108).                                  *)
(*                                                                         *)
(* TLC writes every state and every step of this module into a file, and a *)
(* replay does the same steps with the code. So every step here has to be  *)
(* one of IntentGates (NoneAdded), and within the bounds of a list none    *)
(* may be missing (NoneMissing). The module only gives each kind of step a *)
(* name, `report`, which is what the kernel has to say in each state, and  *)
(* `policy`, which is what the kernel is told and no step changes.         *)
(*                                                                         *)
(* Most of the report is what the model says. For the rest it has no word, *)
(* because that is about projects alone:                                   *)
(*   `wording`: the wording that the report is about.                      *)
(*   `gates` and `score`: how many gates there are of each kind, and how   *)
(*     many criteria have what their gates call for.                       *)
(*   `project`: the word for the whole project, which requires this goal   *)
(*     and nothing else. A check that has failed behind a hard or a        *)
(*     deferred gate fails it (decision 0050).                             *)
(*   `waits`: whether an exception waits for the owner. One that was       *)
(*     granted under another wording does, until the owner agrees to the   *)
(*     present one after it (decision 0107, rule 7). `since` holds what    *)
(*     that takes, the wordings agreed to after each exception.            *)
(*   `fulfilled_at_once`: the model calls an intent fulfilled as soon as   *)
(*     the check behind each deferred gate has passed. In a project        *)
(*     somebody has to look after the delivery first. The mapping lets the *)
(*     owner do that, and they find what the check finds. `fulfilled` is   *)
(*     what the kernel says then. Before that every deferred gate is open, *)
(*     and only a goal without one is fulfilled.                           *)
(*                                                                         *)
(* In a first state nobody has agreed to anything, and all checks have     *)
(* ended the same way, or none has yet. The model comes there too, by its  *)
(* checks alone.                                                           *)
(***************************************************************************)
EXTENDS IntentGates

CONSTANTS
    Begin,      \* what every check says in the first states
    Wordings,   \* the wordings that edits lead to
    Checked,    \* the criteria whose checks change
    Amended,    \* the criteria that exceptions are asked for
    Asked,      \* who asks for one, with which separation on record, on whose word
    MostAsked,  \* at most so many different exceptions
    Slip        \* a planted mistake of this module, or "none"

VARIABLES report, policy, since

\* An exception that somebody else than the owner writes down is nobody's to settle, so it waits for ever.
Waits == \E a \in amendments : a.by # "owner" \/ (a.under # gate /\ gate \notin since[a])

\* Each exception as it has to be shown now. It counts only while the goal has the wording it was asked for under.
Shown(a) == [crit |-> a.crit, to |-> a.to, by |-> a.by, recorded |-> a.recorded, source |-> a.source, under |-> a.under,
             separation |-> a.shown, counts |-> a.counted /\ a.under = gate]

HowMany(g) == Cardinality({c \in Crits : InForce[c] = g})
Met        == {c \in Crits : InForce[c] # "deferred" /\ chk[c] = "passed"}
Failed     == \E c \in Crits : InForce[c] # "soft" /\ chk[c] = "failed"

Told == [wording |-> gate, confirmed |-> Confirmed, in_force |-> InForce,
         gates |-> [hard |-> HardCount, soft |-> HowMany("soft"), deferred |-> HowMany("deferred"), deferred_open |-> HowMany("deferred")],
         score |-> [met |-> Cardinality(Met), of |-> Cardinality(Crits)],
         delivered |-> ReportDelivered, fulfilled_at_once |-> ReportDelivered /\ HowMany("deferred") = 0, fulfilled |-> ReportFulfilled,
         project |-> IF Failed THEN "failed" ELSE IF ReportDelivered THEN "passed" ELSE "unknown",
         exceptions |-> {Shown(a) : a \in amendments}, waits |-> Waits]
Say  == report' = Told' /\ UNCHANGED policy

First ==
    /\ \E v \in Begin : chk = [c \in Crits |-> v]
    /\ gate = DeclGate
    /\ kept = [w \in {} |-> NoException]
    /\ agreed = {}
    /\ amendments = {}
    /\ since = [a \in {} |-> {}]
    /\ policy = [min_hard_gates |-> MinHard, grant_floor |-> MinSep]
    /\ report = Told

\* Every step that the list takes, by its kind and with all that the model needs to do it.
Kinds ==
    {<<"check", c, v>> : c \in Checked, v \in {"unknown", "passed", "failed"}}
    \cup {<<"agree">>}
    \cup {<<"edit", c, g>> : c \in (IF Slip = "forgets_the_edits" THEN {} ELSE Edited), g \in Gates}
    \cup {<<"ask", c, g, x>> : c \in Amended, g \in Gates, x \in Asked}

\* What the model does in such a step, within the bounds of the list.
ModelStep(k) ==
    CASE k[1] = "check" -> CheckChange(k[2], k[3])
      [] k[1] = "agree" -> Confirm
      [] k[1] = "edit"  -> (Edit(k[2], k[3]) /\ gate' \in Wordings)
      [] k[1] = "ask"   -> (Amend(k[2], k[3], k[4].by, k[4].recorded, k[4].source) /\ Cardinality(amendments') <= MostAsked)

\* The same step here, with what follows from it for the report. The same exception can be asked for
\* again, and then nobody has agreed to anything after it yet.
IsAsked(a, k) == /\ a.crit = k[2] /\ a.to = k[3] /\ a.under = gate
                 /\ [by |-> a.by, recorded |-> a.recorded, source |-> a.source] = k[4]
StepOf(k) ==
    /\ ModelStep(k)
    /\ since' = CASE k[1] = "agree" -> [a \in amendments |-> since[a] \cup {gate}]
                  [] k[1] = "ask"   -> [a \in amendments' |-> IF IsAsked(a, k) THEN {} ELSE since[a]]
                  [] OTHER          -> since
    /\ Say

\* TLC names each step after the definition that holds its conjunction, so each kind has one of its own.
CheckEnds           == \E k \in Kinds : k[1] = "check" /\ StepOf(k)
OwnerAgrees         == \E k \in Kinds : k[1] = "agree" /\ StepOf(k)
GateIsEdited        == \E k \in Kinds : k[1] = "edit" /\ Slip # "loses_the_edits" /\ StepOf(k)
ExceptionIsAskedFor == \E k \in Kinds : k[1] = "ask" /\ StepOf(k)

Steps == CheckEnds \/ OwnerAgrees \/ GateIsEdited \/ ExceptionIsAskedFor

\* The "makes_a_step_up" slip confirms a goal without anybody's agreement.
MadeUp == /\ Slip = "makes_a_step_up" /\ ~Confirmed
          /\ kept' = (Key(gate) :> NoException) @@ kept
          /\ UNCHANGED <<chk, gate, agreed, amendments, since>> /\ Say

StepsSpec == First /\ [][Steps \/ MadeUp]_<<vars, report, policy, since>>

\* Every step here is one of the model.
NoneAdded == ~ENABLED ((Steps \/ MadeUp) /\ ~Next)

\* Every step of the model that stays within the bounds of the list is among the kinds, and every kind is
\* among the steps. If the model gets a new kind of step, this fails until the kind stands in both.
Within ==
    /\ \A c \in Crits \ Checked : chk'[c] = chk[c]
    /\ gate' \in Wordings
    /\ Cardinality(amendments') <= MostAsked
    /\ \A a \in amendments' \ amendments : /\ a.crit \in Amended
                                           /\ [by |-> a.by, recorded |-> a.recorded, source |-> a.source] \in Asked
NoneMissing ==
    /\ ~ENABLED (Next /\ Within /\ ~\E k \in Kinds : ModelStep(k))
    /\ ~ENABLED ((\E k \in Kinds : StepOf(k)) /\ ~Steps)

----------------------------------------------------------------------------
\* The wordings of a goal in the lists.
AllHard            == [c \in Crits |-> "hard"]
HardAndDeferred    == ("c1" :> "hard") @@ ("c2" :> "deferred")
TwoHardTwoDeferred == [c \in Crits |-> IF c \in {"c1", "c2"} THEN "hard" ELSE "deferred"]

\* Where edits lead: nowhere, to any gate of the first criterion, or to a hard or a soft gate of the second.
AsDeclared   == {DeclGate}
AnyFirstGate == {[DeclGate EXCEPT !["c1"] = g] : g \in Gates}
TwoWordings  == {[DeclGate EXCEPT !["c2"] = g] : g \in {"hard", "soft"}}

\* Who asks for exceptions: anybody with anything on record, only the owner and apart from the work, the owner or
\* the worker with the same on record, or somebody whose exception never counts.
Anybody  == [by : Parties, recorded : Levels \cup {"missing"}, source : Sources]
TheOwner == [by : {"owner"}, recorded : {"apart"}, source : {"attested"}]
EitherOf == [by : Parties, recorded : {"apart"}, source : {"attested"}]
InVain   == [by : {"worker"}, recorded : {"apart"}, source : {"attested"}]
            \cup [by : {"owner"}, recorded : {"self"}, source : {"attested"}]
=============================================================================
