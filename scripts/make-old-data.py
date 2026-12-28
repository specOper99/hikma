#!/usr/bin/env python3
"""Write tests/fixtures/data-<version>/: a data folder as an earlier version of Hikma leaves it, made by that
version's own code. tests/test_layout.py reads each of them with today's code.

    python3 scripts/make-old-data.py 0.4.0 0.5.0      needs the tags v0.4.0 and v0.5.0

Everything in it is made up; nothing on this computer is read."""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITE = r"""
import json, sys, threading, time
from hikma import actions, config, settings, status, health, studio, notify, access, util
T = 1766000000                      # a fixed day, so that the files are the same each time they are made
for m in list(sys.modules.values()):
    if getattr(m, "__name__", "").startswith("hikma."):
        if hasattr(m, "run"): m.run = lambda *a, **k: (0, "")
        if hasattr(m, "http"): m.http = lambda *a, **k: None
done, failed = [], []
def act(name, body):
    fn = actions.ACTIONS.get(name)
    if not fn: return failed.append(f"{name}: not in this version")
    try: fn(body, "test"); done.append(name)
    except Exception as e: failed.append(f"{name}: {type(e).__name__}: {e}")
act("settings", {"default_model": "small"})
act("notify", {"enabled": False, "min_job_seconds": 120})
act("schedule-save", {"item": {"action": "mode", "body": {"mode": "chat"}, "time": "23:30", "days": [0, 1, 2, 3, 4], "enabled": True}})
act("webhook-save", {"name": "home", "url": "http://127.0.0.1:9/hook", "format": "json", "kinds": ["alert"]})
act("token-create", {"name": "home screen", "role": "viewer"})
act("chat-key-create", {"name": "phone app", "daily": 5000})
act("model-note", {"id": "small", "note": "short questions"})
act("mute", {"hours": 1, "key": "disk-low"})
act("live-preview", {"on": True})
status.HISTORY.extend([[T - 60 * i, 12.5, 10, 50, 40.0, 20.1, 55] for i in range(5, 0, -1)])
status.save_history()
health.record({"services": [{"name": "chat", "active": "active", "health": True}]}); health._up["dirty"] = True; health.save()
u = studio._use_load()
u["days"]["2026-12-01"] = {"chat": {"small": {"n": 3, "in": 100, "out": 200}},
    "jobs": {"image": {"n": 2, "secs": 40, "failed": 0}}, "kwh": 0.4}
studio._jsave(config.DATA / "usage.json", u)
studio._jsave(config.DATA / "speedtests.json", [{"t": T, "model": "small", "tps": 42.5}])
print(json.dumps({"done": done, "failed": failed}))
"""


def make(version: str) -> None:
    out = ROOT / "tests/fixtures" / f"data-{version}"
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        tar = subprocess.run(["git", "archive", f"v{version}", "src"], cwd=ROOT, capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(tar)) as f:
            f.extractall(tmp, filter="data")
        (tmp / "AI/ComfyUI/models").mkdir(parents=True)
        (tmp / "llama.ini").write_text("[small]\nmodel = /models/Small-Model-7B-Q4_K_M.gguf\n")
        (tmp / "config.toml").write_text(
            f'[dashboard]\ndata_dir = "{tmp}/data"\noutputs_dir = "{tmp}/out"\n[chat]\npresets = "{tmp}/llama.ini"\nmodels_dir = "{tmp}"\n'
        )
        env = {**os.environ, "HOME": str(tmp), "HIKMA_CONFIG": str(tmp / "config.toml"), "PYTHONPATH": str(tmp / "src")}
        r = subprocess.run([sys.executable, "-c", WRITE], env=env, capture_output=True, text=True, timeout=60)
        if r.returncode:
            sys.exit(f"{version}: {r.stderr[-1500:]}")
        print(version, json.loads(r.stdout.splitlines()[-1]))
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        for p in sorted((tmp / "data").rglob("*.json")):
            to = out / p.relative_to(tmp / "data")
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, to)
            print("  ", to.relative_to(out), to.stat().st_size)


if __name__ == "__main__":
    for v in sys.argv[1:] or sys.exit(__doc__):
        make(v)
