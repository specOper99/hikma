"""Downloads from start to end, from a small model shop on this computer; and removing, cleaning up and updating."""

import hashlib
import json
import threading
import time
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hikma import admin, llm, newer, outside, system
from hikma.util import HikmaError

Room = namedtuple("Room", "total used free")
MODEL, VISION = b"weights " * 4000, b"eyes " * 900


class Shop(BaseHTTPRequestHandler):
    """A stand-in for Hugging Face. `mood` says what goes wrong."""

    files: dict
    mood: dict

    def log_message(self, *a):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/models":
            return self._json([{"id": "maker/robin-gguf", "downloads": 5, "tags": ["gguf", "x"], "lastModified": "2026-12-01T00:00:00Z"}])
        if path.startswith("/api/models/"):
            if self.mood.get("closed"):
                return self.send_error(401)
            return self._json(
                [
                    {"type": "file", "path": n, "size": len(d), "lfs": {"oid": self.mood.get("sha") or hashlib.sha256(d).hexdigest()}}
                    for n, d in self.files.items()
                ]
                + [{"type": "directory", "path": "sub"}, {"type": "file", "path": "README.md", "size": 3}]
            )
        data = self.files[path.split("/resolve/main/")[1]]
        self.mood.setdefault("ranges", []).append(self.headers.get("Range"))
        if self.mood.get("refuse"):
            return self.send_error(403)
        start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
        if self.mood.get("no_ranges"):
            start = 0
        self.send_response(206 if start else 200)
        body = data[start:]
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.mood.pop("drop", None):  # the connection breaks half way
            self.wfile.write(body[: len(body) // 2])
            self.wfile.flush()
            return self.connection.close()
        self.wfile.write(body)

    def _json(self, d):
        raw = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture
def shop(machine, tmp_path, monkeypatch):
    Shop.files, Shop.mood = {"robin-Q4_K_M.gguf": MODEL, "mmproj-robin.gguf": VISION}, {}
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    models, comfy = tmp_path / "models", tmp_path / "comfy/models"
    (comfy / "loras").mkdir(parents=True)
    models.mkdir()
    helper = tmp_path / "helper"
    helper.write_text("")
    for name, value in {
        "HF": f"http://127.0.0.1:{srv.server_address[1]}",
        "STAGING": tmp_path / "staging",
        "CHAT_MODELS": models,
        "COMFY_MODELS": comfy,
        "COMFY_DIR": tmp_path / "comfy",
        "HELPER": str(helper),
        "DL_FILE": tmp_path / "downloads.json",
    }.items():
        monkeypatch.setattr(admin, name, value)
    monkeypatch.setattr(outside, "may_ask", lambda url, hosts: True)  # the shop is on this machine; the list: test_security.py
    monkeypatch.setattr(newer, "ORIGINS", tmp_path / "origins.json", raising=False)
    monkeypatch.setattr(admin.Path, "home", lambda: tmp_path)  # no login of the owner's goes along
    monkeypatch.setattr(admin.time, "sleep", lambda s: None)
    monkeypatch.setattr(admin.shutil, "disk_usage", lambda p: Room(10**13, 0, 10**12))

    def install(line):  # what the root helper would do
        *_, staged, folder = line.split()
        (models / folder).mkdir(exist_ok=True)
        dest = models / folder / Path(staged).name
        Path(staged).rename(dest)
        return str(dest)

    machine.says[f"sudo -n {helper}"] = ""
    machine.says[f"sudo -n {helper} install-model"] = install
    machine.models, machine.comfy_models, machine.helper = models, comfy, str(helper)
    yield machine
    srv.shutdown()


def finished(t=None):
    t = t or next(iter(admin.TASKS.values()))
    end = time.monotonic() + 10
    while t["ended"] is None and time.monotonic() < end:
        threading.Event().wait(0.01)
    t["_h"].thread.join(5)  # it says that it ended before the list of downloads is on the disk
    return t


CHAT = {"repo": "maker/robin-gguf", "files": ["robin-Q4_K_M.gguf", "mmproj-robin.gguf"], "target": "chat"}


def test_searching_and_listing_a_repository(shop):
    (found,) = admin.hf_search("robin")
    assert (found["id"], found["tags"], found["updated"]) == ("maker/robin-gguf", ["gguf"], "2026-12-01")
    assert admin.hf_search("  ") == []
    groups = admin.hf_files("maker/robin-gguf")["groups"]
    assert {g["name"]: g["role"] for g in groups} == {"robin-Q4_K_M.gguf": "model", "mmproj-robin.gguf": "vision"}
    Shop.mood["closed"] = True
    with pytest.raises(HikmaError, match="needs a login"):
        admin.hf_files("maker/robin-gguf")


def test_a_chat_model_is_downloaded_checked_installed_and_set_up(shop):
    text = admin.download_start({**CHAT, "preset": {"id": "robin", "ctx": 8192}}, "test")
    assert text.startswith("Download started")
    t = finished()
    assert t["status"] == "done", t["detail"]
    assert (shop.models / "robin-gguf/robin-Q4_K_M.gguf").read_bytes() == MODEL
    added = next(line for line in shop.ran if "preset-add" in line)
    assert "robin model=" in added and "mmproj=" in added and "ctx-size=8192" in added
    assert not list((admin.STAGING).glob("*")), "nothing is left in the staging folder"
    assert json.loads((admin.DL_FILE).read_text())[0]["status"] == "done"
    assert "job_done" in {e["kind"] for e in admin.events.events(10)}


def test_a_broken_connection_goes_on_where_it_stopped(shop):
    Shop.mood["drop"] = True
    admin.download_start({"repo": "maker/robin-gguf", "files": ["robin-Q4_K_M.gguf"], "target": "comfy:loras"})
    assert finished()["status"] == "done"
    assert (shop.comfy_models / "loras/robin-Q4_K_M.gguf").read_bytes() == MODEL
    first, second = Shop.mood["ranges"]
    assert first is None and second.startswith("bytes=") and second != "bytes=0-"


def test_a_server_that_cannot_resume_sends_the_whole_file_again(shop):
    Shop.mood.update(drop=True, no_ranges=True)
    admin.download_start({"repo": "maker/robin-gguf", "files": ["robin-Q4_K_M.gguf"], "target": "comfy:loras"})
    assert finished()["status"] == "done"
    assert (shop.comfy_models / "loras/robin-Q4_K_M.gguf").read_bytes() == MODEL


def test_a_file_with_the_wrong_checksum_is_thrown_away(shop):
    Shop.mood["sha"] = "0" * 64
    admin.download_start({"repo": "maker/robin-gguf", "files": ["robin-Q4_K_M.gguf"], "target": "comfy:loras"})
    t = finished()
    assert t["status"] == "failed" and "checksum" in t["detail"]
    assert not list(admin.STAGING.rglob("*.part")) and not list((shop.comfy_models / "loras").iterdir())
    assert any("failed" in text for text in shop.said())


def test_a_refused_file_and_a_connection_that_never_works(shop, monkeypatch):
    Shop.mood["refuse"] = True
    body = {"repo": "maker/robin-gguf", "files": ["robin-Q4_K_M.gguf"], "target": "comfy:loras"}
    admin.download_start(body)
    assert "refused the download (403)" in finished()["detail"]
    admin.TASKS.clear()
    Shop.mood.clear()

    def broken(*a, **k):
        raise ConnectionResetError("reset")

    files = admin.hf_files("maker/robin-gguf")["groups"][1]["files"]
    monkeypatch.setattr(outside, "ask", broken)
    t = admin.task("download", "x", admin._download, "maker/robin-gguf", files, "comfy:loras", "loras", None)
    assert "kept failing" in finished(t)["detail"] and admin.KEPT in t["detail"]


def test_a_download_can_be_cancelled(shop, monkeypatch):
    held = threading.Event()
    started = threading.Event()

    def slow(t):
        started.set()
        held.wait(5)
        admin._stream(t, None, None, type("P", (), {"have": 0}), {"path": "a"}, 0, 1)

    t = admin.task("download", "x", slow)
    started.wait(5)
    assert [x["title"] for x in admin.tasks_public()] == ["x"]
    assert admin.task_cancel(t["id"]) == "Cancelling…"
    held.set()
    assert finished(t)["status"] == "cancelled"
    with pytest.raises(HikmaError, match="not running"):
        admin.task_cancel(t["id"])
    assert admin.task_clear(ids=["other"]) == "0 removed from the list"
    assert admin.task_clear() == "Finished tasks cleared" and not admin.TASKS


@pytest.mark.parametrize(
    "change,why",
    [
        ({"files": []}, "at least one"),
        ({"repo": "no slash"}, "owner/name"),
        ({"files": ["other.gguf"]}, "not a model file"),
        ({"folder": "../up"}, "folder name"),
        ({"target": "elsewhere"}, "target must be"),
        ({"target": "comfy:nothing"}, "unknown ComfyUI folder"),
        ({"preset": {"id": "Bad Name"}}, "preset name"),
    ],
)
def test_a_bad_download_is_refused_before_it_starts(shop, change, why):
    with pytest.raises(HikmaError, match=why):
        admin.download_start({**CHAT, **change})
    assert not admin.TASKS


def test_a_download_needs_room_the_helper_and_a_file_that_is_not_there_yet(shop, monkeypatch):
    monkeypatch.setattr(admin.shutil, "disk_usage", lambda p: Room(10**13, 0, 10**9))
    with pytest.raises(HikmaError, match="not enough disk space"):
        admin.download_start(CHAT)
    (shop.models / "robin-gguf").mkdir()
    (shop.models / "robin-gguf/robin-Q4_K_M.gguf").write_text("x")
    with pytest.raises(HikmaError, match="already installed"):
        admin.download_start(CHAT)
    shop.says[f"sudo -n {shop.helper} status"] = (1, "no")
    admin._helper["t"] = 0
    with pytest.raises(HikmaError, match="helper is not installed"):
        admin.download_start(CHAT)
    Shop.files = {"a.safetensors": b"x"}
    with pytest.raises(HikmaError, match=r"only runs \.gguf"):
        admin.download_start({**CHAT, "files": ["a.safetensors"]})


# ---------- the root helper, models and their files ----------


def test_the_helpers_own_words_reach_the_person(shop, monkeypatch):
    shop.says[f"sudo -n {shop.helper} reboot"] = (2, "first line\nerror: not now")
    with pytest.raises(HikmaError, match=r"^not now$"):
        admin.root("reboot")
    shop.says[f"sudo -n {shop.helper} reboot"] = (2, "error: the file must be in the staging folder")
    with pytest.raises(HikmaError, match="hikma doctor"):
        admin.root("reboot")
    monkeypatch.setattr(admin, "HELPER", "/nowhere")
    with pytest.raises(HikmaError, match="not installed yet"):
        admin.root("reboot")


@pytest.fixture
def two_models(shop, monkeypatch, tmp_path):
    """Two chat models that share a vision file, a file nobody uses, and ComfyUI files, one of them a link."""
    for n, size in (("a.gguf", 10), ("b.gguf", 20), ("eyes.gguf", 5), ("spare.gguf", 7)):
        (shop.models / n).write_bytes(b"x" * size)
    ini = tmp_path / "two.ini"
    ini.write_text("".join(f"[{n}]\nmodel = {shop.models}/{n}.gguf\nmmproj = {shop.models}/eyes.gguf\n" for n in "ab"))
    monkeypatch.setattr(llm, "LLAMA_INI", ini)
    shop.web[admin.llm.LLAMA + "/models"] = {"data": [{"id": "a", "status": {"value": "loaded"}}, {"id": "b", "status": {}}]}
    (shop.comfy_models / "loras/style.safetensors").write_bytes(b"y" * 9)
    (shop.comfy_models / "loras/link.safetensors").symlink_to(shop.models / "spare.gguf")
    return shop


def test_the_inventory_says_which_model_uses_which_file(two_models):
    inv = admin.inventory(fresh=True)
    assert [(p["id"], p["status"], len(p["files"])) for p in inv["presets"]] == [("a", "loaded", 2), ("b", "unknown", 2)]
    assert inv["comfy_folders"] == ["loras"]
    n = len(two_models.ran)
    assert admin.inventory() is inv and len(two_models.ran) == n


def test_removing_a_model_keeps_the_files_another_one_needs(two_models):
    with pytest.raises(HikmaError, match="unload it first"):
        admin.preset_remove("a")
    with pytest.raises(HikmaError, match="no chat model called"):
        admin.preset_remove("z")
    text = admin.preset_remove("b", delete_files=True)
    assert "deleted 1 file." in text
    gone = next(line for line in two_models.ran if "remove-files" in line)
    assert gone.endswith("/b.gguf"), "the vision file stays: the other model uses it"


def test_files_are_deleted_by_the_right_hand(two_models):
    assert admin.chat_files_delete([two_models.models / "spare.gguf"]) == "Deleted 1 file"
    assert two_models.ran[-1].endswith("remove-files " + str(two_models.models / "spare.gguf"))
    lora = two_models.comfy_models / "loras"
    for bad in ("/etc/passwd", str(lora / "missing.safetensors"), str(lora / "note.txt"), f"{lora}/../../../models/a.gguf"):
        with pytest.raises(HikmaError):
            admin.comfy_delete([bad])
    assert admin.comfy_delete([lora / "link.safetensors", lora / "style.safetensors"]) == "Deleted 2 files"
    assert (two_models.models / "spare.gguf").exists(), "a link is removed, not what it points to"


def test_only_known_settings_go_to_the_helper(shop):
    with pytest.raises(HikmaError, match="not an allowed setting"):
        admin.preset_add("a", "/m/a.gguf", extra={"exec": "rm"})
    admin.preset_add("a", "/m/a.gguf", draft="/m/d.gguf")
    assert "spec-draft-model=/m/d.gguf" in shop.ran[-1]


# ---------- the computer ----------


def test_updates_are_listed_and_installed(shop, monkeypatch, tmp_path):
    shop.says[f"sudo -n {shop.helper} apt-update"] = (
        "Listing...\nlinux-image/noble 7.4 amd64 [upgradable from: 7.3]\nvim/noble 9.2 amd64 [upgradable from: 9.1]"
    )
    admin.updates_check("test")
    assert finished()["detail"] == "2 updates available"
    assert admin._updates["items"][0] == {"name": "linux-image", "new": "7.4", "old": "7.3"}
    admin.TASKS.clear()
    log = tmp_path / "apt.log"
    log.write_text("old\n")
    monkeypatch.setattr(admin, "APT_LOG", log)
    gate = threading.Event()

    def upgrade(line):
        with open(log, "a") as f:
            f.write("Setting up vim\n")
        gate.wait(5)
        return "done"

    shop.says[f"sudo -n {shop.helper} apt-upgrade"] = upgrade
    admin.updates_install("test")
    t = next(iter(admin.TASKS.values()))
    with pytest.raises(HikmaError, match="already running"):
        admin.updates_install()
    with pytest.raises(HikmaError, match="still running"):
        admin.reboot({"confirm": "restart"})
    end = time.monotonic() + 5
    while t["detail"] != "Setting up vim" and time.monotonic() < end:
        threading.Event().wait(0.01)
    assert t["log"] == ["Setting up vim"], "what the log said before is not shown"
    gate.set()
    assert finished(t)["detail"].startswith("updates installed") and admin._updates["items"] == []


def test_a_restart_has_to_be_meant_and_waits_for_jobs(shop, monkeypatch):
    with pytest.raises(HikmaError, match='type "restart"'):
        admin.reboot({})
    shop.web[admin.comfy.COMFY + "/queue"] = {"queue_running": [[1, "a", {}]], "queue_pending": []}
    with pytest.raises(HikmaError, match="ComfyUI job is running"):
        admin.reboot({"confirm": "restart"})
    shop.web.clear()
    from hikma import status

    monkeypatch.setattr(status, "cached_status", lambda: {"tools": {"running": [{"label": "Film"}]}})
    with pytest.raises(HikmaError, match="Film is running"):
        admin.reboot({"confirm": "restart"})
    monkeypatch.setattr(status, "cached_status", dict)
    assert "Restarting now" in admin.reboot({"confirm": "restart"}) and shop.ran[-1].endswith("reboot")


def test_cleaning_up(shop):
    shop.says.update({"docker image prune": "Total reclaimed space: 1.2GB", "docker builder prune": "Total reclaimed space: 3MB"})
    assert admin.cleanup("docker") == "Docker cleaned up: freed 1.2GB + 3MB"
    assert "1 GB" in admin.cleanup("journal") and shop.ran[-1].endswith("journal-vacuum")
    temp = admin.COMFY_DIR / "temp"
    assert "(0.0 GB)" in admin.cleanup("comfy-temp")
    (temp / "keep").mkdir(parents=True)
    (temp / "x.png").write_bytes(b"x" * 100)
    (admin.STAGING / "dl-1").mkdir(parents=True)
    (admin.STAGING / "dl-1/a.part").write_bytes(b"x" * 50)
    shop.says["journalctl --disk-usage"] = "Archived and active journals take up 1.5G in the file system."
    assert admin.cleanup_sizes() == {"comfy-temp": 100, "staging": 50, "journal": "1.5G"}
    admin.cleanup("comfy-temp")
    admin.cleanup("staging")
    assert not (temp / "x.png").exists() and (temp / "keep").is_dir() and not list(admin.STAGING.iterdir())
    admin.TASKS["d"] = {"kind": "download", "status": "running"}
    with pytest.raises(HikmaError, match="a download is running"):
        admin.cleanup("staging")
    with pytest.raises(HikmaError, match="unknown"):
        admin.cleanup("everything")


def test_what_the_system_page_shows(shop):
    shop.says.update(
        {"cat /etc/os-release": 'PRETTY_NAME="Test OS 1"', "docker inspect -f": "0.9.1", "docker version": "29.1\n", "git -C": "v0.5\n"}
    )
    info = admin.system_info()
    assert (info["os"], info["openwebui"], info["docker"], info["comfyui"], info["helper"]) == ("Test OS 1", "0.9.1", "29.1", "v0.5", True)


@pytest.mark.parametrize("gb,word", [(10, "fits"), (90, "tight"), (200, "too big")])
def test_whether_a_file_fits_this_computer(gb, word):
    assert admin.fit(gb * 2**30, 100 * 2**30) == word


def test_a_computer_without_a_graphics_chip_gives_no_verdict(monkeypatch):
    monkeypatch.setattr(system, "machine", dict)
    assert admin.fit(1) == "unknown"
