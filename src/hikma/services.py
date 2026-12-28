"""Start, stop and inspect the managed services (systemd units and Docker containers)."""

import re
from datetime import datetime

from . import booking, comfy, events, llm, status, tailscale
from .config import ALL, COMFY_LOG, DASH_UNIT, SERVICES, SHARES
from .util import HikmaError, http, run, tail_text


def systemctl(kind, *args) -> tuple[int, str]:
    base = ["systemctl", "--no-ask-password"] + (["--user"] if kind == "user" else [])
    return run(base + list(args), timeout=120)


_detail_cache = {}


def service_detail(name) -> dict:
    """Fixed description, with full model names for the llama.cpp servers (looked up once)."""
    base = SERVICES[name]["detail"]
    if name not in ("chat", "speech"):
        return base
    if name not in _detail_cache:
        names = []
        if name == "chat":
            for kv in llm.model_meta().values():
                n = kv.get("name")
                if n and n not in names:
                    names.append(n)
        else:
            _rc, out = run(["systemctl", "cat", SERVICES["speech"]["unit"]])
            m = re.search(r"\s-m\s+(\S+\.gguf)", out or "")
            if m:
                n, q = llm.full_name(m.group(1))
                names.append(n + (f" ({q})" if q else ""))
        _detail_cache[name] = base + (" · " + ", ".join(names) if names else "")
    return _detail_cache[name]


def unit_info(kind, unit) -> dict:
    _rc, out = systemctl(
        kind,
        "show",
        "--timestamp=unix",
        unit,
        "-p",
        "ActiveState",
        "-p",
        "SubState",
        "-p",
        "UnitFileState",
        "-p",
        "ActiveEnterTimestamp",
        "-p",
        "Result",
        "-p",
        "MainPID",
    )
    p = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    ts = p.get("ActiveEnterTimestamp", "").lstrip("@")
    return {
        "active": p.get("ActiveState", "unknown"),
        "sub": p.get("SubState", ""),
        "boot": p.get("UnitFileState") == "enabled",
        "since": int(ts) if ts.isdigit() else None,
        "result": p.get("Result"),
        "pid": int(p.get("MainPID") or 0),
    }


def docker_info(container) -> dict:
    rc, out = run(
        [
            "docker",
            "inspect",
            container,
            "--format",
            "{{.State.Status}}|{{.State.StartedAt}}|{{.HostConfig.RestartPolicy.Name}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}"
            "|{{.State.Pid}}",
        ]
    )
    if rc:
        return {"active": "missing", "sub": "", "boot": False, "since": None}
    status, started, policy, health, pid = ([*out.strip().split("|"), "", "", "", "", ""])[:5]
    active = {"running": "active", "restarting": "activating", "created": "inactive"}.get(status, "inactive")
    since = None
    if status == "running":
        try:  # 2026-12-21T16:55:01.123456789Z -> trim to microseconds for fromisoformat
            base, _, frac = started.rstrip("Z").partition(".")
            since = int(datetime.fromisoformat(base + "." + (frac + "000000")[:6] + "+00:00").timestamp())
        except (ValueError, AttributeError):
            pass
    return {
        "active": active,
        "sub": health or status,
        "boot": policy in ("always", "unless-stopped"),
        "since": since,
        "pid": int(pid) if pid.isdigit() else 0,
    }


def service_status(name) -> dict:
    s = SERVICES[name]
    info = docker_info(s["container"]) if s["kind"] == "docker" else unit_info(s["kind"], s["unit"])
    info.update(
        name=name,
        label=s["label"],
        detail=service_detail(name),
        kind=s["kind"],
        url=tailscale.share_url(name) if name in SHARES else None,
        boot_editable=s["kind"] in ("user", "docker"),
        custom=bool(s.get("custom")),
    )
    if "health" in s and info["active"] == "active":
        info["healthy"] = http(s["health"], timeout=2) is not None or (name == "comfyui" and comfy.working_quietly())
    return info


def _service_action(name, action) -> str:
    s = SERVICES[name]
    if s["kind"] == "docker":
        rc, out = run(["docker", action, s["container"]], timeout=120)
    else:
        rc, out = systemctl(s["kind"], action, s["unit"])
    if rc:
        if "Interactive authentication required" in out or "Access denied" in out:
            raise HikmaError(
                f"{s['label']}: no permission to {action} it without a password. A system service needs the polkit rule in "
                "packaging/polkit/ (see docs/setup.md); a service of your own is easier to run as a user service"
            )
        raise HikmaError(f"{s['label']}: {action} failed: {out[-300:]}")
    return f"{s['label']}: {action} done"


def service_action(name, action, source="hikma") -> str:
    if action not in ("start", "stop", "restart"):
        raise HikmaError("action must be start, stop or restart")
    if action != "start" and name in ("all", "chat", "comfyui"):
        booking.check(f"{'Stopping' if action == 'stop' else 'Restarting'} {'the AI services' if name == 'all' else name}", source)
    if name == "all":
        order = ALL if action == "stop" else list(reversed(ALL))
        msgs = []
        for n in order:
            status.note_action(n)
            msgs.append(_service_action(n, action))
        events.log_event("action", f"{ {'start': 'Started', 'stop': 'Stopped', 'restart': 'Restarted'}[action] } all AI services", source)
        return "\n".join(msgs)
    if name not in SERVICES:
        raise HikmaError(f"unknown service '{name}'. Services: {', '.join(SERVICES)}, all")
    status.note_action(name)
    msg = _service_action(name, action)
    verb = {"start": "Started", "stop": "Stopped", "restart": "Restarted"}[action]
    events.log_event("action", f"{verb} {SERVICES[name]['label']}", source)
    return msg


def boot_action(name, on, source="hikma") -> str:
    if name not in SERVICES:
        raise HikmaError(f"unknown service '{name}'")
    s = SERVICES[name]
    if s["kind"] == "system":
        raise HikmaError(f"{s['label']} is a system service; starting at boot is fixed (always on)")
    if s["kind"] == "docker":
        rc, out = run(["docker", "update", "--restart", "unless-stopped" if on else "no", s["container"]])
    else:
        rc, out = systemctl("user", "enable" if on else "disable", s["unit"])
    if rc:
        raise HikmaError(out[-300:])
    events.log_event("action", f"{s['label']} {'starts' if on else 'no longer starts'} at boot", source)
    return f"{s['label']}: {'starts' if on else 'does not start'} at boot"


def logs(name, n=100) -> str:
    n = max(1, min(int(n), 1000))
    if name == "dashboard":
        _, out = run(["journalctl", "--user", "-u", DASH_UNIT, "-n", str(n), "--no-pager", "-o", "short-iso"])
        return out
    if name not in SERVICES:
        raise HikmaError(f"unknown service '{name}'")
    s = SERVICES[name]
    if name == "comfyui":
        text = tail_text(COMFY_LOG, 400_000).replace("\r", "\n")
        out = "\n".join(text.splitlines()[-n:])
    elif s["kind"] == "docker":
        _, out = run(["docker", "logs", "--tail", str(n), s["container"]])
    else:
        _rc, out = run(
            ["journalctl"] + (["--user"] if s["kind"] == "user" else []) + ["-u", s["unit"], "-n", str(n), "--no-pager", "-o", "short-iso"]
        )
    return out
