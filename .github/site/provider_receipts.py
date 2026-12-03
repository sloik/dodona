"""Keep named provider judge results from this checkout.

    python .github/site/provider_receipts.py LOG ENGINE SUITE -- JUDGE ...
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

from model_request import git

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from run_check_cases import case_id  # noqa: E402

PLATFORMS = {"macos": "darwin", "linux": "linux", "windows": "win32"}
ENGINES = ("reference", "rust", "javascript")
SUITES = ("session", "check")


def catalogue(commit: str, sessions: list[dict], checks: list[dict]) -> dict:
    entries = {}
    for platform, system in PLATFORMS.items():
        kinds = {}
        for suite, cases in (("session", sessions), ("check", checks)):
            lines = []
            labels = set()
            skipped = faults = controls = 0
            for case in cases:
                label = case["mode"] if suite == "session" else f"{case['mode']} ({case['run']}) [{case_id(case)}]"
                if label in labels:
                    raise ValueError(f"{suite} provider catalogue repeats {label}")
                labels.add(label)
                if suite == "check" and system in case.get("not_on", []):
                    lines.append(f"skip     {label}: not on {system}, where the provider cannot make what the case needs")
                    skipped += 1
                    continue
                lines.append(f"match    {label}")
                if case["outcome"] in ("error", "refused") or case.get("verdict") == "error":
                    faults += 1
                else:
                    controls += 1
            if not faults or not controls:
                raise ValueError(f"{platform} {suite} needs both observed faults and controls")
            matched = len(cases) - skipped
            footer = {"cases": len(cases), "matched": matched, "all_matched": True, "unfinished": 0, "rejected": []}
            if suite == "check":
                footer.update(judged=matched, skipped=skipped)
            kinds[suite] = {"lines": lines, "footer": footer, "faults": faults, "controls": controls}
        entries[platform] = kinds
    return {"commit": commit, "platforms": entries}


def source_line(commit: str, platform: str, engine: str, suite: str) -> bytes:
    return f"source {commit} {platform} {engine} {suite}".encode("ascii")


def main() -> int:
    if len(sys.argv) < 6 or sys.argv[4] != "--":
        print(__doc__, file=sys.stderr)
        return 2
    path = pathlib.Path(sys.argv[1])
    engine, suite = sys.argv[2:4]
    try:
        platform = next((name for name, system in PLATFORMS.items() if system == sys.platform), None)
        if platform is None or engine not in ENGINES or suite not in SUITES or path.name != f"{engine}-{suite}.log":
            raise ValueError("the provider receipt needs a supported platform, engine, suite and matching log name")
        commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
        judge = subprocess.run(sys.argv[5:], stdout=subprocess.PIPE)
        sys.stdout.buffer.write(judge.stdout)
        if judge.returncode:
            return judge.returncode if judge.returncode > 0 else 2
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as log:
            log.write(source_line(commit, platform, engine, suite) + b"\n" + judge.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"provider evidence could not be kept: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
