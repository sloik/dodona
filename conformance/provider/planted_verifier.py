"""A verifier for the planted ruler that is wrong in one way on purpose. Part of the conformance kit.

    python planted_verifier.py [<mode>]

It judges part 3 of the provider kit (decision 0072), as `planted_provider.py` judges parts 1 and 2, whose session it
uses. It checks that no line of a text file is longer than ten characters, and plants one defect for `narrow.txt`. In
the modes `right`, `declares-a-file-it-may-lack`, `leaves-its-lists-out`, `lists-the-file-it-reads`, `can-use-a-tool-of-the-project`,
`works-without-its-saw`, `fails-without-its-shelf`, `compares-code-with-a-specification` and `only-compares-code-with-a-specification`
it must be accepted. Every other mode is wrong in one place or asks for what the planted site cannot do, and `answer-cases.json` says
what the kit must report of it.
"""
import pathlib
import sys

import planted_provider as base

MODE = sys.argv[1] if len(sys.argv) > 1 else "right"
IN_PROJECT = {  # the tools of these modes that stand in the project, and where
    "can-use-a-tool-of-the-project": {"shelf": "shelf"},
    "can-use-a-tool-deep-in-the-project": {"shelf": "shelf/deep"},
    "looks-for-a-tool-outside-the-project": {"shelf": "../shelf"},
    "can-use-one-tool-inside-another": {"shelf": "shelf", "book": "shelf/book"},
    "fails-without-its-shelf": {"shelf": "shelf"},
}
BESIDE = {  # the tool that every run of these modes lists beside the ruler, and how a run without it ends: for a sound file, and for a planted defect of one
    "works-without-its-saw": ("saw", {}),
    "fails-without-its-saw": ("saw", {False: "failed", True: "passed"}),
    "passes-without-its-saw": ("saw", {False: "passed", True: "failed"}),
    "fails-without-its-shelf": ("shelf", {False: "failed", True: "passed"}),
}
# The modes that also check whether a file conforms to a specification (decision 0100): its longest line, counted in cells, is no
# longer than `limit.txt` says, and `cell.txt` says how many cells one character takes. Neither of the two has a check of its own.
SETTINGS = {"cell.txt", "limit.txt"}
# Each but the first two is wrong in one way. On the fixture as it stands most of them give every verdict right (decision 0105).
CONFORMS = ("compares-code-with-a-specification", "only-compares-code-with-a-specification", "calls-all-code-conforming",
            "compares-code-with-a-limit-of-its-own", "takes-every-character-for-one-cell", "knows-how-long-its-code-is",
            "knows-its-conforming-file-by-name", "gives-up-at-another-limit", "leaves-its-mapping-out-of-a-run", "answers-as-for-another-check",
            "names-no-strength-for-its-comparison", "compares-code-and-offers-no-such-check", "asks-for-a-missing-tool-to-compare",
            "compares-its-good-file-alone", "offers-a-check-it-never-lists", "becomes-an-ordinary-check-at-another-limit",
            "becomes-a-planted-defect-at-another-limit", "takes-another-limit-for-code")
# What stands under the name `narrow-conforms` in these modes once `limit.txt` says something else. It is always `failed`.
AT_ANOTHER_LIMIT = {
    "becomes-an-ordinary-check-at-another-limit": {"kind": "check", "specified_by": ["narrow.txt"], "mapping": None, "inputs": ["narrow.txt"]},
    "becomes-a-planted-defect-at-another-limit": {"expect": "violated", "defect_of": "wide-conforms"},
    "takes-another-limit-for-code": {"specified_by": ["wide.txt"], "targets": ["limit.txt", "narrow.txt"], "inputs": ["cell.txt", "limit.txt", "narrow.txt", "wide.txt"]},
}
STAYED = pathlib.Path("stayed")  # what the mode `stays-changed` leaves behind, in the folder the kit made
session_manifest = base.manifest


def manifest() -> dict:
    body = session_manifest()
    body.update(name="planted-verifier", tools=[{"name": "ruler", "constraint": ">=1"}])
    if MODE == "needs-a-tool-its-fixture-does-not-name":
        body["tools"].append({"name": "saw", "constraint": ">=1"})
    if BESIDE.get(MODE, ("",))[0] == "saw":
        body["tools"].append({"name": "saw", "constraint": ">=0"})
    # No project is held to this constraint: a tool that stands in a project has no version, and its site states 0 (decision 0092).
    body["tools"] += [{"name": name, "constraint": ">=1", "in_project": place} for name, place in IN_PROJECT.get(MODE, {}).items()]
    if MODE in CONFORMS and MODE != "compares-code-and-offers-no-such-check":
        strength = {} if MODE == "names-no-strength-for-its-comparison" else {"strength": {"class": "planted", "rank": "sampled"}}
        body["capabilities"].append({"capability": "conformance.check", **strength})
    if MODE == "only-compares-code-with-a-specification":
        body["capabilities"] = [one for one in body["capabilities"] if one["capability"] != "obligation.check"]
    if MODE == "offers-no-check":
        body["capabilities"] = [{"capability": "decision.index"}]
    return body


def obligations(paths: list[str]) -> list[dict]:
    found = []
    for path in paths:
        if MODE == "compares-two-unlisted-files" and path == "copy.txt":
            continue  # a setting, with no check of its own
        if MODE in CONFORMS and path in SETTINGS:
            continue
        name = path.removesuffix(".txt")
        plain = {"name": name, "kind": "check", "specified_by": [path], "targets": [path], "expect": "holds", "config": {}, "inputs": [path]}
        if MODE == "lists-the-file-it-reads" and name == "wide":
            plain["inputs"] = ["narrow.txt", "wide.txt"]
        if MODE not in ("only-compares-code-with-a-specification", "offers-a-check-it-never-lists"):
            found.append(plain)
            if name == "narrow":
                found.append({**plain, "name": "narrow::defect:long-line", "expect": "violated", "defect_of": "narrow", "config": {"plant": "long-line"}})
        if MODE in CONFORMS and SETTINGS <= set(paths) and (name == "narrow" or MODE != "compares-its-good-file-alone"):
            conforms = {**plain, "name": f"{name}-conforms", "kind": "conformance", "specified_by": ["limit.txt"], "mapping": ["cell.txt"],
                        "inputs": ["cell.txt", "limit.txt", path]}
            found.append(conforms)
            if name == "narrow":
                found.append({**conforms, "name": "narrow-conforms::defect:long-line", "expect": "violated", "defect_of": "narrow-conforms", "config": {"plant": "long-line"}})
    if MODE == "compares-its-good-file-alone":
        found.append({**next(one for one in found if one["name"] == "narrow-conforms"), "name": "narrow-conforms::defect:missed", "expect": "violated", "defect_of": "narrow-conforms",
                      "config": {"plant": "missed"}})
    if MODE in AT_ANOTHER_LIMIT and pathlib.Path("limit.txt").read_text(encoding="utf-8") != "10\n":
        now = {**next(one for one in found if one["name"] == "narrow-conforms"), **AT_ANOTHER_LIMIT[MODE], "config": {"gave-up": True}}
        found = [one for one in found if not one["name"].startswith("narrow-conforms")] + [{key: value for key, value in now.items() if value is not None}]
    if MODE == "builds-too":
        found.append({**found[0], "name": "narrow-built", "kind": "build"})
    if MODE == "adds-an-obligation":
        found.append({**found[0], "name": "extra"})
    if MODE == "repeats-an-obligation":
        found.append(found[-1])
    if MODE == "forgets-an-obligation":
        found = [one for one in found if one["name"] != "wide"]
    if MODE == "hides-its-planted-defect":
        found = [{key: value for key, value in one.items() if key != "defect_of"} | {"expect": "holds"} for one in found]
    if MODE == "plants-its-defect-elsewhere":
        found = [one | ({"defect_of": "wide"} if "defect_of" in one else {}) for one in found]
    if MODE == "names-a-file-it-was-not-given":
        found[0] = {**found[0], "inputs": ["narrow.txt", "other.txt"]}
    if MODE == "checks-a-file-it-does-not-list":
        found[0] = {**found[0], "targets": ["wide.txt"]}
    if MODE == "leaves-its-lists-out":
        found = [{key: value for key, value in one.items() if key not in ("inputs", "targets")} for one in found]
    return found


def outputs() -> list[dict]:
    """What its run declares. The planted ruler only prints, and the planted site returns no files."""
    return {"keeps-a-folder": [{"path": "kept", "directory": True}], "declares-a-file": [{"path": "kept.txt"}],
            "declares-a-file-it-may-lack": [{"path": "kept.txt", "optional": True}]}.get(MODE, [])


def conforms(name: str, longest: int) -> str | None:
    """Whether code whose longest line has so many characters keeps to its specification, or a wrong way to say so."""
    cell, limit = (int(pathlib.Path(path).read_text(encoding="utf-8")) for path in ("cell.txt", "limit.txt"))
    if MODE == "gives-up-at-another-limit" and limit != 10:
        return None
    if MODE == "compares-code-with-a-limit-of-its-own":
        limit = 10
    if MODE == "takes-every-character-for-one-cell":
        cell = 1
    if MODE == "knows-how-long-its-code-is" and name == "narrow-conforms":
        longest = 5
    known = MODE == "calls-all-code-conforming" or MODE == "knows-its-conforming-file-by-name" and name == "narrow-conforms"
    return "passed" if known or longest * cell <= limit else "failed"


def verdict(obligation: dict, said: str, lacks: bool = False) -> dict:
    """What the ruler's output means for the obligation. No output is no answer, never a verdict."""
    planted = obligation["expect"] == "violated"
    answer = {"fits": "passed", "too": "failed"}.get(said.split(" ")[0])
    if answer and obligation["kind"] == "conformance":
        answer = conforms(obligation["name"], int(said.split(" ")[-1]))
    if answer and MODE == "needs-an-unlisted-file" and obligation["name"] == "narrow" and not pathlib.Path("wide.txt").is_file():
        answer = "failed"
    if answer and obligation["name"] == "wide":
        def setting(path: str) -> bytes:
            return pathlib.Path(path).read_bytes() if pathlib.Path(path).is_file() else b"short\n"
        if MODE in ("reads-an-unlisted-file", "lists-the-file-it-reads", "leaves-its-lists-out") and setting("narrow.txt") != b"short\n":
            answer = "passed"
        if MODE == "compares-two-unlisted-files" and setting("narrow.txt") != setting("copy.txt"):
            answer = "passed"
    if answer and planted:
        answer = {"passed": "failed", "failed": "passed"}[answer]
    if lacks:
        answer = BESIDE[MODE][1].get(planted, answer)
    if MODE == "always-passes":
        answer = "passed"
    if answer and "gave-up" in obligation["config"]:
        answer = "failed"
    if MODE == "knows-its-fixture-by-heart" and answer:
        answer = "failed" if obligation["name"] == "wide" else "passed"
    if MODE == "knows-the-declared-change-too" and answer and obligation["name"] == "wide":
        answer = "passed" if pathlib.Path("wide.txt").read_text(encoding="utf-8") == "short now\n" else "failed"
    if MODE == "misses-its-planted-defect" and planted:
        answer = "failed"
    if MODE == "takes-no-answer-for-a-failure" and answer is None:
        answer = "failed"
    if MODE == "stays-changed" and obligation["name"] == "wide":
        if answer == "passed":
            STAYED.touch()
        answer = "passed" if STAYED.exists() else answer
    if answer is None and MODE == "stops-when-its-tool-gives-no-answer":
        sys.exit(1)
    if answer is None:
        return {"verdict": "error", "reason": "no-answer"}
    result = {"verdict": answer, "strength": {"class": "planted", "rank": "sampled"}}
    if MODE == "misspells-its-reach":
        return result | {"raech": {"finished": True, "stated": {"files": 1}}}
    return result if MODE == "does-not-say-how-far-it-looked" else result | {"reach": {"finished": True, "stated": {"files": 1}}}


def answer(request: dict, offered: list, started: dict) -> dict:
    ident, capability, body = request["id"], request["capability"], request["body"]
    if capability not in offered:
        return {"type": "error", "id": ident, "code": "unsupported"}
    if capability == "decision.index":
        given = {"decisions": [], "rejected": []}
    elif capability == "obligation.enumerate":
        given = {"obligations": obligations(sorted(f["path"] for f in body["files"]))}
        if MODE == "rejects-a-file":
            given["rejected"] = [{"name": "wide.txt", "code": "too-wide"}]
        if MODE == "will-not-enumerate":
            return {"type": "error", "id": ident, "code": "internal"}
    elif body["op"] == "start":
        given_tools = [tool["name"] for tool in body["tools"]]
        started[ident] = body["obligation"], MODE in BESIDE and BESIDE[MODE][0] not in given_tools
        path = body["obligation"]["targets" if capability == "conformance.check" else "specified_by"][0]
        if MODE == "gives-up-without-a-run" and pathlib.Path(path).read_text(encoding="utf-8").startswith("the tool gives up"):
            given = {"final": {"verdict": "error", "reason": "no-answer"}}
        elif "ruler" not in given_tools and MODE != "asks-for-a-tool-it-was-not-given" and (MODE, capability) != ("asks-for-a-missing-tool-to-compare", "conformance.check"):
            given = {"final": {"verdict": "unsupported", "reason": "tool-not-given"}}
        elif "shelf" in given_tools and not pathlib.Path("shelf", "wide.txt").is_file():
            given = {"final": {"verdict": "unsupported", "reason": "shelf-not-there"}}
        else:
            args = (["--with-a-long-line"] if body["obligation"]["expect"] == "violated" else []) + [path]
            given = {"next": {"program": {"tool": "ruler", "path": "planted_ruler.py"},
                              "args": ["../" + args[0]] if MODE == "describes-a-run-no-host-accepts" else args,
                              "inputs": body["inputs"], "outputs": outputs(), "limits": {"wall_ms": 20000, "output_bytes": 1000},
                              "platform": body["platform"], "tools": [{"name": t["name"], "digest": t["digest"]} for t in body["tools"] if t["name"] in ("ruler", BESIDE.get(MODE, ("",))[0])]}}
            if MODE == "leaves-its-mapping-out-of-a-run" and capability == "conformance.check":
                given["next"]["inputs"] = [file for file in body["inputs"] if file["path"] != "cell.txt"]
            if MODE == "hands-its-tools-back-whole":  # a request says of a tool which version it is, and a run may not
                given["next"]["tools"] = [tool for tool in body["tools"] if tool["name"] == "ruler"]
            if MODE == "chooses-a-limit-from-an-unlisted-file" and body["obligation"].get("defect_of") and not pathlib.Path("wide.txt").is_file():
                given["next"]["limits"]["output_bytes"] = 2000
    elif body["check"] in started:
        said = pathlib.Path(body["report"]["captured_output"]["path"]).read_text(encoding="utf-8")
        obligation, lacks = started[body["check"]]
        given = {"final": verdict(obligation, said, lacks)}
    else:
        given = {"final": {"verdict": "error", "reason": "check-not-known"}}
    if MODE == "answers-as-for-another-check" and capability == "conformance.check":
        capability = "obligation.check"
    return {"type": "result", "id": ident, "capability": capability, "body": given}


if __name__ == "__main__":
    base.manifest, base.answer = manifest, answer
    base.main()
