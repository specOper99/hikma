"""Phone push alerts through a self-hosted ntfy server, plus muting."""

import json
import os
import secrets
import threading
import time
import urllib.request

from . import events, settings, tailscale, webhooks
from .config import DATA, NTFY_URL, SHARES
from .util import HikmaError, http

NOTIFY_FILE = DATA / "notify.json"


NTFY_LOCAL = NTFY_URL


NOTIFY_KINDS = {
    "job_done": "A video or image job finished",
    "job_failed": "A job failed",
    "alert": "Problems: a service failed, memory almost full, GPU hot, disk full",
    "newer": "The check for newer models found something new",
    "ask": "A tool waits for your answer before it goes on",
}


PUSH_STYLE = {
    "job_done": ("3", "white_check_mark"),
    "job_failed": ("4", "x"),
    "alert": ("4", "warning"),
    "newer": ("2", "sparkles"),
    "ask": ("4", "raising_hand"),
    "test": ("3", "bell"),
}


def notify_config():
    try:
        c = json.loads(NOTIFY_FILE.read_text())
    except Exception:
        c = {}
    changed = False
    if not c.get("topic"):  # a long random topic name: only someone who knows it can subscribe
        c["topic"] = "ai-" + secrets.token_urlsafe(18).replace("-", "x").replace("_", "y")
        changed = True
    for k, v in (("enabled", True), ("kinds", {k: True for k in NOTIFY_KINDS}), ("min_job_seconds", 60)):
        if k not in c:
            c[k] = v
            changed = True
    if changed:
        save_notify(c)
    return c


def save_notify(c):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = NOTIFY_FILE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(c, indent=1))
    os.chmod(tmp, 0o600)
    tmp.replace(NOTIFY_FILE)


def push(text, kind="test", title="Hikma"):
    """Send one notification to the phone through the local ntfy server. Returns True if it was accepted."""
    c = notify_config()
    prio, tag = PUSH_STYLE.get(kind, ("3", "bell"))
    headers = {"Title": title, "Priority": prio, "Tags": tag}
    if tailscale.share_url("dashboard"):
        headers["Click"] = tailscale.share_url("dashboard")
    req = urllib.request.Request(f"{NTFY_LOCAL}/{c['topic']}", data=text.encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def maybe_push(kind, text, meta):
    """Send an event to the phone and to webhooks, unless it is muted or a job too short to matter."""
    try:
        if kind not in NOTIFY_KINDS or is_muted(meta.get("key")):
            return
        c = notify_config()
        if kind == "job_done" and meta.get("took") is not None and meta["took"] < c.get("min_job_seconds", 0):
            return
        if kind == "job_done" and meta.get("quiet"):
            return
        webhooks.send_all(kind, text)
        if c.get("enabled") and c.get("kinds", {}).get(kind, True):  # a kind added after the choices were saved is on
            threading.Thread(target=push, args=(text, kind), daemon=True).start()
    except Exception as e:  # alerts are best effort: never break the action that caused them
        print(f"alerts: {e}", flush=True)


def notify_status():
    c = notify_config()
    host = tailscale.tailscale_info().get("dns") or "localhost"
    port = SHARES.get("alerts", (2586,))[0]
    return {
        "enabled": c["enabled"],
        "kinds": {k: c["kinds"].get(k, True) for k in NOTIFY_KINDS},
        "kind_labels": NOTIFY_KINDS,
        "min_job_seconds": c["min_job_seconds"],
        "server": f"https://{host}:{port}",
        "topic": c["topic"],
        "subscribe_url": f"https://{host}:{port}/{c['topic']}",
        "deep_link": f"ntfy://{host}:{port}/{c['topic']}",
        "server_up": http(NTFY_LOCAL + "/v1/health", timeout=2) is not None,
    }


def notify_set(body, source="hikma"):
    c = notify_config()
    if "enabled" in body:
        c["enabled"] = bool(body["enabled"])
    for k, v in (body.get("kinds") or {}).items():
        if k in NOTIFY_KINDS:
            c["kinds"][k] = bool(v)
    if "min_job_seconds" in body:
        c["min_job_seconds"] = max(0, min(int(body["min_job_seconds"]), 86400))
    save_notify(c)
    events.log_event(
        "action",
        "Changed phone alert settings" if "enabled" not in body else f"Phone alerts turned {'on' if c['enabled'] else 'off'}",
        source,
    )
    return "Phone alert settings saved"


def notify_test(source="hikma"):
    if http(NTFY_LOCAL + "/v1/health", timeout=2) is None:
        raise HikmaError("the phone alert server (ntfy) is not running. Start it: hikma start alerts")
    if not push("Test alert from your AI server. If you see this, phone alerts work.", "test"):
        raise HikmaError("ntfy did not accept the message")
    return "Test alert sent. It should appear on your phone within a few seconds."


def mute_state():
    st = settings.settings().get("mute") or {}
    until = st.get("until") or 0
    keys = {k: v for k, v in (st.get("keys") or {}).items() if v > time.time()}
    return {"until": until if until > time.time() else None, "keys": keys}


def is_muted(key=None):
    m = mute_state()
    return bool(m["until"]) or (key in m["keys"])


def mute_set(body, source="hikma"):
    hours = float(body.get("hours", 0))
    if not 0 <= hours <= 168:
        raise HikmaError("hours must be 0–168")
    s = settings.settings()
    m = s.get("mute") or {}
    key = body.get("key")
    if key:
        keys = m.get("keys") or {}
        if hours:
            keys[key] = time.time() + hours * 3600
        else:
            keys.pop(key, None)
        m["keys"] = keys
        what = f"the '{key}' alert"
    else:
        m["until"] = time.time() + hours * 3600 if hours else 0
        what = "all phone alerts"
    s["mute"] = m
    settings.SETTINGS_FILE.write_text(json.dumps(s, indent=1))
    msg = f"Muted {what} for {hours:g} h" if hours else f"Unmuted {what}"
    events.log_event("action", msg, source)
    return msg
