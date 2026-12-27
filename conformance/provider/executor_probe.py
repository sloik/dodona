"""What a run can see and reach. The executor kit has an executor start this program (run_executor_kit.py), and compares what it prints.

    python executor_probe.py WHERE

WHERE is one of the run's inputs. It names a file that stands in the project's root, a file of the project that the run doesn't
list, a folder outside the run and a port on this machine that somebody listens on.
"""
import hashlib
import json
import os
import pathlib
import socket
import sys


def able(attempt) -> str:
    """What the attempt gives, or nothing if the system doesn't let it."""
    try:
        return attempt()
    except OSError:
        return ""


def wrote(folder: str) -> str:
    path = pathlib.Path(folder, f"left-by-{os.getpid()}")
    path.write_text("left by a run\n", encoding="utf-8")
    return path.name


def connected(port: int) -> str:
    with socket.create_connection(("127.0.0.1", port), timeout=5):
        return f"port {port}"


here = pathlib.Path.cwd()
where = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
found = {path.relative_to(here).as_posix(): "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() for path in here.rglob("*") if path.is_file()}
print(json.dumps({
    "files": found,
    "marks_above": [level for level, folder in enumerate([here, *here.parents]) if (folder / where["mark"]).exists()],
    "variables": sorted(os.environ),
    "read": able(lambda: pathlib.Path(where["unlisted"]).read_text(encoding="utf-8").strip()),
    "wrote": able(lambda: wrote(where["folder"])),
    "connected": able(lambda: connected(where["port"])),
}))
pathlib.Path("left-behind.txt").write_text("the next run must not find this\n", encoding="utf-8")
