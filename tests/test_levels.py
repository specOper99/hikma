"""Service levels: what counts, what does not, and when there is a verdict."""

import json
import os
import time

import pytest

from hikma import levels, store

DAY = 86400
T = 1798452000.0


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(levels, "DATA", tmp_path)
    monkeypatch.setattr(levels, "_state", {"days": None, "last": 0.0, "saved": 0.0})
    monkeypatch.setattr(levels.time, "time", lambda: T)
    return tmp_path


def level(name, now=T):
    return next(x for x in levels.report(now)["levels"] if x["id"] == name)


def test_a_first_start_is_no_outage_and_there_is_no_verdict_yet(fresh):
    assert levels.began(T - 60, T) == 0
    for i in range(1, 4):
        levels.beat(True, T + 20 * i)
    got = level("answers", T + 60)
    assert got["value"] == 100 and got["ok"] is None and level("quick")["value"] is None and level("kept")["ok"] is None
    assert level("files") == {"id": "files", "goal": 0, "value": 0, "ok": True, "names": []}


def test_only_the_time_with_the_computer_on_counts(fresh):
    levels.began(T - 9000, T)
    levels.beat(True, T + 20)
    assert levels.began(T - 9000, T + 320) == 300, "Hikma was away for five minutes, the computer was not"
    assert levels.began(T + 7000, T + 7030) == 30, "the computer was off: from its start on only"
    levels.beat(True, T + 7030 + 8 * 3600)  # asleep in between
    levels.beat(False, T + 7050 + 8 * 3600)
    got = level("answers", T + 8 * 3600)
    assert got["down"] == 350 and levels.report()["seconds"] == 350 + 20 + 60


def test_the_verdict_after_a_day_and_the_outage_that_is_allowed(fresh):
    levels.began(T, T)
    day = levels._day(T)
    day["up"], day["down"] = 0.995 * DAY, 0.005 * DAY
    assert level("answers")["ok"] is True and level("answers")["allowed"] == 432
    day["down"] += 10
    assert level("answers")["ok"] is False and level("answers")["value"] == 99.48, "rounded down, never up to the goal"


def test_quick_answers_are_counted_without_those_that_wait_for_others(fresh):
    for ms in (10, 80, 299, 301, 5000):
        levels.took("/api/status", ms / 1000)
    levels.took("/api/hf/search", 9)
    levels.took("/static/app.js", 9)
    got = level("quick")
    assert (got["reads"], got["slow"], got["value"], got["ok"]) == (5, 2, 60.0, None)
    levels._day(T)["took"][0] += 1000
    assert level("quick")["ok"] is True


def test_what_goes_on_after_a_restart(fresh):
    levels.went_on()
    assert not (fresh / "levels.json").exists()
    levels.went_on(kept=3)
    assert level("kept")["ok"] is True
    levels.went_on(lost=1)
    assert (level("kept")["value"], level("kept")["ok"]) == (75.0, False)


def test_counts_outlive_a_restart_and_only_thirty_days_are_kept(fresh, monkeypatch):
    levels.save()
    assert not (fresh / "levels.json").exists(), "nothing was counted, so nothing is written"
    for d in range(35):
        levels.beat(True, T + d * DAY)
    kept = json.loads((fresh / "levels.json").read_text())
    assert len(kept["days"]) == 30 and kept["last"] == T + 34 * DAY
    monkeypatch.setattr(levels, "_state", {"days": None, "last": 0.0, "saved": 0.0})
    assert levels.report(T + 34 * DAY)["seconds"] == 30 * 60
    store.write_json(fresh / "levels.json", [], backup=False)
    monkeypatch.setattr(levels, "_state", {"days": None, "last": 0.0, "saved": 0.0})
    assert levels.report(T)["seconds"] == 0


def test_a_file_counts_as_lost_only_when_nothing_could_stand_in(fresh, monkeypatch):
    now = time.time_ns() / 1e9
    for name, before in (("a.json", "[1]"), ("b.json", "{broken"), ("c.json", None), ("old.json", None)):
        (fresh / f"{name}.damaged").write_text("{")
        if before:
            (fresh / f"{name}.bak").write_text(before)
    os.utime(fresh / "old.json.damaged", (now - 40 * DAY,) * 2)
    got = level("files", now)
    assert got["value"] == 2 and sorted(got["names"]) == ["b.json", "c.json"] and got["ok"] is False
