"""Stands between a host's `check` command and a site's executor, and records what became of each run. Part of the provider kit
(decision 0072, part 3).

    python relay_executor.py RECORD -- EXECUTOR...

A `check` gives its executor one run, and a site's executor takes a batch, as a project run gives it (tools/project_run.py).
So the run is passed on as a batch of one, and the one report comes back. One JSON line is added to RECORD: the tools and
the platform the run asked for and what the report says of them, and in `trouble`, where there is any, why the run shows
nothing about the provider. Without this a machine that could not run the tool would read as a verdict of `error`.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys


def named(tools) -> list:
    return sorted([tool["name"], tool["digest"]] for tool in tools)


def trouble(run: dict, report) -> str | None:
    """Why the report on `run` shows nothing about the provider that described it, or None."""
    try:
        if report["end"] != "exited":
            return f"the run ended {report['end']}"
        if report["platform"] != run["platform"]:
            return "the run was on another platform than the one asked for"
        if named(report["tools_ran"]) != named(run["tools"]):
            return "other tools ran than those asked for"
        output = report["captured_output"]
        if "sha256:" + hashlib.sha256(pathlib.Path(output["path"]).read_bytes()).hexdigest() != output["identity"]:
            return "the captured output is not the bytes the report names"
    except (KeyError, TypeError):
        return "the executor's report does not have its shape"
    except OSError:
        return "the captured output could not be read"
    return None


def main() -> int:
    record, _, *executor = sys.argv[1:]
    item = json.loads(sys.stdin.buffer.read().decode("utf-8"))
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
    with open(record, "ab") as kept:
        kept.write(json.dumps({"trouble": why, "tools_ran": ran}).encode("utf-8") + b"\n")
    if report is None:
        return 1
    sys.stdout.buffer.write(json.dumps(report).encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
