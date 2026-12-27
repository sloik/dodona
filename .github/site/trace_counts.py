"""What the combined trace has to count for dodona's own intents once every check in it has passed.

Every intent of dodona's own stands in one of two lists here. `COUNTED` names every criterion of an intent, with the level that the trace's checks give it. No check closes a deferred
criterion. An observation in the owner's ledger does, at any time. From then on a report shows the criterion's gate as
`observed` and its level as `asserted`; until then the level is `none`. So the level of a criterion that is `DEFERRED` here
is read from its gate, and nothing else about it is.
"""

from __future__ import annotations

# The script judges these criterion by criterion. The score of 0001 takes in its children's, and 0002 also rests on model cases.
ONE_BY_ONE = {"0001", "0002"}
DEFERRED = "as its gate allows"
COUNTED = {
    "0003": {"1": "sampled", "2": "sampled", "3": DEFERRED},
    "0004": {"1": "sampled", "2": "sampled", "3": "sampled"},
    "0005": {"1": "sampled", "2": "sampled", "3": "sampled"},
    "0006": {"1": "bounded", "2": "sampled", "3": "sampled"},
}


def counts_exactly(intent: dict, name: str) -> bool:
    """Whether a report on this intent has exactly the criteria in `COUNTED`, those that are deferred there and no others with
    a gate, each at its level, and the score that follows. A report that lacks one of these doesn't have them."""
    expected, gates = dict(COUNTED[name]), intent.get("deferred_schedule", {})
    deferred = {criterion for criterion, level in expected.items() if level == DEFERRED}
    if not isinstance(gates, dict) or gates.keys() != deferred or not all(isinstance(gate, dict) for gate in gates.values()):
        return False
    expected.update({criterion: "asserted" if gates[criterion].get("state") == "observed" else "none" for criterion in deferred})
    met = sum(level != "none" for level in expected.values())
    return intent.get("criterion_levels") == expected and intent.get("score") == {"met": met, "of": len(expected)}
