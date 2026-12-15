-------------------------- MODULE TouchCollisions ----------------------------
(* A complete index for two fixed intent declarations, C27 and decision 0017.
   Two reference paths can name the same definition. A path can also name
   several definitions. Work may start after a known collision is shown. *)
EXTENDS Integers, FiniteSets
CONSTANT Mutant
VARIABLES touches, scanned, claimants, published, report, working
vars == <<touches, scanned, claimants, published, report, working>>

Intents == {"left", "right"}
Paths == {"declaration", "implementation", "combined", "separate"}
Definitions == {"api", "tests"}
Index == [declaration |-> {"api"}, implementation |-> {"api"},
          combined |-> Definitions, separate |-> {"tests"}]
Switches == {"none", "raw_paths", "count_aliases_twice", "start_before_report",
             "aliases_unreported", "disjoint_never_starts"}
ASSUME Mutant \in Switches

(* The specification checks each pair of references against the full index. *)
Expected ==
    {d \in Definitions :
        \E p \in touches["left"], q \in touches["right"] : d \in Index[p] \cap Index[q]}

Declared == {p \in Intents \X Paths : p[2] \in touches[p[1]]}
Ready == scanned = Declared
Init ==
    /\ touches \in [Intents -> SUBSET Paths]
    /\ scanned = {}
    /\ claimants = [d \in Definitions |-> {}]
    /\ published = FALSE
    /\ report = {}
    /\ working = FALSE

Scan(pair) ==
    /\ pair \in Declared \ scanned
    /\ scanned' = scanned \cup {pair}
    /\ claimants' =
        [d \in Definitions |-> IF d \in Index[pair[2]] THEN claimants[d] \cup {pair[1]} ELSE claimants[d]]
    /\ UNCHANGED <<touches, published, report, working>>

(* The kernel builds the reverse index incrementally, in any scan order. *)
Found ==
    CASE Mutant = "raw_paths" ->
        {d \in Definitions : \E p \in touches["left"] \cap touches["right"] : d \in Index[p]}
      [] Mutant = "count_aliases_twice" ->
        {d \in Definitions : Cardinality({p \in scanned : d \in Index[p[2]]}) > 1}
      [] OTHER ->
        {d \in Definitions : Cardinality(claimants[d]) > 1}

(* Planted defects of the reachability cases. "aliases_unreported" drops from the
   published report every definition the two intents reach only through distinct
   paths; Found, and so Start, is unchanged. "disjoint_never_starts" disables Start
   only for two nonempty declarations with no collision found. *)
Published ==
    IF Mutant = "aliases_unreported"
    THEN {d \in Found : \E p \in touches["left"] \cap touches["right"] : d \in Index[p]}
    ELSE Found
Publish ==
    /\ Ready /\ ~published
    /\ published' = TRUE /\ report' = Published
    /\ UNCHANGED <<touches, scanned, claimants, working>>
Start ==
    /\ Ready /\ (Found = {} \/ published \/ Mutant = "start_before_report")
    /\ ~(Mutant = "disjoint_never_starts"
         /\ Found = {} /\ touches["left"] # {} /\ touches["right"] # {})
    /\ working' = TRUE
    /\ UNCHANGED <<touches, scanned, claimants, published, report>>

Next == ~working /\ (Publish \/ Start \/ \E p \in Declared : Scan(p))
Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ touches \in [Intents -> SUBSET Paths]
    /\ scanned \subseteq Declared
    /\ claimants \in [Definitions -> SUBSET Intents]
    /\ published \in BOOLEAN /\ report \subseteq Definitions /\ working \in BOOLEAN
ReportExact == published => report = Expected
CollisionShownBeforeWork == working /\ Expected # {} => published /\ Expected \subseteq report

(* Reachability positives are expected violations of these invariants. *)
NeverReportAliases ==
    ~(published /\ report = {"api"}
      /\ touches["left"] = {"declaration"} /\ touches["right"] = {"implementation"})
NeverStartDisjoint ==
    ~(working /\ Expected = {} /\ touches["left"] # {} /\ touches["right"] # {})
=============================================================================
