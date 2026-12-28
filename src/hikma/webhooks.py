"""Alerts to other apps: Discord, Slack, Home Assistant, or anything that accepts a JSON POST.

A webhook address is a secret (whoever has it can post), so it is stored in a private file, shown only
masked, and never written to the activity log.
"""

from __future__ import annotations

import ipaddress
import json
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import events, store, undo
from .config import DATA
from .util import NET_ERRORS, HikmaError

FORMATS = ("json", "discord", "slack")
KINDS = ("job_done", "job_failed", "alert", "newer", "ask")
_lock = threading.Lock()
_last: dict[str, dict] = {}  # id -> last delivery result, for the dashboard


def _file() -> Path:
    return DATA / "webhooks.json"


def load() -> list[dict]:
    return store.read_json(_file(), [])


def _save(items: list[dict]) -> None:
    store.write_json(_file(), items)


def check_url(url: str) -> str:
    """Accept https anywhere, plain http only to a private or local address (it would travel unencrypted)."""
    u = urllib.parse.urlsplit(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise HikmaError("the address must start with https:// (or http:// for a device on your own network)")
    if u.username or u.password:
        raise HikmaError("put no username or password in the address")
    try:
        ip = ipaddress.ip_address(u.hostname)
    except ValueError:
        ip = None
    if ip and (ip.is_link_local or ip.is_multicast or ip.is_unspecified):
        raise HikmaError("that address can't receive webhooks")
    if u.scheme == "http":
        local = u.hostname == "localhost" or u.hostname.endswith((".local", ".lan", ".home.arpa")) or (ip and ip.is_private)
        if not local:
            raise HikmaError("use https:// for addresses on the internet")
    return url.strip()


def mask(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    return f"{u.scheme}://{u.netloc}/…"


def payload(fmt: str, kind: str, text: str, now: float | None = None) -> dict:
    if fmt == "discord":
        return {"content": text[:1900], "username": "Hikma", "allowed_mentions": {"parse": []}}
    if fmt == "slack":
        return {"text": text[:3000]}
    return {"source": "hikma", "kind": kind, "text": text, "time": int(now if now is not None else time.time())}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k) -> None:  # an address that moved must be updated by hand, not followed blindly
        return None


def reachable(url: str) -> bool:
    """False when the name leads to an address that is never a webhook receiver (link-local, such as a cloud
    metadata service, or multicast). The saved address was checked, but a name can point anywhere later."""
    host = urllib.parse.urlsplit(url).hostname or ""
    try:
        found = {str(info[4][0]).split("%")[0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return True  # let the request itself report that the name does not resolve
    for a in found:
        ip = ipaddress.ip_address(a)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            return False
    return True


def deliver(hook: dict, kind: str, text: str, timeout: float = 8) -> dict:
    if not reachable(hook["url"]):
        _last[hook["id"]] = res = {"ok": False, "detail": "that address can't receive webhooks", "t": time.time()}
        return res
    req = urllib.request.Request(
        hook["url"],
        data=json.dumps(payload(hook["format"], kind, text)).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "hikma"},
        method="POST",
    )
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            res = {"ok": 200 <= r.status < 300, "detail": f"HTTP {r.status}"}
    except urllib.error.HTTPError as e:
        res = {"ok": False, "detail": f"HTTP {e.code}"}
    except NET_ERRORS as e:  # network errors: report the type, not the address
        res = {"ok": False, "detail": type(e).__name__}
    _last[hook["id"]] = {**res, "t": time.time()}
    return res


def send_all(kind: str, text: str) -> None:
    for h in load():
        if h.get("enabled", True) and kind in h["kinds"]:
            threading.Thread(target=deliver, args=(h, kind, text), daemon=True).start()


def view() -> dict:
    items = [{**{k: v for k, v in h.items() if k != "url"}, "address": mask(h["url"]), "last": _last.get(h["id"])} for h in load()]
    return {"items": items, "formats": list(FORMATS), "kinds": list(KINDS)}


def save(body: dict, source: str = "hikma") -> str:
    name = str(body.get("name", "")).strip()[:60]
    fmt, kinds = body.get("format", "json"), body.get("kinds") or list(KINDS)
    if not name:
        raise HikmaError("give the webhook a name")
    if fmt not in FORMATS:
        raise HikmaError("format must be " + ", ".join(FORMATS))
    if not isinstance(kinds, list) or not set(kinds) <= set(KINDS):
        raise HikmaError("choose what to send")
    with _lock:
        items = load()
        old = next((h for h in items if h["id"] == body.get("id")), None)
        url = check_url(str(body["url"])) if body.get("url") else old["url"] if old else ""
        if not url:
            raise HikmaError("paste the webhook address")
        new = {
            "id": old["id"] if old else secrets.token_hex(4),
            "name": name,
            "format": fmt,
            "kinds": kinds,
            "enabled": bool(body.get("enabled", True)),
            "url": url,
        }
        _save([new if h["id"] == new["id"] else h for h in items] if old else [*items, new])
    events.log_event("action", f"{'Changed' if old else 'Added'} webhook '{name}'", source)
    return "Webhook saved"


def delete(body: dict, source: str = "hikma") -> str:
    with _lock:
        items = load()
        h = next((x for x in items if x["id"] == body.get("id")), None)
        if not h:
            raise HikmaError("no such webhook")
        _save([x for x in items if x["id"] != h["id"]])

    def back() -> str:
        with _lock:
            _save([*(x for x in load() if x["id"] != h["id"]), h])
        return f"Webhook '{h['name']}' is back"

    undo.offer(f"removed webhook '{h['name']}'", back)
    events.log_event("action", f"Removed webhook '{h['name']}'", source)
    return "Webhook removed"


def test(body: dict, source: str = "hikma") -> str:
    h = next((x for x in load() if x["id"] == body.get("id")), None)
    if not h:
        raise HikmaError("no such webhook")
    r = deliver(h, "test", "Test from Hikma. If you can read this, the webhook works.")
    if not r["ok"]:
        raise HikmaError(f"'{h['name']}' did not accept the message ({r['detail']})")
    return f"Sent to '{h['name']}'"


ACTIONS = {
    "webhook-save": lambda b, src: save(b, src),
    "webhook-delete": lambda b, src: delete(b, src),
    "webhook-test": lambda b, src: test(b, src),
}
GET = {"/api/webhooks": lambda p: view()}
