"""Demo mode: the whole dashboard on made-up data, with nothing behind it.

`hikma demo` serves the same pages as `hikma serve`, but every answer comes from this file: an invented
machine with invented models, jobs, logs and power cuts. It starts no program, changes no setting and
writes no file, so it is safe on any computer, next to a real Hikma too. Use it to try the dashboard
without the hardware, to take screenshots without private names in them, and for the browser tests.

Buttons work on the invented machine only: switching the mode loads another invented model, "Make it"
queues an invented job that takes half a minute, and Chat answers with a canned reply.
"""

from __future__ import annotations

import functools
import gzip
import hashlib
import html
import json
import math
import re
import struct
import threading
import time
import urllib.parse
from http.server import ThreadingHTTPServer
from typing import Any

from . import __version__, accepts, chatkeys, health, prefs, problems, studio
from .server import MANIFEST, STATIC, Handler
from .util import HikmaError

GIB = 2**30
HOST = "ai-server.example.ts.net"
HOME = "/home/demo"
MODELS = [  # invented names: nothing here is a real model
    {
        "id": "atlas",
        "name": "Atlas-35B-A3B",
        "quant": "Q8_0",
        "size": 51_600_000_000,
        "ctx": 131072,
        "speed": 52.4,
        "extras": ["vision", "draft"],
    },
    {
        "id": "cedar",
        "name": "Cedar-27B-Instruct",
        "quant": "Q6_K",
        "size": 22_200_000_000,
        "ctx": 65536,
        "speed": 31.8,
        "extras": ["vision"],
    },
    {"id": "falcon", "name": "Falcon-Code-24B", "quant": "Q8_0", "size": 25_100_000_000, "ctx": 32768, "speed": 44.9, "extras": []},
    {"id": "qalam", "name": "Qalam-OCR-4B", "quant": "Q8_0", "size": 5_500_000_000, "ctx": 16384, "speed": 96.0, "extras": ["vision"]},
]
SERVICES = [
    ("chat", "Chat server", "system", "http://127.0.0.1:1234"),
    ("speech", "Speech-to-text", "system", "http://127.0.0.1:1236"),
    ("comfyui", "ComfyUI", "user", "http://127.0.0.1:8188"),
    ("openwebui", "Open WebUI", "docker", "http://127.0.0.1:3000"),
    ("alerts", "Phone alerts", "docker", "http://127.0.0.1:2586"),
    ("comfy-idle", "ComfyUI idle unload", "timer", None),
    ("tts", "Text to speech", "user", None),  # one the owner added under [services] in the settings
]
TEMPLATES = [
    (
        "t-image",
        "Sketchbook XL (image)",
        "image",
        ["sketchbook_xl_int8"],
        "A lighthouse on a cliff at dawn, soft fog, watercolour",
        14,
        12 * GIB,
    ),
    ("t-edit", "Sketchbook edit (image)", "image", ["sketchbook_edit_int8"], "Make the sky a warm sunset", 40, 16 * GIB),
    (
        "t-video",
        "Motion 2 t2v (video)",
        "video",
        ["motion2_t2v_int8", "motion2_vae"],
        "A paper boat drifting down a rain gutter",
        150,
        38 * GIB,
    ),
    ("t-upscale", "Upscale video (video)", "video", ["clarity_7b_int8"], "", 170, 77 * GIB),
]
REPLY = (
    "This is the demo, so there is no model behind this answer. On a real server your message goes to the chat "
    "model that is loaded, and the reply appears here word by word, with its speed underneath.\n\n"
    "Try the other pages: Overview shows what the machine is doing, Create queues an image or a video, and "
    "Hardware shows the power-cut calendar."
)
SWATCH = ["#f5a524", "#38d0e8", "#b4f461", "#ff6b5b", "#b197fc", "#5b9cff"]


def wave(t: float, period: float, low: float, high: float, shift: float = 0.0) -> float:
    return low + (high - low) * (0.5 + 0.5 * math.sin(2 * math.pi * (t / period + shift)))


# what the demo takes back with Undo, as the real dashboard does
REMOVALS = {
    "comfy-cancel", "comfy-clear", "held-cancel", "model-updates-hide", "mute", "output-delete", "schedule-delete", "side-by-side-remove",
    "template", "tool-cancel", "tool-delete", "tool-forget", "webhook-delete",
}  # fmt: skip


class World:
    """The invented machine. It only lives in memory and starts from the same state every time."""

    def __init__(self, now: float | None = None) -> None:
        self.t0 = now or time.time()
        self.loaded = "atlas"
        self.look: dict = {"theme": None, "at": None}  # the visitor's theme (POST /api/prefs)
        self.off: set[str] = set()  # services that were stopped
        self.power = "performance"
        self.default_model = "atlas"
        self.recovery = {"restore": True, "rerun": False}
        self.notify_on = True
        self.jobs: list[dict] = []  # queued by Create: {id, tpl, start, secs}
        self.extra_events: list[dict] = []
        self.notes: dict[str, str] = {}
        self.undos: dict[str, tuple[dict, list]] = {}  # what an action removed, by the id that brings it back
        self.newer_hidden: list[str] = []  # findings the visitor took off the Newer models list
        self.newer_words: list[str] = []
        self.newer_checked = self.t0 - 2 * 86400
        self.held: list[dict] = []  # Create requests waiting for their time
        self.beside_prompts: list[str] = []  # the visitor's own Side by side prompts
        self.chat_keys: list[dict] = [
            self.chat_key("phone app", 40, 200_000, on=True, hours=0.4, share=0.46),
            self.chat_key("code editor", 9, 0, on=True, hours=3, share=0.38),
            self.chat_key("family tablet", 21, 50_000, on=False, hours=70, share=0.16),
        ]
        self.beside_runs: list[dict] = [self.beside_run("cedar", "atlas", self.t0 - 86400, picks=["b", "same", None])]
        self.claim: dict | None = None  # the booking of the GPU
        self.preview_on = False
        # runs of the owner's tools: {id, tool, start, secs, shown, state (None: by the clock), results}
        self.tool_runs: list[dict] = [
            {
                "id": "run3",
                "tool": "minutes",
                "start": self.t0 - 240,
                "secs": 900,
                "shown": {"file": "weekly-call.m4a", "language": "english"},
            },
            {
                "id": "run2",
                "tool": "model3d",
                "start": self.t0 - 4000,
                "secs": 320,
                "shown": {"picture": "clay_teapot.jpg"},
                "state": "interrupted",
                "at": 41,
            },
            {
                "id": "run1",
                "tool": "film",
                "start": self.t0 - 9000,
                "secs": 2460,
                "shown": {"idea": "A lighthouse keeper finds a message in a bottle", "scenes": "5", "shape": "wide"},
                "results": ["video/paper_boat_00002_.mp4"],
            },
        ]
        self.lock = threading.Lock()

    # ---------- pieces ----------

    def now(self) -> float:
        return time.time()

    def mode(self) -> str:
        if {"chat", "comfyui"} <= self.off:
            return "off"
        if self.loaded and "comfyui" not in self.off and getattr(self, "chosen", None) == "video":
            return "video"  # chosen, and the chat model stayed because video jobs fit beside it
        return "chat" if self.loaded else "video"

    def job(self) -> dict | None:
        """The invented ComfyUI job that is running now, if any; finished ones drop out."""
        now = self.now()
        with self.lock:
            done = [j for j in self.jobs if j["start"] + j["secs"] <= now]
            for j in done:
                self.say("job_done", f"ComfyUI job finished in {j['secs']} s: demo_{j['id'][:4]}.png", "detected")
            self.jobs = [j for j in self.jobs if j not in done]
            return next((j for j in self.jobs if j["start"] <= now), None)

    def say(self, kind: str, text: str, source: str = "dashboard (this computer)") -> None:
        self.extra_events.append({"t": self.now(), "kind": kind, "text": text, "source": source})
        del self.extra_events[:-40]

    def tts(self) -> int:
        """Memory held by the invented service of the owner's own."""
        return 0 if "tts" in self.off else int(1.9 * GIB)

    def model(self, mid: str | None) -> dict | None:
        return next((m for m in MODELS if m["id"] == mid), None)

    BESIDE = (  # prompt, the first model's answer, the second's: invented, like the models
        (
            "Explain the difference between a process and a thread to someone who has never programmed.",
            "A process is a kitchen. A thread is a cook in it. Two kitchens share nothing; two cooks in one kitchen share the stove.",
            "Think of a process as a whole workshop with its own tools and its own door. A thread is one worker inside. Workers in "
            "the same workshop share the tools, so they are quick to hand things over, and must take care not to grab the same one.",
        ),
        (
            "A train leaves at 09:40 and arrives at 13:05 after two stops of 12 minutes each. How long was it moving?",
            "From 09:40 to 13:05 is 3 h 25 min. The stops take 24 min. It was moving for 3 h 1 min.",
            "09:40 to 13:05 is 205 minutes. Two stops of 12 minutes are 24 minutes. 205 - 24 = 181 minutes, or 3 hours 1 minute.",
        ),
        (
            "In three bullet points: what does a battery backup do for a home server?",
            "- It keeps the server on through short cuts.\n- It gives time to shut down cleanly.\n- It smooths dips and spikes.",
            "- Short power cuts pass unnoticed.\n- In a long one the server can save its work and switch off by itself.\n"
            "- It is not enough for hours without power: that needs a generator.",
        ),
    )

    def beside_run(self, a: str, b: str, t: float, picks: list | None = None, prompts: list[str] | None = None) -> dict:
        """One finished Side by side run. With the visitor's own prompts the answers say that this is the demo."""
        ma, mb = (next(m for m in MODELS if m["id"] == mid) for mid in (a, b))
        answer = lambda m, text, n: {
            "text": text,
            "tps": round(m["speed"] * (0.97 + 0.02 * n), 1),
            "tokens": 40 + len(text) // 4,
            "wall": 3.0 + n,
            "cut": False,
        }
        said = "This is the demo, so no model wrote this. On a real server each model answers your prompt here."
        asked = [(p, said, said) for p in prompts] if prompts else self.BESIDE
        picks = (picks or []) + [None] * len(asked)
        rows = [
            {"prompt": p, "a": answer(ma, x, i), "b": answer(mb, y, i), "pick": picks[i], "flip": i % 2 == 1}
            for i, (p, x, y) in enumerate(asked)
        ]
        return {
            "id": f"sbs{int(t)}",
            "t": t,
            "a": a,
            "b": b,
            "names": {"a": ma["name"], "b": mb["name"]},
            "need": {"a": ma["size"] + 3 * GIB, "b": mb["size"] + 3 * GIB},
            "blind": False,
            "max_tokens": 700,
            "thinking": False,
            "status": "done",
            "ended": t + 95,
            "load": {"a": 14.2, "b": 31.5},
            "rows": rows,
        }

    def side_by_side(self) -> dict:
        from . import beside

        runs = [
            {**r, "tally": beside.tally(r), "speed": {"a": beside.average(r, "a"), "b": beside.average(r, "b")}} for r in self.beside_runs
        ]
        return {
            "prompts": self.beside_prompts or list(beside.DEFAULTS),
            "own": bool(self.beside_prompts),
            "runs": runs,
            "running": None,
            "max": beside.PROMPTS,
        }

    def machine(self) -> dict:
        t, job, m = self.now(), self.job(), self.model(self.loaded)
        chat = (m["size"] + 3 * GIB) if m and "chat" not in self.off else 0
        comfy = 0 if "comfyui" in self.off else (TEMPLATES[job["tpl"]][6] if job else int(2.5 * GIB))
        busy = wave(t, 37, 86, 99) if job else wave(t, 90, 0, 6)
        return {
            "gpu": {
                "mem_used": int(chat + comfy + 0.4 * GIB + self.tts()),
                "mem_total": int(112.5 * GIB),
                "busy": round(busy),
                "temp": round(wave(t, 240, 62, 71) if job else wave(t, 300, 41, 46), 1),
                "power": round(wave(t, 53, 104, 126) if job else wave(t, 70, 17, 24), 1),
            },
            "cpu": {"temp": round(wave(t, 200, 44, 52), 1), "load": round(wave(t, 120, 0.2, 1.4), 2), "cores": 32},
            "ram": {"used": int(chat + comfy + self.tts() + 14 * GIB), "total": int(122.7 * GIB)},
            "disk": {"used": 764 * 10**9, "total": 1832 * 10**9},
            "uptime": 3 * 86400 + 7 * 3600 + (t - self.t0),
            "power_profile": self.power,
        }

    def services(self) -> list[dict]:
        out = []
        chat = self.model(self.loaded)
        for i, (name, label, kind, url) in enumerate(SERVICES):
            on = name not in self.off
            detail = {
                "chat": f"llama.cpp · {chat['name']}" if chat and on else "llama.cpp · no model loaded",
                "speech": "Transcribe-2 (Q8_0)",
                "comfyui": "images and video",
                "openwebui": "chat in the browser, for the family",
                "alerts": "ntfy, on the tailnet only",
                "comfy-idle": "frees video memory after 10–20 min idle",
                "tts": "reads answers aloud",
            }[name]
            out.append(
                {
                    "name": name,
                    "label": label,
                    "detail": detail,
                    "kind": kind,
                    "url": url,
                    "active": "active" if on else "inactive",
                    "sub": ("waiting" if name == "comfy-idle" else "running") if on else "dead",
                    "boot": True,
                    "boot_editable": kind != "docker",
                    "since": int(self.t0 - 3 * 86400),
                    "result": "success",
                    "pid": 2100 + i * 37 if on else None,
                    "healthy": on,
                    "custom": name == "tts",
                }
            )
        return out

    def models(self) -> list[dict]:
        idle = (self.now() - self.t0) % 3600 > 3000  # asleep for the last ten minutes of each hour
        return [
            {
                "id": m["id"],
                "name": m["name"],
                "quant": m["quant"],
                "size": m["size"],
                "ctx": str(m["ctx"]),
                "speed": m["speed"] if m["id"] == self.loaded else None,
                "vision": "vision" in m["extras"],
                "status": ("sleeping" if idle else "loaded") if m["id"] == self.loaded and "chat" not in self.off else "unloaded",
            }
            for m in MODELS
        ]

    def events(self, n: int = 100) -> list[dict]:
        t = self.t0
        base = [
            (t - 6 * 3600, "service", "Chat server started", "detected"),
            (t - 6 * 3600 + 65, "model", "Chat model Atlas-35B-A3B (atlas) loaded", "detected"),
            (t - 5 * 3600, "mode", "Switched to video mode", "dashboard (phone)"),
            (t - 5 * 3600 + 20, "job", "ComfyUI job started (Motion2)", "detected"),
            (t - 5 * 3600 + 190, "job_done", "ComfyUI job finished in 2 min 50 s: boat_00012.mp4", "detected"),
            (t - 4 * 3600, "mode", "Switched to chat mode", "schedule"),
            (t - 3 * 3600, "action", "Started downloading cedar-27b-instruct-Q6_K.gguf", "dashboard (laptop)"),
            (
                t - 3 * 3600 + 840,
                "job_done",
                "Download Cedar-27B-Instruct-GGUF · 2 files: installed 2 files, added as chat model 'cedar' (restart the chat server to use it)",
                "task",
            ),
            (t - 2 * 3600, "alert", "GPU memory is 91% full. Something may crash if more is loaded.", "detected"),
            (t - 3000, "model", "Chat model Atlas-35B-A3B (atlas) went to sleep (idle)", "detected"),
            (t - 1200, "model", "Chat model Atlas-35B-A3B (atlas) woke up", "detected"),
            (t - 600, "action", "Backup saved", "schedule"),
        ]
        ev = [{"t": a, "kind": b, "text": c, "source": d} for a, b, c, d in base] + self.extra_events
        return sorted(ev, key=lambda e: -e["t"])[:n]

    def outputs(self) -> list[dict]:
        names = [
            "lighthouse",
            "paper_boat",
            "tea_house",
            "desert_road",
            "night_market",
            "koi_pond",
            "old_library",
            "kite",
            "harbour",
            "orchard",
        ]
        out = []
        for i, name in enumerate(names):
            video = i % 4 == 1
            rel = f"{'video/' if video else ''}{name}_{i + 1:05d}_.{'mp4' if video else 'png'}"
            out.append(
                {
                    "path": f"{HOME}/Pictures/AI/{rel}",
                    "name": rel,
                    "type": "video" if video else "image",
                    "size": (38 if video else 2) * 10**6 + i * 4321,
                    "mtime": int(self.t0 - i * 2700),
                }
            )
        for i, rel in enumerate(MODELS_3D):
            out.append(
                {
                    "path": f"{HOME}/Pictures/AI/{rel}",
                    "name": rel,
                    "type": "3d",
                    "size": len(model_file(rel)),
                    "mtime": int(self.t0 - 1500 - i * 5400),
                }
            )
        return out

    def comfy(self) -> dict:
        if "comfyui" in self.off:
            return {"up": False}
        job, now = self.job(), self.now()
        c = {
            "up": True,
            "running": 1 if job else 0,
            "pending": max(0, len(self.jobs) - 1) if job else len(self.jobs),
            "job_id": job["id"] if job else None,
        }
        if job:
            done = (now - job["start"]) / job["secs"]
            c.update(
                model=TEMPLATES[job["tpl"]][3][0],
                progress={"step": max(1, int(done * 20)), "total": 20, "eta": int(job["secs"] * (1 - done))},
                elapsed=int(now - job["start"]),
            )
        return c

    def comfy_jobs(self) -> dict:
        now, running = self.now(), self.job()
        jobs = [
            {"id": j["id"], "number": i + 1, "state": "running" if j is running else "queued", **self.describe(j["tpl"])}
            for i, j in enumerate(self.jobs)
        ]
        done = [
            {
                "id": f"done{i}",
                "number": 40 - i,
                "status": "success",
                "t": now - 900 - i * 2400,
                "took": TEMPLATES[i % 3][5],
                "files": [self.outputs()[i]["name"]],
                **self.describe(i % 3),
            }
            for i in range(5)
        ]
        return {"jobs": jobs, "done": done}

    def describe(self, tpl: int) -> dict:
        t = TEMPLATES[tpl]
        return {
            "models": t[3],
            "loras": [],
            "prompt": t[4] or None,
            "seed": 12345,
            "steps": 8,
            "kind": t[2],
            "output": t[1].split(" (")[0].replace(" ", "_"),
        }

    def chat_recent(self) -> list[dict]:
        m = self.model(self.loaded) or MODELS[0]
        rows = [(21, 152), (248, 702), (25, 58), (1687, 1289), (14400, 400), (96, 311)]
        return [
            {
                "prompt_tokens": p,
                "prompt_speed": 900,
                "gen_tokens": g,
                "speed": round(m["speed"] - i * 1.7, 1),
                "gen_seconds": round(g / m["speed"], 1),
                "draft": 0,
                "t": self.t0 - 400 - i * 310,
                "model": m["id"],
                "name": m["name"],
            }
            for i, (p, g) in enumerate(rows)
        ]

    def tasks(self) -> list[dict]:
        return [
            {
                "id": "demo-task-1",
                "kind": "download",
                "title": "Download Cedar-27B-Instruct-GGUF · 2 files",
                "status": "done",
                "started": self.t0 - 3 * 3600,
                "ended": self.t0 - 3 * 3600 + 840,
                "progress": None,
                "detail": "installed 2 files, added as chat model 'cedar' (restart the chat server to use it)",
                "log": [],
                "repo": "example/Cedar-27B-Instruct-GGUF",
                "target": "chat",
                "size": 22_200_000_000,
                "source": "dashboard (laptop)",
                "files": ["cedar-27b-instruct-Q6_K.gguf", "mmproj-cedar-27b-f16.gguf"],
                "body": {"repo": "example/Cedar-27B-Instruct-GGUF", "files": ["cedar-27b-instruct-Q6_K.gguf"], "target": "chat"},
                "interrupted": False,
            }
        ]

    def cuts(self) -> list[float]:
        """Invented power cuts: most nights around two o'clock, a few in the afternoon."""
        lt = time.localtime(self.t0)
        day = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        back = [
            (1, 2.2),
            (2, 1.6),
            (2, 14.4),
            (4, 2.9),
            (6, 3.1),
            (7, 15.2),
            (9, 2.4),
            (11, 1.9),
            (13, 2.7),
            (16, 13.8),
            (18, 2.1),
            (21, 3.3),
        ]
        return [day - d * 86400 + h * 3600 for d, h in back]

    # ---------- GET ----------

    def status(self) -> dict:
        s = self._status()
        s["running"] = [
            {"kind": "comfy", "id": "job", "label": TEMPLATES[self.jobs[0]["tpl"]][1], "icon": TEMPLATES[self.jobs[0]["tpl"]][2],
             "pct": int(100 * p["step"] / p["total"]), "left": p.get("eta"), "page": "now"}
            for p in [s["comfy"].get("progress")] if p and self.jobs
        ]  # fmt: skip
        for r in s["tools"]["running"]:
            left = max(0, int(TOOL_SECS[r["tool"]] - (self.now() - r["started"])))
            s["running"].append(
                {"kind": "tool", **{k: r.get(k) for k in ("id", "label", "icon", "ask")}, "pct": r["progress"], "left": left}
            )
            s["running"][-1]["page"] = "tools" if r.get("ask") else "now"
        return s

    def _status(self) -> dict:
        m = self.machine()
        chat = max(0, m["gpu"]["mem_used"] - (0 if "comfyui" in self.off else int(2.5 * GIB)) - int(0.4 * GIB) - self.tts())
        return {
            "host": HOST,
            "time": self.now(),
            "machine": m,
            "services": self.services(),
            "models": self.models(),
            "comfy": self.comfy(),
            "ups": {"name": "Demo UPS 900", "status": "online", "charge": 100.0, "runtime": 1380, "watts": 61},
            "gpu_breakdown": [
                {"name": "Chat & speech servers", "bytes": chat, "estimated": True},
                {"name": "ComfyUI", "bytes": m["gpu"]["mem_used"] - chat - int(0.4 * GIB) - self.tts(), "slot": 2},
                {"name": "Other apps", "bytes": int(0.4 * GIB), "detail": "desktop", "slot": 3},
                {"name": "Text to speech", "bytes": self.tts(), "slot": 4, "custom": True},
            ],
            "shares": [
                {
                    "name": n,
                    "label": lbl,
                    "port": port,
                    "local": local,
                    "on": on,
                    "url": f"https://{HOST}{'' if port == 443 else ':' + str(port)}",
                    "locked": n == "dashboard",
                }
                for n, lbl, port, local, on in [
                    ("chat", "Chat page & API", 443, 1234, True),
                    ("openwebui", "Open WebUI", 3000, 3000, True),
                    ("comfyui", "ComfyUI", 8443, 8188, False),
                    ("speech", "Speech-to-text API", 10000, 1236, False),
                    ("alerts", "Phone alerts (ntfy)", 2586, 2586, True),
                    ("dashboard", "This dashboard", 8090, 8090, True),
                ]
            ],
            "ssh": True,
            "devices": [
                {"name": "laptop", "os": "macOS", "online": True, "ips": ["100.64.0.2"], "last_seen": ""},
                {"name": "phone", "os": "android", "online": True, "ips": ["100.64.0.3"], "last_seen": ""},
                {
                    "name": "desktop",
                    "os": "windows",
                    "online": False,
                    "ips": ["100.64.0.4"],
                    "last_seen": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now() - 2 * 86400)),
                },
            ],
            "outputs": self.outputs(),
            "storage": [
                {"name": "Chat models", "path": "/var/lib/llama/models", "bytes": sum(x["size"] for x in MODELS) + 9 * 10**9},
                {"name": "ComfyUI models", "path": f"{HOME}/AI/ComfyUI/models", "bytes": 212 * 10**9},
                {"name": "Images and videos", "path": f"{HOME}/Pictures/AI", "bytes": 41 * 10**9},
                {"name": "Docker", "path": f"{HOME}/.local/share/docker", "bytes": 18 * 10**9},
            ],
            "events": self.events(40),
            "alerts": [],
            "notify": {
                "enabled": self.notify_on,
                "kinds": {"job_done": True, "job_failed": True, "alert": True, "newer": True},
                "kind_labels": {
                    "job_done": "A video or image job finished",
                    "job_failed": "A job failed",
                    "alert": "A problem (service down, memory, heat, disk)",
                    "newer": "The check for newer models found something new",
                },
                "min_job_seconds": 60,
                "server": f"https://{HOST}:2586",
                "topic": "demo-topic",
                "subscribe_url": f"https://{HOST}:2586/demo-topic",
                "deep_link": f"ntfy://{HOST}:2586/demo-topic",
                "server_up": "alerts" not in self.off,
            },
            "mode": self.mode(),
            "chat_jobs": [],
            "chat_recent": self.chat_recent(),
            "comfy_jobs": self.comfy_jobs(),
            "settings": {
                "default_model": self.default_model,
                "mute": {"keys": {}},
                "energy_price": 0.2,
                "recovery": self.recovery,
                "ups_minutes": 5,
            },
            "interrupted": None,
            "power_risk": None,
            "tasks": self.tasks(),
            "tools": self.tools_summary(),
            "gpu": self.gpu(),
            "me": {"role": "admin", "who": "demo", "theme_at": self.look["at"]},
            "demo": True,
        }

    def history(self, rng: str | int) -> dict:
        span = int(rng) if str(rng).isdigit() else 3600
        step = max(10, span // 300)
        now, rows = int(self.now()), []
        for t in range(now - span, now, step):
            job = (t // 1800) % 4 == 1  # an invented job every two hours
            rows.append(
                [
                    t,
                    round(wave(t, 5200, 55, 58) + (20 if job else 0), 2),
                    round(wave(t, 37, 86, 99) if job else wave(t, 600, 0, 7)),
                    round(wave(t, 900, 62, 70) if job else wave(t, 1300, 41, 46), 1),
                    round(wave(t, 53, 104, 126) if job else wave(t, 700, 17, 24), 1),
                    round(wave(t, 5200, 69, 73) + (20 if job else 0), 2),
                    round(wave(t, 1100, 44, 52), 1),
                ]
            )
        return {"fields": ["t", "gpu_mem_gib", "gpu_busy", "gpu_temp", "gpu_power", "ram_gib", "cpu_temp"], "data": rows}

    def inventory(self) -> dict:
        folder = "/var/lib/llama/models"
        presets, files = [], []
        for m in MODELS:
            base = f"{folder}/{m['name']}-GGUF"
            fl = [{"path": f"{base}/{m['name']}-{m['quant']}.gguf", "role": "model"}]
            if "vision" in m["extras"]:
                fl.append({"path": f"{base}/mmproj-{m['name']}-F16.gguf", "role": "vision"})
            if "draft" in m["extras"]:
                fl.append({"path": f"{base}/draft-{m['name']}-{m['quant']}.gguf", "role": "draft"})
            presets.append(
                {
                    "id": m["id"],
                    "name": m["name"],
                    "quant": m["quant"],
                    "size": m["size"],
                    "ctx": str(m["ctx"]),
                    "thinking": "2000" if m["id"] == "cedar" else None,
                    "template": m["id"] == "qalam",
                    "files": fl,
                    "status": next(x["status"] for x in self.models() if x["id"] == m["id"]),
                }
            )
            for i, f in enumerate(fl):
                size = m["size"] if i == 0 else 900_000_000
                files.append(
                    {
                        "path": f["path"],
                        "rel": f["path"].removeprefix(folder + "/"),
                        "size": size,
                        "mtime": int(self.t0 - 9 * 86400),
                        "used_by": [m["id"]],
                    }
                )
        lora = f"{folder}/Atlas-35B-A3B-GGUF/Atlas-35B-Formal-Arabic-LoRA.gguf"
        files.append(
            {"path": lora, "rel": lora.removeprefix(folder + "/"), "size": 74_000_000, "mtime": int(self.t0 - 86400), "used_by": []}
        )
        comfy = [
            {
                "folder": name,
                "size": size,
                "files": [
                    {
                        "path": f"{HOME}/AI/ComfyUI/models/{name}/{fn}",
                        "rel": f"{name}/{fn}",
                        "size": size,
                        "mtime": int(self.t0 - 12 * 86400),
                        "link": False,
                    }
                ],
            }
            for name, fn, size in [
                ("diffusion_models", "motion2_t2v_int8.safetensors", 21 * 10**9),
                ("checkpoints", "sketchbook_xl_int8.safetensors", 14 * 10**9),
                ("text_encoders", "encoder_e2b.safetensors", 6 * 10**9),
                ("vae", "motion2_vae.safetensors", 1 * 10**9),
            ]
        ]
        return {
            "presets": presets,
            "chat_files": files,
            "comfy": comfy,
            "comfy_folders": ["checkpoints", "diffusion_models", "loras", "text_encoders", "upscale_models", "vae"],
            "disk": {"total": 1832 * 10**9, "free": 1068 * 10**9},
            "helper": True,
            "router_presets": [m["id"] for m in MODELS],
        }

    def templates(self) -> list[dict]:
        out = []
        for i, (tid, name, kind, models, prompt, _secs, peak) in enumerate(TEMPLATES):
            texts = [{"key": "pos.text", "label": "Prompt", "value": prompt, "negative": False}] if prompt else []
            if kind == "image":
                texts.append({"key": "neg.text", "label": "Avoid", "value": "blurry, watermark", "negative": True})
            out.append(
                {
                    "id": tid,
                    "name": name,
                    "kind": kind,
                    "created": self.t0 - (i + 1) * 86400,
                    "source": self.outputs()[i]["name"],
                    "models": models,
                    "loras": [],
                    "fields": {
                        "texts": texts,
                        "numbers": [
                            {
                                "key": "size.width",
                                "label": "Width",
                                "nodes": ["Size"],
                                "value": 1024 if kind == "image" else 864,
                                "int": True,
                                "targets": [["size.width", True]],
                            },
                            {
                                "key": "size.height",
                                "label": "Height",
                                "nodes": ["Size"],
                                "value": 1024 if kind == "image" else 480,
                                "int": True,
                                "targets": [["size.height", True]],
                            },
                            {
                                "key": "sampler.steps",
                                "label": "Steps",
                                "nodes": ["Sampler"],
                                "value": 8,
                                "int": True,
                                "targets": [["sampler.steps", True]],
                            },
                        ],
                        "seeds": [{"key": "noise.seed", "label": "Noise", "value": 12345}],
                        "images": [{"key": "load.image", "label": "Image to edit", "value": "lighthouse_00001_.png"}]
                        if tid == "t-edit"
                        else [],
                    },
                    "favorite": i == 0,
                    "mem": {"peak": peak, "runs": 3},
                    "usual": usual(_secs, _secs * 0.02, peak, _secs / 20),
                }
            )
        return out

    def model_updates(self) -> dict:
        """The Newer models list: invented models that came out after the invented ones this machine has."""
        day = lambda ago: time.strftime("%Y-%m-%d", time.localtime(self.t0 - ago * 86400))
        findings = [
            {
                "key": "changed:example/Qalam-OCR-4B-GGUF:1f0c9a7e2b44",
                "kind": "changed",
                "repo": "example/Qalam-OCR-4B-GGUF",
                "names": ["Qalam-OCR-4B"],
                "files": ["Qalam-OCR-4B-GGUF/Qalam-OCR-4B-Q8_0.gguf"],
                "updated": day(3),
                "chat": True,
            },
            {
                "key": "newer:cedar-lab/Cedar-2-27B-Instruct",
                "kind": "newer",
                "repo": "cedar-lab/Cedar-2-27B-Instruct",
                "have": "cedar-lab/Cedar-27B-Instruct",
                "names": ["Cedar-27B-Instruct"],
                "released": day(6),
                "downloads": 48200,
                "likes": 310,
                "gated": False,
                "license": "apache-2.0",
                "chat": True,
                "builds": [{"repo": "example/Cedar-2-27B-Instruct-GGUF", "downloads": 21900}],
                "wanted": [],
            },
            {
                "key": "look:juniper-ai/Juniper-40B-A4B-GGUF",
                "kind": "look",
                "repo": "juniper-ai/Juniper-40B-A4B-GGUF",
                "purpose": "text-generation",
                "released": day(11),
                "downloads": 312000,
                "likes": 940,
                "gated": False,
                "license": "apache-2.0",
                "based_on": "juniper-ai/Juniper-40B-A4B",
                "chat": True,
                "file": "Juniper-40B-A4B-Q8_0.gguf",
                "size": 43_100_000_000,
                "fit": "fits",
                "card": {
                    "summary": "A general chat model that also reads pictures. Its page reports 71.2 on its coding test against 66.0 for Atlas-35B-A3B.",
                    "verdict": "better",
                    "by": "Atlas-35B-A3B",
                },
            },
            {
                "key": "look:inkwell/Inkwell-2",
                "kind": "look",
                "repo": "inkwell/Inkwell-2",
                "purpose": "text-to-image",
                "released": day(20),
                "downloads": 87400,
                "likes": 1210,
                "gated": True,
                "license": "other",
                "based_on": None,
                "chat": False,
            },
        ]
        return {
            "checked": self.newer_checked,
            "running": False,
            "findings": [f for f in findings if f["key"] not in self.newer_hidden],
            "hidden": [{"key": k, "name": k.split(":")[1]} for k in self.newer_hidden],
            "left_out": {"build": 14, "older": 6, "smaller": 9, "too big": 2},
            "notes": [],
            "new": ["newer:cedar-lab/Cedar-2-27B-Instruct", "look:juniper-ai/Juniper-40B-A4B-GGUF"],
            "files": {
                "total": 14,
                "known": 12,
                "unknown": [
                    {
                        "path": "/models/comfy/vae/sketchbook_vae.safetensors",
                        "label": "vae/sketchbook_vae.safetensors",
                        "size": 335_000_000,
                    },
                    {"path": "/models/comfy/loras/paper_grain.safetensors", "label": "loras/paper_grain.safetensors", "size": 172_000_000},
                ],
            },
            "words": self.newer_words,
            "days": 90,
        }

    def library(self) -> dict:
        notes = [
            "everyday questions, sees pictures",
            "long documents in Arabic",
            "writing and reviewing code",
            "reading scans and receipts",
        ]
        rows = [
            {
                "id": m["id"],
                "name": m["name"],
                "quant": m["quant"],
                "size": m["size"],
                "ctx": str(m["ctx"]),
                "can": m["extras"],
                "note": self.notes.get(m["id"], notes[i]),
                "last_day": None,
                "days_ago": [0, 2, 9, 41][i],
                "requests": [900, 240, 96, 12][i],
                "requests_30": [400, 110, 31, 0][i],
                "speed": m["speed"],
                "tested": None,
                "status": "loaded" if m["id"] == self.loaded else "unloaded",
            }
            for i, m in enumerate(MODELS)
        ]
        return {
            "models": rows,
            "tidy": {
                "stale": [{"id": "qalam", "name": "Qalam-OCR-4B", "frees": 6_400_000_000, "days_ago": 41}],
                "stale_days": 30,
                "unused_files": {"n": 1, "bytes": 74_000_000},
                "staging": 3_100_000_000,
            },
        }

    def mode_plan(self) -> dict:
        m = self.model(self.loaded) if "chat" not in self.off else None
        if not m:
            return {"model": None, "unload": False, "text": "No chat model is loaded."}
        t = max((x for x in TEMPLATES if x[2] == "video"), key=lambda x: x[6])
        ram = self.machine()["ram"]
        available = ram["total"] - ram["used"]
        held = 0 if "comfyui" in self.off else int(2.5 * GIB)
        left = available - max(0, t[6] - held)
        gib = lambda n: f"{n / GIB:.0f} GiB"
        seen = f"the largest video job measured here, {t[1]}, needed {gib(t[6])}"
        fits = left >= 12 * GIB
        text = (
            f"{m['name']} can stay loaded: {seen} and {gib(available)} is free beside it."
            if fits
            else f"{m['name']} has to make room: {seen} and only {gib(available)} is free beside it."
        )
        return {
            "model": m["id"],
            "label": m["name"],
            "need": t[6],
            "name": t[1],
            "available": available,
            "left": left,
            "unload": not fits,
            "text": text,
        }

    def create_fit(self, tid: str | None) -> dict:
        t = next((x for x in TEMPLATES if x[0] == tid), None)
        if not t:
            raise ValueError("choose a template")
        m = self.machine()
        available = m["ram"]["total"] - m["ram"]["used"]
        held = 0 if "comfyui" in self.off else int(2.5 * GIB)
        extra = max(0, t[6] - held)
        left = available - extra
        fits = left >= 12 * GIB
        gib = lambda n: f"{n / GIB:.0f} GiB"
        short = f"That is {gib(-left)} short." if left < 0 else f"That would leave only {gib(left)}."
        text = (
            None
            if fits
            else f"Not enough free memory: this template used up to {gib(t[6])} before, ComfyUI holds {gib(held)} now and {gib(available)} is "
            f"free. {short} Unload the chat model to make room, or queue it anyway."
        )
        return {
            "known": True,
            "fits": fits,
            "peak": t[6],
            "runs": 3,
            "available": available,
            "held": held,
            "extra": extra,
            "left": left,
            "text": text,
        }

    def gallery(self, p: dict | None = None) -> dict:
        items = []
        for i, o in enumerate(self.outputs()):
            video, solid = o["type"] == "video", o["type"] == "3d"
            t = TEMPLATES[2 if video else i % 2]
            items.append(
                {
                    "rel": o["name"],
                    "mtime": o["mtime"],
                    "size": o["size"],
                    "type": o["type"],
                    "w": None if solid else 864 if video else 1024,
                    "h": None if solid else 480 if video else 1024,
                    "duration": 5.0 if video else None,
                    "has_workflow": not solid,
                    "prompt": None if solid else t[4],
                    "models": [] if solid else t[3],
                    "loras": [],
                    "seed": None if solid else 1000 + i,
                    "steps": None if solid else 8,
                    "wf_kind": "3d" if solid else t[2],
                }
            )
        return studio.arrange(items, p or {}, self.now())

    def checks(self) -> dict:
        rows = [
            ("Services", "Chat API answers", True, "HTTP 200 in 1 ms", None),
            (
                "Services",
                "ComfyUI answers",
                "comfyui" not in self.off,
                "HTTP 200 in 2 ms" if "comfyui" not in self.off else "no answer",
                "hikma start comfyui",
            ),
            ("Services", "Open WebUI answers", True, "HTTP 200 in 3 ms", None),
            ("Services", "No failed background services", True, "none failed", None),
            ("Network", "Tailscale connected", True, f"Running · {HOST}", None),
            ("Network", "Internet reachable", True, "HTTPS answered in 212 ms", None),
            ("Network", "Clock in sync", True, "synchronised", None),
            ("Resources", "Enough free memory", True, "49.7 GiB free", None),
            ("Resources", "Disk has room", True, "1068 GB free (42% used)", None),
            ("Resources", "Temperatures normal", True, "hottest 52°C", None),
            ("Safety", "Memory guard running", True, "active", None),
            ("Safety", "Root helper installed", True, "/usr/local/sbin/hikma-root", None),
            ("Safety", "Last shutdown was clean", False, "the computer stopped suddenly 1 day ago", "See Hardware, Sudden stops"),
            ("Safety", "No restart pending", None, "a restart is needed to finish updates", "hikma reboot"),
            ("Strix Halo tuning", "GPU memory limit (TTM)", True, "112 GiB for the GPU, 11 GiB always left for the system", None),
            ("Strix Halo tuning", "llama.cpp flash attention on", True, "flash-attn = on", None),
            ("Strix Halo tuning", "No memory pressure", True, "stalled on memory 0.0% of the last minute", None),
        ]
        items = [{"group": g, "name": n, "ok": ok, "detail": d, "fix": None if ok else fix} for g, n, ok, d, fix in rows]
        return {
            "t": self.now(),
            "items": items,
            "summary": {
                "ok": sum(i["ok"] is True for i in items),
                "warn": sum(i["ok"] is None for i in items),
                "bad": sum(i["ok"] is False for i in items),
            },
        }

    def levels(self) -> dict:
        kept = {"ok": True, "goal": 100.0}
        return {
            "days": 30,
            "seconds": 29 * 86400,
            "levels": [
                {"id": "answers", "goal": 99.5, "value": 99.96, "ok": True, "down": 1010, "allowed": 12528},
                {"id": "quick", "goal": 95.0, "value": 98.41, "ok": True, "reads": 214300, "slow": 3407},
                {"id": "kept", **kept, "value": 100.0, "kept": 23, "lost": 0},
                {"id": "files", "goal": 0, "value": 0, "ok": True, "names": []},
            ],
        }

    def uptime(self, rng: str) -> dict:
        hours = 168 if rng == "7d" else 24
        n, start = 48, int(self.now()) - hours * 3600
        out = []
        for i, (name, label, _kind, _url) in enumerate(SERVICES[:5]):
            strip = [1] * n
            if i == 2:
                strip[30:33] = [2, 2, 2]  # ComfyUI was turned off for a while
            if i == 0:
                strip[12] = 0
            up, down, off = strip.count(1), strip.count(0), strip.count(2)
            per = hours * 60 // n
            incidents = [{"start": start + 12 * per * 60, "end": start + 13 * per * 60, "minutes": 4}] if i == 0 else []
            out.append(
                {
                    "name": name,
                    "label": label,
                    "strip": strip,
                    "availability": round(100 * up / max(1, up + down), 1),
                    "minutes": {"up": up * per, "down": down * 4, "off": off * per, "nodata": 0},
                    "incidents": incidents,
                }
            )
        return {"range": "7d" if rng == "7d" else "24h", "start": start, "first": start, "bucket_minutes": hours * 60 // n, "services": out}

    def stats(self, days: int) -> dict:
        today = int(self.now())
        rows = []
        for back in range(days - 1, -1, -1):
            d = time.strftime("%Y-%m-%d", time.localtime(today - back * 86400))
            k = (back * 7919) % 13
            rows.append(
                {
                    "day": d,
                    "requests": 30 + k * 9,
                    "tokens_in": 40000 + k * 21000,
                    "tokens_out": 12000 + k * 5200,
                    "jobs": k % 7,
                    "job_minutes": round((k % 7) * 3.4, 1),
                    "failed": 1 if k == 5 else 0,
                    "kwh": round(0.5 + k * 0.11, 2),
                    "energy_hours": 24.0,
                }
            )
        return {
            "days": rows,
            "models": [
                {
                    "model": m["id"],
                    "name": m["name"],
                    "req": 400 - i * 110,
                    "in": 900000 - i * 200000,
                    "out": 310000 - i * 70000,
                    "secs": 5800.0 - i * 1300,
                    "tps": m["speed"],
                }
                for i, m in enumerate(MODELS[:3])
            ],
            "kinds": [{"kind": "image", "n": 61, "secs": 1420, "failed": 1}, {"kind": "video", "n": 14, "secs": 2310, "failed": 0}],
            "speedtests": [],
            "energy_price": 0.2,
            "first_day": rows[0]["day"],
        }

    def hardware(self) -> dict:
        t = self.now()
        return {
            "cpu": {
                "model": "Demo CPU 16-core",
                "cores": 32,
                "mhz": 2400,
                "mhz_max": 5100,
                "load": [round(wave(t, 120, 0.2, 1.4), 2), 0.6, 0.5],
            },
            "mem": {"total": int(122.7 * GIB), "available": 50 * GIB, "cached": 9 * GIB, "swap_total": 8 * GIB, "swap_free": 8 * GIB},
            "sensors": [
                {"chip": "CPU", "label": "Tctl", "temp": round(wave(t, 200, 44, 52), 1), "crit": 100.0},
                {"chip": "GPU", "label": "edge", "temp": round(wave(t, 300, 41, 46), 1), "crit": None},
                {"chip": "NVMe SSD", "label": "Composite", "temp": 39.9, "crit": 89.8},
                {"chip": "GPU", "label": "power", "temp": None, "crit": None, "watts": round(wave(t, 70, 17, 24), 1)},
            ],
            "disks": [
                {
                    "name": "nvme0n1",
                    "size": 2000 * 10**9,
                    "model": "Demo NVMe 2TB",
                    "firmware": "1.0",
                    "kind": "NVMe SSD",
                    "parts": [
                        {
                            "name": "nvme0n1p1",
                            "size": 10**9,
                            "fs": "vfat",
                            "mount": "/boot/efi",
                            "usage": {"total": 10**9, "free": 9 * 10**8},
                        },
                        {
                            "name": "nvme0n1p2",
                            "size": 1999 * 10**9,
                            "fs": "ext4",
                            "mount": "/",
                            "usage": {"total": 1832 * 10**9, "free": 1068 * 10**9},
                        },
                    ],
                }
            ],
            "net": [
                {
                    "name": "eth0",
                    "state": "up",
                    "mac": "02:00:00:00:00:01",
                    "addrs": ["192.168.1.20"],
                    "speed": 2500,
                    "wifi": False,
                    "rx": 91 * 10**9,
                    "tx": 12 * 10**9,
                    "rx_rate": 18200.0,
                    "tx_rate": 6400.0,
                },
                {
                    "name": "tailscale0",
                    "state": "unknown",
                    "mac": "",
                    "addrs": ["100.64.0.1"],
                    "speed": None,
                    "wifi": False,
                    "rx": 4 * 10**9,
                    "tx": 9 * 10**9,
                    "rx_rate": 900.0,
                    "tx_rate": 2100.0,
                },
            ],
            "uptime": int(3 * 86400 + 7 * 3600 + (t - self.t0)),
            "boots": [
                {
                    "index": -i,
                    "id": f"boot{i}",
                    "first": t - (i + 1) * 3 * 86400,
                    "last": t - i * 3 * 86400,
                    "clean": None if i == 0 else i % 2 == 0,
                }
                for i in range(5)
            ],
            "bios": {
                "sys_vendor": "Demo",
                "product_name": "Mini PC",
                "board_name": "Mini PC",
                "bios_version": "1.07",
                "bios_date": "03/18/2026",
            },
        }

    def crashes(self) -> dict:
        advice = (
            "The chip kept no reset reason, which is what a loss of power looks like. Did the lights or the router go off too? Then it was a "
            "power cut, and a battery backup (UPS) is the fix."
        )
        reports = []
        for i, ended in enumerate(sorted(self.cuts(), reverse=True)[:6]):
            samples = [
                {
                    "t": ended - 300 + k * 3,
                    "gpu": round(wave(k, 40, 0, 9)),
                    "gpu_c": round(wave(k, 90, 41, 45), 1),
                    "watts": round(wave(k, 30, 17, 23), 1),
                    "gpu_gib": 55.2,
                    "free_gib": 51.0,
                    "cpu_c": 46.0,
                    "load": 0.4,
                    "stall": 0.0,
                    "model": "atlas",
                    "job": False,
                }
                for k in range(100)
            ]
            reports.append(
                {
                    "id": f"cut{i}",
                    "ended": ended,
                    "ran": 9000.0 + i * 2100,
                    "off": 48.0 + i * 11,
                    "kernel": "7.3.0-demo",
                    "reasons": [],
                    "can_tell": True,
                    "last": samples[-1],
                    "samples": samples,
                    "log": ["demo kernel: everything was normal", "demo llama-server: slot released"],
                    "net": {"net": 96.0, "t": int(ended + 150)},
                    "verdict": {"cause": "cut", "title": "Power cut", "sure": "likely", "advice": advice},
                }
            )
        pattern = "6 of the last 14 runs stopped suddenly. The network came back late after each one, so they were power cuts, not faults of this computer."
        return {"reports": reports, "starts": 14, "pattern": pattern}

    def power_calendar(self) -> dict:
        from .blackbox import calendar  # a pure function: it reads nothing

        return calendar([{"ended": t, "off": 40.0 + (i * 37) % 140, "cause": "cut"} for i, t in enumerate(self.cuts())], self.now())

    def processes(self) -> dict:
        names = [
            ("llama-server", 58.1, 6.2),
            ("python", 3.4, 2.1),
            ("dockerd", 0.3, 0.2),
            ("hikma", 0.5, 0.1),
            ("tailscaled", 0.2, 0.1),
            ("ntfy", 0.1, 0.05),
            *((f"helper-{i:02d}", 0.004 * i, 0.01 * (i % 7)) for i in range(1, 61)),  # enough for a second page
        ]
        items = [
            {
                "pid": 2100 + i * 37,
                "name": n,
                "cmd": f"/usr/bin/{n} --demo",
                "user": "llama" if i == 0 else "demo",
                "own": i != 0,
                "cpu": round(c * 0.2, 1),
                "rss": int(g * GIB),
                "mem_pct": round(g / 1.227, 1),
                "threads": 4 + i * 3,
                "state": "S",
                "start": int(self.t0 - 3 * 86400),
                "label": ["Chat server", "ComfyUI", None, "This dashboard", None, "Phone alerts"][i] if i < 6 else None,
                "gpu": int(3.2 * GIB) if i == 1 else None,
                "protected": i in (0, 3),
            }
            for i, (n, g, c) in enumerate(names)
        ]
        return {
            "totals": {"count": 312, "running": 1, "threads": 1480, "load": [0.6, 0.5, 0.5], "cpus": 32, "cpu": 2.4},
            "items": items,
        }

    def doctor(self) -> dict:
        rows = [
            ("Hikma", "Python 3.11 or newer", True, "3.14.4"),
            ("Hikma", "Settings are understood", True, "every name and value in the file"),
            ("Hikma", "Data folder fits this version", True, "layout 1"),
            ("Hikma", "Starts with the computer", True, "hikma.service: enabled"),
            ("Hikma", "Runs without anyone logged in", True, "linger: yes"),
            ("Hikma", "Root helper", True, "/usr/local/sbin/hikma-root"),
            ("Services", "Chat server", True, "llama.service installed"),
            ("Services", "ComfyUI", True, "comfyui.service installed"),
            ("Services", "Open WebUI", True, "container open-webui found"),
            ("Folders", "Chat models", True, "/var/lib/llama/models"),
            ("Tools", "ffmpeg", True, "/usr/bin/ffmpeg"),
            ("Power", "UPS (battery backup)", True, "Demo UPS 900: online, 100% charged"),
            ("Remote access", "Tailscale", True, HOST),
        ]
        items = [{"group": g, "name": n, "ok": ok, "detail": d, "fix": None} for g, n, ok, d in rows]
        return {"items": items, "summary": {"ok": len(items), "optional": 0, "missing": 0}}

    def planner(self) -> dict:
        ctxs = [8192, 16384, 32768, 65536, 131072, 262144]
        free = int(112.5 * GIB)
        models = []
        for m in MODELS:
            plan = []
            for c in ctxs:
                kv = int(c * 110_000 * (m["size"] / 30e9))
                need = int(m["size"] + kv + 2 * GIB)
                plan.append(
                    {
                        "ctx": c,
                        "need": need,
                        "kv": kv,
                        "fit": "over" if c > m["ctx"] * 2 else "fits" if need < free - 12 * GIB else "tight" if need < free else "no",
                    }
                )
            models.append({"id": m["id"], "name": m["name"], "size": m["size"], "ctx": m["ctx"], "trained": m["ctx"] * 2, "plan": plan})
        return {"capacity": free, "contexts": ctxs, "models": models}

    def fit(self) -> list[dict]:
        m0 = self.machine()
        available = m0["ram"]["total"] - m0["ram"]["used"]
        cur = self.model(self.loaded)
        out = []
        for m in MODELS:
            need = int(m["size"] + 5 * GIB)
            freed = int(cur["size"] + 3 * GIB) if cur and cur is not m else 0
            left = available + freed - need
            out.append(
                {
                    "model": m["id"],
                    "need": need,
                    "available": available,
                    "freed": freed,
                    "replaces": [cur["id"]] if cur and freed else [],
                    "reserve": 12 * GIB,
                    "left": left,
                    "comfy_job": bool(self.job()),
                    "ok": left >= 12 * GIB,
                    "status": "loaded" if m is cur else "unloaded",
                    "kv_cache": 3 * GIB,
                }
            )
        return out

    def log_search(self, params: dict) -> dict:
        t = self.now()
        lines = [
            (6, "llama", "srv  update_slots: all slots are idle"),
            (4, "kernel", "amdgpu: demo warning that needs no action"),
            (6, "comfyui", "Prompt executed in 14.21 seconds"),
            (3, "docker", "demo error: a container restarted once"),
            (6, "hikma", "Hikma dashboard on http://127.0.0.1:8090"),
            (5, "tailscaled", "magicsock: endpoints changed"),
        ]
        want = {"errors": 3, "warnings": 4, "info": 6, "all": 7}.get(params.get("level", "warnings"), 4)
        q = (params.get("q") or "").lower()
        items = [
            {"t": t - 60 * (i + 1), "p": p, "src": s, "msg": msg} for i, (p, s, msg) in enumerate(lines) if p <= want and q in msg.lower()
        ]
        return {"items": items, "truncated": False}

    def get(self, path: str, p: dict) -> Any:
        """The answer to a GET route, or None if the demo has no such route."""
        fixed = {
            "/api/alert-rules": {"gpu_mem": 95, "gpu_temp": 95, "cpu_temp": 95, "disk": 90, "ram_free_gib": 6},
            "/api/prefs": self.look,
            "/api/backups": [],
            "/api/mute": {"until": None, "keys": {}},
            "/api/speedtests": [],
            "/api/preset-template": {
                "id": p.get("id"),
                "text": "{{ bos_token }}{% for m in messages %}{{ m.content }}{% endfor %}" if p.get("id") == "qalam" else "",
            },
            "/api/release": {
                "current": __version__,
                "latest": __version__,
                "newer": False,
                "url": "https://github.com/specOper99/hikma/releases",
                "enabled": True,
            },
            "/api/tokens": {
                "local": "admin",
                "users": {"friend@example.com": "viewer"},
                "roles": ["viewer", "operator", "admin"],
                "tokens": [],
            },
            "/api/webhooks": {"items": [], "formats": ["json", "discord", "slack"], "kinds": ["job_done", "job_failed", "alert", "newer"]},
            "/api/logs": {"name": p.get("name"), "text": "demo log line 1\ndemo log line 2\ndemo log line 3\n"},
            "/api/container-logs": {"text": "demo container log\n"},
            "/api/help": {"demo": "This is the demo. The real server lists every route here."},
            "/api/hf/search": [
                {
                    "id": f"example/{m['name']}-GGUF",
                    "downloads": 120000 - i * 21000,
                    "likes": 900 - i * 150,
                    "updated": "2026-12-09",
                    "tags": ["gguf", "text-generation"],
                    "gated": False,
                }
                for i, m in enumerate(MODELS)
            ],
            "/api/sessions": {
                "logins": [
                    {
                        "id": "3",
                        "user": "demo",
                        "tty": "tty2",
                        "service": "gdm-password",
                        "type": "wayland",
                        "remote": False,
                        "host": None,
                        "state": "active",
                        "since": "Mon 09:12",
                    }
                ],
                "dashboard": [
                    {"device": "this computer", "first": self.t0 - 7200, "count": 412, "last": self.now()},
                    {"device": "phone", "first": self.t0 - 86400, "count": 96, "last": self.now() - 1800},
                ],
            },
            "/api/containers": {
                "items": [
                    {
                        "name": n,
                        "id": f"{i + 1:012x}",
                        "image": img,
                        "state": "running",
                        "status": "Up 3 days",
                        "ports": ports,
                        "created": "2026-12-01",
                        "networks": "bridge",
                        "managed": True,
                        "cpu": "0.06%",
                        "mem": mem,
                        "net": "429kB / 487kB",
                        "pids": "18",
                    }
                    for i, (n, img, ports, mem) in enumerate(
                        [
                            ("open-webui", "example/open-webui:main", "127.0.0.1:3000->8080/tcp", "612MiB"),
                            ("ntfy", "example/ntfy", "127.0.0.1:2586->80/tcp", "48MiB"),
                        ]
                    )
                ]
            },
            "/api/ports": [
                {
                    "proto": "tcp",
                    "port": port,
                    "addr": addr,
                    "scope": "this computer only" if addr == "127.0.0.1" else "every network",
                    "name": name,
                    "process": proc,
                }
                for port, addr, name, proc in [
                    (8090, "127.0.0.1", "This dashboard", "hikma"),
                    (1234, "127.0.0.1", "Chat server", "llama-server"),
                    (8188, "127.0.0.1", "ComfyUI", "python"),
                    (22, "0.0.0.0", "SSH", "sshd"),
                ]
            ],
            "/api/schedule": {
                "items": [],
                "actions": {
                    "mode": {"label": "Switch mode", "keys": {"mode": ["chat", "video", "on", "off"]}},
                    "model": {"label": "Chat model", "keys": {"action": ["load", "unload"], "model": "model"}},
                    "service": {"label": "Service", "keys": {"action": ["start", "stop", "restart"], "name": "service"}},
                    "backup-now": {"label": "Save a backup", "keys": {}},
                    "model-updates-check": {"label": "Look for newer models", "keys": {"pages": ["skip", "read"]}},
                },
                "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            },
            "/api/system": {
                "os": "Demo Linux 26.04",
                "kernel": "7.3.0-demo",
                "llama": "llama-b13550",
                "comfyui": "0.9.2",
                "openwebui": "main",
                "docker": "29.1",
                "helper": True,
                "updates": {"checked": self.t0 - 7200, "items": [], "reboot": False},
                "tasks": self.tasks(),
                "cleanup": {"comfy-temp": 0, "staging": 0, "journal": "378.7M"},
            },
        }
        if path in fixed:
            return fixed[path]
        made = {
            "/api/status": self.status,
            "/api/history": lambda: self.history(p.get("range", 3600)),
            "/api/events": lambda: self.events(int(p.get("n", 100))),
            "/api/inventory": self.inventory,
            "/api/templates": self.templates,
            "/api/create-fit": lambda: self.create_fit(p.get("template")),
            "/api/mode-plan": self.mode_plan,
            "/api/gallery": lambda: self.gallery(p),
            "/api/media-info": lambda: next((g for g in self.gallery()["items"] if g["rel"] == p.get("f")), {}),
            "/api/checks": self.checks,
            "/api/levels": self.levels,
            "/api/uptime": lambda: self.uptime(p.get("range", "24h")),
            "/api/stats": lambda: self.stats(min(90, int(p.get("days", 30)))),
            "/api/hardware": self.hardware,
            "/api/crashes": self.crashes,
            "/api/power-calendar": self.power_calendar,
            "/api/processes": self.processes,
            "/api/doctor": self.doctor,
            "/api/planner": self.planner,
            "/api/fit": self.fit,
            "/api/tasks": self.tasks,
            "/api/library": self.library,
            "/api/model-updates": self.model_updates,
            "/api/side-by-side": self.side_by_side,
            "/api/chat-keys": lambda: self.chat_keys_view(max(1, min(100, int(p.get("days") or 30)))),
            "/api/held": lambda: [{k: h[k] for k in ("id", "title", "due", "added", "count")} for h in self.held],
            "/api/tools": self.tools,
            "/api/tool-words": lambda: TOOL_WORDS.get(p.get("lang", ""), {}),
            "/api/gpu": self.gpu,
            "/api/now": self.now_view,
            "/api/glance": lambda: health.glance_of(self.checks(), 1, sum(bool(r.get("ask")) for r in self.tools()["runs"]), 0, 0),
            "/api/ledger": lambda: {"rows": self.ledger()[: int(p.get("n", 60))], "total": len(self.ledger())},
            "/api/preview": lambda: {"on": self.preview_on, "t": None, "job": None},
            "/api/tool-editor": lambda: {
                "enabled": True,
                "dirs": [f"{HOME}/bin"],
                "programs": [f"{HOME}/bin/{x}" for x in ("ai-dub", "ai-film", "ai-minutes", "ai-voiceover")],
                "made": [],
                "kinds": ["text", "number", "choice", "tags", "check", "file"],
                "lists": ["voices"],
            },
            "/api/tool-log": lambda: {"id": p.get("id", ""), "text": TOOL_LOG},
            "/api/log-search": lambda: self.log_search(p),
            "/api/hf/files": lambda: {
                "repo": p.get("repo"),
                "groups": [
                    {
                        "key": "Q8_0",
                        "name": "Q8_0",
                        "files": [{"path": "model-Q8_0.gguf", "size": 25 * 10**9, "sha256": "0" * 64}],
                        "size": 25 * 10**9,
                        "parts": 1,
                        "role": "model",
                        "gguf": True,
                        "fit": "fits",
                    }
                ],
            },
        }
        return made[path]() if path in made else None

    def tool_run(self, r: dict) -> dict:
        """One run of a tool as the Tools page shows it; its progress follows the clock."""
        tool = next(t for t in TOOLS if t["name"] == r["tool"])
        gone = self.now() - r["start"]
        state = r.get("state") or ("queued" if gone < 0 else "done" if gone >= r["secs"] and not r.get("approve") else "running")
        pct = 0 if state == "queued" else 100 if state == "done" else r.get("at", int(min(97, 100 * gone / r["secs"])))
        steps = TOOL_STEPS[r["tool"]]
        ask, redoing = None, r.get("redo_until", 0) > self.now()
        if r.get("approve") and state == "running" and (pct >= 30 or redoing):  # the pictures are made: it waits before the clips
            pct, ask = 30, None if redoing else self.tool_ask(r)
        files = [g for g in self.gallery()["items"] if g["rel"] in r.get("results", [])] if state == "done" else []
        return {
            "id": r["id"],
            "tool": r["tool"],
            "label": tool["label"],
            "icon": tool["icon"],
            "status": state,
            "started": r["start"],
            "ended": None if state in ("running", "queued") else r["start"] + min(gone, r["secs"]) * (pct / 100 if state != "done" else 1),
            "by": "dashboard (phone)",
            "progress": None if state == "queued" else pct,
            "text": "" if state == "queued" else "Done" if state == "done" else steps[min(len(steps) - 1, pct * len(steps) // 100)],
            **({"ask": ask} if ask else {"text": "Making the marked pictures again"} if redoing else {}),
            **({"answered": r["answered"]} if r.get("answered") else {}),
            **{k: r[k] for k in ("after", "at") if r.get(k)},
            "shown": r["shown"],
            "detail": {"interrupted": "it was cut off", "cancelled": "you stopped it"}.get(state, ""),
            "resumes": r.get("resumes", 0),
            "results": [
                {
                    "path": f"{HOME}/Pictures/AI/{g['rel']}",
                    "name": g["rel"].split("/")[-1],
                    "type": g["type"],
                    "rel": g["rel"],
                    "size": g["size"],
                    "mtime": g["mtime"],
                }
                for g in files
            ],
            "can_resume": state in ("interrupted", "cancelled"),
        }

    STILLS = (  # the pictures a film asks about, with the words they were made from
        ("lighthouse_00001_.png", "A lighthouse at dusk, waves breaking on the rocks below"),
        ("tea_house_00003_.png", "The keeper pours tea by a small window, a storm lamp beside him"),
        ("desert_road_00004_.png", "A bottle with a rolled letter lies on wet sand at low tide"),
    )

    def tool_ask(self, r: dict) -> dict:
        """The question a film asks once its pictures are made, as the Tools page gets it."""
        since = r.setdefault("asked", self.now())
        files = {g["rel"]: g for g in self.gallery()["items"]}
        items = []
        for i, (rel, text) in enumerate(self.STILLS, 1):
            g = files[rel]
            f = {"path": f"{HOME}/Pictures/AI/{rel}", "name": rel, "type": g["type"], "rel": rel, "size": g["size"], "mtime": g["mtime"]}
            items.append({"id": str(i), "label": f"Scene {i}", "text": r.get("texts", {}).get(str(i), text), "edit": True, "file": f})
        return {
            "id": f"stills-{r.get('round', 1)}",
            "title": "Are these pictures right for the film?",
            "text": "Each clip takes about six minutes. A picture made again now costs seconds.",
            "items": items,
            "choices": [
                {"id": "go", "label": "Make the clips", "marks": False},
                {"id": "redo", "label": "Make the marked pictures again", "marks": True},
            ],
            "otherwise": "it goes on with these pictures",
            "since": since,
            "until": since + 3600,
        }

    def tool_answer(self, b: dict) -> str:
        r = next((r for r in self.tool_runs if r["id"] == b.get("id")), None)
        q = self.tool_run(r).get("ask") if r else None
        choice = next((c for c in q["choices"] if c["id"] == b.get("choice")), None) if q and q["id"] == b.get("ask") else None
        if not r or not q or not choice:
            raise ValueError("that question is no longer open")
        given = b.get("marks")
        marks = given if isinstance(given, dict) else {}
        if choice["marks"]:
            if not marks or not set(marks) <= {it["id"] for it in q["items"]}:
                raise ValueError(f"mark at least one item for “{choice['label']}”")
            texts = {k: str(v["text"])[:2000] for k, v in marks.items() if isinstance(v, dict) and str(v.get("text") or "").strip()}
            r.update(round=r.get("round", 1) + 1, redo_until=self.now() + 3, texts={**r.get("texts", {}), **texts})
            r.pop("asked", None)
        else:
            r.update(approve=False, start=self.now() - r["secs"] * 0.3)
        r["answered"] = {"ask": q["id"], "title": q["title"], "choice": choice["label"], "t": self.now()}
        self.say("action", f"{self.tool_run(r)['label']}: “{choice['label']}” was answered to “{q['title']}”")
        return f"Answered: {choice['label']}"

    def tools(self) -> dict:
        runs = [self.tool_run(r) for r in self.tool_runs]
        tools = [
            {**t, "usual": usual(TOOL_SECS[t["name"]], TOOL_SECS[t["name"]] * 0.021 if t["gpu"] else 0.4), "made": False} for t in TOOLS
        ]
        return {"tools": tools, "runs": runs, "problems": [], "upload_max": 4 * 2**30, "survives_restart": True, "editor": True}

    def tools_summary(self) -> dict:
        runs = self.tools()["runs"]
        gpu = {t["name"]: t["gpu"] for t in TOOLS}
        running = [
            {
                **{k: r[k] for k in ("id", "tool", "label", "icon", "progress", "text", "started", "by")},
                "gpu": gpu[r["tool"]],
                **({"ask": r["ask"]["title"]} if r.get("ask") else {}),
            }
            for r in runs
            if r["status"] == "running"
        ]
        queued = [{k: r.get(k) for k in ("id", "tool", "label", "icon", "at", "after")} for r in reversed(runs) if r["status"] == "queued"]
        return {"n": len(TOOLS), "running": running, "queued": queued}

    # ---------- what is running, and who has the GPU ----------

    def gpu(self) -> dict:
        now = self.now()
        if self.claim and self.claim["until"] <= now:
            self.claim = None
        using = []
        c = self.comfy()
        if c.get("running"):
            using.append(
                {"kind": "comfy", "text": f"a ComfyUI job ({c['model']}), step {c['progress']['step']} of {c['progress']['total']}"}
            )
        if c.get("pending"):
            using.append({"kind": "queue", "text": f"{c['pending']} queued ComfyUI job{'s' if c['pending'] > 1 else ''}"})
        using += [{"kind": "tool", "text": f"the tool {r['label']}"} for r in self.tools_summary()["running"] if r["gpu"]]
        claim = {**self.claim, "left": int(self.claim["until"] - now)} if self.claim else None
        m = self.machine()["ram"]
        return {
            "claim": claim,
            "using": using,
            "free": not using and not claim,
            "chat_idle": 420 if self.loaded else None,
            "ram_free": m["total"] - m["used"],
        }

    def chat_busy(self) -> bool:
        return False  # the invented chat model is never in the middle of an answer

    def ledger(self) -> list[dict]:
        now, rows = self.now(), []
        made = [
            ("tool", "film", "Idea to film", 2460),
            ("comfy", "t-video", "Paper boat (video)", 410),
            ("tool", "minutes", "Recording to minutes", 610),
        ]
        made += [
            ("comfy", "t-image", "Sketchbook XL (image)", 14),
            ("comfy", "t-upscale", "Upscale ×2", 95),
            ("tool", "model3d", "Picture to 3D", 330),
        ]
        for i, (kind, name, label, took) in enumerate(made * 2):
            gpu = kind == "comfy" or name != "minutes"
            rows.append(
                {
                    "t": now - 1500 - i * 5200,
                    "kind": kind,
                    "name": name,
                    "label": label,
                    "what": "tool" if kind == "tool" else "video" if "video" in name else "image",
                    "ok": i != 7,
                    "status": "failed" if i == 7 else "done",
                    "took": int(took * (1 + (i % 3) * 0.06)),
                    "wh": round(took * (0.021 if gpu else 0.004), 1),
                    "peak": int((31 if "video" in name or name == "film" else 12) * GIB) if gpu else None,
                }
            )
        return rows

    def now_view(self) -> dict:
        s, now = self.status(), self.now()
        c, j, job = s["comfy"], self.job(), None
        if c.get("running") and j:
            t = TEMPLATES[j["tpl"]]
            before = usual(t[5], t[5] * 0.02, t[6], t[5] / 20)
            job = {
                "id": c["job_id"],
                "label": t[1],
                "kind": t[2],
                "progress": c["progress"],
                "elapsed": c["elapsed"],
                "quiet": False,
                "held": int(t[6] * 0.93),
                "peak": t[6],
                "wh": round(c["elapsed"] * 0.02, 2),
                "step_s": round(t[5] / 20, 1),
                "usual": before,
                "left": max(0, t[5] - c["elapsed"]),
                "of_tool": False,
            }
        tools = []
        for r in s["tools"]["running"]:
            took = TOOL_SECS[r["tool"]]
            gone = now - r["started"]
            tools.append(
                {
                    **r,
                    "wh": round(gone * (0.021 if r["gpu"] else 0.004), 1),
                    "free_low": int(58 * GIB),
                    "usual": usual(took, took * 0.02),
                    "left": max(0, int(took - gone)),
                }
            )
        waiting = [{"kind": "comfy", "id": j["id"], "label": TEMPLATES[j["tpl"]][1]} for j in self.jobs[1:]]
        waiting += [{"kind": "tool", **q} for q in s["tools"]["queued"]]
        waiting += [{"kind": "held", "id": h["id"], "label": h["title"], "due": h["due"]} for h in self.held]
        both = c.get("running") and self.loaded
        slow = (
            [{"key": "profile", "text": f"The power profile is {self.power}. The performance profile is faster."}]
            if self.power != "performance" and (job or tools)
            else []
        )
        ram = s["machine"]["ram"]
        return {
            "t": now,
            "gpu": s["gpu"],
            "memory": {"total": ram["total"], "used": ram["used"], "owners": s["gpu_breakdown"]},
            "watts": s["machine"]["gpu"].get("power"),
            "chat": [],
            "job": job,
            "tools": tools,
            "tasks": [t for t in s["tasks"] if t.get("status") == "running"],
            "waiting": waiting,
            "slow": slow + ([{"key": "both", "text": BOTH}] if both and self.chat_busy() else []),
            "recent": self.ledger()[:12],
            "price": 0.2,
            "preview": {"on": self.preview_on, "t": None, "job": None},
        }

    # ---------- POST ----------

    def chat_key(self, name: str, days_old: float, daily: int, on: bool, hours: float | None, share: float) -> dict:
        return {
            "id": hashlib.sha256(name.encode()).hexdigest()[:8],
            "name": name,
            "created": self.t0 - 86400 * days_old,
            "last_used": None if hours is None else self.t0 - 3600 * hours,
            "on": on,
            "daily": daily,
            "share": share,
        }

    def chat_keys_view(self, days: int) -> dict:
        """The keys of the chat API with what each used: a fixed share of the invented chat use."""
        rows = self.stats(min(90, days))["days"]
        total = {k: sum(r[k] for r in rows) for k in ("requests", "tokens_in", "tokens_out")}
        today = rows[-1] if rows else {"requests": 0, "tokens_in": 0, "tokens_out": 0}
        keys = []
        for k in self.chat_keys:
            s, live = k["share"] * 0.6, k["on"] and k["share"]
            keys.append(
                {
                    **{f: k[f] for f in ("id", "name", "created", "last_used", "on", "daily")},
                    "today": {
                        "requests": int(today["requests"] * s) if live else 0,
                        "tokens": int((today["tokens_in"] + today["tokens_out"]) * s) if live else 0,
                    },
                    "used": {
                        "requests": int(total["requests"] * s),
                        "in": int(total["tokens_in"] * s),
                        "out": int(total["tokens_out"] * s),
                    },
                }
            )
        return {
            "keys": keys,
            "days": days,
            "address": {"local": "http://127.0.0.1:8090/v1", "tailscale": f"https://{HOST}:8090/v1"},
            "routes": [f"{m} {path}" for m, paths in chatkeys.ROUTES.items() for path in paths],
        }

    def post(self, name: str, b: dict) -> str | dict:
        """Carry out an action on the invented machine: do_<action> below. Most only say that the demo changes nothing."""
        act = getattr(self, "do_" + name.replace("-", "_"), None)
        if name not in REMOVALS:
            return act(b) if act else "This is the demo: nothing was changed."
        before = {k: list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else set(v) for k, v in vars(self).items()
                  if isinstance(v, (list, dict, set)) and k != "undos"}  # fmt: skip
        rows = [(r, dict(r)) for r in self.tool_runs]
        said = act(b) if act else "Removed"
        key = f"undo{len(self.undos) + 1}"
        self.undos[key] = (before, rows)
        return {"message": said, "undo": key}

    def do_undo(self, b: dict) -> str | dict:
        if b.get("id") not in self.undos:
            raise ValueError("this can no longer be undone")
        before, rows = self.undos.pop(b["id"])
        for r, was in rows:
            r.clear()
            r.update(was)
        vars(self).update(before)
        return "It is back"

    def do_mode(self, b: dict) -> str | dict:
        mode = self.chosen = b.get("mode")
        if mode == "chat":
            self.off -= {"chat"}
            self.loaded = self.default_model
        elif mode == "video":
            plan = self.mode_plan()
            self.off -= {"comfyui"}
            if plan["model"] and not plan["unload"] and not b.get("unload"):
                self.say("mode", f"Switched to video mode: {plan['label']} stays loaded, video jobs fit beside it")
                return plan["text"]
            self.loaded = None
        elif mode == "on":
            self.off.clear()
            self.loaded = self.loaded or self.default_model
        elif mode == "off":
            self.off |= {"chat", "comfyui", "speech"}
            self.loaded = None
        else:
            raise ValueError("mode must be chat, video, on or off")
        self.say("mode", f"Switched to {mode} mode")
        return f"Switched to {mode} mode"

    def do_model(self, b: dict) -> str | dict:
        m = self.model(b.get("model"))
        if not m:
            raise ValueError("no such model")
        self.loaded = m["id"] if b.get("action") == "load" else None if self.loaded == m["id"] else self.loaded
        done = "loaded" if b.get("action") == "load" else "unloaded"
        self.say("model", f"Chat model {m['name']} ({m['id']}) {done}")
        return f"{m['name']} {done}"

    def do_service(self, b: dict) -> str | dict:
        svc = str(b.get("name"))
        if svc not in [s[0] for s in SERVICES]:
            raise ValueError("no such service")
        if b.get("action") == "stop":
            self.off.add(svc)
            self.loaded = None if svc == "chat" else self.loaded
        else:
            self.off.discard(svc)
        label = next(s[1] for s in SERVICES if s[0] == svc)
        self.say("service", f"{label} {'stopped' if b.get('action') == 'stop' else 'started'}")
        return f"{label}: {b.get('action')}"

    def do_power(self, b: dict) -> str | dict:
        self.power = b.get("profile") if b.get("profile") in ("performance", "balanced", "power-saver") else self.power
        return f"Power profile: {self.power}"

    def do_settings(self, b: dict) -> str | dict:
        if b.get("default_model") and self.model(b["default_model"]):
            self.default_model = b["default_model"]
        self.recovery = {**self.recovery, **(b.get("recovery") or {})}
        return "Saved"

    def do_notify(self, b: dict) -> str | dict:
        self.notify_on = bool(b.get("enabled", self.notify_on))
        return "Saved"

    def do_create(self, b: dict) -> str | dict:
        tpl = next((i for i, t in enumerate(TEMPLATES) if t[0] == b.get("template")), None)
        if tpl is None:
            raise ValueError("choose a template")
        if "comfyui" in self.off:
            raise ValueError("ComfyUI is not running; start it on the System page or switch to Video mode")
        fit = self.create_fit(b.get("template"))
        if not fit["fits"] and not b.get("force"):
            raise ValueError(fit["text"])
        count = max(1, min(int(b.get("count", 1)), 8))
        with self.lock:
            for _ in range(count):
                start = max(self.now(), self.jobs[-1]["start"] + self.jobs[-1]["secs"]) if self.jobs else self.now()
                self.jobs.append({"id": f"demo{len(self.jobs)}{int(self.now() * 10) % 100000}", "tpl": tpl, "start": start, "secs": 30})
        self.say("action", f"Queued {count} {TEMPLATES[tpl][2]} job{'s' if count > 1 else ''} from template {TEMPLATES[tpl][1]}")
        return f"Queued {count} job{'s' if count > 1 else ''}"

    def do_create_later(self, b: dict) -> str | dict:
        from .studio import due_time  # a pure function: it reads nothing

        tpl = next((t for t in TEMPLATES if t[0] == b.get("template")), None)
        if not tpl:
            raise ValueError("choose a template")
        try:
            due = due_time(str(b.get("at", "")), self.now())
        except (HikmaError, ValueError) as e:
            raise ValueError(str(e)) from e
        self.held.append(
            {
                "id": f"held{len(self.held)}{int(self.now()) % 10000}",
                "title": tpl[1],
                "due": due,
                "added": self.now(),
                "count": max(1, min(int(b.get("count", 1)), 8)),
            }
        )
        return f"It will be queued at {time.strftime('%H:%M', time.localtime(due))}"

    def do_held_cancel(self, b: dict) -> str | dict:
        if not any(h["id"] == b.get("id") for h in self.held):
            raise ValueError("that job is no longer waiting")
        self.held = [h for h in self.held if h["id"] != b.get("id")]
        return "Cancelled"

    def do_model_updates_check(self, b: dict) -> str | dict:
        self.newer_checked = self.now()
        return "Looking for newer models. The list on the Models page fills in when it is done."

    def do_model_picture(self, b: dict) -> str | dict:
        return "Kept"

    def do_chat_key_create(self, b: dict) -> str | dict:
        title = str(b.get("name", "")).strip()[:60]
        if not title or any(k["name"] == title for k in self.chat_keys):
            raise ValueError("give the key a name that no other key has")
        self.chat_keys.append(self.chat_key(title, 0, max(0, int(b.get("daily") or 0)), on=True, hours=None, share=0))
        return {"message": f"Key '{title}' made. Copy it now: it is shown only once.", "key": "hkc_demo-" + "0" * 34}

    def _chat_change(self, b: dict, name: str) -> str | dict:
        key = next((k for k in self.chat_keys if k["id"] == b.get("id")), None)
        if not key:
            raise ValueError("no such key")
        if name == "chat-key-remove":
            self.chat_keys.remove(key)
            return f"Key '{key['name']}' removed"
        if "on" in b:
            key["on"] = bool(b["on"])
        if "daily" in b:
            key["daily"] = max(0, int(b["daily"] or 0))
        return f"Key '{key['name']}' changed"

    def do_chat_key_set(self, b: dict) -> str | dict:
        return self._chat_change(b, "chat-key-set")

    def do_chat_key_remove(self, b: dict) -> str | dict:
        return self._chat_change(b, "chat-key-remove")

    def do_side_by_side(self, b: dict) -> str | dict:
        one, two = str(b.get("a", "")), str(b.get("b", ""))
        if not self.model(one) or not self.model(two) or one == two:
            raise ValueError("choose two different models")
        run = self.beside_run(one, two, self.now(), prompts=self.beside_prompts or None)
        run["blind"] = b.get("blind") is True
        self.beside_runs = [run, *self.beside_runs[:19]]
        return "Started: in the demo the run is finished at once, with made-up answers."

    def do_side_by_side_pick(self, b: dict) -> str | dict:
        run = next((r for r in self.beside_runs if r["id"] == b.get("id")), None)
        if not run or not 0 <= int(b.get("row", -1)) < len(run["rows"]) or b.get("pick") not in ("a", "b", "same", "", None):
            raise ValueError("no such prompt in that run")
        run["rows"][int(b["row"])]["pick"] = b.get("pick") or None
        return "Kept"

    def do_side_by_side_prompts(self, b: dict) -> str | dict:
        self.beside_prompts = [str(p).strip()[:4000] for p in b.get("prompts") or [] if str(p).strip()][:12]
        return "Saved" if self.beside_prompts else "The example prompts are back"

    def do_side_by_side_remove(self, b: dict) -> str | dict:
        self.beside_runs = [r for r in self.beside_runs if r["id"] != b.get("id")]
        return "Removed"

    def do_model_updates_hide(self, b: dict) -> str | dict:
        key = str(b.get("key", ""))
        self.newer_hidden = [k for k in self.newer_hidden if k != key] + ([key] if b.get("on", True) else [])
        return "Hidden" if b.get("on", True) else "Shown again"

    def do_model_updates_set(self, b: dict) -> str | dict:
        self.newer_words = [w for w in re.split(r"[,\s]+", str(b.get("words", ""))) if w][:8]
        return "Saved"

    def do_model_origin(self, b: dict) -> str | dict:
        return "Saved"

    def do_model_note(self, b: dict) -> str | dict:
        if not self.model(b.get("id")):
            raise ValueError("no such model")
        self.notes[b["id"]] = " ".join(str(b.get("note", "")).split())[:200]
        return "Saved"

    def do_gpu_claim(self, b: dict) -> str | dict:
        minutes = float(b.get("minutes") or 30)
        if not 1 <= minutes <= 720:
            raise ValueError("book the GPU for 1 to 720 minutes")
        self.claim = {"id": "demo1", "by": "you", "why": " ".join(str(b.get("why", "")).split())[:120], "since": self.now()}
        self.claim["until"] = self.now() + minutes * 60
        when = time.strftime("%H:%M", time.localtime(self.claim["until"]))
        self.say("action", f"GPU booked by you until {when}")
        return f"The GPU is booked by you until {when}"

    def do_gpu_release(self, b: dict) -> str | dict:
        self.claim = None
        return "The GPU is free to book again"

    def do_live_preview(self, b: dict) -> str | dict:
        self.preview_on = bool(b.get("on"))
        return (
            "Live preview is on for the jobs you queue from now on. Each step takes a little longer."
            if self.preview_on
            else "Live preview is off"
        )

    def do_tool_run(self, b: dict) -> str | dict:
        then = b.get("then")
        steps = [x for x in [b, *(then if isinstance(then, list) else [])][:6] if isinstance(x, dict)]
        tools = [t for x in steps for t in TOOLS if t["name"] == x.get("tool")]
        if len(tools) != len(steps):
            raise ValueError("no such tool")
        tool, wait = tools[0], bool(b.get("queue") or b.get("at"))
        live = [r for r in self.tools()["runs"] if r["status"] in ("running", "queued")]
        if not wait and any(r["tool"] == tool["name"] for r in live if r["status"] == "running"):
            raise ValueError(f"{tool['label']} is already running; wait for it or cancel it")
        start = max([self.now()] + [r["started"] + TOOL_SECS[r["tool"]] / 45 for r in live]) if wait else self.now()
        before = None
        for i, (x, t) in enumerate(zip(steps, tools, strict=True)):
            values, into = x.get("values"), None
            if not isinstance(values, dict):
                values = {}
            if i:
                files = [f["name"] for f in t["fields"] if f["kind"] == "file"]
                into = x.get("into") if x.get("into") in files else files[0] if len(files) == 1 else None
                if not into:
                    raise ValueError(
                        f"{t['label']} takes no file"
                        if not files
                        else f"{t['label']}: say which of its files is the result of the step before"
                    )
            for f in t["fields"]:
                if f["required"] and f["name"] != into and values.get(f["name"]) in (None, ""):
                    raise ValueError(f"{f['label']}: this is needed")
            shown = {
                k: (v.get("name") or v.get("output") or "file")
                if isinstance(v, dict)
                else v
                if v is True
                else ", ".join(map(str, v))[:300]
                if isinstance(v, list)
                else str(v)[:300]
                for k, v in values.items()
                if v not in (None, "", False, [])
            }
            if into:
                shown[into] = "the result of the step before"
            rid = f"run{len(self.tool_runs) + 1}{int(self.now()) % 1000}"
            run = {"id": rid, "tool": t["name"], "start": start, "secs": 20, "shown": shown, "results": ["video/paper_boat_00002_.mp4"]}
            if t["name"] == "film" and values.get("approve") is True:
                run["approve"] = True  # it stops after its pictures and asks
            if before:
                run["after"] = before
            self.tool_runs.insert(0, run)
            before, start = rid, start + 20
        if wait:
            self.say("action", f"{tool['label']} added to the queue")
            return f"{tool['label']} waits in the queue"
        self.say("job", f"{tool['label']} started")
        return f"{tool['label']} started"

    def do_tool_answer(self, b: dict) -> str | dict:
        return self.tool_answer(b)

    def do_prefs(self, b: dict) -> str | dict:
        self.look = {"theme": prefs.clean(b.get("theme")), "at": round(time.time(), 3)}
        return dict(self.look)

    def do_page_error(self, b: dict) -> str | dict:
        self.say("error", f"A part of the page stopped working ({b.get('where')}): {b.get('error')}")
        return "Noted"

    def _tool_change(self, b: dict, name: str) -> str | dict:
        r = next((r for r in self.tool_runs if r["id"] == b.get("id")), None)
        if name == "tool-forget":
            live = {x["id"] for x in self.tools()["runs"] if x["status"] == "running"}
            gone = b.get("ids") or ([b["id"]] if b.get("id") else None)
            self.tool_runs = [x for x in self.tool_runs if x["id"] in live or (gone is not None and x["id"] not in gone)]
            return "Removed from the list"
        if not r:
            raise ValueError("no such run")
        if name == "tool-cancel":
            waited = self.tool_run(r)["status"] == "queued"
            r.update(state="cancelled", at=self.tool_run(r)["progress"] or 0)
            return "Taken off the queue" if waited else f"{self.tool_run(r)['label']} stopped"
        done = r.pop("at", 0)
        r.pop("state", None)
        r.update(
            start=self.now() - 20 * done / 100,
            secs=20,
            resumes=r.get("resumes", 0) + 1,
            results=r.get("results") or ["lighthouse_00001_.png"],
        )
        return f"{self.tool_run(r)['label']} carries on where it stopped"

    def do_tool_cancel(self, b: dict) -> str | dict:
        return self._tool_change(b, "tool-cancel")

    def do_tool_resume(self, b: dict) -> str | dict:
        return self._tool_change(b, "tool-resume")

    def do_tool_forget(self, b: dict) -> str | dict:
        return self._tool_change(b, "tool-forget")

    def _comfy_change(self, b: dict, name: str) -> str | dict:
        with self.lock:
            self.jobs = [] if name == "comfy-clear" else self.jobs[1:]
        return "Cancelled"

    def do_comfy_cancel(self, b: dict) -> str | dict:
        return self._comfy_change(b, "comfy-cancel")

    def do_comfy_clear(self, b: dict) -> str | dict:
        return self._comfy_change(b, "comfy-clear")


def _f(name: str, kind: str, label: str, required: bool = False, hint: str = "", **more) -> dict:
    return {"name": name, "kind": kind, "label": label, "required": required, "hint": hint, **more}


# what an owner might write under [tools.words.<language>]
TOOL_WORDS = {
    "ar": {
        "Idea to film": "من فكرة إلى فيلم",
        "A story, then a picture, narration and a clip with sound for each scene, joined into one video.": "قصة، ثم صورة وتعليق صوتي ومقطع بصوته لكل مشهد، تُجمع في فيديو واحد.",
        "What is the film about?": "عمّ يتحدث الفيلم؟",
        "Scenes": "المشاهد",
        "Shape": "الشكل",
        "wide": "عريض",
        "tall": "طويل",
        "square": "مربع",
        "Scenes flow into each other": "المشاهد متصلة ببعضها",
        "Let me approve the pictures first": "دعني أوافق على الصور أولًا",
        "The film waits for your answer before the slow clips.": "ينتظر الفيلم جوابك قبل المقاطع البطيئة.",
        "Recording to minutes": "من تسجيل إلى محضر",
        "A transcript with who spoke when, then a summary, the decisions and a to-do list.": "نص يبيّن من تكلم ومتى، ثم ملخص والقرارات وقائمة مهام.",
        "Recording": "التسجيل",
        "Language of the minutes": "لغة المحضر",
        "Picture to 3D model": "من صورة إلى مجسّم",
        "Cuts the object out of its background and builds a textured 3D model of it.": "يفصل الجسم عن خلفيته ويبني له مجسّمًا ملوّنًا.",
        "Photo of one object": "صورة لجسم واحد",
        "Quicker, with painted colours": "أسرع، بألوان مرسومة",
        "About three minutes in place of five.": "نحو ثلاث دقائق بدل خمس.",
        "Text to voice": "من نص إلى صوت",
        "Says a text in a voice you choose: a saved one, one you describe, or the voice of a recording.": "يقرأ نصًا بصوت تختاره: صوت محفوظ أو صوت تصفه أو صوت من تسجيل.",
        "What to say": "ما يُقال",
        "A saved voice": "صوت محفوظ",
        "Voice": "الصوت",
        "Saved": "محفوظ",
        "Describe": "بالوصف",
        "Copy a recording": "من تسجيل",
        "Language": "اللغة",
        "Tone": "النبرة",
        "Speed": "السرعة",
        "Reading": "القراءة",
        "Sharpen a video": "تحسين فيديو",
        "Makes a video twice as large with more detail, and twice as smooth.": "يضاعف حجم الفيديو بتفاصيل أكثر ويجعله أنعم بمرتين.",
        "Video": "الفيديو",
        "Do": "المطلوب",
        "both": "كلاهما",
        "larger": "أكبر",
        "smoother": "أنعم",
        "Picture to layers": "من صورة إلى طبقات",
        "Takes a picture apart into its objects, each on a layer of its own with a clear background.": "يفكك الصورة إلى أجسامها، كل جسم في طبقة بخلفية شفافة.",
        "Picture": "الصورة",
        "Layers": "الطبقات",
        "Document to speech": "من مستند إلى صوت",
        "Reads a document aloud: the text is taken from its pages, tidied for speaking and spoken.": "يقرأ المستند بصوت عالٍ: يؤخذ النص من صفحاته ويُهيّأ للقراءة ثم يُقال.",
        "Document": "المستند",
        "Translate into": "الترجمة إلى",
        "Leave empty to read it in its own language.": "اتركه فارغًا ليُقرأ بلغته.",
        "arabic": "العربية",
        "english": "الإنجليزية",
        "french": "الفرنسية",
    },
    "fr": {
        "Idea to film": "De l'idée au film",
        "Recording to minutes": "De l'enregistrement au compte rendu",
        "Picture to 3D model": "De l'image au modèle 3D",
        "Text to voice": "Du texte à la voix",
        "Sharpen a video": "Améliorer une vidéo",
        "Picture to layers": "De l'image aux calques",
        "Document to speech": "Du document à la parole",
    },
    "tr": {
        "Idea to film": "Fikirden filme",
        "Recording to minutes": "Kayıttan tutanağa",
        "Picture to 3D model": "Resimden 3B modele",
        "Text to voice": "Metinden sese",
        "Sharpen a video": "Videoyu keskinleştir",
        "Picture to layers": "Resimden katmanlara",
        "Document to speech": "Belgeden konuşmaya",
    },
    "ur": {
        "Idea to film": "خیال سے فلم",
        "Recording to minutes": "ریکارڈنگ سے روداد",
        "Picture to 3D model": "تصویر سے 3D ماڈل",
        "Text to voice": "متن سے آواز",
        "Sharpen a video": "ویڈیو کو نکھاریں",
        "Picture to layers": "تصویر سے تہیں",
        "Document to speech": "دستاویز سے تقریر",
    },
    "ckb": {
        "Idea to film": "لە بیرۆکەوە بۆ فیلم",
        "Recording to minutes": "لە تۆمارەوە بۆ کۆنووس",
        "Picture to 3D model": "لە وێنەوە بۆ مۆدێلی 3D",
        "Text to voice": "لە دەقەوە بۆ دەنگ",
        "Sharpen a video": "ڤیدیۆ ڕوونتر بکە",
        "Picture to layers": "لە وێنەوە بۆ چین",
        "Document to speech": "لە بەڵگەنامەوە بۆ قسە",
    },
}

TOOLS = [  # what an owner might list in the settings: scripts that chain several models
    {
        "name": "film",
        "label": "Idea to film",
        "detail": "A story, then a picture, narration and a clip with sound for each scene, joined into one video.",
        "icon": "film",
        "gpu": True,
        "resume": True,
        "fields": [
            _f("idea", "text", "What is the film about?", True, long=True, max=4000),
            _f("scenes", "number", "Scenes", min=2, max=12, whole=True, default=5),
            _f("shape", "choice", "Shape", options=["wide", "tall", "square"], default="wide"),
            _f("linked", "check", "Scenes flow into each other"),
            _f("approve", "check", "Let me approve the pictures first", hint="The film waits for your answer before the slow clips."),
        ],
    },
    {
        "name": "minutes",
        "label": "Recording to minutes",
        "detail": "A transcript with who spoke when, then a summary, the decisions and a to-do list.",
        "icon": "mic",
        "gpu": False,
        "resume": True,
        "fields": [
            _f("file", "file", "Recording", True, accept=[".mp3", ".m4a", ".wav", ".mp4"]),
            _f("language", "choice", "Language of the minutes", options=["english", "arabic", "french"]),
        ],
    },
    {
        "name": "model3d",
        "label": "Picture to 3D model",
        "detail": "Cuts the object out of its background and builds a textured 3D model of it.",
        "icon": "box",
        "gpu": True,
        "resume": True,
        "fields": [
            _f("picture", "file", "Photo of one object", True, accept=[".png", ".jpg", ".jpeg", ".webp"]),
            _f("fast", "check", "Quicker, with painted colours", hint="About three minutes in place of five."),
        ],
    },
    {
        "name": "voice",
        "label": "Text to voice",
        "detail": "Says a text in a voice you choose: a saved one, one you describe, or the voice of a recording.",
        "icon": "mic",
        "gpu": True,
        "resume": True,
        "fields": [
            _f("text", "text", "What to say", True, long=True, max=6000, icon="type"),
            _f(
                "speaker",
                "choice",
                "A saved voice",
                alt="Voice",
                alt_as="Saved",
                icon="user",
                other=False,
                options=["Amal", "Idris", "Noor"],
                sounds=["Amal", "Idris", "Noor"],
                notes={
                    "Amal": "a young woman, clear and warm",
                    "Idris": "a man in his forties, deep and calm",
                    "Noor": "copied from a recording",
                },
            )
            | {"from": "voices"},
            _f(
                "voice",
                "text",
                "Describe the voice",
                alt="Voice",
                alt_as="Describe",
                max=300,
                hint="A calm older man, a cheerful young woman.",
            ),
            _f("like", "file", "A recording of the voice", alt="Voice", alt_as="Copy a recording", accept=[".wav", ".mp3", ".m4a"]),
            _f(
                "language",
                "choice",
                "Language",
                icon="languages",
                other=True,
                default="arabic",
                options=["arabic", "english", "french", "turkish", "urdu", "kurdish", "spanish", "german"],
            ),
            _f(
                "tone",
                "tags",
                "Tone",
                icon="smile",
                other=True,
                most=4,
                hint="One feeling, and a speed if you like.",
                options=["warm", "calm", "happy", "serious", "sad", "excited", "whispering", "slower", "faster"],
            ),
            _f("speed", "number", "Speed", min=0.7, max=1.3, step=0.05, whole=False, default=1.0, advanced=True, section="Fine tuning"),
            _f(
                "take",
                "number",
                "Reading",
                min=1,
                max=9,
                step=1,
                whole=True,
                default=1,
                advanced=True,
                hint="Another reading of the same words.",
            ),
            _f("marks", "check", "Add the vowel marks first", hint="For Standard Arabic.", advanced=True),
        ],
    },
    {
        "name": "sharpen",
        "label": "Sharpen a video",
        "detail": "Makes a video twice as large with more detail, and twice as smooth.",
        "icon": "sparkles",
        "gpu": True,
        "resume": True,
        "fields": [
            _f("file", "file", "Video", True, accept=[".mp4", ".mov", ".mkv"]),
            _f("only", "choice", "Do", options=["both", "larger", "smoother"], default="both"),
        ],
    },
    {
        "name": "layers",
        "label": "Picture to layers",
        "detail": "Takes a picture apart into its objects, each on a layer of its own with a clear background.",
        "icon": "layers",
        "gpu": True,
        "resume": False,
        "fields": [
            _f("picture", "file", "Picture", True, accept=[".png", ".jpg", ".jpeg", ".webp"]),
            _f("count", "number", "Layers", min=2, max=8, step=1, default=4),
        ],
    },
    {
        "name": "read",
        "label": "Document to speech",
        "detail": "Reads a document aloud: the text is taken from its pages, tidied for speaking and spoken.",
        "icon": "file-text",
        "gpu": True,
        "resume": True,
        "fields": [
            _f("file", "file", "Document", True, accept=[".pdf", ".docx", ".txt"]),
            _f(
                "translate",
                "choice",
                "Translate into",
                options=["arabic", "english", "french"],
                hint="Leave empty to read it in its own language.",
            ),
        ],
    },
]
BOTH = "A chat request and a ComfyUI job are running at once. They share the GPU, so both are slower."
TOOL_SECS = {
    "film": 2460,
    "minutes": 610,
    "model3d": 330,
    "voice": 45,
    "sharpen": 1500,
    "layers": 95,
    "read": 420,
}  # what a run of each takes on the real machine


def usual(took: float, wh: float, peak: int | None = None, step: float | None = None) -> dict:
    """What "past runs" of something took, as the ledger reports it."""
    return {
        "runs": 3,
        "took": int(took),
        "took_min": int(took * 0.92),
        "took_max": int(took * 1.12),
        "wh": round(wh, 1),
        "step_s": step,
        "peak": peak,
    }


TOOL_STEPS = {
    "film": [
        "Writing the story",
        "Narration",
        "Pictures",
        "Clip 1 of 5",
        "Clip 2 of 5",
        "Clip 3 of 5",
        "Clip 4 of 5",
        "Clip 5 of 5",
        "Putting the film together",
    ],
    "minutes": ["Writing down who said what", "Writing down who said what", "Writing the minutes"],
    "voice": ["Preparing the text", "Speaking", "Checking that every word is heard"],
    "model3d": ["Cutting the object out of its background", "Building the 3D model", "Building the 3D model"],
    "sharpen": ["Making it larger: part 1 of 3", "Making it larger: part 2 of 3", "Making it larger: part 3 of 3", "Making it smoother"],
    "layers": ["Finding the objects", "Cutting each one out"],
    "read": ["Reading the pages", "Tidying the text for speaking", "Speaking"],
}
TOOL_LOG = """Job folder: ~/Pictures/AI/films/20260101-lighthouse
Story: The Keeper's Bottle (5 scenes). You can edit script.json in the job folder and run again.
Unloading the chat model Atlas to make room.
Loading the chat model Atlas again.
The film is 38 seconds long: ~/Pictures/AI/films/20260101-lighthouse/20260101-lighthouse.mp4"""


MODELS_3D = ("3d/vase_00001_.glb", "parts/bracket/bracket.stl", "3d/pomegranate_00002_.spz")


@functools.cache
def model_file(name: str) -> bytes:
    """A small 3D model for the Gallery's viewer: a glazed vase (GLB, coloured at each corner), a shelf bracket (STL)
    or a pomegranate as a cloud of soft points (SPZ)."""
    return _bracket_stl() if name.endswith(".stl") else _pomegranate_spz() if name.endswith(".spz") else _vase_glb()


def _pomegranate_spz() -> bytes:
    """Gaussian splats, version 2 of the format: a header, then one list for each property, inside gzip."""
    light = (0.37, 0.74, 0.56)
    places, alphas, colours, sizes, turns = bytearray(), bytearray(), bytearray(), bytearray(), bytearray()

    def splat(p, n, rgb, wide, thin) -> None:
        for v in p:
            places.extend((round(v * 4096) & 0xFFFFFF).to_bytes(3, "little"))
        alphas.append(235)
        lit = 0.5 + 0.5 * max(0.0, sum(a * b for a, b in zip(n, light, strict=True)))  # splats carry their light with them
        colours.extend(max(0, min(255, round((((c * lit - 0.5) / 0.282095) * 0.15 + 0.5) * 255))) for c in rgb)
        sizes.extend(max(0, min(255, round((math.log(s) + 10) * 16))) for s in (wide, wide, thin))
        q = (-n[1], n[0], 0.0, 1 + n[2]) if n[2] > -0.999 else (1.0, 0.0, 0.0, 0.0)  # turns the flat side to face along n
        length = math.sqrt(sum(v * v for v in q))
        turns.extend(round(v / length * 127.5 + 127.5) for v in q[:3])

    body = 7000
    for i in range(body):  # evenly over a slightly flattened ball
        y = 1 - 2 * (i + 0.5) / body
        r, ang = math.sqrt(1 - y * y), i * 2.399963
        n = (r * math.cos(ang), y, r * math.sin(ang))
        speck = 0.5 + 0.5 * math.sin(i * 12.9898) * math.sin(ang * 7 + y * 9)
        splat((0.42 * n[0], 0.39 * n[1] - 0.04, 0.42 * n[2]), n, (0.74 + 0.1 * speck, 0.1 + 0.07 * speck, 0.13), 0.013, 0.004)
    for i in range(900):  # the crown: six points standing on top
        t, ang = (i % 15) / 14, 2 * math.pi * (i // 15) / 60
        out = 0.06 + 0.05 * t * (0.55 + 0.45 * math.cos(ang * 6))
        splat(
            (out * math.cos(ang), 0.33 + 0.13 * t, out * math.sin(ang)),
            (math.cos(ang), 0.2, math.sin(ang)),
            (0.6, 0.27, 0.14),
            0.008,
            0.003,
        )
    count = body + 900
    raw = struct.pack("<IIIBBBB", 0x5053474E, 2, count, 0, 12, 0, 0) + bytes(places + alphas + colours + sizes + turns)
    return gzip.compress(raw, 6, mtime=0)


def _vase_glb() -> bytes:
    rings, around = 56, 72
    pos, col, idx = [], [], []
    for r in range(rings + 1):
        t = r / rings  # foot to lip
        radius = 0.14 + 0.28 * math.exp(-(((t - 0.36) / 0.24) ** 2)) + 0.07 * (max(0.0, t - 0.82) / 0.18) ** 1.5  # belly, neck, flared lip
        band = 0.5 + 0.5 * math.sin(t * 34)  # a faint ripple in the glaze
        shade = [0.02 + 0.1 * t, 0.2 + 0.25 * t, 0.26 + 0.2 * t] if t < 0.86 else [0.55, 0.42, 0.24]
        for a in range(around):
            ang = 2 * math.pi * a / around
            pos += [radius * math.cos(ang), t * 1.25, radius * math.sin(ang)]
            col += [c * (0.9 + 0.1 * band) for c in shade]
    for r in range(rings):
        for a in range(around):
            p, q = r * around + a, r * around + (a + 1) % around
            idx += [p, p + around, q, q, p + around, q + around]
    foot = len(pos) // 3  # the closed foot, so it does not look hollow from below
    pos += [0.0, 0.0, 0.0]
    col += [0.02, 0.2, 0.26]
    for a in range(around):
        idx += [foot, a, (a + 1) % around]
    count = len(pos) // 3
    blob = struct.pack(f"<{len(pos)}f", *pos) + struct.pack(f"<{len(col)}f", *col) + struct.pack(f"<{len(idx)}H", *idx)
    lo, hi = ([min(pos[k::3]) for k in range(3)], [max(pos[k::3]) for k in range(3)])
    doc = {
        "asset": {"version": "2.0", "generator": "Hikma demo"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "vase", "translation": [0, -0.6, 0]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "COLOR_0": 1}, "indices": 2, "material": 0}]}],
        "materials": [
            {"pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0, "roughnessFactor": 0.6}, "doubleSided": True}
        ],
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": count * 12, "target": 34962},
            {"buffer": 0, "byteOffset": count * 12, "byteLength": count * 12, "target": 34962},
            {"buffer": 0, "byteOffset": count * 24, "byteLength": len(idx) * 2, "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": count, "type": "VEC3", "min": lo, "max": hi},
            {"bufferView": 1, "componentType": 5126, "count": count, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5123, "count": len(idx), "type": "SCALAR"},
        ],
    }
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    blob += b"\0" * (-len(blob) % 4)
    return (
        struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(blob))
        + struct.pack("<I4s", len(text), b"JSON")
        + text
        + struct.pack("<I4s", len(blob), b"BIN\0")
        + blob
    )


def _bracket_stl() -> bytes:
    """An L-shaped shelf bracket, 60 x 40 x 50 mm and 5 mm thick: one closed solid, as a part to print has to be."""
    profile = [(0, 0), (40, 0), (40, 5), (5, 5), (5, 50), (0, 50)]  # the L, seen from its end (y, z), going round to the left
    near, far = [(0, y, z) for y, z in profile], [(60, y, z) for y, z in profile]
    tris = []
    for i in range(1, len(profile) - 1):  # the two ends, each a fan from the outer corner
        tris += [(far[0], far[i], far[i + 1]), (near[0], near[i + 1], near[i])]
    for i in range(len(profile)):  # the six sides between them
        j = (i + 1) % len(profile)
        tris += [(near[i], near[j], far[j]), (near[i], far[j], far[i])]
    out = b"Hikma demo: a shelf bracket".ljust(80, b" ") + struct.pack("<I", len(tris))
    for t in tris:
        out += struct.pack("<12fH", 0, 0, 0, *t[0], *t[1], *t[2], 0)  # the viewer works the facing of each triangle out itself
    return out


def voice_sample() -> bytes:
    """What a saved voice sounds like in the demo: two soft notes, made here (no recording of anyone)."""
    rate, out = 16000, bytearray()
    for i in range(int(rate * 0.7)):
        t = i / rate
        note = 330 if t < 0.35 else 440
        fade = min(1.0, t * 30, (0.7 - t) * 12, abs(t - 0.35) * 40 + 0.15)
        out += struct.pack("<h", int(9000 * fade * math.sin(2 * math.pi * note * t)))
    head = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(out), b"WAVE", b"fmt ", 16, 1, 1, rate, rate * 2, 2, 16, b"data", len(out))
    return head + bytes(out)


def picture(name: str, small: bool) -> bytes:
    """A placeholder for an output file: two colours picked from its name, and the name."""
    n = sum(name.encode())
    a, b = SWATCH[n % len(SWATCH)], SWATCH[(n // 7 + 2) % len(SWATCH)]
    w, h = (864, 480) if name.endswith(".mp4") else (1024, 1024)
    label = html.escape(name.split("/")[-1].split("_0")[0].replace("_", " ")[:60])
    size = 34 if small else 30
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient></defs>'
        f'<rect width="{w}" height="{h}" fill="#17181b"/><rect width="{w}" height="{h}" fill="url(#g)" opacity=".55"/>'
        f'<circle cx="{w * 0.72:.0f}" cy="{h * 0.3:.0f}" r="{h * 0.16:.0f}" fill="#fff" opacity=".18"/>'
        f'<path d="M0 {h} L{w * 0.3:.0f} {h * 0.55:.0f} L{w * 0.55:.0f} {h * 0.8:.0f} L{w * 0.75:.0f} {h * 0.6:.0f} L{w} {h * 0.85:.0f} L{w} {h} Z" fill="#000" opacity=".28"/>'
        f'<text x="{w / 2:.0f}" y="{h * 0.94:.0f}" text-anchor="middle" font-family="sans-serif" font-size="{size}" fill="#fff" opacity=".85">{label} · demo</text></svg>'
    ).encode()


class DemoHandler(Handler):
    """The same pages and static files as the real handler; every /api answer comes from the World."""

    world: World

    def identity(self) -> dict | None:
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost") or self.client_address[0] != "127.0.0.1":
            return None  # the demo is for the computer it runs on
        return {"role": "admin", "who": "demo"}

    def source(self) -> str:
        return "dashboard (this computer)"

    def log_message(self, format, *args) -> None:
        pass

    def get(self) -> Any:
        if not self.allowed():
            return self.send(403, problems.plain("forbidden", "forbidden: open the demo from the computer it runs on"))
        parsed = urllib.parse.urlsplit(self.path)
        path, params = parsed.path, dict(urllib.parse.parse_qsl(parsed.query))
        if path in ("/", "/index.html"):
            return self.start_page("index.html", self.world.look)
        if path == "/guide.html":
            return self.start_page("guide.html", self.world.look)
        if path.startswith("/docs/") and path.endswith(".md"):
            return self.guide(path)
        if path == "/manifest.webmanifest":
            return self.send(200, json.dumps(MANIFEST).encode(), "application/manifest+json")
        if path == "/icon.svg":
            return self.send(200, (STATIC / "icon.svg").read_bytes(), "image/svg+xml")
        if path.startswith("/static/"):
            return self.send_static(path.removeprefix("/static/"))
        try:
            accepts.check_query(path, params)
        except HikmaError as e:
            return self.send(400, problems.answer(e))
        if path == "/api/output" and params.get("f") in MODELS_3D:
            kind = {"stl": "model/stl", "glb": "model/gltf-binary"}.get(params["f"].rsplit(".", 1)[-1], "application/octet-stream")
            return self.send(200, model_file(params["f"]), kind)
        if path == "/api/tool-sound":
            return self.send(200, voice_sample(), "audio/wav")
        if path in ("/api/thumb", "/api/output"):
            return self.send(200, picture(params.get("f", "demo"), path == "/api/thumb"), "image/svg+xml")
        try:
            body = self.world.get(path, params)
        except ValueError as e:
            return self.send(400, problems.answer(e))
        return self.send(404, problems.plain("unknown", "not in the demo")) if body is None else self.send(200, body)

    def post(self) -> None:
        if not self.allowed():
            return self.send(403, problems.plain("forbidden", "forbidden"))
        if "1" not in (self.headers.get("X-Hikma"), self.headers.get("X-AICTL")) or not self.demo_origin():
            return self.send(403, problems.plain("forbidden", "missing header X-Hikma: 1"))
        name = self.path.split("?")[0].removeprefix("/api/")
        n = int(self.headers.get("Content-Length") or 0)
        if name == "tool-upload":  # the file is not read: the demo keeps nothing
            params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            return self.send(200, {"ok": True, "upload": "0" * 12, "name": params.get("name", "file")[:120], "size": n})
        try:
            body = json.loads(self.rfile.read(min(n, 400_000)) or b"{}")
        except ValueError:
            return self.send(400, problems.plain("bad_request", "bad request"))
        if name == "chat-stream":
            return self.stream()
        try:
            body = body if isinstance(body, dict) else {}
            accepts.check_body(name, body)
            said = self.world.post(name, body)
            return self.send(200, {"ok": True, **said} if isinstance(said, dict) else {"ok": True, "message": said})
        except (HikmaError, ValueError, TypeError) as e:
            return self.send(400, problems.answer(e))

    def demo_origin(self) -> bool:
        site, origin = self.headers.get("Sec-Fetch-Site"), self.headers.get("Origin")
        if site and site not in ("same-origin", "none"):
            return False
        return not origin or urllib.parse.urlsplit(origin).hostname in ("127.0.0.1", "localhost")

    def stream(self) -> None:
        """A canned reply, sent the way the chat server streams one."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        words = REPLY.split(" ")
        try:
            for i, w in enumerate(words):
                chunk = {"choices": [{"delta": {"content": w + (" " if i < len(words) - 1 else "")}}]}
                self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
                self.wfile.flush()
                time.sleep(0.03)
            end = {
                "choices": [{"delta": {}, "finish_reason": "stop"}],
                "timings": {"predicted_per_second": 52.4, "prompt_per_second": 900.0, "predicted_n": len(words)},
            }
            self.wfile.write(b"data: " + json.dumps(end).encode() + b"\n\ndata: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True


def serve(port: int = 8099) -> None:
    DemoHandler.world = World()
    srv = ThreadingHTTPServer(("127.0.0.1", port), DemoHandler)
    srv.daemon_threads = True
    print(f"Hikma demo on http://127.0.0.1:{port}  (made-up data; nothing on this computer is read or changed)", flush=True)
    srv.serve_forever()
