"""Downloads: picking up interrupted ones after a restart."""

import pytest

from hikma import admin
from hikma.util import HikmaError


def test_resume_body_from_new_and_old_records():
    new = {"body": {"repo": "o/r", "files": ["a.gguf"], "target": "chat", "preset": {"id": "m"}}}
    assert admin.resume_body(new) == new["body"]
    old = {"repo": "o/r", "files": ["a.gguf"], "target": "comfy:loras"}
    assert admin.resume_body(old) == {"repo": "o/r", "files": ["a.gguf"], "target": "comfy:loras"}
    assert admin.resume_body({"repo": "o/r"}) is None


def test_interrupted_downloads_are_restarted(monkeypatch):
    started = []
    monkeypatch.setattr(admin, "download_start", lambda body, source: started.append((body, source)) or "ok")
    monkeypatch.setattr(admin, "save_downloads", lambda: None)
    t = {"id": "x1", "kind": "download", "status": "failed", "interrupted": True, "repo": "o/r", "files": ["a.gguf"], "target": "chat"}
    monkeypatch.setitem(admin.TASKS, "x1", t)
    admin.resume_interrupted(delay=0)
    import time

    for _ in range(50):
        if started:
            break
        time.sleep(0.02)
    assert started == [({"repo": "o/r", "files": ["a.gguf"], "target": "chat"}, "restart")]
    assert not t["interrupted"] and "resumed" in t["detail"]


def test_two_processes_cannot_write_the_same_partial_file(tmp_path):
    first = admin.lock_job(tmp_path)
    with pytest.raises(HikmaError, match="already running"):
        admin.lock_job(tmp_path)
    first.close()
    admin.lock_job(tmp_path).close()  # free again once the first one ends


def test_starting_the_service_reads_the_saved_downloads_and_turns_saving_on(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(admin, "DATA", tmp_path)
    monkeypatch.setattr(admin, "TASKS", {})
    monkeypatch.setattr(admin, "DL_FILE", None)
    running = {"id": "d1", "kind": "download", "status": "running", "title": "x", "body": {"repo": "o/r", "files": ["a"], "target": "chat"}}
    (tmp_path / "downloads.json").write_text(json.dumps([running]))
    seen = []
    monkeypatch.setattr(
        admin, "resume_interrupted", lambda delay=15: seen.append([t["id"] for t in admin.TASKS.values() if t.get("interrupted")])
    )
    admin.start()
    assert seen == [["d1"]], "a download that was running when the service stopped is picked up"
    admin.TASKS["d2"] = {"id": "d2", "kind": "download", "status": "running", "_h": object()}
    admin.save_downloads()
    assert [t["id"] for t in json.loads((tmp_path / "downloads.json").read_text())] == ["d1", "d2"], "and new ones are written down"


@pytest.mark.parametrize(
    "name,role",
    [
        ("mmproj-F16.gguf", "vision"),
        ("nuqta-ocr-4b-mmproj-f16.gguf", "vision"),  # the word is not always first
        ("Model.heretic.mmproj-f16.gguf", "vision"),
        ("Ternary-27B-mmproj-BF16.gguf", "vision"),
        ("mtp-Model-Q8_0.gguf", "draft"),
        ("Model-Q8_0.gguf", "model"),
        ("summproject-7B.gguf", "model"),  # only as a word of its own
    ],
)
def test_what_a_model_file_is_for(name, role):
    assert admin.file_role(name) == role


def test_a_preset_gets_the_model_and_its_vision_file_whatever_the_order():
    d = "/models/x/"
    assert admin.preset_files([d + "a-mmproj-f16.gguf", d + "a-Q8_0.gguf"]) == (d + "a-Q8_0.gguf", d + "a-mmproj-f16.gguf", None)
    split = [d + "b-00002-of-00002.gguf", d + "b-00001-of-00002.gguf", d + "draft-b.gguf"]
    assert admin.preset_files(split) == (d + "b-00001-of-00002.gguf", None, d + "draft-b.gguf")
    assert admin.preset_files([d + "mmproj-only.gguf"]) == (None, d + "mmproj-only.gguf", None)


def test_a_download_waits_for_the_internet_after_a_power_cut(monkeypatch):
    """The router restarts too: the first tries cannot reach Hugging Face, a later one can."""
    import time

    tries = []

    def start(body, source):
        tries.append(body["repo"])
        if len(tries) < 3:
            raise HikmaError("could not reach Hugging Face: <urlopen error [Errno -3] Temporary failure in name resolution>")

    seen = []
    monkeypatch.setattr(admin, "download_start", start)
    monkeypatch.setattr(admin, "save_downloads", lambda: seen.append((t["interrupted"], t["detail"])))
    t = {
        "id": "x1",
        "kind": "download",
        "status": "failed",
        "interrupted": True,
        "body": {"repo": "o/r", "files": ["a.gguf"], "target": "chat"},
    }
    monkeypatch.setitem(admin.TASKS, "x1", t)
    admin.resume_interrupted(delay=0, waits=(0, 0, 0))
    for _ in range(100):
        if len(seen) == 3:
            break
        time.sleep(0.02)
    assert tries == ["o/r"] * 3
    assert seen[0] == (True, "stopped by a restart; waiting for the internet to come back"), "still marked, so a restart tries too"
    assert seen[2] == (False, "stopped by a restart; resumed as a new task")


def test_a_download_gives_up_when_the_internet_stays_away_or_the_file_is_gone(monkeypatch):
    import time

    def start(body, source):
        raise HikmaError("could not reach Hugging Face: timed out" if body["repo"] == "o/offline" else "Hugging Face answered 404")

    monkeypatch.setattr(admin, "download_start", start)
    monkeypatch.setattr(admin, "save_downloads", lambda: None)
    monkeypatch.setattr(admin, "TASKS", {})
    for name in ("offline", "gone"):
        admin.TASKS[name] = {"id": name, "kind": "download", "status": "failed", "interrupted": True, "body": {"repo": "o/" + name}}
    admin.resume_interrupted(delay=0, waits=(0,))
    for _ in range(100):
        if "could not resume" in admin.TASKS["offline"].get("detail", ""):
            break
        time.sleep(0.02)
    assert admin.TASKS["gone"] == {
        **admin.TASKS["gone"],
        "interrupted": False,
        "detail": "stopped by a restart; could not resume: Hugging Face answered 404",
    }
    assert (
        admin.TASKS["offline"]["detail"].endswith("could not reach Hugging Face: timed out") and not admin.TASKS["offline"]["interrupted"]
    )
