"""A UPS read through NUT or apcupsd: parsing, the power coming back, and shutting down in time."""

import pytest

from hikma import ups

UPSC = """Init SSL without certificate database
battery.charge: 82
battery.runtime: 840
device.mfr: CPS
device.model: CP1000PFCLCD
ups.load: 21
ups.realpower.nominal: 600
ups.status: {status}
"""
APC = """APC      : 001,036,0875
DATE     : 2026-01-05 10:00:00 +0000
MODEL    : Back-UPS XS 1000M
STATUS   : {status}
LOADPCT  : 12.0 Percent
BCHARGE  : 64.0 Percent
TIMELEFT : 9.5 Minutes
NOMPOWER : 600 Watts
"""


@pytest.mark.parametrize("flags,want", [("OL CHRG", "online"), ("OB DISCHRG", "battery"), ("OB LB", "low"), ("OL LB", "online")])
def test_nut(flags, want):
    u = ups.parse_upsc(UPSC.format(status=flags))
    assert u["status"] == want
    assert (u["name"], u["charge"], u["runtime"], u["watts"]) == ("CPS CP1000PFCLCD", 82, 840, 126)
    assert ups.parse_upsc("Error: Driver not connected") is None


@pytest.mark.parametrize("state,want", [("ONLINE", "online"), ("ONBATT", "battery"), ("ONBATT LOWBATT", "low")])
def test_apcupsd(state, want):
    u = ups.parse_apcaccess(APC.format(status=state))
    assert u["status"] == want and (u["name"], u["charge"], u["runtime"], u["watts"]) == ("Back-UPS XS 1000M", 64, 570, 72)
    assert ups.parse_apcaccess(APC.format(status="COMMLOST")) is None


def test_what_is_left_in_words():
    assert ups.left({"charge": 82.0, "runtime": 840}) == "82%, about 14 min left"
    assert ups.left({"charge": None, "runtime": 20}) == "about 1 min left"
    assert ups.left({}) == "charge unknown"


@pytest.mark.parametrize(
    "status,runtime,minutes,want",
    [
        ("online", 60, 3, False),
        ("battery", 600, 3, False),
        ("battery", 170, 3, True),
        ("battery", None, 3, False),  # no running time reported: wait for the low-battery flag
        ("low", None, 3, True),
        ("low", 30, 0, False),  # turned off in the settings
    ],
)
def test_when_to_shut_down(status, runtime, minutes, want):
    assert ups.should_shut_down({"status": status, "runtime": runtime}, minutes) is want
    assert ups.should_shut_down(None, 3) is False


@pytest.fixture
def watching(monkeypatch):
    logged, shut = [], []
    monkeypatch.setattr(ups, "_state", {"v": None, "out_since": None, "shutting": False})
    monkeypatch.setattr(ups.events, "log_event", lambda kind, text, source, meta=None: logged.append(text))
    monkeypatch.setattr(ups.settings, "ups_minutes", lambda: 3)
    monkeypatch.setattr(ups, "shut_down", lambda u: shut.append(u))
    return logged, shut


def test_the_power_coming_back_is_reported_once(watching):
    logged, shut = watching
    on, out = {"status": "online", "charge": 71.0, "runtime": 900}, {"status": "battery", "charge": 80.0, "runtime": 900}
    ups.step(on, 0)
    ups.step(out, 100)
    ups.step(out, 200)
    ups.step(on, 340)
    ups.step(on, 350)
    assert logged == ["The power is back after 4 min. UPS battery: 71%."] and shut == []
    assert ups.current() == on


def test_it_shuts_down_once_when_the_battery_is_almost_empty(watching):
    _logged, shut = watching
    low = {"status": "battery", "charge": 9.0, "runtime": 120}
    ups.step(low, 0)
    ups.step(low, 10)
    assert shut == [low] and ups.shutting_down()
    ups.step(None, 20)
    assert ups.current() is None, "a UPS that stops answering is shown as gone"


def test_shutdown_marks_the_run_and_falls_back_without_the_helper(tmp_path, monkeypatch):
    from hikma import admin
    from hikma.util import HikmaError

    logged, ran = [], []
    monkeypatch.setattr(ups, "MARKER", tmp_path / "blackbox" / "power-shutdown")
    monkeypatch.setattr(ups.events, "log_event", lambda kind, text, source, meta=None: logged.append(text))
    monkeypatch.setattr(ups.time, "sleep", lambda s: None)
    monkeypatch.setattr(ups, "read", lambda p, d=None: "aaaa-bbbb")
    monkeypatch.setattr(admin, "root", lambda *a, **k: (_ for _ in ()).throw(HikmaError("old helper")))
    monkeypatch.setattr(ups, "run", lambda cmd, timeout=30: ran.append(cmd) or (1, "denied"))
    ups.shut_down({"charge": 5.0, "runtime": 60})
    assert ups.MARKER.read_text() == "aaaabbbb"
    assert ran == [["systemctl", "poweroff"]]
    assert "almost empty (5%, about 1 min left)" in logged[0] and "Could not shut down" in logged[1]
