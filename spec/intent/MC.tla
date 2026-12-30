------------------------------- MODULE MC -------------------------------
(* Bounded instances of IntentGates for the TLC model checker. *)
EXTENDS IntentGates

\* Two hard criteria and one that can only be checked after delivery.
MCThree == ("c1" :> "hard") @@ ("c2" :> "hard") @@ ("c3" :> "deferred")
\* One hard criterion and one deferred.
MCTwo   == ("c1" :> "hard") @@ ("c2" :> "deferred")

\* Bounds on the amendments asked for and on the wordings agreed to. States beyond them are not explored.
AmendBound1 == Cardinality(amendments) <= 1
AmendBound2 == Cardinality(amendments) <= 2
AgreeBound1 == Cardinality(agreed) <= 1
AgreeBound2 == Cardinality(agreed) <= 2
=========================================================================
