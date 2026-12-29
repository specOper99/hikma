"""Setup check: is everything Hikma manages installed and where the config says it is?

``hikma doctor`` and the System page's "Setup check" show the same list. Health (health.py) answers "does it
work right now?"; this module answers "is it set up?", with the next step for each gap.
"""

from __future__ import annotations

import os
import shutil
import sys
import tomllib
from pathlib import Path

from . import admin, confcheck, layout, tailscale, ups
from .config import (
    CHAT_MODELS,
    COMFY_DIR,
    CONFIG_FILE,
    CONFIG_NOTES,
    DASH_UNIT,
    DATA,
    HELPER,
    LLAMA_DIR,
    LLAMA_INI,
    OUTPUTS,
    SERVICE_PROBLEMS,
    SERVICES,
    STAGING,
    TAILSCALE,
)
from .util import read, run

GUIDE = "docs/setup.md"


def item(group: str, name: str, ok: bool | None, detail: str, fix: str | None = None) -> dict:
    """ok: True = set up, None = optional and missing, False = needed and missing."""
    return {"group": group, "name": name, "ok": ok, "detail": detail, "fix": None if ok else fix}


def check_python(version: tuple[int, ...]) -> dict:
    ok = version[:2] >= (3, 11)
    return item("Hikma", "Python 3.11 or newer", ok, ".".join(map(str, version[:3])), "Install a newer Python (Ubuntu 24.04+ has one)")


def check_path(group: str, name: str, path: Path, fix: str, optional: bool = False) -> dict:
    exists = path.exists()
    return item(group, name, True if exists else None if optional else False, str(path) if exists else f"{path} not found", fix)


HELPER_VERSION = 4  # what this version of Hikma can ask the root helper to do
HELPER_INSTALLED_AT = "/usr/local/sbin/hikma-root"  # where root/install.sh puts it


ROOT_SETTINGS = "/etc/hikma/root.toml"  # what only root may change about the helper


def root_settings(path: str = ROOT_SETTINGS) -> str:
    """The helper's own settings, read the way the helper reads them: only a file that root owns and nobody else can write."""
    try:
        st = os.stat(path)
    except OSError:
        return ""
    return (read(path, "") or "") if st.st_uid == 0 and not st.st_mode & 0o022 else ""


def helper_staging(root_toml: str, home: Path) -> Path:
    """The one folder the root helper takes files from: its default, or the one root wrote in its own settings."""
    try:
        chosen = tomllib.loads(root_toml).get("staging_dir")
    except tomllib.TOMLDecodeError:
        chosen = None
    return Path(str(chosen)) if chosen else home / ".local/share/hikma/staging"


def check_staging(ours: Path, theirs: Path) -> dict:
    """Downloads and chat templates wait in a staging folder until the root helper installs them. The helper
    refuses files from any other folder, so the two must name the same one."""
    # the helper compares the names as written, and does not follow a link to its folder
    if Path(ours) == Path(theirs) and not Path(ours).is_symlink():
        return item("Hikma", "Staging folder matches the root helper", True, str(ours))
    return item(
        "Hikma",
        "Staging folder matches the root helper",
        False,
        f"Hikma stages files in {ours}, but the root helper only takes them from {theirs}, so model installs and chat templates fail",
        f'Set staging_dir = "{theirs}" under [admin] in the settings file and restart Hikma '
        f"(or, as root, set staging_dir in {ROOT_SETTINGS})",
    )


def check_helper(path: str, exists: bool, status: str) -> dict:
    """The helper answers `status` with its name and version."""
    if not exists:
        return item(
            "Hikma", "Root helper", None, "not installed (model installs, updates and restarts are off)", "sudo bash root/install.sh"
        )
    if not admin.root_only(path):
        said = f"{path} or its folder can be changed by somebody other than root, and it runs as root"
        return item("Hikma", "Root helper", False, said, "sudo bash root/install.sh")
    last = (status.split() or ["?"])[-1]
    if last.isdigit() and int(last) < HELPER_VERSION:
        fix = "sudo bash root/install.sh"
        if path != HELPER_INSTALLED_AT:  # the settings name another file, so installing alone would change nothing
            fix += f', then set helper = "{HELPER_INSTALLED_AT}" under [admin] in the settings file and restart Hikma'
        return item(
            "Hikma",
            "Root helper",
            None,
            f"version {last} is installed; version {HELPER_VERSION} adds newer model settings and shutting down on UPS battery",
            fix,
        )
    return item("Hikma", "Root helper", True, path)


def check_ups(u: dict | None) -> dict:
    return item(
        "Power",
        "UPS (battery backup)",
        True if u else None,
        f"{u['name']}: {u['status']}, {ups.left(u)}" if u else "none found (optional: readings, alerts and a shutdown before it is empty)",
        f"Connect a UPS by USB and set up NUT or apcupsd. See {GUIDE}",
    )


def check_tool(name: str, why: str, package: str) -> dict:
    found = shutil.which(name)
    return item("Tools", name, True if found else None, found or f"not installed ({why})", f"sudo apt install {package}")


def check_unit(name: str, service: dict, load_state: str) -> dict:
    ok = load_state.strip() == "loaded"
    scope = "--user " if service["kind"] == "user" else ""
    return item(
        "Services",
        service["label"],
        ok,
        f"{service['unit']} {'installed' if ok else 'not found'}",
        f"Create {service['unit']} (examples in packaging/systemd/), then: systemctl {scope}enable --now {service['unit']}. "
        f"Or set enabled = false for it in the config. See {GUIDE}",
    )


def check_container(service: dict, inspect_rc: int) -> dict:
    ok = inspect_rc == 0
    return item(
        "Services",
        service["label"],
        ok,
        f"container {service['container']} {'found' if ok else 'not found'}",
        f"Start it with Docker (commands in {GUIDE}), or set enabled = false for it in the config",
    )


def check_layout(found: dict) -> dict:
    """Data of a newer Hikma is read as well as this one can, and may miss what the newer one added."""
    newer = found["layout"] > layout.LAYOUT
    said = f"written by Hikma {found['hikma']}, which is newer than this one" if newer else f"layout {found['layout'] or 1}"
    return item("Hikma", "Data folder fits this version", not newer, said, "Update Hikma: git pull, or pipx upgrade hikma")


def check_settings(notes: list[confcheck.Note]) -> list[dict]:
    """One line for each setting that could not be used, or for all of them when they are fine."""
    if not notes:
        return [item("Hikma", "Settings are understood", True, "every name and value in the file")]
    return [item("Hikma", f"Setting {n['key']}", None if n["old"] else False, n["text"], n["fix"]) for n in notes]


def checks() -> list[dict]:
    out = [
        check_python(sys.version_info[:3]),
        item(
            "Hikma",
            "Config file",
            True if CONFIG_FILE and CONFIG_FILE.exists() else None,
            str(CONFIG_FILE) if CONFIG_FILE else "using the defaults",
            "Copy hikma.example.toml to ~/.config/hikma/config.toml",
        ),
        *check_settings(CONFIG_NOTES),
        check_layout(layout.found(DATA)),
        item("Hikma", "Data folder is writable", os.access(DATA, os.W_OK), str(DATA), f"mkdir -p {DATA}"),
    ]
    _, state = run(["systemctl", "--user", "is-enabled", DASH_UNIT], timeout=5)
    enabled = state.strip() == "enabled"
    out.append(
        item(
            "Hikma",
            "Starts with the computer",
            enabled,
            f"{DASH_UNIT}: {state.strip()[:60] or 'unknown'}",
            "Run scripts/install.sh from the Hikma folder",
        )
    )
    _, linger = run(["loginctl", "show-user", str(os.getuid()), "-p", "Linger", "--value"], timeout=5)
    out.append(
        item(
            "Hikma",
            "Runs without anyone logged in",
            linger.strip() == "yes",
            f"linger: {linger.strip()[:20] or 'unknown'}",
            "sudo loginctl enable-linger $USER",
        )
    )
    exists = os.path.exists(HELPER)
    out.append(check_helper(HELPER, exists, run(["sudo", "-n", HELPER, "status"], timeout=10)[1] if exists else ""))
    if exists:
        out.append(check_staging(STAGING, helper_staging(root_settings(), Path.home())))

    for name, s in SERVICES.items():
        if s["kind"] == "docker":
            rc, _ = run(["docker", "inspect", "-f", "{{.Id}}", s["container"]], timeout=10)
            out.append(check_container(s, rc))
        else:
            scope = ["--user"] if s["kind"] == "user" else []
            _, loaded = run(["systemctl", *scope, "show", "-p", "LoadState", "--value", s["unit"]], timeout=5)
            out.append(check_unit(name, s, loaded))

    for problem in SERVICE_PROBLEMS:  # entries under [services] extra that could not be used
        out.append(
            item(
                "Services", "Your own services", False, problem, "Correct the entry under [services] in the settings file and restart Hikma"
            )
        )

    out += [
        check_path("Folders", "llama.cpp", LLAMA_DIR, f"Install a llama.cpp build there, or set [chat] install_dir. See {GUIDE}"),
        check_path("Folders", "Chat model presets", LLAMA_INI, f"Create the router presets file (example in {GUIDE})"),
        check_path("Folders", "Chat models", CHAT_MODELS, f"sudo mkdir -p {CHAT_MODELS}"),
    ]
    if "comfyui" in SERVICES:
        out.append(check_path("Folders", "ComfyUI", COMFY_DIR, "Clone ComfyUI there, or set [comfyui] dir"))
        out.append(check_path("Folders", "Outputs", OUTPUTS, "Set [dashboard] outputs_dir to ComfyUI's output folder", optional=True))
    out += [
        check_tool("ffmpeg", "previews in the Gallery", "ffmpeg"),
        check_tool("ffprobe", "prompts and length of videos", "ffmpeg"),
        check_tool("gio", "moving deleted files to the Trash", "libglib2.0-bin"),
    ]
    out.append(check_ups(ups.read_ups()))
    if TAILSCALE:
        dns = tailscale.tailscale_info().get("dns")
        out.append(
            item(
                "Remote access",
                "Tailscale",
                bool(dns),
                "connected" if dns else "not connected",
                "Install it from tailscale.com, then: sudo tailscale up. Or set [tailscale] enabled = false",
            )
        )
    return out


def report() -> dict:
    items = checks()
    return {
        "items": items,
        "summary": {
            "ok": sum(i["ok"] is True for i in items),
            "optional": sum(i["ok"] is None for i in items),
            "missing": sum(i["ok"] is False for i in items),
        },
    }


GET = {"/api/doctor": lambda p: report()}
