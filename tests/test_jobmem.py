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
    assert not fit["fits"] and "77 GiB" in fit["text"] and "Unload the chat model to make room" in fit["text"]
    with pytest.raises(HikmaError, match="Not enough free memory"):
        studio.create({"template": "t1"})
    sent = []
    monkeypatch.setattr(studio, "http", lambda url, data=None, timeout=3: sent.append(url) or {"prompt_id": "p1", "number": 1})
    monkeypatch.setattr(studio.events, "log_event", lambda *a, **k: None)
    assert studio.create({"template": "t1", "force": True}).startswith("Queued 1 job") and sent
    monkeypatch.setattr(jobmem.system, "meminfo", lambda: {"MemAvailable": 110 * GIB})
    assert studio.create_fit("t1")["fits"] and studio.create_fit("t1")["text"] is None


def test_a_job_under_a_new_output_name_learns_from_the_same_nodes_and_models(mem):
    sig = lambda out, model="h3": f"KSampler|SaveVideo|{model}|{out}"
    for job, out, peak in (("a", "films/one/clip01", 58), ("b", "films/two/clip01", 61)):
        jobmem.tick(job, 1, measure=lambda pid, peak=peak: peak * 2**30)
        jobmem.finished(job, sig(out), True, 600)
    assert jobmem.need(sig("films/two/clip01")) == {"peak": 61 * 2**30, "runs": 1}  # its own runs come first
    assert jobmem.need(sig("films/three/clip01")) == {"peak": 61 * 2**30, "runs": 2, "like": True}
    assert jobmem.need(sig("films/three/clip01", "ltx")) is None and jobmem.need("") is None and jobmem.need("||x") is None
    fit = jobmem.fit(sig("films/three/clip01"), None, available=60 * 2**30, held=4 * 2**30)
    assert fit["known"] and fit["like"] and not fit["fits"] and fit["extra"] == 57 * 2**30
    assert jobmem.room(20 * 2**30, None, available=60 * 2**30, held=0)["fits"]


@pytest.fixture
def video(mem, monkeypatch):
    """A machine with one chat model loaded, one video template that peaked at 58 GiB, and a settable free memory."""
    from hikma import comfy, events, ledger, llm, modes, services

    graph = {"1": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "video/clip"}}}
    w = {"free": 52 * GIB, "models": [{"id": "big", "status": "loaded"}], "did": [], "graph": graph}
    monkeypatch.setattr(llm, "models", lambda: w["models"])
    monkeypatch.setattr(llm, "model_label", lambda m: "Big Model")
    monkeypatch.setattr(llm, "model_action", lambda m, a, src, **k: w["did"].append((a, m)) or f"Unloaded {m}")
    monkeypatch.setattr(studio, "templates", lambda: [{"id": "v", "name": "Clips", "kind": "video", "graph": graph}])
    monkeypatch.setattr(ledger, "largest", lambda what: None)
    monkeypatch.setattr(comfy, "comfy_pid", lambda: None)
    monkeypatch.setattr(jobmem.system, "meminfo", lambda: {"MemAvailable": w["free"]})
    monkeypatch.setattr(services, "service_status", lambda n: {"active": "active"})
    monkeypatch.setattr(modes, "SERVICES", {"comfyui": {}, "chat": {}})
    monkeypatch.setattr(modes, "LAST", mem.FILE.parent / "mode.json")
    monkeypatch.setattr(modes.booking, "check", lambda *a: None)
    monkeypatch.setattr(events, "log_event", lambda kind, text, src: w["did"].append(("log", text)))
    w["ran"] = lambda peak: (mem.tick("j", 1, measure=lambda pid: peak * GIB), mem.finished("j", studio._signature(graph), True, 60))
    return w


def test_video_mode_keeps_the_chat_model_when_video_jobs_fit_beside_it(video):
    from hikma import modes

    video["ran"](30)
    plan = studio.video_plan()
    assert (
        not plan["unload"]
        and plan["need"] == 30 * GIB
        and "Big Model can stay loaded" in plan["text"]
        and ", Clips, needed 30 GiB" in plan["text"]
    )
    said = modes.mode("video", "me")
    assert "can stay loaded" in said and not [d for d in video["did"] if d[0] == "unload"]
    assert ("log", "Switched to video mode: Big Model stays loaded, video jobs fit beside it") in video["did"]
    both = {"services": [{"name": n, "active": "active"} for n in modes.ALL], "models": video["models"], "comfy": {"up": True}}
    assert modes.current_mode(both) == "video"  # the button that was pressed stays lit, though a chat model is loaded
    modes.LAST.write_text('{"mode": "chat"}')
    assert modes.current_mode(both) == "chat"
    modes.LAST.write_text("not json")
    assert modes.current_mode(both) == "chat"
    assert "Unloaded big" in modes.mode("video", "me", unload=True)  # asked for by name: it goes all the same


def test_video_mode_unloads_when_the_largest_video_job_would_not_fit_or_none_was_measured(video):
    from hikma import modes

    plan = studio.video_plan()  # nothing measured yet: the safe side
    assert plan["unload"] and plan["need"] is None and "No video job has been measured here yet" in plan["text"]
    video["ran"](58)
    plan = studio.video_plan()
    assert plan["unload"] and "has to make room" in plan["text"] and "only 52 GiB is free beside it" in plan["text"]
    said = modes.mode("video", "me")
    assert said.splitlines()[-1] == "Unloaded big" and ("log", "Switched to video mode") in video["did"]
    video["models"] = [{"id": "big", "status": "unloaded"}]
    assert studio.video_plan() == {"model": None, "unload": False, "text": "No chat model is loaded."}
    assert modes.mode("video", "me") == "Already in video mode"


def test_video_mode_counts_the_video_jobs_that_tools_queued_themselves(video, mem):
    from hikma import comfy

    mem.tick("u", 1, measure=lambda pid: 80 * GIB)
    mem.finished("u", "CreateVideo|LoadVideo|UpscaleModelLoader|seedvr2|films/one/work/out0000", True, 900)
    mem.tick("p", 1, measure=lambda pid: 95 * GIB)
    mem.finished("p", "KSampler|SaveImage|big-image-model|pictures/poster", True, 60)  # not a video job: it does not count
    assert (
        comfy.video_signature("A|SaveImage|m|video/clip")
        and not comfy.video_signature("KSampler|SaveImage|m|out")
        and not comfy.video_signature("")
    )
    plan = studio.video_plan()
    assert plan["need"] == 80 * GIB and plan["unload"] and "a tool's job, needed 80 GiB" in plan["text"]


def test_a_tool_can_ask_whether_its_own_job_fits(video):
    video["ran"](58)
    other_name = {"1": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "films/new/clip01"}}}
    fit = studio.job_fit({"graph": other_name})
    assert fit["known"] and fit["like"] and not fit["fits"] and fit["peak"] == 58 * GIB
    video["free"] = 90 * GIB
    assert studio.job_fit({"graph": other_name})["fits"]
    assert studio.job_fit({"graph": {"1": {"class_type": "Other", "inputs": {}}}}) == {
        "known": False,
        "fits": True,
        "available": 90 * GIB,
        "held": 0,
    }
    with pytest.raises(HikmaError):
        studio.job_fit({})
