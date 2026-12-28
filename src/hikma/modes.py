"""One-step modes: chat, video, everything on, everything off."""

import json
import time

from . import booking, comfy, events, llm, services, settings, store
from .config import ALL, DATA, LIVE_MODEL, SERVICES
from .util import HikmaError, read

LAST = DATA / "mode.json"  # the mode chosen last: it tells Chat from Video while a chat model and ComfyUI are both ready


def _chat(source: str) -> list[str]:
    """The services of chat mode, ComfyUI's memory given back when nothing uses it, and a chat model."""
    msgs = [
        services.service_action(svc, "start", source)
        for svc in ("chat", "speech", "openwebui")
        if svc in SERVICES and services.service_status(svc)["active"] != "active"
    ]
    c = comfy.comfy()
    if c.get("up") and not c.get("running") and not c.get("pending"):
        msgs.append(comfy.comfy_free(source))
    ms = None
    for _ in range(30):  # the chat server may still be starting
        ms = llm.models()
        if ms is not None:
            break
        time.sleep(2)
    if ms is not None and not any(m["status"] in LIVE_MODEL for m in ms):
        model = settings.default_model()
        msgs.append(llm.model_action(model, "load", source) if model else "No chat models yet: add one on the Models page")
    return msgs


def _video(source: str, unload: bool) -> tuple[list[str], str]:
    """ComfyUI, and room for its largest job. Returns what was done and the chat model that stays, if one does."""
    if "comfyui" not in SERVICES:
        raise HikmaError("Video mode needs ComfyUI, which is turned off in the config")
    msgs = []
    if services.service_status("comfyui")["active"] != "active":
        msgs.append(services.service_action("comfyui", "start", source))
    from . import studio  # here: studio needs the status, which needs this module

    plan = studio.video_plan()
    if plan["model"] and not unload:
        msgs.append(plan["text"])
        if not plan["unload"]:
            return msgs, plan["label"]
    msgs += [llm.model_action(m["id"], "unload", source) for m in llm.models() or [] if m["status"] in LIVE_MODEL]
    return msgs, ""


def mode(name, source="hikma", unload=False) -> str:
    """Switch in one step. Video mode keeps the chat model when the largest video job measured here fits beside
    it; `unload` takes it out regardless."""
    if name not in ("chat", "video", "on", "off"):
        raise HikmaError("mode must be chat, video, on or off")
    booking.check(f"Switching to {name} mode", source)
    kept = ""
    if name == "chat":
        msgs = _chat(source)
    elif name == "video":
        msgs, kept = _video(source, unload)
    else:
        msgs = [services.service_action("all", "start" if name == "on" else "stop", source)]
    try:
        store.write_json(LAST, {"mode": name, "t": int(time.time())})
    except OSError:
        pass  # only the highlighted button depends on it
    events.log_event("mode", f"Switched to {name} mode" + (f": {kept} stays loaded, video jobs fit beside it" if kept else ""), source)
    return "\n".join(msgs) or f"Already in {name} mode"


def _last() -> str | None:
    try:
        return json.loads(read(LAST) or "{}").get("mode")
    except (ValueError, AttributeError):
        return None


def current_mode(s) -> str | None:
    svc = {v["name"]: v["active"] for v in s["services"]}
    heavy = [svc.get(n) for n in ALL]
    if all(a != "active" for a in heavy):
        return "off"
    live = any(m["status"] in LIVE_MODEL for m in (s["models"] or []))
    comfy_up = s["comfy"].get("up")
    if live and comfy_up and _last() == "video":
        return "video"  # chosen, and the chat model stayed because video jobs fit beside it
    if live and not s["comfy"].get("running"):
        return "chat"
    if comfy_up and not live:
        return "video"
    return None
