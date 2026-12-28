"""Setup check, release check, memory planner and saved backups."""

import json
from pathlib import Path

import pytest

from hikma import doctor, health, llm, release

GIB = 2**30


def test_doctor_items_explain_what_to_do(tmp_path):
    assert doctor.check_python((3, 12, 1))["ok"] and not doctor.check_python((3, 10, 9))["ok"]
    missing = doctor.check_path("Folders", "Models", tmp_path / "nope", "create it")
    assert missing["ok"] is False and missing["fix"] == "create it"
    assert doctor.check_path("Folders", "Outputs", tmp_path / "nope", "x", optional=True)["ok"] is None
    assert doctor.check_path("Folders", "Here", tmp_path, "x")["fix"] is None, "nothing to fix when it is there"
    s = {"label": "ComfyUI", "kind": "user", "unit": "comfyui.service"}
    assert doctor.check_unit("comfyui", s, "loaded\n")["ok"]
    assert "systemctl --user enable" in doctor.check_unit("comfyui", s, "not-found")["fix"]
    assert not doctor.check_container({"label": "ntfy", "container": "ntfy"}, 1)["ok"]


def test_release_versions():
    assert release.newest(["v0.2.0", "v0.10.0", "v0.9.1", "nightly", "v1.0.0-rc1"]) == "0.10.0"
    assert release.compare("0.2.0", "0.10.0")["newer"]
    assert not release.compare("0.2.0", "0.2.0")["newer"] and not release.compare("0.2.0", None)["newer"]


def test_release_check_can_be_turned_off(monkeypatch):
    monkeypatch.setattr(release, "UPDATE_CHECK", False)
    monkeypatch.setattr(release.outside, "ask", lambda *a, **k: pytest.fail("must not go online"))
    assert release.check()["enabled"] is False


def test_planner_rows():
    rows = llm.plan_row(weights=40 * GIB, kv_per_token=GIB / 2048, capacity=100 * GIB, max_ctx=131072)
    assert [r["ctx"] for r in rows] == [8192, 16384, 32768, 65536, 131072], "stops at the trained context"
    assert rows[0]["need"] == 46 * GIB and rows[0]["fit"] == "fits"
    assert rows[-1]["fit"] == "too big"
    assert llm.verdict(95, 100) == "tight"


def test_saved_backups_are_private_rotated_and_safe_to_fetch(tmp_path, monkeypatch):
    monkeypatch.setattr(health, "DATA", tmp_path)
    monkeypatch.setattr(health, "BACKUP_KEEP", 2)
    monkeypatch.setattr(health.events, "log_event", lambda *a, **k: None)
    monkeypatch.setattr(health.tailscale, "tailscale_info", lambda: {})
    (tmp_path / "settings.json").write_text('{"default_model": "small"}')
    stamps = iter(["20260101-000000", "20260102-000000", "20260103-000000"])
    monkeypatch.setattr(health.time, "strftime", lambda *a: next(stamps))
    for _ in range(3):
        health.backup_now()
    names = [b["name"] for b in health.backup_list()]
    assert names == ["hikma-20260103-000000.json", "hikma-20260102-000000.json"]
    f = health.backup_file(names[0])
    assert f.stat().st_mode & 0o077 == 0
    assert json.loads(f.read_text())["files"]["settings.json"] == {"default_model": "small"}
    assert health.backup_file("../settings.json") is None


def test_an_old_root_helper_and_a_missing_ups_are_optional_not_errors(monkeypatch):
    assert doctor.check_helper("/tmp", True, "hikma-root 5")["ok"] is False, "anybody could put another program there"
    monkeypatch.setattr(doctor.admin, "root_only", lambda path: True)
    old = doctor.check_helper(doctor.HELPER_INSTALLED_AT, True, "hikma-root 1")
    assert old["ok"] is None and "version 1" in old["detail"] and old["fix"] == "sudo bash root/install.sh"
    # settings that name another file: the installer alone would not change which helper is used
    moved = doctor.check_helper("/usr/local/sbin/x-root", True, "x-root 1")
    assert moved["ok"] is None and moved["fix"].startswith("sudo bash root/install.sh, then set helper = ")
    assert doctor.HELPER_INSTALLED_AT in moved["fix"] and "restart Hikma" in moved["fix"]
    assert doctor.check_helper("/p", True, f"hikma-root {doctor.HELPER_VERSION}")["ok"] is True
    assert doctor.check_helper("/p", False, "")["ok"] is None
    assert doctor.check_ups(None)["ok"] is None
    assert "82%" in doctor.check_ups({"name": "UPS", "status": "online", "charge": 82.0, "runtime": 600})["detail"]


def test_the_staging_folder_must_be_the_one_the_root_helper_takes_files_from(tmp_path):
    home = tmp_path / "home"
    default = home / ".local/share/hikma/staging"
    assert doctor.helper_staging("", home) == default
    assert doctor.helper_staging('staging_dir = "/srv/staging"\nmodels_dir = "/srv/models"\n', home) == Path("/srv/staging")
    assert doctor.helper_staging("not [ valid toml", home) == default
    default.mkdir(parents=True)
    assert doctor.check_staging(default, default)["ok"] is True
    other = doctor.check_staging(home / "AI/models/.staging", default)
    assert other["ok"] is False and str(default) in other["fix"] and "restart Hikma" in other["fix"]
    (home / "link").symlink_to(default)  # the helper does not follow a link to its folder
    assert doctor.check_staging(home / "link", default)["ok"] is False
    (home / "real").mkdir()
    (home / "alias").symlink_to(home / "real")  # the same folder under another name: the helper compares names
    assert doctor.check_staging(home / "alias/staging", home / "real/staging")["ok"] is False
    mine = tmp_path / "root.toml"  # the helper ignores settings that someone other than root could have written
    mine.write_text('staging_dir = "/srv/staging"\n')
    assert doctor.root_settings(str(mine)) == "" and doctor.root_settings(str(tmp_path / "missing.toml")) == ""
