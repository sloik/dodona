"""Reference implementation of the canonical encoding (protocol/canonical-encoding.md).

Stage-0 helper (decision 0023). It is judged by conformance/vectors/canonical.json
and is used to produce expected values for other vectors, so that those do not
come from any kernel.
"""
from __future__ import annotations

import hashlib
import json
import re

LIMIT = 9007199254740991
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[-0-9.eE+]+|[a-z]+|[][{},:]')


def no_word(text):
    raise ValueError(f"{text} is not JSON")


def fault(text: str) -> str | None:
    """Why the canonical encoding refuses a text (rule 10): `not-json`, or else its first fault in reading order. None if
    it has none. Depth isn't looked at: it comes after every fault, and the caller judges it."""
    try:
        json.loads(text, parse_int=str, parse_float=str, parse_constant=no_word)  # the syntax alone
    except ValueError:
        return "not-json"
    around, before = [], ""  # the keys so far of each open object, None for a list; and the token before
    for token in TOKEN.findall(text):
        if token in ("{", "["):
            around.append(set() if token == "{" else None)
        elif token in ("}", "]"):
            around.pop()
        elif token[0] == '"':
            string = json.loads(token)
            if any(0xD800 <= ord(c) <= 0xDFFF for c in string):
                return "invalid-string"
            if around and around[-1] is not None and before in ("{", ","):
                if string in around[-1]:
                    return "duplicate-key"
                around[-1].add(string)
        elif token[0] in "-0123456789":
            if any(c in token for c in ".eE"):
                return "not-an-integer"
            if len(token) > len(str(-LIMIT)) or abs(int(token)) > LIMIT:
                return "integer-out-of-range"
        before = token
    return None


def encode(value) -> str:
    """The canonical text of a value built from dict, list, str, int, bool and None."""
    if isinstance(value, dict):
        keys = sorted(value, key=lambda k: k.encode("utf-16-be"))
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + encode(value[k]) for k in keys) + "}"
    if isinstance(value, list):
        return "[" + ",".join(encode(v) for v in value) + "]"
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, int):
        if not -LIMIT <= value <= LIMIT:
            raise ValueError("integer-out-of-range")
        return str(value)
    raise ValueError("not-an-integer")


def identity(value) -> str:
    return "sha256:" + hashlib.sha256(encode(value).encode("utf-8")).hexdigest()


def sort_set(items: list[str]) -> list[str]:
    return sorted(set(items), key=lambda k: k.encode("utf-16-be"))


# The fields that a preimage closes (conformance/README.md, "Core keys"). Inside the inputs a name may also start with `x-`.
PREIMAGE = {"obligation", "kind", "inputs", "provider"}
INPUTS = {"specified_by", "targets", "closure", "artifacts", "tools", "config", "declared", "expect", "mapping"}
PROVIDER = {"name", "version", "protocol"}
ENTRIES = {"tools": {"name", "digest"}, "artifacts": {"artifact", "produced_by_core_key"}}
SETS = ("specified_by", "targets", "closure", "declared", "mapping")


def core_key(preimage) -> str:
    """The core key of a preimage that has been read, or ValueError with the reason why it has none."""
    if not isinstance(preimage, dict):
        raise ValueError("not-an-object")
    inputs, provider = (preimage[name] if isinstance(preimage.get(name), dict) else {} for name in ("inputs", "provider"))
    if "platform" in preimage or "platform" in inputs:
        raise ValueError("platform-in-core-key")
    parts = [(preimage, PREIMAGE), ({name for name in inputs if not name.startswith("x-")}, INPUTS), (provider, PROVIDER)]
    parts += [(entry, fields) for name, fields in ENTRIES.items() if isinstance(inputs.get(name), list)
              for entry in inputs[name] if isinstance(entry, dict)]
    if any(set(part) - fields for part, fields in parts):
        raise ValueError("unknown-field")
    for members in (inputs[name] for name in SETS if isinstance(inputs.get(name), list)):
        if not all(isinstance(member, str) for member in members) or members != sort_set(members):
            raise ValueError("unsorted-set")
    return identity(preimage)
