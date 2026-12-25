"""Services the owner adds in the settings, and their line in the GPU memory breakdown."""

from hikma import config, system


def test_extra_services_are_checked_before_they_are_used():
    items = [
        {
            "name": "tts",
            "label": "Text to speech",
            "detail": "reads aloud",
            "kind": "user",
            "unit": "my-tts.service",
            "health": "http://127.0.0.1:1237/health",
        },
        {"name": "notes", "kind": "docker", "container": "notes-app"},
        {"name": "timer", "unit": "tidy.timer"},  # kind defaults to a user unit
    ]
    got, problems = config.extra_services(items, {"chat", "comfyui"})
    assert not problems and list(got) == ["tts", "notes", "timer"]
    assert got["tts"] == {
        "label": "Text to speech",
        "detail": "reads aloud",
        "kind": "user",
        "custom": True,
        "unit": "my-tts.service",
        "health": "http://127.0.0.1:1237/health",
    }
    assert got["notes"]["container"] == "notes-app" and got["notes"]["label"] == "notes" and got["timer"]["kind"] == "user"


def test_bad_entries_are_left_out_and_explained():
    bad = [
        {"name": "chat", "unit": "x.service"},  # a built-in name
        {"name": "Bad Name", "unit": "x.service"},
        {"name": "a", "kind": "user", "unit": "x.service; rm -rf /"},  # not a unit name
        {"name": "b", "kind": "docker", "container": "--privileged"},
        {"name": "c", "kind": "sudo", "unit": "x.service"},
        {"name": "d", "unit": "x.service", "health": "file:///etc/passwd"},
        {"name": "all", "unit": "x.service"},
        "not a table",
    ]
    got, problems = config.extra_services(bad, {"chat"})
    assert got == {} and len(problems) == len(bad)
    assert config.extra_services(None, set()) == ({}, [])


def test_the_memory_breakdown_gives_each_slot_a_fixed_colour():
    total = 10**15  # more than any machine has: the test must not depend on what runs here
    b = system.gpu_breakdown(total, None, {"Text to speech": None, "Trellis": None})
    assert [(x["name"], x["slot"]) for x in b[:3]] == [("Chat & speech servers", 1), ("ComfyUI", 2), ("Other apps", 3)]
    assert len(b) == 3  # a service that is not running gets no line
    import os

    running = system.gpu_breakdown(total, None, {"Text to speech": None, "Trellis": os.getpid()})
    assert [(x["name"], x["slot"]) for x in running[3:]] == [("Trellis", 5)]  # it keeps its own colour while the first one is stopped
    assert sum(x["bytes"] for x in b) == total  # the remainder is the servers that cannot be measured


def test_a_service_and_the_programs_it_started_count_together(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    for pid, kids in {"10": "11 12", "11": "13", "12": "", "13": ""}.items():
        (proc / pid / "task" / pid).mkdir(parents=True)
        (proc / pid / "task" / pid / "children").write_text(kids)
    real = system.Path
    monkeypatch.setattr(system, "Path", lambda p: real(str(p).replace("/proc", str(proc), 1)))
    assert system.with_children(10) == {"10", "11", "12", "13"} and system.with_children(12) == {"12"}
