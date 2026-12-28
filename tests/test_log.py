"""The service's log: lines that a program can read back, a number that ties them to what the browser saw, and no flood."""

import shlex

import pytest

from hikma import log


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(log, "_seen", {})


def pairs(line: str) -> dict:
    return dict(x.split("=", 1) for x in shlex.split(line))


def test_a_line_reads_back_as_pairs(capsys):
    log.error("scheduler", 'a "tick" failed', ValueError("no\nsuch day"), run="r1", empty=None)
    out = capsys.readouterr().err
    assert out.count("\n") == 1, "one event is one line, whatever is in it"
    d = pairs(out)
    assert d["level"] == "error" and d["part"] == "scheduler" and d["msg"] == 'a "tick" failed' and d["run"] == "r1"
    assert d["error"].startswith("ValueError: no") and "empty" not in d and "request" not in d


def test_the_same_trouble_is_written_once_in_ten_minutes(capsys, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(log.time, "monotonic", lambda: now[0])
    for _ in range(50):
        log.warning("sampler", "a reading failed", OSError("gone"))
    log.warning("sampler", "a reading failed", OSError("another reason"))
    assert len(capsys.readouterr().err.splitlines()) == 2
    now[0] += log.REPEAT_AFTER
    log.warning("sampler", "a reading failed", OSError("gone"))
    assert pairs(capsys.readouterr().err)["repeated"] == "49"


def test_only_the_journal_gets_the_priority_mark(capsys, monkeypatch):
    monkeypatch.setenv("JOURNAL_STREAM", "1:2")
    log.info("server", "started")
    assert capsys.readouterr().err.startswith("level=info")
    monkeypatch.setattr(log, "_to_journal", lambda: True)
    log.info("server", "started")
    assert capsys.readouterr().err.startswith("<6>level=info")
