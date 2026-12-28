"""The combined status, alerts, and the background sampler that records history and notices changes."""

import collections
import json
import threading
import time

from . import (
    admin,
    booking,
    comfy,
    events,
    gpuuse,
    health,
    jobmem,
    ledger,
    llm,
    log,
    modes,
    notify,
    preview,
    recovery,
    services,
    settings,
    store,
    studio,
    system,
    tailscale,
    tools,
    ups,
)
from .config import COMFY, DATA, SERVICES
from .util import BAD_DATA, http, read


def alerts(s) -> list:
    a = []
    r = settings.alert_rules()
    g = s["machine"].get("gpu") or {}
    if g.get("mem_total") and g["mem_used"] / g["mem_total"] > r["gpu_mem"] / 100:
        a.append(
            {
                "level": "bad",
                "key": "gpu-mem",
                "text": f"GPU memory is {g['mem_used'] / g['mem_total']:.0%} full. Something may crash if more is loaded.",
            }
        )
    live = [m["id"] for m in (s["models"] or []) if m["status"] in ("loaded", "loading")]
    if s["comfy"].get("running") and live and g.get("mem_total") and g["mem_used"] / g["mem_total"] > 0.75:
        a.append(
            {
                "level": "warn",
                "key": "job-and-chat",
                "text": f"A ComfyUI job is running while chat model {llm.model_label(live[0])} is loaded. "
                "If memory runs short, one of them can crash. Unloading the chat model frees its memory.",
                "action": "video",
            }
        )
    for v in s["services"]:
        if v["active"] == "failed":
            a.append(
                {
                    "level": "bad",
                    "key": "failed-" + v["name"],
                    "text": f"{v['label']} has failed. Check its logs, then restart it.",
                    "service": v["name"],
                }
            )
        elif v["active"] == "active" and v.get("healthy") is False and v.get("since") and time.time() - v["since"] > 180:
            a.append(
                {"level": "warn", "key": "stuck-" + v["name"], "text": f"{v['label']} is running but not responding.", "service": v["name"]}
            )
    if g.get("temp") and g["temp"] >= r["gpu_temp"]:
        a.append({"level": "warn", "key": "gpu-hot", "text": f"GPU is hot: {g['temp']:.0f}°C."})
    ct = s["machine"]["cpu"].get("temp")
    if ct and ct >= r["cpu_temp"]:
        a.append({"level": "warn", "key": "cpu-hot", "text": f"CPU is hot: {ct:.0f}°C."})
    ram = s["machine"]["ram"]
    if ram["total"] and (ram["total"] - ram["used"]) / 2**30 < r["ram_free_gib"]:
        a.append(
            {
                "level": "bad",
                "key": "ram-low",
                "text": f"Only {(ram['total'] - ram['used']) / 2**30:.1f} GiB of memory is free. "
                "The computer can freeze if it runs out; unload a model or free ComfyUI memory.",
            }
        )
    d = s["machine"]["disk"]
    if d["total"] and d["used"] / d["total"] > r["disk"] / 100:
        a.append({"level": "warn", "key": "disk", "text": f"Disk is {d['used'] / d['total']:.0%} full."})
    u = s.get("ups")
    if u and u["status"] != "online":
        minutes = settings.ups_minutes()
        a.append(
            {
                "level": "bad",
                "key": "ups-battery",
                "text": f"The power is out. Running on the UPS battery: {ups.left(u)}."
                + (f" The computer shuts down when {minutes} min are left." if minutes else ""),
            }
        )
    return a


def status(full=True) -> dict:
    svcs = [services.service_status(n) for n in SERVICES]
    s = {
        "host": tailscale.tailscale_info().get("dns"),
        "time": time.time(),
        "machine": system.machine(),
        "services": svcs,
        "models": llm.models(),
        "comfy": comfy.comfy(),
        "ups": ups.current(),
    }
    if full:
        comfy_pid = next((v.get("pid") for v in svcs if v["name"] == "comfyui"), None)
        g = s["machine"].get("gpu") or {}
        own = {v["label"]: v.get("pid") if v["active"] == "active" else None for v in svcs if v.get("custom") and v["kind"] != "system"}
        s["gpu_breakdown"] = system.gpu_breakdown(g.get("mem_used", 0), comfy_pid, own)
        s["shares"] = tailscale.shares()
        s["ssh"] = tailscale.ssh_state()
        s["devices"] = tailscale.devices()
        s["outputs"] = comfy.outputs()
        s["storage"] = system._storage["items"]
        s["events"] = events.events(40)
        s["alerts"] = alerts(s)
        s["notify"] = notify.notify_status()
        s["mode"] = modes.current_mode(s)
        s["chat_jobs"] = llm.chat_jobs(s["models"])
        s["chat_recent"] = llm.recent_chat()
        s["comfy_jobs"] = comfy.comfy_jobs()
        s["settings"] = {
            **settings.settings(),
            "default_model": settings.default_model(),
            "recovery": settings.recovery(),
            "ups_minutes": settings.ups_minutes(),
        }
        s["interrupted"] = recovery.pending()
        s["gpu_others"] = gpuuse.busy()
        from . import blackbox  # imported here: the black box imports this module

        s["power_risk"] = None if s["ups"] else blackbox.risk_now()  # a UPS rides through a cut
        s["tasks"] = admin.tasks_public()
        s["tools"] = tools.summary()
        s["gpu"] = booking.view(s)
        from . import now

        s["running"] = now.strip(s)
    return s


HISTORY = collections.deque(maxlen=2160)  # 6 hours at 10 s


RECENT = DATA / "recent-actions.json"  # shared by the CLI and the dashboard, to avoid double-logging


def note_action(key) -> None:
    d = store.read_json(RECENT, {}, backup=False)
    now = time.time()
    d = {k: v for k, v in d.items() if now - v < 300}
    d[key] = now
    store.write_json(RECENT, d, backup=False)


def recently_acted(key, window=45) -> bool:
    try:
        return time.time() - json.loads(read(RECENT, "{}") or "{}").get(key, 0) < window
    except BAD_DATA:
        return False


def detect_changes(prev, cur) -> None:
    if not prev:
        return
    ps = {v["name"]: v for v in prev["services"]}
    for v in cur["services"]:
        before = ps.get(v["name"], {}).get("active")
        after = v["active"]
        if before == after or recently_acted(v["name"]):
            continue
        if after == "failed":
            events.log_event("alert", f"{v['label']} failed", "detected")
        elif after == "active" and before in ("inactive", "failed", "missing"):
            events.log_event("service", f"{v['label']} started", "detected")
        elif after == "inactive" and before == "active":
            events.log_event("service", f"{v['label']} stopped", "detected")
    pm = {m["id"]: m["status"] for m in (prev["models"] or [])}
    for m in cur["models"] or []:
        before, after = pm.get(m["id"]), m["status"]
        if before is None or before == after or recently_acted("model:" + m["id"]):
            continue
        lbl = llm.model_label(m["id"])
        text = {
            "loaded": f"Chat model {lbl} loaded" if before != "sleeping" else f"Chat model {lbl} woke up",
            "sleeping": f"Chat model {lbl} went to sleep (idle)",
            "unloaded": f"Chat model {lbl} unloaded",
        }.get(after)
        if text:
            events.log_event("model", text, "detected")
    pc, cc = prev["comfy"], cur["comfy"]
    if pc.get("job_id") and pc.get("job_id") != cc.get("job_id") and cc.get("up"):
        took = int(time.time() - comfy._job["start"]) if comfy._job["start"] and comfy._job["id"] == pc["job_id"] else None
        h = http(f"{COMFY}/history/{pc['job_id']}", timeout=5)
        st = ((h or {}).get(pc["job_id"], {}).get("status", {}) or {}) if isinstance(h, dict) else {}
        state = st.get("status_str")
        stamps = {m[0]: m[1].get("timestamp") for m in st.get("messages", []) if isinstance(m, list) and len(m) > 1}
        if stamps.get("execution_start"):  # ComfyUI's own timing beats ours (we may have started mid-job)
            end = stamps.get("execution_success") or stamps.get("execution_error") or stamps.get("execution_interrupted")
            if end:
                took = int((end - stamps["execution_start"]) / 1000)
        newest = comfy.outputs(1)
        dur = (f" in {took // 60} min {took % 60} s" if took >= 60 else f" in {took} s") if took else ""
        studio.job_finished(pc["job_id"], "error" if state == "error" else "success", took, step_of=tools.quiet())
        if state == "error":
            events.log_event("job_failed", f"ComfyUI job failed{dur}", "detected", {"took": took})
        else:
            events.log_event(
                "job_done",
                f"ComfyUI job finished{dur}" + (f": {newest[0]['name']}" if newest and newest[0]["mtime"] > time.time() - 120 else ""),
                "detected",
                {"took": took, "quiet": tools.quiet()},  # a step of a running tool: the tool itself reports once
            )
        comfy._job.update(id=None, start=None, model=None)
    if cc.get("job_id") and cc.get("job_id") != pc.get("job_id"):
        comfy._job.update(id=cc["job_id"], start=time.time(), model=cc.get("model"))
        events.log_event("job", "ComfyUI job started" + (f" ({cc['model']})" if cc.get("model") else ""), "detected")


HISTORY_FILE = DATA / "history.json"


def load_history() -> None:
    try:
        cutoff = time.time() - 21600
        HISTORY.extend(r for r in store.read_json(HISTORY_FILE, []) if r[0] > cutoff)
    except BAD_DATA:
        pass


def save_history() -> None:
    try:
        store.write_json(HISTORY_FILE, list(HISTORY), indent=None)
    except OSError as e:
        log.warning("history", "the chart history could not be saved", e)


_alerted = {}  # alert key -> when it was last logged (and pushed)
_since = {}  # alert key -> when it started, for ALERT_HOLD
ALERT_HOLD = 30  # seconds an alert must last before it is logged and pushed  # alert key -> last time it was active


LATEST = None  # the sampler's newest snapshot, for the black box


def follow(cur) -> None:
    """Tell the ledger what runs now, so that it can add up the time, memory and energy of each job."""
    running = {}
    job = cur["comfy"].get("job_id")
    preview.note(job)
    held = jobmem._run["now"] if job else 0
    if job:
        running["comfy:" + job] = {"held": held, "step": (cur["comfy"].get("progress") or {}).get("step")}
    for r in tools.summary()["running"]:
        running["tool:" + r["id"]] = {"held": held}
    m = cur["machine"]
    ledger.tick(running, (m.get("gpu") or {}).get("power"), m["ram"]["total"] - m["ram"]["used"] if m["ram"]["total"] else None)


def note_others(cur) -> None:
    """Is a program that Hikma did not start working on the GPU? Asked only when something is, and it is nothing of ours."""
    load = (cur["machine"].get("gpu") or {}).get("busy")
    if (load or 0) < gpuuse.BUSY or cur["comfy"].get("running") or any(r["gpu"] for r in tools.summary()["running"]):
        return
    gpuuse.note(load, not llm.chat_jobs(cur["models"]))


def sampler() -> None:
    global LATEST
    prev = None
    tick = 0
    load_history()
    while True:
        try:
            cur = LATEST = status(full=False)
            if prev is None and cur["comfy"].get("job_id"):
                comfy._job.update(id=cur["comfy"]["job_id"], start=time.time())
            detect_changes(prev, cur)
            health.record(cur)
            studio.tick(cur)
            studio.run_held()
            jobmem.tick(cur["comfy"].get("job_id"), next((v.get("pid") for v in cur["services"] if v["name"] == "comfyui"), None))
            follow(cur)
            note_others(cur)
            tools.pump(bool(cur["comfy"].get("running") or cur["comfy"].get("pending") or gpuuse.busy()))
            seen_now = set()
            for al in alerts(cur):
                key = al.get("key")
                if not key:
                    continue
                seen_now.add(key)
                first = _since.setdefault(key, time.time())
                held = time.time() - first >= ALERT_HOLD or (al["level"] == "bad" and key.startswith(("failed-", "ram-low", "ups-")))
                if held and not key.startswith("failed-") and time.time() - _alerted.get(key, 0) > 1800:
                    events.log_event("alert", al["text"], "detected", {"key": key})
                    _alerted[key] = time.time()
            for key in [k for k in _since if k not in seen_now]:
                del _since[key]
            prev = cur
            if tick % 2 == 0:
                m = cur["machine"]
                g = m.get("gpu") or {}
                HISTORY.append(
                    [
                        int(time.time()),
                        round(g.get("mem_used", 0) / 2**30, 2),
                        g.get("busy"),
                        g.get("temp"),
                        g.get("power"),
                        round(m["ram"]["used"] / 2**30, 2),
                        m["cpu"]["temp"],
                    ]
                )
            if tick % 12 == 0:
                save_history()
                health.save()
            if time.time() - system._storage["t"] > 1800:
                threading.Thread(target=system.refresh_storage, daemon=True).start()
                system._storage["t"] = time.time()
        except Exception as e:  # noqa: BLE001 - the sampler goes on
            log.error("sampler", "a reading failed", e)
        tick += 1
        time.sleep(5)


_status_lock = threading.Lock()


_status_cache = {"t": 0, "v": None}


def cached_status() -> dict:
    with _status_lock:
        if time.time() - _status_cache["t"] > 2:
            _status_cache["v"] = status()
            _status_cache["t"] = time.time()
        return _status_cache["v"]


def with_gaps(rows, interval=10) -> list:
    """Insert an empty row wherever samples stop for more than three intervals (computer or dashboard off)."""
    out = []
    for r in rows:
        if out and r[0] - out[-1][0] > 3 * interval:
            out.append([out[-1][0] + interval] + [None] * (len(r) - 1))
        out.append(r)
    return out


def history(rng) -> list:
    """Samples from the last `rng` seconds, averaged into at most 360 points."""
    try:
        rng = max(300, min(int(rng), 21600))
    except ValueError:
        rng = 3600
    rows = with_gaps([r for r in list(HISTORY) if r[0] >= time.time() - rng])
    step = max(1, -(-len(rows) // 360))
    if step == 1:
        return rows
    out = []
    for i in range(0, len(rows), step):
        chunk = rows[i : i + step]
        avg = [chunk[-1][0]]
        for col in range(1, len(chunk[0])):
            vals = [r[col] for r in chunk if r[col] is not None]
            avg.append(round(sum(vals) / len(vals), 2) if vals else None)
        out.append(avg)
    return out
