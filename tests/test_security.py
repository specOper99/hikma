"""What docs/security.md claims and no other test holds: page policy, wrong tokens, where Hikma asks, files, the root helper's rights."""

import hashlib
import json
import re
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from hikma import accepts, access, admin, events, filetype, log, outside, server, util
from test_accepts import example
from test_permissions import POSTS, ask, person, srv  # noqa: F401 - srv is a fixture

ROOT = Path(__file__).resolve().parents[1]


# ---------- what a browser may do with an answer ----------


def test_a_page_runs_and_styles_only_what_hikma_serves(srv):  # noqa: F811
    port, _ = srv
    page = ask(port, "GET", "/")[1]["Content-Security-Policy"]
    rules = dict(r.strip().split(" ", 1) for r in page.split(";"))
    assert "unsafe" not in page and "*" not in page and "http" not in page
    assert rules["object-src"] == rules["base-uri"] == rules["frame-ancestors"] == "'none'"
    assert rules["script-src"] == rules["style-src"] == "'self'"
    code, said, _ = ask(port, "GET", "/api/help")
    assert (
        code == 200 and said["Content-Security-Policy"].startswith("default-src 'none'") and "unsafe" not in said["Content-Security-Policy"]
    )
    assert said["X-Content-Type-Options"] == "nosniff" and said["Cache-Control"] == "no-store" and "Set-Cookie" not in said


def test_no_page_has_a_style_or_a_script_written_into_it():
    for f in server.STATIC.glob("*.html"):
        assert not re.search(r"<style|\sstyle=|\son\w+=|<script(?![^>]*src=)[^>]*>\s*\S", f.read_text(), re.IGNORECASE), f.name


def test_https_only_is_said_when_the_owner_wants_it(srv, monkeypatch):  # noqa: F811
    port, _ = srv
    over = {"X-Forwarded-Proto": "https"} | person("viewer")
    assert "Strict-Transport-Security" not in ask(port, "GET", "/api/help", over)[1]
    monkeypatch.setattr(server, "HSTS", True)
    assert ask(port, "GET", "/api/help", over)[1]["Strict-Transport-Security"] == "max-age=31536000"
    assert "Strict-Transport-Security" not in ask(port, "GET", "/api/help")[1], "not on this machine itself: it is plain http"


def test_methods_that_are_not_offered(srv):  # noqa: F811
    for method in ("TRACE", "PUT", "DELETE", "OPTIONS", "CONNECT"):
        assert ask(srv[0], method, "/api/status")[0] == 501


def test_a_file_name_cannot_break_its_header():
    said = server.as_file('a"b\r\nSet-Cookie: x=1 ماء.glb')
    assert "\r" not in said and "\n" not in said and said.count('"') == 2 and said.isascii()
    assert said.endswith("%D9%85%D8%A7%D8%A1.glb")


# ---------- wrong tokens ----------


def test_who_sends_wrong_tokens_has_to_wait_and_a_right_one_still_opens(srv, tmp_data, monkeypatch):  # noqa: F811
    port, _ = srv
    monkeypatch.setattr(access, "DATA", tmp_data)
    said = []
    monkeypatch.setattr(events, "log_event", lambda kind, text, source, meta=None: said.append((kind, text, source)))
    right = access.token_create({"name": "script", "role": "viewer"})["token"]
    wrong = {"Authorization": "Bearer hk_" + "x" * 43}
    codes = [ask(port, "GET", "/api/help", wrong)[0] for _ in range(12)]
    assert codes == [403] * 9 + [429] * 3
    assert json.loads(ask(port, "POST", "/api/mode", wrong, "{}")[2])["code"] == "wait"
    assert ask(port, "GET", "/api/help", {"Authorization": f"Bearer {right}"})[0] == 200
    assert [t for k, t, _ in said if k == "error"] == ["Somebody sent 10 wrong tokens within a minute"], "said once"
    assert not any("xxxx" in str(x) for x in said)
    now = access.time.time()
    monkeypatch.setattr(access.time, "time", lambda: now + 61)
    assert ask(port, "GET", "/api/help", wrong)[0] == 403


def test_many_senders_do_not_fill_the_memory(monkeypatch):
    monkeypatch.setattr(log, "warning", lambda *a, **k: None)
    monkeypatch.setattr(events, "log_event", lambda *a, **k: None)
    for i in range(1200):
        access.wrong(f"100.64.{i // 250}.{i % 250}")
    assert len(access._wrong) <= 1001


def test_tokens_are_long_random_and_kept_only_as_a_hash(tmp_data, monkeypatch):
    monkeypatch.setattr(access, "DATA", tmp_data)
    made = [access.token_create({"name": f"t{i}", "role": "viewer"})["token"] for i in range(3)]
    kept = (tmp_data / "tokens.json").read_text()
    assert len(set(made)) == 3 and all(len(t) >= 3 + 43 and t not in kept for t in made)  # 43 letters of 6 bits: 256
    assert (tmp_data / "tokens.json").stat().st_mode & 0o077 == 0


def test_a_token_says_how_its_hash_was_made_and_older_ones_still_open(tmp_data, monkeypatch):
    monkeypatch.setattr(access, "DATA", tmp_data)
    first = access.token_create({"name": "first", "role": "viewer"})["token"]
    kept = json.loads((tmp_data / "tokens.json").read_text())
    assert kept[0].pop("how") == "sha256"  # as Hikma 0.8 wrote them
    (tmp_data / "tokens.json").write_text(json.dumps(kept))
    monkeypatch.setitem(access.HASHES, "sha3_256", lambda t: hashlib.sha3_256(t.encode()).hexdigest())
    monkeypatch.setattr(access, "HASH", "sha3_256")
    second = access.token_create({"name": "second", "role": "viewer"})["token"]
    who = [(access.token_identity(f"Bearer {t}") or {}).get("who") for t in (first, second, first + "x")]
    assert who == ["token first", "token second", None]
    monkeypatch.delitem(access.HASHES, "sha3_256")
    assert access.token_identity(f"Bearer {second}") is None, "a way that is not known any more opens nothing"
    assert not {"hash", "how"} & set(access.tokens()[0])


def test_a_program_that_asks_without_end_has_to_wait_and_the_others_do_not(srv, monkeypatch):  # noqa: F811
    port, _ = srv
    monkeypatch.setattr(access, "MOST", {"POST": 3, "GET": 5})
    monkeypatch.setattr(access.time, "time", lambda: 1798452010.0)
    helper = person("operator") | {"X-Hikma": "1"}
    assert [ask(port, "POST", "/api/comfy-clear", helper, "{}")[0] for _ in range(5)] == [200] * 3 + [429] * 2
    assert [ask(port, "GET", "/api/help", person("operator"))[0] for _ in range(6)] == [200] * 5 + [429]
    assert ask(port, "POST", "/api/comfy-clear", person("admin") | {"X-Hikma": "1"}, "{}")[0] == 200
    said = json.loads(ask(port, "GET", "/api/help", person("operator"))[2])
    assert said["code"] == "wait" and "too many requests; wait 51 seconds" in said["error"]
    monkeypatch.setattr(access.time, "time", lambda: 1798452065.0)
    assert ask(port, "GET", "/api/help", person("operator"))[0] == 200


# ---------- who did what ----------


@pytest.mark.parametrize("name", [n for n in POSTS if n != "tool-upload"])
def test_every_change_is_in_the_log_with_who_asked_and_what_came_of_it(srv, name, monkeypatch):  # noqa: F811
    lines = []
    monkeypatch.setattr(log, "info", lambda part, msg, **f: lines.append((part, msg, f)))
    body = json.dumps(example(accepts.BODIES[name]))
    for role, who in (("operator", "helper@example.com"), ("admin", "owner@example.com")):
        lines.clear()
        code = ask(srv[0], "POST", f"/api/{name}?token=secret", person(role) | {"X-Hikma": "1"}, body)[0]
        assert lines == [("http", f"POST /api/{name}", {"by": who, "status": str(code)})]


def test_who_is_turned_away_is_in_the_log_too(srv, monkeypatch):  # noqa: F811
    lines = []
    monkeypatch.setattr(log, "info", lambda part, msg, **f: lines.append((msg, f)))
    ask(srv[0], "GET", "/api/backup?x=secret", person("viewer"))
    ask(srv[0], "GET", "/api/status", person(None))
    ask(srv[0], "GET", "/api/help", person("viewer"))
    assert lines == [
        ("GET /api/backup", {"by": "friend@example.com", "status": "403"}),
        ("GET /api/status", {"by": "nobody we know", "status": "403"}),
    ]


def test_a_parameter_that_is_there_twice_is_refused(srv):  # noqa: F811
    code, _, said = ask(srv[0], "GET", "/api/events?n=1&n=2")
    assert code == 400 and "twice" in json.loads(said)["error"]


# ---------- where Hikma asks ----------


@pytest.mark.parametrize(
    "url,yes",
    [
        ("https://huggingface.co/api/models", True),
        ("https://us.aws.cdn.hf.co/x?sig=1", True),
        ("http://huggingface.co/", False),
        ("https://huggingface.co.evil.example/", False),
        ("https://evilhf.co/", False),
        ("https://user@huggingface.co/", False),
        ("https://huggingface.co:8443/", False),
        ("https://169.254.169.254/", False),
        ("https://[::1", False),
        ("file:///etc/passwd", False),
        ("", False),
    ],
)
def test_only_the_hosts_on_the_list(url, yes):
    assert outside.may_ask(url, outside.HOSTS["huggingface.co"]) is yes


def test_an_address_that_is_not_on_the_list_is_not_asked():
    for url in ("https://example.com/x", "http://127.0.0.1:1234/", "ftp://huggingface.co/", "nonsense"):
        with pytest.raises(urllib.error.URLError, match="not on the list"):
            outside.ask(url, {}, 1)


def test_a_login_is_not_passed_on_with_a_download(monkeypatch):
    """The first server sends the request on to another host, as Hugging Face does; the token stays with the first."""
    got = []

    class Two(BaseHTTPRequestHandler):
        def do_GET(self):
            got.append((self.headers["Host"].split(":")[0], self.path, self.headers.get("Authorization"), self.headers.get("Range")))
            to = {"/file": "/same", "/same": f"http://localhost:{self.server.server_address[1]}/store", "/away": "http://localhost:1/"}.get(
                self.path
            )
            self.send_response(302 if to else 200)
            if to:
                self.send_header("Location", to)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), Two)
    threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()
    base = f"http://127.0.0.1:{s.server_address[1]}"
    monkeypatch.setattr(outside, "HOSTS", {"127.0.0.1": ()})
    monkeypatch.setattr(outside, "may_ask", lambda url, hosts: not url.endswith(":1/"))
    with outside.ask(base + "/file", {"Authorization": "Bearer hf_x", "Range": "bytes=5-"}, 5) as r:
        assert r.status == 200
    assert got == [
        ("127.0.0.1", "/file", "Bearer hf_x", "bytes=5-"),
        ("127.0.0.1", "/same", "Bearer hf_x", "bytes=5-"),
        ("localhost", "/store", None, "bytes=5-"),
    ]
    with pytest.raises(urllib.error.URLError, match="not on the list"):
        outside.ask(base + "/away", {}, 5)
    s.shutdown()


def test_a_service_of_this_machine_cannot_send_hikma_elsewhere():
    class Away(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), Away)
    threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()
    assert util.http(f"http://127.0.0.1:{s.server_address[1]}/")["_status"] == 302
    s.shutdown()


def test_no_other_part_of_hikma_opens_an_address_on_the_internet():
    """A new urlopen has to be looked at: these talk to this machine only (webhooks.py has its own rules)."""
    local = {"mcp.py", "cli.py"}
    for f in (ROOT / "src/hikma").glob("*.py"):
        if "urlopen(" in f.read_text() and f.name != "demo.py":
            assert f.name in local, f.name


# ---------- files that come in ----------


def test_a_file_is_what_its_bytes_say():
    kinds = {b"\x89PNG\r\n\x1a\n": "picture", b"RIFF\0\0\0\0WEBP": "picture", b"RIFF\0\0\0\0WAVE": "media", b"\0\0\0 ftypM4A ": "media"}
    kinds |= {b"%PDF-1.7": "document", b"PK\3\4": "document", b"\x7fELF\2": "program", b"#!/bin/sh": "program", b"hello": None, b"": None}
    assert {k: filetype.kind(k) for k in kinds} == kinds
    assert filetype.fits("a.mp3", b"\0\0\0 ftypM4A ") and filetype.fits("a.txt", b"hello") and filetype.fits("a.mp3", b"\xff\xfb\x90")
    assert not filetype.fits("a.mp3", b"\x7fELF") and not filetype.fits("a.png", b"%PDF-1.7") and not filetype.fits("a.txt", b"MZ\x90")


# ---------- the program that runs as root ----------


def test_the_helper_is_installed_for_root_alone_and_allowed_by_one_exact_line():
    text = (ROOT / "root/install.sh").read_text()
    assert 'echo "$USER_NAME ALL=(root) NOPASSWD:NOSETENV: /usr/local/sbin/hikma-root" > "$tmp"' in text
    assert text.count("NOPASSWD") == 1 and "install -o root -g root -m 0755" in text and "install -o root -g root -m 0440" in text
    assert text.index("visudo -cf") < text.index("/etc/sudoers.d/hikma\n", text.index("visudo -cf")), "checked before it counts"
    assert (ROOT / "root/hikma-root").read_text().startswith("#!/usr/bin/python3 -I\n"), "nothing of the caller's Python is loaded"


def test_a_helper_that_others_can_change_is_called_out(tmp_path, monkeypatch):
    mine = tmp_path / "helper"
    mine.write_text("")
    assert not admin.root_only(str(mine)) and not admin.root_only("/nowhere/x") and admin.root_only("/usr/bin/env")
    real = admin.os.stat
    monkeypatch.setattr(admin.os, "stat", lambda p: type("S", (), {"st_uid": 0, "st_mode": 0o100775 if p == str(mine) else 0o40755}))
    assert not admin.root_only(str(mine)), "its group may write to it"
    monkeypatch.setattr(admin.os, "stat", real)


def test_a_chat_key_that_is_none_waits_too(srv):  # noqa: F811
    codes = [ask(srv[0], "GET", "/v1/models", {"Authorization": "Bearer sk-nope"})[0] for _ in range(11)]
    assert codes == [401] * 9 + [429] * 2
