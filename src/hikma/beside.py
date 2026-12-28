"""Side by side: the same prompts to two chat models, and the owner's pick for each answer.

A list of newer models cannot say which one is better for the person who uses them. This measures it on their own
questions: the first model answers every prompt, then the second answers the same prompts, and the page shows each
pair of answers next to each other with its speed. The pick ("this one", "no difference") is kept, so a run ends in
a count: "you preferred the new one in 4 of 6".

The chat server holds one model at a time, so a run loads each model in turn and, at the end, puts back what was
loaded before. It takes the GPU for a few minutes, so it is refused while the GPU is booked, a ComfyUI job runs or
a chat request is being answered, and when a model would not fit in memory. Prompts and answers stay in the data
folder; the activity log gets the models' names and the count, never the text."""

from __future__ import annotations

import random
import threading
import time
import uuid
from collections.abc import Mapping, Sequence

from . import admin, booking, comfy, events, llm, store, undo
from .config import DATA, LLAMA
from .util import HikmaError, http

FILE = DATA / "side-by-side.json"  # {"prompts": [text], "runs": [run]}
RUNS = 20  # runs kept
PROMPTS = 12
PROMPT_CHARS = 4000
ANSWER_CHARS = 20000
LOAD_WAIT = 300  # seconds a model may take to load
PICKS = ("a", "b", "same")
DEFAULTS = [
    "Explain the difference between a process and a thread to someone who has never programmed, in about 150 words.",
    "Write a Python function that merges overlapping time ranges given as (start, end) pairs, with two tests.",
    "اكتب رسالة قصيرة ومهذبة أعتذر فيها عن عدم حضور اجتماع الغد وأقترح موعدًا بديلًا.",
    "A train leaves at 09:40 and arrives at 13:05 after two stops of 12 minutes each. How long was it moving? Show the steps.",
    "In three bullet points: what does a battery backup (UPS) do for a home server, and when is it not enough?",
]

_lock = threading.Lock()


def _load() -> dict:
    d = store.read_json(FILE, {})
    d = d if isinstance(d, dict) else {}
    return {
        "prompts": [p for p in d.get("prompts") or [] if isinstance(p, str)],
        "runs": [r for r in d.get("runs") or [] if isinstance(r, dict)],
    }


def _save(d: dict) -> None:
    store.write_json(FILE, d)


def _change(run_id: str, fn) -> dict:
    """Apply fn(run) to one kept run and save. Raises when the run is gone."""
    with _lock:
        d = _load()
        run = next((r for r in d["runs"] if r.get("id") == run_id), None)
        if run is None:
            raise HikmaError("that run is no longer kept")
        fn(run)
        _save(d)
        return run


def clean_prompts(raw) -> list[str]:
    if not isinstance(raw, list):
        raise HikmaError("prompts must be a list of texts")
    out = [p.strip()[:PROMPT_CHARS] for p in raw if isinstance(p, str) and p.strip()]
    if len(out) > PROMPTS:
        raise HikmaError(f"at most {PROMPTS} prompts")
    return out


def prompts() -> list[str]:
    return _load()["prompts"] or list(DEFAULTS)


def prompts_set(body: dict, source: str = "hikma") -> str:
    """The owner's own questions. An empty list brings the examples back."""
    mine = clean_prompts(body.get("prompts"))
    with _lock:
        d = _load()
        d["prompts"] = mine
        _save(d)
    events.log_event("action", f"Side by side: {len(mine)} prompts saved" if mine else "Side by side: back to the example prompts", source)
    return "Saved" if mine else "The example prompts are back"


def tally(run: dict) -> dict:
    picks = [r.get("pick") for r in run.get("rows") or []]
    return {"a": picks.count("a"), "b": picks.count("b"), "same": picks.count("same"), "open": sum(1 for p in picks if p not in PICKS)}


def average(run: dict, side: str) -> float | None:
    got = [r[side]["tps"] for r in run.get("rows") or [] if r.get(side) and r[side].get("tps")]
    return round(sum(got) / len(got), 1) if got else None


def running() -> dict | None:
    return next((t for t in admin.TASKS.values() if t["kind"] == "beside" and t["status"] == "running"), None)


def refusal(a: str, b: str, ms: Sequence[Mapping], comfy_state: dict | None = None) -> str | None:
    """Why a run cannot start now, in words, or None."""
    ids = {m["id"] for m in ms}
    for m in (a, b):
        if m not in ids:
            return f"unknown model '{m}'"
    if a == b:
        return "choose two different models"
    if running():
        return "a side-by-side run is already going"
    c = comfy_state if comfy_state is not None else comfy.comfy()
    if c.get("running") or c.get("pending"):
        return "a ComfyUI job is running or waiting; a run would slow it and can run short of memory. Try again when it is done"
    if llm.chat_jobs([m for m in ms if m["status"] in llm.LIVE_MODEL]):
        return "a chat model is answering a request right now. Wait for it to finish"
    for m in (a, b):
        plan = llm.memory_plan(m, ms)
        if not plan["ok"]:
            return plan["reason"].split(" Use --force")[0]
    return None


def ask(model: str, prompt: str, max_tokens: int, thinking: bool) -> dict:
    """One answer with its speed. Raises when the chat server gives none."""
    req = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": thinking},
    }
    t0 = time.time()
    r = http(LLAMA + "/v1/chat/completions", req, timeout=900)
    if not isinstance(r, dict) or not r.get("choices"):
        why = (r.get("error") if isinstance(r, dict) else None) or "the chat server did not answer"
        raise HikmaError(str(why.get("message") if isinstance(why, dict) else why)[:300])
    choice, tm = r["choices"][0], r.get("timings") or {}
    return {
        "text": str((choice.get("message") or {}).get("content") or "")[:ANSWER_CHARS],
        "tps": round(tm.get("predicted_per_second") or 0, 1) or None,
        "tokens": tm.get("predicted_n"),
        "wall": round(time.time() - t0, 1),
        "cut": choice.get("finish_reason") == "length",  # the answer reached the length limit
    }


def load(model: str, source: str, wait: float = LOAD_WAIT, pause: float = 2.0) -> float:
    """Load a model and wait until it answers. Returns the seconds it took."""
    t0 = time.time()
    if not any(m["id"] == model and m["status"] == "loaded" for m in llm.models() or []):
        llm.model_action(model, "load", source)
    while time.time() - t0 < wait:
        if any(m["id"] == model and m["status"] == "loaded" for m in llm.models() or []):
            return round(time.time() - t0, 1)
        time.sleep(pause)
    raise HikmaError(f"{llm.model_label(model)} did not finish loading in {wait:.0f} s")


def put_back(before: str | None, source: str) -> str | None:
    """Leave the chat server as it was found. Returns a note when that did not work."""
    try:
        now = next((m["id"] for m in llm.models() or [] if m["status"] in llm.LIVE_MODEL), None)
        if before and now != before:
            llm.model_action(before, "load", source)
        elif not before and now:
            llm.model_action(now, "unload", source)
    except HikmaError as e:
        return f"The model that was loaded before could not be put back: {e}"
    return None


def run(t, run_id: str, opts: dict, source: str = "hikma") -> str:
    """The task: each model in turn answers every prompt. Every answer is saved as it arrives. What the caller said
    about a booking of the GPU holds for the whole run, the putting back of the earlier model included."""
    with booking.allowing(opts):
        rec = _change(run_id, lambda r: None)
        before = next((m["id"] for m in llm.models() or [] if m["status"] in llm.LIVE_MODEL), None)
        try:
            answers(t, rec, opts, source)
        except Exception as e:
            why, note = "stopped" if t.cancelled else str(e), put_back(before, source)
            end = {"status": "stopped" if t.cancelled else "failed", "ended": time.time(), "note": " ".join(x for x in (why, note) if x)}
            _change(run_id, lambda r: r.update(end))
            raise
        note = put_back(before, source)
        _change(run_id, lambda r: r.update(status="done", ended=time.time(), **({"note": note} if note else {})))
    both = f"{rec['names']['a']} beside {rec['names']['b']}"
    return f"{both}: {len(rec['rows'])} prompts answered by both. Pick the better answers on the Models page."


def answers(t, rec: dict, opts: dict, source: str) -> None:
    rows, done = rec["rows"], 0
    for side in ("a", "b"):
        model, name = rec[side], rec["names"][side]
        t.update(detail=f"Loading {name}", progress=round(done / (len(rows) * 2) * 100))
        took = load(model, source)
        _change(rec["id"], lambda r, side=side, took=took: r.setdefault("load", {}).update({side: took}))
        for i, row in enumerate(rows):
            if t.cancelled:
                raise HikmaError("stopped")
            t.update(detail=f"{name}: prompt {i + 1} of {len(rows)}", progress=round(done / (len(rows) * 2) * 100))
            try:
                got = ask(model, row["prompt"], opts["max_tokens"], opts["thinking"])
            except HikmaError as e:
                got = {"error": str(e)}
            _change(rec["id"], lambda r, side=side, i=i, got=got: r["rows"][i].update({side: got}))
            done += 1


def start(body: dict, source: str = "hikma") -> str:
    a, b = str(body.get("a", "")), str(body.get("b", ""))
    ms = llm.models()
    if ms is None:
        raise HikmaError("the chat server is not running")
    why = refusal(a, b, ms)
    if why:
        raise HikmaError(why)
    booking.check("A side-by-side run", source)
    texts = clean_prompts(body["prompts"]) if body.get("prompts") else prompts()
    if not texts:
        raise HikmaError("there is no prompt to ask")
    try:
        max_tokens = max(64, min(int(body.get("max_tokens") or 700), 4096))
    except (TypeError, ValueError):
        raise HikmaError("max_tokens must be a number") from None
    opts = {"max_tokens": max_tokens, "thinking": body.get("thinking") is True, "over": body.get("over"), "claim": body.get("claim")}
    rec = {
        "id": uuid.uuid4().hex[:10],
        "t": time.time(),
        "a": a,
        "b": b,
        "names": {"a": llm.model_label(a), "b": llm.model_label(b)},
        "need": {"a": llm.model_need(a), "b": llm.model_need(b)},
        "blind": body.get("blind") is True,
        "max_tokens": max_tokens,
        "thinking": opts["thinking"],
        "status": "running",
        # flip: in a blind run, which answer is shown first is decided per prompt, so position gives nothing away
        "rows": [{"prompt": p, "a": None, "b": None, "pick": None, "flip": random.random() < 0.5} for p in texts],
    }
    with _lock:
        d = _load()
        d["runs"] = ([rec] + d["runs"])[:RUNS]
        _save(d)
    title = f"Side by side: {rec['names']['a']} and {rec['names']['b']}"
    task = admin.task("beside", title, lambda h: run(h, rec["id"], opts, source))
    task["source"] = source
    return f"Started: {len(texts)} prompts to each model. It loads each model in turn and then puts back what was loaded."


def pick(body: dict, source: str = "hikma") -> str:
    """Which answer was better for one prompt: "a", "b", "same", or nothing to take the pick back."""
    choice = body.get("pick") or None
    if choice not in (*PICKS, None):
        raise HikmaError("pick must be a, b or same")
    try:
        i = int(body.get("row", ""))
    except (TypeError, ValueError):
        raise HikmaError("row must be a number") from None

    def put(r) -> None:
        if not 0 <= i < len(r["rows"]):
            raise HikmaError("no such prompt in that run")
        r["rows"][i]["pick"] = choice

    r = _change(str(body.get("id", "")), put)
    n = tally(r)
    if not n["open"] and r.get("status") == "done" and not r.get("logged"):
        _change(r["id"], lambda x: x.update(logged=True))
        events.log_event(
            "action",
            f"Side by side: {r['names']['a']} was preferred {n['a']} times, {r['names']['b']} {n['b']} times, "
            f"no difference {n['same']} times",
            source,
        )
    return "Kept"


def remove(body: dict, source: str = "hikma") -> str:
    rid = str(body.get("id", ""))
    with _lock:
        d = _load()
        keep = [r for r in d["runs"] if r.get("id") != rid]
        if len(keep) == len(d["runs"]):
            raise HikmaError("that run is no longer kept")
        if any(r.get("id") == rid and r.get("status") == "running" for r in d["runs"]) and running():
            raise HikmaError("that run is still going; stop it first")
        gone = next(r for r in d["runs"] if r.get("id") == rid)
        at = d["runs"].index(gone)
        d["runs"] = keep
        _save(d)

    def back() -> str:
        with _lock:
            d = _load()
            d["runs"].insert(at, gone)
            _save(d)
        return "The run is back"

    undo.offer("removed a side-by-side run", back)
    return "Removed"


def view() -> dict:
    d = _load()
    task = running()
    runs = []
    for r in d["runs"]:
        gone = r.get("status") == "running" and not task  # the dashboard was restarted in the middle of it
        runs.append(
            {
                **r,
                "status": "stopped" if gone else r.get("status"),
                "tally": tally(r),
                "speed": {"a": average(r, "a"), "b": average(r, "b")},
            }
        )
    return {
        "prompts": d["prompts"] or list(DEFAULTS),
        "own": bool(d["prompts"]),
        "runs": runs,
        "running": task["id"] if task else None,
        "max": PROMPTS,
    }


def report() -> list[str]:
    """For the command line."""
    v = view()
    if not v["runs"]:
        return ["No side-by-side run yet. Start one with: hikma side-by-side <model> <model>"]
    out = []
    for r in v["runs"]:
        n, s = r["tally"], r["speed"]
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["t"]))
        out.append(f"{when}  {r['names']['a']} beside {r['names']['b']}  ({r['status']}, {len(r['rows'])} prompts)")
        speed = lambda v: f"{v} tok/s" if v else "no answer"
        picks = f"preferred: {n['a']} / {n['b']}, no difference {n['same']}, not picked {n['open']}"
        out.append(f"  {picks}   speed: {speed(s['a'])} / {speed(s['b'])}")
    return out


ACTIONS = {
    "side-by-side": lambda b, src: start(b, src),
    "side-by-side-pick": lambda b, src: pick(b, src),
    "side-by-side-prompts": lambda b, src: prompts_set(b, src),
    "side-by-side-remove": lambda b, src: remove(b, src),
}
GET = {"/api/side-by-side": lambda p: view()}
