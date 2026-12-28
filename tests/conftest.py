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
