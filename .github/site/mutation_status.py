"""Count current mutation receipts through the repository's native intent report.

    python .github/site/mutation_status.py --artifacts DIR --kernel FILE --output DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

from local_executor import measure
from model_request import git, policy_at, reference_fields
from provider_receipts import ENGINES, PLATFORMS, SUITES, catalogue, source_line

SITE = pathlib.Path(__file__).resolve().parent
ROOT = SITE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import canonical  # noqa: E402
import cite_run  # noqa: E402
import host  # noqa: E402
from kit_adequacy import reconcile_shards  # noqa: E402
from policy_input import NotValid  # noqa: E402
from run_run_cases import status_part  # noqa: E402

RECEIPT_TEST = "conformance/project/mutation-receipt.test.js"
MODEL_TEST = "conformance/project/model-witnesses.test.js"
PROVIDER_TEST = "conformance/project/provider-outcomes.test.js"
OBLIGATIONS = {
    "1": MODEL_TEST + "::every modeled defect has a witnessed native scenario",
    "2": PROVIDER_TEST + "::each provider fixture meets its declared outcome on each applicable platform",
    "3": RECEIPT_TEST + "::the checked source has a named catch for each planted defect",
}
NODE = "providers/node-test/provider.py"


def sidecar_of(test_file: str) -> str:
    """The sidecar `X.test.defects.json` beside a test file `X.test.js`, naming its planted defects (decision 0056)."""
    if not test_file.endswith(".test.js"):
        raise ValueError(f"{test_file} has no sidecar form")
    return test_file[:-len(".js")] + ".defects.json"


SIDECARS = tuple(sidecar_of(test) for test in (MODEL_TEST, PROVIDER_TEST, RECEIPT_TEST))
INTENT_CODE = ("providers/intents/provider.py", "providers/intents/intents_md.py")
SOURCE = "evidence/source.json"
SHARDS = 8
EVIDENCE_PATHS = (MODEL_TEST, PROVIDER_TEST, RECEIPT_TEST, *SIDECARS, "evidence/source.json", "evidence/rust/*", "evidence/javascript/*",
                  "spec/*/expected.json", "conformance/kernel/index.json", "conformance/kernel/*/*.json",
                  "evidence/providers/catalog.json", "evidence/providers/*/*.log")
PROJECT = f"""[project]
name = "dodona-mutation-evidence"
config = "0.2"

[[binding]]
name = "mutation-evidence"
provider = "dodona.node-test"
capabilities = ["obligation.enumerate", "obligation.check"]
match = {json.dumps(EVIDENCE_PATHS)}

[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
"""


def identity(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def write(path: pathlib.Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def checkout_file(commit: str, rel: str) -> bytes:
    return git("show", f"{commit}:{rel}")


def artifact_bytes(path: pathlib.Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path.name} is missing or is not a regular artifact")
    return path.read_bytes()


def stage_receipt(manifest: bytes, downloaded: pathlib.Path, staged: pathlib.Path,
                  kernel: str, commit: str, shards: int) -> dict:
    protected = staged / "defects.json"
    write(protected, manifest)
    logs = downloaded / "logs"
    receipt = artifact_bytes(downloaded / "receipt" / "mutation-receipt.json")
    reconciled = reconcile_shards(protected, logs, kernel, shards, commit=commit)
    if canonical.encode(host.strict_load(receipt)) != canonical.encode(reconciled):
        raise ValueError(f"{kernel} retained receipt differs from the exact checkout manifest and shard logs")
    for index in range(shards):
        name = f"shard-{index}.log"
        raw = artifact_bytes(logs / f"plant-{kernel}-{index}" / name)
        if identity(raw) != reconciled["shards"][name]:
            raise ValueError(f"{kernel} {name} changed during staging")
        write(staged / name, raw)
    write(staged / "receipt.json", receipt)
    return reconciled


def shard_source(commit: str, artifacts: pathlib.Path) -> tuple[pathlib.Path, str, dict | None]:
    """Where the shards' evidence of `commit` is, the commit they ran, and the citation that joins the two, if there is one.

    A run has either its own shards or one it cites (decision 0067), never both. A lookup that cites nothing leaves a note."""
    folder = artifacts / "cited"
    if not folder.is_dir() or {path.name for path in folder.iterdir()} <= {"no-citation.json"}:
        return artifacts, commit, None
    if any((artifacts / kernel).is_dir() and any((artifacts / kernel).rglob("*.log")) for kernel in ("rust", "javascript")):
        raise ValueError("the run has shards of its own beside the ones it cites")
    try:
        said = cite_run.check(folder, commit, ROOT)
    except (cite_run.NotCited, cite_run.Refused) as error:
        raise ValueError(f"the citation is refused: {error}") from error
    return folder, said["cited"]["commit"], {"inputs": said["inputs"], **said["cited"]}


def stage_provider_logs(catalog: dict, downloaded: pathlib.Path, staged: pathlib.Path) -> None:
    write(staged / "catalog.json", canonical.encode(catalog).encode("utf-8"))
    expected = {f"{engine}-{suite}.log" for engine in ENGINES for suite in SUITES}
    for system in PLATFORMS:
        source = downloaded / f"provider-evidence-{system}"
        if {path.name for path in source.glob("*.log")} != expected:
            raise ValueError(f"{system} artifact directory has a different provider judge inventory")
        for engine in ENGINES:
            for suite in SUITES:
                name = f"{engine}-{suite}.log"
                raw = artifact_bytes(source / name)
                header, separator, _ = raw.partition(b"\n")
                if not separator or header != source_line(catalog["commit"], system, engine, suite):
                    raise ValueError(f"{system}/{name} names a different producer or checkout")
                write(staged / system / name, raw)


def stage_inputs(commit: str, artifacts: pathlib.Path, root: pathlib.Path) -> None:
    shards, ran, citation = shard_source(commit, artifacts)
    for kernel, folder in (("rust", "kernel"), ("javascript", "kernel2")):
        manifest = checkout_file(commit, f"{folder}/defects.json")
        stage_receipt(manifest, shards / kernel, root / "evidence" / kernel, kernel, ran, SHARDS)
    case_files = ("conformance/provider/cases.json", "conformance/provider/check-cases.json")
    sessions, checks = (host.strict_load(checkout_file(commit, rel))["cases"] for rel in case_files)
    stage_provider_logs(catalogue(commit, sessions, checks), artifacts / "providers", root / "evidence/providers")
    (root / SOURCE).write_text(json.dumps({"commit": commit, "shards": SHARDS, "citation": citation}), encoding="utf-8")
    indexed = git("ls-tree", "-r", "--name-only", "-z", commit, "--", "spec", "conformance/kernel")
    inputs = [name.decode("utf-8") for name in indexed.split(b"\0") if re.fullmatch(
        rb"spec/[^/]+/expected\.json|conformance/kernel/(?:index\.json|[^/]+/[^/]+\.json)", name
    )]
    for rel in (MODEL_TEST, PROVIDER_TEST, RECEIPT_TEST, *SIDECARS, *inputs):
        write(root / rel, checkout_file(commit, rel))


def stage_project(commit: str, artifacts: pathlib.Path, root: pathlib.Path) -> dict:
    stage_inputs(commit, artifacts, root)
    (root / "dodona.toml").write_text(PROJECT, encoding="utf-8")
    indexed = git("ls-tree", "-r", "--name-only", "-z", commit, "--", "intents")
    inputs = [name.decode("utf-8") for name in indexed.split(b"\0") if re.fullmatch(
        rb"intents/[0-9][^/]*\.md", name
    )]
    for rel in (NODE, *INTENT_CODE, *inputs):
        write(root / rel, checkout_file(commit, rel))
    return native_status_request(commit, root, "dodona-mutation-evidence")


def native_status_request(commit: str, root: pathlib.Path, writer: str) -> dict:
    settings = host.strict_load(checkout_file(commit, ".github/site/local-executor.json"))
    runtime = measure(settings["programs"]["node"])
    if runtime is None:
        raise ValueError("the site's Node runtime could not be measured")
    runner_inputs = {}
    for rel in (".github/site/local_executor.py", ".github/site/local-executor.json"):
        raw = checkout_file(commit, rel)
        if (ROOT / rel).read_bytes() != raw:
            raise ValueError(f"{rel} differs from the checkout")
        runner_inputs[rel] = identity(raw)
    pin, = settings["pins"]
    tool = {"name": pin["name"], "version": ">=" + pin["floor"], "digest": "sha256:" + host.floor_digest(pin)}
    policy = policy_at(commit, validate=True)
    return {
        "root": str(root), "project": "dodona.toml", "policy_source": f"{commit}:{policy['identity']}",
        "owner_ledger": "owner.ledger", "ledgers": ["checks.ledger"], "policy": policy["policy"],
        # Decisions 0055 rule 1 and 0074: the line the reference policy is read from, that policy and its identity,
        # never the judged one's; a null identity when the line cannot be read here, which the kernels doubt.
        **reference_fields(),
        "site": {"writer": writer, "runner": canonical.identity(runner_inputs), "platform": runtime.platform,
                 "tools": [tool], "deadline_ms": 20000,
                 "providers": {"dodona.node-test": {"command": [sys.executable, NODE], "code": [NODE]},
                               "dodona.intent.markdown": {"command": [sys.executable, INTENT_CODE[0]], "code": list(INTENT_CODE)}}},
    }


def answer(command: list[str], request: dict, *, timeout: int = 120) -> dict:
    run = subprocess.run(command, input=json.dumps(request).encode(), capture_output=True, timeout=timeout, check=True)
    return host.strict_load(run.stdout, limit=None)


def run_and_judge(root: pathlib.Path, status: dict, kernel: pathlib.Path, *, ledger: str, transcript: str,
                  timeout: int = 120, **more) -> tuple[dict, dict, dict]:
    """What the first kernel's run says, with this site's own executor, and then what each kernel says of the project's status."""
    first, second = [str(kernel.resolve())], ["node", str(ROOT / "kernel2/dodona-kernel2.js")]
    executor = [sys.executable, str(SITE / "local_executor.py"), str(SITE / "local-executor.json")]
    run = answer([*first, "run"], dict(status, ledger=ledger, transcript=transcript, executor=executor, **more), timeout=timeout)
    return run, answer([*first, "status"], status), answer([*second, "status"], status)


def planted_defects(root: pathlib.Path, checks: dict[str, str]) -> dict[str, list[str]]:
    """Each check's planted-defect obligations, as the sidecar staged beside its test names them (decision 0056).

    They are read from the staged bytes, never from the report, so a defect the kernels did not list is missing
    rather than excused. A check with none refuses: a required criterion counts only a check shown able to fail."""
    planted = {}
    for check in checks.values():
        path, _, test = check.partition("::")
        sidecar = sidecar_of(path)
        try:
            entries = host.strict_load((root / sidecar).read_bytes())
        except host.Refused as error:
            raise ValueError(f"{sidecar} is not one JSON text: {error}") from error
        if (not isinstance(entries, list) or not entries
                or not all(isinstance(entry, dict) and entry.get("test") == test and isinstance(entry.get("name"), str)
                           for entry in entries)):
            raise ValueError(f"{sidecar} must name at least one planted defect of {check}, and only of it")
        names = [f"{check}::defect:{entry['name']}" for entry in entries]
        if len(set(names)) != len(names):
            raise ValueError(f"{sidecar} names a planted defect twice")
        planted[check] = names
    return planted


def prefix_sidecars(root: pathlib.Path, prefix: str, checks: dict[str, str]) -> None:
    """Point the sidecars of a bundle staged under `prefix` at the prefixed copies of their files.

    A sidecar's `file` is relative to the project root (decision 0056), and the combined trace stages a bundle
    one folder down, so the same defect names the same file there under the bundle's folder."""
    for check in checks.values():
        path = root / prefix / sidecar_of(check.partition("::")[0])
        entries = host.strict_load(path.read_bytes())
        for entry in entries:
            entry["file"] = f"{prefix}/{entry['file']}"
        write(path, json.dumps(entries, ensure_ascii=False).encode("utf-8"))


def linked(check: str, defects: dict[str, list[str]]) -> list[str]:
    """What a criterion checked by `check` links: the check and each of its planted defects, matched by its pattern."""
    return sorted([check, *defects[check]])


def require_caught(status: dict, checks: dict[str, str], defects: dict[str, list[str]]) -> None:
    """Each planted defect of each check is a passed obligation that expected a violation: it was caught."""
    if set(defects) != set(checks.values()) or not all(defects.values()):
        raise ValueError("each conformance check needs at least one planted defect")
    judged = status["judged"]["obligations"]
    reported = status["report"]["obligations"]
    for check in checks.values():
        for name in defects[check]:
            if (reported.get(name, {}).get("status") != "passed"
                    or judged.get(name, {}).get("preimage", {}).get("inputs", {}).get("expect") != "violated"):
                raise ValueError(f"the planted defect {name} was not caught")


def not_refused(run: dict) -> dict:
    """The part of a run's answer that is the project's status."""
    status = status_part(run)
    if "refused" in status:
        raise ValueError(f"the native evidence project refused with {status['refused']}: {status.get('detail', '')!r}")
    return status


def agreed_status(run: dict, first: dict, second: dict, checks: dict[str, str], defects: dict[str, list[str]]) -> dict:
    """The status that a run and both readers give alike, if it holds exactly these checks and their planted defects, and all of them passed."""
    status = not_refused(run)
    if any(canonical.encode(reader) != canonical.encode(status) for reader in (first, second)):
        raise ValueError("the native project run and both status readers must agree")
    obligations = status["report"]["obligations"]
    if set(defects) != set(checks.values()) or not all(defects.values()):
        raise ValueError("each conformance check needs at least one planted defect")
    expected = {*checks.values(), *(name for check in checks.values() for name in defects[check])}
    if set(obligations) != expected or any(item["status"] != "passed" for item in obligations.values()):
        raise ValueError(f"the current conformance evidence checks and their planted defects did not pass: {obligations}")
    require_caught(status, checks, defects)
    return status


def extract_report(run: dict, first: dict, second: dict, *, intent: str = "0005",
                   checks: dict[str, str] = OBLIGATIONS, defects: dict[str, list[str]],
                   gates: dict[str, int] | None = None) -> dict:
    status = agreed_status(run, first, second, checks, defects)
    report = status["report"]
    criteria = status["judged"]["intents"][intent]["criteria"]
    if any(sorted(criterion["checked_by"]) != (linked(checks[name], defects) if name in checks else [])
           for name, criterion in criteria.items()) or not checks.keys() <= criteria.keys():
        raise ValueError(f"intent {intent} must link each criterion to its exact conformance check")
    result = report["intents"][intent]
    if gates is not None and canonical.encode(result["gates"]) != canonical.encode(gates):
        raise ValueError(f"intent {intent} did not preserve the expected open gates")
    if result["score"] != {"met": len(checks), "of": len(criteria)}:
        raise ValueError(f"intent {intent} did not count exactly its conformance evidence criteria")
    return result


def provider_reports(trace: list) -> dict:
    starts, reports = {}, {}
    for event in trace:
        message = event["message"]
        if event["to"] != "provider" or message.get("capability") != "obligation.check":
            continue
        body = message["body"]
        if body["op"] == "start":
            if message["id"] in starts:
                raise ValueError("the provider trace repeats a start")
            starts[message["id"]] = body["obligation"]["name"]
        elif body["op"] == "run.result":
            obligation = starts[body["check"]]
            if obligation in reports:
                raise ValueError("the provider trace repeats a report")
            reports[obligation] = body["report"]
    return reports


def verify_capture(root: pathlib.Path, runs: list, report: dict) -> bytes:
    receipt, = runs
    capture = report["captured_output"]
    path = root / capture["path"]
    if not path.resolve().is_relative_to(root):
        raise ValueError("the captured test output is outside the staged project")
    captured = artifact_bytes(path)
    if (receipt["report"] != canonical.identity(report) or receipt["output"] != capture["identity"]
            or receipt["output"] != identity(captured)):
        raise ValueError("the recorded receipt differs from the native report or retained test output")
    return captured


def keep(root: pathlib.Path, output: pathlib.Path, run: dict, native: dict, *, ledger: str, transcript: str, manifest: str) -> None:
    """Put what a counted run left behind into a new folder."""
    output.mkdir(parents=True)
    shutil.copyfile(root / ledger, output / "checks.ledger")
    shutil.copyfile(root / transcript, output / "trace.json")
    shutil.copyfile(root / manifest, output / "source.json")
    for name, result_json in (("run", run), ("status", native)):
        (output / f"{name}.json").write_text(json.dumps(result_json, ensure_ascii=False) + "\n", encoding="utf-8")


def record_sampled_project(root: pathlib.Path, status: dict, kernel: pathlib.Path, output: pathlib.Path,
                           intent: str, checks: dict[str, str], *, gates: dict[str, int] | None = None,
                           manifest: str = "evidence/source.json", ledger: str = "checks.ledger",
                           transcript: str = "trace.json") -> dict:
    run, native, peer = run_and_judge(root, status, kernel, ledger=ledger, transcript=transcript)
    defects = planted_defects(root, checks)
    result = extract_report(run, native, peer, intent=intent, checks=checks, defects=defects, gates=gates)
    read = answer([str(kernel.resolve()), "ledger-read"], {"ledger": str(root / ledger)})
    entries = read["entries"]
    obligations = {*checks.values(), *(name for check in checks.values() for name in defects[check])}
    if read["torn"] or len(entries) != len(obligations) or any(
        entry["kind"] != "evidence" or entry["body"]["verdict"] != "passed" or entry["body"]["level"] != "sampled"
        for entry in entries
    ):
        raise ValueError("the ledger did not record the sampled conformance evidence checks")
    receipts = {entry["body"]["obligation"]: entry["body"]["runs"] for entry in entries}
    trace = host.strict_load((root / transcript).read_bytes(), limit=None)
    reports = provider_reports(trace)
    if set(receipts) != obligations or set(reports) != obligations:
        raise ValueError("the native ledger and provider must give one report per evidence check")
    captured = {
        criterion: verify_capture(root, receipts[obligation], reports[obligation])
        for criterion, obligation in checks.items()
    }
    # The output of each caught planted defect is kept beside its check's: criterion-N-defect-K.txt.
    captured.update({
        f"{criterion}-defect-{number}": verify_capture(root, receipts[name], reports[name])
        for criterion, obligation in checks.items() for number, name in enumerate(defects[obligation], 1)
    })

    keep(root, output, run, native, ledger=ledger, transcript=transcript, manifest=manifest)
    for criterion, raw in captured.items():
        (output / f"criterion-{criterion}.txt").write_bytes(raw)
    return result


def collect(artifacts: pathlib.Path, kernel: pathlib.Path, output: pathlib.Path) -> dict:
    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    if output.exists():
        raise ValueError("the mutation evidence output already exists")
    with tempfile.TemporaryDirectory(prefix="dodona-mutation-status-") as work:
        root = pathlib.Path(work).resolve()
        status = stage_project(commit, artifacts, root)
        result = record_sampled_project(root, status, kernel, output, "0005", OBLIGATIONS)
        return {"commit": commit, "intent": "0005", "criteria": list(OBLIGATIONS), "score": result["score"], "level": "sampled"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=pathlib.Path, required=True)
    parser.add_argument("--kernel", type=pathlib.Path, required=True)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.artifacts, args.kernel, args.output)
    except (OSError, ValueError, TypeError, KeyError, NotValid, subprocess.SubprocessError) as error:
        print(f"mutation evidence refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
