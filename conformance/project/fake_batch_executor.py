"""An executor that answers batches as a run case scripts it, for the project run cases (decision 0034).

    python conformance/project/fake_batch_executor.py SCRIPT.json RECORD.jsonl

Reads `{"runs": [{"number", "run_key", "run"}]}` on standard input, appends what it was sent to RECORD.jsonl
(one line per batch), and answers `{"ended": true, "reports": [{"run_key", "report"}]}`, each report saying the run
exited on the run's platform with the run's tools. SCRIPT.json's `mode` breaks that in one way: `not-ended`,
`exit-1`, `missing-report`, `extra-report`, `repeated-report`, `unavailable`, `crlf`, `wrong-platform`, `exit-status-1`
(every run exited with status 1), `exit-by-input` (a run reading m/c.txt exited with 1), `exit-status-text` (the
exit status of every run is the text "3"), `timed-out-end`,
`cancelled-end`, `limit-exceeded-end`, `unknown-end` (an end the protocol does not have),
`slow` (answers after six seconds), `wrong-arch` (the run's OS on another architecture), `fraction` (a report holding
1.5), `ended-one` (`ended` is 1, not true), `repeated-key` (`ended` given twice), `no-line-feed`, `tools-ran-empty`, `tools-ran-null-name`, `tools-ran-other-digest`, `non-object-report`, `bom`, `trailing` (a second line after the answer), `at-size-cap` and `over-size-cap` (an answer whose first line, its line feed included, is exactly 16 MiB, 16,777,216 bytes, or one byte more, padded with a field `pad` made here, never committed). An `outputs_by_input` mapping supplies the report's output list by the first matching input path. A `words_by_input` mapping gives, in the same way, what the
reports of a check's runs say as their `isolation`, by the number of the run; null leaves the field out, and a run without a word says
best-effort. It runs nothing.
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import sys


ENDS = {"unavailable": "unavailable", "timed-out-end": "timed-out", "cancelled-end": "cancelled",
        "limit-exceeded-end": "limit-exceeded", "unknown-end": "melted"}


def scripted_reader(script: dict) -> int:
    """The reply from an older request must never stand in for the next measurement."""
    entries = script["outputs_by_input"]["m/b.txt"][0]["entries"]
    def reply(message):
        sys.stdout.buffer.write(json.dumps(message).encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()

    reply({"type": "ready"})
    for number, line in enumerate(sys.stdin, 1):
        request = json.loads(line)
        ident = request["id"] if number > 1 else request["id"] - 1
        reply({"type": "measured", "id": ident, "entries": entries})
    return 0


def stop_before_reply(phase: str, asked: dict, directory: Path, ledger: Path) -> int:
    """Expose the receipt or acceptance boundary, then wait for the fixture to end its kernel."""
    (directory / "restart-ledger").write_bytes(ledger.read_bytes() if ledger.is_file() else b"")
    observation = {"phase": phase, "received": [item["run_key"] for item in asked["runs"]]}
    if phase == "after-acceptance":
        observation["accepted"] = observation["received"]
    marker = directory / "restart-barrier.json"
    staged = marker.with_suffix(".tmp")
    staged.write_text(json.dumps(observation), encoding="utf-8")
    staged.replace(marker)
    release = directory / "restart-release"
    deadline = time.monotonic() + 15
    while not release.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    return 0 if release.exists() else 2



def main() -> int:
    if sys.argv[1] == "--reader-with-old-id":
        with open(sys.argv[2], encoding="utf-8") as source:
            return scripted_reader(json.load(source))
    script = json.loads(open(sys.argv[1], encoding="utf-8").read())
    asked = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    with open(sys.argv[2], "a", encoding="utf-8") as record:
        if observed := script.get("observe_ledger"):
            target = Path(observed)
            lines = target.read_bytes().split(b"\n")[:-1] if target.exists() else []
            entries = [json.loads(line.split(b" ", 3)[3]) for line in lines]
            recorded = dict(asked, observed_assignments=[entry["body"] for entry in entries if entry["kind"] == "sample-assignment"])
        else:
            recorded = asked
        record.write(json.dumps(recorded, ensure_ascii=False) + "\n")
    if script.get("restart_probe") in ("before-acceptance", "after-acceptance"):
        return stop_before_reply(script["restart_probe"], asked, Path(sys.argv[1]).parent, Path(script["run_ledger"]))
    mode = script.get("mode", "")
    if "modes" in script:  # a mode for each batch in turn, then none
        with open(sys.argv[2], encoding="utf-8") as record:
            mode = dict(enumerate(script["modes"], 1)).get(sum(1 for _ in record), "")
    if "works_for_batches" in script:  # the mode breaks only the batches after these
        with open(sys.argv[2], encoding="utf-8") as record:
            if sum(1 for _ in record) <= script["works_for_batches"]:
                mode = ""
    if "recover_after_batches" in script:
        with open(sys.argv[2], encoding="utf-8") as record:
            batch = sum(1 for _ in record)
        if batch > script["recover_after_batches"]:
            mode = ""
        change = script.get("changes_after_batch", {}).get(str(batch))
        if change is not None:
            Path(change["path"]).write_bytes(change["text"].encode("utf-8"))
    reports = []
    for item in asked["runs"]:
        run = item["run"]
        names = [i["path"] for i in run.get("inputs", [])]
        scripted_outputs = script.get("outputs_by_input", {})
        outputs = next((scripted_outputs[name] for name in names if name in scripted_outputs), [])
        words = next((script["words_by_input"][name] for name in names if name in script.get("words_by_input", {})), [])
        word = words[item["number"] - 1] if item["number"] <= len(words) else "best-effort"
        failing = mode == "exit-status-1" or (mode == "exit-by-input" and "m/c.txt" in names)
        report = {"end": ENDS.get(mode, "exited"), "exit_status": "3" if mode == "exit-status-text" else 1 if failing else 0,
                  "platform": {"os": "other", "arch": "x"} if mode == "wrong-platform" else
                  dict(run["platform"], arch="other-arch") if mode == "wrong-arch" else run["platform"],
                  "tools_ran": [] if mode == "tools-ran-empty" else
                  [dict(t, name=None) for t in run["tools"]] + run["tools"] if mode == "tools-ran-null-name" else
                  [dict(t, digest="sha256:" + "e" * 64) for t in run["tools"]] if mode == "tools-ran-other-digest" else run["tools"], "outputs": outputs}
        if word is not None:
            report["isolation"] = word
        if "captured_output" in script:
            report["captured_output"] = script["captured_output"]
        reports.append({"run_key": item["run_key"], "report": report})
    if mode == "missing-report" and reports:
        reports.pop(0)
    if mode == "extra-report":
        reports.append({"run_key": "sha256:" + "0" * 64, "report": reports[0]["report"] if reports else {}})
    if mode == "repeated-report" and reports:
        reports.append(reports[0])
    if mode == "non-object-report" and reports:
        reports[0] = {"run_key": reports[0]["run_key"], "report": "exited"}
    if mode == "fraction" and reports:
        reports[0]["report"]["duration_s"] = 1.5
    answer = {"ended": 1 if mode == "ended-one" else mode != "not-ended", "reports": reports}
    if mode == "slow":
        time.sleep(6)  # longer than a host that ignores wall_ms might wait
    line = json.dumps(answer).encode("utf-8")
    if mode in ("at-size-cap", "over-size-cap"):
        # The line feed counts: the line is 16,777,216 bytes in all, or one more (issue 211).
        answer["pad"] = ""
        answer["pad"] = "p" * ((16 << 20) + (mode == "over-size-cap") - 1 - len(json.dumps(answer).encode("utf-8")))
        line = json.dumps(answer).encode("utf-8")
    if mode == "repeated-key":
        line = b'{"ended": false, ' + line[1:]  # "ended" twice: a strict reader refuses the answer
    if mode == "bom":
        line = b"\xef\xbb\xbf" + line
    end = b"" if mode == "no-line-feed" else b"\r\n" if mode == "crlf" else b"\n"
    sys.stdout.buffer.write(line + end + (b"anything after the first line\n" if mode == "trailing" else b""))
    sys.stdout.buffer.flush()
    return 1 if mode == "exit-1" else 0


if __name__ == "__main__":
    sys.exit(main())
