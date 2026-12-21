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
