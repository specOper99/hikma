# Hikma · حكمة

**A calm control room for your home AI server.** Hikma is a web dashboard and command line for people who
run local AI on an AMD Ryzen AI Max ("Strix Halo") mini PC: chat models with llama.cpp, images and video
with ComfyUI, Open WebUI for the family, and phone alerts, all managed from any of your devices.

*Hikma (حكمة) means wisdom. The name honours Bayt al-Hikma, the House of Wisdom in Abbasid Baghdad, where
scholars of many backgrounds translated, tested and freely shared knowledge. Hikma tries to do the same in a
small way: make running your own AI understandable and open to everyone.*

> Status: early (0.6). Built and used daily on a 128 GB Strix Halo machine running Ubuntu.
> It should work on any machine with the same stack; please report what you find.

**Try it now in your browser:** <https://specoper99.github.io/hikma/> (made-up data; buttons only answer with a message).

**Or on any computer, without the hardware, with buttons that work:**

```bash
pipx install git+https://github.com/specOper99/hikma
hikma demo                    # http://127.0.0.1:8099 with made-up data; nothing on your computer is read or changed
```

![The Overview page: modes, GPU memory by owner, live readings, and what chat and ComfyUI are doing](docs/screenshots/overview.png)

| Arabic, right-to-left | Paper look, light | On a phone |
|---|---|---|
| ![The Overview page in Arabic](docs/screenshots/overview-ar.png) | ![The Overview page in the light Paper look](docs/screenshots/overview-light.png) | <img src="docs/screenshots/phone.png" alt="The Overview page on a phone" width="220"> |

| Chat models | Create, with the memory check | Sudden stops and the power-cut calendar |
|---|---|---|
| ![The Models page: installed chat models with size, context and status](docs/screenshots/models.png) | ![The Create page warning that a video job will not fit next to the loaded chat model](docs/screenshots/create.png) | ![The Sudden stops panel, and the calendar of power cuts by hour and by day](docs/screenshots/power-cuts.png) |

![The Tools page: a program of your own with its form, here one that turns an idea into a short film](docs/screenshots/tools.png)

| | |
|---|---|
| ![A 3D model from the Gallery in the viewer: it can be turned, zoomed and moved](docs/screenshots/model-3d.png) | ![Newer models on the Models page: what was replaced or released since you got yours, and what is worth a look](docs/screenshots/newer-models.png) |

![Side by side: two chat models answer the same prompts, and the better answer of each pair is picked](docs/screenshots/side-by-side.png)

The pictures are taken from the demo: the machine, the models and the jobs in them are made up.

## What it does

| | |
|---|---|
| **Overview** | GPU memory by owner, live readings, one-click modes (Chat, Video, All on, All off), and what chat and ComfyUI are doing right now, side by side. |
| **Chat** | Talk to the loaded model from the dashboard, with saved conversations and pictures for models that can see; put a second model's answer beside the first; run repeatable speed tests. |
| **Create** | Make images and videos from your own ComfyUI workflows: edit the prompt, size, steps or seed, upload a start image, queue several at once or hold a job until a calmer hour. Templates come from the workflow ComfyUI saves inside every result. Hikma learns how much memory each workflow needs and **warns before a job that will not fit** next to the loaded chat model. |
| **Gallery** | Everything ComfyUI made, with the prompt, model and seed of each file; "make more like this"; compare two with a slider; **3D models open in a viewer** you can turn and zoom; delete to the Trash. |
| **Tools** | **Your own programs** with a form: a script that chains several models, a converter, a backup. Start one from your phone, send it a file, follow its progress, open what it made. It keeps running when the dashboard restarts and carries on by itself after a power cut. Queue runs for the night, or chain tools so that each works on what the one before made. See [docs/tools.md](docs/tools.md). |
| **Now** | **Everything that is running, in one place**: chat requests, the ComfyUI job, tools and downloads, with memory, energy so far and when each should end, a line that says **why it is slow** when it is, and a record of what every finished job took. **Book the GPU** so that nothing else is started on it while you work; tools, scheduled actions and AI assistants respect the booking. Looking costs the work nothing. |
| **Models** | Search Hugging Face, see whether a model fits in memory, download with resume and checksum checks, add it to llama.cpp, remove models and unused files. **Newer models**: a check that lists what was replaced or released since you got yours, and what is worth a look, without downloading anything. **Side by side**: two models answer your own prompts and you pick the better answers, so "better" is measured on your questions. Each model has **settings**: context length, a thinking limit, a LoRA, and your own chat template when the built-in one fails. **Which model for what** keeps your note for each model next to how much it is used. A **memory planner** shows what each model needs at every context length, with room kept free for video. |
| **Health** | 30+ checks, from "does each service answer" to a **Strix Halo tuning checklist** (TTM limit, firmware VRAM, kernel, ROCm, MES firmware, GPU hangs, llama.cpp flags), plus per-service uptime history. |
| **Stats** | Tokens per day and per model, images and videos made, chip energy and its cost. |
| **Sudden stops** | A black box saves readings every 3 seconds. After a crash, Hikma says what most likely happened (a power cut, heat, memory, a hang) and shows the minutes before. After a power cut it loads the same chat model again and offers to re-run the jobs that were cut off. With a UPS it shuts down cleanly before the battery is empty. A **power-cut calendar** shows at which hours the power usually goes and how long it stays off, and warns before long work in a risky hour. |
| **Processes, Hardware, Logs, Activity** | Programs and containers, temperatures and disks, a searchable system log, and a full audit trail of who changed what. |
| **Schedule** | Switch to Video mode at night, check for updates every morning, tidy up weekly; skipped automatically while a job, a tool or a chat request runs. |
| **System** | Updates, restart, clean-up, alert thresholds, access roles and API tokens, and a setup check that says how to fix what's missing. **Your own services** (any systemd unit or container) sit next to the built-in ones. |
| **Everywhere** | Phone push alerts (ntfy) and webhooks (Discord, Slack, Home Assistant), notification bell, command palette (`/`), keyboard shortcuts (`?`), three looks, light and dark, in English, Arabic, Kurdish (Sorani), Urdu, French and Turkish, with right-to-left layouts; a reader can correct any phrase from the dashboard and send the corrections. On a phone it installs as an app with a bottom tab bar. |

Also: a Prometheus endpoint at `/metrics`, a JSON API for everything (`/api/help`), and a `hikma` command
that does what the dashboard does, so scripts and AI agents on the machine can use it too.

## Requirements

- Linux with systemd (developed on Ubuntu 26.04; any recent distribution should do)
- Python 3.11 or newer. **No Python packages to install**: Hikma uses only the standard library.
- The services you want it to manage. Hikma expects, by default:
  - llama.cpp `llama-server` in router mode as a systemd service, with a presets file
  - ComfyUI as a user service (optional)
  - Open WebUI and ntfy in Docker (optional)
  - Tailscale for access from your other devices (optional, recommended)

Every path, port and service name can be changed in the config file, and anything you don't run can be turned off.
**Starting from a bare machine?** [docs/setup.md](docs/setup.md) goes from BIOS to phone, with ready-to-copy service files.

## Install

```bash
pipx install git+https://github.com/specOper99/hikma
hikma install                 # a starter config, and the dashboard as a user service
hikma doctor                  # what is ready, what is missing, and how to fix it
```

Or from a checkout, which is also how you work on Hikma:

```bash
git clone https://github.com/specOper99/hikma.git ~/hikma
cd ~/hikma
scripts/install.sh            # the same, plus a `hikma` command in ~/.local/bin
```

Open <http://127.0.0.1:8090>. To use it from your phone or laptop, share it on your tailnet:

```bash
hikma share dashboard on      # https://<your-machine>.<tailnet>.ts.net:8090, only for your Tailscale account
```

**Optional, once:** model management, system updates and restarts need root. Instead of running the dashboard
as root, Hikma uses a small, audited helper that can do only those jobs and checks every path it is given:

```bash
sudo bash root/install.sh     # undo: sudo rm /usr/local/sbin/hikma-root /etc/sudoers.d/hikma
```

(With pipx, `hikma install` prints the full path of that script.)

Running from the checkout without installing: `bin/hikma serve`.

## Configure

Everything machine-specific lives in `~/.config/hikma/config.toml`. Start from
[`hikma.example.toml`](hikma.example.toml); every key is optional. Highlights:

- `[dashboard] outputs_dir`: where ComfyUI saves results (the Gallery and Create pages read it)
- `[chat] presets`: llama.cpp's router presets file (models are added and removed here)
- `[tailscale] shares`: which services are shared on your tailnet and on which ports
- set `enabled = false` for any service you don't run

## Security model

Hikma controls a machine, so it is careful about who can reach it:

- It listens on **127.0.0.1 only**. Remote access goes through `tailscale serve`, which adds the visitor's
  identity; Hikma then accepts the machine owner, and people the owner has listed with a **role** (viewer, operator
  or admin). No passwords to leak. Scripts use **API tokens** with a role, stored only as hashes and revocable.
  Apps that only chat get a **chat API key** instead: it reaches the loaded model through `/v1`, with its own count
  and daily limit, and nothing else.
- Requests must name an allowed host (blocks DNS rebinding). Actions are POST-only, need a custom header and
  a same-origin request (blocks cross-site request forgery). Nothing changes state on GET.
- The dashboard runs as your user. Root-only steps go through `hikma-root`, a short script with an allowlist
  of commands, strict path checks and no shell. It is the only thing in `sudoers`.
- A strict Content Security Policy: only Hikma's own scripts run in the page.

See [SECURITY.md](SECURITY.md) for reporting a vulnerability.

## Documentation

| | |
|---|---|
| [Setup](docs/setup.md) | from a bare machine to a working server |
| [User guide](docs/user-guide.md) | what each page is for, alerts, automation |
| [Troubleshooting](docs/troubleshooting.md) | what you see, why, and what to do |
| [Strix Halo settings](docs/strix-halo.md) | memory, kernel, firmware and llama.cpp, with sources |
| [Your own tools](docs/tools.md) | programs of yours on the Tools page: forms, the queue, chains |
| [AI assistants (MCP)](docs/mcp.md) | the dashboard as tools for Claude Code, OpenCode and other MCP clients |
| [API reference](docs/api.md) | every route, its role and its body |
| [What stays the same](docs/compatibility.md) | what scripts may rely on, and how changes are announced ([OpenAPI](docs/openapi.json)) |
| [Security](docs/security.md) | what Hikma defends against, and the ASVS 5.0 checklist with its evidence |
| [Architecture](docs/architecture.md) | how the code is organised |
| [Releasing](docs/releasing.md) | tagging a release, checking its files, screenshots, publishing to PyPI |

## Strix Halo notes

[`docs/strix-halo.md`](docs/strix-halo.md) collects the settings that matter on Ryzen AI Max machines
(memory split, kernel and firmware versions, llama.cpp backends and flags, power, memory pressure), each with
its source. The Health page checks them for you.

## Develop

```bash
python3 -m pytest             # tests (standard library + pytest only)
ruff check src tests && ruff format --check src tests
scripts/browser-test.sh       # every page in a real browser, against the demo
bin/hikma demo                # the dashboard on made-up data
bin/hikma serve               # the real thing, from the checkout
```

The front end is Preact + htm with **no build step**: edit `src/hikma/static/js/*.js` and reload.
Read [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/architecture.md](docs/architecture.md) first.

## Thanks

Built on the work of [llama.cpp](https://github.com/ggml-org/llama.cpp), [ComfyUI](https://github.com/comfyanonymous/ComfyUI),
[Open WebUI](https://github.com/open-webui/open-webui), [ntfy](https://ntfy.sh), [Tailscale](https://tailscale.com),
[Preact](https://preactjs.com) and [htm](https://github.com/developit/htm), [uPlot](https://github.com/leeoniya/uPlot),
[Lucide](https://lucide.dev) icons and the [Fontsource](https://fontsource.org) fonts (licenses in
`src/hikma/static/vendor/`), and on the Strix Halo community's measurements cited in the docs.

## License

[MIT](LICENSE)
