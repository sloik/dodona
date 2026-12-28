"""Judge a command that reports a project's status (decision 0034).

    python tools/run_status_cases.py --kernel KERNEL... [--jobs N] [--variants] [--schema-check] [--only] -- STATUS COMMAND...

Each case in conformance/project/cases.json is a small project, set up afresh in a directory of
its own, with providers that answer from a file of the case (conformance/project/fixture_provider.py)
and ledgers written by the reference encoder. The command under judgement and the reference,
tools/project_status.py, are each run on their own copy. A case matches when:

- a refusal is expected and the command refuses with that reason;
- otherwise the command does not refuse; what it judged, the coverage, the ledger note, the bindings
  it does not serve, the obligations nobody can check and the policy source equal the reference's;
  every request it sent its providers equals the reference's; its report is exactly what KERNEL's
  `scenario` command gives as the last result for what it judged; and the statuses the case names,
  written by hand from the status rules, are the report's.

The curated refusals and statuses are never taken from a kernel. KERNEL recomputes the report
from the reference's scenario, which must equal what the command says it judged.
An incomplete process or broken reference premise leaves the case unfinished. Only the many-star case
judges the absence of a reply by its own bound, and only with a successful short-name control.
A provider the case makes wait (`delay_ms`) answers a probe while it waits; one still answering after the command
returned was left running, which is a mismatch (issue 200). Records that differ from the reference's are printed.
With --schema-check, the command's actual answer also has to match the native status schema.
With --only the cases that a JSON list on standard input names are judged and no others, and the exit status
is never 0 (tools/run_kit.py says why).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import errno
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import canonical  # noqa: E402
import host  # noqa: E402
import run_kit  # noqa: E402
from project_status import checks_unsaid, reconcile_report  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
CASES = ROOT / "conformance" / "project" / "cases.json"
FIXTURE = ROOT / "conformance" / "project" / "fixture_provider.py"
REFERENCE = [sys.executable, str(ROOT / "tools" / "project_status.py")]
PROBE_WAIT = 2.0  # seconds a waiting provider is given to answer the probe, and an answering one to stop
COMMAND_TIMEOUT = 120  # seconds each command gets, the command under judgement, the reference and the scenario alike; past it the case is unfinished
MANY_STARS = "a pattern with many stars that matches nothing is answered at once"
LONG_NAME = "m/" + "a" * 45


class Skip(Exception):
    """A case this system cannot set up, such as one that needs a symbolic link. Never a match."""


class Unfinished(Exception):
    """The judge lacks a completed answer or a usable reference premise."""


class NoReply(Unfinished):
    """The command was silent through the fixture's reply bound, before the general safety limit."""


def text(value) -> str:
    """A value as `same` compares it, so that two that differ are printed as they differ (issue 200)."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def same(a, b) -> bool:
    """Equal as JSON text, so that 0 and false, or 1 and 1.0, are not taken for each other."""
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


REFERENCE_FIELDS = {"judged": dict, "coverage": dict, "ledger": dict, "not_served": list, "not_checkable": list,
                    "not_checkable_why": list, "not_matched": list, "not_given": list, "trusted_base": list, "policy_not_applied": list, "policy_source": str,
                    "project_doubts": list}
COMPARED = (*REFERENCE_FIELDS, "touch_collisions", "policy_comparison")
OUT_KEYS = set(REFERENCE_FIELDS) | {"report", "project_status"}
# What a case may expect of a report and of a refusal. A field of AS_GIVEN is compared as it stands in the answer.
AS_GIVEN = ("not_served", "not_checkable", "not_checkable_why", "not_matched", "not_given", "trusted_base", "ledger", "policy_not_applied", "project_doubts",
            "touch_collisions", "policy_comparison")
# `beside_the_key` gives for a check all that `judged` holds of it but its preimage: the names that its key has only digests of (decision 0100).
EXPECTED_OF_A_REPORT = frozenset({"status", "project_status", "coverage", "beside_the_key", *AS_GIVEN})
# The run judge shares the report fields. Only a status case can put a bound on the reply, or say which files a binding claims.
EXPECTED_OF_STATUS = EXPECTED_OF_A_REPORT | {"answer_within_seconds", "claimed"}
# `names` says which field nobody knows and where it stands, in words that the refusal's detail has to hold (decision 0103).
EXPECTED_OF_A_REFUSAL = frozenset({"refused", "names", "provider_messages"})
PARTS = {"status": frozenset({"obligations", "intents", "project"})}  # the expectations that have named parts


def output_keys(value: dict) -> set[str]:
    return OUT_KEYS | (value.keys() & {"touch_collisions", "policy_comparison"})


def ledger_bytes(entries: list[dict]) -> bytes:
    out, previous = b"", None
    for e in entries:
        entry = {"previous": previous, "kind": e["kind"], "body": e["body"]}
        raw = canonical.encode(entry).encode("utf-8")
        out += b"dodona1 %d %s " % (len(raw), hashlib.sha256(raw).hexdigest().encode("ascii")) + raw + b"\n"
        previous = canonical.identity(entry)
    return out


# Beside the checks' preimages, each under its name, stand all intents and all checks of the reference's view. A name is a text.
ALL_INTENTS, ALL_CHECKS = ("intents",), ("checks",)


def fill(value, preimages: dict):
    """Placeholders in a case's ledger entries: `$preimage:NAME` and `$key:NAME` stand for the obligation's
    preimage as things stand, and its identity; `$baseline:ID` for the intent's baseline as the status rules
    define it. An object holding only `$identity` hashes its recursively filled value.
    Inputs come from the reference's view of the project."""
    if isinstance(value, str) and value.startswith("$preimage:"):
        return preimages.get(value[len("$preimage:"):], {})
    if isinstance(value, str) and value.startswith("$key:"):
        return canonical.identity(preimages.get(value[len("$key:"):], {}))
    if isinstance(value, str) and value.startswith("$baseline:"):
        it = preimages.get(ALL_INTENTS, {}).get(value[len("$baseline:"):], {})
        kept = ("varying", "condition", "limit_days", "configuration", "scopes", "not_applicable")
        names = [name for v in it.get("criteria", {}).values() for name in v["checked_by"]]
        return canonical.identity({"owner": it.get("owner"), "words": it.get("words", ""), "children": canonical.sort_set(it.get("children", [])),
                                   **checks_unsaid(names, preimages.get(ALL_CHECKS, {})),
                                   "criteria": {c: {"words": v.get("words", ""), "gate": v["gate"], "checked_by": canonical.sort_set(v["checked_by"]),
                                                    **{key: v[key] for key in kept if key in v}}
                                                for c, v in it.get("criteria", {}).items()}})
    if isinstance(value, dict):
        if set(value) == {"$identity"}:
            return canonical.identity(fill(value["$identity"], preimages))
        return {k: fill(v, preimages) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, preimages) for v in value]
    return value


def make_link(target: pathlib.Path, link: pathlib.Path, *, symbolic: bool = True) -> None:
    kind = "a symbolic" if symbolic else "a hard"
    try:
        (os.symlink if symbolic else os.link)(target, link)
    except NotImplementedError:
        raise Skip(f"this system cannot make {kind} link") from None
    except OSError as err:
        unsupported = (errno.ENOSYS, getattr(errno, "ENOTSUP", -1), getattr(errno, "EOPNOTSUPP", -1))
        if isinstance(err, PermissionError) or err.errno in unsupported or getattr(err, "winerror", None) in (1, 50, 1314):
            raise Skip(f"this system cannot make {kind} link") from err
        raise


def set_up(case: dict, site: dict, where: pathlib.Path, preimages: dict) -> tuple[bytes, pathlib.Path, pathlib.Path]:
    """The project of a case in where/root, the providers' answer files and records in where/aux; returns the input."""
    root, aux = where / "root", where / "aux"
    root.mkdir(parents=True)
    aux.mkdir()
    for rel, text in case["files"].items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
    for rel, target in case.get("links", {}).items():
        make_link(root / target, root / rel)
    providers = {}
    for name, p in case["providers"].items():
        answers, record = aux / f"{name}.answers.json", aux / f"{name}.record.jsonl"
        answers.write_text(json.dumps(p["answers"], ensure_ascii=False), encoding="utf-8")
        providers[name] = {"command": [sys.executable, str(FIXTURE), str(answers), str(record)], "code": p["code"]}
    owner = case.get("owner_ledger")
    if owner is not None:
        (root / "records").mkdir(exist_ok=True)
        if "raw" in owner:
            data = owner["raw"].encode("utf-8")
        else:
            data = ledger_bytes(fill(owner["entries"], preimages)) + owner.get("torn_tail", "").encode("utf-8")
            if "edit" in owner:  # an entry changed after it was written: its checksum no longer matches
                data = data.replace(owner["edit"][0].encode("utf-8"), owner["edit"][1].encode("utf-8"), 1)
            if owner.get("strip_last_newline"):
                data = data[:-1]
        if owner.get("folder_link"):
            (root / "records").rmdir()
            (root / "records-real").mkdir()
            (root / "records-real" / "owner.ledger").write_bytes(data)
            make_link(root / "records-real", root / "records")
        elif owner.get("link"):
            (root / "records" / "elsewhere.ledger").write_bytes(data)
            make_link(root / "records" / "elsewhere.ledger", root / "records" / "owner.ledger")
        else:
            (root / "records" / "owner.ledger").write_bytes(data)
    ledgers = []
    for item in case["ledgers"]:
        ledgers.append(item["path"])
        if item.get("absent"):
            continue
        if any(item["path"].startswith(rel + "/") for rel in case.get("outside_links", {})):
            continue  # written in the outside folder the link leads to
        path = root / item["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        if item.get("dangling"):
            make_link(root / "l" / "nothing-here.ledger", path)
            continue
        if item.get("hardlink_to_owner"):
            make_link(root / "records" / "owner.ledger", path, symbolic=False)
            continue
        if item.get("link_to"):
            (root / item["link_to"]).write_bytes(ledger_bytes(fill(item["entries"], preimages)))
            make_link(root / item["link_to"], path)
            continue
        if item.get("link_to_owner"):
            make_link(root / "records" / "owner.ledger", path)
            continue
        if "raw_entries" in item:  # entries the reference encoder writes whole, chained, whatever they hold
            data = ledger_bytes(item["raw_entries"])
        else:
            data = item["raw"].encode("utf-8") if "raw" in item else ledger_bytes(fill(item["entries"], preimages))
        path.write_bytes(data + item.get("torn_tail", "").encode("utf-8"))
    if "raw_input" in case:
        return case["raw_input"].encode("utf-8"), root, aux
    asked = {"root": str(root), "project": "dodona.toml", "site": copy.deepcopy(dict(site, providers=providers, **case.get("site_edit", {}))),
             "policy": copy.deepcopy(case["policy"]),
             "policy_source": "policy: as the judge gives it", "ledgers": ledgers, "owner_ledger": "records/owner.ledger"}
    # Decision 0055 rule 1: the site names the line it read the reference policy from, beside that policy's
    # identity. By default the case's own policy is the reference, read from the line `main`, so the comparison is
    # `same` and only a case built to test the reference sees its doubts; such a case edits or deletes either, or
    # states a `reference_policy`, which the request then holds beside its identity (decision 0074).
    asked["reference_line"] = "main"
    if "reference_policy" in case:
        asked["reference_policy"] = copy.deepcopy(case["reference_policy"])
    try:
        asked["reference_policy_identity"] = canonical.identity(case.get("reference_policy", case["policy"]))
    except (TypeError, ValueError):
        pass  # a policy that is no JSON value a request can carry is refused before any comparison
    for path, value in case.get("input_edit", []):
        here = asked
        for key in path[:-1]:
            here = here[key]
        if value == "$delete":
            del here[path[-1]]
        else:
            here[path[-1]] = value
    for rel, spec in case.get("outside_links", {}).items():
        # A link from inside the root to a folder outside it (in aux), which may be locked or missing.
        target = aux / ("outside-" + rel.replace("/", "-"))
        if not spec.get("missing"):
            target.mkdir()
            for item in case["ledgers"]:
                if item["path"].startswith(rel + "/") and "entries" in item:
                    (target / item["path"][len(rel) + 1:]).write_bytes(ledger_bytes(fill(item["entries"], preimages)))
        make_link(target, root / rel)
        if "mode" in spec:
            if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
                raise Skip("this system cannot make a folder its own user cannot enter")
            os.chmod(target, spec["mode"])
    for rel, mode in case.get("unreadable_mode", {}).items():
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            raise Skip("this system cannot make a file or folder its own user cannot read")
        os.chmod(root / rel, mode)
    for rel in case.get("unreadable", []):
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            raise Skip("this system cannot make a folder or file its own user cannot read")
        os.chmod(root / rel, 0)
    return json.dumps(asked, ensure_ascii=False).encode("utf-8") + case.get("stdin_suffix", "").encode("utf-8"), root, aux


def requests(aux: pathlib.Path) -> dict:
    """What each provider was asked, without the parts a host chooses for itself (ids, echo, limits). A provider
    started at all has a record, empty if it was sent nothing."""
    seen = {}
    for record in sorted(aux.glob("*.record.jsonl")):
        lines = [json.loads(l) for l in record.read_text(encoding="utf-8").splitlines() if l.strip()]
        # hello as sent, but for its echo, which a host chooses: its protocol and limits are compared.
        # A run.result names its check by the id of the start request, which a host chooses: left out.
        seen[record.name] = [{"type": m.get("type"), "capability": m.get("capability"),
                              "body": ({k: v for k, v in m["body"].items() if k != "check"} if isinstance(m.get("body"), dict) else m.get("body")),
                              "protocol": m.get("protocol"), "limits": m.get("limits"), "deadline_ms": m.get("deadline_ms")} for m in lines]
    return seen


def answer(command: list[str], stdin: bytes, role: str, *, cwd: pathlib.Path | None = None,
           env: dict | None = None, timeout: float | None = None) -> dict:
    started = time.monotonic()
    try:
        done = subprocess.run(command, input=stdin, capture_output=True, timeout=COMMAND_TIMEOUT if timeout is None else timeout, cwd=cwd, env=env)
    except OSError as err:
        raise Unfinished(f"{role} could not start: {err}") from err
    except subprocess.TimeoutExpired as err:
        if (role == "status command" and timeout is not None and err.timeout == timeout
                and timeout <= time.monotonic() - started < COMMAND_TIMEOUT and not err.output and not err.stderr):
            raise NoReply(f"{role} gave no reply within {timeout} seconds") from err
        raise Unfinished(f"{role} timed out") from err
    if done.returncode != 0:
        detail = done.stderr.decode("utf-8", "replace")[-300:]
        raise Unfinished(f"{role} exited with {done.returncode}: {detail}")
    try:
        # A report carries ledger entries up to 64 levels deep, so it can nest deeper.
        result = host.strict_load(done.stdout.rstrip(b"\n"), limit=None)
    except (host.Refused, RecursionError) as err:
        raise Unfinished(f"{role} gave invalid JSON: {err}") from err
    if not isinstance(result, dict):
        raise Unfinished(f"{role} gave no JSON object")
    return result


def left_running(case: dict, aux: pathlib.Path) -> list[str]:
    """The providers of the case that were still waiting when the command returned (issue 200). Only a provider given a
    `delay_ms` waits, and while it waits it answers RECORD.probe with RECORD.alive-PID (fixture_provider.wait): the
    probe is made for each such provider and looked at for up to PROBE_WAIT seconds, then RECORD.stop ends whatever
    answered. A provider that was ended cannot answer; this judge signals no process."""
    waiting = [name for name, p in case["providers"].items() if isinstance(p.get("answers"), dict) and p["answers"].get("delay_ms")]
    if not waiting:
        return []
    records = {name: aux / f"{name}.record.jsonl" for name in waiting}
    for record in records.values():
        (record.parent / (record.name + ".probe")).touch()
    alive = {}
    until = time.monotonic() + PROBE_WAIT
    while True:
        alive = {name: sorted(record.parent.glob(record.name + ".alive-*")) for name, record in records.items()}
        if all(alive.values()) or time.monotonic() >= until:
            break
        time.sleep(0.05)
    for record in records.values():
        (record.parent / (record.name + ".stop")).touch()
    found = [name for name in waiting if alive[name]]
    stopped_by = time.monotonic() + PROBE_WAIT
    for name in found:
        for marker in alive[name]:
            stopped = marker.parent / marker.name.replace(".alive-", ".stopped-")
            while not stopped.exists() and time.monotonic() < stopped_by:
                time.sleep(0.05)
    return found


REMOVAL_WAIT = 15.0  # seconds the judge keeps trying to remove a case's folder


def remove_fixture(fixture, wait: float = REMOVAL_WAIT, pause: float = 0.1) -> None:
    """Remove a case's temporary folder. A provider the judge has just told to stop (`left_running`) says it stopped a
    moment before its process is gone, and on Windows a folder a process still stands in cannot be removed: removal is
    tried again for `wait` seconds. A folder that still cannot be removed then is an error, never passed over."""
    until = time.monotonic() + wait
    while True:
        try:
            fixture.cleanup()
            return
        except OSError:
            if time.monotonic() >= until:
                raise
            time.sleep(pause)


def run(command: list[str], case: dict, site: dict, preimages: dict, role: str,
        survivors: list | None = None, *, timeout: float | None = None) -> tuple[dict, dict]:
    """The command's answer to the case and what it asked each provider; with `survivors`, the providers it left
    running are added to that list."""
    fixture = tempfile.TemporaryDirectory()
    try:
        where = pathlib.Path(fixture.name)
        root, aux = where / "root", where / "aux"
        try:
            stdin, root, aux = set_up(case, site, where, preimages)
            cwd = None
            if case.get("started_in_root"):  # so that a root read as "wherever the command was started" finds the project
                command = [str(pathlib.Path(arg).resolve()) if pathlib.Path(arg).is_file() else arg for arg in command]
                cwd = root
            env = dict(os.environ, PWD=str(root)) if cwd else None  # so a command that reads $PWD finds the project too
            try:
                got = answer(command, stdin, role, cwd=cwd, env=env, timeout=timeout)
                asked = requests(aux)
            except NoReply as err:
                # Matching comes before the first provider. A wait for a provider proves nothing about matching.
                if any(aux.glob("*.record.jsonl")):
                    raise Unfinished(f"{role} timed out after starting a provider") from err
                raise
            finally:
                running = left_running(case, aux)
            if survivors is not None:
                survivors.extend(running)
            return got, asked
        finally:
            closed = [root / rel for rel in list(case.get("unreadable", [])) + list(case.get("unreadable_mode", {}))]
            closed.extend(aux / ("outside-" + rel.replace("/", "-")) for rel, spec in case.get("outside_links", {}).items()
                          if "mode" in spec and not spec.get("missing"))
            for path in closed:
                try:
                    os.chmod(path, 0o755)  # so the fixture can be removed, including after partial setup
                except FileNotFoundError:
                    pass
    finally:
        remove_fixture(fixture)


def refusal(answer: dict) -> bool:
    return set(answer) == {"refused", "detail"} and isinstance(answer["refused"], str) and isinstance(answer["detail"], str)


def reference_status(case: dict, site: dict, preimages: dict, *, timeout: float | None = None) -> tuple[dict, dict]:
    survivors = []
    ref, asked = run(REFERENCE, case, site, preimages, "reference status", survivors, timeout=timeout)
    if survivors:
        raise Unfinished(f"the reference left a provider running: {', '.join(survivors)}")
    if "refused" in ref:
        if not refusal(ref):
            raise Unfinished("the reference gave a malformed refusal")
        return ref, asked
    keys = output_keys(ref) - {"report", "project_status"}
    if set(ref) != keys or not isinstance(ref.get("touch_collisions", {}), dict) or any(
        not isinstance(ref[key], kind) for key, kind in REFERENCE_FIELDS.items()
    ):
        raise Unfinished("the reference gave no complete status premise")
    view = ref["judged"]
    if not (view.get("kind") == "status" and view.get("name") == "this-project"
            and all(isinstance(view.get(key), dict) for key in ("self", "policy", "obligations", "intents"))
            and isinstance(view.get("steps"), list) and view["steps"] and all(isinstance(step, dict) for step in view["steps"])):
        raise Unfinished("the reference gave no scenario to judge")
    return ref, asked


def _preimages(case: dict, site: dict) -> dict:
    bare = dict(case, ledgers=[], owner_ledger=None, input_edit=[], unreadable=[], unreadable_mode={})
    ref, _ = reference_status(bare, site, {})
    if "refused" in ref:
        return {}  # a fixture can be refused before it gets to any of its ledger contents
    view = ref["judged"]
    return {**{n: o["preimage"] for n, o in view["obligations"].items()}, ALL_INTENTS: view["intents"], ALL_CHECKS: view["obligations"]}


def scenario_report(kernel: list[str], view: dict, *, timeout: float | None = None) -> dict:
    got = answer(kernel + ["scenario"], json.dumps(view).encode("utf-8"), "independent scenario", timeout=timeout)
    results = got.get("results")
    if (set(got) != {"results"} or not isinstance(results, list) or len(results) != len(view["steps"])
            or any(not isinstance(item, dict) for item in results)):
        raise Unfinished("the independent scenario gave no complete set of results")
    report = results[-1]
    if not (set(report) == {"obligations", "intents", "project", "rejected"}
            and isinstance(report["project"], dict) and isinstance(report["project"].get("status"), str)
            and type(report["rejected"]) is int):
        raise Unfinished("the independent scenario gave no final status report")
    for field in ("obligations", "intents"):
        group = report[field]
        if not (isinstance(group, dict) and all(isinstance(item, dict) and isinstance(item.get("status"), str)
                                               for item in group.values())):
            raise Unfinished(f"the independent scenario gave no usable {field} report")
    return report


def not_compared(expect: dict, of_a_report=EXPECTED_OF_STATUS, of_a_refusal=EXPECTED_OF_A_REFUSAL, parts=PARTS) -> list[str]:
    """What a case expects and its judge does not compare. The case would pass whatever a command does about it."""
    known = of_a_refusal if "refused" in expect else of_a_report
    return sorted(expect.keys() - known) + [f"{field}.{part}" for field in sorted(parts.keys() & expect.keys()) for part in sorted(expect[field].keys() - parts[field])]


def refused_otherwise(expect: dict, got: dict, asked: dict) -> list[str]:
    """What is wrong with a refusal, going by the fixture alone."""
    if not refusal(got) or got["refused"] != expect["refused"]:
        return [f"expected exactly refused {expect['refused']} with a detail, got {json.dumps(got)[:200]}"]
    if expect.get("names", "") not in got["detail"]:
        return [f"the refusal does not say that {expect['names']}: {got['detail'][:300]}"]
    if "provider_messages" in expect:
        messages = {record.removesuffix(".record.jsonl"): [[message["type"], message["capability"]] for message in sent] for record, sent in asked.items()}
        if not same(messages, expect["provider_messages"]):
            return [f"the providers were sent other messages than the fixture says: {messages}"]
    return []


def expected_differences(out: dict, report: dict, headline: str, expect: dict, *, timeout: int | None = None) -> list[str]:
    problems = []
    if "answer_within_seconds" in expect and not same(expect["answer_within_seconds"], timeout):
        problems.append(f"answer_within_seconds: expected {expect['answer_within_seconds']}, used {timeout}")
    status = expect.get("status", {})
    for group in ("obligations", "intents"):
        for name, want in status.get(group, {}).items():
            current = report[group].get(name, {})
            observed = current if isinstance(want, dict) else current.get("status")
            if not same(observed, want):
                problems.append(f"{group} {name}: expected {want}, got {observed}")
    if "project" in status and report["project"]["status"] != status["project"]:
        problems.append(f"project: expected {status['project']}, got {report['project']}")
    if "project_status" in expect and headline != expect["project_status"]:
        problems.append(f"project_status: expected {expect['project_status']}, got {headline}")
    for field in AS_GIVEN:
        if field in expect and not same(out.get(field), expect[field]):
            problems.append(f"{field}: expected {expect[field]}, got {out.get(field)}")
    for name, want in expect.get("coverage", {}).items():
        if not same(out["coverage"]["intents"].get(name), want):
            problems.append(f"coverage {name}: expected {want}")
    for name, want in expect.get("beside_the_key", {}).items():
        told = out["judged"]["obligations"].get(name)
        beside = None if told is None else {field: value for field, value in told.items() if field != "preimage"}
        if not same(beside, want):
            problems.append(f"beside the key of {name}: expected {want}, got {beside}")
    return problems


def claimed_otherwise(expect: dict, asked: dict) -> list[str]:
    """Where a provider was asked about other files than the case says. The command's requests are compared with the reference's,
    so without this nobody would notice a pattern that both read wrongly."""
    lists: dict = {}
    for message in (message for sent in asked.values() for message in sent if message["type"] == "request" and "files" in (message["body"] or {})):
        lists.setdefault(message["body"].get("binding"), []).append([file["path"] for file in message["body"]["files"]])
    return [f"claimed by {name}: expected {want}, its provider was asked about {lists.get(name, 'nothing')}" for name, want in expect.get("claimed", {}).items()
            if name not in lists or not all(same(paths, want) for paths in lists[name])]


def answer_bound(case: dict) -> int | None:
    expect = case["expect"]
    if case["name"] != MANY_STARS:
        if "answer_within_seconds" in expect:
            raise Unfinished("only the many-star case judges a missing reply")
        return None
    limit = expect.get("answer_within_seconds")
    if type(limit) is not int or not 0 < limit < COMMAND_TIMEOUT:
        raise Unfinished("the many-star case needs a reply bound below the safety limit")
    files = case["files"]
    pattern = 'match = ["m/' + "*a" * 13 + '*b"]'
    if ("refused" in expect or "status" not in expect or LONG_NAME not in files or "m/a" in files
            or pattern not in files.get("dodona.toml", "").splitlines()):
        raise Unfinished("the many-star case needs its pattern, a long name, room for a short control and an expected report")
    return limit


def judge(case: dict, site: dict, command: list[str], kernel: list[str], generated: bool = False,
          schema_validator=None) -> list[str]:
    if unknown := not_compared(case["expect"]):
        raise Unfinished(f"the case expects what this judge does not compare: {', '.join(unknown)}")
    # The current preimages, for ledgers that hold results under the current key: from the reference.
    needs_preimages = "$" in json.dumps(case["ledgers"]) + json.dumps(case.get("owner_ledger"))
    preimages = _preimages(case, site) if needs_preimages else {}
    survivors = []
    limit = None if generated else answer_bound(case)
    missed = None
    try:
        got, asked = run(command, case, site, preimages, "status command", survivors, timeout=limit)
    except NoReply as err:
        if limit is None:
            raise
        # Neither name matches. The same command on the short name must give the entire answer and
        # provider trace for the original long name, which the reference and scenario still judge below.
        files = dict(case["files"])
        files["m/a"] = files.pop(LONG_NAME)
        missed = str(err)
        got, asked = run(command, dict(case, files=files), site, preimages, "short-name control", survivors, timeout=limit)
    ref, ref_asked = reference_status(case, site, preimages, timeout=limit)
    expect = ({"refused": ref["refused"]} if "refused" in ref else {}) if generated else case["expect"]
    if "refused" in expect:
        if wrong_reference := refused_otherwise(expect, ref, ref_asked):
            raise Unfinished(f"the reference did not refuse as the fixture says: {'; '.join(wrong_reference)}")
    elif "refused" in ref:
        raise Unfinished(f"the reference refused {ref['refused']} where the fixture expects a report")
    elif needs_preimages and not preimages:
        raise Unfinished("the reference refused to read the fixture's preimages")

    problems = []
    if survivors:
        problems.append(f"a provider was still running after the command returned: {', '.join(survivors)}")
    if schema_validator is not None and not schema_validator.is_valid(got):
        problems.append("the status answer does not match protocol/project-status.schema.json")
    deadline = dict(site, **case.get("site_edit", {})).get("deadline_ms")
    for path, value in case.get("input_edit", []):
        if path == ["site", "deadline_ms"]:
            deadline = value
    if type(deadline) is int:
        # Judged against the input, not the reference: hello and every request carry the deadline exactly as given.
        sent = [m for record in asked.values() for m in record if m["type"] in ("hello", "request")]
        late = [m for m in sent if (m["limits"] or {}).get("deadline_ms", m["deadline_ms"]) != deadline]
        if late:
            problems.append(f"a provider was sent a deadline other than the {deadline} ms given")
    if "refused" in expect:
        problems += refused_otherwise(expect, got, asked)
        # Nothing after the broken rule is done: the providers started, and what each was asked, are the reference's.
        if not same(asked, ref_asked):
            problems.append(f"refused at {expect['refused']}, but the providers started or asked differ from the reference's: "
                            f"the command's {text(asked)}, the reference's {text(ref_asked)}")
        return problems

    # Use the known input even if the command's `judged` is itself wrong.
    own = scenario_report(kernel, ref["judged"])
    reconcile_report(ref, own)
    status = own["project"]["status"]
    headline = "unknown" if ref["project_doubts"] and status in ("passed", "nothing-required") else status
    wrong_premises = expected_differences(ref, own, headline, expect, timeout=limit) + claimed_otherwise(expect, ref_asked)
    if wrong_premises:
        raise Unfinished("the reference and independent scenario disagree with the fixture: " + "; ".join(wrong_premises))
    if "refused" in got:
        if missed:
            raise Unfinished("the short-name control refused the project")
        return problems + [f"refused {got['refused']} ({got.get('detail')}), expected a report"]
    keys = output_keys(ref)
    if set(got) != keys:
        problems.append(f"the answer holds {sorted(set(got) ^ keys)} where it should not or does not")
    for field in COMPARED:
        if not same(got.get(field), ref.get(field)):
            problems.append(f"{field} differs from the reference")
    if not same(asked, ref_asked):
        problems.append(f"the requests sent to the providers differ from the reference's: the command's {text(asked)}, "
                        f"the reference's {text(ref_asked)}")
    if not same(got.get("report"), own):
        problems.append("the report is not what the scenario command gives for what was judged")
    if got.get("project_status") != headline:
        problems.append("project_status is not the report's status as its doubts allow")
    if missed:
        if problems:
            raise Unfinished("the short-name control failed: " + "; ".join(problems))
        return [missed + " on the long name, but answered the short-name control correctly"]
    return problems


def wrong_values(value) -> list:
    """Values of another kind than `value`: null, and one of each other JSON type."""
    out = [None]
    for other in (True, 7, "x", [], {}):
        if type(other) is not type(value) and not (isinstance(value, bool) and isinstance(other, bool)):
            out.append(other)
    return out


def leaf_paths(value, path=()):
    """Every path into a JSON value, objects and lists included."""
    yield path
    if isinstance(value, dict):
        for k, v in value.items():
            yield from leaf_paths(v, path + (k,))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from leaf_paths(v, path + (i,))


def changed(value, path, new, delete=False):
    value = copy.deepcopy(value)
    here = value
    for key in path[:-1]:
        here = here[key]
    if delete:
        del here[path[-1]]
    else:
        here[path[-1]] = new
    return value


def variants(spec: dict) -> list[dict]:
    """Cases made from the reported cases by taking each field of each provider's answer, and of the policy, away or
    giving it a value of another kind. The answer each must get is the reference's, never a kernel's."""
    out = []
    bases = [c for c in spec["cases"] if c["name"] in VARIANT_BASES]
    for base in bases:
        for provider, entry in base["providers"].items():
            answers = entry["answers"]
            for path in leaf_paths(answers):
                if not path or path[0] == "wrong_echo":
                    continue
                here = answers
                for key in path:
                    here = here[key]
                options = [("deleted", None, True)] + [(f"set to {json.dumps(v)}", v, False) for v in wrong_values(here)]
                for label, new, delete in options:
                    case = copy.deepcopy(base)
                    case["providers"][provider]["answers"] = changed(answers, path, new, delete)
                    case["name"] = f"{base['name']} / {provider} {'.'.join(map(str, path))} {label}"
                    out.append(case)
        for path in leaf_paths(base["policy"]):
            if not path:
                continue
            here = base["policy"]
            for key in path:
                here = here[key]
            for label, new, delete in [("deleted", None, True)] + [(f"set to {json.dumps(v)}", v, False) for v in wrong_values(here)]:
                case = copy.deepcopy(base)
                case["policy"] = changed(base["policy"], path, new, delete)
                case["name"] = f"{base['name']} / policy {'.'.join(map(str, path))} {label}"
                out.append(case)
        # The input's own fields, taken away or of another kind.
        with tempfile.TemporaryDirectory() as tmp:
            sample = json.loads(set_up(base, spec["site"], pathlib.Path(tmp), {})[0])
        sample.pop("policy")  # its fields are varied above
        for path in leaf_paths(sample):
            if not path or path == ("root",):
                continue
            here = sample
            for key in path:
                here = here[key]
            for label, new in [("deleted", "$delete")] + [(f"set to {json.dumps(v)}", v) for v in wrong_values(here)]:
                case = copy.deepcopy(base)
                case["input_edit"] = case.get("input_edit", []) + [[list(path), new]]
                case["name"] = f"{base['name']} / input {'.'.join(map(str, path))} {label}"
                out.append(case)
        # The project file, one line at a time, written each way the subset might be read differently.
        lines = base["files"]["dodona.toml"].split("\n")
        edits = [("a tab for a space", lambda l: l.replace(" ", "\t", 1)), ("spaces around the line", lambda l: " " + l + " "),
                 ("no spaces around =", lambda l: l.replace(" = ", "=", 1)), ("two spaces after =", lambda l: l.replace(" = ", " =  ", 1)),
                 ("a carriage return at the end", lambda l: l + "\r"), ("DEL inside", lambda l: l.replace('"', '"\x7f', 1)),
                 ("a comment without a space", lambda l: l + "# note"), ("a comment after a space", lambda l: l + " # note"),
                 ("a trailing comma in a list", lambda l: l.replace('"]', '",]', 1)), ("no space after a comma", lambda l: l.replace('", "', '","')),
                 ("spaces inside the brackets", lambda l: l.replace('["', '[ "', 1).replace('"]', '" ]', 1)),
                 ("a digit in the key", lambda l: l.replace(" = ", "2 = ", 1)), ("the line twice", lambda l: l + "\n" + l)]
        for i, line in enumerate(lines):
            for label, edit in edits:
                new = edit(line)
                if new == line:
                    continue
                case = copy.deepcopy(base)
                case["files"]["dodona.toml"] = "\n".join(lines[:i] + [new] + lines[i + 1:])
                case["name"] = f"{base['name']} / project line {i + 1} {label}"
                out.append(case)
    # A reference policy, whole and by its fields, always under the identity it then has: its shape and floor decide.
    base, = [c for c in spec["cases"] if c["name"] == REFERENCE_BASE]
    policy = base["reference_policy"]
    for path in leaf_paths(policy):
        here = policy
        for key in path:
            here = here[key]
        options = [(f"set to {json.dumps(v)}", changed(policy, path, v) if path else v) for v in wrong_values(here)]
        if path:
            options.append(("deleted", changed(policy, path, None, True)))
        for label, reference in options:
            case = copy.deepcopy(base)
            case["reference_policy"] = reference
            case["name"] = f"{base['name']} / reference policy {'.'.join(map(str, path)) or 'as a whole'} {label}"
            out.append(case)
    return out


VARIANT_BASES = ("an empty ledger has a report", "a project with two bindings, a tree and tools", "a confirmed intent with its check passed is fulfilled",
                 "policy no status rule applies keeps the project from passing", "two ledgers are read in order", "an intent tree")
# The case whose reference policy is varied: the policy differs from it, and a change of policy counts.
REFERENCE_BASE = "a change of policy at its floor lets a differing policy pass"


def main() -> int:
    # Case names hold characters a Windows console cannot show; they are printed escaped rather than crash the judge.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kernel", nargs="+", required=True, help="a kernel command whose `scenario` recomputes the report")
    ap.add_argument("--variants", action="store_true",
                    help="also judge every field of the reported cases' answers and policy taken away or of another kind, "
                         "against the reference's answer (slower)")
    ap.add_argument("--schema-check", action="store_true",
                    help="also validate the actual command's output with the native project status schema")
    ap.add_argument("--only", action="store_true",
                    help="judge only the cases that a JSON list on standard input names; such a run never passes")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 2, help="cases judged at once, each in a folder of its own")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    kernel = args.kernel
    if "--" in kernel:
        kernel, command = kernel[:kernel.index("--")], kernel[kernel.index("--") + 1:]
    def one(case: dict) -> list[str] | Exception:
        try:
            return judge(case, spec["site"], command, kernel, generated=args.variants, schema_validator=schema_validator)
        except Exception as err:  # fixture and process failures need a result too
            return err

    try:
        schema_validator = None
        if args.schema_check:
            from check_examples import protocol_validator

            schema_validator = protocol_validator("project-status.schema.json")
        spec = json.loads(CASES.read_text(encoding="utf-8"))
        cases = variants(spec) if args.variants else spec["cases"]
        names = [case["name"] for case in cases]
        if any(not isinstance(name, str) or not name for name in names) or len(set(names)) != len(names):
            raise ValueError("cases must have distinct nonempty names")
        only = run_kit.chosen(names) if args.only else None
        if only is not None:
            cases, names = [case for case in cases if case["name"] in only], only
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(one, cases))
    except Exception as err:
        print(f"UNFINISHED the judge could not prepare its cases: {type(err).__name__}: {err}")
        return finish(0, 0, 0, [], 1)

    matched = skipped = unfinished = 0
    rejected = []
    for name, result in zip(names, results, strict=True):
        if isinstance(result, Skip):
            skipped += 1
            print(f"skipped  {name}: {result}")
        elif isinstance(result, Exception):
            unfinished += 1
            print(f"UNFINISHED {name}: {type(result).__name__}: {result}")
        elif result:
            rejected.append(name)
            print(f"MISMATCH {name}: " + "; ".join(result))
        else:
            matched += 1
            print(f"match    {name}")
    return finish(len(cases), skipped, matched, rejected, unfinished, only)


def finish(cases: int, skipped: int, matched: int, rejected: list[str], unfinished: int, only: list[str] | None = None) -> int:
    """Print the closing report and give the exit status. A run with --only names its cases in the report and never passes."""
    judged = cases - skipped
    all_matched = only is None and judged > 0 and unfinished == 0 and not rejected
    report = {"cases": cases, "judged": judged, "skipped": skipped, "matched": matched, "all_matched": all_matched,
              "rejected": rejected, "unfinished": unfinished}
    print(json.dumps(report if only is None else report | {"only": only}))
    if unfinished or not judged:
        return 2
    return 1 if rejected else 0 if only is None else 2


if __name__ == "__main__":
    sys.exit(main())
