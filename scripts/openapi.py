#!/usr/bin/env python3
"""docs/openapi.json: the API as OpenAPI 3.1, for generators, clients and tests.

    python3 scripts/openapi.py          write it
    python3 scripts/openapi.py --check  fail when it is out of date, or when an answer no longer has what it promised

Routes, roles, parameters and bodies come from the tables in the code. What a route answers is learned from the demo,
which answers every route like the real dashboard, and is only ever added to: a field that is in the file is a promise
(docs/compatibility.md). To take one out on purpose, take it out of the file by hand, and say so in the changelog.
"""

import json
import os
import re
import sys
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/openapi.json"
sys.path.insert(0, str(ROOT / "src"))

DEEP = 5
NAME = re.compile(r"[a-z_][a-z0-9_]{0,30}")
ORDER = ["null", "boolean", "number", "string", "array", "object"]
# objects whose names are data (a model's id, a day), and not fields; by the name of the field that holds them
MAPS = {"keys", "models", "notes", "texts", "numbers", "values", "days", "hidden", "kinds", "templates", "names", "marks", "words", "theme"}
MAPS |= {"services", "limits", "totals", "used", "by_model", "files", "uptime", "tok", "sizes", "answers", "tools"}
STREAMS = {"/api/output", "/api/thumb", "/api/tool-sound"}  # answers with a file


def learn(value, field="", depth=0) -> dict:
    """The shape of an answer."""
    if value is None:
        return {"type": ["null"]}
    if isinstance(value, bool):
        return {"type": ["boolean"]}
    if isinstance(value, int | float):
        return {"type": ["number"]}
    if isinstance(value, str):
        return {"type": ["string"]}
    if depth >= DEEP:
        return {"type": ["array" if isinstance(value, list) else "object"]}
    if isinstance(value, list | tuple):
        out: dict = {"type": ["array"]}
        for x in value[:200]:
            out["items"] = join(out.get("items"), learn(x, "", depth + 1))
        return out
    if field in MAPS or any(not NAME.fullmatch(str(k)) for k in value):
        out = {"type": ["object"]}
        for x in value.values():
            out["additionalProperties"] = join(out.get("additionalProperties"), learn(x, "", depth + 1))
        return out
    props = {k: learn(v, k, depth + 1) for k, v in sorted(value.items())}
    return {"type": ["object"], "properties": props, "required": sorted(props)}


def join(a, b):
    """What holds for both. A field that only one of them has is no longer one that is always there."""
    if not a or not b:
        return a or b
    out: dict = {"type": sorted({*a["type"], *b["type"]}, key=ORDER.index)}
    for k in ("items", "additionalProperties"):
        if k in a or k in b:
            out[k] = join(a.get(k), b.get(k))
    objects = [x for x in (a, b) if "object" in x["type"]]
    if any("properties" in x for x in objects):
        names = sorted({n for x in objects for n in x.get("properties", {})})
        out["properties"] = {n: join(a.get("properties", {}).get(n), b.get("properties", {}).get(n)) for n in names}
        must = set.intersection(*(set(x.get("required", [])) for x in objects))
        out |= {"required": sorted(must)} if must else {}
    return out


def broken(value, shape, at="") -> list[str]:
    """Where an answer is not what the file says. A field that the file does not have is no fault: it is new."""
    if not shape or shape["type"] == ["null"]:  # so far it was only ever empty: what it holds is new
        return []
    kind = learn(value, depth=DEEP)["type"][0]
    if kind not in shape["type"]:
        return [f"{at or 'the answer'} is {kind}, the file says {' or '.join(shape['type'])}"]
    out = []
    if kind == "array":
        for x in value[:200]:
            out += broken(x, shape.get("items"), at + "[]")
    elif kind == "object":
        known = shape.get("properties", {})
        out += [f"{at}.{k} is gone" for k in shape.get("required", []) if k not in value]
        for k, v in value.items():
            out += broken(v, known.get(k) or shape.get("additionalProperties"), f"{at}.{k}")
    return sorted(set(out))


def said_before() -> dict:
    return json.loads(FILE.read_text())["paths"] if FILE.exists() else {}


CLOCKS = [1798452000 + h * 3600 + m * 60 for h, m in ((0, 0), (5, 7), (9, 31), (14, 2), (21, 44))]  # fixed, so that every run sees the same
BUSY = [
    ("gpu-claim", {"minutes": 30, "why": "a test", "as": "someone"}),
    ("mute", {"hours": 2}),
    ("create", {"template": "", "count": 3}),
    ("create-later", {"template": "", "at": "23:59"}),
    ("tool-run", {"tool": "film", "values": {"idea": "a lighthouse"}, "queue": True}),
    ("updates-check", {}),
    ("schedule-save", {"item": {"action": "mode", "body": {"mode": "video"}, "time": "01:00", "days": [0], "enabled": True}}),
]


def worlds():
    """The invented server at rest and with much going on, at some hours of a day that never changes."""
    from hikma import demo

    os.environ["TZ"] = "UTC"
    time.tzset()
    for clock in CLOCKS:
        for later, posts in ((0, []), (5, BUSY), (90, BUSY)):
            with mock.patch("time.time", lambda t=clock: t):
                w = demo.World()
                first = sample(w, "/api/create-fit", "template!")
                for name, body in posts:
                    w.post(name, {**body, "template": first} if "template" in body else body)
            with mock.patch("time.time", lambda t=clock + later: t):
                yield w


def sample(world, path: str, field: str) -> str:
    if path == "/api/media-info":
        return world.get("/api/gallery", {})["items"][0]["rel"]
    if path == "/api/create-fit":
        got = world.get("/api/templates", {})
        return (got if isinstance(got, list) else got["items"])[0]["id"]
    return "ar" if field == "lang!" else "example/model"


def answers(before: dict) -> tuple[dict, list[str]]:
    """The shape of every read route's answer: what the file has, with what the demo answers now. And what broke."""
    from hikma import accepts

    shapes: dict = {}
    faults = []
    old = {
        path: (((before.get(path) or {}).get("get") or {}).get("responses", {}).get("200", {}).get("content") or {})
        .get("application/json", {})
        .get("schema")
        for path in routes()
        if path not in STREAMS
    }
    for world in worlds():
        for path, said in old.items():
            must = {k[:-1]: sample(world, path, k) for k in accepts.QUERIES.get(path, {}) if k.endswith("!")}
            got = json.loads(json.dumps(world.get(path, must)))
            faults += [f"{path}: {f}" for f in broken(got, said)]
            shapes[path] = join(shapes.get(path, said), learn(got))
    return shapes, sorted(set(faults))


def routes() -> list[str]:
    from hikma import actions, server

    return sorted(r for r in {*actions.GET_ROUTES, *server.OWN_ROUTES} if r.startswith("/api/"))


def render(shapes: dict) -> dict:
    from hikma import __version__, accepts, access, actions

    help_get = {k[4:].split("?")[0]: v for k, v in actions.API_HELP.items() if k.startswith("GET ")}
    refuse = {str(c): {"$ref": f"#/components/responses/{n}"} for c, n in ((400, "Refused"), (403, "Role"))}
    paths: dict = {}
    for path in routes():
        media = {"application/octet-stream": {}} if path in STREAMS else {"application/json": {"schema": shapes[path]}}
        params = [
            {
                "name": k.rstrip("!"),
                "in": "query",
                "required": k.endswith("!"),
                "schema": {x: y for x, y in v.items() if x != "description"},
            }
            | ({"description": v["description"]} if v.get("description") else {})
            for k, v in accepts.QUERIES.get(path, {}).items()
        ]
        paths.setdefault(path, {})["get"] = {
            "operationId": "get-" + path.removeprefix("/api/").replace("/", "-"),
            "summary": help_get[path],
            "x-role": access.route_role(path),
            **({"parameters": params} if params else {}),
            **({"deprecated": True} if path in accepts.DEPRECATED else {}),
            "responses": {
                "200": {"description": "the answer", "content": media},
                **refuse,
                "404": {"$ref": "#/components/responses/Refused"},
            },
        }
    for name, shape in sorted(accepts.BODIES.items()):
        path = f"/api/{name}"
        ok = {"text/event-stream": {}} if name == "chat-stream" else {"application/json": {"schema": {"$ref": "#/components/schemas/Done"}}}
        paths.setdefault(path, {})["post"] = {
            "operationId": name,
            "summary": shape.get("description") or name.replace("-", " "),
            "x-role": "operator" if name == "chat-stream" else access.action_role(name),
            "requestBody": {"required": bool(shape.get("required")), "content": {"application/json": {"schema": shape}}},
            "responses": {"200": {"description": "done, or started", "content": ok}, **refuse},
        }
    paths["/api/tool-upload"] = {
        "post": {
            "operationId": "tool-upload",
            "summary": "the file itself is the body; answers with the id for a file field",
            "x-role": access.action_role("tool-upload"),
            "parameters": [{"name": "name", "in": "query", "required": True, "schema": {"type": "string"}}],
            "requestBody": {"required": True, "content": {"application/octet-stream": {}}},
            "responses": {
                "200": {"description": "the upload", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Done"}}}},
                **refuse,
            },
        }
    }
    problem = {
        "type": "object",
        "required": ["ok", "error", "code"],
        "properties": {
            "ok": {"const": False},
            "error": {"type": "string", "description": "a sentence for people; its wording may change"},
            "code": {"type": "string", "description": "for programs; stays as it is"},
            "hint": {"type": "string", "description": "what to do next"},
            "page": {"type": "string", "description": "the page of the dashboard to do it on"},
        },
    }
    done = {
        "type": "object",
        "required": ["ok"],
        "properties": {
            "ok": {"const": True},
            "message": {"type": "string"},
            "undo": {"type": "string", "description": "send it to /api/undo to take this back"},
        },
    }
    says = {"application/json": {"schema": {"$ref": "#/components/schemas/Problem"}}}
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Hikma",
            "version": __version__,
            "summary": "A dashboard for a local AI server",
            "description": "Generated by scripts/openapi.py. What may change and what may not: docs/compatibility.md.",
            "license": {"name": "MIT", "identifier": "MIT"},
        },
        "servers": [{"url": "http://127.0.0.1:8090"}],
        "security": [{"token": []}, {}],
        "paths": dict(sorted(paths.items())),
        "components": {
            "securitySchemes": {"token": {"type": "http", "scheme": "bearer", "description": "hk_…, from System, Access"}},
            "schemas": {"Problem": problem, "Done": done},
            "responses": {
                "Refused": {"description": "refused, with the reason and the next step", "content": says},
                "Role": {"description": "not from here, or not with this role", "content": says},
            },
        },
    }


def main() -> int:
    before = said_before()
    shapes, faults = answers(before)
    text = json.dumps(render(shapes), indent=1, ensure_ascii=False) + "\n"
    if "--check" not in sys.argv and not faults:
        FILE.write_text(text)
        print(f"docs/openapi.json written: {len(before)} -> {len(json.loads(text)['paths'])} paths, {len(text) // 1024} KB")
        return 0
    if not faults and text != FILE.read_text():
        faults = ["docs/openapi.json is out of date: run python3 scripts/openapi.py"]
    print("\n".join(faults) or "docs/openapi.json is up to date, and every answer is as it says")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
