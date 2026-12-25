"""Live preview: the picture as it forms, for jobs Hikma queued itself. Off unless somebody turns it on.

ComfyUI can send a small picture of the latent after each step, to the client that queued the job. It does so only
when the job asks for it, so Hikma asks only while this is turned on, and only for its own jobs: jobs from
ComfyUI's page, from tools or from anything else run exactly as before. The preview is ComfyUI's cheapest kind
(a colour approximation of the latent, no extra model), which still takes a little time on every step: that is
why it is off by default.

While it is on and a job runs, one websocket to ComfyUI is kept open under Hikma's own client name, and the
newest picture is held in memory. Nothing is written to the disk."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import threading
import time
import urllib.parse

from . import events
from .config import COMFY, DATA
from .util import HikmaError

FILE = DATA / "preview.json"
CLIENT = "hikma"  # the client name Hikma queues its jobs under: ComfyUI sends a job's previews to that client only
LARGEST = 8 * 2**20  # bytes in one message; a preview is a small JPEG
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_state: dict = {"on": None, "job": None, "started": False}
_last: dict = {"t": None, "job": None, "mime": "image/jpeg", "data": b""}


def enabled() -> bool:
    if _state["on"] is None:
        try:
            _state["on"] = bool(json.loads(FILE.read_text()).get("on"))
        except (OSError, ValueError, AttributeError):
            _state["on"] = False
    return _state["on"]


def extra() -> dict:
    """What to add to a job Hikma queues: a request for previews, only while they are turned on."""
    return {"extra_data": {"preview_method": "auto"}} if enabled() else {}


def live_preview(body: dict, source: str = "hikma") -> str:
    on = body.get("on")
    if not isinstance(on, bool):
        raise HikmaError("on must be true or false")
    _state["on"] = on
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({"on": on}))
    if not on:
        _last.update(t=None, job=None, data=b"")
    events.log_event("action", f"Live preview turned {'on' if on else 'off'}", source)
    return "Live preview is on for the jobs you queue from now on. Each step takes a little longer." if on else "Live preview is off"


def note(job_id: str | None) -> None:
    """The sampler says which ComfyUI job is running (or None)."""
    if job_id != _state["job"]:
        _state["job"] = job_id
        if job_id != _last["job"]:
            _last.update(t=None, job=None, data=b"")


def view(image: bool = True) -> dict:
    out = {"on": enabled(), "t": _last["t"], "job": _last["job"]}
    if image and _last["t"]:
        out["image"] = f"data:{_last['mime']};base64," + base64.b64encode(_last["data"]).decode()
    return out


# ---------- a small websocket client (nothing but the standard library) ----------


def connect(url: str, timeout: float = 5.0) -> tuple[socket.socket, bytes]:
    """Open a websocket. Returns the socket and any bytes that arrived after the handshake."""
    u = urllib.parse.urlsplit(url)
    s = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        path = (u.path or "/") + ("?" + u.query if u.query else "")
        s.sendall(
            f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port or 80}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode()
        )
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = s.recv(4096)
            if not chunk or len(head) > 16384:
                raise OSError("no websocket answer")
            head += chunk
        head, rest = head.split(b"\r\n\r\n", 1)
        want = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest())
        if b" 101 " not in head.split(b"\r\n", 1)[0] + b" " or want not in head:
            raise OSError("the server did not agree to a websocket")
        return s, rest
    except BaseException:
        s.close()
        raise


class Frames:
    """Reads whole messages from a websocket, answering pings. A timeout while waiting loses nothing."""

    def __init__(self, sock: socket.socket, rest: bytes = b""):
        self.sock, self.buf, self.parts, self.kind = sock, bytearray(rest), [], None

    def _need(self, n: int) -> None:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError("closed")
            self.buf += chunk

    def next(self) -> tuple[int, bytes]:
        """(1 for text or 2 for bytes, the message). Raises EOFError when the other side closes."""
        while True:
            self._need(2)
            fin, op, n, pos = self.buf[0] & 0x80, self.buf[0] & 0x0F, self.buf[1] & 0x7F, 2
            masked = self.buf[1] & 0x80
            if n == 126:
                self._need(4)
                n, pos = struct.unpack(">H", self.buf[2:4])[0], 4
            elif n == 127:
                self._need(10)
                n, pos = struct.unpack(">Q", self.buf[2:10])[0], 10
            if n > LARGEST or sum(map(len, self.parts)) + n > LARGEST:
                raise OSError("a message is too large")
            self._need(pos + (4 if masked else 0) + n)
            if masked:
                mask = self.buf[pos : pos + 4]
                pos += 4
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(self.buf[pos : pos + n]))
            else:
                data = bytes(self.buf[pos : pos + n])
            del self.buf[: pos + n]
            if op == 0x8:
                raise EOFError("closed")
            if op == 0x9:  # ping: answer it (what a client sends is masked)
                mask = os.urandom(4)
                body = data[:125]
                self.sock.sendall(bytes([0x8A, 0x80 | len(body)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
                continue
            if op == 0xA:
                continue
            if op in (1, 2):
                self.kind, self.parts = op, [data]
            elif op == 0 and self.kind:
                self.parts.append(data)
            if fin and self.kind:
                kind, whole = self.kind, b"".join(self.parts)
                self.kind, self.parts = None, []
                return kind, whole


def take(message: bytes, job: str | None, now: float | None = None) -> bool:
    """Keep the picture of one of ComfyUI's binary messages. Returns whether it was a preview."""
    if len(message) < 8:
        return False
    event, second = struct.unpack(">II", message[:8])
    mime, data, pid = "image/jpeg", b"", job
    if event == 1:  # preview: the kind of picture (1 JPEG, 2 PNG), then the picture
        mime, data = ("image/png" if second == 2 else "image/jpeg"), message[8:]
    elif event == 4 and 8 + second <= len(message):  # preview with a note about it: the note's length, the note, the picture
        try:
            meta = json.loads(message[8 : 8 + second])
        except ValueError:
            return False
        mime, data, pid = meta.get("image_type") or mime, message[8 + second :], meta.get("prompt_id") or job
    if not data or mime not in ("image/jpeg", "image/png"):
        return False
    _last.update(t=time.time() if now is None else now, job=pid, mime=mime, data=data)
    return True


def watch_once(url: str | None = None, stop=lambda: False) -> int:
    """Hold the websocket while a job runs and previews are on. Returns how many pictures came."""
    url = url or COMFY.replace("http", "ws", 1) + "/ws?clientId=" + CLIENT
    sock, rest = connect(url)
    n = 0
    try:
        sock.settimeout(3)
        frames = Frames(sock, rest)
        while enabled() and _state["job"] and not stop():
            try:
                kind, message = frames.next()
            except TimeoutError:
                continue
            if kind == 2:
                n += take(message, _state["job"])
    except EOFError:
        pass
    finally:
        sock.close()
    return n


def start() -> None:
    """One quiet thread: it does nothing at all unless previews are on and a job is running."""
    if _state["started"]:
        return
    _state["started"] = True

    def loop():
        while True:
            time.sleep(3)
            if not (enabled() and _state["job"]):
                continue
            try:
                watch_once()
            except Exception as e:  # ComfyUI restarting, a socket error: try again at the next look
                print(f"preview: {e}", flush=True)

    threading.Thread(target=loop, daemon=True).start()


ACTIONS = {"live-preview": lambda b, src: live_preview(b, src)}
GET = {"/api/preview": lambda p: view()}
