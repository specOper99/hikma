"""Memory needs of image and video jobs are learned from past runs and checked before queuing."""

import pytest

from hikma import jobmem, studio
from hikma.util import HikmaError

GIB = 2**30


@pytest.fixture
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(jobmem, "FILE", tmp_path / "jobmem.json")
    monkeypatch.setitem(jobmem._mem, "data", None)
    jobmem._run.update(job=None, peak=0)
    return jobmem


def run_job(mem, job, sig, readings, ok=True):
    for r in readings:
        mem.tick(job, 1, measure=lambda _pid, r=r: r * GIB)
    mem.finished(job, sig, ok, 60)


def test_the_peak_of_a_job_is_kept_per_workflow(mem):
    run_job(mem, "a", "upscale", [20, 77, 40])
    run_job(mem, "b", "upscale", [20, 60])
    run_job(mem, "c", "image", [9, 12])
    assert mem.need("upscale") == {"peak": 77 * GIB, "runs": 2} and mem.need("image")["peak"] == 12 * GIB
    assert mem.need("never ran") is None
    mem._mem["data"] = None  # read back from disk, as after a restart
    assert mem.need("upscale")["peak"] == 77 * GIB


def test_failed_tiny_and_unknown_jobs_teach_nothing_and_old_runs_drop_out(mem):
    run_job(mem, "a", "x", [50], ok=False)
    run_job(mem, "b", "x", [0.5])
    run_job(mem, "c", None, [50])
    mem.finished("never-seen", "x", True, 5)
    assert mem.need("x") is None
    for i in range(8):
        run_job(mem, f"j{i}", "x", [30 if i == 0 else 10])
    assert mem.need("x") == {"peak": 10 * GIB, "runs": mem.KEEP}  # the early 30 GiB run is forgotten


def test_a_job_fits_when_the_memory_it_adds_leaves_the_reserve(mem):
    run_job(mem, "a", "upscale", [77])
    fits = mem.fit("upscale", None, available=100 * GIB, held=3 * GIB)
    assert fits["fits"] and fits["extra"] == 74 * GIB and fits["left"] == 26 * GIB
    assert not mem.fit("upscale", None, available=37 * GIB, held=3 * GIB)["fits"]  # a chat model is loaded
    assert mem.fit("upscale", None, available=20 * GIB, held=70 * GIB)["fits"]  # ComfyUI already holds the models
    assert mem.fit("new", None, available=1 * GIB, held=0) == {"known": False, "fits": True, "available": GIB, "held": 0}


def test_reading_a_process_memory():
    text = "drm-driver: amdgpu\ndrm-client-id: 42\ndrm-total-gtt: 2048 KiB\ndrm-total-vram: 1 MiB\n"
    assert jobmem.fdinfo_gtt(text) == ("42", 2048 * 1024)
    assert jobmem.rss("Name: python\nVmRSS:\t  1024 kB\n") == 1024 * 1024 and jobmem.rss("Name: kthread\n") == 0
    assert jobmem.footprint(None) == 0


def test_create_refuses_a_job_that_will_not_fit_unless_forced(mem, monkeypatch):
    graph = {"1": {"class_type": "KSampler", "inputs": {"seed": 1}}}
    monkeypatch.setattr(studio, "templates", lambda: [{"id": "t1", "name": "Upscale", "kind": "video", "graph": graph}])
    monkeypatch.setattr(studio.comfy, "comfy", lambda: {"up": True})
    monkeypatch.setattr(studio.comfy, "comfy_pid", lambda: None)
    monkeypatch.setattr(jobmem.system, "meminfo", lambda: {"MemAvailable": 30 * GIB})
    run_job(mem, "a", studio._signature(graph), [77])
    fit = studio.create_fit("t1")
    assert not fit["fits"] and "77 GiB" in fit["text"] and "Video mode" in fit["text"]
    with pytest.raises(HikmaError, match="Not enough free memory"):
        studio.create({"template": "t1"})
    sent = []
    monkeypatch.setattr(studio, "http", lambda url, data=None, timeout=3: sent.append(url) or {"prompt_id": "p1", "number": 1})
    monkeypatch.setattr(studio.events, "log_event", lambda *a, **k: None)
    assert studio.create({"template": "t1", "force": True}).startswith("Queued 1 job") and sent
    monkeypatch.setattr(jobmem.system, "meminfo", lambda: {"MemAvailable": 110 * GIB})
    assert studio.create_fit("t1")["fits"] and studio.create_fit("t1")["text"] is None
