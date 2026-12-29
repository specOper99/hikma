"""How the dashboard looks, kept with a person's login so that it is the same on every device they use.

Only the theme is kept here. The layout, the pins and the language stay in each browser: a phone and a desktop want
different ones. A device can also keep a theme of its own; then it neither reads nor writes this.
"""

from __future__ import annotations

import html
import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from . import store, tailscale
from .config import DATA
from .shapes import SavedTheme
from .util import HikmaError

LOOKS = ("instrument", "paper", "terminal")
# what each setting may be; static/js/theme.js has the same list with its defaults
THEME: dict[str, tuple] = {
    "scheme": ("auto", "light", "dark"),
    "look": LOOKS,
    "night": (None, *LOOKS),
    "contrast": ("auto", "normal", "high"),
    "size": (90, 100, 110, 125),
    "density": ("comfortable", "compact"),
    "corners": ("look", "sharp", "soft", "round"),
    "motion": ("auto", "reduced"),
    "kinds": (True, False),
    "view": ("full", "simple"),  # which pages the menu shows
    "keys": (True, False),  # shortcuts of a single key
}
COLOUR = re.compile(r"#[0-9a-f]{6}")
_lock = threading.Lock()
HERE = "this machine"  # what server.py calls a request made on the machine itself


def _file() -> Path:
    return DATA / "prefs.json"


def person(ident: dict) -> str | None:
    """Whose theme a request reads and writes. At the machine itself that is its owner. An API token has none."""
    if ident.get("token"):
        return None
    if ident["who"] == HERE:
        return tailscale.tailscale_info().get("owner") or HERE
    return ident["who"]


def clean(theme: Any) -> dict[str, Any]:
    """The theme as it may be saved, or an error that names the setting that is wrong."""
    if not isinstance(theme, dict):
        raise HikmaError("theme must be a set of settings")
    out: dict[str, Any] = {}
    for key, value in theme.items():
        if key == "accent":
            if value is not None and not (isinstance(value, str) and COLOUR.fullmatch(value.lower())):
                raise HikmaError("accent must be a colour such as #38d0e8, or null for the look's own")
            out[key] = value.lower() if value else None
        elif key not in THEME:
            raise HikmaError(f"unknown theme setting: {str(key)[:40]}. Settings: accent, {', '.join(THEME)}")
        elif not any(value == choice and type(value) is type(choice) for choice in THEME[key]):
            raise HikmaError(f"{key} must be one of: {', '.join(json.dumps(c) for c in THEME[key])}")
        else:
            out[key] = value
    return out


def read(ident: dict) -> SavedTheme:
    """{"theme": the settings or None, "at": when they were saved}"""
    people = store.read_json(_file(), {}).get("people", {})
    who = person(ident)
    found = people.get(who) or (people.get(HERE) if ident["who"] == HERE else None) or {}
    return {"theme": found.get("theme"), "at": found.get("at")}


def save(ident: dict, body: dict) -> dict[str, Any]:
    who = person(ident)
    if who is None:
        raise HikmaError("an API token has no theme: sign in to the dashboard as a person")
    mine = {"theme": clean(body.get("theme")), "at": round(time.time(), 3)}
    with _lock:
        kept = store.read_json(_file(), {})
        store.write_json(_file(), {**kept, "version": 1, "people": {**kept.get("people", {}), who: mine}})
    return mine


def into_page(page: bytes, mine: dict) -> bytes:
    """The start page with the person's theme in it: theme.js puts it on before the first paint."""
    if not mine.get("theme"):
        return page
    said = html.escape(json.dumps(mine), quote=True)
    return page.replace(b"<html ", b'<html data-prefs="' + said.encode() + b'" ', 1)
