"""Count the replays of dodona's own models through the native intent report (decision 0108).

    python .github/site/replay_status.py --kernel FILE --output DIR

The first kernel runs each replay in `replays/`, and once more for each mistake that is planted beside it. Both kernels then judge
intent 0006 from the ledger. A planted mistake counts here only if it shows first where its row in `replays/planted.json` says. A
kernel can't know that, so this asks `tools/run_replays.py`, as whoever runs the replays by hand does.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from claim_coverage_status import INTENT_PATH, tracked_files
from model_request import git
from mutation_status import (INTENT_CODE, agreed_status, answer, checkout_file, identity, keep, native_status_request, not_refused,
                             require_caught, run_and_judge, verify_capture, write)
from policy_input import NotValid
from status import levels_told
import host
import replay_lists
import run_replays

INTENT, CRITERION, LEVEL = "0006", "4", "bounded"
GATES = {"hard": 4, "soft": 0, "deferred": 0, "deferred_open": 0}
CODE = ("providers/replay/provider.py", "providers/replay/steps_from_tlc.py")
PROVIDER = {"dodona.replay": {"command": [sys.executable, CODE[0]], "code": list(CODE)}}
SOURCE = "evidence/replays-source.json"
# A kernel waits for a batch as long as the longest run in it may take. This site's executor starts one run after the other, so the
# request says how long all of them together may take.
BATCH_SECONDS = 3600


def stage_inputs(commit: str, root: Path) -> list[str]:
    """Write everything that the replays need to where the commit has it, with a manifest. Returns the files that a project has to bind.
    The manifest isn't among them, because the replay provider takes each file without a role for code."""
    tracked = tracked_files(commit)
    bound = replay_lists.binding(sorted(tracked), lambda path: checkout_file(commit, path))
    needed = [*bound, run_replays.TABLE, *CODE]
    if missing := sorted(set(needed) - tracked):
        raise ValueError(f"inputs of the replays are missing or are not regular Git files: {', '.join(missing)}")
    inputs = {path: checkout_file(commit, path) for path in needed}
    for path, data in inputs.items():
        write(root / path, data)
    write(root / SOURCE, json.dumps({"commit": commit, "inputs": {path: identity(data) for path, data in inputs.items()}}, sort_keys=True).encode())
    return bound


def binding_of(bound: list[str]) -> str:
    return ('\n[[binding]]\nname = "replays"\nprovider = "dodona.replay"\ncapabilities = ["obligation.enumerate", "conformance.check"]\n'
            f"match = {json.dumps(bound)}\n")


def stage_project(commit: str, root: Path) -> dict:
    bound = stage_inputs(commit, root)
    for path in (*INTENT_CODE, *(path for path in tracked_files(commit) if INTENT_PATH.fullmatch(path))):
        write(root / path, checkout_file(commit, path))
    write(root / "dodona.toml", ('[project]\nname = "dodona-replays"\nconfig = "0.2"\n' + binding_of(bound) + '''
[[binding]]
name = "intents"
provider = "dodona.intent.markdown"
capabilities = ["intent.index"]
match = ["intents/[0-9]*.md"]
''').encode())
    request = native_status_request(commit, root, "dodona-replays")
    providers = request["site"]["providers"]
    request["site"]["providers"] = {**PROVIDER, "dodona.intent.markdown": providers["dodona.intent.markdown"]}
    return request


def planted_beside(root: Path) -> dict[str, list[str]]:
    """Each staged replay, with the checks of the mistakes that are planted beside it. They are read from the staged files, never from a
    report, so one that the kernels didn't list is missing rather than excused."""
    planted = {path: [f"{path}::defect:{name}" for name in one["mistakes"]] for path, one in replay_lists.replays_of(root).items()}
    if not planted:
        raise ValueError("no replay is staged")
    return planted


def every_check(planted: dict[str, list[str]]) -> list[str]:
    return sorted(name for path, mistakes in planted.items() for name in (path, *mistakes))


def exchanges(trace: list, names: list[str]) -> dict[str, dict]:
    """What the replay provider was asked and what it said, for each of these checks: the check, the report of its one run, and the verdict on
    that run. Nothing else keeps where a planted mistake showed, so a transcript that says more than this, or less, is refused."""
    started, asked, found = {}, {}, {}
    for event in trace:
        message = event["message"]
        if message.get("capability") != "conformance.check":
            continue
        body, number = message["body"], message["id"]
        if event["to"] == "provider" and (number in started or number in asked):
            raise ValueError(f"the transcript has two requests with the number {number}")
        if event["to"] == "provider" and body["op"] == "start":
            check, config = body["obligation"], body["obligation"]["config"]
            name = started[number] = check["name"]
            if name in found:
                raise ValueError(f"the transcript starts {name} twice")
            path, _, mistake = name.partition("::defect:")
            runs_as = config["replay"], config.get("defect", {}).get("name", "")
            if runs_as != (path, mistake):
                raise ValueError(f"the transcript starts {name} as the replay {runs_as[0]} with {runs_as[1] or 'nothing'} planted")
            found[name] = {"check": check}
        elif event["to"] == "provider":
            name = asked[number] = started[body["check"]]
            if "report" in found[name]:
                raise ValueError(f"the transcript has two runs of {name}")
            found[name]["report"] = body["report"]
        elif "final" in body:
            if number not in asked:
                raise ValueError(f"the transcript has a verdict on {started.get(number, 'no check')} without a run")
            if "final" in found[asked[number]]:
                raise ValueError(f"the transcript has two verdicts on {asked[number]}")
            found[asked[number]]["final"] = body["final"]
    if silent := sorted(name for name, one in found.items() if "final" not in one):
        raise ValueError(f"{len(silent)} checks have no verdict on a run, the first of them {silent[0]}")
    if other := sorted(found.keys() ^ {*names}):
        raise ValueError(f"the transcript is about other checks than the staged ones, the first of them {other[0]}")
    return found


def require_recorded(read: dict, names: list[str]) -> dict[str, list]:
    """The receipts of each check, if the ledger holds one result for each and nothing else, and each says that a replay went to its end."""
    entries = read["entries"]
    if read["torn"] or sorted(entry["body"].get("obligation", "") for entry in entries) != names or any(
        entry["kind"] != "evidence" or entry["body"]["verdict"] != "passed" or entry["body"]["level"] != LEVEL
        or entry["body"]["strength"] != {"class": "trace-replay", "rank": LEVEL} or entry["body"]["reach"]["finished"] is not True
        for entry in entries
    ):
        raise ValueError("the ledger does not hold one finished replay for each check and for each planted mistake")
    return {entry["body"]["obligation"]: entry["body"]["runs"] for entry in entries}


def require_counted(status: dict, planted: dict[str, list[str]]) -> None:
    """Criterion 4 of intent 0006 is hard. It rests on exactly these replays and the mistakes planted beside them, and it reaches `bounded`."""
    criterion = status["judged"]["intents"][INTENT]["criteria"].get(CRITERION, {})
    if criterion.get("gate") != "hard" or sorted(criterion.get("checked_by", [])) != every_check(planted):
        raise ValueError(f"intent {INTENT} criterion {CRITERION} must be hard, and must link each replay and each mistake planted beside one, and nothing else")
    require_caught(status, {path: path for path in planted}, planted)
    if status["report"]["intents"][INTENT]["criterion_levels"].get(CRITERION) != LEVEL:
        raise ValueError(f"intent {INTENT} criterion {CRITERION} does not reach {LEVEL}")


def record_replays(root: Path, status: dict, kernel: Path, output: Path, *, ledger: str = "checks.ledger", transcript: str = "trace.json") -> dict:
    """Run every replay of the staged project with the first kernel, and give back the status that both kernels report. What the runs left
    behind is kept in `output`."""
    planted = planted_beside(root)
    checks = {path: path for path in planted}
    run, native, peer = run_and_judge(root, status, kernel, ledger=ledger, transcript=transcript, timeout=BATCH_SECONDS + 300,
                                      batch_wait_floor_ms=BATCH_SECONDS * 1000)
    not_refused(run)
    replayed = exchanges(host.strict_load((root / transcript).read_bytes(), limit=None), every_check(planted))
    rows = run_replays.rows_of(host.strict_load((root / run_replays.TABLE).read_bytes()))
    # First what a replay itself says of a difference: neither the ledger nor a kernel's report keeps it.
    if wrong := [f"{name}: {why}" for name, one in replayed.items() for why in run_replays.wrong(one["check"], one["final"], rows)]:
        raise ValueError(f"{len(wrong)} of {len(replayed)} replays did not end as they have to. " + " ".join(wrong[:5]))
    report = agreed_status(run, native, peer, checks, planted)
    require_counted(report, planted)
    criteria, result = report["judged"]["intents"][INTENT]["criteria"], report["report"]["intents"][INTENT]
    if (any(each["checked_by"] for name, each in criteria.items() if name != CRITERION) or result["gates"] != GATES
            or result["score"] != {"met": 1, "of": len(criteria)}):
        raise ValueError(f"intent {INTENT} counts something else here than criterion {CRITERION} on its replays")
    receipts = require_recorded(answer([str(kernel.resolve()), "ledger-read"], {"ledger": str(root / ledger)}), every_check(planted))
    printed = {name: verify_capture(root, receipts[name], replayed[name]["report"]) for name in receipts}
    keep(root, output, run, native, ledger=ledger, transcript=transcript, manifest=SOURCE)
    for name, text in printed.items():
        path, _, mistake = name.removeprefix("replays/").partition(".replay.json::defect:")
        write(output / "runs" / (f"{path}/{mistake}.txt" if mistake else f"{path.removesuffix('.replay.json')}.txt"), text)
    return report


def collect(kernel: Path, output: Path) -> dict:
    if output.exists():
        raise ValueError("the output of the replays already exists")
    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    with tempfile.TemporaryDirectory(prefix="dodona-replays-") as work:
        root = Path(work).resolve()
        report = record_replays(root, stage_project(commit, root), kernel, output)
        planted = planted_beside(root)
    return {"commit": commit, "intent": INTENT, "criteria": [CRITERION], "replays": len(planted), "planted": len(every_check(planted)) - len(planted),
            "score": report["report"]["intents"][INTENT]["score"], "level": levels_told(report, INTENT)[CRITERION]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = collect(args.kernel, args.output)
    except (OSError, ValueError, TypeError, KeyError, NotValid, subprocess.SubprocessError) as error:
        print(f"replays refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
