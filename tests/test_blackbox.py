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
