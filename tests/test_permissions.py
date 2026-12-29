"""Every route, asked by everyone: nobody, a viewer, an operator and an admin. The routes are read from the code, so
a new one is covered the moment it exists. No real action runs: each is replaced by one that only says it was reached."""

import http.client
import json
import threading
from pathlib import Path

import pytest

from hikma import accepts, access, actions, chatkeys, metrics, server, services, status, studio, tailscale, tools
from test_accepts import example

TS = {"dns": "box.tail1234.ts.net", "owner": "owner@example.com"}
PEOPLE = {"viewer": "friend@example.com", "operator": "helper@example.com", "admin": TS["owner"]}
SOURCE = Path(server.__file__).read_text()
GETS = sorted(set(actions.GET_ROUTES) | {p for p in server.OWN_ROUTES if p.startswith("/api/") or p == "/metrics"})
POSTS = sorted({*actions.ACTIONS, "chat-stream", "tool-upload", "prefs"})
PAGES = [
    "/",
    "/index.html",
    "/guide.html",
    "/manifest.webmanifest",
    "/icon.svg",
    "/static/js/app.js",
    "/static/css/app.css",
    "/docs/setup.md",
]


@pytest.fixture(scope="module")
def srv():
    mp = pytest.MonkeyPatch()
    mp.setattr(tailscale, "tailscale_info", lambda refresh=False: TS)
    mp.setattr(status, "cached_status", lambda: {"machine": {}, "services": [], "alerts": []})
    mp.setattr(metrics, "render", lambda s: "ok")
    mp.setattr(services, "logs", lambda *a: "ok")
    mp.setattr(studio, "thumb", lambda h, f: h.send(200, {"ok": True}))
    mp.setattr(studio, "stream_chat", lambda h, body: h.send(200, {"ok": True}))
    mp.setattr(tools, "upload", lambda *a: {})
    mp.setattr(tools, "list_sound", lambda *a: Path(server.STATIC / "icon.svg"))
    mp.setattr(access, "ACCESS_USERS", {PEOPLE["viewer"]: "viewer", PEOPLE["operator"]: "operator"})
    reached = []
    for name in list(actions.ACTIONS):
        mp.setitem(actions.ACTIONS, name, lambda b, src, name=name: reached.append(name) or "reached")
    for path in list(actions.GET_ROUTES):
        mp.setitem(actions.GET_ROUTES, path, lambda p, path=path: reached.append(path) or {"reached": path})
    s = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()
    yield s.server_address[1], reached
    s.shutdown()
    mp.undo()


def ask(port, method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, body=body, headers={"Host": "127.0.0.1"} | (headers or {}))
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def person(role):
    """The headers that `tailscale serve` puts on a request of this person (nobody: a login that has no role here)."""
    return {"Host": TS["dns"], "X-Forwarded-For": "100.64.0.9", "Tailscale-User-Login": PEOPLE.get(role, "stranger@example.com")}


def may(role, needed):
    return role is not None and access.allows(role, needed)


@pytest.mark.parametrize("role", [None, "viewer", "operator", "admin"])
@pytest.mark.parametrize("path", GETS)
def test_reading(srv, path, role):
    port, reached = srv
    reached.clear()
    code, _, body = ask(port, "GET", path, person(role))
    if may(role, access.route_role(path)):
        assert code not in (403, 500), body
    else:
        assert code == 403 and not reached


@pytest.mark.parametrize("role", [None, "viewer", "operator", "admin"])
@pytest.mark.parametrize("name", POSTS)
def test_acting(srv, name, role):
    port, reached = srv
    reached.clear()
    code, _, body = ask(
        port, "POST", f"/api/{name}", person(role) | {"X-Hikma": "1"}, json.dumps(example(accepts.BODIES.get(name, accepts.table())))
    )
    needed = "operator" if name == "chat-stream" else access.action_role(name)
    if may(role, needed):
        assert code == 200, body
    else:
        assert code == 403 and not reached


@pytest.mark.parametrize("name", POSTS)
def test_no_action_for_another_website(srv, name):
    """What a page of some other site can make a browser send: no custom header, or another origin."""
    port, reached = srv
    reached.clear()
    for headers in (
        {},
        {"X-Hikma": "1", "Origin": "https://evil.example"},
        {"X-Hikma": "1", "Origin": "null"},
        {"X-Hikma": "1", "Sec-Fetch-Site": "cross-site"},
    ):
        assert ask(port, "POST", f"/api/{name}", headers, "{}")[0] == 403, headers
    assert not reached


def test_every_role_that_is_named_exists():
    """A misspelt route in the tables of access.py would silently fall back to another role."""
    assert set(access.GET_ROLES) <= set(GETS)
    assert set(access.GET_ROLES.values()) <= set(access.ROLES)
    assert set(access.OPERATOR_ACTIONS | access.VIEWER_ACTIONS) <= set(POSTS)


def test_every_route_and_its_role_are_in_the_reference():
    """docs/api.md names the role of each route, so a new route, or a role that changes, shows in a review."""
    listed = {k.split(" ", 1)[0] + k.split(" ", 1)[1].split("?")[0] for k in actions.API_HELP if " " in k}
    assert {f"GET{p}" for p in GETS} - listed == set()
    assert {f"POST/api/{n}" for n in POSTS} - listed == set()


# ---------- which name the request is addressed to ----------


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.1:8090", "localhost:8090", TS["dns"], TS["dns"] + ":8090"])
def test_the_names_of_this_machine(srv, host):
    assert ask(srv[0], "GET", "/api/status", {"Host": host})[0] == 200


@pytest.mark.parametrize(
    "host",
    [
        "",
        "None",
        "evil.example",
        "evil.example:8090",
        "127.0.0.1.evil.example",
        "localhost.evil.example",
        "192.168.1.5",
        "0.0.0.0",
        "[::1]:8090",
        TS["dns"] + ".evil.example",
        "x" + TS["dns"],
    ],
)
@pytest.mark.parametrize("path", ["/", "/api/status", "/v1/models", "/static/js/app.js"])
def test_any_other_name_is_refused(srv, host, path):
    """A website that points its own name at 127.0.0.1 (DNS rebinding) reaches the port, and is told nothing."""
    code, _, body = ask(srv[0], "GET", path, {"Host": host})
    assert code == 403 and b"box.tail" not in body


def test_no_name_is_not_ours_without_tailscale(srv, monkeypatch):
    """Without Tailscale the machine has no name there: "no name" must not count as that name."""
    monkeypatch.setattr(tailscale, "tailscale_info", lambda refresh=False: {})
    monkeypatch.setattr(server, "TAILSCALE", "")
    assert ask(srv[0], "GET", "/api/status", {"Host": ""})[0] == 403
    assert ask(srv[0], "POST", "/api/mute", {"X-Hikma": "1", "Origin": "null"}, "{}")[0] == 403
    assert ask(srv[0], "POST", "/api/mute", {"X-Hikma": "1", "Origin": "http://localhost:8090"}, "{}")[0] == 200


# ---------- the headers of every answer ----------


def guarded(headers):
    for name, value in server.SECURITY_HEADERS.items():
        assert headers.get(name) == value, name
    csp = headers.get("Content-Security-Policy", "")
    assert "frame-ancestors 'none'" in csp and "script-src 'unsafe" not in csp
    assert headers.get("Cache-Control")


@pytest.mark.parametrize("path", [*GETS, *PAGES, "/api/none", "/none", "/v1/models"])
def test_security_headers_on_every_answer(srv, path):
    code, headers, _ = ask(srv[0], "GET", path)
    assert code != 500
    guarded(headers)
    guarded(ask(srv[0], "GET", path, {"Host": "evil.example"})[1])


@pytest.mark.parametrize("method", ["PUT", "DELETE", "PATCH", "OPTIONS", "HEAD", "TRACE"])
def test_other_methods_are_not_offered(srv, method):
    code, headers, body = ask(srv[0], method, "/api/status")
    assert code == 501
    assert "Access-Control-Allow-Origin" not in headers
    guarded(headers)
    assert method == "HEAD" or json.loads(body)["error"]


def test_the_chat_door_asks_for_a_key_whoever_asks(srv, monkeypatch):
    monkeypatch.setattr(chatkeys, "DATA", Path("/nonexistent"), raising=False)
    for headers in ({}, person("admin"), person("viewer"), {"Authorization": "Bearer hkc_wrong"}):
        assert ask(srv[0], "GET", "/v1/models", headers)[0] == 401
