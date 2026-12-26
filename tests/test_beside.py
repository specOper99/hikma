"""Side by side: two chat models answer the same prompts, and the owner's picks are counted."""

import pytest

from hikma import access, admin, beside, booking, demo, mcp
from hikma.util import HikmaError

GIB = 2**30


class Chat:
    """A made-up chat server: three models, one loaded at a time, and what was asked of it."""

    def __init__(self, loaded="old"):
        self.loaded, self.did, self.asked, self.fail = loaded, [], [], set()

    def models(self):
        return [{"id": m, "status": "loaded" if m == self.loaded else "unloaded", "name": m.title()} for m in ("old", "new", "huge")]

    def action(self, model, action, source="hikma", force=False):
        booking.check(f"Loading {model}", source)
        self.did.append((action, model))
        self.loaded = model if action == "load" else None
        return "ok"

    def plan(self, model, ms=None):
        ok = model != "huge"
        return {
            "ok": ok,
            "reason": "" if ok else "Not enough memory to load Huge: it needs about 200 GiB. Use --force (or force: true) to load anyway.",
        }

    def ask(self, model, prompt, max_tokens, thinking):
        assert self.loaded == model  # a model is asked only while it is the loaded one
        self.asked.append((model, prompt, max_tokens, thinking))
        if (model, prompt) in self.fail:
            raise HikmaError("the chat server did not answer")
        return {"text": f"{model} says: {prompt}", "tps": 30.0 if model == "old" else 50.0, "tokens": 20, "wall": 1.0, "cut": False}

    def load(self, model, source):
        if self.loaded != model:
            self.action(model, "load", source)
        return 12.5


class Handle:
    cancelled = False

    def __init__(self):
        self.said = []

    def update(self, **kw):
        self.said.append(kw)


@pytest.fixture
def world(monkeypatch, tmp_path):
    chat, log = Chat(), []
    monkeypatch.setattr(beside, "FILE", tmp_path / "side-by-side.json")
    monkeypatch.setattr(booking, "FILE", tmp_path / "gpu-claim.json")
    monkeypatch.setattr(booking.events, "log_event", lambda *a, **k: None)
    monkeypatch.setattr(beside.events, "log_event", lambda kind, text, *a, **k: log.append(text))
    monkeypatch.setattr(beside.llm, "models", chat.models)
    monkeypatch.setattr(beside.llm, "model_action", chat.action)
    monkeypatch.setattr(beside.llm, "memory_plan", chat.plan)
    monkeypatch.setattr(beside.llm, "chat_jobs", lambda ms: [])
    monkeypatch.setattr(beside.llm, "model_label", lambda m: m.title())
    monkeypatch.setattr(beside.llm, "model_need", lambda m: 20 * GIB)
    monkeypatch.setattr(beside.comfy, "comfy", lambda: {})
    monkeypatch.setattr(beside, "ask", chat.ask)
    monkeypatch.setattr(beside, "load", chat.load)
    monkeypatch.setattr(admin, "TASKS", {})
    chat.handle = Handle()

    def task(kind, title, fn, *args):  # the task runs at once, in this thread, and is listed while it runs
        t = {"id": "t1", "kind": kind, "title": title, "status": "running"}
        admin.TASKS["t1"] = t
        try:
            t["detail"] = fn(chat.handle, *args)
            t["status"] = "done"
        except Exception as e:
            t.update(status="failed", detail=str(e))
        return t

    monkeypatch.setattr(admin, "task", task)
    chat.log = log
    return chat


def test_both_models_answer_every_prompt_and_the_loaded_model_is_put_back(world):
    said = beside.start({"a": "old", "b": "new", "prompts": ["One?", "Two?"], "max_tokens": 300})
    assert said.startswith("Started: 2 prompts to each model")
    assert [(m, p) for m, p, _, _ in world.asked] == [("old", "One?"), ("old", "Two?"), ("new", "One?"), ("new", "Two?")]
    assert all(n == 300 and thinking is False for _, _, n, thinking in world.asked)
    assert world.did == [("load", "new"), ("load", "old")] and world.loaded == "old"  # old was loaded already; it is back at the end
    r = beside.view()["runs"][0]
    assert r["status"] == "done" and r["names"] == {"a": "Old", "b": "New"} and r["load"] == {"a": 12.5, "b": 12.5}
    assert [row["a"]["text"] for row in r["rows"]] == ["old says: One?", "old says: Two?"]
    assert r["speed"] == {"a": 30.0, "b": 50.0} and r["tally"] == {"a": 0, "b": 0, "same": 0, "open": 2}
    assert world.handle.said[0] == {"detail": "Loading Old", "progress": 0} and world.handle.said[-1]["progress"] == 75


def test_nothing_stays_loaded_when_nothing_was(world):
    world.loaded = None
    beside.start({"a": "old", "b": "new", "prompts": ["One?"]})
    assert world.did == [("load", "old"), ("load", "new"), ("unload", "new")] and world.loaded is None


def test_the_saved_prompts_are_asked_and_the_examples_until_there_are_some(world):
    assert beside.view()["own"] is False and beside.view()["prompts"] == beside.DEFAULTS
    assert beside.prompts_set({"prompts": ["  Mine?  ", "", 7]}) == "Saved"
    assert beside.view()["own"] is True and beside.view()["prompts"] == ["Mine?"]
    beside.start({"a": "old", "b": "new"})
    assert {p for _, p, _, _ in world.asked} == {"Mine?"}
    assert beside.prompts_set({"prompts": []}) == "The example prompts are back"
    assert beside.view()["prompts"] == beside.DEFAULTS
    with pytest.raises(HikmaError, match="at most 12"):
        beside.prompts_set({"prompts": ["x"] * 13})
    with pytest.raises(HikmaError, match="a list"):
        beside.prompts_set({"prompts": "one"})
    assert len(beside.clean_prompts(["y" * 9000])[0]) == beside.PROMPT_CHARS


@pytest.mark.parametrize(
    "body, why",
    [
        ({"a": "old", "b": "old"}, "two different models"),
        ({"a": "old", "b": "nope"}, "unknown model 'nope'"),
        ({"a": "old", "b": "huge"}, "Not enough memory to load Huge"),
        ({"a": "old", "b": "new", "max_tokens": "many"}, "max_tokens must be a number"),
    ],
)
def test_a_run_that_cannot_work_is_refused_in_words(world, body, why):
    with pytest.raises(HikmaError, match=why) as e:
        beside.start(body)
    assert "--force" not in str(e.value)  # a run never offers to load a model that does not fit
    assert world.did == [] and beside.view()["runs"] == []


def test_a_run_waits_for_comfyui_a_chat_request_and_another_run(world, monkeypatch):
    monkeypatch.setattr(beside.comfy, "comfy", lambda: {"pending": 1})
    with pytest.raises(HikmaError, match="ComfyUI job is running or waiting"):
        beside.start({"a": "old", "b": "new"})
    monkeypatch.setattr(beside.comfy, "comfy", lambda: {})
    monkeypatch.setattr(beside.llm, "chat_jobs", lambda ms: [{"model": "old"}] if ms else [])
    with pytest.raises(HikmaError, match="answering a request"):
        beside.start({"a": "old", "b": "new"})
    monkeypatch.setattr(beside.llm, "chat_jobs", lambda ms: [])
    admin.TASKS["x"] = {"id": "x", "kind": "beside", "status": "running"}
    with pytest.raises(HikmaError, match="already going"):
        beside.start({"a": "old", "b": "new"})
    monkeypatch.setattr(beside.llm, "models", lambda: None)
    with pytest.raises(HikmaError, match="chat server is not running"):
        beside.start({"a": "old", "b": "new"})


def test_a_booked_gpu_refuses_a_run_unless_it_is_the_holder(world):
    c = booking.gpu_claim({"minutes": 30, "why": "a film", "by": "someone"}, "someone")
    with pytest.raises(booking.Booked, match="A side-by-side run would get in its way"):
        beside.start({"a": "old", "b": "new", "prompts": ["One?"]})
    assert world.did == []
    with booking.allowing({"claim": c["id"]}):  # what the server does around an action that carries the holder's id
        beside.start({"a": "old", "b": "new", "prompts": ["One?"], "claim": c["id"]})
    assert world.did == [("load", "new"), ("load", "old")]  # the loads inside the run passed the booking too


def test_an_answer_that_fails_is_kept_as_such_and_the_run_goes_on(world):
    world.fail.add(("new", "One?"))
    beside.start({"a": "old", "b": "new", "prompts": ["One?", "Two?"]})
    r = beside.view()["runs"][0]
    assert r["status"] == "done" and r["rows"][0]["b"] == {"error": "the chat server did not answer"}
    assert r["rows"][1]["b"]["text"] == "new says: Two?" and r["speed"]["b"] == 50.0


def test_a_stopped_run_keeps_its_answers_and_puts_the_model_back(world):
    def ask(model, prompt, n, thinking):
        world.handle.cancelled = model == "new"  # stopped while the second model works
        return world.ask(model, prompt, n, thinking)

    beside.ask = ask
    beside.start({"a": "old", "b": "new", "prompts": ["One?", "Two?"]})
    r = beside.view()["runs"][0]
    assert admin.TASKS["t1"]["status"] == "failed" and r["status"] == "stopped" and r["note"] == "stopped"
    assert r["rows"][0]["b"]["text"] == "new says: One?" and r["rows"][1]["b"] is None and world.loaded == "old"


def test_a_model_that_does_not_load_ends_the_run_with_the_reason(world, monkeypatch):
    def load(model, source):
        if model == "new":
            raise HikmaError("New did not finish loading in 300 s")
        return world.load(model, source)

    monkeypatch.setattr(beside, "load", load)
    beside.start({"a": "old", "b": "new", "prompts": ["One?"]})
    r = beside.view()["runs"][0]
    assert r["status"] == "failed" and "did not finish loading" in r["note"] and r["rows"][0]["a"]["text"] and world.loaded == "old"


def test_picks_are_counted_and_the_result_is_logged_once_without_the_text(world):
    beside.start({"a": "old", "b": "new", "prompts": ["Secret question?", "Two?", "Three?"]})
    rid = beside.view()["runs"][0]["id"]
    assert beside.pick({"id": rid, "row": 0, "pick": "b"}) == "Kept"
    beside.pick({"id": rid, "row": 1, "pick": "same"})
    assert beside.view()["runs"][0]["tally"] == {"a": 0, "b": 1, "same": 1, "open": 1} and not world.log
    beside.pick({"id": rid, "row": 2, "pick": "b"})
    assert world.log == ["Side by side: Old was preferred 0 times, New 2 times, no difference 1 times"]
    beside.pick({"id": rid, "row": 2, "pick": ""})  # a pick can be taken back
    beside.pick({"id": rid, "row": 2, "pick": "a"})
    assert beside.view()["runs"][0]["tally"]["a"] == 1 and len(world.log) == 1
    assert "Secret" not in " ".join(world.log)
    for body, why in (
        ({"id": rid, "row": 9, "pick": "a"}, "no such prompt"),
        ({"id": rid, "row": "x", "pick": "a"}, "row must be a number"),
        ({"id": rid, "row": 0, "pick": "c"}, "a, b or same"),
        ({"id": "gone", "row": 0, "pick": "a"}, "no longer kept"),
    ):
        with pytest.raises(HikmaError, match=why):
            beside.pick(body)


def test_runs_are_removed_one_by_one_and_only_twenty_are_kept(world):
    for i in range(beside.RUNS + 2):
        beside.start({"a": "old", "b": "new", "prompts": [f"Q{i}?"]})
        admin.TASKS.clear()
    runs = beside.view()["runs"]
    assert len(runs) == beside.RUNS and runs[0]["rows"][0]["prompt"] == f"Q{beside.RUNS + 1}?"
    assert beside.remove({"id": runs[0]["id"]}) == "Removed" and len(beside.view()["runs"]) == beside.RUNS - 1
    with pytest.raises(HikmaError, match="no longer kept"):
        beside.remove({"id": runs[0]["id"]})


def test_a_run_cut_off_by_a_restart_is_shown_as_stopped(world, monkeypatch):
    monkeypatch.setattr(admin, "task", lambda kind, title, fn, *a: {"id": "t9"})  # the task never ran: as after a restart
    beside.start({"a": "old", "b": "new", "blind": True, "prompts": ["One?"]})
    r = beside.view()["runs"][0]
    assert r["status"] == "stopped" and r["blind"] is True and beside.view()["running"] is None
    assert beside.report()[0].endswith("Old beside New  (stopped, 1 prompts)")


def test_a_blind_run_shuffles_which_answer_comes_first(world, monkeypatch):
    flips = iter([0.1, 0.9, 0.2])
    monkeypatch.setattr(beside.random, "random", lambda: next(flips))
    beside.start({"a": "old", "b": "new", "blind": True, "prompts": ["1?", "2?", "3?"]})
    assert [row["flip"] for row in beside.view()["runs"][0]["rows"]] == [True, False, True]


def test_the_command_line_report_and_roles(world):
    assert beside.report() == ["No side-by-side run yet. Start one with: hikma side-by-side <model> <model>"]
    beside.start({"a": "old", "b": "new", "prompts": ["One?"]})
    beside.pick({"id": beside.view()["runs"][0]["id"], "row": 0, "pick": "b"})
    assert "preferred: 0 / 1, no difference 0, not picked 0   speed: 30.0 tok/s / 50.0 tok/s" in beside.report()[1]
    for name in beside.ACTIONS:
        assert access.action_role(name) == "operator"
    assert {"side_by_side", "side_by_side_run"} <= set(mcp.TOOLS)
    assert mcp.TOOLS["side_by_side"]["annotations"]["readOnlyHint"] and not mcp.TOOLS["side_by_side_run"]["annotations"]["readOnlyHint"]


def test_the_demo_has_a_run_to_look_at_and_takes_picks(tmp_path):
    w = demo.World()
    v = w.side_by_side()
    assert v["runs"][0]["tally"] == {"a": 0, "b": 1, "same": 1, "open": 1} and set(v) == set(beside.view())
    assert w.post("side-by-side-pick", {"id": v["runs"][0]["id"], "row": 2, "pick": "a"}) == "Kept"
    assert w.side_by_side()["runs"][0]["tally"]["open"] == 0
    w.post("side-by-side-prompts", {"prompts": ["Mine?"]})
    assert w.post("side-by-side", {"a": "atlas", "b": "falcon", "blind": True}).startswith("Started")
    new = w.side_by_side()["runs"][0]
    assert new["blind"] and new["rows"][0]["prompt"] == "Mine?" and "demo" in new["rows"][0]["a"]["text"]
    with pytest.raises(ValueError):
        w.post("side-by-side", {"a": "atlas", "b": "atlas"})
    w.post("side-by-side-remove", {"id": new["id"]})
    assert len(w.side_by_side()["runs"]) == 1
