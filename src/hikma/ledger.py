"""What each job cost: how long it took, the most memory ComfyUI held, the lowest free memory, and the energy the
GPU used while it ran.

The sampler follows whatever is running. When a ComfyUI job or a tool ends, one row is kept. The rows answer "how
long will this take?" before the next run of the same kind, and "is this one slower than usual?" while it runs.
Nothing here asks the GPU or a model for anything: every number comes from files the kernel keeps anyway."""

from __future__ import annotations

import hashlib
import json
import statistics
import threading
import time

from .config import DATA

FILE = DATA / "ledger.json"
KEEP = 400  # rows kept
USUAL = 5  # runs a "usual" figure is taken from
GONE = 120  # seconds after which something that stopped being seen is no longer followed
_lock = threading.Lock()
_mem: dict = {"rows": None}
_live: dict[str, dict] = {}
_clock: dict = {"last": None}


def short(signature: str | None) -> str:
    """A workflow's signature is long; rows carry a short mark of it."""
    return hashlib.sha1((signature or "").encode()).hexdigest()[:12] if signature else ""


def _rows() -> list[dict]:
    if _mem["rows"] is None:
        try:
            v = json.loads(FILE.read_text())
            _mem["rows"] = [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []
        except (OSError, ValueError):
            _mem["rows"] = []
    return _mem["rows"]


def _save() -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(_rows(), separators=(",", ":")))
    tmp.replace(FILE)


def tick(running: dict[str, dict], watts: float | None, free: int | None, now: float | None = None) -> None:
    """Sampler hook, every few seconds. `running` names what runs now ("comfy:<job id>", "tool:<run id>") with
    what is known of each: `held`, the bytes ComfyUI holds, and `step`, the step a ComfyUI job is on."""
    now = time.time() if now is None else now
    last, _clock["last"] = _clock["last"], now
    dt = now - last if last is not None and 0 < now - last < 60 else 0
    for key in [k for k, e in _live.items() if k not in running and now - e["seen"] > GONE]:
        del _live[key]  # it ended without a word (ComfyUI was restarted, or the power went)
    for key, r in running.items():
        e = _live.setdefault(key, {"start": now, "wh": 0.0, "free_low": None, "peak": 0, "step": None, "step_at": None, "step_s": []})
        e["seen"] = now
        if watts and dt:
            e["wh"] += watts * dt / 3600
        if free is not None:
            e["free_low"] = free if e["free_low"] is None else min(e["free_low"], free)
        e["peak"] = max(e["peak"], r.get("held") or 0)
        step = r.get("step")
        if step is None or step == e["step"]:
            continue
        if e["step"] is not None and step > e["step"] and e["step_at"]:
            e["step_s"].append((now - e["step_at"]) / (step - e["step"]))
            del e["step_s"][:-40]
        e["step"], e["step_at"] = step, now


def _median(values: list) -> float | None:
    values = [v for v in values if v]
    return round(statistics.median(values), 1) if values else None


def live(key: str) -> dict | None:
    """What has been followed of something that runs now."""
    e = _live.get(key)
    if not e:
        return None
    return {"since": e["start"], "wh": round(e["wh"], 2), "free_low": e["free_low"], "peak": e["peak"], "step_s": _median(e["step_s"])}


def finished(key: str, row: dict, now: float | None = None) -> dict:
    """Something ended: keep one row, with what was followed while it ran."""
    e = _live.pop(key, None)
    row = {**row, "t": int(time.time() if now is None else now)}
    if e:
        row.update(wh=round(e["wh"], 2), free_low=e["free_low"], peak=e["peak"], step_s=_median(e["step_s"]))
    with _lock:
        rows = _rows()
        rows.append(row)
        del rows[:-KEEP]
        _save()
    return row


def usual(kind: str, name: str) -> dict | None:
    """What the last few good runs of the same thing took, or None if it never ran to its end here."""
    if not name:
        return None
    ok = [r for r in _rows() if r.get("kind") == kind and r.get("name") == name and r.get("ok") and r.get("took")][-USUAL:]
    if not ok:
        return None
    took = [r["took"] for r in ok]
    return {
        "runs": len(ok),
        "took": int(statistics.median(took)),
        "took_min": min(took),
        "took_max": max(took),
        "wh": _median([r.get("wh") for r in ok]),
        "step_s": _median([r.get("step_s") for r in ok]),
        "peak": max((r.get("peak") or 0 for r in ok), default=0) or None,
    }


def largest(what: str) -> dict | None:
    """The finished ComfyUI job of this kind ("image", "video") that held the most memory."""
    rows = [r for r in _rows() if r.get("kind") == "comfy" and r.get("what") == what and r.get("ok") and r.get("peak")]
    top = max(rows, key=lambda r: r["peak"], default=None)
    return top and {"peak": top["peak"], "name": top.get("label") or "a tool's job"}


def view(p: dict | None = None) -> dict:
    """The newest rows first. The ComfyUI jobs a tool queued are its steps: left out unless asked for."""
    p = p or {}
    try:
        n = max(1, min(int(p.get("n", 60)), KEEP))
    except ValueError:
        n = 60
    rows = [r for r in reversed(_rows()) if p.get("steps") or not r.get("step_of")]
    return {"rows": rows[:n], "total": len(rows)}


GET = {"/api/ledger": lambda p: view(p)}
