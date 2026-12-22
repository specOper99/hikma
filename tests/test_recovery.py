"""After a sudden stop: remembering the model and the queue, and bringing them back."""

import json

import pytest

from hikma import blackbox, recovery, settings, ups
from hikma.util import HikmaError

GRAPH = {"3": {"class_type": "KSampler", "inputs": {"seed": 7, "steps": 8}}}


@pytest.fixture
def box(tmp_data, monkeypatch):
    monkeypatch.setattr(blackbox, "DATA", tmp_data)
    monkeypatch.setattr(recovery, "DATA", tmp_data)
    monkeypatch.setattr(ups, "MARKER", tmp_data / "blackbox" / "power-shutdown")
    blackbox.folder().mkdir()
    sent, logged = [], []
    monkeypatch.setattr(recovery, "http", lambda url, data=None, timeout=3: sent.append(data) or {"prompt_id": f"new{len(sent)}"})
    monkeypatch.setattr(recovery.events, "log_event", lambda kind, text, source, meta=None: logged.append((kind, text)))
    monkeypatch.setattr(blackbox, "wait_for_network", lambda longest=0: None)
    monkeypatch.setattr(blackbox, "uptime", lambda: 60.0)
    return {"dir": blackbox.folder(), "sent": sent, "logged": logged}


def _latest(model="loaded", comfy_up=True):
    return {"models": [{"id": "a", "status": model}, {"id": "b", "status": "unloaded"}], "comfy": {"up": comfy_up}}


def _queue():
    return {"queue_running": [[2, "j2", GRAPH]], "queue_pending": [[5, "j5", GRAPH], [3, "j3", GRAPH]]}


def test_snapshot_holds_the_model_and_the_unfinished_jobs_in_order():
    s = recovery.snapshot(_latest(), _queue())
    assert s["model"] == "a"
    assert [(j["id"], j["state"]) for j in s["jobs"]] == [("j2", "running"), ("j3", "queued"), ("j5", "queued")]
    assert recovery.snapshot(_latest("sleeping"), {})["model"] == "a", "a sleeping model is still the one in use"
    assert recovery.snapshot(_latest("unloaded"), {}) == {"model": None, "jobs": []}


def test_a_server_that_is_not_answering_does_not_erase_what_is_remembered():
    last = recovery.snapshot(_latest(), _queue())
    assert recovery.snapshot({"models": None, "comfy": {"up": False}}, {}, last) == last
    assert recovery.snapshot(_latest(), None, last)["jobs"] == last["jobs"], "ComfyUI did not answer the queue request"


@pytest.mark.parametrize(
    "before,live,want",
    [
        ({"model": "b", "jobs": []}, "a", {"load": "b"}),
        ({"model": "a", "jobs": []}, "a", {}),
        ({"model": None, "jobs": [1]}, "a", {"unload": "a"}),  # it was making video: free the memory again
        ({"model": None, "jobs": []}, "a", {}),
        ({"model": "gone", "jobs": []}, "a", {}),  # the preset was removed meanwhile
    ],
)
def test_plan_brings_back_the_same_model(before, live, want):
    assert recovery.plan(before, live, {"a", "b"}) == want


def test_start_sets_aside_what_the_previous_run_left(box, monkeypatch):
    monkeypatch.setattr(blackbox, "boot_id", lambda: "now")
    monkeypatch.setattr(recovery.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: None})())
    recovery._save("state.json", {"boot": "before", "model": "a", "jobs": []})
    recovery.start()
    assert json.loads((box["dir"] / "previous.json").read_text())["boot"] == "before"
    assert oct((box["dir"] / "previous.json").stat().st_mode)[-3:] == "600", "job graphs hold prompts"
    recovery._save("state.json", {"boot": "now", "model": "b", "jobs": []})
    recovery.start()
    assert json.loads((box["dir"] / "previous.json").read_text())["boot"] == "before", "a restart of the dashboard changes nothing"


def _cut_off(n=2):
    recovery._save(
        "interrupted.json", {"boot": "p", "t": 5, "jobs": [{"id": f"j{i}", "state": "queued", "graph": GRAPH} for i in range(n)]}
    )


def test_cut_off_jobs_are_listed_without_their_graphs_and_run_again_with_the_same_seed(box):
    assert recovery.pending() is None
    _cut_off()
    p = recovery.pending()
    assert [j["id"] for j in p["jobs"]] == ["j0", "j1"] and p["jobs"][0]["seed"] == 7 and "graph" not in p["jobs"][0]
    assert recovery.rerun({"ids": ["j1"]}) == "Queued 1 job again"
    assert box["sent"] == [{"prompt": GRAPH, "client_id": "hikma"}]
    assert [j["id"] for j in recovery.pending()["jobs"]] == ["j0"]
    recovery.rerun({})
    assert recovery.pending() is None
    with pytest.raises(HikmaError):
        recovery.rerun({})


def test_jobs_comfyui_refuses_stay_on_the_list(box, monkeypatch):
    _cut_off(3)
    answers = iter([{"prompt_id": "x"}, None])
    monkeypatch.setattr(recovery, "http", lambda *a, **k: next(answers))
    with pytest.raises(HikmaError, match="not running"):
        recovery.rerun({})
    assert [j["id"] for j in recovery.pending()["jobs"]] == ["j1", "j2"]
    assert recovery.dismiss({}) == "Dismissed" and recovery.pending() is None


def _stopped(box, monkeypatch, cause="power", jobs=1, **cfg):
    recovery._save("previous.json", {"boot": "p", "t": 5, "model": "a", "jobs": [{"id": "j0", "state": "running", "graph": GRAPH}] * jobs})
    report = {"id": "p", "ended": 1_800_000_000, "verdict": {"cause": cause, "title": "Power was cut"}}
    monkeypatch.setattr(blackbox, "crashes", lambda fresh=False: {"reports": [report]})
    monkeypatch.setattr(recovery, "_restore_model", lambda before: ["Loaded Model A again."])
    monkeypatch.setattr(recovery.comfy, "comfy", lambda: {"up": True})
    monkeypatch.setattr(settings, "recovery", lambda: {"restore": True, "rerun": False, **cfg})
    recovery.check_last_stop([{"id": "now", "clean": None}, {"id": "p", "clean": False, "last": 1_800_000_000}])
    return box["logged"][-1][1] if box["logged"] else None


def test_one_alert_says_what_happened_and_what_was_restored(box, monkeypatch):
    text = _stopped(box, monkeypatch)
    assert "stopped without shutting down" in text and "Power was cut." in text
    assert "Loaded Model A again." in text and "1 job was cut off: run it again" in text
    assert box["sent"] == [], "jobs wait for a person unless asked otherwise"
    assert recovery.pending()["jobs"][0]["id"] == "j0"
    box["logged"].clear()
    recovery.check_last_stop([{"id": "now", "clean": None}, {"id": "p", "clean": False, "last": 0}])
    assert box["logged"] == [], "told once per stop"


def test_nothing_happens_after_a_normal_shutdown(box):
    recovery.check_last_stop([{"id": "now", "clean": None}, {"id": "p", "clean": True, "last": 0}])
    recovery.check_last_stop([{"id": "now", "clean": None}])
    assert box["logged"] == []


def test_jobs_start_again_by_themselves_when_asked_but_never_twice(box, monkeypatch):
    text = _stopped(box, monkeypatch, rerun=True)
    assert "Queued 1 job again automatically." in text and len(box["sent"]) == 1
    (recovery.DATA / "unclean-reported").unlink()
    text = _stopped(box, monkeypatch, rerun=True)
    assert "already started again once" in text and len(box["sent"]) == 1, "the job itself may be what stops the machine"


def test_jobs_do_not_start_again_after_a_stop_that_was_not_a_power_loss(box, monkeypatch):
    text = _stopped(box, monkeypatch, cause="memory", rerun=True)
    assert "run it again from the Overview page" in text and box["sent"] == []


def test_a_shutdown_on_ups_battery_is_followed_by_the_same_recovery(box, monkeypatch):
    ups.MARKER.write_text("p")
    recovery._save("previous.json", {"boot": "p", "t": 5, "model": "a", "jobs": []})
    monkeypatch.setattr(blackbox, "crashes", lambda fresh=False: {"reports": []})
    monkeypatch.setattr(recovery, "_restore_model", lambda before: ["Loaded Model A again."])
    recovery.check_last_stop([{"id": "now", "clean": None}, {"id": "p", "clean": True, "last": 1_800_000_000}])
    assert box["logged"][-1][1].startswith("Back on after the power cut. The computer shut itself down on UPS battery")
    assert "Loaded Model A again." in box["logged"][-1][1]


def test_recovery_settings(tmp_data, monkeypatch):
    monkeypatch.setattr(settings.events, "log_event", lambda *a, **k: None)
    assert settings.recovery() == {"restore": True, "rerun": False} and settings.ups_minutes() == 3
    settings.settings_set({"recovery": {"rerun": True}, "ups_minutes": 0})
    assert settings.recovery() == {"restore": True, "rerun": True} and settings.ups_minutes() == 0
    with pytest.raises(HikmaError):
        settings.settings_set({"ups_minutes": 500})


def test_the_model_is_loaded_again_only_after_the_startup_model_has_finished_loading(monkeypatch):
    """Seen after a real power cut: the chat server refuses a load ("model limit reached") while its own startup model loads."""
    states = iter([None, [{"id": "start", "status": "loading"}, {"id": "a", "status": "unloaded"}]])
    done = [{"id": "start", "status": "loaded"}, {"id": "a", "status": "unloaded"}]
    asked, calls = [], []
    monkeypatch.setattr(recovery.time, "sleep", lambda s: asked.append(s))
    monkeypatch.setattr(recovery.llm, "models", lambda: next(states, done))
    monkeypatch.setattr(recovery.llm, "model_label", lambda m: f"Model {m.upper()}")
    monkeypatch.setattr(recovery.llm, "model_action", lambda model, action, source: calls.append((model, action, len(asked))))
    assert recovery._restore_model({"model": "a"}) == ["Loaded Model A again."]
    assert calls == [("a", "load", 2)], "waited through 'not answering' and 'loading' before asking"


def test_a_refused_load_is_reported_in_plain_words(monkeypatch):
    monkeypatch.setattr(recovery.llm, "models", lambda: [{"id": "b", "status": "loaded"}, {"id": "a", "status": "unloaded"}])
    monkeypatch.setattr(recovery.llm, "model_label", lambda m: f"Model {m.upper()}")

    def refuse(model, action, source):
        raise HikmaError("load a failed: model limit reached, try again later")

    monkeypatch.setattr(recovery.llm, "model_action", refuse)
    assert recovery._restore_model({"model": "a"}) == ["Could not load Model A again: load a failed: model limit reached, try again later."]
