"""Uptime: what counts as running, off and down."""

import pytest

from hikma import health


@pytest.mark.parametrize(
    "service,expected",
    [
        ({"active": "active", "healthy": True, "since": 0}, 1),
        ({"active": "active", "healthy": False, "since": 950}, 1),  # started 50 s ago: still starting
        ({"active": "active", "healthy": False, "since": 100}, 0),  # up for 15 minutes and not answering
        ({"active": "failed", "since": 990}, 0),
        ({"active": "activating"}, 1),
        ({"active": "inactive"}, 2),
    ],
)
def test_state_code(service, expected):
    assert health.state_code(service, now=1000) == expected


def test_worst_state_in_a_minute_wins(monkeypatch):
    monkeypatch.setattr(health, "_up_load", lambda d={}: d)
    monkeypatch.setattr(health.time, "time", lambda: 6000.0)
    for svc in ({"active": "active", "healthy": True}, {"active": "failed"}, {"active": "inactive"}):
        health.record({"services": [{"name": "chat", **svc}]})
    assert health._up_load()["chat"] == {"100": 0}


def test_a_restore_puts_back_only_what_saving_by_hand_would_allow():
    from hikma import health
    from hikma.util import HikmaError

    health.check_part("schedule.json", [{"action": "mode", "body": {"mode": "video"}, "time": "02:00", "days": [0]}])
    for hostile in ([{"action": "webhook-save", "title": "Tidy up"}], [{"action": "ssh"}], ["text"]):
        with pytest.raises(HikmaError, match="does not schedule"):
            health.check_part("schedule.json", hostile)
    health.check_part("webhooks.json", [{"url": "https://hooks.example/abc"}])
    for hostile in (
        [{"url": "http://example.com/plain"}],
        [{"url": "https://user:pw@example.com/x"}],
        [{"url": "http://169.254.169.254/"}],
    ):
        with pytest.raises(HikmaError):
            health.check_part("webhooks.json", hostile)


def test_a_glance_counts_the_checks_by_group_and_says_only_what_went_wrong():
    items = [{"group": "Network", "ok": True}, {"group": "Safety", "ok": None}, {"group": "Safety", "ok": False}]
    g = health.glance_of({"t": 5, "items": items}, 2, 0, 0, 3)
    assert g["parts"] == [{"id": "Network", "n": 1, "warn": 0, "bad": 0}, {"id": "Safety", "n": 2, "warn": 1, "bad": 1}]
    assert [(t["id"], t["n"]) for t in g["tiles"]] == [("failed", 2), ("updates", 3)]
    assert health.glance_of(None, 0, 0, 0, 0) == {"t": None, "parts": [], "tiles": []}


def test_old_checks_are_repeated_in_the_background(monkeypatch):
    import time

    ran = []
    monkeypatch.setattr(health, "_last", {"v": None, "t": 0.0})
    monkeypatch.setattr(health, "checks", lambda: ran.append(1) or {"t": 1, "items": [{"group": "Network", "ok": True}]})
    monkeypatch.setattr(health.status, "cached_status", lambda: {})
    monkeypatch.setattr(health.events, "events", lambda n: [])
    health.glance()
    for _ in range(100):
        if health._last["v"] and not health._checking.locked():
            break
        time.sleep(0.01)
    assert health.glance()["parts"][0]["n"] == 1 and len(ran) == 1
