"""Your own tools: programs on this machine that the owner lists in the settings and starts from the dashboard.

A tool is a command with a small form: a script that chains several models, a converter, a backup. Hikma builds
its arguments from the form (never through a shell), starts it outside its own service so that it keeps running
when the dashboard restarts, shows its progress and its log, keeps its results, and tells the phone when it ends.

A tool may print these lines for the dashboard; everything else it prints is its log:

    @progress <0-100> <what is happening>
    @result <file>           a file it made (shown with a link when it is in the outputs folder)
    @job <folder>            where it keeps its work: given back to it to carry on after a power cut

A run can wait in a queue (for the tool or the GPU to be free, or for a time of day), and it can be followed by
other tools that work on what it made: idea to film, then sharpen, then dub.

Tools come from the settings file. Where the owner names folders of programs (`editor_dirs`), an administrator
can also add tools in the dashboard: those are kept in the data folder and may only run a program from such a folder.

See docs/tools.md for the settings.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import booking, events, filetype, ledger, levels, log, store, undo
from .config import CFG, DATA, ENV, HOME, OUTPUT_TYPES, OUTPUTS
from .shapes import ToolRun
from .util import HikmaError, file_in, read, run, tail_text

KINDS = ("text", "number", "choice", "tags", "check", "file")
LIST_ITEMS = 200  # the most choices a list on the machine gives
LIST_AGE = 15  # seconds a list is remembered before it is read again
LIVE = ("running",)
OPEN = ("running", "queued")  # not finished yet: never dropped from the list
KEEP = 60  # finished runs kept in the list
CHAIN = 5  # tools that can follow the first one
QUEUE = 20  # runs that can wait
RESUMES = 3  # times a run is carried on by itself after being cut off
UPLOAD_DAYS = 14

FOLDER = DATA / "tools"
UPLOADS = FOLDER / "uploads"
LOGS = FOLDER / "logs"
FILE = FOLDER / "runs.json"
MADE = FOLDER / "made.json"  # tools added in the dashboard
ANSWERS = FOLDER / "answers"  # <run id>/<question id>.json: what a person answered to a tool's question
ASK_BYTES = 40_000  # the longest question line a tool may print
ASK_ITEMS = 40

_lock = threading.RLock()
RUNS: dict[str, dict] = {}
PROCS: dict[str, subprocess.Popen] = {}  # runs started as plain processes (no systemd user manager)
_state = {"loaded": False, "watching": False, "launcher": None}


def parse_words(raw) -> tuple[dict[str, dict[str, str]], list[str]]:
    """The names, fields, hints and choices of the owner's tools in other languages, from [tools.words.<language>]:
    the text as the tool says it = the text in that language."""
    out: dict[str, dict[str, str]] = {}
    problems = []
    for lang, words in raw.items() if isinstance(raw, dict) else []:
        if not re.fullmatch(r"[a-z]{2,3}", str(lang)) or not isinstance(words, dict):
            problems.append(f"words: [tools.words.{lang}] must be named after a language, such as ar, and hold texts")
            continue
        good = {k: v for k, v in words.items() if isinstance(v, str) and v.strip() and len(v) <= 400 and len(k) <= 400}
        if len(good) < len(words):
            problems.append(f"words: {len(words) - len(good)} of the texts under [tools.words.{lang}] are empty, too long or no text")
        out[lang] = dict(list(good.items())[:1000])
    return out, problems


# ---------- lists: choices that live on the machine ----------
#
# A field can take its choices from a list instead of naming them: the saved voices, the folders of a project.
# The settings name each list once, under [tools.lists.<name>]: `folder` (its sub-folders are the choices), or
# `command` (a program that prints one choice a line: the first word is the choice, the rest says what it is).
# With `folder` and `sound`, a choice can be listened to: <folder>/<choice>/<sound>. A list may have both: the
# folders are then the choices, and the command only says what each one is.

_lists_seen: dict[str, tuple[float, list[dict]]] = {}


def parse_lists(raw) -> tuple[dict[str, dict], list[str]]:
    out: dict[str, dict] = {}
    problems: list[str] = []
    for name, it in (raw if isinstance(raw, dict) else {}).items():
        try:
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", str(name)) or not isinstance(it, dict):
                raise ValueError("a list needs a short name of lowercase letters and a table of its own")
            folder, cmd, sound = it.get("folder"), it.get("command"), it.get("sound")
            if folder is not None and (not isinstance(folder, str) or not folder):
                raise ValueError("folder must be the path of a folder")
            if cmd is not None and (
                not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) and c and "\x00" not in c for c in cmd)
            ):
                raise ValueError('give its command as a list, such as command = ["~/bin/my-voices"]')
            if not folder and not cmd:
                raise ValueError("give a folder or a command")
            if sound is not None and (
                not folder or not isinstance(sound, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,60}", sound)
            ):
                raise ValueError("sound is the name of a file inside each choice's folder, so it needs folder too")
            argv = None
            if cmd:
                program = os.path.expanduser(cmd[0])
                if not os.path.isabs(program):
                    program = shutil.which(program, path=ENV["PATH"]) or ""
                if not program or not os.path.isfile(program) or not os.access(program, os.X_OK):
                    raise ValueError(f"the program {cmd[0]} was not found, or may not be run")
                argv = [program, *cmd[1:]]
            out[str(name)] = {"folder": Path(os.path.expanduser(folder)) if folder else None, "argv": argv, "sound": sound}
        except ValueError as e:
            problems.append(f"list {name}: {e}")
    return out, problems


def _choice_word(word: str) -> bool:
    return bool(re.fullmatch(r"[^\s\x00-\x1f/\\,]{1,60}", word)) and not word.startswith((".", "-"))


def list_options(name: str, fresh: bool = False) -> list[dict]:
    """The choices of a list now, as [{value, note, sound}]: read again after a few seconds, so a voice saved a
    moment ago is there. A list that cannot be read gives no choices."""
    spec = LISTS.get(name)
    if not spec:
        return []
    seen = _lists_seen.get(name)
    if seen and not fresh and time.time() - seen[0] < LIST_AGE:
        return seen[1]
    items: list[tuple[str, str]] = []
    try:
        if spec["argv"]:
            done = subprocess.run(spec["argv"], capture_output=True, text=True, timeout=8, env=ENV, stdin=subprocess.DEVNULL)
            for line in done.stdout.splitlines() if done.returncode == 0 else []:
                word, _, note = line.strip().partition(" ")
                if _choice_word(word):
                    items.append((word, " ".join(note.split())[:120]))
        if spec["folder"]:  # with a folder, its sub-folders are the choices: the program only says what each one is
            said = dict(reversed(items))
            folders = sorted((f for f in spec["folder"].iterdir() if f.is_dir() and _choice_word(f.name)), key=lambda f: f.name.lower())
            items = [(f.name, said.get(f.name, "")) for f in folders]
    except (OSError, subprocess.SubprocessError):
        items = []
    out, had = [], set()
    for word, note in items:
        if word in had or len(out) >= LIST_ITEMS:
            continue
        had.add(word)
        sound = bool(spec["sound"] and spec["folder"] and (spec["folder"] / word / spec["sound"]).is_file())
        out.append({"value": word, "note": note, "sound": sound})
    _lists_seen[name] = (time.time(), out)
    return out


def list_sound(name: str, value: str) -> Path:
    """The file to listen to for one choice of a list: only a choice the list gives now, and only its named file."""
    spec = LISTS.get(name)
    if not spec or not spec["sound"] or not spec["folder"] or value not in {o["value"] for o in list_options(name) if o["sound"]}:
        raise HikmaError("there is nothing to listen to for that")
    return spec["folder"] / value / spec["sound"]


def _options(f: dict) -> list[str]:
    """What a choice or tags field offers now."""
    return [o["value"] for o in list_options(f["from"])] if f.get("from") else f["options"]


# ---------- the settings ----------


def parse(items) -> tuple[dict[str, dict], list[str]]:
    """The tools in the settings, checked. Returns (tools by name, what was wrong with the others)."""
    out: dict[str, dict] = {}
    problems: list[str] = []
    for it in items if isinstance(items, list) else []:
        name = str(it.get("name", "")) if isinstance(it, dict) else ""
        if not isinstance(it, dict) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,23}", name):
            problems.append(f"a tool needs a short name of lowercase letters, digits and hyphens (got {name!r})")
            continue
        try:
            if name in out:
                raise ValueError("that name is used twice")
            out[name] = _tool(name, it)
        except (ValueError, TypeError, OverflowError) as e:  # one wrong value leaves out its own tool, not all of them
            problems.append(f"{name}: {e}")
    return out, problems


def _tool(name: str, it: dict) -> dict:
    cmd = it.get("command")
    if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) and c and "\x00" not in c for c in cmd):
        raise ValueError('give its command as a list, such as command = ["~/bin/my-tool", "--quiet"]')
    program = os.path.expanduser(cmd[0])
    if not os.path.isabs(program):
        program = shutil.which(program, path=ENV["PATH"]) or ""
    if not program or not os.path.isfile(program) or not os.access(program, os.X_OK):
        raise ValueError(f"the program {cmd[0]} was not found, or may not be run")
    resume = it.get("resume") or []
    if not isinstance(resume, list) or not all(isinstance(c, str) for c in resume) or (resume and not any("{job}" in c for c in resume)):
        raise ValueError('resume must be a list that names the job folder, such as resume = ["--job", "{job}"]')
    icon = str(it.get("icon") or "workflow")
    if not re.fullmatch(r"[a-z0-9-]{1,30}", icon):
        raise ValueError("icon must be the name of an icon")
    fields, seen = [], set()
    for f in it.get("fields") or []:
        fields.append(_field(f, seen))
    for alt in {f["alt"] for f in fields if f.get("alt")}:
        if len([f for f in fields if f.get("alt") == alt]) < 2:
            raise ValueError(f"{alt}: fields that stand for one another come two or more together")
    return {
        "name": name,
        "label": str(it.get("label") or name)[:60],
        "detail": str(it.get("detail", ""))[:300],
        "icon": icon,
        "gpu": bool(it.get("gpu")),
        "argv": [program, *cmd[1:]],
        "resume": resume,
        "fields": fields,
    }


def _number_field(f: dict, name: str) -> dict:
    lo, hi = f.get("min", 0), f.get("max", 1_000_000)
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (lo, hi)) or lo > hi:
        raise ValueError(f"{name}: min and max must be numbers")
    out = {"min": lo, "max": hi, "whole": all(isinstance(x, int) for x in (lo, hi))}
    step = f.get("step")
    if step is not None:
        if isinstance(step, bool) or not isinstance(step, (int, float)) or step <= 0:
            raise ValueError(f"{name}: step must be a number above zero")
        out["step"] = step
        out["whole"] = out["whole"] and isinstance(step, int)
    return out


def _choice_field(f: dict, name: str) -> dict:
    """The options of a choice or of tags: words written here, or a list of the settings."""
    out, opts, source, tags = {}, f.get("options"), f.get("from"), f.get("kind") == "tags"
    if source is not None:
        if opts is not None or source not in LISTS:
            raise ValueError(f"{name}: from must name a list of the settings ([tools.lists.{source}]), in place of options")
        out["from"] = str(source)
    elif not isinstance(opts, list) or not opts or not all(isinstance(o, str) and o.strip() for o in opts):
        raise ValueError(f"{name}: give its options as a list of words")
    else:
        out["options"] = [o.strip()[:60] for o in opts[:60]]
        if tags and any("," in o for o in out["options"]):
            raise ValueError(f"{name}: an option of a tags field has no comma in it")
    out["other"] = bool(f.get("other"))  # a word of one's own may be typed as well
    if tags:
        out["most"] = max(1, min(int(f.get("most", 8)), 20))
    return out


def _file_field(f: dict, name: str) -> dict:
    accept = f.get("accept") or []
    if not isinstance(accept, list) or not all(isinstance(a, str) and re.fullmatch(r"\.[a-z0-9]{1,8}", a) for a in accept):
        raise ValueError(f'{name}: accept must be a list of endings, such as [".mp4", ".mkv"]')
    return {"accept": accept}


def _text_field(f: dict, name: str) -> dict:
    return {"long": bool(f.get("long")), "max": max(1, min(int(f.get("max", 4000)), 100_000))}


FIELD_KINDS = {"text": _text_field, "number": _number_field, "choice": _choice_field, "tags": _choice_field, "file": _file_field}


def _field_looks(f: dict, name: str, label: str) -> dict:
    """Where a field stands in the form: its section, its icon, and the field it can take the place of."""
    out: dict = {}
    if f.get("advanced"):
        out["advanced"] = True  # shown under "More options"
    if f.get("section"):
        out["section"] = str(f["section"])[:40]  # a heading above this field and those after it
    if f.get("icon"):
        if not re.fullmatch(r"[a-z0-9-]{1,30}", str(f["icon"])):
            raise ValueError(f"{name}: icon must be the name of an icon")
        out["icon"] = str(f["icon"])
    if f.get("alt"):  # one of several fields that stand for one another: the form shows one at a time
        if f.get("kind") == "check" or f.get("required") or "default" in f:
            raise ValueError(f"{name}: a field that stands for another is not a check, not required and has no default")
        out["alt"] = str(f["alt"])[:40]
        out["alt_as"] = str(f.get("alt_as") or label)[:40]
    return out


def _field(f, seen: set) -> dict:
    if not isinstance(f, dict):
        raise ValueError("each field is a table with a name and a kind")
    name, kind = str(f.get("name", "")), f.get("kind", "text")
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", name) or name in seen:
        raise ValueError(f"a field needs its own short name of lowercase letters, digits and _ (got {name!r})")
    seen.add(name)
    if kind not in KINDS:
        raise ValueError(f"{name}: kind must be one of {', '.join(KINDS)}")
    flag = f.get("flag")
    if flag is not None and not re.fullmatch(r"-{1,2}[A-Za-z0-9][A-Za-z0-9-]{0,40}", str(flag)):
        raise ValueError(f"{name}: flag must look like --scenes")
    if kind == "check" and not flag:
        raise ValueError(f"{name}: a check needs the flag it adds")
    out = {
        "name": name,
        "kind": kind,
        "label": str(f.get("label") or name)[:80],
        "required": bool(f.get("required")),
        "hint": str(f.get("hint", ""))[:200],
    }
    if flag:
        out["flag"] = str(flag)
    out |= _field_looks(f, name, out["label"])
    if kind in FIELD_KINDS:
        out |= FIELD_KINDS[kind](f, name)
    if "default" in f and kind != "file":
        out["default"] = f["default"]
        try:
            _value(out, f["default"])
        except HikmaError as e:
            raise ValueError(f"default: {e}") from None
    return out


# ---------- from the form to the command ----------


def _text_value(f: dict, v) -> str | None:
    label = f["label"]
    if not isinstance(v, str):
        raise HikmaError(f"{label}: this must be text")
    v = v.strip()
    if not f["long"]:
        v = " ".join(v.split())
    if not v:
        return _value(f, None)
    if len(v) > f["max"] or "\x00" in v:
        raise HikmaError(f"{label}: at most {f['max']} characters")
    return v


def _number_value(f: dict, v) -> str:
    label = f["label"]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not f["min"] <= v <= f["max"]:
        raise HikmaError(f"{label}: a number from {f['min']} to {f['max']}")
    if f["whole"]:
        if v != int(v):
            raise HikmaError(f"{label}: a whole number")
        return str(int(v))
    return repr(float(v))


def _choice_value(f: dict, v) -> str:
    label = f["label"]
    opts = _options(f)
    if v in opts:
        return v
    if not f.get("other"):
        raise HikmaError(f"{label}: choose one of {', '.join(opts[:20]) or 'nothing yet'}")
    return _own_word(label, v)


def _tags_value(f: dict, v) -> str | None:
    label = f["label"]
    picked = [x.strip() for x in v.split(",")] if isinstance(v, str) else v
    if not isinstance(picked, list) or not all(isinstance(x, str) for x in picked):
        raise HikmaError(f"{label}: this is a list of words")
    picked = list(dict.fromkeys(x for x in picked if x))
    if not picked:
        return _value(f, None)
    if len(picked) > f["most"]:
        raise HikmaError(f"{label}: at most {f['most']}")
    opts = _options(f)
    for x in picked:
        if x not in opts:
            if not f.get("other"):
                raise HikmaError(f"{label}: choose from {', '.join(opts[:20]) or 'nothing yet'}")
            if "," in _own_word(label, x):
                raise HikmaError(f"{label}: a word of your own has no comma in it")
    return ", ".join(picked)


def _file_value(f: dict, v) -> str:
    return str(file_path(v, f))


VALUE_KINDS = {"text": _text_value, "number": _number_value, "choice": _choice_value, "tags": _tags_value, "file": _file_value}


def _value(f: dict, v) -> str | None:
    """One field's value as the text given to the program, or None when it is left out."""
    if v is None or v == "":
        if f["required"]:
            raise HikmaError(f"{f['label']}: this is needed")
        return None
    if f["kind"] not in VALUE_KINDS:
        raise HikmaError(f"{f['label']}: unknown kind")
    return VALUE_KINDS[f["kind"]](f, v)


def _own_word(label: str, v) -> str:
    """A choice the person typed where the field allows one of their own: one short line."""
    if not isinstance(v, str) or not v.strip() or len(v) > 80 or re.search(r"[\x00-\x1f]", v):
        raise HikmaError(f"{label}: one short line of text")
    return " ".join(v.split())


def file_path(spec, f: dict) -> Path:
    """A file for a tool: one that was uploaded for it, or one in the outputs folder. Nothing else on the disk."""
    label = f["label"]
    if not isinstance(spec, dict):
        raise HikmaError(f"{label}: choose a file")
    if spec.get("upload"):
        uid = str(spec["upload"])
        found = sorted(f for f in (UPLOADS / uid).glob("*") if f.is_file()) if re.fullmatch(r"[0-9a-f]{12}", uid) else []
        if not found:
            raise HikmaError(f"{label}: that upload is no longer here; send the file again")
        path = found[0]
    elif spec.get("output"):
        inside = file_in(OUTPUTS, str(spec["output"]))
        if not inside:
            raise HikmaError(f"{label}: no such file in the outputs folder")
        path = inside
    else:
        raise HikmaError(f"{label}: choose a file")
    if f["accept"] and path.suffix.lower() not in f["accept"]:
        raise HikmaError(f"{label}: this needs a file ending in {' '.join(f['accept'])}")
    return path


def build(tool: dict, values: dict) -> tuple[list[str], dict]:
    """The command for a filled-in form, and the values as they are shown in the list of runs."""
    if not isinstance(values, dict):
        raise HikmaError("values must be a set of fields")
    unknown = set(values) - {f["name"] for f in tool["fields"]}
    if unknown:
        raise HikmaError(f"unknown field: {sorted(unknown)[0]}")
    argv, tail, shown = list(tool["argv"]), [], {}
    filled: dict[str, str] = {}
    for f in tool["fields"]:
        if f.get("alt") and values.get(f["name"]) not in (None, "", []):
            if f["alt"] in filled:
                raise HikmaError(f"{f['alt']}: give {filled[f['alt']]} or {f['label']}, not both")
            filled[f["alt"]] = f["label"]
    for f in tool["fields"]:
        v = values.get(f["name"], f.get("default") if f["name"] not in values else None)
        if f["kind"] == "check":
            if v not in (None, True, False):
                raise HikmaError(f"{f['label']}: yes or no")
            if v:
                argv.append(f["flag"])
                shown[f["name"]] = True
            continue
        s = _value(f, v)
        if s is None:
            continue
        if f["kind"] == "file":  # the file's own name, without the folder or the upload's number
            shown[f["name"]] = Path(s).name
        else:
            shown[f["name"]] = s[:300]
        flag = f.get("flag")
        if flag and flag.startswith("--"):
            argv.append(f"{flag}={s}")  # one argument: the value can never be read as another option
        elif s.startswith("-"):
            raise HikmaError(f"{f['label']}: this can't start with a hyphen")
        elif flag:
            argv += [flag, s]
        else:
            tail.append(s)
    return argv + tail, shown


# ---------- uploads ----------


def upload(stream, length: int, name: str, source: str = "hikma") -> dict:
    """Save a file sent from the browser for a tool to work on. Read in pieces: recordings and videos are large."""
    if length <= 0:
        raise HikmaError("the file is empty")
    if length > UPLOAD_MAX:
        raise HikmaError(f"files up to {UPLOAD_MAX / 2**30:.0f} GiB")
    name = re.sub(r"[^\w.\- ()]", "_", os.path.basename(str(name or "")))[-120:].lstrip(".")
    if not re.search(r"\.[A-Za-z0-9]{1,8}$", name):
        raise HikmaError("the file needs a name with an ending, such as recording.m4a")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    os.chmod(FOLDER, 0o700)
    prune_uploads()
    if shutil.disk_usage(UPLOADS).free < length + 2 * 2**30:
        raise HikmaError("not enough free disk space for this file")
    uid = uuid.uuid4().hex[:12]
    path, part = UPLOADS / uid / name, UPLOADS / f".{uid}.part"  # a folder of its own, so the tool sees the file's own name
    left = length
    try:
        with open(part, "wb") as f:
            while left > 0:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            raise HikmaError("the upload was cut short; send the file again")
        with open(part, "rb") as f:
            if not filetype.fits(name, f.read(64)):
                raise HikmaError(f"{name} is not the kind of file that its ending says")
        path.parent.mkdir(mode=0o700)
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
    return {"upload": uid, "name": name, "size": length}


def prune_uploads(now: float | None = None) -> int:
    """Remove uploads older than two weeks that no running tool is working on."""
    now = now or time.time()
    with _lock:
        used = {a for r in RUNS.values() if r["status"] in OPEN for a in r.get("argv", [])}
    n = 0
    for f in UPLOADS.glob("*") if UPLOADS.is_dir() else []:
        try:
            if now - f.stat().st_mtime > UPLOAD_DAYS * 86400 and not any(str(f) in a for a in used):
                shutil.rmtree(f) if f.is_dir() else f.unlink()
                n += 1
        except OSError:
            pass
    return n


# ---------- the list of runs ----------


def _load() -> None:
    with _lock:
        if _state["loaded"]:
            return
        _state["loaded"] = True
        try:
            for r in store.read_json(FILE, []):
                RUNS[r["id"]] = r
        except (OSError, ValueError, KeyError, TypeError):
            pass


def _save() -> None:
    with _lock:
        live = [r for r in RUNS.values() if r["status"] in OPEN]
        done = sorted((r for r in RUNS.values() if r["status"] not in OPEN), key=lambda r: -r["started"])
        for r in done[KEEP:]:
            del RUNS[r["id"]]
            (LOGS / f"{r['id']}.log").unlink(missing_ok=True)
        items = live + done[:KEEP]
    store.write_json(FILE, items, indent=None)  # private: what people typed into the forms


def _result(path: str) -> dict:
    p = Path(path)
    out: dict = {"path": str(p), "name": p.name, "type": OUTPUT_TYPES.get(p.suffix.lower(), "file")}
    try:
        if p.resolve().is_relative_to(OUTPUTS.resolve()):
            out["rel"] = p.resolve().relative_to(OUTPUTS.resolve()).as_posix()
        st = p.stat()
        out.update(size=st.st_size, mtime=st.st_mtime)
    except OSError:
        out["missing"] = True
    return out


def parse_ask(line: str) -> dict:
    """A tool's question, from the JSON after `@ask`. Raises HikmaError with what is wrong with it.

    {"id": "stills", "title": "…", "text": "…", "wait": 3600, "otherwise": "what happens when nobody answers",
     "items": [{"id": "1", "label": "Scene 1", "file": "/…/1.png", "text": "…", "edit": true}],
     "choices": [{"id": "go", "label": "Make the clips"}, {"id": "redo", "label": "Redo the marked ones", "marks": true}]}"""
    if len(line.encode()) > ASK_BYTES:
        raise HikmaError("the question is too long")
    try:
        q = json.loads(line)
    except ValueError:
        raise HikmaError("the question is not JSON") from None
    name = lambda v: isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}", v)
    words = lambda v, n: " ".join(v.split())[:n] if isinstance(v, str) else ""
    if not isinstance(q, dict) or not name(q.get("id")) or not words(q.get("title"), 1):
        raise HikmaError("a question needs an id (letters, digits, hyphens) and a title")
    choices = []
    for c in q.get("choices") or []:
        if not isinstance(c, dict) or not name(c.get("id")) or not words(c.get("label"), 1) or c["id"] in {x["id"] for x in choices}:
            raise HikmaError("each choice needs its own id and a label")
        choices.append({"id": c["id"], "label": words(c["label"], 40), "marks": c.get("marks") is True})
    if not 1 <= len(choices) <= 4:
        raise HikmaError("a question needs one to four choices")
    items = []
    for it in q.get("items") or []:
        if not isinstance(it, dict) or not name(it.get("id")) or it["id"] in {x["id"] for x in items}:
            raise HikmaError("each item needs its own id")
        text = it["text"][:2000] if isinstance(it.get("text"), str) else ""
        file = it["file"][:500] if isinstance(it.get("file"), str) and it["file"].startswith("/") else None
        items.append(
            {"id": it["id"], "label": words(it.get("label"), 80) or it["id"], "text": text, "file": file, "edit": it.get("edit") is True}
        )
    if len(items) > ASK_ITEMS:
        raise HikmaError(f"a question can show at most {ASK_ITEMS} items")
    if any(c["marks"] for c in choices) and not items:
        raise HikmaError("a choice that needs marked items needs items")
    wait = q.get("wait")
    wait = max(30, min(float(wait), 7 * 86400)) if isinstance(wait, (int, float)) and not isinstance(wait, bool) else None
    return {
        "id": q["id"],
        "title": words(q["title"], 120),
        "text": q["text"][:600] if isinstance(q.get("text"), str) else "",
        "items": items,
        "choices": choices,
        "wait": wait,
        "otherwise": words(q.get("otherwise"), 160),
    }


def _ask_public(q: dict) -> dict:
    items = [
        {**{k: it[k] for k in ("id", "label", "text", "edit")}, "file": _result(it["file"]) if it["file"] else None} for it in q["items"]
    ]
    return {
        **{k: q[k] for k in ("id", "title", "text", "choices", "otherwise")},
        "items": items,
        "since": q["since"],
        "until": q.get("until"),
    }


def public(r: dict) -> ToolRun:
    tool = TOOLS.get(r["tool"])
    out: ToolRun = {
        "id": r.get("id"),
        "tool": r.get("tool"),
        "label": r.get("label"),
        "icon": r.get("icon"),
        "status": r.get("status"),
        "started": r.get("started"),
        "ended": r.get("ended"),
        "by": r.get("by"),
        "progress": r.get("progress"),
        "text": r.get("text"),
        "shown": r.get("shown"),
        "detail": r.get("detail"),
        "resumes": r.get("resumes"),
        "results": [_result(p) for p in r.get("results", [])],
        "can_resume": bool(r["status"] in ("interrupted", "failed", "cancelled") and tool and tool["resume"] and r.get("job")),
    }
    if r.get("ask") and r["status"] in LIVE:
        out["ask"] = _ask_public(r["ask"])
    if r.get("answered"):
        out["answered"] = r["answered"]
    if r.get("at"):
        out["at"] = r["at"]
    if r.get("after"):
        out["after"] = r["after"]
    return out


def tool_public(t: dict) -> dict:
    fields = []
    for f in t["fields"]:
        g = {k: v for k, v in f.items() if k != "flag"}
        if f.get("from"):  # the choices of a list on the machine, as they are now
            found = list_options(f["from"])
            g["options"] = [o["value"] for o in found]
            g["notes"] = {o["value"]: o["note"] for o in found if o["note"]}
            g["sounds"] = [o["value"] for o in found if o["sound"]]
        fields.append(g)
    return {
        **{k: t[k] for k in ("name", "label", "detail", "icon", "gpu")},
        "fields": fields,
        "resume": bool(t["resume"]),
        "usual": ledger.usual("tool", t["name"]),  # what its past runs took, or None
        "made": t["name"] in _made,  # added in the dashboard: an administrator can change it there
    }


def view() -> dict:
    _load()
    for name in LISTS:  # read the lists before the lock is taken: one of them may be a program
        list_options(name)
    with _lock:
        runs = sorted(RUNS.values(), key=lambda r: -r["started"])
        return {
            "tools": [tool_public(t) for t in TOOLS.values()],
            "runs": [public(r) for r in runs],
            "problems": list(PROBLEMS),
            "upload_max": UPLOAD_MAX,
            "survives_restart": launcher() == "systemd",
            "editor": bool(EDITOR_DIRS),
        }


def summary() -> dict:
    """For the status: how many tools there are, and what is running."""
    _load()
    with _lock:
        live = [r for r in RUNS.values() if r["status"] in LIVE]
        asks = {r["id"]: r["ask"]["title"] for r in live if r.get("ask")}
        running = [{k: r.get(k) for k in ("id", "tool", "label", "icon", "progress", "text", "started", "by")} for r in live]
        for r in running:
            r["gpu"] = bool((TOOLS.get(str(r["tool"])) or {}).get("gpu"))
            if r["id"] in asks:
                r["ask"] = asks[r["id"]]  # it waits for a person's answer to this question
        waiting = sorted((r for r in RUNS.values() if r["status"] == "queued"), key=lambda r: r["queued"])
        queued = [{k: r.get(k) for k in ("id", "tool", "label", "icon", "at", "after")} for r in waiting]
        return {"n": len(TOOLS), "running": running, "queued": queued}


def quiet() -> bool:
    """While a tool that uses the GPU runs, the jobs it queues are its steps: the phone hears about the tool, once."""
    with _lock:
        return any(r["status"] in LIVE and (TOOLS.get(r["tool"]) or {}).get("gpu") for r in RUNS.values())


def log_text(rid: str) -> dict:
    _load()
    if rid not in RUNS:
        raise HikmaError("no such run")
    text = tail_text(LOGS / f"{rid}.log", 60_000)
    return {"id": rid, "text": "\n".join(x for x in text.splitlines() if not x.startswith("@"))}


# ---------- starting, watching, stopping ----------


def launcher() -> str:
    """systemd: the tool runs as its own unit of the user's service manager, so it outlives a dashboard restart.
    process: a plain child process, where there is no such manager."""
    if _state["launcher"] is None:
        ok = shutil.which("systemd-run", path=ENV["PATH"]) and run(["systemctl", "--user", "show", "-p", "Version"], 5)[0] == 0
        _state["launcher"] = "systemd" if ok else "process"
    return _state["launcher"]


def _unit(rid: str) -> str:
    return f"hikma-tool-{rid}.service"


def _launch(r: dict, argv: list[str]) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    os.chmod(FOLDER, 0o700)
    log = LOGS / f"{r['id']}.log"
    answers = ANSWERS / r["id"]  # where a tool that asks a question finds the answer
    answers.mkdir(parents=True, exist_ok=True)
    os.chmod(answers, 0o700)
    env = {"PATH": ENV["PATH"], "PYTHONUNBUFFERED": "1", "HIKMA_TOOL_RUN": r["id"], "HIKMA_TOOL_ANSWERS": str(answers)}
    held = booking.claim()
    if held:  # it was started by the holder, or "anyway": the tool itself need not wait for the booking to end
        mine = held["id"] == r.get("claim") or (booking.passes(held) and not booking.over())
        env["HIKMA_CLAIM" if mine else "HIKMA_OVER"] = held["id"]
    r["launcher"] = launcher()
    if r["launcher"] == "systemd":
        cmd = ["systemd-run", "--user", "--quiet", f"--unit={_unit(r['id'])}", f"--description=Hikma tool: {r['label']}"]
        cmd += [f"--property=StandardOutput=append:{log}", f"--property=StandardError=append:{log}", "--property=RemainAfterExit=yes"]
        cmd += ["--property=TimeoutStopSec=20", f"--working-directory={HOME}", *(f"--setenv={k}={v}" for k, v in env.items()), "--", *argv]
        code, out = run(cmd, 20)
        if code:
            raise HikmaError(f"the tool could not be started: {out[:300]}")
    else:
        with open(log, "ab") as f:
            PROCS[r["id"]] = subprocess.Popen(
                argv, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=HOME, env={**ENV, **env}, start_new_session=True
            )
    _watch()


def _where(r: dict) -> tuple[str, int | None]:
    """running, done, failed, gone (cut off: no trace of it is left) or unknown (ask again later), and its exit code."""
    if r.get("launcher") == "systemd":
        code, out = run(
            [
                "systemctl",
                "--user",
                "show",
                _unit(r["id"]),
                "-p",
                "LoadState",
                "-p",
                "ActiveState",
                "-p",
                "SubState",
                "-p",
                "ExecMainStatus",
            ],
            10,
        )
        d = dict(x.split("=", 1) for x in out.splitlines() if "=" in x)
        if code or "LoadState" not in d:
            return "unknown", None
        if d["LoadState"] == "not-found" or d.get("ActiveState") == "inactive":
            return "gone", None
        status = int(d["ExecMainStatus"]) if d.get("ExecMainStatus", "").isdigit() else None
        if d.get("ActiveState") == "failed":
            return "failed", status
        if d.get("SubState") == "exited":
            return ("done" if status == 0 else "failed"), status
        return "running", None
    p = PROCS.get(r["id"])
    if p is None:
        return "gone", None
    code = p.poll()
    return ("running", None) if code is None else (("done" if code == 0 else "failed"), code)


def _tidy(r: dict) -> None:
    """Let go of a finished run's unit or process."""
    if r.get("launcher") == "systemd":
        run(["systemctl", "--user", "stop", _unit(r["id"])], 30)
        run(["systemctl", "--user", "reset-failed", _unit(r["id"])], 10)
    else:
        PROCS.pop(r["id"], None)


def _read(r: dict) -> None:
    """Take in what the tool printed since the last look."""
    try:
        with open(LOGS / f"{r['id']}.log", "rb") as f:
            f.seek(r.get("pos", 0))
            data = f.read(1 << 20)
    except OSError:
        return
    end = data.rfind(b"\n")
    if end < 0:
        return
    r["pos"] = r.get("pos", 0) + end + 1
    for line in data[:end].decode(errors="replace").splitlines():
        line = line.strip()
        if line.startswith("@progress "):
            m = re.match(r"@progress\s+(\d{1,3})\s*(.*)", line)
            if m:
                r["progress"], r["text"] = min(100, int(m.group(1))), m.group(2)[:200]
        elif line.startswith("@result "):
            path = line[8:].strip()
            if path and path not in r["results"] and len(r["results"]) < 40:
                r["results"].append(path)
        elif line.startswith("@job "):
            r["job"] = line[5:].strip()[:500]
        elif line.startswith("@ask "):
            _asked(r, line[5:])
        elif line.startswith("@answered"):  # the tool took an answer, or stopped waiting for one
            if (q := r.get("ask")) and line[9:].strip() in ("", q["id"]):
                r["ask"] = None
        elif line:
            r["last"] = line[:300]


def _asked(r: dict, line: str) -> None:
    """A tool printed a question. It is shown on its run, and the phone hears that the tool waits."""
    try:
        q = parse_ask(line)
    except HikmaError as e:
        r["last"] = f"its question could not be shown: {e}"
        return
    if (ANSWERS / r["id"] / f"{q['id']}.json").exists():
        return  # asked again after being carried on: the answer given before the stop is still there for the tool
    now = time.time()
    r["ask"] = {**q, "since": now, "until": now + q["wait"] if q["wait"] else None}
    r.pop("answered", None)
    events.log_event("ask", f"{r['label']} waits for your answer: {q['title']}", r["by"])


def tool_answer(body: dict, source: str = "hikma") -> str:
    """Answer the question a running tool asked: {id: run, ask: question id, choice: id, marks: {item id: {text}}}.
    The answer is a file the tool waits for; nothing a person types becomes part of a command."""
    _load()
    with _lock:
        r = RUNS.get(str(body.get("id", "")))
        q = r.get("ask") if r and r["status"] in LIVE else None
        if not r or not q or q["id"] != str(body.get("ask", "")):
            raise HikmaError("that question is no longer open")
        choice = next((c for c in q["choices"] if c["id"] == body.get("choice")), None)
        if not choice:
            raise HikmaError("choose one of: " + ", ".join(c["label"] for c in q["choices"]))
        items = {it["id"]: it for it in q["items"]}
        raw = body.get("marks") or {}
        if not isinstance(raw, dict) or not set(raw) <= set(items):
            raise HikmaError("marks must name items of the question")
        marks = {}
        for k, v in raw.items():
            text = v.get("text") if isinstance(v, dict) else None
            if text is not None and (not items[k]["edit"] or not isinstance(text, str)):
                raise HikmaError(f"the text of {items[k]['label']} cannot be changed")
            marks[k] = {"text": text[:2000]} if text is not None and text.strip() and text != items[k]["text"] else {}
        if choice["marks"] and not marks:
            raise HikmaError(f"mark at least one item for “{choice['label']}”")
        said = {"ask": q["id"], "choice": choice["id"], "marks": marks if choice["marks"] else {}, "by": source, "t": time.time()}
        store.write_json(ANSWERS / r["id"] / f"{q['id']}.json", said, backup=False)
        r["ask"], r["answered"] = None, {"ask": q["id"], "title": q["title"], "choice": choice["label"], "t": time.time()}
        _save()
    events.log_event("action", f"{r['label']}: “{choice['label']}” was answered to “{q['title']}”", source)
    return f"Answered: {choice['label']}"


def _took(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600} h {s % 3600 // 60} min" if s >= 3600 else f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def _finish(r: dict, status: str, detail: str = "") -> None:
    r.update(status=status, ended=time.time(), detail=detail, ask=None)  # a run that has ended asks nothing
    took = r["ended"] - r["started"]
    ledger.finished(
        "tool:" + r["id"],
        {
            "kind": "tool",
            "name": r["tool"],
            "label": r["label"],
            "what": "tool",
            "ok": status == "done",
            "status": status,
            "took": int(took),
            "by": r["by"],
        },
    )
    if status == "done":
        r["progress"] = 100
        made = f": {Path(r['results'][0]).name}" if r["results"] else ""
        events.log_event("job_done", f"{r['label']} finished in {_took(took)}{made}", r["by"], {"took": int(took)})
    elif status == "failed":
        events.log_event("job_failed", f"{r['label']} failed: {detail or 'see its log'}", r["by"], {"took": int(took)})
    elif status == "interrupted":
        events.log_event("error", f"{r['label']} was cut off after {_took(took)}", r["by"])
    _save()


def _seen(r: dict) -> tuple:
    """What a look at a run can change; the runs are saved when it did."""
    return (r.get("progress"), r.get("text"), len(r["results"]), r.get("job"), (r.get("ask") or {}).get("since"))


def tick() -> None:
    """One look at every running tool: read its new lines, and notice when it has ended."""
    with _lock:
        live = [r for r in RUNS.values() if r["status"] in LIVE]
    for r in live:
        where, code = _where(r)
        with _lock:
            if r["status"] not in LIVE:  # cancelled meanwhile
                continue
            before = _seen(r)
            _read(r)
            if where in ("done", "failed"):
                _tidy(r)
                _finish(r, where, "" if where == "done" else (r.get("last") or f"it ended with code {code}"))
            elif where == "gone":
                _finish(r, "interrupted", "it was cut off")
            elif before != _seen(r):
                _save()


def _watch() -> None:
    with _lock:
        if _state["watching"]:
            return
        _state["watching"] = True

    def loop() -> None:
        while True:
            time.sleep(1.5)
            try:
                tick()
            except Exception as e:  # noqa: BLE001 - a watcher that dies would leave every run "running" for ever
                log.error("tools", "the watcher of the runs failed", e)

    threading.Thread(target=loop, daemon=True).start()


def _busy(tool: dict) -> None:
    with _lock:
        for r in RUNS.values():
            if r["status"] not in LIVE:
                continue
            if r["tool"] == tool["name"]:
                raise HikmaError(f"{tool['label']} is already running; wait for it or cancel it")
            if tool["gpu"] and (TOOLS.get(r["tool"]) or {}).get("gpu"):
                raise HikmaError(f"{r['label']} is running and uses the GPU too; wait for it or cancel it")


def _due(at, now: float | None = None) -> float:
    """ "07:30" as the next time the clock shows it."""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(at).strip())
    if not m:
        raise HikmaError("give the time as HH:MM, such as 23:30")
    now = time.time() if now is None else now
    t = time.localtime(now)
    due = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, int(m.group(1)), int(m.group(2)), 0, 0, 0, -1))
    return due if due > now else due + 86400


def _into(tool: dict, name) -> dict:
    """The file field of a following step that takes what the step before it made."""
    files = [f for f in tool["fields"] if f["kind"] == "file"]
    f = next((f for f in files if f["name"] == name), None) if name else (files[0] if len(files) == 1 else None)
    if not f:
        raise HikmaError(
            f"{tool['label']}: say which of its files is the result of the step before" if files else f"{tool['label']} takes no file"
        )
    return f


def _without(tool: dict, name: str) -> dict:
    return {**tool, "fields": [f for f in tool["fields"] if f["name"] != name]}


def _handed(prev: dict, f: dict) -> Path:
    """What the step before made, for this field: its first result of a kind the field takes."""
    for path in prev.get("results", []):
        p = Path(path)
        if p.is_file() and (not f["accept"] or p.suffix.lower() in f["accept"]):
            return p
    kinds = f" ending in {' '.join(f['accept'])}" if f["accept"] else ""
    raise HikmaError(f"{prev['label']} made no file{kinds} to carry on with")


def _new(tool: dict, source: str, status: str, argv: list[str], shown: dict, **more) -> dict:
    now = time.time()
    r = {
        "id": uuid.uuid4().hex[:10],
        "tool": tool["name"],
        "label": tool["label"],
        "icon": tool["icon"],
        "status": status,
        "started": now,
        "ended": None,
        "by": source,
        "progress": None,
        "text": "",
        "shown": shown,
        "argv": argv,
        "results": [],
        "job": None,
        "detail": "",
        "resumes": 0,
        "pos": 0,
    }
    if status == "queued":
        held = booking.claim()
        r.update(queued=now, claim=held["id"] if held and booking.passes(held) else None, **more)
    return r


def tool_run(body: dict, source: str = "hikma") -> dict:
    """Start a tool now, or with `queue` (or `at`: "HH:MM") when it can. `then`: tools that follow, each working on
    what the one before it made: [{"tool": …, "values": {…}, "into": "<its file field>"}]."""
    _load()
    tool = TOOLS.get(str(body.get("tool", "")))
    if not tool:
        raise HikmaError("no such tool")
    argv, shown = build(tool, body.get("values") or {})
    then = body.get("then") or []
    if not isinstance(then, list) or len(then) > CHAIN or not all(isinstance(x, dict) for x in then):
        raise HikmaError(f"at most {CHAIN} tools can follow the first")
    steps = []
    for x in then:  # every step is checked before anything starts
        t = TOOLS.get(str(x.get("tool", "")))
        if not t:
            raise HikmaError("no such tool")
        f = _into(t, x.get("into"))
        values = x.get("values") or {}
        if isinstance(values, dict) and f["name"] in values:
            raise HikmaError(f"{t['label']}: {f['label']} is the result of the step before")
        part, part_shown = build(_without(t, f["name"]), values)
        steps.append((t, f, values, part, {**part_shown, f["name"]: "the result of the step before"}))
    at = _due(body["at"]) if body.get("at") else None
    wait = bool(body.get("queue")) or at is not None
    with _lock:
        if sum(r["status"] == "queued" for r in RUNS.values()) + len(steps) + wait > QUEUE:
            raise HikmaError(f"at most {QUEUE} runs can wait; remove one first")
        if not wait:
            _busy(tool)
            if tool["gpu"]:
                booking.check(f"Starting {tool['label']}", source)
        r = _new(tool, source, "queued" if wait else "running", argv, shown, **({"at": at} if at else {}))
        RUNS[r["id"]] = r
        if not wait:
            try:
                _launch(r, argv)
            except HikmaError:
                del RUNS[r["id"]]
                raise
        before = r
        for t, f, values, part, part_shown in steps:
            nxt = _new(t, source, "queued", part, part_shown, after=before["id"], into=f["name"], values=values)
            nxt["queued"] = before.get("queued", before["started"]) + 0.001  # keeps the order of the steps
            RUNS[nxt["id"]] = before = nxt
        _save()
    follow = f", then {', '.join(t['label'] for t, *_ in steps)}" if steps else ""
    if wait:
        when = f" for {time.strftime('%H:%M', time.localtime(at))}" if at else ""
        events.log_event("action", f"{tool['label']} added to the queue{when}{follow}", source)
        return {"message": f"{tool['label']} waits in the queue{when}", "id": r["id"]}
    events.log_event("job", f"{tool['label']} started{follow}", source)
    return {"message": f"{tool['label']} started", "id": r["id"]}


def _drop(r: dict, why: str, kind: str = "error") -> None:
    """A run that waited and will not start."""
    r.update(status="cancelled", ended=time.time(), detail=why)
    events.log_event(kind, f"{r['label']} was not started: {why}", r["by"])


def pump(comfy_busy: bool = False, now: float | None = None) -> int:
    """Start what waits and can start now. The sampler calls this every few seconds. Returns how many it started."""
    _load()
    now = time.time() if now is None else now
    started = 0
    with _lock:
        waiting = sorted((r for r in RUNS.values() if r["status"] == "queued"), key=lambda r: r["queued"])
        changed = False
        for r in waiting:
            tool, prev = TOOLS.get(r["tool"]), None
            if not tool:
                _drop(r, "its tool is no longer there")
                changed = True
                continue
            if r.get("after"):
                prev = RUNS.get(r["after"])
                if not prev or prev["status"] in ("failed", "cancelled"):
                    _drop(r, "the step before it did not finish")
                    changed = True
                    continue
                if prev["status"] != "done":
                    continue  # still running, waiting, or cut off and to be carried on
            if r.get("at") and now < r["at"]:
                continue
            try:
                _busy(tool)
            except HikmaError:
                continue
            if tool["gpu"]:
                held = booking.claim()
                if comfy_busy or (held and held["id"] != r.get("claim")):
                    continue
            try:
                if prev:
                    f = _into(tool, r.get("into"))
                    rel = _handed(prev, f)
                    argv, shown = build(
                        {**tool, "fields": [{**x, "kind": "text", "long": False, "max": 4000} if x is f else x for x in tool["fields"]]},
                        {**(r.get("values") or {}), f["name"]: str(rel)},
                    )
                    shown[f["name"]] = rel.name
                else:
                    argv, shown = r["argv"], r["shown"]
                r.update(status="running", started=now, argv=argv, shown=shown)
                r.pop("values", None)
                _launch(r, argv)
            except HikmaError as e:
                r["status"] = "queued"
                _drop(r, str(e))
                changed = True
                continue
            started += 1
            changed = True
            events.log_event("job", f"{r['label']} started" + (f" on what {prev['label']} made" if prev else " from the queue"), r["by"])
        if changed:
            _save()
    return started


def tool_resume(body: dict, source: str = "hikma", auto: bool = False) -> dict:
    """Carry on a run that was cut off, failed or was cancelled, from the work it kept."""
    _load()
    with _lock:
        r = RUNS.get(str(body.get("id", "")))
        tool = TOOLS.get(r["tool"]) if r else None
        if not r or not tool:
            raise HikmaError("no such run")
        if r["status"] in LIVE:
            raise HikmaError("it is still running")
        if not tool["resume"] or not r.get("job"):
            raise HikmaError("this tool keeps no work to carry on from; start it again")
        _busy(tool)
        if tool["gpu"] and not auto:
            booking.check(f"Carrying on {tool['label']}", source)
        argv = tool["argv"] + [a.replace("{job}", r["job"]) for a in tool["resume"]]
        r.update(status="running", ended=None, detail="", resumes=r.get("resumes", 0) + 1)
        try:
            _launch(r, argv)
        except HikmaError as e:
            _finish(r, "failed", str(e))
            raise
        _save()
    events.log_event("job", f"{r['label']} carried on" + (" by itself after the stop" if auto else ""), source)
    return {"message": f"{r['label']} carries on where it stopped", "id": r["id"]}


def _wait_again(before: dict[str, dict]) -> str:
    """Runs that were taken off the queue wait again, at the place they had."""
    with _lock:
        for k, x in before.items():
            if RUNS.get(k, {}).get("status") != "queued":
                RUNS[k] = x
        _save()
    return "Back in the queue"


def tool_cancel(body: dict, source: str = "hikma") -> str:
    _load()
    with _lock:
        r = RUNS.get(str(body.get("id", "")))
        if r and r["status"] == "queued":
            before = {k: dict(x) for k, x in RUNS.items() if x["status"] == "queued"}
            undo.offer(f"took {r['label']} off the queue", lambda: _wait_again(before))
            _drop(r, "you took it off the queue", "action")
            for x in RUNS.values():  # what was to follow it goes too
                if x["status"] == "queued" and x.get("after") == r["id"]:
                    r = x
                    _drop(x, "the step before it did not finish", "action")
            _save()
            return "Taken off the queue"
        if not r or r["status"] not in LIVE:
            raise HikmaError("that run is not running")
        _read(r)
        r["status"] = "cancelling"
    if r.get("launcher") == "systemd":
        run(["systemctl", "--user", "stop", _unit(r["id"])], 40)  # SIGTERM first, so the tool can stop the jobs it queued
        run(["systemctl", "--user", "reset-failed", _unit(r["id"])], 10)
    else:
        p = PROCS.pop(r["id"], None)
        if p and p.poll() is None:
            try:
                os.killpg(p.pid, 15)
                p.wait(20)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, 9)
            except ProcessLookupError:
                pass
    with _lock:
        _read(r)
        _finish(r, "cancelled", "you stopped it")
    events.log_event("action", f"{r['label']} stopped", source)
    return f"{r['label']} stopped"


def tool_forget(body: dict, source: str = "hikma") -> str:
    """Take finished runs off the list (their results stay where they are)."""
    _load()
    with _lock:
        named = body["ids"] if isinstance(body.get("ids"), list) else [body["id"]] if body.get("id") else None
        ids = [k for k, r in RUNS.items() if r["status"] not in OPEN and (named is None or k in named)]
        if named is not None and not ids:
            raise HikmaError("that run is still running or waiting, or is not on the list")
        gone = {k: (RUNS[k], tail_text(LOGS / f"{k}.log", 2_000_000)) for k in ids}
        for k in ids:
            del RUNS[k]
            (LOGS / f"{k}.log").unlink(missing_ok=True)
            shutil.rmtree(ANSWERS / k, ignore_errors=True)
        _save()

    def back() -> str:
        with _lock:
            for k, (r, printed) in gone.items():
                RUNS[k] = r
                if printed:
                    store.write_text(LOGS / f"{k}.log", printed)
            _save()
        return "Back on the list" if len(gone) == 1 else f"{len(gone)} are back on the list"

    undo.offer("took finished tool runs off the list", back)
    return f"{len(ids)} removed from the list" if len(ids) != 1 else "Removed from the list"


def start(wait: float = 90) -> None:
    """When the dashboard service starts: pick up tools that are still running, and deal with those that were cut off."""
    _load()
    with _lock:
        live = [r for r in RUNS.values() if r["status"] in LIVE or r["status"] == "cancelling"]
    again, alone = [], 0
    booted = time.time() - float((read("/proc/uptime") or "0").split()[0])
    for r in live:
        where, _ = ("gone", None) if r["status"] == "cancelling" else _where(r)
        if where in ("gone", "unknown") and r.get("launcher") != "systemd":
            where = "gone"  # a plain child process ended with the dashboard that started it
        if where != "gone":
            continue  # still running, or just ended: the watcher takes it from here
        with _lock:
            _read(r)
            tool = TOOLS.get(r["tool"])
            carry = (
                AUTO_RESUME and tool and tool["resume"] and r.get("job") and r.get("resumes", 0) < RESUMES and r["status"] != "cancelling"
            )
            _finish(r, "cancelled" if r["status"] == "cancelling" else "interrupted", "it was cut off")
            if carry:
                again.append(r["id"])
            elif r["status"] == "interrupted" and (r.get("started") or 0) > booted:
                alone += 1  # the computer stayed on, so it should have stayed too
    waiting = sum(r["status"] in (*LIVE, "queued") for r in RUNS.values())
    levels.went_on(kept=waiting + len(again), lost=alone)
    if live:
        _watch()
    if again:

        def later() -> None:
            time.sleep(wait)  # the services it needs are still starting
            for rid in again:
                try:
                    tool_resume({"id": rid}, "hikma", auto=True)
                except HikmaError as e:
                    log.error("tools", "a run could not be carried on", e, run=rid)

        threading.Thread(target=later, daemon=True).start()


# ---------- tools added in the dashboard ----------

TOOL_KEYS = ("name", "label", "detail", "icon", "gpu", "command", "resume", "fields")
FIELD_KEYS = (
    *("name", "kind", "label", "required", "hint", "flag", "long", "max", "min", "step", "options", "from", "other", "most", "accept"),
    *("default", "advanced", "section", "icon", "alt", "alt_as"),
)


def _in_editor_dirs(program: str) -> bool:
    """A tool made in the dashboard may only run a program that sits in a folder the owner named in the settings."""
    try:
        parent = Path(program).parent.resolve()
        return any(parent == Path(os.path.expanduser(d)).resolve() for d in EDITOR_DIRS)
    except OSError:
        return False


def _read_made() -> list[dict]:
    v = store.read_json(MADE, [])
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _write_made(items: list[dict]) -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    os.chmod(FOLDER, 0o700)
    store.write_json(MADE, items)


def _checked(raw: dict, taken: dict) -> dict:
    """One tool made in the dashboard, checked as one from the settings is, and for where its program is."""
    name = str(raw.get("name", ""))
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,23}", name):
        raise ValueError("a tool needs a short name of lowercase letters, digits and hyphens")
    if name in taken:
        raise ValueError("a tool in the settings file has that name")
    if len(raw.get("fields") or []) > 30 or len(raw.get("command") or []) > 40:
        raise ValueError("at most 30 fields and 40 words in the command")
    tool = _tool(name, raw)
    if not _in_editor_dirs(tool["argv"][0]):
        raise ValueError(f"the program must be in one of the folders the settings name for this: {', '.join(EDITOR_DIRS) or 'none yet'}")
    return tool


def load_tools() -> None:
    """The tools of the settings file, then those added in the dashboard (only while the settings allow that)."""
    tools_now, problems = dict(_from_settings), list(_settings_problems)
    made = {}
    for raw in _read_made() if EDITOR_DIRS else []:
        try:
            tools_now[str(raw.get("name"))] = _checked(raw, tools_now)
            made[str(raw.get("name"))] = raw
        except ValueError as e:
            problems.append(f"{raw.get('name')}: {e}")
    with _lock:
        TOOLS.clear()
        TOOLS.update(tools_now)
        PROBLEMS[:] = problems
        _made.clear()
        _made.update(made)


def editor_view() -> dict:
    """For the form that adds a tool: is it allowed here, which programs can be chosen, and the tools made so far."""
    programs = []
    for d in EDITOR_DIRS:
        try:
            folder = Path(os.path.expanduser(d))
            programs += sorted(str(f) for f in folder.iterdir() if f.is_file() and os.access(f, os.X_OK))[:200]
        except OSError:
            pass
    return {
        "enabled": bool(EDITOR_DIRS),
        "dirs": list(EDITOR_DIRS),
        "programs": programs,
        "made": list(_made.values()),
        "kinds": list(KINDS),
        "lists": sorted(LISTS),
    }


def tool_save(body: dict, source: str = "hikma") -> str:
    """Add a tool, or change one that was added here. A tool is a program that runs on this computer: administrators only."""
    if not EDITOR_DIRS:
        raise HikmaError(
            "adding tools here is turned off: name the folders of your programs under [tools] editor_dirs in the settings file"
        )
    raw = body.get("tool")
    if not isinstance(raw, dict):
        raise HikmaError("give the tool")
    raw = {k: raw[k] for k in TOOL_KEYS if k in raw}
    raw["fields"] = [
        {k: f[k] for k in FIELD_KEYS if k in f and f[k] not in (None, "")} for f in raw.get("fields") or [] if isinstance(f, dict)
    ]
    try:
        tool = _checked(raw, _from_settings)
    except (ValueError, TypeError) as e:
        raise HikmaError(str(e)) from None
    with _lock:
        if any(r["tool"] == tool["name"] and r["status"] in OPEN for r in RUNS.values()):
            raise HikmaError(f"{tool['label']} is running or waiting; change it afterwards")
        new = tool["name"] not in _made
        _write_made([x for x in _read_made() if x.get("name") != tool["name"]] + [raw])
        load_tools()
    events.log_event("action", f"Tool {tool['label']} {'added' if new else 'changed'} ({Path(tool['argv'][0]).name})", source)
    return f"{tool['label']} {'added' if new else 'saved'}"


def tool_delete(body: dict, source: str = "hikma") -> str:
    name = str(body.get("name", ""))
    with _lock:
        if name not in _made:
            raise HikmaError("that tool was not added here; a tool from the settings file is removed there")
        if any(r["tool"] == name and r["status"] in OPEN for r in RUNS.values()):
            raise HikmaError("it is running or waiting; remove it afterwards")
        label = TOOLS[name]["label"]
        was = _read_made()
        _write_made([x for x in was if x.get("name") != name])
        load_tools()

    def back() -> str:
        with _lock:
            _write_made([*(x for x in _read_made() if x.get("name") != name), *(x for x in was if x.get("name") == name)])
            load_tools()
        return f"{label} is back"

    undo.offer(f"removed the tool {label}", back)
    events.log_event("action", f"Tool {label} removed", source)
    return f"{label} removed"


# read the settings last: checking a field's default needs the functions above
_opts = CFG["tools"]
LISTS, _list_problems = parse_lists(_opts.get("lists", {}))
WORDS, _word_problems = parse_words(_opts.get("words", {}))
_from_settings, _settings_problems = parse(_opts.get("list", []))
_settings_problems = _list_problems + _word_problems + _settings_problems
UPLOAD_MAX = int(float(_opts.get("upload_max_gib", 4)) * 2**30)
AUTO_RESUME = bool(_opts.get("auto_resume", True))
EDITOR_DIRS = [str(d) for d in _opts.get("editor_dirs") or [] if isinstance(d, str) and d]
TOOLS: dict[str, dict] = {}
PROBLEMS: list[str] = []
_made: dict[str, dict] = {}
load_tools()

ACTIONS = {
    "tool-run": lambda b, src: tool_run(b, src),
    "tool-resume": lambda b, src: tool_resume(b, src),
    "tool-cancel": lambda b, src: tool_cancel(b, src),
    "tool-forget": lambda b, src: tool_forget(b, src),
    "tool-answer": lambda b, src: tool_answer(b, src),
    "tool-save": lambda b, src: tool_save(b, src),
    "tool-delete": lambda b, src: tool_delete(b, src),
}
GET = {
    "/api/tools": lambda p: view(),
    "/api/tool-words": lambda p: WORDS.get(p.get("lang", ""), {}),
    "/api/tool-log": lambda p: log_text(p.get("id", "")),
    "/api/tool-editor": lambda p: editor_view(),
}
