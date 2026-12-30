"""What the combined trace has to count for dodona's own intents once every check in it has passed.

Every intent of dodona's own stands in one of two lists here. `COUNTED` names every criterion of an intent, with the level that the trace's checks give it. No check closes a deferred
criterion. An observation in the owner's ledger does, at any time. From then on a report shows the criterion's gate as
`observed` and its level as `asserted`; until then the level is `none`. So the level of a criterion that is `DEFERRED` here
is read from its gate, and nothing else about it is.

Behind a criterion that is `MODELS_ONLY` here there is nothing but model checks, and a model says nothing about code (decision
0099). A report names it in `no_code_checked`, with the level that its checks reach. It shows that level once the owner has
confirmed that the criterion is about the models themselves, and `none` until then. It counts either way: a confirmation needs
a trace, so there has to be one before it.
"""

from __future__ import annotations

from fnmatch import fnmatchcase

# The script judges these criterion by criterion. The score of 0001 takes in its children's, and 0002 also rests on model cases.
ONE_BY_ONE = {"0001", "0002"}
DEFERRED = "as its gate allows"
MODELS_ONLY = "bounded, for its models"
COUNTED = {
    "0003": {"1": "sampled", "2": "sampled", "3": DEFERRED},
    "0004": {"1": "sampled", "2": "sampled", "3": "sampled"},
    "0005": {"1": "sampled", "2": "sampled", "3": "sampled"},
    "0006": {"1": MODELS_ONLY, "2": "sampled", "3": "sampled", "4": "bounded"},
}


def all_model_cases_once(credited: list[str], model_cases: set[str], patterns: tuple[str, ...]) -> bool:
    """Compare with the protected model inventory. Even a passing case may be missing or counted twice in the links."""
    expected = sorted(name for name in model_cases if any(fnmatchcase(name, pattern) for pattern in patterns))
    return bool(expected) and sorted(credited) == expected


def shown_for_models(intent: dict, criterion: str) -> str | None:
    """The level that a report on this intent has to show for a criterion with nothing but models behind it. None if the report
    doesn't say that these reach `bounded`, and whether the owner has confirmed that the criterion is about them."""
    named = intent.get("no_code_checked")
    told = named.get(criterion) if isinstance(named, dict) else None
    if not isinstance(told, dict) or told.keys() != {"level", "declared"} or told["level"] != "bounded" or not isinstance(told["declared"], bool):
        return None
    return "bounded" if told["declared"] else "none"


def counts_exactly(intent: dict, name: str) -> bool:
    """Whether a report on this intent has exactly the criteria in `COUNTED`, those that are deferred there and no others with
    a gate, those with only models behind them and no others in `no_code_checked`, each at its level, and the score that
    follows. A report that lacks one of these doesn't have them."""
    expected, gates, named = dict(COUNTED[name]), intent.get("deferred_schedule", {}), intent.get("no_code_checked", {})
    deferred = {criterion for criterion, level in expected.items() if level == DEFERRED}
    models = {criterion: shown_for_models(intent, criterion) for criterion, level in expected.items() if level == MODELS_ONLY}
    if not isinstance(named, dict) or named.keys() != models.keys() or None in models.values():
        return False
    if not isinstance(gates, dict) or gates.keys() != deferred or not all(isinstance(gate, dict) for gate in gates.values()):
        return False
    expected.update({criterion: "asserted" if gates[criterion].get("state") == "observed" else "none" for criterion in deferred})
    expected.update(models)
    met = sum(level != "none" or criterion in models for criterion, level in expected.items())  # models that pass meet theirs, whatever it shows
    return intent.get("criterion_levels") == expected and intent.get("score") == {"met": met, "of": len(expected)}
