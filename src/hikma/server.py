"""The web dashboard: a small HTTP server (stdlib only) with access control, static files and the API."""

import functools
import gzip
import hashlib
import json
import re
import secrets
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import (
    __version__,
    accepts,
    access,
    actions,
    admin,
    blackbox,
    booking,
    chatkeys,
    events,
    health,
    layout,
    levels,
    life,
    llm,
    log,
    metrics,
    ops,
    prefs,
    preview,
    problems,
    recovery,
    services,
    status,
    store,
    studio,
    tailscale,
    tools,
    undo,
    ups,
)
from .config import CONFIG_NOTES, DASH_PORT, DATA, HERE, HSTS, OUTPUTS, TAILSCALE
from .util import HikmaError, file_in

MANIFEST = {
    "name": "Hikma",
    "short_name": "Hikma",
    "description": "Control room for your home AI server",
    "start_url": "/",
    "display": "standalone",
    "background_color": "#111214",
    "theme_color": "#111214",
    "icons": [
        {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
        {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"},
    ],
    "shortcuts": [
        {"name": "Chat", "url": "/#chat"},
        {"name": "Create", "url": "/#create"},
        {"name": "Health", "url": "/#health"},
    ],
}


STATIC = HERE / "static"
DOCS = HERE.parent.parent / "docs"  # repository checkout: src/hikma -> docs


STATIC_TYPES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png"}


CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; connect-src 'self'; font-src 'self'; "
    "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


# What is not a page loads nothing and runs nothing, should a browser open it by itself. (A browser that shows a picture
# or a video by itself builds a page around it with styles of its own; an SVG has them too.)
CSP_JSON = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
CSP_DATA = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; media-src 'self'; frame-ancestors 'none'"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
}

FORBIDDEN = "forbidden: open this dashboard from this machine or one of your own Tailscale devices"
ASK_OWNER = "Ask the owner of this server for another role."

SQUEEZE_FROM = 1024  # bytes; below this the gzip header costs more than it saves
SQUEEZED = ("text/", "application/json", "application/manifest+json", "image/svg+xml")


@functools.lru_cache(maxsize=256)
def _static(path: str, mtime: int, size: int) -> tuple[bytes, bytes | None, str]:
    """A file of the interface, its compressed form (None: not worth it) and a mark that changes with its content."""
    data = (STATIC / path).read_bytes()
    text = STATIC_TYPES[path[path.rfind(".") :]].startswith(("text/", "image/svg"))
    return data, gzip.compress(data, 9, mtime=0) if text and size > SQUEEZE_FROM else None, hashlib.sha256(data).hexdigest()[:20]


def as_file(name: str) -> str:
    """The header that has a browser save an answer under this name, whatever letters it has (RFC 6266)."""
    plain = re.sub(r"[^\w.\- ()]", "_", name, flags=re.ASCII)
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{urllib.parse.quote(name, safe='')}"


class Handler(BaseHTTPRequestHandler):
    wait = 0  # seconds, for who sent many wrong tokens
    answered = False  # whether the first line of the answer has left: after that an error can only be logged
    ident: dict  # who asks and their role (identity()), set before anything is answered
    server_version = "hikma"
    protocol_version = "HTTP/1.1"

    def parse_request(self) -> bool:
        """One request per connection. A request whose body is not read (a refused POST, a GET with a body, an
        unknown method) would otherwise leave that body on the connection, where it is parsed as the next request:
        one without the proxy's identity headers, so it would count as a local, trusted request."""
        self.number = secrets.token_hex(4)  # of this request: in the log, and in the header X-Request-Id
        log.request.set(self.number)
        ok = super().parse_request()
        self.close_connection = True
        return ok

    def end_headers(self) -> None:
        old = accepts.DEPRECATED.get(self.path.split("?")[0])
        if old:  # RFC 9745: since when, and what to use in its place
            self.send_header("Deprecation", f"@{old[0]}")
            self.send_header("Link", f'<{old[1]}>; rel="successor-version"')
        self.send_header("X-Request-Id", self.number)
        self.send_header("Connection", "close")  # tells the client, and sets close_connection for this response
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        if HSTS and self.headers.get("X-Forwarded-Proto") == "https":
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.answered = True
        super().end_headers()

    def log_message(self, format, *args) -> None:
        code = str(int(args[1])) if len(args) > 1 and str(args[1]).isdigit() else ""
        if self.command == "POST" or code in ("401", "403", "429"):  # every change, and everyone who was turned away
            who = getattr(self, "chat_key", None)  # a request through the /v1 door: the key's name, never the key
            ident = getattr(self, "ident", None) or {}
            by = f"key '{who}'" if who else ident.get("who") or "nobody we know"
            log.info("http", f"{self.command} {urllib.parse.urlsplit(self.path).path}", by=by, status=code or format % args)

    def send_error(self, code, message=None, explain=None) -> None:
        """What the standard library refuses by itself (a method that is not offered, a request it cannot read)."""
        self.send(code, problems.plain("bad_request", message or self.responses.get(code, ("error",))[0]))

    def headers_common(self) -> None:
        """For an answer that is a person's own data: kept nowhere, and inert if a browser opens it by itself."""
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP_DATA)

    def wants_gzip(self) -> bool:
        return bool(re.search(r"\bgzip\b(?!\s*;\s*q=0(?:\.0*)?\s*(?:,|$))", self.headers.get("Accept-Encoding") or ""))

    def send(self, code, body, ctype="application/json") -> None:
        data = body if isinstance(body, bytes) else (json.dumps(body) if ctype.endswith("json") else body).encode()
        # An answer to a POST is never compressed: it can hold a new key, and the size of a compressed secret says
        # something about it to whoever can choose what stands beside it.
        may = self.command != "POST" and len(data) > SQUEEZE_FROM and ctype.startswith(SQUEEZED)
        squeeze = may and self.wants_gzip()
        if squeeze:
            data = gzip.compress(data, 5, mtime=0)
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
        self.send_header("Content-Length", str(len(data)))
        if squeeze:
            self.send_header("Content-Encoding", "gzip")
        if may:
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP if ctype == "text/html" else CSP_JSON if ctype == "application/json" else CSP_DATA)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def failed(self, e: Exception) -> None:
        """Something in Hikma itself went wrong. The person gets a sentence, the log gets the rest."""
        if isinstance(e, (BrokenPipeError, ConnectionResetError)):
            return  # the other side went away: a closed tab, a video that was scrubbed
        where = traceback.extract_tb(e.__traceback__)[-1]
        log.error("server", f"{self.command} {self.path.split('?')[0]} failed", e, trace=True)
        if not self.answered:
            what = f"{type(e).__name__} in {where.name}"
            said = f"Hikma hit an error of its own ({what}). The log has the details under {self.number}."
            hint = "Try again. If it goes on, report it with these words."
            self.send(500, problems.plain("internal", said, hint, page="logs", request=self.number))

    def source(self) -> str:
        ident = getattr(self, "ident", None) or {}
        if ident.get("token"):
            return f"api ({ident['who']})"
        ip = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip() or None
        who = ident.get("who")
        device = tailscale.device_name(ip)
        client = self.headers.get("X-Hikma-Client") or ""
        if not ip and re.fullmatch(r"[\w .-]{1,40}", client):  # a program on this machine that says what it is, such as `hikma mcp`
            return f"{client} ({device})"
        return f"dashboard ({device}{', ' + who if who and who not in ('this machine', device) else ''})"

    def known_host(self) -> bool:
        """Is the request addressed to this machine by a name of its own? (Blocks DNS rebinding.)"""
        return self.own_name((self.headers.get("Host") or "").split(":")[0])

    @staticmethod
    def own_name(host: str | None) -> bool:
        # no name is never ours: without Tailscale its name is None too, and "Origin: null" would match it
        return bool(host) and host in ("127.0.0.1", "localhost", tailscale.tailscale_info().get("dns"))

    def chat_door(self, method: str) -> bool:
        """/v1/… is the chat API behind a key: judged by that key alone, whoever asks and from wherever."""
        if not self.path.startswith("/v1/"):
            return False
        if not self.known_host():
            self.send(403, {"error": {"message": "forbidden", "type": "forbidden", "code": "forbidden"}})
        else:
            chatkeys.door(self, method)
        return True

    def identity(self) -> dict | None:
        """Who is asking and their role, or None to refuse. Blocks DNS rebinding first (Host allowlist).
        See access.py for the roles and how they are assigned."""
        if not self.known_host():
            return None
        auth = self.headers.get("Authorization")
        if auth:
            # a request that presents a token is judged by that token alone: a wrong one is refused, never
            # quietly treated as a local or Tailscale request
            tok = access.token_identity(auth)
            if not tok:
                self.wait = access.wrong(self.headers.get("X-Forwarded-For") or self.client_address[0])
            return {**tok, "token": True} if tok else None
        login = self.headers.get("Tailscale-User-Login")
        if login is not None:
            role = access.user_role(login, tailscale.tailscale_info().get("owner"))
            return {"role": role, "who": login} if role else None
        # No identity header: only direct local requests (a proxied request always carries X-Forwarded-For)
        if self.headers.get("X-Forwarded-For") is None and self.client_address[0] == "127.0.0.1":
            return {"role": access.ACCESS_LOCAL, "who": "this machine"}
        return None

    def stranger(self) -> None:
        """The answer to somebody who may not come in."""
        if self.wait:
            what = "requests" if self.ident else "wrong tokens"
            self.send(429, problems.plain("wait", f"too many {what}; wait {self.wait} seconds"))
        else:
            self.send(403, problems.plain("forbidden", FORBIDDEN))

    def allowed(self) -> bool:
        self.ident = self.identity() or {}
        if self.ident:
            self.wait = access.too_many(self.source(), "POST" if self.command == "POST" else "GET")
        return bool(self.ident)

    def same_origin(self) -> bool:
        """Browsers send Origin and Sec-Fetch-Site on POST; refuse anything that comes from another site.
        (Command-line clients send neither and are already limited by allowed().)"""
        site = self.headers.get("Sec-Fetch-Site")
        if site and site not in ("same-origin", "none"):
            return False
        origin = self.headers.get("Origin")
        if origin:
            return self.own_name(urllib.parse.urlsplit(origin).hostname)
        return True

    def send_file(self, path) -> None:
        """Serve an output file with Range support so videos can be played and scrubbed."""
        size = path.stat().st_size
        ctype = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
            ".mp4": "video/mp4",
            ".webm": "video/webm",
            ".mov": "video/quicktime",
            ".glb": "model/gltf-binary",
            ".stl": "model/stl",
            ".wav": "audio/wav",
            ".mp3": "audio/mpeg",
            ".flac": "audio/flac",
        }.get(path.suffix.lower(), "application/octet-stream")
        start, end = 0, size - 1
        rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                start = int(rng.group(1))
                end = int(rng.group(2)) if rng.group(2) else size - 1
            else:
                start = max(0, size - int(rng.group(2)))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "private, max-age=300")
        self.send_header("Content-Security-Policy", CSP_DATA)
        if path.suffix.lower() in (".glb", ".stl", ".spz"):
            self.send_header("Content-Disposition", as_file(path.name))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def has_copy(self, etag: str) -> bool:
        """Whether the browser says that it already holds this very content."""
        known = {t.strip().removeprefix("W/") for t in (self.headers.get("If-None-Match") or "").split(",")}
        return etag in known or "*" in known

    def send_static(self, name) -> None:
        f = file_in(STATIC, name)
        if not f or f.suffix not in STATIC_TYPES:
            return self.send(404, problems.plain("gone", "not found"))
        st = f.stat()
        data, small, mark = _static(f.relative_to(STATIC.resolve()).as_posix(), st.st_mtime_ns, st.st_size)
        body, squeeze = (small, True) if small is not None and self.wants_gzip() else (data, False)
        etag = f'"{mark}{"-gz" if squeeze else ""}"'
        same = self.has_copy(etag)
        self.send_response(304 if same else 200)
        if not same:
            self.send_header("Content-Type", STATIC_TYPES[f.suffix] + ("; charset=utf-8" if f.suffix in (".js", ".css") else ""))
            self.send_header("Content-Length", str(len(body)))
            if squeeze:
                self.send_header("Content-Encoding", "gzip")
        self.send_header("ETag", etag)
        if small is not None:
            self.send_header("Vary", "Accept-Encoding")
        # our own code changes with every update, so a browser asks each time whether its copy is still right; fonts
        # and third-party libraries are not asked about for a day
        long = name.startswith(("vendor/", "fonts/"))
        self.send_header("Cache-Control", "private, max-age=86400" if long else "no-cache")
        self.send_header("Content-Security-Policy", CSP_DATA)
        self.end_headers()
        if not same:
            self.wfile.write(body)

    def start_page(self, name, look) -> None:
        self.send(200, prefs.into_page((STATIC / name).read_bytes(), look), "text/html")

    def guide(self, path) -> None:
        """A guide of the repository's docs/ folder as plain text (source installs); guide.html draws it."""
        f = file_in(DOCS, path.removeprefix("/docs/"))
        if f:
            return self.send(200, f.read_text(), "text/plain")
        return self.send(404, problems.plain("gone", "not found"))

    def do_GET(self) -> None:
        began = time.monotonic()
        try:
            self.get()
            if getattr(self, "ident", None):
                levels.took(self.path.split("?")[0], time.monotonic() - began)
        except Exception as e:  # noqa: BLE001 - the last line of defence: without it the browser gets an empty answer and no reason
            self.failed(e)

    def do_POST(self) -> None:
        try:
            self.post()
        except Exception as e:  # noqa: BLE001 - as above
            self.failed(e)

    def get(self) -> None:
        if self.path in ("/livez", "/readyz"):  # for monitors: no login, and nothing but this word
            well = self.path == "/livez" or life.is_ready()
            return self.send(200 if well else 503, "ok" if well else "starting", "text/plain")
        if self.chat_door("GET"):
            return
        if not self.allowed():
            if TAILSCALE and not tailscale.tailscale_info().get("dns"):
                return self.send(503, problems.plain("starting", "Tailscale is still starting; reload in a few seconds"))
            return self.stranger()
        if self.wait:
            return self.stranger()
        parsed = urllib.parse.urlsplit(self.path)
        pairs = urllib.parse.parse_qsl(parsed.query)
        path, params = parsed.path, dict(pairs)
        ops.seen(self.source(), path)
        need = access.route_role(path)
        if not access.allows(self.ident["role"], need):
            said = f"this needs the {need} role; you have {self.ident['role']}"
            return self.send(403, problems.plain("role", said, ASK_OWNER))
        try:
            if len(pairs) > len(params):
                raise HikmaError("a parameter is there twice; send each one once", code="bad_request")
            accepts.check_query(path, params)
            if path in OWN_ROUTES:
                return OWN_ROUTES[path](self, params)
            if path in actions.GET_ROUTES:
                return self.send(200, actions.GET_ROUTES[path](params))
            if path.startswith("/static/"):
                return self.send_static(path.removeprefix("/static/"))
            if path.startswith("/docs/") and path.endswith(".md"):
                return self.guide(path)
            return self.send(404, problems.plain("unknown", "not found", "GET /api/help lists every route."))
        except HikmaError as e:
            return self.send(400, problems.answer(e))
        except ValueError as e:  # a parameter that is not what the route expects, such as n=many
            if self.answered:
                raise
            return self.send(400, problems.plain("bad_request", f"bad request: {e}"))

    def body(self, most: int) -> dict:
        """The JSON object of a request; ValueError when it is not one, or longer than `most` bytes."""
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0:  # would be read without an end
            raise ValueError("the Content-Length is not a size")
        if n > most:  # not read: what is left on the line would be taken for the next request
            self.close_connection = True
            raise ValueError(f"the request is too long: at most {most:,} bytes")
        body = json.loads(self.rfile.read(n) or b"{}")
        if not isinstance(body, dict):
            raise ValueError("the request is not a JSON object")
        return body

    def own_request(self) -> bool:
        """Browsers send cookies and Tailscale identity on their own, so a browser request must prove it comes from
        this dashboard: a custom header (forces a CORS preflight, never approved) and a same-origin request.
        A bearer token is never sent automatically, so token requests skip both checks."""
        if self.ident.get("token"):
            return True
        if "1" not in (self.headers.get("X-Hikma"), self.headers.get("X-AICTL")):
            self.send(403, problems.plain("forbidden", "missing header X-Hikma: 1"))
            return False
        if not self.same_origin():
            self.send(403, problems.plain("forbidden", "cross-site request refused"))
            return False
        return True

    def post_chat(self) -> None:
        try:
            body = self.body(16_000_000)  # a chat may carry a few pictures
            accepts.check_body("chat-stream", body)
        except HikmaError as e:
            return self.send(400, problems.answer(e))
        except ValueError as e:
            return self.send(400, problems.plain("bad_request", f"bad request: {e}"))
        return studio.stream_chat(self, body)

    def post_upload(self) -> None:
        """The file itself is the body: it is far too large to pass as JSON."""
        try:
            params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            n = int(self.headers.get("Content-Length") or 0)
            return self.send(200, {"ok": True, **tools.upload(self.rfile, n, params.get("name", ""), self.source())})
        except HikmaError as e:
            return self.send(400, problems.answer(e))
        except (ValueError, OSError) as e:
            return self.send(400, problems.plain("bad_request", f"bad request: {e}"))

    def act(self, name: str) -> None:
        """Carry out one action and say what came of it."""
        body = self.body(LONG_BODIES.get(name, 10_000))
        accepts.check_body(name, body)
        if body.get("force") and not access.allows(self.ident["role"], "admin"):
            # "force" skips a memory check that keeps the computer from freezing
            return self.send(403, problems.plain("role", "only an admin can do this past the memory check", ASK_OWNER))
        if name == "prefs":  # about the person who asks, whom an action does not know
            return self.send(200, {"ok": True, **prefs.save(self.ident, body)})
        with booking.allowing(body), undo.asking() as way_back:
            msg = actions.ACTIONS[name](body, self.source())
        status._status_cache["t"] = 0
        said = msg if isinstance(msg, dict) else {"message": msg}
        back = way_back()
        return self.send(200, {"ok": True, **said, **({"undo": back} if back else {})})

    def post(self) -> None:
        if self.chat_door("POST"):
            return
        if not self.allowed():
            return self.stranger()
        if self.wait:
            return self.stranger()
        if not self.own_request():
            return
        name = self.path.split("?")[0].removeprefix("/api/")
        need = "operator" if name == "chat-stream" else access.action_role(name)
        if not access.allows(self.ident["role"], need):
            said = f"your role ({self.ident['role']}) can't do this; it needs {need}"
            return self.send(403, problems.plain("role", said, ASK_OWNER))
        if name == "chat-stream":
            return self.post_chat()
        if name == "tool-upload":
            return self.post_upload()
        if name != "prefs" and name not in actions.ACTIONS:
            return self.send(404, problems.plain("unknown", "unknown action", "GET /api/help lists every action."))
        try:
            return self.act(name)
        except (booking.Booked, booking.InUse) as e:  # not an error: a question the page puts to the person
            return self.send(400, problems.answer(e, **{"booked" if isinstance(e, booking.Booked) else "in_use": True}))
        except HikmaError as e:
            events.log_event("error", str(e), self.source())
            return self.send(400, problems.answer(e))
        except (KeyError, ValueError, TypeError, OverflowError) as e:  # Overflow: "Infinity" where a whole number belongs
            what = f"missing: {e.args[0]}" if isinstance(e, KeyError) and e.args else str(e)
            return self.send(400, problems.plain("bad_request", f"bad request: {what}"))


# ---------- answers that need the request itself: who asks, or a file to stream ----------


def _get_status(h: Handler, p: dict) -> None:
    # theme_at: when this person's theme was last saved, so that their other devices follow a change
    me = {"role": h.ident["role"], "who": h.ident["who"], "theme_at": prefs.read(h.ident)["at"]}
    return h.send(200, {**access.redact(status.cached_status(), h.ident["role"]), "me": me})


def _get_history(h: Handler, p: dict) -> None:
    names = ["t", "gpu_mem_gib", "gpu_busy", "gpu_temp", "gpu_power", "ram_gib", "cpu_temp"]
    return h.send(200, {"fields": names, "data": status.history(p.get("range", 3600))})


def _get_logs(h: Handler, p: dict) -> None:
    return h.send(200, {"name": p.get("name"), "text": services.logs(p.get("name", ""), int(p.get("n", 150)))})


def _get_output(h: Handler, p: dict) -> None:
    f = file_in(OUTPUTS, p.get("f", ""))
    if not f:
        return h.send(404, problems.plain("gone", "not found"))
    return h.send_file(f)


def _get_backup(h: Handler, p: dict) -> None:
    saved = health.backup_file(p["name"]) if p.get("name") else None
    if p.get("name") and not saved:
        return h.send(404, problems.plain("gone", "no such backup"))
    data = saved.read_bytes() if saved else json.dumps(health.backup(), indent=1).encode()
    h.send_response(200)
    h.send_header("Content-Type", "application/json")
    h.send_header("Content-Disposition", f'attachment; filename="ai-server-backup-{time.strftime("%Y%m%d-%H%M")}.json"')
    h.send_header("Content-Length", str(len(data)))
    h.headers_common()
    h.end_headers()
    h.wfile.write(data)


OWN_ROUTES: dict = {
    "/": lambda h, p: h.start_page("index.html", prefs.read(h.ident)),
    "/index.html": lambda h, p: h.start_page("index.html", prefs.read(h.ident)),
    "/guide.html": lambda h, p: h.start_page("guide.html", prefs.read(h.ident)),
    "/manifest.webmanifest": lambda h, p: h.send(200, json.dumps(MANIFEST).encode(), "application/manifest+json"),
    "/icon.svg": lambda h, p: h.send(200, (STATIC / "icon.svg").read_bytes(), "image/svg+xml"),
    "/metrics": lambda h, p: h.send(200, metrics.render(status.cached_status()), "text/plain; version=0.0.4"),
    "/api/status": _get_status,
    "/api/prefs": lambda h, p: h.send(200, prefs.read(h.ident)),
    "/api/history": _get_history,
    "/api/logs": _get_logs,
    "/api/events": lambda h, p: h.send(200, events.events(int(p.get("n", 100)))),
    "/api/output": _get_output,
    "/api/tool-sound": lambda h, p: h.send_file(tools.list_sound(p.get("list", ""), p.get("value", ""))),  # a saved voice, say
    "/api/fit": lambda h, p: h.send(200, llm.fit_report()),
    "/api/help": lambda h, p: h.send(200, actions.API_HELP),
    "/api/thumb": lambda h, p: studio.thumb(h, p.get("f", "")),
    "/api/backup": _get_backup,
}
# how long a request may be, in bytes; 10,000 for the actions that are not named here
LONG_BODIES = {
    **dict.fromkeys(("create", "create-later", "model-picture", "job-fit", "preset-set", "tool-run", "side-by-side"), 400_000),
    **dict.fromkeys(("tool-save", "tool-answer", "side-by-side-prompts", "page-error", "download", "chat-files-delete"), 100_000),
    **dict.fromkeys(("comfy-model-delete", "output-delete", "task-clear", "tool-forget"), 100_000),
    "restore": 2_000_000,
    "comfy-upload": 36_000_000,
}


def serve(port: int = DASH_PORT) -> None:
    # background work runs only inside the dashboard service, never in a CLI call
    store.private_folder(DATA)
    for n in CONFIG_NOTES:
        log.warning("settings", f"{n['key']} {n['text']}. {n['fix']}")
    layout.upgrade(DATA)  # before anything reads a file of the version before
    recovery.start()  # it sets aside what the previous run left, before anything overwrites it
    booking.start()
    levels.began(time.time() - blackbox.uptime())
    ops.start_scheduler()
    studio.start()
    admin.start()
    blackbox.start()
    ups.start()
    tools.start()
    preview.start()
    store.sweep(DATA)
    events.trim_events()
    threading.Thread(target=tailscale.tailscale_info, daemon=True).start()  # it can take seconds while the network comes up
    threading.Thread(target=status.sampler, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    log.info("server", f"Hikma dashboard on http://127.0.0.1:{port}", version=__version__)
    life.run(srv, lambda: status.LATEST is not None, [status.save_history, health.save, studio.save_usage, levels.save])
