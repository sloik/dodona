--------------------------- MODULE ReferencePolicy ---------------------------
(* C17 and decision 0014. The reference is fixed outside the working policy.
   A bounded result may pass under the working policy and still report drift. *)
EXTENDS Integers
CONSTANT Mutant
VARIABLES current, referenceRead, available, observed, edits, report
vars == <<current, referenceRead, available, observed, edits, report>>

Obligations == {"build", "test"}
Providers == {"strict", "lenient"}
Protected == [obligations |-> Obligations, bound |-> 2, providers |-> {"strict"}]
LowerBound == [Protected EXCEPT !.bound = 1]
RemoveRequired == [Protected EXCEPT !.obligations = {"build"}]
AllowWeaker == [Protected EXCEPT !.providers = Providers]
RaiseBound == [Protected EXCEPT !.bound = 3]
Policies == {Protected, LowerBound, RemoveRequired, AllowWeaker, RaiseBound}
Observations == [passed : SUBSET Obligations, bound : 1..3, provider : Providers]
Modes == {"none", "ignore_bound", "ignore_obligation", "ignore_provider",
          "follow_working", "missing_is_same", "weakened_pass_withheld",
          "protected_match_withheld", "unavailable_withheld"}
ASSUME Mutant \in Modes

Pending == [comparison |-> "pending", passed |-> FALSE]

Init ==
    /\ current = Protected /\ referenceRead = Protected
    /\ available \in BOOLEAN /\ observed \in Observations
    /\ edits = 0 /\ report = Pending

Edit(newPolicy) ==
    /\ edits < 2 /\ newPolicy # current
    /\ current' = newPolicy /\ edits' = edits + 1 /\ report' = Pending
    /\ referenceRead' = IF Mutant = "follow_working" THEN newPolicy ELSE referenceRead
    /\ UNCHANGED <<available, observed>>

Projection(policy) ==
    [obligations |-> IF Mutant = "ignore_obligation" THEN {} ELSE policy.obligations,
     bound |-> IF Mutant = "ignore_bound" THEN 0 ELSE policy.bound,
     providers |-> IF Mutant = "ignore_provider" THEN {} ELSE policy.providers]

ReportedComparison ==
    IF available THEN
        IF Projection(current) = Projection(referenceRead) THEN "same" ELSE "differs"
    ELSE IF Mutant = "missing_is_same" THEN "same" ELSE "unavailable"

Passes ==
    /\ current.obligations \subseteq observed.passed
    /\ observed.bound >= current.bound
    /\ observed.provider \in current.providers

(* Planted defects of reachability cases: one kind of report is never published, and every
   other report still is. A withheld report leaves the state as it is, so a behaviour that has
   used both edits stays there instead of deadlocking. *)
Withheld ==
    \/ /\ Mutant = "weakened_pass_withheld"
       /\ current = LowerBound /\ observed.bound = 1 /\ Passes
       /\ ReportedComparison = "differs"
    \/ Mutant = "protected_match_withheld" /\ current = Protected /\ ReportedComparison = "same"
    \/ Mutant = "unavailable_withheld" /\ ~available /\ ReportedComparison = "unavailable"

Publish ==
    /\ report = Pending
    /\ ~Withheld
    /\ report' = [comparison |-> ReportedComparison, passed |-> Passes]
    /\ UNCHANGED <<current, referenceRead, available, observed, edits>>

Finished == edits = 2 /\ (report # Pending \/ Withheld) /\ UNCHANGED vars
Next == Publish \/ Finished \/ \E policy \in Policies : Edit(policy)
Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ current \in Policies /\ referenceRead \in Policies
    /\ available \in BOOLEAN /\ observed \in Observations /\ edits \in 0..2
    /\ report \in [comparison : {"pending", "same", "differs", "unavailable"}, passed : BOOLEAN]

ComparisonExact ==
    report # Pending =>
        /\ (report.comparison = "unavailable") = ~available
        /\ (report.comparison = "same") = (available /\ current = Protected)
        /\ (report.comparison = "differs") = (available /\ current # Protected)

NeverPassAgainstWeakening ==
    ~(current = LowerBound /\ observed.bound = 1 /\ report.passed /\ report.comparison = "differs")
NeverMatchProtected ==
    ~(current = Protected /\ report.comparison = "same")
NeverReportUnavailable ==
    ~(~available /\ report.comparison = "unavailable")
=============================================================================
