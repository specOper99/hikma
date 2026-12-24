"""`hikma install` writes a user service that starts the dashboard the way this copy of Hikma was installed."""

from pathlib import Path

from hikma import install


def test_the_service_runs_the_checkout_launcher_or_the_installed_package():
    assert install.serve_command(python="/opt/venv/bin/python") == "/opt/venv/bin/python -m hikma serve"
    assert install.serve_command(top=Path("/srv/hikma")) == "/usr/bin/python3 /srv/hikma/bin/hikma serve"
    unit = install.unit_text("/opt/venv/bin/python -m hikma serve")
    assert "ExecStart=/opt/venv/bin/python -m hikma serve\n" in unit and "WantedBy=default.target" in unit
    assert "NoNewPrivileges=yes" not in unit  # the root helper is reached through sudo


def test_the_tests_run_from_a_checkout_and_the_package_carries_what_an_install_needs():
    top = install.checkout()
    assert top is not None and (top / "pyproject.toml").is_file()
    assert (install.HERE / "example.toml").is_file()  # the starter settings
    assert (install.HERE / "root/hikma-root").is_file() and (install.HERE / "root/install.sh").is_file()
    assert (top / "root").resolve() == (install.HERE / "root").resolve()  # the old paths still work
    assert (top / "hikma.example.toml").resolve() == (install.HERE / "example.toml").resolve()


def test_install_writes_settings_and_the_service_without_starting_it(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(install, "CONFIG", tmp_path / "config/hikma/config.toml")
    monkeypatch.setattr(install, "UNIT", tmp_path / "systemd/user/hikma.service")
    monkeypatch.setattr(install, "HOME", tmp_path)
    monkeypatch.setattr(install, "run", lambda cmd, **k: calls.append(cmd) or (0, ""))
    monkeypatch.setattr(install.shutil, "which", lambda name: "/usr/bin/systemctl")
    lines = install.install(start=False)
    assert (tmp_path / "config/hikma/config.toml").read_text() == (install.HERE / "example.toml").read_text()
    assert "bin/hikma serve" in (tmp_path / "systemd/user/hikma.service").read_text()
    assert (tmp_path / ".local/bin/hikma").is_symlink()
    assert ["systemctl", "--user", "daemon-reload"] in calls and not any("enable" in c and "--now" in c for c in calls)
    assert any("hikma demo" in line for line in lines) and any("root/install.sh" in line for line in lines)
    (tmp_path / "config/hikma/config.toml").write_text("mine = true\n")
    assert any(line.startswith("Kept your settings") for line in install.install(start=False))
    assert (tmp_path / "config/hikma/config.toml").read_text() == "mine = true\n"  # never overwritten
