"""Uptime history, health checks, alert muting and settings backup for the AI server dashboard."""

import json
import os
import shutil
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import admin, events, log, notify, ops, status, store, system, tailscale, tuning
from .config import COMFY, CONFIG_FILE, DATA, HELPER, LLAMA, LLAMA_INI, NTFY_URL, OPENWEBUI_URL, SERVICES, SPEECH_URL, TAILSCALE
from .util import BAD_DATA, NET_ERRORS, HikmaError, ask_here, read, run

UP_KEEP = 7 * 1440


_up = {"v": None, "dirty": False, "lock": threading.Lock()}


def _up_file() -> Path:
    return DATA / "uptime.json"


def _up_load() -> dict:
    if _up["v"] is None:
        _up["v"] = store.read_json(_up_file(), {})
    return _up["v"]


START_GRACE = 120  # seconds a service may take to answer after it starts, before that counts as an outage


def state_code(v, now=None) -> int:
    """1 = running, 2 = turned off, 0 = failed or not answering."""
    if v["active"] == "failed":
        return 0
    if v["active"] == "active" and v.get("healthy") is False:
        starting = v.get("since") and (now if now is not None else time.time()) - v["since"] < START_GRACE
        return 1 if starting else 0
    return 1 if v["active"] in ("active", "activating", "reloading") else 2


def record(snapshot) -> None:
    """Called by the sampler every few seconds; keeps the worst state seen in each minute."""
    minute = int(time.time() // 60)
    with _up["lock"]:
        d = _up_load()
        for v in snapshot.get("services", []):
            row = d.setdefault(v["name"], {})
            k = str(minute)
            c = state_code(v)
            old = row.get(k)
            # worst wins: failed beats running, running beats turned off
            row[k] = c if old is None else 0 if 0 in (old, c) else 1 if 1 in (old, c) else 2
        _up["dirty"] = True


def save() -> None:
    with _up["lock"]:
        if not _up["dirty"]:
            return
        cutoff = int(time.time() // 60) - UP_KEEP
        d = _up_load()
        for name in d:
            d[name] = {k: v for k, v in d[name].items() if int(k) >= cutoff}
        store.write_json(_up_file(), d, indent=None)
        _up["dirty"] = False


def uptime(rng="24h") -> dict:
    mins = {"24h": 1440, "7d": UP_KEEP}.get(rng, 1440)
    buckets = 48 if rng == "24h" else 56  # 30-minute or 3-hour strips
    per = mins // buckets
    now_m = int(time.time() // 60)
    start = now_m - mins + 1
    out = []
    with _up["lock"]:
        d = _up_load()
        labels = {v["name"]: v["label"] for v in (status.cached_status().get("services") or [])}
        for name in [s for s in SERVICES]:
            row = d.get(name, {})
            strip, counts, incidents, cur = [], {0: 0, 1: 0, 2: 0}, [], None
            for b in range(buckets):
                vals = [row.get(str(m)) for m in range(start + b * per, start + (b + 1) * per)]
                known = [x for x in vals if x is not None]
                strip.append(None if not known else 0 if 0 in known else 1 if 1 in known else 2)
            for m in range(start, now_m + 1):
                x = row.get(str(m))
                if x is not None:
                    counts[x] += 1
                if x == 0 and cur is None:
                    cur = [m, m]
                elif x == 0:
                    cur = [cur[0] if cur else m, m]
                elif cur is not None:
                    incidents.append(cur)
                    cur = None
            if cur:
                incidents.append(cur)
            on = counts[0] + counts[1]
            out.append(
                {
                    "name": name,
                    "label": labels.get(name, name),
                    "strip": strip,
                    "availability": round(counts[1] / on * 100, 2) if on else None,
                    "minutes": {"up": counts[1], "down": counts[0], "off": counts[2], "nodata": mins - sum(counts.values())},
                    "incidents": [{"start": a * 60, "end": (b + 1) * 60} for a, b in incidents[-10:]][::-1],
                }
            )
    first = min((int(k) for row in d.values() for k in row), default=now_m)
    return {"range": rng, "start": start * 60, "first": first * 60, "bucket_minutes": per, "services": out}


def _get(url, timeout=4) -> tuple:
    try:
        with ask_here(urllib.request.Request(url, headers={"User-Agent": "hikma"}), timeout=timeout) as r:
            return r.status, r.read(4000)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except NET_ERRORS as e:
        return None, str(e).encode()


def checks() -> dict:
    s = status.cached_status()
    svc = {v["name"]: v for v in s.get("services", [])}
    res = []

    def add(group, name, ok, detail, fix=None) -> None:
        res.append({"group": group, "name": name, "ok": ok, "detail": detail, "fix": fix})

    # services that answer
    for key, url, label in [
        ("chat", LLAMA + "/v1/models", "Chat API answers"),
        ("speech", SPEECH_URL + "/health", "Speech-to-text answers"),
        ("comfyui", COMFY + "/system_stats", "ComfyUI answers"),
        ("openwebui", OPENWEBUI_URL + "/health", "Open WebUI answers"),
        ("alerts", NTFY_URL + "/v1/health", "Phone alert server answers"),
        # the owner's own services that gave an address to ask
        *((k, v["health"], f"{v['label']} answers") for k, v in SERVICES.items() if v.get("custom") and v.get("health")),
    ]:
        if key not in SERVICES:
            continue  # turned off in the config: nothing to check
        v = svc.get(key, {})
        if v.get("active") != "active":
            add(
                "Services",
                label,
                None,
                f"{v.get('label', key)} is {v.get('active', 'unknown')}"
                + (" (stopped on purpose?)" if v.get("active") == "inactive" else ""),
                f"Start it on the System page, or: hikma start {key}",
            )
            continue
        t0 = time.time()
        code, body = _get(url)
        ms = int((time.time() - t0) * 1000)
        add(
            "Services",
            label,
            code == 200,
            f"HTTP {code} in {ms} ms" if code else f"no answer: {body.decode(errors='replace')[:120]}",
            None if code == 200 else f"Check its logs, then restart it: hikma restart {key}",
        )
    _, out = run(["systemctl", "--failed", "--no-legend", "--plain"], timeout=10)
    _, out2 = run(["systemctl", "--user", "--failed", "--no-legend", "--plain"], timeout=10)
    failed = [line.split()[0] for line in (out + "\n" + out2).splitlines() if line.strip()]
    add(
        "Services",
        "No failed background services",
        not failed,
        ", ".join(failed[:6]) if failed else "none failed",
        "Look them up on the Logs page" if failed else None,
    )
    # network
    if TAILSCALE:
        ts = tailscale.tailscale_info()
        _, tj = run(["tailscale", "status", "--json"], timeout=10)
        try:
            st = json.loads(tj).get("BackendState")
        except BAD_DATA:
            st = None
        add(
            "Network",
            "Tailscale connected",
            st == "Running",
            f"{st or 'unknown'} · {ts.get('dns') or '?'}",
            None if st == "Running" else "Run: tailscale up",
        )
    try:
        t0 = time.time()
        socket.getaddrinfo("huggingface.co", 443)
        add("Network", "Internet name lookup (DNS)", True, f"{int((time.time() - t0) * 1000)} ms")
    except OSError as e:
        add("Network", "Internet name lookup (DNS)", False, str(e)[:100], "Check the Wi-Fi or router")
    t0 = time.time()
    code, _ = _get("https://huggingface.co/api/whoami-v2", timeout=8)
    add(
        "Network",
        "Internet reachable",
        code is not None,
        f"HTTPS answered in {int((time.time() - t0) * 1000)} ms" if code else "no answer",
        None if code else "Downloads and updates will fail until the connection is back",
    )
    _, ntp = run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], timeout=5)
    add("Network", "Clock in sync", ntp.strip() == "yes", "synchronised" if ntp.strip() == "yes" else "not synchronised")
    # resources
    m = s["machine"]
    free = (m["ram"]["total"] - m["ram"]["used"]) / 2**30
    add(
        "Resources",
        "Enough free memory",
        True if free >= 12 else None if free >= 6 else False,
        f"{free:.1f} GiB free",
        None if free >= 12 else "Unload the chat model or free ComfyUI memory",
    )
    du = system.disk()
    pct = du["used"] / max(1, du["total"]) * 100
    add(
        "Resources",
        "Disk has room",
        True if pct < 85 else None if pct < 95 else False,
        f"{du['free'] / 1e9:.0f} GB free ({pct:.0f}% used)",
        None if pct < 85 else "Remove unused models on the Models page",
    )
    g = m.get("gpu") or {}
    add(
        "Resources",
        "GPU found",
        bool(g.get("mem_total")),
        f"{g.get('mem_total', 0) / 2**30:.0f} GiB usable" if g.get("mem_total") else "no GPU data",
    )
    temp = max([x for x in (g.get("temp"), m["cpu"].get("temp")) if x] or [0])
    add("Resources", "Temperatures normal", True if temp < 85 else None if temp < 95 else False, f"hottest {temp:.0f}°C")
    # safety nets
    _, guard = run(["systemctl", "is-active", "nohang"], timeout=5)
    if guard.strip() != "active":
        _rc, guard2 = run(["systemctl", "is-active", "earlyoom"], timeout=5)
        guard = guard2 if guard2.strip() == "active" else guard
    add(
        "Safety",
        "Memory guard running",
        guard.strip() == "active",
        guard.strip() or "not installed",
        "Install a memory guard: see docs/strix-halo.md",
    )
    helper = os.path.exists(HELPER)
    safe = helper and admin.root_only(HELPER)
    add(
        "Safety",
        "Root helper installed",
        safe,
        HELPER if safe else f"{HELPER} can be changed by somebody other than root" if helper else "missing",
        None if safe else "sudo bash root/install.sh (from the Hikma folder)",
    )
    if "alerts" in SERVICES:
        nc = notify.notify_config()
        add("Safety", "Phone alerts on", bool(nc.get("enabled")), "on" if nc.get("enabled") else "off", "Turn them on in the Alerts panel")
    boots = ops.boots()
    prev = boots[1] if len(boots) > 1 else None
    add(
        "Safety",
        "Last shutdown was clean",
        None if not prev or prev["clean"] is None else prev["clean"],
        "yes"
        if prev and prev["clean"]
        else f"stopped suddenly at {time.strftime('%H:%M %b %d', time.localtime(prev['last']))}"
        if prev
        else "no earlier run",
        None if not prev or prev["clean"] else "See Logs → previous run",
    )
    reboot = os.path.exists("/var/run/reboot-required")
    add(
        "Safety",
        "No restart pending",
        not reboot,
        "a restart is needed to finish updates" if reboot else "none needed",
        "Restart on the System page when nothing is running" if reboot else None,
    )
    mute = notify.mute_state()
    add(
        "Safety",
        "Alerts not muted",
        None if mute["until"] else True,
        f"muted until {time.strftime('%H:%M', time.localtime(mute['until']))}" if mute["until"] else "not muted",
    )
    res += tuning.checks()
    return {
        "t": time.time(),
        "items": res,
        "summary": {
            "ok": sum(1 for r in res if r["ok"] is True),
            "warn": sum(1 for r in res if r["ok"] is None),
            "bad": sum(1 for r in res if r["ok"] is False),
        },
    }


_last: dict[str, Any] = {"v": None, "t": 0.0}  # what the checks said last, for the Overview
CHECKS_OLD = 600  # seconds
_checking = threading.Lock()


def run_checks() -> dict:
    """The checks, remembered."""
    v = checks()
    _last.update(v=v, t=time.time())
    return v


def _look_again() -> None:
    if _checking.acquire(blocking=False):  # one round at a time
        try:
            run_checks()
        finally:
            _checking.release()


def glance() -> dict:
    """What needs a person, in a few numbers: the checks by group (from the last round; an old one is repeated in the
    background, which takes some seconds), and what else went wrong. Each part says where to look, with the filter set."""
    if time.time() - _last["t"] > CHECKS_OLD and not _checking.locked():
        threading.Thread(target=_look_again, daemon=True).start()
    s, day = status.cached_status(), time.time() - 86400
    failed = [e for e in events.events(300) if e.get("kind") == "job_failed" and e["t"] > day]
    asks = [r for r in (s.get("tools") or {}).get("running", []) if r.get("ask")]
    lost = [t for t in s.get("tasks") or [] if t.get("status") == "failed"]
    return glance_of(_last["v"], len(failed), len(asks), len(lost), len(admin._updates["items"]))


def glance_of(found: dict | None, failed: int, asks: int, lost: int, updates: int) -> dict:
    parts: dict[str, dict] = {}
    for x in (found or {}).get("items", []):
        p = parts.setdefault(x["group"], {"id": x["group"], "n": 0, "warn": 0, "bad": 0})
        p["n"] += 1
        p["warn"] += x["ok"] is None
        p["bad"] += x["ok"] is False
    tiles = [
        {"id": "asks", "n": asks, "level": "warn", "href": "#tools"},
        {"id": "failed", "n": failed, "level": "bad", "href": "#activity?events.f.kind=job_failed&events.f.when=day"},
        {"id": "downloads", "n": lost, "level": "bad", "href": "#models"},
        {"id": "updates", "n": updates, "level": "info", "href": "#system"},
    ]
    return {"t": (found or {}).get("t"), "parts": list(parts.values()), "tiles": [t for t in tiles if t["n"]]}


BACKUP_PARTS = ("settings.json", "schedule.json", "notify.json", "webhooks.json", "templates.json", "model-notes.json")
BACKUP_KEEP = 14


def backup() -> dict:
    files = {}
    for name in BACKUP_PARTS:
        p = DATA / name
        if p.exists():
            try:
                files[name] = json.loads(p.read_text())
            except (OSError, ValueError):
                pass
    return {
        "kind": "hikma-backup",
        "version": 1,
        "created": time.time(),
        "host": tailscale.tailscale_info().get("dns"),
        "files": files,
        "llama_ini": read(LLAMA_INI, ""),
        "config_toml": read(CONFIG_FILE, "") if CONFIG_FILE else "",
        "note": "Restore puts back the parts under files. llama.ini and config.toml are there to look things up in; "
        "copy them into place by hand. Tokens and chat keys are never in a backup: make new ones.",
    }


def backup_list() -> list:
    d = DATA / "backups"
    files = sorted(d.glob("hikma-*.json"), reverse=True) if d.is_dir() else []
    return [{"name": f.name, "size": f.stat().st_size, "t": f.stat().st_mtime} for f in files]


def backup_now(body=None, source="hikma") -> str:
    """Save a backup in the data folder and keep the newest BACKUP_KEEP."""
    d = DATA / "backups"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    f = d / f"hikma-{time.strftime('%Y%m%d-%H%M%S')}.json"
    store.write_json(f, backup(), backup=False)
    for old in sorted(d.glob("hikma-*.json"), reverse=True)[BACKUP_KEEP:]:
        old.unlink()
    events.log_event("action", f"Saved a settings backup ({f.name})", source)
    return f"Backup saved: {f.name} (the newest {BACKUP_KEEP} are kept)"


def backup_file(name: str) -> Path | None:
    """A saved backup by name, or None. The name must be one of the listed files, so no path can be smuggled in."""
    return DATA / "backups" / name if name in {b["name"] for b in backup_list()} else None


def check_part(name, value) -> None:
    """A backup file can come from anywhere: what it puts back must pass the checks that saving it by hand would."""
    if name == "schedule.json":
        for it in value if isinstance(value, list) else []:
            if not isinstance(it, dict) or it.get("action") not in ops.SCHED_ACTIONS:
                raise HikmaError("schedule.json in the backup holds an action that Hikma does not schedule")
    if name == "webhooks.json":
        from . import webhooks  # imported here: only a restore needs it

        for hook in value if isinstance(value, list) else []:
            if not isinstance(hook, dict):
                raise HikmaError("webhooks.json in the backup is damaged")
            webhooks.check_url(str(hook.get("url", "")))


def restore(body, source="hikma") -> str:
    b = body.get("backup") or {}
    if b.get("kind") not in ("hikma-backup", "aictl-backup"):
        raise HikmaError("that is not a dashboard backup file")
    parts = [p for p in body.get("parts", ["settings.json", "schedule.json"]) if p in BACKUP_PARTS]
    done = []
    for p in parts:
        if p in b.get("files", {}):
            v = b["files"][p]
            if not isinstance(v, (dict, list)):
                raise HikmaError(f"{p} in the backup is damaged")
            check_part(p, v)
            dest = DATA / p
            if dest.exists():
                shutil.copy2(dest, dest.with_suffix(".before-restore"))
            store.write_json(dest, v, backup=False)
            done.append(p)
    if not done:
        raise HikmaError("nothing to restore")
    events.log_event("action", "Restored from backup: " + ", ".join(done), source)
    return "Restored " + ", ".join(done) + " (the previous files were kept as *.before-restore)"


_faults: dict[str, float] = {}  # what was reported -> when
FAULTS_KEEP = 20  # different faults in an hour; more than that is one fault with many faces


def page_error(body, source="hikma") -> str:
    """A part of a page failed in someone's browser. Noted once an hour for the same fault, with the details in the log."""
    where, error = (" ".join(str(body.get(k) or "").split())[:n] for k, n in (("where", 40), ("error", 200)))
    if not where or not error:
        raise HikmaError("say where, and what the error was")
    now = time.time()
    for k in [k for k, t in _faults.items() if now - t > 3600]:
        del _faults[k]
    key = f"{where}: {error}"
    if key not in _faults and len(_faults) < FAULTS_KEEP:
        _faults[key] = now
        events.log_event("error", f"A part of the page stopped working ({where}): {error}", source)
        log.error("page", f"a part of the page stopped working: {where}", what=error, stack=str(body.get("stack") or "")[:2000])
    return "Noted"


ACTIONS = {
    "page-error": page_error,
    "mute": lambda b, src: notify.mute_set(b, src),
    "restore": lambda b, src: restore(b, src),
    "backup-now": lambda b, src: backup_now(b, src),
}


GET = {
    "/api/uptime": lambda p: uptime(p.get("range", "24h")),
    "/api/checks": lambda p: run_checks(),
    "/api/glance": lambda p: glance(),
    "/api/mute": lambda p: notify.mute_state(),
    "/api/backups": lambda p: backup_list(),
}
