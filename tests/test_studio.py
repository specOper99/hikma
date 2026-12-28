import json
import struct
import zlib
from pathlib import Path

import pytest

from hikma import studio
from hikma.util import HikmaError

GRAPH = json.loads((Path(__file__).parent / "fixtures/workflow_t2v.json").read_text())


def test_fields_lists_editable_inputs():
    f = studio.fields(GRAPH)
    assert [t["key"] for t in f["texts"]] == ["3.text", "4.text"]
    assert f["texts"][1]["negative"] and not f["texts"][0]["negative"]
    labels = {n["label"]: n for n in f["numbers"]}
    assert labels["Steps"]["value"] == 8 and labels["Width"]["targets"] == [["6.width", True]]
    assert [s["key"] for s in f["seeds"]] == ["5.seed"]
    assert [i["key"] for i in f["images"]] == ["12.image"]


@pytest.fixture
def queued(monkeypatch):
    """Capture what would be sent to ComfyUI."""
    sent = []
    monkeypatch.setattr(studio, "templates", lambda: [{"id": "t1", "name": "Fox", "kind": "video", "graph": GRAPH}])
    monkeypatch.setattr(studio.comfy, "comfy", lambda: {"up": True})
    monkeypatch.setattr(studio.events, "log_event", lambda *a, **k: None)

    def fake_http(url, data=None, timeout=3):
        sent.append(json.loads(json.dumps(data)))
        return {"prompt_id": f"job{len(sent)}", "number": len(sent)}

    monkeypatch.setattr(studio, "http", fake_http)
    return sent


def test_create_applies_edits_without_touching_the_template(queued):
    studio.create({"template": "t1", "texts": {"3.text": "a cat on a roof"}, "numbers": {"Steps": 4, "Frames per second": 30}})
    g = queued[0]["prompt"]
    assert g["3"]["inputs"]["text"] == "a cat on a roof"
    assert g["5"]["inputs"]["steps"] == 4
    assert g["7"]["inputs"]["fps"] == 30.0
    assert GRAPH["3"]["inputs"]["text"].startswith("A red fox")


def test_each_job_gets_its_own_random_seed_unless_fixed(queued):
    studio.create({"template": "t1", "count": 3})
    seeds = [c["prompt"]["5"]["inputs"]["seed"] for c in queued]
    assert len(set(seeds)) == 3
    queued.clear()
    studio.create({"template": "t1", "seeds": {"5.seed": 42}})
    assert queued[0]["prompt"]["5"]["inputs"]["seed"] == 42


@pytest.mark.parametrize(
    "body",
    [
        {"texts": {"999.text": "x"}},  # a node that isn't there
        {"numbers": {"Width": -5}},  # out of range
        {"images": {"12.image": "../../etc/passwd"}},  # path tricks
        {"texts": {"1.unet_name": "other.safetensors"}},  # not an editable field
    ],
)
def test_create_refuses_bad_edits(queued, body):
    with pytest.raises(HikmaError):
        studio.create({"template": "t1", **body})
    assert not queued


def _png_with_prompt(prompt: dict) -> bytes:
    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data))

    ihdr = struct.pack(">IIBBBBB", 2, 3, 8, 2, 0, 0, 0)
    raw = b"".join(b"\0" + b"\0\0\0" * 2 for _ in range(3))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"tEXt", b"prompt\0" + json.dumps(prompt).encode())
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_png_workflow_and_size_are_read(tmp_path):
    f = tmp_path / "out.png"
    f.write_bytes(_png_with_prompt(GRAPH))
    prompt, dims = studio._png_prompt(f)
    assert dims == (2, 3)
    assert json.loads(prompt)["3"]["inputs"]["text"].startswith("A red fox")


def test_a_chat_message_is_passed_to_the_chat_server_and_its_answer_streamed_back(monkeypatch):
    """Against a real local server: the request reaches it, and each streamed line reaches the browser."""
    import http.server
    import io
    import threading

    seen = {}

    class ChatServer(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\ndata: [DONE]\n\n')

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), ChatServer)
    threading.Thread(target=srv.handle_request, daemon=True).start()
    monkeypatch.setattr(studio, "LLAMA", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(studio.llm, "models", lambda: [{"id": "m", "status": "loaded"}])

    class Browser:
        def __init__(self):
            self.wfile, self.sent = io.BytesIO(), []

        def send(self, code, obj):
            self.sent.append((code, obj))

        def send_response(self, code):
            self.sent.append((code, None))

        def send_header(self, *args):
            pass

        headers_common = end_headers = lambda self: None

    b = Browser()
    studio.stream_chat(b, {"model": "m", "messages": [{"role": "user", "content": "hello"}], "max_tokens": 5, "thinking": True})
    srv.server_close()
    assert b.sent == [(200, None)]
    assert b.wfile.getvalue().endswith(b"data: [DONE]\n\n") and b'"content":"hi"' in b.wfile.getvalue()
    assert seen["path"] == "/v1/chat/completions" and seen["body"]["stream"] is True
    assert seen["body"]["max_tokens"] == 16 and seen["body"]["chat_template_kwargs"] == {"enable_thinking": True}
    assert b.close_connection is True


def test_a_chat_message_for_a_model_that_is_not_loaded_is_refused(monkeypatch):
    monkeypatch.setattr(studio.llm, "models", lambda: [{"id": "m", "status": "unloaded"}])
    monkeypatch.setattr(studio.llm, "model_label", lambda m: "Model M")
    sent = []
    studio.stream_chat(type("H", (), {"send": lambda self, code, obj: sent.append((code, obj))})(), {"model": "m", "messages": []})
    assert sent[0][0] == 400 and "not loaded" in sent[0][1]["error"]


def test_create_takes_an_image_name_not_a_path(monkeypatch):
    graph = {"1": {"class_type": "LoadImage", "inputs": {"image": "start.png"}}, "2": {"class_type": "KSampler", "inputs": {"seed": 1}}}
    monkeypatch.setattr(studio, "templates", lambda: [{"id": "t1", "name": "Edit", "kind": "image", "graph": graph}])
    monkeypatch.setattr(studio.comfy, "comfy", lambda: {"up": True})
    monkeypatch.setattr(studio.comfy, "comfy_pid", lambda: None)
    key = studio.fields(graph)["images"][0]["key"]
    for bad in ("/etc/hostname.png", "../secret.png", "a\nb.png"):
        with pytest.raises(HikmaError, match="bad image name"):
            studio.create({"template": "t1", "images": {key: bad}})


def test_a_file_with_something_else_in_its_workflow_chunk_does_not_break_the_gallery(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "OUTPUTS", tmp_path)
    monkeypatch.setattr(studio, "DATA", tmp_path / "data")
    (tmp_path / "odd.png").write_bytes(b"not really a png")
    monkeypatch.setattr(studio, "_png_prompt", lambda p: ("[1]", (64, 64)))  # valid JSON, but not a workflow
    info = studio.media_info("odd.png")
    assert info["rel"] == "odd.png" and not info.get("models")


def test_a_chat_message_may_carry_pictures_only_as_data_and_only_from_the_person():
    tiny = "data:image/png;base64,iVBORw0KGgo="
    msg = {"role": "user", "content": [{"type": "text", "text": "What is this?"}, {"type": "image_url", "image_url": {"url": tiny}}]}
    assert studio.message_content(msg) == [{"type": "text", "text": "What is this?"}, {"type": "image_url", "image_url": {"url": tiny}}]
    assert studio.message_content({"role": "user", "content": "plain"}) == "plain"
    assert studio.message_content({"role": "assistant", "content": 5}) == "5"
    for bad in (
        {
            "role": "user",
            "content": [{"type": "image_url", "image_url": {"url": "http://127.0.0.1:8090/api/backup"}}],
        },  # an address to fetch
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "file:///etc/passwd"}}]},
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/svg+xml;base64,PHN2Zz4="}}]},
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": tiny + "A" * studio.PICTURE_MAX}}]},
        {"role": "assistant", "content": [{"type": "text", "text": "x"}]},
        {"role": "user", "content": [{"type": "tool", "x": 1}]},
        {"role": "user", "content": [{"type": "image_url", "image_url": tiny}]},  # not the shape a picture has
        {"role": "user", "content": [{"type": "text", "text": "x"}] * 7},
    ):
        with pytest.raises(HikmaError):
            studio.message_content(bad)


def test_a_job_can_be_held_until_a_calmer_hour(tmp_path, monkeypatch):
    import time as _t

    monkeypatch.setattr(studio, "DATA", tmp_path)
    monkeypatch.setattr(studio, "templates", lambda: [{"id": "t1", "name": "Motion", "kind": "video", "graph": {}}])
    said, made = [], []
    monkeypatch.setattr(studio.events, "log_event", lambda kind, text, *a, **k: said.append((kind, text)))
    monkeypatch.setattr(studio, "create", lambda body, source="hikma": made.append((body, source)) or "Queued 1 job")
    now = _t.mktime((2026, 12, 25, 2, 40, 0, 0, 0, -1))
    assert studio.due_time("07:30", now) == now + 4 * 3600 + 50 * 60
    assert studio.due_time("02:00", now) == now - 40 * 60 + 86400  # already past today: tomorrow
    for bad in ("7:30", "25:00", "soon", ""):
        with pytest.raises(HikmaError):
            studio.due_time(bad, now)
    with pytest.raises(HikmaError, match="choose a template"):
        studio.create_later({"template": "nope", "at": "07:30"}, now=now)
    assert (
        studio.create_later(
            {"template": "t1", "at": "07:30", "count": 2, "texts": {"a.text": "x"}, "force": True}, "dashboard (phone)", now=now
        )
        == "It will be queued at 07:30"
    )
    waiting = studio.held_view()
    assert len(waiting) == 1 and waiting[0]["title"] == "Motion" and waiting[0]["count"] == 2 and "body" not in waiting[0]
    up = {"up": True}
    monkeypatch.setattr(studio.comfy, "comfy", lambda: up)
    studio.run_held(now + 3600, wait=True)
    assert not made and len(studio.held()) == 1  # not yet
    up["up"] = False  # its time has come, but ComfyUI is not answering yet (as right after a power cut)
    studio.run_held(now + 5 * 3600, wait=True)
    assert not made and len(studio.held()) == 1  # it waits, it is not lost
    up["up"] = True
    studio.run_held(now + 5 * 3600 + 60, wait=True)
    assert made == [({"template": "t1", "texts": {"a.text": "x"}, "count": 2}, "held until 07:30")]  # "force" is not kept
    assert studio.held() == []
    # one whose time passed while the computer was off for most of a day is dropped, and said so
    studio.create_later({"template": "t1", "at": "07:30"}, now=now)
    studio.run_held(now + 20 * 3600, wait=True)
    assert len(made) == 1 and any(kind == "alert" and "was not started" in text for kind, text in said)
    # cancelling
    studio.create_later({"template": "t1", "at": "07:30"}, now=now)
    studio.held_cancel({"id": studio.held()[0]["id"]})
    assert studio.held() == []
    with pytest.raises(HikmaError):
        studio.held_cancel({"id": "gone"})


def test_a_picture_is_refused_for_a_model_that_cannot_see(monkeypatch):
    answers = []

    class Handler:
        def send(self, code, body, ctype="application/json"):
            answers.append((code, body))

    monkeypatch.setattr(studio, "_model_ready", lambda model: None)
    monkeypatch.setattr(
        studio.llm, "model_meta", lambda: {"words": {"model": "/m/w.gguf"}, "eyes": {"model": "/m/e.gguf", "mmproj": "/m/mm.gguf"}}
    )
    monkeypatch.setattr(studio.llm, "model_label", lambda m: m)
    picture = {
        "role": "user",
        "content": [{"type": "text", "text": "?"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}],
    }
    studio.stream_chat(Handler(), {"model": "words", "messages": [picture]})
    said = "words cannot look at pictures; choose a model that can, or take the picture out"
    assert answers == [(400, {"ok": False, "error": said, "code": "bad_request"})]
