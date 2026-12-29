"""Roles and API tokens, checked through the real HTTP server."""

import http.client
import json
import threading

import pytest

from hikma import access, actions, server, status, tailscale

TS = {"dns": "box.tail1234.ts.net", "owner": "owner@example.com"}
STATUS = {"machine": {}, "services": [], "alerts": [], "notify": {"enabled": True, "topic": "secret-topic", "subscribe_url": "x"}}


@pytest.fixture
def srv(tmp_data, monkeypatch):
    monkeypatch.setattr(access, "DATA", tmp_data)
    monkeypatch.setattr(tailscale, "tailscale_info", lambda refresh=False: TS)
    monkeypatch.setattr(status, "cached_status", lambda: STATUS)
    monkeypatch.setattr(access, "ACCESS_USERS", {"friend@example.com": "viewer", "helper@example.com": "operator"})
    monkeypatch.setattr(access.events, "log_event", lambda *a, **k: None)
    calls = []
    # two harmless actions to see which requests get through
    monkeypatch.setitem(actions.ACTIONS, "test-op", lambda b, src: calls.append(("op", src)) or "done")
    access.OPERATOR_ACTIONS.add("test-op")
    monkeypatch.setitem(actions.ACTIONS, "test-admin", lambda b, src: calls.append(("admin", src)) or "done")
    s = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()
    yield s.server_address[1], calls
    s.shutdown()
    access.OPERATOR_ACTIONS.discard("test-op")


def req(port, method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, body=body, headers={"Host": "127.0.0.1"} | (headers or {}))
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"null")


def as_user(login):
    return {"Host": TS["dns"], "X-Forwarded-For": "100.64.0.9", "Tailscale-User-Login": login}


BROWSER = {"X-Hikma": "1", "Origin": "http://127.0.0.1:8090"}


def test_roles_rank():
    assert access.allows("admin", "operator") and access.allows("operator", "viewer")
    assert not access.allows("viewer", "operator") and not access.allows(None, "viewer")
    assert access.user_role("owner@example.com", "owner@example.com") == "admin"
    assert access.user_role("stranger@example.com", "owner@example.com") is None


def test_viewer_can_look_but_not_act(srv):
    port, calls = srv
    code, body = req(port, "GET", "/api/status", as_user("friend@example.com"))
    assert code == 200 and body["me"]["role"] == "viewer"
    assert "topic" not in body["notify"], "secrets are hidden from viewers"
    assert req(port, "GET", "/api/backup", as_user("friend@example.com"))[0] == 403
    assert req(port, "POST", "/api/test-op", {**as_user("friend@example.com"), **BROWSER}, "{}")[0] == 403
    assert calls == []


def test_operator_runs_everyday_actions_only(srv):
    port, calls = srv
    assert req(port, "POST", "/api/test-op", {**as_user("helper@example.com"), **BROWSER}, "{}")[0] == 200
    assert req(port, "POST", "/api/test-admin", {**as_user("helper@example.com"), **BROWSER}, "{}")[0] == 403
    assert [c[0] for c in calls] == ["op"]
    assert "helper@example.com" in calls[0][1], "the activity log records who did it"


def test_owner_and_local_are_admins(srv):
    port, calls = srv
    assert calls == []
    assert req(port, "POST", "/api/test-admin", {**as_user("owner@example.com"), **BROWSER}, "{}")[0] == 200
    assert req(port, "POST", "/api/test-admin", BROWSER, "{}")[0] == 200
    code, body = req(port, "GET", "/api/status")
    assert code == 200 and body["notify"]["topic"] == "secret-topic"


def test_strangers_get_nothing(srv):
    port, _ = srv
    assert req(port, "GET", "/api/status", as_user("stranger@example.com"))[0] == 403


def test_token_lifecycle(srv, tmp_data):
    port, calls = srv
    made = access.token_create({"name": "home assistant", "role": "operator"})
    token = made["token"]
    assert token.startswith("hk_") and token not in (tmp_data / "tokens.json").read_text(), "only a hash is stored"
    auth = {"Authorization": f"Bearer {token}"}
    # tokens need no browser header: they are never sent automatically by a browser
    assert req(port, "POST", "/api/test-op", auth, "{}")[0] == 200
    assert req(port, "POST", "/api/test-admin", auth, "{}")[0] == 403
    assert "token home assistant" in calls[0][1]
    assert req(port, "GET", "/api/status", {"Authorization": "Bearer hk_wrong"})[0] == 403
    tid = access.tokens()[0]["id"]
    access.token_revoke({"id": tid})
    assert req(port, "POST", "/api/test-op", auth, "{}")[0] == 403


@pytest.mark.parametrize("body", [{"name": "", "role": "viewer"}, {"name": "x", "role": "root"}, {"name": "bad/name", "role": "viewer"}])
def test_token_create_refuses_bad_input(tmp_data, monkeypatch, body):
    monkeypatch.setattr(access, "DATA", tmp_data)
    with pytest.raises(access.HikmaError):
        access.token_create(body)


def test_an_operator_cannot_force_past_the_memory_check_or_run_an_admins_schedule(srv):
    port, calls = srv
    helper = {**as_user("helper@example.com"), **BROWSER}
    code, body = req(port, "POST", "/api/test-op", helper, '{"force": true}')
    assert code == 403 and "admin" in body["error"] and calls == []
    assert req(port, "POST", "/api/test-op", {**as_user("owner@example.com"), **BROWSER}, '{"force": true}')[0] == 200
    assert access.action_role("schedule-run") == "admin"  # a scheduled item may be a restart or an update


def test_lists_that_show_other_people_or_the_owners_account_need_more_than_viewer(srv):
    port, _calls = srv
    for path in ("/api/processes", "/api/sessions", "/api/hf/search?q=x", "/api/hf/files?repo=a/b"):
        assert req(port, "GET", path, as_user("friend@example.com"))[0] == 403, path
    assert access.route_role("/api/processes") == "operator" and access.route_role("/api/hf/search") == "admin"


def test_who_is_who(monkeypatch):
    monkeypatch.setattr(access, "ACCESS_USERS", {"a@example.com": "viewer", "b@example.com": "king"})
    assert access.user_role("owner@example.com", "owner@example.com") == "admin"
    assert access.user_role("a@example.com", "owner@example.com") == "viewer"
    assert access.user_role("a@example.com", None) == "viewer"
    assert access.user_role("b@example.com", None) is None, "a role that does not exist is none"
    assert access.user_role("", None) is None and access.user_role("c@example.com", "owner@example.com") is None
    assert access.rank(None) == -1 and not access.allows(None, "viewer") and access.allows("admin", "operator")


def test_tokens_have_their_own_names_and_only_the_named_one_goes(tmp_data, monkeypatch):
    monkeypatch.setattr(access, "DATA", tmp_data)
    monkeypatch.setattr(access.events, "log_event", lambda *a, **k: None)
    one, two = (access.token_create({"name": n, "role": "viewer"})["token"] for n in ("one", "two"))
    with pytest.raises(access.HikmaError, match="already exists"):
        access.token_create({"name": "two", "role": "admin"})
    for header in (None, "", "Basic abc", "Bearer ", "Bearer hk_no"):
        assert access.token_identity(header) is None
    assert access.token_identity(f"Bearer {two}") == {"role": "viewer", "who": "token two"}
    used = access.tokens()[1]["last_used"]
    access.token_identity(f"Bearer {two}")
    assert used and access.tokens()[1]["last_used"] == used, "written at most once a minute"
    with pytest.raises(access.HikmaError, match="no such token"):
        access.token_revoke({"id": "nothing"})
    access.token_revoke({"id": access.tokens()[1]["id"]})
    assert access.token_identity(f"Bearer {one}") and access.token_identity(f"Bearer {two}") is None
    assert [t["name"] for t in access.summary()["tokens"]] == ["one"]


def test_the_phone_alert_address_is_only_for_admins():
    full = {"notify": {"topic": "secret", "deep_link": "x", "enabled": True}, "a": 1}
    assert access.redact(full, "admin") is full and access.redact({"a": 1}, "viewer") == {"a": 1}
    assert access.redact(full, "operator") == {"notify": {"enabled": True}, "a": 1} and full["notify"]["topic"] == "secret"
    assert access.redact({"notify": None}, "viewer") == {"notify": {}}


@pytest.fixture
def counts(monkeypatch):
    """Counting by a clock that the test sets, with what was written to the log and to the activity."""
    now, said, logged = [1000.0], [], []
    monkeypatch.setattr(access.time, "time", lambda: now[0])
    monkeypatch.setattr(access.events, "log_event", lambda kind, text, source, meta=None: said.append((kind, text, source)))
    monkeypatch.setattr(access.log, "warning", lambda part, msg, **f: logged.append((msg, f["source"])))
    return type("Counts", (), {"now": now, "said": said, "logged": logged})


def test_ten_wrong_tokens_within_a_minute_make_their_sender_wait(counts):
    waits = []
    for i in range(10):
        counts.now[0] = 1000.0 + i
        waits.append(access.wrong("100.64.0.9"))
    assert waits == [0] * 9 + [52], "the tenth waits until the first is a minute old"
    assert counts.said == [("error", "Somebody sent 10 wrong tokens within a minute", "100.64.0.9")]
    assert counts.logged == [("a wrong token was refused", "100.64.0.9")], "one line, not ten"
    assert access.wrong("100.64.0.10", "chat key") == 0, "somebody else does not wait"
    assert counts.logged[-1] == ("a wrong chat key was refused", "100.64.0.10")
    access.wrong("100.64.0.9")
    assert len(counts.said) == 1, "the owner is told once"


def test_wrong_tokens_are_forgotten_after_a_minute(counts):
    for _ in range(9):
        access.wrong("a")
    counts.now[0] += 60
    assert access.wrong("a") == 0 and len(access._wrong["a"]) == 1
    counts.now[0] += 60.5
    access.wrong("b")
    assert set(access._wrong) == {"b"}


def test_wrong_tokens_from_countless_places_do_not_fill_the_memory(counts):
    for i in range(1000):
        access.wrong(f"place {i}")
    assert len(access._wrong) == 1000 and "others" not in access._wrong
    access.wrong("place 5")
    assert len(access._wrong["place 5"]) == 2, "a known place goes on being counted by itself"
    access.wrong("one more")
    assert len(access._wrong["others"]) == 1 and "one more" not in access._wrong


@pytest.mark.parametrize(("method", "most"), [("POST", 120), ("GET", 3000)])
def test_a_program_that_asks_without_end_waits_for_the_next_minute(counts, method, most):
    counts.now[0] = 1210.0  # ten seconds into a minute
    assert [access.too_many("me", method) for _ in range(most)] == [0] * most
    assert counts.logged == []
    assert [access.too_many("me", method) for _ in range(2)] == [51, 51]
    assert counts.logged == [(f"more than {most} requests within a minute; the next ones wait", "me")]
    assert access.too_many("you", method) == 0
    counts.now[0] = 1260.0
    assert access.too_many("me", method) == 0 and set(access._asked) == {("me", method)}


def test_what_a_viewer_may_do_too():
    assert {n: access.action_role(n) for n in ("prefs", "page-error", "mode", "token-create")} == {
        "prefs": "viewer", "page-error": "viewer", "mode": "operator", "token-create": "admin",
    }  # fmt: skip


def test_what_is_kept_of_a_token_and_what_is_said(tmp_data, monkeypatch, counts):
    monkeypatch.setattr(access, "DATA", tmp_data)
    made = access.token_create({"name": " " + "n" * 60 + "cut off", "role": "viewer"}, "me")
    assert len(made["token"]) == 3 + 43
    [t] = access.tokens()
    assert t == {"id": t["id"], "name": "n" * 60, "role": "viewer", "created": 1000.0, "last_used": None} and len(t["id"]) == 8
    header = "Bearer " + made["token"]
    for later, kept in ((0, 1000.0), (60, 1000.0), (60.5, 1060.5)):  # written once a minute, not at every request
        counts.now[0] = 1000.0 + later
        assert access.token_identity(header) == {"role": "viewer", "who": "token " + "n" * 60}
        assert access.tokens()[0]["last_used"] == kept
    assert access.token_revoke({"id": t["id"]}, "me") == f"Token '{'n' * 60}' revoked"
    assert [x[1:] for x in counts.said] == [(f"Created API token '{'n' * 60}' (viewer)", "me"), (f"Revoked API token '{'n' * 60}'", "me")]
    assert access.token_identity(header) is None and not list(tmp_data.glob("tokens.json.bak")), "no older version could bring it back"
