"""The model library: what each chat model is for, how much it is used, and what could be tidied away.

Everything here is worked out from what Hikma already records (the presets, each day's requests per model, the
speed tests, the files on disk), plus one line of the owner's own words per model."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime

from . import admin, events, studio
from .config import DATA
from .util import HikmaError

NOTES = DATA / "model-notes.json"
STALE_DAYS = 30  # a model not used for this long (or never, and added this long ago) is listed as one that could go
_lock = threading.Lock()


def notes() -> dict:
    try:
        return json.loads(NOTES.read_text())
    except (OSError, ValueError):
        return {}


def note_save(body: dict, source: str = "hikma") -> str:
    mid, text = str(body.get("id", "")), " ".join(str(body.get("note", "")).split())[:200]
    if not any(p["id"] == mid for p in admin.inventory()["presets"]):
        raise HikmaError(f"no chat model named {mid}")
    with _lock:
        all_notes = notes()
        if text:
            all_notes[mid] = text
        else:
            all_notes.pop(mid, None)
        NOTES.parent.mkdir(parents=True, exist_ok=True)
        tmp = NOTES.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(all_notes, ensure_ascii=False, indent=1))
        tmp.replace(NOTES)
    events.log_event("action", f"Note for chat model {mid}: {text or '(removed)'}", source)
    return "Saved"


def library(presets: list, days: dict, speedtests: list, own_notes: dict, chat_files: list, staging: int, now: float) -> dict:
    """One row per chat model, most recently used first, and what could be tidied away."""
    today = datetime.fromtimestamp(now).date()
    use: dict[str, dict] = {}
    for day, d in days.items():
        try:
            age = (today - datetime.strptime(day, "%Y-%m-%d").date()).days
        except ValueError:
            continue
        for mid, c in (d.get("chat") or {}).items():
            u = use.setdefault(mid, {"last_day": day, "age": age, "req": 0, "req30": 0, "out": 0, "secs": 0.0})
            if age < u["age"]:
                u.update(last_day=day, age=age)
            u["req"] += c.get("req", 0)
            u["req30"] += c.get("req", 0) if age < 30 else 0
            u["out"] += c.get("out", 0)
            u["secs"] += c.get("secs", 0)
    tested = {}
    for t in speedtests:  # the newest test of each model
        if t.get("model") and t.get("t", 0) >= tested.get(t["model"], {}).get("t", 0):
            tested[t["model"]] = t
    mtime = {f["path"]: f.get("mtime", 0) for f in chat_files}
    rows, stale = [], []
    for p in presets:
        u = use.get(p["id"])
        added = max((mtime.get(f["path"], 0) for f in p["files"]), default=0)
        own = sum(next((f["size"] for f in chat_files if f["path"] == x["path"] and len(f["used_by"]) <= 1), 0) for x in p["files"])
        row = {
            "id": p["id"],
            "name": p["name"],
            "quant": p.get("quant"),
            "size": p.get("size", 0),
            "ctx": p.get("ctx"),
            "can": sorted({f["role"] for f in p["files"] if f["role"] != "model"} | ({"own template"} if p.get("template") else set())),
            "note": own_notes.get(p["id"], ""),
            "last_day": u["last_day"] if u else None,
            "days_ago": u["age"] if u else None,
            "requests": u["req"] if u else 0,
            "requests_30": u["req30"] if u else 0,
            "speed": round(u["out"] / u["secs"], 1) if u and u["secs"] > 1 else None,
            "tested": tested.get(p["id"], {}).get("gen_tps"),
            "status": p.get("status"),
        }
        rows.append(row)
        idle = (u["age"] if u else (now - added) / 86400) >= STALE_DAYS  # never used counts from the day it was added
        if idle and p.get("status") not in ("loaded", "loading", "sleeping"):
            stale.append({"id": p["id"], "name": p["name"], "frees": own, "days_ago": row["days_ago"]})
    rows.sort(key=lambda r: (r["days_ago"] is None, r["days_ago"] if r["days_ago"] is not None else 0, -r["requests"], r["name"].lower()))
    unused = [f for f in chat_files if not f["used_by"]]
    return {
        "models": rows,
        "tidy": {
            "stale": sorted(stale, key=lambda s: -s["frees"]),
            "stale_days": STALE_DAYS,
            "unused_files": {"n": len(unused), "bytes": sum(f["size"] for f in unused)},
            "staging": staging,
        },
    }


def view() -> dict:
    inv = admin.inventory()
    with studio._use["lock"]:  # the usage thread adds to these while we read
        days = json.loads(json.dumps(studio._use_load()["days"]))
    tests = studio._jload(DATA / "speedtests.json", [])
    return library(inv["presets"], days, tests, notes(), inv["chat_files"], admin.staging_size(), time.time())


ACTIONS = {"model-note": lambda b, src: note_save(b, src)}
GET = {"/api/library": lambda p: view()}
