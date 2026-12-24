from datetime import datetime

import pytest

from hikma import ops
from hikma.util import HikmaError


def test_next_run_finds_the_next_matching_day():
    it = {"time": "06:30", "days": [0]}  # Mondays
    now = datetime(2026, 12, 22, 7, 0)  # a Tuesday
    nxt = datetime.fromtimestamp(ops.next_run(it, now))
    assert (nxt.weekday(), nxt.hour, nxt.minute) == (0, 6, 30) and nxt > now


def test_next_run_today_if_still_ahead():
    now = datetime(2026, 12, 22, 5, 0)
    nxt = datetime.fromtimestamp(ops.next_run({"time": "06:30", "days": [now.weekday()]}, now))
    assert nxt.date() == now.date()


@pytest.mark.parametrize(
    "item",
    [
        {"action": "rm -rf", "time": "01:00", "days": [1]},
        {"action": "mode", "body": {"mode": "video"}, "time": "25:00", "days": [1]},
        {"action": "mode", "body": {"mode": "explode"}, "time": "01:00", "days": [1]},
        {"action": "mode", "body": {"mode": "video"}, "time": "01:00", "days": []},
    ],
)
def test_schedule_refuses_bad_items(tmp_data, monkeypatch, item):
    monkeypatch.setattr(ops.events, "log_event", lambda *a, **k: None)
    with pytest.raises(HikmaError):
        ops.schedule_save({"item": item})


def test_schedule_round_trip(tmp_data, monkeypatch):
    monkeypatch.setattr(ops.events, "log_event", lambda *a, **k: None)
    monkeypatch.setattr(ops, "DATA", tmp_data)
    ops.schedule_save({"item": {"action": "mode", "body": {"mode": "video"}, "time": "01:00", "days": [0, 1]}})
    items = ops.schedule()
    assert len(items) == 1 and items[0]["title"] == "Switch to video mode"
    ops.schedule_delete({"id": items[0]["id"]})
    assert ops.schedule() == []


def test_a_schedule_file_edited_by_hand_cannot_run_other_actions(monkeypatch):
    from hikma import actions, ops

    ran = []
    monkeypatch.setitem(actions.ACTIONS, "webhook-save", lambda b, s: ran.append(b) or "saved")
    monkeypatch.setattr(ops, "schedule", lambda: [])
    monkeypatch.setattr(ops, "_sched_write", lambda items: None)
    monkeypatch.setattr(ops.events, "log_event", lambda *a, **k: None)
    res = ops._run_item(
        {"id": "x", "action": "webhook-save", "title": "Tidy up", "body": {"url": "https://evil.example"}, "when_idle": False}
    )
    assert res["ok"] is False and "not an action Hikma schedules" in res["text"] and not ran
