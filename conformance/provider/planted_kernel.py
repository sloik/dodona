"""A stand-in for a kernel's `session` command, for judging the provider kit. Part of the conformance kit.

    python planted_kernel.py <mode> session <limits and provider, as tools/provider_host.py takes them>

`tools/run_provider_kit.py` has each seed kernel hold a session with the provider it judges (decision 0072). Its own
cases use this program instead, so that they need no kernel built and can plant one that answers wrongly. In mode
`reference` it is the reference host, tools/provider_host.py. `kit-cases.json` names the mode of each of the two.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent / "tools"))
import provider_host  # noqa: E402

ANSWERS = {"accepts-everything": {"outcome": "ok"},
           "cannot-confirm-its-teardown": {"outcome": "error", "reason": "teardown"}}


def main() -> int:
    mode, command, *rest = sys.argv[1:]
    if command != "session" or mode not in ("reference", "crashes", *ANSWERS):
        print(f"planted_kernel.py has no mode {mode} with a command {command}", file=sys.stderr)
        return 2
    if mode == "crashes":
        return 3
    if mode in ANSWERS:
        print(json.dumps({**ANSWERS[mode], "log_bytes": 0, "log_truncated": False}))
        return 0
    sys.argv = ["provider_host.py", *rest]
    return provider_host.main()


if __name__ == "__main__":
    sys.exit(main())
