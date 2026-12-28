"""The reference for a kernel's `status` command (decision 0034). Stage-0 helper.

    python tools/project_status.py [--kernel CMD...] < INPUT.json

It follows the rules in conformance/README.md, "How a project's status is judged", step by step:
it reads the project file, asks the providers the site names for the obligations and the intents,
reads the ledgers and the policy it is given, and prints the status scenario it would judge, with
the coverage and what it could not serve. It holds no status rules of its own: the report is what
a kernel's `scenario` command gives for that scenario, so without `--kernel` the report is left out.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import host  # noqa: E402
import ledger  # noqa: E402
import message_schemas  # noqa: E402
from policy_input import FLOOR_DEFAULTS  # noqa: E402
from versions import satisfies  # noqa: E402

SERVED = ("definition.index", "obligation.enumerate", "intent.index")
SHARED = "obligation.enumerate"  # any number of bindings may check a file; all else that is served reads it for one binding (decision 0101)
ENUMERATED: dict = {}  # each obligation's binding, as enumerated, the files of F (step 5) and the tools it is given (step 6), for a run command
GRANTED: list = []  # what each provider that was asked takes for granted in all its results (decision 0093)
TRANSCRIPT: list = []  # every message sent to and read from a provider, in order, for a run command that keeps one
KEEP_OPEN: dict | None = None  # a run command sets this: step 5's sessions of bindings that check are kept open
DEFECT_MARK = "::defect:"  # in a check's name: what stands before the last one is the check that it is planted in (decision 0104 rule 2)
# Decision 0099: what an obligation is about, and the links that a criterion can declare not applicable.
KINDS = ("check", "specification", "build", "conformance")
LINKS = ("specification-code", "code-runs", "runs-world")
NOTHING = {"do": {"set_gate": {"intent": "", "criterion": "", "to": "hard"}}}


class Stop(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


def strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def command_ok(value) -> bool:
    """A command: a non-empty list of strings, none holding a NUL, which no program's arguments can carry."""
    return strings(value) and bool(value) and all("\x00" not in x for x in value)


def sort_key(text: str) -> list[int]:
    """How the canonical encoding sorts keys: by UTF-16 code units."""
    return list(text.encode("utf-16-be"))


def canonical_sorted(items) -> list[str]:
    """Sorted as the canonical encoding sorts keys, each once."""
    return sorted(set(items), key=sort_key)


def canonical_set(values: list) -> list:
    """A list of JSON values as a set: each distinct value (by its canonical text) once, sorted by that text as the
    canonical encoding sorts keys."""
    distinct = {canonical.encode(value): value for value in values}
    return [distinct[text] for text in sorted(distinct, key=sort_key)]


def relpath_ok(rel) -> bool:
    """Relative, and the same on every system: no drive (no `:`), no backslash, no NUL (no file's name holds one), no
    empty, `.` or `..` segment."""
    return isinstance(rel, str) and bool(rel) and not rel.startswith("/") and "\\" not in rel and ":" not in rel and "\0" not in rel \
        and all(seg not in ("", ".", "..") for seg in rel.split("/"))


def reached_without_link(root: pathlib.Path, rel: str) -> bool:
    here = root
    for part in rel.split("/"):
        here = here / part
        try:
            if here.is_symlink() or host.is_junction(here):
                return False
        except OSError:
            return True  # cannot be looked at: no link is seen here, and the step that reads or checks the path decides
    return True


def is_dir(path: pathlib.Path) -> bool:
    """A folder, shown to be one: a path a step of which cannot be looked at is not (some Pythons raise there)."""
    try:
        return path.is_dir()
    except OSError:
        return False


def is_file(path: pathlib.Path) -> bool:
    """A regular file, shown to be one: a path a step of which cannot be looked at is not (some Pythons raise there)."""
    try:
        return path.is_file()
    except OSError:
        return False


# Step 1. The input.

LEVELS = ("self", "helper", "apart", "tested", "cross-make", "credentialed")
FLOOR_KINDS = ("confirm-baseline", "match-check", "grant-amendment", "close-deferred", "change-policy")
POLICY_KEYS = {"required", "min_hard_gates", "floors", "not_applied"}


def is_policy_identity(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None


# The fields that say which fact source an observation and a change of policy have to have.
SOURCES_ASKED = ("deferred_observation_source", "change_policy_source")


# What an executor says about how far it kept a run apart (decision 0094), the weakest word first.
ISOLATION = ("none", "best-effort", "enforced")


def isolation_rank(word) -> int:
    """A missing or unknown word promises nothing."""
    return ISOLATION.index(word) if word in ISOLATION else 0


# The levels that a criterion can show (decision 0019), the weakest first, and the gates that a policy can ask one of (decision 0097).
SCALE = ("none", "asserted", "observed", "sampled", "bounded", "proven")
GATES = ("hard", "soft", "deferred")


def policy_problem(policy) -> str | None:
    """Why the policy, in the form the site hands over, cannot be read; or None. The site has read the full policy,
    checked it against policy.schema.json, filled in its defaults, and named every field no status rule applies."""
    if not isinstance(policy, dict) or set(policy) - {"varying", "max_deferred_days", *SOURCES_ASKED, "authored_identity", "non_vacuity", "min_isolation", "min_shown", "reference"} != POLICY_KEYS:
        return "the policy must be an object holding exactly required, min_hard_gates, floors and not_applied"
    if "max_deferred_days" in policy and (type(policy["max_deferred_days"]) is not int or not 1 <= policy["max_deferred_days"] <= 9_007_199_254_740_991):
        return "policy.max_deferred_days is not a positive whole number"
    for field in SOURCES_ASKED:
        if policy.get(field, "declared") not in ("declared", "attested", "checked"):
            return f"policy.{field} is not declared, attested or checked"
    if "authored_identity" in policy and not is_policy_identity(policy["authored_identity"]):
        return "policy.authored_identity is not a SHA-256 identity"
    if "varying" in policy:
        sampling = policy["varying"]
        limits = {"min_runs": 9007199254740991, "min_agree_percent": 100}
        if not isinstance(sampling, dict) or any(
                key not in limits or type(value) is not int or not 1 <= value <= limits[key]
                for key, value in sampling.items()):
            return "policy.varying has invalid sampling floors"
    if "non_vacuity" in policy and type(policy["non_vacuity"]) is not bool:
        return "policy.non_vacuity is not true or false"
    if policy.get("min_isolation", "none") not in ISOLATION:
        return "policy.min_isolation is not none, best-effort or enforced"
    shown = policy.get("min_shown", {})
    if not isinstance(shown, dict) or not all(gate in GATES and level in SCALE for gate, level in shown.items()):
        return "policy.min_shown maps hard, soft and deferred to levels of the scale"
    if "reference" in policy and not isinstance(policy["reference"], str):
        return "policy.reference is not a string"
    if not strings(policy["required"]):
        return "policy.required is not a list of strings"
    if not (type(policy["min_hard_gates"]) is int and policy["min_hard_gates"] >= 0):
        return "policy.min_hard_gates is not a whole number of at least 0"
    floors = policy["floors"]
    if not isinstance(floors, dict) or not all(k in FLOOR_KINDS and v in LEVELS for k, v in floors.items()):
        return "policy.floors maps kinds of act to levels on the scale"
    if not strings(policy["not_applied"]) or policy["not_applied"] != sorted(set(policy["not_applied"]), key=sort_key):
        return "policy.not_applied is not a sorted list of strings, each once"
    return None


def compare_policy(asked: dict) -> dict | None:
    if "reference_line" in asked and not isinstance(asked["reference_line"], str):
        raise Stop("bad-input", "reference_line is not a string")
    if "reference_policy" in asked:  # decision 0074: the policy the request names, in the form the judged one has
        problem = policy_problem(asked["reference_policy"])
        if problem:
            raise Stop("bad-input", f"the reference policy: {problem}")
        if asked.get("reference_policy_identity") != canonical.identity(asked["reference_policy"]):
            raise Stop("bad-input", "reference_policy is not the policy reference_policy_identity names")
    if "reference_policy_identity" not in asked:
        return None
    reference = asked["reference_policy_identity"]
    if reference is not None and not is_policy_identity(reference):
        raise Stop("bad-input", "reference_policy_identity needs a SHA-256 identity or null")
    identity = canonical.identity(asked["policy"])
    comparison = "unavailable" if reference is None else "same" if identity == reference else "differs"
    # Decision 0084: what an approval of this change has to name. It is made of both policies, so it says which one is replaced.
    change = {"change_identity": canonical.identity({"policy": identity, "replaces": reference})} if comparison == "differs" else {}
    return {"judged_identity": identity, "reference_identity": reference, "comparison": comparison, **change}


def check_input(asked) -> dict | None:
    if not isinstance(asked, dict):
        raise Stop("bad-input", "the input is not an object")
    site = asked.get("site")
    ok = all(isinstance(asked.get(k), str) for k in ("root", "project", "policy_source", "owner_ledger")) \
        and isinstance(site, dict) and strings(asked.get("ledgers")) \
        and relpath_ok(asked.get("project")) and relpath_ok(asked.get("owner_ledger")) and all(relpath_ok(p) for p in asked.get("ledgers", []))
    if ok:
        platform, tools, providers, deadline = site.get("platform"), site.get("tools"), site.get("providers"), site.get("deadline_ms")
        ok = isinstance(site.get("writer"), str) and isinstance(site.get("runner"), str) \
            and isinstance(platform, dict) and isinstance(platform.get("os"), str) and isinstance(platform.get("arch"), str) \
            and isinstance(tools, list) and all(isinstance(t, dict) and all(isinstance(t.get(k), str) for k in ("name", "version", "digest")) for t in tools) \
            and isinstance(providers, dict) and all(isinstance(p, dict) and command_ok(p.get("command")) and strings(p.get("code"))
                                                    for p in providers.values()) \
            and type(deadline) is int and 0 < deadline <= 86_400_000
    if not ok:
        raise Stop("bad-input", "the input does not have the shape the contract gives")
    # Every run has to name this platform and may hold no such field, so no check could be answered (decision 0103).
    if unknown := message_schemas.unknown_field("site.platform", site["platform"], message_schemas.PLATFORM):
        raise Stop("bad-input", unknown)
    if "as_of" in asked and (type(asked["as_of"]) is not int or not 0 <= asked["as_of"] <= 9_007_199_254_740_991):
        raise Stop("bad-input", "as_of is not a whole UTC second")
    problem = policy_problem(asked.get("policy"))
    if problem:
        raise Stop("bad-input", problem)
    comparison = compare_policy(asked)
    root = pathlib.Path(asked["root"])
    if asked["root"] == "" or "\0" in asked["root"] or not is_dir(root):  # "" would be wherever the command was started
        raise Stop("bad-input", "root is not a directory")
    for name, provider in sorted(site["providers"].items()):
        if len(set(provider["code"])) != len(provider["code"]):
            raise Stop("bad-input", f"{name}: a code path listed twice")
        for rel in provider["code"]:
            if not relpath_ok(rel) or not reached_without_link(root, rel) or not is_file(root / rel):
                raise Stop("bad-input", f"{name}: code path {rel!r} is not a regular file under root reached without a link")
    # Then every provider's code is read, before any provider is started.
    for name, provider in sorted(site["providers"].items()):
        provider["digest"] = code_digest(root, provider["code"])
    return comparison


# Step 2. The project file.

HEADER = re.compile(r"\[(project|policy)\]|\[\[(binding|platform|tool)\]\]")
STRING = r'"[^"\\]*"'
VALUE = re.compile(rf"({STRING}|\[ *(?:{STRING}(?: *, *{STRING})*)? *\])( +#.*)? *")
KEY = re.compile(r"([a-z_]+) = (.*)")
FORBIDDEN = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f]")


def read_project(raw: bytes) -> dict:
    """The subset of TOML the contract allows, or Stop("bad-project")."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Stop("bad-project", "not UTF-8") from None
    if text.startswith("﻿"):
        raise Stop("bad-project", "a byte-order mark")
    tables: dict = {"binding": [], "platform": [], "tool": []}
    here = None
    for number, line in enumerate(text.split("\n"), 1):
        if FORBIDDEN.search(line):
            raise Stop("bad-project", f"line {number}: a carriage return, tab or control character")
        if line.strip(" ") == "" or line.lstrip(" ").startswith("#"):
            continue
        header = HEADER.fullmatch(line)
        if header:
            if header.group(1):
                if header.group(1) in tables:
                    raise Stop("bad-project", f"line {number}: [{header.group(1)}] is given twice")
                here = tables[header.group(1)] = {}
            else:
                here = {}
                tables[header.group(2)].append(here)
            continue
        pair = KEY.fullmatch(line)
        value = VALUE.fullmatch(pair.group(2)) if pair else None
        if not pair or not value:
            raise Stop("bad-project", f"line {number}: not in the subset of TOML a kernel reads")
        if here is None or pair.group(1) in here:
            raise Stop("bad-project", f"line {number}: a key before any header, or given twice")
        raw_value = value.group(1)
        here[pair.group(1)] = [s[1:-1] for s in re.findall(STRING, raw_value)] if raw_value.startswith("[") else raw_value[1:-1]
    names = []
    for binding in tables["binding"]:
        if not isinstance(binding.get("name"), str) or not isinstance(binding.get("provider"), str) \
                or not isinstance(binding.get("capabilities"), list) or not isinstance(binding.get("match", []), list):
            raise Stop("bad-project", "a binding needs a name, a provider and a list of capabilities, and match is a list")
        if not all(host.pattern_ok(p) for p in binding.get("match", [])):
            raise Stop("bad-project", f"binding {binding['name']}: a match pattern outside the pattern language")
        names.append(binding["name"])
    if len(names) != len(set(names)):
        raise Stop("bad-project", "two bindings have one name")
    if not all(isinstance(tool.get("name"), str) and isinstance(tool.get("constraint"), str) for tool in tables["tool"]):
        raise Stop("bad-project", "a tool needs a name and a constraint, both text")
    return tables


# Steps 4 and 5. Files and obligations.

def claimed(root: pathlib.Path, patterns: list[str]) -> list[dict]:
    try:
        return [host.file_ref(root / p, root) for p in sorted(host.claimed(root, patterns), key=sort_key)]
    except (host.Unreadable, OSError) as err:
        raise Stop("unreadable-file", str(err)) from None


def session(root: pathlib.Path, site: dict, binding: dict):
    try:
        sess = host.Session(site["providers"][binding["provider"]]["command"], root, TRANSCRIPT, deadline_ms=site["deadline_ms"])
    except host.Refused as err:
        raise Stop(str(err), f"{binding['provider']}: {err.detail}" if err.detail else binding["provider"]) from None
    except OSError as err:
        raise Stop("provider-not-started", f"{binding['provider']}: {err}") from None
    manifest = sess.manifest
    if not all(isinstance(manifest.get(k), str) for k in ("name", "version", "protocol")) or manifest["protocol"] != "0.2":
        sess.close()
        raise Stop("bad-manifest", "name and version must be strings, and protocol the one hello offered, 0.2")
    if manifest["name"] != binding["provider"]:
        sess.close()
        raise Stop("provider-mismatch", f"binding {binding['name']} names {binding['provider']}, the provider says {manifest['name']}")
    GRANTED.append({"binding": binding["name"], "provider": binding["provider"], "items": canonical_sorted(manifest["trusted_base"])})
    return sess


def ask(sess, capability: str, body: dict) -> dict:
    try:
        answer = sess.ask(capability, body)
    except host.Refused as err:
        raise Stop(str(err), capability) from None
    if unknown := message_schemas.unknown_field(capability, answer):  # decision 0103
        raise Stop("bad-answer", f"binding {body['binding']}: {unknown}")
    return answer


def code_digest(root: pathlib.Path, paths: list[str]) -> str:
    try:
        files = {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in paths}
    except OSError as err:
        raise Stop("unreadable-file", str(err)) from None
    return canonical.identity(files)[len("sha256:"):][:16]


def obligation_shape(item) -> bool:
    return isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"] != "" and item.get("kind") in KINDS \
        and strings(item.get("specified_by")) and strings(item.get("targets", [])) and isinstance(item.get("expect"), str) \
        and isinstance(item.get("config"), dict) and isinstance(item.get("defect_of", ""), str)


def definitions_of(root: pathlib.Path, site: dict, bindings: list[dict], claims: dict) -> list[dict] | None:
    """Read complete definition bindings. Identity is scoped by the binding and the name."""
    selected = sorted((b for b in bindings if "definition.index" in b["capabilities"]), key=lambda b: sort_key(b["name"]))
    if not selected:
        return None
    indexed = []
    for binding in selected:
        name = binding["name"]
        files = claims[name]
        sess = session(root, site, binding)
        try:
            body = ask(sess, "definition.index", {"binding": name, "files": files})
        finally:
            sess.close()
        definitions, rejected = body.get("definitions"), body.get("rejected")
        if not isinstance(definitions, list) or not isinstance(rejected, list) or not all(
            isinstance(d, dict) and isinstance(d.get("name"), str) and d["name"]
            and isinstance(d.get("identity"), str) and re.fullmatch(r"sha256:[0-9a-f]{64}", d["identity"])
            and d.get("granularity") in ("file", "module", "definition") and strings(d.get("depends_on"))
            and strings(d.get("files")) and d["files"] for d in definitions
        ) or not all(isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"] for item in rejected):
            raise Stop("bad-answer", f"binding {name}: malformed definition index")
        names = {d["name"] for d in definitions}
        claimed_files = {file["path"] for file in files}
        materialised = {file for d in definitions for file in d["files"]}
        if len(names) != len(definitions) or not materialised <= claimed_files:
            raise Stop("bad-answer", f"binding {name}: duplicate definition or unclaimed file")
        if rejected or materialised != claimed_files:
            raise Stop("definition-index-incomplete", f"binding {name}: some claimed files have no complete definition index")
        indexed.extend({"binding": name, "definition": d["name"], "files": d["files"]} for d in definitions)
    return sorted(indexed, key=lambda d: (sort_key(d["binding"]), sort_key(d["definition"])))


def touch_report(definitions: list[dict], touches: dict) -> dict:
    declarations = {(name, reference) for name, refs in touches.items() for reference in refs}
    unresolved = set(declarations)
    collisions = []
    for definition in definitions:
        claimants = set()
        for intent, reference in declarations:
            prefix = reference if reference.endswith("/") else reference + "/"
            if reference == definition["definition"] or any(
                    file == reference or file.startswith(prefix) for file in definition["files"]):
                claimants.add(intent)
                unresolved.discard((intent, reference))
        if len(claimants) > 1:
            collisions.append({"binding": definition["binding"], "definition": definition["definition"],
                               "intents": canonical_sorted(claimants)})
    return {"collisions": collisions,
            "unresolved": [{"intent": name, "reference": ref}
                           for name, ref in sorted(unresolved, key=lambda pair: tuple(map(sort_key, pair)))]}


def tools_given(binding: str, manifest: dict, tools: list[dict], declared: list[dict]) -> tuple[list[dict], list[dict]]:
    """The site's tools that a check of this binding is given, and what ruled out each other one that its provider names (decision 0092)."""
    given, ruled_out = [], []
    for tool in tools:
        entries = [entry for entry in manifest["tools"] if entry["name"] == tool["name"]]
        if not entries:
            continue  # pinned for another provider, so it changes no key of this one
        # A tool that stands in the project has no version of its own (decision 0088).
        limits = [("provider", entry["constraint"]) for entry in entries if "constraint" in entry and "in_project" not in entry]
        limits += [("project", entry["constraint"]) for entry in declared if entry["name"] == tool["name"]]
        against = [{"binding": binding, "tool": tool["name"], "version": tool["version"], "constraint": constraint, "by": by}
                   for by, constraint in limits if not satisfies(tool["version"], constraint)]
        ruled_out += against
        given += [] if against else [tool]
    return given, ruled_out


def planted_in_another_kind(given: dict[str, tuple[str, str | None]]) -> str | None:
    """What is wrong if a planted defect is of another kind than the check it is planted in (decision 0099), or None. `given` holds
    the kind of each obligation, and what it is planted in. Nobody knows what a check is about that its own provider rejects."""
    for name, (kind, of) in given.items():
        if of in given and given[of][0] != kind:
            return f"{name} is of the kind `{kind}`, and {of}, in which it is planted, is of the kind `{given[of][0]}`"
    return None


def take_lists(items: list[dict], claimed: list[str]) -> tuple[str, str] | None:
    """Fill in the lists of files that these obligations leave out, and say what a host refuses in any of their lists, as a reason
    and in words, or None (decisions 0086 and 0100). `claimed` names the files that the request gave. Each rule looks at every
    obligation before the next one does. The provider kit asks this function too, so that an author hears of it there first."""
    for item in items:
        host.fill_lists(item, list(claimed))
    for item in items:
        inputs = item["inputs"]
        if not strings(inputs) or inputs != sorted(set(inputs), key=sort_key) or not set(inputs) <= set(claimed):
            return "bad-inputs", f"{item['name']}: `inputs` is no sorted list of files that its binding claims, or holds one twice"
    for item in items:
        if fault := host.fault_of_lists(item):
            return "bad-inputs", f"{item['name']}: {fault}"
    for item in items:
        if not host.named_files(item) <= set(item["inputs"]):
            return "unknown-file", item["name"]
    return None


def obligations_of(root: pathlib.Path, site: dict, bindings: list[dict], claims: dict, declared: list[dict]) -> tuple[dict, list, list, list]:
    """What each provider lists, what it could not make into a check, with its own words (decision 0082 rule 1), and which tools
    its checks are not given (decision 0092)."""
    found, listed, unchecked, not_given, without_check = {}, [], [], [], []
    for binding in sorted((b for b in bindings if "obligation.enumerate" in b["capabilities"]), key=lambda b: sort_key(b["name"])):
        files = claims[binding["name"]]
        identity = {f["path"]: f["identity"] for f in files}
        sess = session(root, site, binding)
        keep = KEEP_OPEN is not None and not set(host.CHECKED_UNDER.values()).isdisjoint(binding["capabilities"])
        try:
            body = ask(sess, "obligation.enumerate", {"binding": binding["name"], "definitions": [], "files": files})
        except Stop:
            sess.close()
            raise
        if keep:
            KEEP_OPEN[binding["name"]] = sess  # a run command checks with this same session: the provider cannot change
        else:
            sess.close()
        items, rejected = body.get("obligations"), body.get("rejected", [])
        # Each rule over every obligation of the answer, before the next rule.
        if not isinstance(items, list) or not isinstance(rejected, list) \
                or not all(isinstance(r, dict) and isinstance(r.get("name"), str) for r in rejected) \
                or not all(obligation_shape(item) for item in items):
            raise Stop("bad-answer", f"binding {binding['name']}: the answer does not have the shape the contract gives")
        for item in (item for item in items if not host.mapping_fits_the_kind(item)):  # decision 0100
            raise Stop("bad-answer", f"binding {binding['name']}: {item['name']} is of the kind `{item['kind']}`. An obligation names at least one file in `mapping` if it is a `conformance` check, and has no such field otherwise")
        for item in items:  # decision 0102
            if item["expect"] != ("violated" if "defect_of" in item else "holds"):
                raise Stop("bad-answer", f"binding {binding['name']}: {item['name']} expects `{item['expect']}`. It must be `violated` with a `defect_of`, and `holds` without one")
        if fault := take_lists(items, list(identity)):
            raise Stop(*fault)
        # Decision 0102: a planted defect is of another obligation of this answer. If the answer rejects that one, the defect shows nothing.
        names, rejected_names = {item["name"] for item in items}, {r["name"] for r in rejected}
        for item in (item for item in items if "defect_of" in item and item["defect_of"] not in names):
            if item["defect_of"] not in rejected_names:
                raise Stop("unknown-obligation", f"{item['name']} is a planted defect of {item['defect_of']}, and binding {binding['name']} gives no such check")
            without_check.append((item["name"], item["defect_of"], binding["name"]))
        tools, ruled_out = tools_given(binding["name"], sess.manifest, site["tools"], declared)
        not_given += ruled_out
        for item in items:
            if item["name"] in found:
                first = next(o["binding"] for o in listed if o["name"] == item["name"])
                raise Stop("duplicate-obligation", f"{item['name']} is given " + (f"twice by {first}" if first == binding["name"] else f"by {first} and by {binding['name']}"))
            given = [{"path": p, "identity": identity[p]} for p in item["inputs"]]
            version = f"{sess.manifest['version']}+{site['providers'][binding['provider']]['digest']}+{site['runner']}"
            found[item["name"]] = {"preimage": {
                "obligation": host.question(binding["name"], item), "kind": item["kind"],
                "inputs": {**host.key_lists(item, given), "tools": [{"name": t["name"], "digest": t["digest"]} for t in tools],
                           "config": canonical.identity(item["config"]), "expect": item["expect"]},
                "provider": {"name": sess.manifest["name"], "version": version, "protocol": sess.manifest["protocol"]}},
                # Decision 0055 rule 4: a planted defect names the obligation it guards.
                **({"defect_of": item["defect_of"]} if "defect_of" in item else {}),
                # Decision 0100 rule 8: a conformance check names its files. Its result is worth no more than its specification and its mapping.
                **({role: item[role] for role in host.ROLES} if "mapping" in item else {})}
            listed.append({"binding": binding["name"], "name": item["name"]})
            ENUMERATED[item["name"]] = {"binding": binding, "item": item, "inputs": given, "tools": tools}
        unchecked += [{"binding": binding["name"], "name": r["name"], **{key: r[key] for key in ("code", "detail") if isinstance(r.get(key), str)}}
                      for r in rejected]
    for name, of, by in without_check:
        if of in found:
            giver = next(o["binding"] for o in listed if o["name"] == of)
            raise Stop("unknown-obligation", f"{name} is a planted defect of {of}, which binding {by} rejects and binding {giver} gives")
    settled: set[str] = set()  # From one planted defect to the next, the names must come to a check (decision 0102).
    for name in found:
        walk: dict[str, None] = {}
        while name not in settled and "defect_of" in found.get(name, {}):
            if name in walk:
                raise Stop("unknown-obligation", f"following `defect_of` from {name} leads back to it, and never to a check")
            walk[name] = None
            name = found[name]["defect_of"]
        settled |= walk.keys()
    if wrong := planted_in_another_kind({name: (each["preimage"]["kind"], each.get("defect_of")) for name, each in found.items()}):
        raise Stop("bad-answer", wrong)
    listed.sort(key=lambda o: (sort_key(o["binding"]), sort_key(o["name"])))
    return found, listed, canonical_set(unchecked), canonical_set(not_given)


def kind_of(obligation: dict) -> str | None:
    """What this obligation is about, in the word of its key, or None where that gives none that is a text (decision 0099)."""
    preimage = obligation.get("preimage")
    kind = preimage.get("kind") if isinstance(preimage, dict) else None
    return kind if isinstance(kind, str) else None


def checks_unsaid(names, obligations: dict) -> dict:
    """What a confirmation covers of these checks beside their names, and of the ones that they are planted in. `defects`
    (decision 0104) gives, wherever a name doesn't say it, the check that one is planted in, or None for no planted defect.
    `kinds` (decision 0099) gives the kind of each that isn't `check`. An empty field is left out, and of a check that the
    project doesn't have neither says anything.

    Whoever makes a confirmation or a match-check act puts these fields into its target."""
    defects, kinds, seen, left = {}, {}, set(), list(names)
    while left:
        name = left.pop()
        if name in seen or name not in obligations:
            continue
        seen.add(name)
        of = obligations[name].get("defect_of")
        told, mark, _ = name.rpartition(DEFECT_MARK)
        if of != (told if mark else None):
            defects[name] = of
        if (kind := kind_of(obligations[name])) != "check":
            kinds[name] = kind
        if of is not None:
            left.append(of)
    return {field: told for field, told in (("defects", defects), ("kinds", kinds)) if told}


# Step 7. Intents.

def varying_links(links: list) -> dict | None:
    varying = {}
    for link in links:
        if not isinstance(link, dict) or not isinstance(link.get("binding"), str) or not isinstance(link.get("obligation"), str):
            return None
        if "varying" not in link:
            continue
        plan = link["varying"]
        if not isinstance(plan, dict) or set(plan) != {"runs", "agree"}:
            return None
        runs, agree = plan["runs"], plan["agree"]
        if type(runs) is not int or type(agree) is not int or not 1 <= agree <= runs <= 9_007_199_254_740_991:
            return None
        declaration = {"binding": link["binding"], "runs": runs, "agree": agree}
        obligation = link["obligation"]
        if obligation in varying and varying[obligation] != declaration:
            return None
        varying[obligation] = declaration
    return varying


def project_name_of(project: dict) -> str | None:
    """The `[project] name` that selects a scoped criterion's patterns (decision 0048); none unless it is text."""
    table = project.get("project")
    name = table.get("name") if isinstance(table, dict) else None
    return name if isinstance(name, str) else None


def scoped_links_shaped(criterion: dict) -> bool:
    """Decision 0048: a scoped criterion maps project names to distinct patterns, and each of its links names the
    authored patterns it matched, all from those scopes. A criterion without scopes carries no link patterns. Decision 0082:
    only it may name the authored patterns that matched nothing; for a scoped one the links say it already."""
    if "scopes" not in criterion:
        lost = criterion.get("unmatched", [])
        return strings(lost) and all(lost) and len(set(lost)) == len(lost) \
            and not any(isinstance(link, dict) and "patterns" in link for link in criterion["links"])
    if "unmatched" in criterion:
        return False
    scopes = criterion["scopes"]
    if not isinstance(scopes, dict) or not scopes or not all(
            isinstance(name, str) and name != "" and isinstance(patterns, list) and patterns
            and strings(patterns) and all(patterns) and len(set(patterns)) == len(patterns)
            for name, patterns in scopes.items()):
        return False
    declared = {pattern for patterns in scopes.values() for pattern in patterns}
    return all(isinstance(link.get("patterns"), list) and link["patterns"] and strings(link["patterns"])
               and len(set(link["patterns"])) == len(link["patterns"]) and set(link["patterns"]) <= declared
               for link in criterion["links"])


def is_declaration(links) -> bool:
    """The links that a criterion declares not applicable (decision 0099): at least one, each of them known and there once."""
    return strings(links) and bool(links) and set(links) <= set(LINKS) and len(set(links)) == len(links)


def intent_shape(it) -> bool:
    def person(p):
        return isinstance(p, dict) and isinstance(p.get("id"), str)
    return isinstance(it, dict) and isinstance(it.get("name"), str) and it["name"] != "" and isinstance(it.get("text"), str) \
        and person(it.get("owner")) and ("worker" not in it or person(it["worker"])) \
        and isinstance(it.get("children"), list) and all(isinstance(c, str) and c != "" for c in it["children"]) \
        and isinstance(it.get("criteria"), list) and all(
            isinstance(c, dict) and isinstance(c.get("id"), str) and c["id"] != "" and isinstance(c.get("statement"), str)
            and isinstance(c.get("gate"), str) and isinstance(c.get("links"), list)
            and varying_links(c["links"]) is not None and scoped_links_shaped(c)
            and ("not_applicable" not in c or is_declaration(c["not_applicable"]))
            for c in it["criteria"])


def refused_file(entry: dict) -> str:
    """A file its provider refused, for a person: the path, then the provider's own code and words, which nobody else knows."""
    said = ": ".join(word for word in (entry.get("code"), entry.get("detail")) if isinstance(word, str) and word)
    return f"{entry['path']} ({said})" if said else entry["path"]


def intents_of(root: pathlib.Path, site: dict, bindings: list[dict], listed: list, claims: dict,
               *, require_touches: bool, project_name: str | None = None) -> tuple[dict, dict, list, list, list]:
    answers = []
    authored = []
    for binding in sorted((b for b in bindings if "intent.index" in b["capabilities"]), key=lambda b: sort_key(b["name"])):
        sess = session(root, site, binding)
        try:
            body = ask(sess, "intent.index", {"binding": binding["name"], "files": claims[binding["name"]], "obligations": listed})
        finally:
            sess.close()
        items, rejected = body.get("intents"), body.get("rejected", [])
        amendments = body.get("amendments", [])
        if not isinstance(items, list) or not isinstance(rejected, list) or not isinstance(amendments, list) \
                or not all(isinstance(r, dict) and isinstance(r.get("path"), str) and r["path"] != "" for r in rejected) \
                or not all(intent_shape(it) and (not require_touches or "touches" in it)
                           and strings(it.get("touches", [])) and all(it.get("touches", [])) for it in items):
            raise Stop("bad-answer", f"binding {binding['name']}: the answer does not have the shape the contract gives")
        if rejected:
            raise Stop("intent-unreadable", ", ".join(map(refused_file, rejected)))
        answers += items
        authored.extend(amendments)
    known = {(o["binding"], o["name"]) for o in listed}
    for it in answers:
        ids = [c["id"] for c in it["criteria"]]
        if len(ids) != len(set(ids)):
            raise Stop("duplicate-criterion", it["name"])
    for it in answers:
        for c in it["criteria"]:
            for link in c["links"]:
                if (link["binding"], link["obligation"]) not in known:
                    raise Stop("unknown-link", f"{it['name']} criterion {c['id']}: {link['binding']}/{link['obligation']}")
    intents = {}
    scope_doubts: set = set()
    missing = []  # decision 0082 rule 2: the patterns that match no obligation of this project
    for it in answers:
        if it["name"] in intents:
            raise Stop("duplicate-intent", it["name"])
        criteria = {}
        for criterion in it["criteria"]:
            links = criterion["links"]
            scopes = criterion["scopes"] if "scopes" in criterion else None
            lost = criterion.get("unmatched", [])
            if lost and links:
                scope_doubts.add(UNMATCHED_DOUBT)
            if scopes is not None:
                # Decision 0048: only the judged project's scope earns credit, and every pattern in it must resolve.
                active = scopes.get(project_name) if project_name is not None else None
                if active is None:
                    scope_doubts.add(UNKNOWN_SCOPE_DOUBT)
                    links = []
                else:
                    lost = [pattern for pattern in active if not any(pattern in link["patterns"] for link in links)]
                    if lost:
                        scope_doubts.add(UNRESOLVED_SCOPE_DOUBT)
                    links = [link for link in links if set(link["patterns"]) & set(active)]
            missing += [{"intent": it["name"], "criterion": criterion["id"], "pattern": pattern} for pattern in lost]
            item = {"words": criterion["statement"], "gate": criterion["gate"],
                    "checked_by": canonical_sorted(link["obligation"] for link in links)}
            if scopes is not None:
                item["configuration"] = project_name if project_name is not None else ""
                item["scopes"] = {name: canonical_sorted(patterns) for name, patterns in scopes.items()}
            item.update({key: criterion[key] for key in ("condition", "limit_days") if key in criterion})
            if "not_applicable" in criterion:
                # It stands in the baseline, so it counts only once the owner has confirmed it (issue 249, decision 0099).
                item["not_applicable"] = canonical_sorted(criterion["not_applicable"])
            varying = varying_links(links)
            if varying:
                item["varying"] = varying
            criteria[criterion["id"]] = item
        intents[it["name"]] = {"owner": it["owner"]["id"], "worker": it.get("worker", {}).get("id", ""),
                               "children": canonical_sorted(it["children"]), "words": it["text"], "criteria": criteria}
    parent: dict = {}
    for name, it in intents.items():
        for child in it["children"]:
            if child in parent:
                raise Stop("two-parents", child)
            parent[child] = name
    for name in intents:
        seen, here = {name}, name
        while here in parent:
            here = parent[here]
            if here in seen:
                raise Stop("intent-cycle", name)
            seen.add(here)
    touches = {intent["name"]: intent.get("touches", []) for intent in answers}
    ordered = [doubt for doubt in (UNKNOWN_SCOPE_DOUBT, UNRESOLVED_SCOPE_DOUBT, UNMATCHED_DOUBT) if doubt in scope_doubts]
    return intents, touches, authored, ordered, canonical_set(missing)


# Step 8. Ledgers.

def ledger_state(root: pathlib.Path, rel: str) -> str:
    """'present', 'absent' (no file there and nothing in the way), or 'unreadable' (a folder that cannot be entered,
    a link to nothing at any step, or any other error). Only a clean absence may be read as no entries."""
    here = root
    for part in rel.split("/"):
        here = here / part
        try:
            os.stat(here)
        except FileNotFoundError:
            try:
                os.lstat(here)
            except FileNotFoundError:
                return "absent"  # this step is not there, and every step before it was entered
            except OSError:
                return "unreadable"
            return "unreadable"  # a link to nothing
        except OSError:
            return "unreadable"
    return "present"


def same_file(a: pathlib.Path, b: pathlib.Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def read_ledger(root: pathlib.Path, rel: str) -> dict:
    path = root / rel
    state = ledger_state(root, rel)
    if state == "unreadable":
        raise Stop("unreadable-file", f"{rel}: a link to nothing or a folder that cannot be entered on the way")
    if state == "absent":
        return {"entries": [], "torn": False, "absent": True}
    try:
        regular = path.is_file()
    except OSError:
        raise Stop("unreadable-file", rel) from None
    if not regular:
        raise Stop("corrupt-ledger", f"{rel} is not a file")
    try:
        return ledger.read(path)
    except ledger.Corrupt as err:
        raise Stop("corrupt-ledger", f"{rel}, line {err.at}") from None
    except OSError as err:
        raise Stop("unreadable-file", f"{rel}: {err}") from None


def entries_of(root: pathlib.Path, asked: dict) -> tuple[list, dict]:
    owner_rel = asked["owner_ledger"]
    owner = root / owner_rel
    if not reached_without_link(root, owner_rel):
        raise Stop("owner-ledger-link", owner_rel)
    state = ledger_state(root, owner_rel)
    if state == "unreadable":
        raise Stop("unreadable-file", f"{owner_rel}: a folder on its way cannot be entered")
    if state == "present" and not owner.is_file():
        raise Stop("owner-ledger-link", owner_rel)
    sources = [(owner_rel, True)] if state == "present" else []
    seen = [owner] if state == "present" else []
    # The same file as the owner's ledger, however its path is spelled (case, links, hard links), is not read again.
    for p in asked["ledgers"]:
        # A file already read, the owner's ledger included, however its path is spelt, is not read again.
        if ledger_state(root, p) == "present" and any(same_file(root / p, other) for other in seen):
            continue
        sources.append((p, False))
        if ledger_state(root, p) == "present":
            seen.append(root / p)
    entries, torn, absent = [], False, []
    for rel, is_owner in sources:
        read = read_ledger(root, rel)
        if read.get("absent") and not is_owner:
            absent.append(rel)  # the owner's ledger may well not exist yet; a ledger the site names should
        # Owner acts and delivery times come from the owner's ledger alone.
        entries += [e for e in read["entries"] if (e.get("kind") in ("act", "delivery")) == is_owner]
        torn = torn or read["torn"]
    return entries, {"entries": len(entries), "torn": torn}, absent


# Step 9. Policy.

def policy_of(policy: dict) -> dict:
    # A floor below 1 is handed over as 1: an intent with no hard gate is never delivered (decision 0018).
    return {"min_hard_gates": max(policy["min_hard_gates"], 1), "required": policy["required"], "trusted_writers": [],
            "floors": dict(policy["floors"]), "attestors": {}, "makes": [],
            **{key: policy[key] for key in ("varying", "max_deferred_days", "deferred_observation_source", "non_vacuity", "min_isolation", "min_shown") if key in policy}}


# Step 11. Coverage.

def coverage(intents: dict, floor: int, report: dict | None = None) -> dict:
    floor = max(floor, 1)
    parent = {c: p for p, it in intents.items() for c in it["children"]}

    def root_of(ident: str) -> str:
        while ident in parent:
            ident = parent[ident]
        return ident

    def below(ident: str) -> set:
        found, todo = set(), [ident]
        while todo:
            here = todo.pop()
            if here not in found and here in intents:
                found.add(here)
                todo.extend(intents[here]["children"])
        return found

    if report is None:
        own = {i: sum(c["gate"] not in ("soft", "deferred") for c in it["criteria"].values()) for i, it in intents.items()}
    else:
        subtree = {i: item["gates"]["hard"] for i, item in report["intents"].items()}
        own = {i: subtree[i] - sum(subtree.get(child, 0) for child in it["children"]) for i, it in intents.items()}
    out = {}
    for ident in intents:
        root = root_of(ident)
        out[ident] = {"own_hard": own[ident], "subtree_hard": sum(own[i] for i in below(ident)), "root": root,
                      "tree_hard": sum(own[i] for i in below(root)), "floor": floor}
        out[ident]["floor_met_only_over_tree"] = ident != root and out[ident]["subtree_hard"] < floor <= out[ident]["tree_hard"]
    thinnest = {}
    for ident in sorted(out, key=sort_key):
        best = thinnest.get(out[ident]["root"])
        if best is None or out[ident]["own_hard"] < out[best]["own_hard"]:
            thinnest[out[ident]["root"]] = ident
    return {"intents": out, "thinnest": thinnest}


def required_tree_has_undefined_child(required: list, intents: dict) -> bool:
    seen = set()
    todo = [name for name in required if name in intents]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        if name not in intents:
            return True
        todo.extend(intents[name]["children"])
    return False


AMENDMENT_DOUBT = "an authored amendment has no native status judgement"
UNKNOWN_SCOPE_DOUBT = "a scoped criterion declares no scope for this project"
UNRESOLVED_SCOPE_DOUBT = "a scoped check pattern matches no obligation in this project"
UNMATCHED_DOUBT = "a check pattern matches no obligation, though its criterion has a check"
CLOCK_DOUBT = "a deferred gate's clock has not started or cannot run"
RUNS_DOUBT = "runs that must agree are not complete"
CRITERIA_DOUBT = "a criterion declares what no status rule reads"
# Decision 0055 rules 1 and 2: the comparison with the reference the policy names, and a change of policy that counts.
REFERENCE_DOUBT = "the policy was not compared with the reference it names"
CHANGE_POLICY_DOUBT = "the policy differs from its reference and no change of policy counts"
# The reference line a policy names when it leaves `reference` out (protocol/policy.schema.json, issue 247).
DEFAULT_REFERENCE = "main"
VARYING_UNJUDGED = "varying sample results have no status judgement yet"
DEFERRED_UNJUDGED = "dated observations have no status judgement yet"
CRITERIA_UNJUDGED = "what criteria declare has no status judgement yet"
TORN_LEDGER_DOUBT = "a ledger ends in an entry cut short"
MISSING_LEDGER_DOUBT = "a ledger the site names does not exist"
# The schedule states in which a deferred gate can neither close nor become overdue (decision 0055, rule 5).
# `pending` (a recorded delivery, time left) and `overdue` (judged by the status rules) are not among them.
CLOCK_STATES = ("unrecorded", "clock_missing", "policy_blocked", "invalid_schedule")


def clock_unresolved(report: dict) -> bool:
    """A deferred gate in the report whose clock has not started or cannot run."""
    return any(isinstance(schedule, dict) and schedule.get("state") in CLOCK_STATES
               for intent in report.get("intents", {}).values() if isinstance(intent, dict)
               for schedule in (intent.get("deferred_schedule") or {}).values())


def declares_unread(criterion: dict, named: bool) -> bool:
    """Whether a criterion declares what no status rule reads: a schedule although its gate isn't deferred, or links that don't
    apply. The rules read one such declaration: the first link alone, on a criterion that the report names because nobody
    looked at code for it (decision 0099 rule 8)."""
    if criterion["gate"] != "deferred" and ("condition" in criterion or "limit_days" in criterion):
        return True
    return "not_applicable" in criterion and not (named and criterion["not_applicable"] == [LINKS[0]])


def any_unread(intents: dict, report: dict) -> bool:
    """Whether any criterion declares what no status rule reads, seen beside the report."""
    named = {name: intent.get("no_code_checked") or {} for name, intent in report.get("intents", {}).items() if isinstance(intent, dict)}
    return any(declares_unread(criterion, key in named.get(name, {})) for name, it in intents.items() for key, criterion in it["criteria"].items())


ACT_FIELDS = {"ticket", "kind", "target", "result", "lineage", "actor", "worker", "brief", "given", "fresh_context",
              "known_bad", "attempt", "transcript", "observed_at", "attestation", "amendment"}


def act_malformed(r) -> bool:
    """An act record a kernel grades `self` whatever it claims (kernel/src/acts.rs, `malformed`)."""
    if not isinstance(r, dict) or set(r) - ACT_FIELDS:
        return True
    string = lambda v: isinstance(v, str)  # noqa: E731
    obj = lambda v: isinstance(v, dict)  # noqa: E731
    integer = lambda v: type(v) is int  # noqa: E731

    def wrong(name, good) -> bool:
        return name in r and not good(r[name])

    def party(name) -> bool:
        return obj(r.get(name)) and string(r[name].get("id")) and string(r[name].get("session"))
    return (not party("actor") or not party("worker")
            or wrong("brief", obj)
            or wrong("given", lambda g: isinstance(g, list) and all(
                obj(x) and string(x.get("role")) and string(x.get("content")) for x in g))
            or wrong("fresh_context", lambda v: type(v) is bool)
            or wrong("transcript", string)
            or wrong("observed_at", lambda v: r.get("kind") == "close-deferred" and integer(v)
                     and 0 <= v <= 9_007_199_254_740_991)
            or wrong("known_bad", lambda b: obj(b) and all(string(b.get(k)) for k in ("wrong", "right", "supplied_by"))
                     and all(type(b.get(k)) is bool for k in ("rejected_wrong", "accepted_right")))
            or wrong("attestation", lambda a: obj(a) and string(a.get("key")) and string(a.get("mac"))
                     and isinstance(a.get("covers"), list) and all(string(c) for c in a["covers"]))
            or any(wrong(k, string) for k in ("ticket", "kind", "target", "result"))
            or ("started_by" in r["actor"] and not string(r["actor"]["started_by"]))
            or wrong("lineage", obj)
            or wrong("amendment", lambda d: r.get("kind") == "grant-amendment" and obj(d))
            or wrong("attempt", lambda a: obj(a) and integer(a.get("number")) and integer(a.get("prior"))))


def native_act_level(r) -> int:
    """An act's level as the status rules grade it in native status, as a place on LEVELS. Native status hands the
    rules no attestors (step 9), so nothing is vouched for and no act grades above `helper`: `helper` when the record
    is well formed and its actor and worker are distinct in both id and session, `self` otherwise. An empty id or
    session on either side names nobody to be distinct from (decision 0076)."""
    if act_malformed(r):
        return 0
    actor, worker = r["actor"], r["worker"]
    named = all((actor["id"], actor["session"], worker["id"], worker["session"]))
    return 1 if named and actor["id"] != worker["id"] and actor["session"] != worker["session"] else 0


def policy_doubts(asked: dict, comparison: dict | None, entries: list) -> list[str]:
    """Decision 0055 rules 1 and 2, at most one of the two (issue 247). Rule 1: the policy was compared with the line
    it names, a real comparison. Rule 2: a policy that differs from that reference needs an agreed change-policy act in
    the owner's ledger whose target is the identity of the change, graded at or above the reference policy's change-policy
    floor. A request that holds no reference policy does not say what that floor is, so no act counts (decision 0074).
    A later act that agrees to another change, or refuses this one, ends the approval at any level (decision 0084)."""
    named = asked["policy"].get("reference", DEFAULT_REFERENCE)
    if asked.get("reference_line") != named or comparison is None or comparison["comparison"] == "unavailable":
        return [REFERENCE_DOUBT]
    if comparison["comparison"] != "differs":
        return []
    # A policy in this form names no attestor, so an act's facts are declared, and a floor that asks for better is not reached.
    if "reference_policy" not in asked or asked["reference_policy"].get("change_policy_source", "declared") != "declared":
        return [CHANGE_POLICY_DOUBT]
    floor = LEVELS.index({**FLOOR_DEFAULTS, **asked["reference_policy"]["floors"]}["change-policy"])
    approved = False
    for act in (entry["body"] for entry in entries if entry["kind"] == "act"):
        if not isinstance(act, dict) or act.get("kind") != "change-policy":
            continue
        this_change = act.get("target") == comparison["change_identity"]
        if act.get("result") == "agreed":  # to this change once more takes nothing back
            approved = this_change and (approved or native_act_level(act) >= floor)
        elif act.get("result") == "refused" and this_change:
            approved = False
    return [] if approved else [CHANGE_POLICY_DOUBT]


def set_policy_doubts(doubts: list[str], found: list[str]) -> None:
    """Put rule 1's or rule 2's doubt in its place: after the doubts the report decides and the criteria doubt, before
    the amendment doubt and the ledger doubts."""
    doubts[:] = [doubt for doubt in doubts if doubt not in (REFERENCE_DOUBT, CHANGE_POLICY_DOUBT)]
    after = (AMENDMENT_DOUBT, TORN_LEDGER_DOUBT, MISSING_LEDGER_DOUBT)
    position = next((index for index, reason in enumerate(doubts) if reason in after), len(doubts))
    doubts[position:position] = found


def has_authored_amendments(proposals: list | None, entries: list) -> bool:
    return bool(proposals) or any(entry["kind"] == "act" and isinstance(entry["body"], dict)
                                  and entry["body"].get("kind") == "grant-amendment" and "amendment" in entry["body"]
                                  for entry in entries)


def doubts(out: dict, unread_amendments: bool, scope_doubts: list[str] = (), report_doubts: list[str] = ()) -> list[str]:
    """What keeps the report's passed or nothing-required from being the project's: each could hide a failure.
    `report_doubts` are the doubts read from the status report (the clock, the runs and the criteria), or their markers until it is."""
    found = []
    if out["policy_not_applied"]:
        found.append("policy no status rule applies")
    if required_tree_has_undefined_child(out["judged"]["policy"]["required"], out["judged"]["intents"]):
        found.append("a required intent has an undefined descendant")
    if out["not_checkable"]:
        found.append("obligations the provider could not make into checks")
    found.extend(scope_doubts)
    found.extend(report_doubts)
    if unread_amendments:
        found.append(AMENDMENT_DOUBT)
    return found


def ledger_doubts(note: dict, absent: list) -> list[str]:
    return [reason for present, reason in (
        (note["torn"], TORN_LEDGER_DOUBT),
        (absent, MISSING_LEDGER_DOUBT),
    ) if present]


def set_amendment_doubt(doubts: list[str], pending: bool) -> None:
    if AMENDMENT_DOUBT in doubts:
        if not pending:
            doubts.remove(AMENDMENT_DOUBT)
    elif pending:
        after = (TORN_LEDGER_DOUBT, MISSING_LEDGER_DOUBT)
        position = next((index for index, reason in enumerate(doubts) if reason in after), len(doubts))
        doubts.insert(position, AMENDMENT_DOUBT)


def reconcile_report(out: dict, report: dict) -> None:
    judged = out["judged"]
    out["coverage"] = coverage(judged["intents"], judged["policy"]["min_hard_gates"], report)
    doubts = out["project_doubts"]
    later = (REFERENCE_DOUBT, CHANGE_POLICY_DOUBT, AMENDMENT_DOUBT, TORN_LEDGER_DOUBT, MISSING_LEDGER_DOUBT)
    criteria = (CRITERIA_UNJUDGED, CRITERIA_DOUBT)
    # In the contract's order: the clock, the runs, then the criteria. Each is read from the report, so it is set afresh.
    for judged_there, marker, reason, holds, after in (
        (type(report["project"].get("deferred_unresolved")) is bool, DEFERRED_UNJUDGED, CLOCK_DOUBT, clock_unresolved(report),
         (VARYING_UNJUDGED, RUNS_DOUBT, *criteria, *later)),
        (type(report["project"].get("varying_unresolved")) is bool, VARYING_UNJUDGED, RUNS_DOUBT,
         report["project"].get("varying_unresolved") is True, (*criteria, *later)),
        (True, CRITERIA_UNJUDGED, CRITERIA_DOUBT, any_unread(judged["intents"], report), later),
    ):
        if not judged_there:
            continue
        if marker in doubts or reason in doubts:
            index = doubts.index(marker if marker in doubts else reason)
            doubts.pop(index)
        else:
            index = next((i for i, found in enumerate(doubts) if found in after), len(doubts))
        if holds:
            doubts.insert(index, reason)
    pending = report["project"].get("amendments_pending")
    if type(pending) is int and pending >= 0:
        set_amendment_doubt(doubts, pending > 0)


def headline(status: str, doubt: list) -> str:
    """The project's status as the command states it: the report's, except unknown where the report says passed or
    nothing-required while anything named in `doubts` is so: what was not applied or not read could fail it."""
    return "unknown" if doubt and status in ("passed", "nothing-required") else status


def run(asked, *, include_ledger_doubts: bool = True) -> dict:
    comparison = check_input(asked)
    root = pathlib.Path(asked["root"])
    site = asked["site"]
    if not reached_without_link(root, asked["project"]) or not is_file(root / asked["project"]):  # a link at any step, the last included
        raise Stop("bad-project", "the project file is not a regular file reached without a link")
    try:
        raw = (root / asked["project"]).read_bytes()
    except OSError as err:
        raise Stop("unreadable-file", f"{asked['project']}: {err}") from None
    project = read_project(raw)
    bindings = project["binding"]
    # Step 3.
    not_served = sorted(({"binding": b["name"], "capability": c} for b in bindings for c in set(b["capabilities"]) if c not in SERVED),
                        key=lambda x: (sort_key(x["binding"]), sort_key(x["capability"])))
    served = [b for b in bindings if set(b["capabilities"]) & set(SERVED)]
    for b in served:
        if b["provider"] not in site["providers"]:
            raise Stop("no-provider", b["provider"])
    # Step 4.
    claims = {b["name"]: claimed(root, b.get("match", [])) for b in served}
    for capability in (c for c in SERVED if c != SHARED):
        owners: dict = {}
        for b in served:
            if capability in b["capabilities"]:
                for f in claims[b["name"]]:
                    if f["path"] in owners:
                        raise Stop("overlapping-bindings", f"{f['path']} is claimed by {owners[f['path']]} and {b['name']} for {capability}")
                    owners[f["path"]] = b["name"]
    GRANTED.clear()
    definitions = definitions_of(root, site, bindings, claims)
    obligations, listed, unchecked, not_given = obligations_of(root, site, bindings, claims, project["tool"])
    intents, touches, authored, scope_doubts, missing = intents_of(
        root, site, bindings, listed, claims, require_touches=definitions is not None,
        project_name=project_name_of(project))
    entries, ledger_note, absent = entries_of(root, asked)
    policy = policy_of(asked["policy"])
    judged = {"kind": "status", "name": "this-project",
              "self": {"writer": site["writer"], "platform": f"{site['platform']['os']}/{site['platform']['arch']}"},
              "policy": policy, "obligations": obligations, "intents": intents,
              "steps": [{"do": {"append": {"kind": e["kind"], "body": e["body"]}}} for e in entries] + [NOTHING]}
    if authored:
        judged["amendments"] = authored
    if "as_of" in asked:
        judged["as_of"] = asked["as_of"]
    out = {"judged": judged, "coverage": coverage(intents, policy["min_hard_gates"]), "policy_source": asked["policy_source"],
           "ledger": ledger_note, "not_served": not_served, "not_checkable": canonical_sorted(item["name"] for item in unchecked),
           "not_checkable_why": unchecked, "not_matched": missing, "not_given": not_given,
           "trusted_base": canonical_set(GRANTED), "policy_not_applied": asked["policy"]["not_applied"]}
    if comparison is not None:
        out["policy_comparison"] = comparison
    criteria = [criterion for intent in intents.values() for criterion in intent["criteria"].values()]
    # Markers for the doubts the status report decides; reconcile_report puts the doubt, or nothing, in their place.
    markers = (
        (DEFERRED_UNJUDGED, any(item["gate"] == "deferred" for item in criteria)),
        (VARYING_UNJUDGED, any("varying" in item for item in criteria)),
        (CRITERIA_UNJUDGED, any(declares_unread(item, named=False) for item in criteria)),
    )
    out["project_doubts"] = doubts(out, has_authored_amendments(authored, entries), scope_doubts, [marker for marker, present in markers if present])
    set_policy_doubts(out["project_doubts"], policy_doubts(asked, comparison, entries))
    if include_ledger_doubts:
        out["project_doubts"].extend(ledger_doubts(ledger_note, absent))
    if definitions is not None:
        out["touch_collisions"] = touch_report(definitions, touches)
    return out


def emit(value: dict) -> None:
    """One JSON object, as UTF-8 bytes whatever the console's encoding (Windows' is not UTF-8), and a line feed."""
    sys.stdout.buffer.write(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def main() -> int:
    kernel = sys.argv[sys.argv.index("--kernel") + 1:] if "--kernel" in sys.argv else None
    try:
        raw = sys.stdin.buffer.read()
        body = raw[:-1] if raw.endswith(b"\n") else raw  # one JSON object, then at most one line feed, nothing else
        if not (body.startswith(b"{") and body.endswith(b"}")):
            raise ValueError("not one JSON object alone")
        asked = host.strict_load(body)
    except Exception:  # noqa: BLE001 - any input that is not strict JSON is bad input
        asked = None
    try:
        out = run(asked)
    except Stop as stop:
        emit({"refused": stop.reason, "detail": stop.detail})
        return 0
    if kernel:
        answer = subprocess.run(kernel + ["scenario"], input=json.dumps(out["judged"]).encode("utf-8"), capture_output=True, check=True)
        out["report"] = json.loads(answer.stdout)["results"][-1]
        reconcile_report(out, out["report"])
        out["project_status"] = headline(out["report"]["project"]["status"], out["project_doubts"])
    emit(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
