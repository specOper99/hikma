#!/usr/bin/env python3
"""Add up what tests/coverage_probe.py saw and fail when less of src/hikma is tested than the floor.

    scripts/coverage.sh            run the tests and print the least tested files
    scripts/coverage.sh --all      every file

Lines that only a type checker or a real machine reaches are not left out: the number is what it is. The floor is
the measured value, rounded down; raise it when the number rises."""

import json
import sys
from pathlib import Path
from types import CodeType

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src/hikma"
FLOOR = {"lines": 72, "branches": 50}  # per cent


def codes(code: CodeType):
    yield code
    for c in code.co_consts:
        if isinstance(c, CodeType):
            yield from codes(c)


def main(folder: str, everything: bool) -> int:
    lines, turns = set(), set()
    for f in Path(folder).glob("*.json"):
        seen = json.loads(f.read_text())
        lines |= {tuple(x) for x in seen["lines"]}
        turns |= {tuple(x) for x in seen["turns"]}
    rows, total = [], [0, 0, 0, 0]
    for f in sorted(SRC.rglob("*.py")):
        name = f.relative_to(SRC).as_posix()
        have, ways = set(), set()
        for c in codes(compile(f.read_text(), str(f), "exec")):
            have |= {(name, n) for _, _, n in c.co_lines() if n}
            for a, left, right in c.co_branches():
                ways |= {(name, c.co_firstlineno, a, left), (name, c.co_firstlineno, a, right)}
        got = [len(have & lines), len(have), len(ways & turns), len(ways)]
        total = [a + b for a, b in zip(total, got, strict=True)]
        rows.append((100 * got[0] / max(1, got[1]), name, got))
    rows.sort()
    for share, name, got in rows if everything else rows[:8]:
        print(f"{share:5.1f}%  {name:16} {got[1] - got[0]} lines never run")
    result = {"lines": 100 * total[0] / total[1], "branches": 100 * total[2] / total[3]}
    bad = [k for k, floor in FLOOR.items() if result[k] < floor]
    for k in bad:
        print(f"{k}: {result[k]:.1f}% is under the floor of {FLOOR[k]}%")
    print(f"tested: {result['lines']:.1f}% of the lines, {result['branches']:.1f}% of the branches")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], "--all" in sys.argv))
