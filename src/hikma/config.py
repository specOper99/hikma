"""Settings for one machine, read once at start-up.

Hikma looks for a TOML file in this order: the ``HIKMA_CONFIG`` environment variable,
``~/.config/hikma/config.toml``, then ``/etc/hikma/config.toml``. Every key is optional; the defaults
match the layout the README's setup guide creates. See ``hikma.example.toml`` for every key. A mistake in a line is
noted and the default used (confcheck.py); a file that is no TOML at all stops the start, with the line to look at.

Other modules import the constants below; nothing else reads the file.
"""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Any

from . import confcheck

HOME = Path.home()
HERE = Path(__file__).resolve().parent  # the installed package (static files live here)
UID = os.getuid()

DEFAULTS: dict[str, dict[str, Any]] = {
    "dashboard": {
        "port": 8090,
        "unit": "hikma.service",  # user unit that runs `hikma serve`
        "data_dir": "~/.local/share/hikma",
        "outputs_dir": "~/Pictures/AI",
        "default_model": "",  # empty: the first model in the presets file
        "hsts": False,  # tell browsers to use only https for this machine's name, on every port
    },
    "chat": {  # llama.cpp `llama-server` in router mode
        "url": "http://127.0.0.1:1234",
        "unit": "llama.service",  # system unit
        "presets": "/etc/llama/llama.ini",
        "models_dir": "/var/lib/llama/models",
        "install_dir": "/opt/llama.cpp/current",
    },
    "speech": {"enabled": True, "url": "http://127.0.0.1:1236", "unit": "llama-speech.service"},
    "comfyui": {
        "enabled": True,
        "url": "http://127.0.0.1:8188",
        "unit": "comfyui.service",  # user unit
        "dir": "~/AI/ComfyUI",
        "log": "~/AI/logs/comfyui.log",
        "idle_timer": "comfyui-idle-free.timer",  # user timer; empty to hide
    },
    "openwebui": {"enabled": True, "url": "http://127.0.0.1:3000", "container": "open-webui"},
    "alerts": {"enabled": True, "url": "http://127.0.0.1:2586", "container": "ntfy"},
    "tailscale": {
        "enabled": True,
        # name -> [https port on the tailnet, local port, label]
        "shares": {
            "chat": [443, 1234, "Chat page & API"],
            "openwebui": [3000, 3000, "Open WebUI"],
            "comfyui": [8443, 8188, "ComfyUI"],
            "speech": [10000, 1236, "Speech-to-text API"],
            "alerts": [2586, 2586, "Phone alerts (ntfy)"],
            "dashboard": [8090, 8090, "This dashboard"],
        },
    },
    "admin": {
        "helper": "/usr/local/sbin/hikma-root",  # the narrow root helper (see root/)
        "staging_dir": "~/.local/share/hikma/staging",
        "apt_log": "/var/log/hikma-apt.log",
    },
    "access": {
        "local": "admin",  # role for requests from this machine itself
        "users": {},  # other Tailscale logins: {"friend@example.com" = "viewer" | "operator" | "admin"}
    },
    "updates": {
        "check": True,  # look for a newer Hikma when the System page is opened (at most once a day)
        "repository": "specOper99/hikma",
    },
    "storage": {"extra": []},  # [{label = "...", path = "..."}] shown on the Storage panel
    # your own services, next to the built-in ones: [{name, label, detail, kind, unit or container, health}]
    "services": {"extra": []},
    # your own tools, started from the Tools page: one [[tools.list]] table each, see docs/tools.md
    "tools": {
        "upload_max_gib": 4,
        "auto_resume": True,
        "editor_dirs": [],
        "lists": {},  # choices that live on the machine: [tools.lists.<name>] folder = "...", or command = [...]
        "words": {},  # what your tools say, in other languages: [tools.words.ar] "Idea to film" = "..."
        "list": [],
    },  # largest file sent to a tool; carry on after a power cut
}


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) and k not in ("shares", "users") else v
    return out


def config_path() -> Path | None:
    env = os.environ.get("HIKMA_CONFIG")
    if env:
        return Path(env).expanduser()
    for p in (HOME / ".config/hikma/config.toml", Path("/etc/hikma/config.toml")):
        if p.exists():
            return p
    return None


def load(path: Path | None = None) -> tuple[dict, list[confcheck.Note]]:
    """The settings, and what to say about the lines that could not be used."""
    path = path or config_path()
    if not path or not path.exists():
        gone = confcheck.Note(
            key="file", text=f"{path} is not there; the defaults are used", fix="Correct HIKMA_CONFIG, or leave it out.", old=False
        )
        return DEFAULTS, [gone] if path else []
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        # the defaults could name another data folder or let in more people than the file does, so nothing starts
        raise SystemExit(
            f"hikma: the settings file {path} cannot be read: {e}\nNothing was started or changed. Correct that line, then try again."
        ) from None
    good, notes = confcheck.check(raw, DEFAULTS)
    return _merge(DEFAULTS, good), notes


def _p(value: str) -> Path:
    return Path(os.path.expanduser(value))


CFG, CONFIG_NOTES = load()
CONFIG_FILE = config_path()
_d, _c, _s, _u, _o, _a, _t, _adm = (CFG[k] for k in ("dashboard", "chat", "speech", "comfyui", "openwebui", "alerts", "tailscale", "admin"))

# --- dashboard ---
DASH_PORT: int = int(_d["port"])
HSTS: bool = bool(_d["hsts"])
DASH_UNIT: str = _d["unit"]
DATA: Path = _p(_d["data_dir"])
EVENTS = DATA / "events.jsonl"
OUTPUTS: Path = _p(_d["outputs_dir"])
DEFAULT_MODEL: str = _d["default_model"]

# --- services ---
LLAMA: str = _c["url"].rstrip("/")
CHAT_UNIT: str = _c["unit"]
LLAMA_INI: Path = _p(_c["presets"])
CHAT_MODELS: Path = _p(_c["models_dir"])
LLAMA_DIR: Path = _p(_c["install_dir"])
SPEECH_URL: str = _s["url"].rstrip("/")
SPEECH_UNIT: str = _s["unit"]
COMFY: str = _u["url"].rstrip("/")
COMFY_UNIT: str = _u["unit"]
COMFY_DIR: Path = _p(_u["dir"])
COMFY_MODELS = COMFY_DIR / "models"
COMFY_LOG: Path = _p(_u["log"])
COMFY_IDLE_UNIT: str = _u["idle_timer"]
OPENWEBUI_URL: str = _o["url"].rstrip("/")
NTFY_URL: str = _a["url"].rstrip("/")

# --- admin ---
HELPER: str = _adm["helper"]
STAGING: Path = _p(_adm["staging_dir"])
APT_LOG: Path = Path(_adm["apt_log"])

# what the programs that Hikma runs get; systemd's own words to this service are not for them
ENV = {k: v for k, v in os.environ.items() if k not in ("NOTIFY_SOCKET", "WATCHDOG_USEC", "WATCHDOG_PID")}
ENV["DOCKER_HOST"] = ENV.get("DOCKER_HOST") or f"unix:///run/user/{UID}/docker.sock"  # rootless Docker
ENV.setdefault("XDG_RUNTIME_DIR", f"/run/user/{UID}")
ENV["PATH"] = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:" + ENV.get("PATH", "")
ENV["SYSTEMD_COLORS"] = "0"

OUTPUT_TYPES = {
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".gif": "image",
    ".mp4": "video",
    ".webm": "video",
    ".mov": "video",
    ".glb": "3d",
    ".stl": "3d",
    ".spz": "3d",
    ".wav": "audio",
    ".mp3": "audio",
    ".flac": "audio",
}

STORAGE = [("Chat models", str(CHAT_MODELS)), ("ComfyUI models", str(COMFY_MODELS)), ("Your AI outputs", str(OUTPUTS))] + [
    (str(x["label"]), os.path.expanduser(str(x["path"]))) for x in CFG["storage"]["extra"] if x.get("label") and x.get("path")
]

# name -> how to manage it. kind: system/user = systemd unit, docker = container
SERVICES: dict[str, dict] = {
    "chat": {"label": "Chat server", "detail": "llama.cpp", "kind": "system", "unit": CHAT_UNIT, "health": LLAMA + "/health"},
}
if _s["enabled"]:
    SERVICES["speech"] = {
        "label": "Speech-to-text",
        "detail": "llama.cpp",
        "kind": "system",
        "unit": SPEECH_UNIT,
        "health": SPEECH_URL + "/health",
    }
if _u["enabled"]:
    SERVICES["comfyui"] = {"label": "ComfyUI", "detail": "images, video & 3D", "kind": "user", "unit": COMFY_UNIT, "health": COMFY + "/"}
if _o["enabled"]:
    SERVICES["openwebui"] = {
        "label": "Open WebUI",
        "detail": "chat app for all devices",
        "kind": "docker",
        "container": _o["container"],
        "health": OPENWEBUI_URL + "/health",
    }
if _a["enabled"]:
    SERVICES["alerts"] = {
        "label": "Phone alerts",
        "detail": "ntfy push server",
        "kind": "docker",
        "container": _a["container"],
        "health": NTFY_URL + "/v1/health",
    }
if _u["enabled"] and COMFY_IDLE_UNIT:
    SERVICES["comfy-idle"] = {
        "label": "ComfyUI idle unload",
        "detail": "frees video memory after 10–20 min idle",
        "kind": "user",
        "unit": COMFY_IDLE_UNIT,
    }


def extra_services(items: list, taken: set[str]) -> tuple[dict[str, dict], list[str]]:
    """Services the owner added in the settings, checked. Returns (services, what was wrong with the others)."""
    out, problems = {}, []
    for it in items if isinstance(items, list) else []:
        name = str(it.get("name", "")) if isinstance(it, dict) else ""
        if not isinstance(it, dict) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,23}", name):
            problems.append(f"a service needs a short name of lowercase letters, digits and hyphens (got {name!r})")
            continue
        kind = it.get("kind", "user")
        target = str(it.get("container" if kind == "docker" else "unit", ""))
        ok_target = re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}" if kind == "docker" else r"[A-Za-z0-9@._:-]{1,80}\.(service|timer)", target
        )
        health = str(it.get("health", ""))
        if name in taken or name in out or name in ("all", "dashboard"):
            problems.append(f"{name}: that name is already used")
        elif kind not in ("user", "system", "docker"):
            problems.append(f"{name}: kind must be user, system or docker")
        elif not ok_target:
            problems.append(f"{name}: give its {'container' if kind == 'docker' else 'unit, such as my-app.service'}")
        elif health and not re.fullmatch(r"https?://[^\s]{1,200}", health):
            problems.append(f"{name}: health must be an http:// or https:// address")
        else:
            svc = {"label": str(it.get("label") or name)[:40], "detail": str(it.get("detail", ""))[:80], "kind": kind, "custom": True}
            svc["container" if kind == "docker" else "unit"] = target
            if health:
                svc["health"] = health
            out[name] = svc
    return out, problems


_extra, SERVICE_PROBLEMS = extra_services(CFG["services"]["extra"], set(SERVICES))
SERVICES.update(_extra)

ALL = [n for n in ("openwebui", "comfyui", "speech", "chat") if n in SERVICES]  # "all": heavy services only

TAILSCALE: bool = bool(_t["enabled"])
SHARES: dict[str, tuple] = {k: tuple(v) for k, v in _t["shares"].items()} if TAILSCALE else {}

UPDATE_CHECK: bool = bool(CFG["updates"]["check"])
UPDATE_REPO: str = CFG["updates"]["repository"]
ACCESS_LOCAL: str = CFG["access"]["local"]
ACCESS_USERS: dict[str, str] = dict(CFG["access"]["users"])

PROFILES = ["performance", "balanced", "power-saver"]
LIVE_MODEL = ("loaded", "loading", "sleeping")
