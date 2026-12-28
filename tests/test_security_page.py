"""docs/security.md keeps to what it says: every requirement of the standard once, and evidence that exists."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs/security.md"
# OWASP ASVS 5.0.0: how many requirements of level 1 and level 2 each chapter has
CHAPTERS = [(8, 19), (4, 7), (8, 11), (2, 8), (4, 5), (13, 22), (6, 12), (4, 3), (4, 3), (5, 24), (3, 11), (3, 6), (1, 12), (2, 7), (3, 10)]
CHAPTERS += [(0, 16), (0, 7)]
ROW = re.compile(r"^\| (\d+\.\d+\.\d+) \| ([12]) \| (Met|Partly|Not met) \| (.+) \|$", re.M)


def rows():
    return ROW.findall(PAGE.read_text())


def left_out():
    part = PAGE.read_text().split("## What does not apply")[1].split("\n## ")[0]
    return re.findall(r"\d+\.\d+\.\d+", part)


def summary() -> str:
    out = []
    for level in "12":
        mine = [r for r in rows() if r[1] == level]
        met = sum(r[2] == "Met" for r in mine)
        out.append(f"level {level}: {met} of {len(mine)} ({100 * met // len(mine)}%)")
    return f"Of what applies, Hikma meets at {' and at '.join(out)}. {len(left_out())} of the 253 requirements do not apply."


def test_every_requirement_stands_there_once():
    ids = [r[0] for r in rows()] + left_out()
    assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})
    for n, (one, two) in enumerate(CHAPTERS, 1):
        assert sum(i.startswith(f"{n}.") for i in ids) == one + two, f"chapter {n}"


def test_the_goal_is_reached_and_said_as_it_is():
    two = [r for r in rows() if r[1] == "2"]
    assert sum(r[2] == "Met" for r in two) >= 0.9 * len(two), summary()
    assert [r[0] for r in rows() if r[1] == "1" and r[2] != "Met"] == ["3.4.1"]
    assert summary() in PAGE.read_text(), f"write under the first paragraph: {summary()}"


def test_the_evidence_exists():
    tests = "\n".join(f.read_text() for f in (ROOT / "tests").glob("test_*.py"))
    text = PAGE.read_text()
    for name in set(re.findall(r"`(test_\w+)`", text)):
        assert f"def {name}(" in tests, name
    for path in set(re.findall(r"`((?:src|tests|scripts|root|\.github)/[\w./-]+)`", text)):
        assert (ROOT / path).exists(), path
    for r in rows():
        if r[2] != "Met":
            assert len(r[3]) > 15, r[0]
