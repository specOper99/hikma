"""After a sudden stop: put the machine back the way it was.

ComfyUI keeps its queue only in memory, and nothing remembers which chat model was loaded. So while the dashboard
runs, both are saved to disk whenever they change. After a start that follows a sudden stop (or a shutdown on UPS
battery), the same chat model is loaded again and the jobs that were cut off are offered for another run.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import datetime

from . import blackbox, comfy, events, llm, settings, ups
from .config import COMFY, DATA, LIVE_MODEL
from .util import HikmaError, http, read

CHECK = 5  # seconds between looks at the queue
RESTORE_WINDOW = 900  # restore only in the first minutes after a start: later, someone may be using the machine
KEEP_TRIED = 200


def _file(name: str):
    return blackbox.folder() / name


def _load(name: str, default=None):
    try:
        return json.loads(_file(name).read_text())
    except (OSError, ValueError):
        return default


def _save(name: str, data) -> None:
    path = _file(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())  # the next thing to happen may be a power cut
    os.chmod(tmp, 0o600)  # job graphs hold prompts
    tmp.replace(path)


# ---------- remembering ----------


def snapshot(latest: dict | None, queue: dict | None, last: dict | None = None) -> dict:
    """What to bring back: the chat model in use and every job that has not finished.

    A server that is not answering says nothing about what it was doing, so its part is kept from `last`.
    """
    latest, last = latest or {}, last or {"model": None, "jobs": []}
    models = latest.get("models")
    model = last["model"] if models is None else next((m["id"] for m in models if m["status"] in LIVE_MODEL), None)
    if not (latest.get("comfy") or {}).get("up") or queue is None:
        jobs = last["jobs"]
    else:
        jobs = [
            {"id": it[1], "state": state, "graph": it[2]}
            for key, state in (("queue_running", "running"), ("queue_pending", "queued"))
            for it in sorted(queue.get(key, []), key=lambda x: x[0])
            if len(it) > 2
        ]
    return {"model": model, "jobs": jobs}


def _watch(boot: str) -> None:
    from . import status  # imported here: status imports half the package

    key, last = None, None
    while True:
        try:
            latest = status.LATEST
            if latest and not ups.shutting_down():
                c = latest.get("comfy") or {}
                queue = {}
                if c.get("running") or c.get("pending"):
                    q = http(COMFY + "/queue", timeout=3)
                    queue = q if isinstance(q, dict) else None
                last = snapshot(latest, queue, last)
                now = (last["model"], tuple((j["id"], j["state"]) for j in last["jobs"]))
                if now != key:
                    _save("state.json", {"boot": boot, "t": round(time.time()), **last})
                    key = now
        except Exception as e:  # never stop remembering because of one bad answer
            print(f"recovery: {e}", flush=True)
        time.sleep(CHECK)


def start() -> None:
    boot = blackbox.boot_id()
    state = _load("state.json")
    if state and state.get("boot") != boot:  # written by the run before this one: keep it out of the watcher's way
        _file("state.json").replace(_file("previous.json"))
    threading.Thread(target=_watch, args=(boot,), daemon=True).start()


# ---------- restoring ----------


def plan(before: dict, live_now: str | None, known: set[str]) -> dict:
    """What to do so the chat model matches what was loaded before the stop."""
    want = before.get("model")
    if want and want != live_now and want in known:
        return {"load": want}
    if not want and live_now and before.get("jobs"):
        return {"unload": live_now}  # it was making images or video: the model loaded at startup is in the way
    return {}


def _settled_models(tries: int = 120, pause: float = 3) -> list | None:
    """The chat server's models once it answers and none is still loading (it refuses a second load until then).
    The server loads its startup model by itself, which takes a minute or two for a large one."""
    ms = None
    for _ in range(tries):
        ms = llm.models()
        if ms is not None and not any(m["status"] == "loading" for m in ms):
            break
        time.sleep(pause)
    return ms


def _restore_model(before: dict) -> list[str]:
    ms = _settled_models()
    if ms is None:
        return []
    live = next((m["id"] for m in ms if m["status"] in LIVE_MODEL), None)
    todo = plan(before, live, {m["id"] for m in ms})
    try:
        if "load" in todo:
            llm.model_action(todo["load"], "load", "recovery")
            return [f"Loaded {llm.model_label(todo['load'])} again."]
        if "unload" in todo:
            llm.model_action(todo["unload"], "unload", "recovery")
            return [f"Unloaded {llm.model_label(todo['unload'])}, as it was before."]
    except HikmaError as e:
        what = f"load {llm.model_label(todo['load'])} again" if "load" in todo else f"unload {llm.model_label(todo['unload'])}"
        return [f"Could not {what}: {e}."]
    return []


def fingerprint(graph: dict) -> str:
    return hashlib.sha256(json.dumps(graph, sort_keys=True).encode()).hexdigest()[:16]


_pending: dict = {"mtime": None, "v": None}


def pending() -> dict | None:
    """Jobs cut off by the last stop that were not run again or dismissed, described without their graphs."""
    try:
        mtime = _file("interrupted.json").stat().st_mtime
    except OSError:
        return None
    if _pending["mtime"] != mtime:
        d = _load("interrupted.json") or {}
        jobs = [{"id": j["id"], "state": j["state"], **comfy.describe_graph(j["graph"])} for j in d.get("jobs") or []]
        _pending.update(mtime=mtime, v={"t": d.get("t"), "jobs": jobs} if jobs else None)
    return _pending["v"]


def rerun(body: dict, source: str = "hikma") -> str:
    """Queue cut-off jobs again, with the same seeds: they never finished."""
    d = _load("interrupted.json") or {}
    jobs = d.get("jobs") or []
    if not jobs:
        raise HikmaError("no jobs are waiting to be run again")
    want = set(body.get("ids") or [j["id"] for j in jobs])
    left, done, error = [], 0, None
    for j in jobs:
        if j["id"] not in want or error:
            left.append(j)
            continue
        r = http(COMFY + "/prompt", {"prompt": j["graph"], "client_id": "hikma"}, timeout=10)
        if isinstance(r, dict) and r.get("prompt_id"):
            done += 1
        else:
            error = "ComfyUI is not running" if r is None else f"ComfyUI did not accept a job: {str(r)[:200]}"
            left.append(j)
    if left:
        _save("interrupted.json", {**d, "jobs": left})
    else:
        _file("interrupted.json").unlink(missing_ok=True)
    s = "" if done == 1 else "s"
    if done:
        events.log_event("action", f"Queued {done} cut-off job{s} again", source)
    if error:
        raise HikmaError(error)
    return f"Queued {done} job{s} again"


def dismiss(body: dict, source: str = "hikma") -> str:
    n = len((_load("interrupted.json") or {}).get("jobs") or [])
    _file("interrupted.json").unlink(missing_ok=True)
    if n:
        events.log_event("action", f"Dismissed {n} cut-off job{'' if n == 1 else 's'}", source)
    return "Dismissed"


def _auto_rerun(jobs: list[dict]) -> str:
    """Start cut-off jobs again without asking, but never the same job twice: it may be what stops the machine."""
    tried = _load("reruns.json", {})
    fresh = [j for j in jobs if not tried.get(fingerprint(j["graph"]))]
    if not fresh:
        return "The cut-off jobs were already started again once, so this time they wait for you on the Overview page."
    for _ in range(60):  # ComfyUI may still be starting
        if comfy.comfy().get("up"):
            break
        time.sleep(3)
    try:
        msg = rerun({"ids": [j["id"] for j in fresh]}, "recovery")
    except HikmaError as e:
        return f"Could not start the cut-off jobs again: {e}"
    for j in fresh:
        tried[fingerprint(j["graph"])] = round(time.time())
    _save("reruns.json", dict(list(tried.items())[-KEEP_TRIED:]))
    return msg + " automatically."


def after_stop(prev: dict, planned: bool = False) -> None:
    """Once per start that follows a sudden stop: restore, find out what happened, and tell the phone in one message."""
    before = _load("previous.json") or {}
    if before.get("boot") != prev["id"]:
        before = {}
    cfg, fresh = settings.recovery(), blackbox.uptime() < RESTORE_WINDOW
    notes = _restore_model(before) if cfg["restore"] and fresh and before else []
    jobs = before.get("jobs") or []
    if jobs:
        _save("interrupted.json", {"boot": prev["id"], "t": before.get("t"), "jobs": jobs})
    if not planned:
        blackbox.wait_for_network()
    rep = next((r for r in blackbox.crashes(fresh=True)["reports"] if r["id"] == prev["id"]), None)
    if jobs:
        n = len(jobs)
        if cfg["rerun"] and fresh and (planned or (rep and rep["verdict"]["cause"] in ("power", "cut"))):
            notes.append(_auto_rerun(jobs))
        else:
            notes.append(f"{n} job{' was' if n == 1 else 's were'} cut off: run {'it' if n == 1 else 'them'} again from the Overview page.")
    when = datetime.fromtimestamp(rep["ended"] if rep else prev["last"]).strftime("%H:%M on %b %d")
    if planned:
        text = f"Back on after the power cut. The computer shut itself down on UPS battery at {when}."
    else:
        text = f"The computer stopped without shutting down at {when}." + (f" {rep['verdict']['title']}." if rep else "")
    events.log_event("alert", " ".join([text, *[x for x in notes if x]]) + ("" if planned else " See the Hardware page."), "detected")


def check_last_stop(boots: list[dict]) -> None:
    """Called shortly after the dashboard starts, with the list of starts (newest first)."""
    prev = boots[1] if len(boots) > 1 else None
    if not prev:
        return
    planned = read(ups.MARKER) == prev["id"]
    if prev["clean"] is not False and not planned:
        return
    mark = DATA / "unclean-reported"
    if read(mark) == prev["id"]:
        return
    mark.write_text(prev["id"])
    after_stop(prev, planned)


ACTIONS = {"jobs-rerun": rerun, "jobs-dismiss": dismiss}
