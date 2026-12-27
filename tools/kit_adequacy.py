"""Measure whether the conformance kit rejects kernels with known defects.

Stage-0 helper (decision 0023).

    python tools/kit_adequacy.py [--shard INDEX COUNT [--witness-log FILE] [--judged FILE]]
    python tools/kit_adequacy.py --unchanged-only --judged FILE
    python tools/kit_adequacy.py --reconcile MANIFEST DIRECTORY KERNEL COUNT [--commit COMMIT]

Copies kernel/ to a temporary directory and puts the unchanged copy to every judge of the kit: the scenarios, the
ledger cases, the core-key vectors, the check values made at test time, the reference harness, the strict reading of
input, the provider session and the host checks (decision 0033). Then it plants each defect listed in
kernel/defects.json, one at a time, rebuilds, and judges the changed kernel by the cases that the defect names
(issue 531). Their judge gets the same question three times. The defect counts as caught when each of these cases
rejects the planted kernel, accepts the unchanged one and rejects the planted one again, each time with a complete
report. Without the second answer a judge that rejects whatever it is asked for alone would catch every defect. The
four judges in CHOOSES run only the named cases for this, the others all of theirs.

When a named case accepts the kernel, or a defect names none, the kernel goes to one judge after the other until one
rejects it, the scenarios first and, for a defect in the host's own files, the host judges next. Such a rejection
counts when it comes again on the same named case. A defect whose named case accepted the kernel stays uncaught all the
same, and its line says what does reject it.

The scenarios count `scenarios`, the ledger counts `checks`, the core-key judge counts `vectors` and host-check and status count
`judged` with skips tallied separately. The other judges count `cases`. The caught line names the cases that repeated.
An auxiliary judge without a report can reject
with exit 1 and no traceback or disk-full error; because it names no case, a repeat of it may be the same
environment failure twice, so it is PROVISIONAL, never caught, and leaves the batch unfinished. A run that ends
without this evidence is UNFINISHED (issue 41). A defect that names a case of a
formal model must be rejected by a scenario that says it covers that case;
otherwise the scenario's label is wrong. If none of its named cases is such a
scenario, every scenario that covers the case is asked as well. The manifest's `unit_defects` are a
second class (issue 253): no kit case can judge them, so each names a unit
test as its witness (`unit_witness`), that test alone is run on the planted
copy, and its catches are counted separately (`unit_caught`), never inside
the kit's `caught`, so that what the kit catches keeps its meaning. A unit
defect counts as caught when its named test, which passed on the unchanged
copy, rejects the planted copy on both runs; a copy that does not build is
BROKEN and a test that does not finish is UNFINISHED, as above. Exit status
is 0 only if the unchanged kernel passes and every planted defect of both
classes is caught, by the right scenario or unit test where one is named. With --shard, INDEX is zero-based. Each shard
checks the unchanged kernel and must catch every defect assigned to it.
With --judged, what every judge reported for the unchanged kernel is kept in a new file: its closing report
and the lines that name its cases. A judge that skips a case because a file is absent still passes, with fewer
cases, so two such files are compared (decision 0067). --unchanged-only stops there and plants nothing.
Only the unsharded invocation can report all_caught. The CLI supervisor
owns the batch directory and publishes the worker's summary after removal.
A worker crash, an invalid receipt or a cleanup failure exits 2. An abrupt
kill of the supervisor can leave the owned directory for recovery by
tools/recover_plant_batches.py.

This measures the kit against defects someone thought of. It says nothing
about defects nobody thought of.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from multiprocessing import get_context

from recover_plant_batches import WORK, record_owner

ROOT = pathlib.Path(__file__).resolve().parent.parent


JUDGE_SECONDS = 30 * 60  # per invocation, including a replay (issue 237)

JUDGES = (("ledger", "run_ledger_cases.py", []), ("core-key", "run_key_vectors.py", ["key"]),
          ("attest", "run_attest_check.py", ["scenario"]), ("harness", "run_harness_check.py", ["scenario"]),
          ("input", "run_input_cases.py", []), ("session", "run_provider_cases.py", ["session"]),
          ("host-check", "run_check_cases.py", ["check"]), ("status", "run_status_cases.py", ["status"]),
          ("run-receipts", "run_run_cases.py", ["run"]),
          ("native-executor-recovery", "../conformance/project/probe_native_executor_resume.py", ["run"]))
# Judges that end with the scenarios' footer, and the key under which each counts its checks (issue 41).
REPORTING = {"scenarios": "scenarios", "ledger": "checks", "core-key": "vectors", "attest": "cases", "harness": "cases", "input": "cases",
             "session": "cases", "host-check": "judged", "status": "judged", "run-receipts": "judged", "native-executor-recovery": "cases"}
# Judges that can run only the cases they are given (`--only`, issue 531). They have most of the cases.
CHOOSES = {"scenarios", "host-check", "status", "run-receipts"}
# The status judge recomputes each report with another kernel's scenario command, so that the kernel judged does
# not certify its own report: here the second kernel's.
OTHER_KERNEL = ["node", str(pathlib.Path(__file__).resolve().parent.parent / "kernel2" / "dodona-kernel2.js")]
# The host judges take about a minute each, so a defect in the host's own files is tried first on the
# judge meant for that file: the check judge for the check, the session judge for the session.
FIRST_JUDGE = {"src/host.rs": "host-check", "src/jsonread.rs": "host-check",
               "src/session.rs": "session", "src/proc.rs": "session", "src/wire.rs": "session",
               "src/project_status.rs": "status", "src/versions.rs": "status",
               "src/project_status/resumable_executor.rs": "native-executor-recovery"}


def program(kernel_dir: pathlib.Path) -> pathlib.Path:
    return kernel_dir / "target" / "release" / ("dodona-kernel.exe" if sys.platform == "win32" else "dodona-kernel")


def built(kernel_dir: pathlib.Path) -> pathlib.Path | None:
    """The kernel's program, built from this folder, or None if it does not build. The compiler keeps what a planted text does not
    change, because building a kernel anew takes much longer than judging it by one case."""
    build = subprocess.run(["cargo", "build", "--release", "--quiet", "--manifest-path", str(kernel_dir / "Cargo.toml"),
                            "--target-dir", str(kernel_dir / "target")],
                           capture_output=True, text=True, env={**os.environ, "CARGO_INCREMENTAL": "1"})
    return program(kernel_dir) if build.returncode == 0 else None


def set_aside(binary: pathlib.Path, folder: pathlib.Path) -> pathlib.Path:
    """A copy of the unchanged kernel's program. Each build puts the next planted one in its place."""
    folder.mkdir()
    return pathlib.Path(shutil.copy2(binary, folder / binary.name))


def asked_cases(defect: dict, covering: set[str]) -> dict[str, list[str]]:
    """The cases that have to reject a planted kernel, by judge: those that the defect names and, if none of them is a scenario
    that covers its modelled case, the ones in `covering`."""
    names = named_witnesses(defect)
    if not names & covering:
        names |= covering
    asked: dict[str, list[str]] = {}
    for name in sorted(names):
        label, _, case = name.partition("-judge: ")
        asked.setdefault(label if case else "scenarios", []).append(case or name)
    return asked


def every_judge() -> list[tuple[str, str, list[str]]]:
    return [("scenarios", "run_kit.py", ["scenario"]), *JUDGES]


def rejected_by_name(binary: pathlib.Path, unchanged: pathlib.Path, asked: dict[str, list[str]]) -> tuple[list[str], str | None]:
    """The asked cases that reject the planted kernel, accept the `unchanged` one and reject the planted one again. Their judge gets the
    same question each time. The second value names a judge that showed nothing: it did not finish, it rejects the unchanged kernel,
    or its rejection did not happen again on any of the cases (issue 41)."""
    confirmed = []
    for label, tool, extra in every_judge():
        if label not in asked:
            continue
        judge = "scenario-judge" if label == "scenarios" else f"{label}-judge"
        only = asked[label] if label in CHOOSES else None
        planted, control, again = (judge_once(label, tool, extra, kernel, only=only) for kernel in (binary, unchanged, binary))
        if "unfinished" in (planted[0], control[0], again[0]):
            return confirmed, f"{judge} unfinished"
        if control[0] == "rejected":
            return confirmed, f"{judge} rejects the unchanged kernel"
        first, second = ([case for case in asked[label] if case in rejecting] for _, rejecting in (planted, again))
        cases = [case for case in first if case in second]
        if not cases and first + second:
            return confirmed, f"{judge} unsteady"
        confirmed += [case if label == "scenarios" else f"{judge}: {case}" for case in cases]
    return confirmed, None


def judge_defect(kernel_dir: pathlib.Path, unchanged: pathlib.Path | None, defect: dict, covering: set[str]) -> tuple[bool, list[str], set[str]]:
    """Judge a planted kernel: whether it passes, the cases that reject it on two runs, and the named ones that do not.
    A defect that names its cases is judged by them alone. If one of them accepts the kernel, the defect is not caught whatever
    else rejects it, and the whole kit is asked only to say what does (issue 531)."""
    asked = asked_cases(defect, covering)
    if not asked:
        return *passes_kit(kernel_dir, defect["file"]), set()
    binary = built(kernel_dir)
    if binary is None:
        return False, ["did not build"], set()
    confirmed, trouble = rejected_by_name(binary, unchanged, asked)
    if trouble:
        return False, [trouble], set()
    missing = named_witnesses(defect).difference(confirmed)
    if confirmed and not missing:
        return False, confirmed, missing
    return *passes_kit(kernel_dir, defect["file"]), missing


def passes_kit(kernel_dir: pathlib.Path, defect_file: str | None = None, judged: dict | None = None) -> tuple[bool, list[str]]:
    """Build the kernel and judge it. With `defect_file`, stop at the first judge that rejects it:
    a defect is caught once any judge rejects it, and running the rest would only cost time. The
    scenarios always run first, so a defect that names a model case is judged by its scenarios.
    In `judged`, when it is given, each judge that passed the kernel leaves its report."""
    binary = built(kernel_dir)
    if binary is None:
        return False, ["did not build"]
    verdict, failing = run_scenarios(binary, judged)
    if verdict == "unfinished":
        return False, ["scenario-judge unfinished"]
    ok = verdict == "passed"
    if not ok and defect_file is not None:
        repeat, repeated = run_scenarios(binary, only=failing)
        confirmed = [case for case in failing if case in repeated]
        if repeat != "rejected" or not confirmed:
            return False, ["scenario-judge unsteady"]
        return False, confirmed
    judges = list(JUDGES)
    if defect_file in FIRST_JUDGE:
        first = FIRST_JUDGE[defect_file]
        judges.sort(key=lambda judge: (judge[0] != first, judge[0] not in ("session", "host-check", "status")))
    # The ledger, the core keys and freshly made check values are judged by their own tools.
    for label, tool, extra in judges:
        verdict, cases = judge_once(label, tool, extra, binary, judged)
        if verdict == "unfinished":
            # The judge itself broke (a crash, a full disk): nothing was shown either way (issue 41).
            return False, [f"{label}-judge unfinished"]
        if verdict == "rejected":
            ok = False
            if defect_file is None:
                failing.append(f"{label}-judge")
                continue
            # A rejection that does not happen again, on the same named check where the judge names
            # them, was not the defect's doing (issue 41).
            repeat, repeated = judge_once(label, tool, extra, binary, only=cases if label in CHOOSES else None)
            confirmed = [case for case in cases if case in repeated]
            if repeat != "rejected" or (label in REPORTING and not confirmed):
                return False, [f"{label}-judge unsteady"]
            if label not in REPORTING:
                # A repeated exit 1 that names no case may be the same environment failure twice: provisional,
                # never a catch, and the batch is unfinished (issue 41).
                return False, [f"{label}-judge provisional"]
            failing.extend(f"{label}-judge: {case}" for case in confirmed)
            break
    return ok, failing


def run_scenarios(binary: pathlib.Path, judged: dict | None = None, only: list[str] | None = None) -> tuple[str, list[str]]:
    return judge_once("scenarios", "run_kit.py", ["scenario"], binary, judged, only)


def distinct_fields(pairs: list[tuple[str, object]]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("repeated field in the judge's report")
    return fields


def run_with_deadline(command: list[str], only: list[str] | None = None) -> subprocess.CompletedProcess:
    """Capture in files so an inherited pipe cannot hold up timeout cleanup on Windows. The names in `only` come from a file too."""
    with tempfile.TemporaryFile() as asked, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        asked.write(json.dumps(only or []).encode("utf-8"))
        asked.seek(0)
        result = subprocess.run(command, stdin=asked if only else None, stdout=out, stderr=err, timeout=JUDGE_SECONDS)
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(command, result.returncode, out.read().decode("utf-8"), err.read().decode("utf-8"))


def run_report(command: list[str], count: str, label: str = "", judged: dict | None = None,
               only: list[str] | None = None) -> tuple[str, list[str]]:
    """Run a judge that ends with the scenarios' footer, its total under `count`: 'passed', 'rejected'
    with the cases it names, or 'unfinished' when the footer is missing, malformed or incomplete, says a
    kernel process did not finish, disagrees with the exit status, or anything was written to stderr.
    In `judged`, when it is given, a judge that passed leaves its report and its other lines under `label`.
    With `only` the judge runs just these cases, and 'accepted' says that none of them rejected the kernel. A report of
    any other cases is 'unfinished' then, and so is one that skipped a case it was asked for: that case was not judged.
    A report of some cases is 'unfinished' too when all were to run."""
    try:
        result = run_with_deadline(command, only)
        report = json.loads(result.stdout.splitlines()[-1], object_pairs_hook=distinct_fields)
    except (OSError, ValueError, IndexError, RecursionError, subprocess.TimeoutExpired):
        return "unfinished", []
    if result.stderr or not isinstance(report, dict):
        return "unfinished", []
    unfinished = report.get("unfinished")
    if type(unfinished) is not int or unfinished != 0:
        return "unfinished", []
    ran = report.get("only")
    if ("only" in report) is not bool(only) or only and (not isinstance(ran, list) or sorted(map(str, ran)) != sorted(only)):
        return "unfinished", []
    total, matched, rejected = report.get(count), report.get("matched"), report.get("rejected")
    if (type(total) is not int or type(matched) is not int or not 0 <= matched <= total or total < 1
            or not isinstance(rejected, list) or len(rejected) != total - matched
            or any(not isinstance(case, str) or not case.strip() for case in rejected) or len(set(rejected)) != len(rejected)):
        return "unfinished", []
    if count == "judged":
        cases, skipped = report.get("cases"), report.get("skipped")
        if type(cases) is not int or type(skipped) is not int or skipped < 0 or cases != total + skipped:
            return "unfinished", []
    if only and total != len(only):
        return "unfinished", []
    if not only and result.returncode == 0 and not rejected and report.get("all_matched") is True:
        if judged is not None:
            judged[label] = {"cases": sorted(result.stdout.splitlines()[:-1]), "report": report}
        return "passed", []
    if result.returncode == 1 and rejected and report.get("all_matched") is False:
        return "rejected", rejected
    if only and result.returncode == 2 and not rejected and report.get("all_matched") is False:
        return "accepted", []
    return "unfinished", []


def judge_once(label: str, tool: str, extra: list[str], binary: pathlib.Path, judged: dict | None = None,
               only: list[str] | None = None) -> tuple[str, list[str]]:
    """One run of a judge, or of just its cases in `only`: its verdict, and the cases it named when it reports them."""
    if label in REPORTING:
        return run_report(judge_command(label, tool, extra, binary, only), REPORTING[label], label, judged, only)
    return run_judge(label, tool, extra, binary), []


def judge_command(label: str, tool: str, extra: list[str], binary: pathlib.Path, only: list[str] | None = None) -> list[str]:
    before = ["--kernel", *OTHER_KERNEL] if label in ("status", "run-receipts") else []
    if label == "run-receipts":
        before.insert(0, "--run-receipts")
    if only:
        before.insert(0, "--only")
    return [sys.executable, str(ROOT / "tools" / tool)] + before + ["--", str(binary)] + extra


def run_judge(label: str, tool: str, extra: list[str], binary: pathlib.Path) -> str:
    """Run one judge that names no case the runner reads: 'passed', 'rejected', or 'unfinished' when the
    judge itself crashed or the machine could not run it, which is no rejection of the kernel."""
    try:
        other = run_with_deadline(judge_command(label, tool, extra, binary))
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return "unfinished"
    if other.returncode == 0:
        return "passed"
    if (other.returncode != 1 or "Traceback (most recent call last)" in other.stderr
            or "No space left on device" in other.stderr + other.stdout):
        return "unfinished"
    return "rejected"


def run_unit_witness(kernel_dir: pathlib.Path, witness: str) -> str:
    """One named unit test of the copy, run alone: 'passed', 'rejected', 'broken'
    (the copy does not build, so nothing was shown) or 'unfinished'."""
    try:
        result = run_with_deadline(
            ["cargo", "test", "--manifest-path", str(kernel_dir / "Cargo.toml"),
             "--target-dir", str(kernel_dir / "target"), "--", witness, "--exact"])
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return "unfinished"
    out = result.stdout
    if result.returncode == 0 and f"test {witness} ... ok" in out and "1 passed; 0 failed" in out:
        return "passed"
    if f"test {witness} ... FAILED" in out and "0 passed; 1 failed" in out:
        return "rejected"
    if "could not compile" in result.stderr or "error[" in result.stderr:
        return "broken"
    return "unfinished"


def anchor_count(source: str | None, text: str) -> int:
    """Count possible starts of a nonempty anchor. In 'aaa', 'aa' starts twice."""
    if source is None or not text:
        return 0
    count = start = 0
    while (at := source.find(text, start)) != -1:
        count += 1
        start = at + 1
    return count


def planted_text(original: str, defect: dict) -> str | None:
    """The source with the defect in it, or None unless its text stands there exactly once: at the first of two
    places the kit would judge another fault than the one the defect names."""
    if anchor_count(original, defect["find"]) != 1:
        return None
    return original.replace(defect["find"], defect["replace"], 1)


def unit_witness_name(defect: dict) -> str:
    witness = defect.get("unit_witness")
    if not isinstance(witness, str) or not witness.strip():
        raise ValueError(f"{defect.get('name')}: a unit defect must name its unit test")
    return witness


def select_shard(defects: list, index: int, count: int) -> list:
    if not 0 <= index < count <= len(defects):
        raise ValueError("expected 0 <= INDEX < COUNT <= the number of listed defects")
    return defects[index::count]


def select_unit_shard(defects: list, index: int, count: int) -> list:
    # The unit list may be shorter than the shard count; some shards then plant none.
    if not 0 <= index < count:
        raise ValueError("expected 0 <= INDEX < COUNT")
    return defects[index::count]


def named_witnesses(defect: dict) -> set[str]:
    shared = defect.get("model_witnesses", {})
    if not isinstance(shared, dict) or any(not name.strip() for name in shared):
        raise ValueError(f"{defect['name']}: model_witnesses must map model cases to named witnesses")
    witnesses = list(shared.values())
    if "witness" in defect:
        witnesses.append(defect["witness"])
    if any(not isinstance(witness, str) or not witness.strip() for witness in witnesses):
        raise ValueError(f"{defect['name']}: a named witness must be nonempty text")
    return set(witnesses)


def reconcile_shards(manifest: pathlib.Path, directory: pathlib.Path, kernel: str, count: int,
                     *, commit: str | None = None) -> dict:
    manifest_bytes = manifest.read_bytes()
    listed = json.loads(manifest_bytes.decode("utf-8"), object_pairs_hook=distinct_fields)
    defects = listed["defects"]
    unit_defects = listed.get("unit_defects", [])
    if not isinstance(unit_defects, list):
        raise ValueError("the manifest's unit_defects must be a list")
    names = [defect["name"] for defect in defects]
    unit_names = [defect["name"] for defect in unit_defects]
    if len(set(names + unit_names)) != len(names + unit_names) or not 1 <= count <= len(names):
        raise ValueError("the manifest needs distinct defect names and a valid shard count")
    for defect in unit_defects:
        unit_witness_name(defect)
    if kernel not in ("rust", "javascript"):
        raise ValueError("the shard kernel must be rust or javascript")
    if commit is not None and not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", commit):
        raise ValueError("a receipt needs the full lowercase checkout commit")
    summary = {"defects": len(names), "caught": len(names),
               "unit_defects": len(unit_names), "unit_caught": len(unit_names), "all_caught": True}
    shards = {}
    ran = set()
    witnesses = {}
    unit_witnesses = {}
    artifacts = [f"plant-{kernel}-{index}" for index in range(count)]
    if {path.name for path in directory.iterdir()} != set(artifacts):
        raise ValueError("shard artifacts do not match the complete partition")
    for index, artifact in enumerate(artifacts):
        folder = directory / artifact
        filename = f"shard-{index}.log"
        log = folder / filename
        if folder.is_symlink() or not folder.is_dir() or {path.name for path in folder.iterdir()} != {filename}:
            raise ValueError(f"{artifact} must contain exactly {filename}")
        if log.is_symlink() or not log.is_file():
            raise ValueError(f"{artifact}/{filename} must be a regular file")
        try:
            raw = log.read_bytes()
            lines = raw.decode("utf-8").removesuffix("\n").split("\n")
            if commit is not None:
                if lines[0] != f"source {commit}":
                    raise ValueError("expected an initial source line naming the checkout commit")
                if len(lines) < 2 or not re.fullmatch(r"inputs sha256:[a-f0-9]{64}", lines[1]):
                    raise ValueError("expected a second line with the digest of the files and the toolchain the shard ran")
                ran.add(lines[1].removeprefix("inputs "))
                lines = lines[2:]
            kit_witnesses, unit_seen = reconcile_shard(lines, defects, kernel, index, count,
                                                       unit_defects=unit_defects)
            witnesses.update(kit_witnesses)
            unit_witnesses.update(unit_seen)
            shards[filename] = "sha256:" + hashlib.sha256(raw).hexdigest()
        except (ValueError, KeyError) as err:
            raise ValueError(f"shard {index}: {err}") from err
    if commit is None:
        return summary
    # Shards that ran different inputs are counted like any others, and there is no one digest to cite them by (decision 0067).
    return {**summary, "commit": commit, "kernel": kernel, "inputs": ran.pop() if len(ran) == 1 else None,
            "manifest": "sha256:" + hashlib.sha256(manifest_bytes).hexdigest(),
            "shards": shards, "witnesses": witnesses, "unit_witnesses": unit_witnesses}


def reconcile_shard(lines: list[str], defects: list, kernel: str, index: int, count: int,
                    unit_defects: list | None = None) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    if not lines:
        raise ValueError("missing completion footer")
    footer = json.loads(lines[-1], object_pairs_hook=distinct_fields)
    assigned = select_shard(defects, index, count)
    unit_assigned = select_unit_shard(unit_defects, index, count) if unit_defects else []
    numbers = {"defects": len(assigned), "caught": len(assigned), "unfinished": 0,
               "shard_index": index, "shard_count": count, "inventory_count": len(defects)}
    flags = {"all_caught": False, "shard_caught": True}
    if kernel == "javascript":
        numbers.update(missed=0, stale=0, broken=0, caught_provisionally=0, caught_without_mismatch=0)
        flags.update(finished=True, cleaned_up=True)
    unit_numbers = {"unit_defects": len(unit_assigned), "unit_caught": len(unit_assigned),
                    "unit_unfinished": 0, "unit_inventory_count": len(unit_defects or [])}
    if kernel == "javascript":
        unit_numbers.update(unit_missed=0, unit_stale=0, unit_broken=0)
    # A manifest with unit defects is reconciled only against footers that count them
    # separately; a manifest without any may carry the older footer, or the same
    # separate counts at zero.
    shapes = [numbers | unit_numbers] if unit_defects else [numbers, numbers | unit_numbers]
    if (not isinstance(footer, dict)
            or not any(set(footer) == shape.keys() | flags.keys()
                       and all(type(footer[key]) is int and footer[key] == value
                               for key, value in shape.items())
                       for shape in shapes)
            or any(footer.get(key) is not value for key, value in flags.items())):
        raise ValueError("completion footer differs from the partition")
    if len(lines) != len(assigned) + len(unit_assigned) + 1:
        raise ValueError("wrong number of named catches")
    observed = {}
    unit_observed = {}
    for line, defect in zip(lines[:-1], assigned + unit_assigned, strict=True):
        record = json.loads(line, object_pairs_hook=distinct_fields)
        if not isinstance(record, dict) or record.keys() != {"defect", "witnesses"} or record["defect"] != defect["name"]:
            raise ValueError(f"expected a named catch for {defect['name']}")
        witnesses = record["witnesses"]
        if (not isinstance(witnesses, list) or not witnesses
                or any(not isinstance(case, str) or not case.strip() for case in witnesses)):
            raise ValueError(f"expected complete witness names for {defect['name']}")
        if len(set(witnesses)) != len(witnesses):
            raise ValueError(f"duplicate witness names for {defect['name']}")
        if defect in unit_assigned:
            missing = {f"unit: {unit_witness_name(defect)}"}.difference(witnesses)
            target = unit_observed
        else:
            missing = named_witnesses(defect).difference(witnesses)
            target = observed
        if missing:
            raise ValueError(f"missing declared witnesses for {defect['name']}: {', '.join(sorted(missing))}")
        target[defect["name"]] = sorted(witnesses)
    return observed, unit_observed


def reconcile_cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Reconcile the named catches from a complete shard run.")
    parser.add_argument("--reconcile", required=True, nargs=4, metavar=("MANIFEST", "DIRECTORY", "KERNEL", "COUNT"))
    parser.add_argument("--commit", help="require the same source commit in all logs and emit a named receipt")
    args = parser.parse_args(argv)
    manifest, directory, kernel, count = args.reconcile
    try:
        summary = reconcile_shards(pathlib.Path(manifest), pathlib.Path(directory), kernel, int(count), commit=args.commit)
    except (OSError, ValueError, TypeError, KeyError) as err:
        print(f"mutation receipts refused: {err}", file=sys.stderr)
        return 1
    print(json.dumps(summary))
    return 0


def main(argv: list[str] | None = None, *, tmp=None, emit_summary=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shard", nargs=2, type=int, metavar=("INDEX", "COUNT"),
                        help="judge one zero-based shard of the defect manifest")
    parser.add_argument("--witness-log", type=pathlib.Path, help="write the complete shard receipt to a new file")
    parser.add_argument("--judged", type=pathlib.Path, help="write what every judge reported for the unchanged kernel to a new file")
    parser.add_argument("--unchanged-only", action="store_true", help="judge the unchanged kernel and plant nothing")
    args = parser.parse_args([] if argv is None else argv)
    if args.unchanged_only and (args.judged is None or args.shard is not None):
        parser.error("--unchanged-only requires --judged, and takes no --shard")
    if args.judged is not None and args.shard is None and not args.unchanged_only:
        parser.error("--judged requires --shard or --unchanged-only")
    if args.witness_log is not None and args.shard is None:
        parser.error("--witness-log requires --shard")
    listed = json.loads((ROOT / "kernel" / "defects.json").read_text(encoding="utf-8"))
    defects = listed["defects"]
    unit_defects = listed.get("unit_defects", [])
    inventory_count = len(defects)
    unit_inventory_count = len(unit_defects)
    try:
        for defect in defects:
            named_witnesses(defect)
        for defect in unit_defects:
            unit_witness_name(defect)
    except ValueError as err:
        parser.error(str(err))
    if args.shard is not None:
        try:
            defects = select_shard(defects, *args.shard)
            unit_defects = select_unit_shard(unit_defects, *args.shard) if unit_defects else []
        except ValueError as err:
            parser.error(str(err))
    covers: dict[str, set[str]] = {}
    for path in sorted(ROOT.glob("conformance/kernel/*/*.json")):
        for case in json.loads(path.read_text(encoding="utf-8")).get("covers", []):
            covers.setdefault(case, set()).add(f"{path.parent.name}/{path.stem}")
    with tempfile.TemporaryDirectory(dir=tmp) as directory:
        copy = pathlib.Path(directory) / "kernel"
        shutil.copytree(ROOT / "kernel", copy, ignore=shutil.ignore_patterns("target"))
        judged = {}
        clean, failing = passes_kit(copy, judged=judged)
        if not clean:
            print("the unchanged kernel does not pass the kit:", failing)
            return 1
        if args.judged is not None:
            try:
                with args.judged.open("x", encoding="utf-8", newline="\n") as output:
                    json.dump(judged, output, indent=1, sort_keys=True)
            except OSError as err:
                print(f"UNFINISHED: the judges' reports could not be written ({err})")
                return 2
        if args.unchanged_only:
            print(json.dumps({"judges": len(judged)}))
            return 0
        by_name = any(asked_cases(defect, covers.get(defect.get("model_case"), set())) for defect in defects)
        unchanged = set_aside(program(copy), pathlib.Path(directory) / "unchanged") if by_name else None
        caught = unfinished = 0
        unit_caught = unit_unfinished = 0
        records = []
        # Every distinct unit witness must pass on the unchanged copy first, or a
        # rejection of the planted copy would show nothing.
        for witness in dict.fromkeys(unit_witness_name(defect) for defect in unit_defects):
            verdict = run_unit_witness(copy, witness)
            if verdict != "passed":
                print(f"the unchanged kernel's unit test {witness} did not pass ({verdict}); nothing was planted")
                return 1
        for defect in defects:
            source = copy / defect["file"]
            original = source.read_text(encoding="utf-8")
            planted = planted_text(original, defect)
            if planted is None:
                print(f"STALE    {defect['name']}: the text to replace is not in {defect['file']} exactly once")
                continue
            source.write_text(planted, encoding="utf-8")
            case = defect.get("model_case")
            covering = covers.get(case, set())
            ok, failing, missing = judge_defect(copy, unchanged, defect, covering)
            source.write_text(original, encoding="utf-8")
            if ok:
                print(f"MISSED   {defect['name']}: the kit accepts a kernel with this defect")
            elif failing == ["did not build"]:
                print(f"BROKEN   {defect['name']}: the kernel does not build with this defect, so nothing was shown")
            elif len(failing) == 1 and failing[0].endswith(" provisional"):
                unfinished += 1
                print(f"PROVISIONAL {defect['name']}: {failing[0]}, a repeated exit 1 naming no case, so nothing was shown")
            elif len(failing) == 1 and failing[0].endswith((" unfinished", " unsteady", " unchanged kernel")):
                unfinished += 1
                print(f"UNFINISHED {defect['name']}: {failing[0]}, so nothing was shown")
            elif case and not covering & set(failing):
                print(f"MISLABELLED {defect['name']}: no scenario that says it covers {case} rejects it; "
                      f"rejected only by {', '.join(failing[:4])}")
            elif missing:
                print(f"MISLABELLED {defect['name']}: named witnesses did not reject on both runs: {', '.join(sorted(missing))}; "
                      f"rejected by {', '.join(failing[:4])}")
            else:
                caught += 1
                print(f"caught   {defect['name']}: rejected by {', '.join(failing)}")
                if args.witness_log is not None:
                    records.append({"defect": defect["name"], "witnesses": failing})
        for defect in unit_defects:
            source = copy / defect["file"]
            original = source.read_text(encoding="utf-8")
            planted = planted_text(original, defect)
            if planted is None:
                print(f"STALE    {defect['name']}: the text to replace is not in {defect['file']} exactly once")
                continue
            source.write_text(planted, encoding="utf-8")
            witness = unit_witness_name(defect)
            verdict = run_unit_witness(copy, witness)
            replay = run_unit_witness(copy, witness) if verdict == "rejected" else verdict
            source.write_text(original, encoding="utf-8")
            if verdict == "passed":
                print(f"MISSED   {defect['name']}: its unit test {witness} accepts a kernel with this defect")
            elif verdict == "broken":
                print(f"BROKEN   {defect['name']}: the kernel does not build with this defect, so nothing was shown")
            elif verdict != "rejected" or replay != "rejected":
                unit_unfinished += 1
                print(f"UNFINISHED {defect['name']}: its unit test {witness} did not reject it on both runs")
            else:
                unit_caught += 1
                print(f"caught by unit test {defect['name']}: rejected by {witness}")
                if args.witness_log is not None:
                    records.append({"defect": defect["name"], "witnesses": [f"unit: {witness}"]})
    complete = caught == len(defects) and unit_caught == len(unit_defects)
    summary = {"defects": len(defects), "caught": caught, "unfinished": unfinished,
               "unit_defects": len(unit_defects), "unit_caught": unit_caught,
               "unit_unfinished": unit_unfinished,
               "all_caught": args.shard is None and complete}
    if args.shard is not None:
        index, count = args.shard
        summary.update(shard_index=index, shard_count=count, inventory_count=inventory_count,
                       unit_inventory_count=unit_inventory_count, shard_caught=complete)
    if args.witness_log is not None and complete:
        try:
            with args.witness_log.open("x", encoding="utf-8", newline="\n") as output:
                for record in [*records, summary]:
                    output.write(json.dumps(record) + "\n")
        except OSError as err:
            print(f"UNFINISHED: the shard receipt could not be written ({err})")
            return 2
    if emit_summary is None:
        print(json.dumps(summary))
    else:
        emit_summary(summary)
    return 0 if complete else 1


def run_batch_worker(argv, owned, sender) -> None:
    sys.stdout.reconfigure(line_buffering=True)
    summary = None

    def remember(record):
        nonlocal summary
        summary = record

    with sender:
        try:
            status = main(argv, tmp=owned, emit_summary=remember)
        except SystemExit as err:
            sender.send((err.code, None, True))
            raise
        sender.send((status, summary, False))
    sys.exit(status)


def receive_batch_receipt(receiver):
    # The worker has exited and both copies of the sender are closed. Reading
    # cannot wait for another message. Peeking at EOF can raise on Windows.
    try:
        receipt = receiver.recv()
    except EOFError:
        return None
    try:
        receiver.recv()
    except EOFError:
        return receipt
    return None


def run_admitted_worker(admission, start_worker, argv, work, sender):
    with admission:
        try:
            allowed = admission.recv() is True
        except EOFError:
            allowed = False
    if not allowed:
        sys.exit(2)
    start_worker(argv, work, sender)


def run_owned_batch(argv, owned, start_worker):
    context = get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    admission, release = context.Pipe(duplex=False)
    work = owned / WORK
    with receiver, sender, admission, release:
        worker = context.Process(target=run_admitted_worker, args=(admission, start_worker, argv, work, sender))
        worker.start()
        try:
            sender.close()
            admission.close()
            record_owner(owned, os.getpid(), worker.pid)
            work.mkdir(mode=0o700)
            release.send(True)
            release.close()
            worker.join()
            return worker.exitcode, receive_batch_receipt(receiver)
        finally:
            if worker.is_alive():
                worker.terminate()
                worker.join()
            worker.close()


def receipt_matches_exit(receipt, status) -> bool:
    if not isinstance(receipt, tuple) or len(receipt) != 3 or status not in (0, 1, 2):
        return False
    reported, summary, argument_exit = receipt
    if type(reported) is not int or reported != status:
        return False
    if summary is None:
        return status != 0 or argument_exit is True
    if argument_exit or not isinstance(summary, dict) or type(summary.get("all_caught")) is not bool:
        return False
    if any(type(summary.get(key)) is not int
           for key in ("defects", "caught", "unfinished", "unit_defects", "unit_caught", "unit_unfinished")):
        return False
    if status != 0:
        return not summary["all_caught"] and summary.get("shard_caught") is not True
    if summary["caught"] != summary["defects"] or summary["unfinished"] \
            or summary["unit_caught"] != summary["unit_defects"] or summary["unit_unfinished"]:
        return False
    if summary["all_caught"]:
        return "shard_caught" not in summary
    index, count, inventory = (summary.get(key) for key in ("shard_index", "shard_count", "inventory_count"))
    return (summary.get("shard_caught") is True
            and all(type(value) is int for value in (index, count, inventory))
            and 0 <= index < count <= inventory)


def supervise(argv: list[str], *, tmp=None, worker=run_batch_worker, cleanup=shutil.rmtree) -> int:
    try:
        owned = pathlib.Path(tempfile.mkdtemp(prefix="dodona-rust-plant-batch-", dir=tmp))
        try:
            record_owner(owned, os.getpid())
            status, receipt = run_owned_batch(argv, owned, worker)
        finally:
            cleanup(owned)
            if owned.exists():
                raise OSError("the batch directory is still present after cleanup")
    except OSError as err:
        print(f"UNFINISHED: the planted-defect batch could not run or clean up ({err})")
        return 2
    if not receipt_matches_exit(receipt, status):
        print(f"UNFINISHED: the planted-defect worker produced no valid completion receipt (exit {status})")
        return 2
    if receipt[1] is not None:
        print(json.dumps(receipt[1]))
    return status


if __name__ == "__main__":
    if sys.argv[1:2] == ["--reconcile"]:
        sys.exit(reconcile_cli(sys.argv[1:]))
    if "--unchanged-only" in sys.argv[1:]:
        sys.exit(main(sys.argv[1:]))
    sys.exit(supervise(sys.argv[1:]))
