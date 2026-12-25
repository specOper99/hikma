"""The model library: use per model, the owner's notes, and what could be tidied away."""

import time

import pytest

from hikma import library
from hikma.util import HikmaError

NOW = time.mktime((2026, 12, 25, 12, 0, 0, 0, 0, -1))
GB = 10**9


def preset(pid, files, status="unloaded", **extra):
    return {"id": pid, "name": pid.title(), "quant": "Q8_0", "size": 10 * GB, "ctx": "32768", "status": status, "files": files, **extra}


def test_models_are_listed_by_recent_use_with_their_speed_and_note():
    presets = [
        preset("old", [{"path": "/m/old.gguf", "role": "model"}]),
        preset(
            "daily", [{"path": "/m/daily.gguf", "role": "model"}, {"path": "/m/mm.gguf", "role": "vision"}], status="loaded", template=True
        ),
        preset("new", [{"path": "/m/new.gguf", "role": "model"}]),
        preset("dusty", [{"path": "/m/dusty.gguf", "role": "model"}]),
    ]
    days = {
        "2026-12-25": {"chat": {"daily": {"req": 10, "in": 5000, "out": 2000, "secs": 40.0}}},
        "2026-12-20": {"chat": {"daily": {"req": 5, "in": 100, "out": 1000, "secs": 20.0}}},
        "2026-11-01": {"chat": {"old": {"req": 7, "in": 10, "out": 10, "secs": 0.5}}},
        "not a day": {"chat": {"old": {"req": 99}}},
    }
    files = [
        {"path": "/m/old.gguf", "size": 9 * GB, "mtime": NOW - 80 * 86400, "used_by": ["old"]},
        {"path": "/m/daily.gguf", "size": 20 * GB, "mtime": NOW - 80 * 86400, "used_by": ["daily"]},
        {"path": "/m/mm.gguf", "size": 1 * GB, "mtime": NOW - 80 * 86400, "used_by": ["daily", "other"]},
        {"path": "/m/new.gguf", "size": 5 * GB, "mtime": NOW - 2 * 86400, "used_by": ["new"]},
        {"path": "/m/dusty.gguf", "size": 7 * GB, "mtime": NOW - 40 * 86400, "used_by": ["dusty"]},
        {"path": "/m/orphan.gguf", "size": 3 * GB, "mtime": 0, "used_by": []},
    ]
    tests = [{"model": "old", "gen_tps": 11.0, "t": 5}, {"model": "old", "gen_tps": 12.5, "t": 9}]
    lib = library.library(presets, days, tests, {"daily": "everyday questions"}, files, 4 * GB, NOW)
    assert [m["id"] for m in lib["models"]] == ["daily", "old", "dusty", "new"]  # most recently used first, never used last
    daily, old, _dusty, new = lib["models"]
    assert daily["days_ago"] == 0 and daily["requests"] == 15 and daily["requests_30"] == 15 and daily["speed"] == 50.0
    assert daily["note"] == "everyday questions" and daily["can"] == ["own template", "vision"]
    assert old["days_ago"] == 54 and old["requests_30"] == 0 and old["speed"] is None and old["tested"] == 12.5
    assert new["days_ago"] is None and new["requests"] == 0
    # tidy: unused for a month or more, or never used and here that long; not the loaded one, and not one added two days ago
    assert lib["tidy"]["stale"] == [
        {"id": "old", "name": "Old", "frees": 9 * GB, "days_ago": 54},
        {"id": "dusty", "name": "Dusty", "frees": 7 * GB, "days_ago": None},
    ]
    assert lib["tidy"]["unused_files"] == {"n": 1, "bytes": 3 * GB} and lib["tidy"]["staging"] == 4 * GB


def test_a_note_is_kept_per_model_and_an_empty_one_removes_it(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "NOTES", tmp_path / "data/model-notes.json")
    monkeypatch.setattr(library.admin, "inventory", lambda fresh=False: {"presets": [{"id": "daily"}]})
    monkeypatch.setattr(library.events, "log_event", lambda *a, **k: None)
    assert library.notes() == {}
    library.note_save({"id": "daily", "note": "  everyday   questions\n and pictures " + "x" * 300})
    saved = library.notes()["daily"]
    assert saved.startswith("everyday questions and pictures") and len(saved) == 200
    library.note_save({"id": "daily", "note": ""})
    assert library.notes() == {}
    with pytest.raises(HikmaError, match="no chat model"):
        library.note_save({"id": "missing", "note": "x"})
