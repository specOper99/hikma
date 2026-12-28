"""Prometheus text format at /metrics, so Prometheus, Grafana or Home Assistant can watch the server.

Only plain numbers already shown on the dashboard; same access rules as every other page.
"""

from __future__ import annotations


def _esc(v: str) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def render(s: dict) -> str:
    lines: list[str] = []

    def metric(name, help_, typ, samples) -> None:
        lines.append(f"# HELP hikma_{name} {help_}")
        lines.append(f"# TYPE hikma_{name} {typ}")
        for labels, value in samples:
            if value is None:
                continue
            lab = "{" + ",".join(f'{k}="{_esc(v)}"' for k, v in labels.items()) + "}" if labels else ""
            v = float(value)
            lines.append(f"hikma_{name}{lab} {int(v) if v.is_integer() else round(v, 3)}")

    m = s.get("machine", {})
    g = m.get("gpu") or {}
    metric("gpu_memory_used_bytes", "GPU memory in use (GTT, shared with the system)", "gauge", [({}, g.get("mem_used"))])
    metric("gpu_memory_total_bytes", "GPU memory the kernel allows (TTM limit)", "gauge", [({}, g.get("mem_total"))])
    metric("gpu_busy_percent", "GPU busy", "gauge", [({}, g.get("busy"))])
    metric("gpu_temperature_celsius", "GPU edge temperature", "gauge", [({}, g.get("temp"))])
    metric("soc_power_watts", "Whole-chip (CPU + GPU) power reported by amdgpu", "gauge", [({}, g.get("power"))])
    metric("cpu_temperature_celsius", "CPU temperature (Tctl)", "gauge", [({}, (m.get("cpu") or {}).get("temp"))])
    metric("memory_used_bytes", "System memory in use", "gauge", [({}, (m.get("ram") or {}).get("used"))])
    metric("memory_total_bytes", "System memory", "gauge", [({}, (m.get("ram") or {}).get("total"))])
    metric("disk_used_bytes", "Root disk in use", "gauge", [({}, (m.get("disk") or {}).get("used"))])
    metric("disk_total_bytes", "Root disk size", "gauge", [({}, (m.get("disk") or {}).get("total"))])
    metric("uptime_seconds", "Time since the computer started", "gauge", [({}, m.get("uptime"))])
    metric(
        "service_up",
        "1 when the service is running",
        "gauge",
        [({"service": v["name"]}, 1 if v.get("active") == "active" else 0) for v in s.get("services", [])],
    )
    metric(
        "service_healthy",
        "1 when the running service answers its health check",
        "gauge",
        [({"service": v["name"]}, 1 if v.get("healthy") else 0) for v in s.get("services", []) if "healthy" in v],
    )
    metric(
        "model_loaded",
        "1 for the loaded chat model (sleeping counts as loaded)",
        "gauge",
        [
            ({"model": x["id"], "name": x.get("name") or x["id"]}, 1 if x["status"] in ("loaded", "sleeping") else 0)
            for x in (s.get("models") or [])
        ],
    )
    metric("chat_requests_active", "Chat requests being answered now", "gauge", [({}, len(s.get("chat_jobs") or []))])
    c = s.get("comfy") or {}
    metric("comfyui_running", "1 while a ComfyUI job runs", "gauge", [({}, 1 if c.get("running") else 0)])
    metric("comfyui_queue_pending", "ComfyUI jobs waiting", "gauge", [({}, c.get("pending") or 0)])
    metric("alerts_active", "Problems the dashboard shows right now", "gauge", [({}, len(s.get("alerts") or []))])
    return "\n".join(lines) + "\n"
