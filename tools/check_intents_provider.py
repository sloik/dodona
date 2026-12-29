"""Check that the intents provider answers what the stage-0 helper reads (decision 0034).

    python tools/check_intents_provider.py

It asks the model-checker provider for this repository's obligations, asks the intents provider
for the intents with those obligations, and compares what the status rules take from each intent
(owner, worker, children, the whole text, and each criterion's words, gate and obligations) with
what tools/status.py reads. It fails if they differ, if the provider rejects a file, or if no
criterion is checked by any obligation, which would make the comparison show nothing.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import host  # noqa: E402
import intents  # noqa: E402
from project_status import canonical_sorted, varying_links  # noqa: E402
import status  # noqa: E402

ROOT = host.ROOT
# The evidence links of protocol/messages.schema.json, in the order in which it names them.
LINKS = ("specification-code", "code-runs", "runs-world")


def provider_view(root: pathlib.Path) -> tuple[dict, list, dict[str, str]]:
    checker = host.Session([sys.executable, str(root / "providers" / "tlc" / "provider.py")], root, [])
    try:
        found, _ = host.list_project(checker, root)
    finally:
        checker.close()
    files = [host.file_ref(root / p, root) for p in host.claimed(root, host.binding("intents")["match"])]
    asked = {"binding": "intents", "files": files,
             "obligations": sorted(({"binding": o["binding"], "name": o["name"]} for o in found), key=lambda o: (o["binding"], o["name"]))}
    reader = host.Session([sys.executable, str(root / "providers" / "intents" / "provider.py")], root, [])
    try:
        body = reader.ask("intent.index", asked)
    finally:
        reader.close()
    seen = {}
    for it in body["intents"]:
        seen[it["name"]] = {"owner": it["owner"]["id"], "worker": it.get("worker", {}).get("id", ""), "children": sorted(it["children"]),
                            "words": it["text"],
                            "criteria": {c["id"]: {"words": c["statement"], "gate": c["gate"],
                                                   "checked_by": sorted(link["obligation"] for link in c["links"])} for c in it["criteria"]}}
        for c in it["criteria"]:
            item = seen[it["name"]]["criteria"][c["id"]]
            item.update({key: c[key] for key in ("condition", "limit_days") if key in c})
            if "not_applicable" in c:
                item["not_applicable"] = canonical_sorted(c["not_applicable"])
            varying = varying_links(c["links"])
            if varying:
                item["varying"] = varying
    return seen, body["rejected"], {o["name"]: o["binding"] for o in found}


def check_varying_markdown() -> list[str]:
    """The source, displayed table, stage-0 view and real wire answer agree on sampling."""
    problems = []
    first = {"runs": 5, "agree": 4}
    second = {"runs": 7, "agree": 6}
    checks = ["quality/*", "quality/live", "monthly"]
    items = {"id": "1", "words": "Live checks are stable", "gate": "hard", "checks": checks}
    names = ["monthly", "quality/live", "quality/replay"]
    expected = [
        {"binding": "checks", "obligation": "monthly"},
        {"binding": "checks", "obligation": "quality/live", "varying": first},
        {"binding": "checks", "obligation": "quality/replay", "varying": first},
    ]
    with tempfile.TemporaryDirectory() as work:
        root = pathlib.Path(work)
        path = root / "intents" / "0001-probe.md"
        path.parent.mkdir()
        def write(varying):
            row = dict(items, varying=varying)
            path.write_text('---\nid: "0001"\ntitle: Sample\nowner: owner\nworker: worker\ncriteria: '
                            + json.dumps([row]) + '\n---\n\n# Sample\n\n## Criteria\n\n'
                            + intents.table([row]) + "\n", encoding="utf-8")

        def indexed(obligations):
            reader = host.Session([sys.executable, str(ROOT / "providers" / "intents" / "provider.py")], root, [])
            try:
                return reader.ask("intent.index", {"binding": "intents", "files": [host.file_ref(path, root)],
                    "obligations": [{"binding": "checks", "name": name} for name in reversed(obligations + obligations[:1])]})
            finally:
                reader.close()

        write({"quality/*": first, "quality/live": first})
        good = indexed(names)
        if good["rejected"] or not good["intents"] or good["intents"][0]["criteria"][0]["links"] != expected:
            problems.append("Markdown provider does not preserve the varying declaration on every matching link")
        try:
            view = status.read_intents(dict.fromkeys(names, "checks"), path.parent)
        except SystemExit as error:
            problems.append(f"the stage-0 view refuses valid sampling: {error}")
        else:
            c = view["0001"]["criteria"]["1"]
            plans = {name: dict(first, binding="checks") for name in names if name.startswith("quality/")}
            if c.get("varying") != plans or varying_links(expected) != plans:
                problems.append("the stage-0 view drops varying metadata from the confirmation baseline")
            if c["checked_by"] != names:
                problems.append("the varying declaration changes which obligations link to the criterion")
        if "`quality/*` (5 runs, 4 must agree)" not in path.read_text(encoding="utf-8"):
            problems.append("the generated table hides the varying run count or threshold")

        for label, varying in (
            ("an unmatched varying selector", {"quality/*": first}),
            ("conflicting overlap", {"quality/*": first, "quality/live": second}),
            ("an undeclared selector", {"quality/missing": first}),
            ("an impossible threshold", {"quality/*": {"runs": 2, "agree": 3}}),
            ("an empty declaration", {}),
            ("a fractional count", {"quality/*": {"runs": 5.5, "agree": 4}}),
            ("a boolean count", {"quality/*": {"runs": True, "agree": 1}}),
            ("an unsafe count", {"quality/*": {"runs": 9007199254740992, "agree": 1}}),
        ):
            write(varying)
            scoped = ["monthly"] if label == "an unmatched varying selector" else names
            rejected = indexed(scoped)
            if rejected["intents"] or not rejected["rejected"]:
                problems.append(f"Markdown provider accepts {label}")
            try:
                status.read_intents(dict.fromkeys(scoped, "checks"), path.parent)
            except SystemExit:
                pass
            else:
                problems.append(f"the stage-0 view accepts {label}")
            if label == "an unmatched varying selector":
                topology = status.read_intents(None, path.parent)
                if topology["0001"]["criteria"]["1"]["checked_by"]:
                    problems.append("a topology-only read invented matching obligations")
    return problems


def check_scoped_markdown() -> list[str]:
    """Project-scoped selectors (decision 0048): the reader, provider and stage-0 view accept one shape only,
    the table shows every scope, and a criterion without scopes reads and renders as before."""
    problems = []
    checks = ["conformance/claims.test.js*", "out/trace/conformance/claims.test.js*"]
    scopes = {"dodona": [checks[0]], "dodona-trace": [checks[1]]}
    row = {"id": "1", "words": "Claims are covered", "gate": "hard", "checks": checks}
    names = ["conformance/claims.test.js::all", "out/trace/conformance/claims.test.js::all"]
    with tempfile.TemporaryDirectory() as work:
        root = pathlib.Path(work)
        path = root / "intents" / "0001-probe.md"
        path.parent.mkdir()

        def write(item):
            path.write_text('---\nid: "0001"\ntitle: Scoped\nowner: owner\nworker: worker\ncriteria: '
                            + json.dumps([item]) + '\n---\n\n# Scoped\n\n## Criteria\n\n'
                            + intents.table([item]) + "\n", encoding="utf-8")

        def indexed():
            reader = host.Session([sys.executable, str(ROOT / "providers" / "intents" / "provider.py")], root, [])
            try:
                return reader.ask("intent.index", {"binding": "intents", "files": [host.file_ref(path, root)],
                                                   "obligations": [{"binding": "checks", "name": n} for n in names]})
            finally:
                reader.close()

        write(row)
        plain_table = intents.table([row])
        plain = indexed()
        plain_criterion = plain["intents"][0]["criteria"][0] if plain["intents"] else {}
        if "scopes" in plain_criterion or any("patterns" in link for link in plain_criterion.get("links", [])):
            problems.append("Markdown provider adds scope fields to a criterion without scopes")
        write(dict(row, scopes=scopes))
        try:
            intents.read(path)
        except intents.Unreadable as error:
            problems.append(f"the intent reader refuses valid project scopes: {error}")
        answer = indexed()
        if answer["rejected"] or not answer["intents"]:
            problems.append("Markdown provider refuses valid project scopes")
        else:
            criterion = answer["intents"][0]["criteria"][0]
            expected_links = [{"binding": "checks", "obligation": n, "patterns": [p]} for n, p in zip(names, checks, strict=True)]
            if criterion.get("scopes") != scopes or criterion.get("links") != expected_links:
                problems.append("Markdown provider does not answer the authored scopes and the patterns each link matched")
        try:
            status.read_intents(dict.fromkeys(names, "checks"), path.parent)
        except SystemExit as error:
            problems.append(f"the stage-0 view refuses valid project scopes: {error}")
        text = path.read_text(encoding="utf-8")
        for scope, patterns in scopes.items():
            if f"in project `{scope}`: " + ", ".join(f"`{x}`" for x in patterns) not in text:
                problems.append(f"the generated table hides project scope {scope}")
        if intents.table([row]) != plain_table or "in project" in plain_table:
            problems.append("a criterion without scopes renders differently")

        for label, bad in (
            ("an empty scope map", {}),
            ("an empty scope", {"dodona": [], "dodona-trace": [checks[1]]}),
            ("a scoped pattern that is not in checks", {"dodona": [checks[0], "missing*"], "dodona-trace": [checks[1]]}),
            ("a check that no scope selects", {"dodona": [checks[0]]}),
            ("a repeated scoped pattern", {"dodona": [checks[0], checks[0]], "dodona-trace": [checks[1]]}),
            ("a project name that is not plain", {"dodona trace": checks}),
            ("a scope that is not a list", {"dodona": checks[0], "dodona-trace": [checks[1]]}),
            ("a scope map that is a list", [checks]),
        ):
            write(dict(row, scopes=bad))
            try:
                intents.read(path)
            except intents.Unreadable:
                pass
            else:
                problems.append(f"the intent reader accepts {label}")
            refused = indexed()
            if refused["intents"] or not refused["rejected"]:
                problems.append(f"Markdown provider accepts {label}")
            try:
                status.read_intents(dict.fromkeys(names, "checks"), path.parent)
            except SystemExit:
                pass
            else:
                problems.append(f"the stage-0 view accepts {label}")
    return problems


def check_unmatched_markdown() -> list[str]:
    """A criterion without scopes names each pattern that no obligation answers to, once and sorted (decision 0082).
    One with scopes doesn't: the patterns on its links say it, and for each project apart."""
    problems = []
    row = {"id": "1", "words": "Units hold", "gate": "hard", "checks": ["z-gone*", "unit/*", "a-gone", "z-gone*"]}
    with tempfile.TemporaryDirectory() as work:
        root = pathlib.Path(work)
        path = root / "intents" / "0001-probe.md"
        path.parent.mkdir()

        def criterion(item, names):
            path.write_text('---\nid: "0001"\ntitle: Unmatched\nowner: owner\nworker: worker\ncriteria: ' + json.dumps([item])
                            + '\n---\n\n# Unmatched\n\n## Criteria\n\n' + intents.table([item]) + "\n", encoding="utf-8")
            reader = host.Session([sys.executable, str(ROOT / "providers" / "intents" / "provider.py")], root, [])
            try:
                answer = reader.ask("intent.index", {"binding": "intents", "files": [host.file_ref(path, root)],
                                                     "obligations": [{"binding": "checks", "name": n} for n in names]})
            finally:
                reader.close()
            return answer["intents"][0]["criteria"][0] if answer["intents"] else {"refused": answer["rejected"]}

        for label, item, names, wanted in (
            ("two patterns nothing answers to", row, ["unit/a", "unit/b"], ["a-gone", "z-gone*"]),
            ("no obligation at all", row, [], ["a-gone", "unit/*", "z-gone*"]),
            ("an answer to every pattern", row, ["a-gone", "unit/a", "z-gone/1"], []),
            ("no pattern", {k: v for k, v in row.items() if k != "checks"}, ["unit/a"], []),
            ("scopes", dict(row, scopes={"one": ["unit/*", "a-gone"], "two": ["z-gone*"]}), ["unit/a"], None),
        ):
            got = criterion(item, names)
            if "refused" in got or got.get("unmatched") != wanted:
                problems.append(f"with {label} the Markdown provider answers unmatched {json.dumps(got.get('unmatched'))}, not {json.dumps(wanted)}")
    return problems


def check_declared_markdown() -> list[str]:
    """The evidence links that a criterion declares not applicable (decision 0099): the reader, the provider and the stage-0 view
    accept the same lists, the table shows each link, and a criterion without a declaration reads and renders as before."""
    problems = []
    row = {"id": "1", "words": "The model holds", "gate": "hard", "checks": ["model/*"], "checked_by": "Said in a note"}
    with tempfile.TemporaryDirectory() as work:
        root = pathlib.Path(work)
        path = root / "intents" / "0001-probe.md"
        path.parent.mkdir()

        def three(item) -> tuple[object, object, object]:
            """What the reader, the provider and the stage-0 view take from it: the declaration, None if they see none, or `refused`."""
            path.write_text('---\nid: "0001"\ntitle: Declared\nowner: owner\nworker: worker\ncriteria: ' + json.dumps([item])
                            + '\n---\n\n# Declared\n\n## Criteria\n\n' + intents.table([item]) + "\n", encoding="utf-8")
            try:
                read = intents.read(path)[1][0].get("not_applicable")
            except intents.Unreadable:
                read = "refused"
            reader = host.Session([sys.executable, str(ROOT / "providers" / "intents" / "provider.py")], root, [])
            try:
                answer = reader.ask("intent.index", {"binding": "intents", "files": [host.file_ref(path, root)],
                                                     "obligations": [{"binding": "checks", "name": "model/design"}]})
            finally:
                reader.close()
            told = answer["intents"][0]["criteria"][0].get("not_applicable") if answer["intents"] else "refused"
            try:
                seen = status.read_intents({"model/design": "checks"}, path.parent)["0001"]["criteria"]["1"].get("not_applicable")
            except SystemExit:
                seen = "refused"
            return read, told, seen

        code, runs, world = LINKS
        if three(row) != (None, None, None) or "not applicable" in intents.table([row]):
            problems.append("a criterion that declares nothing is read or shown as if it did")
        for links in ([code], [world, code], [world, runs, code]):
            got, shown = three(dict(row, not_applicable=links)), intents.table([dict(row, not_applicable=links)])
            # A baseline holds the links sorted, so the stage-0 view does too. The provider hands them on as they are written.
            if got != (links, links, sorted(links)):
                problems.append(f"the declaration {json.dumps(links)} is not read alike: {json.dumps(got)}")
            if "; declared not applicable: " + ", ".join(f"`{link}`" for link in links) + ". Said in a note |" not in shown:
                problems.append(f"the generated table hides the declaration {json.dumps(links)}")
        for label, bad in (("an empty list", []), ("a link that nobody knows", ["runs-everywhere"]), ("a known link beside one that nobody knows", [code, "specification"]),
                           ("a link twice", [code, code]), ("one word in place of a list", code), ("an object in place of a list", {code: True}),
                           ("a list in the list", [[code]]), ("nothing at all", None)):
            if (got := three(dict(row, not_applicable=bad))) != ("refused",) * 3:
                problems.append(f"with {label} as declaration the reader, the provider and the stage-0 view give {json.dumps(got)}, and each has to refuse")
    return problems


def main() -> int:
    seen, rejected, bindings = provider_view(ROOT)
    read = status.read_intents(bindings)
    for item in read.values():
        item["children"] = sorted(item["children"])
    linked = sum(1 for it in seen.values() for c in it["criteria"].values() if c["checked_by"])
    problems = check_varying_markdown() + check_scoped_markdown() + check_unmatched_markdown() + check_declared_markdown()
    if rejected:
        problems.append(f"the provider rejected {json.dumps(rejected)}")
    if seen != read:
        differ = sorted(set(seen) ^ set(read)) or sorted(i for i in seen if seen[i] != read.get(i))
        problems.append(f"the provider and tools/status.py read these intents differently: {differ}")
    if not linked:
        problems.append("no criterion is checked by any obligation, so the comparison shows nothing")
    print(json.dumps({"intents": len(seen), "criteria_with_links": linked, "problems": problems}))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
