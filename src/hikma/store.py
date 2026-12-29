"""Writing Hikma's own files so that a power cut, a crash or a full disk leaves the old file or the new one, never half.

Every file under the data folder is written here (tests/test_store.py fails on a write anywhere else):

- `write_json` and `write_text` write a second file next to the first, make sure it is on the disk, and only then give
  it the first one's name. The version before stays as `<name>.bak`.
- `read_json` gives the default when there is no file. A damaged file is set aside as `<name>.damaged` and the version
  before it is used, so one bad sector does not empty the schedule.
- `append_line` adds to a log. A line that a power cut tore in half is closed first, so it cannot swallow the next one.

Files that decide who may come in (tokens, chat keys) keep no version before: an old copy could bring back a key that
was removed. When such a file is damaged nobody gets in with a key until new ones are made.
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from . import log

STALE = 3600  # seconds after which a temporary file belongs to a write that was cut off


def _sync_folder(folder: Path) -> None:
    """A new name is only safe once the folder that holds it is on the disk too."""
    with contextlib.suppress(OSError):  # some file systems (network shares) cannot do this
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _looks_whole(path: Path) -> bool:
    """Whether a JSON file is worth keeping as the version before: a cut leaves it empty, cut short or full of zeros."""
    try:
        with open(path, "rb") as f:
            if f.read(1) in (b"", b"\0"):
                return False
            f.seek(-1, os.SEEK_END)
            return f.read(1) not in (b"\0",)
    except OSError:
        return False


def _keep_before(path: Path) -> None:
    """The version that is about to be replaced becomes `<name>.bak`: a second name for the same data, not a copy."""
    if not _looks_whole(path):
        return
    link = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.bak.tmp")
    with contextlib.suppress(OSError):  # a file system without hard links simply has no version before
        link.unlink(missing_ok=True)
        os.link(path, link)
        os.replace(link, path.with_name(path.name + ".bak"))


def write_text(path: Path | str, text: str, *, backup: bool = False) -> None:
    """Replace a file's content in one step; only the owner may read it. `backup`: keep the version before."""
    path = Path(os.path.realpath(path))  # a file that is a link elsewhere stays one
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if backup:
            _keep_before(path)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise
    _sync_folder(path.parent)


def write_json(path: Path | str, data: Any, *, backup: bool = True, indent: int | None = 1) -> None:
    """`write_text` for data. It is turned into text first: data that cannot be written leaves the file as it was."""
    sep = None if indent else (",", ":")
    text = json.dumps(data, ensure_ascii=False, indent=indent, separators=sep)
    try:
        text.encode()
    except UnicodeEncodeError:  # a file name that is not proper text: written as \\u escapes, which JSON can carry
        text = json.dumps(data, indent=indent, separators=sep)
    write_text(path, text, backup=backup)


def _parse(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_json(path: Path | str, default: Any = None, *, backup: bool = True) -> Any:
    """What `write_json` wrote. No file: the default. A damaged one: the version before it, or the default."""
    path = Path(path)
    try:
        return _parse(path)
    except OSError:
        return default
    except ValueError:  # includes text that is not UTF-8
        pass
    before = path.with_name(path.name + ".bak")
    with contextlib.suppress(OSError):
        os.replace(path, path.with_name(path.name + ".damaged"))
    log.error("store", f"{path.name} was damaged; it was set aside as {path.name}.damaged")
    if not backup:
        return default
    try:
        data = _parse(before)
    except (OSError, ValueError):
        return default
    with contextlib.suppress(OSError):
        write_text(path, before.read_text(encoding="utf-8"))
    return data


def append_line(path: Path | str, line: str) -> None:
    """Add one line to a log and have it on the disk before going on."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "ab+") as f:
        end = f.seek(0, os.SEEK_END)
        torn = False
        if end:
            f.seek(end - 1)
            torn = f.read(1) != b"\n"
        f.write((b"\n" if torn else b"") + line.encode() + b"\n")
        f.flush()
        os.fdatasync(f.fileno())


def private_folder(folder: Path) -> None:
    """Make the folder, or close it: nobody but the owner looks inside, whatever the files in it allow (logs, old files)."""
    folder.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):  # somebody else's folder: it works as before
        folder.chmod(0o700)


def damaged(folder: Path) -> list[Path]:
    """Files that were set aside, newest first."""
    return sorted(folder.rglob("*.damaged"), key=lambda p: -p.stat().st_mtime) if folder.is_dir() else []


def sweep(folder: Path, now: float | None = None) -> int:
    """Remove what writes that were cut off left behind. Called once when the dashboard starts."""
    n = 0
    for p in folder.rglob(".*.tmp") if folder.is_dir() else []:
        with contextlib.suppress(OSError):
            if (now or time.time()) - p.stat().st_mtime > STALE:
                p.unlink()
                n += 1
    return n


def lost(folder: Path, since: float = 0) -> list[Path]:
    """Of those, the ones that no version before could stand in for: what they held is gone."""

    def saved(p: Path) -> bool:
        try:
            _parse(p.with_name(p.name.removesuffix(".damaged") + ".bak"))
            return True
        except (OSError, ValueError):
            return False

    return [p for p in damaged(folder) if p.stat().st_mtime >= since and not saved(p)]
