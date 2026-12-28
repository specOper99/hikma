"""Machine readings: CPU, memory, GPU (amdgpu sysfs), temperatures, power profile, disk usage."""

import collections
import os
import re
import shutil
import time
from pathlib import Path

from .config import HOME, PROFILES, STORAGE, UID
from .shapes import Disk
from .util import HikmaError, read, run


def gpu_dir() -> Path | None:
    for c in sorted(Path("/sys/class/drm").glob("card*/device")):
        if (c / "mem_info_gtt_total").exists():
            return c
    return None


def machine() -> dict:
    m = quick()
    m["uptime"] = float((read("/proc/uptime", "0") or "0").split()[0])
    rc, out = run(["powerprofilesctl", "get"])
    m["power_profile"] = out if rc == 0 else None
    return m


def quick() -> dict:
    """The readings that need no other program: cheap enough to take every few seconds."""
    m = {}
    g = gpu_dir()
    if g:
        hw = next(g.glob("hwmon/hwmon*"), None)
        num = lambda p: int(read(p, "0") or 0)
        power_uw = 0
        if hw:
            power_uw = num(hw / "power1_average") if (hw / "power1_average").exists() else num(hw / "power1_input")
        m["gpu"] = {
            "mem_used": num(g / "mem_info_gtt_used") + num(g / "mem_info_vram_used"),
            "mem_total": num(g / "mem_info_gtt_total") + num(g / "mem_info_vram_total"),
            "busy": num(g / "gpu_busy_percent"),
            "temp": num(hw / "temp1_input") / 1000 if hw else None,
            "power": round(power_uw / 1e6, 1) if power_uw else None,
        }
    cpu_temp = None
    for hw in Path("/sys/class/hwmon").glob("hwmon*"):
        if read(hw / "name") == "k10temp":
            cpu_temp = int(read(hw / "temp1_input", "0")) / 1000
    mem = {}
    for line in (read("/proc/meminfo", "") or "").splitlines():
        k, v = line.split(":", 1)
        mem[k] = int(v.split()[0]) * 1024
    du = disk()
    m["cpu"] = {"temp": cpu_temp, "load": os.getloadavg()[0], "cores": os.cpu_count()}
    m["ram"] = {"used": mem.get("MemTotal", 0) - mem.get("MemAvailable", 0), "total": mem.get("MemTotal", 0)}
    m["disk"] = du
    return m


OWNER_SLOTS = 3  # services of the owner's own that get a line and a colour; more are counted with "Other apps"


def disk(path: str | Path = "/") -> Disk:
    """Room on a disk in bytes. Linux keeps some blocks for root: `total` leaves them out, as `df` does, so
    that a disk with nothing left for the owner is 100% full and not 95%."""
    du = shutil.disk_usage(path)
    return {"used": du.used, "free": du.free, "total": du.used + du.free}


def with_children(pid) -> set[str]:
    """A process and the processes it started, as /proc names."""
    pids = {str(pid)}
    for _ in range(3):  # a service is often a launcher that starts the real program
        more = set()
        for p in pids:
            for child in Path(f"/proc/{p}/task").glob("*/children"):
                more.update((read(child, "") or "").split())
        if more <= pids:
            break
        pids |= more
    return pids


def gpu_by_process() -> dict[str, int]:
    """GPU memory of each of this user's processes, as {pid: bytes}: other users' cannot be read without root."""
    out = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if proc.stat().st_uid != UID:
                continue
            seen = {}
            for fd in (proc / "fdinfo").iterdir():
                txt = fd.read_text()
                if "drm-client-id" not in txt:
                    continue
                cid = gtt = None
                for line in txt.splitlines():
                    if line.startswith("drm-client-id:"):
                        cid = line.split()[1]
                    elif line.startswith("drm-total-gtt:"):
                        val, unit = line.split()[1:3]
                        gtt = int(val) * {"KiB": 1024, "MiB": 2**20, "GiB": 2**30}.get(unit, 1)
                if cid and gtt:
                    seen[cid] = gtt
            if seen:
                out[proc.name] = sum(seen.values())
        except (OSError, ValueError, KeyError, IndexError):
            continue
    return out


def gpu_breakdown(total_used, comfy_pid, owners=None) -> list:
    """GPU memory per owner. Only this user's processes can be measured; the chat and speech servers
    run as their own user, so their share is the remainder. `owners` are the owner's own services,
    {label: main pid}: the first few get a line of their own."""
    comfy_pids = with_children(comfy_pid) if comfy_pid else set()
    slots = list(owners or {})[:OWNER_SLOTS]  # a service keeps its place, and so its colour, whether or not it runs
    mine = {label: with_children((owners or {})[label]) for label in slots if (owners or {})[label]}
    per = collections.Counter()
    names = {}
    for pid, held in gpu_by_process().items():
        key = "ComfyUI" if pid in comfy_pids else next((lbl for lbl, pids in mine.items() if pid in pids), "Other apps")
        per[key] += held
        if key == "Other apps":
            name = read(f"/proc/{pid}/comm", "?")
            names[name] = names.get(name, 0) + held
    rest = max(0, total_used - sum(per.values()))
    top = sorted(names.items(), key=lambda kv: -kv[1])[:4]
    return [
        {"name": "Chat & speech servers", "bytes": rest, "estimated": True, "slot": 1},
        {"name": "ComfyUI", "bytes": per["ComfyUI"], "slot": 2},
        {"name": "Other apps", "bytes": per["Other apps"], "detail": ", ".join(n for n, _ in top), "slot": 3},
        # a colour belongs to a service, whether or not it holds memory now
        *({"name": label, "bytes": per[label], "slot": 4 + slots.index(label), "custom": True} for label in mine),
    ]


def set_power(profile) -> str:
    if profile not in PROFILES:
        raise HikmaError(f"power profile must be one of: {', '.join(PROFILES)}")
    rc, out = run(["powerprofilesctl", "set", profile])
    if rc:
        raise HikmaError(out or "could not change the power profile")
    return f"Power profile: {profile}"


def meminfo() -> dict:
    mem = {}
    for line in (read("/proc/meminfo", "") or "").splitlines():
        k, v = line.split(":", 1)
        mem[k] = int(v.split()[0]) * 1024
    return mem


_storage = {"t": 0, "items": []}


def refresh_storage() -> None:
    items = []
    for label, path in STORAGE:
        _, out = run(["du", "-sb", path], timeout=300)
        try:
            items.append({"name": label, "path": path, "bytes": int(out.split()[0])})
        except (ValueError, IndexError):
            pass
    _rc, out = run(["docker", "system", "df", "--format", "{{.Type}}|{{.Size}}"])
    total = 0
    for line in out.splitlines():
        m = re.match(r".*\|([\d.]+)\s*([kMGT]?B)", line)
        if m:
            total += float(m.group(1)) * {"B": 1, "kB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}.get(m.group(2), 1)
    if total:
        items.append({"name": "Docker (Open WebUI)", "path": str(HOME / ".local/share/docker"), "bytes": int(total)})
    _storage.update(t=time.time(), items=sorted(items, key=lambda i: -i["bytes"]))
