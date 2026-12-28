"""What the lists of the pages need from the server: every row, the values they sort by, and actions on several rows."""

import os
import time

import pytest

from hikma import access, admin, demo, events, health, ops, studio, system, tools
from hikma.util import HikmaError

NOW = 1_800_000_000


def made(rel, age_days=0.0, size=10, kind="image", length=None, models=(), prompt=""):
    return {
        "rel": rel,
        "mtime": NOW - age_days * 86400,
        "size": size,
        "type": kind,
        "duration": length,
        "models": list(models),
        "prompt": prompt,
    }


FILES = [
    made("b.png", 0.5, 30, models=["ink"], prompt="A paper boat"),
    made("a.mp4", 3, 900, "video", 5.0, models=["reel"], prompt="A paper boat at sea"),
    made("C10.png", 40, 20, models=["ink"]),
    made("d.mp4", 100, 500, "video", 9.5),
    made("part.stl", 2, 70, "3d"),
]


def names(**p):
    return [i["rel"] for i in studio.arrange(FILES, {k: str(v) for k, v in p.items()}, NOW)["items"]]


def test_the_gallery_starts_with_the_newest():
    assert names() == ["b.png", "part.stl", "a.mp4", "C10.png", "d.mp4"]


@pytest.mark.parametrize(
    "order, first",
    [
        ({"sort": "name", "order": "up"}, ["a.mp4", "b.png", "C10.png"]),
        ({"sort": "name", "order": "down"}, ["part.stl", "d.mp4", "C10.png"]),
        ({"sort": "size"}, ["a.mp4", "d.mp4", "part.stl"]),
        ({"sort": "size", "order": "up"}, ["C10.png", "b.png", "part.stl"]),
        ({"sort": "length"}, ["d.mp4", "a.mp4"]),
        ({"sort": "length", "order": "up"}, ["a.mp4", "d.mp4"]),  # what has no length stays last either way
        ({"sort": "no such order"}, ["b.png", "part.stl", "a.mp4"]),
    ],
)
def test_the_gallery_can_be_sorted(order, first):
    assert names(**order)[: len(first)] == first


def test_the_gallery_can_be_filtered():
    assert names(type="video") == ["a.mp4", "d.mp4"]
    assert names(type="video,3d") == ["part.stl", "a.mp4", "d.mp4"]
    assert names(type="all") == names()  # what older links and scripts send
    assert names(when="week") == ["b.png", "part.stl", "a.mp4"]
    assert names(when="day,month") == ["b.png", "part.stl", "a.mp4"]  # the longer of the two
    assert names(model="ink") == ["b.png", "C10.png"]
    assert names(q="boat paper") == ["b.png", "a.mp4"]  # every word, in any order
    assert names(q="boat", type="video") == ["a.mp4"]


def test_the_gallery_says_how_many_each_choice_would_show():
    g = studio.arrange(FILES, {"type": "video", "limit": "1"}, NOW)
    assert (len(g["items"]), g["count"], g["all"], g["bytes"]) == (1, 2, 5, 1400)
    assert g["counts"] == {"image": 2, "video": 2, "3d": 1, "audio": 0}  # not cut down to the chosen kind
    assert g["models"][0] == ("ink", 2) and g["ages"] == {"day": 1, "week": 3, "month": 3, "year": 5}
    assert [i["rel"] for i in studio.arrange(FILES, {"offset": "1", "limit": "2"}, NOW)["items"]] == ["part.stl", "a.mp4"]


def test_a_large_gallery_is_read_from_the_disk_once(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "OUTPUTS", tmp_path / "out")
    monkeypatch.setattr(studio, "DATA", tmp_path / "data")
    (tmp_path / "out").mkdir()
    (tmp_path / "data").mkdir()
    for i in range(30):
        (tmp_path / f"out/{i}.glb").write_bytes(b"x")
    writes = []
    real = studio._jsave
    monkeypatch.setattr(studio, "_jsave", lambda *a: writes.append(a[0]) or real(*a))
    assert studio.gallery({})["count"] == 30
    assert studio.gallery({})["count"] == 30
    assert len(writes) == 1  # one for thirty new files, none for the second look


def test_processes_lists_everything_that_uses_something():
    got = ops.processes()
    assert "by_mem" not in got
    me = next(p for p in got["items"] if p["pid"] == os.getpid())
    assert me["own"] and me["rss"] > 0 and "gpu" in me
    assert all(p["rss"] or p["cpu"] for p in got["items"])  # sleeping kernel threads are counted, not listed
    assert got["totals"]["count"] >= len(got["items"])


def test_gpu_memory_is_counted_once_per_client(tmp_path, monkeypatch):
    """A program opens the GPU several times: the same client id under two files is one use of memory."""
    fd = tmp_path / "4242/fdinfo"
    fd.mkdir(parents=True)
    (fd / "5").write_text("drm-client-id: 7\ndrm-total-gtt: 2 GiB\n")
    (fd / "6").write_text("drm-client-id: 7\ndrm-total-gtt: 2 GiB\n")
    (fd / "7").write_text("drm-client-id: 8\ndrm-total-gtt: 1024 KiB\n")
    (fd / "8").write_text("pos: 0\n")
    monkeypatch.setattr(system, "Path", lambda p: tmp_path if p == "/proc" else type(tmp_path)(p))
    assert system.gpu_by_process() == {"4242": 2 * 2**30 + 2**20}


def test_chosen_finished_tasks_leave_the_list(monkeypatch):
    monkeypatch.setattr(admin, "save_downloads", lambda: None)
    monkeypatch.setattr(admin, "TASKS", {k: {"status": s} for k, s in (("a", "done"), ("b", "failed"), ("c", "running"))})
    admin.task_clear(ids=["a", "c"])
    assert set(admin.TASKS) == {"b", "c"}  # a running one stays, whatever is asked
    admin.task_clear()
    assert set(admin.TASKS) == {"c"}


def test_chosen_finished_runs_leave_the_list(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "_load", lambda: None)
    monkeypatch.setattr(tools, "_save", lambda: None)
    monkeypatch.setattr(tools, "LOGS", tmp_path)
    monkeypatch.setattr(tools, "ANSWERS", tmp_path)
    monkeypatch.setattr(tools, "RUNS", {k: {"status": s} for k, s in (("a", "done"), ("b", "failed"), ("c", "running"))})
    assert tools.tool_forget({"ids": ["a", "c"]}) == "Removed from the list"
    assert set(tools.RUNS) == {"b", "c"}
    with pytest.raises(HikmaError):
        tools.tool_forget({"ids": []})  # nothing chosen is not "all of them"
    tools.tool_forget({})
    assert set(tools.RUNS) == {"c"}


@pytest.fixture
def noted(monkeypatch):
    log = []
    monkeypatch.setattr(health, "_faults", {})
    monkeypatch.setattr(events, "log_event", lambda kind, text, source="": log.append((kind, text)))
    return log


def test_a_fault_in_a_page_is_noted_once_an_hour(noted, monkeypatch):
    fault = {"where": "Processes", "error": "x is undefined", "stack": "at list.js:10"}
    health.page_error(fault)
    health.page_error(fault)
    assert len(noted) == 1 and noted[0][0] == "error" and "Processes" in noted[0][1]
    real = time.time
    monkeypatch.setattr(health.time, "time", lambda: real() + 3700)
    health.page_error(fault)
    assert len(noted) == 2


def test_a_browser_cannot_fill_the_activity_log(noted):
    for i in range(200):
        health.page_error({"where": "Now\nand a second line", "error": f"fault {i} " + "x" * 5000})
    assert len(noted) == health.FAULTS_KEEP
    assert all(len(text) < 320 and "\n" not in text for _, text in noted)
    with pytest.raises(HikmaError):
        health.page_error({"where": "", "error": ""})


def test_anyone_who_sees_a_page_may_report_its_fault():
    assert access.action_role("page-error") == "viewer"
    assert access.action_role("task-clear") != "viewer"


def test_the_demo_sorts_and_filters_like_the_real_one():
    world = demo.World()
    sizes = [i["size"] for i in world.gallery({"sort": "size"})["items"]]
    assert sizes == sorted(sizes, reverse=True)
    assert {i["type"] for i in world.gallery({"type": "video"})["items"]} == {"video"}
    assert len(world.processes()["items"]) > 60  # more than one page
