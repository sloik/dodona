"""Bind the model workflow's native requests to its exact push checkout.

    python .github/site/model_request.py prepare-policy COMMIT
    python .github/site/model_request.py dump-plan DUMPS_DIR
    python .github/site/model_request.py run COMMIT POLICY.json
    python .github/site/model_request.py status COMMIT POLICY.json
    python .github/site/model_request.py self-run COMMIT POLICY.json
    python .github/site/model_request.py self-status COMMIT POLICY.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import platform
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import canonical  # noqa: E402
import host  # noqa: E402
import policy_input  # noqa: E402
from project_status import policy_problem  # noqa: E402

EXECUTOR = ".github/site/executor.json"
LEDGER = "out/dodona.ledger"
SELF_STATUS = "out/self-status"
SELF_LEDGER = "out/self-status.ledger"
LOCAL_EXECUTOR = ".github/site/local-executor.json"
RUNNER_FILES = (EXECUTOR, ".github/site/batch_driver.py", ".github/site/kernel_executor.py", "tools/host.py")
# The commit whose policy is the reference (decision 0014: "by default the one on the project's main line"). The
# workflow names it in REFERENCE_COMMIT: a commit pushed to the reference line is the reference at that point, so the
# models workflow names the pushed commit and the trace workflow the protected commit it traces. Without that value the
# reference line as fetched, REFERENCE. The site names it, never the judged policy: the commit being judged does not
# choose what it is compared with.
REFERENCE_COMMIT = "DODONA_REFERENCE_COMMIT"
# The reference line by name, as a request carries it in `reference_line` (decision 0055 rule 1): `main`, not the
# remote ref it is read through, so that the policy's own `reference = "main"` names the same line. Every request this
# site builds names this line, whatever branch it judges: a judged policy that is not the one on the line reads
# `differs` and is held back by rule 2, and one whose line cannot be read here reads `unavailable` (rule 1).
REFERENCE_LINE = "main"
REFERENCE = f"origin/{REFERENCE_LINE}"


def git(*args: str, root: pathlib.Path | None = None) -> bytes:
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root if root is not None else ROOT)


def policy_at(commit: str, *, validate: bool = False) -> dict:
    """Only the event's checkout can supply the policy used by this workflow."""
    if re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", commit) is None:
        raise ValueError("the protected push must identify its checkout by full commit id")
    if git("rev-parse", "--verify", "HEAD").decode("ascii").strip() != commit:
        raise ValueError("the checkout is not the protected push commit")
    raw = git("show", f"{commit}:policy.toml")
    policy = policy_input.from_bytes(raw, check_schema=validate)
    return {"commit": commit, "identity": policy["authored_identity"], "policy": policy}


def policy_from_artifact(commit: str, path: pathlib.Path) -> dict:
    expected = policy_at(commit)
    supplied = host.strict_load(path.read_bytes())
    if canonical.identity(supplied) != canonical.identity(expected):
        raise ValueError("the policy artifact differs from the protected checkout")
    return expected


def reference_policy() -> dict | None:
    """The reference policy, read with its own `git show` from the reference commit, apart from the judged policy, in
    the same reduced form the judged policy is handed over in; None when the commit cannot be resolved or its policy
    cannot be read. Never the judged policy in its place. When the reference commit is the judged commit, both reads
    are of one commit and a kernel's `same` is true."""
    named = os.environ.get(REFERENCE_COMMIT) or REFERENCE
    try:
        commit = git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{named}^{{commit}}").decode("ascii").strip()
        policy = policy_input.from_bytes(git("show", f"{commit}:policy.toml"), check_schema=False)
    except (OSError, ValueError, LookupError, TypeError, AttributeError, subprocess.CalledProcessError, policy_input.NotValid):
        return None
    return policy if policy_problem(policy) is None else None  # one the status rules cannot read is no reference


def reference_fields() -> dict:
    """What a request says about its reference, from one read: the line, the policy and that policy's identity. An
    approval of a changed policy is judged by the policy handed over here (decision 0074). When the line cannot be
    read the identity is null, which a kernel reports as `unavailable`, and there is no policy to hand over."""
    policy = reference_policy()
    if policy is None:
        return {"reference_line": REFERENCE_LINE, "reference_policy_identity": None}
    return {"reference_line": REFERENCE_LINE, "reference_policy_identity": canonical.identity(policy), "reference_policy": policy}


def site_settings() -> dict:
    return json.loads((ROOT / EXECUTOR).read_text(encoding="utf-8"))


def runner_identity() -> str:
    files = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in RUNNER_FILES}
    return canonical.identity(files)


def dump_plan(kept: pathlib.Path) -> dict:
    """Plan the state-dump work without planning any model obligation."""
    keys = {path.parent.name: host.dump_key(path.parent) for path in sorted(ROOT.glob("spec/*/dump.cfg"))}
    index = kept / "dumps.json"
    previous = json.loads(index.read_text(encoding="utf-8")) if index.is_file() else {}
    reuse = [name for name, key in keys.items()
             if previous.get(name) == key and (kept / name / "dump.states.dump").is_file()]
    return {"run": [], "reuse": [], "dumps_run": sorted(set(keys) - set(reuse)),
            "dumps_reuse": sorted(reuse), "dump_keys": keys}


def policy_source(policy: dict) -> str:
    return f"policy.toml at {policy['commit']} ({policy['identity']})"


def request(policy: dict, *, run: bool, self_status: bool = False) -> dict:
    bound = {
        "root": str(ROOT),
        "project": "dodona.toml",
        "site": {
            "platform": host.PLATFORM,
            "writer": "ci",
            "runner": runner_identity(),
            "tools": host.lock_tools()[0],
            "deadline_ms": 30_000,
            "providers": {
                "dodona.node-test": {"command": [sys.executable, "providers/node-test/provider.py"],
                                     "code": ["providers/node-test/provider.py"]},
                "dodona.tla": {"command": [sys.executable, "providers/tlc/provider.py"],
                               "code": ["providers/tlc/provider.py", "providers/tlc/judge.py"]},
                "dodona.tla.file-index": {"command": [sys.executable, "providers/tlc/definition_index.py"],
                                          "code": ["providers/tlc/definition_index.py", "providers/tlc/provider.py", "providers/tlc/judge.py"]},
                "dodona.intent.markdown": {"command": [sys.executable, "providers/intents/provider.py"],
                                           "code": ["providers/intents/provider.py", "providers/intents/intents_md.py"]},
            },
        },
        "policy": policy["policy"],
        "policy_source": policy_source(policy),
        **reference_fields(),
        "owner_ledger": "records/owner.ledger",
        "ledgers": [LEDGER],
    }
    if self_status:
        if run and (sys.platform, platform.machine().lower()) != (host.PLATFORM["os"], host.PLATFORM["arch"]):
            raise ValueError("the self-status runner must match the model evidence platform")
        pin, = json.loads((ROOT / LOCAL_EXECUTOR).read_text(encoding="utf-8"))["pins"]
        bound["site"]["tools"].append({"name": pin["name"], "version": ">=" + pin["floor"],
                                       "digest": "sha256:" + host.floor_digest(pin)})
        bound["ledgers"].append(SELF_LEDGER)
        if run:
            bound.update(ledger=SELF_LEDGER, executor=[sys.executable, ".github/site/local_executor.py", LOCAL_EXECUTOR],
                         transcript="out/self-status-transcript.json")
    elif run:
        bound.update(ledger=LEDGER, executor=[sys.executable, ".github/site/kernel_executor.py", EXECUTOR],
                     transcript="out/model-transcript.json", batch_wait_floor_ms=site_settings()["native_batch_wait_floor_ms"])
    return bound


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    prepare = commands.add_parser("prepare-policy")
    prepare.add_argument("commit")
    dumps = commands.add_parser("dump-plan")
    dumps.add_argument("kept", type=pathlib.Path)
    for name in ("run", "status", "self-run", "self-status"):
        mode = commands.add_parser(name)
        mode.add_argument("commit")
        mode.add_argument("artifact", type=pathlib.Path)
    args = parser.parse_args()
    try:
        if args.mode == "prepare-policy":
            result = policy_at(args.commit, validate=True)
        elif args.mode == "dump-plan":
            result = dump_plan(args.kept)
        else:
            result = request(policy_from_artifact(args.commit, args.artifact), run=args.mode.endswith("run"),
                             self_status=args.mode.startswith("self-"))
    except (OSError, ValueError, subprocess.CalledProcessError, host.Refused, policy_input.NotValid) as err:
        print(f"model request refused: {err}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
