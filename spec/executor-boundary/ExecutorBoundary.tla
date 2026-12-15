--------------------------- MODULE ExecutorBoundary ---------------------------
EXTENDS Naturals

CONSTANT Fault
VARIABLE state

Endpoints == {"executorA", "executorB"}
Platforms == {"platformA", "platformB"}
Tools == {"digestA", "digestB"}
NoValue == "none"
Handle == "handle"

Other(endpoint) == IF endpoint = "executorA" THEN "executorB" ELSE "executorA"

\* The "single-endpoint" fault configures only the first endpoint, so
\* reach_other_configured_endpoint can find no run on the second. It is a planted defect of
\* that reachability case.
Configurable == IF Fault = "single-endpoint" THEN {"executorA"} ELSE Endpoints

\* Each "withhold-" fault drops one kind of report and nothing else, so the reach_ case that
\* shows that report's outcome can find none. Each is a planted defect of that reachability case.
Withheld(platform, tool, qualified) ==
    \/ Fault = "withhold-fresh-match" /\ qualified /\ ~state.resumed
    \/ Fault = "withhold-recovered-match" /\ qualified /\ state.resumed /\ state.rejected
    \/ (Fault = "withhold-platform-mismatch" /\ platform # state.requestedPlatform
                                             /\ tool = state.requestedTool)
    \/ (Fault = "withhold-tool-mismatch" /\ platform = state.requestedPlatform
                                         /\ tool # state.requestedTool)
    \/ (Fault = "withhold-present-tool-mismatch" /\ platform = state.requestedPlatform
                                                 /\ tool \in Tools
                                                 /\ tool # state.requestedTool)
    \/ Fault = "withhold-absent-tool" /\ tool = NoValue

Init ==
    \E configured \in Configurable, platform \in Platforms, tool \in Tools:
        state = [configured |-> configured,
                 requestedPlatform |-> platform,
                 requestedTool |-> tool,
                 phase |-> "ready",
                 dispatched |-> NoValue,
                 handle |-> NoValue,
                 resumed |-> FALSE,
                 reports |-> 0,
                 rawPlatform |-> NoValue,
                 rawTool |-> NoValue,
                 rejected |-> FALSE,
                 unavailable |-> FALSE,
                 outcome |-> NoValue,
                 forwarded |-> FALSE,
                 evidence |-> FALSE]

Dispatch ==
    /\ state.phase = "ready"
    /\ state' = [state EXCEPT
                    !.phase = "submitted",
                    !.dispatched = IF Fault = "misroute" THEN Other(state.configured) ELSE state.configured]

AcceptSubmission ==
    /\ state.phase = "submitted"
    /\ state' = [state EXCEPT !.phase = "awaiting", !.handle = Handle]

Suspend ==
    /\ state.phase = "awaiting"
    /\ state.handle = Handle
    /\ ~state.resumed
    /\ state' = [state EXCEPT !.phase = "reattaching"]

Resume ==
    /\ state.phase = "reattaching"
    /\ state.handle = Handle
    /\ state' = [state EXCEPT !.phase = "awaiting", !.resumed = TRUE]

\* The "always-available" fault never observes unavailability, so reach_unavailable finds none.
Unavailable ==
    /\ Fault # "always-available"
    /\ state.phase \in {"submitted", "awaiting"}
    /\ state' = [state EXCEPT
                    !.phase = "finished",
                    !.unavailable = TRUE,
                    !.outcome = IF Fault = "hide-unavailable" THEN "accepted" ELSE "unavailable",
                    !.dispatched = IF Fault = "fallback" THEN Other(state.configured) ELSE @]

Receive(platform, tool) ==
    LET comparedPlatform == IF Fault = "rewrite-platform" THEN state.requestedPlatform ELSE platform
        comparedTool == IF Fault = "rewrite-tool" THEN state.requestedTool ELSE tool
        qualified == comparedPlatform = state.requestedPlatform /\ comparedTool = state.requestedTool
    IN /\ state.phase = "awaiting"
       /\ state.handle = Handle
       /\ state.reports < 2
       /\ ~Withheld(platform, tool, qualified)
       /\ state' = [state EXCEPT
                        !.phase = IF qualified THEN "finished" ELSE "awaiting",
                        !.reports = @ + 1,
                        !.rawPlatform = platform,
                        !.rawTool = tool,
                        !.outcome = IF qualified THEN "accepted" ELSE "error",
                        !.forwarded = qualified,
                        !.evidence = qualified,
                        !.rejected = @ \/ ~qualified,
                        !.handle = IF ~qualified /\ state.resumed /\ Fault = "lose-handle" THEN NoValue ELSE @]

Next ==
    \/ Dispatch
    \/ AcceptSubmission
    \/ Suspend
    \/ Resume
    \/ Unavailable
    \/ \E platform \in Platforms, tool \in Tools \cup {NoValue}: Receive(platform, tool)

Spec == Init /\ [][Next]_state

TypeOK ==
    state \in [configured: Endpoints,
               requestedPlatform: Platforms,
               requestedTool: Tools,
               phase: {"ready", "submitted", "awaiting", "reattaching", "finished"},
               dispatched: Endpoints \cup {NoValue},
               handle: {Handle, NoValue},
               resumed: BOOLEAN,
               reports: 0..2,
               rawPlatform: Platforms \cup {NoValue},
               rawTool: Tools \cup {NoValue},
               rejected: BOOLEAN,
               unavailable: BOOLEAN,
               outcome: {"error", "accepted", "unavailable", NoValue},
               forwarded: BOOLEAN,
               evidence: BOOLEAN]

DispatchUsesConfiguration ==
    state.dispatched # NoValue => state.dispatched = state.configured

ReportedIdentityMatches ==
    state.rawPlatform = state.requestedPlatform /\ state.rawTool = state.requestedTool

EvidenceRequiresReportedIdentity ==
    (state.forwarded \/ state.evidence) => ReportedIdentityMatches

MismatchReportsError ==
    (state.reports > 0 /\ ~state.unavailable /\ ~ReportedIdentityMatches) => state.outcome = "error"

UnavailableIsVisible ==
    state.unavailable => state.outcome = "unavailable" /\ ~state.forwarded /\ ~state.evidence

RejectionKeepsHandle ==
    (state.resumed /\ state.outcome = "error") => state.handle = Handle

NoFreshSuccess ==
    ~(state.outcome = "accepted" /\ ~state.resumed)

NoOtherConfiguredEndpoint ==
    state.dispatched # "executorB"

NoUnavailable ==
    ~state.unavailable

NoPlatformMismatch ==
    ~(state.outcome = "error" /\ state.rawPlatform # state.requestedPlatform
                                /\ state.rawTool = state.requestedTool)

NoToolMismatch ==
    ~(state.outcome = "error" /\ state.rawPlatform = state.requestedPlatform
                                /\ state.rawTool # state.requestedTool)

NoAbsentTool ==
    ~(state.outcome = "error" /\ state.rawTool = NoValue)

NoRecoveredSuccess ==
    ~(state.resumed /\ state.rejected /\ state.outcome = "accepted" /\ state.handle = Handle)
=============================================================================
