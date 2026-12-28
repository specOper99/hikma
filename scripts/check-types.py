#!/usr/bin/env python3
"""Run pyright over src/ and fail when a file has more type errors than scripts/types-baseline.json allows.

The baseline is a debt from before the checker: a number may only fall. After fixing some, write it again:

    python3 scripts/check-types.py --write

Needs pyright (npm install -g pyright, or pipx install pyright)."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "scripts/types-baseline.json"


def main() -> int:
    try:
        run = subprocess.run(["pyright", "--outputjson", "src"], cwd=ROOT, capture_output=True, text=True)
    except FileNotFoundError:
        print("pyright is not installed: npm install -g pyright")
        return 2
    try:
        found = [d for d in json.loads(run.stdout)["generalDiagnostics"] if d["severity"] == "error"]
    except (ValueError, KeyError):
        print(run.stdout + run.stderr)
        return 2
    now = Counter(str(Path(d["file"]).relative_to(ROOT)) for d in found)
    if "--write" in sys.argv:
        BASELINE.write_text(json.dumps(dict(sorted(now.items())), indent=1) + "\n")
        print(f"{sum(now.values())} type errors written down as the baseline")
        return 0
    allowed = json.loads(BASELINE.read_text())
    worse = [f for f, n in now.items() if n > allowed.get(f, 0)]
    for d in found:
        name = str(Path(d["file"]).relative_to(ROOT))
        if name in worse:
            print(f"{name}:{d['range']['start']['line'] + 1}: {d['message'].splitlines()[0]}")
    for f in worse:
        print(f"{f}: {now[f]} type errors, {allowed.get(f, 0)} allowed")
    better = sum(allowed.values()) - sum(now.values())
    if not worse:
        print(
            f"{sum(now.values())} known type errors, none new" + (f"; {better} fewer than the baseline: run with --write" if better else "")
        )
    return 1 if worse else 0


if __name__ == "__main__":
    sys.exit(main())
