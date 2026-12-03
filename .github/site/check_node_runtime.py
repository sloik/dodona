"""Check that setup-node installed the runtime selected for these fixtures.

    python .github/site/check_node_runtime.py
"""

import os
import re
import subprocess


def main() -> None:
    selected = os.environ.get("DODONA_NODE_FIXTURE_VERSION", "")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", selected):
        raise SystemExit("DODONA_NODE_FIXTURE_VERSION must name one exact Node version.")
    try:
        observed = subprocess.check_output(["node", "--version"], text=True).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Could not read the installed Node version. Check the setup-node step. {error}") from None
    expected = "v" + selected
    if observed != expected:
        raise SystemExit(f"Node runtime mismatch. Expected {expected} from DODONA_NODE_FIXTURE_VERSION, observed {observed}.")
    print(f"Node runtime matches the fixture version ({observed}).")


if __name__ == "__main__":
    main()
