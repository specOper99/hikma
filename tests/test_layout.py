"""Upgrades: a data folder made by each earlier version (scripts/make-old-data.py) is read by today's code, a step
that fails leaves everything as it was, and data of a newer version is not touched."""

import json
import shutil
from pathlib import Path

import pytest

from hikma import (
    __version__,
    access,
    chatkeys,
    doctor,
    health,
    layout,
    library,
    notify,
    ops,
    preview,
    settings,
    status,
    studio,
    util,
    webhooks,
)

FIXTURES = Path(__file__).parent / "fixtures"
MADE = 1766000000  # when the invented history in the fixtures was written


def tree(folder: Path) -> dict:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture
def old(request, tmp_path, monkeypatch):
    folder = tmp_path / "data"
    shutil.copytree(FIXTURES / f"data-{request.param}", folder)
    for m in (access, chatkeys, health, notify, ops, settings, status, studio, webhooks):
        if hasattr(m, "DATA"):
            monkeypatch.setattr(m, "DATA", folder)
    monkeypatch.setattr(settings, "SETTINGS_FILE", folder / "settings.json")
    monkeypatch.setattr(notify, "NOTIFY_FILE", folder / "notify.json")
    monkeypatch.setattr(status, "HISTORY_FILE", folder / "history.json")
    monkeypatch.setattr(library, "NOTES", folder / "model-notes.json")
    monkeypatch.setattr(preview, "FILE", folder / "preview.json")
    monkeypatch.setitem(preview._state, "on", None)
    monkeypatch.setitem(health._up, "v", None)
    monkeypatch.setitem(studio._use, "v", None)
    return folder


@pytest.mark.parametrize("old", ["0.4.0", "0.5.0", "0.6.0", "0.7.0"], indirect=True)
def test_the_data_of_an_earlier_version_is_all_there(old, request, monkeypatch):
    before = tree(old)
    assert layout.found(old) == {"layout": 0, "hikma": None}
    assert "layout 0 to 1" in layout.upgrade(old)
    assert layout.found(old) == {"layout": layout.LAYOUT, "hikma": __version__} and layout.upgrade(old) == ""
    if not layout.STEPS:
        assert {k: v for k, v in tree(old).items() if k != layout.MARK} == before
    assert settings.default_model() == "small"
    c = notify.notify_config()
    assert c["enabled"] is False and c["min_job_seconds"] == 120 and c["topic"]
    (it,) = ops.schedule()
    assert (it["time"], it["days"], it["action"], it["body"]) == ("23:30", [0, 1, 2, 3, 4], "mode", {"mode": "chat"})
    assert ops.next_run(it)
    (hook,) = webhooks.load()
    assert hook["name"] == "home" and hook["kinds"] == ["alert"] and hook["enabled"]
    (token,) = access.tokens()
    assert token["name"] == "home screen" and token["role"] == "viewer"
    monkeypatch.setattr(status.time, "time", lambda: MADE)
    status.HISTORY.clear()
    status.load_history()
    assert [r[1] for r in status.HISTORY] == [12.5] * 5
    assert "chat" in health._up_load() and studio._use_load()["days"]["2026-12-01"]["kwh"] == 0.4
    if (old / "chat-keys.json").exists():
        assert [k["name"] for k in chatkeys._keys()] == ["phone app"] and library.notes()["small"] == "short questions"
    if (old / "preview.json").exists():
        assert preview.enabled()


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "data"
    (d / "tools/answers").mkdir(parents=True)
    (d / "backups").mkdir()
    (d / "settings.json").write_text('{"a": 1}')
    (d / "tools/runs.json").write_text("[1]")
    (d / "backups/old.json").write_text("{}")
    (d / "events.jsonl").write_text("{}\n")
    return d


def step(d: Path) -> None:
    (d / "settings.json").write_text('{"b": 1}')
    (d / "new.json").write_text("{}")


def test_a_step_changes_the_files_and_keeps_the_ones_before(folder, monkeypatch):
    monkeypatch.setattr(layout, "LAYOUT", 2)
    monkeypatch.setattr(layout, "STEPS", {2: step})
    assert "before-layout-0" in layout.upgrade(folder)
    assert json.loads((folder / "settings.json").read_text()) == {"b": 1} and layout.found(folder)["layout"] == 2
    kept = tree(folder / "before-layout-0")
    assert kept == {"settings.json": b'{"a": 1}', "tools/runs.json": b"[1]"}
    assert layout.upgrade(folder) == "", "a step runs once"


def test_a_step_that_fails_leaves_everything_as_it_was(folder, monkeypatch):
    def fails(d: Path) -> None:
        step(d)
        (d / "tools/runs.json").unlink()
        raise KeyError("odd")

    before = tree(folder)
    monkeypatch.setattr(layout, "LAYOUT", 2)
    monkeypatch.setattr(layout, "STEPS", {2: fails})
    with pytest.raises(util.HikmaError, match="as it was"):
        layout.upgrade(folder)
    assert {k: v for k, v in tree(folder).items() if not k.startswith("before-layout-")} == before


def test_data_of_a_newer_version_is_left_alone(folder):
    (folder / layout.MARK).write_text('{"layout": 99, "hikma": "9.9.0"}')
    before = tree(folder)
    assert layout.upgrade(folder) == "" and tree(folder) == before
    said = doctor.check_layout(layout.found(folder))
    assert said["ok"] is False and "9.9.0" in said["detail"]
    assert doctor.check_layout({"layout": 1, "hikma": "0.8.0"})["ok"]


@pytest.mark.parametrize("mark", ["[]", '{"layout": "x"}', "{"])
def test_a_strange_mark_counts_as_none(folder, mark):
    (folder / layout.MARK).write_text(mark)
    assert layout.found(folder)["layout"] == 0
