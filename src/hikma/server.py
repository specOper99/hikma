"""The web dashboard: a small HTTP server (stdlib only) with access control, static files and the API."""

import functools
import gzip
import hashlib
import json
import re
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import (
    access,
    actions,
    admin,
    blackbox,
    booking,
    chatkeys,
    events,
    health,
    llm,
    metrics,
    ops,
    prefs,
    preview,
    recovery,
    services,
    status,
    store,
    studio,
    tailscale,
    tools,
    ups,
)
from .config import DASH_PORT, DATA, HERE, OUTPUTS, TAILSCALE
from .util import HikmaError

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
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


# What is not a page loads nothing and runs nothing, should a browser open it by itself
CSP_DATA = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; media-src 'self'; frame-ancestors 'none'"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
}

SQUEEZE_FROM = 1024  # bytes; below this the gzip header costs more than it saves
SQUEEZED = ("text/", "application/json", "application/manifest+json", "image/svg+xml")


@functools.lru_cache(maxsize=256)
def _static(path: str, mtime: int, size: int) -> tuple[bytes, bytes | None, str]:
    """A file of the interface, its compressed form (None: not worth it) and a mark that changes with its content."""
    data = (STATIC / path).read_bytes()
    text = STATIC_TYPES[path[path.rfind(".") :]].startswith(("text/", "image/svg"))
    return data, gzip.compress(data, 9, mtime=0) if text and size > SQUEEZE_FROM else None, hashlib.sha256(data).hexdigest()[:20]


class Handler(BaseHTTPRequestHandler):
    answered = False  # whether the first line of the answer has left: after that an error can only be logged
    ident: dict = {}  # who asks and their role (identity()), set before anything is answered
    server_version = "hikma"
    protocol_version = "HTTP/1.1"

    def parse_request(self):
        """One request per connection. A request whose body is not read (a refused POST, a GET with a body, an
        unknown method) would otherwise leave that body on the connection, where it is parsed as the next request:
        one without the proxy's identity headers, so it would count as a local, trusted request."""
        ok = super().parse_request()
        self.close_connection = True
        return ok

    def end_headers(self):
        self.send_header("Connection", "close")  # tells the client, and sets close_connection for this response
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.answered = True
        super().end_headers()

    def log_message(self, fmt, *args):
        if self.command == "POST":
            who = getattr(self, "chat_key", None)  # a request through the /v1 door: the key's name, never the key
            sys.stderr.write("{} {}\n".format(f"key '{who}'" if who else self.headers.get("Tailscale-User-Login", "local"), fmt % args))

    def send_error(self, code, message=None, explain=None):
        """What the standard library refuses by itself (a method that is not offered, a request it cannot read)."""
        self.send(code, {"error": message or self.responses.get(code, ("error",))[0]})

    def headers_common(self):
        """For an answer that is a person's own data: kept nowhere, and inert if a browser opens it by itself."""
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP_DATA)

    def wants_gzip(self) -> bool:
        return bool(re.search(r"\bgzip\b(?!\s*;\s*q=0(?:\.0*)?\s*(?:,|$))", self.headers.get("Accept-Encoding") or ""))

    def send(self, code, body, ctype="application/json"):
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
        self.send_header("Content-Security-Policy", CSP if ctype == "text/html" else CSP_DATA)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def failed(self, e: Exception) -> None:
        """Something in Hikma itself went wrong. The person gets a sentence, the log gets the rest."""
        if isinstance(e, (BrokenPipeError, ConnectionResetError)):
            return  # the other side went away: a closed tab, a video that was scrubbed
        where = traceback.extract_tb(e.__traceback__)[-1]
        sys.stderr.write(f"error in {self.command} {self.path.split('?')[0]}: {''.join(traceback.format_exception(e))}\n")
        if not self.answered:
            self.send(
                500, {"ok": False, "error": f"Hikma hit an error of its own ({type(e).__name__} in {where.name}). The log has the details."}
            )

    def source(self):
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

    def identity(self):
        """Who is asking and their role, or None to refuse. Blocks DNS rebinding first (Host allowlist).
        See access.py for the roles and how they are assigned."""
        if not self.known_host():
            return None
        auth = self.headers.get("Authorization")
        if auth:
            # a request that presents a token is judged by that token alone: a wrong one is refused, never
            # quietly treated as a local or Tailscale request
            tok = access.token_identity(auth)
            return {**tok, "token": True} if tok else None
        login = self.headers.get("Tailscale-User-Login")
        if login is not None:
            role = access.user_role(login, tailscale.tailscale_info().get("owner"))
            return {"role": role, "who": login} if role else None
        # No identity header: only direct local requests (a proxied request always carries X-Forwarded-For)
        if self.headers.get("X-Forwarded-For") is None and self.client_address[0] == "127.0.0.1":
            return {"role": access.ACCESS_LOCAL, "who": "this machine"}
        return None

    def allowed(self):
        self.ident = self.identity() or {}
        return bool(self.ident)

    def same_origin(self):
        """Browsers send Origin and Sec-Fetch-Site on POST; refuse anything that comes from another site.
        (Command-line clients send neither and are already limited by allowed().)"""
        site = self.headers.get("Sec-Fetch-Site")
        if site and site not in ("same-origin", "none"):
            return False
        origin = self.headers.get("Origin")
        if origin:
            return self.own_name(urllib.parse.urlsplit(origin).hostname)
        return True

    def send_file(self, path):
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
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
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

    def send_static(self, name):
        f = (STATIC / name).resolve()
        if not f.is_relative_to(STATIC.resolve()) or not f.is_file() or f.suffix not in STATIC_TYPES:
            return self.send(404, {"error": "not found"})
        st = f.stat()
        data, small, mark = _static(f.relative_to(STATIC.resolve()).as_posix(), st.st_mtime_ns, st.st_size)
        squeeze = small is not None and self.wants_gzip()
        etag = f'"{mark}{"-gz" if squeeze else ""}"'
        same = self.has_copy(etag)
        self.send_response(304 if same else 200)
        if not same:
            self.send_header("Content-Type", STATIC_TYPES[f.suffix] + ("; charset=utf-8" if f.suffix in (".js", ".css") else ""))
            self.send_header("Content-Length", str(len(small if squeeze else data)))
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
            self.wfile.write(small if squeeze else data)

    def start_page(self, name, look):
        self.send(200, prefs.into_page((STATIC / name).read_bytes(), look), "text/html")

    def guide(self, path):
        """A guide of the repository's docs/ folder as plain text (source installs); guide.html draws it."""
        f = (DOCS / path.removeprefix("/docs/")).resolve()
        if f.is_relative_to(DOCS.resolve()) and f.is_file():
            return self.send(200, f.read_text(), "text/plain")
        return self.send(404, {"error": "not found"})

    def do_GET(self):
        try:
            self.get()
        except Exception as e:  # the last line of defence: without it the browser gets an empty answer and no reason
            self.failed(e)

    def do_POST(self):
        try:
            self.post()
        except Exception as e:
            self.failed(e)

    def get(self):
        if self.chat_door("GET"):
            return
        if not self.allowed():
            if TAILSCALE and not tailscale.tailscale_info().get("dns"):
                return self.send(503, {"error": "Tailscale is still starting; reload in a few seconds"})
            return self.send(403, {"error": "forbidden: open this dashboard from this machine or one of your own Tailscale devices"})
        parsed = urllib.parse.urlsplit(self.path)
        path, params = parsed.path, dict(urllib.parse.parse_qsl(parsed.query))
        ops.seen(self.source(), path)
        need = access.route_role(path)
        if not access.allows(self.ident["role"], need):
            return self.send(403, {"error": f"this needs the {need} role; you have {self.ident['role']}"})
        try:
            if path in ("/", "/index.html"):
                return self.start_page("index.html", prefs.read(self.ident))
            if path == "/guide.html":
                return self.start_page("guide.html", prefs.read(self.ident))
            if path == "/manifest.webmanifest":
                return self.send(200, json.dumps(MANIFEST).encode(), "application/manifest+json")
            if path == "/icon.svg":
                return self.send(200, (STATIC / "icon.svg").read_bytes(), "image/svg+xml")
            if path == "/api/status":
                # theme_at: when this person's theme was last saved, so that their other devices follow a change
                me = {"role": self.ident["role"], "who": self.ident["who"], "theme_at": prefs.read(self.ident)["at"]}
                return self.send(200, {**access.redact(status.cached_status(), self.ident["role"]), "me": me})
            if path == "/api/prefs":
                return self.send(200, prefs.read(self.ident))
            if path == "/api/history":
                return self.send(
                    200,
                    {
                        "fields": ["t", "gpu_mem_gib", "gpu_busy", "gpu_temp", "gpu_power", "ram_gib", "cpu_temp"],
                        "data": status.history(params.get("range", 3600)),
                    },
                )
            if path.startswith("/static/"):
                return self.send_static(path.removeprefix("/static/"))
            if path == "/api/logs":
                return self.send(200, {"name": params.get("name"), "text": services.logs(params.get("name", ""), params.get("n", 150))})
            if path == "/api/events":
                return self.send(200, events.events(int(params.get("n", 100))))
            if path == "/api/output":
                f = (OUTPUTS / params.get("f", "")).resolve()
                if not f.is_relative_to(OUTPUTS.resolve()) or not f.is_file():
                    return self.send(404, {"error": "not found"})
                return self.send_file(f)
            if path == "/api/tool-sound":  # the sound of one choice of a tool's list, such as a saved voice
                return self.send_file(tools.list_sound(params.get("list", ""), params.get("value", "")))
            if path == "/api/fit":
                return self.send(200, llm.fit_report())
            if path.startswith("/docs/") and path.endswith(".md"):
                return self.guide(path)
            if path == "/metrics":
                return self.send(200, metrics.render(status.cached_status()), "text/plain; version=0.0.4")
            if path == "/api/help":
                return self.send(200, actions.API_HELP)
            if path in actions.GET_ROUTES:
                return self.send(200, actions.GET_ROUTES[path](params))
            if path == "/api/thumb":
                return studio.thumb(self, params.get("f", ""))
            if path == "/api/backup":
                saved = health.backup_file(params["name"]) if params.get("name") else None
                if params.get("name") and not saved:
                    return self.send(404, {"error": "no such backup"})
                data = saved.read_bytes() if saved else json.dumps(health.backup(), indent=1).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Disposition", f'attachment; filename="ai-server-backup-{time.strftime("%Y%m%d-%H%M")}.json"')
                self.send_header("Content-Length", str(len(data)))
                self.headers_common()
                self.end_headers()
                self.wfile.write(data)
                return
            return self.send(404, {"error": "not found"})
        except HikmaError as e:
            return self.send(400, {"error": str(e)})
        except ValueError as e:  # a parameter that is not what the route expects, such as n=many
            if self.answered:
                raise
            return self.send(400, {"error": f"bad request: {e}"})

    def post(self):
        if self.chat_door("POST"):
            return
        if not self.allowed():
            return self.send(403, {"error": "forbidden"})
        # Browsers send cookies and Tailscale identity on their own, so a browser request must prove it comes from
        # this dashboard: a custom header (forces a CORS preflight, never approved) and a same-origin request.
        # A bearer token is never sent automatically, so token requests skip both checks.
        if not self.ident.get("token"):
            if "1" not in (self.headers.get("X-Hikma"), self.headers.get("X-AICTL")):
                return self.send(403, {"error": "missing header X-Hikma: 1"})
            if not self.same_origin():
                return self.send(403, {"error": "cross-site request refused"})
        name = self.path.split("?")[0].removeprefix("/api/")
        need = "operator" if name == "chat-stream" else access.action_role(name)
        if not access.allows(self.ident["role"], need):
            return self.send(403, {"ok": False, "error": f"your role ({self.ident['role']}) can't do this; it needs {need}"})
        if name == "chat-stream":
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(min(n, 16_000_000)) or b"{}")  # a chat may carry a few pictures
            except ValueError:
                return self.send(400, {"ok": False, "error": "bad request"})
            return studio.stream_chat(self, body)
        if name == "tool-upload":  # the file itself is the body: it is far too large to pass as JSON
            try:
                params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
                n = int(self.headers.get("Content-Length") or 0)
                return self.send(200, {"ok": True, **tools.upload(self.rfile, n, params.get("name", ""), self.source())})
            except HikmaError as e:
                return self.send(400, {"ok": False, "error": str(e)})
            except (ValueError, OSError) as e:
                return self.send(400, {"ok": False, "error": f"bad request: {e}"})
        if name != "prefs" and name not in actions.ACTIONS:
            return self.send(404, {"error": "unknown action"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            cap = {
                "restore": 2_000_000,
                "comfy-upload": 36_000_000,
                "create": 400_000,
                "create-later": 400_000,
                "model-picture": 400_000,
            }.get(name, 10000)
            body = json.loads(self.rfile.read(min(n, cap)) or b"{}")
            if isinstance(body, dict) and body.get("force") and not access.allows(self.ident["role"], "admin"):
                # "force" skips a memory check that keeps the computer from freezing
                return self.send(403, {"ok": False, "error": "only an admin can do this past the memory check"})
            if name == "prefs":  # about the person who asks, whom an action does not know
                return self.send(200, {"ok": True, **prefs.save(self.ident, body)})
            with booking.allowing(body):
                msg = actions.ACTIONS[name](body, self.source())
            status._status_cache["t"] = 0
            return self.send(200, {"ok": True, **msg} if isinstance(msg, dict) else {"ok": True, "message": msg})
        except (booking.Booked, booking.InUse) as e:  # not an error: a question the page puts to the person
            return self.send(400, {"ok": False, "error": str(e), "booked" if isinstance(e, booking.Booked) else "in_use": True})
        except HikmaError as e:
            events.log_event("error", str(e), self.source())
            return self.send(400, {"ok": False, "error": str(e)})
        except (KeyError, ValueError, TypeError) as e:
            return self.send(400, {"ok": False, "error": f"bad request: {e}"})


def serve(port=DASH_PORT):
    # background work runs only inside the dashboard service, never in a CLI call
    recovery.start()  # first: it sets aside what the previous run left, before anything overwrites it
    booking.start()
    ops.start_scheduler()
    studio.start()
    admin.start()
    blackbox.start()
    ups.start()
    tools.start()
    preview.start()
    tailscale.tailscale_info()
    store.private_folder(DATA)
    store.sweep(DATA)
    events.trim_events()
    threading.Thread(target=status.sampler, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    print(f"Hikma dashboard on http://127.0.0.1:{port}", flush=True)
    srv.serve_forever()
