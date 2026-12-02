"""Check that setup-node installed the runtime selected for these fixtures.

    python .github/site/check_node_runtime.py
"""

from pathlib import Path
import subprocess


def main() -> None:
    selected = Path(__file__).with_name(".nvmrc").read_text(encoding="utf-8").strip()
    try:
        observed = subprocess.check_output(["node", "--version"], text=True).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Could not read the installed Node version. Check the setup-node step. {error}") from None
    expected = "v" + selected
    if observed != expected:
        raise SystemExit(f"Node runtime mismatch. Expected {expected} from the fixture version file, observed {observed}.")
    print(f"Node runtime matches the fixture version ({observed}).")


if __name__ == "__main__":
    main()
