"""A shard with one of its declared inputs missing must not succeed (decision 0067).

    python .github/site/withhold_inputs.py KERNEL JUDGED

Builds the declared tree without one judge tool, without one module the judges import and without one data file, in turn,
and has the unchanged kernel judged there. Each time either the judges must fail, or what they reported must differ from
JUDGED, the report of the full checkout. If neither happens, a file can go missing from the list and nothing would say so.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import tempfile

import shard_tree

RUNNERS = {"rust": [sys.executable, "-u", "tools/kit_adequacy.py"], "javascript": ["node", "kernel2/plant.js"]}


def withheld(root: pathlib.Path) -> dict[str, str]:
    scenarios = sorted(path for path in shard_tree.listed(root) if path.startswith("conformance/kernel/") and path.count("/") == 3)
    return {"a judge tool": "tools/run_ledger_cases.py", "a module the judges import": "tools/canonical.py", "a data file": scenarios[0]}


def judge(kernel: str, tree: pathlib.Path, kept: pathlib.Path) -> int:
    return subprocess.run([*RUNNERS[kernel], "--unchanged-only", "--judged", str(kept)], cwd=tree, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, check=False).returncode


def noticed(kernel: str, path: str, expected: dict, work: pathlib.Path, root: pathlib.Path = shard_tree.ROOT) -> str | None:
    """How the missing file showed, or None when the run succeeded and reported the same."""
    tree, kept = work / "tree", work / "judged.json"
    shard_tree.copy(root, tree)
    (tree / path).unlink()
    status = judge(kernel, tree, kept)
    if status != 0:
        return f"the judges ended with exit {status}"
    seen = json.loads(kept.read_text(encoding="utf-8"))
    differ = sorted(name for name in set(seen) | set(expected) if seen.get(name) != expected.get(name))
    return f"another report from {', '.join(differ)}" if differ else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kernel", choices=RUNNERS)
    parser.add_argument("judged", type=pathlib.Path)
    args = parser.parse_args()
    # The judges are started in another directory, so a relative program would not be found there.
    for name in ("DODONA_LEDGER_WRITER", "DODONA_OTHER_KERNEL"):
        if os.environ.get(name):
            os.environ[name] = str(pathlib.Path(os.environ[name]).resolve())
    expected, missed = shard_tree.load(args.judged), 0
    for what, path in withheld(shard_tree.ROOT).items():
        with tempfile.TemporaryDirectory(prefix="dodona-withheld-") as work:
            how = noticed(args.kernel, path, expected, pathlib.Path(work))
        missed += how is None
        print(f"{'noticed ' if how else 'NOT NOTICED'} {args.kernel}: without {what} ({path}): {how or 'the same report, and success'}", flush=True)
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
