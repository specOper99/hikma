"""Everything that is running, in one answer: chat requests, the ComfyUI job, tools, downloads, what waits, who
has the GPU, what each has cost so far, when it should end, and what slows it down.

Built from the status Hikma already keeps and the ledger of past runs: asking for it starts nothing."""

from __future__ import annotations

import time

from . import booking, jobmem, ledger, preview, settings, slow, status, studio


def _left(usual: dict | None, elapsed: float) -> int | None:
    """Seconds this should still take, from what its past runs took."""
    return max(0, int(usual["took"] - elapsed)) if usual else None


def view(s: dict | None = None, now: float | None = None) -> dict:
    s = status.cached_status() if s is None else s
    now = time.time() if now is None else now
    c = s.get("comfy") or {}
    jobs = (s.get("comfy_jobs") or {}).get("jobs") or []
    run = next((j for j in jobs if j["state"] == "running"), None)
    job, step = None, None
    if c.get("running") and c.get("job_id"):
        live = ledger.live("comfy:" + c["job_id"]) or {}
        d = run or {}
        label = studio._nice_name(d, "ComfyUI job") if d.get("models") or d.get("output") else (c.get("model") or "ComfyUI job")
        usual = ledger.usual("comfy", d.get("sig") or "")
        elapsed = c.get("elapsed") or (now - live["since"] if live.get("since") else 0)
        step = {"now": live.get("step_s"), "usual": (usual or {}).get("step_s")}
        job = {
            "id": c["job_id"],
            "label": label,
            "kind": d.get("kind", "image"),
            "progress": c.get("progress"),
            "elapsed": int(elapsed),
            "quiet": c.get("quiet"),
            "held": jobmem._run["now"] or None,
            "peak": live.get("peak") or None,
            "wh": live.get("wh"),
            "step_s": live.get("step_s"),
            "usual": usual,
            "left": _left(usual, elapsed),
            "of_tool": any(t.get("gpu") for t in (s.get("tools") or {}).get("running", [])),
        }
    tools = []
    for r in (s.get("tools") or {}).get("running", []):
        live = ledger.live("tool:" + r["id"]) or {}
        usual = ledger.usual("tool", r.get("tool") or "")
        tools.append(
            {
                **r,
                "wh": live.get("wh"),
                "free_low": live.get("free_low"),
                "usual": usual,
                "left": _left(usual, now - (r.get("started") or now)),
            }
        )
    m = s.get("machine") or {}
    ram = m.get("ram") or {}
    waiting = [{"kind": "comfy", "id": j["id"], "label": studio._nice_name(j, "ComfyUI job")} for j in jobs if j["state"] == "queued"]
    waiting += [{"kind": "tool", **q} for q in (s.get("tools") or {}).get("queued", [])]
    waiting += [{"kind": "held", "id": h["id"], "label": h["title"], "due": h["due"]} for h in studio.held_view()]
    return {
        "t": now,
        "gpu": booking.view(s),  # read now: the status is up to five seconds old, a booking made a moment ago is not
        "memory": {"total": ram.get("total"), "used": ram.get("used"), "owners": s.get("gpu_breakdown")},
        "watts": (m.get("gpu") or {}).get("power"),
        "chat": s.get("chat_jobs") or [],
        "job": job,
        "tools": tools,
        "tasks": [t for t in s.get("tasks") or [] if t.get("status") == "running"],
        "waiting": waiting,
        "slow": slow.reasons(s, step),
        "recent": ledger.view({"n": 12})["rows"],
        "price": settings.settings().get("energy_price"),
        "preview": preview.view(image=False),
    }


GET = {"/api/now": lambda p: view()}
