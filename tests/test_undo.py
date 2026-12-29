"""What an action removes can be put back, by who removed it and for a while."""

import json
import time

import pytest

from hikma import beside, comfy, newer, notify, ops, settings, studio, tools, undo, webhooks
from hikma.util import HikmaError


@pytest.fixture(autouse=True)
def nothing_kept(monkeypatch, machine):
    undo._ways.clear()


def do(action, *args):
    """Run an action as the dashboard does; returns what it said and a function that undoes it."""
    with undo.asking() as way_back:
        said = action(*args)
    key = way_back()
    return said, (lambda: undo.undo({"id": key}, "test")) if key else None


def test_a_scheduled_action_comes_back_to_its_place(machine):
    for t in ("01:00", "02:00", "03:00"):
        ops.schedule_save({"item": {"action": "mode", "body": {"mode": "chat"}, "time": t, "days": [1]}})
    was = ops.schedule()
    said, back = do(ops.schedule_delete, {"id": was[1]["id"]})
    assert said == "Removed" and len(ops.schedule()) == 2
    assert back() == "It is scheduled again" and ops.schedule() == was
    assert machine.said()[-1].startswith("Undone: removed scheduled action")
    with pytest.raises(HikmaError, match="no longer be undone") as e:
        back()
    assert e.value.code == "gone" and e.value.hint


def test_nothing_is_kept_on_the_command_line_and_nothing_for_ever(monkeypatch):
    undo.offer("x", lambda: "back")
    assert not undo._ways
    later = time.time() + undo.KEEP + 1
    _, back = do(lambda: undo.offer("x", lambda: "back"))
    monkeypatch.setattr(undo.time, "time", lambda: later)
    with pytest.raises(HikmaError):
        back()
    monkeypatch.undo()
    for _ in range(undo.MOST + 5):
        do(lambda: undo.offer("x", lambda: "back"))
    assert len(undo._ways) == undo.MOST
    assert do(lambda: "nothing removed") == ("nothing removed", None)


def test_queued_jobs_go_back_with_their_place(machine):
    queue = {
        "queue_running": [[1, "a", {}, {}, []]],
        "queue_pending": [[3, "c", {"n": 3}, {"client_id": "me"}, []], [2, "b", {"n": 2}, {}, []]],
    }
    sent = []
    machine.web[comfy.COMFY + "/queue"] = lambda url, data: queue if data is None else {}
    machine.web[comfy.COMFY + "/prompt"] = lambda url, data: sent.append(data) or {"prompt_id": "new"}
    _, back = do(comfy.comfy_cancel, "c")
    assert back() == "Back in the queue"
    assert sent == [{"prompt": {"n": 3}, "number": 3, "client_id": "me", "extra_data": {"client_id": "me"}}]
    sent.clear()
    said, back = do(comfy.comfy_clear)
    assert said.startswith("Removed 2") and back() == "2 jobs are back in the queue"
    assert [s["number"] for s in sent] == [2, 3]
    assert do(comfy.comfy_cancel, "a")[1] is None, "a job that ran cannot be put back"
    machine.web[comfy.COMFY + "/prompt"] = lambda url, data: {"error": "no"}
    with pytest.raises(HikmaError, match="did not accept"):
        do(comfy.comfy_clear)[1]()


def test_a_held_job_waits_again_unless_its_time_has_passed(tmp_data):
    now = time.time()
    studio._jsave(
        studio._held_path(), [{"id": "h1", "title": "Night job", "due": now + 500}, {"id": "h2", "title": "Soon", "due": now - 1}]
    )
    _, back = do(studio.held_cancel, {"id": "h1"})
    assert back().startswith("It will be queued at") and {h["id"] for h in studio.held()} == {"h1", "h2"}
    _, back = do(studio.held_cancel, {"id": "h2"})
    with pytest.raises(HikmaError, match="its time has passed"):
        back()


def test_a_template_and_a_webhook_come_back(tmp_data, monkeypatch, tmp_path):
    studio._jsave(studio._tpl_path(), [{"id": "t1", "name": "Cat", "graph": {}}])
    _, back = do(studio.template_save, {"id": "t1", "delete": True})
    assert studio.templates() == [] and back() == "The template is back" and studio.templates()[0]["name"] == "Cat"
    kept = [{"id": "w1", "name": "Chat", "url": "https://example.com/secret"}]
    monkeypatch.setattr(webhooks, "load", lambda: list(kept))
    monkeypatch.setattr(webhooks, "_save", lambda items: kept.__setitem__(slice(None), items))
    said, back = do(webhooks.delete, {"id": "w1"})
    assert kept == [] and "secret" not in json.dumps(said)
    back()
    assert kept[0]["url"] == "https://example.com/secret"


def test_files_come_back_from_the_trash(machine, monkeypatch, tmp_path):
    monkeypatch.setattr(studio, "OUTPUTS", tmp_path)
    (tmp_path / "a.png").write_text("x")
    place, trash = str(tmp_path.resolve() / "a.png"), ["trash:///a.png\t{0}"]
    machine.says["gio trash --list"] = lambda line: "\n".join(trash).format(place)
    machine.says["gio trash " + place] = lambda line: trash.append("trash:///a.2.png\t{0}") or ""
    machine.says["gio trash --restore"] = ""
    _, back = do(studio.output_delete, {"files": ["a.png"]})
    assert back() == "1 file is back"
    assert machine.ran[-1] == "gio trash --restore trash:///a.2.png", "not an older file of the same name"
    trash.clear()
    with pytest.raises(HikmaError, match="no longer in the trash"):
        do(lambda: undo.offer("x", lambda: studio._from_trash([tmp_path / "a.png"], set())))[1]()
    machine.says["gio trash --restore"] = (1, "no room")
    trash.append("trash:///a.png\t{0}")
    with pytest.raises(HikmaError, match="could not restore"):
        studio._from_trash([tmp_path.resolve() / "a.png"], set())


def test_a_hidden_model_a_mute_and_a_compared_pair(tmp_data, monkeypatch, tmp_path):
    monkeypatch.setattr(newer, "STATE", tmp_path / "newer.json")
    _, back = do(newer.hide, {"key": "look:a/b"})
    assert "look:a/b" in newer._load(newer.STATE, {})["hidden"]
    assert back() == "Shown again" and not newer._load(newer.STATE, {})["hidden"]
    _, back = do(notify.mute_set, {"key": "disk", "hours": 4})
    assert back() == "Unmuted the 'disk' alert" and not settings.settings()["mute"]["keys"]
    monkeypatch.setattr(beside, "FILE", tmp_path / "beside.json")
    runs = [{"id": "r1", "status": "done"}, {"id": "r2", "status": "done"}]
    beside._save({"prompts": [], "runs": runs})
    _, back = do(beside.remove, {"id": "r1"})
    assert [r["id"] for r in beside._load()["runs"]] == ["r2"]
    assert back() == "The run is back" and beside._load()["runs"] == runs


def test_tool_runs_come_back_to_the_list_and_to_the_queue(monkeypatch, tmp_path):
    for name in ("LOGS", "ANSWERS"):
        monkeypatch.setattr(tools, name, tmp_path / name)
        (tmp_path / name).mkdir()
    monkeypatch.setattr(tools, "_load", lambda: None)
    monkeypatch.setattr(tools, "_save", lambda: None)
    run = lambda i, status, **more: {"id": i, "tool": "t", "label": "Film", "status": status, "by": "me", **more}
    monkeypatch.setattr(tools, "RUNS", {"d": run("d", "done"), "q": run("q", "queued"), "n": run("n", "queued", after="q")})
    (tmp_path / "LOGS/d.log").write_text("what it printed")
    said, back = do(tools.tool_forget, {"id": "d"})
    assert said == "Removed from the list" and "d" not in tools.RUNS and not (tmp_path / "LOGS/d.log").exists()
    assert back() == "Back on the list" and (tmp_path / "LOGS/d.log").read_text() == "what it printed"
    _, back = do(tools.tool_cancel, {"id": "q"})
    assert {tools.RUNS[k]["status"] for k in "qn"} == {"cancelled"}
    assert back() == "Back in the queue" and {tools.RUNS[k]["status"] for k in "qn"} == {"queued"}
