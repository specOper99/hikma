"""Files survive a kill, a cut in the middle of a write and a damaged disk block."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from hikma import store

SRC = Path(store.__file__).parent


def test_a_write_can_be_read_back_and_keeps_the_version_before(tmp_path):
    p = tmp_path / "a" / "x.json"
    store.write_json(p, {"v": 1})
    assert not p.with_name("x.json.bak").exists()
    store.write_json(p, {"v": 2, "text": "حكمة"})
    assert store.read_json(p) == {"v": 2, "text": "حكمة"}
    assert json.loads(p.with_name("x.json.bak").read_text()) == {"v": 1}
    assert sorted(f.name for f in p.parent.iterdir()) == ["x.json", "x.json.bak"]


def test_no_file_gives_the_default(tmp_path):
    assert store.read_json(tmp_path / "none.json", []) == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("rubbish", [b"", b'{"v": 2, "ro', b"\0" * 64, b"\xff\xfe\x00{"])
def test_a_damaged_file_is_set_aside_and_the_version_before_is_used(tmp_path, capsys, rubbish):
    p = tmp_path / "x.json"
    store.write_json(p, {"v": 1})
    store.write_json(p, {"v": 2})
    p.write_bytes(rubbish)
    assert store.read_json(p, {}) == {"v": 1}
    assert "x.json was damaged" in capsys.readouterr().err
    assert p.with_name("x.json.damaged").read_bytes() == rubbish
    assert json.loads(p.read_text()) == {"v": 1}  # put back, so the next read has nothing to repair
    assert [f.name for f in store.damaged(tmp_path)] == ["x.json.damaged"]


def test_a_damaged_file_never_replaces_the_good_version_before(tmp_path):
    p = tmp_path / "x.json"
    store.write_json(p, {"v": 1})
    store.write_json(p, {"v": 2})
    p.write_bytes(b"\0" * 32)
    store.write_json(p, {"v": 3})  # written without reading first
    assert json.loads(p.with_name("x.json.bak").read_text()) == {"v": 1}


def test_only_the_owner_reads_a_file_also_after_it_was_put_back(tmp_path):
    p = tmp_path / "x.json"
    store.write_json(p, {"v": 1})
    store.write_json(p, {"v": 2})
    assert p.stat().st_mode & 0o777 == 0o600
    p.write_text("{")
    assert store.read_json(p) == {"v": 1}
    assert p.stat().st_mode & 0o777 == 0o600


def test_without_a_version_before_a_damaged_file_gives_the_default(tmp_path):
    p = tmp_path / "tokens.json"
    store.write_json(p, [1], backup=False)
    store.write_json(p, [2], backup=False)
    assert [f.name for f in tmp_path.iterdir()] == ["tokens.json"]
    p.write_text("[")
    assert store.read_json(p, [], backup=False) == []


def test_data_that_cannot_be_written_leaves_the_file_alone(tmp_path):
    p = tmp_path / "x.json"
    store.write_json(p, {"v": 1})
    with pytest.raises(TypeError):
        store.write_json(p, {"v": object()})
    assert store.read_json(p) == {"v": 1}


def test_a_file_name_that_is_not_proper_text_can_be_kept(tmp_path):
    p = tmp_path / "x.json"
    store.write_json(p, ["bad\udce9name"])
    assert store.read_json(p) == ["bad\udce9name"]


@pytest.mark.parametrize("step", ["fsync", "replace"])
def test_a_full_disk_leaves_the_file_as_it_was(tmp_path, monkeypatch, step):
    p = tmp_path / "x.json"
    store.write_json(p, {"v": 1})

    def full(*_a, **_k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, step, full)
    with pytest.raises(OSError, match="No space"):
        store.write_json(p, {"v": 2}, backup=False)
    monkeypatch.undo()
    assert [f.name for f in tmp_path.iterdir()] == ["x.json"]
    assert store.read_json(p) == {"v": 1}


def test_the_content_is_on_the_disk_before_the_name_changes(tmp_path, monkeypatch):
    order = []
    fsync, replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (order.append("folder" if os.path.isdir(f"/proc/self/fd/{fd}") else "file"), fsync(fd)))
    monkeypatch.setattr(os, "replace", lambda a, b: (order.append("name"), replace(a, b)))
    store.write_json(tmp_path / "x.json", 1)
    assert order == ["file", "name", "folder"]


def test_a_torn_line_does_not_swallow_the_next_one(tmp_path):
    p = tmp_path / "log.jsonl"
    store.append_line(p, '{"n": 1}')
    with open(p, "a") as f:
        f.write('{"n": 2, "te')
    store.append_line(p, '{"n": 3}')
    assert p.read_text().splitlines() == ['{"n": 1}', '{"n": 2, "te', '{"n": 3}']


def test_a_thousand_kills_leave_no_damaged_file(tmp_path):
    r = subprocess.run(
        [sys.executable, str(Path(__file__).parent / "kill_writer.py"), str(tmp_path), "1000"], capture_output=True, text=True, timeout=300
    )
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["damaged"] == 0 and out["lost"] == 0, out
    assert out["writes"] > 100, out  # the writers were really writing when they were stopped
    assert out["left"] == out["swept"], out


# Writes that are not Hikma's own files: a download in pieces, an upload, a lock, a tool's own log, a picture made by
# ffmpeg, a file handed to the root helper.
ELSEWHERE = {
    "admin.py": {
        'open(job / ".lock", "w")',
        'open(part.path, "ab" if start else "wb")',
        "staged.write_text(template)",
        "os.replace(job / name, dest)",
    },
    "studio.py": {"new.write_bytes(raw)"},
    "tools.py": {'open(part, "wb")', 'open(log, "ab")'},
}


def test_no_module_writes_a_file_by_itself():
    write = re.compile(r"""\w[\w.\[\]]*\.write_(?:text|bytes)\(|\bopen\([^)]*,\s*["'][wax][^)]*\)|os\.replace\(|json\.dump\(""")
    found = []
    for f in sorted(SRC.glob("*.py")):
        if f.name in ("store.py", "demo.py"):
            continue
        for n, line in enumerate(f.read_text().splitlines(), 1):
            m = write.search(line)
            if m and not m[0].startswith("store.") and not any(x in line for x in ELSEWHERE.get(f.name, ())):
                found.append(f"{f.name}:{n}: {line.strip()}")
    assert found == [], "use store.write_json, store.write_text or store.append_line"


def test_the_data_folder_is_closed_to_other_accounts(tmp_path):
    new, old = tmp_path / "a" / "new", tmp_path / "old"
    old.mkdir(mode=0o775)
    store.append_line(old / "events.jsonl", "{}")
    for folder in (new, old):
        store.private_folder(folder)
        assert folder.stat().st_mode & 0o777 == 0o700
    assert (old / "events.jsonl").read_text() == "{}\n"


def test_files_set_aside_are_listed_and_old_leftovers_swept(tmp_path):
    import os

    assert store.damaged(tmp_path / "none") == [] and store.sweep(tmp_path / "none") == 0
    for name, t in (("a.json.damaged", 10), ("b.json.damaged", 20), (".x.json.1.2.tmp", 10), (".y.json.1.2.tmp", 9000), ("keep.tmp", 1)):
        (tmp_path / name).write_text("x")
        os.utime(tmp_path / name, (t, t))
    assert [p.name for p in store.damaged(tmp_path)] == ["b.json.damaged", "a.json.damaged"]
    assert store.sweep(tmp_path, now=10_000) == 1, "a write that may still be going on is left alone"
    assert sorted(p.name for p in tmp_path.glob("*.tmp")) == [".y.json.1.2.tmp", "keep.tmp"]
    assert store.sweep(tmp_path) == 1


def test_what_cannot_be_read_or_linked_is_not_kept_as_the_version_before(tmp_path, monkeypatch):
    f = tmp_path / "a.json"
    store.write_json(f, 1)
    store.write_json(f, 2)
    assert (tmp_path / "a.json.bak").read_text() == "1"

    def no_links(*a, **k):
        raise OSError("not on this file system")

    monkeypatch.setattr(store.os, "link", no_links)
    store.write_json(f, 3)
    assert store.read_json(f) == 3 and (tmp_path / "a.json.bak").read_text() == "1"
    monkeypatch.setattr(store.os, "fsync", lambda fd: None)
    store._sync_folder(tmp_path / "missing")
    assert store._looks_whole(tmp_path) is False
