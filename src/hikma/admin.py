"""Remote administration for the AI server: model inventory, Hugging Face downloads, removal,
system updates, reboot and cleanup. Long work runs as background tasks the dashboard can watch.

Root-only steps go through the root helper (see root/hikma-root), via `sudo -n`."""

import contextlib
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import uuid
from pathlib import Path
from typing import IO, Any

from . import comfy, events, levels, llm, log, outside, services, store, system
from .config import APT_LOG, CHAT_MODELS, COMFY_DIR, COMFY_MODELS, DATA, HELPER, LLAMA_DIR, SPEECH_UNIT, STAGING
from .util import BAD_DATA, NET_ERRORS, HikmaError, run

HF = "https://huggingface.co"


MODEL_EXT = (".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".onnx", ".sft")


SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,150}$")


def gb(n) -> str:
    return f"{(n or 0) / 1e9:.1f} GB"


_helper = {"t": 0, "ok": False}


def helper_ok() -> bool:
    if time.time() - _helper["t"] > 60:
        ok = os.path.exists(HELPER) and run(["sudo", "-n", HELPER, "status"], timeout=10)[0] == 0
        _helper.update(t=time.time(), ok=ok)
    return _helper["ok"]


def root(*args, timeout=120) -> str:
    if not os.path.exists(HELPER):
        raise HikmaError("the root helper is not installed yet: run  sudo bash root/install.sh  once from the Hikma folder")
    rc, out = run(["sudo", "-n", HELPER, *args], timeout=timeout)
    if rc != 0:
        why = (out.splitlines() or ["root helper failed"])[-1].removeprefix("error: ")
        if "staging folder" in why:  # the helper and Hikma name different folders: the setup check says which
            why += f" (Hikma stages files in {STAGING}; run  hikma doctor  to see the folder the root helper expects)"
        raise HikmaError(why)
    return out


TASKS = {}


_tlock = threading.Lock()


def task(kind, title, fn, *args) -> dict:
    """Run fn(t, *args) in a thread; t.update(...) / t.log(...) report progress."""
    tid = uuid.uuid4().hex[:10]
    t = {
        "id": tid,
        "kind": kind,
        "title": title,
        "status": "running",
        "started": time.time(),
        "ended": None,
        "progress": None,
        "detail": "",
        "log": [],
    }

    class T:
        def update(self, **kw) -> None:
            with _tlock:
                t.update(kw)

        def log(self, line) -> None:
            with _tlock:
                t["log"] = (t["log"] + [line])[-200:]

        cancelled = False
        thread: threading.Thread

    handle = T()
    t["_h"] = handle
    with _tlock:
        TASKS[tid] = t

    def runner() -> None:
        try:
            msg = fn(handle, *args)
            t.update(status="done", detail=msg or t["detail"], progress=100 if t["progress"] is not None else None)
            # long jobs count as jobs, so they reach the phone like finished videos do
            events.log_event(
                "job_done" if kind in ("download", "updates") else "action",
                f"{title}: {msg or 'done'}",
                t.get("source", "dashboard"),
                {"took": int(time.time() - t["started"])},
            )
        except Exception as e:  # noqa: BLE001 - a task ends as failed, whatever its reason
            t.update(status="cancelled" if handle.cancelled else "failed", detail=str(e))
            if not handle.cancelled:
                events.log_event(
                    "job_failed" if kind in ("download", "updates") else "error", f"{title} failed: {e}", t.get("source", "dashboard")
                )
        t["ended"] = time.time()
        if kind == "download":
            save_downloads()

    handle.thread = threading.Thread(target=runner, daemon=True)
    handle.thread.start()
    return t


def tasks_public() -> list[dict]:
    with _tlock:
        items = [{k: v for k, v in t.items() if k != "_h"} for t in TASKS.values()]
    # newest first; finished tasks older than a day drop off. Every unfinished task is listed, however many
    # there are: a long row of downloads must not hide the ones that are still waiting.
    items = sorted((t for t in items if not t["ended"] or time.time() - t["ended"] < 86400), key=lambda t: -t["started"])
    return [t for t in items if not t["ended"]] + [t for t in items if t["ended"]][:30]


def task_cancel(tid, source="hikma") -> str:
    t = TASKS.get(tid)
    if not t or t["status"] != "running":
        raise HikmaError("that task is not running")
    t["_h"].cancelled = True
    return "Cancelling…"


def task_clear(source="hikma", ids=None) -> str:
    """Take finished tasks off the list: the named ones, or all of them."""
    with _tlock:
        gone = [k for k, t in TASKS.items() if t["status"] != "running" and (ids is None or k in ids)]
        for tid in gone:
            del TASKS[tid]
    save_downloads()
    events.log_event("action", f"Cleared {len(gone)} finished task(s) from the list", source)
    return "Finished tasks cleared" if ids is None else f"{len(gone)} removed from the list"


_inv = {"t": 0, "v": None}


def _gguf_parts(path: str) -> list[str]:
    """Every file of a model that is split into parts, from the name of its first."""
    m = re.match(r"(.*)-\d{5}-of-(\d{5})\.gguf$", path)
    return [f"{m.group(1)}-{i:05d}-of-{m.group(2)}.gguf" for i in range(1, int(m.group(2)) + 1)] if m else [path]


def _preset_rows(listed: dict, used: dict[str, list]) -> list[dict]:
    """The chat models that are set up; `used` learns which files each of them needs."""
    rows = []
    for pid, kv in llm.model_meta().items():
        files = []
        for key, role in (("model", "model"), ("mmproj", "vision"), ("spec-draft-model", "draft"), ("lora", "lora")):
            for p in _gguf_parts(kv[key]) if kv.get(key) else []:
                rp = os.path.realpath(p)
                used.setdefault(rp, []).append(pid)
                files.append({"path": rp, "role": role})
        st = listed.get(pid)
        rows.append(
            {
                "id": pid,
                "name": kv.get("name") or pid,
                "quant": kv.get("quant"),
                "size": kv.get("size", 0),
                "ctx": kv.get("ctx-size"),
                "thinking": kv.get("reasoning-budget"),  # None: the model's own; "0": off; else a token limit
                "template": bool(kv.get("chat-template-file")),
                "files": files,
                "status": st["status"] if st else ("pending restart" if listed else "unknown"),
            }
        )
    return rows


def _file_row(p: Path, root: Path) -> dict | None:
    """A model file's place, size and age; None when it is gone, or a link to nothing."""
    try:
        st = p.stat()
    except OSError:
        return None
    return {"path": str(p), "rel": str(p.relative_to(root)), "size": st.st_size, "mtime": int(st.st_mtime)}


def _chat_files(used: dict[str, list]) -> list[dict]:
    files = []
    for p in sorted(CHAT_MODELS.rglob("*.gguf")) if CHAT_MODELS.is_dir() else []:
        if row := _file_row(p, CHAT_MODELS):
            rp = os.path.realpath(p)
            files.append({**row, "path": rp, "used_by": used.get(rp, [])})
    return files


def _comfy_folders() -> list[dict]:
    """The model folders of ComfyUI that hold something, their largest files first."""
    out = []
    for folder in sorted(x for x in COMFY_MODELS.iterdir() if x.is_dir()) if COMFY_MODELS.is_dir() else []:
        found = (p for p in folder.rglob("*") if p.suffix.lower() in MODEL_EXT and (p.is_file() or p.is_symlink()))
        items = [{**row, "link": p.is_symlink()} for p in found if (row := _file_row(p, COMFY_MODELS)) and row["size"] >= 1_000_000]
        if items:
            out.append({"folder": folder.name, "size": sum(i["size"] for i in items), "files": sorted(items, key=lambda i: -i["size"])})
    return out


def inventory(fresh=False) -> dict:
    if not fresh and time.time() - _inv["t"] < 20 and _inv["v"]:
        return _inv["v"]
    listed = {m["id"]: m for m in (llm.models() or [])}
    used: dict[str, list] = {}
    presets = _preset_rows(listed, used)
    _rc, unit = run(["systemctl", "cat", SPEECH_UNIT])
    for p in re.findall(r"(/\S+\.gguf)", unit or ""):
        used.setdefault(os.path.realpath(p), []).append("speech")
    du = system.disk()
    v = {
        "presets": presets,
        "chat_files": _chat_files(used),
        "comfy": _comfy_folders(),
        "comfy_folders": sorted(x.name for x in COMFY_MODELS.iterdir() if x.is_dir()) if COMFY_MODELS.is_dir() else [],
        "disk": {"total": du["total"], "free": du["free"]},
        "helper": helper_ok(),
        "router_presets": sorted(listed),
    }
    _inv.update(t=time.time(), v=v)
    return v


def chat_files_delete(paths, source="hikma") -> str:
    paths = [str(p) for p in paths]
    root("remove-files", *paths)
    _inv["t"] = 0
    events.log_event("action", f"Deleted chat model file{'s' if len(paths) > 1 else ''}: " + ", ".join(Path(p).name for p in paths), source)
    return f"Deleted {len(paths)} file{'s' if len(paths) > 1 else ''}"


def preset_remove(pid, delete_files=False, source="hikma") -> str:
    ms = {m["id"]: m for m in (llm.models() or [])}
    if pid in ms and ms[pid]["status"] in ("loaded", "loading"):
        raise HikmaError(f"{llm.model_label(pid)} is loaded; unload it first")
    inv = inventory(fresh=True)
    pr = next((p for p in inv["presets"] if p["id"] == pid), None)
    if not pr:
        raise HikmaError(f"no chat model called {pid}")
    label = llm.model_label(pid)
    root("preset-remove", pid)
    llm._model_meta.clear()
    services._detail_cache.clear()
    msg = f"Removed {label} from the chat server's list"
    if delete_files:
        others = {f["path"] for p in inv["presets"] if p["id"] != pid for f in p["files"]}
        mine = [f["path"] for f in pr["files"] if f["path"] not in others]
        if mine:
            root("remove-files", *mine)
            msg += f" and deleted {len(mine)} file{'s' if len(mine) > 1 else ''}"
    _inv["t"] = 0
    events.log_event("action", msg, source)
    return msg + ". Restart the chat server to apply."


PRESET_EXTRA = ("lora", "spec-type", "spec-draft-n-max", "spec-draft-ngl", "reasoning-budget")


def root_only(path: str) -> bool:
    """Whether only root can change this program, and put another in its place. It runs as root, so it must be so."""
    try:
        found = [os.stat(p) for p in (path, os.path.dirname(os.path.realpath(path)))]
    except OSError:
        return False
    return all(s.st_uid == 0 and not s.st_mode & 0o022 for s in found)


SETTINGS_HELPER = 4  # the root helper version that can change a preset and install a chat template
TEMPLATE_MAX = 256 * 1024


def preset_add(pid, model, mmproj=None, draft=None, ctx=None, source="hikma", extra=None) -> str:
    args = [pid, f"model={model}"]
    for k, v in (extra or {}).items():  # checked again by the root helper
        if k not in PRESET_EXTRA:
            raise HikmaError(f"{k} is not an allowed setting")
        args.append(f"{k}={v}")
    if mmproj:
        args.append(f"mmproj={mmproj}")
    if draft:
        args.append(f"spec-draft-model={draft}")
    if ctx:
        args.append(f"ctx-size={int(ctx)}")
    root("preset-add", *args)
    llm._model_meta.clear()
    services._detail_cache.clear()
    _inv["t"] = 0
    events.log_event("action", f"Added chat model {pid} ({Path(model).name})", source)
    return f"Added {pid}. Restart the chat server to use it."


def helper_version() -> int:
    rc, out = run(["sudo", "-n", HELPER, "status"], timeout=10) if os.path.exists(HELPER) else (1, "")
    last = (out.split() or ["0"])[-1]
    return int(last) if rc == 0 and last.isdigit() else 0


def preset_changes(body: dict) -> tuple[list[str], str | None, list[str]]:
    """What a settings form asks for, as (helper arguments, new chat template or None, plain-words summary).
    A key that is absent stays as it is; an empty one goes back to the model's own."""
    args, said, template = [], [], None
    if "ctx" in body:
        ctx = body["ctx"]
        if ctx in (None, "", 0):
            args.append("ctx-size=")
            said.append("context: the model's own")
        else:
            if not str(ctx).isdigit() or not 1024 <= int(ctx) <= 1048576:
                raise HikmaError("context length must be 1024 to 1048576 tokens")
            args.append(f"ctx-size={int(ctx)}")
            said.append(f"context {int(ctx)}")
    if "thinking" in body:
        th = body["thinking"]
        if th in (None, "", "default"):
            args.append("reasoning-budget=")
            said.append("thinking: the model's own")
        elif th == "off" or str(th) == "0":
            args.append("reasoning-budget=0")
            said.append("thinking off")
        else:
            if not str(th).isdigit() or not 1 <= int(th) <= 1000000:
                raise HikmaError("the thinking limit must be 1 to 1000000 tokens, 'off' or 'default'")
            args.append(f"reasoning-budget={int(th)}")
            said.append(f"thinking limited to {int(th)} tokens")
    if "lora" in body:
        lora = body["lora"] or ""
        args.append(f"lora={lora}")
        said.append(f"LoRA {Path(lora).name}" if lora else "no LoRA")
    if "template" in body:
        text = body["template"] or ""
        if not isinstance(text, str) or len(text.encode()) > TEMPLATE_MAX or "\0" in text:
            raise HikmaError(f"a chat template must be plain text of at most {TEMPLATE_MAX // 1024} KB")
        if text.strip():
            template = text
            said.append("its own chat template")
        else:
            args.append("chat-template-file=")
            said.append("the model's built-in chat template")
    if not said:
        raise HikmaError("nothing to change")
    return args, template, said


def preset_set(pid, body, source="hikma") -> str:
    """Change a chat model's context length, thinking limit, LoRA or chat template."""
    if not any(p["id"] == pid for p in inventory(fresh=True)["presets"]):
        raise HikmaError(f"no chat model named {pid}")
    args, template, said = preset_changes(body)
    if helper_version() < SETTINGS_HELPER:
        raise HikmaError("the root helper is older than this version of Hikma: run  sudo bash root/install.sh  once from the Hikma folder")
    if template is not None:
        STAGING.mkdir(parents=True, exist_ok=True)
        staged = STAGING / f"{pid}.template.jinja"
        staged.write_text(template)
        try:
            dest = root("install-template", str(staged), pid).strip().splitlines()[-1]
        finally:
            staged.unlink(missing_ok=True)
        args.append(f"chat-template-file={dest}")
    root("preset-set", pid, *args)
    llm._model_meta.clear()
    services._detail_cache.clear()
    _inv["t"] = 0
    events.log_event("action", f"Changed chat model {pid}: {', '.join(said)}", source)
    return f"Changed {pid}: {', '.join(said)}. Restart the chat server to apply."


def preset_template(pid) -> dict:
    """The chat template a preset uses in place of the model's built-in one, for the settings form."""
    path = llm.model_meta().get(pid or "", {}).get("chat-template-file")
    if not path:
        return {"id": pid, "text": ""}
    try:
        return {"id": pid, "text": Path(path).read_text()[:TEMPLATE_MAX]}
    except OSError as e:
        raise HikmaError(f"could not read the chat template: {e}") from e


def comfy_delete(paths, source="hikma") -> str:
    done = []
    for p in paths:
        p = Path(p)
        parent = Path(os.path.realpath(p.parent))
        if not parent.is_relative_to(COMFY_MODELS.resolve()) or p.suffix.lower() not in MODEL_EXT:
            raise HikmaError(f"{p} is not a ComfyUI model file")
        if not (p.is_file() or p.is_symlink()):
            raise HikmaError(f"{p.name} does not exist")
    for p in map(Path, paths):
        p.unlink()  # a symlink is removed, not what it points to
        done.append(p.name)
    _inv["t"] = 0
    events.log_event("action", "Deleted ComfyUI model file" + ("s" if len(done) > 1 else "") + ": " + ", ".join(done), source)
    return f"Deleted {len(done)} file{'s' if len(done) > 1 else ''}"


def hf_headers() -> dict:
    h = {"User-Agent": "hikma"}
    tok = Path.home() / ".cache/huggingface/token"
    if tok.exists():
        h["Authorization"] = "Bearer " + tok.read_text().strip()
    return h


def hf_get(url, timeout=20) -> Any:
    try:
        with outside.ask(url, hf_headers(), timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise HikmaError(
            f"Hugging Face answered {e.code}" + (" (this model needs a login or accepted terms)" if e.code in (401, 403) else "")
        ) from None
    except NET_ERRORS as e:
        raise HikmaError(f"could not reach Hugging Face: {e}") from None


def hf_search(q, kind="gguf", limit=24) -> list:
    q = (q or "").strip()[:100]
    if not q:
        return []
    params = {"search": q, "sort": "downloads", "direction": "-1", "limit": str(limit), "full": "false"}
    if kind == "gguf":
        params["filter"] = "gguf"
    res = hf_get(f"{HF}/api/models?" + urllib.parse.urlencode(params))
    return [
        {
            "id": m["id"],
            "downloads": m.get("downloads"),
            "likes": m.get("likes"),
            "updated": (m.get("lastModified") or "")[:10],
            "tags": [
                t
                for t in (m.get("tags") or [])
                if t in ("gguf", "text-generation", "image-text-to-text", "text-to-image", "text-to-video", "image-to-video", "diffusers")
            ][:4],
            "gated": bool(m.get("gated")),
        }
        for m in res
    ]


def hf_files(repo, get=None) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]*/[\w.-]+", repo or "", re.ASCII):
        raise HikmaError("repository must look like owner/name")
    url = f"{HF}/api/models/{repo}/tree/main?recursive=true"
    tree = get(url) if get else hf_get(url, timeout=30)
    files = [
        {"path": f["path"], "size": f.get("size", 0), "sha256": (f.get("lfs") or {}).get("oid")}
        for f in tree
        if f.get("type") == "file" and f["path"].lower().endswith(MODEL_EXT)
    ]
    # group split GGUFs (name-00001-of-00003.gguf) into one choice
    groups, seen = [], set()
    for f in sorted(files, key=lambda x: x["path"]):
        m = re.match(r"(.*)-(\d{5})-of-(\d{5})\.gguf$", f["path"])
        key = m.group(1) if m else f["path"]
        if key in seen:
            continue
        seen.add(key)
        members = [x for x in files if re.match(re.escape(key) + r"-\d{5}-of-\d{5}\.gguf$", x["path"])] if m else [f]
        name = Path(key).name
        role = file_role(name)
        size = sum(x["size"] for x in members)
        groups.append(
            {
                "key": key,
                "name": name,
                "files": members,
                "size": size,
                "parts": len(members),
                "role": role,
                "gguf": key.lower().endswith(".gguf") or bool(m),
                "fit": fit(size) if role == "model" else None,
            }
        )
    return {"repo": repo, "groups": groups}


def fit(size: int, gpu_total: int | None = None) -> str:
    """Rough fit of a model file in GPU memory: weights + ~10% + 6 GiB for context and buffers.
    "fits", "tight" (works with a short context and nothing else loaded) or "too big"."""
    total = gpu_total if gpu_total is not None else ((system.machine().get("gpu") or {}).get("mem_total") or 0)
    if not total:
        return "unknown"
    need = size * 1.1 + 6 * 2**30
    return "fits" if need <= total * 0.85 else "tight" if size * 1.05 + 2 * 2**30 <= total else "too big"


def file_role(name: str) -> str:
    """What a model file is for: "vision" (an mmproj projector, wherever the word sits in the name), "draft" or "model"."""
    low = Path(name).name.lower()
    if re.search(r"(^|[-_.])mmproj([-_.]|$)", low):
        return "vision"
    return "draft" if re.match(r"^(mtp|dflash|dspark|draft)[-_]", low) else "model"


def preset_files(installed: list[str]) -> tuple[str | None, str | None, str | None]:
    """From the files of one download: the main model (the first part of a split one), the vision file and the draft."""
    by_role = {"model": [], "vision": [], "draft": []}
    for p in installed:
        by_role[file_role(p)].append(p)
    models = by_role["model"]
    main = next((p for p in models if re.search(r"-00001-of-\d{5}\.gguf$", p)), None) or next(iter(models), None)
    return main, next(iter(by_role["vision"]), None), next(iter(by_role["draft"]), None)


DL_FILE = None  # set in load_downloads


def load_downloads() -> None:
    global DL_FILE
    DL_FILE = DATA / "downloads.json"
    try:
        for t in store.read_json(DL_FILE, []):
            if t["status"] == "running":
                # the dashboard stopped mid-download (restart, update, power cut): start() picks it up again
                t["status"], t["detail"], t["interrupted"] = "failed", "stopped by a restart", True
            t["_h"] = None
            TASKS[t["id"]] = t
    except BAD_DATA as e:
        log.warning("downloads", "the list of earlier downloads could not be read", e)


def resume_body(t: dict) -> dict | None:
    """What download_start needs to pick an interrupted download up again (None if it can't)."""
    if t.get("body"):
        return dict(t["body"])
    if t.get("repo") and t.get("files") and t.get("target"):  # saved by an older version
        return {"repo": t["repo"], "files": list(t["files"]), "target": t["target"]}
    return None


RESUME_WAITS = (30, 60, 120, 240, 300, 300, 300, 300)  # seconds between tries: about 27 minutes in all


def resume_interrupted(delay: float = 15, waits: tuple = RESUME_WAITS) -> None:
    """Start downloads that were running when the dashboard stopped. Partial files are kept in the
    staging folder, so each continues where it stopped and is checked against its checksum as usual.

    After a power cut the router is starting too, so the internet may be away for minutes: a download that
    cannot reach Hugging Face stays marked and is tried again, also by the next start of the dashboard."""

    def work() -> None:
        time.sleep(delay)  # let the network and Tailscale come up after a reboot
        for wait in (*waits, None):
            offline = False
            for t in [x for x in list(TASKS.values()) if x.get("interrupted") and x["kind"] == "download"]:
                body = resume_body(t)
                t["interrupted"] = False
                if not body:
                    levels.went_on(lost=1)
                    continue
                try:
                    download_start(body, "restart")
                    t["detail"] = "stopped by a restart; resumed as a new task"
                    levels.went_on(kept=1)
                except HikmaError as e:
                    if str(e).startswith("could not reach") and wait is not None:
                        t["interrupted"], offline = True, True
                        t["detail"] = "stopped by a restart; waiting for the internet to come back"
                    else:
                        t["detail"] = f"stopped by a restart; could not resume: {e}"
                        levels.went_on(lost=1)
            save_downloads()
            if not offline or wait is None:
                break
            time.sleep(wait)

    threading.Thread(target=work, daemon=True).start()


def start() -> None:
    """Background work of the dashboard service (never run by a CLI call)."""
    load_downloads()  # without this nothing is saved either: DL_FILE is set here
    resume_interrupted()


def save_downloads() -> None:
    if DL_FILE is None:
        return
    with _tlock:
        items = [{k: v for k, v in t.items() if k != "_h"} for t in TASKS.values() if t["kind"] == "download"]
    try:
        # every download that is not finished is kept, so it resumes after a restart; of the finished, the newest 30
        open_ = [t for t in items if t["status"] == "running" or t.get("interrupted")]
        store.write_json(DL_FILE, open_ + [t for t in items if t not in open_][-30:])
    except OSError as e:
        log.warning("downloads", "the list of downloads could not be saved", e)


def download_start(body, source="hikma") -> str:
    repo, files = body.get("repo"), body.get("files") or []
    target = body.get("target")  # "chat" or "comfy:<folder>"
    if not files or not isinstance(files, list):
        raise HikmaError("choose at least one file")
    info = {f["path"]: f for f in [x for g in hf_files(repo)["groups"] for x in g["files"]]}
    chosen = []
    for p in files:
        if p not in info:
            raise HikmaError(f"{p} is not a model file in {repo}")
        if not SAFE_NAME.fullmatch(Path(p).name):
            raise HikmaError(f"unusual file name: {p}")
        chosen.append(info[p])
    if target == "chat":
        subdir = body.get("folder") or re.sub(r"[^A-Za-z0-9._-]", "-", repo.split("/")[1])[:60]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", subdir):
            raise HikmaError("bad folder name")
        if not all(f["path"].lower().endswith(".gguf") for f in chosen):
            raise HikmaError("the chat server only runs .gguf files")
        if not helper_ok():
            raise HikmaError("the root helper is not installed yet: run  sudo bash root/install.sh  once from the Hikma folder")
        for f in chosen:
            if (CHAT_MODELS / subdir / Path(f["path"]).name).exists():
                raise HikmaError(f"{Path(f['path']).name} is already installed")
    elif isinstance(target, str) and target.startswith("comfy:"):
        folder = target.split(":", 1)[1]
        if not (COMFY_MODELS / folder).is_dir() or "/" in folder or folder.startswith("."):
            raise HikmaError("unknown ComfyUI folder")
        subdir = folder
    else:
        raise HikmaError("target must be chat or comfy:<folder>")
    need = sum(f["size"] for f in chosen)
    free = shutil.disk_usage(STAGING.parent if STAGING.parent.exists() else Path.home()).free
    if need + 20e9 > free:
        raise HikmaError(f"not enough disk space: needs {gb(need)}, {gb(free)} free (keeping 20 GB spare)")
    preset = body.get("preset") or None
    if preset and not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,47}", str(preset.get("id", ""))):
        raise HikmaError("preset name: lowercase letters, digits, . _ -")
    title = f"Download {repo.split('/')[1]}" + (f" · {Path(chosen[0]['path']).name}" if len(chosen) == 1 else f" · {len(chosen)} files")
    t = task("download", title, _download, repo, chosen, target, subdir, preset)
    t.update(
        repo=repo,
        target=target,
        size=need,
        source=source,
        files=[f["path"] for f in chosen],
        body={k: body[k] for k in ("repo", "files", "target", "folder", "preset") if body.get(k)},
    )
    events.log_event("action", f"Started downloading {', '.join(Path(f['path']).name for f in chosen)[:160]} from {repo}", source)
    save_downloads()
    return f"Download started ({gb(need)})"


def _download(t, repo, files, target, subdir, preset) -> str:
    what = "|".join([repo, *(f["path"] for f in files)])
    job = STAGING / ("dl-" + hashlib.sha1(what.encode(), usedforsecurity=False).hexdigest()[:12])
    job.mkdir(parents=True, exist_ok=True)
    lock = lock_job(job)  # held until this function returns
    try:
        return _download_locked(t, repo, files, target, subdir, preset, job)
    finally:
        lock.close()
        with contextlib.suppress(OSError):
            (job / ".lock").unlink()
            job.rmdir()  # only succeeds when nothing partial is left


def lock_job(job: Path) -> IO[str]:
    """An exclusive lock on one download's staging folder, so two processes never write the same partial file."""
    f = open(job / ".lock", "w")  # noqa: SIM115 - the open file is the lock
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise HikmaError("this download is already running") from None
    return f


KEPT = "the partial file is kept, so starting again resumes"
DOWNLOAD_TRIES = 30  # in a row, without a single byte in between


class _Part:
    """The unfinished file of a download: how much of it is there, and the checksum of that much."""

    def __init__(self, path: Path) -> None:
        self.path, self.have, self.sha = path, 0, hashlib.sha256()
        if path.exists():
            with open(path, "rb") as fh:  # to resume, what is already there is read once
                while chunk := fh.read(8 << 20):
                    self.sha.update(chunk)
            self.have = path.stat().st_size

    def add(self, out, chunk: bytes) -> None:
        out.write(chunk)
        self.sha.update(chunk)
        self.have += len(chunk)

    def start_over(self, out) -> None:
        out.truncate(0)
        self.have, self.sha = 0, hashlib.sha256()


def _stream(t, r, out, part: _Part, f: dict, before: int, total: int) -> int:
    """Copy one answer of the server into the partial file, saying how far it is. Returns the bytes copied."""
    name, t0, b0 = Path(f["path"]).name, time.time(), part.have
    while True:
        if t.cancelled:
            raise HikmaError(f"cancelled; {KEPT}")
        chunk = r.read(4 << 20)
        if not chunk:
            return part.have - b0
        part.add(out, chunk)
        el = time.time() - t0
        speed = (part.have - b0) / el if el > 1 else None
        left = (total - before - part.have) / speed if speed else None
        t.update(
            progress=round((before + part.have) / total * 100, 1),
            detail=f"{name}: {gb(part.have)} of {gb(f['size'])}"
            + (f" · {gb(speed)}/s" if speed else "")
            + (f" · about {int(left // 60)} min left" if left else ""),
            speed=speed,
            done_bytes=before + part.have,
        )


def _fetch(t, repo: str, f: dict, part: _Part, before: int, total: int) -> None:
    """Fill the partial file, going on after dropped connections."""
    name, tries = Path(f["path"]).name, 0
    url = f"{HF}/{repo}/resolve/main/{urllib.parse.quote(f['path'])}"
    while part.have < f["size"]:
        tries += 1
        start = part.have
        try:
            headers = {**hf_headers(), **({"Range": f"bytes={start}-"} if start else {})}
            with outside.ask(url, headers, timeout=60) as r, open(part.path, "ab" if start else "wb") as out:
                if start and r.status != 206:  # the server sends the whole file again
                    part.start_over(out)
                    start = 0
                _stream(t, r, out, part, f, before, total)
        except (OSError, http.client.HTTPException) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404):
                raise HikmaError(f"{name}: the server refused the download ({e.code})") from None
            tries = 1 if part.have > start else tries
            if tries >= DOWNLOAD_TRIES:
                raise HikmaError(f"{name}: the connection kept failing ({e}); {KEPT}") from None
            t.update(detail=f"{name}: connection dropped at {gb(part.have)}, retrying ({tries})…")
            time.sleep(min(60, 5 * tries))
            continue
        tries = 1 if part.have > start else tries
        if part.have < f["size"] and tries >= DOWNLOAD_TRIES:
            raise HikmaError(f"{name} stopped early ({part.have} of {f['size']} bytes); {KEPT}")


def _get_file(t, repo: str, f: dict, job: Path, before: int, total: int) -> None:
    """One file of a download, whole and checked, under its own name in the job's folder."""
    name = Path(f["path"]).name
    final = job / name
    if final.exists() and final.stat().st_size == f["size"]:
        return  # it was checked before it got this name
    part = _Part(job / (name + ".part"))
    _fetch(t, repo, f, part, before, total)
    if f.get("sha256"):
        t.update(detail=f"Checking {name}…")
        if part.sha.hexdigest() != f["sha256"]:
            part.path.unlink(missing_ok=True)
            raise HikmaError(f"{name} failed its checksum and was deleted; start again")
    elif part.have != f["size"]:
        raise HikmaError(f"{name} is incomplete ({part.have} of {f['size']} bytes)")
    part.path.rename(final)


def _install_files(t, files: list[dict], target: str, subdir: str, job: Path) -> list[str]:
    installed = []
    for f in files:
        name = Path(f["path"]).name
        if target == "chat":
            t.update(detail=f"Installing {name}…")
            installed.append(root("install-model", str(job / name), subdir, timeout=600).splitlines()[-1])
            continue
        dest = COMFY_MODELS / subdir / name
        if dest.exists():
            raise HikmaError(f"{dest} already exists")
        os.replace(job / name, dest)
        installed.append(str(dest))
    return installed


def _download_locked(t, repo, files, target, subdir, preset, job) -> str:
    total, before = sum(f["size"] for f in files), 0
    for f in files:
        _get_file(t, repo, f, job, before, total)
        before += f["size"]
        t.log(f"{Path(f['path']).name}: downloaded and verified")
    installed = _install_files(t, files, target, subdir, job)
    try:
        job.rmdir()
    except OSError:
        pass
    _inv["t"] = 0
    from . import newer  # imported here: that module imports this one

    with contextlib.suppress(OSError, *BAD_DATA):  # where each file came from, for the check for newer models
        newer.record_download(repo, files, [os.path.realpath(p) if target == "chat" else p for p in installed])
    msg = f"installed {len(installed)} file{'s' if len(installed) > 1 else ''}"
    if target == "chat" and preset:
        main, mm, dr = preset_files(installed)
        if main:
            preset_add(preset["id"], main, mm, dr, preset.get("ctx"), source="dashboard")
            msg += f", added as chat model '{preset['id']}' (restart the chat server to use it)"
    return msg


_updates = {"checked": None, "items": [], "reboot": False}


def system_info() -> dict:
    def ver(cmd) -> str | None:
        rc, out = run(cmd, timeout=10)
        return out.strip().splitlines()[0] if rc == 0 and out.strip() else None

    rc, osr = run(["cat", "/etc/os-release"])
    pretty = (re.search(r'PRETTY_NAME="([^"]+)"', osr or "") or [None, None])[1]
    rc, img = run(["docker", "inspect", "-f", '{{index .Config.Labels "org.opencontainers.image.version"}}', "open-webui"], timeout=10)
    _updates["reboot"] = os.path.exists("/var/run/reboot-required")
    return {
        "os": pretty,
        "kernel": os.uname().release,
        "llama": os.path.basename(os.path.realpath(LLAMA_DIR)),
        "comfyui": ver(["git", "-C", str(COMFY_DIR), "describe", "--tags", "--always"]),
        "openwebui": img.strip() if rc == 0 else None,
        "docker": ver(["docker", "version", "--format", "{{.Server.Version}}"]),
        "helper": helper_ok(),
        "updates": _updates,
        "tasks": tasks_public(),
    }


def updates_check(source="hikma") -> str:
    def work(t) -> str:
        t.update(detail="Refreshing package lists…")
        out = root("apt-update", timeout=600)
        items = []
        for line in out.splitlines():
            m = re.match(r"(\S+)/\S+\s+(\S+)\s+\S+\s+\[upgradable from: (\S+)\]", line)
            if m:
                items.append({"name": m.group(1), "new": m.group(2), "old": m.group(3)})
        _updates.update(checked=time.time(), items=items)
        return f"{len(items)} update{'s' if len(items) != 1 else ''} available"

    t = task("updates", "Check for system updates", work)
    t["source"] = source
    return "Checking for updates…"


def updates_install(source="hikma") -> str:
    if any(x["kind"] == "updates" and x["status"] == "running" for x in TASKS.values()):
        raise HikmaError("an update task is already running")

    def work(t) -> str:
        log = APT_LOG
        start = log.stat().st_size if log.exists() else 0
        th = threading.Thread(target=lambda: t.update(result=root("apt-upgrade", timeout=7200)), daemon=True)
        th.start()
        while th.is_alive():
            time.sleep(2)
            try:
                with open(log, "rb") as f:
                    f.seek(start)
                    lines = f.read().decode(errors="replace").splitlines()
                if lines:
                    t.update(detail=lines[-1][:200], log=lines[-200:])
            except OSError:
                pass
        th.join()
        _updates.update(checked=None, items=[])
        _updates["reboot"] = os.path.exists("/var/run/reboot-required")
        return "updates installed" + ("; a restart is needed to finish" if _updates["reboot"] else "")

    t = task("updates", "Install system updates", work)
    t["source"] = source
    events.log_event("action", "Started installing system updates", source)
    return "Installing updates…"


def reboot(body, source="hikma") -> str:
    if (body or {}).get("confirm") != "restart":
        raise HikmaError('type "restart" to confirm')
    from . import booking, status  # here: both need this module's tasks

    booking.check("Restarting the computer", source)
    c = comfy.comfy()
    if c.get("running") and not body.get("force"):
        raise HikmaError("a ComfyUI job is running; wait for it, or stop it first")
    live = (status.cached_status().get("tools") or {}).get("running") or []
    if live and not body.get("force"):
        raise HikmaError(f"{live[0].get('label') or 'a tool'} is running; wait for it, or stop it first")
    if any(t["status"] == "running" and t["kind"] in ("updates", "download") for t in TASKS.values()) and not body.get("force"):
        raise HikmaError("an update or download is still running")
    events.log_event("action", "Restarted the computer", source)
    root("reboot")
    return "Restarting now. The dashboard will be back in about a minute."


def cleanup(kind, source="hikma") -> str:
    if kind == "docker":
        _rc, out = run(["docker", "image", "prune", "-f"], timeout=300)
        _rc2, out2 = run(["docker", "builder", "prune", "-f"], timeout=300)
        got = re.findall(r"Total reclaimed space: (\S+)", out + "\n" + out2)
        msg = "Docker cleaned up" + (f": freed {' + '.join(got)}" if got else "")
    elif kind == "journal":
        root("journal-vacuum", timeout=120)
        msg = "System log trimmed to 1 GB"
    elif kind == "comfy-temp":
        tmp = COMFY_DIR / "temp"
        n = 0
        if tmp.is_dir():
            for p in tmp.iterdir():
                if p.is_file():
                    n += p.stat().st_size
                    p.unlink()
        msg = f"ComfyUI temp folder emptied ({gb(n)})"
    elif kind == "staging":
        if any(t["kind"] == "download" and t["status"] == "running" for t in TASKS.values()):
            raise HikmaError("a download is running")
        n = sum(p.stat().st_size for p in STAGING.rglob("*") if p.is_file()) if STAGING.exists() else 0
        if STAGING.exists():
            shutil.rmtree(STAGING)
        STAGING.mkdir(parents=True, exist_ok=True)
        msg = f"Partial downloads removed ({gb(n)})"
    else:
        raise HikmaError("unknown cleanup")
    events.log_event("action", msg, source)
    return msg


def staging_size() -> int:
    """Bytes waiting in the staging folder: unfinished downloads and files that were never installed."""
    try:
        return sum(f.stat().st_size for f in STAGING.rglob("*") if f.is_file()) if STAGING.exists() else 0
    except OSError:  # a download finished and moved its file while we looked
        return 0


def cleanup_sizes() -> dict:
    def size(p) -> int:
        return sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file()) if Path(p).exists() else 0

    _rc, out = run(["journalctl", "--disk-usage"], timeout=10)
    j = re.search(r"take up ([\d.]+\s*\w+)", out or "")
    return {"comfy-temp": size(COMFY_DIR / "temp"), "staging": size(STAGING), "journal": j.group(1) if j else None}


ACTIONS = {
    "download": lambda b, src: download_start(b, src),
    "task-cancel": lambda b, src: task_cancel(str(b.get("id")), src),
    "task-clear": lambda b, src: task_clear(src, [str(x) for x in b["ids"]] if isinstance(b.get("ids"), list) else None),
    "chat-files-delete": lambda b, src: chat_files_delete(b.get("paths") or [], src),
    "preset-remove": lambda b, src: preset_remove(str(b.get("id")), bool(b.get("delete_files")), src),
    "preset-add": lambda b, src: preset_add(
        str(b.get("id")), b["model"], b.get("mmproj"), b.get("draft"), b.get("ctx"), src, b.get("extra")
    ),
    "preset-set": lambda b, src: preset_set(str(b.get("id")), {k: b[k] for k in ("ctx", "thinking", "lora", "template") if k in b}, src),
    "comfy-model-delete": lambda b, src: comfy_delete(b.get("paths") or [], src),
    "updates-check": lambda b, src: updates_check(src),
    "updates-install": lambda b, src: updates_install(src),
    "reboot": lambda b, src: reboot(b, src),
    "cleanup": lambda b, src: cleanup(str(b.get("kind")), src),
}


GET = {
    "/api/inventory": lambda p: inventory(fresh=p.get("fresh") == "1"),
    "/api/hf/search": lambda p: hf_search(p.get("q"), p.get("kind", "gguf")),
    "/api/hf/files": lambda p: hf_files(p.get("repo")),
    "/api/system": lambda p: {**system_info(), "cleanup": cleanup_sizes()},
    "/api/tasks": lambda p: tasks_public(),
    "/api/preset-template": lambda p: preset_template(p.get("id")),
}
