"""What the API accepts, and what it promises to answer: every route, with requests that fit and requests that do not."""

import copy
import http.client
import importlib.util
import json
import random
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from hikma import accepts, actions, demo, server
from hikma.accepts import BODIES, QUERIES, fault
from test_properties import ROUNDS, SEED, thing, word

ROOT = Path(__file__).resolve().parents[1]


def example(shape, r=None, full=False):
    """A value that fits: the least that is asked for, or with `full` every field."""
    kinds = shape["type"] if isinstance(shape["type"], list) else [shape["type"]]
    kind = kinds[0]
    if kind == "object":
        names = shape.get("properties", {})
        return {k: example(v, r, full) for k, v in names.items() if k in shape.get("required", []) or (full and k not in accepts.BOOKING)}
    if kind == "array":
        return [example(shape["items"], r, full)] if full else []
    if kind == "string":
        return shape["enum"][0] if "enum" in shape else "07:30" if "pattern" in shape else "x"
    return {"number": max(1, shape.get("minimum", 1)), "boolean": True, "null": None}[kind]


@pytest.mark.parametrize("name", sorted(BODIES))
def test_a_request_that_fits_is_let_through_and_one_that_does_not_is_named(name):
    shape = BODIES[name]
    for full in (False, True):
        assert fault(example(shape, full=full), shape) is None
    whole = example(shape, full=True)
    assert fault(whole | {"nmae": 1}, shape).startswith('unknown field "nmae"')
    for k in shape.get("required", []):
        assert fault({x: v for x, v in whole.items() if x != k}, shape) == f"missing: {k}"
    for k in whole:
        wrong = {"a": "list"} if not isinstance(whole[k], dict) else ["a list"]
        assert f'"{k}" must be' in fault(whole | {k: wrong}, shape)


def test_every_action_and_every_parameter_is_in_the_table():
    assert set(BODIES) == {*actions.ACTIONS, "chat-stream", "prefs"}
    routes = {*actions.GET_ROUTES, *server.OWN_ROUTES}
    assert set(QUERIES) <= routes
    for key in actions.API_HELP:  # what the help shows after the question mark
        verb, _, path = key.partition(" ")
        route, _, query = path.partition("?")
        if verb == "GET" and query:
            assert {x.split("=")[0] for x in query.split("&")} <= {k.rstrip("!") for k in QUERIES[route]}, key


def test_the_help_names_no_field_that_would_be_refused():
    for key, said in actions.API_HELP.items():
        name = key.removeprefix("POST /api/")
        if name in BODIES and isinstance(said, dict):
            fields = {k for k in said if k.isidentifier() and k != "_"}
            assert fields <= set(BODIES[name]["properties"]), key


@pytest.mark.parametrize(
    "value,shape,said",
    [
        ("30", accepts.number(1, 60), None),  # as a form or a shell script sends it
        ("61", accepts.number(1, 60), '"x" must be at most 60'),
        (0, accepts.number(1, 60), '"x" must be at least 1'),
        (True, accepts.number(), '"x" must be a number'),
        (float("nan"), accepts.number(), '"x" must be a number'),
        ("9" * 400, accepts.number(), '"x" must be a number'),
        ("false", accepts.yes(), '"x" must be true or false'),
        ("down", accepts.one_of("start", "stop"), '"x" must be one of start, stop'),
        ("abcd", accepts.text(3), '"x" is too long: at most 3 characters'),
        ("7.30", accepts.CLOCK, '"x" is not written as expected: HH:MM'),
        ([1, 2], accepts.many(accepts.number(), 1), '"x" is too long: at most 1'),
        ([1, "b"], accepts.many(accepts.number()), '"x[1]" must be a number'),
        ({"a": {"b": 1}}, accepts.free("", accepts.free("", accepts.yes())), '"x.a.b" must be true or false'),
        (None, accepts.maybe(accepts.text()), None),
        (None, accepts.text(), '"x" must be text'),
    ],
)
def test_what_is_said_about_a_wrong_value(value, shape, said):
    assert fault(value, shape, "x") == said


def test_no_value_at_all_breaks_the_check():
    r = random.Random(SEED)
    for _ in range(ROUNDS * 3):
        name = r.choice(sorted(BODIES))
        body = example(BODIES[name], full=r.random() < 0.5)
        for _ in range(r.randint(1, 3)):
            body[r.choice([*body, word(r)])] = thing(r)
        assert isinstance(fault(body, BODIES[name]), str | None), (SEED, name, body)


@pytest.fixture(scope="module")
def port():
    class Quiet(demo.DemoHandler):
        world = demo.World()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def ask(port, method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    c.request(method, path, body=None if body is None else json.dumps(body), headers={"X-Hikma": "1"})
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def test_generated_requests_never_break_the_server(port):
    """A right or a wrong request gets an answer, in one of the two shapes; never an error of the server's own."""
    r = random.Random(SEED)
    for name in sorted(BODIES):
        if name == "chat-stream":
            continue
        for wrong in (False, True):
            body = copy.deepcopy(example(BODIES[name], full=True))
            if wrong:
                body[r.choice(sorted(body) or ["x"])] = thing(r)
            code, _, said = ask(port, "POST", f"/api/{name}", body)
            said = json.loads(said)
            assert code in (200, 400), (name, body, said)
            assert (said["ok"] is True) if code == 200 else (said["ok"] is False and said["error"] and said["code"]), (name, said)


def test_every_read_route_answers_and_refuses_what_it_does_not_know(port):
    for path in sorted({*actions.GET_ROUTES, *server.OWN_ROUTES}):
        if not path.startswith("/api/"):
            continue
        code, _, said = ask(port, "GET", path + "?no-such-thing=1")
        assert (code == 400 and "no-such-thing" in json.loads(said)["error"]) or "missing" in json.loads(said)["error"], path
    code, _, said = ask(port, "GET", "/api/events?n=many")
    assert code == 400 and json.loads(said)["error"] == '"n" must be a number'


def test_a_route_that_will_go_says_so(port, monkeypatch):
    monkeypatch.setitem(accepts.DEPRECATED, "/api/tasks", (1798452000, "/api/now"))
    _, headers, _ = ask(port, "GET", "/api/tasks")
    assert headers["Deprecation"] == "@1798452000" and headers["Link"] == '</api/now>; rel="successor-version"'
    assert "Deprecation" not in ask(port, "GET", "/api/now")[1]


# ---------- docs/openapi.json: the promise ----------


@pytest.fixture(scope="module")
def openapi():
    spec = importlib.util.spec_from_file_location("openapi_script", ROOT / "scripts/openapi.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_openapi_is_current_and_every_answer_is_as_it_says(openapi):
    before = openapi.said_before()
    shapes, faults = openapi.answers(before)
    assert not faults
    assert openapi.render(shapes) == json.loads((ROOT / "docs/openapi.json").read_text()), "run: python3 scripts/openapi.py"


def test_a_field_that_goes_or_changes_its_kind_is_a_broken_promise(openapi):
    old = openapi.learn({"a": 1, "list": [{"b": "x"}, {"b": "y", "c": None}]})
    assert openapi.broken({"a": 2, "list": [{"b": "z", "new": 1}], "more": 1}, old) == []
    assert openapi.broken({"list": []}, old) == [".a is gone"]
    assert openapi.broken({"a": "2", "list": [{}]}, old) == [".a is string, the file says number", ".list[].b is gone"]
    assert openapi.broken({"a": 1, "list": [{"b": "x", "c": 5}]}, old) == []  # it was only ever empty
