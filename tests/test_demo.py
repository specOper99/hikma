"""Demo mode answers every page's requests from made-up data and changes nothing real."""

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from hikma import actions, demo

PARAMS = {
    "/api/create-fit": {"template": "t-image"},
    "/api/media-info": {"f": "lighthouse_00001_.png"},
    "/api/preset-template": {"id": "qalam"},
}


@pytest.fixture
def world():
    return demo.World()


def test_the_demo_answers_every_route_the_real_dashboard_has(world):
    """A new route needs a demo answer too, or its page would be broken in the demo and in the browser tests."""
    for path in sorted({*actions.GET_ROUTES, "/api/status", "/api/history", "/api/events", "/api/fit", "/api/logs", "/api/help"}):
        if path == "/api/backup":  # a file download
            continue
        body = world.get(path, PARAMS.get(path, {}))
        assert body is not None, f"the demo has no answer for {path}"
        json.dumps(body)  # everything it says can be sent


def test_the_demo_holds_no_real_names(world):
    text = json.dumps(
        [world.get(p, PARAMS.get(p, {})) for p in ("/api/status", "/api/inventory", "/api/hardware", "/api/processes", "/api/sessions")]
    )
    assert "/home/demo" in text and "example.ts.net" in text
    import getpass
    import socket

    assert getpass.getuser() not in text.replace("demo", "") or getpass.getuser() == "demo"
    assert socket.gethostname().lower() not in text.lower()


def test_buttons_change_the_invented_machine_only(world):
    assert world.status()["mode"] == "chat" and world.status()["comfy"]["running"] == 0
    world.post("mode", {"mode": "video"})
    s = world.status()
    assert s["mode"] == "video" and all(m["status"] == "unloaded" for m in s["models"])
    assert world.post("create", {"template": "t-upscale", "count": 2}).startswith("Queued 2")
    s = world.status()
    assert s["comfy"]["running"] == 1 and s["comfy"]["pending"] == 1 and s["comfy_jobs"]["jobs"][0]["state"] == "running"
    assert s["machine"]["gpu"]["busy"] > 80 and s["events"][0]["text"].startswith("Queued 2 video jobs")
    world.post("comfy-clear", {})
    world.post("model", {"model": "cedar", "action": "load"})
    assert [m["id"] for m in world.status()["models"] if m["status"] != "unloaded"] == ["cedar"]
    assert world.post("reboot", {"confirm": "restart"}) == "This is the demo: nothing was changed."


def test_a_job_that_will_not_fit_is_refused_in_the_demo_too(world):
    assert world.create_fit("t-image")["fits"]
    fit = world.create_fit("t-upscale")  # 77 GiB next to a loaded 51 GB chat model
    assert not fit["fits"] and "Unload the chat model" in fit["text"]
    with pytest.raises(ValueError, match="Not enough free memory"):
        world.post("create", {"template": "t-upscale"})
    assert world.post("create", {"template": "t-upscale", "force": True}) == "Queued 1 job"


def test_the_power_calendar_of_the_demo_shows_a_pattern(world):
    cal = world.power_calendar()
    assert cal["total"] == 12 and cal["hours"][2] >= 4 and sum(cal["hours"]) == 12


def test_the_demo_server_serves_the_pages_and_refuses_other_sites():
    demo.DemoHandler.world = demo.World()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), demo.DemoHandler)
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert b"<title>Hikma" in urllib.request.urlopen(base + "/", timeout=5).read()
        assert json.loads(urllib.request.urlopen(base + "/api/status", timeout=5).read())["demo"] is True
        assert urllib.request.urlopen(base + "/api/thumb?f=lighthouse_00001_.png", timeout=5).read().startswith(b"<svg")
        post = lambda headers: urllib.request.urlopen(urllib.request.Request(base + "/api/mode", b'{"mode": "video"}', headers), timeout=5)
        assert json.loads(post({"X-Hikma": "1"}).read())["ok"] is True
        for bad in ({}, {"X-Hikma": "1", "Origin": "https://evil.example"}):
            with pytest.raises(urllib.error.HTTPError) as e:
                post(bad)
            assert e.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(base + "/api/status", headers={"Host": "evil.example"}), timeout=5)
        assert e.value.code == 403
        reply = (
            urllib.request.urlopen(urllib.request.Request(base + "/api/chat-stream", b"{}", {"X-Hikma": "1"}), timeout=20).read().decode()
        )
        assert "data: [DONE]" in reply and "demo" in reply
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_browser_demo_is_built_with_an_answer_for_every_route(tmp_path):
    """scripts/build-demo-site.py writes the demo as files for GitHub Pages; its service worker reads these names."""
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts/build-demo-site.py"
    spec = importlib.util.spec_from_file_location("build_demo_site", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path / "site"
    n = mod.build(out)
    api = {f.name for f in (out / "api").iterdir()}
    assert n == len(api) and {"status.json", "hf_search.json", "history__range=3600.json", "create-fit__template=t-upscale.json"} <= api
    status = json.loads((out / "api/status.json").read_text())
    assert status["demo"] is True and status["static"] is True
    sw = (out / "sw.js").read_text()
    assert "__BUILT__" not in sw and (out / "app.html").read_text() == (out / "static/index.html").read_text()
    for f in ("index.html", "boot.js", "icon.svg", "manifest.webmanifest", ".nojekyll", "static/js/app.js", "static/js/i18n/ar.js"):
        assert (out / f).exists(), f
    for rel in demo.MODELS_3D:  # the 3D viewer needs real files, and the service worker looks for them here
        assert (out / "files" / rel).read_bytes() == demo.model_file(rel)
    assert 'HERE + "files/"' in sw
    # every variant the service worker looks for is one the builder writes
    for name in ("history", "uptime", "stats", "create-fit", "preset-template", "log-search", "media-info"):
        assert f'{name}: "' in sw or f'"{name}": "' in sw
        assert any(a.startswith(name.replace("/", "_") + "__") for a in api), name


def test_every_tool_of_the_demo_can_be_started_and_shown(world):
    for tool in demo.TOOLS:
        values = {f["name"]: "x" for f in tool["fields"] if f["required"] and f["kind"] == "text"}
        values |= {f["name"]: {"output": "demo.mp4"} for f in tool["fields"] if f["required"] and f["kind"] == "file"}
        assert world.post("tool-run", {"tool": tool["name"], "values": values, "queue": True}), tool["name"]
    shown = world.get("/api/tools", {})
    assert {r["tool"] for r in shown["runs"]} >= {t["name"] for t in demo.TOOLS}
    assert world.get("/api/now", {}) and world.status()
    voice = next(t for t in shown["tools"] if t["name"] == "voice")
    kinds = {f["name"]: f["kind"] for f in voice["fields"]}
    assert kinds["tone"] == "tags" and kinds["speaker"] == "choice" and demo.voice_sample()[:4] == b"RIFF"
