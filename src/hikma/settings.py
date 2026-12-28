"""Settings changed from the dashboard (data/settings.json): default model, alert thresholds."""

from . import events, llm, store
from .config import DATA, DEFAULT_MODEL
from .util import HikmaError

SETTINGS_FILE = DATA / "settings.json"


def settings() -> dict:
    saved = store.read_json(SETTINGS_FILE, {})
    return {"default_model": DEFAULT_MODEL, **(saved if isinstance(saved, dict) else {})}


def default_model() -> str:
    """The model Chat mode loads: the chosen one if it still exists, else the first preset, else "" (no models yet)."""
    chosen, known = settings()["default_model"], list(llm.model_meta())
    return chosen if chosen in known else (known[0] if known else "")


def settings_set(body, source="hikma") -> str:
    cur = settings()
    if "default_model" in body:
        known = set(llm.model_meta())
        if body["default_model"] not in known:
            raise HikmaError(f"unknown model; choose one of: {', '.join(sorted(known))}")
        cur["default_model"] = body["default_model"]
        events.log_event("action", f"Chat mode now loads {llm.model_label(cur['default_model'])}", source)
    if "recovery" in body:
        rec = recovery()
        for k in ("restore", "rerun"):
            if k in body["recovery"]:
                rec[k] = bool(body["recovery"][k])
        cur["recovery"] = rec
        events.log_event(
            "action",
            f"After a sudden stop: {'restore the chat model' if rec['restore'] else 'restore nothing'}, "
            f"{'start cut-off jobs again' if rec['rerun'] else 'ask before running jobs again'}",
            source,
        )
    if "ups_minutes" in body:
        minutes = int(body["ups_minutes"])
        if not 0 <= minutes <= 60:
            raise HikmaError("ups_minutes must be 0 (never shut down) to 60")
        cur["ups_minutes"] = minutes
        events.log_event(
            "action", f"On UPS battery: shut down when {minutes} min are left" if minutes else "On UPS battery: never shut down", source
        )
    store.write_json(SETTINGS_FILE, cur)
    return "Saved"


def recovery() -> dict:
    """After a sudden stop: load the same chat model again (restore), and start cut-off jobs again without asking (rerun)."""
    return {"restore": True, "rerun": False, **(settings().get("recovery") or {})}


def ups_minutes() -> int:
    """On UPS battery, shut down when this many minutes of running time are left. 0: never."""
    return int(settings().get("ups_minutes", 3))


ALERT_DEFAULTS = {"gpu_mem": 90, "gpu_temp": 90, "cpu_temp": 95, "disk": 90, "ram_free_gib": 8}


def alert_rules() -> dict:
    return {**ALERT_DEFAULTS, **(settings().get("alerts") or {})}


def alert_rules_set(body, source="hikma") -> str:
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
    store.write_json(SETTINGS_FILE, s)
    events.log_event("action", "Changed alert rules: " + ", ".join(f"{k} {v}" for k, v in cur.items()), source)
    return "Alert rules saved"
