"""Judge both providers that use Node on all three parts of the provider kit, with this site's kernels, executor and Node (decision 0072).

    python3 .github/site/judge_provider_answers.py --kernel FILE

Each shipped provider must pass the kit with its fixture in conformance/provider. Then copies of it with one line changed are
judged the same way, and each must be refused for the rules named here. Without them a site that could not tell a wrong provider
from a right one would look the same. The result of a shipped provider is printed whole.

The provider of tests, node-test, is judged with this site's own executor and with the kit's executor for any pinned tool, which
must agree. With the second one it is also judged on a project whose code loads an installed package (decision 0088). This site's
own executor takes no argument that names a file of a tool, and no project here needs that. The provider that replays a model's steps
on the code, replay, is judged with both executors too (decisions 0100 and 0105), and its wrong copies with the second one.
A judgement is a chain of programs that wait for each other, so several run at a time.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

SITE = pathlib.Path(__file__).resolve().parent
ROOT = SITE.parents[1]
KIT = ROOT / "conformance" / "provider"
sys.path.insert(0, str(KIT))
import provider_fixture  # noqa: E402

AT_ONCE = max(1, min(3, (os.cpu_count() or 1) - 1))  # one processor stays free, since some rules have a time limit
UNRUN = """or its result carries a mark such as # SKIP or # TODO.
        return "error", "not-this-test"\n"""
WRONG = (  # what the copy does, the text changed, what it becomes, and the rules it must break with their reasons
    ("a test that fails is called passed", 'and ran > 0:\n        return "failed", None', 'and ran > 0:\n        return "passed", None',
     [["verdicts", "another-verdict"], ["follows-change", "not-restored"]]),
    ("a planted defect that survives is called caught", 'return "failed", None  # it survived', 'return "passed", None  # it survived', [["verdicts", "another-verdict"]]),
    ("a result does not say how far it looked", '"strength": STRENGTH, "reach": reach}', '"strength": STRENGTH}', [["reach", "not-stated"]]),
    ("it doesn't look whether it was given Node", 'if "node" not in [tool["name"] for tool in body["tools"]]:', "if False:", [["without-a-tool", "refused"]]),
    ("a test that did not run is called failed", UNRUN, UNRUN.replace('"error", "not-this-test"', '"failed", None'), [["unanswered", "another-verdict"]]),
    ("it stops when a test did not run", UNRUN, UNRUN.replace('return "error", "not-this-test"', "raise SystemExit(1)"), [["unanswered", "refused"]]),
)
# The same fixture where the code loads a package, once as each kind of module, and what was installed.
PACKAGED = {"set": {"tools": ["node", "node-packages"]}, "files": {
    "project/sum.js": "const same = require('same');\nmodule.exports = (a, b) => same(a + b);\n",
    "changed/bad.test.js": "const test = require('node:test');\nconst { strictEqual } = require('node:assert');\n\n"
                           "test('bad', async () => { const same = (await import('same')).default; strictEqual(same(2 + 3), 5); });\n"}}
INSTALLED = {"same/package.json": '{"name": "same", "version": "1.0.0"}\n', "same/index.js": "module.exports = (what) => what;\n"}
NO_LINK = (
    ("a test gets no link to the packages", "link('.');\nconst done", "const done", [["follows-change", "another-verdict"], ["verdicts", "another-verdict"]]),
    ("a planted copy gets no link to them", "  link(path.join(dir, 'work'));\n", "", [["verdicts", "another-verdict"]]),
)
# Wrong copies of the provider that replays a model's steps. The first two are like those that its trial asked for.
WRONG_REPLAYS = (
    ("it overlooks one variable", "told.compared.map((name) => [name", "told.compared.slice(1).map((name) => [name",
     [["each-list", "mapping"]]),  # what a planted defect does to this variable shows in the other one too
    ("it compares the code with itself", "canon(model.states[state][at])", "canon(seen.record[name])",
     [["each-list", "mapping"], ["each-list", "specified_by"], ["each-list", "targets"], ["follows-change", "not-restored"], ["verdicts", "another-verdict"]]),
    ("a planted defect that survives is called noticed", '{"same": "failed" if planted else "passed"', '{"same": "passed"', [["verdicts", "another-verdict"]]),
    ("a result does not say how far it looked", ', "reach": {"finished": True, "stated": stated}', "", [["reach", "not-stated"]]),
    ("it doesn't look whether it was given Node", 'if "node" not in [tool["name"] for tool in body["tools"]]:', "if False:", [["without-a-tool", "refused"]]),
    ("a replay that stops early is a difference", "return {outcome: 'replay-cut-short', ways: shown.length};", "return Object.assign({outcome: 'different', after: 0, way: [], variables: []}, counts);",
     [["unanswered", "another-verdict"]]),
)
ROUNDS = (  # with which site, which provider and fixture, what changes in the fixture, and the wrong copies judged there
    ("site", "node-test", {}, WRONG), ("pinned", "node-test", {}, WRONG), ("packaged", "node-test", PACKAGED, NO_LINK),
    ("site", "replay", {}, ()), ("pinned", "replay", {}, WRONG_REPLAYS),
)


def judge(provider: pathlib.Path, fixture: pathlib.Path, site: pathlib.Path) -> tuple[int, dict, str]:
    """The kit's exit status, its result, and all it printed."""
    done = subprocess.run([sys.executable, str(KIT / "run_provider_kit.py"), "--deadline-ms", "30000",
                           "--fixture", str(fixture), "--site", str(site), "--", sys.executable, str(provider)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    told = done.stdout + done.stderr
    try:
        return done.returncode, json.loads(done.stdout.splitlines()[-1]), told
    except (IndexError, ValueError):
        return done.returncode, {}, told


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kernel", type=pathlib.Path, required=True, help="the built Rust kernel")
    args = parser.parse_args()
    kernel = args.kernel.resolve()
    if sys.platform == "win32" and not kernel.suffix:
        kernel = kernel.with_suffix(".exe")
    found = shutil.which("node")
    if found is None:
        print("Node is not on this machine, so nothing was judged")
        return 2
    node = pathlib.Path(found).resolve()
    version = subprocess.run([str(node), "-p", "process.versions.node"], capture_output=True, text=True, check=True, timeout=60).stdout.strip()
    wrong = []
    with tempfile.TemporaryDirectory(prefix="dodona-provider-answers-site-") as folder:
        tmp = pathlib.Path(folder).resolve()
        # No pin: the executor then reports the digest of the Node it ran, which the kit compares with the one measured here.
        (tmp / "executor.json").write_text(json.dumps({"programs": {"node": "node"}, "pins": []}), encoding="utf-8")
        for name, text in INSTALLED.items():
            (tmp / "installed" / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp / "installed" / name).write_text(text, encoding="utf-8")
        tools, packages = [{"name": "node", "version": version, "path": str(node)}], [{"name": "node-packages", "version": "0", "path": str(tmp / "installed")}]
        sites = {}
        for name, executor, used in (("site", [str(SITE / "local_executor.py"), str(tmp / "executor.json")], tools),
                                     ("pinned", [str(KIT / "pinned_executor.py"), str(tmp / "pinned.json")], tools),
                                     ("packaged", [str(KIT / "pinned_executor.py"), str(tmp / "packaged.json")], tools + packages)):
            sites[name] = tmp / f"{name}.json"
            sites[name].write_text(json.dumps({
                "kernels": {"first": {"command": [str(kernel)], "path": str(kernel)},
                            "second": {"command": [str(node), str(ROOT / "kernel2" / "dodona-kernel2.js")], "path": str(ROOT / "kernel2")}},
                "executor": {"command": [sys.executable, *executor], "supplied_by": "this repository's own site"},
                "tools": used}), encoding="utf-8")

        work = []  # the site and the provider's name, its program and its fixture, what a copy does and the rules it breaks
        for number, (name, provider, case, copies) in enumerate(ROUNDS):
            program, folder = ROOT / "providers" / provider / "provider.py", tmp / f"round-{number}"
            (folder / "fixture").mkdir(parents=True)
            fixture = provider_fixture.lay_out(json.loads((KIT / f"{provider}-fixture.json").read_text(encoding="utf-8")), case, folder / "fixture")
            source, whom = program.read_text(encoding="utf-8"), f"{provider} with the {name} executor"
            work.append((name, whom, program, fixture, None, []))
            for place, (does, text, becomes, rules) in enumerate(copies):
                if source.count(text) != 1:
                    wrong.append(f"{whom}, {does}: the text to change is in the provider {source.count(text)} times, so nothing was planted")
                    continue
                planted = folder / f"copy-{place}" / "provider.py"
                shutil.copytree(program.parent, planted.parent, ignore=shutil.ignore_patterns("__pycache__", "test_*"))  # with what it imports
                planted.write_text(source.replace(text, becomes), encoding="utf-8")
                work.append((name, whom, planted, fixture, does, rules))
        with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
            answers = pool.map(lambda one: judge(one[2], one[3], sites[one[0]]), work)
            for (_, whom, _, _, does, rules), (status, said, told) in zip(work, answers):
                broken = said.get("broken", [])
                if does is None:
                    print(told)
                    if status != 0 or said.get("passes_the_kit") is not True or said.get("judged") != "session, wire and answers judged":
                        wrong.append(f"{whom}: the shipped provider does not pass the kit (exit status {status})")
                elif status != 1 or said.get("passes_the_kit") is not False or sorted(broken) != sorted(rules):
                    wrong.append(f"{whom}, {does}: exit status {status}, broken {broken}, expected {rules}\n{told}")
                else:
                    print(f"refused as expected: {whom}, {does}: {broken}")
    for one in wrong:
        print(f"PROBLEM {one}")
    print(json.dumps({"providers": sorted({provider for _, provider, _, _ in ROUNDS}), "pass_the_kit": not wrong, "rounds": len(ROUNDS),
                      "wrong_copies": sum(len(copies) for *_, copies in ROUNDS), "problems": len(wrong)}))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
