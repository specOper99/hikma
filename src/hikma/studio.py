"""Creative and usage features for the AI server dashboard:
chat playground (streaming proxy + speed tests), gallery (metadata, thumbnails, delete), templates and
new ComfyUI jobs from them (with image upload), and usage statistics (tokens, jobs, energy per day)."""

import base64
import collections
import hashlib
import json
import random
import re
import struct
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from http.client import HTTPConnection  # not `import http.client`: util.http below would hide it
from pathlib import Path
from typing import Any

from . import booking, comfy, events, filetype, jobmem, ledger, levels, llm, log, preview, problems, settings, status, store, undo
from .config import CHAT_UNIT, COMFY, DATA, LIVE_MODEL, LLAMA, OUTPUT_TYPES, OUTPUTS
from .util import BAD_DATA, BAD_FILE, HikmaError, ask_here, file_in, http, run


def start() -> None:
    levels.went_on(kept=len(held()))
    threading.Thread(target=_usage_loop, daemon=True).start()


def _jload(p, default) -> Any:
    return store.read_json(p, default)


def _jsave(p, v) -> None:
    store.write_json(p, v, indent=None)


def _model_ready(model) -> None:
    ms = {m["id"]: m for m in (llm.models() or [])}
    if not ms:
        raise HikmaError("the chat server is not running; start it on the System page or switch to Chat mode")
    if model not in ms:
        raise HikmaError(f"unknown model {model}")
    if ms[model]["status"] not in ("loaded", "sleeping"):
        raise HikmaError(f"{llm.model_label(model)} is not loaded. Load it first (the memory check runs then).")


PICTURE = re.compile(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+")
PICTURE_MAX = 3_500_000  # characters of one picture, after the browser made it smaller


def message_content(m: dict) -> str | list:
    """A message's text, or text and pictures for a model that can see. Pictures come only from the person, and
    only as data inside the request: the chat server is never told to fetch an address."""
    c = m.get("content", "")
    if not isinstance(c, list):
        return str(c)[:200000]
    if m.get("role") != "user" or len(c) > 6:
        raise HikmaError("only your own messages can carry pictures, at most five each")
    parts = []
    for part in c:
        if isinstance(part, dict) and part.get("type") == "text":
            parts.append({"type": "text", "text": str(part.get("text", ""))[:200000]})
        elif isinstance(part, dict) and part.get("type") == "image_url" and isinstance(part.get("image_url"), dict):
            url = str(part["image_url"].get("url", ""))
            if len(url) > PICTURE_MAX or not PICTURE.fullmatch(url):
                raise HikmaError("a picture must be a PNG, JPEG or WebP sent with the message, and not too large")
            parts.append({"type": "image_url", "image_url": {"url": url}})
        else:
            raise HikmaError("bad messages")
    return parts


def stream_chat(h, body) -> None:
    """Proxy a streaming chat completion to the browser. h is the request handler."""
    model = str(body.get("model", ""))
    try:
        _model_ready(model)
    except HikmaError as e:
        return h.send(400, problems.answer(e))
    msgs = body.get("messages") or []
    if (
        not isinstance(msgs, list)
        or not msgs
        or not all(isinstance(m, dict) and m.get("role") in ("system", "user", "assistant") for m in msgs)
    ):
        return h.send(400, problems.plain("bad_request", "bad messages"))
    try:
        wire = [{"role": m["role"], "content": message_content(m)} for m in msgs][-60:]
        if any(isinstance(m["content"], list) for m in wire) and not llm.model_meta().get(model, {}).get("mmproj"):
            raise HikmaError(f"{llm.model_label(model)} cannot look at pictures; choose a model that can, or take the picture out")
    except HikmaError as e:
        return h.send(400, problems.answer(e))
    req = {
        "model": model,
        "messages": wire,
        "stream": True,
        "max_tokens": max(16, min(int(body.get("max_tokens", 2048)), 32768)),
        "temperature": max(0.0, min(float(body.get("temperature", 0.7)), 2.0)),
        "chat_template_kwargs": {"enable_thinking": bool(body.get("thinking", False))},
        "timings_per_token": True,
    }
    u = urllib.parse.urlsplit(LLAMA)
    conn = HTTPConnection(u.hostname or "127.0.0.1", u.port or 80, timeout=600)
    try:
        conn.request("POST", "/v1/chat/completions", json.dumps(req), {"Content-Type": "application/json"})
        r = conn.getresponse()
        if r.status != 200:
            txt = r.read(2000).decode(errors="replace")
            return h.send(502, problems.answer(f"the chat server answered {r.status}: {txt[:300]}"))
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("X-Accel-Buffering", "no")
        h.send_header("Connection", "close")  # no length is known, so the end of the stream is the end of the connection
        h.headers_common()
        h.end_headers()
        while True:
            line = r.readline()
            if not line:
                break
            h.wfile.write(line)
            if line.strip() == b"":
                h.wfile.flush()
        h.wfile.flush()
    except (BrokenPipeError, ConnectionResetError):
        pass  # the browser pressed Stop: closing our side makes llama.cpp stop generating
    finally:
        conn.close()
    h.close_connection = True


SPEED_PROMPT = "Explain in about 200 words how a modern GPU runs a large language model, from loading the weights to writing each token."


def speedtest(body, source="hikma") -> str:
    model = str(body.get("model", ""))
    _model_ready(model)
    booking.check("A speed test", source)
    if status.cached_status()["comfy"].get("running") and not body.get("force"):
        raise HikmaError("a ComfyUI job is running, which would slow the test and can run short of memory; try again when it's done")
    req = {
        "model": model,
        "messages": [{"role": "user", "content": SPEED_PROMPT}],
        "max_tokens": 300,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    t0 = time.time()
    r = http(LLAMA + "/v1/chat/completions", req, timeout=300)
    if not isinstance(r, dict) or "timings" not in r:
        raise HikmaError(f"the chat server did not answer: {str(r)[:200]}")
    tm = r["timings"]
    res = {
        "t": time.time(),
        "model": model,
        "name": llm.model_label(model),
        "gen_tps": round(tm.get("predicted_per_second", 0), 1),
        "prompt_tps": round(tm.get("prompt_per_second", 0), 1),
        "tokens": tm.get("predicted_n"),
        "wall": round(time.time() - t0, 1),
        "draft": round(tm["draft_n_accepted"] / tm["draft_n"] * 100) if tm.get("draft_n") else None,
        "busy": bool(status.cached_status()["comfy"].get("running")),
    }
    p = DATA / "speedtests.json"
    hist = _jload(p, [])
    hist.append(res)
    _jsave(p, hist[-200:])
    events.log_event("action", f"Speed test of {res['name']}: {res['gen_tps']} tok/s writing, {res['prompt_tps']} tok/s reading", source)
    return f"{res['gen_tps']} tokens/s writing · {res['prompt_tps']} tokens/s reading the prompt"


THUMBS = None


_meta_lock = threading.Lock()


def _png_prompt(path) -> tuple:
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None, None
    i, w, hh, prompt = 8, None, None, None
    while i + 8 <= len(data):
        n = struct.unpack(">I", data[i : i + 4])[0]
        t = data[i + 4 : i + 8]
        if t == b"IHDR":
            w, hh = struct.unpack(">II", data[i + 8 : i + 16])
        elif t == b"tEXt":
            k, _, v = data[i + 8 : i + 8 + n].partition(b"\0")
            if k == b"prompt":
                prompt = v.decode(errors="replace")
        elif t == b"IEND":
            break
        i += 12 + n
    return prompt, (w, hh)


def _probe(path) -> tuple:
    _rc, out = run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=20)
    try:
        d = json.loads(out)
    except ValueError:
        return None, None, None
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    return (
        (d.get("format", {}).get("tags") or {}).get("prompt"),
        (v.get("width"), v.get("height")),
        float(d.get("format", {}).get("duration") or 0) or None,
    )


_media: dict = {"file": None, "v": {}, "dirty": False}


def _meta() -> dict:
    """What is known of the output files: read from the disk once, then kept in memory."""
    f = DATA / "media-meta.json"
    if _media["file"] != f:
        _media.update(file=f, v=_jload(f, {}), dirty=False)
    return _media["v"]


def _meta_save() -> None:
    if _media["dirty"]:
        _jsave(_media["file"], _media["v"])
        _media["dirty"] = False


def media_info(rel, want_graph=False, save=True) -> dict:
    """Prompt, models, seed and size of an output file (cached by path + mtime)."""
    p = file_in(OUTPUTS, rel)
    if not p:
        raise HikmaError("no such file")
    st = p.stat()
    with _meta_lock:
        c = _meta().get(rel)
        if c and c.get("mtime") == int(st.st_mtime) and not want_graph:
            return c
    kind = OUTPUT_TYPES.get(p.suffix.lower(), "file")
    prompt, dims, duration = None, None, None
    try:
        if p.suffix.lower() == ".png":
            prompt, dims = _png_prompt(p)
        elif kind in ("video", "audio"):
            prompt, dims, duration = _probe(p)
    except BAD_FILE:
        pass
    graph = None
    if prompt:
        try:
            graph = json.loads(prompt)
        except (ValueError, TypeError):
            graph = None
    if not (isinstance(graph, dict) and all(isinstance(n, dict) for n in graph.values())):
        graph = None  # a file can carry anything in its text chunk: only a workflow is read as one
    d = comfy.describe_graph(graph) if graph else {}
    info = {
        "rel": rel,
        "mtime": int(st.st_mtime),
        "size": st.st_size,
        "type": kind,
        "w": dims[0] if dims else None,
        "h": dims[1] if dims else None,
        "duration": duration,
        "has_workflow": bool(graph),
        "prompt": d.get("prompt"),
        "models": d.get("models", []),
        "loras": d.get("loras", []),
        "seed": d.get("seed"),
        "steps": d.get("steps"),
        "wf_kind": d.get("kind"),
    }
    with _meta_lock:
        _meta()[rel] = info
        _media["dirty"] = True
        if save:
            _meta_save()
    if want_graph:
        return {**info, "graph": graph}
    return info


SPANS = {"day": 1, "week": 7, "month": 30, "year": 365}  # days
SORTS = {
    "time": lambda i: i["mtime"],
    "name": lambda i: i["rel"].lower(),
    "size": lambda i: i["size"],
    "length": lambda i: i.get("duration"),
}


def _named(p: dict, key: str) -> set[str]:
    return {x for x in str(p.get(key) or "").split(",") if x and x != "all"}


def gallery(p) -> dict:
    """Output files, with what is known of each."""
    everything = []
    if OUTPUTS.is_dir():
        for f in OUTPUTS.rglob("*"):
            if f.is_file() and f.suffix.lower() in OUTPUT_TYPES and not any(x.startswith(".") for x in f.relative_to(OUTPUTS).parts):
                everything.append(media_info(str(f.relative_to(OUTPUTS)), save=False))
        with _meta_lock:
            _meta_save()
    return arrange(everything, p, time.time())


def arrange(everything: list, p: dict, now: float) -> dict:
    """Filtered, sorted and cut to a page here and not in the browser, because there can be thousands."""
    types, spans, q = _named(p, "type"), _named(p, "when") & set(SPANS), (p.get("q") or "").lower().split()
    models = {urllib.parse.unquote(x) for x in _named(p, "model")}
    since = now - max((SPANS[s] for s in spans), default=0) * 86400 if spans else 0

    def fits(i) -> bool:
        hay = " ".join([i["rel"], i.get("prompt") or "", *(i.get("models") or [])]).lower()
        return i["mtime"] >= since and (not models or bool(models & set(i.get("models") or []))) and all(w in hay for w in q)

    found = [i for i in everything if fits(i)]
    out = [i for i in found if not types or i["type"] in types]
    key, down = SORTS.get(str(p.get("sort", "time")), SORTS["time"]), p.get("order", "down") != "up"
    out.sort(key=lambda i: i["rel"])
    out.sort(key=lambda i: key(i) or 0, reverse=down) if key is not SORTS["name"] else out.sort(key=key, reverse=down)
    out.sort(key=lambda i: key(i) is None)  # what has no length comes after what has one, either way round
    off, lim = max(0, int(p.get("offset", 0))), max(1, min(int(p.get("limit", 60)), 200))
    made = collections.Counter(m for i in everything for m in i.get("models") or [])
    return {
        "items": out[off : off + lim],
        "count": len(out),
        "bytes": sum(i["size"] for i in out),
        "all": len(everything),
        "counts": {t: sum(1 for i in found if i["type"] == t) for t in ("image", "video", "3d", "audio")},
        "models": made.most_common(40),
        "ages": {k: sum(1 for i in everything if now - i["mtime"] <= d * 86400) for k, d in SPANS.items()},
    }


PICTURES = (".png", ".jpg", ".jpeg", ".webp")


def _thumb_file(rel, p) -> Path:
    return DATA / "thumbs" / (hashlib.sha1(f"{rel}|{int(p.stat().st_mtime)}".encode(), usedforsecurity=False).hexdigest()[:20] + ".jpg")


def thumb(h, rel) -> None:
    p = file_in(OUTPUTS, rel)
    if not p:
        return h.send(404, problems.plain("gone", "not found"))
    kind = OUTPUT_TYPES.get(p.suffix.lower())
    if kind not in ("image", "video", "3d"):
        return h.send(404, problems.plain("gone", "no preview"))
    t = _thumb_file(rel, p)
    t.parent.mkdir(parents=True, exist_ok=True)
    if not t.exists():
        src = p
        if kind == "3d":
            # the server draws no 3D: the picture is the one the viewer kept on the first look (model_picture), or one
            # that the program which made the model left beside it under the same name (part.stl, part.png)
            src = next((x for x in (p.with_suffix(e) for e in PICTURES) if x.is_file()), None)
            if not src:
                return h.send(404, problems.plain("gone", "no preview"))
        dur = (media_info(rel).get("duration") or 0) if kind == "video" else 0
        # a third of the way in: first frames are often black or still fading in
        cmd = (
            ["ffmpeg", "-v", "error", "-y"]
            + (["-ss", f"{max(0.3, dur * 0.35):.2f}"] if kind == "video" else [])
            + ["-i", str(src), "-frames:v", "1", "-vf", "scale='min(480,iw)':-2", "-q:v", "4", str(t)]
        )
        rc, _out = run(cmd, timeout=40)
        if rc != 0 or not t.exists():
            return h.send(404, problems.plain("gone", "no preview"))
        _thumbs_trim()
    # asked about each time, because a 3D model's picture can be taken again under the same name; the answer is
    # usually "you have it", so a gallery that was open before appears at once
    st = t.stat()
    etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
    same = h.has_copy(etag)
    data = b"" if same else t.read_bytes()
    h.send_response(304 if same else 200)
    if not same:
        h.send_header("Content-Type", "image/jpeg")
        h.send_header("Content-Length", str(len(data)))
    h.send_header("ETag", etag)
    h.send_header("Cache-Control", "private, no-cache")
    h.end_headers()
    h.wfile.write(data)


def _thumbs_trim() -> None:
    """Keep the folder small: the newest 600 previews."""
    for old in sorted((DATA / "thumbs").glob("*.jpg"), key=lambda x: x.stat().st_mtime)[:-600]:
        old.unlink(missing_ok=True)


def model_picture(body) -> str:
    """Keep the picture that the 3D viewer drew of a model in someone's browser, for the model's Gallery card.

    The first picture stays, unless the viewer says that the model was turned over (again: true)."""
    rel = str(body.get("file") or "")
    p = file_in(OUTPUTS, rel)
    if not p or OUTPUT_TYPES.get(p.suffix.lower()) != "3d":
        raise HikmaError("that is not a 3D model in the Gallery")
    head, _, data = str(body.get("picture") or "").partition(",")
    try:
        raw = base64.b64decode(data, validate=True) if head == "data:image/jpeg;base64" else b""
    except ValueError:
        raw = b""
    if not raw.startswith(b"\xff\xd8\xff") or len(raw) > 280_000:
        raise HikmaError("the picture must be a small JPEG")
    t = _thumb_file(rel, p)
    if t.exists() and body.get("again") is not True:
        return "This model already has its picture"
    t.parent.mkdir(parents=True, exist_ok=True)
    new = t.with_suffix(".new")
    new.write_bytes(raw)
    # ffmpeg draws it again, as a JPEG and nothing else: what is kept is a real picture of the usual size, whatever was sent
    rc, _out = run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "mjpeg",
            "-i",
            str(new),
            "-frames:v",
            "1",
            "-vf",
            "scale='min(480,iw)':-2",
            "-q:v",
            "4",
            str(t),
        ],
        timeout=20,
    )
    new.unlink(missing_ok=True)
    if rc != 0 or not t.exists():
        t.unlink(missing_ok=True)
        raise HikmaError("the picture could not be read")
    _thumbs_trim()
    return "Kept"


def _trashed(paths: list[Path]) -> set[str]:
    """Which entries of the Trash came from these places (one place can have several)."""
    rc, out = run(["gio", "trash", "--list"], timeout=20)
    want = {str(p) for p in paths}
    return {uri for uri, _, place in (line.partition("\t") for line in out.splitlines()) if place in want} if rc == 0 else set()


def _from_trash(paths: list[Path], before: set[str]) -> str:
    mine = sorted(_trashed(paths) - before)
    if not mine:
        raise HikmaError("the files are no longer in the trash", "gone", "They may have been restored, or the trash was emptied.")
    rc, out = run(["gio", "trash", "--restore", *mine], timeout=60)
    if rc:
        raise HikmaError(f"could not restore from the trash: {out[-200:]}", "failed", "Restore them from the Trash on the server.")
    return f"{len(mine)} file{'s are' if len(mine) > 1 else ' is'} back"


def output_delete(body, source="hikma") -> str:
    rels = body.get("files") or []
    if not rels or not isinstance(rels, list):
        raise HikmaError("choose files")
    paths = []
    for rel in rels:
        p = file_in(OUTPUTS, str(rel))
        if not p:
            raise HikmaError(f"{rel} is not an output file")
        paths.append(p)
    before = _trashed(paths)
    for p in paths:
        rc, out = run(["gio", "trash", str(p)], timeout=20)
        if rc != 0:
            raise HikmaError(f"could not move {p.name} to the trash: {out[-200:]}")
    undo.offer(f"moved {len(paths)} output file{'s' if len(paths) > 1 else ''} to the trash", lambda: _from_trash(paths, before))
    events.log_event(
        "action",
        f"Moved {len(paths)} output file{'s' if len(paths) > 1 else ''} to the trash: " + ", ".join(p.name for p in paths)[:300],
        source,
    )
    return f"Moved {len(paths)} file{'s' if len(paths) > 1 else ''} to the trash"


TPL_FILE = None


TEXT_KEYS = ("text", "prompt", "value", "string", "positive", "negative", "system_prompt", "user_prompt", "caption")


NUM_KEYS = {
    "steps": "Steps",
    "width": "Width",
    "height": "Height",
    "length": "Length (frames)",
    "num_frames": "Frames",
    "frames": "Frames",
    "batch_size": "Batch size",
    "cfg": "CFG",
    "guidance": "Guidance",
    "denoise": "Denoise",
    "fps": "Frames per second",
    "frame_rate": "Frames per second",
    "megapixels": "Megapixels",
    "duration": "Seconds",
}


SEED_KEYS = ("seed", "noise_seed")


SKIP_CLASSES = re.compile(r"Loader|Save|Preview|Load(?!Image)|Upscale.*Model", re.I)


def _tpl_path() -> Path:
    return DATA / "templates.json"


def _signature(graph) -> str:
    return comfy.signature(graph)


def _nice_name(d, fallback) -> str:
    base = (d.get("output") or "").split("/")[-1]
    if not base or base.lower() in ("comfyui", "output", "image", "video"):
        base = d["models"][0] if d.get("models") else fallback
    base = re.sub(r"[_]+", " ", base).strip()
    return f"{base} ({d.get('kind', 'image')})"


def templates() -> list[dict]:
    items = _jload(_tpl_path(), None)
    if items is None:  # first use: one template per different workflow found in the outputs
        items, seen = [], set()
        g = gallery({"limit": 200})
        for info in g["items"]:
            if not info.get("has_workflow"):
                continue
            full = media_info(info["rel"], want_graph=True)
            sig = _signature(full["graph"])
            if sig in seen:
                continue
            seen.add(sig)
            d = comfy.describe_graph(full["graph"])
            items.append(
                {
                    "id": uuid.uuid4().hex[:8],
                    "name": _nice_name(d, info["rel"]),
                    "kind": d["kind"],
                    "created": time.time(),
                    "source": info["rel"],
                    "graph": full["graph"],
                }
            )
        _jsave(_tpl_path(), items)
    return items


def fields(graph) -> dict:
    texts, nums, seeds, images = [], {}, [], []
    negs = comfy._negative_nodes(graph)
    for nid, node in sorted(graph.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
        cls, ins = node.get("class_type", ""), node.get("inputs", {})
        title = (node.get("_meta") or {}).get("title") or cls
        for k, v in ins.items():
            if isinstance(v, list):
                continue  # linked to another node
            key = f"{nid}.{k}"
            if (
                isinstance(v, str)
                and k in TEXT_KEYS
                and not SKIP_CLASSES.search(cls)
                and not re.search(r"\.(safetensors|gguf|ckpt|pt|png|jpg|webp)$", v)
            ):
                neg = str(nid) in negs or bool(re.search(r"negative|neg\b|反向|负", title + " " + k, re.I))
                texts.append(
                    {"key": key, "label": title if k in ("text", "value", "string") else f"{title} · {k}", "value": v, "negative": neg}
                )
            elif k in SEED_KEYS and isinstance(v, (int, float)):
                seeds.append({"key": key, "label": title, "value": int(v)})
            elif k in NUM_KEYS and isinstance(v, (int, float)) and not isinstance(v, bool):
                # the same setting on several nodes (fps on the sampler and the video writer) is edited once
                lab = NUM_KEYS[k]
                g = nums.setdefault(lab, {"key": lab, "label": lab, "nodes": [], "value": v, "int": isinstance(v, int), "targets": []})
                g["nodes"].append(title)
                g["targets"].append([key, isinstance(v, int)])
            elif cls == "LoadImage" and k == "image" and isinstance(v, str):
                images.append({"key": key, "label": title, "value": v})
    texts.sort(key=lambda t: (t["negative"], -len(t["value"])))
    return {"texts": texts, "numbers": list(nums.values()), "seeds": seeds, "images": images}


def templates_view() -> list:
    out = []
    for t in templates():
        d = comfy.describe_graph(t["graph"])
        out.append(
            {
                "id": t["id"],
                "name": t["name"],
                "kind": t.get("kind", d["kind"]),
                "created": t["created"],
                "source": t.get("source"),
                "models": d["models"],
                "loras": d["loras"],
                "fields": fields(t["graph"]),
                "favorite": t.get("favorite", False),
                "mem": jobmem.need(_signature(t["graph"])),  # peak memory of past runs, or None
                "usual": ledger.usual("comfy", ledger.short(_signature(t["graph"]))),  # time and energy of past runs, or None
            }
        )
    out.sort(key=lambda t: (not t["favorite"], -t["created"]))
    return out


def _template_back(t: dict) -> str:
    _jsave(_tpl_path(), [*(x for x in templates() if x["id"] != t["id"]), t])
    return "The template is back"


def template_save(body, source="hikma") -> str:
    items = templates()
    if body.get("id"):  # rename / favourite / delete
        t = next((x for x in items if x["id"] == body["id"]), None)
        if not t:
            raise HikmaError("no such template")
        if body.get("delete"):
            items = [x for x in items if x["id"] != t["id"]]
            _jsave(_tpl_path(), items)
            undo.offer(f"deleted template {t['name']}", lambda: _template_back(t))
            events.log_event("action", f"Deleted template {t['name']}", source)
            return "Template deleted"
        if "name" in body:
            t["name"] = str(body["name"]).strip()[:80] or t["name"]
        if "favorite" in body:
            t["favorite"] = bool(body["favorite"])
        _jsave(_tpl_path(), items)
        return "Saved"
    if body.get("file"):
        info = media_info(str(body["file"]), want_graph=True)
        graph, src = info.get("graph"), body["file"]
    elif body.get("job"):
        hh = http(f"{COMFY}/history/{urllib.parse.quote(str(body['job']))}", timeout=5)
        it = (hh or {}).get(body["job"]) if isinstance(hh, dict) else None
        graph, src = (it or {}).get("prompt", [None, None, None])[2], "job " + str(body["job"])[:8]
    else:
        raise HikmaError("give a file or a job")
    if not graph:
        raise HikmaError("that result has no workflow saved inside it")
    d = comfy.describe_graph(graph)
    t = {
        "id": uuid.uuid4().hex[:8],
        "name": str(body.get("name") or _nice_name(d, src))[:80],
        "kind": d["kind"],
        "created": time.time(),
        "source": src,
        "graph": graph,
    }
    items.append(t)
    _jsave(_tpl_path(), items)
    events.log_event("action", f"Saved template {t['name']}", source)
    return f"Saved as template \u201c{t['name']}\u201d"


def _filled(graph: dict, body: dict) -> tuple[dict, list[str]]:
    """A template's workflow with a person's choices in it. Only what the form offers can be changed. Returns the
    workflow and the seeds that are to be drawn by chance."""
    g = json.loads(json.dumps(graph))
    f = fields(g)
    allowed = {x["key"]: x for name, group in f.items() if name != "numbers" for x in group}

    def put(key, val) -> None:
        if key not in allowed:
            raise HikmaError(f"{key} can't be changed in this template")
        nid, k = key.split(".", 1)
        g[nid]["inputs"][k] = val

    for key, val in (body.get("texts") or {}).items():
        put(key, str(val)[:20000])
    numbers = {x["key"]: x for x in f["numbers"]}
    for key, val in (body.get("numbers") or {}).items():
        x = numbers.get(key)
        if x is None:
            raise HikmaError(f"{key} can't be changed")
        v = float(val)
        if v < 0 or v > 100000:
            raise HikmaError(f"{x['label']} is out of range")
        for target, is_int in x["targets"]:
            nid, k = target.split(".", 1)
            g[nid]["inputs"][k] = int(v) if is_int else v
    for key, val in (body.get("images") or {}).items():
        if not re.fullmatch(r"[\w ()\-.\[\]/]{1,200}", str(val)) or ".." in str(val) or str(val).startswith("/"):
            raise HikmaError("bad image name")  # a name inside ComfyUI's input folder, never a path of its own
        put(key, str(val))
    seeds, drawn = body.get("seeds") or {}, []
    for s in f["seeds"]:
        v = seeds.get(s["key"], "random")
        if v == "random":
            drawn.append(s["key"])
        else:
            put(s["key"], int(v))
    return g, drawn


def _queue(graph: dict) -> dict:
    """Hand a workflow to ComfyUI; its answer names the job and its place in the queue."""
    r = http(COMFY + "/prompt", {"prompt": graph, "client_id": preview.CLIENT, **preview.extra()}, timeout=20)
    if isinstance(r, dict) and r.get("prompt_id"):
        return r
    detail = r.get("error", r) if isinstance(r, dict) else r
    nodes = r.get("node_errors") if isinstance(r, dict) else None
    raise HikmaError(f"ComfyUI refused the job: {json.dumps(detail)[:300]}" + (f" · {json.dumps(nodes)[:300]}" if nodes else ""))


def create(body, source="hikma") -> str:
    if not comfy.comfy().get("up"):
        raise HikmaError("ComfyUI is not running; start it on the System page or switch to Video mode")
    t = next((x for x in templates() if x["id"] == body.get("template")), None)
    if not t:
        raise HikmaError("choose a template")
    booking.check("Queuing a job", source)
    fits = jobmem.fit(_signature(t["graph"]), comfy.comfy_pid())
    if not fits["fits"] and not body.get("force"):
        raise HikmaError(memory_refusal(fits))
    g, drawn = _filled(t["graph"], body)
    count = max(1, min(int(body.get("count", 1)), 8))
    place = None
    for _ in range(count):
        for key in drawn:
            nid, k = key.split(".", 1)
            g[nid]["inputs"][k] = random.randrange(2**50)
        place = _queue(g).get("number")
    events.log_event("action", f"Queued {count} {t['kind']} job{'s' if count > 1 else ''} from template {t['name']}", source)
    return f"Queued {count} job{'s' if count > 1 else ''}" + (f" (position {place})" if count == 1 else "")


# ---------- jobs held for a calmer hour ----------

HELD_LATE = 6 * 3600  # a held job whose time passed while the computer was off still starts, up to this late
_held_lock = threading.Lock()


def _held_path() -> Path:
    return DATA / "held-jobs.json"


def held() -> list[dict]:
    return _jload(_held_path(), [])


def held_view() -> list[dict]:
    return [{k: h[k] for k in ("id", "title", "due", "added", "count")} for h in held()]


def due_time(at: str, now: float) -> float:
    """The next time the clock shows HH:MM, as a timestamp."""
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at or ""):
        raise HikmaError("the time must look like 07:30")
    lt = time.localtime(now)
    clock = lambda day: time.mktime((lt.tm_year, lt.tm_mon, day, int(at[:2]), int(at[3:]), 0, 0, 0, -1))
    due = clock(lt.tm_mday)
    return due if due > now + 30 else clock(lt.tm_mday + 1)  # tomorrow by the calendar: a day is not always 24 hours


def create_later(body, source="hikma", now=None) -> str:
    """Keep a Create request and queue it at a chosen time, for work that should not start in a risky hour."""
    now = now or time.time()
    t = next((x for x in templates() if x["id"] == body.get("template")), None)
    if not t:
        raise HikmaError("choose a template")
    due = due_time(str(body.get("at", "")), now)
    count = max(1, min(int(body.get("count", 1)), 8))
    keep = {k: body[k] for k in ("template", "texts", "numbers", "seeds", "images", "count") if k in body}
    with _held_lock:
        items = held()
        if len(items) >= 20:
            raise HikmaError("too many jobs are waiting already; cancel some first")
        item = {"id": uuid.uuid4().hex[:8], "title": t["name"], "due": due, "added": now, "count": count, "body": keep, "source": source}
        _jsave(_held_path(), [*items, item])
    when = time.strftime("%H:%M", time.localtime(due))
    events.log_event("action", f"Held {count} {t['kind']} job{'s' if count > 1 else ''} from template {t['name']} until {when}", source)
    return f"It will be queued at {when}"


def held_cancel(body, source="hikma") -> str:
    with _held_lock:
        items = held()
        it = next((h for h in items if h["id"] == body.get("id")), None)
        if not it:
            raise HikmaError("that job is no longer waiting")
        _jsave(_held_path(), [h for h in items if h["id"] != it["id"]])

    def back() -> str:
        if it["due"] <= time.time():
            raise HikmaError("its time has passed", "gone", "Queue it again on the Create page.")
        with _held_lock:
            _jsave(_held_path(), [*(h for h in held() if h["id"] != it["id"]), it])
        return f"It will be queued at {time.strftime('%H:%M', time.localtime(it['due']))}"

    undo.offer(f"cancelled the held job {it['title']}", back)
    events.log_event("action", f"Cancelled the held job from template {it['title']}", source)
    return "Cancelled"


def run_held(now=None, wait=False) -> None:
    """Sampler hook: queue the held jobs whose time has come. One that cannot start is reported, not retried."""
    now = now or time.time()
    if not any(h["due"] <= now for h in held()) or booking.standing():  # a held job waits for a booking to end
        return
    up = bool(comfy.comfy().get("up"))
    with _held_lock:
        items = held()
        late = [h for h in items if now - h["due"] > HELD_LATE]
        # after a power cut ComfyUI may start a little after Hikma: a job that is due waits for it, it is not lost
        ready = [h for h in items if h["due"] <= now and h not in late and up]
        if not late and not ready:
            return
        _jsave(_held_path(), [h for h in items if h not in late and h not in ready])
    for h in late:
        when = time.strftime("%H:%M", time.localtime(h["due"]))
        events.log_event("alert", f"A job held until {when} was not started: the computer was off for too long after that time", "detected")

    def queue(h) -> None:
        when = time.strftime("%H:%M", time.localtime(h["due"]))
        try:
            create(h["body"], f"held until {when}")
        except Exception as e:  # noqa: BLE001 - the person hears why a held job could not start
            events.log_event("alert", f"A job held until {when} could not start: {e}", "detected")

    for h in ready:  # each was taken out of the file above, so none is queued twice; and not on the sampler's own time
        t = threading.Thread(target=queue, args=(h,), daemon=True)
        t.start()
        if wait:  # the tests want the result before they look
            t.join()


def memory_refusal(fits: dict) -> str:
    gib = lambda n: f"{n / 2**30:.0f} GiB"
    short = f"That is {gib(-fits['left'])} short." if fits["left"] < 0 else f"That would leave only {gib(fits['left'])}."
    return (
        f"Not enough free memory: this template used up to {gib(fits['peak'])} before, ComfyUI holds {gib(fits['held'])} now and "
        f"{gib(fits['available'])} is free. {short} Unload the chat model to make room, or queue it anyway."
    )


def video_need() -> dict | None:
    """The most memory a video job has held here: among the video templates that have run, the finished jobs, and
    the remembered peaks of video workflows that tools queued themselves."""
    found = []  # a template's name says the most, so of equal peaks the first one found is named
    for t in templates():
        if t.get("kind", comfy.describe_graph(t["graph"])["kind"]) == "video":
            n = jobmem.need(_signature(t["graph"]))
            found.append(n and {"peak": n["peak"], "name": t["name"]})
    found.append(ledger.largest("video"))
    tools = max((p for sig, p in jobmem.peaks().items() if comfy.video_signature(sig)), default=0)
    found.append(tools and {"peak": tools, "name": "a tool's job"})
    return max((f for f in found if f), key=lambda f: f["peak"], default=None)


def video_plan() -> dict:
    """What switching to Video mode would do with the loaded chat model: it stays when the largest video job
    measured here fits beside it, and goes when that would not fit or when nothing has been measured yet."""
    live = [m for m in llm.models() or [] if m["status"] in LIVE_MODEL]
    if not live:
        return {"model": None, "unload": False, "text": "No chat model is loaded."}
    gib = lambda n: f"{n / 2**30:.0f} GiB"
    label, need = llm.model_label(live[0]["id"]), video_need()
    out = {"model": live[0]["id"], "label": label, "need": need and need["peak"], "name": need and need["name"]}
    if not need:
        return {**out, "unload": True, "text": f"No video job has been measured here yet, so {label} makes room to be safe."}
    r = jobmem.room(need["peak"], comfy.comfy_pid())
    out.update(available=r["available"], left=r["left"], unload=not r["fits"])
    seen = f"the largest video job measured here, {need['name']}, needed {gib(need['peak'])}"
    if r["fits"]:
        return {**out, "text": f"{label} can stay loaded: {seen} and {gib(r['available'])} is free beside it."}
    return {**out, "text": f"{label} has to make room: {seen} and only {gib(r['available'])} is free beside it."}


def job_fit(body, source="hikma") -> dict:
    """Whether this ComfyUI job would fit in memory now, from past runs of the same nodes and models (for tools
    that queue their own jobs and want to know whether the chat model can stay loaded)."""
    graph = body.get("graph")
    if not isinstance(graph, dict) or not graph:
        raise HikmaError("give the job as ComfyUI's API-format graph")
    return jobmem.fit(_signature(graph), comfy.comfy_pid())


def create_fit(template_id) -> dict:
    """Whether a job from this template fits in memory now (for the Create page, before queuing)."""
    t = next((x for x in templates() if x["id"] == template_id), None)
    if not t:
        raise HikmaError("choose a template")
    fits = jobmem.fit(_signature(t["graph"]), comfy.comfy_pid())
    return {**fits, "text": None if fits["fits"] else memory_refusal(fits)}


def comfy_upload(body, source="hikma") -> str:
    if not comfy.comfy().get("up"):
        raise HikmaError("ComfyUI is not running")
    name = re.sub(r"[^\w.\- ()]", "_", str(body.get("name") or "upload.png"))[:120]
    if not re.search(r"\.(png|jpe?g|webp)$", name, re.I):
        raise HikmaError("upload a PNG, JPEG or WebP image")
    try:
        data = base64.b64decode(body.get("data") or "", validate=True)
    except (ValueError, TypeError):
        raise HikmaError("the image could not be read") from None
    if not data or len(data) > 25 * 2**20:
        raise HikmaError("images up to 25 MB")
    if filetype.kind(data[:64]) != "picture":
        raise HikmaError("this file is not a PNG, JPEG or WebP image, whatever its name says")
    bnd = uuid.uuid4().hex
    payload = (
        (
            f'--{bnd}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
        ).encode()
        + data
        + f'\r\n--{bnd}\r\nContent-Disposition: form-data; name="type"\r\n\r\ninput\r\n--{bnd}--\r\n'.encode()
    )
    req = urllib.request.Request(COMFY + "/upload/image", data=payload, headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
    with ask_here(req, timeout=60) as r:
        res = json.loads(r.read())
    return (res.get("subfolder") + "/" if res.get("subfolder") else "") + res["name"]


_use = {"v": None, "dirty": False, "lock": threading.Lock(), "last_tick": None}


def _use_load() -> dict:
    if _use["v"] is None:
        _use["v"] = _jload(DATA / "usage.json", {"days": {}, "cursor": None, "ports": {}})
    return _use["v"]


def _day(ts=None) -> str:
    return datetime.fromtimestamp(ts or time.time()).strftime("%Y-%m-%d")


def _bucket(ts=None) -> dict:
    d = _use_load()["days"].setdefault(_day(ts), {})
    d.setdefault("chat", {})
    d.setdefault("jobs", {})
    d.setdefault("gpu_wh", 0.0)
    return d


def tick(status) -> None:
    """Sampler hook: add GPU energy for the time since the last sample."""
    now = time.time()
    last = _use["last_tick"]
    _use["last_tick"] = now
    if last is None or not 0 < now - last < 60:
        return
    w = (status["machine"].get("gpu") or {}).get("power")
    if not w:
        return
    with _use["lock"]:
        b = _bucket(now)
        b["gpu_wh"] = round(b["gpu_wh"] + w * (now - last) / 3600, 3)
        b["samples"] = b.get("samples", 0) + 1
        _use["dirty"] = True


def job_finished(job_id, status, took, step_of=False) -> None:
    """detect_changes hook: count a finished ComfyUI job by kind, and keep what it cost. `step_of`: a tool queued it."""
    kind, sig, label = "image", None, "ComfyUI job"
    try:
        hh = http(f"{COMFY}/history/{job_id}", timeout=5)
        g = (hh or {}).get(job_id, {}).get("prompt", [None, None, {}])[2]
        d = comfy.describe_graph(g)
        kind, label = d["kind"], _nice_name(d, "ComfyUI job")
        sig = _signature(g)
    except BAD_DATA:
        pass
    jobmem.finished(job_id, sig, status == "success", took)
    row = {"kind": "comfy", "name": ledger.short(sig), "label": label, "what": kind, "ok": status == "success", "took": took}
    ledger.finished("comfy:" + job_id, {**row, "step_of": bool(step_of)})
    with _use["lock"]:
        j = _bucket()["jobs"].setdefault(kind, {"n": 0, "secs": 0, "failed": 0})
        if status == "success":
            j["n"] += 1
            j["secs"] += int(took or 0)
        else:
            j["failed"] += 1
        _use["dirty"] = True


LINE = re.compile(r"^([\d.]+) \S+ \S+: \[(\d+)\].*\| task (\d+) \|\s*(.*)$")


def _scan_chat() -> None:
    """Read new chat-server log lines since the saved cursor and count finished requests per model."""
    st = _use_load()
    cmd = ["journalctl", "-u", CHAT_UNIT, "--no-pager", "-o", "short-unix", "--show-cursor"]
    cmd += ["--after-cursor", st["cursor"]] if st.get("cursor") else []
    rc, out = run(cmd, timeout=60)
    if rc not in (0, 1) or not out:
        return
    ports, n = st.setdefault("ports", {}), 0
    pend = st.setdefault("pending", {})
    for line in out.splitlines():
        if line.startswith("-- cursor: "):
            st["cursor"] = line[11:].strip()
            continue
        m = re.search(r"spawning server instance with name=(\S+) on port (\d+)", line)
        if m:
            ports[m.group(2)] = m.group(1)
            continue
        m = LINE.match(line)
        if not m:
            continue
        ts, port, task, rest = float(m.group(1)), m.group(2), m.group(3), m.group(4)
        key = f"{port}:{task}"
        if x := re.match(r"prompt eval time =\s*[\d.]+ ms /\s*(\d+) tokens", rest):
            pend[key] = {"in": int(x.group(1))}
        elif (x := re.match(r"eval time =\s*([\d.]+) ms /\s*(\d+) tokens", rest)) and key in pend:
            pend[key].update(out=int(x.group(2)), secs=float(x.group(1)) / 1000)
        elif rest.startswith("stop processing") and key in pend:
            it = pend.pop(key)
            model = ports.get(port, "unknown")
            c = _bucket(ts)["chat"].setdefault(model, {"req": 0, "in": 0, "out": 0, "secs": 0.0})
            c["req"] += 1
            c["in"] += it.get("in", 0)
            c["out"] += it.get("out", 0)
            c["secs"] = round(c["secs"] + it.get("secs", 0), 1)
            n += 1
    if len(pend) > 200:
        st["pending"] = dict(list(pend.items())[-50:])
    if n or out:
        _use["dirty"] = True


def _backfill_jobs() -> None:
    """Once: count earlier ComfyUI jobs from the activity log (duration from its text, kind from the file it names)."""
    st = _use_load()
    if st.get("jobs_backfilled"):
        return
    for e in events.events(3000):
        if e.get("kind") not in ("job_done", "job_failed") or e.get("source") != "detected":
            continue
        m = re.search(r"in (?:(\d+) min )?(\d+) s", e["text"])
        secs = (int(m.group(1) or 0) * 60 + int(m.group(2))) if m else 0
        f = re.search(r": (\S+)$", e["text"])
        kind = OUTPUT_TYPES.get(Path(f.group(1)).suffix.lower(), "image") if f else "image"
        j = _bucket(e["t"])["jobs"].setdefault(kind, {"n": 0, "secs": 0, "failed": 0})
        if e["kind"] == "job_done":
            j["n"] += 1
            j["secs"] += secs
        else:
            j["failed"] += 1
    st["jobs_backfilled"] = True
    _use["dirty"] = True


def save_usage() -> None:
    with _use["lock"]:
        if not _use["dirty"]:
            return
        days = _use_load()["days"]
        for k in sorted(days)[:-400]:
            del days[k]
        _jsave(DATA / "usage.json", _use_load())
        _use["dirty"] = False


def _usage_loop() -> None:
    time.sleep(5)
    while True:
        try:
            with _use["lock"]:
                _backfill_jobs()
                _scan_chat()
            save_usage()
        except Exception as e:  # noqa: BLE001 - the counter goes on
            log.error("usage", "the counter failed", e)
        time.sleep(60)


def stats(p) -> dict:
    n = max(7, min(int(p.get("days", 30)), 365))
    with _use["lock"]:
        days = json.loads(json.dumps(_use_load()["days"]))
    meta = llm.model_meta()
    today = datetime.now().date()
    rows = []
    for i in range(n - 1, -1, -1):
        d = datetime.fromordinal(today.toordinal() - i).strftime("%Y-%m-%d")
        b = days.get(d, {})
        chat, jobs = b.get("chat", {}), b.get("jobs", {})
        rows.append(
            {
                "day": d,
                "requests": sum(c["req"] for c in chat.values()),
                "tokens_in": sum(c["in"] for c in chat.values()),
                "tokens_out": sum(c["out"] for c in chat.values()),
                "jobs": sum(j["n"] for j in jobs.values()),
                "job_minutes": round(sum(j["secs"] for j in jobs.values()) / 60, 1),
                "failed": sum(j["failed"] for j in jobs.values()),
                "kwh": round(b.get("gpu_wh", 0) / 1000, 3),
                "energy_hours": round(b.get("samples", 0) * 5 / 3600, 1),
            }
        )
    per_model, per_kind = {}, {}
    for d, b in days.items():
        if d < rows[0]["day"]:
            continue
        for m, c in b.get("chat", {}).items():
            x = per_model.setdefault(m, {"model": m, "name": (meta.get(m) or {}).get("name") or m, "req": 0, "in": 0, "out": 0, "secs": 0})
            for k in ("req", "in", "out", "secs"):
                x[k] += c[k]
        for k, j in b.get("jobs", {}).items():
            x = per_kind.setdefault(k, {"kind": k, "n": 0, "secs": 0, "failed": 0})
            for kk in ("n", "secs", "failed"):
                x[kk] += j[kk]
    for x in per_model.values():
        x["tps"] = round(x["out"] / x["secs"], 1) if x["secs"] else None
    price = settings.settings().get("energy_price")
    return {
        "days": rows,
        "models": sorted(per_model.values(), key=lambda x: -x["out"]),
        "kinds": list(per_kind.values()),
        "speedtests": _jload(DATA / "speedtests.json", [])[-40:][::-1],
        "energy_price": price,
        "first_day": min(days) if days else None,
    }


def energy_price(body, source="hikma") -> str:
    v = body.get("price")
    s = settings.settings()
    if v in (None, ""):
        s.pop("energy_price", None)
    else:
        v = float(v)
        if not 0 <= v <= 10:
            raise HikmaError("price per kWh must be 0–10")
        s["energy_price"] = v
    store.write_json(settings.SETTINGS_FILE, s)
    return "Saved"


ACTIONS = {
    "speedtest": lambda b, src: speedtest(b, src),
    "output-delete": lambda b, src: output_delete(b, src),
    "model-picture": lambda b, src: model_picture(b),
    "template": lambda b, src: template_save(b, src),
    "create": lambda b, src: create(b, src),
    "create-later": lambda b, src: create_later(b, src),
    "held-cancel": lambda b, src: held_cancel(b, src),
    "comfy-upload": lambda b, src: comfy_upload(b, src),
    "energy-price": lambda b, src: energy_price(b, src),
    "job-fit": lambda b, src: job_fit(b, src),
}


GET = {
    "/api/gallery": lambda p: gallery(p),
    "/api/media-info": lambda p: media_info(p.get("f", "")),
    "/api/templates": lambda p: templates_view(),
    "/api/create-fit": lambda p: create_fit(p.get("template")),
    "/api/mode-plan": lambda p: video_plan(),
    "/api/held": lambda p: held_view(),
    "/api/stats": lambda p: stats(p),
    "/api/speedtests": lambda p: _jload(DATA / "speedtests.json", [])[::-1],
}
