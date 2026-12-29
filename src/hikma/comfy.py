"""ComfyUI: job progress, the queue, finished jobs, freeing memory, and reading workflows."""

import re
import secrets
import time
import urllib.parse

from . import booking, events, ledger, preview, undo
from .config import COMFY, COMFY_LOG, COMFY_UNIT, OUTPUT_TYPES, OUTPUTS
from .util import BAD_DATA, HikmaError, http, run, tail_text


def comfy_pid() -> int | None:
    rc, out = run(["systemctl", "--user", "show", "-p", "MainPID", "--value", COMFY_UNIT])
    return int(out) if rc == 0 and out.isdigit() and out != "0" else None


_job: dict = {"id": None, "start": None, "model": None}


TQDM = re.compile(r"(\d+)/(\d+) \[(\d+(?::\d+){1,2})<(\d+(?::\d+){1,2})")


def to_seconds(t) -> float | None:
    s = 0
    for part in t.split(":"):
        s = s * 60 + int(part)
    return s


JOB_MARKS = ("got prompt", "Prompt executed in", "Processing interrupted")  # log lines between one job's steps and the next's
QUIET_WHILE_BUSY = 900  # seconds ComfyUI may answer nobody while the job it was last seen with is still running
_seen = {"at": 0.0, "state": None}  # its last answer, and when it came


def working_quietly(now=None) -> bool:
    """Some video models keep ComfyUI's web server from answering while a step runs, for minutes at a time. If it
    was seen working on a job a moment ago and its process is still there, it is busy, not down."""
    last = _seen["state"]
    quiet = (time.time() if now is None else now) - _seen["at"]
    return bool(last and last.get("running") and quiet < QUIET_WHILE_BUSY and comfy_pid())


def comfy() -> dict:
    q = http(COMFY + "/queue", timeout=2)
    if isinstance(q, dict):
        running = q.get("queue_running", [])
        c = {
            "up": True,
            "running": len(running),
            "pending": len(q.get("queue_pending", [])),
            "job_id": running[0][1] if running and len(running[0]) > 1 else None,
        }
        _seen.update(at=time.time(), state=dict(c))
    elif working_quietly():
        c = {**_seen["state"], "quiet": int(time.time() - _seen["at"])}  # what it said last; the log still shows the steps
    else:
        return {"up": False}
    if c["running"]:
        log = tail_text(COMFY_LOG, 120_000)
        loads = re.findall(r"Requested to load (\w+)", log)
        own = log[max(log.rfind(mark) for mark in JOB_MARKS) :] if any(mark in log for mark in JOB_MARKS) else log
        bars = TQDM.findall(own.replace("\r", "\n")[-4000:])  # not the last steps of the job before this one
        c["model"] = loads[-1] if loads else None
        if bars:
            step, total, _elapsed, left = bars[-1]
            c["progress"] = {"step": int(step), "total": int(total), "eta": to_seconds(left)}
        if _job["id"] == c["job_id"] and _job["start"]:
            c["elapsed"] = int(time.time() - _job["start"])
    return c


def comfy_free(source="hikma") -> str:
    q = comfy()
    if q.get("up") and (q.get("running") or q.get("pending")):
        raise HikmaError("ComfyUI is generating right now; free its memory after the job finishes")
    booking.check("Freeing ComfyUI's memory", source)
    r = http(COMFY + "/free", {"unload_models": True, "free_memory": True}, timeout=30)
    if r is None:
        raise HikmaError("ComfyUI is not running")
    events.log_event("action", "Freed ComfyUI's memory", source)
    return "ComfyUI: models unloaded"


SEED_KEYS = ("seed", "noise_seed")


def _node_texts(node: dict) -> list[str]:
    """What a person wrote into a node: prompts, not the notes a workflow gives a model about how to behave."""
    ins, cls = node.get("inputs", {}), node.get("class_type", "")
    if "system" in ((node.get("_meta") or {}).get("title") or "").lower():
        return []
    keys = ("text", "prompt", "positive", *(("value",) if "String" in cls or "Text" in cls else ()))
    return [ins[k].strip() for k in keys if isinstance(ins.get(k), str) and len(ins[k].strip()) > 3]


def _node_facts(node: dict, d: dict) -> None:
    """Add what one node says about the job: its models, seed, size, and what comes out."""
    ins, cls = node.get("inputs", {}), node.get("class_type", "")
    is_text, is_int = lambda k: isinstance(ins.get(k), str), lambda k: isinstance(ins.get(k), int)
    d["models"] += [re.sub(r"\.(safetensors|gguf|ckpt|pt)$", "", ins[k]) for k in ("unet_name", "ckpt_name", "model_name") if is_text(k)]
    if is_text("lora_name"):
        d["loras"].append(re.sub(r"\.(safetensors)$", "", ins["lora_name"]))
    for k in SEED_KEYS:
        if isinstance(ins.get(k), (int, float)):
            d["seed"] = int(ins[k])
    if is_int("steps"):
        d["steps"] = ins["steps"]
    if is_int("width") and is_int("height"):
        d["size"] = f"{ins['width']}×{ins['height']}"
    d["frames"] = next((ins[k] for k in ("frames", "num_frames", "length") if is_int(k)), d["frames"])
    if is_text("filename_prefix"):
        d["output"] = ins["filename_prefix"]
    if video_node(cls):
        d["kind"] = "video"
    elif "3D" in cls or "Mesh" in cls or "GLB" in cls.upper():
        d["kind"] = "3d"


def describe_graph(graph) -> dict:
    """Pull the useful facts out of a ComfyUI workflow: models, LoRAs, prompt, seed, steps, size, output."""
    d = {
        "models": [],
        "loras": [],
        "prompt": None,
        "seed": None,
        "steps": None,
        "size": None,
        "frames": None,
        "output": None,
        "kind": "image",
    }
    texts: list[str] = []
    try:
        negs = _negative_nodes(graph or {})
    except BAD_DATA:
        negs = set()
    for nid, node in (graph or {}).items():
        _node_facts(node, d)
        if str(nid) not in negs:
            texts += _node_texts(node)
    if d["output"] and d["output"].startswith("video/"):
        d["kind"] = "video"
    d["prompt"] = max(texts, key=len)[:400] if texts else None
    return d


def video_node(cls: str) -> bool:
    return "Video" in cls or cls in ("VHS_VideoCombine", "SaveAnimatedWEBP")


def video_signature(sig: str) -> bool:
    """Whether a workflow signature is a video job's: one of its nodes handles video, or it saves under video/."""
    *nodes, _models, output = sig.split("|") if sig.count("|") >= 2 else ("", "", "")
    return output.startswith("video/") or any(video_node(c) for c in nodes)


def signature(graph) -> str:
    """What makes two jobs "the same workflow": the same kinds of nodes, the same models and the same output name."""
    d = describe_graph(graph)
    return "|".join(sorted({n.get("class_type", "") for n in graph.values()})) + "|" + ",".join(d["models"]) + "|" + (d["output"] or "")


def comfy_jobs() -> dict | None:
    """Running and queued ComfyUI jobs with their details, plus the last finished ones."""
    q = http(COMFY + "/queue", timeout=2)
    if not isinstance(q, dict):
        return None
    jobs = []
    for state in ("queue_running", "queue_pending"):
        for it in sorted(q.get(state, []), key=lambda x: x[0]):
            jobs.append(
                {
                    "id": it[1],
                    "number": it[0],
                    "state": "running" if state == "queue_running" else "queued",
                    "sig": ledger.short(signature(it[2])) if len(it) > 2 and isinstance(it[2], dict) else "",
                    **describe_graph(it[2] if len(it) > 2 else {}),
                }
            )
    hist = http(COMFY + "/history?max_items=8", timeout=3)
    done = []
    if isinstance(hist, dict):
        for pid, h in hist.items():
            st = h.get("status") or {}
            stamps = {m[0]: m[1].get("timestamp") for m in st.get("messages", []) if isinstance(m, list) and len(m) > 1}
            start, end = (
                stamps.get("execution_start"),
                stamps.get("execution_success") or stamps.get("execution_error") or stamps.get("execution_interrupted"),
            )
            files = [
                f["subfolder"] + "/" + f["filename"] if f.get("subfolder") else f["filename"]
                for o in (h.get("outputs") or {}).values()
                for lst in o.values()
                if isinstance(lst, list)
                for f in lst
                if isinstance(f, dict) and f.get("filename") and f.get("type") == "output"
            ]
            done.append(
                {
                    "id": pid,
                    "number": (h.get("prompt") or [0])[0],
                    "status": "interrupted" if "execution_interrupted" in stamps else st.get("status_str", "unknown"),
                    "t": (end or 0) / 1000,
                    "took": int((end - start) / 1000) if start and end else None,
                    "files": files,
                    **describe_graph((h.get("prompt") or [None, None, {}])[2]),
                }
            )
    done.sort(key=lambda x: -x["number"])
    return {"jobs": jobs, "done": done[:8]}


def _queue_again(items: list) -> str:
    """Put jobs that were taken off ComfyUI's queue back: [number, id, graph, extra data, ...] each, at the place they had."""
    booking.check("Queuing a job")
    for it in sorted(items, key=lambda it: it[0]):
        extra = it[3] if len(it) > 3 and isinstance(it[3], dict) else {}
        body = {"prompt": it[2], "number": it[0], "client_id": extra.get("client_id") or preview.CLIENT, "extra_data": extra}
        r = http(COMFY + "/prompt", body, timeout=10)
        if not isinstance(r, dict) or not r.get("prompt_id"):
            raise HikmaError(f"ComfyUI did not accept the job: {r}")
    return "Back in the queue" if len(items) == 1 else f"{len(items)} jobs are back in the queue"


def comfy_cancel(job_id, source="hikma") -> str:
    q = http(COMFY + "/queue", timeout=2)
    if not isinstance(q, dict):
        raise HikmaError("ComfyUI is not running")
    running = [it[1] for it in q.get("queue_running", [])]
    pending = [it[1] for it in q.get("queue_pending", [])]
    if job_id in running or (job_id in ("current", "") and running):
        target = job_id if job_id in running else running[0]
        http(COMFY + "/interrupt", {"prompt_id": target}, timeout=10)
        events.log_event("action", "Stopped the running ComfyUI job", source)
        return "Stopping the running job (it ends after the current step)"
    if job_id in pending:
        http(COMFY + "/queue", {"delete": [job_id]}, timeout=10)
        undo.offer("removed a queued ComfyUI job", lambda: _queue_again([it for it in q["queue_pending"] if it[1] == job_id]))
        events.log_event("action", "Removed a queued ComfyUI job", source)
        return "Removed the job from the queue"
    raise HikmaError("that job is no longer running or queued")


def comfy_clear(source="hikma") -> str:
    q = http(COMFY + "/queue", timeout=2)
    if not isinstance(q, dict):
        raise HikmaError("ComfyUI is not running")
    n = len(q.get("queue_pending", []))
    if not n:
        return "Nothing is waiting in the queue"
    http(COMFY + "/queue", {"clear": True}, timeout=10)
    undo.offer("cleared the ComfyUI queue", lambda: _queue_again(q["queue_pending"]))
    events.log_event("action", f"Cleared {n} queued ComfyUI job{'s' if n != 1 else ''}", source)
    return f"Removed {n} queued job{'s' if n != 1 else ''}; the running job continues"


def comfy_rerun(job_id, new_seed=True, source="hikma") -> str:
    h = http(f"{COMFY}/history/{urllib.parse.quote(job_id)}", timeout=5)
    item = (h or {}).get(job_id) if isinstance(h, dict) else None
    if not item or not item.get("prompt"):
        raise HikmaError("that job is not in ComfyUI's history any more")
    booking.check("Queuing a job", source)
    graph = item["prompt"][2]
    if new_seed:
        for node in graph.values():
            for k in SEED_KEYS:
                if isinstance(node.get("inputs", {}).get(k), (int, float)):
                    node["inputs"][k] = secrets.randbelow(2**50)
    r = http(COMFY + "/prompt", {"prompt": graph, "client_id": preview.CLIENT, **preview.extra()}, timeout=10)
    if not isinstance(r, dict) or not r.get("prompt_id"):
        raise HikmaError(f"ComfyUI did not accept the job: {r}")
    d = describe_graph(graph)
    events.log_event("action", f"Queued the {d['kind']} job again" + (" with a new seed" if new_seed else ""), source)
    return f"Queued again{' with a new seed' if new_seed else ''} (position {r.get('number', '?')})"


def outputs(n=12) -> list[dict]:
    files = []
    if OUTPUTS.is_dir():
        for p in OUTPUTS.rglob("*"):
            t = OUTPUT_TYPES.get(p.suffix.lower())
            if t and p.is_file():
                st = p.stat()
                files.append(
                    {"path": str(p.relative_to(OUTPUTS)), "name": p.name, "type": t, "size": st.st_size, "mtime": int(st.st_mtime)}
                )
    return sorted(files, key=lambda f: -f["mtime"])[:n]


def _negative_nodes(graph) -> set[str]:
    """Nodes whose output feeds a 'negative' input, directly or through one pass-through node."""
    neg = {str(v[0]) for n in graph.values() for k, v in n.get("inputs", {}).items() if "negative" in k.lower() and isinstance(v, list)}
    for nid in list(neg):
        for k, v in graph.get(nid, {}).get("inputs", {}).items():
            if isinstance(v, list) and k in ("conditioning", "conditioning_to", "cond"):
                neg.add(str(v[0]))
    pos = {str(v[0]) for n in graph.values() for k, v in n.get("inputs", {}).items() if "positive" in k.lower() and isinstance(v, list)}
    return neg - pos  # an empty negative is often made by zeroing the positive prompt
