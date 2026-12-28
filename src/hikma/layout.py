"""Which layout the data folder has, and bringing an older one up to date when the dashboard starts.

`version.json` in the folder holds the number of the layout and the version of Hikma that wrote it last. The number
stands for the folder and not in each file: files that belong together change together, and an older Hikma can still
read them all, so going back one version stays possible.

To change a layout: raise LAYOUT, and add a step to STEPS that turns a folder of the layout before into the new one.
Before any step runs, every settings and history file is copied to `before-layout-<n>/`; when a step fails the copies
are put back and the dashboard does not start, so nothing ever runs on half a change. Add the data of the version
before to tests/fixtures (scripts/make-old-data.py) so that tests/test_layout.py upgrades it from then on."""

import shutil
from collections.abc import Callable
from pathlib import Path

from . import __version__, log, store
from .util import HikmaError

LAYOUT = 1  # 0: up to version 0.7, which wrote no number; 1: the same files, with the number
STEPS: dict[int, Callable[[Path], None]] = {}  # {n: brings a folder of layout n-1 to layout n}; 1 needed no change
MARK = "version.json"


def found(folder: Path) -> dict:
    """{"layout", "hikma"}: what the folder says about itself. Layout 0 when it says nothing."""
    v = store.read_json(folder / MARK, {})
    layout = v.get("layout") if isinstance(v, dict) else None
    return {"layout": layout if isinstance(layout, int) else 0, "hikma": v.get("hikma") if isinstance(v, dict) else None}


def _files(folder: Path) -> list[Path]:
    """What a step may change: every JSON file, not the pictures, logs and copies of earlier times."""
    left_out = ("backups", "thumbs", "before-layout-")
    return [p for p in folder.rglob("*.json") if not p.relative_to(folder).parts[0].startswith(left_out)]


def _copy(files: list[Path], a: Path, b: Path) -> None:
    for p in files:
        to = b / p.relative_to(a)
        to.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copy2(p, to)


def upgrade(folder: Path) -> str:
    """Bring the folder to this version's layout. Returns what was done, or nothing."""
    have = found(folder)
    n = have["layout"]
    if n > LAYOUT:
        log.warning("layout", f"the data was written by Hikma {have['hikma']}, which is newer than this one; left as it is")
        return ""
    if n == LAYOUT and have["hikma"] == __version__:
        return ""
    steps = [i for i in range(n + 1, LAYOUT + 1) if i in STEPS]
    kept = folder / f"before-layout-{n}"
    if steps:
        files = _files(folder)
        _copy(files, folder, kept)
        try:
            for i in steps:
                STEPS[i](folder)
        except Exception as e:
            for p in set(_files(folder)) - set(files):  # written by the step that failed
                p.unlink(missing_ok=True)
            _copy([kept / p.relative_to(folder) for p in files], kept, folder)
            raise HikmaError(f"the data could not be brought to layout {LAYOUT}, and is as it was: {e}") from e
    store.write_json(folder / MARK, {"layout": LAYOUT, "hikma": __version__}, backup=False)
    said = f"data brought from layout {n} to {LAYOUT}" + (f"; the files before are in {kept.name}" if steps else "") if n < LAYOUT else ""
    if said:
        log.info("layout", said)
    return said
