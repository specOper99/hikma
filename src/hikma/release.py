"""Is there a newer Hikma? Asks GitHub at most once a day, only when someone opens the System page."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

from . import __version__
from .config import UPDATE_CHECK, UPDATE_REPO

_cache: dict = {"t": 0.0, "v": None}


def parse(version: str) -> tuple[int, ...]:
    """'v0.2.10' -> (0, 2, 10); anything else -> ()"""
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)$", version.strip())
    return tuple(int(x) for x in m.groups()) if m else ()


def newest(tags: list[str]) -> str | None:
    good = [t for t in tags if parse(t)]
    return max(good, key=parse).lstrip("v") if good else None


def compare(current: str, latest: str | None) -> dict:
    return {
        "current": current,
        "latest": latest,
        "newer": bool(latest and parse(latest) > parse(current)),
        "url": f"https://github.com/{UPDATE_REPO}/releases",
        "enabled": True,
    }


def check() -> dict:
    if not UPDATE_CHECK:
        return {"current": __version__, "latest": None, "newer": False, "enabled": False}
    if _cache["v"] is None or time.time() - _cache["t"] > 86400:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{UPDATE_REPO}/tags?per_page=50",
            headers={"User-Agent": "hikma", "Accept": "application/vnd.github+json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                tags = [t["name"] for t in json.loads(r.read())]
            _cache.update(t=time.time(), v=compare(__version__, newest(tags)))
        except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
            return {**compare(__version__, None), "error": "could not reach GitHub"}
    return _cache["v"] or {}


GET = {"/api/release": lambda p: check()}
