"""Each finished job leaves a row: its time, memory and energy. Rows give the usual figures for the next run."""

import pytest

from hikma import ledger

GIB = 2**30


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "FILE", tmp_path / "ledger.json")
    monkeypatch.setitem(ledger._mem, "rows", None)
    monkeypatch.setitem(ledger._clock, "last", None)
    ledger._live.clear()
    return ledger


def run(book, key, row, seconds, watts=60.0, held=40, free=70, steps=None, t0=1000.0):
    """Follow something for `seconds`, sampled every 5 s, then end it."""
    for i in range(seconds // 5 + 1):
        step = None if steps is None else min(steps, int(i * 5 / (seconds / steps)))
        book.tick({key: {"held": held * GIB, "step": step}}, watts, free * GIB, now=t0 + i * 5)
    return book.finished(key, {**row, "took": seconds}, now=t0 + seconds)


def test_a_finished_job_keeps_its_time_memory_and_energy(book):
    row = run(book, "comfy:a", {"kind": "comfy", "name": "wan", "label": "Wan (video)", "ok": True}, 600, watts=72.0, steps=6)
    assert row["took"] == 600 and row["peak"] == 40 * GIB and row["free_low"] == 70 * GIB
    assert row["wh"] == pytest.approx(72.0 * 600 / 3600, abs=0.01)  # 12 Wh
    assert 95 <= row["step_s"] <= 105  # six steps in ten minutes, seen every 5 s
    book._mem["rows"] = None  # read back from disk, as after a restart
    assert book.view()["rows"][0]["label"] == "Wan (video)"


def test_only_what_runs_is_charged_and_a_gap_in_the_samples_is_not(book):
    book.tick({"tool:x": {"held": 0}}, 100.0, 50 * GIB, now=0)
    book.tick({"tool:x": {"held": 0}}, 100.0, 30 * GIB, now=5)
    book.tick({"tool:x": {"held": 0}}, 100.0, 60 * GIB, now=4000)  # the dashboard was off for an hour: not counted
    live = book.live("tool:x")
    assert live["wh"] == pytest.approx(100.0 * 5 / 3600, abs=0.01) and live["free_low"] == 30 * GIB and live["since"] == 0
    assert book.live("tool:never") is None
    book.tick({}, 100.0, 60 * GIB, now=4005)
    book.tick({}, 100.0, 60 * GIB, now=4200)  # not seen for a while: no longer followed
    assert book.live("tool:x") is None
    assert "wh" not in book.finished("tool:x", {"kind": "tool", "name": "film", "ok": False, "took": 9})  # nothing was followed


def test_usual_figures_come_from_the_last_good_runs_of_the_same_thing(book):
    assert book.usual("tool", "film") is None
    for i, took in enumerate([600, 900, 1200]):
        run(book, f"tool:{i}", {"kind": "tool", "name": "film", "ok": True}, took, t0=i * 10000.0)
    run(book, "tool:bad", {"kind": "tool", "name": "film", "ok": False}, 30)
    run(book, "tool:other", {"kind": "tool", "name": "dub", "ok": True}, 60)
    u = book.usual("tool", "film")
    assert (u["runs"], u["took"], u["took_min"], u["took_max"]) == (3, 900, 600, 1200) and u["peak"] == 40 * GIB
    assert u["wh"] == pytest.approx(60.0 * 900 / 3600, abs=0.1) and u["step_s"] is None
    assert book.usual("tool", "") is None and book.usual("comfy", "film") is None


def test_the_list_is_newest_first_without_the_steps_of_tools_and_stays_short(book, monkeypatch):
    monkeypatch.setattr(ledger, "KEEP", 5)
    for i in range(7):
        book.finished(
            f"comfy:{i}", {"kind": "comfy", "name": "x", "label": f"job {i}", "ok": True, "took": 5, "step_of": i % 2 == 0}, now=i
        )
    assert [r["label"] for r in book.view({"steps": "1"})["rows"]] == ["job 6", "job 5", "job 4", "job 3", "job 2"]
    assert [r["label"] for r in book.view()["rows"]] == ["job 5", "job 3"] and book.view({"n": "1"})["total"] == 2
    assert book.view({"n": "x"})["total"] == 2
    assert len(ledger.short("a|b|c")) == 12 and ledger.short(None) == ""
