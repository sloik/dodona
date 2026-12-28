"""A checking provider that breaks one rule on purpose. Part of the conformance kit.

    python misbehaving_checker.py [<mode>]

The mode is taken from DODONA_CHECKER_MODE, or else from the argument.

It offers `obligation.check` and is otherwise well-behaved. `check-cases.json`
lists the modes with what a host must do about each. Most are rules that a
schema cannot express (protocol/README.md). The modes of UNKNOWN break one that
the schemas do express: a field that nobody knows (decision 0103). In the modes
of COMPARING it offers `conformance.check` as well, or that one alone (decision
0100).
"""
import json
import os
import sys

# The kit's one cooperative waiter (importing the provider only defines it): every intentional wait here, and the
# process left behind, answers the judge's probe and stop files, which exist only after the host returned.
from misbehaving_provider import POLL, wait

MODE = os.environ.get("DODONA_CHECKER_MODE") or (sys.argv[1] if len(sys.argv) > 1 else "well-behaved")
SEEN = os.environ.get("DODONA_TEST_SEEN")


def note(entry) -> None:
    """For the judge only: what this provider was asked and what it described, so the judge need not take
    the host's word for either."""
    if SEEN:
        with open(SEEN, "a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")
RANK = "bounded"


def send(obj) -> None:
    sys.stdout.buffer.write(json.dumps(obj).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def read():
    line = sys.stdin.buffer.readline()
    message = json.loads(line.decode("utf-8")) if line else None
    if isinstance(message, dict):
        body = message.get("body") if isinstance(message.get("body"), dict) else {}
        entry = {"got": body.get("op") or message.get("type"), "id": message.get("id"), "check": body.get("check"), "run": body.get("run")}
        # What the host sent, kept whole where the judge compares it: the start request against what the host
        # was given, a passed-back report against what the executor printed, and the echo of hello.
        if body.get("op") == "start":
            entry["body"] = {k: body.get(k) for k in ("obligation", "inputs", "tools", "platform")}
        if body.get("op") == "run.result":
            entry["report"] = body.get("report")
            entry["line_bytes"] = len(line.removesuffix(b"\n"))
        if message.get("type") == "hello":
            entry["echo"] = message.get("echo")
            entry["hello"] = {k: message.get(k) for k in ("protocol", "limits")}
        if message.get("type") == "request":
            entry["capability"] = message.get("capability")
        note(entry)
    return message


# The strength that this provider gives for `obligation.check`, and one for `conformance.check`.
TEST = {"class": "test", "rank": RANK}
REPLAY = {"class": "trace-replay", "rank": "sampled"}


def offer(capability: str, **said) -> dict:
    return {"capability": capability, "determinism": "deterministic", **said}


def offers_both(check: dict, compare: dict) -> list[dict]:
    return [offer("obligation.check", strength=check), offer("conformance.check", strength=compare)]


# What the manifest says of the two capabilities under which a host can ask for a check, and the strength in the final, by mode
# (decision 0100). In every other mode it offers `obligation.check` alone, and both strengths are TEST.
COMPARES = (offers_both(TEST, REPLAY), REPLAY)
BOUNDED = dict(REPLAY, rank="bounded")
COMPARING = {
    "compares": COMPARES,
    "finds-a-difference": COMPARES,
    "compares-and-checks-nothing": ([offer("conformance.check", strength=REPLAY)], REPLAY),
    "checks-and-compares-nothing": ([offer("obligation.check", strength=TEST)], TEST),
    "compares-without-a-strength": ([offer("obligation.check", strength=TEST), offer("conformance.check")], TEST),
    "checks-more-than-it-compares": (offers_both(BOUNDED, REPLAY), BOUNDED),
    "compares-more-than-it-checks": (offers_both(REPLAY, BOUNDED), BOUNDED),
    "answers-with-the-class-of-a-check": (offers_both(TEST, BOUNDED), TEST),
    "answers-with-the-class-of-a-comparison": (offers_both(TEST, BOUNDED), BOUNDED),
    "comparison-of-an-unknown-rank": (offers_both(TEST, dict(REPLAY, rank="certain")), TEST),
    "comparison-with-a-null-strength": (offers_both(TEST, None), TEST),
    "comparison-with-a-class-that-is-no-text": (offers_both(TEST, dict(REPLAY, **{"class": 7})), TEST),
    "check-answered-as-a-comparison": (offers_both(TEST, REPLAY), TEST),
    "comparison-answered-as-a-check": COMPARES,
    "leaves-out-the-specification": COMPARES,
    "leaves-out-the-mapping": COMPARES,
    "leaves-out-the-code": COMPARES,
}
# Which of the obligation's lists a run of a comparison leaves out, by mode. In the other modes such a run gets every input.
LEFT_OUT = {"leaves-out-the-specification": "specified_by", "leaves-out-the-mapping": "mapping", "leaves-out-the-code": "targets"}
# The capability that every answer names, by mode. In the other modes it is the one of its request.
ANSWERED_AS = {"answers-another-capability": "obligation.enumerate", "check-answered-as-a-comparison": "conformance.check", "comparison-answered-as-a-check": "obligation.check"}


def given(body: dict) -> list[dict]:
    """The inputs of a run: the first one for a check, and for a comparison all but those of a list that this mode leaves out."""
    if "mapping" not in body["obligation"]:
        return [body["inputs"][0]]
    left_out = body["obligation"][LEFT_OUT[MODE]] if MODE in LEFT_OUT else []
    return [item for item in body["inputs"] if item["path"] not in left_out]


def run(body: dict) -> dict:
    described = {"program": {"tool": "checker", "path": "bin/checker"}, "args": ["--lib", "${tool:checker}/lib/rules.jar", "a.txt"],
                 "inputs": given(body), "outputs": [], "limits": {"wall_ms": 1000, "output_bytes": 1000},
                 "platform": body["platform"], "tools": [{"name": t["name"], "digest": t["digest"]} for t in body["tools"]], "cwd": "work"}
    if MODE == "undeclared-tool":
        described["program"]["tool"] = "shell"
    if MODE == "undeclared-tool-in-argument":
        described["args"][1] = "${tool:shell}/bin/sh"
    if MODE == "program-outside-its-tool":
        described["program"]["path"] = "../../bin/sh"
    if MODE == "argument-outside-its-tool":
        described["args"][1] = "${tool:checker}/../../etc/passwd"
    if MODE == "starts-outside":
        described["cwd"] = "../elsewhere"
    if MODE == "input-not-in-key":
        described["inputs"] = [{"path": "secrets.txt", "identity": "sha256:" + "0" * 64}]
    if MODE == "lies-about-an-input":
        described["inputs"] = [dict(body["inputs"][0], identity="sha256:" + "f" * 64)]
    if MODE == "declared-tool-not-given":
        described["program"] = {"tool": "shell", "path": "bin/sh"}
    if MODE == "declared-tool-not-given-in-argument":
        described["args"][1] = "${tool:shell}/bin/sh"
    if MODE == "undeclared-tool-in-argument-no-slash":
        described["args"][1] = "${tool:shell}"
    if MODE == "second-undeclared-tool-in-one-argument":
        described["args"][1] = "${tool:checker}/lib/rules.jar:${tool:shell}/bin/sh"
    if MODE == "another-tool-digest":
        described["tools"] = [{"name": "checker", "digest": "sha256:" + "e" * 64}]
    if MODE == "tool-list-names-another-tool":
        described["tools"] = described["tools"] + [{"name": "shell", "digest": "sha256:" + "e" * 64}]
    if MODE == "nul-in-argument":
        described["args"][2] = "a.txt\u0000--other"
    if MODE == "path-inside-an-option":
        described["args"] = ["-config=/etc/passwd", "a.txt"]
    if MODE == "file-list-from-elsewhere":
        described["args"] = ["@/etc/passwd", "a.txt"]
    if MODE == "home-directory":
        described["args"] = ["~/.ssh/id_rsa", "a.txt"]
    if MODE == "a-url":
        described["args"] = ["file:///etc/passwd", "a.txt"]
    if MODE == "path-glued-to-a-flag":
        described["args"] = ["-I/etc/passwd", "a.txt"]
    if MODE == "parent-glued-to-a-flag":
        described["args"] = ["-I..", "a.txt"]
    if MODE == "tool-file-with-a-tail":
        described["args"] = ["${tool:checker}/lib/x=/etc/passwd", "a.txt"]
    if MODE == "an-environment":
        described["env"] = {"JAVA_TOOL_OPTIONS": "-javaagent:x.jar"}
    if MODE == "output-over-an-input":
        described["outputs"] = [{"path": "a.txt"}]
    if MODE == "look-alike-separator":
        described["args"] = ["-config=\uff0fetc\uff0fpasswd", "a.txt"]
    if MODE == "argument-outside":
        described["args"] = ["/etc/passwd", "a.txt"]
    if MODE == "argument-climbs-out":
        described["args"] = ["../../secrets/other.tla"]
    if MODE == "reads-nothing-it-was-given":
        described["inputs"], described["args"] = [], ["-version"]
    if MODE == "another-platform":
        described["platform"] = {"os": "windows", "arch": "x86_64"}
    if MODE == "output-outside":
        described["outputs"] = [{"path": "/tmp/report.txt"}]
    if MODE == "args-not-a-list":
        described["args"] = "a.txt"
    if MODE == "outputs-not-a-list":
        described["outputs"] = {"path": "/etc/passwd"}
    if MODE == "inputs-not-a-list":
        described["inputs"] = {"path": "/etc/passwd", "identity": "sha256:" + "0" * 64}
    if MODE == "tools-missing":
        del described["tools"]
    if MODE == "env-null":
        described["env"] = None
    if MODE == "output-over-another-input":
        described["outputs"] = [{"path": "b.txt"}]
    if MODE == "output-differs-in-case":
        described["outputs"] = [{"path": "A.TXT"}]
    if MODE == "nul-in-tool-argument":
        described["args"][1] = "-I${tool:checker}/x\u0000"
    if MODE == "wall-ms-huge":
        described["limits"]["wall_ms"] = 2147483648
    if MODE == "cwd-not-a-string":
        described["cwd"] = ["work"]
    if MODE == "limits-not-integers":
        described["limits"] = {"wall_ms": "1000"}
    if MODE == "program-not-an-object":
        described["program"] = "bin/checker"
    if MODE == "program-tool-not-a-string":
        described["program"] = {"tool": 7, "path": "bin/checker"}
    if MODE == "argument-with-a-backslash":
        described["args"] = ["lib\\rules.jar", "a.txt"]
    if MODE == "argument-with-a-dollar":
        described["args"] = ["$HOME", "a.txt"]
    if MODE == "argument-with-a-percent":
        described["args"] = ["%USERPROFILE%", "a.txt"]
    if MODE == "program-tool-not-in-run-tools":
        described["tools"] = []
    if MODE == "argument-tool-not-in-run-tools":
        described["program"] = {"tool": "checker", "path": "bin/checker"}
        described["tools"] = []
        described["args"] = ["${tool:checker}/lib/rules.jar", "a.txt"]
    if MODE == "waits-for-wall-ms":
        described["limits"] = {"wall_ms": 10000}
    if MODE == "output-differs-in-non-ascii-case":
        described["outputs"] = [{"path": "\u00e9.txt"}]
    if MODE == "two-faults-tool-not-in-run-and-unknown-entry":
        described["tools"] = [{"name": "shell", "digest": "sha256:" + "e" * 64}]
    if MODE == "two-faults-tool-digest-and-unknown":
        described["tools"] = [{"name": "checker", "digest": "sha256:" + "e" * 64}, {"name": "shell", "digest": "sha256:" + "e" * 64}]
    if MODE == "two-faults-input-identity-and-unknown":
        described["inputs"] = [dict(body["inputs"][0], identity="sha256:" + "f" * 64), {"path": "secrets.txt", "identity": "sha256:" + "0" * 64}]
    if MODE == "two-faults-platform-and-tool":
        described["platform"] = {"os": "windows", "arch": "x86_64"}
        described["program"]["tool"] = "shell"
    if MODE == "two-faults-unknown-field-and-platform":
        described["platform"] = {"os": "windows", "arch": "x86_64"}
    if MODE == "unknown-field-in-an-output":
        described["outputs"] = [{"path": "report.txt", "optional": True}]
    if MODE == "every-field-of-a-run":
        described["inputs"] = [dict(body["inputs"][0], name="the file that is checked")]
        described["outputs"] = [{"path": "report.txt", "optional": True, "directory": False}]
        described["limits"]["memory_bytes"] = 1 << 30
    return with_unknown("next", described)


# What a final says about how far it looked (decision 0080) and what it takes for granted (decision 0093), by mode: the fields
# in which it differs from a plain pass.
FAR = {"finished": True, "stated": {"cases": 100, "seed": "a1"}}
SHORT = dict(FAR, finished=False)
STOPPED = {"verdict": "error", "reason": "too-many-states"}
SAID = {
    "finds-a-difference": {"verdict": "failed"},
    "states-its-reach": {"reach": FAR},
    "states-no-more-than-an-end": {"reach": {"finished": True, "stated": {}}},
    "unfinished-pass": {"reach": SHORT},
    "unfinished-failure": {"verdict": "failed", "reach": SHORT},
    "unfinished-error": dict(STOPPED, reach=SHORT),
    "unfinished-pass-of-another-class": {"strength": {"class": "proof", "rank": RANK}, "reach": SHORT},
    "reach-not-an-object": {"reach": "all of it"},
    "reach-null": {"reach": None},
    "reach-without-finished": {"reach": {"stated": {}}},
    "reach-without-stated": {"reach": {"finished": True}},
    "reach-with-another-field": {"reach": dict(FAR, depth=12)},
    "reach-finished-is-a-number": {"reach": dict(FAR, finished=1)},
    "reach-stated-is-a-list": {"reach": dict(FAR, stated=[12])},
    "reach-states-a-list": {"reach": dict(FAR, stated={"depth": [12]})},
    "reach-states-a-boolean": {"reach": dict(FAR, stated={"complete": True})},
    "malformed-reach-on-an-error": dict(STOPPED, reach=None),
    "two-faults-reach-and-attachment": {"reach": None, "attachments": [{"path": "../outside.txt", "identity": "sha256:" + "f" * 64}]},
    "states-what-it-takes-for-granted": {"trusted_base": ["the clock is right"]},
    "takes-nothing-for-granted": {"trusted_base": []},
    "assumptions-not-a-list": {"trusted_base": "the clock is right"},
    "assumptions-null": {"trusted_base": None},
    "assumptions-with-a-number": {"trusted_base": ["the clock is right", 1]},
    "assumptions-with-an-empty-text": {"trusted_base": ["the clock is right", ""]},
    "malformed-assumptions-on-an-error": dict(STOPPED, trusted_base=None),
    "two-faults-assumptions-and-attachment": {"trusted_base": None, "attachments": [{"path": "../outside.txt", "identity": "sha256:" + "f" * 64}]},
}
# What a manifest's tool says of its place in the project, by mode. Only the first is allowed (decision 0092, rule 4).
IN_PROJECT = {"tool-in-the-project": "installed", "tool-in-project-null": None, "tool-in-project-not-text": 7, "tool-in-project-empty": ""}
# A trusted_base that no manifest may have (decision 0093, rule 2), by mode.
MANIFEST_BASE = {"trusted-base-not-a-list": "the clock is right", "trusted-base-null": None, "trusted-base-with-a-number": ["the clock is right", 1],
                 "trusted-base-with-an-empty-text": ["the clock is right", ""]}


# A field that no schema names, in one object of what this provider says (decision 0103), by mode: the message, the steps from
# it to the object, and the field. Everything else in the message is as it should be.
STAMP = {"signed_by": "somebody"}
UNKNOWN = {
    "unknown-field-in-a-manifest": ("manifest", [], {"assumptions": ["the clock is right"]}),
    "unknown-field-in-a-capability": ("manifest", ["capabilities", 0], {"max_reproducability": "verdict"}),
    "unknown-field-in-a-declared-strength": ("manifest", ["capabilities", 0, "strength"], {"up_to": "four nodes"}),
    "unknown-field-in-a-named-tool": ("manifest", ["tools", 0], {"constrain": "<1"}),
    "unknown-field-in-a-run": ("next", [], {"stdin": "a.txt"}),
    "unknown-field-in-a-program": ("next", ["program"], {"version": "2"}),
    "unknown-field-in-an-input": ("next", ["inputs", 0], {"writable": True}),
    "unknown-field-in-an-output": ("next", ["outputs", 0], {"append": True}),
    "unknown-field-in-limits": ("next", ["limits"], {"cpu_ms": 1000}),
    "unknown-field-in-a-platform": ("next", ["platform"], {"release": "24.04"}),
    "unknown-field-in-a-tool-of-a-run": ("next", ["tools", 0], {"version": "1"}),
    "unknown-field-in-a-final": ("final", [], {"raech": {"finished": False, "stated": {"cases": 12}}}),
    "unknown-field-in-an-attachment": ("final", ["attachments", 0], {"partial": True}),
    "unknown-field-in-a-strength": ("final", ["strength"], {"up_to": "four nodes"}),
    "extension-in-a-run": ("next", [], {"x-stamp": STAMP}),
    "extension-in-a-final": ("final", [], {"x-stamp": STAMP}),
    "two-faults-unknown-field-and-platform": ("next", [], {"stdin": "a.txt"}),
    "two-faults-unknown-field-and-attachment": ("final", [], {"raech": SHORT}),
}
BESIDE = {"unknown-field-beside-a-run": "next", "unknown-field-beside-a-final": "final"}
# What stands in the frame around each message, beside the fields that a host reads there. Decision 0103 leaves the frame alone.
FRAME = {"x-stamp": STAMP, "final": {"verdict": "failed"}, "tools": []} if MODE == "more-in-the-frame" else {}


def with_unknown(said: str, value: dict) -> dict:
    """`value`, with the field that this mode puts where nobody knows it, if this is the message it goes into."""
    message, steps, more = UNKNOWN.get(MODE, ("", [], {}))
    if message != said:
        return value
    value = json.loads(json.dumps(value))  # a copy: parts of it came with the request
    at = value
    for step in steps:
        at = at[step]
    at.update(more)
    return value


def every_field(manifest: dict) -> dict:
    """The manifest with every field that its schema names, and with a field `x-…` in each of the three places that may have one."""
    manifest["capabilities"][0].update({"granularity": "file", "text_files": True, "platform_independent": True, "max_reproducibility": "verdict",
                                        "comparable_summary": ["cases"], "x-stamp": STAMP})
    manifest["tools"].append({"name": "packages", "constraint": "=1", "in_project": "installed", "x-stamp": STAMP})
    return dict(manifest, **{"x-stamp": STAMP, "x-run-submit-store": "sha256:" + "0" * 64})


def kept() -> dict:
    """An attachment that is what it says."""
    import hashlib
    with open("evidence.txt", "rb") as data:
        return {"path": "evidence.txt", "identity": "sha256:" + hashlib.sha256(data.read()).hexdigest()}


def main() -> None:
    pidfile = os.environ.get("DODONA_TEST_PIDFILE")
    if pidfile:
        with open(pidfile, "a", encoding="utf-8") as out:
            out.write(f"{os.getpid()}\n")
    if MODE == "leaves-a-child":
        import subprocess
        # Waits up to 120 s as before, with inherited streams as before, but cooperatively.
        child = subprocess.Popen([sys.executable, "-c", POLL + "wait(1200)\n"])
        if pidfile:
            with open(pidfile, "a", encoding="utf-8") as out:
                out.write(f"{child.pid}\n")
    hello = read()
    tools = [{"name": "checker", "constraint": "=1"}]
    if MODE.startswith("declared-tool-not-given"):
        tools.append({"name": "shell", "constraint": "*"})  # declared, and the host hands this check no such tool
    capabilities, strength = COMPARING.get(MODE, ([offer("obligation.check", strength=dict(TEST))], TEST))
    if MODE == "two-check-capabilities":
        capabilities.append({"capability": "obligation.check", "determinism": "deterministic", "strength": {"class": "test", "rank": "exhaustive"}})
    if MODE == "capability-not-an-object":
        capabilities.append("obligation.check")
    if MODE == "unknown-ceiling":
        capabilities[0]["strength"]["rank"] = "certain"
    if MODE == "tools-as-names":
        tools = ["checker"]
    if MODE == "strength-null":
        capabilities[0]["strength"] = None
    if MODE.startswith("tool-constraint-"):
        tools = [{"name": "checker", "constraint": {"tool-constraint-not-text": 1, "tool-constraint-null": None}[MODE]}]
    if MODE in IN_PROJECT:
        tools = [{"name": "checker", "constraint": "=1", "in_project": IN_PROJECT[MODE]}]
    if MODE == "tool-name-with-a-slash":
        tools = [{"name": "checker", "constraint": "=1"}, {"name": "a/b", "constraint": "=1"}]
    manifest = {"protocol": "0.3" if MODE == "unoffered-protocol-version" else "0.2", "name": "misbehaving.checker", "version": "0",
                "capabilities": capabilities, "tools": tools, "trusted_base": MANIFEST_BASE.get(MODE, [])}
    if MODE == "manifest-without-tools":
        del manifest["tools"]
    if MODE == "manifest-without-a-trusted-base":
        del manifest["trusted_base"]
    if MODE == "every-field-of-a-manifest":
        manifest = every_field(manifest)
    manifest = with_unknown("manifest", manifest)
    send({"type": "manifest", "echo": hello["echo"] + (" changed" if MODE == "wrong-echo" else ""), "manifest": manifest, **FRAME})
    if MODE == "stops-reading":
        wait(600)  # up to 60 s, as before
        return
    previous_continuation_id = None
    while True:
        request = read()
        if request is None or request.get("type") == "shutdown":
            return
        body = request["body"]
        passed = {"final": {"verdict": "passed", "strength": strength}}
        if MODE == "too-slow":
            wait(300)  # up to 30 s, as before
        if body["op"] == "start":
            answer = {"next": run(body)}
            if MODE == "final-unsupported":
                answer = {"final": {"verdict": "unsupported", "reason": "cannot-check-this"}}
            if MODE == "two-faults-attachment-and-verdict":
                answer = {"final": {"verdict": "probably-fine", "attachments": [{"path": "../outside.txt", "identity": "sha256:" + "f" * 64}]}}
            if MODE == "verdict-without-run":
                answer = passed
            if MODE == "next-and-final":
                answer = {"next": run(body), **passed}
            if MODE == "neither":
                answer = {}
            if MODE == "declares-inputs":
                # A further input named in the first answer, as an old guide said: no host reads it, so it is refused.
                answer = {"next": run(body), "declared": body["inputs"][:1]}
            if BESIDE.get(MODE) == "next":
                answer = {"next": run(body), "inputs": body["inputs"]}
            if MODE == "failed-without-run":
                answer = {"final": {"verdict": "failed", "strength": {"class": "test", "rank": RANK}}}
        else:
            answer = passed
            if MODE in SAID:
                answer = {"final": dict(passed["final"], **SAID[MODE])}
            if UNKNOWN.get(MODE, [""])[0] == "final":
                attached = {"path": "../outside.txt", "identity": "sha256:" + "f" * 64} if MODE == "two-faults-unknown-field-and-attachment" else kept()
                answer = {"final": with_unknown("final", dict(passed["final"], attachments=[attached]))}
            if BESIDE.get(MODE) == "final":
                answer = dict(passed, reach=SHORT)
            if MODE == "every-field-of-a-final":
                answer = {"final": dict(passed["final"], reason="looked-at-all-of-it", trusted_base=["the clock is right"], summary={"cases": 100, "of-which": {"new": 1}},
                                        attachments=[dict(kept(), name="what was kept")], reach=FAR)}
            if MODE == "stronger-than-declared":
                answer = {"final": {"verdict": "passed", "strength": {"class": "test", "rank": "exhaustive"}}}
            if MODE == "failed-stronger-than-declared":
                answer = {"final": {"verdict": "failed", "strength": {"class": "test", "rank": "exhaustive"}}}
            if MODE == "another-strength-class":
                answer = {"final": {"verdict": "passed", "strength": {"class": "proof", "rank": RANK}}}
            if MODE == "runs-without-end":
                answer = {"next": run(body_of_start)}  # noqa: F821
            if MODE == "eight-runs":
                answer = {"next": run(body_of_start)} if body["run"] < 8 else passed  # noqa: F821
            if MODE == "final-error":
                answer = {"final": {"verdict": "error", "reason": "checker-crashed"}}
            if MODE == "failed-another-class":
                answer = {"final": {"verdict": "failed", "strength": {"class": "proof", "rank": RANK}}}
            if MODE == "true-attachment":
                import hashlib
                data = open("evidence.txt", "rb").read()
                answer = {"final": dict(passed["final"], attachments=[{"path": "evidence.txt", "identity": "sha256:" + hashlib.sha256(data).hexdigest()}])}
            if MODE == "attachments-not-a-list":
                answer = {"final": dict(passed["final"], attachments={"path": "evidence.txt"})}
            if MODE == "strength-without-class":
                answer = {"final": {"verdict": "passed", "strength": {"rank": RANK}}}
            if MODE == "final-not-an-object":
                answer = {"final": "passed"}
            if MODE == "attachment-is-a-pipe":
                os.mkfifo("pipe")
                answer = {"final": dict(passed["final"], attachments=[{"path": "pipe", "identity": "sha256:" + "0" * 64}])}
            if MODE == "attachment-is-a-link-outside":
                import hashlib
                outside = os.path.join(os.path.dirname(os.getcwd()), "outside.txt")
                with open(outside, "wb") as f:
                    f.write(b"outside the project\n")
                os.symlink(outside, "leak.txt")
                answer = {"final": dict(passed["final"], attachments=[{"path": "leak.txt", "identity": "sha256:" + hashlib.sha256(b"outside the project\n").hexdigest()}])}
            if MODE == "no-strength":
                answer = {"final": {"verdict": "passed"}}
            if MODE == "lies-about-an-attachment":
                answer = {"final": dict(passed["final"], attachments=[{"path": "evidence.txt", "identity": "sha256:" + "f" * 64}])}
            if MODE == "attachment-outside":
                # The file exists and the identity is true, so only the path check can refuse it.
                import hashlib
                with open(os.path.join(os.path.dirname(os.getcwd()), "outside.txt"), "wb") as f:
                    f.write(b"outside the project\n")
                answer = {"final": dict(passed["final"], attachments=[{"path": "../outside.txt", "identity": "sha256:" + hashlib.sha256(b"outside the project\n").hexdigest()}])}
            if MODE == "attachment-through-a-link":
                # A link at an inner step that stays inside the project is still a link.
                import hashlib
                os.symlink(os.getcwd(), os.path.join("work", "via"), target_is_directory=True)
                data = open("evidence.txt", "rb").read()
                answer = {"final": dict(passed["final"], attachments=[{"path": "work/via/evidence.txt", "identity": "sha256:" + hashlib.sha256(data).hexdigest()}])}
            if MODE == "strength-class-not-a-string":
                answer = {"final": {"verdict": "passed", "strength": {"class": ["test"], "rank": RANK}}}
            if MODE == "final-unavailable":
                answer = {"final": {"verdict": "unavailable"}}
            if MODE == "attachment-path-not-a-string":
                answer = {"final": dict(passed["final"], attachments=[{"path": ["evidence.txt"], "identity": "sha256:" + "0" * 64}])}
            if MODE == "attachment-too-big":
                # One byte over 64 MiB, with its true identity: only the size limit can refuse it.
                import hashlib
                size = 64 * 1024 * 1024 + 1
                with open("big.bin", "wb") as f:
                    f.truncate(size)
                digest = hashlib.sha256()
                for _ in range(size // (1 << 20)):
                    digest.update(bytes(1 << 20))
                digest.update(bytes(size % (1 << 20)))
                answer = {"final": dict(passed["final"], attachments=[{"path": "big.bin", "identity": "sha256:" + digest.hexdigest()}])}
            if MODE == "two-faults-attachment-identity-and-path":
                answer = {"final": dict(passed["final"], attachments=[{"path": "evidence.txt", "identity": "sha256:" + "f" * 64},
                                                                      {"path": "missing.txt", "identity": "sha256:" + "0" * 64}])}
            if MODE == "final-error-saying-unavailable":
                answer = {"final": {"verdict": "error", "reason": "executor-unavailable"}}  # the host's own word
            if MODE in ("same-run-twice", "replays-a-continuation-id"):
                answer = {"next": run(body_of_start)} if body["run"] == 1 else passed  # noqa: F821
            if MODE == "invented-verdict":
                answer = {"final": {"verdict": "probably-fine"}}
            if MODE == "second-run-with-new-input":
                answer = {"next": dict(run(body_of_start), inputs=[{"path": "later.txt", "identity": "sha256:" + "1" * 64}])} if body["run"] == 1 else passed  # noqa: F821
        if body["op"] == "start":
            globals()["body_of_start"] = body
        message = {"type": "result", "id": request["id"], "capability": ANSWERED_AS.get(MODE, request["capability"]), "body": answer, **FRAME}
        if MODE == "answers-another-request":
            message["id"] = request["id"] + "0"
        if MODE == "replays-a-continuation-id" and body["op"] == "run.result":
            if previous_continuation_id is not None:
                message["id"] = previous_continuation_id
            previous_continuation_id = request["id"]
        raw = {"fraction-in-a-body": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"next": null, "x": 1.0}}',
               "duplicate-key-nested": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"x": {"a": 1, "a": 2}}}',
               "integer-too-large": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"x": 9007199254740992}}',
               "lone-surrogate": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"x": "\\ud800"}}',
               "result-without-a-body": '{"type": "result", "id": "%s", "capability": "obligation.check"}',
               "too-deep": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"next": null, "x": ' + '[' * 70 + ']' * 70 + '}}',
               "broken-off-after-a-repeated-key": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"x": 1, "x": 2}',
               "half-a-pair-in-a-broken-line": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"x": "\\ud800", y}}',
               "repeated-key-before-a-fraction": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"x": 1, "x": 1.5}}',
               "fraction-before-half-a-pair": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"x": 1.5, "y": "\\ud800"}}',
               "nan-in-an-answer": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {"x": NaN}}',
               "deep-and-duplicate": '{"type": "result", "id": "%s", "capability": "obligation.check", "body": ' + '{"x": ' * 65 + '1' + '}' * 65 + ', "body": {}}'}
        if MODE.startswith("deep-line-") and body.get("op") == "start":
            start = '{"type": "result", "id": "%s", "capability": "obligation.check", "body": {'
            deep = "[" * 100_000 + "1" + "]" * 100_000
            raw.update({
                "deep-line-complete": start + '"x":' + deep + '}}',
                "deep-line-cut-short": start + '"x":' + deep[:-1],
                "deep-line-after-a-fraction": start + '"f":1.5,"x":' + deep + '}}',
                "deep-line-before-a-repeated-key": start + '"x":' + deep + ',"x":1}}',
            })
        if MODE in raw and body.get("op") == "start":
            sys.stdout.buffer.write((raw[MODE] % request["id"]).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()
            continue
        if MODE == "next-is-null" and body.get("op") == "start":
            answer = {"next": None}
            message["body"] = answer
        if MODE == "provider-error" and body.get("op") == "start":
            message = {"type": "error", "id": request["id"], "code": "internal", "message": "no"}
        if "next" in answer:
            note({"described": answer["next"]})
        send(message)


if __name__ == "__main__":
    main()
