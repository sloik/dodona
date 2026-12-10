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
from model_request import git, policy_at
from provider_receipts import ENGINES, PLATFORMS, SUITES, catalogue, source_line

SITE = pathlib.Path(__file__).resolve().parent
ROOT = SITE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import canonical  # noqa: E402
import host  # noqa: E402
from kit_adequacy import reconcile_shards  # noqa: E402
from policy_input import NotValid  # noqa: E402

RECEIPT_TEST = "conformance/project/mutation-receipt.test.js"
MODEL_TEST = "conformance/project/model-witnesses.test.js"
PROVIDER_TEST = "conformance/project/provider-outcomes.test.js"
OBLIGATIONS = {
    "1": MODEL_TEST + "::every modeled defect has a witnessed native scenario",
    "2": PROVIDER_TEST + "::each provider fixture meets its declared outcome on each applicable platform",
    "3": RECEIPT_TEST + "::the checked source has a named catch for each planted defect",
}
NODE = "providers/node-test/provider.py"
INTENT_CODE = ("providers/intents/provider.py", "providers/intents/intents_md.py")
SOURCE = "evidence/source.json"
SHARDS = 8
EVIDENCE_PATHS = (MODEL_TEST, PROVIDER_TEST, RECEIPT_TEST, "evidence/source.json", "evidence/rust/*", "evidence/javascript/*",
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
    for kernel, folder in (("rust", "kernel"), ("javascript", "kernel2")):
        manifest = checkout_file(commit, f"{folder}/defects.json")
        stage_receipt(manifest, artifacts / kernel, root / "evidence" / kernel, kernel, commit, SHARDS)
    case_files = ("conformance/provider/cases.json", "conformance/provider/check-cases.json")
    sessions, checks = (host.strict_load(checkout_file(commit, rel))["cases"] for rel in case_files)
    stage_provider_logs(catalogue(commit, sessions, checks), artifacts / "providers", root / "evidence/providers")
    (root / SOURCE).write_text(json.dumps({"commit": commit, "shards": SHARDS}), encoding="utf-8")
    indexed = git("ls-tree", "-r", "--name-only", "-z", commit, "--", "spec", "conformance/kernel")
    inputs = [name.decode("utf-8") for name in indexed.split(b"\0") if re.fullmatch(
        rb"spec/[^/]+/expected\.json|conformance/kernel/(?:index\.json|[^/]+/[^/]+\.json)", name
    )]
    for rel in (MODEL_TEST, PROVIDER_TEST, RECEIPT_TEST, *inputs):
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
        "site": {"writer": writer, "runner": canonical.identity(runner_inputs), "platform": runtime.platform,
                 "tools": [tool], "deadline_ms": 20000,
                 "providers": {"dodona.node-test": {"command": [sys.executable, NODE], "code": [NODE]},
                               "dodona.intent.markdown": {"command": [sys.executable, INTENT_CODE[0]], "code": list(INTENT_CODE)}}},
    }


def answer(command: list[str], request: dict) -> dict:
    run = subprocess.run(command, input=json.dumps(request).encode(), capture_output=True, timeout=120, check=True)
    return host.strict_load(run.stdout, limit=None)


def extract_report(run: dict, first: dict, second: dict, *, intent: str = "0005",
                   checks: dict[str, str] = OBLIGATIONS, gates: dict[str, int] | None = None) -> dict:
    status = {name: value for name, value in run.items() if name != "counts"}
    if "refused" in status:
        raise ValueError(f"the native evidence project refused with {status['refused']}: {status.get('detail', '')}")
    if any(canonical.encode(reader) != canonical.encode(status) for reader in (first, second)):
        raise ValueError("the native project run and both status readers must agree")
    report = status["report"]
    obligations = report["obligations"]
    if set(obligations) != set(checks.values()) or any(item["status"] != "passed" for item in obligations.values()):
        raise ValueError(f"the current conformance evidence checks did not pass: {obligations}")
    criteria = status["judged"]["intents"][intent]["criteria"]
    if any(criterion["checked_by"] != ([checks[name]] if name in checks else [])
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


def record_sampled_project(root: pathlib.Path, status: dict, kernel: pathlib.Path, output: pathlib.Path,
                           intent: str, checks: dict[str, str], *, gates: dict[str, int] | None = None,
                           manifest: str = "evidence/source.json", ledger: str = "checks.ledger",
                           transcript: str = "trace.json") -> dict:
    run_request = dict(status, ledger=ledger, transcript=transcript,
                       executor=[sys.executable, str(SITE / "local_executor.py"), str(SITE / "local-executor.json")])
    primary = [str(kernel.resolve())]
    peer = ["node", str(ROOT / "kernel2/dodona-kernel2.js")]
    run = answer(primary + ["run"], run_request)
    native = answer(primary + ["status"], status)
    result = extract_report(run, native, answer(peer + ["status"], status), intent=intent, checks=checks, gates=gates)
    read = answer(primary + ["ledger-read"], {"ledger": str(root / ledger)})
    entries = read["entries"]
    obligations = set(checks.values())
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

    output.mkdir(parents=True)
    shutil.copyfile(root / ledger, output / "checks.ledger")
    shutil.copyfile(root / transcript, output / "trace.json")
    shutil.copyfile(root / manifest, output / "source.json")
    for name, result_json in (("run", run), ("status", native)):
        (output / f"{name}.json").write_text(json.dumps(result_json, ensure_ascii=False) + "\n", encoding="utf-8")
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
