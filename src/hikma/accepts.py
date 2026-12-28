"""What each route of the API accepts, in one table: the check of every request, docs/openapi.json and docs/api.md all
come from it. The shapes are JSON Schema, of which `fault` knows the few words used here.

This is the first check: names, kinds and sizes. Whether a model exists or a job may be cancelled is for the action.
A number may also come as text ("30"), as forms and shell scripts send it; true and false may not ("false" is not false).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .util import HikmaError

Shape = dict[str, Any]


def text(most: int = 200, about: str = "", **more: Any) -> Shape:
    return {"type": "string", "maxLength": most, **({"description": about} if about else {}), **more}


def one_of(*names: str | None, about: str = "") -> Shape:
    return {"type": "string", "enum": list(names), **({"description": about} if about else {})}


def number(lo: float | None = None, hi: float | None = None, about: str = "") -> Shape:
    out: Shape = {"type": "number"}
    if lo is not None:
        out["minimum"] = lo
    if hi is not None:
        out["maximum"] = hi
    return out | ({"description": about} if about else {})


def yes(about: str = "") -> Shape:
    return {"type": "boolean", **({"description": about} if about else {})}


def many(item: Shape, most: int = 1000, about: str = "") -> Shape:
    return {"type": "array", "items": item, "maxItems": most, **({"description": about} if about else {})}


def maybe(shape: Shape) -> Shape:
    """The same, or null."""
    kind = shape["type"]
    return shape | {"type": [*(kind if isinstance(kind, list) else [kind]), "null"]}


def table(about: str = "", /, **fields: Shape) -> Shape:
    """An object with these fields and no others. A name that ends in _x must be there: id_x is the field "id"."""
    names = {k.removesuffix("_x"): v for k, v in fields.items()}
    must = [k.removesuffix("_x") for k in fields if k.endswith("_x")]
    out: Shape = {"type": "object", "properties": names, "additionalProperties": False}
    return out | ({"required": must} if must else {}) | ({"description": about} if about else {})


def free(about: str = "", item: Shape | None = None) -> Shape:
    """An object whose names are not known here: the fields of a tool, the inputs of a template."""
    return {"type": "object", "additionalProperties": item or True, **({"description": about} if about else {})}


ID = text(120)
PATH = text(1000)
CLOCK = text(5, "HH:MM", pattern=r"^\d{1,2}:\d{2}$")
ON = yes()
BOOKING = {  # said about the booking of the GPU, by any request that may need the GPU
    "claim": text(60, "the id of your own booking of the GPU"),
    "over": yes("true: do it although the GPU is booked or in use"),
}
JOB = {
    "template_x": ID,
    "texts": free("input: text", {"type": "string", "maxLength": 100_000}),
    "numbers": free("input: number"),
    "seeds": free('input: a number, or "random"'),
    "images": free("input: the name of an uploaded picture", {"type": "string", "maxLength": 300}),
    "count": number(1, 8),
}
STEP = table(tool_x=ID, values=free("the fields of its form"), into=text(60, "its file field that takes what the step before made"))
SCHEDULED = table(
    id=maybe(ID),
    action_x=text(60),
    body=free("what the action takes"),
    time_x=CLOCK,
    days=many(number(0, 6), 7, "0 is Monday"),
    enabled=yes(),
    when_idle=yes("skip it while a job runs"),
    last=maybe(free()),
    next=maybe({"type": ["number", "string"]}),
    label=maybe(text()),
)

BODIES: dict[str, Shape] = {
    "mode": table(
        mode_x=one_of("chat", "video", "on", "off"), unload=yes("video: unload the chat model even when the job would fit beside it")
    ),
    "job-fit": table("does this job fit in memory now", graph_x=free("a ComfyUI job in API format")),
    "service": table(name_x=ID, action_x=one_of("start", "stop", "restart")),
    "boot": table(name_x=ID, on_x=ON),
    "model": table(model_x=ID, action_x=one_of("load", "unload"), force=yes("load it even if the memory check says it does not fit")),
    "comfy-free": table(),
    "share": table(name_x=ID, on_x=ON),
    "ssh": table(on_x=ON),
    "power": table(profile_x=one_of("performance", "balanced", "power-saver")),
    "notify": table(enabled=ON, kinds=free("job_done, job_failed, alert: on or off", yes()), min_job_seconds=number(0, 86400)),
    "notify-test": table(),
    "comfy-cancel": table(id=text(120, "a job's id, or current")),
    "comfy-clear": table(),
    "comfy-rerun": table(id_x=ID, new_seed=yes()),
    "settings": table(default_model=ID, recovery=table(restore=yes(), rerun=yes()), ups_minutes=number(0, 120)),
    "jobs-rerun": table("queue the jobs a sudden stop cut off", ids=many(ID, about="only these")),
    "jobs-dismiss": table(),
    "model-note": table(id_x=ID, note=text(2000, "empty removes it")),
    "model-updates-check": table(
        "runs in the background; nothing is downloaded or removed",
        cards=yes("have the loaded chat model read each model's page (uses the GPU for some minutes)"),
        names=yes("also search Hugging Face for files with no known source: sends their names there"),
        pages=one_of("skip", "read"),
    ),
    "model-updates-hide": table(key_x=text(400), on=yes("false puts it back")),
    "model-updates-set": table(
        words={"type": ["array", "string"], "items": text(60), "maxItems": 40, "maxLength": 2000}, days=number(1, 3650)
    ),
    "model-origin": table(path_x=PATH, repo=text(200, "owner/name; empty forgets it")),
    "side-by-side": table(
        "runs in the background; each model is loaded in turn",
        a_x=ID,
        b_x=ID,
        blind=yes("hide which model wrote which answer until one is picked"),
        max_tokens=number(1, 100_000),
        thinking=yes(),
        prompts=many(text(20_000), 40, "ask these in place of the saved ones"),
    ),
    "side-by-side-pick": table(id_x=ID, row_x=number(0), pick=maybe(one_of("a", "b", "same", ""))),
    "side-by-side-prompts": table(prompts_x=many(text(20_000), 40, "empty brings the examples back")),
    "side-by-side-remove": table(id_x=ID),
    "download": table(
        repo_x=text(200, "owner/name"),
        files_x=many(PATH),
        target_x=text(200, "chat, or comfy:<folder>"),
        folder=maybe(text(120)),
        preset=maybe(free("add it as a chat model: id, ctx")),
    ),
    "task-cancel": table(id_x=ID),
    "task-clear": table(ids=maybe(many(ID, about="leave it out for every finished task"))),
    "preset-add": table(id_x=ID, model_x=PATH, mmproj=maybe(PATH), draft=maybe(PATH), ctx=maybe(number(0)), extra=maybe(free())),
    "preset-remove": table(id_x=ID, delete_files=yes("also delete its files")),
    "preset-set": table(
        id_x=ID,
        ctx=maybe({"type": ["number", "string"], "maxLength": 20}),
        thinking=maybe({"type": ["number", "string"], "maxLength": 20, "description": "default, off, or a number of tokens"}),
        lora=maybe(PATH),
        template=maybe(text(400_000, "empty for the model's own")),
    ),
    "chat-files-delete": table(paths_x=many(PATH)),
    "comfy-model-delete": table(paths_x=many(PATH)),
    "updates-check": table(),
    "updates-install": table(),
    "reboot": table(confirm=text(20, "restart"), force=yes("although something runs")),
    "undo": table("put back what an action just removed, for ten minutes", id_x=text(60, "the undo of an answer")),
    "webhook-save": table(
        id=maybe(ID), name=text(), url=maybe(text(2000)), format=one_of("json", "discord", "slack"), kinds=many(ID, 20), enabled=yes()
    ),
    "webhook-test": table(id_x=ID),
    "webhook-delete": table(id_x=ID),
    "token-create": table(name_x=text(), role_x=one_of("viewer", "operator", "admin")),
    "token-revoke": table(id_x=ID),
    "chat-key-create": table(name_x=text(), daily=maybe(number(0, about="tokens a day; 0 for no limit"))),
    "chat-key-set": table(id_x=ID, on=ON, daily=maybe(number(0, about="tokens a day; 0 for no limit"))),
    "chat-key-remove": table(id_x=ID),
    "backup-now": table(),
    "proc-signal": table(
        pid_x=number(1), name=text(about="the name you saw: refused when another program has the number now"), signal=one_of("term", "kill")
    ),
    "container": table(name_x=text(), action_x=one_of("start", "stop", "restart")),
    "schedule-save": table(item_x=SCHEDULED),
    "schedule-delete": table(id_x=ID),
    "schedule-run": table(id_x=ID),
    "prefs": table(theme_x=free("the settings of the theme; one that is not known is left out")),
    "page-error": table(where=text(4000), error=text(20_000), stack=maybe(text(100_000))),
    "mute": table(hours=number(0, 8760, "0 ends it"), key=maybe(text(200, "one alert; leave it out for all"))),
    "restore": table(backup_x=free("what a backup file holds"), parts=many(ID, 20)),
    "chat-stream": table(
        "answers with server-sent events, as the OpenAI API streams",
        model_x=ID,
        messages_x=many(free("role and content")),
        max_tokens=number(1, 1_000_000),
        temperature=number(0, 5),
        thinking=yes(),
    ),
    "speedtest": table(model_x=ID),
    "model-picture": table(file_x=PATH, picture_x=text(400_000, "a data: URL"), again=yes("replace the one that was kept")),
    "output-delete": table("moves them to the trash", files_x=many(PATH)),
    "template": table(
        "keep a job as a template (file or job), or change one (id)",
        file=PATH,
        job=ID,
        id=ID,
        name=text(300),
        favorite=yes(),
        delete=yes(),
    ),
    "create": table(**JOB, force=yes("queue it even when its past peak memory would not fit now")),
    "create-later": table(**JOB, at_x=CLOCK, force=yes()),
    "held-cancel": table(id_x=ID),
    "comfy-upload": table(name_x=text(300), data_x=text(36_000_000, "the picture in base64")),
    "tool-run": table(
        tool_x=ID,
        values=free("the fields of its form: text, a number, true, {upload: id} or {output: file}"),
        queue=yes("wait until the tool and the GPU are free"),
        at=maybe(text(5, "HH:MM: not before this time")),
        then=many(STEP, 20, "tools that follow"),
    ),
    "tool-cancel": table(id_x=ID),
    "tool-resume": table(id_x=ID),
    "tool-forget": table(id=ID, ids=many(ID)),
    "tool-answer": table(id_x=ID, ask_x=ID, choice_x=ID, marks=free("item: what to do with it", free())),
    "live-preview": table("show the picture while it forms; each step takes a little longer", on_x=ON),
    "tool-save": table(tool_x=free("the tool as in the settings (docs/tools.md)")),
    "tool-delete": table(name_x=ID),
    "gpu-claim": table(
        minutes=number(about="1 to 720"), why=text(1000), **{"as": text(200, "your name; the same name again moves the end")}
    ),
    "gpu-release": table(id=ID, **{"as": text(200)}),
    "energy-price": table(price_x=maybe(number(0))),
    "alert-rules": table(**{k: number(0) for k in ("gpu_mem", "gpu_temp", "cpu_temp", "disk", "ram_free_gib")}),
    "cleanup": table(kind_x=one_of("docker", "journal", "comfy-temp", "staging")),
}
for _shape in BODIES.values():
    _shape["properties"] |= BOOKING

N = number(1, 100_000)
WORD = text(1000)
QUERIES: dict[str, dict[str, Shape]] = {  # the parameters of the routes that take any; "!" marks one that must be there
    "/api/history": {"range": number(1, 1_000_000, "seconds; 900 to 21600")},
    "/api/logs": {"name!": ID, "n": N},
    "/api/output": {"f!": PATH},
    "/api/inventory": {"fresh": text(5, "1: look again now")},
    "/api/hf/search": {"q": WORD, "kind": one_of("gguf", "all")},
    "/api/hf/files": {"repo!": text(200, "owner/name")},
    "/api/preset-template": {"id!": ID},
    "/api/events": {"n": number(-100_000, 100_000)},
    "/api/media-info": {"f!": PATH},
    "/api/chat-keys": {"days": number(1, 3650)},
    "/api/backup": {"name": text(200, "a saved backup; leave it out for one made now")},
    "/api/container-logs": {"name!": text(), "n": N},
    "/api/log-search": {"unit": text(200), "since": text(20), "level": text(20), "q": WORD, "n": N},
    "/api/uptime": {"range": one_of("24h", "7d")},
    "/api/gallery": {
        **{k: text(1000) for k in ("type", "q", "model", "when")},
        "sort": text(20),
        "order": one_of("up", "down"),
        "offset": number(0),
        "limit": number(1, 100_000),
    },
    "/api/thumb": {"f!": PATH, "m": text(40, "anything: a new value gets a new picture"), "v": text(40)},
    "/api/create-fit": {"template!": ID},
    "/api/tool-words": {"lang!": text(10)},
    "/api/tool-log": {"id!": ID},
    "/api/ledger": {"n": N, "steps": text(5, "1: also the jobs of tools")},
    "/api/tool-sound": {"list!": ID, "value!": text()},
    "/api/stats": {"days": number(1, 3650)},
}


# A route that will go: (when it was said, in seconds since 1970; the route to use in its place). It keeps answering, with
# the header Deprecation, for two releases with a new middle number or longer (docs/compatibility.md).
DEPRECATED: dict[str, tuple[int, str]] = {}

KINDS: dict[str, tuple[type, ...]] = {"string": (str,), "boolean": (bool,), "array": (list,), "object": (dict,), "null": (type(None),)}
SAID = {"string": "text", "boolean": "true or false", "array": "a list", "object": "an object", "number": "a number", "null": "null"}
NUMERIC = re.compile(r"[+-]?\d{1,15}(\.\d{1,15})?")


def _is(value: Any, kind: str) -> bool:
    if kind == "number":
        whole = isinstance(value, int | float) and not isinstance(value, bool) and value == value and abs(value) != float("inf")
        return whole or (isinstance(value, str) and bool(NUMERIC.fullmatch(value)))
    return isinstance(value, KINDS[kind])


def fault(value: Any, shape: Shape, at: str = "") -> str | None:
    """What is wrong with it, in a sentence; None when it fits."""
    kinds = shape.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    name = f'"{at}"' if at else "the request"
    kind = next((k for k in kinds if _is(value, k)), None)
    if kind is None:
        return f"{name} must be {' or '.join(SAID[k] for k in kinds)}"
    if "enum" in shape and value is not None and value not in shape["enum"]:
        return f"{name} must be one of {', '.join(x for x in shape['enum'] if x)}"
    return CHECKS[kind](value, shape, at, name) if kind in CHECKS else None


def _text(value: str, shape: Shape, at: str, name: str) -> str | None:
    if len(value) > shape.get("maxLength", 10**9):
        return f"{name} is too long: at most {shape['maxLength']} characters"
    return None if re.search(shape.get("pattern", ""), value) else f"{name} is not written as expected: {shape.get('description', '')}"


def _size(value: Any, shape: Shape, at: str, name: str) -> str | None:
    n, lo, hi = float(value), shape.get("minimum"), shape.get("maximum")
    if lo is not None and n < lo:
        return f"{name} must be at least {lo}"
    return f"{name} must be at most {hi}" if hi is not None and n > hi else None


def _list(value: list[Any], shape: Shape, at: str, name: str) -> str | None:
    if len(value) > shape["maxItems"]:
        return f"{name} is too long: at most {shape['maxItems']}"
    return next((f for i, x in enumerate(value) if (f := fault(x, shape["items"], f"{at}[{i}]"))), None)


def _object(value: dict[str, Any], shape: Shape, at: str, name: str) -> str | None:
    known, more = shape.get("properties", {}), shape["additionalProperties"]
    dot = at + "." if at else ""
    for k in shape.get("required", []):
        if k not in value:
            return f"missing: {dot}{k}"
    for k, v in value.items():
        if k not in known and more is False:
            return f'unknown field "{dot}{str(k)[:60]}"; it takes {", ".join(x for x in known if x not in BOOKING) or "none"}'
        inner = known.get(k, more)
        if inner is not True and (f := fault(v, inner, f"{dot}{str(k)[:60]}")):
            return f
    return None


CHECKS: dict[str, Callable[[Any, Shape, str, str], str | None]] = {"string": _text, "number": _size, "array": _list, "object": _object}


def check_body(name: str, body: dict[str, Any]) -> None:
    """Refuses a request of an action that does not fit its shape."""
    if name in BODIES and (f := fault(body, BODIES[name])):
        raise HikmaError(f, code="bad_request", hint="GET /api/help lists every action.")


def check_query(path: str, params: dict[str, Any]) -> None:
    """Refuses a parameter that is wrong. One that is not known is refused too: a misspelt filter would show everything."""
    if not path.startswith("/api/"):
        return
    q = QUERIES.get(path, {})
    shape = {
        "type": "object",
        "properties": {k.rstrip("!"): v for k, v in q.items()},
        "required": [k[:-1] for k in q if k.endswith("!")],
        "additionalProperties": False,
    }
    if f := fault(params, shape):
        raise HikmaError(f.replace("unknown field", "unknown parameter"), code="bad_request", hint="GET /api/help lists every route.")
