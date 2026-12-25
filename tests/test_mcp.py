"""`hikma mcp`: the dashboard as tools for an AI session."""

import io
import json

import pytest

from hikma import mcp


@pytest.fixture
def dash(monkeypatch):
    """A dashboard that answers from a table and remembers what it was asked."""
    asked = []
    table = {
        "status": {
            "mode": "chat",
            "machine": {"ram": {"total": 128 * 2**30, "used": 64 * 2**30}, "secret": "left out"},
            "services": [{"name": "chat", "state": "active", "sub": "running", "pid": 5}],
            "models": [{"id": "small", "name": "Small", "status": "loaded", "ctx": 8192}, {"id": "big", "status": "unloaded"}],
            "comfy": {"up": True, "running": 0, "log": "left out"},
            "gpu": {"claim": None, "using": [], "free": True},
            "events": ["left out"],
        },
        "gpu": {"claim": None, "using": [], "free": True},
        "gpu-claim": {"ok": True, "message": "The GPU is booked", "id": "c1", "until": 5.0},
        "gpu-release": {"ok": True, "message": "The GPU is free to book again"},
        "mode": {"ok": False, "error": "The GPU is booked by tests until 20:20.", "booked": True},
        "tool-run": {"ok": True, "message": "Idea to film started", "id": "r1"},
        "now": {"job": None, "recent": ["long"], "slow": []},
    }

    def call(path, body=None, timeout=60):
        asked.append((path, body))
        return dict(table.get(path.split("?")[0], {"ok": False, "error": "no such route"}))

    monkeypatch.setattr(mcp, "call", call)
    monkeypatch.setattr(mcp, "_me", {"claim": None, "tag": "ab12"})
    monkeypatch.delenv("HIKMA_MCP_NAME", raising=False)
    return type("Dash", (), {"asked": asked, "table": table})


def ask(method, params=None, mid=1):
    return mcp.answer({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})


def use(name, args=None):
    r = ask("tools/call", {"name": name, "arguments": args or {}})["result"]
    return json.loads(r["content"][0]["text"]), r["isError"]


def test_the_handshake_and_the_list_of_tools():
    r = ask("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "x"}})["result"]
    assert r["protocolVersion"] == "2025-03-26" and r["capabilities"] == {"tools": {}} and r["serverInfo"]["name"] == "hikma"
    assert ask("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == mcp.VERSIONS[0]
    assert mcp.answer({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None  # nothing to answer
    assert ask("ping")["result"] == {}
    assert ask("resources/list")["error"]["code"] == -32601
    tools = {t["name"]: t for t in ask("tools/list")["result"]["tools"]}
    assert {"status", "now", "gpu", "gpu_wait", "gpu_claim", "gpu_release", "tool_run", "mode", "model"} <= set(tools)
    for t in tools.values():
        assert t["inputSchema"]["type"] == "object" and t["description"] and "fn" not in t
        json.dumps(t)
    assert tools["status"]["annotations"]["readOnlyHint"] is True and tools["mode"]["annotations"]["destructiveHint"] is True
    assert tools["gpu_claim"]["annotations"] == {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}
    assert ask("tools/call", {"name": "format-disk"})["error"]["code"] == -32602


def test_status_is_a_short_summary(dash):
    d, err = use("status")
    assert not err and d["mode"] == "chat" and d["memory_gib"] == {"total": 128.0, "used": 64.0}
    assert d["chat_models"] == [{"id": "small", "name": "Small", "status": "loaded", "ctx": 8192}]
    assert d["services"] == [{"name": "chat", "state": "active", "sub": "running"}] and "log" not in d["comfy"] and "events" not in d
    assert use("now")[0] == {"job": None, "slow": []}


def test_a_booking_made_here_goes_with_the_actions_that_follow(dash):
    d, err = use("gpu_claim", {"minutes": 45, "why": "benchmarks"})
    assert not err and d["id"] == "c1" and "gpu_release" in d["note"]
    assert dash.asked[-1] == ("gpu-claim", {"minutes": 45, "why": "benchmarks", "as": "AI session ab12"})
    use("tool_run", {"tool": "film", "values": {"idea": "a kite"}, "queue": True, "nonsense": 1})
    assert dash.asked[-1] == ("tool-run", {"tool": "film", "values": {"idea": "a kite"}, "queue": True, "claim": "c1"})
    use("gpu_release")
    assert dash.asked[-1] == ("gpu-release", {"id": "c1", "as": "AI session ab12", "claim": "c1"}) and mcp._me["claim"] is None


def test_anyway_is_never_sent_unless_asked_and_a_refusal_says_what_to_do(dash):
    d, err = use("mode", {"mode": "video"})
    assert err and d["booked"] and "ask the user" in d["what_to_do"] and dash.asked[-1] == ("mode", {"mode": "video"})
    use("mode", {"mode": "video", "over": "yes"})  # only a plain true counts
    assert "over" not in dash.asked[-1][1]
    use("mode", {"mode": "video", "over": True})
    assert dash.asked[-1] == ("mode", {"mode": "video", "over": True})


def test_waiting_for_the_gpu(dash):
    assert use("gpu_wait")[0] == {"free": True, "booked_by_you": False}
    dash.table["gpu"] = {"claim": {"id": "c9", "by": "tests", "until": 99.0}, "using": [{"text": "a ComfyUI job"}], "free": False}
    d = mcp.t_wait({"minutes": 0}, sleep=lambda s: None)
    assert d == {"free": False, "booked_by": "tests", "until": 99.0, "using": [{"text": "a ComfyUI job"}]}
    mcp._me["claim"] = "c9"  # its own booking does not make it wait
    dash.table["gpu"]["using"] = []
    assert mcp.t_wait({"minutes": 0}) == {"free": True, "booked_by_you": True}


def test_a_tool_always_answers(dash, monkeypatch):
    d, err = use("ledger", {"n": "many"})
    assert err and d["error"].startswith("ValueError")
    monkeypatch.setitem(dash.table, "checks", {"checks": ["x" * 40_000]})
    r = ask("tools/call", {"name": "checks"})["result"]
    assert len(r["content"][0]["text"]) < mcp.LONGEST + 40 and r["content"][0]["text"].endswith("(cut: ask for less)")


def test_one_message_a_line_in_and_out(dash):
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        "",
        "not json",
        json.dumps([1, 2]),
        json.dumps({"jsonrpc": "2.0", "id": "a", "method": "tools/call", "params": {"name": "gpu"}}),
    ]
    out = io.StringIO()
    assert mcp.serve(io.StringIO("\n".join(lines) + "\n"), out) == 0
    got = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [g.get("id") for g in got] == [1, None, None, "a"] and got[1]["error"]["code"] == -32700 and got[2]["error"]["code"] == -32600
    assert json.loads(got[3]["result"]["content"][0]["text"])["free"] is True


def test_requests_carry_the_sessions_name_and_a_token_when_given(monkeypatch):
    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": true}'

    def urlopen(req, timeout=60):
        seen.update(url=req.full_url, headers=dict(req.header_items()), data=req.data)
        return Reply()

    monkeypatch.setattr(mcp.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("HIKMA_URL", "http://example.ts.net:8090/")
    monkeypatch.setenv("HIKMA_TOKEN", "abc")
    monkeypatch.setenv("HIKMA_MCP_NAME", "Model <setup>")
    assert mcp.call("gpu-claim", {"minutes": 5}) == {"ok": True}
    assert seen["url"] == "http://example.ts.net:8090/api/gpu-claim" and json.loads(seen["data"]) == {"minutes": 5}
    assert (
        seen["headers"]["X-hikma-client"] == "Model setup"
        and seen["headers"]["Authorization"] == "Bearer abc"
        and seen["headers"]["X-hikma"] == "1"
    )

    def down(req, timeout=60):
        raise OSError("refused")

    monkeypatch.setattr(mcp.urllib.request, "urlopen", down)
    assert "not reachable" in mcp.call("status")["error"]
