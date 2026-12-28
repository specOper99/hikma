"""Who may do what: roles for people and API tokens.

Three roles, each including the one before it:

- ``viewer``: sees everything except secrets (the phone-alert topic, backups, logs).
- ``operator``: everyday control: modes, loading models, starting services, jobs, chat, muting alerts.
- ``admin``: everything else: downloads and deletions, updates, restarts, settings, access itself.

Who gets which role:

- requests from this machine itself (no proxy in between): ``[access] local`` (default admin);
- the machine owner's Tailscale login: always admin;
- other Tailscale logins listed in ``[access] users``;
- API tokens (``Authorization: Bearer ...``), each created with a role. Only a SHA-256 hash is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from pathlib import Path

from . import events, store
from .config import ACCESS_LOCAL, ACCESS_USERS, DATA
from .util import HikmaError

ROLES = ("viewer", "operator", "admin")

# actions an operator may run; every other action needs admin
OPERATOR_ACTIONS = {
    "model-picture",
    "model-updates-check",
    "side-by-side",
    "side-by-side-pick",
    "side-by-side-prompts",
    "side-by-side-remove",
    "model-updates-hide",
    "live-preview",
    "gpu-claim",
    "gpu-release",
    "mode",
    "model",
    "service",
    "comfy-free",
    "comfy-cancel",
    "comfy-clear",
    "comfy-rerun",
    "jobs-rerun",
    "jobs-dismiss",
    "create",
    "create-later",
    "held-cancel",
    "comfy-upload",
    "job-fit",
    "template",
    "speedtest",
    "notify-test",
    "mute",
    "task-cancel",
    "tool-run",
    "tool-resume",
    "tool-cancel",
    "tool-answer",
    "tool-forget",
    "tool-upload",
    "undo",  # its id is a secret that only who did the action was told
}  # not "schedule-run": a scheduled item can be an admin's action (restart, updates), so running it now is one too
# read-only routes that need more than viewer
GET_ROLES = {
    "/api/backup": "admin",
    "/api/backups": "admin",
    "/api/webhooks": "admin",
    "/api/tokens": "admin",
    "/api/chat-keys": "admin",
    "/api/preset-template": "admin",
    "/api/logs": "operator",
    "/api/tool-log": "operator",
    "/api/tool-sound": "operator",
    "/api/tool-editor": "admin",  # the programs in the owner's folders
    "/api/crashes": "operator",
    "/api/power-calendar": "operator",
    "/api/container-logs": "operator",
    "/api/log-search": "operator",
    "/api/processes": "operator",  # every user's command lines
    "/api/sessions": "operator",  # who is logged in, and from where
    "/api/hf/search": "admin",  # asked with the owner's Hugging Face token, so private repositories show
    "/api/hf/files": "admin",
}

_lock = threading.Lock()


def rank(role: str | None) -> int:
    return ROLES.index(role) if role in ROLES else -1


def allows(role: str | None, needed: str) -> bool:
    return rank(role) >= rank(needed)


# what anyone who may look at a page may also do
VIEWER_ACTIONS = {"page-error", "prefs"}


def action_role(name: str) -> str:
    return "viewer" if name in VIEWER_ACTIONS else "operator" if name in OPERATOR_ACTIONS else "admin"


def route_role(path: str) -> str:
    return GET_ROLES.get(path, "viewer")


def user_role(login: str, owner: str | None) -> str | None:
    if owner and login == owner:
        return "admin"
    role = ACCESS_USERS.get(login)
    return role if role in ROLES else None


# ---------- API tokens ----------


def _file() -> Path:
    return DATA / "tokens.json"


def _load() -> list[dict]:
    return store.read_json(_file(), [], backup=False)


def _save(items: list[dict]) -> None:
    store.write_json(_file(), items, backup=False)  # no version before: it could bring back a removed token


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def tokens() -> list[dict]:
    """Tokens without their hashes, for the dashboard."""
    return [{k: v for k, v in t.items() if k != "hash"} for t in _load()]


def token_create(body: dict, source: str = "hikma") -> dict:
    name = str(body.get("name", "")).strip()[:60]
    role = body.get("role")
    if not re.match(r"^[\w .@-]{1,60}$", name):
        raise HikmaError("give the token a name (letters, digits, spaces, . _ - @)")
    if role not in ROLES:
        raise HikmaError("role must be viewer, operator or admin")
    token = "hk_" + secrets.token_urlsafe(32)
    with _lock:
        items = _load()
        if any(t["name"] == name for t in items):
            raise HikmaError("a token with that name already exists")
        items.append(
            {"id": secrets.token_hex(4), "name": name, "role": role, "hash": _hash(token), "created": time.time(), "last_used": None}
        )
        _save(items)
    events.log_event("action", f"Created API token '{name}' ({role})", source)
    return {"message": f"Token '{name}' created. Copy it now: it is shown only once.", "token": token}


def token_revoke(body: dict, source: str = "hikma") -> str:
    with _lock:
        items = _load()
        t = next((x for x in items if x["id"] == body.get("id")), None)
        if not t:
            raise HikmaError("no such token")
        _save([x for x in items if x["id"] != t["id"]])
    events.log_event("action", f"Revoked API token '{t['name']}'", source)
    return f"Token '{t['name']}' revoked"


def token_identity(header: str | None) -> dict | None:
    """{'role', 'who'} for a valid 'Bearer hk_...' header, else None."""
    if not header or not header.startswith("Bearer "):
        return None
    h = _hash(header[7:].strip())
    with _lock:
        items = _load()
        for t in items:
            if hmac.compare_digest(t["hash"], h):
                if not t.get("last_used") or time.time() - t["last_used"] > 60:
                    t["last_used"] = time.time()
                    _save(items)
                return {"role": t["role"], "who": f"token {t['name']}"}
    return None


def redact(status: dict, role: str) -> dict:
    """Remove secrets from the status snapshot for people who aren't admins."""
    if allows(role, "admin") or "notify" not in status:
        return status
    s = dict(status)
    s["notify"] = {k: v for k, v in (status.get("notify") or {}).items() if k not in ("topic", "subscribe_url", "deep_link")}
    return s


def summary() -> dict:
    return {"local": ACCESS_LOCAL, "users": dict(ACCESS_USERS), "roles": list(ROLES), "tokens": tokens()}


ACTIONS = {
    "token-create": lambda b, src: token_create(b, src),
    "token-revoke": lambda b, src: token_revoke(b, src),
}
GET = {"/api/tokens": lambda p: summary()}
