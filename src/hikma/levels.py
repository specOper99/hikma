"""What Hikma promises about itself, and whether it keeps to it (the Health page, *Service levels*).

Four things are counted for each day and kept for thirty: the seconds in which Hikma answered and in which it should
have; how long its answers took; how much of what was under way when it stopped went on afterwards; and data files that
were damaged with no version before to stand in. Time in which the computer was off or asleep counts for nothing: a
power cut is not Hikma's fault."""

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from . import store
from .config import DATA

DAYS = 30
BEAT = 20  # seconds between two looks (life.PING)
ENOUGH = 86400  # seconds: before a whole day was measured there is no verdict
STEPS = (50, 100, 300, 1000)  # milliseconds; slower ones are the last group
GOALS = {"answers": 99.5, "quick": 95.0, "kept": 100.0, "files": 0}
# Answers that wait for Hugging Face or GitHub, that look at everything anew because somebody asked, and files
NOT_COUNTED = {f"/api/{x}" for x in ("hf/search", "hf/files", "release", "checks", "doctor", "output", "thumb", "tool-sound")}

_lock = threading.Lock()
_state: dict[str, Any] = {"days": None, "last": 0.0, "saved": 0.0}


def _file() -> Path:
    return DATA / "levels.json"


def _day(now: float) -> dict[str, Any]:
    """Today's counts; the first call reads what is kept. The lock is held by the caller."""
    if _state["days"] is None:
        kept = store.read_json(_file(), {})
        good = cast("dict[str, Any]", kept if isinstance(kept, dict) else {})
        _state["days"], _state["last"] = good.get("days", {}), good.get("last", 0.0)
    days: dict[str, dict[str, Any]] = _state["days"]
    key = time.strftime("%Y-%m-%d", time.localtime(now))
    if key not in days:
        days[key] = {"up": 0.0, "down": 0.0, "took": [0] * (len(STEPS) + 1), "kept": 0, "lost": 0}
        for old in sorted(days)[:-DAYS]:
            del days[old]
    return days[key]


def began(booted: float, now: float | None = None) -> float:
    """Hikma starts: the time since it was last seen well, with the computer on, was an outage. Returns its seconds."""
    now = now or time.time()
    with _lock:
        day = _day(now)
        gap = max(0.0, now - max(_state["last"], booted)) if _state["last"] else 0.0
        day["down"] += gap
        _state["last"] = now
    save()
    return gap


def beat(well: bool, now: float | None = None) -> None:
    """One look at whether the web server answers, every 20 seconds."""
    now = now or time.time()
    with _lock:
        day = _day(now)
        # a longer gap is a computer that was asleep, or a clock that was set
        day["up" if well else "down"] += min(max(0.0, now - _state["last"]), 3 * BEAT) if _state["last"] else 0.0
        _state["last"] = now
        due = now - _state["saved"] > 60
    if due:
        save()


def took(path: str, seconds: float) -> None:
    if path.startswith("/api/") and path not in NOT_COUNTED:
        ms = seconds * 1000
        with _lock:
            _day(time.time())["took"][next((i for i, s in enumerate(STEPS) if ms <= s), len(STEPS))] += 1


def went_on(kept: int = 0, lost: int = 0) -> None:
    """After a start: how much of what waited or was under way goes on, and how much does not."""
    if kept or lost:
        with _lock:
            day = _day(time.time())
            day["kept"] += kept
            day["lost"] += lost
        save()


def save() -> None:
    with _lock:
        if _state["days"] is None:
            return
        _state["saved"] = time.time()
        store.write_json(_file(), {"days": _state["days"], "last": _state["last"]})


def _share(good: float, all_: float) -> float | None:
    """Per cent, rounded down: 99.4999 is not 99.5."""
    return int(good / all_ * 10000) / 100 if all_ else None


def _level(id_: str, value: float | None, enough: bool = True, **more: object) -> dict[str, Any]:
    met = None if value is None or not enough else value <= GOALS[id_] if id_ == "files" else value >= GOALS[id_]
    return {"id": id_, "goal": GOALS[id_], "value": value, "ok": met, **more}


def report(now: float | None = None) -> dict[str, Any]:
    now = now or time.time()
    with _lock:
        _day(now)
        days = [dict(d) for _, d in sorted(_state["days"].items())]
    up, down = sum(d["up"] for d in days), sum(d["down"] for d in days)
    took_ = [sum(d["took"][i] for d in days) for i in range(len(STEPS) + 1)]
    quick, reads = sum(took_[: STEPS.index(300) + 1]), sum(took_)
    kept, lost = sum(d["kept"] for d in days), sum(d["lost"] for d in days)
    allowed = (up + down) * (1 - GOALS["answers"] / 100)
    gone = [p.name.removesuffix(".damaged") for p in store.lost(DATA, now - DAYS * 86400)]
    return {
        "days": DAYS,
        "seconds": round(up + down),
        "levels": [
            _level("answers", _share(up, up + down), up + down >= ENOUGH, down=round(down), allowed=round(allowed)),
            _level("quick", _share(quick, reads), reads >= 1000, reads=reads, slow=reads - quick),
            _level("kept", _share(kept, kept + lost), kept=kept, lost=lost),
            _level("files", len(gone), names=gone),
        ],
    }


GET: dict[str, Callable[[dict[str, str]], dict[str, Any]]] = {"/api/levels": lambda p: report()}
