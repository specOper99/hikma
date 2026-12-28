"""The llama.cpp chat server: model presets, loading with a memory check, live requests, recent requests."""

import os
import re
import struct
import time
import urllib.parse
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import booking, comfy, events, status, system
from .config import CHAT_UNIT, LIVE_MODEL, LLAMA, LLAMA_INI
from .shapes import ChatModel
from .util import BAD_FILE, HikmaError, http, read, run

_model_meta = {}


QUANT_RE = re.compile(r"[-_.]((?:I?Q\d(?:_[A-Z0-9]+)*)|MXFP4(?:_MOE)?|BF16|F16|F32)$", re.I)


def full_name(path) -> tuple:
    """'.../Qwen4-35B-A3B-Q8_0-00001-of-00003.gguf' -> ('Qwen4-35B-A3B', 'Q8_0')."""
    stem = re.sub(r"-\d{5}-of-\d{5}$", "", Path(path).name.removesuffix(".gguf"))
    m = QUANT_RE.search(stem)
    return (stem[: m.start()], m.group(1)) if m else (stem, None)


def model_label(model_id) -> str:
    """Full name with the short handle, for messages: 'Qwen4-35B-A3B (qwen4)'."""
    name = model_meta().get(model_id, {}).get("name")
    return f"{name} ({model_id})" if name and name.lower() != model_id.lower() else model_id


def model_meta() -> dict[str, dict]:
    """Size on disk and context length per model, from /etc/llama/llama.ini (computed once)."""
    if _model_meta:
        return _model_meta
    section = None
    for line in (read(LLAMA_INI, "") or "").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            if section != "*":
                _model_meta[section] = {}
        elif section and section != "*" and "=" in line and not line.startswith((";", "#")):
            k, v = (x.strip() for x in line.split("=", 1))
            _model_meta[section][k] = v
    for _name, kv in _model_meta.items():
        size = 0
        model = kv.get("model", "")
        m = re.match(r"(.*)-\d{5}-of-(\d{5})\.gguf$", model)
        files = [Path(f"{m.group(1)}-{i:05d}-of-{m.group(2)}.gguf") for i in range(1, int(m.group(2)) + 1)] if m else [Path(model)]
        for extra in ("mmproj", "spec-draft-model"):
            if kv.get(extra):
                files.append(Path(kv[extra]))
        for f in files:
            try:
                size += f.stat().st_size
            except OSError:
                pass
        kv["size"] = size
        if model:
            kv["name"], kv["quant"] = full_name(model)
    return _model_meta


_speed = {"t": 0, "by_model": {}}


def model_speeds() -> dict:
    """Last generation speed per model, read from the chat server's log (refreshed every 30 s)."""
    if time.time() - _speed["t"] < 30:
        return _speed["by_model"]
    _rc, out = run(["journalctl", "-u", CHAT_UNIT, "-n", "3000", "--no-pager", "-o", "cat"], timeout=10)
    ports = {}
    for line in out.splitlines():
        m = re.search(r"spawning server instance with name=(\S+) on port (\d+)", line)
        if m:
            ports[m.group(2)] = m.group(1)
            continue
        m = re.match(r"\[(\d+)\].*\|\s+eval time =.*?([\d.]+) tokens per second", line)
        if m and m.group(1) in ports:
            _speed["by_model"][ports[m.group(1)]] = round(float(m.group(2)), 1)
    _speed["t"] = time.time()
    return _speed["by_model"]


def models() -> list[ChatModel] | None:
    d = http(LLAMA + "/models", timeout=3)
    if not isinstance(d, dict) or "data" not in d:
        return None
    meta, speeds = model_meta(), model_speeds()
    return [
        {
            "id": m["id"],
            "status": (m.get("status") or {}).get("value", "unknown"),
            "name": meta.get(m["id"], {}).get("name") or m["id"],
            "quant": meta.get(m["id"], {}).get("quant"),
            "size": meta.get(m["id"], {}).get("size"),
            "ctx": meta.get(m["id"], {}).get("ctx-size"),
            "speed": speeds.get(m["id"]),
            "vision": bool(meta.get(m["id"], {}).get("mmproj")),  # it can be shown a picture
        }
        for m in d["data"]
    ]


GIB = 2**30


MEM_RESERVE = 12 * GIB  # always left free for the desktop, apps, caches and spikes


MEM_RESERVE_JOB = 8 * GIB  # extra while a ComfyUI job runs: its memory use rises and falls during a job


MODEL_OVERHEAD = 2 * GIB  # compute buffers and runtime per model


_GGUF_SCALAR = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}


def gguf_meta(path) -> dict:
    """Header key/values of a GGUF file, read again only when the file changes. Do not change what it returns."""
    st = os.stat(path)
    return _gguf_header(str(path), st.st_mtime_ns, st.st_size)


@lru_cache(maxsize=256)
def _gguf_header(path: str, changed: int, size: int) -> dict:
    """Walks over the whole vocabulary to reach what stands behind it: tens of milliseconds for each model."""
    out = {}
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError("not a GGUF file")
        f.read(4)
        _, nkv = struct.unpack("<QQ", f.read(16))

        def rstr() -> str:
            (n,) = struct.unpack("<Q", f.read(8))
            return f.read(n).decode("utf-8", "replace")

        def rval(t) -> Any:
            if t in _GGUF_SCALAR:
                fmt = "<" + _GGUF_SCALAR[t]
                return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]
            if t == 8:
                return rstr()
            if t == 9:
                it, n = struct.unpack("<IQ", f.read(12))
                if it in _GGUF_SCALAR and n <= 4096:
                    return [rval(it) for _ in range(n)]
                if it in _GGUF_SCALAR:
                    f.seek(n * struct.calcsize(_GGUF_SCALAR[it]), 1)
                elif it == 8:
                    for _ in range(n):
                        (ln,) = struct.unpack("<Q", f.read(8))
                        f.seek(ln, 1)
                else:
                    for _ in range(n):
                        rval(it)
                return None
            raise ValueError(f"unknown GGUF value type {t}")

        for _ in range(nkv):
            k = rstr()
            (t,) = struct.unpack("<I", f.read(4))
            out[k] = rval(t)
    return out


def kv_cache_bytes(path, ctx, bytes_per_value=2) -> int:
    """KV cache size for a context of `ctx` tokens (f16 cache), from the model's GGUF header."""
    m = gguf_meta(path)
    a = m["general.architecture"]
    g = lambda k, d=None: m.get(f"{a}.{k}", d)
    layers = g("block_count") or 0
    heads = g("attention.head_count") or 1
    heads = max(heads) if isinstance(heads, list) else heads
    kvh = g("attention.head_count_kv", heads)
    kl = g("attention.key_length") or ((g("embedding_length") or 4096) // heads)
    vl = g("attention.value_length") or kl
    per_layer = kvh if isinstance(kvh, list) else [kvh] * layers
    interval = g("full_attention_interval")  # hybrid models: only every Nth layer keeps a KV cache
    total = 0
    for i, h in enumerate(per_layer):
        if h and not (interval and (i + 1) % interval):
            total += ctx * h * (kl + vl) * bytes_per_value
    return total


def model_need(model_id) -> int:
    """Estimated memory (bytes) a chat model takes once loaded; cached."""
    kv = model_meta().get(model_id, {})
    if "need" not in kv:
        cache_bytes = {"f16": 2, "bf16": 2, "f32": 4, "q8_0": 1.07, "q4_0": 0.57}.get(kv.get("cache-type-k", "f16"), 2)
        try:
            kvc = kv_cache_bytes(
                re.sub(r"-\d{5}-of-(\d{5})\.gguf$", r"-00001-of-\1.gguf", kv.get("model", "")),
                int(kv.get("ctx-size") or 131072),
                cache_bytes,
            )
        except BAD_FILE:
            kvc = 8 * GIB  # unknown layout: assume a large cache
        kv["kv_cache"] = int(kvc)
        kv["need"] = int(kv.get("size", 0) + kvc + MODEL_OVERHEAD)
    return kv["need"]


PLAN_CONTEXTS = (8192, 16384, 32768, 65536, 131072, 262144)


def verdict(need: float, capacity: float) -> str:
    return "fits" if need <= capacity * 0.9 else "tight" if need <= capacity else "too big"


def plan_row(weights: float, kv_per_token: float, capacity: float, max_ctx: int | None = None) -> list[dict]:
    """Memory one model needs at each context length, and whether that fits in `capacity` bytes."""
    out = []
    for ctx in PLAN_CONTEXTS:
        if max_ctx and ctx > max_ctx:
            break
        need = weights + kv_per_token * ctx + MODEL_OVERHEAD
        out.append({"ctx": ctx, "need": int(need), "kv": int(kv_per_token * ctx), "fit": verdict(need, capacity)})
    return out


def planner() -> dict:
    """For every chat model: memory at each context length, against what this machine can give it."""
    m = system.machine()
    gpu, ram = (m.get("gpu") or {}).get("mem_total") or 0, m["ram"]["total"]
    capacity = min(gpu or ram, ram - MEM_RESERVE)
    rows = []
    for mid, kv in model_meta().items():
        path = re.sub(r"-\d{5}-of-(\d{5})\.gguf$", r"-00001-of-\1.gguf", kv.get("model", ""))
        cell = {"f16": 2, "bf16": 2, "f32": 4, "q8_0": 1.07, "q4_0": 0.57}.get(kv.get("cache-type-k", "f16"), 2)
        try:
            g = gguf_meta(path)
            trained = g.get(f"{g['general.architecture']}.context_length")
            row = plan_row(kv.get("size", 0), kv_cache_bytes(path, 1024, cell) / 1024, capacity, trained)
        except BAD_FILE:  # an unreadable or unusual file: show the model without numbers
            trained, row = None, []
        rows.append(
            {
                "id": mid,
                "name": kv.get("name") or mid,
                "size": kv.get("size", 0),
                "ctx": int(kv.get("ctx-size") or 0) or None,
                "trained": trained,
                "plan": row,
            }
        )
    return {"capacity": capacity, "contexts": list(PLAN_CONTEXTS), "models": rows}


def memory_now() -> dict:
    """What memory_plan measures, taken once: free memory, whether ComfyUI has work, and what it holds."""
    c = comfy.comfy()
    job = bool(c.get("running") or c.get("pending"))
    held = 0 if job else next((b["bytes"] for b in system.gpu_breakdown(0, comfy.comfy_pid()) if b["name"] == "ComfyUI"), 0)
    return {"available": system.meminfo().get("MemAvailable", 0), "job": job, "comfy": held}


def memory_plan(model, ms=None, at=None) -> dict:
    """Whether loading `model` leaves enough memory free. Returns a dict with the numbers and a verdict.
    `at` is a memory_now() to share between many models."""
    at = at or memory_now()
    ms = ms if ms is not None else (models() or [])
    need = model_need(model)
    available, job, comfy_mem = at["available"], at["job"], at["comfy"]
    # The chat server holds one model at a time: loading another unloads the current one first.
    current = [m["id"] for m in ms if m["status"] in ("loaded", "loading") and m["id"] != model]
    freed = sum(model_need(c) for c in current)
    reserve = MEM_RESERVE + (MEM_RESERVE_JOB if job else 0)
    left = available + freed - need
    p = {
        "model": model,
        "need": need,
        "available": available,
        "freed": freed,
        "replaces": current,
        "reserve": reserve,
        "left": left,
        "comfy_job": job,
        "ok": left >= reserve,
    }
    if not p["ok"]:
        hint = (
            f" Freeing ComfyUI's memory (hikma free-comfy) would give back about {comfy_mem / GIB:.0f} GiB."
            if comfy_mem > GIB
            else " Wait for the ComfyUI job to finish."
            if job
            else ""
        )
        p["reason"] = (
            f"Not enough memory to load {model_label(model)}: it needs about {need / GIB:.0f} GiB, "
            f"{available / GIB:.0f} GiB is available"
            + (f" (+{freed / GIB:.0f} GiB freed by unloading {', '.join(current)})" if current else "")
            + f", which would leave {left / GIB:.0f} GiB; "
            f"at least {reserve / GIB:.0f} GiB must stay free"
            + (" while a ComfyUI job runs" if job else "")
            + " or the computer can freeze."
            + hint
            + " Use --force (or force: true) to load anyway."
        )
    return p


def fit_report() -> list:
    ms = models() or []
    at = memory_now()
    return [dict(memory_plan(m["id"], ms, at), status=m["status"], kv_cache=model_meta().get(m["id"], {}).get("kv_cache")) for m in ms]


def model_action(model, action, source="hikma", force=False) -> str:
    if action not in ("load", "unload"):
        raise HikmaError("action must be load or unload")
    ms = models()
    if ms is None:
        raise HikmaError("the chat server is not running")
    if model not in {m["id"] for m in ms}:
        raise HikmaError(f"unknown model '{model}'. Models: {', '.join(m['id'] for m in ms)}")
    if action == "load" and not force:
        plan = memory_plan(model, ms)
        if not plan["ok"]:
            events.log_event("action", f"Refused to load {model_label(model)}: not enough free memory", source)
            raise HikmaError(plan["reason"])
    booking.check(f"{'Loading' if action == 'load' else 'Unloading'} {model_label(model)}", source)
    leaving = [m for m in ms if m["status"] == "loaded" and (m["id"] == model) == (action == "unload")]
    if leaving and not booking.over() and chat_jobs(leaving):
        doing = "unload it" if action == "unload" else f"load {model_label(model)} in its place"
        raise booking.InUse(
            f"{model_label(leaving[0]['id'])} is answering a request right now. Wait for it, or add --over to {doing} anyway."
        )
    status.note_action("model:" + model)
    for m in ms:  # loading one model unloads the current one
        if action == "load" and m["status"] in LIVE_MODEL and m["id"] != model:
            status.note_action("model:" + m["id"])
    r = http(f"{LLAMA}/models/{action}", {"model": model}, timeout=30)
    if not (isinstance(r, dict) and r.get("success")):
        err = r.get("error") if isinstance(r, dict) else None
        why = err.get("message") if isinstance(err, dict) else err or r or "the chat server did not answer"
        raise HikmaError(f"{action} {model} failed: {why}")
    events.log_event("action", f"{'Loaded' if action == 'load' else 'Unloaded'} chat model {model_label(model)}", source)
    return f"{model_label(model)}: {'loading (takes up to a minute)' if action == 'load' else 'unloaded'}"


_slot_seen = {}  # (model, slot, task) -> (time, tokens decoded), for live speed


def chat_jobs(ms) -> list[dict]:
    """Requests the chat server is answering right now, per loaded model (from /slots)."""
    out, seen = [], set()
    for m in ms or []:
        if m["status"] not in ("loaded",):
            continue
        slots = http(f"{LLAMA}/slots?model={urllib.parse.quote(m['id'])}", timeout=2)
        if not isinstance(slots, list):
            continue
        for sl in slots:
            if not sl.get("is_processing"):
                continue
            nt = (sl.get("next_token") or [{}])[0]
            key = (m["id"], sl.get("id"), sl.get("id_task"))
            seen.add(key)
            dec, now_t = nt.get("n_decoded", 0), time.time()
            speed = None
            if key in _slot_seen:
                t0, d0, first = _slot_seen[key]
                if now_t - t0 > 0.5 and dec > d0:
                    speed = round((dec - d0) / (now_t - t0), 1)
                start = first
            else:
                start = now_t
            _slot_seen[key] = (now_t, dec, start)
            prompt, done = sl.get("n_prompt_tokens", 0), sl.get("n_prompt_tokens_processed", 0)
            out.append(
                {
                    "model": m["id"],
                    "name": m.get("name") or m["id"],
                    "slot": sl.get("id"),
                    "task": sl.get("id_task"),
                    "phase": "reading" if done < prompt and dec == 0 else "writing",
                    "prompt_tokens": prompt,
                    "prompt_done": done,
                    "cached": sl.get("n_prompt_tokens_cache", 0),
                    "decoded": dec,
                    "remain": nt.get("n_remain"),
                    "ctx": sl.get("n_ctx"),
                    "speed": speed,
                    "elapsed": int(now_t - start),
                }
            )
    for k in [k for k in _slot_seen if k not in seen]:
        del _slot_seen[k]
    return out


_recent_chat = {"t": 0, "items": []}


def recent_chat(n=12) -> list[dict]:
    """Finished chat requests from the chat server's log: when, which model, tokens in/out, speed."""
    if time.time() - _recent_chat["t"] < 10:
        return _recent_chat["items"]
    _, spawns = run(["journalctl", "-u", CHAT_UNIT, "--no-pager", "-o", "cat", "-g", "spawning server instance"], timeout=10)
    ports = dict((p_, n_) for n_, p_ in re.findall(r"spawning server instance with name=(\S+) on port (\d+)", spawns or ""))
    _rc, out = run(["journalctl", "-u", CHAT_UNIT, "-n", "4000", "--no-pager", "-o", "short-unix"], timeout=10)
    meta, cur, items = model_meta(), {}, []
    for line in (out or "").splitlines():
        m = re.match(r"([\d.]+) \S+ \S+: \[(\d+)\].*\| task (\d+) \|\s*(.*)$", line)
        if not m:
            continue
        ts, port, task, rest = float(m.group(1)), m.group(2), m.group(3), m.group(4)
        key = (port, task)
        if x := re.match(r"prompt eval time =\s*[\d.]+ ms /\s*(\d+) tokens.*?([\d.]+) tokens per second", rest):
            cur[key] = {"prompt_tokens": int(x.group(1)), "prompt_speed": round(float(x.group(2)))}
        elif (x := re.match(r"eval time =\s*([\d.]+) ms /\s*(\d+) tokens.*?([\d.]+) tokens per second", rest)) and key in cur:
            cur[key].update(gen_tokens=int(x.group(2)), speed=round(float(x.group(3)), 1), gen_seconds=round(float(x.group(1)) / 1000, 1))
        elif (x := re.match(r"draft acceptance = ([\d.]+)", rest)) and key in cur:
            cur[key]["draft"] = round(float(x.group(1)) * 100)
        elif rest.startswith("stop processing") and key in cur:
            it = cur.pop(key)
            mid = ports.get(port, "?")
            it.update(t=ts, model=mid, name=meta.get(mid, {}).get("name") or mid)
            items.append(it)
    _recent_chat.update(t=time.time(), items=items[-n:][::-1])
    return _recent_chat["items"]
