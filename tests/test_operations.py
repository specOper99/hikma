"""The operations pages on the made-up computer: containers, ports, logins, log search, stopping programs, hardware."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hikma import config, health, ops, store
from hikma.util import HikmaError


def lines(*items):
    return "\n".join(json.dumps(i) for i in items)


def test_containers_with_what_they_use(machine):
    one = {"Names": "open-webui", "ID": "1", "Image": "img", "State": "running", "Status": "Up", "CreatedAt": "2026-12-21 10:00:00 +0300"}
    machine.says["docker ps"] = lines(one, {**one, "Names": "other"}) + "\nnot json"
    machine.says["docker stats"] = lines({"Name": "open-webui", "CPUPerc": "1%", "MemUsage": "5MiB / 9GiB"}, {"odd": 1}) + "\nnot json"
    a, b = ops.containers()["items"]
    assert (a["name"], a["managed"], a["mem"], a["created"]) == ("open-webui", True, "5MiB", "2026-12-21 10:00")
    assert not b["managed"] and "mem" not in b
    machine.says["docker restart other"] = "other"
    assert ops.container_action({"name": "other", "action": "restart"}) == "Container other: restart done"
    for body, why in (
        ({"name": "x", "action": "stop"}, "no such"),
        ({"name": "other", "action": "rm"}, "must be"),
        ({"name": "other", "action": "stop"}, "not found"),
    ):
        with pytest.raises(HikmaError, match=why):
            ops.container_action(body)
    machine.says["docker ps"] = (1, "the daemon is not running")
    assert ops.containers() == {"error": "the daemon is not running", "items": []}


def test_who_can_reach_which_port(machine):
    tail = 'users:(("prog",pid=5,fd=3))'
    machine.says["ss -tulnpH"] = "\n".join(
        [
            f"tcp LISTEN 0 1 127.0.0.1:{config.DASH_PORT} 0.0.0.0:* {tail}",
            "tcp LISTEN 0 1 0.0.0.0:22 0.0.0.0:*",
            "tcp LISTEN 0 1 [::]:22 [::]:*",
            "udp UNCONN 0 0 192.168.1.5%wlan0:68 0.0.0.0:*",
            "tcp LISTEN 0 1 100.64.0.9:8123 0.0.0.0:*",
            "tcp LISTEN 0 1 127.0.0.1:45678 0.0.0.0:*",
            "udp UNCONN 0 0 *:* *:*",
            "short line",
        ]
    )
    assert [(p["port"], p["scope"], p["name"], p["process"]) for p in ops.ports()] == [
        (22, "every network", "SSH", None),
        (68, "local network", None, None),
        (8123, "your tailnet", None, None),
        (config.DASH_PORT, "this machine", "This dashboard", "prog"),
    ]


def test_who_is_logged_in(machine, monkeypatch):
    machine.says["loginctl list-sessions"] = "3 1000 sam seat0\n4 1000 sam\nc1 42 gdm\nshort"
    machine.says["loginctl show-session 3"] = "Class=user\nRemote=no\nTTY=tty2\nService=gdm"
    machine.says["loginctl show-session 4"] = "Class=manager"
    monkeypatch.setattr(ops, "VISITORS", {"dashboard (phone)": {"last": 5}, "dashboard (tablet)": {"last": 9}})
    s = ops.sessions()
    assert [(x["id"], x["user"], x["remote"], x["host"]) for x in s["logins"]] == [("3", "sam", False, None)]
    assert [x["device"] for x in s["dashboard"]] == ["tablet", "phone"]


def test_searching_the_logs(machine):
    said = {"__REALTIME_TIMESTAMP": "1700000000000000", "PRIORITY": "3", "_SYSTEMD_UNIT": "a.service", "MESSAGE": "broken"}
    machine.says["journalctl"] = lines(said, {"MESSAGE": [104, 105], "SYSLOG_IDENTIFIER": "kernel"}) + "\nnot json"
    found = ops.log_search({"unit": "chat", "since": "prev", "level": "errors", "q": "a.b"})
    assert [(i["src"], i["msg"], i["p"]) for i in found["items"]] == [("kernel", "hi", 6), ("a", "broken", 3)], "newest first"
    assert machine.ran[-1].endswith(rf"-u {config.CHAT_UNIT} -b -1 --case-sensitive=false -g a\.b") and " -p 3 " in machine.ran[-1]
    for unit, word in (("dashboard", "--user -u"), ("all", "--since -1h")):
        ops.log_search({"unit": unit})
        assert word in machine.ran[-1]
    for u, target in ops.LOG_UNITS.items():
        ops.log_search({"unit": u, "since": "boot", "n": 99999})
        assert machine.ran[-1].endswith("-b") and "-n 2000" in machine.ran[-1] and ("-k" in machine.ran[-1]) == (target == "kernel")
    for bad in ({"unit": "x"}, {"since": "x"}, {"level": "x"}):
        with pytest.raises(HikmaError, match="bad filter"):
            ops.log_search(bad)


def test_only_ones_own_programs_are_stopped_and_only_the_one_that_was_meant(machine, monkeypatch):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        comm = Path(f"/proc/{child.pid}/comm").read_text().strip()
        for body, why in (
            ({"pid": child.pid, "signal": "stop"}, "term or kill"),
            ({"pid": 1}, "no such process"),
            ({"pid": 2**22 + 5}, "no such process"),
            ({"pid": os.getpid()}, "can't be stopped"),
            ({"pid": child.pid, "name": "another"}, "different program"),
        ):
            with pytest.raises(HikmaError, match=why):
                ops.proc_signal(body)
        with monkeypatch.context() as m:
            m.setattr(ops, "UID", -1)
            with pytest.raises(HikmaError, match="only your own"):
                ops.proc_signal({"pid": child.pid})
        assert child.poll() is None, "still running after all the refusals"
        assert ops.proc_signal({"pid": child.pid, "name": comm}).startswith("Sent stop to")
        assert child.wait(5) == -15
    finally:
        child.kill()


def test_the_hardware_page_on_whatever_computer_this_is(machine):
    machine.says["lsblk"] = json.dumps(
        {
            "blockdevices": [
                {
                    "name": "nvme9n1",
                    "size": 5,
                    "type": "disk",
                    "model": " Fast ",
                    "children": [{"name": "nvme9n1p1", "size": 4, "mountpoints": ["/"]}],
                },
                {"name": "sdz", "size": 5, "type": "disk", "rota": True},
                {"name": "loop0", "type": "loop"},
            ]
        }
    )
    h = ops.hardware()
    assert [(d["name"], d["kind"], d["model"], len(d["parts"])) for d in h["disks"]] == [
        ("nvme9n1", "NVMe SSD", "Fast", 1),
        ("sdz", "disk", "", 0),
    ]
    assert h["mem"]["total"] > 0 and h["uptime"] > 0
    ops.hardware()
    machine.says["lsblk"] = "not json"
    assert ops._disks() == []


def test_programs_are_listed_with_this_one_protected(machine):
    me = next(p for p in ops.processes()["items"] if p["pid"] == os.getpid())
    assert me["own"] and me["protected"] and me["rss"] > 0


def test_starts_and_whether_they_ended_well(machine):
    machine.says["journalctl --list-boots"] = json.dumps(
        [{"index": -2, "boot_id": "a", "last_entry": 1e6}, {"index": -1, "boot_id": "b"}, {"index": 0, "boot_id": "c"}]
    )
    machine.says["journalctl -b a"] = "Reached target"
    machine.says["journalctl -b b"] = (1, "")
    assert [(b["index"], b["clean"]) for b in ops.boots()] == [(0, None), (-1, False), (-2, True)]
    n = len(machine.ran)
    assert len(ops.boots()) == 3 and len(machine.ran) == n
    machine.says["journalctl --list-boots"] = "not json"
    ops._boots["t"] = 0
    assert ops.boots() == []


def test_a_backup_brings_the_settings_back(machine, tmp_data):
    store.write_json(tmp_data / "settings.json", {"energy_price": 5})
    saved = health.backup()
    assert saved["files"]["settings.json"] == {"energy_price": 5}
    store.write_json(tmp_data / "settings.json", {"energy_price": 9})
    assert "settings.json" in health.restore({"backup": saved})
    assert store.read_json(tmp_data / "settings.json") == {"energy_price": 5}
    assert store.read_json(tmp_data / "settings.before-restore") == {"energy_price": 9}
    for body, why in (
        ({}, "not a dashboard backup"),
        ({"backup": {"kind": "hikma-backup"}}, "nothing to restore"),
        ({"backup": {**saved, "files": {"settings.json": "text"}}}, "damaged"),
        ({"backup": {**saved, "files": {"../../evil": {}}}, "parts": ["../../evil"]}, "nothing to restore"),
    ):
        with pytest.raises(HikmaError, match=why):
            health.restore(body)
