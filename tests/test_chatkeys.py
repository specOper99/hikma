"""Keys for the chat API: the keys themselves, what each used, and the door on /v1 in front of the chat server."""

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest

from hikma import access, actions, chatkeys, demo, server, status, tailscale
from hikma.util import HikmaError

TS = {"dns": "box.example.ts.net", "owner": "owner@example.com", "peers": []}


class ChatServer(BaseHTTPRequestHandler):
    """A stand-in for llama.cpp: it remembers what it was asked and answers like one."""

    asked: ClassVar[list] = []
    usage_as: ClassVar[str] = "usage"

    def log_message(self, *a):
        pass

    def _send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.asked.append(("GET", self.path, None, dict(self.headers)))
        self._send(200, {"data": [{"id": "atlas-27b"}, {"id": "cedar-4b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.asked.append(("POST", self.path, body, dict(self.headers)))
        if body.get("fail"):
            return self._send(400, {"error": {"message": "the context is too long"}})
        if self.path == "/v1/messages":
            return self._send(200, {"content": [{"type": "text", "text": "hi"}], "usage": {"input_tokens": 9, "output_tokens": 4}})
        if not body.get("stream"):
            return self._send(200, {"choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 12, "completion_tokens": 30}})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        pieces = [{"choices": [{"delta": {"content": w}}]} for w in ("one", " two", " three")]
        last = {"choices": [{"delta": {}, "finish_reason": "stop"}]}
        if self.usage_as == "timings":
            last["timings"] = {"prompt_n": 7, "predicted_n": 3}
        pieces.append(last)
        if self.usage_as == "usage" and (body.get("stream_options") or {}).get("include_usage"):
            pieces.append({"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}})
        for p in pieces:
            self.wfile.write(b"data: " + json.dumps(p).encode() + b"\n\n")
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")


@pytest.fixture
def door(tmp_data, monkeypatch):
    """The dashboard on a port of its own, in front of a stand-in chat server with one model loaded."""
    chat = ThreadingHTTPServer(("127.0.0.1", 0), ChatServer)
    threading.Thread(target=chat.serve_forever, args=(0.01,), daemon=True).start()
    ChatServer.asked, ChatServer.usage_as = [], "usage"
    said = []
    monkeypatch.setattr(chatkeys, "DATA", tmp_data)
    monkeypatch.setattr(access, "DATA", tmp_data)
    monkeypatch.setattr(chatkeys, "LLAMA", f"http://127.0.0.1:{chat.server_address[1]}")
    monkeypatch.setattr(chatkeys.events, "log_event", lambda kind, text, source, meta=None: said.append(text))
    models = [{"id": "atlas-27b", "status": "loaded"}, {"id": "cedar-4b", "status": "unloaded"}]
    monkeypatch.setattr(chatkeys.llm, "models", lambda: models)
    monkeypatch.setattr(tailscale, "tailscale_info", lambda refresh=False: TS)
    monkeypatch.setattr(tailscale, "shares", lambda: [{"name": "dashboard", "on": True, "url": "https://box.example.ts.net:8090"}])
    monkeypatch.setattr(status, "cached_status", lambda: {"machine": {}, "services": [], "alerts": []})
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    yield type("Door", (), {"port": srv.server_address[1], "said": said, "asked": ChatServer.asked, "models": models})
    srv.shutdown()
    chat.shutdown()


def ask(door, method, path, key=None, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", door.port, timeout=5)
    h = {"Host": "127.0.0.1"} | ({"Authorization": f"Bearer {key}"} if key else {}) | (headers or {})
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse()
    data = r.read()
    try:
        return r.status, json.loads(data)
    except ValueError:
        return r.status, data.decode()


def make(name="phone app", daily=0) -> str:
    return chatkeys.key_create({"name": name, "daily": daily}, "test")["key"]


CHAT = {"model": "atlas-27b", "messages": [{"role": "user", "content": "hello"}]}


def test_a_key_is_random_shown_once_and_kept_only_as_a_hash(door):
    made = chatkeys.key_create({"name": "phone app"}, "test")
    key = made["key"]
    assert key.startswith("hkc_") and len(key) > 40 and "shown only once" in made["message"]
    assert make("laptop") != key
    saved = chatkeys._file().read_text()
    assert key not in saved and key[4:] not in saved and oct(chatkeys._file().stat().st_mode & 0o777) == "0o600"
    assert all(key not in text for text in door.said) and door.said[0] == "Made the chat API key 'phone app'"
    shown = chatkeys.view()
    assert (
        [k["name"] for k in shown["keys"]] == ["phone app", "laptop"] and key not in json.dumps(shown) and "hash" not in json.dumps(shown)
    )
    assert shown["address"] == {"local": f"http://127.0.0.1:{chatkeys.DASH_PORT}/v1", "tailscale": "https://box.example.ts.net:8090/v1"}
    for body, why in (
        ({"name": ""}, "give the key a name"),
        ({"name": "a/b"}, "give the key a name"),
        ({"name": "phone app"}, "already exists"),
        ({"name": "tablet", "daily": -5}, "daily limit"),
        ({"name": "tablet", "daily": "lots"}, "daily limit"),
    ):
        with pytest.raises(HikmaError, match=why):
            chatkeys.key_create(body, "test")


def test_without_a_good_key_nothing_is_passed_on(door):
    key = make()
    for given in (None, "hkc_" + "x" * 43, key[:-1], key + "x", key.upper()):
        code, d = ask(door, "POST", "/v1/chat/completions", given, CHAT)
        assert code == 401 and d["error"]["type"] == "invalid_api_key"
    code, d = ask(door, "GET", "/v1/models", headers={"Authorization": f"Basic {key}"})
    assert code == 401
    assert door.asked == []
    # the dashboard's own token does not open this door, and a chat key opens nothing else
    token = access.token_create({"name": "script", "role": "admin"}, "test")["token"]
    assert ask(door, "GET", "/v1/models", token)[0] == 401
    assert ask(door, "GET", "/api/status", key)[0] == 403 and ask(door, "GET", "/api/chat-keys", key)[0] == 403
    assert ask(door, "GET", "/api/status", token)[0] == 200
    # a request by another name of the machine is refused before the key is looked at
    assert ask(door, "GET", "/v1/models", key, headers={"Host": "evil.example"})[0] == 403


def test_a_request_with_a_key_reaches_the_chat_server_and_is_counted(door, capsys):
    key = make()
    code, d = ask(door, "GET", "/v1/models", key)
    assert code == 200 and [m["id"] for m in d["data"]] == ["atlas-27b", "cedar-4b"]
    code, d = ask(door, "POST", "/v1/chat/completions", key, CHAT)
    assert code == 200 and d["choices"][0]["message"]["content"] == "hi"
    method, path, body, headers = door.asked[-1]
    assert (method, path, body) == ("POST", "/v1/chat/completions", CHAT)
    assert "Authorization" not in headers  # the key stays at the door
    code, d = ask(door, "POST", "/v1/messages", key, {"messages": []})  # no model named: the loaded one
    assert code == 200 and door.asked[-1][2]["model"] == "atlas-27b"
    (k,) = chatkeys.view()["keys"]
    assert k["today"] == {"requests": 3, "tokens": 12 + 30 + 9 + 4} and k["used"] == {"requests": 3, "in": 21, "out": 34}
    assert k["last_used"] and chatkeys.used_today(k["id"]) == 55
    code, d = ask(door, "POST", "/v1/chat/completions", key, {**CHAT, "fail": True})
    assert code == 400 and d["error"]["message"] == "the context is too long"  # the chat server's own refusal, as it gave it
    assert key not in chatkeys._usage_file().read_text()
    logged = capsys.readouterr().err
    line = next(x for x in logged.splitlines() if "POST /v1/chat/completions" in x)
    assert "by=\"key 'phone app'\"" in line and "status=200" in line and key not in logged and key[4:20] not in logged


def stream(door, key, body):
    c = http.client.HTTPConnection("127.0.0.1", door.port, timeout=5)
    c.request("POST", "/v1/chat/completions", body=json.dumps(body), headers={"Host": "127.0.0.1", "Authorization": f"Bearer {key}"})
    r = c.getresponse()
    assert r.status == 200 and r.getheader("Content-Type") == "text/event-stream"
    events = [e for e in r.read().decode().split("\n\n") if e]
    assert events[-1] == "data: [DONE]"
    return [json.loads(e[5:]) for e in events[:-1]]


def test_a_streamed_answer_arrives_piece_by_piece_and_is_counted(door):
    key = make()
    got = stream(door, key, {**CHAT, "stream": True})
    assert "".join(p["choices"][0]["delta"].get("content", "") for p in got) == "one two three"
    assert all(p["choices"] for p in got)  # the counts were asked for on the way, and their piece is not passed back
    assert door.asked[-1][2]["stream_options"] == {"include_usage": True}
    assert chatkeys.view()["keys"][0]["used"] == {"requests": 1, "in": 7, "out": 3}
    asked_for = stream(door, key, {**CHAT, "stream": True, "stream_options": {"include_usage": True}})
    assert asked_for[-1] == {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}  # a client that asked gets it
    ChatServer.usage_as = "timings"  # a chat server that only sends its own timings
    stream(door, key, {**CHAT, "stream": True})
    assert chatkeys.view()["keys"][0]["used"] == {"requests": 3, "in": 21, "out": 9}


def test_only_the_chat_paths_and_only_a_loaded_model(door):
    key = make()
    for method, path in (("POST", "/v1/models/load"), ("GET", "/v1/chat/completions"), ("GET", "/v1/../slots"), ("POST", "/v1/files")):
        code, d = ask(door, method, path, key, CHAT if method == "POST" else None)
        assert code == 404 and "passes on only" in d["error"]["message"], path
    code, d = ask(door, "POST", "/v1/chat/completions", key, {**CHAT, "model": "cedar-4b"})
    assert code == 404 and d["error"]["type"] == "model_not_found" and "Loaded now: atlas-27b" in d["error"]["message"]
    assert ask(door, "POST", "/v1/chat/completions", key, {**CHAT, "model": "nobody"})[0] == 404
    c = http.client.HTTPConnection("127.0.0.1", door.port, timeout=5)
    c.request("POST", "/v1/chat/completions", body=b"[1, 2]", headers={"Host": "127.0.0.1", "Authorization": f"Bearer {key}"})
    assert c.getresponse().status == 400
    door.models[0]["status"] = "unloaded"
    code, d = ask(door, "POST", "/v1/chat/completions", key, CHAT)
    assert code == 503 and d["error"]["type"] == "no_model_loaded"
    door.models.clear()
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[1]["error"]["type"] == "server_not_running"
    assert door.asked == []  # none of these reached the chat server
    assert chatkeys.view()["keys"][0]["used"]["requests"] == 0


def test_a_key_can_be_switched_off_limited_and_removed(door):
    key, other = make("phone app", daily=50), make("laptop")
    kid = chatkeys.view()["keys"][0]["id"]
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[0] == 200  # 42 tokens: under the 50 of a day
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[0] == 200  # the limit is looked at before a request starts
    code, d = ask(door, "POST", "/v1/chat/completions", key, CHAT)
    assert code == 429 and d["error"]["type"] == "rate_limit_exceeded" and "its 50 tokens for today" in d["error"]["message"]
    assert ask(door, "POST", "/v1/chat/completions", other, CHAT)[0] == 200  # each key has its own count
    assert chatkeys.key_set({"id": kid, "daily": 0}, "test") == "Key 'phone app' has no daily limit now"
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[0] == 200
    assert chatkeys.key_set({"id": kid, "on": False}, "test") == "Key 'phone app' switched off"
    code, d = ask(door, "GET", "/v1/models", key)
    assert code == 403 and d["error"]["type"] == "key_switched_off"
    assert chatkeys.key_set({"id": kid, "on": False}, "test") == "Key 'phone app' is as it was"
    chatkeys.key_set({"id": kid, "on": True, "daily": 1000}, "test")
    assert ask(door, "GET", "/v1/models", key)[0] == 200 and chatkeys.view()["keys"][0]["daily"] == 1000
    assert kid in chatkeys._usage_file().read_text()
    assert chatkeys.key_remove({"id": kid}, "test") == "Key 'phone app' removed"
    assert kid not in chatkeys._usage_file().read_text()  # its count goes with it; the other key's stays
    assert chatkeys.view()["keys"][0]["used"]["requests"] == 1
    assert ask(door, "GET", "/v1/models", key)[0] == 401 and ask(door, "GET", "/v1/models", other)[0] == 200
    for body, why in (({"id": "nope", "on": True}, "no such key"), ({"id": kid}, "say what to change")):
        with pytest.raises(HikmaError, match=why):
            chatkeys.key_set(body, "test")
    with pytest.raises(HikmaError, match="no such key"):
        chatkeys.key_remove({"id": kid}, "test")
    assert "Chat API key 'phone app' switched off" in door.said and "Removed the chat API key 'phone app'" in door.said


def test_yesterdays_tokens_do_not_count_against_today_and_old_days_are_dropped(door):
    make("phone app", daily=10)
    kid = chatkeys.view()["keys"][0]["id"]
    now = 1_800_000_000
    chatkeys.count(kid, 400, 600, now - 86400)
    assert chatkeys.used_today(kid, now) == 0 and chatkeys.used_today(kid, now - 86400) == 1000
    for i in range(chatkeys.KEEP_DAYS + 20):
        chatkeys.count(kid, 1, 1, now - 86400 * (300 - i))
    assert len(json.loads(chatkeys._usage_file().read_text())) == chatkeys.KEEP_DAYS


def test_the_keys_are_an_admins_and_the_demo_shows_them(door):
    for name in ("chat-key-create", "chat-key-set", "chat-key-remove"):
        assert name in actions.ACTIONS and access.action_role(name) == "admin"
    assert access.route_role("/api/chat-keys") == "admin" and "/api/chat-keys" in actions.GET_ROUTES
    w = demo.World()
    shown = w.get("/api/chat-keys", {})
    assert len(shown["keys"]) == 3 and all("hash" not in k and k["used"]["requests"] >= 0 for k in shown["keys"])
    made = w.post("chat-key-create", {"name": "tablet", "daily": 5000})
    assert made["key"].startswith("hkc_demo") and [k["name"] for k in w.get("/api/chat-keys", {})["keys"]][-1] == "tablet"
    kid = w.get("/api/chat-keys", {})["keys"][-1]["id"]
    w.post("chat-key-set", {"id": kid, "on": False})
    assert w.get("/api/chat-keys", {})["keys"][-1]["on"] is False
    w.post("chat-key-remove", {"id": kid})
    assert len(w.get("/api/chat-keys", {})["keys"]) == 3


def test_the_command_line_makes_lists_and_stops_keys(door, monkeypatch, capsys):
    from hikma import cli

    def post(action, body, whole=False):  # the command line asks the dashboard service; here the action runs directly
        said = actions.ACTIONS[action](body, "hikma")
        return (
            ({"ok": True, **said} if isinstance(said, dict) else said) if whole else (said["message"] if isinstance(said, dict) else said)
        )

    monkeypatch.setattr(cli, "dash_post", post)
    assert cli.main(["chat-keys"]) == 0 and "No keys yet" in capsys.readouterr().out
    assert cli.main(["chat-key", "new", "phone app", "--daily", "5000"]) == 0
    out = capsys.readouterr().out
    key = next(line.strip() for line in out.splitlines() if line.strip().startswith("hkc_"))
    assert "shown only once" in out and "Address for apps: http://127.0.0.1:" in out
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[0] == 200
    assert cli.main(["chat-keys"]) == 0
    out = capsys.readouterr().out
    assert "on   phone app" in out and "42 of 5,000 tokens today" in out and "1 requests, 30 tokens written, 12 read" in out
    assert key not in out and "https://box.example.ts.net:8090/v1" in out
    assert cli.main(["chat-key", "off", "phone app"]) == 0 and ask(door, "GET", "/v1/models", key)[0] == 403
    assert cli.main(["chat-keys"]) == 0 and "OFF  phone app" in capsys.readouterr().out
    assert cli.main(["chat-key", "on", "phone app"]) == 0 and cli.main(["chat-key", "limit", "phone app", "0"]) == 0
    assert "tokens today, no limit" in "\n".join(chatkeys.report())
    assert cli.main(["chat-key", "off", "nobody"]) == 1 and "no key is called 'nobody'" in capsys.readouterr().err
    assert cli.main(["chat-key", "limit", "phone app"]) == 1 and cli.main(["chat-key", "new"]) == 1
    assert cli.main(["chat-key", "remove", "phone app"]) == 0 and ask(door, "GET", "/v1/models", key)[0] == 401


def test_an_answer_is_counted_before_it_is_sent(door, monkeypatch):
    key, sent = make(daily=40), []
    real = server.Handler.send

    def send(self, code, *more, **kw):
        sent.append((code, chatkeys.view()["keys"][0]["today"]))
        return real(self, code, *more, **kw)

    monkeypatch.setattr(server.Handler, "send", send)
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[0] == 200
    assert sent == [(200, {"requests": 1, "tokens": 42})], "once, and already there when the answer leaves"
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[0] == 429


def raw(door, text: bytes) -> tuple[int, str]:
    """A request written by hand, for what no proper client would send."""
    import socket

    with socket.create_connection(("127.0.0.1", door.port), timeout=5) as s:
        s.sendall(text)
        s.shutdown(socket.SHUT_WR)
        got = b""
        while chunk := s.recv(65536):
            got += chunk
    return int(got.split()[1]), got.partition(b"\r\n\r\n")[2].decode()


@pytest.mark.parametrize(
    "headers,body,code,kind",
    [
        ("", b"", 411, "length_required"),
        ("Content-Length: many\r\n", b"", 411, "length_required"),
        ("Content-Length: -1\r\n", b"{}", 400, "not a size"),
        ("Content-Length: 99000000\r\n", b"{}", 413, "request_too_large"),
        ("Content-Length: 3\r\n", b"{{{", 400, "not a JSON object"),
        ("Content-Length: 2\r\n", b"[]", 400, "not a JSON object"),
    ],
)
def test_a_request_without_a_proper_body_is_refused(door, headers, body, code, kind):
    head = f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {make()}\r\n{headers}Connection: close\r\n\r\n"
    got, said = raw(door, head.encode() + body)
    assert (got, kind in said) == (code, True), said
    assert door.asked == []


def test_the_limits_of_a_key_are_numbers_and_there_are_not_endless_keys(door, monkeypatch):
    for daily in ("lots", -1, 10**13):
        with pytest.raises(HikmaError, match="number of tokens"):
            make(daily=daily)
    make("one")
    with pytest.raises(HikmaError, match="already exists"):
        make("one")
    monkeypatch.setattr(chatkeys, "KEYS_MOST", 2)
    make("two")
    with pytest.raises(HikmaError, match="remove one first"):
        make("three")
    ids = {k["name"]: k["id"] for k in chatkeys.view()["keys"]}
    assert "limited to 50" in chatkeys.key_set({"id": ids["one"], "daily": 50, "on": True})
    chatkeys.key_set({"id": ids["one"], "daily": 50})  # nothing new
    chatkeys.count("someone removed meanwhile", 1, 1)
    chatkeys.count(ids["two"], 5, 5)
    used = chatkeys.view()["keys"][1]["last_used"]
    chatkeys.count(ids["two"], 5, 5)
    assert chatkeys.view()["keys"][1]["last_used"] == used, "written at most once a minute"
    chatkeys.key_remove({"id": ids["one"]})  # it was never used
    chatkeys.key_remove({"id": ids["two"]})
    assert "two" not in chatkeys._usage_file().read_text() and chatkeys.view()["keys"] == []


@pytest.mark.parametrize("asked,days", [({}, 30), (None, 30), ({"days": "7"}, 7), ({"days": "x"}, 30), ({"days": 9999}, 100)])
def test_the_days_of_the_key_list(door, asked, days):
    assert chatkeys.view(asked)["days"] == days


@pytest.mark.parametrize("shares", [[], [{"name": "chat", "on": True, "url": "x"}], [{"name": "dashboard", "on": False, "url": "x"}]])
def test_the_address_for_apps_is_the_local_one_when_nothing_is_shared(door, monkeypatch, shares):
    monkeypatch.setattr(tailscale, "shares", lambda: shares)
    assert chatkeys.view()["address"]["tailscale"] is None
    out = "\n".join(chatkeys.report())
    assert "http://127.0.0.1:" in out and "On this machine" not in out
    monkeypatch.setattr(tailscale, "tailscale_info", lambda refresh=False: {"dns": None})
    assert chatkeys.view()["address"]["tailscale"] is None


@pytest.mark.parametrize(
    "answer,counted",
    [
        ({"message": {"usage": {"input_tokens": 3}}}, [3, 0]),
        ({"message": {"role": "assistant"}, "response": {"usage": {"output_tokens": 4}}}, [0, 4]),
        ({"message": None, "response": {}, "usage": {"prompt_tokens": True, "completion_tokens": "9"}}, [0, 0]),
        ({"timings": {"prompt_n": 5, "predicted_n": False}}, [5, 0]),
        ({"timings": {"prompt_n": "5"}}, [0, 0]),
        (["not", "an", "object"], [0, 0]),
    ],
)
def test_tokens_are_counted_in_whatever_shape_they_come(answer, counted):
    seen = [0, 0]
    chatkeys._tokens(answer, seen)
    assert seen == counted


class Handler:
    """The little of a request handler that the door needs."""

    def __init__(self, path="/v1/models", key=""):
        self.path, self.headers, self.sent, self.close_connection = path, {"Authorization": f"Bearer {key}"}, [], False
        self.wfile = self
        self.out = b""

    def send(self, code, body, kind="application/json"):
        self.sent.append((code, body, kind))

    def send_response(self, code):
        self.sent.append(code)

    def send_header(self, *a):
        pass

    headers_common = end_headers = flush = lambda self: None

    def write(self, data):
        self.out += data


def test_a_stream_is_passed_on_whole_also_what_nobody_understands(door):
    import io

    last = b'{"choices": [], "usage": {"prompt_tokens": 2, "completion_tokens": 1}}'
    lines = b"event: ping\ndata: {broken\n\ndata: [1]\n\ndata: " + last + b"\n\ndata: [DONE]"
    for hide, kept in ((True, False), (False, True)):
        r, h, seen = io.BytesIO(lines), Handler(), [0, 0]
        r.status = 200
        chatkeys._pass_stream(h, r, hide, seen)
        assert (b"{broken" in h.out, b"[1]" in h.out, b"[DONE]" in h.out, b"usage" in h.out) == (True, True, True, kept)
        assert seen == [2, 1]


def test_the_counts_of_a_stream_are_asked_for(door):
    body = {"stream": True, "stream_options": "yes"}
    assert chatkeys._ask_for_counts(body, "/v1/chat/completions") is True and body["stream_options"] == {"include_usage": True}
    assert chatkeys._ask_for_counts({"stream": True, "stream_options": {"include_usage": True}}, "/v1/completions") is False
    assert chatkeys._ask_for_counts({"stream": True}, "/v1/messages") is False and chatkeys._ask_for_counts({}, "/v1/completions") is False


def test_a_chat_server_that_is_gone_and_a_client_that_leaves(door, monkeypatch):
    key = make()

    class Gone(Handler):
        def send(self, *a):
            raise BrokenPipeError

    h = Gone(key=key)
    chatkeys.door(h, "GET")
    assert h.close_connection and chatkeys.view()["keys"][0]["today"]["requests"] == 1, "what the chat server did is still counted"
    monkeypatch.setattr(chatkeys, "LLAMA", "http://127.0.0.1:9")
    h = Handler(key=key)
    chatkeys.door(h, "GET")
    assert h.sent[0][0] == 502 and chatkeys.view()["keys"][0]["today"]["requests"] == 1, "and what it never got is not"


def test_an_answer_that_is_not_json_is_passed_on(door, monkeypatch):
    monkeypatch.setattr(ChatServer, "do_GET", lambda self: self._send(200, b"plain words", "text/plain; charset=utf-8"))
    h = Handler(key=make())
    chatkeys.door(h, "GET")
    assert h.sent == [(200, b"plain words", "text/plain")]


def test_no_model_loaded_or_no_server_is_said(door, monkeypatch):
    key = make()
    assert ask(door, "POST", "/v1/chat/completions", key, {"model": "", "messages": []})[0] == 200
    assert door.asked[-1][2]["model"] == "atlas-27b"
    door.models[0]["status"] = "unloaded"
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[1]["error"]["code"] == "no_model_loaded"
    monkeypatch.setattr(chatkeys.llm, "models", lambda: None)
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[1]["error"]["code"] == "server_not_running"


def test_wrong_keys_wait_after_ten_and_a_right_one_does_not(door):
    key, saw = make(), []
    for _ in range(11):
        saw.append(ask(door, "GET", "/v1/models", "hkc_wrong")[0])
    assert saw == [401] * 9 + [429] * 2
    _, said = ask(door, "GET", "/v1/models", "hkc_wrong")
    assert "Too many wrong keys. Wait " in said["error"]["message"] and said["error"]["code"] == "rate_limit_exceeded"
    assert ask(door, "GET", "/v1/models", key)[0] == 200
    assert ask(door, "GET", "/v1/models")[0] == 401, "a request without any key is no guess"
    assert ask(door, "GET", "/v1/models", "hkc_wrong", headers={"X-Forwarded-For": "100.64.0.9"})[0] == 401, "somebody else"


def test_without_a_key_nobody_is_counted_as_guessing(door):
    assert {ask(door, "GET", "/v1/models")[0] for _ in range(12)} == {401}


def test_the_edges_of_a_daily_limit(door):
    assert chatkeys._limit(10**12) == 10**12 and chatkeys._limit(0) == 0
    with pytest.raises(HikmaError):
        chatkeys._limit(10**12 + 1)
    key = make("edge", daily=42)
    kid = chatkeys.view()["keys"][0]["id"]
    chatkeys.count(kid, 40, 1)
    assert ask(door, "GET", "/v1/models", key)[0] == 200, "41 of 42"
    chatkeys.count(kid, 0, 1)
    assert ask(door, "POST", "/v1/chat/completions", key, CHAT)[0] == 429
    assert "42 tokens a day" in door.said[0]


def test_what_was_changed_is_said_in_words(door):
    make()
    kid = chatkeys.view()["keys"][0]["id"]
    assert chatkeys.key_set({"id": kid, "on": True, "daily": 0}) == "Key 'phone app' is as it was"
    assert chatkeys.key_set({"id": kid, "on": False}) == "Key 'phone app' switched off"
    assert chatkeys.key_set({"id": kid, "on": True, "daily": 1000}) == "Key 'phone app' switched on and limited to 1,000 tokens a day"
    assert chatkeys.key_set({"id": kid, "daily": 0}) == "Key 'phone app' has no daily limit now"
    assert len(door.said) == 4, "what changed nothing is not in the activity"


def test_the_days_and_the_minute_that_a_count_belongs_to(door):
    make()
    kid = chatkeys.view()["keys"][0]["id"]
    now = chatkeys.time.time()
    k = chatkeys.view()["keys"][0]
    assert k["today"] == {"requests": 0, "tokens": 0} and k["on"] is True and k["daily"] == 0 and len(kid) == 8
    chatkeys.count(kid, 1, 2, now - 86400)
    chatkeys.count(kid, 10, 20, now)
    assert chatkeys.view({"days": 1})["keys"][0]["used"] == {"requests": 1, "in": 10, "out": 20}
    two = chatkeys.view({"days": 2})["keys"][0]
    assert two["used"] == {"requests": 2, "in": 11, "out": 22} and two["today"] == {"requests": 1, "tokens": 30}
    chatkeys.count(kid, 0, 0, now + 60)
    assert chatkeys.view()["keys"][0]["last_used"] == now
    chatkeys.count(kid, 0, 0, now + 60.5)
    assert chatkeys.view()["keys"][0]["last_used"] == now + 60.5


def test_a_removed_key_has_no_older_version_and_counts_have_one(door):
    make()
    kid = chatkeys.view()["keys"][0]["id"]
    chatkeys.count(kid, 1, 1)
    chatkeys.count(kid, 1, 1)
    chatkeys.key_remove({"id": kid})
    folder = chatkeys._file().parent
    assert not (folder / "chat-keys.json.bak").exists() and (folder / "chat-key-usage.json.bak").exists()


def test_the_report_names_both_addresses(door):
    assert chatkeys.report()[:2] == [
        "Address for apps: https://box.example.ts.net:8090/v1",
        f"On this machine:  http://127.0.0.1:{chatkeys.DASH_PORT}/v1",
    ]


def test_a_stream_comes_at_once_and_with_the_headers_that_keep_it_so(door):
    c = http.client.HTTPConnection("127.0.0.1", door.port, timeout=5)
    c.request(
        "POST", "/v1/chat/completions", json.dumps({**CHAT, "stream": True}), {"Host": "127.0.0.1", "Authorization": f"Bearer {make()}"}
    )
    r = c.getresponse()
    assert r.getheader("X-Accel-Buffering") == "no" and r.getheader("Cache-Control") == "no-store" and r.getheader("X-Content-Type-Options")
    assert r.read().endswith(b"data: [DONE]\n\n")
    sent = door.asked[0]
    assert sent[3]["Content-Type"] == "application/json" and "Authorization" not in sent[3]
    ask(door, "GET", "/v1/models", make("second"))
    assert door.asked[-1][0] == "GET" and "Content-Type" not in door.asked[-1][3] and "Content-Length" not in door.asked[-1][3]


def test_the_size_of_a_request_has_an_edge(monkeypatch):
    monkeypatch.setattr(chatkeys, "BODY_MOST", 20)

    def body(text, length=None):
        h = type(
            "H", (), {"headers": {"Content-Length": str(len(text) if length is None else length)}, "rfile": __import__("io").BytesIO(text)}
        )
        return chatkeys._body(h)

    assert body(b'{"a": "1234567890"}') == {"a": "1234567890"} and body(b'{"a": "12345678901"}') and body(b"") == {}
    for text, length, code in ((b'{"a": "123456789012"}', None, 413), (b"{}", -1, 400)):
        with pytest.raises(chatkeys._Refused) as e:
            body(text, length)
        assert e.value.args[0] == code
