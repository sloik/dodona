"""This site's executor for runs that need no shared queue: tests run on the CI machine itself (decision 0035).
Part of the site, not of dodona.

    python3 .github/site/local_executor.py .github/site/local-executor.json < BATCH

A kernel starts this once per batch, in the project root, with `{"runs": [{"number", "run_key", "run"}]}` on
standard input, and it answers on one line `{"ended": true, "reports": [{"run_key", "report"}]}`. For each run:

- A run whose program is a tool this site does not run here (the model checker, which runs on the shared queue)
  ends `unavailable`. The kernel records why the check has no answer and no result, so another run of the kernel, with
  the queue's executor, takes it.
- Its inputs are copied, and only they, into a fresh folder; a file whose identity is not the one the run names is
  not copied, and the run ends `cancelled`, which the kernel reads as an error.
- The program runs in that folder, in the run's working directory, with the run's wall limit; what it printed is
  kept under out/local-runs/, where the provider reads it. A run past its limit ends `timed-out`.
- A folder that the run declares comes back whole, and a single file does not. Nothing here holds a run to a memory limit.
  So a run that declares a file or sets that limit is not started and ends `unavailable`, with the reason, rather than
  passing over it without a word. The only program here is `bin/node`, and a run that names another file of the tool ends
  `cancelled`.
- Each tool the run asks for is reported as asked only when this machine's copy meets the site's pin (a version at
  or above the floor); otherwise with the digest measured, so the kernel finds a tool other than the one asked for
  and the check ends in error, never with a verdict.
- A site can instead supply an exact staged Node tree. The selected lock pin is measured before probing or
  running the staged program. Only the verified snapshot is launched.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from typing import NamedTuple

ROOT = pathlib.Path.cwd()
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[2] / name) for name in ("tools", "conformance/provider")]
import canonical  # noqa: E402
import host  # noqa: E402
import tooltree  # noqa: E402
from pinned_executor import NotRun, input_bytes, isolation, watch  # noqa: E402
from resolve_staged_lock import (  # noqa: E402
    has_fields, measured_pin, platform_key, portable_path, published_identity, staged_archive_listing,
)

KEPT = pathlib.Path("out") / "local-runs"


def child_environment() -> dict[str, str]:
    return {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT") if key in os.environ}


def identity(path: pathlib.Path) -> str | None:
    try:
        return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


class Runtime(NamedTuple):
    executable: str
    digest: str
    version: str
    platform: dict[str, str]


def measure(program: str) -> Runtime | None:
    found = shutil.which(program)
    if found is None:
        return None
    return probe_runtime(pathlib.Path(found).resolve())


def probe_runtime(executable: pathlib.Path) -> Runtime | None:
    probe = ("JSON.stringify({version: process.versions.node, os: process.platform, arch: process.arch,"
             "glibc: process.report?.getReport().header.glibcVersionRuntime})")
    try:
        digest = hashlib.sha256(executable.read_bytes()).hexdigest()
        result = subprocess.run([str(executable), "-p", probe], executable=str(executable),
                                capture_output=True, timeout=60, check=True, env=child_environment())
        fields = json.loads(result.stdout)
        os_name = {"darwin": "macos", "linux": "linux", "win32": "windows"}[fields["os"]]
        arch = {"arm64": "aarch64", "x64": "x86_64"}[fields["arch"]]
        version = fields["version"]
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version) is None:
            return None
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        return None
    platform = {"os": os_name, "arch": arch}
    if os_name == "linux" and isinstance(fields.get("glibc"), str):
        platform["libc"] = "gnu"
    return Runtime(str(executable), digest, version, platform)


@contextmanager
def retain_directories(outputs: list[dict], work: pathlib.Path, kept: pathlib.Path, name: str,
                       command: list[str] | None):
    wanted = [output for output in outputs if output.get("directory") is True]
    if not wanted:
        yield lambda: []
        return
    if not command:
        raise host.Refused("output-reader-not-configured")
    destination = pathlib.Path(tempfile.mkdtemp(prefix=f".pending-{name}-outputs-", dir=kept))
    published_root = destination.with_name(destination.name.removeprefix(".pending-"))
    reports: list[dict] = []
    published = False
    try:
        with ExitStack() as stack:
            prepared = []
            for i, output in enumerate(wanted, 1):
                stored = destination / f"d{i}"
                stored.mkdir()
                reader = stack.enter_context(host.DirectoryReader(command, work, retain=stored.absolute()))
                prepared.append((output, stored, reader))

            def capture():
                for output, stored, reader in prepared:
                    relative = output["path"]
                    measured = reader.measure(relative, optional=output.get("optional") is True)
                    if measured is None:
                        stored.rmdir()
                        continue
                    reports.append({"path": relative, "stored": (published_root / stored.name).relative_to(ROOT).as_posix(),
                                    "directory": True, **measured})
                return reports

            yield capture
        if reports:
            destination.rename(published_root)
            published = True
    finally:
        if not published:
            shutil.rmtree(destination)


def node_tree_matches(directory: pathlib.Path, tree: str, selected: dict, programs: set[str] | None) -> bool:
    if programs is not None:
        entries = staged_archive_listing(directory, tree, programs)
        return programs <= entries.keys() and tooltree.digest(list(entries.values())) == selected["digest"]
    staged = {key: value for key, value in selected.items() if key != "digest"}
    staged["tree"] = tree
    return measured_pin(directory, staged) == selected


class LockedSnapshot(NamedTuple):
    directory: pathlib.Path
    pin: dict
    programs: set[str] | None

    def verify(self) -> None:
        try:
            if node_tree_matches(self.directory, "node", self.pin, self.programs):
                return
        except (host.Refused, tooltree.Unusable, OSError, ValueError) as err:
            raise host.Refused("locked-tree-digest-mismatch: Node snapshot") from err
        raise host.Refused("locked-tree-digest-mismatch: Node snapshot")


def locked_node(settings: dict, directory: pathlib.Path, snapshot: pathlib.Path) -> tuple[Runtime, LockedSnapshot]:
    settings_fields = ("path", "tree", "platform")
    has_archive = has_fields(settings, *settings_fields, "archive")
    if (not (has_archive or has_fields(settings, *settings_fields)) or not portable_path(settings["path"])
            or not portable_path(settings["tree"]) or (has_archive and not portable_path(settings["archive"]))):
        raise host.Refused("bad-lock-binding: expected relative lock, staged tree and publisher archive paths")
    platform = settings["platform"]
    platform_key(platform)
    lock = json.loads((directory / settings["path"]).read_text(encoding="utf-8"))
    if not isinstance(lock, dict) or lock.get("lock") != "0.2" or not isinstance(lock.get("entries"), list):
        raise host.Refused("bad-lock-binding: expected a generated 0.2 lock")
    tools = [item for item in lock["entries"] if isinstance(item, dict) and item.get("name") == "node"]
    if len(tools) != 1:
        raise host.Refused("bad-lock-binding: expected one Node tool in the lock")
    node = tools[0]
    version = node.get("version")
    if (node.get("kind") != "tool" or node.get("requires") != [] or not isinstance(node.get("platforms"), list)
            or not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version)):
        raise host.Refused("bad-lock-binding: expected an exact Node tool without separate dependencies")
    variants = [pin for pin in node["platforms"] if isinstance(pin, dict) and pin.get("platform") == platform]
    if len(variants) != 1:
        raise host.Refused("bad-lock-binding: expected one Node pin for the exact platform")
    selected = variants[0]
    base_fields = ("platform", "digest", "entry", "upstream")
    archive_tree = has_fields(selected, *base_fields, "programs")
    archive_member = has_fields(selected, *base_fields, "archive_member")
    if not (archive_tree or archive_member or has_fields(selected, *base_fields)):
        raise host.Refused("bad-lock-binding: expected a generated Node pin")
    if has_archive != archive_member:
        raise host.Refused("bad-lock-binding: a TAR member pin requires its publisher archive")
    programs = None
    if archive_member:
        entry = selected["entry"]
        if not portable_path(entry):
            raise host.Refused("bad-lock-binding: expected an exact Node entry")
        staged = {"platform": platform, "tree": settings["tree"], "entry": entry, "upstream": selected["upstream"],
                  "archive": {"path": settings["archive"], "member": selected["archive_member"]}}
        if measured_pin(directory, staged) != selected:
            raise host.Refused("locked-tree-digest-mismatch: Node")
        programs = {entry}
    elif archive_tree:
        published_identity(selected["upstream"])
        declared = selected["programs"]
        if (not isinstance(declared, list) or not all(portable_path(path) for path in declared)
                or canonical.sort_set(declared) != declared or len(set(declared)) != len(declared)
                or selected["entry"] not in declared):
            raise host.Refused("bad-lock-binding: expected canonical Node program paths")
        programs = set(declared)

    source = directory / settings["tree"]
    if not archive_member and not node_tree_matches(directory, settings["tree"], selected, programs):
        raise host.Refused("locked-tree-digest-mismatch: Node")

    tree = snapshot / "node"
    executable = tree / selected["entry"]
    if programs is not None:
        shutil.copytree(source, tree, symlinks=True)
    else:
        tree.mkdir()
        shutil.copy2(source / selected["entry"], executable)
    checked = LockedSnapshot(snapshot, selected, programs)
    checked.verify()
    runtime = probe_runtime(executable)
    if runtime is None or runtime.version != version or runtime.platform != platform:
        raise host.Refused("locked-runtime-mismatch: Node")
    return runtime, checked


def floor_tools(site: dict) -> tuple[dict[str, Runtime], dict[str, str]]:
    pinned = {pin["name"]: pin for pin in site["pins"]}
    here = {name: runtime for name, program in site["programs"].items() if (runtime := measure(program))}
    measured = {pinned[name]["file"]: runtime.digest for name, runtime in here.items() if name in pinned}
    versions = {pinned[name]["file"]: runtime.version for name, runtime in here.items() if name in pinned}
    unmeasured, mismatched = host.tool_faults({n: pinned[n] for n in here if n in pinned}, measured, versions)
    floor_keys = {name: "sha256:" + host.floor_digest(pin) for name, pin in pinned.items()}
    digests = {name: "sha256:" + runtime.digest for name, runtime in here.items()}
    for name in (floor_keys.keys() & here.keys()) - set(unmeasured) - set(mismatched):
        digests[name] = floor_keys[name]
    return here, digests


def answer_batch(batch: dict, here: dict[str, Runtime], digests: dict[str, str], *,
                 reader: list[str] | None, locked: LockedSnapshot | None = None) -> int:
    kept = ROOT / KEPT
    kept.mkdir(parents=True, exist_ok=True)
    reports = []
    for item in batch["runs"]:
        run, key = item["run"], item["run_key"]
        name = f"r{item['number']}-{key.removeprefix('sha256:')[:16]}"
        program = run.get("program") or {}
        tool = program.get("tool")
        runtime = here.get(tool)
        request_platform = run.get("platform")
        matches = (runtime is not None and isinstance(request_platform, dict) and {"os", "arch"} <= request_platform.keys()
                   and all(field in runtime.platform and runtime.platform[field] == value
                           for field, value in request_platform.items()))
        if locked is not None:
            matches = matches and request_platform == locked.pin["platform"]
        reported_platform = request_platform if matches or runtime is None else runtime.platform
        ran = []
        requested_tools = run.get("tools", [])
        for asked in requested_tools:
            tool_name = asked.get("name")
            if tool_name in digests:
                ran.append({"name": tool_name, "digest": digests[tool_name]})
        report = {"handle": name, "platform": reported_platform, "tools_ran": ran, "isolation": isolation(), "outputs": []}
        captured = kept / f"{name}.txt"
        captured.write_bytes(b"")
        files = [output["path"] for output in run.get("outputs", []) if output.get("directory") is not True]
        if not matches:
            report["end"] = "unavailable"
        elif files or "memory_bytes" in (run.get("limits") or {}):
            report["end"] = "unavailable"
            why = (f"the run declares {', '.join(files)}, and only whole folders come back from here" if files
                   else "the run sets a memory limit, which nothing here holds it to")
            captured.write_bytes(f"local_executor: {why}\n".encode())
        elif (ran != requested_tools or program.get("path") != "bin/node" or (locked is not None and len(ran) != 1)
              or any(host.TOOL_NAME.search(word) for word in run.get("args", []))):
            report["end"] = "cancelled"
        else:
            with tempfile.TemporaryDirectory(prefix="dodona-local-") as tmp:
                work = pathlib.Path(tmp)
                complete = True
                for each in run.get("inputs", []):
                    data = input_bytes(ROOT, each)
                    if data is None:
                        complete = False  # not the file the run names: it is not run
                        break
                    target = work / each["path"]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                if not complete:
                    report["end"] = "cancelled"
                else:
                    wall = (run.get("limits") or {}).get("wall_ms")
                    argv = [runtime.executable, *run.get("args", [])]
                    try:
                        with retain_directories(run.get("outputs", []), work, kept, name, reader) as capture:
                            if locked is not None:
                                locked.verify()
                            try:
                                status, printed = watch(argv, work / run.get("cwd", "."), output_bytes=None, env=child_environment(),
                                                        wall_ms=wall if isinstance(wall, int) and wall > 0 else None)
                                captured.write_bytes(printed)
                            except NotRun as err:
                                captured.write_bytes(err.printed)
                                report["end"] = err.end
                            else:
                                if locked is not None:
                                    locked.verify()
                                outputs = capture()
                        if "end" not in report:
                            report.update(end="exited", exit_status=status, outputs=outputs)
                    except (host.Refused, OSError):
                        report["end"] = "cancelled"
        report["captured_output"] = {"path": captured.relative_to(ROOT).as_posix(), "identity": identity(captured)}
        reports.append({"run_key": key, "report": report})
    sys.stdout.buffer.write(json.dumps({"ended": True, "reports": reports}).encode("utf-8") + b"\n")
    return 0


def main() -> int:
    config = pathlib.Path(sys.argv[1]).resolve()
    site = json.loads(config.read_text(encoding="utf-8"))
    reader = [str(pathlib.Path(sys.argv[2]).absolute())] if len(sys.argv) > 2 else None
    batch = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    if "node_lock" in site:
        try:
            if "pins" in site or "programs" in site:
                raise host.Refused("bad-lock-binding: choose one Node pin mode")
            with tempfile.TemporaryDirectory(prefix="dodona-locked-node-") as folder:
                runtime, locked = locked_node(site["node_lock"], config.parent, pathlib.Path(folder))
                return answer_batch(batch, {"node": runtime}, {"node": locked.pin["digest"]}, reader=reader, locked=locked)
        except (host.Refused, tooltree.Unusable, OSError, ValueError) as err:
            print(f"lock binding refused: {err}", file=sys.stderr)
            return 1
    return answer_batch(batch, *floor_tools(site), reader=reader)


if __name__ == "__main__":
    sys.exit(main())
