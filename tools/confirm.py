"""The owner confirms an intent's criteria and gates. Stage-0 helper (decision 0028).

    python tools/confirm.py --intent ID --native-request REQUEST [--as-of SECOND] [--makers FILE] --kernel CMD...
    python tools/confirm.py --intent ID --trace DIR [--check-only] [--makers FILE] --kernel CMD...
    python tools/confirm.py --intent ID [--policy-ref REF] [--ledger FILE] [--makers FILE] --kernel CMD...
    python tools/confirm.py --intent ID --native-request REQUEST --delivered-at SECOND --as-of SECOND --kernel CMD...
    python tools/confirm.py --intent ID --native-request REQUEST --observation FILE --as-of SECOND
        [--reports TRIAL_REPORT FIXTURE_REPORT] [--makers FILE] --kernel CMD...
    python tools/confirm.py --intent ID --trace DIR --observation FILE --reports REPORT REPORT [--check-only]
        [--makers FILE] --kernel CMD...

--policy-ref names the protected branch the policy is read from (origin/main
unless given). --ledger is only for trying the command out: a confirmation
counts only in records/owner.ledger.

Run by the owner of the intent, at a terminal. It shows what is about to be
confirmed, exactly as a kernel sees it, and asks for the intent's number to be
typed. Then it adds one entry to the ledger kept in the repository,
records/owner.ledger, which the owner commits like any other change.

What the entry says: the owner agrees that these criteria, with these gates
and these checks behind them, are what was meant. It names the baseline, a
hash of exactly those things, so it stops counting the moment any of them
changes. It does not say the work is done.

What it is worth: it is the owner's word, written down. Nothing vouches for
who typed it, so a kernel grades it `helper`, and it counts only while the
project's policy sets the floor for confirmations no higher than that. An
agent must not run this for the owner; it refuses to run without a terminal,
which stops accidents and nothing more.

Whose work it judges (decision 0079): an entry names, as its worker's session,
every session known to have done that work. For a confirmation that is the
work on the intent's file, for a match-check act also the work on the files
its check names, and for an observation the work on what its criterion judges.
The names come from the commits. Which line of a commit names its session is
set in records/sessions.toml. A commit without one is shown, and the command
stops until --makers FILE says who made it:

    {"COMMIT": "SESSION", "COMMIT": "unknown", "others": "unknown"}

`others` answers for every commit the file does not name. A session that made
a commit on any branch this copy of the repository holds cannot judge the work
in it, so a reviewer who made one is refused, also if it is later than the
trace. So is an entry about work that no known session did.
How many makers are not known is shown before the entry is made and printed
afterwards, for the table in records/README.md. The names are declared: a
session that nobody named is not in the list, and nothing here notices.

When an agent may run it (decision 0053, for a project its agents own): only
as one of two confirming reviewers, with --trace, naming both reviewers'
sessions and their posted reports:

    python tools/confirm.py --intent ID --trace DIR --reviewers PURPOSE_SESSION CHECKS_SESSION
        --reports PURPOSE_REPORT CHECKS_REPORT [--attempts FILE] [--makers FILE] --kernel CMD...

Then no terminal is needed, because what shows who confirmed is the two
sessions in the entry and the two reports it links, not a person at a
keyboard. The entry's actor stays the intent's owner; its session names both
reviewers, `started_by` names the intent's worker, so a kernel grades it at
most `helper`. The reports are shown in the preview and linked from the
committing change, not written into the entry: an undefined field would make
it malformed. Without a terminal and
without both reviewers, nothing is recorded.

The same two reviewers then record the intent's delivery (decision 0062), in
the same round and checkout, from the same trace, before either entry is
committed:

    python tools/confirm.py --intent ID --trace DIR --deliver --reviewers PURPOSE_SESSION CHECKS_SESSION
        --reports PURPOSE_REPORT CHECKS_REPORT [--check-only] --kernel CMD...

Its time is the trace's clock, the `as_of` the published request states, never
one an agent chooses. It refuses a trace without a clock, a confirmation the
two reviewers did not make, and one already committed at the traced commit.

The checks reviewer's judgment that a check tests its criterion is recorded as
match-check acts (decision 0073), from a file that reviewer makes after its
report is posted:

    {"intent": "ID", "pairings": [{"criterion": "1", "obligation": "NAME"}, ...]}

It lists only the pairings the posted report says test their criterion. Add
--matches FILE to the confirmation command above, and the confirmation and its
acts are written together or not at all. For an intent already confirmed:

    python tools/confirm.py --intent ID --trace DIR --matches FILE --checks-reviewer SESSION
        --checks-report REPORT [--check-only] [--makers FILE] --kernel CMD...

This tool cannot read the report: that the file says no more than the report
does is for whoever reviews the change that commits the ledger.

An observation of 0003/3, that a provider written by someone outside passes the
kit, needs --reports: the link to the trial's report, then the link to the
report of a second session that judged whether the trial's fixture is right
about its tool (decision 0072). It is refused without both. They are shown
before and after it is recorded, and linked from the committing change. This
tool cannot read them either.

In a project its agents own, the session that ran a deferred criterion's trial
records the observation (decision 0066), with no terminal:

    python tools/confirm.py --intent ID --trace DIR --observation FILE --reports REPORT REPORT
        [--check-only] [--makers FILE] --kernel CMD...

FILE holds the criterion, the session's name, and its report as the host it was
posted to gives it back:

    {"criterion": "3", "session": "NAME", "report": {"link": "LINK", "posted_at": "2026-12-25T14:30:00Z", "text": "..."}}

The observation's time is the second at which the report that is the trial was
posted. For 0003/3 that is this report. 0001/4 and 0001/5 ask for someone
outside: the second report is theirs and is the trial, the first must link it,
and FILE also holds when it was posted:

    "trial": {"link": "LINK", "posted_at": "2026-12-24T09:00:00Z"}

It refuses a session that made a commit on any branch here, or that a message up
to the traced commit names at all, a trial's report from before the delivery or after the trace's clock, and a report that does not
quote the criterion's condition word for word. FILE is the session's own word:
the tool does not ask the host for a report or its time, and knows a session
only by the name it gives. So who really ran the trial, when its report was
posted, what was edited in it since, and whether it says the condition was met,
is for whoever reviews the committing change.

A confirming review is not repeated until it gives the wanted answer (decision
0069). When a role had any other attempt, add --attempts FILE to the
confirmation command, listing every attempt, the two reviews included:

    {"intent": "ID", "attempts": [{"role": "purpose", "checks" or "pairings", "session": "NAME", "report": "LINK",
        "ended": "valid", "discarded", "control missed", "incomplete" or "unfinished", "judged": {"1": "sha256:..."}}]}

`judged` names each criterion the attempt was given, as it was written then.
The preview prints that identity as `criteria_as_written`. Whether a check is a
planted defect, and of which check, belongs to it wherever the check's name does
not say it (decision 0104); the preview shows that as `defects`. So does the kind
of each check that is not of the kind `check` (decision 0099), shown as `kinds`,
and so do the evidence links that the criterion declares not applicable.
The command refuses a second valid review for one role and an unchanged
criterion. It takes from the file how each attempt ended, and cannot tell
whether the list is complete.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import itertools
import os
import subprocess
import tarfile
import tempfile
from fnmatch import fnmatchcase
import json
import pathlib
import re
import secrets
import sys
import tomllib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import host  # noqa: E402
import policy_input  # noqa: E402
import project_status  # noqa: E402
import sessions as known  # noqa: E402
import status  # noqa: E402

ROOT = host.ROOT
OWNER_LEDGER = status.OWNER_LEDGER


def confirmation_identity() -> tuple[str, str]:
    return "owner-" + secrets.token_hex(8), "terminal-" + secrets.token_hex(4)


REVIEWER_ROLES = ("purpose", "checks")


def reviewer_problem(sessions: list[str] | None, reports: list[str] | None) -> str | None:
    """Why the confirming reviewers named on the command line cannot record an entry (decision 0053)."""
    if sessions is None and reports is None:
        return None
    if sessions is None or reports is None:
        return "--reviewers and --reports go together: two sessions and the two reports they posted"
    if not all(known.is_name(session) for session in sessions):
        return "each reviewer session must be one plain name"
    if sessions[0] == sessions[1]:
        return "the purpose and checks reviewers must be two sessions"
    if any(not report.startswith("https://") or any(ch.isspace() for ch in report) for report in reports):
        return "each report must be a link to where it was posted"
    if reports[0] == reports[1]:
        return "each reviewer posts its own report"
    return None


def matches_arguments_problem(args) -> str | None:
    """Why the command line cannot record match-check acts (decision 0073)."""
    alone = (args.checks_reviewer, args.checks_report)
    if args.matches is None:
        return "--checks-reviewer and --checks-report go with --matches" if any(part is not None for part in alone) else None
    if args.trace is None:
        return "--matches records from the published trace: it needs --trace"
    if args.deliver:
        return "--deliver records a delivery alone: run it after --matches"
    both = args.reviewers is not None and args.reports is not None
    if both == (None not in alone) or (both and any(part is not None for part in alone)):
        return ("--matches needs the checks reviewer's session and report: either --reviewers and --reports, "
                "or --checks-reviewer and --checks-report")
    if both:
        return None
    if not known.is_name(alone[0]):
        return "the checks reviewer's session must be one plain name"
    if not alone[1].startswith("https://") or any(ch.isspace() for ch in alone[1]):
        return "the checks report must be a link to where it was posted"
    return None


def reviewer_identity(sessions: list[str]) -> tuple[str, str]:
    return "owner-" + secrets.token_hex(8), "reviewers:" + "+".join(sessions)


def with_reviewers(body: dict, sessions: list[str], reports: list[str]) -> dict:
    """The act record as two confirming reviewers make it: started by the worker, so at most `helper`.

    The record's fields are closed in both kernels: an undefined field makes it malformed and graded
    `self`. So the reports are not written into it; they are shown in the preview and linked from the
    change that commits the entry (decision 0053)."""
    return dict(body, actor=dict(body["actor"], started_by=body["worker"]["id"]))


def reviews_shown(sessions: list[str], reports: list[str]) -> list[dict]:
    return [{"role": role, "session": session, "report": report}
            for role, session, report in zip(REVIEWER_ROLES, sessions, reports)]


def reviewed_entry_problem(body: dict, sessions: list[str], reports: list[str]) -> str | None:
    """Checked again just before the append: the entry must name exactly the reviewers who confirmed."""
    expected = with_reviewers(dict(body, actor={key: value for key, value in body["actor"].items() if key != "started_by"}),
                              sessions, reports)
    if body["actor"].get("session") != "reviewers:" + "+".join(sessions) or body != expected:
        return "the entry does not name the reviewers and reports that confirmed it"
    return None


def record(intent_id: str, intent: dict, baseline: str, worked: str, identity: tuple[str, str] | None = None) -> dict:
    """The act record of a confirmation. `worked` names the sessions that did the work it judges (decision 0079). Every
    fact in it is declared, none vouched for."""
    ticket, session = identity if identity is not None else confirmation_identity()
    return {"ticket": ticket, "kind": "confirm-baseline", "target": baseline,
            "lineage": {"intent": intent_id, "kind": "confirm-baseline"}, "result": "agreed",
            "actor": {"id": intent["owner"], "session": session},
            "worker": {"id": intent["worker"], "session": worked}}


def observation_lines(criterion: dict, policy: dict) -> list[str]:
    """What the owner is shown before agreeing: the evidence links that a criterion declares not applicable (decision 0099), and
    the observation and limit of a deferred one."""
    lines = [f"    declared not applicable: {', '.join(criterion['not_applicable'])}"] if criterion.get("not_applicable") else []
    if criterion.get("gate") != "deferred":
        return lines
    lines.append(f"    observed after delivery, within {criterion.get('limit_days')} days: {criterion.get('condition')}")
    longest = policy.get("gates", {}).get("max_deferred_days")
    if isinstance(longest, int) and isinstance(criterion.get("limit_days"), int) and criterion["limit_days"] > longest:
        lines.append(f"    its limit is longer than policy allows ({longest} days)")
    return lines


class DeliveryRefused(Exception):
    """The owner can review the reason and start a fresh recording."""


# Whose posted reports the observation of a criterion rests on, in the order --reports takes them (decision 0072).
OBSERVATION_REPORTS = {("0003", "3"): ("the trial", "the session that judged whether the trial's fixture is right about its tool")}


def observation_reports_problem(intent_id: str, criterion: str, reports: list[str] | None) -> str | None:
    """Why this criterion cannot be observed with the reports named on the command line, or None."""
    needed = OBSERVATION_REPORTS.get((intent_id, criterion))
    if needed is None:
        return None if reports is None else f"no decision says what two reports on {intent_id}/{criterion} would be"
    if reports is None:  # the observation rests on them
        return f"{intent_id}/{criterion} is observed only with two posted reports (decision 0072): --reports, that of {needed[0]} and that of {needed[1]}"
    return two_reports_problem(reports)


def two_reports_problem(reports: list[str]) -> str | None:
    if not all(is_link(report) for report in reports):
        return "each report must be a link to where it was posted"
    if reports[0] == reports[1]:  # one session's word for both
        return "the two reports are of two sessions, and each posts its own"
    return None


# Conditions that only someone outside this project can meet: their own report is the trial, and the session that records it
# quotes and links that report (decision 0066).
OUTSIDE_REPORTS = {key: ("the session that records it", "someone outside, who ran the trial") for key in (("0001", "4"), ("0001", "5"))}


# And what each of these criteria judges, as files and folders: the sessions that changed them did the work (decision 0079).
OBSERVED_WORK = {("0003", "3"): ("protocol/", "docs/", "conformance/provider/"),
                 **dict.fromkeys(OUTSIDE_REPORTS, ("kernel/", "kernel2/", "providers/", "protocol/", "docs/", "tools/use.py"))}


# Decision 0079: an entry names every session known to have done the work it judges, and none of them judges it.

def work_history(args, commit: str) -> known.History:
    """The history up to a commit, with what the file for --makers says about the commits that name no session."""
    makers = host.strict_load(args.makers.read_bytes()) if args.makers is not None else {}
    if not isinstance(makers, dict):
        raise DeliveryRefused("the file for --makers holds one object: for each commit the session that made it, or `unknown`")
    return known.read(ROOT, commit, makers)


def work_by(history: known.History, paths, judges) -> known.Work:
    """Who did the work an entry judges, or why none of `judges` can judge it. A reviewer never changed the repository
    (decision 0053), so a commit to any other file, or on another branch, rules a session out too."""
    work = history.work(paths)
    if own := [session for session in judges if session in history.makers()]:
        raise DeliveryRefused(f"{own[0]} changed this repository, so it cannot judge the work in it (decisions 0053 and 0079)")
    if not work.sessions:
        raise DeliveryRefused("no session is known to have done this work, so an entry about it would earn nothing (decision 0076)")
    return work


def intent_path(intent_id: str, commit: str) -> str:
    path = status.intent_file(intent_id)
    if path is None:
        raise DeliveryRefused(f"there is no intent {intent_id}")
    if known.changed_since(ROOT, commit, path):
        raise DeliveryRefused(f"{path} differs from the one committed, so no commit says who changed it: commit it first")
    return path


def intent_work(args, commit: str, judges) -> known.Work:
    """Who did the work on an intent: whoever changed its file, up to this commit."""
    return work_by(work_history(args, commit), [intent_path(args.intent, commit)], judges)


def work_rows(intent_id: str, judged: list[tuple[dict, known.Work]]) -> list[str]:
    """The rows for the table in records/README.md, for entries and the work each judges: one for each run of entries of one
    kind with the same sessions and as many unknown makers."""
    rows = []
    for (_, _, unknown), run in itertools.groupby(judged, key=lambda each: (each[0]["body"]["kind"], each[1].sessions, len(each[1].unknown))):
        tickets = [entry["body"]["ticket"] for entry, _ in run]
        rows.append(f"| `{tickets[0]}`" + (f" to `{tickets[-1]}` ({len(tickets)})" if len(tickets) > 1 else "") + f" | {intent_id} | {unknown} |")
    return rows


def work_shown(works: list[known.Work]) -> list[dict]:
    """What is shown of the work before an entry is made, once for entries that judge the same."""
    return [{"sessions": list(work.sessions), "commits": len(work.commits), "of_unknown_makers": len(work.unknown)} for work in dict.fromkeys(works)]


COMMITTED_BY_ANOTHER = ("An agent that works on this project commits the ledger, not a session that judged: a commit makes a session one of "
                        "those who changed this repository, and it judges nothing here after that.")


def print_work_rows(rows: list[str]) -> None:
    print("For the table of whose work each entry judges, in records/README.md:", *rows, sep="\n")


def posted_second(value) -> int:
    """The second a report was posted, as its host gives it."""
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value, re.ASCII):
        try:
            return int(datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp())
        except ValueError:
            pass
    raise DeliveryRefused("posted_at must be the whole UTC second the report's host gives, as 2026-12-25T14:30:00Z")


def observed_second(report: dict, trial: dict | None) -> int:
    """The observation's time: the second the report that is the trial was posted. It is the session's own, unless someone outside ran the trial."""
    own = posted_second(report["posted_at"])
    return own if trial is None else posted_second(trial["posted_at"])


def read_trial(path: pathlib.Path) -> dict:
    """What the session that records a trial states: the criterion, its own name, its report as the report's host gives it back,
    and, if someone outside ran the trial, where and when their report was posted."""
    said = host.strict_load(path.read_bytes())
    report, trial = (said.get("report"), said.get("trial", {"link": "", "posted_at": ""})) if isinstance(said, dict) else (None, None)
    if (not isinstance(report, dict) or set(said) - {"trial"} != {"criterion", "session", "report"} or set(report) != {"link", "posted_at", "text"}
            or not all(isinstance(part, str) for part in (said["criterion"], said["session"], report["link"], report["text"]))):
        raise DeliveryRefused("with --trace, the observation holds a criterion, a session and a report, and the report its link, posted_at and text")
    if not isinstance(trial, dict) or set(trial) != {"link", "posted_at"} or not isinstance(trial["link"], str):
        raise DeliveryRefused("the trial of someone outside is given by the link and posted_at of their report, and nothing else")
    if not known.is_name(said["session"]):
        raise DeliveryRefused("the trial session must be one plain name")
    return said


def trial_reports_problem(intent_id: str, criterion: str, reports: list[str] | None, report: dict, trial: dict | None) -> str | None:
    """Why the reports named on the command line are not those this observation rests on (decisions 0066 and 0072), or None."""
    outside = OUTSIDE_REPORTS.get((intent_id, criterion))
    needed = outside or OBSERVATION_REPORTS.get((intent_id, criterion))
    if needed is None:
        return f"no decision says whose reports an observation of {intent_id}/{criterion} rests on"
    if reports is None or len(reports) != 2:
        return f"{intent_id}/{criterion} is observed with two reports: that of {needed[0]}, and that of {needed[1]}"
    if (problem := two_reports_problem(reports)) is not None:
        return problem
    if reports[0] != report["link"]:
        return "the file holds another report than the first one named with --reports"
    if outside and reports[1] not in report["text"]:
        return f"the report does not link that of {needed[1]}"
    if outside and (trial or {}).get("link") != reports[1]:
        return f"the file does not say when the report of {needed[1]}, was posted"
    if trial is not None and not outside:
        return f"the session's own report is the trial of {intent_id}/{criterion}, so the file names no other"
    return None


def trial_problem(session: str, report: dict, trial: dict | None, clock: int, facts: dict, history: str) -> str | None:
    """Why this session cannot record what its trial showed (decision 0066), or None."""
    if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(session) + r"(?![A-Za-z0-9_-])", history):
        return "a commit up to the traced one names this session, and who worked on the project does not observe it"
    posted = observed_second(report, trial)
    if posted <= facts["delivered_at"]:
        return "the trial's report was posted before the delivery it observes"
    if posted > clock:
        return "the trial's report was posted later than the trace's clock: record it from a later trace"
    text = re.sub(r"(?m)^[ \t]*(?:>[ \t]*)+", "", report["text"])  # a quotation in Markdown may run over several lines
    if " ".join(facts["condition"].split()) not in " ".join(text.split()):
        return "the report does not quote the criterion's condition word for word"
    return None


def whole_second(value) -> bool:
    return type(value) is int and 0 <= value <= 9_007_199_254_740_991


def delivery_ledger(request: dict, *, allow_first: bool = False) -> pathlib.Path:
    root, ledger = request.get("root"), request.get("owner_ledger")
    if not isinstance(root, str) or not root or not isinstance(ledger, str):
        raise DeliveryRefused("the native request must name the project and its owner ledger")
    relative = pathlib.PurePosixPath(ledger)
    if (relative.is_absolute() or pathlib.PureWindowsPath(ledger).drive or "\\" in ledger
            or any(part in ("", ".", "..") for part in ledger.split("/"))):
        raise DeliveryRefused("the owner ledger must be a relative path inside the project")
    base = pathlib.Path(root).resolve(strict=True)
    path = base.joinpath(*relative.parts)
    if allow_first and (base != ROOT.resolve() or relative.as_posix() != "records/owner.ledger"
                        or request.get("project") != "dodona.toml"):
        raise DeliveryRefused("confirmation must use this project's configuration and owner ledger")
    if path.resolve(strict=not allow_first) != path or (path.exists() and not path.is_file()):
        raise DeliveryRefused("recording needs a regular owner ledger reached without links")
    if not path.parent.is_dir():
        raise DeliveryRefused("the owner ledger directory is missing")
    return path


def delivery_ledger_head(kernel: list[str], ledger: pathlib.Path, *, allow_first: bool = False) -> str | None:
    if allow_first and not ledger.exists():
        return None
    snapshot = host.kernel(kernel, "ledger-read", {"ledger": str(ledger)})
    entries = snapshot.get("entries")
    if not isinstance(entries, list) or snapshot.get("torn") is not False:
        raise DeliveryRefused("the owner ledger needs an intact tail")
    if not entries and not allow_first:
        raise DeliveryRefused("the owner ledger needs a complete confirmation and an intact tail")
    return canonical.identity(entries[-1]) if entries else None


def schedules_with(kernel: list[str], judged: dict, intent_id: str, shown: dict, record: dict) -> dict:
    """The intent's schedules once this delivery or observation is in the ledger. A kernel judges the project anew after every
    step, and a ledger holds thousands of entries of evidence, which bear on no schedule. So it is given the others alone, and
    the schedules they give must be the ones the status shows."""
    others = [step for step in judged["steps"] if (step.get("do", {}).get("append") or {}).get("kind") != "evidence"]
    reports = host.kernel(kernel, "scenario", {**judged, "steps": [*others, {"do": {"append": record}}]})["results"]
    before, after = (told["intents"][intent_id]["deferred_schedule"] for told in reports[-2:])
    if before != shown:
        raise DeliveryRefused("the ledger's acts and deliveries alone do not give the schedule the status shows")
    return after


def preview_delivery(intent_id: str, kernel: list[str], request: dict, delivered: int) -> tuple[dict, dict]:
    view = host.kernel(kernel, "status", request)
    report = view.get("report", {}).get("intents", {}).get(intent_id, {})
    if report.get("status") not in ("delivered", "overdue"):
        raise DeliveryRefused("delivery requires the current owner's confirmation and passing hard gates")
    schedules = report.get("deferred_schedule", {})
    bindings = [item["binding"] for item in schedules.values() if "binding" in item]
    confirmations = {item["confirmation"] for item in bindings}
    if not bindings or len(confirmations) != 1 or any(item["delivery"] is not None for item in bindings):
        raise DeliveryRefused("there is no current, unrecorded owner delivery")
    record = {"kind": "delivery", "body": {"intent": intent_id, "baseline": report["baseline"],
                                           "confirmation": next(iter(confirmations)), "delivered_at": delivered}}
    judged = view["judged"]
    result = schedules_with(kernel, judged, intent_id, schedules, record)
    identity = canonical.identity(record["body"])
    if not any(item.get("binding", {}).get("delivery") == identity
               and item["delivered_at"] == delivered and item["state"] in ("pending", "overdue")
               for item in result.values()):
        raise DeliveryRefused("the kernel would leave the delivery out of the selected schedule")
    authored = judged["intents"][intent_id]
    amended = report.get("amended_criteria", {})
    details = {"owner": authored["owner"], "policy": view["policy_source"],
               "criteria": {name: {"criterion": amended.get(name, authored["criteria"][name]), "resulting_schedule": item}
                            for name, item in result.items()}}
    return record, details


def preview_observation(intent_id: str, kernel: list[str], request: dict,
                        declaration: dict, ticket: str) -> tuple[dict, dict]:
    view = host.kernel(kernel, "status", request)
    report = view.get("report", {}).get("intents", {}).get(intent_id, {})
    criterion = declaration["criterion"]
    schedule = report.get("deferred_schedule", {}).get(criterion, {})
    binding = schedule.get("binding")
    if schedule.get("state") not in ("pending", "overdue") or not binding or binding["delivery"] is None:
        raise DeliveryRefused("the observation needs an open schedule and a current owner delivery")
    judged = view["judged"]
    intent = judged["intents"][intent_id]
    if declaration["worker"]["id"] != intent.get("worker"):
        raise DeliveryRefused("the observation names a different worker")
    at = declaration["observed_at"]
    target = canonical.identity({"intent": intent_id, "baseline": report["baseline"], "criterion": criterion,
                                 "criterion_identity": binding["criterion_identity"], "delivery": binding["delivery"],
                                 "grant": binding["grant"], "observed_at": at})
    body = {"ticket": ticket, "kind": "close-deferred", "target": target, "result": "agreed", "observed_at": at,
            "lineage": {"intent": intent_id, "kind": "close-deferred"}, "actor": declaration["actor"],
            "worker": declaration["worker"]}
    if "transcript" in declaration:
        body["transcript"] = declaration["transcript"]
    record = {"kind": "act", "body": body}
    result = schedules_with(kernel, judged, intent_id, report["deferred_schedule"], record)[criterion]
    if result.get("observation") != canonical.identity(body):
        raise DeliveryRefused("the kernel would leave the observation out of the selected schedule or policy floor")
    effective = report.get("amended_criteria", {}).get(criterion, intent["criteria"][criterion])
    details = {"owner": intent["owner"], "policy": view["policy_source"],
               "criteria": {criterion: {"criterion": effective, "resulting_schedule": result}}}
    return record, details


def record_owner_entry_at_terminal(args, label: str, noun: str, preview, *, allow_first: bool = False) -> int:
    raw_request = args.native_request.read_bytes()
    request = host.strict_load(raw_request)
    if not isinstance(request, dict):
        raise DeliveryRefused("the native request must be one JSON object")
    as_of = request.get("as_of") if args.as_of is None else args.as_of
    if as_of is not None or not allow_first or "as_of" in request:
        if not whole_second(as_of):
            raise DeliveryRefused("recording needs an explicit as-of clock in whole UTC seconds")
        request["as_of"] = as_of
    ledger = delivery_ledger(request, allow_first=allow_first)
    head = delivery_ledger_head(args.kernel, ledger, allow_first=allow_first)
    record, details = preview(request)
    print(json.dumps({"owner_ledger": str(ledger), "scope": details, "pending_entry": record},
                     indent=2, ensure_ascii=True))
    if input(f"Type {label} to record this {noun}, anything else to leave it: ").strip() != label:
        print("nothing was recorded")
        return 1
    if args.native_request.read_bytes() != raw_request:
        raise DeliveryRefused("the native request changed during review")
    if (delivery_ledger(request, allow_first=allow_first) != ledger
            or delivery_ledger_head(args.kernel, ledger, allow_first=allow_first) != head):
        raise DeliveryRefused("the owner ledger changed during review")
    if preview(request) != (record, details):
        raise DeliveryRefused(f"the approved {noun} changed during review")
    answer = host.kernel(args.kernel, "ledger-append", {"ledger": str(ledger), "wait_ms": 5000,
                                                         "if_previous": head, **record})
    if "appended" not in answer:
        raise DeliveryRefused(f"the kernel refused to write the {noun}: {answer}")
    print(f"Recorded {answer['appended']} in {ledger}. Review and commit the owner ledger.")
    return 0


def native_confirmation_policy(request: dict) -> dict:
    authored, _, selection = status.policy_selection("origin/main")
    reference = selection["reference"]
    if reference["commit"] is None:
        raise DeliveryRefused("confirmation needs the policy on origin/main")
    policy = {**policy_input.reduce(authored), "authored_identity": reference["identity"]}
    identity = canonical.identity(policy)
    # Decision 0071: the source names the commit the trace was judged at and the identity of the policy bytes there.
    # The commit is provenance; the identity must be the identity of policy.toml on origin/main now.
    named = re.fullmatch(r"policy\.toml at [0-9a-f]{40} \((sha256:[0-9a-f]{64})\)", source) \
        if isinstance(source := request.get("policy_source"), str) else None
    if (canonical.identity(request.get("policy")) != identity
            or request.get("reference_policy_identity") != identity
            or named is None or named.group(1) != reference["identity"]):
        raise DeliveryRefused("the native request does not use the current policy on origin/main")
    # Decision 0055 rule 1: the request names the line it read the reference policy from, and it is the line the
    # policy names; otherwise the kernels doubt the comparison and nothing should be confirmed against it.
    if request.get("reference_line") != policy["reference"]:
        raise DeliveryRefused(f"the native request does not name the reference line its policy names, {policy['reference']!r}")
    return {"judged_identity": identity, "reference_identity": identity, "comparison": "same"}


def scope_sets(scopes) -> dict | None:
    """Scopes as sets of patterns, so the kernel's sorted lists equal the authored ones; None if malformed."""
    if not isinstance(scopes, dict) or not all(isinstance(v, list) and all(isinstance(p, str) for p in v)
                                               for v in scopes.values()):
        return None
    return {name: frozenset(patterns) for name, patterns in scopes.items()}


def preview_confirmation(intent_id: str, kernel: list[str], request: dict,
                         identity: tuple[str, str], worked: str) -> tuple[dict, dict]:
    return judged_confirmation(intent_id, kernel, request, identity, worked)[1:]


def what_the_checks_are(view: dict, names: set[str]) -> dict:
    """The kernel's word on each check of the project: its kind, and the check it is planted in, if any. The owner confirms both
    for the goal's checks (decisions 0099 and 0104), so neither may be missing."""
    told = view["judged"].get("obligations")
    told = told if isinstance(told, dict) else {}
    for name in sorted({*names, *told}):
        said = told.get(name)
        if not isinstance(said, dict) or not isinstance(said.get("defect_of", ""), str) or project_status.kind_of(said) is None:
            raise DeliveryRefused(f"native status did not say what check {name!r} is")
    return told


def judged_confirmation(intent_id: str, kernel: list[str], request: dict,
                        identity: tuple[str, str], worked: str) -> tuple[dict, dict, dict]:
    """The kernel's own view of the project, with the confirmation it would take and what the reviewer is shown."""
    comparison = native_confirmation_policy(request)
    view = host.kernel(kernel, "status", request)
    if (not isinstance(view, dict) or view.get("policy_comparison") != comparison
            or view.get("policy_source") != request["policy_source"]):
        raise DeliveryRefused("native status did not judge the protected policy")
    intent = view.get("judged", {}).get("intents", {}).get(intent_id, {})
    report = view.get("report", {}).get("intents", {}).get(intent_id, {})
    if not intent.get("owner") or not intent.get("worker") or not report.get("baseline"):
        raise DeliveryRefused("native status did not resolve the intent, owner, worker and baseline")
    criteria = intent["criteria"]
    scoped = {}
    for item in status.written_criteria(intent_id):
        judged = criteria.get(item["id"], {})
        checked_by = judged.get("checked_by", [])
        required, where = item.get("checks", []), ""
        # Decision 0048: a scoped criterion needs only the selectors of the configuration the kernel
        # judged; the other scopes are shown in the preview and earn no credit here.
        if "scopes" in item or "scopes" in judged or "configuration" in judged:
            if ("scopes" not in item or scope_sets(judged.get("scopes")) is None
                    or scope_sets(judged["scopes"]) != scope_sets(item["scopes"])
                    or not isinstance(judged.get("configuration"), str)):
                raise DeliveryRefused(f"native status did not judge criterion {item['id']}'s written scopes")
            configuration = judged["configuration"]
            if configuration not in item["scopes"]:
                raise DeliveryRefused(f"criterion {item['id']} declares no scope for configuration {configuration!r}")
            required, where = item["scopes"][configuration], f" for configuration {configuration!r}"
            scoped[item["id"]] = {"configuration": configuration, "credited_selectors": required,
                                  "declared, not credited in this report": {
                                      name: patterns for name, patterns in sorted(item["scopes"].items())
                                      if name != configuration}}
        for pattern in required:
            if not any(fnmatchcase(name, pattern) for name in checked_by):
                raise DeliveryRefused(f"native status did not resolve criterion {item['id']} check {pattern!r}{where}")
    checks = {name for criterion in criteria.values() for name in criterion["checked_by"]}
    entry = {"kind": "act", "body": record(intent_id, intent, report["baseline"], worked, identity)}
    details = {"owner": intent["owner"], "worker": intent["worker"], "policy": view["policy_source"],
               "criteria": criteria, "children": intent.get("children", []), "status": report["status"],
               **project_status.checks_unsaid(checks, what_the_checks_are(view, checks))}
    if scoped:
        details["scopes"] = scoped
    return view, entry, details


# Decision 0069: the first valid review for a role stands, for each criterion as it is written.

ATTEMPT_ROLES = (*REVIEWER_ROLES, "pairings")  # 0073: a review of the pairings alone replaces no standing review
ATTEMPT_ENDS = ("valid", "discarded", "control missed", "incomplete", "unfinished")


def criteria_as_written(intent: dict, obligations: dict) -> dict[str, str]:
    """What a review of a criterion stands for: its words, its gate, its bound checks and what each of them is, and the evidence
    links that it declares not applicable (decision 0099)."""
    return {name: canonical.identity({"words": criterion.get("words", ""), "gate": criterion["gate"], "checked_by": sorted(criterion["checked_by"]),
                                      **({"not_applicable": criterion["not_applicable"]} if "not_applicable" in criterion else {}),
                                      **project_status.checks_unsaid(criterion["checked_by"], obligations)})
            for name, criterion in sorted(intent["criteria"].items())}


def is_link(report) -> bool:
    return isinstance(report, str) and report.startswith("https://") and not any(ch.isspace() for ch in report)


def attempt_shape_problem(item) -> str | None:
    if not isinstance(item, dict) or set(item) != {"role", "session", "report", "ended", "judged"}:
        return "each must hold exactly a role, a session, a report, how it ended and the criteria it judged"
    if item["role"] not in ATTEMPT_ROLES or item["ended"] not in ATTEMPT_ENDS:
        return f"a role is one of {', '.join(ATTEMPT_ROLES)}, and an attempt ended {', '.join(ATTEMPT_ENDS)}"
    if not known.is_name(item["session"]):
        return "each session must be one plain name"
    if not is_link(item["report"]) and not (item["report"] is None and item["ended"] == "unfinished"):
        return "each report must be a link; only an unfinished attempt may have none (null)"
    judged = item["judged"]
    if not isinstance(judged, dict) or not all(re.fullmatch(r"sha256:[0-9a-f]{64}", str(written)) for written in judged.values()):
        return "the criteria an attempt judged are given by their identities as written"
    if item["ended"] == "valid" and not judged:
        return "a valid review names the criteria it judged"
    return None


def read_attempts(path: pathlib.Path, intent_id: str) -> list[dict]:
    """Every attempt at a confirming review of the intent, as the starting agent posted them."""
    listed = host.strict_load(path.read_bytes())
    if not isinstance(listed, dict) or set(listed) != {"intent", "attempts"} or not isinstance(listed["attempts"], list):
        raise DeliveryRefused("the list of attempts must hold exactly an intent and a list of attempts")
    if listed["intent"] != intent_id:
        raise DeliveryRefused(f"the list of attempts is for intent {listed['intent']}, not {intent_id}")
    for item in listed["attempts"]:
        if (problem := attempt_shape_problem(item)) is not None:
            raise DeliveryRefused(f"the list of attempts is not sound: {problem}")
    for field in ("session", "report"):
        given = [item[field] for item in listed["attempts"] if item[field] is not None]
        if len(set(given)) != len(given):
            raise DeliveryRefused(f"the list of attempts names one {field} twice: every attempt has its own")
    return listed["attempts"]


def attempts_problem(attempts: list[dict], written: dict[str, str], sessions: list[str], reports: list[str]) -> str | None:
    """Why these attempts cannot stand behind a confirmation of the criteria as they are written now."""
    valid = [item for item in attempts if item["ended"] == "valid"]
    named = {(item["role"], item["session"], item["report"]) for item in valid}
    unlisted = [review for review in zip(REVIEWER_ROLES, sessions, reports) if review not in named]
    if unlisted:
        role, session, report = unlisted[0]
        return f"the list of attempts does not name the {role} review of session {session} as valid, with the report {report}"
    for role in REVIEWER_ROLES:
        for name, now in written.items():
            stands, second, *_ = [item["report"] for item in valid
                                  if item["role"] == role and item["judged"].get(name) == now] + [None, None]
            if second is not None:
                return (f"a second valid review for the {role} role judged criterion {name}, which is unchanged: {stands} and "
                        f"{second}. The first one stands; a refusal is answered by a change, never by another reviewer")
    return None


def unreviewed(attempts: list[dict], written: dict[str, str]) -> list[str]:
    """The criteria no listed valid review judged as they are written now, for the preview."""
    return [f"no listed {role} review judged criterion {name} as it is written now" for role in REVIEWER_ROLES
            for name, now in written.items()
            if not any(item["role"] == role and item["ended"] == "valid" and item["judged"].get(name) == now for item in attempts)]


def reviews_and_attempts(args, attempts: list[dict] | None, written: dict[str, str]) -> dict:
    shown: dict = {"criteria_as_written": written}
    if args.reviewers:
        shown["reviews"] = reviews_shown(args.reviewers, args.reports)
    if attempts is not None:
        shown["attempts"] = attempts
    return shown


def print_attempts_note(args, attempts: list[dict] | None, written: dict[str, str]) -> None:
    if attempts is not None:
        print("\n".join(unreviewed(attempts, written)) or "every criterion has a listed valid review for each role")
    elif args.reviewers:
        print("no list of attempts was given: the posted reports must show that these two reviews were the only attempts")


# Decision 0073: the checks reviewer's judgment that a check tests its criterion, one match-check act a pairing.

Pairing = tuple[str, str]
PAIRINGS_ASKED_TOGETHER = 20


def named(pairing: Pairing) -> str:
    return f"criterion {pairing[0]}, {pairing[1]}"


def read_pairings(path: pathlib.Path, intent_id: str) -> list[Pairing]:
    """The pairings the checks reviewer lists. The file has no field for a verdict, so any other field is refused:
    a row marked `refused` would otherwise become an agreed act."""
    listed = host.strict_load(path.read_bytes())
    if not isinstance(listed, dict) or set(listed) != {"intent", "pairings"} or not isinstance(listed["pairings"], list):
        raise DeliveryRefused("the pairings file must hold exactly an intent and a list of pairings")
    if listed["intent"] != intent_id:
        raise DeliveryRefused(f"the pairings file is for intent {listed['intent']}, not {intent_id}")
    if not listed["pairings"]:
        raise DeliveryRefused("the pairings file lists no pairing")
    for item in listed["pairings"]:
        if (not isinstance(item, dict) or set(item) != {"criterion", "obligation"}
                or not all(isinstance(part, str) and part for part in item.values())):
            raise DeliveryRefused("each entry of the pairings file must hold exactly a criterion and an obligation, both text")
    return [(item["criterion"], item["obligation"]) for item in listed["pairings"]]


def intent_pairings(intent: dict) -> list[Pairing]:
    return [(name, obligation) for name, criterion in sorted(intent["criteria"].items()) for obligation in criterion["checked_by"]]


def pairing_target(intent_id: str, criterion: str, obligation: str, obligations: dict) -> str:
    return canonical.identity({"intent": intent_id, "criterion": criterion, "obligation": obligation, **project_status.checks_unsaid([obligation], obligations)})


def match_act(intent_id: str, intent: dict, pairing: Pairing, session: str, worked: str, obligations: dict) -> dict:
    return {"kind": "act", "body": {
        "ticket": "match-" + secrets.token_hex(8), "kind": "match-check", "target": pairing_target(intent_id, *pairing, obligations),
        "lineage": {"intent": intent_id, "criterion": pairing[0], "kind": "match-check"}, "result": "agreed",
        "actor": {"id": intent["owner"], "session": session, "started_by": intent["worker"]},
        "worker": {"id": intent["worker"], "session": worked}}}


def files_of_checks(listed: list[Pairing], published: dict, rebuilt: dict, enumerated: dict) -> dict[Pairing, set[str]]:
    """Use the providers' names only if they reproduced the published checks (decisions 0086 and 0104)."""
    if published.keys() != rebuilt.keys():
        raise DeliveryRefused("the rebuilt project and the published trace list different checks")
    for check, key in rebuilt.items():
        if published.get(check) != key:
            raise DeliveryRefused("the published trace does not say which files its checks name: "
                                  f"the rebuilt check {check} differs from the published one")
    files: dict[Pairing, set[str]] = {}
    for pairing in listed:
        files[pairing] = set()
        checks = with_the_checks_they_are_planted_in([pairing[1]], rebuilt)
        for check, key in checks.items():
            if "defect_of" in key and key["defect_of"] not in checks:
                raise DeliveryRefused(f"the rebuilt project lacks the check {check} is planted in")
            if check not in enumerated:
                raise DeliveryRefused(f"the providers did not list the files of {check}")
            item = enumerated[check]["item"]
            files[pairing].update(item["specified_by"], item["targets"])
    return files


def checked_files(request: dict, published: bytes, commit: str, listed: list[Pairing]) -> tuple[dict[Pairing, list[str]], int]:
    """Ask the rebuilt project's providers for the files. A published key has only one digest for each list.

    A file staged under out/ may differ from its original in the commit. A path with no original belongs to a run."""
    try:
        obligations = host.strict_load(published)["judged"]["obligations"]
        if not isinstance(obligations, dict):
            raise TypeError("obligations is not an object")
        if missing := [pairing for pairing in listed if pairing[1] not in obligations]:
            raise DeliveryRefused(f"a pairing does not resolve in the project: {named(missing[0])}")
        project_status.ENUMERATED.clear()
        rebuilt = project_status.run(request)["judged"]["obligations"]
        paths = files_of_checks(listed, obligations, rebuilt, project_status.ENUMERATED)
    except project_status.Stop as err:
        raise DeliveryRefused(f"could not list the checks of the rebuilt project: {err.reason} {err.detail}") from err
    except (KeyError, TypeError) as err:
        raise DeliveryRefused(f"the published trace does not say which files its checks name: {err}") from err
    with tarfile.open(fileobj=io.BytesIO(git_archive(commit))) as source:
        own = {member.name for member in source if member.isfile()}
    all_paths = set().union(*paths.values())
    original = {}
    for path in all_paths:
        parts = path.split("/", 2)
        candidate = parts[2] if path not in own and len(parts) == 3 and parts[0] == "out" else path
        if candidate in own:
            original[path] = candidate
    files = {pairing: sorted({original[path] for path in names if path in original}) for pairing, names in paths.items()}
    return files, len(all_paths) - len(original)


def match_checks(steps: list) -> list[dict]:
    """The match-check acts among a scenario's steps, whoever made them and whatever their lineage says."""
    appended = [step.get("do", {}).get("append") for step in steps]
    return [entry["body"] for entry in appended if isinstance(entry, dict) and entry.get("kind") == "act"
            and isinstance(entry.get("body"), dict) and entry["body"].get("kind") == "match-check"]


def with_the_checks_they_are_planted_in(names, obligations: dict) -> dict:
    """These checks and, for a planted defect, the check it is planted in, and so on: all that their targets rest on (decision 0104)."""
    found, left = {}, list(names)
    while left:
        name = left.pop()
        if name in obligations and name not in found:
            found[name] = obligations[name]
            left.append(obligations[name].get("defect_of"))
    return found


def level_together(kernel: list[str], judged: dict, intent_id: str, pairings: list[Pairing]) -> str:
    """What a kernel grades the weakest of these pairings: `self`, `helper`, or `apart` if any is higher than helper.

    A status shows only the weakest act of a whole intent. So the kernel is asked about the intent with these pairings
    alone, the match-check acts, and a confirmation at `helper`, which then cannot be what holds the answer down."""
    intent = judged["intents"][intent_id]
    criteria: dict = {}
    for criterion, obligation in pairings:
        criteria.setdefault(criterion, {"gate": "hard", "words": "", "checked_by": []})["checked_by"].append(obligation)
    alone = {"owner": intent["owner"], "worker": intent["worker"], "children": [], "criteria": criteria}
    obligations = with_the_checks_they_are_planted_in([obligation for _, obligation in pairings], judged["obligations"])
    targets = {pairing_target(intent_id, *pairing, obligations) for pairing in pairings}
    asked = {**judged, "policy": {**judged["policy"], "required": [intent_id]}, "obligations": obligations, "intents": {intent_id: alone},
             "steps": [{"do": {"append": {"kind": "act", "body": body}}} for body in match_checks(judged["steps"])
                       if body.get("target") in targets]}
    first = host.kernel(kernel, "scenario", asked)["results"][-1]["intents"][intent_id]
    confirmed = with_reviewers(record(intent_id, intent, first["baseline"], "any-other-session"), [], [])
    asked["steps"] = [*asked["steps"], {"do": {"append": {"kind": "act", "body": confirmed}}}]
    separation = host.kernel(kernel, "scenario", asked)["results"][-1]["intents"][intent_id]["separation"]
    if separation["of"] != len(pairings) + 1:
        raise DeliveryRefused("the kernel did not judge the pairings it was asked about")
    if separation["weakest"] == "self":
        return "self"
    return "helper" if separation["apart_or_better"] == 0 else "apart"


def pairing_levels(kernel: list[str], judged: dict, intent_id: str) -> dict[Pairing, str]:
    """The level a kernel gives each pairing of the intent. One no match-check act names by its target is at `self`."""
    pairings = intent_pairings(judged["intents"][intent_id])
    targets = {act["target"] for act in match_checks(judged["steps"]) if isinstance(act.get("target"), str)}
    levels = dict.fromkeys(pairings, "self")
    held = [pairing for pairing in pairings if pairing_target(intent_id, *pairing, judged["obligations"]) in targets]
    # A kernel judges the intent anew after every act, so it is asked about a few pairings at a time, and about
    # each one alone only where a group is not all at `helper`.
    for start in range(0, len(held), PAIRINGS_ASKED_TOGETHER):
        group = held[start:start + PAIRINGS_ASKED_TOGETHER]
        if level_together(kernel, judged, intent_id, group) == "helper":
            levels.update(dict.fromkeys(group, "helper"))
        else:
            levels.update({pairing: level_together(kernel, judged, intent_id, [pairing]) for pairing in group})
    return levels


def earlier_acts_problem(levels: dict[Pairing, str], listed: list[Pairing]) -> str | None:
    """An act does not bind the criterion's words, so it would go on counting for words its reviewer never read."""
    left = [pairing for pairing, level in levels.items() if level != "self" and pairing not in listed]
    if left:
        return ("an act already counts for a pairing this review does not say tests its criterion: "
                + "; ".join(named(pairing) for pairing in left) + "; change the check or the words, or unbind the check")
    return None


def matches_problem(intent_id: str, levels: dict[Pairing, str], listed: list[Pairing], acts: list[dict],
                    session: str, confirmed: bool, obligations: dict) -> str | None:
    """Why the checks reviewer's file cannot be recorded. One bad pairing refuses the whole file."""
    unresolved = [pairing for pairing in listed if pairing not in levels]
    if unresolved:
        return f"a pairing does not resolve in the project: {named(unresolved[0])}"
    twice = [pairing for pairing in listed if listed.count(pairing) > 1]
    if twice:
        return f"a pairing is listed twice: {named(twice[0])}"
    mine = {act.get("target") for act in acts if isinstance(act.get("actor"), dict) and act["actor"].get("session") == session
            and isinstance(act.get("target"), str)}
    again = [pairing for pairing in listed if pairing_target(intent_id, *pairing, obligations) in mine]
    if again:
        return f"reviewer session {session} already has an act for {named(again[0])}"
    if not confirmed:
        return f"intent {intent_id} has no confirmation that counts"
    return earlier_acts_problem(levels, listed)


def is_confirmed(kernel: list[str], judged: dict, intent_id: str) -> bool:
    """A kernel calls an intent `draft` exactly while no confirmation of it counts. Only confirmations bear on that,
    so the kernel is given those alone: it judges the project anew after every step, and a ledger holds thousands."""
    steps = [step for step in judged["steps"] if isinstance(entry := step.get("do", {}).get("append"), dict)
             and entry.get("kind") == "act" and isinstance(entry.get("body"), dict)
             and entry["body"].get("kind") == "confirm-baseline"]
    if not steps:
        return False
    answer = host.kernel(kernel, "scenario", {**judged, "steps": steps})
    return answer["results"][-1]["intents"][intent_id]["status"] != "draft"


def replace_ledger(ledger: pathlib.Path, reviewed: bytes | None, copy: pathlib.Path) -> None:
    """Put the finished copy in the ledger's place, holding the lock every kernel takes to append (protocol/ledger.md)."""
    lock = ledger.with_name(ledger.name + ".lock")
    try:
        os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except (FileExistsError, PermissionError):  # some systems deny the lock while another writer is removing it
        raise DeliveryRefused("the owner ledger is locked by another writer; nothing was recorded") from None
    try:
        if (ledger.read_bytes() if ledger.exists() else None) != reviewed:
            raise DeliveryRefused("the owner ledger changed during review")
        os.replace(copy, ledger)
    finally:
        lock.unlink()


def record_all(kernel: list[str], ledger: pathlib.Path, reviewed: bytes | None, entries: list[dict], judge) -> list[str]:
    """Every entry or none. They are appended to a copy, a kernel reads the copy back and `judge` judges what it read,
    and the copy then replaces the ledger once, if the ledger is still the one that was reviewed."""
    with tempfile.TemporaryDirectory(prefix=".owner-ledger-", dir=ledger.parent) as work:
        copy = pathlib.Path(work) / ledger.name
        if reviewed is not None:
            copy.write_bytes(reviewed)
        before = ledger_entries(kernel, copy) if reviewed is not None else []
        head, written = canonical.identity(before[-1]) if before else None, []
        for entry in entries:
            answer = host.kernel(kernel, "ledger-append", {"ledger": str(copy), "wait_ms": 5000, "if_previous": head, **entry})
            if "appended" not in answer:
                raise DeliveryRefused(f"the kernel refused to write an entry, so none was recorded: {answer}")
            head = answer["appended"]
            written.append(head)
        after = ledger_entries(kernel, copy)
        read = [{"kind": entry["kind"], "body": entry["body"]} for entry in after[len(before):]]
        if after[:len(before)] != before or read != entries:
            raise DeliveryRefused("the ledger read back is not what was written; nothing was recorded")
        judge(read)
        replace_ledger(ledger, reviewed, copy)
    return written


def git_head() -> str:
    return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD"], check=True,
                          capture_output=True, timeout=30).stdout.decode("ascii").strip()


def on_protected_main(commit: str) -> bool:
    return subprocess.run(["git", "-C", str(ROOT), "merge-base", "--is-ancestor", "--end-of-options", commit,
                           "origin/main"], capture_output=True, timeout=30).returncode == 0


def git_archive(commit: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "--end-of-options", commit],
                          check=True, capture_output=True, timeout=120).stdout


def plain_relative(path) -> bool:
    return (isinstance(path, str) and path != "" and "\\" not in path and not pathlib.PurePosixPath(path).is_absolute()
            and not pathlib.PureWindowsPath(path).drive and all(part not in ("", ".", "..") for part in path.split("/")))


def trace_snapshot(trace: pathlib.Path) -> dict:
    """Every byte of the published trace the review relies on, to see that it does not change during review."""
    return {path.relative_to(trace).as_posix(): path.read_bytes() for path in sorted(trace.rglob("*")) if path.is_file()}


def rebuild_trace(trace: pathlib.Path, work: pathlib.Path) -> tuple[dict, bytes, str, str | None]:
    """Rebuild the combined trace's staged project (decision 0048): the protected commit's own files,
    then every published file and ledger, each checked against the identity inputs.json gives it."""
    inputs = host.strict_load((trace / "inputs.json").read_bytes())
    if not isinstance(inputs, dict) or not isinstance(inputs.get("ledgers"), dict) or not isinstance(inputs.get("files"), dict):
        raise DeliveryRefused("the trace's inputs.json must name its commit, ledgers and files")
    commit = inputs.get("commit")
    if not isinstance(commit, str) or len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        raise DeliveryRefused("the trace's inputs.json must name a full commit")
    head = git_head()
    if commit != head:
        raise DeliveryRefused(f"the trace is of {commit}, but this checkout is at {head}")
    if not on_protected_main(commit):
        raise DeliveryRefused(f"the traced commit {commit} is not on the protected main branch")
    overlap = sorted(set(inputs["ledgers"]) & set(inputs["files"]))
    if overlap:
        raise DeliveryRefused(f"the trace lists {overlap[0]} both as a ledger and as a file")
    expected = {**inputs["ledgers"], **inputs["files"]}
    if "records/owner.ledger" in expected:
        raise DeliveryRefused("the trace may not supply the owner ledger; it is judged as the commit has it")
    for path in expected:
        if not plain_relative(path):
            raise DeliveryRefused(f"the trace names {path!r}, which is not a plain relative path")
    staged = trace / "staged"
    published = {path.relative_to(staged).as_posix() for path in staged.rglob("*") if path.is_file()} if staged.is_dir() else set()
    for path in sorted(published - set(expected)):
        raise DeliveryRefused(f"{path} is in the trace but not in inputs.json")
    project = work / "project"
    project.mkdir()
    with tarfile.open(fileobj=io.BytesIO(git_archive(commit))) as source:
        source.extractall(project, filter="data")
    for path, identity in sorted(expected.items()):
        source = staged.joinpath(*path.split("/"))
        if not source.is_file() or source.is_symlink():
            raise DeliveryRefused(f"{path} is missing from the trace")
        data = source.read_bytes()
        if "sha256:" + hashlib.sha256(data).hexdigest() != identity:
            raise DeliveryRefused(f"{path} does not match the published identity")
        target = project.joinpath(*path.split("/"))
        if path == "dodona.toml" and (not target.is_file() or not data.startswith(target.read_bytes())):
            raise DeliveryRefused("the staged dodona.toml must extend the commit's own configuration")
        if path != "dodona.toml" and (target.exists() or target.is_symlink()):
            # Only the configuration is extended; a published file never replaces what the commit says.
            raise DeliveryRefused(f"{path} would replace a file of the protected commit")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    request = host.strict_load((trace / "request.json").read_bytes())
    if (not isinstance(request, dict) or request.get("project") != "dodona.toml"
            or request.get("owner_ledger") != "records/owner.ledger"):
        raise DeliveryRefused("the trace's request must judge dodona.toml with records/owner.ledger")
    ledgers = request.get("ledgers")
    if (not isinstance(ledgers, list) or not all(isinstance(ledger, str) for ledger in ledgers)
            or sorted(set(ledgers)) != sorted(inputs["ledgers"]) or len(ledgers) != len(set(ledgers))):
        raise DeliveryRefused("the trace's request must read exactly the ledgers inputs.json identifies")
    request, interpreter = local_interpreter(request)
    return dict(request, root=str(project)), (trace / "status.json").read_bytes(), commit, interpreter


def local_interpreter(request: dict) -> tuple[dict, str | None]:
    """Run the trace's providers under this machine's interpreter, changing nothing else.

    Status starts each provider command; the trace names the runner's interpreter, which this
    machine does not have. Only that one path is replaced, and only when every provider ran
    under it. The byte-for-byte status comparison then shows the replacement changed nothing."""
    site = request.get("site")
    providers = site.get("providers") if isinstance(site, dict) else None
    if not isinstance(providers, dict) or not providers:
        return request, None
    commands = [provider.get("command") if isinstance(provider, dict) else None for provider in providers.values()]
    if not all(isinstance(command, list) and command and all(isinstance(part, str) for part in command)
               for command in commands):
        raise DeliveryRefused("the trace's provider commands must each start with an interpreter and hold only text")
    interpreters = {command[0] for command in commands}
    if len(interpreters) != 1:
        raise DeliveryRefused("the trace's provider commands do not share one interpreter")
    local = {name: dict(provider, command=[sys.executable, *provider["command"][1:]])
             for name, provider in providers.items()}
    return dict(request, site=dict(site, providers=local)), interpreters.pop()


def record_trace_confirmation_at_terminal(args) -> int:
    """Confirm from the published combined trace. The entry goes to this checkout's records/owner.ledger."""
    reviewers, reports = args.reviewers, args.reports
    listed = read_pairings(args.matches, args.intent) if args.matches is not None else None
    attempts = read_attempts(args.attempts, args.intent) if args.attempts is not None else None
    identity = reviewer_identity(reviewers) if reviewers else confirmation_identity()
    trace = args.trace.resolve(strict=True)
    before = trace_snapshot(trace)
    # Decision 0079: who did the work comes before anything is asked of a kernel, and every commit is asked about at once.
    head_commit = git_head()
    history, judged_file = work_history(args, head_commit), intent_path(args.intent, head_commit)
    ledger = ROOT / "records" / "owner.ledger"
    if not ledger.parent.is_dir() or (ledger.exists() and (ledger.is_symlink() or not ledger.is_file())):
        raise DeliveryRefused("recording needs a regular owner ledger reached without links")
    with tempfile.TemporaryDirectory(prefix="dodona-trace-review-") as work:
        request, published, commit, interpreter = rebuild_trace(trace, pathlib.Path(work))
        if commit != head_commit:
            raise DeliveryRefused("this checkout moved off the traced commit during review")
        if interpreter:
            print(f"status will start the trace's providers under {sys.executable} (the trace ran them under {interpreter})",
                  flush=True)
        files, by_a_run = checked_files(request, published, commit, listed) if listed is not None else ({}, 0)
        history.work({judged_file, *itertools.chain(*files.values())})
        done_by = work_by(history, [judged_file], reviewers or ())
        works = {pairing: work_by(history, [judged_file, *files[pairing]], [reviewers[1] if reviewers else args.checks_reviewer]) for pairing in files}
        head = delivery_ledger_head(args.kernel, ledger, allow_first=True)
        reviewed = ledger.read_bytes() if ledger.exists() else None
        # The trace judged the commit's own owner ledger: reproduce that first, byte for byte.
        view = host.kernel(args.kernel, "status", request)
        if (canonical.encode(view) + "\n").encode() != published:
            raise DeliveryRefused("native status of the rebuilt project differs from the published status.json")
        # The preview then reads this checkout's owner ledger, so confirmations not yet committed count.
        mirror = pathlib.Path(request["root"]).joinpath(*request["owner_ledger"].split("/"))
        mirror.parent.mkdir(parents=True, exist_ok=True)
        if ledger.exists():
            mirror.write_bytes(ledger.read_bytes())
        elif mirror.exists():
            mirror.unlink()
        view, entry, details = judged_confirmation(args.intent, args.kernel, request, identity, done_by.field())
    written = criteria_as_written(view["judged"]["intents"][args.intent], view["judged"]["obligations"])
    if attempts is not None and (problem := attempts_problem(attempts, written, reviewers, reports)) is not None:
        raise DeliveryRefused(problem)
    if reviewers:
        entry = dict(entry, body=with_reviewers(entry["body"], reviewers, reports))
    if reviewers or listed is not None:
        # Decision 0073: an act that already counts and that this review does not support stops both of them.
        judged = view["judged"]
        levels = pairing_levels(args.kernel, judged, args.intent)
        if listed is None:
            problem = earlier_acts_problem(levels, [])
        else:
            session = reviewers[1] if reviewers else args.checks_reviewer
            confirmed = reviewers is not None or is_confirmed(args.kernel, judged, args.intent)
            problem = matches_problem(args.intent, levels, listed, match_checks(judged["steps"]), session, confirmed, judged["obligations"])
        if problem is not None:
            raise DeliveryRefused(problem)
    if listed is not None:
        print(f"a run, and no commit, made {by_a_run} of the files that these checks name")
        return record_matches(args, trace, before, ledger, reviewed, commit, judged, levels, listed, session,
                              [entry] if reviewers else [], details, attempts, done_by, works)
    replaced = {"as_traced": interpreter, "here": sys.executable} if interpreter else None
    shown = {"owner_ledger": str(ledger), "trace": {"commit": commit, "directory": str(trace),
                                                    "provider_interpreter": replaced},
             "scope": details, "work_judged": work_shown([done_by]), "pending_entry": entry,
             **reviews_and_attempts(args, attempts, written)}
    print(json.dumps(shown, indent=2, ensure_ascii=True))
    print_attempts_note(args, attempts, written)
    if args.check_only:
        print("check only: the trace reproduces and the preview is complete; nothing was recorded")
        return 0
    if reviewers:
        # Decision 0053: the reviewers' agreement is their two posted reports, not a typed answer.
        print("recording for the confirming reviewers named above; their reports are their agreement")
    elif input(f"Type {args.intent} to record this confirmation, anything else to leave it: ").strip() != args.intent:
        print("nothing was recorded")
        return 1
    if trace_snapshot(trace) != before:
        raise DeliveryRefused("the published trace changed during review")
    if delivery_ledger_head(args.kernel, ledger, allow_first=True) != head:
        raise DeliveryRefused("the owner ledger changed during review")
    if git_head() != commit:
        raise DeliveryRefused("this checkout moved off the traced commit during review")
    if reviewers and (problem := reviewed_entry_problem(entry["body"], reviewers, reports)) is not None:
        raise DeliveryRefused(problem)
    answer = host.kernel(args.kernel, "ledger-append", {"ledger": str(ledger), "wait_ms": 5000,
                                                         "if_previous": head, **entry})
    if "appended" not in answer:
        raise DeliveryRefused(f"the kernel refused to write the confirmation: {answer}")
    print(f"Recorded {answer['appended']} in {ledger}. {COMMITTED_BY_ANOTHER if reviewers else 'Review and commit the owner ledger.'}")
    print_work_rows(work_rows(args.intent, [(entry, done_by)]))
    return 0


def record_matches(args, trace: pathlib.Path, before: dict, ledger: pathlib.Path, reviewed: bytes | None, commit: str,
                   judged: dict, levels: dict[Pairing, str], listed: list[Pairing], session: str,
                   confirmation: list[dict], details: dict, attempts: list[dict] | None, done_by: known.Work,
                   works: dict[Pairing, known.Work]) -> int:
    """Decision 0073: write the match-check acts of one reviewer's file, with the confirmation if it comes with one."""
    intent = judged["intents"][args.intent]
    alike = list(dict.fromkeys(works[pairing] for pairing in listed))
    listed = sorted(listed, key=lambda pairing: alike.index(works[pairing]))  # acts on the same work stand together
    signed = [*[(entry, done_by) for entry in confirmation],
              *[(match_act(args.intent, intent, pairing, session, works[pairing].field(), judged["obligations"]), works[pairing]) for pairing in listed]]
    entries = [entry for entry, _ in signed]
    reports = args.reports[1] if args.reviewers else args.checks_report
    shown = {"owner_ledger": str(ledger), "trace": {"commit": commit, "directory": str(trace)}, "scope": details,
             "checks_review": {"session": session, "report": reports}, "work_judged": work_shown([work for _, work in signed]), "pending_entries": entries,
             **reviews_and_attempts(args, attempts, criteria_as_written(intent, judged["obligations"]))}
    print(json.dumps(shown, indent=2, ensure_ascii=True))
    print_attempts_note(args, attempts, criteria_as_written(intent, judged["obligations"]))
    print(f"the intent has {len(levels)} pairings; the file covers {len(listed)}")
    for pairing in levels:
        if pairing not in listed:
            print(f"stays at self: {named(pairing)}")
    if args.check_only:
        print("check only: the trace reproduces and the preview is complete; nothing was recorded")
        return 0
    if confirmation and (problem := reviewed_entry_problem(confirmation[0]["body"], args.reviewers, args.reports)) is not None:
        raise DeliveryRefused(problem)

    def judge(read: list[dict]) -> None:
        """What a kernel makes of the entries as written: each listed pairing at least `helper`, no other moved."""
        after = {**judged, "steps": [*judged["steps"], *[{"do": {"append": entry}} for entry in read]]}
        if not is_confirmed(args.kernel, after, args.intent):
            raise DeliveryRefused(f"intent {args.intent} has no confirmation that counts")
        graded = pairing_levels(args.kernel, after, args.intent)
        expected = {pairing: "helper" if pairing in listed and level == "self" else level for pairing, level in levels.items()}
        if graded != expected:
            wrong = next(pairing for pairing in expected if graded.get(pairing) != expected[pairing])
            raise DeliveryRefused(f"the acts would not count as reviewed: a kernel grades {named(wrong)} "
                                  f"{graded.get(wrong)}, not {expected[wrong]}; nothing was recorded")
        if trace_snapshot(trace) != before:
            raise DeliveryRefused("the published trace changed during review")
        if git_head() != commit:
            raise DeliveryRefused("this checkout moved off the traced commit during review")

    written = record_all(args.kernel, ledger, reviewed, entries, judge)
    print(f"Recorded {len(written)} entries in {ledger}, the last {written[-1]}. The change that commits it links the report. {COMMITTED_BY_ANOTHER}")
    print_work_rows(work_rows(args.intent, signed))
    return 0


def ledger_entries(kernel: list[str], ledger: pathlib.Path) -> list:
    snapshot = host.kernel(kernel, "ledger-read", {"ledger": str(ledger)})
    entries = snapshot.get("entries")
    if not isinstance(entries, list) or snapshot.get("torn") is not False:
        raise DeliveryRefused("the owner ledger needs an intact tail")
    return entries


def reviewers_delivery_problem(entries: list, committed: list, confirmation: str, reviewers: list[str]) -> str | None:
    """Why the two confirming reviewers may not record this delivery (decision 0062).

    The delivery must name the confirmation these two reviewers made, and that confirmation must not yet be in
    the owner ledger as committed at the traced commit: the delivery is recorded in the same round as the
    confirmation, from the same trace, never from a later one."""
    def confirms(entry):
        return (isinstance(entry, dict) and entry.get("kind") == "act" and isinstance(entry.get("body"), dict)
                and canonical.identity(entry["body"]) == confirmation)

    named = [entry["body"] for entry in entries if confirms(entry)]
    if not named:
        return "the delivery's confirmation is not in this checkout's owner ledger"
    actor = named[-1].get("actor")
    if not isinstance(actor, dict) or actor.get("session") != "reviewers:" + "+".join(reviewers):
        return "the delivery's confirmation was not made by these two confirming reviewers"
    if any(confirms(entry) for entry in committed):
        return "the delivery's confirmation is already committed at the traced commit; a later trace cannot deliver it"
    return None


def trace_delivery_clock(request: dict) -> int:
    """Decision 0062: a delivery takes its time from the trace's clock, the whole UTC second its `as_of` states,
    never one an agent chooses. A trace that states none is refused."""
    delivered = request.get("as_of")
    if not whole_second(delivered):
        raise DeliveryRefused("the trace states no clock: a delivery takes its time from the trace (decision 0062)")
    return delivered


def record_trace_delivery(args) -> int:
    """Decision 0062: the two confirming reviewers record the intent's delivery from the trace they judged.
    Its time is the trace's clock, never one an agent chooses. The entry goes to this checkout's owner ledger."""
    reviewers, reports = args.reviewers, args.reports
    trace = args.trace.resolve(strict=True)
    before = trace_snapshot(trace)
    ledger = ROOT / "records" / "owner.ledger"
    if ledger.is_symlink() or not ledger.is_file():
        raise DeliveryRefused("a delivery needs the reviewers' confirmation in a regular owner ledger")
    entries = ledger_entries(args.kernel, ledger)
    if not entries:
        raise DeliveryRefused("a delivery needs the reviewers' confirmation in the owner ledger")
    head = canonical.identity(entries[-1])
    with tempfile.TemporaryDirectory(prefix="dodona-trace-delivery-") as work:
        request, published, commit, interpreter = rebuild_trace(trace, pathlib.Path(work))
        delivered = trace_delivery_clock(request)
        # The trace judged the commit's own owner ledger: reproduce that first, byte for byte.
        view = host.kernel(args.kernel, "status", request)
        if (canonical.encode(view) + "\n").encode() != published:
            raise DeliveryRefused("native status of the rebuilt project differs from the published status.json")
        mirror = pathlib.Path(request["root"]).joinpath(*request["owner_ledger"].split("/"))
        committed = ledger_entries(args.kernel, mirror) if mirror.exists() else []
        # The preview then reads this checkout's owner ledger, which holds the reviewers' new confirmation.
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_bytes(ledger.read_bytes())
        entry, details = preview_delivery(args.intent, args.kernel, request, delivered)
    if (problem := reviewers_delivery_problem(entries, committed, entry["body"].get("confirmation"), reviewers)):
        raise DeliveryRefused(problem)
    replaced = {"as_traced": interpreter, "here": sys.executable} if interpreter else None
    print(json.dumps({"owner_ledger": str(ledger), "trace": {"commit": commit, "directory": str(trace), "as_of": delivered,
                                                             "provider_interpreter": replaced},
                      "scope": details, "pending_entry": entry, "reviews": reviews_shown(reviewers, reports)},
                     indent=2, ensure_ascii=True))
    if args.check_only:
        print("check only: the trace reproduces and the delivery preview is complete; nothing was recorded")
        return 0
    print("recording for the confirming reviewers named above, at the trace's clock")
    if trace_snapshot(trace) != before:
        raise DeliveryRefused("the published trace changed during review")
    if canonical.identity(ledger_entries(args.kernel, ledger)[-1]) != head:
        raise DeliveryRefused("the owner ledger changed during review")
    if git_head() != commit:
        raise DeliveryRefused("this checkout moved off the traced commit during review")
    answer = host.kernel(args.kernel, "ledger-append", {"ledger": str(ledger), "wait_ms": 5000,
                                                         "if_previous": head, **entry})
    if "appended" not in answer:
        raise DeliveryRefused(f"the kernel refused to write the delivery: {answer}")
    print(f"Recorded {answer['appended']} in {ledger}. Commit it with the confirmation, linking both reports.")
    return 0


def history_of(commit: str) -> str:
    """Every commit message up to `commit`."""
    def git(*command: str) -> str:
        return subprocess.run(["git", "-C", str(ROOT), *command], check=True, capture_output=True, timeout=60).stdout.decode("utf-8", "replace")

    if git("rev-parse", "--is-shallow-repository").strip() != "false":
        raise DeliveryRefused("this checkout lacks a part of the history, so it cannot show that the trial session made none of it")
    return git("log", "--format=%B", "--end-of-options", commit)


def deferred_facts(view: dict, intent_id: str, criterion: str) -> dict:
    """The worker, the condition and the delivery of a deferred criterion, as the published status has them."""
    report = view.get("report", {}).get("intents", {}).get(intent_id, {})
    intent = view.get("judged", {}).get("intents", {}).get(intent_id, {})
    written = report.get("amended_criteria", {}).get(criterion) or intent.get("criteria", {}).get(criterion, {})
    facts = {"worker": intent.get("worker"), "condition": written.get("condition"),
             "delivered_at": report.get("deferred_schedule", {}).get(criterion, {}).get("delivered_at")}
    if not isinstance(facts["worker"], str) or not isinstance(facts["condition"], str) or not whole_second(facts["delivered_at"]):
        raise DeliveryRefused(f"the trace has no delivered criterion {intent_id}/{criterion} with a condition to observe")
    return facts


def record_trace_observation(args) -> int:
    """Decision 0066: the session that ran a deferred criterion's trial records the observation from the published trace, at the
    second the report that is the trial was posted. The entry goes to this checkout's owner ledger."""
    said = read_trial(args.observation)
    session, criterion, report, trial = said["session"], said["criterion"], said["report"], said.get("trial")
    if (problem := trial_reports_problem(args.intent, criterion, args.reports, report, trial)) is not None:
        raise DeliveryRefused(problem)
    needed = {**OBSERVATION_REPORTS, **OUTSIDE_REPORTS}[args.intent, criterion]
    rests_on = [{"of": whose, "report": link} for whose, link in zip(needed, args.reports)]
    head_commit = git_head()
    done_by = work_by(work_history(args, head_commit), OBSERVED_WORK[args.intent, criterion], [session])
    trace = args.trace.resolve(strict=True)
    before = trace_snapshot(trace)
    ledger = ROOT / "records" / "owner.ledger"
    if ledger.is_symlink() or not ledger.is_file() or not (entries := ledger_entries(args.kernel, ledger)):
        raise DeliveryRefused("an observation needs the delivery in a regular owner ledger")
    head = canonical.identity(entries[-1])
    with tempfile.TemporaryDirectory(prefix="dodona-trace-observation-") as work:
        request, published, commit, interpreter = rebuild_trace(trace, pathlib.Path(work))
        if commit != head_commit:
            raise DeliveryRefused("this checkout moved off the traced commit during review")
        if not whole_second(request.get("as_of")):
            raise DeliveryRefused("the trace states no clock, so nothing shows that the report came before it")
        # The trace judged the commit's own owner ledger: reproduce that first, byte for byte.
        view = host.kernel(args.kernel, "status", request)
        if (canonical.encode(view) + "\n").encode() != published:
            raise DeliveryRefused("native status of the rebuilt project differs from the published status.json")
        facts = deferred_facts(view, args.intent, criterion)
        if (problem := trial_problem(session, report, trial, request["as_of"], facts, history_of(commit))) is not None:
            raise DeliveryRefused(problem)
        # The preview then reads this checkout's owner ledger, so the entry follows what is not committed yet.
        mirror = pathlib.Path(request["root"]).joinpath(*request["owner_ledger"].split("/"))
        mirror.write_bytes(ledger.read_bytes())
        declaration = {"criterion": criterion, "observed_at": observed_second(report, trial),
                       "actor": {"id": session, "session": session, "started_by": facts["worker"]},
                       "worker": {"id": facts["worker"], "session": done_by.field()}}
        entry, details = preview_observation(args.intent, args.kernel, request, declaration, "observation-" + secrets.token_hex(8))
    replaced = {"as_traced": interpreter, "here": sys.executable} if interpreter else None
    print(json.dumps({"owner_ledger": str(ledger), "trace": {"commit": commit, "directory": str(trace), "as_of": request["as_of"],
                                                             "provider_interpreter": replaced},
                      "scope": dict(details, reports=rests_on), "work_judged": work_shown([done_by]), "pending_entry": entry},
                     indent=2, ensure_ascii=True))
    if args.check_only:
        print("check only: the trace reproduces and the observation's preview is complete; nothing was recorded")
        return 0
    print("recording for the trial session named above; its posted report is its agreement")
    if trace_snapshot(trace) != before:
        raise DeliveryRefused("the published trace changed during review")
    if canonical.identity(ledger_entries(args.kernel, ledger)[-1]) != head:
        raise DeliveryRefused("the owner ledger changed during review")
    if git_head() != commit:
        raise DeliveryRefused("this checkout moved off the traced commit during review")
    answer = host.kernel(args.kernel, "ledger-append", {"ledger": str(ledger), "wait_ms": 5000, "if_previous": head, **entry})
    if "appended" not in answer:
        raise DeliveryRefused(f"the kernel refused to write the observation: {answer}")
    print(f"Recorded {answer['appended']} in {ledger}. The change that commits the ledger must link both reports:")
    for item in rests_on:
        print(f"- of {item['of']}: {item['report']}")
    print(COMMITTED_BY_ANOTHER)
    is_trial = trial or report
    print(f"Whoever reviews that change opens {is_trial['link']}, compares the time it was posted with {is_trial['posted_at']}, "
          "and looks at what was edited in it since.")
    print_work_rows(work_rows(args.intent, [(entry, done_by)]))
    return 0


def record_confirmation_at_terminal(args) -> int:
    identity, done_by = confirmation_identity(), intent_work(args, "HEAD", ())

    def preview(request):
        entry, details = preview_confirmation(args.intent, args.kernel, request, identity, done_by.field())
        return entry, dict(details, work_judged=work_shown([done_by]))

    ended = record_owner_entry_at_terminal(args, args.intent, "confirmation", preview, allow_first=True)
    if ended == 0:
        print_work_rows(work_rows(args.intent, [({"body": {"ticket": identity[0], "kind": "confirm-baseline"}}, done_by)]))
    return ended


def has_non_model_obligations() -> bool:
    project = ROOT / "dodona.toml"
    if not project.is_file():
        return False
    config = tomllib.loads(project.read_text(encoding="utf-8"))
    return any("obligation.enumerate" in binding.get("capabilities", []) and binding.get("provider") != "dodona.tla"
               for binding in config.get("binding", []))


def record_delivery_at_terminal(args) -> int:
    def preview(request):
        if not whole_second(args.delivered_at) or args.delivered_at > request["as_of"]:
            raise DeliveryRefused("delivered-at must be a whole UTC second no later than as-of")
        return preview_delivery(args.intent, args.kernel, request, args.delivered_at)

    return record_owner_entry_at_terminal(args, args.intent, "delivery", preview)


def record_observation_at_terminal(args) -> int:
    declaration = host.strict_load(args.observation.read_bytes())
    allowed = {"criterion", "observed_at", "actor", "worker", "transcript"}
    if (not isinstance(declaration, dict) or set(declaration) - allowed
            or not isinstance(declaration.get("criterion"), str) or not whole_second(declaration.get("observed_at"))):
        raise DeliveryRefused("an observation needs a criterion and a whole UTC second")
    for field in ("actor", "worker"):
        person = declaration.get(field)
        if (not isinstance(person, dict) or set(person) != {"id", "session"}
                or not all(isinstance(part, str) and part.strip() for part in person.values())):
            raise DeliveryRefused(f"the observation must identify the {field} and their session")
        if person["session"] in known.NO_SESSION or (field == "actor" and not known.is_name(person["session"])):
            raise DeliveryRefused(f"{person['session']!r} names no session: leave out an observation whose {field} is not known")
    if "transcript" in declaration:
        transcript = declaration["transcript"]
        if (not isinstance(transcript, str) or not transcript.startswith("sha256:") or len(transcript) != 71
                or any(c not in "0123456789abcdef" for c in transcript[7:])):
            raise DeliveryRefused("the observation transcript must be a canonical SHA-256 identity")
    if (problem := observation_reports_problem(args.intent, declaration["criterion"], args.reports)) is not None:
        raise DeliveryRefused(problem)
    rests_on = [] if args.reports is None else [
        {"of": whose, "report": report} for whose, report in zip(OBSERVATION_REPORTS[args.intent, declaration["criterion"]], args.reports)]
    if (judged := OBSERVED_WORK.get((args.intent, declaration["criterion"]))) is not None:
        done_by = work_by(work_history(args, "HEAD"), judged, [declaration["actor"]["session"]])
        if declaration["worker"]["session"] != done_by.field():
            raise DeliveryRefused(f"the worker's session must name every session known to have done this work: {done_by.field()}")
    elif (did := known.listed(declaration["worker"]["session"])) is None:
        raise DeliveryRefused("the worker's session must list the sessions that did the work: `workers:` and their names, joined by `+`")
    elif declaration["actor"]["session"] in did:
        raise DeliveryRefused(f"{declaration['actor']['session']} did some of the work, so it does not observe it")
    ticket = "observation-" + secrets.token_hex(8)
    label = f"{args.intent}/{declaration['criterion']}"

    def preview(request):
        record, details = preview_observation(args.intent, args.kernel, request, declaration, ticket)
        return record, dict(details, reports=rests_on) if rests_on else details

    ended = record_owner_entry_at_terminal(args, label, "observation", preview)
    if ended == 0 and rests_on:
        # Both kernels refuse an act with a field they do not know, so the entry cannot hold the links (decision 0053).
        print("The change that commits the ledger must link both reports:")
        for item in rests_on:
            print(f"- of {item['of']}: {item['report']}")
    return ended


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--intent", required=True)
    ap.add_argument("--ledger", type=pathlib.Path, default=OWNER_LEDGER,
                    help="only for trying the command out: a confirmation counts only in records/owner.ledger")
    ap.add_argument("--policy-ref")
    ap.add_argument("--native-request", type=pathlib.Path)
    ap.add_argument("--trace", type=pathlib.Path,
                    help="the downloaded combined trace (decision 0048): confirm from its exact staged project")
    ap.add_argument("--check-only", action="store_true",
                    help="with --trace: rebuild, reproduce and preview, then stop; nothing is recorded")
    ap.add_argument("--as-of", type=int)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--delivered-at", type=int)
    mode.add_argument("--observation", type=pathlib.Path)
    ap.add_argument("--reviewers", nargs=2, metavar=("PURPOSE_SESSION", "CHECKS_SESSION"),
                    help="decision 0053: the two confirming reviewers' sessions (with --trace)")
    ap.add_argument("--reports", nargs=2, metavar=("REPORT", "REPORT"),
                    help="decision 0053: links to the two reports the reviewers posted, purpose first; decision 0072, with "
                         "--observation: the trial's report, then that of the session that judged its fixture")
    ap.add_argument("--deliver", action="store_true",
                    help="decision 0062: the two confirming reviewers record the delivery at the trace's clock")
    ap.add_argument("--matches", type=pathlib.Path, metavar="FILE",
                    help="decision 0073: the pairings the checks reviewer's posted report says test their criterion")
    ap.add_argument("--attempts", type=pathlib.Path, metavar="FILE",
                    help="decision 0069: every attempt at a confirming review, when there were more than the two")
    ap.add_argument("--checks-reviewer", metavar="SESSION",
                    help="decision 0073: the checks reviewer's session, when the intent is already confirmed")
    ap.add_argument("--checks-report", metavar="REPORT", help="decision 0073: the link to the report it posted")
    ap.add_argument("--makers", type=pathlib.Path, metavar="FILE",
                    help="decision 0079: who made the commits that name no session, each a session or `unknown`")
    ap.add_argument("--kernel", nargs=argparse.REMAINDER, required=True)
    args = ap.parse_args()
    if args.makers is not None and (args.deliver or args.delivered_at is not None):
        ap.error("--makers goes with an entry that judges work, and a delivery judges none")
    if (problem := matches_arguments_problem(args)) is not None:
        ap.error(problem)
    if args.attempts is not None and (args.reviewers is None or args.deliver):
        ap.error("--attempts goes with a confirmation by two reviewers: --reviewers and --reports, without --deliver")
    if args.deliver and args.trace is None:
        ap.error("--deliver records the reviewers' delivery from the published trace: it needs --trace")
    if args.deliver and args.reviewers is None:
        ap.error("--deliver needs --trace, --reviewers and --reports: the two confirming reviewers record it")
    if args.observation is not None and args.trace is not None and (args.deliver or args.matches is not None or args.reviewers is not None):
        ap.error("--observation with --trace is recorded alone, by the session that ran the trial (decision 0066)")
    observed = args.observation is not None and args.reviewers is None  # its reports are judged with its criterion
    if (args.reviewers is not None or args.reports is not None) and args.trace is None and not observed:
        ap.error("--reviewers and --reports confirm from the published trace: they need --trace")
    if (problem := reviewer_problem(args.reviewers, None if observed else args.reports)) is not None:
        ap.error(problem)
    if args.check_only and args.trace is None:
        ap.error("--check-only needs --trace")
    if args.trace is not None:
        if (args.native_request is not None or args.delivered_at is not None or args.policy_ref is not None
                or args.as_of is not None or args.ledger != OWNER_LEDGER):
            ap.error("--trace confirms from the published trace alone")
        if args.observation is not None and args.reports is None:
            ap.error("--trace confirms from the published trace alone; an observation from it needs --reports too (decision 0066)")
        if (not args.check_only and args.reviewers is None and args.matches is None and args.observation is None
                and not (sys.stdin.isatty() and sys.stdout.isatty())):
            print("refused: an owner record is reviewed at a terminal, or recorded by two confirming reviewers "
                  "(--reviewers and --reports, decision 0053)")
            return 2
        try:
            if args.deliver:
                return record_trace_delivery(args)
            if args.observation is not None:
                return record_trace_observation(args)
            return record_trace_confirmation_at_terminal(args)
        except (DeliveryRefused, EOFError, OSError, ValueError, RuntimeError, host.Refused, policy_input.NotValid,
                tarfile.TarError, subprocess.SubprocessError) as err:
            print(f"refused: {err}")
            return 1
    if args.native_request is not None or args.delivered_at is not None or args.observation is not None:
        if args.native_request is None or args.policy_ref is not None or args.ledger != OWNER_LEDGER:
            ap.error("owner records use --native-request for the policy and ledger")
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("refused: an owner record is reviewed at a terminal")
            return 2
        try:
            if args.observation is not None:
                return record_observation_at_terminal(args)
            if args.delivered_at is not None:
                return record_delivery_at_terminal(args)
            return record_confirmation_at_terminal(args)
        except (DeliveryRefused, EOFError, OSError, ValueError, RuntimeError, host.Refused, policy_input.NotValid) as err:
            print(f"refused: {err}")
            return 1
    if args.as_of is not None:
        ap.error("--as-of needs --native-request")
    if args.ledger.absolute().resolve() != args.ledger.absolute():
        print("refused: the owner's ledger must be a file in the repository, not a link to one elsewhere")
        return 2
    args.ledger = args.ledger.resolve()
    if args.ledger == OWNER_LEDGER and has_non_model_obligations():
        ap.error("the project's owner ledger needs --native-request to resolve non-model checks")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("refused: a confirmation is the owner's own act and is made at a terminal")
        return 2
    # The terminal check stops an agent running this by accident. It does not stop one that means to:
    # a program can give it a terminal. What stops that is that the entry is a committed change to
    # records/owner.ledger, reviewed before it reaches the protected branch (decision 0028).
    policy, note = status.anchored_policy(args.policy_ref if args.policy_ref is not None else 'origin/main')
    entries = status.read_ledgers([args.ledger], args.kernel)
    if entries is None:
        return 1
    asked = status.scenario(entries, "owner", policy)
    if args.intent not in asked["intents"]:
        print(f"there is no intent {args.intent}")
        return 1
    intent = asked["intents"][args.intent]
    try:
        done_by = intent_work(args, "HEAD", ())
    except (DeliveryRefused, OSError, ValueError, subprocess.SubprocessError) as err:
        print(f"refused: {err}")
        return 1
    if not asked["steps"]:
        # Nothing recorded yet: one step that names nothing, so the kernel reports the state as it is.
        asked["steps"] = [{"do": {"set_gate": {"intent": "", "criterion": "", "to": "hard"}}}]
    report = host.kernel(args.kernel, "scenario", asked)["results"][-1]["intents"][args.intent]
    if not intent["owner"] or not intent["worker"]:
        print("the intent must name its owner and the worker whose work it judges, in its front matter")
        return 1
    print(f"Intent {args.intent}, owned by {intent['owner']}; the work is done by {intent['worker']}.")
    print(note)
    written = {c["id"]: c for c in status.written_criteria(args.intent)}
    for name, criterion in sorted(intent["criteria"].items()):
        checks = ", ".join(criterion["checked_by"][:3]) + (f" and {len(criterion['checked_by']) - 3} more" if len(criterion["checked_by"]) > 3 else "")
        print(f"  criterion {name}: gate {criterion['gate']}; checked by {checks or 'nothing a kernel can read yet'}")
        for obligation, counts in criterion.get("varying", {}).items():
            print(f"    varying {counts['binding']}/{obligation}: {counts['runs']} runs, {counts['agree']} must agree")
        for line in observation_lines(dict(written.get(name, {}), gate=criterion["gate"]), policy):
            print(line)
    if intent["children"]:
        print("  children:", ", ".join(sorted(intent["children"])))
    # Where the hard gates sit (decision 0030): the floor is counted over the whole tree, so a
    # child can rest on fewer hard gates of its own than the floor. Shown before the owner agrees.
    floor = policy.get("gates", {}).get("min_hard", 1)
    where = status.coverage(status.read_intents(None), floor)
    mine = where["intents"][args.intent]
    print(f"  hard gates: {mine['own_hard']} of its own, {mine['subtree_hard']} with what is below it;"
          f" tree {mine['root']} has {mine['tree_hard']} against a floor of {mine['floor']}")
    for ident in sorted(i for i, x in where["intents"].items() if x["root"] == mine["root"]):
        x = where["intents"][ident]
        if x["floor_met_only_over_tree"] or ident == where["thinnest"][mine["root"]]:
            print(f"    intent {ident}: {x['own_hard']} hard of its own"
                  + (", the thinnest in the tree" if ident == where["thinnest"][mine["root"]] else "")
                  + (f"; below the floor of {x['floor']} on its own, met only over the tree" if x["floor_met_only_over_tree"] else ""))
    print(f"The work on it was done by {', '.join(done_by.sessions)}. Commits: {len(done_by.commits)}, by unknown makers: {len(done_by.unknown)}.")
    print(f"Status now: {report['status']}. Baseline: {report['baseline']}")
    print("Confirming says these criteria and gates are what you meant. It does not say the work is done.")
    if input(f"Type {args.intent} to confirm, anything else to leave it: ").strip() != args.intent:
        print("nothing was recorded")
        return 1
    args.ledger.parent.mkdir(parents=True, exist_ok=True)
    entry = {"kind": "act", "body": record(args.intent, intent, report["baseline"], done_by.field())}
    answer = host.kernel(args.kernel, "ledger-append", {"ledger": str(args.ledger), "wait_ms": 5000, **entry})
    if "appended" not in answer:
        print("the kernel refused to write the entry:", answer)
        return 1
    where = args.ledger.relative_to(ROOT) if args.ledger.is_relative_to(ROOT) else args.ledger
    print(f"recorded in {where}. Only records/owner.ledger counts; commit it to make the confirmation count.")
    print_work_rows(work_rows(args.intent, [(entry, done_by)]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
