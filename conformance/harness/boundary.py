"""The boundary a harness the working agent cannot reach must keep.

Part of the conformance kit (decision 0046). This is a specification in
code, not a harness implementation: it says what a harness invocation must
show before anything it signs can count above `helper`, and it refuses
anything else. It uses only the standard library and only synthetic
material: the key named here is the kit's fixture key, public by design
and worth nothing, and the transcripts it checks are synthetic.

A harness invocation is a dict with:

    ticket: {"source": "kernel" or "owner", "key_name": str,
             "checker": {"id": str, "make": str},
             "material": {role: "sha256:..."}}
    material: {role: bytes}  -- the material the harness itself fetched
    key_location: "ci-secret" or "service-secret"
    supplied_result: a result handed to the harness, or None
    supplied_transcript: a transcript handed to the harness, or None

The ticket must bind every role in REQUIRED_TICKET_ROLES, by hash, and
must pin the checker identity: a ticket that names only the work, or
that names no checker, is refused, however good its hashes are.
`verify_invocation` returns the list of problems; an empty list means the
invocation keeps the boundary. A supplied result or transcript is always
a problem: the harness signs only what it observed, never what it was
handed. `verify_observed` checks a signed record against the transcript
the harness retained and the result its own checker run gave. `caller_view`
is what the requesting agent may read (Intent 0001): the result, the
grade the kernel gave the record, whether that counts as delivered, the
ticket, the transcript identity and the key name, and the missing evidence
— when there is no record, and when a record is present but its grade is
too low or evidence is still missing — never the key or the transcript bytes.
"""
from __future__ import annotations

import hashlib

# The kit's fixture key, public by design and worth nothing. It is the
# same value the acts scenarios use under the name "harness-1".
SYNTHETIC_KEY_HEX = "6b65792d666f722d7468652d6b69742d6f6e6c792d6e6f742d612d736563726574"
SYNTHETIC_KEY_NAME = "harness-1"

# The only places a signing key may live. A file the working session can
# read, the repository, the checker's environment and a log are not here.
KEY_LOCATIONS_OUT_OF_REACH = {"ci-secret", "service-secret"}

# Who may issue a ticket. Never the worker, and never the requesting agent
# when that agent is also the worker whose work is being judged.
TICKET_SOURCES = {"kernel", "owner"}

# Every role the checker receives. A ticket must bind all of them, by
# hash, and pin the checker identity: the work alone is not a binding.
REQUIRED_TICKET_ROLES = ("work", "criteria", "brief", "wrong", "right")

# Grades a kernel may give a signed record (decision 0024). "none" is
# what a ticket with no signed record earns.
GRADES = ("self", "helper", "apart", "tested", "cross-make", "credentialed")
DELIVERED_GRADES = ("apart", "tested", "cross-make", "credentialed")


def identity(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def verify_ticket(ticket: dict, material: dict) -> list[str]:
    """The ticket must come from the kernel or the owner, pin the checker
    identity, and bind every role in REQUIRED_TICKET_ROLES by hash to the
    material the harness itself fetched. An omitted required binding is a
    refusal, even when every hash the ticket does name matches: a ticket
    that names only the work leaves the criteria unbound, and a ticket
    that names no checker leaves who judged it unbound."""
    problems: list[str] = []
    if not isinstance(ticket, dict):
        return ["ticket is not an object"]
    source = ticket.get("source")
    if source not in TICKET_SOURCES:
        problems.append(f"ticket source {source!r} is not kernel or owner")
    if not ticket.get("key_name"):
        problems.append("ticket names no key")
    checker = ticket.get("checker")
    if not isinstance(checker, dict) or not checker.get("id") or not checker.get("make"):
        problems.append("ticket names no checker identity")
    named = ticket.get("material")
    if not isinstance(named, dict) or not named:
        problems.append("ticket names no material")
        return problems
    for role in REQUIRED_TICKET_ROLES:
        if role not in named:
            problems.append(f"ticket omits required binding {role!r}")
    for role, wanted in named.items():
        if role not in material:
            problems.append(f"ticket names material {role!r} the harness did not fetch")
        elif identity(material[role]) != wanted:
            problems.append(f"ticket hash for {role!r} does not match the fetched material")
    return problems


def verify_key_location(location: str) -> list[str]:
    if location not in KEY_LOCATIONS_OUT_OF_REACH:
        return [f"key location {location!r} is reachable by the working agent"]
    return []


def verify_supplied(supplied_result, supplied_transcript) -> list[str]:
    """Anything handed to the harness to sign is refused, not signed."""
    problems: list[str] = []
    if supplied_result is not None:
        problems.append("a supplied result is never signed")
    if supplied_transcript is not None:
        problems.append("a supplied transcript is never signed")
    return problems


def verify_observed(record: dict, retained_transcript: bytes, observed_result: str) -> list[str]:
    """A signed record must say only what the harness observed: its
    transcript must be the identity of the transcript the harness retained,
    and its result must be the result its own checker run gave. This is
    what catches a record that was re-signed with the same key: the check
    value still verifies, but the transcript it names was never retained."""
    problems: list[str] = []
    if not isinstance(record, dict):
        return ["record is not an object"]
    if record.get("transcript") != identity(retained_transcript):
        problems.append("record transcript is not the transcript the harness retained")
    if record.get("result") != observed_result:
        problems.append("record result is not the result the harness observed")
    return problems


def verify_invocation(invocation: dict) -> list[str]:
    """All of the boundary, for one invocation, before anything is signed."""
    if not isinstance(invocation, dict):
        return ["invocation is not an object"]
    problems: list[str] = []
    problems += verify_ticket(invocation.get("ticket", {}), invocation.get("material", {}))
    problems += verify_key_location(invocation.get("key_location", ""))
    problems += verify_supplied(invocation.get("supplied_result"), invocation.get("supplied_transcript"))
    return problems


def caller_view(record, grade=None, missing=None) -> dict:
    """What the requesting agent may read, and nothing else (Intent 0001).

    The caller is an agent like Muse: it asks whether what was defined was
    built and delivered, and how sure that is, and it must be able to act
    on the answer from dodona's output alone. So the view names what was
    delivered (the record's result), the assurance it earned (the grade
    the kernel gave the record, carried here as `grade` and `assurance`),
    whether that counts as delivered, and what evidence is still missing.
    A record present but insufficient — a low grade, or missing evidence —
    is shown as such, with `delivered` False, and is never read as a pass:
    the raw verdict alone is not an action-ready answer. The view carries
    identities only — the ticket, the transcript identity, the key name —
    never the key, never the transcript bytes, never anything that would
    let the caller forge the next record. A record the caller cannot read
    without the key is not a status the caller can act on.

    `grade` and `missing` are the kernel's grading of this record. When
    they are not given, they are read from the record itself, defaulting
    to `helper` and no missing evidence — the grade a bare signed record
    earns with nothing vouching for it beyond the harness's word."""
    if record is None or not isinstance(record, dict):
        return {"status": "unknown", "grade": "none", "assurance": "none",
                "delivered": False, "ticket": None, "transcript": None,
                "key_name": None, "missing": ["no signed record for this ticket"]}
    if grade is None:
        grade = record.get("grade", "helper")
    if missing is None:
        missing = record.get("missing", [])
    missing = list(missing)
    delivered = record.get("result") == "agreed" and grade in DELIVERED_GRADES and not missing
    attestation = record.get("attestation") if isinstance(record.get("attestation"), dict) else {}
    return {"status": record.get("result"), "grade": grade, "assurance": grade,
            "delivered": delivered, "ticket": record.get("ticket"),
            "transcript": record.get("transcript"),
            "key_name": attestation.get("key"), "missing": missing}
