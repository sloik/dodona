-------------------------- MODULE VaryingSamples -----------------------------
(* A fixed declaration for one varying check, claim C26 and decision 0018.
   Independent sample identities count once. An unavailable reply supplies
   no sample. A report carries the observed numerator and denominator. *)
EXTENDS Integers, Sequences, FiniteSets
CONSTANTS DeclaredRuns, RequiredAgreement, MaxEvents, Mutant
VARIABLES journal, booked, sampleCount, agreementCount, report
vars == <<journal, booked, sampleCount, agreementCount, report>>

Slots == 1..DeclaredRuns
Outcomes == {"pass", "fail"}
Replies == Outcomes \cup {"unavailable"}
Pending == [runs |-> 0, agree |-> 0, verdict |-> "pending"]
Switches == {"none", "first_agreement", "count_replay", "count_unavailable", "ignore_threshold",
             "pass_never_summarized", "fail_never_summarized"}
ASSUME DeclaredRuns \in 2..4 /\ RequiredAgreement \in Slots
       /\ MaxEvents \in DeclaredRuns..(DeclaredRuns + 2) /\ Mutant \in Switches

(* The specification reads distinct completed samples out of the journal. *)
Completed(slot) ==
    {journal[position].outcome : position \in
        {i \in 1..Len(journal) : journal[i].slot = slot /\ journal[i].outcome \in Outcomes}}
ObservedSlots == {slot \in Slots : Completed(slot) # {}}
ObservedAgreement == Cardinality({slot \in Slots : "pass" \in Completed(slot)})
ExpectedVerdict == IF ObservedAgreement >= RequiredAgreement THEN "passed" ELSE "failed"

Init ==
    /\ journal = <<>>
    /\ booked = {}
    /\ sampleCount = 0
    /\ agreementCount = 0
    /\ report = Pending

Observe(slot, outcome) ==
    /\ Len(journal) < MaxEvents
    /\ (outcome = "unavailable" \/ Completed(slot) \subseteq {outcome})
    /\ journal' = Append(journal, [slot |-> slot, outcome |-> outcome])
    /\ booked' = IF outcome \in Outcomes THEN booked \cup {slot} ELSE booked
    /\ LET Counts ==
           \/ outcome \in Outcomes /\ (slot \notin booked \/ Mutant = "count_replay")
           \/ outcome = "unavailable" /\ Mutant = "count_unavailable"
       IN /\ sampleCount' = sampleCount + (IF Counts THEN 1 ELSE 0)
          /\ agreementCount' = agreementCount + (IF Counts /\ outcome = "pass" THEN 1 ELSE 0)
    /\ UNCHANGED report

(* Planted defects of the reachability cases: "pass_never_summarized" disables the
   summary only when it would report a pass, "fail_never_summarized" only when it
   would report a failure. Observation is unchanged. *)
Summarize ==
    /\ (sampleCount >= DeclaredRuns \/ (Mutant = "first_agreement" /\ agreementCount > 0))
    /\ ~(Mutant = "pass_never_summarized" /\ agreementCount >= RequiredAgreement)
    /\ ~(Mutant = "fail_never_summarized" /\ agreementCount < RequiredAgreement)
    /\ report' = [runs |-> sampleCount, agree |-> agreementCount,
                  verdict |-> IF agreementCount >= RequiredAgreement \/ Mutant = "ignore_threshold"
                              THEN "passed" ELSE "failed"]
    /\ UNCHANGED <<journal, booked, sampleCount, agreementCount>>

Next ==
    /\ report = Pending
    /\ (Summarize \/ \E slot \in Slots, outcome \in Replies : Observe(slot, outcome))
Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ journal \in Seq([slot : Slots, outcome : Replies])
    /\ Len(journal) <= MaxEvents
    /\ booked \subseteq Slots
    /\ sampleCount \in 0..MaxEvents /\ agreementCount \in 0..sampleCount
    /\ report \in {Pending} \cup [runs : 0..MaxEvents, agree : 0..MaxEvents, verdict : {"passed", "failed"}]
ReportCoverage == IF report = Pending THEN TRUE ELSE ObservedSlots = Slots
ReportMatches ==
    IF report = Pending THEN TRUE
    ELSE /\ report.runs = Cardinality(ObservedSlots)
         /\ report.agree = ObservedAgreement
         /\ report.verdict = ExpectedVerdict

(* Reachability cases are expected violations on the correct design. *)
NeverCompletePass ==
    IF report = Pending THEN TRUE
    ELSE ~(ObservedSlots = Slots /\ report.verdict = "passed" /\ ReportMatches)
NeverCompleteFail ==
    IF report = Pending THEN TRUE
    ELSE ~(ObservedSlots = Slots /\ report.verdict = "failed" /\ ReportMatches)
=============================================================================
