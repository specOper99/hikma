"""Sudden stops: reading the kernel's reset reason, naming a cause, and keeping the evidence."""

import json

import pytest

from hikma import blackbox as bb

GIB = 2**30


def test_reset_reason_is_read_from_the_kernel_log():
    log = "Linux version 7.3.0\nx86/amd: Previous system reset reason [0x00080800]: software wrote 0x6 to reset control register 0xCF9\n"
    assert bb.reset_reasons(log) == ["software wrote 0x6 to reset control register 0xCF9"]
    assert bb.reset_reasons("nothing here") == []


@pytest.mark.parametrize("release,ok", [("6.16.0", True), ("7.3.0-1007-oem", True), ("6.14.0-1018-oem", False), ("", False)])
def test_which_kernels_log_a_reason(release, ok):
    assert bb.logs_reasons(release) is ok


@pytest.mark.parametrize(
    "reasons,can_tell,free,cause",
    [
        ([], True, 80, "power"),
        ([], True, None, "power"),
        ([], True, 1.5, "memory"),  # frozen by full memory, then switched off
        ([], False, 80, "unknown"),  # an older kernel: silence means nothing
        (["thermal pin BP_THERMTRIP_L was tripped"], True, 80, "heat"),
        (["an uncorrected error caused a data fabric sync flood event"], True, 80, "hardware"),
        (["hardware watchdog timer expired"], True, 80, "freeze"),
        (["power button was pressed for 4 seconds"], True, 80, "button"),
        (["something new"], True, 80, "restart"),
    ],
)
def test_verdict(reasons, can_tell, free, cause):
    v = bb.verdict(reasons, can_tell, {"free_gib": free} if free is not None else None)
    assert v["cause"] == cause and v["advice"]


def _rep(cause="power", kernel="7.0", watts=100):
    return {"verdict": {"cause": cause}, "kernel": kernel, "last": {"watts": watts}}


def test_pattern_names_what_the_stops_share():
    assert bb.pattern([_rep()], 5) is None, "one stop is not a pattern"
    p = bb.pattern([_rep(kernel="7.0", watts=25), _rep(kernel="7.3", watts=130)], 9)
    assert p.startswith("2 of the last 9") and "loss of power" in p and "2 different kernels" in p and "idle and under load" in p
    assert "loss of power" not in bb.pattern([_rep(), _rep("heat")], 9)


def test_reading_is_compact_and_survives_missing_sensors():
    m = {
        "gpu": {"busy": 96, "temp": 59, "power": 101.0, "mem_used": 33 * GIB},
        "cpu": {"temp": 58, "load": 2.04},
        "ram": {"total": 128 * GIB, "used": 48 * GIB},
    }
    s = {"models": [{"id": "a", "name": "Model A", "status": "loaded"}], "comfy": {"running": 1}}
    r = bb.reading(m, s, "some avg10=1.50 avg60=0.00 avg300=0.00 total=1", 5)
    assert (r["free_gib"], r["gpu_gib"], r["stall"], r["model"], r["job"]) == (80, 33, 1.5, "Model A", True)
    assert bb.reading({"ram": {"total": GIB, "used": 0}}, None, "", 5)["gpu"] is None
    assert len(json.dumps(r)) < 260


def test_a_half_written_last_line_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(bb, "DATA", tmp_path)
    bb.folder().mkdir()
    (bb.folder() / "b1.jsonl").write_text('{"t": 1}\n{"t": 2}\n{"t": 3, "gp')
    assert [x["t"] for x in bb._samples("b1")] == [1, 2]
    assert bb._samples("missing") == []


def test_trim_keeps_the_newest(tmp_path):
    f = tmp_path / "x.jsonl"
    f.write_text("".join(f"{i}\n" for i in range(10)))
    bb.trim(f, keep=3)
    assert f.read_text() == "7\n8\n9\n"


def test_readings_from_the_chart_history():
    rows = [[t, 33, 96, 59, 100, 48, 58] for t in range(0, 100, 10)] + [[95, None, None, None, None, None, None]]
    got = bb.from_history(rows, 50, 80, 128 * GIB)
    assert [x["t"] for x in got] == [50, 60, 70, 80] and got[0]["free_gib"] == 80 and got[0]["watts"] == 100


def test_power_advice_asks_about_a_power_cut_before_blaming_the_supply():
    advice = bb.verdict([], True, None)["advice"]
    assert advice.index("lights or the router") < advice.index("UPS") < advice.index("power supply")


def test_the_router_address_is_read_from_the_routing_table():
    table = (
        "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\n"
        "wlan0\t0000A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\n"
        "wlan0\t00000000\t0100A8C0\t0003\t0\t0\t600\t00000000\n"
    )
    assert bb.gateway(table) == "192.168.0.1"
    assert bb.gateway("Iface\tDestination\n") is None


@pytest.mark.parametrize(
    "entry,usual,want",
    [
        ({"net": 75}, [14, 16, 15], "cut"),  # the router was starting too
        ({"net": None}, [14, 16, 15], "cut"),  # it never came back in time
        ({"net": 17}, [14, 16, 15], "alone"),
        ({"net": 30}, [14, 16, 15], None),  # in between: say nothing
        ({"net": 75}, [14], None),  # too few normal starts to compare with
        (None, [14, 16, 15], None),
    ],
)
def test_a_late_network_points_to_a_power_cut(entry, usual, want):
    assert bb.power_evidence(entry, usual) == want


def test_evidence_changes_the_verdict_and_the_pattern():
    cut, alone = bb.verdict([], True, None, "cut"), bb.verdict([], True, None, "alone")
    assert cut["cause"] == "cut" and "UPS" in cut["advice"]
    assert alone["cause"] == "power" and "power supply" in alone["advice"]
    assert bb.verdict([], True, {"free_gib": 50, "ups": "battery"})["title"] == "Power cut: the UPS battery ran out"
    assert bb.verdict(["hardware watchdog timer expired"], True, None, "cut")["cause"] == "freeze", "a logged reason wins"
    p = bb.pattern([_rep("cut"), _rep("cut"), _rep()], 9)
    assert "loss of power" in p and "After 2 of them the network was down too" in p


def test_an_old_report_gets_a_fresh_verdict_and_the_network_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(bb, "DATA", tmp_path)
    keep = bb._saved("b1")
    keep.parent.mkdir(parents=True)
    old = {"id": "b1", "reasons": [], "last": None, "samples": [{"t": 1}], "kernel": "7.3", "verdict": {"cause": "power", "advice": "old"}}
    keep.write_text(json.dumps(old))
    r = bb._report({"id": "b1"}, {"id": "b2"}, {"b2": {"net": 80, "t": 5}}, [15, 16])
    assert r["verdict"]["cause"] == "cut" and r["verdict"]["advice"] != "old"
    saved = json.loads(keep.read_text())
    assert saved["net"] == {"net": 80, "t": 5} and "verdict" not in saved
    r = bb._report({"id": "b1"}, {"id": "b2"}, {"b2": {"net": None, "pending": True}}, [15, 16])
    assert r["net"]["net"] == 80, "what was measured is not replaced by a guess"


def test_the_ups_state_is_recorded():
    m = {"ram": {"total": GIB, "used": 0}}
    assert bb.reading(m, {"ups": {"status": "battery"}}, "", 5)["ups"] == "battery"
    assert "ups" not in bb.reading(m, {"ups": None}, "", 5)
