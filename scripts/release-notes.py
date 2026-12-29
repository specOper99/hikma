#!/usr/bin/env python3
"""Print the notes of a release from CHANGELOG.md: python3 scripts/release-notes.py v0.9.0

Fails when the tag does not fit the version in the code, or when the changelog has no dated notes for it."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def notes(tag: str, version: str, changelog: str) -> str:
    if tag != f"v{version}":
        raise SystemExit(f"the tag is {tag}, but the code says version {version}")
    found = re.search(rf"^## \[{re.escape(version)}\] - \d{{4}}-\d\d-\d\d\n(.*?)(?=^## \[|^\[|\Z)", changelog, re.M | re.S)
    if not found or not found.group(1).strip():
        raise SystemExit(f"CHANGELOG.md has no dated notes for {version}")
    return found.group(1).strip()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    code = (ROOT / "src/hikma/__init__.py").read_text(encoding="utf-8")
    version = re.search(r'^__version__ = "(.+)"', code, re.M)
    print(notes(sys.argv[1], version.group(1) if version else "", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")))
