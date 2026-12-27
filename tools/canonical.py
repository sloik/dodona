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
SPACE = re.compile(r"[ \t\r\n]+")


def no_word(text):
    raise ValueError(f"{text} is not JSON")


def tokens(text: str):
    """The first character of each token and, for a scalar, its value. Keep numbers as written."""
    reader = json.JSONDecoder(parse_int=str, parse_float=str, parse_constant=no_word)
    at = 0
    while at < len(text):
        if gap := SPACE.match(text, at):
            at = gap.end()
            continue
        first = text[at]
        if first in "[]{},:":
            at += 1
            yield first, None
        else:
            # Never give the decoder an array or object. Its stack can run out before the next fault.
            value, at = reader.raw_decode(text, at)
            yield first, value


def scalar_fault(first: str, value) -> str | None:
    if first == '"' and any(0xD800 <= ord(c) <= 0xDFFF for c in value):
        return "invalid-string"
    if first in "-0123456789":
        if any(c in value for c in ".eE"):
            return "not-an-integer"
        if len(value) > len(str(-LIMIT)) or abs(int(value)) > LIMIT:
            return "integer-out-of-range"
    return None


def fault(text: str, limit: int | None = None) -> str | None:
    """Rules 8 and 10. Read to the end even after a fault. Bad syntax comes first, depth last."""
    stack = []  # the names of each open object, None for an array
    need = "value"  # first allows an empty container, after expects a comma, a closing bracket or the end
    reason = None
    deepest = 0
    try:
        for first, value in tokens(text):
            if first in "]}":
                # Only a new container may close without a value. A comma always needs another member.
                if not stack or need not in ("first", "after") or (first == "]") != (stack[-1] is None):
                    return "not-json"
                stack.pop()
                need = "after"
            elif need == "after":
                if first != "," or not stack:
                    return "not-json"
                need = "value" if stack[-1] is None else "key"
            elif need == "colon":
                if first != ":":
                    return "not-json"
                need = "value"
            elif need == "key" or (need == "first" and stack[-1] is not None):
                if first != '"':
                    return "not-json"
                reason = reason or scalar_fault(first, value)
                if value in stack[-1]:
                    reason = reason or "duplicate-key"
                stack[-1].add(value)
                need = "colon"
            elif first in "[{":
                stack.append(None if first == "[" else set())
                deepest = max(deepest, len(stack))
                need = "first"
            elif first in ",:":
                return "not-json"
            else:
                reason = reason or scalar_fault(first, value)
                need = "after"
    except ValueError:
        return "not-json"
    if stack or need != "after":
        return "not-json"
    return reason or ("too-deep" if limit is not None and deepest > limit else None)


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
