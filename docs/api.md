# API reference

Generated from the code by `scripts/make-api-docs.py`; don't edit by hand.

Send a token (System → Access) as `Authorization: Bearer hk_...`. Requests from a browser page or without a
token need the header `X-Hikma: 1` for POST. Bodies are JSON. Every POST answers
`{"ok": true, "message": "..."}` or `{"ok": false, "error": "..."}`.

## Read

| Route | Role | What it returns |
|---|---|---|
| `/api/status` | viewer | everything as JSON (services, models, ComfyUI, alerts, activity, ...) |
| `/api/history?range=3600` | viewer | GPU memory, load, temperatures, power; range 900-21600 s (at most 360 points) |
| `/api/logs?name=<service>&n=100` | operator | recent log lines |
| `/api/output?f=<path>` | viewer | a file from ~/Pictures/AI |
| `/api/mode-plan` | viewer | what Video mode would do with the loaded chat model now (keep it or unload it), and why |
| `/api/fit` | viewer | for each chat model: estimated memory need and whether loading it now leaves enough free |
| `/api/inventory` | viewer | chat model presets, every model file and who uses it, ComfyUI model folders, disk space |
| `/api/library` | viewer | per chat model: your note, last use, requests, speed; and what could be tidied away |
| `/api/model-updates` | viewer | the last check for newer models: files replaced in their repository, newer versions from the same publisher, versions with your 'also look for' words, a shortlist of other new models; and how many files have a known source |
| `/api/side-by-side` | viewer | the same prompts to two chat models: your prompts, and each run with both answers, speeds and your picks |
| `/api/hf/search?q=<text>&kind=gguf\|all` | admin | search Hugging Face |
| `/api/hf/files?repo=<owner/name>` | admin | model files in a Hugging Face repository (split GGUFs grouped) |
| `/api/system` | viewer | versions, update state, background tasks, cleanup sizes |
| `/api/tasks` | viewer | background tasks (downloads, updates) with progress |
| `/api/preset-template?id=` | admin | the chat template a model uses in place of its built-in one (empty if none) |
| `/api/crashes` | operator | sudden stops: likely cause, last readings and last log lines of each |
| `/api/power-calendar` | operator | power cuts in the last 30 days: per hour of the day, weekday and day, and how long the power stayed off |
| `/api/planner` | viewer | memory each chat model needs at each context length, and whether it fits |
| `/api/doctor` | viewer | setup check: what is installed, what is missing and how to fix it |
| `/livez` | viewer | no login: the word ok while Hikma can answer at all |
| `/readyz` | viewer | no login: ok once the first look at the machine is done, until then 503 |
| `/api/prefs` | viewer | the theme you saved with your login, and when |
| `/api/release` | viewer | this version and the newest one on GitHub (checked at most once a day) |
| `/api/help` | viewer | this reference, as JSON |
| `/api/events?n=100` | viewer | the activity log: who changed what, jobs, alerts and problems |
| `/api/mute` | viewer | which phone alerts are muted, and until when |
| `/api/speedtests` | viewer | the speed tests that were kept, newest first |
| `/api/media-info?f=<path>` | viewer | size, length and settings of one picture or video |
| `/metrics` | viewer | the main readings in the Prometheus text format |
| `/api/webhooks` | admin | webhooks for alerts (addresses masked) |
| `/api/tokens` | admin | people, roles and API tokens (without the tokens themselves) |
| `/api/chat-keys?days=30` | admin | admin: the keys of the chat API (never the keys themselves), what each used today and in these days, and the address they open |
| `/api/backups` | admin | saved settings backups; download one with /api/backup?name=<name> |
| `/api/processes` | operator | processes by CPU and memory, with totals |
| `/api/containers` | viewer | Docker containers with CPU and memory |
| `/api/container-logs?name=<container>&n=200` | operator | container logs |
| `/api/ports` | viewer | listening ports and who can reach them |
| `/api/hardware` | viewer | CPU, memory, sensors, disks, network, recent boots |
| `/api/sessions` | operator | logins and the devices that used this dashboard |
| `/api/log-search?unit=all&since=1h&level=warnings&q=<text>` | operator | search the system logs |
| `/api/schedule` | viewer | scheduled actions |
| `/api/alert-rules` | viewer | alert thresholds |
| `/api/uptime?range=24h\|7d` | viewer | per-service availability, status strips and outages |
| `/api/checks` | viewer | run health checks (services answer, network, memory, disk, safety nets) |
| `/api/backup` | admin | download settings, schedule, phone-alert settings and llama.ini as JSON |
| `/api/gallery?type=image,video&q=<words>&model=<name>&when=week&sort=time&order=down&offset=0&limit=60` | viewer | output files with prompt, models, seed. type: image, video, 3d, audio; when: day, week, month, year; sort: time, name, size, length; order: down, up. Nothing set: all, newest first |
| `/api/thumb?f=<file>` | viewer | small JPEG preview (of a 3D model: the picture its viewer kept, or one beside it with the same name) |
| `/api/templates` | viewer | image/video templates with their editable fields and the peak memory of past runs |
| `/api/create-fit?template=<id>` | viewer | whether a job from this template fits in memory now, from the peak of its past runs |
| `/api/held` | viewer | Create requests that wait for their time: id, title, when they are due |
| `/api/tool-words?lang=ar` | viewer | what the owner's tools say, in that language (from [tools.words.<language>] in the settings) |
| `/api/tools` | viewer | your own tools (from the settings) with their forms, and their runs with progress and results |
| `/api/tool-log?id=<run id>` | operator | what a tool printed |
| `/api/ledger?n=60&steps=` | viewer | finished jobs and tool runs, newest first: time, peak memory, GPU energy (steps=1: tools' jobs too) |
| `/api/glance` | viewer | what needs a look: the checks by group with their warnings and problems, and what failed, with links to it |
| `/api/now` | viewer | everything that runs (chat, ComfyUI, tools, downloads), what waits, the cost so far, and what slows it down |
| `/api/preview` | viewer | live preview: whether it is on, and the newest picture of the running job (a data: URL) when there is one |
| `/api/tool-sound?list=<list>&value=<choice>` | operator | the sound of one choice of a tool's list, such as a saved voice |
| `/api/tool-editor` | admin | admin: may tools be added here, the programs that can be chosen, and the tools added so far |
| `/api/gpu` | viewer | the GPU booking, what uses the GPU now, and how long ago the chat model last answered |
| `/api/stats?days=30` | viewer | tokens, requests, jobs and GPU energy per day; per-model totals; speed tests |

## Change

| Route | Role | Body |
|---|---|---|
| `/api/mode` | operator | `{"mode": "chat\|video\|on\|off", "unload": "optional, video: unload the chat model even when the largest video job measured here fits beside it"}` |
| `/api/job-fit` | operator | `{"graph": "a ComfyUI job in API format; answers whether it fits in memory now, from past runs of the same nodes and models"}` |
| `/api/service` | operator | `{"name": "chat\|speech\|comfyui\|openwebui\|comfy-idle\|all", "action": "start\|stop\|restart"}` |
| `/api/boot` | admin | `{"name": "comfyui\|comfy-idle\|openwebui", "on": true}` |
| `/api/model` | operator | `{"model": "<id from status.models>", "action": "load\|unload", "force": "optional; load even if the memory check says it does not fit"}` |
| `/api/comfy-free` | operator | none |
| `/api/share` | admin | `{"name": "chat\|openwebui\|comfyui\|speech", "on": true}` |
| `/api/ssh` | admin | `{"on": true}` |
| `/api/power` | admin | `{"profile": "performance\|balanced\|power-saver"}` |
| `/api/notify` | admin | `{"enabled": true, "kinds": {"job_done": true, "job_failed": true, "alert": true}, "min_job_seconds": 60}` |
| `/api/notify-test` | operator | none |
| `/api/comfy-cancel` | operator | `{"id": "<job id, or 'current' for the running job>"}` |
| `/api/comfy-clear` | operator | none |
| `/api/comfy-rerun` | operator | `{"id": "<finished job id>", "new_seed": true}` |
| `/api/settings` | admin | `{"default_model": "qwen4", "recovery": {"restore": true, "rerun": false, "_": "after a sudden stop: load the same model, start cut-off jobs"}, "ups_minutes": 3}` |
| `/api/jobs-rerun` | operator | `{"ids": ["<optional: only these cut-off jobs>"], "_": "queue jobs a sudden stop cut off"}` |
| `/api/jobs-dismiss` | operator | none |
| `/api/model-note` | admin | `{"id": "<model id>", "note": "what this model is good for (empty removes it)"}` |
| `/api/model-updates-check` | operator | `{"cards": "optional true: have the loaded chat model read each new model's page (uses the GPU for a few minutes)", "names": "optional true: also search Hugging Face for files with no known source; this sends their file names as search words", "_": "runs in the background (GET /api/tasks); nothing is ever downloaded or removed by it"}` |
| `/api/model-updates-hide` | operator | `{"key": "<a finding's key>", "on": true, "_": "take a finding off the list (on: false puts it back)"}` |
| `/api/model-updates-set` | admin | `{"words": ["<also look for versions whose name has this word>"], "days": 90}` |
| `/api/model-origin` | admin | `{"path": "<a model file>", "repo": "owner/name (empty forgets it)", "_": "say where a file came from"}` |
| `/api/side-by-side` | operator | `{"a": "<model id>", "b": "<model id>", "blind": "optional true: the page hides which model wrote which answer until you pick", "max_tokens": 700, "thinking": false, "prompts": ["optional: ask these instead of the saved prompts"], "_": "runs in the background (GET /api/tasks). Each model is loaded in turn, then the model that was loaded before is put back. Refused while the GPU is booked, a ComfyUI job runs, a chat request is being answered, or a model would not fit"}` |
| `/api/side-by-side-pick` | operator | `{"id": "<run id>", "row": 0, "pick": "a \| b \| same (empty takes the pick back)"}` |
| `/api/side-by-side-prompts` | operator | `{"prompts": ["<your own questions, at most 12; an empty list brings the examples back>"]}` |
| `/api/side-by-side-remove` | operator | `{"id": "<run id>"}` |
| `/api/download` | admin | `{"repo": "owner/name", "files": ["path/in/repo.gguf"], "target": "chat \| comfy:<folder>", "folder": "<subfolder for chat models>", "preset": {"id": "newmodel", "ctx": 65536}}` |
| `/api/task-cancel` | operator | `{"id": "<task id>"}` |
| `/api/task-clear` | admin | `{"ids": ["<task id; leave ids out for every finished task>"]}` |
| `/api/preset-add` | admin | `{"id": "newmodel", "model": "/var/lib/llama/models/x/x.gguf", "mmproj": null, "draft": null, "ctx": 65536}` |
| `/api/preset-remove` | admin | `{"id": "<model id>", "delete_files": false}` |
| `/api/preset-set` | admin | `{"id": "<model id>", "ctx": 65536, "thinking": "default \| off \| <tokens>", "lora": "/var/lib/llama/models/x/x-lora.gguf or empty", "template": "<chat template text, or empty for the model's own>"}` |
| `/api/chat-files-delete` | admin | `{"paths": ["/var/lib/llama/models/..."]}` |
| `/api/comfy-model-delete` | admin | `{"paths": ["/home/.../ComfyUI/models/loras/x.safetensors"]}` |
| `/api/updates-check` | admin | none |
| `/api/updates-install` | admin | none |
| `/api/reboot` | admin | `{"confirm": "restart"}` |
| `/api/undo` | operator | `{"id": "<the 'undo' of an answer>", "_": "put back what an action just removed; for ten minutes"}` |
| `/api/webhook-save` | admin | `{"id": "<omit for new>", "name": "Discord", "url": "https://...", "format": "json \| discord \| slack", "kinds": ["job_done", "job_failed", "alert"], "enabled": true}` |
| `/api/webhook-test` | admin | `{"id": "<webhook id>"}` |
| `/api/webhook-delete` | admin | `{"id": "<webhook id>"}` |
| `/api/token-create` | admin | `{"name": "home assistant", "role": "viewer \| operator \| admin"}` |
| `/api/token-revoke` | admin | `{"id": "<token id>"}` |
| `/api/chat-key-create` | admin | `{"name": "phone app", "daily": "optional: tokens a day, 0 or absent for no limit"}` |
| `/api/chat-key-set` | admin | `{"id": "<key id>", "on": "optional: false switches the key off", "daily": "optional: tokens a day"}` |
| `/api/chat-key-remove` | admin | `{"id": "<key id>"}` |
| `/api/backup-now` | admin | none |
| `/api/proc-signal` | admin | `{"pid": 1234, "name": "<comm>", "signal": "term \| kill"}` |
| `/api/container` | admin | `{"name": "<container>", "action": "start \| stop \| restart"}` |
| `/api/schedule-save` | admin | `{"item": {"id": "<omit for new>", "action": "mode", "body": {"mode": "video"}, "time": "01:00", "days": [0, 1, 2, 3, 4, 5, 6], "enabled": true, "when_idle": true}}` |
| `/api/schedule-delete` | admin | `{"id": "<id>"}` |
| `/api/schedule-run` | admin | `{"id": "<id>"}` |
| `/api/prefs` | viewer | `{"theme": {"scheme": "auto\|light\|dark", "look": "instrument\|paper\|terminal", "accent": "<#rrggbb or null>"}}` |
| `/api/page-error` | viewer | `{"where": "<part of the page>", "error": "<message>", "stack": "<optional>"}` |
| `/api/mute` | operator | `{"hours": 2, "key": "<alert key, or omit for all phone alerts; hours 0 unmutes>"}` |
| `/api/restore` | admin | `{"backup": "<contents of a backup file>", "parts": ["settings.json", "schedule.json"]}` |
| `/api/chat-stream` | operator | `{"model": "qwen4", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 2048, "temperature": 0.7, "thinking": false, "_": "server-sent events, as the OpenAI API streams"}` |
| `/api/speedtest` | operator | `{"model": "qwen4"}` |
| `/api/model-picture` | operator | `{"file": "3d/x.glb", "picture": "data:image/jpeg;base64,…", "again": false, "_": "the 3D viewer keeps the picture it drew, for the Gallery card; again: true replaces the one kept"}` |
| `/api/output-delete` | admin | `{"files": ["video/x.mp4"], "_": "moves to the trash"}` |
| `/api/template` | operator | `{"file": "<output file>", "or job": "<ComfyUI job id>", "or id": "<template id> + name/favorite/delete"}` |
| `/api/create` | operator | `{"template": "<id>", "texts": {"6.text": "a cat"}, "numbers": {"3.steps": 8}, "seeds": {"3.seed": "random"}, "images": {"10.image": "<uploaded name>"}, "count": 1, "force": "true queues a job even when its past peak memory would not fit now"}` |
| `/api/create-later` | operator | `{"at": "07:30", "template": "<id>", "...": "the same fields as create; queued the next time the clock shows that time"}` |
| `/api/held-cancel` | operator | `{"id": "<held job id>"}` |
| `/api/comfy-upload` | operator | `{"name": "photo.jpg", "data": "<base64>"}` |
| `/api/tool-run` | operator | `{"tool": "<name>", "values": {"<field>": "text \| number \| true \| {upload: <id>} \| {output: <file in the outputs folder>}"}, "queue": "true: wait until the tool and the GPU are free (optional)", "at": "HH:MM: wait, and not before this time (optional)", "then": [{"tool": "<a tool that follows>", "values": {}, "into": "<its file field that takes what the step before made>"}]}` |
| `/api/tool-upload?name=<file name>` | operator | the file itself as the request body; answers with the upload id for a file field |
| `/api/tool-cancel` | operator | `{"id": "<run id; a waiting run leaves the queue, with the steps that follow it>"}` |
| `/api/tool-resume` | operator | `{"id": "<run id>", "_": "carry on a run that was cut off, failed or was stopped"}` |
| `/api/tool-forget` | operator | `{"id": "<run id, or omit for every finished run>", "ids": ["<several run ids>"]}` |
| `/api/tool-answer` | operator | `{"id": "<run id>", "ask": "<id of the question the run shows under 'ask'>", "choice": "<id of one of its choices>", "marks": {"<item id>": {"text": "optional: the item's text, changed"}}, "_": "answers the question a running tool asked (see docs/tools.md); marks are for a choice that says it needs them"}` |
| `/api/live-preview` | operator | `{"on": true, "_": "show the picture forming for jobs queued from here; each step takes a little longer"}` |
| `/api/tool-save` | admin | `{"tool": {"name": "my-tool", "label": "My tool", "command": ["<a program in an editor folder>"], "fields": []}}` |
| `/api/tool-delete` | admin | `{"name": "<a tool that was added in the dashboard>"}` |
| `/api/gpu-claim` | operator | `{"minutes": 30, "why": "upscaling tests", "as": "<your name; the same name booking again moves the end>"}` |
| `/api/gpu-release` | operator | `{"id": "<the booking's id, or 'as': the name it was made under, or 'over': true>"}` |
| `/api/energy-price` | admin | `{"price": 0.15}` |
| `/api/alert-rules` | admin | `{"gpu_mem": 90, "gpu_temp": 90, "cpu_temp": 95, "disk": 90, "ram_free_gib": 8}` |
| `/api/cleanup` | admin | `{"kind": "docker \| journal \| comfy-temp \| staging"}` |
