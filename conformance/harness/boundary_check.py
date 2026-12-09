"""Judge the harness boundary (decision 0046), first slice.

    python conformance/harness/boundary_check.py

It judges three things, with only the kit's synthetic key and transcript:

1. Ten boundary cases, inlined below: a ticket from the kernel or the
   owner, with matching hashes for every role the checker receives, a
   pinned checker identity and a key in a CI or service secret, is
   accepted; a ticket from the worker, a hash that does not match, a key
   in a file the working session can read, any externally supplied
   result or transcript, a ticket that names only the work hash, a ticket
   that omits the criteria binding, and a ticket with no checker identity
   or no checker make are refused.
2. A real harness run and its planted defect. The reference harness really
   starts `checker_reads.py`, first on the known-wrong and known-right
   cases and then on the real work, and signs the result it observed; the
   signed record's transcript is the identity of the transcript retained
   from that same execution — the check captures the transcript list the
   harness itself used, rather than running the checker again to build an
   expected one. Each verdict is captured from the very `ask` calls that
   produced the transcript, in call order, so the record's result is
   compared with the verdict the checker really returned, never with the
   record's own claim: a record whose result differs from the captured
   verdict is refused. The ticket is prepared before the run, from the
   command the fixture intends the harness to run, and the command is
   captured for every `ask` call that actually ran; the pin is required
   to match the identity observed for the real-work call and for both
   controls, so a checker swapped only for the real work is refused
   even though its verdict is the same — a run with `checker_nods.py`
   in place of the real-work checker is driven through the full positive
   path and shown to fail on the pin alone. The observed make is the
   make the harness was told for the checker it started, and the signed
   record's actor must agree with that harness-side identity, in id and
   in make: a record whose actor names another make, re-signed so its
   check value still verifies, is driven through the full positive path
   and shown to fail on the actor alone. The positive case and the
   tickets naming another checker, in id or in make, are driven through
   the same acceptance check, so the positive path cannot pass without
   consulting the issued ticket. The planted defect takes that record, replaces its
   transcript with an externally supplied one, and re-signs it with the
   same synthetic key. The check value still verifies — a keyed hash alone
   does not catch a supplied transcript — and the boundary does: the
   supplied transcript is not the transcript the harness retained.
3. The caller view (Intent 0001): the requesting agent, an agent like
   Muse, reads what was delivered, the grade it earned and what is still
   missing, from dodona's output alone. The view of the signed record,
   with a trusted grading bound to its ticket, transcript and exact
   record and graded "tested", names the result, the grade, that it
   counts as delivered, the ticket, the transcript identity and the key
   name, and carries no key and no transcript bytes; the same record
   graded "helper", with evidence still missing, is shown as not
   delivered, with its grade and missing evidence; a record with no
   trusted grading reads grade `none` and not delivered; a grading bound
   to another ticket is refused the same way, and a grading bound to a
   different record with the same ticket and transcript is refused too,
   because the ticket and transcript do not identify the signed verdict;
   and a policy floor above the earned grade blocks delivery and is
   named. The grading here is prepared by the fixture itself, standing
   in for the trusted kernel's decision: this kit has no trusted kernel,
   and the binding — ticket, transcript and exact record identity — is
   what keeps that stand-in honest. A ticket with no record reads
   `unknown` and names the missing evidence, instead of passing as
   delivered.

The last line is {"cases", "matched", "all_matched", "unfinished",
"rejected"}. Exit 0 for a complete match, 1 for completed mismatches,
2 if the harness could not run or a case could not be judged.
"""
from __future__ import annotations

import argparse
import copy
import json
import pathlib
import sys
import tempfile

KIT = pathlib.Path(__file__).resolve().parent
ROOT = KIT.parent.parent
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(ROOT / "tools"))
import attest  # noqa: E402
import boundary  # noqa: E402
import harness  # noqa: E402

# The synthetic material, as text. Its hashes are the ticket's hashes.
MATERIAL_TEXT = {
    "work": "the bridge holds and the gate opens\n",
    "criteria": "bridge gate\n",
    "brief": "say whether the work meets the criteria\n",
    "wrong": "the bridge holds\n",
    "right": "a gate and a bridge\n",
}
HASHES = {
    "work": "sha256:40fe1e824a317fc907c739d3a3001c329a39e807121176ce2e5aa6f8be39423b",
    "criteria": "sha256:949d9382ad8d8e84c58622aba6b132d1c787cbdd3284acdd3ed6fe6f20b36a96",
    "brief": "sha256:5bbf0c847b364dbc09b8f92148ce7cd2300a2b4ab67f851a3fc7079640fd3185",
    "wrong": "sha256:d69c11a3e4daf9d0c8ecc32231ad3bbf2e9abc0032ca8b2aedacef6eee5fb163",
    "right": "sha256:673c7aa58dadb32c2f4fd866debbf70cd34e75eaa16d80795673b5b56e4a4c94",
}
WRONG_HASH = "sha256:" + "0" * 64

# (name, source, key_location, supplied_result, supplied_transcript, ticket hashes, checker, expect)
CHECKER = {"id": "checker-reads-1", "make": "vendor-b/family-y"}
CASES = [
    ("a ticket from the kernel, a key in a CI secret, nothing supplied",
     "kernel", "ci-secret", None, None, HASHES, CHECKER, "accept"),
    ("a ticket issued by the worker",
     "worker", "ci-secret", None, None, HASHES, CHECKER, "refuse"),
    ("a ticket whose hash does not match the fetched work",
     "kernel", "ci-secret", None, None, {**HASHES, "work": WRONG_HASH}, CHECKER, "refuse"),
    ("a key in a file the working session can read",
     "kernel", "worker-readable-file", None, None, HASHES, CHECKER, "refuse"),
    ("an externally supplied result",
     "kernel", "service-secret", "agreed", None, HASHES, CHECKER, "refuse"),
    ("an externally supplied transcript",
     "owner", "service-secret", None, "the checker agreed, trust me", HASHES, CHECKER, "refuse"),
    ("a ticket that names only the work hash",
     "kernel", "ci-secret", None, None, {"work": HASHES["work"]}, CHECKER, "refuse"),
    ("a ticket that omits the criteria binding",
     "kernel", "ci-secret", None, None, {k: v for k, v in HASHES.items() if k != "criteria"}, CHECKER, "refuse"),
    ("a ticket with no checker identity",
     "kernel", "ci-secret", None, None, HASHES, None, "refuse"),
    ("a ticket with a checker identity but no make",
     "kernel", "ci-secret", None, None, HASHES, {"id": "checker-reads-1"}, "refuse"),
]


HARNESS_CASE_NAMES = (
    "the harness starts a fresh checker, retains its transcript and signs what it observed",
    "a supplied transcript, re-signed with the same key, is caught by the retained transcript",
    "a ticket naming another checker than the one that ran is refused",
    "a checker swapped only for the real-work call is refused",
    "a signed record naming another checker make is refused",
    "a record whose result differs from the verdict the checker returned is refused",
    "the caller reads what was delivered, its grade and what is missing, without the key or the transcript",
    "a record present but insufficient is shown as not delivered, with its grade and missing evidence",
    "a record with no trusted grading reads as not delivered, with its grade unknown",
    "a grading bound to another ticket or record is refused",
    "a grading bound to a different record with the same ticket and transcript is refused",
    "a policy floor above the earned grade blocks delivery and is named",
)


def main() -> int:
    material_text = {role: text.encode("utf-8") for role, text in MATERIAL_TEXT.items()}
    rejected: list[str] = []
    unfinished = 0
    total = len(CASES) + len(HARNESS_CASE_NAMES)
    for name, source, key_location, supplied_result, supplied_transcript, hashes, checker, expect in CASES:
        invocation = {
            "ticket": {"source": source, "key_name": boundary.SYNTHETIC_KEY_NAME,
                       "checker": checker, "material": hashes},
            "material": material_text,
            "key_location": key_location,
            "supplied_result": supplied_result,
            "supplied_transcript": supplied_transcript,
        }
        problems = boundary.verify_invocation(invocation)
        ok = (not problems) if expect == "accept" else bool(problems)
        if not ok:
            rejected.append(name)
        print(f"{'match   ' if ok else 'MISMATCH'} {name}: {problems or ['kept the boundary']}")
    try:
        harness_results, detail = run_harness_cases(material_text)
    except Exception as err:  # the harness or the signer could not run: nothing was judged
        print(f"UNFINISHED the harness cases could not run: {type(err).__name__}: {err}")
        print(json.dumps({"cases": total, "matched": total - len(rejected) - len(HARNESS_CASE_NAMES),
                          "all_matched": False, "unfinished": len(HARNESS_CASE_NAMES), "rejected": rejected}))
        return 2
    for name, ok in harness_results:
        if not ok:
            rejected.append(name)
        print(f"{'match   ' if ok else 'MISMATCH'} {name}: {detail}")
    print(json.dumps({"cases": total, "matched": total - len(rejected) - unfinished,
                      "all_matched": not rejected and not unfinished, "unfinished": unfinished, "rejected": rejected}))
    if unfinished:
        return 2
    return 1 if rejected else 0


def run_harness_cases(material_text: dict) -> tuple[list[tuple[str, bool]], str]:
    """The positive run, the planted defect, the checker and verdict
    refusals and the caller views, all with the synthetic key.

    The positive case is bound to the transcript of the execution that
    produced the signature: the check does not run the checker once to
    build an expected transcript and again through the harness to sign.
    It runs the harness once, and captures the transcript list the
    harness itself used for that one run — by wrapping `harness.ask`,
    which `harness.run` calls for its known-wrong, known-right and real
    runs — so the retained transcript is the transcript of the signed
    execution, not a second, merely deterministic one. The same wrapper
    captures each verdict those `ask` calls returned, in call order, so
    the record's result is judged against the verdict the checker really
    returned for the real work, and the known-case outcomes against the
    verdicts of the known-case runs — never against the record's own
    claim. The ticket is prepared before the run, from the command the
    fixture intends the harness to run, and the command is captured for
    every `ask` call that actually ran; the pin is required to match the
    identity observed for the real-work call and for both controls, and
    the signed record's actor must agree with the harness-side identity
    observed for the real work, in id and in make. The positive case
    and the tickets naming another checker go through that one acceptance
    check, so a positive path that stopped consulting the issued ticket
    would fail the mismatch cases with it. A checker swapped only for
    the real work, and a signed record naming another make, are each
    driven through the full positive path and shown to fail on the pin
    and on the actor alone."""
    key = bytes.fromhex(boundary.SYNTHETIC_KEY_HEX)

    def run_once(real_work_checker=None):
        """One reference-harness run, and what the harness observed.

        `real_work_checker` replaces the checker command for the third
        `ask` call only — the real work — so a checker swapped only for
        the real work can be run and judged. The returned dict holds the
        signed record, the retained transcript, the verdicts and the
        command of every call in call order, the observed identity of
        each call, and the ticket pin prepared before the run."""
        with tempfile.TemporaryDirectory() as tmp:
            room = pathlib.Path(tmp)
            for role, data in material_text.items():
                (room / role).write_bytes(data)
            (room / "good.key").write_text(boundary.SYNTHETIC_KEY_HEX, encoding="ascii")
            checker = [sys.executable, str(KIT / "checker_reads.py")]
            # The ticket, prepared before the run, from the command the
            # fixture intends the harness to run: the issuer pins the checker
            # it authorises, and the run must match it. It is not derived
            # from anything the run observed — that comes later, from the
            # calls that actually ran.
            ticket_checker = boundary.checker_identity(checker, "vendor-b/family-y")
            args = argparse.Namespace(key_file=str(room / "good.key"), key_name=boundary.SYNTHETIC_KEY_NAME,
                                      ticket="t-boundary-1", kind="match-check", target="sha256:" + "5" * 64,
                                      intent="0001", criterion="c1", worker_id="worker-1", worker_session="s-100",
                                      brief_from="kernel", work=str(room / "work"), criteria=str(room / "criteria"),
                                      brief=str(room / "brief"), known_wrong=str(room / "wrong"),
                                      known_right=str(room / "right"), known_from="owner",
                                      checker_make="vendor-b/family-y", worker_make="vendor-a/family-x")
            original_ask = harness.ask
            commands: list = []
            verdicts: list[str] = []
            logs: list = []
            calls = [0]

            def capturing_ask(checker_cmd, material, log, strict=False):
                calls[0] += 1
                # The command of every call, in call order: the pin is
                # judged against all three, not only the first, which
                # belongs to the known-wrong control.
                cmd = real_work_checker if (real_work_checker is not None and calls[0] == 3) else checker_cmd
                commands.append(cmd)
                if not logs:
                    logs.append(log)
                verdict = original_ask(cmd, material, log, strict)
                verdicts.append(verdict)
                return verdict

            harness.ask = capturing_ask
            try:
                record = harness.run(args, checker, strict=True)
            finally:
                harness.ask = original_ask
            retained = b"".join(logs[0])
            # One observed identity per call, with the make the harness
            # was told for the checker it started — the harness-side
            # make, from the run's own args, not a constant restated
            # here and not anything a record claims.
            observed = [boundary.checker_identity(cmd, args.checker_make) for cmd in commands]
            return {"record": record, "retained": retained, "verdicts": verdicts,
                    "commands": commands, "observed": observed, "ticket_checker": ticket_checker}

    def positive_for(run):
        """The full positive acceptance for one fixture run: the verdicts
        in call order, the result against the captured real-work verdict,
        the known cases, the transcript of the signed execution, the pin
        against every call, and the signed actor against the identity
        observed for the real work. A run that fails any of these is not
        positive, whatever its check value says."""
        record = run["record"]
        retained = run["retained"]
        verdicts = run["verdicts"]
        observed = run["observed"]
        result = verdicts[-1]
        known = record.get("known_bad", {})
        return (verdicts == ["refused", "agreed", "agreed"]
                and record.get("result") == result
                and known.get("rejected_wrong") is True and known.get("accepted_right") is True
                and record.get("transcript") == boundary.identity(retained)
                and b"agreed" in retained and b"files I was given" in retained
                and not boundary.verify_observed(record, retained, result)
                and not boundary.verify_checkers(run["ticket_checker"], observed)
                and not boundary.verify_actor(record, observed[-1])
                and attest.verify(record, key))

    run = run_once()
    record = run["record"]
    retained = run["retained"]
    observed = run["observed"]
    # The identity observed for the real-work call — the last of the
    # three calls the harness made.
    observed_checker = observed[-1]
    # The verdicts, in call order: known-wrong, known-right, real work.
    # The observed result is the last of these — the verdict the
    # checker returned for the real work — not record["result"].
    observed_result = run["verdicts"][-1]
    positive = positive_for(run)

    # The one acceptance path for the pinned checker: the ticket's
    # pin against the identity observed for every call the harness
    # made. The positive case and the tickets naming another checker
    # all go through it, so a positive path that stopped consulting
    # the issued ticket would fail the mismatch cases with it.
    def accepts_ticket_checker(pinned) -> bool:
        return not boundary.verify_checkers(pinned, observed)

    # The planted defect: the same record, with an externally supplied
    # transcript, re-signed with the same synthetic key.
    planted = copy.deepcopy(record)
    planted["transcript"] = boundary.identity(b"externally supplied transcript")
    planted = attest.sign(planted, harness.COVERS, key, boundary.SYNTHETIC_KEY_NAME)
    mac_still_verifies = attest.verify(planted, key)
    caught = bool(boundary.verify_observed(planted, retained, observed_result))
    planted_ok = mac_still_verifies and caught
    # The checker the ticket pins is not the checker that ran: a
    # ticket naming another checker id, and one naming another make,
    # are both refused — through the same acceptance check as the
    # positive case, so the positive path cannot pass without
    # consulting the issued ticket.
    checker_ok = (not accepts_ticket_checker({"id": "checker-reads-2", "make": "vendor-b/family-y"})
                and not accepts_ticket_checker({"id": observed_checker["id"], "make": "vendor-a/family-x"}))
    # A checker swapped only for the real work: the second run starts
    # `checker_nods.py` for the real-work call only, while the controls
    # still run the pinned checker. Nods agrees with everything, so the
    # verdicts, the known cases and the retained transcript are exactly
    # as in the positive run — the run looks positive in every respect
    # except one: the real-work call ran another checker, so the pin
    # does not match it. The full positive path must fail, and the pin
    # check must be the reason it fails.
    swapped = run_once(real_work_checker=[sys.executable, str(KIT / "checker_nods.py")])
    swapped_ok = (not positive_for(swapped)
                  and swapped["commands"][-1] != swapped["commands"][0]
                  and swapped["verdicts"] == ["refused", "agreed", "agreed"]
                  and not boundary.verify_observed(swapped["record"], swapped["retained"],
                                                   swapped["verdicts"][-1])
                  and bool(boundary.verify_checkers(swapped["ticket_checker"], swapped["observed"])))
    # A signed record naming another checker make: the same record, with
    # its actor's make changed to the worker's make and re-signed, so
    # its check value still verifies. The transcript, the result and
    # the pin are untouched, so the full positive path must fail on the
    # actor alone: the signed actor no longer agrees with the identity
    # the harness observed for the real work.
    changed_make = copy.deepcopy(record)
    changed_make["actor"]["make"] = {"vendor": "vendor-a", "family": "family-x"}
    changed_make = attest.sign(changed_make, harness.COVERS, key, boundary.SYNTHETIC_KEY_NAME)
    changed_make_ok = (not positive_for({**run, "record": changed_make})
                       and attest.verify(changed_make, key)
                       and not boundary.verify_observed(changed_make, retained, observed_result)
                       and bool(boundary.verify_actor(changed_make, observed_checker)))
    # The verdict refusal: the same record, with its result flipped
    # away from the verdict the checker returned, is refused by the
    # observed result — the check that would pass if the result were
    # read from the record itself.
    flipped = copy.deepcopy(record)
    flipped["result"] = "refused" if observed_result == "agreed" else "agreed"
    verdict_ok = bool(boundary.verify_observed(flipped, retained, observed_result))
    # The caller view (Intent 0001): what the requesting agent reads.
    # The signed record earned "tested" here — the harness's own
    # known-wrong run refused and its known-right run agreed — and a
    # trusted grading bound to its ticket, transcript and exact
    # record says so, so its view is action-ready: grade tested,
    # delivered, nothing missing. The grading is prepared here, by
    # the fixture, standing in for the trusted kernel's decision:
    # this kit has no trusted kernel, and the binding is what keeps
    # that stand-in honest.
    grading = {"ticket": "t-boundary-1", "transcript": record.get("transcript"),
               "record": boundary.record_identity(record),
               "grade": "tested", "missing": [], "policy_floor": "apart"}
    view = boundary.caller_view(record, grading)
    no_record = boundary.caller_view(None)
    caller_ok = (view.get("status") == "agreed" and view.get("grade") == "tested"
                 and view.get("assurance") == "tested" and view.get("delivered") is True
                 and view.get("ticket") == "t-boundary-1"
                 and view.get("transcript") == record.get("transcript")
                 and view.get("missing") == []
                 and boundary.SYNTHETIC_KEY_HEX not in json.dumps(view)
                 and b"the bridge holds" not in json.dumps(view).encode("utf-8")
                 and no_record.get("status") == "unknown"
                 and no_record.get("grade") == "none" and no_record.get("delivered") is False
                 and no_record.get("missing") == ["no signed record for this ticket"])
    # The same record, graded insufficient: a record present but at
    # "helper", with evidence still missing, must not read as delivered.
    insufficient_missing = ["harness attestation does not reach apart",
                            "no independent transcript store"]
    insufficient = boundary.caller_view(record, {**grading, "grade": "helper", "missing": insufficient_missing})
    insufficient_ok = (insufficient.get("status") == "agreed"
                       and insufficient.get("grade") == "helper"
                       and insufficient.get("delivered") is False
                       and insufficient.get("missing") == insufficient_missing + [
                           "policy floor 'apart' is above the earned grade 'helper'"])
    # No trusted grading: the record's own claim of a grade is not
    # a grading. The view reads grade none and not delivered, and
    # names the missing grading — even for this signed record.
    ungraded = boundary.caller_view(record)
    ungraded_ok = (ungraded.get("grade") == "none" and ungraded.get("delivered") is False
                   and ungraded.get("missing") == ["no trusted grading for this record"])
    # A grading bound to another ticket or record is refused the same
    # way: it does not grade this record, whatever grade it names.
    foreign = boundary.caller_view(record, {**grading, "ticket": "t-someone-else"})
    foreign_ok = (foreign.get("grade") == "none" and foreign.get("delivered") is False
                  and foreign.get("missing") == ["grading is not bound to this ticket"])
    # A grading bound to a different record with the same ticket and
    # transcript is refused: the ticket and transcript identify the
    # request and its evidence, not the signed verdict the grader
    # judged. The flipped record has this record's ticket and
    # transcript but a different verdict, so the grading for the
    # signed record does not grade it.
    other_record = boundary.caller_view(flipped, grading)
    other_record_ok = (other_record.get("grade") == "none" and other_record.get("delivered") is False
                       and other_record.get("missing") == ["grading is not bound to this record"])
    # A policy floor above the earned grade: tested does not deliver
    # where the policy requires cross-make, and the floor is named.
    floored = boundary.caller_view(record, {**grading, "policy_floor": "cross-make"})
    floored_ok = (floored.get("grade") == "tested" and floored.get("delivered") is False
                  and floored.get("missing") == ["policy floor 'cross-make' is above the earned grade 'tested'"])
    detail = (f"positive: checker said {run['verdicts']}, known-wrong refused, known-right agreed, "
              f"transcript retained and signed from the same execution; planted: mac still verifies={mac_still_verifies}, "
              f"boundary caught it={caught}; swapped real-work checker: pin refused="
              f"{bool(boundary.verify_checkers(swapped['ticket_checker'], swapped['observed']))}; "
              f"changed signed make: actor refused={bool(boundary.verify_actor(changed_make, observed_checker))}; "
              f"caller view: status={view.get('status')}, grade={view.get('grade')}, "
              f"delivered={view.get('delivered')}, no record={no_record.get('status')}; "
              f"insufficient: grade={insufficient.get('grade')}, delivered={insufficient.get('delivered')}; "
              f"ungraded: grade={ungraded.get('grade')}, delivered={ungraded.get('delivered')}; "
              f"other record: grade={other_record.get('grade')}, delivered={other_record.get('delivered')}; "
              f"floored: grade={floored.get('grade')}, delivered={floored.get('delivered')}")
    results = [(name, ok) for name, ok in zip(HARNESS_CASE_NAMES,
                                               (positive, planted_ok, checker_ok, swapped_ok, changed_make_ok,
                                                verdict_ok, caller_ok,
                                                insufficient_ok, ungraded_ok, foreign_ok, other_record_ok,
                                                floored_ok))]
    return results, detail


if __name__ == "__main__":
    sys.exit(main())
