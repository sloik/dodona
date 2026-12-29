----------------------------- MODULE IntentTree -----------------------------
(***************************************************************************)
(* A parent intent with a child (claim C34, decisions 0017, 0030 and       *)
(* 0107).                                                                  *)
(*                                                                         *)
(* The root and the child each have two criteria, each hard or soft. The   *)
(* child may be in the tree or not. The wording of an intent is its own    *)
(* gates and which children it has. The owner agrees to the intents of the *)
(* tree as they stand, and the ledger keeps that. The tree is confirmed    *)
(* exactly while each intent in it has a wording that the owner has agreed *)
(* to. So adding or removing the child, or editing a gate, makes the tree  *)
(* a draft, and undoing it makes the tree confirmed again. The agreements  *)
(* to its intents may come from different times.                           *)
(*                                                                         *)
(* The tree is delivered when it is confirmed, every intent in it is       *)
(* guarded, and every hard gate passes (decision 0030). An intent's hard   *)
(* gates are counted over it and its descendants. The root must count at   *)
(* least what policy demands; moving a criterion into a child changes      *)
(* nothing in that count (decision 0017). Every intent in the tree, the    *)
(* child too, must count at least one hard gate.                           *)
(*                                                                         *)
(* Two descriptions are kept apart on purpose. The SPECIFICATION keeps     *)
(* each tree that the owner agreed to, as it stood, and counts gates from  *)
(* the tree as it is. The KERNEL keeps the key of each single wording, and *)
(* a running count of hard gates per intent, updated on each change, as an *)
(* index does. Both share HardPass, so whether every hard gate passes is a *)
(* restated rule; confirmation and counting are not. The properties say    *)
(* the kernel reports confirmation and delivery exactly as the             *)
(* specification calls for them.                                           *)
(*                                                                         *)
(* Not covered: an owner who agrees to some of the intents only, more than *)
(* one child or level, exceptions, deferred gates.                         *)
(***************************************************************************)
EXTENDS Integers, FiniteSets

CONSTANTS MinHard, Mutant

VARIABLES
    present,  \* whether the child is in the tree
    gate,     \* the gates as they are written now
    chk,      \* the check behind each criterion
    agreed,   \* the specification: every tree the owner has agreed to, as it stood
    kept,     \* the kernel: the key of every wording agreed to
    kcount    \* the kernel: hard gates per intent, over it and its descendants

vars == <<present, gate, chk, agreed, kept, kcount>>

Nodes == {"root", "kid"}
Crits == {"a", "b"}
Gates == {"hard", "soft"}
\* The gates that are edited. Only a bound on the scenario: every choice of gates is a first state.
Edited == {<<"root", "a">>, <<"kid", "a">>}

Mutants == {"none", "remove_keeps_confirmation", "add_keeps_confirmation", "edit_keeps_confirmation",
            "edit_ends_agreement", "removal_ends_agreement", "last_agreement_only", "agreed_only_as_a_whole",
            "unconfirmed_delivered", "delivered_ignores_child", "soft_child_is_delivered",
            "ignores_floor", "floor_applied_to_each_child", "floor_counts_root_only", "count_kept_on_remove",
            "count_misses_child_edit", "kid_never_passes"}
ASSUME Mutant \in Mutants /\ MinHard \in 1..2

InTree == IF present THEN Nodes ELSE {"root"}
Written(n) == [c \in Crits |-> gate[<<n, c>>]]
Own(n) == Cardinality({c \in Crits : gate[<<n, c>>] = "hard"})

\* What the kernel tells wordings apart by: the intent, its own gates, and whether it has the child.
Key(n) == [intent |-> n, gates |-> Written(n), child |-> n = "root" /\ present]
Keys == {Key(n) : n \in InTree}
\* The "agreed_only_as_a_whole" mutant keeps the wordings of one agreement together, and asks for all
\* of the tree's in one of them.
KernelConfirmed == IF Mutant = "agreed_only_as_a_whole" THEN Keys \in kept ELSE Keys \subseteq kept

Init ==
    /\ present \in BOOLEAN
    /\ gate \in [Nodes \X Crits -> Gates]
    /\ kcount = [root |-> Own("root") + (IF present THEN Own("kid") ELSE 0), kid |-> Own("kid")]
    /\ chk = [x \in Nodes \X Crits |-> "unknown"]
    /\ agreed = {} /\ kept = {}

\* The "kid_never_passes" mutant, a planted defect of the reachability cases, lets no
\* check of the child's criteria record a pass; every other check change stays.
CheckChange(x, v) ==
    /\ v # chk[x]
    /\ ~(Mutant = "kid_never_passes" /\ x[1] = "kid" /\ v = "passed")
    /\ chk' = [chk EXCEPT ![x] = v]
    /\ UNCHANGED <<present, gate, agreed, kept, kcount>>

\* The owner agrees to each intent in the tree as it stands. The "last_agreement_only" mutant forgets
\* what was agreed to before.
Confirm ==
    /\ agreed' = agreed \cup {[n \in InTree |-> Written(n)]}
    /\ kept' = CASE Mutant = "agreed_only_as_a_whole" -> kept \cup {Keys}
                 [] Mutant = "last_agreement_only" -> Keys
                 [] OTHER -> kept \cup Keys
    /\ UNCHANGED <<present, gate, chk, kcount>>

\* A change of the tree changes nothing in the ledger. The mutants that keep the confirmation take a
\* confirmed tree's agreement along to what the tree has become. (Keys' reads the next tree, so the
\* step gives that first.)
Carry(mutant) == IF Mutant = mutant /\ KernelConfirmed THEN kept \cup Keys' ELSE kept

\* A gate of the child can be edited only while the child is in the tree. The "edit_ends_agreement"
\* mutant takes the agreement to the wording that is left out of the ledger.
EditGate(x, g) ==
    /\ g # gate[x]
    /\ x[1] = "kid" => present
    /\ gate' = [gate EXCEPT ![x] = g]
    /\ UNCHANGED <<present, chk, agreed>>
    /\ kept' = IF Mutant = "edit_ends_agreement" THEN kept \ {Key(x[1])} ELSE Carry("edit_keeps_confirmation")
    /\ LET d == IF g = "hard" THEN 1 ELSE -1
       IN kcount' = IF x[1] = "root" THEN [kcount EXCEPT !.root = @ + d]
                    ELSE IF Mutant = "count_misses_child_edit" THEN [kcount EXCEPT !.kid = @ + d]
                    ELSE [kcount EXCEPT !.root = @ + d, !.kid = @ + d]

\* The child leaves the tree, or comes back with the gates it had and nothing checked. The
\* "removal_ends_agreement" mutant takes the agreement to it out of the ledger when it leaves.
Toggle ==
    /\ present' = ~present
    /\ UNCHANGED <<gate, agreed>>
    /\ chk' = IF present THEN chk ELSE [x \in Nodes \X Crits |-> IF x[1] = "kid" THEN "unknown" ELSE chk[x]]
    /\ kept' = IF ~present THEN Carry("add_keeps_confirmation")
               ELSE IF Mutant = "removal_ends_agreement" THEN kept \ {Key("kid")}
               ELSE Carry("remove_keeps_confirmation")
    /\ kcount' = IF present
                 THEN (IF Mutant = "count_kept_on_remove" THEN kcount ELSE [kcount EXCEPT !.root = @ - kcount.kid])
                 ELSE [kcount EXCEPT !.root = @ + kcount.kid]

Next ==
    \/ \E x \in Nodes \X Crits, v \in {"unknown", "passed", "failed"} : CheckChange(x, v)
    \/ Confirm
    \/ \E x \in Edited, g \in Gates : EditGate(x, g)
    \/ Toggle

Spec == Init /\ [][Next]_vars
----------------------------------------------------------------------------
HardPass(n) == \A c \in Crits : gate[<<n, c>>] = "hard" => chk[<<n, c>>] = "passed"

(* The specification. *)
\* One of the trees that the owner agreed to held this intent with the gates and the children it has now.
AgreedTo(n) ==
    \E tree \in agreed :
        /\ n \in DOMAIN tree
        /\ tree[n] = Written(n)
        /\ n = "root" => ("kid" \in DOMAIN tree) = present
SpecConfirmed == \A n \in InTree : AgreedTo(n)
\* An intent's count is over it and its descendants.
SpecCount(n) == IF n = "root" THEN Own("root") + (IF present THEN Own("kid") ELSE 0) ELSE Own("kid")
SpecGuarded(n) == SpecCount(n) >= (IF n = "root" THEN MinHard ELSE 1)
SpecDelivered ==
    /\ SpecConfirmed
    /\ \A n \in InTree : SpecGuarded(n) /\ HardPass(n)

(* The kernel. *)
Guarded(n) ==
    CASE Mutant = "ignores_floor" -> TRUE
      [] Mutant = "floor_applied_to_each_child" -> kcount[n] >= MinHard
      [] Mutant = "floor_counts_root_only" -> (IF n = "root" THEN kcount.root - (IF present THEN kcount.kid ELSE 0) ELSE kcount.kid) >= MinHard
      [] OTHER -> kcount[n] >= (IF n = "root" THEN MinHard ELSE 1)
ChildOK ==
    CASE Mutant = "delivered_ignores_child" -> TRUE
      [] Mutant = "soft_child_is_delivered" -> Own("kid") = 0 \/ (Guarded("kid") /\ HardPass("kid"))
      [] OTHER -> Guarded("kid") /\ HardPass("kid")
KernelDelivered ==
    /\ KernelConfirmed \/ Mutant = "unconfirmed_delivered"
    /\ Guarded("root") /\ HardPass("root")
    /\ present => ChildOK
----------------------------------------------------------------------------
Trees == [{"root"} -> [Crits -> Gates]] \cup [Nodes -> [Crits -> Gates]]
TypeOK ==
    /\ present \in BOOLEAN
    /\ gate \in [Nodes \X Crits -> Gates]
    /\ chk \in [Nodes \X Crits -> {"unknown", "passed", "failed"}]
    /\ agreed \subseteq Trees
    /\ kept \subseteq [intent : Nodes, gates : [Crits -> Gates], child : BOOLEAN]
    /\ kcount \in [{"root", "kid"} -> -4..8]

\* The kernel's confirmation is the one that the agreements call for: never without them, and always
\* where each intent's wording is one that the owner has agreed to.
ConfirmationMatches == KernelConfirmed = SpecConfirmed

\* The kernel reports delivery exactly when the specification calls for it: never for a draft,
\* never below the floor anywhere in the tree, never with a hard gate unpassed, and always
\* when all of that holds.
DeliveryMatches == KernelDelivered = SpecDelivered

\* Reachability: expected to be VIOLATED.
NeverDelivered == ~(SpecDelivered /\ present)
=============================================================================
