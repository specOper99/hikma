"""Looks at the settings file before anything uses it: a mistake in one line must not stop the dashboard, and must not be
silent either.

- A name that Hikma does not know is left out, with a guess at the one that was meant.
- A value of the wrong kind is left out, and the default stands in for it. Under [access] the strictest value stands in,
  never the default: a slip there must not let anybody in.
- A name that was changed (`RENAMED`) still works for two minor versions or six months, whichever is longer.

`check()` returns the settings that can be used and a list of notes; `hikma doctor`, the Setup page and the service's log
show them. docs/compatibility.md says what is promised about the names; docs/promises.json lists them.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable
from typing import Any, TypedDict, cast

Table = dict[str, Any]


class Note(TypedDict):
    key: str  # such as chat.presets
    text: str
    fix: str
    old: bool  # an old name that still works: nothing is wrong yet


# old name -> (new name, the version that changed it, the first version that may drop the old one)
RENAMED: dict[str, tuple[str, str, str]] = {}

# tables whose names are the owner's own, so none of them can be unknown
OWN_NAMES = {"tailscale.shares", "access.users", "tools.lists", "tools.words"}

# lists of tables: what each table in them may hold
FIELD = {
    *("name", "kind", "label", "hint", "flag", "required", "default", "min", "max", "step", "options", "from", "other", "most"),
    *("accept", "long", "advanced", "section", "icon", "alt", "alt_as"),
}
TABLES: dict[str, set[str]] = {
    "storage.extra": {"label", "path"},
    "services.extra": {"name", "label", "detail", "kind", "unit", "container", "health"},
    "tools.list": {"name", "label", "detail", "icon", "gpu", "command", "resume", "fields"},
    "tools.list.fields": FIELD,
    "tools.lists": {"folder", "command", "sound"},
}

ROLES = ("viewer", "operator", "admin")
STRICT: Table = {"access.local": "viewer", "access.users": {}}  # what stands in for a wrong value where the default would be generous
KIND: dict[type, str] = {bool: "true or false", int: "a number", float: "a number", str: "text in quotes", list: "a list", dict: "a table"}


def _table(value: Any) -> Table | None:
    return cast(Table, value) if isinstance(value, dict) else None


def _meant(name: str, known: Iterable[str]) -> str:
    close = difflib.get_close_matches(name, sorted(known), n=1, cutoff=0.6)
    return f"Did you mean {close[0]}?" if close else f"It can be: {', '.join(sorted(known))}."


def _fits(default: Any, value: Any) -> bool:
    if isinstance(default, bool) or isinstance(value, bool):
        return isinstance(default, bool) and isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float))
    return isinstance(value, type(default))


def _kindly(default: Any, value: Any) -> Any:
    """What was meant, where there is no doubt: "8090" for a port, 0 or 1 for a switch. Both worked before 1.0."""
    if isinstance(default, bool) and value in (0, 1):
        return bool(value)
    if isinstance(default, int) and not isinstance(default, bool) and isinstance(value, str) and value.strip().isdecimal():
        return int(value)
    return value


def _wrong(key: str, default: Any, value: Any) -> str:
    """What is wrong with a value of a known setting, or nothing."""
    if isinstance(default, list) and isinstance(value, dict):
        return f"must be a list: write [[{key}]], with two brackets, above each one"
    if not _fits(default, value):
        return f"must be {KIND[type(cast(object, default))]}"
    if key == "dashboard.port" and not (isinstance(value, int) and 1 <= value <= 65535):
        return "must be a port number from 1 to 65535"
    if key == "access.local" and value not in ROLES:
        return f"must be one of {', '.join(ROLES)}"
    if key.endswith(".url") and not str(value).startswith(("http://", "https://")):
        return "must start with http:// or https://"
    return ""


def _share(value: Any) -> bool:
    return isinstance(value, list) and [type(x) for x in cast(list[Any], value)] == [int, int, str]


def _rename(raw: Table, notes: list[Note]) -> Table:
    out: Table = {k: v if (t := _table(v)) is None else dict(t) for k, v in raw.items()}
    for old, (new, since, until) in RENAMED.items():
        (a, x), (b, y) = old.split("."), new.split(".")
        section = _table(out.get(a))
        if section is None or x not in section:
            continue
        value = section.pop(x)
        there = _table(out.setdefault(b, {}))
        used = there is not None and y not in there
        if there is not None and used:
            there[y] = value
        said = f"was renamed to {new} in {since}" + ("" if used else f"; both are there, and {new} is the one that counts")
        notes.append(Note(key=old, text=said, fix=f"Rename it to {new}. The old name works until {until}.", old=True))
    return out


def _tables(key: str, items: list[Any], notes: list[Note]) -> list[Table]:
    """A list of tables: each one's names are looked at; what is not a table is left out."""
    good: list[Table] = []
    for n, item in enumerate(items, 1):
        it = _table(item)
        if it is None:
            notes.append(Note(key=f"{key} ({n})", text="must be a table with names and values", fix=_meant("", TABLES[key]), old=False))
            continue
        who = f"{key} ({it.get('name') or it.get('label') or n})"
        for k in it:
            if k not in TABLES[key]:
                notes.append(
                    Note(
                        key=f"{who}: {k}", text="is not a setting that Hikma knows; it was left out", fix=_meant(k, TABLES[key]), old=False
                    )
                )
        if f"{key}.fields" in TABLES and isinstance(it.get("fields"), list):
            _tables(f"{key}.fields", cast(list[Any], it["fields"]), notes)
        good.append(it)
    return good


def _own(key: str, value: Table, notes: list[Note]) -> Table:
    """A table whose names are the owner's: only the values can be wrong."""
    out: Table = {}
    for name, v in value.items():
        bad, shown, inner = "", name, _table(v)
        if key == "tailscale.shares" and not _share(v):
            bad = 'must look like [443, 1234, "Chat page & API"]'
        elif key == "access.users" and v not in ROLES:
            bad = f"must be one of {', '.join(ROLES)}; until then this login has no way in"
            shown = name[:2] + "…"  # everybody with a way in can read the setup check, so not the whole address
        elif key == "tools.lists" and inner is not None:
            for k in inner.keys() - TABLES[key]:
                notes.append(
                    Note(
                        key=f"{key}.{name}.{k}",
                        text="is not a setting that Hikma knows; it was left out",
                        fix=_meant(k, TABLES[key]),
                        old=False,
                    )
                )
        if bad:
            notes.append(Note(key=f"{key}.{shown}", text=bad, fix="Correct the line in the settings file.", old=False))
        else:
            out[name] = v
    return out


def check(raw: Table, defaults: dict[str, Table]) -> tuple[dict[str, Table], list[Note]]:
    """The settings that can be used, and what to say about the rest."""
    notes: list[Note] = []
    out: dict[str, Table] = {}
    for section, found in _rename(raw, notes).items():
        if section not in defaults:
            notes.append(
                Note(
                    key=f"[{section}]", text="is not a section that Hikma knows; it was left out", fix=_meant(section, defaults), old=False
                )
            )
            continue
        values = _table(found)
        if values is None:
            notes.append(
                Note(key=section, text="must be a section: [" + section + "]", fix="Correct the line in the settings file.", old=False)
            )
            values = {k: v for name, v in STRICT.items() for s, k in [name.split(".")] if s == section}
        good = out[section] = Table()
        for k, v in values.items():
            key, known = f"{section}.{k}", defaults[section]
            if k not in known:
                notes.append(Note(key=key, text="is not a setting that Hikma knows; it was left out", fix=_meant(k, known), old=False))
                continue
            v = _kindly(known[k], v)
            if bad := _wrong(key, known[k], v):
                stands = STRICT.get(key, known[k])
                notes.append(Note(key=key, text=bad, fix=f"Until it is corrected Hikma uses {stands!r}.", old=False))
                if key in STRICT:
                    good[k] = STRICT[key]
                continue
            good[k] = (
                _tables(key, cast(list[Any], v), notes)
                if key in TABLES and isinstance(v, list)
                else _own(key, v, notes)
                if key in OWN_NAMES
                else v
            )
    return out, notes
