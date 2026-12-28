"""Tests run against a throwaway config and data folder, never the real machine's settings."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_tmp = Path(tempfile.mkdtemp(prefix="hikma-test-"))
(_tmp / "config.toml").write_text(f'''
[dashboard]
data_dir = "{_tmp / "data"}"
outputs_dir = "{_tmp / "outputs"}"
default_model = "small"

[chat]
presets = "{_tmp / "llama.ini"}"
models_dir = "{_tmp / "models"}"
''')
(_tmp / "llama.ini").write_text("[*]\nflash-attn = on\nn-gpu-layers = all\n\n[small]\nmodel = /models/Small-Model-7B-Q4_K_M.gguf\n")
os.environ["HIKMA_CONFIG"] = str(_tmp / "config.toml")

if os.environ.get("HIKMA_COVERAGE"):  # before any test imports hikma
    sys.path.insert(0, str(ROOT / "tests"))
    import coverage_probe

    coverage_probe.start(os.environ["HIKMA_COVERAGE"])


@pytest.fixture(autouse=True)
def nobody_sent_a_wrong_key():
    """The counts of requests and of wrong tokens are for the whole process; each test starts at none."""
    from hikma import access

    access._wrong.clear()
    access._asked.clear()


@pytest.fixture
def tmp_data(monkeypatch, tmp_path):
    """A fresh data folder for tests that write settings, schedules or uptime."""
    from hikma import config

    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setattr(config, "DATA", d)
    for mod in ("settings", "ops", "health", "studio", "events", "notify"):
        m = __import__(f"hikma.{mod}", fromlist=["x"])
        if hasattr(m, "DATA"):
            monkeypatch.setattr(m, "DATA", d)
    from hikma import settings

    monkeypatch.setattr(settings, "SETTINGS_FILE", d / "settings.json")
    return d


class Machine:
    """A computer that is not there: what its programs print and what its local servers answer.

    `says["systemctl show"] = "…"` or `(rc, "…")` or a function of the command; the longest text that a command starts
    with decides. `web` does the same for addresses, with a function of (url, data). What nobody described is missing:
    a program that is not installed, a server that does not answer. `ran`, `asked` and
    `pushed` (to the phone) keep what was tried."""

    def __init__(self):
        self.says, self.web, self.ran, self.asked, self.pushed = {}, {}, [], [], []

    @staticmethod
    def _best(table, text):
        return next((table[k] for k in sorted(table, key=len, reverse=True) if text.startswith(k)), None)

    def run(self, cmd, timeout=30):
        line = " ".join(str(c) for c in cmd)
        self.ran.append(line)
        answer = self._best(self.says, line)
        if callable(answer):
            answer = answer(line)
        return (127, f"{cmd[0]}: not found") if answer is None else answer if isinstance(answer, tuple) else (0, answer)

    def http(self, url, data=None, timeout=3):
        self.asked.append((url, data))
        answer = self._best(self.web, url)
        return answer(url, data) if callable(answer) else answer


@pytest.fixture
def machine(monkeypatch, tmp_data):
    """Every module of Hikma on a made-up computer, with nothing remembered from the test before."""
    import importlib
    import pkgutil

    import hikma
    from hikma import admin, booking, comfy, events, llm, notify, ops, services, status, tailscale, util

    m = Machine()
    real = {"run": util.run, "http": util.http}
    for info in pkgutil.iter_modules(hikma.__path__):
        if info.name.startswith("__"):
            continue
        mod = importlib.import_module(f"hikma.{info.name}")
        for name, fn in real.items():
            if getattr(mod, name, None) is fn:
                monkeypatch.setattr(mod, name, getattr(m, name))
    monkeypatch.setattr(tailscale, "_ts_cache", {})
    monkeypatch.setattr(services, "_detail_cache", {})
    monkeypatch.setattr(llm, "_model_meta", {})
    monkeypatch.setattr(llm, "_slot_seen", {})
    monkeypatch.setattr(llm, "_recent_chat", {"t": 0, "items": []})
    monkeypatch.setattr(ops, "_boots", {"t": 0, "v": []})
    monkeypatch.setattr(status, "_status_cache", {"t": 0, "v": None})
    monkeypatch.setattr(admin, "_helper", {"t": 0, "ok": False})
    monkeypatch.setattr(admin, "_inv", {"t": 0, "v": None})
    monkeypatch.setattr(admin, "TASKS", {})
    monkeypatch.setattr(comfy, "_seen", {"at": 0, "state": {}})
    monkeypatch.setattr(comfy, "_job", {"id": None, "start": None, "model": None})
    monkeypatch.setattr(ops, "_clean", {})
    monkeypatch.setattr(events, "EVENTS", tmp_data / "events.jsonl")
    monkeypatch.setattr(status, "RECENT", tmp_data / "recent.json")
    monkeypatch.setattr(notify, "NOTIFY_FILE", tmp_data / "notify.json")
    monkeypatch.setattr(notify, "push", lambda text, kind="test", title="Hikma": m.pushed.append((kind, text)) or True)
    monkeypatch.setattr(booking, "check", lambda *a, **k: None)
    m.said = lambda: [e["text"] for e in reversed(events.events(100))]  # the activity log, oldest first
    return m
