"""This site's batch executor for a kernel's `run` command (decision 0034). Part of the site, not of dodona.

    python3 .github/site/kernel_executor.py .github/site/executor.json < BATCH

A kernel starts this once per batch, in the project root, with `{"runs": [{"number", "run_key", "run"}]}` on
standard input. It sends the batch to the site's queue as one or more jobs, each run by batch_driver.py, and answers
on one line `{"ended": true, "reports": [{"run_key", "report"}]}`, one report for every run in batch order, or exits
non-zero when no job reached the queue, which the kernel reads as `unavailable` for every run of the batch. It judges
nothing; it reports what ran:

- Each run's inputs are copied into its job from the project, and only they. A file whose identity is not the one
  the run names is not sent: that run's report ends `cancelled`, which the kernel reads as an error.
- A fixed pin is reported with the digest measured. A measured version at or above the site's floor is reported
  with the site's floor key. Other version measurements keep the measured file digest. Missing measurements use
  zeros. The kernel compares these keys with the ones requested and treats a mismatch as an error. Each run is
  reported with what its own job measured.
- A report names the platform that its own job measured, never the one in the site's file (issue 544). The kernel
  compares it with the platform asked for and treats a difference as an error. A run that no job ran names the
  platform it was asked for.
- A job that did not end well, whose end marker does not list every case it was sent, whose files did not all come
  back, or that does not say where it ran, gives every run it was sent the end `cancelled`. Other jobs' reports stand.
- The run's wall limit goes to the case driver. A case that times out in a completed job is reported as
  `timed-out` with diagnostic output and without an exit status.
- What each run printed is kept under out/kernel-runs/, inside the project, where the provider reads it. Nothing else
  comes back from the queue, and nothing there holds a run to a memory limit. So a run that declares an output or sets
  that limit is not sent. It ends `unavailable`, with the reason.

Splitting a batch into jobs (issue 327). The queue stops any job at the site's `batch_timeout_seconds`, an hour at
most, and a whole model batch now needs about that long. So a batch goes out as several jobs, sent one after another,
each planned to take about `batch_target_seconds` (TARGET_SECONDS unless the site says otherwise): half the cap, so
a job whose cases take twice their estimate still ends in time.

- Estimate. A case's estimate is the seconds the site's table (`case_seconds`, a file named relative to the site
  file) holds for a case with the same program, working directory and arguments (`case_key`): what such a case took
  when last measured. A case the table does not know is estimated at UNKNOWN_CASE_SECONDS. No estimate is above the
  run's own wall limit, which the driver enforces, nor below one second.
- Packing, first-fit decreasing. Taking the cases longest first (batch order breaks ties), each goes into the first
  job it fits in without that job's estimate passing the target, or else opens a new job. A case estimated above the
  target is therefore alone in its job. Cases the table knows and cases it does not are packed apart, the known ones'
  jobs first, so that a job holds at most target / UNKNOWN_CASE_SECONDS unknown cases and nothing else beside them:
  an unknown case that is really slow is not added to a job already full of known work. Each job lists its cases in
  batch order, and together the jobs hold every case that is sent exactly once.
- Waiting. The kernel waits for this executor no longer than the larger of the longest wall limit plus a minute and
  the site's `native_batch_wait_floor_ms`, at most a day, the rule tools/project_run.py and both kernels follow.
  A job after the first is not sent unless it could end, at the queue's limit, with ANSWER_MARGIN_SECONDS to spare
  before then: its runs end `cancelled`, and the jobs that ran keep their reports rather than being lost with them.
- A job that did not reach the queue, or left nothing behind, gives its runs `cancelled` when another job did reach
  it; only when none did does the executor exit non-zero.
- Measuring. The driver records how long each case took. Those seconds, over the table's other entries, are written
  to out/kernel-runs/case-seconds.json, which has the table's own form, with a `complete` flag beside the seconds:
  true only when no run was cancelled and every run's seconds were recorded, so an exited run whose `.seconds`
  cannot be read keeps its old estimate but makes the file incomplete rather than passing that estimate off as
  measured. Copying it over the table refreshes the estimates, and is done only when `complete` is true. The table
  only decides how cases are grouped, never what a case runs or how it is judged.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import pathlib
import shutil
import sys
import tempfile
import time

ROOT = pathlib.Path.cwd()
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[2] / name) for name in ("tools", "conformance/provider")]
import host  # noqa: E402
from pinned_executor import input_bytes  # noqa: E402

KEPT = pathlib.Path("out") / "kernel-runs"
MEASURED = KEPT / "case-seconds.json"
# Half the queue's hour, so that a job whose cases run twice as long as estimated still ends inside it.
TARGET_SECONDS = 1800
# A case the table does not know: a new one, or one whose arguments changed. At 60 s a job holds at most 30 of them,
# and no known case beside them (see plan()).
# In the last complete batch (main run 49986486334: 221 cases, median 1 s, mean 15 s, slowest 699 s), the 30 slowest
# cases together took 3116 s, JVM start included: even if all of them fell into one job, unknown to the table, it
# would end inside the queue's 3600 s. A larger default buys little more safety (the 15 slowest took 2853 s) for
# twice the jobs, each of which may wait behind other projects' work in the shared queue.
UNKNOWN_CASE_SECONDS = 60
# Time to fetch a job's outputs and answer after the queue has stopped it.
ANSWER_MARGIN_SECONDS = 300
LONGEST_WAIT_MS = 86_400_000


def identity(path: pathlib.Path) -> str | None:
    try:
        return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def beyond_the_queue(run: dict) -> str | None:
    """Why a run cannot go to the queue, which would pass over what it asks for without a word, or None."""
    if run.get("outputs"):
        return f"the run declares {', '.join(output['path'] for output in run['outputs'])}, and only what a run prints comes back from the queue"
    if "memory_bytes" in (run.get("limits") or {}):
        return "the run sets a memory limit, which nothing at the queue holds it to"
    return None


def argv_of(run: dict, where: dict) -> list[str] | None:
    """The command line on the executor's machine: the program and every ${tool:...} file mapped to this site's files."""
    try:
        argv = [where[f"{run['program']['tool']}/{run['program']['path']}"]]
        argv += [host.TOOL_FILE.sub(lambda m: where[f"{m.group(1)}/{m.group(2)}"], arg) for arg in run.get("args", [])]
    except (KeyError, TypeError):
        return None
    return argv


def tools_ran(run: dict, pinned: dict, measured: dict, versions: dict) -> list[dict]:
    """Report measured digests and verified site floor keys."""
    unmeasured, mismatched = host.tool_faults(pinned, measured, versions)
    ran = []
    for tool in run.get("tools", []):
        name = tool.get("name")
        pin = pinned.get(name)
        seen = measured.get(pin["file"]) if pin else None
        if pin is not None and pin.get("floor") and name not in unmeasured and name not in mismatched:
            seen = host.floor_digest(pin)
        ran.append({"name": name, "digest": "sha256:" + (seen or "0" * 64)})
    return ran


def case_key(run: dict) -> str:
    """What names a case in the table of seconds: its program, working directory and arguments, as the run describes
    them (before this site's files are put in), so that the key does not change when its inputs do."""
    # A JSON list, not a space join: ["a b"] and ["a", "b"] are different cases and must not share a key (issue 327).
    return json.dumps([f"{run['program']['tool']}/{run['program']['path']}", run.get("cwd", "."), *run.get("args", [])])


def known_seconds(site: dict, site_file: pathlib.Path) -> dict[str, float]:
    """The site's table of seconds by case key; empty, so that every case is unknown, when there is none to read."""
    if "case_seconds" not in site:
        return {}
    try:
        table = json.loads((site_file.parent / site["case_seconds"]).read_text(encoding="utf-8"))["seconds"]
    except (OSError, ValueError, KeyError, TypeError) as err:
        print(f"the table of case seconds could not be read ({err}); every case is estimated as unknown", file=sys.stderr)
        return {}
    return {key: value for key, value in table.items()
            if isinstance(key, str) and type(value) in (int, float) and math.isfinite(value) and value >= 0}


def estimate(run: dict, table: dict[str, float]) -> float:
    seconds = table.get(case_key(run), UNKNOWN_CASE_SECONDS)
    limits = run.get("limits")
    wall = limits.get("wall_ms") if isinstance(limits, dict) else None
    if type(wall) is int and wall >= 0:
        seconds = min(seconds, wall / 1000)
    return max(seconds, 1)


def pack(estimates: list[float], target: float) -> list[list[int]]:
    """First-fit decreasing: the indices of the cases in each job, in batch order, jobs in the order they opened."""
    jobs: list[list[int]] = []
    totals: list[float] = []
    for index in sorted(range(len(estimates)), key=lambda i: (-estimates[i], i)):
        for job, total in enumerate(totals):
            if total + estimates[index] <= target:
                jobs[job].append(index)
                totals[job] += estimates[index]
                break
        else:
            jobs.append([index])
            totals.append(estimates[index])
    return [sorted(job) for job in jobs]


def plan(estimates: list[float], known: list[bool], target: float) -> list[list[int]]:
    """The jobs to send: the cases the table knows packed together, then those it does not packed apart from them."""
    jobs = []
    for side in (True, False):
        indices = [index for index, is_known in enumerate(known) if is_known is side]
        jobs += [[indices[i] for i in job] for job in pack([estimates[index] for index in indices], target)]
    return jobs


def wait_seconds(runs: list[dict], site: dict) -> float:
    """How long the kernel waits for this executor, by the rule of tools/project_run.py and both kernels."""
    walls = [item["run"].get("limits", {}).get("wall_ms") if isinstance(item["run"].get("limits"), dict) else None
             for item in runs]
    if not all(type(wall) is int for wall in walls):
        return LONGEST_WAIT_MS / 1000
    floor = site.get("native_batch_wait_floor_ms", 0)
    return min(max(max(walls, default=0) + 60_000, floor), LONGEST_WAIT_MS) / 1000


MEASURED_ABOUT = ("Seconds each model case took, by program, working directory and arguments, as the site's batch "
                  "driver measured them (JVM start included), used by kernel_executor.py only to group cases into "
                  "queue jobs. Refreshed by copying out/kernel-runs/case-seconds.json from a complete model run, "
                  "and only when that file's complete is true.")


def seconds_recorded(path: pathlib.Path) -> int | None:
    """The whole seconds, rounded up, the driver recorded for a case; None when it recorded nothing readable."""
    try:
        seconds = float(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None
    return math.ceil(seconds) if math.isfinite(seconds) and seconds >= 0 else None


def main() -> int:
    started = time.monotonic()
    site_file = pathlib.Path(sys.argv[1])
    site = json.loads(site_file.read_text(encoding="utf-8"))
    batch = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    where = site["tool_files"]
    _, pinned = host.lock_tools()
    work = pathlib.Path(tempfile.mkdtemp(prefix="dodona-batch-"))
    staged = work / "staged"
    staged.mkdir()
    table = known_seconds(site, site_file)
    cases, estimates, known, ended, names = [], [], [], {}, {}
    for item in batch["runs"]:
        run, key = item["run"], item["run_key"]
        name = f"runs/r{item['number']}-{key.removeprefix('sha256:')[:16]}"  # in a folder, as the job's outputs are read
        names[key] = name
        if beyond_the_queue(run):
            ended[key] = "unavailable"
            continue
        argv = argv_of(run, where)
        inputs_ok = argv is not None
        for each in run.get("inputs", []) if inputs_ok else []:
            data = input_bytes(ROOT, each)
            if data is None:
                inputs_ok = False  # not the file the run names: it is not sent
                break
            target = staged / name / each["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        if not inputs_ok:
            ended[key] = "cancelled"
            continue
        case = {"name": name, "cwd": (pathlib.PurePosixPath(name) / run.get("cwd", ".")).as_posix(), "argv": argv}
        limits = run.get("limits")
        if isinstance(limits, dict) and "wall_ms" in limits:
            case["wall_ms"] = limits["wall_ms"]
        cases.append(case)
        estimates.append(estimate(run, table))
        known.append(case_key(run) in table)
    chunks = plan(estimates, known, site.get("batch_target_seconds", TARGET_SECONDS))
    longest = wait_seconds(batch["runs"], site)
    queue_limit = site.get("batch_timeout_seconds", 3600)
    jobs, reached = {}, False
    for number, chunk in enumerate(chunks):
        sent = [cases[index] for index in chunk]
        if number and time.monotonic() - started + queue_limit + ANSWER_MARGIN_SECONDS > longest:
            print(f"job {number + 1} of {len(chunks)} not sent: it could not end before the kernel stops waiting; "
                  f"its {len(sent)} runs end cancelled", file=sys.stderr)
            continue
        bundle = work / f"job-{number + 1}" / "bundle"  # each job's fetched outputs land beside its own bundle
        bundle.mkdir(parents=True)
        for case in sent:
            if (staged / case["name"]).exists():
                (bundle / case["name"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(staged / case["name"], bundle / case["name"])
        print(f"job {number + 1} of {len(chunks)}: {len(sent)} runs, estimated at "
              f"{sum(estimates[index] for index in chunk):.0f} s", file=sys.stderr)
        with contextlib.redirect_stdout(sys.stderr):  # standard output carries the answer and nothing else
            job = host.send_job(site, bundle, sent)
        reached = reached or job["reachable"]
        for case in sent:
            jobs[case["name"]] = job
    if chunks and not reached:
        print("the queue could not be reached; nothing ran", file=sys.stderr)
        return 1
    kept = ROOT / KEPT
    kept.mkdir(parents=True, exist_ok=True)
    took = dict(table)
    complete = True
    reports = []
    for item in batch["runs"]:
        key, name, run = item["run_key"], names[item["run_key"]], item["run"]
        job = jobs.get(name) or {"complete": False, "fetched": None, "platform": None, "measured": {}, "versions": {}}
        # Both by the site's tool file names (java/bin/java), as the pins name them.
        report = {"handle": name, "platform": job["platform"] or host.PLATFORM, "tools_ran": tools_ran(run, pinned, job["measured"], job["versions"]),
                  "isolation": "best-effort", "outputs": []}
        printed = job["fetched"] / f"{name}.txt" if job.get("fetched") else None
        status = job["fetched"] / f"{name}.exit" if job.get("fetched") else None
        captured = kept / f"{pathlib.PurePosixPath(name).name}.txt"
        report["end"] = ended.get(key, "cancelled")
        if key not in ended and job["complete"] and printed and printed.is_file() and status.is_file():
            outcome = status.read_text(encoding="ascii").strip()
            if outcome == "timed-out":
                report["end"] = "timed-out"
            elif outcome.removeprefix("-").isdigit():
                report.update(end="exited", exit_status=int(outcome))
        if report["end"] in ("cancelled", "unavailable"):
            complete = False
            why = beyond_the_queue(run)
            captured.write_bytes(f"kernel_executor: {why}\n".encode() if why else b"")
        else:
            shutil.copyfile(printed, captured)
            seconds = seconds_recorded(job["fetched"] / f"{name}.seconds")
            if seconds is None:
                complete = False  # the old estimate stays, but is not passed off as measured
            else:
                took[case_key(run)] = seconds
        report["captured_output"] = {"path": captured.relative_to(ROOT).as_posix(), "identity": identity(captured)}
        reports.append({"run_key": key, "report": report})
    (ROOT / MEASURED).write_text(json.dumps({"about": MEASURED_ABOUT, "complete": complete,
                                             "seconds": dict(sorted(took.items()))}, indent=1) + "\n",
                                 encoding="utf-8")
    sys.stdout.buffer.write(json.dumps({"ended": True, "reports": reports}).encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
