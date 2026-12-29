# How Hikma is built

Hikma is one Python package with no dependencies outside the standard library, plus a browser front end with
no build step. One process (`hikma serve`, a user service) serves the dashboard and the API, samples the
machine every five seconds and runs scheduled actions. The `hikma` command line calls the same functions
directly, or asks that process for long jobs such as downloads.

## Python package (`src/hikma/`)

Modules depend only on modules above them in this list, except where a function imports lazily to avoid a cycle.

| Layer | Modules | Job |
|---|---|---|
| Base | `config`, `confcheck`, `util`, `log`, `store`, `outside`, `filetype`, `accepts` | Settings from the TOML file, and what is wrong with them; running commands; HTTP to local services; the service's log; files that survive a power cut; the few addresses on the internet that may be asked; what a file is by its first bytes; what each request may hold |
| Records | `events`, `notify`, `webhooks`, `settings`, `access`, `undo`, `problems` | Activity log; phone alerts and muting; alerts to other apps; settings changed from the dashboard; roles and API tokens; taking back what was just removed; the code and the next step of an error |
| Machine | `system`, `services`, `tailscale`, `tuning` | Readings from /proc and /sys; systemd units and containers; Tailscale; Strix Halo checks |
| AI services | `llm`, `comfy` | llama.cpp router (models, memory check, live requests); ComfyUI (jobs, queue, workflows) |
| Combined | `modes`, `status`, `metrics` | One-step modes; the status snapshot, alerts and the background sampler; Prometheus output |
| Features | `blackbox`, `recovery`, `ups`, `jobmem`, `admin`, `ops`, `health`, `levels`, `studio`, `library`, `doctor`, `release`, `tools`, `ledger`, `booking`, `slow`, `now`, `preview`, `newer`, `beside` | Readings before a sudden stop, crash reports and the power-cut test; what was running, and putting it back after a stop; battery backup; models and system jobs; processes, logs and schedule; health, uptime and backups; the service levels; chat, create, gallery, stats; setup check; version check; your own programs with their queue and chains; what each finished job took; the booking of the GPU; what holds generation back; the Now page's snapshot; live preview of a job; newer models than the ones installed; two chat models on the same prompts |
| Entry points | `actions`, `server`, `cli`, `install`, `demo`, `mcp` | The action table and API reference; the HTTP server; the command line; first-time set-up; the dashboard on made-up data; the dashboard as tools for AI assistants |

Conventions:

- **State changes go through `actions.ACTIONS`.** Each action is `name -> function(body, source)` and returns
  a short sentence for the user. The server, the scheduler and the CLI all use this table, so every change is
  validated and logged the same way (`events.log_event`).
- **Every request has a role.** `server.identity()` decides who is asking, `access.py` decides what they may do. A new
  action needs admin unless it is added to `access.OPERATOR_ACTIONS`; a new route that shows secrets goes in `GET_ROLES`.
- **`/v1` is a separate door.** `chatkeys.door()` answers it before roles are looked at: a chat key is judged by
  itself, gives no role, and its request goes to the configured chat server and nowhere else. Dashboard tokens do
  not open it.
- **Optional services may be missing.** Check `config.SERVICES` before using one (`tests/test_minimal_setup.py`).
- **Errors meant for people** are `util.HikmaError("plain sentence")`. The server turns them into
  `{"ok": false, "error": ..., "code": ...}`, with a next step from `problems.py` when the sentence names none;
  anything else is a bug.
- **What a request may hold stands in `accepts.py`**, once. The server refuses what does not fit, and the API reference and
  `docs/openapi.json` are written from it.
- **What must not stop goes on in `with log.going_on(...)`**: the watchers and the savers. Everywhere else errors are
  caught by name.
- **Reads are cheap or cached.** The dashboard polls `/api/status` every few seconds; slow readings
  (disk sizes, Hugging Face, journal scans) are cached or run in background threads.
- **Root only through `root/hikma-root`.** The dashboard never runs as root and never builds a shell command.
  The helper lives inside the package (`src/hikma/root/`; `root` at the top is a link to it) so that a pip install has it too.
- **The browser demo is the same demo, as files.** `scripts/build-demo-site.py` writes every demo answer to a JSON file
  and `packaging/demo-site/sw.js` (a service worker) serves them to the unchanged pages; GitHub Pages publishes it.
- **The demo answers every route.** `demo.py` serves the same pages from an invented machine, and the browser tests
  run against it. A new GET route needs a demo answer (`tests/test_demo.py` fails otherwise), with invented names only.

## Front end (`src/hikma/static/`)

- `index.html` loads two third-party scripts from `vendor/` (Preact + htm, uPlot) and then `js/app.js` as an
  ES module. No bundler, no npm install: edit a file and reload.
- `js/lib.js` (helpers, preferences, constants) → `js/components.js` (shared pieces) → `js/overview.js`
  (Overview panels) and `js/pages/*.js` (one file per group of pages) → `js/app.js` (routing, header, sidebar).
- **What a page needs is asked for at once.** `index.html` names every module that `js/app.js` imports, and `js/first.js` adds
  those of the page at this address and the first answers of the server; `scripts/check-imports.mjs` fails when a list is not
  what the modules import. A panel whose data is on the way keeps its place (`StatsSoon`, `.roomy`), so nothing jumps.
- **Every list is a `DataList`** from `js/list.js`: say its columns, its first sort and its filters, and it sorts,
  searches, filters, pages, stacks on a narrow screen and remembers how it was left (in the address and in the
  browser). `js/listcore.js` holds the logic without a page, tested by `tests/js/list.test.mjs`; `scripts/check-js.mjs`
  fails on a list built by hand. `Rows` is for settings and a few fixed facts. The Gallery uses the same bar, but the server
  sorts and cuts it, because it can hold thousands of files.
- **A part that fails stays a part.** `Guard` in `js/components.js` stands around each page and panel: a fault shows a
  sentence and *Try again* there, the rest goes on, and the activity log gets one line (`POST /api/page-error`).
- One class name belongs to one feature, and a colour belongs in a token: `scripts/check-css.mjs` fails when a class
  is defined twice or used by no page, and when a colour is written into a rule. `scripts/check-contrast.mjs`
  reads the tokens of every theme and asks for 4.5 to 1.
- **Components are written in English.** `js/i18n.js` translates text and a few attributes as they reach the page,
  from one file per language in `js/i18n/`. Keys are the English text; numbers are `{0}`, `{1}`…, names `{a}`, `{b}`….
  Put `translate="no"` on anything that shows a name, a prompt or a log line. `scripts/check-i18n.mjs` checks the files.
- **Layout uses start and end, never left and right** (`margin-inline-start`, `inset-inline-end`, `text-align: start`),
  so right-to-left languages mirror without extra rules.
- Styles are in `css/app.css`, organised by area; colours and sizes are CSS custom properties, so the three
  looks (instrument, paper, terminal) and light/dark are only token changes.
- The page runs under a strict Content Security Policy: no inline scripts, no third-party hosts.

## Tests

- `python3 -m pytest`: the server. The `machine` fixture in `tests/conftest.py` is a computer that is not there: say what
  its programs print and its local servers answer, and look at what Hikma ran, asked and logged.
- `node --test tests/js/*.test.mjs`: the front end's logic, without a browser (`tests/js/page.mjs` stands in for one).
- `scripts/browser-test.sh`: every page in Chrome, against the demo; also at 320 pixels, and in a made-up language with long words.
- `scripts/upgrade-test.py`: data written by each release since 0.6 is read by this version, then by the old one again.
- `docs/openapi.json` and `docs/promises.json` list what 1.x keeps ([compatibility.md](compatibility.md)); tests compare them with the code.
- Rules that hold for any input are tried on random input from a seed (`tests/test_properties.py`, and `random` in
  `tests/js/page.mjs`). A failure repeats; `HIKMA_SEED=7` tries other input. They only call what reads or checks:
  never add something that acts on the machine.

## Data (`~/.local/share/hikma/`)

| File | Contents |
|---|---|
| `version.json` | the number of the folder's layout and the Hikma that wrote it last (`layout.py`) |
| `events.jsonl` | activity log (newest 3,000 lines kept) |
| `history.json` | 6 hours of readings for the charts |
| `uptime.json` | per-minute service states for 7 days |
| `usage.json` | tokens, jobs and energy per day |
| `settings.json`, `schedule.json`, `notify.json` | what you change on the dashboard (`notify.json` holds the private alert topic) |
| `tokens.json`, `webhooks.json` | API token hashes; webhook addresses (private files) |
| `blackbox/` | an hour of readings per run (last 6 runs); a report for each sudden stop; `starts.json` (how long the network took at each start); `state.json` (the loaded model and the queued jobs, for recovery) |
| `backups/` | the newest 14 saved settings backups |
| `downloads.json` | downloads, so interrupted ones resume after a restart |
| `templates.json`, `media-meta.json`, `thumbs/` | Create templates; Gallery metadata and previews |
| `model-origins.json`, `model-updates.json` | the repository each model file came from; the last list of newer models, what you hid and the words to look for |
| `side-by-side.json` | your prompts for comparing two chat models, and the last twenty runs with their answers and your picks |
| `ledger.json`, `gpu-claim.json`, `preview.json` | what each finished job and tool run took; the booking of the GPU; whether live preview is on and its latest picture |
