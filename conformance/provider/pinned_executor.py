"""An executor for the tools a site file names, whatever they are. Part of the conformance kit (issue 475).

    python pinned_executor.py SITE < BATCH

SITE is the site file of the provider kit; only its `tools` are read, each a name and the absolute path of a file or a folder.
The executor is started in a project's root, as a project run starts it, with `{"runs": [{"number", "run_key", "run"}]}` on
standard input. It answers on one line `{"ended": true, "reports": [{"run_key", "report"}]}`. For each run:

- Each tool the run lists is measured, a folder by its tree digest and a file by its bytes, and reported with the digest
  measured, never the one asked for. If one is another tool than the one asked for, nothing is started, and `tools_ran`
  still says what was measured, to show which one it was. Name the whole folder of a tool that is more than one file: what
  is not measured is not pinned.
- A tool is measured once before the first run of the batch that lists it and once after the last run (decision 0088). If it
  has changed by then, no run that listed it has a result, because nobody knows which run had which. Each is `cancelled`,
  however it had ended, and names what is different. One that was also put back by then is not noticed. Nothing is answered
  before that.
- The program and each `${tool:NAME}/PATH` is one exact file of a tool. A tool that is a single file holds only that one, so
  the last part of PATH must be its name; `.exe` may be left out. Nothing is searched for and no shell is used. A file that
  this platform cannot start by itself needs its runtime as the program.
- The run gets a folder of its own that holds its inputs and nothing else, each compared with the identity the run gives.
  An input that is not there is never taken for an empty file, nor is one ever written over another: the usual disks of a
  Mac and of Windows have one name for A.txt and a.txt, so a run with both of them does not take place there.
- At its time limit, or when it prints more than its output limit, the run and everything it started is ended. So it is
  when a host ends this executor. A process that deliberately leaves the run's process group (on Unix) or job (on Windows)
  is not reached. A run is over when its program ends: what that has started and left running is ended then, and a file
  it was still writing comes back as it is.
- What it printed, standard output first and then standard error, and each file it declared as an output, whatever its size,
  are kept under out/pinned-runs/ in the project. A declared file that is not there, and is not optional, is no result.
  Nor is one, optional or not, where something else is there, such as a link or a folder, or that cannot be read. Left out
  without a word, it would read as if the run had written nothing.

A run that did not take place has the reason in its captured output. A run that keeps a folder, sets a memory limit, is for
another platform or has two inputs with one name here ends `unavailable`, because this cannot do it. It is no sandbox and
reports `best-effort`: a tool can still read other files and reach the network. It inherits few variables of the environment,
`PATH` and `HOME` among them. Where the folder for temporary files lies inside the project, it reports `none` (decision 0094).
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
import host  # noqa: E402
import provider_host  # noqa: E402
import tooltree  # noqa: E402
from run_provider_kit import observed_identity as identity, this_platform  # noqa: E402

KEPT = pathlib.Path("out") / "pinned-runs"
GUARD = """import os, signal, sys
group = 0
for line in sys.stdin:
    group = int(line)
if group:
    os.killpg(group, signal.SIGKILL)
"""
INHERITED = ("PATH", "HOME", "LANG", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT")  # what `best-effort` allows (decision 0094)


class NotRun(Exception):
    """The run gave nothing a provider could interpret: how it ended, why, and what it had printed if it was started."""

    def __init__(self, end: str, why: str, printed: bytes | None = None):
        super().__init__(why)
        self.end, self.printed = end, f"pinned_executor: {why}\n".encode() if printed is None else printed


def site_tools(site: pathlib.Path) -> dict[str, pathlib.Path]:
    """The tools of the site file, by name. A relative path would mean another file in each project this is started in."""
    held = host.strict_load(site.read_bytes())
    tools = held.get("tools") if isinstance(held, dict) else None
    if not isinstance(tools, list) or not all(isinstance(tool, dict) and isinstance(tool.get("name"), str) and isinstance(tool.get("path"), str) for tool in tools):
        raise host.Refused("it needs a list `tools`, each with a name and a path")
    for tool in tools:
        if not pathlib.Path(tool["path"]).is_absolute():
            raise host.Refused(f"the path of the tool {tool['name']} must be absolute")
    here = {tool["name"]: pathlib.Path(tool["path"]) for tool in tools}
    if len(here) != len(tools):
        raise host.Refused("two of its tools have one name")
    return here


def measured(name: str, tool: pathlib.Path) -> tuple[str, dict[str, dict]]:
    """The digest of a tool as the kit measures it, and what it was taken from, by path."""
    try:
        if not tool.is_dir():
            digest = identity(tool.read_bytes())
            return digest, {tool.name: {"identity": digest}}
        items = tooltree.listing(tool)
        return tooltree.digest(items), {item["path"]: item for item in items}
    except (OSError, tooltree.Unusable) as err:
        raise NotRun("unavailable", f"the tool {name} could not be measured: {err.told if isinstance(err, tooltree.Unusable) else type(err).__name__}") from err


class Tools:
    """The tools of the site for one batch. Each is measured when a run first lists it and once more when all runs are over."""

    def __init__(self, here: dict[str, pathlib.Path]):
        self.here = here
        self.seen: dict[str, tuple[str, dict[str, dict]] | NotRun] = {}

    def digest(self, name: str) -> str:
        if name not in self.seen:
            try:
                self.seen[name] = measured(name, self.here[name])
            except NotRun as err:
                self.seen[name] = err
        seen = self.seen[name]
        if isinstance(seen, NotRun):
            raise seen
        return seen[0]

    def changed(self) -> dict[str, str]:
        """Each tool that is another now than it was, by name, and what is different about it."""
        found = {}
        for name, seen in self.seen.items():
            if isinstance(seen, NotRun):
                continue
            before = seen[1]
            try:
                now = measured(name, self.here[name])[1]
            except NotRun as err:
                found[name] = f"while the runs went on: {err}"
                continue
            if other := sorted(path for path in {**before, **now} if before.get(path) != now.get(path)):
                found[name] = f"the tool {name} was changed while the runs went on: {', '.join(other[:5])}{f' and {len(other) - 5} more' if other[5:] else ''}"
        return found


def tools_of(run: dict, tools: Tools, ran: list[dict]) -> None:
    """The digest of each tool the run lists, added to `ran` as it is found."""
    for tool in run["tools"]:
        if tool["name"] in tools.here:
            ran.append({"name": tool["name"], "digest": tools.digest(tool["name"])})
    lacking = [tool["name"] for tool in run["tools"] if tool["name"] not in tools.here]
    if lacking:
        raise NotRun("unavailable", f"the site file names no tool {', '.join(lacking)}")


def file_of(run: dict, here: dict[str, pathlib.Path], name: str, inside: str) -> str:
    """Where the file `inside` of the tool `name` is on this machine."""
    if name not in [tool["name"] for tool in run["tools"]]:
        raise NotRun("cancelled", f"the run names the tool {name} and does not list it")
    tool = here[name]
    full = tool / inside if tool.is_dir() else tool
    if full == tool and pathlib.PurePosixPath(inside).name.removesuffix(".exe") != tool.name.removesuffix(".exe"):
        raise NotRun("cancelled", f"the tool {name} is the one file {tool.name}, and the run names {inside}")
    if not full.resolve().is_relative_to(tool.resolve()):
        raise NotRun("cancelled", f"{inside} is not inside the tool {name}")
    if not full.is_file():
        raise NotRun("cancelled", f"the tool {name} has no file {inside}")
    return str(full)


def argument(run: dict, here: dict[str, pathlib.Path], word: str) -> str:
    if named := host.TOOL_FILE.fullmatch(word):
        return file_of(run, here, named[1], named[2])
    if host.TOOL_NAME.search(word):
        raise NotRun("cancelled", f"the argument {word!r} is not one file of a tool")
    return word


def input_bytes(root: pathlib.Path, each: dict) -> bytes | None:
    """The bytes of a run's input, if the project holds those the run is about. They are read once, so that what was compared
    is what the run gets."""
    try:
        data = (root / each["path"]).read_bytes() if host.plain_file(root, each["path"], maximum=None) else None
    except OSError:
        return None
    return data if data is not None and identity(data) == each["identity"] else None


def lay_out(work: pathlib.Path, inputs: list[dict]) -> None:
    """Put a run's inputs into its folder. Each file and each folder has to be new there, or the later of two that the disk has
    one name for would take the place of the other, and the result would be kept for the bytes of both (issue 574)."""
    made: set[str] = set()
    for each in inputs:
        data = input_bytes(pathlib.Path.cwd(), each)
        if data is None:
            raise NotRun("cancelled", f"{each['path']} does not hold the bytes the run is about")
        parts = each["path"].split("/")
        for place in ("/".join(parts[:end]) for end in range(1, len(parts) + 1)):
            if place in made:  # by its exact name: a folder of several inputs, or an input that the run names twice
                continue
            try:
                if place != each["path"]:
                    (work / place).mkdir()
                else:
                    with open(work / place, "xb") as file:
                        file.write(data)
            except FileExistsError:
                beside = next((name for name in made if os.path.samefile(work / name, work / place)), "what is there")
                raise NotRun("unavailable", f"{place} cannot be put beside {beside}: the disk where runs take place has one name for both") from None
            made.add(place)


def nothing_at(place: pathlib.Path) -> bool:
    """Whether nothing is there, not even a link. Where nobody may look, there may be something."""
    try:
        os.lstat(place)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        pass
    return False


def left_file(work: pathlib.Path, output: dict) -> bytes | None:
    """What the run left in a file it declared, or None if it left nothing there and the file is optional."""
    place = work / output["path"]
    if nothing_at(place):
        if not output.get("optional"):
            raise NotRun("cancelled", f"the run left no file {output['path']}")
        return None
    if not host.plain_file(work, output["path"], maximum=None):
        raise NotRun("cancelled", f"what is at {output['path']} is no plain file reached without a link, or may not be looked at, so it cannot come back")
    try:
        return place.read_bytes()
    except OSError as err:
        raise NotRun("cancelled", f"{output['path']} is there and cannot be read: {type(err).__name__}") from err


@functools.cache
def guard() -> subprocess.Popen:
    """The process that ends the run in progress when this one is gone. It is told each run's group, and reads until then."""
    return subprocess.Popen([sys.executable, "-I", "-S", "-c", GUARD], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def guarded(group: int) -> None:
    """Say which process group is running now, or 0 for none.

    A run has a group of its own, so that it can be ended without ending this executor. A host ends an executor by its
    group, and that would miss the run. On Windows a job holds the jobs made inside it, so nothing is needed."""
    if not provider_host.WINDOWS:
        guard().stdin.write(f"{group}\n".encode())
        guard().stdin.flush()


def watch(command: list[str], folder: pathlib.Path, *, wall_ms: int | None, output_bytes: int | None, env=None) -> tuple[int, bytes]:
    """Run the command to its end within its limits, None for no limit: its exit status, and what it printed."""
    guarded(0)  # there before the run is
    try:
        tree = provider_host.Tree(command, cwd=folder, env=env)
    except OSError as err:
        raise NotRun("unavailable", f"{pathlib.Path(command[0]).name} could not be started: {type(err).__name__}: {err.strerror}") from err
    too_much = threading.Event()
    said = [bytearray(), bytearray()]

    def read(pipe, kept: bytearray) -> None:
        while chunk := pipe.read1(65536):
            kept += chunk
            if output_bytes is not None and sum(map(len, said)) > output_bytes:
                too_much.set()
                return

    readers = [threading.Thread(target=read, args=pair, daemon=True) for pair in zip((tree.proc.stdout, tree.proc.stderr), said)]
    stop, end = None if wall_ms is None else time.monotonic() + wall_ms / 1000, None
    try:
        guarded(tree.proc.pid)
        tree.proc.stdin.close()
        for reader in readers:
            reader.start()
        while tree.proc.poll() is None and not too_much.is_set():
            if stop is not None and time.monotonic() > stop:
                end = "timed-out"
                break
            time.sleep(0.01)
        status = tree.proc.returncode
    finally:
        tree.end()
    guarded(0)
    for reader in readers:
        reader.join(timeout=5)
    printed = bytes(said[0] + said[1])[:output_bytes]
    if too_much.is_set():
        end = "limit-exceeded"
    elif any(reader.is_alive() for reader in readers):
        raise NotRun("cancelled", "its output did not end when it was ended")
    if end is not None:
        raise NotRun(end, "it was stopped at a limit", printed)
    return status, printed


def perform(run: dict, tools: Tools, ran: list[dict], kept: pathlib.Path) -> tuple[int, bytes, list[dict]]:
    """Do one run, in the project's root: its exit status, what it printed, and the files it declared."""
    if any(output.get("directory") for output in run["outputs"]):
        raise NotRun("unavailable", "the run keeps a folder, which this executor cannot return")
    if "memory_bytes" in run["limits"]:
        raise NotRun("unavailable", "the run sets a memory limit, which this executor cannot hold it to")
    if run["platform"] != this_platform():
        raise NotRun("unavailable", f"the run is for {run['platform']}, and this is {this_platform()}")
    tools_of(run, tools, ran)
    if ran != run["tools"]:
        raise NotRun("cancelled", "a tool here is not the one the run asks for")
    command = [file_of(run, tools.here, run["program"]["tool"], run["program"]["path"]), *[argument(run, tools.here, word) for word in run["args"]]]
    with tempfile.TemporaryDirectory(prefix="dodona-pinned-run-", ignore_cleanup_errors=True) as folder:
        work = pathlib.Path(folder).resolve()
        lay_out(work, run["inputs"])
        start = work / run.get("cwd", ".")
        if not start.is_dir():
            raise NotRun("cancelled", f"no input is in the folder {run['cwd']}, so the run cannot start there")
        status, printed = watch(command, start, wall_ms=run["limits"]["wall_ms"], output_bytes=run["limits"]["output_bytes"])
        outputs = []
        for output in run["outputs"]:
            data, target = left_file(work, output), kept / "files" / output["path"]
            if data is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                outputs.append({"path": target.as_posix(), "identity": identity(data)})
    return status, printed, outputs


def isolation() -> str:
    """The word for a run in the folder for temporary files. If the project stands above that, a tool that looks upwards for its
    settings finds the project's, so nothing is promised (decision 0094)."""
    place = pathlib.Path(tempfile.gettempdir()).resolve()
    return "none" if any(above.samefile(pathlib.Path.cwd()) for above in (place, *place.parents)) else "best-effort"


def reported(item: dict, ran: list[dict], work: Callable[[pathlib.Path], tuple[int, bytes, list[dict]]]) -> dict:
    """The report on one run, with what it printed or why it gave nothing kept beside it. `work` does it, given that folder."""
    name = f"r{item['number']}-{item['run_key'].removeprefix('sha256:')[:16]}"
    kept = KEPT / name
    shutil.rmtree(kept, ignore_errors=True)
    kept.mkdir(parents=True)
    report = {"handle": name, "platform": this_platform(), "tools_ran": ran, "isolation": isolation(), "outputs": []}
    try:
        status, printed, outputs = work(kept)
        report.update(end="exited", exit_status=status, outputs=outputs)
    except NotRun as err:
        report["end"], printed = err.end, err.printed
    captured = kept / "captured.txt"
    captured.write_bytes(printed)
    report["captured_output"] = {"path": captured.as_posix(), "identity": identity(printed)}
    return report


def answered(runs: list[dict], here: dict[str, pathlib.Path]) -> list[dict]:
    """The report on each run of a batch, once all of them are over and their tools were measured again. A tool that has changed
    takes back every run that listed it, however that one had ended."""
    tools, reports = Tools(here), []
    for item in runs:
        ran: list[dict] = []
        reports.append(reported(item, ran, functools.partial(perform, item["run"], tools, ran)))
    changed = tools.changed()
    for place, (item, report) in enumerate(zip(runs, reports)):
        if why := "; ".join(changed[tool["name"]] for tool in item["run"]["tools"] if tool["name"] in changed):
            before = b""
            if report["end"] != "exited":  # why it had no result anyway is not lost
                why += f". Before that was known, the run had ended as {report['end']}:"
                before = pathlib.Path(report["captured_output"]["path"]).read_bytes()

            def nothing(_kept: pathlib.Path, printed: bytes = f"pinned_executor: {why}\n".encode() + before):
                raise NotRun("cancelled", "a tool was changed", printed)
            reports[place] = reported(item, report["tools_ran"], nothing)
    return reports


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("site", type=pathlib.Path)
    args = parser.parse_args()
    try:
        here = site_tools(args.site)
    except (OSError, host.Refused) as err:
        print(f"pinned_executor: the site file cannot be used: {err}", file=sys.stderr)
        return 2
    kept = {name: os.environ[name] for name in INHERITED if name in os.environ}
    os.environ.clear()  # what a run starts inherits what is left here
    os.environ.update(kept)
    runs = host.strict_load(sys.stdin.buffer.read())["runs"]
    reports = [{"run_key": item["run_key"], "report": report} for item, report in zip(runs, answered(runs, here))]
    sys.stdout.buffer.write(json.dumps({"ended": True, "reports": reports}).encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
