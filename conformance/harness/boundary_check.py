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
   expected one. The planted defect takes that record, replaces its transcript
   with an externally supplied one, and re-signs it with the same synthetic
   key. The check value still verifies — a keyed hash alone does not catch
   a supplied transcript — and the boundary does: the supplied transcript
   is not the transcript the harness retained.
3. The caller view (Intent 0001): the requesting agent, an agent like
   Muse, reads what was delivered, the grade it earned and what is still
   missing, from dodona's output alone. The view of the signed record,
   graded "tested" by its own known-case runs, names the result, the grade,
   that it counts as delivered, the ticket, the transcript identity and
   the key name, and carries no key and no transcript bytes; the same
   record graded "helper", with evidence still missing, is shown as not
   delivered, with its grade and missing evidence; and a ticket with no
   record reads `unknown` and names the missing evidence, instead of
   passing as delivered.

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


def main() -> int:
    material_text = {role: text.encode("utf-8") for role, text in MATERIAL_TEXT.items()}
    rejected: list[str] = []
    unfinished = 0
    total = len(CASES) + 4  # the data cases, the positive run, the planted defect, the graded caller view and the insufficient-record view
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
        positive_ok, planted_ok, caller_ok, insufficient_ok, detail = run_harness_cases(material_text)
    except Exception as err:  # the harness or the signer could not run: nothing was judged
        print(f"UNFINISHED the harness cases could not run: {type(err).__name__}: {err}")
        print(json.dumps({"cases": total, "matched": total - len(rejected) - 4,
                          "all_matched": False, "unfinished": 4, "rejected": rejected}))
        return 2
    for name, ok in (("the harness starts a fresh checker, retains its transcript and signs what it observed", positive_ok),
                     ("a supplied transcript, re-signed with the same key, is caught by the retained transcript", planted_ok),
                     ("the caller reads what was delivered, its grade and what is missing, without the key or the transcript", caller_ok),
                     ("a record present but insufficient is shown as not delivered, with its grade and missing evidence", insufficient_ok)):
        if not ok:
            rejected.append(name)
        print(f"{'match   ' if ok else 'MISMATCH'} {name}: {detail}")
    print(json.dumps({"cases": total, "matched": total - len(rejected) - unfinished,
                      "all_matched": not rejected and not unfinished, "unfinished": unfinished, "rejected": rejected}))
    if unfinished:
        return 2
    return 1 if rejected else 0


def run_harness_cases(material_text: dict) -> tuple[bool, bool, bool, bool, str]:
    """The positive run, the planted defect and the caller views, all with the synthetic key.

    The positive case is bound to the transcript of the execution that
    produced the signature: the check does not run the checker once to
    build an expected transcript and again through the harness to sign.
    It runs the harness once, and captures the transcript list the
    harness itself used for that one run — by wrapping `harness.ask`,
    which `harness.run` calls for its known-wrong, known-right and real
    runs — so the retained transcript is the transcript of the signed
    execution, not a second, merely deterministic one."""
    key = bytes.fromhex(boundary.SYNTHETIC_KEY_HEX)
    with tempfile.TemporaryDirectory() as tmp:
        room = pathlib.Path(tmp)
        for role, data in material_text.items():
            (room / role).write_bytes(data)
        (room / "good.key").write_text(boundary.SYNTHETIC_KEY_HEX, encoding="ascii")
        checker = [sys.executable, str(KIT / "checker_reads.py")]
        args = argparse.Namespace(key_file=str(room / "good.key"), key_name=boundary.SYNTHETIC_KEY_NAME,
                                  ticket="t-boundary-1", kind="match-check", target="sha256:" + "5" * 64,
                                  intent="0001", criterion="c1", worker_id="worker-1", worker_session="s-100",
                                  brief_from="kernel", work=str(room / "work"), criteria=str(room / "criteria"),
                                  brief=str(room / "brief"), known_wrong=str(room / "wrong"),
                                  known_right=str(room / "right"), known_from="owner",
                                  checker_make="vendor-b/family-y", worker_make="vendor-a/family-x")
        original_ask = harness.ask
        captured: dict[str, list] = {}

        def capturing_ask(checker_cmd, material, log, strict=False):
            captured.setdefault("log", log)
            return original_ask(checker_cmd, material, log, strict)

        harness.ask = capturing_ask
        try:
            record = harness.run(args, checker, strict=True)
        finally:
            harness.ask = original_ask
        retained = b"".join(captured["log"])
        observed = record.get("result")
        known = record.get("known_bad", {})
        positive = (observed == "agreed"
                    and known.get("rejected_wrong") is True and known.get("accepted_right") is True
                    and record.get("transcript") == boundary.identity(retained)
                    and b"agreed" in retained and b"files I was given" in retained
                    and not boundary.verify_observed(record, retained, observed)
                    and attest.verify(record, key))
        # The planted defect: the same record, with an externally supplied
        # transcript, re-signed with the same synthetic key.
        planted = copy.deepcopy(record)
        planted["transcript"] = boundary.identity(b"externally supplied transcript")
        planted = attest.sign(planted, harness.COVERS, key, boundary.SYNTHETIC_KEY_NAME)
        mac_still_verifies = attest.verify(planted, key)
        caught = bool(boundary.verify_observed(planted, retained, observed))
        # The caller view (Intent 0001): what the requesting agent reads.
        # The signed record earned "tested" here — the harness's own
        # known-wrong run refused and its known-right run agreed — so its
        # view is action-ready: grade tested, delivered, nothing missing.
        view = boundary.caller_view(record, grade="tested")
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
        insufficient = boundary.caller_view(record, grade="helper", missing=insufficient_missing)
        insufficient_ok = (insufficient.get("status") == "agreed"
                           and insufficient.get("grade") == "helper"
                           and insufficient.get("delivered") is False
                           and insufficient.get("missing") == insufficient_missing)
        detail = (f"positive: checker said {observed}, known-wrong refused, known-right agreed, "
                  f"transcript retained and signed from the same execution; planted: mac still verifies={mac_still_verifies}, "
                  f"boundary caught it={caught}; caller view: status={view.get('status')}, grade={view.get('grade')}, "
                  f"delivered={view.get('delivered')}, no record={no_record.get('status')}; "
                  f"insufficient: grade={insufficient.get('grade')}, delivered={insufficient.get('delivered')}")
        return positive, (mac_still_verifies and caught), caller_ok, insufficient_ok, detail


if __name__ == "__main__":
    sys.exit(main())
