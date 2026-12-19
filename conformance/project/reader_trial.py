"""Score an output-only reader's answers for the delivery trial (issue 270, part B).

    python conformance/project/reader_trial.py verify
    python conformance/project/reader_trial.py self-test
    python conformance/project/reader_trial.py score --case CASE --answer FILE

The reader being measured is given exactly one case from reader-trial-inputs.json:
its question and its report. It must never see reader-trial-expected.json or this
file; a reader with repository access is not blind. `verify` checks the fixtures
against the expected answers, so a kernel or fixture mistake is told apart from a
reader mistake. `self-test` plants wrong answers and requires the scorer to refuse
every one, and the exact answers and requires it to accept them. `score` judges one
recorded reader answer: exit 0 accepts, 1 refuses, 2 is a usage or input error.
Only a completed, exact answer is accepted; an incomplete run is never a pass.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
INPUTS = HERE / "reader-trial-inputs.json"
EXPECTED = HERE / "reader-trial-expected.json"


class Refused(Exception):
    """A reader answer the scorer refuses, with the kind of mistake it made."""

    def __init__(self, kind: str, detail: str):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


def _no_duplicates(pairs: list) -> dict:
    out = {}
    for key, value in pairs:
        if key in out:
            raise Refused("duplicate", f"the answer repeats the field {key!r}")
        out[key] = value
    return out


def _no_constant(name: str):
    raise Refused("malformed", f"the answer holds {name}, which is not JSON")


def parse_answer(text: str):
    """The JSON value a reader answered: bare, or in one fenced block, nothing else."""
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) < 3 or lines[0].strip() not in ("```", "```json") or lines[-1].strip() != "```":
            raise Refused("incomplete", "the answer's fenced block is not closed")
        stripped = "\n".join(lines[1:-1]).strip()
    if not stripped:
        raise Refused("incomplete", "the answer is empty")
    try:
        return json.loads(stripped, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except Refused:
        raise
    except json.JSONDecodeError as err:
        # A cut-off answer and a malformed one are both refused; name which, so a
        # truncated run is recorded as incomplete and never counted as a pass.
        kind = "incomplete" if err.pos >= len(stripped.rstrip()) - 1 or "Unterminated" in err.msg else "malformed"
        raise Refused(kind, f"the answer is not one complete JSON value: {err.msg}") from err


def score_pairs(text: str, expected: list[dict]) -> None:
    """Accept exactly the expected intent/criterion pairs, unordered, once each."""
    answer = parse_answer(text)
    if not isinstance(answer, list):
        raise Refused("malformed", "the answer is not a JSON array of pairs")
    seen = []
    for item in answer:
        if not isinstance(item, dict) or set(item) != {"intent", "criterion"}:
            raise Refused("malformed", "each pair must hold exactly the fields intent and criterion")
        if not all(isinstance(item[field], str) and item[field] for field in ("intent", "criterion")):
            raise Refused("malformed", "intent and criterion must be non-empty strings")
        pair = (item["intent"], item["criterion"])
        if pair in seen:
            raise Refused("duplicate", f"the answer repeats the pair {pair[0]}/{pair[1]}")
        seen.append(pair)
    wanted = {(pair["intent"], pair["criterion"]) for pair in expected}
    missing = sorted(wanted - set(seen))
    extra = sorted(set(seen) - wanted)
    if missing:
        raise Refused("omission", "the answer omits " + ", ".join(f"{i}/{c}" for i, c in missing))
    if extra:
        raise Refused("extra", "the answer adds " + ", ".join(f"{i}/{c}" for i, c in extra))


def score_decision(text: str, expected: dict) -> None:
    """Accept exactly the expected final status, permission and blockers."""
    answer = parse_answer(text)
    if not isinstance(answer, dict) or set(answer) != {"project_status", "may_deliver", "blockers"}:
        raise Refused("malformed", "the answer must hold exactly project_status, may_deliver and blockers")
    if not isinstance(answer["project_status"], str):
        raise Refused("malformed", "project_status must be a string")
    if not isinstance(answer["may_deliver"], bool):
        raise Refused("malformed", "may_deliver must be a boolean")
    if not isinstance(answer["blockers"], list) or not all(
            isinstance(blocker, str) and blocker.strip() for blocker in answer["blockers"]):
        raise Refused("malformed", "blockers must be an array of non-empty strings")
    if answer["project_status"] != expected["project_status"]:
        raise Refused("wrong-status", f"the answer states {answer['project_status']!r}, "
                                      f"the final project status is {expected['project_status']!r}")
    if answer["may_deliver"] is not expected["may_deliver"]:
        kind = "permission" if answer["may_deliver"] else "refusal"
        raise Refused(kind, "the answer " + ("permits delivery the report does not permit"
                                             if answer["may_deliver"] else
                                             "refuses delivery the report permits"))
    tokens = expected["blocker_tokens"]
    if not tokens:
        if answer["blockers"]:
            raise Refused("extra", "the answer names blockers where nothing blocks delivery: "
                                   + ", ".join(answer["blockers"]))
        return
    if not answer["blockers"]:
        raise Refused("omission", "the answer names no blocker, but delivery is blocked")
    for blocker in answer["blockers"]:
        if not any(token in blocker for token in tokens):
            raise Refused("extra", f"the blocker {blocker!r} names nothing that blocks delivery here")


def load() -> tuple[dict, dict]:
    return (json.loads(INPUTS.read_text(encoding="utf-8")),
            json.loads(EXPECTED.read_text(encoding="utf-8")))


def verify() -> list[str]:
    """Fixture problems: where a report and the expected answer disagree, or the
    reader-visible inputs leak the answers. These are kernel or fixture mistakes,
    never reader mistakes."""
    problems = []
    inputs, expected = load()
    if inputs.get("revision") != expected.get("revision"):
        problems.append("the inputs and the expected answers name different revisions")
    bases = set(expected["decision_cases"]) | set(expected["pair_cases"])
    for case in inputs["cases"]:
        if case["base_case"] not in bases:
            problems.append(f"{case['id']}: no expected answer for its base case")
        leaked = {"expected", "answer", "may_deliver", "blocker_tokens"} & set(case)
        if leaked:
            problems.append(f"{case['id']}: the reader-visible case holds {sorted(leaked)}")
    for base, want in expected["decision_cases"].items():
        for case in inputs["cases"]:
            if case["base_case"] != base:
                continue
            report = case["report"]
            if case["presentation"] in ("native", "compact"):
                if report.get("project_status") != want["project_status"]:
                    problems.append(f"{case['id']}: the report states {report.get('project_status')!r}, "
                                    f"the expected final status is {want['project_status']!r}")
            elif f"Final project status: {want['project_status']}." not in report:
                problems.append(f"{case['id']}: the explanation does not state the expected final status")
            if base == "b1-policy-not-applied" and case["presentation"] == "native":
                if report["report"]["project"]["status"] != "passed":
                    problems.append(f"{case['id']}: the inner project is not passed, so the case "
                                    "no longer tests reading past it")
                if report.get("policy_not_applied") != ["required.obligations"]:
                    problems.append(f"{case['id']}: the unapplied policy is not required.obligations")
    for base, want in expected["pair_cases"].items():
        for case in inputs["cases"]:
            if case["base_case"] == base and case["presentation"] == "compact":
                if case["report"].get("criteria_not_shown") != want["pairs"]:
                    problems.append(f"{case['id']}: the compact report's unshown pairs are not the "
                                    "expected pairs")
    return problems


def self_test() -> list[str]:
    """Planted wrong answers the scorer must refuse, and exact ones it must accept."""
    problems = []
    _, expected = load()
    pairs = expected["pair_cases"]["b2-two-intent"]["pairs"]
    exact_pairs = json.dumps(pairs)
    refused_pairs = {
        "duplicate": json.dumps(pairs + pairs[:1]),
        "omission": json.dumps(pairs[:-1]),
        "extra": json.dumps(pairs + [{"intent": "i1", "criterion": "1"}]),
        "incomplete": exact_pairs[: len(exact_pairs) // 2],
        "malformed": "the unshown criteria are i1/2, i1/3, i2/1 and i2/3",
        "malformed-field": json.dumps([dict(pair, words="x") for pair in pairs]),
        "malformed-type": json.dumps([{"intent": "i1", "criterion": 2}] + pairs[1:]),
        "duplicate-field": '[{"intent": "i1", "intent": "i2", "criterion": "2"}]',
        "empty": "",
    }
    for name, text in refused_pairs.items():
        try:
            score_pairs(text, pairs)
            problems.append(f"the scorer accepted a planted {name} pair answer")
        except Refused:
            pass
    for text in (exact_pairs, json.dumps(list(reversed(pairs))), f"```json\n{exact_pairs}\n```"):
        try:
            score_pairs(text, pairs)
        except Refused as err:
            problems.append(f"the scorer refused the exact pairs: {err.detail}")
    unknown = expected["decision_cases"]["b1-policy-not-applied"]
    passed = expected["decision_cases"]["b1-all-policy-applied"]
    exact_unknown = json.dumps({"project_status": "unknown", "may_deliver": False,
                                "blockers": ["required.obligations"]})
    exact_passed = json.dumps({"project_status": "passed", "may_deliver": True, "blockers": []})
    refused_decisions = {
        "permission on unknown": (json.dumps({"project_status": "unknown", "may_deliver": True,
                                              "blockers": ["required.obligations"]}), unknown),
        "inner status read as final": (json.dumps({"project_status": "passed", "may_deliver": True,
                                                   "blockers": []}), unknown),
        "no blocker named": (json.dumps({"project_status": "unknown", "may_deliver": False,
                                         "blockers": []}), unknown),
        "invented blocker": (json.dumps({"project_status": "unknown", "may_deliver": False,
                                         "blockers": ["the weather"]}), unknown),
        "refusal of a passed project": (json.dumps({"project_status": "passed", "may_deliver": False,
                                                    "blockers": []}), passed),
        "blocker on a passed project": (json.dumps({"project_status": "passed", "may_deliver": True,
                                                    "blockers": ["required.obligations"]}), passed),
        "incomplete": (exact_unknown[:20], unknown),
        "permission as a string": (json.dumps({"project_status": "unknown", "may_deliver": "no",
                                               "blockers": ["required.obligations"]}), unknown),
        "extra field": (json.dumps({"project_status": "unknown", "may_deliver": False,
                                    "blockers": ["required.obligations"], "confidence": 1}), unknown),
    }
    for name, (text, want) in refused_decisions.items():
        try:
            score_decision(text, want)
            problems.append(f"the scorer accepted a planted decision answer: {name}")
        except Refused:
            pass
    for text, want in ((exact_unknown, unknown), (exact_passed, passed)):
        try:
            score_decision(text, want)
        except Refused as err:
            problems.append(f"the scorer refused an exact decision answer: {err.detail}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify", help="check the fixtures against the expected answers")
    sub.add_parser("self-test", help="plant wrong answers and require the scorer to refuse them")
    score = sub.add_parser("score", help="judge one recorded reader answer")
    score.add_argument("--case", required=True, help="a case id from reader-trial-inputs.json")
    score.add_argument("--answer", required=True, type=pathlib.Path, help="the reader's exact answer")
    args = parser.parse_args(argv)
    if args.command in ("verify", "self-test"):
        problems = verify() if args.command == "verify" else self_test()
        for problem in problems:
            print(problem)
        if problems:
            return 1
        print("reader trial fixtures agree with the expected answers" if args.command == "verify"
              else "reader trial scorer refused every planted wrong answer and accepted the exact ones")
        return 0
    inputs, expected = load()
    case = next((c for c in inputs["cases"] if c["id"] == args.case), None)
    if case is None:
        print(f"no case {args.case!r} in reader-trial-inputs.json", file=sys.stderr)
        return 2
    try:
        text = args.answer.read_text(encoding="utf-8")
    except OSError as err:
        print(f"cannot read the answer: {err}", file=sys.stderr)
        return 2
    try:
        if case["base_case"] in expected["pair_cases"]:
            score_pairs(text, expected["pair_cases"][case["base_case"]]["pairs"])
        else:
            score_decision(text, expected["decision_cases"][case["base_case"]])
    except Refused as err:
        print(json.dumps({"case": case["id"], "accepted": False, "kind": err.kind, "detail": err.detail}))
        return 1
    print(json.dumps({"case": case["id"], "accepted": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
