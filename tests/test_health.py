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
