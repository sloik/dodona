"""Stands between a host's `check` command and a site's executor, and records what became of each run. Part of the provider kit
(decision 0072, part 3).

    python relay_executor.py RECORD -- EXECUTOR...

A `check` gives its executor one run, and a site's executor takes a batch, as a project run gives it (tools/project_run.py).
So the run is passed on as a batch of one, and the one report comes back. Two JSON lines are added to RECORD: one when the
run is asked for, and one when the report is there. The second gives the tools that ran and, in `trouble`, why the run
shows nothing about the provider, if there is a reason. A host ends a check in `error` on its own when a report does not
keep its rules, so those rules are asked here too, with the reference host's code. Without this a machine that could not
run the tool would read as a verdict of `error`, and a fixture that expects one would agree. No host asks whether each
declared file came back, so that is asked here: without its file a sound provider would be the one told as wrong.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
import host  # noqa: E402


def named(tools) -> list:
    return sorted([tool["name"], tool["digest"]] for tool in tools)


def reason(report: dict) -> str:
    """What an executor that did not start a run left as its captured output, which can only be why."""
    if report["end"] not in ("unavailable", "cancelled"):
        return ""
    try:
        host.check_captured_output(report, pathlib.Path.cwd())
        said = pathlib.Path(report["captured_output"]["path"]).read_text(encoding="utf-8", errors="replace").strip()
    except (KeyError, OSError, host.Refused):
        return ""
    return f" ({said[:300]})" if said else ""


def trouble(run: dict, report) -> str | None:
    """Why the report on `run` shows nothing about the provider that described it, or None."""
    try:
        if report["end"] != "exited":
            return f"the run ended {report['end']}{reason(report)}"
        if report["platform"] != run["platform"]:
            return "the run was on another platform than the one asked for"
        if named(report["tools_ran"]) != named(run["tools"]):
            return "other tools ran than those asked for"
        if "captured_output" not in report:
            return "the report names no captured output"
        host.check_captured_output(report, pathlib.Path.cwd())
        if any(output.get("directory") is True for output in run["outputs"]):
            return "the run keeps a folder, and the kit gives a kernel nothing to read one with"
        # A report names a file by where it is kept, not by the name it was declared under, so they can only be counted.
        wanted = sum(output.get("optional") is not True for output in run["outputs"])
        if len(report["outputs"]) < wanted:
            return f"the report names {len(report['outputs'])} files, and {wanted} that the run declared must come back"
        host.check_output_directories(run, report, None)
        if len(json.dumps(report)) >= host.REPORT_CAP:
            return "the report is longer than a host reads"
    except (KeyError, TypeError, AttributeError):
        return "the executor's report does not have its shape"
    except host.Refused as err:
        return f"a host refuses what the report says of the output: {err}"
    except OSError:
        return "the captured output could not be read"
    return None


def troubles(lines: list[str]) -> list[str | None]:
    """What RECORD says of each run that was asked for, in order. A run with no second line was ended before its report."""
    found: list[str | None] = []
    for each in map(json.loads, lines):
        if "asked" in each:
            found.append("it was ended before its executor reported")
        else:
            found[-1] = each["trouble"]
    return found


def add(record: str, line: dict) -> None:
    with open(record, "ab") as kept:
        kept.write(json.dumps(line).encode("utf-8") + b"\n")


def main() -> int:
    record, _, *executor = sys.argv[1:]
    item = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    add(record, {"asked": item["number"]})
    report, why = None, None
    try:
        done = subprocess.run(executor, input=json.dumps({"runs": [item]}).encode("utf-8"), stdout=subprocess.PIPE)
        answer = json.loads(done.stdout.decode("utf-8"))
        found = [each["report"] for each in answer["reports"] if each["run_key"] == item["run_key"]]
        if done.returncode == 0 and answer["ended"] is True and len(found) == 1:
            report = found[0]
    except (OSError, ValueError, KeyError, TypeError) as err:
        why = f"the executor gave no report: {type(err).__name__}"
    why = why or ("the executor gave no report" if report is None else trouble(item["run"], report))
    ran = report["tools_ran"] if why is None else []
    add(record, {"trouble": why, "tools_ran": ran})
    if report is None:
        return 1
    sys.stdout.buffer.write(json.dumps(report).encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
