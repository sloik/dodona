------------------------------ MODULE TreeSteps ------------------------------
(***************************************************************************)
(* The steps of the tree model, written out for a replay on the code that  *)
(* judges a project (decision 0108).                                       *)
(*                                                                         *)
(* TLC writes every state and every step of this module into a file, and a *)
(* replay does the same steps with the code. So every step here has to be  *)
(* one of IntentTree (NoneAdded), and within the bounds of a list none may *)
(* be missing (NoneMissing). The module only gives each kind of step a     *)
(* name, `policy`, which is what the kernel is told and no step changes,   *)
(* and `report`. That says of each goal which wording it is about, whether *)
(* the owner has agreed to that, how its own checks have ended, its gates  *)
(* and its score with those below it, and whether it is delivered. All of  *)
(* it comes from the model's specification, not from its picture of the    *)
(* kernel.                                                                 *)
(*                                                                         *)
(* The model has one verdict, for the whole tree. Here each goal has one   *)
(* of its own, over itself and what is below it, and the root's is the     *)
(* model's (RootIsTheTree). `project` is the word for the whole project,   *)
(* which requires the root and nothing else. A check that has failed       *)
(* behind a hard gate fails it (decision 0050).                            *)
(*                                                                         *)
(* In a first state the child is in the tree, nobody has agreed to         *)
(* anything, and all checks have ended the same way, or none has yet.      *)
(***************************************************************************)
EXTENDS IntentTree

CONSTANTS
    Begin,      \* what every check says in the first states
    Hard,       \* the criteria that have a hard gate at first; the others have a soft one
    Checked,    \* the criteria whose checks change
    Turned,     \* the gates that are edited
    Moves,      \* whether the child comes and goes
    MostAgreed, \* at most so many different trees are agreed to
    Slip        \* a planted mistake of this module, or "none"

VARIABLES report, policy

\* The "forgets_what_is_below" slip looks at the root alone.
Below(n)       == IF n = "root" /\ Slip # "forgets_what_is_below" THEN InTree ELSE {n}
DeliveredOf(n) == \A m \in Below(n) : AgreedTo(m) /\ SpecGuarded(m) /\ HardPass(m)
RootIsTheTree  == DeliveredOf("root") = SpecDelivered

HowMany(n, g) == Cardinality({x \in Below(n) \X Crits : gate[x] = g})
Met(n)        == {x \in Below(n) \X Crits : chk[x] = "passed"}
Failed        == \E x \in InTree \X Crits : gate[x] = "hard" /\ chk[x] = "failed"

Told == [wording |-> [n \in InTree |-> Written(n)], confirmed |-> [n \in InTree |-> AgreedTo(n)],
         checks |-> [n \in InTree |-> [c \in Crits |-> chk[<<n, c>>]]],
         gates |-> [n \in InTree |-> [hard |-> SpecCount(n), soft |-> HowMany(n, "soft"), deferred |-> 0, deferred_open |-> 0]],
         score |-> [n \in InTree |-> [met |-> Cardinality(Met(n)), of |-> Cardinality(Below(n) \X Crits)]],
         delivered |-> [n \in InTree |-> DeliveredOf(n)],
         project |-> IF Failed THEN "failed" ELSE IF SpecDelivered THEN "passed" ELSE "unknown"]
Say  == report' = Told' /\ UNCHANGED policy

First ==
    /\ present = TRUE
    /\ gate = [x \in Nodes \X Crits |-> IF x \in Hard THEN "hard" ELSE "soft"]
    /\ kcount = [root |-> Own("root") + Own("kid"), kid |-> Own("kid")]
    /\ \E v \in Begin : chk = [x \in Nodes \X Crits |-> v]
    /\ agreed = {} /\ kept = {}
    /\ policy = [min_hard_gates |-> MinHard]
    /\ report = Told

CheckEnds ==
    /\ \E x \in Checked, v \in {"unknown", "passed", "failed"} : (x[1] = "kid" => present) /\ CheckChange(x, v)
    /\ Say
OwnerAgrees      == Confirm /\ Cardinality(agreed') <= MostAgreed /\ Say
GateIsEdited     == (\E x \in Turned, g \in Gates : EditGate(x, g)) /\ Say
ChildComesOrGoes == Slip # "forgets_the_child" /\ Moves /\ Toggle /\ Say

\* TLC names each step after its definition, so a step needs one of its own and nothing beside it here.
Steps == CheckEnds \/ OwnerAgrees \/ GateIsEdited \/ ChildComesOrGoes

\* The "makes_a_step_up" slip agrees to a tree that isn't there.
MadeUp == /\ Slip = "makes_a_step_up" /\ present
          /\ agreed' = agreed \cup {[n \in {"root"} |-> Written(n)]}
          /\ kept' = kept \cup {[intent |-> "root", gates |-> Written("root"), child |-> FALSE]}
          /\ UNCHANGED <<present, gate, chk, kcount>> /\ Say

StepsSpec == First /\ [][Steps \/ MadeUp]_<<vars, report, policy>>

\* Every step here is one of the model.
NoneAdded == ~ENABLED ((Steps \/ MadeUp) /\ ~Next)

\* Every step of the model that stays within the bounds of the list is one of those named here. The checks
\* of a child that isn't in the tree are outside: no project has any.
Within ==
    /\ present' # present => Moves
    /\ present' = present => \A x \in Nodes \X Crits : chk'[x] # chk[x] => x \in Checked /\ (x[1] = "kid" => present)
    /\ \A x \in Edited \ Turned : gate'[x] = gate[x]
    /\ Cardinality(agreed') <= MostAgreed
NoneMissing == ~ENABLED (Next /\ Say /\ Within /\ ~Steps)

----------------------------------------------------------------------------
Everything  == Nodes \X Crits
AllButOne   == Everything \ {<<"kid", "b">>}
FirstOfEach == {<<"root", "a">>, <<"kid", "a">>}
OfTheKid    == {<<"kid", "a">>}
=============================================================================
