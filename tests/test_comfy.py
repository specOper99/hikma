import json
from pathlib import Path

from hikma import comfy

GRAPH = json.loads((Path(__file__).parent / "fixtures/workflow_t2v.json").read_text())


def test_describe_graph_finds_models_prompt_and_settings():
    d = comfy.describe_graph(GRAPH)
    assert d["models"] == ["video_model_int8"]
    assert d["loras"] == ["turbo_lora"]
    assert d["prompt"].startswith("A red fox")  # the positive prompt, not the negative one
    assert (d["seed"], d["steps"], d["size"], d["frames"]) == (1234, 8, "640×352", 73)
    assert d["kind"] == "video"
    assert d["output"] == "video/Fox_Test"


def test_negative_prompt_is_detected_through_links():
    assert comfy._negative_nodes(GRAPH) == {"4"}


def test_zeroed_positive_is_not_called_negative():
    g = {
        "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "a cat"}},
        "2": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["1", 0]}},
        "3": {"class_type": "KSampler", "inputs": {"positive": ["1", 0], "negative": ["2", 0]}},
    }
    assert "1" not in comfy._negative_nodes(g)


def test_describe_graph_handles_empty_input():
    assert comfy.describe_graph({})["prompt"] is None
    assert comfy.describe_graph(None)["models"] == []


def quiet_comfyui(monkeypatch, tmp_path, answers):
    """A ComfyUI whose answers come from a list: a dict is an answer, None is no answer in time."""
    log = tmp_path / "comfyui.log"
    log.write_text("Requested to load WAN21\n 50%|#####     | 3/6 [01:40<04:59, 99.71s/it]\n")
    monkeypatch.setattr(comfy, "COMFY_LOG", str(log))
    monkeypatch.setattr(comfy, "http", lambda url, data=None, timeout=3: answers.pop(0))
    monkeypatch.setattr(comfy, "comfy_pid", lambda: 4321)
    monkeypatch.setattr(comfy, "_seen", {"at": 0.0, "state": None})


def test_a_comfyui_that_answers_nobody_during_a_step_is_busy_not_down(monkeypatch, tmp_path):
    job = {"queue_running": [[1, "job-1", {}]], "queue_pending": [[2, "job-2", {}]]}
    quiet_comfyui(monkeypatch, tmp_path, [None, job, None, None])
    assert comfy.comfy() == {"up": False}  # never seen working: it is down
    assert not comfy.working_quietly()
    seen = comfy.comfy()
    assert seen["up"] and seen["running"] == 1 and seen["job_id"] == "job-1" and "quiet" not in seen
    quiet = comfy.comfy()  # no answer now, but it was on a job a moment ago and its process is there
    assert quiet["up"] and quiet["job_id"] == "job-1" and quiet["pending"] == 1 and quiet["quiet"] >= 0
    assert quiet["progress"] == {"step": 3, "total": 6, "eta": 299} and quiet["model"] == "WAN21"  # the log still tells how far it is
    assert comfy.working_quietly()
    monkeypatch.setattr(comfy, "comfy_pid", lambda: None)  # the process is gone: that is down
    assert comfy.comfy() == {"up": False} and not comfy.working_quietly()


def test_quiet_counts_as_busy_only_for_a_while_and_only_with_a_job(monkeypatch, tmp_path):
    idle = {"queue_running": [], "queue_pending": []}
    quiet_comfyui(monkeypatch, tmp_path, [idle, None, {"queue_running": [[1, "job-1", {}]], "queue_pending": []}])
    assert comfy.comfy()["running"] == 0
    assert comfy.comfy() == {"up": False}  # it had no job: silence is an outage
    assert comfy.comfy()["running"] == 1
    assert comfy.working_quietly() and not comfy.working_quietly(now=comfy._seen["at"] + comfy.QUIET_WHILE_BUSY + 1)


def test_a_busy_comfyui_stays_healthy_on_the_services_list(monkeypatch):
    from hikma import services

    monkeypatch.setattr(
        services, "unit_info", lambda kind, unit: {"active": "active", "sub": "running", "boot": True, "since": 1, "pid": 4321}
    )
    monkeypatch.setattr(services, "http", lambda url, data=None, timeout=3: None)
    monkeypatch.setattr(services.comfy, "working_quietly", lambda: True)
    assert services.service_status("comfyui")["healthy"] is True
    monkeypatch.setattr(services.comfy, "working_quietly", lambda: False)
    assert services.service_status("comfyui")["healthy"] is False


def test_progress_is_not_taken_from_the_job_before(monkeypatch, tmp_path):
    quiet_comfyui(monkeypatch, tmp_path, [{"queue_running": [[1, "job-2", {}]], "queue_pending": []}] * 2)
    log = tmp_path / "comfyui.log"
    stopped = "got prompt\n 50%|#####     | 3/6 [01:40<04:59, 99.71s/it]\nProcessing interrupted\nPrompt executed in 301.97 seconds\n"
    log.write_text(stopped + "got prompt\nRequested to load WAN21\n")
    assert "progress" not in comfy.comfy()  # the stopped job's 3 of 6 is not this job's
    log.write_text(log.read_text() + " 17%|#         | 1/6 [01:32<07:44, 92.88s/it]\n")
    assert comfy.comfy()["progress"]["step"] == 1
