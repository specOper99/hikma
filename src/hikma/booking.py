"""Booking the GPU: one visible claim that everything started through Hikma respects.

Several people and programs share one GPU, and its memory is the computer's memory. Someone who is about to run
tests for half an hour says so here ("until 20:20, for upscaling tests"). While the claim stands, Hikma refuses
to start a tool that uses the GPU, to queue a job, to change the mode or to load or unload a chat model for
anybody else, scheduled actions skip, and held jobs wait. The holder passes the claim's id, and anybody can
still say "do it anyway". A claim ends at its time by itself, so a forgotten one never locks the machine.

It is a courtesy between people who trust each other, not a lock: a program that talks to ComfyUI or the chat
server directly is not stopped by it. `hikma gpu wait` is for those: it returns once the GPU is free."""

from __future__ import annotations

import contextlib
import threading
import time
import uuid
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import cast

from . import events, store
from .config import DATA
from .shapes import Claim
from .util import HikmaError

FILE = DATA / "gpu-claim.json"
LONGEST = 12 * 60  # minutes
_pass = threading.local()
_lock = threading.Lock()


class Booked(HikmaError):
    """The GPU is booked by someone else."""


class InUse(HikmaError):
    """Someone is using what this would take away."""


def claim(now: float | None = None) -> Claim | None:
    """The claim that stands now, or None. Read from the file each time: the command line is another process."""
    c = store.read_json(FILE, None, backup=False)
    if not isinstance(c, dict) or not c.get("id") or float(c.get("until", 0)) <= (time.time() if now is None else now):
        return None
    return cast(Claim, c)  # checked just above, as far as a file can be


def clock(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def describe(c: Mapping) -> str:
    return f"{c['by']} until {clock(c['until'])}" + (f" for {c['why']}" if c.get("why") else "")


def _write(c: dict | None) -> None:
    if c is None:
        FILE.unlink(missing_ok=True)
        return
    store.write_json(FILE, c, backup=False)  # an old booking must not come back


def start() -> None:
    """When the dashboard starts: a booking made before the computer last started ended with whatever held it."""
    c = claim()
    try:
        booted = time.time() - float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return
    if c and c.get("since", 0) < booted:
        _write(None)
        events.log_event("action", f"GPU booking by {c['by']} ended: the computer was restarted", "hikma")


def allow(over: bool = False, claim_id: str = "") -> None:
    """For the command line, which is one request from start to end."""
    _pass.over, _pass.claim = bool(over), str(claim_id or "")


@contextlib.contextmanager
def allowing(body) -> Iterator[None]:
    """While an action runs: what its caller said about the booking. `claim` is the holder's id; `over` means
    "I know it is booked, do it anyway"."""
    body = body if isinstance(body, dict) else {}
    _pass.over, _pass.claim = bool(body.get("over")), str(body.get("claim") or "")
    try:
        yield
    finally:
        _pass.over, _pass.claim = False, ""


def over() -> bool:
    return bool(getattr(_pass, "over", False))


def passes(c: Mapping | None) -> bool:
    return not c or over() or getattr(_pass, "claim", "") == c["id"]


def check(what: str, source: str = "hikma") -> None:
    """Called by everything that takes the GPU or its memory. `what` completes "… would get in its way"."""
    c = claim()
    if not c or getattr(_pass, "claim", "") == c["id"]:
        return
    if over():
        events.log_event("action", f"{what} although the GPU is booked by {describe(c)}", source)
        return
    raise Booked(f"The GPU is booked by {describe(c)}. {what} would get in its way. Wait, or add --over to do it anyway.")


def standing() -> str | None:
    """For work that waits by itself (scheduled actions, held jobs): why it should wait, or None."""
    c = claim()
    return f"the GPU is booked by {describe(c)}" if c else None


def gpu_claim(body: dict, source: str = "hikma") -> dict:
    """Book the GPU for some minutes. The same holder booking again moves the end."""
    try:
        minutes = float(body.get("minutes", 30))
    except (TypeError, ValueError):
        raise HikmaError("minutes must be a number") from None
    if not 1 <= minutes <= LONGEST:
        raise HikmaError(f"book the GPU for 1 to {LONGEST} minutes")
    by = " ".join(str(body.get("as") or source).split())[:60] or "someone"
    why = " ".join(str(body.get("why") or "").split())[:120]
    with _lock:
        c = claim()
        mine = c if c and (c["by"] == by or body.get("claim") == c["id"]) else None
        if c and not mine and not body.get("over"):
            raise Booked(f"The GPU is already booked by {describe(c)}. Wait for it to end, or add --over to take it over.")
        new = {
            "id": mine["id"] if mine else uuid.uuid4().hex[:8],
            "by": by,
            "why": why or (mine.get("why", "") if mine else ""),
            "since": mine["since"] if mine else time.time(),
            "until": time.time() + minutes * 60,
        }
        _write(new)
    events.log_event("action", f"GPU booked by {describe(new)}" + (f" (taken over from {c['by']})" if c and not mine else ""), source)
    return {"message": f"The GPU is booked by {describe(new)}", "id": new["id"], "until": new["until"]}


def gpu_release(body: dict, source: str = "hikma") -> str:
    """End the booking. Its holder gives the id or the name it was booked under; anybody else says `over`."""
    with _lock:
        c = claim()
        if not c:
            return "The GPU is not booked"
        by = " ".join(str(body.get("as") or source).split())[:60]
        if not (body.get("id") == c["id"] or body.get("claim") == c["id"] or by == c["by"] or body.get("over")):
            raise Booked(f"The GPU is booked by {describe(c)}. Only its holder ends that, or add --over to end it for them.")
        _write(None)
    events.log_event("action", f"GPU booking by {c['by']} ended", source)
    return "The GPU is free to book again"


def using(s: dict) -> list[dict]:
    """What uses the GPU now, from a status: jobs, tools and chat requests."""
    out = []
    c = s.get("comfy") or {}
    if c.get("running"):
        p = c.get("progress") or {}
        step = f", step {p['step']} of {p['total']}" if p.get("total") else ""
        out.append({"kind": "comfy", "text": f"a ComfyUI job{' (' + c['model'] + ')' if c.get('model') else ''}{step}"})
    if c.get("pending"):
        out.append({"kind": "queue", "text": f"{c['pending']} queued ComfyUI job{'s' if c['pending'] != 1 else ''}"})
    for r in (s.get("tools") or {}).get("running", []):
        if r.get("gpu", True):
            out.append({"kind": "tool", "text": f"the tool {r.get('label', '')}".strip()})
    for j in s.get("chat_jobs") or []:
        out.append({"kind": "chat", "text": f"a chat request to {j.get('name') or j.get('model')}"})
    out += [{"kind": "other", "text": f"{name}, which Hikma did not start"} for name in s.get("gpu_others") or []]
    return out


def view(s: dict) -> dict:
    """The booking, what uses the GPU now, and how long ago the chat model last answered."""
    c = claim()
    recent = s.get("chat_recent") or []
    ram = (s.get("machine") or {}).get("ram") or {}
    return {
        "claim": c and {**c, "left": int(c["until"] - time.time())},
        "using": using(s),
        "free": not c and not using(s),
        "chat_idle": int(time.time() - recent[0]["t"]) if recent and recent[0].get("t") else None,
        "ram_free": ram["total"] - ram["used"] if ram.get("total") else None,
    }


ACTIONS = {
    "gpu-claim": lambda b, src: gpu_claim(b, src),
    "gpu-release": lambda b, src: gpu_release(b, src),
}
