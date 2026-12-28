"""Templates, deleting results, picture uploads, speed tests and the numbers of the Stats page."""

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from hikma import comfy, config, llm, notify, settings, status, studio
from hikma.util import HikmaError

GRAPH = {
    "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "flux.safetensors"}},
    "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "a quiet harbour"}},
    "3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20, "positive": ["2", 0]}},
}


@pytest.fixture
def page(machine, tmp_path, monkeypatch):
    out = tmp_path / "outputs"
    out.mkdir()
    for mod in (studio, comfy):
        monkeypatch.setattr(mod, "OUTPUTS", out)
    monkeypatch.setattr(studio, "_use", {**studio._use, "v": None, "last_tick": None, "dirty": False})
    monkeypatch.setattr(studio, "_media", {**studio._media, "v": None}, raising=False)
    machine.out = out
    return machine


def test_templates_are_saved_from_a_job_changed_and_deleted(page):
    assert studio.templates() == []
    page.web[config.COMFY + "/history/job1"] = {"job1": {"prompt": [1, "job1", GRAPH]}}
    assert "Harbour" in studio.template_save({"job": "job1", "name": "Harbour"})
    (t,) = studio.templates_view()
    assert (t["name"], t["models"], t["favorite"], t["usual"]) == ("Harbour", ["flux"], False, None)
    assert t["fields"]["texts"][0]["value"] == "a quiet harbour"
    studio.template_save({"id": t["id"], "name": "  ", "favorite": True})
    (t,) = studio.templates_view()
    assert (t["name"], t["favorite"]) == ("Harbour", True), "an empty name keeps the old one"
    with pytest.raises(HikmaError, match="no such template"):
        studio.template_save({"id": "x"})
    for body, why in (({}, "give a file or a job"), ({"job": "job9"}, "no workflow")):
        with pytest.raises(HikmaError, match=why):
            studio.template_save(body)
    assert studio.template_save({"id": t["id"], "delete": True}) == "Template deleted" and studio.templates() == []


def test_the_first_templates_come_from_the_results_one_for_each_workflow(page, monkeypatch):
    infos = [{"rel": "a.png", "has_workflow": True}, {"rel": "b.png", "has_workflow": True}, {"rel": "c.png", "has_workflow": False}]
    monkeypatch.setattr(studio, "gallery", lambda p: {"items": infos})
    monkeypatch.setattr(studio, "media_info", lambda rel, want_graph=False: {"rel": rel, "graph": GRAPH})
    assert [t["source"] for t in studio.templates()] == ["a.png"]


def test_results_go_to_the_trash_and_nothing_else_does(page):
    (page.out / "a.png").write_text("x")
    for files in ([], "a.png", ["../data/settings.json"], ["missing.png"]):
        with pytest.raises(HikmaError):
            studio.output_delete({"files": files})
    page.says["gio trash"] = ""
    assert "Moved 1 file to the trash" in studio.output_delete({"files": ["a.png"]})
    assert page.ran == ["gio trash --list", f"gio trash {page.out / 'a.png'}"]
    page.says["gio trash"] = (1, "no trash here")
    with pytest.raises(HikmaError, match="no trash here"):
        studio.output_delete({"files": ["a.png"]})


@pytest.fixture
def receiver(monkeypatch):
    """Keeps what is posted to it, as ComfyUI and the phone alert server would."""
    got = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            got.append((self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
            raw = json.dumps({"name": "boat.png", "subfolder": "in"}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", got
    srv.shutdown()


def test_a_picture_is_handed_to_comfyui(page, monkeypatch, receiver):
    url, got = receiver
    picture = base64.b64encode(b"\x89PNG\r\n\x1a\n picture").decode()
    with pytest.raises(HikmaError, match="not running"):
        studio.comfy_upload({"name": "a.png", "data": picture})
    monkeypatch.setattr(comfy, "comfy", lambda: {"up": True})
    monkeypatch.setattr(studio, "COMFY", url)
    for body, why in (({"name": "a.exe"}, "PNG"), ({"name": "a.png", "data": "%%"}, "could not be read"), ({"name": "a.png"}, "25 MB")):
        with pytest.raises(HikmaError, match=why):
            studio.comfy_upload(body)
    assert studio.comfy_upload({"name": 'my"boat\r\n.png', "data": picture}) == "in/boat.png"
    path, _, sent = got[0]
    assert path == "/upload/image" and b"\n picture" in sent and b'filename="my_boat__.png"' in sent


def test_a_phone_alert_is_sent_with_its_weight(page, monkeypatch, receiver):
    url, got = receiver
    monkeypatch.undo()
    monkeypatch.setattr(notify, "NOTIFY_LOCAL", None, raising=False)
    monkeypatch.setattr(notify, "NTFY_LOCAL", url)
    monkeypatch.setattr(notify, "notify_config", lambda: {"topic": "t1"})
    monkeypatch.setattr(notify.tailscale, "share_url", lambda name: "https://box.example.ts.net")
    assert notify.push("disk is full", "alert") is True
    path, headers, body = got[0]
    assert (path, body, headers["Click"]) == ("/t1", b"disk is full", "https://box.example.ts.net")
    monkeypatch.setattr(notify, "NTFY_LOCAL", "http://127.0.0.1:9")
    assert notify.push("x") is False


def test_a_speed_test_is_measured_and_kept(page, monkeypatch, tmp_data):
    page.web[config.LLAMA + "/models"] = {"data": [{"id": "small", "status": {"value": "loaded"}}, {"id": "big", "status": {}}]}
    timings = {"predicted_per_second": 41.26, "prompt_per_second": 900, "predicted_n": 300, "draft_n": 10, "draft_n_accepted": 7}
    page.web[config.LLAMA + "/v1/chat/completions"] = {"timings": timings}
    monkeypatch.setattr(status, "cached_status", lambda: {"comfy": {}})
    assert studio.speedtest({"model": "small"}).startswith("41.3 tokens/s writing")
    (kept,) = json.loads((tmp_data / "speedtests.json").read_text())
    assert (kept["model"], kept["draft"], kept["tokens"]) == ("small", 70, 300)
    for model, why in (("big", "not loaded"), ("none", "unknown model")):
        with pytest.raises(HikmaError, match=why):
            studio.speedtest({"model": model})
    page.web[config.LLAMA + "/v1/chat/completions"] = None
    with pytest.raises(HikmaError, match="did not answer"):
        studio.speedtest({"model": "small"})
    monkeypatch.setattr(status, "cached_status", lambda: {"comfy": {"running": 1}})
    with pytest.raises(HikmaError, match="ComfyUI job is running"):
        studio.speedtest({"model": "small"})
    page.web.clear()
    with pytest.raises(HikmaError, match="chat server is not running"):
        studio.speedtest({"model": "small"})


def test_the_numbers_of_the_stats_page(page, monkeypatch):
    now = time.time()
    line = lambda rest: f"{now} box llama[1]: [5001] slot x: id 0 | task 7 | {rest}"
    page.says["journalctl -u"] = "\n".join(
        [
            "x spawning server instance with name=small on port 5001",
            line("prompt eval time = 50.0 ms / 200 tokens"),
            line("eval time = 2000.0 ms / 100 tokens"),
            line("stop processing: done"),
            "rubbish",
            "-- cursor: abc",
        ]
    )
    studio._scan_chat()
    assert studio._use["v"]["cursor"] == "abc"
    page.says["journalctl -u"] = (5, "")
    studio._scan_chat()
    assert "--after-cursor abc" in page.ran[-1]

    page.web[config.COMFY + "/history/j1"] = {"j1": {"prompt": [1, "j1", GRAPH]}}
    studio.job_finished("j1", "success", 30)
    studio.job_finished("j2", "error", None)
    gpu = {"machine": {"gpu": {"power": 120}}}
    studio.tick(gpu)
    studio._use["last_tick"] = time.time() - 30
    studio.tick(gpu)
    studio.tick({"machine": {"gpu": None}})
    s = studio.stats({"days": "7"})
    today = s["days"][-1]
    assert len(s["days"]) == 7
    assert (today["requests"], today["tokens_in"], today["tokens_out"]) == (1, 200, 100)
    assert (today["jobs"], today["failed"], today["job_minutes"]) == (1, 1, 0.5)
    assert today["kwh"] == 0.001
    assert (s["models"][0]["model"], s["models"][0]["tps"]) == ("small", 50.0)


def test_jobs_from_before_the_counting_are_added_once(page):
    page.out.joinpath("x").mkdir()
    for kind, text in (
        ("job_done", "ComfyUI job finished in 2 min 5 s: film.mp4"),
        ("job_done", "Finished in 9 s"),
        ("job_failed", "failed"),
    ):
        studio.events.log_event(kind, text, "detected")
    studio.events.log_event("job_done", "Download done in 5 s", "dashboard")
    for _ in range(2):
        studio._backfill_jobs()
    assert studio._bucket()["jobs"] == {
        "video": {"n": 1, "secs": 125, "failed": 0},
        "image": {"n": 1, "secs": 9, "failed": 1},
    }


# ---------- alerts and their settings ----------


def test_muting_one_alert_or_all(machine):
    notify.mute_set({"hours": 2, "key": "disk"})
    assert notify.is_muted("disk") and not notify.is_muted("ram-low")
    notify.mute_set({"hours": 0, "key": "disk"})
    assert not notify.is_muted("disk")
    assert "all phone alerts" in notify.mute_set({"hours": 1}) and notify.is_muted("anything")
    assert notify.mute_set({"hours": 0}) == "Unmuted all phone alerts" and notify.mute_state()["until"] in (0, None)
    with pytest.raises(HikmaError):
        notify.mute_set({"hours": 1000})


def test_choosing_which_alerts_arrive(machine):
    kind = next(iter(notify.NOTIFY_KINDS))
    notify.notify_set({"enabled": False, "kinds": {kind: False, "made up": True}, "min_job_seconds": -5})
    s = notify.notify_status()
    assert (s["enabled"], s["kinds"][kind], s["min_job_seconds"], "made up" in s["kinds"]) == (False, False, 0, False)
    notify.notify_set({"enabled": True, "kinds": {kind: True}})
    machine.pushed.clear()
    notify.maybe_push("job_done", "short", {"took": 1})
    notify.maybe_push("job_done", "a step of a tool", {"took": 900, "quiet": True})
    notify.maybe_push("job_done", "long", {"took": 900})
    end = time.monotonic() + 2
    while not machine.pushed and time.monotonic() < end:
        threading.Event().wait(0.01)
    assert machine.pushed == [("job_done", "short"), ("job_done", "long")][-len(machine.pushed) :]


def test_alert_limits_have_limits(machine):
    settings.alert_rules_set({"disk": 80})
    assert settings.alert_rules()["disk"] == 80
    with pytest.raises(HikmaError, match="between"):
        settings.alert_rules_set({"disk": 5})


# ---------- the planner ----------


def gguf(path, values: dict):
    """A model file with only a header."""
    import struct

    text = lambda s: struct.pack("<Q", len(s)) + s.encode()
    out = b"GGUF" + struct.pack("<IQQ", 3, 0, len(values))
    for k, v in values.items():
        out += text(k)
        if isinstance(v, str):
            out += struct.pack("<I", 8) + text(v)
        elif isinstance(v, int):
            out += struct.pack("<II", 4, v)
        elif isinstance(v[0], str):
            out += struct.pack("<IIQ", 9, 8, len(v)) + b"".join(text(x) for x in v)
        else:
            out += struct.pack("<IIQ", 9, 4, len(v)) + b"".join(struct.pack("<I", x) for x in v)
    path.write_bytes(out)


def test_the_planner_reads_the_model_files(machine, tmp_path, monkeypatch):
    head = {"general.architecture": "robin", "tokenizer": ["a", "bc"], "long": [0] * 5000, "robin.context_length": 32768}
    gguf(tmp_path / "a.gguf", {**head, "robin.block_count": 2, "robin.attention.head_count": 4, "robin.embedding_length": 64})
    per_layer = {"robin.attention.head_count": [4, 8], "robin.attention.head_count_kv": [2, 0, 2, 2], "robin.full_attention_interval": 2}
    gguf(tmp_path / "b.gguf", {**head, **per_layer, "robin.attention.key_length": 16})
    (tmp_path / "c.gguf").write_text("not a model")
    (tmp_path / "p.ini").write_text("".join(f"[{n}]\nmodel = {tmp_path}/{n}.gguf\ncache-type-k = q8_0\n" for n in "abc"))
    monkeypatch.setattr(llm, "LLAMA_INI", tmp_path / "p.ini")
    assert llm.kv_cache_bytes(tmp_path / "a.gguf", 1024) == 2 * 1024 * 4 * 32 * 2
    assert llm.kv_cache_bytes(tmp_path / "b.gguf", 1024) == 1024 * 2 * 32 * 2, "only every second layer, and only those with heads"
    p = llm.planner()
    assert [(m["id"], m["trained"], bool(m["plan"])) for m in p["models"]] == [("a", 32768, True), ("b", 32768, True), ("c", None, False)]
    with monkeypatch.context() as m:
        m.setattr(llm.struct, "unpack", lambda *_: pytest.fail("the header was read again"))
        assert llm.planner()["models"][0] == p["models"][0]
    gguf(tmp_path / "a.gguf", {**head, "robin.context_length": 8192, "robin.block_count": 20})
    assert llm.planner()["models"][0]["trained"] == 8192, "a file that was replaced is read again"
