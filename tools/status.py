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
import canonical  # noqa: E402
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
                                   **({"defect_of": o["defect_of"]} if isinstance(o.get("defect_of"), str) else {}),
                                   # What a conformance check compares with what, for whoever shows a level that it gave (decision 0100, rule 9).
                                   **({role: o[role] for role in host.ROLES} if "mapping" in o else {})}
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


def render(judged: dict, report: dict, torn: bool, entries: int, note: str) -> str:
    """The report as a table. `judged` is what the kernel was asked: only there stands what a conformance check compares with what."""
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
        credit = given_by({"judged": judged, "report": report}, ident, shown.get("weakest_criterion"), shown.get("level", "none"))
        below = f" and {asked['below_floor']} below the floor" if asked.get("below_floor") else ""
        lines.append(f"{ident}  {item['status']} · gates: {gates['hard']} hard, {gates['soft']} soft, {gates['deferred']} deferred"
                     f" ({gates['deferred_open']} open) · met: {score['met']} of {score['of']}"
                     f" · shown: {shown.get('level', '?')} (weakest: criterion {shown.get('weakest_criterion', '?')}{printable_label(f', {credit}') if credit else ''})"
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


def conformance_checks(report: dict, intent: str, ident: str) -> dict[str, dict]:
    """The checks of a criterion that compare code with a specification (decision 0100, rule 9). Each has the level that it reaches for this
    criterion by the report's own word, the methods by which it got there, the files of its specification, and the check that it is planted in,
    if it is. There are no methods where the report names none for that level: a result can state a level alone, and the method of a weaker one
    beside it isn't how the check got there. A check over several runs has its level from a rule, whatever its methods reach. A deferred
    criterion gets its level from an observation, so none of its checks stands behind that."""
    judged, found = report["judged"].get("obligations", {}), report["report"].get("obligations", {})
    sampled, compared = report["judged"]["intents"][intent]["criteria"][ident].get("varying", {}), {}
    for link, level in report["report"]["intents"][intent].get("check_levels", {}).get(ident, {}).items():
        if "mapping" in judged.get(link, {}):
            ways = found.get(link, {}).get("strength", [])
            explained = level != "none" and (link in sampled or [host.LEVEL_OF_RANK[way["rank"]] for way in ways[:1]] == [level])
            compared[link] = {"level": level, "methods": [way["class"] for way in ways if way["rank"] == ways[0]["rank"]] if explained else [],
                              "specified_by": judged[link]["specified_by"], **{field: judged[link][field] for field in ("defect_of",) if field in judged[link]}}
    return compared


def by_conformance(compared: dict[str, dict]) -> dict[str, str]:
    """The words of each of these checks for its level: by which methods, and against which specification. Each speaks for itself, because the
    files of two checks in one list would say that each was held against all of them. A planted mistake that was noticed is no code that conforms.
    It says nothing where its own check is among them and tells the same."""
    says = {}
    for name, told in compared.items():
        parent = told.get("defect_of")
        if parent is None or {**compared.get(parent, {}), "defect_of": parent} != told:
            methods = " and ".join(told["methods"]) or "a method that the report does not name"
            says[name] = f"{'conformance:' if parent is None else 'a planted mistake noticed by'} {methods} against {some_of(told['specified_by'])}"
    return says


def given_by(report: dict, intent: str, ident: str | None, level: str) -> str:
    """Which conformance checks gave a criterion this level: those that reach just as much, each with its words. The check of the code stands before
    the mistakes planted in it. Nothing, if there is none: then something else gave the level, a weaker test or a rule that allows no more."""
    if level == "none" or ident is None:
        return ""
    compared = {name: told for name, told in conformance_checks(report, intent, ident).items() if told["level"] == level}
    says = [f"check {name}, {words}" for name, words in sorted(by_conformance(compared).items(), key=lambda item: ("defect_of" in compared[item[0]], item[0]))]
    return "; ".join(says[:NAMED]) + (f"; and {len(says) - NAMED} more" if len(says) > NAMED else "")


def levels_told(report: dict, intent: str) -> dict[str, str]:
    """The level that each criterion of an intent shows, for a line about all of them. The conformance checks that gave a level stand behind it."""
    return {name: level + (f" ({credit})" if (credit := given_by(report, intent, name, level)) else "")
            for name, level in report["report"]["intents"][intent]["criterion_levels"].items()}


def too_low(told: dict, policy: str, compared: dict[str, dict] | None = None) -> str:
    """The level a criterion shows, the one that the policy, by the name given here, asks for, and what lies behind the difference: the weakest
    checks by name, how many more there are, and each rule. A conformance check, of which `compared` tells, says how it reached its level.
    Among equals it stands first, so that no number of other checks hides it."""
    compared = compared or {}
    checks = sorted(told["checks"].items(), key=lambda item: (project_status.SCALE.index(item[1]), item[0] not in compared, item[0]))
    named, more = dict(checks[:NAMED]), len(checks) - NAMED
    says = by_conformance({name: compared[name] for name in named if name in compared})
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
                why.append(f"criterion {ident} of intent {name} {too_low(told, 'the policy', conformance_checks(report, name, ident))}")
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


def counts_for(report: dict, intent: str, ident: str, criterion: dict, link: str, loose: dict[str, str]) -> bool:
    """Whether a check counts as passed for a criterion. Its samples have to agree, if it is judged over several runs, and otherwise its results
    have to pass, with the isolation that the policy asks for. If the policy asks that a mistake planted for it was noticed, both need that too."""
    found, asks = report["report"]["obligations"].get(link, {}), report["judged"]["policy"].get("non_vacuity") is True
    if asks and found.get("non_vacuous", "shown") != "shown":
        return False
    if link in criterion.get("varying", {}):
        return report["report"]["intents"][intent].get("varying_samples", {}).get(ident, {}).get(link, {}).get("verdict") == "passed"
    return found.get("status") == "passed" and link not in loose


def results_of(judged: dict) -> list[dict]:
    """The results that the ledger holds for this platform, from a writer that counts, each under the key of what it says it judged.
    The kernel passes over every other row, and its report doesn't say which those are. So the same is compared here."""
    here, writers = judged["self"]["platform"], [judged["self"]["writer"], *judged["policy"].get("trusted_writers", [])]

    def counts(row) -> bool:
        if not isinstance(row, dict) or not isinstance(row.get("obligation"), str) or not isinstance(row.get("preimage"), dict):
            return False
        looked = row.get("reach", {"finished": True})  # a pass that says it stopped early is none
        ended = row.get("verdict") == "failed" or row.get("verdict") == "passed" and isinstance(looked, dict) and looked.get("finished") is True
        return ended and row.get("platform") == here and row.get("writer") in writers and row.get("core_key") == canonical.identity(row["preimage"])
    rows = [step["do"]["append"]["body"] for step in judged.get("steps", []) if step["do"].get("append", {}).get("kind") == "evidence"]
    return [row for row in rows if counts(row)]


def levels_by_results(report: dict) -> dict[str, str] | None:
    """The level that each check has by its results, worked out from them once more (conformance/README.md, "Obligations" and "An isolation minimum").
    A pass counts under the key that the check has now, and where some of those reach the policy's isolation minimum, only they decide. The strongest level
    that one of them states is the check's. One that states none, or one off the scale, states `asserted`. None for a report that doesn't say which results
    there were."""
    judged, scale, rank = report["judged"], project_status.SCALE, project_status.isolation_rank
    if "steps" not in judged:
        return None
    keys, best = {link: canonical.identity(item["preimage"]) for link, item in judged["obligations"].items()}, {}
    for row in results_of(judged):
        if row["verdict"] == "passed" and row["core_key"] == keys.get(row["obligation"]):
            level = row["level"] if row.get("level") in scale else "asserted"
            enough = rank(row.get("isolation")) >= rank(judged["policy"].get("min_isolation"))
            best[row["obligation"]] = max(best.get(row["obligation"], (False, 0)), (enough, scale.index(level)))
    return {link: scale[at] for link, (_, at) in best.items()}


def lacks_only_a_level(report: dict, intent: str, ident: str, criterion: dict, loose: dict[str, str]) -> bool:
    """Whether a criterion has what its gate calls for, whatever level it shows (decision 0097, rule 1): an observation has closed a
    deferred one, and any other has a check, and each of its checks counts as passed for it."""
    if gate_in_force(criterion) == "deferred":
        return report["report"]["intents"][intent].get("deferred_schedule", {}).get(ident, {}).get("state") == "observed"
    return bool(criterion["checked_by"]) and all(counts_for(report, intent, ident, criterion, link, loose) for link in criterion["checked_by"])


def level_follows(report: dict, intent: str, ident: str, criterion: dict, loose: dict[str, str], by_results: dict[str, str] | None) -> bool:
    """Whether all that a report says about the level of a criterion fits together (decisions 0097 and 0100). A check that doesn't count for it
    reaches nothing, one over several runs what samples can show, and any other the level that its results give it. From the levels of the checks and
    the rules this works out what the criterion shows, what it would show if somebody had looked at code, and what `below_minimum` says, and
    compares. One thing stands nowhere else in a report: whether a match of the criterion is below the policy's floor. Where too few acts are apart
    for all of its matches, one is. Where it stays open, either answer may fit. An earlier kernel's report doesn't say what the checks reach, so
    there a level is only held against the most that the rules allow."""
    result, policy, scale = report["report"]["intents"][intent], report["judged"]["policy"], project_status.SCALE
    shown, told, no_code = result.get("criterion_levels", {}).get(ident), result.get("below_minimum", {}), result.get("no_code_checked", {}).get(ident)
    if shown is None:
        return ident not in told
    closed, whole = gate_in_force(criterion) == "deferred", lacks_only_a_level(report, intent, ident, criterion, loose)
    links, varying, says_each = criterion["checked_by"], criterion.get("varying", {}), "check_levels" in result
    known = {link: "none" if not counts_for(report, intent, ident, criterion, link, loose) else "sampled" if link in varying
             else None if by_results is None else by_results.get(link, "none") for link in ([] if closed else links)}
    each = result["check_levels"].get(ident, {}) if says_each else {link: level or scale[-1] for link, level in known.items()}
    if (not isinstance(each, dict) or each.keys() != known.keys() or closed and no_code is not None
            or any(level not in scale or known[link] not in (None, level) for link, level in each.items())):
        return False
    grades, apart, asked = project_status.LEVELS, result.get("separation", {}), policy.get("min_shown", {}).get(gate_in_force(criterion), "none")
    floor, less = grades.index(policy.get("floors", {}).get("match-check", "self")), scale[:scale.index(asked)]
    maybe_low = bool(links) and apart.get("weakest") in grades[:floor]
    too_few = maybe_low and floor >= grades.index("apart") and apart.get("apart_or_better", len(links)) < len(links)
    for low in [True] if too_few else [False, True] if maybe_low else [False]:
        holds = {"exception": ident in result.get("amended_criteria", {}), "match-check": low, "observation": closed,
                 "varying": any(link in varying for link in each), "no-code-checked": no_code is not None and not no_code["declared"]}
        reaches = "asserted" if closed and whole else min(each.values(), key=scale.index, default="none")
        reaches = min([reaches, *(CAPS[word][0] for word in ("exception", "match-check") if holds[word])], key=scale.index)
        shows = "none" if holds["no-code-checked"] else reaches
        below = {"level": shows, "asked": asked, "checks": {link: level for link, level in each.items() if level in less},
                 "capped_by": [word for word, (allows, _) in CAPS.items() if holds[word] and allows in less]} if whole and shows in less else None
        if not says_each:
            fits = scale.index(shown) <= scale.index(shows) and ident not in told
        else:
            fits = shown == shows and (no_code is None or no_code["level"] == reaches) and (ident in told) == (below is not None) and told.get(ident) == below
        if fits:
            return True
    return False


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
    compares = any("mapping" in item for item in judged.get("obligations", {}).values())
    intents, effective, by_results = [], {}, levels_by_results(report)
    for ident, intent in sorted(judged["intents"].items()):
        result = native["intents"][ident]
        original = intent["criteria"]
        amended = result.get("amended_criteria", {})
        if not amended.keys() <= original.keys():
            raise ValueError(f"{ident} has an amendment for an unknown criterion")
        criteria = effective[ident] = {**original, **amended}
        levels = result.get("criterion_levels", {})
        if ("criterion_levels" in result or "check_levels" in result or asked) and (
                levels.keys() != criteria.keys() or not set(levels.values()) <= set(project_status.SCALE)):
            raise ValueError(f"{ident} has an incomplete or invalid criterion level map")
        # What each check reaches says whose level it is. So it has to be there where the policy asks for levels, and where a check compares code with
        # a specification (decision 0100, rule 9). A deferred criterion doesn't stand there: it gets its level from an observation.
        reached = result.get("check_levels")
        if ("check_levels" in result or asked or compares) and (
                not isinstance(reached, dict) or reached.keys() != {name for name, criterion in criteria.items() if gate_in_force(criterion) != "deferred"}):
            raise ValueError(f"{ident} has an incomplete or invalid map of what its checks reach")
        if "shown" in result and "criterion_levels" in result:
            weakest = min(levels.values(), key=project_status.SCALE.index, default="none")
            first = min((name for name, level in levels.items() if level == weakest), key=lambda name: name.encode("utf-16-be"), default=None)
            if result["shown"] != {"level": weakest, "weakest_criterion": first}:
                raise ValueError(f"{ident} shows another criterion or level in its headline than its weakest one")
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
            if not level_follows(report, ident, name, criterion, loose, by_results):
                raise ValueError(f"{ident} criterion {name}: what the report says about its level doesn't follow from the rest of it")
            if compared := conformance_checks(report, ident, name):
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
    if any("mapping" in item for item in asked.get("obligations", {}).values()) and not all("check_levels" in item for item in report["intents"].values()):
        raise SystemExit("this kernel does not say what each check reaches, so nobody can tell which level a conformance check gave; no status is reported")
    if not args.json:
        print(render(asked, report, False, len(entries), note))
        return 0
    for ident, item in report["intents"].items():
        if compared := {name: told for name in asked["intents"][ident]["criteria"] if (told := conformance_checks({"judged": asked, "report": report}, ident, name))}:
            item["conformance"] = compared
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
