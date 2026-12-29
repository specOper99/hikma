#!/usr/bin/env python3
"""Add up what tests/coverage_probe.py saw and fail when less of src/hikma is tested than the floor.

    scripts/coverage.sh            run the tests and print the least tested files
    scripts/coverage.sh --all      every file

Lines that only a type checker or a real machine reaches are not left out: the number is what it is. A branch is a
decision somebody wrote (if, for, while, and, or, a condition in a list); the ones Python adds by itself, for the
ways out of every `with` and past every `except` and in type hints, are not counted. The floor is the measured value, rounded down;
raise it when the number rises."""

import ast
import dis
import json
import sys
from pathlib import Path
from types import CodeType

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src/hikma"
HELPER = ROOT / "root/hikma-root"
FLOOR = {"lines": 92, "branches": 78}  # per cent
# Who may come in, keys, writing files, and what runs as root: every line is run by a test. The branches that are left
# are ways out that Python has and the code never takes (`x or default` where x is always there).
WHOLE = {"access.py": 95, "chatkeys.py": 85, "store.py": 95, "hikma-root": 100}


def codes(code: CodeType):
    yield code
    for c in code.co_consts:
        if isinstance(c, CodeType) and c.co_name != "__annotate__":  # how Python 3.14 keeps type hints: never run
            yield from codes(c)


def unwritten(source: str) -> set[tuple]:
    """Where the source has no decision although the bytecode has one: `with` headers and what an `except` names."""
    out = set()
    for n in ast.walk(ast.parse(source)):
        parts = [i.context_expr for i in n.items] if isinstance(n, ast.With) else [n.type or n] if isinstance(n, ast.ExceptHandler) else []
        for part in parts:
            out |= {(x.lineno, x.col_offset) for x in ast.walk(part) if hasattr(x, "lineno")}
        if parts:
            out.add((n.lineno, n.col_offset))
    return out


def own_shortcut(c: CodeType, at: int) -> bool:
    """Whether Python made this branch itself: it turns any(x for …) into a loop, after a look that any is still any."""
    before = c.co_code[at - 4 : at] if at >= 4 else b""
    return len(before) == 4 and (dis.opname[before[0]], dis.opname[before[2]]) == ("LOAD_COMMON_CONSTANT", "IS_OP")


def main(folder: str, everything: bool) -> int:
    lines, turns = set(), set()
    for f in Path(folder).glob("*.json"):
        seen = json.loads(f.read_text())
        lines |= {tuple(x) for x in seen["lines"]}
        turns |= {tuple(x) for x in seen["turns"]}
    rows, weak, total = [], [], [0, 0, 0, 0]
    for f in [*sorted(SRC.rglob("*.py")), HELPER]:
        name = f.relative_to(SRC).as_posix() if f != HELPER else f.name
        have, ways = set(), set()
        skip = unwritten(f.read_text())
        for c in codes(compile(f.read_text(), str(f), "exec")):
            at = list(c.co_positions())
            have |= {(name, n) for _, _, n in c.co_lines() if n}
            for a, left, right in c.co_branches():
                if (at[a // 2][0], at[a // 2][2]) in skip or own_shortcut(c, a):
                    continue
                ways |= {(name, c.co_firstlineno, a, left), (name, c.co_firstlineno, a, right)}
        got = [len(have & lines), len(have), len(ways & turns), len(ways)]
        total = [a + b for a, b in zip(total, got, strict=True)]
        rows.append((100 * got[0] / max(1, got[1]), name, got))
        if name in WHOLE and (got[0] < got[1] or 100 * got[2] < WHOLE[name] * got[3]):
            weak.append(
                f"{name}: {got[1] - got[0]} lines never run, {100 * got[2] / got[3]:.0f}% of the branches; it needs all and {WHOLE[name]}%"
            )
    rows.sort()
    for share, name, got in rows if everything else rows[:8]:
        print(f"{share:5.1f}%  {name:16} {got[1] - got[0]} lines never run")
    result = {"lines": 100 * total[0] / total[1], "branches": 100 * total[2] / total[3]}
    bad = [k for k, floor in FLOOR.items() if result[k] < floor]
    for text in weak:
        print(text)
    for k in bad:
        print(f"{k}: {result[k]:.1f}% is under the floor of {FLOOR[k]}%")
    print(f"tested: {result['lines']:.1f}% of the lines, {result['branches']:.1f}% of the branches")
    return 1 if bad or weak else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], "--all" in sys.argv))
