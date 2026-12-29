# Commands

What `hikma help` prints, written by `scripts/make-api-docs.py`; don't edit by hand.
`hikma <command> --help` shows one. Which of these stay: [compatibility.md](compatibility.md).

```text
hikma: control this AI server from the command line or the web dashboard.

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
```
