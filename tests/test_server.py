"""The access rules: only this machine and the owner's Tailscale devices, and no cross-site actions."""

import http.client
import threading

import pytest

from hikma import server, status, tailscale

TS = {"dns": "box.tail1234.ts.net", "owner": "owner@example.com"}


@pytest.fixture(scope="module")
def port():
    mp = pytest.MonkeyPatch()
    mp.setattr(tailscale, "tailscale_info", lambda refresh=False: TS)
    mp.setattr(status, "cached_status", lambda: {"machine": {}, "services": [], "alerts": []})
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()
    mp.undo()


def req(port, method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"Host": "127.0.0.1"} | (headers or {})
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    return r.status, dict(r.getheaders()), data


def test_page_loads_with_a_strict_csp(port):
    code, headers, body = req(port, "GET", "/")
    assert code == 200 and b"/static/js/app.js" in body
    assert "script-src 'self'" in headers["Content-Security-Policy"]


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example"},  # DNS rebinding
        {"X-Forwarded-For": "100.64.0.9"},  # proxied, no identity
        {"Host": TS["dns"], "X-Forwarded-For": "100.64.0.9", "Tailscale-User-Login": "someone@else.com"},
    ],
)
def test_strangers_are_refused(port, headers):
    assert req(port, "GET", "/api/help", headers)[0] == 403


def test_owner_over_tailscale_is_allowed(port):
    h = {"Host": TS["dns"], "X-Forwarded-For": "100.64.0.9", "Tailscale-User-Login": TS["owner"]}
    assert req(port, "GET", "/api/help", h)[0] == 200


@pytest.mark.parametrize(
    "path", ["/static/../server.py", "/static/%2e%2e/server.py", "/api/output?f=../../etc/passwd", "/docs/../src/hikma/server.py"]
)
def test_no_path_traversal(port, path):
    assert req(port, "GET", path)[0] == 404


# "nope" is not an action: a request that passes every check gets 404, a refused one gets 403 first
def test_post_needs_the_custom_header(port):
    assert req(port, "POST", "/api/nope", body="{}")[0] == 403
    assert req(port, "POST", "/api/nope", {"X-Hikma": "1"}, "{}")[0] == 404


@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}])
def test_cross_site_posts_are_refused(port, headers):
    assert req(port, "POST", "/api/nope", {"X-Hikma": "1", **headers}, "{}")[0] == 403


def test_same_site_post_passes_the_checks(port):
    h = {"X-Hikma": "1", "Origin": "http://127.0.0.1:8090", "Sec-Fetch-Site": "same-origin"}
    assert req(port, "POST", "/api/nope", h, "{}")[0] == 404


def raw(port, data):
    """Send bytes as they are and return everything the server answers before it closes the connection."""
    import socket

    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.sendall(data)
        s.shutdown(socket.SHUT_WR)
        out = b""
        while chunk := s.recv(65536):
            out += chunk
    return out


@pytest.mark.parametrize("outer", ["POST /api/nothing", "GET /api/status", "PUT /api/status"])
def test_a_request_hidden_in_an_unread_body_is_never_run(port, monkeypatch, outer):
    """The body of a refused or bodiless request must not be read as a second request: that one would carry no
    proxy headers, so it would count as the owner's."""
    ran = []
    monkeypatch.setitem(server.actions.ACTIONS, "reboot", lambda body, source: ran.append(body) or "rebooting")
    inner = b"POST /api/reboot HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Hikma: 1\r\nContent-Length: 2\r\n\r\n{}"
    head = f"{outer} HTTP/1.1\r\nHost: 127.0.0.1\r\nTailscale-User-Login: stranger@example.com\r\nX-Forwarded-For: 100.64.0.9\r\n"
    answer = raw(port, head.encode() + f"Content-Length: {len(inner)}\r\n\r\n".encode() + inner)
    assert answer.count(b"HTTP/1.") == 1 and not ran  # one answer, for the outer request only
    assert b"connection: close" in answer.lower()


def test_every_answer_closes_its_connection(port):
    for method, path, headers in [("GET", "/", {}), ("GET", "/static/css/app.css", {}), ("POST", "/api/mode", {"X-Hikma": "1"})]:
        _code, got, _body = req(port, method, path, headers, body=b"{}" if method == "POST" else None)
        assert got.get("Connection") == "close", path


def test_the_sound_of_a_listed_choice_is_served_and_nothing_else(port, tmp_path, monkeypatch):
    from hikma import tools

    (tmp_path / "Amal").mkdir()
    (tmp_path / "Amal" / "sample.wav").write_bytes(b"RIFF-a-voice")
    (tmp_path / "secret.wav").write_bytes(b"no")
    lists, _ = tools.parse_lists({"voices": {"folder": str(tmp_path), "sound": "sample.wav"}})
    monkeypatch.setattr(tools, "LISTS", lists)
    monkeypatch.setattr(tools, "_lists_seen", {})
    code, got, body = req(port, "GET", "/api/tool-sound?list=voices&value=Amal")
    assert code == 200 and got["Content-Type"] == "audio/wav" and body == b"RIFF-a-voice"
    code, got, body = req(port, "GET", "/api/tool-sound?list=voices&value=Amal", {"Range": "bytes=0-3"})
    assert code == 206 and body == b"RIFF"
    for query in ("list=voices&value=..", "list=voices&value=../secret.wav", "list=other&value=Amal", "list=voices"):
        assert req(port, "GET", "/api/tool-sound?" + query)[0] == 400, query
