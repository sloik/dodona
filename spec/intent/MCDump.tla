------------------------------ MODULE MCDump ------------------------------
(* The intent model with the kernel's answer written into every state:     *)
(* `report` is what the model says is confirmed, which gates are in force, *)
(* and what is delivered and fulfilled.                                    *)
EXTENDS MC

VARIABLE report

Answer == [confirmed |-> Confirmed, gates |-> InForce, delivered |-> ReportDelivered, fulfilled |-> ReportFulfilled]

DumpInit == Init /\ report = Answer
DumpNext == Next /\ report' = Answer'
DumpSpec == DumpInit /\ [][DumpNext]_<<vars, report>>
=============================================================================
