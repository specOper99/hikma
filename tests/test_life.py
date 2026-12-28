"""The service from start to stop: a real server on an empty machine, with a stand-in for systemd's socket."""

import http.client
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hikma import life

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ask(port: int, path: str) -> tuple[int, bytes] | None:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        c.request("GET", path, headers={"Host": "monitor.example"})  # a monitor has no login, and another name for us
        r = c.getresponse()
        return r.status, r.read()
    except OSError:
        return None
    finally:
        c.close()


@pytest.fixture
def machine(tmp_path):
    """The dashboard on a machine with nothing on it: its own home, no services, no Tailscale."""
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        f'[dashboard]\ndata_dir = "{tmp_path}/data"\noutputs_dir = "{tmp_path}/out"\nupdate_check = false\n'
        f'[chat]\npresets = "{tmp_path}/none.ini"\nmodels_dir = "{tmp_path}"\n'
        + "".join(f"[{s}]\nenabled = false\n" for s in ("speech", "comfyui", "openwebui", "alerts", "tailscale"))
    )
    said = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    said.bind(str(tmp_path / "notify"))
    said.settimeout(10)
    port = free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("HIKMA_")}
    env |= {"HOME": str(tmp_path), "HIKMA_CONFIG": str(cfg), "PYTHONPATH": str(ROOT / "src"), "NOTIFY_SOCKET": str(tmp_path / "notify")}
    log = open(tmp_path / "log", "w+")  # noqa: SIM115 - closed below, after the process
    p = subprocess.Popen([sys.executable, "-m", "hikma", "serve", "--port", str(port)], env=env, stdout=log, stderr=log)
    yield p, port, said, tmp_path
    if p.poll() is None:
        p.kill()
        p.wait()
    said.close()
    log.close()


def test_a_service_starts_says_that_it_is_well_and_stops(machine):
    p, port, said, folder = machine
    began = time.monotonic()
    while (ask(port, "/readyz") or (0,))[0] != 200:
        assert p.poll() is None and time.monotonic() - began < 15, (folder / "log").read_text()
        time.sleep(0.05)
    ready = time.monotonic() - began
    assert ready < 5, f"{ready:.1f} s from start to ready"
    assert said.recv(100) == b"READY=1" and said.recv(100) == b"WATCHDOG=1"
    quick = []
    for _ in range(9):
        t = time.monotonic()
        assert ask(port, "/livez") == (200, b"ok")
        quick.append(time.monotonic() - t)
    assert sorted(quick)[4] < 0.05, quick
    assert ask(port, "/api/status")[0] == 403, "nothing else is told to a stranger"
    assert (folder / "data/version.json").exists()

    began = time.monotonic()
    p.send_signal(signal.SIGTERM)
    assert p.wait(timeout=10) == 0
    assert time.monotonic() - began < 5
    assert said.recv(100) == b"STOPPING=1"
    log = (folder / "log").read_text()
    assert "msg=stopped " in log and "level=error" not in log and "Traceback" not in log, log
    assert (folder / "data/history.json").exists(), "what is saved once a minute is saved at the end too"


def test_not_ready_until_the_first_look_and_silent_when_the_server_hangs(monkeypatch):
    sent, looks, up = [], iter([False, False, True]), [False, True, True, False, True]
    monkeypatch.setattr(life, "_state", {"ready": False, "stopping": False})
    monkeypatch.setattr(life, "tell_systemd", lambda m: sent.append((m, life.is_ready())) or True)
    monkeypatch.setattr(life, "answers", lambda port: up.pop(0))

    def sleep(seconds):
        if not up:
            life._state["stopping"] = True

    life.watch(1, lambda: next(looks), sleep)
    assert sent == [("READY=1", False), ("WATCHDOG=1", True), ("WATCHDOG=1", True)], "no sign of life while nobody is answered"
    assert not life.is_ready()


def test_saving_at_the_end_does_not_wait_for_ever_nor_stop_at_a_failure(capsys):
    saved = []

    def fails():
        raise OSError("disk full")

    assert life.save_all([fails, lambda: saved.append(1)]) and saved == [1]
    assert "disk full" in capsys.readouterr().err
    began = time.monotonic()
    assert not life.save_all([lambda: time.sleep(5)], within=0.2) and time.monotonic() - began < 1


def test_without_systemd_nothing_is_said(monkeypatch, capsys):
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    assert life.tell_systemd("READY=1") is False
    monkeypatch.setenv("NOTIFY_SOCKET", "/nowhere/at/all")
    assert life.tell_systemd("READY=1") is False and "systemd could not be told" in capsys.readouterr().err
    assert life.answers(free_port(), timeout=1) is False
