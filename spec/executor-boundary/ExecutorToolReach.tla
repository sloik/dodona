--------------------------- MODULE ExecutorToolReach --------------------------
EXTENDS ExecutorBoundary

NoPresentToolMismatch ==
    ~(state.outcome = "error" /\
      state.rawPlatform = state.requestedPlatform /\
      state.rawTool \in Tools /\
      state.rawTool # state.requestedTool)

PresentToolEvidenceMatches ==
    (state.forwarded /\ state.rawTool \in Tools) => state.rawTool = state.requestedTool
=============================================================================
