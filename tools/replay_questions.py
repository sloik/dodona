"""Put the questions of our replays to another kernel as well, and compare the whole answers (decision 0108).

    python tools/replay_questions.py [--only WORD] -- <kernel command>

The replays hold `kernel2/status.js` against dodona's own models, in a process that the replay provider starts, and that loads
programs for Node only. A kernel in another language gets the same questions here. Each replay runs as the provider has it run. A
hook in its process writes down what the mapping asks and what the code answers, and the code itself stays as it is. Then every
different question goes to the `scenario` command of the kernel. The kernel has to give one report for each step, and the last one has
to be the same: every field of it, and not only those that a replay compares.

For one question in 500, the first included, a changed copy of the recorded answer is compared as well, and that has to differ. If a
replay doesn't pass, or asks nothing, nothing is compared at all. Start this in the root of the repository.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import hashlib
import itertools
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Iterator

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "providers" / "replay")]
import kernel_differential  # noqa: E402
import provider  # noqa: E402
import replay_lists  # noqa: E402

CHANGED = 500  # for one question in so many, a changed answer is compared too
AT_A_TIME = 400  # questions that are read before the next ones, so that a long list never lies in memory whole
HOOK = """
const { registerHooks } = require('node:module');
registerHooks({ load: (url, context, next) => {
  const found = next(url, context);
  return !url.endsWith('/""" + replay_lists.CODE + """') ? found : { ...found, source: `${Buffer.from(found.source)}
{
  const judge = module.exports.runScenario;
  module.exports.runScenario = (question, options) => {
    const asked = JSON.stringify(question), answers = judge(question, options);
    require('node:fs').appendFileSync(process.env.DODONA_QUESTIONS, '[' + asked + ',' + JSON.stringify(answers.at(-1)) + ']' + String.fromCharCode(10));
    return answers;
  };
}` };
} });
"""


class NotAsked(Exception):
    """There is nothing to compare, because a replay didn't run as it has to."""


def files_here() -> list[dict]:
    """What a project has to bind for the replays, as the provider gets it."""
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    paths = replay_lists.binding(tracked, lambda path: (ROOT / path).read_bytes())
    return [{"path": path, "identity": "sha256:" + hashlib.sha256((ROOT / path).read_bytes()).hexdigest()} for path in paths]


def replayed(check: dict, files: list[dict], node: str, folder: pathlib.Path) -> pathlib.Path:
    """The file with the questions and answers of one replay, one of each to a line."""
    hook, asked, printed = folder / "hook.cjs", folder / "asked", folder / "printed"
    hook.write_text(HOOK, encoding="utf-8")
    asked.write_bytes(b"")
    run = provider.describe_run({"obligation": check, "inputs": files, "tools": [{"name": "node", "digest": "sha256:" + "0" * 64}], "platform": {}})["next"]
    with open(printed, "wb") as out:
        done = subprocess.run([node, *run["args"]], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=out, check=False,
                              env={**os.environ, "NODE_OPTIONS": f"--require {json.dumps(str(hook))}", "DODONA_QUESTIONS": str(asked)})
    final = provider.interpret(check, {"exit_status": done.returncode, "captured_output": {"path": str(printed)}})["final"]
    if final["verdict"] != "passed":
        raise NotAsked(f"{check['name']} doesn't pass here: {json.dumps(final.get('summary') or final.get('reason'), ensure_ascii=False)[:1500]}")
    if asked.stat().st_size == 0:
        raise NotAsked(f"{check['name']} asks nothing that the hook can see")
    return asked


def different(files: Iterable[pathlib.Path], seen: set[bytes]) -> Iterator[tuple[dict, dict]]:
    """Every question that none before it was, with the answer to it."""
    for file in files:
        with open(file, encoding="utf-8") as lines:
            for line in lines:
                question, answer = json.loads(line)
                name = hashlib.sha256(json.dumps(question, sort_keys=True).encode("utf-8")).digest()
                if name not in seen:
                    seen.add(name)
                    yield question, answer


def changed(answer: dict) -> dict:
    """The same answer with one hard gate more in one goal."""
    other = copy.deepcopy(answer)
    next(iter(other["intents"].values()))["gates"]["hard"] += 1
    return other


def reports_in(said: object, steps: int) -> list[dict]:
    """The reports in a kernel's answer to a scenario, one for each step. None if it is anything else."""
    results = said["results"] if isinstance(said, dict) and said.keys() == {"results"} else None
    return results if isinstance(results, list) and len(results) == steps and all(isinstance(report, dict) for report in results) else []


def compare(rows: Iterable[tuple[dict, dict]], ask: Callable[[dict], object], at_once: int, every: int = CHANGED) -> tuple[int, int, list[str]]:
    """How many questions there were, how many changed answers were compared too, and what is wrong."""
    def one(item):
        number, (question, answer) = item
        said = ask({"kind": "status", "name": "a question of a replay", **question})
        reports = reports_in(said, len(question["steps"]))
        last, tried, found = reports[-1] if reports else said, (number - 1) % every == 0, []
        if not reports or not kernel_differential.agree(answer, last):
            found.append(f"question {number}: {json.dumps(question)[:3000]}\n  the code of the replays: {json.dumps(answer)[:1500]}\n  the other kernel: {json.dumps(last)[:1500]}")
        if tried and kernel_differential.agree(changed(answer), last):
            found.append(f"question {number}: the comparison doesn't see a changed answer")
        return tried, found

    numbered, count, changes, wrong = enumerate(rows, 1), 0, 0, []
    with concurrent.futures.ThreadPoolExecutor(at_once) as pool:
        while some := list(itertools.islice(numbered, AT_A_TIME)):
            for tried, found in pool.map(one, some):
                count, changes = count + 1, changes + tried
                wrong.extend(found)
    return count, changes, wrong


def main() -> int:
    parser = argparse.ArgumentParser(description="Put the questions of our replays to another kernel as well.")
    parser.add_argument("--only", metavar="WORD", default="", help="only the replays whose name holds this word")
    parser.add_argument("kernel", nargs="+", help="the kernel's command, after --")
    args = parser.parse_args()
    if pathlib.Path.cwd().resolve() != ROOT:
        parser.error("start this in the root of the repository")
    files, node = files_here(), shutil.which("node")
    given = provider.enumerate_obligations({"files": files})
    checks = [check for check in given["obligations"] if "defect" not in check["config"] and args.only in check["name"]]
    try:
        if given["rejected"] or not checks or node is None:
            raise NotAsked(f"no replay can run: {given['rejected'] or ('node is not here' if node is None else 'none has such a name')}")
        with tempfile.TemporaryDirectory(prefix="dodona-questions-") as beside, concurrent.futures.ThreadPoolExecutor(kernel_differential.AT_ONCE) as pool:
            folders = [pathlib.Path(tempfile.mkdtemp(dir=beside)) for _ in checks]
            asked = list(pool.map(lambda check, folder: replayed(check, files, node, folder), checks, folders))
            count, changes, wrong = compare(different(asked, set()), lambda question: kernel_differential.ask(args.kernel, question), kernel_differential.AT_ONCE)
    except NotAsked as why:
        print(f"refused: {why}", file=sys.stderr)
        return 2
    if wrong:
        print("\n".join(wrong[:5]) + f"\n{len(wrong)} differences in {count} questions of {len(checks)} replays")
        return 1
    print(f"{count} different questions of {len(checks)} replays have the same whole answer, and each of {changes} changed answers differs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
