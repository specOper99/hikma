"""Which lines and branches of src/hikma the tests reach, measured with the standard library (Python 3.14's sys.monitoring).

Off unless HIKMA_COVERAGE names a folder: each test process then leaves what it saw there, and scripts/coverage.sh
adds them up. A place is looked at once and then switched off, so the tests run at nearly their usual speed."""

import atexit
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = str(ROOT / "src/hikma") + os.sep
HELPER = str(ROOT / "root/hikma-root")  # what runs as root is measured too


def name(path: str) -> str | None:
    return path[len(SRC) :] if path.startswith(SRC) else "hikma-root" if path == HELPER else None


def start(folder: str) -> None:
    mon, tool = sys.monitoring, sys.monitoring.COVERAGE_ID
    lines: set[tuple[str, int]] = set()
    turns: set[tuple[str, int, int, int]] = set()  # file, first line of the function, from, to (places in its bytecode)

    def line(code, n):
        if f := name(code.co_filename):
            lines.add((f, n))
        return mon.DISABLE

    def branch(code, a, b):
        if f := name(code.co_filename):
            turns.add((f, code.co_firstlineno, a, b))
        return mon.DISABLE

    mon.use_tool_id(tool, "hikma-tests")
    e = mon.events
    mon.register_callback(tool, e.LINE, line)
    mon.register_callback(tool, e.BRANCH_LEFT, branch)
    mon.register_callback(tool, e.BRANCH_RIGHT, branch)
    mon.set_events(tool, e.LINE | e.BRANCH_LEFT | e.BRANCH_RIGHT)

    def leave():
        mon.set_events(tool, 0)
        out = Path(folder) / f"{os.getpid()}.json"
        out.write_text(json.dumps({"lines": sorted(lines), "turns": sorted(turns)}))

    atexit.register(leave)
