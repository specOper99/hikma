"""Webhooks: which addresses are accepted, what is sent, and that addresses stay private."""

import http.server
import json
import threading

import pytest

from hikma import notify, webhooks
from hikma.util import HikmaError


@pytest.fixture
def store(tmp_path, monkeypatch):
    logged = []
    monkeypatch.setattr(webhooks, "DATA", tmp_path)
    monkeypatch.setattr(webhooks.events, "log_event", lambda kind, text, src, meta=None: logged.append(text))
    return tmp_path, logged


@pytest.fixture
def receiver():
    got = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            got.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            code = {"/moved": 302, "/broken": 500}.get(self.path, 200)
            self.send_response(code)
            if code == 302:
                self.send_header("Location", "/ok")
            self.send_header("Content-Length", "0")
            self.end_headers()

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}", got
    s.shutdown()


@pytest.mark.parametrize(
    "url",
    [
        "https://discord.com/api/webhooks/1/x",
        "http://192.168.1.5:8123/api/webhook/x",
        "http://homeassistant.local:8123/x",
        "http://localhost:9000/",
    ],
)
def test_good_addresses(url):
    assert webhooks.check_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "ftp://x/y",
        "file:///etc/passwd",
        "http://example.com/hook",
        "https://user:pw@example.com/",
        "http://169.254.169.254/latest/meta-data",
        "https://",
        "nonsense",
    ],
)
def test_bad_addresses(url):
    with pytest.raises(HikmaError):
        webhooks.check_url(url)


def test_payloads():
    assert webhooks.payload("discord", "alert", "hi @everyone")["allowed_mentions"] == {"parse": []}
    assert webhooks.payload("slack", "alert", "hi") == {"text": "hi"}
    assert webhooks.payload("json", "alert", "hi", now=5) == {"source": "hikma", "kind": "alert", "text": "hi", "time": 5}


def test_address_is_private(store):
    folder, logged = store
    webhooks.save({"name": "Chat", "url": "https://discord.com/api/webhooks/1/SECRET", "format": "discord"})
    assert (folder / "webhooks.json").stat().st_mode & 0o077 == 0, "only the owner can read the file"
    assert "SECRET" not in json.dumps(webhooks.view()) and "SECRET" not in " ".join(logged)


def test_edit_keeps_the_address_when_none_is_given(store):
    webhooks.save({"name": "Chat", "url": "https://example.com/a"})
    hid = webhooks.load()[0]["id"]
    webhooks.save({"id": hid, "name": "Renamed", "kinds": ["alert"]})
    assert webhooks.load() == [
        {"id": hid, "name": "Renamed", "format": "json", "kinds": ["alert"], "enabled": True, "url": "https://example.com/a"}
    ]
    webhooks.delete({"id": hid})
    assert webhooks.load() == []


def test_delivery_and_failures(store, receiver):
    base, got = receiver
    webhooks.save({"name": "ok", "url": base + "/ok"})
    assert webhooks.test({"id": webhooks.load()[0]["id"]}).startswith("Sent")
    assert got[0][1]["kind"] == "test"
    for path in ("/broken", "/moved"):  # errors are reported and redirects are not followed
        webhooks.save({"name": path, "url": base + path})
        with pytest.raises(HikmaError):
            webhooks.test({"id": webhooks.load()[-1]["id"]})
    assert [p for p, _ in got] == ["/ok", "/broken", "/moved"]


def test_alerts_respect_muting_and_short_jobs(monkeypatch):
    sent = []
    monkeypatch.setattr(webhooks, "send_all", lambda kind, text: sent.append(text))
    monkeypatch.setattr(notify, "push", lambda *a, **k: True)
    monkeypatch.setattr(notify, "notify_config", lambda: {"enabled": False, "kinds": {}, "min_job_seconds": 60})
    monkeypatch.setattr(notify, "is_muted", lambda key=None: key == "muted")
    notify.maybe_push("alert", "disk full", {"key": "disk"})
    notify.maybe_push("alert", "quiet", {"key": "muted"})
    notify.maybe_push("job_done", "short job", {"took": 5})
    notify.maybe_push("action", "not an alert", {})
    assert sent == ["disk full"], "webhooks work with phone alerts off; muted, short and other events stay quiet"


def test_a_name_that_leads_to_a_link_local_address_gets_nothing(monkeypatch):
    from hikma import webhooks

    answers = {"metadata.example": "169.254.169.254", "ha.example": "192.168.1.5"}
    monkeypatch.setattr(webhooks.socket, "getaddrinfo", lambda host, port: [(2, 1, 6, "", (answers[host], 0))])
    assert not webhooks.reachable("https://metadata.example/latest") and webhooks.reachable("https://ha.example/hook")
    sent = []
    monkeypatch.setattr(webhooks.urllib.request, "build_opener", lambda *a: sent.append(a))
    res = webhooks.deliver({"id": "h1", "url": "https://metadata.example/x", "format": "json"}, "alert", "text")
    assert res["ok"] is False and not sent
