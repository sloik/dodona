"""The owner confirms an intent's criteria and gates. Stage-0 helper (decision 0028).

    python tools/confirm.py --intent ID [--policy-ref REF] [--ledger FILE] --kernel CMD...
    python tools/confirm.py --intent ID --native-request REQUEST --delivered-at SECOND --as-of SECOND --kernel CMD...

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
"""
from __future__ import annotations

import argparse
import json
import pathlib
import secrets
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import host  # noqa: E402
import status  # noqa: E402

ROOT = host.ROOT
OWNER_LEDGER = status.OWNER_LEDGER


def record(intent_id: str, intent: dict, baseline: str) -> dict:
    """The act record of a confirmation. Every fact in it is declared, none vouched for."""
    return {"ticket": "owner-" + secrets.token_hex(8), "kind": "confirm-baseline", "target": baseline,
            "lineage": {"intent": intent_id, "kind": "confirm-baseline"}, "result": "agreed",
            "actor": {"id": intent["owner"], "session": "terminal-" + secrets.token_hex(4)},
            "worker": {"id": intent["worker"], "session": "not-recorded"}}


def observation_lines(criterion: dict, policy: dict) -> list[str]:
    """What the owner is shown of a deferred criterion's observation and limit before agreeing."""
    if criterion.get("gate") != "deferred":
        return []
    lines = [f"    observed after delivery, within {criterion.get('limit_days')} days: {criterion.get('condition')}"]
    longest = policy.get("gates", {}).get("max_deferred_days")
    if isinstance(longest, int) and isinstance(criterion.get("limit_days"), int) and criterion["limit_days"] > longest:
        lines.append(f"    its limit is longer than policy allows ({longest} days)")
    return lines


class DeliveryRefused(Exception):
    """The owner can review the reason and start a fresh recording."""


def whole_second(value) -> bool:
    return type(value) is int and 0 <= value <= 9_007_199_254_740_991


def delivery_ledger(request: dict) -> pathlib.Path:
    root, ledger = request.get("root"), request.get("owner_ledger")
    if not isinstance(root, str) or not root or not isinstance(ledger, str):
        raise DeliveryRefused("the native request must name the project and its owner ledger")
    relative = pathlib.PurePosixPath(ledger)
    if (relative.is_absolute() or pathlib.PureWindowsPath(ledger).drive or "\\" in ledger
            or any(part in ("", ".", "..") for part in ledger.split("/"))):
        raise DeliveryRefused("the owner ledger must be a relative path inside the project")
    base = pathlib.Path(root).resolve(strict=True)
    path = base.joinpath(*relative.parts)
    if path.resolve(strict=True) != path or not path.is_file():
        raise DeliveryRefused("recording needs a regular owner ledger reached without links")
    return path


def delivery_ledger_head(kernel: list[str], ledger: pathlib.Path) -> str:
    snapshot = host.kernel(kernel, "ledger-read", {"ledger": str(ledger)})
    entries = snapshot.get("entries")
    if not isinstance(entries, list) or not entries or snapshot.get("torn") is not False:
        raise DeliveryRefused("the owner ledger needs a complete confirmation and an intact tail")
    return canonical.identity(entries[-1])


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
    candidate = {**judged, "steps": [*judged["steps"], {"do": {"append": record}}]}
    refreshed = host.kernel(kernel, "scenario", candidate)["results"][-1]
    result = refreshed["intents"][intent_id]["deferred_schedule"]
    identity = canonical.identity(record["body"])
    if not any(item.get("binding", {}).get("delivery") == identity
               and item["delivered_at"] == delivered and item["state"] in ("pending", "overdue")
               for item in result.values()):
        raise DeliveryRefused("the kernel would leave the delivery out of the selected schedule")
    authored = judged["intents"][intent_id]
    details = {"owner": authored["owner"], "policy": view["policy_source"],
               "criteria": {name: {"criterion": authored["criteria"][name], "resulting_schedule": item}
                            for name, item in result.items()}}
    return record, details


def record_delivery_at_terminal(args) -> int:
    request = host.strict_load(args.native_request.read_bytes())
    if not isinstance(request, dict):
        raise DeliveryRefused("the native request must be one JSON object")
    as_of = request.get("as_of") if args.as_of is None else args.as_of
    if not whole_second(as_of) or not whole_second(args.delivered_at) or args.delivered_at > as_of:
        raise DeliveryRefused("provide whole UTC seconds with delivered-at no later than as-of")
    request["as_of"] = as_of
    ledger = delivery_ledger(request)
    head = delivery_ledger_head(args.kernel, ledger)
    record, details = preview_delivery(args.intent, args.kernel, request, args.delivered_at)
    print(json.dumps({"owner_ledger": str(ledger), "scope": details, "pending_entry": record},
                     indent=2, ensure_ascii=True))
    if input(f"Type {args.intent} to record this delivery, anything else to leave it: ").strip() != args.intent:
        print("nothing was recorded")
        return 1
    if delivery_ledger(request) != ledger or delivery_ledger_head(args.kernel, ledger) != head:
        raise DeliveryRefused("the owner ledger changed during review")
    if preview_delivery(args.intent, args.kernel, request, args.delivered_at) != (record, details):
        raise DeliveryRefused("the approved delivery changed during review")
    answer = host.kernel(args.kernel, "ledger-append", {"ledger": str(ledger), "wait_ms": 5000,
                                                         "if_previous": head, **record})
    if "appended" not in answer:
        raise DeliveryRefused(f"the kernel refused to write the delivery: {answer}")
    print(f"Recorded {answer['appended']} in {ledger}. Review and commit the owner ledger.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--intent", required=True)
    ap.add_argument("--ledger", type=pathlib.Path, default=OWNER_LEDGER,
                    help="only for trying the command out: a confirmation counts only in records/owner.ledger")
    ap.add_argument("--policy-ref")
    ap.add_argument("--native-request", type=pathlib.Path)
    ap.add_argument("--as-of", type=int)
    ap.add_argument("--delivered-at", type=int)
    ap.add_argument("--kernel", nargs=argparse.REMAINDER, required=True)
    args = ap.parse_args()
    if args.delivered_at is not None:
        if args.native_request is None or args.policy_ref is not None or args.ledger != OWNER_LEDGER:
            ap.error("recording delivery uses --native-request for the policy and ledger")
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("refused: an owner record is reviewed at a terminal")
            return 2
        try:
            return record_delivery_at_terminal(args)
        except (DeliveryRefused, EOFError, OSError, ValueError, RuntimeError, host.Refused) as err:
            print(f"refused: {err}")
            return 1
    if args.native_request is not None or args.as_of is not None:
        ap.error("--native-request and --as-of belong to --delivered-at")
    if args.ledger.absolute().resolve() != args.ledger.absolute():
        print("refused: the owner's ledger must be a file in the repository, not a link to one elsewhere")
        return 2
    args.ledger = args.ledger.resolve()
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
    print(f"Status now: {report['status']}. Baseline: {report['baseline']}")
    print("Confirming says these criteria and gates are what you meant. It does not say the work is done.")
    if input(f"Type {args.intent} to confirm, anything else to leave it: ").strip() != args.intent:
        print("nothing was recorded")
        return 1
    args.ledger.parent.mkdir(parents=True, exist_ok=True)
    answer = host.kernel(args.kernel, "ledger-append", {"ledger": str(args.ledger), "kind": "act", "wait_ms": 5000,
                                                         "body": record(args.intent, intent, report["baseline"])})
    if "appended" not in answer:
        print("the kernel refused to write the entry:", answer)
        return 1
    where = args.ledger.relative_to(ROOT) if args.ledger.is_relative_to(ROOT) else args.ledger
    print(f"recorded in {where}. Only records/owner.ledger counts; commit it to make the confirmation count.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
