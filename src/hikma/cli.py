"""hikma: control this AI server from the command line or the web dashboard.

  hikma status [--json]                 everything at a glance, with alerts
  hikma mode chat|video|on|off          one-click setups:
                                          chat  = chat, speech, Open WebUI on; default model loaded; ComfyUI memory freed
                                          video = ComfyUI on; the chat model is unloaded only when the largest video job
                                                  measured here would not fit beside it (--unload: always)
                                          on    = start everything        off = stop everything (frees all AI memory)
  hikma start|stop|restart <service>    chat, speech, comfyui, openwebui, comfy-idle, or all
  hikma boot <service> on|off           start at boot (comfyui, comfy-idle, openwebui)
  hikma models                          chat models and their state
  hikma load|unload <model>             load or unload a chat model (one at a time). A load is refused when
                                          it would leave too little memory free (the computer can freeze);
                                          add --force to load anyway
  hikma fit [--json]                    memory each chat model needs and whether it fits right now
  hikma free-comfy                      unload ComfyUI's models now (refused while generating)
  hikma share <name> on|off             Tailscale sharing: chat, speech, comfyui, openwebui, dashboard
  hikma ssh on|off                      Tailscale SSH
  hikma power [performance|balanced|power-saver]
  hikma logs <service> [-n N]           service logs
  hikma events [-n N]                   activity: who changed what, jobs started/finished
  hikma notify [status|on|off|test]     phone alerts (ntfy app, private over Tailscale)
  hikma jobs [--json]                   what chat and ComfyUI are working on now, and recent jobs
  hikma gpu                             who has booked the GPU, and what uses it now
  hikma gpu claim <minutes> [why…] [--as <name>]
                                        book the GPU: while it is booked, Hikma starts no tool, job, mode change or
                                          model load for anybody else. Prints the booking's id; pass it with your own
                                          commands as --claim <id> (or HIKMA_CLAIM). Anybody can add --over instead
  hikma gpu release [<id>] [--as <name>]   end the booking
  hikma gpu wait [--minutes N]          return once the GPU is free: nothing booked by others, no job, tool or chat request
  hikma cancel [<job id>]               stop the running ComfyUI job, or remove a queued one
  hikma clear-queue                     remove every queued ComfyUI job (the running one continues)
  hikma rerun <job id> [--same-seed]    queue a finished ComfyUI job again (new seed by default)
  hikma default-model [<model>]         show or set the model that Chat mode loads
  hikma inventory                       installed model files, which chat model uses each, free disk
  hikma hf-search <text> [--all]        search Hugging Face (GGUF only unless --all)
  hikma hf-files <owner/name>           list a repository's model files
  hikma model-updates [check [--cards] [--names]]
                                        newer models than the ones installed: the last list, or start a check
                                        (--cards: the loaded chat model reads each new model's page;
                                        --names: also search for files with no known source, by file name)
  hikma side-by-side [<model> <model> [--blind]]
                                        the same prompts to two chat models, one after the other: the past runs with
                                        your picks, or start a run (uses the GPU; puts back the model that was loaded)
  hikma chat-keys                       keys of the chat API: who has one, what each used, and the address they open
  hikma chat-key new <name> [--daily <tokens>]   make a key (printed once; nobody can show it again)
  hikma chat-key off|on|remove <name>   stop a key for a while, let it work again, or take it away
  hikma chat-key limit <name> <tokens>  tokens a day for a key (0: no limit)
  hikma download <owner/name> <file>... [--comfy <folder>] [--folder <name>] [--as <id>] [--ctx N]
                                        download (verified) into the chat models (--folder: under that name),
                                        or a ComfyUI folder;
                                        --as adds it to the chat server's list under that name
  hikma remove-model <id> [--delete-files]   take a chat model off the list (and delete its files)
  hikma model-set <id> [--ctx N|auto] [--thinking N|off|default] [--lora <file>|none] [--template <file>|none]
                                        change a chat model's context length, thinking limit, LoRA or chat template
  hikma tasks [cancel <id>]             downloads and updates running in the background
  hikma updates [check|install]         system package updates
  hikma doctor                          is everything set up? shows what's missing and how to fix it
  hikma crashes                         sudden stops: when, the likely cause, and the last readings
  hikma demo [--port N]                 the dashboard on made-up data (default port 8099): to try it without the hardware
  hikma install [--no-start]            set Hikma up for this user: starter settings and the dashboard as a service
  hikma cut-off [run|dismiss]           jobs a sudden stop cut off: list them, run them again, or forget them
  hikma backup                          save Hikma's settings in the data folder (newest 14 kept)
  hikma cleanup <docker|journal|comfy-temp|staging>
  hikma restore <file> [--all]          put a saved backup back: settings and schedule (--all: alerts, webhooks,
                                        Create templates and model notes too). What was there is kept beside it
  hikma reboot [--force]                restart the computer (refused while a job or update runs, unless --force)
  hikma version                         which Hikma this is
  hikma mcp                             the dashboard as tools for an AI session (Model Context Protocol on stdin/stdout)
  hikma serve [--port 8090]             run the web dashboard (normally hikma.service)

Add --help to a command to see only its part of this text.
The same actions are available over HTTP: GET /api/status, POST /api/<action> (see /api/help).
"""

import difflib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from . import (
    __version__,
    admin,
    beside,
    blackbox,
    booking,
    chatkeys,
    comfy,
    doctor,
    events,
    health,
    llm,
    modes,
    newer,
    notify,
    recovery,
    server,
    services,
    settings,
    status,
    system,
    tailscale,
    ups,
)
from .config import DASH_PORT, DASH_UNIT, SERVICES
from .util import NET_ERRORS, HikmaError, http, human_bytes


def print_fit(plans, as_json=False) -> None:
    if as_json:
        return print(json.dumps(plans, indent=1))
    if not plans:
        return print("the chat server is not running")
    p0 = plans[0]
    print(
        f"Available now {p0['available'] / llm.GIB:.1f} GiB; kept free {p0['reserve'] / llm.GIB:.0f} GiB"
        + (" (more while a ComfyUI job runs)" if p0["comfy_job"] else "")
    )
    for p in plans:
        verdict = "loaded" if p["status"] in ("loaded", "loading") else ("fits" if p["ok"] else "TOO BIG now")
        after = "in use now" if verdict == "loaded" else f"-> leaves {p['left'] / llm.GIB:6.1f} GiB  {verdict}"
        print(f"  {p['model']:<20} needs {p['need'] / llm.GIB:5.1f} GiB (KV cache {(p.get('kv_cache') or 0) / llm.GIB:4.1f})  {after}")


def print_status(s) -> None:
    m = s["machine"]
    g = m.get("gpu", {})
    print(f"AI server  {s['host'] or ''}   mode: {s.get('mode') or 'mixed'}")
    for a in s.get("alerts", []):
        print(f"  ! {a['text']}")
    if s.get("ups"):
        print(f"  UPS   {s['ups']['name']}: {s['ups']['status']}, {ups.left(s['ups'])}")
    if g:
        print(
            f"  GPU   {human_bytes(g['mem_used'])} / {human_bytes(g['mem_total'])}  busy {g['busy']}%  "
            f"{g['temp']:.0f}°C  {g['power'] or '?'} W"
        )
        parts = [f"{b['name']} {human_bytes(b['bytes'])}" for b in s.get("gpu_breakdown", []) if b["bytes"] > 2**28]
        if parts:
            print("        " + " · ".join(parts))
    print(
        f"  RAM   {human_bytes(m['ram']['used'])} / {human_bytes(m['ram']['total'])}   "
        f"disk {human_bytes(m['disk']['used'])} / {human_bytes(m['disk']['total'])}   "
        f"power profile {m['power_profile']}"
    )
    print("\nServices")
    for v in s["services"]:
        state = v["active"] + (f" ({v['sub']})" if v.get("sub") and v["sub"] not in ("running",) else "")
        health = "" if "healthy" not in v else ("" if v["healthy"] else "  NOT RESPONDING")
        print(f"  {v['name']:<11} {state:<26} boot:{'on ' if v['boot'] else 'off'}  {v['label']}{health}")
    print("\nChat models" + ("" if s["models"] is not None else ": chat server not running"))
    for mdl in s["models"] or []:
        extra = f"  last {mdl['speed']} tok/s" if mdl.get("speed") else ""
        print(f"  {mdl['id']:<20} {mdl['status']:<10} {mdl['name']:<38}{extra}")
    c = s["comfy"]
    if c.get("up"):
        line = f"\nComfyUI: {c['running']} running, {c['pending']} waiting"
        if c.get("progress"):
            p = c["progress"]
            line += f"  · {c.get('model') or 'job'} step {p['step']}/{p['total']}, about {p['eta'] // 60} min left"
        print(line)
    print("\nTailscale sharing")
    for sh in s["shares"]:
        print(f"  {sh['name']:<10} {'on ' if sh['on'] else 'off'}  {sh['url']}")
    print(f"  ssh        {'on' if s['ssh'] else 'off'}")


def print_events(evs) -> None:
    for e in reversed(evs):
        t = datetime.fromtimestamp(e["t"]).strftime("%m-%d %H:%M:%S")
        print(f"{t}  {e['text']:<60}  {e.get('source', '')}")


def onoff(v) -> bool:
    if v not in ("on", "off"):
        raise HikmaError("expected on or off")
    return v == "on"


def model_set_body(args: list[str]) -> dict:
    """`hikma model-set` arguments as the body of the preset-set action."""
    usage = "usage: hikma model-set <id> [--ctx N|auto] [--thinking N|off|default] [--lora <file>|none] [--template <file>|none]"
    if not args or args[0].startswith("--") or len(args) < 3 or len(args) % 2 == 0:
        raise HikmaError(usage)
    body: dict = {"id": args[0]}
    for flag, value in zip(args[1::2], args[2::2], strict=True):
        if flag == "--ctx":
            body["ctx"] = None if value == "auto" else value
        elif flag == "--thinking":
            body["thinking"] = value
        elif flag == "--lora":
            body["lora"] = "" if value == "none" else os.path.abspath(os.path.expanduser(value))
        elif flag == "--template":
            try:
                body["template"] = "" if value == "none" else Path(value).expanduser().read_text()
            except OSError as e:
                raise HikmaError(f"could not read {value}: {e}") from e
        else:
            raise HikmaError(usage)
    return body


ALLOW: dict = {}  # what this command said about a booking of the GPU: --over, --claim <id>


def take_flag(args: list[str], flag: str) -> str | None:
    """Remove `flag <value>` from the arguments and return the value."""
    if flag not in args:
        return None
    i = args.index(flag)
    if i + 1 >= len(args):
        raise HikmaError(f"{flag} needs a value")
    value = args[i + 1]
    del args[i : i + 2]
    return value


def gpu_view() -> dict:
    """The booking and what uses the GPU: from the dashboard, which knows about running tools, else worked out here."""
    v = http(f"http://127.0.0.1:{DASH_PORT}/api/gpu", timeout=10)
    return v if isinstance(v, dict) and "using" in v else booking.view(status.status(full=True))


def gpu_wait(minutes: float) -> int:
    """Return 0 once nobody else has the GPU booked and nothing uses it, 1 when that takes longer than `minutes`."""
    end, said = time.time() + minutes * 60, None
    while True:
        v = gpu_view()
        c = v.get("claim")
        why = [f"booked by {booking.describe(c)}"] if c and c["id"] != ALLOW.get("claim") else []
        why += [u["text"] for u in v.get("using", [])]
        if not why:
            print("The GPU is free")
            return 0
        if time.time() >= end:
            print(f"error: the GPU is still in use after {minutes:g} minutes: {', '.join(why)}", file=sys.stderr)
            return 1
        if why != said:
            print("Waiting for: " + ", ".join(why), flush=True)
            said = why
        time.sleep(max(0.0, min(10, end - time.time())))  # not past the end


def gpu_command(args: list[str], src: str) -> int:
    sub = args[0] if args else "status"
    name = take_flag(args, "--as")
    if sub == "status":
        v = gpu_view()
        c = v.get("claim")
        print(f"Booked by {booking.describe(c)} (id {c['id']}, {c['left'] // 60} min left)" if c else "Not booked")
        print("In use by: " + (", ".join(u["text"] for u in v["using"]) or "nothing"))
        if v.get("chat_idle") is not None:
            print(f"The chat model last answered {v['chat_idle'] // 60} min ago")
    elif sub == "claim":
        minutes = take_flag(args, "--minutes") or (args[1] if len(args) > 1 else "30")
        why = " ".join(a for a in args[2:] if not a.startswith("--"))
        d = booking.gpu_claim({"minutes": minutes, "why": why, "as": name, **ALLOW}, src)
        print(d["message"])
        print(f"Its id is {d['id']}: add --claim {d['id']} to your own hikma commands (or set HIKMA_CLAIM), and release it when done.")
    elif sub == "release":
        print(booking.gpu_release({"id": args[1] if len(args) > 1 else None, "as": name, **ALLOW}, src))
    elif sub == "wait":
        return gpu_wait(float(take_flag(args, "--minutes") or 240))
    else:
        raise HikmaError("usage: hikma gpu [claim <minutes> [why] [--as <name>] | release [<id>] | wait [--minutes N]]")
    return 0


def dash_post(action, body, whole=False) -> Any:
    """Long jobs run inside the dashboard service, so they outlive this command."""
    body = {**body, **ALLOW}
    req = urllib.request.Request(
        f"http://127.0.0.1:{DASH_PORT}/api/{action}",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "X-Hikma": "1", "X-Hikma-Source": "hikma"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        d = json.loads(e.read() or b"{}")
    except NET_ERRORS as e:
        raise HikmaError(f"the dashboard service is not reachable ({e}); start it with: systemctl --user start {DASH_UNIT}") from None
    if not d.get("ok"):
        raise HikmaError(d.get("error", "failed"))
    return d if whole else d["message"]


COMMANDS: dict = {}
EVERYWHERE = {"--claim", "--over"}  # what any command may say about a booking of the GPU


def manual() -> dict[str, tuple[str, set[str]]]:
    """{command: (its part of the help text, its options)}: the help is the one place that lists them."""
    out: dict[str, tuple[str, set[str]]] = {}
    names: list[str] = []
    for line in (__doc__ or "").splitlines():
        if m := re.match(r"  hikma ([a-z|-]+)", line):
            names = m[1].split("|")
        elif not line.startswith("   "):
            names = []
        for c in names:
            text, options = out.get(c, ("", set()))
            out[c] = (text + line + "\n", options | set(re.findall(r"(?<![\w-])--?[a-z][a-z-]*", line)))
    return out


def check_options(cmd: str, args: list[str]) -> None:
    """A misspelt option is refused: left out silently, `--unlod` would do something else than was meant."""
    known = manual()[cmd][1] | EVERYWHERE
    for a in args:
        if re.fullmatch(r"--?[a-z][a-z-]*", a) and a not in known:
            close = difflib.get_close_matches(a, sorted(known), n=1, cutoff=0.6)
            raise HikmaError(f"hikma {cmd} has no option {a}." + (f" Did you mean {close[0]}?" if close else f" See: hikma {cmd} --help"))


def command(*names: str) -> Callable:
    """Register a function as the command of these names. It gets the name used, its arguments and who asks, prints
    its answer, and returns an exit code or nothing."""

    def add(fn) -> Callable:
        COMMANDS.update(dict.fromkeys(names, fn))
        return fn

    return add


@command("gpu")
def do_gpu(cmd: str, args: list[str], src: str) -> int | None:
    return gpu_command(args, src)


@command("mcp")
def do_mcp(cmd: str, args: list[str], src: str) -> int | None:
    from . import mcp

    return mcp.serve()


@command("status")
def do_status(cmd: str, args: list[str], src: str) -> int | None:
    s = status.status()
    print(json.dumps(s, indent=1)) if "--json" in args else print_status(s)


@command("mode")
def do_mode(cmd: str, args: list[str], src: str) -> int | None:
    unload = "--unload" in args
    print(modes.mode(next((a for a in args if a != "--unload"), ""), src, unload))


@command("start", "stop", "restart")
def do_start(cmd: str, args: list[str], src: str) -> int | None:
    if not args:
        raise HikmaError(f"usage: hikma {cmd} <{'|'.join(SERVICES)}|all>")
    print(services.service_action(args[0], cmd, src))


@command("boot")
def do_boot(cmd: str, args: list[str], src: str) -> int | None:
    print(services.boot_action(args[0], onoff(args[1]), src))


@command("models")
def do_models(cmd: str, args: list[str], src: str) -> int | None:
    ms = llm.models()
    if ms is None:
        raise HikmaError("the chat server is not running")
    for mdl in ms:
        print(f"{mdl['id']:<20} {mdl['status']:<10} {mdl['name']}" + (f"  {mdl['quant']}" if mdl.get("quant") else ""))


@command("load", "unload")
def do_load(cmd: str, args: list[str], src: str) -> int | None:
    names = [a for a in args if not a.startswith("-")]
    if not names:
        raise HikmaError(f"usage: hikma {cmd} <model>" + (" [--force]" if cmd == "load" else ""))
    print(llm.model_action(names[0], cmd, src, force="--force" in args))


@command("fit")
def do_fit(cmd: str, args: list[str], src: str) -> int | None:
    print_fit(llm.fit_report(), "--json" in args)


@command("free-comfy")
def do_free_comfy(cmd: str, args: list[str], src: str) -> int | None:
    print(comfy.comfy_free(src))


@command("share")
def do_share(cmd: str, args: list[str], src: str) -> int | None:
    print(tailscale.share_action(args[0], onoff(args[1]), allow_dashboard=True, source=src))


@command("ssh")
def do_ssh(cmd: str, args: list[str], src: str) -> int | None:
    print(tailscale.ssh_action(onoff(args[0]), src))


@command("power")
def do_power(cmd: str, args: list[str], src: str) -> int | None:
    print(system.set_power(args[0]) if args else system.machine()["power_profile"])


@command("logs")
def do_logs(cmd: str, args: list[str], src: str) -> int | None:
    n = int(args[args.index("-n") + 1]) if "-n" in args else 100
    print(services.logs(args[0], n))


@command("notify")
def do_notify(cmd: str, args: list[str], src: str) -> int | None:
    sub = args[0] if args else "status"
    if sub == "test":
        print(notify.notify_test(src))
    elif sub in ("on", "off"):
        print(notify.notify_set({"enabled": sub == "on"}, src))
    elif sub == "status":
        n = notify.notify_status()
        print(f"Phone alerts: {'on' if n['enabled'] else 'off'}   server: {'up' if n['server_up'] else 'DOWN'}")
        print(f"Subscribe in the ntfy app: server {n['server']}  topic {n['topic']}")
        for k, label in notify.NOTIFY_KINDS.items():
            print(f"  [{'x' if n['kinds'].get(k) else ' '}] {label}")
        print(f"  jobs shorter than {n['min_job_seconds']} s don't notify")
    else:
        raise HikmaError("usage: hikma notify [status|on|off|test]")


@command("jobs")
def do_jobs(cmd: str, args: list[str], src: str) -> int | None:
    s = status.status(full=True)
    if "--json" in args:
        print(json.dumps({k: s[k] for k in ("chat_jobs", "chat_recent", "comfy_jobs")}, indent=1))
    else:
        print("Chat requests running now:" + ("" if s["chat_jobs"] else " none"))
        for j in s["chat_jobs"]:
            print(
                f"  {j['name']}: {j['phase']}, prompt {j['prompt_tokens']} tokens, {j['decoded']} written"
                + (f", {j['speed']} tok/s" if j.get("speed") else "")
            )
        cj = s["comfy_jobs"]
        print("\nComfyUI:" + (" not running" if cj is None else "" if cj["jobs"] else " nothing running or queued"))
        for j in (cj or {}).get("jobs", []):
            print(
                f"  [{j['state']}] {j['id']}  {j['kind']}  {', '.join(j['models']) or '?'}"
                + (f"  seed {j['seed']}" if j.get("seed") is not None else "")
            )
        print("\nRecent chat requests:")
        for r in s["chat_recent"][:6]:
            print(
                f"  {datetime.fromtimestamp(r['t']):%H:%M}  {r['name']:<32} "
                f"{r.get('prompt_tokens', '?')} in / {r.get('gen_tokens', '?')} out  {r.get('speed', '?')} tok/s"
            )
        print("\nRecent ComfyUI jobs:")
        for r in (cj or {}).get("done", [])[:6]:
            print(
                f"  {r['id']}  {r['status']:<11} {r['kind']:<6} {', '.join(r['models'])[:50]}"
                + (f"  {r['took']} s" if r.get("took") else "")
            )


@command("cancel")
def do_cancel(cmd: str, args: list[str], src: str) -> int | None:
    print(comfy.comfy_cancel(args[0] if args else "current", src))


@command("clear-queue")
def do_clear_queue(cmd: str, args: list[str], src: str) -> int | None:
    print(comfy.comfy_clear(src))


@command("rerun")
def do_rerun(cmd: str, args: list[str], src: str) -> int | None:
    if not args:
        raise HikmaError("usage: hikma rerun <job id> [--same-seed]")
    print(comfy.comfy_rerun(args[0], "--same-seed" not in args, src))


@command("default-model")
def do_default_model(cmd: str, args: list[str], src: str) -> int | None:
    if args:
        print(settings.settings_set({"default_model": args[0]}, src))
    print("Chat mode loads: " + (llm.model_label(settings.default_model()) if settings.default_model() else "no models yet"))


@command("inventory")
def do_inventory(cmd: str, args: list[str], src: str) -> int | None:
    inv = admin.inventory(fresh=True)
    print("Chat models:")
    for pr in inv["presets"]:
        print(f"  {pr['id']:<20} {pr['name']:<40} {pr['status']}")
    print("\nChat model files:")
    for f in inv["chat_files"]:
        print(f"  {admin.gb(f['size']):>9}  {f['rel']:<70} {', '.join(f['used_by']) or 'UNUSED'}")
    print("\nComfyUI model folders:")
    for c in inv["comfy"]:
        print(f"  {admin.gb(c['size']):>9}  {c['folder']} ({len(c['files'])} files)")
    print(
        f"\nDisk: {admin.gb(inv['disk']['free'])} free · root helper "
        + ("installed" if inv["helper"] else "NOT installed (sudo bash root/install.sh)")
    )


@command("hf-search")
def do_hf_search(cmd: str, args: list[str], src: str) -> int | None:
    for m in admin.hf_search(" ".join(a for a in args if a != "--all"), "all" if "--all" in args else "gguf"):
        print(f"  {m['id']:<60} {m['downloads'] or 0:>10,} downloads  {m['updated']}{'  (gated)' if m['gated'] else ''}")


@command("model-updates")
def do_model_updates(cmd: str, args: list[str], src: str) -> int | None:
    if args[:1] == ["check"]:
        print(dash_post("model-updates-check", {"cards": "--cards" in args, "names": "--names" in args}) + " Follow it with: hikma tasks")
    else:
        print("\n".join(newer.report(newer.view())))


@command("side-by-side")
def do_side_by_side(cmd: str, args: list[str], src: str) -> int | None:
    names = [a for a in args if not a.startswith("--")]
    if len(names) == 2:
        body = {"a": names[0], "b": names[1], "blind": "--blind" in args}
        print(dash_post("side-by-side", body) + " Follow it with: hikma tasks")
    elif names:
        raise HikmaError("usage: hikma side-by-side [<model> <model> [--blind]]")
    else:
        print("\n".join(beside.report()))


@command("chat-keys")
def do_chat_keys(cmd: str, args: list[str], src: str) -> int | None:
    print("\n".join(chatkeys.report()))


@command("chat-key")
def do_chat_key(cmd: str, args: list[str], src: str) -> int | None:
    usage = HikmaError("usage: hikma chat-key new <name> [--daily <tokens>] | off|on|remove <name> | limit <name> <tokens>")
    if len(args) < 2:
        raise usage
    daily = take_flag(args, "--daily")
    what, name = args[0], args[1]
    if what == "new":
        made = dash_post("chat-key-create", {"name": name, "daily": daily or 0}, whole=True)
        print(f"{made['message']}\n\n  {made['key']}\n\nAddress for apps: {chatkeys.view()['address']['local']}")
    else:
        key = next((k for k in chatkeys.view()["keys"] if k["name"] == name), None)
        if not key:
            raise HikmaError(f"no key is called '{name}'; see: hikma chat-keys")
        if what in ("off", "on"):
            print(dash_post("chat-key-set", {"id": key["id"], "on": what == "on"}))
        elif what == "limit" and len(args) == 3:
            print(dash_post("chat-key-set", {"id": key["id"], "daily": args[2]}))
        elif what == "remove":
            print(dash_post("chat-key-remove", {"id": key["id"]}))
        else:
            raise usage


@command("hf-files")
def do_hf_files(cmd: str, args: list[str], src: str) -> int | None:
    for g in admin.hf_files(args[0])["groups"]:
        print(
            f"  {admin.gb(g['size']):>9}  {g['key']}"
            + (f"  ({g['parts']} parts)" if g["parts"] > 1 else "")
            + (f"  [{g['role']}]" if g["role"] != "model" else "")
        )


@command("download")
def do_download(cmd: str, args: list[str], src: str) -> int | None:
    if len(args) < 2:
        raise HikmaError("usage: hikma download <owner/name> <file>... [--comfy <folder>] [--as <id>] [--ctx N]")
    opt = {}
    rest = []
    it = iter(args[1:])
    for a in it:
        if a in ("--comfy", "--as", "--ctx", "--folder"):
            opt[a] = next(it, None)
        else:
            rest.append(a)
    groups = {g["key"]: g for g in admin.hf_files(args[0])["groups"]}
    files = [f["path"] for r in rest for f in (groups[r]["files"] if r in groups else [{"path": r}])]
    body = {"repo": args[0], "files": files, "target": f"comfy:{opt['--comfy']}" if opt.get("--comfy") else "chat"}
    if opt.get("--folder"):
        body["folder"] = opt["--folder"]
    if opt.get("--as"):
        body["preset"] = {"id": opt["--as"], "ctx": int(opt["--ctx"]) if opt.get("--ctx") else None}
    print(dash_post("download", body) + ". Follow it with: hikma tasks")


@command("remove-model")
def do_remove_model(cmd: str, args: list[str], src: str) -> int | None:
    if not args:
        raise HikmaError("usage: hikma remove-model <id> [--delete-files]")
    print(dash_post("preset-remove", {"id": args[0], "delete_files": "--delete-files" in args}))


@command("model-set")
def do_model_set(cmd: str, args: list[str], src: str) -> int | None:
    print(dash_post("preset-set", model_set_body(args)))


@command("tasks")
def do_tasks(cmd: str, args: list[str], src: str) -> int | None:
    if args[:1] == ["cancel"] and len(args) > 1:
        print(dash_post("task-cancel", {"id": args[1]}))
    else:
        r = http(f"http://127.0.0.1:{DASH_PORT}/api/tasks", timeout=5)
        if not isinstance(r, list):
            raise HikmaError("the dashboard service is not reachable")
        for t in r or []:
            pct = f"{t['progress']:.0f}%" if t.get("progress") is not None else ""
            print(f"  {t['id']}  {t['status']:<9} {pct:>5}  {t['title']}\n      {t['detail']}")
        if not r:
            print("No background tasks.")


@command("updates")
def do_updates(cmd: str, args: list[str], src: str) -> int | None:
    if args[:1] == ["install"]:
        print(dash_post("updates-install", {}) + " Follow it with: hikma tasks")
    else:
        print(dash_post("updates-check", {}) + " Then: hikma tasks")


@command("doctor")
def do_doctor(cmd: str, args: list[str], src: str) -> int | None:
    rep = doctor.report()
    group = None
    for i in rep["items"]:
        if i["group"] != group:
            group = i["group"]
            print(f"\n{group}")
        print(f"  {'✓' if i['ok'] else '–' if i['ok'] is None else '✗'} {i['name']}: {i['detail']}")
        if i["fix"]:
            print(f"      → {i['fix']}")
    t = rep["summary"]
    print(f"\n{t['ok']} ready, {t['missing']} missing, {t['optional']} optional")
    return 1 if t["missing"] else 0


@command("crashes")
def do_crashes(cmd: str, args: list[str], src: str) -> int | None:
    c = blackbox.crashes()
    for r in c["reports"]:
        x = r["last"]
        print(f"{datetime.fromtimestamp(r['ended']):%b %d %H:%M:%S}  {r['verdict']['title']}  (kernel {r['kernel']})")
        if x:
            print(f"    last reading: GPU {x['gpu']}% {x['gpu_c']}°C {x['watts']} W, {x['free_gib']} GiB free")
    print(c["pattern"] or ("No sudden stops." if not c["reports"] else ""))
    cal = blackbox.power_calendar()
    if cal["total"]:
        busy = sorted(range(24), key=lambda h: -cal["hours"][h])[:3]
        when = ", ".join(f"{h:02d}:00 ({cal['hours'][h]})" for h in sorted(busy) if cal["hours"][h])
        off = f"; the power usually stayed off for about {int(cal['off_median'])} s" if cal["off_median"] is not None else ""
        print(f"Power cuts in the last {cal['days']} days: {cal['total']} ({cal['last7']} in the last 7). Most often at {when}{off}.")


@command("cut-off")
def do_cut_off(cmd: str, args: list[str], src: str) -> int | None:
    if args and args[0] in ("run", "dismiss"):
        print(dash_post("jobs-rerun" if args[0] == "run" else "jobs-dismiss", {}))
    else:
        p = recovery.pending()
        for j in (p or {}).get("jobs", []):
            print(f"  {j['kind']:6} {j['state']:8} {(j.get('prompt') or '')[:70]}")
        print("Run them again: hikma cut-off run" if p else "No jobs were cut off.")


@command("backup")
def do_backup(cmd: str, args: list[str], src: str) -> int | None:
    print(dash_post("backup-now", {}))


@command("restore")
def do_restore(cmd: str, args: list[str], src: str) -> int | None:
    everything = "--all" in args
    try:
        saved = json.loads(Path(next(a for a in args if a != "--all")).expanduser().read_text(encoding="utf-8"))
    except StopIteration:
        raise HikmaError("usage: hikma restore <file> [--all]") from None
    except (OSError, ValueError) as e:
        raise HikmaError(f"that file cannot be read as a backup: {e}. Choose a file that the Health page or hikma backup made") from None
    print(dash_post("restore", {"backup": saved, "parts": list(health.BACKUP_PARTS if everything else health.BACKUP_PARTS[:2])}))


@command("cleanup")
def do_cleanup(cmd: str, args: list[str], src: str) -> int | None:
    print(dash_post("cleanup", {"kind": args[0] if args else ""}))


@command("reboot")
def do_reboot(cmd: str, args: list[str], src: str) -> int | None:
    print(dash_post("reboot", {"confirm": "restart", "force": "--force" in args}))


@command("events")
def do_events(cmd: str, args: list[str], src: str) -> int | None:
    print_events(events.events(int(args[args.index("-n") + 1]) if "-n" in args else 30))


@command("serve")
def do_serve(cmd: str, args: list[str], src: str) -> int | None:
    server.serve(int(args[args.index("--port") + 1]) if "--port" in args else DASH_PORT)


@command("install")
def do_install(cmd: str, args: list[str], src: str) -> int | None:
    from . import install  # only here: nothing else needs it

    print("\n".join(install.install(start="--no-start" not in args)))


@command("demo")
def do_demo(cmd: str, args: list[str], src: str) -> int | None:
    from . import demo  # only here: the demo never runs inside the real dashboard

    demo.serve(int(args[args.index("--port") + 1]) if "--port" in args else 8099)


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print((__doc__ or "").strip())
        return 0
    if argv[0] in ("--version", "-V", "version"):
        print(f"hikma {__version__}")
        return 0
    cmd, args = argv[0], argv[1:]
    src = events.who_cli()
    try:
        ALLOW.clear()
        if cmd != "serve":  # what this command says about a booking of the GPU
            claim_id = take_flag(args, "--claim") or os.environ.get("HIKMA_CLAIM")
            if "--over" in args:
                args.remove("--over")
                ALLOW["over"] = True
            if claim_id:
                ALLOW["claim"] = claim_id
            booking.allow(ALLOW.get("over", False), ALLOW.get("claim", ""))
        if cmd not in COMMANDS:
            close = difflib.get_close_matches(cmd, sorted(COMMANDS), n=1, cutoff=0.6)
            raise HikmaError(f"unknown command '{cmd}'." + (f" Did you mean {close[0]}?" if close else "") + " Run: hikma help")
        if {"-h", "--help"} & set(args):
            print(manual()[cmd][0].rstrip())
            return 0
        check_options(cmd, args)
        return COMMANDS[cmd](cmd, args, src) or 0
    except HikmaError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except IndexError:
        print("error: missing argument. Run: hikma help", file=sys.stderr)
        return 2


def run() -> None:
    """Console-script entry point (`hikma`)."""
    sys.exit(main(sys.argv[1:]))
