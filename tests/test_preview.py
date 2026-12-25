"""Live preview: asked for only when turned on, and read from ComfyUI's websocket with nothing but the standard library."""

import base64
import hashlib
import json
import socket
import struct
import threading

import pytest

from hikma import comfy, preview, studio
from hikma.util import HikmaError

JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 40


@pytest.fixture
def off(tmp_path, monkeypatch):
    monkeypatch.setattr(preview, "FILE", tmp_path / "preview.json")
    monkeypatch.setattr(preview, "_state", {"on": None, "job": None, "started": True})
    monkeypatch.setattr(preview, "_last", {"t": None, "job": None, "mime": "image/jpeg", "data": b""})
    monkeypatch.setattr(preview.events, "log_event", lambda *a, **k: None)


def test_it_is_off_until_turned_on_and_only_then_are_previews_asked_for(off):
    assert preview.enabled() is False and preview.extra() == {} and preview.view() == {"on": False, "t": None, "job": None}
    assert "a little longer" in preview.live_preview({"on": True}, "dashboard (phone)")
    assert preview.extra() == {"extra_data": {"preview_method": "auto"}}
    preview._state["on"] = None  # after a restart it is read from the file
    assert preview.enabled() is True
    with pytest.raises(HikmaError, match="true or false"):
        preview.live_preview({"on": "yes"})
    preview.take(struct.pack(">II", 1, 1) + JPEG, "j1", now=50.0)
    assert preview.live_preview({"on": False}) == "Live preview is off" and preview.view()["t"] is None and preview.extra() == {}


def test_jobs_queued_from_hikma_ask_for_previews_only_while_it_is_on(off, monkeypatch):
    sent = []
    item = {"prompt": [0, "j1", {"1": {"class_type": "KSampler", "inputs": {"seed": 1}}}]}
    monkeypatch.setattr(
        comfy, "http", lambda url, data=None, timeout=3: sent.append(data) or ({"j1": item} if data is None else {"prompt_id": "j2"})
    )
    monkeypatch.setattr(comfy.events, "log_event", lambda *a, **k: None)
    monkeypatch.setattr(comfy.booking, "check", lambda what, source: None)
    comfy.comfy_rerun("j1", False, "x")
    assert sent[-1]["client_id"] == "hikma" and "extra_data" not in sent[-1]
    preview.live_preview({"on": True})
    comfy.comfy_rerun("j1", False, "x")
    assert sent[-1]["extra_data"] == {"preview_method": "auto"} and studio.preview is preview


def test_both_kinds_of_preview_message_are_kept_and_others_are_not(off):
    assert preview.take(struct.pack(">II", 1, 1) + JPEG, "j1", now=100.0) is True
    v = preview.view()
    assert (
        v["t"] == 100.0
        and v["job"] == "j1"
        and base64.b64decode(v["image"].split(",", 1)[1]) == JPEG
        and v["image"].startswith("data:image/jpeg;base64,")
    )
    assert "image" not in preview.view(image=False)
    note = json.dumps({"image_type": "image/png", "prompt_id": "j9", "node_id": "3"}).encode()
    assert preview.take(struct.pack(">II", 4, len(note)) + note + b"\x89PNGdata", "j1", now=101.0) is True
    assert preview.view()["job"] == "j9" and preview.view()["image"].startswith("data:image/png;base64,")
    for wrong in (
        b"",
        b"\x00" * 7,
        struct.pack(">II", 3, 0) + b"text",
        struct.pack(">II", 4, 999) + b"{}",
        struct.pack(">II", 4, 2) + b"{]" + JPEG,
        struct.pack(">II", 1, 1),
    ):
        assert preview.take(wrong, "j1") is False
    svg = json.dumps({"image_type": "image/svg+xml"}).encode()
    assert preview.take(struct.pack(">II", 4, len(svg)) + svg + b"<svg/>", "j1") is False
    preview.note("j9")
    assert preview.view()["t"] == 101.0  # still the running job's picture
    preview.note("j10")
    assert preview.view()["t"] is None  # another job: the old picture is not shown as its own


def frame(op, data, fin=True):
    head = bytes([(0x80 if fin else 0) | op])
    n = len(data)
    head += bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n)
    return head + data


def fake_comfy(messages, seen):
    """A websocket server for one client: the handshake, then the given frames, then it waits for the client to leave."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def run():
        c, _ = srv.accept()
        head = b""
        while b"\r\n\r\n" not in head:
            head += c.recv(4096)
        seen["request"] = head.decode()
        key = next(x.split(": ", 1)[1] for x in seen["request"].split("\r\n") if x.lower().startswith("sec-websocket-key"))
        accept = base64.b64encode(hashlib.sha1((key + preview.GUID).encode()).digest()).decode()
        answer = f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n"
        c.settimeout(5)
        try:
            c.sendall(answer.encode())
            for m in messages:
                c.sendall(m)
            seen["pong"] = c.recv(64)
            c.sendall(frame(8, b""))
        except OSError:  # the client has left already
            pass
        c.close()
        srv.close()

    threading.Thread(target=run, daemon=True).start()
    return f"ws://127.0.0.1:{srv.getsockname()[1]}/ws?clientId=hikma"


def test_the_websocket_is_read_whole_messages_at_a_time(off):
    big = struct.pack(">II", 1, 1) + JPEG * 300  # longer than 65535 bytes: the long length form
    picture = struct.pack(">II", 1, 1) + JPEG
    seen = {}
    url = fake_comfy(
        [
            frame(1, json.dumps({"type": "status"}).encode()),
            frame(2, big),
            frame(9, b"hi"),
            frame(2, picture[:10], fin=False) + frame(0, picture[10:50], fin=False) + frame(0, picture[50:]),
        ],
        seen,
    )
    preview.live_preview({"on": True})
    preview.note("j1")
    assert preview.watch_once(url) == 2
    assert preview._last["data"] == JPEG and preview._last["job"] == "j1"
    assert "GET /ws?clientId=hikma HTTP/1.1" in seen["request"] and "Origin" not in seen["request"]
    pong = seen["pong"]
    assert pong[0] == 0x8A and pong[1] == 0x80 | 2 and bytes(b ^ pong[2 + i % 4] for i, b in enumerate(pong[6:8])) == b"hi"


def test_a_server_that_is_not_a_websocket_is_refused_and_nothing_is_held_while_it_is_off(off):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def run():
        c, _ = srv.accept()
        c.recv(4096)
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
        c.close()

    threading.Thread(target=run, daemon=True).start()
    with pytest.raises(OSError, match="did not agree"):
        preview.connect(f"ws://127.0.0.1:{srv.getsockname()[1]}/ws")
    srv.close()
    seen = {}
    url = fake_comfy([frame(2, struct.pack(">II", 1, 1) + JPEG)], seen)
    preview.note("j1")
    assert preview.watch_once(url) == 0 and preview._last["t"] is None  # it is off: the socket is closed at once
    with pytest.raises(OSError, match="too large"):
        preview.Frames(type("S", (), {"recv": lambda self, n: bytes([0x82, 127]) + struct.pack(">Q", 2**40)})()).next()
