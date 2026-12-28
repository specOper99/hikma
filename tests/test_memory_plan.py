"""What a chat model needs, for one model or for the whole list, and the room on the disk."""

from collections import namedtuple

from hikma import comfy, llm, system

GIB = 2**30


def machine(monkeypatch, running=0, held=0, available=40 * GIB):
    asked = {"queue": 0, "gpu": 0}

    def queue():
        asked["queue"] += 1
        return {"up": True, "running": running, "pending": 0}

    def gpu(_total, _pid):
        asked["gpu"] += 1
        return [{"name": "ComfyUI", "bytes": held}]

    monkeypatch.setattr(comfy, "comfy", queue)
    monkeypatch.setattr(comfy, "comfy_pid", lambda: None)
    monkeypatch.setattr(system, "gpu_breakdown", gpu)
    monkeypatch.setattr(system, "meminfo", lambda: {"MemAvailable": available})
    monkeypatch.setattr(llm, "model_need", lambda m: 60 * GIB if m == "large" else 5 * GIB)
    monkeypatch.setattr(llm, "model_meta", lambda: {})
    return asked


def test_the_whole_list_is_measured_once(monkeypatch):
    asked = machine(monkeypatch, held=30 * GIB)
    monkeypatch.setattr(llm, "models", lambda: [{"id": "large", "status": "unloaded"}] * 28 + [{"id": "small", "status": "unloaded"}])
    report = llm.fit_report()
    assert asked == {"queue": 1, "gpu": 1}  # not once for each model: that took 1.5 seconds for 28 of them
    assert [p["ok"] for p in report] == [False] * 28 + [True]
    assert "would give back about 30 GiB" in report[0]["reason"]


def test_a_running_job_keeps_more_free_and_is_not_offered_up(monkeypatch):
    asked = machine(monkeypatch, running=1, held=30 * GIB)
    plan = llm.memory_plan("large", [])
    assert plan["comfy_job"] and plan["reserve"] == llm.MEM_RESERVE + llm.MEM_RESERVE_JOB
    assert "Wait for the ComfyUI job" in plan["reason"] and "give back" not in plan["reason"]
    assert asked["gpu"] == 0


def test_a_disk_with_nothing_left_for_its_owner_is_full(monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(system.shutil, "disk_usage", lambda _path: usage(1000, 950, 0))  # 50 are kept for root
    d = system.disk()
    assert d["used"] / d["total"] == 1 and d["free"] == 0
