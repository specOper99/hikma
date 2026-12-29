# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed
- Links in the notes of a release on GitHub lead to the documents of that version; they led nowhere.

## [1.0.0] - 2026-12-29

### Added
- **What 1.x keeps, written down and tested**: API routes, commands and options, settings, what a tool prints, webhooks and
  the assistant's tools ([`docs/compatibility.md`](docs/compatibility.md), [`docs/promises.json`](docs/promises.json)).
- **Settings are checked.** A misspelt or wrong line in `config.toml` no longer goes unnoticed or stops the start: it is left
  out, and `hikma doctor`, the Setup check and the log name it, with the nearest name that exists.
- **Up from every release since 0.6, and back.** Each change is tested on that way, and that a copied data folder works on
  another computer.
- `hikma restore <file>` puts a backup back; `hikma <command> --help`; `hikma version`. Backups also hold model notes and a
  copy of the settings file.
- **Guides in four kinds**, for learning, doing, looking up and understanding ([`docs/README.md`](docs/README.md)). New: first steps, running
  Hikma (backup, update, going back, moving, what each alert means), all commands, improving a translation, the reasons for the main
  decisions, a [roadmap](ROADMAP.md) and the answers to the OpenSSF checklist.
- **An accessibility statement**: what was tested and how, and what is known not to work ([`docs/accessibility.md`](docs/accessibility.md)).
- The browser test opens every page at 320 pixels, and in a made-up language with long words.

### Changed
- **`hikma` refuses an option that it does not know**, and says which one was probably meant. It left them out silently before.

### Fixed
- Numbers above a thousand were left in English in French and other languages that write them with a space.
- What a service does, and the size and speed of a model, were cut off on the Overview; two marks beside each other
  ran into each other on the Models page, and long names under the phone's buttons.
- Prompts, device names and file kinds were looked up in the language file; names stay as they are now.

## [0.9.0] - 2026-12-29

### Added
- **Answers where you acted.** What a button did is said beside it, not in a corner of the screen; it stays until you
  close it when it went wrong, with the next step. Every error has a code, and says what to do next.
- **Undo** for ten minutes after removing an output, a queued or held job, a template, a scheduled action, a webhook, a
  tool or its runs, or muting alerts, in place of the question before it. What cannot be brought back still asks first.
- **What runs, on every page**: one line at the top with the job's progress and the time it still needs.
- **An Overview that starts with what needs a look**: the checks by group, and what failed, each with a link to it.
- **A Simple view** (Customize) with only the pages for using the models, not for managing the machine.
- **Keys for what a page does**, shown with `?`, besides the ones that change pages. They can be switched off.
- **Your tools in your language**: `[tools.words.<language>]` in the settings translates what your own tools say.
- **Service levels** on the Health page: how much of the time Hikma answered, how quick it was, what went on after a
  restart, and whether a data file was lost, over thirty days, each with its goal. Time when the computer was off does
  not count.
- **The API as a promise.** [`docs/openapi.json`](docs/openapi.json) describes every request and answer, for programs
  that read OpenAPI; [`docs/compatibility.md`](docs/compatibility.md) says what will not change without notice, and
  how long the notice is.
- **Releases anybody can check.** The files are built on two machines and must be the same byte for byte, signed with
  a statement of where they come from, and come with a list of the parts that others made. How to check them:
  [`docs/releasing.md`](docs/releasing.md).
- [`docs/security.md`](docs/security.md): what Hikma defends against and what not, and the 253 requirements of
  OWASP's ASVS 5.0 one by one, with the evidence.

### Changed
- **Unknown fields and parameters are refused**, with a list of what the action takes. A script with a misspelt field
  was told that all is well before. An answer that is an error still has its `error` text, and now `code`, and `hint`
  or `page` where they help.
- Ten wrong tokens or keys within a minute make that sender wait; so do more than 120 changes or 3,000 reads.
- The page runs only Hikma's own scripts and styles: the policy the browser gets allows nothing inline.
- **The root helper is version 5.** It refuses a file outside the staging folder that is named with `..`, and
  arguments that are too long or hold control characters. The one before goes on working; to update it run
  `sudo bash root/install.sh`.
- Words that count follow each language's own grammar (Arabic has six forms), and a name of a model or file keeps its
  order inside Arabic, Kurdish and Urdu text.
- Every button can be hit with a finger, and each page's code is fetched when it is opened.
- **Pages open sooner on a slow line**, because the browser asks for all the parts at once, and what you read does not
  jump when the numbers arrive.
- `[dashboard] hsts = true` tells browsers to use only https for this machine's name. It is off, because it would hold
  for every other port of that name too.
- **For developers**: `scripts/mutation.py` breaks one small thing at a time in the files that decide who may do what
  and that start programs, and looks whether a test notices. Lighthouse runs on every change. The tools of the tests
  and of the build are pinned by their sums.

### Fixed
- **The Hugging Face token was sent along** to the file servers that Hugging Face redirects a download to. It goes to
  huggingface.co only now.
- A chat key's tokens were counted a moment after the answer left, so a quick second request could pass the daily limit.
- The *Logs* page sat a few points further to the right than the other pages.

## [0.8.0] - 2026-12-28

### Added
- **A theme you control.** Customize has a look for the day and one for the night, any accent colour of your own (made a
  little lighter or darker when text in it could not be read, and it says so), normal or high contrast in every look,
  four text sizes, spacing, corners, less motion, and the colours for kinds on or off. The command palette has the
  main ones too.
- **The same theme on every device.** It is saved with your login (`GET` and `POST /api/prefs`), so a change on the
  phone reaches the desktop in a few seconds; *Only on this device* keeps one apart. It is there before the page is
  drawn, so no other theme shows first.
- **The guides as pages** in your theme, with their headings, tables and a contents list, instead of plain text.
- Windows high contrast is supported: what is chosen or pressed has an edge, not only a colour.
- **A start and a stop you can rely on.** `/livez` and `/readyz` say, without a login, whether Hikma answers and whether
  it has looked at the machine; systemd is told when it is up, and starts it again when it answers nobody for two
  minutes; asked to stop, it saves first. Run `hikma install` once after updating: this is in the service file.
- **One way to write to the log**: lines of `key=value` with a level, the part that speaks and the request's number,
  which the browser gets as `X-Request-Id`. A fault that comes back every few seconds is written once in ten minutes.
- **The data folder knows its layout** (`version.json`): a later Hikma can change a file's form with a copy kept first,
  and an older one says so instead of misreading a newer folder. Going back to 0.7 stays possible.
- `docs/design.md`: the rules for colour, text, space and words that the interface follows.

### Changed
- Text comes in seven sizes and space in nine steps, instead of seventeen and twenty-five, and no colour is written
  outside the theme. Three checks hold that: `check-css`, `check-contrast` and two new parts of the browser test.
- The edges of buttons and fields are easier to see: at least 2 to 1 against what is behind them.
- The Models page shows what each model needs at once: the memory is measured once for the whole list (29 models took
  1.5 seconds, and take 0.06). The memory planner below it reads each model file's header once, until the file
  changes, instead of twice on every visit (2.4 seconds, and now 0.1).
- **For developers**: no type errors, no function with more than fifteen branches, and errors are caught by name except
  where one must not stop the rest, with the reason beside it. The tests reach 92% of the lines (75% before) and every
  line of what decides who may do what, writes files or runs as root. The front end has unit tests in Node's own
  runner, no line of code over 160 characters and no file over 600 lines (the Studio pages are four files now), and both
  sides are tried on random input made from a seed. Nothing new has to be installed for any of it.

### Fixed
- **A request that gives a negative length** was read without an end, holding a thread of the server and its memory. It
  took someone who may already use the dashboard, or a chat key, to send one; it is refused now, and so is a request
  that is not a JSON object.
- One wrong kind of value in one tool of the settings file kept every tool from loading.
- A model file with an unusual Unicode line break in its name could split a line of the chat server's presets. The root
  helper refuses such names (`sudo bash root/install.sh` brings the new helper; nothing else in it changed).
- A file name longer than a disk allows, in an address or a tool's form, was a server error on Python before 3.14.
- **Reset** in Customize did nothing.
- On a phone the Logs page cut its lines off at the edge, and on a wide screen the list did not use the room it had.
- With large text on a phone, a long panel heading ran out of its panel. It takes a second line now.
- White text on red buttons was hard to read in the dark looks.
- The disk warning counted space that Linux keeps for itself as free: a disk that was 97% full was shown as 92%.

## [0.7.0] - 2026-12-28

### Added
- **One list everywhere.** All the dashboard's lists (models, files, downloads, runs, processes, containers, ports,
  logs, activity, checks, jobs, keys, stats, sudden stops and the rest) are now the same component. Every column with
  a value sorts, by mouse or keyboard, a second one with Ctrl; longer lists have a search box, filters with counts,
  and a *View* menu that hides columns and sets rows closer; more than fifty rows come in pages, and nothing is cut
  off without saying so. How a list was left is remembered, and stands in the address as a link. On a phone or in a
  narrow panel each row stacks into names and values. Files, downloads and tool runs can be ticked and dealt with
  together. A list that cannot load says why, with *Try again*, and "no matches" is told apart from "nothing yet".
- **The Gallery sorted by the server**: by date, name, size or length, filtered by type, model and age, in pages.
- **A part of a page that fails no longer takes the page with it.** It says so in its place, with *Try again*, and
  the activity log gets a line, once an hour for the same fault.
- **`SECURITY.md` with dates**: a first answer in 7 days, publication at the latest 90 days after a report.
- **For developers**: a test of every route as nobody, viewer, operator and admin, from other sites and under other
  host names; coverage of lines and branches, type errors and download size, each with a limit that may only improve;
  contrast of every theme; axe on every page; lists that sort, filter and survive a reload, in the browser test, which
  now runs in six parts at once. Workflows pin every action to a commit and read only; CodeQL and Scorecard run weekly.
- **Tools grouped by the kind of work.** With more than six tools the Tools page lists them under *Video*,
  *Pictures*, *Sound and voice*, *3D* and *Text*, each kind in its colour, with a box that finds a tool by a word
  of its name or of what it does; on a phone, choosing one brings its form into view. The alert rules are sliders
  within the range each takes, a model's thinking limit is a choice of usual sizes, and booking the GPU offers the
  usual reasons to pick. The demo has seven tools, so it shows the groups.
- **Forms that ask for choices, not typing.** A tool's form picks its control from what the field says
  (docs/tools.md): a `choice` of a few words is a row of buttons and `other = true` adds a word of one's own; the
  new kind `tags` takes several of a list as buttons that stay pressed; a `number` gets a less and a more button or
  a slider (`step`); fields that stand for one another (`alt`) sit behind one switch; `advanced` moves a field
  under *More options*, and `section` and `icon` give the form headings and icons. A field can take its choices
  from the machine with `from = "<list>"`: a list is a folder whose sub-folders are the choices, or a program that
  prints them (`[tools.lists.<name>]`), read again every few seconds. Choices with a note or a sound are cards
  with a *Listen* button (`GET /api/tool-sound`). On Create, a width and a height become shapes and a length in
  frames becomes seconds, as buttons, with steppers for batch size and steps; on Chat, creativity is three
  choices; an API key's daily limit is a pick list; renaming a template asks in a dialog of the dashboard.
- **One colour for each kind of work.** Pictures, video, sound, 3D and text each have a colour, always with
  their icon, on the template and tool tabs.
- **Side by side** on the Models page (`hikma side-by-side <model> <model>`, `GET /api/side-by-side`). The same
  prompts go to two chat models, one after the other, and their answers are shown next to each other with the speed
  of each. You pick the better answer each time, or *No difference*, and the run ends in a count: "preferred in 4
  of 6". The prompts are your own (five examples until you write some). *Hide the names until I pick* shuffles the
  two answers of every prompt and keeps the names and speeds back until that pair has a pick. A run loads each model
  in turn and then puts back the one that was loaded. It is refused while the GPU is booked by someone else, a
  ComfyUI job runs, a chat request is being answered, or a model would not fit in memory. Prompts and answers stay
  in the data folder; the activity log gets the models' names and the count only.
- **Keys for the chat API** (System → *Chat API keys*, `hikma chat-key new <name> [--daily <tokens>]`,
  `GET /api/chat-keys`). One key for each person or app: `/v1/...` on the dashboard's port takes
  `Authorization: Bearer hkc_…` and passes the request on to the chat server, answers streamed as they come. Each
  key has its own count of requests and tokens (also per range on the Stats page), can have a daily limit of tokens
  and can be switched off and on. A key is shown once and kept only as a hash; it reaches the chat paths and a
  loaded model only, so it cannot load or change a model or open anything else on the dashboard. The chat server's
  own port is as it was: turn its Tailscale share off when every device should need a key.
- **More in the 3D viewer.** Splat files (SPZ, versions 2 and 3) are drawn in the page as the clouds of soft points
  they are, sorted again only when the view turns. A printable part (STL) says whether it is a closed solid, with its
  volume, or how many edges are open or shared by too many faces. *Measure* gives the distance between two points
  clicked on a model, snapping to a corner that is near. A splat file that stands on its head (many tools write them
  with "up" pointing down) is put right with *Turn over*, which the browser remembers.
- **A tool can ask before it goes on.** A program prints one `@ask` line with a question, the things it has made so
  far and up to four choices; its run on the Tools page then shows the pictures and the buttons, the Now page says
  that it waits, and the phone gets an alert (*Questions from tools*). Items can be marked, and their text changed
  where the tool allows it: "make these two pictures again, with these words". The answer reaches the program as a
  file, so nothing a person types becomes part of a command, and it survives a restart of the dashboard and a power
  cut. See [docs/tools.md](docs/tools.md).

### Changed
- **Faster to open.** Pages, styles and answers are compressed and the browser keeps what has not changed: a second
  visit fetches almost nothing.
- **Files that a power cut cannot damage.** Settings and records are written beside the old file, forced to the disk
  and then swapped in; a file found damaged is set aside and the version before it is used.
  Only the account that Hikma runs under can read them.

### Fixed
- **Accent colours on a light theme.** Four of the six were too pale to read as text or under a button's label. Each
  is now darkened until it has at least 4.5 to 1, and no further.
- **Easier with a screen reader, a voice or a keyboard.** The spoken name of a button holds the words on it, the
  activity feed, logs and code scroll with the arrow keys, what is switched off is quieter but readable, and the box
  that ticks a whole list has room around it. In other languages, names in lists that had a translation stayed English.
- **Model names in full.** The list of chat models wraps long names, notes and file details instead of cutting them.
- Without Tailscale, a request with the header `Origin: null` passed the same-origin check. The `X-Hikma` header, which
  another site cannot send, still stopped it.
- **A machine with no ComfyUI folder.** The Models page, the model library and the list of newer models gave no
  answer when the folder named under `[comfyui] dir` did not exist, as on a machine where Hikma was just installed.
  CI now installs Hikma on a fresh machine both ways the README gives, starts it with the starter settings and asks
  every page's data (`scripts/install-test.sh`), and a test asks every route with nothing installed at all.

## [0.6.0] - 2026-12-26

### Added
- **Tools: your own programs on the dashboard.** List a program under `[[tools.list]]` in the settings with the
  fields of its form (text, number, choice, switch, file) and it gets a page: start it from any device, send it a
  file or pick one from the Gallery, watch its progress, read its log, open what it made. A run is its own systemd
  unit, so it outlives a restart of the dashboard; the phone hears once when it ends; and a tool that keeps its work
  is carried on by itself after a power cut. Arguments are built from the form and never pass through a shell.
  See [docs/tools.md](docs/tools.md).
- **Now**: a page with everything that is running. Each chat request, the ComfyUI job, tools, downloads and what
  waits, with memory held, energy so far and, from past runs of the same thing, when it should end
  (`GET /api/now`). It reads only what Hikma already keeps: looking takes nothing from the work.
- **A record of every job.** Time, peak memory, lowest free memory and energy of each finished ComfyUI job and tool
  run (`GET /api/ledger`, *Finished lately* on the Now page). Tools and Create say what past runs took.
- **Why it is slow.** When generation is held back the Now page names the cause: memory pressure, heat, a chat
  request and a job sharing the GPU, the power profile, a busy processor or disk, or steps slower than in past runs.
- **Booking the GPU.** `hikma gpu claim <minutes> [why]` or *Book the GPU*: while it is booked, nothing that takes
  the GPU is started for anybody else (tools, jobs, mode changes, model loads, speed tests, scheduled actions, held
  jobs), and everybody sees who has it and until when. `--claim <id>` passes for the holder, `--over` for anyone,
  on the record. `hikma gpu wait` is for scripts. A chat model that is answering is no longer unloaded or swapped
  out without a question.
- **Tools: a queue, and one tool after another.** *Add to queue* starts a run when the tool and the GPU are free,
  optionally not before a time of day; *Then…* chains tools, each on what the one before made.
- **Tools can be added on the page** by administrators, for programs in folders the settings name
  (`[tools] editor_dirs`). Off until a folder is named.
- **Compare** in the Gallery: two pictures or two videos one over the other with a slider, or side by side.
- **Live preview** of a job queued from Create, on the Now page. Off unless turned on, since it is the one feature
  here that costs a job time on each step.
- **`hikma mcp`**: the dashboard as tools for AI assistants (Model Context Protocol). See [docs/mcp.md](docs/mcp.md).
- **Newer models** on the Models page (`hikma model-updates`, `GET /api/model-updates`). A check asks Hugging Face
  about the models you have and lists: files that were **replaced** in their repository since you downloaded them,
  a **newer version** from the same publisher, **versions with your words** (set words such as `instruct` and it
  looks for builds whose name has one), and a short **worth a look** list of recent, popular models for what the
  machine already does. It leaves out builds of what you have, anything smaller or not newer, and what would not
  fit in memory, and says how many of each. *Read their pages* has the loaded chat model read each new model's page
  and say what it claims; it never loads a model for that. Hikma only lists: every download stays your own click,
  and a finding you do not want is hidden with one. The check can run from the Schedule page and send an alert when
  something new appears. Only public repository names go to Hugging Face; searching by your own file names is a
  separate step that asks first.
- **3D models open in the Gallery.** A GLB or STL file is drawn in the page: drag to turn, scroll or pinch to zoom,
  right-drag to move, a light or dark backdrop. It is drawn by the browser of whoever looks at it, so a preview
  takes nothing from the AI jobs. The first look leaves a picture for the model's Gallery card. Results of tools
  and the Overview's latest results open the same way.

### Changed
- **Video mode unloads the chat model only when it has to.** It keeps the model loaded when the largest video job
  measured on this machine fits beside it with the usual 12 GiB to spare, says which it will be and why before it
  switches, and offers the other choice (`hikma mode video --unload`, `{"mode": "video", "unload": true}`). Where
  nothing has been measured yet it unloads as before. `GET /api/mode-plan` is the decision, with its figures.
- A job's memory need is also learned from past runs of the same nodes and models under another output name, so a
  tool that names every job's output differently is checked against what its earlier jobs needed.
  `POST /api/job-fit {graph}` answers for a job a tool is about to queue itself.
- Stopping or restarting the chat server or ComfyUI, switching modes, loading and unloading models, freeing
  ComfyUI's memory and queuing jobs now ask the booking first. Scripts that call these while somebody else has
  booked the GPU get a refusal that says who has it and until when.

### Fixed
- ComfyUI was reported as "running but not responding", and its job vanished from the dashboard, whenever a model
  kept its web server from answering during a long step (some video models do, for a minute or two at a time). A
  ComfyUI that was seen working on a job a moment ago and whose process is still there now counts as busy: the job
  stays on the page with its progress, no alert is sent, and the uptime history shows no outage. Silence without a
  job, or for longer than 15 minutes, is still reported.
- A ComfyUI job that had not reached its first step showed the step count of the job before it when that job had
  been stopped part-way.
- Only the 30 newest background tasks were listed and saved. With a long row of downloads, older ones that were
  still waiting disappeared from the list and were not resumed after a restart. Every unfinished task is kept now.
- On phones, long model names, file names and figures were cut off at the edge of the screen on several pages. They
  wrap now.

## [0.5.0] - 2026-12-25

### Added
- **Your own services.** List any systemd unit or Docker container under `[services] extra` in the settings and it
  appears on the dashboard like the built-in ones: status, start and stop, logs, health check, uptime, the schedule.
  A user service or container that uses the GPU gets its own line in the GPU memory breakdown.
- **Chat.** Conversations are kept as a list (in the browser), a picture can be attached for models that can see
  (paste, drop or pick it), and "Ask another model" puts a second model's answer beside the first.
- **Review a translation.** Customize → *Review this translation* lists every phrase next to its translation. A
  correction is used at once in that browser and can be saved to a file to send to the project.
- **Which model for what** on the Models page: your own note per model, when it was last used, its requests and
  speed, and what could be tidied away (models unused for a month, files no model uses, leftover downloads).
- **Hold a job until later.** Create has a *Later* button: Hikma keeps the request and queues it at the chosen time,
  also after a restart. After a risky hour the power-cut calendar suggests the next calm one.
- **A demo in the browser.** `scripts/build-demo-site.py` writes the demo as plain files that need no server (a
  service worker answers for it), and GitHub Pages publishes it, so the dashboard can be tried from a link.

### Fixed
- Text marked as not to be translated (what you type in chat, prompts, log lines, names) was translated anyway in
  every language but English, because the marking never reached the page. It is left alone now.
- The setup check now compares the folder where Hikma stages downloads with the one the root helper accepts. When
  the two differed (a `staging_dir` kept from an older setup), model installs and chat templates failed with "the file
  must be in the staging folder" and nothing said why. The error message now points to the check as well.
- A system service that could not be started named a script that no longer exists.
- A second independent review of this version's changes found eleven smaller problems, all fixed with tests; among
  them a held job that would have been dropped when ComfyUI started after Hikma, and a picture being sent to a model
  that cannot see.

## [0.4.0] - 2026-12-24

### Added
- **Demo mode.** `hikma demo` serves the whole dashboard from an invented machine: it starts nothing, reads nothing and
  changes nothing, so anyone can try Hikma without the hardware. The README screenshots come from it.
- **Install with pipx.** `pipx install git+https://github.com/specOper99/hikma`, then `hikma install` writes a starter
  config and the user service. The root helper and the example config now ship inside the package. A workflow for
  publishing to PyPI is ready (see docs/releasing.md).
- **Model settings.** Each chat model has a Settings dialog (and `hikma model-set`): context length, a thinking limit,
  a LoRA, and your own chat template for a model whose built-in template the chat server refuses.
- **Memory check before image and video jobs.** Hikma follows the most memory ComfyUI holds during a job and keeps that
  peak per workflow. Create warns when the next job would not fit next to what is loaded, offers Video mode, and asks
  before queuing anyway.
- **Power-cut calendar** (Hardware → Power cuts, and `hikma crashes`): cuts in the last 30 days by hour of the day and
  by day, and how long the power usually stayed off. Create and the download dialog warn before long work in an hour
  when the power often goes.
- **Kurdish (Sorani), Urdu, French and Turkish** interfaces, next to English and Arabic. They were translated without
  a native speaker's review: corrections are welcome. Arabic, Kurdish and Urdu now use a bundled font
  (IBM Plex Sans Arabic) so they look the same on every device.
- **Browser tests.** `node scripts/browser-test.mjs` opens every page in Chrome against the demo, in English and
  Arabic, at desktop and phone size, presses the main buttons, and fails on any script error or failed request.
  CI runs it, and also builds the package and starts the demo from the installed wheel.

### Security
An independent review of the code found the problems below. All are fixed, each with a test. **Update from any
earlier version**, and run `sudo bash root/install.sh` again so the root helper is replaced too.
- **A request could hide a second one in its body.** The server kept a connection open after refusing a request
  without reading its body, and then read that body as a new request. The hidden request carried none of the
  proxy's identity headers, so it counted as the owner's: a web page open in your browser, or any device on your
  tailnet, could have run admin actions. Every connection now carries one request.
- **Root helper.** `install-model` checked a file by name and then moved it by name, so a compromised dashboard
  account could swap the name in between and delete or misplace other files. Both installs now pin the staging folder,
  check the open file, and delete nothing by name. Names and numbers are matched whole (a trailing line break or
  another script's digits were accepted), and no setting may contain a control character.
- An operator could run any scheduled action on demand, including an admin's restart or update, and could force a
  model load or a job past the memory check. Both now need the admin role.
- A viewer could list every user's processes and logins, and could search Hugging Face with the owner's token (which
  shows private repositories). These now need the operator or admin role.
- A restored backup could put back a schedule that runs actions Hikma never schedules, or a webhook address that
  skips the address check. A scheduled item is also checked again when it runs.
- Webhooks are no longer sent to a name that resolves to a link-local address.
- Create took an absolute path as an image name. A result file whose embedded workflow is not a workflow no longer
  breaks the Gallery for everyone.

### Changed
- The root helper is version 4 (adds changing a preset and installing a chat template). Run
  `sudo bash root/install.sh` again to get it; until then the model Settings dialog says so.
- The language switch is a list.

### Fixed
- The setup check said only "run the installer" when the settings named an older root helper file, so installing
  changed nothing. It now also gives the settings line to change.
- Arabic: live chat details (context, cached tokens), roles, template kinds and a few download messages were
  still shown in English.
- The Create page asked the server about memory before a template was chosen, which logged a failed request.

## [0.3.0] - 2026-12-23

### Added
- Arabic interface with a right-to-left layout. Customize → Language; "Automatic" follows the browser. Other
  languages need one file (see CONTRIBUTING).
- Power cuts are recognised by themselves: after a cut the router restarts too, so the network comes back much later
  than after a normal start. A stop with that sign is reported as a power cut, not as a fault of the computer.
- After a sudden stop the chat model that was loaded is loaded again, and jobs that were cut off can be run again
  with one press (or automatically, if you turn that on). One phone alert says what happened and what was restored.
  Hardware → Power cuts, and `hikma cut-off`.
- Battery backup (UPS) through NUT or apcupsd: charge and time left on the dashboard, an alert when the power goes
  out and when it is back, and a clean shutdown before the battery is empty. Not yet tried on a real UPS.
- The command palette also finds actions by their translated names.
- README screenshots.
- Black box: a reading is saved to disk every 3 seconds, so the moments before a sudden stop are never lost.
- Sudden stops, on the Hardware page and as `hikma crashes`: the likely cause of each one, from the reset reason the
  AMD kernel logs, the last readings and the last log lines, and what several stops have in common.

### Changed
- Text contrast meets WCAG AA (4.5:1) in every look, light and dark.
- The phone alert after a sudden stop names the likely cause.
- The layout uses start/end instead of left/right throughout, so it mirrors for right-to-left languages.
- The root helper is version 3 (adds `poweroff` for the UPS shutdown). Run `sudo bash root/install.sh` again.

### Fixed
- Sending a chat message from the dashboard failed on the server (since 0.2.0).
- Downloads that were running when the service restarted were not saved, so they did not resume (since 0.2.0).
  After a power cut they now wait for the internet to come back, for up to about half an hour.
- A model's vision file (mmproj) was only recognised when its name began with "mmproj", so some models were added
  without it.

## [0.2.0] - 2026-12-22

### Added
- Access roles (viewer, operator, admin) for other Tailscale logins, and revocable API tokens for scripts.
- Setup check: `hikma doctor` and a panel on the System page, with the fix for each gap.
- Memory planner: what every chat model needs at each context length, with room kept free for images and video.
- Alerts to other apps: Discord, Slack, Home Assistant or any JSON address.
- Settings backups saved on the server, by hand or on a schedule (newest 14 kept).
- A notice when a newer Hikma is available (can be turned off).
- Phone layout: bottom tab bar, larger touch targets, and installable as an app; a new icon.
- Guides for setup, everyday use and troubleshooting; example service files; a generated API reference.

### Changed
- Downloads interrupted by a restart resume by themselves, and one download can't be written by two processes.
- Services turned off in the config disappear everywhere, including modes, pages and health checks.
- On wide screens the content is centred.

### Fixed
- Panels that overflowed the screen on phones and laptops, and form fields out of line with their panels.
- Chat mode on a fresh install, or after removing the default model, now loads the first model.

## [0.1.0] - 2026-12-22

First public version, extracted from a dashboard built for one Strix Halo machine.

### Added
- Dashboard pages: Overview, Chat, Create, Gallery, Models, Schedule, System, Health, Stats, Processes,
  Hardware, Logs and Activity; notification bell, command palette, keyboard shortcuts, three looks.
- Strix Halo tuning checks (memory split, TTM limit, kernel, ROCm, MES firmware, GPU hangs, llama.cpp flags).
- Hugging Face downloads with resume and SHA-256 checks; "fits in memory" estimate; model removal.
- Templates from the workflow ComfyUI embeds in every output; image upload for image-to-video.
- Usage statistics (tokens, jobs, chip energy), uptime history, scheduled actions, phone alerts with muting.
- Prometheus endpoint at `/metrics`; JSON API with a reference at `/api/help`.
- `hikma` command line; configuration file; user-service installer; narrow root helper.

### Security
- Owner-only access over Tailscale, Host allowlist, same-origin and custom-header checks on every action,
  strict Content Security Policy.
