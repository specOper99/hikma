# API reference

Generated from the code by `scripts/make-api-docs.py`; don't edit by hand. The same in a form for programs:
[openapi.json](openapi.json). What may change between versions: [compatibility.md](compatibility.md).

Send a token (System → Access) as `Authorization: Bearer hk_...`. Requests from a browser page or without a
token need the header `X-Hikma: 1` for POST. Bodies are JSON. Every POST answers `{"ok": true, "message": "..."}`,
with `"undo"` when it can be taken back. A refusal is `{"ok": false, "error": "...", "code": "..."}`: a sentence
for people, a word for programs, and often `"hint"`, the next step.

A field or a parameter that is not listed is refused, and so is one of the wrong kind. A number may come as text.

## Read

| Route | Role | Parameters | What it returns |
|---|---|---|---|
| `/api/status` | viewer |  | everything as JSON (services, models, ComfyUI, alerts, activity, ...) |
| `/api/levels` | viewer |  | what Hikma promises about itself over thirty days (answering, quick, nothing lost), and whether it keeps to it |
| `/api/history` | viewer | `range`: 1 to 1000000 (seconds; 900 to 21600) | GPU memory, load, temperatures, power; range 900-21600 s (at most 360 points) |
| `/api/logs` | operator | **`name`**: text; `n`: 1 to 100000 | recent log lines |
| `/api/output` | viewer | **`f`**: text | a file from ~/Pictures/AI |
| `/api/mode-plan` | viewer |  | what Video mode would do with the loaded chat model now (keep it or unload it), and why |
| `/api/fit` | viewer |  | for each chat model: estimated memory need and whether loading it now leaves enough free |
| `/api/inventory` | viewer | `fresh`: text (1: look again now) | chat model presets, every model file and who uses it, ComfyUI model folders, disk space |
| `/api/library` | viewer |  | per chat model: your note, last use, requests, speed; and what could be tidied away |
| `/api/model-updates` | viewer |  | the last check for newer models: files replaced in their repository, newer versions from the same publisher, versions with your 'also look for' words, a shortlist of other new models; and how many files have a known source |
| `/api/side-by-side` | viewer |  | the same prompts to two chat models: your prompts, and each run with both answers, speeds and your picks |
| `/api/hf/search` | admin | `q`: text; `kind`: gguf \| all | search Hugging Face |
| `/api/hf/files` | admin | **`repo`**: text (owner/name) | model files in a Hugging Face repository (split GGUFs grouped) |
| `/api/system` | viewer |  | versions, update state, background tasks, cleanup sizes |
| `/api/tasks` | viewer |  | background tasks (downloads, updates) with progress |
| `/api/preset-template` | admin | **`id`**: text | the chat template a model uses in place of its built-in one (empty if none) |
| `/api/crashes` | operator |  | sudden stops: likely cause, last readings and last log lines of each |
| `/api/power-calendar` | operator |  | power cuts in the last 30 days: per hour of the day, weekday and day, and how long the power stayed off |
| `/api/planner` | viewer |  | memory each chat model needs at each context length, and whether it fits |
| `/api/doctor` | viewer |  | setup check: what is installed, what is missing and how to fix it |
| `/livez` | viewer |  | no login: the word ok while Hikma can answer at all |
| `/readyz` | viewer |  | no login: ok once the first look at the machine is done, until then 503 |
| `/api/prefs` | viewer |  | the theme you saved with your login, and when |
| `/api/release` | viewer |  | this version and the newest one on GitHub (checked at most once a day) |
| `/api/help` | viewer |  | this reference, as JSON |
| `/api/events` | viewer | `n`: -100000 to 100000 | the activity log: who changed what, jobs, alerts and problems |
| `/api/mute` | viewer |  | which phone alerts are muted, and until when |
| `/api/speedtests` | viewer |  | the speed tests that were kept, newest first |
| `/api/media-info` | viewer | **`f`**: text | size, length and settings of one picture or video |
| `/metrics` | viewer |  | the main readings in the Prometheus text format |
| `/api/webhooks` | admin |  | webhooks for alerts (addresses masked) |
| `/api/tokens` | admin |  | people, roles and API tokens (without the tokens themselves) |
| `/api/chat-keys` | admin | `days`: 1 to 3650 | admin: the keys of the chat API (never the keys themselves), what each used today and in these days, and the address they open |
| `/api/backups` | admin |  | saved settings backups; download one with /api/backup?name=<name> |
| `/api/processes` | operator |  | processes by CPU and memory, with totals |
| `/api/containers` | viewer |  | Docker containers with CPU and memory |
| `/api/container-logs` | operator | **`name`**: text; `n`: 1 to 100000 | container logs |
| `/api/ports` | viewer |  | listening ports and who can reach them |
| `/api/hardware` | viewer |  | CPU, memory, sensors, disks, network, recent boots |
| `/api/sessions` | operator |  | logins and the devices that used this dashboard |
| `/api/log-search` | operator | `unit`: text; `since`: text; `level`: text; `q`: text; `n`: 1 to 100000 | search the system logs |
| `/api/schedule` | viewer |  | scheduled actions |
| `/api/alert-rules` | viewer |  | alert thresholds |
| `/api/uptime` | viewer | `range`: 24h \| 7d | per-service availability, status strips and outages |
| `/api/checks` | viewer |  | run health checks (services answer, network, memory, disk, safety nets) |
| `/api/backup` | admin | `name`: text (a saved backup; leave it out for one made now) | download settings, schedule, phone-alert settings and llama.ini as JSON |
| `/api/gallery` | viewer | `type`: text; `q`: text; `model`: text; `when`: text; `sort`: text; `order`: up \| down; `offset`: at least 0; `limit`: 1 to 100000 | output files with prompt, models, seed. type: image, video, 3d, audio; when: day, week, month, year; sort: time, name, size, length; order: down, up. Nothing set: all, newest first |
| `/api/thumb` | viewer | **`f`**: text; `m`: text (anything: a new value gets a new picture); `v`: text | small JPEG preview (of a 3D model: the picture its viewer kept, or one beside it with the same name) |
| `/api/templates` | viewer |  | image/video templates with their editable fields and the peak memory of past runs |
| `/api/create-fit` | viewer | **`template`**: text | whether a job from this template fits in memory now, from the peak of its past runs |
| `/api/held` | viewer |  | Create requests that wait for their time: id, title, when they are due |
| `/api/tool-words` | viewer | **`lang`**: text | what the owner's tools say, in that language (from [tools.words.<language>] in the settings) |
| `/api/tools` | viewer |  | your own tools (from the settings) with their forms, and their runs with progress and results |
| `/api/tool-log` | operator | **`id`**: text | what a tool printed |
| `/api/ledger` | viewer | `n`: 1 to 100000; `steps`: text (1: also the jobs of tools) | finished jobs and tool runs, newest first: time, peak memory, GPU energy (steps=1: tools' jobs too) |
| `/api/glance` | viewer |  | what needs a look: the checks by group with their warnings and problems, and what failed, with links to it |
| `/api/now` | viewer |  | everything that runs (chat, ComfyUI, tools, downloads), what waits, the cost so far, and what slows it down |
| `/api/preview` | viewer |  | live preview: whether it is on, and the newest picture of the running job (a data: URL) when there is one |
| `/api/tool-sound` | operator | **`list`**: text; **`value`**: text | the sound of one choice of a tool's list, such as a saved voice |
| `/api/tool-editor` | admin |  | admin: may tools be added here, the programs that can be chosen, and the tools added so far |
| `/api/gpu` | viewer |  | the GPU booking, what uses the GPU now, and how long ago the chat model last answered |
| `/api/stats` | viewer | `days`: 1 to 3650 | tokens, requests, jobs and GPU energy per day; per-model totals; speed tests |

## Change

Fields in bold must be there. What needs the GPU also takes `claim` (the id of your own booking) and `over`
(true: although it is booked or in use).

| Route | Role | Body |
|---|---|---|
| `/api/mode` | operator | **`mode`**: chat \| video \| on \| off; `unload`: true or false (video: unload the chat model even when the job would fit beside it) |
| `/api/job-fit` | operator | **`graph`**: object (a ComfyUI job in API format). does this job fit in memory now |
| `/api/service` | operator | **`name`**: text; **`action`**: start \| stop \| restart |
| `/api/boot` | admin | **`name`**: text; **`on`**: true or false |
| `/api/model` | operator | **`model`**: text; **`action`**: load \| unload; `force`: true or false (load it even if the memory check says it does not fit) |
| `/api/comfy-free` | operator | none |
| `/api/share` | admin | **`name`**: text; **`on`**: true or false |
| `/api/ssh` | admin | **`on`**: true or false |
| `/api/power` | admin | **`profile`**: performance \| balanced \| power-saver |
| `/api/notify` | admin | `enabled`: true or false; `kinds`: object (job_done, job_failed, alert: on or off); `min_job_seconds`: 0 to 86400 |
| `/api/notify-test` | operator | none |
| `/api/comfy-cancel` | operator | `id`: text (a job's id, or current) |
| `/api/comfy-clear` | operator | none |
| `/api/comfy-rerun` | operator | **`id`**: text; `new_seed`: true or false |
| `/api/settings` | admin | `default_model`: text; `recovery`: object { `restore`: true or false; `rerun`: true or false }; `ups_minutes`: 0 to 120 |
| `/api/jobs-rerun` | operator | `ids`: list of text (only these). queue the jobs a sudden stop cut off |
| `/api/jobs-dismiss` | operator | none |
| `/api/model-note` | admin | **`id`**: text; `note`: text (empty removes it) |
| `/api/model-updates-check` | operator | `cards`: true or false (have the loaded chat model read each model's page (uses the GPU for some minutes)); `names`: true or false (also search Hugging Face for files with no known source: sends their names there); `pages`: skip \| read. runs in the background; nothing is downloaded or removed |
| `/api/model-updates-hide` | operator | **`key`**: text; `on`: true or false (false puts it back) |
| `/api/model-updates-set` | admin | `words`: list or text; `days`: 1 to 3650 |
| `/api/model-origin` | admin | **`path`**: text; `repo`: text (owner/name; empty forgets it) |
| `/api/side-by-side` | operator | **`a`**: text; **`b`**: text; `blind`: true or false (hide which model wrote which answer until one is picked); `max_tokens`: 1 to 100000; `thinking`: true or false; `prompts`: list of text (ask these in place of the saved ones). runs in the background; each model is loaded in turn |
| `/api/side-by-side-pick` | operator | **`id`**: text; **`row`**: at least 0; `pick`: a \| b \| same |
| `/api/side-by-side-prompts` | operator | **`prompts`**: list of text (empty brings the examples back) |
| `/api/side-by-side-remove` | operator | **`id`**: text |
| `/api/download` | admin | **`repo`**: text (owner/name); **`files`**: list of text; **`target`**: text (chat, or comfy:<folder>); `folder`: text; `preset`: object (add it as a chat model: id, ctx) |
| `/api/task-cancel` | operator | **`id`**: text |
| `/api/task-clear` | admin | `ids`: list of text (leave it out for every finished task) |
| `/api/preset-add` | admin | **`id`**: text; **`model`**: text; `mmproj`: text; `draft`: text; `ctx`: at least 0; `extra`: object |
| `/api/preset-remove` | admin | **`id`**: text; `delete_files`: true or false (also delete its files) |
| `/api/preset-set` | admin | **`id`**: text; `ctx`: number or text; `thinking`: number or text (default, off, or a number of tokens); `lora`: text; `template`: text (empty for the model's own) |
| `/api/chat-files-delete` | admin | **`paths`**: list of text |
| `/api/comfy-model-delete` | admin | **`paths`**: list of text |
| `/api/updates-check` | admin | none |
| `/api/updates-install` | admin | none |
| `/api/reboot` | admin | `confirm`: text (restart); `force`: true or false (although something runs) |
| `/api/undo` | operator | **`id`**: text (the undo of an answer). put back what an action just removed, for ten minutes |
| `/api/webhook-save` | admin | `id`: text; `name`: text; `url`: text; `format`: json \| discord \| slack; `kinds`: list of text; `enabled`: true or false |
| `/api/webhook-test` | admin | **`id`**: text |
| `/api/webhook-delete` | admin | **`id`**: text |
| `/api/token-create` | admin | **`name`**: text; **`role`**: viewer \| operator \| admin |
| `/api/token-revoke` | admin | **`id`**: text |
| `/api/chat-key-create` | admin | **`name`**: text; `daily`: at least 0 (tokens a day; 0 for no limit) |
| `/api/chat-key-set` | admin | **`id`**: text; `on`: true or false; `daily`: at least 0 (tokens a day; 0 for no limit) |
| `/api/chat-key-remove` | admin | **`id`**: text |
| `/api/backup-now` | admin | none |
| `/api/proc-signal` | admin | **`pid`**: at least 1; `name`: text (the name you saw: refused when another program has the number now); `signal`: term \| kill |
| `/api/container` | admin | **`name`**: text; **`action`**: start \| stop \| restart |
| `/api/schedule-save` | admin | **`item`**: object { `id`: text; **`action`**: text; `body`: object (what the action takes); **`time`**: text (HH:MM); `days`: list of 0 to 6 (0 is Monday); `enabled`: true or false; `when_idle`: true or false (skip it while a job runs); `last`: object; `next`: number or text; `label`: text } |
| `/api/schedule-delete` | admin | **`id`**: text |
| `/api/schedule-run` | admin | **`id`**: text |
| `/api/prefs` | viewer | **`theme`**: object (the settings of the theme; one that is not known is left out) |
| `/api/page-error` | viewer | `where`: text; `error`: text; `stack`: text |
| `/api/mute` | operator | `hours`: 0 to 8760 (0 ends it); `key`: text (one alert; leave it out for all) |
| `/api/restore` | admin | **`backup`**: object (what a backup file holds); `parts`: list of text |
| `/api/chat-stream` | operator | **`model`**: text; **`messages`**: list; `max_tokens`: 1 to 1000000; `temperature`: 0 to 5; `thinking`: true or false. answers with server-sent events, as the OpenAI API streams |
| `/api/speedtest` | operator | **`model`**: text |
| `/api/model-picture` | operator | **`file`**: text; **`picture`**: text (a data: URL); `again`: true or false (replace the one that was kept) |
| `/api/output-delete` | admin | **`files`**: list of text. moves them to the trash |
| `/api/template` | operator | `file`: text; `job`: text; `id`: text; `name`: text; `favorite`: true or false; `delete`: true or false. keep a job as a template (file or job), or change one (id) |
| `/api/create` | operator | **`template`**: text; `texts`: object (input: text); `numbers`: object (input: number); `seeds`: object (input: a number, or "random"); `images`: object (input: the name of an uploaded picture); `count`: 1 to 8; `force`: true or false (queue it even when its past peak memory would not fit now) |
| `/api/create-later` | operator | **`template`**: text; `texts`: object (input: text); `numbers`: object (input: number); `seeds`: object (input: a number, or "random"); `images`: object (input: the name of an uploaded picture); `count`: 1 to 8; **`at`**: text (HH:MM); `force`: true or false |
| `/api/held-cancel` | operator | **`id`**: text |
| `/api/comfy-upload` | operator | **`name`**: text; **`data`**: text (the picture in base64) |
| `/api/tool-run` | operator | **`tool`**: text; `values`: object (the fields of its form: text, a number, true, {upload: id} or {output: file}); `queue`: true or false (wait until the tool and the GPU are free); `at`: text (HH:MM: not before this time); `then`: list (tools that follow) |
| `/api/tool-upload?name=<file name>` | operator | the file itself as the request body; answers with the upload id for a file field |
| `/api/tool-cancel` | operator | **`id`**: text |
| `/api/tool-resume` | operator | **`id`**: text |
| `/api/tool-forget` | operator | `id`: text; `ids`: list of text |
| `/api/tool-answer` | operator | **`id`**: text; **`ask`**: text; **`choice`**: text; `marks`: object (item: what to do with it) |
| `/api/live-preview` | operator | **`on`**: true or false. show the picture while it forms; each step takes a little longer |
| `/api/tool-save` | admin | **`tool`**: object (the tool as in the settings (docs/tools.md)) |
| `/api/tool-delete` | admin | **`name`**: text |
| `/api/gpu-claim` | operator | `minutes`: number (1 to 720); `why`: text; `as`: text (your name; the same name again moves the end) |
| `/api/gpu-release` | operator | `id`: text; `as`: text |
| `/api/energy-price` | admin | **`price`**: at least 0 |
| `/api/alert-rules` | admin | `gpu_mem`: at least 0; `gpu_temp`: at least 0; `cpu_temp`: at least 0; `disk`: at least 0; `ram_free_gib`: at least 0 |
| `/api/cleanup` | admin | **`kind`**: docker \| journal \| comfy-temp \| staging |
