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


def strip(s: dict, now: float | None = None) -> list[dict]:
    """What runs, in one line each, for the strip on every page: {"kind", "id", "label", "pct", "left", "ask", "page"}.
    `left` in seconds: from the steps still to do, else from how long such a job took before."""
    now = time.time() if now is None else now
    c, out = s.get("comfy") or {}, []
    tools = (s.get("tools") or {}).get("running", [])
    if c.get("running") and c.get("job_id") and not any(t.get("gpu") for t in tools):  # a tool's own jobs are the tool's
        run = next((j for j in (s.get("comfy_jobs") or {}).get("jobs") or [] if j["state"] == "running"), None) or {}
        p = c.get("progress") or {}
        usual = ledger.usual("comfy", run.get("sig") or "")
        left = _left(usual, c.get("elapsed") or 0)
        label = studio._nice_name(run, "ComfyUI job") if run.get("models") or run.get("output") else (c.get("model") or "ComfyUI job")
        pct = int(100 * p["step"] / p["total"]) if p.get("total") else None
        out.append({"kind": "comfy", "id": c["job_id"], "label": label, "icon": run.get("kind") or "image", "pct": pct, "page": "now"})
        out[-1]["left"] = p.get("eta") if left is None else left
    for r in tools:
        left = _left(ledger.usual("tool", r.get("tool") or ""), now - (r.get("started") or now))
        out.append({"kind": "tool", "id": r["id"], "label": r.get("label"), "icon": r.get("icon"), "pct": r.get("progress"), "left": left})
        out[-1] |= {"ask": r.get("ask"), "page": "tools" if r.get("ask") else "now"}
    for t in s.get("tasks") or []:
        if t.get("status") == "running":
            out.append(
                {
                    "kind": t.get("kind"),
                    "id": t["id"],
                    "label": t.get("title"),
                    "icon": "download" if t.get("kind") == "download" else "refresh-cw",
                }
            )
            out[-1] |= {
                "pct": t.get("progress"),
                "left": t.get("eta"),
                "page": "models" if t.get("kind") in ("download", "models") else "system",
            }
    out += [
        {"kind": "other", "id": n, "label": n, "icon": "cpu", "pct": None, "left": None, "page": "processes"}
        for n in s.get("gpu_others") or []
    ]
    return out


GET = {"/api/now": lambda p: view()}
