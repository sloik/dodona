"""The site of the kit's planted verifier: an executor that runs the planted ruler, and a second host. Part of the
conformance kit; `answer-cases.json` names the ways each misbehaves.

    python planted_site.py executor MODE     a batch on standard input, as a project run gives it to a site's executor
    python planted_site.py host MODE         a host's `check` command, answered by the reference host

Executor modes: `runs`; `is-unavailable`, `cancels` and `times-out`, which end every run that way; `runs-another-tool`, which
reports another digest; `says-nothing`, which prints no answer; `loses-the-output`, which names bytes that are not there;
`keeps-the-output-elsewhere`, which names them by a path no host reads; `ends-its-caller`, so that no report comes back.
Host modes: `agrees`; `turns-verdicts`, which answers `passed` for `failed` and the reverse; `stops-on-unlisted`, which
ends when the kit tries other bytes in an unlisted file; `stops`, which exits with an
error; `confirms-no-teardown`, which could not confirm that the provider was ended; `shows-no-reach`, which leaves out
how far a result looked, as a kernel from before decision 0080 does; `shows-another-reach`, which says it did not finish.
"""
import hashlib
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
RULER = HERE / "planted_ruler.py"
HOST = HERE.parents[1] / "tools" / "host.py"
ENDS = {"is-unavailable": "unavailable", "cancels": "cancelled", "times-out": "timed-out"}


def identity(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def one_run(item: dict, mode: str) -> dict:
    run, root = item["run"], pathlib.Path.cwd()
    measured = identity(b"another tool" if mode == "runs-another-tool" else RULER.read_bytes())
    others = [tool for tool in run["tools"] if tool["name"] != "ruler"]  # what a run lists beside the ruler, which reads none of it
    report = {"handle": f"r{item['number']}", "platform": run["platform"], "tools_ran": [{"name": "ruler", "digest": measured}, *others],
              "isolation": "none", "outputs": []}
    said = b""
    if mode in ENDS:
        report["end"] = ENDS[mode]
    else:
        with tempfile.TemporaryDirectory(prefix="dodona-planted-run-") as work:
            for each in run["inputs"]:
                data = (root / each["path"]).read_bytes()
                assert identity(data) == each["identity"], each["path"]
                pathlib.Path(work, each["path"]).write_bytes(data)
            done = subprocess.run([sys.executable, str(RULER), *run["args"]], cwd=work, capture_output=True, timeout=60)
        said = done.stdout
        report.update(end="exited", exit_status=done.returncode)
    kept = root / "out" / f"{item['run_key'][7:23]}.txt"
    kept.parent.mkdir(exist_ok=True)
    kept.write_bytes(said)
    report["captured_output"] = {"path": kept.as_posix() if mode == "keeps-the-output-elsewhere" else kept.relative_to(root).as_posix(),
                                 "identity": identity(b"lost" if mode == "loses-the-output" else said)}
    return {"run_key": item["run_key"], "report": report}


def executor(mode: str) -> int:
    batch = json.loads(sys.stdin.buffer.read())
    if mode == "ends-its-caller":
        os.kill(os.getppid(), signal.SIGTERM)
        return 1
    if mode != "says-nothing":
        print(json.dumps({"ended": True, "reports": [one_run(item, mode) for item in batch["runs"]]}))
    return 0


def second_host(mode: str) -> int:
    if mode == "stops" or mode == "stops-on-unlisted" and not pathlib.Path("wide.txt").read_bytes().isascii():
        return 1
    done = subprocess.run([sys.executable, str(HOST), "check"], input=sys.stdin.buffer.read(), stdout=subprocess.PIPE)
    answer = json.loads(done.stdout)
    if mode == "turns-verdicts":
        answer["verdict"] = {"passed": "failed", "failed": "passed"}.get(answer.get("verdict"), answer.get("verdict"))
    if mode == "confirms-no-teardown":
        answer = {"outcome": "verdict", "verdict": "error", "reason": "teardown"}
    if mode == "shows-no-reach":
        answer.pop("reach", None)
    if mode == "shows-another-reach" and "reach" in answer:
        answer["reach"] = {"finished": False, "stated": {}}
    print(json.dumps(answer))
    return done.returncode


if __name__ == "__main__":
    sys.exit({"executor": executor, "host": second_host}[sys.argv[1]](sys.argv[2]))
