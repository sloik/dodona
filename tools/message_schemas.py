"""What the protocol's schemas say about a message, read with the standard library alone.

This is the one reader of protocol/*.schema.json that needs no package. Three ask it:

- the provider kit judges every message of a provider by all of it (conformance/provider/run_provider_kit.py);
- the reference asks whether a message holds a field that no schema names (tools/host.py and tools/project_status.py,
  decision 0103);
- tools/check_repo.py compares the fields that each kernel knows with `known_fields`.
"""
from __future__ import annotations

from functools import cache
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
UNREAD = "is not read by this check"
MESSAGES = "messages.schema.json"
KEYWORDS = {"$ref", "type", "const", "enum", "required", "properties", "patternProperties", "additionalProperties",
            "items", "minItems", "uniqueItems", "minProperties", "minLength", "maxLength", "minimum", "pattern",
            "allOf", "oneOf", "anyOf", "not", "if", "then", "else", "description", "title", "default", "$schema",
            "$id", "$defs", "$comment", "examples"}
EXTENSION = "^x-"  # the only pattern of names that a schema allows beside those it names
# What a provider says, by the name the contract gives it, and its schema.
SAID = {
    "manifest": {"$ref": "provider-manifest.schema.json"},
    "definition.index": {"$ref": "#/$defs/res_definition_index"},
    "obligation.enumerate": {"$ref": "#/$defs/res_obligation_enumerate"},
    "intent.index": {"$ref": "#/$defs/res_intent_index"},
    "next": {"$ref": "#/$defs/run_description"},
    "final": {"$ref": "#/$defs/final_check"},
}
PLATFORM = {"$ref": "common.schema.json#/$defs/platform"}  # what a site says of its machine, and every run hands back


@cache
def schemas() -> dict:
    return {path.name: json.loads(path.read_text(encoding="utf-8")) for path in sorted((ROOT / "protocol").glob("*.schema.json"))}


def same(a, b) -> bool:
    """Equal as JSON text, so a boolean never stands in for a number, nor a float for an integer."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def target(ref: str, known: dict, here: str) -> tuple[dict, str]:
    """The schema that a `$ref` in the file `here` leads to, and the file it stands in."""
    file, _, pointer = ref.partition("#")
    found = known[file or here]
    for part in [part for part in pointer.split("/") if part]:
        found = found[part]
    return found, file or here


def faults(value, shape: dict, known: dict, here: str, where: tuple = ()):
    """Where `value` breaks `shape`, for the keywords the message schemas use: `(where, field, words)`, with the steps that
    lead to the object, and in `field` the name of a field that the schema doesn't know, or None. A keyword this reader does
    not know is itself a fault, so a schema that grows one is not passed unread. `$` ends a pattern at the end of the text,
    not before a last line feed as Python reads it, and true is not 1."""
    def fits(part: dict, item=value) -> bool:
        return next(faults(item, part, known, here), None) is None

    yield from ((where, None, f"the schema keyword {key} {UNREAD}") for key in shape if key not in KEYWORDS)
    if "$ref" in shape:
        found, file = target(shape["$ref"], known, here)
        yield from faults(value, found, known, file, where)
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    kinds = {"object": isinstance(value, dict), "array": isinstance(value, list), "string": isinstance(value, str),
             "boolean": isinstance(value, bool), "null": value is None, "number": number,
             "integer": number and float(value).is_integer()}
    if "type" in shape:
        wanted = shape["type"] if isinstance(shape["type"], list) else [shape["type"]]
        if not any(kinds[kind] for kind in wanted):
            yield where, None, f"{value!r} is not of type {shape['type']}"
            return
    if "const" in shape and not same(value, shape["const"]):
        yield where, None, f"{value!r} is not {shape['const']!r}"
    if "enum" in shape and not any(same(value, one) for one in shape["enum"]):
        yield where, None, f"{value!r} is not one of the listed values"
    if isinstance(value, str):
        if len(value) < shape.get("minLength", 0) or len(value) > shape.get("maxLength", len(value)):
            yield where, None, f"{value!r} has a length outside the schema's bounds"
        if "pattern" in shape and not re.search(re.sub(r"(?<!\\)\$$", r"\\Z", shape["pattern"]), value):
            yield where, None, f"{value!r} does not match the schema's pattern"
    if number and "minimum" in shape and value < shape["minimum"]:
        yield where, None, f"{value!r} is below the minimum"
    if isinstance(value, dict):
        yield from ((where, None, f"'{key}' is a required property") for key in shape.get("required", []) if key not in value)
        if len(value) < shape.get("minProperties", 0):
            yield where, None, "the object has too few properties"
        properties, patterned, others = shape.get("properties", {}), shape.get("patternProperties", {}), shape.get("additionalProperties")
        for key, item in value.items():
            matched = [pattern for pattern in patterned if re.search(pattern, key)]
            for pattern in matched:
                yield from faults(item, patterned[pattern], known, here, (*where, key))
            if key in properties:
                yield from faults(item, properties[key], known, here, (*where, key))
            elif not matched and others is False:
                yield where, key, f"'{key}' is not allowed"
            elif not matched and isinstance(others, dict):
                yield from faults(item, others, known, here, (*where, key))
    if isinstance(value, list):
        if len(value) < shape.get("minItems", 0):
            yield where, None, "the list has too few items"
        if shape.get("uniqueItems") and len({json.dumps(item, sort_keys=True) for item in value}) != len(value):
            yield where, None, "the list repeats an item"
        if "items" in shape:
            for place, item in enumerate(value):
                yield from faults(item, shape["items"], known, here, (*where, place))
    if "if" in shape:
        yield from faults(value, shape.get("then" if fits(shape["if"]) else "else", {}), known, here, where)
    if "not" in shape and fits(shape["not"]):
        only = shape["not"].get("required", []) if len(shape["not"]) == 1 else []
        yield where, None, f"'{only[0]}' is not allowed here" if len(only) == 1 else "it matches a shape the schema forbids"
    for branch in shape.get("allOf", []):
        yield from faults(value, branch, known, here, where)
    if "oneOf" in shape:
        found = [schema_errors(value, branch, known, here) for branch in shape["oneOf"]]
        if sum(not errors for errors in found) != 1:  # told about the branch that was meant: one whose required fields are there
            meant = [errors for branch, errors in zip(shape["oneOf"], found) if isinstance(value, dict) and set(branch.get("required", ())) <= value.keys()]
            yield where, None, "it matches no single branch: " + "; ".join(min(meant or found, key=len))
    if "anyOf" in shape and not any(fits(branch) for branch in shape["anyOf"]):
        yield where, None, "it matches no branch"


def schema_errors(value, shape: dict, known: dict, here: str) -> list[str]:
    """Every fault, in words: the steps that lead there, then what is wrong."""
    return [": ".join([*map(str, where), words]) for where, _, words in faults(value, shape, known, here)]


def unknown_field(said: str, value, shape: dict | None = None) -> str | None:
    """The first field in what a provider says that no schema names, and where it stands; or None (decision 0103). With a
    `shape` the value is anything that has one, and `said` is what to call it."""
    for where, field, _ in faults(value, shape or SAID[said], schemas(), MESSAGES):
        if field is not None:
            steps = "".join(f"[{step}]" if isinstance(step, int) else f".{step}" for step in where)
            return f"{said}{steps} holds `{field}`, a field that the protocol does not name"
    return None


def first_fault(message: dict) -> str | None:
    """Where a provider's message does not fit its schema, in words, for whoever has to mend it; or None. In a manifest and in an
    answer to a check a field that nobody knows goes first, because a field that is misspelt is a missing one too."""
    if message["type"] not in ("manifest", "result", "error"):
        return None
    opening = message["type"] == "manifest"
    holds = message if opening else message.get("body")
    for said in ("manifest",) if opening else ("next", "final"):
        if isinstance(holds, dict) and said in holds and (unknown := unknown_field(said, holds[said])):
            return unknown
    shape = {"$ref": "#/$defs/manifest_message" if opening else f"#/$defs/{message['type']}"}
    return next(iter(schema_errors(message, shape, schemas(), MESSAGES)), None)


def known_fields() -> dict[str, tuple[frozenset, bool]]:
    """Each object in what a provider says whose fields its schema names, by the place where it stands, such as
    `intent.index.intents[].owner` (`[]` is any member of a list): those names, and whether a field `x-…` may stand beside
    them. An object whose schema allows any other name is data: neither it nor anything in it is here. This reads the
    schemas' own shape, so it stops at one that it could read wrongly."""
    known, found = schemas(), {}

    def walk(shape: dict, here: str, place: str) -> None:
        if unread := [key for key in shape if key not in KEYWORDS or key in ("oneOf", "anyOf")]:
            raise ValueError(f"{place}: the schema keyword {unread[0]} {UNREAD}")
        for part in [*shape.get("allOf", []), *(shape[key] for key in ("if", "then", "else", "not") if key in shape)]:
            if any(word in json.dumps(part) for word in ('"additionalProperties"', '"patternProperties"', '"$ref"')):
                raise ValueError(f"{place}: a condition says which fields there are, and that {UNREAD}")
        if "$ref" in shape:
            walk(*target(shape["$ref"], known, here), place)
        if "items" in shape:
            walk(shape["items"], here, f"{place}[]")
        if shape.get("additionalProperties") is False:
            patterned = set(shape.get("patternProperties", {}))
            if patterned - {EXTENSION} or place in found:
                raise ValueError(f"{place}: its fields are named in a way that {UNREAD}")
            found[place] = frozenset(shape["properties"]), bool(patterned)
            for key, part in shape["properties"].items():
                walk(part, here, f"{place}.{key}")

    for said, shape in SAID.items():
        walk(shape, MESSAGES, said)
    return found
