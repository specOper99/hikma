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
{ask}
out = pathlib.Path({outputs!r}) / "made" / "result.mp4"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(b"video")
print("@result", out, flush=True)
print("@progress 100 Done", flush=True)
"""

# With --ask the program stops after its pictures and asks, round after round, until the answer is "go".
ASKS = """
if "--ask" in args:
    import json, os
    answers, n = pathlib.Path(os.environ["HIKMA_TOOL_ANSWERS"]), 1
    pic = pathlib.Path({outputs!r}) / "made" / "still.png"
    pic.parent.mkdir(parents=True, exist_ok=True)
    pic.write_bytes(b"picture")
    while True:
        items = [dict(id="1", label="Scene 1", file=str(pic), text="a kite", edit=True), dict(id="2", label="Scene 2", text="a hill")]
        choices = [dict(id="go", label="Make the clips"), dict(id="redo", label="Redo the marked ones", marks=True)]
        ask = dict(id=f"stills-{{n}}", title="Are these pictures right?", items=items, choices=choices, wait=600, otherwise="it goes on")
        print("@ask " + json.dumps(ask), flush=True)
        while not (answers / f"stills-{{n}}.json").exists():
            time.sleep(0.05)
        got = json.loads((answers / f"stills-{{n}}.json").read_text())
        print("@answered", ask["id"], flush=True)
        print("answer", got["choice"], sorted(got["marks"].items()), flush=True)
        if got["choice"] == "go":
            break
        n += 1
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
        ("MADE", folder / "made.json"),
        ("ANSWERS", folder / "answers"),
        ("OUTPUTS", outputs),
    ):
        monkeypatch.setattr(tools, name, value)
    monkeypatch.setattr(tools, "RUNS", {})
    monkeypatch.setattr(tools, "PROCS", {})
    monkeypatch.setattr(tools, "_state", {"loaded": True, "watching": True, "launcher": "process"})
    said = []
    monkeypatch.setattr(tools.events, "log_event", lambda kind, text, source, meta=None: said.append((kind, text, meta)))
    prog = tmp_path / "my-tool"
    prog.write_text(SCRIPT.format(python=sys.executable, work=str(tmp_path), outputs=str(outputs), ask=ASKS.format(outputs=str(outputs))))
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
            {"name": "ask", "label": "Ask first", "kind": "check", "flag": "--ask"},
            {"name": "source", "label": "File", "kind": "file", "flag": "--file", "accept": [".wav", ".mp4"]},
        ],
    }
    other = {"name": "notes", "label": "Notes", "command": [str(prog)], "fields": []}
    parsed, problems = tools.parse([spec, other])
    assert not problems
    monkeypatch.setattr(tools, "TOOLS", parsed)
    monkeypatch.setattr(tools, "_from_settings", dict(parsed))
    monkeypatch.setattr(tools, "_settings_problems", [])
    monkeypatch.setattr(tools, "PROBLEMS", [])
    monkeypatch.setattr(tools, "_made", {})
    monkeypatch.setattr(tools, "EDITOR_DIRS", [])
    monkeypatch.setattr(tools.booking, "FILE", tmp_path / "gpu-claim.json")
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
    assert tools.summary() == {"n": 2, "running": [], "queued": []}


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


# ---------- a tool that asks before it goes on ----------


def asking(box, rid, ask_id, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        tools.tick()
        if (tools.RUNS[rid].get("ask") or {}).get("id") == ask_id:
            return next(r for r in tools.view()["runs"] if r["id"] == rid)["ask"]
        time.sleep(0.05)
    raise AssertionError(f"it did not ask {ask_id}")


def test_a_tool_asks_and_goes_on_with_the_answer(box):
    rid = tools.tool_run({"tool": "film", "values": {"idea": "a kite", "ask": True}}, "dashboard (phone)")["id"]
    q = asking(box, rid, "stills-1")
    assert q["title"] == "Are these pictures right?" and q["otherwise"] == "it goes on" and q["until"] == pytest.approx(q["since"] + 600)
    assert q["items"][0]["file"]["rel"] == "made/still.png" and q["items"][0]["edit"] and q["items"][1]["file"] is None
    assert [c["label"] for c in q["choices"]] == ["Make the clips", "Redo the marked ones"] and q["choices"][1]["marks"]
    assert tools.summary()["running"][0]["ask"] == "Are these pictures right?"
    assert ("ask", "Idea to film waits for your answer: Are these pictures right?") in [x[:2] for x in box.said]
    for body, why in (
        ({"ask": "stills-1", "choice": "later"}, "choose one of: Make the clips, Redo the marked ones"),
        ({"ask": "stills-1", "choice": "redo"}, "mark at least one item"),
        ({"ask": "stills-1", "choice": "redo", "marks": {"9": {}}}, "marks must name items"),
        ({"ask": "stills-1", "choice": "redo", "marks": {"2": {"text": "a mountain"}}}, "text of Scene 2 cannot be changed"),
        ({"ask": "stills-0", "choice": "go"}, "no longer open"),
    ):
        with pytest.raises(HikmaError, match=why):
            tools.tool_answer({"id": rid, **body})
    said = tools.tool_answer(
        {"id": rid, "ask": "stills-1", "choice": "redo", "marks": {"1": {"text": "a red kite"}, "2": {}}}, "dashboard (phone)"
    )
    assert said == "Answered: Redo the marked ones"
    file = tools.ANSWERS / rid / "stills-1.json"
    kept = json.loads(file.read_text())
    assert (
        kept["marks"] == {"1": {"text": "a red kite"}, "2": {}}
        and kept["by"] == "dashboard (phone)"
        and oct(file.stat().st_mode & 0o777) == "0o600"
    )
    shown = tools.view()["runs"][0]
    assert "ask" not in shown and shown["answered"]["choice"] == "Redo the marked ones"
    asking(box, rid, "stills-2")  # the program made them again and asks once more
    tools.tool_answer({"id": rid, "ask": "stills-2", "choice": "go", "marks": {"1": {}}})  # marks mean nothing to this choice
    r = until(box, rid, "done")
    assert r["ask"] is None and "ask" not in tools.summary()
    log = tools.log_text(rid)["text"]
    assert "answer redo [('1', {'text': 'a red kite'}), ('2', {})]" in log and "answer go []" in log and "@ask" not in log
    tools.tool_forget({"id": rid})
    assert not (tools.ANSWERS / rid).exists()


def test_a_run_that_ended_asks_nothing(box):
    rid = tools.tool_run({"tool": "film", "values": {"idea": "x", "ask": True}})["id"]
    asking(box, rid, "stills-1")
    tools.tool_cancel({"id": rid})
    assert "ask" not in tools.view()["runs"][0]
    with pytest.raises(HikmaError, match="no longer open"):
        tools.tool_answer({"id": rid, "ask": "stills-1", "choice": "go"})


def test_a_question_asked_again_after_a_stop_keeps_its_answer_and_a_tool_can_stop_waiting(box):
    q = {"id": "voice", "title": "Which voice?", "choices": [{"id": "a", "label": "The first"}, {"id": "b", "label": "The second"}]}
    r = {"id": "abc", "tool": "film", "label": "Idea to film", "by": "x", "status": "running", "results": [], "started": time.time()}
    tools.RUNS["abc"] = r
    tools.LOGS.mkdir(parents=True)
    log = tools.LOGS / "abc.log"
    log.write_text("@ask " + json.dumps(q) + "\n")
    tools._read(r)
    assert r["ask"]["id"] == "voice" and r["ask"]["until"] is None and tools.view()["runs"][0]["ask"]["items"] == []
    tools.tool_answer({"id": "abc", "ask": "voice", "choice": "b"})
    with log.open("a") as f:  # the power went before the program read the answer; carried on, it asks the same again
        f.write("@ask " + json.dumps(q) + "\n")
    tools._read(r)
    assert r["ask"] is None and [x[0] for x in box.said].count("ask") == 1
    assert json.loads((tools.ANSWERS / "abc" / "voice.json").read_text())["choice"] == "b"
    with log.open("a") as f:  # another question, which the program gives up waiting for
        f.write("@ask " + json.dumps({**q, "id": "music"}) + "\n")
    tools._read(r)
    assert r["ask"]["id"] == "music"
    with log.open("a") as f:
        f.write("@answered music\n@ask not json\n")
    tools._read(r)
    assert r["ask"] is None and r["last"] == "its question could not be shown: the question is not JSON"


@pytest.mark.parametrize(
    "q, why",
    [
        ({"title": "No id"}, "needs an id"),
        ({"id": "has space", "title": "x"}, "needs an id"),
        ({"id": "a", "title": "No choices"}, "one to four choices"),
        ({"id": "a", "title": "x", "choices": [{"id": str(i), "label": "c"} for i in range(5)]}, "one to four choices"),
        ({"id": "a", "title": "x", "choices": [{"id": "go", "label": "Go"}, {"id": "go", "label": "Again"}]}, "its own id"),
        ({"id": "a", "title": "x", "choices": [{"id": "go", "label": "Go", "marks": True}]}, "needs items"),
        (
            {"id": "a", "title": "x", "choices": [{"id": "go", "label": "Go"}], "items": [{"id": "1"}, {"id": "1"}]},
            "each item needs its own id",
        ),
        (
            {"id": "a", "title": "x", "choices": [{"id": "go", "label": "Go"}], "items": [{"id": str(i)} for i in range(41)]},
            "at most 40 items",
        ),
        ({"id": "a", "title": "x" * 50_000, "choices": [{"id": "go", "label": "Go"}]}, "too long"),
    ],
)
def test_a_question_that_is_wrong_says_what_is_wrong(q, why):
    with pytest.raises(HikmaError, match=why):
        tools.parse_ask(json.dumps(q))


def test_a_question_is_trimmed_to_what_the_page_can_show():
    q = tools.parse_ask(
        json.dumps(
            {
                "id": "a",
                "title": "  Two\nlines ",
                "text": "t" * 900,
                "wait": 5,
                "choices": [{"id": "go", "label": "Go " * 40}],
                "items": [{"id": "1", "file": "relative/path.png", "text": "x" * 3000, "edit": "yes"}],
            }
        )
    )
    assert q["title"] == "Two lines" and len(q["text"]) == 600 and q["wait"] == 30 and len(q["choices"][0]["label"]) == 40
    assert q["items"] == [{"id": "1", "label": "1", "text": "x" * 2000, "file": None, "edit": False}]


def test_answering_is_for_operators_and_the_phone_hears_of_a_question():
    from hikma import access, webhooks

    assert access.action_role("tool-answer") == "operator"
    assert "ask" in notify.NOTIFY_KINDS and "ask" in webhooks.KINDS and "ask" in notify.PUSH_STYLE


def test_the_demo_film_asks_about_its_pictures():
    from hikma import demo

    w = demo.World()
    w.post("tool-run", {"tool": "film", "values": {"idea": "x", "approve": True}})
    run = w.tool_runs[0]
    run["start"] -= 10
    r = w.tools()["runs"][0]
    assert r["status"] == "running" and r["progress"] == 30 and r["ask"]["id"] == "stills-1" and len(r["ask"]["items"]) == 3
    assert w.tools_summary()["running"][0]["ask"] == r["ask"]["title"]
    with pytest.raises(ValueError, match="mark at least one"):
        w.post("tool-answer", {"id": run["id"], "ask": "stills-1", "choice": "redo"})
    w.post("tool-answer", {"id": run["id"], "ask": "stills-1", "choice": "redo", "marks": {"2": {"text": "new words"}}})
    assert "ask" not in w.tools()["runs"][0]
    run["redo_until"] = 0
    again = w.tools()["runs"][0]["ask"]
    assert again["id"] == "stills-2" and again["items"][1]["text"] == "new words"
    assert w.post("tool-answer", {"id": run["id"], "ask": "stills-2", "choice": "go"}) == "Answered: Make the clips"
    r = w.tools()["runs"][0]
    assert "ask" not in r and r["answered"]["choice"] == "Make the clips"
    with pytest.raises(ValueError, match="no longer open"):
        w.post("tool-answer", {"id": run["id"], "ask": "stills-2", "choice": "go"})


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


# ---------- waiting in the queue, and one tool after another ----------


def test_a_run_can_wait_for_the_tool_to_be_free(box):
    first = tools.tool_run({"tool": "film", "values": {"idea": "a kite", "slow": True}})["id"]
    got = tools.tool_run({"tool": "film", "values": {"idea": "a boat"}, "queue": True}, "dashboard (phone)")
    assert got["message"] == "Idea to film waits in the queue" and box.said[-1][1] == "Idea to film added to the queue"
    waiting = tools.RUNS[got["id"]]
    assert waiting["status"] == "queued" and tools.summary()["queued"][0]["id"] == got["id"]
    assert tools.pump() == 0 and waiting["status"] == "queued"  # the film is still running
    assert json.loads(tools.FILE.read_text())[1]["status"] == "queued"  # it is kept over a restart
    tools.tool_cancel({"id": first})
    assert tools.pump(comfy_busy=True) == 0  # it uses the GPU, and ComfyUI is in the middle of a job
    assert tools.pump() == 1 and waiting["status"] == "running" and box.said[-1][1] == "Idea to film started from the queue"
    r = until(box, got["id"], "done")
    assert "'a boat'" in tools.log_text(r["id"])["text"]


def test_a_waiting_run_respects_a_booking_and_a_time_of_day(box):
    held = tools.booking.gpu_claim({"minutes": 30, "as": "tests"}, "a")
    got = tools.tool_run({"tool": "film", "values": {"idea": "a kite"}, "queue": True})
    assert tools.pump() == 0  # the GPU is booked by someone else
    tools.booking.gpu_release({"id": held["id"]}, "a")
    later = tools.tool_run({"tool": "notes", "values": {}, "at": "03:30"})
    r = tools.RUNS[later["id"]]
    assert r["status"] == "queued" and 0 < r["at"] - time.time() <= 86400 and time.localtime(r["at"])[3:5] == (3, 30)
    assert "waits in the queue for 03:30" in later["message"]
    assert tools.pump() == 1 and tools.RUNS[got["id"]]["status"] == "running" and r["status"] == "queued"
    assert tools.pump(now=r["at"] + 1) == 1 and r["status"] == "running"
    with pytest.raises(HikmaError, match="HH:MM"):
        tools.tool_run({"tool": "notes", "values": {}, "at": "soon"})
    until(box, got["id"], "done")
    until(box, later["id"], "done")


def test_the_holder_of_a_booking_can_queue_for_itself(box):
    held = tools.booking.gpu_claim({"minutes": 30, "as": "tests"}, "a")
    with tools.booking.allowing({"claim": held["id"]}):
        got = tools.tool_run({"tool": "film", "values": {"idea": "a kite"}, "queue": True}, "a")
    assert tools.RUNS[got["id"]]["claim"] == held["id"] and tools.pump() == 1
    until(box, got["id"], "done")


def test_one_tool_after_another_works_on_what_the_first_made(box):
    got = tools.tool_run(
        {
            "tool": "film",
            "values": {"idea": "a kite"},
            "then": [{"tool": "film", "values": {"idea": "again", "scenes": 2}, "into": "source"}],
        },
        "dashboard (phone)",
    )
    assert box.said[-1][1] == "Idea to film started, then Idea to film"
    step = next(r for r in tools.RUNS.values() if r.get("after") == got["id"])
    assert step["status"] == "queued" and step["shown"]["source"] == "the result of the step before"
    assert tools.pump() == 0  # the first is still running
    until(box, got["id"], "done")
    assert tools.pump() == 1 and step["shown"]["source"] == "result.mp4" and "values" not in step
    assert step["argv"][-3:] == ["--scenes=2", f"--file={box.outputs / 'made' / 'result.mp4'}", "again"]
    assert box.said[-1][1] == "Idea to film started on what Idea to film made"
    until(box, step["id"], "done")
    view = tools.view()["runs"]
    assert {r["id"]: r.get("after") for r in view}[step["id"]] == got["id"]


def test_a_chain_stops_where_a_step_fails_or_made_nothing_to_carry_on_with(box):
    then = [{"tool": "film", "values": {"idea": "y"}}, {"tool": "film", "values": {"idea": "z"}}]
    got = tools.tool_run({"tool": "film", "values": {"idea": "x", "fail": True}, "then": then})
    until(box, got["id"], "failed")
    assert tools.pump() == 0
    steps = [r for r in tools.RUNS.values() if r.get("after")]
    assert [r["status"] for r in steps] == ["cancelled", "cancelled"] and steps[0]["detail"] == "the step before it did not finish"
    assert box.said[-1][1] == "Idea to film was not started: the step before it did not finish"
    box.spec["fields"][-1]["accept"] = [".wav"]  # the film makes an .mp4: nothing for a field that wants a recording
    tools.TOOLS.update(tools.parse([box.spec])[0])
    got = tools.tool_run({"tool": "notes", "values": {}, "then": [{"tool": "film", "values": {"idea": "y"}, "into": "source"}]})
    until(box, got["id"], "done")
    tools.pump()
    step = next(r for r in tools.RUNS.values() if r.get("after") == got["id"])
    assert step["status"] == "cancelled" and "made no file ending in .wav" in step["detail"]


@pytest.mark.parametrize(
    "then, why",
    [
        ([{"tool": "nope"}], "no such tool"),
        ([{"tool": "notes"}], "Notes takes no file"),
        ([{"tool": "film", "values": {"idea": "y"}, "into": "idea"}], "say which of its files"),
        ([{"tool": "film", "values": {}, "into": "source"}], "Idea: this is needed"),
        ([{"tool": "film", "values": {"idea": "y", "source": {"output": "a.mp4"}}}], "is the result of the step before"),
        ([{"tool": "film", "values": {"idea": "y"}}] * 6, "at most 5 tools"),
        ("film", "at most 5 tools"),
    ],
)
def test_a_wrong_chain_starts_nothing(box, then, why):
    with pytest.raises(HikmaError, match=why):
        tools.tool_run({"tool": "film", "values": {"idea": "x"}, "then": then})
    assert not tools.RUNS


def test_a_waiting_run_can_be_taken_off_the_queue_with_what_follows_it(box):
    got = tools.tool_run({"tool": "film", "values": {"idea": "x"}, "queue": True, "then": [{"tool": "film", "values": {"idea": "y"}}]})
    assert tools.tool_cancel({"id": got["id"]}) == "Taken off the queue"
    assert [r["status"] for r in tools.RUNS.values()] == ["cancelled", "cancelled"] and tools.pump() == 0
    assert tools.tool_forget({}) == "2 removed from the list"
    for _ in range(tools.QUEUE):
        tools.tool_run({"tool": "notes", "values": {}, "queue": True})
    with pytest.raises(HikmaError, match="at most 20 runs can wait"):
        tools.tool_run({"tool": "notes", "values": {}, "queue": True})
    with pytest.raises(HikmaError, match="still running or waiting"):
        tools.tool_forget({"id": next(iter(tools.RUNS))})


# ---------- tools added in the dashboard ----------


def test_adding_tools_in_the_dashboard_is_off_until_the_settings_name_a_folder(box):
    made = {"name": "echo", "label": "Echo", "command": [str(box.prog)], "fields": [{"name": "text", "kind": "text", "required": True}]}
    assert tools.editor_view()["enabled"] is False and tools.view()["editor"] is False
    with pytest.raises(HikmaError, match="turned off"):
        tools.tool_save({"tool": made})
    tools.MADE.parent.mkdir(parents=True, exist_ok=True)
    tools.MADE.write_text(json.dumps([made]))  # a file left from before, or put there by hand: not read while it is off
    tools.load_tools()
    assert "echo" not in tools.TOOLS


def test_a_tool_added_in_the_dashboard_runs_only_a_program_from_the_owners_folders(box, monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "EDITOR_DIRS", [str(tmp_path)])
    made = {
        "name": "echo",
        "label": "Echo",
        "command": [str(box.prog), "--quiet"],
        "secret": "dropped",
        "fields": [{"name": "text", "kind": "text", "required": True, "hint": "", "nope": 1}],
    }
    assert tools.tool_save({"tool": made}, "dashboard (admin)") == "Echo added" and box.said[-1][1] == "Tool Echo added (my-tool)"
    saved = json.loads(tools.MADE.read_text())
    assert saved == [
        {
            "name": "echo",
            "label": "Echo",
            "command": [str(box.prog), "--quiet"],
            "fields": [{"name": "text", "kind": "text", "required": True}],
        }
    ]
    assert oct(tools.MADE.stat().st_mode & 0o777) == "0o600"
    shown = {t["name"]: t["made"] for t in tools.view()["tools"]}
    assert shown == {"film": False, "notes": False, "echo": True} and tools.view()["editor"]
    ed = tools.editor_view()
    assert ed["enabled"] and str(box.prog) in ed["programs"] and ed["made"][0]["name"] == "echo"
    r = until(box, tools.tool_run({"tool": "echo", "values": {"text": "hello"}})["id"], "done")
    assert "'--quiet', 'hello'" in tools.log_text(r["id"])["text"]
    assert tools.tool_save({"tool": {**made, "label": "Echo twice"}}) == "Echo twice saved" and tools.TOOLS["echo"]["label"] == "Echo twice"
    for wrong, why in (
        ({**made, "command": ["/bin/sh", "-c", "id"]}, "must be in one of the folders"),
        ({**made, "command": ["sh"]}, "must be in one of the folders"),
        ({**made, "name": "film"}, "a tool in the settings file has that name"),
        ({**made, "name": "Bad Name"}, "short name"),
        ({**made, "command": "rm -rf"}, "give its command as a list"),
        ({**made, "fields": [{"name": "x", "kind": "magic"}]}, "kind must be one of"),
        ({**made, "fields": [{"name": f"f{i}", "kind": "text"} for i in range(31)]}, "at most 30 fields"),
        ("echo", "give the tool"),
    ):
        with pytest.raises(HikmaError, match=why):
            tools.tool_save({"tool": wrong})
    link = tmp_path / "sneaky"
    link.symlink_to("/bin/sh")  # a link inside the folder is the owner's own doing; one outside it is refused
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "tool").symlink_to(box.prog)
    with pytest.raises(HikmaError, match="must be in one of the folders"):
        tools.tool_save({"tool": {**made, "command": [str(outside / "tool")]}})
    with pytest.raises(HikmaError, match="not added here"):
        tools.tool_delete({"name": "film"})
    waiting = tools.tool_run({"tool": "echo", "values": {"text": "x"}, "queue": True})["id"]
    with pytest.raises(HikmaError, match="running or waiting"):
        tools.tool_delete({"name": "echo"})
    tools.tool_cancel({"id": waiting})
    assert (
        tools.tool_delete({"name": "echo"}) == "Echo twice removed"
        and "echo" not in tools.TOOLS
        and json.loads(tools.MADE.read_text()) == []
    )


def test_a_made_tool_whose_program_left_the_folder_is_left_out_and_explained(box, monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "EDITOR_DIRS", [str(tmp_path)])
    tools.tool_save({"tool": {"name": "echo", "command": [str(box.prog)], "fields": []}})
    monkeypatch.setattr(tools, "EDITOR_DIRS", [str(tmp_path / "other")])
    tools.load_tools()
    assert "echo" not in tools.TOOLS and tools.view()["problems"][0].startswith("echo: the program must be in one of the folders")


def test_changing_tools_is_for_administrators():
    from hikma import access

    assert "tool-save" not in access.OPERATOR_ACTIONS and "tool-delete" not in access.OPERATOR_ACTIONS
    assert access.GET_ROLES["/api/tool-editor"] == "admin"


# ---------- a form that asks for little typing: lists, several of a list, alternatives, more options ----------


@pytest.fixture
def voices(box, monkeypatch):
    """A folder of saved voices, each with a sample, and a program that lists them with what they are."""
    folder = box.tmp / "voices"
    for name in ("Amal", "Idris", ".hidden", "two words"):
        (folder / name).mkdir(parents=True)
    (folder / "Amal" / "sample.wav").write_bytes(b"RIFFamal")
    (folder / "notes.txt").write_text("not a voice")
    lister = box.tmp / "list-voices"
    lister.write_text(
        f"#!{sys.executable}\nprint('Amal   a young woman, warm')\nprint('Idris')\nprint('../etc bad')\nprint('Amal again')\n"
    )
    lister.chmod(0o755)
    lists, problems = tools.parse_lists(
        {
            "voices": {"folder": str(folder), "sound": "sample.wav"},
            "named": {"command": [str(lister)], "folder": str(folder), "sound": "sample.wav"},
        }
    )
    assert not problems
    monkeypatch.setattr(tools, "LISTS", lists)
    monkeypatch.setattr(tools, "_lists_seen", {})
    return folder


def form(box, fields):
    parsed, problems = tools.parse([{**box.spec, "fields": fields}])
    assert not problems, problems
    return parsed["film"]


def test_a_list_gives_the_choices_that_are_on_the_machine_now(box, voices):
    assert tools.list_options("voices") == [{"value": "Amal", "note": "", "sound": True}, {"value": "Idris", "note": "", "sound": False}]
    assert tools.list_options("named") == [
        {"value": "Amal", "note": "a young woman, warm", "sound": True},
        {"value": "Idris", "note": "", "sound": False},
    ]  # the folders are the choices; the program says what each one is (its first word for a name counts)
    alone, _ = tools.parse_lists({"alone": {"command": tools.LISTS["named"]["argv"]}})
    tools.LISTS.update(alone)  # a program alone names the choices: a line that is no plain word is left out, and so is a second Amal
    assert [o["value"] for o in tools.list_options("alone")] == ["Amal", "Idris"]
    t = form(box, [{"name": "speaker", "label": "Voice", "kind": "choice", "flag": "--speaker", "from": "named"}])
    shown = tools.tool_public(t)["fields"][0]
    assert shown["options"] == ["Amal", "Idris"] and shown["notes"] == {"Amal": "a young woman, warm"} and shown["sounds"] == ["Amal"]
    assert "flag" not in shown
    assert tools.build(t, {"speaker": "Idris"})[0][-1] == "--speaker=Idris"
    with pytest.raises(HikmaError, match="choose one of Amal, Idris"):
        tools.build(t, {"speaker": "Nobody"})
    (voices / "Noor").mkdir()  # a voice saved a moment ago is there once the list is read again
    assert "Noor" not in [o["value"] for o in tools.list_options("voices")]
    assert "Noor" in [o["value"] for o in tools.list_options("voices", fresh=True)]
    assert tools.list_options("nothing") == []


def test_only_the_named_sound_of_a_listed_choice_is_given(box, voices):
    assert tools.list_sound("voices", "Amal") == voices / "Amal" / "sample.wav"
    for name, value in (("voices", "Idris"), ("voices", "../Amal"), ("voices", ".hidden"), ("nothing", "Amal"), ("voices", "")):
        with pytest.raises(HikmaError, match="nothing to listen to"):
            tools.list_sound(name, value)


@pytest.mark.parametrize(
    "raw,why",
    [
        ({"Bad Name": {"folder": "/tmp"}}, "short name"),
        ({"v": {}}, "a folder or a command"),
        ({"v": {"command": ["/no/such/program"]}}, "was not found"),
        ({"v": {"command": "ls"}}, "as a list"),
        ({"v": {"command": [sys.executable], "sound": "a.wav"}}, "needs folder"),
        ({"v": {"folder": "/tmp", "sound": "../a.wav"}}, "needs folder"),
    ],
)
def test_a_wrong_list_is_left_out_and_explained(raw, why):
    lists, problems = tools.parse_lists(raw)
    assert not lists and why in problems[0]


def test_a_choice_may_take_a_word_of_ones_own_only_where_the_settings_say_so(box):
    t = form(
        box,
        [
            {"name": "idea", "label": "Idea", "kind": "text", "required": True},
            {
                "name": "language",
                "label": "Language",
                "kind": "choice",
                "flag": "--language",
                "options": ["arabic", "english"],
                "other": True,
            },
            {"name": "shape", "label": "Shape", "kind": "choice", "flag": "--shape", "options": ["wide", "tall"]},
        ],
    )
    assert "--language=old  norse".replace("  ", " ") in tools.build(t, {"idea": "x", "language": " old  norse "})[0]
    for values, why in (
        ({"shape": "round"}, "choose one of"),
        ({"language": "a\nb"}, "one short line"),
        ({"language": "x" * 90}, "one short line"),
    ):
        with pytest.raises(HikmaError, match=why):
            tools.build(t, {"idea": "x", **values})


def test_several_of_a_list_reach_the_program_as_one_value(box, voices):
    t = form(
        box,
        [
            {"name": "idea", "label": "Idea", "kind": "text", "required": True},
            {"name": "tone", "label": "Tone", "kind": "tags", "flag": "--tone", "options": ["sad", "slower", "warm"], "most": 2},
            {"name": "more", "label": "More", "kind": "tags", "flag": "--more", "options": ["a"], "other": True},
            {"name": "who", "label": "Who", "kind": "tags", "flag": "--who", "from": "voices", "required": True},
        ],
    )
    argv, shown = tools.build(t, {"idea": "x", "tone": ["sad", "slower", "sad"], "more": "a, my own", "who": ["Idris"]})
    assert argv[2:] == ["--tone=sad, slower", "--more=a, my own", "--who=Idris", "x"] and shown["tone"] == "sad, slower"
    assert "--tone" not in " ".join(tools.build(t, {"idea": "x", "tone": [], "who": ["Amal"]})[0])
    for values, why in (
        ({"tone": ["sad", "slower", "warm"]}, "at most 2"),
        ({"tone": ["angry"]}, "choose from sad, slower, warm"),
        ({"tone": [1]}, "list of words"),
        ({"tone": 3}, "list of words"),
        ({"more": ["x" * 90]}, "one short line"),
        ({"who": []}, "this is needed"),
        ({"who": ["Nobody"]}, "choose from Amal, Idris"),
    ):
        with pytest.raises(HikmaError, match=why):
            tools.build(t, {"idea": "x", "who": ["Amal"], **values})


def test_fields_that_stand_for_one_another_take_one_answer(box):
    fields = [
        {"name": "idea", "label": "Idea", "kind": "text", "required": True},
        {
            "name": "speaker",
            "label": "A saved voice",
            "kind": "choice",
            "flag": "--speaker",
            "options": ["Amal"],
            "alt": "Voice",
            "alt_as": "Saved",
        },
        {"name": "voice", "label": "Describe the voice", "kind": "text", "flag": "--voice", "alt": "Voice"},
        {"name": "speed", "label": "Speed", "kind": "number", "flag": "--speed", "min": 0.5, "max": 2, "step": 0.05, "advanced": True},
        {
            "name": "take",
            "label": "Reading",
            "kind": "number",
            "flag": "--take",
            "min": 1,
            "max": 9,
            "step": 1,
            "section": "Fine tuning",
            "icon": "repeat",
        },
    ]
    t = form(box, fields)
    shown = {f["name"]: f for f in tools.tool_public(t)["fields"]}
    assert shown["speaker"]["alt"] == "Voice" and shown["speaker"]["alt_as"] == "Saved" and shown["voice"]["alt_as"] == "Describe the voice"
    assert shown["speed"]["advanced"] is True and shown["speed"]["step"] == 0.05 and shown["speed"]["whole"] is False
    assert shown["take"]["whole"] is True and shown["take"]["section"] == "Fine tuning" and shown["take"]["icon"] == "repeat"
    assert "--voice=an old man" in tools.build(t, {"idea": "x", "voice": "an old man", "speaker": None})[0]
    with pytest.raises(HikmaError, match="Voice: give A saved voice or Describe the voice, not both"):
        tools.build(t, {"idea": "x", "voice": "an old man", "speaker": "Amal"})
    for change, why in (
        ({"alt": "Voice", "required": True}, "stands for another"),
        ({"alt": "Voice", "default": "x"}, "stands for another"),
        ({"alt": "Alone"}, "two or more together"),
        ({"icon": "Not An Icon"}, "name of an icon"),
        ({"kind": "number", "min": 1, "max": 2, "step": 0}, "above zero"),
        ({"kind": "choice", "from": "nowhere"}, "must name a list"),
        ({"kind": "tags", "options": ["a,b"]}, "no comma"),
    ):
        _, problems = tools.parse(
            [{**box.spec, "fields": [*fields[:3], {"name": "x", "label": "X", "kind": "text", "flag": "--x", **change}]}]
        )
        assert problems and why in problems[0], (change, problems)


def test_the_words_of_tools_in_other_languages_come_from_the_settings():
    words, problems = tools.parse_words({"ar": {"Film": "فيلم", "Empty": "", "Number": 3}, "Arabic": {"a": "b"}, "fr": "x"})
    assert words == {"ar": {"Film": "فيلم"}}
    assert len(problems) == 3 and "2 of the texts" in problems[0]
    assert tools.parse_words(None) == ({}, [])


# ---------- the edges: where one more or one less makes the difference ----------


def field(**f):
    seen: set = set()
    return tools._field({"name": "x", **f}, seen)


def value(v, **f):
    return tools._value(field(**f), v)


def test_what_a_tool_and_its_fields_keep_of_long_texts(box):
    long = "w" * 400
    [t] = tools.parse([{**box.spec, "label": long, "detail": long, "fields": [{"name": "a", "label": long, "hint": long}]}])[0].values()
    assert (len(t["label"]), len(t["detail"]), len(t["fields"][0]["label"]), len(t["fields"][0]["hint"])) == (60, 300, 80, 200)
    f = field(section=long, alt=long, alt_as=long)
    assert (len(f["section"]), len(f["alt"]), len(f["alt_as"])) == (40, 40, 40)
    opts = field(kind="choice", options=[f"{i} {long}" for i in range(80)])["options"]
    assert len(opts) == 60 and len(opts[0]) == 60


@pytest.mark.parametrize(("given", "most"), [({}, 8), ({"most": 0}, 1), ({"most": 20}, 20), ({"most": 21}, 20), ({"most": 3}, 3)])
def test_how_many_of_a_list_may_be_chosen(given, most):
    assert field(kind="tags", options=["a", "b"], **given)["most"] == most
    assert "most" not in field(kind="choice", options=["a", "b"])


def test_the_length_of_a_text(box):
    assert field()["max"] == 4000 and field(max=0)["max"] == 1 and field(max=10**9)["max"] == 100_000
    assert value("abcde", max=5) == "abcde" and value("  one \n two  ") == "one two" and value(" one \n two ", long=True) == "one \n two"
    for bad in ("abcdef", "a\x00b"):
        with pytest.raises(HikmaError, match="at most 5"):
            value(bad, max=5)
    with pytest.raises(HikmaError, match="must be text"):
        value(5)


def test_numbers_and_their_steps(box):
    assert field(kind="number", min=3, max=3)["whole"] is True
    assert field(kind="number", min=0, max=1, step=0.5)["whole"] is False and field(kind="number", min=0, max=4, step=2)["whole"] is True
    assert field(kind="number", min=0.5, max=4, step=1)["whole"] is False
    assert value(2, kind="number", min=2, max=4) == "2" and value(4, kind="number", min=2, max=4) == "4"
    assert value(0.5, kind="number", min=0, max=1, step=0.5) == "0.5"
    for bad in ({"step": 0}, {"step": True}, {"step": "1"}, {"min": True}, {"max": "9"}):
        with pytest.raises(ValueError, match="x: "):
            field(kind="number", **bad)


def test_a_word_of_ones_own_has_eighty_letters_at_most(box):
    own = {"kind": "choice", "options": ["a"], "other": True}
    assert value("b" * 80, **own) == "b" * 80 and value(" two  words ", **own) == "two words"
    for bad in ("b" * 81, "two\nlines", 5):
        with pytest.raises(HikmaError, match="one short line"):
            value(bad, **own)
    tags = {"kind": "tags", "options": ["a", "b"], "other": True, "most": 2}
    assert value("a, mine", **tags) == "a, mine" and value(["a", "a", "b"], **tags) == "a, b"
    with pytest.raises(HikmaError, match="no comma"):
        value(["a", "x,y"], **tags)
    with pytest.raises(HikmaError, match="at most 2"):
        value(["a", "b", "c"], **tags)


def test_a_file_must_be_named_as_one(box):
    f = field(kind="file")
    for bad in ({}, {"other": "x"}, "a.wav"):
        with pytest.raises(HikmaError, match="choose a file"):
            tools.file_path(bad, f)


def test_the_words_of_other_languages_that_cannot_be_used_are_counted():
    good = {"Film": "فيلم", "k" * 400: "v" * 400}
    assert tools.parse_words({"ar": good}) == ({"ar": good}, [])
    got, problems = tools.parse_words({"ar": {**good, "k" * 401: "x", "y": "v" * 401, "z": " ", "n": 5}})
    assert got == {"ar": good} and problems == ["words: 4 of the texts under [tools.words.ar] are empty, too long or no text"]


def test_an_upload_needs_room_and_its_folder_is_closed_to_others(box, monkeypatch):
    room = type("Usage", (), {"free": 10 + 2 * 2**30})
    monkeypatch.setattr(tools.shutil, "disk_usage", lambda p: room)
    got = tools.upload(io.BytesIO(b"0123456789"), 10, "a.txt")
    assert (oct(tools.FOLDER.stat().st_mode)[-3:], oct((tools.UPLOADS / got["upload"]).stat().st_mode)[-3:]) == ("700", "700")
    with pytest.raises(HikmaError, match="free disk space"):
        tools.upload(io.BytesIO(b"01234567890"), 11, "a.txt")
    monkeypatch.setattr(tools, "UPLOAD_MAX", 10)
    with pytest.raises(HikmaError, match="files up to"):
        tools.upload(io.BytesIO(b"01234567890"), 11, "a.txt")
    f = tools.UPLOADS / got["upload"]
    age = f.stat().st_mtime
    assert tools.prune_uploads(age + 14 * 86400) == 0 and f.exists() and tools.prune_uploads(age + 14 * 86400 + 1) == 1 and not f.exists()


@pytest.mark.parametrize(
    ("seconds", "said"),
    [(0, "0 s"), (59.9, "59 s"), (60, "1 min 0 s"), (3599, "59 min 59 s"), (3600, "1 h 0 min"), (7325, "2 h 2 min")],
)
def test_how_long_it_took_in_words(seconds, said):
    assert tools._took(seconds) == said


def test_a_time_of_day_is_the_next_one(box):
    at = lambda *t: time.mktime((2027, 3, 5, *t, 0, 0, -1))
    now = at(10, 30, 0)
    assert tools._due("10:31", now) == at(10, 31, 0) and tools._due(" 9:05 ", now) == at(9, 5, 0) + 86400
    assert tools._due("10:30", now) == now + 86400, "now is over already"
    for bad in ("24:00", "10:60", "10", "", None):
        with pytest.raises(HikmaError, match="HH:MM"):
            tools._due(bad, now)


def logged(rid, text):
    tools.LOGS.mkdir(parents=True, exist_ok=True)
    with open(tools.LOGS / f"{rid}.log", "a", encoding="utf-8") as f:
        f.write(text)


def test_what_a_tool_prints_is_read_once_line_by_line(box):
    r = {**RUN, "id": "p", "results": [], "progress": None, "text": "", "last": None}
    tools._read(r)  # nothing printed yet: no file
    logged("p", "@progress 140 " + "t" * 300 + "\n@job " + "j" * 600 + "\nplain " + "l" * 400 + "\n@progress soon\n@prog")
    tools._read(r)
    assert (r["progress"], len(r["text"]), len(r["job"]), len(r["last"])) == (100, 200, 500, 300) and r["last"].startswith("plain")
    logged("p", "ress 5 half a line\n\n" + "".join(f"@result /o/{i}\n@result /o/{i}\n" for i in range(50)))
    tools._read(r)
    assert r["progress"] == 5 and r["text"] == "half a line" and r["last"].startswith("plain")
    assert r["results"] == [f"/o/{i}" for i in range(40)]
    pos = r["pos"]
    logged("p", "\nend\n")
    tools._read(r)
    assert r["last"] == "end" and r["pos"] == pos + 5


def asks_systemd(monkeypatch, state="LoadState=loaded\nActiveState=active\nSubState=running\nExecMainStatus=0", code=0):
    """The commands that would go to the user's service manager, which always answers with `state`."""
    seen = []
    monkeypatch.setattr(tools, "run", lambda cmd, timeout=30: (seen.append(cmd[2:]), (code, state))[1])
    return seen


def test_a_run_of_its_own_unit_is_stopped_and_let_go(box, monkeypatch):
    seen = asks_systemd(monkeypatch)
    tools.RUNS["u"] = {**RUN, "id": "u", "launcher": "systemd", "started": time.time() - 65}
    assert tools.tool_cancel({"id": "u"}, "me") == "Idea to film stopped"
    assert seen == [["stop", "hikma-tool-u.service"], ["reset-failed", "hikma-tool-u.service"]]
    assert tools.RUNS["u"]["status"] == "cancelled" and box.said[-1][:2] == ("action", "Idea to film stopped")
    with pytest.raises(HikmaError, match="not running"):
        tools.tool_cancel({"id": "u"})
    tools.RUNS["v"] = {**RUN, "id": "v", "launcher": "systemd", "started": time.time() - 65}
    seen = asks_systemd(monkeypatch, "LoadState=loaded\nActiveState=failed\nSubState=failed\nExecMainStatus=3")
    tools.tick()
    assert seen[1:] == [["stop", "hikma-tool-v.service"], ["reset-failed", "hikma-tool-v.service"]]
    assert tools.RUNS["v"]["detail"] == "it ended with code 3" and box.said[-1][:2] == (
        "job_failed",
        "Idea to film failed: it ended with code 3",
    )
    kept = json.loads(tools.FILE.read_text())
    assert next(r for r in (kept if isinstance(kept, list) else kept.values()) if r["id"] == "v")["status"] == "failed"


def test_a_program_that_does_not_stop_when_asked_is_killed(box, monkeypatch):
    sent, waits = [], []

    class Stubborn:
        pid = 4242

        def poll(self):
            return None

        def wait(self, seconds):
            waits.append(seconds)
            raise tools.subprocess.TimeoutExpired("x", seconds)

    monkeypatch.setattr(tools.os, "killpg", lambda pid, sig: sent.append((pid, sig)))
    tools.RUNS["k"] = {**RUN, "id": "k", "launcher": "process", "started": time.time()}
    tools.PROCS["k"] = Stubborn()
    tools.tool_cancel({"id": "k"})
    assert sent == [(4242, 15), (4242, 9)] and waits == [20] and tools.RUNS["k"]["status"] == "cancelled" and not tools.PROCS


def test_which_way_a_tool_is_started(box, monkeypatch):
    for program, code, want in (("/bin/systemd-run", 0, "systemd"), ("/bin/systemd-run", 1, "process"), (None, 0, "process")):
        tools._state["launcher"] = None
        monkeypatch.setattr(tools.shutil, "which", lambda name, path=None, p=program: p)
        asks_systemd(monkeypatch, "Version=257", code)
        assert tools.launcher() == want == tools.launcher()


def test_after_a_restart_each_run_is_dealt_with_and_counted(box, monkeypatch):
    counted, watched = {}, []
    monkeypatch.setattr(tools.levels, "went_on", lambda kept=0, lost=0: counted.update(kept=kept, lost=lost))
    monkeypatch.setattr(tools, "_watch", lambda: watched.append(1))
    monkeypatch.setattr(tools, "read", lambda path: "1000.0 5000.0")  # the computer is on since 1000 seconds
    monkeypatch.setattr(tools, "_where", lambda r: {"live": ("running", None), "odd": ("unknown", None)}.get(r["id"], ("gone", None)))
    unit = {**RUN, "launcher": "systemd", "started": time.time() - 500, "resumes": 3}
    tools.RUNS.update(
        live={**unit, "id": "live"},
        odd={**unit, "id": "odd"},  # no answer from the service manager: ask again later
        alone={**unit, "id": "alone"},
        cut={**unit, "id": "cut", "started": time.time() - 5000},  # it ran before the computer went off
        stop={**unit, "id": "stop", "status": "cancelling"},
        wait={**unit, "id": "wait", "status": "queued", "queued": 1},
        old={**unit, "id": "old", "status": "done"},
    )
    tools.start(wait=0)
    assert {k: r["status"] for k, r in tools.RUNS.items()} == {
        "live": "running", "odd": "running", "alone": "interrupted", "cut": "interrupted", "stop": "cancelled",
        "wait": "queued", "old": "done",
    }  # fmt: skip
    assert counted == {"kept": 3, "lost": 1} and watched == [1]
    tools.RUNS.clear()
    tools.start(wait=0)
    assert counted == {"kept": 0, "lost": 0} and watched == [1], "nothing to watch"


def test_carrying_on_only_what_can_be_carried_on(box, monkeypatch):
    base = {**RUN, "status": "failed", "started": time.time(), "job": "/j", "resumes": 0}
    tools.RUNS.update(
        a={**base, "id": "a", "status": "running"}, b={**base, "id": "b", "job": None}, c={**base, "id": "c", "tool": "notes"}
    )
    for rid, why in (("a", "still running"), ("b", "keeps no work"), ("c", "keeps no work"), ("none", "no such run")):
        with pytest.raises(HikmaError, match=why):
            tools.tool_resume({"id": rid})
    del tools.RUNS["a"]
    tools.RUNS["b"]["job"] = "/j"
    asked = []
    monkeypatch.setattr(tools.booking, "check", lambda what, source: asked.append((what, source)))
    monkeypatch.setattr(tools, "_launch", lambda r, argv: asked.append(argv[-2:]))
    assert tools.tool_resume({"id": "b"}, "me") == {"message": "Idea to film carries on where it stopped", "id": "b"}
    assert asked == [("Carrying on Idea to film", "me"), ["--job", "/j"]] and tools.RUNS["b"]["resumes"] == 1
    assert box.said[-1][1] == "Idea to film carried on"
    tools.RUNS["b"]["status"] = "interrupted"
    tools.tool_resume({"id": "b"}, auto=True)
    assert len(asked) == 3 and box.said[-1][1].endswith("by itself after the stop"), "it had the GPU before the stop: it does not ask again"

    def fails(r, argv):
        raise HikmaError("no room")

    tools.RUNS["b"]["status"] = "failed"
    monkeypatch.setattr(tools, "_launch", fails)
    with pytest.raises(HikmaError, match="no room"):
        tools.tool_resume({"id": "b"})
    assert tools.RUNS["b"]["status"] == "failed" and tools.RUNS["b"]["detail"] == "no room"


def test_a_run_waits_until_its_minute(box, monkeypatch):
    launched = []
    monkeypatch.setattr(tools, "_launch", lambda r, argv: launched.append(r["id"]))
    tools.RUNS["q"] = {
        **RUN,
        "id": "q",
        "tool": "notes",
        "status": "queued",
        "queued": 1,
        "started": 1,
        "at": 500,
        "argv": ["x"],
        "shown": {},
    }
    assert (tools.pump(now=499.9), tools.pump(now=500), tools.pump(now=501)) == (0, 1, 0) and launched == ["q"]
    assert tools.RUNS["q"]["started"] == 500 and box.said[-1][1].endswith("started from the queue")
    tools.RUNS["g"] = {**RUN, "id": "g", "tool": "gone", "status": "queued", "queued": 2, "started": 2}
    assert tools.pump() == 0 and tools.RUNS["g"]["detail"] == "its tool is no longer there"


def test_the_holder_of_the_gpu_is_told_apart_from_the_one_who_goes_ahead_anyway(box, monkeypatch):
    seen = asks_systemd(monkeypatch)
    tools._state["launcher"] = "systemd"
    monkeypatch.setattr(tools.booking, "claim", lambda: {"id": "c1"})
    for run_claim, passes, over, want in (
        ("c1", False, False, "CLAIM"),
        (None, True, False, "CLAIM"),
        (None, True, True, "OVER"),
        (None, False, False, "OVER"),
    ):
        monkeypatch.setattr(tools.booking, "passes", lambda held, p=passes: p)
        monkeypatch.setattr(tools.booking, "over", lambda o=over: o)
        tools._launch({**RUN, "id": "h", "claim": run_claim}, ["x"])
        assert f"--setenv=HIKMA_{want}=c1" in seen[-1], (run_claim, passes, over)
    assert oct(tools.FOLDER.stat().st_mode)[-3:] == "700"


def test_lists_are_asked_again_after_a_few_seconds(box, monkeypatch, tmp_path):
    (tmp_path / "voices/anna").mkdir(parents=True)
    now = [1000.0]
    monkeypatch.setattr(tools.time, "time", lambda: now[0])
    monkeypatch.setattr(tools, "LISTS", {"v": {"folder": tmp_path / "voices", "argv": None, "sound": None}})
    monkeypatch.setattr(tools, "_lists_seen", {})
    names = lambda **k: [x["value"] for x in tools.list_options("v", **k)]
    assert names() == ["anna"]
    (tmp_path / "voices/ben").mkdir()
    now[0] += tools.LIST_AGE - 0.1
    assert names() == ["anna"] and names(fresh=True) == ["anna", "ben"]
    (tmp_path / "voices/cleo").mkdir()
    now[0] += tools.LIST_AGE
    assert names() == ["anna", "ben", "cleo"]


def test_a_tool_that_was_removed_can_come_back_and_both_are_noted(box, monkeypatch):
    raw = {"name": "mine", "label": "Mine", "command": [str(box.prog)], "fields": []}
    monkeypatch.setattr(tools, "EDITOR_DIRS", [str(box.tmp)])
    offered = []
    monkeypatch.setattr(tools.undo, "offer", lambda what, back: offered.append((what, back)))
    tools._write_made([raw])
    tools.load_tools()
    tools.RUNS["m"] = {**RUN, "id": "m", "tool": "mine", "status": "queued"}
    with pytest.raises(HikmaError, match="running or waiting"):
        tools.tool_delete({"name": "mine"})
    tools.RUNS.clear()
    assert tools.tool_delete({"name": "mine"}, "me") == "Mine removed" and "mine" not in tools.TOOLS
    assert box.said[-1][:2] == ("action", "Tool Mine removed") and offered[0][0] == "removed the tool Mine"
    assert offered[0][1]() == "Mine is back" and "mine" in tools.TOOLS and tools._read_made() == [raw]
    assert oct(tools.FOLDER.stat().st_mode)[-3:] == "700"


def test_a_tool_that_works_is_not_changed_and_not_started_twice(box, monkeypatch):
    monkeypatch.setattr(tools, "EDITOR_DIRS", [str(box.tmp)])
    raw = {"name": "mine", "label": "Mine", "command": [str(box.prog)], "fields": []}
    tools.tool_save({"tool": raw})
    tools.RUNS["m"] = {**RUN, "id": "m", "tool": "mine", "started": 1}
    with pytest.raises(HikmaError, match="change it afterwards"):
        tools.tool_save({"tool": raw})
    tools.RUNS.update(
        f={**RUN, "id": "f", "started": 1},
        g={**RUN, "id": "g", "started": 1, "status": "failed", "job": "/j"},
    )
    with pytest.raises(HikmaError, match="already running"):
        tools.tool_resume({"id": "g"})
    assert tools.RUNS["g"]["status"] == "failed"


def test_what_the_ledger_and_the_list_keep_of_an_ending(box, monkeypatch):
    noted = []
    monkeypatch.setattr(tools.ledger, "finished", lambda key, row: noted.append((key, row["ok"], row["status"])))
    monkeypatch.setattr(tools, "_where", lambda r: ({"a": "done", "b": "failed", "c": "gone"}[r["id"]], 0))
    tools.RUNS.update({k: {**RUN, "id": k, "started": time.time(), "launcher": "process"} for k in "abc"})
    tools.tick()
    assert noted == [("tool:a", True, "done"), ("tool:b", False, "failed"), ("tool:c", False, "interrupted")]
    logged("a", "it said this\n")
    offered = []
    monkeypatch.setattr(tools.undo, "offer", lambda what, back: offered.append(back))
    assert tools.tool_forget({"id": "a"}) == "Removed from the list" and tools.tool_forget({}) == "2 removed from the list"
    assert not tools.RUNS and "tool" not in tools.FILE.read_text() and not (tools.LOGS / "a.log").exists()
    assert [b() for b in offered] == ["Back on the list", "2 are back on the list"]
    assert set(tools.RUNS) == {"a", "b", "c"} and (tools.LOGS / "a.log").read_text().strip() == "it said this"
    assert '"tool"' in tools.FILE.read_text()


def test_a_list_whose_program_fails_gives_no_choices(box, monkeypatch, tmp_path):
    prog = tmp_path / "list"
    prog.write_text("#!/bin/sh\necho anna the quiet one\necho -bad\nexit ${CODE:-0}\n")
    prog.chmod(0o755)
    monkeypatch.setattr(tools, "LISTS", {"v": {"folder": None, "argv": [str(prog)], "sound": None}})
    assert [(x["value"], x["note"]) for x in tools.list_options("v", fresh=True)] == [("anna", "the quiet one")]
    monkeypatch.setattr(tools, "ENV", {**tools.ENV, "CODE": "1"})
    assert tools.list_options("v", fresh=True) == []


def test_values_are_a_set_of_fields_and_an_upload_is_named_by_its_number(box):
    with pytest.raises(HikmaError, match="set of fields"):
        tools.build(tools.TOOLS["notes"], ["x"])
    (tools.UPLOADS / "plain").mkdir(parents=True)
    (tools.UPLOADS / "plain/a.wav").write_bytes(b"x")
    with pytest.raises(HikmaError, match="no longer here"):
        tools.file_path({"upload": "plain"}, field(kind="file"))


def test_a_file_that_is_not_what_it_says_is_not_kept(box):
    for data, name in ((b"%PDF-1.7 and more", "song.png"), (b"\x7fELF and more", "song.mp3"), (b"#!/bin/sh and more", "notes.txt")):
        with pytest.raises(HikmaError, match="not the kind of file"):
            tools.upload(io.BytesIO(data), len(data), name)
    assert not list(tools.UPLOADS.iterdir())


def test_only_a_tool_that_uses_the_gpu_asks_for_it_and_what_happened_is_saved(box, monkeypatch):
    asked = []
    monkeypatch.setattr(tools.booking, "check", lambda what, source: asked.append((what, source)))
    monkeypatch.setattr(tools, "_launch", lambda r, argv: None)
    saved = lambda: {r["id"]: r["status"] for r in json.loads(tools.FILE.read_text())}
    a = tools.tool_run({"tool": "notes", "values": {}}, "me")["id"]
    assert asked == [] and saved() == {a: "running"}
    b = tools.tool_run({"tool": "film", "values": {"idea": "a kite"}}, "me")["id"]
    assert asked == [("Starting Idea to film", "me")] and saved() == {a: "running", b: "running"}
    c = tools.tool_run({"tool": "notes", "values": {}, "queue": True}, "me")["id"]
    tools.RUNS[a]["status"] = "done"
    assert tools.pump(now=time.time()) == 1 and saved()[c] == "running"
    tools.RUNS[c]["status"] = "queued"
    tools.tool_cancel({"id": c})
    assert saved()[c] == "cancelled"
    with pytest.raises(HikmaError, match="no such run"):
        tools.log_text("none")
