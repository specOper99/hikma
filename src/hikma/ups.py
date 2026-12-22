"""A UPS (battery backup): its charge and state, word when the power is back, and a shutdown before it is empty.

Read through NUT (`upsc`) or apcupsd (`apcaccess`), whichever is installed and answers. Without either, or
without a UPS, this module does nothing.
"""

from __future__ import annotations

import re
import shutil
import threading
import time

from . import events, settings
from .config import DATA
from .util import HikmaError, read, run

MARKER = DATA / "blackbox" / "power-shutdown"  # holds the id of the run that was shut down on battery


def _num(v) -> float | None:
    try:
        return float(str(v).split()[0])
    except (ValueError, IndexError):
        return None


def _watts(load: float | None, nominal: float | None) -> int | None:
    return round(load * nominal / 100) if load is not None and nominal else None


def parse_upsc(text: str) -> dict | None:
    """NUT: `upsc <name>` prints `key: value` lines; ups.status holds flags such as OL (on line), OB (on battery), LB."""
    kv = dict(line.split(": ", 1) for line in text.splitlines() if ": " in line)
    flags = (kv.get("ups.status") or "").split()
    if not flags:
        return None
    load = _num(kv.get("ups.load"))
    maker, model = kv.get("device.mfr") or kv.get("ups.mfr"), kv.get("device.model") or kv.get("ups.model")
    watts = _num(kv.get("ups.realpower"))
    return {
        "name": " ".join(x.strip() for x in (maker, model) if x) or "UPS",
        "status": "online" if "OL" in flags else "low" if "LB" in flags else "battery",
        "charge": _num(kv.get("battery.charge")),
        "runtime": _num(kv.get("battery.runtime")),  # seconds
        "load": load,
        "watts": round(watts) if watts is not None else _watts(load, _num(kv.get("ups.realpower.nominal"))),
    }


def parse_apcaccess(text: str) -> dict | None:
    """apcupsd: `apcaccess` prints `KEY : value unit` lines."""
    kv = {k.strip(): v.strip() for k, sep, v in (line.partition(":") for line in text.splitlines()) if sep}
    state = kv.get("STATUS", "")
    if not state or "COMMLOST" in state:
        return None
    minutes, load = _num(kv.get("TIMELEFT")), _num(kv.get("LOADPCT"))
    return {
        "name": kv.get("MODEL") or "UPS",
        "status": "online" if "ONLINE" in state else "low" if "LOWBATT" in state else "battery",
        "charge": _num(kv.get("BCHARGE")),
        "runtime": minutes * 60 if minutes is not None else None,
        "load": load,
        "watts": _watts(load, _num(kv.get("NOMPOWER"))),
    }


def read_ups() -> dict | None:
    if shutil.which("upsc"):
        rc, out = run(["upsc", "-l"], timeout=5)
        for name in [x for x in out.splitlines() if re.fullmatch(r"[\w.-]+", x)] if rc == 0 else []:
            rc, out = run(["upsc", name], timeout=5)
            u = parse_upsc(out) if rc == 0 else None
            if u:
                return u
    if shutil.which("apcaccess"):
        rc, out = run(["apcaccess"], timeout=5)
        if rc == 0:
            return parse_apcaccess(out)
    return None


def left(u: dict) -> str:
    """ "82%, about 14 min left", from whatever the UPS reports."""
    parts = [
        f"{u['charge']:.0f}%" if u.get("charge") is not None else None,
        f"about {max(1, round(u['runtime'] / 60))} min left" if u.get("runtime") is not None else None,
    ]
    return ", ".join(p for p in parts if p) or "charge unknown"


def should_shut_down(u: dict | None, minutes: int) -> bool:
    """On battery, and either the UPS says the battery is low or less than `minutes` of running time are left."""
    if not u or u["status"] == "online" or not minutes:
        return False
    return u["status"] == "low" or (u.get("runtime") is not None and u["runtime"] <= minutes * 60)


_state: dict = {"v": None, "out_since": None, "shutting": False}


def current() -> dict | None:
    return _state["v"]


def shutting_down() -> bool:
    return _state["shutting"]


def shut_down(u: dict) -> None:
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    MARKER.write_text((read("/proc/sys/kernel/random/boot_id") or "").replace("-", ""))
    events.log_event("alert", f"The UPS battery is almost empty ({left(u)}). Shutting the computer down now.", "detected")
    time.sleep(3)  # let the alert leave
    from . import admin  # imported here: admin is the largest module and is not needed to read a UPS

    try:
        admin.root("poweroff")
    except HikmaError as e:
        rc, _ = run(["systemctl", "poweroff"], timeout=20)
        if rc != 0:
            events.log_event(
                "alert", f"Could not shut down on low battery ({e}). Update the root helper: sudo bash root/install.sh", "detected"
            )


def step(u: dict | None, now: float) -> None:
    """One look at the UPS: notice the power coming back, and shut down in time."""
    _state["v"] = u
    if not u:
        return
    if u["status"] != "online":
        if _state["out_since"] is None:
            _state["out_since"] = now
        if should_shut_down(u, settings.ups_minutes()) and not _state["shutting"]:
            _state["shutting"] = True
            shut_down(u)
    elif _state["out_since"] is not None:
        mins = max(1, round((now - _state["out_since"]) / 60))
        _state.update(out_since=None, shutting=False)
        events.log_event("alert", f"The power is back after {mins} min. UPS battery: {left(u).split(',')[0]}.", "detected")


def _loop() -> None:
    while True:
        try:
            step(read_ups(), time.time())
        except Exception as e:  # a UPS that answers oddly must not stop the watching
            print(f"ups: {e}", flush=True)
        time.sleep(10 if _state["v"] else 60)


def start() -> None:
    threading.Thread(target=_loop, daemon=True).start()
