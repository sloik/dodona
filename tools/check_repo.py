"""Checks of this repository that need no model checker and run on any platform.

    python tools/check_repo.py

Stage-0 helper (decision 0023): disposable, to be replaced by dodona itself.
Exit status is 0 only if every check passed.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import copy
import errno
from functools import cache
import inspect
import io
import hashlib
import json
import pathlib
import os
import tempfile
import subprocess
import re
import shutil
import sys
import tomllib
import types
import unittest
import zipfile
from unittest import mock
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.append(str(ROOT / "conformance" / "provider"))  # the provider kit, beside its cases
import check_models  # noqa: E402
import check_states  # noqa: E402
import kit_adequacy  # noqa: E402
import pathcheck  # noqa: E402
import run_attest_check  # noqa: E402
import run_check_cases  # noqa: E402
import run_harness_check  # noqa: E402
harness = run_harness_check.harness
import run_input_cases  # noqa: E402
import run_key_vectors  # noqa: E402
import run_kit  # noqa: E402
import run_ledger_cases  # noqa: E402
import run_path_vectors  # noqa: E402
import run_provider_cases  # noqa: E402
import run_provider_kit  # noqa: E402
import run_run_cases  # noqa: E402
import run_status_cases  # noqa: E402
import run_vectors  # noqa: E402
schema_errors = run_provider_kit.schema_errors  # the one reader of the message schemas without the jsonschema package

problems: list[str] = []

SKIPPED_PARTS = {".git", "__pycache__", "target", "node_modules"}


def repo_files(pattern: str = "**/*"):
    """Files that belong to the repository: not version control data, caches or build output."""
    return [p for p in sorted(ROOT.glob(pattern))
            if p.is_file() and not SKIPPED_PARTS & set(p.relative_to(ROOT).parts)]


def tracked_files() -> list[str] | None:
    """The files git tracks, or None where there is no git or no repository. A git that fails is a problem,
    never an empty listing: a tree that could not be listed was not seen to be clean."""
    import shutil
    import subprocess
    if not shutil.which("git") or not (ROOT / ".git").exists():
        return None
    listing = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True)
    if listing.returncode != 0:
        said = listing.stderr.decode("utf-8", "replace").strip().splitlines()
        problems.append(f"git ls-files exited with {listing.returncode} ({said[-1] if said else 'nothing said'}), "
                        "so the tracked files were not checked")
        return None
    return [name for name in listing.stdout.decode("utf-8", "surrogateescape").split("\0") if name]



def check_json_and_toml() -> None:
    for path in repo_files("**/*.json"):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except ValueError as err:
            problems.append(f"{path.relative_to(ROOT).as_posix()}: not valid JSON: {err}")
    for path in sorted(ROOT.glob("*.toml")):
        try:
            tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as err:
            problems.append(f"{path.name}: not valid TOML: {err}")


def exists_as_written(path: pathlib.Path) -> bool:
    """Whether the path exists with every name in it spelt as written, letter case included, as on Linux and
    in git; macOS and Windows would otherwise find `B.md` for a link to `b.md`."""
    if not path.exists():
        return False
    here = ROOT
    for part in pathlib.Path(os.path.relpath(os.path.normpath(path), ROOT)).parts:
        if part == "..":
            return True  # outside the repository: no listing of ours to compare with
        if part not in os.listdir(here):
            return False
        here = here / part
    return True


def check_links() -> None:
    link = re.compile(r"\]\(([^)#\s]+)(#[^)]*)?\)|^ {0,3}\[[^\]]+\]:[ \t]+<?([^>\s#]+)", re.M)
    for path in repo_files("**/*.md"):
        for inline, _, defined in link.findall(path.read_text(encoding="utf-8")):
            target = inline or defined
            if re.match(r"[a-z]+://", target):
                continue
            if not exists_as_written(path.parent / target):
                problems.append(f"{path.relative_to(ROOT).as_posix()}: broken link to {target}")


def check_line_endings() -> None:
    for path in repo_files():
        if "conformance" in path.parts:
            continue
        if path.suffix in {".md", ".json", ".toml", ".tla", ".cfg", ".py", ".yml", ".rs"}:
            data = path.read_bytes()
            if b"\r\n" in data:
                problems.append(f"{path.relative_to(ROOT).as_posix()}: has CRLF line endings")
            if data.startswith(b"\xef\xbb\xbf"):
                problems.append(f"{path.relative_to(ROOT).as_posix()}: starts with a byte-order mark")


def check_model_cases() -> None:
    for expected in sorted(ROOT.glob("spec/*/expected.json")):
        spec = json.loads(expected.read_text(encoding="utf-8"))
        listed = {c["config"] for c in spec["cases"]}
        present = {p.name for p in expected.parent.glob("*.cfg")} - {"dump.cfg"}  # writes out states; judged by check_states
        for name in sorted(listed - present):
            problems.append(f"{expected.parent.name}: {name} is listed but missing")
        for name in sorted(present - listed):
            problems.append(f"{expected.parent.name}: {name} exists but has no expected outcome")
        for case in spec["cases"]:
            if case["expect"] in ("violation", "temporal-violation") and "of" not in case:
                problems.append(f"{expected.parent.name}: {case['config']} expects a violation of nothing")
            root = case.get("model", spec["model"])
            if not (expected.parent / root).exists():
                problems.append(f"{expected.parent.name}: root module {root} is missing")


def check_claims_match_runs() -> None:
    """A claim may be marked checked only while a recorded run still matches the model files."""
    claims = (ROOT / "spec" / "CLAIMS.md").read_text(encoding="utf-8")
    if claims.count("\n## Not yet modelled\n") != 1:
        problems.append("spec/CLAIMS.md must keep exactly one Not yet modelled heading for the metrics self-test")
    index = json.loads((ROOT / "spec" / "runs" / "index.json").read_text(encoding="utf-8"))
    current = {}
    for run in index["runs"]:
        current[run["id"]] = run_files_current(run) and (ROOT / "spec" / "runs" / run["outputs"]).is_dir()
    # A run supports claims only if it was recorded against the expected outcomes too, every file
    # it kept is hashed in the index, and its saved output, judged again by the provider's own
    # judge, still matches every case listed. A run of the kernel over every state ("kind":
    # "dump") has no cases; its outputs are hashed, and what they show is judged by the run that
    # reads them. A run replaced by a later one ("superseded_by") supports nothing.
    sys.path.insert(0, str(ROOT / "providers" / "tlc"))
    from judge import judge  # noqa: E402

    needed = {n for run in index["runs"] for n in run.get("needs", [])}
    for run in index["runs"]:
        rid = run["id"]
        if run.get("superseded_by"):
            current[rid] = False
            continue
        if not current[rid] or not (run["claims"] or rid in needed):
            continue
        out = ROOT / "spec" / "runs" / run["outputs"]

        def refuse(why: str) -> None:
            problems.append(f"spec/runs/index.json: run {rid} cannot support its claims: {why}")
            current[rid] = False

        kept = {f.name for f in out.iterdir() if f.is_file()}
        digests = run.get("outputs_sha256")
        if not isinstance(digests, dict) or set(digests) != kept:
            refuse("the hash of every output file it kept is not listed")
            continue
        if any(hashlib.sha256((out / n).read_bytes()).hexdigest() != d for n, d in digests.items()):
            refuse("an output file is not the one recorded")
            continue
        if run.get("kind") == "dump":
            continue
        if "expected.json" not in run["files"]:
            refuse("expected.json is not among the files it was run on")
            continue
        cases = json.loads((ROOT / "spec" / run["model"] / "expected.json").read_text(encoding="utf-8"))["cases"]
        unhashed = [c["config"] for c in cases if c["config"] not in run["files"]]
        if unhashed:
            refuse(f"configurations {unhashed} are not among the files it was run on")
            continue
        listed = {c["config"].removesuffix(".cfg") + ext for c in cases for ext in (".txt", ".exit")}
        if kept != listed:
            refuse(f"its outputs {sorted(kept ^ listed)} do not match the cases in expected.json")
            continue
        for case in cases:
            name = case["config"].removesuffix(".cfg")
            try:
                code = int((out / f"{name}.exit").read_text(encoding="ascii").strip())
            except (ValueError, UnicodeDecodeError):
                refuse(f"{name}.exit does not hold an exit code")
                break
            verdict = judge(case, code, (out / f"{name}.txt").read_text(encoding="utf-8", errors="replace"))
            if not verdict["match"]:
                refuse(f"the saved output of {name} shows {verdict['outcome']}, not what expected.json says")
                break
    problems.extend(claim_run_problems(claims, supported_claims(index["runs"], current)))


def supported_claims(runs: list[dict], current: dict[str, bool]) -> set[tuple[str, str]]:
    """The (claim, run number) pairs a citation of that number may stand on: every run of that number that lists
    the claim must be current, with what it needs, not only one of them."""
    supported, refused = set(), set()
    for run in runs:
        number = re.match(r"run-([1-9][0-9]*)(?:-|$)", run["id"])
        if not number:
            continue
        pairs = {(claim, number[1]) for claim in run["claims"]}
        if current[run["id"]] and all(current.get(n) for n in run.get("needs", [])):
            supported |= pairs
        else:
            refused |= pairs
    return supported - refused


def gap_a_claim_needs_every_run_it_cites() -> None:
    """C34 cites run 148, which is two runs: run-148-tree and run-148-tree-depth. With the tree model's expected.json
    changed, run-148-tree no longer matched its files, and the claim still read checked on run-148-tree-depth alone."""
    index = json.loads((ROOT / "spec" / "runs" / "index.json").read_text(encoding="utf-8"))

    def matches(base: pathlib.Path, files: dict) -> bool:
        return all((base / name).exists() and hashlib.sha256((base / name).read_bytes()).hexdigest() == digest
                   for name, digest in files.items())

    stale = {run["id"] for run in index["runs"]
             if run.get("superseded_by") or not matches(ROOT / "spec" / run["model"], run["files"])
             or not matches(ROOT, run.get("other_files", {}))}
    claims = (ROOT / "spec" / "CLAIMS.md").read_text(encoding="utf-8")
    for row in claims.splitlines():
        cited = re.match(r"\| (C\d+) \|.*\| \*\*checked\*\*, run ([1-9][0-9]*) \|\s*$", row)
        if cited is None:
            continue
        for run in index["runs"]:
            if (run["id"] in stale and cited[1] in run["claims"]
                    and re.match(rf"run-{cited[2]}(?:-|$)", run["id"])):
                problems.append(f"spec/CLAIMS.md: {cited[1]} cites run {cited[2]}, and {run['id']}, which lists "
                                f"{cited[1]}, no longer matches its files")
    runs = [{"id": "run-5-a", "claims": ["C1"]}, {"id": "run-5-b", "claims": ["C1"]}]
    if ("C1", "5") in supported_claims(runs, {"run-5-a": True, "run-5-b": False}):
        problems.append("the claim check let a claim stand on one current run while another run of the same number "
                        "that lists it is stale")
    if ("C1", "5") not in supported_claims(runs, {"run-5-a": True, "run-5-b": True}):
        problems.append("the claim check refused a claim every run of its cited number supports")


def note_version_problems(note: str, versions: str) -> list[str]:
    """The tool versions a run's note names that its own tool-versions.txt does not hold."""
    prefix = {"Rust": "rustc ", "Node": "v", "Python": "Python "}
    held = versions.splitlines()
    return [f"{tool} {number}" for tool, number in re.findall(r"\b(Rust|Node|Python) v?(\d+\.\d+\.\d+)", note)
            if not any(re.match(re.escape(prefix[tool] + number) + r"(?:\s|$)", line) for line in held)]


def gap_a_run_note_names_the_versions_it_recorded() -> None:
    """Run 158's note was copied from run 157's and named its Node and Python; the run had recorded others."""
    index = json.loads((ROOT / "spec" / "runs" / "index.json").read_text(encoding="utf-8"))
    judged = 0
    for run in index["runs"]:
        kept = ROOT / "spec" / "runs" / run["outputs"] / "tool-versions.txt"
        if not kept.is_file():
            continue
        judged += 1
        for wrong in note_version_problems(run.get("note", ""), kept.read_text(encoding="utf-8")):
            problems.append(f"spec/runs/index.json: the note of {run['id']} names {wrong}, which its "
                            "tool-versions.txt does not record")
    if not judged:
        problems.append("the run-note check found no run with a tool-versions.txt")
    versions = "rustc 1.2.3 (abc 2026-01-01)\nv24.1.0\nPython 3.12.15\n"
    if note_version_problems("with Rust 1.2.3, Node v24.1.0 and Python 3.12.15.", versions):
        problems.append("the run-note check refuses a note that names the recorded versions")
    planted = note_version_problems("with Rust 1.2.4, Node v3.12.15 and Python 3.12.1.", versions)
    if planted != ["Rust 1.2.4", "Node 3.12.15", "Python 3.12.1"]:
        problems.append("the run-note check misses a note that names versions the run did not record")


def run_files_current(run: dict, root: pathlib.Path = ROOT) -> bool:
    """Whether every file a run was recorded against still has its recorded hash, and each planted defect
    its `listed_defects` binds still has the content recorded (decision 0058, item 3)."""
    folder = root / "spec" / run["model"]
    return all(
        (folder / name).exists() and hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
        for name, digest in run["files"].items()
    ) and all(
        (root / name).exists() and hashlib.sha256((root / name).read_bytes()).hexdigest() == digest
        for name, digest in run.get("other_files", {}).items()
    ) and listed_defects_current(run, root)


def claim_run_problems(claims: str, supported: set[tuple[str, str]]) -> list[str]:
    """Check that the citation names the current record behind the claim."""
    found = []
    checked = set()
    recorded = claims.partition("\n## Recorded runs\n")[2]
    headings = set(re.findall(r"^### Run ([1-9][0-9]*)\b", recorded, flags=re.M))
    for row in claims.splitlines():
        claim = re.match(r"\| (C\d+) \|", row)
        if claim is None or "**checked**" not in row:
            continue
        checked.add(claim[1])
        status = row.rstrip().removesuffix("|").rpartition("|")[2].strip()
        citation = re.fullmatch(r"\*\*checked\*\*, run ([1-9][0-9]*)", status)
        if citation is None:
            found.append(f"spec/CLAIMS.md marks {claim[1]} as checked without a numbered run citation")
        elif citation[1] not in headings or (claim[1], citation[1]) not in supported:
            found.append(f"spec/CLAIMS.md: run {citation[1]} does not support checked claim {claim[1]} "
                            "with a current recorded result")

    unmodelled = claims.partition("\n## Not yet modelled\n")[2].partition("\n## ")[0]
    for paragraph in unmodelled.split("\n\n"):
        if "The bounded model remains open." in paragraph:
            for claim_id in sorted(checked.intersection(re.findall(r"\bC\d+\b", paragraph))):
                found.append(f"spec/CLAIMS.md: checked claim {claim_id} still says its bounded model remains open")

    return found


def check_indexes() -> None:
    for folder in ("decisions", "intents"):
        index = (ROOT / folder / "README.md").read_text(encoding="utf-8")
        for path in sorted((ROOT / folder).glob("[0-9]*.md")):
            if f"({path.name})" not in index:
                problems.append(f"{folder}/README.md does not list {path.name}")


# ---------------------------------------------------------------------------
# Gap checks. Each one exists because a gap was found once, by a review or by
# a mistake. The rule (AGENTS.md): a gap that is found becomes a check here.
# docs/gap-checks.md lists each check with the gap behind it.


def _claims_rows() -> list[tuple[str, str]]:
    text = (ROOT / "spec" / "CLAIMS.md").read_text(encoding="utf-8")
    return [(m.group(1), m.group(0)) for m in re.finditer(r"^\| (C\d+) \|.*$", text, flags=re.M)]


def gap_readme_counts() -> None:
    """The README once said 9 claims were checked after a model change left 6."""
    rows = _claims_rows()
    checked = sum(1 for _, row in rows if "**checked**" in row)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    m = re.search(r"\| \*\*Checked so far\*\* \| (\d+) of (\d+) design claims", readme)
    if not m:
        problems.append("README.md: the 'Checked so far' line is missing or reworded")
    elif (int(m.group(1)), int(m.group(2))) != (checked, len(rows)):
        problems.append(f"README.md says {m.group(1)} of {m.group(2)} claims checked; CLAIMS.md has {checked} of {len(rows)}")
    sampled = sum(row.endswith("| sampled by the kit |") for _, row in rows)
    m = re.search(r"(\d+) more claims are sampled by the kit", readme)
    if not m or int(m.group(1)) != sampled:
        problems.append(f"README.md: the sampled claim count must say {sampled}")
    records = sorted((ROOT / "decisions").glob("[0-9]*.md"))
    statuses = [(re.search(r"^status:\s*(\S+)", path.read_text(encoding="utf-8"), re.M) or [None, ""])[1] for path in records]
    proposed, accepted = statuses.count("proposed"), statuses.count("accepted")
    m = re.search(r"(\d+) decisions \((\d+) proposed, (\d+) accepted\)", readme)
    if not m or [int(group) for group in m.groups()] != [len(records), proposed, accepted]:
        problems.append(f"README.md must say {len(records)} decisions ({proposed} proposed, {accepted} accepted), "
                        "as the records' status lines give")
    counts = []
    for name in ("kernel/defects.json", "kernel2/defects.json"):
        data = json.loads((ROOT / name).read_text(encoding="utf-8"))
        counts.append(len(data["defects"] if isinstance(data, dict) else data))
    m = re.search(r"(\d+) planted defects, (\d+) in one kernel and (\d+) in the other", readme)
    if not m or [int(m.group(2)), int(m.group(3))] != counts or int(m.group(1)) != sum(counts):
        problems.append(f"README.md: the planted-defect counts must say {sum(counts)}, {counts[0]} in one kernel and {counts[1]} in the other")
    claims = (ROOT / "spec" / "CLAIMS.md").read_text(encoding="utf-8")
    if f"{counts[0]} in the first kernel and {counts[1]} in the second" not in claims:
        problems.append(f"spec/CLAIMS.md C20: the counts must say {counts[0]} in the first kernel and {counts[1]} in the second")
    ids = [cid for cid, _ in rows]
    if len(ids) != len(set(ids)):
        problems.append("spec/CLAIMS.md lists a claim id twice")


def gap_documents_give_a_decisions_present_status() -> None:
    """Three documents went on calling decision 0072 proposed after it was accepted. Where a document links a
    decision and gives its status directly after the link, as `([decision](link), proposed)`, the status must be the
    record's own. A sentence such as "that ruling is proposed" is not judged: one ruling of an accepted record can
    still be open. Decisions and dated reviews say what was true when they were written."""
    link = r"\]\((?:\.\./)*decisions/(\d{4})-[^)\s]*\)"
    status = r"`?(proposed|accepted|superseded|rejected)\b"
    stated = re.compile(link + ", " + status)
    held = {}
    for path in sorted((ROOT / "decisions").glob("[0-9]*.md")):
        found = re.search(r"^status:\s*(\S+)", path.read_text(encoding="utf-8"), re.M)
        held[path.name[:4]] = found.group(1) if found else "nothing"

    def wrong(name: str, text: str, statuses: dict[str, str]) -> list[str]:
        return [f"{name}: calls decision {match.group(1)} {match.group(2)}; its record says "
                f"{statuses.get(match.group(1), 'nothing')}" for match in stated.finditer(text)
                if match.group(2) != statuses.get(match.group(1))]

    for name in tracked_files() or []:
        if name.endswith(".md") and not name.startswith(("decisions/", "docs/reviews/", "spec/runs/")):
            problems.extend(wrong(name, (ROOT / name).read_text(encoding="utf-8"), held))
    sound = ("([decision 0001](../decisions/0001-a.md), proposed) By [0002](decisions/0002-b.md), accepted, a path is "
             "accepted on every platform or on none. [0002](decisions/0002-b.md), row 9: that ruling is proposed.")
    if wrong("control", sound, {"0001": "proposed", "0002": "accepted"}):
        problems.append("decision status check: a document that gives the present status was refused")
    for moved in ({"0001": "accepted"}, {"0002": "superseded"}):
        if len(wrong("control", sound, {"0001": "proposed", "0002": "accepted", **moved})) != 1:
            problems.append(f"decision status check: a status left behind was not refused: {moved}")


def gap_metrics_gap_registration_fixture() -> None:
    """The metrics self-test removes one registered gap check through a source anchor."""
    anchor = f"{gap_readme_counts.__name__}, gap_claims"
    source = (ROOT / "tools/check_repo.py").read_text(encoding="utf-8")
    if source.count(anchor) != 1:
        problems.append("tools/check_repo.py: preserve the metrics self-test's gap registration anchor")


def metrics_self_test_anchor_problems(source: str, read_target) -> list[str]:
    """What is wrong with the fixed texts the metrics self-test plants at (issue 380): every
    `replace_once`/`drop_lines` call in `tools/metrics.py` must name its file and anchor as
    literal text, a `replace_once` anchor must occur in its file (the first occurrence is the
    one replaced, so more than one is fine), and a `drop_lines` anchor must start exactly one
    line (every matching line is dropped, so a second match would plant more than intended)."""
    found = []
    seen = set()
    calls = 0
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) \
                or node.func.id not in ("replace_once", "drop_lines"):
            continue
        calls += 1
        kind = node.func.id
        where = f"tools/metrics.py:{node.lineno}: {kind}"
        if node.keywords or len(node.args) < 3:
            found.append(f"{where} must name its file and anchor as plain arguments")
            continue
        rel, anchor = node.args[1], node.args[2]
        if not all(isinstance(arg, ast.Constant) and isinstance(arg.value, str) for arg in (rel, anchor)):
            found.append(f"{where} must name its file and anchor as literal text, "
                         "so this check can see where it plants")
            continue
        rel, anchor = rel.value, anchor.value
        if (kind, rel, anchor) in seen:
            continue
        seen.add((kind, rel, anchor))
        if not anchor or pathlib.PurePosixPath(rel).is_absolute() or ".." in pathlib.PurePosixPath(rel).parts:
            found.append(f"{where} anchor {anchor!r} in {rel!r} is not a file and text inside the repository")
            continue
        text = read_target(rel)
        if text is None:
            found.append(f"{where} plants in {rel}, which cannot be read")
        elif kind == "replace_once" and anchor not in text:
            found.append(f"{where} anchor {anchor!r} is not in {rel}, so the metrics self-test cannot plant there")
        elif kind == "drop_lines":
            lines = sum(1 for line in text.split("\n") if line.startswith(anchor))
            if lines != 1:
                found.append(f"{where} anchor {anchor!r} starts {lines} lines in {rel}, not one, "
                             "so the metrics self-test cannot plant there")
    if not calls:
        found.append("tools/metrics.py: no replace_once or drop_lines plant was found, so nothing was checked")
    return found


def gap_metrics_self_test_anchors_exist() -> None:
    """Issue 380: `docs/gap-checks.md` counts as prose, so a spacing-only edit to a table row
    took the docs route and passed, while the metrics self-test plants at that row's exact
    text and would first have failed on the next push to `main`. Every fixed text the
    self-test plants at is now checked where the prose route already runs."""
    def read_target(rel: str):
        try:
            return (ROOT / rel).read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            return None

    problems.extend(metrics_self_test_anchor_problems(
        (ROOT / "tools/metrics.py").read_text(encoding="utf-8"), read_target))
    # Controls: a spacing-changed anchor, a drop_lines anchor starting two lines and a
    # non-literal anchor must each be refused; an anchor occurring twice is accepted,
    # because replace_once replaces only the first occurrence.
    row = "| `gap_example` | the gap |\n"
    controls = [
        ("a spacing-changed anchor",
         'replace_once(r, "docs/gap-checks.md", "|  `gap_example`  |", "x")',
         {"docs/gap-checks.md": row}),
        ("a drop_lines anchor starting two lines",
         'drop_lines(r, "docs/gap-checks.md", "| `gap_example` |")',
         {"docs/gap-checks.md": row + row}),
        ("a non-literal anchor",
         'replace_once(r, "spec/CLAIMS.md", anchor, "x")',
         {"spec/CLAIMS.md": row}),
    ]
    for why, source, targets in controls:
        if not metrics_self_test_anchor_problems(source, targets.get):
            problems.append(f"metrics self-test anchor check: {why} was not refused")
    accepted = ('replace_once(r, "docs/gap-checks.md", "\\n| Check |", "x")\n'
                'drop_lines(r, "docs/gap-checks.md", "| `gap_example` |")')
    if metrics_self_test_anchor_problems(accepted, {"docs/gap-checks.md": "\n| Check |\n| Check |\n" + row}.get):
        problems.append("metrics self-test anchor check: an anchor occurring twice was refused, "
                        "though replace_once replaces only the first")


def gap_intent_claim_counts() -> None:
    """The intent's coverage note once disagreed with the checked claim inventory."""
    import intents

    path = ROOT / "intents/0002-kernel-design-is-checked.md"
    _, criteria, _ = intents.read(path)
    criterion = next((item for item in criteria if item["id"] == "1"), {})
    if criterion.get("checks"):
        return
    note = criterion.get("checked_by", "")
    if "spec/CLAIMS.md" not in note:
        problems.append("intent 0002 criterion 1 must point to spec/CLAIMS.md while unbound")
    if not re.search(r"\b\d+\b", note):
        return
    counts = re.search(r"(\d+) of (\d+) checked by a model, (\d+) more sampled by the kit, "
                       r"(\d+) not yet modelled", note)
    rows = _claims_rows()
    checked = sum("**checked**" in row for _, row in rows)
    sampled = sum(row.endswith("| sampled by the kit |") for _, row in rows)
    expected = (checked, len(rows), sampled, len(rows) - checked - sampled)
    if not counts or tuple(map(int, counts.groups())) != expected:
        problems.append("intent 0002 criterion 1 claim counts disagree with spec/CLAIMS.md")


def gap_intent_claims_have_real_support() -> None:
    """Require the architecture claim controls in hosted platform checks."""
    workflow = ROOT / ".github" / "workflows" / "checks.yml"
    jobs = workflow_jobs(pinned_workflow_reader()().load(workflow))
    command = "node --test --test-reporter=tap conformance/project/claim-coverage-controls.js"
    partition = "${{ matrix.part != 'project' }}"
    for job in ("checks", "windows_kernel"):
        steps = jobs.get(job, {}).get("steps", [])
        controls = [step for step in steps if step.get("run") == command]
        if (len(controls) != 1 or controls[0].get("if") != partition
                or controls[0].get("continue-on-error", False)):
            problems.append(f"checks.yml: {job} must run the architecture claim coverage controls")


def gap_kit_shown_claims_are_exercised() -> None:
    """A claim could be listed as shown by the kit while nothing ran the tool that shows it."""
    text = (ROOT / "spec" / "CLAIMS.md").read_text(encoding="utf-8")
    start = text.find("## Shown by the conformance kit")
    if start < 0:
        problems.append("spec/CLAIMS.md: the section of claims shown by the kit is missing")
        return
    section = text[start:].split("\n## ")[0]
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
    for row in re.findall(r"^\| C\d+ \|.*$", section, flags=re.M):
        cells = [c.strip() for c in row.strip("|").split("|")]
        tools = re.findall(r"`(tools/\w+\.py)`", cells[3])
        if not tools:
            problems.append(f"spec/CLAIMS.md {cells[0]}: no tool is named as exercising it")
        for tool in tools:
            if not (ROOT / tool).exists():
                problems.append(f"spec/CLAIMS.md {cells[0]}: {tool} does not exist")
            elif tool not in workflow:
                problems.append(f"spec/CLAIMS.md {cells[0]}: {tool} is not run by .github/workflows/checks.yml")
        if "**checked**" in row or not cells[-1].startswith("sampled"):
            problems.append(f"spec/CLAIMS.md {cells[0]}: a claim shown by the kit must be marked sampled, never checked")


def gap_kit_judge_hides_the_answers() -> None:
    """The kit judge sent each scenario to the kernel whole; a program that echoed the expected results passed all of them."""
    asked = run_kit.question({"kind": "k", "claim": "C0", "covers": ["x"], "why": "w", "steps": [{"do": {"a": 1}, "expect": {"b": 2}}]})
    if "expect" in json.dumps(asked) or any(k in asked for k in ("claim", "covers", "why")):
        problems.append("tools/run_kit.py shows the kernel the expected results or the notes about a scenario")


def gap_generated_kit_files_are_current() -> None:
    """Kit files with hashes and keyed check values are generated; an edit by hand, or to the generator alone, would leave them wrong."""
    other = subprocess.run([sys.executable, str(ROOT / "tools" / "gen_wrong_types.py"), "--check"], capture_output=True, text=True)
    if other.returncode != 0:
        problems.append("the wrong-type scenarios differ from what tools/gen_wrong_types.py writes: " + (other.stdout + other.stderr).strip()[-200:])
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "gen_kit_vectors.py"), "--check"], capture_output=True, text=True)
    if done.returncode != 0:
        problems.append("the generated kit files differ from what tools/gen_kit_vectors.py writes: " + (done.stdout + done.stderr).strip()[-200:])


def gap_driver_refuses_outside_the_queue() -> None:
    """The file that starts the model checker could be run by hand on any machine. It must refuse before reading anything."""
    driver = ROOT / ".github" / "site" / "batch_driver.py"
    with tempfile.TemporaryDirectory() as tmp:
        for extra in ({}, {"TLA_QUEUE_JOB": "0123456789abcdef0123456789abcdef"}):
            env = {k: v for k, v in os.environ.items() if k != "TLA_QUEUE_JOB"} | extra
            done = subprocess.run([sys.executable, "-I", str(driver), "no-such-manifest.json"], cwd=tmp, env=env, capture_output=True)
            if done.returncode != 78 or os.listdir(tmp):
                problems.append(".github/site/batch_driver.py did not refuse to run outside a job of the queue"
                                + (" when given a made-up job marker" if extra else ""))


def gap_an_unfinished_job_proves_nothing() -> None:
    """Results were once recorded from a job the queue had stopped part of the way, and a tool nobody measured looked the same as one not yet pinned."""
    import host
    cases = [({"reachable": False, "complete": False}, [], [], "unavailable"),
             ({"reachable": True, "complete": False}, [], [], "job-incomplete"),
             ({"reachable": True}, [], [], "job-incomplete"),
             ({"reachable": True, "complete": True}, ["java"], [], "tool-unmeasured"),
             ({"reachable": True, "complete": True}, [], ["java"], "tool-mismatch"),
             ({"reachable": True, "complete": True}, [], [], None)]
    for runs, unmeasured, mismatched, want in cases:
        if host.proves_nothing(runs, unmeasured, mismatched) != want:
            problems.append(f"tools/host.py: a job with {runs}, unmeasured {unmeasured}, mismatched {mismatched} must give {want}")
    # The queue can mark a job failed after every file is written. Files alone must not be enough.
    fake = ("import sys, json, pathlib\n"
            "dest, code, marker = pathlib.Path(sys.argv[1]) / 'out', int(sys.argv[2]), sys.argv[3] == 'marker'\n"
            "(dest / 'm').mkdir(parents=True)\n"
            "(dest / 'm' / 'c.txt').write_text('x'); (dest / 'm' / 'c.exit').write_text('0')\n"
            "(dest / 'measured.json').write_text(json.dumps({'/j': 'aa', '/t': 'bb'}))\n"
            "if marker: (dest / 'complete.json').write_text(json.dumps({'cases': ['m/c']}))\n"
            "sys.exit(code)\n")
    for code, marker, want in ((0, "marker", True), (75, "marker", False), (0, "none", False)):
        with tempfile.TemporaryDirectory() as tmp:
            script = pathlib.Path(tmp) / "fake_queue.py"
            script.write_text(fake, encoding="utf-8")
            bundle = pathlib.Path(tmp) / "bundle"
            bundle.mkdir()
            site = {"tool_files": {"java/bin/java": "/j", "tla2tools/tla2tools.jar": "/t"},
                    "batch_command": [sys.executable, str(script), "{dest}", str(code), marker]}
            with contextlib.redirect_stdout(io.StringIO()):
                job = host.send_job(site, bundle, [{"name": "m/c", "cwd": ".", "argv": ["x"]}])
            if job["complete"] is not want:
                problems.append(f"tools/host.py: a job whose queue client exits {code} with end marker {marker} must count as complete={want}")
    models = (ROOT / "tools" / "check_models.py").read_text(encoding="utf-8")
    if "host.send_job" not in models or "subprocess.run" in models:
        problems.append("tools/check_models.py must send jobs only through tools/host.py and start nothing itself")
    workflow = (ROOT / ".github" / "workflows" / "models.yml").read_text(encoding="utf-8")
    if "check_models.py --replay" in workflow or "check_models.py --runs" not in workflow:
        problems.append(".github/workflows/models.yml must judge with --runs, which refuses an unfinished job; --replay is for looking only")
    driver = (ROOT / ".github" / "site" / "batch_driver.py").read_text(encoding="utf-8")
    if not (driver.find("measured.json") < driver.find("subprocess.run(case") < driver.find("complete.json")):
        problems.append(".github/site/batch_driver.py must measure its tools before the first case and write its marker after the last")


def gap_a_dropped_wait_is_reattached() -> None:
    """A job the queue kept and finished after its client lost the wait was never collected, and its cases ended cancelled (issue 345)."""
    import host
    command = json.loads((ROOT / ".github" / "site" / "executor.json").read_text(encoding="utf-8")).get("batch_command", [])
    if not any("{request_key}" in part for part in command if isinstance(part, str)):
        problems.append(".github/site/executor.json: batch_command must pass each job's {request_key}, so a lost wait can ask for the same job again")
    # A client that loses its first wait for a key, and collects the finished job when asked again under that key.
    fake = ("import sys, json, pathlib\n"
            "log, dest, key = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]\n"
            "if dest.exists(): sys.exit(64)\n"
            "seen = log.read_text().split() if log.exists() else []\n"
            "log.write_text(' '.join(seen + [key]))\n"
            "if key not in seen: sys.exit(75)\n"
            "(dest / 'out' / 'm').mkdir(parents=True)\n"
            "(dest / 'out' / 'm' / 'c.exit').write_text('0')\n"
            "(dest / 'out' / 'complete.json').write_text(json.dumps({'cases': ['m/c']}))\n")

    def attempt() -> tuple[bool, list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            script, log, bundle = pathlib.Path(tmp) / "fake_queue.py", pathlib.Path(tmp) / "keys", pathlib.Path(tmp) / "bundle"
            script.write_text(fake, encoding="utf-8")
            bundle.mkdir()
            site = {"tool_files": {}, "batch_command": [sys.executable, str(script), str(log), "{dest}", "{request_key}"]}
            with contextlib.redirect_stdout(io.StringIO()):
                job = host.send_job(site, bundle, [{"name": "m/c", "cwd": ".", "argv": ["x"]}])
            return job["complete"], log.read_text().split() if log.exists() else []

    slept: list[float] = []
    with mock.patch("time.sleep", side_effect=slept.append):  # record each pause instead of waiting it out
        try:
            complete, keys = attempt()
        except KeyError as err:
            problems.append(f"tools/host.py: send_job cannot fill a site command's {err} placeholder")
            return
        if not complete or len(keys) != 2 or keys[0] != keys[1]:
            problems.append(f"tools/host.py: a job whose client lost its first wait must be asked for again under the same request key "
                            f"and collected; it ended complete={complete} after asks under {keys}")
        # A queue still restarting refuses an immediate ask, so the one ask again must come after a real pause.
        if len(slept) != 1 or not slept[0] > 0:
            problems.append(f"tools/host.py: send_job must pause before asking for a job again, or a queue that is "
                            f"restarting refuses every ask (issue 345); it paused {slept}")
        # The control: the same scenario with one attempt allowed must end incomplete, or the check above proves nothing.
        with mock.patch.object(host, "JOB_ATTEMPTS", 1, create=True):
            if attempt()[0]:
                problems.append("issue 345 check: a job asked for only once was collected after its client lost the wait")


def gap_tool_tree_digest_matches_its_vectors() -> None:
    """How a tool tree's digest is computed was unwritten, so a lock could not have been checked by anyone else."""
    import tooltree
    vectors = json.loads((ROOT / "conformance" / "vectors" / "tool-tree.json").read_text(encoding="utf-8"))
    for item in vectors["accept"]:
        try:
            got = tooltree.digest(item["items"])
        except tooltree.Unusable as err:
            got = f"refused: {err}"
        if got != item["digest"]:
            problems.append(f"tool-tree vectors: '{item['name']}' must have digest {item['digest']}, the reference gives {got}")
    for item in vectors["reject"]:
        try:
            problems.append(f"tool-tree vectors: '{item['name']}' must be refused, the reference gives {tooltree.digest(item['items'])}")
        except tooltree.Unusable as err:
            if str(err) != item["reason"]:
                problems.append(f"tool-tree vectors: '{item['name']}' must be refused as {item['reason']}, not {err}")
    if len(vectors["accept"]) < 5 or len(vectors["reject"]) < 5:
        problems.append("tool-tree vectors: too few to mean anything")


def gap_tool_tree_refuses_an_incomplete_listing() -> None:
    """A review denied the listing of one directory inside a tree: the reference walked past it without a word
    and printed a digest for the rest. A listing that misses part of the tree must be refused, not digested."""
    import runpy
    import tooltree
    real_scandir, real_read_bytes = os.scandir, pathlib.Path.read_bytes

    def denying(name: str):
        def scandir(path="."):
            if not isinstance(path, int) and os.path.basename(os.fspath(path)) == name:
                raise PermissionError(13, "denied by the repository check", os.fspath(path))
            return real_scandir(path)
        return scandir

    def refusing(name: str):
        def read_bytes(self):
            if self.name == name:
                raise PermissionError(13, "denied by the repository check", str(self))
            return real_read_bytes(self)
        return read_bytes

    def outcome(root: pathlib.Path) -> str:
        try:
            return f"the digest {tooltree.digest(tooltree.listing(root))}"
        except tooltree.Unusable as err:
            return f"refused: {err}"
        except OSError as err:
            return f"an unhandled {type(err).__name__}"

    def command(root: pathlib.Path) -> str:
        out, argv = io.StringIO(), sys.argv
        try:
            sys.argv = ["tooltree.py", str(root)]
            with contextlib.redirect_stdout(out):
                runpy.run_path(str(ROOT / "tools" / "tooltree.py"), run_name="__main__")
            code = 0
        except SystemExit as stop:
            code = stop.code
        except Exception as err:  # an error the command line lets escape, Unusable included
            code = f"an unhandled {type(err).__name__}"
        finally:
            sys.argv = argv
        return f"exit {code}, printing {out.getvalue().strip()}"

    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "tree"
        (root / "sub").mkdir(parents=True)
        contents = {"top.txt": b"top", "sub/inner.txt": b"inner"}
        for path, data in contents.items():
            (root / path).write_bytes(data)
        whole = [{"path": p, "kind": "file", "identity": "sha256:" + hashlib.sha256(d).hexdigest()} for p, d in contents.items()]
        # The controls: a tree read in full keeps its digest, and a directory that is not there is still an empty tree.
        if outcome(root) != f"the digest {tooltree.digest(whole)}":
            problems.append(f"tools/tooltree.py gives a tree it can read in full {outcome(root)}, not the digest of its two files")
        if outcome(root / "missing") != "refused: empty":
            problems.append(f"tools/tooltree.py gives a directory that does not exist {outcome(root / 'missing')}, not refused: empty")
        for name, patch in (("a child directory it may not list", mock.patch("os.scandir", denying("sub"))),
                            ("a root directory it may not list", mock.patch("os.scandir", denying("tree"))),
                            ("a file it may not read", mock.patch.object(pathlib.Path, "read_bytes", refusing("inner.txt")))):
            with patch:
                got, shown = outcome(root), command(root)
            if got != "refused: unreadable":
                problems.append(f"tools/tooltree.py: a tree with {name} must be refused as unreadable; the reference gives {got}")
            if shown != 'exit 1, printing {"refused": "unreadable"}':
                problems.append(f"tools/tooltree.py: a tree with {name} must be refused as unreadable on its command line; it gives {shown}")


def gap_thin_coverage_is_shown() -> None:
    """Counting the floor over a whole tree lets a child be delivered with fewer hard gates of its own
    than policy demands (decision 0030). The owner chose to keep that rule and see where it happens."""
    import status
    hard = {"words": "w", "gate": "hard", "checked_by": []}
    soft = {"words": "w", "gate": "soft", "checked_by": []}
    tree = {"r": {"children": ["a", "b"], "criteria": {"1": hard, "2": hard}},
            "a": {"children": [], "criteria": {"1": hard}},
            "b": {"children": [], "criteria": {"1": hard, "2": hard, "3": soft}}}
    where = status.coverage(tree, 2)
    if where["thinnest"] != {"r": "a"}:
        problems.append(f"status.coverage names {where['thinnest']} as the thinnest intent, not a")
    flagged = sorted(i for i, x in where["intents"].items() if x["floor_met_only_over_tree"])
    if flagged != ["a"]:
        problems.append(f"status.coverage marks {flagged} as meeting the floor only over the tree, not a alone")
    report = {"project": {"status": "open"}, "obligations": {}, "coverage": where,
              "intents": {i: {"status": "delivered", "gates": {"hard": 1, "soft": 0, "deferred": 0, "deferred_open": 0},
                              "score": {"met": 1, "of": 1}, "shown": {}, "exceptions": {},
                              "separation": {"weakest": "self", "act": "x", "apart_or_better": 0, "of": 0}} for i in tree}}
    text = status.render(report, False, 0, "")
    if "thinnest in tree r: intent a" not in text or "met only over tree r" not in text:
        problems.append("the status report does not show where a tree's hard gates are thin")


def gap_native_tree_promotion_is_exercised() -> None:
    """A native verdict must respond to moving a child, with its evidence held fixed."""
    cases = json.loads((ROOT / "conformance" / "project" / "cases.json").read_text(encoding="utf-8"))["cases"]
    by_name = {case["name"]: case for case in cases}
    attached = by_name.get("a child meets the policy floor through its tree")
    promoted = by_name.get("a promoted child has to meet the policy floor as root")
    if attached is None or promoted is None:
        problems.append("project conformance needs both placements of the same child")
        return
    before, after = (copy.deepcopy(case) for case in (attached, promoted))
    for case in (before, after):
        for key in ("name", "why", "expect"):
            case.pop(key)
    parent = before["providers"]["t.intents"]["answers"]["intent.index"]["intents"][0]
    if parent["children"] != ["i2"]:
        problems.append("the attached promotion fixture must put i2 below i1")
    parent["children"] = []
    if before != after:
        problems.append("the promotion fixture must change only its parent's child link")
    for case, status in ((attached, "fulfilled"), (promoted, "unguarded")):
        if case["expect"]["status"]["intents"].get("i2") != status:
            problems.append(f"the promotion fixture must expect i2 to be {status}")
    for directory in ("kernel", "kernel2"):
        plants = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        names = {plant["name"] for plant in plants}
        for name in ("status: a child must meet the policy floor on its own",
                     "status: a failed descendant is ignored by the project"):
            if name not in names:
                problems.append(f"{directory} has no planted defect named {name}")


def gap_every_tool_compiles() -> None:
    """A syntax error in the status command reached the branch because nothing ran that file."""
    for path in sorted(list((ROOT / "tools").glob("*.py")) + list((ROOT / "providers").rglob("*.py"))
                       + list((ROOT / "conformance").rglob("*.py")) + repo_files(".github/**/*.py")):
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")  # checks syntax, writes nothing
        except SyntaxError as err:
            problems.append(f"{path.relative_to(ROOT)} does not compile: line {err.lineno}: {err.msg}")


def gap_checkout_requires_paid_reachability() -> None:
    """The checkout intent could be fulfilled with no evidence that payment was reachable."""
    import intents
    fixture = ROOT / "examples" / "checkout-retry"
    try:
        _, criteria, _ = intents.read(fixture / "intents" / "0001-checkout.md")
    except (OSError, intents.Unreadable) as err:
        problems.append(f"checkout intent: {err}")
        return
    witness = "checkout/reach_paid_after_retry"
    if not any(criterion["gate"] == "hard" and criterion.get("checks") == [witness]
               for criterion in criteria):
        problems.append("the checkout intent needs an independent hard gate for paid reachability")


def gap_checkout_evidence_is_available() -> None:
    """A digest of a private artifact did not let readers audit the checkout trial."""
    fixture = ROOT / "examples" / "checkout-retry"
    evidence = fixture / "evidence"
    receipt = json.loads((evidence / "fresh-public-docs-pilot.json").read_text(encoding="utf-8"))
    required = {evidence / name for name in ("fresh-model-ledger.txt", "fresh-sample-ledger.txt",
                                            "fresh-samples-before-drift.txt", "fresh-model-witnesses.txt",
                                            "fresh-replay.json", "fresh-drift.patch", "replay-input.json",
                                            "fresh-native-reports.json", "linked-reachability-status.json",
                                            "linked-status-request.json", "linked-owner-ledger.txt",
                                            "linked-baseline-ledger.txt", "linked-missing-witness-ledger.txt",
                                            "linked-rerun-ledger.txt")}
    source = fixture / "fresh-trial"
    required.update(source / name for name in ("dodona.toml", "policy.toml", "intents/0001-checkout.md",
                                               "checkout/checkout.js", "checkout/progress.test.js",
                                               "checkout/retry-late.json", "checkout/safety.test.js",
                                               "formal/Checkout.tla", "formal/expected.json"))
    model_inventory = source / "formal" / "expected.json"
    if model_inventory.is_file():
        cases = json.loads(model_inventory.read_text(encoding="utf-8"))["cases"]
        required.update(model_inventory.with_name(case["config"]) for case in cases)
    artifacts = receipt.get("published_artifacts", {})
    for artifact in sorted(required):
        relative = artifact.relative_to(fixture).as_posix()
        if not artifact.is_file() or hashlib.sha256(artifact.read_bytes()).hexdigest() != artifacts.get(relative):
            problems.append(f"checkout receipt cannot be audited against {relative}")


def gap_an_intent_reads_one_way_only() -> None:
    """Free-form criteria tables could always be written so that a person and the reader saw different things,
    and results written by hand into the owner's ledger counted as passed."""
    import intents
    problems_before = len(problems)  # noqa: F841
    try:
        for path in sorted((ROOT / "intents").glob("[0-9]*.md")):
            intents.read(path)
    except intents.Unreadable as err:
        problems.append(f"intents: {err}")
    sample = sorted((ROOT / "intents").glob("[0-9]*.md"))[0].read_text(encoding="utf-8")
    fields, body = intents.front(sample)
    head = sample[: len(sample) - len(body)]
    shown = body[body.index(intents.BEGIN): body.index(intents.END) + len(intents.END)]
    tampered = {
        "an extra row outside the table": body + "\n|  | Every release is signed | hard | nobody |\n",
        "a table in a blockquote": body + "\n> | 9 | x | hard | y |\n",
        "an HTML table": body + "\n<table><tr><td>9</td><td>hard</td></tr></table>\n",
        "a code block": body + "\n```\n| 9 | x | hard | y |\n```\n",
        "a hidden comment": body + "\n<!-- x -->\n",
        "the table wrapped in an attribute": body.replace(shown, '<p title="\n' + shown + '\n">'),
        "a table without leading bars": body + "\nNo. | Criterion | Gate | Checked by\n:-|-|-|-\n2 | Runs on Windows | hard | x\n",
        "an entity": body + "\nA &lt;b&gt; tag\n",
        "a second closer with a trailing space": body + "\n--- \n",
        "markup in the front matter": None,
        "a hand-edited table": body.replace(shown, shown.replace("| hard |", "| soft |", 1)) if "| hard |" in shown else body + "|",
    }
    with tempfile.TemporaryDirectory() as tmp:
        for name, new_body in tampered.items():
            path = pathlib.Path(tmp) / "0001-probe.md"
            if new_body is None:
                path.write_text(sample.replace("\ntitle: ", "\ntitle: <details> ", 1), encoding="utf-8")
            else:
                path.write_text(head + new_body, encoding="utf-8")
            try:
                intents.read(path)
                problems.append(f"tools/intents.py reads an intent with {name} without refusing it")
            except intents.Unreadable:
                pass
        for name, changed in (
            ("an inline touches value", sample.replace("\ntouches:\n  - everything", "\ntouches: everything", 1)),
            ("a path list outside touches", sample.replace("\nparent: ", "\n  - forgotten/source.py\nparent: ", 1)),
        ):
            path.write_text(changed, encoding="utf-8")
            try:
                intents.read(path)
                problems.append(f"tools/intents.py accepts {name}")
            except intents.Unreadable:
                pass
        for field, bad in (("words", "Runs</td><td>hard</td></tr><tr><td colspan=4>"), ("checks", ["a|b"]), ("checked_by", "*emphasis*")):
            items = json.loads(fields["criteria"])
            items[0][field] = bad
            changed = sample.replace(fields["criteria"], json.dumps(items))
            old_table = changed[changed.index(intents.BEGIN): changed.index(intents.END) + len(intents.END)]
            path = pathlib.Path(tmp) / "0001-probe.md"
            try:
                path.write_text(changed.replace(old_table, intents.table(items)), encoding="utf-8")
                intents.read(path)
                problems.append(f"tools/intents.py accepts a criterion whose {field} is {bad!r}")
            except intents.Unreadable:
                pass
        for bad in ('"Hard"', '"hard\\u200b"'):
            path = pathlib.Path(tmp) / "0001-probe.md"
            changed = sample.replace('"gate": "hard"', f'"gate": {bad}', 1)
            items = json.loads(intents.front(changed)[0]["criteria"])
            old_table = changed[changed.index(intents.BEGIN): changed.index(intents.END) + len(intents.END)]
            path.write_text(changed.replace(old_table, intents.table(items)), encoding="utf-8")  # only the gate rule can refuse it
            try:
                intents.read(path)
                problems.append(f"tools/intents.py accepts a gate written {bad}")
            except intents.Unreadable:
                pass
        # A deferred gate says what is observed and within how many days (decision 0018); no other gate does.
        items = json.loads(fields["criteria"])
        deferred = next(i for i, c in enumerate(items) if c["gate"] == "deferred")
        other = next(i for i, c in enumerate(items) if c["gate"] != "deferred")
        for name, change in (("a deferred criterion without its condition", lambda c: c[deferred].pop("condition")),
                             ("a deferred criterion without its limit", lambda c: c[deferred].pop("limit_days")),
                             ("a limit of 0 days", lambda c: c[deferred].update(limit_days=0)),
                             ("a limit written as text", lambda c: c[deferred].update(limit_days="30")),
                             ("a limit written with a fractional part", lambda c: c[deferred].update(limit_days=30.0)),
                             ("a limit that is true", lambda c: c[deferred].update(limit_days=True)),
                             ("a condition with markup", lambda c: c[deferred].update(condition="<b>seen</b>")),
                             ("a condition of spaces", lambda c: c[deferred].update(condition=" ")),
                             ("a condition with a space at its end", lambda c: c[deferred].update(condition="seen ")),
                             ("a condition without a word", lambda c: c[deferred].update(condition="1 2")),
                             ("a note ending in a line feed", lambda c: c[deferred].update(checked_by="seen\n")),
                             ("words ending in a line feed", lambda c: c[deferred].update(words="seen\n")),
                             ("an emoji code in a condition", lambda c: c[deferred].update(condition="seen :100: times")),
                             ("a criterion that is not deferred with a condition", lambda c: c[other].update(condition="seen")),
                             ("a criterion that is not deferred with a limit", lambda c: c[other].update(limit_days=1)),
                             ("a soft criterion with a condition and a limit", lambda c: c[other].update(gate="soft", condition="seen", limit_days=1))):
            changed_items = json.loads(fields["criteria"])
            change(changed_items)
            path = pathlib.Path(tmp) / "0001-probe.md"
            changed = sample.replace(fields["criteria"], json.dumps(changed_items))
            old_table = changed[changed.index(intents.BEGIN): changed.index(intents.END) + len(intents.END)]
            try:
                path.write_text(changed.replace(old_table, intents.table(changed_items)), encoding="utf-8")
                intents.read(path)
                problems.append(f"tools/intents.py accepts {name}")
            except intents.Unreadable:
                pass
        # A field named twice in one criterion: json keeps the last, a person may read the first.
        path = pathlib.Path(tmp) / "0001-probe.md"
        doubled = fields["criteria"].replace('"gate": "deferred"', '"gate": "hard", "gate": "deferred"', 1)
        path.write_text(sample.replace(fields["criteria"], doubled), encoding="utf-8")
        try:
            intents.read(path)
            problems.append("tools/intents.py accepts a criterion that names a field twice")
        except intents.Unreadable:
            pass
        # The front matter: keys no reader takes, a key twice, and an id or parent spelled another way.
        for name, old, new in (("a front-matter key given twice", "\ntitle: ", "\ntitle: Another\ntitle: "),
                               ("a key no reader takes, named like a criterion's field", "\ntitle: ", "\nlimit_days: 400\ntitle: "),
                               ("an id in single quotes", 'id: "0001"', "id: '0001'"),
                               ("an id with a space after it", 'id: "0001"', 'id: "0001" '),
                               ("an id without quotes", 'id: "0001"', "id: 1"),
                               ("an id that is not the file's number", 'id: "0001"', 'id: "0009"'),
                               ("a parent in single quotes", 'parent: ""', "parent: ''")):
            path.write_text(sample.replace(old, new, 1), encoding="utf-8")
            try:
                intents.read(path)
                problems.append(f"tools/intents.py accepts {name}")
            except intents.Unreadable:
                pass
        # An id of another form in a file named to match it: only the rule on how an id is written refuses it.
        short = pathlib.Path(tmp) / "1-probe.md"
        short.write_text(sample.replace('id: "0001"', 'id: "1"', 1), encoding="utf-8")
        try:
            intents.read(short)
            problems.append("tools/intents.py accepts an id that is not four digits")
        except intents.Unreadable:
            pass
        # Plain text that states a deadline of its own, says nothing, or is a time (which must still be read).
        for name, change, refused in (("words of a space", lambda c: c[deferred].update(words=" "), True),
                                      ("words with a space at the end", lambda c: c[deferred].update(words="seen "), True),
                                      ("a note without a word", lambda c: c[deferred].update(checked_by="1 2"), True),
                                      ("an emoji code followed by a digit", lambda c: c[deferred].update(condition="seen :x:1 times"), True),
                                      ("words with a number of days, which a hard criterion may state", lambda c: c[other].update(words="Logs are kept for 30 days"), False),
                                      ("a note holding a time, which is not an emoji", lambda c: c[deferred].update(checked_by="Runs at 02:00:00 in CI"), False)):
            changed_items = json.loads(fields["criteria"])
            change(changed_items)
            changed = sample.replace(fields["criteria"], json.dumps(changed_items))
            old_table = changed[changed.index(intents.BEGIN): changed.index(intents.END) + len(intents.END)]
            path.write_text(changed.replace(old_table, intents.table(changed_items)), encoding="utf-8")
            try:
                intents.read(path)
                if refused:
                    problems.append(f"tools/intents.py accepts {name}")
            except intents.Unreadable as err:
                if not refused:
                    problems.append(f"tools/intents.py refuses {name}: {err}")
        # Two files with one id: which one counts would depend on the order they are listed in.
        twin = pathlib.Path(tmp) / "0001-twin.md"
        twin.write_text(sample, encoding="utf-8")
        path.write_text(sample, encoding="utf-8")
        if not intents.check_all([path, twin]):
            problems.append("tools/intents.py accepts two intent files with one id")
    # What the owner confirms shows each deferred criterion's observation and limit, in its own column, and the
    # limit is one policy allows.
    import tomllib
    longest = tomllib.loads((ROOT / "policy.toml").read_text(encoding="utf-8")).get("gates", {}).get("max_deferred_days")
    for path in sorted((ROOT / "intents").glob("[0-9]*.md")):
        try:
            _, items, text = intents.read(path)
        except intents.Unreadable:
            continue
        for c in items:
            if c["gate"] != "deferred":
                continue
            row = f"| {c['id']} | {c['words']} | deferred | {intents.shown_checks(c)} | within {c['limit_days']} days of delivery: {c['condition']} |"
            if row not in text:
                problems.append(f"{path.name}: criterion {c['id']}'s observation and limit are not shown in a column of their own")
            if isinstance(longest, int) and c["limit_days"] > longest:
                problems.append(f"{path.name}: criterion {c['id']} has a limit of {c['limit_days']} days; policy.toml allows at most {longest}")
    import confirm
    shown = "\n".join(confirm.observation_lines({"gate": "deferred", "condition": "seen on a probe", "limit_days": 120},
                                                {"gates": {"max_deferred_days": 90}}))
    if "seen on a probe" not in shown or "120" not in shown or "longer than policy allows" not in shown:
        problems.append("tools/confirm.py must show each deferred criterion's observation and limit, and warn of a limit above policy, "
                        f"before the owner agrees: {shown!r}")
    import status
    with tempfile.TemporaryDirectory() as tmp:
        sample = sorted((ROOT / "intents").glob("[0-9]*.md"))[0]
        for name in (sample.name, sample.name[:5] + "twin.md"):
            (pathlib.Path(tmp) / name).write_text(sample.read_text(encoding="utf-8"), encoding="utf-8")
        try:
            status.read_intents(None, pathlib.Path(tmp))
            problems.append("tools/status.py reports a status when two intent files have one id")
        except SystemExit:
            pass
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as work:
        root = pathlib.Path(work).resolve()
        owner = root / "records" / "owner.ledger"
        owner.parent.mkdir()
        owner.touch()
        run = root / "run.ledger"
        owner_alias = owner.parent / ".." / owner.parent.name / owner.name
        kinds = [{"kind": "act"}, {"kind": "delivery"}, {"kind": "evidence"}]
        with patch.object(status, "OWNER_LEDGER", owner), patch.object(status.host, "kernel", return_value={"entries": kinds}):
            entries = status.read_ledgers([owner_alias, run], [])
        if entries != kinds:
            problems.append("tools/status.py must read acts and deliveries only from the resolved owner's ledger, and evidence from the run ledger")


def gap_runner_versions_agree() -> None:
    """A version bump that touches one runner line and not the others leaves steps that run only on a named
    system matching nothing, and those steps then skip without a word. Every workflow uses one Ubuntu
    version, and every condition on a named system names one its file's matrix actually has."""
    versions: dict[str, list[str]] = {}
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        for found in re.findall(r"ubuntu-\d+\.\d+", text):
            versions.setdefault(found, []).append(path.name)
        offered = set(re.findall(r"(?m)^\s*-?\s*os:\s*([\w.-]+)", text))
        for named in re.findall(r"matrix\.os\s*==\s*'([^']+)'", text):
            if named not in offered:
                problems.append(f".github/workflows/{path.name}: a step runs only on {named!r}, which no job there offers, so it never runs")
    if len(versions) > 1:
        problems.append("the workflows use more than one Ubuntu version (" + "; ".join(f"{v} in {', '.join(sorted(set(f)))}" for v, f in sorted(versions.items()))
                        + "): change them all together, as an update to one is easy to miss")


FULL_ROUTE = "${{ needs.scope.outputs.route != 'docs' && needs.scope.outputs.route != 'draft' }}"
SUMMARY_ROUTE = "${{ always() && (needs.scope.result != 'success' || needs.scope.outputs.route != 'docs') }}"


# The first two steps of every required summary (decision 0068). A draft fails the first, on either route, and is told
# what to do. The second fails a run whose classifier succeeded without saying that this is no draft.
DRAFT_STEP = {
    "name": "Refuse a draft pull request",
    "if": "needs.scope.outputs.route == 'draft'",
    "run": "echo '::error::This pull request is a draft, so no heavy check ran. Mark it ready for review: that starts the "
           "run it needs. Do not re-run this one, it would fail again.'\nexit 1\n",
}
UNKNOWN_DRAFT_STEP = {
    "name": "Refuse a run that does not say whether it is a draft",
    "if": "needs.scope.result == 'success' && needs.scope.outputs.route != 'full'",
    "run": "echo '::error::The classifier did not say whether this pull request is a draft, so this check cannot pass.'\nexit 1\n",
}
REFUSAL_STEPS = [DRAFT_STEP, UNKNOWN_DRAFT_STEP]
EVIDENCE_ROUTE = ("(github.event_name == 'pull_request' && needs.scope.outputs.route != 'docs' && needs.scope.outputs.route "
                  "!= 'draft') || (github.event_name == 'push' && github.ref == 'refs/heads/main')")
# Decision 0067: the planted defects also run unless the lookup job succeeded with a citation, and it is never asked by hand.
UNCITED_ROUTE = ("${{ !cancelled() && needs.scope.result == 'success' && needs.scope.outputs.route != 'docs' && needs.scope.outputs.route != 'draft' "
                 "&& !(needs.cite.result == 'success' && needs.cite.outputs.cited == 'true') }}")
LOOKUP_ROUTE = "${{ needs.scope.outputs.route != 'docs' && needs.scope.outputs.route != 'draft' && github.event_name != 'workflow_dispatch' }}"
WORKER_ROUTES = {"cite": LOOKUP_ROUTE, "unchanged-kernels": UNCITED_ROUTE, "planted-defects-rust-shards": UNCITED_ROUTE,
                 "planted-defects-js-shards": UNCITED_ROUTE}
PULL_REQUEST_TYPES = ["opened", "synchronize", "reopened", "ready_for_review"]
DRAFT_WORKFLOWS = {
    "checks": (("checks", "windows_kernel", "windows_project", "cite", "unchanged-kernels", "planted-defects-rust-shards", "planted-defects-js-shards"),
               ("require-macos", "require-linux", "windows-check", "planted-defects-rust", "planted-defects-js")),
    "lint": (("python-and-workflows", "javascript", "rust"), ("lint-all",)),
    "metrics-self-test": (("self-test",), ()),
}


def draft_route_problems(filename: str, workflow: dict) -> list[str]:
    """A draft pull request starts no heavy check, its required summaries fail and never skip, and marking it ready
    starts the run its change needs (decision 0068)."""
    workers, summaries = DRAFT_WORKFLOWS[filename]
    jobs = workflow_jobs(workflow)
    found = []
    trigger = (workflow.get("on") or {}).get("pull_request")
    if trigger != {"types": PULL_REQUEST_TYPES}:
        found.append(f"list the pull request events {', '.join(PULL_REQUEST_TYPES)}, or marking a draft ready starts no run")
    for worker in workers:
        if jobs.get(worker, {}).get("if") != WORKER_ROUTES.get(worker, FULL_ROUTE):
            found.append(f"{worker} must not run on a draft pull request")
    for summary in summaries:
        job = jobs.get(summary, {})
        if job.get("if") != SUMMARY_ROUTE or "continue-on-error" in job or (job.get("steps") or [])[:2] != REFUSAL_STEPS:
            found.append(f"{summary} must first refuse a draft pull request, naming it, and a run that names no route")
    for job_id, job in jobs.items():
        name = job.get("name", "").strip() or job_id
        if job_id not in summaries and any(could_claim_check(name, required) for required in REQUIRED_CHECK_NAMES):
            found.append(f"{job_id} takes a required name with no summary that fails on a draft")
        if job_id in ("scope", *workers, *summaries):
            continue
        # Any other job must wait, without a status function, for one that a draft skips or fails, or name the route.
        condition, needs = str(job.get("if", "")), job.get("needs") or []
        waits = {needs} if isinstance(needs, str) else set(needs)
        held = waits & {*workers, *summaries} and not re.search(r"\b(?:always|failure|cancelled)\s*\(", condition)
        if not held and not (condition == EVIDENCE_ROUTE and "scope" in waits):
            found.append(f"{job_id} must not start on a draft pull request")
    return found


def gap_draft_pull_requests_run_no_heavy_checks() -> None:
    """Each push to a pull request still being written started about 1,000 runner-minutes, and GitHub counts a required
    check that was skipped as passed (decision 0068)."""
    loaded = {}
    for filename in DRAFT_WORKFLOWS:
        text = (ROOT / f".github/workflows/{filename}.yml").read_text(encoding="utf-8")
        loaded[filename] = pinned_workflow_reader()().load(text)
        problems.extend(f"{filename}.yml: {error}" for error in draft_route_problems(filename, loaded[filename]))
    if any(draft_route_problems(filename, workflow) for filename, workflow in loaded.items()):
        return

    def planted(filename: str, change) -> list[str]:
        workflow = copy.deepcopy(loaded[filename])
        change(workflow)
        return draft_route_problems(filename, workflow)

    for filename, (workers, summaries) in DRAFT_WORKFLOWS.items():
        plants = {f"the {kind} event left out": (lambda w, kind=kind: w["on"]["pull_request"]["types"].remove(kind))
                  for kind in PULL_REQUEST_TYPES}
        plants["the default events"] = lambda w: w["on"].update(pull_request=None)
        for worker in workers:
            plants[f"{worker} running on a draft"] = lambda w, job=worker: w["jobs"][job].update(
                {"if": "${{ needs.scope.outputs.route != 'docs' }}"})
        for summary in summaries:
            plants[f"{summary} without the draft step"] = lambda w, job=summary: w["jobs"][job]["steps"].pop(0)
            plants[f"{summary} passing when the classifier names no route"] = (
                lambda w, job=summary: w["jobs"][job]["steps"].pop(1))
            plants[f"{summary} skipped on a draft"] = lambda w, job=summary: w["jobs"][job].update({"if": FULL_ROUTE})
            plants[f"{summary} passing on a draft"] = lambda w, job=summary: w["jobs"][job]["steps"][0].update(
                run="echo draft\n")
            plants[f"{summary} ignoring its failure"] = lambda w, job=summary: w["jobs"][job].update({"continue-on-error": True})
        for job_id in workflow_jobs(loaded[filename]).keys() - {"scope", *workers, *summaries}:
            plants[f"{job_id} starting on a draft"] = lambda w, job=job_id: w["jobs"][job].update({"if": "always()"})
        plants["another heavy job"] = lambda w: w["jobs"].update(planted={"needs": "scope", "runs-on": "ubuntu-26.04"})
        plants["a required name with no summary"] = lambda w: w["jobs"].update(planted={"name": min(REQUIRED_CHECK_NAMES)})
        for label, change in plants.items():
            if not planted(filename, change):
                problems.append(f"{filename}.yml: the draft pull request guard does not notice {label}")


def gap_pull_request_scope() -> None:
    """A prose edit queued the entire qualification, and path filters can strand required names."""
    for filename, workers, summaries in (
        ("checks", ("checks", "windows_kernel", "windows_project", "cite", "unchanged-kernels", "planted-defects-rust-shards",
                    "planted-defects-js-shards"), ("windows-check", "planted-defects-rust", "planted-defects-js")),
        ("lint", ("python-and-workflows", "javascript", "rust"), ("lint-all",)),
        ("metrics-self-test", ("self-test",), ()),
    ):
        workflow = pinned_workflow_reader()().load((ROOT / f".github/workflows/{filename}.yml").read_text(encoding="utf-8"))
        jobs = workflow_jobs(workflow)
        scope = jobs.get("scope", {})
        if set(workflow.get("on", {}).get("pull_request") or {}) != {"types"} or not scope:
            problems.append(f"{filename}: require unfiltered pull requests and a change classifier")
            continue
        steps = scope.get("steps") or []
        checkout = steps[0].get("uses", "") if steps else ""
        expected = [
            {"uses": checkout, "with": {"persist-credentials": False, "fetch-depth": 0}},
            {"id": "classify", "run": "python3 -I .github/site/ci_scope.py"},
        ]
        if filename == "checks":
            expected.append({"if": "steps.classify.outputs.route == 'docs' || steps.classify.outputs.route == 'draft'",
                             "run": "python3 tools/check_repo.py"})
        if ("if" in scope or "needs" in scope or "continue-on-error" in scope
                or scope.get("outputs") != {"route": "${{ steps.classify.outputs.route }}"}
                or steps != expected or not checkout.startswith("actions/checkout@")):
            problems.append(f"{filename}: require complete history, shared classifier and applicable repository checks")
        for worker in workers:
            job = jobs.get(worker, {})
            waits = ["scope", "cite"] if WORKER_ROUTES.get(worker) == UNCITED_ROUTE else "scope"
            if job.get("needs") != waits or job.get("if") != WORKER_ROUTES.get(worker, FULL_ROUTE) or "continue-on-error" in job:
                problems.append(f"{filename}: {worker} may only omit documented prose changes and drafts")
        for summary in summaries:
            job = jobs.get(summary, {})
            if "scope" not in job.get("needs", []) or job.get("if") != SUMMARY_ROUTE:
                problems.append(f"{filename}: {summary} must judge every non-document run and failed scope")
        if filename == "checks":
            for system in ("macos", "linux"):
                gate = jobs.get(f"require-{system}", {})
                if (gate.get("name") != f"checks ({system})" or gate.get("needs") != ["scope", "checks"]
                        or gate.get("if") != SUMMARY_ROUTE or "continue-on-error" in gate
                        or gate.get("steps") != [*REFUSAL_STEPS, {"name": "Require complete platform qualification",
                            "env": {"QUALIFICATION": "${{ needs.checks.result }}"},
                            "run": 'test "$QUALIFICATION" = success'}]):
                    problems.append(f"checks: required {system} name must reject incomplete platform work")
    script = ROOT / ".github/site/ci_scope.py"
    if script.is_file():
        result = subprocess.run([sys.executable, "-I", str(script), "--self-test"], capture_output=True, text=True)
        if result.returncode:
            problems.append(f"CI change selection: {result.stderr}")
    else:
        problems.append("missing CI change selection")


def platform_vector_problems(jobs: dict) -> list[str]:
    """Both vector families require a completed result from each native kernel and platform."""
    platforms = (
        ("checks", (("macos", "full", "macos-"), ("linux", "full", "ubuntu-"))),
        ("windows_kernel", (("windows", "kernel", "windows-"),)),
    )
    kernels = {"Rust": "rust", "JavaScript": "javascript"}
    vectors = {"encoding": ("canonical", "run_vectors.py"), "path": ("path", "run_path_vectors.py")}
    unfiltered = (None, "success()", "${{ success() }}")
    found = []
    for job_id, systems in platforms:
        job = jobs.get(job_id, {})
        matrix = job.get("strategy", {}).get("matrix", {})
        for system, part, prefix in systems:
            rows = [row for row in matrix.get("include", [])
                    if (row.get("system"), row.get("part")) == (system, part)
                    and row.get("os", "").startswith(prefix)]
            if len(rows) != 1 or matrix.get("exclude"):
                found.append(f"{job_id}: vectors need the {system} runner in the {part} partition")
        if (job.get("runs-on") != "${{ matrix.os }}" or job.get("if") != FULL_ROUTE
                or job.get("continue-on-error") not in (None, False) or job.get("needs") != "scope"):
            found.append(f"{job_id}: the vector job must run on its matrix runners and require success")
        job_steps = job.get("steps", [])
        seeds = [step for step in job_steps if step.get("id") == "build_seed"]
        if (len(seeds) != 1
                or seeds[0].get("run") != "${{ matrix.python }} .github/site/vector_kernel.py out/vector-evidence/rust-build.json"
                or seeds[0].get("if") not in unfiltered
                or seeds[0].get("continue-on-error") not in (None, False)):
            found.append(f"{job_id}: require the recorded Rust vector build")
        for kernel, engine in kernels.items():
            for family, (suite, judge) in vectors.items():
                run = (f"${{{{ matrix.python }}}} .github/site/vector_receipts.py "
                       f"{engine} {suite} tools/{judge} out/vector-evidence/{engine}-{suite}.log")
                steps = [step for step in job_steps if step.get("run") == run]
                if (len(steps) != 1 or steps[0].get("if") != "${{ matrix.part != 'project' }}"
                        or steps[0].get("continue-on-error") not in (None, False)):
                    found.append(f"{job_id}: {kernel} {family} vectors must require success in the vector partition")
        uploads = [step for step in job_steps if step.get("with", {}).get("name") == "vector-evidence-${{ matrix.system }}"]
        if (len(uploads) != 1 or uploads[0].get("if") != "${{ matrix.part != 'project' }}"
                or not uploads[0].get("uses", "").startswith("actions/upload-artifact@")
                or uploads[0].get("continue-on-error") not in (None, False)
                or uploads[0]["with"].get("path") != "out/vector-evidence"
                or uploads[0]["with"].get("if-no-files-found") != "error"):
            found.append(f"{job_id}: retain the completed vector receipts for the measured platform")

    count = jobs.get("vector-evidence", {})
    steps = count.get("steps", [])
    gates = "github.event_name == 'pull_request' || (github.event_name == 'push' && github.ref == 'refs/heads/main')"
    if (count.get("needs") != ["checks", "windows_kernel"] or count.get("if") != gates
            or count.get("continue-on-error") not in (None, False)):
        found.append("vector-evidence: require the Linux, macOS and Windows jobs and count PR and protected push results")
    downloads = [step for step in steps if step.get("uses", "").startswith("actions/download-artifact@")]
    expected_downloads = {f"vector-evidence-{platform}":
                          f"${{{{ runner.temp }}}}/vector-inputs/vector-evidence-{platform}"
                          for platform in ("linux", "macos", "windows")}
    if (len(downloads) != 3 or any(step.get("if") not in unfiltered for step in downloads)
            or {step.get("with", {}).get("name"): step.get("with", {}).get("path") for step in downloads}
            != expected_downloads):
        found.append("vector-evidence: download the three exact hard-criterion producer archives")
    required_commands = {
        "python3 .github/site/test_vector_evidence.py": ("python3 .github/site/test_vector_evidence.py",),
        ".github/site/vector_status.py": (
            'V="$RUNNER_TEMP/venv-vectors"',
            'python3 -m venv "$V"',
            '"$V/bin/python" -m pip install --quiet --require-hashes -r .github/schema-validator.txt',
            '"$V/bin/python" .github/site/vector_status.py --artifacts "$RUNNER_TEMP/vector-inputs" '
            '--kernel kernel/target/release/dodona-kernel --output out/vector-status',
        ),
    }
    for command, lines in required_commands.items():
        matching = [step for step in steps if tuple(step.get("run", "").splitlines()) == lines]
        if (len(matching) != 1 or matching[0].get("if") not in unfiltered
                or matching[0].get("continue-on-error") not in (None, False)):
            found.append(f"vector-evidence: require {command}")
    uploads = [step for step in steps if step.get("uses", "").startswith("actions/upload-artifact@")]
    expected_name = "${{ github.event_name == 'push' && 'counted-platform-vector-evidence' || 'platform-vector-evidence-preview' }}"
    if (len(uploads) != 1 or uploads[0].get("if") not in unfiltered
            or uploads[0].get("continue-on-error") not in (None, False)
            or uploads[0].get("with", {}).get("name") != expected_name
            or uploads[0]["with"].get("path") != "out/vector-status"
            or uploads[0]["with"].get("if-no-files-found") != "error"):
        found.append("vector-evidence: retain the native count and distinguish preview from delivery")
    return found


def provider_guide_workflow_problems(jobs: dict) -> list[str]:
    found = []
    job = jobs.get("provider-guide-evidence", {})
    if (job.get("if") != EVIDENCE_ROUTE or job.get("continue-on-error") not in (None, False) or job.get("needs") != "scope"
            or job.get("runs-on") != "ubuntu-26.04"):
        found.append("provider guide evidence must run on pull requests and protected pushes")
    steps = job.get("steps", [])
    scripts = {
        "check the pinned Node version": ('test "$(node --version)" = "v$DODONA_NODE_FIXTURE_VERSION"',),
        "build the native kernel": ("cargo build --release --locked --manifest-path kernel/Cargo.toml",),
        "count the two guide criteria": (
            'V="$RUNNER_TEMP/venv-provider-guide"',
            'python3 -m venv "$V"',
            '"$V/bin/python" -m pip install --quiet --require-hashes -r .github/schema-validator.txt',
            '"$V/bin/python" .github/site/guide_status.py --kernel kernel/target/release/dodona-kernel '
            '--output out/provider-guide-status',
        ),
    }
    for description, lines in scripts.items():
        matching = [step for step in steps if tuple(step.get("run", "").splitlines()) == lines]
        if (len(matching) != 1 or matching[0].get("if") is not None
                or matching[0].get("continue-on-error") not in (None, False)):
            found.append(f"provider guide evidence must {description}")
    uploads = [step for step in steps if step.get("uses", "").startswith("actions/upload-artifact@")]
    name = "${{ github.event_name == 'push' && 'counted-provider-guide-evidence' || 'provider-guide-evidence-preview' }}"
    if (len(uploads) != 1 or uploads[0].get("if") is not None
            or uploads[0].get("continue-on-error") not in (None, False)
            or uploads[0].get("with", {}).get("name") != name
            or uploads[0]["with"].get("path") != "out/provider-guide-status"
            or uploads[0]["with"].get("if-no-files-found") != "error"):
        found.append("provider guide evidence must retain separate preview and protected results")
    return found


def gap_provider_guide_evidence_is_counted() -> None:
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    jobs = workflow_jobs(pinned_workflow_reader()().load(workflow))
    errors = provider_guide_workflow_problems(jobs)
    problems.extend(f"checks.yml: {error}" for error in errors)
    if errors:
        return
    job = jobs["provider-guide-evidence"]
    steps = job["steps"]
    for token, finding in ((".github/site/guide_status.py", "count the two guide criteria"),
                           ("actions/upload-artifact@", "retain separate preview and protected results")):
        optional = [step | {"continue-on-error": True} if token in json.dumps(step) else step for step in steps]
        changed = dict(jobs, **{"provider-guide-evidence": dict(job, steps=optional)})
        if not any(finding in error for error in provider_guide_workflow_problems(changed)):
            problems.append(f"the guide evidence check missed an optional step for {finding}")


def gap_native_vectors_run_on_every_platform() -> None:
    """A green qualification needs the required vector executions on each platform."""
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    jobs = workflow_jobs(pinned_workflow_reader()().load(workflow))
    errors = platform_vector_problems(jobs)
    problems.extend(f"checks.yml: {error}" for error in errors)
    if errors:
        return
    windows = jobs["windows_kernel"]
    removed = {key: value for key, value in jobs.items() if key != "windows_kernel"}
    if not any("windows runner" in error for error in platform_vector_problems(removed)):
        problems.append("the vector coverage check missed the removed Windows kernel job")
    unbound = [step | {"run": "cargo build --release"} if step.get("id") == "build_seed" else step
               for step in windows["steps"]]
    if not any("recorded Rust vector build" in error
               for error in platform_vector_problems(dict(jobs, windows_kernel=dict(windows, steps=unbound)))):
        problems.append("the vector coverage check missed an unrecorded Rust build")
    for change in ({"if": "matrix.os == 'ubuntu-26.04'"}, {"continue-on-error": True}):
        steps = [step | change if "out/vector-evidence/javascript-canonical.log" in step.get("run", "") else step
                 for step in windows["steps"]]
        changed = dict(jobs, windows_kernel=dict(windows, steps=steps))
        if not any("windows_kernel: JavaScript encoding vectors" in error for error in platform_vector_problems(changed)):
            problems.append(f"the vector coverage check missed a skippable or optional Windows step: {change}")
    count = jobs["vector-evidence"]
    for token, expected in (("vector-evidence-linux", "download the three exact"),
                            ("vector-evidence-windows", "download the three exact"),
                            (".github/site/vector_status.py", "require .github/site/vector_status.py"),
                            ("counted-platform-vector-evidence", "distinguish preview from delivery")):
        steps = [step for step in count["steps"] if token not in json.dumps(step)]
        changed = dict(jobs, **{"vector-evidence": dict(count, steps=steps)})
        if not any(expected in problem for problem in platform_vector_problems(changed)):
            problems.append(f"the vector coverage check missed the removed evidence step {token}")
    tests = "python3 .github/site/test_vector_evidence.py"
    fake = [step | {"run": f"echo {tests}"} if step.get("run") == tests else step for step in count["steps"]]
    optional = [step | {"continue-on-error": True} if step.get("uses", "").startswith("actions/upload-artifact@")
                else step for step in count["steps"]]
    for steps, finding in ((fake, "require " + tests), (optional, "distinguish preview from delivery")):
        changed = dict(jobs, **{"vector-evidence": dict(count, steps=steps)})
        if not any(finding in problem for problem in platform_vector_problems(changed)):
            problems.append(f"the vector coverage check missed a non-enforcing evidence step: {finding}")


def gap_reuse_is_decided_by_a_kernel_and_checked() -> None:
    """Every run used to start from nothing. Reuse must come from the kept ledger through a kernel, and a run must still fail when a check has no passing result."""
    workflow = (ROOT / ".github" / "workflows" / "models.yml").read_text(encoding="utf-8")
    commands = run_blocks(workflow)
    for needed, why in (("model_request.py prepare-policy", "the plan must validate the push policy"),
                        ("model_request.py dump-plan", "the site must plan state dumps separately"),
                        ("model_request.py run", "the native request must use the protected policy and kept ledger"),
                        ("out/seed/dodona-kernel run", "what runs must be decided by a kernel from the kept ledger"),
                        ("--plan plan.json --dumps", "collect must send only the state dumps the plan says"),
                        ("model_request.py status", "status must read the ledger under the same protected policy"),
                        ("node kernel2/dodona-kernel2.js status", "the other kernel must read the native ledger"),
                        ("model_results.py", "keeping a ledger requires all current passes and the raw case proof"),
                        ("check_transcript.py out/model-transcript.json out/runs/transcript-collect.json",
                         "the native and dump provider transcripts must both validate"),
                        ("tools/keep.py finish", "only the gated result is prepared for reuse"),
                        ("--status success", "only a successful run's ledger may be the starting point"),
                        ("--event push", "only a run a push started may be the starting point, never a pull request's"),
                        ('.head_repository.full_name', "the starting point must be a run of this repository, not a fork's"),
                        ("--branch main", "only a ledger kept on main may be the starting point")):
        if needed not in commands:
            problems.append(f".github/workflows/models.yml: {why} ({needed!r} is missing)")
    keep_receipt = workflow.find("name: dodona-kept")
    if keep_receipt < 0 or any(workflow.find(gate) < 0 or workflow.find(gate) > keep_receipt for gate in
                               ("model_results.py", "check_transcript.py out/model-transcript.json", "tools/keep.py finish")):
        problems.append(".github/workflows/models.yml: the kept artifact must follow the native result and transcript gates")
    evidence_gate = ".venv-examples/bin/python tools/check_examples.py --evidence-ledger out/dodona.ledger"
    model_job = workflow_jobs(pinned_workflow_reader()().load(workflow))["kernel-on-every-state"]
    steps = model_job["steps"]
    keep_step = next((index for index, step in enumerate(steps) if "tools/keep.py finish" in step.get("run", "")), -1)
    if "continue-on-error" in model_job or not any(
        index < keep_step and step.get("run", "").strip().splitlines()[-1:] == [evidence_gate]
        and "continue-on-error" not in step and step.get("if") in (None, "always()", "${{ always() }}")
        for index, step in enumerate(steps)
    ):
        problems.append(".github/workflows/models.yml: validate the evidence schemas before keeping the ledger")
    self_status_gates = (
        "self_status.py stage",
        "model_request.py self-status",
        "status < out/self-status-request.json > out/self-status-preflight.json",
        "self_status.py require-ready",
        "model_request.py self-run",
        "run < out/self-status-run-request.json > out/self-status-run.json",
        "status < out/self-status-request.json > out/project-status.json",
        "self_status.py require-counted",
        "check_transcript.py out/self-status-transcript.json",
        "--evidence-ledger out/self-status.ledger",
    )
    before_keep = "\n".join(step.get("run", "") for step in steps[:keep_step]
                             if "continue-on-error" not in step and "if" not in step)
    positions = [before_keep.find(command) for command in self_status_gates]
    if keep_step < 0 or min(positions) < 0 or positions != sorted(positions):
        problems.append(".github/workflows/models.yml: keeping the model ledger requires the ordered self-status preflight, counted result and schemas")
    import keep
    with tempfile.TemporaryDirectory() as tmp:
        report = pathlib.Path(tmp) / "status.json"
        for checks, want in (({"a": {"status": "passed"}}, 0), ({"a": {"status": "passed"}, "b": {"status": "unknown"}}, 1),
                             ({"a": {"status": "failed"}}, 1), ({}, 1)):
            report.write_text(json.dumps({"obligations": checks}), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                got = keep.require_passed(argparse.Namespace(status=report))
            if got != want:
                problems.append(f"tools/keep.py require-passed gives {got} for {checks}; it must give {want}")


def gap_one_reader_of_checker_output() -> None:
    """The provider and the older model tool each had their own reading of the checker's output and could have disagreed."""
    provider = (ROOT / "providers" / "tlc" / "provider.py").read_text(encoding="utf-8")
    older = (ROOT / "tools" / "check_models.py").read_text(encoding="utf-8")
    for name, text in (("providers/tlc/provider.py", provider), ("tools/check_models.py", older)):
        if "from judge import" not in text or "is violated" in text:
            problems.append(f"{name} must take its reading of the checker's output from providers/tlc/judge.py and hold no copy")


def gap_claims_name_real_properties() -> None:
    """A claim pointed at properties and defect cases that did not exist."""
    text = (ROOT / "spec" / "CLAIMS.md").read_text(encoding="utf-8")
    for section in re.split(r"^## ", text, flags=re.M):
        m = re.match(r"Modelled in `(\w+)/(\w+)\.tla`", section)
        if not m:
            continue
        model = (ROOT / "spec" / m.group(1) / f"{m.group(2)}.tla").read_text(encoding="utf-8")
        table = section.split("\n## ")[0]
        for row in re.findall(r"^\| C\d+ \|.*$", table, flags=re.M):
            cells = [c.strip() for c in row.strip("|").split("|")]
            for prop in re.findall(r"`(\w+)`", cells[3]):
                if not re.search(rf"^{prop}\b.*==", model, flags=re.M):
                    problems.append(f"spec/CLAIMS.md {cells[0]}: property {prop} is not defined in {m.group(2)}.tla")


CFG_KEYWORDS = {"CONSTANT", "CONSTANTS", "INIT", "NEXT", "SPECIFICATION", "INVARIANT", "INVARIANTS", "PROPERTY",
                "PROPERTIES", "SYMMETRY", "VIEW", "CONSTRAINT", "CONSTRAINTS", "ACTION_CONSTRAINT", "ACTION_CONSTRAINTS",
                "CHECK_DEADLOCK", "POSTCONDITION", "ALIAS"}


def checked_properties(cfg: str) -> list[str]:
    """The invariants and properties a model checker configuration checks, read as the checker reads it: by words,
    not lines, so a name on the line after its keyword, or after an indented keyword, is still one it checks."""
    text = re.sub(r"\(\*.*?\*\)", " ", cfg, flags=re.S)
    text = re.sub(r"\\\*[^\n]*", " ", text)
    found, section = [], None
    for word in text.split():
        if word in CFG_KEYWORDS:
            section = word
        elif section in ("INVARIANT", "INVARIANTS", "PROPERTY", "PROPERTIES"):
            found.append(word)
    return found


def gap_every_property_has_a_defect() -> None:
    """Design properties and planted defects must have matching cases."""
    for expected in sorted(ROOT.glob("spec/*/expected.json")):
        spec = json.loads(expected.read_text(encoding="utf-8"))
        guarded = {c["of"] for c in spec["cases"] if c["expect"] in ("violation", "temporal-violation")}
        design_properties = set()
        # An unreach_ configuration is a planted defect of a reachability case: it must show no
        # violation of the property its reach_ case violates. It is not a design, so it vouches
        # for no property, and its reach case must exist.
        reaches = {c.get("of") for c in spec["cases"] if c["config"].startswith("reach_") and c["expect"] == "violation"}
        for case in spec["cases"]:
            if case["config"].startswith("unreach_"):
                if case["expect"] != "no-violation" or case.get("of") not in reaches:
                    problems.append(f"{expected.parent.name}: no reachability case shows {case.get('of')!r}, which {case['config']} must remove")
                continue
            if case["expect"] != "no-violation":
                continue
            cfg = (expected.parent / case["config"]).read_text(encoding="utf-8")
            for prop in checked_properties(cfg):
                design_properties.add(prop)
                if prop not in guarded and prop != "TypeOK" and not prop.startswith("Never"):
                    problems.append(f"{expected.parent.name}: {prop} is checked in {case['config']} but no case shows it can fail")
        for case in spec["cases"]:
            if case["config"].startswith("mutant_") and case.get("of") not in design_properties:
                problems.append(f"{expected.parent.name}: no clean design configuration checks {case.get('of')!r} for {case['config']}")


def orphaned_defects(root: pathlib.Path) -> list[str]:
    """The cases that must show a violation, are not named as a reachability case, and break nothing a design checks;
    and those that use the provider's word "planted", which this check does not follow."""
    found = []
    for expected in sorted(root.glob("spec/*/expected.json")):
        cases = json.loads(expected.read_text(encoding="utf-8"))["cases"]
        checked = {prop for case in cases if case["expect"] == "no-violation" and not case["config"].startswith("unreach_")
                   for prop in checked_properties((expected.parent / case["config"]).read_text(encoding="utf-8"))}
        for case in cases:
            if "planted" in case:
                found.append(f"{expected.parent.name}: {case['config']} uses the word \"planted\", which the provider follows and "
                             "this check does not; name a planted defect mutant_ or unreach_")
            if case["expect"] != "no-violation" and not case["config"].startswith("reach_") and case.get("of") not in checked:
                found.append(f"{expected.parent.name}: {case['config']} breaks {case.get('of')!r}, which no design "
                             "configuration checks; a case that shows something can happen is named reach_")
    return found


def gap_a_defect_guards_something_whatever_its_name() -> None:
    """Issue 425: only a mutant_ or unreach_ name kept a planted defect from turning into an ordinary check unseen."""
    problems.extend(orphaned_defects(ROOT))
    for name, checked, orphan in (("assumption_lost", "Safe", False), ("assumption_lost", "Other", True),
                                  ("costs_more", "Other", True), ("mutant_a", "Other", True), ("reach_x", "Other", False)):
        with tempfile.TemporaryDirectory() as work:
            folder = pathlib.Path(work, "spec", "control")
            folder.mkdir(parents=True)
            (folder / "design.cfg").write_text(f"INVARIANT {checked}\n", encoding="utf-8")
            (folder / f"{name}.cfg").write_text("INVARIANT Safe\n", encoding="utf-8")
            (folder / "expected.json").write_text(json.dumps({"cases": [
                {"config": "design.cfg", "expect": "no-violation"},
                {"config": f"{name}.cfg", "expect": "violation", "of": "Safe"}]}), encoding="utf-8")
            if bool(orphaned_defects(pathlib.Path(work))) != orphan:
                problems.append(f"the orphaned-defect check judged {name} wrongly when the design checks {checked}")
    # Issue 461: the provider follows "planted" and this check does not, so the models here may not use the word.
    for name, word, refused in (("reach_x", {"planted": True}, True), ("design", {"planted": False}, True), ("reach_x", {}, False)):
        with tempfile.TemporaryDirectory() as work:
            folder = pathlib.Path(work, "spec", "control")
            folder.mkdir(parents=True)
            (folder / f"{name}.cfg").write_text("INVARIANT Safe\n", encoding="utf-8")
            (folder / "expected.json").write_text(json.dumps({"cases": [
                {"config": f"{name}.cfg", "expect": "no-violation" if name == "design" else "violation", "of": "Safe", **word}]}),
                encoding="utf-8")
            if bool(orphaned_defects(pathlib.Path(work))) != refused:
                problems.append(f"the orphaned-defect check judged {name} with {word or 'no word'} wrongly")


UNDECLARED_KIT = re.compile(r"\bkit\b[^.;,]*\b(?:perturbs|looks? for|finds?|detects?)\b", re.I)


def undeclared_input_claims(model: str, guide: str) -> list[str]:
    """The guide says a kit that looks for undeclared inputs is future work, so the model may not say one does."""
    if "to find undeclared inputs remains future work" not in " ".join(guide.split()):
        return ["docs/writing-a-provider.md no longer says that a kit \"to find undeclared inputs remains future work\", so what "
                "MODEL.md says of one was not judged: keep the sentence, or retire this check with the kit that makes it untrue"]
    return [f"MODEL.md says a kit looks for undeclared inputs, and docs/writing-a-provider.md says that is future work: {part}"
            for sentence in re.split(r"(?<=\.)\s", model) if "undeclared input" in sentence.lower()
            for part in [" ".join(sentence.split())] if UNDECLARED_KIT.search(part)]


def gap_the_model_claims_no_kit_for_undeclared_inputs() -> None:
    """Issue 426: MODEL.md said the kit perturbs a provider's environment; no case does, and the guide said so."""
    problems.extend(undeclared_input_claims((ROOT / "MODEL.md").read_text(encoding="utf-8"),
                                            (ROOT / "docs/writing-a-provider.md").read_text(encoding="utf-8")))
    old = "The conformance kit perturbs a provider's environment to look for undeclared inputs, and more."
    later = "A kit that perturbs an environment to find undeclared inputs\nremains future work."
    if not undeclared_input_claims(old, later):
        problems.append("the undeclared-input check missed the sentence it was written for")
    if not undeclared_input_claims("Nothing looks for undeclared inputs today.", "The kit has a case for them."):
        problems.append("the undeclared-input check turned itself off without a word when the guide's sentence changed")
    if undeclared_input_claims("Nothing looks for undeclared inputs today.", later):
        problems.append("the undeclared-input check refused a sentence that says nothing looks for them")


def cfg_constants(cfg: str) -> dict[str, str]:
    """The constants a model checker configuration assigns, each to its whole value as written: `N = 2` and
    `Gate <- Def` are kept apart by their operator, and a value such as `{"a", "b"}` is kept whole."""
    text = re.sub(r"\(\*.*?\*\)", " ", cfg, flags=re.S)
    text = re.sub(r"\\\*[^\n]*", " ", text)
    keyword = re.compile(r"(?<![\w\"])(" + "|".join(sorted(CFG_KEYWORDS, key=len, reverse=True)) + r")(?![\w\"])")
    marks = list(keyword.finditer(text))
    found: dict[str, str] = {}
    for at, mark in enumerate(marks):
        if mark.group(1) not in ("CONSTANT", "CONSTANTS"):
            continue
        section = text[mark.end():marks[at + 1].start() if at + 1 < len(marks) else len(text)]
        names = list(re.finditer(r"(?<![\w\"])(\w+)\s*(<-|=)", section))
        for index, name in enumerate(names):
            end = names[index + 1].start() if index + 1 < len(names) else len(section)
            found[name.group(1)] = name.group(2) + " " + " ".join(section[name.end():end].split())
    return found


def load_tlc_provider() -> types.ModuleType:
    import importlib.util
    spec = importlib.util.spec_from_file_location("tlc_provider_for_checks", ROOT / "providers/tlc/provider.py")
    provider = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(provider)
    return provider


def defect_credit_problems(root: pathlib.Path) -> list[str]:
    """Decision 0059: a planted defect that names its check with `for` runs under that check's constants, and the
    check it would be of without `for` keeps a defect of its own."""
    found: list[str] = []
    provider = load_tlc_provider()

    def credits(base: pathlib.Path, models: list[str]) -> dict:
        with contextlib.chdir(base):
            files = [{"path": p.relative_to(base).as_posix()} for m in models
                     for p in sorted((base / "spec" / m).iterdir()) if p.is_file()]
            return provider.enumerate_obligations({"files": files})

    moved = []
    for expected in sorted(root.glob("spec/*/expected.json")):
        model = expected.parent.name
        spec = json.loads(expected.read_text(encoding="utf-8"))
        listed = {case["config"] for case in spec["cases"]}
        for case in spec["cases"]:
            if "for" not in case:
                continue
            config, target = case["config"], case["for"]
            if not config.startswith(("mutant_", "unreach_")):
                found.append(f"{model}: {config} names a check with \"for\", but only a mutant_ or unreach_ case may")
                continue
            if not isinstance(target, str) or f"{target}.cfg" not in listed:
                found.append(f"{model}: {config} is for {target!r}, which is not a case in this model")
                continue
            mine = cfg_constants((expected.parent / config).read_text(encoding="utf-8"))
            theirs = cfg_constants((expected.parent / f"{target}.cfg").read_text(encoding="utf-8"))
            for name, value in sorted(theirs.items()):
                if not name.startswith("Mutant") and mine.get(name) != value:
                    found.append(f"{model}: {config} is for {target}, but does not run under its constants: "
                                 f"{target}.cfg has {name} {value}, and {config} has "
                                 + (f"{name} {mine[name]}" if name in mine else f"no {name}"))
            moved.append((model, config, target))
    if not moved:
        return found
    models = sorted({model for model, _, _ in moved})
    named = credits(root, models)
    for item in named["rejected"]:
        found.append(f"the model provider refuses {item['name']}: {item['code']}, {item['detail']}")
    kept: dict[str, int] = {}
    for item in named["obligations"]:
        if "defect_of" in item:
            kept[item["defect_of"]] = kept.get(item["defect_of"], 0) + 1
    with tempfile.TemporaryDirectory() as work:
        base = pathlib.Path(work)
        for model in models:
            shutil.copytree(root / "spec" / model, base / "spec" / model)
            expected = base / "spec" / model / "expected.json"
            spec = json.loads(expected.read_text(encoding="utf-8"))
            spec["cases"] = [{k: v for k, v in case.items() if k != "for"} for case in spec["cases"]]
            expected.write_text(json.dumps(spec), encoding="utf-8")
        first = {item["name"]: item.get("defect_of") for item in credits(base, models)["obligations"]}
    for model, config, target in moved:
        left = first.get(f"{model}/{config[:-4]}")
        if left and left != f"{model}/{target}" and not kept.get(left):
            found.append(f"{model}: {config} is for {target}, and leaves {left} with no planted defect of its own")
    return sorted(set(found))


def gap_a_named_defect_runs_under_its_checks_constants() -> None:
    """Decision 0059: credit a defect to a check only if it shows that check, under its own constants, can fail."""
    problems.extend(defect_credit_problems(ROOT))
    design = "SPECIFICATION Spec\nCONSTANTS\n    N = {n}\n    Mutant = \"{m}\"\nINVARIANT Safe\n"
    configs = {"design.cfg": design.format(n=1, m="none"), "design_two.cfg": design.format(n=2, m="none"),
               "mutant_a.cfg": design.format(n=2, m="a"), "mutant_b.cfg": design.format(n=1, m="b")}

    def plant(fors: dict[str, str], changed: dict[str, str] | None = None) -> list[str]:
        with tempfile.TemporaryDirectory() as work:
            folder = pathlib.Path(work, "spec", "control")
            folder.mkdir(parents=True)
            (folder / "M.tla").write_text("---- MODULE M ----\n====\n", encoding="utf-8")
            for name, text in {**configs, **(changed or {})}.items():
                (folder / name).write_text(text, encoding="utf-8")
            cases = [{"config": "design.cfg", "expect": "no-violation", "expect_exit": 0},
                     {"config": "design_two.cfg", "expect": "no-violation", "expect_exit": 0},
                     {"config": "mutant_a.cfg", "expect": "violation", "expect_exit": 12, "of": "Safe"},
                     {"config": "mutant_b.cfg", "expect": "violation", "expect_exit": 12, "of": "Safe"}]
            cases = [dict(case, **({"for": fors[case["config"]]} if case["config"] in fors else {})) for case in cases]
            (folder / "expected.json").write_text(json.dumps(
                {"model": "M.tla", "arguments": ["-config", "<config>", "M.tla"], "cases": cases}), encoding="utf-8")
            return defect_credit_problems(pathlib.Path(work))

    if plant({"mutant_a.cfg": "design_two"}):
        problems.append("the named-defect check refused a defect that runs under its check's constants")
    if not any("does not run under its constants" in p for p in plant({"mutant_b.cfg": "design_two"})):
        problems.append("the named-defect check missed a defect named for a check whose constants it does not share")
    both = plant({"mutant_a.cfg": "design_two", "mutant_b.cfg": "design_two"}, {"mutant_b.cfg": design.format(n=2, m="b")})
    if not any("leaves control/design with no planted defect" in p for p in both):
        problems.append("the named-defect check missed a check left with no defect of its own")
    if not any("only a mutant_ or unreach_ case may" in p for p in plant({"design.cfg": "design_two"})):
        problems.append("the named-defect check missed \"for\" on a case that is not a planted defect")


def gap_decisions_are_well_formed() -> None:
    """Decisions were marked accepted that the owner had not read; one lacked a falsifier."""
    allowed = {"proposed", "accepted", "superseded", "rejected"}
    for path in sorted((ROOT / "decisions").glob("[0-9]*.md")):
        text = path.read_text(encoding="utf-8")
        m = re.search(r"^status: (\w+)$", text, flags=re.M)
        if not m or m.group(1) not in allowed:
            problems.append(f"decisions/{path.name}: status is missing or not one of {sorted(allowed)}")
        for heading in ("## Context", "## Decision", "## What would show this wrong"):
            if heading not in text:
                problems.append(f"decisions/{path.name}: no '{heading}' section")
        if not re.search(rf'^id: "{path.name[:4]}"$', text, flags=re.M):
            problems.append(f"decisions/{path.name}: id does not match the file name")


def gap_vocabulary_is_the_same_everywhere() -> None:
    """Capability and level names drifted between the schema and the prose."""
    common = json.loads((ROOT / "protocol" / "common.schema.json").read_text(encoding="utf-8"))["$defs"]
    prose = "".join((ROOT / f).read_text(encoding="utf-8") for f in ("ARCHITECTURE.md", "MODEL.md", "protocol/README.md"))
    for cap in common["capability"]["enum"]:
        if f"`{cap}`" not in prose:
            problems.append(f"capability {cap} is in the schema but not described in the documents")
    for cap in set(re.findall(r"`([a-z]+\.[a-z]+)`", prose)):
        if cap.split(".")[0] in {"intent", "decision", "definition", "artifact", "obligation", "conformance", "run", "tool", "store"}:
            if cap not in common["capability"]["enum"] and cap not in {"run.poll", "run.cancel"}:
                problems.append(f"capability {cap} is described in the documents but not in the schema")
    model = (ROOT / "MODEL.md").read_text(encoding="utf-8")
    for key in ("separation", "assurance", "gate", "verdict", "status"):
        for value in common[key]["enum"]:
            explained = f"`{value}`" in model or f"`{value}`" in prose
            if key == "gate":  # gates are written as plain words in the tables
                explained = re.search(rf"\b{value}\b", model, flags=re.I) is not None
            if not explained:
                problems.append(f"{key} value {value} is in the schema but not explained in the documents")


SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "csh", "tcsh", "fish", "pwsh", "powershell"}


def is_shell_script(path: pathlib.Path, head: bytes) -> bool:
    """A shell script by its suffix, or by a first line that starts a shell, with or without `env`."""
    if path.suffix in {".sh", ".bat", ".cmd", ".ps1"}:
        return True
    if not head.startswith(b"#!"):
        return False
    words = head[2:].split(b"\n", 1)[0].decode("utf-8", "replace").split()
    if words and words[0].rsplit("/", 1)[-1] == "env":
        words = [w for w in words[1:] if not w.startswith("-")]
    return bool(words) and words[0].rsplit("/", 1)[-1] in SHELLS


def gap_nothing_private_or_unportable() -> None:
    """The repository is public and must run on three platforms. Every tracked file is read, whatever its suffix,
    and a Windows home path is found with one backslash or two (as JSON writes it)."""
    private = re.compile(r"/Users/|/home/[a-z]|\bC:(?:\\{1,2}|/)Users")
    listed = tracked_files()
    # Untracked files (build output, a local environment) are read as before, by suffix; every tracked file is read.
    paths = {p.relative_to(ROOT).as_posix(): p for p in repo_files()
             if p.suffix in {".md", ".json", ".toml", ".py", ".yml", ".tla", ".cfg", ".rs"}}
    paths.update({rel: ROOT / rel for rel in (listed or []) if (ROOT / rel).is_file()})
    for rel, path in sorted(paths.items()):
        if rel.startswith("spec/runs/"):
            continue
        data = path.read_bytes()
        if is_shell_script(path, data[:256]):
            problems.append(f"{rel}: shell scripts are not allowed (decision 0009)")
        if b"\0" in data or rel == "tools/check_repo.py":
            continue  # not text, or the checks' own planted paths
        if private.search(data.decode("utf-8", errors="replace")):
            problems.append(f"{rel}: contains a private or absolute path")


def gap_owner_rule_review_is_exact() -> None:
    """An approval cannot move with a new head, merge base or map."""
    import check_docs

    review = getattr(check_docs, "owner_rule_review", None)
    if review is None:
        problems.append("check_docs.py: the protected owner's exact map review cannot be applied")
        return
    parent, head = "1" * 40, "2" * 40
    before, after = "previous rules", "reviewed rules"
    digest = lambda text: hashlib.sha256(text.encode("utf-8")).hexdigest()
    approvals = {(parent, head, digest(before), digest(after)): "0037"}
    inputs = (parent, head, before, before, after)
    if review(approvals, *inputs) != "0037":
        problems.append("check_docs.py: the exact approved map review was refused")
    for position, unapproved in enumerate(("3" * 40, "4" * 40, "old map", "new main map", "edited map")):
        changed = list(inputs)
        changed[position] = unapproved
        if review(approvals, *changed) is not None:
            problems.append(f"check_docs.py: an owner review carried across changed input {position + 1}")
    if review(approvals, parent, None, before, before, after) is not None:
        problems.append("check_docs.py: an owner review accepted a working tree")

    base_map = {"rule": [], "exempt": [], "absent": [], "known": []}
    rule = {"id": "probe", "code": ["newdir/tool.py"], "docs": ["README.md"], "why": "explains the tool"}
    head_map = {**base_map, "rule": [rule]}
    changed = [("A", "newdir/tool.py")]
    reviewed = {"rule_review": "0040"}
    rejected, _ = check_docs.judge_change(changed, {"README.md"}, [], base_map, head_map)
    passed, notes = check_docs.judge_change(changed, {"README.md"}, [], base_map, head_map, **reviewed)
    if len(rejected) != 1 or not rejected[0].endswith(check_docs.JUDGING) or passed or not any("owner review 0040" in n for n in notes):
        problems.append("check_docs.py: the owner review did not resolve only the rule-change diagnostic")
    for extra_changes, docs, proposed_map, expected in (
        ([], set(), head_map, "rule probe:"),
        ([("M", "tools/check_docs.py")], {"README.md"}, head_map, f"tools/check_docs.py: this change {check_docs.JUDGING}"),
        ([("M", "decisions/owner-approvals/0040-documentation-bindings.md")], {"README.md"}, head_map,
         f"decisions/owner-approvals/0040-documentation-bindings.md: this change {check_docs.JUDGING}"),
        ([], {"README.md"}, {**head_map, "exempt": [{"paths": ["legacy/*"], "why": "new exception"}]}, "adds or alters [[exempt]]"),
        ([], {"README.md"}, {**head_map, "known": [{"check": "probe", "problem": "new drift"}]}, "adds or alters [[known]]"),
    ):
        found, _ = check_docs.judge_change(changed + extra_changes, docs, [], base_map, proposed_map, **reviewed)
        if not any(expected in problem for problem in found):
            problems.append(f"check_docs.py: an owner review hid {expected!r}")


def action_ref_problem(use, local_refs: set[str]) -> str | None:
    if not isinstance(use, str) or not use.strip():
        return "action reference must be text"
    use = use.strip()
    if use.startswith(("./", ".\\")):
        if use not in local_refs:
            return f"local action or workflow {use!r} is outside the audited inventory"
    elif not re.search(r"@[0-9a-f]{40}$", use):
        return f"action {use!r} is not pinned to a commit"
    return None


def action_step_problems(steps, local_refs: set[str], owner: str) -> list[str]:
    if not isinstance(steps, list):
        return [f"{owner}: steps is not a list"]
    found = []
    for number, step in enumerate(steps, 1):
        location = f"{owner} step {number}"
        if not isinstance(step, dict):
            found.append(f"{location}: not a mapping")
            continue
        if "uses" not in step:
            continue
        use = step["uses"]
        pin_problem = action_ref_problem(use, local_refs)
        if pin_problem:
            found.append(f"{location}: {pin_problem}")
        if not isinstance(use, str) or use.strip().partition("@")[0].casefold() != "actions/checkout":
            continue
        inputs = step.get("with")
        if not isinstance(inputs, dict):
            inputs = {}
        values = [value for key, value in inputs.items()
                  if isinstance(key, str) and key.casefold() == "persist-credentials"]
        credential = values[0] if len(values) == 1 else None
        if credential is not False and (not isinstance(credential, str) or credential.strip().casefold() != "false"):
            found.append(f"{location}: a checkout that does not set persist-credentials: false in its with mapping")
    return found


def workflow_action_problems(data, text: str, local_workflows: set[str], local_actions: set[str]) -> tuple[dict[str, dict], list[str]]:
    jobs = workflow_jobs(data)
    triggers = data.get("on", {})
    if isinstance(triggers, str):
        triggers = [triggers]
    if not isinstance(triggers, (dict, list)) or not all(isinstance(event, str) for event in triggers):
        raise ValueError("workflow events are not named")
    events = {event.casefold() for event in triggers}
    found = []
    if "workflow_run" in events:
        found.append("is started by workflow_run, which runs with the base's token on another run's outcome")
    if "self-hosted" in text:
        trigger = text.split("jobs:", 1)[0]
        if "pull_request" in trigger or events & {"pull_request", "pull_request_target"}:
            found.append("runs on a self-hosted runner and is triggered by pull requests")
        if "github.ref == 'refs/heads/main'" not in text or "github.repository == 'sloik/dodona'" not in text:
            found.append("self-hosted job is not restricted to this repository's main branch")
    if "permissions" not in data:
        found.append("no explicit permissions")
    found.extend(pull_request_target_problems(text, "pull_request_target" in events))
    for job_id, job in jobs.items():
        if "uses" in job:
            pin_problem = action_ref_problem(job["uses"], local_workflows)
            if pin_problem:
                found.append(f"job {job_id}: {pin_problem}")
        found.extend(action_step_problems(job.get("steps", []), local_actions, f"job {job_id}"))
    return jobs, found


def job_can_report_check(job_id: str, job: dict, context: str) -> bool:
    name = job.get("name", "").strip() or job_id
    if could_claim_check(name, context):
        return True
    # GitHub can append matrix values to a job name. The values may be computed.
    strategy = job.get("strategy", {})
    base, separator, values = context.rpartition(" (")
    return (isinstance(strategy, dict) and "matrix" in strategy and bool(separator)
            and values.endswith(")") and could_claim_check(name, base))


def required_check_problems(
    workflows: dict[str, dict[str, dict]], composites: dict[str, list[tuple[str, object]]],
    required_checks: frozenset[str],
) -> list[str]:
    """Follow the local workflow and composite graph from each required check."""
    found, jobs, actions = [], set(), set()
    for context in sorted(required_checks):
        roots = {(file, job_id) for file, contents in workflows.items() for job_id, job in contents.items()
                 if job_can_report_check(job_id, job, context)}
        if not roots:
            found.append(f"required check {context!r}: no matching workflow job")
        jobs.update(roots)

    def check_steps(steps, owner):
        if not isinstance(steps, list):
            return  # The Actions YAML check reports malformed steps.
        for number, step in enumerate(steps, 1):
            if not isinstance(step, dict):
                continue
            if "continue-on-error" in step:
                found.append(f"{owner} step {number}: continue-on-error is forbidden behind a required check")
            use = step.get("uses")
            if isinstance(use, str) and use.strip() in composites:
                actions.add(use.strip())

    seen_jobs = set()
    while jobs:
        location = jobs.pop()
        if location in seen_jobs:
            continue
        seen_jobs.add(location)
        file, job_id = location
        job = workflows[file][job_id]
        owner = f"{file}: job {job_id}"
        if "continue-on-error" in job:
            found.append(f"{owner}: continue-on-error is forbidden behind a required check")
        check_steps(job.get("steps", []), owner)
        needs = job.get("needs", [])
        if isinstance(needs, str):
            needs = [needs]
        if not isinstance(needs, list) or not all(isinstance(need, str) for need in needs):
            found.append(f"{owner}: needs must name jobs behind a required check")
        else:
            for dependency in needs:
                if dependency in workflows[file]:
                    jobs.add((file, dependency))
                else:
                    found.append(f"{owner}: unknown needed job {dependency!r}")
        if "uses" in job:
            use = job["uses"]
            local = use.strip()[2:] if isinstance(use, str) and use.strip().startswith("./") else None
            if local in workflows:
                jobs.update((local, nested_id) for nested_id in workflows[local])
            else:
                found.append(f"{owner}: cannot audit the required reusable workflow {use!r}")

    seen_actions = set()
    while actions:
        call = actions.pop()
        if call in seen_actions:
            continue
        seen_actions.add(call)
        for file, steps in composites[call]:
            check_steps(steps, f"{file}: composite")
    return sorted(found)


def github_action_problems(root: pathlib.Path, required_checks: frozenset[str] = frozenset()) -> list[str]:
    import check_docs
    try:
        reader = pinned_workflow_reader()
    except (OSError, ValueError, zipfile.BadZipFile, check_docs.CannotRun) as err:
        return [f"workflow YAML reader: {err}"]
    workflows = {path for path in root.glob(".github/workflows/*") if path.suffix in (".yml", ".yaml") and path.is_file()}
    actions = {path for path in root.glob(".github/actions/**/action.*")
               if path.name in ("action.yml", "action.yaml") and path.is_file()}
    workflow_refs = {"./" + path.relative_to(root).as_posix() for path in workflows}
    action_refs = {"./" + path.parent.relative_to(root).as_posix() for path in actions}
    workflow_jobs_by_file = {}
    composites = {}
    found = []
    for path in sorted(workflows | actions):
        name = path.relative_to(root).as_posix()
        try:
            if path.is_symlink():
                raise ValueError("workflow or action manifest is a symlink")
            text = path.read_text(encoding="utf-8")
            data = reader().load(text)
            if path in workflows:
                jobs, errors = workflow_action_problems(data, text, workflow_refs, action_refs)
                workflow_jobs_by_file[name] = jobs
            else:
                runs = data.get("runs") if isinstance(data, dict) else None
                if not isinstance(runs, dict) or not isinstance(runs.get("using"), str):
                    raise ValueError("action manifest needs a named runs.using")
                errors = []
                if runs["using"].casefold() == "composite":
                    steps = runs.get("steps")
                    errors = action_step_problems(steps, action_refs, "composite")
                    ref = "./" + path.parent.relative_to(root).as_posix()
                    composites.setdefault(ref, []).append((name, steps))
        except Exception as err:  # noqa: BLE001 - unreadable action YAML cannot pass the guard
            found.append(f"{name}: cannot read Actions YAML ({err})")
        else:
            found.extend(f"{name}: {error}" for error in errors)
    found.extend(required_check_problems(workflow_jobs_by_file, composites, required_checks))
    return found


def github_action_controls() -> list[str]:
    """Check both file discovery and the input seen by the action."""
    checkout = "actions/checkout@" + "a" * 40

    def workflow(steps, event="push"):
        return ("permissions: {contents: read}\n"
                f"on: {event}\n"
                "jobs:\n  fixture:\n    runs-on: ubuntu-26.04\n" + steps)

    def composite(steps):
        return "name: Fixture\ndescription: A local checker fixture\nruns:\n  using: composite\n" + steps

    actions = ".github/actions/"
    workflows = ".github/workflows/"
    bad = {
        workflows + "plain.yml": workflow(f"    steps:\n      - uses: {checkout}\n"),
        workflows + "target.yml": workflow(
            f"    steps: [{{uses: {checkout}, with: {{persist-credentials: true}}}}]\n", "pull_request_target"),
        workflows + "expression.yml": workflow(
            f"    steps: [{{uses: {checkout}, with: {{persist-credentials: '${{{{ inputs.persist }}}}'}}}}]\n"),
        workflows + "quoted.yml": workflow(f'    steps:\n      - uses: "{checkout}"\n'),
        workflows + "folded.yml": workflow(f"    steps:\n      - uses: >-\n          {checkout}\n"),
        workflows + "case.yml": workflow(f"    steps:\n      - uses: {checkout.replace('actions/checkout', 'Actions/Checkout')}\n"),
        workflows + "flow.yml": workflow(f"    steps: [{{uses: {checkout}}}]\n"),
        workflows + "env.yml": workflow(f"    steps:\n      - uses: {checkout}\n        env:\n          persist-credentials: false\n"),
        workflows + "misplaced.yml": workflow(f'    steps:\n      - uses: {checkout}\n        with: {{note: "persist-credentials: false"}}\n'),
        workflows + "extension.yaml": workflow(f"    steps:\n      - uses: {checkout}\n"),
        workflows + "ambiguous.yaml": workflow(f"    steps: [{{uses: {checkout}, with: {{persist-credentials: false, Persist-Credentials: true}}}}]\n"),
        actions + "nested/missing/action.yml": composite(f"  steps: [{{uses: {checkout}}}]\n"),
        actions + "nested/missing-yaml/action.yaml": composite(f"  steps: [{{uses: {checkout}}}]\n"),
    }
    other = {
        workflows + "outside.yaml": (workflow("    steps: [{uses: ./outside}]\n"), "outside the audited inventory"),
        workflows + "windows-local.yaml": (
            workflow(f"    steps: [{{uses: '.{chr(92)}outside@{'a' * 40}'}}]\n"), "outside the audited inventory"),
        workflows + "unreadable.yaml": ("jobs: [", "cannot read Actions YAML"),
        actions + "unpinned/action.yaml": (
            composite("  steps: [{uses: actions/checkout@main, with: {persist-credentials: false}}]\n"), "not pinned to a commit"),
        workflows + "event.yaml": (workflow("    steps: [{run: echo example}]\n",
                                            '{"workflow\\u005frun": {workflows: [Other], types: [completed]}}'), "started by workflow_run"),
    }
    good = {
        workflows + "safe.yml": workflow(
            f'    steps: [{{uses: "{checkout}", with: {{persist-credentials: "false"}}}}]\n', "pull_request_target"),
        workflows + "local.yaml": workflow("    steps: [{uses: ./.github/actions/nested/good}]\n"),
        actions + "nested/good/action.yaml": composite(
            f"  steps:\n    - uses: >-\n        {checkout}\n      with: {{persist-credentials: false}}\n"),
        workflows + "shell-text.yml": workflow("    steps:\n      - run: |\n          echo 'uses: actions/checkout@main'\n"),
    }
    with tempfile.TemporaryDirectory(prefix="dodona-action-controls-") as directory:
        root = pathlib.Path(directory)
        for file, text in {**bad, **good, **{path: text for path, (text, _) in other.items()}}.items():
            path = root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        found = github_action_problems(root)
    missing = [f"the action guard missed {file}" for file in bad
               if not any(error.startswith(file + ":") and "does not set persist-credentials: false" in error for error in found)]
    missing.extend(f"the action guard missed {file}" for file, (_, why) in other.items()
                   if not any(error.startswith(file + ":") and why in error for error in found))
    missing.extend(f"the action guard refused valid {file}" for file in good
                   if any(error.startswith(file + ":") for error in found))
    return missing


# Effective main-ruleset contexts. Keep this offline snapshot in sync with the ruleset.
REQUIRED_CHECK_NAMES = frozenset({
    "checks (linux)", "checks (macos)", "checks (windows)",
    "planted defects (first kernel)", "planted defects (second kernel)", "lint",
})


def required_job_controls() -> list[str]:
    workflows = ".github/workflows/"
    actions = ".github/actions/"
    files = {
        workflows + "required.yaml": """permissions: {contents: read}
on: pull_request
jobs:
  gate:
    name: checks (${{ matrix.system }})
    strategy: {matrix: {system: [linux]}}
    runs-on: ubuntu-26.04
    needs: [bridge, missing-job]
    continue-on-error: true
    steps: [{run: echo gate}]
  bridge:
    runs-on: ubuntu-26.04
    needs: [leaf, local-call, remote-call]
    steps: [{uses: ./.github/actions/outer}]
  leaf:
    runs-on: ubuntu-26.04
    steps: [{run: exit 1, "continue-on-\\u0065rror": '${{ github.event_name == "push" }}'}]
  local-call:
    uses: ./.github/workflows/local.yaml
  remote-call:
    uses: other/project/.github/workflows/remote.yml@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
  optional:
    runs-on: ubuntu-26.04
    continue-on-error: true
    steps: [{uses: ./.github/actions/optional}]
  fallback:
    strategy: {matrix: {version: [modern]}}
    runs-on: ubuntu-26.04
    continue-on-error: true
    steps: [{run: echo check}]
""",
        workflows + "local.yaml": """permissions: {contents: read}
on: workflow_call
jobs:
  nested:
    runs-on: ubuntu-26.04
    steps: [{run: exit 1, continue-on-error: true}]
""",
        actions + "outer/action.yml": """runs:
  using: composite
  steps: [{uses: ./.github/actions/inner}]
""",
        actions + "inner/action.yaml": """runs:
  using: composite
  steps: [{run: exit 1, shell: bash, continue-on-error: true}]
""",
        actions + "optional/action.yml": """runs:
  using: composite
  steps: [{run: exit 1, shell: bash, continue-on-error: true}]
""",
    }
    with tempfile.TemporaryDirectory(prefix="dodona-required-controls-") as directory:
        root = pathlib.Path(directory)
        for name, source in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        found = github_action_problems(root, frozenset({"checks (linux)", "fallback (modern)", "absent check"}))

    expected = (
        ("required.yaml: job gate", "continue-on-error"),
        ("required.yaml: job leaf step 1", "continue-on-error"),
        ("required.yaml: job fallback", "continue-on-error"),
        ("local.yaml: job nested step 1", "continue-on-error"),
        ("inner/action.yaml: composite step 1", "continue-on-error"),
        ("required.yaml: job remote-call", "cannot audit the required reusable workflow"),
        ("required.yaml: job gate", "unknown needed job"),
        ("required check 'absent check'", "no matching workflow job"),
    )
    missing = [f"the required-check guard missed {location} ({reason})" for location, reason in expected
               if not any(location in error and reason in error for error in found)]
    if any("job optional" in error or "optional/action.yml" in error for error in found):
        missing.append("the required-check guard treated an unrelated job or action as required")
    return missing


def gap_workflows_are_safe() -> None:
    """Check protected workflow execution, pinned actions and checkout credentials."""
    problems.extend(github_action_problems(ROOT, REQUIRED_CHECK_NAMES))
    problems.extend(github_action_controls())
    problems.extend(required_job_controls())
    # The guard must be seen to fail: each unsafe edit of the workflow that uses pull_request_target is planted.
    docs = ROOT / ".github" / "workflows" / "docs.yml"
    text = docs.read_text(encoding="utf-8") if docs.exists() else ""
    for old, new in (("python3 -I tools/check_docs.py diff", "python3 tools/check_docs.py diff"),
                     ("fetch-depth: 0", "fetch-depth: 0\n          ref: ${{ github.event.pull_request.head.sha }}"),
                     ("contents: read", "contents: write"),
                     ("refs/pull/$PR_NUMBER/head:", "refs/pull/$PR_NUMBER/merge:"),
                     ("PR_HEAD: ${{ github.event.pull_request.head.sha }}", "PR_HEAD: ${{ github.event.pull_request.merge_commit_sha }}"),
                     ('git checkout --quiet --detach "$BASE"', 'git checkout --quiet --detach "$HEAD"'),
                     ('git checkout --quiet --detach "$BASE"', 'git worktree add "$RUNNER_TEMP/pr" "$HEAD"'),
                     ('git checkout --quiet --detach "$BASE"', 'git switch --detach "$HEAD"'),
                     ("run: |\n", 'run: |\n          echo "${{ github.event.pull_request.title }}"\n'),
                     ("run: |\n", 'run: |\n          echo "${{ github.head_ref }}"\n')):
        if "pull_request_target" in text and (old not in text or not pull_request_target_problems(text.replace(old, new, 1))):
            problems.append(f".github/workflows/docs.yml: the pull_request_target guard does not notice {new.strip()!r}")


def pinned_workflow_reader():
    """Verify the pure YAML wheel before unpacking it outside the checkout."""
    pins = [line.strip() for line in (ROOT / ".github/yaml-reader.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]
    pin = re.fullmatch(r"(\.github/vendor/[A-Za-z0-9_.-]+\.whl)\s+--hash=sha256:([0-9a-f]{64})", pins[0]) if len(pins) == 1 else None
    if pin is None:
        raise ValueError("expected one pinned workflow YAML wheel")
    wheel = ROOT / pin[1]
    if wheel.is_symlink():
        raise ValueError("workflow YAML wheel must be a regular file")
    data = wheel.read_bytes()
    if hashlib.sha256(data).hexdigest() != pin[2]:
        raise ValueError("workflow YAML wheel does not match its SHA-256 pin")
    _, reader = load_workflow_wheel(data)
    return reader


@cache
def load_workflow_wheel(data: bytes):
    import check_docs
    unpacked = tempfile.TemporaryDirectory(prefix="dodona-yaml-reader-")
    root = pathlib.Path(unpacked.name)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as wheel:
            wheel.extractall(root)
        # A regular parent package keeps ambient ruamel installations from shadowing this wheel.
        (root / "ruamel" / "__init__.py").touch()
        sys.path.insert(0, str(root))
        try:
            check_docs._yaml_reader()
        finally:
            sys.path.remove(str(root))
        if root not in pathlib.Path(sys.modules["ruamel.yaml"].__file__).parents:
            raise ValueError("workflow YAML parser was loaded from outside the pinned wheel")
    except BaseException:
        unpacked.cleanup()
        raise
    # Hold the temporary directory for the same lifetime as the cached parser factory.
    return unpacked, check_docs._yaml_reader

def workflow_jobs(data) -> dict[str, dict]:
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), dict):
        raise ValueError("jobs is not a mapping")
    jobs = data["jobs"]
    for job_id, job in jobs.items():
        if not isinstance(job_id, str) or not isinstance(job, dict):
            raise ValueError(f"job {job_id!r} is not a named mapping")
        if "name" in job and not isinstance(job["name"], str):
            raise ValueError(f"job {job_id!r} has a name that is not text")
    return jobs


def could_claim_check(name: str, expected: str) -> bool:
    """Preserve literal text and treat each Actions expression as an unknown string."""
    # An Actions string uses single quotes and escapes them by doubling them.
    expression = r"\$\{\{(?:[^'}]|\}(?!\})|'(?:[^']|'')*+')*+\}\}"
    parts = re.split(expression, name.strip().casefold())
    if any("${{" in part for part in parts):
        return True  # An unreadable expression cannot clear the name.
    return re.fullmatch(".*".join(map(re.escape, parts)), expected.casefold()) is not None

def lint_result_step_problems(steps, needs: set[str]) -> list[str]:
    """Check the Bash step that turns every needed job's result into the required verdict."""
    missing_step = ["lint-all must have one unconditional Bash step with result bindings and a run block"]
    if isinstance(steps, list) and steps[:2] == REFUSAL_STEPS:
        steps = steps[2:]  # they can only fail the job; gap_draft_pull_requests_run_no_heavy_checks requires them
    if not isinstance(steps, list) or len(steps) != 1 or not isinstance(steps[0], dict):
        return missing_step
    step = steps[0]
    environment, script = step.get("env"), step.get("run")
    if (step.keys() - {"name", "shell", "env", "run"} or step.get("shell") != "bash"
            or not isinstance(environment, dict) or not isinstance(script, str)):
        return missing_step

    bindings = {}
    for variable, binding in environment.items():
        if not isinstance(variable, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
            return ["lint-all step environment has an invalid variable name"]
        source = re.fullmatch(r"\s*\$\{\{\s*needs\.([A-Za-z0-9_-]+)\.result\s*\}\}\s*", binding) if isinstance(binding, str) else None
        if source is None:
            return ["lint-all step environment must bind variables directly to needed job results"]
        bindings[variable] = source[1]
    if set(bindings.values()) != needs or len(bindings) != len(needs):
        return ["lint-all must bind one distinct variable to each needed job's result"]

    if "${{" in script:
        return ["lint-all must put workflow expressions in its result bindings, outside the Bash script"]
    # Bash splits commands at LF, while str.splitlines also splits Unicode separators.
    lines = (line.strip(" \t") for line in script.split("\n"))
    commands = [line for line in lines if line and not line.startswith("#")]
    if commands and re.fullmatch(r'echo "[A-Za-z0-9_$.,: -]*"', commands[0]):
        commands = commands[1:]
    tests = {f'test "${variable}" = success' for variable in bindings}
    if len(commands) != len(tests) or set(commands) != tests:
        return ["lint-all must test each bound result for success with no other commands"]
    return []


def lint_aggregate_problems(jobs: dict[str, dict]) -> list[str]:
    """The ruleset requires `lint`; every lint job must contribute its result."""
    if "lint-all" not in jobs:
        return ["has no job lint-all"]
    aggregate = jobs["lint-all"]
    found = []
    for job_id, job in jobs.items():
        steps = job.get("steps", [])
        if "continue-on-error" in job or (isinstance(steps, list)
                and any(isinstance(step, dict) and "continue-on-error" in step for step in steps)):
            found.append(f"{job_id}: continue-on-error is forbidden on lint jobs and steps")

    listed = aggregate.get("needs", [])
    if isinstance(listed, str):
        listed = [listed]
    if not isinstance(listed, list) or not all(isinstance(job_id, str) for job_id in listed):
        return found + ["lint-all needs must name jobs"]
    needs = set(listed)
    if not needs:
        found.append("lint-all must need at least one lint job")
    if len(needs) != len(listed):
        found.append("lint-all names a needed job more than once")
    others = jobs.keys() - {"lint-all"}
    for job_id in sorted(others - needs):
        found.append(f"lint-all does not need the job {job_id}, so its failure blocks nothing")
    for job_id in sorted(needs - others):
        found.append(f"lint-all needs {job_id}, which is not another job")
    condition = aggregate.get("if")
    if "scope" in jobs and condition != SUMMARY_ROUTE:
        found.append("lint-all must judge failed scope and all non-document runs")
    elif "scope" not in jobs and (not isinstance(condition, str) or not re.fullmatch(r"(\$\{\{\s*always\(\)\s*\}\}|always\(\))", condition.strip())):
        found.append("lint-all must run with if: always() so a failed job cannot skip it")
    strategy = aggregate.get("strategy", {})
    if aggregate.get("name") != "lint" or "uses" in aggregate or not isinstance(strategy, dict) or "matrix" in strategy:
        found.append("lint-all must produce one check named lint")
    found.extend(lint_result_step_problems(aggregate.get("steps"), needs))
    return found


def lint_aggregate_and_name_problems(workflows: dict[str, str]) -> list[str]:
    import check_docs
    try:
        reader = pinned_workflow_reader()
    except (OSError, ValueError, zipfile.BadZipFile, check_docs.CannotRun) as err:
        return [f"workflow YAML reader: {err}"]
    found = []
    if "lint.yml" not in workflows:
        found.append("lint.yml: missing required lint workflow")
    for path, text in sorted(workflows.items()):
        try:
            jobs = workflow_jobs(reader().load(text))
        except Exception as err:  # noqa: BLE001 - any unreadable workflow leaves the required name unjudged
            found.append(f"{path}: cannot read jobs as YAML ({err})")
            continue
        if path == "lint.yml":
            found.extend(f"{path}: {error}" for error in lint_aggregate_problems(jobs))
        for job_id, job in jobs.items():
            name = job.get("name", "").strip() or job_id
            if (path, job_id) != ("lint.yml", "lint-all") and could_claim_check(name, "lint"):
                found.append(f"{path}: job {job_id} ({name!r}) could claim the required lint name")
    return found



def ruff_f401_problem(config: str) -> str | None:
    lint = tomllib.loads(config).get("lint", {})

    def covers_f401(rules):
        return any(rule == "ALL" or "F401".startswith(rule) for rule in rules)

    selected = lint.get("select", ["F"]) + lint.get("extend-select", [])
    ignored = lint.get("ignore", []) + lint.get("extend-ignore", [])
    for setting in ("per-file-ignores", "extend-per-file-ignores"):
        for rules in lint.get(setting, {}).values():
            ignored.extend(rules)
    if not covers_f401(selected) or covers_f401(ignored):
        return "ruff F401 must stay enabled outside a source-line waiver"
    return None


def gap_ruff_f401_stays_enabled() -> None:
    """Keep unused-import coverage after retiring the metrics file waiver."""
    problem = ruff_f401_problem((ROOT / "ruff.toml").read_text(encoding="utf-8"))
    if problem:
        problems.append(problem)
    enabled = '[lint]\nselect = ["F"]\n'
    plants = (
        enabled.replace('"F"', '"E4"'),
        enabled + 'ignore = ["F4"]\n',
        enabled + '[lint.per-file-ignores]\n"tools/metrics.py" = ["F401"]\n',
    )
    if ruff_f401_problem(enabled) or not all(map(ruff_f401_problem, plants)):
        problems.append("the Ruff guard did not distinguish enabled F401 from its planted faults")


def eslint_scope_problem(config: str) -> str | None:
    redeclare = r"""['"]no-redeclare['"]\s*\]?\s*:\s*\[?\s*([^,}\]\r\n]+)"""
    declarations = re.findall(redeclare, config)
    if not declarations or any(value.strip() not in ("'error'", '"error"', "2") for value in declarations):
        return "ESLint no-redeclare must report an error without a file-wide override"
    return None


def gap_eslint_no_redeclare_stays_enabled() -> None:
    """Keep the duplicate declaration rule active after retiring its broad waiver."""
    config = (ROOT / "eslint.config.mjs").read_text(encoding="utf-8")
    problem = eslint_scope_problem(config)
    if problem:
        problems.append(problem)
    enabled = "const rules = {'no-redeclare': 'error'};"
    disabled = enabled + "const waived = {'no-redeclare': 'off'};"
    if eslint_scope_problem(enabled) or not eslint_scope_problem(disabled):
        problems.append("the lint scope check did not distinguish an error from a file-wide waiver")



def gap_eslint_uses_locked_install() -> None:
    """The hosted JavaScript lint must install and use the locked ESLint tree."""
    try:
        reader = pinned_workflow_reader()
        workflow = (ROOT / ".github/workflows/lint.yml").read_text(encoding="utf-8")
        steps = workflow_jobs(reader().load(workflow))["javascript"]["steps"]
        run_steps = [step for step in steps if "run" in step]
    except Exception as err:  # noqa: BLE001 - an unreadable lint job leaves its install unjudged
        problems.append(f"cannot read the JavaScript lint job: {err}")
    else:
        commands = [
            "npm ci --prefix .github/eslint --ignore-scripts --no-audit --no-fund",
            "node .github/eslint/node_modules/eslint/bin/eslint.js kernel2",
        ]
        if [step["run"] for step in run_steps] != commands or any("if" in step for step in run_steps):
            problems.append("JavaScript lint must install and use ESLint from the committed dependency lock")

    tooling = ROOT / ".github/eslint"
    try:
        manifest = json.loads((tooling / "package.json").read_text(encoding="utf-8"))
        lock = json.loads((tooling / "package-lock.json").read_text(encoding="utf-8"))
        version = manifest["devDependencies"]["eslint"]
        packages = lock["packages"]
        locked_version = packages["node_modules/eslint"]["version"]
        locked_dependencies = packages[""]["devDependencies"]
        integrity = all(item.get("integrity") for name, item in packages.items() if name)
    except (OSError, KeyError, AttributeError, TypeError, ValueError) as err:
        problems.append(f"cannot read the ESLint dependency lock: {err}")
        return
    exact = isinstance(version, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
    if not exact or locked_version != version or locked_dependencies != manifest["devDependencies"] or not integrity:
        problems.append("ESLint needs a matching exact version and integrity hashes in its dependency lock")

def clippy_lint_steps_problem(steps) -> str | None:
    run_steps = [step for step in steps if isinstance(step, dict) and isinstance(step.get("run"), str)]
    expected = "Rust lint must install a pinned Clippy and run it with warnings as errors"
    if len(run_steps) != 2 or any("if" in step for step in run_steps):
        return expected
    install, lint = (step["run"] for step in run_steps)
    pin = re.fullmatch(
        r"rustup toolchain install ([0-9]+\.[0-9]+\.[0-9]+) --profile minimal --component clippy --no-self-update",
        install,
    )
    if pin is None:
        return expected
    command = f"cargo +{pin[1]} clippy --locked --all-targets --manifest-path kernel/Cargo.toml -- -D warnings"
    return None if lint == command else expected


def gap_clippy_is_pinned_and_strict() -> None:
    """Rust lint uses the same exact toolchain and fatal warnings on every runner."""
    try:
        reader = pinned_workflow_reader()
        workflow = (ROOT / ".github/workflows/lint.yml").read_text(encoding="utf-8")
        steps = workflow_jobs(reader().load(workflow))["rust"]["steps"]
        problem = clippy_lint_steps_problem(steps)
    except Exception as err:  # noqa: BLE001 - an unreadable lint job leaves its compiler unjudged
        problem = f"cannot read the Rust lint job: {err}"
    if problem:
        problems.append(problem)

    install = "rustup toolchain install 1.2.3 --profile minimal --component clippy --no-self-update"
    lint = "cargo +1.2.3 clippy --locked --all-targets --manifest-path kernel/Cargo.toml -- -D warnings"
    plants = [
        [{"run": install.replace("1.2.3", "stable")}, {"run": lint}],
        [{"run": install}, {"run": lint.replace("+1.2.3", "+1.2.4")}],
        [{"run": install}, {"run": lint.removesuffix(" -- -D warnings")}],
        [{"run": install}, {"run": lint, "if": "false"}],
    ]
    if clippy_lint_steps_problem([{"run": install}, {"run": lint}]) or not all(map(clippy_lint_steps_problem, plants)):
        problems.append("the Clippy guard did not distinguish a pinned strict run from its planted faults")


def gap_lint_aggregate_needs_every_job() -> None:
    """A lint job left out of the needs of `lint`, the one the ruleset requires, could fail and block nothing."""
    workflows = {path.name: path.read_text(encoding="utf-8") for path in repo_files(".github/workflows/*")
                 if path.suffix in (".yml", ".yaml")}
    problems.extend(f".github/workflows/{error}" for error in lint_aggregate_and_name_problems(workflows))
    text = '''jobs:
  python-and-workflows:
    steps:
      - name: An ordinary lint step
        run: echo example
  javascript:
    name: lint (JavaScript)
    steps: [{run: echo example}]
  rust:
    steps: [{run: echo example}]
  lint-all:
    name: lint
    needs: [python-and-workflows, javascript, rust]
    if: ${{ always() }}
    steps:
      - name: Require successful completion of every lint job
        shell: bash
        env:
          PYTHON_AND_WORKFLOWS: ${{ needs.python-and-workflows.result }}
          JAVASCRIPT: ${{ needs.javascript.result }}
          RUST: ${{ needs.rust.result }}
        run: |
          echo "$PYTHON_AND_WORKFLOWS $JAVASCRIPT $RUST"
          test "$PYTHON_AND_WORKFLOWS" = success
          test "$JAVASCRIPT" = success
          test "$RUST" = success
'''
    fixture_problems = lint_aggregate_and_name_problems({"lint.yml": text})
    if fixture_problems:
        problems.append(f".github/workflows: the valid lint control failed: {fixture_problems}")
        return
    extra = "\n  planted:\n    name: lint (planted)\n    runs-on: ubuntu-26.04\n    steps:\n      - run: exit 1\n"
    for what, old, new in (("a job not in its needs", "\n  lint-all:\n", extra + "\n  lint-all:\n"),
                           ("if: always() removed", "    if: ${{ always() }}\n", ""),
                           ("a needed job dropped", "needs: [python-and-workflows, javascript, rust]", "needs: [python-and-workflows, javascript]"),
                           ("an ignored lint job failure", "  javascript:\n",
                            "  javascript:\n    continue-on-error: true\n"),
                           ("an ignored aggregate failure", "  lint-all:\n",
                            "  lint-all:\n    'continue-on-error': true\n"),
                           ("an ignored lint step failure", "      - name: An ordinary lint step\n",
                            '      - name: An ordinary lint step\n        "continue-on-error": true\n'),
                           ("a removed success test", '          test "$RUST" = success\n', ""),
                           ("a softened success test", '          test "$RUST" = success\n',
                            '          test "$RUST" = success || true\n'),
                           ("a test bound to the wrong job", "needs.rust.result", "needs.javascript.result"),
                           ("an aggregate script that disables exit on error", '          test "$PYTHON_AND_WORKFLOWS" = success\n',
                            '          set +e\n          test "$PYTHON_AND_WORKFLOWS" = success\n'),
                           ("a skipped aggregate step", "      - name: Require successful completion of every lint job\n",
                            "      - name: Require successful completion of every lint job\n        if: false\n"),
                           ("a custom aggregate shell", "        shell: bash\n", "        shell: sh {0}\n")):
        if old not in text or not lint_aggregate_and_name_problems({"lint.yml": text.replace(old, new, 1)}):
            problems.append(f".github/workflows/lint.yml: the lint aggregate guard does not notice {what}")


    insertion = "  javascript:\n"
    omitted = (
        "  planted: # still a job\n    runs-on: ubuntu-26.04\n    steps: [{run: exit 1}]\n",
        "  'planted':\n    runs-on: ubuntu-26.04\n    steps: [{run: exit 1}]\n",
        "  planted: &held\n    runs-on: ubuntu-26.04\n    steps: [{run: exit 1}]\n",
        "  planted: {runs-on: ubuntu-26.04, steps: [{run: exit 1}]}\n",
    )
    for form, job in zip(("commented", "quoted", "anchored", "flow"), omitted, strict=True):
        planted = text.replace(insertion, job + insertion, 1)
        if insertion not in text or not any("lint-all does not need the job planted" in error
                for error in lint_aggregate_and_name_problems({"lint.yml": planted})):
            problems.append(f".github/workflows/lint.yml: the lint aggregate guard missed an omitted {form} job")

    name_plants = (
        ("same workflow", {"lint.yml": text.replace("name: lint (JavaScript)", "name: lint", 1)}, "lint.yml"),
        (".yml workflow", {"another.yml": "jobs: {other: {name: lint}}"}, "another.yml"),
        (".yaml workflow", {"another.yaml": 'jobs: {other: {name: "lint"}}'}, "another.yaml"),
        ("fallback job ID", {"another.yaml": "jobs: {lint: {runs-on: ubuntu-26.04}}"}, "another.yaml"),
        ("computed name", {"another.yml": "jobs: {other: {name: '${{ matrix.name }}'}}"}, "another.yml"),
        ("computed name with a quoted brace", {"another.yaml": json.dumps({
            "jobs": {"other": {"name": "li${{ vars.VALUE || '}}' }}nt"}}})}, "another.yaml"),
    )
    for form, extra_workflows, path in name_plants:
        found = lint_aggregate_and_name_problems({"lint.yml": text, **extra_workflows})
        if not any(error.startswith(path + ":") and "could claim the required lint name" in error for error in found):
            problems.append(f".github/workflows: the lint guard missed a duplicate name in the {form}")

    distinct = {"jobs": {"other": {"name": "${{ vars.PREFIX }} build ${{ vars.SUFFIX }}"}}}
    if lint_aggregate_and_name_problems({"lint.yml": text, "another.yml": json.dumps(distinct)}):
        problems.append(".github/workflows: a computed name with distinct literal text was refused")

    only_aggregate = {"jobs": {"lint-all": {
        "name": "lint", "if": "always()", "steps": [{"shell": "bash", "env": {}, "run": 'echo "example"'}],
    }}}
    if not lint_aggregate_and_name_problems({"lint.yml": json.dumps(only_aggregate)}):
        problems.append(".github/workflows: the lint guard accepted an aggregate with no lint jobs")

    for ending in ("javascript: # a comment", "'javascript':", "javascript: &hold"):
        variant = text.replace("javascript:", ending, 1)
        if lint_aggregate_and_name_problems({"lint.yml": variant}):
            problems.append(f".github/workflows: a valid lint job restyled as {ending!r} was refused")

    # JSON flow style gives the same YAML values, including the newlines in the script.
    fixture = pinned_workflow_reader()().load(text)
    if lint_aggregate_and_name_problems({"lint.yml": json.dumps(fixture)}):
        problems.append(".github/workflows: the valid flow-style lint control was refused")
    step = fixture["jobs"]["lint-all"]["steps"][0]
    script = step["run"]
    step["run"] = script.rstrip("\n").replace("\n", "\u2028")
    if not any("test each bound result" in error for error in
               lint_aggregate_and_name_problems({"lint.yml": json.dumps(fixture)})):
        problems.append(".github/workflows: the lint guard accepted separators Bash does not treat as newlines")
    step["run"] = "# ${{ inputs.note }}\n" + script
    if not any("workflow expressions" in error for error in
               lint_aggregate_and_name_problems({"lint.yml": json.dumps(fixture)})):
        problems.append(".github/workflows: the lint guard accepted a workflow expression in a shell comment")


    # A regular ambient package can hide a namespace supplied by a ZIP archive.
    with tempfile.TemporaryDirectory(prefix="dodona-ambient-yaml-") as directory:
        ambient = pathlib.Path(directory) / "ruamel"
        ambient.mkdir()
        (ambient / "__init__.py").touch()
        probe = ("import sys\n"
                 "sys.path[:0] = sys.argv[1:3]\n"
                 "import check_repo\n"
                 "assert check_repo.pinned_workflow_reader()().load('jobs: {}') == {'jobs': {}}\n")
        ran = subprocess.run([sys.executable, "-I", "-c", probe, str(ROOT / "tools"), directory], capture_output=True)
        if ran.returncode:
            problems.append(".github/workflows: the pinned YAML reader did not load with an ambient ruamel package")


RERUN_WORKFLOW = ".github/workflows/rerun-abandoned-jobs.yml"
RERUN_JUDGE = ".github/site/rerun_abandoned.py"
RERUN_GUARD = "github.repository == 'sloik/dodona' && github.ref == 'refs/heads/main'"


def rerun_workflow_problems(text: str) -> list[str]:
    """What the re-run workflow may do (issue #318): start on a schedule or by dispatch, hold actions: write and
    contents: read in its one job and nothing anywhere else, run main's judge, and re-run only the failed jobs of
    the runs the judge listed, each after rechecking that it is still on its first attempt."""
    try:
        data = pinned_workflow_reader()().load(text)
        jobs = workflow_jobs(data)
    except Exception as err:  # noqa: BLE001 - an unreadable workflow cannot pass
        return [f"cannot read Actions YAML ({err})"]
    found = []
    triggers = data.get("on")
    events = {triggers} if isinstance(triggers, str) else set(triggers) if isinstance(triggers, (dict, list)) else set()
    if events != {"schedule", "workflow_dispatch"}:
        found.append(f"must start only on a schedule or by dispatch, not on {sorted(map(str, events))}")
    if data.get("permissions") != {}:
        found.append("the workflow must grant no permission outside its job")
    concurrency = data.get("concurrency")
    if not isinstance(concurrency, dict) or concurrency.get("cancel-in-progress") is not False:
        found.append("a tick must never cancel another in the middle of its re-runs")
    if len(jobs) != 1:
        return found + ["must have exactly one job"]
    (job,) = jobs.values()
    if job.get("permissions") != {"actions": "write", "contents": "read"}:
        found.append("the job's permissions must be exactly actions: write and contents: read")
    if job.get("if") != RERUN_GUARD:
        found.append("the job must run only on this repository's main")
    steps = job.get("steps") if isinstance(job.get("steps"), list) else []
    runs = [step.get("run", "") if isinstance(step, dict) else "" for step in steps]
    for step in steps:
        use = step.get("uses", "") if isinstance(step, dict) else ""
        if isinstance(use, str) and use.startswith("actions/checkout@") and "ref" in (step.get("with") or {}):
            found.append("must check out only the main revision the tick runs on")
    if any(not isinstance(run, str) or "${{" in run for run in runs):
        found.append("workflow expressions must reach a run block through env, not inside it")
    judge = [n for n, run in enumerate(runs) if f"python3 -I {RERUN_JUDGE} sweep" in str(run)]
    rerun = [n for n, run in enumerate(runs) if "gh run rerun" in str(run)]
    if len(judge) != 1:
        found.append(f"must run the judge {RERUN_JUDGE} exactly once")
    if (len(rerun) != 1 or (judge and rerun[0] < judge[0]) or str(runs[rerun[0]]).count("gh run rerun") != 1
            or 'gh run rerun "$run" --failed -R "$GITHUB_REPOSITORY"' not in runs[rerun[0]]
            or '"$RUNNER_TEMP/rerun.txt"' not in runs[rerun[0]] or '!= "completed 1"' not in runs[rerun[0]]
            or "continue" not in runs[rerun[0]]):
        found.append("must re-run, after the judge, only the failed jobs of the runs it listed, each only while "
                     "it is still completed on its first attempt")
    recheck = f'python3 -I {RERUN_JUDGE} recheck --repository "$GITHUB_REPOSITORY" --run-id "$run"'
    if rerun and (recheck not in str(runs[rerun[0]])
                  or str(runs[rerun[0]]).index(recheck) > str(runs[rerun[0]]).index("gh run rerun")):
        found.append("must recheck, just before each re-run, that no newer run replaces it and its pull request is open")
    if any(re.search(r"(?<![\w-])(-X|--method|--field|-f|-F)(?![\w-])|gh (run (cancel|delete)|workflow|pr|issue|release|repo)"
                     r"|/(cancel|rerun|rerun-failed-jobs|dispatches|force-cancel)(?![\w.-])", str(run)) for run in runs):
        found.append("must make no other change through the token")
    return found


def rerun_workflow_texts(folder: pathlib.Path) -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")])}


def rerun_summary_table(workflows: dict[str, str]) -> tuple[set[str], dict[str, dict[str, dict]]]:
    """Read from the workflow files which ones have a macOS job and run on pushes or pull requests, and each job
    that only reports what the jobs it needs did: one with `needs` and `if: always()`, its first step the gate."""
    reader = pinned_workflow_reader()()
    macos, table = set(), {}
    for file, text in sorted(workflows.items()):
        data = reader.load(text)
        jobs = workflow_jobs(data)
        triggers = data.get("on")
        events = {triggers} if isinstance(triggers, str) else set(triggers or ())
        labels = []
        for job in jobs.values():
            labels.append(str(job.get("runs-on", "")))
            matrix = (job.get("strategy") or {}).get("matrix") or {}
            labels.extend(str(item.get("os", "")) for item in matrix.get("include", []) if isinstance(item, dict))
            labels.extend(str(os_name) for os_name in matrix.get("os", []) or [])
        if events & {"push", "pull_request"} and any(label.startswith("macos") for label in labels):
            macos.add(file)
        summaries = {}
        for job_id, job in jobs.items():
            needs = job.get("needs", [])
            needs = [needs] if isinstance(needs, str) else needs
            if not needs or "always()" not in str(job.get("if", "")):
                continue
            steps = [step for step in job.get("steps") or [] if step not in REFUSAL_STEPS] or [{}]
            # A name GitHub completes from the matrix is matched by the text before its first expression.
            summaries[job.get("name", job_id)] = {
                "gate": steps[0].get("name"),
                "needs": sorted(str(jobs.get(need, {}).get("name", need)).split("${{")[0].rstrip() for need in needs),
            }
        table[file] = summaries
    return macos, table


def rerun_judge_problems(judge) -> list[str]:
    """The judge must re-run each recorded shape of an abandoned run and refuse everything else."""
    found = []

    def job(name, conclusion="success", runner="GitHub Actions 1", steps=None, attempt=1, failed_step=None):
        if steps is None:
            steps = [] if not runner else [{"name": "Set up job", "conclusion": "success"},
                                           {"name": failed_step or "Work", "conclusion": "failure" if failed_step else conclusion},
                                           {"name": "Complete job", "conclusion": "success"}]
        return {"name": name, "status": "completed", "conclusion": conclusion, "runner_name": runner,
                "runner_id": 7 if runner else 0, "steps": steps, "run_id": 5, "run_attempt": attempt}

    def run(workflow, event="push", conclusion="failure", attempt=1):
        return {"id": 5, "path": f".github/workflows/{workflow}", "event": event, "status": "completed",
                "conclusion": conclusion, "run_attempt": attempt, "head_branch": "main",
                "pull_requests": [{"number": 1}] if event == "pull_request" else []}

    gone = {"conclusion": "cancelled", "runner": ""}
    lint_gate = "Require successful completion of every lint job"
    lint_jobs = [job("lint (Python and workflows)"), job("lint (JavaScript)"), job("lint (Rust, linux)"),
                 job("lint (Rust, windows)"), job("lint (Rust, macos)", **gone),
                 job("lint", "failure", failed_step=lint_gate)]
    checks_jobs = [job("checks (linux)"), job("checks (macos)", **gone), job("checks (windows)"),
                   job("Windows qualification (kernel) (windows-2025, windows, kernel)"),
                   job("Windows qualification (project) (windows-2025, windows, project)"),
                   job("Count platform vector evidence", "skipped", runner=None)]
    windows_jobs = [job("checks (linux)"), job("checks (macos)"),
                    job("Windows qualification (kernel) (windows-2025, windows, kernel)", **gone),
                    job("Windows qualification (project) (windows-2025, windows, project)"),
                    job("checks (windows)", "failure", failed_step="Require both Windows components to finish successfully")]
    metrics_jobs = [job("self-test (macos-26, python3)", **gone), job("self-test (ubuntu-26.04, python3)")]

    def replaced(jobs, name, **changes):
        return [{**item, **changes} if item["name"] == name else item for item in jobs]

    newest = lambda: 5  # noqa: E731
    platform_jobs = [job("Classify changes (checks)"), job("Platform qualification (linux)"),
                     job("Platform qualification (macos)", **gone),
                     job("checks (linux)", "failure", failed_step="Require complete platform qualification"),
                     job("checks (macos)", "failure", failed_step="Require complete platform qualification")]
    rerun = (("an abandoned platform with both required summaries", run("checks.yml"), platform_jobs, newest),
             ("an abandoned macOS check", run("checks.yml"), checks_jobs, newest),
             ("an abandoned lint leg and the lint summary it failed", run("lint.yml"), lint_jobs, newest),
             ("an abandoned Windows part and its summary", run("checks.yml", "pull_request"), windows_jobs, newest),
             ("an abandoned self-test on the newest pull request run", run("metrics-self-test.yml", "pull_request"),
              metrics_jobs, newest))
    leave = (("a second attempt", run("checks.yml", attempt=2), [{**item, "run_attempt": 2} for item in checks_jobs], newest),
             ("a run cancelled as a whole", run("checks.yml", conclusion="cancelled"), checks_jobs, newest),
             ("a run that did not fail", run("checks.yml", conclusion="success"), checks_jobs, newest),
             ("a run of another workflow", run("models.yml"), checks_jobs, newest),
             ("a job that ran and failed", run("checks.yml"), replaced(checks_jobs, "checks (linux)", conclusion="failure"), newest),
             ("a cancelled job that had a runner", run("checks.yml"),
              replaced(checks_jobs, "checks (macos)", runner_name="GitHub Actions 9", runner_id=9), newest),
             ("a cancelled job with a runner id", run("checks.yml"), replaced(checks_jobs, "checks (macos)", runner_id=9), newest),
             ("a cancelled job with steps", run("checks.yml"),
              replaced(checks_jobs, "checks (macos)", steps=[{"name": "Set up job", "conclusion": "cancelled"}]), newest),
             ("a job with no step list", run("checks.yml"), replaced(checks_jobs, "checks (macos)", steps=None), newest),
             ("a job of another attempt", run("checks.yml"), replaced(checks_jobs, "checks (macos)", run_attempt=2), newest),
             ("a job of another run", run("checks.yml"), replaced(checks_jobs, "checks (macos)", run_id=6), newest),
             ("no job that did not succeed", run("checks.yml"), replaced(checks_jobs, "checks (macos)", **{
                 "conclusion": "success", "runner_name": "GitHub Actions 2", "runner_id": 2}), newest),
             ("a summary whose needed jobs all passed", run("lint.yml"),
              replaced(lint_jobs, "lint (Rust, macos)", conclusion="success", runner_name="GitHub Actions 3", runner_id=3,
                       steps=[{"name": "Set up job", "conclusion": "success"}]), newest),
             ("a summary that failed after its gate", run("lint.yml"),
              replaced(lint_jobs, "lint", steps=[{"name": lint_gate, "conclusion": "success"},
                                                 {"name": "Something else", "conclusion": "failure"}]), newest),
             ("a summary beside a needed job that ran and failed", run("lint.yml"),
              replaced(lint_jobs, "lint (JavaScript)", conclusion="failure"), newest),
             ("a summary beside a needed job that was skipped", run("lint.yml"),
              replaced(lint_jobs, "lint (JavaScript)", conclusion="skipped", runner_name=None, runner_id=None, steps=[]), newest),
             ("a summary named in another workflow", run("checks.yml"),
              checks_jobs + [job("lint", "failure", failed_step=lint_gate)], newest),
             ("a draft pull request, whose summaries refuse it", run("checks.yml", "pull_request"),
              [job("Classify changes (checks)"), job("Platform qualification (${{ matrix.system }})", "skipped", runner=None),
               job("checks (macos)", **gone), job("checks (linux)", "failure", failed_step=DRAFT_STEP["name"])], newest),
             ("a run of a closed or forked pull request", {**run("metrics-self-test.yml", "pull_request"), "pull_requests": []},
              metrics_jobs, newest),
             ("a pull request run superseded by a newer run", run("metrics-self-test.yml", "pull_request"), metrics_jobs, lambda: 6))
    for what, record, jobs, latest in rerun:
        try:
            decision, reasons = judge.judge(record, jobs, latest)
        except Exception as err:  # noqa: BLE001 - a judge that breaks decides nothing
            decision, reasons = None, [repr(err)]
        if decision is not True:
            found.append(f"{RERUN_JUDGE}: {what} was not re-run ({reasons})")
    for what, record, jobs, latest in leave:
        try:
            decision, reasons = judge.judge(record, jobs, latest)
        except Exception as err:  # noqa: BLE001
            decision, reasons = None, [repr(err)]
        if decision is not False or not reasons:
            found.append(f"{RERUN_JUDGE}: {what} was not refused with a reason")
        if what == "a second attempt" and not any("person" in reason for reason in reasons):
            found.append(f"{RERUN_JUDGE}: a second abandonment does not say it is left for a person")
        if what == "a run cancelled as a whole" and not any("as a whole" in reason for reason in reasons):
            found.append(f"{RERUN_JUDGE}: a run cancelled as a whole is not refused for that reason")
    return found


def rerun_sweep_problems(judge) -> list[str]:
    """One run the API cannot list must not stop the sweep: the others are judged and listed, the failure is named,
    and the sweep reports failure at the end."""
    lost = {"name": "checks (macos)", "status": "completed", "conclusion": "cancelled", "runner_name": "",
            "runner_id": 0, "steps": [], "run_id": 11, "run_attempt": 1}

    def record(number):
        return {"id": number, "name": "Repository checks", "path": ".github/workflows/checks.yml", "event": "push",
                "status": "completed", "conclusion": "failure", "run_attempt": 1, "head_branch": "main",
                "workflow_id": 3, "html_url": f"https://example.invalid/{number}", "pull_requests": []}

    def api(path):
        if "/workflows/checks.yml/runs?" in path:
            return {"workflow_runs": [record(11), record(12)]}
        if "/workflows/" in path:
            return {"workflow_runs": []}
        if "/runs/11/attempts/1/jobs" in path:
            return {"total_count": 1, "jobs": [lost]}
        if "/runs/12/attempts/1/jobs" in path:
            raise subprocess.CalledProcessError(1, ["gh", "api", path], stderr="HTTP 404: Not Found")
        raise AssertionError(f"unexpected API path {path}")

    found = []
    with tempfile.TemporaryDirectory(prefix="dodona-rerun-sweep-") as directory:
        out = pathlib.Path(directory) / "rerun.txt"
        printed = io.StringIO()
        with mock.patch.object(judge, "api", api), contextlib.redirect_stdout(printed):
            try:
                result = judge.sweep("owner/name", "", 12, str(out))
            except BaseException as err:  # noqa: BLE001 - a sweep that stops judges nothing
                result = f"stopped with {err!r}"
        chosen = out.read_text(encoding="utf-8").split() if out.is_file() else None
    if chosen != ["11"]:
        found.append(f"{RERUN_JUDGE}: a run whose jobs could not be listed stopped the others ({result}; chose {chosen})")
    if result != 1:
        found.append(f"{RERUN_JUDGE}: a sweep with a run it could not judge did not report failure ({result})")
    if not re.search(r"run 12\b.*\n(.*\n)*?.*(could not|HTTP 404)", printed.getvalue()):
        found.append(f"{RERUN_JUDGE}: the run whose jobs could not be listed is not named in the summary")
    return found


def gap_abandoned_runs_are_rerun_once() -> None:
    """GitHub's hosted macOS runners often never start a queued job, and GitHub cancels it after twenty minutes
    or more, failing the run until a person re-runs it (issue #318). The workflow that re-runs such a run holds a
    write token: it must re-run only a run whose every unsuccessful job no runner ever started, or is a summary that
    failed only for one, only on the first attempt, and must do nothing else with the token."""
    path, judge_path = ROOT / RERUN_WORKFLOW, ROOT / RERUN_JUDGE
    if not path.is_file() or not judge_path.is_file():
        problems.append(f"{RERUN_WORKFLOW}: the workflow that re-runs jobs no runner started, or its judge, is missing")
        return
    text = path.read_text(encoding="utf-8")
    problems.extend(f"{RERUN_WORKFLOW}: {error}" for error in rerun_workflow_problems(text))
    planted = (
        ("a workflow_run trigger", "  workflow_dispatch:\n", "  workflow_run:\n    workflows: [Repository checks]\n"
                                                             "    types: [completed]\n  workflow_dispatch:\n"),
        ("a pull_request trigger", "  workflow_dispatch:\n", "  pull_request:\n  workflow_dispatch:\n"),
        ("a workflow-wide permission", "permissions: {}\n", "permissions: {contents: read}\n"),
        ("write access to the contents", "      contents: read\n", "      contents: write\n"),
        ("write access to pull requests", "      contents: read\n", "      contents: read\n      pull-requests: write\n"),
        ("no repository and main guard", f"    if: {RERUN_GUARD}\n", ""),
        ("a cancelling concurrency group", "  cancel-in-progress: false\n", "  cancel-in-progress: true\n"),
        ("a checkout of another revision", "          persist-credentials: false\n",
         "          persist-credentials: false\n          ref: ${{ inputs.run-id }}\n"),
        ("an expression inside a run block", 'gh run rerun "$run" --failed', 'gh run rerun "${{ inputs.run-id }}" --failed'),
        ("a re-run of the whole run", 'gh run rerun "$run" --failed', 'gh run rerun "$run"'),
        ("a re-run without the first-attempt recheck", '!= "completed 1"', '= "never"'),
        ("a second re-run", '          done < "$RUNNER_TEMP/rerun.txt"\n',
         '          done < "$RUNNER_TEMP/rerun.txt"\n          gh run rerun "$RUN_ID" --failed\n'),
        ("a cancellation through the token", '          done < "$RUNNER_TEMP/rerun.txt"\n',
         '          done < "$RUNNER_TEMP/rerun.txt"\n          gh run cancel "$RUN_ID"\n'),
        ("a write through the API", '          done < "$RUNNER_TEMP/rerun.txt"\n',
         '          done < "$RUNNER_TEMP/rerun.txt"\n          gh api -X POST "repos/$GITHUB_REPOSITORY/dispatches"\n'),
        ("no judge", f"python3 -I {RERUN_JUDGE} sweep", f"python3 -I {RERUN_JUDGE} list"),
        ("a re-run without the newest-run recheck",
         f'python3 -I {RERUN_JUDGE} recheck --repository "$GITHUB_REPOSITORY" --run-id "$run"', "true"),
    )
    for what, old, new in planted:
        if old not in text or not rerun_workflow_problems(text.replace(old, new, 1)):
            problems.append(f"{RERUN_WORKFLOW}: the re-run guard does not notice {what}")

    import importlib.util
    spec = importlib.util.spec_from_file_location("dodona_rerun_abandoned", judge_path)
    judge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(judge)
    problems.extend(rerun_judge_problems(judge))
    problems.extend(rerun_sweep_problems(judge))
    # The judge must fail its own fixtures when its rules are taken away one at a time.
    for what, name, broken in (
            ("abandonment without the empty runner", "abandoned",
             lambda job: job.get("status") == "completed" and job.get("conclusion") == "cancelled"),
            ("a summary without its gate step", "summary_failed_only_at_gate", lambda job, gate: job.get("conclusion") == "failure"),
            ("no first-attempt rule", "first_attempt", lambda run: True)):
        original = getattr(judge, name)
        setattr(judge, name, broken)
        try:
            if not rerun_judge_problems(judge):
                problems.append(f"{RERUN_JUDGE}: its controls do not notice {what}")
        finally:
            setattr(judge, name, original)

    workflows = rerun_workflow_texts(ROOT / ".github" / "workflows")

    def table_problems(texts, swept, summaries) -> list[str]:
        macos, table = rerun_summary_table(texts)
        found = [f"{name} has a macOS job but is not swept" for name in sorted(macos - set(swept))]
        for name in swept:
            if name not in texts:
                found.append(f"swept workflow {name} does not exist")
            elif table.get(name, {}) != summaries.get(name, {}):
                found.append(f"the summary jobs of {name} are {table.get(name, {})}, the judge lists {summaries.get(name, {})}")
        found.extend(f"the judge lists summaries for {name}, which is not swept" for name in sorted(set(summaries) - set(swept)))
        return found

    problems.extend(f"{RERUN_JUDGE}: {error}" for error in table_problems(workflows, judge.WORKFLOWS, judge.SUMMARIES))
    lint = workflows.get("lint.yml", "")
    for what, texts in (
            ("an unlisted summary job", {**workflows, "lint.yml": lint.replace(
                "  lint-all:\n", "  extra:\n    needs: [rust]\n    if: ${{ always() }}\n    runs-on: ubuntu-26.04\n"
                "    steps: [{name: Gate, run: exit 1}]\n\n  lint-all:\n", 1)}),
            ("a changed gate step", {**workflows, "lint.yml": lint.replace(
                "- name: Require successful completion of every lint job", "- name: Require every lint job", 1)}),
            ("a summary that needs one job fewer", {**workflows, "lint.yml": lint.replace(
                "needs: [scope, python-and-workflows, javascript, rust]", "needs: [scope, python-and-workflows, rust]", 1)}),
            ("an unswept macOS workflow", {**workflows, "extra.yml": "on: pull_request\npermissions: {}\njobs:\n"
                                           "  a: {runs-on: macos-26, steps: [{run: echo}]}\n"})):
        if not table_problems(texts, judge.WORKFLOWS, judge.SUMMARIES):
            problems.append(f"{RERUN_JUDGE}: the summary table guard does not notice {what}")
    # The files are found as they are read for the repository, so a workflow with the other extension is seen too.
    with tempfile.TemporaryDirectory(prefix="dodona-rerun-workflows-") as directory:
        folder = pathlib.Path(directory)
        for name, body in workflows.items():
            (folder / name).write_text(body, encoding="utf-8")
        (folder / "extra.yaml").write_text("on: pull_request\npermissions: {}\njobs:\n"
                                           "  a: {runs-on: macos-26, steps: [{run: echo}]}\n", encoding="utf-8")
        if not any("extra.yaml" in error for error in
                   table_problems(rerun_workflow_texts(folder), judge.WORKFLOWS, judge.SUMMARIES)):
            problems.append(f"{RERUN_JUDGE}: the summary table guard does not notice an unswept macOS workflow ending .yaml")


def pull_request_target_problems(text: str, enabled: bool = False) -> list[str]:
    """pull_request_target runs with the base's workflow and a token; it is safe only while nothing
    from the pull request is checked out or run, and the token can do no more than read."""
    if not enabled and "pull_request_target" not in text:
        return []
    found = []
    if re.search(r"ref:\s*\$\{\{[^}]*(pull_request\.head|head_ref)", text):
        found.append("checks out the pull request's head under pull_request_target")
    if re.search(r"^\s+\w[\w-]*:\s*write\b", text, flags=re.M) or "secrets." in text:
        found.append("gives the token write access, or uses a secret, under pull_request_target")
    if any(re.search(r"\bpython3?(?! -I)\s", line) for line in text.split("\n") if not line.lstrip().startswith("#")):
        found.append("runs Python without -I under pull_request_target, so a file in the working directory could be imported")
    if re.search(r"refs/pull/[^\s'\"]*/merge|merge_commit_sha", text):
        found.append("uses the pull request's merge commit under pull_request_target, which holds its code")
    runs = run_blocks(text)
    for cmd in re.findall(r"\bgit\s+(?:checkout|switch|worktree\s+add)\b[^\n;&|]*", runs):
        if cmd.split()[-1] != '"$BASE"':
            found.append(f"checks out something other than the base under pull_request_target: {cmd.strip()!r}")
    if re.search(r"github\.event\.pull_request\.(title|body|head\.ref|head\.label)|github\.head_ref", runs):
        found.append("puts text the pull request's author chose into a run: block under pull_request_target; pass it through env:")
    return found


def run_blocks(text: str) -> str:
    """The text of every run: block of a workflow, comments left out."""
    out, indent = [], None
    for line in text.split("\n"):
        stripped = line.lstrip()
        here = len(line) - len(stripped)
        if indent is not None and stripped and here <= indent:
            indent = None
        m = re.match(r"(-\s+)?run:\s*(.*)$", stripped)
        if m:
            indent = here
            out.append(m.group(2))
        elif indent is not None and not stripped.startswith("#"):
            out.append(stripped)
    return "\n".join(out)


def gap_run_refuses_ambiguous_write_paths() -> None:
    """The run refuses names that can alias another file on a system that drops a trailing dot or space."""
    import project_run
    control = {"ledger": "l/run.ledger", "ledgers": ["l/run.ledger"], "owner_ledger": "l/owner.ledger",
               "project": "project.json", "executor": ["fixture"], "transcript": "trace.json"}
    variants = ({"ledger": "l/owner.ledger.", "ledgers": ["l/owner.ledger."]},
                {"ledger": "l /run.ledger", "ledgers": ["l /run.ledger"]},
                {"owner_ledger": "l/run.ledger."}, {"transcript": "l/run.ledger "},
                {"ledgers": ["l/run.ledger", "trace.json."]}, {"project": "trace.json "})
    project_run.check_run_input(control)
    for changed in variants:
        try:
            project_run.check_run_input(control | changed)
        except project_run.Stop as err:
            if err.reason == "bad-input":
                continue
        problems.append(f"tools/project_run.py: must refuse ambiguous write paths in {changed}")


def gap_status_keeps_literal_obligation_names() -> None:
    """A name that is special to a language still needs a passing case in the project status kit."""
    path = ROOT / "conformance" / "project" / "cases.json"
    spec = json.loads(path.read_text(encoding="utf-8"))
    if not any(case.get("expect", {}).get("status", {}).get("obligations", {}).get("__proto__") == "passed"
               for case in spec["cases"]):
        problems.append("conformance/project/cases.json: no status case for a passed obligation named __proto__")


def gap_batch_wait_respects_site_and_run_limits() -> None:
    """A batch may need a longer wait without changing a run's description."""
    import project_run
    tree = mock.Mock()
    tree.proc.returncode = 0
    # The executor is read through the host's capped exchange (issue 211), which is given the wait.
    exchange = mock.Mock(return_value=b'{"ended":true,"reports":[]}\n')
    for limits, floor, wanted in (({"wall_ms": 1_800_000}, 3_660_000, 3660),
                                  ({"wall_ms": 1_800_000}, 1, 1860),
                                  ({}, 3_660_000, 86_400)):
        run = {"limits": limits}
        batch = [{"number": 1, "run_key": "one", "run": run}]
        with mock.patch.object(project_run.host.Session, "_start", return_value=tree), \
                mock.patch.object(project_run.host, "exchange_capped", exchange):
            try:
                project_run.run_batch(ROOT, ["executor"], batch, floor_ms=floor)
            except TypeError as err:
                problems.append(f"project run cannot take a site batch wait floor: {err}")
                return
        (proc, sent, timeout), _ = exchange.call_args
        if proc is not tree.proc or timeout != wanted or json.loads(sent)["runs"][0]["run"] != run:
            problems.append("a batch wait floor changed a run or failed to preserve the required wait")


def check_planted_defect_anchors(directory: str) -> None:
    kernel = ROOT / directory
    defects = json.loads((kernel / "defects.json").read_text(encoding="utf-8"))["defects"]
    sources: dict[str, str | None] = {}
    for defect in defects:
        file = defect["file"]
        if file not in sources:
            try:
                sources[file] = (kernel / file).read_bytes().decode("utf-8")
            except (OSError, UnicodeError):
                sources[file] = None
        source = sources[file]
        if source is None or defect["find"] not in source:
            problems.append(f"{directory}/defects.json: {defect['name']!r}: anchor absent from {directory}/{file}")
        if source is not None and directory == "kernel" and file == "src/project_status.rs":
            snapshot = defect["replace"].partition("Ok(Intents {")[2].partition("}")[0]
            if snapshot:
                declaration = source.partition("struct Intents {")[2].partition("\n}")[0]
                fields = set(re.findall(r"(?m)^    (\w+):", declaration))
                included = set(re.findall(r"\b(\w+)\s*(?=[:,]|$)", snapshot.strip()))
                missing = sorted(fields - included)
                if missing:
                    problems.append(f"{directory}/defects.json: {defect['name']!r}: planted Intents result misses {', '.join(missing)}")



def gap_js_plant_cli_uses_supervisor() -> None:
    """The normal CLI needs the supervisor exercised by the crash controls."""
    plant = (ROOT / "kernel2/plant.js").read_text(encoding="utf-8")
    entry = plant.partition("if (require.main === module)")[2]
    checks = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    if "supervise().then(" not in entry or "node --test kernel2/test-plant.js" not in checks:
        problems.append("the JavaScript planted-defect CLI must use its tested crash supervisor")



def gap_rust_plant_cli_uses_supervisor() -> None:
    """The Rust mutation CLI needs the supervisor exercised by its crash controls."""
    plant = (ROOT / "tools/kit_adequacy.py").read_text(encoding="utf-8")
    entry = plant.partition('if __name__ == "__main__":')[2]
    if "sys.exit(supervise(sys.argv[1:]))" not in entry:
        problems.append("the Rust planted-defect CLI must use its tested crash supervisor")


def gap_js_planted_defect_anchors_exist() -> None:
    """Every listed JavaScript defect needs source text its runner can replace."""
    check_planted_defect_anchors("kernel2")
    tests = (ROOT / "kernel2/test-plant.js").read_text(encoding="utf-8")
    if "test('each planted JavaScript defect parses before running the kit'" not in tests:
        problems.append("the hosted JavaScript runner suite must parse each planted copy before qualification")


def gap_js_provider_cleanup_plant_targets_shutdown() -> None:
    """The provider cleanup mutation must leave a provider child, not change reader cleanup."""
    kernel = ROOT / "kernel2"
    defects = json.loads((kernel / "defects.json").read_text(encoding="utf-8"))["defects"]
    name = "check: a provider process is left running"
    plants = [defect for defect in defects if defect["name"] == name and defect["file"] == "check.js"]
    source = (kernel / "check.js").read_text(encoding="utf-8")
    provider = source.partition("\nasync function runCheck(")[2]
    if len(plants) != 1 or source.count(plants[0]["find"]) != 1 or plants[0]["find"] not in provider:
        problems.append("the JavaScript provider cleanup mutation must target the provider shutdown")



def gap_rust_planted_defect_anchors_exist() -> None:
    """Every listed Rust defect needs source text its runner can replace."""
    check_planted_defect_anchors("kernel")


def unit_plant_problems(where: str, listed, kit_names, read_source, witness_exists) -> list[str]:
    """What is wrong with one kernel's unit-witnessed planted defects (issue 253): a second
    list beside the kit's, each entry one text replacement whose named unit test, and no kit
    judge, is its witness, counted separately so that C20 keeps its meaning."""
    if not isinstance(listed, list) or not listed:
        return [f"{where} must hold a non-empty list `unit_defects`"]
    found = []
    seen = set(kit_names)
    for entry in listed:
        if not isinstance(entry, dict):
            found.append(f"{where}: {entry!r} is not an object")
            continue
        name = entry.get("name")
        label = f"{where}: {name!r}"
        fields = ("name", "file", "find", "replace", "unit_witness")
        if any(not isinstance(entry.get(field), str) for field in fields) \
                or not str(name).strip() or not entry.get("find") or not str(entry.get("unit_witness", "")).strip():
            found.append(f"{label}: name, file, find, replace and unit_witness must be text, "
                         "and name, find and unit_witness non-empty")
            continue
        if name in seen:
            found.append(f"{label}: listed twice, or already a kit defect of that name")
        seen.add(name)
        file = entry["file"]
        if pathlib.PurePosixPath(file).is_absolute() or ".." in pathlib.PurePosixPath(file).parts:
            found.append(f"{label}: {file!r} is not a relative path inside the kernel")
            continue
        source = read_source(file)
        count = 0 if source is None else source.count(entry["find"])
        if count != 1:
            found.append(f"{label}: its text to replace is in {file} {count} times, not once")
        if entry["find"] == entry["replace"]:
            found.append(f"{label}: its replacement is its own text, so nothing is planted")
        if not witness_exists(entry["unit_witness"]):
            found.append(f"{label}: no unit test named {entry['unit_witness']!r}")
    return found


def gap_unit_planted_defects_are_counted() -> None:
    """Issue 253: a planted defect only a unit test can witness lived in its own uncounted
    list in the kernel's tests (TEARDOWN_DEFECTS, then RUN_TEARDOWN_DEFECTS), and the first
    kernel's teardown mappings were checked by hand in a copy. Each kernel's manifest now
    lists them as `unit_defects`, its planter plants each and requires the named unit test
    to reject it, and the counts are reported beside, never inside, the kit catches."""
    for directory in ("kernel", "kernel2"):
        manifest = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))
        listed = manifest.get("unit_defects") if isinstance(manifest, dict) else None

        def read_source(file, directory=directory):
            try:
                return (ROOT / directory / file).read_bytes().decode("utf-8")
            except (OSError, UnicodeError):
                return None

        if directory == "kernel":
            rust = "\n".join(path.read_text(encoding="utf-8")
                             for path in sorted((ROOT / "kernel" / "src").rglob("*.rs")))

            def witness_exists(witness, rust=rust):
                return f"fn {witness.rpartition('::')[2]}(" in rust
        else:
            def witness_exists(witness):
                file, _, name = witness.partition(": ")
                text = read_source(file)
                return bool(name) and text is not None and f"test('{name}'" in text.replace("\\'", "'")
        kit_names = [defect["name"] for defect in manifest.get("defects", [])] \
            if isinstance(manifest, dict) else []
        problems.extend(unit_plant_problems(f"{directory}/defects.json", listed, kit_names,
                                            read_source, witness_exists))
        if isinstance(listed, list) and listed:
            readme = (ROOT / directory / "README.md").read_text(encoding="utf-8")
            if f"{len(listed)} unit-witnessed planted defects" not in readme:
                problems.append(f"{directory}/README.md: must say {len(listed)} unit-witnessed "
                                "planted defects, as its manifest lists")
    for name in ("test.js", "test-run.js"):
        text = (ROOT / "kernel2" / name).read_text(encoding="utf-8")
        for uncounted in ("TEARDOWN_DEFECTS", "RUN_TEARDOWN_DEFECTS"):
            if uncounted in text:
                problems.append(f"kernel2/{name}: {uncounted} is an uncounted list again; "
                                "its defects belong in kernel2/defects.json `unit_defects` (issue 253)")
    for planter in ("kernel2/plant.js", "tools/kit_adequacy.py"):
        text = (ROOT / planter).read_text(encoding="utf-8")
        if "unit_defects" not in text or "unit_caught" not in text:
            problems.append(f"{planter}: must plant `unit_defects` and count them as `unit_caught`, "
                            "separately from the kit catches (issue 253)")
    # The controls: each planted entry must be refused, and a sound one accepted.
    sources = {"a": "once", "b": "x x"}
    good = {"name": "real", "file": "a", "find": "once", "replace": "gone", "unit_witness": "w"}

    def judged(*entries):
        return unit_plant_problems("control", list(entries), ["kit one"], sources.get,
                                   lambda witness: witness == "w")

    controls = {"no list": None, "an empty list": [], "a kit defect's name": dict(good, name="kit one"),
                "listed twice": None, "text found twice": dict(good, file="b", find="x"),
                "text not found": dict(good, find="absent"), "nothing planted": dict(good, replace="once"),
                "no such witness": dict(good, unit_witness="missing"),
                "outside the kernel": dict(good, file="../a"), "no witness named": dict(good, unit_witness=" ")}
    if judged(good):
        problems.append("unit-witnessed defects: the check refused a well-formed entry")
    for label, bad in controls.items():
        entries = [good, good] if label == "listed twice" else [bad] if isinstance(bad, dict) else bad
        if not unit_plant_problems("control", entries, ["kit one"], sources.get,
                                   lambda witness: witness == "w"):
            problems.append(f"unit-witnessed defects: the check accepted {label}")


def state_dump_defect_problems(where: str, listed, read_defects, read_source) -> list[str]:
    """What is wrong with a dump model's list of defects the every-state comparison must reject."""
    found: list[str] = []
    if not isinstance(listed, dict) or not isinstance(listed.get("defects"), list) or not listed["defects"]:
        return [f"{where} must hold a non-empty list `defects`"]
    seen = set()
    for entry in listed["defects"]:
        if not isinstance(entry, dict):
            found.append(f"{where}: {entry!r} is not an object")
            continue
        kernel, name = entry.get("kernel"), entry.get("name")
        label = f"{where}: {kernel}: {name!r}"
        if kernel not in ("kernel", "kernel2") or not isinstance(name, str) or not isinstance(entry.get("why"), str) \
                or not entry["why"].strip():
            found.append(f"{label}: kernel must be kernel or kernel2, and name and a non-empty why strings")
            continue
        if (kernel, name) in seen:
            found.append(f"{label}: listed twice")
        seen.add((kernel, name))
        named = [defect for defect in read_defects(kernel) if defect.get("name") == name]
        if len(named) != 1:
            found.append(f"{label}: {kernel}/defects.json has {len(named)} defects of that name, not one")
            continue
        source = read_source(kernel, named[0]["file"])
        count = 0 if source is None else source.count(named[0]["find"])
        if count != 1:
            found.append(f"{label}: its text to replace is in {kernel}/{named[0]['file']} {count} times, not once")
    return found


def gap_state_dump_defects_are_plantable() -> None:
    """C37 lost its support because the defects it was shown to reject were never recorded (issue 235). Each dump
    model's list of defects the every-state comparison must reject has to name defects tools/check_states.py can plant."""
    def read_defects(kernel):
        return json.loads((ROOT / kernel / "defects.json").read_text(encoding="utf-8"))["defects"]

    def read_source(kernel, file):
        try:
            return (ROOT / kernel / file).read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            return None

    for model in ("kernel", "intent"):
        where = f"spec/{model}/dump-defects.json"
        listed = json.loads((ROOT / where).read_text(encoding="utf-8"))
        problems.extend(state_dump_defect_problems(where, listed, read_defects, read_source))
    # The controls: each planted entry must be refused.
    fake = {"kernel": [{"name": "real", "file": "a", "find": "once"}, {"name": "twice", "file": "a", "find": "x"},
                       {"name": "gone", "file": "a", "find": "absent"}],
            "kernel2": [{"name": "real", "file": "b", "find": "once"}]}
    sources = {("kernel", "a"): "once x x", ("kernel2", "b"): "once"}

    def judged(*entries):
        return state_dump_defect_problems("control", {"defects": list(entries)}, fake.get, lambda k, f: sources.get((k, f)))

    good = {"kernel": "kernel", "name": "real", "why": "a state shows it"}
    controls = {"no such defect": dict(good, name="not there"), "an unknown kernel": dict(good, kernel="kernel3"),
                "an entry without a reason": {"kernel": "kernel2", "name": "real"},
                "an entry with an empty reason": dict(good, kernel="kernel2", why="  "), "text found twice": dict(good, name="twice"),
                "text not found": dict(good, name="gone"), "an entry listed twice": good}
    if judged(good):
        problems.append("state-dump defects: the check refused a well-formed entry")
    for label, bad in controls.items():
        if not judged(good, bad):
            problems.append(f"state-dump defects: the check accepted {label}")


def gap_js_status_exercises_retained_ledger_work() -> None:
    """Keep the status work test in the unit suite used by every platform job."""
    tests = (ROOT / "kernel2" / "test.js").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
    if "test('status validates each ledger record once per report'" not in tests or \
            "node --test kernel2/test.js" not in run_blocks(workflow).splitlines():
        problems.append("keep the JavaScript status ledger work test in the platform unit suite")


def gap_js_project_status_renders_only_final_report() -> None:
    """Keep the final-report work and project-status routing controls in CI."""
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    commands = run_blocks(workflow).splitlines()
    controls = {
        "kernel2/test.js": "status final-only mode validates retained evidence only once",
        "kernel2/test-run.js": "project status requests only the final report for a retained ledger",
    }
    for path, name in controls.items():
        tests = (ROOT / path).read_text(encoding="utf-8")
        if f"test('{name}'" not in tests or f"node --test {path}" not in commands:
            problems.append(f"keep the JavaScript final status control in the platform suite: {name}")

    defects = json.loads((ROOT / "kernel2/defects.json").read_text(encoding="utf-8"))["defects"]
    name = "status step 10: the report is the first result, not the last"
    plants = [defect for defect in defects if defect["name"] == name and defect["file"] == "project-status.js"]
    if len(plants) != 1 or "steps.slice(0, 1)" not in plants[0]["replace"] or \
            not plants[0].get("witness", "").startswith("run_status_cases: "):
        problems.append("keep the first-report defect on the first scenario step with a native status witness")


def gap_site_executor_reports_measured_tool_keys() -> None:
    """Exercise tool reports with the site's fake queue."""
    tests = ROOT / ".github" / "site" / "test_kernel_executor.py"
    result = subprocess.run([sys.executable, str(tests), "KernelExecutor"], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append("site executor conformance failed: " + result.stderr.strip())


def gap_site_driver_applies_case_timeouts() -> None:
    """An individual case's limit is independent of the queue batch's limit."""
    tests = ROOT / ".github" / "site" / "test_kernel_executor.py"
    result = subprocess.run([sys.executable, str(tests), "BatchDriver"], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append("site driver conformance failed: " + result.stderr.strip())


def split_problems(runs: list[str], estimates: dict[str, float], jobs: list[list[str]], target: float) -> list[str]:
    """What is wrong with the jobs a batch of runs went out as: a job of several runs estimated above the target, or
    jobs that do not partition the runs, losing one or sending one twice."""
    found = []
    sent = [name for job in jobs for name in job]
    lost = sorted(set(runs) - set(sent))
    twice = sorted({name for name in sent if sent.count(name) > 1})
    if lost:
        found.append(f"runs sent in no job: {lost}")
    if twice:
        found.append(f"runs sent more than once: {twice}")
    if set(sent) - set(runs):
        found.append(f"jobs hold runs the batch did not have: {sorted(set(sent) - set(runs))}")
    for job in jobs:
        total = sum(estimates.get(name, 0) for name in job)
        if len(job) > 1 and total > target:
            found.append(f"a job of {len(job)} runs estimated at {total:g} s, above the target of {target:g} s")
    return found


SPLIT_FAKE_QUEUE = (
    "import json, pathlib, sys\n"
    "src, dest, log = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])\n"
    "names = [c['name'] for c in json.loads((src / 'manifest.json').read_text(encoding='utf-8'))['cases']]\n"
    "with log.open('a', encoding='utf-8') as kept:\n"
    "    kept.write(json.dumps(names) + '\\n')\n"
    "out = dest / 'out'\n"
    "for name in names:\n"
    "    (out / name).parent.mkdir(parents=True, exist_ok=True)\n"
    "    (out / (name + '.txt')).write_text('ran\\n', encoding='utf-8')\n"
    "    (out / (name + '.exit')).write_text('0', encoding='ascii')\n"
    "    (out / (name + '.seconds')).write_text('1.5', encoding='ascii')\n"
    "(out / 'complete.json').write_text(json.dumps({'cases': names}), encoding='utf-8')\n")


def gap_site_executor_splits_long_batches() -> None:
    """The site sent the whole model batch to the queue as one job, and the queue stops any job at an hour: once the
    batch needed about that long, every case of it ended in error (issue 327). A batch whose estimate is above the
    site's target must go out as several jobs, none of several runs estimated above the target, which together hold
    every run exactly once. The real executor is driven against a stand-in queue that logs each job it is sent."""
    import host
    runs, estimates, target = ["a", "b", "c"], {"a": 40, "b": 40, "c": 40}, 100
    for planted, why in (([["a", "b", "c"]], "single job above the target"), ([["a", "b"]], "lost run"),
                         ([["a", "b"], ["b", "c"]], "run sent twice"), ([["a"], ["b"], ["c"], ["d"]], "run not in the batch")):
        if not split_problems(runs, estimates, planted, target):
            problems.append(f"site batch split check: a planted {why} was not refused")
    seconds = {0: 250, 1: 40, 2: 40, 3: 40, 4: 70}  # 440 s against a target of 100 s
    with tempfile.TemporaryDirectory(prefix="dodona-split-") as scratch:
        where = pathlib.Path(scratch)
        project, log = where / "project", where / "jobs.log"
        project.mkdir()
        (where / "queue.py").write_text(SPLIT_FAKE_QUEUE, encoding="utf-8")
        described, table = {}, {}
        for number, took in seconds.items():
            args = ["-cp", "${tool:tla2tools}/tla2tools.jar", "tlc2.TLC", "-config", f"c{number}.cfg", "a.tla"]
            run = {"program": {"tool": "java", "path": "bin/java"}, "args": args, "inputs": [], "outputs": [],
                   "limits": {"wall_ms": 1_800_000}, "platform": host.PLATFORM, "cwd": "spec/m", "tools": []}
            described["sha256:" + f"{number + 1}" * 64] = (run, took)
            table[json.dumps(["java/bin/java", "spec/m", *args])] = took
        (where / "seconds.json").write_text(json.dumps({"seconds": table}), encoding="utf-8")
        site = {"batch_command": [sys.executable, str(where / "queue.py"), "{source}", "{dest}", str(log)],
                "executor_name": "test", "batch_timeout_seconds": 1, "native_batch_wait_floor_ms": 3_600_000,
                "batch_target_seconds": target, "case_seconds": "seconds.json",
                "tool_files": {"java/bin/java": "/site/java", "tla2tools/tla2tools.jar": "/site/tla2tools.jar"}}
        (where / "site.json").write_text(json.dumps(site), encoding="utf-8")
        batch = {"runs": [{"number": 1, "run_key": key, "run": run} for key, (run, _) in described.items()]}
        done = subprocess.run([sys.executable, str(ROOT / ".github" / "site" / "kernel_executor.py"), str(where / "site.json")],
                              cwd=project, input=json.dumps(batch).encode("utf-8"), capture_output=True)
        if done.returncode != 0:
            problems.append("site batch split check: the executor did not answer: " + done.stderr.decode("utf-8", "replace")[-300:])
            return
        reports = {item["run_key"]: item["report"] for item in json.loads(done.stdout)["reports"]}
        if sorted(reports) != sorted(described) or {r["end"] for r in reports.values()} != {"exited"}:
            problems.append("site batch split check: not every run came back exited, once, from its own job")
            return
        names = {reports[key]["handle"]: took for key, (_, took) in described.items()}
        jobs = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        problems.extend(f"site batch split: {found}" for found in split_problems(sorted(names), names, jobs, target))
        measured = project / "out" / "kernel-runs" / "case-seconds.json"
        if not measured.is_file() or json.loads(measured.read_text(encoding="utf-8")).get("complete") is not True:
            problems.append("site batch split check: an all-exited batch with every run's seconds recorded "
                            "did not write case-seconds.json with complete true")
    # Each job's own end marker, measured tools and reach decide only its own runs' reports.
    tests = ROOT / ".github" / "site" / "test_kernel_executor.py"
    result = subprocess.run([sys.executable, str(tests), "SplitBatch", "SplitPacking"], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append("site batch split conformance failed: " + result.stderr.strip())


def gap_site_start_observation_counts_attempts() -> None:
    """A later failed start attempt must not disappear from the site observation."""
    tests = ROOT / ".github" / "site" / "test_queue_observation.py"
    result = subprocess.run([sys.executable, str(tests)], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append("site start observation controls failed: " + result.stderr.strip())


def gap_site_model_requests_use_protected_policy() -> None:
    """A native request must use the validated policy from its protected checkout."""
    tests = ROOT / ".github" / "site" / "test_model_request.py"
    result = subprocess.run([sys.executable, str(tests)], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append("site model request conformance failed: " + result.stderr.strip())


def gap_site_reference_policy_is_read_from_the_reference_line() -> None:
    """The site's status request gave `canonical.identity(policy["policy"])`, the identity of the very policy it hands
    over, as `reference_policy_identity`, so the kernel's comparison read `same` by construction (issue 251). The
    reference identity must come from the policy on the reference line, read separately, or be null."""
    site = str(ROOT / ".github" / "site")
    sys.path.insert(0, site)
    try:
        import model_request
    finally:
        sys.path.remove(site)
    tests = (ROOT / ".github" / "site" / "test_model_request.py").read_text(encoding="utf-8")
    for name in ("test_reference_identity_is_the_judged_one_when_the_reference_line_has_the_same_policy",
                 "test_reference_identity_differs_when_the_reference_line_has_another_policy",
                 "test_reference_identity_is_null_when_the_reference_line_cannot_be_read"):
        if f"def {name}(" not in tests:
            problems.append(f".github/site/test_model_request.py: no test {name}")
    with tempfile.TemporaryDirectory(prefix="dodona-reference-policy-") as scratch:
        root = pathlib.Path(scratch)

        def git(*args: str) -> str:
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgSign=false",
                                   "-c", "core.autocrlf=false", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
        git("init", "--quiet")
        # Bytes, and no line-ending conversion: the file on disk and the one git stores are the same everywhere.
        (root / "policy.toml").write_bytes(b'policy = "0.2"\n[required]\nintents = ["0001"]\n')
        git("add", "policy.toml")
        git("commit", "--quiet", "-m", "reference")
        git("update-ref", "refs/remotes/origin/main", git("rev-parse", "HEAD"))
        reference = model_request.policy_input.from_bytes((root / "policy.toml").read_bytes(), check_schema=False)
        (root / "policy.toml").write_bytes(b'policy = "0.2"\n[required]\nintents = []\n')
        git("commit", "--quiet", "-am", "judged")
        named = getattr(model_request, "REFERENCE_COMMIT", "DODONA_REFERENCE_COMMIT")
        with mock.patch.object(model_request, "ROOT", root), mock.patch.dict(os.environ), \
                mock.patch.object(model_request, "runner_identity", return_value="sha256:" + "1" * 64):
            os.environ.pop(named, None)
            judged = model_request.policy_at(git("rev-parse", "HEAD"))
            asked = [model_request.request(judged, run=False)]
            reference_commit = git("rev-parse", "refs/remotes/origin/main")
            git("update-ref", "-d", "refs/remotes/origin/main")
            unread = model_request.request(judged, run=False)
            os.environ[named] = reference_commit  # the reference commit named by the workflow instead
            asked.append(model_request.request(judged, run=False))
    for way, request in zip(("origin/main", "the named reference commit"), asked, strict=True):
        if request["reference_policy_identity"] == model_request.canonical.identity(request["policy"]):
            problems.append(f".github/site/model_request.py: with {way}, the reference policy identity is the judged policy's own")
        elif request["reference_policy_identity"] != model_request.canonical.identity(reference):
            problems.append(f".github/site/model_request.py: with {way}, the reference policy identity is not the reference commit's")
    if unread["reference_policy_identity"] is not None:
        problems.append(".github/site/model_request.py: a reference line that cannot be read does not give a null identity")


def status_request_builders(source: str, label: str) -> dict[str, bool]:
    """Each function of `source` that builds a native status or run request (a dict literal holding both
    `policy_source` and `owner_ledger`), as `label:function`, and whether it names `reference_line`."""
    found = {}
    for function in ast.walk(ast.parse(source)):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        builds = any(isinstance(node, ast.Dict)
                     and {"policy_source", "owner_ledger"} <= {key.value for key in node.keys
                                                               if isinstance(key, ast.Constant) and isinstance(key.value, str)}
                     for node in ast.walk(function))
        names = any(isinstance(node, ast.Constant) and node.value == "reference_line" for node in ast.walk(function))
        if builds:
            found[f"{label}:{function.name}"] = names
    return found


def gap_every_status_request_names_its_reference_line() -> None:
    """Decision 0055 rule 1 doubts a native status whose request names no `reference_line`, and nothing on a pull
    request shows it: the site's own status runs only on protected `main` (the combined trace) or reads obligation
    and intent statuses, never the project's doubts. So a request builder that forgets the line passes every check
    while each status it asks for carries the doubt. Every function in the site and the tools that builds a native
    status or run request must name `reference_line`; tests and this file's own fixtures are not builders."""
    control = ('def build(root, source, policy):\n'
               '    return {"root": root, "project": "dodona.toml", "policy_source": source, "owner_ledger": "o",\n'
               '            "policy": policy, "ledgers": []}\n')
    if status_request_builders(control, "control") != {"control:build": False}:
        problems.append("reference line guard: a planted builder with no reference_line is not refused")
    fixed = control.replace('"ledgers": []}', '"ledgers": [], "reference_line": "main"}')
    if status_request_builders(fixed, "control") != {"control:build": True}:
        problems.append("reference line guard: a builder that names reference_line is refused")
    sources = sorted([*(ROOT / ".github" / "site").glob("*.py"), *(ROOT / "tools").glob("*.py")])
    seen = 0
    for path in sources:
        if path.name.startswith("test_") or path.name == "check_repo.py":
            continue
        text = path.read_text(encoding="utf-8")
        if '"owner_ledger"' not in text:
            continue
        label = path.relative_to(ROOT).as_posix()
        for builder, names in status_request_builders(text, label).items():
            seen += 1
            if not names:
                problems.append(f"{builder}: builds a native status request with no reference_line (decision 0055 rule 1)")
    if seen < 3:
        problems.append("reference line guard: fewer than the three known request builders were found to judge")


def gap_native_model_results_need_raw_evidence() -> None:
    """A native result is accepted only with the exact case inventory and judged outputs."""
    tests = ROOT / ".github" / "site" / "test_model_results.py"
    result = subprocess.run([sys.executable, str(tests)], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append("site model result conformance failed: " + result.stderr.strip())


def gap_rust_defect_shards_cover_the_inventory() -> None:
    """Splitting the Rust job must still judge every listed defect exactly once."""
    import kit_adequacy
    select = getattr(kit_adequacy, "select_shard", None)
    if select is None:
        problems.append("kit_adequacy.py: the serial Rust defect inventory cannot be split across jobs")
        return
    inventory = list(range(19))
    try:
        selected = [select(inventory, index, 8) for index in range(8)]
        if selected != [inventory[index::8] for index in range(8)]:
            problems.append("kit_adequacy.py: the eight Rust shards must cover each defect once in manifest order")
        for index, count in [(-1, 8), (8, 8), (0, 0), (0, len(inventory) + 1)]:
            try:
                select(inventory, index, count)
            except ValueError:
                continue
            problems.append(f"kit_adequacy.py: accepted an invalid Rust shard {index} of {count}")
    except (TypeError, ValueError, IndexError) as err:
        problems.append(f"kit_adequacy.py: could not partition the Rust defects: {err}")


def gap_defect_shard_receipts_name_each_witness() -> None:
    """The aggregate must reject a duplicate, absent, or wrong witness even when every footer claims a pass."""
    from kit_adequacy import reconcile_shards

    with tempfile.TemporaryDirectory() as temporary:
        root = pathlib.Path(temporary)
        manifest = root / "defects.json"
        for kernel in ("rust", "javascript"):
            witness = "evidence/witness, with a comma"
            declared = witness if kernel == "rust" else "run_kit: " + witness
            extra = "evidence/secondary"
            extra_declared = extra if kernel == "rust" else "run_kit: " + extra
            unit_witness = "tests::the_named_witness" if kernel == "rust" else "test.js: the named witness"
            manifest.write_text(json.dumps({"defects": [
                {"name": "first", "witness": declared, "model_witnesses": {"model/mutant_secondary": extra_declared}},
                {"name": "second"},
            ], "unit_defects": [{"name": "unit one", "unit_witness": unit_witness}]}),
                                encoding="utf-8")
            downloads = root / kernel
            for index in range(2):
                (downloads / f"plant-{kernel}-{index}").mkdir(parents=True)
            first = downloads / f"plant-{kernel}-0/shard-0.log"
            second = downloads / f"plant-{kernel}-1/shard-1.log"
            caught = json.dumps({"defect": "first", "witnesses": [declared, extra_declared]})
            other = json.dumps({"defect": "second", "witnesses": ["other"]})
            unit_caught = json.dumps({"defect": "unit one", "witnesses": ["unit: " + unit_witness]})
            footer = {"defects": 1, "caught": 1, "unfinished": 0, "all_caught": False, "shard_count": 2,
                      "inventory_count": 2, "unit_inventory_count": 1, "unit_unfinished": 0,
                      "shard_caught": True}
            if kernel == "javascript":
                footer.update(finished=True, cleaned_up=True, missed=0, stale=0, broken=0,
                              caught_provisionally=0, caught_without_mismatch=0,
                              unit_missed=0, unit_stale=0, unit_broken=0)
            footers = [{**footer, "shard_index": 0, "unit_defects": 1, "unit_caught": 1},
                       {**footer, "shard_index": 1, "unit_defects": 0, "unit_caught": 0}]
            for index, (path, row) in enumerate(((first, caught + "\n" + unit_caught), (second, other))):
                path.write_text(row + "\n" + json.dumps(footers[index]) + "\n", encoding="utf-8")
            if reconcile_shards(manifest, downloads, kernel, 2) != {"defects": 2, "caught": 2,
                                                                     "unit_defects": 1, "unit_caught": 1,
                                                                     "all_caught": True}:
                problems.append(f"mutation receipts: {kernel} did not count both named results")
            commit = "1" * 40
            ran = "sha256:" + "3" * 64
            source = f"source {commit}\ninputs {ran}\n".encode()
            logs = (first, second)
            original_logs = tuple(log.read_bytes() for log in logs)
            for log, raw in zip(logs, original_logs, strict=True):
                log.write_bytes(source + raw)
            bound = reconcile_shards(manifest, downloads, kernel, 2, commit=commit)
            expected = {
                "commit": commit, "kernel": kernel, "inputs": ran, "defects": 2, "caught": 2,
                "unit_defects": 1, "unit_caught": 1, "all_caught": True,
                "manifest": "sha256:" + hashlib.sha256(manifest.read_bytes()).hexdigest(),
                "shards": {log.name: "sha256:" + hashlib.sha256(log.read_bytes()).hexdigest() for log in logs},
                "witnesses": {"first": sorted((declared, extra_declared)), "second": ["other"]},
                "unit_witnesses": {"unit one": ["unit: " + unit_witness]},
            }
            if bound != expected:
                problems.append(f"mutation receipts: {kernel} did not bind the exact revision and named catches")
            # Shards that did not all run the same files on the same machine are counted, and give no digest to cite (0067).
            second.write_bytes(source.replace(b"3" * 64, b"4" * 64) + original_logs[1])
            if reconcile_shards(manifest, downloads, kernel, 2, commit=commit)["inputs"] is not None:
                problems.append(f"mutation receipts: {kernel} gave one digest for shards that ran different inputs")
            second.write_bytes(source + original_logs[1])
            named = f"source {commit}\n".encode()
            for bad_source in (b"", source.replace(b"1" * 40, b"2" * 40), source + source, named, named + b"inputs sha256:3\n",
                               source.split(b"\n")[1] + b"\n" + named):
                first.write_bytes(bad_source + original_logs[0])
                try:
                    reconcile_shards(manifest, downloads, kernel, 2, commit=commit)
                except ValueError:
                    continue
                problems.append(f"mutation receipts: {kernel} accepted a missing, foreign, or duplicate source or digest: {bad_source[:60]!r}")
            for log, raw in zip(logs, original_logs, strict=True):
                log.write_bytes(raw)
            original = original_logs[0]
            missing_secondary = json.dumps({"defect": "first", "witnesses": [declared]})
            for bad in (other + "\n" + unit_caught, "", missing_secondary + "\n" + unit_caught,
                        caught.replace(witness, "unrelated") + "\n" + unit_caught,
                        caught + "\n" + caught + "\n" + unit_caught,
                        caught.replace(witness, witness + ", not the declared case") + "\n" + unit_caught,
                        caught + "\n" + unit_caught + "\nMISSED   first",
                        caught, caught + "\n" + unit_caught.replace(unit_witness, "unrelated"),
                        caught + "\n" + unit_caught + "\n" + unit_caught):
                first.write_text(bad + "\n" + json.dumps(footers[0]) + "\n", encoding="utf-8")
                try:
                    reconcile_shards(manifest, downloads, kernel, 2)
                except ValueError:
                    continue
                problems.append(f"mutation receipts: {kernel} accepted a missing, foreign, or duplicate witness")
            first.write_bytes(original)
            for witnesses in (["   "], ["other", "other"]):
                record = json.dumps({"defect": "second", "witnesses": witnesses})
                second.write_text(record + "\n" + json.dumps(footers[1]) + "\n", encoding="utf-8")
                try:
                    reconcile_shards(manifest, downloads, kernel, 2)
                except ValueError:
                    continue
                problems.append(f"mutation receipts: {kernel} accepted invalid witness names {witnesses!r}")
            second.write_text(other + "\n" + json.dumps({**footer, "shard_index": 1}) + "\n", encoding="utf-8")
            first.unlink()
            (downloads / first.name).write_bytes(original)
            try:
                reconcile_shards(manifest, downloads, kernel, 2)
            except ValueError:
                continue
            problems.append(f"mutation receipts: {kernel} credited a log outside its artifact")


SHARD_JOBS = {"planted-defects-rust-shards": ("planted-defects-rust", "rust"), "planted-defects-js-shards": ("planted-defects-js", "javascript")}
SHARD_TREE = "${{ runner.temp }}/tree"
SHARD_TREE_STEP = """mkdir "$RUNNER_TEMP/outcome"
python3 .github/site/shard_tree.py build "$RUNNER_TEMP/tree" --record "$RUNNER_TEMP/outcome/inputs.json"
find "$GITHUB_WORKSPACE" -mindepth 1 -delete
"""
LOOKUP_RUN = """python3 .github/site/shard_tree.py build "$RUNNER_TEMP/tree" --record "$RUNNER_TEMP/inputs.json"
python3 .github/site/cite_run.py find "$RUNNER_TEMP/inputs.json" "$RUNNER_TEMP/cited" | tee -a "$GITHUB_STEP_SUMMARY"
if [ -d "$RUNNER_TEMP/cited" ]; then echo "cited=true" >> "$GITHUB_OUTPUT"; fi
"""
CITED = "${{ needs.cite.result == 'success' && needs.cite.outputs.cited == 'true' }}"
CITED_GATE = """if [ "$CITED" = true ]; then ran=skipped; else ran=success; fi
test "$SHARDS_RESULT" = "$ran"
test "$UNCHANGED_RESULT" = "$ran"
"""
CITED_CHECK = 'python3 .github/site/cite_run.py check "$RUNNER_TEMP/cited" | tee -a "$GITHUB_STEP_SUMMARY"'
INSTALLERS = re.compile(r"\b(?:pip3?|npm|npx|cargo\s+install|gem|brew|apt|apt-get)\b")


def shard_input_problems(workflow: dict, listed: dict, exists=lambda path: (ROOT / path).exists(), site: dict[str, str] | None = None) -> list[str]:
    """What would let a file that a planted-defect shard reads change without anyone noticing (decision 0067). `site` holds
    the site's own programs by path."""
    found = []
    folders, files = listed.get("directories", []), listed.get("files", [])
    found += [f"shard-inputs.json lists {path}, which does not exist" for path in (*folders, *files) if not exists(path)]

    def declared(path: str) -> bool:
        return path in files or any(path == folder or path.startswith(folder + "/") for folder in folders)
    if site is None:
        site = {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in (ROOT / ".github/site").glob("*.py")}
    needed = {".github/workflows/checks.yml", ".github/site/shard-inputs.json", ".github/site/shard_tree.py", "tools/kit_adequacy.py", "kernel2/plant.js"}
    needed |= {path for path, text in site.items() if "import shard_tree" in text and not path.rsplit("/", 1)[1].startswith("test_")}
    while more := {path for path in site for user in needed & site.keys()
                   if re.search(rf"^(?:from|import) {re.escape(path.rsplit('/', 1)[1].removesuffix('.py'))}\b", site[user], re.M)} - needed:
        needed |= more
    found += [f"shard-inputs.json does not list {path}, which builds the tree, computes its digest, judges its result or verifies a citation" for path in sorted(needed) if not declared(path)]
    jobs = workflow_jobs(workflow)
    for name, (summary, kernel) in SHARD_JOBS.items():
        steps = jobs.get(name, {}).get("steps") or [{}]
        if not str(steps[0].get("uses", "")).startswith("actions/checkout@") or len(steps) < 2 or steps[1].get("run") != SHARD_TREE_STEP:
            found.append(f"{name} must check out, then copy the declared inputs and remove the checkout with its .git, before anything else")
        for step in steps[2:]:
            run, what = step.get("run"), step.get("name") or step.get("uses")
            if run is None:
                if not str(step.get("uses", "")).startswith("actions/upload-artifact@"):
                    found.append(f"{name}: {what} is not a step the shard's tree covers")
                continue
            if step.get("working-directory") != SHARD_TREE:
                found.append(f"{name}: {what} must run in the declared tree")
            if "|" in run and step.get("shell") != "bash":
                found.append(f"{name}: {what} pipes its output and needs `shell: bash`, or a runner that fails would pass")
            named = re.findall(r"(?<![\w$\"/{}.-])[\w.-]+(?:/[\w.-]+)+", run)
            found += [f"{name}: {what} uses {path}, which shard-inputs.json does not list" for path in named if not declared(path)]
            if INSTALLERS.search(run) and not named:
                found.append(f"{name}: {what} installs something without naming a listed file that pins it")
        last = steps[-1]
        if last.get("if") != "${{ always() }}" or (last.get("with") or {}).get("name") != f"shard-outcome-{kernel}-${{{{ strategy.job-index }}}}-${{{{ github.run_attempt }}}}":
            found.append(f"{name} must keep its outcome for each attempt, whether it passed or not")
        job = jobs.get(summary, {})
        runs = [str(step.get("run", "")) for step in job.get("steps") or []]
        compared = [i for i, run in enumerate(runs) if run == f'python3 .github/site/shard_tree.py compare "$RUNNER_TEMP/unchanged/{kernel}.json" "$RUNNER_TEMP/outcomes" {kernel} 8']
        reconciled = [i for i, run in enumerate(runs) if "kit_adequacy.py --reconcile" in run]
        if "unchanged-kernels" not in (job.get("needs") or []) or CITED_GATE not in runs \
                or not compared or not reconciled or compared[0] > reconciled[0]:
            found.append(f"{summary} must compare the judges' reports with those of the full checkout before it counts anything")
        if not {"scope", "cite"} <= set(jobs.get(name, {}).get("needs") or []) or "cite" not in (job.get("needs") or []) \
                or (job.get("env") or {}).get("CITED") != CITED or any("continue-on-error" in step for step in job.get("steps") or []):
            found.append(f"{summary} may pass over skipped shards only when the lookup succeeded in this run and made a citation")
        checks = [step for step in job.get("steps") or [] if step.get("run") == CITED_CHECK]
        if len(checks) != 1 or checks[0].get("if") != "${{ env.CITED == 'true' }}" or checks[0].get("shell") != "bash":
            found.append(f"{summary} must verify the citation again before it passes over skipped shards")
    lookup = jobs.get("cite", {})
    steps = lookup.get("steps") or [{}]
    looks = next((step for step in steps if step.get("id") == "find"), {})
    if looks.get("run") != LOOKUP_RUN or looks.get("shell") != "bash" or lookup.get("outputs") != {"cited": "${{ steps.find.outputs.cited }}"} \
            or (steps[0].get("with") or {}).get("fetch-depth") != 0 or steps[-1].get("if") != "${{ steps.find.outputs.cited == 'true' }}" \
            or (steps[-1].get("with") or {}).get("name") != "cited-planted-defects" or lookup.get("runs-on") != jobs.get("planted-defects-rust-shards", {}).get("runs-on"):
        found.append("cite must measure a machine like the shards', look with cite_run.py over the whole history, and keep what it cites")
    readers = [name for name, job in jobs.items() if "actions" in (job.get("permissions") or {})]
    if workflow.get("permissions") != {"contents": "read"} or readers != ["cite"] or lookup["permissions"] != {"contents": "read", "actions": "read"}:
        found.append("only cite may read other runs, and it may do nothing else")
    unchanged = "\n".join(str(step.get("run", "")) for step in jobs.get("unchanged-kernels", {}).get("steps") or [])
    for kernel, runner in (("rust", "python3 -u tools/kit_adequacy.py"), ("javascript", "node kernel2/plant.js")):
        kept = f'"$RUNNER_TEMP/unchanged/{kernel}.json"'
        if f"{runner} --unchanged-only --judged {kept}" not in unchanged:
            found.append(f"unchanged-kernels must judge the unchanged {kernel} kernel in the full checkout")
        if f"withhold_inputs.py {kernel} {kept}" not in unchanged:
            found.append(f"unchanged-kernels must see that a missing input does not pass for the {kernel} kernel")
    return found


def shard_digest_problems(source: str, *tests: str) -> list[str]:
    """The tests of shard_tree.py, run on `source` in a folder of its own, or only those named: those that ended badly."""
    site = ROOT / ".github/site"
    with tempfile.TemporaryDirectory() as temporary:
        root = pathlib.Path(temporary)
        for name, text in ((".github/site/shard_tree.py", source), (".github/site/test_shard_tree.py", (site / "test_shard_tree.py").read_text(encoding="utf-8")),
                           ("tools/canonical.py", (ROOT / "tools/canonical.py").read_text(encoding="utf-8"))):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        done = subprocess.run([sys.executable, str(root / ".github/site/test_shard_tree.py"), *(f"ShardTreeTests.{name}" for name in tests)], capture_output=True, text=True, check=False)
    return [] if done.returncode == 0 else re.findall(r"^(?:FAIL|ERROR): (\w+)", done.stderr, re.M) or [done.stderr[-300:]]


def cited_trace_problems(workflow: dict) -> list[str]:
    """What would let the trace count cited shards without asking for the cited run, and for a miss, again (decision 0067)."""
    steps = workflow["jobs"]["reconcile-trace"]["steps"]
    kept = [i for i, step in enumerate(steps) if (step.get("with") or {}).get("pattern") == "cited-planted-defects"
            and step["with"].get("run-id") == "${{ steps.discover.outputs.repository-run-id }}"]
    bound = [i for i, step in enumerate(steps) if "reconcile_trace.py bind" in str(step.get("run", ""))]
    if len(kept) != 1 or len(bound) != 1 or kept[0] > bound[0]:
        return ["the trace must fetch what its Repository run cites before it binds the producers"]
    asked = re.search(r"if \[ -e \S+/cited/citation\.json\" \]; then\n(.*?)\nfi\n(.*)", steps[bound[0]]["run"], re.S)
    if asked is None or not all(word in asked[1] for word in ("git fetch --quiet --unshallow origin main", 'cite_run.py recheck "$RUNNER_TEMP/trace-inputs/cited" "$REPOSITORY_RUN"',
                                                              "--citation ", "--cited-run ")) \
            or "set -euo pipefail" not in steps[bound[0]]["run"] or '"${cited[@]}"' not in asked[2]:
        return ["the trace must ask again for the run its Repository run cites, and bind what it found"]
    return []


def gap_shards_run_on_their_declared_inputs() -> None:
    """A shard ran in the whole checkout, so nobody could say which files its result rests on, and a list of them could leave
    one out unnoticed (decision 0067). Now a file nobody listed is not there. A judge that skips a case because a file is
    absent still passes, so its report is compared with the full checkout's."""
    text = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    workflow = pinned_workflow_reader()().load(text)
    listed = json.loads((ROOT / ".github/site/shard-inputs.json").read_text(encoding="utf-8"))
    problems.extend(f"declared inputs: {found}" for found in shard_input_problems(workflow, listed))

    def step(jobs, job, word):
        return next(step for step in jobs[job]["steps"] if word in str(step.get("run", "")))
    plants = {}
    for name, (summary, kernel) in SHARD_JOBS.items():
        plants |= {
            f"{name} running in the checkout": lambda jobs, listed, name=name: step(jobs, name, "--shard").pop("working-directory"),
            f"{name} never copying its inputs": lambda jobs, listed, name=name: jobs[name]["steps"].pop(1),
            f"{name} keeping .git": lambda jobs, listed, name=name: jobs[name]["steps"][1].update(
                run=SHARD_TREE_STEP.replace("-mindepth 1 -delete", "-mindepth 1 -not -path '*/.git*' -delete")),
            f"{name} installing from a file that is not listed": lambda jobs, listed, name=name: jobs[name]["steps"].insert(
                2, {"name": "Install", "working-directory": SHARD_TREE, "run": "python3 -m pip install --require-hashes -r .github/site/requirements.txt"}),
            f"{name} installing what no file pins": lambda jobs, listed, name=name: jobs[name]["steps"].insert(
                2, {"name": "Install", "working-directory": SHARD_TREE, "run": "python3 -m pip install something"}),
            f"{name} passing whatever its runner says": lambda jobs, listed, name=name: step(jobs, name, "--shard").pop("shell"),
            f"{name} losing the outcome of a failure": lambda jobs, listed, name=name: jobs[name]["steps"][-1].pop("if"),
            f"{summary} comparing nothing": lambda jobs, listed, summary=summary: jobs[summary]["steps"].remove(step(jobs, summary, "shard_tree.py compare")),
            f"{summary} not waiting for the full checkout": lambda jobs, listed, summary=summary: jobs[summary]["needs"].remove("unchanged-kernels"),
            f"the unchanged {kernel} kernel not judged in the full checkout": lambda jobs, listed, kernel=kernel: step(jobs, "unchanged-kernels", "--unchanged-only").update(
                run="\n".join(line for line in step(jobs, "unchanged-kernels", "--unchanged-only")["run"].split("\n") if kernel not in line)),
            f"no input withheld from the {kernel} kernel": lambda jobs, listed, kernel=kernel: step(jobs, "unchanged-kernels", "withhold_inputs").update(
                run="\n".join(line for line in step(jobs, "unchanged-kernels", "withhold_inputs")["run"].split("\n") if kernel not in line)),
        }
        plants |= {
            f"{summary} passing over skipped shards with no citation": lambda jobs, listed, summary=summary: next(
                step for step in jobs[summary]["steps"] if step.get("run") == CITED_GATE).update(run='test "$SHARDS_RESULT" != failure\n'),
            f"{summary} believing a lookup that failed": lambda jobs, listed, summary=summary: jobs[summary]["env"].update(
                CITED="${{ needs.cite.outputs.cited == 'true' }}"),
            f"{summary} not verifying the citation": lambda jobs, listed, summary=summary: jobs[summary]["steps"].pop(),
            f"{summary} ignoring a refused citation": lambda jobs, listed, summary=summary: jobs[summary]["steps"][-1].update({"continue-on-error": True}),
            f"{name} not waiting for the lookup": lambda jobs, listed, name=name: jobs[name]["needs"].remove("cite"),
        }
    plants["a lookup that sees only the last commit"] = lambda jobs, listed: jobs["cite"]["steps"][0]["with"].pop("fetch-depth")
    plants["a lookup that says it cites whatever it found"] = lambda jobs, listed: step(jobs, "cite", "cite_run.py").update(
        run=LOOKUP_RUN.replace('if [ -d "$RUNNER_TEMP/cited" ]; then echo "cited=true" >> "$GITHUB_OUTPUT"; fi', 'echo "cited=true" >> "$GITHUB_OUTPUT"'))
    plants["a lookup on another kind of machine"] = lambda jobs, listed: jobs["cite"].update({"runs-on": "ubuntu-26.04-arm"})
    plants["a second job that reads other runs"] = lambda jobs, listed: jobs["planted-defects-rust"].update(permissions={"actions": "read"})
    plants["a lookup that may write"] = lambda jobs, listed: jobs["cite"]["permissions"].update(actions="write")
    plants["a listed path that no longer exists"] = lambda jobs, listed: listed["files"].append("tools/gone.py")
    for script in (".github/site/shard_tree.py", ".github/site/withhold_inputs.py", ".github/site/cite_run.py", ".github/site/reconcile_trace.py", ".github/workflows/checks.yml", ".github/site/shard-inputs.json", "tools/kit_adequacy.py"):
        plants[f"{script} left out of the list"] = lambda jobs, listed, script=script: listed["files"].remove(script)
    for what, change in plants.items():
        jobs, names = copy.deepcopy(workflow), copy.deepcopy(listed)
        change(jobs["jobs"], names)
        if not shard_input_problems(jobs, names):
            problems.append(f"declared inputs check: {what} was not noticed")

    trace = pinned_workflow_reader()().load((ROOT / ".github/workflows/trace-reconciliation.yml").read_text(encoding="utf-8"))
    problems.extend(f"trace-reconciliation.yml: {found}" for found in cited_trace_problems(trace))
    for what, before, after in (("a cited run nobody asked for again", "cite_run.py recheck", "cite_run.py check"), ("a citation left out of the binding", '"${cited[@]}"', ""),
                                ("a lookup without the history", "git fetch --quiet --unshallow origin main", "true")):
        jobs = copy.deepcopy(trace)
        bind = next(step for step in jobs["jobs"]["reconcile-trace"]["steps"] if "reconcile_trace.py bind" in str(step.get("run", "")))
        bind["run"] = bind["run"].replace(before, after)
        if not cited_trace_problems(jobs):
            problems.append(f"declared inputs check: {what} was not noticed in the trace")

    source = (ROOT / ".github/site/shard_tree.py").read_text(encoding="utf-8")
    problems.extend(f"declared inputs: the test {name} of shard_tree.py failed" for name in shard_digest_problems(source))
    for what, before, after, test in (("a digest of files other than those copied", "files = of_tree(to)", "files = of_commit(root)", "test_a_tree_that_is_not_the_commits_is_refused"),
                                ("a digest that leaves out the toolchain", '{"files": files, "toolchain": machine}', '{"files": files}',
                                 "test_the_digest_follows_every_listed_file_and_the_machine_and_nothing_else"),
                                ("a digest that leaves out the mode", '"100755" if path.stat().st_mode & 0o100 else "100644"', '"100644"',
                                 "test_the_digest_follows_the_mode")):
        if source.count(before) != 1:
            problems.append(f"declared inputs check: {what} cannot be planted, because shard_tree.py has changed")
        elif sys.platform != "win32" and not shard_digest_problems(source.replace(before, after), test):
            problems.append(f"declared inputs check: {what} was not noticed")
    for what, file in (("the check that withholds an input", "test_withhold_inputs.py"), ("the lookup of a run to cite", "test_cite_run.py")):
        tests = subprocess.run([sys.executable, str(ROOT / ".github/site" / file)], cwd=ROOT, capture_output=True, text=True, check=False)
        if tests.returncode:
            problems.append(f"{what} failed its tests: " + tests.stderr.strip()[-300:])


def gap_mutation_receipt_evidence_is_current() -> None:
    """The site must refuse a receipt for different source or raw shards."""
    tests = ROOT / ".github/site/test_mutation_status.py"
    if not tests.is_file():
        problems.append("the mutation evidence consumer has no current-source controls")
        return
    result = subprocess.run([sys.executable, str(tests)], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append("mutation evidence staging conformance failed: " + result.stderr.strip())


def check_case_witness_problems(defects: list, cases: list) -> list[str]:
    """Each second-kernel witness on the check-host judge, as the judge prints the case it names."""
    import run_check_cases
    labels = {f"{case['mode']} ({case['run']}) [{run_check_cases.case_id(case)}]" for case in cases}
    prefix = "run_check_cases: "
    out = []
    for defect in defects:
        named = [defect.get("witness")] + list((defect.get("model_witnesses") or {}).values())
        for witness in named:
            if isinstance(witness, str) and witness.startswith(prefix) and witness[len(prefix):] not in labels:
                out.append(f"kernel2: {defect['name']}: witness {witness!r} names no check case as the judge prints it")
    return out


def gap_check_case_witnesses_name_a_printed_case() -> None:
    """The planter matches a witness whole against the judge's printed label, mode, run and case id."""
    defects = json.loads((ROOT / "kernel2" / "defects.json").read_text(encoding="utf-8"))["defects"]
    cases = json.loads((ROOT / "conformance" / "provider" / "check-cases.json").read_text(encoding="utf-8"))
    problems.extend(check_case_witness_problems(defects, cases["cases"] if isinstance(cases, dict) else cases))


def gap_ledger_guards_have_named_witnesses() -> None:
    """A reviewed append must be refused if the ledger head or its tail changed."""
    name = "ledger: a conditional append ignores the reviewed head"
    witness = "a conditional append against a stale head preserves the ledger bytes"
    for folder, judge in (("kernel", "ledger-judge"), ("kernel2", "run_ledger_cases")):
        manifest = ROOT / folder / "defects.json"
        defects = json.loads(manifest.read_text(encoding="utf-8"))["defects"]
        if not any(item["name"] == name and item.get("witness") == f"{judge}: {witness}" for item in defects):
            problems.append(f"{folder}: the conditional append needs a named stale-head plant")


def gap_ledger_judge_keeps_held_lock_result() -> None:
    """The held-lock witness must catch a premature refusal and keep the original result if the marker changes."""
    import run_ledger_cases
    for mode in ("intact", "removed", "changed", "premature"):
        output = io.StringIO()

        def answer(command, subcommand, request):
            ledger = pathlib.Path(request["ledger"])
            if subcommand != "ledger-append" or ledger.name != "held.ledger":
                return {}
            marker = ledger.with_suffix(".ledger.lock")
            if mode == "removed":
                marker.unlink()
                ledger.write_bytes(ledger.read_bytes() + b"wrong append")
                return {"appended": "wrong"}
            if mode == "changed":
                marker.write_bytes(b"replaced")
            return {"refused": "locked"}

        with contextlib.redirect_stdout(output), mock.patch.object(sys, "argv", ["judge", "--", "kernel"]), \
                mock.patch.object(run_ledger_cases, "ask", side_effect=answer), \
                mock.patch.object(run_ledger_cases, "monotonic", side_effect=[0.0, 0.05 if mode == "premature" else 2.0]), \
                mock.patch.object(subprocess, "Popen", return_value=mock.Mock(wait=lambda timeout: run_ledger_cases.WRITER_MISMATCH)):
            try:
                result = run_ledger_cases.main()
            except OSError as err:
                problems.append(f"ledger judge: held lock {mode} prevented a completed result: {type(err).__name__}")
                continue
        lines = output.getvalue().splitlines()
        prefix = "match    " if mode == "intact" else "MISMATCH "
        if result != 1 or not any(line.startswith(prefix + "a held lock refuses an append") for line in lines):
            problems.append(f"ledger judge: did not record the expected held lock result when {mode}")
        if not lines or json.loads(lines[-1]).get("all_matched") is not False:
            problems.append(f"ledger judge: did not complete its final tally with the held lock {mode}")


def gap_every_check_is_listed() -> None:
    """A gap check that nobody can find the reason for will be deleted by mistake."""
    listed = (ROOT / "docs" / "gap-checks.md").read_text(encoding="utf-8")
    for name in GAP_CHECKS:
        if f"`{name.__name__}`" not in listed:
            problems.append(f"docs/gap-checks.md does not list {name.__name__}")


def gap_path_check_matches_its_vectors() -> None:
    """The path rules were first only prose; nothing showed an implementation agreed with them."""
    vectors = json.loads((ROOT / "conformance" / "vectors" / "paths.json").read_text(encoding="utf-8"))
    for path in vectors["accept"]:
        got = pathcheck.check(path.encode("utf-8"))
        if got is not None:
            problems.append(f"path vectors: {path!r} must be accepted, the reference refuses it: {got}")
    for item in vectors["reject"]:
        got = pathcheck.check(item["path"].encode("utf-8", errors="surrogatepass"))
        if got != item["reason"]:
            problems.append(f"path vectors: {item['path']!r} must be refused as {item['reason']}, the reference says {got}")
    for item in vectors["reject_bytes"]:
        got = pathcheck.check(bytes.fromhex(item["hex"]))
        if got != item["reason"]:
            problems.append(f"path vectors: bytes {item['hex']} must be refused as {item['reason']}, the reference says {got}")
    for item in vectors["collisions"]:
        if bool(pathcheck.collisions(item["paths"])) != item["collide"]:
            problems.append(f"path vectors: collision case {item['name']!r} disagrees with the reference")


def run_path_vectors_with(answer_for_set) -> tuple[int, str]:
    """Run tools/run_path_vectors.py in this process against a mock kernel; no child process is started.

    The mock answers every single-path vector with its hand-written expectation and
    every set with answer_for_set(paths, collide), where collide is the vector's own flag.
    """
    vectors = json.loads((ROOT / "conformance" / "vectors" / "paths.json").read_text(encoding="utf-8"))
    singles = {path.encode("utf-8").hex(): {"accepted": True} for path in vectors["accept"]}
    for item in vectors["reject"]:
        singles[item["path"].encode("utf-8", errors="surrogatepass").hex()] = {"refused": item["reason"]}
    for item in vectors["reject_bytes"]:
        singles[item["hex"]] = {"refused": item["reason"]}
    sets = {tuple(item["paths"]): item["collide"] for item in vectors["collisions"]}

    def run(command: list[str], *, input: bytes, **kwargs) -> subprocess.CompletedProcess:
        payload = json.loads(input)
        if command[-1] == "one":
            answer = singles[payload["hex"]]
        else:
            pair = payload["paths"]
            answer = {"collisions": answer_for_set(pair, sets[tuple(pair)])}
        return subprocess.CompletedProcess(command, 0, json.dumps(answer).encode("utf-8"), b"")

    argv = ["run_path_vectors.py", "--", "mock-kernel", "one", "many"]
    with patch.object(run_path_vectors.subprocess, "run", side_effect=run), patch.object(sys, "argv", argv), \
            contextlib.redirect_stdout(io.StringIO()) as out:
        code = run_path_vectors.main()
    return code, out.getvalue()


def gap_path_vector_judge_is_strict() -> None:
    """The path-vector judge turned a kernel's collisions into a yes or no, so a truthy string or a pair naming unrelated paths passed."""
    vectors = json.loads((ROOT / "conformance" / "vectors" / "paths.json").read_text(encoding="utf-8"))
    positives = [item["name"] for item in vectors["collisions"] if item["collide"]]
    negatives = [item["name"] for item in vectors["collisions"] if not item["collide"]]
    unrelated = ["unrelated/1", "unrelated/2"]
    # Each false answer is given only where it is false; every other set gets its right answer.
    false_on_positives = {
        "a truthy string": lambda pair: "yes",
        "a pair naming unrelated paths": lambda pair: [unrelated],
        "one path of the pair and one unrelated": lambda pair: [[pair[0], unrelated[0]]],
        "the right pair and an unrelated pair": lambda pair: [pair, unrelated],
        "the same pair twice": lambda pair: [pair, pair],
        "the same pair twice in either order": lambda pair: [pair, pair[::-1]],
        "a pair of three": lambda pair: [pair + [pair[0]]],
        "a pair of one": lambda pair: [pair[:1]],
        "one path twice": lambda pair: [[pair[0], pair[0]]],
        "a pair that is not a list": lambda pair: [{"a": pair[0], "b": pair[1]}],
        "a pair that is a string": lambda pair: [" ".join(pair)],
        "an empty list": lambda pair: [],
    }
    false_on_negatives = {
        "zero": lambda pair: 0,
        "null": lambda pair: None,
        "an empty string": lambda pair: "",
        "false": lambda pair: False,
        "an empty object": lambda pair: {},
        "the vector's own pair": lambda pair: [pair],
    }
    malformed = {"a truthy string", "a pair of three", "a pair of one", "a pair that is not a list",
                 "a pair that is a string", "zero", "null", "an empty string", "false", "an empty object"}

    def require_fault(label: str, wrong, positive: bool) -> None:
        code, out = run_path_vectors_with(lambda pair, collide: wrong(pair) if collide == positive else ([pair] if collide else []))
        names = [f"collision case {name!a}" for name in (positives if positive else negatives)]
        unfinished = label in malformed
        mark = "UNFINISHED" if unfinished else "MISMATCH"
        summary = json.loads(out.splitlines()[-1])
        if (code != (2 if unfinished else 1) or summary["all_matched"]
                or summary["rejected"] != ([] if unfinished else names)
                or summary["unfinished"] != (len(names) if unfinished else 0)):
            problems.append(f"tools/run_path_vectors.py misclassifies {label}: {summary}")
        for name in names:
            if f"{mark} {name}: " not in out:
                problems.append(f"tools/run_path_vectors.py accepts or misclassifies {label} for {name}")

    for label, wrong in false_on_positives.items():
        require_fault(label, wrong, True)
    for label, wrong in false_on_negatives.items():
        require_fault(label, wrong, False)
    # Positive controls: a right answer, in either order, passes every vector.
    for label, right in {"the pair as given": lambda pair: [pair], "the pair reversed": lambda pair: [pair[::-1]]}.items():
        code, out = run_path_vectors_with(lambda pair, collide: right(pair) if collide else [])
        if code != 0 or "MISMATCH" in out or '"all_matched": true' not in out:
            problems.append(f"tools/run_path_vectors.py refuses a right answer ({label}): {out.strip()[-300:]}")


def gap_repository_paths_are_portable() -> None:
    """dodona's own files must pass dodona's own path rules."""
    paths = [p.relative_to(ROOT).as_posix() for p in repo_files()]
    for path in paths:
        reason = pathcheck.check(path.encode("utf-8"))
        if reason:
            problems.append(f"{path}: fails the path check: {reason}")
    for first, second in pathcheck.collisions(paths):
        problems.append(f"{first} and {second} differ only by case")


def gap_canonical_vectors_are_consistent() -> None:
    """A vector whose hash does not match its own text would be worse than no vector."""
    vectors = json.loads((ROOT / "conformance" / "vectors" / "canonical.json").read_text(encoding="utf-8"))
    for item in vectors["accept"]:
        if hashlib.sha256(item["canonical"].encode("utf-8")).hexdigest() != item["sha256"]:
            problems.append(f"canonical vectors: {item['name']!r} has a hash that is not the hash of its text")
        if json.loads(item["canonical"]) != item["value"]:
            problems.append(f"canonical vectors: {item['name']!r} has a text that does not decode to its value")


def project_model_cases(index: dict) -> set[str]:
    """Only real project fixtures selected by the native plant judges can cover model cases."""
    from run_run_cases import project_cases

    bindings = index.get("project_runs", {})
    if not isinstance(bindings, dict):
        problems.append("conformance/kernel/index.json: project_runs must map a model case to a project run fixture")
        return set()
    if not bindings:
        return set()
    spec = json.loads((ROOT / "conformance/project/run-cases.json").read_text(encoding="utf-8"))
    selected = {case["name"] for case in project_cases(spec, receipts_only=True)}
    prefixes = (("kernel", "run-receipts-judge: "), ("kernel2", "run_run_cases: "))
    return check_project_witnesses(bindings, selected, prefixes, "receipt judge")


def project_status_model_cases(index: dict) -> set[str]:
    bindings = index.get("project_statuses", {})
    if not isinstance(bindings, dict):
        problems.append("conformance/kernel/index.json: project_statuses must map a model case to a project status fixture")
        return set()
    if not bindings:
        return set()
    spec = json.loads((ROOT / "conformance/project/cases.json").read_text(encoding="utf-8"))
    selected = {case["name"] for case in spec["cases"]}
    prefixes = (("kernel", "status-judge: "), ("kernel2", "run_status_cases: "))
    return check_project_witnesses(bindings, selected, prefixes, "status judge")


def native_executor_model_cases(index: dict) -> set[str]:
    bindings = index.get("native_executor_runs", {})
    if not isinstance(bindings, dict):
        problems.append("conformance/kernel/index.json: native_executor_runs must map a model case to a restart probe case")
        return set()
    if not bindings:
        return set()
    prefixes = (("kernel", "native-executor-recovery-judge: "), ("kernel2", "native-executor-recovery: "))
    return check_project_witnesses(bindings, native_executor_probe_labels(), prefixes, "restart probe")


def native_executor_probe_labels() -> set[str]:
    path = ROOT / "conformance/project/probe_native_executor_resume.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    labels = next((node.value for node in tree.body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "RESTART_CASES" for target in node.targets)), None)
    return set(ast.literal_eval(labels)) if labels is not None else set()


def require_native_executor_witnesses(*labels: str) -> None:
    registered = native_executor_probe_labels()
    for label in labels:
        if label not in registered:
            problems.append(f"native executor probe is missing {label!r}")
    for directory, judge in (("kernel", "native-executor-recovery-judge"), ("kernel2", "native-executor-recovery")):
        manifest = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))
        witnesses = {item.get("witness") for item in manifest["defects"]}
        for label in labels:
            if f"{judge}: {label}" not in witnesses:
                problems.append(f"{directory}: no mutation witness for {label!r}")


def gap_native_executor_replays_both_rounds() -> None:
    require_native_executor_witnesses("a continued check resumes both original submissions")


def gap_native_executor_rejects_mismatched_finished_reports() -> None:
    require_native_executor_witnesses(
        "a saved executor report from another platform gives no evidence",
        "a saved executor report with a different tool digest gives no evidence",
    )



def check_project_witnesses(bindings: dict, selected: set[str], prefixes: tuple, judge: str) -> set[str]:
    manifests = {}
    for directory, prefix in prefixes:
        defects = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        manifests[directory] = {(key, witness.removeprefix(prefix)) for defect in defects
                                for key, witness in defect.get("model_witnesses", {}).items()
                                if isinstance(witness, str) and witness.startswith(prefix)}
    for case, fixture in bindings.items():
        if not isinstance(fixture, str) or fixture not in selected:
            problems.append(f"model case {case}: native witness {fixture!r} is not selected by the {judge}")
            continue
        if case.rsplit("/", 1)[-1].startswith("mutant_"):
            for directory, witnesses in manifests.items():
                if (case, fixture) not in witnesses:
                    problems.append(f"{directory}: {case} needs a planted defect naming native witness {fixture!r}")
    return set(bindings)


def gap_every_modelled_case_has_a_scenario() -> None:
    """A planted defect in a model is no use to a kernel unless a scenario carries it over."""
    kit = ROOT / "conformance" / "kernel"
    index = json.loads((kit / "index.json").read_text(encoding="utf-8"))
    reasons = index.get("not_covered")
    if not isinstance(reasons, dict):
        problems.append("conformance/kernel/index.json: not_covered must map each model case to a reason")
        reasons = {}
    for case, reason in reasons.items():
        if not isinstance(reason, str) or not reason.strip():
            problems.append(f"model case {case} is listed as not covered without a stated reason")
    excused = reasons.keys()
    covered = project_model_cases(index) | project_status_model_cases(index) | native_executor_model_cases(index)
    for path in sorted(kit.glob("*/*.json")):
        scenario = json.loads(path.read_text(encoding="utf-8"))
        for key in ("kind", "name", "claim", "covers", "why", "steps"):
            if key not in scenario:
                problems.append(f"conformance/kernel/{path.parent.name}/{path.name}: no '{key}'")
        if scenario.get("name") != path.stem or scenario.get("kind") != path.parent.name:
            problems.append(f"conformance/kernel/{path.parent.name}/{path.name}: name or kind does not match its location")
        if not scenario.get("steps") or any("do" not in s or "expect" not in s for s in scenario.get("steps", [])):
            problems.append(f"conformance/kernel/{path.parent.name}/{path.name}: a step lacks 'do' or 'expect'")
        covered.update(scenario.get("covers", []))
    modelled = set()
    for expected in sorted(ROOT.glob("spec/*/expected.json")):
        for case in json.loads(expected.read_text(encoding="utf-8"))["cases"]:
            modelled.add(f"{expected.parent.name}/{case['config'].removesuffix('.cfg')}")
    for case in sorted(modelled - covered - excused):
        problems.append(f"model case {case} has no scenario in the conformance kit and no stated reason")
    for case in sorted((covered | excused) - modelled):
        problems.append(f"the conformance kit refers to model case {case}, which does not exist")
    for case in sorted(covered & excused):
        problems.append(f"model case {case} is both covered by a scenario and listed as not covered")


class ModelCoverageExceptionsTests(unittest.TestCase):
    def test_an_uncovered_case_needs_a_written_reason(self):
        for reasons, expected in (
            ({"fixture/plain_case": "  "}, "without a stated reason"),
            ({"fixture/plain_case": 42}, "without a stated reason"),
            (["fixture/plain_case"], "not_covered must map"),
            ({"fixture/plain_case": "The seed has no matching operation yet."}, None),
        ):
            with self.subTest(reasons=reasons), tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp)
                kit = root / "conformance/kernel"
                kit.mkdir(parents=True)
                (kit / "index.json").write_text(json.dumps({"not_covered": reasons}), encoding="utf-8")
                model = root / "spec/fixture"
                model.mkdir(parents=True)
                (model / "expected.json").write_text(json.dumps({"cases": [{"config": "plain_case.cfg"}]}), encoding="utf-8")
                with patch(__name__ + ".ROOT", root), patch(__name__ + ".problems", []) as found:
                    gap_every_modelled_case_has_a_scenario()
                if expected is None:
                    self.assertEqual(found, [])
                else:
                    self.assertTrue(any(expected in problem for problem in found), found)

    def test_a_new_model_family_needs_witnesses_for_covered_defects(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            for inventory in ROOT.glob("spec/*/expected.json"):
                placeholder = root / inventory.relative_to(ROOT)
                placeholder.parent.mkdir(parents=True)
                placeholder.write_text('{"cases": []}', encoding="utf-8")
            cases = root / "spec/new-family/expected.json"
            cases.parent.mkdir(parents=True)
            cases.write_text(json.dumps({"cases": [{"config": "mutant_linked.cfg"}, {"config": "mutant_unsampled.cfg"}]}),
                             encoding="utf-8")
            scenario = root / "conformance/kernel/other-group/example.json"
            scenario.parent.mkdir(parents=True)
            scenario.write_text(json.dumps({"covers": ["new-family/mutant_linked"]}), encoding="utf-8")
            manifests = [root / folder / "defects.json" for folder in ("kernel", "kernel2")]
            for manifest in manifests:
                manifest.parent.mkdir()
                manifest.write_text(json.dumps({"defects": []}), encoding="utf-8")
            with patch(__name__ + ".ROOT", root), patch(__name__ + ".problems", []) as found:
                gap_model_defects_have_native_witnesses()
                self.assertEqual(found, [
                    f"{folder}: new-family/mutant_linked needs a planted defect with a named conformance scenario"
                    for folder in ("kernel", "kernel2")
                ])
                found.clear()
                for manifest, prefix in zip(manifests, ("", "run_kit: "), strict=True):
                    manifest.write_text(json.dumps({"defects": [
                        {"model_witnesses": {"new-family/mutant_linked": prefix + "other-group/example"}},
                    ]}), encoding="utf-8")
                gap_model_defects_have_native_witnesses()
                self.assertEqual(found, [])


    def test_project_run_coverage_requires_a_selected_fixture_and_both_plants(self):
        case = "liveness/mutant_no_resubmit_after_error"
        name = "recovered error"
        index = {"project_runs": {case: name}}
        for selected, js_witness, error in (
            (True, True, None),
            (False, True, "not selected by the receipt judge"),
            (True, False, "kernel2: liveness/mutant_no_resubmit_after_error needs a planted defect"),
        ):
            with self.subTest(selected=selected, js_witness=js_witness), tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp)
                project = root / "conformance/project"
                project.mkdir(parents=True)
                expects = {"automatic_retry_inputs": []} if selected else {}
                spec = {"cases": [{"name": "base", "expect": {}}],
                        "variants": [{"from": "base", "case": {"name": name, "expect": expects}}]}
                (project / "run-cases.json").write_text(json.dumps(spec), encoding="utf-8")
                for directory, witness in (
                    ("kernel", f"run-receipts-judge: {name}"),
                    ("kernel2", f"run_run_cases: {name}" if js_witness else "run_run_cases: another fixture"),
                ):
                    native = root / directory
                    native.mkdir()
                    plants = {"defects": [{"model_witnesses": {case: witness}}]}
                    (native / "defects.json").write_text(json.dumps(plants), encoding="utf-8")
                with patch(__name__ + ".ROOT", root), patch(__name__ + ".problems", []) as found:
                    project_model_cases(index)
                if error is None:
                    self.assertEqual(found, [])
                else:
                    self.assertEqual(len(found), 1)
                    self.assertIn(error, found[0])

    def test_project_status_coverage_requires_a_selected_fixture_and_both_plants(self):
        case = "reference-policy/mutant_ignore_bound"
        name = "visible policy drift"
        index = {"project_statuses": {case: name}}
        for selected, js_witness, error in (
            (True, True, None),
            (False, True, "not selected by the status judge"),
            (True, False, "kernel2: reference-policy/mutant_ignore_bound needs a planted defect"),
        ):
            with self.subTest(selected=selected, js_witness=js_witness), tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp)
                model = root / "spec/reference-policy"
                model.mkdir(parents=True)
                (model / "expected.json").write_text(json.dumps({"cases": [
                    {"config": "mutant_ignore_bound.cfg"},
                ]}), encoding="utf-8")
                kit = root / "conformance/kernel"
                kit.mkdir(parents=True)
                (kit / "index.json").write_text(json.dumps({"not_covered": {}, **index}), encoding="utf-8")
                project = root / "conformance/project"
                project.mkdir(parents=True)
                cases = [{"name": name if selected else "another fixture"}]
                (project / "cases.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
                for directory, witness in (
                    ("kernel", f"status-judge: {name}"),
                    ("kernel2", f"run_status_cases: {name}" if js_witness else "run_status_cases: another fixture"),
                ):
                    native = root / directory
                    native.mkdir()
                    plants = {"defects": [{"model_witnesses": {case: witness}}]}
                    (native / "defects.json").write_text(json.dumps(plants), encoding="utf-8")
                with patch(__name__ + ".ROOT", root), patch(__name__ + ".problems", []) as found:
                    gap_every_modelled_case_has_a_scenario()
                if error is None:
                    self.assertEqual(found, [])
                else:
                    self.assertEqual(len(found), 1)
                    self.assertIn(error, found[0])


def gap_model_defects_have_native_witnesses() -> None:
    """Every covered model mutant needs a named witness in each kernel."""
    mutants = set()
    for path in (ROOT / "spec").glob("*/expected.json"):
        cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
        mutants.update(f"{path.parent.name}/{case['config'].removesuffix('.cfg')}"
                       for case in cases if case["config"].startswith("mutant_"))
    index = ROOT / "conformance/kernel/index.json"
    if index.is_file():
        uncovered = json.loads(index.read_text(encoding="utf-8")).get("not_covered", {})
        if isinstance(uncovered, dict):
            for case in sorted(mutants.intersection(uncovered)):
                problems.append(f"model defect {case} is listed as uncovered by native conformance")
    witnesses: dict[str, set[str]] = {}
    for path in (ROOT / "conformance/kernel").glob("*/*.json"):
        scenario = json.loads(path.read_text(encoding="utf-8"))
        for case in mutants.intersection(scenario.get("covers", [])):
            witnesses.setdefault(case, set()).add(f"{path.parent.name}/{path.stem}")
    for directory, prefix in (("kernel", ""), ("kernel2", "run_kit: ")):
        manifest = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        registered = {(defect.get("model_case"), defect.get("witness")) for defect in manifest}
        for defect in manifest:
            registered.update(defect.get("model_witnesses", {}).items())
        for case, scenarios in sorted(witnesses.items()):
            if not any((case, prefix + scenario) in registered for scenario in scenarios):
                problems.append(f"{directory}: {case} needs a planted defect with a named conformance scenario")


def gap_tree_depth_plants_are_registered() -> None:
    """A model can catch the lost grandchild while a kernel's own plants never try it."""
    model = json.loads((ROOT / "spec/tree-depth/expected.json").read_text(encoding="utf-8"))
    plants = {f"tree-depth/{case['config'].removesuffix('.cfg')}" for case in model["cases"]
              if case["config"].startswith("mutant_")}
    if not plants:
        problems.append("the deep tree model lists no planted defect")
    for path in ("kernel/defects.json", "kernel2/defects.json"):
        manifest = json.loads((ROOT / path).read_text(encoding="utf-8"))
        registered = {defect.get("model_case") for defect in manifest["defects"]}
        for name in sorted(plants - registered):
            problems.append(f"{path}: no kernel plant for {name}")


def gap_native_amendment_doubt_is_exercised() -> None:
    """An intent provider could supply a gate change that the native project pass silently ignored."""
    cases = json.loads((ROOT / "conformance" / "project" / "cases.json").read_text(encoding="utf-8"))["cases"]
    name = "an unjudged authored amendment prevents a native project pass"
    case = next((case for case in cases if case["name"] == name), {})
    expected = case.get("expect", {})
    if (expected.get("status", {}).get("project"), expected.get("project_status"), expected.get("project_doubts")) != (
            "passed", "unknown", ["an authored amendment has no native status judgement"]):
        problems.append("project conformance must show a passing baseline but an unknown verdict for an unread amendment")
    run_cases = json.loads((ROOT / "conformance" / "project" / "run-cases.json").read_text(encoding="utf-8"))["cases"]
    run = next((case for case in run_cases if case["name"] == "run keeps the authored amendment doubt after replacing the ledger view"), {})
    if run.get("expect", {}).get("project_status") != "unknown":
        problems.append("project run conformance must keep the authored amendment doubt through the final ledger reread")
    application_cases = {
        "an exact owner grant moves an authored hard gate": "passed",
        "an authored grant below the policy floor leaves the hard gate in force": "unknown",
        "editing an authored amendment invalidates its grant target": "unknown",
        "a gate grant cannot precede confirmation of its baseline": "unknown",
        "an authored grant in an evidence ledger cannot move a hard gate": "unknown",
        "someone other than the owner cannot grant an authored gate change": "unknown",
        "an empty worker identity cannot authorize an authored gate change": "unknown",
        "ordinary evidence cannot fulfill a newly deferred authored gate": "unknown",
    }
    observed = {case["name"]: case["expect"].get("project_status") for case in cases}
    for name, verdict in application_cases.items():
        if observed.get(name) != verdict:
            problems.append(f"project amendment coverage lacks a {verdict} verdict for {name}")
    retained_name = "a retained owner grant survives withdrawal by the intent provider"
    retained = next((case for case in cases if case["name"] == retained_name), {})
    owner_records = retained.get("owner_ledger", {}).get("entries", [])
    retained_act = next((entry["body"] for entry in owner_records
                         if entry.get("kind") == "act" and entry.get("body", {}).get("kind") == "grant-amendment"), {})
    provider_answers = [provider.get("answers", {}).get("intent.index", {})
                        for provider in retained.get("providers", {}).values()]
    if (retained.get("expect", {}).get("project_status") != "unknown"
            or retained.get("expect", {}).get("coverage", {}).get("i1", {}).get("own_hard") != 2
            or not retained_act.get("amendment") or any(answer.get("amendments") for answer in provider_answers)):
        problems.append("project amendment coverage must retain a hard gate when the provider withdraws the delta")
    run_name = "run retains an applied authored grant after the ledger reread"
    if not any(case["name"] == run_name and case["expect"].get("project_status") == "passed" for case in run_cases):
        problems.append("project run conformance must retain the applied grant through the final ledger reread")
    historical_cases = {
        "a_new_baseline_settles_an_exact_historical_grant": 0,
        "a_new_baseline_does_not_settle_an_unbound_grant": 1,
        "a_new_baseline_does_not_settle_malformed_history": 4,
    }
    for name, count in historical_cases.items():
        fixture = ROOT / "conformance" / "kernel" / "status" / f"{name}.json"
        steps = json.loads(fixture.read_text(encoding="utf-8"))["steps"] if fixture.is_file() else []
        if not steps or steps[-1].get("expect", {}).get("project", {}).get("amendments_pending") != count:
            problems.append(f"project amendment coverage lacks a rebaseline result for {name}")
    required_plants = {
        "status: an authored amendment is silently ignored",
        "status: an exact authored gate grant moves nothing",
        "status: an authored grant below the policy floor moves the gate",
        "status: an authored grant can target a different delta",
        "status: an authored grant moves a gate before baseline confirmation",
        "status: a non-owner can grant an authored gate change",
        "status: a stale change can apply inside an authored gate bundle",
        "status: an authored gate change keeps bounded assurance",
        "status: a missing worker identity authorizes an authored grant",
        "status: a gate-only grant can add an unscheduled deferred gate",
        "status: coverage uses baseline gates after an authored grant",
        "status: an owner grant tightening is ignored",
        "status: opening and closing count one grant twice",
        "status: an unticketed authored grant counts as a legacy grant",
        "status: an unbound grant disappears after reconfirmation",
        "status: a historical grant disappears before reconfirmation",
        "status: an opaque identity confirms an earlier baseline",
        "status: a malformed act confirms an earlier baseline",
        "status: a ticketless act confirms an earlier baseline",
    }
    for directory in ("kernel", "kernel2"):
        plants = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        for name in sorted(required_plants - {plant["name"] for plant in plants if plant.get("witness")}):
            problems.append(f"{directory} has no amendment witness for {name}")
        schedule_plant = "status: a gate-only grant can add an unscheduled deferred gate"
        schedule_witness = "status/a_new_authored_deferred_gate_needs_its_schedule"
        if directory == "kernel2":
            schedule_witness = f"run_kit: {schedule_witness}"
        if not any(item["name"] == schedule_plant and item.get("witness") == schedule_witness for item in plants):
            problems.append(f"{directory} must name the first scenario that rejects an unscheduled grant")


def gap_planner_keeps_artifact_and_depth_cases() -> None:
    """Keep the independent artifact plant and both reachability controls in the model inventory."""
    folder = ROOT / "spec/planner"
    model = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    cases = {case["config"]: (case["expect"], case["expect_exit"], case.get("of")) for case in model["cases"]}
    for config, property_name in (
        ("mutant_lookup_wrong_key.cfg", "TestUsesCurrentArtifact"),
        ("reach_test_with_competing_artifact.cfg", "NeverTestedCurrentWithCompetingArtifact"),
        ("reach_eight_steps.cfg", "NeverReachesEightSteps"),
    ):
        if cases.get(config) != ("violation", 12, property_name):
            problems.append(f"planner: {config} must show a violation of {property_name}")
    partitions = []
    for case in model["cases"]:
        # An unreach_ case is a planted defect of a reachability case, not a design partition.
        if case["expect"] == "no-violation" and not case["config"].startswith("unreach_"):
            config = folder / case["config"]
            if not config.is_file():
                continue
            text = config.read_text(encoding="utf-8")
            names = ("Granularity", "InitialShape", "FirstAction", "SecondAction")
            constants = dict(re.findall(r'^\s*(\w+)\s*=\s*"(\w+)"', text, re.M))
            partitions.append(tuple(constants.get(name) for name in names))
    required = {(granularity, shape, first, second)
                for granularity in ("definition", "file")
                for shape in ("chain", "diamond")
                for first in ("edit", "other")
                for second in (("any",) if granularity == "definition" else ("edit", "other"))}
    if set(partitions) != required or len(partitions) != len(required):
        problems.append("planner: the design must cover every initial shape and action partition for each granularity")


def gap_kit_judge_is_strict() -> None:
    """The kit's judge must not accept a kernel that says nothing, or the wrong number of things."""
    scenario = {"steps": [{"do": {}, "expect": {"o1": {"status": "passed"}}}]}
    cases = [("", False), ("{}", False), ('{"results": []}', False),
             ('{"results": [{"o1": {"status": "failed"}}]}', False),
             ('{"results": [{"o1": {}}]}', False),
             ('{"results": [{"o1": {"status": "passed"}}, {}]}', False),
             ('{"results": [{"o1": {"status": "passed", "extra": 1}}]}', True),
             ('{"results": [{"o1": {"status": "passed"}, "o1": {"status": "passed"}}]}', False),
             ('{"results": [{"o1": {"status": "passed", "extra": NaN}}]}', False)]
    for output, should_match in cases:
        if (run_kit.judge(scenario, output) == []) != should_match:
            problems.append(f"kit judge: wrong answer for kernel output {output!r}")
    # In Python True == 1 and 1.0 == 1, so a kernel answering `true` where the kit expects 1 once matched.
    typed = {"steps": [{"do": {}, "expect": {"count": 1, "flag": False, "list": [1, True]}}]}
    typed_cases = [('{"results": [{"count": 1, "flag": false, "list": [1, true]}]}', True),
                   ('{"results": [{"count": true, "flag": false, "list": [1, true]}]}', False),
                   ('{"results": [{"count": 1.0, "flag": false, "list": [1, true]}]}', False),
                   ('{"results": [{"count": 1, "flag": 0, "list": [1, true]}]}', False),
                   ('{"results": [{"count": 1, "flag": false, "list": [true, 1]}]}', False),
                   ('{"results": [{"count": 1, "flag": false, "list": [1, 1]}]}', False)]
    for output, should_match in typed_cases:
        if (run_kit.judge(typed, output) == []) != should_match:
            problems.append(f"kit judge: wrong answer for typed kernel output {output!r}")


def gap_kit_judge_reads_the_selected_artifact() -> None:
    path = ROOT / "conformance/kernel/plan/a_test_receives_the_current_compilers_artifact.json"
    scenario = json.loads(path.read_text(encoding="utf-8"))
    question = run_kit.question(scenario)
    if "artifact_files" in question or any(set(step) != {"do"} for step in question["steps"]):
        problems.append("kit judge: the artifact question exposes its expected observations")

    files = scenario["artifact_files"]
    identities = {body: identity for identity, body in files.items()}
    results = [step["expect"].copy() for step in scenario["steps"]]
    consumers = [i for i, step in enumerate(scenario["steps"]) if step.get("artifact_check") is not None]
    for i in consumers:
        results[i]["artifact"] = identities[scenario["steps"][i]["artifact_check"]]
    def encode() -> str:
        return json.dumps({"results": results})

    if run_kit.judge(scenario, encode()):
        problems.append("kit judge: rejected the selected artifact even though its bytes match")
    current, old = consumers
    results[current]["artifact"] = results[old]["artifact"]
    if run_kit.judge(scenario, encode()) != [
        f"step {current + 1}: the handed-off bytes came from the wrong build"
    ]:
        problems.append("kit judge: accepted the older build for the current compiler")
    incomplete = {key: value for key, value in scenario.items() if key != "artifact_files"}
    try:
        run_kit.judge(incomplete, encode())
    except ValueError:
        pass
    else:
        problems.append("kit judge: an artifact check without staged fixture files must be unfinished")


def gap_status_report_names_policy_on_pass() -> None:
    """The status schema described a policy identity for a pass without requiring one."""
    schema = json.loads((ROOT / "protocol" / "status.schema.json").read_text(encoding="utf-8"))
    condition = {
        "if": {"properties": {"project": {"properties": {"status": {"const": "passed"}}}}},
        "then": {"properties": {"policy": {"required": ["identity"]}}},
    }
    if condition not in schema.get("allOf", []):
        problems.append("status.schema.json: a passed project must require policy.identity")


def gap_stage0_status_binds_policy_evidence() -> None:
    """The protected policy and a differing working policy must have distinct, exact identities."""
    from contextlib import redirect_stdout
    import io
    import status as status_tool

    with tempfile.TemporaryDirectory() as temp:
        root = pathlib.Path(temp)
        args = ["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false"]
        subprocess.run(args + ["init", "--quiet"], cwd=root, check=True, capture_output=True)
        reference = b'policy = "0.2"\n[gates]\nmin_hard = 2\n'
        lighter = b'policy = "0.2"\r\n[gates]\r\nmin_hard = 1\r\n'
        policy_file = root / "policy.toml"
        policy_file.write_bytes(reference)
        subprocess.run(args + ["add", "policy.toml"], cwd=root, check=True, capture_output=True)
        subprocess.run(args + ["-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                               "commit", "--quiet", "-m", "Protect the policy"], cwd=root, check=True, capture_output=True)
        commit = subprocess.check_output(args + ["rev-parse", "HEAD"], cwd=root, text=True).strip()

        def sha(data):
            return "sha256:" + hashlib.sha256(data).hexdigest()

        def run(ref, raw):
            policy_file.write_bytes(raw)
            command = ["status.py", "--writer", "fixture", "--json", "--policy-ref", ref, "--kernel", "fixture"]
            result = {"results": [{"project": {"status": "nothing-required"}, "intents": {}, "obligations": {}}]}
            output = io.StringIO()
            with (patch.object(status_tool, "ROOT", root),
                  patch.object(status_tool, "OWNER_LEDGER", root / "owner.ledger"),
                  patch.object(status_tool, "scenario", side_effect=lambda _, __, policy: {"used_policy": policy}),
                  patch.object(status_tool.host, "kernel", return_value=result) as kernel,
                  patch.object(sys, "argv", command),
                  redirect_stdout(output)):
                code = status_tool.main()
            return code, json.loads(output.getvalue()), kernel.call_args.args[-1]["used_policy"]

        for ref, raw, expected, difference in (
            ("HEAD", reference, reference, "same"),
            ("HEAD", lighter, reference, "differs"),
            ("missing-reference", lighter, lighter, "unavailable"),
        ):
            code, reported, used = run(ref, raw)
            expected_report = {
                "identity": sha(expected), "working_identity": sha(raw), "working_comparison": difference,
                "reference": {"name": ref, "commit": commit if ref == "HEAD" else None,
                              "identity": sha(reference) if ref == "HEAD" else None},
            }
            if code != 0 or used != tomllib.loads(expected.decode()) or reported.get("policy_comparison") != expected_report:
                problems.append(f"Stage-0 status must report the policy bytes it used and the {difference} working comparison")


def gap_status_reports_missing_evidence_honestly() -> None:
    """The status contract must preserve absence without raising the shown grade."""
    schema = json.loads((ROOT / "protocol" / "status.schema.json").read_text(encoding="utf-8"))
    intent = schema["$defs"]["intent_status"]["properties"]
    shown = intent["shown"]
    link_condition = {
        "if": {"properties": {"level": {"not": {"const": "none"}}}},
        "then": {"properties": {"weakest_link": {"type": "string"}}},
    }
    if ({"type": "null"} not in shown["properties"]["weakest_link"].get("anyOf", [])
            or link_condition not in shown.get("allOf", [])):
        problems.append("status.schema.json: a missing weakest link is allowed only at shown level none")
    separation = intent["separation"]
    source = separation["properties"]["weakest"]["properties"]["source"]
    source_condition = {
        "if": {"anyOf": [{"required": ["act"]},
                         {"properties": {"weakest": {"properties": {"level": {"not": {"const": "self"}}}}}}]},
        "then": {"properties": {"weakest": {"properties": {"source": {"type": "string"}}}}},
    }
    if {"type": "null"} not in source.get("anyOf", []) or source_condition not in separation.get("allOf", []):
        problems.append("status.schema.json: a missing separation source is allowed only for a default self grade")


def gap_every_provider_message_has_an_example() -> None:
    """A valid example set can still omit a request, reply or body form."""
    import check_examples
    guide = (ROOT / "docs/writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol/messages.schema.json").read_text(encoding="utf-8"))
    common = json.loads((ROOT / "protocol/common.schema.json").read_text(encoding="utf-8"))
    capabilities = set(common["$defs"]["capability"]["enum"])
    rows, malformed = check_examples.wire_examples(guide)
    examples = [message for _, message in rows]
    problems.extend(malformed)
    problems.extend(check_examples.wire_example_coverage(schema, capabilities, examples))
    missing_cancel = [item for item in examples
                      if not (item.get("type") == "request" and item.get("capability") == "run.submit"
                              and item.get("body", {}).get("op") == "cancel")]
    found = check_examples.wire_example_coverage(schema, capabilities, missing_cancel)
    if not any("request run.submit (handle, op=cancel)" in problem for problem in found):
        problems.append("the provider guide check failed to catch the missing executor cancel example")
    duplicate, malformed = check_examples.wire_examples('```json\n{"type":"hello","type":"shutdown"}\n```')
    if duplicate or not malformed:
        problems.append("the provider guide check failed to refuse a message with a duplicate key")
    hidden, malformed = check_examples.wire_examples('<!--\n```json\n{"type":"shutdown"}\n```\n-->')
    if hidden or malformed:
        problems.append("the provider guide check accepted an example inside an HTML comment")
    unfinished, malformed = check_examples.wire_examples('```json\n{"type":"shutdown"}')
    if unfinished or not malformed:
        problems.append("the provider guide check accepted an unclosed example")
    _, blocked = check_examples.wire_examples('<?\n```json\n{"type":"shutdown"}\n```\n?>')
    if not any("raw HTML blocks can hide worked examples" in finding for finding in blocked):
        problems.append("the provider guide check accepted an example hidden by a raw HTML block")
    found = check_examples.wire_example_coverage(schema, capabilities | {"fixture.new"}, examples)
    if not all(any(f"{kind} capability dispatch differs" in problem for problem in found)
               for kind in ("request", "result")):
        problems.append("the provider guide check failed to catch missing schemas for a new capability")
    problems.extend(check_examples.worked_amendment_baseline_problems(examples))
    planted = json.loads(json.dumps(examples))
    gate_move = next((move for message in planted if message.get("capability") == "intent.index"
                      for amendment in message.get("body", {}).get("amendments", [])
                      for move in amendment.get("changes", []) if move["what"].endswith("/gate")), None)
    if gate_move is None:
        problems.append("the provider guide needs a worked amendment with a gate move")
    else:
        prior, destination = gate_move["from"], gate_move["to"]
        for start, end, fault in (("deferred", destination, "mismatched prior gate"),
                                  (prior, "invalid", "unknown destination gate"),
                                  (prior, prior, "unchanged gate")):
            gate_move["from"], gate_move["to"] = start, end
            if not check_examples.worked_amendment_baseline_problems(planted):
                problems.append(f"the provider guide check missed an amendment with {fault}")
    run_problems = check_examples.worked_run_problems(examples)
    problems.extend(run_problems)
    if not run_problems:
        for fault in ("bad-path", "missing-input"):
            planted = json.loads(json.dumps(examples))
            run = next(message["body"]["next"] for message in planted
                       if message.get("capability") == "obligation.check" and "next" in message["body"])
            if fault == "bad-path":
                run["args"].append(run["outputs"][0]["path"])
            else:
                removed = run["inputs"].pop()["path"]
                run["args"].remove(removed)
            if not any(f"is refused ({fault})" in problem for problem in check_examples.worked_run_problems(planted)):
                problems.append(f"the provider guide check missed a documented run with {fault}")


def wire_sort_order_problems(schema: dict) -> list[str]:
    """Sort orders a message schema states must be the canonical one.

    The protocol README's rules for every message sort sets as the canonical
    encoding sorts keys, by UTF-16 code units. A field description naming
    another order (the definition fields once said UTF-8 bytes, issue 274)
    tells a provider author to sort one list two ways.
    """
    found = []

    def walk(value) -> None:
        if isinstance(value, dict):
            description = value.get("description")
            if isinstance(description, str) and "sorted" in description and "UTF-8" in description:
                found.append(f"protocol/messages.schema.json: a description sorts by UTF-8, "
                             f"not by UTF-16 code units: {description!r}")
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(schema)
    definition = schema.get("$defs", {}).get("definition", {}).get("properties", {})
    for field in ("depends_on", "files"):
        description = definition.get(field, {}).get("description", "")
        if "UTF-16 code units" not in description:
            found.append(f"protocol/messages.schema.json: definition {field} does not state "
                         "that it is sorted by UTF-16 code units")
    return found


def gap_wire_documents_state_one_sort_order() -> None:
    """The wire documents contradicted each other on sort order and framing (issue 274)."""
    import check_examples
    schema = json.loads((ROOT / "protocol/messages.schema.json").read_text(encoding="utf-8"))
    problems.extend(wire_sort_order_problems(schema))
    planted = json.loads(json.dumps(schema))
    planted["$defs"]["definition"]["properties"]["depends_on"]["description"] = \
        "Names this definition depends on, sorted by UTF-8 bytes."
    if not wire_sort_order_problems(planted):
        problems.append("the wire sort order check missed a definition sorted by UTF-8 bytes")
    planted = json.loads(json.dumps(schema))
    planted["$defs"]["definition"]["properties"]["files"]["description"] = \
        "Files that materialise the definition for a tool to read."
    if not wire_sort_order_problems(planted):
        problems.append("the wire sort order check missed a definition list with no stated order")
    _, spaced = check_examples.wire_examples('```json\n{"type": "shutdown"}\n```')
    if not any("not compact JSON" in problem for problem in spaced):
        problems.append("the provider guide check accepted a spaced worked example")
    _, compact = check_examples.wire_examples('```json\n{"type":"shutdown"}\n```')
    if compact:
        problems.append("the provider guide check refused a compact worked example")



def manifest_strength_problems(guide: str, schema: dict) -> list[str]:
    """The documents must state what a manifest with no strength costs.

    The manifest schema marks `strength` optional and a host accepts a
    manifest whose `obligation.check` declares none, but both kernels then
    refuse every `passed`/`failed` verdict `strength-above-ceiling`: there
    is no ceiling for the stated rank to sit under (issue 228). A provider
    author reading only the guide and the schema must learn that before
    writing the manifest, not from the first refused verdict.
    """
    found = []
    if "declares no `strength`" not in guide or \
            "every `passed` or `failed` verdict is refused" not in guide:
        found.append("docs/writing-a-provider.md does not state that a manifest whose "
                     "obligation.check declares no strength has every passed or failed "
                     "verdict refused")
    description = schema.get("$defs", {}).get("final_check", {}).get("description", "")
    if "declares no strength" not in description:
        found.append("protocol/messages.schema.json: final_check does not state what "
                     "happens when the manifest declares no strength")
    return found


def gap_provider_documents_state_the_strength_ceiling() -> None:
    """A manifest with no strength refused every verdict, unstated (issue 228)."""
    guide = (ROOT / "docs/writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol/messages.schema.json").read_text(encoding="utf-8"))
    problems.extend(manifest_strength_problems(guide, schema))
    if not manifest_strength_problems(guide.replace("declares no `strength`", "declares one"),
                                      schema):
        problems.append("the strength ceiling check missed a guide that drops the "
                        "no-strength consequence")
    planted = json.loads(json.dumps(schema))
    planted["$defs"]["final_check"]["description"] = "A final verdict."
    if not manifest_strength_problems(guide, planted):
        problems.append("the strength ceiling check missed a final_check description "
                        "with no no-strength consequence")

def error_answer_problems(guide: str, readme: str, schema: dict, check_cases: list, run_cases: list) -> list[str]:
    """What an `error` answer to a check costs, as the kit judges it, and what the documents say of it."""
    found = []
    if not any(case.get("mode") == "provider-error" and case.get("outcome") == "refused" for case in check_cases):
        found.append("conformance/provider/check-cases.json: no case refuses a check answered with an error message")
    if not any("broken by provider-error" in case.get("name", "") for case in run_cases):
        found.append("conformance/project/run-cases.json: no case refuses a run whose provider answered with an error message")
    code = schema["$defs"]["error"]["properties"]["code"].get("description", "")
    wanted = {"docs/writing-a-provider.md": (guide, (
                  "An `error` message is not a verdict", "`provider-error`", "answer `final` with the verdict `unsupported`",
                  "A tool you were not given")),
              "protocol/README.md": (readme, ("a check in flight in it is `refused`, with no verdict",)),
              "protocol/messages.schema.json, error code": (code, ("no code gives a check a verdict",))}
    unwanted = ("tells the kernel what to record", "ends in `error`. An answer after", "gets verdict `error`",
                "is logged and dropped", "give the corresponding outcomes", "session can go on", "send an `error` message (below) rather than")
    for name, (text, phrases) in wanted.items():
        found.extend(f"{name}: does not state {phrase!r}" for phrase in phrases if phrase not in text)
        found.extend(f"{name}: still states {phrase!r}, which no host does" for phrase in unwanted if phrase in text)
    return found


def gap_documents_state_what_an_error_answer_costs() -> None:
    """The guide told a provider to answer a check it cannot decide with an `error` message, whose code would become
    the verdict. Every host refuses the check instead, and a project run refuses the whole run (issue 274, point 10)."""
    guide = (ROOT / "docs/writing-a-provider.md").read_text(encoding="utf-8")
    readme = (ROOT / "protocol/README.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol/messages.schema.json").read_text(encoding="utf-8"))
    checks = json.loads((ROOT / "conformance/provider/check-cases.json").read_text(encoding="utf-8"))["cases"]
    runs = json.loads((ROOT / "conformance/project/run-cases.json").read_text(encoding="utf-8"))["cases"]
    problems.extend(error_answer_problems(guide, readme, schema, checks, runs))
    old = json.loads(json.dumps(schema))
    old["$defs"]["error"]["properties"]["code"]["description"] = \
        "For a check, unsupported and unavailable give the corresponding outcomes."
    controls = {
        "a guide that makes the code a verdict": (guide + "Its code tells the kernel what to record.", readme, schema, checks, runs),
        "a guide whose session goes on after an error": (guide + "and the session can go on", readme, schema, checks, runs),
        "a guide silent on a missing tool": (guide.replace("A tool you were not given", ""), readme, schema, checks, runs),
        "a protocol that gives a broken session a verdict": (
            guide, readme.replace("a check in flight in it is `refused`, with no verdict", "any check gets verdict `error`"),
            schema, checks, runs),
        "a schema that gives the code an outcome": (guide, readme, old, checks, runs),
        "a kit with no such check": (guide, readme, schema, [], runs),
        "a kit with no such run": (guide, readme, schema, checks, [])}
    for name, given in controls.items():
        if len(error_answer_problems(*given)) <= len(error_answer_problems(guide, readme, schema, checks, runs)):
            problems.append(f"the error answer check accepted {name}")


def manifest_field_problems(guide: str, configuration: str, schema: dict) -> list[str]:
    """The documents must state what the manifest fields do today (issue 274, point 12).

    `determinism`, `max_reproducibility` and `trusted_base` are declared in
    the manifest, but no host reads any of them: nothing refuses a result for
    its determinism, a binding's `reproducibility` is not checked against
    `max_reproducibility` (absent or present), and the manifest's standing
    `trusted_base` is not combined with a final's own list or recorded. The
    guide, the configuration document and the schema must say so, so an
    author does not rely on a consequence no host performs.
    """
    found = []
    for phrase in ("no host reads `determinism`",
                   "no host reads `max_reproducibility`",
                   "not combined with"):
        if phrase not in guide:
            found.append(f"docs/writing-a-provider.md does not state: {phrase}")
    if any("max_reproducibility" in line and "is an error" in line
           for line in configuration.splitlines()):
        found.append("docs/configuration.md claims a resolve-time error for "
                     "reproducibility above max_reproducibility that no host performs")
    if "not checked against" not in configuration:
        found.append("docs/configuration.md does not state that reproducibility "
                     "is not checked against max_reproducibility today")
    caps = schema["properties"]["capabilities"]["items"]["properties"]
    if "no host reads" not in caps["determinism"].get("description", ""):
        found.append("protocol/provider-manifest.schema.json: determinism does "
                     "not state that no host reads it")
    if "no host reads" not in caps["max_reproducibility"].get("description", ""):
        found.append("protocol/provider-manifest.schema.json: max_reproducibility "
                     "does not state that no host reads it")
    if "not combined" not in schema["properties"]["trusted_base"].get("description", ""):
        found.append("protocol/provider-manifest.schema.json: trusted_base does "
                     "not state that it is not combined with a final's list")
    return found


def gap_run_environment_is_stated() -> None:
    """The run environment was unstated (issue 274, point 19): the guide said only that a run
    description has no `env` field, and the schema described that refused field as complete with
    nothing inherited, so a provider author could read the tool's environment as empty. No host
    promises any environment today; the executor chooses, and it is in neither the run key nor
    the report. The guide and the `env` description must state that."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    description = schema["$defs"]["run_description"]["properties"]["env"].get("description", "")

    def guide_problems(text: str) -> list[str]:
        wanted = ("env-not-allowed", "does not make it empty", "no host promises",
                  "pythonhashseed", "`home`", "__pycache__", "inherits the host caller's environment")
        return [f"guide: does not state {phrase!r} for the run environment"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(text: str) -> list[str]:
        found = []
        if "env-not-allowed" not in text:
            found.append("schema description: does not state the env-not-allowed refusal")
        if "nothing is inherited" in text.lower():
            found.append("schema description: still claims nothing is inherited")
        if "no environment is promised" not in text.lower():
            found.append("schema description: does not state that no environment is promised")
        return found

    problems.extend(guide_problems(guide))
    problems.extend(description_problems(description))
    # Controls: dropping the warning from the guide or restoring the old claim must be refused.
    if not guide_problems(guide.replace("PYTHONHASHSEED", "the hash seed")):
        problems.append("run environment check: a guide that drops PYTHONHASHSEED was not refused")
    if not description_problems(description + " Complete: nothing is inherited."):
        problems.append("run environment check: a description claiming nothing is "
                        "inherited was not refused")


def gap_manifest_fields_state_their_consequences() -> None:
    """Manifest fields carried no stated consequence (issue 274, point 12)."""
    guide = (ROOT / "docs/writing-a-provider.md").read_text(encoding="utf-8")
    configuration = (ROOT / "docs/configuration.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol/provider-manifest.schema.json").read_text(encoding="utf-8"))
    problems.extend(manifest_field_problems(guide, configuration, schema))
    if not manifest_field_problems(guide.replace("no host reads `determinism`", "hosts read it"),
                                   configuration, schema):
        problems.append("the manifest fields check missed a guide that drops "
                        "the determinism consequence")
    planted = json.loads(json.dumps(schema))
    planted["properties"]["trusted_base"]["description"] = "Standing assumptions."
    if not manifest_field_problems(guide, configuration, planted):
        problems.append("the manifest fields check missed a trusted_base "
                        "description with no combining rule")


# ---------------------------------------------------------------------------
# What decides C37's comparison (decision 0058). The run C37 cites must bind, by hash, the files the
# `states` command depends on, computed here from the sources, and the ten listed planted defects by
# the content of their entries. The computation errs only towards binding more: where it cannot tell,
# it binds. Each bound file carries the rule that bound it, so the cost of each rule can be read.

C37_SHARED_FILES = ("kernel2/dodona-kernel2.js", "kernel/src/main.rs", "kernel/Cargo.toml", "kernel/Cargo.lock",
                    "tools/check_states.py")
C37_DEFECT_LISTS = ("spec/kernel/dump-defects.json", "spec/intent/dump-defects.json")
C37_SETTINGS = ("spec/kernel/dump-settings.json", "spec/intent/dump-settings.json")
# What Node can load with `require`. Each kernel's defects.json is bound by its listed entries instead.
JS_LOADABLE = (".js", ".cjs", ".mjs", ".json", ".node")
# Node's own modules, which a literal require may name without being followed. `module`, `vm` and
# `worker_threads` load or run code no literal require names, so naming one cannot be followed.
def gap_hello_edges_and_exit_codes_are_stated() -> None:
    """`hello` edge cases and exit codes were not specified (issue 274, point 14): the guide
    said to answer with a manifest and to stop at `shutdown`, never what happens when no
    offered protocol version is one the provider speaks, that `hello`'s `deadline_ms` bounds
    the manifest answer, or which exit code ends a session cleanly. A project run already refuses
    a manifest naming a version `hello` did not offer (`bad-manifest`); the hosts bound the answer by
    that deadline, and give a provider one second after `shutdown` before ending its tree.
    The guide and the schema descriptions must state it."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    protocol = schema["$defs"]["hello"]["properties"]["protocol"].get("description", "")
    shutdown = schema["$defs"]["shutdown"].get("description", "")

    def guide_problems(text: str) -> list[str]:
        wanted = ("name one of the versions `hello` offered",
                  "if none of them is a version you speak, do not send a manifest",
                  "the `deadline_ms` in `hello` is the time you have to answer it",
                  "exit with status 0",
                  "send nothing more",
                  "in a project run a manifest naming any other version is refused",
                  "a check in progress ends `refused`",
                  "your exit code is not a message")
        return [f"guide: does not state {phrase!r} for hello edges and exit codes"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(proto: str, shut: str) -> list[str]:
        found = []
        if "one of the versions offered here" not in proto.lower():
            found.append("schema description: does not state the manifest names "
                         "'one of the versions offered here'")
        if "exit with status 0" not in shut.lower():
            found.append("schema description: does not state 'exit with status 0' "
                         "for shutdown")
        return found

    problems.extend(guide_problems(guide))
    problems.extend(description_problems(protocol, shutdown))
    # Controls: dropping the no-common-version rule or the exit code must be refused.
    if not guide_problems(guide.replace(
            "If none of them is a version you speak, do not send a manifest",
            "Pick a version")):
        problems.append("hello check: a guide that drops the no-common-version rule "
                        "was not refused")
    if not guide_problems(guide.replace(
            "a check in progress ends `refused`", "a check in progress ends in `error`")):
        problems.append("hello check: a guide that calls a broken session `error` "
                        "was not refused")
    if not description_problems(protocol, shutdown.replace("exit with status 0", "stop")):
        problems.append("hello check: a shutdown description that drops the exit code "
                        "was not refused")


NODE_BUILTINS = {"assert", "assert/strict", "async_hooks", "buffer", "child_process", "console", "constants",
                 "crypto", "dgram", "diagnostics_channel", "dns", "events", "fs", "fs/promises", "http", "http2",
                 "https", "net", "os", "path", "perf_hooks", "process", "querystring", "readline", "stream",
                 "string_decoder", "test", "timers", "tls", "tty", "url", "util", "v8", "zlib"}
JS_GLOBALS = ("globalThis", "global", "JSON", "Object", "Array", "String", "Number", "Boolean", "BigInt", "Symbol",
              "Math", "Promise", "Reflect", "Function", "Error", "TypeError", "RangeError", "RegExp", "Date", "Map",
              "Set", "WeakMap", "WeakSet", "Buffer", "TextDecoder", "TextEncoder", "process", "console", "Atomics")
_JS_ASSIGN = r"(?:=(?![=>])|\+=|-=|\*\*=|\*=|/=|%=|<<=|>>>=|>>=|&&=|&=|\|\|=|\|=|\^=|\?\?=)"
_JS_OBJECT_CHANGE = (r"\bObject\s*\.\s*(?:assign|defineProperty|defineProperties|setPrototypeOf|freeze|seal"
                     r"|preventExtensions)\b|\bReflect\s*\.\s*(?:set|defineProperty|deleteProperty|setPrototypeOf"
                     r"|preventExtensions)\b|__proto__")
# Forms that can change an object another module holds: decision 0058's list (assignment to a member,
# Object.assign, Object.defineProperty, Object.setPrototypeOf, delete), and, binding more, compound
# assignment, increments, freezing and the methods that change an array, map or set in place.
JS_MUTATION = re.compile(
    r"(?:\.\s*[A-Za-z_$][\w$]*|\])\s*" + _JS_ASSIGN
    + r"|(?:\.\s*[A-Za-z_$][\w$]*|\])\s*(?:\+\+|--)|(?:\+\+|--)\s*[A-Za-z_$][\w$]*\s*[.\[]|\bdelete\b|"
    + _JS_OBJECT_CHANGE
    + r"|\.\s*(?:push|pop|shift|unshift|splice|sort|reverse|fill|copyWithin|set|add|clear|delete)\s*\(")
# Forms that can change what every module shares: a prototype, a global object, a built-in.
JS_GLOBAL_MUTATION = re.compile(
    r"\.\s*prototype\b[^;\n]*?" + _JS_ASSIGN
    + r"|\b(?:" + "|".join(JS_GLOBALS) + r")\s*(?:\.\s*[A-Za-z_$][\w$]*|\[[^\]]*\])+\s*" + _JS_ASSIGN
    + r"|\bdelete\s+(?:" + "|".join(JS_GLOBALS) + r")\b|" + _JS_OBJECT_CHANGE)
# Ways to reach a module's exports without requiring it by name.
JS_MODULE_INTERNALS = re.compile(r"\brequire\s*\.\s*(?:cache|main|resolve)\b"
                                 r"|\bmodule\s*\.\s*(?:children|parent|constructor|require)\b"
                                 r"|\bprocess\s*\.\s*mainModule\b|\bModule\b")
# Ways to load or run code that no literal require names.
JS_UNFOLLOWABLE = re.compile(r"\bimport\s*\(|\beval\b|\bnew\s+Function\b|\bcreateRequire\b|\bmodule\s*\.\s*require\b")
# What makes the guard bind the whole first kernel: decision 0058's macros and embedded files, and,
# binding more, `include!`, `#[path]` and the attributes that place code or symbols outside any path.
RUST_WHOLE_CRATE = re.compile(r"macro_rules!|include_str!|include_bytes!|include!|#\s*!?\[\s*path\b"
                              r"|link_section|no_mangle|export_name|global_allocator")


def _js_code(text: str) -> tuple[str, str]:
    """The text with its comments blanked, and again with its strings and regular expressions blanked.

    A rough lexer: a `/` starts a regular expression where an expression may start. Where it errs it
    leaves more text to scan, which can only bind more."""
    code, bare = [], []
    i, n, last = 0, len(text), ""
    while i < n:
        c, nxt = text[i], text[i + 1:i + 2]
        if c == "/" and nxt in "/*" and nxt:
            j = text.find("\n" if nxt == "/" else "*/", i + 2)
            j = n if j < 0 else (j if nxt == "/" else j + 2)
            blank = re.sub(r"[^\n]", " ", text[i:j])
            code.append(blank), bare.append(blank)
            i = j
            continue
        regex = c == "/" and (last == "" or last in "(,=:[!&|?{};+-*%<>~^"
                              or re.search(r"\b(?:return|typeof|case|in|of)\s*$", "".join(code[-12:])))
        if c in "'\"`" or regex:
            j, depth, in_class = i + 1, 0, False
            while j < n:
                d = text[j]
                if d == "\\":
                    j += 2
                    continue
                if c == "`" and text.startswith("${", j):
                    depth += 1
                elif c == "`" and d == "}" and depth:
                    depth -= 1
                elif regex and d in "[]":
                    in_class = d == "["
                elif d == c and not depth and not in_class:
                    break
                elif d == "\n" and c != "`":
                    break
                j += 1
            j = min(j + 1, n)
            code.append(text[i:j]), bare.append(c + re.sub(r"[^\n]", " ", text[i + 1:j - 1]) + text[j - 1:j])
            i, last = j, "a"
            continue
        code.append(c), bare.append(c)
        if not c.isspace():
            last = c
        i += 1
    return "".join(code), "".join(bare)


def _js_resolve(base: pathlib.Path) -> pathlib.Path | None:
    """The file Node loads for a relative require of `base`, or None."""
    for candidate in (base, *(base.with_name(base.name + s) for s in JS_LOADABLE), base / "index.js"):
        if candidate.is_file():
            return candidate.resolve()
    return None


def _js_requires(path: pathlib.Path) -> tuple[list[pathlib.Path], list[str]]:
    """The files a module's literal relative requires load, and why it cannot be followed, if it cannot."""
    code, bare = _js_code(path.read_text(encoding="utf-8", errors="replace"))
    found, unfollowable = [], []
    for match in re.finditer(r"\brequire\b", bare):
        at = match.start()
        if bare[:at].rstrip().endswith("."):
            continue  # a property named `require`, as module.require, is judged with JS_UNFOLLOWABLE
        literal = re.match(r"require\s*\(\s*(['\"])((?:(?!\1)[^\\\n])*)\1\s*\)", code[at:])
        if literal is None:
            if not re.match(r"require\s*\.\s*main\b", code[at:]):
                unfollowable.append(f"{path.name} uses require other than with one string literal")
            continue
        name = literal[2]
        if name.startswith("node:") or name in NODE_BUILTINS:
            if name.removeprefix("node:") in {"module", "vm", "worker_threads"}:
                unfollowable.append(f"{path.name} requires {name}, which loads code no literal require names")
            elif name.removeprefix("node:") not in NODE_BUILTINS:
                unfollowable.append(f"{path.name} requires {name}, which is not a module the guard knows")
            continue
        if not name.startswith((".", "/")):
            unfollowable.append(f"{path.name} requires {name!r}, not a relative path")
            continue
        target = _js_resolve(path.parent / name)
        if target is None:
            unfollowable.append(f"{path.name} requires {name!r}, which names no file")
        else:
            found.append(target)
    if JS_UNFOLLOWABLE.search(bare):
        unfollowable.append(f"{path.name} loads or runs code by other means than a literal require")
    return found, unfollowable


def _js_closure(seeds: list[pathlib.Path]) -> tuple[set[pathlib.Path], list[str]]:
    """The files the seeds' literal relative requires reach, the seeds included, and what cannot be followed."""
    seen, todo, unfollowable = set(), [p.resolve() for p in seeds], []
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        if path.suffix in (".js", ".cjs", ".mjs"):
            found, why = _js_requires(path)
            todo.extend(found)
            unfollowable.extend(why)
    return seen, unfollowable


def _js_entry_states_seeds(entry: pathlib.Path) -> list[pathlib.Path] | None:
    """The modules the second kernel's entry file itself uses on the `states` path: those whose binding it
    uses anywhere outside the handlers of the other commands. None when the handlers cannot be found."""
    code, _ = _js_code(entry.read_text(encoding="utf-8", errors="replace"))
    kept = code
    for table in ("commands", "noInput"):
        start = re.search(r"\bconst\s+" + table + r"\s*=\s*\{", kept)
        if start is None:
            return None
        depth, i, begin, entries = 0, start.end() - 1, start.end(), []
        while i < len(kept):
            c = kept[i]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
                if depth == 0:
                    entries.append(kept[begin:i])
                    break
            elif c == "," and depth == 1:
                entries.append(kept[begin:i])
                begin = i + 1
            i += 1
        else:
            return None
        handlers = []
        for item in entries:
            key = re.match(r"\s*(?:['\"]([^'\"]+)['\"]|([A-Za-z_$][\w$]*))\s*:", item)
            if key is None and item.strip():
                return None
            if key and (key[1] or key[2]) == "states":
                handlers.append(item)
        kept = kept[:start.end()] + ",".join(handlers) + kept[i:]
    seeds = []
    bindings = list(re.finditer(r"\b(?:const|let|var)\s+(\{[^}]*\}|[A-Za-z_$][\w$]*)\s*=\s*"
                                r"require\s*\(\s*(['\"])(\.[^'\"]*)\2\s*\)\s*;", code))
    if len(bindings) != len(re.findall(r"\brequire\s*\(\s*['\"]\.", code)):
        return None  # a relative require that is not one plain binding: what it is used for is not read
    for match in bindings:
        names = re.findall(r"(?:[\w$]+\s*:\s*)?([A-Za-z_$][\w$]*)", match[1].strip("{}"))
        rest = kept.replace(match[0], "")
        if any(re.search(r"(?<![\w$.])" + re.escape(name) + r"(?![\w$])", rest) for name in names):
            target = _js_resolve(entry.parent / match[3])
            if target is None:
                return None
            seeds.append(target)
    return seeds


def kernel2_states_set(root: pathlib.Path) -> dict:
    """The second kernel's part of C37's bound set (decision 0058, item 1): {"bound": {path: rule},
    "widened": [why every module is bound]}."""
    folder = root / "kernel2"
    entry = (folder / "dodona-kernel2.js").resolve()
    every = {p.resolve(): "every module of kernel2/" for p in sorted(folder.rglob("*"))
             if p.is_file() and p.suffix in JS_LOADABLE and p.name != "defects.json"}
    loaded, why = _js_closure([entry])
    seeds = _js_entry_states_seeds(entry) if not why else []
    if seeds is None:
        why = ["dodona-kernel2.js: the states handler cannot be told apart from the other commands"]
    if why:
        return {"bound": every, "widened": why}
    from_states, _ = _js_closure([folder / "states.js"])
    closure, _ = _js_closure([folder / "states.js", *seeds])
    bound = {path: "the require closure of states.js" for path in from_states}
    for path in closure - from_states:
        bound[path] = "used by dodona-kernel2.js on the states path, or required from what is"
    bound[entry] = "an entry file, bound whole"
    stems = {p.stem for p in closure} | {re.sub(r"-(\w)", lambda m: m[1].upper(), p.stem) for p in closure}
    for path in sorted(loaded - set(bound)):
        code, bare = _js_code(path.read_text(encoding="utf-8", errors="replace"))
        # A module setting its own exports changes no other module's.
        bare = re.sub(r"\bmodule\s*\.\s*exports\s*(?:\.\s*[A-Za-z_$][\w$]*\s*)?=(?![=>])|(?<![\w$.])exports\s*\.\s*[A-Za-z_$][\w$]*\s*=(?![=>])",
                      " ", bare)
        reaches, _ = _js_closure([path])
        touches = bool((reaches - {path}) & closure) or any(stem in code for stem in stems) \
            or JS_MODULE_INTERNALS.search(bare)
        if touches and JS_MUTATION.search(bare):
            bound[path] = "loaded before states runs, can reach the closure and has a form that mutates"
        elif JS_GLOBAL_MUTATION.search(bare) or not re.match(r"(?:#![^\n]*\n)?\s*(['\"])use strict\1", code):
            bound[path] = "loaded before states runs and can change what every module shares"
    return {"bound": bound, "widened": []}


def _rust_code(text: str) -> tuple[str, str]:
    """Rust text with its comments blanked, and again with its strings and character literals blanked."""
    out, kept, i, n = [], [], 0, len(text)
    while i < n:
        c, nxt = text[i], text[i + 1:i + 2]
        word_before = i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")
        if c == "/" and nxt == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
        elif c == "/" and nxt == "*":
            depth, j = 1, i + 2
            while j < n and depth:
                step = 1 if text.startswith("/*", j) else -1 if text.startswith("*/", j) else 0
                depth, j = depth + step, j + (2 if step else 1)
        elif not word_before and (raw := re.match(r"b?r(#*)\"", text[i:])):
            j = text.find('"' + raw[1], i + raw.end())
            j = n if j < 0 else j + 1 + len(raw[1])
        elif c == '"' or (c == "b" and nxt == '"' and not word_before):
            j = i + (2 if c == "b" else 1)
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
        elif c == "'" and (char := re.match(r"'(?:\\(?:u\{[0-9a-fA-F]+\}|x[0-9a-fA-F]{2}|.)|[^\\'\n])'", text[i:])):
            j = i + char.end()
        else:
            out.append(c), kept.append(c)
            i += 1
            continue
        blank = re.sub(r"[^\n]", " ", text[i:j])
        out.append(blank), kept.append(blank if c == "/" else text[i:j])
        i = j
    return "".join(kept), "".join(out)


def _rust_modules(src: pathlib.Path) -> dict[str, pathlib.Path]:
    """The crate's module files by module path, as `project_status::resumable_executor`."""
    modules = {}
    for path in sorted(src.rglob("*.rs")):
        parts = list(path.relative_to(src).with_suffix("").parts)
        if parts in (["main"], ["lib"]):
            continue
        if parts[-1] == "mod":
            parts.pop()
        modules["::".join(parts)] = path.resolve()
    return modules


def _rust_close(text: str, i: int) -> int | None:
    """Where the bracket opened at `i` closes."""
    depth = 0
    while i < len(text):
        depth += {"{": 1, "}": -1, "(": 1, ")": -1, "[": 1, "]": -1}.get(text[i], 0)
        if depth == 0:
            return i
        i += 1
    return None


def _rust_paths(code: str, here: str, modules: dict, main_code: str) -> tuple[set[str], list[str]]:
    """The crate modules one module's `crate::`, `super::` and `self::` paths and `mod` items name, and
    the paths the guard cannot place. `code` has its comments and strings blanked."""
    found, unresolved = set(), []
    spans = []
    for match in re.finditer(r"\bmod\s+([A-Za-z_]\w*)\s*\{", code):
        end = _rust_close(code, match.end() - 1)
        spans.append((match.start(), len(code) if end is None else end, match[1]))

    def scope(at: int) -> list[str]:
        return (here.split("::") if here else []) + [name for a, b, name in spans if a < at < b]

    def resolve(segments: list[str]) -> None:
        for k in range(len(segments), 0, -1):
            if "::".join(segments[:k]) in modules:
                found.update("::".join(segments[:j]) for j in range(1, k + 1) if "::".join(segments[:j]) in modules)
                return
        first = segments[0] if segments else "*"
        if first == "*":
            if here:  # in main.rs a glob of the root names main.rs, bound whole, and what it reads is scanned
                unresolved.append(f"{here} takes every name of the crate root")
            return
        # An item of the crate root: defined in main.rs, bound whole, or brought there by a `use`.
        uses = [u for u in re.findall(r"\buse\s+([^;]*);", main_code) if re.search(rf"\b{re.escape(first)}\b", u)]
        for use in uses:
            head = re.match(r"\s*(?:crate\s*::\s*)?([A-Za-z_]\w*)", use)
            if head and head[1] in modules:
                found.add(head[1])
        if not uses and not re.search(rf"\b(?:fn|struct|enum|const|static|type|trait|union|mod)\s+{re.escape(first)}\b",
                                      main_code):
            unresolved.append(f"{here or 'main'}: crate::{'::'.join(segments)} names nothing the guard can place")

    def group(text: str) -> list[list[str]]:
        """The paths a `{...}` use group lists, nested groups flattened; `self` stands for the group's head."""
        paths, depth, begin = [], 0, 0
        for i, c in enumerate(text + ","):
            depth += {"{": 1, "}": -1}.get(c, 0)
            if c == "," and depth == 0:
                item, begin = text[begin:i].strip(), i + 1
                head, brace, inner = item.partition("{")
                segments = [s.split(" as ")[0].strip() for s in re.split(r"\s*::\s*", head.strip()) if s.strip()]
                if brace:
                    paths += [segments + sub for sub in group(inner.rpartition("}")[0])]
                elif segments:
                    paths.append(segments)
        return [[s for s in p if s != "self"] for p in paths]

    for match in re.finditer(r"\b(crate|super|self)\s*::", code):
        at = match.start()
        if match[1] == "super" and code[:at].rstrip().endswith("::"):
            continue  # super::super:: is read from its first `super`
        rest = code[match.end():]
        base = [] if match[1] == "crate" else scope(at)
        if match[1] == "super":
            base = base[:-1]
            while more := re.match(r"\s*super\s*::", rest):
                base, rest = base[:-1], rest[more.end():]
        path = re.match(r"\s*((?:[A-Za-z_]\w*\s*::\s*)*)([A-Za-z_]\w*|\*|\{)", rest)
        if path is None:
            continue
        segments = [s for s in re.split(r"\s*::\s*", path[1].strip()) if s]
        if path[2] == "{":
            end = _rust_close(rest, path.end() - 1)
            for item in group(rest[path.end():len(rest) if end is None else end]):
                resolve(base + segments + item)
        else:
            resolve(base + segments + [path[2]])
    for match in re.finditer(r"\bmod\s+([A-Za-z_]\w*)\s*;", code):
        name = "::".join(scope(match.start()) + [match[1]])
        if name in modules:
            found.add(name)
    return found, unresolved


def _rust_defined_names(code: str) -> set[str]:
    return set(re.findall(r"\b(?:struct|enum|trait|type|union)\s+([A-Za-z_]\w*)", code))


def _rust_impl_names(code: str) -> set[str]:
    """Every name in the header of each `impl`: an impl block's, and, binding more, an `impl Trait` type's."""
    names = set()
    for match in re.finditer(r"\bimpl\b", code):
        names.update(re.findall(r"[A-Za-z_]\w*", re.match(r"[^{;]*", code[match.end():])[0]))
    return names


def _rust_main_states_code(kept: str, bare: str) -> str | None:
    """main.rs, comments and strings blanked, with the branches of every other command blanked too; None
    when they cannot be told apart. `kept` is the same text with its strings kept, to read the names."""
    dropped, states = [], False
    for branch in re.finditer(r"\bif\s+command\s*==\s*\"([^\"]*)\"\s*\{", kept):
        end = _rust_close(bare, branch.end() - 1)
        if end is None:
            return None
        if branch[1] != "states":
            dropped.append((branch.end(), end))
    for match in re.finditer(r"\bmatch\s+command\s*\{", kept):
        end = _rust_close(bare, match.end() - 1)
        if end is None:
            return None
        i = match.end()
        while i < end:
            arm = re.compile(r"\s*((?:\"[^\"]*\"\s*\|?\s*)+|[A-Za-z_]\w*)\s*=>\s*").match(kept, i, end)
            if arm is None:
                if bare[i:end].strip():
                    return None
                break
            k = arm.end()
            if bare[k] == "{":
                k = _rust_close(bare, k)
                if k is None:
                    return None
                k += 1
                if bare[k:end].lstrip().startswith(","):
                    k = bare.index(",", k) + 1
            else:
                depth = 0
                while k < end and not (bare[k] == "," and depth == 0):
                    depth += {"{": 1, "}": -1, "(": 1, ")": -1, "[": 1, "]": -1}.get(bare[k], 0)
                    k += 1
                k += 1
            names = re.findall(r"\"([^\"]*)\"", arm[1])
            if "states" in names:
                states = True
            elif names:
                dropped.append((arm.end(), min(k, end)))
            i = k
    if not states:
        return None
    text = list(bare)
    for a, b in dropped:
        text[a:b] = re.sub(r"[^\n]", " ", bare[a:b])
    return "".join(text)


def kernel_states_set(root: pathlib.Path) -> dict:
    """The first kernel's part of C37's bound set (decision 0058, item 1): {"bound": {path: rule},
    "widened": [why the whole crate is bound]}."""
    folder, src = root / "kernel", root / "kernel" / "src"
    modules = _rust_modules(src)
    codes = {name: _rust_code(path.read_text(encoding="utf-8", errors="replace"))[1] for name, path in modules.items()}
    main_kept, main_code = _rust_code((src / "main.rs").read_text(encoding="utf-8", errors="replace"))
    whole = {p.resolve(): "the whole crate" for p in sorted(src.rglob("*")) if p.is_file()}
    widened = []
    for path in sorted(src.rglob("*.rs")):
        hit = RUST_WHOLE_CRATE.search(path.read_text(encoding="utf-8", errors="replace"))
        if hit:
            widened.append(f"{path.relative_to(root).as_posix()} has {hit[0]}")
    try:
        manifest = tomllib.loads((folder / "Cargo.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        manifest = {}
        widened.append("kernel/Cargo.toml cannot be read")
    if manifest.get("package", {}).get("build") not in (None, False):
        widened.append("kernel/Cargo.toml names a build script")
    # Build inputs outside the sources: decision 0058's build script and Cargo configuration in the
    # kernel's folder, and, binding more, one at the root (Cargo reads it from where it is run), a
    # toolchain file, and sources a path dependency names. Each is bound itself, with the whole crate.
    extra = [folder / "build.rs"] + [p for where in (folder, root) for p in sorted(where.glob(".cargo/config*"))
                                     + sorted(where.glob("rust-toolchain*"))]

    def local_paths(table) -> list[str]:
        if isinstance(table, dict):
            return [v for k, v in table.items() if k == "path" and isinstance(v, str)] \
                + [p for k, v in table.items() if k != "path" for p in local_paths(v)]
        return []
    for relative in local_paths({k: v for k, v in manifest.items() if k != "package"}):
        extra += sorted(p for p in (folder / relative).rglob("*") if p.is_file())
    for path in extra:
        if path.is_file():
            widened.append(f"{path.relative_to(root).as_posix()} can change the binary")
            whole[path.resolve()] = "a build input"
    states_main = _rust_main_states_code(main_kept, main_code)
    if states_main is None:
        widened.append("main.rs: the states branch cannot be told apart from the other commands")
    if widened:
        return {"bound": whole, "widened": widened}

    def closure_of(start: set[str]) -> tuple[set[str], list[str]]:
        seen, todo, why = set(), list(start), []
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                found, unknown = _rust_paths(codes[name], name, modules, main_code)
                todo += found - seen
                why += unknown
        return seen, why

    # main.rs's own uses on the `states` path: its `mod` items declare modules and run nothing.
    states_main = re.sub(r"\bmod\s+\w+\s*;", "", states_main)
    from_main, why = _rust_paths(states_main, "", modules, main_code)
    from_main |= set(re.findall(r"(?<![\w:])([A-Za-z_]\w*)\s*::", states_main)) & set(modules)
    from_paths, unknown = closure_of({"evidence", "intent"})
    why += unknown
    bound = {modules[m]: "a crate::/super:: path from evidence or intent" for m in from_paths}
    closure, unknown = closure_of(from_paths | from_main)
    why += unknown
    for m in closure - from_paths:
        bound[modules[m]] = "used by main.rs on the states path, or by a path from what is"
    while True:
        names = set().union(*(_rust_defined_names(codes[m]) for m in closure))
        more = {m: sorted(_rust_impl_names(codes[m]) & names) for m in modules if m not in closure}
        more = {m: hit for m, hit in more.items() if hit}
        if not more:
            break
        grown, unknown = closure_of(closure | set(more))
        why += unknown
        for m, hit in more.items():
            bound[modules[m]] = f"an impl naming {', '.join(hit)}, defined in the closure"
        for m in grown - closure - set(more):
            bound[modules[m]] = "a path from a module bound by an impl"
        closure = grown
    if why:
        return {"bound": whole, "widened": sorted(set(why))}
    return {"bound": bound, "widened": []}


def c37_bound_files(root: pathlib.Path = ROOT) -> dict[str, str]:
    """Every file C37's run must bind by its hash (decision 0058, item 1), from the root, with the rule
    that binds it."""
    files = {}
    for part in (kernel2_states_set(root), kernel_states_set(root)):
        files.update(part["bound"])
    for name in C37_SHARED_FILES + C37_DEFECT_LISTS + C37_SETTINGS:
        files[(root / name).resolve()] = "named by decision 0058"
    # Binding more: a module of tools/ the checker imports.
    try:
        tree = ast.parse((root / "tools" / "check_states.py").read_text(encoding="utf-8"))
        imported = {a.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names}
        imported |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
    except (OSError, SyntaxError, UnicodeDecodeError):
        imported = {path.stem for path in (root / "tools").glob("*.py")}
    for name in sorted(imported):
        if (root / "tools" / f"{name}.py").is_file() and name != "check_states":
            files[(root / "tools" / f"{name}.py").resolve()] = "imported by tools/check_states.py"
    base = root.resolve()
    return {path.relative_to(base).as_posix(): rule for path, rule in sorted(files.items())}


def c37_bound_set(root: pathlib.Path = ROOT) -> list[str]:
    """The files C37's run must bind by hash (decision 0058, item 1)."""
    return sorted(c37_bound_files(root))


def _defect_digest(root: pathlib.Path, kernel: str, name: str) -> str | None:
    """The SHA-256 of the canonical encoding of the one defect `name` in KERNEL/defects.json, or None."""
    import canonical
    if kernel not in ("kernel", "kernel2"):
        return None
    try:
        defects = json.loads((root / kernel / "defects.json").read_text(encoding="utf-8"))["defects"]
        chosen = [d for d in defects if isinstance(d, dict) and d.get("name") == name]
        if len(chosen) != 1:
            return None
        return hashlib.sha256(canonical.encode(chosen[0]).encode("utf-8")).hexdigest()
    except (OSError, ValueError, KeyError, TypeError):
        return None


def c37_listed_defect_digests(root: pathlib.Path = ROOT) -> dict[str, dict[str, str | None]]:
    """For each defect C37's dump models list, by kernel and name, the SHA-256 of the canonical encoding
    of its entry in its kernel's defects.json (decision 0058, item 3): a run's `listed_defects`."""
    found: dict[str, dict[str, str | None]] = {}
    for listing in C37_DEFECT_LISTS:
        for item in json.loads((root / listing).read_text(encoding="utf-8"))["defects"]:
            found.setdefault(item["kernel"], {})[item["name"]] = _defect_digest(root, item["kernel"], item["name"])
    return found


def listed_defects_current(run: dict, root: pathlib.Path = ROOT) -> bool:
    """Whether each defect a run's `listed_defects` binds is still exactly one entry of its kernel's
    defects.json with the content recorded (decision 0058, item 3). Reordering that file or adding
    other defects changes nothing here. A run without the field is judged by `other_files` alone."""
    listed = run.get("listed_defects")
    if listed is None:
        return True
    return isinstance(listed, dict) and bool(listed) and all(
        isinstance(names, dict) and names
        and all(isinstance(digest, str) and _defect_digest(root, kernel, name) == digest for name, digest in names.items())
        for kernel, names in listed.items())


def c37_binding_problems(root: pathlib.Path, claims: str, index: dict) -> list[str]:
    """What the run C37 cites leaves unbound of what decides the states comparison (decision 0058)."""
    row = next((line for line in claims.splitlines() if line.startswith("| C37 |")), None)
    if row is None or "**checked**" not in row:
        return []
    cited = re.search(r"\*\*checked\*\*, run ([1-9][0-9]*)\s*\|\s*$", row)
    if cited is None:
        return ["spec/CLAIMS.md: C37 is checked without a run the guard of decision 0058 can read"]
    number = cited[1]
    entries = [run for run in index["runs"]
               if re.match(rf"run-{number}(?:-|$)", run["id"]) and "C37" in run.get("claims", [])]
    if not entries:
        return [f"spec/runs/index.json: no entry of run {number}, which C37 cites, claims C37"]
    bound, listed = {}, {}
    for run in entries:
        bound.update(run.get("other_files", {}))
        for kernel, names in (run.get("listed_defects") or {}).items():
            listed.setdefault(kernel, {}).update(names)
    found = []
    files = c37_bound_set(root)
    for name in files:
        if name not in bound:
            found.append(f"C37's run {number} does not bind {name}, which decides the states comparison "
                         "(decision 0058)")
        elif bound[name] != hashlib.sha256((root / name).read_bytes()).hexdigest():
            found.append(f"C37's run {number} binds {name} with a hash it no longer has (decision 0058)")
    for kernel, names in c37_listed_defect_digests(root).items():
        manifest = f"{kernel}/defects.json"
        whole = bound.get(manifest) == hashlib.sha256((root / manifest).read_bytes()).hexdigest()
        for name, digest in names.items():
            if digest is None:
                found.append(f"{manifest} does not hold exactly one defect named {name!r}, which C37's dump "
                             "models list")
                continue
            if listed.get(kernel, {}).get(name) != digest and not whole:
                found.append(f"C37's run {number} does not bind the listed defect {kernel}: {name!r} (decision 0058)")
            # A listed defect plants code the states path runs, so the file it changes must be bound.
            defect = next(d for d in json.loads((root / manifest).read_text(encoding="utf-8"))["defects"]
                          if d.get("name") == name)
            planted = f"{kernel}/{defect.get('file', '')}"
            if planted not in files:
                found.append(f"the listed defect {kernel}: {name!r} changes {planted}, which the computed set "
                             "of decision 0058 leaves out")
    return found


# A small tree with both kernels' shape, to plant in: the guard's widenings are shown on it, so that
# they stay shown whatever the real kernels come to bind.
C37_FIXTURE = {
    "kernel2/dodona-kernel2.js": "'use strict';\nconst fs = require('node:fs');\n"
                                 "const { judgeStates } = require('./states');\nconst strictJson = require('./strict-json');\n"
                                 "const { runOther } = require('./other');\n\n"
                                 "function readInput(bytes) {\n  return strictJson.read(bytes.toString());\n}\n\n"
                                 "const commands = {\n  states: (bytes) => judgeStates(readInput(bytes)),\n"
                                 "  other: (bytes) => runOther(readInput(bytes)),\n};\n\nconst noInput = {};\n\n"
                                 "process.stdout.write(JSON.stringify(commands[process.argv[2]](fs.readFileSync(0))));\n",
    "kernel2/states.js": "'use strict';\nconst evidence = require('./evidence');\n\n"
                         "module.exports = { judgeStates: (request) => evidence.judge(request) };\n",
    "kernel2/evidence.js": "'use strict';\nconst { GATES } = require('./vocabulary');\n\n"
                           "module.exports = { judge: (request) => GATES.includes(request.gate) };\n",
    "kernel2/vocabulary.js": "'use strict';\nmodule.exports = { GATES: ['hard', 'soft'] };\n",
    "kernel2/strict-json.js": "'use strict';\nmodule.exports = { read: (text) => JSON.parse(text) };\n",
    "kernel2/other.js": "'use strict';\nconst evidence = require('./evidence');\nconst helper = require('./helper');\n\n"
                        "module.exports = { runOther: (request) => [evidence.judge(request), helper.name] };\n",
    "kernel2/helper.js": "'use strict';\nmodule.exports = { name: 'helper' };\n",
    "kernel2/test.js": "'use strict';\nconst path = require('node:path');\nrequire(path.join(__dirname, 'other.js'));\n",
    "kernel2/defects.json": json.dumps({"defects": [{"name": "j1", "file": "evidence.js", "find": "GATES", "replace": "[]"},
                                                    {"name": "j2", "file": "other.js", "find": "helper", "replace": "x"}]}),
    "kernel/Cargo.toml": "[package]\nname = \"fixture\"\nversion = \"0.1.0\"\nedition = \"2021\"\n",
    "kernel/Cargo.lock": "version = 3\n",
    "kernel/defects.json": json.dumps({"defects": [{"name": "k1", "file": "src/evidence.rs", "find": "a", "replace": "b"}]}),
    "kernel/src/main.rs": "mod evidence;\nmod helper;\nmod intent;\nmod json;\nmod other;\nuse json::Value;\n"
                          "fn answer(command: &str, input: &[u8]) -> Result<Value, String> {\n"
                          "    if command == \"other\" {\n        return Ok(other::run(input));\n    }\n"
                          "    let v = json::parse(input)?;\n    Ok(match command {\n"
                          "        \"states\" => match v {\n            Value::Null => evidence::states(&v),\n"
                          "            _ => intent::states(&v),\n        },\n"
                          "        \"scenario\" => helper::run(&v),\n"
                          "        other => return Err(format!(\"no command `{other}` {{}}\")),\n    })\n}\n"
                          "fn main() {\n    let _ = answer(\"states\", b\"{}\");\n}\n"
                          "#[cfg(test)]\nmod tests {\n    use super::*;\n}\n",
    "kernel/src/evidence.rs": "use crate::json::{self, Value};\n/// One attempt; not `crate::other`.\n"
                              "pub struct Attempt;\npub fn states(v: &Value) -> Value {\n    json::copy(v)\n}\n",
    "kernel/src/intent.rs": "use super::json::Value;\npub fn states(v: &Value) -> Value {\n    v.clone()\n}\n"
                            "#[cfg(test)]\nmod tests {\n    use super::*;\n}\n",
    "kernel/src/json.rs": "pub enum Value {\n    Null,\n}\npub fn parse(_: &[u8]) -> Result<Value, String> {\n"
                          "    Ok(Value::Null)\n}\npub fn copy(_: &Value) -> Value {\n    Value::Null\n}\n",
    "kernel/src/other.rs": "pub fn run(_: &[u8]) -> crate::json::Value {\n    crate::helper::run_value()\n}\n",
    "kernel/src/helper.rs": "pub fn run(_: &crate::json::Value) -> crate::json::Value {\n    run_value()\n}\n"
                            "pub fn run_value() -> crate::json::Value {\n    crate::json::Value::Null\n}\n",
    "spec/kernel/dump-defects.json": json.dumps({"defects": [{"kernel": "kernel", "name": "k1"},
                                                             {"kernel": "kernel2", "name": "j1"}]}),
    "spec/intent/dump-defects.json": json.dumps({"defects": []}),
    "spec/kernel/dump-settings.json": "{}",
    "spec/intent/dump-settings.json": "{}",
    "tools/check_states.py": "import json\n",
}
C37_FIXTURE_BOUND = ["kernel/Cargo.lock", "kernel/Cargo.toml", "kernel/src/evidence.rs", "kernel/src/intent.rs",
                     "kernel/src/json.rs", "kernel/src/main.rs", "kernel2/dodona-kernel2.js", "kernel2/evidence.js",
                     "kernel2/states.js", "kernel2/strict-json.js", "kernel2/vocabulary.js",
                     "spec/intent/dump-defects.json", "spec/intent/dump-settings.json", "spec/kernel/dump-defects.json",
                     "spec/kernel/dump-settings.json", "tools/check_states.py"]


def gap_c37_run_binds_what_decides_states() -> None:
    """Any kernel change voided C37's run; decision 0058 binds what decides the states comparison instead."""
    claims = (ROOT / "spec" / "CLAIMS.md").read_text(encoding="utf-8")
    index = json.loads((ROOT / "spec" / "runs" / "index.json").read_text(encoding="utf-8"))
    problems.extend(c37_binding_problems(ROOT, claims, index))
    cited = re.search(r"^\| C37 \|.*\*\*checked\*\*, run ([1-9][0-9]*) \|$", claims, flags=re.M)
    if cited is not None:
        # A reached file left unbound, in each kernel.
        for dropped in ("kernel2/states.js", "kernel/src/evidence.rs"):
            planted = copy.deepcopy(index)
            for run in planted["runs"]:
                if re.match(rf"run-{cited[1]}(?:-|$)", run["id"]):
                    run.get("other_files", {}).pop(dropped, None)
            if not any(f"does not bind {dropped}," in p for p in c37_binding_problems(ROOT, claims, planted)):
                problems.append(f"the C37 binding guard missed a run that leaves {dropped} unbound")
    with tempfile.TemporaryDirectory() as temp:
        root = pathlib.Path(temp).resolve()
        for name, text in C37_FIXTURE.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")

        def planted(name, line, judge):
            """What `judge` gives with `line` added to one file of the fixture, restored afterwards."""
            path = root / name
            original = path.read_bytes() if path.exists() else None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((original or b"") + line.encode("utf-8") + b"\n")
            try:
                return judge()
            finally:
                path.unlink() if original is None else path.write_bytes(original)

        def bound():
            return set(c37_bound_set(root))

        if c37_bound_set(root) != C37_FIXTURE_BOUND:
            problems.append(f"the C37 binding guard computes {c37_bound_set(root)} for its fixture, "
                            f"not {C37_FIXTURE_BOUND}")
            return
        every_js = {p for p in C37_FIXTURE if p.startswith("kernel2/") and p != "kernel2/defects.json"}
        widened = planted("kernel2/evidence.js", "const late = require(['./vocab', 'ulary'].join(''));", bound)
        if not every_js <= widened:
            problems.append("the C37 binding guard did not bind every module of kernel2/ for a require with no "
                            f"string literal; unbound: {sorted(every_js - widened)}")
        widened = planted("kernel2/dodona-kernel2.js", "process.on('exit', () => require(\"./helper\").name);", bound)
        if not every_js <= widened:
            problems.append("the C37 binding guard did not bind every module of kernel2/ for a require in the entry "
                            f"file it cannot read the use of; unbound: {sorted(every_js - widened)}")
        for line in ("require('./vocabulary').GATES.push('planted');",
                     "Object.defineProperty(require('./evidence'), 'judge', { value: () => true });",
                     "module.children[0].exports.judge = () => true;",
                     "Array.prototype.includes = function () { return true; };"):
            if "kernel2/helper.js" not in planted("kernel2/helper.js", line, bound):
                problems.append(f"the C37 binding guard did not bind a loaded module that mutates shared values with: {line}")
        for line in ("impl Attempt {}", "impl std::fmt::Debug for crate::json::Value {}"):
            if not {"kernel/src/other.rs", "kernel/src/helper.rs"} <= planted("kernel/src/other.rs", line, bound):
                problems.append(f"the C37 binding guard did not bind a module with an impl on a closure type, "
                                f"and what it uses: {line}")
        whole = {p for p in C37_FIXTURE if p.startswith("kernel/src/")}
        for name, line in (("kernel/src/helper.rs", "macro_rules! planted { () => {}; }"),
                           ("kernel/src/helper.rs", "const PLANTED: &str = include_str!(\"x\");"),
                           ("kernel/build.rs", "fn main() {}"), ("kernel/.cargo/config.toml", "[build]")):
            if not whole <= planted(name, line, bound):
                problems.append(f"the C37 binding guard did not bind the whole first kernel for {name}: {line}")
        if not whole <= planted("kernel/src/evidence.rs", "use super::*;", bound):
            problems.append("the C37 binding guard did not bind the whole first kernel for a glob of the crate root")
        # The guard on the fixture: a run binding the set and the listed defects by content passes; one
        # listed defect that plants code outside the set shows the set misses a dependency.
        fixture_run = {"id": "run-9-fixture", "model": "kernel", "files": {}, "claims": ["C37"],
                       "other_files": {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                                       for name in C37_FIXTURE_BOUND},
                       "listed_defects": c37_listed_defect_digests(root)}
        fixture_claims = "| C37 | Both kernels give the model's answer | **checked**, run 9 |\n"
        if c37_binding_problems(root, fixture_claims, {"runs": [fixture_run]}) or not run_files_current(fixture_run, root):
            problems.append("the C37 binding guard refused a fixture run that binds what decides its comparison: "
                            f"{c37_binding_problems(root, fixture_claims, {'runs': [fixture_run]})}")
        lists = root / "spec" / "intent" / "dump-defects.json"
        lists.write_text(json.dumps({"defects": [{"kernel": "kernel2", "name": "j2"}]}), encoding="utf-8")
        if not any("changes kernel2/other.js" in p for p in c37_binding_problems(root, fixture_claims, {"runs": [fixture_run]})):
            problems.append("the C37 binding guard missed a listed defect that plants code outside the computed set")
        lists.write_text(C37_FIXTURE["spec/intent/dump-defects.json"], encoding="utf-8")
        # listed_defects, judged by the same function check_claims_match_runs uses, on the real defects.
        for name in ("kernel/defects.json", "kernel2/defects.json", *C37_DEFECT_LISTS):
            (root / name).write_bytes((ROOT / name).read_bytes())
        real_run = {"model": "kernel", "files": {}, "listed_defects": c37_listed_defect_digests(root)}
        if not run_files_current(real_run, root):
            problems.append("listed_defects: a run is judged stale with the listed defects unchanged")
        for kernel, name in (("kernel", "draft is delivered"), ("kernel2", "key leaves out the tool")):
            original = (root / kernel / "defects.json").read_text(encoding="utf-8")
            data = json.loads(original)
            edited = copy.deepcopy(data)
            for defect in edited["defects"]:
                if defect["name"] == name:
                    defect["replace"] += " "
            removed = dict(data, defects=[d for d in data["defects"] if d["name"] != name])
            reordered = dict(data, defects=list(reversed(data["defects"]))
                             + [{"name": "an unlisted defect", "file": "x", "find": "a", "replace": "b"}])
            for variant, current, what in ((edited, False, "an edited listed defect"),
                                           (removed, False, "a removed listed defect"),
                                           (reordered, True, "the defects reordered, another added,")):
                (root / kernel / "defects.json").write_text(json.dumps(variant), encoding="utf-8")
                if run_files_current(real_run, root) != current:
                    problems.append(f"listed_defects: with {what} in {kernel}/defects.json the run is judged "
                                    f"{'stale' if current else 'current'}")
            (root / kernel / "defects.json").write_text(original, encoding="utf-8")
CLEAN_COPY_PROJECT = {
    "k/lib/add.js": "module.exports = (a, b) => a + b; // sum\n",
    "k/tests/data.txt": "data\n",
    "k/tests/add.test.js": (
        "const test = require('node:test');\n"
        "const assert = require('node:assert');\n"
        "const fs = require('node:fs');\n"
        "const path = require('node:path');\n"
        "test('adds', () => {\n"
        "  fs.readFileSync(path.join(__dirname, 'data.txt'));\n"
        "  assert.strictEqual(require('../lib/add.js')(1, 2), 3);\n"
        "});\n"),
}
# A test that passes on any fresh copy, and fails on one an earlier run of it wrote into (issue 301).
MARKER_PROJECT = {
    "k/lib/add.js": "module.exports = (a, b) => a + b; // sum\n",
    "k/tests/add.test.js": (
        "const test = require('node:test');\n"
        "const assert = require('node:assert');\n"
        "const fs = require('node:fs');\n"
        "const path = require('node:path');\n"
        "test('adds', () => {\n"
        "  const marker = path.join(__dirname, 'marker.txt');\n"
        "  assert.ok(!fs.existsSync(marker), 'a marker from an earlier run');\n"
        "  fs.writeFileSync(marker, '');\n"
        "  assert.strictEqual(require('../lib/add.js')(1, 2), 3);\n"
        "});\n"),
}


def node_defect_verdict(provider: types.ModuleType, find: str, replace: str, bound: list[str],
                        project: dict[str, str] = CLEAN_COPY_PROJECT, left: list[str] | None = None) -> tuple:
    """Run one planted defect of the small `project` through `provider`, binding only `bound`.

    The runner's temporary folder is pointed at an empty folder of its own; whatever is in it afterwards is added
    to `left`, because a runner must remove every copy it makes (issue 301)."""
    entry = {"name": "d", "test": "adds", "file": "k/lib/add.js", "find": find, "replace": replace}
    files = {**project, "k/tests/add.test.defects.json": json.dumps([entry])}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp).resolve()
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")
        here = pathlib.Path.cwd()
        try:
            os.chdir(root)
            listed = provider.enumerate_obligations({"files": [{"path": p} for p in [*bound, "k/tests/add.test.defects.json"]]})
            obligation, = [o for o in listed["obligations"] if "defect_of" in o]
            inputs = [{"path": p, "identity": "sha256:" + "0" * 64} for p in obligation["inputs"]]
            run = provider.describe_run({"obligation": obligation, "inputs": inputs,
                                         "platform": {"os": "linux", "arch": "x86_64"},
                                         "tools": [{"name": "node", "digest": "sha256:" + "1" * 64}]})["next"]
        finally:
            os.chdir(here)
        temporary = root.parent / (root.name + "-temporary")
        temporary.mkdir()
        try:
            env = {**os.environ, "TMPDIR": str(temporary), "TEMP": str(temporary), "TMP": str(temporary)}
            done = subprocess.run(["node", *run["args"]], cwd=root, capture_output=True, timeout=120, env=env)
            if left is not None:
                left.extend(sorted(p.name for p in temporary.iterdir()))
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
        printed = root.parent / (root.name + "-printed.txt")
        try:
            printed.write_bytes(done.stdout + done.stderr)
            final = provider.interpret(obligation, {"captured_output": {"path": str(printed)},
                                                    "exit_status": done.returncode})["final"]
        finally:
            printed.unlink(missing_ok=True)
    return final["verdict"], final.get("reason")


def node_clean_copy_problems(provider: types.ModuleType) -> list[str]:
    """A planted defect counts as caught only if its test passed on the unchanged copy first (issue 297), and its
    defect run sees a fresh copy, not the one the clean run wrote into (issue 301).

    The binding below leaves out `data.txt`, which the test reads, and the change is one the test cannot see. A
    copy without the file fails the test in its own code, which looked like a caught defect. The marker project's
    test writes `marker.txt` and fails if it finds it at start: run in the clean run's folder, it failed on the
    leftover, which also looked like a caught defect.
    """
    found = []
    left: list[str] = []
    partial = ["k/lib/add.js", "k/tests/add.test.js"]
    whole = [*partial, "k/tests/data.txt"]
    missed = node_defect_verdict(provider, "// sum", "// total", partial, left=left)
    if missed != ("error", "clean-copy-failed"):
        found.append(f"providers/node-test: a planted defect whose copy lacks a file the test reads came out "
                     f"{missed}, not ('error', 'clean-copy-failed')")
    caught = node_defect_verdict(provider, "a + b", "a - b", whole, left=left)
    if caught != ("passed", None):
        found.append(f"providers/node-test: a planted defect the test catches came out {caught}, not caught")
    leftover = node_defect_verdict(provider, "// sum", "// total", ["k/lib/add.js", "k/tests/add.test.js"],
                                   MARKER_PROJECT, left=left)
    if leftover != ("failed", None):
        found.append(f"providers/node-test: a planted defect whose test fails on what its clean run wrote came out "
                     f"{leftover}, not ('failed', None): the defect run must see a fresh copy (issue 301)")
    if left:
        found.append(f"providers/node-test: a planted defect's run left {left} in its temporary folder; every copy "
                     f"it makes must be removed")
    return found


def gap_node_defects_need_a_clean_copy_that_passes() -> None:
    """A copy missing a file the test reads made any planted defect look caught (issue 297)."""
    path = ROOT / "providers/node-test/provider.py"

    def load(source: str) -> types.ModuleType:
        module = types.ModuleType("dodona_node_test_provider_clean_copy")
        module.__file__ = str(path)
        exec(compile(source, str(path), "exec"), module.__dict__)
        return module

    source = path.read_text(encoding="utf-8")
    problems.extend(node_clean_copy_problems(load(source)))
    guard = "clean.status !== 0 || tops.length !== 1 || tops[0] !== 'ok 1 - ' + entry.test"
    if source.count(guard) != 1:
        problems.append("the clean-copy check cannot plant its control: the runner's clean-run test changed")
    elif not node_clean_copy_problems(load(source.replace(guard, "false"))):
        problems.append("the clean-copy check missed a runner that never requires the clean copy to pass")
    fresh = "const fresh = stage();"
    if source.count(fresh) != 1:
        problems.append("the clean-copy check cannot plant its control: the runner's second copy changed")
    elif not node_clean_copy_problems(load(source.replace(fresh, "const fresh = dir;"))):
        problems.append("the clean-copy check missed a runner whose defect run reuses the clean run's folder")
    removal = "for (const dir of dirs) fs.rmSync(dir, {recursive: true, force: true});"
    if source.count(removal) != 1:
        problems.append("the clean-copy check cannot plant its control: the runner's removal of its copies changed")
    elif not node_clean_copy_problems(load(source.replace(removal, "fs.rmSync(dirs[0], {recursive: true, force: true});"))):
        problems.append("the clean-copy check missed a runner that leaves its second copy behind")
def reason_registry_problems(guide: str, shipped: set) -> list[str]:
    """Reason and rejected codes are open, but shipped values are registered.

    The schema gives only a pattern for a final `reason` and a
    `rejected[].code`, so a provider author cannot tell whether the values
    are a closed list to pick from or theirs to coin (issue 274, item 13).
    The guide must state the registry rule and name every value the shipped
    providers emit, so a new shipped value cannot appear unregistered.
    """
    found = []
    if "## Reason and rejected codes" not in guide or \
            "not a closed list" not in guide:
        found.append("docs/writing-a-provider.md does not state the registry "
                     "rule for reason and rejected codes")
    for value in sorted(shipped):
        if f"`{value}`" not in guide:
            found.append(f"docs/writing-a-provider.md registry does not name "
                         f"shipped value {value}")
    return found


def shipped_reason_codes(text: str) -> set:
    """Every reason/rejected code value a provider source emits.

    Providers write them three ways: the literal `"code": "x"` /
    `"reason": "x"`, a `(code, detail)` pair returned as
    `return "x", "…"`, and a `reason = "x" if … else "y"` assignment
    whose both branches are values. Scanning only the literal form
    missed five node-test values (review of PR 300).
    """
    found = set(re.findall(r'"(?:code|reason)":\s*"([a-z][a-z0-9-]*)"', text))
    found.update(re.findall(r'\breturn\s+"([a-z][a-z0-9-]*)"\s*,', text))
    for line in text.splitlines():
        if re.match(r"\s*(?:reason|code)\s*=", line):
            found.update(re.findall(
                r'(?:(?<![=<>!])=(?!=)|\belse)\s*"([a-z][a-z0-9-]*)"', line))
    return found


def gap_reason_codes_are_registered() -> None:
    """No registry of reason and rejected[].code values (issue 274, item 13)."""
    guide = (ROOT / "docs/writing-a-provider.md").read_text(encoding="utf-8")
    shipped = set()
    for path in sorted((ROOT / "providers").rglob("*.py")):
        if path.name.startswith("test_"):
            continue
        shipped.update(shipped_reason_codes(path.read_text(encoding="utf-8")))
    shipped -= {"unsupported", "invalid-request"}
    problems.extend(reason_registry_problems(guide, shipped))
    if shipped and not reason_registry_problems(guide.replace(f"`{sorted(shipped)[0]}`", "`gone`"), shipped):
        problems.append("the reason registry check missed a dropped shipped value")
    if not reason_registry_problems(guide.replace("not a closed list", "a closed list"), shipped):
        problems.append("the reason registry check missed a closed-list claim")
    for planted in ('return "planted-new-code", "why"',
                    'reason = "planted-new-code" if ok else "planted-other-code"'):
        if not reason_registry_problems(guide, shipped_reason_codes(planted)):
            problems.append("the reason registry check missed a new code "
                            f"written as {planted!r}")


def unrun_test_classes(source: str) -> list[str]:
    """The test classes in this file that `main` never loads, so no run of it ever runs them."""
    tree = ast.parse(source)
    classes = [node.name for node in tree.body if isinstance(node, ast.ClassDef)
               and any(ast.unparse(base) == "unittest.TestCase" for base in node.bases)]
    main = next((node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"), None)
    loaded = set() if main is None else {
        node.args[0].id for node in ast.walk(main) if isinstance(node, ast.Call)
        and ast.unparse(node.func).endswith("loadTestsFromTestCase") and node.args and isinstance(node.args[0], ast.Name)}
    return [name for name in classes if name not in loaded]


def gap_every_test_class_runs() -> None:
    """The model provider's tests sat in this file and were never loaded by `main`, so they never ran (decision 0059)."""
    source = (ROOT / "tools/check_repo.py").read_text(encoding="utf-8")
    for name in unrun_test_classes(source):
        problems.append(f"tools/check_repo.py: test class {name} is never loaded by main, so it never runs")
    load = "suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(JudgeTests))"
    planted = "class UnloadedControlTests(unittest.TestCase):\n    pass\n\n\n"
    if "UnloadedControlTests" not in unrun_test_classes(planted + source):
        problems.append("the test-class check missed a planted class that main never loads")
    if "UnloadedControlTests" in unrun_test_classes(planted + source.replace(
            "def main() -> int:\n", "def main() -> int:\n    " + load.replace("JudgeTests", "UnloadedControlTests") + "\n", 1)):
        problems.append("the test-class check refused a planted class that main does load")


def gap_native_status_lists_unshown_criteria() -> None:
    """A readout must account for the native evidence actually used by each effective criterion."""
    ordinary = {"gate": "hard", "checked_by": ["good"], "words": "Recorded test"}
    varied = dict(ordinary, varying={"good": {"runs": 3, "agree": 2}})
    timed = dict(ordinary, gate="deferred", condition="See the live result.", limit_days=2)
    criteria = {"1": ordinary, "2": dict(ordinary, checked_by=[]), "3": ordinary, "4": varied,
                "5": timed, "6": dict(timed, checked_by=["missing"]), "7": varied, "8": ordinary}
    observations = {"5": {"state": "overdue"}, "6": {"state": "observed", "observer": "independent"}}
    samples = {"4": {"good": {"verdict": "pending", "completed": [1]}},
               "7": {"good": {"verdict": "passed", "completed": [1, 2, 3]}}}
    levels = {"1": "sampled", "2": "none", "3": "none", "4": "none", "5": "none", "6": "asserted",
              "7": "sampled", "8": "none"}
    judged = {"kind": "status", "intents": {"i": {"criteria": criteria}}}
    native = {"intents": {"i": {"status": "overdue", "criterion_levels": levels, "varying_samples": samples,
                               "deferred_schedule": observations, "amended_criteria": {
                                   "3": dict(ordinary, words="Replacement", checked_by=["replacement"]),
                               }}},
              "obligations": {"good": {"status": "passed"}}}
    comparison = {"judged_identity": "sha256:" + "1" * 64, "reference_identity": "sha256:" + "2" * 64,
                  "comparison": "differs"}
    report = {"judged": judged, "report": native, "project_status": "unknown", "policy_source": "fixture",
              "policy_comparison": comparison, "project_doubts": ["fixture doubt"]}
    with tempfile.TemporaryDirectory() as temp:
        path = pathlib.Path(temp) / "native-report.json"
        command = [sys.executable, str(ROOT / "tools/status.py"), "--from-native-report", str(path)]

        def invoke(value, *options):
            path.write_text(json.dumps(value), encoding="utf-8")
            return subprocess.run(command + list(options), cwd=temp, capture_output=True, text=True, timeout=30)

        got = invoke(report)
        if got.returncode != 0:
            problems.append("tools/status.py must read criterion evidence from a native status report")
            return
        actual = json.loads(got.stdout)
        expected = {"intent": "i", "status": "overdue", "criteria_not_shown": ["2", "3", "4", "5", "8"],
                    "checks_by_criterion": {"1": {"good": "passed"}, "2": {}, "3": {"replacement": "unknown"},
                                            "4": {"good": "unknown"}, "5": {}, "6": {}, "7": {"good": "passed"},
                                            "8": {"good": "passed"}},
                    "criterion_words": {name: "Replacement" if name == "3" else "Recorded test" for name in criteria},
                    "criterion_levels": levels, "varying_samples": samples, "deferred_schedule": observations}
        fields = ("project_status", "policy_source", "policy_comparison", "project_doubts")
        unshown = [{"intent": "i", "criterion": name} for name in expected["criteria_not_shown"]]
        if actual != {**{key: report[key] for key in fields}, "criteria_not_shown": unshown, "intents": [expected]}:
            problems.append("tools/status.py must preserve the effective links, samples, observations and reported levels")
        del native["intents"]["i"]["criterion_levels"]
        legacy = invoke(report)
        legacy_readout = json.loads(legacy.stdout) if legacy.returncode == 0 else {}
        legacy_ids = ["2", "3", "4", "5"]
        if (legacy_readout.get("intents", [{}])[0].get("criteria_not_shown") != legacy_ids
                or legacy_readout.get("criteria_not_shown") != [{"intent": "i", "criterion": name} for name in legacy_ids]):
            problems.append("tools/status.py must read earlier reports without inventing evidence levels")
        native["intents"]["i"]["criterion_levels"] = levels
        judged["intents"]["j"] = {"criteria": {"2": dict(ordinary, checked_by=[]), "8": ordinary}}
        native["intents"]["j"] = {"status": "draft", "criterion_levels": {"2": "none", "8": "sampled"}}
        combined = invoke(report)
        project = [{"intent": "i", "criterion": name} for name in ("2", "3", "4", "5", "8")]
        project.append({"intent": "j", "criterion": "2"})
        if combined.returncode != 0 or json.loads(combined.stdout).get("criteria_not_shown") != project:
            problems.append("tools/status.py must list every unshown intent and criterion pair, including repeated criterion IDs")
        fully_shown = {**report, "judged": {**judged, "intents": {"i": {"criteria": {"2": ordinary}}}},
                       "report": {**native, "intents": {"i": {"status": "draft", "criterion_levels": {"2": "sampled"}}}}}
        empty = invoke(fully_shown)
        if empty.returncode != 0 or json.loads(empty.stdout).get("criteria_not_shown") != []:
            problems.append("tools/status.py must list an empty set for a project with every criterion shown")
        for focused_report, expected_pairs in ((report, project), (fully_shown, [])):
            focused = invoke(focused_report, "--unshown-only")
            if focused.returncode != 0 or json.loads(focused.stdout) != {"criteria_not_shown": expected_pairs}:
                problems.append("tools/status.py must give only the exact unshown pairs in the focused native view")
        without_report = subprocess.run(command[:2] + ["--unshown-only", "--writer", "w", "--kernel", "unused"],
                                        cwd=temp, capture_output=True, text=True, timeout=30)
        if without_report.returncode != 2 or without_report.stdout or "--unshown-only requires" not in without_report.stderr:
            problems.append("tools/status.py must require a native report for the focused view")
        native["intents"]["i"]["criterion_levels"] = {"1": "sampled"}
        for invalid in (report, {"refused": "bad-project", "detail": "fixture"}):
            for options in ((), ("--unshown-only",)):
                got = invoke(invalid, *options)
                if got.returncode != 1 or got.stdout or "native status report refused:" not in got.stderr:
                    problems.append("tools/status.py must refuse an incomplete criterion level map or a refused status")


def gap_reader_trial_scorer_is_strict() -> None:
    """The output-only reader trial (issue 270) could score a wrong reading as right,
    or leak its expected answers into the reader's input, and nothing would notice."""
    scorer = ROOT / "conformance/project/reader_trial.py"
    for command, said in (("verify", "fixtures agree"), ("self-test", "refused every planted")):
        got = subprocess.run([sys.executable, str(scorer), command], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        if got.returncode != 0 or said not in got.stdout:
            problems.append(f"conformance/project/reader_trial.py {command} did not pass: "
                            f"{(got.stdout + got.stderr).strip()[:300]}")
    inputs = (ROOT / "conformance/project/reader-trial-inputs.json").read_text(encoding="utf-8")
    if '"may_deliver"' in inputs or '"blocker_tokens"' in inputs:
        problems.append("the reader trial inputs hold expected answers a reader must not see")


def gap_native_status_schema_is_exercised() -> None:
    """The schema for the native status command must be exercised against both actual kernels."""
    path = ROOT / "protocol" / "project-status.schema.json"
    if not path.is_file():
        problems.append("the native project status command has no schema")
    else:
        schema = json.loads(path.read_text(encoding="utf-8"))
        output = schema.get("$defs", {}).get("output", {})
        if set(output.get("required", [])) != run_status_cases.OUT_KEYS:
            problems.append("the native status schema must require the exact status output fields")
        levels = schema.get("$defs", {}).get("intent", {}).get("properties", {}).get("criterion_levels", {})
        if levels.get("type") != "object" or levels.get("additionalProperties") != {"$ref": "common.schema.json#/$defs/assurance"}:
            problems.append("the native status schema must describe the evidence level of each criterion")
    scenarios = ROOT / "conformance" / "kernel" / "status"
    fixture = json.loads((scenarios / "the_headline_shows_the_weakest_link.json").read_text(encoding="utf-8"))
    if not all(step["expect"]["intents"]["i1"].get("criterion_levels", {}).keys() == fixture["intents"]["i1"]["criteria"].keys()
               for step in fixture["steps"]):
        problems.append("the headline scenario must check every criterion's evidence level")
    observed = json.loads((scenarios / "a_timely_helper_observation_closes_a_dated_gate.json").read_text(encoding="utf-8"))
    if observed["steps"][-1]["expect"]["intents"]["i1"].get("criterion_levels", {}).get("c2") != "asserted":
        problems.append("a declared observation must retain asserted criterion assurance")
    cases = json.loads((ROOT / "conformance/project/cases.json").read_text(encoding="utf-8"))["cases"]
    empty = next((case for case in cases if case["name"] == "an empty ledger has a report"), {})
    if empty.get("ledgers") != [] or empty.get("owner_ledger", True) is not None or not empty.get("expect", {}).get("status"):
        problems.append("native status conformance must require a report when no ledger entries were read")
    defects = json.loads((ROOT / "kernel/defects.json").read_text(encoding="utf-8"))["defects"]
    if not any(defect["name"] == "status step 10: no step that names nothing at the end"
               and defect.get("witness") == "status-judge: an empty ledger has a report" for defect in defects):
        problems.append("Rust status needs a named empty-ledger witness for omitting the final step")
    comparisons = {
        "status: policy drift is reported as a match": "a lower sampling floor remains visibly different from the reference",
        "status: an unavailable policy reference is reported as a match": "an explicit unavailable policy reference has no identity",
        "status: a policy comparison ignores the authored identity": "changed authored obligation names remain visible before enforcement",
    }
    for folder, judge in (("kernel", "status-judge"), ("kernel2", "run_status_cases")):
        manifest = ROOT / folder / "defects.json"
        declared = {defect["name"]: defect.get("witness")
                    for defect in json.loads(manifest.read_text(encoding="utf-8"))["defects"]}
        for plant, case in comparisons.items():
            if declared.get(plant) != f"{judge}: {case}":
                problems.append(f"{folder}: the policy comparison needs a named witness for {plant!r}")
    commands = {
        ".venv-examples/bin/python tools/run_status_cases.py --schema-check --jobs 2 "
        "--kernel node kernel2/dodona-kernel2.js -- ${{ matrix.rust_kernel }} status",
        ".venv-examples/bin/python tools/run_status_cases.py --schema-check --jobs 2 "
        "--kernel ${{ matrix.rust_kernel }} -- node kernel2/dodona-kernel2.js status",
    }
    if commands - linux_schema_check_commands():
        problems.append("the Linux repository job must validate the native status schema against both kernels")


def linux_schema_check_commands() -> set[str]:
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    jobs = workflow_jobs(pinned_workflow_reader()().load(workflow))
    condition = "${{ !cancelled() && matrix.os == 'ubuntu-26.04' && steps.build_seed.outcome == 'success' }}"
    return {step["run"] for step in jobs["checks"]["steps"]
            if step.get("if") == condition and "continue-on-error" not in step and isinstance(step.get("run"), str)}


def gap_capture_identity_is_checked_before_passback() -> None:
    """The host fixtures check missing capture bytes and a false identity."""
    import run_check_cases

    cases = json.loads((ROOT / "conformance" / "provider" / "check-cases.json").read_text(encoding="utf-8"))["cases"]
    controls = {case["run"]: case for case in cases if case["mode"] == "well-behaved" and
                case["run"] in ("wrong-captured-digest", "missing-captured-file")}
    if len(controls) != 2 or any(case.get("verdict") != "error" or case.get("asked_to_interpret") is not False
                                 for case in controls.values()):
        problems.append("the host fixtures must reject a mismatched and a missing capture before passback")
        return
    digest = controls["wrong-captured-digest"]
    witness = f"well-behaved (wrong-captured-digest) [{run_check_cases.case_id(digest)}]"
    for directory, prefix in (("kernel", "host-check-judge"), ("kernel2", "run_check_cases")):
        defects = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        if not any(entry.get("witness") == f"{prefix}: {witness}" for entry in defects):
            problems.append(f"{directory} has no named capture identity bypass plant")


def gap_native_evidence_schema_is_exercised() -> None:
    """New native verdict records have a distinct schema and both kernels exercise it."""
    path = ROOT / "protocol" / "project-evidence.schema.json"
    if not path.is_file():
        problems.append("the native project's newly written evidence has no schema")
    else:
        schema = json.loads(path.read_text(encoding="utf-8"))
        fields = {"obligation", "preimage", "core_key", "platform", "verdict", "writer", "strength", "level"}
        if set(schema.get("required", [])) != fields:
            problems.append("the native evidence schema must require the eight written fields")
        history = ROOT / "protocol" / "stage0-evidence.schema.json"
        if not history.is_file():
            problems.append("retained stage-0 evidence has no schema")
        else:
            stage0 = json.loads(history.read_text(encoding="utf-8"))
            if set(stage0.get("required", [])) != fields | {"executor", "summary", "unpinned_tools"}:
                problems.append("the stage-0 evidence schema must describe its distinct written fields")
    commands = {
        '.venv-examples/bin/python tools/run_run_cases.py --output-reader ${{ matrix.output_reader }} --record-schema-check --jobs 2 --kernel node kernel2/dodona-kernel2.js '
        '--status "${{ matrix.rust_kernel }} status" -- ${{ matrix.rust_kernel }} run',
        '.venv-examples/bin/python tools/run_run_cases.py --output-reader ${{ matrix.output_reader }} --record-schema-check --jobs 2 --kernel ${{ matrix.rust_kernel }} '
        '--status "node kernel2/dodona-kernel2.js status" -- node kernel2/dodona-kernel2.js run',
    }
    if commands - linux_schema_check_commands():
        problems.append("the Linux repository job must validate newly written evidence from both native kernels")

    cases = json.loads((ROOT / "conformance/project/run-cases.json").read_text(encoding="utf-8"))["cases"]
    receipts = {case["name"]: case["expect"]["run_receipts"] for case in cases if "run_receipts" in case["expect"]}
    if receipts.get("a check with two runs takes two batches") != {"o1": 2, "o2": 1}:
        problems.append("native evidence conformance must compare the two ordered runs and the neighboring check")
    if receipts.get("a failed verdict is recorded") != {"o1": 1, "o2": 1}:
        problems.append("native evidence conformance must compare the receipt of a failed verdict")
    for directory, prefix in (("kernel", "run-receipts-judge"), ("kernel2", "run_run_cases")):
        defects = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        witnesses = {entry.get("witness") for entry in defects}
        if not {f"{prefix}: {name}" for name in receipts} <= witnesses:
            problems.append(f"{directory} has no run evidence plant for each receipt witness")



def gap_retry_inputs_are_checked_at_start() -> None:
    """The receipt judges must catch revival and stale starts between provider requests."""
    names = {
        "a restored input stays out of retries in the same invocation",
        "a retry start can invalidate the next check before it starts",
    }
    spec = json.loads((ROOT / "conformance/project/run-cases.json").read_text(encoding="utf-8"))
    selected = {case["name"] for case in run_run_cases.project_cases(spec, receipts_only=True)}
    for name in sorted(names - selected):
        problems.append(f"the project receipt judge must exercise {name!r}")
    for directory, prefix in (("kernel", "run-receipts-judge"), ("kernel2", "run_run_cases")):
        defects = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        witnesses = {entry.get("witness") for entry in defects}
        for name in sorted(names):
            if f"{prefix}: {name}" not in witnesses:
                problems.append(f"{directory} needs a planted retry for {name!r}")

    fixture_edit_sources = {
        "conformance/project/fake_batch_executor.py": 'Path(change["path"]).write_bytes(change["text"].encode("utf-8"))',
        "tools/run_run_cases.py": '(root / restart["input"]).write_bytes(restart["content"].encode("utf-8"))',
    }
    for file, byte_write in fixture_edit_sources.items():
        if byte_write not in (ROOT / file).read_text(encoding="utf-8"):
            problems.append(f"{file}: keyed fixture edits must write exact UTF-8 bytes on every platform")



def _fits(value, schema: dict, defs: dict, where: str) -> None:
    """A small structural check of data against the subset of JSON Schema the policy schema uses."""
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        target = defs.get(name)
        if target is None:
            return  # a reference into another schema file; vocabulary is checked elsewhere
        return _fits(value, target, defs, where)
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"policy.toml: {where} is {value!r}, not one of {schema['enum']}")
    kind = schema.get("type")
    wanted = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}.get(kind)
    if wanted and (not isinstance(value, wanted) or (kind == "integer" and isinstance(value, bool))):
        problems.append(f"policy.toml: {where} should be {kind}")
        return
    if isinstance(value, dict):
        known = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                problems.append(f"policy.toml: {where} lacks {key}")
        for key, item in value.items():
            if key in known:
                _fits(item, known[key], defs, f"{where}.{key}")
            elif not key.startswith("x-") and schema.get("additionalProperties") is False:
                problems.append(f"policy.toml: {where}.{key} is not a field the policy schema knows")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for number, item in enumerate(value):
            _fits(item, schema["items"], defs, f"{where}[{number}]")


def gap_own_policy_fits_the_schema() -> None:
    """dodona's own policy file was first written with field names the schema did not have."""
    schema = json.loads((ROOT / "protocol" / "policy.schema.json").read_text(encoding="utf-8"))
    policy = tomllib.loads((ROOT / "policy.toml").read_text(encoding="utf-8"))
    _fits(policy, schema, schema.get("$defs", {}), "policy")


def gap_evidence_strength_follows_kind() -> None:
    """The evidence schema once described the strength rule without expressing it."""
    schema = json.loads((ROOT / "protocol" / "evidence-record.schema.json").read_text(encoding="utf-8"))
    conditions = schema.get("allOf", [])
    for kinds, requirement in (
        ({"enum": ["check", "conformance"]}, {"required": ["strength"]}),
        ({"const": "build"}, {"not": {"required": ["strength"]}}),
    ):
        if {"if": {"properties": {"kind": kinds}}, "then": requirement} not in conditions:
            problems.append(f"evidence-record.schema.json: no strength condition for {kinds}")


def gap_no_generated_files_are_tracked() -> None:
    """Compiled caches and installed dependency trees are generated files."""
    listed = tracked_files()
    for path in listed or []:
        # Every check reads files through repo_files(), which skips these parts: a file tracked under one is seen by none.
        if path.endswith(".pyc") or SKIPPED_PARTS & set(path.split("/")):
            problems.append(f"{path}: a generated file is under version control")


def gap_node_provider_controls_run() -> None:
    """Require the provider and its native project acceptance on every hosted platform."""
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    commands = run_blocks(workflow)
    checks = (
        "providers/node-test/test_provider.py",
        ".github/site/test_local_executor.py",
        ".github/site/test_node_project.py --kernel ${{ matrix.rust_kernel }}",
    )
    for command in checks:
        line = "${{ matrix.python }} " + command
        if line not in commands.splitlines():
            problems.append(f"checks.yml: missing platform test for {command}")


def windows_qualification_problems(jobs: dict) -> list[str]:
    errors = []
    full = jobs["checks"]
    aggregate = jobs.get("windows-check", {})
    full_rows = full["strategy"]["matrix"]["include"]
    if {(row.get("system"), row.get("part")) for row in full_rows} != {("macos", "full"), ("linux", "full")}:
        errors.append("macOS and Linux must retain the full qualification")
    completion = {"name": "Record completion of the Windows component", "id": "qualification",
                  "if": "matrix.system == 'windows'", "shell": "bash", "env": {"PART": "${{ matrix.part }}"},
                  "run": "printf 'qualified=%s\\n' \"$PART\" >> \"$GITHUB_OUTPUT\""}
    if not full["steps"] or full["steps"][-1] != completion:
        errors.append("the shared qualification must record Windows completion as its last step")
    run_module = [step.get("if") for step in full["steps"] if step.get("run") == "node --test kernel2/test-run.js"]
    if run_module != ["${{ matrix.part != 'kernel' }}"]:
        errors.append("the second kernel run module tests must run in project and full qualification")
    restart_guard = "${{ !cancelled() && steps.build_seed.outcome == 'success' && matrix.part != 'kernel' }}"
    for probe in ("probe_run_restart.py", "probe_native_executor_resume.py"):
        for kernel in ("${{ matrix.rust_kernel }}", "node kernel2/dodona-kernel2.js"):
            writer = " --ledger-writer ${{ matrix.ledger_writer }}" if probe == "probe_native_executor_resume.py" else ""
            command = "${{ matrix.python }} " + f"conformance/project/{probe}{writer} -- {kernel} run"
            steps = [step for step in full["steps"] if step.get("run") == command]
            if len(steps) != 1 or steps[0].get("if") != restart_guard or "continue-on-error" in steps[0]:
                errors.append(f"{probe} must judge {kernel} in project and full qualification")
    for part in ("kernel", "project"):
        job = jobs.get(f"windows_{part}", {})
        matrix = job.get("strategy", {}).get("matrix", {})
        rows = matrix.get("include", [])
        if (set(matrix) != {"include"} or len(rows) != 1
                or (rows[0].get("system"), rows[0].get("part")) != ("windows", part)
                or job.get("steps") != full["steps"] or job.get("timeout-minutes") != 30
                or job.get("runs-on") != "${{ matrix.os }}" or job.get("if") != FULL_ROUTE or job.get("needs") != "scope"
                or "continue-on-error" in job
                or job.get("outputs") != {"qualified": "${{ steps.qualification.outputs.qualified }}"}):
            errors.append(f"Windows {part} must run independently with the shared steps, limit and completion output")
    judge = [*REFUSAL_STEPS, {"name": "Require both Windows components to finish successfully",
              "shell": "bash",
              "env": {"KERNEL_RESULT": "${{ needs.windows_kernel.result }}",
                      "PROJECT_RESULT": "${{ needs.windows_project.result }}",
                      "KERNEL_QUALIFIED": "${{ needs.windows_kernel.outputs.qualified }}",
                      "PROJECT_QUALIFIED": "${{ needs.windows_project.outputs.qualified }}"},
              "run": 'test "$KERNEL_RESULT" = success\ntest "$PROJECT_RESULT" = success\n'
                     'test "$KERNEL_QUALIFIED" = kernel\ntest "$PROJECT_QUALIFIED" = project\n'}]
    if (aggregate.get("name") != "checks (windows)"
            or aggregate.get("needs") != ["scope", "windows_kernel", "windows_project"]
            or aggregate.get("if") != SUMMARY_ROUTE or aggregate.get("steps") != judge
            or "continue-on-error" in aggregate):
        errors.append("checks (windows) must require completed success from the two Windows components")
    return errors


def gap_windows_qualification_requires_both_parts() -> None:
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    jobs = workflow_jobs(pinned_workflow_reader()().load(workflow))
    errors = windows_qualification_problems(jobs)
    problems.extend(f"checks.yml: {error}" for error in errors)
    if not errors:
        missing_part = copy.deepcopy(jobs)
        missing_part.pop("windows_project")
        missing_completion = copy.deepcopy(jobs)
        missing_completion["windows_kernel"].pop("outputs")
        omitted_test = copy.deepcopy(jobs)
        run_module, = [step for step in omitted_test["checks"]["steps"] if step.get("run") == "node --test kernel2/test-run.js"]
        run_module["if"] = "matrix.os == 'ubuntu-26.04'"
        ignored_restart = copy.deepcopy(jobs)
        restart, = [step for step in ignored_restart["checks"]["steps"]
                    if "probe_native_executor_resume.py" in step.get("run", "") and " -- node" in step["run"]]
        restart["continue-on-error"] = True
        ignored = copy.deepcopy(jobs)
        aggregate_step = ignored["windows-check"]["steps"][0]
        aggregate_step["run"] = aggregate_step["run"].rstrip() + " || true\n"
        controls = (missing_part, missing_completion, omitted_test, ignored_restart, ignored)
        if not all(windows_qualification_problems(plant) for plant in controls):
            problems.append("the Windows qualification guard accepted a missing part, marker, test, or ignored failure")


def gap_provider_receipts_stay_with_their_producers() -> None:
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    jobs = workflow_jobs(pinned_workflow_reader()().load(workflow))
    steps = jobs["checks"]["steps"]
    producers = [step for step in steps if " .github/site/provider_receipts.py " in step.get("run", "")]
    uploads = [step for step in steps if step.get("with", {}).get("path") == "out/provider-evidence"]
    partition = "${{ matrix.part != 'project' }}"
    if (len(producers) != 6 or len(uploads) != 1
            or any(step.get("if") != partition for step in (*producers, *uploads))):
        problems.append("checks.yml: provider receipt production and upload must run together on full and kernel jobs")
    python = "${{ matrix.python }}"
    judge = {"session": f"{python} tools/run_provider_cases.py", "check": f"{python} tools/run_check_cases.py"}
    reference = {"session": f"{python} tools/provider_host.py", "check": f"{python} tools/host.py check"}
    routes = {
        f"{python} .github/site/provider_receipts.py out/provider-evidence/{engine}-{suite}.log {engine} {suite} -- {tool} -- {command}"
        for suite, tool in judge.items()
        for engine, command in (("reference", reference[suite]), ("rust", "${{ matrix.rust_kernel }} " + suite),
                                ("javascript", f"node kernel2/dodona-kernel2.js {suite}"))
    }
    if {step["run"] for step in producers} != routes:
        problems.append("checks.yml: provider receipt commands must match their declared engine and suite")
    counted = jobs.get("mutation-evidence", {})
    if set(counted.get("needs", [])) != {"checks", "windows-check", "planted-defects-rust", "planted-defects-js"}:
        problems.append("checks.yml: counting evidence must wait for all platform and mutation results")
    if counted.get("if") != "github.event_name == 'pull_request' || (github.event_name == 'push' && github.ref == 'refs/heads/main')":
        problems.append("checks.yml: count evidence on the pull request test merge and on protected main")


def node_fixture_problems(workflow: dict) -> list[str]:
    errors = []
    jobs = workflow_jobs(workflow)
    pin = workflow.get("env", {}).get("DODONA_NODE_FIXTURE_VERSION")
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", pin):
        errors.append("use one shared exact Node fixture version")
    partition = "${{ matrix.part != 'kernel' }}"
    python = "${{ matrix.python }}"
    routes = {
        "checks": (partition, python, ("tools/run_kit.py -- node", "providers/node-test/test_provider.py")),
        "mutation-evidence": (None, "python3", (".github/site/mutation_status.py",)),
        "vector-evidence": (None, "python3", (".github/site/vector_status.py",)),
    }
    for job, (condition, interpreter, commands) in routes.items():
        steps = jobs[job]["steps"]
        setups = [(i, step) for i, step in enumerate(steps)
                  if step.get("uses", "").startswith("actions/setup-node@")]
        guards = [(i, step) for i, step in enumerate(steps)
                  if step.get("run") == f"{interpreter} .github/site/check_node_runtime.py"]
        consumers = [[(i, step) for i, step in enumerate(steps) if command in step.get("run", "")]
                     for command in commands]
        if (len(setups) != 1 or len(guards) != 1 or any(len(group) != 1 for group in consumers)
                or setups[0][1].get("with", {}).get("node-version") != "${{ env.DODONA_NODE_FIXTURE_VERSION }}"
                or setups[0][1].get("if") != condition or guards[0][1].get("if") != condition
                or any(step.get("continue-on-error", False) for _, step in (*setups, *guards))
                or not all(setups[0][0] < guards[0][0] < group[0][0] for group in consumers)
                or any(group[0][1].get("if") != condition for group in consumers)):
            errors.append(f"{job} must install and verify the shared exact Node pin before its consumers")
    return errors


def gap_every_model_case_is_bound_once_by_intent_0002() -> None:
    """Every case of every model is matched by exactly one of intent 0002's criteria 2 and 3."""
    import fnmatch
    import intents

    _, criteria, _ = intents.read(ROOT / "intents/0002-kernel-design-is-checked.md")
    patterns = {item["id"]: item.get("checks", []) for item in criteria}
    for expected in sorted((ROOT / "spec").glob("*/expected.json")):
        model = expected.parent.name
        for case in json.loads(expected.read_text(encoding="utf-8"))["cases"]:
            name = f"{model}/{pathlib.Path(case['config']).stem}"
            hits = [key for key in ("2", "3") if any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns.get(key, []))]
            if len(hits) != 1:
                problems.append(f"intent 0002: model case {name} is matched by criteria {hits or 'none'} of 2 and 3; "
                                "it must be matched by exactly one")


def gap_intent_model_evidence_is_bound() -> None:
    """The intent model criterion names every case of the intent, assurance, touch, sample and tree models."""
    import intents

    path = ROOT / "intents/0006-intent-to-delivery-is-traceable.md"
    _, criteria, _ = intents.read(path)
    choices = {criterion["id"]: criterion.get("checks", []) for criterion in criteria}
    # Every case of the models that hold intent status, gates, assurance and
    # amendments: a case added to one of these models must be bound here too.
    # The list is kept in the order the kernel returns a criterion's links,
    # sorted, because the protected model run (.github/site/model_results.py)
    # requires the kernel's links to equal this list exactly.
    required = []
    for model in ("intent", "assurance", "touch-collisions", "varying-samples", "tree"):
        cases = json.loads((ROOT / "spec" / model / "expected.json").read_text(encoding="utf-8"))["cases"]
        required.extend(f"{model}/{pathlib.Path(case['config']).stem}" for case in cases)
    if choices.get("1") != sorted(required):
        problems.append("intent 0006 criterion 1 must name the complete design and planted model inventory, "
                        "sorted as the kernel returns its links")


def gap_self_grant_evidence_is_bound() -> None:
    """The self-grant criterion must count an observed native sample."""
    import intents

    path = ROOT / "intents/0006-intent-to-delivery-is-traceable.md"
    _, criteria, _ = intents.read(path)
    choices = {criterion["id"]: criterion.get("checks", []) for criterion in criteria}
    if choices.get("2") != ["conformance/project/self-grant-evidence.test.js*"]:
        problems.append("intent 0006 criterion 2 must name the self-grant evidence fixture")

    workflow = pinned_workflow_reader()().load((ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8"))
    job = workflow["jobs"]["mutation-evidence"]
    steps = job["steps"]
    guards = [index for index, step in enumerate(steps)
              if step.get("name") == "Check the exact Node fixture runtime"]
    collectors = [index for index, step in enumerate(steps)
                  if ".github/site/self_grant_status.py" in step.get("run", "")]
    archives = [index for index, step in enumerate(steps)
                if step.get("with", {}).get("path") == "out/self-grant-evidence"]
    command = ('"$RUNNER_TEMP/venv-mutation/bin/python" .github/site/self_grant_status.py '
               '--artifacts "$RUNNER_TEMP/mutation-inputs" --kernel kernel/target/release/dodona-kernel '
               '--output out/self-grant-evidence')
    qualification = "github.event_name == 'pull_request' || (github.event_name == 'push' && github.ref == 'refs/heads/main')"
    if (job.get("if") != qualification or job.get("continue-on-error", False)
            or len(guards) != 1 or len(collectors) != 1 or len(archives) != 1
            or not guards[0] < collectors[0] < archives[0]
            or any("if" in steps[index] or steps[index].get("continue-on-error", False)
                   for index in (*collectors, *archives))
            or steps[collectors[0]]["run"] != command
            or not steps[archives[0]].get("uses", "").startswith("actions/upload-artifact@")
            or steps[archives[0]]["with"].get("name") != "self-grant-evidence"
            or steps[archives[0]]["with"].get("if-no-files-found") != "error"):
        problems.append("checks.yml: Count conformance evidence must retain a completed self-grant sample")


def gap_intent_schema_evidence_is_bound() -> None:
    """The schema receipt must be named by the intent and kept by its Linux producer."""
    import intents

    path = ROOT / "intents/0006-intent-to-delivery-is-traceable.md"
    _, criteria, _ = intents.read(path)
    choices = {criterion["id"]: criterion.get("checks", []) for criterion in criteria}
    if choices.get("3") != ["conformance/project/intent-schema.test.js*"]:
        problems.append("intent 0006 criterion 3 must name the intent schema fixture")
    workflow = pinned_workflow_reader()().load((ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["checks"]["steps"]
    guards = [index for index, step in enumerate(steps)
              if step.get("name") == "Check the exact Node fixture runtime"]
    collectors = [index for index, step in enumerate(steps)
                  if ".github/site/intent_schema_status.py" in step.get("run", "")]
    archives = [index for index, step in enumerate(steps)
                if step.get("with", {}).get("name") == "intent-schema-evidence"]
    linux = "matrix.system == 'linux'"
    command = (".venv-examples/bin/python .github/site/intent_schema_status.py "
               "--kernel ${{ matrix.rust_kernel }} --output out/intent-schema-evidence")
    if (len(guards) != 1 or len(collectors) != 1 or len(archives) != 1
            or not guards[0] < collectors[0] < archives[0]
            or any(steps[index].get("if") != linux or steps[index].get("continue-on-error", False)
                   for index in (*collectors, *archives))
            or steps[collectors[0]]["run"] != command
            or not steps[archives[0]].get("uses", "").startswith("actions/upload-artifact@")
            or steps[archives[0]]["with"].get("path") != "out/intent-schema-evidence"
            or steps[archives[0]]["with"].get("if-no-files-found") != "error"):
        problems.append("checks.yml: Linux must count and upload the intent schema evidence after verifying Node")


def gap_intent_trace_sample_sources_do_not_overlap() -> None:
    fixtures = {
        "self_grant_status.py": "self-grant-evidence.test.js",
        "intent_schema_status.py": "intent-schema.test.js",
    }
    source_path = re.compile(r"evidence/(?:[a-z-]+-)?source\.json")
    manifests = set()
    for adapter, fixture in fixtures.items():
        staged = set(source_path.findall((ROOT / ".github/site" / adapter).read_text(encoding="utf-8")))
        checked = set(source_path.findall((ROOT / "conformance/project" / fixture).read_text(encoding="utf-8")))
        if len(staged) != 1 or staged != checked:
            problems.append(f"intent 0006 sample {adapter} must stage the manifest its check reads")
        else:
            manifests.update(staged)
    if len(manifests) != len(fixtures):
        problems.append("intent 0006 samples must stage distinct source manifests")


def gap_intent_trace_samples_share_a_provider_session() -> None:
    workflow = pinned_workflow_reader()().load((ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["checks"]["steps"]
    command = ".venv-examples/bin/python .github/site/test_intent_trace_status.py"
    tests = [step for step in steps if command in step.get("run", "").splitlines()]
    linux = "matrix.os == 'ubuntu-26.04'"
    if (len(tests) != 1 or tests[0].get("if") != linux or tests[0].get("continue-on-error")
            or not (ROOT / ".github/site/test_intent_trace_status.py").is_file()):
        problems.append("checks.yml: Linux must test the combined samples' single provider session")


RECONCILIATION_WORKFLOW = ".github/workflows/trace-reconciliation.yml"
RECONCILE_JOB = "reconcile-trace"
DISCOVERED_SHA = "${{ steps.discover.outputs.sha }}"
DISCOVERED_REPOSITORY_RUN = "${{ steps.discover.outputs.repository-run-id }}"
# download-artifact reads run-id only with a token; without one it looks in the current run (issue #180).
CROSS_RUN = {"run-id": DISCOVERED_REPOSITORY_RUN, "github-token": "${{ github.token }}"}
READY_IF = "steps.discover.outputs.ready == 'true'"
# The marker each attempt at a trace leaves, so a failed one is known to the next sweep (issue 236).
ATTEMPT_ARTIFACT_PREFIX = "intent-trace-attempt-"


def reconciliation_workflow() -> dict | None:
    """Load the scheduled reconciler, or record that it is missing and stop."""
    path = ROOT / RECONCILIATION_WORKFLOW
    if not path.is_file():
        problems.append("trace-reconciliation.yml: the scheduled trace reconciler workflow is missing")
        return None
    return pinned_workflow_reader()().load(path.read_text(encoding="utf-8"))


def combined_trace_has_vector_inputs(steps: list[dict], count_index: int) -> bool:
    for platform in ("linux", "macos", "windows"):
        name = f"vector-evidence-{platform}"
        matches = [(index, step) for index, step in enumerate(steps)
                   if step.get("with", {}).get("name") == name]
        if len(matches) != 1:
            return False
        index, step = matches[0]
        if (index >= count_index or not step.get("uses", "").startswith("actions/download-artifact@")
                or step.get("if") != READY_IF or step.get("continue-on-error")
                or step["with"] != {"name": name, "path": "${{ runner.temp }}/trace-inputs/" + name} | CROSS_RUN):
            return False
    return True


def gap_combined_intent_trace_runs_on_protected_main() -> None:
    workflow = reconciliation_workflow()
    if workflow is None:
        return
    job = workflow["jobs"].get(RECONCILE_JOB, {})
    steps = job.get("steps", [])
    publish = [step for step in steps if step.get("with", {}).get("name", "").startswith("intent-trace-evidence-")]
    qualify = [step for step in steps if ".github/site/intent_trace_status.py " in step.get("run", "")]
    bind = [step for step in steps if step.get("id") == "bind"]
    fetch = [step for step in steps if step.get("name") == "Fetch this protected revision's Model receipt"]
    if (job.get("if") != RECONCILER_REF_IF or job.get("needs")
            or job.get("runs-on") != "ubuntu-26.04-arm" or job.get("continue-on-error")
            or job.get("permissions") != {"actions": "read", "contents": "read"}
            or len(fetch) != 1 or len(bind) != 1 or len(qualify) != 1 or len(publish) != 1
            or not steps.index(bind[0]) < steps.index(fetch[0]) < steps.index(qualify[0]) < steps.index(publish[0])
            or any(step.get("if") != READY_IF for step in (fetch[0], bind[0], qualify[0], publish[0]))
            or fetch[0].get("env", {}).get("GH_TOKEN") != "${{ github.token }}"
            or "gh run download" not in fetch[0].get("run", "")
            or "-n dodona-on-dodona" not in fetch[0]["run"]
            or '--model "$RUNNER_TEMP/trace-model"' not in qualify[0]["run"]
            or "--output out/intent-trace" not in qualify[0]["run"]
            or '--producers "$RUNNER_TEMP/trace-producers.json"' not in qualify[0]["run"]
            or '--artifacts "$RUNNER_TEMP/trace-inputs"' not in qualify[0]["run"]
            or not publish[0].get("uses", "").startswith("actions/upload-artifact@")
            or publish[0]["with"].get("path") != "out/intent-trace"
            or publish[0]["with"].get("if-no-files-found") != "error"
            or DISCOVERED_SHA not in publish[0]["with"].get("name", "")):
        problems.append("trace-reconciliation.yml: the reconciler must count fresh ARM samples for one protected "
                        "revision and publish the SHA-named trace only when it is ready")
        return
    count_index = steps.index(qualify[0])
    if (not combined_trace_has_vector_inputs(steps, count_index)
            or '--artifacts "$RUNNER_TEMP/trace-inputs"' not in qualify[0]["run"]):
        problems.append("trace-reconciliation.yml: the reconciler must require the current Linux, macOS and Windows "
                        "vector artifacts from the discovered Repository run")
        return
    vector_index = next(index for index, step in enumerate(steps)
                        if step.get("with", {}).get("name") == "vector-evidence-macos")
    vector = steps[vector_index]
    for replacement in (
        {"with": vector["with"] | {"run-id": "previous"}},
        {"with": {key: value for key, value in vector["with"].items() if key != "run-id"}},
        {"with": {key: value for key, value in vector["with"].items() if key != "github-token"}},
        {"with": vector["with"] | {"path": "out/vector-inputs"}},
        {"continue-on-error": True},
        {"if": "always()"},
    ):
        changed = steps.copy()
        changed[vector_index] = vector | replacement
        if combined_trace_has_vector_inputs(changed, count_index):
            problems.append(f"the reconciler accepted a misrouted or optional macOS vector download: {replacement}")
    if combined_trace_has_vector_inputs(steps[:vector_index] + steps[vector_index + 1:], count_index - 1):
        problems.append("the reconciler accepted a missing macOS vector download")
    late = steps[:vector_index] + steps[vector_index + 1:count_index + 1] + [vector] + steps[count_index + 1:]
    if combined_trace_has_vector_inputs(late, count_index - 1):
        problems.append("the reconciler accepted a vector download after the count")


PROVIDER_EVIDENCE_DOWNLOAD = {"pattern": "provider-evidence-*",
                              "path": "${{ runner.temp }}/trace-inputs/providers",
                              "merge-multiple": False}


def combined_trace_has_provider_inputs(steps: list[dict], count_index: int) -> bool:
    matches = [(index, step) for index, step in enumerate(steps)
               if step.get("with", {}).get("pattern") == "provider-evidence-*"]
    if len(matches) != 1:
        return False
    index, step = matches[0]
    return (index < count_index and step.get("uses", "").startswith("actions/download-artifact@")
            and step.get("if") == READY_IF and not step.get("continue-on-error")
            and step["with"] == PROVIDER_EVIDENCE_DOWNLOAD | CROSS_RUN)


def gap_combined_trace_downloads_provider_evidence() -> None:
    workflow = reconciliation_workflow()
    if workflow is None:
        return
    steps = workflow["jobs"].get(RECONCILE_JOB, {}).get("steps", [])
    qualify = [index for index, step in enumerate(steps)
               if ".github/site/intent_trace_status.py " in step.get("run", "")]
    if len(qualify) != 1 or not combined_trace_has_provider_inputs(steps, qualify[0]):
        problems.append("trace-reconciliation.yml: the reconciler must download every platform's "
                        "provider-evidence artifact from the discovered Repository run into "
                        "trace-inputs/providers before it counts")
        return
    count_index = qualify[0]
    index = next(index for index, step in enumerate(steps)
                 if step.get("with", {}).get("pattern") == "provider-evidence-*")
    download = steps[index]
    for replacement in (
        {"with": download["with"] | {"merge-multiple": True}},
        {"with": download["with"] | {"path": "${{ runner.temp }}/mutation-inputs/providers"}},
        {"with": download["with"] | {"run-id": "previous"}},
        {"with": {key: value for key, value in download["with"].items() if key != "run-id"}},
        {"with": {key: value for key, value in download["with"].items() if key != "github-token"}},
        {"continue-on-error": True},
        {"if": "always()"},
    ):
        changed = steps.copy()
        changed[index] = download | replacement
        if combined_trace_has_provider_inputs(changed, count_index):
            problems.append(f"the reconciler accepted a misrouted or optional provider download: {replacement}")
    if combined_trace_has_provider_inputs(steps[:index] + steps[index + 1:], count_index - 1):
        problems.append("the reconciler accepted a missing provider download")
    late = steps[:index] + steps[index + 1:count_index + 1] + [download] + steps[count_index + 1:]
    if combined_trace_has_provider_inputs(late, count_index - 1):
        problems.append("the reconciler accepted a provider download after the count")


def reconciler_downloads_name_the_repository_run(steps: list[dict]) -> bool:
    downloads = [step for step in steps if step.get("uses", "").startswith("actions/download-artifact@")]
    return bool(downloads) and all(
        {key: step.get("with", {}).get(key) for key in CROSS_RUN} == CROSS_RUN for step in downloads)


def gap_reconciler_downloads_name_the_repository_run() -> None:
    """Every artifact the reconciler downloads comes from the discovered Repository run (issue #180).
    download-artifact ignores run-id without a token, so each download needs both."""
    workflow = reconciliation_workflow()
    if workflow is None:
        return
    steps = workflow["jobs"].get(RECONCILE_JOB, {}).get("steps", [])
    if not reconciler_downloads_name_the_repository_run(steps):
        problems.append("trace-reconciliation.yml: every artifact download must name the discovered Repository "
                        "run and pass github.token, or it reads the reconciler's own run")
        return
    for index, step in enumerate(steps):
        if not step.get("uses", "").startswith("actions/download-artifact@"):
            continue
        for key in CROSS_RUN:
            changed = steps.copy()
            changed[index] = step | {"with": {k: v for k, v in step["with"].items() if k != key}}
            if reconciler_downloads_name_the_repository_run(changed):
                problems.append(f"the reconciler accepted download {step['with'].get('name') or step['with'].get('pattern')} "
                                f"without {key}")


def self_hosted_check_jobs_without_node(workflows: dict[str, dict]) -> list[str]:
    """Jobs on a self-hosted runner that run the repository checks before setting up Node.
    Some checks run the second kernel, and a project runner has no Node of its own."""
    missing = []
    for name, workflow in sorted(workflows.items()):
        for job_name, job in (workflow.get("jobs") or {}).items():
            runs_on = job.get("runs-on")
            if not (isinstance(runs_on, list) and "self-hosted" in runs_on):
                continue
            node = False
            for step in job.get("steps") or []:
                if str(step.get("uses", "")).startswith("actions/setup-node@"):
                    node = True
                if "tools/check_repo.py" in str(step.get("run", "")) and not node:
                    missing.append(f"{name}: {job_name}")
                    break
    return missing


def gap_repository_checks_have_node_on_the_project_runner() -> None:
    """A test that runs the second kernel reached main through hosted CI, then failed on the
    project runner, which has no Node (#258, main 5192239e)."""
    reader = pinned_workflow_reader()()
    workflows = {path.name: reader.load(path.read_text(encoding="utf-8"))
                 for path in sorted((ROOT / ".github/workflows").glob("*.yml"))}
    for job in self_hosted_check_jobs_without_node(workflows):
        problems.append(f"{job}: runs tools/check_repo.py on a self-hosted runner without setting up Node first")
    for name, workflow in workflows.items():
        for job_name, job in (workflow.get("jobs") or {}).items():
            steps = job.get("steps") or []
            if not (isinstance(job.get("runs-on"), list) and "self-hosted" in job["runs-on"]):
                continue
            if not any("tools/check_repo.py" in str(s.get("run", "")) for s in steps):
                continue
            planted = {name: {"jobs": {job_name: job | {"steps": [s for s in steps
                       if not str(s.get("uses", "")).startswith("actions/setup-node@")]}}}}
            if not self_hosted_check_jobs_without_node(planted):
                problems.append(f"{name}: {job_name}: the Node guard did not refuse the job without its setup step")


NODE_VERSION_SETTING = "DODONA_NODE_FIXTURE_VERSION"


def node_version_problems(workflows: dict) -> list[str]:
    """Where the workflows' Node versions can drift apart: a setup-node step that does not read the one
    setting, a workflow whose steps read it without setting it, or two workflows that set it differently."""
    found, values = [], {}
    expression = "${{ env." + NODE_VERSION_SETTING + " }}"
    for name, workflow in sorted(workflows.items()):
        value = (workflow.get("env") or {}).get(NODE_VERSION_SETTING)
        uses_node = False
        for job_name, job in (workflow.get("jobs") or {}).items():
            # A job- or step-level setting changes what the expression resolves to in that place only.
            if NODE_VERSION_SETTING in (job.get("env") or {}):
                found.append(f"{name}: {job_name}: sets {NODE_VERSION_SETTING} at job level; set it only for the whole workflow")
            for step in job.get("steps") or []:
                if NODE_VERSION_SETTING in (step.get("env") or {}):
                    found.append(f"{name}: {job_name}: a step sets {NODE_VERSION_SETTING}; set it only for the whole workflow")
                if not str(step.get("uses", "")).startswith("actions/setup-node@"):
                    continue
                uses_node = True
                given = (step.get("with") or {}).get("node-version")
                if given != expression:
                    found.append(f"{name}: {job_name}: setup-node is given {given!r}, not {expression}")
        if uses_node and value is None:
            found.append(f"{name}: sets up Node but does not set {NODE_VERSION_SETTING}")
        if value is not None:
            values[name] = str(value)
    if len(set(values.values())) > 1:
        found.append(f"{NODE_VERSION_SETTING} differs between workflows: "
                     + ", ".join(f"{name} {value}" for name, value in sorted(values.items())))
    return found


def gap_one_node_version_in_every_workflow() -> None:
    """Renovate's #283 moved the two literal Node pins #280 added to 24.24.0 and left every other job on
    24.23.0, which it reads from a setting Renovate does not track. Every setup-node step must read the one
    setting, set only at workflow level (#285's review found a job-level setting went unrefused), and every
    workflow that sets it must give it the same value. Both .yml and .yaml workflows are read."""
    reader = pinned_workflow_reader()()
    folder = ROOT / ".github/workflows"
    workflows = {path.name: reader.load(path.read_text(encoding="utf-8"))
                 for path in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")])}
    problems.extend(node_version_problems(workflows))
    # The check must be able to refuse: a literal pin, and a setting moved in one workflow only.
    setters = [name for name, w in workflows.items() if (w.get("env") or {}).get(NODE_VERSION_SETTING) is not None]
    with_node = [(name, job_name, place) for name, w in workflows.items()
                 for job_name, job in (w.get("jobs") or {}).items()
                 for place, step in enumerate(job.get("steps") or [])
                 if str(step.get("uses", "")).startswith("actions/setup-node@")]
    if not setters or not with_node:
        problems.append("node version check: no workflow sets up Node from the setting, so the check proves nothing")
        return
    name, job_name, place = with_node[0]
    literal = copy.deepcopy(workflows)
    literal[name]["jobs"][job_name]["steps"][place]["with"]["node-version"] = "1.2.3"
    if not node_version_problems(literal):
        problems.append("node version check: a literal node-version pin was not refused")
    lower = copy.deepcopy(workflows)
    lower[name]["jobs"][job_name].setdefault("env", {})[NODE_VERSION_SETTING] = "1.2.3"
    if not node_version_problems(lower):
        problems.append("node version check: a job-level setting of the version was not refused")
    in_step = copy.deepcopy(workflows)
    in_step[name]["jobs"][job_name]["steps"][place].setdefault("env", {})[NODE_VERSION_SETTING] = "1.2.3"
    if not node_version_problems(in_step):
        problems.append("node version check: a step-level setting of the version was not refused")
    if len(setters) > 1:
        moved = copy.deepcopy(workflows)
        moved[setters[0]]["env"][NODE_VERSION_SETTING] = "1.2.3"
        if not node_version_problems(moved):
            problems.append("node version check: the setting moved in one workflow only was not refused")


def reconcile_trace_tests(name: str) -> set[str]:
    path = ROOT / ".github/site/test_reconcile_trace.py"
    if not path.is_file():
        return set()
    return class_tests(path.read_text(encoding="utf-8"), name)


RECONCILER_REF_IF = "github.repository == 'sloik/dodona' && github.ref == 'refs/heads/main'"


def reconciler_job_runs_only_on_main(workflow: dict) -> bool:
    """A dispatch from another branch would run that branch's copy and could take the trace's name."""
    return workflow.get("jobs", {}).get(RECONCILE_JOB, {}).get("if") == RECONCILER_REF_IF


def reconciler_judges_trace_name_provenance(steps: list[dict]) -> bool:
    """Discovery, binding and the recheck all judge the run behind a same-named artifact, not its name."""
    by_id = {step.get("id"): step.get("run", "") for step in steps if step.get("id")}
    discover, bind, recheck = by_id.get("discover", ""), by_id.get("bind", ""), by_id.get("recheck", "")
    return (RECONCILIATION_WORKFLOW in discover and "actions/runs/" in discover
            and "workflow_run.id" in discover and "exit 1" in discover
            and all("workflow_run.id" in run and "actions/runs/" in run for run in (bind, recheck)))


def gap_reconciler_judges_trace_name_provenance() -> None:
    workflow = reconciliation_workflow()
    if workflow is None:
        return
    steps = workflow.get("jobs", {}).get(RECONCILE_JOB, {}).get("steps", [])
    if not reconciler_job_runs_only_on_main(workflow):
        problems.append("trace-reconciliation.yml: the reconciler job must refuse any ref but main (#197)")
    if not reconciler_judges_trace_name_provenance(steps):
        problems.append("trace-reconciliation.yml: discovery, binding and the recheck must judge the run behind "
                        "a same-named trace artifact, and discovery must fail on one the reconciler did not make (#197)")
    required = {"test_a_protected_trace_counts_as_published_or_expired",
                "test_a_same_named_artifact_from_another_run_is_refused_not_counted",
                "test_bind_refuses_a_revision_whose_trace_name_is_taken_by_another_run",
                "test_check_trace_refuses_a_taken_name"}
    if not required <= reconcile_trace_tests("TraceNameProvenance"):
        problems.append("reconciliation: exercise a same-named trace artifact from another run (#197)")
    changed = copy.deepcopy(workflow)
    changed["jobs"][RECONCILE_JOB]["if"] = "github.repository == 'sloik/dodona'"
    if reconciler_job_runs_only_on_main(changed):
        problems.append("the reconciler ref guard accepted a job that runs on any ref")
    for step_id in ("discover", "bind", "recheck"):
        changed = copy.deepcopy(steps)
        for step in changed:
            if step.get("id") == step_id:
                step["run"] = step.get("run", "").replace("actions/runs/", "actions/artifacts/")
        if reconciler_judges_trace_name_provenance(changed):
            problems.append(f"the trace-name provenance guard accepted a {step_id} step that judges names only")


def reconciler_trigger_is_scheduled(workflow: dict) -> bool:
    on = workflow.get("on", {})
    if not isinstance(on, dict):
        return False
    schedule = on.get("schedule", [])
    dispatch = on.get("workflow_dispatch", {})
    sha = dispatch.get("inputs", {}).get("sha", {}) if isinstance(dispatch, dict) else {}
    return (isinstance(schedule, list)
            and any(isinstance(entry, dict) and "cron" in entry for entry in schedule)
            and isinstance(sha, dict) and sha.get("required") is True and sha.get("type") == "string")


def reconciler_never_cancels(workflow: dict) -> bool:
    concurrency = workflow.get("concurrency", {})
    return (isinstance(concurrency, dict) and isinstance(concurrency.get("group"), str)
            and bool(concurrency.get("group")) and concurrency.get("cancel-in-progress") is False)


def reconciler_tests_reconciliation(steps: list[dict], count_index: int) -> bool:
    command = ".venv-examples/bin/python .github/site/test_reconcile_trace.py"
    tests = [index for index, step in enumerate(steps) if command in step.get("run", "").splitlines()]
    return len(tests) == 1 and tests[0] < count_index and not steps[tests[0]].get("continue-on-error")


def reconciler_discovers_protected_runs(steps: list[dict]) -> bool:
    discover = [step for step in steps if step.get("id") == "discover"]
    if len(discover) != 1 or steps.index(discover[0]) != 0:
        return False
    run = discover[0].get("run", "")
    return ("--workflow checks.yml" in run and "--branch main" in run and "--event push" in run
            and "--status success" in run and "--workflow models.yml" in run and "--commit" in run
            and "intent-trace-evidence-" in run and "ready=false" in run and "$GITHUB_STEP_SUMMARY" in run)


def reconciler_binds_before_count(steps: list[dict]) -> bool:
    bind = [step for step in steps if step.get("id") == "bind"]
    count = [step for step in steps if ".github/site/intent_trace_status.py " in step.get("run", "")]
    if len(bind) != 1 or len(count) != 1 or steps.index(bind[0]) >= steps.index(count[0]):
        return False
    run = bind[0].get("run", "")
    return (".github/site/reconcile_trace.py bind" in run and "--commit" in run and "--model-run" in run
            and "--repository-run" in run and "--trace-artifacts" in run and "--out" in run)


def reconciler_rechecks_before_publish(steps: list[dict]) -> bool:
    recheck = [step for step in steps if step.get("id") == "recheck"]
    count = [step for step in steps if ".github/site/intent_trace_status.py " in step.get("run", "")]
    publish = [step for step in steps
               if step.get("with", {}).get("name", "").startswith("intent-trace-evidence-")]
    if (len(recheck) != 1 or len(count) != 1 or len(publish) != 1
            or not steps.index(count[0]) < steps.index(recheck[0]) < steps.index(publish[0])):
        return False
    run = recheck[0].get("run", "")
    return ".github/site/reconcile_trace.py check-trace" in run and "--trace-artifacts" in run and "--sha" in run


def reconciler_publishes_once_when_ready(steps: list[dict]) -> bool:
    count = [step for step in steps if ".github/site/intent_trace_status.py " in step.get("run", "")]
    publish = [step for step in steps
               if step.get("with", {}).get("name", "").startswith("intent-trace-evidence-")]
    if len(count) != 1 or len(publish) != 1:
        return False
    upload = publish[0]
    return (count[0].get("if") == READY_IF and upload.get("if") == READY_IF
            and upload.get("uses", "").startswith("actions/upload-artifact@")
            and DISCOVERED_SHA in upload.get("with", {}).get("name", "")
            and upload["with"].get("path") == "out/intent-trace"
            and upload["with"].get("if-no-files-found") == "error")


def checks_has_no_one_shot_lookup(text: str) -> bool:
    return "intent-trace-evidence" not in text and "gh run list --workflow models.yml" not in text


def gap_combined_trace_reconciles_both_orders() -> None:
    workflow = reconciliation_workflow()
    if workflow is None:
        return
    model_workflow = pinned_workflow_reader()().load((ROOT / ".github/workflows/models.yml").read_text(encoding="utf-8"))
    if model_workflow.get("on", {}).get("push") != {"branches": ["main"]}:
        problems.append("models.yml: start a Model receipt for every protected main push")
        return
    job = workflow.get("jobs", {}).get(RECONCILE_JOB, {})
    steps = job.get("steps", [])
    checks_text = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    failures = []
    if not reconciler_trigger_is_scheduled(workflow):
        failures.append("the reconciler must run on a schedule and accept a required SHA by dispatch")
    if not reconciler_never_cancels(workflow):
        failures.append("the reconciler needs its own concurrency group that never cancels a run in progress")
    if workflow.get("permissions") != {"contents": "read", "actions": "read"}:
        failures.append("the reconciler must run with read-only permissions")
    if not reconciler_discovers_protected_runs(steps):
        failures.append("discovery must filter to protected main runs of both producers by exact SHA and "
                        "explain a waiting revision")
    if not reconciler_binds_before_count(steps):
        failures.append("the reconciler must bind both producers before it counts")
    if not reconciler_rechecks_before_publish(steps):
        failures.append("the reconciler must recheck the trace right before it publishes")
    if not reconciler_publishes_once_when_ready(steps):
        failures.append("the reconciler must publish the SHA-named trace once, and only when a revision is ready")
    if not checks_has_no_one_shot_lookup(checks_text):
        failures.append("checks.yml: the one-shot Model lookup and the old trace job must move to the reconciler")
    cases = reconcile_trace_tests("ReconcileTrace")
    required = {
        "test_refuses_a_model_producer_from_another_revision",
        "test_refuses_a_model_producer_from_another_workflow",
        "test_refuses_a_model_producer_from_another_event",
        "test_refuses_a_failed_model_producer",
        "test_refuses_a_repository_producer_from_another_revision",
        "test_binds_both_producer_run_ids_to_the_revision",
        "test_refuses_a_published_trace",
        "test_refuses_an_expired_trace",
        "test_an_absent_trace_is_reconcilable",
        "test_an_artifact_name_without_the_sha_is_not_this_revision_trace",
        "test_bind_writes_the_producer_binding",
        "test_check_trace_command_refuses_a_published_trace",
        "test_refuses_a_cited_run_that_is_not_a_successful_push_to_main_of_the_checks_workflow",
        "test_refuses_a_citation_for_another_revision_without_a_digest_or_without_its_run",
    }
    if not required <= cases:
        failures.append("reconciliation: exercise both producer bindings, both trace states and the bind command")
    cases = trace_receipt_tests("ReconciledProducers")
    required = {
        "test_inputs_record_both_producer_run_ids",
        "test_refuses_producers_from_another_revision",
        "test_refuses_a_trace_without_producers",
    }
    if not required <= cases:
        failures.append("combined intent trace: bind both producer run identities to the joined report")
    source = ast.parse((ROOT / ".github/site/intent_trace_status.py").read_text(encoding="utf-8"))
    collect, = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == "collect"]
    calls = {node.func.attr for node in ast.walk(collect)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
    calls |= {node.func.id for node in ast.walk(collect)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    if "require_same_citation" not in calls:
        failures.append("combined intent trace: refuse shards cited from another run than the one the producers name")
    if "check_producers_record" not in calls:
        failures.append("combined intent trace: record both producer run identities in the joined report")
    count = [index for index, step in enumerate(steps)
             if ".github/site/intent_trace_status.py " in step.get("run", "")]
    if len(count) != 1 or not reconciler_tests_reconciliation(steps, count[0]):
        failures.append("the reconciler must test the reconciliation code before it counts")
    for failure in failures:
        problems.append(f"trace-reconciliation.yml: {failure}")
    if failures:
        return
    changed = copy.deepcopy(workflow)
    changed["on"] = {"schedule": [{"cron": "37 * * * *"}]}
    if reconciler_trigger_is_scheduled(changed):
        problems.append("the reconciler accepted a schedule without a dispatch SHA")
    changed = copy.deepcopy(workflow)
    changed["concurrency"] = {"group": "trace-reconciliation", "cancel-in-progress": True}
    if reconciler_never_cancels(changed):
        problems.append("the reconciler accepted cancelling a run in progress")
    changed_steps = [step for step in steps if step.get("id") != "discover"]
    if reconciler_discovers_protected_runs(changed_steps):
        problems.append("the reconciler accepted a missing protected-source filter")
    index = next(index for index, step in enumerate(steps) if step.get("id") == "discover")
    changed_steps = steps.copy()
    changed_steps[index] = dict(steps[index], run=steps[index]["run"].replace("--workflow models.yml",
                                                                             "--workflow checks.yml"))
    if reconciler_discovers_protected_runs(changed_steps):
        problems.append("the reconciler accepted discovery without the Model lookup")
    changed_steps = [step for step in steps if step.get("id") != "bind"]
    if reconciler_binds_before_count(changed_steps):
        problems.append("the reconciler accepted counting without binding both producers")
    index = next(index for index, step in enumerate(steps) if step.get("id") == "bind")
    changed_steps = steps.copy()
    changed_steps[index] = dict(steps[index], run=steps[index]["run"].replace("--trace-artifacts", "--trace-artifact"))
    if reconciler_binds_before_count(changed_steps):
        problems.append("the reconciler accepted binding without checking the trace artifact")
    changed_steps = [step for step in steps if step.get("id") != "recheck"]
    if reconciler_rechecks_before_publish(changed_steps):
        problems.append("the reconciler accepted publishing without rechecking the trace")
    upload_index = next(index for index, step in enumerate(steps)
                        if step.get("with", {}).get("name", "").startswith("intent-trace-evidence-"))
    changed_steps = steps.copy()
    changed_steps[upload_index] = steps[upload_index] | {
        "with": dict(steps[upload_index]["with"], name="intent-trace-evidence")}
    if reconciler_publishes_once_when_ready(changed_steps):
        problems.append("the reconciler accepted an artifact name without the SHA")
    changed_steps = steps.copy()
    changed_steps[upload_index] = {key: value for key, value in steps[upload_index].items() if key != "if"}
    if reconciler_publishes_once_when_ready(changed_steps):
        problems.append("the reconciler accepted publishing without the ready condition")
    if checks_has_no_one_shot_lookup(checks_text + "\n  intent-trace-evidence:\n"):
        problems.append("the reconciler accepted a restored one-shot lookup in checks.yml")
    count_index = next(index for index, step in enumerate(steps)
                       if ".github/site/intent_trace_status.py " in step.get("run", ""))
    test_index = next(index for index, step in enumerate(steps)
                      if ".venv-examples/bin/python .github/site/test_reconcile_trace.py" in step.get("run", ""))
    if reconciler_tests_reconciliation(steps[:test_index] + steps[test_index + 1:], count_index - 1):
        problems.append("the reconciler accepted counting without testing the reconciliation code")



def reconciler_uploads_whole_receipt(steps: list) -> bool:
    # The attempt marker is judged by `reconciler_marks_each_attempt` and holds no part of the trace.
    uploads = [step for step in steps if "upload-artifact@" in step.get("uses", "")
               and step.get("with", {}).get("name") != ATTEMPT_ARTIFACT_PREFIX + DISCOVERED_SHA]
    return len(uploads) == 1 and uploads[0].get("with", {}).get("path") == "out/intent-trace"


def gap_combined_trace_publishes_staged_inputs() -> None:
    """Decision 0048 slice 4: the owner rebuilds the staged project from the trace, so collect()
    must publish every staged file and ledger byte with its identity, plus the final request."""
    failures = []
    required = {
        "test_publishes_staged_files_ledgers_and_final_request",
        "test_refuses_a_staged_file_that_replaces_a_commit_file",
        "test_refuses_publishing_the_owner_ledger",
        "test_refuses_a_request_reading_other_ledgers",
        "test_refuses_a_request_that_states_no_clock",
    }
    if not required <= trace_receipt_tests("PublishedTraceInputs"):
        failures.append("combined intent trace: publish staged inputs with refusal controls")
    clock_tests = {"test_reads_the_run_start_as_a_whole_utc_second", "test_refuses_a_missing_or_unclear_clock",
                   "test_collect_refuses_before_reading_anything_without_a_clock"}
    if not clock_tests <= trace_receipt_tests("TraceClock"):
        failures.append("combined intent trace: test that the trace reads its clock strictly (decision 0062)")
    source = ast.parse((ROOT / ".github/site/intent_trace_status.py").read_text(encoding="utf-8"))
    collect, = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == "collect"]
    calls = {node.func.id for node in ast.walk(collect)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    if not {"staged_files", "publish_trace_inputs"} <= calls:
        failures.append("combined intent trace: collect() must publish the staged files it judged")
    if "trace_clock" not in calls:
        failures.append("combined intent trace: collect() must read the trace's clock (decision 0062)")
    workflow = reconciliation_workflow()
    steps = workflow.get("jobs", {}).get(RECONCILE_JOB, {}).get("steps", []) if workflow else []
    if not reconciler_states_its_clock(steps):
        failures.append("trace-reconciliation.yml: give the trace step this run's start as DODONA_TRACE_STARTED_AT")
    else:
        for plant in ("unset", "commit-time"):
            changed = copy.deepcopy(steps)
            count, = [step for step in changed if ".github/site/intent_trace_status.py --artifacts" in step.get("run", "")]
            if plant == "unset":
                del count["env"]["DODONA_TRACE_STARTED_AT"]
            else:
                clock, = [step for step in changed if step.get("id") == "clock"]
                clock["run"] = clock["run"].replace("run_started_at", "head_commit.timestamp")
            if reconciler_states_its_clock(changed):
                failures.append(f"the reconciler's clock check accepted a planted defect: {plant}")
    if not reconciler_uploads_whole_receipt(steps):
        failures.append("trace-reconciliation.yml: upload the whole out/intent-trace receipt")
    else:
        changed = copy.deepcopy(steps)
        upload, = [step for step in changed if step.get("with", {}).get("name", "").startswith("intent-trace-evidence-")]
        upload["with"]["path"] = "out/intent-trace/status.json"
        if reconciler_uploads_whole_receipt(changed):
            failures.append("the reconciler accepted uploading only part of the trace receipt")
    problems.extend(failures)


def reconciler_states_its_clock(steps: list) -> bool:
    """Decision 0062: the trace step's clock is the second this reconciler run started, as GitHub reports it."""
    clocks = [step for step in steps if step.get("id") == "clock"]
    counts = [step for step in steps if ".github/site/intent_trace_status.py --artifacts" in step.get("run", "")]
    if len(clocks) != 1 or len(counts) != 1 or steps.index(clocks[0]) > steps.index(counts[0]):
        return False
    reads = clocks[0].get("run", "")
    return ('actions/runs/$GITHUB_RUN_ID"' in reads and "-q .run_started_at)" in reads
            and 'echo "started=$started" >> "$GITHUB_OUTPUT"' in reads
            and (counts[0].get("env") or {}).get("DODONA_TRACE_STARTED_AT") == "${{ steps.clock.outputs.started }}")


def class_tests(source: str, name: str) -> set[str]:
    """Test methods defined directly in the named test class, so a same-named test elsewhere does not count."""
    classes = [node for node in ast.parse(source).body if isinstance(node, ast.ClassDef) and node.name == name]
    return {node.name for cls in classes for node in cls.body if isinstance(node, ast.FunctionDef)}


def trace_receipt_tests(name: str) -> set[str]:
    return class_tests((ROOT / ".github/site/test_intent_trace_status.py").read_text(encoding="utf-8"), name)


def gap_trace_receipt_tests_are_scoped_to_their_class() -> None:
    planted = ("class Wanted(unittest.TestCase):\n    def test_inside(self):\n        pass\n"
               "class Other(unittest.TestCase):\n    def test_outside(self):\n        pass\n"
               "def test_module_level():\n    pass\n")
    if class_tests(planted, "Wanted") != {"test_inside"}:
        problems.append("combined intent trace: a required receipt test outside its class must not count")


def gap_combined_trace_requires_current_self_status() -> None:
    cases = trace_receipt_tests("SelfStatusReceipt")
    required = {
        "test_counts_the_exact_protected_self_status_result",
        "test_refuses_self_status_from_another_revision",
        "test_refuses_a_different_self_status_preimage",
    }
    if not required <= cases:
        problems.append("combined intent trace: exercise current self-status credit and both source mismatch controls")


def gap_combined_trace_requires_claim_coverage() -> None:
    import intents

    path = ROOT / "intents/0002-kernel-design-is-checked.md"
    _, criteria, _ = intents.read(path)
    criterion = next((item for item in criteria if item["id"] == "1"), {})
    check = "conformance/project/claim-coverage.test.js*"
    if set(criterion.get("checks", [])) != {check, f"out/claim-coverage/{check}"}:
        problems.append("intent 0002 criterion 1 must bind both the standalone and combined claim-coverage checks")
    defects = next((item for item in criteria if item["id"] == "2"), {})
    check = "conformance/project/claim-defects.test.js*"
    models = ["*/mutant_*", "*/unreach_*", "planner/file_costs_reruns", "executor-boundary/assumption_*"]
    if (set(defects.get("checks", [])) != {*models, check, f"out/claim-coverage/{check}"}
            or defects.get("scopes") != {"dodona-claim-coverage": [check],
                                         "dodona-trace-claim-coverage": [f"out/claim-coverage/{check}"],
                                         "dodona": [*models, f"out/claim-coverage/{check}"]}):
        problems.append("intent 0002 criterion 2 must bind the planted-defect cases and both claim-defect checks, "
                        "each in the project that resolves it")
    runs = next((item for item in criteria if item["id"] == "3"), {})
    check = "conformance/project/claim-runs.test.js*"
    models = ["*/design*", "*/reach_*", "kernel/assumption_*", "executor-boundary/restart_design",
              "intent/floor_blocks_weak_grantor"]
    if (set(runs.get("checks", [])) != {*models, check, f"out/claim-coverage/{check}"}
            or runs.get("scopes") != {"dodona-claim-coverage": [check],
                                      "dodona-trace-claim-coverage": [f"out/claim-coverage/{check}"],
                                      "dodona": [*models, f"out/claim-coverage/{check}"]}):
        problems.append("intent 0002 criterion 3 must bind the run cases and both claim-run checks, "
                        "each in the project that resolves it")
    cases = trace_receipt_tests("ClaimCoverageReceipt")
    required = {
        "test_claim_inventory_stages_inputs_under_a_disjoint_binding",
        "test_counts_only_the_exact_claim_coverage_preimage",
        "test_refuses_unearned_claim_coverage_credit",
        "test_claim_defects_stage_every_claimed_case_list",
        "test_counts_only_the_exact_claim_defects_preimage",
        "test_refuses_unearned_claim_defects_credit",
        "test_refuses_claim_defects_credit_shared_with_the_model_binding",
        "test_claim_runs_stage_the_configurations_and_the_intent_they_read",
        "test_counts_only_the_exact_claim_runs_preimage",
        "test_refuses_unearned_claim_runs_credit",
        "test_refuses_claim_runs_credit_shared_with_the_model_binding",
    }
    if not required <= cases:
        problems.append("combined intent trace: exercise disjoint claim inputs and exact sampled claim credit "
                        "for every claim criterion")


def output_trial_staleness(record: dict, output: str, question: str) -> list[str]:
    """What makes a trial record stale: it was made from another question or another output."""
    found = []
    if record.get("question") != question:
        found.append("the trial record asks another question than conformance/project/output_trial.py does")
    if record.get("output") != output:
        found.append("the trial record was made from output the kernels no longer give: run the trial again")
    return found


def gap_output_trial_is_current_and_bound() -> None:
    import importlib.util
    import intents

    spec = importlib.util.spec_from_file_location("output_trial", ROOT / "conformance/project/output_trial.py")
    output_trial = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(output_trial)
    _, criteria, _ = intents.read(ROOT / "intents/0001-dodona.md")
    criterion = next((item for item in criteria if item["id"] == "3"), {})
    check = "conformance/project/output-trial.test.js*"
    combined = f"out/output-trial/{check}"
    if (criterion.get("gate") != "soft" or set(criterion.get("checks", [])) != {check, combined}
            or criterion.get("scopes") != {"dodona-output-trial": [check], "dodona-trace-output-trial": [combined],
                                           "dodona": [combined]}):
        problems.append("intent 0001 criterion 3 must be a soft gate binding the standalone and combined output trial "
                        "checks, each in the project that resolves it")
    source = ast.parse((ROOT / ".github/site/intent_trace_status.py").read_text(encoding="utf-8"))
    collect, = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == "collect"]
    calls = {node.func.id for node in ast.walk(collect) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    if not {"stage_output_trial", "require_output_trial"} <= calls:
        problems.append("combined intent trace: stage and judge the output trial sample")
    if not {"test_output_trial_stages_under_a_disjoint_binding",
            "test_counts_only_the_exact_soft_output_trial_preimage"} <= trace_receipt_tests("OutputTrialReceipt"):
        problems.append("combined intent trace: exercise disjoint output trial staging and exact soft credit")
    # The record must come from the output the kernels give now. Only the JavaScript kernel runs here; the trial
    # tool itself requires both kernels to agree before it asks a model anything.
    try:
        output = output_trial.readout(kernels=output_trial.KERNELS[1:])
        record = json.loads(output_trial.RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        problems.append(f"output trial: the sample project's output or the record cannot be read: {error}")
        return
    problems.extend(f"output trial: {problem}" for problem in output_trial_staleness(record, output, output_trial.QUESTION))
    # Control: a record made from other output is refused.
    if not output_trial_staleness(dict(record, output=output.replace('"i2"', '"i9"', 1)), output, output_trial.QUESTION):
        problems.append("output trial: the staleness control was not refused")


def gap_staged_output_trial_reads_beside_itself() -> None:
    # The combined trace stages the output trial under out/output-trial/ and runs its check from the trace
    # root. A check that reads its record by a path relative to the working directory passes standalone and
    # fails there, which no other check saw (#398). Stage the committed inputs the same way and run them.
    import tempfile

    site = str(ROOT / ".github/site")
    sys.path.insert(0, site)
    try:
        import output_trial_status
    finally:
        sys.path.remove(site)

    def run(drop_record: bool) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory(prefix="dodona-staged-trial-") as work:
            root = pathlib.Path(work)
            for path in output_trial_status.INPUTS:
                if drop_record and path == output_trial_status.RECORD:
                    continue
                target = root / "out/output-trial" / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / path).read_bytes())
            return subprocess.run(["node", "--test", f"out/output-trial/{output_trial_status.TEST}"], cwd=root,
                                  capture_output=True, text=True, timeout=120)

    done = run(drop_record=False)
    if done.returncode != 0:
        tail = (done.stdout + done.stderr).strip().splitlines()[-12:]
        problems.append("output trial: its check fails where the combined trace stages it, under out/output-trial/: "
                        + " | ".join(tail))
    # Control: the same staging without the record must fail, or the run above shows nothing.
    if run(drop_record=True).returncode == 0:
        problems.append("output trial: the staged check passed without its record; the staging control was not refused")


def gap_combined_trace_requires_provider_guide() -> None:
    import intents

    site = ROOT / ".github/site"
    source = ast.parse((site / "intent_trace_status.py").read_text(encoding="utf-8"))
    collect, = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == "collect"]
    calls = {node.func.id for node in ast.walk(collect)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    if not {"stage_provider_guide", "require_provider_guide"} <= calls:
        problems.append("combined intent trace: stage and judge the provider guide samples")
    names = trace_receipt_tests("ProviderGuideReceipt")
    required = {"test_guide_stages_under_a_disjoint_binding", "test_requires_the_current_source_and_both_exact_samples",
                "test_refuses_a_malformed_provider_guide_preimage"}
    if not required <= names:
        problems.append("combined intent trace: exercise the exact provider guide receipt, stale source and "
                        "malformed preimage controls")
    _, criteria, _ = intents.read(ROOT / "intents/0003-a-provider-can-be-written-from-the-documents.md")
    for row, name in zip(criteria[:2], ("provider-wire-examples.test.js", "provider-references.test.js"), strict=True):
        selector = f"conformance/project/{name}*"
        if set(row.get("checks", [])) != {selector, f"out/provider-guide/{selector}"}:
            problems.append(f"intent 0003 criterion {row['id']} needs both provider guide selectors")


def gap_evidence_files_declare_one_test() -> None:
    # The Node provider counts an evidence file only when it declares exactly one top-level test;
    # a second test makes it drop the file, so every criterion naming it would link to nothing.
    import importlib.util

    spec = importlib.util.spec_from_file_location("dodona_node_test_provider", ROOT / "providers/node-test/provider.py")
    provider = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(provider)
    for path in sorted((ROOT / "conformance/project").glob("*.js")):
        relative = path.relative_to(ROOT).as_posix()
        if not provider.TEST_FILE.fullmatch(relative):
            continue
        names, refused = provider.tests_in(path.read_text(encoding="utf-8"))
        if refused or len(names) != 1:
            problems.append(f"{relative}: an evidence file must declare exactly one top-level test the Node "
                            f"provider can read, not {len(names)}")


def gap_combined_trace_requires_platform_vectors() -> None:
    import intents
    import fnmatch

    path = ROOT / "intents/0004-same-answers-on-every-platform.md"
    _, criteria, _ = intents.read(path)
    checks = {"1": "conformance/project/vector-catalogues.test.js*",
              "2": "conformance/project/platform-vectors.test.js*",
              "3": "conformance/project/platform-vectors-windows.test.js*"}
    criteria = {item["id"]: item for item in criteria}
    if any(set(criteria.get(key, {}).get("checks", [])) != {name, f"out/platform-vectors/{name}"}
           or criteria.get(key, {}).get("gate") != "hard" for key, name in checks.items()):
        problems.append("intent 0004 must bind both standalone and combined platform vector checks to its "
                        "three hard criteria")
    # Each pattern must select exactly its own test, so the Windows criterion cannot pass on the
    # Linux and macOS receipts, nor the other way round.
    titles = [f"{check}::{title}"
              for check in ("conformance/project/vector-catalogues.test.js", "conformance/project/platform-vectors.test.js",
                            "conformance/project/platform-vectors-windows.test.js")
              for title in re.findall(r"^test\('([^']+)'", (ROOT / check).read_text(encoding="utf-8"), re.M)]
    chosen = {}
    for key, pattern in checks.items():
        selected = [name for name in titles if fnmatch.fnmatchcase(name, pattern)]
        chosen[key] = selected
        if len(selected) != 1:
            problems.append(f"intent 0004 criterion {key}: its check pattern selects {len(selected)} tests, "
                            "not exactly its own")
    if len({tuple(selected) for selected in chosen.values()}) != len(chosen):
        problems.append("intent 0004: two criteria select the same platform vector test")
    cases = trace_receipt_tests("PlatformVectorReceipt")
    required = {
        "test_platform_vectors_stage_under_a_disjoint_binding",
        "test_counts_only_current_exact_platform_vector_samples",
        "test_refuses_platform_vector_samples_from_another_revision",
        "test_refuses_unearned_platform_vector_credit",
        "test_refuses_a_malformed_platform_vector_preimage",
        "test_refuses_a_trace_without_the_windows_criterion",
    }
    if not required <= cases:
        problems.append("combined intent trace: exercise isolated, current platform vector evidence and refuse a "
                        "malformed preimage")


def gap_combined_trace_requires_mutation_evidence() -> None:
    import intents

    path = ROOT / "intents/0005-a-kernel-can-be-judged.md"
    _, criteria, _ = intents.read(path)
    checks = {
        "1": "conformance/project/model-witnesses.test.js*",
        "2": "conformance/project/provider-outcomes.test.js*",
        "3": "conformance/project/mutation-receipt.test.js*",
    }
    for number, check in checks.items():
        criterion = next((item for item in criteria if item["id"] == number), {})
        if set(criterion.get("checks", [])) != {check, f"out/mutation-evidence/{check}"}:
            problems.append(f"intent 0005 criterion {number} must bind both the standalone and combined "
                            "mutation-evidence checks")
    cases = trace_receipt_tests("MutationEvidenceReceipt")
    required = {
        "test_mutation_evidence_stages_inputs_under_a_disjoint_binding",
        "test_counts_all_three_mutation_criteria_at_sampled_assurance_on_one_revision",
        "test_refuses_a_mutation_receipt_from_another_revision",
        "test_refuses_a_missing_provider_result",
        "test_refuses_a_mutation_obligation_that_did_not_pass",
        "test_refuses_mutation_credit_given_by_another_check",
        "test_refuses_a_malformed_mutation_preimage",
    }
    if not required <= cases:
        problems.append("combined intent trace: exercise disjoint mutation staging, sampled three-criterion credit "
                        "on one revision, and refusal of a wrong-revision receipt, a missing provider result, a "
                        "failed obligation, credit from another check or a malformed preimage")


def gap_counted_evidence_shares_node_pin() -> None:
    workflow = pinned_workflow_reader()().load((ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8"))
    errors = node_fixture_problems(workflow)
    problems.extend(f"checks.yml: {error}" for error in errors)
    if not errors:
        wrong_pin = copy.deepcopy(workflow)
        for step in wrong_pin["jobs"]["vector-evidence"]["steps"]:
            if step.get("uses", "").startswith("actions/setup-node@"):
                step["with"]["node-version"] = "24"
        ignored_mismatch = copy.deepcopy(workflow)
        for step in ignored_mismatch["jobs"]["checks"]["steps"]:
            if step.get("name") == "Check the exact Node fixture runtime":
                step["continue-on-error"] = True
        early_kit = copy.deepcopy(workflow)
        steps = early_kit["jobs"]["checks"]["steps"]
        kit, = [step for step in steps if "tools/run_kit.py -- node" in step.get("run", "")]
        steps.remove(kit)
        steps.insert(0, kit)
        if not all(node_fixture_problems(control) for control in (wrong_pin, ignored_mismatch, early_kit)):
            problems.append("the Node fixture guard accepted a different version, an ignored mismatch, or an early kit run")


def gap_renovate_shadow_requires_exact_receipts() -> None:
    """The Renovate preview must reject incomplete, stale or unrelated workflow evidence."""
    pinned_workflow_reader()
    yaml_root = pathlib.Path(sys.modules["ruamel"].__file__).resolve().parent.parent
    env = {**os.environ, "PYTHONPATH": str(yaml_root)}
    site = ROOT / ".github" / "site"
    cases = (
        [str(site / "test_renovate_shadow.py")],
        [str(site / "test_renovate_preview.py"),
         "RenovatePreviewTests.test_refuses_a_pin_shared_with_an_unrecognized_platform_job"],
    )
    for args in cases:
        result = subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True)
        if result.returncode:
            problems.append("Renovate shadow or shared-setup fixtures failed: " + result.stderr.strip())


def gap_site_executor_keeps_system_root() -> None:
    """The local executor's child environment keeps the Windows runtime root."""
    tests = ROOT / ".github" / "site" / "test_local_executor.py"
    result = subprocess.run([sys.executable, str(tests), "ChildEnvironment"], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        problems.append("site executor child environment failed: " + result.stderr.strip())


def gap_site_locked_node_has_execution_controls() -> None:
    """A staged lock could exist without exercising it through the real executor."""
    tests = ROOT / ".github" / "site" / "test_local_executor.py"
    methods = {node.name for node in ast.walk(ast.parse(tests.read_text(encoding="utf-8")))
               if isinstance(node, ast.FunctionDef)}
    for name in ("test_a_locked_tree_runs_with_its_measured_digest",
                 "test_locked_node_retains_a_declared_directory",
                 "test_locked_node_probe_uses_the_run_environment",
                 "test_locked_node_probes_the_exact_entry",
                 "test_locked_archive_snapshot_is_checked_for_each_run",
                 "test_a_locked_tree_refuses_extra_or_changed_bytes",
                 "test_archive_locked_node_runs_from_its_complete_verified_snapshot",
                 "test_tar_member_node_preserves_archive_provenance_before_running"):
        if name not in methods:
            problems.append(f"site Node lock check missing: {name}")


def gap_recoverable_ledger_writer_is_exercised() -> None:
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    jobs = workflow_jobs(pinned_workflow_reader()().load(workflow))
    steps = [step for step in jobs["checks"]["steps"] if step.get("name") == "Check native filesystem helpers"]
    command = "cargo test --locked --manifest-path kernel/output-reader/Cargo.toml --target-dir kernel/target/output-reader"
    if steps != [{"name": "Check native filesystem helpers", "run": command}]:
        problems.append("checks.yml: the shared native filesystem tests must run for every platform component")
    label = "a lost writer acknowledgment preserves the accepted handle"
    if label not in native_executor_probe_labels():
        problems.append(f"native executor probe is missing {label!r}")
    for directory, judge in (("kernel", "native-executor-recovery-judge"), ("kernel2", "native-executor-recovery")):
        manifest = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))
        if not any(item.get("witness") == f"{judge}: {label}" for item in manifest["defects"]):
            problems.append(f"{directory}: no mutation witness for {label!r}")
    test = ROOT / "kernel/output-reader/tests/ledger_writer.rs"
    if not test.is_file():
        problems.append("recoverable ledger writer process fixtures are missing")

    steps = jobs["checks"]["steps"]
    probes = [step for step in steps if "probe_native_executor_resume.py" in step.get("run", "")]
    writer_argument = "--ledger-writer ${{ matrix.ledger_writer }}"
    if len(probes) != 3 or any(writer_argument not in step["run"] for step in probes):
        problems.append("checks.yml: the configured ledger writer must be exercised through both kernels and the reference host")
    for language in ("rust", "js"):
        mutation_steps = jobs[f"planted-defects-{language}-shards"]["steps"]
        judged = [step for step in mutation_steps if "--witness-log" in step.get("run", "")]
        writer = "kernel/target/output-reader/debug/dodona-ledger-writer"
        if len(judged) != 1 or judged[0].get("env", {}).get("DODONA_LEDGER_WRITER") != writer:
            problems.append(f"checks.yml: the {language} mutation shards must use the recoverable writer")


def gap_owner_delivery_uses_the_reviewed_ledger_head() -> None:
    """The terminal append must carry the head displayed for owner review."""
    import confirm

    identity = "sha256:" + "1" * 64
    record = {"kind": "delivery", "body": {"intent": "i1", "delivered_at": 1}}
    review = (record, {"owner": "owner"})
    with tempfile.TemporaryDirectory() as work:
        root = pathlib.Path(work).resolve()
        ledger = root / "owner.ledger"
        ledger.touch()
        request = root / "request.json"
        request.write_text(json.dumps({"root": str(root), "owner_ledger": ledger.name, "as_of": 2}), encoding="utf-8")
        args = argparse.Namespace(native_request=request, delivered_at=1, as_of=None, kernel=["kernel"], intent="i1")
        with patch.object(confirm, "delivery_ledger_head", return_value=identity), \
                patch.object(confirm, "preview_delivery", return_value=review), \
                patch.object(confirm.host, "kernel", return_value={"appended": identity}) as append, \
                patch("builtins.input", return_value="i1"), contextlib.redirect_stdout(io.StringIO()):
            result = confirm.record_delivery_at_terminal(args)
        expected = {"ledger": str(ledger), "wait_ms": 5000, "if_previous": identity, **record}
        if result != 0 or append.call_count != 1 or append.call_args.args != (args.kernel, "ledger-append", expected):
            problems.append("the owner delivery must append against the reviewed ledger head")


REVIEWER_DELIVERY_PLANTS = {
    "a confirmation already committed can be delivered":
        ("    if any(confirms(entry) for entry in committed):", "    if False:"),
    "any session's confirmation can be delivered":
        ('    if not isinstance(actor, dict) or actor.get("session") != "reviewers:" + "+".join(reviewers):',
         "    if False:"),
}
REVIEWER_DELIVERY_CLOCK_PLANT = ("    if not whole_second(delivered):", "    if False:")


def gap_reviewers_delivery_refusals_can_fail() -> None:
    """Decision 0062: the reviewers' delivery refuses another session's confirmation and one already committed.
    Each refusal is shown working on the real tool and shown failing on a planted copy that drops it."""
    import confirm

    tests = class_tests((ROOT / "tools/check_repo.py").read_text(encoding="utf-8"), "TraceDeliveryTests")
    required = {"test_refuses_a_confirmation_other_reviewers_made",
                "test_refuses_a_confirmation_already_committed_at_the_traced_commit",
                "test_refuses_in_the_flow_a_confirmation_the_traced_commit_already_holds",
                "test_refuses_a_trace_that_states_no_clock",
                "test_records_the_delivery_at_the_trace_clock_against_the_reviewed_head"}
    if not required <= tests:
        problems.append("confirm.py: test the reviewers' delivery refusals (decision 0062)")
    reviewers = ["purpose-session", "checks-session"]
    ours = {"ticket": "t", "actor": {"id": "owner", "session": "reviewers:purpose-session+checks-session"}}
    theirs = {"ticket": "t", "actor": {"id": "owner", "session": "terminal-1"}}
    cases = {"a confirmation already committed can be delivered":
             ([{"kind": "act", "body": ours}], [{"kind": "act", "body": ours}], ours),
             "any session's confirmation can be delivered": ([{"kind": "act", "body": theirs}], [], theirs)}
    source = (ROOT / "tools/confirm.py").read_text(encoding="utf-8")
    for plant, (find, replace) in REVIEWER_DELIVERY_PLANTS.items():
        entries, committed, body = cases[plant]
        identity = confirm.canonical.identity(body)
        if confirm.reviewers_delivery_problem(entries, committed, identity, reviewers) is None:
            problems.append(f"confirm.py: the reviewers' delivery accepted what 0062 refuses: {plant}")
        if source.count(find) != 1:
            problems.append(f"confirm.py: the planted defect no longer applies: {plant}")
            continue
        planted = types.ModuleType("planted_confirm")
        planted.__dict__["__file__"] = str(ROOT / "tools/confirm.py")
        exec(compile(source.replace(find, replace), "planted_confirm", "exec"), planted.__dict__)
        if planted.reviewers_delivery_problem(entries, committed, identity, reviewers) is not None:
            problems.append(f"confirm.py: the planted defect did not take effect: {plant}")
    # The third refusal: a trace that states no clock. The flow must take its time from it, and nowhere else.
    if "delivered = trace_delivery_clock(request)" not in inspect.getsource(confirm.record_trace_delivery):
        problems.append("confirm.py: the reviewers' delivery no longer takes its time from trace_delivery_clock")
    for request in ({}, {"as_of": 1.5}, {"as_of": True}, {"as_of": -1}):
        try:
            confirm.trace_delivery_clock(request)
        except confirm.DeliveryRefused:
            continue
        problems.append(f"confirm.py: the reviewers' delivery accepted what 0062 refuses: a trace whose request is {request}")
    find, replace = REVIEWER_DELIVERY_CLOCK_PLANT
    if source.count(find) != 1:
        problems.append("confirm.py: the planted defect no longer applies: a trace without a clock can be delivered")
    else:
        planted = types.ModuleType("planted_confirm")
        planted.__dict__["__file__"] = str(ROOT / "tools/confirm.py")
        exec(compile(source.replace(find, replace), "planted_confirm", "exec"), planted.__dict__)
        try:
            planted.trace_delivery_clock({})
        except planted.DeliveryRefused:
            problems.append("confirm.py: the planted defect did not take effect: a trace without a clock can be delivered")


MATCH_ACT_PLANTS = {
    "a pairing that does not resolve": ("    if unresolved:", "    if False:"),
    "a pairing listed twice": ("    if twice:", "    if False:"),
    "a session that already has an act for the pairing": ("    if again:", "    if False:"),
    "an intent without a confirmation that counts": ("    if not confirmed:", "    if False:"),
    "an earlier act for a pairing the file leaves out": ("    if left:", "    if False:"),
}


ATTEMPT_PLANTS = {
    "a second valid review of an unchanged criterion": ("    if second is not None:", "    if False:"),
    "a review the list leaves out": ("    if unlisted:", "    if False:"),
}


def gap_a_second_valid_review_is_refused() -> None:
    """Decision 0069: a confirming review is not repeated until it gives the wanted answer. The recording tool
    refuses a list of attempts that names a second valid review for one role and an unchanged criterion. Each
    refusal is shown working on the real tool and shown failing on a planted copy that drops it, and the two
    reviews the rule allows are shown to pass."""
    import confirm

    tests = class_tests((ROOT / "tools/check_repo.py").read_text(encoding="utf-8"), "AttemptListTests")
    required = {"test_the_preview_shows_every_listed_attempt_beside_the_two_reviews",
                "test_refuses_a_second_valid_review_of_an_unchanged_criterion",
                "test_a_changed_criterion_may_be_reviewed_again",
                "test_a_review_of_the_pairings_alone_is_no_second_review",
                "test_refuses_a_list_without_one_of_the_two_reviews",
                "test_refuses_a_list_of_another_shape",
                "test_planted_defect_without_the_refusal_a_second_review_is_recorded"}
    if not required <= tests:
        problems.append(f"confirm.py: test the list of attempts (decision 0069): {sorted(required - tests)}")
    if not hasattr(confirm, "attempts_problem"):
        problems.append("confirm.py: nothing refuses a second valid review for the same role (decision 0069)")
        return
    now, old = "sha256:" + "a" * 64, "sha256:" + "b" * 64
    sessions, reports = ["p", "c2"], ["https://example.invalid/p", "https://example.invalid/c2"]

    def attempt(role: str, session: str, written: str, ended: str = "valid") -> dict:
        return {"role": role, "session": session, "report": f"https://example.invalid/{session}", "ended": ended,
                "judged": {"1": written}}

    both = [attempt("purpose", "p", now), attempt("checks", "c2", now)]
    allowed = {"no other attempt": both,
               "an earlier review of words since changed": [*both, attempt("checks", "c1", old)],
               "an earlier attempt that was discarded": [*both, attempt("checks", "c1", now, "discarded")],
               "a review of the pairings alone": [*both, attempt("pairings", "c1", now)]}
    for name, listed in allowed.items():
        if (problem := confirm.attempts_problem(listed, {"1": now}, sessions, reports)) is not None:
            problems.append(f"confirm.py: a list 0069 allows was refused ({name}): {problem}")
    refused = {"a second valid review of an unchanged criterion": [*both, attempt("checks", "c1", now)],
               "a review the list leaves out": both[:1]}
    source = (ROOT / "tools/confirm.py").read_text(encoding="utf-8")
    for plant, (find, replace) in ATTEMPT_PLANTS.items():
        if confirm.attempts_problem(refused[plant], {"1": now}, sessions, reports) is None:
            problems.append(f"confirm.py: a list of attempts was accepted with {plant}")
        if source.count(find) != 1:
            problems.append(f"confirm.py: the planted defect no longer applies: {plant}")
            continue
        planted = types.ModuleType("planted_confirm")
        planted.__dict__["__file__"] = str(ROOT / "tools/confirm.py")
        exec(compile(source.replace(find, replace), "planted_confirm", "exec"), planted.__dict__)
        if planted.attempts_problem(refused[plant], {"1": now}, sessions, reports) is not None:
            problems.append(f"confirm.py: the planted defect did not take effect: {plant}")
    stated = {"records/README.md": ("--attempts FILE", "**The first valid review for a role stands**",
                                    "never by another reviewer", "cannot tell whether the list is complete"),
              "records/confirmation-brief.md": ("--attempts FILE", "say what is wrong with it", "not given an earlier attempt's verdicts")}
    for name, phrases in stated.items():
        text = (ROOT / name).read_text(encoding="utf-8")
        problems.extend(f"{name}: does not state {phrase!r} (decision 0069)" for phrase in phrases if phrase not in text)


def gap_match_acts_refusals_can_fail() -> None:
    """Decision 0073: the checks reviewer's file becomes match-check acts, one for each pairing it lists.
    Each refusal is shown working on the real tool and shown failing on a planted copy that drops it."""
    import confirm

    tests = class_tests((ROOT / "tools/check_repo.py").read_text(encoding="utf-8"), "MatchActTests")
    required = {"test_a_confirmation_and_its_acts_are_recorded_together_and_a_kernel_counts_them",
                "test_a_pairing_the_file_leaves_out_stays_at_self_and_is_named_before_the_write",
                "test_refuses_without_a_session_or_a_report",
                "test_refuses_a_file_that_leaves_out_a_pairing_an_earlier_act_counts_for",
                "test_an_earlier_act_is_found_by_its_target_and_not_by_its_lineage",
                "test_refuses_a_file_with_anything_but_an_intent_and_its_pairings",
                "test_a_failure_part_way_through_writes_nothing",
                "test_a_ledger_changed_or_locked_meanwhile_is_left_alone",
                "test_a_lock_the_system_denies_while_it_is_being_removed_counts_as_held",
                "test_planted_defect_an_act_for_a_pairing_the_file_does_not_list_is_refused",
                "test_planted_defect_without_the_kernels_reading_the_unlisted_act_is_written",
                "test_planted_defect_without_the_refusal_about_earlier_acts_the_intent_is_confirmed_again"}
    if not required <= tests:
        problems.append(f"confirm.py: test the recording of match-check acts (decision 0073): {sorted(required - tests)}")
    if not hasattr(confirm, "matches_problem"):
        problems.append("confirm.py: nothing records the checks reviewer's match-check acts (decision 0073)")
        return
    # The target both kernels already count, not one this check works out for itself.
    case = json.loads((ROOT / "conformance/kernel/status/a_match_check_is_found_by_its_target_alone.json").read_text(encoding="utf-8"))
    counted = case["steps"][1]["do"]["append"]["body"]["target"]
    if confirm.pairing_target("i1", "c1", "ob-a") != counted:
        problems.append("confirm.py: a match-check act's target is not the one the conformance kit's kernels count")
    one, two = ("1", "tests/a::one"), ("1", "tests/a::two")
    none = {one: "self", two: "self"}
    earlier = [{"target": confirm.pairing_target("0001", *one), "actor": {"session": "checks-session"}}]
    cases = {"a pairing that does not resolve": (none, [("9", one[1])], [], True),
             "a pairing listed twice": (none, [one, one], [], True),
             "a session that already has an act for the pairing": ({**none, one: "helper"}, [one], earlier, True),
             "an intent without a confirmation that counts": (none, [one], [], False),
             "an earlier act for a pairing the file leaves out": ({**none, two: "helper"}, [one], [], True)}
    if confirm.matches_problem("0001", none, [one, two], [], "checks-session", True) is not None:
        problems.append("confirm.py: a sound file of pairings was refused")
    source = (ROOT / "tools/confirm.py").read_text(encoding="utf-8")
    for plant, (find, replace) in MATCH_ACT_PLANTS.items():
        levels, listed, acts, confirmed = cases[plant]
        if confirm.matches_problem("0001", levels, listed, acts, "checks-session", confirmed) is None:
            problems.append(f"confirm.py: the match-check acts were accepted for what 0073 refuses: {plant}")
        if source.count(find) != 1:
            problems.append(f"confirm.py: the planted defect no longer applies: {plant}")
            continue
        planted = types.ModuleType("planted_confirm")
        planted.__dict__["__file__"] = str(ROOT / "tools/confirm.py")
        exec(compile(source.replace(find, replace), "planted_confirm", "exec"), planted.__dict__)
        if planted.matches_problem("0001", levels, listed, acts, "checks-session", confirmed) is not None:
            problems.append(f"confirm.py: the planted defect did not take effect: {plant}")


def gap_authored_schedules_have_named_witnesses() -> None:
    """An owner grant must set a complete schedule and require a fresh observation."""
    names = {f"status: {plant}" for plant in (
        "an amended deferred gate can discard its schedule",
        "an authored deferred limit accepts noncanonical days",
        "an observation ignores the current schedule grant",
        "an observation entered before its schedule grant can close",
    )}
    for folder in ("kernel", "kernel2"):
        cases = json.loads((ROOT / folder / "defects.json").read_text(encoding="utf-8"))["defects"]
        missing = sorted(names - {case["name"] for case in cases if case.get("witness")})
        if missing:
            problems.append(f"{folder}: missing authored schedule plants: {', '.join(missing)}")


def gap_dated_observations_have_named_witnesses() -> None:
    """Closing a dated gate requires the exact target, its time window and the policy floor."""
    names = {f"status: {plant}" for plant in (
        "a deferred observation ignores its exact target",
        "a deferred observation disregards its due date",
        "a closed deferred gate ignores its separation floor",
        "a deferred observation ignores its fact source",
        "a deferred observation disregards the report clock",
        "a deferred act before delivery can close",
    )}
    for folder in ("kernel", "kernel2"):
        cases = json.loads((ROOT / folder / "defects.json").read_text(encoding="utf-8"))["defects"]
        missing = sorted(names - {case["name"] for case in cases if case.get("witness")})
        if missing:
            problems.append(f"{folder}: missing dated observation plants: {', '.join(missing)}")


def gap_owner_delivery_binding_has_a_named_witness() -> None:
    """An owner cannot review a delivery against an ambiguous confirmation or receipt."""
    name = "status: a deferred schedule loses the first owner delivery binding"
    witness = "status/owner_record_binding_uses_the_first_delivery_even_before_its_time"
    for folder, prefix in (("kernel", ""), ("kernel2", "run_kit: ")):
        manifest = ROOT / folder / "defects.json"
        if not any(item["name"] == name and item.get("witness") == prefix + witness
                   for item in json.loads(manifest.read_text(encoding="utf-8"))["defects"]):
            problems.append(f"{folder}: an owner delivery needs a named first-record binding plant")


def gap_deferred_deadlines_are_exercised() -> None:
    """Check that the deadline has a clock, the original delivery and the applicable policy."""
    root = ROOT / "conformance/kernel/status"
    probes = {
        "a_delivery_needs_the_current_owner_confirmation": "unrecorded",
        "a_recorded_delivery_reaches_the_deadline_inclusively": "pending",
        "a_report_without_a_clock_shows_the_due_date": "clock_missing",
        "an_open_observation_becomes_overdue": "overdue",
        "a_later_delivery_cannot_backdate_the_open_observation": "unrecorded",
        "the_policy_can_refuse_a_long_deferred_limit": "policy_blocked",
    }
    plants = {f"status: {plant}" for plant in (
        "a deferred deadline is overdue at equality",
        "a delivery can cite the wrong confirmation",
        "a later delivery can replace the first",
        "a deferred schedule ignores its policy limit",
    )}
    for name, state in probes.items():
        path = root / (name + ".json")
        if not path.is_file():
            problems.append(f"missing deferred deadline scenario: {name}")
            continue
        result = json.loads(path.read_text(encoding="utf-8"))["steps"][-1]["expect"]
        if result["intents"]["i1"]["deferred_schedule"]["c2"]["state"] != state:
            problems.append(f"{name}: must exercise deferred deadline state {state}")
    for kernel in ("kernel", "kernel2"):
        cases = json.loads((ROOT / kernel / "defects.json").read_text(encoding="utf-8"))["defects"]
        missing = sorted(plants - {case["name"] for case in cases})
        if missing:
            problems.append(f"{kernel}: missing deferred deadline plants: {', '.join(missing)}")


def gap_dated_deferred_baselines_are_exercised() -> None:
    """A dated observation must bind the agreed schedule and stay open without observation evidence."""
    root = ROOT / "conformance/kernel/status"
    probes = {
        "a_current_deferred_schedule_stays_open_after_ordinary_evidence": "delivered",
        "a_direct_edit_to_the_deferred_limit_voids_confirmation": "draft",
    }
    for name, verdict in probes.items():
        path = root / (name + ".json")
        if not path.is_file():
            problems.append(f"missing dated deferred scenario: {name}")
            continue
        result = json.loads(path.read_text(encoding="utf-8"))["steps"][-1]["expect"]
        if result["intents"]["i1"]["status"] != verdict or result["project"].get("deferred_unresolved") is not True:
            problems.append(f"dated deferred scenario no longer judges its open schedule: {name}")
    plants = {
        "status: a baseline leaves out the deferred timing fields",
        "status: an ordinary check closes a dated deferred observation",
    }
    for kernel in ("kernel", "kernel2"):
        cases = json.loads((ROOT / kernel / "defects.json").read_text(encoding="utf-8"))["defects"]
        missing = sorted(plants - {case["name"] for case in cases})
        if missing:
            problems.append(f"{kernel}: missing dated deferred plants: {', '.join(missing)}")


def gap_sampling_policy_floors_are_exercised() -> None:
    """Compare exact agreement and keep policy-blocked samples out of dispatch."""
    required = {
        "status: a sample takes fewer than the policy minimum runs",
        "status: a sample takes less than the policy minimum agreement",
        "status: rounding lets a sample reach the policy floor",
    }
    for path in ("kernel/defects.json", "kernel2/defects.json"):
        manifest = json.loads((ROOT / path).read_text(encoding="utf-8"))["defects"]
        registered = {defect["name"] for defect in manifest}
        for name in sorted(required - registered):
            problems.append(f"{path}: no kernel plant for {name}")


def gap_varying_dispatch_retains_assignments() -> None:
    """Observe the durable assignment inside each executor invocation."""
    cases = json.loads((ROOT / "conformance/project/run-cases.json").read_bytes())["cases"]
    expected = {
        "run records a distinct slot on each invocation until its sample is complete": ([1, 2], 2),
        "run resumes the same slot after an unavailable sample": ([1, 1], 0),
    }
    found = {case["name"]: (case["expect"].get("sample_slots"), case["expect"].get("sample_results", 2))
             for case in cases if case["name"] in expected and case.get("executor", {}).get("observe_ledger")}
    if found != expected:
        problems.append("varying dispatch needs cases for a new slot and the same slot after unavailability")


def gap_varying_receipts_follow_current_assignments() -> None:
    """Count evidence only for the confirmed plan, after assignment, and once per receipt."""
    required = {
        "status: a sample result arrives before its assignment",
        "status: an assignment predates confirmation",
        "status: an execution receipt fills two slots",
        "status: a sample assignment crosses check targets",
    }
    for path in ("kernel/defects.json", "kernel2/defects.json"):
        manifest = json.loads((ROOT / path).read_text(encoding="utf-8"))["defects"]
        registered = {defect["name"] for defect in manifest}
        for name in sorted(required - registered):
            problems.append(f"{path}: no kernel plant for {name}")


def gap_varying_criterion_cannot_reuse_an_ordinary_pass() -> None:
    """The native fixture holds a current ordinary pass while a declared varying link stays pending."""
    cases = json.loads((ROOT / "conformance" / "project" / "cases.json").read_text(encoding="utf-8"))["cases"]
    name = "runs that must agree keep the project from passing"
    case = next((case for case in cases if case["name"] == name), {})
    expect = case.get("expect", {})
    if expect.get("status") != {"obligations": {"o1": "passed"}, "intents": {"i1": "open"}, "project": "unknown"}:
        problems.append("native varying conformance must keep the intent open despite an ordinary pass")
    scenario = "status/a_varying_gate_does_not_count_an_ordinary_pass"
    path = ROOT / "conformance" / "kernel" / f"{scenario}.json"
    if not path.is_file():
        problems.append("varying conformance needs its ordinary-pass scenario")
    for directory, witness in (("kernel", scenario), ("kernel2", f"run_kit: {scenario}")):
        plants = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        if not any(plant["name"] == "status: an ordinary pass fulfils a criterion with planned samples"
                   and plant.get("witness") == witness for plant in plants):
            problems.append(f"{directory} must name the first judge of the pending varying criterion")



def gap_native_touch_report_preserves_definition_scope() -> None:
    """The native project fixture distinguishes bindings that use the same local definition name."""
    cases = json.loads((ROOT / "conformance" / "project" / "cases.json").read_text(encoding="utf-8"))["cases"]
    name = "native status reports binding-scoped definition collisions"
    case = next((case for case in cases if case["name"] == name), {})
    want = {"collisions": [{"binding": "definitions", "definition": "api", "intents": ["i1", "i2"]}],
            "unresolved": [{"intent": "i1", "reference": "missing/"}]}
    if case.get("expect", {}).get("touch_collisions") != want:
        problems.append("native conformance must check binding-scoped collisions and unresolved touch references")
    run_cases = json.loads((ROOT / "conformance" / "project" / "run-cases.json").read_text(encoding="utf-8"))["cases"]
    run = next((case for case in run_cases if case["name"] == "native run preserves the definition collision report"), {})
    if run.get("expect", {}).get("touch_collisions") != want:
        problems.append("native run conformance must preserve the same definition collision report after ledger updates")
    for directory, prefix in (("kernel", "status-judge"), ("kernel2", "run_status_cases")):
        plants = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        if not any(plant.get("witness") == f"{prefix}: {name}" for plant in plants):
            problems.append(f"{directory} has no planted defect for native definition scope")



def gap_model_definition_binding_can_be_indexed() -> None:
    """The configured checker must answer its definition.index exchange."""
    from check_examples import definition_index_problems

    problems.extend(definition_index_problems())


def gap_shipped_providers_keep_the_session_rules() -> None:
    """The four shipped providers answered a hello offering no version they speak, and
    two printed answers longer than max_line_bytes (issue 418). Each must exit without
    answering when hello offers no version it speaks, check a line against
    max_line_bytes before writing it, and answer a request whose answer would not fit
    with a short error (code internal) under the request's id, then go on serving.
    The guide and the protocol must say what to send, since no document did. One planted provider per rule, wrong in that one way only, must draw
    that rule's finding from the same judge and no other."""
    def judge_text(where: str, text: str) -> list[str]:
        if "an answer that would not fit" not in text.lower() or "max_line_bytes" not in text:
            return [f"{where}: does not say what a provider sends when an answer "
                    "would not fit max_line_bytes"]
        return []

    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    protocol = (ROOT / "protocol" / "README.md").read_text(encoding="utf-8")
    for where, text in (("guide", guide), ("protocol", protocol)):
        problems.extend(judge_text(where, text))
    dropped = guide.lower().replace("an answer that would not fit", "a long answer")
    if not judge_text("guide", dropped):
        problems.append("session-rules check: a guide that drops the too-long answer "
                        "rule was not refused")

    ident = "sha256:" + "0" * 64
    requests = {
        "providers/intents/provider.py": {"capability": "intent.index", "body": {
            "binding": "intents", "obligations": [],
            "files": [{"path": "intents/0001-probe.md", "identity": ident}]}},
        "providers/node-test/provider.py": {"capability": "obligation.enumerate", "body": {
            "binding": "tests", "definitions": [],
            "files": [{"path": "a.test.js", "identity": ident}] + [
                {"path": f"lib/file-{n:02d}.js", "identity": ident} for n in range(40)]}},
        "providers/tlc/provider.py": {"capability": "obligation.enumerate", "body": {
            "binding": "models", "definitions": [],
            "files": [{"path": "model/expected.json", "identity": ident},
                      {"path": "model/M.tla", "identity": ident}] + [
                {"path": f"model/c{n}.cfg", "identity": ident} for n in range(30)]}},
        "providers/tlc/definition_index.py": {"capability": "definition.index", "body": {
            "binding": "models",
            "files": [{"path": f"model/file-{n:02d}.tla", "identity": ident}
                      for n in range(20)]}},
    }

    def session(program: pathlib.Path, work: pathlib.Path, sent: list[dict]):
        run = subprocess.run([sys.executable, str(program)], cwd=work, timeout=15,
                             input="".join(json.dumps(m) + "\n" for m in sent).encode(),
                             capture_output=True)
        lines = run.stdout.splitlines()
        return run.returncode, lines, [json.loads(line) for line in lines]

    def judge(program: pathlib.Path, work: pathlib.Path, request: dict) -> list[tuple[str, str]]:
        found = []
        hello = lambda offered: {"type": "hello", "protocol": offered, "echo": "x",
                                 "limits": {"max_line_bytes": 1024, "deadline_ms": 10000}}
        code, lines, _ = session(program, work, [hello(["9.9"]), {"type": "shutdown"}])
        if lines or code != 0:
            found.append(("silent-exit",
                          f"a hello offering no version it speaks got {len(lines)} "
                          f"line(s) and exit {code}, not a silent exit"))
        sent = [hello(["9.9", "0.2"]),
                {"type": "request", "id": "1", "deadline_ms": 10000, **request},
                {"type": "request", "id": "2", "deadline_ms": 10000,
                 "capability": "nope", "body": {}},
                {"type": "shutdown"}]
        code, lines, answers = session(program, work, sent)
        if code != 0 or len(answers) != 3:
            found.append(("session-shape",
                          f"the session did not answer manifest, the too-long request "
                          f"and one more request (exit {code}, {len(answers)} lines)"))
            return found
        if any(len(line) > 1024 for line in lines):
            found.append(("line-length",
                          f"printed a line longer than max_line_bytes "
                          f"({max(len(line) for line in lines)} > 1024)"))
        manifest, refused, after = answers
        if manifest.get("type") != "manifest" \
                or manifest.get("manifest", {}).get("protocol") != "0.2":
            found.append(("manifest",
                          "a hello offering 0.2 among others got no manifest naming 0.2"))
        if refused.get("type") != "error" or refused.get("id") != "1" \
                or refused.get("code") != "internal" \
                or "max_line_bytes" not in str(refused.get("detail", "")):
            found.append(("short-error",
                          f"an answer that would not fit got {refused.get('type')}/"
                          f"{refused.get('code')} under id {refused.get('id')}, not a "
                          "short internal error under the request's id"))
        if after.get("type") != "error" or after.get("id") != "2" \
                or after.get("code") != "unsupported":
            found.append(("session-continues",
                          "the session did not go on after the too-long answer"))
        return found

    with tempfile.TemporaryDirectory(prefix="dodona-provider-session-") as work:
        root = pathlib.Path(work)
        (root / "intents").mkdir()
        criterion = [{"id": "1", "words": "w", "gate": "hard", "checks": ["x"]}]
        table = ("<!-- criteria: written by tools/intents.py from the front matter; "
                 "do not edit -->\n| # | Criterion | Gate | Checked by | Observed "
                 "after delivery |\n|---|---|---|---|---|\n"
                 "| 1 | w | hard | checks named `x` |  |\n<!-- end of criteria -->\n")
        (root / "intents" / "0001-probe.md").write_text(
            '---\nid: "0001"\ntitle: Sample\nowner: owner\nworker: worker\ncriteria: '
            + json.dumps(criterion) + "\n---\n\n# Sample\n\n" + "word " * 400
            + "\n\n## Criteria\n\n" + table, encoding="utf-8")
        (root / "a.test.js").write_text("test('t', () => {});\n", encoding="utf-8")
        (root / "model").mkdir()
        (root / "model" / "M.tla").write_text("---- MODULE M ----\n====\n",
                                             encoding="utf-8")
        for n in range(30):
            (root / "model" / f"c{n}.cfg").write_text("", encoding="utf-8")
        (root / "model" / "expected.json").write_text(json.dumps({
            "model": "M", "arguments": [],
            "cases": [{"config": f"c{n}.cfg", "expect": "no-violation"}
                      for n in range(30)]}), encoding="utf-8")
        for name, request in requests.items():
            try:
                problems.extend(f"{name}: {message}"
                                for _rule, message in judge(ROOT / name, root, request))
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                problems.append(f"{name}: the session check did not complete: {error}")
        # Controls: one planted provider per rule, wrong in that one way only, and
        # the finding must name that rule -- a provider breaking two rules at once
        # would still be refused if either rule were lost.
        template = (
            "import json, sys\n"
            "def send(message):\n"
            "    print(json.dumps(message), flush=True)\n"
            "for line in sys.stdin:\n"
            "    message = json.loads(line)\n"
            "    if message.get('type') == 'hello':\n"
            "        if '0.2' not in message.get('protocol', [])"
            " and DEFECT != 'answers-any-hello':\n"
            "            sys.exit(0)\n"
            "        send({'type': 'manifest', 'echo': message.get('echo'), 'manifest':"
            " {'protocol': '9.9' if DEFECT == 'wrong-manifest' else '0.2'}})\n"
            "    elif message.get('type') == 'request' and message.get('id') == '1':\n"
            "        detail = 'answer exceeds max_line_bytes'\n"
            "        if DEFECT == 'long-line':\n"
            "            detail += ' ' + 'x' * 2000\n"
            "        send({'type': 'error',"
            " 'id': '9' if DEFECT == 'wrong-answer' else '1',"
            " 'code': 'internal', 'detail': detail})\n"
            "        if DEFECT == 'stops-after':\n"
            "            sys.exit(0)\n"
            "    elif message.get('type') == 'request':\n"
            "        send({'type': 'error', 'id': message.get('id'),"
            " 'code': 'internal' if DEFECT == 'wrong-next-answer' else 'unsupported',"
            " 'detail': 'no'})\n")
        for defect, rule in (("answers-any-hello", "silent-exit"),
                             ("wrong-manifest", "manifest"),
                             ("long-line", "line-length"),
                             ("wrong-answer", "short-error"),
                             ("stops-after", "session-shape"),
                             ("wrong-next-answer", "session-continues")):
            planted = root / f"planted-{defect}.py"
            planted.write_text(f"DEFECT = {defect!r}\n" + template, encoding="utf-8")
            rules = [found for found, _message in
                     judge(planted, root, requests["providers/tlc/definition_index.py"])]
            if rules != [rule]:
                problems.append(f"session-rules check: a provider wrong only by "
                                f"{defect} drew findings {rules}, not [{rule!r}] alone")

def gap_file_level_definitions_are_stated() -> None:
    """File-level definitions for a non-TLC tool were deferred outside the folder (issue 274,
    point 16): the guide gave three of the five fields and sent the reader to the model file
    index provider for the rest, so an author with only `protocol/` and `docs/` could not tell
    the `depends_on` and `granularity` values, that `rejected` stays empty, what the host
    refuses, or what the fallback costs. The shipped file index already answers one definition
    per claimed file with the path as name, the supplied identity, no dependencies,
    `granularity` `"file"` and that one path materialising it, in path order. The guide and
    the `definition` schema descriptions must state that whole shape, with no deferral to a
    file outside the folder."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    definition = schema["$defs"]["definition"]["properties"]
    descriptions = [definition[field].get("description", "")
                    for field in ("name", "identity", "depends_on", "granularity", "files")]

    def guide_problems(text: str) -> list[str]:
        wanted = ("index at file level instead", "not specific to any one tool",
                  "needs no tool", "does not read the files",
                  "exactly one definition per claimed file", "covering every claimed file once",
                  "`name` is the file path exactly", "copied from the request",
                  "`depends_on` is `[]`", '`granularity` is `"file"`',
                  "`files` is `[path]`", "in path order", "`rejected` as `[]`",
                  "nothing to parse", "`bad-answer`", "`definition-index-incomplete`",
                  "identity changes whenever any byte", "no semantic dependencies")
        found = [f"guide: does not state {phrase!r} for file-level definitions"
                 for phrase in wanted if phrase not in text.lower()]
        if "../providers/tlc/definition_index.py" in text:
            found.append("guide: defers file-level definitions to a file outside the folder")
        return found

    def description_problems(texts: list[str]) -> list[str]:
        wanted = (("at file granularity the name is the file path",),
                  ("at file granularity it is copied",),
                  ("at file granularity it is empty",),
                  ("one definition per claimed file", "depends_on is empty"),
                  ("at file granularity it holds exactly the one claimed path",))
        return [f"schema description: does not state {phrase!r} for file-level definitions"
                for text, phrases in zip(texts, wanted) for phrase in phrases
                if phrase not in text.lower()]

    problems.extend(guide_problems(guide))
    problems.extend(description_problems(descriptions))
    # Controls: deferring outside the folder again, or dropping the granularity value or the
    # schema recipe, must each be refused.
    if not guide_problems(guide + "\n[File index provider](../providers/tlc/definition_index.py).\n"):
        problems.append("file-level definitions check: a guide that defers outside the folder "
                        "was not refused")
    if not guide_problems(guide.replace('`granularity` is `"file"`', "`granularity` is stated")):
        problems.append("file-level definitions check: a guide that drops the granularity "
                        "value was not refused")
    planted = [text.replace("one definition per claimed file", "one definition")
               for text in descriptions]
    if not description_problems(planted):
        problems.append("file-level definitions check: a schema description that drops the "
                        "one-per-file recipe was not refused")


def gap_site_directory_outputs_are_exercised() -> None:
    """The executor once discarded a directory that the run declared and produced."""
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    command = "cargo test --locked --manifest-path kernel/output-reader/Cargo.toml --target-dir kernel/target/output-reader"
    if command not in run_blocks(workflow).splitlines():
        problems.append("checks.yml: missing platform test for the directory output reader")
    tests = ROOT / ".github" / "site" / "test_local_executor.py"
    methods = {node.name for node in ast.walk(ast.parse(tests.read_text(encoding="utf-8")))
               if isinstance(node, ast.FunctionDef)}
    for name in ("test_a_declared_directory_is_retained_with_its_complete_listing",
                 "test_missing_required_directory_cancels_the_report",
                 "test_reference_checks_the_retained_directory_before_interpretation"):
        if name not in methods:
            problems.append(f"site directory output check missing: {name}")
    cases = json.loads((ROOT / "conformance/project/run-cases.json").read_text(encoding="utf-8"))["cases"]
    names = {case["name"] for case in cases}
    for name in ("a complete retained directory reaches the provider and changed bytes do not",
                 "an absent optional directory is accepted but an absent required one is an error",
                 "a directory output cannot contain a keyed input",
                 "a caseless directory output cannot contain a keyed input",
                 "a near-limit directory manifest reaches the provider",
                 "an oversized directory manifest is refused without forwarding",
                 "a valid retained directory is not forwarded without a reader",
                 "a reader reply with an old id stops directory interpretation on that reader"):
        if name not in names:
            problems.append(f"project directory output case missing: {name}")


def gap_executor_capture_uses_file_ref_contract() -> None:
    """A complete capture may be large and must have the closed file-reference shape."""
    import host

    with tempfile.TemporaryDirectory() as temporary:
        root = pathlib.Path(temporary)
        capture = root / "capture.txt"
        with capture.open("wb") as stream:
            stream.seek(64 * 1024 * 1024)
            stream.write(b"!")
        with capture.open("rb") as stream:
            digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
        valid = {"path": "capture.txt", "identity": digest, "name": "captured output"}
        try:
            host.check_captured_output({"captured_output": valid}, root)
        except host.Refused:
            problems.append("the executor capture check rejects a valid file over 64 MiB")
        tiny = {"path": "small.txt", "identity": "sha256:" + hashlib.sha256(b"ok").hexdigest()}
        (root / tiny["path"]).write_bytes(b"ok")
        for capture_ref in (dict(tiny, extra=True), dict(tiny, name=0)):
            try:
                host.check_captured_output({"captured_output": capture_ref}, root)
            except host.Refused:
                continue
            problems.append("the executor capture check accepts a malformed file reference")


def gap_captured_output_and_attachments_are_not_declared_outputs() -> None:
    """`captured_output` and attachments that are not declared outputs were unexplained (issue 274, point 17):
    the guide showed `out/captured.log` beside `out/report.txt` without saying the capture is not one of the
    outputs the run declared, and never said an attachment need not be a declared output either. The guide and
    the schema descriptions must state both, so a provider written from the documents alone knows it may read
    the capture and attach a file it never declared (within the attachment rules)."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    capture = schema["$defs"]["run_report"]["properties"]["captured_output"].get("description", "")
    attachments = [schema["$defs"][name]["properties"]["attachments"].get("description", "")
                   for name in ("final_check", "final_build")]

    def stated(text: str, where: str, phrases: tuple[str, ...]) -> list[str]:
        return [f"{where}: does not state {phrase!r}" for phrase in phrases if phrase not in text.lower()]

    guide_phrases = ("captured_output` is not one of the declared outputs",
                     "an attachment need not be a declared output", "64 mib")
    problems.extend(stated(guide, "guide", guide_phrases))
    problems.extend(stated(capture, "captured_output description",
                           ("not one of the declared outputs",)))
    for description in attachments:
        problems.extend(stated(description, "attachments description",
                               ("need not be a declared output",)))
    # Controls: dropping either statement from the guide or a description must be refused.
    if not stated(guide.replace("is not one of the declared outputs", "is an output"),
                  "guide", guide_phrases):
        problems.append("captured_output check: a guide that calls the capture an output was not refused")
    if not stated(guide.replace("need not be a declared output", "is a declared output"),
                  "guide", guide_phrases):
        problems.append("attachments check: a guide that ties attachments to declared outputs was not refused")
    if not stated(capture.replace("not one of the declared outputs", "an output"),
                  "captured_output description", ("not one of the declared outputs",)):
        problems.append("captured_output check: a description that calls the capture an output was not refused")
    if not stated(attachments[0].replace("need not be a declared output", "is a declared output"),
                  "attachments description", ("need not be a declared output",)):
        problems.append("attachments check: a description that ties attachments to declared outputs "
                        "was not refused")


def gap_fixed_output_paths_and_cwd_are_stated() -> None:
    """Why output paths are fixed was unexplained, and whether `cwd` is allowed was unstated
    (issue 274, point 3): the guide's examples write to a fixed report path without saying the
    argument rule leaves no other way to name an output, and never mentions `cwd` at all. The
    hosts already enforce both: a pathlike argument must be a run input or a tool file, an
    output may not overwrite an input, and `cwd` is path-checked. The guide and the `outputs`
    and `cwd` schema descriptions must state that."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    run = schema["$defs"]["run_description"]["properties"]
    outputs = run["outputs"].get("description", "")
    cwd = run["cwd"].get("description", "")

    def stated(text: str, where: str, phrases: tuple[str, ...]) -> list[str]:
        return [f"{where}: does not state {phrase!r}" for phrase in phrases if phrase not in text.lower()]

    guide_phrases = ("you cannot pass an output path to the tool",
                     "a declared output is neither",
                     "a fixed path the provider already knows",
                     "a bare file name with no path character",
                     "`output-overwrites-input`",
                     "`cwd` is allowed",
                     "relative to the run's working directory",
                     "the working directory itself when absent",
                     "not to `cwd`")
    problems.extend(stated(guide, "guide", guide_phrases))
    problems.extend(stated(outputs, "outputs description",
                           ("cannot be passed as an argument", "bad-path",
                            "neither a run input nor a tool file", "fixed path",
                            "output-overwrites-input",
                            "relative to the run's working directory, not to cwd")))
    problems.extend(stated(cwd, "cwd description",
                           ("allowed in a run description", "path check", "bad-path")))
    # Controls: passing an output path, or dropping `cwd`, must be refused.
    if not stated(guide.replace("You cannot pass an output path to the tool",
                                "You pass the output path to the tool"), "guide", guide_phrases):
        problems.append("fixed output paths check: a guide that passes an output path "
                        "was not refused")
    if not stated(guide.replace("`cwd` is allowed", "`cwd` is not allowed"),
                  "guide", guide_phrases):
        problems.append("fixed output paths check: a guide that forbids cwd was not refused")
    if not stated(outputs.replace("bad-path", "an error"), "outputs description", ("bad-path",)):
        problems.append("fixed output paths check: an outputs description that drops bad-path "
                        "was not refused")
    if not stated(cwd.replace("bad-path", "an error"), "cwd description", ("bad-path",)):
        problems.append("fixed output paths check: a cwd description that drops bad-path "
                        "was not refused")


def gap_run_working_directory_is_private_and_unnamed() -> None:
    """The run's working directory has no field, and whether several checks in one session
    would share a fixed report path was unstated (issue 274, point 2): the guide named the
    working directory of the request and of the run without saying no message names the
    run's, that the provider neither chooses it nor learns where it is, or that it is
    private to that run, or that a declared file output comes back, if at all, as a
    file reference the report names rather than under the declared fixed path. The
    shipped executors stage only that run's inputs in a folder of that run's
    own, so the same fixed report path is a different file in each run. The guide and the
    `run_description` and `outputs` schema descriptions must state that."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    run = schema["$defs"]["run_description"]
    description = run.get("description", "")
    outputs = run["properties"]["outputs"].get("description", "")

    def stated(text: str, where: str, phrases: tuple[str, ...]) -> list[str]:
        return [f"{where}: does not state {phrase!r}" for phrase in phrases if phrase not in text.lower()]

    guide_phrases = ("no field names the run's working directory",
                     "you neither choose it nor learn where it is",
                     "private to that run",
                     "several checks in one session do not share it",
                     "the same fixed `out/report.txt` is a different file in each run",
                     "nothing an earlier run left there",
                     "comes back, if at all, as a file reference the report names",
                     "no host today checks that the named path is the declared one",
                     "the shipped executors return no file outputs",
                     "read it while answering that `run.result`",
                     "check its identity against the report")
    problems.extend(stated(guide, "guide", guide_phrases))
    problems.extend(stated(description, "run_description description",
                           ("no field names the run's working directory",
                            "private to that run",
                            "neither chooses it nor learns where it is")))
    problems.extend(stated(outputs, "outputs description",
                           ("private to that run",
                            "a different file while the tool runs",
                            "as a file reference the report names",
                            "no host today checks that the named path is the declared one")))
    # Controls: naming the directory, sharing it, or promising the declared
    # fixed path back must be refused.
    if not stated(guide.replace("No field names the run's working directory",
                                "A field names the run's working directory"),
                  "guide", guide_phrases):
        problems.append("run working directory check: a guide that names the directory "
                        "was not refused")
    if not stated(guide.replace("private to that run", "shared by every run"),
                  "guide", guide_phrases):
        problems.append("run working directory check: a guide that shares the directory "
                        "was not refused")
    if not stated(guide.replace("comes back, if at all, as a file reference the report names",
                                "comes back under the fixed relative path you declared"),
                  "guide", guide_phrases):
        problems.append("run working directory check: a guide that promises the declared "
                        "fixed path was not refused")
    if not stated(description.replace("private to that run", "shared by every run"),
                  "run_description description", ("private to that run",)):
        problems.append("run working directory check: a description that shares the directory "
                        "was not refused")
    if not stated(outputs.replace("a different file while the tool runs",
                                  "the same file while the tool runs"),
                  "outputs description", ("a different file while the tool runs",)):
        problems.append("run working directory check: an outputs description that shares the "
                        "fixed path was not refused")


def gap_run_inputs_may_omit_only_unnamed_inputs() -> None:
    """Which input list counts was unstated (issue 274, point 8): the guide said a run may name
    only the inputs the request gave, never that the enumerated list counts whole in the key while
    one run stages only part of it, nor which files a run must stage. The hosts already enforce
    that. The guide and the three `inputs` descriptions must state it."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    descriptions = {name: schema["$defs"][name]["properties"]["inputs"].get("description", "")
                    for name in ("obligation", "check_start", "run_description")}

    def stated(text: str, where: str, phrases: tuple[str, ...]) -> list[str]:
        return [f"{where}: does not state {phrase!r}" for phrase in phrases if phrase not in text.lower()]

    guide_phrases = ("the whole list counts in the key", "may be left out of a run",
                     "does not remove it from the key", "missing-input", "input-not-in-key",
                     "identity-mismatch")
    problems.extend(stated(guide, "guide", guide_phrases))
    problems.extend(stated(descriptions["obligation"], "obligation inputs description",
                           ("whole list counts in the key",)))
    problems.extend(stated(descriptions["check_start"], "check_start inputs description",
                           ("whole list counts in the key",)))
    problems.extend(stated(descriptions["run_description"], "run inputs description",
                           ("may be left out", "missing-input", "does not remove it from the key")))
    # Controls: staging every input, or dropping the key consequence, must be refused.
    if not stated(guide.replace("may be left out of a run", "must be staged in every run"),
                  "guide", guide_phrases):
        problems.append("run inputs check: a guide that stages every input was not refused")
    if not stated(guide.replace("does not remove it from the key", "removes it from the key"),
                  "guide", guide_phrases):
        problems.append("run inputs check: a guide that drops the key consequence was not refused")
    if not stated(descriptions["run_description"].replace("missing-input", "an error"),
                  "run inputs description", ("missing-input",)):
        problems.append("run inputs check: a description that drops missing-input was not refused")


def gap_directory_reader_fixture_uses_lf() -> None:
    """The independent directory-reader fixture must send the same frames on a text-translating platform."""
    fixture = ROOT / "conformance/project/fake_batch_executor.py"
    case = {"outputs_by_input": {"m/b.txt": [{"entries": []}]}}
    start = ('import runpy, sys; sys.stdout.reconfigure(newline="\\r\\n"); '
             'sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name="__main__")')
    with tempfile.TemporaryDirectory() as directory:
        plan = pathlib.Path(directory) / "reader.json"
        plan.write_text(json.dumps(case), encoding="utf-8")
        sent = b'{"type":"measure","id":1,"path":"out/retained"}\n'
        try:
            reply = subprocess.run([sys.executable, "-c", start, str(fixture), "--reader-with-old-id", str(plan)],
                                   cwd=ROOT, input=sent, capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as err:
            problems.append(f"directory reader fixture could not finish: {err}")
            return
    expected = [{"type": "ready"}, {"type": "measured", "id": 0, "entries": []}]
    try:
        received = [json.loads(line) for line in reply.stdout.splitlines()]
    except ValueError:
        received = None
    if reply.returncode != 0 or reply.stderr or b"\r" in reply.stdout or not reply.stdout.endswith(b"\n") or received != expected:
        problems.append("directory reader fixture must write complete LF-only byte frames even on translated stdout")


def gap_provider_run_result_line_limit() -> None:
    """The provider once received an oversized frame even though its report fit by itself."""
    cases = json.loads((ROOT / "conformance/provider/check-cases.json").read_text(encoding="utf-8"))["cases"]
    by_ending = {case["run"]: case for case in cases}
    near = by_ending.get("report-near-line-limit", {})
    exact = by_ending.get("report-at-line-limit", {})
    over = by_ending.get("report-over-line-limit", {})
    if (near.get("outcome"), near.get("verdict"), near.get("runs")) != ("verdict", "passed", 1):
        problems.append("host check is missing a passing near-limit run result")
    if (exact.get("outcome"), exact.get("verdict"), exact.get("runs")) != ("verdict", "passed", 1):
        problems.append("host check is missing a passing exact-limit run result")
    if (over.get("outcome"), over.get("reason"), over.get("runs")) != ("refused", "too-long", 1):
        problems.append("host check is missing a refused over-limit run result")


def gap_provider_cases_match_the_provider() -> None:
    """A case naming a mode the provider does not have would silently test the well-behaved path."""
    cases = json.loads((ROOT / "conformance" / "provider" / "cases.json").read_text(encoding="utf-8"))["cases"]
    source = (ROOT / "conformance" / "provider" / "misbehaving_provider.py").read_text(encoding="utf-8")
    modes = [c["mode"] for c in cases]
    if modes[:1] != ["well-behaved"]:
        problems.append("conformance/provider/cases.json: the first case must be the well-behaved control")
    for case in cases:
        if case["mode"] != "well-behaved" and f'"{case["mode"]}"' not in source:
            problems.append(f"conformance/provider/cases.json: mode {case['mode']} is not in the provider")
        if case["outcome"] == "error" and "reason" not in case:
            problems.append(f"conformance/provider/cases.json: {case['mode']} expects an error with no reason")
    if len(modes) != len(set(modes)):
        problems.append("conformance/provider/cases.json: a mode is listed twice")


def gap_reference_provider_writer_finishes_at_shutdown() -> None:
    """A provider deadline must not leave the reference host's input writer behind."""
    import threading

    import host

    released = threading.Event()
    attempted = threading.Event()
    writing = []
    closed_after_writer = []

    def blocked_write(_data):
        writing.append(threading.current_thread())
        attempted.set()
        if not released.wait(3):
            raise RuntimeError("the simulated provider was not stopped")
        raise BrokenPipeError()

    stdin = mock.Mock()
    stdin.write.side_effect = blocked_write
    stdin.close.side_effect = lambda: closed_after_writer.append(
        bool(writing) and all(not writer.is_alive() for writer in writing))
    session = host.Session.__new__(host.Session)
    session.tree = types.SimpleNamespace(proc=types.SimpleNamespace(stdin=stdin), end=released.set)
    session.transcript, session.deadline_s = [], 0.02
    session.writer = None
    try:
        try:
            session.send({"type": "check"})
        except host.Refused as error:
            if str(error) != "deadline" or not attempted.wait(1):
                problems.append("a blocked provider writer must yield the original deadline refusal")
        else:
            problems.append("a blocked provider writer unexpectedly completed")
        session.close()
        if len(writing) != 1 or closed_after_writer != [True]:
            problems.append("reference provider shutdown must join the blocked writer before closing its input")
    finally:
        released.set()
        for writer in writing:
            writer.join(1)


def gap_executor_fixture_keeps_accepted_submissions() -> None:
    """A fresh fixture process must recover accepted, lost and finished handles."""
    probe = ROOT / "conformance/project/probe_executor_resume.py"
    try:
        done = subprocess.run([sys.executable, str(probe)], capture_output=True, timeout=30, text=True)
        summary = json.loads(done.stdout.splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
        problems.append(f"executor recovery fixture did not finish: {error}")
        return
    if done.returncode != 0 or summary != {"cases": 3, "matched": 3, "rejected": [], "unfinished": 0}:
        problems.append(f"executor recovery fixture did not pass all three cases: {done.stdout.strip()[-600:]}")

    fixture = probe.with_name("fixture_executor.py")
    source = fixture.read_text(encoding="utf-8")
    start = "        if inserted:\n"
    if source.count(start) != 1:
        problems.append("executor fixture must have one start condition for the duplicate-start control")
    else:
        with tempfile.TemporaryDirectory() as work:
            planted = pathlib.Path(work) / fixture.name
            planted.write_text(source.replace(start, "        if inserted or stored == run:\n"), encoding="utf-8")
            env = {**os.environ, "PYTHONPATH": str(ROOT / "tools")}
            try:
                control = subprocess.run([sys.executable, str(probe), "--fixture", str(planted)],
                                         env=env, capture_output=True, timeout=30, text=True)
                lines = control.stdout.splitlines()
                summary = json.loads(lines[-1])
            except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
                problems.append(f"executor duplicate-start control did not finish: {error}")
            else:
                expected = {"cases": 3, "matched": 2, "rejected": ["acceptance survives a dropped reply"],
                            "unfinished": 0}
                diagnostic = ("MISMATCH acceptance survives a dropped reply: "
                              "replay did not preserve the expected simulated starts")
                if control.returncode != 1 or summary != expected or diagnostic not in lines:
                    problems.append("executor replay probe did not catch a second simulated start with the same handle")

    plants = {
        "a finished executor reply with extra fields is accepted": "saved handles survive outage and confirmed loss",
        "a finished run report with extra fields is accepted": "saved handles survive outage and confirmed loss",
        "a resumable executor with a different store is accepted": "saved handles survive outage and confirmed loss",
        "recovery writes a pending preparation twice": "dropped acknowledgment reuses the same submission key",
        "recovery uses a new key for a pending submission": "dropped acknowledgment reuses the same submission key",
        "a resumable submission is sent before its preparation": "dropped acknowledgment reuses the same submission key",
    }
    labels = native_executor_probe_labels()
    selected = set(plants.values())
    if not selected <= labels:
        problems.append(f"native executor probe is missing {sorted(selected - labels)}")
    for folder, judge in (("kernel", "native-executor-recovery-judge"), ("kernel2", "native-executor-recovery")):
        manifest = ROOT / folder / "defects.json"
        declared = {defect["name"]: defect.get("witness")
                    for defect in json.loads(manifest.read_text(encoding="utf-8"))["defects"]}
        for name, label in plants.items():
            if declared.get(name) != f"{judge}: {label}":
                problems.append(f"{folder}: the recovery probe must catch when {name}")



def gap_enumeration_transcript_keeps_inputs() -> None:
    """Normalizing an obligation must not change the recorded provider result."""
    import host
    transcript = []
    provider = ROOT / "providers" / "tlc" / "provider.py"
    session = host.Session([sys.executable, str(provider)], ROOT, transcript)
    try:
        with mock.patch.object(host, "DECLARED_INPUTS", {}), mock.patch.object(host, "REFUSED_BY_PROVIDER", []):
            obligations, files = host.list_project(session, ROOT)
            declared = {o["name"]: [f["path"] for f in host.inputs_of(o, files)] for o in obligations}
    finally:
        session.close()
    replies = [entry["message"]["body"]["obligations"] for entry in transcript
               if entry["message"]["type"] == "result" and entry["message"]["capability"] == "obligation.enumerate"]
    if len(replies) != 1 or not declared or any(not paths for paths in declared.values()):
        problems.append("host: no nonempty enumeration result to check")
        return
    recorded = {o["name"]: o.get("inputs") for o in replies[0]}
    if recorded != declared:
        problems.append("host: the enumeration transcript lost or changed declared inputs")
    if any("inputs" in o for o in obligations):
        problems.append("host: declared inputs leaked into the internal obligation")


def gap_lock_platform_pins_are_unique() -> None:
    """A draft lock entry may only pin one digest per exact platform."""
    import check_examples
    problems.extend(check_examples.check_lock_platform_fixtures())


def gap_markdown_varying_checks_are_exercised() -> None:
    """The author, provider and confirmation reader must agree about required samples."""
    import check_intents_provider
    problems.extend(check_intents_provider.check_varying_markdown())


def gap_markdown_scoped_checks_are_exercised() -> None:
    """The author, provider and stage-0 reader must agree about project-scoped selectors (decision 0048)."""
    import check_intents_provider
    problems.extend(check_intents_provider.check_scoped_markdown())


def gap_project_intent_criteria_have_a_schema() -> None:
    """The shape of the criteria in a project file differs from the provider's wire format."""
    if not (ROOT / "protocol/project-intent-criteria.schema.json").is_file():
        problems.append("project intent criteria have no schema")


def gap_gate_diagnostics_are_actionable() -> None:
    import check_docs
    import metrics

    doc_map = check_docs.load_map((ROOT / check_docs.MAP_FILE).read_text(encoding="utf-8"))
    ordinary, _ = check_docs.judge_change([("M", "tools/run_kit.py")], set(), [], doc_map, doc_map)
    rule = {"id": "new-rule", "code": ["tools/new.py"], "docs": ["tools/README.md"]}
    edited = dict(doc_map, rule=[*doc_map["rule"], rule])
    protected, _ = check_docs.judge_change([], set(), [], doc_map, edited)
    trusted = "3" * 40
    with tempfile.TemporaryDirectory() as work:
        summary = pathlib.Path(work) / "summary.md"
        output = io.StringIO()
        args = types.SimpleNamespace(command="diff", base="1" * 40, head="2" * 40, pr_body="body.md")
        env = {"GITHUB_STEP_SUMMARY": str(summary), "GITHUB_SERVER_URL": "https://github.com",
               "GITHUB_REPOSITORY": "example/project", "DODONA_TRUSTED_REVISION": trusted}
        from unittest.mock import patch
        with patch.dict(os.environ, env), contextlib.redirect_stdout(output):
            check_docs.show_findings(args, ordinary + protected)
            check_docs.show_findings(args, ["no YAML reader"], unfinished=True)
            jobs = types.SimpleNamespace(command="jobs", head=args.head, own=".github/workflows/docs.yml", name=["judge"])
            check_docs.show_findings(jobs, ["judge.yml cannot be read as a workflow (line 2)"])
            windows_body = r"C:\candidate folder\body.md"
            windows_args = types.SimpleNamespace(**dict(vars(args), pr_body=windows_body))
            check_docs.show_findings(windows_args, ["cannot read the pull request description file"], unfinished=True)
        for text in (output.getvalue(), summary.read_text(encoding="utf-8")):
            for marker in ("rule kit-judges", "conformance/README.md", "Docs-unchanged: kit-judges",
                           "independent owner review of rule new-rule", "COULD NOT RUN", ".github/yaml-reader.txt",
                           "../dodona-docs-base/tools/check_docs.py diff", args.base, args.head,
                           trusted, "git worktree add --detach ../dodona-docs-base",
                           "../dodona-docs-yaml/bin/python -I", "Correct the workflow YAML", windows_body):
                if marker not in text:
                    problems.append(f"documentation gate guidance is missing {marker!r}")
        body = pathlib.Path(work) / "body.md"
        body.write_bytes(b"\xff")
        for expected, marker in ((1, "Save the PR description as UTF-8"), (2, "Check that the PR description file exists")):
            run = subprocess.run([sys.executable, "-I", str(ROOT / "tools/check_docs.py"), "diff", "--repo", str(ROOT),
                                  "--base", args.base, "--pr-body", str(body)], capture_output=True, text=True)
            printed = next((line for line in run.stdout.splitlines() if line.startswith("REPRODUCE python3 ")), "")
            if (run.returncode != expected or marker not in run.stdout or str(body) not in printed
                    or "Traceback" in run.stderr):
                problems.append(f"documentation gate did not explain a PR body error with exit {expected}")
            body.unlink(missing_ok=True)

    metric = {"value": 1, "ratchet": True, "items": {"plan": ["named-case"]}, "source": "conformance/kernel/<kind>/<name>.json"}
    before = {"metrics": {"kit.scenarios": metric}}
    after = {"metrics": {"kit.scenarios": dict(metric, value=0, items={"plan": []})}}
    rows, malformed, unused, failed = metrics.compare(before, after, "")
    if not failed:
        problems.append("metrics: removal no longer fails")
    for markdown in (False, True):
        with patch.dict(os.environ, {"DODONA_TRUSTED_REVISION": trusted}):
            result = metrics.comparison("test", rows, malformed, unused, failed, markdown, reproduce="python3 tools/metrics.py")
        for marker in ("named-case", "Restore the listed items", "Metrics-down: kit.scenarios", "independent owner review",
                       "python3 tools/metrics.py", "docs/metrics.md", "Result: FAILED", trusted):
            if marker not in result:
                problems.append(f"metrics gate guidance is missing {marker!r}")


def gap_documents_follow_the_code() -> None:
    """Code changed and the documents describing it did not. The checks live in tools/check_docs.py."""
    import check_docs
    repo = check_docs.Repo(ROOT)
    problems.extend("documents: " + p for p in check_docs.repo_problems(repo))
    problems.extend("documents: " + p for p in check_docs.self_test(repo, with_git=False))  # CI runs it whole


LAYOUT_HEADING = "## 9. Repository layout"


def layout_problems(text: str, top_level: set[str], holds_files) -> list[str]:
    """What ARCHITECTURE.md's repository layout says, against the directories the repository holds.
    `holds_files(name)` says whether a listed path exists and, for a directory, holds a file."""
    after = text.split(LAYOUT_HEADING, 1)
    block = re.search(r"```\n(.*?)```", after[1], re.S) if len(after) == 2 else None
    if not block:
        return ["ARCHITECTURE.md: the repository layout block is missing"]
    found, listed = [], set()
    for line in block.group(1).splitlines():
        if not line.strip():
            continue
        name = line.split()[0]
        listed.add(name.split("/")[0])
        if not holds_files(name.rstrip("/")):
            found.append(f"ARCHITECTURE.md: the repository layout lists {name}, which the repository does not hold")
        elif re.search(r"\bempty\b", line):
            found.append(f"ARCHITECTURE.md: the repository layout calls {name} empty, and it holds files")
    for name in sorted(top_level - listed):
        found.append(f"ARCHITECTURE.md: the repository layout does not list {name}/")
    return found


def _kernels_exist() -> bool:
    return (ROOT / "kernel" / "src" / "main.rs").is_file() and (ROOT / "kernel2" / "dodona-kernel2.js").is_file()


def _most_claims_are_checked() -> bool:
    rows = _claims_rows()
    return 2 * sum("**checked**" in row for _, row in rows) > len(rows)


def _an_intent_declares_scopes() -> bool:
    return any('"scopes"' in path.read_text(encoding="utf-8") for path in sorted((ROOT / "intents").glob("[0-9]*.md")))


def _document_gates_are_on_main() -> bool:
    return all((ROOT / part).is_file() for part in ("tools/check_docs.py", "tools/metrics.py",
                                                    ".github/workflows/docs.yml", ".github/workflows/metrics.yml"))


def front_matter_says_accepted(text: str) -> bool:
    """Whether a decision record's front matter, not its prose, says `status: accepted`."""
    front = text.split("\n---", 1)[0] if text.startswith("---\n") else ""
    return re.search(r"^status: accepted\s*$", front, flags=re.M) is not None


def _a_decision_is_accepted() -> bool:
    return any(front_matter_says_accepted(path.read_text(encoding="utf-8"))
               for path in sorted((ROOT / "decisions").glob("[0-9]*.md")))


# A sentence that was true when it was written, the document it stood in, and what in the tree makes it false.
OUTDATED_STATEMENTS = (
    ("ARCHITECTURE.md", "Almost nothing in this document is implemented", _kernels_exist, "two kernels exist"),
    ("ARCHITECTURE.md", "not yet executable", _kernels_exist, "both kernels read the project configuration"),
    ("docs/configuration.md", "No kernel reads this file yet", _kernels_exist, "both kernels read the project configuration"),
    ("intents/README.md", "until a kernel can derive their status it is worked out by hand", _kernels_exist,
     "a kernel derives the status"),
    ("decisions/README.md", "the links are checked by hand", _kernels_exist, "the repository checks read the records"),
    ("CONTRIBUTING.md", "Most of it has not", _most_claims_are_checked, "most claims are marked checked"),
    ("intents/README.md", "No intent declares a scope yet", _an_intent_declares_scopes, "an intent declares scopes"),
    ("README.md", "In review, on their own branches", _document_gates_are_on_main,
     "the documentation and metrics checks are in the repository"),
    ("ARCHITECTURE.md", "No numbered decision is accepted yet", _a_decision_is_accepted,
     "a record under decisions/ has status: accepted"),
    ("ARCHITECTURE.md", "all are proposals", _a_decision_is_accepted, "a record under decisions/ has status: accepted"),
)


def outdated_statement_problems(read, statements=OUTDATED_STATEMENTS) -> list[str]:
    found = []
    for name, sentence, now_false, why in statements:
        if sentence in " ".join(read(name).split()) and now_false():
            found.append(f"{name}: still says \"{sentence}\", and {why}")
    return found


def gap_status_statements_match_the_tree() -> None:
    """Documents went on saying that nothing was implemented, that no kernel read the configuration and that
    the providers directory was empty, long after two kernels and four providers were in the repository."""
    import shutil
    import subprocess
    top_level: set[str] = set()
    if shutil.which("git") and (ROOT / ".git").exists():
        listing = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
        if listing.returncode != 0:
            problems.append("repository layout: git could not list the files, so the layout was not compared")
            return
        top_level = {line.split("/")[0] for line in listing.stdout.splitlines() if "/" in line}
    else:
        top_level = {path.relative_to(ROOT).parts[0] for path in repo_files() if len(path.relative_to(ROOT).parts) > 1}

    def holds_files(name: str) -> bool:
        path = ROOT / name
        return path.is_file() or (path.is_dir() and any(item.is_file() for item in path.rglob("*")))

    text = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    problems.extend(layout_problems(text, top_level, holds_files))
    problems.extend(outdated_statement_problems(lambda name: (ROOT / name).read_text(encoding="utf-8")))

    # Controls: each planted fault must be refused, and the clean form accepted.
    clean = LAYOUT_HEADING + "\n\n```\nREADME.md    the front page\nkernel/      a kernel\ndocs/reviews/  reviews\n```\n"
    here = {"README.md", "kernel", "docs/reviews"}
    plants = {
        "clean": (clean, {"kernel", "docs"}, 0),
        "an unlisted directory": (clean, {"kernel", "docs", "kernel2"}, 1),
        "a listed path that is absent": (clean.replace("kernel/ ", "gone/   "), {"docs"}, 1),
        "a directory called empty": (clean.replace("a kernel", "empty until later"), {"kernel", "docs"}, 1),
        "no layout block": ("## 9. Something else\n", {"kernel"}, 1),
    }
    for label, (planted, dirs, expected) in plants.items():
        if len(layout_problems(planted, dirs, lambda name: name in here)) != expected:
            problems.append(f"repository layout control: {label} did not give {expected} finding(s)")
    sample = (("a.md", "nothing is built", lambda: True, "something is built"),
              ("a.md", "nothing is built", lambda: False, "something is built"))
    wrapped = outdated_statement_problems(lambda name: "As of today nothing\nis built.", sample)
    absent = outdated_statement_problems(lambda name: "Two kernels are built.", sample)
    if len(wrapped) != 1 or absent:
        problems.append("outdated statement control: a planted sentence was not judged by its condition")
    # The sentence about accepted decisions, as it stood and as it reads once one is accepted.
    accepted = tuple((name, sentence, lambda: True, why) for name, sentence, now_false, why in OUTDATED_STATEMENTS
                     if now_false is _a_decision_is_accepted)
    before = ("The decisions behind this document are recorded in [`decisions/`](decisions/README.md). No numbered "
              "decision is accepted yet: all are proposals, and those marked `direction: owner` follow a direction "
              "the project owner gave.")
    after = ("The decisions behind this document are recorded in [`decisions/`](decisions/README.md). One numbered "
             "decision is accepted, [0052](decisions/0052-the-agents-building-dodona-own-it.md); every other is a "
             "proposal, and those marked `direction: owner` follow a direction the project owner gave.")
    if (not outdated_statement_problems(lambda name: before, accepted)
            or outdated_statement_problems(lambda name: after, accepted)):
        problems.append("outdated statement control: the sentence that no decision is accepted was not told from its correction")
    records = {"---\nid: \"1\"\nstatus: accepted\n---\n# A\n": True,
               "---\nid: \"1\"\nstatus: proposed\n---\n# A\n\nstatus: accepted\n": False, "# A\nstatus: accepted\n": False}
    if any(front_matter_says_accepted(text) is not expected for text, expected in records.items()):
        problems.append("outdated statement control: an accepted record was not read from its front matter alone")


# Workflows that run on a push to main with one concurrency group for every push, on purpose, each with why. Such a
# workflow must never cancel a run in progress; GitHub still replaces a run waiting in the group with the next one.
ONE_GROUP_FOR_EVERY_PUSH = {
    "models.yml": "two runs must not both extend the ledger of model results, and cancelling one would leave its jobs "
                  "on the shared queue, so a newer push waits for the run in progress; that a waiting run can be "
                  "replaced by the next push is issue 236, still open",
}
PER_COMMIT_GROUP = "${{ github.event_name == 'push' && github.sha ||"


def triggers_of(workflow: dict) -> list[str] | None:
    """The events a workflow names under `on`, or None when `on` cannot be read as GitHub reads it."""
    on = workflow.get("on")
    if isinstance(on, str):
        return [on]
    if isinstance(on, list) and all(isinstance(event, str) for event in on):
        return list(on)
    if isinstance(on, dict) and all(isinstance(event, str) for event in on):
        return list(on)
    return None


def runs_on_push_to_main(workflow: dict) -> bool:
    """Whether a push to main starts the workflow. Anything not read for certain counts as yes, so that a workflow
    the reading does not understand is judged, not passed over."""
    import fnmatch
    events = triggers_of(workflow)
    if events is None:
        return True
    if "push" not in events:
        return False
    push = workflow["on"].get("push") if isinstance(workflow["on"], dict) else None
    if not isinstance(push, dict):
        return True
    branches, ignored = push.get("branches"), push.get("branches-ignore")
    if branches is not None:
        return not isinstance(branches, list) or any(not isinstance(b, str) or fnmatch.fnmatchcase("main", b) for b in branches)
    if ignored is not None:
        return not isinstance(ignored, list) or not any(isinstance(b, str) and fnmatch.fnmatchcase("main", b) for b in ignored)
    return True


def push_run_is_never_cancelled(workflow: dict) -> bool:
    """A workflow that runs on a push to main must give each pushed commit a group of its own, and cancel at most
    for another of its own events, such as a pull request: with one group for the branch, the next merge cancels the
    run for the merge before it, or replaces it while it waits."""
    concurrency = workflow.get("concurrency")
    if concurrency is None:
        return True
    if not isinstance(concurrency, dict):
        return False
    group, cancel = concurrency.get("group"), concurrency.get("cancel-in-progress")
    if not isinstance(group, str) or PER_COMMIT_GROUP not in group:
        return False
    if cancel is False:
        return True
    others = [event for event in (triggers_of(workflow) or []) if event != "push"]
    return any(cancel == f"${{{{ github.event_name == '{event}' }}}}" for event in others)


def one_group_never_cancelling(workflow: dict) -> bool:
    """The shape a named exception keeps: one fixed group for every run, and no run in progress cancelled."""
    concurrency = workflow.get("concurrency")
    return (isinstance(concurrency, dict) and isinstance(concurrency.get("group"), str)
            and "${{" not in concurrency["group"] and concurrency.get("cancel-in-progress") is False)


def push_cancellation_problems(workflows: dict[str, dict], exceptions: dict[str, str]) -> list[str]:
    """Every workflow that runs on a push to main, judged; an exception only for the shape it names."""
    found = []
    for name, workflow in sorted(workflows.items()):
        if not runs_on_push_to_main(workflow):
            continue
        if name in exceptions:
            if not one_group_never_cancelling(workflow):
                found.append(f".github/workflows/{name}: it is allowed one concurrency group for every push only "
                             "while that group is fixed and never cancels a run in progress")
        elif not push_run_is_never_cancelled(workflow):
            found.append(f".github/workflows/{name}: a push to main can cancel the run for the push before it; "
                         "give each pushed commit its own concurrency group and cancel only for another event")
    for name in sorted(exceptions):
        if name not in workflows or not runs_on_push_to_main(workflows[name]):
            found.append(f".github/workflows/{name}: named as allowed one group for every push, and no such "
                         "workflow runs on a push to main; take the exception away")
        elif not exceptions[name].strip():
            found.append(f".github/workflows/{name}: an exception for one group for every push gives no reason")
    return found


def gap_push_checks_are_not_cancelled() -> None:
    """Eleven of thirty runs of the checks on main were cancelled by the next merge: every push shared one
    concurrency group that cancelled a run in progress, so the commit before never got its result. The guard read a
    list of three workflows, so a fourth with the same shape (oracle-static.yml) went unseen."""
    reader = pinned_workflow_reader()()
    folder = ROOT / ".github" / "workflows"
    workflows = {path.name: reader.load(path) for path in sorted(folder.iterdir())
                 if path.is_file() and path.suffix in (".yml", ".yaml")}
    if not workflows:
        problems.append(".github/workflows: no workflow was read, so no push run was judged")
    problems.extend(push_cancellation_problems(workflows, ONE_GROUP_FOR_EVERY_PUSH))

    on = {"push": {"branches": ["main"]}, "pull_request": None}
    sound = {"group": "checks-${{ github.event_name == 'push' && github.sha || github.ref }}",
             "cancel-in-progress": "${{ github.event_name == 'pull_request' }}"}
    plants = {
        "sound": (sound, True),
        "a group per commit that never cancels": ({**sound, "cancel-in-progress": False}, True),
        "cancelling for an event the workflow does not have": (
            {**sound, "cancel-in-progress": "${{ github.event_name == 'pull_request_target' }}"}, False),
        "no concurrency": (None, True),
        "one fixed group that never cancels": ({"group": "g", "cancel-in-progress": False}, False),
        "one group for the branch, always cancelling": ({"group": "checks-${{ github.ref }}", "cancel-in-progress": True}, False),
        "a group per commit that still cancels": ({**sound, "cancel-in-progress": True}, False),
        "a group per commit that cancels for a push": ({**sound, "cancel-in-progress": "${{ github.event_name == 'push' }}"}, False),
        "a group per commit that cancels unless it is a push": (
            {**sound, "cancel-in-progress": "${{ github.event_name != 'push' }}"}, False),
        "a group per commit that cancels for a pull request or always": (
            {**sound, "cancel-in-progress": "${{ github.event_name == 'pull_request' || true }}"}, False),
        "one group for the branch, cancelling for pull requests": ({**sound, "group": "checks-${{ github.ref }}"}, False),
        "concurrency that is not a mapping": ("checks", False),
    }
    for label, (concurrency, expected) in plants.items():
        workflow = {"on": on} if concurrency is None else {"on": on, "concurrency": concurrency}
        if push_run_is_never_cancelled(workflow) is not expected:
            problems.append(f"push cancellation control: {label} was not judged {expected}")
    with_target = {"on": {"push": None, "pull_request_target": {"branches": ["main"]}},
                   "concurrency": {**sound, "cancel-in-progress": "${{ github.event_name == 'pull_request_target' }}"}}
    if not push_run_is_never_cancelled(with_target):
        problems.append("push cancellation control: cancelling only for a pull_request_target the workflow has was refused")
    # Which workflows run on a push to main: `on` as a word, a list and a mapping, and each branch filter.
    triggers = {
        "on: push": ("push", True), "on: [push, pull_request]": (["push", "pull_request"], True),
        "on: pull_request": ("pull_request", False), "on: [schedule]": (["schedule"], False),
        "push with no filter": ({"push": None}, True), "push to main": ({"push": {"branches": ["main"]}}, True),
        "push to every branch by a pattern": ({"push": {"branches": ["**"]}}, True),
        "push to another branch": ({"push": {"branches": ["release"]}}, False),
        "push to any branch but main": ({"push": {"branches-ignore": ["main"]}}, False),
        "push to any branch but another": ({"push": {"branches-ignore": ["release"]}}, True),
        "push with branches that are not a list": ({"push": {"branches": "main"}}, True),
        "on that cannot be read": (7, True), "no on at all": (None, True),
        "only a schedule and a dispatch": ({"schedule": [{"cron": "1 * * * *"}], "workflow_dispatch": None}, False),
    }
    for label, (value, expected) in triggers.items():
        if runs_on_push_to_main({} if value is None else {"on": value}) is not expected:
            problems.append(f"push trigger control: {label} was not judged {expected}")
    one_group = {"on": {"push": {"branches": ["main"]}}, "concurrency": {"group": "models-main", "cancel-in-progress": False}}
    exception_plants = {
        "a sound workflow": ({"a.yml": {"on": on, "concurrency": sound}}, {}, 0),
        "a workflow that runs only on a schedule, with one group": (
            {"a.yml": {"on": {"schedule": []}, "concurrency": {"group": "g", "cancel-in-progress": True}}}, {}, 0),
        "one fixed group with no exception": ({"a.yml": one_group}, {}, 1),
        "one fixed group named as an exception": ({"a.yml": one_group}, {"a.yml": "why"}, 0),
        "an exception that cancels": ({"a.yml": {**one_group, "concurrency": {"group": "g", "cancel-in-progress": True}}},
                                      {"a.yml": "why"}, 1),
        "an exception with no reason": ({"a.yml": one_group}, {"a.yml": " "}, 1),
        "an exception for a workflow that is gone": ({}, {"a.yml": "why"}, 1),
        "the one-group shape of oracle-static.yml before issue 220": (
            {"a.yml": {"on": {"push": {"branches": ["main"]}, "workflow_dispatch": None},
                       "concurrency": {"group": "${{ inputs.observe && 'observation-main' || 'static-main' }}",
                                       "cancel-in-progress": "${{ !inputs.observe }}"}}}, {}, 1),
    }
    for label, (planted, exceptions, expected) in exception_plants.items():
        if len(push_cancellation_problems(planted, exceptions)) != expected:
            problems.append(f"push cancellation control: {label} did not give {expected} finding(s)")


def gap_model_judge_refuses_an_empty_run() -> None:
    """The judge of collected model runs answered `all_matched: true` for a runs file that held `{}`: with no
    check sent it reported a change that reused every result, whether or not a collection had written the file."""
    answer = getattr(check_models, "nothing_sent", None)
    if answer is None:
        problems.append("tools/check_models.py: no judgment for a run that sent nothing")
        return
    # The shape .github/site/model_request.py writes when it plans state dumps and no model check.
    dumps_only = {"run": [], "reuse": [], "dumps_run": ["intent"], "dumps_reuse": [], "dump_keys": {"intent": "k"}}
    cases = {
        "an empty record": ({}, False, 0),
        "a record with no plan": ({"pending": []}, False, 0),
        "a plan that is not a mapping": ({"plan": [], "pending": []}, False, 0),
        "a plan with no list of what it reuses": ({"plan": {"run": []}, "pending": []}, False, 0),
        "a reuse entry that is not a list": ({"plan": {"run": [], "reuse": 3}, "pending": []}, False, 0),
        "a plan with no list of what was sent": ({"plan": {"run": [], "reuse": []}}, False, 0),
        "a plan that reuses two results": ({"plan": {"run": [], "reuse": ["a", "b"]}, "pending": []}, True, 2),
        "the plan for state dumps alone": ({"plan": dumps_only, "pending": []}, True, 0),
    }
    for label, (collected, expected, reused) in cases.items():
        code, summary = answer(collected)
        if (summary.get("all_matched") is not expected or (code == 0) is not expected
                or summary.get("cases") != 0 or summary.get("reused") != reused):
            problems.append(f"model judge: {label} was not judged all_matched={expected}")


def gap_other_judges_compare_by_type() -> None:
    """The key-vector judge and the differential between the two kernels compared answers with Python's ==
    and read them with a reader that takes a repeated key: `true` beside 1 counted as agreement."""
    import kernel_differential
    import run_key_vectors
    matches = getattr(run_key_vectors, "matches", None)
    agree = getattr(kernel_differential, "agree", None)
    read = getattr(kernel_differential, "read", None)
    if matches is None or agree is None or read is None:
        problems.append("tools/run_key_vectors.py and tools/kernel_differential.py: no typed comparison of answers")
        return
    key_cases = [(b'{"key": "sha256:aa"}', {"key": "sha256:aa"}, True),
                 (b'{"key": "sha256:aa", "key": "sha256:aa"}', {"key": "sha256:aa"}, False),
                 (b'{"refused": 1}', {"refused": True}, False),
                 (b'{"key": "sha256:aa", "more": 1}', {"key": "sha256:aa"}, False),
                 (b'not json', {"key": "sha256:aa"}, False),
                 (b'\xff', {"key": "sha256:aa"}, False)]
    for output, want, expected in key_cases:
        if matches(output, want) is not expected:
            problems.append(f"key-vector judge: wrong answer for {output!r}")
    pairs = [({"results": [{"n": 1}]}, {"results": [{"n": 1}]}, True),
             ({"results": [{"n": 1}]}, {"results": [{"n": True}]}, False),
             ({"results": [{"n": 1}]}, {"results": [{"n": 1.0}]}, False),
             ({"results": [{"n": 0}]}, {"results": [{"n": False}]}, False)]
    for one, two, expected in pairs:
        if agree(one, two) is not expected:
            problems.append(f"kernel differential: {one} and {two} were not judged agree={expected}")
    if read(b'{"results": [], "results": []}') != {"did-not-answer": "not-json"}:
        problems.append("kernel differential: an answer that names a key twice was read as an answer")


def unlocked_installs(text: str) -> list[str]:
    """The lines of a workflow that install a package without requiring the hash of every file installed."""
    return [line.strip() for line in text.splitlines()
            if re.search(r"\bpip3?\s+install\b", line) and not line.lstrip().startswith("#")
            and "--require-hashes" not in line]


def gap_workflow_installs_are_hash_locked() -> None:
    """Seven jobs, the one that publishes the protected combined trace among them, installed the schema
    validator by version alone: the version pin does not cover the four packages it depends on."""
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for line in unlocked_installs(path.read_text(encoding="utf-8")):
            problems.append(f".github/workflows/{path.name}: installs without --require-hashes: {line}")
    plants = {
        "by version alone": ("          python -m pip install --quiet jsonschema==4.26.0\n", 1),
        "pip3, no pin": ("          pip3 install requests\n", 1),
        "hash-locked": ("          python -m pip install --quiet --require-hashes -r .github/schema-validator.txt\n", 0),
        "a comment": ("          # pip install jsonschema\n", 0),
        "not an install": ("          python -m pip --version\n", 0),
    }
    for label, (text, expected) in plants.items():
        if len(unlocked_installs(text)) != expected:
            problems.append(f"hash-locked install control: {label} was not judged as {expected} unlocked installs")
    locked = ROOT / ".github" / "schema-validator.txt"
    if not locked.is_file():
        problems.append(".github/schema-validator.txt: the hash-locked list for the schema validator is missing")
        return
    block = ""
    for line in locked.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        if not line.startswith(" "):
            if block and "--hash=sha256:" not in block:
                problems.append(f".github/schema-validator.txt: {block.split()[0]} has no hash")
            block = line
            if not re.match(r"[A-Za-z0-9_.-]+==[0-9][A-Za-z0-9.]*( ;.*)? \\$", line):
                problems.append(f".github/schema-validator.txt: not one exact version: {line}")
        else:
            block += line
    if block and "--hash=sha256:" not in block:
        problems.append(f".github/schema-validator.txt: {block.split()[0]} has no hash")


def malformed_revision_fails(run: str) -> bool:
    """Whether the branch that meets a requested revision that is not a full commit SHA ends the step in failure."""
    start = run.find("grep -Eq '^[0-9a-f]{40}$'")
    if start < 0:
        return False
    end = run.find("\nfi", start) if run.find("\n            fi", start) < 0 else run.find("\n            fi", start)
    branch = run[start:end if end > 0 else len(run)]
    exits = re.findall(r"^\s*exit\s+(\d+)\s*$", branch, re.M)
    return exits == ["1"]


def gap_reconciler_refuses_a_malformed_revision() -> None:
    """A dispatch of the reconciler with a revision that was not a full commit SHA ended green: it wrote
    `ready=false` and exited 0, so a run that traced nothing looked like one that worked."""
    text = (ROOT / ".github/workflows/trace-reconciliation.yml").read_text(encoding="utf-8")
    if not malformed_revision_fails(text):
        problems.append(".github/workflows/trace-reconciliation.yml: a requested revision that is not a full commit "
                        "SHA must fail the run, not end it green")
    sound = ("if ! printf '%s' \"$REQUESTED_SHA\" | grep -Eq '^[0-9a-f]{40}$'; then\n"
             "              note \"not a full commit SHA\"\n              exit 1\n            fi\n")
    plants = {"sound": (sound, True),
              "ends green": (sound.replace("exit 1", "exit 0"), False),
              "does not end the step": (sound.replace("              exit 1\n", ""), False),
              "no test of the revision": ("candidates=\"$REQUESTED_SHA\"\n", False)}
    for label, (run, expected) in plants.items():
        if malformed_revision_fails(run) is not expected:
            problems.append(f"malformed revision control: {label} was not judged {expected}")
def scheduled_trace_newest_first(run: str) -> bool:
    """Whether the scheduled sweep of the reconciler's discovery takes the newest candidate revision first."""
    lines = [line for line in run.splitlines() if "select(.createdAt >=" in line]
    # The order jq gives must reach the loop untouched: only a dedupe that keeps the first of each may follow.
    return len(lines) == 1 and lines[0].rstrip().endswith(
        '| sort_by(.createdAt) | reverse | .[].headSha" | awk \'!seen[$0]++\')')


def gap_reconciler_traces_the_newest_revision_first() -> None:
    """The scheduled reconciler traced the oldest untraced revision of the last 7 days first. A revision whose trace
    could never finish (its own kernel's status took over 120 s) then held every newer revision back on every tick
    for days, and each trace delivery needed was started by hand (issue 400)."""
    workflow = reconciliation_workflow()
    if workflow is None:
        return
    steps = workflow["jobs"].get(RECONCILE_JOB, {}).get("steps", [])
    discover = [step for step in steps if step.get("id") == "discover"]
    if len(discover) != 1 or not scheduled_trace_newest_first(discover[0].get("run", "")):
        problems.append("trace-reconciliation.yml: the scheduled sweep must trace the newest eligible revision first, "
                        "so a revision that cannot be traced never holds newer ones back (#400)")
    sweep = ('-q "[.[] | select(.createdAt >= \\"$since\\")] | sort_by(.createdAt) | reverse | .[].headSha" '
             "| awk '!seen[$0]++')\n")
    plants = {"sound": (sweep, True),
              "oldest first": (sweep.replace(" | reverse", ""), False),
              "unordered": (sweep.replace(" | sort_by(.createdAt) | reverse", ""), False),
              "two sweeps": (sweep + sweep.replace(" | reverse", ""), False),
              "sorted again after jq": (sweep.replace("| awk", "| sort | awk"), False),
              "reversed again after jq": (sweep.replace("'!seen[$0]++')", "'!seen[$0]++' | tac)"), False)}
    for label, (run, expected) in plants.items():
        if scheduled_trace_newest_first(run) is not expected:
            problems.append(f"newest-first control: {label} was not judged {expected}")


TRACE_ARTIFACT_NAME = "intent-trace-evidence-${{ steps.discover.outputs.sha }}"
REFUSAL_TERMS = ("always()", "steps.discover.outputs.refused == 'true'", "steps.publish.outcome != 'success'")
REFUSAL_IF = " && ".join(REFUSAL_TERMS)


def reconciler_sweeps_past_a_taken_name(workflow: dict) -> bool:
    """Whether discovery passes over a revision whose trace name another run took, with a warning, instead of ending
    the tick; whether a last step that always runs then fails the run unless this run published a trace; and whether
    every listing of trace artifacts reads all pages."""
    steps = workflow.get("jobs", {}).get(RECONCILE_JOB, {}).get("steps", [])
    discover = [step for step in steps if step.get("id") == "discover"]
    if len(discover) != 1 or not steps:
        return False
    run = discover[0].get("run", "")
    start = run.find("*)")
    end = run.find(";;", start)
    if start < 0 or end < 0:
        return False
    branch = run[start:end]
    if "exit" in branch or "taken=1" not in branch or 'echo "refused=true" >> "$GITHUB_OUTPUT"' not in branch:
        return False
    if 'echo "::warning::' not in branch:
        return False
    if not any('[ "$taken" = "1" ]' in line and "continue" in line for line in run.splitlines()):
        return False
    last = steps[-1]
    if not (last.get("if") == REFUSAL_IF and "exit 1" in last.get("run", "")):
        return False
    published = [step for step in steps if step.get("id") == "publish"]
    if len(published) != 1 or published[0].get("with", {}).get("name") != TRACE_ARTIFACT_NAME:
        return False
    listings = [line for step in steps for line in step.get("run", "").splitlines()
                if "actions/artifacts?name=" in line]
    return bool(listings) and all("--paginate" in line for line in listings)


def gap_reconciler_sweeps_past_a_taken_trace_name() -> None:
    """An artifact named like a revision's trace but published by another run made discovery exit 1 at once. The
    sweep then stopped there on every tick, so one such artifact held back every other revision until it expired,
    and the listings read only the first 100 artifacts (issue 236).

    Discovery then swept on, but the run that refused one name ended failed even when it had published another
    revision's trace. Only a successful run's trace counts, so the next sweep refused that good trace too (issue 433)."""
    workflow = reconciliation_workflow()
    if workflow is None:
        return
    if not reconciler_sweeps_past_a_taken_name(workflow):
        problems.append("trace-reconciliation.yml: discovery must pass over a revision whose trace name another run "
                        "took and warn of it, a last step that always runs must then fail the run unless it published "
                        "a trace, and every trace artifact listing must read all pages (#236, #433)")
    branch = ('              *)\n                  note "taken"\n                  taken=1\n'
              '                  echo "::warning::taken"\n'
              '                  echo "refused=true" >> "$GITHUB_OUTPUT" ;;\n')
    sound_run = ('makers=$(gh api --paginate "repos/$R/actions/artifacts?name=intent-trace-evidence-$sha")\n'
                 + branch + '            if [ "$taken" = "1" ]; then continue; fi\n')
    final = {"name": "Fail", "if": REFUSAL_IF, "run": "exit 1"}
    upload = {"id": "publish", "with": {"name": TRACE_ARTIFACT_NAME}}
    marker = {"id": "publish", "with": {"name": ATTEMPT_ARTIFACT_PREFIX + DISCOVERED_SHA}}

    def shaped(run: str, last: dict | None, publish: dict = upload) -> dict:
        steps = [{"id": "discover", "run": run}, publish] + ([last] if last else [])
        return {"jobs": {RECONCILE_JOB: {"steps": steps}}}

    plants = {"sound": (shaped(sound_run, final), True),
              "ends the tick": (shaped(sound_run.replace("taken=1\n", "taken=1\n exit 1\n"), final), False),
              "traces the taken revision": (shaped(sound_run.replace("then continue", "then :"), final), False),
              "no failing step": (shaped(sound_run, None), False),
              "fails only when all went well": (shaped(sound_run, dict(final, **{"if": " && ".join(REFUSAL_TERMS[1:])})), False),
              "fails after publishing too": (shaped(sound_run, dict(final, **{"if": " && ".join(REFUSAL_TERMS[:2])})), False),
              "asks about another upload": (shaped(sound_run, final, marker), False),
              "refuses without a warning": (shaped(sound_run.replace("::warning::", ""), final), False),
              "one page": (shaped(sound_run.replace("--paginate ", ""), final), False)}
    for label, (shape, expected) in plants.items():
        if reconciler_sweeps_past_a_taken_name(shape) is not expected:
            problems.append(f"taken-trace-name sweep control: {label} was not judged {expected}")
    # The discovery text is bash for a Linux runner; it is run wherever this check has a POSIX bash.
    if os.name != "posix" or shutil.which("bash") is None:
        return
    steps = workflow["jobs"].get(RECONCILE_JOB, {}).get("steps", [])
    for wrong in successive_sweeps_misjudge(steps):
        problems.append(f"trace-reconciliation.yml: sweeps in a row, {wrong} (#433)")
    always, never = " && ".join(REFUSAL_TERMS[:2]), "false"
    for label, condition, reason in (("a publishing run that ends failed", always, "a good trace"),
                                     ("a refusal that never fails a run", never, "a tick that published nothing")):
        planted = steps[:-1] + [dict(steps[-1], **{"if": condition})] if steps else []
        if not any(wrong.startswith(reason) for wrong in successive_sweeps_misjudge(planted)):
            problems.append(f"successive sweeps control: {label} was not noticed")


# The maker of an artifact as discovery reads it: path, event, branch, both repositories, status, conclusion.
RECONCILER_MAKER = (RECONCILIATION_WORKFLOW, "schedule", "main", "sloik/dodona", "sloik/dodona")


def discovery_outputs(run: str, attempts: dict[str, list[tuple]], *, traces: dict[str, list[tuple]] | None = None,
                      no_model: tuple = (), requested: str = "") -> dict[str, str]:
    """Run the reconciler's discovery text in bash against a scripted GitHub and return the outputs it writes.

    `attempts` maps each candidate revision, newest first, to the makers of its attempt markers, and `traces` maps a
    revision to the makers of the artifacts named like its trace. `gh` and `date` are
    shell functions put before the text, so nothing outside this process is asked. The order `gh run list` gives is
    judged by `scheduled_trace_newest_first`; here it is the order of `attempts`."""
    makers: dict[int, tuple] = {}
    answers = []

    def ids(records) -> str:
        first = 100 + len(makers)
        makers.update({first + index: record for index, record in enumerate(records)})
        return " ".join(str(first + index) for index in range(len(records)))

    for sha, records in attempts.items():
        answers += [(f'*"name=intent-trace-evidence-{sha}&"*', ids((traces or {}).get(sha, []))),
                    (f'*"name={ATTEMPT_ARTIFACT_PREFIX}{sha}&"*', ids(records)),
                    (f'*"--workflow models.yml"*"--commit {sha}"*', "" if sha in no_model else "7"),
                    (f'*"--workflow checks.yml"*"--commit {sha}"*', "8")]
    answers.append(('*"--workflow checks.yml"*"--limit 300"*', " ".join(attempts)))
    # A query that asks for the conclusion gets all seven fields, one that does not gets the first five.
    for number, maker in makers.items():
        answers += [(f'*"actions/runs/{number} "*".conclusion"*', f"'{' '.join(maker)}'"),
                    (f'*"actions/runs/{number} "*', f"'{' '.join(maker[:5])}'")]
    answers.append(('*"/contents/"*', ""))
    cases = "\n".join(f"    {pattern}) {'printf ' + chr(39) + '%s' + chr(92) + 'n' + chr(39) + ' ' + answer if answer else ':'} ;;"
                      for pattern, answer in answers)
    prelude = ("gh() {\n  case \"$*\" in\n" + cases + "\n    *) echo \"unscripted: gh $*\" >&2; return 9 ;;\n  esac\n}\n"
               "date() { echo 2026-01-01T00:00:00Z; }\n")
    with tempfile.TemporaryDirectory() as folder:
        output, summary = pathlib.Path(folder) / "output", pathlib.Path(folder) / "summary"
        output.touch()
        environment = os.environ | {"GITHUB_REPOSITORY": "sloik/dodona", "GITHUB_OUTPUT": str(output),
                                    "GITHUB_STEP_SUMMARY": str(summary), "REQUESTED_SHA": requested}
        ended = subprocess.run(["bash", "-c", prelude + run], env=environment, capture_output=True, text=True, timeout=60)
        if ended.returncode != 0:
            raise ValueError(f"discovery ended with {ended.returncode}: {ended.stderr.strip()[-300:]}")
        return dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())


def discovered_revision(run: str, attempts: dict[str, list[tuple]], *, published: tuple = (), no_model: tuple = (),
                        requested: str = "") -> str | None:
    """The revision a discovery text picks, or None when it finds none ready."""
    traces = {sha: [RECONCILER_MAKER + ("completed", "success")] for sha in published}
    lines = discovery_outputs(run, attempts, traces=traces, no_model=no_model, requested=requested)
    return lines.get("sha") if lines.get("ready") == "true" else None


def tick_conclusion(steps: list[dict], outputs: dict[str, str], *, traced: bool = True) -> str:
    """How a run of these steps ends after discovery wrote `outputs`: `traced` says whether tracing went well.

    The last step's condition is read term by term; a term this does not know is an error, never a guess."""
    ready = outputs.get("ready") == "true"
    uploads = any(step.get("id") == "publish" and step.get("with", {}).get("name") == TRACE_ARTIFACT_NAME for step in steps)
    published = ready and traced and uploads
    known = {"always()": True, "false": False, REFUSAL_TERMS[1]: outputs.get("refused") == "true",
             REFUSAL_TERMS[2]: not published}
    terms = [term.strip() for term in str(steps[-1].get("if", "")).split("&&")]
    if any(term not in known for term in terms):
        raise ValueError(f"the last step's condition is not understood: {steps[-1].get('if')!r}")
    refuses = all(known[term] for term in terms) and "exit 1" in steps[-1].get("run", "")
    return "failure" if refuses or (ready and not traced) else "success"


def successive_sweeps_misjudge(steps: list[dict]) -> list[str]:
    """What goes wrong when one sweep refuses a taken name and publishes, and the next reads what it left."""
    taken, first, second = "a" * 40, "b" * 40, "c" * 40
    foreign = (".github/workflows/checks.yml", "pull_request", "topic") + RECONCILER_MAKER[3:] + ("completed", "success")
    run = next((step.get("run", "") for step in steps if step.get("id") == "discover"), "")
    wrong = []
    try:
        one = discovery_outputs(run, {taken: [], first: [], second: []}, traces={taken: [foreign]})
        if (one.get("sha"), one.get("refused")) != (first, "true"):
            wrong.append("the first sweep did not refuse the taken name and trace the next revision")
        # The trace is judged by how the run that made it ended, so that end is worked out and not written here.
        ended = RECONCILER_MAKER + ("completed", tick_conclusion(steps, one))
        two = discovery_outputs(run, {first: [ended[:5]], second: []}, traces={first: [ended]})
        if two.get("sha") != second or "refused" in two:
            wrong.append("a good trace was refused because its run had also refused another revision")
        idle = discovery_outputs(run, {taken: []}, traces={taken: [foreign]})
        if tick_conclusion(steps, idle) != "failure":
            wrong.append("a tick that published nothing and refused a taken name ended green")
        if tick_conclusion(steps, one, traced=False) != "failure":
            wrong.append("a tick whose trace failed ended green")
    except (ValueError, IndexError, subprocess.TimeoutExpired) as error:
        wrong.append(str(error))
    return wrong


def discovery_misjudges(run: str) -> list[str]:
    """The situations in which a discovery text picks another revision than it should."""
    new, old, oldest = "a" * 40, "b" * 40, "c" * 40
    ours = RECONCILER_MAKER + ("completed", "failure")
    dispatched = ours[:1] + ("workflow_dispatch",) + ours[2:]
    foreign = (".github/workflows/checks.yml", "pull_request", "topic") + ours[3:]
    situations = {
        "nothing tried: the newest": (new, {new: [], old: [], oldest: []}, {}),
        "the newest failed once: the next": (old, {new: [ours], old: [], oldest: []}, {}),
        "a failed dispatch counts too": (old, {new: [dispatched], old: [], oldest: []}, {}),
        "all failed: the fewest attempts": (oldest, {new: [ours] * 3, old: [ours] * 2, oldest: [ours]}, {}),
        "all failed alike: the newest": (new, {new: [ours], old: [ours], oldest: [ours]}, {}),
        "another run's marker counts for nothing": (new, {new: [foreign], old: [], oldest: []}, {}),
        "a published revision is not traced again": (old, {new: [], old: [ours], oldest: [ours]}, {"published": (new,)}),
        "a revision without a Model receipt waits": (old, {new: [], old: [ours]}, {"no_model": (new,)}),
        "a dispatch traces what it names": (new, {new: [ours] * 3}, {"requested": new}),
        "nothing is ready": (None, {new: []}, {"no_model": (new,)}),
    }
    wrong = []
    for label, (expected, attempts, world) in situations.items():
        try:
            found = discovered_revision(run, attempts, **world)
        except (ValueError, subprocess.TimeoutExpired) as error:
            wrong.append(f"{label}: {error}")
            continue
        if found != expected:
            wrong.append(f"{label}: picked {found and found[0]}, not {expected and expected[0]}")
    return wrong


def reconciler_marks_each_attempt(steps: list[dict]) -> bool:
    """Whether the reconciler uploads a marker for the revision it picked before any step that can fail on it."""
    marks = [index for index, step in enumerate(steps)
             if step.get("with", {}).get("name", "").startswith(ATTEMPT_ARTIFACT_PREFIX)]
    if len(marks) != 1 or [step.get("id") for step in steps[:1]] != ["discover"]:
        return False
    mark = steps[marks[0]]
    # Only the step that writes the marker's file may stand between discovery and the upload.
    return (marks[0] == 2 and "uses" not in steps[1] and "trace-attempt.json" in steps[1].get("run", "")
            and all(step.get("if") == READY_IF and not step.get("continue-on-error") for step in (steps[1], mark))
            and mark.get("uses", "").startswith("actions/upload-artifact@")
            and mark["with"]["name"] == ATTEMPT_ARTIFACT_PREFIX + DISCOVERED_SHA
            and mark["with"].get("path") == "${{ runner.temp }}/trace-attempt.json"
            and mark["with"].get("if-no-files-found") == "error" and mark["with"].get("overwrite") is True)


def gap_reconciler_passes_over_a_failed_revision() -> None:
    """A failed trace publishes nothing, so once everything newer was traced the sweep picked the same untraceable
    revision on every tick, and an older revision behind it was never reached by the schedule (issue 236). Each
    attempt leaves a marker first, and the sweep takes the ready revision with the fewest attempts."""
    workflow = reconciliation_workflow()
    if workflow is None:
        return
    steps = workflow["jobs"].get(RECONCILE_JOB, {}).get("steps", [])
    if not reconciler_marks_each_attempt(steps):
        problems.append("trace-reconciliation.yml: right after discovery, upload a marker named for the revision, so a "
                        "trace that then fails has left a trace of its own (#236)")
    else:
        late = steps[:1] + steps[3:] + steps[1:3]
        plants = {"no marker": steps[:1] + steps[3:], "marked at the end": late,
                  "marked only when asked": steps[:2] + [dict(steps[2], **{"if": "inputs.sha != ''"})] + steps[3:],
                  "one name for every revision": steps[:2] + [dict(steps[2], **{
                      "with": dict(steps[2]["with"], name=ATTEMPT_ARTIFACT_PREFIX + "latest")})] + steps[3:],
                  "a failed upload is ignored": steps[:2] + [steps[2] | {"continue-on-error": True}] + steps[3:]}
        for label, planted in plants.items():
            if reconciler_marks_each_attempt(planted):
                problems.append(f"attempt marker control: {label} was accepted")
    # The discovery text is bash for a Linux runner; it is run wherever this check has a POSIX bash.
    if os.name != "posix" or shutil.which("bash") is None:
        return
    run = next((step.get("run", "") for step in steps if step.get("id") == "discover"), "")
    for wrong in discovery_misjudges(run):
        problems.append(f"trace-reconciliation.yml: discovery, {wrong} (#236)")
    counted = "tried=$((tried + 1)) ;;"
    plants = {"the first ready revision wins": ('if [ "$best_tried" = "0" ]; then break; fi', "break"),
              "the most attempts win": ('"$tried" -lt "$best_tried"', '"$tried" -gt "$best_tried"'),
              "the oldest wins a tie": ('"$tried" -lt "$best_tried"', '"$tried" -le "$best_tried"'),
              "any run's marker counts": ("*) ;; # another run's marker", f"*) {counted}"),
              "a dispatch's attempt does not count": ('workflow_dispatch main $R $R") ' + counted, 'none") ' + counted)}
    for label, (sound, planted) in plants.items():
        if sound not in run:
            problems.append(f"failed-revision control: {label} could not be planted")
        elif not discovery_misjudges(run.replace(sound, planted)):
            problems.append(f"failed-revision control: {label} was not noticed")


def seed_digest_bound_outside_artifact(workflow: dict) -> bool:
    """Whether the Model workflow's seed kernel is checked against a digest the plan job passes as a job output,
    not against a file in the same artifact as the seed."""
    jobs = workflow.get("jobs", {})
    plan, models = jobs.get("plan", {}), jobs.get("models", {})
    if plan.get("outputs", {}).get("seed-sha256") != "${{ steps.seed.outputs.sha256 }}":
        return False
    seed = [step for step in plan.get("steps", []) if step.get("id") == "seed"]
    if len(seed) != 1 or 'echo "sha256=' not in seed[0].get("run", "") or "$GITHUB_OUTPUT" not in seed[0].get("run", ""):
        return False
    for step in plan.get("steps", []):
        if "seed-kernel.sha256" in str(step.get("with", {}).get("path", "")):
            return False
    runs = [step for step in models.get("steps", []) if "tar -xf seed-kernel.tar" in step.get("run", "")]
    if len(runs) != 1:
        return False
    run, env = runs[0].get("run", ""), runs[0].get("env", {})
    check = run.find("sha256sum -c")
    return (env.get("SEED_SHA256") == "${{ needs.plan.outputs.seed-sha256 }}" and "seed-kernel.sha256" not in run
            and 'printf \'%s  seed-kernel.tar\\n\' "$SEED_SHA256" | sha256sum -c' in run
            and 0 <= check < run.find("tar -xf seed-kernel.tar"))


def gap_model_seed_digest_is_bound_outside_its_artifact() -> None:
    """The Model workflow checked the seed kernel against a hash kept in the same artifact as the seed, which
    catches a corrupt download but not a substituted one: whoever replaces the tar replaces its hash (issue 236)."""
    workflow = pinned_workflow_reader()().load((ROOT / ".github/workflows/models.yml").read_text(encoding="utf-8"))
    if not seed_digest_bound_outside_artifact(workflow):
        problems.append(".github/workflows/models.yml: check the seed kernel against a digest the plan job passes as a "
                        "job output before unpacking it, not against a file in the seed's own artifact (#236)")
    verify = ('mkdir -p out/seed\n          printf \'%s  seed-kernel.tar\\n\' "$SEED_SHA256" | sha256sum -c\n'
              '          tar -xf seed-kernel.tar -C out/seed\n')
    sound = {"jobs": {
        "plan": {"outputs": {"seed-sha256": "${{ steps.seed.outputs.sha256 }}"},
                 "steps": [{"id": "seed", "run": 'echo "sha256=$(x)" >> "$GITHUB_OUTPUT"'},
                           {"with": {"path": "seed-kernel.tar\nkept"}}]},
        "models": {"steps": [{"env": {"SEED_SHA256": "${{ needs.plan.outputs.seed-sha256 }}"}, "run": verify}]}}}

    def planted(change) -> dict:
        shape = copy.deepcopy(sound)
        change(shape["jobs"])
        return shape

    plants = {"sound": (sound, True),
              "hash in the artifact": (planted(lambda j: j["plan"]["steps"][1]["with"].update(
                  path="seed-kernel.tar\nseed-kernel.sha256")), False),
              "checked against the artifact's file": (planted(lambda j: j["models"]["steps"][0].update(
                  run=verify.replace("printf '%s  seed-kernel.tar\\n' \"$SEED_SHA256\" | sha256sum -c",
                                     "sha256sum -c seed-kernel.sha256"))), False),
              "no job output": (planted(lambda j: j["plan"].pop("outputs")), False),
              "checked after unpacking": (planted(lambda j: j["models"]["steps"][0].update(
                  run="tar -xf seed-kernel.tar -C out/seed\n" + verify.replace("          tar -xf seed-kernel.tar -C out/seed\n", ""))), False),
              "digest not from the plan job": (planted(lambda j: j["models"]["steps"][0]["env"].update(
                  SEED_SHA256="${{ env.SEED }}")), False)}
    for label, (shape, expected) in plants.items():
        if seed_digest_bound_outside_artifact(shape) is not expected:
            problems.append(f"seed digest control: {label} was not judged {expected}")


def gap_pattern_matching_does_not_backtrack_without_bound() -> None:
    """A `match` pattern with many stars made the reference matcher try every split of every star, so a file name of
    45 letters against thirteen stars and no match never finished (issue 208). The reference matcher must answer that
    shape at once and agree with the plain recursive definition of the pattern language on small names."""
    import itertools
    import host

    def plain(pattern: str, name: str) -> bool:
        """The definition, written as the recursion it is, for names too short for its cost to matter."""
        if not pattern:
            return not name
        if pattern[0] == "*":
            return any(plain(pattern[1:], name[i:]) for i in range(len(name) + 1))
        if pattern[0] == "[":
            return bool(name) and pattern[1] <= name[0] <= pattern[3] and plain(pattern[5:], name[1:])
        return bool(name) and name[0] == pattern[0] and plain(pattern[1:], name[1:])

    stars = "*a" * 13 + "*b"
    # A child process, so that a matcher that does not finish is ended and reported instead of stalling the check.
    probe = ("import sys; sys.path.insert(0, sys.argv[1]); import host; "
             "print(host.segment_matches(sys.argv[2], 'a' * 45), host.segment_matches(sys.argv[2][:-1], 'a' * 45))")
    try:
        done = subprocess.run([sys.executable, "-c", probe, str(ROOT / "tools"), stars], capture_output=True, text=True, timeout=30)
        if done.returncode != 0 or done.stdout.split() != ["False", "True"]:
            problems.append(f"pattern matching: thirteen stars against 45 letters answered {done.stdout.split()} (exit {done.returncode}), not False and True")
    except subprocess.TimeoutExpired:
        problems.append("pattern matching: thirteen stars against 45 letters did not answer within 30 seconds")
    tokens = ["*", "a", "b", "[a-b]", "[b-b]"]
    names = ["".join(item) for size in range(0, 6) for item in itertools.product("ab", repeat=size)]
    for size in range(0, 5):
        for parts in itertools.product(tokens, repeat=size):
            pattern = "".join(parts)
            for name in names:
                if host.segment_matches(pattern, name) != plain(pattern, name):
                    problems.append(f"pattern matching: {pattern!r} against {name!r} differs from the recursive definition")
                    return
    # The control that the comparison can fail: a matcher that reads `*` as one character is refused by the same loop.
    wrong = lambda pattern, name: plain(pattern.replace("*", "[a-b]"), name)  # noqa: E731
    if all(wrong(pattern, name) == plain(pattern, name) for pattern, name in (("*", ""), ("*", "ab"), ("a*", "a"))):
        problems.append("pattern matching control: a planted matcher was not told apart from the definition")


def gap_status_judge_ends_a_command_that_does_not_answer() -> None:
    """The status judge's unit tests replace the process call, so none noticed that the call carried no time limit:
    a status command that never answers (issue 208) would have held the judge for ever. A real command that sleeps is
    given a short limit and must leave the case unfinished soon after it, for each of the three roles."""
    import time
    sleeper = [sys.executable, "-c", "import time; time.sleep(40)"]
    case = {"name": "a command that does not answer", "files": {}, "providers": {}, "ledgers": [], "policy": {}, "expect": {}}
    for role, call in (("status command", lambda: run_status_cases.run(sleeper, case, {}, {}, "status command")),
                       ("independent scenario", lambda: run_status_cases.scenario_report(sleeper, {"steps": [{}]}))):
        started = time.monotonic()
        try:
            with patch.object(run_status_cases, "COMMAND_TIMEOUT", 1):
                call()
            problems.append(f"status judge control: a {role} that never answers was not left unfinished")
        except run_status_cases.Unfinished as err:
            if "timed out" not in str(err):
                problems.append(f"status judge control: a {role} that never answers was left unfinished for another reason: {err}")
        if time.monotonic() - started > 20:
            problems.append(f"status judge: a {role} that never answers held the judge for {time.monotonic() - started:.0f} seconds with a limit of 1")
def gap_status_judge_sees_a_provider_left_running() -> None:
    """The case "a provider slower than the deadline" read the providers' records as soon as the command returned, and
    nothing else looked at its sleeping provider: a status command that never ended it matched (issue 200, decision
    0051). The reference status command, with its one way of ending a provider made to do nothing, is put to that case
    through the judge's own `judge`, and must be rejected for the provider it left running; the reference as it is
    must match."""
    import time
    spec = json.loads(run_status_cases.CASES.read_text(encoding="utf-8"))
    case = next((each for each in spec["cases"] if each["name"] == "a provider slower than the deadline"), None)
    if case is None:
        problems.append("status judge control: the case 'a provider slower than the deadline' is gone")
        return
    tools = str(ROOT / "tools")
    never_ends = [sys.executable, "-c",
                  "import runpy, sys; sys.path.insert(0, sys.argv[1]); import provider_host; "
                  "provider_host.Tree.end = lambda self: None; sys.argv = sys.argv[1:]; "
                  "runpy.run_path(sys.argv[0] + '/project_status.py', run_name='__main__')", tools]
    started = time.monotonic()
    try:
        left = run_status_cases.judge(case, spec["site"], never_ends, ["no-kernel-is-asked-for-a-refusal"])
        if not any("still running" in problem for problem in left):
            problems.append(f"status judge control: a status command that never ends its provider matched the slow-provider case ({left})")
        kept = run_status_cases.judge(case, spec["site"], run_status_cases.REFERENCE, ["no-kernel-is-asked-for-a-refusal"])
        if kept:
            problems.append(f"status judge control: the reference was rejected on the slow-provider case: {kept}")
    except (run_status_cases.Unfinished, run_status_cases.Skip) as err:
        problems.append(f"status judge control: the slow-provider case did not finish: {err}")
    if time.monotonic() - started > 90:
        problems.append(f"status judge control: the slow-provider controls took {time.monotonic() - started:.0f} seconds")


def gap_tracked_files_are_all_seen() -> None:
    """The private-path guard read eight suffixes and missed every `.js` file, a Windows home path written with
    one backslash and a shell script with no suffix; a file tracked under any `target/` but the first kernel's
    was skipped by every check and refused by none; and a `git ls-files` that failed read as a clean tree."""
    import shutil
    import subprocess
    import tempfile
    if not shutil.which("git"):
        problems.append("tracked-file controls: git is not available, so the controls could not run")
        return
    global ROOT
    planted = {
        "kernel2/lib.js": "const home = '/Users/someone/work';\n",
        "notes.md": "Kept in C:\\Users\\someone\\work.\n",
        "tools/launch": "#!/bin/sh\necho hi\n",
        "kernel2/target/debug/a.o": "built\n",
    }
    expected = {
        "kernel2/lib.js": "contains a private or absolute path",
        "notes.md": "contains a private or absolute path",
        "tools/launch": "shell scripts are not allowed",
        "kernel2/target/debug/a.o": "a generated file is under version control",
    }
    sound = {"run.js": "#!/usr/bin/env node\nconsole.log(1);\n", "docs/a.md": "See C:Users and /home/ alone.\n"}
    saved_root, saved_problems, saved_git_dir = ROOT, list(problems), os.environ.get("GIT_DIR")
    with tempfile.TemporaryDirectory(prefix="dodona-tracked-") as scratch:
        tree = pathlib.Path(scratch)
        for rel, text in {**planted, **sound}.items():
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (tree / rel).write_text(text, encoding="utf-8")
        quiet = {"cwd": tree, "capture_output": True,  # never the real repository's index, whatever git is told outside
                 "env": {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}}
        subprocess.run(["git", "init", "-q"], **quiet)
        subprocess.run(["git", "add", "-f", "."], **quiet)
        try:
            ROOT = tree
            problems.clear()
            gap_nothing_private_or_unportable()
            gap_no_generated_files_are_tracked()
            seen = list(problems)
            problems.clear()
            os.environ["GIT_DIR"] = str(tree / "no-such-git-directory")
            gap_no_generated_files_are_tracked()
            unlisted = list(problems)
        finally:
            ROOT = saved_root
            problems[:] = saved_problems
            if saved_git_dir is None:
                os.environ.pop("GIT_DIR", None)
            else:
                os.environ["GIT_DIR"] = saved_git_dir
    for rel, reason in expected.items():
        if not any(line.startswith(f"{rel}: ") and reason in line for line in seen):
            problems.append(f"tracked-file control: {rel} was not refused ({reason})")
    for rel in sound:
        if any(line.startswith(f"{rel}: ") for line in seen):
            problems.append(f"tracked-file control: {rel} was refused, and it is sound")
    if not unlisted:
        problems.append("tracked-file control: a git that could not list the files was read as a clean tree")


def gap_reference_tools_miss_nothing_they_are_given() -> None:
    """A review found five small tools that took less than they were given for all of it: a tool-tree listing
    naming one path twice got a digest; a property on a `.cfg` continuation line needed no planted defect; a model
    run that explored no state was judged passed; a form feed started a Node test line; an empty intents folder read
    as every intent readable. And a link to a file differing only in letter case passed on macOS and Windows."""
    global ROOT
    import tempfile
    import tooltree
    from importlib import util as import_util
    sys.path.insert(0, str(ROOT / "providers" / "tlc"))
    import judge as tlc_judge
    item = {"path": "a", "kind": "file", "identity": "sha256:" + "0" * 64}
    try:
        tooltree.digest([item, dict(item)])
        problems.append("tools/tooltree.py: a listing naming one path twice got a digest")
    except tooltree.Unusable as err:
        if str(err) != "colliding-paths":
            problems.append(f"tools/tooltree.py: a listing naming one path twice was refused as {err}, not colliding-paths")
    case = {"config": "c.cfg", "expect": "no-violation", "expect_exit": 0}
    finished = "Model checking completed. No error has been found.\n9 states generated, {} distinct states found, 0 states left on queue.\n"
    for states, expected in (("5", True), ("0", False)):
        if tlc_judge.judge(case, 0, finished.format(states))["match"] is not expected:
            problems.append(f"providers/tlc/judge.py: a run with {states} distinct states was not judged match={expected}")
    spec = import_util.spec_from_file_location("node_test_provider", ROOT / "providers" / "node-test" / "provider.py")
    node_test = import_util.module_from_spec(spec)
    spec.loader.exec_module(node_test)
    for text, names in (("test('a', () => {});\n", ["a"]), ("const x = 1;\ftest('a', () => {});\n", []),
                        ("const x = 1;\vtest('a', () => {});\n", [])):
        if node_test.tests_in(text)[0] != names:
            problems.append(f"providers/node-test/provider.py: {text!r} was read as declaring {node_test.tests_in(text)[0]}")
    import intents  # noqa: F401  puts the intents provider's reader on the path
    import intents_md
    saved_root, saved_intents_root, saved_problems = ROOT, intents_md.ROOT, list(problems)
    with tempfile.TemporaryDirectory(prefix="dodona-small-tools-") as scratch:
        tree = pathlib.Path(scratch)
        (tree / "intents").mkdir()
        (tree / "spec" / "m").mkdir(parents=True)
        (tree / "spec" / "m" / "expected.json").write_text(json.dumps({"cases": [
            {"config": "design.cfg", "expect": "no-violation"},
            {"config": "mutant_good.cfg", "expect": "violation", "of": "Good"}]}), encoding="utf-8")
        (tree / "spec" / "m" / "design.cfg").write_text(
            "INIT Init\nNEXT Next\nINVARIANT Good\n    OnTheNextLine\n  INVARIANTS Indented \\* a comment\n"
            "(* INVARIANT Commented *)\n", encoding="utf-8")
        (tree / "a.md").write_text("[b](B.md) and [c][c]\n\n[c]: missing.md\n", encoding="utf-8")
        (tree / "b.md").write_text("b\n", encoding="utf-8")
        try:
            intents_md.ROOT = tree
            shown = io.StringIO()
            with contextlib.redirect_stdout(shown):
                empty = intents_md.main(False)
            empty_shown = shown.getvalue()
            ROOT = tree
            problems.clear()
            gap_every_property_has_a_defect()
            check_links()
            seen = list(problems)
        finally:
            ROOT, intents_md.ROOT = saved_root, saved_intents_root
            problems[:] = saved_problems
    if empty == 0:
        problems.append("tools/intents.py: an intents folder holding no intent was read as every intent readable")
    if '"readable": 0' not in empty_shown:
        problems.append(f"providers/intents/intents_md.py: no intents printed {empty_shown.strip()!r}, not a readable count of 0")
    for prop in ("OnTheNextLine", "Indented"):
        if not any(f"{prop} is checked in design.cfg" in line for line in seen):
            problems.append(f"gap_every_property_has_a_defect: {prop} in a .cfg needed no planted defect")
    for prop in ("Good", "Commented", "Init", "Next"):
        if any(f" {prop} is checked" in line for line in seen):
            problems.append(f"gap_every_property_has_a_defect: {prop} was taken for an unwitnessed property")
    for target in ("B.md", "missing.md"):
        if not any(line == f"a.md: broken link to {target}" for line in seen):
            problems.append(f"check_links: a link to {target} was not refused")


def gap_harness_refuses_a_short_key_and_an_unstarted_checker() -> None:
    """The reference harness signed with an empty key (`bytes.fromhex("")` is `b""`), as did `attest.py sign`, and
    a checker that could not start was read as a refusal of the known-wrong case (issue 215)."""
    import argparse
    import subprocess
    import tempfile
    nods = [sys.executable, "-c", "print('agreed')"]
    with tempfile.TemporaryDirectory(prefix="dodona-harness-key-") as scratch:
        room = pathlib.Path(scratch)
        for name, text in {"work": "w\n", "criteria": "c\n", "brief": "b\n", "wrong": "x\n", "right": "y\n",
                           "empty.key": "", "short.key": "ab" * 31, "full.key": "ab" * 32}.items():
            (room / name).write_text(text, encoding="ascii")

        def made(key: str, checker: list[str]):
            args = argparse.Namespace(key_file=str(room / key), key_name="k", ticket="t", kind="review", target="x",
                                      intent="0001", criterion=None, worker_id="w", worker_session="s", brief_from="owner",
                                      work=str(room / "work"), criteria=str(room / "criteria"), brief=str(room / "brief"),
                                      known_wrong=str(room / "wrong"), known_right=str(room / "right"), known_from="owner",
                                      checker_make=None, worker_make=None)
            try:
                return harness.run(args, checker)
            except (ValueError, harness.CheckerUnfinished) as err:
                return err
        for key, signs in (("empty.key", False), ("short.key", False), ("full.key", True)):
            if isinstance(made(key, nods), dict) is not signs:
                problems.append(f"tools/harness.py: a record was {'not ' if signs else ''}signed with {key}")
            said = subprocess.run([sys.executable, str(ROOT / "tools" / "attest.py"), "sign", "--key-file", str(room / key),
                                   "--key-name", "k", "--covers", "kind"], input=b'{"kind": "review"}', capture_output=True)
            if (said.returncode == 0) is not signs:
                problems.append(f"tools/attest.py sign: exited {said.returncode} with {key}")
        if not isinstance(made("full.key", [str(room / "no-such-checker")]), harness.CheckerUnfinished):
            problems.append("tools/harness.py: a checker that could not start was read as a verdict")


def gap_harness_command_refuses_an_unstarted_checker() -> None:
    """With a valid key, the ordinary `tools/harness.py` command exited 0 and signed `known_bad.rejected_wrong: true`
    and `fresh_context: true` for a checker that never started; only callers that asked for strict refused it
    (issue 215). The command now refuses it, and the harness judge has a case for it through the command line."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="dodona-harness-cli-") as scratch:
        room = pathlib.Path(scratch)
        for name, text in {"work": "w\n", "criteria": "c\n", "brief": "b\n", "wrong": "x\n", "right": "y\n",
                           "full.key": "ab" * 32}.items():
            (room / name).write_text(text, encoding="ascii")

        def command(checker: list[str]) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, str(ROOT / "tools" / "harness.py"), "--key-file", str(room / "full.key"),
                                   "--key-name", "k", "--ticket", "t", "--kind", "review", "--target", "x", "--intent", "0001",
                                   "--worker-id", "w", "--worker-session", "s", "--brief-from", "owner",
                                   "--work", str(room / "work"), "--criteria", str(room / "criteria"), "--brief", str(room / "brief"),
                                   "--known-wrong", str(room / "wrong"), "--known-right", str(room / "right"), "--", *checker],
                                  capture_output=True, text=True, timeout=120)
        # The control: the same command line with a checker that starts and answers signs a record, so the refusal
        # below is the harness refusing the checker, not the command line refusing its arguments.
        started = command([sys.executable, "-c", "print('agreed')"])
        if started.returncode != 0 or '"attestation"' not in started.stdout:
            problems.append(f"tools/harness.py: the control with a checker that starts did not sign (exit {started.returncode})")
        unstarted = command([str(room / "no-such-checker")])
        if unstarted.returncode == 0 or unstarted.stdout.strip() or "did not finish" not in unstarted.stderr:
            problems.append(f"tools/harness.py: a checker that could not start was signed by the ordinary command "
                            f"(exit {unstarted.returncode}, {len(unstarted.stdout.strip())} bytes on standard output)")
    case = getattr(run_harness_check, "command_refuses_unstarted", None)
    if case is None:
        problems.append("tools/run_harness_check.py: no case judges a checker that cannot start through the command line")
        return
    record = json.dumps({"result": "refused", "fresh_context": True, "known_bad": {"rejected_wrong": True}, "attestation": {}})
    signed = (0, record + "\n", "")
    if case(signed, (2, "", "harness: the checker did not finish: FileNotFoundError\n")) is not True:
        problems.append("tools/run_harness_check.py: the command-line case refuses a refusal of an unstarted checker")
    if case(signed, signed) is not False:
        problems.append("tools/run_harness_check.py: the command-line case accepts the lenient record for an unstarted checker")


STAGE0_PLATFORM_FILES = ("tools/host.py", "tools/status.py")
ARCH_NAMES = re.compile(r"aarch64|x86_64|arm64|amd64")


def gap_stage0_platform_comes_from_the_site() -> None:
    """The stage-0 host wrote the platform of this repository's own runner into evidence as a constant, in a
    tool outside `.github/`, where ARCHITECTURE.md says it is the platform the executor ran on (rule 9)."""
    import host
    if not ARCH_NAMES.search('body = {"platform": "linux/aarch64"}') or ARCH_NAMES.search('body = {"platform": platform_name()}'):
        problems.append("stage-0 platform control: the architecture names are not told from code that names none")
    for rel in STAGE0_PLATFORM_FILES:
        for number, line in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
            if ARCH_NAMES.search(line):
                problems.append(f"{rel}:{number}: names a platform; take it from the site's executor file")
    site = json.loads((ROOT / ".github" / "site" / "executor.json").read_text(encoding="utf-8")).get("platform")
    if not isinstance(site, dict) or host.PLATFORM != site:
        problems.append("tools/host.py: PLATFORM is not the platform in .github/site/executor.json")
    name = getattr(host, "platform_name", None)
    if name is None or not isinstance(site, dict) or name() != f"{site.get('os')}/{site.get('arch')}":
        problems.append("tools/host.py: the evidence's platform is not made from the site's platform")


def gap_trusted_base_names_processes_beyond_the_host():
    """The kit said a process that leaves its provider's or executor's group or job is beyond what a host can end,
    and every host left one running, but the trusted base that every status rests on did not name it."""
    readme = (ROOT / "conformance" / "README.md").read_text(encoding="utf-8")
    limit = "A process that deliberately leaves a provider's or an executor's process group or job; no host is judged on ending it."
    stated = limit in readme
    model = (ROOT / "MODEL.md").read_text(encoding="utf-8")
    section = re.search(r"^## 6\. Trusted base\n(.*?)^## 7\.", model, re.S | re.M)
    items = re.findall(r"^\d+\. (.*)$", section.group(1), re.M) if section else []
    assumed = any("process group" in item and "job" in item for item in items)
    if stated and not assumed:
        problems.append("MODEL.md section 6: the trusted base must name the assumption that a provider or executor "
                        "leaves no process outside its process group or job, while conformance/README.md says no host ends one")
    if assumed and not stated:
        problems.append("conformance/README.md: the known limits no longer say, word for word, that a process leaving a "
                        "provider's or executor's process group or job is not judged; MODEL.md's trusted base still assumes it. "
                        "Change both together")


def session_judge_allowance(limits: dict) -> float:
    """The seconds the session judge waits for a host on a case with `limits`, read from its own expression."""
    tree = ast.parse((ROOT / "tools" / "run_provider_cases.py").read_text(encoding="utf-8"))
    judge = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "judge_case")
    value = next(node.value for node in ast.walk(judge) if isinstance(node, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "allowed" for t in node.targets))
    return eval(compile(ast.Expression(value), "run_provider_cases.py", "eval"),  # noqa: S307  the repository's own judge
                dict(vars(run_provider_cases), limits=limits))


def confirm_bound_timing_problems(bound: int) -> list[str]:
    """How the session judge times stand-in answers: a `teardown` answer inside the deadline, the grace and the
    confirm bound is in time; any other answer later than the deadline and the grace is not (decision 0051)."""
    limits = json.loads((ROOT / "conformance" / "provider" / "cases.json").read_text(encoding="utf-8"))["limits"]
    late = limits["deadline_ms"] + limits["grace_ms"]
    teardown = {"outcome": "error", "reason": "teardown"}
    found = []
    timed = lambda case, answer, took: any(p.startswith("took ") for p in run_provider_cases.answer_problems(case, answer, took, limits))  # noqa: E731
    if timed(teardown, teardown, late + bound * 1000):
        found.append("tools/run_provider_cases.py: a teardown answer inside the deadline, the grace and the "
                     f"{bound} s confirm bound is rejected for time")
    if not timed(teardown, teardown, late + bound * 1000 + 1):
        found.append("tools/run_provider_cases.py: a teardown answer past the confirm bound is not rejected for time")
    for answer in ({"outcome": "ok"}, {"outcome": "error", "reason": "deadline"}):
        if not timed(answer, answer, late + 1):
            found.append(f"tools/run_provider_cases.py: an answer {answer} later than the deadline and the grace "
                         "is not rejected for time")
    return found


def gap_judges_wait_out_the_confirm_bound() -> None:
    """A host may take the contract's whole bound to confirm that what it started is gone, and then answers
    `teardown` ("Ending what a host started"). The session judge gave a host the deadline, the grace and 20 s,
    less than that bound, so a first kernel that ended only its provider was unfinished instead of rejected."""
    readme = (ROOT / "conformance" / "README.md").read_text(encoding="utf-8")
    found = re.search(r"have one total bound of (\d+) seconds", readme)
    if not found:
        problems.append("conformance/README.md: 'Ending what a host started' no longer states the confirm bound "
                        "as 'one total bound of N seconds'")
        return
    bound = int(found.group(1))
    problems.extend(confirm_bound_timing_problems(bound))
    if getattr(run_provider_cases, "CONFIRM_BOUND_SECONDS", None) != bound:
        problems.append(f"tools/run_provider_cases.py: CONFIRM_BOUND_SECONDS must be the contract's confirm bound, {bound} s")
    # After `shutdown` a host gives its provider up to one second (conformance/README.md, "Reading").
    grace = 1
    limits = json.loads((ROOT / "conformance" / "provider" / "cases.json").read_text(encoding="utf-8"))["limits"]
    allowed = session_judge_allowance(limits)
    needed = (limits["deadline_ms"] + limits["grace_ms"]) / 1000 + bound
    if allowed < needed:
        problems.append(f"tools/run_provider_cases.py: the session judge allows a host {allowed:g} s, less than the "
                        f"deadline, the grace and the {bound} s confirm bound ({needed:g} s)")
    check_default = re.search(r'case\.get\("deadline_ms", (\d+)\)', (ROOT / "tools" / "run_check_cases.py").read_text(encoding="utf-8"))
    check_cases = (ROOT / "conformance" / "provider" / "check-cases.json").read_text(encoding="utf-8")
    check_deadline = max([int(check_default.group(1)) if check_default else 0]
                         + [int(n) for n in re.findall(r'"deadline_ms": *(\d+)', check_cases)]) / 1000
    project = "".join((ROOT / "conformance" / "project" / name).read_text(encoding="utf-8")
                      for name in ("cases.json", "run-cases.json"))
    project_deadline = max(int(n) for n in re.findall(r'"deadline_ms": *(\d+)', project)) / 1000
    for judge, allowed, deadline in (("run_check_cases.py HOST_SECONDS", run_check_cases.HOST_SECONDS, check_deadline),
                                     ("run_status_cases.py COMMAND_TIMEOUT", run_status_cases.COMMAND_TIMEOUT, project_deadline),
                                     ("run_run_cases.py TIMEOUT", run_run_cases.TIMEOUT, project_deadline)):
        if allowed < deadline + grace + bound:
            problems.append(f"tools/{judge}: a host is allowed {allowed:g} s, less than the deadline {deadline:g} s, "
                            f"the grace and the {bound} s confirm bound")


def gap_project_doubts_agree_everywhere() -> None:
    """The contract's list of project doubts lost one doubt and gave another the wrong condition, while both kernels and
    the reference agreed with each other (issue 248). The contract, the reference and both kernels must hold the same
    doubt strings in the same order."""
    contract = (ROOT / "conformance" / "README.md").read_text(encoding="utf-8")
    at = contract.find("`project_doubts` lists, in this order and in these words")
    listed: list[str] = []
    if at >= 0:
        for line in contract[at:].splitlines()[1:]:
            if not line.strip():
                if listed:
                    break
                continue
            item = re.match(r"\s*\d+\. `([^`]+)`", line)
            if item is None:
                break
            listed.append(item.group(1))
    import project_status as reference  # noqa: PLC0415 - read only by this check
    out = {"policy_not_applied": ["x"], "not_checkable": ["o"],
           "judged": {"policy": {"required": ["a"], "min_hard_gates": 1}, "intents": {"a": {"children": ["b"]}}}}
    out["project_doubts"] = reference.doubts(out, True, True, [reference.UNKNOWN_SCOPE_DOUBT, reference.UNRESOLVED_SCOPE_DOUBT],
                                             [reference.DEFERRED_UNJUDGED, reference.VARYING_UNJUDGED]) \
        + reference.ledger_doubts({"torn": True}, ["l"])
    # Decision 0055 rules 1 and 2 give at most one of their two doubts to one request; both are put in place here
    # only so that each one's position is compared with the contract's.
    reference.set_policy_doubts(out["project_doubts"], [reference.REFERENCE_DOUBT, reference.CHANGE_POLICY_DOUBT])
    # The clock and the runs doubts are read from the status report (decision 0055, rule 5): one that raises both.
    reference.reconcile_report(out, {"intents": {"a": {"gates": {"hard": 1}, "deferred_schedule": {"1": {"state": "unrecorded"}}}},
                                     "project": {"status": "passed", "deferred_unresolved": True, "varying_unresolved": True,
                                                 "amendments_pending": 1}})
    python = out["project_doubts"]
    rust_source = (ROOT / "kernel" / "src" / "project_status.rs").read_text(encoding="utf-8")
    block = re.search(r"let doubts: Vec<&str> = \[(.*?)\]\s*\.into_iter\(\)", rust_source, re.S)
    # The doubts are the literals with a space in them; the others name report fields.
    rust = [text for text in re.findall(r'"((?:[^"\\]|\\.)*)"', block.group(1)) if " " in text] if block else []
    js_source = (ROOT / "kernel2" / "project-status.js").read_text(encoding="utf-8")
    table = re.search(r"const DOUBTS = \{(.*?)\n\};", js_source, re.S)
    words = {key: single or double for key, single, double in
             re.findall(r"(\w+): (?:'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\")", table.group(1) if table else "")}
    javascript = [words.get(key, f"?{key}") for key in re.findall(r"doubts\.push\(DOUBTS\.(\w+)\)", js_source)]
    if len(listed) < 2:
        problems.append("conformance/README.md: the list of project doubts is not a numbered list of quoted doubts")
    for name, found in (("tools/project_status.py", python), ("kernel/src/project_status.rs", rust),
                        ("kernel2/project-status.js", javascript)):
        if found != listed:
            problems.append(f"project doubts: {name} holds {found}, the contract lists {listed}")


def gap_deferred_clock_doubt_follows_the_schedule_state() -> None:
    """One doubt covered a deferred gate in any state, its wording said no status rule reads a deferred limit, and a
    pending gate kept the project from passing (decision 0055, rule 5). The native cases must hold a pending gate under
    a passed project with no doubt, the clock doubt for each state in which the clock has not started or cannot run,
    and an overdue gate that leaves the project unknown with no doubt; each kernel must plant both a pending gate
    raised as a doubt and an unrecorded one dropped, each naming the case that catches it."""
    clock = "a deferred gate's clock has not started or cannot run"
    cases = {case["name"]: case.get("expect", {}) for case in
             json.loads((ROOT / "conformance" / "project" / "cases.json").read_text(encoding="utf-8"))["cases"]}
    pending = "a deferred gate within its limit raises no doubt"
    unrecorded = "a deferred gate with no recorded delivery keeps the project from passing"
    wanted = {
        pending: ("passed", "passed", []),
        unrecorded: ("passed", "unknown", [clock]),
        "a deferred gate with no clock is a doubt": ("passed", "unknown", [clock]),
        "a deferred limit above the policy's maximum is a doubt": ("passed", "unknown", [clock]),
        "a deferred limit given as null is a clock that cannot run": ("passed", "unknown", [clock]),
        "a current owner delivery makes an open deferred gate overdue": ("unknown", "unknown", []),
    }
    for name, (status, stated, doubts) in wanted.items():
        expect = cases.get(name)
        if expect is None or (expect.get("status", {}).get("project"), expect.get("project_status"),
                              expect.get("project_doubts")) != (status, stated, doubts):
            problems.append(f"conformance/project/cases.json: the deferred clock case {name!r} must expect "
                            f"project {status}, project_status {stated} and doubts {doubts}")
    for directory, prefix in (("kernel", "status-judge: "), ("kernel2", "run_status_cases: ")):
        plants = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
        witnesses = {plant.get("witness") for plant in plants if "deferred gate" in plant["name"]}
        for case in (pending, unrecorded):
            if prefix + case not in witnesses:
                problems.append(f"{directory}/defects.json: no planted defect of the deferred clock doubt names {case!r}")


def gap_session_probe_fits_the_message_schema() -> None:
    """The one request a session sends was a `decision.index` request without `binding`, a message the schema forbids,
    in the contract, the judge, the reference host and both kernels alike (issue 275). The request the session text
    gives, the one the judge requires of every host (which is how both kernels are held to it) and the one the
    reference sends must be one message, and that message must fit protocol/messages.schema.json."""
    import provider_host  # noqa: PLC0415 - read only by this check
    schemas = {path.name: json.loads(path.read_text(encoding="utf-8"))
               for path in sorted((ROOT / "protocol").glob("*.schema.json"))}
    deadline = 30000
    contract = (ROOT / "conformance" / "README.md").read_text(encoding="utf-8")
    given = re.search(r"The host then sends one request, `(\{.*?\})`", contract)
    stated = None
    if given is None:
        problems.append("conformance/README.md: the session text no longer gives its request as one JSON object")
    else:
        try:
            stated = json.loads(given.group(1).replace('"deadline_ms": D', f'"deadline_ms": {deadline}'))
        except ValueError as err:
            problems.append(f"conformance/README.md: the session's request is not JSON with D for the deadline: {err}")
    judge = "the session judge (tools/run_provider_cases.py)"
    sources = {"the session text in conformance/README.md": stated,
               judge: run_provider_cases.session_request(deadline),
               "the reference host (tools/provider_host.py)": provider_host.probe(deadline)}
    for where, message in sources.items():
        if message is None:
            continue
        if message != sources[judge]:
            problems.append(f"session probe: {where} sends {json.dumps(message)}, the judge requires "
                            f"{json.dumps(sources[judge])}")
        found = schema_errors(message, schemas["messages.schema.json"], schemas, "messages.schema.json")
        if found:
            problems.append(f"session probe: {where} gives a message protocol/messages.schema.json forbids: "
                            + "; ".join(found))
    # The reading must be able to refuse: a body without its files, or with a key the schema does not allow.
    planted = run_provider_cases.session_request(deadline)
    for change, body in (("no files", {k: v for k, v in planted["body"].items() if k != "files"}),
                         ("an unknown key", {**planted["body"], "extra": 1})):
        if not schema_errors({**planted, "body": body}, schemas["messages.schema.json"], schemas,
                             "messages.schema.json"):
            problems.append(f"session probe check: a request body with {change} was not refused")


def provider_kit_problems(cases: list[dict], planted: str, workflow: str, guide: str, readme: str) -> list[str]:
    """What would let a rule of the provider kit go unshown, unrun or untold (decision 0072)."""
    found = []
    if not cases or (cases[0]["mode"], cases[0]["breaks"], cases[0]["exit"]) != ("well-behaved", [], 0):
        found.append("the first case must be the well-behaved control, accepted")
    elif cases[0].get("judged") != "session and wire judged; answers not judged":
        found.append("the well-behaved control must require the result to say that the answers were not judged")
    shown = {rule for case in cases for rule, _ in case["breaks"]}
    for rule in sorted(set(run_provider_kit.RULES) - shown):
        found.append(f"no planted provider breaks the rule {rule}, so nothing shows that the kit can reject for it")
    for rule in sorted(shown - set(run_provider_kit.RULES)):
        found.append(f"a case expects the rule {rule}, which the kit does not have")
    for case in cases:
        if case["mode"] != "well-behaved" and f'"{case["mode"]}"' not in planted:
            found.append(f"the mode {case['mode']} is not in the planted provider, so its case runs the control")
        if case["exit"] != (1 if case["breaks"] else 0):
            found.append(f"the mode {case['mode']} expects exit status {case['exit']}")
    names = [case["mode"] for case in cases]
    if len(names) != len(set(names)):
        found.append("a case is listed twice")
    if not re.search(r"^        run: \$\{\{ matrix\.python \}\} conformance/provider/run_provider_kit\.py --self-test$", workflow, re.M):
        found.append(".github/workflows/checks.yml does not run the kit's own cases")
    if not re.search(r"^        run: \$\{\{ matrix\.python \}\} conformance/provider/run_provider_kit\.py --shipped$", workflow, re.M):
        found.append(".github/workflows/checks.yml does not judge the shipped providers with the kit")
    for rule in run_provider_kit.RULES:
        if f"\n| `{rule}` | " not in guide:
            found.append(f"docs/writing-a-provider.md has no row saying what the kit's rule {rule} requires")
    for name, text in (("docs/writing-a-provider.md", guide), ("conformance/README.md", readme)):
        if '`"fixture": "not-built"`' not in text:
            found.append(f"{name} does not say that part 3 of the provider kit is not built")
        if "`session and wire judged; answers not judged`" not in text:
            found.append(f"{name} does not give the words a result of the provider kit is reported in")
        if "does not look for files a provider reads and does not declare" not in text:
            found.append(f"{name} does not say that the provider kit looks for no undeclared input")
    if run_provider_kit.GRACE_SECONDS != 1 or "up to one second after `shutdown`" not in guide:
        found.append("the provider kit and the guide give a provider different times to exit")
    return found


def gap_provider_kit_shows_every_rule() -> None:
    """The kit judged hosts only, so nothing could say that a provider keeps the protocol (decision 0072). Every rule
    of the provider kit needs a planted provider that breaks it, the kit's own cases must run in CI, the guide must
    state each rule, both documents must say that part 3 is not built, and a mistake of the kit must never be told as the provider's: its requests fit the schema,
    one that does not is a defect of the kit, and its schema reader finds nothing wrong with the guide's messages."""
    kit = run_provider_kit
    cases = json.loads((ROOT / "conformance" / "provider" / "kit-cases.json").read_text(encoding="utf-8"))["cases"]
    planted = (ROOT / "conformance" / "provider" / "planted_provider.py").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    readme = (ROOT / "conformance" / "README.md").read_text(encoding="utf-8")
    problems.extend(f"provider kit: {found}" for found in provider_kit_problems(cases, planted, workflow, guide, readme))
    for what, changed in {
            "a rule with no planted provider": ([c for c in cases if ["echo", "changed"] not in c["breaks"]], planted, workflow, guide, readme),
            "a case for a rule the kit lacks": (cases + [{"mode": "wrong-id", "breaks": [["no-such", "x"]], "exit": 1}],
                                                planted, workflow, guide, readme),
            "a mode the provider lacks": (cases, planted.replace('"wrong-echo"', '"other"'), workflow, guide, readme),
            "a missing control": (cases[1:], planted, workflow, guide, readme),
            "a workflow that does not run the cases": (cases, planted, workflow.replace("run_provider_kit.py --self-test", "run_provider_kit.py"), guide, readme),
            "a workflow that does not judge the shipped providers": (cases, planted, workflow.replace("run_provider_kit.py --shipped", "run_provider_kit.py"), guide, readme),
            "a guide without a rule": (cases, planted, workflow, guide.replace("| `no-common-version` |", "| |"), readme),
            "a document that hides part 3": (cases, planted, workflow, guide, readme.replace("not-built", "passed")),
            "a control that lets a result say more": ([{**cases[0], "judged": "passed"}, *cases[1:]], planted, workflow, guide, readme),
            "a guide that says a polite provider passes": (cases, planted, workflow, guide.replace("answers not judged", "passed"), readme),
            "a document silent on undeclared inputs": (cases, planted, workflow, guide, readme.replace("does not look for files", "looks for files")),
            "a guide that gives another time to exit": (cases, planted, workflow, guide.replace("up to one second after", "some time after"), readme),
    }.items():
        if not provider_kit_problems(*changed):
            problems.append(f"provider kit check: {what} was not noticed")

    # The report: a rule nothing exercised is not held, and with part 3 not built no provider passes the kit.
    report = kit.Report()
    if report.exit_status() != 2 or "passed" in report.parts().values():
        problems.append("provider kit: a report of nothing exercised must be unfinished")
    if report.judged() != "session, wire and answers not judged":
        problems.append(f"provider kit: a report of nothing exercised says {report.judged()!r}")
    report.held.update(kit.RULES)
    if report.exit_status() != 0 or report.parts() != {"session": "passed", "wire": "passed", "fixture": "not-built"}:
        problems.append("provider kit: with every rule held, parts 1 and 2 pass and part 3 is not built")
    said = kit.result({"command": [], "files": []}, report)
    if said["passes_the_kit"] is not False or said["judged"] != "session and wire judged; answers not judged":
        problems.append(f"provider kit: with every rule held its result must not be a pass: {said}")
    lacking = {"provider", "protocol", "platform", "kit", "parts"} - {name for name, value in said.items() if value}
    if lacking or set(said["not_named"]) != {"kernels", "fixture", "tools"} or said["undeclared_inputs"] != "not looked for":
        problems.append(f"provider kit: its result must name what was judged with what, and what was not (decision 0072): {said}")

    # The run on the shipped providers: each is found, and none that breaks a rule is hidden by one that keeps them all.
    unfound = {path.name for path in (ROOT / "providers").iterdir() if path.is_dir()} - {pathlib.Path(command[-1]).parent.name for command in kit.shipped()}
    if unfound:
        problems.append(f"provider kit: --shipped finds no provider in providers/{', providers/'.join(sorted(unfound))}")
    # Issue 440: a program in providers/ is judged however it spells its manifest and wherever it is, unless a program that is
    # judged really imports it and it says nothing of a manifest. Any other file but a test, a document or data is named.
    spelled, runs = "import helper\nKIND = 'manifest'\nprint({'type': KIND})\n", "KIND = 'mani' + 'fest'\nif __name__ == '__main__':\n    pass\n"
    says = 'print({"type": "manifest"})\nif __name__ == "__main__":\n    pass\n'
    for what, files, judged, named in (
        ("a second provider in a folder", {"one/provider.py": says, "one/second.py": spelled + runs, "one/bare.py": spelled, "one/silent.py": runs,
                                           "one/other.js": "console.log({})\n", "one/helper.py": runs, "one/test_provider.py": "", "one/README.md": ""},
         ["one/provider.py", "one/second.py", "one/silent.py"], ["one/bare.py", "one/other.js"]),
        ("files at another depth", {"top.py": runs, "top.js": "", "one/provider.py": says, "one/sub/deep.py": runs, "one/sub/other.js": "",
                                    "one/__pycache__/provider.pyc": ""},
         ["one/provider.py", "one/sub/deep.py", "top.py"], ["one/sub/other.js", "top.js"]),
        ("an import only written about", {"one/provider.py": '"""\nimport quiet\n"""\n' + says, "one/quiet.py": runs}, ["one/provider.py", "one/quiet.py"], []),
        ("an import that never runs", {"one/provider.py": "if False:\n    import quiet\n" + says, "one/quiet.py": runs}, ["one/provider.py", "one/quiet.py"], []),
        ("a file named like a module of Python", {"one/provider.py": "from __future__ import annotations\nimport json\n" + says, "one/json.py": runs,
                                                  "one/__future__.py": runs}, ["one/__future__.py", "one/json.py", "one/provider.py"], []),
        ("two programs that import each other", {"one/a.py": "import b\n" + runs, "one/b.py": "import a\n" + runs}, ["one/a.py", "one/b.py"], []),
        ("a helper only a test imports", {"one/provider.py": says, "one/test_it.py": "import aid\n", "one/aid.py": ""}, ["one/provider.py"], ["one/aid.py"]),
        ("helpers imported in every way", {"one/provider.py": "import os, a; import b\nfrom c import x\nfrom sub import d\nfrom sub.e import y\n" + says,
                                           **{f"one/{name}.py": runs for name in "abc"}, "one/sub/d.py": "from . import f\nfrom .g import z\n" + runs,
                                           **{f"one/sub/{name}.py": runs for name in "efg"}}, ["one/provider.py"], []),
        ("files that cannot be read as Python", {"one/provider.py": says, "one/bytes.py": b"\xff\xfe\x00", "one/broken.py": "def (\n" + runs},
         ["one/broken.py", "one/provider.py"], ["one/bytes.py"]),
        ("a test that is not Python", {"one/provider.py": says, "one/test_it.js": ""}, ["one/provider.py"], ["one/test_it.js"])):
        with tempfile.TemporaryDirectory() as work:
            base = pathlib.Path(work).resolve()
            for name, text in files.items():
                (base / name).parent.mkdir(parents=True, exist_ok=True)
                (base / name).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
            try:
                found = [pathlib.Path(command[-1]).relative_to(base).as_posix() for command in kit.shipped(base)]
                left = [path.relative_to(base).as_posix() for path in kit.unaccounted(base)]
            except (OSError, ValueError) as error:
                problems.append(f"provider kit: --shipped stopped at {what}: {type(error).__name__}")
                continue
        if (found, left) != (judged, named):
            problems.append(f"provider kit: with {what}, --shipped judges {found} and names {left}, not {judged} and {named}")
    problems.extend(f"provider kit: {path.relative_to(ROOT).as_posix()} is neither judged by --shipped, imported by a provider nor a test"
                    for path in kit.unaccounted())
    keeps = [sys.executable, str(ROOT / "conformance" / "provider" / "planted_provider.py")]
    with contextlib.redirect_stdout(io.StringIO()) as told:
        if kit.judge_each([keeps], 30000, [pathlib.Path("providers/one/bare.py")]) != 2:
            problems.append("provider kit: --shipped ended as judged whole with a file it could not account for")
    if "NOT JUDGED one/bare.py" not in told.getvalue() or '"files_not_accounted_for": 1' not in told.getvalue():
        problems.append("provider kit: --shipped does not name a file it could not account for")
    for what, commands, wanted in (("a provider that breaks a rule, before one that holds them all", [[*keeps, "wrong-echo"], keeps], 1),
                                   ("a provider that holds every rule", [keeps], 0), ("no provider at all", [], 2)):
        with contextlib.redirect_stdout(io.StringIO()):
            ended = kit.judge_each(commands, 30000)
        if ended != wanted:
            problems.append(f"provider kit: --shipped ended with {ended} for {what}, not {wanted}")

    # The schema reader: no message of the guide is refused, and what Python would let through is.
    strict = 0
    for block in re.findall(r"^```json\n(.*?)^```$", guide, re.M | re.S):
        for text in block.splitlines():
            message = json.loads(text)
            strict += 1
            for wrong in kit.misfits(message):
                problems.append(f"provider kit: a message of the guide is refused: {message['type']}: {wrong}")
    if not strict:
        problems.append("provider kit: no message was read from the guide")
    schemas = kit.schemas()
    for what, value, shape in (("a name ending in a line feed", "sha256:" + "0" * 64 + "\n", {"$ref": "common.schema.json#/$defs/identity"}),
                               ("1 for true", 1, {"const": True}), ("true for 1", True, {"enum": [1]})):
        if not schema_errors(value, shape, schemas, "messages.schema.json"):
            problems.append(f"provider kit: its schema reader accepts {what}")

    # The kit's own requests: one for every capability, each fitting the schema; and one that does not fit is a defect
    # of the kit, in a run with a provider that keeps every rule.
    ref = {"path": "kit/a.txt", "identity": "sha256:" + "0" * 64}
    capabilities = schemas["common.schema.json"]["$defs"]["capability"]["enum"]
    for capability in capabilities:
        asked = {"type": "request", "id": "kit-1", "deadline_ms": 1, "capability": capability,
                 "body": kit.ask_body(capability, [ref, {**ref, "path": "kit/b.txt"}], ["a-tool"])}
        problems.extend(f"provider kit: its own request for {capability} does not fit the schema: {wrong}" for wrong in kit.misfits(asked))
    real = kit.ask_body
    provider = [sys.executable, str(ROOT / "conformance" / "provider" / "planted_provider.py")]
    with patch.object(kit, "ask_body", side_effect=lambda name, *rest: {} if name == "intent.index" else real(name, *rest)):
        report = kit.judge(provider, 30000, 30000)
    if report.broken or report.exit_status() != 2 or not any("the kit's own request for intent.index" in d for d in report.defects):
        problems.append(f"provider kit: a request of its own that breaks the schema must be its own defect: {report.defects} {report.broken}")
    with patch.object(kit.Conversation, "unasked", side_effect=RuntimeError("the kit broke")):
        report = kit.judge(provider, 30000, 30000)
    if report.broken or report.exit_status() != 2 or not report.defects:
        problems.append(f"provider kit: a failure of the kit itself must be its own defect: {report.defects} {report.broken}")


def gap_planted_defect_not_found_is_failed() -> None:
    """A planted defect that is not found had no stated verdict (issue 274, point 5): the guide said
    only when a defect is `passed`, never that a completed check which does not find the named
    violation is `failed`, not `error`. Both shipped check providers already answer that way. The
    guide and every `defect_of` schema description must state it."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))

    def descriptions(node) -> list[str]:
        found = []
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "defect_of" and isinstance(value, dict):
                    found.append(value.get("description", ""))
                else:
                    found.extend(descriptions(value))
        elif isinstance(node, list):
            for value in node:
                found.extend(descriptions(value))
        return found

    def guide_problems(text: str) -> list[str]:
        wanted = ("the defect survived", "`failed`, with `strength`, not `error`",
                  "reserve `error` for a check that could not answer")
        return [f"guide: does not state {phrase!r} for a planted defect that is not found"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(texts: list[str]) -> list[str]:
        phrase = "a completed check that does not find it is failed, not error"
        if len(texts) < 2:
            return [f"schema: expected at least two defect_of descriptions, found {len(texts)}"]
        return [f"schema description: does not state {phrase!r}"
                for text in texts if phrase not in text.lower()]

    found = descriptions(schema)
    problems.extend(guide_problems(guide))
    problems.extend(description_problems(found))
    # Controls: dropping the verdict from the guide or from a description must be refused.
    if not guide_problems(guide.replace("the defect survived", "the defect was not seen")):
        problems.append("planted defect check: a guide that drops the survived-defect "
                        "verdict was not refused")
    planted = [text.replace("a completed check that does not find it is failed, not error",
                             "a completed check answers") for text in found]
    if not description_problems(planted):
        problems.append("planted defect check: a schema description that drops the "
                        "failed verdict was not refused")


def gap_definition_names_become_files_at_check_time() -> None:
    """Definition names versus files at check time (issue 274, point 7): the schema called
    `specified_by` and `targets` definition names, while every host requires each entry to be
    one of the obligation's input paths (`unknown-file` otherwise), and the check request
    carries no definitions. A definition finer than a file therefore reaches a check only as
    the files that materialise it. The guide and the schema descriptions must state that."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    obligation = schema["$defs"]["obligation"]["properties"]
    descriptions = [obligation["specified_by"].get("description", ""),
                    obligation["targets"].get("description", ""),
                    obligation["inputs"].get("description", "")]

    def guide_problems(text: str) -> list[str]:
        wanted = ("definition names do not reach the check",
                  "every entry in `specified_by` and `targets` must be one of the obligation's `inputs` paths",
                  "refused as `unknown-file`",
                  "put the files that materialise it there instead",
                  "carry the definition name in `config`")
        return [f"guide: does not state {phrase!r} for definition names at check time"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(texts: list[str]) -> list[str]:
        wanted = ("file paths, not definition names", "file paths, not definition names",
                  "unknown-file")
        return [f"schema description: does not state {phrase!r} for definition names at check time"
                for text, phrase in zip(texts, wanted) if phrase not in text.lower()]

    problems.extend(guide_problems(guide))
    problems.extend(description_problems(descriptions))
    # Controls: restoring definition names in the guide or a description must be refused.
    if not guide_problems(guide.replace("Definition names do not reach the check",
                                        "Definition names reach the check")):
        problems.append("definition names check: a guide that sends definition names "
                        "to the check was not refused")
    planted = [text.replace("file paths, not definition names", "definition names")
               for text in descriptions]
    if not description_problems(planted):
        problems.append("definition names check: a schema description that calls them "
                        "definition names was not refused")


def gap_run_result_state_is_stated() -> None:
    """`run.result` carries no obligation (issue 274, point 9): the guide showed the report
    coming back but never said the provider must keep its own state, keyed by the start
    request's id, while several checks are in flight, nor that the state is session-local.
    Both shipped check providers already keep that map. The guide and the schema's `check`
    description must state it."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    description = schema["$defs"]["run_result_request"]["properties"]["check"].get("description", "")

    def guide_problems(text: str) -> list[str]:
        wanted = ("`run.result` carries no obligation",
                  "keep your own state, keyed by the `start` request's `id`",
                  "several checks may be in flight",
                  "answer it under its own `id`, not the `check` id",
                  "that state does not survive the session")
        return [f"guide: does not state {phrase!r} for run.result state"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(text: str) -> list[str]:
        wanted = ("carries no obligation", "keeps its own state keyed by this id",
                  "several checks may be in flight")
        return [f"schema description: does not state {phrase!r} for run.result state"
                for phrase in wanted if phrase not in text.lower()]

    problems.extend(guide_problems(guide))
    problems.extend(description_problems(description))
    # Controls: dropping the state rule from either text must be refused.
    if not guide_problems(guide.replace("keep your own state, keyed by the `start` request's `id`",
                                        "remember the check")):
        problems.append("run.result state check: a guide that drops the keyed state "
                        "was not refused")
    if not description_problems(description.replace("keeps its own state keyed by this id",
                                                    "remembers the check")):
        problems.append("run.result state check: a description that drops the keyed state "
                        "was not refused")


def gap_cross_tool_runtime_is_stated() -> None:
    """Runtimes in the tool closure (issue 274, point 4): the guide never said whether one
    tool's program may run another tool's file, so a provider whose checker needs a runtime
    could not tell how to describe it. The shipped model provider already does exactly that:
    its program is the runtime's, an argument names the checker's file, and both tools are
    declared, given to the check and listed in the run. The guide and the program, args and
    run-tools schema descriptions must state that shape."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    run = schema["$defs"]["run_description"]["properties"]
    descriptions = [run["program"].get("description", ""),
                    run["args"].get("description", ""),
                    run["tools"].get("description", "")]

    def guide_problems(text: str) -> list[str]:
        wanted = ("the program and the file it runs may belong to different tools",
                  "name the runtime as the program's tool",
                  "name the other tool's file in an argument",
                  "declare both tools in the manifest",
                  "list both in the run's `tools`")
        return [f"guide: does not state {phrase!r} for a cross-tool runtime"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(texts: list[str]) -> list[str]:
        wanted = (("may be a runtime", "another tool"),
                  ("different tool than the program",),
                  ("including runtimes", "both the runtime"))
        return [f"schema description: does not state {phrase!r} for a cross-tool runtime"
                for text, phrases in zip(texts, wanted) for phrase in phrases
                if phrase not in text.lower()]

    problems.extend(guide_problems(guide))
    problems.extend(description_problems(descriptions))
    # Controls: dropping the cross-tool shape from either text must be refused.
    if not guide_problems(guide.replace(
            "The program and the file it runs may belong to different tools",
            "The program runs a file")):
        problems.append("cross-tool runtime check: a guide that drops the different tools "
                        "was not refused")
    planted = [text.replace("different tool than the program", "the same tool")
               for text in descriptions]
    if not description_problems(planted):
        problems.append("cross-tool runtime check: a schema description that drops the "
                        "different tool was not refused")


def gap_tool_entry_point_is_stated() -> None:
    """A tool's entry point is never given to a provider (issue 274, point 1): the lock and
    `tool.resolve` may carry an `entry`, but a check request's `tools` carry only name,
    version and digest, with `root` and `listing` where the host places or lists the tree,
    so a provider author could not tell where the program path comes from. The shipped
    providers already name it themselves (`bin/node`, `bin/java`). The guide and the
    tool-tree and program schema descriptions must state that."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    descriptions = [schema["$defs"]["tool_tree"].get("description", ""),
                    schema["$defs"]["run_description"]["properties"]["program"].get("description", "")]

    def guide_problems(text: str) -> list[str]:
        wanted = ("no entry point is given to a check provider",
                  "the request's `tools` carry name, version and digest",
                  "not forwarded to the check",
                  "name the program path yourself",
                  "a `listing`, where given, names the tree's files")
        return [f"guide: does not state {phrase!r} for a tool entry point"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(texts: list[str]) -> list[str]:
        wanted = (("no entry point", "names the program path itself"),
                  ("not given to the provider", "provider names"))
        return [f"schema description: does not state {phrase!r} for a tool entry point"
                for text, phrases in zip(texts, wanted) for phrase in phrases
                if phrase not in text.lower()]

    problems.extend(guide_problems(guide))
    problems.extend(description_problems(descriptions))
    # Controls: dropping the missing entry from either text must be refused.
    if not guide_problems(guide.replace("No entry point is given to a check provider",
                                        "The entry point is given")):
        problems.append("tool entry point check: a guide that gives the entry point "
                        "was not refused")
    planted = [text.replace("no entry point", "an entry point") for text in descriptions]
    if not description_problems(planted):
        problems.append("tool entry point check: a schema description that gives the "
                        "entry point was not refused")


def gap_missing_pinned_tool_codes_are_stated() -> None:
    """No rule for the error code of a missing pinned tool (issue 274, point 10): the guide said
    the tools a provider may name are the request's, but never named the refusals. The hosts
    already refuse, in order, a tool the manifest does not declare, a tool the check was not
    given, a named tool missing from the run's own tools, and a run tool entry with another
    digest. The guide and the schema descriptions must state those codes."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    run = schema["$defs"]["run_description"]["properties"]
    descriptions = [run["program"]["properties"]["tool"].get("description", ""),
                    run["tools"].get("description", "")]

    def guide_problems(text: str) -> list[str]:
        wanted = ("a tool the manifest does not declare", "`undeclared-tool`",
                  "not among the tools the check was given", "`tool-not-in-key`",
                  "not listed in the run's own `tools`", "`tool-not-in-run`",
                  "a different digest", "`tool-digest-mismatch`",
                  "no way to ask for another tool mid-check")
        return [f"guide: does not state {phrase!r} for a missing pinned tool"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(texts: list[str]) -> list[str]:
        wanted = (("undeclared-tool", "tool-not-in-key", "tool-not-in-run"),
                  ("tool-not-in-key", "tool-digest-mismatch"))
        return [f"schema description: does not state {code!r} for a missing pinned tool"
                for text, codes in zip(texts, wanted) for code in codes if code not in text]

    problems.extend(guide_problems(guide))
    problems.extend(description_problems(descriptions))
    # Controls: dropping a code from the guide or a description must be refused.
    if not guide_problems(guide.replace("`tool-not-in-key`", "`tool-missing`")):
        problems.append("missing pinned tool check: a guide that drops tool-not-in-key "
                        "was not refused")
    planted = [text.replace("tool-digest-mismatch", "digest-differs") for text in descriptions]
    if not description_problems(planted):
        problems.append("missing pinned tool check: a schema description that drops "
                        "tool-digest-mismatch was not refused")


def gap_planted_defect_reaches_the_tool_is_stated() -> None:
    """How a planted defect reaches the tool was unstated (issue 274, point 6): a run may use
    only the request's inputs, so a provider author could not tell whether a mutated copy is
    staged as an input, or whether enumerating a defect is mandatory. The shipped providers
    already work the one way: the defect is its own obligation, its config describes it, its
    inputs are the original files, and the run plants it. The guide and every `defect_of`
    schema description must state that, and when a defect is required."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))

    def descriptions(node) -> list[str]:
        found = []
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "defect_of" and isinstance(value, dict):
                    found.append(value.get("description", ""))
                else:
                    found.extend(descriptions(value))
        elif isinstance(node, list):
            for value in node:
                found.extend(descriptions(value))
        return found

    def guide_problems(text: str) -> list[str]:
        wanted = ("a planted defect is its own obligation",
                  "its `config` describes the defect",
                  "its inputs are the original files",
                  "no mutated copy is staged as an input",
                  "the source files are never changed",
                  "the run plants it",
                  "not mandatory for a check to pass",
                  "`minimum.non_vacuity`")
        return [f"guide: does not state {phrase!r} for how a planted defect reaches the tool"
                for phrase in wanted if phrase not in text.lower()]

    def description_problems(texts: list[str]) -> list[str]:
        wanted = ("its config describes the defect", "its inputs are the original files",
                  "the run plants it", "no mutated copy is staged as an input")
        if len(texts) < 2:
            return [f"schema: expected at least two defect_of descriptions, found {len(texts)}"]
        return [f"schema description: does not state {phrase!r} for a planted defect"
                for text in texts for phrase in wanted if phrase not in text.lower()]

    found = descriptions(schema)
    problems.extend(guide_problems(guide))
    problems.extend(description_problems(found))
    # Controls: dropping the planting rule from the guide or a description must be refused.
    if not guide_problems(guide.replace("The run plants it", "The tool sees it")):
        problems.append("planted defect check: a guide that drops who plants the defect "
                        "was not refused")
    planted = [text.replace("no mutated copy is staged as an input", "a copy is staged")
               for text in found]
    if not description_problems(planted):
        problems.append("planted defect check: a description that stages a mutated copy "
                        "was not refused")


def gap_wall_ms_choice_is_stated() -> None:
    """`wall_ms` had no stated chooser (issue 274, point 15): the guide said how long the host waits, never that
    the provider picks the value in the run description, nor what a value too small or too large costs. The guide
    and the schema description must state the choice and both costs."""
    guide = (ROOT / "docs" / "writing-a-provider.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "messages.schema.json").read_text(encoding="utf-8"))
    description = schema["$defs"]["run_limits"]["properties"]["wall_ms"].get("description", "")

    def stated(text: str, where: str) -> list[str]:
        wanted = ("you choose `wall_ms`" if where == "guide" else "chosen by the provider",
                  "timed-out", "error")
        return [f"{where}: does not state {phrase!r} for wall_ms" for phrase in wanted if phrase not in text.lower()]

    problems.extend(stated(guide, "guide"))
    problems.extend(stated(description, "schema description"))
    if "24 hours" not in guide:
        problems.append("guide: does not state the 24 hours cap on waiting for a run")
    # Controls: dropping the chooser from either text must be refused.
    if not stated(guide.replace("You choose `wall_ms`", "wall_ms is set"), "guide"):
        problems.append("wall_ms check: a guide that does not name the chooser was not refused")
    if not stated(description.replace("chosen by the provider", "set"), "schema description"):
        problems.append("wall_ms check: a schema description that does not name the chooser was not refused")


def gap_goals_and_brief_are_in_place() -> None:
    """Decision 0053: before any confirmation by reviewers, the goals file holds the person's
    goals in their own words, each dated and sourced, and the confirming reviewers' brief exists
    and states both roles, the planted control and how an entry is recorded. Without these a
    reviewer would judge criteria against nothing, or against the owning agents' reading."""
    goals_path = ROOT / "intents" / "goals.md"
    brief_path = ROOT / "records" / "confirmation-brief.md"

    def goals_problems(text: str) -> list[str]:
        found: list[str] = []
        sections = re.split(r"(?m)^### ", text)[1:]
        goals = [section for section in sections if re.match(r"G[0-9]+\. ", section)]
        if not goals:
            found.append("intents/goals.md: no goal sections (### G1. ...)")
        for section in goals:
            name = section.split("\n", 1)[0]
            if not re.search(r"(?m)^> \S", section):
                found.append(f"intents/goals.md: goal {name!r} has no quoted words")
            if not re.search(r"(?m)^Given [0-9]{4}-[0-9]{2}-[0-9]{2}, \S", section):
                found.append(f"intents/goals.md: goal {name!r} does not say when and where it was given")
        if not re.search(r"(?m)^## Changes\n(?:\n|.)*?^- [0-9]{4}-[0-9]{2}-[0-9]{2}: \S", text):
            found.append("intents/goals.md: no dated entry under ## Changes")
        return found

    def brief_problems(text: str) -> list[str]:
        wanted = ("intents/goals.md", "**Purpose reviewer.**", "**Checks reviewer.**", "**control**",
                  "You are not told which criterion is a control",
                  "tools/confirm.py --intent ID --trace DIR --reviewers",
                  # Decision 0073: a verdict on each pairing, planted pairings among them, and the acts recorded.
                  "**planted pairings**", "give each one a verdict", "never by name alone",
                  "tools/confirm.py --intent ID --trace DIR --matches FILE --checks-reviewer",
                  # What to do when a planted pairing was missed, and when only the pairings are judged.
                  "write no file and do not use `--matches`", "**If you judge only the pairings**",
                  "records no act either while an earlier act counts")
        return [f"records/confirmation-brief.md: does not state {phrase!r}"
                for phrase in wanted if phrase not in text]

    if not goals_path.is_file():
        problems.append("intents/goals.md is missing: decision 0053 needs the goals in the person's own words")
        goals = ""
    else:
        goals = goals_path.read_text(encoding="utf-8")
        problems.extend(goals_problems(goals))
    if not brief_path.is_file():
        problems.append("records/confirmation-brief.md is missing: decision 0053 needs the reviewers' fixed brief")
        brief = ""
    else:
        brief = brief_path.read_text(encoding="utf-8")
        problems.extend(brief_problems(brief))
    # Controls: a goal without its date and source, a goal without quoted words, and a brief
    # that drops the planted control must each be refused.
    if goals:
        undated = re.sub(r"(?m)^Given [0-9]{4}-[0-9]{2}-[0-9]{2}, .*$", "Given at some point.", goals, count=1)
        unquoted = re.sub(r"(?m)^> .*$", "", goals, count=1)
        if not goals_problems(undated):
            problems.append("goals check: a goal without its date and source was not refused")
        if not goals_problems(unquoted):
            problems.append("goals check: a goal without quoted words was not refused")
    if brief and not brief_problems(brief.replace("**control**", "**example**")):
        problems.append("goals check: a brief that drops the planted control was not refused")
    if brief and not brief_problems(brief.replace("**planted pairings**", "other checks")):
        problems.append("goals check: a brief that drops the planted pairings was not refused")
    if brief and not brief_problems(brief.replace("write no file and do not use `--matches`", "say so")):
        problems.append("goals check: a brief that lets a missed planted pairing be recorded was not refused")



def gap_default_floors_are_the_same_everywhere() -> None:
    """Decision 0050 row 6: the floor of a kind of act that policy leaves out is stated in both
    kernels, in the tool that projects a policy, and in three texts. A copy that drifts would let
    one reader hold an act to a lower level than another, and a tool's copy overrides the kernels'."""
    ruled = {"confirm-baseline": "helper", "close-deferred": "helper", "grant-amendment": "apart",
             "change-policy": "apart", "match-check": "self"}
    tables = {
        "kernel/src/acts.rs": (r"(?s)const DEFAULT_FLOORS: [^=]*= \[(.*?)\];", r'\("([a-z-]+)", "([a-z-]+)"\)'),
        "kernel2/acts.js": (r"(?s)const DEFAULT_FLOORS = [^{]*\{(.*?)\}", r"'([a-z-]+)': '([a-z-]+)'"),
        "tools/policy_input.py": (r"(?s)FLOOR_DEFAULTS = \{(.*?)\}", r'"([a-z-]+)": "([a-z-]+)"'),
    }
    texts = {
        "conformance/README.md": "A floor that policy does not give is `helper` for `confirm-baseline` and `close-deferred`, "
                                 "`apart` for `grant-amendment` and `change-policy`, and `self` for `match-check`",
        "MODEL.md": "A floor that policy does not give is `helper` for confirming and for closing a deferred gate, `apart` for "
                    "granting an amendment and for changing policy, and `self` for saying that a check tests a criterion",
        "protocol/policy.schema.json": "which is helper for confirm-baseline and close-deferred, apart for grant-amendment "
                                       "and change-policy, and self for match-check",
    }

    def table_problems(name: str, text: str) -> list[str]:
        block, pair = tables[name]
        found = re.search(block, text)
        if found is None:
            return [f"{name}: no table of default floors was found (decision 0050 row 6)"]
        stated = re.findall(pair, found[1])
        if len(stated) != len(ruled) or dict(stated) != ruled:
            return [f"{name}: the default floors are {dict(stated)}, not the ones decision 0050 row 6 rules"]
        return []

    def text_problems(name: str, text: str) -> list[str]:
        return [] if texts[name] in text else [f"{name}: does not state the default floors decision 0050 row 6 rules"]

    for names, judge in ((tables, table_problems), (texts, text_problems)):
        for name in names:
            text = (ROOT / name).read_text(encoding="utf-8")
            found = judge(name, text)
            problems.extend(found)
            # Control: the same file with one default put back to `self` must be refused.
            planted = (re.sub(r"""(["']confirm-baseline["'](?:, |: )["'])helper""", r"\1self", text) if names is tables
                       else text.replace(texts[name], texts[name].replace("helper", "self", 1)))
            if not found and not judge(name, planted):
                problems.append(f"the default-floor check accepts {name} with a wrong default for confirm-baseline")


def gap_claim_defects_agree_with_the_model_provider() -> None:
    """Intent 0002/2's claim-defects check counts a planted case only if the model-checker provider
    would accept it, and so run it (issue #387, round 1). It decides that with its own copy of the
    provider's rules. Here both decide every planted case of every claimed model, and must agree.
    The control is a copy of the check that ignores a planted defect's named check (decision 0059),
    on a case list where that matters: it must be found to disagree."""
    import contextlib
    import importlib.util
    import shutil
    import tempfile

    spec = importlib.util.spec_from_file_location("dodona_tlc_provider_agreement", ROOT / "providers/tlc/provider.py")
    provider = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(provider)
    reader = ROOT / "conformance/project/claim-coverage.js"
    claims = (ROOT / "spec/CLAIMS.md").read_text(encoding="utf-8")
    directories = sorted(set(re.findall(r"^## Modelled in `([\w-]+)/[\w-]+\.tla`$", claims, re.M)))
    planted = re.compile(r"(?:mutant|assumption|unreach)_")

    def by_provider(root: pathlib.Path, directory: str) -> set[str]:
        folder = f"spec/{directory}"
        files = [{"path": path.relative_to(root).as_posix()} for path in sorted((root / folder).iterdir())]
        with contextlib.chdir(root):
            listed = provider.enumerate_obligations({"files": files})["obligations"]
        return {item["name"] for item in listed if planted.match(item["config"]["config"])}

    def by_check(root: pathlib.Path, directory: str, module: pathlib.Path) -> set[str]:
        script = ("const path=require('path'),fs=require('fs');const c=require(process.argv[1]);"
                  "const root=process.argv[2],dir=process.argv[3];"
                  "const read=(p)=>fs.readFileSync(path.join(root,p),'utf8');"
                  "const names=c.acceptedPlanted(read,dir,c.caseList(read,dir))"
                  ".map((item)=>dir+'/'+item.config.replace(/\\.cfg$/u,''));"
                  "process.stdout.write(JSON.stringify(names));")
        done = subprocess.run(["node", "-e", script, str(module), str(root), directory],
                              capture_output=True, text=True, check=False)
        if done.returncode != 0:
            raise ValueError(done.stderr.strip()[-300:])
        return set(json.loads(done.stdout))

    def disagreements(root: pathlib.Path, module: pathlib.Path, folders: list[str]) -> list[str]:
        found = []
        for directory in folders:
            ours, theirs = by_check(root, directory, module), by_provider(root, directory)
            if ours != theirs:
                found.append(f"{directory}: the check alone accepts {sorted(ours - theirs)}, "
                             f"the provider alone {sorted(theirs - ours)}")
        return found

    try:
        for line in disagreements(ROOT, reader, directories):
            problems.append(f"claim defects and the model provider disagree on which planted cases run: {line}")
        with tempfile.TemporaryDirectory(prefix="dodona-claim-agreement-") as work:
            root = pathlib.Path(work)
            shutil.copytree(ROOT / "spec/kernel", root / "spec/kernel")
            cases = root / "spec/kernel/expected.json"
            text = cases.read_text(encoding="utf-8")
            if text.count('"of": "Provenance"') != 1:
                problems.append("claim agreement control: spec/kernel/expected.json no longer names Provenance once")
                return
            cases.write_text(text.replace('"of": "Provenance"', '"of": "Provenance", "for": "design_absent"'),
                             encoding="utf-8")
            source = reader.read_text(encoding="utf-8")
            loose = source.replace("    if ('for' in item) guards = guards.filter(", "    if (false) guards = guards.filter(")
            if loose == source:
                problems.append("claim agreement control: the check's named-check rule was not found to remove")
                return
            module = root / "claim-coverage-loose.js"
            module.write_text(loose, encoding="utf-8")
            if not disagreements(root, module, ["kernel"]):
                problems.append("claim agreement control: a check that ignores a defect's named check was not refused")
    except (OSError, ValueError, KeyError) as error:
        problems.append(f"claim agreement: could not compare the check with the model provider: {error}")

GAP_CHECKS = [check_claims_match_runs, gap_readme_counts, gap_claims_name_real_properties,
              gap_documents_give_a_decisions_present_status,
              gap_metrics_gap_registration_fixture, gap_intent_claim_counts, gap_intent_claims_have_real_support,
              gap_every_property_has_a_defect, gap_decisions_are_well_formed,
              gap_vocabulary_is_the_same_everywhere, gap_nothing_private_or_unportable,
              gap_workflows_are_safe, gap_pull_request_scope, gap_draft_pull_requests_run_no_heavy_checks,
              gap_lint_aggregate_needs_every_job, gap_abandoned_runs_are_rerun_once,
              gap_ruff_f401_stays_enabled,
              gap_eslint_no_redeclare_stays_enabled,
              gap_eslint_uses_locked_install, gap_clippy_is_pinned_and_strict, gap_owner_rule_review_is_exact,
              gap_path_check_matches_its_vectors, gap_path_vector_judge_is_strict,
              gap_repository_paths_are_portable, gap_lock_platform_pins_are_unique, gap_canonical_vectors_are_consistent,
              gap_every_modelled_case_has_a_scenario, gap_model_defects_have_native_witnesses, gap_tree_depth_plants_are_registered,
              gap_planner_keeps_artifact_and_depth_cases, gap_kit_judge_is_strict,
              gap_kit_judge_reads_the_selected_artifact,
              gap_own_policy_fits_the_schema, gap_evidence_strength_follows_kind, gap_no_generated_files_are_tracked,
              gap_provider_cases_match_the_provider, gap_provider_kit_shows_every_rule, gap_session_probe_fits_the_message_schema, gap_executor_fixture_keeps_accepted_submissions, gap_native_executor_replays_both_rounds,
              gap_native_executor_rejects_mismatched_finished_reports,
              gap_node_provider_controls_run, gap_windows_qualification_requires_both_parts,
               gap_provider_receipts_stay_with_their_producers, gap_counted_evidence_shares_node_pin,
               gap_intent_model_evidence_is_bound,
               gap_every_model_case_is_bound_once_by_intent_0002,
               gap_self_grant_evidence_is_bound,
               gap_intent_schema_evidence_is_bound,
               gap_intent_trace_sample_sources_do_not_overlap,
               gap_intent_trace_samples_share_a_provider_session,
               gap_combined_intent_trace_runs_on_protected_main,
               gap_combined_trace_downloads_provider_evidence,
               gap_reconciler_downloads_name_the_repository_run,
    gap_reconciler_judges_trace_name_provenance,
               gap_combined_trace_reconciles_both_orders,
               gap_combined_trace_publishes_staged_inputs,
               gap_renovate_shadow_requires_exact_receipts,
               gap_combined_trace_requires_current_self_status,
               gap_combined_trace_requires_claim_coverage, gap_default_floors_are_the_same_everywhere,
               gap_claim_defects_agree_with_the_model_provider,
               gap_output_trial_is_current_and_bound,
               gap_staged_output_trial_reads_beside_itself,
               gap_combined_trace_requires_platform_vectors,
               gap_evidence_files_declare_one_test,
               gap_combined_trace_requires_mutation_evidence,
               gap_trace_receipt_tests_are_scoped_to_their_class,
              gap_site_executor_keeps_system_root,
              gap_site_locked_node_has_execution_controls,
               gap_executor_capture_uses_file_ref_contract, gap_captured_output_and_attachments_are_not_declared_outputs,
               gap_fixed_output_paths_and_cwd_are_stated,
               gap_run_working_directory_is_private_and_unnamed,
               gap_run_inputs_may_omit_only_unnamed_inputs,
               gap_site_directory_outputs_are_exercised,
               gap_model_definition_binding_can_be_indexed,
               gap_shipped_providers_keep_the_session_rules,
               gap_file_level_definitions_are_stated,
               gap_native_touch_report_preserves_definition_scope,
               gap_varying_criterion_cannot_reuse_an_ordinary_pass,
               gap_varying_receipts_follow_current_assignments,
               gap_varying_dispatch_retains_assignments,
               gap_sampling_policy_floors_are_exercised, gap_dated_deferred_baselines_are_exercised, gap_deferred_deadlines_are_exercised, gap_owner_delivery_binding_has_a_named_witness, gap_dated_observations_have_named_witnesses, gap_authored_schedules_have_named_witnesses, gap_owner_delivery_uses_the_reviewed_ledger_head, gap_reviewers_delivery_refusals_can_fail,
               gap_recoverable_ledger_writer_is_exercised, gap_directory_reader_fixture_uses_lf, gap_provider_run_result_line_limit,
              gap_enumeration_transcript_keeps_inputs,
              gap_js_plant_cli_uses_supervisor, gap_rust_plant_cli_uses_supervisor,
              gap_js_planted_defect_anchors_exist, gap_js_provider_cleanup_plant_targets_shutdown,
              gap_rust_planted_defect_anchors_exist, gap_metrics_self_test_anchors_exist,
              gap_unit_planted_defects_are_counted,
              gap_state_dump_defects_are_plantable,
              gap_js_status_exercises_retained_ledger_work,
              gap_rust_defect_shards_cover_the_inventory, gap_defect_shard_receipts_name_each_witness, gap_mutation_receipt_evidence_is_current, gap_shards_run_on_their_declared_inputs, gap_site_executor_reports_measured_tool_keys, gap_ledger_judge_keeps_held_lock_result, gap_ledger_guards_have_named_witnesses, gap_check_case_witnesses_name_a_printed_case,
              gap_site_driver_applies_case_timeouts,
              gap_site_start_observation_counts_attempts,
              gap_site_model_requests_use_protected_policy,
              gap_native_model_results_need_raw_evidence,
              gap_every_check_is_listed,
              gap_kit_shown_claims_are_exercised, gap_kit_judge_hides_the_answers, gap_generated_kit_files_are_current,
              gap_driver_refuses_outside_the_queue, gap_one_reader_of_checker_output,
              gap_an_unfinished_job_proves_nothing, gap_a_dropped_wait_is_reattached, gap_tool_tree_digest_matches_its_vectors,
              gap_tool_tree_refuses_an_incomplete_listing, gap_every_tool_compiles,
              gap_checkout_requires_paid_reachability, gap_checkout_evidence_is_available,
              gap_an_intent_reads_one_way_only, gap_runner_versions_agree, gap_native_vectors_run_on_every_platform,
              gap_reuse_is_decided_by_a_kernel_and_checked, gap_run_refuses_ambiguous_write_paths,
              gap_status_keeps_literal_obligation_names, gap_batch_wait_respects_site_and_run_limits,
              gap_thin_coverage_is_shown, gap_native_tree_promotion_is_exercised, gap_status_report_names_policy_on_pass, gap_stage0_status_binds_policy_evidence, gap_status_reports_missing_evidence_honestly,
              gap_every_provider_message_has_an_example, gap_provider_guide_evidence_is_counted,
              gap_combined_trace_requires_provider_guide,
              gap_native_amendment_doubt_is_exercised,
              gap_native_status_lists_unshown_criteria, gap_reader_trial_scorer_is_strict, gap_native_status_schema_is_exercised, gap_native_evidence_schema_is_exercised,
              gap_retry_inputs_are_checked_at_start,
              gap_capture_identity_is_checked_before_passback,
              gap_markdown_varying_checks_are_exercised, gap_markdown_scoped_checks_are_exercised, gap_project_intent_criteria_have_a_schema, gap_documents_follow_the_code, gap_gate_diagnostics_are_actionable,
              gap_js_project_status_renders_only_final_report,
              gap_reference_provider_writer_finishes_at_shutdown,
              gap_status_statements_match_the_tree,
              gap_push_checks_are_not_cancelled,
              gap_model_judge_refuses_an_empty_run,
              gap_other_judges_compare_by_type,
              gap_workflow_installs_are_hash_locked,
              gap_reconciler_refuses_a_malformed_revision,
              gap_reconciler_traces_the_newest_revision_first,
              gap_reconciler_sweeps_past_a_taken_trace_name,
              gap_reconciler_passes_over_a_failed_revision,
              gap_model_seed_digest_is_bound_outside_its_artifact,
              gap_pattern_matching_does_not_backtrack_without_bound,
              gap_status_judge_ends_a_command_that_does_not_answer,
              gap_status_judge_sees_a_provider_left_running,
              gap_tracked_files_are_all_seen,
              gap_reference_tools_miss_nothing_they_are_given,
              gap_harness_refuses_a_short_key_and_an_unstarted_checker,
              gap_stage0_platform_comes_from_the_site,
              gap_harness_command_refuses_an_unstarted_checker,
              gap_site_reference_policy_is_read_from_the_reference_line,
              gap_every_status_request_names_its_reference_line,
              gap_trusted_base_names_processes_beyond_the_host,
              gap_project_doubts_agree_everywhere,
              gap_deferred_clock_doubt_follows_the_schedule_state,
              gap_judges_wait_out_the_confirm_bound,
              gap_repository_checks_have_node_on_the_project_runner,
              gap_one_node_version_in_every_workflow,
              gap_wire_documents_state_one_sort_order,
              gap_reason_codes_are_registered,
              gap_provider_documents_state_the_strength_ceiling,
              gap_documents_state_what_an_error_answer_costs,
              gap_manifest_fields_state_their_consequences, gap_hello_edges_and_exit_codes_are_stated,
              gap_run_environment_is_stated,
              gap_node_defects_need_a_clean_copy_that_passes,
              gap_planted_defect_not_found_is_failed,
              gap_definition_names_become_files_at_check_time, gap_run_result_state_is_stated,
              gap_cross_tool_runtime_is_stated, gap_tool_entry_point_is_stated,
              gap_missing_pinned_tool_codes_are_stated,
              gap_goals_and_brief_are_in_place, gap_match_acts_refusals_can_fail,
              gap_a_second_valid_review_is_refused,
              gap_planted_defect_reaches_the_tool_is_stated,
              gap_every_test_class_runs,
              gap_a_named_defect_runs_under_its_checks_constants,
              gap_a_defect_guards_something_whatever_its_name,
              gap_the_model_claims_no_kit_for_undeclared_inputs,
              gap_a_claim_needs_every_run_it_cites, gap_a_run_note_names_the_versions_it_recorded,
              gap_c37_run_binds_what_decides_states,
              gap_wall_ms_choice_is_stated,
              gap_site_executor_splits_long_batches]


class SessionJudgeTimingTests(unittest.TestCase):
    """The session judge's timing of an answer (decision 0051, "Ending what a host started")."""
    LIMITS = {"deadline_ms": 3000, "grace_ms": 5000}
    TEARDOWN = {"outcome": "error", "reason": "teardown"}

    def timed(self, answer, took):
        return [p for p in run_provider_cases.answer_problems(answer, answer, took, self.LIMITS) if p.startswith("took ")]

    def test_a_teardown_answer_inside_the_confirm_bound_is_in_time(self):
        bound = run_provider_cases.CONFIRM_BOUND_SECONDS * 1000
        self.assertEqual(self.timed(self.TEARDOWN, 8000 + bound), [])
        self.assertNotEqual(self.timed(self.TEARDOWN, 8000 + bound + 1), [])

    def test_any_other_answer_after_the_deadline_and_the_grace_is_late(self):
        for answer in ({"outcome": "ok"}, {"outcome": "error", "reason": "deadline"}):
            self.assertEqual(self.timed(answer, 8000), [])
            self.assertNotEqual(self.timed(answer, 8001), [], answer)


class ClaimRunBindingTests(unittest.TestCase):
    def test_checked_claim_needs_the_cited_current_run(self):
        claims = """
| C1 | Example claim | **checked**, run 4 |
| C2 | Sampled claim | sampled by the kit |

## Recorded runs

### Run 2 — a checked earlier revision

### Run 3 — a different claim

### Run 4 — the current run
"""
        supports = {("C1", "4"), ("C3", "3")}
        self.assertEqual(claim_run_problems(claims, supports), [])
        optional_delimiter = claims.replace("**checked**, run 4 |", "**checked**, run 4")
        self.assertEqual(claim_run_problems(optional_delimiter, supports), [])
        for before, after, expected in (
            ("**checked**, run 4 |", "**checked**, run 9 |", "run 9 does not support checked claim C1"),
            ("**checked**, run 4 |", "**checked**, run 3 |", "run 3 does not support checked claim C1"),
            ("**checked**, run 4 |", "**checked**, run 2 |", "run 2 does not support checked claim C1"),
            ("**checked**, run 4 |", "**checked** |", "C1 as checked without a numbered run citation"),
            ("**checked**, run 4 |", "previously **checked**, run 4 |",
             "C1 as checked without a numbered run citation"),
            ("Example claim | **checked**, run 4 |", "Example claim marked **checked** | run 4 |",
             "C1 as checked without a numbered run citation"),
            ("### Run 4 —", "### Archived comparison —", "run 4 does not support checked claim C1"),
        ):
            with self.subTest(expected=expected):
                found = claim_run_problems(claims.replace(before, after), supports)
                self.assertEqual(len(found), 1)
                self.assertIn(expected, found[0])


class ToolPinTests(unittest.TestCase):
    """A tool pinned by a floor (the queue's Java) is accepted at that version or later, and only then."""

    pinned = {"java": {"name": "java", "file": "java/bin/java", "floor": "21.0.13", "sha256": None},
              "tla2tools": {"name": "tla2tools", "file": "t.jar", "sha256": "ab"}}
    measured = {"java/bin/java": "any", "t.jar": "ab"}

    def faults(self, version, measured=None):
        import host
        return host.tool_faults(self.pinned, measured or self.measured, {} if version is None else {"java/bin/java": version})

    def test_the_floor_and_later_are_accepted(self):
        for version in ("21.0.13", "21.0.13.1", "21.0.100", "21.1", "22", "25.0.1", "100.0.1"):
            self.assertEqual(self.faults(version), ([], []), version)

    def test_below_the_floor_is_a_mismatch(self):
        for version in ("21.0.12", "21.0.9", "21.0.1", "21"):  # compared as numbers: 9 is below 13
            self.assertEqual(self.faults(version), ([], ["java"]), version)

    def test_an_older_major_version_is_a_mismatch(self):
        for version in ("3.0", "20.0.2", "1.8.0"):
            self.assertEqual(self.faults(version), ([], ["java"]), version)

    def test_a_job_on_java_below_the_floor_proves_nothing(self):
        import host
        _, pinned = host.lock_tools()
        good = {"reachable": True, "complete": True,
                "measured": {t["file"]: (t["sha256"] or "x") for t in pinned.values()},
                "versions": {t["file"]: t["floor"] for t in pinned.values() if t.get("floor")}}
        self.assertIsNone(host.job_fault(good))
        for version in ("21.0.9", None, "20.0.2"):
            low = dict(good, versions={f: version for f in good["versions"]})
            self.assertEqual(host.job_fault(low), "tool-mismatch", version)

    def test_the_driver_reads_only_a_released_version_on_its_own_line(self):
        sys.path.insert(0, str(ROOT / ".github" / "site"))
        import batch_driver
        read = batch_driver.stated_version
        self.assertEqual(read(b'openjdk version "21.0.13" 2026-10-21 LTS\nOpenJDK Runtime Environment\n', 0), "21.0.13")
        self.assertEqual(read(b'java version "21.0.15"\n', 0), "21.0.15")
        self.assertIsNone(read(b'openjdk version "21.0.13-ea" 2026-10-21\n', 0))
        self.assertIsNone(read(b'openjdk version "21.0.13"\n', 1))
        self.assertEqual(read(b'Picked up JAVA_TOOL_OPTIONS: -Dx=version "99"\nopenjdk version "21.0.9"\n', 0), "21.0.9")

    def test_an_unreadable_or_missing_version_is_a_mismatch(self):
        for version in ("garbage", "", None, "21.0.13-ea", "v21.0.13", " 21.0.13"):
            self.assertEqual(self.faults(version), ([], ["java"]), version)

    def test_an_exact_pin_still_compares_its_digest(self):
        self.assertEqual(self.faults("21.0.13", {"java/bin/java": "any", "t.jar": "other"}), ([], ["tla2tools"]))

    def test_an_unmeasured_tool_is_unmeasured(self):
        self.assertEqual(self.faults("21.0.13", {"t.jar": "ab"})[0], ["java"])

    def test_the_key_holds_the_floor_not_the_build(self):
        import host
        self.assertEqual(host.floor_digest(self.pinned["java"]), host.floor_digest(dict(self.pinned["java"], sha256="x")))
        self.assertNotEqual(host.floor_digest(self.pinned["java"]), host.floor_digest(dict(self.pinned["java"], floor="21.0.14")))



def kit_worker_control(argv, owned, sender):
    """A real started worker writes only into its parent-owned directory."""
    work = pathlib.Path(owned)
    marker = json.loads((work.parent / "batch-owner.json").read_text(encoding="utf-8"))
    if marker["worker"] != os.getpid() or marker["batch"] != work.parent.name:
        raise RuntimeError("worker was released before ownership was recorded")
    copied = work / "kernel"
    copied.mkdir()
    (copied / "planted").write_text("partial copy", encoding="utf-8")
    if argv == ["crash"]:
        os._exit(71)
    summary = {"defects": 1, "caught": 1, "unfinished": 0, "unit_defects": 0, "unit_caught": 0,
               "unit_unfinished": 0, "all_caught": True}
    sender.send((0, summary, False))
    if argv == ["duplicate"]:
        sender.send((0, summary, False))
    sender.close()
    if argv == ["contradictory"]:
        raise SystemExit(1)


class KitSupervisorTests(unittest.TestCase):
    def supervise(self, mode, **options):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()) as output:
            tmp = pathlib.Path(directory)
            neighbor = tmp / "unrelated"
            neighbor.write_text("preserve", encoding="utf-8")
            status = kit_adequacy.supervise([mode], tmp=tmp, worker=kit_worker_control, **options)
            self.assertEqual(neighbor.read_text(encoding="utf-8"), "preserve")
            return status, output.getvalue().splitlines(), sorted(path.name for path in tmp.iterdir())

    def test_worker_exits_without_touching_scratch_when_admission_closes(self):
        context = kit_adequacy.get_context("spawn")
        with tempfile.TemporaryDirectory() as directory:
            work = pathlib.Path(directory)
            admission, release = context.Pipe(duplex=False)
            reader, sender = context.Pipe(duplex=False)
            with admission, release, reader, sender:
                child = context.Process(target=kit_adequacy.run_admitted_worker,
                                        args=(admission, kit_worker_control, [], work, sender))
                child.start()
                try:
                    release.close()
                    child.join(10)
                    self.assertEqual(child.exitcode, 2)
                    self.assertEqual(list(work.iterdir()), [])
                finally:
                    if child.is_alive():
                        child.kill()
                        child.join()
                    child.close()

    def test_crashed_worker_copy_is_removed_without_publishing_success(self):
        status, lines, remaining = self.supervise("crash")
        self.assertEqual(status, 2)
        self.assertEqual(remaining, ["unrelated"])
        self.assertEqual([line.split(":")[0] for line in lines], ["UNFINISHED"])

    def test_completed_worker_summary_is_preserved_after_cleanup(self):
        status, lines, remaining = self.supervise("success")
        self.assertEqual(status, 0, lines)
        self.assertEqual(remaining, ["unrelated"])
        self.assertEqual([json.loads(line) for line in lines],
                         [{"defects": 1, "caught": 1, "unfinished": 0, "unit_defects": 0, "unit_caught": 0,
                           "unit_unfinished": 0, "all_caught": True}])

    def test_rust_shard_retains_the_exact_witness_name(self):
        witness = "a case, with a comma"
        defect = {"name": "first", "file": "rule.rs", "find": "true", "replace": "false", "witness": witness}
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            kernel = root / "kernel"
            kernel.mkdir()
            (kernel / "rule.rs").write_text("true", encoding="utf-8")
            manifest = kernel / "defects.json"
            manifest.write_text(json.dumps({"defects": [defect]}), encoding="utf-8")
            downloads = root / "downloads"
            receipt = downloads / "plant-rust-0/shard-0.log"
            receipt.parent.mkdir(parents=True)
            with patch.object(kit_adequacy, "ROOT", root), contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(kit_adequacy, "passes_kit", side_effect=[(True, []), (False, [witness])]):
                code = kit_adequacy.main(["--shard", "0", "1", "--witness-log", str(receipt)])
            self.assertEqual(code, 0)
            self.assertEqual(kit_adequacy.reconcile_shards(manifest, downloads, "rust", 1),
                             {"defects": 1, "caught": 1, "unit_defects": 0, "unit_caught": 0, "all_caught": True})
            record, _ = [json.loads(line) for line in receipt.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(record, {"defect": "first", "witnesses": [witness]})

    def test_contradictory_exit_withholds_worker_success(self):
        status, lines, remaining = self.supervise("contradictory")
        self.assertEqual(status, 2)
        self.assertEqual(remaining, ["unrelated"])
        self.assertEqual([line.split(":")[0] for line in lines], ["UNFINISHED"])

    def test_duplicate_receipts_withhold_success(self):
        status, lines, remaining = self.supervise("duplicate")
        self.assertEqual(status, 2, lines)
        self.assertEqual(remaining, ["unrelated"])
        self.assertEqual([line.split(":")[0] for line in lines], ["UNFINISHED"])

    def test_reader_accepts_eof_when_peeking_after_the_receipt_would_fail(self):
        receipt = (0, {"defects": 1, "caught": 1, "unfinished": 0, "unit_defects": 0, "unit_caught": 0,
                       "unit_unfinished": 0, "all_caught": True}, False)

        class ClosedPipe:
            received = False

            def poll(self):
                # Windows named pipes can raise while peeking after the writer closes.
                if self.received:
                    raise BrokenPipeError("peeking at the closed pipe")
                return True

            def recv(self):
                if self.received:
                    raise EOFError
                self.received = True
                return receipt

        self.assertEqual(kit_adequacy.receive_batch_receipt(ClosedPipe()), receipt)

    def test_cleanup_failure_withholds_worker_success(self):
        def fail_cleanup(_):
            raise PermissionError("injected cleanup failure")

        status, lines, remaining = self.supervise("success", cleanup=fail_cleanup)
        self.assertEqual(status, 2)
        self.assertEqual(len(remaining), 2)
        self.assertEqual([line.split(":")[0] for line in lines], ["UNFINISHED"])


class PlantRecoveryTests(unittest.TestCase):
    def setUp(self):
        import recover_plant_batches
        self.recovery = recover_plant_batches
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = pathlib.Path(directory.name)

    def batch(self, name, supervisor, worker, *, with_copy=True):
        batch = self.root / name
        batch.mkdir(mode=0o700)
        self.recovery.record_owner(batch, supervisor, worker)
        if with_copy:
            work = batch / self.recovery.WORK
            work.mkdir(mode=0o700)
            (work / "planted").write_text("partial", encoding="utf-8")
        return batch

    def test_command_removes_a_killed_pair_and_preserves_a_live_batch(self):
        with contextlib.ExitStack() as stack:
            def process():
                command = [sys.executable, "-c", "import time; time.sleep(60)"]
                child = stack.enter_context(subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
                def stop():
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=10)
                stack.callback(stop)
                return child

            supervisor, worker, live_worker = process(), process(), process()
            dead = self.batch("dodona-rust-plant-batch-abandon1", supervisor.pid, worker.pid)
            live = self.batch("dodona-plant-batch-Live12", worker.pid, live_worker.pid)
            neighbor = self.root / "unrelated"
            neighbor.mkdir()
            (neighbor / "keep").write_text("keep", encoding="utf-8")
            for child in (supervisor, worker):
                child.kill()
                child.wait(timeout=10)
            result = subprocess.run([sys.executable, str(ROOT / "tools/recover_plant_batches.py"),
                                     "--root", str(self.root)], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["removed"], [dead.name], report)
            self.assertEqual(report["kept"], {live.name: "live-or-unknown"}, report)
            self.assertFalse(dead.exists())
            self.assertEqual((live / self.recovery.WORK / "planted").read_text(encoding="utf-8"), "partial")
            self.assertEqual((neighbor / "keep").read_text(encoding="utf-8"), "keep")
            self.assertIsNone(live_worker.poll())

    def test_unadmitted_unknown_and_ambiguous_workspaces_are_distinguished(self):
        prepared = self.batch("dodona-plant-batch-Prep12", 2000010020, None, with_copy=False)
        unknown = self.batch("dodona-plant-batch-Unkn12", 2000010030, 2000010031)
        malformed = self.batch("dodona-plant-batch-Wrong1", 2000010040, 2000010041)
        marker = malformed / self.recovery.MARKER
        marker.write_text(marker.read_text(encoding="utf-8").replace(malformed.name, "wrong"), encoding="utf-8")
        duplicate = self.batch("dodona-plant-batch-Dup123", 2000010060, 2000010061)
        repeated = duplicate / self.recovery.MARKER
        repeated.write_text(repeated.read_text(encoding="utf-8").replace("{", '{"worker": 2000010061, ', 1),
                            encoding="utf-8")
        extra = self.batch("dodona-plant-batch-Extra1", 2000010050, 2000010051)
        (extra / "neighbor").write_text("keep", encoding="utf-8")
        legacy = self.root / "dodona-rust-plant-batch-legacy12"
        legacy.mkdir(mode=0o700)
        result = self.recovery.recover(self.root, look=lambda pid, _: "unknown" if pid == 2000010031 else "gone")
        self.assertEqual(result["removed"], [prepared.name], result)
        self.assertEqual(result["kept"], {unknown.name: "live-or-unknown", malformed.name: "invalid-ownership",
                                          extra.name: "unrecognized-layout", duplicate.name: "invalid-ownership",
                                          legacy.name: "invalid-ownership"})
        self.assertFalse(prepared.exists())
        for path in (unknown, malformed, extra, duplicate, legacy):
            self.assertTrue(path.is_dir(), path)
        self.assertEqual((extra / "neighbor").read_text(encoding="utf-8"), "keep")

    def test_replaced_record_and_work_directory_remain_in_place(self):
        replaced_record = self.batch("dodona-plant-batch-Rec123", 2000010310, 2000010311)
        replaced_work = self.batch("dodona-plant-batch-Work12", 2000010320, 2000010321)
        original_work = self.root / "preserved-work"
        marker = replaced_record / self.recovery.MARKER
        work = replaced_work / self.recovery.WORK

        def replace_during_observation(pid, _):
            if pid == 2000010310:
                new_owner = marker.with_suffix(".replaced")
                new_owner.write_bytes(marker.read_bytes())
                new_owner.replace(marker)
            if pid == 2000010320:
                work.rename(original_work)
                work.mkdir(mode=0o700)
                (work / "unrelated").write_text("keep", encoding="utf-8")
            return "gone"

        result = self.recovery.recover(self.root, look=replace_during_observation)
        self.assertEqual(result["removed"], [], result)
        self.assertEqual(result["kept"], {replaced_record.name: "invalid-ownership",
                                          replaced_work.name: "unrecognized-layout"})
        self.assertTrue((replaced_record / self.recovery.WORK / "planted").is_file())
        self.assertTrue((original_work / "planted").is_file())
        self.assertEqual((work / "unrelated").read_text(encoding="utf-8"), "keep")

    def test_partial_removal_keeps_ownership_and_can_be_retried(self):
        path = self.batch("dodona-rust-plant-batch-retry123", 2000010120, 2000010121)
        work = path / self.recovery.WORK

        def partially_remove(directory):
            self.assertEqual(directory, work)
            (directory / "planted").unlink()
            raise PermissionError("fixture interrupted cleanup")

        failed = self.recovery.recover(self.root, look=lambda *_: "gone", remove=partially_remove)
        self.assertEqual(failed["removed"], [])
        self.assertIn(path.name, failed["failed"])
        self.assertTrue((path / self.recovery.MARKER).is_file())
        self.assertEqual(self.recovery.recover(self.root, look=lambda *_: "gone")["removed"], [path.name])
        self.assertFalse(path.exists())


class KitAdequacyTests(unittest.TestCase):
    """A planted defect is credited only for a repeatable rejection, never a broken judge."""

    def result(self, code, stdout="", stderr=""):
        return subprocess.CompletedProcess([], code, stdout, stderr)

    def rejected(self, case):
        summary = {"scenarios": 1, "matched": 0, "all_matched": False, "unfinished": 0, "rejected": [case]}
        return self.result(1, f"MISMATCH {case}\n{json.dumps(summary)}\n")

    def planted(self, *results):
        with patch.object(kit_adequacy.subprocess, "run", side_effect=[self.result(0), *results]):
            return kit_adequacy.passes_kit(ROOT / "kernel", "src/main.rs")

    def test_intent_headline_scenarios_show_order_and_independence(self):
        directory = ROOT / "conformance" / "kernel" / "status"

        def expected_intents(name):
            case = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
            return [step["expect"]["intents"]["i1"] for step in case["steps"]]

        grants = expected_intents("exceptions_are_in_the_headline")
        orders = [
            [record["separation"] for record in item["exceptions"].get("records", [])]
            for item in grants
        ]
        self.assertIn(["self", "helper"], orders)
        independence = expected_intents("vouched_for_acts_are_counted_as_separate")
        values = [item["separation"].get("independence_verified") for item in independence]
        self.assertTrue(any(value is False for value in values))
        self.assertTrue(values[-1] is True)

        import status
        case = {
            "project": {"status": "unknown"}, "obligations": {},
            "intents": {"i1": {
                "status": "draft", "gates": {"hard": 1, "soft": 0, "deferred": 0, "deferred_open": 0},
                "score": {"met": 0, "of": 1}, "shown": {"level": "none", "criterion": "c1"},
                "exceptions": grants[2]["exceptions"], "separation": independence[0]["separation"],
            }},
        }
        rendered = status.render(case, False, 3, "fixture policy")
        self.assertIn("independence: unverified", rendered)
        self.assertLess(rendered.index("grant grant-3"), rendered.index("grant grant-2"))
        self.assertIn("self · recorded only", rendered)
        self.assertIn("helper · counts", rendered)
        record = case["intents"]["i1"]["exceptions"]["records"][0]
        record.update(ticket="note\nsecond line", actor="Viśla\x1b")
        escaped = status.render(case, False, 3, "fixture policy")
        self.assertIn(r"grant note\nsecond line · actor: Viśla\x1b · separation: self", escaped)
        self.assertEqual(len(escaped.splitlines()), len(rendered.splitlines()))

    def test_every_judge_leaves_its_report_on_the_unchanged_kernel(self):
        """Decision 0067: a judge that skips a case because a file is absent reports fewer cases and still passes."""
        def passed(count, names):
            total = {count: len(names), "matched": len(names), "all_matched": True, "unfinished": 0, "rejected": []}
            return self.result(0, "".join(f"match    {name}\n" for name in names) + json.dumps(total | ({"cases": len(names), "skipped": 0} if count == "judged" else {})) + "\n")
        answers = [passed("scenarios", ["b", "a"]), *(passed(kit_adequacy.REPORTING[label], [label]) for label, _, _ in kit_adequacy.JUDGES)]
        judged = {}
        with patch.object(kit_adequacy.subprocess, "run", side_effect=[self.result(0), *answers]):
            self.assertEqual(kit_adequacy.passes_kit(ROOT / "kernel", judged=judged), (True, []))
        self.assertEqual(set(judged), {"scenarios", *(label for label, _, _ in kit_adequacy.JUDGES)})
        self.assertEqual(judged["scenarios"], {"cases": ["match    a", "match    b"], "report": json.loads(answers[0].stdout.splitlines()[-1])})

    def test_the_unchanged_kernel_alone_can_be_judged(self):
        with tempfile.TemporaryDirectory() as folder:
            kept = pathlib.Path(folder) / "judged.json"

            def judge(copy, judged=None):
                judged["scenarios"] = {"cases": [], "report": {"scenarios": 1}}
                return True, []
            with patch.object(kit_adequacy, "passes_kit", side_effect=judge) as asked, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit_adequacy.main(["--unchanged-only", "--judged", str(kept)]), 0)
                self.assertEqual(json.loads(kept.read_text(encoding="utf-8")), {"scenarios": {"cases": [], "report": {"scenarios": 1}}})
                self.assertEqual(asked.call_count, 1, "a defect was planted")
                # A report that is already there is never replaced, and a run that keeps none is refused.
                self.assertEqual(kit_adequacy.main(["--unchanged-only", "--judged", str(kept)]), 2)
            for words in (["--unchanged-only"], ["--judged", str(kept)], ["--unchanged-only", "--judged", str(kept), "--shard", "0", "1"]):
                with self.subTest(words=words), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    kit_adequacy.main(words)
            with patch.object(kit_adequacy, "passes_kit", return_value=(False, ["ledger-judge"])), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit_adequacy.main(["--unchanged-only", "--judged", str(kept.with_name("other.json"))]), 1)
            self.assertFalse(kept.with_name("other.json").exists())

    def test_crashed_scenario_judge_ends_unfinished(self):
        traceback = "Traceback (most recent call last):\n"
        for stdout in ("", "MISMATCH plan/example\n", self.rejected("plan/example").stdout):
            with self.subTest(stdout=stdout):
                self.assertEqual(self.planted(self.result(1, stdout, traceback)), (False, ["scenario-judge unfinished"]))

    def test_scenario_rejection_must_repeat_on_the_same_case(self):
        first = self.rejected("plan/example")
        self.assertEqual(self.planted(first, first), (False, ["plan/example"]))
        self.assertEqual(self.planted(first, self.rejected("plan/other")), (False, ["scenario-judge unsteady"]))

    def test_scenario_environment_failure_has_no_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            folder = root / "conformance" / "kernel" / "plan"
            folder.mkdir(parents=True)
            (folder / "example.json").write_text('{"steps": [{"do": {}, "expect": {}}]}', encoding="utf-8")
            for failure in (OSError(errno.ENOSPC, "No space left on device"), FileNotFoundError(),
                            subprocess.TimeoutExpired("kernel", 60), self.result(-15)):
                with self.subTest(failure=failure), contextlib.redirect_stdout(io.StringIO()) as output, \
                        patch.object(run_kit, "ROOT", root), patch.object(run_kit.sys, "argv", ["run_kit.py", "--", "kernel"]), \
                        patch.object(run_kit.subprocess, "run", side_effect=[failure]):
                    self.assertEqual(run_kit.main(), 2)
                    summary = json.loads(output.getvalue().splitlines()[-1])
                    self.assertEqual((summary["unfinished"], summary["rejected"], summary["all_matched"]), (1, [], False))

    def test_auxiliary_judge_signal_and_usage_error_are_unfinished(self):
        for code in (-15, 2):
            with self.subTest(code=code), patch.object(kit_adequacy.subprocess, "run", return_value=self.result(code)):
                self.assertEqual(kit_adequacy.run_judge("harness", "run_harness_check.py", ["scenario"], ROOT / "kernel"), "unfinished")

    # The ledger judge ends with the scenarios' footer, its count under `checks` (issue 41).
    def ledger(self, code, rejected, unfinished=0, key="checks", all_matched=None, before=""):
        summary = {key: 40, "matched": 40 - len(rejected), "unfinished": unfinished, "rejected": rejected,
                   "all_matched": (not rejected and not unfinished) if all_matched is None else all_matched}
        lines = "".join(f"MISMATCH {case}: detail\n" for case in rejected)
        return self.result(code, before + lines + json.dumps(summary) + "\n")

    def after_scenarios(self, *results):
        passed = {"scenarios": 1, "matched": 1, "all_matched": True, "unfinished": 0, "rejected": []}
        return self.planted(self.result(0, json.dumps(passed) + "\n"), *results)

    def test_ledger_rejection_is_credited_with_the_checks_that_repeat(self):
        writer = "writer 0 gave up at entry 3: the kernel answered {}\n"
        both = ["torn", "two kernels appending at once lose nothing"]
        self.assertEqual(self.after_scenarios(self.ledger(1, ["torn"]), self.ledger(1, ["torn"])),
                         (False, ["ledger-judge: torn"]))
        self.assertEqual(self.after_scenarios(self.ledger(1, both, before=writer), self.ledger(1, ["torn"])),
                         (False, ["ledger-judge: torn"]))
        self.assertEqual(self.after_scenarios(self.ledger(1, both), self.ledger(1, both, before=writer)),
                         (False, [f"ledger-judge: {case}" for case in both]))

    def test_ledger_replay_on_another_check_or_unfinished_is_unsteady(self):
        first = self.ledger(1, ["torn"])
        for second in (self.ledger(1, ["swapped"]), self.ledger(0, []), self.ledger(2, ["torn"], unfinished=1),
                       self.result(1, "MISMATCH torn: detail\n")):
            with self.subTest(second=second.stdout):
                self.assertEqual(self.after_scenarios(first, second), (False, ["ledger-judge unsteady"]))

    def test_ledger_report_that_is_partial_malformed_or_contradictory_is_unfinished(self):
        torn = self.ledger(1, ["torn"])
        cases = {
            "unfinished_after_a_mismatch": self.ledger(2, ["torn"], unfinished=1),
            "unfinished_with_exit_1": self.ledger(1, ["torn"], unfinished=1),
            "no_footer": self.result(1, "MISMATCH torn: detail\n"),
            "scenario_key": self.ledger(1, ["torn"], key="scenarios"),
            "exit_1_all_matched": self.ledger(1, ["torn"], all_matched=True),
            "exit_0_with_rejection": self.ledger(0, ["torn"]),
            "exit_1_nothing_rejected": self.ledger(1, [], all_matched=False),
            "empty_name": self.ledger(1, [""]),
            "stderr": self.result(1, torn.stdout, "writer did not finish: OSError\n"),
            "signal": self.result(-15, torn.stdout),
        }
        for name, answer in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.after_scenarios(answer), (False, ["ledger-judge unfinished"]))

    def at_session(self, *results):
        return self.after_scenarios(self.ledger(0, []), self.key_report(0, []), self.attest_report(0, []),
                                    self.harness_report(0, []), self.input_report(0, []), *results)

    def at_host_check(self, *results):
        return self.at_session(self.case_report(0, []), *results)

    def at_status(self, *results):
        return self.at_host_check(self.host_check_report(0, []), *results)

    def at_run_receipts(self, *results):
        return self.at_status(self.case_report(0, [], project=True), *results)

    def at_untyped(self, *results):
        stand_in = ("stand-in", "stand_in.py", [])
        with patch.object(kit_adequacy, "JUDGES", (*kit_adequacy.JUDGES, stand_in)):
            return self.at_run_receipts(self.case_report(0, [], project=True),
                                        self.case_report(0, [], cases=2, matched=2), *results)

    def test_run_receipt_replay_credits_the_same_named_run(self):
        name = "a check with two runs takes two batches"
        first = self.case_report(1, [name], project=True)
        other = self.case_report(1, ["a failed verdict is recorded"], project=True)
        self.assertEqual(self.at_run_receipts(first, first), (False, [f"run-receipts-judge: {name}"]))
        self.assertEqual(self.at_run_receipts(first, other), (False, ["run-receipts-judge unsteady"]))

    def host_check_report(self, code, rejected, *, unfinished=0, **fields):
        report = {"cases": 141, "judged": 138, "skipped": 3, "matched": 138 - len(rejected) - unfinished,
                  "unfinished": unfinished, "rejected": rejected, "all_matched": not rejected and not unfinished}
        report.update(fields)
        return self.result(code, "".join(f"MISMATCH {name}: detail\n" for name in rejected) + json.dumps(report) + "\n")

    def test_host_check_replay_credits_the_exact_case_with_skips(self):
        name = "well-behaved (exited) [a05c3820fa457e37]"
        other = "well-behaved (timed-out) [d3f9eab0f80b830f]"
        first, second = self.host_check_report(1, [name, other]), self.host_check_report(1, [name])
        self.assertEqual(self.at_host_check(first, second), (False, [f"host-check-judge: {name}"]))

    def test_host_check_replay_rejects_old_unfinished_or_inconsistent_reports(self):
        name = "well-behaved (exited) [a05c3820fa457e37]"
        first = self.host_check_report(1, [name])
        for second in (self.host_check_report(1, [name + " "]), self.host_check_report(2, [], unfinished=1),
                       self.result(1, f"MISMATCH {name}\n")):
            with self.subTest(second=second.stdout):
                self.assertEqual(self.at_host_check(first, second), (False, ["host-check-judge unsteady"]))
        for bad in (self.host_check_report(1, [name, name]), self.host_check_report(1, [name], cases=131),
                    self.host_check_report(1, [name], skipped=True), self.host_check_report(1, [name], skipped=None),
                    self.result(1, f"MISMATCH {name}\n")):
            with self.subTest(first=bad.stdout):
                self.assertEqual(self.at_host_check(bad, bad), (False, ["host-check-judge unfinished"]))

    def case_report(self, code, rejected, *, project=False, unfinished=0, **fields):
        totals = {"cases": 252, "judged": 243, "skipped": 9} if project else {"cases": 22}
        total = totals.get("judged", totals["cases"])
        report = dict(totals, matched=total - len(rejected) - unfinished, rejected=rejected,
                      unfinished=unfinished, all_matched=not rejected and not unfinished)
        report.update(fields)
        return self.result(code, "".join(f"MISMATCH {name}: detail\n" for name in rejected) + json.dumps(report) + "\n")

    def test_provider_replay_credits_the_repeated_named_case(self):
        name = "wrong-id"
        self.assertEqual(self.at_session(self.case_report(1, [name, "garbage"]), self.case_report(1, [name])),
                         (False, [f"session-judge: {name}"]))

    def test_status_replay_credits_the_repeated_named_case_with_skips(self):
        name = "an empty ledger has a report"
        first = self.case_report(1, [name, "two ledgers are read in order"], project=True)
        second = self.case_report(1, [name], project=True)
        self.assertEqual(self.at_status(first, second), (False, [f"status-judge: {name}"]))

    def test_session_and_status_require_valid_exact_names_on_both_runs(self):
        for run, label, name in ((self.at_session, "session", "wrong-id"),
                                 (self.at_status, "status", "an empty ledger has a report")):
            project = label == "status"
            first = self.case_report(1, [name], project=project)
            for second in (self.case_report(1, [name + " "], project=project),
                           self.case_report(0, [], project=project),
                           self.case_report(2, [], project=project, unfinished=1),
                           self.result(1, f"MISMATCH {name}\n")):
                with self.subTest(judge=label, second=second.stdout):
                    self.assertEqual(run(first, second), (False, [f"{label}-judge unsteady"]))
            old_report = self.result(1, json.dumps({"cases": 22, "matched": 21, "all_matched": False}) + "\n")
            duplicate_field = self.result(1, first.stdout.replace('"unfinished": 0', '"unfinished": 1, "unfinished": 0'))
            for bad in (old_report, duplicate_field, self.case_report(1, [name, name], project=project),
                        self.case_report(1, [" "], project=project)):
                with self.subTest(judge=label, first=bad.stdout):
                    self.assertEqual(run(bad, bad), (False, [f"{label}-judge unfinished"]))

    def test_status_cases_must_equal_judged_plus_skipped(self):
        for bad in ({"cases": 251}, {"skipped": -1, "cases": 242}, {"judged": 243.0}, {"skipped": True}, {"skipped": None}):
            with self.subTest(bad=bad):
                answer = self.case_report(1, ["an empty ledger has a report"], project=True, **bad)
                self.assertEqual(self.at_status(answer, answer), (False, ["status-judge unfinished"]))

    def test_other_auxiliary_judges_keep_their_exit_status_treatment(self):
        failed = self.result(1, "MISMATCH stand-in\n")
        self.assertEqual(self.at_untyped(failed, self.result(0)), (False, ["stand-in-judge unsteady"]))

    def test_repeated_untyped_auxiliary_rejection_is_provisional_not_caught(self):
        # Two identical exits 1 that name no case may be one environment failure twice (issue 41).
        failed = self.result(1, "MISMATCH stand-in\n")
        self.assertEqual(self.at_untyped(failed, failed), (False, ["stand-in-judge provisional"]))

    # The harness judge ends with the same footer, its count under `cases`: seven kernel cases and the known-answer
    # control; it runs after the attest judge (issue 41).
    def harness_report(self, code, rejected, unfinished=0, key="cases"):
        summary = {key: 8, "matched": 8 - len(rejected) - unfinished, "unfinished": unfinished, "rejected": rejected,
                   "all_matched": not rejected and not unfinished}
        lines = "".join(f"MISMATCH {case}: the checker agreed; kernel says None, None\n" for case in rejected)
        return self.result(code, lines + json.dumps(summary) + "\n")

    def at_harness(self, *results):
        return self.after_scenarios(self.ledger(0, []), self.key_report(0, []), self.attest_report(0, []), *results)

    def test_harness_rejection_is_credited_with_the_cases_that_repeat(self):
        nods = "a checker that agrees with everything"
        both = [nods, "the same with no known cases"]
        self.assertEqual(self.at_harness(self.harness_report(1, both), self.harness_report(1, [nods])),
                         (False, [f"harness-judge: {nods}"]))

    def test_harness_replay_on_another_case_or_unfinished_is_unsteady(self):
        first = self.harness_report(1, ["a checker that agrees with everything"])
        for second in (self.harness_report(1, ["the same with no known cases"]), self.harness_report(0, []),
                       self.harness_report(2, [], unfinished=7), self.result(1, "MISMATCH harness\n")):
            with self.subTest(second=second.stdout):
                self.assertEqual(self.at_harness(first, second), (False, ["harness-judge unsteady"]))

    def test_harness_report_that_is_unfinished_or_of_the_old_shape_is_unfinished_even_when_it_repeats(self):
        # The old judge folded a kernel that did not finish into seven mismatches, and a failed known-answer control
        # into an eighth, under a seven-case footer with exit 1.
        old = self.result(1, "".join(f"MISMATCH case {n}: kernel says None, None\n" for n in range(7))
                          + "MISMATCH the known cases did not tell the real checker from the one that agrees with everything\n"
                          + json.dumps({"cases": 7, "matched": 0, "all_matched": False}) + "\n")
        rejected = self.harness_report(1, ["a checker that agrees with everything"])
        for answer in (old, self.harness_report(2, [], unfinished=7), self.harness_report(2, [], unfinished=1),
                       self.harness_report(2, ["a checker that agrees with everything"], unfinished=1),
                       self.result(1, "MISMATCH harness\n"), self.harness_report(1, ["a checker that agrees with everything"], key="vectors"),
                       self.result(-15, rejected.stdout), self.result(0), self.result(2),
                       self.result(1, rejected.stdout, "Traceback (most recent call last):\n")):
            with self.subTest(answer=answer.stdout):
                self.assertEqual(self.at_harness(answer, answer), (False, ["harness-judge unfinished"]))

    def test_a_named_witness_must_be_present_in_the_replayed_rejections(self):
        witness = "status-judge: a duplicate intent"
        for rejected, want in ((witness, 0), ("status-judge: another case", 1)):
            with self.subTest(rejected=rejected), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                kernel = root / "kernel"
                kernel.mkdir()
                (kernel / "fixture.rs").write_text("old", encoding="utf-8")
                defect = {"name": "duplicate", "file": "fixture.rs", "find": "old",
                          "replace": "planted", "witness": witness}
                (kernel / "defects.json").write_text(json.dumps({"defects": [defect]}), encoding="utf-8")
                results = [(True, []), (False, [rejected])]
                with patch.object(kit_adequacy, "ROOT", root), \
                        patch.object(kit_adequacy, "passes_kit", side_effect=results), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    status = kit_adequacy.main()
                self.assertEqual(status, want)
                summary = json.loads(output.getvalue().splitlines()[-1])
                self.assertEqual((summary["caught"], summary["all_caught"]), (int(want == 0), want == 0))

    def test_a_shared_plant_requires_every_declared_witness(self):
        for rejected, want in ((["evidence/a", "evidence/b"], 0), (["evidence/a"], 1)):
            with self.subTest(rejected=rejected), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                kernel = root / "kernel"
                kernel.mkdir()
                (kernel / "fixture.rs").write_text("old", encoding="utf-8")
                defect = {"name": "shared", "file": "fixture.rs", "find": "old", "replace": "planted",
                          "witness": "evidence/a", "model_witnesses": {"model/mutant_secondary": "evidence/b"}}
                (kernel / "defects.json").write_text(json.dumps({"defects": [defect]}), encoding="utf-8")
                with patch.object(kit_adequacy, "ROOT", root), \
                        patch.object(kit_adequacy, "passes_kit", side_effect=[(True, []), (False, rejected)]), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    status = kit_adequacy.main()
                self.assertEqual(status, want)
                summary = json.loads(output.getvalue().splitlines()[-1])
                self.assertEqual((summary["defects"], summary["caught"]), (1, int(want == 0)))

    def test_provisional_replay_leaves_the_batch_unfinished(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kernel = root / "kernel"
            kernel.mkdir()
            (kernel / "fixture.rs").write_text("old", encoding="utf-8")
            defects = [{"name": name, "file": "fixture.rs", "find": "old", "replace": "planted"}
                       for name in ("named", "untyped")]
            (kernel / "defects.json").write_text(json.dumps({"defects": defects}), encoding="utf-8")
            results = [(True, []), (False, ["plan/named"]), (False, ["stand-in-judge provisional"])]
            with patch.object(kit_adequacy, "ROOT", root), patch.object(kit_adequacy, "passes_kit", side_effect=results), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                status = kit_adequacy.main()
        self.assertEqual(status, 1)
        self.assertIn("PROVISIONAL untyped", output.getvalue())
        summary = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(summary, {"defects": 2, "caught": 1, "unfinished": 1, "unit_defects": 0,
                                   "unit_caught": 0, "unit_unfinished": 0, "all_caught": False})


    def test_a_unit_defect_is_caught_by_its_named_test_and_counted_apart(self):
        # Issue 253: the kit count is unchanged by a unit catch; a witness that accepts
        # the planted copy is a miss, and one that fails unchanged plants nothing.
        for verdicts, want, unit_caught in ((["passed", "rejected", "rejected"], 0, 1),
                                            (["passed", "passed"], 1, 0),
                                            (["passed", "rejected", "passed"], 1, 0)):
            with self.subTest(verdicts=verdicts), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                kernel = root / "kernel"
                kernel.mkdir()
                (kernel / "fixture.rs").write_text("old", encoding="utf-8")
                listed = {"defects": [{"name": "kit one", "file": "fixture.rs", "find": "old",
                                       "replace": "planted"}],
                          "unit_defects": [{"name": "unit one", "file": "fixture.rs", "find": "old",
                                            "replace": "planted",
                                            "unit_witness": "fixture::tests::the_named_witness"}]}
                (kernel / "defects.json").write_text(json.dumps(listed), encoding="utf-8")
                with patch.object(kit_adequacy, "ROOT", root), \
                        patch.object(kit_adequacy, "passes_kit",
                                     side_effect=[(True, []), (False, ["plan/a"])]), \
                        patch.object(kit_adequacy, "run_unit_witness", side_effect=verdicts), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    status = kit_adequacy.main()
                self.assertEqual(status, want)
                summary = json.loads(output.getvalue().splitlines()[-1])
                self.assertEqual((summary["caught"], summary["unit_defects"], summary["unit_caught"]),
                                 (1, 1, unit_caught))
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            kernel = root / "kernel"
            kernel.mkdir()
            (kernel / "fixture.rs").write_text("old", encoding="utf-8")
            listed = {"defects": [], "unit_defects": [{"name": "unit one", "file": "fixture.rs",
                                                       "find": "old", "replace": "planted",
                                                       "unit_witness": "fixture::tests::the_named_witness"}]}
            (kernel / "defects.json").write_text(json.dumps(listed), encoding="utf-8")
            with patch.object(kit_adequacy, "ROOT", root), \
                    patch.object(kit_adequacy, "passes_kit", side_effect=[(True, [])]), \
                    patch.object(kit_adequacy, "run_unit_witness", side_effect=["rejected"]), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                status = kit_adequacy.main()
            self.assertEqual(status, 1)
            self.assertIn("nothing was planted", output.getvalue())

    def test_the_rust_unit_witness_reads_what_cargo_prints_for_its_command(self):
        # The planter decides from cargo's own text, so this answers with what libtest prints for the
        # command actually issued: under --quiet a pass is a lone dot and a failure has no "test " prefix.
        # Issue 253's planter passed --quiet, so every witness read as unfinished and nothing was planted.
        witness = "proc::tests::the_named_witness"
        def cargo(args, **_kwargs):
            quiet = "--quiet" in args or "-q" in args
            ok = "\nrunning 1 test\n.\n" if quiet else f"\nrunning 1 test\ntest {witness} ... ok\n"
            bad = (f"\nrunning 1 test\n{witness} --- FAILED\n" if quiet
                   else f"\nrunning 1 test\ntest {witness} ... FAILED\n")
            if outcome == "pass":
                return subprocess.CompletedProcess(args, 0, ok + "\ntest result: ok. 1 passed; 0 failed; 0 ignored;"
                                                   " 0 measured; 9 filtered out; finished in 0.01s\n", "")
            return subprocess.CompletedProcess(args, 101, bad + "\nfailures:\n\ntest result: FAILED. 0 passed; 1 failed;"
                                               " 0 ignored; 0 measured; 9 filtered out; finished in 0.01s\n",
                                               "error: test failed, to rerun pass `--lib`\n")
        for outcome, want in (("pass", "passed"), ("fail", "rejected")):
            with self.subTest(outcome=outcome), patch.object(kit_adequacy.subprocess, "run", side_effect=cargo):
                self.assertEqual(kit_adequacy.run_unit_witness(pathlib.Path("kernel"), witness), want)

    # The core-key judge ends with the same footer, its count under `vectors`; it runs after the ledger judge (issue 41).
    def key_report(self, code, rejected, unfinished=0, key="vectors"):
        summary = {key: 23, "matched": 23 - len(rejected) - unfinished, "unfinished": unfinished, "rejected": rejected,
                   "all_matched": not rejected and not unfinished}
        lines = "".join(f"MISMATCH {case}: expected {{}}, got {{}}\n" for case in rejected)
        return self.result(code, lines + json.dumps(summary) + "\n")

    def at_key(self, *results):
        return self.after_scenarios(self.ledger(0, []), *results)

    def test_core_key_rejection_is_credited_with_the_vectors_that_repeat(self):
        both = ["unsorted closure", "platform field"]
        self.assertEqual(self.at_key(self.key_report(1, both), self.key_report(1, ["platform field"])),
                         (False, ["core-key-judge: platform field"]))

    def test_core_key_replay_on_another_vector_or_unfinished_is_unsteady(self):
        first = self.key_report(1, ["unsorted closure"])
        for second in (self.key_report(1, ["platform field"]), self.key_report(0, []), self.key_report(2, [], unfinished=1),
                       self.result(1, "MISMATCH unsorted closure: expected {}, got None\n")):
            with self.subTest(second=second.stdout):
                self.assertEqual(self.at_key(first, second), (False, ["core-key-judge unsteady"]))

    def test_core_key_report_that_is_unfinished_or_of_the_old_shape_is_unfinished(self):
        # The old judge turned a timeout into exit 1 with this footer; two of them in a row were credited as a catch.
        old = self.result(1, "MISMATCH unsorted closure: expected {}, got None\n"
                          + json.dumps({"vectors": 23, "matched": 0, "all_matched": False}) + "\n")
        for answer in (old, self.key_report(2, [], unfinished=23), self.key_report(2, ["unsorted closure"], unfinished=1),
                       self.result(1, "MISMATCH unsorted closure\n"), self.key_report(1, ["unsorted closure"], key="cases"),
                       self.result(-15, self.key_report(1, ["unsorted closure"]).stdout)):
            with self.subTest(answer=answer.stdout):
                self.assertEqual(self.at_key(answer, answer), (False, ["core-key-judge unfinished"]))

    # The attest judge ends with the same footer, its count under `cases`; it runs after the core-key judge (issue 41).
    def attest_report(self, code, rejected, unfinished=0, key="cases"):
        summary = {key: 7, "matched": 7 - len(rejected) - unfinished, "unfinished": unfinished, "rejected": rejected,
                   "all_matched": not rejected and not unfinished}
        lines = "".join(f"MISMATCH {case}: kernel says None, None; the signer's own check says True\n" for case in rejected)
        return self.result(code, lines + json.dumps(summary) + "\n")

    def at_attest(self, *results):
        return self.after_scenarios(self.ledger(0, []), self.key_report(0, []), *results)

    def test_attest_rejection_is_credited_with_the_cases_that_repeat(self):
        both = ["changed after signing", "one fact left uncovered"]
        self.assertEqual(self.at_attest(self.attest_report(1, both), self.attest_report(1, ["one fact left uncovered"])),
                         (False, ["attest-judge: one fact left uncovered"]))

    def test_attest_replay_on_another_case_or_unfinished_is_unsteady(self):
        first = self.attest_report(1, ["changed after signing"])
        for second in (self.attest_report(1, ["one fact left uncovered"]), self.attest_report(0, []),
                       self.attest_report(2, [], unfinished=7), self.result(1, "MISMATCH changed after signing: x\n")):
            with self.subTest(second=second.stdout):
                self.assertEqual(self.at_attest(first, second), (False, ["attest-judge unsteady"]))

    def test_attest_report_that_is_unfinished_or_of_the_old_shape_is_unfinished_even_when_it_repeats(self):
        # The old judge folded a kernel that could not start, timed out or was signalled into seven named kernel
        # mismatches and exit 1; a runner that reads the footer must not take that for a catch.
        old = self.result(1, "".join(f"MISMATCH case {n}: kernel says None, None\n" for n in range(7))
                          + json.dumps({"cases": 7, "matched": 0, "all_matched": False}) + "\n")
        rejected = self.attest_report(1, ["changed after signing"])
        for answer in (old, self.attest_report(2, [], unfinished=7), self.attest_report(2, ["changed after signing"], unfinished=1),
                       self.result(1, "MISMATCH changed after signing\n"), self.attest_report(1, ["changed after signing"], key="vectors"),
                       self.result(-15, rejected.stdout), self.result(0), self.result(2),
                       self.result(1, rejected.stdout, "Traceback (most recent call last):\n")):
            with self.subTest(answer=answer.stdout):
                self.assertEqual(self.at_attest(answer, answer), (False, ["attest-judge unfinished"]))

    # The strict-input judge ends with the same footer, its count under `cases`; it runs after the ledger, core-key,
    # attest and harness judges (issue 41).
    def input_report(self, code, rejected, unfinished=0, key="cases"):
        summary = {key: 6, "matched": 6 - len(rejected) - unfinished, "unfinished": unfinished, "rejected": rejected,
                   "all_matched": not rejected and not unfinished}
        return self.result(code, "".join(f"MISMATCH {case} (exit 0)\n" for case in rejected) + json.dumps(summary) + "\n")

    def at_input(self, *results):
        return self.after_scenarios(self.ledger(0, []), self.key_report(0, []), self.attest_report(0, []), self.harness_report(0, []), *results)

    def test_input_rejection_is_credited_with_the_cases_that_repeat(self):
        key = "a key repeated in one object is refused"
        self.assertEqual(self.at_input(self.input_report(1, [key]), self.input_report(1, [key])), (False, [f"input-judge: {key}"]))

    def test_input_replay_on_another_case_or_unfinished_is_unsteady(self):
        first = self.input_report(1, ["a key repeated in one object is refused"])
        for second in (self.input_report(1, ["a byte that is not UTF-8 is refused"]), self.input_report(0, []),
                       self.input_report(2, [], unfinished=1)):
            with self.subTest(second=second.stdout):
                self.assertEqual(self.at_input(first, second), (False, ["input-judge unsteady"]))

    def test_input_report_that_is_partial_or_unfinished_is_unfinished(self):
        key = "a key repeated in one object is refused"
        old = self.result(1, f"MISMATCH {key} (exit 0)\n" + json.dumps({"cases": 6, "matched": 5, "all_matched": False}) + "\n")
        for answer in (self.input_report(2, [key], unfinished=1), self.input_report(2, [], unfinished=1), old,
                       self.result(1, f"MISMATCH {key} (exit 0)\n"), self.input_report(1, [key], key="checks"),
                       self.result(-15, self.input_report(1, [key]).stdout)):
            with self.subTest(answer=answer.stdout):
                self.assertEqual(self.at_input(answer), (False, ["input-judge unfinished"]))

    def test_structured_judge_requires_integer_unfinished_count(self):
        for invalid in (False, 0.0):
            with self.subTest(unfinished=invalid):
                report = self.ledger(1, ["torn"], unfinished=invalid)
                verdict = self.after_scenarios(report, report)
                self.assertEqual(verdict, (False, ["ledger-judge unfinished"]))

    def test_a_batch_builds_into_its_own_copy(self):
        summary = {"scenarios": 1, "matched": 1, "all_matched": True, "unfinished": 0, "rejected": []}
        with tempfile.TemporaryDirectory() as tmp:
            copy = pathlib.Path(tmp) / "kernel"
            with patch.object(kit_adequacy, "JUDGES", ()), \
                    patch.object(kit_adequacy.subprocess, "run", side_effect=[self.result(0), self.result(0, json.dumps(summary))]) as run:
                self.assertEqual(kit_adequacy.passes_kit(copy), (True, []))
            build = run.call_args_list[0].args[0]
            self.assertIn("--target-dir", build)
            self.assertEqual(build[build.index("--target-dir") + 1], str(copy / "target"))


class FakeWriter:
    """A `--write` child as the ledger judge sees it; `code` is None while it runs."""

    def __init__(self, code):
        self.code, self.killed, self.reaped = code, False, False

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        if self.code is None:
            raise subprocess.TimeoutExpired("writer", timeout)
        self.reaped = True
        return self.code

    def kill(self):
        self.killed, self.code = True, -9


class LedgerJudgeTests(unittest.TestCase):
    """The ledger judge names a completed wrong answer, and never reports a run that did not finish as one (issue 41)."""

    # 118 checks, and the unwritable-folder check where this system can set it up (issue 209).
    CHECKS = 118 + run_ledger_cases.sealing_works()

    @staticmethod
    def kernel(stdout=b"{}", code=0):
        """A kernel that gives every request the same answer, without starting anything."""
        return lambda command, **kwargs: subprocess.CompletedProcess(command, code, stdout, b"")

    def judge(self, run, writers=(), *, output=None):
        argv = ["run_ledger_cases.py", "--", "kernel"]
        output = io.StringIO() if output is None else output
        with contextlib.redirect_stdout(output), patch.object(run_ledger_cases.sys, "argv", argv), \
                patch.object(run_ledger_cases.subprocess, "run", side_effect=run), \
                patch.object(run_ledger_cases.subprocess, "Popen", side_effect=list(writers)):
            code = run_ledger_cases.main()
        return code, json.loads(output.getvalue().splitlines()[-1])

    def assertUnfinished(self, code, summary, rejected=None):
        self.assertEqual((code, summary["unfinished"], summary["all_matched"]), (2, 1, False))
        if rejected is not None:
            self.assertEqual(summary["rejected"], rejected)

    def test_a_kernel_that_could_not_answer_leaves_the_run_unfinished(self):
        for failure in (OSError(errno.ENOSPC, "No space left on device"), FileNotFoundError(),
                        subprocess.TimeoutExpired("kernel", 60), subprocess.CompletedProcess(["kernel"], -15, b"", b""),
                        subprocess.CompletedProcess(["kernel"], 101, b"", b"panicked")):
            with self.subTest(failure=failure):
                self.assertUnfinished(*self.judge([failure]), rejected=[])

    def test_a_completed_wrong_answer_is_a_named_rejection(self):
        for stdout in (b"{}", b"[]", b"not json", b'{"entries": 5, "torn": false}', b'{"entries": ["x"], "torn": false}',
                       b'{"entries": [{"body": [1]}, {"body": {"writer": null}}], "torn": false}'):
            with self.subTest(stdout=stdout):
                code, summary = self.judge(self.kernel(stdout), [FakeWriter(run_ledger_cases.WRITER_MISMATCH), FakeWriter(0)])
                self.assertEqual((code, summary["unfinished"], summary["all_matched"]), (1, 0, False))
                rejected = summary["rejected"]
                self.assertIn("the file is byte for byte the reference file", rejected)
                self.assertIn("two kernels appending at once lose nothing", rejected)
                self.assertEqual(len(rejected), len(set(rejected)))
                self.assertEqual(summary["checks"], summary["matched"] + len(rejected))

    def test_a_mismatch_then_an_unfinished_answer_is_not_a_rejection(self):
        appends = len(json.loads((ROOT / "conformance" / "ledger" / "cases.json").read_text(encoding="utf-8"))["append"])
        answers = [subprocess.CompletedProcess(["kernel"], 0, b"{}", b"")] * (appends + 1) + [subprocess.TimeoutExpired("kernel", 60)]
        code, summary = self.judge(answers)
        self.assertUnfinished(code, summary)
        self.assertIn("the file is byte for byte the reference file", summary["rejected"])

    def test_a_writer_kernel_can_answer_locked_before_its_process_deadline(self):
        def locked(command, subcommand, payload, timeout=60):
            self.assertLess(payload["wait_ms"], timeout * 1000)
            return {"refused": "locked"}

        argv = ["run_ledger_cases.py", "--write", "fixture.ledger", "1", "1", "--", "kernel"]
        with patch.object(run_ledger_cases.sys, "argv", argv), \
                patch.object(run_ledger_cases, "ask", side_effect=locked), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run_ledger_cases.writer(), run_ledger_cases.WRITER_MISMATCH)

    def test_torn_cuts_do_not_reuse_a_path_that_a_mutant_can_lock(self):
        paths = []

        def simulate(command, subcommand, payload):
            path = pathlib.Path(payload["ledger"])
            if path.name.startswith("torn"):
                if subcommand == "ledger-read":
                    return {"torn": True, "entries": [{}, {}]}
                paths.append(path)
                return {"refused": "locked"}
            return {}

        with patch.object(run_ledger_cases, "ask", side_effect=simulate):
            code, report = self.judge(self.kernel(), [FakeWriter(0), FakeWriter(0)])
        self.assertEqual((code, report["checks"], report["unfinished"]), (1, self.CHECKS, 0))
        self.assertGreater(len(paths), 1)
        self.assertEqual(len(paths), len(set(paths)))

    @unittest.skipUnless(run_ledger_cases.sealing_works(), "this system cannot make a folder unwritable")
    def test_a_kernel_that_exits_on_an_unwritable_folder_is_a_named_rejection(self):
        """An older planted defect made a kernel exit 2 there, and the whole run was unfinished, so nothing was caught."""
        name = "an append in a folder that cannot be written is not-writable"
        for failure, finished in ((run_ledger_cases.Exited("ledger-append: the kernel exited with 2: "), True),
                                  (run_ledger_cases.Unfinished("ledger-append: TimeoutExpired"), False)):
            def simulate(command, subcommand, payload, timeout=60, failure=failure):
                if pathlib.Path(payload["ledger"]).parent.name == "not-writable":
                    raise failure
                return {}

            with self.subTest(failure=failure), patch.object(run_ledger_cases, "ask", side_effect=simulate):
                code, report = self.judge(self.kernel(), [FakeWriter(0), FakeWriter(0)])
                self.assertEqual((code, report["unfinished"], name in report["rejected"]), (1, 0, True) if finished else (2, 1, False))

    def test_a_skipped_check_is_named_in_the_summary(self):
        """Where a folder cannot be made unwritable (as on Windows) the summary said all_matched with one check fewer
        and no word of the skip; a skip is reported as a skip (AGENTS.md rule 4)."""
        name = "an append in a folder that cannot be written is not-writable"
        with patch.object(run_ledger_cases, "seal", return_value="this system cannot take write permission away"):
            code, report = self.judge(self.kernel(), [FakeWriter(0), FakeWriter(0)])
        self.assertEqual((report["checks"], report["unfinished"], report.get("skipped")), (118, 0, [name]))
        self.assertNotIn(name, report["rejected"])
        self.assertEqual(code, 1)
        with patch.object(run_ledger_cases, "seal", return_value=None):
            _, report = self.judge(self.kernel(), [FakeWriter(0), FakeWriter(0)])
        self.assertEqual((report["checks"], report.get("skipped")), (119, []))

    def test_two_writers_require_object_bodies(self):
        wrong = {"torn": False, "entries": [{"body": [w, n]} for w in range(2) for n in range(20)]}
        code, summary = self.judge(self.kernel(json.dumps(wrong).encode()), [FakeWriter(0), FakeWriter(0)])
        self.assertEqual((code, summary["unfinished"]), (1, 0))
        self.assertIn("two kernels appending at once lose nothing", summary["rejected"])

    def judge_held_lock(self, answer):
        reference = json.loads((ROOT / "conformance" / "ledger" / "cases.json").read_text(encoding="utf-8"))["file"].encode("utf-8")
        output = io.StringIO()
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        held = pathlib.Path(fixture.name) / "held.ledger"
        lock = held.with_suffix(".ledger.lock")
        request = json.dumps({"ledger": str(held), "kind": "evidence", "body": {},
                              "wait_ms": run_ledger_cases.HELD_WAIT_MS}).encode("utf-8")
        answered = 0

        def run(command, **kwargs):
            nonlocal answered
            # All other requests, including the deliberately deep input, stay opaque.
            if command[-1] != "ledger-append" or kwargs["input"] != request:
                return subprocess.CompletedProcess(command, 0, b"{}", b"")
            answered += 1
            self.assertEqual(held.read_bytes(), reference)
            self.assertEqual(lock.read_text(encoding="ascii"), "held by the judge\n")
            reply = answer(held, lock)
            return subprocess.CompletedProcess(command, 0, json.dumps(reply).encode(), b"")

        with patch.object(run_ledger_cases.tempfile, "TemporaryDirectory", return_value=fixture), \
                patch.object(run_ledger_cases, "monotonic", side_effect=[0.0, 2.0]):
            code, receipt = self.judge(run, [FakeWriter(0), FakeWriter(0)], output=output)
        self.assertEqual(answered, 1, "\n".join(output.getvalue().splitlines()[-3:-1]))
        return code, receipt, output.getvalue()

    def test_wrong_held_append_remains_a_named_rejection_when_it_removes_the_marker(self):
        def wrong(held, lock):
            held.write_bytes(held.read_bytes() + b"mock append\n")
            lock.unlink()
            return {"appended": "mock"}

        decode = json.loads
        deepest = b'{"body": ' + b'{"x": ' * 4999

        def bounded_decoder(data, *args, **kwargs):
            if isinstance(data, bytes) and data.startswith(deepest):
                raise RecursionError("mock decoder cannot read the 5,000-level request")
            return decode(data, *args, **kwargs)

        with patch.object(json, "loads", side_effect=bounded_decoder):
            code, receipt, log = self.judge_held_lock(wrong)
        name = "a held lock refuses an append"
        self.assertEqual((code, receipt["checks"], receipt["unfinished"], receipt["all_matched"]),
                         (1, self.CHECKS, 0, False), "\n".join(log.splitlines()[-3:-1]))
        self.assertIn(f"MISMATCH {name}:", log)
        self.assertIn(name, receipt["rejected"])
        for location in ("new ledger", "existing ledger", "corrupt ledger", "held lock"):
            self.assertIn(f"a request to append with a body nested 5000 levels deep is refused, {location}",
                          receipt["rejected"])
        self.assertIn("two kernels appending at once lose nothing", log)

    def test_held_lock_requires_both_the_ledger_and_marker_to_be_intact(self):
        def unchanged(held, lock):
            return {"refused": "locked"}

        def removed_marker(held, lock):
            lock.unlink()
            return unchanged(held, lock)

        def changed_marker(held, lock):
            lock.write_bytes(b"changed")
            return unchanged(held, lock)

        def changed_ledger(held, lock):
            held.write_bytes(b"changed")
            return unchanged(held, lock)

        for answer in (unchanged, removed_marker, changed_marker, changed_ledger):
            with self.subTest(answer=answer.__name__):
                code, receipt, log = self.judge_held_lock(answer)
                self.assertEqual((code, receipt["unfinished"]), (1, 0), "\n".join(log.splitlines()[-3:-1]))
                self.assertEqual("a held lock refuses an append" in receipt["rejected"], answer is not unchanged)
                self.assertEqual("match    a held lock refuses an append" in log, answer is unchanged)

    def test_unrelated_held_lock_read_or_cleanup_errors_keep_the_judge_unfinished(self):
        denied = PermissionError(errno.EACCES, "mock marker access denied")
        disappeared = FileNotFoundError(errno.ENOENT, "mock marker disappeared after observation")

        for method, error in (("read_bytes", denied), ("unlink", denied), ("unlink", disappeared)):
            original = getattr(pathlib.Path, method)

            def fail_for_marker(path, *args, **kwargs):
                if path.name == "held.ledger.lock":
                    raise error
                return original(path, *args, **kwargs)

            with self.subTest(method=method, error=type(error).__name__), patch.object(pathlib.Path, method, fail_for_marker):
                code, receipt, log = self.judge_held_lock(lambda held, lock: {"refused": "locked"})
                self.assertUnfinished(code, receipt)
                self.assertIn(type(error).__name__, log)

    def test_a_writer_that_cannot_start_or_finish_is_reaped_and_unfinished(self):
        for writers in ([FakeWriter(None), OSError(errno.EAGAIN, "Resource temporarily unavailable")],
                        [FakeWriter(None), FakeWriter(0)], [FakeWriter(0), FakeWriter(2)],
                        [FakeWriter(-15), FakeWriter(0)], [FakeWriter(1), FakeWriter(0)]):
            running = [w for w in writers if isinstance(w, FakeWriter) and w.code is None]
            with self.subTest(writers=writers):
                self.assertUnfinished(*self.judge(self.kernel(), writers))
                self.assertTrue(all(w.killed and w.reaped for w in running))

    def test_a_failure_of_the_judge_itself_is_unfinished(self):
        with patch.object(pathlib.Path, "write_bytes", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            self.assertUnfinished(*self.judge(self.kernel()))
        real = tempfile.TemporaryDirectory.cleanup

        def cleanup(directory):
            real(directory)
            raise OSError(errno.EBUSY, "Device or resource busy")

        with patch.object(tempfile.TemporaryDirectory, "cleanup", cleanup):
            self.assertUnfinished(*self.judge(self.kernel(), [FakeWriter(0), FakeWriter(0)]))

    def test_a_writer_child_tells_a_wrong_answer_from_none(self):
        def write(run):
            argv = ["run_ledger_cases.py", "--write", "shared.ledger", "0", "2", "--", "kernel"]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                    patch.object(run_ledger_cases.sys, "argv", argv), \
                    patch.object(run_ledger_cases.subprocess, "run", side_effect=run):
                return run_ledger_cases.writer()

        self.assertEqual(write(self.kernel(b'{"appended": "x"}')), 0)
        for stdout in (b'{"refused": "locked"}', b"not json"):
            self.assertEqual(write(self.kernel(stdout)), run_ledger_cases.WRITER_MISMATCH, stdout)
        for failure in (OSError(errno.ENOSPC, "No space left on device"), subprocess.TimeoutExpired("kernel", 60),
                        subprocess.CompletedProcess(["kernel"], -15, b"", b""), subprocess.CompletedProcess(["kernel"], 1, b"", b"")):
            self.assertEqual(write([failure]), 2, failure)


class InputJudgeTests(unittest.TestCase):
    """The strict-input judge counts a nonzero exit as a refusal only when the kernel returned on its own: a kernel
    that could not start, ran out of time or was ended by the operating system leaves the run unfinished (issue 41)."""

    control = "the input without a fault is answered"
    repeated_key = "a key repeated in one object is refused"

    @staticmethod
    def exited(code):
        return subprocess.CompletedProcess(["kernel", "scenario"], code, b"", b"")

    def judge(self, answers, *, tree_answers=(0, 2, 2, 2, 2, 2, 2)):
        if answers:
            answers = [*answers, *tree_answers]
        answers = [self.exited(a) if isinstance(a, int) else a for a in answers]
        argv = ["run_input_cases.py", "--", "kernel"]
        # The limit and closed-output cases are judged by their own tests below (MoreInputCaseTests).
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_input_cases.sys, "argv", argv), \
                patch.object(run_input_cases.subprocess, "run", side_effect=answers) as run, \
                patch.object(run_input_cases, "judge_more", return_value=([], [], 0)):
            code = run_input_cases.main()
        return code, json.loads(output.getvalue().splitlines()[-1]), run.call_args_list

    def test_ordinary_nonzero_refusals_complete_and_pass(self):
        for codes in ([0, 1, 2, 1, 2, 2], [0, 101, 1, 3, 255, 2], [0, 0xFFFFFFFF, 1, 1, 1, 1]):
            with self.subTest(codes=codes):
                code, summary, _ = self.judge(codes)
                self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["all_matched"]), (0, 0, [], True))
                self.assertEqual((summary["cases"], summary["matched"]), (13, 13))

    def test_an_accepted_fault_is_a_named_mismatch(self):
        code, summary, _ = self.judge([0, 0, 2, 2, 2, 2])
        self.assertEqual((code, summary["unfinished"], summary["all_matched"]), (1, 0, False))
        self.assertEqual(summary["rejected"], [self.repeated_key])
        self.assertEqual((summary["cases"], summary["matched"]), (13, 12))
        code, summary, _ = self.judge([1, 2, 2, 2, 2, 2])
        self.assertEqual((code, summary["unfinished"], summary["rejected"]), (1, 0, [self.control]))

    def test_an_accepted_tree_cycle_is_a_named_mismatch(self):
        code, summary, _ = self.judge([0, 2, 2, 2, 2, 2], tree_answers=(0, 2, 2, 2, 0, 2, 2))
        self.assertEqual((code, summary["unfinished"], summary["matched"]), (1, 0, 12))
        self.assertEqual(summary["rejected"], ["a cycle in a tree is refused"])

    def test_a_kernel_ended_by_the_operating_system_is_unfinished_not_a_refusal(self):
        # -15: a POSIX signal. 0xC0000005, 0xC00000FD, 0xC0000409: an access violation, a stack overflow and a fail-fast
        # abort as Windows reports them, in the NTSTATUS error range.
        for ended in (-15, -9, 0xC0000005, 0xC00000FD, 0xC0000409):
            with self.subTest(ended=ended):
                code, summary, _ = self.judge([0, ended, 2, 2, 2, 2])
                self.assertEqual((code, summary["unfinished"], summary["all_matched"]), (2, 1, False))
                self.assertNotIn(self.repeated_key, summary["rejected"])
                self.assertEqual(summary["rejected"], [])

    def test_a_kernel_that_could_not_start_or_ran_out_of_time_is_unfinished(self):
        for failure in (OSError(errno.ENOSPC, "No space left on device"), FileNotFoundError(),
                        subprocess.TimeoutExpired("kernel", 60)):
            for at in (0, 1):
                answers = [0, 2, 2, 2, 2, 2]
                answers[at] = failure
                with self.subTest(failure=failure, at=at):
                    code, summary, _ = self.judge(answers)
                    self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["all_matched"]), (2, 1, [], False))

    def test_explicit_disk_full_diagnostic_is_unfinished(self):
        for code_at, message in ((0, b"No space left on device"), (1, b"ENOSPC: write")):
            with self.subTest(case=code_at):
                answers = [0, 2, 2, 2, 2, 2]
                answers[code_at] = subprocess.CompletedProcess(["kernel", "scenario"], 1, b"", message)
                code, summary, _ = self.judge(answers)
                self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, 1, []))

    def test_a_mismatch_then_an_unfinished_case_leaves_the_run_unfinished(self):
        code, summary, _ = self.judge([0, 0, -15, 2, 2, 2])
        self.assertEqual((code, summary["unfinished"], summary["all_matched"]), (2, 1, False))
        self.assertEqual(summary["rejected"], [self.repeated_key])

    def test_a_failure_of_the_judge_itself_is_unfinished(self):
        with patch.object(pathlib.Path, "read_text", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            code, summary, calls = self.judge([])
        self.assertEqual((code, summary["unfinished"], summary["all_matched"], calls), (2, 1, False, []))

    def test_the_same_inputs_are_sent(self):
        _, _, calls = self.judge([0, 1, 2, 1, 2, 2])
        self.assertEqual([call.args[0] for call in calls], [["kernel", "scenario"]] * 13)
        sent = [call.kwargs["input"] for call in calls]
        json.loads(sent[0].decode("utf-8"))
        self.assertTrue(sent[1].startswith(b'{"kind": "nothing", '))
        self.assertTrue(sent[5].endswith(b', "x": "\xff"}'))
        with self.assertRaises(UnicodeDecodeError):
            sent[5].decode("utf-8")
        self.assertEqual(json.loads(sent[6])["children"]["grand"]["parent"], "middle")
        self.assertEqual(json.loads(sent[10])["children"]["middle"]["parent"], "grand")


class MoreInputCaseTests(unittest.TestCase):
    """The strict-input judge's limit cases (issue 210) and closed-output cases (issue 207) can fail: a command that
    exits 0 when its answer could not be written, or reads past a limit, is a named mismatch; one ended by the
    operating system is unfinished."""

    # A stand-in for a kernel: it reads its request, tries to write an answer, and then exits as STATUS says, whether
    # or not the answer was written.
    STAND_IN = ("import os, sys\nsys.stdin.buffer.read()\ntry:\n    os.write(1, b'{}\\n')\nexcept OSError:\n"
                "    os._exit(int(sys.argv[1]))\nos._exit(0)\n")

    def stand_in(self, status: int) -> list[str]:
        return [sys.executable, "-c", self.STAND_IN, str(status)]

    def test_a_command_that_exits_0_with_its_answer_unwritten_is_refused(self):
        self.assertEqual(run_input_cases.closed(self.stand_in(0), b"{}"), (0, ""))
        self.assertEqual(run_input_cases.closed(self.stand_in(2), b"{}"), (2, ""))
        closed_names = [name for name, _, _ in run_input_cases.closed_cases("{}", ROOT)]
        self.assertEqual(len(closed_names), 11)
        no_limits = patch.object(run_input_cases, "limit_cases", return_value=[])
        # Answered with a reader; then the stand-in exits 0 with its answer unwritten: every one a named mismatch.
        with no_limits, patch.object(run_input_cases, "ask", return_value=(0, b"{}\n", "", b"")):
            _, rejected, unfinished = run_input_cases.judge_more(self.stand_in(0), "{}")
        self.assertEqual((rejected, unfinished), (closed_names, 0))
        with no_limits, patch.object(run_input_cases, "ask", return_value=(0, b"{}\n", "", b"")):
            _, rejected, unfinished = run_input_cases.judge_more(self.stand_in(1), "{}")
        self.assertEqual((rejected, unfinished), ([], 0))
        # Not answered even with a reader: a non-zero exit with the pipe closed proves nothing, so unfinished.
        for unanswered in ((2, b"", "", b""), (0, b"", "", b""), (None, b"", "ran out of time", b"")):
            with self.subTest(unanswered=unanswered), no_limits, \
                    patch.object(run_input_cases, "ask", return_value=unanswered):
                _, rejected, unfinished = run_input_cases.judge_more(self.stand_in(1), "{}")
            self.assertEqual((rejected, unfinished), ([], 11))

    def test_a_signal_is_unfinished_not_a_refusal(self):
        with patch.object(run_input_cases, "ask", return_value=(0, b"{}\n", "", b"")), \
                patch.object(run_input_cases, "limit_cases", return_value=[]), \
                patch.object(run_input_cases, "closed", return_value=(None, "ended by the system (exit -13)")):
            _, rejected, unfinished = run_input_cases.judge_more(["kernel"], "{}")
        self.assertEqual((rejected, unfinished), ([], 11))

    # A stand-in for a kernel on too-deep input: it reads its request, writes ERROR to standard error and exits STATUS.
    CRASHING = ("import sys\nsys.stdin.buffer.read()\nsys.stderr.write(sys.argv[1])\nsys.stderr.flush()\n"
                "raise SystemExit(int(sys.argv[2]))\n")

    def test_a_crash_on_too_deep_input_is_not_a_refusal(self):
        """A Node stack overflow (exit 1) or a Rust panic (exit 101) on too-deep input was counted as the refusal the
        contract asks for; only the status 2 of input the command could not read, with no crash on standard error, is."""
        cases = [case for case in run_input_cases.limit_cases("{}", ROOT) if case[3] is False]
        names = [name for name, _, _, _ in cases]
        self.assertIn("a scenario nested 100,000 levels deep is refused", names)
        self.assertIn("a path set nested 65 levels deep is refused", names)
        stand_ins = {
            "a Node stack overflow": ("RangeError: Maximum call stack size exceeded\n    at read (/k/json.js:10:5)\n", 1, names),
            "a Rust panic": ("thread 'main' panicked at src/json.rs:10:5:\nindex out of bounds\n", 101, names),
            "a stack overflow caught and reported with status 2": ("error: Maximum call stack size exceeded\n", 2, names),
            "a stack frame alone with status 2": ("error: input refused\r\n    at read (C:\\k\\json.js:10:5)\r\n", 2, names),
            # What a Windows text stream makes of the line ends above: one more carriage return each.
            "a stack frame with doubled carriage returns": ("error: input refused\r\r\n    at read (C:\\k\\json.js:10:5)\r\r\n", 2, names),
            "a Python traceback with status 2": ("Traceback (most recent call last):\n  File \"k.py\"\nRecursionError\n", 2, names),
            "another status with a plain message": ("error: input refused: too-deep\n", 3, names),
            "the stated refusal of the second kernel": ("error: input refused: too-deep\n", 2, []),
            "the stated refusal of the first kernel": ("dodona-kernel: the input is not acceptable JSON: too-deep\n", 2, []),
        }
        for label, (error, status, rejected_names) in stand_ins.items():
            with self.subTest(stand_in=label), patch.object(run_input_cases, "limit_cases", return_value=cases), \
                    patch.object(run_input_cases, "closed_cases", return_value=[]):
                lines, rejected, unfinished = run_input_cases.judge_more(
                    [sys.executable, "-c", self.CRASHING, error, str(status)], "{}")
                self.assertEqual((rejected, unfinished), (rejected_names, 0), lines)

    def test_limit_cases_need_the_exact_answer(self):
        cases = run_input_cases.limit_cases("{}", ROOT)

        def right(command, data):
            if not any(sub == command[-1] and d == data for _, sub, d, _ in cases):
                return 0, b"{}\n", "", b""  # a closed-output request, answered with a reader
            want = next(w for _, sub, d, w in cases if d == data and sub == command[-1])
            if isinstance(want, dict):
                return 0, json.dumps(want).encode(), "", b""
            return (0 if want else 2), b"", "", b""

        with patch.object(run_input_cases, "ask", side_effect=right), \
                patch.object(run_input_cases, "limit_cases", return_value=cases), \
                patch.object(run_input_cases, "closed", return_value=(2, "")):
            _, rejected, unfinished = run_input_cases.judge_more(["kernel"], "{}")
        self.assertEqual((rejected, unfinished), ([], 0))

        def past_every_limit(command, data):
            return 0, b'{"refused": "not-json", "outcome": "refused", "reason": "unknown-file"}', "", b""

        with patch.object(run_input_cases, "ask", side_effect=past_every_limit), \
                patch.object(run_input_cases, "closed", return_value=(2, "")):
            _, rejected, _ = run_input_cases.judge_more(["kernel"], "{}")
        refused = {name for name, _, _, want in cases if want is False or (isinstance(want, dict) and
                   want not in ({"outcome": "refused", "reason": "unknown-file"},))}
        self.assertEqual(set(rejected), refused)
        self.assertIn("a check nested 65 levels deep is bad-input", rejected)
        self.assertIn("a scenario nested 129 levels deep is refused", rejected)
        # The depths on each side of each limit, counted as the wire counts them.
        depth = {name: run_input_cases.json_depth(data) for name, _, data, _ in cases
                 if "100,000" not in name and "80,000" not in name}
        self.assertEqual(depth["a scenario nested 128 levels deep is answered"], 128)
        self.assertEqual(depth["a scenario nested 129 levels deep is refused"], 129)
        self.assertEqual(depth["a ledger read nested 65 levels deep is refused"], 65)
        self.assertEqual(depth["a check nested 64 levels deep is judged on its shape"], 64)
        self.assertEqual(depth["a check nested 65 levels deep is bad-input"], 65)


class KeyVectorJudgeTests(unittest.TestCase):
    """The core-key judge names a completed wrong answer, and never reports a key command that did not finish as one.
    A kernel refuses a preimage with exit 0 and `{"refused": ...}`, so any other exit is no answer (issue 41)."""

    @staticmethod
    def vectors():
        cases = []
        for name in ("core-key.json", "core-key-more.json"):
            data = json.loads((ROOT / "conformance" / "vectors" / name).read_text(encoding="utf-8"))
            cases += [(v["name"], {"core_key": v["core_key"]}) for v in data.get("accept", [])]
            cases += [(v["name"], {"refused": v["reason"]}) for v in data.get("reject", [])]
        return cases

    @staticmethod
    def answered(want, code=0):
        stdout = want if isinstance(want, bytes) else json.dumps(want).encode("utf-8")
        return subprocess.CompletedProcess(["kernel", "key"], code, stdout, b"")

    def right(self):
        return [self.answered(want) for _, want in self.vectors()]

    def judge(self, answers):
        argv = ["run_key_vectors.py", "--", "kernel", "key"]
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_key_vectors.sys, "argv", argv), \
                patch.object(run_key_vectors.subprocess, "run", side_effect=answers) as run:
            code = run_key_vectors.main()
        return code, json.loads(output.getvalue().splitlines()[-1]), run.call_args_list

    def test_every_right_answer_passes(self):
        total = len(self.vectors())
        code, summary, calls = self.judge(self.right())
        self.assertEqual((code, summary), (0, {"vectors": total, "matched": total, "all_matched": True,
                                               "unfinished": 0, "rejected": []}))
        self.assertEqual([call.args[0] for call in calls], [["kernel", "key"]] * total)

    def test_a_completed_wrong_answer_is_a_named_rejection(self):
        cases = self.vectors()
        for wrong in ({}, b"not json", b"", b"\xff", {"refused": "unknown-field"}):
            answers = self.right()
            answers[0] = self.answered(wrong)
            answers[-1] = self.answered({"core_key": "0" * 64})
            with self.subTest(wrong=wrong):
                code, summary, _ = self.judge(answers)
                self.assertEqual((code, summary["unfinished"], summary["all_matched"]), (1, 0, False))
                self.assertEqual(summary["rejected"], [cases[0][0], cases[-1][0]])
                self.assertEqual((summary["vectors"], summary["matched"]), (len(cases), len(cases) - 2))

    def test_a_key_command_that_did_not_finish_is_unfinished_not_a_mismatch(self):
        right = self.right()[0].stdout
        for failure in (FileNotFoundError(), OSError(errno.ENOSPC, "No space left on device"),
                        subprocess.TimeoutExpired("kernel", 30), self.answered(right, -15), self.answered(right, 1),
                        self.answered(b"", 101), self.answered(right, 0xC0000005)):
            for at in (0, -1):
                answers = self.right()
                answers[at] = failure
                with self.subTest(failure=failure, at=at):
                    code, summary, _ = self.judge(answers)
                    self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["all_matched"]), (2, 1, [], False))
                    self.assertEqual(summary["matched"], summary["vectors"] - 1)

    def test_every_key_command_timing_out_is_unfinished(self):
        # What a reviewer saw: every vector timed out, and the judge reported exit 1 with 0 matched.
        code, summary, _ = self.judge([subprocess.TimeoutExpired("kernel", 30)] * len(self.vectors()))
        self.assertEqual(code, 2)
        self.assertEqual((summary["unfinished"], summary["rejected"], summary["matched"]), (len(self.vectors()), [], 0))

    def test_a_mismatch_then_an_unfinished_answer_leaves_the_run_unfinished(self):
        answers = self.right()
        answers[0] = self.answered({})
        answers[1] = subprocess.TimeoutExpired("kernel", 30)
        code, summary, _ = self.judge(answers)
        self.assertEqual((code, summary["unfinished"], summary["all_matched"]), (2, 1, False))
        self.assertEqual(summary["rejected"], [self.vectors()[0][0]])

    def test_vectors_that_cannot_be_read_leave_the_run_unfinished(self):
        with patch.object(pathlib.Path, "read_text", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            code, summary, calls = self.judge([])
        self.assertEqual((code, summary["vectors"], summary["unfinished"], summary["all_matched"], calls), (2, 0, 1, False, []))


class CanonicalVectorJudgeTests(unittest.TestCase):
    """A named mismatch needs a completed, usable canonical answer."""

    @staticmethod
    def vectors():
        vectors = json.loads((ROOT / "conformance" / "vectors" / "canonical.json").read_text(encoding="utf-8"))
        accept = [(v["name"], json.dumps(v["value"], indent=1, ensure_ascii=True).encode("utf-8"),
                   {"canonical": v["canonical"], "sha256": v["sha256"]}) for v in vectors["accept"]]
        reject = [(v["name"], v["text"].encode("utf-8"), {"refused": v["reason"]}) for v in vectors["reject"]]
        return accept + reject

    @staticmethod
    def answered(payload, code=0, stderr=b""):
        stdout = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        return subprocess.CompletedProcess(["kernel", "canonical"], code, stdout, stderr)

    def right(self):
        return [self.answered(want) for _, _, want in self.vectors()]

    def judge(self, answers):
        argv = ["run_vectors.py", "--", "kernel", "canonical"]
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_vectors.sys, "argv", argv), \
                patch.object(run_vectors.subprocess, "run", side_effect=answers) as run:
            code = run_vectors.main()
        lines = output.getvalue().splitlines()
        return code, json.loads(lines[-1]), lines[:-1], run.call_args_list

    def test_disk_full_stdout_cannot_pass_as_an_expected_refusal(self):
        answers = self.right()
        answers[-1] = self.answered(self.vectors()[-1][2], stderr=b"No space left on device")
        code, summary, lines, _ = self.judge(answers)
        self.assertEqual(code, 2)
        self.assertEqual((summary["unfinished"], summary["rejected"]), (1, []))
        self.assertTrue(any(line.startswith("UNFINISHED " + self.vectors()[-1][0]) for line in lines))


    def test_all_existing_vectors_keep_input_bytes_and_exact_answers(self):
        code, summary, _, calls = self.judge(self.right())
        cases = self.vectors()
        self.assertEqual((code, summary), (0, {"vectors": len(cases), "matched": len(cases), "all_matched": True,
                                               "unfinished": 0, "rejected": []}))
        self.assertEqual([call.args[0] for call in calls], [["kernel", "canonical"]] * len(cases))
        self.assertEqual([call.kwargs["input"] for call in calls], [data for _, data, _ in cases])

    def test_valid_wrong_bytes_hash_or_refusal_are_named(self):
        cases = self.vectors()
        at = next(i for i, (name, _, _) in enumerate(cases) if name == "keys are sorted")
        want = cases[at][2]
        value = json.loads(want["canonical"])
        unsorted = json.dumps(dict(reversed(list(value.items()))), ensure_ascii=False, separators=(",", ":"))
        self.assertNotEqual(unsorted, want["canonical"])
        replies = [
            (at, {"canonical": unsorted, "sha256": hashlib.sha256(unsorted.encode("utf-8")).hexdigest()}),
            (at, dict(want, sha256="0" * 64)),
            (-1, {"refused": "wrong reason"}),
        ]
        for index, wrong in replies:
            with self.subTest(index=index, wrong=wrong):
                answers = self.right()
                answers[index] = self.answered(wrong)
                code, summary, lines, _ = self.judge(answers)
                self.assertEqual((code, summary["matched"], summary["unfinished"], summary["rejected"]),
                                 (1, len(cases) - 1, 0, [cases[index][0]]))
                self.assertTrue(any(line.startswith("MISMATCH " + cases[index][0]) for line in lines))

    def test_process_failures_and_unusable_output_are_unfinished(self):
        cases = self.vectors()
        for at in (0, -1):
            want = cases[at][2]
            failures = [
                FileNotFoundError("missing command"), OSError(errno.ENOSPC, "disk full"),
                subprocess.TimeoutExpired("kernel", 30), self.answered(want, -15), self.answered(want, 0xC0000005),
                self.answered(want, 1, b"failed"), self.answered(want, stderr=b"ENOSPC"),
                self.answered(b"not JSON"), self.answered(b""), self.answered(b"\xff"),
                self.answered(["not an answer"]), self.answered({}), self.answered({"canonical": "missing hash"}),
                self.answered(b'{"refused":"x","refused":"y"}'),
            ]
            for failed in failures:
                with self.subTest(at=at, failed=failed):
                    answers = self.right()
                    answers[at] = failed
                    code, summary, lines, _ = self.judge(answers)
                    self.assertEqual((code, summary["matched"], summary["unfinished"], summary["rejected"]),
                                     (2, len(cases) - 1, 1, []))
                    self.assertTrue(any(line.startswith("UNFINISHED " + cases[at][0]) for line in lines))

    def test_an_unfinished_case_takes_precedence_over_a_named_mismatch(self):
        answers = self.right()
        answers[0] = self.answered({"refused": "wrong"})
        answers[-1] = subprocess.TimeoutExpired("kernel", 30)
        code, summary, _, _ = self.judge(answers)
        self.assertEqual((code, summary["unfinished"], summary["rejected"]),
                         (2, 1, [self.vectors()[0][0]]))

    def test_empty_duplicate_and_unreadable_fixtures_launch_nothing(self):
        duplicate = {"name": "same name", "text": "wrong", "reason": "invalid-json"}
        replies = [
            json.dumps({"accept": [], "reject": []}),
            json.dumps({"accept": [], "reject": [duplicate, duplicate]}),
            "{",
            OSError(errno.ENOSPC, "No space left on device"),
        ]
        for reply in replies:
            with self.subTest(reply=reply), patch.object(pathlib.Path, "read_text", side_effect=[reply]):
                code, summary, _, calls = self.judge([])
                self.assertEqual((code, summary["vectors"], summary["matched"], summary["rejected"], calls),
                                 (2, 0, 0, [], []))
                self.assertFalse(summary["all_matched"])


class PathVectorJudgeTests(unittest.TestCase):
    """The path judge keeps incomplete executions separate from named wrong answers."""

    @staticmethod
    def vectors():
        vectors = json.loads((ROOT / "conformance" / "vectors" / "paths.json").read_text(encoding="utf-8"))
        cases = [(f"accept {p!a}", "one", {"hex": p.encode("utf-8").hex()}, {"accepted": True})
                 for p in vectors["accept"]]
        cases.extend((f"reject {v['path']!a}", "one",
                      {"hex": v["path"].encode("utf-8", errors="surrogatepass").hex()}, {"refused": v["reason"]})
                     for v in vectors["reject"])
        cases.extend((f"reject bytes {v['hex']}", "one", {"hex": v["hex"]}, {"refused": v["reason"]})
                     for v in vectors["reject_bytes"])
        cases.extend((f"collision case {v['name']!a}", "many", {"paths": v["paths"]},
                      {"collisions": [v["paths"]] if v["collide"] else []}) for v in vectors["collisions"])
        return cases

    @staticmethod
    def answered(want, code=0, stderr=b""):
        stdout = want if isinstance(want, bytes) else json.dumps(want).encode("utf-8")
        return subprocess.CompletedProcess(["kernel"], code, stdout, stderr)

    def right(self):
        return [self.answered(want) for _, _, _, want in self.vectors()]

    def judge(self, answers):
        argv = ["run_path_vectors.py", "--", "kernel", "one", "many"]
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_path_vectors.sys, "argv", argv), \
                patch.object(run_path_vectors.subprocess, "run", side_effect=answers) as run:
            code = run_path_vectors.main()
        lines = output.getvalue().splitlines()
        return code, json.loads(lines[-1]), lines[:-1], run.call_args_list

    def test_disk_full_stdout_cannot_pass_for_the_expected_pair(self):
        cases = self.vectors()
        index = next(i for i, case in enumerate(cases) if case[0] == "collision case 'plain case'")
        answers = self.right()
        answers[index] = self.answered(cases[index][3], stderr=b"No space left on device")
        code, summary, lines, _ = self.judge(answers)
        self.assertEqual(code, 2)
        self.assertEqual((summary["unfinished"], summary["rejected"]), (1, []))
        self.assertTrue(any(line.startswith("UNFINISHED " + cases[index][0]) for line in lines))


    def test_all_existing_vectors_keep_exact_payloads_and_both_pair_orders(self):
        cases = self.vectors()
        for reverse in (False, True):
            answers = [self.answered({"collisions": [want["collisions"][0][::-1]]})
                       if reverse and want.get("collisions") else self.answered(want) for _, _, _, want in cases]
            code, summary, _, calls = self.judge(answers)
            self.assertEqual((code, summary), (0, {"vectors": len(cases), "matched": len(cases), "all_matched": True,
                                                   "unfinished": 0, "rejected": []}))
            self.assertEqual([call.args[0] for call in calls], [["kernel", sub] for _, sub, _, _ in cases])
            self.assertEqual([call.kwargs["input"] for call in calls],
                             [json.dumps(payload).encode("utf-8") for _, _, payload, _ in cases])

    def test_completed_wrong_answers_keep_distinct_identifiers(self):
        cases = self.vectors()
        named = ("accept ", "reject '", "reject bytes ", "collision case ")
        indices = [next(i for i, case in enumerate(cases) if case[0].startswith(prefix)) for prefix in named]
        wrong = [{"refused": "wrong"}, {"accepted": True}, {"refused": "wrong"},
                 {"collisions": [["unrelated/1", "unrelated/2"]]}]
        answers = self.right()
        for index, reply in zip(indices, wrong, strict=True):
            answers[index] = self.answered(reply)
        code, summary, lines, _ = self.judge(answers)
        names = [cases[index][0] for index in indices]
        self.assertEqual((code, summary["matched"], summary["rejected"], summary["unfinished"]),
                         (1, len(cases) - len(indices), names, 0))
        for name in names:
            self.assertTrue(any(line.startswith(f"MISMATCH {name}: ") for line in lines))

    def test_failed_processes_and_unusable_answers_are_unfinished(self):
        cases = self.vectors()
        for index in (0, -1):
            want = cases[index][3]
            malformed = {"accepted": 1} if index == 0 else {"collisions": [["a", 1]]}
            failures = [FileNotFoundError("missing command"), OSError(errno.ENOSPC, "disk full"),
                        subprocess.TimeoutExpired("kernel", 30), self.answered(want, -15),
                        self.answered(want, 0xC0000005), self.answered(want, 1, b"failure"),
                        self.answered(want, stderr=b"ENOSPC"), self.answered(b"not JSON"),
                        self.answered(b"\xff"), self.answered([]), self.answered({}), self.answered(malformed)]
            for failed in failures:
                with self.subTest(case=cases[index][0], failed=failed):
                    answers = self.right()
                    answers[index] = failed
                    code, summary, lines, _ = self.judge(answers)
                    self.assertEqual((code, summary["matched"], summary["unfinished"], summary["rejected"]),
                                     (2, len(cases) - 1, 1, []))
                    self.assertTrue(any(line.startswith(f"UNFINISHED {cases[index][0]}: ") for line in lines))

    def test_unfinished_takes_precedence_but_retains_completed_names(self):
        answers = self.right()
        answers[0] = self.answered({"accepted": False})
        answers[-1] = subprocess.TimeoutExpired("kernel", 30)
        code, summary, _, _ = self.judge(answers)
        self.assertEqual((code, summary["unfinished"], summary["rejected"]),
                         (2, 1, [self.vectors()[0][0]]))

    def test_empty_duplicate_and_unreadable_fixtures_launch_nothing(self):
        empty = {"accept": [], "reject": [], "reject_bytes": [], "collisions": []}
        duplicate = {"name": "duplicate", "paths": ["a", "A"], "collide": True}
        for source in (json.dumps(empty), json.dumps(dict(empty, collisions=[duplicate, duplicate])),
                       json.dumps(dict(empty, accept=[1])), json.dumps(dict(empty, accept="path")),
                       "{", OSError(errno.ENOSPC, "No space left on device")):
            with self.subTest(source=source), patch.object(pathlib.Path, "read_text", side_effect=[source]):
                code, summary, _, calls = self.judge([])
                self.assertEqual((code, summary["vectors"], summary["matched"], summary["rejected"], calls),
                                 (2, 0, 0, [], []))
                self.assertFalse(summary["all_matched"])


class AttestJudgeTests(unittest.TestCase):
    """The attest judge names a completed wrong grade, and never reports a kernel, signer or fixture that did not finish
    as seven mismatches. A kernel grades the seven records in one `scenario` run that exits 0 (issue 41)."""

    names = ["signed now by the reference signer", "changed after signing", "the result changed after signing",
             "the target changed after signing", "signed without what was judged",
             "signed with a key policy does not list", "one fact left uncovered"]
    right = [{"level": "cross-make", "source": "attested"}] + [{"level": "helper", "source": "declared"}] * 6

    @staticmethod
    def answered(results, code=0):
        stdout = results if isinstance(results, bytes) else json.dumps({"results": results}).encode("utf-8")
        return subprocess.CompletedProcess(["kernel", "scenario"], code, stdout, b"")

    def judge(self, answers):
        argv = ["run_attest_check.py", "--", "kernel", "scenario"]
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_attest_check.sys, "argv", argv), \
                patch.object(run_attest_check.subprocess, "run", side_effect=answers) as run:
            code = run_attest_check.main()
        lines = output.getvalue().splitlines()
        return code, json.loads(lines[-1]), run.call_args_list, lines[:-1]

    def test_every_right_grade_passes(self):
        code, summary, calls, lines = self.judge([self.answered(self.right)])
        self.assertEqual((code, summary), (0, {"cases": 7, "matched": 7, "all_matched": True, "unfinished": 0, "rejected": []}))
        self.assertEqual([call.args[0] for call in calls], [["kernel", "scenario"]])
        sent = json.loads(calls[0].kwargs["input"].decode("utf-8"))
        self.assertEqual((sent["kind"], len(sent["steps"])), ("acts", 7))
        self.assertEqual([line.split(":")[0] for line in lines], [f"match    {name}" for name in self.names])

    def test_a_completed_wrong_grade_is_a_named_rejection(self):
        wrong = [dict(r) for r in self.right]
        wrong[1] = {"level": "cross-make", "source": "attested"}  # vouches for a record changed after signing
        wrong[6] = {"level": "helper", "source": "attested"}
        code, summary, _, lines = self.judge([self.answered(wrong)])
        self.assertEqual((code, summary), (1, {"cases": 7, "matched": 5, "all_matched": False, "unfinished": 0,
                                               "rejected": [self.names[1], self.names[6]]}))
        self.assertTrue(lines[1].startswith(f"MISMATCH {self.names[1]}:"))

    def test_a_malformed_per_case_answer_from_a_completed_kernel_is_a_named_rejection(self):
        short = self.right[:5]
        odd = list(self.right)
        odd[0], odd[3] = "cross-make", None
        for answer, rejected in ((self.answered(short), self.names[5:]), (self.answered(odd), [self.names[0], self.names[3]]),
                                 (self.answered(b"not json"), self.names), (self.answered(b""), self.names),
                                 (self.answered(b'{"results": 5}'), self.names), (self.answered(b"[]"), self.names)):
            with self.subTest(stdout=answer.stdout):
                code, summary, _, _ = self.judge([answer])
                self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["all_matched"]), (1, 0, rejected, False))
                self.assertEqual(summary["matched"], 7 - len(rejected))

    def test_a_kernel_that_did_not_finish_is_unfinished_not_seven_mismatches(self):
        right = self.answered(self.right).stdout
        for failure in (FileNotFoundError(), OSError(errno.ENOSPC, "No space left on device"),
                        subprocess.TimeoutExpired("kernel", 60), self.answered(right, -15), self.answered(right, -9),
                        self.answered(right, 1), self.answered(b"", 101), self.answered(right, 0xC0000005)):
            with self.subTest(failure=failure):
                code, summary, _, lines = self.judge([failure])
                self.assertEqual((code, summary.get("unfinished"), summary.get("rejected"), summary["all_matched"], summary["matched"]),
                                 (2, 7, [], False, 0))
                self.assertFalse(any(line.startswith("MISMATCH") for line in lines))
                self.assertTrue(lines[0].startswith("UNFINISHED"))

    def test_a_signer_or_fixture_that_could_not_finish_is_unfinished(self):
        with patch.object(pathlib.Path, "read_text", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            code, summary, calls, _ = self.judge([])
        self.assertEqual((code, summary, calls), (2, {"cases": 0, "matched": 0, "all_matched": False, "unfinished": 1, "rejected": []}, []))
        with patch.object(run_attest_check.attest, "sign", side_effect=ValueError("no key")):
            code, summary, calls, _ = self.judge([])
        self.assertEqual((code, summary["unfinished"], summary["rejected"], calls), (2, 1, [], []))
        # The kernel answered rightly, and the signer's own check of one record did not finish: that case is unfinished.
        real = run_attest_check.attest.verify
        with patch.object(run_attest_check.attest, "verify",
                          side_effect=lambda record, key: (_ for _ in ()).throw(MemoryError()) if record.get("result") == "refused" else real(record, key)):
            code, summary, _, _ = self.judge([self.answered(self.right)])
        self.assertEqual((code, summary), (2, {"cases": 7, "matched": 6, "all_matched": False, "unfinished": 1, "rejected": []}))

    def test_a_wrong_reference_verdict_is_unfinished_not_a_kernel_mismatch(self):
        # The signer checking its own known fixture and returning the other boolean is a failure of the judge: the kernel
        # graded rightly, so the case shows nothing about it. The same failure twice must not be a named catch.
        real = run_attest_check.attest.verify
        flip_refused = lambda record, key: (not real(record, key)) if record.get("result") == "refused" else real(record, key)
        with patch.object(run_attest_check.attest, "verify", side_effect=flip_refused):
            code, summary, _, lines = self.judge([self.answered(self.right)])
        self.assertEqual((code, summary), (2, {"cases": 7, "matched": 6, "all_matched": False, "unfinished": 1, "rejected": []}))
        self.assertTrue(lines[2].startswith(f"UNFINISHED {self.names[2]}:"))
        self.assertFalse(any(line.startswith("MISMATCH") for line in lines))
        with patch.object(run_attest_check.attest, "verify", side_effect=lambda record, key: not real(record, key)):
            code, summary, _, _ = self.judge([self.answered(self.right)])
        self.assertEqual((code, summary), (2, {"cases": 7, "matched": 0, "all_matched": False, "unfinished": 7, "rejected": []}))
        # A wrong grade on the same case as a wrong reference verdict is still unfinished; a wrong grade elsewhere is named.
        wrong = list(self.right)
        wrong[2] = wrong[6] = {"level": "cross-make", "source": "attested"}
        with patch.object(run_attest_check.attest, "verify", side_effect=flip_refused):
            code, summary, _, _ = self.judge([self.answered(wrong)])
        self.assertEqual((code, summary), (2, {"cases": 7, "matched": 5, "all_matched": False, "unfinished": 1,
                                               "rejected": [self.names[6]]}))

    def test_a_mismatch_with_an_unfinished_signer_check_leaves_the_run_unfinished(self):
        wrong = list(self.right)
        wrong[1] = {"level": "cross-make", "source": "attested"}
        real = run_attest_check.attest.verify
        with patch.object(run_attest_check.attest, "verify",
                          side_effect=lambda record, key: (_ for _ in ()).throw(OSError()) if record.get("result") == "refused" else real(record, key)):
            code, summary, _, _ = self.judge([self.answered(wrong)])
        self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["all_matched"]), (2, 1, [self.names[1]], False))


class HarnessJudgeTests(unittest.TestCase):
    """The harness judge names a completed wrong grade, and reports a kernel that did not finish, or a known-answer control
    or fixture grade that did not hold, as unfinished. The control is its own line, not one of the seven cases (issue 41).
    So is the harness command given a checker that cannot start, judged on the harness alone (issue 215)."""

    right = [{"level": "cross-make", "source": "attested"}, {"level": "tested", "source": "attested"},
             {"level": "apart", "source": "attested"}, {"level": "apart", "source": "attested"}] + [{"level": "helper", "source": "declared"}] * 3

    @staticmethod
    def cases(real_wrong=True, nods_wrong=False, result="agreed"):
        record = lambda rejected: {"result": result, "known_bad": {"rejected_wrong": rejected, "accepted_right": True}}  # noqa: E731
        made = [record(real_wrong)] + [{"result": "agreed"}] * 2 + [record(nods_wrong)] + [{"result": "agreed"}] * 3
        return {}, [(f"case {n}", r, "agreed", "", "") for n, r in enumerate(made)]

    signed = (0, json.dumps({"result": "agreed", "attestation": {}}) + "\n", "")
    refused = (2, "", "harness: the checker did not finish, nothing was signed: FileNotFoundError\n")

    def judge(self, answer, made=None, command=None):
        made = made or self.cases()
        names = [name for name, *_ in made[1]]
        made = (made[0], [(name, r, res, HarnessJudgeTests.right[n]["level"], HarnessJudgeTests.right[n]["source"])
                          for n, (name, r, res, _, _) in enumerate(made[1])])
        argv = ["run_harness_check.py", "--", "kernel", "scenario"]
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_harness_check.sys, "argv", argv), \
                patch.object(run_harness_check, "make_cases", return_value=made), \
                patch.object(run_harness_check, "command_outcomes", side_effect=[command or (self.signed, self.refused)]), \
                patch.object(run_harness_check.subprocess, "run", side_effect=[answer]):
            code = run_harness_check.main()
        lines = output.getvalue().splitlines()
        return code, json.loads(lines[-1]), lines[:-1], names

    @staticmethod
    def answered(results, code=0):
        return subprocess.CompletedProcess(["kernel"], code, json.dumps({"results": results}).encode("utf-8"), b"")

    def test_right_grades_pass_with_the_control_on_its_own_line(self):
        code, summary, lines, _ = self.judge(self.answered(self.right))
        self.assertEqual((code, summary), (0, {"cases": 9, "matched": 9, "all_matched": True, "unfinished": 0, "rejected": []}))
        self.assertTrue(lines[0].startswith(f"match    {run_harness_check.CONTROL}:"))
        self.assertTrue(lines[1].startswith(f"match    {run_harness_check.UNSTARTED}:"))

    def test_a_command_that_signs_for_an_unstarted_checker_is_unfinished(self):
        # The command as it was (issue 215): exit 0 and a signed record for a checker that never started. Also a refusal
        # with a signed record on standard output, a silent refusal, a command that cannot even sign with a checker that
        # starts (so its refusal may be of its arguments), and a command that could not be run at all.
        for command in ((self.signed, self.signed), (self.signed, (2, self.signed[1], self.refused[2])),
                        (self.signed, (2, "", "")), ((2, "", "usage"), self.refused), OSError(errno.ENOSPC, "No space left")):
            with self.subTest(command=command):
                code, summary, lines, _ = self.judge(self.answered(self.right), command=command)
                self.assertEqual((code, summary["cases"], summary["unfinished"], summary["rejected"], summary["matched"]), (2, 9, 1, [], 8))
                self.assertTrue(lines[1].startswith(f"UNFINISHED {run_harness_check.UNSTARTED}:"))

    def test_a_completed_wrong_grade_is_named(self):
        wrong = list(self.right)
        wrong[3] = {"level": "tested", "source": "attested"}  # trusts the checker that agrees with everything
        code, summary, _, names = self.judge(self.answered(wrong))
        self.assertEqual((code, summary["rejected"], summary["unfinished"], summary["matched"]), (1, [names[3]], 0, 8))

    def test_a_kernel_that_did_not_finish_is_unfinished(self):
        for failure in (FileNotFoundError(), OSError(errno.EPIPE, "Broken pipe"), OSError(errno.ENOSPC, "No space left"),
                        subprocess.TimeoutExpired("kernel", 60), self.answered(self.right, -15), self.answered(self.right, 1)):
            with self.subTest(failure=failure):
                code, summary, lines, _ = self.judge(failure)
                # the two cases judged on the harness alone held; the seven kernel cases showed nothing
                self.assertEqual((code, summary["cases"], summary["unfinished"], summary["rejected"], summary["matched"]), (2, 9, 7, [], 2))
                self.assertFalse(any(line.startswith("MISMATCH") for line in lines))

    def test_a_known_control_that_did_not_hold_is_unfinished_not_a_catch(self):
        # A real checker that crashed reads as `refused` on everything; one that agrees with everything but crashed on the
        # known-wrong case looks as if it refused it. Neither is the kernel's doing.
        # A real checker's failed known cases also leave its own record unfinished, so that case is not matched either.
        for made, unfinished, matched in ((self.cases(real_wrong=False), 2, 7), (self.cases(nods_wrong=True), 1, 8)):
            # every case is counted once: matched + rejected + unfinished == cases == 9
            code, summary, lines, _ = self.judge(self.answered(self.right), made)
            self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["matched"]), (2, unfinished, [], matched))
            self.assertTrue(lines[0].startswith("UNFINISHED"))

    def test_a_fixture_grade_that_did_not_hold_is_unfinished(self):
        code, summary, lines, _ = self.judge(self.answered(self.right), self.cases(result="refused"))
        self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["matched"]), (2, 2, [], 7))
        self.assertFalse(any(line.startswith("MISMATCH") for line in lines))

    def test_harness_never_reads_an_unfinished_checker_as_a_refusal(self):
        # A timed-out, failed or verdictless checker raises, in the judge's records and the ordinary command alike, so it
        # cannot pass for a known-wrong rejection (issue 215: the command once read it as `refused`).
        said = lambda code, out: subprocess.CompletedProcess(["checker"], code, out, b"")  # noqa: E731
        for failure in (subprocess.TimeoutExpired("checker", 600), FileNotFoundError(), OSError(errno.EPIPE, "Broken pipe"),
                        said(1, b"refused\n"), said(-9, b""), said(0, b"looks fine\n"), said(0, b"")):
            with self.subTest(failure=failure):
                with patch.object(harness.subprocess, "run", side_effect=[failure]), self.assertRaises(harness.CheckerUnfinished):
                    harness.ask(["checker"], {"work": b"x"}, [])
        for verdict in ("agreed", "refused"):
            with patch.object(harness.subprocess, "run", side_effect=[said(0, f"note\n{verdict}\n".encode())]):
                self.assertEqual(harness.ask(["checker"], {"work": b"x"}, []), verdict)

    def test_records_that_could_not_be_made_are_unfinished(self):
        argv = ["run_harness_check.py", "--", "kernel"]
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_harness_check.sys, "argv", argv), \
                patch.object(run_harness_check, "make_cases", side_effect=OSError(errno.ENOSPC, "No space left")):
            code = run_harness_check.main()
        self.assertEqual((code, json.loads(output.getvalue().splitlines()[-1])["unfinished"]), (2, 1))


class ProviderJudgeTests(unittest.TestCase):
    """The session judge counts only an answer the host completed with exit 0 (issue 41). A host that could not start,
    ran out of time or exited other than 0, a fixture whose transcript or process ids could not be read, a process
    whose state could not be told, and a cleanup that did not take leave the case unfinished. A completed wrong answer,
    a wrong transcript, a completed answer over the deadline plus grace, and a fixture process confirmed still running
    are named mismatches. Every host, process probe and signal is a stand-in: no real process is started or probed."""

    spec = json.loads((ROOT / "conformance" / "provider" / "cases.json").read_text(encoding="utf-8"))
    PID = 4242

    def transcript(self, mode):
        limits = self.spec["limits"]
        echo = "h" + chr(0xE9) + "llo " + chr(0x2603) + " " + chr(1) + chr(0x1F) + " end"
        hello = {"type": "hello", "protocol": ["0.2"], "echo": echo,
                 "limits": {"max_line_bytes": limits["max_line_bytes"], "deadline_ms": limits["deadline_ms"]}}
        request = {"type": "request", "id": "1", "deadline_ms": limits["deadline_ms"], "capability": "decision.index",
                   "body": {"binding": "decisions", "files": []}}
        return "".join(json.dumps(m) + "\n" for m in (hello, request, {"type": "shutdown"}))

    def host(self, override, clock):
        """A stand-in for the host: it records what the fixture would record and answers each case rightly with exit 0,
        unless `override` gives a mode another exit, answer, transcript, pid file, duration or exception."""
        cases = {case["mode"]: case for case in self.spec["cases"]}

        def run(command, **kwargs):
            mode = command[-1]
            case, change = cases[mode], (override or {}).get(mode, {})
            env = kwargs["env"]
            seen, pids = pathlib.Path(env["DODONA_TEST_SEEN"]), pathlib.Path(env["DODONA_TEST_PIDFILE"])
            pid_text = change.get("pids", f"{self.PID}\n")
            if pid_text == "directory":
                pids.mkdir()
            elif pid_text is not None:
                pids.write_text(pid_text, encoding="ascii")
            seen_text = change.get("transcript", self.transcript(mode))
            if seen_text is not None:
                seen.write_text(seen_text, encoding="utf-8")
            clock[0] += change.get("took", 0.1)
            if "raise" in change:
                raise change["raise"]
            answer = {"outcome": case["outcome"], "log_bytes": 0, "log_truncated": case.get("log_truncated", False)}
            if "reason" in case:
                answer["reason"] = case["reason"]
            answer = change.get("answer", answer)
            stdout = answer if isinstance(answer, bytes) else json.dumps(answer).encode("utf-8")
            return subprocess.CompletedProcess(command, change.get("code", 0), stdout, b"")
        return run

    # How the stand-in fixture process behaves after the host returned:
    #   gone         it has exited; no process has its id
    #   cooperative  it is still waiting: it acknowledges the probe, then the stop file, and exits
    #   late         still waiting, but it answers only the stop file
    #   silent       its id is present and nothing ever acknowledges (another process may hold the id)
    #   stubborn     it acknowledges the probe and never stops
    #   unknown      whether the id exists cannot be told, and nothing acknowledges
    def judge(self, override=None, fixture="gone", nonce=None):
        """Run the judge on stand-ins. Returns the exit status, the footer, the other lines, the host calls, and every
        destructive act attempted: a signal other than 0 through os.kill, or any command other than the host."""
        clock = [1000.0]
        envs: list[dict] = []
        destructive: list = []
        host = self.host(override, clock)
        state = {"gone": "gone", "unknown": "unknown"}.get(fixture, "present")

        def run(command, **kwargs):
            if command[:1] != ["host"]:
                destructive.append(command)
                raise OSError("no command but the host is started in these tests")
            envs.append(kwargs["env"])
            return host(command, **kwargs)

        def kill(pid, sig):
            if sig != 0:
                destructive.append(("kill", pid, sig))
            raise AssertionError("no process is probed in these tests")

        def note(env, kind):
            path = pathlib.Path(env["DODONA_TEST_ACK"]) / f"{kind}-{self.PID}"
            if path.parent.is_dir() and not path.exists():
                path.write_text(nonce or env["DODONA_TEST_NONCE"], encoding="ascii")

        def tick(seconds):  # the fixture's own polling, run whenever the judge waits
            clock[0] += seconds
            if not envs:
                return
            env = envs[-1]
            probed, stopped = (pathlib.Path(env[k]).exists() for k in ("DODONA_TEST_PROBE", "DODONA_TEST_STOP"))
            if probed and fixture in ("cooperative", "stubborn"):
                note(env, "alive")
            if probed and fixture == "dir-ack":  # something not a regular file where an acknowledgment belongs
                pathlib.Path(env["DODONA_TEST_ACK"], f"alive-{self.PID}").mkdir(exist_ok=True)
            if stopped and fixture == "after-stop":  # answers the probe only once the stop file exists
                note(env, "alive")
            if stopped and fixture in ("cooperative", "late", "after-stop"):
                note(env, "stopped")

        def look(pid, deadline):
            env = envs[-1]
            if fixture in ("cooperative", "late", "after-stop") and \
                    pathlib.Path(env["DODONA_TEST_ACK"], f"stopped-{pid}").exists():
                return "gone"
            return state

        argv = ["run_provider_cases.py", "--", "host"]
        made = tempfile.mkdtemp
        # `create=True`: the judge before issue 41 had no `observe`, so the first test fails there on its verdict alone.
        with tempfile.TemporaryDirectory() as base, contextlib.redirect_stdout(io.StringIO()) as output, \
                patch.object(run_provider_cases.sys, "argv", argv), \
                patch.object(run_provider_cases.subprocess, "run", side_effect=run) as ran, \
                patch.object(run_provider_cases.os, "kill", side_effect=kill), \
                patch.object(run_provider_cases.tempfile, "mkdtemp",
                             side_effect=lambda suffix=None, prefix=None, dir=None: made(suffix, prefix, base)), \
                patch.object(run_provider_cases.time, "sleep", side_effect=tick), \
                patch.object(run_provider_cases.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(run_provider_cases, "alive", create=True, side_effect=lambda pid: False), \
                patch.object(run_provider_cases, "observe", create=True, side_effect=look) as looked:
            code = run_provider_cases.main()
        lines = output.getvalue().splitlines()
        self.looked = looked.call_args_list
        self.nonces = [env["DODONA_TEST_NONCE"] for env in envs]
        return code, json.loads(lines[-1]), lines[:-1], ran.call_args_list, destructive

    def total(self):
        return len(self.spec["cases"])

    def test_a_host_that_exits_nonzero_with_an_ok_answer_has_not_answered(self):
        # The red of issue 41: exit 1 with {"outcome": "ok"}, a healthy transcript and no process ids was a match.
        # The footer is read with .get, so the old judge fails here on its verdict, not on a missing key.
        code, summary, lines, _, _ = self.judge({"well-behaved": {"code": 1, "answer": {"outcome": "ok"}, "pids": None}})
        self.assertEqual((code, summary.get("unfinished"), summary.get("rejected"), summary.get("all_matched")), (2, 1, [], False))
        self.assertNotIn("match    well-behaved", lines)
        self.assertTrue(any(line.startswith("UNFINISHED well-behaved:") for line in lines))

    def test_the_exit_status_alone_leaves_the_case_unfinished(self):
        # The same, with the fixture's process id recorded and seen gone: only the exit status is wrong.
        for exit_code in (1, 2, -15, -9, 0xC0000005):
            with self.subTest(exit_code=exit_code):
                code, summary, lines, _, _ = self.judge({"well-behaved": {"code": exit_code, "answer": {"outcome": "ok"}}})
                self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["matched"]), (2, 1, [], self.total() - 1))
                self.assertNotIn("match    well-behaved", lines)

    def test_every_right_answer_with_exit_0_passes_each_mode_once(self):
        code, summary, lines, calls, destructive = self.judge()
        total = self.total()
        self.assertEqual((code, summary), (0, {"cases": total, "matched": total, "all_matched": True, "unfinished": 0, "rejected": []}))
        modes = [call.args[0][-1] for call in calls]
        self.assertEqual(modes, [case["mode"] for case in self.spec["cases"]])
        self.assertEqual(len(set(modes)), len(modes))
        self.assertEqual(destructive, [])
        # Intentional refusals a host answers with exit 0 are ordinary matches.
        for mode in ("exits-before-answering", "never-answers", "garbage", "nan-in-an-answer"):
            self.assertIn(f"match    {mode}", lines)

    def test_a_completed_wrong_named_answer_is_a_named_mismatch(self):
        for answer in ({"outcome": "error", "reason": "closed"}, {"outcome": "refused"}, {"outcome": "error", "reason": "deadline"}):
            with self.subTest(answer=answer):
                code, summary, lines, _, _ = self.judge({"well-behaved": {"answer": answer}})
                self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["all_matched"]), (1, 0, ["well-behaved"], False))
                self.assertTrue(any(line.startswith("MISMATCH well-behaved:") for line in lines))
        code, summary, _, _, _ = self.judge({"garbage": {"answer": {"outcome": "error", "reason": "deadline"}}})
        self.assertEqual((code, summary["rejected"]), (1, ["garbage"]))

    def test_exit_0_without_a_readable_json_object_naming_an_outcome_is_unfinished(self):
        for answer in (b"not json", b"", b"[]", b"\xff\xfe", b'{"outcome": NaN}', b'{"reason": "closed"}',
                       b'{"outcome": 1}', b'"ok"', b"{} {}"):
            with self.subTest(answer=answer):
                code, summary, lines, _, _ = self.judge({"well-behaved": {"answer": answer}})
                self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, 1, []))
                self.assertTrue(any(line.startswith("UNFINISHED well-behaved:") for line in lines))

    def test_each_curated_mode_is_its_own_control(self):
        # The curated modes are unchanged, each judged once; a wrong outcome for one mode alone is named as that mode only.
        modes = [case["mode"] for case in self.spec["cases"]]
        self.assertEqual((len(modes), len(set(modes))), (23, 23))
        for case in self.spec["cases"]:
            with self.subTest(mode=case["mode"]):
                flipped = {"outcome": "error", "reason": "closed"} if case["outcome"] == "ok" else {"outcome": "ok"}
                code, summary, _, _, destructive = self.judge({case["mode"]: {"answer": flipped}})
                self.assertEqual((code, summary["rejected"], summary["unfinished"], destructive), (1, [case["mode"]], 0, []))
                self.assertEqual(summary["matched"], len(modes) - 1)

    def test_a_wrong_transcript_from_a_fixture_that_started_is_a_named_mismatch(self):
        code, summary, _, _, _ = self.judge({"well-behaved": {"transcript": ""}})
        self.assertEqual((code, summary["unfinished"], summary["rejected"]), (1, 0, ["well-behaved"]))

    def test_a_completed_answer_over_the_deadline_plus_grace_is_a_named_mismatch(self):
        limits = self.spec["limits"]
        slow = (limits["deadline_ms"] + limits["grace_ms"]) / 1000 + 1
        code, summary, lines, _, _ = self.judge({"never-answers": {"took": slow}})
        self.assertEqual((code, summary["unfinished"], summary["rejected"]), (1, 0, ["never-answers"]))
        self.assertTrue(any(line.startswith("MISMATCH never-answers:") and "over the deadline plus grace" in line for line in lines))
        # Slow and exit 1 is no answer at all.
        code, summary, _, _, _ = self.judge({"never-answers": {"took": slow, "code": 1}})
        self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, 1, []))

    def test_a_host_that_could_not_start_or_ran_out_of_time_is_unfinished(self):
        for failure in (FileNotFoundError(), OSError(errno.ENOSPC, "No space left on device"),
                        subprocess.TimeoutExpired("host", 28)):
            with self.subTest(failure=failure):
                code, summary, lines, _, _ = self.judge({"late": {"raise": failure}})
                self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, 1, []))
                self.assertTrue(any(line.startswith("UNFINISHED late:") for line in lines))

    def test_a_fixture_that_could_not_be_observed_is_unfinished(self):
        broken = {"unparseable transcript": {"transcript": "{not json\n"},
                  "pid file not a number": {"pids": "abc\n"},
                  "pid that would signal a group": {"pids": "0\n"},
                  "negative pid": {"pids": "-1\n"},
                  "init": {"pids": "1\n"},
                  "no pid file": {"pids": None},
                  "empty pid file": {"pids": ""},
                  "unreadable pid file": {"pids": "directory"}}
        for name, change in broken.items():
            with self.subTest(name=name):
                code, summary, lines, _, destructive = self.judge({"wrong-id": change})
                self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, 1, []))
                self.assertEqual(destructive, [])
                # Evidence is kept, and the stop file was still created in `finally`.
                self.assertTrue(any(line.startswith("UNFINISHED wrong-id:") and "kept as evidence" in line for line in lines))
        # An invalid id leads to no process action at all, not even a look, and refuses the whole file.
        too_big = run_provider_cases.PID_MAX + 1
        for pids in ("0\n", "-1\n", "-4242\n", "1\n", "abc\n", f"{too_big}\n", "9" * 30 + "\n", "+4242\n", "4_242\n", "0x10\n", f"{self.PID}\n-5\n", f"{self.PID}\n{too_big}\n"):
            with self.subTest(pids=pids):
                code, summary, _, _, destructive = self.judge({"well-behaved": {"pids": pids}}, fixture="cooperative")
                self.assertEqual((destructive, summary["unfinished"] >= 1), ([], True))
                self.assertNotIn("well-behaved", summary["rejected"])
                self.assertTrue(all(call.args[0] == self.PID for call in self.looked))  # only the other cases' valid id
                self.assertTrue(self.looked)

    def test_pid_validation_is_strict_and_in_the_platforms_range(self):
        valid = run_provider_cases.valid_pid
        self.assertEqual(valid("4242"), 4242)
        self.assertEqual(valid(str(run_provider_cases.PID_MAX)), run_provider_cases.PID_MAX)
        for text in ("0", "1", "-1", "-4242", "+4242", " 4242", "4242 ", "4_242", "0x10", "٤٢", "",
                     str(run_provider_cases.PID_MAX + 1), "9" * 11, "9" * 400, str(os.getpid())):
            with self.subTest(text=text):
                self.assertIsNone(valid(text))
        self.assertEqual(run_provider_cases.PID_MAX, 0xFFFFFFFF if sys.platform == "win32" else 0x7FFFFFFF)
        # The observer refuses an unvalidated id itself, before any system call.
        with patch.object(run_provider_cases, "exists_posix") as posix, patch.object(run_provider_cases, "exists_windows") as win:
            for pid in (-5, 0, 1, run_provider_cases.PID_MAX + 1, 1 << 80):
                self.assertEqual(run_provider_cases.observe(pid, 0.0), "unknown")
            self.assertEqual((posix.call_args_list, win.call_args_list), ([], []))

    def test_an_id_written_twice_is_one_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "pids"
            path.write_text(f"{self.PID}\n{self.PID}\n4343\n", encoding="ascii")
            self.assertEqual(run_provider_cases.read_pids(path), [self.PID, 4343])
        code, summary, _, _, _ = self.judge({"well-behaved": {"pids": f"{self.PID}\n{self.PID}\n"}})
        self.assertEqual((code, summary["unfinished"]), (0, 0))

    def test_special_files_are_quarantined_not_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = pathlib.Path(tmp)
            real = folder / "real"
            real.write_bytes(b"4242\n")
            big = folder / "big"
            big.write_bytes(b"1" * (run_provider_cases.LIMITS["pids"] + 1))
            (folder / "dir").mkdir()
            kinds = ["dir", "big"]
            try:
                os.symlink(real, folder / "link")
                kinds.append("link")
            except (OSError, NotImplementedError):
                pass  # no symbolic links here
            if hasattr(os, "mkfifo"):
                os.mkfifo(folder / "fifo")  # never opened: a pipe would block a reader
                kinds.append("fifo")
            for kind in kinds:
                with self.subTest(kind=kind), self.assertRaises(run_provider_cases.Unobserved):
                    run_provider_cases.read_private(folder / kind, run_provider_cases.LIMITS["pids"])
            self.assertIsNone(run_provider_cases.read_private(folder / "absent", 10))
            self.assertEqual(run_provider_cases.read_private(real, 10), b"4242\n")
        # An acknowledgment that is not a regular file is not one.
        code, summary, lines, _, destructive = self.judge(fixture="dir-ack")
        self.assertEqual((code, summary["rejected"], destructive), (2, [], []))
        self.assertTrue(all("not a regular file" in line for line in lines))

    def test_each_case_has_its_own_nonce(self):
        self.judge()
        self.assertEqual(len(set(self.nonces)), self.total())
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{32}", nonce) for nonce in self.nonces))

    def test_an_acknowledgment_made_after_the_stop_is_not_survival_seen_before_it(self):
        code, summary, lines, _, destructive = self.judge(fixture="after-stop")
        self.assertEqual((code, summary["rejected"], summary["unfinished"], destructive), (2, [], self.total(), []))
        self.assertTrue(all("not before cleanup" in line for line in lines))

    def test_a_missing_transcript_is_unfinished_not_a_mismatch(self):
        # Every mode records hello first, and no case declares an absent transcript, so absence is no observation.
        for mode in ("well-behaved", "exits-before-answering", "never-answers"):
            with self.subTest(mode=mode):
                code, summary, lines, _, _ = self.judge({mode: {"transcript": None}})
                self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, 1, []))
                self.assertTrue(any(line.startswith(f"UNFINISHED {mode}:") and "missing" in line for line in lines))
        self.assertFalse(any(case.get("transcript") == "absent" for case in self.spec["cases"]))

    def test_a_survivor_that_acknowledges_before_cleanup_is_named_and_stopped_without_a_signal(self):
        code, summary, lines, _, destructive = self.judge(fixture="cooperative")
        self.assertEqual((code, summary["unfinished"], summary["matched"]), (1, 0, 0))
        self.assertEqual(summary["rejected"], [case["mode"] for case in self.spec["cases"]])
        self.assertTrue(lines[0].startswith("MISMATCH well-behaved:") and "still running" in lines[0])
        self.assertEqual(destructive, [])

    def test_a_survivor_shown_only_by_the_later_stop_acknowledgment_is_unfinished(self):
        code, summary, lines, _, destructive = self.judge(fixture="late")
        self.assertEqual((code, summary["unfinished"], summary["rejected"], destructive), (2, self.total(), [], []))
        self.assertTrue(all("not before cleanup" in line for line in lines))

    def test_an_acknowledgment_of_another_run_is_not_this_ones(self):
        code, summary, lines, _, destructive = self.judge(fixture="cooperative", nonce="0" * 32)
        self.assertEqual((code, summary["unfinished"], summary["rejected"], destructive), (2, self.total(), [], []))
        self.assertTrue(all("not this case's" in line for line in lines))

    def test_uncertainty_is_never_a_pass_and_never_a_signal(self):
        # An id that is present and never acknowledges (perhaps another program's now), one whose existence cannot be
        # told, and a survivor that ignores the stop file: each case is unfinished, kept, and nothing is signalled.
        for fixture, said in (("silent", "never acknowledged"), ("unknown", "never acknowledged"),
                              ("stubborn", "nothing was signalled")):
            with self.subTest(fixture=fixture):
                code, summary, lines, calls, destructive = self.judge(fixture=fixture)
                self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, self.total(), []))
                self.assertEqual((destructive, len(calls)), ([], self.total()))
                self.assertTrue(all(said in line and "kept as evidence" in line for line in lines))

    def test_every_wait_ends_by_one_deadline(self):
        # The stand-in clock moves only when the judge sleeps: a wait that ignored the deadline would never end.
        for fixture in ("silent", "stubborn", "unknown"):
            with self.subTest(fixture=fixture):
                self.judge(fixture=fixture)
                self.assertLessEqual(len(self.looked), self.total() * 2 * int(run_provider_cases.OBSERVE_SECONDS / run_provider_cases.POLL + 2))

    def test_the_stop_file_is_created_even_when_observation_fails(self):
        made = []
        real = run_provider_cases.create

        def create(path, text):
            made.append(path.name)
            return real(path, text)
        with patch.object(run_provider_cases, "read_transcript", side_effect=RuntimeError("observation broke")), \
                patch.object(run_provider_cases, "create", side_effect=create):
            with self.assertRaises(RuntimeError):
                self.judge()
        self.assertEqual(made, ["stop"])

    def test_marker_files_are_created_only_if_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "stop"
            self.assertIsNone(run_provider_cases.create(path, "n"))
            self.assertIsNotNone(run_provider_cases.create(path, "other"))
            self.assertEqual(path.read_text(encoding="ascii"), "n")

    def test_a_folder_that_cannot_be_removed_is_unfinished(self):
        real = run_provider_cases.shutil.rmtree

        def stuck(path, *args, **kwargs):  # removes the folder, so the test leaves nothing behind, and reports a failure
            real(path, *args, **kwargs)
            if "dodona-provider-case-" in str(path):  # the test's own folder is removed without complaint
                raise OSError(errno.EBUSY, "Device or resource busy")
        with patch.object(run_provider_cases.shutil, "rmtree", side_effect=stuck):
            code, summary, _, _, _ = self.judge()
        self.assertIs(run_provider_cases.shutil.rmtree, real)
        self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, self.total(), []))

    def test_a_mismatch_then_an_unfinished_case_leaves_the_run_unfinished(self):
        code, summary, _, _, _ = self.judge({"well-behaved": {"answer": {"outcome": "error", "reason": "closed"}},
                                             "garbage": {"code": 1}})
        self.assertEqual((code, summary["unfinished"], summary["rejected"], summary["all_matched"]), (2, 1, ["well-behaved"], False))
        self.assertEqual(summary["matched"], self.total() - 2)

    def test_cases_that_cannot_be_read_leave_the_run_unfinished(self):
        with patch.object(pathlib.Path, "read_text", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            code, summary, _, calls, _ = self.judge()
        self.assertEqual((code, summary, calls), (2, {"cases": 0, "matched": 0, "all_matched": False, "unfinished": 1, "rejected": []}, []))

    @staticmethod
    def ps(code, stdout=""):
        return unittest.mock.Mock(return_value=subprocess.CompletedProcess(["ps"], code, stdout, ""))

    def test_the_posix_existence_probe_only_asks(self):
        # Signal 0, then `ps -o stat=` for the one valid id; only a clearly reported Z is an exit.
        deadline = 2000.0
        cases = {
            "no such process": (ProcessLookupError(), None, "gone"),
            "the probe failed": (OSError(errno.EINVAL, "Invalid argument"), None, "unknown"),
            "running": (None, self.ps(0, "S\n"), "present"),
            "running, another user's": (PermissionError(), self.ps(0, "Ss+\n"), "present"),
            "zombie": (None, self.ps(0, "Z\n"), "gone"),
            "zombie with flags": (None, self.ps(0, "Z+\n"), "gone"),
            "ps found nothing": (None, self.ps(1, ""), "unknown"),
            "ps said nothing": (None, self.ps(0, "\n"), "unknown"),
            "ps said two things": (None, self.ps(0, "S Z\n"), "unknown"),
            "ps said something unexpected": (None, self.ps(0, "?\n"), "unknown"),
            "ps said a header": (None, self.ps(0, "STAT\nZ\n"), "unknown"),
            "ps is missing": (None, unittest.mock.Mock(side_effect=FileNotFoundError()), "unknown"),
            "ps timed out": (None, unittest.mock.Mock(side_effect=subprocess.TimeoutExpired("ps", 1)), "unknown"),
        }
        for name, (effect, ps, want) in cases.items():
            with self.subTest(name=name), patch.object(run_provider_cases.time, "monotonic", return_value=1999.5):
                kill = unittest.mock.Mock(side_effect=[effect])
                ps = ps or unittest.mock.Mock(side_effect=AssertionError("ps must not run"))
                self.assertEqual(run_provider_cases.exists_posix(self.PID, deadline, kill=kill, run=ps), want)
                self.assertEqual(kill.call_args_list, [unittest.mock.call(self.PID, 0)])  # signal 0 only, ever
                for call in ps.call_args_list:
                    self.assertEqual(call.args[0], ["ps", "-o", "stat=", "-p", str(self.PID)])
                    self.assertLessEqual(call.kwargs["timeout"], 0.5)  # what is left of the case's deadline
        # Past the deadline, `ps` is not started at all and the state is unknown.
        late = unittest.mock.Mock(side_effect=AssertionError("ps must not run"))
        with patch.object(run_provider_cases.time, "monotonic", return_value=2000.0):
            self.assertEqual(run_provider_cases.exists_posix(self.PID, deadline, kill=unittest.mock.Mock(), run=late), "unknown")
        self.assertEqual(late.call_args_list, [])

    def test_the_judge_has_no_way_to_signal_a_recorded_process(self):
        # Cleanup is the fixture's own: the stop file. No signalling helper and no command-line heuristic; `ps` asks
        # only for the state of one validated id.
        for name in ("end", "end_posix", "SIGKILL", "observe_posix", "FIXTURE_COMMANDS"):
            self.assertFalse(hasattr(run_provider_cases, name), name)
        source = (ROOT / "tools" / "run_provider_cases.py").read_text(encoding="utf-8")
        for word in ("SIGKILL", "SIGTERM", "taskkill", "TerminateProcess", "killpg", ".kill(", ".terminate(",
                     "command=", "-ww", "args="):
            self.assertNotIn(word, source)
        self.assertEqual(source.count('"ps"'), 1)
        self.assertIn('["ps", "-o", "stat=", "-p", str(pid)]', source)
        self.assertEqual(source.count("subprocess.run("), 1)  # the host; `ps` runs through the injected `run`
        fixture = (ROOT / "conformance" / "provider" / "misbehaving_provider.py").read_text(encoding="utf-8")
        self.assertNotIn("time.sleep(600)", fixture)
        for name in ("DODONA_TEST_STOP", "DODONA_TEST_PROBE", "DODONA_TEST_ACK", "DODONA_TEST_NONCE", '"x"'):
            self.assertIn(name, fixture)


class CheckHostJudgeTests(unittest.TestCase):
    def test_a_witness_names_the_check_case_as_the_judge_prints_it(self):
        # The planter matches a witness whole; a bare mode never equals "mode (run) [id]" (#366, issue 335).
        import run_check_cases
        case = {"mode": "a-mode", "run": "exited", "outcome": "refused", "reason": "bad-manifest", "runs": 0}
        label = f"a-mode (exited) [{run_check_cases.case_id(case)}]"
        good = [{"name": "plant", "witness": f"run_check_cases: {label}"},
                {"name": "other judge", "witness": "run_provider_cases: a-mode"}]
        self.assertEqual(check_case_witness_problems(good, [case]), [])
        for bad in ({"name": "plant", "witness": "run_check_cases: a-mode"},
                    {"name": "plant", "model_witnesses": {"m": "run_check_cases: a-mode (exited) [0000000000000000]"}}):
            with self.subTest(bad=bad):
                self.assertEqual(len(check_case_witness_problems([bad], [case])), 1)

    """The host-check judge (tools/run_check_cases.py) judges only an answer the host completed with exit 0 (issue 41).
    A host that exited other than 0 after printing a valid refusal, could not start or ran out of time, printed no
    JSON object, or left records that cannot be read is unfinished, never a match or a mismatch. A completed wrong
    answer is a mismatch named in `rejected` by its label and content digest. Only the ten curated preflight refusals
    may leave no transcript and no process id. Every host is a stand-in: no process is started, probed or signalled.
    The stand-in also answers the judge before issue 41, which started the host through Popen and a pipe."""

    spec = json.loads((ROOT / "conformance" / "provider" / "check-cases.json").read_text(encoding="utf-8"))
    TRUSTED = ("bad-input", "unknown-file")

    def preflight(self):
        """The trusted preflight rows, from the curated expectation alone."""
        return [i for i, c in enumerate(self.spec["cases"])
                if c.get("outcome") == "refused" and c.get("reason") in self.TRUSTED and c.get("runs") == 0]

    @staticmethod
    def label(case):
        return f"{case['mode']} ({case['run']}) [{run_check_cases.case_id(case)}]"

    def judge(self, cases, override=None, platform=None):
        """Run the judge on `cases` with a stand-in host. `override` maps a case's index in `cases` to another exit
        code, standard output, transcript, run record or pid file (None removes the file), or an exception."""
        override = override or {}
        platform = platform or sys.platform
        order = [i for i, c in enumerate(cases) if platform not in c.get("not_on", [])]
        sent: list = []
        destructive: list = []
        self.pipes = []

        def behave(env, given):
            i = order[len(sent)]
            sent.append(given)
            case, change = cases[i], override.get(i, {})
            for name, key in (("transcript", "DODONA_TEST_SEEN"), ("runs", "DODONA_EXECUTOR_RECORD"),
                              ("pids", "DODONA_TEST_PIDFILE")):
                if name in change:
                    path = pathlib.Path(env[key])
                    if change[name] is None:
                        path.unlink()
                    else:
                        path.write_text(change[name], encoding="utf-8")
            if "raise" in change:
                raise change["raise"]
            right = {k: case[k] for k in ("outcome", "verdict", "reason") if k in case}
            return change.get("code", 0), change.get("stdout", json.dumps(right).encode("utf-8"))

        def run(command, **kwargs):
            if command != ["host"]:
                destructive.append(command)
                raise OSError("no command but the host is started in these tests")
            self.pipes.append(subprocess.PIPE in (kwargs.get("stdin"), kwargs.get("stdout")) or "input" in kwargs)
            given = kwargs["stdin"].read() if hasattr(kwargs.get("stdin"), "read") else kwargs.get("input")
            code, stdout = behave(kwargs["env"], given)
            if hasattr(kwargs.get("stdout"), "write"):
                kwargs["stdout"].write(stdout)
                stdout = None
            return subprocess.CompletedProcess(command, code, stdout, None)

        class Popen:  # how the judge before issue 41 started the host
            def __init__(self, command, **kwargs):
                if command != ["host"]:
                    destructive.append(command)
                    raise OSError("no command but the host is started in these tests")
                self.env, self.returncode = kwargs["env"], None

            def communicate(self, input=None, timeout=None):
                self.returncode, stdout = behave(self.env, input)
                return stdout, None

            def kill(self):
                destructive.append(("kill", "host"))

        def kill(pid, sig):
            if sig != 0:
                destructive.append(("kill", pid, sig))
            raise ProcessLookupError()

        made = tempfile.mkdtemp
        fake_sys = types.SimpleNamespace(platform=platform, argv=["run_check_cases.py", "--", "host"],
                                         executable=sys.executable, path=sys.path)
        with tempfile.TemporaryDirectory() as base, tempfile.TemporaryDirectory() as kit:
            pathlib.Path(kit, "check-cases.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as output, \
                    patch.object(run_check_cases, "sys", fake_sys), \
                    patch.object(run_check_cases, "KIT", pathlib.Path(kit)), \
                    patch.object(run_check_cases.subprocess, "run", side_effect=run), \
                    patch.object(run_check_cases.subprocess, "Popen", Popen), \
                    patch.object(run_check_cases.os, "kill", side_effect=kill), \
                    patch.object(run_check_cases.tempfile, "mkdtemp",
                                 side_effect=lambda suffix=None, prefix=None, dir=None: made(suffix, prefix, base)), \
                    patch.object(run_check_cases.time, "sleep", side_effect=lambda seconds: None), \
                    patch.object(run_provider_cases, "observe", side_effect=lambda pid, deadline: "gone"):
                code = run_check_cases.main()
        lines = output.getvalue().splitlines()
        return code, json.loads(lines[-1]), lines[:-1], sent, destructive

    def only_preflight(self):
        return [self.spec["cases"][i] for i in self.preflight()]

    def test_the_census_is_the_curated_one(self):
        cases = self.spec["cases"]
        pre = self.preflight()
        self.assertEqual(len(cases), 145)
        self.assertEqual(sorted(cases[i]["reason"] for i in pre), ["bad-input"] * 8 + ["unknown-file"] * 2)
        self.assertEqual(sum("win32" in c.get("not_on", []) for c in cases), 3)
        # The judge's own preflight is read from the curated case alone, and names exactly these ten.
        self.assertEqual([i for i, c in enumerate(cases) if run_check_cases.preflight(c)], pre)
        self.assertFalse(run_check_cases.preflight(dict(cases[pre[0]], outcome="verdict")))
        self.assertFalse(run_check_cases.preflight(dict(cases[pre[0]], runs=1)))
        # Every case has its own stable identifier of its whole content, beside its readable label.
        ids = [run_check_cases.case_id(c) for c in cases]
        self.assertEqual(len(set(ids)), len(cases))
        self.assertEqual(ids, [run_check_cases.case_id(json.loads(json.dumps(c))) for c in cases])

    def test_a_replayed_continuation_has_both_native_witnesses(self):
        cases = [case for case in self.spec["cases"] if case["mode"] == "replays-a-continuation-id"]
        self.assertEqual(len(cases), 1)
        case = cases[0]
        self.assertEqual((case["outcome"], case["reason"], case["runs"]), ("refused", "wrong-id", 2))
        self.assertEqual(case["distinct_run_keys"], 2)
        for directory, judge in (("kernel", "host-check-judge"), ("kernel2", "run_check_cases")):
            with self.subTest(kernel=directory):
                defects = json.loads((ROOT / directory / "defects.json").read_text(encoding="utf-8"))["defects"]
                self.assertIn(f"{judge}: {self.label(case)}", [entry.get("witness") for entry in defects])

    def test_valid_refusals_with_exit_0_match_and_the_report_is_typed(self):
        code, summary, lines, _, destructive = self.judge(self.only_preflight())
        self.assertEqual((code, summary), (0, {"cases": 10, "judged": 10, "skipped": 0, "matched": 10,
                                               "all_matched": True, "unfinished": 0, "rejected": []}))
        self.assertEqual(lines, [f"match    {self.label(c)}" for c in self.only_preflight()])
        self.assertEqual(destructive, [])

    def test_a_valid_refusal_with_a_nonzero_exit_is_unfinished(self):
        # The red of issue 41 here: a valid refusal printed by a host that exited 1 was a match.
        for exit_code in (1, 2, -9, 0xC0000005):
            with self.subTest(exit_code=exit_code):
                code, summary, lines, _, _ = self.judge(self.only_preflight(), {0: {"code": exit_code}})
                self.assertEqual((code, summary.get("unfinished"), summary.get("rejected"), summary.get("matched")),
                                 (2, 1, [], 9))
                self.assertTrue(lines[0].startswith("UNFINISHED "))

    def test_exit_0_without_a_json_object_naming_an_outcome_is_unfinished(self):
        for stdout in (b"not json", b"", b"[]", b"\xff\xfe", b'{"outcome": NaN}', b'{"reason": "bad-input"}',
                       b'{"outcome": 1}', b"{} {}", b"x" * (run_check_cases.ANSWER_LIMIT + 1)):
            with self.subTest(stdout=stdout[:20]):
                code, summary, lines, _, _ = self.judge(self.only_preflight(), {0: {"stdout": stdout}})
                self.assertEqual((code, summary.get("unfinished"), summary.get("rejected")), (2, 1, []))
                self.assertTrue(lines[0].startswith("UNFINISHED "))

    def test_a_completed_wrong_answer_is_a_named_mismatch(self):
        cases = self.only_preflight()
        for answer in ({"outcome": "refused", "reason": "closed"}, {"outcome": "verdict", "verdict": "passed"}):
            with self.subTest(answer=answer):
                code, summary, lines, _, _ = self.judge(cases, {0: {"stdout": json.dumps(answer).encode("utf-8")}})
                self.assertEqual((code, summary.get("unfinished"), summary.get("rejected"), summary.get("matched")),
                                 (1, 0, [self.label(cases[0])], 9))
                self.assertTrue(lines[0].startswith(f"MISMATCH {self.label(cases[0])}: "))

    def test_a_host_that_could_not_start_or_ran_out_of_time_is_unfinished(self):
        for failure in (FileNotFoundError(), OSError(errno.ENOSPC, "No space left on device"),
                        subprocess.TimeoutExpired("host", run_check_cases.HOST_SECONDS)):
            with self.subTest(failure=failure):
                code, summary, _, _, destructive = self.judge(self.only_preflight(), {0: {"raise": failure}})
                self.assertEqual((code, summary.get("unfinished"), summary.get("rejected")), (2, 1, []))
                self.assertEqual(destructive, [])

    def test_records_that_cannot_be_read_are_unfinished(self):
        cases = self.only_preflight()
        for name, change in {"malformed run record": {"runs": "{not json\n"},
                             "run record not objects": {"runs": "[1]\n"},
                             "run record removed": {"runs": None},
                             "malformed transcript": {"transcript": "{not json\n"},
                             "transcript removed": {"transcript": None},
                             "pid file not ids": {"pids": "abc\n"},
                             "pid file removed": {"pids": None}}.items():
            with self.subTest(name=name):
                code, summary, lines, _, _ = self.judge(cases, {0: change})
                self.assertEqual((code, summary.get("unfinished"), summary.get("rejected")), (2, 1, []))
                self.assertTrue(lines[0].startswith("UNFINISHED ") and "kept as evidence" in lines[0])

    def test_only_a_trusted_preflight_may_leave_no_checker_record(self):
        # A case the host must take to the provider, answered rightly but with no transcript and no process id:
        # the checker was never seen, so nothing about the host follows. The old judge called it a mismatch.
        others = [c for i, c in enumerate(self.spec["cases"]) if i not in self.preflight()][:3]
        code, summary, lines, _, _ = self.judge(others)
        self.assertEqual((code, summary.get("unfinished"), summary.get("rejected")), (2, 3, []))
        self.assertTrue(all(line.startswith("UNFINISHED ") for line in lines))
        # A preflight case whose answer is wrong is judged on its curated expectation, not on what was answered.
        wrong = json.dumps({"outcome": "verdict", "verdict": "passed"}).encode("utf-8")
        code, summary, _, _, _ = self.judge(self.only_preflight(), {0: {"stdout": wrong}})
        self.assertEqual((code, summary.get("unfinished")), (1, 0))

    def test_the_whole_census_on_each_platform(self):
        total = len(self.spec["cases"])
        for platform, skipped in (("linux", 0), ("darwin", 0), ("win32", 3)):
            with self.subTest(platform=platform):
                code, summary, lines, sent, destructive = self.judge(self.spec["cases"], platform=platform)
                judged = total - skipped
                self.assertEqual((summary.get("cases"), summary.get("judged"), summary.get("skipped")),
                                 (total, judged, skipped))
                self.assertEqual((len(sent), destructive), (judged, []))
                self.assertEqual(summary["matched"] + summary["unfinished"] + len(summary["rejected"]), judged)
                self.assertEqual((summary["matched"], summary["unfinished"], code), (10, judged - 10, 2))
                self.assertEqual(sum(line.startswith("skip     ") for line in lines), skipped)

    def test_the_exact_text_is_given_through_private_files_not_pipes(self):
        index = next(i for i, c in enumerate(self.spec["cases"]) if "input_text" in c)
        case = self.spec["cases"][index]
        _, _, _, sent, _ = self.judge([case])
        self.assertEqual((sent, self.pipes), ([case["input_text"].encode("utf-8")], [False]))

    def test_the_judge_has_no_way_to_signal_a_recorded_process(self):
        source = (ROOT / "tools" / "run_check_cases.py").read_text(encoding="utf-8")
        for word in ("os.kill", "SIGKILL", "SIGTERM", "taskkill", "tasklist", "TerminateProcess", "killpg", ".kill(",
                     ".terminate(", "Popen", "communicate", "PIPE"):
            self.assertNotIn(word, source)
        self.assertEqual(source.count("subprocess.run("), 1)  # the host, ended on timeout through its own handle
        self.assertFalse(hasattr(run_check_cases, "alive"))
        # The probe and stop are the provider judge's own, not a copy.
        self.assertIn("observing.watch_fixture(", source)
        self.assertNotIn("PROBE_SECONDS", source)
        for fixture in ("misbehaving_checker.py", "fake_executor.py"):
            text = (ROOT / "conformance" / "provider" / fixture).read_text(encoding="utf-8")
            self.assertIn("from misbehaving_provider import POLL", text)
            self.assertNotIn("time.sleep(6", text)  # the processes left behind wait cooperatively, not by a bare sleep
        # Every intentional wait of the checker answers the stop file; the executor's `slow` report delay is its own.
        checker = (ROOT / "conformance" / "provider" / "misbehaving_checker.py").read_text(encoding="utf-8")
        self.assertNotIn("time.sleep(", checker)


class PlantJsTests(unittest.TestCase):
    """Keep the standalone JavaScript runner tests registered in hosted CI."""

    command = "run: node --test kernel2/test-plant.js"

    def registered(self, workflow: str) -> bool:
        job = re.search(r"(?ms)^  checks:[ \t]*\n(.*?)(?=^  [\w-]+:[ \t]*$|\Z)", workflow)
        if job is None:
            return False
        steps = re.split(r"(?m)^      - ", job[1])[1:]
        for step in steps:
            if re.search(r"(?m)^\s*run: cargo build\b", step):
                break
            if self.command in [line.strip() for line in step.splitlines()]:
                conditions = re.findall(r"(?m)^\s*if: *(\S.*)", step)
                return (conditions == ["${{ matrix.part != 'project' }}"]
                        and not re.search(r"(?m)^\s*continue-on-error:", step))
        return False

    def test_plant_js_cases_run_on_the_hosted_matrix(self):
        self.assertTrue((ROOT / "kernel2" / "test-plant.js").is_file())
        workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
        self.assertTrue(self.registered(workflow))
        for replacement in ("run: node --test kernel2/test.js",
                            "if: matrix.os == 'ubuntu-26.04'\n        " + self.command,
                            "if: ${{ matrix.part != 'kernel' }}\n        " + self.command,
                            "continue-on-error: true\n        " + self.command):
            with self.subTest(replacement=replacement):
                self.assertFalse(self.registered(workflow.replace(self.command, replacement)))


class StatusJudgeTests(unittest.TestCase):
    """A project status mismatch requires three completed processes and a sound reference premise."""

    def test_a_fixture_folder_a_stopping_provider_still_holds_is_removed_when_it_lets_go(self):
        """A provider the judge has told to stop says so a moment before its process is gone, and on Windows a
        folder a process stands in cannot be removed: the judge's own control (a status command that never ends
        its provider) failed there with the removal's error. Removal is tried again; one that never succeeds is
        still an error."""
        class Held:
            def __init__(self, refusals):
                self.refusals, self.calls = refusals, 0

            def cleanup(self):
                self.calls += 1
                if self.calls <= self.refusals:
                    raise PermissionError(13, "the process cannot access the file because it is being used by another process")

        held = Held(2)
        run_status_cases.remove_fixture(held, wait=5, pause=0.01)
        self.assertEqual(held.calls, 3)
        never = Held(10 ** 9)
        with self.assertRaises(PermissionError):
            run_status_cases.remove_fixture(never, wait=0.2, pause=0.01)
        self.assertGreater(never.calls, 1)

    case = {"name": "an empty ledger has a report", "files": {}, "providers": {}, "ledgers": [], "policy": {}, "expect": {}}
    reference = {"judged": {"kind": "status", "name": "this-project", "self": {}, "policy": {"min_hard_gates": 1},
                            "obligations": {}, "intents": {}, "steps": [{}]},
                 "coverage": {"intents": {}, "thinnest": {}}, "ledger": {},
                 "not_served": [], "not_checkable": [], "policy_not_applied": [], "policy_source": "policy",
                 "project_doubts": []}
    report = {"obligations": {}, "intents": {}, "project": {"status": "nothing-required"}, "rejected": 0}
    right = dict(reference, report=report, project_status="nothing-required")

    @staticmethod
    def answered(payload, code=0, stderr=b""):
        return subprocess.CompletedProcess([], code, json.dumps(payload).encode("utf-8"), stderr)

    def exercise(self, answers, cases=None, variants=None):
        argv = ["run_status_cases.py", "--jobs", "1", "--kernel", "peer", "--", "kernel", "status"]
        if variants is not None:
            argv.insert(1, "--variants")
        cases = [self.case] if cases is None else cases
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_status_cases.sys, "argv", argv), \
                patch.object(run_status_cases, "CASES") as spec, patch.object(run_status_cases, "variants") as generated, \
                patch.object(run_status_cases.subprocess, "run", side_effect=answers):
            spec.read_text.return_value = json.dumps({"cases": cases, "site": {}})
            generated.return_value = variants
            code = run_status_cases.main()
        lines = output.getvalue().splitlines()
        return code, json.loads(lines[-1]), lines[:-1]

    def test_peer_report_from_failed_process_cannot_pass(self):
        code, summary, _ = self.exercise([
            self.answered(self.right), self.answered(self.reference),
            self.answered({"results": [self.report]}, 1, b"ENOSPC"),
        ])
        self.assertEqual(code, 2)
        self.assertEqual((summary["matched"], summary["unfinished"], summary["rejected"]), (0, 1, []))

    def replies(self):
        return [self.answered(self.right), self.answered(self.reference), self.answered({"results": [self.report]})]

    def test_launch_timeout_exit_and_invalid_json_are_unfinished_for_each_role(self):
        failures = [FileNotFoundError("missing command"), subprocess.TimeoutExpired("command", 120),
                    OSError(errno.ENOSPC, "No space left on device"), self.answered({}, -15),
                    self.answered({}, 0xC0000005), self.answered({}, 1, b"No space left on device"),
                    subprocess.CompletedProcess([], 0, b'{"x":1,"x":2}', b""), self.answered([])]
        for index, role in enumerate(("status command", "reference status", "independent scenario")):
            for failure in failures:
                with self.subTest(role=role, failure=failure):
                    answers = self.replies()
                    answers[index] = failure
                    code, summary, lines = self.exercise(answers)
                    self.assertEqual(code, 2)
                    self.assertEqual((summary["matched"], summary["unfinished"], summary["rejected"]), (0, 1, []))
                    self.assertIn(role, lines[0])

    def test_refused_case_prints_both_request_lists_when_they_differ(self):
        refused = {"refused": "deadline", "detail": "d"}
        case = dict(self.case, name="a refusal", expect={"refused": "deadline"})
        command_asked = {"t.check.record.jsonl": [{"type": "hello"}, {"type": "request"}, {"type": "shutdown"}]}
        reference_asked = {"t.check.record.jsonl": [{"type": "hello"}, {"type": "request"}]}
        with patch.object(run_status_cases, "requests", side_effect=[command_asked, reference_asked]):
            code, summary, lines = self.exercise([self.answered(refused), self.answered(refused)], cases=[case])
        self.assertEqual((code, summary["rejected"]), (1, ["a refusal"]))
        self.assertIn(json.dumps(command_asked, sort_keys=True, ensure_ascii=False), lines[0])
        self.assertIn(json.dumps(reference_asked, sort_keys=True, ensure_ascii=False), lines[0])
        # The control: the same records on both sides match, and print no list.
        with patch.object(run_status_cases, "requests", side_effect=[reference_asked, reference_asked]):
            code, summary, lines = self.exercise([self.answered(refused), self.answered(refused)], cases=[case])
        self.assertEqual((code, summary["matched"]), (0, 1))
        self.assertNotIn("shutdown", "\n".join(lines))

    def test_final_report_adds_a_new_amendment_doubt_before_ledger_doubts(self):
        reason = "an authored amendment has no native status judgement"
        prior = "policy no status rule applies"
        ledger = "a ledger ends in an entry cut short"
        out = dict(self.reference, project_doubts=[prior, ledger])
        report = dict(self.report, project={"status": "passed", "amendments_pending": 1})
        run_status_cases.reconcile_report(out, report)
        self.assertEqual(out["project_doubts"], [prior, reason, ledger])
        report["project"]["amendments_pending"] = 0
        run_status_cases.reconcile_report(out, report)
        self.assertEqual(out["project_doubts"], [prior, ledger])

    def test_completed_wrong_status_is_named(self):
        answers = self.replies()
        answers[0] = self.answered(dict(self.right, judged={}, project_status="failed"))
        replies = iter(answers)

        def run(command, **kwargs):
            if command[-1] == "scenario":
                self.assertEqual(json.loads(kwargs["input"]), self.reference["judged"])
            return next(replies)

        code, summary, lines = self.exercise(run)
        self.assertEqual(code, 1)
        self.assertEqual(summary, {"cases": 1, "judged": 1, "skipped": 0, "matched": 0, "all_matched": False,
                                   "unfinished": 0, "rejected": [self.case["name"]]})
        self.assertIn("judged differs from the reference", lines[0])
        self.assertIn("project_status", lines[0])

    def test_expected_refusal_with_exit_zero_can_match(self):
        case = dict(self.case, expect={"refused": "provider-not-started"})
        expected = {"refused": "provider-not-started", "detail": "the fixture's provider is absent"}
        code, summary, _ = self.exercise([self.answered(expected)] * 2, cases=[case])
        self.assertEqual((code, summary["matched"], summary["unfinished"], summary["all_matched"]), (0, 1, 0, True))
        wrong = self.answered(dict(expected, refused="bad-manifest"))
        code, summary, _ = self.exercise([wrong, self.answered(expected)], cases=[case])
        self.assertEqual((code, summary["rejected"], summary["unfinished"]), (1, [case["name"]], 0))

    def test_a_deadline_refusal_requires_the_fixture_request(self):
        fixture_cases = json.loads(run_status_cases.CASES.read_text(encoding="utf-8"))["cases"]
        fixture, = (case for case in fixture_cases if case["name"] == "a provider slower than the deadline")
        trace = {"t.check": [["hello", None], ["request", "obligation.enumerate"]]}
        self.assertEqual(fixture["expect"], {"refused": "deadline", "provider_messages": trace})
        deadline, = (value for path, value in fixture["input_edit"] if path == ["site", "deadline_ms"])
        self.assertGreater(fixture["providers"]["t.check"]["answers"]["delay_ms"], deadline)
        case = dict(self.case, expect=fixture["expect"])
        reply = self.answered({"refused": "deadline", "detail": "t.check"})
        messages = [{"type": kind, "capability": cap} for kind, cap in trace["t.check"]]
        reached = {"t.check.record.jsonl": messages}
        early = {"t.check.record.jsonl": messages[:1]}
        for candidate, reference, expected in (
            (early, early, (2, 0, 1, [])),
            (early, reached, (1, 0, 0, [case["name"]])),
            (reached, reached, (0, 1, 0, [])),
        ):
            with self.subTest(candidate=candidate, reference=reference):
                with patch.object(run_status_cases, "requests", side_effect=[candidate, reference]):
                    code, summary, _ = self.exercise([reply, reply], cases=[case])
                self.assertEqual((code, summary["matched"], summary["unfinished"], summary["rejected"]), expected)

    def test_incomplete_reference_or_scenario_and_wrong_premises_are_unfinished(self):
        for index, payload in [(1, {}), (1, dict(self.reference, coverage=[])),
                               (1, {"refused": "bad-input", "detail": "unexpected"}),
                               (2, {"results": []}), (2, {"results": [{}]})]:
            with self.subTest(role=index, payload=payload):
                answers = self.replies()
                answers[index] = self.answered(payload)
                code, summary, _ = self.exercise(answers)
                self.assertEqual((code, summary["rejected"], summary["unfinished"]), (2, [], 1))
        case = dict(self.case, expect={"status": {"project": "passed"}})
        code, summary, lines = self.exercise(self.replies(), cases=[case])
        self.assertEqual((code, summary["rejected"], summary["unfinished"]), (2, [], 1))
        self.assertIn("disagree with the fixture", lines[0])

    def test_variants_count_failed_references_and_use_completed_reference_refusals(self):
        cases = [dict(self.case, name="lost reference"), dict(self.case, name="expected refusal")]
        refused = self.answered({"refused": "bad-input", "detail": "variant input is invalid"})
        code, summary, lines = self.exercise([self.answered(self.right), OSError(errno.ENOSPC, "disk full"), refused, refused],
                                             variants=cases)
        self.assertEqual((code, summary), (2, {"cases": 2, "judged": 2, "skipped": 0, "matched": 1, "all_matched": False,
                                              "unfinished": 1, "rejected": []}))
        self.assertTrue(lines[0].startswith("UNFINISHED lost reference:"))
        self.assertEqual(lines[1], "match    expected refusal")

    def test_unfinished_takes_precedence_over_a_completed_rejection(self):
        cases = [dict(self.case, name="wrong status"), dict(self.case, name="timed out")]
        answers = self.replies()
        answers[0] = self.answered(dict(self.right, project_status="failed"))
        answers.append(subprocess.TimeoutExpired("status command", 120))
        code, summary, _ = self.exercise(answers, cases=cases)
        self.assertEqual((code, summary["matched"], summary["unfinished"], summary["rejected"]), (2, 0, 1, ["wrong status"]))

    def test_a_refused_preimage_read_cannot_supply_a_completed_report(self):
        case = dict(self.case, owner_ledger={"entries": [{"kind": "act", "body": {"target": "$baseline:i1"}}]})
        refused = self.answered({"refused": "bad-input", "detail": "no preimages"})
        code, summary, lines = self.exercise([refused, *self.replies()], cases=[case])
        self.assertEqual((code, summary["unfinished"], summary["rejected"]), (2, 1, []))
        self.assertIn("refused to read the fixture's preimages", lines[0])

    def test_link_capability_skip_differs_from_fixture_io_failure(self):
        cases = [dict(self.case, name="requires a link", links={"link": "target"}), self.case]
        with patch.object(run_status_cases.os, "symlink", side_effect=PermissionError(errno.EPERM, "links unavailable")):
            code, summary, _ = self.exercise(self.replies(), cases=cases)
        self.assertEqual((code, summary["judged"], summary["skipped"], summary["matched"], summary["unfinished"]), (0, 1, 1, 1, 0))
        with patch.object(run_status_cases.os, "symlink", side_effect=OSError(errno.ENOSPC, "disk full")):
            code, summary, _ = self.exercise(self.replies(), cases=cases)
        self.assertEqual((code, summary["judged"], summary["skipped"], summary["matched"], summary["unfinished"]), (2, 2, 0, 1, 1))


class RunJudgeTests(unittest.TestCase):
    """A project run mismatch requires completed commands and a sound reference premise."""

    case = StatusJudgeTests.case
    answered = staticmethod(StatusJudgeTests.answered)

    def exercise(self, answers, cases=None, *, record_schema=False):
        argv = ["run_run_cases.py", "--jobs", "1", "--kernel", "peer", "--status", "kernel status", "--", "kernel", "run"]
        if record_schema:
            argv.insert(1, "--record-schema-check")
        with contextlib.redirect_stdout(io.StringIO()) as output, patch.object(run_run_cases.sys, "argv", argv), \
                patch.object(run_run_cases, "CASES") as spec, patch.object(run_status_cases.subprocess, "run", side_effect=answers):
            spec.read_text.return_value = json.dumps({"cases": [self.case] if cases is None else cases, "site": {}})
            code = run_run_cases.main()
        lines = output.getvalue().splitlines()
        return code, json.loads(lines[-1]), lines[:-1]

    def test_recovery_requires_the_original_missing_run_and_a_current_receipt(self):
        retry = {"inputs": [["m/a.txt"]], "recorded": {"o1": "passed", "o2": "passed"}}
        counts = dict.fromkeys(run_run_cases.COUNT_KEYS, 0)
        counts.update(obligations=2, reused=1, checked=1, passed=1)
        original = {"number": 1, "run_key": "original", "run": {"inputs": [{"path": "m/a.txt"}]}}
        passed = {"number": 1, "run_key": "already-passed", "run": {"inputs": [{"path": "m/b.txt"}]}}
        view = {"report": {"obligations": {"o1": {"status": "passed"}, "o2": {"status": "passed"}}}}
        evidence = [{"obligation": "o1", "verdict": "passed", "runs": [{"key": "original"}]}]
        got = {"again": {**view, "counts": counts}, "after_retry": view,
               "sent": [{"runs": [original, passed]}], "sent_again": [{"runs": [original]}],
               "recovered_evidence": evidence, "recorded_before_retry": {"o2": "passed"},
               "recorded_after_retry": retry["recorded"]}
        check = run_run_cases.recovery_problems
        self.assertEqual(check(retry, got, 2), [])
        changed = dict(original, run_key="changed")
        for alteration in ({"sent_again": [{"runs": [changed]}]}, {"sent_again": [{"runs": [original, passed]}]},
                           {"recovered_evidence": []}, {"after_retry": {"report": {"obligations": {}}}}):
            with self.subTest(alteration=alteration):
                self.assertTrue(check(retry, {**got, **alteration}, 2))

    def test_run_deadline_requires_the_delayed_result(self):
        phase = {"starts": ["o1", "o2"], "result": "o1", "batch_runs": 2}
        fixtures = json.loads(run_run_cases.CASES.read_text(encoding="utf-8"))
        fixture, = [item for item in fixtures["cases"] if item["name"] == "a provider later than the deadline refuses the whole run"]
        self.assertEqual(fixture["expect"], {"refused": "deadline", "deadline_phase": phase})
        deadline, = [value for path, value in fixture["run_input_edit"] if path == ["site", "deadline_ms"]]
        delayed = fixture["providers"]["t.check"]["answers"]["checks"][phase["result"]]
        self.assertGreater(delayed["late_ms"], deadline)
        self.assertEqual(delayed.get("break_at_result"), "closed")
        case = dict(self.case, expect=fixture["expect"])
        refusal = {"refused": "deadline", "detail": "fixture"}
        starts = [
            {"id": name, "capability": "obligation.check", "body": {"op": "start", "obligation": {"name": name}}}
            for name in phase["starts"]
        ]
        late = {"capability": "obligation.check", "body": {"op": "run.result", "check": "o1"}}
        early = {"first": refusal, "sent": [{"runs": [{}, {}]}], "after_first": "same",
                 "locks_left": [], "asked": {}, "provider_records": starts, "changed_files": False}
        reached = {**early, "provider_records": [*starts, late]}
        wrong = {**early, "provider_records": [*starts, {**late, "body": {**late["body"], "check": "o2"}}]}
        changed = {**reached, "changed_files": True}
        repeated_start = {**early, "provider_records": [starts[0], *starts, late]}
        for candidate, reference, expected in (
            (early, early, (2, 0, 1, [])),
            (reached, wrong, (2, 0, 1, [])),
            (reached, changed, (2, 0, 1, [])),
            (early, reached, (1, 0, 0, [case["name"]])),
            (wrong, reached, (1, 0, 0, [case["name"]])),
            (changed, reached, (1, 0, 0, [case["name"]])),
            (repeated_start, reached, (1, 0, 0, [case["name"]])),
            (reached, reached, (0, 1, 0, [])),
        ):
            with self.subTest(candidate=candidate, reference=reference):
                with patch.object(run_run_cases, "run_case", side_effect=[candidate, reference]):
                    code, summary, _ = self.exercise([], [case])
                self.assertEqual((code, summary["matched"], summary["unfinished"], summary["rejected"]), expected)

    def test_refusal_text_from_a_failed_command_is_unfinished(self):
        case = dict(self.case, expect={"refused": "bad-input"})
        refusal = {"refused": "bad-input", "detail": "fixture"}
        code, summary, lines = self.exercise([
            self.answered(refusal, 1, b"No space left on device"), self.answered(refusal),
        ], [case])
        self.assertEqual(code, 2)
        self.assertEqual((summary["matched"], summary["unfinished"], summary["rejected"]), (0, 1, []))
        self.assertIn("UNFINISHED " + case["name"], lines[0])


    @classmethod
    def report_answers(cls):
        report = StatusJudgeTests.right
        counts = dict.fromkeys(run_run_cases.COUNT_KEYS, 0)
        run = dict(report, counts=counts)
        return [cls.answered(payload) for payload in
                (run, report, run, run, report, run, {"results": [report["report"]]})]

    def test_complete_reports_and_expected_refusals_match(self):
        code, summary, _ = self.exercise(self.report_answers())
        self.assertEqual(code, 0)
        self.assertEqual(summary, {"cases": 1, "judged": 1, "skipped": 0, "matched": 1, "all_matched": True,
                                   "rejected": [], "unfinished": 0})
        refusal = self.answered({"refused": "bad-input", "detail": "fixture"})
        code, summary, _ = self.exercise([refusal, refusal], [dict(self.case, expect={"refused": "bad-input"})])
        self.assertEqual(code, 0)
        self.assertTrue(summary["all_matched"])

    def test_launch_timeout_exit_and_invalid_json_are_unfinished_for_each_role(self):
        failures = [FileNotFoundError("missing command"), subprocess.TimeoutExpired("command", 300),
                    OSError(errno.ENOSPC, "No space left on device"), self.answered({}, -15),
                    self.answered({}, 0xC0000005), self.answered({}, 1, b"No space left on device"),
                    subprocess.CompletedProcess([], 0, b'{"x":1,"x":2}', b""), self.answered([])]
        roles = ("run command", "run command's status command", "run command's second run",
                 "reference run", "reference run's status command", "reference run's second run", "independent scenario")
        for index, role in enumerate(roles):
            for failure in failures:
                with self.subTest(role=role, failure=failure):
                    answers = self.report_answers()
                    answers[index] = failure
                    code, summary, lines = self.exercise(answers)
                    self.assertEqual(code, 2)
                    self.assertEqual((summary["matched"], summary["unfinished"], summary["rejected"]), (0, 1, []))
                    self.assertIn(role, lines[0])

    def test_broken_reference_premises_are_unfinished(self):
        report = StatusJudgeTests.right
        cases = [
            (3, self.answered({"refused": "bad-input", "detail": "unexpected"})),
            (3, self.answered(dict(report, counts=dict.fromkeys(run_run_cases.COUNT_KEYS, 0), judged={}))),
            (3, self.answered(dict(report, counts=dict.fromkeys(run_run_cases.COUNT_KEYS, 0), project_status="failed"))),
            (6, self.answered({"results": []})),
        ]
        for index, failure in cases:
            with self.subTest(index=index, failure=failure):
                answers = self.report_answers()
                answers[index] = failure
                code, summary, lines = self.exercise(answers)
                self.assertEqual(code, 2)
                self.assertEqual((summary["matched"], summary["unfinished"], summary["rejected"]), (0, 1, []))
                self.assertIn("UNFINISHED " + self.case["name"], lines[0])

    def test_completed_wrong_run_and_wrong_second_count_are_named(self):
        report = StatusJudgeTests.right
        zero = dict.fromkeys(run_run_cases.COUNT_KEYS, 0)
        failures = [
            (0, self.answered(dict(report, counts=dict(zero, passed=1)))),
            (0, self.answered(dict(report, counts=zero, judged={}))),
            (2, self.answered(dict(report, counts=dict(zero, checked=False)))),
        ]
        for index, failure in failures:
            with self.subTest(index=index, failure=failure):
                answers = self.report_answers()
                answers[index] = failure
                code, summary, lines = self.exercise(answers)
                self.assertEqual(code, 1)
                self.assertEqual((summary["matched"], summary["unfinished"], summary["rejected"]), (0, 0, [self.case["name"]]))
                self.assertIn("MISMATCH " + self.case["name"], lines[0])

    def test_record_schema_check_keeps_malformed_counts_a_named_mismatch(self):
        import check_examples

        replies = self.report_answers()
        replies[0] = self.answered(dict(StatusJudgeTests.right, counts=None))
        with patch.object(check_examples, "protocol_validator", return_value=mock.Mock()):
            code, summary, lines = self.exercise(replies, record_schema=True)
        self.assertEqual(code, 1, lines)
        self.assertEqual((summary["unfinished"], summary["rejected"]), (0, [self.case["name"]]))
        self.assertIn("counts must hold exactly", lines[0])

    def test_bad_body_in_a_complete_ledger_is_a_named_schema_mismatch(self):
        import check_examples

        for body in ({"obligation": "one"}, {"obligation": [], "verdict": "passed"}):
            with self.subTest(body=body):
                replies = iter(self.report_answers())

                def answer(command, *, input, **kwargs):
                    if command == ["kernel", "run"]:
                        request = json.loads(input)
                        path = pathlib.Path(request["root"]) / request["ledger"]
                        if not path.exists():
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_bytes(run_status_cases.ledger_bytes([{"kind": "evidence", "body": body}]))
                    return next(replies)

                validator = mock.Mock()
                validator.is_valid.return_value = False
                with patch.object(check_examples, "protocol_validator", return_value=validator):
                    code, summary, lines = self.exercise(answer, record_schema=True)
                self.assertEqual(code, 1, lines)
                self.assertEqual((summary["unfinished"], summary["rejected"]), (0, [self.case["name"]]))
                self.assertIn("appended evidence 1", lines[0])
                validator.is_valid.assert_called_once_with(body)

    def test_unfinished_takes_precedence_but_keeps_completed_names(self):
        rejected = dict(self.case, expect={"refused": "bad-input"})
        unfinished = dict(rejected, name="unfinished case")
        good = self.answered({"refused": "bad-input", "detail": "fixture"})
        wrong = self.answered({"refused": "bad-project", "detail": "wrong"})
        code, summary, _ = self.exercise([wrong, good, subprocess.TimeoutExpired("run", 300)], [rejected, unfinished])
        self.assertEqual(code, 2)
        self.assertEqual((summary["judged"], summary["unfinished"], summary["rejected"]), (2, 1, [rejected["name"]]))

    def test_platform_skip_never_counts_as_a_match(self):
        case = dict(self.case, name="unsupported link", links={"link": "file"})
        with patch.object(run_status_cases, "make_link", side_effect=run_status_cases.Skip("link unavailable")):
            code, summary, lines = self.exercise(self.report_answers(), [case, self.case])
        self.assertEqual(code, 0)
        self.assertEqual((summary["cases"], summary["judged"], summary["skipped"], summary["matched"]), (2, 1, 1, 1))
        self.assertIn("skipped  " + case["name"], lines[0])

    def test_no_judged_cases_or_ambiguous_names_cannot_match(self):
        for cases in ([], [self.case, self.case]):
            with self.subTest(cases=cases):
                code, summary, _ = self.exercise([], cases)
                self.assertEqual(code, 2)
                self.assertEqual((summary["judged"], summary["matched"], summary["all_matched"]), (0, 0, False))


class NativeExecutorFixtureTests(unittest.TestCase):
    def test_native_probe_selects_the_explicit_executor_fixture(self):
        probe = ROOT / "conformance/project/probe_native_executor_resume.py"
        capture = (
            "import json, pathlib, sys\n"
            "request = json.load(sys.stdin)\n"
            "if request.get('ledger_writer'):\n"
            "    with pathlib.Path(sys.argv[1]).open('a', encoding='utf-8') as output:\n"
            "        output.write(request['executor'][1] + '\\n')\n"
            "print('{}')\n"
        )
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            writer, fixture, record = (root / name for name in ("writer", "fixture.py", "selected"))
            writer.touch()
            fixture.touch()
            result = subprocess.run(
                [sys.executable, str(probe), "--ledger-writer", str(writer), "--fixture", str(fixture),
                 "--", sys.executable, "-c", capture, str(record)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            selections = record.read_text(encoding="utf-8").splitlines()
            self.assertTrue(selections)
            self.assertEqual(set(selections), {str(fixture.resolve())})

    def test_explicit_executor_fixture_must_have_loadable_source(self):
        probe = ROOT / "conformance/project/probe_native_executor_resume.py"
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            writer = root / "writer"
            writer.touch()
            syntax_error = root / "invalid.py"
            syntax_error.write_text("def broken(:\n", encoding="utf-8")
            for fixture in (root / "missing.py", syntax_error):
                with self.subTest(fixture=fixture.name):
                    result = subprocess.run(
                        [sys.executable, str(probe), "--ledger-writer", str(writer),
                         "--fixture", str(fixture), "--", "unused"],
                        capture_output=True, text=True, timeout=30,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertTrue(result.stdout.startswith("UNFINISHED the executor fixture cannot be read or compiled"))
                    self.assertNotIn("MISMATCH", result.stdout)


class TlcProviderTests(unittest.TestCase):
    """A planted defect of a reachability case is tied to that case, never taken for a design."""

    @staticmethod
    def enumerate(cases: dict[str, str], expected: list[dict], others: dict[str, tuple[dict, list]] | None = None) -> dict:
        import importlib.util
        spec = importlib.util.spec_from_file_location("tlc_provider_under_test", ROOT / "providers/tlc/provider.py")
        provider = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(provider)
        with tempfile.TemporaryDirectory() as work, contextlib.chdir(work):
            files = []
            for model, (configs, listed) in {"m": (cases, expected), **(others or {})}.items():
                folder = pathlib.Path("spec", model)
                folder.mkdir(parents=True)
                (folder / "M.tla").write_text("---- MODULE M ----\n====\n", encoding="utf-8")
                for name, text in configs.items():
                    (folder / name).write_text(text, encoding="utf-8")
                (folder / "expected.json").write_text(json.dumps(
                    {"model": "M.tla", "arguments": ["-config", "<config>", "M.tla"], "cases": listed}), encoding="utf-8")
                files += [{"path": str(path.as_posix())} for path in sorted(folder.iterdir())]
            return provider.enumerate_obligations({"files": files})

    cfgs = {"design.cfg": "INVARIANT Safe\n", "mutant_unsafe.cfg": "INVARIANT Safe\n",
            "reach_x.cfg": "INVARIANT NeverX\n", "unreach_x.cfg": "INVARIANT NeverX\n"}
    cases = [{"config": "design.cfg", "expect": "no-violation", "expect_exit": 0},
             {"config": "mutant_unsafe.cfg", "expect": "violation", "expect_exit": 12, "of": "Safe"},
             {"config": "reach_x.cfg", "expect": "violation", "expect_exit": 12, "of": "NeverX"},
             {"config": "unreach_x.cfg", "expect": "no-violation", "expect_exit": 0, "of": "NeverX"}]

    def test_a_reachability_defect_breaks_its_reach_case(self):
        result = self.enumerate(self.cfgs, self.cases)
        self.assertEqual(result["rejected"], [])
        by_name = {item["name"]: item for item in result["obligations"]}
        self.assertEqual(by_name["m/unreach_x"]["expect"], "violated")
        self.assertEqual(by_name["m/unreach_x"]["defect_of"], "m/reach_x")
        self.assertEqual(by_name["m/reach_x"]["expect"], "holds")
        self.assertNotIn("defect_of", by_name["m/reach_x"])
        self.assertEqual(by_name["m/design"]["expect"], "holds")
        self.assertEqual(by_name["m/mutant_unsafe"]["defect_of"], "m/design")

    def test_a_reachability_defect_with_no_reach_case_is_refused(self):
        cases = [case for case in self.cases if case["config"] != "reach_x.cfg"]
        result = self.enumerate(self.cfgs, cases)
        self.assertEqual([item["name"] for item in result["rejected"]], ["m/unreach_x"])
        self.assertNotIn("m/unreach_x", {item["name"] for item in result["obligations"]})

    def test_a_reachability_defect_that_expects_a_violation_is_refused(self):
        # It would still show the behaviour, so it removes nothing; the provider refuses it, not only the guard.
        cases = [dict(case, expect="violation", expect_exit=12) if case["config"] == "unreach_x.cfg" else case
                 for case in self.cases]
        result = self.enumerate(self.cfgs, cases)
        self.assertEqual([(item["name"], item["code"]) for item in result["rejected"]],
                         [("m/unreach_x", "defect-that-removes-nothing")])
        self.assertNotIn("m/unreach_x", {item["name"] for item in result["obligations"]})

    # Decision 0059: a planted defect may name, with `for`, the check it is for.
    named_cfgs = {**cfgs, "design_b.cfg": "INVARIANT Safe\n", "design_other.cfg": "INVARIANT Other\n",
                  "mutant_other.cfg": "INVARIANT Other\n", "reach_x_b.cfg": "INVARIANT NeverX\n"}
    named_cases = [cases[0], {"config": "design_b.cfg", "expect": "no-violation", "expect_exit": 0},
                   {"config": "design_other.cfg", "expect": "no-violation", "expect_exit": 0},
                   {"config": "mutant_other.cfg", "expect": "violation", "expect_exit": 12, "of": "Other"},
                   *cases[1:3], {"config": "reach_x_b.cfg", "expect": "violation", "expect_exit": 12, "of": "NeverX"},
                   cases[3]]

    def named(self, config: str, target, others=None) -> dict:
        cases = [dict(case, **{"for": target}) if case["config"] == config else case for case in self.named_cases]
        return self.enumerate(self.named_cfgs, cases, others)

    def test_without_for_a_defect_is_of_the_first_check_in_order(self):
        result = self.enumerate(self.named_cfgs, self.named_cases)
        self.assertEqual(result["rejected"], [])
        by_name = {item["name"]: item for item in result["obligations"]}
        self.assertEqual(by_name["m/mutant_unsafe"]["defect_of"], "m/design")
        self.assertEqual(by_name["m/unreach_x"]["defect_of"], "m/reach_x")

    def test_a_mutant_for_a_later_design_is_a_defect_of_that_design(self):
        result = self.named("mutant_unsafe.cfg", "design_b")
        self.assertEqual(result["rejected"], [])
        by_name = {item["name"]: item for item in result["obligations"]}
        self.assertEqual(by_name["m/mutant_unsafe"]["defect_of"], "m/design_b")
        self.assertEqual(by_name["m/mutant_unsafe"]["expect"], "violated")
        # Only the credit moves: what the run is asked to show is unchanged.
        self.assertNotIn("for", by_name["m/mutant_unsafe"]["config"]["case"])

    def test_an_unreach_for_a_later_reach_case_is_a_defect_of_that_case(self):
        result = self.named("unreach_x.cfg", "reach_x_b")
        self.assertEqual(result["rejected"], [])
        by_name = {item["name"]: item for item in result["obligations"]}
        self.assertEqual(by_name["m/unreach_x"]["defect_of"], "m/reach_x_b")
        self.assertEqual(by_name["m/unreach_x"]["expect"], "violated")

    def test_a_for_naming_what_the_defect_cannot_be_of_is_refused(self):
        elsewhere = {"n": ({"design_n.cfg": "INVARIANT Safe\n"},
                           [{"config": "design_n.cfg", "expect": "no-violation", "expect_exit": 0}])}
        for config, target, others, why in (
                ("mutant_unsafe.cfg", "design_n", elsewhere, "a design in another model"),
                ("mutant_unsafe.cfg", "n/design_n", elsewhere, "another model's design by its path"),
                ("mutant_unsafe.cfg", "design_missing", None, "a case that does not exist"),
                ("mutant_unsafe.cfg", "design_other", None, "a design that does not check the property"),
                ("mutant_unsafe.cfg", "reach_x", None, "a reachability case, for a mutant_"),
                ("mutant_unsafe.cfg", "mutant_unsafe", None, "itself"),
                ("mutant_unsafe.cfg", "design.cfg", None, "a file name rather than a check"),
                ("mutant_unsafe.cfg", "", None, "an empty name"),
                ("mutant_unsafe.cfg", None, None, "no name"),
                ("unreach_x.cfg", "design", None, "a design, for an unreach_"),
                ("unreach_x.cfg", "reach_missing", None, "a reachability case that does not exist")):
            with self.subTest(why=why):
                result = self.named(config, target, others)
                name = f"m/{config[:-4]}"
                self.assertEqual([(item["name"], item["code"]) for item in result["rejected"]],
                                 [(name, "defect-of-nothing")])
                self.assertNotIn(name, {item["name"] for item in result["obligations"]})

    # Issue 425: a planted defect with a name of its own says so with `planted`.
    free_cfgs = {"Base.cfg": "INVARIANT Safe\n", "Broken.cfg": "INVARIANT Safe\n", "Shown.cfg": "INVARIANT NeverX\n"}

    def free(self, planted: dict, cfgs: dict | None = None, **changed) -> dict:
        return self.enumerate({**self.free_cfgs, **(cfgs or {})}, [
            {"config": "Base.cfg", "expect": "no-violation", "expect_exit": 0},
            {"config": "Broken.cfg", "expect": "violation", "expect_exit": 12, "of": "Safe", **planted, **changed},
            {"config": "Shown.cfg", "expect": "violation", "expect_exit": 12, "of": "NeverX"}])

    def test_a_defect_that_says_it_is_planted_is_credited_whatever_its_name(self):
        for planted in ({"planted": True}, {}):
            with self.subTest(planted=planted):
                result = self.free(planted)
                self.assertEqual(result["rejected"], [])
                by_name = {item["name"]: item for item in result["obligations"]}
                self.assertEqual(by_name["m/Broken"]["defect_of"], "m/Base")
                self.assertEqual(by_name["m/Broken"]["expect"], "violated")
                # What the run is asked to show does not change with the word.
                self.assertNotIn("planted", by_name["m/Broken"]["config"]["case"])
                self.assertEqual(by_name["m/Shown"]["expect"], "holds")

    def test_a_defect_that_says_it_is_planted_and_guards_nothing_is_refused(self):
        # The design no longer checks the property, so the defect is a defect of nothing.
        result = self.free({"planted": True}, {"Base.cfg": "INVARIANT Other\n"})
        self.assertEqual([(item["name"], item["code"]) for item in result["rejected"]],
                         [("m/Broken", "defect-of-nothing")])
        self.assertNotIn("m/Broken", {item["name"] for item in result["obligations"]})

    def test_a_planted_word_the_provider_cannot_follow_is_refused(self):
        for planted, changed, why in (
                ({"planted": False}, {}, "a denial, which its credit would contradict"),
                ({"planted": "yes"}, {}, "a word that is not true"),
                ({"planted": 1}, {}, "a number"),
                ({"planted": None}, {}, "nothing"),
                ({"planted": True}, {"expect": "no-violation", "expect_exit": 0}, "a defect that must break nothing")):
            with self.subTest(why=why):
                result = self.free(planted, **changed)
                self.assertEqual([(item["name"], item["code"]) for item in result["rejected"]],
                                 [("m/Broken", "planted-not-understood")])
                self.assertNotIn("m/Broken", {item["name"] for item in result["obligations"]})
                self.assertIn("m/Base", {item["name"] for item in result["obligations"]})

    def test_a_for_the_provider_does_not_follow_is_refused(self):
        # Issue 461: on a case with a name of its own, `for` was ignored and the first design took the credit.
        for planted, changed, why in (
                ({"planted": True, "for": "Base"}, {}, "a planted case, even for the design it would be credited to"),
                ({"planted": True, "for": "Other"}, {}, "a planted case, for something else"),
                ({"for": "Base"}, {}, "a case without the word"),
                ({"for": None}, {}, "no name"),
                ({"for": "Base"}, {"expect": "no-violation", "expect_exit": 0}, "a design")):
            with self.subTest(why=why):
                result = self.free(planted, **changed)
                self.assertEqual([(item["name"], item["code"]) for item in result["rejected"]],
                                 [("m/Broken", "for-not-followed")])
                self.assertNotIn("m/Broken", {item["name"] for item in result["obligations"]})
                self.assertIn("m/Base", {item["name"] for item in result["obligations"]})


class JudgeTests(unittest.TestCase):
    """The judge must never turn an unfinished or wrong run into a match."""

    hold = {"config": "a.cfg", "expect": "no-violation", "expect_exit": 0}
    viol = {"config": "b.cfg", "expect": "violation", "expect_exit": 12, "of": "Sound"}
    done = check_models.NO_ERROR + "\n10 states generated, 5 distinct states found, 0 states left on queue.\n"

    def test_complete_search_matches(self):
        self.assertTrue(check_models.judge(self.hold, 0, self.done)["match"])

    def test_exit_zero_without_completion_is_not_a_match(self):
        self.assertFalse(check_models.judge(self.hold, 0, "")["match"])

    def test_unfinished_search_is_not_a_match(self):
        out = "10 states generated, 5 distinct states found, 3 states left on queue.\n"
        self.assertFalse(check_models.judge(self.hold, 255, out)["match"])

    def test_did_not_run_is_not_a_match(self):
        self.assertFalse(check_models.judge(self.hold, None, "")["match"])
        self.assertFalse(check_models.judge(self.viol, None, "")["match"])

    def test_named_violation_matches(self):
        self.assertTrue(check_models.judge(self.viol, 12, "Error: Invariant Sound is violated.\n")["match"])

    def test_violation_in_the_initial_state_matches(self):
        out = "Error: Invariant Sound is violated by the initial state:\n"
        self.assertTrue(check_models.judge(self.viol, 12, out)["match"])

    def test_a_longer_property_name_is_not_a_match(self):
        self.assertFalse(check_models.judge(self.viol, 12, "Error: Invariant SoundX is violated.\n")["match"])
        self.assertFalse(check_models.judge(self.viol, 12, "Error: Invariant XSound is violated by the initial state:\n")["match"])

    def test_other_violation_is_not_a_match(self):
        self.assertFalse(check_models.judge(self.viol, 12, "Error: Invariant TypeOK is violated.\n")["match"])

    def test_executor_refusal_is_not_a_match(self):
        self.assertFalse(check_models.judge(self.hold, 75, "")["match"])
        self.assertFalse(check_models.judge(self.viol, 75, "")["match"])

    def test_temporal_violation(self):
        live = {"config": "c.cfg", "expect": "temporal-violation", "expect_exit": 13, "of": "P"}
        self.assertTrue(check_models.judge(live, 13, "Error: Temporal properties were violated.\n")["match"])
        self.assertFalse(check_models.judge(live, 0, self.done)["match"])
        self.assertFalse(check_models.judge(live, 12, "Error: Invariant Sound is violated.\n")["match"])
        self.assertFalse(check_models.judge(self.hold, 13, "Error: Temporal properties were violated.\n")["match"])

    def test_crash_is_not_the_expected_violation(self):
        self.assertFalse(check_models.judge(self.viol, 255, "java.io.IOException: File too large\n")["match"])

    def test_violation_where_none_expected(self):
        self.assertFalse(check_models.judge(self.hold, 12, "Error: Invariant Sound is violated.\n")["match"])

    def test_expected_violation_but_search_passed(self):
        self.assertFalse(check_models.judge(self.viol, 0, self.done)["match"])


class StagedLockTests(unittest.TestCase):
    platform = {"os": "linux", "arch": "x86_64", "libc": "gnu"}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.source = self.root / "releases.json"
        self.lock = self.root / "lock.json"

    def entry(self, name, *, kind="tool", requires=(), platform=None):
        tree = self.root / "staged" / name
        tree.mkdir(parents=True)
        artifact = tree / "program.exe"
        content = name.encode("utf-8")
        artifact.write_bytes(content)
        artifact.chmod(0o755)
        return {"kind": kind, "name": name, "version": "1.2.3", "requires": list(requires),
                "platforms": [{"platform": platform or self.platform, "tree": tree.relative_to(self.root).as_posix(),
                               "entry": artifact.name, "upstream": {"source": f"https://fixture.invalid/{name}",
                               "published_digest": "sha256:" + hashlib.sha256(content).hexdigest()}}]}

    def resolve(self, entries, *, baseline=None, output=None):
        self.source.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        command = [sys.executable, str(ROOT / "tools/resolve_staged_lock.py"), str(self.source), str(output or self.lock)]
        if baseline is not None:
            command.extend(("--preserve", str(baseline)))
        return subprocess.run(command, capture_output=True, text=True, timeout=10)

    def archive_entry(self):
        from zipfile import ZipFile

        tree = self.root / "staged" / "package"
        archive = self.root / "publisher.zip"
        programs = ["bin/program.exe"]
        files = {"bin/program.exe": b"an exact program", "doc/guide.txt": b"the publisher guide"}
        with ZipFile(archive, "w") as release:
            for name, content in reversed(list(files.items())):
                release.writestr("release/" + name, content)
                output = tree / name
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(content)
                output.chmod(0o755 if name in programs else 0o644)
        pin = {"platform": {"os": "windows", "arch": "x86_64"}, "tree": "staged/package", "entry": programs[0],
               "archive": {"path": archive.name, "root": "release", "programs": programs},
               "upstream": {"source": "https://fixture.invalid/publisher.zip",
                            "published_digest": "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()}}
        return {"kind": "tool", "name": "package", "version": "1.2.3", "requires": [], "platforms": [pin]}

    def test_tar_member_pins_one_regular_program_from_verified_publisher_bytes(self):
        from tarfile import SYMTYPE, TarInfo, open as open_tar

        entry = self.entry("runtime")
        pin, = entry["platforms"]
        staged = self.root / pin["tree"] / pin["entry"]
        archive = self.root / "publisher.tar.xz"
        member_name = "release/bin/runtime"
        pin["archive"] = {"path": archive.name, "member": member_name}

        def pack(*kinds):
            with open_tar(archive, "w:xz") as bundle:
                other = TarInfo("release/bin/other")
                other.type, other.linkname = SYMTYPE, "runtime"
                bundle.addfile(other)
                for kind in kinds:
                    member = TarInfo(member_name)
                    member.mode = 0o755
                    if kind == "regular":
                        data = b"runtime"
                        member.size = len(data)
                        bundle.addfile(member, io.BytesIO(data))
                    else:
                        member.type, member.linkname = SYMTYPE, "../program"
                        bundle.addfile(member)
            pin["upstream"]["published_digest"] = "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()

        pack("regular")
        run = self.resolve([entry])
        self.assertEqual(run.returncode, 0, run.stderr)
        saved = self.lock.read_bytes()
        locked, = json.loads(saved)["entries"][0]["platforms"]
        self.assertEqual(locked["archive_member"], member_name)
        self.assertNotIn("programs", locked)
        self.assertEqual(locked["upstream"], pin["upstream"])
        alias = self.file_alias(archive)
        original_archive = archive.read_bytes()
        refusal = self.resolve([entry], output=alias)
        self.assertEqual(refusal.returncode, 1, refusal.stderr)
        self.assertIn("output-is-archive", refusal.stderr)
        self.assertEqual(archive.read_bytes(), original_archive)
        self.assertEqual(alias.read_bytes(), original_archive)
        staged.write_bytes(b"changed")
        self.assertIn("staged-tree-mismatch", self.resolve([entry]).stderr)
        self.assertEqual(self.lock.read_bytes(), saved)
        staged.write_bytes(b"runtime")
        pin["upstream"]["published_digest"] = "sha256:" + "f" * 64
        self.assertIn("published-digest-mismatch", self.resolve([entry]).stderr)
        self.assertEqual(self.lock.read_bytes(), saved)
        for kinds, reason in (((), "missing-archive-member"), (("link",), "not-a-regular-archive-program"),
                              (("regular", "regular"), "repeated-archive-member")):
            with self.subTest(kinds=kinds):
                pack(*kinds)
                self.assertIn(reason, self.resolve([entry]).stderr)
                self.assertEqual(self.lock.read_bytes(), saved)

    def test_archive_lock_identifies_the_complete_staged_tree(self):
        entry = self.archive_entry()
        result = self.resolve([entry])
        self.assertEqual(result.returncode, 0, result.stderr)
        locked, = json.loads(self.lock.read_bytes())["entries"][0]["platforms"]
        sourced, = entry["platforms"]
        self.assertEqual(locked, {"platform": sourced["platform"], "entry": "bin/program.exe",
                                  "programs": ["bin/program.exe"], "upstream": sourced["upstream"],
                                  "digest": "sha256:6830ff537c64ba1bcf3cc6b485655e1bc2be6b887e5e541b585e63e802f0028d"})

    def test_lock_cannot_replace_an_aliased_publisher_archive(self):
        entry = self.archive_entry()
        path = self.root / entry["platforms"][0]["archive"]["path"]
        original = path.read_bytes()
        alias = self.file_alias(path)
        refused = self.resolve([entry], output=alias)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("output-is-archive", refused.stderr)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(alias.read_bytes(), original)

    def test_an_archive_or_staged_tree_mismatch_leaves_the_previous_lock(self):
        entry = self.archive_entry()
        source = entry["platforms"][0]
        tree = self.root / source["tree"]
        existing = b"previous lock"
        self.lock.write_bytes(existing)
        bounded_file = tree / "doc/guide.txt"
        original = bounded_file.read_bytes()
        bounded_file.write_bytes(b"changed support bytes")
        self.assertIn("staged-tree-mismatch", self.resolve([entry]).stderr)
        self.assertEqual(self.lock.read_bytes(), existing)
        bounded_file.unlink()
        self.assertIn("staged-tree-mismatch", self.resolve([entry]).stderr)
        self.assertEqual(self.lock.read_bytes(), existing)
        bounded_file.write_bytes(original)
        (tree / "extra.txt").write_bytes(b"extra")
        self.assertIn("staged-tree-mismatch", self.resolve([entry]).stderr)
        self.assertEqual(self.lock.read_bytes(), existing)
        (tree / "extra.txt").unlink()
        source["upstream"]["published_digest"] = "sha256:" + "f" * 64
        self.assertIn("published-digest-mismatch", self.resolve([entry]).stderr)
        self.assertEqual(self.lock.read_bytes(), existing)

    def test_measured_pins_are_sorted_and_contain_the_exact_transitive_requirements(self):
        provider = self.entry("checker", kind="provider", requires=("host",))
        host = self.entry("host", requires=("runtime",))
        runtime = self.entry("runtime")
        for entry in (provider, host, runtime):
            pin = entry["platforms"][0]
            entry["platforms"].insert(0, dict(pin, platform={"os": "windows", "arch": "x86_64"}))

        result = self.resolve([runtime, provider, host])
        self.assertEqual(result.returncode, 0, result.stderr)
        before = self.lock.read_bytes()
        lock = json.loads(before)
        self.assertEqual(lock["lock"], "0.2")
        self.assertEqual([(entry["kind"], entry["name"]) for entry in lock["entries"]],
                         [("provider", "checker"), ("tool", "host"), ("tool", "runtime")])
        checker = lock["entries"][0]
        self.assertEqual(checker["requires"], [{"name": "host", "version": "1.2.3"}, {"name": "runtime", "version": "1.2.3"}])
        self.assertEqual([pin["platform"] for pin in checker["platforms"]], [self.platform, {"os": "windows", "arch": "x86_64"}])
        self.assertEqual(checker["platforms"][0], {
            "platform": self.platform, "entry": "program.exe",
            "digest": "sha256:6e20c903230ec0c4de00b4fbc5c8f600d2d98e24c5ac92cee7810454e2252c1e",
            "upstream": provider["platforms"][0]["upstream"],
        })
        for entry in (provider, host, runtime):
            entry["platforms"].reverse()
        result = self.resolve([host, provider, runtime])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.lock.read_bytes(), before)

    def test_adding_a_platform_retains_the_existing_pin(self):
        entry = self.entry("checker")
        result = self.resolve([entry])
        self.assertEqual(result.returncode, 0, result.stderr)
        original = self.lock.read_bytes()
        baseline = self.root / "baseline.json"
        baseline.write_bytes(original)
        before, = json.loads(original)["entries"][0]["platforms"]
        windows = self.entry("windows-artifact", platform={"os": "windows", "arch": "x86_64"})
        entry["platforms"].extend(windows["platforms"])
        result = self.resolve([entry], baseline=baseline)
        self.assertEqual(result.returncode, 0, result.stderr)
        extended = self.lock.read_bytes()
        prior, new = json.loads(extended)["entries"][0]["platforms"]
        self.assertEqual(prior, before)
        self.assertEqual(new["platform"], windows["platforms"][0]["platform"])
        self.assertNotEqual(prior["digest"], new["digest"])

        alternate = self.entry("alternate")
        previous_pin = entry["platforms"][0]
        mirror = dict(previous_pin, upstream=dict(previous_pin["upstream"], source="https://fixture.invalid/mirror"))
        runtime = self.entry("runtime")
        runtime_windows = self.entry("runtime-windows", platform=windows["platforms"][0]["platform"])
        runtime["platforms"].extend(runtime_windows["platforms"])
        controls = (
            ("missing pin", [dict(entry, platforms=windows["platforms"])], "previous-pin-changed"),
            ("changed executable", [dict(entry, platforms=alternate["platforms"] + windows["platforms"])],
             "previous-pin-changed"),
            ("changed upstream source", [dict(entry, platforms=[mirror, *windows["platforms"]])],
             "previous-pin-changed"),
            ("changed version", [dict(entry, version="1.2.4")], "previous-entry-changed"),
            ("changed dependency closure", [dict(entry, requires=[runtime["name"]]), runtime],
             "previous-entry-changed"),
        )
        rejected_output = self.root / "extension-under-test.json"
        for field, candidate, reason in controls:
            with self.subTest(field=field):
                rejected_output.write_bytes(extended)
                refusal = self.resolve(candidate, baseline=baseline, output=rejected_output)
                self.assertNotEqual(refusal.returncode, 0)
                self.assertIn(reason, refusal.stderr)
                self.assertEqual(rejected_output.read_bytes(), extended)
                self.assertEqual(baseline.read_bytes(), original)

        refusal = self.resolve([entry], baseline=self.lock)
        self.assertNotEqual(refusal.returncode, 0)
        self.assertIn("output-is-preserved-lock", refusal.stderr)
        self.assertEqual(self.lock.read_bytes(), extended)

    def file_alias(self, path):
        alias = path.with_name(path.name.upper())
        if not alias.exists():
            alias.hardlink_to(path)
        self.assertTrue(path.samefile(alias))
        return alias

    def test_output_cannot_alias_the_source(self):
        entry = self.entry("checker")
        original = json.dumps({"entries": [entry]}).encode("utf-8")
        self.source.write_bytes(original)
        alias = self.file_alias(self.source)
        refused = self.resolve([entry], output=alias)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("output-is-source", refused.stderr)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(alias.read_bytes(), original)

    def test_output_cannot_alias_the_preserved_lock(self):
        entry = self.entry("checker")
        created = self.resolve([entry])
        self.assertEqual(created.returncode, 0, created.stderr)
        original = self.lock.read_bytes()
        alias = self.file_alias(self.lock)
        windows = self.entry("windows-artifact", platform={"os": "windows", "arch": "x86_64"})
        entry["platforms"].extend(windows["platforms"])
        refused = self.resolve([entry], baseline=self.lock, output=alias)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("output-is-preserved-lock", refused.stderr)
        self.assertEqual(self.lock.read_bytes(), original)
        self.assertEqual(alias.read_bytes(), original)

    def test_output_cannot_land_in_the_staged_directory(self):
        for name, output_name in (("existing", "program.exe"), ("new", "external-lock.json")):
            with self.subTest(output=output_name):
                entry = self.entry(name)
                tree = self.root / "staged" / name
                alias = tree.with_name(name.upper())
                if not alias.exists():
                    alias = tree
                self.assertTrue(tree.samefile(alias))
                refused = self.resolve([entry], output=alias / output_name)
                self.assertEqual(refused.returncode, 1, refused.stderr)
                self.assertIn("output-in-staged-tree", refused.stderr)
                self.assertEqual((tree / "program.exe").read_bytes(), name.encode("utf-8"))
                self.assertFalse((tree / "external-lock.json").exists())

    def test_unavailable_exact_platforms_and_invalid_dependencies_are_refused(self):
        provider = self.entry("checker", kind="provider", requires=("host",))
        host = self.entry("host", requires=("runtime",))
        runtime = self.entry("runtime", platform={"os": "linux", "arch": "x86_64"})
        cyclic_pin = dict(runtime["platforms"][0], platform=self.platform)
        cyclic_runtime = dict(runtime, platforms=[cyclic_pin], requires=["host"])
        for entries, reason in (([provider, host], "missing-requirement"), ([provider, host, runtime], "missing-platform"),
                                ([provider, host, cyclic_runtime], "cyclic-requirement")):
            with self.subTest(reason=reason):
                self.lock = self.root / f"{reason}.json"
                result = self.resolve(entries)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertFalse(self.lock.exists())

    def test_changed_bytes_and_extra_files_leave_the_previous_lock(self):
        entry = self.entry("checker")
        result = self.resolve([entry])
        self.assertEqual(result.returncode, 0, result.stderr)
        before = self.lock.read_bytes()
        tree = self.root / "staged/checker"
        extra = tree / "extra.dll"
        extra.write_bytes(b"unlisted")
        result = self.resolve([entry])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("unexpected-tree-contents", result.stderr)
        self.assertEqual(self.lock.read_bytes(), before)
        extra.unlink()
        (tree / "program.exe").write_bytes(b"different")
        result = self.resolve([entry])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("published-digest-mismatch", result.stderr)
        self.assertEqual(self.lock.read_bytes(), before)

    def test_emulation_uses_a_different_host_architecture(self):
        emulated = dict(self.platform, emulated_on="aarch64")
        entry = self.entry("checker", platform=emulated)
        result = self.resolve([entry])
        self.assertEqual(result.returncode, 0, result.stderr)
        before = self.lock.read_bytes()
        self.assertEqual(json.loads(before)["entries"][0]["platforms"][0]["platform"], emulated)
        entry["platforms"][0]["platform"] = dict(emulated, emulated_on=emulated["arch"])
        refused = self.resolve([entry])
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("emulated_on", refused.stderr)
        self.assertEqual(self.lock.read_bytes(), before)

    def test_duplicate_pins_and_nonportable_stage_paths_are_refused(self):
        entry = self.entry("checker")
        pin = entry["platforms"][0]
        for pins, reason in (([pin, pin], "duplicate-platform"), ([dict(pin, tree="../stage")], "bad-source")):
            with self.subTest(reason=reason):
                self.lock = self.root / f"{reason}.json"
                result = self.resolve([dict(entry, platforms=pins)])
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertFalse(self.lock.exists())


class TraceDeliveryTests(unittest.TestCase):
    """Decision 0062: in an agent-owned project the two confirming reviewers record the delivery from the trace
    they judged, at the trace's clock, for their own confirmation not yet committed at the traced commit."""

    REVIEWERS = ["purpose-session", "checks-session"]
    REPORTS = ["https://example.org/purpose", "https://example.org/checks"]

    def setUp(self):
        import confirm

        self.confirm = confirm
        self.ours = {"ticket": "owner-1", "kind": "confirm-baseline", "target": "sha256:" + "b" * 64,
                     "actor": {"id": "owner", "session": "reviewers:purpose-session+checks-session",
                               "started_by": "worker"}}
        self.identity = confirm.canonical.identity(self.ours)
        self.earlier = {"kind": "act", "body": {"ticket": "earlier"}}

    def problem(self, entries, committed=(), reviewers=None):
        return self.confirm.reviewers_delivery_problem(list(entries), list(committed), self.identity,
                                                       reviewers or self.REVIEWERS) or "accepted"

    def test_accepts_the_reviewers_own_confirmation_not_yet_committed(self):
        self.assertEqual(self.problem([self.earlier, {"kind": "act", "body": self.ours}], [self.earlier]), "accepted")

    def test_refuses_a_confirmation_missing_from_this_checkout(self):
        self.assertIn("not in this checkout's owner ledger", self.problem([self.earlier]))

    def test_refuses_a_confirmation_other_reviewers_made(self):
        entries = [{"kind": "act", "body": self.ours}]
        self.assertIn("not made by these two confirming reviewers",
                      self.problem(entries, reviewers=["checks-session", "purpose-session"]))
        self.assertIn("not made by these two confirming reviewers",
                      self.problem(entries, reviewers=["purpose-session", "another-session"]))
        terminal = dict(self.ours, actor=dict(self.ours["actor"], session="terminal-1234"))
        self.identity = self.confirm.canonical.identity(terminal)
        self.assertIn("not made by these two confirming reviewers", self.problem([{"kind": "act", "body": terminal}]))

    def test_refuses_a_confirmation_already_committed_at_the_traced_commit(self):
        entries = [{"kind": "act", "body": self.ours}]
        self.assertIn("already committed at the traced commit", self.problem(entries, entries))

    def run_delivery(self, request, *, check_only=False, preview=None, committed=None):
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work).resolve()
            ledger = root / "records/owner.ledger"
            ledger.parent.mkdir(parents=True)
            ledger.write_text("ledger bytes\n", encoding="utf-8")
            trace = root / "trace"
            trace.mkdir()
            (trace / "status.json").write_text("{}\n", encoding="utf-8")
            project = root / "project"
            (project / "records").mkdir(parents=True)
            if committed is not None:
                # The commit's own owner ledger, as the rebuilt project has it from the archive.
                (project / "records/owner.ledger").write_text("committed bytes\n", encoding="utf-8")
            request = dict(request, root=str(project), owner_ledger="records/owner.ledger")
            entries = [self.earlier, {"kind": "act", "body": self.ours}]
            record = {"kind": "delivery", "body": {"intent": "0001", "baseline": "sha256:" + "b" * 64,
                                                   "confirmation": self.identity, "delivered_at": request.get("as_of")}}
            calls = []

            def kernel(command, verb, payload):
                calls.append(verb)
                if verb == "ledger-read":
                    read = pathlib.Path(payload["ledger"])
                    if read == project / "records/owner.ledger" and read.read_text(encoding="utf-8") == "committed bytes\n":
                        return {"entries": committed, "torn": False}
                    return {"entries": entries, "torn": False}
                if verb == "status":
                    return {}
                if verb == "ledger-append":
                    self.appended = payload
                    return {"appended": "sha256:" + "c" * 64}
                raise AssertionError(verb)

            args = argparse.Namespace(intent="0001", trace=trace, reviewers=self.REVIEWERS, reports=self.REPORTS,
                                      kernel=["kernel"], check_only=check_only)
            output = io.StringIO()
            with patch.object(self.confirm, "ROOT", root), \
                    patch.object(self.confirm, "rebuild_trace", return_value=(request, b"{}\n", "c" * 40, None)), \
                    patch.object(self.confirm, "git_head", return_value="c" * 40), \
                    patch.object(self.confirm.host, "kernel", side_effect=kernel), \
                    patch.object(self.confirm, "preview_delivery",
                                 return_value=preview or (record, {"owner": "owner"})) as previewed, \
                    contextlib.redirect_stdout(output):
                try:
                    code = self.confirm.record_trace_delivery(args)
                except self.confirm.DeliveryRefused as refused:
                    code, _ = 1, output.write(f"refused: {refused}")
            return code, output.getvalue(), calls, previewed

    def test_records_the_delivery_at_the_trace_clock_against_the_reviewed_head(self):
        code, output, calls, previewed = self.run_delivery({"as_of": 1_797_712_625})
        self.assertEqual(code, 0, output)
        self.assertEqual(previewed.call_args.args[3], 1_797_712_625)
        self.assertEqual(calls[-1], "ledger-append")
        self.assertEqual(self.appended["if_previous"], self.confirm.canonical.identity({"kind": "act", "body": self.ours}))
        self.assertEqual(self.appended["body"]["delivered_at"], 1_797_712_625)

    def test_refuses_in_the_flow_a_confirmation_the_traced_commit_already_holds(self):
        # Decision 0062: a confirmation committed at the traced commit cannot be given a delivery from a trace.
        code, output, calls, _ = self.run_delivery({"as_of": 1_797_712_625},
                                                   committed=[self.earlier, {"kind": "act", "body": self.ours}])
        self.assertEqual(code, 1, output)
        self.assertIn("already committed at the traced commit", output)
        self.assertNotIn("ledger-append", calls)
        code, output, calls, _ = self.run_delivery({"as_of": 1_797_712_625}, committed=[self.earlier])
        self.assertEqual(code, 0, output)
        self.assertEqual(calls[-1], "ledger-append")

    def test_check_only_records_nothing(self):
        code, output, calls, _ = self.run_delivery({"as_of": 1_797_712_625}, check_only=True)
        self.assertEqual(code, 0, output)
        self.assertNotIn("ledger-append", calls)

    def test_refuses_a_trace_that_states_no_clock(self):
        for request in ({}, {"as_of": 1.5}, {"as_of": True}):
            with self.subTest(request=request):
                code, output, calls, previewed = self.run_delivery(request)
                self.assertEqual(code, 1, output)
                self.assertIn("states no clock", output)
                self.assertNotIn("status", calls)
                self.assertFalse(previewed.called)

    def test_refuses_a_delivery_for_a_confirmation_the_reviewers_did_not_make(self):
        other = {"kind": "delivery", "body": {"intent": "0001", "confirmation": "sha256:" + "d" * 64,
                                              "delivered_at": 1_797_712_625}}
        code, output, calls, _ = self.run_delivery({"as_of": 1_797_712_625}, preview=(other, {}))
        self.assertEqual(code, 1, output)
        self.assertIn("not in this checkout's owner ledger", output)
        self.assertNotIn("ledger-append", calls)

    def test_main_takes_the_delivery_only_from_two_reviewers_and_a_trace(self):
        for argv, message in ((["--deliver"], "needs --trace"),
                              (["--deliver", "--trace", "t"], "needs --trace, --reviewers and --reports"),
                              (["--deliver", "--trace", "t", "--reviewers", "a", "b", "--reports", "https://x/1",
                                "https://x/2", "--delivered-at", "1"], "from the published trace alone")):
            with self.subTest(argv=argv), patch.object(sys, "argv", ["confirm.py", "--intent", "0001", *argv,
                                                                       "--kernel", "kernel"]), \
                    contextlib.redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit):
                self.confirm.main()
            self.assertIn(message, error.getvalue())


class TraceConfirmationTests(unittest.TestCase):
    """Decision 0048: the owner confirms from the published combined trace by rebuilding its exact
    staged project from the protected commit and the published files, never from a summary."""

    def setUp(self):
        NativeConfirmationTests.setUp(self)
        import tarfile

        self.commit = "c" * 40
        self.trace = self.root / "trace"
        files = {"dodona.toml": b'[project]\nname = "dodona"\n# staged\n', "out/a/source.json": b"{}\n",
                 "checks.ledger": b"ledger bytes"}
        for path, data in files.items():
            target = self.trace / "staged" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        ident = lambda data: "sha256:" + hashlib.sha256(data).hexdigest()
        self.inputs = {"commit": self.commit, "ledgers": {"checks.ledger": ident(files["checks.ledger"])},
                       "files": {"dodona.toml": ident(files["dodona.toml"]),
                                 "out/a/source.json": ident(files["out/a/source.json"])}}
        self.write_inputs()
        self.site = {"platform": {"os": "linux", "arch": "x86_64"}, "writer": "ci", "tools": [],
                     "providers": {"p.one": {"command": ["/runner/python", "providers/one.py"], "code": ["providers/one.py"]},
                                   "p.two": {"command": ["/runner/python", "providers/two.py", "--x"], "code": []}}}
        traced = dict(self.request, root="/where/the/trace/ran", ledgers=["checks.ledger"], site=self.site)
        (self.trace / "request.json").write_text(json.dumps(traced), encoding="utf-8")
        (self.trace / "status.json").write_bytes((self.confirm.canonical.encode(self.view) + "\n").encode())
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            for name, data in (("dodona.toml", b'[project]\nname = "dodona"\n'), ("intents/1.md", b"one\n")):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        self.archive = archive.getvalue()
        self.head, self.protected = self.commit, True
        self.seen = []

    def write_inputs(self):
        (self.trace / "inputs.json").write_text(json.dumps(self.inputs), encoding="utf-8")

    def run_trace(self, answers, responses):
        def kernel(command, verb, request):
            if verb == "status":
                self.status_requests = getattr(self, "status_requests", []) + [request]
                root = pathlib.Path(request["root"])
                owner = root / "records/owner.ledger"
                self.seen.append({"root": root, "toml": (root / "dodona.toml").read_bytes(),
                                  "owner_bytes": owner.read_bytes() if owner.exists() else None,
                                  "source": (root / "out/a/source.json").read_bytes(),
                                  "intents": (root / "intents/1.md").is_file(),
                                  "owner": (root / "records/owner.ledger").exists()})
            return responses.pop(0)

        argv = ["confirm.py", "--intent", "0001", "--trace", str(self.trace), *getattr(self, "check_only", []),
                *getattr(self, "extra_argv", []), "--kernel", "kernel"]
        selection = (self.authored, "protected policy", {"reference": {"commit": "4" * 40, "identity": self.policy_digest}})
        output = io.StringIO()
        tty = getattr(self, "tty", not getattr(self, "check_only", []))
        with patch.object(self.confirm, "ROOT", self.root), patch.object(sys, "argv", argv), \
                patch.object(sys.stdin, "isatty", return_value=tty), patch.object(output, "isatty", return_value=tty), \
                patch.object(self.confirm.status, "policy_selection", return_value=selection), \
                patch.object(self.confirm.status, "written_criteria", return_value=self.written), \
                (contextlib.nullcontext() if getattr(self, "head_patch", False)
                 else patch.object(self.confirm, "git_head", return_value=self.head)), \
                patch.object(self.confirm, "on_protected_main", return_value=self.protected), \
                patch.object(self.confirm, "git_archive", return_value=self.archive), \
                patch.object(self.confirm.host, "kernel", side_effect=kernel) as judge, \
                patch("builtins.input", side_effect=answers), contextlib.redirect_stdout(output):
            code = self.confirm.main()
        return code, output.getvalue(), judge.call_args_list

    def test_trace_confirmation_judges_the_rebuilt_project_and_appends_here(self):
        code, output, calls = self.run_trace(["0001"], [self.view, self.view, {"appended": self.baseline}])
        self.assertEqual(code, 0, output)
        self.assertEqual([call.args[1] for call in calls], ["status", "status", "ledger-append"])
        first = self.seen[0]
        self.assertNotEqual(first["root"], self.root)
        self.assertEqual(first["toml"], b'[project]\nname = "dodona"\n# staged\n')
        self.assertEqual(first["source"], b"{}\n")
        self.assertTrue(first["intents"])
        self.assertFalse(first["root"].exists(), "the rebuilt project is removed after review")
        appended = calls[-1].args[2]
        self.assertEqual(appended["ledger"], str(self.ledger))
        self.assertIsNone(appended["if_previous"])
        self.assertEqual(appended["body"]["target"], self.baseline)
        self.assertIn(self.commit, output)

    # Decision 0053: two confirming reviewers record the entry; the terminal is no longer what shows who confirmed.
    REVIEWERS = ["local-PurposeReviewer", "local-ChecksReviewer"]
    REPORTS = ["https://github.com/sloik/dodona/issues/178#issuecomment-1",
               "https://github.com/sloik/dodona/issues/178#issuecomment-2"]

    def run_reviewed(self, *, tty=False, extra=None):
        self.tty = tty
        self.extra_argv = extra if extra is not None else ["--reviewers", *self.REVIEWERS, "--reports", *self.REPORTS]
        return self.run_trace(EOFError("no terminal"), [self.view, self.view, {"appended": self.baseline}])

    def test_reviewer_confirmation_names_both_sessions_and_reports(self):
        code, output, calls = self.run_reviewed()
        self.assertEqual(code, 0, output)
        body = calls[-1].args[2]["body"]
        self.assertEqual(body["actor"]["session"], "reviewers:local-PurposeReviewer+local-ChecksReviewer")
        self.assertEqual(body["actor"]["started_by"], body["worker"]["id"])
        # Both kernels close the act record: an undefined field would make it malformed and graded self.
        self.assertEqual(set(body) - {"ticket", "kind", "target", "lineage", "result", "actor", "worker"}, set())
        for report in self.REPORTS:
            self.assertIn(report, output, "the preview shows both reports")

    def test_the_reviewer_entry_is_well_formed_and_graded_helper_by_kernel2(self):
        code, output, calls = self.run_reviewed()
        self.assertEqual(code, 0, output)
        body = calls[-1].args[2]["body"]
        script = ("const a=require(process.argv[1]);const r=JSON.parse(require('fs').readFileSync(0,'utf8'));"
                  "process.stdout.write(JSON.stringify({malformed:a.isMalformed(r),grade:a.gradeAct(r,{})}))")
        done = subprocess.run(["node", "-e", script, str(ROOT / "kernel2" / "acts.js")], input=json.dumps(body).encode(),
                              capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        judged = json.loads(done.stdout)
        self.assertFalse(judged["malformed"], body)
        self.assertEqual(judged["grade"]["level"], "helper")

    def test_without_a_terminal_and_without_reviewers_nothing_is_recorded(self):
        code, output, calls = self.run_reviewed(extra=[])
        self.assertEqual(code, 2, output)
        self.assertIn("refused", output)
        self.assertEqual(calls, [])
        self.assertFalse(self.ledger.exists())

    def test_reviewer_arguments_must_be_two_distinct_sessions_and_two_reports(self):
        for extra in (["--reviewers", "local-A", "local-A", "--reports", *self.REPORTS],
                      ["--reviewers", *self.REVIEWERS],
                      ["--reviewers", "local-A", "has space", "--reports", *self.REPORTS],
                      ["--reviewers", *self.REVIEWERS, "--reports", "not-a-link", self.REPORTS[1]]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.run_reviewed(extra=extra)
            self.assertFalse(self.ledger.exists())

    def test_planted_defect_a_record_that_drops_the_reviewer_sessions_is_refused(self):
        dropped = lambda intent_id, intent, baseline, identity=None: self.original_record(intent_id, intent, baseline, None)
        self.original_record = self.confirm.record
        with patch.object(self.confirm, "record", side_effect=dropped):
            code, output, calls = self.run_reviewed()
        self.assertEqual(code, 1, output)
        self.assertIn("does not name the reviewers", output)
        self.assertNotIn("ledger-append", [call.args[1] for call in calls])
        self.assertFalse(self.ledger.exists())

    def assert_refused(self, reason, responses=()):
        code, output, calls = self.run_trace([], list(responses))
        self.assertEqual(code, 1, output)
        self.assertIn(reason, output)
        self.assertFalse(self.ledger.exists())
        return calls

    def test_trace_confirmation_refuses_a_file_that_differs_from_its_identity(self):
        (self.trace / "staged/out/a/source.json").write_bytes(b'{"changed": true}\n')
        self.assertEqual(self.assert_refused("out/a/source.json does not match the published identity"), [])

    def test_trace_confirmation_refuses_a_changed_ledger(self):
        (self.trace / "staged/checks.ledger").write_bytes(b"other ledger")
        self.assert_refused("checks.ledger does not match the published identity")

    def test_trace_confirmation_refuses_a_missing_file(self):
        (self.trace / "staged/out/a/source.json").unlink()
        self.assert_refused("out/a/source.json is missing from the trace")

    def test_trace_confirmation_refuses_an_unlisted_file(self):
        (self.trace / "staged/out/a/extra.json").write_bytes(b"{}")
        self.assert_refused("out/a/extra.json is in the trace but not in inputs.json")

    def test_trace_confirmation_reproduces_with_the_commits_ledger_and_previews_with_the_working_one(self):
        self.ledger.write_bytes(b"working ledger")
        entry = {"kind": "act", "body": {"ticket": "earlier"}}
        snapshot = {"entries": [entry], "torn": False}
        responses = [snapshot, self.view, self.view, snapshot, {"appended": self.baseline}]
        code, output, calls = self.run_trace(["0001"], responses)
        self.assertEqual(code, 0, output)
        self.assertEqual([call.args[1] for call in calls],
                         ["ledger-read", "status", "status", "ledger-read", "ledger-append"])
        self.assertEqual([seen["owner_bytes"] for seen in self.seen], [None, b"working ledger"])
        self.assertEqual(calls[-1].args[2]["if_previous"], self.confirm.canonical.identity(entry))

    def test_trace_confirmation_refuses_a_configuration_that_does_not_extend_the_commits(self):
        data = b'[project]\nname = "elsewhere"\n'
        (self.trace / "staged/dodona.toml").write_bytes(data)
        self.inputs["files"]["dodona.toml"] = "sha256:" + hashlib.sha256(data).hexdigest()
        self.write_inputs()
        self.assert_refused("the staged dodona.toml must extend the commit's own configuration")

    def test_trace_check_only_reproduces_and_previews_without_a_terminal_or_a_write(self):
        argv_extra = ["--check-only"]
        self.check_only = argv_extra
        code, output, calls = self.run_trace([], [self.view, self.view])
        self.assertEqual(code, 0, output)
        self.assertIn("check only", output)
        self.assertEqual([call.args[1] for call in calls], ["status", "status"])
        self.assertFalse(self.ledger.exists())

    def rewrite_site(self, providers):
        traced = json.loads((self.trace / "request.json").read_text(encoding="utf-8"))
        traced["site"] = dict(traced["site"], providers=providers)
        (self.trace / "request.json").write_text(json.dumps(traced), encoding="utf-8")

    def test_trace_status_runs_the_providers_under_this_machines_interpreter(self):
        self.check_only = ["--check-only"]
        code, output, calls = self.run_trace([], [self.view, self.view])
        self.assertEqual(code, 0, output)
        for request in self.status_requests:
            providers = request["site"]["providers"]
            self.assertEqual(providers["p.one"]["command"], [sys.executable, "providers/one.py"])
            self.assertEqual(providers["p.two"]["command"], [sys.executable, "providers/two.py", "--x"])
            self.assertEqual(providers["p.one"]["code"], ["providers/one.py"])
            self.assertEqual({k: v for k, v in request["site"].items() if k != "providers"},
                             {k: v for k, v in self.site.items() if k != "providers"})
        self.assertIn("/runner/python", output)
        self.assertIn(json.dumps(sys.executable)[1:-1], output)

    def test_trace_status_is_rebuilt_at_the_clock_the_trace_published(self):
        # Decision 0062: the published request carries the trace's clock, so a rebuilt status derives at it.
        traced = json.loads((self.trace / "request.json").read_text(encoding="utf-8"))
        (self.trace / "request.json").write_text(json.dumps(dict(traced, as_of=1_797_712_625)), encoding="utf-8")
        self.check_only = ["--check-only"]
        code, output, _ = self.run_trace([], [self.view, self.view])
        self.assertEqual(code, 0, output)
        self.assertTrue(self.status_requests)
        self.assertEqual([request.get("as_of") for request in self.status_requests],
                         [1_797_712_625] * len(self.status_requests))

    def test_trace_refuses_providers_that_ran_under_different_interpreters(self):
        self.rewrite_site({"p.one": {"command": ["/runner/python", "a.py"], "code": []},
                           "p.two": {"command": ["/usr/bin/node", "b.js"], "code": []}})
        self.assert_refused("do not share one interpreter")

    def test_trace_names_the_interpreter_before_status_starts_any_provider(self):
        self.check_only = ["--check-only"]
        code, output, calls = self.run_trace([], [self.view, self.view])
        self.assertEqual(code, 0, output)
        announcement = output.index("status will start the trace's providers under")
        self.assertLess(announcement, output.index('"owner_ledger"'))
        self.assertIn("/runner/python", output[announcement:].splitlines()[0])

    def test_trace_refuses_a_request_whose_ledgers_are_not_text(self):
        traced = json.loads((self.trace / "request.json").read_text(encoding="utf-8"))
        (self.trace / "request.json").write_text(json.dumps(dict(traced, ledgers=[1, "checks.ledger"])), encoding="utf-8")
        self.assert_refused("must read exactly the ledgers inputs.json identifies")

    def test_trace_refuses_a_provider_without_a_command(self):
        for command in ([], None, [7], "python a.py", ["/runner/python", 7]):
            with self.subTest(command=command):
                self.rewrite_site({"p.one": {"command": command, "code": []}})
                self.assert_refused("must each start with an interpreter")

    def publish(self, path, data, section="files"):
        target = self.trace / "staged" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self.inputs[section][path] = "sha256:" + hashlib.sha256(data).hexdigest()
        self.write_inputs()

    def test_trace_confirmation_refuses_a_trace_supplied_owner_ledger(self):
        self.publish("records/owner.ledger", b"forged confirmations", "ledgers")
        self.assert_refused("the trace may not supply the owner ledger")

    def test_trace_confirmation_refuses_a_path_listed_as_ledger_and_file(self):
        self.inputs["files"]["checks.ledger"] = self.inputs["ledgers"]["checks.ledger"]
        self.write_inputs()
        self.assert_refused("lists checks.ledger both as a ledger and as a file")

    def test_trace_confirmation_refuses_a_request_for_another_project_or_owner_ledger(self):
        for field, value in (("project", "trace-claim-coverage.toml"), ("owner_ledger", "checks.ledger")):
            with self.subTest(field=field):
                traced = json.loads((self.trace / "request.json").read_text(encoding="utf-8"))
                (self.trace / "request.json").write_text(json.dumps(dict(traced, **{field: value})), encoding="utf-8")
                self.assert_refused("must judge dodona.toml with records/owner.ledger")
                (self.trace / "request.json").write_text(json.dumps(traced), encoding="utf-8")

    def test_trace_confirmation_refuses_a_request_reading_other_ledgers(self):
        traced = json.loads((self.trace / "request.json").read_text(encoding="utf-8"))
        (self.trace / "request.json").write_text(json.dumps(dict(traced, ledgers=["checks.ledger", "other.ledger"])),
                                                 encoding="utf-8")
        self.assert_refused("must read exactly the ledgers inputs.json identifies")

    def test_trace_confirmation_refuses_paths_that_are_not_plain(self):
        for path in ("/abs/file", "C:/file", "a\\b", "a//b", "./a", "a/../b"):
            with self.subTest(path=path):
                self.setUp()
                self.inputs["files"][path] = self.inputs["files"]["dodona.toml"]
                self.write_inputs()
                self.assert_refused("is not a plain relative path")

    def test_trace_confirmation_refuses_a_symlinked_staged_file(self):
        source = self.trace / "staged/out/a/source.json"
        real = self.root / "elsewhere.json"
        real.write_bytes(source.read_bytes())
        source.unlink()
        source.symlink_to(real)
        self.assert_refused("out/a/source.json is missing from the trace")

    def test_trace_confirmation_refuses_an_owner_ledger_changed_during_review(self):
        def edit(prompt):
            self.ledger.write_bytes(b"concurrent")
            return "0001"

        snapshot = {"entries": [{"kind": "act", "body": {"ticket": "other"}}], "torn": False}
        code, output, calls = self.run_trace(edit, [self.view, self.view, snapshot])
        self.assertEqual(code, 1, output)
        self.assertIn("the owner ledger changed during review", output)

    def test_trace_confirmation_refuses_a_checkout_moved_during_review(self):
        heads = iter([self.commit, "e" * 40])
        with patch.object(self.confirm, "git_head", side_effect=lambda: next(heads)):
            self.head_patch = True
            code, output, calls = self.run_trace(["0001"], [self.view, self.view])
        self.assertEqual(code, 1, output)
        self.assertIn("this checkout moved off the traced commit during review", output)
        self.assertFalse(self.ledger.exists())

    def test_trace_refuses_other_modes_beside_it(self):
        for extra in (["--native-request", "r.json"], ["--as-of", "1"], ["--policy-ref", "main"],
                      ["--delivered-at", "1"], ["--observation", "o.json"]):
            with self.subTest(extra=extra):
                argv = ["confirm.py", "--intent", "0001", "--trace", str(self.trace), *extra, "--kernel", "kernel"]
                error = io.StringIO()
                with patch.object(sys, "argv", argv), contextlib.redirect_stderr(error):
                    with self.assertRaises(SystemExit) as stopped:
                        self.confirm.main()
                self.assertEqual(stopped.exception.code, 2)
                self.assertIn("--trace confirms from the published trace alone", error.getvalue())

    def test_trace_confirmation_refuses_a_file_that_replaces_the_commits_own(self):
        data = b"altered intent\n"
        (self.trace / "staged/intents").mkdir()
        (self.trace / "staged/intents/1.md").write_bytes(data)
        self.inputs["files"]["intents/1.md"] = "sha256:" + hashlib.sha256(data).hexdigest()
        self.write_inputs()
        self.assert_refused("intents/1.md would replace a file of the protected commit")

    def test_trace_confirmation_refuses_a_path_outside_the_project(self):
        self.inputs["files"]["../escape"] = self.inputs["files"]["dodona.toml"]
        self.write_inputs()
        self.assert_refused("is not a plain relative path")

    def test_trace_confirmation_refuses_a_trace_of_another_commit(self):
        self.head = "d" * 40
        self.assert_refused("the trace is of " + self.commit + ", but this checkout is at " + "d" * 40)

    def test_trace_confirmation_refuses_a_commit_off_protected_main(self):
        self.protected = False
        self.assert_refused("is not on the protected main branch")

    def test_trace_confirmation_refuses_status_other_than_the_published_one(self):
        changed = copy.deepcopy(self.view)
        changed["report"]["intents"]["0001"]["status"] = "confirmed"
        self.assert_refused("native status of the rebuilt project differs from the published status.json", [changed])

    def test_trace_confirmation_refuses_a_trace_changed_during_review(self):
        def edit(prompt):
            (self.trace / "status.json").write_bytes(b"{}\n")
            return "0001"

        code, output, calls = self.run_trace(edit, [self.view, self.view])
        self.assertEqual(code, 1, output)
        self.assertIn("the published trace changed during review", output)
        self.assertFalse(self.ledger.exists())


class CheckStatesPlantedTests(unittest.TestCase):
    """The every-state comparison counts a planted defect as caught only when the defective copy
    disagrees with the model; a missed, stale or unfinished plant is never a catch (issue 235)."""

    # Two states of the evidence model: a record under the current tool, then the tool repinned.
    DUMP = ("State 1:\n"
            "/\\ defHash = (\"d1\" :> 0)\n/\\ toolHash = 0\n"
            "/\\ ledger = {[ob |-> \"o1\", key |-> [deps |-> (\"d1\" :> 0), tool |-> 0], verdict |-> \"passed\"]}\n"
            "/\\ running = {}\n/\\ report = (\"o1\" :> \"passed\")\n\n"
            "State 2:\n"
            "/\\ defHash = (\"d1\" :> 0)\n/\\ toolHash = 1\n"
            "/\\ ledger = {[ob |-> \"o1\", key |-> [deps |-> (\"d1\" :> 0), tool |-> 0], verdict |-> \"passed\"]}\n"
            "/\\ running = {}\n/\\ report = (\"o1\" :> \"unknown\")\n")
    # A stand-in kernel that answers the `states` command for evidence the way the model does.
    KERNEL = (
        "import json\nimport sys\n\n"
        "TOOL_MATTERS = True\n"
        "# a remark that changes nothing\n"
        "if sys.argv[1:] != ['states']:\n    sys.exit(4)\n"
        "request = json.load(sys.stdin)\n"
        "results = []\n"
        "for state in request['states']:\n"
        "    out = {}\n"
        "    for name, obligation in request['obligations'].items():\n"
        "        deps = obligation['depends_on']\n"
        "        def counts(entry):\n"
        "            return (entry['obligation'] == name and (entry['tool'] == state['tool'] or not TOOL_MATTERS)\n"
        "                    and entry['inputs'] == {d: state['definitions'][d] for d in deps})\n"
        "        verdicts = {r['verdict'] for r in state['records'] if counts(r)}\n"
        "        status = 'conflict' if len(verdicts) > 1 else (verdicts.pop() if verdicts else 'unknown')\n"
        "        out[name] = {'status': status, 'pending': status == 'unknown' and any(counts(r) for r in state['running'])}\n"
        "    results.append(out)\n"
        "print(json.dumps({'results': results}))\n")
    BUILD = "import pathlib\nimport sys\nsys.exit(1 if 'BREAK' in pathlib.Path(sys.argv[1], 'kernel.py').read_text() else 0)\n"
    DEFECTS = [
        {"name": "a record under another tool counts", "file": "kernel.py",
         "find": "TOOL_MATTERS = True", "replace": "TOOL_MATTERS = False"},
        {"name": "a remark is reworded", "file": "kernel.py",
         "find": "# a remark that changes nothing", "replace": "# a remark that still changes nothing"},
        {"name": "the text to replace is gone", "file": "kernel.py", "find": "NOT_IN_THE_KERNEL", "replace": "x"},
        {"name": "the text to replace is there twice", "file": "kernel.py", "find": "counts(", "replace": "tally("},
        {"name": "the kernel stops answering", "file": "kernel.py",
         "find": "request = json.load(sys.stdin)", "replace": "sys.exit(3)"},
        {"name": "the kernel no longer builds", "file": "kernel.py",
         "find": "# a remark that changes nothing", "replace": "# BREAK"},
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = pathlib.Path(self.tmp.name)
        self.kernel = base / "stand-in"
        self.kernel.mkdir()
        (self.kernel / "kernel.py").write_text(self.KERNEL, encoding="utf-8")
        (self.kernel / "build.py").write_text(self.BUILD, encoding="utf-8")
        (self.kernel / "defects.json").write_text(json.dumps({"defects": self.DEFECTS}), encoding="utf-8")
        self.dump = base / "states.txt"
        self.dump.write_text(self.DUMP, encoding="utf-8")
        self.settings = base / "settings.json"
        self.settings.write_text(json.dumps({"obligations": {"o1": {"depends_on": ["d1"]}}}), encoding="utf-8")
        self.before = {p.name: p.read_bytes() for p in self.kernel.iterdir()}
        stand_in = {"directory": self.kernel,
                    "build": lambda copy: [sys.executable, str(copy / "build.py"), str(copy)],
                    "command": lambda copy: [sys.executable, str(copy / "kernel.py")]}
        self.kernels = patch.dict(check_states.KERNELS, {"stand-in": stand_in})
        self.kernels.start()

    def tearDown(self):
        self.kernels.stop()
        self.tmp.cleanup()

    def run_tool(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = check_states.main(list(argv))
        return code, out.getvalue()

    def planted(self, name):
        code, output = self.run_tool("--model", "kernel", "--dump", str(self.dump), "--settings", str(self.settings),
                                     "--planted", f"stand-in:{name}")
        self.assertEqual({p.name: p.read_bytes() for p in self.kernel.iterdir()}, self.before,
                         "planting must change only the copy")
        return code, output, json.loads(output.strip().splitlines()[-1])

    def test_the_unchanged_stand_in_agrees(self):
        code, output = self.run_tool("--model", "kernel", "--dump", str(self.dump), "--settings", str(self.settings),
                                     "--", sys.executable, str(self.kernel / "kernel.py"))
        self.assertEqual(code, 0, output)
        self.assertEqual(json.loads(output.strip().splitlines()[-1]),
                         {"model": "kernel", "states": 2, "differences": 0, "all_agree": True})

    def test_a_defect_that_changes_an_answer_is_caught(self):
        code, output, summary = self.planted("a record under another tool counts")
        self.assertEqual(code, 0, output)
        self.assertEqual(summary["outcome"], "caught")
        self.assertIs(summary["caught"], True)
        self.assertEqual(summary["differences"], 1)
        self.assertEqual(summary["defect"], "a record under another tool counts")
        self.assertEqual(summary["kernel"], "stand-in")

    def test_a_defect_every_state_agrees_with_is_missed(self):
        code, output, summary = self.planted("a remark is reworded")
        self.assertEqual(code, 1, output)
        self.assertEqual(summary["outcome"], "missed")
        self.assertIs(summary["caught"], False)
        self.assertIn("MISSED", output)

    def test_absent_or_repeated_text_to_replace_is_stale(self):
        for name in ("the text to replace is gone", "the text to replace is there twice"):
            code, output, summary = self.planted(name)
            self.assertEqual(code, 2, output)
            self.assertEqual(summary["outcome"], "stale")
            self.assertIs(summary["caught"], False)
            self.assertIn("STALE", output)

    def test_a_kernel_that_stops_answering_is_unfinished_not_caught(self):
        code, output, summary = self.planted("the kernel stops answering")
        self.assertEqual(code, 2, output)
        self.assertEqual(summary["outcome"], "unfinished")
        self.assertIs(summary["caught"], False)

    def test_a_copy_that_does_not_build_is_broken_not_caught(self):
        code, output, summary = self.planted("the kernel no longer builds")
        self.assertEqual(code, 2, output)
        self.assertEqual(summary["outcome"], "broken")
        self.assertIs(summary["caught"], False)

    def test_an_unknown_defect_or_kernel_is_refused(self):
        code, output, summary = self.planted("no such defect")
        self.assertEqual(code, 2, output)
        self.assertIs(summary["caught"], False)
        with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stderr(io.StringIO()):
            check_states.main(["--model", "kernel", "--dump", str(self.dump), "--planted", "nowhere:x"])
        self.assertEqual(stopped.exception.code, 2)

    def test_a_disagreeing_unchanged_kernel_proves_nothing(self):
        # A dump whose model answer no kernel gives: every defect would "differ", so nothing is shown.
        self.dump.write_text(self.DUMP.replace('("o1" :> "unknown")', '("o1" :> "failed")'), encoding="utf-8")
        code, output, summary = self.planted("a record under another tool counts")
        self.assertEqual(code, 2, output)
        self.assertEqual(summary["outcome"], "unfinished")
        self.assertIs(summary["caught"], False)

    def test_an_empty_dump_proves_nothing(self):
        self.dump.write_text("", encoding="utf-8")
        code, output, summary = self.planted("a record under another tool counts")
        self.assertEqual(code, 2, output)
        self.assertIs(summary["caught"], False)


class MatchActTests(unittest.TestCase):
    """Decision 0073: the checks reviewer's judgment is recorded as match-check acts. A real kernel grades and
    writes here; only the project's native status is stood in for, by the same kernel's own scenario."""

    REVIEWERS = ["local-PurposeReviewer", "local-ChecksReviewer"]
    REPORTS = ["https://example.invalid/reports/purpose", "https://example.invalid/reports/checks"]
    ONE, TWO, THREE = ("1", "tests/a::one"), ("1", "tests/a::two"), ("2", "tests/b::three")
    write_inputs = TraceConfirmationTests.write_inputs

    def setUp(self):
        TraceConfirmationTests.setUp(self)
        self.real_kernel = self.confirm.host.kernel
        self.command = ["node", str(ROOT / "kernel2/dodona-kernel2.js")]
        self.written = [{"id": "1", "checks": ["tests/a::*"]}, {"id": "2", "checks": ["tests/b::*"]}]
        self.criteria = {"1": {"gate": "hard", "words": "one", "checked_by": [self.ONE[1], self.TWO[1]]},
                         "2": {"gate": "soft", "words": "two", "checked_by": [self.THREE[1]]}}
        self.policy = {"min_hard_gates": 1, "required": ["0001"], "trusted_writers": [], "attestors": {}, "makes": [],
                       "floors": {"confirm-baseline": "helper", "match-check": "self"}}
        self.publish()
        self.file = self.root / "pairings.json"

    def publish(self):
        view = self.judge(self.root / "no-ledger")
        (self.trace / "status.json").write_bytes((self.confirm.canonical.encode(view) + "\n").encode())

    def judge(self, ledger):
        entries = self.real_kernel(self.command, "ledger-read", {"ledger": str(ledger)})["entries"] if ledger.exists() else []
        steps = [{"do": {"append": {"kind": entry["kind"], "body": entry["body"]}}} for entry in entries]
        judged = {"kind": "status", "name": "project", "self": {"writer": "ci", "platform": "p1"}, "policy": self.policy,
                  "obligations": {}, "steps": steps or [{"do": {"set_gate": {"intent": "", "criterion": "", "to": "hard"}}}],
                  "intents": {"0001": {"owner": "owner", "worker": "worker", "children": [], "criteria": self.criteria}}}
        report = self.real_kernel(self.command, "scenario", judged)["results"][-1]
        return dict(self.view, judged=judged, report=report)

    def run_tool(self, *argv, pairings=None, intent="0001", body=None):
        if pairings is not None or body is not None:
            listed = {"intent": intent, "pairings": [{"criterion": c, "obligation": o} for c, o in pairings or ()]}
            self.file.write_text(json.dumps(listed if body is None else body), encoding="utf-8")
            argv = (*argv, "--matches", str(self.file))

        def kernel(command, verb, request):
            self.verbs.append(verb)
            if verb == "status":
                return self.judge(pathlib.Path(request["root"]) / "records/owner.ledger")
            return self.real_kernel(self.command, verb, request)

        self.verbs = []
        full = ["confirm.py", "--intent", "0001", "--trace", str(self.trace), *argv, "--kernel", "kernel"]
        selection = (self.authored, "protected policy", {"reference": {"commit": "4" * 40, "identity": self.policy_digest}})
        output = io.StringIO()
        with patch.object(self.confirm, "ROOT", self.root), patch.object(sys, "argv", full), \
                patch.object(sys.stdin, "isatty", return_value=False), \
                patch.object(self.confirm.status, "policy_selection", return_value=selection), \
                patch.object(self.confirm.status, "written_criteria", return_value=self.written), \
                patch.object(self.confirm, "git_head", return_value=self.commit), \
                patch.object(self.confirm, "on_protected_main", return_value=True), \
                patch.object(self.confirm, "git_archive", return_value=self.archive), \
                patch.object(self.confirm.host, "kernel", side_effect=kernel), \
                patch("builtins.input", side_effect=EOFError("no terminal")), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                code = self.confirm.main()
            except SystemExit as stopped:
                code = stopped.code
        return code, output.getvalue()

    def both(self, session="local-ChecksReviewer"):
        return ("--reviewers", self.REVIEWERS[0], session, "--reports", *self.REPORTS)

    def alone(self, session="local-LaterReviewer"):
        return ("--checks-reviewer", session, "--checks-report", self.REPORTS[1])

    def acts(self):
        if not self.ledger.exists():
            return []
        entries = self.real_kernel(self.command, "ledger-read", {"ledger": str(self.ledger)})["entries"]
        return [entry["body"] for entry in entries]

    def target(self, pairing):
        return self.confirm.canonical.identity({"intent": "0001", "criterion": pairing[0], "obligation": pairing[1]})

    def refused(self, reason, *argv, **given):
        before = self.ledger.read_bytes() if self.ledger.exists() else None
        code, output = self.run_tool(*argv, **given)
        self.assertNotEqual(code, 0, output)
        self.assertIn(reason, output)
        self.assertEqual(self.ledger.read_bytes() if self.ledger.exists() else None, before, "a refusal writes nothing")
        self.assertEqual([path.name for path in self.ledger.parent.iterdir()], ["owner.ledger"] if before else [])
        return output

    def recorded(self, *argv, **given):
        code, output = self.run_tool(*argv, **given)
        self.assertEqual(code, 0, output)
        return output

    def plant(self, *changes):
        source = (ROOT / "tools/confirm.py").read_text(encoding="utf-8")
        for find, replace in changes:
            self.assertEqual(source.count(find), 1, f"the planted defect no longer applies: {find}")
            source = source.replace(find, replace)
        planted = types.ModuleType("planted_confirm")
        planted.__dict__["__file__"] = str(ROOT / "tools/confirm.py")
        exec(compile(source, "planted_confirm", "exec"), planted.__dict__)
        self.confirm = planted

    def test_a_confirmation_and_its_acts_are_recorded_together_and_a_kernel_counts_them(self):
        output = self.recorded(*self.both(), pairings=[self.ONE, self.TWO, self.THREE])
        confirmation, *acts = self.acts()
        self.assertEqual(confirmation["kind"], "confirm-baseline")
        self.assertEqual([act["target"] for act in acts], [self.target(p) for p in (self.ONE, self.TWO, self.THREE)])
        for act in acts:
            self.assertEqual((act["kind"], act["result"]), ("match-check", "agreed"))
            self.assertEqual(act["actor"], {"id": "owner", "session": "local-ChecksReviewer", "started_by": "worker"})
            self.assertEqual(act["worker"], {"id": "worker", "session": "not-recorded"})
        # The kernel, not this tool, says what the acts are worth: every act the intent needs is at `helper`.
        separation = self.judge(self.ledger)["report"]["intents"]["0001"]["separation"]
        self.assertEqual((separation["weakest"], separation["of"], separation["apart_or_better"]), ("helper", 4, 0))
        self.assertIn(self.REPORTS[1], output)

    def test_a_pairing_the_file_leaves_out_stays_at_self_and_is_named_before_the_write(self):
        self.recorded(*self.both())
        output = self.recorded(*self.alone(), pairings=[self.ONE, self.THREE])
        self.assertIn("the intent has 3 pairings; the file covers 2", output)
        self.assertLess(output.index(f"stays at self: criterion 1, {self.TWO[1]}"), output.index("Recorded"))
        self.assertEqual([act["target"] for act in self.acts()[1:]], [self.target(self.ONE), self.target(self.THREE)])
        separation = self.judge(self.ledger)["report"]["intents"]["0001"]["separation"]
        self.assertEqual((separation["weakest"], separation["act"]), ("self", "match-check"))

    def test_check_only_shows_everything_and_writes_nothing(self):
        output = self.recorded(*self.both(), "--check-only", pairings=[self.ONE])
        self.assertIn("the intent has 3 pairings; the file covers 1", output)
        self.assertIn("nothing was recorded", output)
        self.assertFalse(self.ledger.exists())
        self.assertNotIn("ledger-append", self.verbs)

    def test_refuses_a_pairing_that_does_not_resolve(self):
        self.refused("does not resolve", *self.both(), pairings=[self.ONE, ("2", self.ONE[1])])

    def test_refuses_a_pairing_listed_twice(self):
        self.refused("listed twice", *self.both(), pairings=[self.ONE, self.ONE])

    def test_refuses_a_session_that_already_has_an_act_for_the_pairing(self):
        self.recorded(*self.both(), pairings=[self.ONE])
        self.refused("already has an act", *self.alone("local-ChecksReviewer"), pairings=[self.ONE])

    def test_refuses_without_a_session_or_a_report(self):
        self.refused("--matches needs", pairings=[self.ONE])
        self.refused("--matches needs", "--checks-reviewer", "local-Later", pairings=[self.ONE])
        self.refused("--matches needs", "--checks-report", self.REPORTS[1], pairings=[self.ONE])
        self.refused("one plain name", *self.alone("has space"), pairings=[self.ONE])
        self.refused("must be a link", "--checks-reviewer", "local-Later", "--checks-report", "no link", pairings=[self.ONE])
        self.refused("--matches needs", *self.both(), *self.alone(), pairings=[self.ONE])
        self.refused("go with --matches", *self.alone())
        self.refused("--deliver", *self.both(), "--deliver", pairings=[self.ONE])

    def test_refuses_an_intent_without_a_confirmation_that_counts(self):
        self.refused("no confirmation that counts", *self.alone(), pairings=[self.ONE])
        self.policy["floors"]["confirm-baseline"] = "apart"
        self.publish()
        self.refused("no confirmation that counts", *self.both(), pairings=[self.ONE])

    def test_refuses_a_file_that_leaves_out_a_pairing_an_earlier_act_counts_for(self):
        self.recorded(*self.both(), pairings=[self.ONE, self.TWO])
        output = self.refused("an act already counts for", *self.alone(), pairings=[self.ONE])
        self.assertIn(f"criterion 1, {self.TWO[1]}", output)
        self.assertNotIn(f"criterion 1, {self.ONE[1]};", output)
        # The same review could not confirm the intent again either, with the file or without one.
        self.refused("an act already counts for", *self.both("local-Later"), pairings=[self.ONE])
        self.refused("an act already counts for", *self.both("local-Later"))

    def test_an_earlier_act_is_found_by_its_target_and_not_by_its_lineage(self):
        self.recorded(*self.both())
        body = {"ticket": "elsewhere", "kind": "match-check", "target": self.target(self.TWO), "result": "agreed",
                "lineage": {"intent": "0009", "criterion": "7", "kind": "match-check"},
                "actor": {"id": "owner", "session": "elsewhere", "started_by": "worker"},
                "worker": {"id": "worker", "session": "not-recorded"}}
        self.real_kernel(self.command, "ledger-append", {"ledger": str(self.ledger), "wait_ms": 0, "kind": "act", "body": body})
        self.refused(f"criterion 1, {self.TWO[1]}", *self.alone(), pairings=[self.ONE])

    def test_an_act_that_counts_for_nothing_does_not_stand_in_the_way(self):
        self.recorded(*self.both())
        body = {"ticket": "other-worker", "kind": "match-check", "target": self.target(self.TWO), "result": "agreed",
                "lineage": {"intent": "0001", "criterion": "1", "kind": "match-check"},
                "actor": {"id": "owner", "session": "elsewhere"}, "worker": {"id": "someone else", "session": "x"}}
        self.real_kernel(self.command, "ledger-append", {"ledger": str(self.ledger), "wait_ms": 0, "kind": "act", "body": body})
        self.recorded(*self.alone(), pairings=[self.ONE])

    def test_a_later_review_that_lists_every_earlier_pairing_may_record_again(self):
        self.recorded(*self.both(), pairings=[self.ONE])
        # Two pairings of three are asked about at once, so a group that is not all at `helper` is taken apart.
        with patch.object(self.confirm, "PAIRINGS_ASKED_TOGETHER", 2):
            self.recorded(*self.alone(), pairings=[self.ONE, self.TWO, self.THREE])
        self.assertEqual(len(self.acts()), 5)

    def test_refuses_a_file_with_anything_but_an_intent_and_its_pairings(self):
        one = {"criterion": self.ONE[0], "obligation": self.ONE[1]}
        for body in ([one], {"pairings": [one]}, {"intent": "0001", "pairings": [dict(one, verdict="refused")]},
                     {"intent": "0001", "pairings": [one], "verdict": "agreed"}, {"intent": "0001", "pairings": []},
                     {"intent": "0001", "pairings": [{"criterion": 1, "obligation": self.ONE[1]}]}):
            with self.subTest(body=body):
                self.refused("the pairings file", *self.both(), body=body)
        self.refused("is for intent 0002", *self.both(), pairings=[self.ONE], intent="0002")

    def test_a_failure_part_way_through_writes_nothing(self):
        appended = []
        real = self.real_kernel

        def failing(command, verb, request):
            if verb == "ledger-append":
                appended.append(request)
                if len(appended) == 3:
                    return {"refused": "not-writable"}
            return real(command, verb, request)

        self.real_kernel = failing
        self.refused("not-writable", *self.both(), pairings=[self.ONE, self.TWO, self.THREE])
        self.assertEqual(len(appended), 3)

    def test_a_ledger_changed_or_locked_meanwhile_is_left_alone(self):
        self.recorded(*self.both())
        replace = self.confirm.replace_ledger

        def after_another_writer(ledger, reviewed, copy):
            ledger.write_bytes(reviewed + b"another entry\n")
            replace(ledger, reviewed, copy)

        with patch.object(self.confirm, "replace_ledger", side_effect=after_another_writer):
            code, output = self.run_tool(*self.alone(), pairings=[self.ONE])
        self.assertEqual(code, 1, output)
        self.assertIn("changed during review", output)
        self.assertTrue(self.ledger.read_bytes().endswith(b"another entry\n"))
        self.assertEqual([path.name for path in self.ledger.parent.iterdir()], ["owner.ledger"], "the lock is released")
        reviewed = self.ledger.read_bytes()
        lock = self.ledger.with_name("owner.ledger.lock")
        lock.write_bytes(b"")
        with self.assertRaisesRegex(self.confirm.DeliveryRefused, "locked"):
            replace(self.ledger, reviewed, self.file)
        self.assertTrue(lock.exists(), "another writer's lock is not removed")

    def test_a_lock_the_system_denies_while_it_is_being_removed_counts_as_held(self):
        # protocol/ledger.md, step 1: some systems answer with a permission error instead of "already exists".
        self.recorded(*self.both())
        reviewed = self.ledger.read_bytes()
        with patch.object(self.confirm.os, "open", side_effect=PermissionError(13, "denied")):
            with self.assertRaisesRegex(self.confirm.DeliveryRefused, "locked"):
                self.confirm.replace_ledger(self.ledger, reviewed, self.file)
        self.assertEqual(self.ledger.read_bytes(), reviewed)

    # Planted defects: the first copy writes an act the file does not list and is stopped by the kernel's own
    # reading of the copy; the second also drops that reading, and the act is written, so the reading is what stops it.
    EVERY_PAIRING = ("for pairing in listed]", "for pairing in intent_pairings(intent)]")

    def test_planted_defect_an_act_for_a_pairing_the_file_does_not_list_is_refused(self):
        self.plant(self.EVERY_PAIRING)
        self.refused("would not count as reviewed", *self.both(), pairings=[self.ONE])

    def test_planted_defect_without_the_kernels_reading_the_unlisted_act_is_written(self):
        self.plant(self.EVERY_PAIRING, ("    if graded != expected:", "    if False:"))
        self.recorded(*self.both(), pairings=[self.ONE])
        self.assertIn(self.target(self.TWO), [act["target"] for act in self.acts()])

    def test_planted_defect_a_wrong_target_is_refused(self):
        self.plant(('"criterion": criterion, "obligation": obligation})', '"criterion": criterion, "obligation": obligation, "x": 1})'))
        self.refused("would not count as reviewed", *self.both(), pairings=[self.ONE])

    def test_planted_defect_without_the_refusal_about_earlier_acts_the_intent_is_confirmed_again(self):
        self.recorded(*self.both(), pairings=[self.ONE, self.TWO])
        self.plant(("    if left:", "    if False:"))
        self.recorded(*self.both("local-Later"), pairings=[self.ONE])


class AttemptListTests(unittest.TestCase):
    """Decision 0069: the first valid review for a role stands, for each criterion as written. The list of attempts
    goes through the whole command here, with a real kernel writing the confirmation."""

    REVIEWERS, REPORTS = MatchActTests.REVIEWERS, MatchActTests.REPORTS
    ONE, TWO, THREE = MatchActTests.ONE, MatchActTests.TWO, MatchActTests.THREE
    write_inputs, setUp, publish, judge = (MatchActTests.write_inputs, MatchActTests.setUp, MatchActTests.publish,
                                           MatchActTests.judge)
    run_tool, both, alone, acts = MatchActTests.run_tool, MatchActTests.both, MatchActTests.alone, MatchActTests.acts
    refused, recorded, plant = MatchActTests.refused, MatchActTests.recorded, MatchActTests.plant

    def as_written(self, name, **changed):
        criterion = {**self.criteria[name], **changed}
        return self.confirm.canonical.identity({"words": criterion["words"], "gate": criterion["gate"],
                                                "checked_by": sorted(criterion["checked_by"])})

    def attempt(self, role, session, judged=None, ended="valid", report=""):
        return {"role": role, "session": session, "ended": ended,
                "report": f"https://example.invalid/reports/{session}" if report == "" else report,
                "judged": {name: self.as_written(name) for name in self.criteria} if judged is None else judged}

    def named(self, judged=None):
        return [self.attempt("purpose", self.REVIEWERS[0], judged, report=self.REPORTS[0]),
                self.attempt("checks", self.REVIEWERS[1], judged, report=self.REPORTS[1])]

    def listing(self, *others, named=None, body=None):
        path = self.root / "attempts.json"
        listed = {"intent": "0001", "attempts": [*others, *(self.named() if named is None else named)]}
        path.write_text(json.dumps(listed if body is None else body), encoding="utf-8")
        return ("--attempts", str(path))

    def test_the_preview_shows_every_listed_attempt_beside_the_two_reviews(self):
        others = [self.attempt("checks", "local-First", ended="discarded"),
                  self.attempt("purpose", "local-Second", ended="unfinished", report=None)]
        output = self.recorded(*self.both(), *self.listing(*others))
        shown = json.loads(output[output.index("{"):output.rindex("\n}") + 2])
        self.assertEqual([item["session"] for item in shown["reviews"]], self.REVIEWERS)
        self.assertEqual(shown["attempts"], [*others, *self.named()])
        self.assertEqual(shown["criteria_as_written"], {name: self.as_written(name) for name in self.criteria})
        self.assertEqual([act["kind"] for act in self.acts()], ["confirm-baseline"])

    def test_the_list_also_goes_with_a_file_of_pairings(self):
        first = self.attempt("checks", "local-First", ended="incomplete")
        output = self.recorded(*self.both(), *self.listing(first), pairings=[self.ONE])
        self.assertIn("local-First", output)
        self.assertEqual([act["kind"] for act in self.acts()], ["confirm-baseline", "match-check"])

    def test_without_a_list_the_command_says_what_the_reports_must_show(self):
        self.assertIn("no list of attempts was given", self.recorded(*self.both()))

    def test_refuses_a_second_valid_review_of_an_unchanged_criterion(self):
        for role in ("purpose", "checks"):
            with self.subTest(role=role):
                output = self.refused("second valid review", *self.both(), *self.listing(self.attempt(role, "local-First")))
                self.assertIn("https://example.invalid/reports/local-First", output)

    def test_refuses_it_with_a_file_of_pairings_too(self):
        self.refused("second valid review", *self.both(), *self.listing(self.attempt("checks", "local-First")),
                     pairings=[self.ONE])

    def test_a_changed_criterion_may_be_reviewed_again(self):
        # The first checks review stands for criterion 1. Criterion 2 was refused, then its words changed, and a
        # fresh reviewer judged criterion 2 alone.
        first = self.attempt("checks", "local-First", {"1": self.as_written("1"), "2": self.as_written("2", words="older")})
        named = [self.named()[0], self.attempt("checks", self.REVIEWERS[1], {"2": self.as_written("2")}, report=self.REPORTS[1])]
        self.recorded(*self.both(), *self.listing(first, named=named))
        self.assertEqual(len(self.acts()), 1)

    def test_a_changed_gate_or_check_is_a_change_too(self):
        for change in ({"gate": "deferred"}, {"checked_by": [self.THREE[1], "tests/b::four"]}):
            with self.subTest(change=change):
                first = self.attempt("checks", "local-First", {"2": self.as_written("2", **change)})
                code, output = self.run_tool(*self.both(), *self.listing(first), "--check-only")
                self.assertEqual(code, 0, output)

    def test_a_review_of_the_pairings_alone_is_no_second_review(self):
        self.recorded(*self.both(), *self.listing(self.attempt("pairings", "local-Pairs")))

    def test_names_each_criterion_no_listed_review_judged_as_written(self):
        named = [self.named()[0], self.attempt("checks", self.REVIEWERS[1], {"1": self.as_written("1")}, report=self.REPORTS[1])]
        output = self.recorded(*self.both(), *self.listing(named=named))
        self.assertIn("no listed checks review judged criterion 2 as it is written now", output)
        self.assertNotIn("no listed purpose review", output)

    def test_refuses_a_list_without_one_of_the_two_reviews(self):
        self.refused("does not name", *self.both(), *self.listing(named=self.named()[:1]))
        discarded = [self.named()[0], dict(self.named()[1], ended="discarded")]
        self.refused("does not name", *self.both(), *self.listing(named=discarded))
        elsewhere = [self.named()[0], dict(self.named()[1], report="https://example.invalid/reports/other")]
        self.refused("does not name", *self.both(), *self.listing(named=elsewhere))

    def test_refuses_a_list_of_another_shape(self):
        sound = {"intent": "0001", "attempts": self.named()}
        one, two = self.named()
        wrong = [dict(sound, intent="0002"), dict(sound, verdict="confirm"), {"intent": "0001"},
                 dict(sound, attempts={}), dict(sound, attempts=[one, dict(two, note="x")]),
                 dict(sound, attempts=[one, dict(two, role="owner")]), dict(sound, attempts=[one, dict(two, ended="failed")]),
                 dict(sound, attempts=[one, dict(two, report="reports/2")]), dict(sound, attempts=[one, dict(two, report=None)]),
                 dict(sound, attempts=[one, dict(two, judged={})]), dict(sound, attempts=[one, dict(two, judged={"1": "one"})]),
                 dict(sound, attempts=[one, dict(two, session=one["session"])]),
                 dict(sound, attempts=[one, dict(two, report=one["report"])])]
        for number, body in enumerate(wrong):
            with self.subTest(number=number):
                self.refused("list of attempts", *self.both(), *self.listing(body=body))

    def test_the_list_goes_with_a_confirmation_by_reviewers_only(self):
        self.recorded(*self.both())
        self.refused("--attempts goes with", *self.alone(), *self.listing(), pairings=[self.ONE])
        self.refused("--attempts goes with", *self.both(), "--deliver", *self.listing())
        self.refused("--attempts goes with", *self.listing())

    def test_planted_defect_without_the_refusal_a_second_review_is_recorded(self):
        self.plant(("    if second is not None:", "    if False:"))
        self.recorded(*self.both(), *self.listing(self.attempt("checks", "local-First")))
        self.assertEqual(len(self.acts()), 1)


class NativeConfirmationTests(unittest.TestCase):
    def setUp(self):
        import confirm
        import policy_input

        self.confirm = confirm
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = pathlib.Path(work.name).resolve()
        (self.root / "records").mkdir()
        self.ledger = self.root / "records/owner.ledger"
        self.request_path = self.root / "request.json"
        self.baseline = "sha256:" + "2" * 64
        self.policy_digest = "sha256:" + "3" * 64
        self.commit = "4" * 40
        self.authored = {"policy": "0.2"}
        policy = {**policy_input.reduce(self.authored), "authored_identity": self.policy_digest}
        identity = confirm.canonical.identity(policy)
        source = f"policy.toml at {self.commit} ({self.policy_digest})"
        self.request = {"root": str(self.root), "project": "dodona.toml", "owner_ledger": "records/owner.ledger",
                        "policy": policy, "policy_source": source, "reference_line": "main",
                        "reference_policy_identity": identity}
        self.check = "project/protected-status.test.js::current repository status"
        self.written = [{"id": "2", "checks": ["project/protected-status.test.js*"]}]
        intent = {"owner": "owner", "worker": "worker", "criteria": {
            "2": {"gate": "hard", "words": "Derive repository status", "checked_by": [self.check]}}}
        self.view = {"judged": {"intents": {"0001": intent}, "steps": []}, "report": {"intents": {
            "0001": {"baseline": self.baseline, "status": "draft"}}}, "policy_source": source,
            "policy_comparison": {"judged_identity": identity, "reference_identity": identity, "comparison": "same"}}

    def terminal(self, kernel, answer, *option):
        self.request_path.write_text(json.dumps(self.request), encoding="utf-8")
        argv = ["confirm.py", "--intent", "0001", *(option or ("--native-request", str(self.request_path))), "--kernel", "kernel"]
        selection = (self.authored, "protected policy", {"reference": {"commit": self.commit, "identity": self.policy_digest}})
        output = io.StringIO()
        with patch.object(self.confirm, "ROOT", self.root), patch.object(sys, "argv", argv), \
                patch.object(sys.stdin, "isatty", return_value=True), patch.object(output, "isatty", return_value=True), \
                patch.object(self.confirm.status, "policy_selection", return_value=selection), \
                patch.object(self.confirm.status, "written_criteria", return_value=self.written), \
                patch.object(self.confirm.host, "kernel", side_effect=kernel) as judge, \
                patch("builtins.input", side_effect=answer), contextlib.redirect_stdout(output):
            value = self.confirm.main()
        return value, output.getvalue(), judge.call_args_list

    def test_native_confirmation_shows_the_resolved_check_and_guards_the_first_entry(self):
        responses = [self.view, self.view, {"appended": self.baseline}]
        code, output, calls = self.terminal(responses, ["0001"])
        self.assertEqual(code, 0, output)
        self.assertIn(self.check, output)
        self.assertEqual([call.args[1] for call in calls], ["status", "status", "ledger-append"])
        self.assertEqual(calls[0].args[2], self.request)
        appended = calls[-1].args[2]
        self.assertEqual(appended["ledger"], str(self.ledger))
        self.assertIsNone(appended["if_previous"])
        self.assertEqual(appended["body"]["target"], self.baseline)
        self.assertEqual(appended["body"]["kind"], "confirm-baseline")

    def test_native_confirmation_refuses_a_baseline_changed_during_review(self):
        changed = copy.deepcopy(self.view)
        changed["report"]["intents"]["0001"]["baseline"] = "sha256:" + "5" * 64
        code, output, calls = self.terminal([self.view, changed], ["0001"])
        self.assertEqual(code, 1, output)
        self.assertIn("approved confirmation changed", output)
        self.assertEqual([call.args[1] for call in calls], ["status", "status"])
        self.assertFalse(self.ledger.exists())


    def test_native_confirmation_refuses_a_request_changed_during_review(self):
        def edit_request(prompt):
            changed = {**self.request, "as_of": 1}
            self.request_path.write_text(json.dumps(changed), encoding="utf-8")
            return "0001"

        code, output, calls = self.terminal([self.view], edit_request)
        self.assertEqual(code, 1, output)
        self.assertIn("native request changed", output)
        self.assertEqual([call.args[1] for call in calls], ["status"])

    def test_native_confirmation_refuses_an_unresolved_check(self):
        unresolved = copy.deepcopy(self.view)
        unresolved["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"] = []
        code, output, calls = self.terminal([unresolved], [])
        self.assertEqual(code, 1, output)
        self.assertIn("did not resolve criterion 2", output)
        self.assertEqual([call.args[1] for call in calls], ["status"])

    def scoped(self, configuration="dodona", judged_scopes=None):
        """Decision 0048: criterion 2 lists one selector per project configuration. The kernel judged
        `configuration` and credits only that scope's checks."""
        scopes = {"dodona": ["project/protected-status.test.js*"], "dodona-trace": ["out/protected-status.test.js*"]}
        self.written = [{"id": "2", "checks": ["project/protected-status.test.js*", "out/protected-status.test.js*"],
                         "scopes": scopes}]
        view = copy.deepcopy(self.view)
        criterion = view["judged"]["intents"]["0001"]["criteria"]["2"]
        criterion["scopes"] = copy.deepcopy(scopes if judged_scopes is None else judged_scopes)
        if configuration is not None:
            criterion["configuration"] = configuration
        return view

    def test_scoped_confirmation_needs_only_the_judged_configurations_selectors(self):
        view = self.scoped()
        code, output, calls = self.terminal([view, view, {"appended": self.baseline}], ["0001"])
        self.assertEqual(code, 0, output)
        self.assertIn('"configuration": "dodona"', output)
        self.assertIn('"declared, not credited in this report": {\n', output)
        shown = json.loads(output[output.index("{"):output.rindex("}") + 1])["scope"]["scopes"]["2"]
        self.assertEqual(shown["credited_selectors"], ["project/protected-status.test.js*"])
        self.assertEqual(shown["declared, not credited in this report"],
                         {"dodona-trace": ["out/protected-status.test.js*"]})
        self.assertEqual([call.args[1] for call in calls], ["status", "status", "ledger-append"])

    def test_scoped_confirmation_takes_the_kernels_sorted_patterns_as_the_written_ones(self):
        view = self.scoped()
        both = ["project/protected-status.test.js*", "project/a.test.js*"]
        self.written[0]["scopes"]["dodona"] = both
        view["judged"]["intents"]["0001"]["criteria"]["2"]["scopes"]["dodona"] = sorted(both)
        view["judged"]["intents"]["0001"]["criteria"]["2"]["checked_by"].append("project/a.test.js::a")
        code, output, calls = self.terminal([view, view, {"appended": self.baseline}], ["0001"])
        self.assertEqual(code, 0, output)

    def test_scoped_confirmation_refuses_an_unresolved_active_selector(self):
        view = self.scoped("dodona-trace")
        code, output, calls = self.terminal([view], [])
        self.assertEqual(code, 1, output)
        self.assertIn("did not resolve criterion 2 check 'out/protected-status.test.js*' for configuration 'dodona-trace'", output)
        self.assertFalse(self.ledger.exists())

    def test_scoped_confirmation_refuses_a_configuration_no_scope_names(self):
        code, output, calls = self.terminal([self.scoped("elsewhere")], [])
        self.assertEqual(code, 1, output)
        self.assertIn("criterion 2 declares no scope for configuration 'elsewhere'", output)
        self.assertFalse(self.ledger.exists())

    def test_scoped_confirmation_refuses_a_view_that_names_no_configuration(self):
        code, output, calls = self.terminal([self.scoped(None)], [])
        self.assertEqual(code, 1, output)
        self.assertIn("native status did not judge criterion 2's written scopes", output)
        self.assertFalse(self.ledger.exists())

    def test_scoped_confirmation_refuses_scopes_other_than_the_written_ones(self):
        code, output, calls = self.terminal([self.scoped(judged_scopes={"dodona": ["*"]})], [])
        self.assertEqual(code, 1, output)
        self.assertIn("native status did not judge criterion 2's written scopes", output)
        self.assertFalse(self.ledger.exists())

    def test_scoped_confirmation_refuses_a_judged_scope_the_intent_does_not_declare(self):
        extra = {"dodona": ["project/protected-status.test.js*"], "dodona-trace": ["out/protected-status.test.js*"],
                 "elsewhere": ["project/protected-status.test.js*"]}
        code, output, calls = self.terminal([self.scoped(judged_scopes=extra)], [])
        self.assertEqual(code, 1, output)
        self.assertIn("native status did not judge criterion 2's written scopes", output)
        self.assertFalse(self.ledger.exists())

    def test_scoped_confirmation_refuses_malformed_judged_scopes(self):
        code, output, calls = self.terminal([self.scoped(judged_scopes={"dodona": 5})], [])
        self.assertEqual(code, 1, output)
        self.assertIn("native status did not judge criterion 2's written scopes", output)
        self.assertFalse(self.ledger.exists())

    def test_unscoped_confirmation_refuses_a_judged_configuration(self):
        view = copy.deepcopy(self.view)
        view["judged"]["intents"]["0001"]["criteria"]["2"]["configuration"] = "dodona"
        code, output, calls = self.terminal([view], [])
        self.assertEqual(code, 1, output)
        self.assertIn("native status did not judge criterion 2's written scopes", output)
        self.assertFalse(self.ledger.exists())

    def test_native_confirmation_refuses_an_unanchored_request(self):
        self.request["reference_policy_identity"] = None
        code, output, calls = self.terminal([], [])
        self.assertEqual(code, 1, output)
        self.assertIn("does not use the current policy on origin/main", output)
        self.assertEqual(calls, [])

    def test_native_confirmation_accepts_the_same_policy_under_a_later_commit(self):
        # Decision 0071: a trace names the commit it was judged at; once main has moved, the policy still counts as
        # current when its identity is the identity of policy.toml on origin/main.
        source = f"policy.toml at {'5' * 40} ({self.policy_digest})"
        self.request["policy_source"] = source
        self.view["policy_source"] = source
        code, output, calls = self.terminal([self.view, self.view, {"appended": self.baseline}], ["0001"])
        self.assertEqual(code, 0, output)
        self.assertEqual([call.args[1] for call in calls], ["status", "status", "ledger-append"])

    def test_native_confirmation_refuses_a_policy_that_differs_only_in_bytes(self):
        # Decision 0071's planted defect: the same parsed policy under other bytes is another identity.
        import policy_input
        other = "sha256:" + "6" * 64
        policy = {**policy_input.reduce(self.authored), "authored_identity": other}
        identity = self.confirm.canonical.identity(policy)
        self.request.update(policy=policy, reference_policy_identity=identity,
                            policy_source=f"policy.toml at {'5' * 40} ({other})")
        code, output, calls = self.terminal([], [])
        self.assertEqual(code, 1, output)
        self.assertIn("does not use the current policy on origin/main", output)
        self.assertEqual(calls, [])

    def test_native_confirmation_refuses_a_source_naming_another_identity(self):
        # The case that isolates 0071's comparison (its acceptance review, note 2): the judged policy and its
        # reference identity match origin/main, and only the identity the source names differs.
        for source in (f"policy.toml at {self.commit} ({'sha256:' + '6' * 64})",
                       f"policy.toml at {self.commit}", "policy.toml at main (" + self.policy_digest + ")",
                       f"policy.toml at {self.commit} ({self.policy_digest}) ", None):
            self.request["policy_source"] = source
            code, output, calls = self.terminal([], [])
            self.assertEqual(code, 1, (source, output))
            self.assertIn("does not use the current policy on origin/main", output)
            self.assertEqual(calls, [])

    def test_native_confirmation_refuses_a_request_compared_on_another_line(self):
        # Decision 0055 rule 1: a request with no line, or another line than the policy names, is doubted.
        for line in ("trunk", None):
            if line is None:
                del self.request["reference_line"]
            else:
                self.request["reference_line"] = line
            code, output, calls = self.terminal([], [])
            self.assertEqual(code, 1, output)
            self.assertIn("does not name the reference line its policy names", output)
            self.assertEqual(calls, [])

    def test_native_confirmation_appends_against_the_existing_head(self):
        self.ledger.touch()
        entry = {"kind": "act", "body": {"ticket": "earlier"}}
        snapshot = {"entries": [entry], "torn": False}
        responses = [snapshot, self.view, snapshot, self.view, {"appended": self.baseline}]
        code, output, calls = self.terminal(responses, ["0001"])
        self.assertEqual(code, 0, output)
        self.assertEqual([call.args[1] for call in calls], ["ledger-read", "status", "ledger-read", "status", "ledger-append"])
        self.assertEqual(calls[-1].args[2]["if_previous"], self.confirm.canonical.identity(entry))

    def test_model_only_confirmation_refuses_the_real_ledger_for_non_model_bindings(self):
        (self.root / "dodona.toml").write_text(
            '[[binding]]\nprovider = "example.checker"\ncapabilities = ["obligation.enumerate"]\n', encoding="utf-8")
        error = io.StringIO()
        with patch.object(self.confirm, "OWNER_LEDGER", self.ledger), contextlib.redirect_stderr(error):
            with self.assertRaises(SystemExit) as stopped:
                self.terminal([], [], "--ledger", str(self.ledger))
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("needs --native-request to resolve non-model checks", error.getvalue())
        self.assertFalse(self.ledger.exists())

    def test_native_confirmation_refuses_an_intervening_first_ledger_entry(self):
        def concurrent_entry(prompt):
            self.ledger.touch()
            return "0001"

        head = {"kind": "act", "body": {"ticket": "earlier"}}
        code, output, calls = self.terminal([self.view, {"entries": [head], "torn": False}], concurrent_entry)
        self.assertEqual(code, 1, output)
        self.assertIn("owner ledger changed", output)
        self.assertEqual([call.args[1] for call in calls], ["status", "ledger-read"])


def main() -> int:
    for check in [check_json_and_toml, check_links, check_line_endings, check_model_cases,
                  check_indexes] + GAP_CHECKS:
        check()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(JudgeTests)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ClaimRunBindingTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(SessionJudgeTimingTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ToolPinTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(StagedLockTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(KitSupervisorTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(PlantRecoveryTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(KitAdequacyTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ModelCoverageExceptionsTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(LedgerJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(InputJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(MoreInputCaseTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(KeyVectorJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(CanonicalVectorJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(PathVectorJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(AttestJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(HarnessJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ProviderJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(CheckHostJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(StatusJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(NativeConfirmationTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(MatchActTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(AttemptListTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TraceConfirmationTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TraceDeliveryTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(RunJudgeTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(NativeExecutorFixtureTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(PlantJsTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(CheckStatesPlantedTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TlcProviderTests))
    # The process metrics' tests live with the site binding they measure (issue #320).
    import importlib.util
    metrics_tests = importlib.util.spec_from_file_location("dodona_test_process_metrics",
                                                           ROOT / ".github/site/test_process_metrics.py")
    metrics_module = importlib.util.module_from_spec(metrics_tests)
    metrics_tests.loader.exec_module(metrics_module)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(metrics_module))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    for line in problems:
        print("PROBLEM", line)
    ok = not problems and result.wasSuccessful()
    print("repository checks:", "passed" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
