"""A provider that breaks one rule of the provider kit on purpose. Part of the conformance kit.

    python planted_provider.py [<mode>]

`conformance/provider/run_provider_kit.py` judges a provider (decision 0072); this one judges the kit. In the modes that start
with `well-behaved` it keeps every rule and must be accepted. In every other mode it breaks one rule and must be
rejected for that rule: `kit-cases.json` lists the modes with the rule and the reason each must be rejected for.

It is not `misbehaving_provider.py`, whose modes are what both kernels are judged with: that one answers any
`hello` with a manifest and any request with decisions, so even its well-behaved mode breaks rules of this kit.

Each mode misbehaves in one place only, and where a version is offered that it speaks, so that a mode is never
rejected for a second rule. With the DODONA_TEST_ variables of `misbehaving_provider.py` set, every process it
starts can be found and stopped by the judge.
"""
import json
import os
import sys
import time

# The kit's one cooperative waiter and its records (importing the provider only defines them).
from misbehaving_provider import note_pid, sleeper, wait

MODE = sys.argv[1] if len(sys.argv) > 1 else "well-behaved"
OUT = sys.stdout.buffer
SPOKEN = "0.2"
TOOL = "planted-tool"
# The modes that list a conformance check (decision 0100), and what each has in place of a list of that check. None leaves it out.
CONFORMS = {"well-behaved-with-conformance": {}, "conformance-without-a-mapping": {"mapping": None}, "side-without-a-file": {"targets": []},
            "file-on-two-sides": {"mapping": ["kit/file-00.txt", "kit/file-01.txt"]}}
# The modes whose first check, an ordinary one, has one of these lists instead of its own.
ORDINARY = {"mapping-of-an-ordinary-check": {"mapping": ["kit/file-01.txt"]}, "targets-out-of-order": {"targets": ["kit/file-01.txt", "kit/file-00.txt"]},
            "inputs-nobody-gave": {"inputs": ["kit/file-00.txt", "kit/file-01.txt", "kit/nobody.txt"]}, "target-outside-its-inputs": {"targets": ["kit/file-02.txt"]}}


def put(data: bytes) -> None:
    OUT.write(data)
    OUT.flush()


def line(message: dict) -> bytes:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def read():
    raw = sys.stdin.buffer.readline()
    if MODE == "reads-one-spelling-of-json" and raw and not raw.startswith(b'{"type":"'):
        sys.exit("this line is not spelled the way this provider expects")
    return json.loads(raw.decode("utf-8")) if raw else None


def manifest() -> dict:
    offered = ["obligation.enumerate", "obligation.check"]
    if MODE in ("well-behaved-indexer", "ignores-the-line-limit", "definition-of-no-file", "definition-listed-twice"):  # an index says more of a file than the request does
        offered = ["decision.index", "definition.index"]
    if MODE in ("well-behaved-index-of-intents", "asks-for-more-agreement-than-runs", "one-check-with-two-plans", "patterns-of-no-scope",
                "scope-without-a-name"):
        offered = ["intent.index"]
    if MODE == "check-without-enumerate":
        offered = ["obligation.check"]
    if MODE == "build-without-enumerate":
        offered = ["artifact.build"]
    if MODE == "conformance-without-enumerate":
        offered = ["conformance.check"]
    if MODE in CONFORMS:
        offered.append("conformance.check")
    strength = {"class": "planted", "rank": "sampled"}
    body = {"protocol": SPOKEN, "name": "planted", "version": "0",
            "capabilities": [{"capability": name, **({"strength": strength} if name in ("obligation.check", "conformance.check") else {})}
                             for name in offered],
            "tools": [{"name": TOOL, "constraint": ">=1"}], "trusted_base": []}
    if MODE == "names-a-version-not-offered":
        body["protocol"] = "0.3"
    if MODE == "manifest-without-a-required-field":
        del body["trusted_base"]
    if MODE == "manifest-without-tools":
        del body["tools"]
    if MODE == "tool-name-that-is-a-path":
        body["tools"][0]["name"] = f"bin/{TOOL}"
    if MODE == "manifest-with-an-unknown-field":
        body["assumptions"] = ["the clock is right"]
    if MODE == "capability-listed-twice":
        body["capabilities"].append(body["capabilities"][0])
    return body


def answer(request: dict, offered: list, started: dict) -> dict:
    """The answer a correct provider gives: what it was asked for, or an error that says why not."""
    ident, capability, body = request["id"], request["capability"], request["body"]

    def result(given: dict) -> dict:
        return {"type": "result", "id": ident, "capability": capability, "body": given}

    if capability not in offered:
        if MODE == "result-for-what-it-does-not-offer" and capability == "store.blob":
            return result({"file": "nothing.txt"})
        return {"type": "error", "id": ident, "code": "internal" if MODE == "unsupported-called-internal" else "unsupported"}
    if capability == "decision.index":
        return result({"decisions": [], "rejected": []})
    if capability == "definition.index":
        found = [{"name": f["path"], "identity": f["identity"], "depends_on": [], "granularity": "file",
                  "files": [] if MODE == "definition-of-no-file" else [f["path"]]} for f in body["files"]]
        return result({"definitions": found + found[:1] if MODE == "definition-listed-twice" else found, "rejected": []})
    if capability == "intent.index":
        often, once = ({"binding": one["binding"], "obligation": one["name"]} for one in body["obligations"])
        links = [{**often, "varying": {"runs": 3, "agree": 4 if MODE == "asks-for-more-agreement-than-runs" else 2}}, once]
        if MODE == "one-check-with-two-plans":
            links[1] = {**often, "varying": {"runs": 5, "agree": 5}}
        here = [{**once, "patterns": ["other/*" if MODE == "patterns-of-no-scope" else "kit/*"]}]
        scopes = {"planted": ["kit/*"], **({"": ["kit/*"]} if MODE == "scope-without-a-name" else {})}
        return result({"intents": [{"name": "0001", "file": body["files"][0]["path"], "statement": "It holds.", "text": "It holds.", "owner": {"id": "owner"},
                                    "criteria": [{"id": "1", "statement": "Each time.", "gate": "hard", "links": links},
                                                 {"id": "2", "statement": "In this project.", "gate": "hard", "links": here, "scopes": scopes}],
                                    "children": [], "touches": []}], "amendments": [], "rejected": []})
    if capability == "obligation.enumerate":
        paths = sorted(f["path"] for f in body["files"])
        listed = [{"name": path, "kind": "check", "specified_by": [paths[0]], "targets": [path],
                   "expect": "holds", "config": {}, "inputs": sorted({paths[0], path})} for path in paths]
        if MODE in ("well-behaved-with-kinds", "defect-of-another-kind"):  # a check of a model, and a mistake planted in it
            kind = {"kind": "specification"}
            listed += [{**listed[0], **kind, "name": "model"},
                       {**listed[0], **({} if MODE == "defect-of-another-kind" else kind), "name": "model::defect:gone", "expect": "violated", "defect_of": "model"}]
        if MODE in CONFORMS:  # and a mistake planted in it
            lists = {"specified_by": paths[:1], "mapping": paths[1:2], "targets": paths[2:3], "inputs": paths[:3], **CONFORMS[MODE]}
            conforms = {"name": "conforms", "kind": "conformance", "expect": "holds", "config": {}, **{role: files for role, files in lists.items() if files is not None}}
            listed += [conforms, {**conforms, "name": "conforms::defect:gone", "expect": "violated", "defect_of": "conforms"}]
        if MODE in ORDINARY:
            listed[0] |= {"inputs": paths[:2], **ORDINARY[MODE]}
        return result({"obligations": listed})
    if body["op"] == "start":
        started[ident] = body["obligation"]
        more = {"stdin": "", "user": "nobody", "priority": 1} if MODE == "run-with-three-unknown-fields" else {}
        return result({"next": {**more, "program": {"tool": TOOL, "path": "bin/planted"}, "args": [], "inputs": body["inputs"],
                                "outputs": [], "limits": {"wall_ms": 1000, "output_bytes": 1000}, "platform": body["platform"],
                                "tools": [{"name": t["name"], "digest": t["digest"]} for t in body["tools"]]}})
    if MODE == "exits-on-a-run-result":
        sys.exit("this provider kept nothing about the check")
    known = body["check"] in started
    said = "verdikt" if MODE == "final-with-a-misspelt-verdict" else "verdict"
    return result({"final": {said: "error", "reason": "output-not-read" if known else "check-not-known"}})


def misbehave_in_answering(request: dict, reply: dict) -> bool:
    """Break the mode's rule on the one request it breaks it on. True if the answer was sent here."""
    if request["capability"] != "obligation.enumerate":
        return False
    if MODE == "never-answers-a-request":
        wait()
    if MODE == "answers-late":
        time.sleep(2 * request["deadline_ms"] / 1000)
    if MODE == "exits-instead-of-answering":
        sys.exit("this provider gave up")
    if MODE == "wrong-id":
        reply["id"] = "1"  # its own count of requests, not the id it was given
    if MODE == "answers-another-capability":
        reply.update(capability="definition.index", body={"definitions": [], "rejected": []})
    if MODE == "result-with-an-unknown-field":
        reply["body"]["note"] = "not in the schema"
    if MODE == "error-with-an-unknown-code":
        reply.clear()
        reply.update(type="error", id=request["id"], code="too-hard")
    if MODE == "two-answers":
        put(line(reply))
    if MODE == "answers-with-a-request":
        put(line(request))
        return True
    if MODE == "bytes-that-are-not-utf-8":
        put(b'{"type":"error","id":"\xff\xfe","code":"internal"}\n')
        return True
    if MODE == "repeats-a-key":
        put(line(reply)[:-2] + b',"type":"result"}\n')
        return True
    if MODE == "gives-a-fraction":
        put(line(reply)[:-2] + b',"x-seconds":0.5}\n')
        return True
    if MODE == "nests-too-deep":
        put(line(reply)[:-2] + b',"x-deep":' + b"[" * 70 + b"]" * 70 + b"}\n")
        return True
    return False


def end(closed: bool) -> None:
    """The session is over: exit with status 0, unless the mode does something else first."""
    if MODE == "leaves-half-a-line":
        put(b'{"type":')
    if MODE == ("talks-after-its-input-closed" if closed else "talks-after-shutdown"):
        put(line({"type": "error", "id": "late", "code": "internal"}))
    if MODE == ("ignores-its-input-closing" if closed else "ignores-shutdown"):
        wait()
    if MODE == ("exits-late-after-its-input-closed" if closed else "exits-late-after-shutdown"):
        time.sleep(2)  # the guide gives one second
    if MODE == ("fails-when-its-input-closes" if closed else "fails-on-shutdown"):
        sys.exit(1)
    sys.exit(0)


def main() -> None:
    note_pid(os.getpid())
    hello = read()
    if hello is None:
        end(closed=True)
    speaks = SPOKEN in hello["protocol"]
    if not speaks:
        if MODE == "stays-when-it-speaks-no-offered-version":
            wait()
        if MODE != "answers-a-version-it-does-not-speak":
            return
    if speaks and MODE == "never-answers-hello":
        wait()
    if speaks and MODE == "exits-instead-of-a-manifest":
        return
    if speaks and MODE == "starts-with-a-banner":
        put(b"planted provider, ready\n")
    if speaks and MODE == "starts-with-json-that-is-no-message":
        put(b'{"type":"log","text":"ready"}\n')
    if speaks and MODE == "byte-order-mark":
        put(b"\xef\xbb\xbf")
    offers = manifest()
    greeting = {"type": "manifest", "echo": hello["echo"], "manifest": offers}
    if MODE == "wrong-echo":
        greeting["echo"] = greeting["echo"].encode("ascii", "replace").decode("ascii")
    if MODE == "answers-hello-with-an-error":
        greeting = {"type": "error", "id": "hello", "code": "internal"}
    put(line(greeting)[:-1] + b"\r\n" if MODE == "carriage-return" else line(greeting))
    if MODE == "two-manifests":
        put(line(greeting))
    if MODE == "well-behaved-and-noisy-on-standard-error":
        for _ in range(96):  # about 6 MiB, far more than a pipe or a capped log holds
            sys.stderr.buffer.write(b"E" * 65536)
        sys.stderr.buffer.flush()
    if MODE == "well-behaved-but-leaves-a-process-behind":
        sleeper()
    started: dict = {}
    offered = [item["capability"] for item in offers["capabilities"]]
    while True:
        request = read()
        if request is None or request["type"] == "shutdown":
            end(closed=request is None)
        reply = answer(request, offered, started)
        if misbehave_in_answering(request, reply):
            continue
        if len(line(reply)) - 1 > hello["limits"]["max_line_bytes"] and MODE != "ignores-the-line-limit":
            reply = {"type": "error", "id": request["id"], "code": "internal", "detail": "the answer does not fit one line"}
        put(line(reply))


if __name__ == "__main__":
    main()
