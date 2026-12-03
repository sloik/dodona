"""Run one native vector judge and keep its completed result for this checkout.

    python .github/site/vector_receipts.py rust canonical tools/run_vectors.py out/vector-evidence/rust-canonical.log
    python .github/site/vector_receipts.py javascript path tools/run_path_vectors.py out/vector-evidence/javascript-path.log
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

from model_request import ROOT, canonical, git, host
from vector_kernel import (BUILD_RECORD, checkout, kernel_path, require_built_kernel, require_clean,
                           source_tree)
import run_path_vectors
import run_vectors

SUITES = {
    "canonical": ("canonical.json", run_vectors, ("canonical",)),
    "path": ("paths.json", run_path_vectors, ("path", "path-set")),
}


def complete_result(stdout: bytes, count: int) -> dict:
    expected = {"vectors": count, "matched": count, "all_matched": True, "unfinished": 0, "rejected": []}
    try:
        result = host.strict_load(stdout)
    except host.Refused as error:
        raise ValueError("the judge gave no complete vector result") from error
    if count <= 0 or canonical.encode(result) != canonical.encode(expected):
        raise ValueError("the judge gave no complete vector result")
    return result


def vector_source(commit: str, suite: str) -> bytes:
    name, _, _ = SUITES[suite]
    relative = f"conformance/vectors/{name}"
    committed = git("show", f"{commit}:{relative}")
    working = (ROOT / relative).read_bytes()
    if committed.replace(b"\r\n", b"\n") != working.replace(b"\r\n", b"\n"):
        raise ValueError(f"{name} differs from the checked-out vector file")
    return committed


def produce(path: Path, kernel: str, suite: str, judge_path: str) -> int:
    commit, platform = checkout()
    if path.name != f"{kernel}-{suite}.log":
        raise ValueError("the vector receipt needs a matching log name")
    require_clean(commit)
    raw = vector_source(commit, suite)
    _, judge, modes = SUITES[suite]
    if judge_path != Path(judge.__file__).relative_to(ROOT).as_posix():
        raise ValueError(f"{judge_path} is not the judge for {suite} vectors")
    count = len(judge.read_vectors())
    if kernel == "rust":
        binary = kernel_path(platform)
        runtime = require_built_kernel(commit, platform, path.with_name(BUILD_RECORD), binary)
        command = [str(binary)]
    else:
        runtime = source_tree(commit, "kernel2")
        command = ["node", "kernel2/dodona-kernel2.js"]
    judge_digest = "sha256:" + sha256(git("show", f"{commit}:{judge_path}")).hexdigest()
    run = subprocess.run([sys.executable, judge_path, "--", *command, *modes],
                         cwd=ROOT, stdout=subprocess.PIPE)
    sys.stdout.buffer.write(run.stdout)
    if run.returncode:
        return run.returncode if run.returncode > 0 else 2
    result = complete_result(run.stdout, count)
    require_clean(commit)
    if kernel == "rust" and require_built_kernel(commit, platform, path.with_name(BUILD_RECORD), binary) != runtime:
        raise ValueError("the Rust vector build changed during the judge")
    if raw != vector_source(commit, suite):
        raise ValueError("the committed vector file changed during the judge")
    header = {"commit": commit, "platform": platform, "kernel": kernel, "suite": suite,
              "vectors": "sha256:" + sha256(raw).hexdigest(), "judge": judge_digest, "runtime": runtime}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as receipt:
        receipt.write((canonical.encode(header) + "\n" + canonical.encode(result) + "\n").encode())
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", choices=("rust", "javascript"))
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("judge")
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        return produce(args.path, args.kernel, args.suite, args.judge)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"vector evidence could not be kept: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
