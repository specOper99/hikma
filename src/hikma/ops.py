"""Server-management views for the AI server dashboard: processes, containers, listening ports,
hardware and sensors, network, logins, journal search, scheduled actions and alert rules."""

import json
import os
import pwd
import re
import threading
import time
import urllib.parse
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import booking, events, llm, log, settings, status, store, system, undo
from .config import CHAT_UNIT, COMFY_UNIT, DASH_PORT, DASH_UNIT, DATA, SERVICES, SHARES, SPEECH_UNIT, UID
from .util import BAD_DATA, HikmaError, run


def start_scheduler() -> None:
    threading.Thread(target=_scheduler_loop, daemon=True).start()
    check_last_shutdown()


def _number(pattern: str, file: str) -> int:
    """A number out of a file of the kernel's; 0 when it is not there."""
    m = re.search(pattern, rd(file, "") or "")
    return int(m.group(1)) if m else 0


def rd(p, default=None) -> Any:
    try:
        return Path(p).read_text().strip()
    except (OSError, ValueError):
        return default


HZ = os.sysconf("SC_CLK_TCK")


PAGE = os.sysconf("SC_PAGE_SIZE")


_users = {}


def uname(uid) -> str:
    if uid not in _users:
        try:
            _users[uid] = pwd.getpwuid(uid).pw_name
        except KeyError:
            _users[uid] = str(uid)
    return _users[uid]


_cpu_prev = {"t": 0, "ticks": {}}


PROTECTED = {
    "systemd",
    "gnome-shell",
    "Xwayland",
    "dbus-daemon",
    "dbus-broker",
    "pipewire",
    "wireplumber",
    "gnome-session-binary",
    "gdm-wayland-session",
    "dockerd",
    "rootlesskit",
    "containerd",
    "tailscaled",
    "sshd",
    "earlyoom",
}


KNOWN = {
    "llama-server": "Chat / speech server",
    "tailscaled": "Tailscale",
    "dockerd": "Docker",
    "earlyoom": "Memory guard",
    "ntfy": "Phone alerts",
    "open-webui": "Open WebUI",
    "gnome-shell": "Desktop",
}


def _label(comm, cmd) -> str | None:
    if "ComfyUI/main.py" in cmd or ("comfyui" in cmd.lower() and "python" in comm):
        return "ComfyUI"
    if "open_webui" in cmd or "open-webui" in cmd:
        return "Open WebUI"
    if "hikma" in cmd and ("serve" in cmd or "aictl" in cmd):
        return "This dashboard"
    return KNOWN.get(comm)


def processes(limit=2000) -> dict:
    now = time.time()
    gpu = system.gpu_by_process()
    mem_total = _number(r"MemTotal:\s+(\d+)", "/proc/meminfo") * 1024
    ncpu = os.cpu_count() or 1
    ticks, out = {}, []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            stat = (p / "stat").read_text()
            comm = stat[stat.index("(") + 1 : stat.rindex(")")]
            f = stat[stat.rindex(")") + 2 :].split()
            utime, stime, threads, start = int(f[11]), int(f[12]), int(f[17]), int(f[19])
            rss = int(f[21]) * PAGE
            uid = p.stat().st_uid
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
        except (OSError, ValueError, IndexError):
            continue
        pid = int(p.name)
        t = utime + stime
        ticks[pid] = t
        prev = _cpu_prev["ticks"].get(pid)
        dt = now - _cpu_prev["t"]
        cpu = round((t - prev) / HZ / dt * 100, 1) if prev is not None and 0 < dt < 120 else 0.0
        out.append(
            {
                "pid": pid,
                "name": comm,
                "cmd": cmd[:300] or f"[{comm}]",
                "user": uname(uid),
                "own": uid == UID,
                "cpu": cpu,
                "rss": rss,
                "mem_pct": round(rss / mem_total * 100, 1),
                "gpu": gpu.get(p.name),  # None: no GPU memory, or another user's program (not readable)
                "threads": threads,
                "state": f[0],
                "start": int(_boot_time() + start / HZ),
                "label": _label(comm, cmd),
                "protected": comm in PROTECTED or pid in (1, os.getpid()),
            }
        )
    _cpu_prev.update(t=now, ticks=ticks)
    load = rd("/proc/loadavg", "0 0 0").split()
    totals = {
        "count": len(out),
        "running": sum(1 for x in out if x["state"] == "R"),
        "threads": sum(x["threads"] for x in out),
        "load": [float(x) for x in load[:3]],
        "cpus": ncpu,
        "cpu": round(sum(x["cpu"] for x in out), 1),
    }
    # the kernel's own threads hold no memory and cannot be stopped: they are counted, and listed only while busy
    shown = sorted((x for x in out if x["rss"] or x["cpu"]), key=lambda x: (-x["cpu"], -x["rss"]))
    return {"totals": totals, "items": shown[:limit]}


_bt = {}


def _boot_time() -> int:
    if "t" not in _bt:
        _bt["t"] = _number(r"btime (\d+)", "/proc/stat")
    return _bt["t"]


def proc_signal(body, source="hikma") -> str:
    pid, sig = int(body.get("pid", 0)), body.get("signal", "term")
    if sig not in ("term", "kill"):
        raise HikmaError("signal must be term or kill")
    p = Path(f"/proc/{pid}")
    if pid <= 1 or not p.exists():
        raise HikmaError("no such process")
    if p.stat().st_uid != UID:
        raise HikmaError("only your own processes can be stopped from here; system processes belong to their services")
    comm = rd(p / "comm", "?")
    if comm in PROTECTED or pid == os.getpid():
        raise HikmaError(f"{comm} keeps the desktop, Docker or the network running, so it can't be stopped from here")
    cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
    if body.get("name") and body["name"] != comm:
        raise HikmaError("that process ID now belongs to a different program; refresh and try again")
    os.kill(pid, 15 if sig == "term" else 9)
    label = _label(comm, cmd) or comm
    events.log_event("action", f"{'Stopped' if sig == 'term' else 'Force-stopped'} process {label} (pid {pid})", source)
    return f"Sent {'stop' if sig == 'term' else 'force stop'} to {label}"


def containers() -> dict:
    rc, out = run(["docker", "ps", "-a", "--format", "{{json .}}"], timeout=10)
    if rc != 0:
        return {"error": out[-300:], "items": []}
    items = []
    for line in out.splitlines():
        try:
            c = json.loads(line)
        except ValueError:
            continue
        items.append(
            {
                "name": c["Names"],
                "id": c["ID"],
                "image": c["Image"],
                "state": c["State"],
                "status": c["Status"],
                "ports": c.get("Ports", ""),
                "created": c.get("CreatedAt", "")[:16],
                "networks": c.get("Networks", ""),
                "managed": c["Names"] in ("open-webui", "ntfy"),
            }
        )
    rc, st = run(["docker", "stats", "--no-stream", "--format", "{{json .}}"], timeout=15)
    stats = {}
    for line in (st or "").splitlines():
        try:
            s = json.loads(line)
            stats[s["Name"]] = {
                "cpu": s.get("CPUPerc"),
                "mem": s.get("MemUsage", "").split(" / ")[0],
                "net": s.get("NetIO"),
                "pids": s.get("PIDs"),
            }
        except BAD_DATA:
            pass
    for c in items:
        c.update(stats.get(c["name"], {}))
    return {"items": items}


def container_action(body, source="hikma") -> str:
    name, action = str(body.get("name", "")), body.get("action")
    if action not in ("start", "stop", "restart"):
        raise HikmaError("action must be start, stop or restart")
    names = {c["name"] for c in containers()["items"]}
    if name not in names:
        raise HikmaError("no such container")
    rc, out = run(["docker", action, name], timeout=120)
    if rc != 0:
        raise HikmaError(out[-300:])
    events.log_event("action", f"{dict(start='Started', stop='Stopped', restart='Restarted')[action]} container {name}", source)
    return f"Container {name}: {action} done"


def container_logs(name, n=200) -> str:
    if not re.match(r"^[\w.-]+$", name or ""):
        raise HikmaError("bad container name")
    _rc, out = run(["docker", "logs", "--tail", str(max(1, min(int(n), 2000))), "--timestamps", name], timeout=15)
    return out


def _port(url) -> int | None:
    return urllib.parse.urlsplit(url).port


# well-known ports, then this machine's services and Tailscale shares from the config
PORTS = {
    631: "Printing (CUPS)",
    53: "DNS resolver",
    22: "SSH",
    5353: "Local device discovery (mDNS)",
    41641: "Tailscale connection (WireGuard)",
    323: "Clock sync (chrony)",
    5355: "Local name lookup (LLMNR)",
}
PORTS.update({port: v["label"] for v in SERVICES.values() if v.get("health") and (port := _port(v["health"]))})
PORTS[DASH_PORT] = "This dashboard"
PORTS.update({ext: f"{label} (Tailscale)" for ext, local, label in SHARES.values() if ext != local})


def ports() -> list[dict]:
    _rc, out = run(["ss", "-tulnpH"], timeout=10)
    seen, items = set(), []
    for line in (out or "").splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        proto, local = parts[0], parts[4]
        m = re.match(r"^\[?(.*?)\]?(?:%(\S+))?:(\d+|\*)$", local)
        if not m or m.group(3) == "*":
            continue
        addr, iface, port = m.group(1), m.group(2), int(m.group(3))
        proc = re.search(r'users:\(\("([^"]+)",pid=(\d+)', line)
        if addr in ("127.0.0.1", "::1", "127.0.0.53", "127.0.0.54") or addr.startswith("127."):
            scope = "this machine"
        elif iface == "tailscale0" or addr.startswith("100.") or addr.lower().startswith("fd7a:115c"):
            scope = "your tailnet"
        elif addr in ("0.0.0.0", "*", "::"):
            scope = "every network"
        else:
            scope = "local network"
        key = (proto, port, scope)
        if key in seen:
            continue
        seen.add(key)
        if port > 32768 and scope == "this machine" and port not in PORTS:
            continue  # short-lived internal ports (llama.cpp model workers, etc.)
        items.append(
            {
                "proto": proto,
                "port": port,
                "addr": addr,
                "scope": scope,
                "name": PORTS.get(port),
                "process": proc.group(1) if proc else None,
            }
        )
    items.sort(key=lambda x: ({"every network": 0, "local network": 1, "your tailnet": 2, "this machine": 3}[x["scope"]], x["port"]))
    return items


_net_prev = {"t": 0, "v": {}}


CHIPS = {
    "k10temp": "CPU",
    "amdgpu": "GPU",
    "nvme": "SSD",
    "acpitz": "Motherboard",
    "mt7925_phy0": "Wi-Fi",
    "r8169_0_c100:00": "Ethernet",
}


def _sensors() -> list[dict]:
    """Temperatures, fans and the graphics chip's power, as the kernel's drivers report them."""
    sensors = []
    for h in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        chip = rd(h / "name", "?")
        nice = CHIPS.get(chip, chip)
        for t in sorted(h.glob("temp*_input")):
            v = rd(t)
            if v is None:
                continue
            lab = rd(h / t.name.replace("_input", "_label"))
            crit = rd(h / t.name.replace("_input", "_crit"))
            sensors.append(
                {"chip": nice, "label": lab, "temp": round(int(v) / 1000, 1), "crit": int(crit) / 1000 if crit and int(crit) > 0 else None}
            )
        for f in sorted(h.glob("fan*_input")):
            sensors.append({"chip": nice, "label": "fan", "rpm": int(rd(f, "0"))})
        if chip == "amdgpu":
            f = next(iter(sorted(h.glob("power*_average")) + sorted(h.glob("power*_input"))), None)
            if f:
                sensors.append({"chip": nice, "label": "power", "watts": round(int(rd(f, "0")) / 1e6, 1)})
    return sensors


def _part(c: dict) -> dict:
    """One partition, and how full it is when it is mounted."""
    mount = next((m for m in c.get("mountpoints") or [] if m), None)
    try:
        st = os.statvfs(mount) if mount else None
    except OSError:
        st = None
    usage = {"total": (st.f_blocks - st.f_bfree + st.f_bavail) * st.f_frsize, "free": st.f_bavail * st.f_frsize} if st else None
    return {"name": c["name"], "size": c["size"], "fs": c.get("fstype"), "mount": mount, "usage": usage}


def _disks() -> list[dict]:
    _, out = run(["lsblk", "-J", "-b", "-o", "NAME,SIZE,TYPE,MODEL,MOUNTPOINTS,FSTYPE,ROTA,TRAN"], timeout=10)
    try:
        found = [d for d in json.loads(out)["blockdevices"] if d["type"] == "disk"]
    except (ValueError, KeyError, TypeError):
        return []  # no lsblk here, or it said something else
    disks = []
    for d in found:
        nv = Path(f"/sys/block/{d['name']}/device")
        disks.append(
            {
                "name": d["name"],
                "size": d["size"],
                "model": (d.get("model") or rd(nv / "model") or "").strip(),
                "firmware": rd(nv / "firmware_rev"),
                "kind": "NVMe SSD" if d["name"].startswith("nvme") else "SSD" if d.get("rota") is False else "disk",
                "parts": [_part(c) for c in d.get("children") or []],
            }
        )
    return disks


def _addresses() -> dict[str, list[str]]:
    _rc, out = run(["ip", "-j", "addr"], timeout=5)
    try:
        return {
            i["ifname"]: [f"{a['local']}/{a['prefixlen']}" for a in i.get("addr_info", []) if a.get("scope") == "global"]
            for i in json.loads(out)
        }
    except (ValueError, KeyError, TypeError):
        return {}


def _network() -> list[dict]:
    """The network connections, and how fast each moved data since the last look."""
    now, nets, addrs = time.time(), [], _addresses()
    cur = {}
    for n in sorted(Path("/sys/class/net").iterdir()):
        if n.name == "lo" or n.name.startswith(("veth", "docker", "br-")):
            continue
        rx, tx = int(rd(n / "statistics/rx_bytes", "0")), int(rd(n / "statistics/tx_bytes", "0"))
        cur[n.name] = (rx, tx)
        prev, dt = _net_prev["v"].get(n.name), now - _net_prev["t"]
        speed = rd(n / "speed")
        nets.append(
            {
                "name": n.name,
                "state": rd(n / "operstate"),
                "mac": rd(n / "address"),
                "addrs": addrs.get(n.name, []),
                "speed": int(speed) if speed and speed.lstrip("-").isdigit() and int(speed) > 0 else None,
                "wifi": (n / "wireless").exists() or n.name.startswith("wl"),
                "rx": rx,
                "tx": tx,
                "rx_rate": (rx - prev[0]) / dt if prev and 0 < dt < 120 else None,
                "tx_rate": (tx - prev[1]) / dt if prev and 0 < dt < 120 else None,
            }
        )
    _net_prev.update(t=now, v=cur)
    return nets


def hardware() -> dict:
    cpuinfo = rd("/proc/cpuinfo", "")
    model = (re.search(r"model name\s*:\s*(.+)", cpuinfo) or [None, "?"])[1]
    mhz = [float(x) for x in re.findall(r"cpu MHz\s*:\s*([\d.]+)", cpuinfo)]
    mem = {k: int(v) * 1024 for k, v in re.findall(r"^(\w+):\s+(\d+) kB", rd("/proc/meminfo", ""), re.M)}
    return {
        "cpu": {
            "model": model,
            "cores": os.cpu_count(),
            "mhz": round(sum(mhz) / len(mhz)) if mhz else None,
            "mhz_max": round(max(mhz)) if mhz else None,
            "load": [float(x) for x in rd("/proc/loadavg", "0 0 0").split()[:3]],
        },
        "mem": {
            "total": mem.get("MemTotal"),
            "available": mem.get("MemAvailable"),
            "cached": mem.get("Cached"),
            "swap_total": mem.get("SwapTotal"),
            "swap_free": mem.get("SwapFree"),
        },
        "sensors": _sensors(),
        "disks": _disks(),
        "net": _network(),
        "uptime": int(float(rd("/proc/uptime", "0").split()[0])),
        "boots": boots(),
        "bios": {k: rd(f"/sys/class/dmi/id/{k}") for k in ("sys_vendor", "product_name", "board_name", "bios_version", "bios_date")},
    }


_boots = {"t": 0, "v": []}


def boots() -> list[dict]:
    if time.time() - _boots["t"] < 300:
        return _boots["v"]
    _rc, out = run(["journalctl", "--list-boots", "--no-pager", "-o", "json"], timeout=15)
    v = []
    try:
        for b in json.loads(out)[-15:]:
            bid = b.get("boot_id")
            v.append(
                {
                    "index": b.get("index"),
                    "id": bid,
                    "first": b.get("first_entry", 0) / 1e6,
                    "last": b.get("last_entry", 0) / 1e6,
                    "clean": None if b.get("index") == 0 else _clean_end(bid),
                }
            )
    except BAD_DATA:
        pass
    v.reverse()
    _boots.update(t=time.time(), v=v)
    return v


_clean = {}


CLEAN_RE = "^Reached target .*(System Reboot|System Power Off|System Halt|System Shutdown|Power-Off|Final Step)"


def _clean_end(boot_id) -> bool | None:
    """Did that start end with a proper shutdown? (A crash, freeze or power loss leaves no shutdown target in the log.)"""
    if boot_id not in _clean:
        rc, out = run(["journalctl", "-b", boot_id, "_PID=1", "--no-pager", "-q", "-o", "cat", "-g", CLEAN_RE, "-n", "1"], timeout=20)
        _clean[boot_id] = bool(out.strip()) if rc in (0, 1) else None
    return _clean[boot_id]


def check_last_shutdown() -> None:
    """Once per start: if the previous run ended without a shutdown, restore what was running and say so."""

    def work() -> None:
        time.sleep(20)
        from . import recovery  # imported here: recovery and the black box import this module

        recovery.check_last_stop(boots())

    threading.Thread(target=work, daemon=True).start()


VISITORS = {}


def seen(source, path) -> None:
    """Remember which devices use the dashboard (called for every API request)."""
    if source and path.startswith("/api/"):
        v = VISITORS.setdefault(source, {"first": time.time(), "count": 0})
        v.update(last=time.time(), count=v["count"] + 1)


def sessions() -> dict:
    _, out = run(["loginctl", "list-sessions", "--no-legend"], timeout=5)
    items = []
    try:
        for line in out.splitlines():
            f = line.split()
            if len(f) < 3 or not f[0].isdigit():
                continue
            _rc, d = run(
                [
                    "loginctl",
                    "show-session",
                    f[0],
                    "-p",
                    "Remote",
                    "-p",
                    "RemoteHost",
                    "-p",
                    "Service",
                    "-p",
                    "Type",
                    "-p",
                    "Timestamp",
                    "-p",
                    "TTY",
                    "-p",
                    "State",
                    "-p",
                    "Class",
                ],
                timeout=5,
            )
            kv = dict(line.split("=", 1) for line in d.splitlines() if "=" in line)
            if kv.get("Class") not in ("user", "user-early", "user-light"):
                continue
            items.append(
                {
                    "id": f[0],
                    "user": f[2],
                    "tty": kv.get("TTY"),
                    "service": kv.get("Service"),
                    "type": kv.get("Type"),
                    "remote": kv.get("Remote") == "yes",
                    "host": kv.get("RemoteHost") or None,
                    "state": kv.get("State"),
                    "since": kv.get("Timestamp"),
                }
            )
    except BAD_DATA:
        pass
    vis = [{"device": k.removeprefix("dashboard (").rstrip(")"), **v} for k, v in VISITORS.items()]
    vis.sort(key=lambda x: -x["last"])
    return {"logins": items, "dashboard": vis[:20]}


LOG_UNITS = {
    "all": None,
    "chat": ("system", CHAT_UNIT),
    "speech": ("system", SPEECH_UNIT),
    "comfyui": ("user", COMFY_UNIT),
    "dashboard": ("user", DASH_UNIT),
    "tailscale": ("system", "tailscaled.service"),
    "docker": ("user", "docker.service"),
    "memory-guard": ("system", "nohang.service"),
    "updates": ("system", "apt-daily-upgrade.service"),
    "kernel": "kernel",
    "user": "user-all",
}


SINCE = {"15m": "-15min", "1h": "-1h", "6h": "-6h", "24h": "-24h", "7d": "-7d", "boot": None, "prev": "prev"}


LEVELS = {"errors": "3", "warnings": "4", "info": "6", "all": "7"}


def log_search(p) -> dict:
    unit, since, level = p.get("unit", "all"), p.get("since", "1h"), p.get("level", "warnings")
    if unit not in LOG_UNITS or since not in SINCE or level not in LEVELS:
        raise HikmaError("bad filter")
    n = max(10, min(int(p.get("n", 300)), 2000))
    q = (p.get("q") or "").strip()[:120]
    cmd = [
        "journalctl",
        "--no-pager",
        "-o",
        "json",
        "-n",
        str(n),
        "-p",
        LEVELS[level],
        "--output-fields=MESSAGE,PRIORITY,_SYSTEMD_UNIT,_SYSTEMD_USER_UNIT,SYSLOG_IDENTIFIER,_COMM,_PID",
    ]
    u = LOG_UNITS[unit]
    if u == "kernel":
        cmd.append("-k")
    elif u == "user-all":
        cmd.append("--user")
    elif u:
        cmd += (["--user"] if u[0] == "user" else []) + ["-u", u[1]]
    cmd += ["-b", "-1"] if since == "prev" else ["--since", SINCE[since]] if SINCE[since] else ["-b"]
    if q:
        cmd += ["--case-sensitive=false", "-g", re.escape(q)]
    _rc, out = run(cmd, timeout=30)
    items = []
    for line in (out or "").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        msg = e.get("MESSAGE")
        if isinstance(msg, list):
            msg = bytes(msg).decode(errors="replace")
        items.append(
            {
                "t": int(e.get("__REALTIME_TIMESTAMP", 0)) / 1e6,
                "p": int(e.get("PRIORITY", 6)),
                "src": (
                    e.get("_SYSTEMD_UNIT") or e.get("_SYSTEMD_USER_UNIT") or e.get("SYSLOG_IDENTIFIER") or e.get("_COMM") or ""
                ).removesuffix(".service"),
                "msg": (msg or "")[:2000],
            }
        )
    items.reverse()
    return {"items": items, "truncated": len(items) >= n, "units": list(LOG_UNITS)}


SCHED_FILE = None


_sched_lock = threading.Lock()


SCHED_ACTIONS = {
    "mode": {"label": "Switch mode", "keys": {"mode": ["chat", "video", "on", "off"]}},
    "model": {"label": "Chat model", "keys": {"action": ["load", "unload"], "model": "model"}},
    "service": {"label": "Service", "keys": {"action": ["start", "stop", "restart"], "name": "service"}},
    "comfy-free": {"label": "Free ComfyUI memory", "keys": {}},
    "power": {"label": "Power profile", "keys": {"profile": ["performance", "balanced", "power-saver"]}},
    "updates-check": {"label": "Check for updates", "keys": {}},
    "updates-install": {"label": "Install updates", "keys": {}},
    "model-updates-check": {"label": "Look for newer models", "keys": {"pages": ["skip", "read"]}},
    "cleanup": {"label": "Clean up", "keys": {"kind": ["docker", "journal", "comfy-temp", "staging"]}},
    "backup-now": {"label": "Back up Hikma's settings", "keys": {}},
    "reboot": {"label": "Restart the computer", "keys": {}},
}


QUIET_ACTIONS = ("updates-check", "cleanup", "backup-now", "model-updates-check")  # these take nothing a running job needs


DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _sched_path() -> Path:
    return DATA / "schedule.json"


def schedule() -> list[dict]:
    return store.read_json(_sched_path(), [])


def _sched_write(items) -> None:
    store.write_json(_sched_path(), items)


def describe(item) -> str:
    a, b = item["action"], item.get("body", {})
    if a == "mode":
        return f"Switch to {b.get('mode')} mode"
    if a == "model":
        return f"{b.get('action', '').capitalize()} {llm.model_label(b.get('model', '?'))}"
    if a == "service":
        return f"{b.get('action', '').capitalize()} {SERVICES.get(b.get('name'), {}).get('label', b.get('name'))}"
    if a == "power":
        return f"Power profile: {b.get('profile')}"
    if a == "cleanup":
        return f"Clean up: {b.get('kind')}"
    if a == "model-updates-check":
        return "Look for newer models" + (" and read their pages" if b.get("pages") == "read" else "")
    return SCHED_ACTIONS[a]["label"]


def schedule_save(body, source="hikma") -> str:
    it = body.get("item") or {}
    a = it.get("action")
    if a not in SCHED_ACTIONS:
        raise HikmaError("unknown action")
    b = {}
    for k, allowed in SCHED_ACTIONS[a]["keys"].items():
        v = (it.get("body") or {}).get(k)
        if allowed == "model":
            ok = v in llm.model_meta()
        elif allowed == "service":
            ok = v in SERVICES
        else:
            ok = v in allowed
        if not ok:
            raise HikmaError(f"choose a valid {k}")
        b[k] = v
    if a == "reboot":
        b = {"confirm": "restart"}
    tm = str(it.get("time", ""))
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", tm):
        raise HikmaError("time must be HH:MM")
    days = sorted({int(d) for d in it.get("days", []) if str(d).isdigit() and 0 <= int(d) <= 6})
    if not days:
        raise HikmaError("choose at least one day")
    with _sched_lock:
        items = schedule()
        old = next((x for x in items if x["id"] == it.get("id")), None)
        new = {
            "id": old["id"] if old else uuid.uuid4().hex[:8],
            "action": a,
            "body": b,
            "time": tm,
            "days": days,
            "enabled": bool(it.get("enabled", True)),
            "when_idle": bool(it.get("when_idle", True)),
            "last": old.get("last") if old else None,
        }
        new["title"] = describe(new)
        items = [new if x["id"] == new["id"] else x for x in items] if old else [*items, new]
        _sched_write(items)
    events.log_event(
        "action", f"{'Changed' if old else 'Added'} scheduled action: {new['title']} at {tm} ({', '.join(DAYS[d] for d in days)})", source
    )
    return "Saved"


def schedule_delete(body, source="hikma") -> str:
    with _sched_lock:
        items = schedule()
        it = next((x for x in items if x["id"] == body.get("id")), None)
        if not it:
            raise HikmaError("no such scheduled action")
        _sched_write([x for x in items if x["id"] != it["id"]])

    def back() -> str:
        with _sched_lock:
            now = [x for x in schedule() if x["id"] != it["id"]]
            _sched_write([*now[: items.index(it)], it, *now[items.index(it) :]])
        return "It is scheduled again"

    undo.offer(f"removed scheduled action {it['title']}", back)
    events.log_event("action", f"Removed scheduled action: {it['title']}", source)
    return "Removed"


def _busy() -> str | None:
    s = status.cached_status()
    if s["comfy"].get("running"):
        return "a ComfyUI job is running"
    if s.get("chat_jobs"):
        return "a chat request is running"
    live = (s.get("tools") or {}).get("running") or []
    if live:
        return f"{live[0].get('label') or 'a tool'} is running"
    return booking.standing()


def _run_item(it, manual=False) -> dict:
    src = f"schedule ({it['title']})" if not manual else "dashboard (run now)"
    why = _busy() if it.get("when_idle", True) and it["action"] not in QUIET_ACTIONS else None
    if why:
        res = {"t": time.time(), "ok": False, "text": f"skipped: {why}"}
        events.log_event("action", f"Scheduled action skipped ({why}): {it['title']}", "schedule")
    else:
        try:
            from .actions import ACTIONS  # imported here: the action table itself imports this module

            if it["action"] not in SCHED_ACTIONS:  # a schedule file that was edited or restored by hand
                raise HikmaError("this is not an action Hikma schedules")
            msg = ACTIONS[it["action"]](dict(it.get("body", {})), src)
            res = {"t": time.time(), "ok": True, "text": str(msg)[:300]}
        except Exception as e:  # noqa: BLE001 - a scheduled action may fail in any way
            res = {"t": time.time(), "ok": False, "text": str(e)[:300]}
            events.log_event("error", f"Scheduled action failed: {it['title']}: {e}", "schedule")
    with _sched_lock:
        items = schedule()
        for x in items:
            if x["id"] == it["id"]:
                x["last"] = res
        _sched_write(items)
    return res


def schedule_run(body, source="hikma") -> str:
    it = next((x for x in schedule() if x["id"] == body.get("id")), None)
    if not it:
        raise HikmaError("no such scheduled action")
    r = _run_item(it, manual=True)
    if not r["ok"]:
        raise HikmaError(r["text"])
    return r["text"]


def next_run(it, now=None) -> float | None:
    now = now or datetime.now()
    hh, mm = map(int, it["time"].split(":"))
    for add in range(0, 8):
        d = datetime.fromtimestamp(now.timestamp() + add * 86400).replace(hour=hh, minute=mm, second=0, microsecond=0)
        if d.weekday() in it["days"] and d > now:
            return d.timestamp()
    return None


def schedule_view() -> dict:
    items = schedule()
    for it in items:
        it["next"] = next_run(it) if it["enabled"] else None
    return {"items": items, "actions": {k: v for k, v in SCHED_ACTIONS.items()}, "days": DAYS}


def _scheduler_loop() -> None:
    done = set()
    while True:
        try:
            now = datetime.now()
            key_min = now.strftime("%Y-%m-%d %H:%M")
            for it in schedule():
                if (
                    it["enabled"]
                    and now.weekday() in it["days"]
                    and now.strftime("%H:%M") == it["time"]
                    and (it["id"], key_min) not in done
                ):
                    done.add((it["id"], key_min))
                    threading.Thread(target=_run_item, args=(it,), daemon=True).start()
            if len(done) > 500:
                done.clear()
        except Exception as e:  # noqa: BLE001 - the clock goes on
            log.error("scheduler", "a tick failed", e)
        time.sleep(15)


ACTIONS = {
    "proc-signal": lambda b, src: proc_signal(b, src),
    "container": lambda b, src: container_action(b, src),
    "schedule-save": lambda b, src: schedule_save(b, src),
    "schedule-delete": lambda b, src: schedule_delete(b, src),
    "schedule-run": lambda b, src: schedule_run(b, src),
    "alert-rules": lambda b, src: settings.alert_rules_set(b, src),
}


GET = {
    "/api/processes": lambda p: processes(),
    "/api/containers": lambda p: containers(),
    "/api/container-logs": lambda p: {"text": container_logs(p.get("name"), p.get("n", 200))},
    "/api/ports": lambda p: ports(),
    "/api/hardware": lambda p: hardware(),
    "/api/sessions": lambda p: sessions(),
    "/api/log-search": lambda p: log_search(p),
    "/api/schedule": lambda p: schedule_view(),
    "/api/alert-rules": lambda p: settings.alert_rules(),
}
