"""A machine that runs only the chat server: everything optional is switched off in the config."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = """
from hikma import actions, comfy, config, doctor, health, llm, metrics, modes, ops, services, status, studio, util
assert list(config.SERVICES) == ["chat"] and config.SHARES == {}
from hikma import system, tailscale
nothing = lambda *a, **k: None
for m in (comfy, llm, services, studio):          # nothing answers and nothing is started
    if hasattr(m, "http"): m.http = nothing
for name, m in list(__import__("sys").modules.items()):
    if name.startswith("hikma.") and hasattr(m, "run"): m.run = lambda *a, **k: (1, "")
s = status.status()
assert [v["name"] for v in s["services"]] == ["chat"], s["services"]
metrics.render(s)
names = [i["name"] for i in health.checks()["items"]]
assert not any("ComfyUI" in n or "Speech" in n or "Open WebUI" in n or "Phone" in n or "Tailscale" in n for n in names), names
assert not any(i["name"] in ("ComfyUI", "Tailscale") for i in doctor.checks())
started = []
services.service_action = lambda n, a, src="": started.append((n, a)) or "ok"
modes.time.sleep = nothing
llm.models = lambda: []
for mode in ("chat", "on", "off"):
    modes.mode(mode, "test")
assert {n for n, _ in started} <= {"chat", "all"} and config.ALL == ["chat"], started  # "all" means the enabled ones
try:
    modes.mode("video", "test")
except util.HikmaError as e:
    assert "ComfyUI" in str(e)
else:
    raise AssertionError("video mode needs ComfyUI")
print("minimal setup works")
"""


def test_chat_only_machine(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        f'[dashboard]\ndata_dir = "{tmp_path}/data"\n[chat]\npresets = "{tmp_path}/none.ini"\nmodels_dir = "{tmp_path}"\n'
        + "".join(f"[{s}]\nenabled = false\n" for s in ("speech", "comfyui", "openwebui", "alerts", "tailscale"))
    )
    env = {**os.environ, "HIKMA_CONFIG": str(cfg), "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
