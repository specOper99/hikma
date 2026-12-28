"""`hikma mcp`: the dashboard as a set of tools for an AI session (Model Context Protocol, over stdin and stdout).

An assistant that works on this machine can then see what is running, book the GPU before heavy work, wait for it
to be free, start a tool or switch modes, without composing shell commands. This program holds no state of the
server and does nothing by itself: every tool is one request to the running dashboard, which applies the same
checks as for anybody else (the booking, memory, a model that is answering). The tools that change something say
so, and none of them passes "anyway" unless the session asks for it.

    HIKMA_URL     the dashboard to talk to (default: the one on this machine)
    HIKMA_TOKEN   an API token from the Logins page, for a dashboard on another machine
    HIKMA_MCP_NAME  the name this session's actions and bookings appear under (default "AI session" and four letters)
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from . import __version__
from .config import DASH_PORT

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")  # protocol versions this speaks, newest first
LONGEST = 24_000  # characters of one answer: an assistant reads all of it
_me: dict = {"claim": None, "tag": os.urandom(2).hex()}  # the tag tells two sessions without a name apart


def name() -> str:
    return re.sub(r"[^A-Za-z0-9 ._-]", "", os.environ.get("HIKMA_MCP_NAME", ""))[:40].strip() or f"AI session {_me['tag']}"


def call(path: str, body: dict | None = None, timeout: float = 60) -> dict:
    """One request to the dashboard. GET without a body, POST with one. Always returns a dict."""
    base = os.environ.get("HIKMA_URL", f"http://127.0.0.1:{DASH_PORT}").rstrip("/")
    headers = {"X-Hikma": "1", "X-Hikma-Client": name()}
    if os.environ.get("HIKMA_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["HIKMA_TOKEN"]
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/{path}", data=data, headers=headers), timeout=timeout) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read() or b"{}")
        except ValueError:
            d = {}
        d = {"ok": False, "error": f"the dashboard answered {e.code}", **(d if isinstance(d, dict) else {})}
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"the dashboard is not reachable at {base} ({e})"}
    return d if isinstance(d, dict) else {"value": d}


def keep(d: dict, *keys: str) -> dict:
    return {k: d[k] for k in keys if k in d}


# ---------- what each tool does ----------


def t_status(a: dict) -> dict:
    s = call("status")
    if s.get("ok") is False:
        return s
    m = s.get("machine") or {}
    out = keep(s, "mode", "gpu", "alerts", "chat_jobs", "tools", "power_risk")
    out["services"] = [keep(v, "name", "state", "sub") for v in s.get("services") or []]
    out["chat_models"] = [keep(x, "id", "name", "status", "ctx", "speed") for x in s.get("models") or [] if x.get("status") != "unloaded"]
    out["comfy"] = keep(s.get("comfy") or {}, "up", "running", "pending", "model", "progress", "elapsed", "quiet")
    ram = m.get("ram") or {}
    out["memory_gib"] = {k: round(ram[k] / 2**30, 1) for k in ("total", "used") if ram.get(k) is not None}
    return out


def t_now(a: dict) -> dict:
    d = call("now")
    d.pop("recent", None)
    return d


def t_models(a: dict) -> dict:
    return {"fit": call("fit"), "library": call("library")}


def t_tools(a: dict) -> dict:
    d = call("tools")
    if d.get("ok") is False:
        return d
    runs = [
        keep(r, "id", "tool", "label", "status", "progress", "text", "started", "ended", "detail", "results", "after", "at")
        for r in d.get("runs", [])
    ]
    return {"tools": d.get("tools"), "runs": runs[: int(a.get("runs", 10))], "problems": d.get("problems")}


def t_wait(a: dict, sleep=time.sleep) -> dict:
    """Return once the GPU is free for this session, or say what still holds it."""
    end = time.time() + min(float(a.get("minutes", 2)), 10) * 60
    while True:
        g = call("gpu")
        if g.get("ok") is False:
            return g
        c = g.get("claim")
        other = c if c and c.get("id") != _me["claim"] else None
        if not other and not g.get("using"):
            return {"free": True, "booked_by_you": bool(c)}
        if time.time() >= end:
            return {
                "free": False,
                "booked_by": other.get("by") if other else None,
                "until": other.get("until") if other else None,
                "using": g.get("using"),
            }
        sleep(10)


def act(path: str, body: dict, a: dict) -> dict:
    """An action. The booking this session made goes with it; "anyway" only when the session asked for it."""
    if _me["claim"]:
        body["claim"] = _me["claim"]
    if a.get("over") is True:
        body["over"] = True
    d = call(path, body)
    if d.get("booked") or d.get("in_use"):
        d["what_to_do"] = "Wait (the gpu_wait tool), or ask the user whether to do it anyway; only then repeat with over: true."
    return d


def t_claim(a: dict) -> dict:
    d = act("gpu-claim", {"minutes": a.get("minutes", 30), "why": str(a.get("why", "")), "as": name()}, a)
    if d.get("ok") and d.get("id"):
        _me["claim"] = d["id"]
        d["note"] = "Release it with gpu_release as soon as the work is done."
    return d


def t_release(a: dict) -> dict:
    d = act("gpu-release", {"id": _me["claim"], "as": name()}, a)
    if d.get("ok"):
        _me["claim"] = None
    return d


OVER = {
    "type": "boolean",
    "description": "Do it although the GPU is booked by someone else or the chat model is answering. Only after the user said so.",
}
RO, CHANGES, STOPS = (
    {"readOnlyHint": True},
    {"readOnlyHint": False, "destructiveHint": False},
    {"readOnlyHint": False, "destructiveHint": True},
)


def tool(fn, description: str, props: dict | None = None, required: tuple = (), hints: dict = RO) -> dict:
    schema = {"type": "object", "properties": props or {}, "required": list(required), "additionalProperties": False}
    return {"fn": fn, "description": description, "inputSchema": schema, "annotations": {**hints, "openWorldHint": False}}


TOOLS: dict[str, dict] = {
    "status": tool(
        t_status, "The server at a glance: mode, services, loaded chat model, ComfyUI's job, memory, alerts, who has booked the GPU."
    ),
    "now": tool(t_now, "Everything that is running, with its progress, memory, energy so far, expected end, and what slows it down."),
    "gpu": tool(lambda a: call("gpu"), "Who has booked the GPU, what uses it now, and how long ago the chat model last answered."),
    "gpu_wait": tool(
        t_wait,
        "Wait until nobody else has the GPU booked and nothing uses it. Returns free: true, or what still holds it after the wait.",
        {"minutes": {"type": "number", "description": "How long to wait, up to 10 (default 2). Call again to wait longer."}},
    ),
    "gpu_claim": tool(
        t_claim,
        "Book the GPU before heavy work (tests, benchmarks, generation outside Hikma). While it is booked, Hikma starts no tool, job, "
        "mode change or model load for anybody else. Check gpu or gpu_wait first; release it when done.",
        {
            "minutes": {"type": "number", "description": "1 to 720"},
            "why": {"type": "string", "description": "Shown to the people who use the server"},
            "over": OVER,
        },
        ("minutes", "why"),
        CHANGES,
    ),
    "gpu_release": tool(t_release, "End this session's booking of the GPU.", {"over": OVER}, hints=CHANGES),
    "models": tool(t_models, "Chat models: what each needs in memory and whether it fits now, notes, last use and speed."),
    "model_updates": tool(
        lambda a: keep(call("model-updates"), "checked", "running", "findings", "left_out", "notes", "new", "words", "ok", "error"),
        "The last check for newer models: files replaced in their repository, newer versions from the same publisher, versions the "
        "owner asked to look for, and a shortlist of other new models. It suggests; downloading is the owner's decision.",
    ),
    "model_updates_check": tool(
        lambda a: act("model-updates-check", keep(a, "cards", "names"), a),
        "Start a check for newer models on Hugging Face (a minute or two, in the background; read the result with model_updates).",
        {
            "cards": {"type": "boolean", "description": "Have the loaded chat model read each new model's page. Uses the GPU: ask first."},
            "names": {"type": "boolean", "description": "Also search for files with no known source. Sends their file names: ask first."},
        },
        hints=CHANGES,
    ),
    "side_by_side": tool(
        lambda a: (lambda d: {**keep(d, "prompts", "own", "running", "ok", "error"), "runs": (d.get("runs") or [])[:5]})(
            call("side-by-side")
        ),
        "Side-by-side runs: the same prompts answered by two chat models, with each answer, its speed and which one the owner "
        "preferred. The last five runs.",
    ),
    "side_by_side_run": tool(
        lambda a: act("side-by-side", keep(a, "a", "b", "blind", "max_tokens", "thinking", "prompts"), a),
        "Have two chat models answer the same prompts, one after the other (minutes of GPU; each model is loaded in turn and the "
        "one that was loaded is put back). Ask the user first. Read the result with side_by_side.",
        {
            "a": {"type": "string", "description": "Model id of the model the owner has."},
            "b": {"type": "string", "description": "Model id of the model to try beside it."},
            "blind": {"type": "boolean", "description": "The page hides which model wrote which answer until the owner picks."},
            "max_tokens": {"type": "integer", "description": "Length limit of each answer (64 to 4096, default 700)."},
            "thinking": {"type": "boolean", "description": "Let the models think before answering."},
            "prompts": {"type": "array", "items": {"type": "string"}, "description": "Ask these instead of the owner's saved prompts."},
            "over": OVER,
        },
        ("a", "b"),
        CHANGES,
    ),
    "ledger": tool(
        lambda a: call(f"ledger?n={int(a.get('n', 20))}"),
        "Finished jobs and tool runs with the time, peak memory and energy of each: to estimate how long something takes.",
        {"n": {"type": "integer", "description": "How many, newest first (default 20)"}},
    ),
    "events": tool(
        lambda a: {"events": call(f"events?n={min(int(a.get('n', 40)), 200)}")},
        "The activity log: who changed what, jobs started and finished, alerts.",
        {"n": {"type": "integer", "description": "How many, newest first (default 40, at most 200)"}},
    ),
    "checks": tool(lambda a: call("checks"), "Health checks of the server, each with how to fix it."),
    "tools": tool(
        t_tools,
        "The owner's tools (sequences such as idea to film, dubbing, minutes) with their forms, and the latest runs.",
        {"runs": {"type": "integer", "description": "How many runs to list (default 10)"}},
    ),
    "tool_log": tool(
        lambda a: call("tool-log?id=" + str(a.get("id", ""))), "What a tool run printed.", {"id": {"type": "string"}}, ("id",)
    ),
    "tool_run": tool(
        lambda a: act("tool-run", keep(a, "tool", "values", "queue", "at", "then"), a),
        "Start one of the owner's tools, or add it to the queue. Tools use the GPU for minutes to hours: ask the user before starting one.",
        {
            "tool": {"type": "string", "description": "Its name, from the tools tool"},
            "values": {
                "type": "object",
                "description": 'The form\'s fields by name. A file is {"output": "<path in the outputs folder>"}.',
            },
            "queue": {"type": "boolean", "description": "Wait until the tool and the GPU are free instead of starting now"},
            "at": {"type": "string", "description": "HH:MM: wait, and not before this time"},
            "then": {
                "type": "array",
                "items": {"type": "object"},
                "description": "Tools that follow, each on what the one before made: {tool, values, into}",
            },
            "over": OVER,
        },
        ("tool",),
        CHANGES,
    ),
    "tool_cancel": tool(
        lambda a: act("tool-cancel", {"id": str(a.get("id", ""))}, a),
        "Stop a running tool, or take a waiting one off the queue. Never stop a run this session did not start unless the user asks.",
        {"id": {"type": "string"}},
        ("id",),
        STOPS,
    ),
    "tool_answer": tool(
        lambda a: act("tool-answer", keep(a, "id", "ask", "choice", "marks"), a),
        "Answer the question a running tool asks before it goes on (the tools tool shows it as the run's ask: its id, items "
        "and choices). The question is meant for the person: show it to the user and answer only as they say.",
        {
            "id": {"type": "string", "description": "The run"},
            "ask": {"type": "string", "description": "The question's id"},
            "choice": {"type": "string", "description": "The id of one of its choices"},
            "marks": {
                "type": "object",
                "description": 'For a choice that works on marked items: {"<item id>": {"text": "<changed text, where allowed>"}}',
            },
        },
        ("id", "ask", "choice"),
        CHANGES,
    ),
    "mode": tool(
        lambda a: act("mode", {"mode": a.get("mode"), **({"unload": True} if a.get("unload") else {})}, a),
        "Switch the server: chat (chat model loaded, ComfyUI's memory freed), video (ComfyUI ready; the chat model is unloaded "
        "only when the largest video job measured here would not fit beside it, or with unload), on, off. "
        "It can unload a model other people are using: check status first, and ask the user when unsure.",
        {
            "mode": {"type": "string", "enum": ["chat", "video", "on", "off"]},
            "unload": {"type": "boolean", "description": "video only: unload the chat model even when video jobs fit beside it"},
            "over": OVER,
        },
        ("mode",),
        STOPS,
    ),
    "model": tool(
        lambda a: act("model", {"model": a.get("model"), "action": a.get("action")}, a),
        "Load or unload a chat model (one is loaded at a time, so a load unloads the other). Refused when it would not fit in memory.",
        {"model": {"type": "string"}, "action": {"type": "string", "enum": ["load", "unload"]}, "over": OVER},
        ("model", "action"),
        STOPS,
    ),
}


# ---------- the protocol ----------


def answer(msg: dict) -> dict | None:
    """The reply to one JSON-RPC message, or None for a notification."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None or not isinstance(method, str):
        return None  # a notification (such as notifications/initialized), or a reply to something we never asked
    ok = lambda result: {"jsonrpc": "2.0", "id": mid, "result": result}
    if method == "initialize":
        asked = params.get("protocolVersion")
        info = {"name": "hikma", "title": "Hikma", "version": __version__}
        how = "Tools for the AI server this session runs on. Before heavy GPU work: gpu_wait, then gpu_claim, and gpu_release when done."
        return ok(
            {
                "protocolVersion": asked if asked in VERSIONS else VERSIONS[0],
                "capabilities": {"tools": {}},
                "serverInfo": info,
                "instructions": how,
            }
        )
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": [{"name": k, **{x: t[x] for x in ("description", "inputSchema", "annotations")}} for k, t in TOOLS.items()]})
    if method == "tools/call":
        t = TOOLS.get(params.get("name", ""))
        if not t:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool: {params.get('name')}"}}
        args = params.get("arguments") or {}
        try:
            d = t["fn"](args if isinstance(args, dict) else {})
        except Exception as e:  # noqa: BLE001 - a tool must answer, whatever went wrong
            d = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        text = json.dumps(d, ensure_ascii=False, indent=1)
        if len(text) > LONGEST:
            text = text[:LONGEST] + "\n… (cut: ask for less)"
        return ok({"content": [{"type": "text", "text": text}], "isError": isinstance(d, dict) and d.get("ok") is False})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method: {method}"}}


def serve(stdin=None, stdout=None) -> int:
    """One JSON message a line, in and out. Ends when the session closes its end."""
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}}
        else:
            reply = (
                answer(msg)
                if isinstance(msg, dict)
                else {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "one message a line"}}
            )
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0
