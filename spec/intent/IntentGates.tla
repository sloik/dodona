---------------------------- MODULE IntentGates ----------------------------
(***************************************************************************)
(* Delivery of one intent (decisions 0017, 0018, 0020, 0024, 0050 and      *)
(* 0107).                                                                  *)
(*                                                                         *)
(* An intent has criteria, each with a gate: hard, soft or deferred. The   *)
(* gates as they are written now are its wording. The owner agrees to a    *)
(* wording, and the ledger keeps that. The intent is confirmed exactly     *)
(* while its wording is one that the owner has agreed to. So an edit makes *)
(* it a draft, and when the edit is undone, the agreement counts again.    *)
(*                                                                         *)
(* The gates can also change by an amendment: an exception granted on the  *)
(* record. It belongs to the agreement it was granted under, and counts    *)
(* only while the intent has that wording. It takes effect only if the     *)
(* owner granted it and the grantor was separate enough from the work,     *)
(* as policy demands. How separate a grantor was is a level. When nothing  *)
(* is recorded the level is the lowest one, the worker granting to itself  *)
(* is always the lowest one, and a level that is only declared, not        *)
(* attested, counts as "helper" at most.                                   *)
(*                                                                         *)
(* Two descriptions are kept apart on purpose. The specification has       *)
(* `agreed`, the wordings themselves, and each amendment names the wording *)
(* it was granted under. The kernel has `kept`, what it finds in the       *)
(* ledger under the key of a wording.                                      *)
(*                                                                         *)
(* What this model does NOT cover: child intents, the text of criteria,    *)
(* assurance levels, time limits, checks that vary between runs, whether   *)
(* a recorded separation level is true, an exception asked for while the   *)
(* intent is a draft, and what a project still has to settle about         *)
(* exceptions of an earlier wording. The model takes the recorded level    *)
(* as given; it checks only what the kernel does with it.                  *)
(*                                                                         *)
(* Mutant selects a planted defect; "none" is the intended design.         *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets, TLC

CONSTANTS
    Crits,     \* criteria of the intent
    DeclGate,  \* [Crits -> Gates]: gates as first written
    Edited,    \* the criteria whose gates are edited; only a bound on the scenario
    MinSep,    \* policy: least separation at which an exception takes effect
    MaxSep,    \* the most separation a grantor in this scenario can record
    MinHard,   \* policy: least number of hard gates for an intent to be deliverable
    Mutant

VARIABLES
    chk,         \* [Crits -> {"unknown","passed","failed"}]: the check behind each criterion
    gate,        \* [Crits -> Gates]: the gates as they are written now, the intent's wording
    kept,        \* the kernel: for the key of each wording agreed to, the exceptions in force under it
    agreed,      \* the specification: every wording the owner has agreed to
    amendments   \* every amendment ever asked for, with the wording that it was asked under

vars == <<chk, gate, kept, agreed, amendments>>

Gates   == {"hard", "soft", "deferred"}
Parties == {"owner", "worker"}
Levels  == {"self", "helper", "apart"}
Rank(l) == CASE l = "self" -> 0 [] l = "helper" -> 1 [] l = "apart" -> 2

Sources == {"declared", "attested"}

Mutants == {"none", "worker_can_amend", "worker_keeps_level", "below_floor_counts", "missing_is_apart",
            "declared_counts_in_full",
            "hide_level", "edit_keeps_confirmation", "edit_ends_agreement", "last_agreement_only",
            "edit_ends_amendments", "agreeing_again_ends_amendments", "other_agreement_ends_amendments",
            "amendment_outlives_its_wording", "draft_delivers",
            "unguarded_delivers", "delivered_ignores_unknown", "deferred_as_passed",
            "amendment_never_applies", "hard_pass_never_seen", "deferred_pass_never_seen"}

ASSUME /\ Mutant \in Mutants
       /\ MinSep \in Levels /\ MaxSep \in Levels
       /\ MinHard \in Nat
       /\ DeclGate \in [Crits -> Gates]
       /\ Edited \subseteq Crits

\* What the kernel tells wordings apart by. The "edit_keeps_confirmation" mutant has one key
\* for all of them, so an agreement to one wording counts for every other.
Key(w) == IF Mutant = "edit_keeps_confirmation" THEN "any" ELSE w

NoException == [c \in {} |-> "hard"]

\* What the kernel works out from the wording as it is now and what it finds under its key.
Confirmed == Key(gate) \in DOMAIN kept
Excepted  == IF Confirmed THEN kept[Key(gate)] ELSE NoException
InForce   == [c \in Crits |-> IF c \in DOMAIN Excepted THEN Excepted[c] ELSE gate[c]]

Init ==
    /\ chk = [c \in Crits |-> "unknown"]
    /\ gate = DeclGate
    /\ kept = [w \in {} |-> NoException]
    /\ agreed = {}
    /\ amendments = {}

\* The check behind a criterion finishes, or goes stale after a change.
CheckChange(c, v) ==
    /\ v # chk[c]
    /\ chk' = [chk EXCEPT ![c] = v]
    /\ UNCHANGED <<gate, kept, agreed, amendments>>

\* The owner agrees to the gates as they are written. No exception is in force under a wording that is
\* new: the "amendment_outlives_its_wording" mutant takes those of the last agreement along. Agreeing to
\* the same wording again changes nothing: the "agreeing_again_ends_amendments" mutant starts it anew.
\* The "last_agreement_only" mutant forgets every other wording agreed to, and the
\* "other_agreement_ends_amendments" mutant the exceptions under each of them.
Confirm ==
    /\ agreed' = agreed \cup {gate}
    /\ LET others  == IF Mutant = "last_agreement_only" THEN [w \in DOMAIN kept \cap {Key(gate)} |-> kept[w]]
                      ELSE IF Mutant = "other_agreement_ends_amendments"
                           THEN [w \in DOMAIN kept |-> IF w = Key(gate) THEN kept[w] ELSE NoException]
                      ELSE kept
           carried == IF Mutant = "amendment_outlives_its_wording"
                      THEN [c \in {a.crit : a \in {b \in amendments : b.counted}} |->
                               (CHOOSE a \in amendments : a.counted /\ a.crit = c).to]
                      ELSE NoException
       IN  kept' = IF ~Confirmed \/ Mutant = "agreeing_again_ends_amendments"
                   THEN (Key(gate) :> carried) @@ others ELSE others
    /\ UNCHANGED <<chk, gate, amendments>>

\* Anyone edits a gate directly. What is written changes, and nothing in the ledger does. Two mutants
\* take something out of it: "edit_ends_agreement" the agreement to the wording that is left, which
\* then has to be given again, and "edit_ends_amendments" the exceptions under it.
Edit(c, g) ==
    /\ g # gate[c]
    /\ gate' = [gate EXCEPT ![c] = g]
    /\ kept' = IF Mutant = "edit_ends_agreement" THEN [w \in DOMAIN kept \ {Key(gate)} |-> kept[w]]
               ELSE IF Mutant = "edit_ends_amendments" /\ Confirmed THEN [kept EXCEPT ![Key(gate)] = NoException]
               ELSE kept
    /\ UNCHANGED <<chk, agreed, amendments>>

\* A party asks for an exception moving criterion c to gate g, with a recorded
\* separation level, or with none recorded ("missing"). Anyone may ask and the
\* request goes on record. It takes effect only if the owner granted it, at or
\* above the floor. The worker granting to itself is graded "self" whatever
\* level it wrote down. A level that rests only on someone's word is capped at
\* "helper", however high the claim; an attested one stands.
Amend(c, g, by, recorded, src) ==
    /\ Confirmed
    /\ g # InForce[c]
    /\ LET level   == IF by = "worker" /\ Mutant # "worker_keeps_level" THEN "self"
                      ELSE IF recorded = "missing"
                           THEN (IF Mutant = "missing_is_apart" THEN "apart" ELSE "self")
                      ELSE IF src = "declared" /\ Mutant # "declared_counts_in_full"
                                /\ Rank(recorded) > Rank("helper")
                           THEN "helper"
                      ELSE recorded
           counted == /\ by = "owner" \/ Mutant = "worker_can_amend"
                      /\ Rank(level) >= Rank(MinSep) \/ Mutant = "below_floor_counts"
           shown   == IF Mutant = "hide_level" THEN "apart" ELSE level
       IN  /\ amendments' = amendments \cup
                  {[crit |-> c, to |-> g, by |-> by, recorded |-> recorded, source |-> src, under |-> gate,
                    level |-> level, shown |-> shown, counted |-> counted]}
           \* The "amendment_never_applies" mutant records a counted amendment and never
           \* applies it; reach_delivered_by_amendment then finds no such delivery.
           /\ kept' = IF counted /\ Mutant # "amendment_never_applies"
                      THEN [kept EXCEPT ![Key(gate)] = (c :> g) @@ @] ELSE kept
    /\ UNCHANGED <<chk, gate, agreed>>

Recordable == {l \in Levels : Rank(l) <= Rank(MaxSep)} \cup {"missing"}

Next ==
    \/ \E c \in Crits, v \in {"unknown", "passed", "failed"} : CheckChange(c, v)
    \/ Confirm
    \/ \E c \in Edited, g \in Gates : Edit(c, g)
    \/ \E c \in Crits, g \in Gates, by \in Parties, r \in Recordable, src \in Sources :
           Amend(c, g, by, r, src)

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
\* What the kernel reports.

HardCount == Cardinality({c \in Crits : InForce[c] = "hard"})

\* The "hard_pass_never_seen" mutant never sees a hard gate's passing check, so
\* nothing is delivered; reach_delivered then finds no delivery. The
\* "deferred_pass_never_seen" mutant never sees a deferred gate's passing check,
\* so nothing with a deferred gate is fulfilled; reach_fulfilled then finds none.
ReportDelivered ==
    /\ Confirmed \/ Mutant = "draft_delivers"
    /\ HardCount >= MinHard \/ Mutant = "unguarded_delivers"
    /\ \A c \in Crits : InForce[c] = "hard" =>
          IF Mutant = "delivered_ignores_unknown" THEN chk[c] # "failed"
          ELSE chk[c] = "passed" /\ Mutant # "hard_pass_never_seen"

ReportFulfilled ==
    /\ ReportDelivered
    /\ Mutant = "deferred_as_passed" \/ \A c \in Crits : InForce[c] = "deferred" =>
          chk[c] = "passed" /\ Mutant # "deferred_pass_never_seen"

----------------------------------------------------------------------------
\* Properties expected to HOLD in the intended design.

TypeOK ==
    /\ chk \in [Crits -> {"unknown", "passed", "failed"}]
    /\ gate \in [Crits -> Gates]
    /\ agreed \subseteq [Crits -> Gates]
    /\ \A w \in DOMAIN kept : DOMAIN kept[w] \subseteq Crits /\ \A c \in DOMAIN kept[w] : kept[w][c] \in Gates

\* Delivered: the owner agreed to exactly this wording, enough hard gates, every one of them passing.
DeliveredSound ==
    ReportDelivered => \A c \in Crits : InForce[c] = "hard" => chk[c] = "passed"
DeliveredConfirmed == ReportDelivered => gate \in agreed
DeliveredGuarded   == ReportDelivered => HardCount >= MinHard

\* Fulfilled: every hard and every deferred criterion has a passing check.
FulfilledSound ==
    ReportFulfilled => \A c \in Crits : InForce[c] \in {"hard", "deferred"} => chk[c] = "passed"

\* While the intent is confirmed, its gates are those of a wording the owner agreed to. One differs
\* from what is written only through an amendment that took effect under exactly this wording.
GateProvenance ==
    Confirmed => /\ gate \in agreed
                 /\ \A c \in Crits : InForce[c] # gate[c] =>
                        \E a \in amendments : a.crit = c /\ a.to = InForce[c] /\ a.under = gate /\ a.counted

\* What the owner agreed to stands, whatever was edited or agreed to in between: an intent whose wording
\* is one of those is confirmed, and an amendment that took effect under it is in force, unless another
\* one on the same criterion took its place.
AgreementStands == gate \in agreed => Confirmed
AmendmentStands ==
    \A a \in amendments : a.counted /\ a.under = gate =>
        \/ InForce[a.crit] = a.to
        \/ \E b \in amendments \ {a} : b.counted /\ b.under = gate /\ b.crit = a.crit

\* Only the owner's amendments take effect, and only at or above the floor.
OnlyOwnerAmends == \A a \in amendments : a.counted => a.by = "owner"
FloorHolds      == \A a \in amendments : a.counted => Rank(a.level) >= Rank(MinSep)

\* Nothing recorded means the lowest level, and so does the worker granting.
DefaultIsLowest == \A a \in amendments : a.recorded = "missing" => a.level = "self"
WorkerIsSelf    == \A a \in amendments : a.by = "worker" => a.level = "self"

\* A claim that rests only on declaration is never graded above "helper".
DeclaredIsCapped ==
    \A a \in amendments : a.source = "declared" => Rank(a.level) <= Rank("helper")

\* The level reported is the level used.
LevelShown == \A a \in amendments : a.shown = a.level

----------------------------------------------------------------------------
\* Reachability: each is expected to be VIOLATED, showing the behaviour exists.

NeverDelivered == ~ReportDelivered
NeverFulfilled == ~(ReportFulfilled /\ \E c \in Crits : InForce[c] = "deferred")
\* Delivered while a criterion the owner agreed to as hard is not passing:
\* possible only by way of an amendment that took effect.
NeverDeliveredByAmendment ==
    ~(ReportDelivered /\ \E c \in Crits : gate[c] = "hard" /\ chk[c] # "passed")
=============================================================================
