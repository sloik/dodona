"""Index the model binding's claimed files at file granularity.

    python providers/tlc/definition_index.py

Each file is its own definition. Its identity is the content digest in the
kernel's file reference. The indexer has no tool requirements.
"""
from __future__ import annotations

import re

from provider import PROTOCOL, accept_hello, read, send

NAME = "dodona.tla.file-index"
VERSION = "0.1.0"
CAPABILITY = "definition.index"
IDENTITY = re.compile("sha256:[0-9a-f]{64}")
PATH = re.compile(r'[^/\\:*?"<>|\x00-\x1f]+(?:/[^/\\:*?"<>|\x00-\x1f]+)*')


def definitions(files: list[dict]) -> list[dict]:
    indexed = {}
    for file in files:
        if not isinstance(file, dict):
            raise ValueError("each claimed file must be an object")
        path, identity = file.get("path"), file.get("identity")
        if not isinstance(path, str) or len(path) > 200 or not PATH.fullmatch(path) or set(path.split("/")) & {".", ".."}:
            raise ValueError("each claimed file must name a relative path")
        if not isinstance(identity, str) or not IDENTITY.fullmatch(identity):
            raise ValueError("each claimed file must supply its SHA-256 identity")
        if path in indexed:
            raise ValueError(f"the file {path} is claimed twice")
        indexed[path] = {"name": path, "identity": identity, "depends_on": [], "granularity": "file", "files": [path]}
    return [indexed[path] for path in sorted(indexed)]


def main() -> int:
    hello = read()
    if not hello:
        return 1
    if not accept_hello(hello):
        return 0  # no version in common, or no line limit stated: exit without answering
    send({"type": "manifest", "echo": hello.get("echo", ""), "manifest": {
        "protocol": PROTOCOL, "name": NAME, "version": VERSION,
        "capabilities": [{"capability": CAPABILITY, "determinism": "deterministic"}],
        "tools": [], "trusted_base": ["the kernel supplies the claimed file names and content identities"]}})
    while True:
        message = read()
        if message is None or message.get("type") == "shutdown":
            return 0
        if message.get("type") != "request" or message.get("capability") != CAPABILITY:
            send({"type": "error", "id": message.get("id"), "code": "unsupported", "detail": "this provider indexes files"})
            continue
        try:
            body = message.get("body")
            if not isinstance(body, dict) or not isinstance(body.get("files"), list):
                raise ValueError("definition.index requires a list of claimed files")
            answer = definitions(body["files"])
        except ValueError as error:
            send({"type": "error", "id": message["id"], "code": "invalid-request", "detail": str(error)})
            continue
        send({"type": "result", "id": message["id"], "capability": CAPABILITY,
              "body": {"definitions": answer, "rejected": []}})


if __name__ == "__main__":
    raise SystemExit(main())
