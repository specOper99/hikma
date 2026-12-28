"""What Hikma reads from the computer and says about it: services, status, alerts, health and the setup check.

All of it on the made-up computer of conftest.py: nothing here starts, stops or asks anything real."""

import json
import time

import pytest

from hikma import comfy, config, doctor, health, llm, modes, services, status, system, tailscale
from hikma.util import HikmaError

GIB = 2**30


def unit(active="active", enabled="enabled", since=1_700_000_000, pid=42):
    return f"ActiveState={active}\nSubState=running\nUnitFileState={enabled}\nActiveEnterTimestamp=@{since}\nResult=success\nMainPID={pid}"


@pytest.fixture
def up(machine):
    """Everything runs and answers."""
    machine.says.update(
        {
            "systemctl --no-ask-password show": unit(),
            "systemctl --no-ask-password --user show": unit(pid=77),
            "docker inspect open-webui": "running|2026-12-21T16:55:01.123456789Z|always|healthy|99",
            "docker inspect ntfy": "running|2026-12-21T16:55:01Z|no||98",
            "tailscale status --json": json.dumps(
                {
                    "BackendState": "Running",
                    "Self": {"DNSName": "box.example.ts.net.", "UserID": 7},
                    "User": {"7": {"LoginName": "owner@example.com"}},
                    "Peer": {"a": {"HostName": "phone", "OS": "android", "Online": True, "TailscaleIPs": ["100.64.0.2"]}},
                }
            ),
            "tailscale serve status --json": json.dumps({"TCP": {str(p): {} for p, _, _ in list(config.SHARES.values())[:1]}}),
            "tailscale serve": "",
        }
    )
    machine.web.update(
        {
            config.LLAMA + "/health": {"status": "ok"},
            config.LLAMA + "/models": {
                "data": [{"id": "small", "status": {"value": "loaded"}}, {"id": "big", "status": {"value": "unloaded"}}]
            },
            config.COMFY + "/queue": {"queue_running": [], "queue_pending": []},
            config.COMFY + "/": "<html>",
            config.OPENWEBUI_URL: {"status": True},
            config.NTFY_URL: {"healthy": True},
            config.SPEECH_URL: {"status": "ok"},
        }
    )
    return machine


# ---------- services ----------


def test_a_unit_and_a_container_are_read_the_same_way(up):
    chat, web, alerts = (services.service_status(n) for n in ("chat", "openwebui", "alerts"))
    assert (chat["active"], chat["boot"], chat["since"], chat["pid"], chat["healthy"]) == ("active", True, 1_700_000_000, 42, True)
    assert (web["active"], web["sub"], web["boot"], web["pid"]) == ("active", "healthy", True, 99)
    assert web["since"] == 1_797_872_101, "Docker's time to the billionth of a second is understood"
    assert (alerts["sub"], alerts["boot"]) == ("running", False)
    assert web["boot_editable"] and not chat["boot_editable"]


@pytest.mark.parametrize(
    "said,active,since",
    [
        ("exited|2026-12-21T16:55:01Z|always||0", "inactive", None),
        ("restarting|x|always||5", "activating", None),
        ("running|not a time|always||x", "active", None),
        ((1, "no such object"), "missing", None),
    ],
)
def test_a_container_that_is_not_running(machine, said, active, since):
    machine.says["docker inspect"] = said
    info = services.docker_info("x")
    assert (info["active"], info["since"]) == (active, since)


def test_a_service_that_does_not_answer_is_running_but_not_healthy(up):
    up.web[config.LLAMA + "/health"] = None
    assert services.service_status("chat")["healthy"] is False


def test_the_speech_service_shows_the_name_of_its_model(up):
    up.says["systemctl cat"] = "ExecStart=/opt/llama-server -m /models/Whisper-Big-7B-Q4_K_M.gguf --port 1"
    assert "Whisper-Big-7B" in services.service_detail("speech")
    assert "Small-Model-7B" in services.service_detail("chat")


def test_starting_and_stopping_services(up):
    up.says["systemctl --no-ask-password stop"] = up.says["systemctl --no-ask-password --user stop"] = ""
    up.says["docker stop"] = up.says["docker restart"] = "open-webui"
    assert services.service_action("openwebui", "restart", "test") == "Open WebUI: restart done"
    assert services.service_action("all", "stop", "test").count("done") == len(config.ALL)
    order = [line.split()[-1] for line in up.ran if " stop " in line]
    assert order[-1] == config.CHAT_UNIT, "the chat server goes last"
    assert up.said() == ["Restarted Open WebUI", "Stopped all AI services"]
    assert status.recently_acted("chat"), "so the change is not logged a second time as something that happened by itself"


@pytest.mark.parametrize("name,action", [("chat", "explode"), ("nobody", "start")])
def test_an_unknown_service_or_action_is_refused(machine, name, action):
    with pytest.raises(HikmaError):
        services.service_action(name, action)
    assert machine.ran == []


@pytest.mark.parametrize("said,why", [("Interactive authentication required.", "polkit"), ("Job failed", "Job failed")])
def test_a_refused_service_action_says_why(machine, said, why):
    machine.says["systemctl"] = (1, said)
    with pytest.raises(HikmaError, match=why):
        services.service_action("chat", "restart")


def test_starting_at_boot(up):
    up.says["docker update"] = up.says["systemctl --no-ask-password --user disable"] = ""
    assert "starts at boot" in services.boot_action("openwebui", True)
    assert "does not start" in services.boot_action("comfyui", False)
    assert any("--restart unless-stopped" in line for line in up.ran)
    for name in ("chat", "nobody"):
        with pytest.raises(HikmaError):
            services.boot_action(name, True)
    up.says["docker update"] = (1, "no such container")
    with pytest.raises(HikmaError, match="no such container"):
        services.boot_action("openwebui", True)


def test_logs_come_from_the_right_place(up, tmp_path, monkeypatch):
    up.says.update({"journalctl --user -u": "a user line", "journalctl -u": "a system line", "docker logs --tail": "a container line"})
    (tmp_path / "comfy.log").write_text("one\rtwo\nthree\n")
    monkeypatch.setattr(services, "COMFY_LOG", tmp_path / "comfy.log")
    assert services.logs("dashboard") == "a user line"
    assert services.logs("chat", 5) == "a system line"
    assert services.logs("openwebui") == "a container line"
    assert services.logs("comfyui", 2) == "two\nthree"
    assert "-n 1000 " in [services.logs("chat", 99999), up.ran[-1]][1]
    with pytest.raises(HikmaError):
        services.logs("nobody")


# ---------- the whole status, and what is worth a warning ----------


def test_the_status_has_everything_a_page_asks_for(up):
    s = status.cached_status()
    assert s["host"] == "box.example.ts.net"
    assert [m["id"] for m in s["models"]] == ["small", "big"]
    assert {"alerts", "comfy_jobs", "devices", "events", "gpu", "mode", "settings", "shares", "ssh", "storage", "tasks", "tools"} <= set(s)
    assert s["mode"] == "chat"
    before = len(up.ran)
    assert status.cached_status() is s and len(up.ran) == before, "asked twice within two seconds, the computer is read once"
    assert "alerts" not in status.status(full=False)


def calm():
    """A status with nothing to say about it."""
    return {
        "machine": {
            "gpu": {"mem_used": 10 * GIB, "mem_total": 100 * GIB, "temp": 50, "power": 20},
            "cpu": {"temp": 50, "load": 1, "cores": 16},
            "ram": {"used": 20 * GIB, "total": 120 * GIB},
            "disk": {"used": 10, "total": 100, "free": 90},
        },
        "models": [{"id": "small", "status": "loaded"}],
        "comfy": {"up": True, "running": 0, "job_id": None},
        "services": [{"name": "chat", "label": "Chat server", "active": "active", "healthy": True, "since": 1}],
        "ups": None,
    }


def test_a_calm_machine_gives_no_alert(machine):
    assert status.alerts(calm()) == []


def change(s, path, value):
    *way, last = path.split("/")
    for k in way:
        s = s[int(k)] if isinstance(s, list) else s[k]
    s[last] = value


@pytest.mark.parametrize(
    "changes,key",
    [
        ({"machine/gpu/mem_used": 97 * GIB}, "gpu-mem"),
        ({"machine/gpu/mem_used": 80 * GIB, "comfy/running": 1}, "job-and-chat"),
        ({"services/0/active": "failed"}, "failed-chat"),
        ({"services/0/healthy": False}, "stuck-chat"),
        ({"machine/gpu/temp": 104}, "gpu-hot"),
        ({"machine/cpu/temp": 104}, "cpu-hot"),
        ({"machine/ram/used": 119 * GIB}, "ram-low"),
        ({"machine/disk/used": 99}, "disk"),
        ({"ups": {"status": "battery", "charge": 60, "runtime": 600}}, "ups-battery"),
    ],
)
def test_what_is_worth_a_warning(machine, changes, key):
    s = calm()
    for path, value in changes.items():
        change(s, path, value)
    assert key in [a["key"] for a in status.alerts(s)]


def test_a_service_that_just_started_is_not_called_stuck(machine):
    s = calm()
    s["services"][0].update(healthy=False, since=time.time() - 20)
    assert status.alerts(s) == []


def test_changes_nobody_made_here_are_written_down(machine):
    was, now = calm(), calm()
    was["services"] = [{"name": n, "label": n.title(), "active": a} for n, a in (("a", "active"), ("b", "active"), ("c", "inactive"))]
    now["services"] = [{"name": n, "label": n.title(), "active": a} for n, a in (("a", "failed"), ("b", "inactive"), ("c", "active"))]
    was["models"] = [{"id": i, "status": s} for i, s in (("w", "unloaded"), ("x", "sleeping"), ("y", "loaded"), ("z", "loaded"))]
    now["models"] = [
        {"id": i, "status": s} for i, s in (("w", "loaded"), ("x", "loaded"), ("y", "sleeping"), ("z", "unloaded"), ("new", "loaded"))
    ]
    status.detect_changes(None, now)
    assert machine.said() == []
    status.detect_changes(was, now)
    assert machine.said() == [
        "A failed",
        "B stopped",
        "C started",
        "Chat model w loaded",
        "Chat model x woke up",
        "Chat model y went to sleep (idle)",
        "Chat model z unloaded",
    ]


def test_a_change_made_here_is_not_written_down_twice(machine):
    was, now = calm(), calm()
    now["services"][0]["active"], now["models"][0]["status"] = "inactive", "unloaded"
    status.note_action("chat")
    status.note_action("model:small")
    status.detect_changes(was, now)
    assert machine.said() == []


@pytest.mark.parametrize(
    "end,word,text",
    [
        ("execution_success", "success", "ComfyUI job finished in 2 min 5 s"),
        ("execution_error", "error", "ComfyUI job failed in 2 min 5 s"),
    ],
)
def test_a_job_that_ended_is_written_down_with_its_time(machine, end, word, text):
    machine.web[config.COMFY + "/history"] = {
        "job1": {
            "status": {"status_str": word, "messages": [["execution_start", {"timestamp": 1000}], [end, {"timestamp": 126_000}]]},
            "prompt": [1, "job1", {"3": {"class_type": "KSampler", "inputs": {"steps": 4, "seed": 1}}}],
        }
    }
    was, now = calm(), calm()
    was["comfy"].update(job_id="job1", running=1)
    now["comfy"].update(job_id="job2", running=1, model="Flux")
    status.detect_changes(was, now)
    assert machine.said() == [text, "ComfyUI job started (Flux)"]
    assert comfy._job["id"] == "job2"


def test_a_long_history_is_averaged_and_a_strange_range_is_an_hour(monkeypatch):
    now = time.time()
    width = len(status.HISTORY[0]) if status.HISTORY else 6
    rows = [[now - 5 * i, *([float(i % 2)] * (width - 1))] for i in range(1500, 0, -1)]
    monkeypatch.setattr(status, "HISTORY", rows)
    out = status.history("21600")
    assert len(out) <= 361 and out[-1][0] == rows[-1][0]
    assert 0 < out[5][1] < 1, "averaged"
    assert len(status.history("an hour")) == len(status.history(3600))


# ---------- the modes ----------


def test_the_mode_is_read_from_what_runs(machine, monkeypatch):
    s = calm()
    s["services"] = [{"name": n, "active": "active"} for n in config.ALL]
    monkeypatch.setattr(modes, "_last", lambda: "chat")
    assert modes.current_mode(s) == "chat"
    monkeypatch.setattr(modes, "_last", lambda: "video")
    assert modes.current_mode(s) == "video"
    s["models"][0]["status"] = "unloaded"
    assert modes.current_mode(s) == "video"
    s["comfy"] = {"up": False}
    assert modes.current_mode(s) is None
    s["services"] = [{"name": n, "active": "inactive"} for n in config.ALL]
    assert modes.current_mode(s) == "off"


def test_chat_mode_starts_what_is_missing_and_loads_the_usual_model(up, monkeypatch):
    monkeypatch.setattr(llm, "memory_plan", lambda model, ms: {"ok": True})
    up.says["docker inspect open-webui"] = "exited||always||0"
    up.says["docker start"] = "open-webui"
    up.web[config.LLAMA + "/models"] = lambda url, data: (
        {"success": True} if data else {"data": [{"id": "small", "status": {"value": "unloaded"}}]}
    )
    up.web[config.COMFY + "/free"] = {}
    done = modes._chat("test")
    assert done[0] == "Open WebUI: start done" and "ComfyUI: models unloaded" in done
    assert any(url.endswith("/models/load") and data == {"model": "small"} for url, data in up.asked)


# ---------- readings ----------


def test_the_quick_readings_are_there_on_any_computer(machine):
    m = system.quick()
    assert m["ram"]["total"] > m["ram"]["used"] > 0 and m["disk"]["total"] > 0 and m["cpu"]["cores"] >= 1


def test_the_graphics_chip_is_read_from_the_kernel(machine, tmp_path, monkeypatch):
    hw = tmp_path / "hwmon/hwmon3"
    hw.mkdir(parents=True)
    for name, value in {
        "mem_info_gtt_used": 5,
        "mem_info_vram_used": 1,
        "mem_info_gtt_total": 100,
        "mem_info_vram_total": 10,
        "gpu_busy_percent": 42,
    }.items():
        (tmp_path / name).write_text(f"{value}\n")
    (hw / "temp1_input").write_text("61000\n")
    (hw / "power1_average").write_text("55500000\n")
    monkeypatch.setattr(system, "gpu_dir", lambda: tmp_path)
    assert system.quick()["gpu"] == {"mem_used": 6, "mem_total": 110, "busy": 42, "temp": 61.0, "power": 55.5}


def test_what_takes_the_disk(machine, monkeypatch):
    monkeypatch.setattr(system, "_storage", {"t": 0, "items": []})
    monkeypatch.setattr(system, "STORAGE", [("A", "/a"), ("B", "/b"), ("Gone", "/c")])
    machine.says.update({"du -sb /a": "10 /a", "du -sb /b": "2000 /b", "docker system df": "Images|1.5kB\nContainers|1GB\nodd"})
    system.refresh_storage()
    assert [(i["name"][:6], i["bytes"]) for i in system._storage["items"]] == [("Docker", 1_000_001_500), ("B", 2000), ("A", 10)]


# ---------- Tailscale ----------


def test_tailscale_names_the_owner_and_the_devices(up):
    info = tailscale.tailscale_info()
    assert (info["dns"], info["owner"]) == ("box.example.ts.net", "owner@example.com")
    assert info["peers"][0]["name"] == "phone" and info["peers"][0]["online"]
    n = len(up.ran)
    tailscale.tailscale_info()
    assert len(up.ran) == n, "remembered"


def test_without_tailscale_nothing_is_invented(machine, monkeypatch):
    info = tailscale.tailscale_info()
    assert (info["dns"], info["owner"], info["peers"]) == (None, None, [])
    monkeypatch.setattr(tailscale, "TAILSCALE", False)
    assert tailscale.tailscale_info() == {}


def test_sharing_over_tailscale(up):
    names = list(config.SHARES)
    assert [s["on"] for s in tailscale.shares()] == [True] + [False] * (len(names) - 1)
    other = next(n for n in names if n != "dashboard")
    assert "shared on Tailscale" in tailscale.share_action(other, True)
    assert "--bg" in up.ran[-1]
    assert "no longer shared" in tailscale.share_action(other, False)
    assert up.ran[-1].endswith("off")
    with pytest.raises(HikmaError, match="unknown share"):
        tailscale.share_action("nothing", True)
    with pytest.raises(HikmaError, match="command line"):
        tailscale.share_action("dashboard", False)
    up.says["tailscale serve"] = (1, "access denied")
    with pytest.raises(HikmaError, match="access denied"):
        tailscale.share_action(other, True)
    up.says["tailscale serve status --json"] = "not json"
    assert not any(s["on"] for s in tailscale.shares())


def test_tailscale_ssh(machine):
    machine.says["tailscale set"] = ""
    assert tailscale.ssh_action(True) == "Tailscale SSH: on" and machine.ran[-1].endswith("--ssh=true")
    machine.says["tailscale set"] = (1, "denied")
    with pytest.raises(HikmaError):
        tailscale.ssh_action(False)


# ---------- the Health page and the setup check ----------


@pytest.fixture
def sound(up, monkeypatch):
    up.says.update(
        {
            "systemctl --failed": "",
            "systemctl --user --failed": "",
            "systemctl is-active nohang": "active",
            "timedatectl": "yes",
            "journalctl --list-boots": json.dumps(
                [{"index": -1, "boot_id": "b1", "first_entry": 1e15, "last_entry": 2e15}, {"index": 0, "boot_id": "b2"}]
            ),
            "journalctl -b b1": "Reached target Power-Off",
        }
    )
    monkeypatch.setattr(health, "_get", lambda url, timeout=5: (200, b"ok"))
    monkeypatch.setattr(health.socket, "getaddrinfo", lambda *a: [])
    monkeypatch.setattr(status, "cached_status", lambda: {**calm(), "services": [services.service_status(n) for n in config.SERVICES]})
    monkeypatch.setattr(system, "disk", lambda: {"used": 50, "total": 100, "free": 50})
    return up


def by_name(found):
    return {i["name"]: i for i in found["items"]}


def test_a_sound_machine_has_no_bad_mark(sound):
    found = by_name(health.checks())
    for name in (
        "Chat API answers",
        "ComfyUI answers",
        "Tailscale connected",
        "Clock in sync",
        "Enough free memory",
        "Memory guard running",
        "GPU found",
    ):
        assert found[name]["ok"] is True, found[name]
    assert found["Last shutdown was clean"]["ok"] is True
    assert found["Alerts not muted"]["ok"] is True


def test_each_fault_gets_its_own_mark_and_a_way_out(sound, monkeypatch):
    sound.says.update(
        {
            "systemctl --failed": "backup.service loaded failed failed Backup",
            "systemctl is-active nohang": "inactive",
            "tailscale status --json": "not json",
            "timedatectl": "no",
            "journalctl -b b1": "",
            "docker inspect open-webui": "exited||always||0",
        }
    )
    monkeypatch.setattr(health, "_get", lambda url, timeout=5: (None, b"refused"))

    def no_dns(*a):
        raise OSError("no name server")

    monkeypatch.setattr(health.socket, "getaddrinfo", no_dns)
    monkeypatch.setattr(system, "disk", lambda: {"used": 97, "total": 100, "free": 3})
    hot = calm()
    hot["machine"]["ram"]["used"] = 118 * GIB
    hot["machine"]["gpu"]["temp"] = 99
    monkeypatch.setattr(status, "cached_status", lambda: {**hot, "services": [services.service_status(n) for n in config.SERVICES]})
    from hikma import notify

    notify.mute_set({"hours": 2})
    out = health.checks()
    found = by_name(out)
    bad = {n for n, i in found.items() if i["ok"] is False}
    assert {
        "Chat API answers",
        "No failed background services",
        "Tailscale connected",
        "Internet name lookup (DNS)",
        "Internet reachable",
        "Clock in sync",
        "Enough free memory",
        "Disk has room",
        "Temperatures normal",
        "Memory guard running",
        "Last shutdown was clean",
    } <= bad
    assert found["Open WebUI answers"]["ok"] is None and "on purpose" in found["Open WebUI answers"]["detail"]
    assert "backup.service" in found["No failed background services"]["detail"]
    assert found["Alerts not muted"]["ok"] is None and "muted until" in found["Alerts not muted"]["detail"]
    assert out["summary"]["bad"] == len(bad)
    assert all(found[n]["fix"] for n in bad - {"Clock in sync", "Temperatures normal"}), "each says what to do"


@pytest.mark.parametrize("rng,strips", [("24h", 48), ("7d", 56), ("nonsense", 56)])
def test_availability_counts_minutes_and_lists_incidents(machine, monkeypatch, rng, strips):
    minute = int(time.time() // 60)
    row = {str(minute - i): 1 for i in range(100)}
    row |= {str(minute - 50): 0, str(minute - 49): 0, str(minute - 10): 2, str(minute): 0}
    monkeypatch.setitem(health._up, "data", {"chat": row})
    monkeypatch.setattr(health, "_up_load", lambda: {"chat": row})
    monkeypatch.setattr(status, "cached_status", lambda: {"services": [{"name": "chat", "label": "Chat server"}]})
    got = next(s for s in health.uptime(rng)["services"] if s["name"] == "chat")
    assert got["label"] == "Chat server" and len(got["strip"]) == strips
    assert got["minutes"]["down"] == 3 and got["minutes"]["off"] == 1
    assert [round((i["end"] - i["start"]) / 60) for i in got["incidents"]] == [1, 2], "newest first; the last is still going on"
    assert got["availability"] == round(96 / 99 * 100, 2)


def test_the_setup_check_of_a_finished_machine_and_of_an_empty_one(up, monkeypatch):
    up.says.update({"systemctl --user is-enabled": "enabled", "loginctl show-user": "yes", "systemctl show -p LoadState": "loaded"})
    up.says["systemctl --user show -p LoadState"] = "loaded"
    good = {i["name"]: i["ok"] for i in doctor.report()["items"]}
    assert good["Starts with the computer"] and good["Runs without anyone logged in"] and good["Tailscale"]
    up.says.clear()
    up.web.clear()
    tailscale._ts_cache.clear()
    monkeypatch.setattr(doctor, "SERVICE_PROBLEMS", ["odd name"])
    out = doctor.report()
    bare = {i["name"]: i for i in out["items"]}
    assert not bare["Starts with the computer"]["ok"] and not bare["Tailscale"]["ok"] and bare["Your own services"]["ok"] is False
    assert out["summary"]["missing"] > 3
    assert all(i["fix"] for i in out["items"] if i["ok"] is False)


# ---------- what the chat server is doing ----------


def test_running_requests_show_their_phase_and_speed(up, monkeypatch):
    slot = {"id": 0, "id_task": 9, "is_processing": True, "n_prompt_tokens": 100, "n_prompt_tokens_processed": 40, "n_ctx": 4096}
    up.web[config.LLAMA + "/slots"] = [slot, {"id": 1, "is_processing": False}]
    models = [{"id": "small", "status": "loaded", "name": "Small"}, {"id": "big", "status": "unloaded"}]
    clock = [1000.0]
    monkeypatch.setattr(llm.time, "time", lambda: clock[0])
    first = llm.chat_jobs(models)
    assert [(j["name"], j["phase"], j["speed"]) for j in first] == [("Small", "reading", None)]
    clock[0] += 2
    slot.update(n_prompt_tokens_processed=100, next_token=[{"n_decoded": 50, "n_remain": 10}])
    later = llm.chat_jobs(models)[0]
    assert (later["phase"], later["speed"], later["elapsed"]) == ("writing", 25.0, 2)
    up.web[config.LLAMA + "/slots"] = "busy"
    assert llm.chat_jobs(models) == [] and llm._slot_seen == {}


SLOT = "box llama[1]: [5001] slot print_timing: id 0 | task 7 |"
LOG = f"""100.5 {SLOT} prompt eval time = 50.0 ms / 200 tokens ( 0.2 ms per token, 4000.00 tokens per second)
100.6 {SLOT} eval time = 2000.0 ms / 100 tokens ( 20.0 ms per token, 50.00 tokens per second)
100.7 {SLOT} draft acceptance = 0.75
100.8 box llama[1]: [5001] slot release: id 0 | task 7 | stop processing: n_tokens = 300
not a log line
101.0 box llama[1]: [5009] slot release: id 0 | task 8 | stop processing: n_tokens = 1"""


def test_finished_requests_are_read_from_the_log(machine):
    machine.says["journalctl -u " + config.CHAT_UNIT + " --no-pager -o cat -g"] = "spawning server instance with name=small on port 5001"
    machine.says["journalctl -u " + config.CHAT_UNIT + " -n 4000"] = LOG
    (it,) = llm.recent_chat()
    assert (it["model"], it["prompt_tokens"], it["gen_tokens"], it["speed"], it["draft"]) == ("small", 200, 100, 50.0, 75)
    n = len(machine.ran)
    assert llm.recent_chat() == [it] and len(machine.ran) == n


# ---------- ComfyUI ----------

GRAPH = {
    "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan.safetensors"}},
    "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "a quiet harbour"}},
    "3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20, "positive": ["2", 0]}},
}


def test_jobs_running_waiting_and_done(machine):
    machine.web[config.COMFY + "/queue"] = {"queue_running": [[1, "a", GRAPH]], "queue_pending": [[3, "c", GRAPH], [2, "b"]]}
    stamps = [["execution_start", {"timestamp": 1000}], ["execution_success", {"timestamp": 5000}]]
    machine.web[config.COMFY + "/history"] = {
        "old": {
            "prompt": [0, "old", GRAPH],
            "status": {"status_str": "success", "messages": stamps},
            "outputs": {
                "9": {
                    "images": [{"filename": "x.png", "type": "output", "subfolder": "s"}, {"filename": "t.png", "type": "temp"}],
                    "animated": [True],
                    "n": 1,
                }
            },
        },
        "cut": {"prompt": [5, "cut", GRAPH], "status": {"messages": [["execution_interrupted", {"timestamp": 9}]]}},
    }
    got = comfy.comfy_jobs()
    assert [(j["id"], j["state"]) for j in got["jobs"]] == [("a", "running"), ("b", "queued"), ("c", "queued")]
    assert [(d["id"], d["status"], d["took"], d["files"]) for d in got["done"]] == [
        ("cut", "interrupted", None, []),
        ("old", "success", 4, ["s/x.png"]),
    ]
    assert got["done"][1]["prompt"] == "a quiet harbour"
    machine.web.clear()
    assert comfy.comfy_jobs() is None


def test_stopping_and_removing_jobs(machine):
    machine.web[config.COMFY + "/queue"] = {"queue_running": [[1, "a", {}]], "queue_pending": [[2, "b", {}]]}
    machine.web[config.COMFY + "/interrupt"] = ""
    assert "Stopping" in comfy.comfy_cancel("a")
    assert "Stopping" in comfy.comfy_cancel("current")
    assert machine.asked[-1] == (config.COMFY + "/interrupt", {"prompt_id": "a"})
    assert "Removed" in comfy.comfy_cancel("b") and machine.asked[-1][1] == {"delete": ["b"]}
    with pytest.raises(HikmaError, match="no longer"):
        comfy.comfy_cancel("z")
    assert comfy.comfy_clear() == "Removed 1 queued job; the running job continues"
    with pytest.raises(HikmaError, match="generating right now"):
        comfy.comfy_free()
    machine.web[config.COMFY + "/queue"] = {"queue_running": [], "queue_pending": []}
    assert "Nothing is waiting" in comfy.comfy_clear()
    machine.web.clear()
    for ask in (lambda: comfy.comfy_cancel("a"), comfy.comfy_clear, comfy.comfy_free):
        with pytest.raises(HikmaError, match="not running"):
            ask()


def test_queuing_a_job_again_with_a_new_seed(machine):
    machine.web[config.COMFY + "/history/a"] = {"a": {"prompt": [1, "a", json.loads(json.dumps(GRAPH))]}}
    machine.web[config.COMFY + "/prompt"] = {"prompt_id": "n", "number": 4}
    assert "new seed (position 4)" in comfy.comfy_rerun("a")
    sent = machine.asked[-1][1]["prompt"]
    assert sent["3"]["inputs"]["seed"] != 5 and sent["2"] == GRAPH["2"]
    machine.web[config.COMFY + "/prompt"] = {"error": "bad"}
    with pytest.raises(HikmaError, match="did not accept"):
        comfy.comfy_rerun("a", new_seed=False)
    assert machine.asked[-1][1]["prompt"]["3"]["inputs"]["seed"] != 5
    with pytest.raises(HikmaError, match="not in ComfyUI's history"):
        comfy.comfy_rerun("b")


def test_the_step_of_a_running_job_comes_from_its_log(machine, tmp_path, monkeypatch):
    machine.web[config.COMFY + "/queue"] = {"queue_running": [[1, "a", GRAPH]], "queue_pending": []}
    log = tmp_path / "comfy.log"
    log.write_text("got prompt\nRequested to load WanModel\n 30%|###       | 6/20 [01:00<02:20, 10.0s/it]\r")
    monkeypatch.setattr(comfy, "COMFY_LOG", log)
    monkeypatch.setattr(comfy, "_job", {"id": "a", "start": time.time() - 60, "model": None})
    c = comfy.comfy()
    assert (c["model"], c["progress"], c["elapsed"]) == ("WanModel", {"step": 6, "total": 20, "eta": 140}, 60)
