"""Writes the kit data whose expected values need hashing or keyed checksums.

Stage-0 helper (decision 0023). The expected values in these files come from
the reference encoder in tools/canonical.py and Python's own hashing, never
from a kernel. Run it after changing what it describes; the repository checks
confirm the files on disk are what this script produces.

    python tools/gen_kit_vectors.py          # write the files
    python tools/gen_kit_vectors.py --check  # fail if they differ from what is on disk
"""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import attest as signer  # noqa: E402
import canonical  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT: dict[str, str] = {}


def put(path: str, value) -> None:
    OUT[path] = json.dumps(value, indent=2, ensure_ascii=True) + "\n"


def ident(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------- core keys
def in_their_roles(roles: dict, beside: list) -> dict:
    """The lists of files in the key of a conformance check (decision 0100, rule 5): each is made from path and content, and each is one digest.
    A role is given as its files, each with its path and its text, and `beside` holds the files that only the closure has."""
    lists = dict(roles, closure=[file for files in roles.values() for file in files] + beside)
    return {name: canonical.identity(canonical.sort_set([canonical.identity({"path": path, "identity": ident(text)}) for path, text in files])) for name, files in lists.items()}


def core_keys() -> None:
    base = {"obligation": ident("ob/check-sort"), "kind": "check",
            "inputs": {"specified_by": [ident("spec a")], "targets": [ident("code a")],
                       "closure": canonical.sort_set([ident("code a"), ident("lib b"), ident("spec a")]),
                       "tools": [{"name": "checker", "digest": ident("checker 1")}],
                       "config": ident("bounds 3"), "expect": "holds"},
            "provider": {"name": "example.checker", "version": "1.0.0", "protocol": "0.2"}}
    accept = [("a plain check", base)]

    def one_digest_each(p):
        for name in ("specified_by", "targets", "closure"):
            p["inputs"][name] = canonical.identity(p["inputs"][name])

    def each_file_in_its_role(p):
        p["kind"] = "conformance"
        p["inputs"].update(in_their_roles({"specified_by": [("a.spec", "spec a")], "mapping": [("m.map", "map m")], "targets": [("a.code", "code a")]}, [("b.lib", "lib b")]))
    for name, change in [("the same with a different tool", lambda p: p["inputs"]["tools"].__setitem__(0, {"name": "checker", "digest": ident("checker 2")})),
                         ("the same expecting a violation", lambda p: p["inputs"].__setitem__("expect", "violated")),
                         ("the same from a newer provider", lambda p: p["provider"].__setitem__("version", "1.0.1")),
                         ("the same with one digest for each of its lists", one_digest_each),
                         ("a conformance check with a mapping", each_file_in_its_role)]:
        variant = copy.deepcopy(base)
        change(variant)
        accept.append((name, variant))
    # The same extension is part of the key in inputs and forbidden in provider (issue 237).
    extended = copy.deepcopy(base)
    extended["inputs"]["x-note"] = 1
    accept.append(("an x-note inside the inputs changes the key", extended))
    unsorted = copy.deepcopy(base)
    unsorted["inputs"]["closure"] = list(reversed(unsorted["inputs"]["closure"]))
    repeated = copy.deepcopy(base)
    repeated["inputs"]["closure"] = base["inputs"]["closure"] + base["inputs"]["closure"][:1]
    with_platform = copy.deepcopy(base)
    with_platform["inputs"]["platform"] = {"os": "linux", "arch": "x86_64"}
    put("conformance/vectors/core-key.json", {
        "about": "The core key of an evidence record: the identity of exactly this object under the canonical encoding (protocol/evidence-record.schema.json, core_key_preimage). `accept` gives objects with their key. `reject` gives objects a kernel must refuse to key, with the reason: the arrays specified_by, targets, closure, declared and mapping are sets and must arrive sorted with no repeats, and the platform is not part of the core key. A key made today holds one digest for each of specified_by, targets and closure, the identity of the sorted list (decision 0086); an entry from before holds the lists.",
        "accept": [{"name": n, "preimage": p, "core_key": canonical.identity(p)} for n, p in accept],
        "reject": [{"name": "a set that is not sorted", "preimage": unsorted, "reason": "unsorted-set"},
                   {"name": "a set with a repeated member", "preimage": repeated, "reason": "unsorted-set"},
                   {"name": "a platform inside the core key", "preimage": with_platform, "reason": "platform-in-core-key"}]})
    # More refusals. Every set is checked, a pair is enough to be out of order, and a repeat anywhere is refused.
    more = []
    for name in ("specified_by", "targets", "closure", "declared", "mapping"):
        pair = canonical.sort_set([ident("code a"), ident("lib b")])
        descending = copy.deepcopy(base)
        descending["inputs"][name] = list(reversed(pair))
        more.append({"name": f"{name}: two members in descending order", "preimage": descending, "reason": "unsorted-set"})
        twice = copy.deepcopy(base)
        twice["inputs"][name] = [pair[0], pair[0]]
        more.append({"name": f"{name}: a member given twice", "preimage": twice, "reason": "unsorted-set"})
    null_platform = copy.deepcopy(base)
    null_platform["inputs"]["platform"] = None
    top_platform = dict(copy.deepcopy(base), platform={"os": "linux", "arch": "x86_64"})
    top_null = dict(copy.deepcopy(base), platform=None)
    more += [{"name": "a null platform inside the inputs is still a platform", "preimage": null_platform, "reason": "platform-in-core-key"},
             {"name": "a platform at the top level", "preimage": top_platform, "reason": "platform-in-core-key"},
             {"name": "a null platform at the top level", "preimage": top_null, "reason": "platform-in-core-key"},
             {"name": "a field at the top level that the definition does not have", "preimage": dict(copy.deepcopy(base), extra=1), "reason": "unknown-field"}]
    # One refusal for each other object the schema closes (protocol/evidence-record.schema.json: inputs, provider,
    # a tool entry, an artifact entry), and the top level with an x- name, which the preimage definition does not open.
    def closed(change):
        variant = copy.deepcopy(base)
        change(variant)
        return variant
    more += [{"name": "a field at the top level named with an x- prefix", "preimage": dict(copy.deepcopy(base), **{"x-note": 1}), "reason": "unknown-field"},
             {"name": "a field inside the inputs that the schema does not have", "preimage": closed(lambda p: p["inputs"].__setitem__("bogus", 1)), "reason": "unknown-field"},
             {"name": "a field inside the provider that the definition does not have", "preimage": closed(lambda p: p["provider"].__setitem__("extra", 1)), "reason": "unknown-field"},
             {"name": "an x-note inside the provider", "preimage": closed(lambda p: p["provider"].__setitem__("x-note", 1)), "reason": "unknown-field"},
             {"name": "a field inside a tool entry that the schema does not have", "preimage": closed(lambda p: p["inputs"]["tools"][0].__setitem__("extra", 1)), "reason": "unknown-field"},
             {"name": "a field inside an artifact entry that the schema does not have",
              "preimage": closed(lambda p: p["inputs"].__setitem__("artifacts", [{"artifact": ident("artifact a"), "produced_by_core_key": ident("core key a"), "extra": 1}])),
              "reason": "unknown-field"}]
    # Depth (issue 210): an x- name is open inside the inputs, so it can carry nesting. The preimage and its inputs
    # are two levels; 62 arrays below make 64, the most a key command reads, and one more is too-deep.
    def deep_at(levels: int) -> dict:
        value: object = 1
        for _ in range(levels - 2):
            value = [value]
        return closed(lambda p: p["inputs"].__setitem__("x-deep", value))
    more.append({"name": "a preimage nested 65 levels deep", "preimage": deep_at(65), "reason": "too-deep"})
    # A preimage is an object, and a set holds texts (issue 530). One member is enough to be wrong.
    more += [{"name": f"a preimage that is {what}", "preimage": value, "reason": "not-an-object"}
             for what, value in (("a list", []), ("a text", "x"), ("a number", 0), ("null", None))]
    more += [{"name": f"targets: {what}", "preimage": closed(lambda p, members=members: p["inputs"].__setitem__("targets", members)), "reason": "unsorted-set"}
             for what, members in (("one member that is null", [None]), ("one member that is a number", [1]), ("a null before a text", [None, ident("code a")]),
                                   ("a text before a number", [ident("code a"), 1]), ("two lists", [["a"], ["b"]]))]
    # With several faults the platform counts before an unknown field, and that before a set.
    unordered = closed(lambda p: p["inputs"].__setitem__("closure", list(reversed(p["inputs"]["closure"]))))
    more += [{"name": "a field that the definition does not have, and a set that is not sorted", "preimage": dict(unordered, extra=1), "reason": "unknown-field"},
             {"name": "a platform, a field that the definition does not have, and a set that is not sorted",
              "preimage": dict(unordered, extra=1, platform={"os": "linux"}), "reason": "platform-in-core-key"}]
    deepest = deep_at(64)
    both_sorted = copy.deepcopy(base)
    for name in ("specified_by", "targets", "declared", "mapping"):
        both_sorted["inputs"][name] = canonical.sort_set([ident("code a"), ident("lib b")])
    put("conformance/vectors/core-key-more.json", {
        "about": "More vectors for the core key, in the format of core-key.json (conformance/README.md, Core keys). Every set in a preimage is checked, not only closure; two members in descending order are unsorted; a repeat in any set is refused; and a platform is refused at the top level as well as inside the inputs, null included. Any other field that the preimage definition or the record schema it refers to closes is refused with the reason `unknown-field`: one at the top level (an `x-` name included, which the preimage definition does not open), inside the inputs, inside the provider, inside a tool entry and inside an artifact entry. A platform keeps its own reason, `platform-in-core-key`. `accept` holds one preimage with two members in every set, so a kernel that refuses every set of more than one member does not pass. A preimage may nest 64 levels, the preimage itself being the first; one nested deeper is refused as `too-deep` before its fields are judged, shown with an `x-` name inside the inputs, which the record schema opens. A preimage that is not an object is `not-an-object`. A set with a member that is no text is `unsorted-set`. With several faults a platform counts first, then an unknown field, then a set.",
        "accept": [{"name": "two sorted members in every set", "preimage": both_sorted, "core_key": canonical.identity(both_sorted)},
                   {"name": "a preimage nested 64 levels deep", "preimage": deepest, "core_key": canonical.identity(deepest)}],
        "reject": more})


# ------------------------------------------------------------------- acts
KEY_GOOD = "6b65792d666f722d7468652d6b69742d6f6e6c792d6e6f742d612d736563726574"
KEY_OTHER = "616e6f746865722d6b65792d7468652d706f6c6963792d646f65732d6e6f74"
POLICY = {"attestors": {"harness-1": KEY_GOOD},
          "makes": [["vendor-a/family-x", "vendor-a/family-x-small"], ["vendor-b/family-y"]]}
FIELDS = ["actor", "worker", "brief", "given", "fresh_context", "transcript", "known_bad"]
# What a check value must also cover before any level above helper is granted: what was judged, and how.
BIND = ["kind", "lineage", "result", "target", "ticket"]


def act(**changes) -> dict:
    wrong, right = ident("a wrong answer"), ident("a right answer")
    record = {"ticket": "t-1", "kind": "match-check", "target": ident("the link judged"),
              "lineage": {"intent": "0001", "criterion": "c1", "kind": "match-check"},
              "result": "agreed",
              "actor": {"id": "checker-7", "session": "s-900", "started_by": "harness-1",
                        "make": {"vendor": "vendor-b", "family": "family-y"}},
              "worker": {"id": "worker-1", "session": "s-100", "make": {"vendor": "vendor-a", "family": "family-x"}},
              "brief": {"issued_by": "kernel", "content": ident("the brief")},
              "given": [{"role": "brief", "content": ident("the brief")}, {"role": "criteria", "content": ident("criteria")},
                        {"role": "known-right", "content": right}, {"role": "known-wrong", "content": wrong},
                        {"role": "work", "content": ident("the work")}],
              "fresh_context": True, "transcript": ident("transcript"),
              "known_bad": {"wrong": wrong, "right": right, "supplied_by": "owner", "criterion": "c1",
                            "rejected_wrong": True, "accepted_right": True}}
    for key, value in changes.items():
        if value is None:
            record.pop(key, None)
        else:
            record[key] = value
    return record


def attest(record: dict, key_hex: str = KEY_GOOD, key_id: str = "harness-1", covers=None, bind: bool = True, key: bytes | None = None) -> dict:
    """Sign with the reference signer's check value. `covers` is the fields the facts read; the five
    fields that bind what was judged are added unless `bind` is false. `key` gives the key as bytes,
    for keys that are not hexadecimal."""
    names = list(covers) if covers is not None else [f for f in record if f != "attestation" and (bind or f not in BIND)]
    covers = canonical.sort_set(names + (BIND if bind else []))
    mac = signer.check_value(record, covers, bytes.fromhex(key_hex) if key is None else key)
    out = dict(record)
    out["attestation"] = {"harness": key_id, "key": key_id, "covers": covers, "mac": mac}
    return out


def acts() -> None:
    def scenario(name, why, covers, steps, policy=None):
        put(f"conformance/kernel/acts/{name}.json", {
            "kind": "acts", "name": name, "claim": "C36", "covers": covers, "why": why, "policy": policy or POLICY,
            "steps": [{"do": {"grade": record}, "expect": expect} for record, expect in steps]})

    def want(level, claims, source):
        return {"level": level, "claims": claims, "source": source}

    full = act()
    scenario("attested_facts_earn_their_level", "With every fact vouched for by a harness the policy names, the act earns the level its facts support.", [],
             [(attest(full), want("cross-make", "cross-make", "attested")),
              (attest(act(known_bad=None, given=[g for g in full["given"] if not g["role"].startswith("known")])),
               want("apart", "apart", "attested")),
              (attest(act(actor=dict(full["actor"], make={"vendor": "vendor-a", "family": "family-x-small"}))),
               want("tested", "tested", "attested")),
              (attest(act(actor=dict(full["actor"], make={"vendor": "vendor-z", "family": "unknown"}))),
               want("tested", "tested", "attested"))])
    without_make = {side: {k: v for k, v in full[side].items() if k != "make"} for side in ("actor", "worker")}
    scenario("a_deterministic_tool_is_not_a_make", "A deterministic tool is not a make: its result is evidence, and that has a scale of its own (decision 0050, row 5). Its record names no make, or names the tool, which policy does not list. With every fact vouched for, the grade stops at tested, on whichever side the tool stands.", [],
             [(attest(act(actor=without_make["actor"])), want("tested", "tested", "attested")),
              (attest(act(actor=dict(full["actor"], make={"vendor": "a-type-checker", "family": "4"}))), want("tested", "tested", "attested")),
              (attest(act(worker=without_make["worker"])), want("tested", "tested", "attested")),
              (attest(act(**without_make)), want("tested", "tested", "attested"))])
    scenario("a_make_group_must_be_a_list", "A group of makes that is not a list of names is ignored, and a name matches only a name equal to it. Written as plain strings, the groups list nobody, so no make is shown to be other and the grade stops at tested.", [],
             [(attest(full), want("tested", "tested", "attested")),
              (attest(act(actor=dict(full["actor"], make={"vendor": "vendor", "family": "b"}))), want("tested", "tested", "attested"))],
             policy=dict(POLICY, makes=["vendor-a/family-x", "vendor-b/family-y"]))
    scenario("a_claim_alone_earns_helper", "The same facts with nobody vouching for them are a claim. The claim is shown and the grade is helper.", [],
             [(full, want("helper", "cross-make", "declared")),
              (act(known_bad=None, given=[g for g in full["given"] if not g["role"].startswith("known")]),
               want("helper", "apart", "declared"))])
    tampered = attest(act(fresh_context=False))
    tampered["fresh_context"] = True
    scenario("a_bad_signature_is_no_signature", "A signature made with a key the policy does not list, under a key name it does not know, or over something that was changed afterwards, vouches for nothing.", [],
             [(attest(full, key_hex=KEY_OTHER), want("helper", "cross-make", "declared")),
              (attest(full, key_id="harness-9"), want("helper", "cross-make", "declared")),
              (tampered, want("helper", "cross-make", "declared")),
              (dict(attest(full), attestation=dict(attest(full)["attestation"], mac="00" * 32)), want("helper", "cross-make", "declared"))])
    scenario("only_covered_facts_are_vouched_for", "A harness vouches only for the fields it signed, and a record with any field it did not sign earns nothing above helper: one uncovered field holds the grade down, whichever fact reads it.", [],
             [(attest(full, covers=[f for f in FIELDS if f != "fresh_context"]), want("helper", "cross-make", "declared")),
              (attest(full, covers=[f for f in FIELDS if f != "known_bad"]), want("helper", "cross-make", "declared")),
              # A covered field the record does not have is left out of what is signed; the value still verifies.
              (attest(act(known_bad=None, given=[g for g in full["given"] if not g["role"].startswith("known")]), covers=FIELDS),
               want("apart", "apart", "attested")),
              (attest(full, covers=["actor", "worker"]), want("helper", "cross-make", "declared"))])
    scenario("the_worker_is_never_separate", "An act by the worker, or by something the worker started, briefed or fed, is self or helper whoever signs it.", [],
             [(attest(act(actor=dict(full["actor"], id="worker-1"))), want("self", "self", "declared")),
              (attest(act(actor=dict(full["actor"], session="s-100"))), want("self", "self", "declared")),
              (attest(act(actor=dict(full["actor"], started_by="worker-1"))), want("helper", "helper", "declared")),
              (attest(act(actor={k: v for k, v in full["actor"].items() if k != "started_by"})), want("helper", "helper", "declared")),
              (attest(act(brief=dict(full["brief"], issued_by="worker"))), want("helper", "helper", "declared")),
              (attest(act(given=full["given"] + [{"role": "other", "content": ident("worker notes")}])), want("helper", "helper", "declared")),
              (attest(act(fresh_context=False)), want("helper", "helper", "declared")),
              (attest(act(transcript=None)), want("helper", "helper", "declared"))])
    scenario("tested_needs_a_real_test", "The known-wrong and known-right cases must come from the owner or the kernel, must be among what the checker was given, and the checker must tell them apart.", [],
             [(attest(act(known_bad=dict(full["known_bad"], supplied_by="worker"))), want("apart", "apart", "attested")),
              (attest(act(known_bad=dict(full["known_bad"], rejected_wrong=False))), want("apart", "apart", "attested")),
              (attest(act(known_bad=dict(full["known_bad"], accepted_right=False))), want("apart", "apart", "attested")),
              (attest(act(known_bad=dict(full["known_bad"], wrong=ident("something else")))), want("apart", "apart", "attested"))])

    # ---- added after the second review of the kit (docs/reviews/2026-11-18-newer-scenarios.md).
    # Every expected value below was worked out by hand from conformance/README.md; only the check values are computed.
    TOP, HELP = want("cross-make", "cross-make", "attested"), want("helper", "cross-make", "declared")
    LOW, SELF = want("helper", "helper", "declared"), want("self", "self", "declared")
    bound = attest(full)
    scenario("a_vouched_act_is_bound_to_what_it_judged", "A check value must cover what was judged: the ticket, the kind, the target, the result and the lineage. A field nobody signed makes the record malformed, and a value that names one harness while made with another's key vouches for nothing. Signed without them the act is helper. Signed with them it earns its level, and changing any of the four afterwards breaks the value. Otherwise a vouched refusal could be copied as an agreement, or onto another target.", [],
             [(attest(full, bind=False), HELP),
              (bound, TOP),
              (dict(bound, result="refused"), HELP),
              (dict(bound, target=ident("another link")), HELP),
              (dict(bound, lineage=dict(full["lineage"], criterion="c2")), HELP),
              (dict(bound, kind="confirm-baseline"), HELP),
              (dict(bound, ticket="t-copied"), HELP),
              (dict(bound, note="added after signing"), SELF),
              (dict(bound, exceptions=["granted"]), SELF),
              (dict(bound, attestation=dict(bound["attestation"], harness="harness-2")), HELP),
              (dict(bound, attestation=dict(bound["attestation"], exceptions=["granted"])), HELP),
              (dict(bound, attempt={"number": 1, "prior": 0}), HELP),
              (dict(bound, attempt="granted"), SELF),
              (dict(bound, attempt={"note": "x"}), SELF),
              (attest(dict(full, attempt={"number": 2, "prior": 1})), TOP),
              (attest(dict(full, ticket=5)), SELF),
              (attest(dict(full, actor=dict(full["actor"], started_by=True))), SELF),
              (attest(dict(full, actor=dict(full["actor"], started_by={}))), SELF)]
             + [(attest(full, covers=FIELDS + [b for b in BIND if b != left_out], bind=False), HELP) for left_out in BIND]
             + [(attest({k: v for k, v in full.items() if k != left_out}, covers=FIELDS + [b for b in BIND if b != left_out], bind=False), HELP)
                for left_out in BIND])
    scenario("every_field_a_fact_reads_must_be_covered", "A fact is vouched for only if every field it reads is covered. Leaving out any one of worker, actor, brief, given or transcript holds the grade at helper, whatever else is signed.", [],
             [(attest(full, covers=[f for f in FIELDS if f != left_out]), HELP) for left_out in ["worker", "actor", "brief", "given", "transcript"]])
    wrong, right = full["known_bad"]["wrong"], full["known_bad"]["right"]
    swapped = [dict(g, content=right) if g["role"] == "known-wrong" else dict(g, content=wrong) if g["role"] == "known-right" else g for g in full["given"]]
    scenario("each_fact_at_its_edges", "Each fact with values the other scenarios never try: a brief from the owner, a brief from `other`, nothing given, freshness not stated, known cases from the kernel, a known-right case missing, the two known cases swapped, a worker whose make policy does not list, and a worker whose make names no family.", [],
             [(attest(act(brief=dict(full["brief"], issued_by="owner"))), TOP),
              (attest(act(brief=dict(full["brief"], issued_by="other"))), LOW),
              (attest(act(given=[])), LOW),
              (attest(act(fresh_context=None), covers=FIELDS), LOW),
              (attest(act(known_bad=dict(full["known_bad"], supplied_by="kernel"))), TOP),
              (attest(act(given=[g for g in full["given"] if g["role"] != "known-right"])), want("apart", "apart", "attested")),
              (attest(act(given=swapped)), want("apart", "apart", "attested")),
              (attest(act(worker=dict(full["worker"], make={"vendor": "vendor-z", "family": "unknown"}))), want("tested", "tested", "attested")),
              (attest(act(worker=dict(full["worker"], make={"vendor": "vendor-a"}))), want("tested", "tested", "attested"))])
    key = bytes.fromhex(KEY_GOOD)
    names = canonical.sort_set(FIELDS + BIND)
    backwards, repeated = list(reversed(names)), names + names[-1:]

    def signed_as(covers, mac):
        return dict(full, attestation={"harness": "harness-1", "key": "harness-1", "covers": covers, "mac": mac})
    good_mac = signer.check_value(full, names, key)
    scenario("the_check_value_is_exact", "The check value is over covers exactly as the record lists it, and covers must already be sorted with no repeat: a list in another order vouches for nothing, whether the value was made over that order or over the sorted one. The value is lowercase and is compared in full.", [],
             [(signed_as(names, good_mac), TOP),
              (signed_as(backwards, signer.check_value(full, backwards, key)), HELP),
              (signed_as(backwards, good_mac), HELP),
              (signed_as(repeated, signer.check_value(full, repeated, key)), HELP),
              (signed_as(repeated, good_mac), HELP),
              (signed_as(names, good_mac.upper()), HELP),
              (signed_as(names, good_mac[:32] + "0" * 32), HELP)])

    def broken(change, **how):
        record = copy.deepcopy(full)
        change(record)
        return attest(record, covers=FIELDS, **how)

    def bad_attestation(change):
        record = copy.deepcopy(bound)
        change(record["attestation"])
        return record
    scenario("a_record_that_fails_its_schema_is_self", "A malformed act record is graded self, whatever it claims and whoever signed it. One step for each way of being malformed that conformance/README.md lists. Every record here is otherwise the fully vouched one, so a kernel that does not look grades it higher.", [],
             [(broken(lambda r: r.pop("worker")), SELF),
              (broken(lambda r: r.pop("actor")), SELF),
              (broken(lambda r: r.update(actor="checker-7")), SELF),
              (broken(lambda r: r.update(worker=["worker-1"])), SELF),
              (broken(lambda r: r["actor"].update(id=1)), SELF),
              (broken(lambda r: r["worker"].update(id=2)), SELF),
              (broken(lambda r: r["actor"].pop("session")), SELF),
              (broken(lambda r: r["worker"].pop("session")), SELF),
              (broken(lambda r: r.update(brief="kernel")), SELF),
              (broken(lambda r: r.update(given={"role": "work", "content": ident("the work")})), SELF),
              (broken(lambda r: r["given"][0].pop("content")), SELF),
              (broken(lambda r: r["given"][0].update(role=1)), SELF),
              (broken(lambda r: r.update(fresh_context="true")), SELF),
              (broken(lambda r: r.update(transcript=None)), SELF),
              (broken(lambda r: r.update(known_bad=[])), SELF),
              (broken(lambda r: r["known_bad"].pop("wrong")), SELF),
              (broken(lambda r: r["known_bad"].update(rejected_wrong="true")), SELF),
              (bad_attestation(lambda a: a.update(covers=",".join(a["covers"]))), SELF),
              (bad_attestation(lambda a: a.pop("mac")), SELF),
              (bad_attestation(lambda a: a.update(key=1)), SELF),
              (dict(full, attestation="harness-1"), SELF),
              (broken(lambda r: r.update(kind=7)), SELF),
              (broken(lambda r: r.update(target=None)), SELF),
              (broken(lambda r: r.update(result=True)), SELF),
              (broken(lambda r: r.update(lineage=["0001", "c1"])), SELF)])
    not_a_key = "An attestor key that is not a non-empty, even-length string of lowercase hexadecimal digits names no key, and nothing is vouched for under it. "
    for name, policy_key, signing_keys, about in [
            ("empty", "", [b""], "Here the key is the empty string, and the record is signed with the empty key."),
            ("not_hex", "zz", [b"", b"zz"], "Here the key is `zz`, and the record is signed with the empty key and with those two characters as bytes."),
            ("odd_length", "abc", [bytes.fromhex("ab"), bytes.fromhex("0abc"), b"abc"], "Here the key is `abc`, and the record is signed with each key a lenient reader might make of it."),
            ("uppercase", KEY_GOOD.upper(), [key], "Here the key is the fixture key written in uppercase, and the record is signed with the fixture key.")]:
        put(f"conformance/kernel/acts/a_key_that_is_not_a_key_vouches_for_nothing_{name}.json", {
            "kind": "acts", "name": f"a_key_that_is_not_a_key_vouches_for_nothing_{name}", "claim": "C36", "covers": [], "why": not_a_key + about,
            "policy": dict(POLICY, attestors={"harness-1": policy_key}),
            "steps": [{"do": {"grade": attest(full, key=k)}, "expect": HELP} for k in signing_keys]})


# ---------------------------------------------------------------- ledger
def nested(levels: int) -> dict:
    """An object nested `levels` deep, itself counted."""
    value: dict = {}
    for _ in range(levels - 1):
        value = {"x": value}
    return value


def line(entry: dict) -> str:
    payload = canonical.encode(entry)
    raw = payload.encode("utf-8")
    return f"dodona1 {len(raw)} {hashlib.sha256(raw).hexdigest()} {payload}\n"


def ledger() -> None:
    bodies = [("evidence", {"obligation": "ob-1", "verdict": "passed", "note": "zażółć"}),
              ("act", {"kind": "confirm-baseline", "ticket": "t-1"}),
              ("evidence", {"obligation": "ob-2", "verdict": "failed", "n": 3})]
    entries, previous, text = [], None, ""
    for kind, body in bodies:
        entry = {"previous": previous, "kind": kind, "body": body}
        previous = canonical.identity(entry)
        entries.append({"entry": entry, "identity": previous, "line": line(entry)})
        text += line(entry)
    put("conformance/ledger/cases.json", {
        "about": "A ledger of three entries, as the exact bytes a kernel must write (protocol/ledger.md), with each entry's identity. tools/run_ledger_cases.py appends these entries through the kernel and requires the file to be these bytes; then it damages the file in each of the ways listed and requires the reader to say what protocol/ledger.md says. The bytes were produced by the reference encoder, not by a kernel.",
        "append": [{"kind": k, "body": b} for k, b in bodies],
        "entries": entries,
        "file": text,
        "damage": [
            {"name": "torn at every byte of the last entry", "how": "truncate-last-entry-at-every-byte", "expect": {"torn": True, "entries": 2}},
            {"name": "last entry removed cleanly", "how": "drop-last-line", "expect": {"torn": False, "entries": 2}},
            {"name": "a byte changed in the second entry", "how": "flip-byte-in-line-2", "expect": {"refused": "corrupt", "at": 2}},
            {"name": "a byte changed in the last entry, line feed kept", "how": "flip-byte-in-line-3", "expect": {"refused": "corrupt", "at": 3}},
            {"name": "the second entry removed", "how": "drop-line-2", "expect": {"refused": "corrupt", "at": 2}},
            {"name": "the first two entries swapped", "how": "swap-lines-1-2", "expect": {"refused": "corrupt", "at": 1}},
            {"name": "a line that is not an entry added", "how": "append-garbage-line", "expect": {"refused": "corrupt", "at": 4}},
            {"name": "a carriage return before a line feed", "how": "crlf-line-1", "expect": {"refused": "corrupt", "at": 1}},
            {"name": "a well-formed entry that names the wrong previous entry", "how": "append-entry-with-wrong-previous", "expect": {"refused": "corrupt", "at": 4}},
            {"name": "a well-formed entry whose payload is not in canonical form", "how": "append-entry-not-canonical", "expect": {"refused": "corrupt", "at": 4}},
            {"name": "a well-formed entry appended by hand", "how": "append-entry-by-hand", "expect": {"torn": False, "entries": 4},
             "note": "The file's own checks cannot tell who wrote an entry. Whether it counts is decided by its content."}]})

    # More damage, each case as a whole file. The first three lines are the good ledger above.
    last, before = entries[-1]["identity"], entries[-2]["identity"]
    extra = {"previous": last, "kind": "evidence", "body": {"obligation": "ob-9", "verdict": "passed"}}
    payload = canonical.encode(extra)
    size, checksum = len(payload.encode("utf-8")), hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def made(text_of_payload: str) -> str:
        """A well-formed line around any payload text: the right length and checksum for it."""
        raw = text_of_payload.encode("utf-8")
        return f"dodona1 {len(raw)} {hashlib.sha256(raw).hexdigest()} {text_of_payload}\n"
    lines = [e["line"] for e in entries]
    corrupt = lambda at: {"refused": "corrupt", "at": at}  # noqa: E731
    note = {"previous": last, "kind": "note", "body": {"obligation": "ob-9", "verdict": "passed"}}
    cases = [
        ("a byte changed in the body of the last entry, the chain untouched", lines[0] + lines[1] + lines[2].replace('"verdict":"failed"', '"verdict":"passed"'), corrupt(3),
         "The payload is still canonical and nothing follows it, so only the checksum can notice."),
        ("a length that is not the payload's", text + f"dodona1 {size + 1} {checksum} {payload}\n", corrupt(4), "The checksum is right. Only the length is wrong."),
        ("a length with a leading zero", text + f"dodona1 0{size} {checksum} {payload}\n", corrupt(4), None),
        ("a length with a plus sign", text + f"dodona1 +{size} {checksum} {payload}\n", corrupt(4), None),
        ("a checksum in uppercase", text + f"dodona1 {size} {checksum.upper()} {payload}\n", corrupt(4), None),
        ("two spaces between fields", text + f"dodona1  {size}  {checksum}  {payload}\n", corrupt(4), None),
        ("two spaces after the format marker only", text + f"dodona1  {size} {checksum} {payload}\n", corrupt(4), None),
        ("two spaces after the length only", text + f"dodona1 {size}  {checksum} {payload}\n", corrupt(4), None),
        ("two spaces after the checksum only", text + f"dodona1 {size} {checksum}  {payload}\n", corrupt(4), "A reader that takes everything after the third space as the payload sees a payload that starts with a space: the length and the checksum no longer fit it."),
        ("a tab in place of a space", text + f"dodona1\t{size} {checksum} {payload}\n", corrupt(4), None),
        ("a space after the payload", text + f"dodona1 {size} {checksum} {payload} \n", corrupt(4), None),
        ("a byte-order mark before the first entry", "\ufeff" + text, corrupt(1), None),
        ("a blank line between entries", lines[0] + "\n" + lines[1] + lines[2], corrupt(2), None),
        ("a blank line at the end", text + "\n", corrupt(4), None),
        ("a file that is one line feed", "\n", corrupt(1), "An empty file has no entries. This one has a line, and the line is empty."),
        ("the last entry written twice", text + lines[2], corrupt(4), "The repeated line names the entry before the last as its previous."),
        ("an entry whose previous is the entry before the last", text + line(dict(extra, previous=before)), corrupt(4), None),
        ("the first entry removed", lines[1] + lines[2], corrupt(1), "The first entry of a ledger has previous null."),
        ("a later entry whose previous is null", text + line(dict(extra, previous=None)), corrupt(4), None),
        ("an entry with a fourth field", text + made(canonical.encode(dict(extra, extra=1))), corrupt(4), None),
        ("an entry with no body", text + made(canonical.encode({"previous": last, "kind": "evidence"})), corrupt(4), None),
        ("a payload that is null", text + made("null"), corrupt(4), None),
        ("a payload that is a list", text + made(canonical.encode([last, "evidence", {}])), corrupt(4), None),
        ("an entry whose kind is not a string", text + made(canonical.encode(dict(extra, kind=7))), corrupt(4), None),
        ("another format marker", text + f"dodona2 {size} {checksum} {payload}\n", corrupt(4), None),
        ("a final line ended by a carriage return alone", text + line(extra)[:-1] + "\r", {"torn": True, "entries": 3},
         "There is no line feed after it, so it is a torn ending like any other."),
        ("a well-formed entry of a kind the reader gives no meaning", text + line(note), {"torn": False, "entries": 4}, "A reader keeps entries of every kind."),
        ("an entry nested 64 levels deep", text + line({"previous": last, "kind": "note", "body": nested(63)}), {"torn": False, "entries": 4},
         "The entry itself is the first level. 64 levels is the limit, and is read."),
        ("an entry nested 65 levels deep", text + line({"previous": last, "kind": "note", "body": nested(64)}), corrupt(4),
         "Every reader must be able to read every entry: nesting deeper than 64, the entry itself counted, makes the line corrupt.")]
    deep = {"previous": last, "kind": "note", "body": nested(63)}  # 64 levels, the most a ledger allows
    put("conformance/ledger/more-damage.json", {
        "about": "More damage for conformance/ledger/cases.json. Each case gives the whole file as text (UTF-8) and what protocol/ledger.md says `ledger-read` must answer. Where the answer is corrupt, `ledger-append` must answer corrupt too and leave the file as it was. `unlisted_kind` is an entry of a kind no rule gives a meaning: it is appended through the kernel, kept by the reader, and an append after it works. `deepest` is an entry nested 64 levels deep, the most a ledger allows: it is appended through the kernel, and an append after it works. `bad_requests` are requests to `ledger-append`, given without the ledger's name, that must be answered {\"refused\": \"bad-request\"} with nothing written, whether the ledger is new, well formed, corrupt or locked; where `body_levels` is given, the request's `body` is an object nested that many levels deep, `{\"x\": {\"x\": ... {}}}`. Built with the reference encoder; no kernel produced any of it.",
        "damage": [dict({"name": n, "file": f, "expect": e}, **({"note": why} if why else {})) for n, f, e, why in cases],
        "unlisted_kind": {"append": {"kind": "note", "body": note["body"]}, "identity": canonical.identity(note), "file": text + line(note),
                          "then": {"append": {"kind": "evidence", "body": {"obligation": "ob-10", "verdict": "failed"}},
                                   "file": text + line(note) + line({"previous": canonical.identity(note), "kind": "evidence", "body": {"obligation": "ob-10", "verdict": "failed"}})}},
        "deepest": {"append": {"kind": "note", "body": nested(63)}, "identity": canonical.identity(deep), "file": text + line(deep),
                    "then": {"append": {"kind": "evidence", "body": {"obligation": "ob-11", "verdict": "passed"}},
                             "file": text + line(deep) + line({"previous": canonical.identity(deep), "kind": "evidence", "body": {"obligation": "ob-11", "verdict": "passed"}})}},
        "bad_requests": [{"name": "no kind", "request": {"body": {"obligation": "ob-9"}}},
                         {"name": "a body that would nest the entry 65 levels deep", "request": {"kind": "note", "body": nested(64)}},
                         {"name": "a body nested 5000 levels deep", "request": {"kind": "note"}, "body_levels": 5000},
                         {"name": "a kind that is a number", "request": {"kind": 7, "body": {"obligation": "ob-9"}}},
                         {"name": "a kind that is null", "request": {"kind": None, "body": {"obligation": "ob-9"}}},
                         {"name": "no body", "request": {"kind": "evidence"}}]})


# ---------------------------------------------------------------- status
def preimage(code: str, tool: str = "checker 1") -> dict:
    return {"obligation": ident("ob/" + code.split()[0]), "kind": "check",
            "inputs": {"specified_by": [ident("spec")], "targets": [ident(code)], "closure": canonical.sort_set([ident(code), ident("spec")]),
                       "tools": [{"name": "checker", "digest": ident(tool)}], "config": ident("bounds"), "expect": "holds"},
            "provider": {"name": "example.checker", "version": "1.0.0", "protocol": "0.2"}}


def evidence(name: str, pre: dict, verdict: str = "passed", writer: str = "kernel-a", platform: str = "p1", key=None, level=None) -> dict:
    body = {"obligation": name, "preimage": pre, "core_key": key or canonical.identity(pre),
            "platform": platform, "verdict": verdict, "writer": writer}
    if level is not None:
        body["level"] = level
    return {"append": {"kind": "evidence", "body": body}}


def as_confirmed(criterion: dict) -> dict:
    """A criterion the way its intent's baseline holds it."""
    return {"words": criterion.get("words", ""), "gate": criterion["gate"], "checked_by": canonical.sort_set(criterion["checked_by"]),
            **{k: criterion[k] for k in ("condition", "limit_days", "not_applicable", "varying") if k in criterion}}


def baseline(intent: dict, defects=None, kinds=None) -> str:
    """`defects` and `kinds` are written out by the scenario: what each check is, where its name doesn't say it (decision 0104), and the kind of each that isn't `check` (decision 0099)."""
    return canonical.identity({"owner": intent["owner"], "words": intent.get("words", ""), "children": canonical.sort_set(intent.get("children", [])),
                               **({"defects": defects} if defects is not None else {}), **({"kinds": kinds} if kinds is not None else {}),
                               "criteria": {c: as_confirmed(v) for c, v in intent["criteria"].items()}})


def link(intent_id: str, criterion: str, obligation: str, defects=None, kinds=None) -> str:
    return canonical.identity({"intent": intent_id, "criterion": criterion, "obligation": obligation,
                               **({"defects": defects} if defects is not None else {}), **({"kinds": kinds} if kinds is not None else {})})


def confirm(intent_id: str, intent: dict, actor: str = None, defects=None, kinds=None, **changes) -> dict:
    record = act(kind="confirm-baseline", target=baseline(intent, defects, kinds),
                 lineage={"intent": intent_id, "kind": "confirm-baseline"},
                 actor={"id": actor or intent["owner"], "session": "s-owner", "started_by": "harness-1"},
                 worker={"id": intent["worker"], "session": "s-100"}, known_bad=None,
                 given=[{"role": "criteria", "content": ident("criteria")}], **changes)
    return record


def schedules_that_cover(scenario, A: dict, policy: dict) -> None:
    """Decision 0075: a deferred criterion that nothing checks is covered by a schedule an observation can meet, and by nothing less."""
    words, day = "The release has run for a week without a report of lost data.", 86400

    def with_c2(**c2) -> dict:
        return {"owner": "owner-1", "worker": "worker-1", "children": [],
                "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]}, "c2": {"checked_by": [], **c2}}}

    def confirmed(name: str, intent: dict) -> dict:
        return {"append": {"kind": "act", "body": confirm(name, intent)}}

    def delivered(name: str, intent: dict, at: int) -> dict:
        return {"append": {"kind": "delivery", "body": {"intent": name, "baseline": baseline(intent), "confirmation": canonical.identity(confirm(name, intent)), "delivered_at": at}}}

    def report(status: str, state: str, **more) -> dict:
        return {"status": status, "deferred_schedule": {"c2": {"state": state, **more}}}

    dated = with_c2(gate="deferred", condition=words, limit_days=30)
    scenario("a_schedule_covers_a_deferred_criterion_nothing_checks", "C30", "Decision 0075: a deferred criterion that states a condition and a limit is covered by that schedule although no obligation checks it. The intent is delivered once its hard gate passes, the criterion is not met and shows no level, and past the limit the intent is overdue.",
             [(confirmed("i1", dated), {"intents": {"i1": {"status": "open"}}, "project": {"status": "unknown"}}),
              (evidence("ob-a", A), {"intents": {"i1": {**report("delivered", "unrecorded", delivered_at=None, due_at=None), "gates": {"hard": 1, "soft": 0, "deferred": 1, "deferred_open": 1},
                                                        "score": {"met": 1, "of": 2}, "criterion_levels": {"c2": "none"}}}, "project": {"status": "passed", "deferred_unresolved": True}}),
              (delivered("i1", dated, 10 * day), {"intents": {"i1": {**report("overdue", "overdue", delivered_at=10 * day, due_at=40 * day), "score": {"met": 1, "of": 2}}}, "project": {"status": "unknown"}})],
             intents={"i1": dated}, as_of=40 * day + 1)
    hard, soft = with_c2(gate="hard", condition=words, limit_days=30), with_c2(gate="soft", condition=words, limit_days=30)
    scenario("a_schedule_covers_no_hard_or_soft_criterion", "C30", "Decision 0075 is about deferred criteria only. A hard or a soft criterion that nothing checks leaves its intent uncovered, whatever condition and limit it states.",
             [(confirmed("i1", hard), {"intents": {"i1": {"status": "uncovered"}}}), (confirmed("i2", soft), {"intents": {"i2": {"status": "uncovered"}}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "uncovered"}, "i2": {"status": "uncovered", "score": {"met": 1, "of": 2}}}, "project": {"status": "unknown"}})],
             intents={"i1": hard, "i2": soft})
    alone = {**dated, "criteria": {"c2": dated["criteria"]["c2"]}}
    scenario("a_schedule_alone_guards_nothing", "C30", "A deferred criterion covered by its schedule is no hard gate: an intent with no other criterion is unguarded, and never delivered.",
             [(confirmed("i1", alone), {"intents": {"i1": {**report("unguarded", "unrecorded"), "gates": {"hard": 0, "soft": 0, "deferred": 1, "deferred_open": 1}, "score": {"met": 0, "of": 1}}}, "project": {"status": "unknown"}})],
             intents={"i1": alone})

    # As many whole days as fit below the last second that can be written down exactly; they end 27391 seconds before it.
    longest = 104249991374
    shapes = [("a condition and no limit", {"condition": words}, "invalid_schedule"), ("an empty condition", {"condition": "", "limit_days": 30}, "invalid_schedule"),
              ("a condition that is not a text", {"condition": [words], "limit_days": 30}, "invalid_schedule"), ("a limit and no condition", {"limit_days": 30}, "invalid_schedule"),
              ("a limit of zero days", {"condition": words, "limit_days": 0}, "invalid_schedule"), ("a negative limit", {"condition": words, "limit_days": -30}, "invalid_schedule"),
              ("a limit that is not a whole number", {"condition": words, "limit_days": "30"}, "invalid_schedule"),
              ("a limit longer than policy allows", {"condition": words, "limit_days": 91}, "policy_blocked"),
              ("one that is also too long for an exact due date", {"condition": words, "limit_days": longest + 1}, "policy_blocked")]
    unmet = {f"i{n}": with_c2(gate="deferred", **shape) for n, (_, shape, _) in enumerate(shapes, 1)}
    scenario("a_schedule_no_observation_can_meet_covers_nothing", "C30", "Decision 0075: a schedule that no observation can meet covers its criterion no more than a missing one does, so the intent stays uncovered. In order: " + "; ".join(what for what, _, _ in shapes) + ".",
             [(confirmed(name, intent), {}) for name, intent in unmet.items()]
             + [(evidence("ob-a", A), {"intents": {f"i{n}": report("uncovered", state) for n, (_, _, state) in enumerate(shapes, 1)}, "project": {"status": "unknown"}})],
             intents=unmet, pol=dict(policy, max_deferred_days=90))
    fits, over = with_c2(gate="deferred", condition=words, limit_days=longest), with_c2(gate="deferred", condition=words, limit_days=longest + 1)
    scenario("a_limit_with_no_exact_due_date_covers_nothing_after_a_delivery", "C30", "Decision 0075: policy states no longest limit. Counted from the recorded delivery, this one ends after the last second that can be written down exactly, so no observation can meet it and the intent is uncovered.",
             [(confirmed("i1", over), {}), (evidence("ob-a", A), {}), (delivered("i1", over, 1000), {"intents": {"i1": report("uncovered", "invalid_schedule", delivered_at=1000, due_at=None)}, "project": {"status": "unknown"}})],
             intents={"i1": over}, as_of=2000)
    last = with_c2(gate="deferred", condition=words, limit_days=longest - 1)
    scenario("before_a_delivery_the_due_date_is_tried_from_the_time_of_the_report", "C30", "Decision 0075: before a delivery is on record, the earliest it can still have is the time of the report. Counted from there, the limit of the first intent ends on the last second that can be written down exactly, and covers. That of the second would fit only from second zero, and does not. The report shows no due date for either.",
             [(confirmed("i1", last), {}), (confirmed("i2", fits), {}),
              (evidence("ob-a", A), {"intents": {"i1": report("delivered", "unrecorded", delivered_at=None, due_at=None), "i2": report("uncovered", "invalid_schedule", delivered_at=None, due_at=None)}, "project": {"status": "passed"}})],
             intents={"i1": last, "i2": fits}, as_of=27391 + day)
    scenario("with_no_clock_the_due_date_is_tried_from_second_zero", "C30", "Decision 0075: a report with no clock tries the limit from second zero. The first intent's limit fits and covers. The second's is too long wherever it starts, and does not.",
             [(confirmed("i1", fits), {}), (confirmed("i2", over), {}),
              (evidence("ob-a", A), {"intents": {"i1": report("delivered", "unrecorded"), "i2": report("uncovered", "invalid_schedule")}, "project": {"status": "passed"}})],
             intents={"i1": fits, "i2": over})
    scenario("a_delivery_dated_after_the_report_is_where_the_limit_starts", "C30", "Decision 0075: the ledger holds a delivery dated after the report. It has not happened yet, so the report shows none, but the limit can start no earlier. It fits from the time of the report and not from that delivery, so it covers until the delivery is recorded and not after.",
             [(confirmed("i1", fits), {}), (evidence("ob-a", A), {"intents": {"i1": report("delivered", "unrecorded")}, "project": {"status": "passed"}}),
              (delivered("i1", fits, 27392), {"intents": {"i1": report("uncovered", "invalid_schedule", delivered_at=None, due_at=None)}, "project": {"status": "unknown"}})],
             intents={"i1": fits}, as_of=1000)


def what_a_confirmed_check_is(scenario, policy: dict) -> None:
    """Decision 0104: a baseline says what each check is that its goal rests on, where the check's name doesn't say it."""
    def goal(names: list[str]) -> dict:
        return {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {"c1": {"gate": "hard", "checked_by": names}}}

    def project(planted: dict) -> dict:
        """The checks, each with the one it is planted in, or None."""
        return {name: {"preimage": preimage(f"code{n} x"), **({} if of is None else {"defect_of": of})} for n, (name, of) in enumerate(planted.items(), 1)}

    def confirmed_as(name: str, why: str, rests_on: list[str], planted: dict, right, wrong: list, met: str = "fulfilled") -> None:
        """Every check has passed. No confirmation of a goal with what is in `wrong` counts, and the one with what is in `right` does."""
        intent, obligations = goal(rests_on), project(planted)
        said, stands = baseline(intent, right), "passed" if met == "fulfilled" else "unknown"
        scenario(name, "C29", why,
                 [(evidence(check, obligations[check]["preimage"]), {}) for check in rests_on if check in obligations]
                 + [({"append": {"kind": "act", "body": confirm("i1", intent, defects=other)}}, {"intents": {"i1": {"status": "draft", "baseline": said}}, "project": {"status": "unknown"}})
                    for other in wrong]
                 + [({"append": {"kind": "act", "body": confirm("i1", intent, defects=right)}}, {"intents": {"i1": {"status": met, "baseline": said}}, "project": {"status": stands}})],
                 intents={"i1": intent}, obligations=obligations)

    confirmed_as("a_check_that_became_a_planted_defect_is_confirmed_anew",
                 "Decision 0104: ob-b was a check when the goal was confirmed. Now it is a planted defect of ob-a, and its name is the same. The confirmation from before doesn't count, nor does one that names another check, or names none.",
                 ["ob-a", "ob-b"], {"ob-a": None, "ob-b": "ob-a"}, {"ob-b": "ob-a"}, [None, {"ob-b": "ob-c"}, {"ob-b": None}, ["ob-b"]])
    confirmed_as("a_planted_defect_that_became_a_check_is_confirmed_anew",
                 "Decision 0104, the other way round: the goal was confirmed with ob-b as a planted defect of ob-a, and now ob-b is a check. A goal whose checks are all what their names say has no field for them in its baseline, not even an empty one.",
                 ["ob-a", "ob-b"], {"ob-a": None, "ob-b": None}, None, [{"ob-b": "ob-a"}, {"ob-b": None}, {}])
    confirmed_as("a_name_can_say_that_a_check_is_what_it_is_not",
                 "Decision 0104 rule 2: a name that holds `::defect:` says that the check is planted in the one before it. Here the first isn't a planted defect, and the second is planted in another check. The baseline says both, the first with null.",
                 ["ob-a::defect:x", "ob-a::defect:y"], {"ob-a": None, "ob-b": None, "ob-a::defect:x": None, "ob-a::defect:y": "ob-b"},
                 {"ob-a::defect:x": None, "ob-a::defect:y": "ob-b"}, [None, {"ob-a::defect:y": "ob-b"}, {"ob-a::defect:x": None}])
    confirmed_as("a_goal_whose_checks_are_what_their_names_say_keeps_its_baseline",
                 "Decision 0104 rule 1: each planted defect here has the name of its check before the last `::defect:`, so the baseline is what it was before that decision. ob-z has no such name, but the goal doesn't rest on it.",
                 ["ob-a", "ob-a::defect:x", "ob-a::defect:x::defect:y"], {"ob-a": None, "ob-a::defect:x": "ob-a", "ob-a::defect:x::defect:y": "ob-a::defect:x", "ob-z": "ob-a"},
                 None, [{}, {"ob-z": "ob-a"}, {"ob-a::defect:x": "ob-a", "ob-a::defect:x::defect:y": "ob-a::defect:x"}])
    confirmed_as("the_check_that_a_planted_defect_is_planted_in_counts_too",
                 "Decision 0104 rule 4: the goal rests on one planted defect of ob-a alone. ob-a is planted in ob-b by now, and ob-b in ob-c, so that defect shows something else than before. The baseline says it of both, although the goal names neither, and nothing of ob-c, which is a check as its name says.",
                 ["ob-a::defect:x"], {"ob-a::defect:x": "ob-a", "ob-a": "ob-b", "ob-b": "ob-c", "ob-c": None},
                 {"ob-a": "ob-b", "ob-b": "ob-c"}, [None, {"ob-a": "ob-b"}, {"ob-a": "ob-b", "ob-b": "ob-c", "ob-c": None}])
    confirmed_as("checks_that_are_planted_in_one_another_come_to_an_end",
                 "Decision 0104 rule 4: ob-a is planted in ob-b and ob-b in ob-a, and ob-c in itself. A project with such checks is refused (decision 0102). A kernel that is asked about them says of each what it is, once, and comes to an end.",
                 ["ob-a", "ob-c"], {"ob-a": "ob-b", "ob-b": "ob-a", "ob-c": "ob-c"},
                 {"ob-a": "ob-b", "ob-b": "ob-a", "ob-c": "ob-c"}, [None, {"ob-a": "ob-b", "ob-c": "ob-c"}])
    confirmed_as("what_a_check_is_does_not_hang_on_how_its_name_is_spelt",
                 "Decision 0104 rule 2: only `::defect:` in exactly these letters says something, and it says it with nothing before it too. Where two of them share a colon, the last one counts, so ob-a::defect::defect:x is what its name says. A name that a language uses for itself is a name like any other.",
                 ["::defect:x", "ob-a::Defect:x", "ob-a::defect", "ob-a::defect::defect:x", "__proto__", "constructor::defect:x"],
                 {"ob-a": None, "::defect:x": None, "ob-a::Defect:x": "ob-a", "ob-a::defect": "ob-a", "ob-a::defect::defect:x": "ob-a::defect", "__proto__": "constructor", "constructor": None, "constructor::defect:x": "constructor"},
                 {"::defect:x": None, "ob-a::Defect:x": "ob-a", "ob-a::defect": "ob-a", "__proto__": "constructor"},
                 [None, {"ob-a::Defect:x": "ob-a", "ob-a::defect": "ob-a", "__proto__": "constructor"}, {"::defect:x": None, "ob-a::Defect:x": "ob-a", "ob-a::defect": "ob-a"},
                  {"::defect:x": None, "ob-a::Defect:x": "ob-a", "ob-a::defect": "ob-a", "ob-a::defect::defect:x": "ob-a::defect", "__proto__": "constructor"}])
    confirmed_as("a_check_that_the_project_does_not_have_says_nothing",
                 "Decision 0104 rule 4: nobody can say what a check is that the project doesn't have. The goal names ob-y::defect:z, which is missing, and two planted defects whose own checks are missing, because their provider rejected them. One of those has the empty name. None of them stands in the baseline.",
                 ["ob-b::defect:x::defect:y", "::defect:w", "ob-y::defect:z"], {"ob-b::defect:x::defect:y": "ob-b::defect:x", "::defect:w": ""},
                 None, [{"::defect:w": ""}, {"::defect:w": None}, {"ob-y::defect:z": None}, {"ob-b::defect:x": None}, {"ob-b::defect:x": None, "ob-y::defect:z": None}], met="open")

    # The same for the act that says that a check tests its criterion, for its one check.
    checks = {"ob-a": None, "ob-b": "ob-a", "ob-b::defect:x": "ob-b", "ob-a::defect:y": "ob-a"}
    three = {"owner": "owner-1", "worker": "worker-1", "children": [],
             "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]},
                          "c2": {"gate": "hard", "checked_by": ["ob-b::defect:x"]},
                          "c3": {"gate": "hard", "checked_by": ["ob-b", "ob-a::defect:y"]}}}

    def tests(criterion: str, obligation: str, defects=None) -> dict:
        return {"append": {"kind": "act", "body": attest(act(target=link("i1", criterion, obligation, defects), lineage={"intent": "i1", "criterion": criterion, "kind": "match-check"}))}}

    def apart(count: int, weakest: str = "match-check") -> dict:
        return {"intents": {"i1": {"status": "open", "separation": {"weakest": "helper" if weakest == "confirm-baseline" else "self", "act": weakest, "apart_or_better": count, "of": 5}}}}

    said = {"ob-b": "ob-a"}
    scenario("a_pairing_says_what_its_check_is", "C36", "Decision 0104 rule 5: the act that says that a check tests its criterion holds what that check is, where its name doesn't say it. For ob-a that is nothing, although the goal has other checks. ob-b::defect:x is what its name says, but the check it is planted in is a planted defect itself. The last criterion names two checks. For ob-b the act must say what it is. For ob-a::defect:y its name says it all, and the old target still counts.",
             [({"append": {"kind": "act", "body": confirm("i1", three, defects=said)}}, apart(0)),
              (tests("c1", "ob-a", said), apart(0)),
              (tests("c1", "ob-a"), apart(1)),
              (tests("c2", "ob-b::defect:x"), apart(1)),
              (tests("c2", "ob-b::defect:x", {"ob-b": "ob-c"}), apart(1)),
              (tests("c2", "ob-b::defect:x", said), apart(2)),
              (tests("c3", "ob-b"), apart(2)),
              (tests("c3", "ob-b", said), apart(3)),
              (tests("c3", "ob-a::defect:y", said), apart(3)),
              (tests("c3", "ob-a::defect:y"), apart(4, "confirm-baseline"))],
             intents={"i1": three}, obligations=project(checks))


# What the scenarios of decisions 0099, 0097 and 0100 are made of. The intent is always i1.
ITSELF, LEFT_OUT = ["specification-code"], object()
DATED = {"condition": "See the live result.", "limit_days": 2}


def goal(**criteria) -> dict:
    return {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": criteria}


def by(*checks, gate="hard", **more) -> dict:
    return {"gate": gate, "checked_by": list(checks), **more}


def project(kinds: dict, planted: dict | None = None) -> dict:
    """The checks, each with the kind that its preimage gives, and the one it is planted in, if it is."""
    checks = {}
    for n, (name, kind) in enumerate(kinds.items(), 1):
        pre = dict(preimage(f"code{n} x"), kind=kind)
        if kind == "conformance":
            pre["inputs"].update(in_their_roles({"specified_by": [("a.spec", "spec")], "mapping": [("m.map", f"map{n}")], "targets": [("a.code", f"code{n} x")]}, []))
        if kind is LEFT_OUT:
            del pre["kind"]
        checks[name] = {"preimage": pre, **({"defect_of": planted[name]} if planted and name in planted else {})}
    return checks


def ran(checks: dict, name: str, level: str = "bounded", verdict: str = "passed", **more) -> dict:
    """A result of this check. `more` are further fields of its record."""
    entry = evidence(name, checks[name]["preimage"], level=level, verdict=verdict)
    entry["append"]["body"].update(more)
    return entry


def confirmed(intent: dict, vouched: bool = False, **said) -> dict:
    record = confirm("i1", intent, **said)
    return {"append": {"kind": "act", "body": attest(record) if vouched else record}}


def handed_over(intent: dict, **said) -> dict:
    return {"intent": "i1", "baseline": baseline(intent, **said), "confirmation": canonical.identity(confirm("i1", intent, **said)), "delivered_at": 100}


def seen(intent: dict, criterion: str, at: int = 500, now: dict | None = None, grant: str | None = None, **said) -> dict:
    """An observation of the criterion. `now` is the criterion as the exception `grant` has changed it."""
    handed = handed_over(intent, **said)
    return {"append": {"kind": "act", "body": {
        **confirm("i1", intent, **said), "kind": "close-deferred", "lineage": {"intent": "i1", "kind": "close-deferred"}, "observed_at": at,
        "target": canonical.identity({"intent": "i1", "baseline": handed["baseline"], "criterion": criterion,
                                      "criterion_identity": canonical.identity(as_confirmed(now or intent["criteria"][criterion])),
                                      "delivery": canonical.identity(handed), "grant": grant, "observed_at": at})}}}


def exception(intent: dict, moved: dict, **said) -> dict:
    """The act by which the owner puts criteria behind another gate: for each the gate it had and the one it gets."""
    changes = []
    for criterion, (before, after) in moved.items():
        changes.append({"what": f"criteria/{criterion}/gate", "from": before, "to": after})
        for gate, one, other in ((after, "from", "to"), (before, "to", "from")):  # the schedule comes with the deferred gate, and goes with it
            if gate == "deferred":
                changes += [{"what": f"criteria/{criterion}/{field}", one: "null", other: json.dumps(value)} for field, value in DATED.items()]
    delta = {"name": "regate", "intent": "i1", "ticket": "gate-1", "granted_by": "owner-1", "reason": "What the release needs has changed.", "changes": changes}
    return {**confirm("i1", intent, **said), "kind": "grant-amendment", "ticket": "gate-1", "lineage": {"intent": "i1", "kind": "grant-amendment"},
            "target": canonical.identity({"baseline": baseline(intent, **said), "amendment": delta}), "amendment": delta}


def tests(criterion: str, obligation: str) -> dict:
    return {"append": {"kind": "act", "body": attest(act(target=link("i1", criterion, obligation), lineage={"intent": "i1", "criterion": criterion, "kind": "match-check"}))}}


def sampled(intent: dict, checks: dict, criterion: str, check: str, now: dict | None = None, grant: str | None = None, **said) -> list[dict]:
    """The entries that fill every slot of this criterion's sample with a pass."""
    judged = now or intent["criteria"][criterion]
    target = canonical.identity({"intent": "i1", "baseline": baseline(intent, **said), "criterion": criterion, "criterion_identity": canonical.identity(as_confirmed(judged)),
                                 "obligation": check, "core_key": canonical.identity(checks[check]["preimage"]), "platform": "p1",
                                 "confirmation": canonical.identity(confirm("i1", intent, **said)), "grant": grant})
    entries = []
    for slot in range(1, judged["varying"][check]["runs"] + 1):
        given = {"target": target, "slot": slot, "writer": "kernel-a"}
        entries += [{"append": {"kind": "sample-assignment", "body": given}},
                    {"append": {"kind": "sample-result", "body": {"assignment": canonical.identity(given), "writer": "kernel-a", "receipt": ident(f"run {slot} for {criterion}"), "verdict": "passed"}}}]
    return entries


def whether_code_was_looked_at(scenario, policy: dict) -> None:
    """Decision 0099: checks that looked at no code give their criterion no level, until its owner confirms that it is about the
    specification itself. What each step expects was worked out by hand from conformance/README.md."""
    itself, left_out = ITSELF, LEFT_OUT

    def shows(levels: dict, no_code: dict, project_status: str | None = None, **more) -> dict:
        """`no_code` gives for each criterion that no check of code stands behind the level that its checks reach, and whether its
        owner's declaration counts. Every other criterion must be missing in the report's list."""
        named = {c: {"level": level, "declared": declared} for c, (level, declared) in no_code.items()}
        return {"intents": {"i1": {"criterion_levels": levels, **({"no_code_checked": named} if named else {}), **more}},
                **({"project": {"status": project_status}} if project_status else {})}

    exactly = [["intents", "i1", "criterion_levels"], ["intents", "i1", "no_code_checked"]]
    checks, of_model = project({"model": "specification", "unit": "check"}), {"model": "specification"}

    intent = goal(c1=by("model"), c2=by("unit", gate="soft"))
    scenario("a_model_alone_gives_the_code_no_level", "C31", "Decision 0099 rule 3: only a specification was checked for c1. It is met as soon as that check has passed, but it shows no level, and the report says what the check reaches. A test for c2 changes nothing about it.",
             [(confirmed(intent, kinds=of_model), shows({"c1": "none", "c2": "none"}, {"c1": ("none", False)}, "unknown", status="open", score={"met": 0, "of": 2})),
              (ran(checks, "model"), shows({"c1": "none", "c2": "none"}, {"c1": ("bounded", False)}, "passed", status="fulfilled", score={"met": 1, "of": 2}, shown={"level": "none", "weakest_criterion": "c1"})),
              (ran(checks, "unit", "sampled"), shows({"c1": "none", "c2": "sampled"}, {"c1": ("bounded", False)}, "passed", status="fulfilled", score={"met": 2, "of": 2}, shown={"level": "none", "weakest_criterion": "c1"}))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    said, unsaid, alone = goal(c1=by("model", not_applicable=itself)), goal(c1=by("model")), {"model": checks["model"]}
    waits = shows({"c1": "none"}, {"c1": ("bounded", False)}, "unknown", status="draft", shown={"level": "none", "weakest_criterion": "c1"})
    counts = shows({"c1": "bounded"}, {"c1": ("bounded", True)}, "passed", status="fulfilled", shown={"level": "bounded", "weakest_criterion": "c1"})

    def gate(to: str) -> dict:
        return {"set_gate": {"intent": "i1", "criterion": "c1", "to": to}}
    scenario("an_owner_confirms_that_a_criterion_is_about_the_specification", "C31", "Decision 0099 rule 4: c1 declares that the link from the specification to the code doesn't apply. That counts once its owner has confirmed the goal with the declaration, and not when somebody else has, or when the goal was confirmed without it. A changed gate ends it until the goal stands again as it was confirmed. While the gate is deferred, the report names no criterion at all. A check that failed shows no level either way.",
             [(ran(checks, "model"), waits), (confirmed(said, kinds=of_model, actor="someone-else"), waits), (confirmed(unsaid, kinds=of_model), waits),
              (confirmed(said, kinds=of_model), counts), (gate("soft"), waits), (gate("deferred"), shows({"c1": "none"}, {}, "unknown", status="draft")), (gate("hard"), counts),
              (ran(checks, "model", verdict="failed"), shows({"c1": "none"}, {"c1": ("none", True)}, "failed", status="open"))],
             intents={"i1": said}, obligations=alone, whole=exactly)
    scenario("a_declaration_counts_at_the_policys_floor_and_not_below_it", "C31", "Decision 0099 rule 4: the policy asks for a confirmation by a session apart. The owner's word alone is below that, so it confirms neither the goal nor its declaration. Vouched for by a harness it does.",
             [(ran(checks, "model"), {}), (confirmed(said, kinds=of_model), waits), (confirmed(said, vouched=True, kinds=of_model), counts)],
             intents={"i1": said}, obligations=alone, pol=dict(policy, floors=dict(policy["floors"], **{"confirm-baseline": "apart"})), whole=exactly)

    links = {"c1": ["code-runs"], "c2": ["runs-world"], "c3": ["code-runs", "runs-world"], "c4": ["code-runs", "specification-code"], "c5": ["code-runs", "runs-world", "specification-code"]}
    intent = goal(**{c: by("model", not_applicable=declared) for c, declared in links.items()})
    scenario("a_declaration_about_another_link_says_nothing_about_the_code", "C31", "Decision 0099 rule 4: only specification-code says that a criterion is about the specification, alone or beside other links. The other two say nothing about it, confirmed or not.",
             [(ran(checks, "model"), shows(dict.fromkeys(links, "none"), {c: ("bounded", False) for c in links}, "unknown", status="draft")),
              (confirmed(intent, kinds=of_model), shows({"c1": "none", "c2": "none", "c3": "none", "c4": "bounded", "c5": "bounded"},
                                                       {"c1": ("bounded", False), "c2": ("bounded", False), "c3": ("bounded", False), "c4": ("bounded", True), "c5": ("bounded", True)},
                                                       "passed", status="fulfilled", shown={"level": "none", "weakest_criterion": "c1"}))],
             intents={"i1": intent}, obligations=alone, whole=exactly)

    checks = project({"model": "specification", "unit": "check", "seam": "conformance"})
    intent = goal(c1=by("model", "unit"), c2=by("model", "unit", not_applicable=itself), c3=by("model", "seam"), c4=by("unit", not_applicable=itself), c5=by("model"))
    nothing = {"c1": "none", "c2": "none", "c3": "none", "c4": "none", "c5": "none"}
    scenario("a_check_of_code_beside_a_model_gives_the_weaker_level", "C31", "Decision 0099 rule 3: with a test or a conformance check beside the model, somebody looked at code. The criterion then shows the weakest level of all its checks, as before, and a declaration has no meaning there. That holds before those checks have run, and when they fail. Only c5 has nobody who looked at code.",
             [(confirmed(intent, kinds={"model": "specification", "seam": "conformance"}), shows(nothing, {"c5": ("none", False)}, "unknown", status="open")),
              (ran(checks, "model", "proven"), shows(nothing, {"c5": ("proven", False)}, "unknown", status="open")),
              (ran(checks, "unit", "sampled"), shows({**nothing, "c1": "sampled", "c2": "sampled", "c4": "sampled"}, {"c5": ("proven", False)}, "unknown", status="open")),
              (ran(checks, "seam"), shows({"c1": "sampled", "c2": "sampled", "c3": "bounded", "c4": "sampled", "c5": "none"}, {"c5": ("proven", False)}, "passed", status="fulfilled")),
              (ran(checks, "unit", "sampled", verdict="failed"), shows({**nothing, "c3": "bounded"}, {"c5": ("proven", False)}, "failed", status="open"))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    x = "seam::defect:x"
    kinds = {"model": "specification", "part": "specification", "seam": "conformance", "look": "conformance", x: "conformance"}
    checks, intent = project(kinds, {x: "seam"}), goal(c1=by("seam"), c2=by("look"), c3=by("model"), c4=by("model", "seam"), c5=by("model", "look"), c6=by("model", x), c7=by("part", "seam"))
    nobody = dict.fromkeys(intent["criteria"], "none")
    whole = {"c1": "bounded", "c2": "asserted", "c3": "none", "c4": "bounded", "c5": "asserted", "c6": "none", "c7": "sampled"}
    scenario("a_conformance_check_is_a_look_at_code", "C31", "Decision 0100 rules 7 and 8: a conformance check judged code, so a criterion may rest on it alone and shows the level it reached. If it only looked whether the mapping is complete, that is an assertion. Beside a model the weaker level of the two counts, whichever it is. It says nothing about another criterion with the model alone, and a planted defect of it is no look at code.",
             [(confirmed(intent, kinds=kinds), shows(nobody, {"c3": ("none", False), "c6": ("none", False)}, "unknown", status="open")),
              (ran(checks, "model", "proven"), shows(nobody, {"c3": ("proven", False), "c6": ("none", False)}, "unknown", status="open")),
              (ran(checks, "look", "asserted"), shows({**nobody, "c2": "asserted", "c5": "asserted"}, {"c3": ("proven", False), "c6": ("none", False)}, "unknown", status="open")),
              (ran(checks, x), {}), (ran(checks, "part", "sampled"), shows({**nobody, "c2": "asserted", "c5": "asserted"}, {"c3": ("proven", False), "c6": ("bounded", False)}, "unknown", status="open")),
              (ran(checks, "seam"), shows(whole, {"c3": ("proven", False), "c6": ("bounded", False)}, "passed", status="fulfilled", shown={"level": "none", "weakest_criterion": "c3"})),
              (ran(checks, "seam", verdict="failed"), shows({**whole, "c1": "none", "c4": "none", "c7": "none"}, {"c3": ("proven", False), "c6": ("bounded", False)}, "failed", status="open"))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    x, y = "unit::defect:x", "model::defect:y"
    checks = project({"model": "specification", "unit": "check", x: "check", y: "specification"}, {x: "unit", y: "model"})
    intent = goal(c1=by("model", x), c2=by(x), c3=by(y), c4=by("unit", x), c5=by("model", "unit", x))
    scenario("a_planted_defect_is_no_look_at_code", "C31", "Decision 0099 rule 3: a planted defect shows that its check notices a mistake. It doesn't say whether the code has one, so beside a model it is no look at code, although its kind is check. A criterion that rests on nothing but planted defects of a test keeps the level it had, because no check of another kind stands behind it. One that rests on a planted defect of a model shows none.",
             [(confirmed(intent, kinds={"model": "specification", y: "specification"}), shows(nothing, {"c1": ("none", False), "c3": ("none", False)}, "unknown", status="open")),
              (ran(checks, "model"), {}), (ran(checks, "unit", "sampled"), {}), (ran(checks, x), {}),
              (ran(checks, y), shows({"c1": "none", "c2": "bounded", "c3": "none", "c4": "sampled", "c5": "sampled"}, {"c1": ("bounded", False), "c3": ("bounded", False)}, "passed", status="fulfilled"))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    other = {"built": "build", "again": "reproducibility", "odd": "Check", "empty": "", "without": left_out, "number": 7, "null": None, "list": ["check"]}
    checks = project({**other, "unit": "check"})
    intent = goal(**{f"c{n}": by(name) for n, name in enumerate(other, 1)}, c9=by("built", "unit"), d1=by("built", not_applicable=itself))
    unseen = {f"c{n}": "none" for n in range(1, 9)}
    scenario("a_build_or_a_kind_that_nobody_can_read_is_no_look_at_code", "C31", "Decision 0099 rule 3: a build looked at no code, and neither did a check whose kind nobody knows: a word that is spelt otherwise, an empty one, none at all, a number, null or a list. A test beside it did. An owner can declare it for such a criterion too. A confirmation gives each word as it stands, and null where there is no text.",
             [(ran(checks, name), {}) for name in checks]
             + [(confirmed(intent, kinds={"built": "build", "again": "reproducibility", "odd": "Check", "empty": "", "without": None, "number": None, "null": None, "list": None}),
                 shows({**unseen, "c9": "bounded", "d1": "bounded"}, {**{c: ("bounded", False) for c in unseen}, "d1": ("bounded", True)}, "passed", status="fulfilled"))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    checks = project({"model": "specification", "unit": "check"})
    intent = goal(c1=by(not_applicable=itself), c2=by("gone", not_applicable=itself), c3=by("gone", "model"), c4=by("gone", "unit"), c5=by("model", not_applicable=itself))
    scenario("a_criterion_without_a_check_is_not_about_the_specification", "C31", "Decision 0099 rule 3: c1 has no check, and c2 only one that the project doesn't have. Nobody knows whether that one looked at code, so the report names neither, whatever they declare. Beside the check of the model it changes nothing about c3, which isn't met.",
             [(ran(checks, "model"), {}), (ran(checks, "unit"), {}),
              (confirmed(intent, kinds=of_model), shows({"c1": "none", "c2": "none", "c3": "none", "c4": "none", "c5": "bounded"}, {"c3": ("none", False), "c5": ("bounded", True)}, "unknown", status="uncovered"))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    dated = {"condition": "See the live result.", "limit_days": 2}
    intent = goal(c1=by("unit"), c2=by("model", gate="deferred", **dated), c3=by("model", gate="soft"), c4=by("model", gate="deferred", not_applicable=itself, **dated))
    handed = {"intent": "i1", "baseline": baseline(intent, kinds=of_model), "confirmation": canonical.identity(confirm("i1", intent, kinds=of_model)), "delivered_at": 100}
    seen = {**confirm("i1", intent, kinds=of_model), "kind": "close-deferred", "lineage": {"intent": "i1", "kind": "close-deferred"}, "observed_at": 500,
            "target": canonical.identity({"intent": "i1", "baseline": handed["baseline"], "criterion": "c2", "criterion_identity": canonical.identity({"words": "", "gate": "deferred", "checked_by": ["model"], **dated}),
                                          "delivery": canonical.identity(handed), "grant": None, "observed_at": 500})}
    before = {"c1": "bounded", "c2": "none", "c3": "none", "c4": "none"}
    scenario("a_deferred_criterion_is_judged_by_its_observation_and_not_by_a_kind", "C31", "Decision 0099 rule 9: whoever makes the observation looks at the thing itself. So a deferred criterion that it closes shows asserted, although its only check is one of a specification, and the report never names a deferred criterion, declared or not. The soft one beside it is named as ever.",
             [(ran(checks, "model"), {}), (ran(checks, "unit"), {}), (confirmed(intent, kinds=of_model), shows(before, {"c3": ("bounded", False)}, "passed", status="delivered")),
              ({"append": {"kind": "delivery", "body": handed}}, shows(before, {"c3": ("bounded", False)}, "passed", status="delivered")),
              ({"append": {"kind": "act", "body": seen}}, shows({**before, "c2": "asserted"}, {"c3": ("bounded", False)}, "passed", status="delivered"))],
             intents={"i1": intent}, obligations=checks, as_of=1000, whole=exactly)

    intent = goal(c1=by("unit"), c2=by("model", gate="deferred", **dated), c3=by("model"), c4=by("model", not_applicable=itself), c5=by("model", gate="deferred", not_applicable=itself, **dated))

    def moves(criterion: str, *gates: str) -> list[dict]:
        schedule = [(field, json.dumps(value)) for field, value in dated.items()]
        return [{"what": f"criteria/{criterion}/gate", "from": gates[0], "to": gates[1]},
                *({"what": f"criteria/{criterion}/{field}", "from": "null" if gates[1] == "deferred" else value, "to": value if gates[1] == "deferred" else "null"} for field, value in schedule)]
    delta = {"name": "regate", "intent": "i1", "ticket": "gate-1", "granted_by": "owner-1", "reason": "The observation comes later for one and is not needed for two.",
             "changes": [*moves("c2", "deferred", "hard"), *moves("c3", "hard", "deferred"), *moves("c5", "deferred", "hard")]}
    grant = {**confirm("i1", intent, kinds=of_model), "kind": "grant-amendment", "ticket": "gate-1", "lineage": {"intent": "i1", "kind": "grant-amendment"},
             "target": canonical.identity({"baseline": baseline(intent, kinds=of_model), "amendment": delta}), "amendment": delta}
    scenario("an_exception_settles_a_gate_before_anybody_asks_for_code", "C31", "Decision 0099 rule 9: which gate a criterion has is settled first. The exception makes c2 and c5 hard, so the report names them now, with the level that an exception leaves at most. It makes c3 deferred, so that one is named no more. A declaration stays with its criterion, and is shown with it.",
             [(ran(checks, "model"), {}), (ran(checks, "unit"), {}),
              (confirmed(intent, kinds=of_model), shows({"c1": "bounded", "c2": "none", "c3": "none", "c4": "bounded", "c5": "none"}, {"c3": ("bounded", False), "c4": ("bounded", True)}, "passed", status="delivered")),
              ({"append": {"kind": "act", "body": grant}}, shows({"c1": "bounded", "c2": "none", "c3": "none", "c4": "bounded", "c5": "asserted"}, {"c2": ("asserted", False), "c4": ("bounded", True), "c5": ("asserted", True)}, "passed", status="delivered",
                                                               amended_criteria={"c5": {"words": "", "gate": "hard", "checked_by": ["model"], "not_applicable": itself}}))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    # What the owner confirms: the declaration, and the kind of each check.
    pair = project({"ob-a": "check", "ob-b": "check"})
    declared = goal(c1=by("ob-a", not_applicable=itself), c2=by("ob-b", gate="deferred"))
    scenario("a_not_applicable_declaration_is_part_of_the_baseline", "C29", "A criterion's not_applicable declaration is part of the baseline the owner confirms (issue 249): a confirmation of the baseline without it confirms nothing, and one of the baseline with it does. Its check is one of code here, so the declaration changes no level (decision 0099).",
             [(confirmed(goal(c1=by("ob-a"), c2=by("ob-b", gate="deferred"))), {"intents": {"i1": {"status": "draft"}}}), (confirmed(declared), {"intents": {"i1": {"status": "open"}}})],
             intents={"i1": declared}, obligations=pair)

    turned = {"ob-a": pair["ob-a"], "ob-b": {"preimage": dict(pair["ob-b"]["preimage"], kind="specification")}}
    intent, old = goal(c1=by("ob-a"), c2=by("ob-b")), {"ob-b": "specification"}

    def stands(status: str, project_status: str, kinds=None) -> dict:
        return {"intents": {"i1": {"status": status, "baseline": baseline(intent, kinds=kinds)}}, "project": {"status": project_status}}
    scenario("a_check_that_turned_from_a_specification_to_code_ends_the_confirmation", "C29", "Decision 0099 rules 2 and 10: ob-b checked a specification when the goal was confirmed. Now it says that it checks code, under the same name. The confirmation from before doesn't count any more, nor the result, and a new one that still says specification doesn't either. As soon as the check says again what was confirmed, both count again.",
             [(ran(turned, "ob-a"), {}), (ran(turned, "ob-b"), {}), (confirmed(intent, kinds=old), stands("fulfilled", "passed", old)),
              ({"change": {"obligation": "ob-b", "preimage": pair["ob-b"]["preimage"]}}, stands("draft", "unknown")), (confirmed(intent, kinds=old), stands("draft", "unknown")),
              (confirmed(intent), stands("open", "unknown")), (ran(pair, "ob-b"), stands("fulfilled", "passed")),
              ({"change": {"obligation": "ob-b", "preimage": turned["ob-b"]["preimage"]}}, stands("fulfilled", "passed", old))],
             intents={"i1": intent}, obligations=turned)

    def confirmed_as(name: str, why: str, intent: dict, checks: dict, right: dict, wrong: list[dict], met: str) -> None:
        """Every check has passed. No confirmation with what is in `wrong` counts, and the one with what is in `right` does."""
        is_so = {"baseline": baseline(intent, **right)}
        scenario(name, "C29", why, [(ran(checks, check), {}) for check in checks]
                 + [(confirmed(intent, **other), {"intents": {"i1": {"status": "draft", **is_so}}, "project": {"status": "unknown"}}) for other in wrong]
                 + [(confirmed(intent, **right), {"intents": {"i1": {"status": met, **is_so}}, "project": {"status": "passed" if met == "fulfilled" else "unknown"}})],
                 intents={"i1": intent}, obligations=checks)

    odd = {"ob-b": "specification", "without": None, "number": None, "__proto__": "specification"}
    confirmed_as("a_confirmation_gives_the_kind_of_each_check_that_is_not_check",
                 "Decision 0099 rule 10: the baseline gives the kind of each check that isn't check, and null where a preimage gives none that is text. It gives nothing for a check of code, or for one that the project doesn't have. A name that a language uses for itself is a name like any other.",
                 goal(c1=by("ob-a", "ob-b", "gone"), c2=by("without", "number", "__proto__", "constructor")),
                 project({"ob-a": "check", "ob-b": "specification", "without": left_out, "number": 7, "__proto__": "specification", "constructor": "check"}), {"kinds": odd},
                 [{}, {"kinds": {}}, {"kinds": {**odd, "ob-a": "check"}}, {"kinds": {**odd, "ob-b": "build"}}, {"kinds": {**odd, "ob-b": None}}, {"kinds": {**odd, "number": "7"}}, {"kinds": {**odd, "gone": None}},
                  {"kinds": {name: kind for name, kind in odd.items() if name != "without"}}, {"kinds": {name: kind for name, kind in odd.items() if name != "__proto__"}}, {"kinds": sorted(odd)}, {"defects": odd}], "open")
    chain = {x: "check", "unit": "specification", "ob-b": "build"}
    chained = {"defects": {"unit": "ob-b"}, "kinds": {"unit": "specification", "ob-b": "build"}}
    confirmed_as("the_kind_of_the_check_that_a_planted_defect_is_planted_in_counts_too",
                 "Decision 0099 rule 10: the goal rests on one planted defect of unit alone. The baseline gives the kinds of unit and of ob-b, in which unit is planted, although the goal names neither, and nothing of ob-z. A project with such a mix of kinds is refused. A kernel that is asked about it says of each what it is.",
                 goal(c1=by(x)), project({**chain, "ob-z": "specification"}, {x: "unit", "unit": "ob-b"}), chained,
                 [{}, {"defects": chained["defects"]}, {"kinds": chained["kinds"]}, {**chained, "kinds": {"unit": "specification"}}, {**chained, "kinds": {"ob-b": "build"}}, {**chained, "kinds": {**chained["kinds"], "ob-z": "specification"}}], "fulfilled")

    checks = project({"ob-a": "check", "model": "specification", y: "specification"}, {y: "model"})
    intent, both = goal(c1=by("ob-a"), c2=by(y)), {"model": "specification", y: "specification"}

    def tests(criterion: str, obligation: str, kinds=None) -> dict:
        return {"append": {"kind": "act", "body": attest(act(target=link("i1", criterion, obligation, kinds=kinds), lineage={"intent": "i1", "criterion": criterion, "kind": "match-check"}))}}

    def apart(count: int, weakest: str = "match-check") -> dict:
        return {"intents": {"i1": {"status": "open", "separation": {"weakest": "helper" if weakest == "confirm-baseline" else "self", "act": weakest, "apart_or_better": count, "of": 3}}}}
    scenario("a_pairing_says_which_kind_its_check_is", "C36", "Decision 0099 rule 10: the act that says that a check tests its criterion holds the kind of that check, and of the one it is planted in, where it isn't check. For ob-a that is nothing, although the goal has other checks.",
             [(confirmed(intent, kinds=both), apart(0)), (tests("c1", "ob-a", both), apart(0)), (tests("c1", "ob-a"), apart(1)), (tests("c2", y), apart(1)), (tests("c2", y, {y: "specification"}), apart(1)),
              (tests("c2", y, both), apart(2, "confirm-baseline"))],
             intents={"i1": intent}, obligations=checks)


def what_level_a_policy_asks_for(scenario, policy: dict) -> None:
    """Decision 0097: a criterion is met only at the level that the policy asks of its gate, and the report says what keeps one below
    it. What each step expects was worked out by hand from conformance/README.md."""
    exactly = [["intents", "i1", "criterion_levels"], ["intents", "i1", "below_minimum"]]

    def asking(floors: dict | None = None, **by_gate) -> dict:
        return dict(policy, min_shown=by_gate, floors={**policy["floors"], **(floors or {})})

    def shows(status: str, met: int, levels: dict, below: dict, project_status: str, **more) -> dict:
        """`below` gives for each criterion below its minimum the level asked for, the checks that reach less, and the rules that
        allow less. Every other criterion must be missing in the report's list."""
        named = {c: {"level": levels[c], "asked": asked, "checks": less, "capped_by": rules} for c, (asked, less, *rules) in below.items()}
        return {"intents": {"i1": {"status": status, "score": {"met": met, "of": len(levels)}, "criterion_levels": levels,
                                   **({"below_minimum": named} if named else {}), **more}}, "project": {"status": project_status}}

    checks = project({"unit": "check", "lint": "check"})
    intent = goal(c1=by("unit"), c2=by("lint", gate="soft"))
    waits = {"c1": ("bounded", {"unit": "sampled"})}
    scenario("a_hard_criterion_counts_only_at_the_level_that_policy_asks_for", "C38", "Decision 0097 rule 1: the policy asks bounded of hard criteria and nothing of soft ones. The check behind c1 has passed at sampled, so c1 isn't met, its goal stays open, and the report says which check is too weak. A pass at exactly bounded is enough. A failure after that counts as ever, and then the level isn't what is missing.",
             [(confirmed(intent), shows("open", 0, {"c1": "none", "c2": "none"}, {}, "unknown")),
              (ran(checks, "unit", "sampled"), shows("open", 0, {"c1": "sampled", "c2": "none"}, waits, "unknown")),
              (ran(checks, "lint", "asserted"), shows("open", 1, {"c1": "sampled", "c2": "asserted"}, waits, "unknown")),
              (ran(checks, "unit"), shows("fulfilled", 2, {"c1": "bounded", "c2": "asserted"}, {}, "passed")),
              (ran(checks, "unit", verdict="failed"), shows("open", 1, {"c1": "none", "c2": "asserted"}, {}, "failed"))],
             intents={"i1": intent}, obligations=checks, pol=asking(hard="bounded"), whole=exactly)
    scenario("a_soft_criterion_below_its_minimum_only_lowers_the_score", "C38", "Decision 0097 rule 2: the policy asks bounded of soft criteria and nothing of hard ones, so c1 counts at asserted. c2 lowers the score until its check reaches what is asked, and holds nothing back. Before that check has run, its level isn't what c2 lacks, and the report doesn't name it.",
             [(confirmed(intent), {}), (ran(checks, "unit", "asserted"), shows("fulfilled", 1, {"c1": "asserted", "c2": "none"}, {}, "passed")),
              (ran(checks, "lint", "sampled"), shows("fulfilled", 1, {"c1": "asserted", "c2": "sampled"}, {"c2": ("bounded", {"lint": "sampled"})}, "passed")),
              (ran(checks, "lint", "proven"), shows("fulfilled", 2, {"c1": "asserted", "c2": "proven"}, {}, "passed"))],
             intents={"i1": intent}, obligations=checks, pol=asking(soft="bounded"), whole=exactly)
    scenario("a_minimum_of_none_asks_for_nothing", "C38", "Decision 0097 rule 1: none is a level like any other, and every criterion reaches it. Both checks have passed, and their records say none for the level. The policy asks none of hard criteria, so c1 counts. It asks asserted of soft ones, so c2 doesn't until its check reaches that.",
             [(confirmed(intent), {}), (ran(checks, "unit", "none"), shows("fulfilled", 1, {"c1": "none", "c2": "none"}, {}, "passed")),
              (ran(checks, "lint", "none"), shows("fulfilled", 1, {"c1": "none", "c2": "none"}, {"c2": ("asserted", {"lint": "none"})}, "passed")),
              (ran(checks, "lint", "asserted"), shows("fulfilled", 2, {"c1": "none", "c2": "asserted"}, {}, "passed"))],
             intents={"i1": intent}, obligations=checks, pol=asking(hard="none", soft="asserted"), whole=exactly)
    alone = {"baseline": baseline(intent), "gates": {"hard": 1, "soft": 1, "deferred": 0, "deferred_open": 0}, "shown": {"level": "none", "weakest_criterion": "c1"},
             "check_levels": {"c1": {"unit": "none"}, "c2": {"lint": "none"}},
             "exceptions": {"counted": 0, "below_floor": 0, "records": []}, "separation": {"weakest": "self", "act": "match-check", "apart_or_better": 0, "of": 3, "independence_verified": False}}
    scenario("a_minimum_that_names_no_gate_asks_for_nothing", "C38", "Decision 0097 rule 1: the policy has a place for minimums and none in it. So no criterion is asked for a level, and the report of the goal holds nothing that it wouldn't hold without that place.",
             [(confirmed(intent), {}), (ran(checks, "unit", "none"), {}), (ran(checks, "lint", "none"), shows("fulfilled", 2, {"c1": "none", "c2": "none"}, {}, "passed", **alone))],
             intents={"i1": intent}, obligations=checks, pol=asking(), whole=[["intents", "i1"]])

    # The names of the criteria say what the check behind each reaches. One has a name that a language uses for itself.
    reached = {"none": "none", "__proto__": "asserted", "observed": "observed", "sampled": "sampled", "bounded": "bounded", "proven": "proven"}
    checks = project(dict.fromkeys(reached, "check"))
    intent = goal(**{name: by(name) for name in reached})
    below = {name: ("sampled", {name: reached[name]}) for name in ("none", "__proto__", "observed")}
    scenario("the_scale_decides_which_levels_are_below_the_one_asked_for", "C38", "Decision 0097 rule 1: six hard criteria, one at each level of the scale, and the policy asks for sampled. none, asserted and observed are below that. sampled, bounded and proven aren't. A criterion and its check may have a name that a language uses for itself.",
             [(confirmed(intent), {}), *((ran(checks, name, level), {}) for name, level in list(reached.items())[:-1]),
              (ran(checks, "proven", "proven"), shows("open", 3, reached, below, "unknown"))],
             intents={"i1": intent}, obligations=checks, pol=asking(hard="sampled"), whole=exactly)

    checks = project({"unit": "check", "lint": "check"})
    intent = goal(c1=by("unit", gate="Hard"), c2=by("lint", gate="hard\u200b"))
    scenario("a_gate_nobody_can_read_is_held_to_the_minimum_of_hard_ones", "C38", "Decision 0097 rule 1: a gate that nobody can read counts as hard, so it is asked for the level of a hard one, although the policy asks nothing of soft and deferred ones.",
             [(confirmed(intent), {}), (ran(checks, "unit", "sampled"), {}),
              (ran(checks, "lint", "sampled"), shows("open", 0, {"c1": "sampled", "c2": "sampled"}, {"c1": ("bounded", {"unit": "sampled"}), "c2": ("bounded", {"lint": "sampled"})}, "unknown")),
              (ran(checks, "unit"), {}), (ran(checks, "lint"), shows("fulfilled", 2, {"c1": "bounded", "c2": "bounded"}, {}, "passed"))],
             intents={"i1": intent}, obligations=checks, pol=asking(hard="bounded", soft="none", deferred="none"), whole=exactly)

    intent = goal(c1=by("unit"), c2=by("lint", gate="deferred", **DATED), c3=by(gate="deferred", **DATED))
    late = goal(c1=by("unit"), c2=by("lint", gate="deferred", **DATED))
    counts, waits = {"hard": 1, "soft": 0, "deferred": 2}, {"c1": ("bounded", {"unit": "sampled"})}
    for name, asked, met, says in (("a_minimum_for_deferred_criteria_keeps_none_of_them_open", "observed", 1, "the policy asks observed of them, and a report shows asserted at most. So they stay out of the score, and the report says why"),
                                   ("an_observation_reaches_a_minimum_of_asserted", "asserted", 3, "the policy asks asserted of them, and that is what an observation gives")):
        def of(*closed: str) -> dict:
            return {c: ("observed", {}, "observation") for c in closed} if asked == "observed" else {}
        only, one = {"c1": "bounded", "c2": "none", "c3": "none"}, 1 if asked == "observed" else 2
        scenario(name, "C38", f"Decision 0097 rules 1 and 2: an observation alone closes a deferred criterion, c2 with a check behind it and c3 with none. Here {says}. Either way the goal is fulfilled once both are closed. Until then neither is named, whatever the check behind c2 reaches.",
                 [(confirmed(intent), {}), (ran(checks, "unit", "sampled"), shows("open", 0, {**only, "c1": "sampled"}, waits, "unknown", gates={**counts, "deferred_open": 2})),
                  (ran(checks, "unit"), shows("delivered", 1, only, {}, "passed", gates={**counts, "deferred_open": 2})),
                  (ran(checks, "lint", "proven"), shows("delivered", 1, only, {}, "passed", gates={**counts, "deferred_open": 2})),
                  ({"append": {"kind": "delivery", "body": handed_over(intent)}}, shows("delivered", 1, only, {}, "passed", gates={**counts, "deferred_open": 2})),
                  (seen(intent, "c2"), shows("delivered", one, {**only, "c2": "asserted"}, of("c2"), "passed", gates={**counts, "deferred_open": 1})),
                  (seen(intent, "c3"), shows("fulfilled", met, {"c1": "bounded", "c2": "asserted", "c3": "asserted"}, of("c2", "c3"), "passed", gates={**counts, "deferred_open": 0}))],
                 intents={"i1": intent}, obligations=checks, pol=asking(hard="bounded", deferred=asked), as_of=1000, whole=exactly)
    scenario("an_observation_that_came_too_late_leaves_no_level_to_ask_about", "C38", "Decision 0097 rule 6: the observation is one second later than the limit allows, so it closes nothing. That is what c2 lacks, and the report says so with its schedule. Its level isn't named, although the policy asks for one. That of c1 is, as long as it is too low.",
             [(confirmed(late), {}), (ran(checks, "unit", "sampled"), shows("open", 0, {"c1": "sampled", "c2": "none"}, waits, "unknown")), (ran(checks, "unit"), {}), (ran(checks, "lint"), {}),
              ({"append": {"kind": "delivery", "body": handed_over(late)}}, {}),
              (seen(late, "c2", at=100 + 2 * 86400 + 1), shows("overdue", 1, {"c1": "bounded", "c2": "none"}, {}, "unknown", gates={"hard": 1, "soft": 0, "deferred": 1, "deferred_open": 1}))],
             intents={"i1": late}, obligations=checks, pol=asking(hard="bounded", deferred="proven"), as_of=100 + 3 * 86400, whole=exactly)

    intent = goal(c1=by("unit"), c2=by("lint", gate="soft"), c3=by("unit", "lint"))
    weak = ("bounded", {"unit": "sampled"})
    scenario("an_exception_changes_the_level_that_a_criterion_is_asked_for", "C38", "Decision 0097 rule 1: the policy asks bounded of hard criteria and asserted of soft ones. An exception makes c1 soft and c2 hard, and leaves both at asserted at most. That is enough for c1 now, and no longer for c2, although its check is a proof: the report names the exception and no check. c3 has the same two checks and no exception, so only the weak one is named there, until it is strong enough.",
             [(confirmed(intent), {}), (ran(checks, "unit", "sampled"), {}),
              (ran(checks, "lint", "proven"), shows("open", 1, {"c1": "sampled", "c2": "proven", "c3": "sampled"}, {"c1": weak, "c3": weak}, "unknown")),
              ({"append": {"kind": "act", "body": exception(intent, {"c1": ("hard", "soft"), "c2": ("soft", "hard")})}},
               shows("open", 1, {"c1": "asserted", "c2": "asserted", "c3": "sampled"}, {"c2": ("bounded", {}, "exception"), "c3": weak}, "unknown")),
              (ran(checks, "unit"), shows("open", 2, {"c1": "asserted", "c2": "asserted", "c3": "bounded"}, {"c2": ("bounded", {}, "exception")}, "unknown"))],
             intents={"i1": intent}, obligations=checks, pol=asking(hard="bounded", soft="asserted"), whole=exactly)

    intent = goal(c1=by("unit", "lint"))
    unmatched = shows("open", 0, {"c1": "asserted"}, {"c1": ("observed", {}, "match-check")}, "unknown")
    scenario("a_match_below_the_policys_floor_keeps_a_criterion_below_its_minimum", "C38", "Decision 0097 rule 6: both checks reach more than the policy asks. But nobody apart from the work has said that they test this criterion, and the policy wants that. So c1 shows asserted, and the report names that and no check, until the last of the two matches is on record.",
             [(confirmed(intent), {}), (ran(checks, "unit", "proven"), {}), (ran(checks, "lint", "sampled"), unmatched), (tests("c1", "unit"), unmatched),
              (tests("c1", "lint"), shows("fulfilled", 1, {"c1": "sampled"}, {}, "passed"))],
             intents={"i1": intent}, obligations=checks, pol=asking({"match-check": "apart"}, hard="observed"), whole=exactly)

    parent, child = {**goal(c1=by("unit")), "children": ["i2"]}, goal(c1=by("lint"))

    def family(met: list[int], levels: list[str], project_status: str) -> dict:
        """The parent and its child: how many criteria each counts as met, and the level that the one criterion of each shows."""
        def one(of: int, check: str, counted: int, level: str) -> dict:
            weak = {"below_minimum": {"c1": {"level": level, "asked": "bounded", "checks": {check: level}, "capped_by": []}}} if level == "sampled" else {}
            return {"status": "fulfilled" if counted == of else "open", "score": {"met": counted, "of": of}, "criterion_levels": {"c1": level}, **weak}
        return {"intents": {"i1": one(2, "unit", met[0], levels[0]), "i2": one(1, "lint", met[1], levels[1])}, "project": {"status": project_status}}
    scenario("a_child_below_its_minimum_holds_its_parent_open", "C38", "Decision 0097 rule 2: the policy asks bounded of hard criteria. First the parent's own is too weak, and only the parent says so. Then that one is a proof, and the child's is too weak. A goal is only as far as its children are, so both stay open, and only the child says why.",
             [({"append": {"kind": "act", "body": confirm("i1", parent)}}, {}), ({"append": {"kind": "act", "body": confirm("i2", child)}}, {}),
              (ran(checks, "unit", "sampled"), family([0, 0], ["sampled", "none"], "unknown")), (ran(checks, "unit", "proven"), family([1, 0], ["proven", "none"], "unknown")),
              (ran(checks, "lint", "sampled"), family([1, 0], ["proven", "sampled"], "unknown")), (ran(checks, "lint"), family([2, 1], ["proven", "bounded"], "passed"))],
             intents={"i1": parent, "i2": child}, obligations=checks, pol=asking(hard="bounded"), whole=[["intents", "i1", "below_minimum"], ["intents", "i2", "below_minimum"]])

    checks, of_model = project({"model": "specification"}), {"model": "specification"}
    intent, weak = goal(c1=by("model", not_applicable=ITSELF), c2=by("model")), {"model": "sampled"}
    both, nobody = ("bounded", weak, "no-code-checked"), ("bounded", {}, "no-code-checked")
    scenario("a_model_alone_is_below_every_minimum_until_its_owner_has_confirmed_it", "C38", "Decision 0097 rule 6 and decision 0099: both criteria rest on the check of a model alone, and nobody looked at code. c1 declares that it is about the model itself. Once its owner has confirmed that, only the weak check keeps it below, and a proof is enough for it. For c2 the proof changes one of two reasons: that nobody looked at code stays. A goal that nobody has confirmed says all of it too.",
             [(ran(checks, "model", "sampled"), shows("draft", 0, {"c1": "none", "c2": "none"}, {"c1": both, "c2": both}, "unknown")),
              (confirmed(intent, kinds=of_model), shows("open", 0, {"c1": "sampled", "c2": "none"}, {"c1": ("bounded", weak), "c2": both}, "unknown")),
              (ran(checks, "model", "proven"), shows("open", 1, {"c1": "proven", "c2": "none"}, {"c2": nobody}, "unknown"))],
             intents={"i1": intent}, obligations=checks, pol=asking(hard="bounded"), whole=exactly)

    checks = project({"unit": "check", "lint": "check"})
    intent = goal(c1=by("unit", "lint", varying={"unit": {"runs": 2, "agree": 2}}))
    first, second, third, last = sampled(intent, checks, "c1", "unit")
    nothing = shows("open", 0, {"c1": "none"}, {}, "unknown")
    for name, asked, both, alone, says in (
            ("a_sample_never_reaches_more_than_sampled", "bounded", ("bounded", {"unit": "sampled", "lint": "asserted"}, "varying"), ("bounded", {"unit": "sampled"}, "varying"),
             "the policy asks for bounded, which no sample reaches. So the report names the sampled check with that level, and the rule beside it. No better check of lint can change that"),
            ("a_sample_is_enough_where_the_policy_asks_for_sampled", "sampled", ("sampled", {"lint": "asserted"}), None,
             "the policy asks for sampled. The sample reaches it, so only the plain check beside it is named, until it is strong enough")):
        scenario(name, "C38", f"Decision 0097 rule 6: c1 samples unit, and lint is a plain check. An ordinary result of unit doesn't count for it, not even a proof, and while the sample isn't complete the level isn't what c1 lacks. Here {says}.",
                 [(confirmed(intent), {}), (ran(checks, "unit", "proven"), {}), (ran(checks, "lint", "asserted"), nothing), (first, {}), (second, nothing), (third, {}),
                  (last, shows("open", 0, {"c1": "asserted"}, {"c1": both}, "unknown")),
                  (ran(checks, "lint", "proven"), shows("open", 0, {"c1": "sampled"}, {"c1": alone}, "unknown") if alone else shows("fulfilled", 1, {"c1": "sampled"}, {}, "passed"))],
                 intents={"i1": intent}, obligations=checks, pol=asking(hard=asked), whole=exactly)

    # Everything that can keep a level down, at once. c1 becomes hard and c3 deferred by one exception, c2 stays as it is.
    both, once = {"model": "specification", "spec": "specification"}, {"model": {"runs": 1, "agree": 1}}
    checks = project(both)
    intent = goal(c1=by("model", "spec", gate="soft", varying=once), c2=by("spec"), c3=by("model", "spec", varying=once))
    grant = exception(intent, {"c1": ("soft", "hard"), "c3": ("hard", "deferred")}, kinds=both)
    given = {"grant": canonical.identity(grant), "kinds": both}
    now = {"c1": {**intent["criteria"]["c1"], "gate": "hard"}, "c3": {**intent["criteria"]["c3"], "gate": "deferred", **DATED}}
    for asked, first, second, third, says in (
            ("proven", ({"model": "sampled", "spec": "bounded"}, "exception", "match-check", "varying", "no-code-checked"), ({"spec": "bounded"}, "match-check", "no-code-checked"), ({}, "exception", "match-check", "observation"),
             "proven, and nothing here reaches it"),
            ("bounded", ({"model": "sampled"}, "exception", "match-check", "varying", "no-code-checked"), ({}, "match-check", "no-code-checked"), ({}, "exception", "match-check", "observation"),
             "bounded, which spec reaches. The sample doesn't, and none of the rules allows it"),
            ("sampled", ({}, "exception", "match-check", "no-code-checked"), ({}, "match-check", "no-code-checked"), ({}, "exception", "match-check", "observation"),
             "sampled, which both checks reach. A sample allows that much, and the other rules don't"),
            ("asserted", ({}, "no-code-checked"), ({}, "no-code-checked"), None,
             "asserted. Every rule allows that much but the one that nobody looked at code, and that one doesn't touch a deferred criterion, so c3 is met")):
        below = {c: (asked, *why) for c, why in (("c1", first), ("c2", second), ("c3", third)) if why}
        scenario(f"each_rule_that_allows_less_than_{asked}_is_named", "C38", f"Decision 0097 rule 6: the owner's exception has made c1 hard and c3 deferred. No match is on record, and the policy wants one. Both checks are checks of a specification. c1 and c3 sample one of them, and an observation has closed c3, whose sample nobody has filled. The policy asks for {says}. Each rule is named by itself, also where another one would be enough.",
                 [(confirmed(intent, kinds=both), {}), (ran(checks, "spec"), {}), ({"append": {"kind": "act", "body": grant}}, {}),
                  *((entry, {}) for entry in sampled(intent, checks, "c1", "model", now=now["c1"], **given)), ({"append": {"kind": "delivery", "body": handed_over(intent, kinds=both)}}, {}),
                  (seen(intent, "c3", now=now["c3"], **given), shows("open", 0 if third else 1, {"c1": "none", "c2": "none", "c3": "asserted"}, below, "unknown", gates={"hard": 2, "soft": 0, "deferred": 1, "deferred_open": 0}))],
                 intents={"i1": intent}, obligations=checks, pol=asking({"match-check": "apart"}, hard=asked, deferred=asked), as_of=1000, whole=exactly)

    x = "::defect:x"
    checks = project(dict.fromkeys(["failed", "never", "unshown", "loose", "weak", "clash", "loose" + x, "weak" + x], "check"), {"loose" + x: "loose", "weak" + x: "weak"})
    intent = goal(c1=by("failed"), c2=by("never"), c3=by("unshown"), c4=by("loose"), c5=by(), c6=by("gone"), c7=by("weak"), c8=by("weak", "never"), c9=by("clash"))
    nothing, apart = dict.fromkeys(intent["criteria"], "none"), {"isolation": "enforced"}
    scenario("a_criterion_that_lacks_something_else_is_not_named", "C38", "Decision 0097 rule 6: the policy asks proven of hard criteria, and no criterion here reaches it. Only c7 lacks nothing else. The check of c1 failed, that of c2 never ran, that of c3 isn't shown able to fail, that of c4 ran without isolation, c5 has none, c6 names one that the project doesn't have, c8 has one that never ran beside the weak one, and the results of c9 contradict each other. The report says each of these things elsewhere.",
             [(confirmed(intent), {}), (ran(checks, "failed", "proven", verdict="failed", **apart), {}), (ran(checks, "unshown", **apart), {}), (ran(checks, "loose"), {}), (ran(checks, "loose" + x, **apart), {}),
              (ran(checks, "weak" + x, **apart), {}), (ran(checks, "clash", **apart), {}), (ran(checks, "clash", verdict="failed", **apart), {}),
              (ran(checks, "weak", **apart), shows("uncovered", 0, {**nothing, "c7": "bounded"}, {"c7": ("proven", {"weak": "bounded"})}, "failed")),
              (ran(checks, "weak", "proven", **apart), shows("uncovered", 1, {**nothing, "c7": "proven"}, {}, "failed"))],
             intents={"i1": intent}, obligations=checks, pol=dict(asking(hard="proven"), non_vacuity=True, min_isolation="enforced"), whole=exactly)

    checks = project({"unit": "check", "unit" + x: "check"}, {"unit" + x: "unit"})
    intent = goal(c1=by("unit"), c2=by("unit" + x, gate="soft"))
    scenario("a_planted_defect_shows_at_any_level_that_its_check_can_fail", "C38", "Decision 0097 rule 3: the policy asks bounded of every criterion, and wants each check shown able to fail. The result of the planted defect is only asserted. It shows all the same that unit can fail, so c1 counts. c2 rests on that result itself, and is below its minimum.",
             [(confirmed(intent), {}), (ran(checks, "unit"), shows("open", 0, {"c1": "none", "c2": "none"}, {}, "unknown")),
              (ran(checks, "unit" + x, "asserted"), shows("fulfilled", 1, {"c1": "bounded", "c2": "asserted"}, {"c2": ("bounded", {"unit" + x: "asserted"})}, "passed"))],
             intents={"i1": intent}, obligations=checks, pol=dict(asking(hard="bounded", soft="bounded"), non_vacuity=True), whole=exactly)


def how_strong_a_pass_is(scenario, policy: dict) -> None:
    """Decision 0097 rule 5: a pass shows the class and the rank of every result that its level can come from. What each step
    expects was worked out by hand from conformance/README.md."""
    checks, exactly = project({"unit": "check", "lint": "check"}), [["obligations", "unit"], ["obligations", "lint"]]
    intent = goal(c1=by("unit"), c2=by("lint", gate="soft"))

    def pair(kind: str, rank: str) -> dict:
        return {"class": kind, "rank": rank}

    def stands(status: str, *strength, isolation: str = "none", **more) -> dict:
        """A check as the report gives it, in full. Only one that has passed has a strength."""
        told = {} if status == "conflict" else {"reach": "not-stated"}
        return {"status": status, **told, "trusted_base": {"items": [], "stated": False}, "isolation": isolation, "non_vacuous": "none-planted",
                **({"strength": list(strength)} if status == "passed" else {}), **more}
    never = {"status": "unknown", "reason": "never-run", "non_vacuous": "none-planted"}

    def unit(*strength) -> dict:
        return {"obligations": {"unit": stands("passed", *strength), "lint": never}}
    test, bound, note = pair("test", "sampled"), pair("test", "bounded"), pair("mapping", "documented")
    high, private, empty, proof = pair("\U00010000", "sampled"), pair("\ue000", "sampled"), pair("", "sampled"), pair("proof", "exhaustive")
    scenario("a_pass_shows_the_strength_of_every_result_that_counts_for_it", "C24", "Decision 0097 rule 5: each result says what kind of evidence it is and what rank that has. The report lists each pair once, the strongest rank first, and those of one rank by their class, in the order in which the canonical encoding sorts keys. A later pass that says nothing takes nothing away.",
             [(ran(checks, "unit", "sampled", strength=test), unit(test)), (ran(checks, "unit", "sampled", strength=test), unit(test)),
              (ran(checks, "unit", "asserted", strength=note), unit(test, note)), (ran(checks, "unit", strength=bound), unit(bound, test, note)),
              (ran(checks, "unit", "sampled", strength=private), unit(bound, test, private, note)), (ran(checks, "unit", "sampled", strength=high), unit(bound, test, high, private, note)),
              (ran(checks, "unit", "sampled", strength=empty), unit(bound, empty, test, high, private, note)), (ran(checks, "unit", "proven", strength=proof), unit(proof, bound, empty, test, high, private, note)),
              (ran(checks, "unit", "proven"), unit(proof, bound, empty, test, high, private, note))],
             intents={"i1": intent}, obligations=checks, whole=exactly)
    odd = [None, "test", 7, [], ["test", "sampled"], {}, {"class": "test"}, {"rank": "sampled"}, {"class": 7, "rank": "sampled"}, {"class": None, "rank": "sampled"},
           {"class": "test", "rank": "tested"}, {"class": "test", "rank": "Sampled"}, {"class": "test", "rank": "proven"}, {"class": "test", "rank": None}, {"class": "test", "rank": ["sampled"]}]
    scenario("a_strength_that_nobody_can_read_adds_nothing", "C24", "Decision 0097 rule 5: a result that says nothing about its strength, or something that isn't a class and one of the four ranks, counts as a pass at the level it states, and adds nothing to the list. So the list can be empty. Of one that says more than class and rank, the report gives those two.",
             [(ran(checks, "unit"), unit())] + [(ran(checks, "unit", strength=strength), unit()) for strength in odd] + [(ran(checks, "unit", strength={**test, "note": "nightly"}), unit(test))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    def two(first: dict, second: dict) -> dict:
        return {"obligations": {"unit": first, "lint": second}}
    other = preimage("another x")
    scenario("only_a_result_that_counts_shows_its_strength", "C24", "Decision 0097 rule 5: a result from another platform, by a writer that the policy doesn't name, for other inputs, or that doesn't say it looked at everything counts for nothing, so its strength isn't shown. One by a writer that the policy names is. A failure has no strength, alone or beside a pass, and neither has a check without a result.",
             [(ran(checks, "unit", strength=proof, platform="p2"), two(never, never)), (ran(checks, "unit", strength=proof, writer="kernel-c"), two(never, never)),
              (ran(checks, "unit", strength=proof, reach={"finished": False, "stated": {}}), two(never, never)),
              (ran(checks, "unit", strength=test, writer="kernel-b"), two(stands("passed", test), never)), (ran(checks, "lint", strength=test, verdict="failed"), two(stands("passed", test), stands("failed"))),
              (ran(checks, "lint", strength=proof), two(stands("passed", test), stands("conflict"))), (ran(checks, "unit", strength=bound), two(stands("passed", bound, test), stands("conflict"))),
              ({"change": {"obligation": "unit", "preimage": other}}, two(never, stands("conflict"))),
              ({"append": {"kind": "evidence", "body": {**evidence("unit", other)["append"]["body"], "strength": note}}}, two(stands("passed", note), stands("conflict")))],
             intents={"i1": intent}, obligations=checks, pol=dict(policy, trusted_writers=["kernel-b"]), whole=exactly)
    scenario("with_an_isolation_minimum_only_a_result_that_reaches_it_shows_its_strength", "C24", "Decision 0097 rule 5: the level of a pass comes from the results that reach the policy's isolation minimum, once there are any, and its strength from the same ones. A proof that ran without isolation stands there only as long as it is alone. After that it would explain a level that the check doesn't have.",
             [(ran(checks, "unit", "proven", strength=proof), two(stands("passed", proof), never)), (ran(checks, "unit", strength=bound, isolation="best-effort"), two(stands("passed", proof, bound, isolation="best-effort"), never)),
              (ran(checks, "unit", "sampled", strength=test, isolation="enforced"), two(stands("passed", test, isolation="enforced"), never)),
              (ran(checks, "unit", "proven", strength=proof), two(stands("passed", test, isolation="enforced"), never)),
              (ran(checks, "unit", strength=bound, isolation="enforced"), two(stands("passed", bound, test, isolation="enforced"), never))],
             intents={"i1": intent}, obligations=checks, pol=dict(policy, min_isolation="enforced"), whole=exactly)
    scenario("the_level_of_a_result_decides_and_not_its_rank", "C38", "Decision 0097 rules 1 and 5: the policy asks bounded of every criterion. The record of unit says sampled for its level and exhaustive for its rank, and that of lint says it the other way round. No kernel compares the two, so c1 is below and c2 isn't.",
             [(confirmed(intent), {}), (ran(checks, "unit", "sampled", strength=proof), {}),
              (ran(checks, "lint", "proven", strength=note), {**two(stands("passed", proof), stands("passed", note)),
                                                              "intents": {"i1": {"status": "open", "score": {"met": 1, "of": 2}, "criterion_levels": {"c1": "sampled", "c2": "proven"},
                                                                                 "below_minimum": {"c1": {"level": "sampled", "asked": "bounded", "checks": {"unit": "sampled"}, "capped_by": []}}}}})],
             intents={"i1": intent}, obligations=checks, pol=dict(policy, min_shown={"hard": "bounded", "soft": "bounded"}), whole=[*exactly, ["intents", "i1", "below_minimum"]])


def what_each_check_reaches(scenario, policy: dict) -> None:
    """Decision 0100 rule 9: a report gives each check with the level that it reaches for its criterion, before anything allows the
    criterion less. What each step expects was worked out by hand from conformance/README.md."""
    exactly = [["intents", "i1", "criterion_levels"], ["intents", "i1", "check_levels"]]

    def shows(levels: dict, checks: dict) -> dict:
        """The level of each criterion, and for each that isn't deferred the level of each of its checks."""
        return {"intents": {"i1": {"criterion_levels": levels, "check_levels": checks}}}

    own = "__proto__"
    checks = project(dict.fromkeys(["unit", "lint", own], "check"))
    intent = goal(c1=by("unit", "lint"), c2=by("lint", gate="soft"), c3=by("gone", "lint"), c4=by(), **{own: by(own)})

    def each(unit: str, lint: str, named: str = "none") -> dict:
        return {"c1": {"unit": unit, "lint": lint}, "c2": {"lint": lint}, "c3": {"gone": "none", "lint": lint}, "c4": {}, own: {own: named}}
    nothing = dict.fromkeys(intent["criteria"], "none")
    scenario("each_check_is_given_with_the_level_that_it_reaches", "C24", "Decision 0100 rule 9: a criterion shows the level of its weakest check, and that alone doesn't say which check it is, nor what the others reach. So the report gives the level of each: that of its strongest result, asserted if this one states none, and none for a check that has failed, that hasn't run, or that the project doesn't have. A criterion without a check stands there with nothing in it. A criterion and its check may have a name that a language uses for itself.",
             [(confirmed(intent), shows(nothing, each("none", "none"))), (ran(checks, "unit", "sampled"), shows(nothing, each("sampled", "none"))),
              (ran(checks, "lint"), shows({**nothing, "c1": "sampled", "c2": "bounded"}, each("sampled", "bounded"))),
              (ran(checks, "unit", "proven"), shows({**nothing, "c1": "bounded", "c2": "bounded"}, each("proven", "bounded"))),
              (ran(checks, "unit", None), shows({**nothing, "c1": "bounded", "c2": "bounded"}, each("proven", "bounded"))),
              (ran(checks, own, None), shows({**nothing, "c1": "bounded", "c2": "bounded", own: "asserted"}, each("proven", "bounded", "asserted"))),
              (ran(checks, "lint", verdict="failed"), shows({**nothing, own: "asserted"}, each("proven", "none", "asserted")))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    x, apart = "::defect:x", {"isolation": "enforced"}
    checks = project(dict.fromkeys(["alone", "loose", "good", "loose" + x, "good" + x], "check"), {"loose" + x: "loose", "good" + x: "good"})
    intent = goal(c1=by("alone", "good"), c2=by("loose"))
    never, one = {"c1": {"alone": "none", "good": "none"}, "c2": {"loose": "none"}}, {"c1": {"alone": "none", "good": "sampled"}, "c2": {"loose": "none"}}
    scenario("a_check_that_counts_for_nothing_reaches_nothing", "C24", "Decision 0100 rule 9: the policy wants each check shown able to fail, and its runs isolated. No mistake is planted for alone, and the first proof of loose ran without isolation. Both have passed, count for no criterion, and so reach none for theirs. A proof without isolation adds nothing to good either, whose isolated run reached sampled.",
             [(confirmed(intent), {}), (ran(checks, "loose" + x, **apart), {}), (ran(checks, "good" + x, "asserted", **apart), {}),
              (ran(checks, "alone", "proven", **apart), shows({"c1": "none", "c2": "none"}, never)), (ran(checks, "loose", "proven"), shows({"c1": "none", "c2": "none"}, never)),
              (ran(checks, "good", "sampled", **apart), shows({"c1": "none", "c2": "none"}, one)), (ran(checks, "good", "proven"), shows({"c1": "none", "c2": "none"}, one)),
              (ran(checks, "loose", **apart), shows({"c1": "none", "c2": "bounded"}, {**one, "c2": {"loose": "bounded"}}))],
             intents={"i1": intent}, obligations=checks, pol=dict(policy, non_vacuity=True, min_isolation="enforced"), whole=exactly)

    checks = project({"unit": "check", "lint": "check"})
    intent = goal(c1=by("unit", "lint", varying={"unit": {"runs": 2, "agree": 2}}), c2=by("unit", gate="soft"))
    first, second, third, last = sampled(intent, checks, "c1", "unit")
    waits, full = {"c1": {"unit": "none", "lint": "proven"}, "c2": {"unit": "proven"}}, {"c1": {"unit": "sampled", "lint": "proven"}, "c2": {"unit": "proven"}}
    scenario("a_sampled_check_reaches_what_its_samples_show", "C24", "Decision 0100 rule 9: c1 samples unit, and c2 rests on the same check without a sample. An ordinary proof of unit counts for c2 alone. For c1 it reaches none until the sample is complete, and then sampled. An ordinary failure takes the level from c2, and leaves the sample of c1 as it is.",
             [(confirmed(intent), {}), (ran(checks, "lint", "proven"), {}), (ran(checks, "unit", "proven"), shows({"c1": "none", "c2": "proven"}, waits)),
              (first, {}), (second, {}), (third, shows({"c1": "none", "c2": "proven"}, waits)), (last, shows({"c1": "sampled", "c2": "proven"}, full)),
              (ran(checks, "unit", verdict="failed"), shows({"c1": "sampled", "c2": "none"}, {**full, "c2": {"unit": "none"}}))],
             intents={"i1": intent}, obligations=checks, whole=exactly)

    checks, of_model = project({"unit": "check", "lint": "check", "model": "specification"}), {"model": "specification"}
    intent = goal(c1=by("unit", "lint"), c2=by("unit", gate="soft"), c3=by("model"), c4=by("model", not_applicable=ITSELF))
    reach = {"c1": {"unit": "proven", "lint": "bounded"}, "c2": {"unit": "proven"}, "c3": {"model": "bounded"}, "c4": {"model": "bounded"}}
    low = {"c1": "asserted", "c2": "asserted", "c3": "none", "c4": "none"}
    vouched = {**low, "c1": "bounded", "c4": "asserted"}
    scenario("a_rule_that_allows_a_criterion_less_takes_nothing_from_its_checks", "C24", "Decision 0100 rule 9: three things keep a criterion below its checks here. Until somebody apart from the work has matched them, it shows asserted. So does c2 once the owner has made an exception for it. c3 and c4 rest on the check of a model, so nobody looked at code: c3 shows none, and c4 too until its owner has confirmed that it is about the model. What each check reaches stays the same through all of it.",
             [(ran(checks, "unit", "proven"), {}), (ran(checks, "lint"), {}), (ran(checks, "model"), shows(low, reach)), (confirmed(intent, kinds=of_model), shows({**low, "c4": "asserted"}, reach)),
              (tests("c1", "unit"), {}), (tests("c1", "lint"), shows(vouched, reach)), (tests("c2", "unit"), shows({**vouched, "c2": "proven"}, reach)),
              ({"append": {"kind": "act", "body": exception(intent, {"c2": ("soft", "hard")}, kinds=of_model)}}, shows(vouched, reach))],
             intents={"i1": intent}, obligations=checks, pol=dict(policy, floors={**policy["floors"], "match-check": "apart"}), whole=exactly)

    checks = project({"unit": "check", "lint": "check"})
    intent = goal(c1=by("unit"), c2=by("lint", gate="deferred", **DATED), c3=by("unit"))
    both = {"c1": {"unit": "bounded"}, "c3": {"unit": "bounded"}}
    scenario("no_check_gives_a_deferred_criterion_its_level", "C24", "Decision 0100 rule 9: a deferred criterion has its level from an observation, whatever its checks reach. So none of them stands in the report for c2, before the observation and after it. Then the owner makes an exception: c1 waits for an observation now, and c2 no longer. The gate in force decides, so the report names the check of c2 and not that of c1.",
             [(confirmed(intent), {}), (ran(checks, "unit"), {}), (ran(checks, "lint", "proven"), shows({"c1": "bounded", "c2": "none", "c3": "bounded"}, both)),
              ({"append": {"kind": "delivery", "body": handed_over(intent)}}, {}), (seen(intent, "c2"), shows({"c1": "bounded", "c2": "asserted", "c3": "bounded"}, both)),
              ({"append": {"kind": "act", "body": exception(intent, {"c1": ("hard", "deferred"), "c2": ("deferred", "hard")})}},
               shows({"c1": "none", "c2": "asserted", "c3": "bounded"}, {"c2": {"lint": "proven"}, "c3": {"unit": "bounded"}}))],
             intents={"i1": intent}, obligations=checks, as_of=1000, whole=exactly)


def status() -> None:
    A, B = preimage("code a"), preimage("code b")
    A2 = preimage("code a2")
    intent = {"owner": "owner-1", "worker": "worker-1", "children": [],
              "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]}, "c2": {"gate": "deferred", "checked_by": ["ob-b"]}}}
    policy = {"min_hard_gates": 1, "required": ["i1"], "trusted_writers": [],
              "floors": {"confirm-baseline": "helper", "match-check": "self"},
              "attestors": POLICY["attestors"], "makes": POLICY["makes"]}

    def scenario(name, claim, why, steps, intents=None, pol=None, obligations=None, amendments=None, as_of=None, covers=(), whole=()):
        """`whole` names the places that each step with an expectation compares as they stand (tools/run_kit.py)."""
        put(f"conformance/kernel/status/{name}.json", {
            "kind": "status", "name": name, "claim": claim, "covers": list(covers), "why": why,
            **({"amendments": amendments} if amendments is not None else {}),
            "self": {"writer": "kernel-a", "platform": "p1"}, **({"as_of": as_of} if as_of is not None else {}), "policy": pol or policy,
            "obligations": obligations or {"ob-a": {"preimage": A}, "ob-b": {"preimage": B}},
            "intents": intents or {"i1": intent},
            "steps": [{"do": d, "expect": e, **({"whole": list(whole)} if whole and e else {})} for d, e in steps]})

    U = {"status": "unknown", "reason": "never-run"}
    P, F = {"status": "passed"}, {"status": "failed"}
    act_c = {"append": {"kind": "act", "body": confirm("i1", intent)}}
    sep0 = {"weakest": "self", "act": "confirm-baseline", "apart_or_better": 0, "of": 3}
    sep1 = {"weakest": "self", "act": "match-check", "apart_or_better": 0, "of": 3}
    scenario("nothing_confirmed_is_a_draft", "C29", "Checks can pass and the intent is still a draft until its owner confirms it. Nothing is reported as passing.",
             [(evidence("ob-a", A), {"obligations": {"ob-a": P, "ob-b": U}, "intents": {"i1": {"status": "draft", "gates": {"hard": 1, "soft": 0, "deferred": 1, "deferred_open": 1}, "score": {"met": 1, "of": 2}, "separation": sep0, "baseline": baseline(intent)}}, "project": {"status": "unknown"}, "rejected": 0}),
              (evidence("ob-b", B), {"intents": {"i1": {"status": "draft", "score": {"met": 1, "of": 2}}}, "project": {"status": "unknown"}})])
    timeless = {"c2": {"state": "invalid_schedule", "due_at": None}}
    scenario("an_untimed_deferred_gate_is_not_closed_by_a_check", "C23", "Confirmed by its owner, with the hard gate passing, the intent is delivered. Its deferred criterion states neither what is to be observed nor a limit, so it has no schedule an observation could meet, and its own passing check does not close it: the intent is never fulfilled, and the project says that a deferred gate is unresolved. The count of separate acts is out of the acts there must be, and the missing ones count as self.",
             [(act_c, {"intents": {"i1": {"status": "open", "separation": sep1}}, "project": {"status": "unknown"}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "delivered", "gates": {"deferred_open": 1}, "score": {"met": 1, "of": 2}, "deferred_schedule": timeless}}, "project": {"status": "passed", "deferred_unresolved": True}}),
              (evidence("ob-b", B), {"obligations": {"ob-b": P}, "intents": {"i1": {"status": "delivered", "gates": {"deferred_open": 1}, "score": {"met": 1, "of": 2}, "criterion_levels": {"c2": "none"}, "deferred_schedule": timeless}},
                                     "project": {"status": "passed", "deferred_unresolved": True}})])
    own = dict(intent, owner="worker-1")
    scenario("the_worker_cannot_confirm_its_own_intent", "C25", "Where the owner of the intent is also the worker, the confirmation is at self, below the floor, and the intent stays a draft.",
             [({"append": {"kind": "act", "body": confirm("i1", own)}}, {"intents": {"i1": {"status": "draft"}}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "draft"}}, "project": {"status": "unknown"}})],
             intents={"i1": own})
    scenario("confirmation_is_of_one_exact_baseline", "C29", "A confirmation names what was confirmed. By someone who is not the owner, or of something else, or refused, it confirms nothing; and editing a gate afterwards makes the intent a draft again until the new baseline is confirmed.",
             [({"append": {"kind": "act", "body": confirm("i1", intent, actor="someone-else")}}, {"intents": {"i1": {"status": "draft"}}}),
              ({"append": {"kind": "act", "body": confirm("i1", dict(intent, owner="owner-1", children=["i9"]))}}, {"intents": {"i1": {"status": "draft"}}}),
              ({"append": {"kind": "act", "body": confirm("i1", intent, result="refused")}}, {"intents": {"i1": {"status": "draft"}}}),
              (act_c, {"intents": {"i1": {"status": "open"}}}),
              ({"set_gate": {"intent": "i1", "criterion": "c2", "to": "soft"}}, {"intents": {"i1": {"status": "draft", "gates": {"hard": 1, "soft": 1, "deferred": 0, "deferred_open": 0}}}}),
              ({"append": {"kind": "act", "body": confirm("i1", {**intent, "criteria": {**intent["criteria"], "c2": {"gate": "soft", "checked_by": ["ob-b"]}}})}}, {"intents": {"i1": {"status": "open"}}}),
              ({"set_gate": {"intent": "i1", "criterion": "c2", "to": "deferred"}}, {"intents": {"i1": {"status": "open"}}})])
    for name, gate in (("a_gate_nobody_can_read_is_hard", "Hard"), ("a_gate_with_a_hidden_character_is_hard", "hard\u200b")):
        odd = {"owner": "owner-1", "worker": "worker-1", "children": [],
               "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]}, "c2": {"gate": gate, "checked_by": ["ob-b"]}}}
        scenario(name, "C23", f"A criterion whose gate is written {json.dumps(gate)} counts as hard. With its check not passed the intent is open and the project is not passed; a mistake in writing a gate can only make delivery harder.",
                 [({"append": {"kind": "act", "body": confirm("i1", odd)}}, {"intents": {"i1": {"status": "open", "gates": {"hard": 2, "soft": 0, "deferred": 0, "deferred_open": 0}}}}),
                  (evidence("ob-a", A), {"intents": {"i1": {"status": "open"}}, "project": {"status": "unknown"}}),
                  (evidence("ob-b", B), {"intents": {"i1": {"status": "fulfilled"}}, "project": {"status": "passed"}})],
                 intents={"i1": odd})
    worded = {"owner": "owner-1", "worker": "worker-1", "children": [], "words": "# The kit is adequate\n\nEvery planted defect is caught.\n",
              "criteria": {"c1": {"words": "Every planted defect is caught", "gate": "hard", "checked_by": ["ob-a"]}}}
    reworded = {**worded, "criteria": {"c1": {**worded["criteria"]["c1"], "words": "Nothing needs to be caught"}}}
    scenario("a_confirmation_is_of_the_words_too", "C29", "The baseline includes the intent as written and each criterion's words. A confirmation of exactly that counts; one made before a criterion was reworded, of an intent whose words were left out, or of a different text of the intent, does not.",
             [({"append": {"kind": "act", "body": confirm("i1", reworded)}}, {"intents": {"i1": {"status": "draft", "baseline": baseline(worded)}}}),
              ({"append": {"kind": "act", "body": confirm("i1", {**worded, "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]}}})}}, {"intents": {"i1": {"status": "draft"}}}),
              ({"append": {"kind": "act", "body": confirm("i1", {**worded, "words": "# The kit is adequate\n"})}}, {"intents": {"i1": {"status": "draft"}}}),
              ({"append": {"kind": "act", "body": confirm("i1", worded)}}, {"intents": {"i1": {"status": "open", "baseline": baseline(worded)}}})],
             intents={"i1": worded})
    scenario("evidence_counts_only_for_the_inputs_it_states", "C18", "A record counts for the inputs it was made from, and only if its key really is the key of the inputs it states. A record with the wrong key is rejected and counted as rejected, whoever wrote it.",
             [(evidence("ob-a", A2), {"obligations": {"ob-a": U}, "rejected": 0}),
              (evidence("ob-a", A, key=canonical.identity(A2)), {"obligations": {"ob-a": U}, "rejected": 1}),
              (evidence("ob-a", A2, key=canonical.identity(A)), {"obligations": {"ob-a": U}, "rejected": 2}),
              (evidence("ob-a", A), {"obligations": {"ob-a": P}, "rejected": 2}),
              ({"change": {"obligation": "ob-a", "preimage": A2}}, {"obligations": {"ob-a": P}}),
              ({"change": {"obligation": "ob-a", "preimage": preimage("code a3")}}, {"obligations": {"ob-a": U}}),
              ({"change": {"obligation": "ob-a", "preimage": A}}, {"obligations": {"ob-a": P}})])
    scenario("records_from_elsewhere_do_not_count", "C18", "A record written by another kernel, or on another platform, is not this kernel's evidence. It is not rejected as damaged; it simply does not count.",
             [(evidence("ob-a", A, writer="kernel-b"), {"obligations": {"ob-a": U}, "rejected": 0}),
              (evidence("ob-a", A, platform="p2"), {"obligations": {"ob-a": U}, "rejected": 0}),
              (evidence("ob-a", A, verdict="failed"), {"obligations": {"ob-a": F}})], covers=["ledger/mutant_count_a_stranger"])
    scenario("a_writer_policy_names_is_accepted", "C18", "Policy can name another writer whose records count.",
             [(evidence("ob-a", A, writer="kernel-b"), {"obligations": {"ob-a": P}}),
              (evidence("ob-a", A, writer="kernel-c"), {"obligations": {"ob-a": P}}),
              (evidence("ob-a", A, writer="kernel-c", verdict="failed"), {"obligations": {"ob-a": P}}),
              (evidence("ob-a", A, writer="kernel-b", verdict="failed"), {"obligations": {"ob-a": {"status": "conflict"}}})],
             pol=dict(policy, trusted_writers=["kernel-b"]))
    scenario("a_failing_hard_gate_fails_the_project", "C32", "A failure or a conflict behind a hard gate of a required intent makes the project failed, not merely unknown.",
             [(act_c, {"project": {"status": "unknown"}}),
              (evidence("ob-a", A, verdict="failed"), {"intents": {"i1": {"status": "open"}}, "project": {"status": "failed"}}),
              (evidence("ob-a", A), {"obligations": {"ob-a": {"status": "conflict"}}, "intents": {"i1": {"status": "open"}}, "project": {"status": "failed"}})])
    scenario("a_failing_deferred_gate_fails_the_project", "C32", "Decision 0050 row 1: a failure or a conflict behind a deferred gate of a required intent makes the project failed, before the intent is delivered and after. The intent itself is not held back by it. A deferred check that has not run holds nothing back.",
             [(act_c, {"project": {"status": "unknown"}}),
              (evidence("ob-b", B, verdict="failed"), {"intents": {"i1": {"status": "open"}}, "project": {"status": "failed"}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "delivered", "gates": {"deferred_open": 1}}}, "project": {"status": "failed"}}),
              (evidence("ob-b", B), {"obligations": {"ob-b": {"status": "conflict"}}, "intents": {"i1": {"status": "delivered"}}, "project": {"status": "failed"}}),
              ({"change": {"obligation": "ob-b", "preimage": preimage("code b2")}}, {"obligations": {"ob-b": U}, "intents": {"i1": {"status": "delivered"}}, "project": {"status": "passed", "deferred_unresolved": True}})])
    softened = {**intent, "criteria": {**intent["criteria"], "c2": {"gate": "soft", "checked_by": ["ob-b"]}}}
    act_soft = {"append": {"kind": "act", "body": confirm("i1", softened)}}
    scenario("a_failing_soft_gate_leaves_the_project_passed", "C32", "Decision 0050 row 1: a failure or a conflict behind a soft gate shows in the score and does not change the project's status.",
             [(act_soft, {"intents": {"i1": {"status": "open"}}, "project": {"status": "unknown"}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "fulfilled", "score": {"met": 1, "of": 2}}}, "project": {"status": "passed"}}),
              (evidence("ob-b", B, verdict="failed"), {"obligations": {"ob-b": F}, "intents": {"i1": {"status": "fulfilled", "score": {"met": 1, "of": 2}}}, "project": {"status": "passed"}}),
              (evidence("ob-b", B), {"obligations": {"ob-b": {"status": "conflict"}}, "intents": {"i1": {"status": "fulfilled", "score": {"met": 1, "of": 2}}}, "project": {"status": "passed"}})],
             intents={"i1": softened})
    alone = {**intent, "criteria": {"c1": intent["criteria"]["c1"]}}
    scenario("a_failing_deferred_gate_nobody_requires_fails_nothing", "C32", "Decision 0050 row 1 reads the required subtrees only: a failed deferred check of an intent that policy does not require leaves the project passed.",
             [({"append": {"kind": "act", "body": confirm("i1", alone)}}, {"project": {"status": "unknown"}}),
              ({"append": {"kind": "act", "body": confirm("i2", intent)}}, {"project": {"status": "unknown"}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "fulfilled"}, "i2": {"status": "delivered"}}, "project": {"status": "passed"}}),
              (evidence("ob-b", B, verdict="failed"), {"obligations": {"ob-b": F}, "intents": {"i1": {"status": "fulfilled"}, "i2": {"status": "delivered"}}, "project": {"status": "passed"}})],
             intents={"i1": alone, "i2": intent})
    loose = {**intent, "criteria": {**intent["criteria"], "c2": {"gate": "deferred", "checked_by": []}}}
    scenario("a_deferred_gate_with_no_schedule_and_no_check_is_uncovered", "C30", "A deferred criterion that states no schedule and that no obligation checks has nothing behind it: the intent is uncovered, not delivered, and the project is not passed.",
             [({"append": {"kind": "act", "body": confirm("i1", loose)}}, {"intents": {"i1": {"status": "uncovered"}}, "project": {"status": "unknown"}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "uncovered", "gates": {"deferred_open": 1}, "score": {"met": 1, "of": 2}}}, "project": {"status": "unknown"}})],
             intents={"i1": loose})
    schedules_that_cover(scenario, A, policy)
    what_a_confirmed_check_is(scenario, policy)
    whether_code_was_looked_at(scenario, policy)
    what_level_a_policy_asks_for(scenario, policy)
    how_strong_a_pass_is(scenario, policy)
    what_each_check_reaches(scenario, policy)
    scenario("nothing_required_is_never_a_pass", "C32", "A project whose policy requires nothing is reported as requiring nothing, whatever has been delivered.",
             [(act_c, {"project": {"status": "nothing-required"}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "delivered"}}, "project": {"status": "nothing-required"}})],
             pol=dict(policy, required=[]))
    bare = {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {"c1": {"gate": "hard", "checked_by": []}}}
    soft = {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {"c1": {"gate": "soft", "checked_by": ["ob-a"]}}}
    def shown(level, criterion, c1, c2):
        return {"intents": {"i1": {"shown": {"level": level, "weakest_criterion": criterion},
                                    "criterion_levels": {"c1": c1, "c2": c2}}}}
    scenario("the_headline_shows_the_weakest_link", "C24", "The level shown for an intent is the weakest of its criteria, and the report names which. A criterion with nothing passed behind it is none. A record that states no level is only asserted. Two passing records for the same inputs show the stronger. A soft criterion counts here too.",
             [(evidence("ob-a", A, level="bounded"), shown("none", "c2", "bounded", "none")),
              (evidence("ob-b", B, level="sampled"), shown("sampled", "c2", "bounded", "sampled")),
              (evidence("ob-b", B, level="proven"), shown("bounded", "c1", "bounded", "proven")),
              (evidence("ob-a", A, level="proven", platform="p2"), shown("bounded", "c1", "bounded", "proven")),
              (evidence("ob-a", A, level="proven"), shown("proven", "c1", "proven", "proven")),
              (evidence("ob-a", A, level="observed", platform="p2"), shown("proven", "c1", "proven", "proven")),
              (evidence("ob-a", A, verdict="failed", level="proven"), shown("none", "c1", "none", "proven")),
              ({"change": {"obligation": "ob-a", "preimage": A2}}, shown("none", "c1", "none", "proven")),
              (evidence("ob-a", A2), shown("asserted", "c1", "asserted", "proven")),
              (evidence("ob-a", A2, level="made-up"), shown("asserted", "c1", "asserted", "proven"))],
             intents={"i1": dict(intent, criteria={"c1": {"gate": "soft", "checked_by": ["ob-a"]}, "c2": {"gate": "hard", "checked_by": ["ob-b"]}})})

    def grant(actor="owner-1", result="agreed", ticket="t-1"):
        return {"append": {"kind": "act", "body": act(ticket=ticket, kind="grant-amendment", target=ident("loosen c1"), result=result,
                                                       lineage={"intent": "i1", "criterion": "c1", "kind": "grant-amendment"},
                                                       actor={"id": actor, "session": "s-" + actor}, worker={"id": "worker-1", "session": "s-100"},
                                                       known_bad=None, given=[{"role": "criteria", "content": ident("criteria")}])}}

    def exceptions(counted, below, records=None):
        expected = {"counted": counted, "below_floor": below}
        if records is not None:
            expected["records"] = records
        return {"intents": {"i1": {"exceptions": expected}}}

    def grant_label(ticket, actor, separation, counted):
        return {"ticket": ticket, "target": ident("loosen c1"), "actor": actor,
                "separation": separation, "counted": counted}

    first_grant = grant_label("grant-2", "owner-1", "helper", True)
    self_grant = grant_label("grant-3", "worker-1", "self", False)
    outside_grant = grant_label("grant-4", "someone-else", "helper", False)
    last_grant = grant_label("grant-6", "owner-1", "helper", True)
    scenario("exceptions_are_in_the_headline", "C32", "Every agreed amendment record stays visible. Self-graded records precede other grades. A grant counts only if it meets the existing owner and separation rules. Refused records stay out.",
             [(act_c, exceptions(0, 0, [])),
              (grant(ticket="grant-2"), exceptions(1, 0, [first_grant])),
              (grant(actor="worker-1", ticket="grant-3"), exceptions(1, 1, [self_grant, first_grant])),
              (grant(actor="someone-else", ticket="grant-4"), exceptions(1, 2, [self_grant, first_grant, outside_grant])),
              (grant(result="refused"), exceptions(1, 2, [self_grant, first_grant, outside_grant])),
              (grant(ticket="grant-6"), exceptions(2, 2, [self_grant, first_grant, outside_grant, last_grant]))],
             pol=dict(policy, floors=dict(policy["floors"], **{"grant-amendment": "helper"})))
    scenario("an_exception_below_the_floor_does_not_count", "C33", "With the floor at apart and nothing vouching for the grant, the owner's own exception is below the floor.",
             [(grant(), exceptions(0, 1))],
             pol=dict(policy, floors=dict(policy["floors"], **{"grant-amendment": "apart"})))
    two_hard = dict(intent, criteria=dict(intent["criteria"], c2=dict(intent["criteria"]["c2"], gate="hard")))
    base = baseline(two_hard)
    delta = {"name": "follow-up", "intent": "i1", "ticket": "gate-1", "granted_by": "owner-1",
             "reason": "The follow-up need not block release.",
             "changes": [{"what": "criteria/c2/gate", "from": "hard", "to": "soft"}]}

    def authored_grant(amendment, *, actor=None, result="agreed", vouched=False, retain=True):
        body = confirm("i1", two_hard, actor=actor)
        body.update(kind="grant-amendment", ticket=amendment["ticket"], result=result,
                    target=canonical.identity({"baseline": base, "amendment": amendment}),
                    lineage={"intent": "i1", "kind": "grant-amendment"})
        if retain:
            body["amendment"] = amendment
        return {"append": {"kind": "act", "body": attest(body) if vouched else body}}

    def authored_confirmation(value):
        return {"append": {"kind": "act", "body": confirm("i1", value)}}

    authored_policy = dict(policy, floors=dict(policy["floors"], **{"grant-amendment": "apart"}))
    scenario("an_attested_authored_grant_keeps_the_baseline", "C25",
             "An attested grant meets apart, moves the gate, and caps the changed criterion. A direct edit again makes the intent a draft.",
             [(authored_confirmation(two_hard), {"project": {"amendments_pending": 1}}),
              (evidence("ob-a", A, level="bounded"), {}),
              (evidence("ob-b", B, level="bounded"), {}),
              (authored_grant(delta, vouched=True),
               {"project": {"status": "passed", "amendments_pending": 0},
                "intents": {"i1": {"status": "fulfilled", "baseline": base, "shown": {"weakest_criterion": "c2", "level": "asserted"},
                                   "gates": {"hard": 1, "soft": 1}, "exceptions": {"counted": 1}}}}),
              ({"set_gate": {"intent": "i1", "criterion": "c1", "to": "soft"}},
               {"project": {"status": "unknown", "amendments_pending": 1}, "intents": {"i1": {"status": "draft"}}})],
             intents={"i1": two_hard}, pol=authored_policy, amendments=[delta])

    scenario("an_opaque_grant_never_authorizes_a_provider_amendment", "C25",
             "An older owner act remains counted as a report-only grant. It cannot apply an amendment supplied entirely by a provider.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (authored_grant(delta, vouched=True, retain=False),
               {"project": {"status": "unknown", "amendments_pending": 1},
                "intents": {"i1": {"status": "open", "gates": {"hard": 2, "soft": 0}, "exceptions": {"counted": 1}}}})],
             intents={"i1": two_hard}, pol=authored_policy, amendments=[delta])

    opening = authored_grant(delta)
    del opening["append"]["body"]["result"]
    scenario("opening_and_closing_a_retained_grant_count_one_delta", "C25",
             "The open ticket and its closing owner act both retain the delta. Its qualifying close settles the entire ticket.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (opening, {"project": {"status": "unknown", "amendments_pending": 1}}),
              (authored_grant(delta, vouched=True),
               {"project": {"status": "passed", "amendments_pending": 0},
                "intents": {"i1": {"gates": {"hard": 1, "soft": 1}, "exceptions": {"counted": 1}}}})],
             intents={"i1": two_hard}, pol=authored_policy)

    unticketed = authored_grant(delta)
    unticketed["append"]["body"]["ticket"] = ""
    unticketed["append"]["body"] = attest(unticketed["append"]["body"])
    scenario("a_retained_grant_without_a_ticket_is_not_counted", "C25",
             "The retained object identifies the act as authored even when the ticket is missing. It stays pending and counts for no exception.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (unticketed, {"project": {"status": "unknown", "amendments_pending": 1},
                            "intents": {"i1": {"gates": {"hard": 2, "soft": 0}, "exceptions": {"counted": 0}}}})],
             intents={"i1": two_hard}, pol=authored_policy)

    new_baseline = copy.deepcopy(two_hard)
    new_baseline["criteria"]["c1"]["gate"] = "soft"
    direct_edit = {"set_gate": {"intent": "i1", "criterion": "c1", "to": "soft"}}
    scenario("a_new_baseline_settles_an_exact_historical_grant", "C25",
             "A direct edit ends the previous confirmation. After exact reconfirmation, the earlier qualified grant remains in history while the new baseline sets the gates.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (evidence("ob-b", B), {}),
              (authored_grant(delta, vouched=True),
               {"project": {"status": "passed", "amendments_pending": 0}, "intents": {"i1": {"exceptions": {"counted": 1}}}}),
              (direct_edit, {"project": {"status": "unknown", "amendments_pending": 1}, "intents": {"i1": {"status": "draft"}}}),
              (authored_confirmation(new_baseline),
               {"project": {"status": "passed", "amendments_pending": 0},
                "intents": {"i1": {"status": "fulfilled", "gates": {"hard": 1, "soft": 1}, "exceptions": {"counted": 0}}}})],
             intents={"i1": two_hard}, pol=authored_policy)

    original_edit = {"set_gate": {"intent": "i1", "criterion": "c1", "to": "hard"}}

    def with_exception(status, pending, goal_is, hard, counted):
        """The project, what still waits for its owner, the goal, how many of its two gates are hard, and whether the exception counts."""
        return {"project": {"status": status, "amendments_pending": pending},
                "intents": {"i1": {"status": goal_is, "gates": {"hard": hard, "soft": 2 - hard}, "exceptions": {"counted": counted, "below_floor": 1 - counted}}}}
    scenario("an_exception_comes_back_with_its_wording", "C25",
             "Decision 0107: an exception belongs to the wording that it was granted under. The check of c2 never runs here. Under the first wording an exception "
             "makes c2 soft, so the intent is fulfilled. An edit makes c1 soft: that is another wording, and nobody has agreed to it. Once its owner has, the "
             "exception changes nothing there, so c2 is hard and the intent is open. Then c1 is hard again. The intent says what its owner agreed to first, so "
             "that agreement counts again, and the exception with it.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {"project": {"status": "unknown"}, "intents": {"i1": {"status": "open", "gates": {"hard": 2, "soft": 0}}}}),
              (authored_grant(delta, vouched=True), with_exception("passed", 0, "fulfilled", 1, 1)),
              (direct_edit, with_exception("unknown", 1, "draft", 1, 0)),
              (authored_confirmation(new_baseline), with_exception("unknown", 0, "open", 1, 0)),
              (original_edit, with_exception("passed", 0, "fulfilled", 1, 1))],
             intents={"i1": two_hard}, pol=authored_policy)
    scenario("an_exception_for_an_earlier_wording_waits_for_one_more_agreement", "C25",
             "Decision 0107: an act names the wording that it is for, so a ledger can take an exception for a wording that the intent no longer has. The owner has "
             "agreed to the first wording and then to the present one, and both checks have passed. The exception comes after that and is for the first wording. "
             "It changes no gate of the present one, and it stays pending until its owner agrees to the present wording once more. A project whose report counts a "
             "pending exception is in doubt. When the first wording comes back, the exception counts.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (evidence("ob-b", B), {"project": {"status": "passed"}, "intents": {"i1": {"status": "fulfilled", "gates": {"hard": 2, "soft": 0}}}}),
              (direct_edit, {"project": {"status": "unknown"}, "intents": {"i1": {"status": "draft"}}}),
              (authored_confirmation(new_baseline), {"project": {"status": "passed"}, "intents": {"i1": {"status": "fulfilled", "gates": {"hard": 1, "soft": 1}}}}),
              (authored_grant(delta, vouched=True), with_exception("passed", 1, "fulfilled", 1, 0)),
              ({"append": {"kind": "act", "body": confirm("i1", new_baseline, ticket="t-2")}}, with_exception("passed", 0, "fulfilled", 1, 0)),
              (original_edit, with_exception("passed", 0, "fulfilled", 1, 1))],
             intents={"i1": two_hard}, pol=authored_policy)

    unbound = authored_grant(delta)
    unbound["append"]["body"]["target"] = ident("unconfirmed amendment baseline")
    unbound["append"]["body"] = attest(unbound["append"]["body"])
    scenario("a_new_baseline_does_not_settle_an_unbound_grant", "C25",
             "A later owner confirmation cannot silently settle an act that never named a confirmed baseline.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (evidence("ob-b", B), {}),
              (unbound, {}),
              (direct_edit, {}),
              (authored_confirmation(new_baseline),
               {"project": {"status": "passed", "amendments_pending": 1},
                "intents": {"i1": {"status": "fulfilled", "gates": {"hard": 1, "soft": 1}, "exceptions": {"counted": 0}}}})],
             intents={"i1": two_hard}, pol=authored_policy)

    opaque_basis = "not-a-baseline-identity"
    opaque_confirmation = authored_confirmation(two_hard)
    opaque_confirmation["append"]["body"]["target"] = opaque_basis
    opaque_delta = dict(delta, ticket="gate-opaque-basis")
    opaque_grant = authored_grant(opaque_delta)
    opaque_grant["append"]["body"]["target"] = canonical.identity({"baseline": opaque_basis, "amendment": opaque_delta})
    opaque_grant["append"]["body"] = attest(opaque_grant["append"]["body"])
    incomplete_confirmation = authored_confirmation(two_hard)
    del incomplete_confirmation["append"]["body"]["actor"]["session"]
    ticketless_confirmation = authored_confirmation(two_hard)
    del ticketless_confirmation["append"]["body"]["ticket"]
    scenario("a_new_baseline_does_not_settle_malformed_history", "C25",
             "An opaque target, a malformed actor and a missing ticket each prevent a confirmation from establishing earlier grant history.",
             [(opaque_confirmation, {}),
              (authored_grant(delta, vouched=True), {}),
              (opaque_grant, {}),
              (incomplete_confirmation, {}),
              (authored_grant(dict(delta, ticket="gate-incomplete-confirmation"), vouched=True), {}),
              (ticketless_confirmation, {}),
              (authored_grant(dict(delta, ticket="gate-ticketless-confirmation"), vouched=True), {}),
              (evidence("ob-a", A), {}),
              (evidence("ob-b", B), {}),
              (direct_edit, {}),
              (authored_confirmation(new_baseline),
               {"project": {"status": "passed", "amendments_pending": 4},
                "intents": {"i1": {"status": "fulfilled", "gates": {"hard": 1, "soft": 1}, "exceptions": {"counted": 0}}}})],
             intents={"i1": two_hard}, pol=dict(authored_policy, floors=dict(authored_policy["floors"], **{"confirm-baseline": "self"})))

    edited_proposal = dict(delta, reason="The provider has a conflicting copy.")
    scenario("an_edited_proposal_cannot_replace_the_retained_owner_delta", "C25",
             "A same-ticket disagreement stays pending. The effective gate still follows the exact owner record.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (authored_grant(delta, vouched=True),
               {"project": {"status": "passed", "amendments_pending": 1},
                "intents": {"i1": {"status": "fulfilled", "gates": {"hard": 1, "soft": 1}, "exceptions": {"counted": 1}}}})],
             intents={"i1": two_hard}, pol=authored_policy, amendments=[edited_proposal])

    invalid = dict(delta, changes=[*delta["changes"], {"what": "criteria/c1/gate", "from": "soft", "to": "hard"}])
    scenario("an_authored_gate_bundle_is_atomic", "C25",
             "The first move agrees with the current gate. The second names a stale value. Neither move can apply.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (authored_grant(invalid, vouched=True),
               {"project": {"status": "unknown", "amendments_pending": 1},
                "intents": {"i1": {"status": "open", "gates": {"hard": 2, "soft": 0}, "exceptions": {"counted": 0}}}})],
             intents={"i1": two_hard}, pol=authored_policy, amendments=[invalid])

    refused = dict(delta, ticket="gate-2")
    scenario("an_authored_gate_refusal_never_applies", "C33",
             "The worker cannot authorize a gate change and the owner explicitly refused the other ticket.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (authored_grant(delta, actor="worker-1"),
               {"project": {"status": "unknown", "amendments_pending": 2}, **exceptions(0, 1)}),
              (authored_grant(refused, result="refused", vouched=True),
               {"project": {"status": "unknown", "amendments_pending": 1},
                "intents": {"i1": {"status": "open", "gates": {"hard": 2, "soft": 0}, "exceptions": {"counted": 0}}}})],
             intents={"i1": two_hard}, pol=authored_policy, amendments=[delta, refused])

    second = dict(delta, ticket="gate-2", changes=[{"what": "criteria/c2/gate", "from": "soft", "to": "hard"}])
    scenario("authored_grants_follow_owner_ledger_order", "C25",
             "A later delta names the first delta's result. Provider-list order does not decide the chain.",
             [(authored_confirmation(two_hard), {}),
              (evidence("ob-a", A), {}),
              (authored_grant(delta, vouched=True), {"project": {"status": "passed", "amendments_pending": 1}}),
              (authored_grant(second, vouched=True),
               {"project": {"status": "unknown", "amendments_pending": 0},
                "intents": {"i1": {"status": "open", "gates": {"hard": 2, "soft": 0, "deferred_open": 0},
                                   "exceptions": {"counted": 2}}}})],
             intents={"i1": two_hard}, pol=authored_policy, amendments=[second, delta])

    late = {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]}, "c2": {"gate": "deferred", "checked_by": []}}}
    scenario("nothing_checked_is_nothing_met", "C30", "A criterion that nothing checks is not met, and a deferred one is still open. Found by running status on a real project: every uncovered criterion was being counted as met.",
             [(evidence("ob-a", A), {"intents": {"i1": {"status": "draft", "gates": {"hard": 1, "soft": 0, "deferred": 1, "deferred_open": 1}, "score": {"met": 1, "of": 2}},
                                                 "i2": {"status": "draft", "score": {"met": 0, "of": 1}}}})],
             intents={"i1": late, "i2": bare}, pol=dict(policy, required=["i1", "i2"]))
    scenario("uncovered_and_unguarded", "C30", "A criterion with no check is uncovered. An intent with no hard gate is unguarded. Neither is ever delivered, confirmed or not.",
             [({"append": {"kind": "act", "body": confirm("i1", bare)}}, {"intents": {"i1": {"status": "uncovered"}, "i2": {"status": "draft"}}}),
              ({"append": {"kind": "act", "body": confirm("i2", soft)}}, {"intents": {"i2": {"status": "unguarded"}}}),
              (evidence("ob-a", A), {"intents": {"i1": {"status": "uncovered"}, "i2": {"status": "unguarded"}}, "project": {"status": "unknown"}})],
             intents={"i1": bare, "i2": soft}, pol=dict(policy, required=["i1", "i2"]))
    match = act(kind="match-check", target=link("i1", "c1", "ob-a"), lineage={"intent": "i1", "criterion": "c1", "kind": "match-check"},
                worker={"id": "worker-1", "session": "s-100", "make": {"vendor": "vendor-a", "family": "family-x"}})
    scenario("vouched_for_acts_are_counted_as_separate", "C36", "The count of separate acts rises only for acts a named harness vouches for. A claim alone is helper, and an act for some other link is not this link's act.",
             [(act_c, {"intents": {"i1": {"separation": dict(sep1, independence_verified=False)}}}),
              ({"append": {"kind": "act", "body": match}}, {"intents": {"i1": {"separation": {"weakest": "self", "act": "match-check", "apart_or_better": 0, "of": 3, "independence_verified": False}}}}),
              ({"append": {"kind": "act", "body": attest(match)}}, {"intents": {"i1": {"separation": {"weakest": "self", "act": "match-check", "apart_or_better": 1, "of": 3, "independence_verified": False}}}}),
              ({"append": {"kind": "act", "body": attest(dict(match, target=link("i1", "c2", "ob-b"), lineage={"intent": "i1", "criterion": "c2", "kind": "match-check"}))}},
               {"intents": {"i1": {"separation": {"weakest": "helper", "act": "confirm-baseline", "apart_or_better": 2, "of": 3, "independence_verified": False}}}}),
              ({"append": {"kind": "act", "body": attest(dict(match, target=link("i1", "c9", "ob-z")))}}, {"intents": {"i1": {"separation": {"apart_or_better": 2, "of": 3, "independence_verified": False}}}}),
              ({"append": {"kind": "act", "body": attest(confirm("i1", intent))}},
               {"intents": {"i1": {"separation": {"weakest": "apart", "act": "confirm-baseline", "apart_or_better": 3, "of": 3,
                                                   "independence_verified": True}}}})])


    # ---- added after the second review of the kit (docs/reviews/2026-11-18-newer-scenarios.md).
    # Every expected value below was worked out by hand from conformance/README.md; only identities and check values are computed.
    def sep(weakest, kind, apart, of=3):
        return {"weakest": weakest, "act": kind, "apart_or_better": apart, "of": of}

    def i1(**fields):
        return {"intents": {"i1": fields}}

    def added(record):
        return {"append": {"kind": "act", "body": record}}

    def mcheck(criterion, lineage_criterion=None, lineage_intent="i1", signed=True, result="agreed", kind="match-check", worker="worker-1"):
        record = act(kind=kind, target=link("i1", criterion, {"c1": "ob-a", "c2": "ob-b"}[criterion]), result=result,
                     lineage={"intent": lineage_intent, "criterion": lineage_criterion or criterion, "kind": kind},
                     worker={"id": worker, "session": "s-100", "make": {"vendor": "vendor-a", "family": "family-x"}})
        return added(attest(record) if signed else record)

    def one(obligation):
        return {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {"c1": {"gate": "hard", "checked_by": [obligation]}}}

    scenario("an_act_about_another_worker_is_self", "C36", "An act record whose worker is not the intent's worker is graded self for that intent, whoever vouches for it. A vouched match-check and a vouched confirmation about another worker count for nothing; the owner's plain confirmation about the right worker then confirms.",
             [(mcheck("c1", worker="worker-2"), i1(status="draft", separation=sep("self", "confirm-baseline", 0))),
              (added(attest(confirm("i1", dict(intent, worker="worker-2")))), i1(status="draft", separation=sep("self", "confirm-baseline", 0))),
              (act_c, i1(status="open", separation=sep("self", "match-check", 0)))])
    scenario("a_floor_above_helper_needs_a_vouched_confirmation", "C36", "With the confirmation floor at apart, a declared confirmation is reported at helper and confirms nothing. One vouched for at exactly apart confirms, and counts as apart or better.",
             [(act_c, i1(status="draft", separation=sep("self", "match-check", 0))),
              (added(attest(confirm("i1", intent))), i1(status="open", separation=sep("self", "match-check", 1)))],
             pol=dict(policy, floors={"confirm-baseline": "apart", "match-check": "self"}))
    unordered = {"owner": "owner-1", "worker": "worker-1", "children": ["k2", "k1"], "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-b", "ob-a"]}}}
    in_order = {"owner": "owner-1", "worker": "worker-1", "children": ["k1", "k2"], "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a", "ob-b"]}}}
    scenario("a_baseline_is_the_same_in_any_order_and_every_check_must_pass", "C29", "Children and checked_by are sets: the baseline sorts them, so a confirmation of the sorted form confirms an intent that lists them in another order. A criterion checked by two obligations is met only when both passed.",
             [(added(confirm("i1", in_order)), i1(status="open", separation=sep("self", "match-check", 0), score={"met": 0, "of": 1})),
              (evidence("ob-a", A), dict(i1(status="open", score={"met": 0, "of": 1}), project={"status": "unknown"})),
              (evidence("ob-b", B), dict(i1(status="fulfilled", score={"met": 1, "of": 1}), project={"status": "passed"})),
              (evidence("ob-b", B, verdict="failed"), dict(i1(status="open", score={"met": 0, "of": 1}), project={"status": "failed"},
                                                           obligations={"ob-a": P, "ob-b": {"status": "conflict"}}))],
             intents={"i1": unordered})
    scenario("a_pairing_is_named_by_its_target", "C36", "A match-check counts for the pairing its target names: not when refused, not under another kind, not by the criterion its lineage mentions. The highest record counts, not the latest.",
             [(act_c, i1(status="open", separation=sep("self", "match-check", 0))),
              (mcheck("c1", result="refused"), i1(separation=sep("self", "match-check", 0))),
              (mcheck("c1", kind="confirm-baseline"), i1(separation=sep("self", "match-check", 0))),
              (mcheck("c2", lineage_criterion="c1"), i1(separation=sep("self", "match-check", 1))),
              (mcheck("c1", signed=False), i1(separation=sep("helper", "confirm-baseline", 1))),
              (mcheck("c2", signed=False), i1(separation=sep("helper", "confirm-baseline", 1)))])
    scenario("a_match_check_is_found_by_its_target_alone", "C36", "A match-check is found by its target and its lineage is not read: one whose lineage names another intent still counts for the pairing its target names. Two kernels disagreed here.",
             [(act_c, i1(separation=sep("self", "match-check", 0))),
              (mcheck("c1", lineage_intent="i9"), i1(separation=sep("self", "match-check", 1)))])
    scenario("a_confirmation_names_its_intent", "C29", "Two intents with the same baseline: a confirmation confirms only the one its lineage names.",
             [(added(confirm("i1", one("ob-a"))), {"intents": {"i1": {"status": "open"}, "i2": {"status": "draft"}}}),
              (added(confirm("i2", one("ob-a"))), {"intents": {"i1": {"status": "open"}, "i2": {"status": "open"}}})],
             intents={"i1": one("ob-a"), "i2": one("ob-a")}, pol=dict(policy, required=["i1", "i2"]))

    def record(name, pre, verdict="passed", writer="kernel-a", **more):
        return dict(evidence(name, pre, verdict=verdict, writer=writer)["append"]["body"], **more)

    def without(body, field):
        return {"append": {"kind": "evidence", "body": {k: v for k, v in body.items() if k != field}}}

    def both(a, b, rejected=0):
        return {"obligations": {"ob-a": a, "ob-b": b}, "rejected": rejected}
    scenario("which_records_count", "C18", "A record counts for the obligation it names and for no other with the same inputs, from this kernel or any trusted writer, and only if it states a writer and a platform. Entries of other kinds take part in nothing, not even the count of rejected records. Extra fields are ignored.",
             [(evidence("ob-a", A), both(P, U)),
              (evidence("ob-b", A, writer="kernel-c"), both(P, P)),
              ({"append": {"kind": "note", "body": record("ob-a", A, verdict="failed")}}, both(P, P)),
              ({"append": {"kind": "note", "body": record("ob-a", A, core_key="sha256:" + "0" * 64)}}, both(P, P)),
              (without(record("ob-a", A, verdict="failed"), "writer"), both(P, P)),
              (without(record("ob-a", A, verdict="failed"), "platform"), both(P, P)),
              ({"append": {"kind": "evidence", "body": record("ob-a", A, verdict="failed", note="x")}}, both({"status": "conflict"}, P))],
             obligations={"ob-a": {"preimage": A}, "ob-b": {"preimage": A}}, pol=dict(policy, trusted_writers=["kernel-b", "kernel-c"]))
    backwards = copy.deepcopy(A)
    backwards["inputs"]["closure"] = list(reversed(backwards["inputs"]["closure"]))
    with_platform = copy.deepcopy(A)
    with_platform["inputs"]["platform"] = {"os": "linux", "arch": "x86_64"}
    scenario("a_preimage_that_cannot_be_keyed_is_rejected", "C18", "A record whose preimage the core-key rules refuse is rejected even though its core_key is the identity of that preimage: a set out of order, and a platform among the inputs. Two kernels disagreed here.",
             [(evidence("ob-a", backwards), both(U, U, rejected=1)),
              (evidence("ob-b", with_platform), both(U, U, rejected=2))],
             obligations={"ob-a": {"preimage": backwards}, "ob-b": {"preimage": B}})
    C = preimage("code c")

    def three(a, b, project):
        return {"intents": {"i1": {"status": a}, "i2": {"status": b}}, "project": {"status": project}}
    scenario("project_status_reads_the_required_intents", "C32", "A failing gate of an intent that is not required fails nothing. Every required intent must be delivered, not just one. A failing hard gate of a required intent fails the project even while that intent is a draft.",
             [(evidence("ob-c", C, verdict="failed"), three("draft", "draft", "unknown")),
              (added(confirm("i1", one("ob-a"))), three("open", "draft", "unknown")),
              (evidence("ob-a", A), three("fulfilled", "draft", "unknown")),
              (evidence("ob-b", B, verdict="failed"), three("fulfilled", "draft", "failed"))],
             obligations={"ob-a": {"preimage": A}, "ob-b": {"preimage": B}, "ob-c": {"preimage": C}},
             intents={"i1": one("ob-a"), "i2": one("ob-b"), "i3": one("ob-c")}, pol=dict(policy, required=["i1", "i2"]))
    only_soft = {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {"c1": {"gate": "soft", "checked_by": []}}}
    soft_bare = {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]}, "c2": {"gate": "soft", "checked_by": []}}}
    mixed = {"owner": "owner-1", "worker": "worker-1", "children": [],
             "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]}, "c2": {"gate": "deferred", "checked_by": ["ob-b"]}, "c3": {"gate": "soft", "checked_by": ["ob-a"]}}}
    scenario("uncovered_comes_first_and_soft_criteria_are_scored", "C30", "Uncovered is reported before unguarded, and for a criterion of any gate. Soft criteria are in the score. A failed deferred check leaves the intent delivered and makes the project failed.",
             [(added(confirm("i1", only_soft)), {"intents": {"i1": {"status": "uncovered", "gates": {"hard": 0, "soft": 1, "deferred": 0, "deferred_open": 0}, "score": {"met": 0, "of": 1}}}}),
              (added(confirm("i2", soft_bare)), {"intents": {"i2": {"status": "uncovered"}}}),
              (added(confirm("i3", mixed)), {"intents": {"i3": {"status": "open"}}}),
              (evidence("ob-a", A), {"intents": {"i3": {"status": "delivered", "score": {"met": 2, "of": 3}}, "i2": {"status": "uncovered", "score": {"met": 1, "of": 2}}}, "project": {"status": "passed"}}),
              (evidence("ob-b", B, verdict="failed"), {"intents": {"i3": {"status": "delivered", "gates": {"hard": 1, "soft": 1, "deferred": 1, "deferred_open": 1}, "score": {"met": 2, "of": 3}}}, "project": {"status": "failed"}})],
             intents={"i1": only_soft, "i2": soft_bare, "i3": mixed}, pol=dict(policy, required=["i3"]))
    still = {"obligations": {"ob-a": P, "ob-b": U}, "intents": {"i1": {"status": "draft", "gates": {"hard": 1, "soft": 0, "deferred": 1, "deferred_open": 1}, "score": {"met": 1, "of": 2}, "separation": sep0}},
             "project": {"status": "unknown"}, "rejected": 0}
    scenario("steps_with_nothing_to_act_on_change_nothing", "C29", "A step that names an obligation, intent or criterion that does not exist changes nothing. It does not create what it names.",
             [(evidence("ob-a", A), still),
              ({"change": {"obligation": "ob-z", "preimage": B}}, still),
              ({"set_gate": {"intent": "i9", "criterion": "c1", "to": "soft"}}, still),
              ({"set_gate": {"intent": "i1", "criterion": "c9", "to": "hard"}}, still)])
    # A check cannot close a deferred criterion, so the second one here is soft.
    scenario("a_pairing_below_the_match_check_floor_caps_its_criterion", "C36", "Decision 0055 rule 3: a criterion with any pairing whose best agreed match-check act is below the policy floor shows at most asserted; a pairing with no act is at self. Declared match-checks at helper do not lift the cap under a floor of apart; a vouched one does, criterion by criterion.",
             [(act_soft, i1(separation=sep("self", "match-check", 0))),
              (evidence("ob-a", A, level="bounded"), shown("none", "c2", "asserted", "none")),
              (evidence("ob-b", B, level="bounded"), shown("asserted", "c1", "asserted", "asserted")),
              (mcheck("c1", signed=False), shown("asserted", "c1", "asserted", "asserted")),
              (mcheck("c2", signed=False), {"intents": {"i1": {"shown": {"level": "asserted", "weakest_criterion": "c1"},
                                                                "criterion_levels": {"c1": "asserted", "c2": "asserted"},
                                                                "separation": sep("helper", "confirm-baseline", 0)}}}),
              (mcheck("c1"), shown("asserted", "c2", "bounded", "asserted")),
              (mcheck("c2"), shown("bounded", "c1", "bounded", "bounded"))],
             intents={"i1": softened}, pol=dict(policy, floors={"confirm-baseline": "helper", "match-check": "apart"}))
    scenario("a_pairing_at_self_is_capped_only_below_the_floor", "C36", "Decision 0063, ruling issue 250: the cap applies below the policy match-check floor, not at self whatever the floor. With the floor at self, a passed bounded check with no match-check act shows bounded, and the pairing is still reported at self in separation; a project that wants the wider cap sets the floor at helper or above, as the scenario above shows at apart.",
             [(act_soft, i1(separation=sep("self", "match-check", 0))),
              (evidence("ob-a", A, level="bounded"), shown("none", "c2", "bounded", "none")),
              (evidence("ob-b", B, level="bounded"), {"intents": {"i1": {"shown": {"level": "bounded", "weakest_criterion": "c1"},
                                                                "criterion_levels": {"c1": "bounded", "c2": "bounded"},
                                                                "separation": sep("self", "match-check", 0)}}})],
             intents={"i1": softened})
    # Decision 0055 rule 4: non_vacuous is worked out from the obligations whose defect_of
    # names an obligation, and with the minimum on a passed check counts for a criterion
    # only when it is shown. The planted defect itself is not asked for defects of its own.
    nv_intent = {"owner": "owner-1", "worker": "worker-1", "children": [],
                 "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a"]},
                              "c2": {"gate": "soft", "checked_by": ["ob-b"]},
                              "c3": {"gate": "soft", "checked_by": ["ob-defect"]}}}
    nv_obligations = {"ob-a": {"preimage": A}, "ob-b": {"preimage": B},
                      "ob-defect": {"preimage": C, "defect_of": "ob-a"}}
    act_nv = {"append": {"kind": "act", "body": confirm("i1", nv_intent, defects={"ob-defect": "ob-a"})}}

    def nv(status, met, project, obligations, levels=None):
        expect = {"obligations": obligations,
                  "intents": {"i1": {"status": status, "score": {"met": met, "of": 3}}},
                  "project": {"status": project}}
        if levels is not None:
            expect["intents"]["i1"]["criterion_levels"] = levels
        return expect

    scenario("a_passed_check_not_shown_able_to_fail_holds_its_criterion", "C19",
             "Decision 0055 rule 4, minimum on: ob-a has a planted defect that has not passed, so it is not-shown and its passed record does not meet the hard criterion; ob-b has none planted, which is not shown either, so the soft criterion it checks is not met. The defect obligation is not asked for defects of its own: passed, it meets the soft criterion that names it. When the defect passes under its current inputs ob-a is shown and the intent is fulfilled, with the soft criterion ob-b checks still not met.",
             [(act_nv, nv("open", 0, "unknown",
                          {"ob-a": dict(U, non_vacuous="not-shown"), "ob-b": dict(U, non_vacuous="none-planted"),
                           "ob-defect": U})),
              (evidence("ob-a", A, level="bounded"),
               nv("open", 0, "unknown", {"ob-a": {"status": "passed", "non_vacuous": "not-shown"}},
                  {"c1": "none", "c2": "none", "c3": "none"})),
              (evidence("ob-b", B, level="bounded"),
               nv("open", 0, "unknown", {"ob-b": {"status": "passed", "non_vacuous": "none-planted"}})),
              (evidence("ob-defect", C, verdict="failed"),
               nv("open", 0, "unknown", {"ob-a": {"status": "passed", "non_vacuous": "not-shown"},
                                         "ob-defect": F})),
              ({"change": {"obligation": "ob-defect", "preimage": preimage("code c2")}},
               nv("open", 0, "unknown", {"ob-defect": U})),
              (evidence("ob-defect", preimage("code c2")),
               nv("fulfilled", 2, "passed",
                  {"ob-a": {"status": "passed", "non_vacuous": "shown"},
                   "ob-b": {"status": "passed", "non_vacuous": "none-planted"}, "ob-defect": P},
                  {"c1": "bounded", "c2": "none", "c3": "asserted"}))],
             intents={"i1": nv_intent}, obligations=nv_obligations,
             pol=dict(policy, non_vacuity=True))
    scenario("without_the_non_vacuity_minimum_nothing_is_held_back", "C19",
             "Decision 0055 rule 4, minimum off: non_vacuous is still reported for each obligation that is not itself a planted defect (not-shown, none-planted, then shown), and nothing is held back: a passed check meets its criterion whether or not it has been shown able to fail.",
             [(act_nv, nv("open", 0, "unknown",
                          {"ob-a": dict(U, non_vacuous="not-shown"), "ob-b": dict(U, non_vacuous="none-planted"),
                           "ob-defect": U})),
              (evidence("ob-a", A, level="bounded"),
               nv("fulfilled", 1, "passed", {"ob-a": {"status": "passed", "non_vacuous": "not-shown"}},
                  {"c1": "bounded", "c2": "none", "c3": "none"})),
              (evidence("ob-b", B, level="bounded"),
               nv("fulfilled", 2, "passed", {"ob-b": {"status": "passed", "non_vacuous": "none-planted"}})),
              (evidence("ob-defect", C),
               nv("fulfilled", 3, "passed",
                  {"ob-a": {"status": "passed", "non_vacuous": "shown"}, "ob-defect": P},
                  {"c1": "bounded", "c2": "bounded", "c3": "asserted"}))],
             intents={"i1": nv_intent}, obligations=nv_obligations,
             pol=dict(policy, non_vacuity=False))

    def nothing(status="draft"):
        return {"obligations": {"ob-a": U, "ob-b": U}, "rejected": 0, "intents": {"i1": {"status": status}}}
    def appended(body):
        return {"append": {"kind": "evidence", "body": body}}
    whole = record("ob-a", A, verdict="failed")
    scenario("what_is_not_a_record_counts_for_nothing", "C18", "An evidence entry with a verdict that is neither passed nor failed, with a field missing, or with a body that is not an object, counts for nothing and is not counted as rejected either. An act with no actor is malformed and confirms nothing. The kernel answers every one of these steps and carries on: the last two steps are ordinary and must work.",
             [(evidence("ob-a", A, verdict="error"), nothing()),
              (evidence("ob-a", A, verdict="error", key=canonical.identity(A2)), nothing()),
              ({"append": {"kind": "evidence", "body": {}}}, nothing()),
              ({"append": {"kind": "evidence", "body": "passed"}}, nothing())]
             + [(without(whole, field), nothing()) for field in ("obligation", "platform", "writer", "core_key", "preimage")]
             # Not rejected either: with a wrong key these would be rejected if they were records. They are not records.
             + [(without(record("ob-a", A, core_key=canonical.identity(A2)), field), nothing()) for field in ("writer", "platform")]
             # A field of the wrong type counts as lacking it: not a record, so not rejected either.
             + [(appended(dict(record("ob-a", A, core_key=canonical.identity(A2)), **{field: odd})), nothing())
                for field, odd in (("platform", True), ("writer", 7), ("obligation", False), ("core_key", -1), ("preimage", []))]
             # Which comes first: an entry that is not a record is not one, whatever else is wrong with it.
             + [(appended(dict(record("ob-a", dict(A, inputs=dict(A["inputs"], closure=[{}]))), platform=field_value)), nothing())
                for field_value in (True, -1)]
             + [(appended(dict(record("ob-a", dict(A, kind="match-check")), platform=True, core_key=canonical.identity(A))), nothing())]
             + [(added({k: v for k, v in confirm("i1", intent).items() if k != "actor"}), nothing()),
                (added([]), nothing()),
                (evidence("ob-a", A), {"obligations": {"ob-a": P, "ob-b": U}, "rejected": 0, "intents": {"i1": {"status": "draft"}}}),
                (act_c, {"obligations": {"ob-a": P, "ob-b": U}, "rejected": 0, "intents": {"i1": {"status": "delivered"}}, "project": {"status": "passed"}})])
    two_checks = {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {"c1": {"gate": "hard", "checked_by": ["ob-a", "ob-z"]}}}
    scenario("names_the_scenario_does_not_define", "C32", "An obligation that a criterion names and the scenario does not define is unknown, never run: the criterion is covered and not met. A required intent that the scenario does not define is not delivered, so the project is never passed; a failure elsewhere still fails it.",
             [(added(confirm("i1", one("ob-a"))), {"intents": {"i1": {"status": "open"}, "i2": {"status": "draft"}}, "project": {"status": "unknown"}}),
              (added(confirm("i2", two_checks)), {"intents": {"i1": {"status": "open"}, "i2": {"status": "open"}}, "project": {"status": "unknown"}}),
              (evidence("ob-a", A), {"obligations": {"ob-a": P}, "intents": {"i1": {"status": "fulfilled"}, "i2": {"status": "open", "score": {"met": 0, "of": 1}}}, "project": {"status": "unknown"}}),
              (evidence("ob-a", A, verdict="failed"), {"obligations": {"ob-a": {"status": "conflict"}}, "project": {"status": "failed"}})],
             obligations={"ob-a": {"preimage": A}}, intents={"i1": one("ob-a"), "i2": two_checks}, pol=dict(policy, required=["i1", "i9"]))
    empty = {"owner": "owner-1", "worker": "worker-1", "children": [], "criteria": {}}

    def levels(level, criterion):
        return {"intents": {"i1": {"shown": {"level": level, "weakest_criterion": criterion}}, "i2": {"shown": {"level": "none", "weakest_criterion": None}}}}
    scenario("a_stated_none_is_none_and_no_criteria_show_nothing", "C24", "A record that states the level none is taken at none: it is on the scale, so it is not raised to asserted. A stronger record for the same inputs then decides. An intent with no criteria shows none and names no criterion.",
             [(evidence("ob-a", A, level="none"), dict(levels("none", "c1"), obligations={"ob-a": P})),
              (evidence("ob-a", A, level="sampled"), levels("sampled", "c1"))],
             intents={"i1": one("ob-a"), "i2": empty}, obligations={"ob-a": {"preimage": A}})


def main() -> int:
    core_keys()
    acts()
    ledger()
    status()
    check = "--check" in sys.argv
    stale = []
    for path, text in OUT.items():
        target = ROOT / path
        if check:
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                stale.append(path)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    if check and stale:
        print("these files are not what tools/gen_kit_vectors.py produces:", ", ".join(stale))
        return 1
    print(f"{len(OUT)} files {'checked' if check else 'written'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
