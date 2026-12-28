"""The activity log: who changed what, jobs that started and finished, alerts (data/events.jsonl)."""

import json
import os
import threading
import time
from typing import Any

from . import log, notify, store
from .config import EVENTS
from .util import read, tail_text

_events_lock = threading.Lock()


def who_cli() -> str:
    """Best guess at who ran the command line tool: a Claude session or a terminal."""
    pid = os.getppid()
    for _ in range(6):
        comm = read(f"/proc/{pid}/comm", "") or ""
        if "claude" in comm.lower():
            return "hikma (Claude session)"
        stat = read(f"/proc/{pid}/stat", "")
        try:
            pid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
        if pid <= 1:
            break
    return "hikma (terminal)"


def log_event(kind: str, text: str, source: str, meta: dict[str, Any] | None = None) -> None:
    line = json.dumps({"t": round(time.time(), 1), "kind": kind, "text": text, "source": source})
    with _events_lock:
        store.append_line(EVENTS, line)
    notify.maybe_push(kind, text, meta or {})


def events(n=50) -> list[dict]:
    n = max(1, min(int(n), 3000))
    lines = tail_text(EVENTS, 200_000 if n <= 300 else 2_000_000).splitlines()[-n:]
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out[::-1]


def trim_events(keep=3000) -> None:
    try:
        lines = EVENTS.read_text().splitlines()
        if len(lines) > keep:
            store.write_text(EVENTS, "\n".join(lines[-keep:]) + "\n")
    except (OSError, ValueError) as e:
        log.warning("events", "the activity log could not be shortened", e)
