"""The policy as a status command takes it, made from the policy file (decision 0034). Stage-0 helper.

    python tools/policy_input.py POLICY.toml     # prints the policy in the form the status command takes
    python tools/policy_input.py --self-test     # plants a fault for each rule; each must be caught

The full policy is checked against protocol/policy.schema.json first: a policy that does not fit it is refused,
so a misspelt field is never read as no field. Then it is reduced to what the status rules apply, the intents
required, the least number of hard gates, the varying bounds, the minimums, the reference line the policy names
and the separation floors (with the defaults of decision 0050 row 6), and every other
field the policy holds is named in `not_applied`, so that a reader of the status sees what was not applied and a
project holding such fields is never reported as passed. The result also carries the identity of the complete authored file. Validating needs the `jsonschema` package; without it
this refuses, which is never a pass.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
# The floor of each kind of act the policy leaves out: levels that agents can reach (decision 0077). The kernels hold
# the same five, so a host that leaves one out cannot lower it.
FLOOR_DEFAULTS = {"confirm-baseline": "helper", "close-deferred": "helper", "grant-amendment": "helper",
                  "change-policy": "helper", "match-check": "self"}
# The reference line a policy names when it leaves `reference` out (protocol/policy.schema.json; issue 247).
DEFAULT_REFERENCE = "main"
# What the status rules apply. Every other field present is named in not_applied. Decision 0055 rule 1 reads
# `reference` and rule 2 the change-policy floor; with them every kind of floor is read by a rule (rule 6). Of the fact
# sources a floor may ask for, two are read: an observation's, and a change of policy's (decision 0074).
APPLIED = {("policy",), ("reference",), ("required", "intents"), ("gates", "min_hard"), ("gates", "max_deferred_days"),
           ("gates", "varying"), ("gates", "varying", "min_runs"), ("gates", "varying", "min_agree_percent"),
           ("separation", "floor", "confirm-baseline", "level"), ("separation", "floor", "match-check", "level"),
           ("separation", "floor", "grant-amendment", "level"),
           ("separation", "floor", "close-deferred", "level"), ("separation", "floor", "close-deferred", "source"),
           ("separation", "floor", "change-policy", "level"), ("separation", "floor", "change-policy", "source"),
           ("minimum",), ("minimum", "non_vacuity"), ("minimum", "isolation"),
           ("minimum", "shown"), ("minimum", "shown", "hard"), ("minimum", "shown", "soft"), ("minimum", "shown", "deferred")}
SOURCES = {"close-deferred": "deferred_observation_source", "change-policy": "change_policy_source"}


def sort_key(text: str) -> list[int]:
    return list(text.encode("utf-16-be"))


class NotValid(Exception):
    pass


class Retired(NotValid):
    """Nothing is wrong with this policy but a field that no policy has any more (decision 0097, rule 4)."""

    def __init__(self) -> None:
        super().__init__("a policy has no `minimum.strength_rank` any more. Ask for a level by gate in `minimum.shown` instead (decision 0097)")


def without_retired(policy: dict) -> dict:
    """The policy as its schema is asked about it. The schema's own words for a field that is gone wouldn't say what has taken its place."""
    minimum = policy.get("minimum")
    if not isinstance(minimum, dict):
        return policy
    return {**policy, "minimum": {field: value for field, value in minimum.items() if field != "strength_rank"}}


def validate(policy: dict) -> None:
    try:
        import jsonschema
        import referencing
    except ImportError:
        raise NotValid("the jsonschema package is needed to check the policy against its schema") from None
    registry = referencing.Registry()
    for path in (ROOT / "protocol").glob("*.schema.json"):
        schema = json.loads(path.read_text(encoding="utf-8"))
        registry = registry.with_resource(schema["$id"], referencing.Resource.from_contents(schema))
    schema = json.loads((ROOT / "protocol" / "policy.schema.json").read_text(encoding="utf-8"))
    errors = sorted(jsonschema.Draft202012Validator(schema, registry=registry).iter_errors(policy), key=lambda e: list(e.path))
    if errors:
        raise NotValid(f"the policy does not fit policy.schema.json: {'/'.join(map(str, errors[0].path))}: {errors[0].message}")


def leaves(value, path=()):
    """The paths of the fields a policy holds: a list or a scalar is one field, an object is its fields."""
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            yield from leaves(inner, path + (key,))
    elif path:
        yield path


VERSION = "0.2"


def reduce(policy: dict) -> dict:
    if policy.get("policy") != VERSION:
        raise NotValid(f"policy version {policy.get('policy')!r}: the status rules know {VERSION} only")
    floors = dict(FLOOR_DEFAULTS)
    rules = policy.get("separation", {}).get("floor", {})
    floors.update({kind: entry["level"] for kind, entry in rules.items()})
    not_applied = sorted({".".join(p) for p in leaves(policy) if p not in APPLIED}, key=sort_key)
    gates = policy.get("gates", {})
    # Decision 0055 rule 1: the line the policy names, or the schema's default, which a kernel compares with the
    # line the site read the reference policy from.
    result = {"required": policy.get("required", {}).get("intents", []), "min_hard_gates": gates.get("min_hard", 1),
              "floors": floors, "not_applied": not_applied, "reference": policy.get("reference", DEFAULT_REFERENCE)}
    result.update({key: gates[key] for key in ("varying", "max_deferred_days") if key in gates})
    result.update({field: rules[kind]["source"] for kind, field in SOURCES.items() if "source" in rules.get(kind, {})})
    # Decision 0055 rule 4 reads the non-vacuity minimum, so it is projected as written;
    # absent, it stays absent and the status rules read it as false.
    minimum = policy.get("minimum", {})
    if "non_vacuity" in minimum:
        result["non_vacuity"] = minimum["non_vacuity"]
    # Decision 0094 rule 5 reads the isolation minimum in the same way; absent, it asks for nothing.
    if "isolation" in minimum:
        result["min_isolation"] = minimum["isolation"]
    # Decision 0097 rule 1 compares this with the level that a criterion shows. A gate left out asks for nothing.
    if "shown" in minimum:
        result["min_shown"] = minimum["shown"]
    # Last, so that whoever catches this knows that nothing else was wrong.
    if "strength_rank" in minimum:
        raise Retired
    return result


def from_bytes(raw: bytes, *, check_schema: bool) -> dict:
    document = tomllib.loads(raw.decode("utf-8"))
    if check_schema:
        validate(without_retired(document))
    return {**reduce(document), "authored_identity": "sha256:" + hashlib.sha256(raw).hexdigest()}


def self_test() -> list[str]:
    problems = []
    try:
        import jsonschema  # noqa: F401
    except ImportError:
        raise NotValid("the jsonschema package is needed to check the policy against its schema") from None
    good = {"policy": "0.2", "required": {"intents": ["i1"], "obligations": [{"binding": "b", "name": "o"}]},
            "gates": {"min_hard": 2, "max_deferred_days": 30, "varying": {"min_runs": 3, "min_agree_percent": 67}}, "separation": {"floor": {"confirm-baseline": {"level": "apart"}}}}
    try:
        validate(good)
    except NotValid as err:
        problems.append(f"a policy that fits the schema is refused: {err}")
    for name, bad in (("a misspelt floor kind", {"policy": "0.2", "separation": {"floor": {"confirm_baseline": {"level": "apart"}}}}),
                      ("a misspelt gate", {"policy": "0.2", "gates": {"min-hard": 5}}),
                      ("a level not on the scale", {"policy": "0.2", "separation": {"floor": {"match-check": {"level": "Apart"}}}}),
                      ("no version", {"required": {"intents": ["i1"]}}),
                      ("a level asked of a gate that is none", {"policy": "0.2", "minimum": {"shown": {"Hard": "bounded"}}}),
                      ("a level that is a rank", {"policy": "0.2", "minimum": {"shown": {"hard": "exhaustive"}}}),
                      ("a least rank, which is gone", {"policy": "0.2", "minimum": {"strength_rank": "bounded"}}),
                      ("required obligations given as text", {"policy": "0.2", "required": {"obligations": "o1"}})):
        try:
            validate(bad)
            problems.append(f"{name} is accepted")
        except NotValid:
            pass
    reduced = reduce(good)
    want = {"required": ["i1"], "min_hard_gates": 2,
            "floors": {"grant-amendment": "helper", "change-policy": "helper", "close-deferred": "helper", "confirm-baseline": "apart",
                       "match-check": "self"},
            "not_applied": ["required.obligations"], "max_deferred_days": 30,
            "varying": {"min_runs": 3, "min_agree_percent": 67}, "reference": "main"}
    if reduced != want:
        problems.append(f"the reduced policy is {reduced}, not {want}")
    close = {"policy": "0.2", "separation": {"floor": {"close-deferred": {"level": "apart", "source": "attested"}}}}
    validate(close)
    projected = reduce(close)
    if (projected["floors"]["close-deferred"], projected.get("deferred_observation_source"), projected["not_applied"]) != (
            "apart", "attested", []):
        problems.append("the deferred observation floor is not fully projected")
    # Decision 0055 rule 3 reads the match-check floor, so its level is applied; its source is not.
    match = {"policy": "0.2", "separation": {"floor": {"match-check": {"level": "apart"}}}}
    validate(match)
    projected = reduce(match)
    if (projected["floors"]["match-check"], projected["not_applied"]) != ("apart", []):
        problems.append("the match-check floor level is not applied")
    sourced = {"policy": "0.2", "separation": {"floor": {"match-check": {"level": "apart", "source": "attested"}}}}
    validate(sourced)
    if reduce(sourced)["not_applied"] != ["separation.floor.match-check.source"]:
        problems.append("the match-check floor source, which no rule reads, is not named as not applied")
    # Decision 0055 rule 4 reads minimum.non_vacuity, so it is applied on and off.
    for value in (True, False):
        stated = {"policy": "0.2", "minimum": {"non_vacuity": value}}
        validate(stated)
        projected = reduce(stated)
        if (projected.get("non_vacuity"), projected["not_applied"]) != (value, []):
            problems.append(f"minimum.non_vacuity={value} is not applied")
    for word in ("enforced", "best-effort", "none"):
        stated = {"policy": "0.2", "minimum": {"isolation": word}}
        validate(stated)
        projected = reduce(stated)
        if (projected.get("min_isolation"), projected["not_applied"]) != (word, []):
            problems.append(f"minimum.isolation={word} is not applied")
    # Decision 0097 rule 1 reads a level for each gate. An empty table asks for nothing, and so does an empty [minimum].
    for shown in ({gate: word} for gate in ("hard", "soft", "deferred") for word in ("proven", "bounded", "sampled", "observed", "asserted", "none")):
        stated = {"policy": "0.2", "minimum": {"shown": shown}}
        validate(stated)
        projected = reduce(stated)
        if (projected.get("min_shown"), projected["not_applied"]) != (shown, []):
            problems.append(f"minimum.shown {shown} is not applied")
    every = {"non_vacuity": True, "isolation": "enforced", "shown": {"hard": "bounded", "soft": "sampled", "deferred": "asserted"}}
    for minimum, want in (({"shown": {}}, {"min_shown": {}}), ({}, {}),
                          (every, {"non_vacuity": True, "min_isolation": "enforced", "min_shown": every["shown"]})):
        validate({"policy": "0.2", "minimum": minimum})
        if reduce({"policy": "0.2", "minimum": minimum}) != {**reduce({"policy": "0.2"}), **want}:
            problems.append(f"minimum {minimum} does not reduce to {want}")
    # Rule 4: the least rank is gone. Whoever still asks for one is told what to ask for, and hears of any other fault first.
    unread = b'policy = "0.2"\n[minimum]\nstrength_rank = "bounded"\n'
    for beside in (b"", b"non_vacuity = true\n", b'isolation = "enforced"\n[minimum.shown]\nhard = "bounded"\n'):
        for check_schema in (True, False):
            try:
                from_bytes(unread + beside, check_schema=check_schema)
                problems.append(f"a policy that asks for a least rank is accepted, checked against the schema: {check_schema}")
            except NotValid as err:
                if not isinstance(err, Retired) or "`minimum.shown`" not in str(err):
                    problems.append(f"a policy that asks for a least rank is refused without the words to use instead: {err}")
    for raw, names in ((unread + b'isolation = "Enforced"\n', "minimum/isolation"), (unread.replace(b"0.2", b"0.1"), "0.1"),
                       (b"min_hard = 2\n" + unread, "min_hard")):
        try:
            from_bytes(raw, check_schema=True)
            problems.append(f"a policy with a fault at {names}, beside a least rank, is accepted")
        except NotValid as err:
            if isinstance(err, Retired) or names not in str(err):
                problems.append(f"a policy with a fault at {names}, beside a least rank, is refused for something else: {err}")
    # Written out, not read from FLOOR_DEFAULTS: what this tool fills in overrides the kernels' own defaults.
    if reduce({"policy": "0.2"}) != {"required": [], "min_hard_gates": 1, "not_applied": [], "reference": "main",
                                     "floors": {"confirm-baseline": "helper", "close-deferred": "helper", "grant-amendment": "helper",
                                                "change-policy": "helper", "match-check": "self"}}:
        problems.append("an empty policy does not reduce to its defaults")
    if reduce({"policy": "0.2", "x-note": "hi"})["not_applied"] != ["x-note"]:
        problems.append("an x- field is not named as not applied")
    # Decision 0055 rule 1 reads reference: it is applied and projected as written, and as main when left out.
    for written, want in (({"reference": "release"}, "release"), ({}, "main")):
        stated = {"policy": "0.2", **written}
        validate(stated)
        projected = reduce(stated)
        if (projected.get("reference"), projected["not_applied"]) != (want, []):
            problems.append(f"reference {written or 'left out'} is not projected as {want}")
    # Decision 0055 rule 6: every kind of floor the schema knows is read by a rule now, so none is named, whether
    # the policy writes its level or leaves it to the default. A source no rule reads is still named.
    schema = json.loads((ROOT / "protocol" / "policy.schema.json").read_text(encoding="utf-8"))
    kinds = schema["properties"]["separation"]["properties"]["floor"]["properties"]
    for kind in kinds:
        written = {"policy": "0.2", "separation": {"floor": {kind: {"level": "apart"}}}}  # no kind has this for its default
        validate(written)
        projected = reduce(written)
        if (projected["floors"][kind], projected["not_applied"]) != ("apart", []):
            problems.append(f"the {kind} floor, which a rule reads, is named as not applied or not projected")
        if any(name.startswith(f"separation.floor.{kind}") for name in reduce({"policy": "0.2"})["not_applied"]):
            problems.append(f"the defaulted {kind} floor is named as not applied")
    # Decision 0074 reads both parts of the change-policy floor. Without the source, a reference would ask for less than it says.
    sourced = {"policy": "0.2", "separation": {"floor": {"change-policy": {"level": "apart", "source": "attested"}}}}
    validate(sourced)
    projected = reduce(sourced)
    if (projected.get("change_policy_source"), projected["not_applied"]) != ("attested", []):
        problems.append("the change-policy floor's source, which a rule reads, is named as not applied or not projected")
    try:
        reduce({"policy": "9.9"})
        problems.append("a policy version the status rules do not know is reduced")
    except NotValid:
        pass
    for raw, changed in (
        (b'policy = "0.2"\n[[required.obligations]]\nbinding = "b"\nname = "old"\n',
         b'policy = "0.2"\n[[required.obligations]]\nbinding = "b"\nname = "new"\n'),
        (b'policy = "0.2"\n[accept]\nproviders = ["first"]\n',
         b'policy = "0.2"\n[accept]\nproviders = ["second"]\n'),
    ):
        prior, current = (from_bytes(data, check_schema=True) for data in (raw, changed))
        old_identity, new_identity = prior.pop("authored_identity"), current.pop("authored_identity")
        if (prior != current or not current["not_applied"]
                or old_identity != "sha256:" + hashlib.sha256(raw).hexdigest()
                or new_identity != "sha256:" + hashlib.sha256(changed).hexdigest()
                or old_identity == new_identity):
            problems.append("editing an unapplied authored policy field must change the authored identity")
    return problems


def main() -> int:
    if len(sys.argv) == 2 and "--self-test" in sys.argv:
        try:
            problems = self_test()
        except NotValid as err:
            print(f"COULD NOT RUN {err}")
            return 2
        for p in problems:
            print("PROBLEM", p)
        print("policy input:", "FAILED" if problems else "every planted fault caught")
        return 1 if problems else 0
    try:
        reduced = from_bytes(pathlib.Path(sys.argv[1]).read_bytes(), check_schema=True)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, NotValid) as err:
        print(json.dumps({"refused": "bad-policy", "detail": str(err)}))
        return 1
    print(json.dumps(reduced, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
