"""Keys for the chat API: one for each person or app, with its own count of what it used.

The chat server itself (llama.cpp, on its own port) asks nobody who they are. This is a door in front of it, on the
dashboard's own port: ``/v1/...`` here takes ``Authorization: Bearer hkc_…``, checks the key and passes the request
on to the configured chat server, and nowhere else.

- A key is random, shown once when it is made, and kept only as a SHA-256 hash. Keys are compared in constant time
  and never written to a log, an event or an answer.
- Only the paths in ROUTES are passed on, so a key cannot load or unload a model or reach the chat server's other
  pages. A request for a model that is not loaded is refused: asking for another model must not swap out the one
  people are using, past the memory check.
- Each key has a count for each day (requests, tokens read and written) and may have a daily limit of tokens. The
  limit is checked before a request starts, so the last request of the day can go over it.
- A key can be switched off and on again without making a new one.

The dashboard's own tokens (access.py) do not open this door, and a chat key opens nothing else.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
import urllib.parse
from http.client import HTTPConnection
from pathlib import Path

from . import access, events, llm, store, tailscale
from .config import DASH_PORT, DATA, LLAMA
from .util import HikmaError

ROUTES = {
    "GET": ("/v1/models",),
    "POST": ("/v1/chat/completions", "/v1/completions", "/v1/embeddings", "/v1/responses", "/v1/messages"),
}
BODY_MOST = 32_000_000  # a chat may carry pictures
KEEP_DAYS = 100
KEYS_MOST = 100
_lock = threading.Lock()


def _file() -> Path:
    return DATA / "chat-keys.json"


def _usage_file() -> Path:
    return DATA / "chat-key-usage.json"


def _keys() -> list[dict]:
    return store.read_json(_file(), [], backup=False)


def _usage() -> dict[str, dict]:
    """{day: {key id: [requests, tokens read, tokens written]}}"""
    return store.read_json(_usage_file(), {}, backup=True)


def _save(file, data) -> None:
    store.write_json(file, data, backup=file == _usage_file())  # an old list could bring back a removed key


def _day(t: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t))


# ---------- the keys ----------


def _limit(value) -> int:
    """Tokens a day; 0 is no limit."""
    try:
        n = int(value or 0)
    except (TypeError, ValueError, OverflowError):
        raise HikmaError("the daily limit is a number of tokens (0 for no limit)") from None
    if not 0 <= n <= 10**12:
        raise HikmaError("the daily limit is a number of tokens (0 for no limit)")
    return n


def key_create(body: dict, source: str = "hikma") -> dict:
    name = str(body.get("name", "")).strip()
    if not re.fullmatch(r"[\w .@-]{1,60}", name):
        raise HikmaError("give the key a name (letters, digits, spaces, . _ - @)")
    daily = _limit(body.get("daily"))
    key = "hkc_" + secrets.token_urlsafe(32)
    with _lock:
        items = _keys()
        if any(k["name"] == name for k in items):
            raise HikmaError("a key with that name already exists")
        if len(items) >= KEYS_MOST:
            raise HikmaError(f"there are {KEYS_MOST} keys already; remove one first")
        items.append(
            {
                "id": secrets.token_hex(4),
                "name": name,
                **access.hashed(key),
                "on": True,
                "daily": daily,
                "created": time.time(),
                "last_used": None,
            }
        )
        _save(_file(), items)
    events.log_event("action", f"Made the chat API key '{name}'" + (f" ({daily:,} tokens a day)" if daily else ""), source)
    return {"message": f"Key '{name}' made. Copy it now: it is shown only once.", "key": key}


def _change(body: dict, fn) -> tuple:
    with _lock:
        items = _keys()
        k = next((x for x in items if x["id"] == body.get("id")), None)
        if not k:
            raise HikmaError("no such key")
        out = fn(items, k)
        _save(_file(), items)
    return k, out


def key_set(body: dict, source: str = "hikma") -> str:
    """Switch a key off or on, or change its daily limit."""
    if "on" not in body and "daily" not in body:
        raise HikmaError("say what to change: on, or daily")
    daily = _limit(body["daily"]) if "daily" in body else None

    def change(_items, k) -> list:
        said = []
        if "on" in body and bool(body["on"]) != k.get("on", True):
            k["on"] = bool(body["on"])
            said.append("switched on" if k["on"] else "switched off")
        if daily is not None and daily != k.get("daily", 0):
            k["daily"] = daily
            said.append(f"limited to {daily:,} tokens a day" if daily else "has no daily limit now")
        return said

    k, said = _change(body, change)
    if not said:
        return f"Key '{k['name']}' is as it was"
    events.log_event("action", f"Chat API key '{k['name']}' " + " and ".join(said), source)
    return f"Key '{k['name']}' " + " and ".join(said)


def key_remove(body: dict, source: str = "hikma") -> str:
    k, _ = _change(body, lambda items, k: items.remove(k))
    with _lock:  # its count goes with it
        use = _usage()
        if any(day.pop(k["id"], None) for day in use.values()):
            _save(_usage_file(), use)
    events.log_event("action", f"Removed the chat API key '{k['name']}'", source)
    return f"Key '{k['name']}' removed"


def find(header: str | None) -> dict | None:
    """The key a 'Bearer hkc_…' header names, or None. Every stored key is compared, each in constant time."""
    if not header or not header.startswith("Bearer "):
        return None
    key, found = header[7:].strip(), None
    with _lock:
        for k in _keys():
            if access.is_token(k, key):
                found = k
    return found


# ---------- what each key used ----------


def count(key_id: str, tokens_in: int, tokens_out: int, t: float | None = None) -> None:
    """One more request for a key today, with the tokens it read and wrote."""
    now = t or time.time()
    with _lock:
        use = _usage()
        row = use.setdefault(_day(now), {}).setdefault(key_id, [0, 0, 0])
        row[0] += 1
        row[1] += max(0, int(tokens_in))
        row[2] += max(0, int(tokens_out))
        for day in sorted(use)[:-KEEP_DAYS]:
            del use[day]
        _save(_usage_file(), use)
        items = _keys()
        k = next((x for x in items if x["id"] == key_id), None)
        if k and (not k.get("last_used") or now - k["last_used"] > 60):
            k["last_used"] = now
            _save(_file(), items)


def used_today(key_id: str, t: float | None = None) -> int:
    with _lock:
        row = _usage().get(_day(t), {}).get(key_id)
    return (row[1] + row[2]) if row else 0


def view(p: dict | None = None) -> dict:
    """The keys without their hashes, with what each used today and in the last days, for the Access and Stats pages."""
    try:
        days = max(1, min(KEEP_DAYS, int((p or {}).get("days") or 30)))
    except ValueError:
        days = 30
    now = time.time()
    wanted = {_day(now - 86400 * i) for i in range(days)}
    with _lock:
        items, use = _keys(), _usage()
    keys = []
    for k in items:
        rows = [use[d][k["id"]] for d in use if d in wanted and k["id"] in use[d]]
        today = use.get(_day(now), {}).get(k["id"]) or [0, 0, 0]
        keys.append(
            {
                **{f: k.get(f) for f in ("id", "name", "created", "last_used")},
                "on": k.get("on", True),
                "daily": k.get("daily", 0),
                "today": {"requests": today[0], "tokens": today[1] + today[2]},
                "used": {"requests": sum(r[0] for r in rows), "in": sum(r[1] for r in rows), "out": sum(r[2] for r in rows)},
            }
        )
    dns = tailscale.tailscale_info().get("dns")
    shared = next((s for s in (tailscale.shares() if dns else []) if s["name"] == "dashboard" and s["on"]), None)
    return {
        "keys": keys,
        "days": days,
        "address": {
            "local": f"http://127.0.0.1:{DASH_PORT}/v1",
            "tailscale": f"{shared['url']}/v1" if shared and shared.get("url") else None,
        },
        "routes": [f"{m} {path}" for m, paths in ROUTES.items() for path in paths],
    }


def report() -> list[str]:
    """The keys in words, for the command line."""
    v = view()
    out = [f"Address for apps: {v['address']['tailscale'] or v['address']['local']}"]
    if v["address"]["tailscale"]:
        out.append(f"On this machine:  {v['address']['local']}")
    if not v["keys"]:
        return [*out, 'No keys yet. Make one with: hikma chat-key new "<name>" [--daily <tokens>]']
    for k in v["keys"]:
        limit = f"of {k['daily']:,} tokens today" if k["daily"] else "tokens today, no limit"
        used = k["used"]
        out.append(f"{'on ' if k['on'] else 'OFF'}  {k['name']:<24} {k['today']['tokens']:,} {limit}")
        out.append(f"     {v['days']} days: {used['requests']:,} requests, {used['out']:,} tokens written, {used['in']:,} read")
    return out


# ---------- the door ----------


def _refuse(h, code: int, kind: str, message: str) -> None:
    """An answer in the shape OpenAI clients show to their user."""
    return h.send(code, {"error": {"message": message, "type": kind, "code": kind}})


def _tokens(d, seen: list) -> None:
    """Take the token counts out of an answer or a piece of one, whichever API it speaks. The largest seen stand."""
    if not isinstance(d, dict):
        return
    for u in (
        d.get("usage"),
        (d.get("message") or {}).get("usage") if isinstance(d.get("message"), dict) else None,
        (d.get("response") or {}).get("usage") if isinstance(d.get("response"), dict) else None,
    ):
        if isinstance(u, dict):
            for i, names in enumerate((("prompt_tokens", "input_tokens"), ("completion_tokens", "output_tokens"))):
                for n in names:
                    if isinstance(u.get(n), int) and not isinstance(u.get(n), bool):
                        seen[i] = max(seen[i], u[n])
    t = d.get("timings")  # llama.cpp's own count, when it sends no usage
    if isinstance(t, dict):
        for i, n in enumerate(("prompt_n", "predicted_n")):
            if isinstance(t.get(n), int) and not isinstance(t.get(n), bool):
                seen[i] = max(seen[i], t[n])


class _Refused(Exception):
    """An answer of the door itself: status, code, and words for the person who reads the log of their app."""


def _body(h) -> dict:
    """The request's JSON object."""
    try:
        n = int(h.headers.get("Content-Length") or "")
    except ValueError:
        raise _Refused(411, "length_required", "Send the request with a Content-Length.") from None
    if n < 0:  # would be read without an end
        raise _Refused(400, "invalid_request_error", "The Content-Length is not a size.")
    if n > BODY_MOST:
        raise _Refused(413, "request_too_large", f"The request is larger than {BODY_MOST // 1_000_000} MB.")
    try:
        body = json.loads(h.rfile.read(n) or b"{}")
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise _Refused(400, "invalid_request_error", "The request is not a JSON object.")
    return body


def _choose_model(body: dict) -> None:
    """Only a model that is loaded answers: a request must not make the server load another."""
    ms = llm.models()
    if not ms:
        raise _Refused(503, "server_not_running", "The chat server is not running.")
    loaded = [m["id"] for m in ms if m["status"] in ("loaded", "sleeping")]
    want = body.get("model")
    if not loaded:
        raise _Refused(503, "no_model_loaded", "No chat model is loaded on this server now.")
    if want in (None, ""):
        body["model"] = loaded[0]
    elif want not in loaded:
        said = f"The model '{str(want)[:80]}' is not loaded on this server. Loaded now: {', '.join(loaded)}."
        raise _Refused(404, "model_not_found", said)


def _ask_for_counts(body: dict, path: str) -> bool:
    """The counts come in a last piece of a stream, which has to be asked for. Returns whether to keep that piece
    from the client, because it did not ask for it."""
    if body.get("stream") is not True or path not in ("/v1/chat/completions", "/v1/completions"):
        return False
    asked = body.get("stream_options")
    opts = asked if isinstance(asked, dict) else {}
    body["stream_options"] = {**opts, "include_usage": True}
    return not opts.get("include_usage")


def _pass_stream(h, r, hide_usage: bool, seen: list[int]) -> None:
    """Hand a stream on, event by event, and count its tokens."""
    h.send_response(r.status)
    h.send_header("Content-Type", "text/event-stream")
    h.send_header("X-Accel-Buffering", "no")
    h.headers_common()
    h.end_headers()  # no length is known, so the end of the stream is the end of the connection
    event: list[bytes] = []
    while True:
        line = r.readline()
        if line.strip():
            event.append(line)
            continue
        usage_only = False  # an event is complete at a blank line, or where the stream ends
        for part in event:
            if part.startswith(b"data:") and part[5:].strip() != b"[DONE]":
                try:
                    d = json.loads(part[5:])
                except ValueError:
                    continue
                _tokens(d, seen)
                usage_only = isinstance(d, dict) and d.get("choices") == [] and isinstance(d.get("usage"), dict)
        if event and not (hide_usage and usage_only):
            h.wfile.write(b"".join(event) + b"\n")
            h.wfile.flush()
        event = []
        if not line:
            break


def _enter(h, path: str | None) -> dict:
    """The key a request comes with, when it may be used now for this path."""
    key = find(h.headers.get("Authorization"))
    if not key:
        wait = access.wrong(h.headers.get("X-Forwarded-For") or h.client_address[0], "chat key") if h.headers.get("Authorization") else 0
        if wait:
            raise _Refused(429, "rate_limit_exceeded", f"Too many wrong keys. Wait {wait} seconds.")
        said = "This server's chat API needs a key: send it as Authorization: Bearer <key>. The owner makes keys on the dashboard."
        raise _Refused(401, "invalid_api_key", said)
    h.chat_key = key["name"]  # for the service's log line
    if not key.get("on", True):
        raise _Refused(403, "key_switched_off", f"The key '{key['name']}' is switched off. Ask the owner to switch it on.")
    if path is None:
        raise _Refused(404, "not_found", "This address passes on only: " + ", ".join(f"{m} {p}" for m, ps in ROUTES.items() for p in ps))
    limit = key.get("daily", 0)
    if limit and used_today(key["id"]) >= limit:
        said = f"The key '{key['name']}' has used its {limit:,} tokens for today. It counts again from midnight."
        raise _Refused(429, "rate_limit_exceeded", said)
    return key


def door(h, method: str) -> None:
    """Answer a request for /v1/… on the dashboard's port. h is the request handler."""
    asked = urllib.parse.urlsplit(h.path).path
    path = next((p for p in ROUTES.get(method, ()) if p == asked), None)  # our own text goes on to the chat server, never the caller's
    data, hide_usage = None, False
    try:
        key = _enter(h, path)
        if method == "POST":
            body = _body(h)
            _choose_model(body)
            hide_usage = _ask_for_counts(body, path or "")
            data = json.dumps(body).encode()
    except _Refused as e:
        return _refuse(h, *e.args)
    u = urllib.parse.urlsplit(LLAMA)
    conn = HTTPConnection(u.hostname or "127.0.0.1", u.port or 80, timeout=600)
    seen, passed = [0, 0], False
    try:
        try:
            conn.request(method, path or "", data, {"Content-Type": "application/json"} if data is not None else {})
            r = conn.getresponse()
        except OSError:
            return _refuse(h, 502, "server_not_running", "The chat server does not answer.")
        passed = True
        kind = r.getheader("Content-Type") or "application/json"
        if "text/event-stream" not in kind:
            raw = r.read()
            try:
                _tokens(json.loads(raw), seen)
            except ValueError:
                pass
            passed = False
            count(key["id"], seen[0], seen[1])  # before the answer: who asks again at once meets the limit
            return h.send(r.status, raw, kind.split(";")[0].strip())
        _pass_stream(h, r, hide_usage, seen)
    except (BrokenPipeError, ConnectionResetError):
        pass  # the client left: closing our side makes the chat server stop writing
    finally:
        conn.close()
        if passed:
            count(key["id"], seen[0], seen[1])
    h.close_connection = True


ACTIONS = {
    "chat-key-create": lambda b, src: key_create(b, src),
    "chat-key-set": lambda b, src: key_set(b, src),
    "chat-key-remove": lambda b, src: key_remove(b, src),
}
GET = {"/api/chat-keys": lambda p: view(p)}
