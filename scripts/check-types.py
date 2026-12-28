#!/usr/bin/env python3
"""Run pyright over src/: no type error is allowed. (Every function says what it returns; ruff checks that.)

Needs pyright (npm install -g pyright, or pipx install pyright)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        return subprocess.run(["pyright", "src"], cwd=ROOT).returncode
    except FileNotFoundError:
        print("pyright is not installed: npm install -g pyright")
        return 2


if __name__ == "__main__":
    sys.exit(main())
