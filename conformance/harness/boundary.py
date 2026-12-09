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
the harness retained and the result its own checker run gave — the result
must come from the verdicts the harness's own `ask` calls returned, never
from the record being checked, or the comparison is the record agreeing
with itself. `verify_checker` compares the checker the ticket pins with
the checker that actually ran on one call, and `verify_checkers` requires
that comparison to hold for every call the harness made — the known-wrong
and known-right controls and the real work — so a checker swapped only
for the real work is refused even when its verdict is the same as the
pinned checker's. `verify_actor` checks the signed record's actor
against the identity the harness observed for the real work, in id and
in make: the actor the harness itself recorded for the execution it
started is the identity the record must agree with, so a record whose
actor names another make is refused even though its check value still
verifies. `caller_view` is what the
requesting agent may read (Intent 0001): the result, the grade the kernel
gave the record, whether that counts as delivered, the ticket, the
transcript identity and the key name, and the missing evidence — when
there is no record, and when a record is present but its grade is too low
or evidence is still missing — never the key or the transcript bytes.
Delivery rests on a separate grading result from the trusted kernel,
bound to the ticket, the transcript and the exact record: a grade read
from the record itself is the record grading itself, so without that
grading the view reads `none` and not delivered, and a policy floor
above the earned grade blocks delivery. The ticket and transcript
identify the request and its evidence, not the signed verdict or the
other signed fields the grader judged, so the grading is bound to the
record's identity too: a grading for one record never carries to a
different record for the same ticket and transcript.
"""
from __future__ import annotations

import hashlib
import json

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
# what a ticket with no signed record earns. The order is the order of
# assurance: a policy floor is a grade in this order, and a record earns
# delivery only at or above the floor.
GRADES = ("self", "helper", "apart", "tested", "cross-make", "credentialed")
GRADE_RANK = {grade: rank for rank, grade in enumerate(GRADES)}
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


def _make_name(make) -> str | None:
    """A checker make as "vendor/family", whether it arrives as that
    string (a ticket, or what the harness was told) or as the record's
    {"vendor": ..., "family": ...} mapping."""
    if isinstance(make, str):
        return make or None
    if isinstance(make, dict):
        vendor, family = make.get("vendor"), make.get("family")
        if vendor and family:
            return f"{vendor}/{family}"
    return None


def checker_identity(checker_cmd, checker_make) -> dict:
    """The identity of the checker that ran, as the harness observes it.

    The id is the identity tools/harness.py gives the checker it started:
    "checker-" plus the first twelve hex digits of the hash of the checker
    command, as JSON. The make is the make the harness was told for the
    checker it started, as "vendor/family" — the harness-side make, what
    the harness was told when it started the checker, never what any
    record claims the checker's make was. A ticket pins a checker by this
    identity; the pin is only a name until it is compared with what ran
    on every call the harness made."""
    return {"id": "checker-" + hashlib.sha256(json.dumps(checker_cmd).encode("utf-8")).hexdigest()[:12],
            "make": checker_make or None}


def verify_checker(ticket_checker, observed_checker) -> list[str]:
    """The checker the ticket pins must be the checker that actually ran
    on this one call.

    Requiring a nonempty id and make at issue time does not do this: the
    invocation that runs can name any checker command, and the pin is
    never consulted. So the pin is compared here, after the run, with the
    identity the harness observed — the command it started on this call
    and the make it was told for it. A ticket naming one checker and an
    execution naming another is refused, in id or in make. One call is
    not the run: use `verify_checkers` to require this of every call the
    harness made, so a checker swapped only for the real work does not
    pass on the strength of the controls."""
    if not isinstance(observed_checker, dict) or not observed_checker.get("id"):
        return ["no checker was observed running"]
    if not isinstance(ticket_checker, dict) or not ticket_checker.get("id") or not ticket_checker.get("make"):
        return ["ticket names no checker identity"]
    problems: list[str] = []
    if ticket_checker.get("id") != observed_checker.get("id"):
        problems.append(f"ticket pins checker {ticket_checker.get('id')!r} "
                        f"but the checker that ran was {observed_checker.get('id')!r}")
    if _make_name(ticket_checker.get("make")) != _make_name(observed_checker.get("make")):
        problems.append(f"ticket pins checker make {_make_name(ticket_checker.get('make'))!r} "
                        f"but the checker that ran was make {_make_name(observed_checker.get('make'))!r}")
    return problems


def verify_checkers(ticket_checker, observed_checkers) -> list[str]:
    """The checker the ticket pins must be the checker that actually ran,
    on every call the harness made.

    The harness starts the checker three times: the known-wrong control,
    the known-right control, and the real work. Comparing the pin with
    only the first call leaves the other two unchecked: a checker swapped
    only for the real work, whose verdict is the same as the pinned
    checker's, would pass on the strength of the controls. So the pin is
    compared with the identity observed for each call, in call order, and
    any call naming another checker, in id or in make, is refused."""
    if not isinstance(observed_checkers, list) or not observed_checkers:
        return ["no checker was observed running"]
    problems: list[str] = []
    for observed in observed_checkers:
        problems += verify_checker(ticket_checker, observed)
    return problems


def verify_actor(record: dict, observed_checker) -> list[str]:
    """The signed record's actor must be the checker the harness observed
    for the real work.

    The harness records the actor itself, for the execution it started:
    the id from the command it started and the make it was told. That
    harness-side identity is what the signed record must agree with, in
    id and in make. A record whose actor names another make — re-signed
    so its check value still verifies — is refused: the check value says
    the record was signed, not that the checker it names is the checker
    that ran. The actor's make arrives as a mapping, the observed make
    as "vendor/family"; both are read the same way."""
    if not isinstance(record, dict):
        return ["record is not an object"]
    actor = record.get("actor")
    if not isinstance(actor, dict) or not actor.get("id"):
        return ["record names no actor"]
    if not isinstance(observed_checker, dict) or not observed_checker.get("id"):
        return ["no checker was observed running"]
    problems: list[str] = []
    if actor.get("id") != observed_checker.get("id"):
        problems.append(f"record names actor {actor.get('id')!r} "
                        f"but the checker that ran was {observed_checker.get('id')!r}")
    if _make_name(actor.get("make")) != _make_name(observed_checker.get("make")):
        problems.append(f"record names actor make {_make_name(actor.get('make'))!r} "
                        f"but the checker that ran was make {_make_name(observed_checker.get('make'))!r}")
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
    value still verifies, but the transcript it names was never retained.
    `observed_result` must be a verdict the harness's own `ask` calls
    returned for this execution, captured alongside the transcript — never
    `record["result"]`, which is the field under test and would make this
    the record agreeing with itself."""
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


def record_identity(record: dict) -> str:
    """The identity of one signed record: the hash of its signed content,
    everything except the attestation. The attestation is the check value
    over that content, not part of the content's identity: a record
    re-signed after tampering still differs in content, and a record
    with the same ticket and transcript but a different verdict or other
    signed field is a different record. A grading bound to one record
    must not be read as the grading of another, even for the same ticket
    and transcript."""
    if not isinstance(record, dict):
        return ""
    content = {name: value for name, value in record.items() if name != "attestation"}
    return identity(json.dumps(content, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def verify_grading(grading: dict, record: dict) -> list[str]:
    """A trusted grading must be bound to this ticket, this transcript
    and this exact record.

    A grading is the trusted kernel's policy decision for one record:
    {"ticket": ..., "transcript": ..., "record": ..., "grade": ...,
    "missing": [...], "policy_floor": ...}. Its ticket must be the
    record's ticket and its transcript the record's transcript identity,
    so a grading earned by one request cannot be read as the grading of
    another request — and its record must be the record's identity (see
    `record_identity`), so a grading earned by one record cannot be read
    as the grading of another record for the same ticket and transcript:
    the ticket and transcript identify the request and its evidence, not
    the signed verdict or the other signed fields the grader judged. Its
    grade must be one a kernel can give, and its floor, when named, must
    be one too (an unnamed floor is "apart", the lowest grade that can
    count as delivered)."""
    if not isinstance(grading, dict):
        return ["no trusted grading was supplied"]
    if not isinstance(record, dict):
        return ["record is not an object"]
    problems: list[str] = []
    if grading.get("ticket") != record.get("ticket"):
        problems.append("grading is not bound to this ticket")
    if grading.get("transcript") != record.get("transcript"):
        problems.append("grading is not bound to this transcript")
    if grading.get("record") != record_identity(record):
        problems.append("grading is not bound to this record")
    if grading.get("grade") not in GRADES:
        problems.append(f"grading names grade {grading.get('grade')!r} the kernel cannot give")
    if grading.get("policy_floor", "apart") not in GRADES:
        problems.append(f"grading names policy floor {grading.get('policy_floor')!r} the kernel cannot set")
    if not isinstance(grading.get("missing", []), list):
        problems.append("grading names missing evidence that is not a list")
    return problems


def caller_view(record, grading=None) -> dict:
    """What the requesting agent may read, and nothing else (Intent 0001).

    The caller is an agent like Muse: it asks whether what was defined was
    built and delivered, and how sure that is, and it must be able to act
    on the answer from dodona's output alone. So the view names what was
    delivered (the record's result), the assurance it earned (the grade
    the trusted kernel gave the record, carried here as `grade` and
    `assurance`), whether that counts as delivered, and what evidence is
    still missing. A record present but insufficient — a low grade, or
    missing evidence — is shown as such, with `delivered` False, and is
    never read as a pass: the raw verdict alone is not an action-ready
    answer. The view carries identities only — the ticket, the transcript
    identity, the key name — never the key, never the transcript bytes,
    never anything that would let the caller forge the next record. A
    record the caller cannot read without the key is not a status the
    caller can act on.

    Delivery rests on `grading`, a separate grading result from the
    trusted kernel, bound to this ticket, this transcript and this exact
    record (see `verify_grading`). The grade is never read from the
    record itself:
    a record that names its own grade is grading itself, and a synthetic
    record can claim any grade. With no trusted grading, the view reads
    grade `none` and `delivered` False and names the missing grading;
    with a grading bound to another ticket, transcript or record, it does
    the same and names the broken binding. A policy floor above the earned grade
    blocks delivery and is named in the missing evidence, so a caller
    that needs `cross-make` is not told `tested` delivered it."""
    if record is None or not isinstance(record, dict):
        return {"status": "unknown", "grade": "none", "assurance": "none",
                "delivered": False, "ticket": None, "transcript": None,
                "key_name": None, "missing": ["no signed record for this ticket"]}
    attestation = record.get("attestation") if isinstance(record.get("attestation"), dict) else {}
    base = {"status": record.get("result"), "ticket": record.get("ticket"),
            "transcript": record.get("transcript"), "key_name": attestation.get("key")}
    if grading is None:
        return {**base, "grade": "none", "assurance": "none", "delivered": False,
                "missing": ["no trusted grading for this record"]}
    problems = verify_grading(grading, record)
    if problems:
        return {**base, "grade": "none", "assurance": "none", "delivered": False,
                "missing": problems}
    grade = grading["grade"]
    missing = list(grading.get("missing", []))
    floor = grading.get("policy_floor", "apart")
    if GRADE_RANK[grade] < GRADE_RANK[floor]:
        missing = missing + [f"policy floor {floor!r} is above the earned grade {grade!r}"]
    delivered = record.get("result") == "agreed" and grade in DELIVERED_GRADES and not missing
    return {**base, "grade": grade, "assurance": grade, "delivered": delivered, "missing": missing}
