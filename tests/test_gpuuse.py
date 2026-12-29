"""Programs on the GPU that Hikma did not start."""

import pytest

from hikma import booking, gpuuse, now, status


@pytest.fixture
def procs(tmp_path, monkeypatch):
    """Invented processes: {pid: (comm, command line, cgroup)}; kfd is who computes."""
    known = {}
    monkeypatch.setattr(gpuuse, "KFD", tmp_path)
    monkeypatch.setattr(gpuuse, "read", lambda p, d=None: known[p.split("/")[2]][{"comm": 0, "cgroup": 2}[p.split("/")[3]]])
    monkeypatch.setattr(gpuuse, "name_of", lambda pid: known[pid][1])
    monkeypatch.setattr(gpuuse, "_seen", {})

    def add(pid, comm, name, group="0::/user.slice/app.scope", computes=False):
        known[pid] = (comm, name, group)
        if computes:
            (tmp_path / pid).mkdir()

    return add


def test_only_large_or_computing_programs_that_are_not_ours_count(procs):
    procs("1", "game", "game")
    procs("2", "python3", "train.py", computes=True)
    procs("3", "firefox", "firefox")  # draws its windows
    procs("4", "python3", "main.py", "0::/user.slice/app.slice/hikma-tool-run1.service", computes=True)
    procs("5", "ollama", "ollama", "0::/system.slice/docker-abc.scope")
    procs("6", "llama-server", "llama-server")
    g = 2**30
    held = {"1": 6 * g, "2": 1 * g, "3": 1 * g, "4": 9 * g, "5": 9 * g, "6": 40 * g}
    assert gpuuse.others(held, {"6"}) == [{"name": "game", "bytes": 6 * g}, {"name": "train.py", "bytes": g}]


def test_it_counts_while_it_works_and_a_little_after(procs):
    find = lambda: [{"name": "game", "bytes": 1}]
    gpuuse.note(90, False, 100, find)  # something of ours runs: whose load it is, nobody can tell
    gpuuse.note(5, True, 100, find)  # it only sits there
    assert gpuuse.busy(100) == []
    gpuuse.note(90, True, 100, find)
    assert gpuuse.busy(130) == ["game"]
    assert gpuuse.busy(100 + gpuuse.QUIET + 1) == []


def test_the_name_is_the_script_not_the_language(monkeypatch, tmp_path):
    monkeypatch.setattr(gpuuse, "read", lambda p, d=None: "python3")
    for args, name in {
        "python3\0-u\0/home/x/train.py\0--big": "train.py",
        "python3\0-m\0vllm.serve": "vllm.serve",
        "python3\0-c\0import secrets": "python3",
        "python3": "python3",
    }.items():
        (tmp_path / "c").write_text(args)
        monkeypatch.setattr(gpuuse, "Path", lambda p: tmp_path / "c" if "cmdline" in str(p) else __import__("pathlib").Path(p))
        assert gpuuse.name_of("1") == name


def test_the_gpu_is_not_free_while_one_works():
    s = {"comfy": {}, "tools": {}, "models": [], "gpu_others": ["game"]}
    assert booking.using(s) == [{"kind": "other", "text": "game, which Hikma did not start"}]


def test_the_sampler_asks_only_when_nothing_of_ours_runs(monkeypatch):
    asked = []
    monkeypatch.setattr(gpuuse, "note", lambda load, idle: asked.append((load, idle)))
    monkeypatch.setattr(status.llm, "chat_jobs", lambda models: [])
    cur = {"machine": {"gpu": {"busy": 80}}, "comfy": {}, "models": []}
    status.note_others(cur | {"comfy": {"running": 1}})
    status.note_others(cur | {"machine": {"gpu": {"busy": 3}}})
    assert not asked
    status.note_others(cur)
    assert asked == [(80, True)]


def test_the_strip_has_a_line_for_each_thing_that_runs(monkeypatch):
    monkeypatch.setattr(now.ledger, "usual", lambda kind, what: None)
    s = {
        "comfy": {"running": 1, "job_id": "j", "elapsed": 5, "model": "sdxl", "progress": {"step": 5, "total": 20, "eta": 40}},
        "tools": {"running": [{"id": "r", "tool": "film", "label": "Film", "progress": 3, "started": 0, "ask": "Right?"}]},
        "tasks": [{"id": "t", "kind": "download", "title": "Get it", "status": "running", "progress": 9}, {"status": "done"}],
        "gpu_others": ["game"],
    }
    got = now.strip(s, 10)
    assert [(x["kind"], x["pct"], x["page"]) for x in got] == [
        ("comfy", 25, "now"),
        ("tool", 3, "tools"),
        ("download", 9, "models"),
        ("other", None, "processes"),
    ]
    assert got[0]["left"] == 40
    s["tools"]["running"][0]["gpu"] = True  # the job in ComfyUI is the tool's own
    assert [x["kind"] for x in now.strip(s, 10)] == ["tool", "download", "other"]
