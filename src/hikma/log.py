"""One way to write to the service's log: a line of `key=value` pairs on the standard error output, which systemd
keeps in the journal.

    level=error part=scheduler msg="a tick failed" request=1f0c9a2e error="ValueError: no such day"

`part` is the piece of Hikma that speaks and `request` the number the browser got in the header X-Request-Id, so that
what a person saw can be found again: `journalctl --user -u hikma | grep request=1f0c9a2e`. Under systemd each line
also starts with its priority (<3>), so `journalctl -p err` works.

A watcher that fails at every tick would fill the log: the same line is written once in ten minutes, and the next
one says how often it came. Never pass a secret or something a person typed: names of actions and files only."""

import contextlib
import contextvars
import json
import os
import re
import sys
import threading
import time
import traceback
from collections.abc import Iterator
from typing import Any

LEVELS = {"error": 3, "warning": 4, "info": 6}
REPEAT_AFTER = 600  # seconds before the same trouble is written again
SEEN_MOST = 500

request: contextvars.ContextVar[str] = contextvars.ContextVar("request", default="")
_lock = threading.Lock()
_seen: dict[tuple[str, ...], list[float]] = {}  # (part, msg, error) -> [when it was written, how often since]


def _value(v: object) -> str:
    """A value that reads back as one: bare when it is one plain word, else in quotes on a single line."""
    s = str(v)
    return s if re.fullmatch(r"[\w.:/@+-]+", s) else json.dumps(s, ensure_ascii=False)


def line(level: str, part: str, msg: str, **fields: object) -> str:
    rid = request.get()
    pairs = {"level": level, "part": part, "msg": msg, **({"request": rid} if rid else {}), **fields}
    return " ".join(f"{k}={_value(v)}" for k, v in pairs.items() if v not in (None, ""))


def _to_journal() -> bool:
    """Whether the standard error output is the journal itself: only there is the priority mark understood."""
    try:
        st = os.fstat(sys.stderr.fileno())
    except (OSError, ValueError):
        return False  # closed, or not a file at all
    return os.environ.get("JOURNAL_STREAM") == f"{st.st_dev}:{st.st_ino}"


def _write(level: str, text: str) -> None:
    mark = f"<{LEVELS[level]}>" if _to_journal() else ""
    try:
        sys.stderr.write("".join(f"{mark}{x}\n" for x in text.splitlines()))
        sys.stderr.flush()
    except (OSError, ValueError):
        pass  # nobody reads the log any more: that must not stop the work


def _again(key: tuple[str, ...]) -> int | None:
    """How often this trouble came since it was last written, or None while it is too early to write it again."""
    now = time.monotonic()
    with _lock:
        if len(_seen) > SEEN_MOST:
            _seen.clear()
        last = _seen.get(key)
        if last and now - last[0] < REPEAT_AFTER:
            last[1] += 1
            return None
        _seen[key] = [now, 0]
        return int(last[1]) if last else 0


def info(part: str, msg: str, **fields: object) -> None:
    _write("info", line("info", part, msg, **fields))


def warning(part: str, msg: str, error: BaseException | None = None, **fields: object) -> None:
    """Something did not work and Hikma goes on without it."""
    _trouble("warning", part, msg, error, fields)


def error(part: str, msg: str, error: BaseException | None = None, trace: bool = False, **fields: object) -> None:
    """Something that should have worked did not. `trace` adds where, for a fault of Hikma's own."""
    _trouble("error", part, msg, error, fields, trace)


def _trouble(level: str, part: str, msg: str, e: BaseException | None, fields: dict, trace: bool = False) -> None:
    what = f"{type(e).__name__}: {e}" if e else ""
    times = _again((part, msg, what)) if e else 0  # an event without an exception happens once, and is always written
    if times is None:
        return
    text = line(level, part, msg, error=what, repeated=times or None, **fields)
    _write(level, text + ("\n" + "".join(traceback.format_exception(e)).rstrip() if trace and e else ""))


@contextlib.contextmanager
def going_on(part: str, msg: str, **fields: Any) -> Iterator[None]:
    """For work that must not stop what is around it: the next look of a watcher, one of several things to save. What
    goes wrong inside is written to the log, whatever it is, and the work goes on after the block."""
    try:
        yield
    except Exception as e:  # noqa: BLE001 - this is what the block is for
        error(part, msg, e, **fields)
