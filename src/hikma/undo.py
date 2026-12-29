"""Taking something back: "Removed" with Undo, instead of "Are you sure?" before.

An action that removes something says how to put it back: `offer(what, back)`. The dashboard answers with an id beside
the message, and POST /api/undo with that id puts it back, within ten minutes. What is needed for it stays here, in
memory: a page never sees more than the id (a webhook's address, for one, is a secret). The id is long and random and
is told only to who did the action, so nobody else can use it.

On the command line nothing is kept: the program ends with its command.
"""

from __future__ import annotations

import contextlib
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Generator
from typing import Any, NamedTuple

from . import events
from .util import HikmaError

KEEP = 600  # seconds
MOST = 40
_lock = threading.Lock()
_here = threading.local()


class Way(NamedTuple):
    until: float
    what: str
    back: Callable[[], str]


_ways: OrderedDict[str, Way] = OrderedDict()


def offer(what: str, back: Callable[[], str]) -> None:
    """Called by an action after it removed something. `back` puts it back and says so in a sentence."""
    made = getattr(_here, "made", None)
    if made is not None:
        made.append((what, back))


@contextlib.contextmanager
def asking() -> Generator[Callable[[], str | None]]:
    """While an action of the dashboard runs. The function given back returns the id to undo it, or None."""
    made: list[tuple[str, Callable[[], str]]] = []
    _here.made = made
    try:
        yield lambda: _keep(made)
    finally:
        _here.made = None


def _keep(made: list[tuple[str, Callable[[], str]]]) -> str | None:
    if not made:
        return None
    key, now = secrets.token_urlsafe(16), time.time()
    what = made[0][0]
    with _lock:
        for k in [k for k, w in _ways.items() if w.until < now]:
            del _ways[k]
        _ways[key] = Way(now + KEEP, what, lambda: [back() for _, back in reversed(made)][-1])
        while len(_ways) > MOST:
            _ways.popitem(last=False)
    return key


def undo(body: dict[str, Any], source: str = "hikma") -> str:
    with _lock:
        w = _ways.pop(str(body.get("id", "")), None)
    if not w or w.until < time.time():
        raise HikmaError("this can no longer be undone", "gone", "Undo works for ten minutes, and until Hikma is restarted.")
    said = w.back()
    events.log_event("action", f"Undone: {w.what}", source)
    return said


ACTIONS = {"undo": undo}
