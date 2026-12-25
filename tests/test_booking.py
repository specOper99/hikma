"""Booking the GPU: one claim that everything started through Hikma respects, and that ends by itself."""

import json
import time

import pytest

from hikma import booking, cli, comfy, llm, modes, ops, services, studio, tools
from hikma.util import HikmaError


@pytest.fixture
def gpu(tmp_path, monkeypatch):
    monkeypatch.setattr(booking, "FILE", tmp_path / "gpu-claim.json")
    said = []
    monkeypatch.setattr(booking.events, "log_event", lambda kind, text, source="hikma", extra=None: said.append(text))
    booking.allow()
    yield said
    booking.allow()


def test_a_booking_stands_until_its_time_and_names_its_holder(gpu):
    assert booking.claim() is None and booking.standing() is None
    d = booking.gpu_claim({"minutes": 35, "why": "upscaling   tests", "as": "model setup"}, "hikma (Claude session)")
    c = booking.claim()
    assert c["id"] == d["id"] and c["by"] == "model setup" and c["why"] == "upscaling tests"
    assert (
        "booked by model setup until" in d["message"]
        and "for upscaling tests" in d["message"]
        and gpu[-1].startswith("GPU booked by model setup")
    )
    assert booking.standing().startswith("the GPU is booked by model setup until")
    assert booking.claim(now=time.time() + 36 * 60) is None  # it ends at its time by itself
    with pytest.raises(HikmaError, match="1 to 720 minutes"):
        booking.gpu_claim({"minutes": 0}, "x")
    with pytest.raises(HikmaError, match="must be a number"):
        booking.gpu_claim({"minutes": "soon"}, "x")
    booking.FILE.write_text("not json")
    assert booking.claim() is None


def test_only_one_holder_at_a_time_and_the_same_holder_moves_the_end(gpu):
    first = booking.gpu_claim({"minutes": 10, "as": "tests", "why": "benchmarks"}, "a")
    with pytest.raises(booking.Booked, match=r"already booked by tests until .* for benchmarks"):
        booking.gpu_claim({"minutes": 5, "as": "someone else"}, "b")
    again = booking.gpu_claim({"minutes": 60, "as": "tests"}, "a")
    assert again["id"] == first["id"] and again["until"] > first["until"] and booking.claim()["why"] == "benchmarks"
    taken = booking.gpu_claim({"minutes": 5, "as": "someone else", "over": True}, "b")
    assert taken["id"] != first["id"] and "taken over from tests" in gpu[-1]
    with pytest.raises(booking.Booked, match="Only its holder"):
        booking.gpu_release({}, "a stranger")
    assert booking.gpu_release({"id": taken["id"]}, "anyone") == "The GPU is free to book again" and booking.claim() is None
    assert booking.gpu_release({}, "x") == "The GPU is not booked"
    booking.gpu_claim({"minutes": 5}, "dashboard (phone)")
    assert booking.gpu_release({}, "dashboard (phone)")  # the name it was booked under is enough


def test_what_takes_the_gpu_is_refused_for_others_and_passes_for_the_holder_or_anyway(gpu):
    d = booking.gpu_claim({"minutes": 30, "as": "tests"}, "a")
    with pytest.raises(booking.Booked, match="Queuing a job would get in its way"):
        booking.check("Queuing a job", "dashboard (phone)")
    with booking.allowing({"claim": d["id"]}):
        booking.check("Queuing a job", "a")  # the holder
        assert booking.passes(booking.claim()) and not booking.over()
    with booking.allowing({"over": True}):
        booking.check("Queuing a job", "dashboard (phone)")
        assert booking.over()
    assert gpu[-1].startswith("Queuing a job although the GPU is booked by tests")
    with pytest.raises(booking.Booked):  # the allowance ended with the request
        booking.check("Queuing a job", "dashboard (phone)")
    with booking.allowing({"claim": "wrong"}), pytest.raises(booking.Booked):
        booking.check("Queuing a job", "x")


def test_modes_models_jobs_services_and_schedules_ask_the_booking(gpu, monkeypatch):
    booking.gpu_claim({"minutes": 30, "as": "tests"}, "a")
    ms = [{"id": "small", "status": "loaded", "name": "Small"}]
    monkeypatch.setattr(llm, "models", lambda: ms)
    for call in (
        lambda: modes.mode("video", "x"),
        lambda: llm.model_action("small", "unload", "x"),
        lambda: services.service_action("comfyui", "restart", "x"),
        lambda: services.service_action("all", "stop", "x"),
        lambda: studio.speedtest({"model": "small"}, "x"),
    ):
        with pytest.raises(booking.Booked):
            call()
    with pytest.raises(HikmaError, match="mode must be"):
        modes.mode("party", "x")
    monkeypatch.setattr(ops.status, "cached_status", lambda: {"comfy": {}, "chat_jobs": []})
    assert ops._busy().startswith("the GPU is booked by tests")
    monkeypatch.setattr(comfy, "comfy", lambda: {"up": True, "running": 0, "pending": 0})
    with pytest.raises(booking.Booked, match="Freeing ComfyUI's memory"):
        comfy.comfy_free("x")


def test_a_model_that_is_answering_is_not_taken_away_without_a_word(gpu, monkeypatch):
    ms = [{"id": "small", "status": "loaded", "name": "Small"}, {"id": "big", "status": "unloaded", "name": "Big"}]
    monkeypatch.setattr(llm, "models", lambda: ms)
    monkeypatch.setattr(llm, "memory_plan", lambda model, ms=None: {"ok": True})
    monkeypatch.setattr(llm, "chat_jobs", lambda live: [{"model": "small"}])
    posted = []
    monkeypatch.setattr(llm, "http", lambda url, data=None, timeout=3: posted.append(url) or {"success": True})
    monkeypatch.setattr(llm.status, "note_action", lambda key: None)
    monkeypatch.setattr(llm.events, "log_event", lambda *a, **k: None)
    with pytest.raises(booking.InUse, match=r"is answering a request right now.*unload it anyway"):
        llm.model_action("small", "unload", "x")
    with pytest.raises(booking.InUse, match="in its place anyway"):
        llm.model_action("big", "load", "x")
    assert not posted
    with booking.allowing({"over": True}):
        llm.model_action("small", "unload", "x")
    assert posted[-1].endswith("/models/unload")
    monkeypatch.setattr(llm, "chat_jobs", lambda live: [])
    llm.model_action("small", "unload", "x")  # nobody is talking to it


def test_the_view_says_who_uses_the_gpu(gpu):
    s = {
        "comfy": {"running": 1, "pending": 2, "model": "WAN21", "progress": {"step": 3, "total": 6}},
        "tools": {"running": [{"label": "Sharpen a video", "gpu": True}, {"label": "Minutes", "gpu": False}]},
        "chat_jobs": [{"name": "Small", "model": "small"}],
        "chat_recent": [{"t": time.time() - 125}],
        "machine": {"ram": {"total": 100, "used": 40}},
    }
    v = booking.view(s)
    assert [u["text"] for u in v["using"]] == [
        "a ComfyUI job (WAN21), step 3 of 6",
        "2 queued ComfyUI jobs",
        "the tool Sharpen a video",
        "a chat request to Small",
    ]
    assert not v["free"] and v["claim"] is None and 120 <= v["chat_idle"] <= 130 and v["ram_free"] == 60
    idle = booking.view({"comfy": {"up": True}, "machine": {}})
    assert idle["free"] and idle["using"] == [] and idle["chat_idle"] is None
    booking.gpu_claim({"minutes": 10, "as": "tests"}, "a")
    v = booking.view({"comfy": {}})
    assert not v["free"] and 590 <= v["claim"]["left"] <= 600


def test_a_booking_from_before_the_last_start_of_the_computer_is_dropped(gpu):
    booking.gpu_claim({"minutes": 600, "as": "tests"}, "a")
    booking.start()
    assert booking.claim()  # made since the computer started
    c = booking.claim()
    booking.FILE.write_text(json.dumps({**c, "since": 1000.0}))
    booking.start()
    assert booking.claim() is None and "the computer was restarted" in gpu[-1]


def test_a_tool_that_uses_the_gpu_waits_for_the_holder_and_is_told_how_it_was_let_through(gpu, monkeypatch, tmp_path):
    tool = {"name": "film", "label": "Film", "icon": "film", "gpu": True, "argv": ["/bin/true"], "resume": [], "fields": []}
    monkeypatch.setattr(tools, "TOOLS", {"film": tool})
    monkeypatch.setattr(tools, "RUNS", {})
    monkeypatch.setattr(tools, "FOLDER", tmp_path)
    monkeypatch.setattr(tools, "FILE", tmp_path / "runs.json")
    monkeypatch.setitem(tools._state, "loaded", True)
    envs = []
    monkeypatch.setattr(tools, "_launch", lambda r, argv: envs.append(booking.passes(booking.claim()) and not booking.over()))
    d = booking.gpu_claim({"minutes": 30, "as": "tests"}, "a")
    with pytest.raises(booking.Booked, match="Starting Film would get in its way"):
        tools.tool_run({"tool": "film"}, "dashboard (phone)")
    assert not tools.RUNS
    with booking.allowing({"claim": d["id"]}):
        tools.tool_run({"tool": "film"}, "a")
    assert envs == [True]


def test_the_command_line_books_shows_and_waits(gpu, monkeypatch, capsys):
    monkeypatch.setattr(cli, "http", lambda url, timeout=10: None)  # no dashboard: worked out here
    busy = {"comfy": {"running": 1}, "machine": {}}
    states = [busy, busy, {"comfy": {}, "machine": {}}]
    monkeypatch.setattr(cli.status, "status", lambda full=True: states.pop(0) if len(states) > 1 else states[0])
    monkeypatch.setattr(cli.events, "who_cli", lambda: "hikma (terminal)")
    assert cli.main(["gpu", "claim", "20", "speed", "tests", "--as", "bench"]) == 0
    out = capsys.readouterr().out
    cid = booking.claim()["id"]
    assert "booked by bench until" in out and "for speed tests" in out and f"--claim {cid}" in out
    assert cli.main(["gpu"]) == 0 and "Booked by bench" in capsys.readouterr().out
    assert cli.main(["mode", "video"]) == 1 and "The GPU is booked by bench" in capsys.readouterr().err
    assert cli.main(["gpu", "wait", "--minutes", "0"]) == 1 and "still in use" in capsys.readouterr().err
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    states[:] = [busy, busy, {"comfy": {}, "machine": {}}]
    assert cli.main(["gpu", "wait", "--claim", cid]) == 0  # its own booking does not make it wait
    assert "Waiting for: a ComfyUI job" in capsys.readouterr().out
    assert cli.main(["gpu", "release", "--as", "bench"]) == 0 and booking.claim() is None
    assert cli.main(["gpu", "party"]) == 1


def test_a_booking_shows_at_once_also_when_the_status_is_a_few_seconds_old(gpu, monkeypatch):
    from hikma import actions, now, status

    old = {"comfy": {}, "chat_jobs": [], "gpu": {"claim": None, "using": [], "free": True}}  # taken before the booking
    monkeypatch.setattr(status, "cached_status", lambda: old)
    c = booking.gpu_claim({"minutes": 5}, "a session")
    assert actions.GET_ROUTES["/api/gpu"]({})["claim"]["id"] == c["id"]
    assert now.view(old)["gpu"]["claim"]["by"] == "a session"
    booking.gpu_release({"id": c["id"]}, "a session")
    assert actions.GET_ROUTES["/api/gpu"]({})["claim"] is None and actions.GET_ROUTES["/api/gpu"]({})["free"]


def test_a_restart_of_the_computer_and_a_scheduled_action_wait_for_a_booking_and_a_running_tool(gpu, monkeypatch):
    from hikma import admin, status

    s = {"comfy": {}, "chat_jobs": [], "tools": {"running": [{"label": "Make a film"}]}}
    done = []
    monkeypatch.setattr(status, "cached_status", lambda: s)
    monkeypatch.setattr(admin.comfy, "comfy", lambda: {})
    monkeypatch.setattr(admin, "TASKS", {})
    monkeypatch.setattr(admin, "root", lambda *a: done.append(a))
    assert ops._busy() == "Make a film is running"  # a scheduled mode change does not take the chat model from a tool
    with pytest.raises(HikmaError, match="Make a film is running; wait for it"):
        admin.reboot({"confirm": "restart"}, "me")
    s["tools"] = {"running": []}
    assert ops._busy() is None
    booking.gpu_claim({"minutes": 30, "why": "a long job", "as": "someone"}, "someone")
    with pytest.raises(booking.Booked, match="booked by someone"):
        admin.reboot({"confirm": "restart"}, "me")
    assert ops._busy().startswith("the GPU is booked by someone") and not done
    booking.gpu_release({"as": "someone"}, "someone")
    assert admin.reboot({"confirm": "restart"}, "me").startswith("Restarting now") and done == [("reboot",)]
