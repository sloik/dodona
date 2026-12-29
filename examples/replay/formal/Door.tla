---------------------------- MODULE Door ----------------------------
(* A door with a lock. It can be locked only while it is closed, and opened only while it is not locked. *)
VARIABLES open, locked

Init == open = FALSE /\ locked = FALSE

Open   == ~open /\ ~locked /\ open' = TRUE /\ UNCHANGED locked
Close  == open /\ open' = FALSE /\ UNCHANGED locked
Lock   == ~open /\ ~locked /\ locked' = TRUE /\ UNCHANGED open
Unlock == locked /\ locked' = FALSE /\ UNCHANGED open

Next == Open \/ Close \/ Lock \/ Unlock

Spec == Init /\ [][Next]_<<open, locked>>

NeverLockedOpen == ~(open /\ locked)
=====================================================================
