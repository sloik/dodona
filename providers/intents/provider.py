"""A provider for dodona's intent files: it answers intent.index (decision 0034).

It speaks the provider protocol on standard input and output. Asked for the intents among the
files it is given, it reads each with intents_md.py, which refuses a file that could be read more
than one way, and answers each intent with its whole text, its owner and worker, its children and
its touched paths and criteria. Each criterion names the obligations that check it: the obligations the request
lists whose names its `checks` patterns match. A selected pattern's authored sample counts are
attached to every matching link. For a criterion with project scopes (decision 0048) the answer repeats
the scopes and each link names the authored patterns it matched. For one without, `unmatched` names the
patterns that matched none of the obligations (decision 0082). The kernel matches no patterns.

    python providers/intents/provider.py
"""
from __future__ import annotations

import fnmatch
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from intents_md import Unreadable, read as read_intent, resolved_checks  # noqa: E402

NAME, VERSION, PROTOCOL = "dodona.intent.markdown", "0.2.0", "0.2"


MAX_LINE_BYTES: int | None = None


def accept_hello(hello) -> bool:
    """Take the session terms from hello: True when a manifest may be sent.

    False means exit without answering: hello offered no version this provider
    speaks (there is no agreed version to speak an error in), or it did not
    state the line limit every line it prints must fit.
    """
    global MAX_LINE_BYTES
    if not isinstance(hello, dict) or hello.get("type") != "hello":
        return False
    offered, limits = hello.get("protocol"), hello.get("limits")
    limit = limits.get("max_line_bytes") if isinstance(limits, dict) else None
    if not isinstance(offered, list) or PROTOCOL not in offered:
        return False
    if type(limit) is not int or limit < 1:
        return False
    MAX_LINE_BYTES = limit
    return True


def send(message: dict) -> None:
    line = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if MAX_LINE_BYTES is not None and len(line) > MAX_LINE_BYTES:
        # Never print a line longer than max_line_bytes from hello. An answer
        # that would not fit becomes a short error under the same id, keeping
        # an error's own code; a line with no id to answer under, such as the
        # manifest, is not sent at all and the session ends without answering.
        ident = message.get("id")
        if not isinstance(ident, str) or not ident:
            raise SystemExit(0)
        code = message.get("code") if message.get("type") == "error" else "internal"
        if code not in ("invalid-request", "unsupported", "unavailable", "internal"):
            code = "internal"
        line = json.dumps({"type": "error", "id": ident, "code": code,
                           "detail": "the answer exceeds max_line_bytes"},
                          ensure_ascii=False).encode("utf-8")
        if len(line) > MAX_LINE_BYTES:
            line = json.dumps({"type": "error", "id": ident, "code": code},
                              ensure_ascii=False).encode("utf-8")
        if len(line) > MAX_LINE_BYTES:
            raise SystemExit(0)
    sys.stdout.buffer.write(line + b"\n")
    sys.stdout.buffer.flush()


def read():
    line = sys.stdin.buffer.readline()
    return json.loads(line.decode("utf-8")) if line else None


def index(body: dict) -> dict:
    obligations = sorted({(o["binding"], o["name"]) for o in body.get("obligations", [])})
    intents, rejected, parents = [], [], {}
    for ref in sorted(body["files"], key=lambda f: f["path"]):
        path = ref["path"]
        if not re.fullmatch(r"intents/[0-9][^/]*\.md", path):
            rejected.append({"path": path, "code": "not-an-intent", "detail": "an intent file is intents/ followed by a number and .md"})
            continue
        try:
            fields, items, text = read_intent(pathlib.Path(path))
            resolved = [resolved_checks(item, (name for _, name in obligations)) for item in items]
        except Unreadable as err:
            rejected.append({"path": path, "code": "read-more-than-one-way", "detail": str(err)})
            continue
        ident = fields.get("id", "").strip('"')
        if not ident:
            rejected.append({"path": path, "code": "no-id", "detail": "the front matter gives no id"})
            continue
        criteria = []
        for item, matches in zip(items, resolved, strict=True):
            links = []
            for binding, name in obligations:
                if name in matches:
                    link = {"binding": binding, "obligation": name}
                    if matches[name] is not None:
                        link["varying"] = matches[name]
                    if "scopes" in item:  # which authored patterns matched, so a kernel can tell the scopes apart
                        link["patterns"] = sorted(p for p in item["checks"] if fnmatch.fnmatchcase(name, p))
                    links.append(link)
            criterion = {"id": item["id"], "statement": item["words"], "gate": item["gate"], "links": links}
            if "scopes" in item:
                criterion["scopes"] = item["scopes"]
            else:  # with scopes the links tell it, and a kernel refuses to be told twice
                criterion["unmatched"] = [p for p in sorted(set(item.get("checks", []))) if not any(fnmatch.fnmatchcase(name, p) for name in matches)]
            if item["gate"] == "deferred":  # the reader requires both on a deferred criterion
                criterion["condition"], criterion["limit_days"] = item["condition"], item["limit_days"]
            if "not_applicable" in item:
                criterion["not_applicable"] = item["not_applicable"]
            criteria.append(criterion)
        intent = {"name": ident, "file": path, "statement": fields.get("title", ""), "text": text,
                  "owner": {"id": fields.get("owner", "")}, "criteria": criteria, "children": [], "touches": fields.get("touches", [])}
        if fields.get("worker"):
            intent["worker"] = {"id": fields["worker"]}
        intents.append(intent)
        parents[ident] = fields.get("parent", "").strip('"')
    by_name = {i["name"]: i for i in intents}
    for ident, parent in parents.items():
        if parent in by_name:
            by_name[parent]["children"].append(ident)
    for intent in intents:
        intent["children"].sort()
    return {"intents": intents, "amendments": [], "rejected": rejected}


def main() -> int:
    hello = read()
    if not hello:
        return 1
    if not accept_hello(hello):
        return 0  # no version in common, or no line limit stated: exit without answering
    send({"type": "manifest", "echo": hello.get("echo", ""), "manifest": {
        "protocol": PROTOCOL, "name": NAME, "version": VERSION,
        "capabilities": [{"capability": "intent.index", "determinism": "deterministic"}],
        "tools": [], "trusted_base": ["the intent files are read as the repository holds them"]}})
    while True:
        message = read()
        if message is None or message.get("type") == "shutdown":
            return 0
        body, capability = message.get("body", {}), message.get("capability")
        try:
            if capability == "intent.index":
                answer = index(body)
            else:
                send({"type": "error", "id": message.get("id"), "code": "unsupported", "detail": "not something this provider does"})
                continue
        except (KeyError, OSError, ValueError, TypeError) as err:
            send({"type": "error", "id": message.get("id"), "code": "invalid-request", "detail": f"{type(err).__name__}: {err}"})
            continue
        send({"type": "result", "id": message["id"], "capability": capability, "body": answer})


if __name__ == "__main__":
    sys.exit(main())
