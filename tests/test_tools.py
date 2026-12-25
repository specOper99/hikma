"""Your own tools: the settings, the form-to-command step, uploads, and a run from start to finish."""

import io
import json
import os
import sys
import time

import pytest

from hikma import admin, notify, tools
from hikma.util import HikmaError

SCRIPT = """#!{python}
import pathlib, sys, time
args = sys.argv[1:]
print("got", args, flush=True)
job = pathlib.Path({work!r}) / "job"
job.mkdir(exist_ok=True)
print("@job", job, flush=True)
print("@progress 40 Step one of two", flush=True)
if "--slow" in args:
    time.sleep(60)
if "--fail" in args:
    print("Stopped: the model did not answer", flush=True)
    sys.exit(1)
out = pathlib.Path({outputs!r}) / "made" / "result.mp4"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(b"video")
print("@result", out, flush=True)
print("@progress 100 Done", flush=True)
"""


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A throwaway tools folder, one tool that is a small real program, and no background thread."""
    folder, outputs = tmp_path / "tools", tmp_path / "outputs"
    outputs.mkdir()
    for name, value in (
        ("FOLDER", folder),
        ("UPLOADS", folder / "uploads"),
        ("LOGS", folder / "logs"),
        ("FILE", folder / "runs.json"),
        ("OUTPUTS", outputs),
    ):
        monkeypatch.setattr(tools, name, value)
    monkeypatch.setattr(tools, "RUNS", {})
    monkeypatch.setattr(tools, "PROCS", {})
    monkeypatch.setattr(tools, "_state", {"loaded": True, "watching": True, "launcher": "process"})
    said = []
    monkeypatch.setattr(tools.events, "log_event", lambda kind, text, source, meta=None: said.append((kind, text, meta)))
    prog = tmp_path / "my-tool"
    prog.write_text(SCRIPT.format(python=sys.executable, work=str(tmp_path), outputs=str(outputs)))
    prog.chmod(0o755)
    spec = {
        "name": "film",
        "label": "Idea to film",
        "command": [str(prog), "--quiet"],
        "gpu": True,
        "resume": ["--job", "{job}"],
        "fields": [
            {"name": "idea", "label": "Idea", "kind": "text", "required": True, "long": True},
            {"name": "scenes", "label": "Scenes", "kind": "number", "flag": "--scenes", "min": 2, "max": 12, "default": 5},
            {"name": "quality", "label": "Quality", "kind": "choice", "flag": "--quality", "options": ["fast", "best"]},
            {"name": "slow", "label": "Slow", "kind": "check", "flag": "--slow"},
            {"name": "fail", "label": "Fail", "kind": "check", "flag": "--fail"},
            {"name": "source", "label": "File", "kind": "file", "flag": "--file", "accept": [".wav", ".mp4"]},
        ],
    }
    other = {"name": "notes", "label": "Notes", "command": [str(prog)], "fields": []}
    parsed, problems = tools.parse([spec, other])
    assert not problems
    monkeypatch.setattr(tools, "TOOLS", parsed)
    return type("Box", (), {"said": said, "prog": prog, "outputs": outputs, "folder": folder, "spec": spec, "tmp": tmp_path})


def until(box, rid, status, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        tools.tick()
        if tools.RUNS[rid]["status"] == status:
            return tools.RUNS[rid]
        time.sleep(0.05)
    raise AssertionError(f"still {tools.RUNS[rid]['status']}, wanted {status}")


# ---------- the settings ----------


def test_a_good_tool_is_read(box):
    t = tools.TOOLS["film"]
    assert t["argv"] == [str(box.prog), "--quiet"] and t["gpu"] and [f["name"] for f in t["fields"]][:2] == ["idea", "scenes"]
    shown = tools.tool_public(t)
    assert "argv" not in shown and all("flag" not in f for f in shown["fields"])  # the page needs the form, not the command
    assert shown["fields"][1] == {
        "name": "scenes",
        "kind": "number",
        "label": "Scenes",
        "required": False,
        "hint": "",
        "min": 2,
        "max": 12,
        "whole": True,
        "default": 5,
    }


@pytest.mark.parametrize(
    "change,why",
    [
        ({"name": "Bad Name"}, "short name"),
        ({"command": "rm -rf /"}, "as a list"),
        ({"command": ["/no/such/program"]}, "was not found"),
        ({"resume": ["--again"]}, "names the job folder"),
        ({"icon": "<svg>"}, "icon"),
        ({"fields": [{"name": "a", "kind": "password"}]}, "kind must be"),
        ({"fields": [{"name": "a"}, {"name": "a"}]}, "its own short name"),
        ({"fields": [{"name": "a", "kind": "check"}]}, "needs the flag"),
        ({"fields": [{"name": "a", "flag": "; rm"}]}, "flag must look like"),
        ({"fields": [{"name": "a", "kind": "choice", "options": []}]}, "options"),
        ({"fields": [{"name": "a", "kind": "number", "min": 5, "max": 1}]}, "min and max"),
        ({"fields": [{"name": "a", "kind": "number", "min": 1, "max": 5, "default": 9}]}, "default"),
        ({"fields": [{"name": "a", "kind": "file", "accept": ["mp4"]}]}, "endings"),
    ],
)
def test_a_wrong_tool_is_left_out_and_explained(box, change, why):
    got, problems = tools.parse([{**box.spec, **change}])
    assert not got and len(problems) == 1 and why in problems[0]


def test_two_tools_cannot_share_a_name(box):
    got, problems = tools.parse([box.spec, box.spec])
    assert list(got) == ["film"] and "used twice" in problems[0]
    assert tools.parse("nonsense") == ({}, [])


# ---------- from the form to the command ----------


def test_the_command_is_built_without_a_shell(box):
    t = tools.TOOLS["film"]
    argv, shown = tools.build(t, {"idea": "  a kite; rm -rf ~ $(reboot)\nsecond line ", "scenes": 3, "quality": "best", "slow": True})
    assert argv == [str(box.prog), "--quiet", "--scenes=3", "--quality=best", "--slow", "a kite; rm -rf ~ $(reboot)\nsecond line"]
    assert shown == {"idea": "a kite; rm -rf ~ $(reboot)\nsecond line", "scenes": "3", "quality": "best", "slow": True}
    argv, _ = tools.build(t, {"idea": "x"})
    assert argv == [str(box.prog), "--quiet", "--scenes=5", "x"]  # the default, and nothing for what was left empty


@pytest.mark.parametrize(
    "values,why",
    [
        ({}, "Idea: this is needed"),
        ({"idea": "   "}, "Idea: this is needed"),
        ({"idea": "--job=/etc"}, "can't start with a hyphen"),
        ({"idea": "x", "scenes": 40}, "from 2 to 12"),
        ({"idea": "x", "scenes": 2.5}, "whole number"),
        ({"idea": "x", "scenes": True}, "from 2 to 12"),
        ({"idea": "x", "scenes": "3"}, "from 2 to 12"),
        ({"idea": "x", "quality": "ultra"}, "choose one of"),
        ({"idea": "x", "slow": "yes"}, "yes or no"),
        ({"idea": "x", "extra": 1}, "unknown field"),
        ({"idea": "x" * 5000}, "at most 4000"),
        ({"idea": "x", "source": "/etc/passwd"}, "choose a file"),
        ({"idea": "x", "source": {"output": "../../etc/passwd"}}, "no such file"),
        ({"idea": "x", "source": {"upload": "../../etc"}}, "no longer here"),
    ],
)
def test_bad_values_are_refused(box, values, why):
    with pytest.raises(HikmaError, match=why):
        tools.build(tools.TOOLS["film"], values)


def test_a_value_that_looks_like_an_option_stays_a_value(box):
    argv, _ = tools.build(tools.TOOLS["film"], {"idea": "x", "quality": "fast"})
    assert "--quality=fast" in argv
    t, _ = tools.parse(
        [{**box.spec, "fields": [{"name": "n", "kind": "text", "flag": "-n"}, {"name": "long", "kind": "text", "flag": "--name"}]}]
    )
    assert tools.build(t["film"], {"long": "--evil"})[0][-1] == "--name=--evil"  # one argument: it cannot be read as an option
    with pytest.raises(HikmaError, match="hyphen"):
        tools.build(t["film"], {"n": "-x"})


def test_files_come_from_an_upload_or_the_outputs_folder_only(box):
    t = tools.TOOLS["film"]
    (box.outputs / "films").mkdir()
    (box.outputs / "films/a.mp4").write_bytes(b"x")
    (box.outputs / "notes.txt").write_text("x")
    argv, shown = tools.build(t, {"idea": "x", "source": {"output": "films/a.mp4"}})
    assert f"--file={box.outputs / 'films/a.mp4'}" in argv and shown["source"] == "a.mp4"
    with pytest.raises(HikmaError, match=r"ending in \.wav \.mp4"):
        tools.build(t, {"idea": "x", "source": {"output": "notes.txt"}})
    secret = box.tmp / "secret.mp4"
    secret.write_bytes(b"x")
    os.symlink(secret, box.outputs / "link.mp4")
    with pytest.raises(HikmaError, match="no such file"):
        tools.build(t, {"idea": "x", "source": {"output": "link.mp4"}})  # a link that leads out of the folder


# ---------- uploads ----------


def test_upload_then_use(box):
    got = tools.upload(io.BytesIO(b"RIFF" * 1000), 4000, "../../My recording (1).wav")
    assert got["name"] == "My recording (1).wav" and got["size"] == 4000
    saved = list(tools.UPLOADS.glob("*/*.wav"))
    assert len(saved) == 1 and saved[0].read_bytes() == b"RIFF" * 1000 and saved[0].parent.parent == tools.UPLOADS
    assert saved[0].name == "My recording (1).wav"  # the tool sees the file under its own name
    argv, shown = tools.build(tools.TOOLS["film"], {"idea": "x", "source": {"upload": got["upload"]}})
    assert f"--file={saved[0]}" in argv and shown["source"] == "My recording (1).wav"


@pytest.mark.parametrize(
    "data,length,name,why",
    [
        (b"", 0, "a.wav", "empty"),
        (b"abc", 10, "a.wav", "cut short"),
        (b"abc", 3, "noending", "ending"),
        (b"abc", 3, ".bashrc", "ending"),
        (b"x", 10**13, "a.wav", "files up to"),
    ],
)
def test_bad_uploads_leave_nothing_behind(box, data, length, name, why):
    with pytest.raises(HikmaError, match=why):
        tools.upload(io.BytesIO(data), length, name)
    assert not tools.UPLOADS.exists() or not list(tools.UPLOADS.iterdir())


def test_old_uploads_are_removed_but_not_one_in_use(box):
    a = tools.upload(io.BytesIO(b"a"), 1, "old.wav")
    b = tools.upload(io.BytesIO(b"b"), 1, "used.wav")
    used = next((tools.UPLOADS / b["upload"]).iterdir())
    tools.RUNS["r"] = {"id": "r", "status": "running", "argv": ["x", f"--file={used}"]}
    assert tools.prune_uploads(now=time.time() + 20 * 86400) == 1
    assert used.exists() and not (tools.UPLOADS / a["upload"]).exists()


# ---------- a run ----------

RUN = {"tool": "film", "label": "Idea to film", "icon": "film", "status": "running", "ended": None, "by": "x", "progress": None, "text": ""}
RUN |= {"shown": {}, "argv": [], "results": [], "detail": "", "pos": 0}


def test_a_run_from_start_to_finish(box):
    got = tools.tool_run({"tool": "film", "values": {"idea": "a kite", "scenes": 3}}, "dashboard (phone)")
    assert got["message"] == "Idea to film started"
    r = until(box, got["id"], "done")
    assert r["progress"] == 100 and r["text"] == "Done" and r["job"] == str(box.tmp / "job")
    shown = tools.view()["runs"][0]
    assert shown["results"][0]["rel"] == "made/result.mp4" and shown["results"][0]["type"] == "video" and shown["results"][0]["size"] == 5
    assert shown["shown"] == {"idea": "a kite", "scenes": "3"} and "argv" not in shown and not shown["can_resume"]
    assert box.said[0][:2] == ("job", "Idea to film started")
    kind, text, meta = box.said[-1]
    assert kind == "job_done" and text.startswith("Idea to film finished in ") and text.endswith(": result.mp4") and "quiet" not in meta
    log = tools.log_text(got["id"])["text"]
    assert "'--scenes=3', 'a kite'" in log and "@progress" not in log
    saved = json.loads(tools.FILE.read_text())
    assert saved[0]["status"] == "done" and oct(tools.FILE.stat().st_mode & 0o777) == "0o600"
    assert tools.summary() == {"n": 2, "running": []}


def test_a_failed_run_says_why_and_can_be_carried_on(box):
    rid = tools.tool_run({"tool": "film", "values": {"idea": "x", "fail": True}})["id"]
    r = until(box, rid, "failed")
    assert r["detail"] == "Stopped: the model did not answer"
    assert box.said[-1][0] == "job_failed" and "the model did not answer" in box.said[-1][1]
    assert tools.view()["runs"][0]["can_resume"]
    tools.tool_resume({"id": rid})
    r = until(box, rid, "done")
    assert r["resumes"] == 1 and f"'--job', '{box.tmp / 'job'}'" in tools.log_text(rid)["text"]  # the kept work, not the form again


def test_cancel_stops_the_program(box):
    rid = tools.tool_run({"tool": "film", "values": {"idea": "x", "slow": True}})["id"]
    until(box, rid, "running")
    pid = tools.PROCS[rid].pid
    assert tools.summary()["running"][0]["label"] == "Idea to film" and tools.quiet()
    assert tools.tool_cancel({"id": rid}) == "Idea to film stopped"
    assert tools.RUNS[rid]["status"] == "cancelled" and not tools.quiet()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    with pytest.raises(HikmaError, match="not running"):
        tools.tool_cancel({"id": rid})


def test_one_run_of_a_tool_and_one_gpu_tool_at_a_time(box):
    rid = tools.tool_run({"tool": "film", "values": {"idea": "x", "slow": True}})["id"]
    with pytest.raises(HikmaError, match="already running"):
        tools.tool_run({"tool": "film", "values": {"idea": "y"}})
    other = tools.tool_run({"tool": "notes", "values": {}})["id"]  # it does not use the GPU: it may run next to the film
    until(box, other, "done")
    tools.TOOLS["notes"]["gpu"] = True
    with pytest.raises(HikmaError, match="uses the GPU too"):
        tools.tool_run({"tool": "notes", "values": {}})
    with pytest.raises(HikmaError, match="still running"):
        tools.tool_forget({"id": rid})
    tools.tool_cancel({"id": rid})
    assert tools.tool_forget({}) == "2 removed from the list" and tools.view()["runs"] == []
    with pytest.raises(HikmaError, match="no such tool"):
        tools.tool_run({"tool": "nope"})


def test_a_run_cut_off_by_a_power_cut_is_carried_on(box, monkeypatch):
    run = {
        **RUN,
        "id": "abc",
        "started": time.time() - 600,
        "progress": 40,
        "text": "Clip 2 of 5",
        "job": str(box.tmp / "job"),
        "resumes": 0,
    }
    run["launcher"] = "systemd"
    tools.RUNS["abc"] = run
    monkeypatch.setattr(
        tools, "run", lambda cmd, timeout=30: (0, "LoadState=not-found\nActiveState=inactive\nSubState=dead\nExecMainStatus=0")
    )
    monkeypatch.setattr(tools.threading, "Thread", lambda target, daemon=True: type("T", (), {"start": lambda self: target()})())
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
    tools.start(wait=0)
    assert [k for k, _, _ in box.said] == ["error", "job"] and "cut off after 10 min" in box.said[0][1] and "by itself" in box.said[1][1]
    r = until(box, "abc", "done")
    assert r["resumes"] == 1 and r["launcher"] == "process"


def test_a_run_is_not_carried_on_for_ever_or_when_turned_off(box, monkeypatch):
    base = {**RUN, "started": time.time(), "launcher": "process"}
    tools.RUNS.update(
        a={**base, "id": "a", "job": "/j", "resumes": 3},
        b={**base, "id": "b", "job": None, "resumes": 0},
        c={**base, "id": "c", "job": "/j", "status": "cancelling"},
    )
    monkeypatch.setattr(tools, "tool_resume", lambda *a, **k: pytest.fail("must not be carried on"))
    tools.start(wait=0)
    assert [tools.RUNS[k]["status"] for k in "abc"] == ["interrupted", "interrupted", "cancelled"]
    tools.RUNS["d"] = {**base, "id": "d", "job": "/j", "resumes": 0}
    monkeypatch.setattr(tools, "AUTO_RESUME", False)
    tools.start(wait=0)
    assert tools.RUNS["d"]["status"] == "interrupted" and tools.view()["runs"][0]["can_resume"]


@pytest.mark.parametrize(
    "answer,where",
    [
        ((0, "LoadState=loaded\nActiveState=active\nSubState=running\nExecMainStatus=0"), ("running", None)),
        ((0, "LoadState=loaded\nActiveState=active\nSubState=exited\nExecMainStatus=0"), ("done", 0)),
        ((0, "LoadState=loaded\nActiveState=failed\nSubState=failed\nExecMainStatus=1"), ("failed", 1)),
        ((0, "LoadState=not-found\nActiveState=inactive\nSubState=dead\nExecMainStatus=0"), ("gone", None)),
        ((1, "Failed to connect to bus"), ("unknown", None)),  # no answer is not an ending: ask again later
    ],
)
def test_reading_a_units_state(box, monkeypatch, answer, where):
    monkeypatch.setattr(tools, "run", lambda cmd, timeout=30: answer)
    assert tools._where({"id": "x", "launcher": "systemd"}) == where


def test_started_as_its_own_unit_where_there_is_a_user_manager(box, monkeypatch):
    seen = []
    monkeypatch.setattr(tools, "run", lambda cmd, timeout=30: (seen.append(cmd), (0, ""))[1])
    tools._state["launcher"] = "systemd"
    rid = tools.tool_run({"tool": "film", "values": {"idea": "a kite"}})["id"]
    cmd = seen[0]
    assert cmd[:2] == ["systemd-run", "--user"] and f"--unit=hikma-tool-{rid}.service" in cmd and "--property=RemainAfterExit=yes" in cmd
    assert cmd[cmd.index("--") + 1 :] == [
        str(box.prog),
        "--quiet",
        "--scenes=5",
        "a kite",
    ]  # after "--": never read as options of systemd-run
    monkeypatch.setattr(tools, "run", lambda cmd, timeout=30: (1, "Failed to start transient service unit"))
    with pytest.raises(HikmaError, match="could not be started"):
        tools.tool_run({"tool": "notes", "values": {}})
    assert [r["tool"] for r in tools.RUNS.values()] == ["film"]  # nothing is listed that never started


def test_only_the_newest_finished_runs_are_kept(box):
    for i in range(tools.KEEP + 5):
        tools.RUNS[f"r{i}"] = {"id": f"r{i}", "tool": "notes", "status": "done", "started": i, "results": []}
    tools.RUNS["live"] = {"id": "live", "tool": "notes", "status": "running", "started": -1, "results": []}
    tools.LOGS.mkdir(parents=True)
    (tools.LOGS / "r0.log").write_text("old")
    tools._save()
    assert len(tools.RUNS) == tools.KEEP + 1 and "live" in tools.RUNS and "r0" not in tools.RUNS and not (tools.LOGS / "r0.log").exists()


# ---------- the phone hears about the tool once, not about each of its steps ----------


def test_steps_of_a_running_tool_do_not_reach_the_phone(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "is_muted", lambda key=None: False)
    monkeypatch.setattr(
        notify,
        "notify_config",
        lambda: {"enabled": True, "kinds": {"job_done": True, "job_failed": True}, "min_job_seconds": 0, "topic": "t"},
    )
    monkeypatch.setattr(notify.webhooks, "send_all", lambda kind, text: sent.append(text))
    monkeypatch.setattr(notify.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda self: None})())
    notify.maybe_push("job_done", "ComfyUI job finished", {"took": 200, "quiet": True})
    assert sent == []
    notify.maybe_push("job_failed", "ComfyUI job failed", {"took": 200, "quiet": True})  # a failure is always told
    notify.maybe_push("job_done", "Idea to film finished", {"took": 900})
    assert sent == ["ComfyUI job failed", "Idea to film finished"]


# ---------- the list of background tasks ----------


def test_every_unfinished_download_is_listed_and_saved(tmp_path, monkeypatch):
    now = time.time()
    tasks = {
        f"d{i}": {
            "id": f"d{i}",
            "kind": "download",
            "status": "running" if i < 35 else "done",
            "started": now + i,
            "ended": None if i < 35 else now,
            "_h": None,
        }
        for i in range(80)
    }
    monkeypatch.setattr(admin, "TASKS", tasks)
    shown = admin.tasks_public()
    assert sum(t["status"] == "running" for t in shown) == 35 and sum(t["status"] == "done" for t in shown) == 30
    monkeypatch.setattr(admin, "DL_FILE", tmp_path / "downloads.json")
    admin.save_downloads()
    saved = json.loads((tmp_path / "downloads.json").read_text())
    assert sum(t["status"] == "running" for t in saved) == 35 and len(saved) == 65


def test_tools_in_the_settings_file_load_when_hikma_starts(tmp_path):
    """The settings are read at import. A field with a default once crashed there, before any test could see it."""
    import subprocess
    from pathlib import Path

    program = tmp_path / "prog"
    program.write_text("#!/bin/sh\n")
    program.chmod(0o755)
    (tmp_path / "config.toml").write_text(
        f'[dashboard]\ndata_dir = "{tmp_path / "data"}"\n[tools]\nupload_max_gib = 2\n'
        f'[[tools.list]]\nname = "film"\ncommand = ["{program}"]\n'
        'fields = [{ name = "scenes", kind = "number", flag = "--scenes", min = 2, max = 12, default = 5 },'
        ' { name = "shape", kind = "choice", flag = "--shape", options = ["wide", "tall"], default = "wide" },'
        ' { name = "idea", kind = "text", required = true }]\n'
        '[[tools.list]]\nname = "broken"\ncommand = ["/nowhere/at-all"]\n'
    )
    code = (
        "from hikma import tools; print(sorted(tools.TOOLS), len(tools.PROBLEMS), tools.UPLOAD_MAX // 2**30, "
        "tools.build(tools.TOOLS['film'], {'idea': 'x'})[0][1:])"
    )
    env = {**os.environ, "HIKMA_CONFIG": str(tmp_path / "config.toml"), "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    got = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-600:]
    assert got.stdout.strip() == "['film'] 1 2 ['--scenes=5', '--shape=wide', 'x']"
