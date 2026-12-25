"""One-step modes: chat, video, everything on, everything off."""

import time

from . import booking, comfy, events, llm, services, settings
from .config import ALL, LIVE_MODEL, SERVICES
from .util import HikmaError


def mode(name, source="hikma"):
    if name not in ("chat", "video", "on", "off"):
        raise HikmaError("mode must be chat, video, on or off")
    booking.check(f"Switching to {name} mode", source)
    msgs = []
    if name == "on":
        msgs.append(services.service_action("all", "start", source))
    elif name == "off":
        msgs.append(services.service_action("all", "stop", source))
    elif name == "chat":
        for svc in ("chat", "speech", "openwebui"):
            if svc in SERVICES and services.service_status(svc)["active"] != "active":
                msgs.append(services.service_action(svc, "start", source))
        c = comfy.comfy()
        if c.get("up") and not c.get("running") and not c.get("pending"):
            msgs.append(comfy.comfy_free(source))
        for _ in range(30):  # the chat server may still be starting
            ms = llm.models()
            if ms is not None:
                break
            time.sleep(2)
        if ms is not None and not any(m["status"] in LIVE_MODEL for m in ms):
            model = settings.default_model()
            msgs.append(llm.model_action(model, "load", source) if model else "No chat models yet: add one on the Models page")
    elif name == "video":
        if "comfyui" not in SERVICES:
            raise HikmaError("Video mode needs ComfyUI, which is turned off in the config")
        if services.service_status("comfyui")["active"] != "active":
            msgs.append(services.service_action("comfyui", "start", source))
        for m in llm.models() or []:
            if m["status"] in LIVE_MODEL:
                msgs.append(llm.model_action(m["id"], "unload", source))
    else:
        raise HikmaError("mode must be chat, video, on or off")
    events.log_event("mode", f"Switched to {name} mode", source)
    return "\n".join(msgs) or f"Already in {name} mode"


def current_mode(s):
    svc = {v["name"]: v["active"] for v in s["services"]}
    heavy = [svc.get(n) for n in ALL]
    if all(a != "active" for a in heavy):
        return "off"
    live = any(m["status"] in LIVE_MODEL for m in (s["models"] or []))
    comfy_up = s["comfy"].get("up")
    if live and not s["comfy"].get("running"):
        return "chat"
    if comfy_up and not live:
        return "video"
    return None
