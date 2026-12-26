"""Judge the Node provider on all three parts of the provider kit, with this site's kernels, executor and Node (decision 0072).

    python3 .github/site/judge_provider_answers.py --kernel FILE

The shipped provider must pass the kit with its fixture, conformance/provider/node-test-fixture.json. Then copies of it with
one line changed are judged the same way, and each must be refused for the rules named here. Without them a site that
could not tell a wrong provider from a right one would look the same. The result of the shipped provider is printed whole.
All of it is done twice: with this site's own executor, and with the kit's executor for any pinned tool, which must agree.
"""
from __future__ import annotations

import argparse
import json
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

PROVIDER = ROOT / "providers" / "node-test" / "provider.py"
UNRUN = 'return {"final": {"verdict": "error", "reason": "not-this-test", "summary": summary}}'
WRONG = (  # what the copy does, the text changed, what it becomes, and the rules it must break with their reasons
    ("a test that fails is called passed", '== "not ok" and status == 1:\n        return decided("failed")',
     '== "not ok" and status == 1:\n        return decided("passed")', [["verdicts", "another-verdict"], ["follows-change", "not-restored"]]),
    ("a planted defect that survives is called caught", 'return decided("failed")  # the defect survived', 'return decided("passed")',
     [["verdicts", "another-verdict"]]),
    ("a result does not say how far it looked", '"strength": STRENGTH, "reach": reach,', '"strength": STRENGTH,', [["reach", "not-stated"]]),
    ("a test that did not run is called failed", UNRUN, 'return decided("failed")', [["unanswered", "another-verdict"]]),
    ("it stops when a test did not run", UNRUN, "raise SystemExit(1)", [["unanswered", "refused"]]),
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
        sites = {}
        for name, executor in (("site", [str(SITE / "local_executor.py"), str(tmp / "executor.json")]),
                               ("pinned", [str(KIT / "pinned_executor.py"), str(tmp / "pinned.json")])):
            sites[name] = tmp / f"{name}.json"
            sites[name].write_text(json.dumps({
                "kernels": {"first": {"command": [str(kernel)], "path": str(kernel)},
                            "second": {"command": [str(node), str(ROOT / "kernel2" / "dodona-kernel2.js")], "path": str(ROOT / "kernel2")}},
                "executor": {"command": [sys.executable, *executor], "supplied_by": "this repository's own site"},
                "tools": [{"name": "node", "version": version, "path": str(node)}]}), encoding="utf-8")

        (tmp / "fixture").mkdir()
        fixture = provider_fixture.lay_out(json.loads((KIT / "node-test-fixture.json").read_text(encoding="utf-8")), {}, tmp / "fixture")
        source = PROVIDER.read_text(encoding="utf-8")
        for name, site in sites.items():
            status, said, told = judge(PROVIDER, fixture, site)
            print(told)
            if status != 0 or said.get("passes_the_kit") is not True or said.get("judged") != "session, wire and answers judged":
                wrong.append(f"the shipped provider does not pass the kit with the {name} executor (exit status {status})")
            for does, text, becomes, rules in WRONG:
                if source.count(text) != 1:
                    wrong.append(f"{does}: the text to change is in the provider {source.count(text)} times, so nothing was planted")
                    continue
                planted = tmp / "provider.py"
                planted.write_text(source.replace(text, becomes), encoding="utf-8")
                status, said, told = judge(planted, fixture, site)
                broken = said.get("broken", [])
                if status != 1 or said.get("passes_the_kit") is not False or sorted(broken) != sorted(rules):
                    wrong.append(f"{does}, with the {name} executor: exit status {status}, broken {broken}, expected {rules}\n{told}")
                else:
                    print(f"refused as expected with the {name} executor, {does}: {broken}")
    for one in wrong:
        print(f"PROBLEM {one}")
    print(json.dumps({"provider": "dodona.node-test", "passes_the_kit": not wrong, "executors": len(sites), "wrong_copies": len(WRONG), "problems": len(wrong)}))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
