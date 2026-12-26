"""Why is it slow? One line for each thing that is holding the work back right now.

Every reading is one the kernel keeps anyway (how long programs waited for memory, the processor or the disk in
the last ten seconds; temperatures; the power profile), or one Hikma already has (what is running, and how long
the same job's steps took before). Looking costs nothing that a job would notice."""

from __future__ import annotations

from .util import read

MEMORY_WAIT = 5.0  # percent of the last 10 s in which some program waited for memory
CPU_WAIT = 30.0
DISK_WAIT = 15.0
HOT = 95.0  # °C: these chips slow themselves down to stay under about 100
SLOWER = 1.4  # a step this many times longer than in past runs is "slower than usual"


def pressure(kind: str) -> dict:
    """The kernel's own measure (PSI): the share of the last ten seconds that programs spent waiting for `kind`.
    `some`: at least one program waited; `full`: all of them did. Empty where the kernel does not keep it."""
    out = {}
    for line in (read(f"/proc/pressure/{kind}", "") or "").splitlines():
        parts = line.split()
        try:
            out[parts[0]] = float(next(p.split("=")[1] for p in parts[1:] if p.startswith("avg10=")))
        except (StopIteration, IndexError, ValueError):
            pass
    return out


def reasons(s: dict, step: dict | None = None, press=None) -> list[dict]:
    """`s` is a status. `step`: {"now": seconds a step of the running job takes, "usual": what it took before}.
    `press` reads the kernel's waiting figures; it is looked up at each call, so a test can put its own in."""
    press = press or pressure
    out = []
    add = lambda key, text: out.append({"key": key, "text": text})
    m = s.get("machine") or {}
    comfy, chats = s.get("comfy") or {}, s.get("chat_jobs") or []
    working = bool(comfy.get("running") or chats or (s.get("tools") or {}).get("running"))
    if step and step.get("now") and step.get("usual") and step["now"] >= SLOWER * step["usual"]:
        add("steps", f"Each step of this job takes {step['now']:.0f} s. In its last runs a step took {step['usual']:.0f} s.")
    for j in chats:
        usual = next((x.get("speed") for x in s.get("models") or [] if x["id"] == j.get("model")), None)
        if j.get("speed") and usual and j["speed"] * SLOWER < usual and j.get("decoded", 0) > 40:
            add("chat-speed", f"{j.get('name') or j['model']} is writing {j['speed']:.0f} tokens a second. It usually writes {usual:.0f}.")
    if comfy.get("running") and chats:
        add("both", "A chat request and a ComfyUI job are running at once. They share the GPU, so both are slower.")
    mem = press("memory")
    ram = m.get("ram") or {}
    if mem.get("some", 0) >= MEMORY_WAIT:
        free = f" Only {(ram['total'] - ram['used']) / 2**30:.0f} GiB is free." if ram.get("total") else ""
        waited = f"Memory is short: programs waited for it {mem['some']:.0f}% of the last ten seconds."
        add("memory", f"{waited}{free} Unload a model or free ComfyUI's memory.")
    hot = [
        (what, t)
        for what, t in (("GPU", (m.get("gpu") or {}).get("temp")), ("processor", (m.get("cpu") or {}).get("temp")))
        if t and t >= HOT
    ]
    if hot:
        what, t = max(hot, key=lambda x: x[1])
        add("heat", f"The {what} is at {t:.0f}°C and slows itself down to cool. Check the fans and the air around the computer.")
    profile = m.get("power_profile")
    if working and profile and profile != "performance":
        add("profile", f"The power profile is {profile}. The performance profile is faster.")
    if working and press("cpu").get("some", 0) >= CPU_WAIT:
        add("cpu", "Other programs are keeping the processor busy. The Processes page shows which.")
    if working and press("io").get("full", 0) >= DISK_WAIT:
        add("disk", "The disk is busy: a model is being read, or a download is being written.")
    u = s.get("ups")
    if u and u.get("status") != "online":
        add("battery", "The computer is running on the UPS battery.")
    return out
