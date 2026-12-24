"""Black box: what was the machine doing just before it stopped, and why did it stop?

A sudden stop leaves no message, so the evidence has to be on disk already. While the dashboard runs, a reading
is written and synced every few seconds. After a start that follows a sudden stop, the last readings, the last
log lines, and the reset reason the AMD kernel logs are combined into a report in plain words.
"""

from __future__ import annotations

import json
import os
import re
import statistics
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
    out = {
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
    if (s.get("ups") or {}).get("status"):
        out["ups"] = s["ups"]["status"]
    return out


def trim(path: Path, keep: int = KEEP_LINES) -> None:
    lines = path.read_text().splitlines(keepends=True)
    if len(lines) > keep:
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(lines[-keep:]))
        tmp.replace(path)


def boot_id() -> str:
    return (read("/proc/sys/kernel/random/boot_id") or "unknown").replace("-", "")


def uptime() -> float:
    return float((read("/proc/uptime") or "0").split()[0])


def _record() -> None:
    boot = boot_id()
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
    threading.Thread(target=_watch_network, args=(boot_id(),), daemon=True).start()


# ---------- how long the network took to come back ----------
# After a power cut the router has to start too, so the network returns much later than after a normal start.
# After a fault in this machine alone, the router never went away.

STARTS_KEEP = 40
_net = {"watching": False}


def starts() -> dict:
    """For each recent start: seconds from power-on until the router answered (None: it never did)."""
    try:
        return json.loads((folder() / "starts.json").read_text())
    except (OSError, ValueError):
        return {}


def gateway(route_table: str) -> str | None:
    """The router's address, from the kernel's routing table (/proc/net/route)."""
    for line in route_table.splitlines()[1:]:
        f = line.split()
        if len(f) > 3 and f[1] == "00000000" and int(f[3], 16) & 2:
            return ".".join(str(b) for b in reversed(bytes.fromhex(f[2])))
    return None


def _watch_network(boot: str) -> None:
    if uptime() > 180 or boot in starts():
        return  # the dashboard was restarted later: nothing to learn about the start itself
    _net["watching"] = True
    net = None
    try:
        while uptime() < 900:
            gw = gateway(read("/proc/net/route") or "")
            if gw and run(["ping", "-c", "1", "-W", "1", gw], timeout=5)[0] == 0:
                net = round(uptime(), 1)
                break
            time.sleep(2)
        known = {**starts(), boot: {"net": net, "t": round(time.time())}}
        known = dict(sorted(known.items(), key=lambda kv: kv[1]["t"])[-STARTS_KEEP:])
        folder().mkdir(parents=True, exist_ok=True)
        tmp = folder() / "starts.tmp"
        tmp.write_text(json.dumps(known))
        tmp.replace(folder() / "starts.json")
    finally:
        _net["watching"] = False


def wait_for_network(longest: float = 160) -> None:
    """Give the router time to come back, so the report can say whether it had lost power too."""
    end = time.time() + longest
    while _net["watching"] and time.time() < end:
        time.sleep(3)


def power_evidence(entry: dict | None, usual: list[float]) -> str | None:
    """ "cut": the network came back much later than usual, so the router lost power too. "alone": it was up as usual."""
    if not entry or len(usual) < 2:
        return None
    base, net = statistics.median(usual), entry.get("net")
    if net is None or net >= max(base * 2, base + 20):
        return "cut"
    return "alone" if net <= base + 10 else None


# ---------- explaining ----------


def reset_reasons(kernel_log: str) -> list[str]:
    return [m.group(2).strip() for m in RESET.finditer(kernel_log)]


def logs_reasons(release: str) -> bool:
    """AMD reset reasons are logged by Linux 6.16 and newer."""
    m = re.match(r"(\d+)\.(\d+)", release or "")
    return bool(m) and (int(m.group(1)), int(m.group(2))) >= (6, 16)


def verdict(reasons: list[str], can_tell: bool, last: dict | None, evidence: str | None = None) -> dict:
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
    if not reasons and can_tell and last and last.get("ups") in ("battery", "low"):
        return {
            "cause": "cut",
            "title": "Power cut: the UPS battery ran out",
            "sure": "likely",
            "advice": "The power was out for longer than the battery lasts. Let Hikma shut the machine down before the "
            "battery is empty (Hardware page), or use a larger UPS.",
        }
    if not reasons and can_tell and evidence == "cut":
        return {
            "cause": "cut",
            "title": "Power cut: the network was down too",
            "sure": "likely",
            "advice": "After this stop the network took much longer than usual to come back, so the router lost power as "
            "well. The machine is fine: put it and the router on a battery backup (UPS).",
        }
    if not reasons and can_tell and evidence == "alone":
        return {
            "cause": "power",
            "title": "Lost power on its own",
            "sure": "likely",
            "advice": "The network was up as usual when it started again, so the router kept its power. Unless the router "
            "is on a battery, the fault is at this machine: try another wall socket, check the cable, then suspect the "
            "power supply.",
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
    if causes <= {"power", "cut"}:
        out.append("None left a reset reason, so they all look like a loss of power rather than a software crash.")
        cuts = sum(r["verdict"]["cause"] == "cut" for r in reports)
        if cuts:
            out.append(f"After {cuts} of them the network was down too, which points to power cuts and not to this machine.")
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


def _facts(b: dict, following: dict) -> dict:
    """What is known about one stop, gathered from the logs and the saved readings."""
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
    return {
        "id": b["id"],
        "ended": max(b["last"], last["t"] if last else 0),
        "ran": b["last"] - b["first"],
        "off": following["first"] - max(b["last"], last["t"] if last else 0),
        "kernel": release(first),
        "reasons": reset_reasons(after or ""),
        "can_tell": logs_reasons(release(new) or ""),
        "last": last,
        "samples": samples,
        "log": [x[:240] for x in (tail or "").splitlines() if not NOISE.search(x)][-15:],
    }


def _report(b: dict, following: dict, known: dict, usual: list[float]) -> dict:
    """One stop. The facts are kept on disk, because the logs and readings they come from expire; the verdict is
    worked out each time, so that new evidence and better advice reach old reports too."""
    keep = _saved(b["id"])
    try:
        out, stored = json.loads(keep.read_text()), True
    except (OSError, ValueError):
        out, stored = _facts(b, following), False
    entry = known.get(following["id"])
    fresh = "net" not in out and entry is not None and not entry.get("pending")
    if fresh:
        out["net"] = entry
    if (fresh and stored) or (not stored and out["samples"]):
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text(json.dumps({k: v for k, v in out.items() if k != "verdict"}))
    can_tell = out.get("can_tell", (out.get("verdict") or {}).get("cause") != "unknown")
    out["verdict"] = verdict(out["reasons"], can_tell, out["last"], power_evidence(out.get("net") or entry, usual))
    return out


def crashes(fresh: bool = False) -> dict:
    if fresh or _cache["v"] is None or time.time() - _cache["t"] > 600:
        bs = ops.boots()  # newest first
        known = starts()
        if _net["watching"] and uptime() > 150:
            known[boot_id()] = {"net": None, "pending": True}  # still no network, minutes after the start
        usual = [
            known[b["id"]]["net"]
            for i, b in enumerate(bs[:-1])
            if bs[i + 1]["clean"] is True and (known.get(b["id"]) or {}).get("net") is not None
        ]
        pairs = [(b, bs[i]) for i, b in enumerate(bs[1:]) if b["clean"] is False]
        with ThreadPoolExecutor(4) as ex:
            reports = list(ex.map(lambda p: _report(*p, known, usual), pairs))
        _cache.update(
            t=time.time(), v={"reports": reports, "starts": max(0, len(bs) - 1), "pattern": pattern(reports, max(0, len(bs) - 1))}
        )
    return _cache["v"]


# ---------- when the power goes ----------

POWER = ("power", "cut")  # causes that mean the mains went, not the computer
RISK_AT = 3  # this many cuts around one hour of the day make it a risky hour


def all_stops() -> list[dict]:
    """Every sudden stop Hikma knows of: those still in the system log, and the reports saved before the log expired."""
    seen = {r["id"]: {"ended": r["ended"], "off": r.get("off"), "cause": r["verdict"]["cause"]} for r in crashes()["reports"]}
    for f in (folder() / "reports").glob("*.json"):
        if f.stem in seen:
            continue
        try:
            r = json.loads(f.read_text())
            cause = verdict(r.get("reasons") or [], r.get("can_tell", True), r.get("last"))["cause"]
            seen[f.stem] = {"ended": r["ended"], "off": r.get("off"), "cause": cause}
        except (OSError, ValueError, KeyError):
            continue
    return sorted(seen.values(), key=lambda s: s["ended"])


def risk(hours: list[int], hour: int) -> dict | None:
    """Cuts in the three hours around this hour of the day; None while that is too few to call it a pattern."""
    around = lambda h: hours[(h - 1) % 24] + hours[h % 24] + hours[(h + 1) % 24]
    n = around(hour)
    if n < RISK_AT:
        return None
    # the next hour of the day that is not risky itself: when held work can start
    safe = next(((hour + k) % 24 for k in range(1, 24) if around(hour + k) < RISK_AT), None)
    return {"n": n, "from": (hour - 1) % 24, "to": (hour + 2) % 24, "safe": safe}


def calendar(stops: list[dict], now: float, days: int = 30) -> dict:
    """When the power went in the last `days` days: per hour of the day, per weekday and per day, and how long it stayed off."""
    cuts = [s for s in stops if s.get("cause") in POWER and now - days * 86400 <= s["ended"] <= now]
    hours, weekdays, per_day = [0] * 24, [0] * 7, {}
    for s in cuts:
        lt = time.localtime(s["ended"])
        hours[lt.tm_hour] += 1
        weekdays[lt.tm_wday] += 1
        day = time.strftime("%Y-%m-%d", lt)
        per_day[day] = per_day.get(day, 0) + 1
    by_day = []
    for back in range(days - 1, -1, -1):
        day = time.strftime("%Y-%m-%d", time.localtime(now - back * 86400))
        by_day.append({"day": day, "n": per_day.get(day, 0)})
    offs = sorted(s["off"] for s in cuts if s.get("off") is not None and s["off"] >= 0)
    return {
        "days": days,
        "total": len(cuts),
        "last7": sum(1 for s in cuts if s["ended"] >= now - 7 * 86400),
        "last": max((s["ended"] for s in cuts), default=None),
        "hours": hours,
        "weekdays": weekdays,
        "by_day": by_day,
        "off_median": statistics.median(offs) if offs else None,
        "off_longest": offs[-1] if offs else None,
        "risk": risk(hours, time.localtime(now).tm_hour),
    }


_cal: dict = {"t": 0.0, "v": None}


def power_calendar(fresh: bool = False) -> dict:
    if fresh or _cal["v"] is None or time.time() - _cal["t"] > 600:
        _cal.update(t=time.time(), v=calendar(all_stops(), time.time()))
    return _cal["v"]


def risk_now() -> dict | None:
    """For a warning before long work: is this an hour of the day in which the power often goes? Never slow: it
    only answers from a calendar that is already worked out."""
    if time.time() - _cal["t"] > 600 and not _cal.get("busy"):
        _cal["busy"] = True

        def work():
            try:
                power_calendar(fresh=True)
            finally:
                _cal["busy"] = False

        threading.Thread(target=work, daemon=True).start()
    v = _cal["v"]
    return risk(v["hours"], time.localtime().tm_hour) if v else None


GET = {"/api/crashes": lambda p: crashes(), "/api/power-calendar": lambda p: power_calendar()}
