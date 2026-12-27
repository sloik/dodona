"""An executor that runs nothing. Part of the conformance kit.

    python fake_executor.py

A host gives it one run on standard input as {"number": N, "run_key": K, "run": <run description>}
and reads one report from standard output. How the run ends is taken from DODONA_EXECUTOR_END:

- `exited`: a report as protocol/messages.schema.json describes it, for the platform and tools
  the run described, exit status 0, and a captured output that is a real file in the project;
- `wrong-captured-digest`, `missing-captured-file`: an exited report whose captured bytes do not match or are absent;
- `other-platform`, `other-tool`: the same, but on another platform, or with another tool digest;
- `report-with-a-fraction`: an exited report whose exit status is written `0.0`, which strict reading refuses;
- `fails`: exits with status 1 and prints nothing; `silent`: exits 0 and prints nothing;
- `exits-1-with-report`: prints a complete exited report and then exits with status 1, so the status alone
  must end the check;
- `leaves-a-child`: starts a process that waits up to ten minutes (the provider fixture's cooperative waiter, which
  answers the judge's probe and stop files), writes its id to DODONA_TEST_PIDFILE, then reports an exited
  run and exits; the host must end every process of the executor's process group or job when it returns;
- `slow`: as `exited`, but only after twelve seconds: longer than the host's own deadline plus the run's
  `wall_ms` in the case that uses it, so a host that waits less than `wall_ms` plus two seconds misses the
  report (the full 60-second margin is not judged: it would cost a minute on every run of the kit);
- `tools-ran-with-a-number`, `tools-ran-null`: an exited report whose `tools_ran` holds a number beside the
  run's tools, or is null;
- `report-near-line-limit`, `report-at-line-limit`, `report-over-line-limit`: exited reports
  whose enclosing provider frames are just below, exactly at, or one byte over the line limit;
- `report-at-size-cap`, `report-over-size-cap`: an exited report whose line, its line feed included, is exactly
  16 MiB (16,777,216 bytes) long, or one byte longer: the most of an executor's output a host reads (the padding is
  made here, never committed);
- `report-crlf`, `report-after-blank-line`: an exited report ended by a carriage return and line feed, or
  after an empty line, which strict reading refuses;
- anything else: a complete report with that `end`, which the host must treat as a run that did not finish.

Whatever the ending, it runs only in the project's root: started anywhere else, it exits with status 3 and
prints nothing, so a host that starts it elsewhere ends every check in error.

It appends what it was given to DODONA_EXECUTOR_RECORD, so the judge can count the runs that were
really started and the keys they were started under, without taking the host's word, and then the
report it printed, so the judge can compare it with what the host passed back to the provider.
"""
import hashlib
import json
import os
import sys

END = os.environ.get("DODONA_EXECUTOR_END", "exited")
asked = json.loads(sys.stdin.buffer.read().decode("utf-8"))
with open(os.environ["DODONA_EXECUTOR_RECORD"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"number": asked.get("number"), "run_key": asked.get("run_key"), "run": asked.get("run")}) + "\n")
try:
    in_root = os.path.samefile(os.curdir, os.environ["DODONA_EXECUTOR_ROOT"])
except OSError:
    in_root = False
if not in_root:
    sys.exit(3)
if END == "fails":
    sys.exit(1)
if END == "silent":
    sys.exit(0)
run = asked.get("run") or {}
if True:
    # Every report is complete, whatever its end, so a run that did not exit differs from one that did
    # in its end alone, and each rule is judged on its own.
    captured = os.path.join(os.environ["DODONA_EXECUTOR_ROOT"], "captured.txt")
    if END == "large-captured-output":
        with open(captured, "r+b") as output:
            output.seek(64 * 1024 * 1024)
            output.write(b"!")
    with open(captured, "rb") as f:
        identity = "sha256:" + hashlib.file_digest(f, "sha256").hexdigest()
    tools = [dict(t) for t in run.get("tools", [])]
    if END == "other-tool" and tools:
        tools[0]["digest"] = "sha256:" + "d" * 64
    platform = {"os": "macos", "arch": "x86_64"} if END == "other-platform" else run.get("platform")
    report = {"handle": "h", "end": END if END not in ("other-platform", "other-tool", "report-with-a-fraction", "exits-1-with-report", "leaves-a-child", "slow", "report-crlf", "report-after-blank-line", "tools-ran-with-a-number", "tools-ran-null") else "exited", "exit_status": 0, "platform": platform, "isolation": "best-effort", "outputs": [],
              "tools_ran": tools, "captured_output": {"path": "captured.txt", "identity": identity}}
if END == "leaves-a-child":
    import subprocess
    # The kit's one cooperative waiter (importing the provider only defines it), for up to 600 s as before, with the
    # same closed streams, answering the judge's probe and stop files.
    from misbehaving_provider import POLL
    child = subprocess.Popen([sys.executable, "-c", POLL + "wait(6000)\n"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(os.environ["DODONA_TEST_PIDFILE"], "a", encoding="utf-8") as f:
        f.write(f"{child.pid}\n")
if END == "tools-ran-with-a-number":
    report["tools_ran"] = report["tools_ran"] + [5]
if END == "tools-ran-null":
    report["tools_ran"] = None
if END == "large-captured-output":
    report["end"] = "exited"
    report["captured_output"]["name"] = "complete output"
if END == "capture-extra-field":
    report["end"] = "exited"
    report["captured_output"]["unknown"] = True
if END == "capture-invalid-name":
    report["end"] = "exited"
    report["captured_output"]["name"] = ""
if END == "wrong-captured-digest":
    report["end"] = "exited"
    report["captured_output"]["identity"] = "sha256:" + "0" * 64
if END == "missing-captured-file":
    report["end"] = "exited"
    report["captured_output"]["path"] = "absent-capture.txt"
if END in ("report-near-line-limit", "report-at-line-limit", "report-over-line-limit"):
    report["end"] = "exited"
    report["handle"] = ""
    # These cases request one run at the fixture's default deadline. Size the complete
    # request, with the same compact UTF-8 framing but without its line feed.
    frame = {"type": "request", "id": "2", "deadline_ms": 20000, "capability": "obligation.check",
             "body": {"op": "run.result", "check": "1", "run": 1, "report": report}}
    adjustment = {"report-near-line-limit": -1, "report-at-line-limit": 0, "report-over-line-limit": 1}
    padding = (1 << 20) + adjustment[END] - len(json.dumps(frame, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    report["handle"] = "é" * (padding // 2) + "h" * (padding % 2)
    text = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
elif END in ("report-at-size-cap", "report-over-size-cap"):
    report["end"] = "exited"
    report["handle"] = ""
    # The line feed counts: the line is 16,777,216 bytes in all, or one more.
    padding = (16 << 20) + (END == "report-over-size-cap") - 1 - len(json.dumps(report).encode("utf-8"))
    report["handle"] = "h" * padding
    text = json.dumps(report)
else:
    text = json.dumps(report)
if END == "report-with-a-fraction":
    text = text.replace('"exit_status": 0', '"exit_status": 0.0')  # read strictly, a report like this is no report
with open(os.environ["DODONA_EXECUTOR_RECORD"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"printed": json.loads(text.replace('"exit_status": 0.0', '"exit_status": 0'))}) + "\n")
if END == "slow":
    import time
    time.sleep(12)
ending = b"\r\n" if END == "report-crlf" else b"\n"
sys.stdout.buffer.write((b"\n" if END == "report-after-blank-line" else b"") + text.encode("utf-8") + ending)
if END == "exits-1-with-report":
    sys.stdout.buffer.flush()
    sys.exit(1)
