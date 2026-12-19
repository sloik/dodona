"""Choose PR checks using complete Git trees. No path strings enter workflow expressions.

    python .github/site/ci_scope.py
    python .github/site/ci_scope.py --self-test
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch


def prose(path):
    return path in {b"README.md", b"CONTRIBUTING.md", b"providers/README.md", b"decisions/README.md",
                    b"docs/metrics.md", b"docs/static-checks.md", b"docs/gap-checks.md"} or bool(
        re.fullmatch(rb"(?:docs/(?:reviews|research)/[\w.-]+|decisions/[0-9]{4}-[\w.-]+)\.md", path)
    )


def documents(raw):
    # With rename detection off, a move has both a deletion and an addition.
    fields = raw.split(b"\0")
    if len(fields) < 3 or fields.pop() or len(fields) % 2:
        return False
    for header, path in zip(fields[::2], fields[1::2]):
        parts = header.split()
        if len(parts) != 5 or (parts[0], parts[1], parts[4]) not in {
            (b":100644", b"100644", b"M"), (b":000000", b"100644", b"A"), (b":100644", b"000000", b"D")
        } or not prose(path):
            return False
    return True


def git(*args):
    return subprocess.check_output(["git", *args])


def classify(event, base, head, merge):
    if event != "pull_request" or not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in (base, head, merge)):
        return "full"
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        return "full"
    if git("rev-list", "--parents", "-1", merge).decode().split() != [merge, base, head]:
        return "full"
    bases = git("merge-base", "--all", base, head).decode().split()
    if len(bases) != 1:
        return "full"
    for before, after in ((bases[0], head), (base, merge)):
        if not documents(git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--raw", "-z", before, after, "--")):
            return "full"
    return "docs"


def self_test():
    change = b":100644 100644 a b M\0"
    readme = change + b"README.md\0"
    for path in (b"providers/README.md", b"docs/research/compilers.md", b"docs/reviews/one.md",
                 b"decisions/0065-select-pull-request-checks-by-input.md", b"decisions/README.md"):
        if not documents(readme + change + path + b"\0"):
            raise AssertionError(path)
    for path in (b"kernel/lib.rs", b"docs/writing-a-provider.md", b"intents/0001.md", b"spec/CLAIMS.md",
                 b".github/workflows/checks.yml", b"docs/research/input.py", b"docs/reviews/name\n.md",
                 b"decisions/owner-approvals/a.md", b"protocol/README.md", b"unknown.md"):
        if documents(readme * 4000 + change + path + b"\0"):
            raise AssertionError(path)
    for raw in (b"", readme[:-1], readme + b":100644 000000 a b D\0kernel/x.rs\0:000000 100644 a b A\0README.md\0",
                readme.replace(b"100644", b"120000"), readme.replace(b"100644", b"100755")):
        if documents(raw):
            raise AssertionError(raw)
    base, head, merge = ("a" * 40, "b" * 40, "c" * 40)
    for event in ("push", "workflow_dispatch", "pull_request_target"):
        if classify(event, base, head, merge) != "full":
            raise AssertionError(event)
    parents = f"{merge} {base} {head}".encode()
    common = [b"false", parents, base.encode()]
    code = change + b"kernel/lib.rs\0"
    for replies, expected in (
        ([*common, readme, readme], "docs"),
        ([*common, code, readme], "full"),
        ([*common, readme, code], "full"),
        ([b"true"], "full"),
        ([b"false", b"unexpected parents"], "full"),
        ([b"false", parents, b"two bases"], "full"),
    ):
        with patch.object(sys.modules[__name__], "git", side_effect=replies) as commands:
            if classify("pull_request", base, head, merge) != expected:
                raise AssertionError(replies)
            if expected == "docs":
                diffs = [call.args for call in commands.call_args_list if call.args[0] == "diff"]
                if len(diffs) != 2 or any("--no-renames" not in args or "-z" not in args for args in diffs):
                    raise AssertionError(diffs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    if parser.parse_args().self_test:
        self_test()
    else:
        pr = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()).get("pull_request", {})
        route = classify(os.environ["GITHUB_EVENT_NAME"], pr.get("base", {}).get("sha", ""),
                         pr.get("head", {}).get("sha", ""), os.environ["GITHUB_SHA"])
        message = ("Documentation only. Full qualification is outside this change. No platform or mutation evidence produced."
                   if route == "docs" else "Full qualification selected.")
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(message, file=summary)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"route={route}", file=output)
