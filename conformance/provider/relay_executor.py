"""Stands between a host's `check` command and a site's executor, and records what became of each run. Part of the provider kit
(decision 0072, part 3).

    python relay_executor.py RECORD -- EXECUTOR...

A `check` gives its executor one run, and a site's executor takes a batch, as a project run gives it (tools/project_run.py).
So the run is passed on as a batch of one, and the one report comes back. Two JSON lines are added to RECORD: one when the
run is asked for, with the identity of its description, and one when the report is there. The second gives the tools
that ran and, in `trouble`, why the run
shows nothing about the provider, if there is a reason. A host ends a check in `error` on its own when a report does not
keep its rules, so those rules are asked here too, with the reference host's code. Without this a machine that could not
run the tool would read as a verdict of `error`, and a fixture that expects one would agree. No host asks whether each
declared file came back, or holds the bytes its report says, so that is asked here: a sound provider without its file would
be the one told as wrong.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
import canonical  # noqa: E402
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


def left_out(run: dict, files: list) -> str | None:
    """A file that the run declared as needed and that cannot be among those that came back, or None.

    A report says where a file is kept, and no rule says how that is named. Where a name ends like a declared one, the files
    are told apart by it. An executor that names them otherwise can only have its files counted."""
    declared = {output["path"]: output.get("optional") is True for output in run["outputs"] if output.get("directory") is not True}
    told = {path for path in declared if any(f"/{each['path']}".endswith(f"/{path}") for each in files)}
    if not told and len(files) >= len(declared):
        return None
    return next((path for path, optional in declared.items() if not optional and path not in told), None)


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
        for each in report["outputs"]:
            host.check_captured_output({"captured_output": each}, pathlib.Path.cwd())  # the same rules: a plain file of these bytes
        if len({each["path"] for each in report["outputs"]}) < len(report["outputs"]):
            return "the report names one file twice"
        if missing := left_out(run, report["outputs"]):
            return f"{missing}, which the run declared, did not come back"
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


def runs(lines: list[str]) -> list[tuple[str, str | None]]:
    """The description and any trouble with each run, in order. A run with no second line ended before its report."""
    found: list[tuple[str, str | None]] = []
    for each in map(json.loads, lines):
        if "asked" in each:
            found.append((each["description"], "it was ended before its executor reported"))
        else:
            found[-1] = found[-1][0], each["trouble"]
    return found


def tools_used(lines: list[str]) -> set[str]:
    """The names of the tools that the runs in RECORD used, of those that show something."""
    return {tool["name"] for each in map(json.loads, lines) for tool in each.get("tools_ran", [])}


def add(record: str, line: dict) -> None:
    with open(record, "ab") as kept:
        kept.write(json.dumps(line).encode("utf-8") + b"\n")


def main() -> int:
    record, _, *executor = sys.argv[1:]
    item = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    add(record, {"asked": item["number"], "description": canonical.identity(item["run"])})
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
