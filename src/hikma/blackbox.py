"""Black box: what was the machine doing just before it stopped, and why did it stop?

A sudden stop leaves no message, so the evidence has to be on disk already. While the dashboard runs, a reading
is written and synced every few seconds. After a start that follows a sudden stop, the last readings, the last
log lines, and the reset reason the AMD kernel logs are combined into a report in plain words.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import ops, status, system
from .config import DATA
from .util import read, run

GIB = 2**30
INTERVAL = 3  # seconds between readings
KEEP_LINES = 1200  # one hour of readings per run
KEEP_RUNS = 6
RESET = re.compile(r"Previous system reset reason \[(0x[0-9a-fA-F]+)\]: (.*)")
NOISE = re.compile(r"overlayfs|pam_unix|magicsock|netcheck|portmapper|apparmor=|session (opened|closed)", re.I)


def folder() -> Path:
    return DATA / "blackbox"


# ---------- recording ----------


def reading(m: dict, latest: dict | None, psi: str, now: float) -> dict:
    """One compact line: machine readings plus what was running."""
    g, s = m.get("gpu") or {}, latest or {}
    p = re.search(r"some avg10=([\d.]+)", psi or "")
    model = next((x.get("name") or x["id"] for x in s.get("models") or [] if x["status"] in ("loaded", "loading")), None)
    gib = lambda v: round(v / GIB, 1) if v is not None else None
    return {
        "t": round(now, 1),
        "gpu": g.get("busy"),
        "gpu_c": g.get("temp"),
        "watts": g.get("power"),
        "gpu_gib": gib(g.get("mem_used")),
        "free_gib": gib(m["ram"]["total"] - m["ram"]["used"]),
        "cpu_c": (m.get("cpu") or {}).get("temp"),
        "load": round((m.get("cpu") or {}).get("load") or 0, 1),
        "stall": float(p.group(1)) if p else None,
        "model": model,
        "job": bool((s.get("comfy") or {}).get("running")),
    }


def trim(path: Path, keep: int = KEEP_LINES) -> None:
    lines = path.read_text().splitlines(keepends=True)
    if len(lines) > keep:
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(lines[-keep:]))
        tmp.replace(path)


def _record() -> None:
    boot = (read("/proc/sys/kernel/random/boot_id") or "unknown").replace("-", "")
    folder().mkdir(parents=True, exist_ok=True)
    path = folder() / f"{boot}.jsonl"
    for old in sorted(folder().glob("*.jsonl"), key=lambda p: p.stat().st_mtime)[:-KEEP_RUNS]:
        old.unlink()
    n = 0
    while True:
        try:
            line = json.dumps(reading(system.quick(), status.LATEST, read("/proc/pressure/memory", "") or "", time.time()))
            with open(path, "a") as f:
                f.write(line + "\n")
                f.flush()
                os.fdatasync(f.fileno())  # on disk now: this may be the last line this run ever writes
            n += 1
            if n % 400 == 0:
                trim(path)
        except Exception as e:  # the recorder must never stop because of one bad reading
            print(f"blackbox: {e}", flush=True)
        time.sleep(INTERVAL)


def start() -> None:
    threading.Thread(target=_record, daemon=True).start()


# ---------- explaining ----------


def reset_reasons(kernel_log: str) -> list[str]:
    return [m.group(2).strip() for m in RESET.finditer(kernel_log)]


def logs_reasons(release: str) -> bool:
    """AMD reset reasons are logged by Linux 6.16 and newer."""
    m = re.match(r"(\d+)\.(\d+)", release or "")
    return bool(m) and (int(m.group(1)), int(m.group(2))) >= (6, 16)


def verdict(reasons: list[str], can_tell: bool, last: dict | None) -> dict:
    """The most likely cause, how sure that is, and what to do next."""
    text = " ".join(reasons).lower()
    if "thermal" in text:
        return {
            "cause": "heat",
            "title": "Shut itself off because of heat",
            "sure": "likely",
            "advice": "Clean the fans and vents, check that they spin, and try the Balanced power profile.",
        }
    if "sync flood" in text or "uncorrected" in text:
        return {
            "cause": "hardware",
            "title": "Hardware error",
            "sure": "likely",
            "advice": "Test the memory (memtest86+), update the BIOS, and undo any memory or power tuning.",
        }
    if "watchdog" in text:
        return {
            "cause": "freeze",
            "title": "Froze, and the watchdog restarted it",
            "sure": "likely",
            "advice": "Look for GPU hangs in the Strix Halo checks on the Health page.",
        }
    if "power button" in text:
        return {
            "cause": "button",
            "title": "Switched off with the power button",
            "sure": "likely",
            "advice": "If it had frozen first, look at the free memory just before the stop.",
        }
    if last and last.get("free_gib") is not None and last["free_gib"] < 3:
        return {
            "cause": "memory",
            "title": "Probably ran out of memory and froze",
            "sure": "possible",
            "advice": "Keep more memory free: the planner on the Models page shows what fits together.",
        }
    if not reasons and can_tell:
        return {
            "cause": "power",
            "title": "Power was cut, or it was switched off by hand",
            "sure": "likely",
            "advice": "The chip kept no reset reason, which is what a loss of power looks like. Did the lights or the router go "
            "off too? Then it was a power cut, and a battery backup (UPS) is the fix. If only this machine went off, try "
            "another wall socket and check the cable, then suspect the power supply.",
        }
    if reasons:
        return {
            "cause": "restart",
            "title": f"Restarted: {reasons[0]}",
            "sure": "possible",
            "advice": "Something restarted the machine without a normal shutdown.",
        }
    return {
        "cause": "unknown",
        "title": "Stopped without a trace",
        "sure": "unknown",
        "advice": "This kernel does not log why the machine restarted; Linux 6.16 or newer does.",
    }


def pattern(reports: list[dict], starts: int) -> str | None:
    """What several stops have in common, in one or two sentences."""
    if len(reports) < 2:
        return None
    out = [f"{len(reports)} of the last {starts} runs stopped suddenly."]
    causes = {r["verdict"]["cause"] for r in reports}
    if causes == {"power"}:
        out.append("None left a reset reason, so they all look like a loss of power rather than a software crash.")
    kernels = {r["kernel"] for r in reports if r["kernel"]}
    if len(kernels) > 1:
        out.append(f"It happened on {len(kernels)} different kernels, so the kernel is unlikely to be the cause.")
    seen = [r["last"] for r in reports if r["last"]]
    watts = [x["watts"] for x in seen if x.get("watts") is not None]
    if len(watts) > 1 and min(watts) < 45 < 80 < max(watts):
        out.append("It happened both idle and under load.")
    return " ".join(out)


def _history_file() -> list[list]:
    try:
        d = json.loads(status.HISTORY_FILE.read_text())
        return d["data"] if isinstance(d, dict) else d
    except (OSError, ValueError, KeyError):
        return []


def _samples(boot: str) -> list[dict]:
    out = []
    try:
        for line in (folder() / f"{boot}.jsonl").read_text().splitlines()[-100:]:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue  # the line being written when the power went
    except OSError:
        pass
    return out


def from_history(rows: list[list], start: float, end: float, ram_total: float) -> list[dict]:
    """Readings from the chart history (one every 10 s), for a stop from before the black box was running."""
    keys = ("t", "gpu_gib", "gpu", "gpu_c", "watts", "ram", "cpu_c")
    picked = [dict(zip(keys, r, strict=False)) for r in rows if start <= r[0] <= end and r[2] is not None]
    for x in picked:
        ram = x.pop("ram", None)
        x["free_gib"] = round(ram_total / GIB - ram, 1) if ram is not None else None
    return picked[-60:]


def _saved(boot: str) -> Path:
    return folder() / "reports" / f"{boot}.json"


_cache: dict = {"t": 0.0, "v": None}


def _report(b: dict, following: dict) -> dict:
    """One stop. Finished reports are kept on disk: the logs and readings they are made from expire."""
    keep = _saved(b["id"])
    try:
        return json.loads(keep.read_text())
    except (OSError, ValueError):
        pass
    j = ["journalctl", "--no-pager", "-q"]
    _, after = run([*j, "-b", following["id"], "-k", "-o", "cat", "-g", "Previous system reset reason"], timeout=20)
    _, first = run([*j, "-b", b["id"], "-k", "-o", "cat", "-g", "^Linux version", "-n", "1"], timeout=20)
    _, new = run([*j, "-b", following["id"], "-k", "-o", "cat", "-g", "^Linux version", "-n", "1"], timeout=20)
    _, tail = run([*j, "-b", b["id"], "-n", "60", "-o", "short-iso"], timeout=20)
    release = lambda s: (re.search(r"Linux version (\S+)", s or "") or [None, None])[1]
    samples = _samples(b["id"]) or from_history(
        list(status.HISTORY) or _history_file(), b["last"] - 600, following["first"] - 1, system.quick()["ram"]["total"]
    )
    last = samples[-1] if samples else None
    reasons = reset_reasons(after or "")
    out = {
        "id": b["id"],
        "ended": max(b["last"], last["t"] if last else 0),
        "ran": b["last"] - b["first"],
        "off": following["first"] - max(b["last"], last["t"] if last else 0),
        "kernel": release(first),
        "reasons": reasons,
        "last": last,
        "samples": samples,
        "log": [x[:240] for x in (tail or "").splitlines() if not NOISE.search(x)][-15:],
        "verdict": verdict(reasons, logs_reasons(release(new) or ""), last),
    }
    if samples:
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text(json.dumps(out))
    return out


def crashes() -> dict:
    if _cache["v"] is None or time.time() - _cache["t"] > 600:
        bs = ops.boots()  # newest first
        pairs = [(b, bs[i]) for i, b in enumerate(bs[1:]) if b["clean"] is False]
        with ThreadPoolExecutor(4) as ex:
            reports = list(ex.map(lambda p: _report(*p), pairs))
        _cache.update(
            t=time.time(), v={"reports": reports, "starts": max(0, len(bs) - 1), "pattern": pattern(reports, max(0, len(bs) - 1))}
        )
    return _cache["v"]


GET = {"/api/crashes": lambda p: crashes()}
