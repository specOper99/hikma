#!/usr/bin/env python3
"""Up and back again: each earlier release is started, used and stopped; this Hikma goes on with the same folder and
finds everything; then the earlier release takes over once more and finds everything too, also what the newer one added.
At last the folder moves to another home, as it does to another computer.

    python3 scripts/upgrade-test.py              every release since 0.6, from the source of its tag
    python3 scripts/upgrade-test.py 0.9.0        only that one
    python3 scripts/upgrade-test.py --install    each one installed with pip in a folder of its own, as people have it (CI)

Every run has a home folder, a data folder and a port of its own, and settings that name no real service, so nothing on
this computer is read or changed."""

import concurrent.futures
import io
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRST = (0, 6, 0)
SETTINGS = """
[dashboard]
port = {port}
unit = "hikma-upgrade-test.service"
[chat]
url = "http://127.0.0.1:9"
unit = "hikma-upgrade-test-chat.service"
presets = "{home}/llama.ini"
models_dir = "{home}/models"
install_dir = "{home}/llama"
[speech]
enabled = false
[comfyui]
enabled = false
[openwebui]
enabled = false
[alerts]
enabled = false
[tailscale]
enabled = false
[admin]
helper = "{home}/no-helper"
[updates]
check = false
"""


class Hikma:
    """One version, started on a home folder."""

    def __init__(self, name: str, command: list[str], path: str, home: Path, port: int):
        self.name, self.home, self.url = name, home, f"http://127.0.0.1:{port}"
        self.log = home / f"{time.time_ns()}-{name}.log"
        keep = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "TZ")}
        env = {
            **keep,
            "HOME": str(home),
            "HIKMA_CONFIG": str(home / "config.toml"),
            "XDG_RUNTIME_DIR": str(home / "run"),
            "PYTHONPATH": path,
        }
        with open(self.log, "w") as f:
            self.run = subprocess.Popen([*command, "serve"], env=env, cwd=home, stdout=f, stderr=subprocess.STDOUT)
        for _ in range(150):
            if self.run.poll() is not None:
                raise AssertionError(f"{name} stopped at once:\n{self.log.read_text()[-2000:]}")
            try:
                self.get("status")
                return
            except OSError:
                time.sleep(0.2)
        raise AssertionError(f"{name} did not answer within 30 seconds:\n{self.log.read_text()[-2000:]}")

    def ask(self, path: str, body=None, headers=None):
        data = None if body is None else json.dumps(body).encode()
        head = {"X-Hikma": "1", "Content-Type": "application/json", **(headers or {})}
        with urllib.request.urlopen(urllib.request.Request(f"{self.url}{path}", data=data, headers=head), timeout=20) as r:
            return json.load(r)

    def get(self, name: str, **headers):
        return self.ask("/api/" + name, headers=headers)

    def post(self, name: str, body: dict):
        try:
            return self.ask("/api/" + name, body)
        except urllib.error.HTTPError as e:
            raise AssertionError(f"{self.name} refused {name}: {e.read().decode()[:300]}") from None
        except OSError as e:
            raise AssertionError(f"{self.name} gave no answer to {name}: {e}") from None

    def code(self, path: str, key: str) -> int:
        """What somebody with this key is answered."""
        try:
            self.ask(path, headers={"Authorization": f"Bearer {key}"})
            return 200
        except urllib.error.HTTPError as e:
            return e.code

    def stop(self) -> None:
        self.run.send_signal(signal.SIGTERM)
        try:
            self.run.wait(15)
        except subprocess.TimeoutExpired:
            self.run.kill()
            raise AssertionError(f"{self.name} did not stop when asked") from None
        said = self.log.read_text()
        if "Traceback" in said:
            raise AssertionError(f"{self.name} had an error:\n{said[said.index('Traceback') :][:2000]}")


def secret(answer) -> str:
    return re.search(r"hkc?_[A-Za-z0-9_-]{20,}", json.dumps(answer))[0]


def use(h: Hikma) -> dict:
    """What a person sets up. Returns the two keys, which are shown only once."""
    h.post("settings", {"default_model": "small"})
    h.post("schedule-save", {"item": {"action": "mode", "body": {"mode": "chat"}, "time": "23:30", "days": [0, 1, 2], "enabled": False}})
    h.post("webhook-save", {"name": "home", "url": "http://127.0.0.1:9/hook", "format": "json", "kinds": ["alert"]})
    h.post("model-note", {"id": "small", "note": "short questions"})
    h.post("alert-rules", {"disk": 91})
    h.post("energy-price", {"price": 0.25})
    h.post("backup-now", {})
    keys = {"token": secret(h.post("token-create", {"name": "home screen", "role": "viewer"}))}
    if h.name != "0.6.0":  # chat keys came with 0.7
        keys["key"] = secret(h.post("chat-key-create", {"name": "phone app", "daily": 5000}))
    return keys


def add(h: Hikma) -> None:
    """What the newer version adds before the person goes back."""
    h.post("schedule-save", {"item": {"action": "mode", "body": {"mode": "video"}, "time": "01:15", "days": [5], "enabled": False}})
    h.post("model-note", {"id": "small", "note": "long questions"})
    h.post("prefs", {"theme": {"look": "paper"}})


def look(h: Hikma, keys: dict, note: str, times: list[str]) -> None:
    """Everything that was set up is there."""
    say = lambda what, got, want: None if got == want else problems.append(f"{what} is {got!r}, not {want!r}")
    problems: list[str] = []
    plan = h.get("schedule")
    items = plan["items"] if isinstance(plan, dict) else plan
    say("the schedule", sorted(x["time"] for x in items), sorted(times))
    hooks = h.get("webhooks")
    hooks = hooks if isinstance(hooks, list) else hooks.get("items") or hooks.get("hooks")
    say("the webhooks", [(x["name"], x["kinds"]) for x in hooks], [("home", ["alert"])])
    say("the disk alert", (h.get("alert-rules").get("rules") or h.get("alert-rules")).get("disk"), 91)
    say("the price", h.get("stats")["energy_price"], 0.25)
    say("the tokens", [x["name"] for x in h.get("tokens")["tokens"]], ["home screen"])
    say("the note", next((m.get("note") for m in h.get("library")["models"] if m["id"] == "small"), None), note)
    say("the backups", len(h.get("backups")), 1)
    say("the token's way in", h.code("/api/status", keys["token"]), 200)
    say("a wrong token's way in", h.code("/api/status", keys["token"][:-2] + "xx"), 403)
    if "key" in keys:
        look_at_the_key(h, keys["key"], say)
    if problems:
        raise AssertionError(f"with {h.name}: " + "; ".join(problems))


def look_at_the_key(h: Hikma, key: str, say) -> None:
    say("the chat keys", [x["name"] for x in h.get("chat-keys")["keys"]], ["phone app"])
    say("a wrong key's way in", h.code("/v1/models", key[:-2] + "xx"), 401)
    say("the chat key's way in", h.code("/v1/models", key) in (401, 403), False)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ready(name: str, source: Path, work: Path, install: bool) -> tuple[str, list[str], str]:
    """How to start a version: its source as it is, or installed with pip in a folder of its own."""
    if not install:
        return name, [sys.executable, "-m", "hikma"], str(source / "src")
    env = work / f"env-{name}"
    subprocess.run([sys.executable, "-m", "venv", env], check=True)
    subprocess.run([env / "bin/pip", "install", "-q", "--disable-pip-version-check", source], check=True)
    return name, [str(env / "bin/hikma")], ""


def source_of(version: str, work: Path) -> Path:
    to = work / f"source-{version}"
    tar = subprocess.run(["git", "archive", f"v{version}"], cwd=ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as f:
        f.extractall(to, filter="data")
    return to


def there_and_back(version: str, new: tuple, work: Path, install: bool) -> str:
    old = ready(version, source_of(version, work), work, install)
    home, port = work / f"home-{version}", free_port()
    (home / "run").mkdir(parents=True)
    (home / "models").mkdir()
    (home / "AI/ComfyUI/models").mkdir(parents=True)  # 0.6.0 stumbles where there is none
    (home / "llama.ini").write_text("[small]\nmodel = /models/Small-Model-7B-Q4_K_M.gguf\n")
    (home / "config.toml").write_text(SETTINGS.format(home=home, port=port))
    now: Hikma | None = None
    try:
        now = Hikma(*old, home, port)
        keys = use(now)
        look(now, keys, "short questions", ["23:30"])
        now.stop()
        now = Hikma(*new, home, port)
        look(now, keys, "short questions", ["23:30"])
        add(now)
        now.stop()
        now = Hikma(*old, home, port)
        look(now, keys, "long questions", ["23:30", "01:15"])
        now.stop()
        moved = work / f"other-computer-{version}"  # docs/operations.md: copy the two folders, and go on there
        shutil.copytree(home / ".local/share/hikma", moved / ".local/share/hikma")
        for part in ("run", "models"):
            (moved / part).mkdir()
        shutil.copy(home / "llama.ini", moved)
        (moved / "config.toml").write_text(SETTINGS.format(home=moved, port=port))
        now = Hikma(*new, moved, port)
        look(now, keys, "long questions", ["23:30", "01:15"])
        now.stop()
        return ""
    except (AssertionError, OSError, KeyError, TypeError) as e:
        return f"{type(e).__name__}: {e}\n{now.log.read_text()[-1500:] if now else ''}"
    finally:
        if now and now.run.poll() is None:
            now.run.kill()
            now.run.wait()


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from hikma import __version__

    install = "--install" in sys.argv
    asked = [a for a in sys.argv[1:] if not a.startswith("-")]
    tags = subprocess.run(["git", "tag", "--list", "v*"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    since = [t[1:] for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t) and tuple(map(int, t[1:].split("."))) >= FIRST]
    versions = asked or sorted((v for v in since if v != __version__ or not install), key=lambda v: tuple(map(int, v.split("."))))
    if not versions:
        print("no earlier release found: fetch the tags first (git fetch --tags)", file=sys.stderr)
        return 2
    work = Path(tempfile.mkdtemp(prefix="hikma-upgrade-"))
    try:
        new = ready("this version", ROOT, work, install)
        with concurrent.futures.ThreadPoolExecutor(len(versions)) as pool:
            results = dict(zip(versions, pool.map(lambda v: there_and_back(v, new, work, install), versions), strict=True))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for v, bad in results.items():
        print(f"{v} -> {__version__} -> {v}: {bad or 'everything is there each time'}")
    return 1 if any(results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
