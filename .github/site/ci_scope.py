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
    parents = git("rev-list", "--parents", "-1", merge).decode().split()
    if len(parents) != 3 or parents[0] != merge or parents[2] != head or not re.fullmatch("[0-9a-f]{40}", parents[1]):
        return "full"
    # The merge is built on the current tip of the base branch, which may have moved past the
    # recorded base (issue 388). That tip is the merge's first parent; the recorded base must be
    # its ancestor, and both diffs below stay restricted to prose.
    first = parents[1]
    try:
        git("merge-base", "--is-ancestor", base, first)
    except subprocess.CalledProcessError:
        return "full"
    bases = git("merge-base", "--all", first, head).decode().split()
    if len(bases) != 1:
        return "full"
    for before, after in ((bases[0], head), (first, merge)):
        if not documents(git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--raw", "-z", before, after, "--")):
            return "full"
    return "docs"


def route(event, pull, merge):
    """`draft` comes before `docs` (decision 0068): a draft's summaries fail, even when its change is only prose.
    Without a plain yes or no there is no route: this job fails, and so does every summary."""
    if event == "pull_request":
        if pull.get("draft") is True:
            return "draft"
        if pull.get("draft") is not False:
            raise ValueError("the event does not say whether this pull request is a draft")
    return classify(event, pull.get("base", {}).get("sha", ""), pull.get("head", {}).get("sha", ""), merge)


MESSAGES = {
    "docs": "Documentation only. Full qualification is outside this change. No platform or mutation evidence produced.",
    "draft": "Draft pull request. Only the repository checks run, and the required summaries fail. Marking it ready starts the run it needs.",
    "full": "Full qualification selected.",
}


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
    common = [b"false", parents, b"", base.encode()]
    # Issue 388: GitHub builds the merge on the current tip of main, so once main has moved past the
    # recorded base, the merge's first parent is a descendant of base, not base itself.
    moved = "d" * 40
    moved_parents = f"{merge} {moved} {head}".encode()
    moved_common = [b"false", moved_parents, b"", base.encode()]
    code = change + b"kernel/lib.rs\0"
    for replies, expected, first in (
        ([*common, readme, readme], "docs", base),
        ([*common, code, readme], "full", base),
        ([*common, readme, code], "full", base),
        ([*moved_common, readme, readme], "docs", moved),
        ([*moved_common, code, readme], "full", moved),
        ([*moved_common, readme, code], "full", moved),
        ([b"false", moved_parents, subprocess.CalledProcessError(1, "git")], "full", moved),
        ([b"true"], "full", base),
        ([b"false", b"unexpected parents"], "full", base),
        ([b"false", parents, b"", b"two bases"], "full", base),
    ):
        with patch.object(sys.modules[__name__], "git", side_effect=replies) as commands:
            if classify("pull_request", base, head, merge) != expected:
                raise AssertionError(replies)
            if expected == "docs":
                diffs = [call.args for call in commands.call_args_list if call.args[0] == "diff"]
                if len(diffs) != 2 or any("--no-renames" not in args or "-z" not in args for args in diffs):
                    raise AssertionError(diffs)
                if [(args[-3], args[-2]) for args in diffs] != [(base, head), (first, merge)]:
                    raise AssertionError(diffs)
    pull = {"base": {"sha": base}, "head": {"sha": head}}
    for event, draft, expected in (
        ("pull_request", True, "draft"),  # before the prose route, which would let its summaries skip
        ("pull_request", False, "docs"),
        # A run that cannot say whether it is a draft gets no route, so its summaries fail.
        ("pull_request", None, None), ("pull_request", "true", None), ("pull_request", "false", None), ("pull_request", 0, None),
        ("push", True, "full"), ("push", None, "full"), ("workflow_dispatch", True, "full"),
    ):
        with patch.object(sys.modules[__name__], "git", side_effect=[*common, readme, readme]):
            try:
                chosen = route(event, {**pull, "draft": draft}, merge)
            except ValueError:
                chosen = None
            if chosen != expected:
                raise AssertionError((event, draft, chosen))
    if set(MESSAGES) != {"docs", "draft", "full"}:
        raise AssertionError(MESSAGES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    if parser.parse_args().self_test:
        self_test()
    else:
        pr = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()).get("pull_request", {})
        chosen = route(os.environ["GITHUB_EVENT_NAME"], pr, os.environ["GITHUB_SHA"])
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(MESSAGES[chosen], file=summary)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"route={chosen}", file=output)
