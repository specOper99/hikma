"""How much memory image and video jobs need, learned from past runs.

GPU memory is ordinary system memory on these machines, so a job that needs more than is free does not
fail: it freezes the computer or gets a program killed. While a ComfyUI job runs, the sampler notes the
most memory ComfyUI held. That peak is kept per workflow (the same nodes, models and output name), and
`fit` compares it with what is free now before another job of that workflow is queued."""

import json
import threading
import time
from pathlib import Path

from . import system
from .config import DATA
from .util import read

FILE = DATA / "jobmem.json"
KEEP = 5  # runs remembered per workflow
RESERVE = 12 * 2**30  # the same margin the chat model check leaves for the desktop and spikes
_lock = threading.Lock()
_run = {"job": None, "peak": 0, "now": 0}
_mem = {"data": None}


def footprint(pid: int | None) -> int:
    """Bytes ComfyUI holds now: its GPU memory plus its ordinary memory (it keeps models in both)."""
    if not pid:
        return 0
    pids = {str(pid)}
    for child in Path(f"/proc/{pid}/task").glob("*/children"):
        pids.update((read(child, "") or "").split())
    total = 0
    for p in pids:
        clients = {}
        try:
            for fd in Path(f"/proc/{p}/fdinfo").iterdir():
                txt = fd.read_text()
                if "drm-client-id" in txt:
                    cid, gtt = fdinfo_gtt(txt)
                    if cid and gtt:
                        clients[cid] = gtt  # one client can be open on several descriptors
        except OSError:
            continue
        total += sum(clients.values()) + rss(read(f"/proc/{p}/status", "") or "")
    return total


def fdinfo_gtt(txt: str) -> tuple[str | None, int]:
    cid, gtt = None, 0
    for line in txt.splitlines():
        if line.startswith("drm-client-id:"):
            cid = line.split()[1]
        elif line.startswith("drm-total-gtt:"):
            val, unit = line.split()[1:3]
            gtt = int(val) * {"KiB": 1024, "MiB": 2**20, "GiB": 2**30}.get(unit, 1)
    return cid, gtt


def rss(status_text: str) -> int:
    for line in status_text.splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) * 1024
    return 0


def _data() -> dict:
    if _mem["data"] is None:
        try:
            _mem["data"] = json.loads(FILE.read_text())
        except (OSError, ValueError):
            _mem["data"] = {}
    return _mem["data"]


def _save() -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(_data(), separators=(",", ":")))
    tmp.replace(FILE)


def tick(job_id: str | None, pid: int | None, measure=footprint) -> None:
    """Sampler hook, every few seconds: follow the peak of the job that is running."""
    if not job_id:
        _run.update(job=None, peak=0, now=0)
        return
    if _run["job"] != job_id:
        _run.update(job=job_id, peak=0)
    _run["now"] = measure(pid)
    _run["peak"] = max(_run["peak"], _run["now"])


def finished(job_id: str, signature: str | None, ok: bool, took: int | None) -> None:
    """A job ended: keep its peak under its workflow. Failed or very short runs teach nothing."""
    peak = _run["peak"] if _run["job"] == job_id else 0
    _run.update(job=None, peak=0, now=0)
    if not (ok and signature and peak > 2**30):
        return
    with _lock:
        runs = _data().setdefault(signature, [])
        runs.append({"peak": peak, "t": int(time.time()), "took": took})
        del runs[:-KEEP]
        _save()


def need(signature: str | None) -> dict | None:
    """The largest peak among the remembered runs of a workflow, or None if it never ran here.

    A workflow that has not run under this output name takes the largest peak of the same nodes and models under
    any name (`like`): a tool names every job's output differently, and its tenth film needs what its first did."""
    runs = _data().get(signature or "")
    if runs:
        return {"peak": max(r["peak"] for r in runs), "runs": len(runs)}
    family = (signature or "").rpartition("|")[0]
    if not family.strip("|"):
        return None
    like = [r for sig, rs in _data().items() if sig.rpartition("|")[0] == family for r in rs]
    return {"peak": max(r["peak"] for r in like), "runs": len(like), "like": True} if like else None


def peaks() -> dict[str, int]:
    """The largest remembered peak of every workflow, by signature."""
    return {sig: max(r["peak"] for r in runs) for sig, runs in _data().items() if runs}


def room(peak: int, pid: int | None, available: int | None = None, held: int | None = None) -> dict:
    """What would be left if ComfyUI grew to `peak` now. It often still holds the models of its last job, so
    only what it would have to add counts against the free memory."""
    available = system.meminfo().get("MemAvailable", 0) if available is None else available
    held = footprint(pid) if held is None else held
    extra = max(0, peak - held)
    return {
        "fits": available - extra >= RESERVE,
        "peak": peak,
        "available": available,
        "held": held,
        "extra": extra,
        "left": available - extra,
    }


def fit(signature: str | None, pid: int | None, available: int | None = None, held: int | None = None) -> dict:
    """Would another job of this workflow fit now? ComfyUI often still holds the models from the last
    job, so only what it would have to add counts against the free memory."""
    n = need(signature)
    if not n:
        available = system.meminfo().get("MemAvailable", 0) if available is None else available
        return {"known": False, "fits": True, "available": available, "held": footprint(pid) if held is None else held}
    return {"known": True, "runs": n["runs"], "like": bool(n.get("like")), **room(n["peak"], pid, available, held)}
