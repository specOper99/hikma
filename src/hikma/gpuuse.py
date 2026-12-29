"""Programs on the GPU that Hikma did not start: a game, a notebook, another chat server, a script in a terminal.

They count as using the GPU while they work on it, so that what waits for a free GPU waits for them too, and they are
named wherever the dashboard says what uses the GPU. A program that only holds memory (a browser draws with the GPU
all day) is not counted. Who works on the GPU cannot be read without root; it is worked out: the GPU is busy, nothing
of Hikma runs on it, and a program that computes on it is there.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

from . import system
from .config import SERVICES
from .util import read

LARGE = 4 * 2**30  # holds this much: a model or a game, and not a window on the screen
SOME = 2**29
BUSY = 30  # percent
QUIET = 60  # seconds it still counts after it was last seen at work: a program pauses between two steps
KFD = Path("/sys/class/kfd/kfd/proc")  # who computes with ROCm
_seen: dict[str, float] = {}  # name: when it was last at work


def ours(pid: str) -> bool:
    """Part of a service, or a run of a tool, that Hikma controls."""
    group = str(read(f"/proc/{pid}/cgroup", "") or "")
    units = [str(v["unit"]) for v in SERVICES.values() if v.get("unit")]
    return "hikma" in group or any(f"/{u}" in group for u in (x if "." in x else x + ".service" for x in units)) or "/docker" in group


def name_of(pid: str) -> str:
    """What a person would call it: the script, for a program that runs scripts."""
    comm = str(read(f"/proc/{pid}/comm", "") or "?")
    if not re.match(r"(python|node|bash|sh|ruby|perl|java)", comm):
        return comm
    try:
        args = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")[1:]
    except OSError:
        return comm
    if args[:1] == ["-m"] and len(args) > 1:
        return args[1][:40]
    script = next((a for a in args if a and not a.startswith("-")), "") if args[:1] != ["-c"] else ""
    return Path(script).name[:40] or comm


def others(held: dict[str, int] | None = None, own: set[str] | frozenset = frozenset()) -> list[dict]:
    """[{"name", "bytes"}], the largest first. `own`: processes already known to belong to a service."""
    held = system.gpu_by_process() if held is None else held
    sums: dict[str, int] = {}
    for pid, n in held.items():
        if pid in own or n < SOME or not (n >= LARGE or (KFD / pid).exists()) or ours(pid):
            continue
        name = name_of(pid)
        sums[name] = sums.get(name, 0) + n
    return [{"name": k, "bytes": n} for k, n in sorted(sums.items(), key=lambda kv: -kv[1])]


def note(busy: float | None, idle: bool, now: float | None = None, find=others) -> None:
    """Called with every reading: the GPU's load, and whether nothing of Hikma runs on it."""
    if idle and (busy or 0) >= BUSY:
        for p in find():
            _seen[p["name"]] = time.time() if now is None else now


def busy(now: float | None = None) -> list[str]:
    """The names of those that work on the GPU now."""
    now = time.time() if now is None else now
    for k in [k for k, t in _seen.items() if now - t > QUIET]:
        del _seen[k]
    return sorted(_seen)
