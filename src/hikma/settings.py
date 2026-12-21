"""Settings changed from the dashboard (data/settings.json): default model, alert thresholds."""

import json

from . import events, llm
from .config import DATA, DEFAULT_MODEL
from .util import HikmaError

SETTINGS_FILE = DATA / "settings.json"


def settings():
    try:
        return {"default_model": DEFAULT_MODEL, **json.loads(SETTINGS_FILE.read_text())}
    except Exception:
        return {"default_model": DEFAULT_MODEL}


def default_model() -> str:
    """The model Chat mode loads: the chosen one if it still exists, else the first preset, else "" (no models yet)."""
    chosen, known = settings()["default_model"], list(llm.model_meta())
    return chosen if chosen in known else (known[0] if known else "")


def settings_set(body, source="hikma"):
    cur = settings()
    if "default_model" in body:
        known = set(llm.model_meta())
        if body["default_model"] not in known:
            raise HikmaError(f"unknown model; choose one of: {', '.join(sorted(known))}")
        cur["default_model"] = body["default_model"]
        events.log_event("action", f"Chat mode now loads {llm.model_label(cur['default_model'])}", source)
    DATA.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(cur, indent=1))
    return "Saved"


ALERT_DEFAULTS = {"gpu_mem": 90, "gpu_temp": 90, "cpu_temp": 95, "disk": 90, "ram_free_gib": 8}


def alert_rules():
    return {**ALERT_DEFAULTS, **(settings().get("alerts") or {})}


def alert_rules_set(body, source="hikma"):
    cur = alert_rules()
    limits = {"gpu_mem": (50, 99), "gpu_temp": (60, 105), "cpu_temp": (60, 105), "disk": (50, 99), "ram_free_gib": (1, 64)}
    for k, (lo, hi) in limits.items():
        if k in body:
            v = int(body[k])
            if not lo <= v <= hi:
                raise HikmaError(f"{k} must be between {lo} and {hi}")
            cur[k] = v
    s = settings()
    s["alerts"] = cur
    DATA.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s, indent=1))
    events.log_event("action", "Changed alert rules: " + ", ".join(f"{k} {v}" for k, v in cur.items()), source)
    return "Alert rules saved"
