"""Judge the harness boundary (decision 0046), first slice.

    python conformance/harness/boundary_check.py

It judges three things, with only the kit's synthetic key and transcript:

1. Six boundary cases, inlined below: a ticket from the kernel or the
   owner, with matching hashes and a key in a CI or service secret, is
   accepted; a ticket from the worker, a hash that does not match, a key
   in a file the working session can read, and any externally supplied
   result or transcript are refused.
2. A real harness run and its planted defect. The reference harness really
   starts `checker_reads.py`, first on the known-wrong and known-right
   cases and then on the real work, and signs the result it observed; the
   signed record's transcript is the identity of the transcript this check
   retained. The planted defect takes that record, replaces its transcript
   with an externally supplied one, and re-signs it with the same synthetic
   key. The check value still verifies — a keyed hash alone does not catch
   a supplied transcript — and the boundary does: the supplied transcript
   is not the transcript the harness retained.
3. The caller view (Intent 0001): the requesting agent, an agent like
   Muse, reads what was delivered, and what is still missing, from
   dodona's output alone. The view of the signed record names the result,
   the ticket, the transcript identity and the key name, and carries no
   key and no transcript bytes; the view with no record says `unknown`
   and names the missing evidence, instead of passing as delivered.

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

# (name, source, key_location, supplied_result, supplied_transcript, ticket hashes, expect)
CASES = [
    ("a ticket from the kernel, a key in a CI secret, nothing supplied",
     "kernel", "ci-secret", None, None, HASHES, "accept"),
    ("a ticket issued by the worker",
     "worker", "ci-secret", None, None, HASHES, "refuse"),
    ("a ticket whose hash does not match the fetched work",
     "kernel", "ci-secret", None, None, {**HASHES, "work": WRONG_HASH}, "refuse"),
    ("a key in a file the working session can read",
     "kernel", "worker-readable-file", None, None, HASHES, "refuse"),
    ("an externally supplied result",
     "kernel", "service-secret", "agreed", None, HASHES, "refuse"),
    ("an externally supplied transcript",
     "owner", "service-secret", None, "the checker agreed, trust me", HASHES, "refuse"),
]


def main() -> int:
    material_text = {role: text.encode("utf-8") for role, text in MATERIAL_TEXT.items()}
    rejected: list[str] = []
    unfinished = 0
    total = len(CASES) + 3  # the data cases, the positive run, the planted defect and the caller view
    for name, source, key_location, supplied_result, supplied_transcript, hashes, expect in CASES:
        invocation = {
            "ticket": {"source": source, "key_name": boundary.SYNTHETIC_KEY_NAME, "material": hashes},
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
        positive_ok, planted_ok, caller_ok, detail = run_harness_cases(material_text)
    except Exception as err:  # the harness or the signer could not run: nothing was judged
        print(f"UNFINISHED the harness cases could not run: {type(err).__name__}: {err}")
        print(json.dumps({"cases": total, "matched": total - len(rejected) - 3,
                          "all_matched": False, "unfinished": 3, "rejected": rejected}))
        return 2
    for name, ok in (("the harness starts a fresh checker, retains its transcript and signs what it observed", positive_ok),
                     ("a supplied transcript, re-signed with the same key, is caught by the retained transcript", planted_ok),
                     ("the caller reads what was delivered and what is missing, without the key or the transcript", caller_ok)):
        if not ok:
            rejected.append(name)
        print(f"{'match   ' if ok else 'MISMATCH'} {name}: {detail}")
    print(json.dumps({"cases": total, "matched": total - len(rejected) - unfinished,
                      "all_matched": not rejected and not unfinished, "unfinished": unfinished, "rejected": rejected}))
    if unfinished:
        return 2
    return 1 if rejected else 0


def run_harness_cases(material_text: dict) -> tuple[bool, bool, bool, str]:
    """The positive run, the planted defect and the caller view, all with the synthetic key."""
    key = bytes.fromhex(boundary.SYNTHETIC_KEY_HEX)
    with tempfile.TemporaryDirectory() as tmp:
        room = pathlib.Path(tmp)
        for role, data in material_text.items():
            (room / role).write_bytes(data)
        (room / "good.key").write_text(boundary.SYNTHETIC_KEY_HEX, encoding="ascii")
        checker = [sys.executable, str(KIT / "checker_reads.py")]
        # The transcript this check retains: the harness's own checker runs.
        log: list[bytes] = []
        criteria, brief = material_text["criteria"], material_text["brief"]
        wrong = harness.ask(checker, {"work": material_text["wrong"], "criteria": criteria, "brief": brief}, log, strict=True)
        right = harness.ask(checker, {"work": material_text["right"], "criteria": criteria, "brief": brief}, log, strict=True)
        observed = harness.ask(checker, {"work": material_text["work"], "criteria": criteria, "brief": brief}, log, strict=True)
        retained = b"".join(log)
        args = argparse.Namespace(key_file=str(room / "good.key"), key_name=boundary.SYNTHETIC_KEY_NAME,
                                  ticket="t-boundary-1", kind="match-check", target="sha256:" + "5" * 64,
                                  intent="0001", criterion="c1", worker_id="worker-1", worker_session="s-100",
                                  brief_from="kernel", work=str(room / "work"), criteria=str(room / "criteria"),
                                  brief=str(room / "brief"), known_wrong=str(room / "wrong"),
                                  known_right=str(room / "right"), known_from="owner",
                                  checker_make="vendor-b/family-y", worker_make="vendor-a/family-x")
        record = harness.run(args, checker, strict=True)
        known = record.get("known_bad", {})
        positive = (wrong == "refused" and right == "agreed" and observed == "agreed"
                    and record.get("result") == observed
                    and known.get("rejected_wrong") is True and known.get("accepted_right") is True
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
        view = boundary.caller_view(record)
        no_record = boundary.caller_view(None)
        caller_ok = (view.get("status") == "agreed" and view.get("ticket") == "t-boundary-1"
                     and view.get("transcript") == record.get("transcript")
                     and boundary.SYNTHETIC_KEY_HEX not in json.dumps(view)
                     and b"the bridge holds" not in json.dumps(view).encode("utf-8")
                     and no_record.get("status") == "unknown"
                     and no_record.get("missing") == ["no signed record for this ticket"])
        detail = (f"positive: checker said {observed}, known-wrong {wrong}, known-right {right}, "
                  f"transcript retained and signed; planted: mac still verifies={mac_still_verifies}, "
                  f"boundary caught it={caught}; caller view: status={view.get('status')}, "
                  f"no record={no_record.get('status')}")
        return positive, (mac_still_verifies and caught), caller_ok, detail


if __name__ == "__main__":
    sys.exit(main())
