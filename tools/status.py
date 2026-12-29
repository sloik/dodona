"""Report the status of this project from its ledger. Stage-0 helper (decision 0026).

    python tools/status.py --ledger FILE --writer NAME [--json] [--as-of UTC-SECOND] [--policy-ref REF] --kernel CMD...
    python tools/status.py --from-native-report FILE [--unshown-only]

--ledger may be repeated; the owner's ledger in the repository is always read
too. --policy-ref names the protected branch the policy is read from
(origin/main unless given). --from-native-report reads a completed native
status JSON document and lists which effective criteria lack evidence, and
what keeps a project that is not passed from it. It also names the tools that
the report says no check was given.
--unshown-only emits just the project-wide criteria_not_shown array in a JSON object.

It gathers what a kernel needs and judges nothing itself: the intents and
their criteria from intents/, the bar from policy.toml, the obligations and
the inputs each depends on as things stand now (asked of the provider), and
the entries of the ledger (read by the kernel). The kernel works out every
status. The rules are the status rules in conformance/README.md. Its keys hold
every tool that the site pins, so where a constraint rules one of them out
(decision 0092) it reports nothing. A kernel's own `status` does.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import tomllib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import host  # noqa: E402
import intents as intents_tool  # noqa: E402
import project_status  # noqa: E402

ROOT = host.ROOT
OWNER_LEDGER = ROOT / "records" / "owner.ledger"


def unclear(text: str) -> str | None:
    """Why an intent's text could be read two ways, or None. The rules are in tools/intents.py."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "0000-probe.md"
        path.write_text(text, encoding="utf-8")
        try:
            intents_tool.read(path)
        except intents_tool.Unreadable as err:
            return str(err)
    return None


def read_intents(bindings: dict[str, str] | None, folder: pathlib.Path | None = None) -> dict:
    """Read Markdown intents against a mapping from obligation name to binding.

    None reads only the topology and gates. An empty mapping still judges
    whether declared varying patterns match an obligation.
    """
    intents, parents = {}, {}
    for path in sorted((folder or ROOT / "intents").glob("[0-9]*.md")):
        try:
            fields, items, text = intents_tool.read(path)
            resolved = [intents_tool.resolved_checks(item, bindings) if bindings is not None else {} for item in items]
        except intents_tool.Unreadable as err:
            raise SystemExit(f"{path.name} cannot be read one way only: {err}") from None
        ident = fields["id"].strip('"')
        if ident in intents:
            raise SystemExit(f"{path.name} has the id {ident} of another intent file; no status is reported")
        criteria = {}
        for item, matches in zip(items, resolved, strict=True):
            criterion = {"words": item["words"], "gate": item["gate"], "checked_by": list(matches)}
            varying = {name: dict(counts, binding=bindings[name]) for name, counts in matches.items() if counts is not None}
            criterion.update({key: item[key] for key in ("condition", "limit_days") if key in item})
            if "not_applicable" in item:
                criterion["not_applicable"] = project_status.canonical_sorted(item["not_applicable"])
            if varying:
                criterion["varying"] = varying
            criteria[item["id"]] = criterion
        intents[ident] = {"owner": fields.get("owner", ""), "worker": fields.get("worker", ""), "children": [],
                          "words": text, "criteria": criteria}
        parents[ident] = fields.get("parent", "").strip('"')
    for ident, parent in parents.items():
        if parent in intents:
            intents[parent]["children"].append(ident)
    return intents


def intent_file(intent_id: str) -> str | None:
    """The file of one intent, by the id in its front matter."""
    for path in sorted((ROOT / "intents").glob("[0-9]*.md")):
        if intents_tool.read(path)[0]["id"].strip('"') == intent_id:
            return path.relative_to(ROOT).as_posix()
    return None


def written_criteria(intent_id: str) -> list[dict]:
    """The criteria of one intent as its front matter gives them, with every field."""
    path = intent_file(intent_id)
    return intents_tool.read(ROOT / path)[1] if path else []


def policy_selection(ref: str) -> tuple[dict, str, dict]:
    """Read the exact policy bytes used for status and compare the working copy."""
    working = (ROOT / "policy.toml").read_bytes()
    git = ["git", "--no-replace-objects", "-C", str(ROOT)]
    try:
        commit = subprocess.run(git + ["rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
                                check=True, capture_output=True, timeout=30).stdout.decode("ascii").strip()
        reference = subprocess.run(git + ["show", f"{commit}:policy.toml"],
                                   check=True, capture_output=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        commit = None
        reference = None

    working_identity = "sha256:" + hashlib.sha256(working).hexdigest()
    reference_identity = None
    if reference is None:
        effective = working
        identity = working_identity
        comparison = "unavailable"
        note = (f"policy: the working copy ({identity}). Not anchored: {ref} could not be read, "
                "so whoever can edit this copy can lower the bar")
    else:
        effective = reference
        reference_identity = "sha256:" + hashlib.sha256(reference).hexdigest()
        identity = reference_identity
        comparison = "same" if working == reference else "differs"
        note = f"policy: as on {ref} at {commit} ({identity})"
        if comparison == "differs":
            note += ". The working copy differs and is not used"

    evidence = {"identity": identity, "working_identity": working_identity, "working_comparison": comparison,
                "reference": {"name": ref, "commit": commit, "identity": reference_identity}}
    return tomllib.loads(effective.decode("utf-8")), note, evidence


def anchored_policy(ref: str) -> tuple[dict, str]:
    """Read the policy selected for the existing ledger and owner callers."""
    policy, note, _ = policy_selection(ref)
    return policy, note

def read_ledgers(paths: list[pathlib.Path], kernel: list[str]) -> list[dict] | None:
    """The entries of each ledger in turn, read by the kernel; None if one is damaged."""
    entries: list[dict] = []
    for path in paths:
        read = host.kernel(kernel, "ledger-read", {"ledger": str(path)})
        if "refused" in read:
            print(f"the ledger {path} is damaged at line {read.get('at')}; no status is reported")
            return None
        if OWNER_LEDGER.exists() and OWNER_LEDGER.resolve() != OWNER_LEDGER.absolute():
            print("records/owner.ledger is a link to somewhere else; no status is reported")
            return None
        if pathlib.Path(path).resolve() == OWNER_LEDGER.resolve():
            # The owner's ledger holds owner acts and delivery times. A result found there was not
            # produced by a run, so it is not read.
            entries += [e for e in read["entries"] if e.get("kind") in ("act", "delivery")]
        else:
            # Owner acts and delivery times count only from the repository's owner ledger, where every
            # one is a reviewed change. An act found anywhere else is not read at all.
            entries += [e for e in read["entries"] if e.get("kind") not in ("act", "delivery")]
    return entries


def scenario(ledger_entries: list[dict], writer: str, policy: dict) -> dict:
    tools, _ = host.lock_tools()
    session = host.Session([sys.executable, str(ROOT / "providers" / "tlc" / "provider.py")], ROOT, [])
    try:
        declared = tomllib.loads((ROOT / "dodona.toml").read_text(encoding="utf-8")).get("tool", [])
        _, ruled_out = project_status.tools_given("", session.manifest, tools, declared)
        if ruled_out:
            why = ", ".join(f"{entry['tool']} {entry['version']} (the {entry['by']} asks for {entry['constraint']})" for entry in ruled_out)
            raise SystemExit(f"no check may use {why}; no status is reported")
        found, files = host.list_project(session, ROOT)
        # Decision 0055 rule 4: a planted defect names the obligation it guards.
        obligations = {o["name"]: {"preimage": host.preimage(o, host.inputs_of(o, files), tools, session.manifest),
                                   **({"defect_of": o["defect_of"]} if isinstance(o.get("defect_of"), str) else {})}
                       for o in found}
    finally:
        session.close()
    rules = policy.get("separation", {}).get("floor", {})
    floors = {kind: entry["level"] for kind, entry in rules.items()}
    close = rules.get("close-deferred", {})
    gates = policy.get("gates", {})
    return {"kind": "status", "name": "this-project",
            "self": {"writer": writer, "platform": host.platform_name()},
            "policy": {"min_hard_gates": gates.get("min_hard", 1), "required": policy.get("required", {}).get("intents", []),
                       "trusted_writers": policy.get("trusted_writers", []), "floors": floors,
                       "attestors": policy.get("attestors", {}), "makes": policy.get("makes", []),
                       **{key: gates[key] for key in ("varying", "max_deferred_days") if key in gates},
                       **({"deferred_observation_source": close["source"]} if "source" in close else {}),
                       **{name: policy["minimum"][field] for field, name in (("non_vacuity", "non_vacuity"), ("isolation", "min_isolation"), ("shown", "min_shown"))
                          if field in policy.get("minimum", {})}},
            "obligations": obligations, "intents": read_intents({o["name"]: o["binding"] for o in found}),
            "steps": [{"do": {"append": {"kind": e["kind"], "body": e["body"]}}} for e in ledger_entries] or
                     [{"do": {"change": {"obligation": next(iter(sorted(obligations))), "preimage": obligations[next(iter(sorted(obligations)))]["preimage"]}}}]}


def coverage(intents: dict, floor: int) -> dict:
    """Where the hard gates of each intent tree sit (decision 0030).

    The floor is counted over a whole tree, so a child can be delivered with
    fewer hard gates of its own than policy demands. That is the rule; this
    says where it happens, so nobody reads a child's status as meeting the
    floor alone. Each intent is counted once, however it is reached.
    """
    floor = max(floor, 1)
    parent = {c: p for p, it in intents.items() for c in it["children"]}

    def root_of(ident: str) -> str:
        seen = {ident}
        while ident in parent and parent[ident] not in seen:
            ident = parent[ident]
            seen.add(ident)
        return ident

    def below(ident: str) -> set:
        found, todo = set(), [ident]
        while todo:
            here = todo.pop()
            if here not in found and here in intents:
                found.add(here)
                todo.extend(intents[here]["children"])
        return found

    # Hard as the status rules count it: a gate that is not exactly soft or deferred.
    own = {i: sum(1 for c in it["criteria"].values() if c["gate"] not in ("soft", "deferred")) for i, it in intents.items()}
    out = {}
    for ident in intents:
        root = root_of(ident)
        out[ident] = {"own_hard": own[ident], "subtree_hard": sum(own[i] for i in below(ident)),
                      "root": root, "tree_hard": sum(own[i] for i in below(root)), "floor": floor}
        out[ident]["floor_met_only_over_tree"] = ident != root and out[ident]["subtree_hard"] < floor <= out[ident]["tree_hard"]
    thinnest = {}
    for ident, item in out.items():
        best = thinnest.get(item["root"])
        if best is None or (item["own_hard"], ident) < (out[best]["own_hard"], best):
            thinnest[item["root"]] = ident
    return {"intents": out, "thinnest": thinnest}


def printable_label(label: str) -> str:
    """Keep a ledger label on one line of the text report."""
    return "".join(char if char.isprintable() and char != "\\" else repr(char)[1:-1] for char in label)


def render(report: dict, torn: bool, entries: int, note: str) -> str:
    lines = [f"project: {report['project']['status']}", note,
             f"ledger: {entries} entries" + (", ending in an entry that was cut short" if torn else "")
             + (f", {report['rejected']} rejected" if report.get("rejected") else "")]
    tally: dict[str, int] = {}
    for item in report["obligations"].values():
        tally[item["status"]] = tally.get(item["status"], 0) + 1
    lines.append("obligations: " + ", ".join(f"{count} {status}" for status, count in sorted(tally.items())))
    where = report.get("coverage", {"intents": {}, "thinnest": {}})
    for root, ident in sorted(where["thinnest"].items()):
        lines.append(f"thinnest in tree {root}: intent {ident}, {where['intents'][ident]['own_hard']} hard gates of its own")
    for ident, item in sorted(report["intents"].items()):
        gates, score, apart = item["gates"], item["score"], item["separation"]
        shown, asked = item.get("shown", {}), item.get("exceptions", {})
        below = f" and {asked['below_floor']} below the floor" if asked.get("below_floor") else ""
        lines.append(f"{ident}  {item['status']} · gates: {gates['hard']} hard, {gates['soft']} soft, {gates['deferred']} deferred"
                     f" ({gates['deferred_open']} open) · met: {score['met']} of {score['of']}"
                     f" · shown: {shown.get('level', '?')} (weakest: criterion {shown.get('weakest_criterion', '?')})"
                     f" · exceptions: {asked.get('counted', '?')}{below}"
                     f" · separation: {apart['weakest']} ({apart['act']}), {apart['apart_or_better']} of {apart['of']} acts apart or better")
        if "independence_verified" in apart:
            independence = "verified" if apart["independence_verified"] else "unverified"
            lines[-1] += f" · independence: {independence}"
        mine = where["intents"].get(ident)
        if mine and mine["floor_met_only_over_tree"]:
            lines[-1] += (f" · floor: {mine['subtree_hard']} hard of its own and below, under the floor of {mine['floor']};"
                          f" met only over tree {mine['root']} ({mine['tree_hard']} hard)")
        elif mine and mine["root"] == ident and mine["tree_hard"] < mine["floor"]:
            lines[-1] += f" · root {ident} has {mine['tree_hard']} hard against the floor of {mine['floor']}"
        for record in asked.get("records", []):
            ticket = printable_label(record["ticket"] or "unlabelled")
            actor = printable_label(record["actor"] or "unknown")
            outcome = "counts" if record["counted"] else "recorded only"
            lines.append(f"  grant {ticket} · actor: {actor} · separation: {record['separation']} · {outcome}")
    return "\n".join(lines)


def too_loose(report: dict) -> dict[str, str]:
    """The passed checks whose runs had less isolation than the policy asks for, each with the words for it. Such a pass counts for no
    criterion, and the pass of a planted defect's check shows nothing (decision 0094, rule 5)."""
    scale, rank = project_status.ISOLATION, project_status.isolation_rank
    asked = rank(report["judged"]["policy"].get("min_isolation"))
    had = {name: rank(found.get("isolation")) for name, found in report["report"]["obligations"].items() if found.get("status") == "passed"}
    return {name: f"isolation {scale[asked]}, and its runs had {scale[level]}" for name, level in had.items() if level < asked}


def rests_on_results(report: dict, intent: str, ident: str, criterion: dict, link: str) -> bool:
    """Whether a criterion still waits for what this check's own results say. One that samples the check stops when its samples are complete,
    and a pass with too little isolation fills none of them (decision 0094, rule 7)."""
    samples = report["report"]["intents"].get(intent, {}).get("varying_samples", {}).get(ident, {})
    return link not in criterion.get("varying", {}) or samples.get(link, {}).get("verdict", "pending") == "pending"


def not_shown(report: dict, link: str) -> str:
    """What is wrong with the checks of the mistakes that are planted for this one."""
    planted = [name for name, item in report["judged"].get("obligations", {}).items() if item.get("defect_of") == link]
    passed = [report["report"]["obligations"].get(name, {}).get("status") == "passed" for name in planted]
    return "a check with a mistake planted for it " + ("had too little isolation" if passed and all(passed) else "has not passed")


# What can allow a criterion less than the policy asks of its gate, whatever its checks reach, in a report's own order (decision 0097):
# the level that each of them allows at most, and the words for it.
CAPS = {"exception": ("asserted", "an accepted exception allows asserted at most"),
        "match-check": ("asserted", "a match below the policy's floor allows asserted at most"),
        "observation": ("asserted", "an observation allows asserted at most"),
        "varying": ("sampled", "a check on something that varies allows sampled at most"),
        "no-code-checked": ("none", "none of its checks looked at code")}


NAMED = 5  # so many checks or files a line names. A goal can rest on a hundred, and the report holds the name of each.


def some_of(names: list[str]) -> str:
    """The first of these names, as many as a line holds, and how many more there are."""
    return ", ".join(names[:NAMED]) + (f" and {len(names) - NAMED} more" if len(names) > NAMED else "")


def conformance_checks(report: dict, criterion: dict) -> dict[str, dict]:
    """Those checks of a criterion that compare code with a specification, each with the files of that specification, the methods and ranks
    of its pass, and the check that it is planted in, if it is (decision 0100, rule 9). A deferred criterion gets its level from an
    observation, so none of its checks stands behind that."""
    judged, found = report["judged"].get("obligations", {}), report["report"].get("obligations", {})
    compared = {}
    for link in [] if gate_in_force(criterion) == "deferred" else criterion["checked_by"]:
        if "mapping" in judged.get(link, {}):
            compared[link] = {"specified_by": judged[link]["specified_by"], **{field: found[link][field] for field in ("strength",) if field in found.get(link, {})},
                              **{field: judged[link][field] for field in ("defect_of",) if field in judged[link]}}
    return compared


def by_conformance(checks: list[dict]) -> str:
    """What such checks say together: by which method, and against which specification. A planted mistake that was noticed is no code that
    conforms. Of a check that passed by several methods the strongest ones count, because its level comes from them."""
    methods: dict[str, set[str]] = {}
    for told in checks:
        ways = told.get("strength", [])
        method = " and ".join(way["class"] for way in ways if way["rank"] == ways[0]["rank"]) or "a method that the report does not name"
        methods.setdefault(method, set()).update(told["specified_by"])
    says = "a planted mistake noticed by" if all("defect_of" in told for told in checks) else "conformance:"
    return f"{says} " + "; ".join(f"{method} against {some_of(sorted(files))}" for method, files in sorted(methods.items()))


def as_it_got_there(told: dict, level: str, sampled: bool) -> dict:
    """A conformance check without its methods, if they don't explain this level of it. A result can state a level and no method, and the method
    of a weaker one beside it isn't how the check got there. A check over several runs has its level from a rule, whatever its methods reach."""
    explained = sampled or [host.LEVEL_OF_RANK[way["rank"]] for way in told.get("strength", [])[:1]] == [level]
    return told if explained else {field: value for field, value in told.items() if field != "strength"}


def given_by(report: dict, intent: str) -> str:
    """What follows the level in the headline of an intent, if a conformance check gave it that level: the criterion, the method and the
    specification. Nothing, if no such check reaches just that level. Then something else gave it: a weaker test, or a rule that allows no more."""
    result = report["report"]["intents"][intent]
    level, ident = result["shown"]["level"], result["shown"]["weakest_criterion"]
    if level == "none" or ident is None:
        return ""
    criterion = result.get("amended_criteria", {}).get(ident) or report["judged"]["intents"][intent]["criteria"][ident]
    compared, sampled = conformance_checks(report, criterion), criterion.get("varying", {})

    def reaches(link: str) -> str:
        """The level of a check. None reaches less than its criterion shows, so one whose methods explain less has a result that names none."""
        by_methods = [host.LEVEL_OF_RANK[way["rank"]] for way in compared[link].get("strength", [])]
        return "sampled" if link in sampled else max([level, *by_methods], key=project_status.SCALE.index)
    checks = [as_it_got_there(told, level, link in sampled) for link, told in compared.items() if reaches(link) == level]
    return f" (criterion {ident}, {by_conformance(checks)})" if checks else ""


def too_low(told: dict, policy: str, compared: dict[str, dict] | None = None, sampled: dict | None = None) -> str:
    """The level a criterion shows, the one that the policy, by the name given here, asks for, and what lies behind the difference: the weakest
    checks by name, how many more there are, and each rule. A conformance check, of which `compared` tells, says how it reached its level, unless
    it is a planted mistake beside its own check, which has said so. Among equals it stands first, so that no number of other checks hides it.
    `sampled` names the checks that are judged over several runs."""
    compared = compared or {}
    checks = sorted(told["checks"].items(), key=lambda item: (project_status.SCALE.index(item[1]), item[0] not in compared, item[0]))
    named, more = dict(checks[:NAMED]), len(checks) - NAMED
    says = {name: by_conformance([as_it_got_there(compared[name], level, name in (sampled or {}))])
            for name, level in named.items() if name in compared and compared[name].get("defect_of") not in named}
    behind = [f"check {name} reaches {level}" + (f" ({says[name]})" if name in says else "") for name, level in named.items()]
    if more > 0:
        behind.append(f"{more} more {'check reaches' if more == 1 else 'checks reach'} less than {told['asked']}")
    behind += [CAPS[word][1] for word in told["capped_by"]]
    return f"shows {told['level']}, and {policy} asks for {told['asked']}: {', '.join(behind)}"


def not_passed_because(report: dict, criteria: dict[str, dict]) -> list[str]:
    """What keeps a project from `passed`, a line for each thing and in the report's own words, by the rule for a project's
    status in conformance/README.md. Empty for a passed project and for no other: who has to look for the reason may miss it."""
    if report["project_status"] == "passed":
        return []
    intents, obligations = report["report"]["intents"], report["report"]["obligations"]
    required = list(dict.fromkeys(report["judged"]["policy"]["required"]))
    why = [] if required else ["the policy requires no intent"]
    why += [f"doubt: {doubt}" for doubt in report["project_doubts"]]
    why += [f"policy states {field}, and no rule applies it" for field in report.get("policy_not_applied", [])]
    for name in required:
        if name not in intents:
            why.append(f"intent {name} is required, and no intent has that id")
        elif intents[name]["status"] not in ("delivered", "fulfilled"):
            why.append(f"intent {name} is {intents[name]['status']}")
    asks = report["judged"]["policy"].get("non_vacuity") is True
    loose = too_loose(report)
    below = [name for name in required if name in intents]
    for name in below:
        for child in report["judged"]["intents"][name].get("children", []):
            if child in intents and child not in below:
                below.append(child)
                if intents[child]["status"] not in ("delivered", "fulfilled"):
                    why.append(f"intent {child} is {intents[child]['status']}, and intent {name} needs it")
        for ident, criterion in sorted(criteria[name].items()):
            told = intents[name].get("below_minimum", {}).get(ident)
            if told and criterion["gate"] not in ("soft", "deferred"):  # those two hold no intent back
                why.append(f"criterion {ident} of intent {name} {too_low(told, 'the policy', conformance_checks(report, criterion), criterion.get('varying', {}))}")
            samples = intents[name].get("varying_samples", {}).get(ident, {})
            for link in [] if criterion["gate"] == "soft" else criterion["checked_by"]:
                found = obligations.get(link, {})
                sampled = link in criterion.get("varying", {})
                verdict = samples.get(link, {}).get("verdict", "pending") if sampled else found.get("status")
                if verdict in ("failed", "conflict"):
                    why.append(f"check {link} is {verdict}: intent {name}, criterion {ident}")
                elif criterion["gate"] != "deferred":
                    lacks = [f"the policy asks for {loose[link]}"] if link in loose and rests_on_results(report, name, ident, criterion, link) else []
                    if asks and verdict == "passed" and found.get("non_vacuous") in ("none-planted", "not-shown"):
                        lacks.append("no mistake is planted for it" if found["non_vacuous"] == "none-planted" else not_shown(report, link))
                    why += [f"check {link} passed and does not count, because {reason}: intent {name}, criterion {ident}" for reason in lacks]
    return why or [f"the project is {report['project_status']}, and the report does not say why"]


def says_no_code(told: object, shown: object) -> bool:
    """Whether these are the words of a report on a criterion that no check of code stands behind (decision 0099): the level that
    what its checks did look at reaches, and whether its owner's declaration counts. It shows that level only if it does."""
    return (isinstance(told, dict) and told.keys() == {"level", "declared"} and told["level"] in project_status.SCALE
            and isinstance(told["declared"], bool) and shown == (told["level"] if told["declared"] else "none"))


def gate_in_force(criterion: dict) -> str:
    """The gate that a criterion is judged by. One that nobody can read is hard, as in every kernel."""
    return criterion["gate"] if criterion.get("gate") in project_status.GATES else "hard"


def lacks_only_a_level(report: dict, intent: str, ident: str, criterion: dict, loose: dict[str, str]) -> bool:
    """Whether a criterion has what its gate calls for, whatever level it shows (decision 0097, rule 1): an observation has closed a
    deferred one, and any other has a check, and each of its checks counts as passed for it."""
    result, asks = report["report"]["intents"][intent], report["judged"]["policy"].get("non_vacuity") is True
    if gate_in_force(criterion) == "deferred":
        return result.get("deferred_schedule", {}).get(ident, {}).get("state") == "observed"
    samples = result.get("varying_samples", {}).get(ident, {})
    for link in criterion["checked_by"]:
        found, sampled = report["report"]["obligations"].get(link, {}), link in criterion.get("varying", {})
        if (samples.get(link, {}).get("verdict") if sampled else found.get("status")) != "passed":
            return False
        if asks and found.get("non_vacuous", "shown") != "shown" or link in loose and not sampled:
            return False
    return bool(criterion["checked_by"])


def level_follows(report: dict, intent: str, ident: str, criterion: dict, loose: dict[str, str]) -> bool:
    """Whether the level of a criterion, and what `below_minimum` says of it, follow from the policy and the rest of the report
    (decision 0097). One that lacks more than a level shows none, and no other shows more than a rule allows that holds for it.
    `below_minimum` says nothing, unless the criterion lacks only the level that the policy asks of its gate. Then it gives both
    levels and everything that allows less than the one asked. Two of these things stand nowhere else in a report: the level of an
    ordinary check, and which match is below the policy's floor, unless too few acts are apart for all of the criterion's to reach
    it. For them its word is taken, if the level shown follows from it."""
    result, policy, scale = report["report"]["intents"][intent], report["judged"]["policy"], project_status.SCALE
    shown, asked = result.get("criterion_levels", {}).get(ident), policy.get("min_shown", {}).get(gate_in_force(criterion), "none")
    less, observed, whole = scale[:scale.index(asked)], gate_in_force(criterion) == "deferred", lacks_only_a_level(report, intent, ident, criterion, loose)
    links = [] if observed else criterion["checked_by"]
    varying, no_code = [link for link in links if link in criterion.get("varying", {})], result.get("no_code_checked", {}).get(ident, {"declared": True})
    grades, matches, apart = project_status.LEVELS, len(criterion["checked_by"]), result.get("separation", {})
    floor = grades.index(policy.get("floors", {}).get("match-check", "self"))
    maybe_low = matches > 0 and apart.get("weakest") in grades[:floor]
    too_few = maybe_low and floor >= grades.index("apart") and apart.get("apart_or_better", matches) < matches
    holds = {"exception": ident in result.get("amended_criteria", {}), "match-check": too_few, "observation": observed, "varying": bool(varying),
             "no-code-checked": not no_code["declared"]}
    allowed = [CAPS[word][0] for word in holds if holds[word]] if whole else ["none"]
    if shown is not None and any(scale.index(shown) > scale.index(level) for level in allowed):
        return False
    if shown not in less or not whole:
        return ident not in result.get("below_minimum", {})
    told = result.get("below_minimum", {}).get(ident)
    if not isinstance(told, dict) or told.keys() != {"level", "asked", "checks", "capped_by"} or (told["level"], told["asked"]) != (shown, asked):
        return False
    checks, rules = told["checks"], told["capped_by"]
    if not isinstance(checks, dict) or not isinstance(rules, list) or not all(level in less for level in checks.values()):
        return False
    holds["match-check"] = too_few or maybe_low and "match-check" in rules
    if rules != [word for word, (allows, _) in CAPS.items() if holds[word] and allows in less]:
        return False
    if not checks.keys() <= set(links) or any(checks.get(link) != ("sampled" if "sampled" in less else None) for link in varying):
        return False
    # Without the last rule a criterion that nobody looked at code for reaches another level, and the report gives that one too.
    reached = shown if no_code["declared"] else no_code["level"]
    causes = [*checks.values(), *(CAPS[word][0] for word in rules if word != "no-code-checked")]
    return min(causes, key=scale.index, default=None) == (reached if reached in less else None)


def counts_what_is_met(report: dict, intent: str, criteria: dict[str, dict], loose: dict[str, str]) -> bool:
    """Whether the score and the status of an intent fit its criteria (decision 0097, rule 2). One that is not met, for its level or
    for another reason, is missing in the score, and a hard one keeps the intent from being delivered. A deferred one without its
    observation keeps it from being fulfilled. The score of an intent with children takes in theirs, so there only its bounds count."""
    result, children = report["report"]["intents"][intent], report["judged"]["intents"][intent].get("children", [])
    whole = {name: lacks_only_a_level(report, intent, name, criterion, loose) for name, criterion in criteria.items()}
    unmet = [name for name in criteria if not whole[name] or name in result.get("below_minimum", {})]
    if result["status"] in ("delivered", "fulfilled") and any(gate_in_force(criteria[name]) == "hard" for name in unmet):
        return False
    if result["status"] == "fulfilled" and any(gate_in_force(criteria[name]) == "deferred" and not whole[name] for name in unmet):
        return False
    score = result.get("score")
    return score is None or len(criteria) - len(unmet) <= score["met"] <= score["of"] - len(unmet) and (bool(children) or score["of"] == len(criteria))


def native_criteria(report: dict) -> dict:
    """Summarize the effective criterion evidence already judged by a native kernel."""
    judged = report["judged"]
    native = report["report"]
    if judged["kind"] != "status" or judged["intents"].keys() != native["intents"].keys():
        raise ValueError("the judged and reported intent inventories differ")
    verdicts, loose, asked = {"passed", "failed", "unknown", "conflict"}, too_loose(report), judged["policy"].get("min_shown")
    intents, effective = [], {}
    for ident, intent in sorted(judged["intents"].items()):
        result = native["intents"][ident]
        original = intent["criteria"]
        amended = result.get("amended_criteria", {})
        if not amended.keys() <= original.keys():
            raise ValueError(f"{ident} has an amendment for an unknown criterion")
        criteria = effective[ident] = {**original, **amended}
        levels = result.get("criterion_levels", {})
        if ("criterion_levels" in result or asked) and (
                levels.keys() != criteria.keys() or not set(levels.values()) <= set(project_status.SCALE)):
            raise ValueError(f"{ident} has an incomplete or invalid criterion level map")
        no_code = result.get("no_code_checked", {})
        if not isinstance(no_code, dict) or not all(says_no_code(told, levels.get(name)) for name, told in no_code.items()):
            raise ValueError(f"{ident} says of a criterion that no check of code stands behind it, and its levels say something else")
        below = result.get("below_minimum", {})
        if not isinstance(below, dict) or not below.keys() <= criteria.keys():
            raise ValueError(f"{ident} says that a criterion is below the level the policy asks for, and has no such criterion")
        samples = result.get("varying_samples", {})
        observations = result.get("deferred_schedule", {})
        words, checks, conformance, varying, deferred, unshown = {}, {}, {}, {}, {}, []
        for name, criterion in sorted(criteria.items()):
            if "words" in criterion:
                words[name] = criterion["words"]
            linked = criterion["checked_by"]
            if not isinstance(linked, list) or not all(isinstance(link, str) for link in linked):
                raise ValueError(f"{ident} criterion {name} has invalid check links")

            current = checks[name] = {}
            declarations = criterion.get("varying", {})
            recorded = samples.get(name, {})
            relevant = {link: recorded[link] for link in linked if link in declarations and link in recorded}
            if relevant:
                varying[name] = relevant
            if gate_in_force(criterion) == "deferred":
                if observations.get(name):
                    deferred[name] = observations[name]
            else:
                for link in linked:
                    if link in declarations:
                        sample = relevant.get(link)
                        outcome = sample["verdict"] if sample is not None else "pending"
                        current[link] = "unknown" if outcome == "pending" else outcome
                    else:
                        current[link] = native["obligations"].get(link, {"status": "unknown"})["status"]
                if not set(current.values()) <= verdicts:
                    raise ValueError(f"{ident} criterion {name} has an invalid verdict")
            if not level_follows(report, ident, name, criterion, loose):
                raise ValueError(f"{ident} criterion {name}: what the report says about its level doesn't follow from the rest of it")
            if compared := conformance_checks(report, criterion):
                conformance[name] = compared
            if not lacks_only_a_level(report, ident, name, criterion, loose) or levels.get(name) == "none" or name in below:
                unshown.append(name)
        if not counts_what_is_met(report, ident, criteria, loose):
            raise ValueError(f"{ident} has a score or a status that counts a criterion which is not met")

        row = {"intent": ident, "status": result["status"], "criteria_not_shown": unshown, "checks_by_criterion": checks}
        for field, values in (("criterion_words", words), ("criterion_levels", levels), ("conformance", conformance), ("no_code_checked", no_code), ("below_minimum", below),
                              ("varying_samples", varying), ("deferred_schedule", deferred)):
            if values:
                row[field] = values
        intents.append(row)
    project_unshown = [{"intent": row["intent"], "criterion": name}
                       for row in intents for name in row["criteria_not_shown"]]
    result = {"criteria_not_shown": project_unshown, "project_status": report["project_status"],
              "not_passed_because": not_passed_because(report, effective), "policy_source": report["policy_source"], "project_doubts": report["project_doubts"], "intents": intents}
    if report.get("not_given"):
        result["not_given"] = report["not_given"]
    if "policy_comparison" in report:
        result["policy_comparison"] = report["policy_comparison"]
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", type=pathlib.Path, action="append", default=[],
                    help="a ledger to read; may be repeated. The owner's ledger in the repository is always read too")
    ap.add_argument("--writer")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--as-of", type=int, help="judge deferred deadlines at an explicit UTC second")
    ap.add_argument("--policy-ref", help="the protected branch the policy is read from (default: origin/main)")
    ap.add_argument("--from-native-report", type=pathlib.Path, help="read criterion evidence from this native JSON report")
    ap.add_argument("--unshown-only", action="store_true", help="emit only unshown intent and criterion pairs")
    ap.add_argument("--kernel", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    if args.unshown_only and args.from_native_report is None:
        ap.error("--unshown-only requires --from-native-report")
    if args.from_native_report is not None:
        if (args.ledger or args.writer is not None or args.json or args.policy_ref is not None
                or args.kernel is not None or args.as_of is not None):
            ap.error("--from-native-report cannot be combined with ledger options")
        try:
            native = host.strict_load(args.from_native_report.read_bytes(), limit=None)
            if isinstance(native, dict) and "refused" in native:
                raise ValueError(f"the kernel judged nothing and gave the reason {native['refused']}: {native.get('detail', '')}")
            summary = native_criteria(native)
        except (OSError, KeyError, TypeError, ValueError, AttributeError, host.Refused) as err:
            print(f"native status report refused: {err}", file=sys.stderr)
            return 1
        if args.unshown_only:
            summary = {"criteria_not_shown": summary["criteria_not_shown"]}
        print(json.dumps(summary, indent=2))
        return 0
    if args.writer is None or not args.kernel:
        ap.error("the ledger view requires --writer and --kernel")
    if args.as_of is not None and not 0 <= args.as_of <= 9_007_199_254_740_991:
        ap.error("--as-of must be a nonnegative UTC second within the exact integer range")
    owner = OWNER_LEDGER
    ledgers = ([owner] if owner.exists() and all(p.resolve() != owner.resolve() for p in args.ledger) else []) + args.ledger
    entries = read_ledgers(ledgers, args.kernel)
    if entries is None:
        return 1
    policy, note, comparison = policy_selection(args.policy_ref if args.policy_ref is not None else "origin/main")
    asked = scenario(entries, args.writer, policy)
    if args.as_of is not None:
        asked["as_of"] = args.as_of
    answer = host.kernel(args.kernel, "scenario", asked)
    report = answer["results"][-1]
    report["policy_source"] = note
    report["policy_comparison"] = comparison
    report["coverage"] = coverage(read_intents(None), policy.get("gates", {}).get("min_hard", 1))
    print(json.dumps(report, indent=1, sort_keys=True) if args.json else render(report, False, len(entries), note))
    return 0


if __name__ == "__main__":
    sys.exit(main())
