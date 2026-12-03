"""Build and record the Rust kernel used by the platform vector judges.

    python .github/site/vector_kernel.py out/vector-evidence/rust-build.json
"""
from __future__ import annotations

import argparse
from hashlib import file_digest, new
from pathlib import Path
import subprocess
import sys
import tempfile

from model_request import ROOT, canonical, git, host
from provider_receipts import PLATFORMS

BUILD_RECORD = "rust-build.json"
SOURCE_INPUTS = (".cargo", ".gitattributes", ".github/site", "rust-toolchain.toml", "conformance/vectors",
                 "kernel", "kernel2", "tools")


def checkout() -> tuple[str, str]:
    platform = next((name for name, system in PLATFORMS.items() if system == sys.platform), None)
    if platform is None:
        raise ValueError("the vector judge needs a supported platform")
    return git("rev-parse", "--verify", "HEAD").decode("ascii").strip(), platform


def require_clean(commit: str) -> None:
    head, _ = checkout()
    if head != commit:
        raise ValueError("the vector checkout changed")
    if git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *SOURCE_INPUTS):
        raise ValueError("dirty vector inputs differ from the checked-out source")
    entries = git("ls-tree", "-r", "-z", commit, "--", *SOURCE_INPUTS)
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        metadata, name = entry.split(b"\t", 1)
        mode, kind, expected = metadata.decode("ascii").split()
        path = ROOT / name.decode("utf-8")
        if kind != "blob" or mode == "120000" or path.is_symlink() or not path.is_file():
            raise ValueError(f"{name.decode('utf-8')} is not a regular vector build input")
        raw = path.read_bytes()
        if git_blob(raw, expected) != expected and git_blob(raw.replace(b"\r\n", b"\n"), expected) != expected:
            raise ValueError(f"{name.decode('utf-8')} differs from its committed vector build input")


def git_blob(raw: bytes, expected: str) -> str:
    algorithm = "sha1" if len(expected) == 40 else "sha256"
    h = new(algorithm, f"blob {len(raw)}\0".encode(), usedforsecurity=False)
    h.update(raw)
    return h.hexdigest()


def source_tree(commit: str, directory: str) -> str:
    return git("rev-parse", "--verify", f"{commit}:{directory}").decode("ascii").strip()


def kernel_path(platform: str) -> Path:
    name = "dodona-kernel.exe" if platform == "windows" else "dodona-kernel"
    return ROOT / "kernel/target/release" / name


def binary_digest(binary: Path) -> str:
    if binary.is_symlink() or not binary.is_file():
        raise ValueError("the built Rust kernel needs a regular executable file")
    with binary.open("rb") as source:
        return "sha256:" + file_digest(source, "sha256").hexdigest()


def build_identity(commit: str, platform: str, binary: Path) -> dict:
    return {"commit": commit, "platform": platform, "kernel_tree": source_tree(commit, "kernel"),
            "binary": binary_digest(binary)}


def require_built_kernel(commit: str, platform: str, record: Path, binary: Path) -> str:
    if record.is_symlink() or not record.is_file():
        raise ValueError("the Rust kernel needs its recorded vector build")
    try:
        saved = host.strict_load(record.read_bytes())
    except host.Refused as error:
        raise ValueError("the Rust kernel needs a valid recorded vector build") from error
    expected = build_identity(commit, platform, binary)
    if canonical.encode(saved) != canonical.encode(expected):
        raise ValueError("the Rust kernel differs from its recorded vector build")
    return expected["binary"]


def build(path: Path) -> None:
    if path.name != BUILD_RECORD or path.exists():
        raise ValueError("the vector build needs a new build record")
    commit, platform = checkout()
    require_clean(commit)
    binary = kernel_path(platform)
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vector-build-", dir=binary.parent.parent) as work:
        target = Path(work)
        subprocess.run(["cargo", "build", "--release", "--locked", "--manifest-path", "kernel/Cargo.toml",
                        "--target-dir", str(target)], cwd=ROOT, check=True)
        require_clean(commit)
        built = target / "release" / binary.name
        identity = build_identity(commit, platform, built)
        built.replace(binary)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as record:
            record.write((canonical.encode(identity) + "\n").encode())
    print(canonical.encode(identity))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        build(args.path)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"vector build could not be kept: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
