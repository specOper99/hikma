"""The Now answer puts everything that runs in one place, and says what slows it down."""

import pytest

from hikma import ledger, now, slow, studio

GIB = 2**30


def quiet(kind):
    return {}


def test_nothing_slow_means_no_reasons():
    s = {
        "machine": {"gpu": {"temp": 60}, "cpu": {"temp": 70}, "ram": {"total": 100 * GIB, "used": 40 * GIB}, "power_profile": "performance"}
    }
    assert slow.reasons({**s, "comfy": {"running": 1}}, press=quiet) == []
    assert slow.reasons({}, press=quiet) == []


def test_each_cause_gets_its_own_line():
    s = {
        "machine": {"gpu": {"temp": 97}, "cpu": {"temp": 99}, "ram": {"total": 120 * GIB, "used": 117 * GIB}, "power_profile": "balanced"},
        "comfy": {"running": 1},
        "chat_jobs": [{"model": "small", "name": "Small", "speed": 20.0, "decoded": 300}],
        "models": [{"id": "small", "speed": 61.5}],
        "ups": {"status": "on battery"},
    }
    press = lambda kind: {"memory": {"some": 12.0, "full": 3.0}, "cpu": {"some": 44.0}, "io": {"some": 30.0, "full": 20.0}}[kind]
    got = {r["key"]: r["text"] for r in slow.reasons(s, {"now": 150.0, "usual": 98.0}, press=press)}
    assert list(got) == ["steps", "chat-speed", "both", "memory", "heat", "profile", "cpu", "disk", "battery"]
    assert "takes 150 s" in got["steps"] and "took 98 s" in got["steps"]
    assert "20 tokens a second. It usually writes 62" in got["chat-speed"]
    assert "12% of the last ten seconds. Only 3 GiB is free" in got["memory"]
    assert "processor is at 99°C" in got["heat"] and "profile is balanced" in got["profile"]


def test_a_job_that_keeps_its_usual_pace_is_not_called_slow():
    s = {
        "machine": {"power_profile": "performance"},
        "comfy": {"running": 1},
        "chat_jobs": [{"model": "small", "speed": 55.0, "decoded": 300}],
    }
    s["models"] = [{"id": "small", "speed": 61.5}]
    keys = [r["key"] for r in slow.reasons(s, {"now": 105.0, "usual": 98.0}, press=quiet)]
    assert keys == ["both"]  # only that the two share the GPU
    s["chat_jobs"][0].update(speed=10.0, decoded=5)  # the first tokens say nothing about speed
    assert "chat-speed" not in [r["key"] for r in slow.reasons(s, press=quiet)]


def test_a_busy_disk_on_the_machine_that_runs_the_tests_changes_nothing(monkeypatch):
    """`reasons` once kept the real reader from the moment it was defined, so a busy disk on the test machine failed the Now page's test."""
    s = {"machine": {"power_profile": "performance"}, "comfy": {"running": 1}}
    monkeypatch.setattr(slow, "pressure", lambda kind: {"some": 90.0, "full": 90.0})
    assert [r["key"] for r in slow.reasons(s)] == ["memory", "cpu", "disk"]
    monkeypatch.setattr(slow, "pressure", quiet)
    assert slow.reasons(s) == []


def test_pressure_is_read_from_the_kernel(monkeypatch):
    text = "some avg10=4.25 avg60=1.00 avg300=0.10 total=123\nfull avg10=0.50 avg60=0.00 avg300=0.00 total=45\n"
    monkeypatch.setattr(slow, "read", lambda path, default=None: text if path.endswith("/memory") else "")
    assert slow.pressure("memory") == {"some": 4.25, "full": 0.5} and slow.pressure("io") == {}


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "FILE", tmp_path / "ledger.json")
    monkeypatch.setitem(ledger._mem, "rows", None)
    monkeypatch.setitem(ledger._clock, "last", None)
    ledger._live.clear()
    monkeypatch.setattr(studio, "held_view", lambda: [{"id": "h1", "title": "Lighthouse", "due": 5000.0, "added": 1.0, "count": 1}])
    monkeypatch.setattr(slow, "pressure", quiet)
    monkeypatch.setattr(now.settings, "settings", lambda: {"energy_price": 0.2})
    return ledger


def test_everything_that_runs_is_in_one_answer_with_its_cost_and_its_usual_time(book):
    for i, took in enumerate([500, 600, 700]):  # three earlier runs of the same workflow, and of the tool
        book.finished(f"comfy:old{i}", {"kind": "comfy", "name": "abc123", "ok": True, "took": took, "step_s": 98.0}, now=i)
        book.finished(f"tool:old{i}", {"kind": "tool", "name": "sharpen", "label": "Sharpen", "ok": True, "took": took * 4}, now=i)
    for i in range(41):  # the running job has been followed for 200 s; its steps take 40 s
        book.tick({"comfy:j1": {"held": 36 * GIB, "step": i // 8}, "tool:r1": {"held": 36 * GIB}}, 72.0, 70 * GIB, now=1000 + i * 5)
    s = {
        "comfy": {"running": 1, "job_id": "j1", "model": "WAN21", "progress": {"step": 5, "total": 6, "eta": 40}, "elapsed": 200},
        "comfy_jobs": {
            "jobs": [
                {"id": "j1", "state": "running", "sig": "abc123", "kind": "video", "models": ["wan"], "output": "video/talk"},
                {"id": "j2", "state": "queued", "sig": "zzz", "kind": "image", "models": ["krea"], "output": None},
            ]
        },
        "tools": {
            "running": [
                {"id": "r1", "tool": "sharpen", "label": "Sharpen", "gpu": True, "started": 1000.0, "progress": 40, "text": "Piece 2"}
            ]
        },
        "tasks": [{"id": "t1", "status": "running", "title": "Download"}, {"id": "t0", "status": "done"}],
        "chat_jobs": [],
        "machine": {"gpu": {"power": 72.0}, "ram": {"total": 122 * GIB, "used": 52 * GIB}, "power_profile": "performance"},
        "gpu": {"claim": None, "using": [], "free": False},
        "gpu_breakdown": [{"label": "ComfyUI", "bytes": 36 * GIB}],
    }
    v = now.view(s, now=1200.0)
    j = v["job"]
    assert j["label"] == "talk (video)" and j["elapsed"] == 200 and j["of_tool"] and j["progress"]["step"] == 5
    assert j["usual"]["took"] == 600 and j["left"] == 400 and j["peak"] == 36 * GIB and j["wh"] == pytest.approx(72 * 200 / 3600, abs=0.01)
    assert j["step_s"] == 40.0 and v["slow"] == []  # faster than the 98 s of before: not slow
    t = v["tools"][0]
    assert t["usual"]["took"] == 2400 and t["left"] == 2200 and t["free_low"] == 70 * GIB and t["label"] == "Sharpen"
    assert [w["kind"] for w in v["waiting"]] == ["comfy", "held"] and v["waiting"][0]["label"] == "krea (image)"
    assert [x["id"] for x in v["tasks"]] == ["t1"] and v["watts"] == 72.0 and v["price"] == 0.2
    assert v["memory"]["owners"][0]["label"] == "ComfyUI" and len(v["recent"]) == 6


def test_an_idle_machine_gives_an_empty_answer(book):
    v = now.view({"comfy": {"up": True}, "machine": {}}, now=10.0)
    assert v["job"] is None and v["tools"] == [] and v["chat"] == [] and v["tasks"] == [] and v["slow"] == [] and v["recent"] == []
    assert [w["kind"] for w in v["waiting"]] == ["held"]
