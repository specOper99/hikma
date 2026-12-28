"""Tailscale: this machine's name, sharing services on the tailnet, Tailscale SSH, devices."""

import json
import time

from . import events
from .config import SHARES, TAILSCALE
from .util import BAD_DATA, HikmaError, run

_ts_cache = {}


def tailscale_info(refresh=False) -> dict:
    """DNS name, owner login and peers (cached; peers refreshed on request). Empty when Tailscale is turned off."""
    if not TAILSCALE:
        return {}
    # At boot this can run before Tailscale is up: a missing name or owner is retried every 5 s, never kept.
    missing = not _ts_cache.get("dns") or not _ts_cache.get("owner")
    if refresh or not _ts_cache or (missing and time.time() - _ts_cache.get("tried", 0) > 5):
        _ts_cache["tried"] = time.time()
        _rc, out = run(["tailscale", "status", "--json"])
        try:
            d = json.loads(out)
            me = d["Self"]
            if not me.get("DNSName"):
                raise ValueError("tailscale not ready")
            _ts_cache["dns"] = me["DNSName"].rstrip(".")
            _ts_cache["owner"] = d.get("User", {}).get(str(me.get("UserID")), {}).get("LoginName")
            _ts_cache["peers"] = [
                {
                    "name": p.get("HostName"),
                    "os": p.get("OS"),
                    "online": bool(p.get("Online")),
                    "ips": p.get("TailscaleIPs") or [],
                    "last_seen": p.get("LastSeen"),
                }
                for p in (d.get("Peer") or {}).values()
            ]
            _ts_cache["t"] = time.time()
        except BAD_DATA:
            _ts_cache.setdefault("dns", None)
            _ts_cache.setdefault("owner", None)
            _ts_cache.setdefault("peers", [])
    return _ts_cache


def share_url(name) -> str | None:
    dns = tailscale_info().get("dns")
    if not dns or name not in SHARES:
        return None
    port = SHARES[name][0]
    return f"https://{dns}" + ("" if port == 443 else f":{port}")


def shares() -> list:
    _rc, out = run(["tailscale", "serve", "status", "--json"])
    try:
        d = json.loads(out) if out.startswith("{") else {}
    except ValueError:
        d = {}
    tcp = d.get("TCP") or {}
    return [
        {
            "name": name,
            "label": label,
            "port": port,
            "local": local,
            "on": str(port) in tcp,
            "url": share_url(name),
            "locked": name == "dashboard",
        }
        for name, (port, local, label) in SHARES.items()
    ]


def share_action(name, on, allow_dashboard=False, source="hikma") -> str:
    if name not in SHARES:
        raise HikmaError(f"unknown share '{name}'. Shares: {', '.join(SHARES)}")
    if name == "dashboard" and not allow_dashboard:
        raise HikmaError("the dashboard's own sharing can only be changed from the command line")
    port, local, label = SHARES[name]
    cmd = (
        ["tailscale", "serve", "--bg", f"--https={port}", f"http://127.0.0.1:{local}"]
        if on
        else ["tailscale", "serve", f"--https={port}", "off"]
    )
    rc, out = run(cmd)
    if rc:
        raise HikmaError(out[-300:])
    events.log_event("action", f"{label} {'shared on' if on else 'no longer shared on'} Tailscale", source)
    return f"{label}: {'shared on Tailscale' if on else 'no longer shared'}"


def ssh_state() -> bool | None:
    _rc, out = run(["tailscale", "debug", "prefs"])
    try:
        return bool(json.loads(out).get("RunSSH"))
    except BAD_DATA:
        return None


def ssh_action(on, source="hikma") -> str:
    rc, out = run(["tailscale", "set", f"--ssh={'true' if on else 'false'}"])
    if rc:
        raise HikmaError(out[-300:])
    events.log_event("action", f"Tailscale SSH turned {'on' if on else 'off'}", source)
    return f"Tailscale SSH: {'on' if on else 'off'}"


def devices() -> list:
    info = tailscale_info(refresh=time.time() - _ts_cache.get("t", 0) > 60)
    return sorted(info.get("peers", []), key=lambda p: (not p["online"], (p["name"] or "").lower()))


def device_name(ip) -> str:
    for p in tailscale_info().get("peers", []):
        if ip in p["ips"]:
            return p["name"]
    return "this computer" if ip in ("127.0.0.1", None) else ip
