"""`hikma install`: set Hikma up for the current user, from a checkout or from a pip/pipx install.

No root is needed: a starter settings file (kept if one exists), and the dashboard as a user service that
starts at login and at boot. The optional root helper is a separate, deliberate step with sudo."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from . import store
from .config import DASH_PORT, HERE, HOME
from .util import HikmaError, run

CONFIG = HOME / ".config/hikma/config.toml"
UNIT = HOME / ".config/systemd/user/hikma.service"


def checkout() -> Path | None:
    """The repository folder when Hikma runs straight from a checkout (bin/hikma), else None."""
    top = HERE.parent.parent
    return top if (top / "bin/hikma").is_file() and (top / "pyproject.toml").is_file() else None


def serve_command(python: str = sys.executable, top: Path | None = None) -> str:
    """How the service starts the dashboard: the checkout's launcher, or the installed package."""
    return f"/usr/bin/python3 {top}/bin/hikma serve" if top else f"{python} -m hikma serve"


def unit_text(command: str) -> str:
    return f"""# User service for the Hikma dashboard. Written by `hikma install`; run it again after moving Hikma.
[Unit]
Description=Hikma dashboard (local AI server control)
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
# The service says when it is up, and gives a sign of life every 20 seconds; if it answers nobody for two minutes it
# is started again (life.py).
Type=notify
NotifyAccess=main
WatchdogSec=120
TimeoutStartSec=120
TimeoutStopSec=10
ExecStart={command}
Restart=on-failure
RestartSec=3
# No NoNewPrivileges= here: the optional root helper is reached through sudo, which needs it off.

[Install]
WantedBy=default.target
"""


def install(start: bool = True) -> list[str]:
    """Do the set-up and return what was done, as lines to print."""
    done = []
    top = checkout()
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    if not CONFIG.exists():
        shutil.copyfile(HERE / "example.toml", CONFIG)
        done.append(f"Created {CONFIG}: review it before you rely on it.")
    else:
        done.append(f"Kept your settings in {CONFIG}.")
    if top:
        link = HOME / ".local/bin/hikma"
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or not link.exists():
            link.unlink(missing_ok=True)
            link.symlink_to(top / "bin/hikma")
            done.append(f"The hikma command is {link}.")
    if not shutil.which("systemctl"):
        raise HikmaError("systemd was not found, so the service was not set up. Start the dashboard by hand with: hikma serve")
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(UNIT, unit_text(serve_command(top=top)))
    run(["systemctl", "--user", "daemon-reload"])
    if start:
        rc, out = run(["systemctl", "--user", "enable", "--now", "hikma.service"])
        if rc:
            raise HikmaError(f"the service was written to {UNIT} but did not start: {out.strip()[-300:]}")
        done.append(f"Hikma is running: http://127.0.0.1:{DASH_PORT}")
    else:
        done.append(f"The service is in {UNIT}. Start it with: systemctl --user enable --now hikma.service")
    rc, _ = run(["loginctl", "enable-linger", os.environ.get("USER", "")])
    if rc:
        done.append("To start Hikma at boot without a login, run once: sudo loginctl enable-linger $USER")
    done.append(f"Optional, once: sudo bash {HERE / 'root/install.sh'}  (lets the dashboard install models, update and restart)")
    done.append("Try the dashboard on made-up data first with: hikma demo")
    return done
