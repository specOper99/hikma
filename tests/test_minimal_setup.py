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


BARE = """
import sys
from hikma import actions, config, util
assert not config.COMFY_DIR.exists() and not config.CHAT_MODELS.exists() and not config.OUTPUTS.exists()
for name, m in list(sys.modules.items()):          # nothing answers, and no program that Hikma calls is installed
    if name.startswith("hikma."):
        if hasattr(m, "http"): m.http = lambda *a, **k: None
        if hasattr(m, "run"): m.run = lambda cmd, *a, **k: (127, f"{cmd[0]}: not found")
NEEDS = {"/api/hf/search", "/api/hf/files", "/api/release", "/api/backup"}   # these ask the internet, or send a file
broken = []
for path in sorted(set(actions.GET_ROUTES) - NEEDS):
    try:
        actions.GET_ROUTES[path]({})
    except util.HikmaError:
        pass                                        # a plain sentence for the person: the page shows it
    except Exception as e:
        broken.append(f"{path}: {type(e).__name__}: {e}")
assert not broken, "\\n".join(broken)
print("a bare machine answers")
"""


def test_every_page_answers_on_a_machine_with_nothing_installed(tmp_path):
    """The starter settings on a machine with no chat server, no ComfyUI, no Docker and no Tailscale."""
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        f'[dashboard]\ndata_dir = "{tmp_path}/data"\noutputs_dir = "{tmp_path}/none/outputs"\n'
        f'[chat]\npresets = "{tmp_path}/none/llama.ini"\nmodels_dir = "{tmp_path}/none/models"\ninstall_dir = "{tmp_path}/none/llama"\n'
        f'[comfyui]\ndir = "{tmp_path}/none/ComfyUI"\nlog = "{tmp_path}/none/comfyui.log"\n'
    )
    env = {**os.environ, "HIKMA_CONFIG": str(cfg), "PYTHONPATH": str(ROOT / "src"), "HOME": str(tmp_path / "home")}
    r = subprocess.run([sys.executable, "-c", BARE], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
