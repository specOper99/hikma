# User guide

What each page is for, and how to do the common things. Press `?` in the dashboard for keyboard shortcuts, or
`/` to search every action. On a phone, the bottom bar holds the pages you use most; the rest are under **More**.

## Use

**Every page.** What a button did is said beside it. Most removals can be taken back with **Undo** for ten minutes, until
Hikma is restarted. While a job runs, a line at the top shows how far it is. If the dashboard is for somebody who only uses
the models, choose *Customize → Pages → Simple*: it shows the pages for using them and leaves out the ones for managing.

**Overview.** The state of the machine at a glance, starting with what needs a look. The four *modes* are one-step setups:

| Mode | What happens |
|---|---|
| Chat | starts chat, speech and Open WebUI, loads your default model, frees ComfyUI's memory |
| Video | starts ComfyUI; the chat model is unloaded only if the largest video job measured here would not fit beside it |
| All on / All off | starts or stops every AI service |

Video mode says what it will do before it does it: "can stay loaded" with the figures, or "has to make room". On a
machine where nothing has been measured yet it unloads, to be safe. **Unload anyway** (`hikma mode video --unload`)
is there for a job larger than any before: a job's need is learned from past runs of the same workflow, not from its
size or length.

"Now running" shows chat on the left and images and video on the right, with progress, a Stop button and the queue.
The sliders icon in the header changes the look, the spacing, the charts and which panels you see.

**Chat.** Talk to the loaded model. *Think first* lets a reasoning model think before it answers. Conversations stay
in your browser. **Speed tests** give every model the same task, so results compare across models and days.

**Create.** Make images and videos from *templates*. A template is a ComfyUI workflow, taken from something you
already made: open a result in the Gallery and choose **Make more like this**. Then change the prompt, size, steps or
start image and press **Make it**. Leave the seed empty for a new variation each time.

**Gallery.** Everything ComfyUI saved, with its prompt, model and seed. Deleted files go to the server's Trash.
A **3D model** (a GLB, STL or SPZ file) opens in a viewer: drag to turn it, scroll or pinch to zoom, drag with the right
button (or two fingers) to move it, double-click to put it back. *Turn* lets it spin by itself and *Light background*
suits dark models. The arrow keys, + and - do the same from the keyboard. The model is drawn by your own device, so
looking at one costs the server nothing but sending the file; a large model takes a moment over a slow connection.
The first time a model is opened its picture is kept for its Gallery card.

A printable part (STL) also shows its width, depth and height in the file's own units, and whether it is a **closed
solid**, which a printer needs: every edge must belong to exactly two faces. A closed part shows its volume in cm³
(taking the file to be in millimetres); one that is not says how many edges are open or shared by too many faces.
A part with no side as long as one unit gets a warning: slicers read the
units as millimetres, so a file written in metres would print as a speck.
*Measure* gives the distance between two points: press it, then click two places on the model. A click near a corner
takes the corner itself, so an edge can be measured exactly. It works on GLB models too.

A **splat file** (SPZ, versions 2 and 3: a cloud of soft coloured points, which some 3D models write beside their
mesh) is drawn as points; it has no surface to measure. Many tools write splat files with "up" pointing down: if
yours stands on its head, press *Turn over*. The browser remembers it for every splat file, and the Gallery card gets
the picture the right way up. Files packed with Draco or meshopt, and splat files of other versions, are not drawn:
download those.

**Chat.** *Saved chats* lists your conversations; they are kept in this browser only. With a model that can see,
add a picture with the picture button, by pasting it or by dropping it on the message box. *Ask another model* under
an answer asks a second model the same question and shows both answers side by side; the chat server holds one model
at a time, so the other model is loaded in place of the current one, which takes up to a minute.

**Memory check for Create.** GPU memory is ordinary system memory on these machines, so a job that needs more than
is free can freeze the computer. While a ComfyUI job runs, Hikma notes the most memory ComfyUI held, and keeps that
peak for the workflow. Before you queue another job of that workflow, Create compares the peak with what is free now.
If it will not fit, it says by how much, offers to unload the chat model, and asks before queuing
anyway. A workflow that has never run here is not checked.

**Later.** *Later* on Create keeps the request and queues it when the clock next shows the time you choose, also
after a restart or a power cut (up to six hours late). In an hour when the power often goes, it suggests the next calm
hour. Waiting jobs are listed on the page and can be cancelled.

**Tools.** Programs of your own, each with a small form: a script that chains several models (an idea to a short
film, a recording to written minutes), a converter, a backup. Pick a tool, fill in its form (a file can be sent from
the device or picked from the Gallery) and press *Start*. *Runs* shows how far each one is, what it printed (*Log*)
and the files it made; the phone hears once when it ends. A run keeps going when the dashboard restarts. After a
power cut, a tool that keeps its work carries on by itself, and *Carry on* does the same for a run that failed or
that you stopped. The page appears once a tool is listed in the settings: see [tools.md](tools.md).

*Add to queue* keeps a run until the tool and the GPU are free (and, with *Not before*, until a time of day): fill
the queue in the evening and it works through the night, one run after another. *Then…* puts another tool behind the
one you filled in, working on what it made: idea to film, then sharpen, then dub. Under the tool's name the page
says what its past runs took.

A tool can also **ask before it goes on**, for example a film that shows its pictures before it makes the slow clips.
The run then shows the question with what it made: look at each picture, **Mark** the ones to change (and change
their words where the tool allows it), and press one of the buttons. The phone gets an alert when a tool waits, and
the question says what the tool does if nobody answers in time.

**Compare.** In the Gallery, press *Select*, tick two pictures or two videos, then *Compare*: one lies over the
other with a slider between them, or they stand side by side. Two videos play in step. Useful for a sharpened video
next to its original, or an edit next to the picture it started from.

## Lists

Every list works the same way. Press a column's name to sort by it, press again to turn the order around, and hold
Ctrl (⌘ on a Mac) to add a second column. Above a longer list are a search box, filters and *View*, which hides
columns and sets the rows closer together. A list remembers how you left it, and its address holds the sort and the
filters: bookmark `#processes?proc.sort=-mem`, or send it to someone. *Clear filters* and *Reset view* go back. On a
phone each row becomes a small card, and the sort is a pick list. Tick rows to do one thing to several: delete files,
take downloads or finished tool runs off their list.

## Manage

**Models.**
- *Get models*: search Hugging Face, open a repository, tick a file and press Download. The badge says whether it fits
  this machine. Downloads continue after a dropped connection or a restart, and are checked before they are installed.
- *What fits in memory*: what each model needs at each context length. Move the slider to keep memory free for video.
- *Files on disk*: which model uses each file; the *Unused* filter finds what can go.
- *Which model for what*: write a line about each model (what it is good for); Hikma adds when it was last used, its
  requests in the last 30 days and its speed. Below it, *Could be tidied away* lists models unused for a month, files
  that no model uses and leftover downloads.
- *Newer models*: press **Check now** (or run `hikma model-updates check`) and Hikma asks Hugging Face about what
  you have. It lists files **replaced since you downloaded them**, **newer versions from the same publisher**,
  **versions with your words** and a short list that is **worth a look**. The button on a finding opens its files
  under *Get models*; the crossed eye takes it off the list for good (*hidden by you* brings it back). What was left
  out is counted below the list: builds of models you have, models that are smaller or not newer, and models too big
  for this machine. Whether a model is *better* is a judgement Hikma does not make; tick **Read their pages** to have
  the loaded chat model read each new model's page and say what the page claims (a few minutes of GPU; skipped when
  no model is loaded or a job runs). Hikma knows where a file came from when it downloaded it, or from the activity
  log; for the rest, *Search by file name* looks the names up on Hugging Face after asking, or an administrator types
  the repository in. *Also look for versions whose name has one of these words* is for people who want, say, the
  `instruct` build of everything. The check never downloads, removes or loads anything. To run it every week add
  *Look for newer models* on the Schedule page; the alert *Newer models* (Setup, Alerts) tells your phone.
- *Side by side*: a list of newer models cannot say which one is better for you, so try the new one beside the one
  you have. Choose the two models and press **Run**: each is loaded in turn and answers the same prompts, and the
  model that was loaded before is put back at the end. Then read each pair of answers and press **This one** under
  the better one, or **No difference**. The top of the run counts your picks and shows each model's speed, loading
  time and memory need. Open *Your prompts* to replace the five examples with the questions you really ask (up to
  twelve); they are what makes the count mean something. Tick **Hide the names until I pick** for a fair test: the
  order of the two answers changes from prompt to prompt, and names and speeds appear only once a pair has a pick.
  A run takes the GPU for a few minutes, so it waits its turn like everything else: it is refused while the GPU is
  booked by someone else, a ComfyUI job runs or a chat request is being answered, and when a model would not fit in
  memory. **Stop** ends it early and keeps the answers it has. The last twenty runs are kept.
- *Settings* (the sliders button on a model, or `hikma model-set`): its context length; a **thinking limit** for a
  model that spends its whole answer thinking; a **LoRA**, a small add-on file from the chat model folder that changes
  how the model answers; and **your own chat template**, for a model whose built-in template the chat server refuses.
  Changes apply when the chat server restarts.
- After adding or removing a model, press **Apply changes** to restart the chat server.

**Schedule.** Switch modes at night, check for updates, back up settings. By default an action is skipped while a job, a tool
or chat is running.

**System.** Updates, restart, clean-up, alert thresholds, who is connected, access roles, API tokens, keys for the
chat API (see [Automation](#keys-for-the-chat-api)), and the setup
check.

## Watch

**Now.** Everything that is running, in one place: each chat request (model, speed, how full its context is), the
ComfyUI job (step, seconds a step, memory held and its peak, energy so far), tools, downloads, and what waits. Where
the same job or tool has run before, the page says when this one should end. *Finished lately* keeps the time, peak
memory and energy of each finished job and tool run (`GET /api/ledger`).

Looking costs the work nothing. Every figure comes from readings Hikma takes anyway every five seconds, or from
files the kernel keeps; nothing asks the GPU or a model. The whole dashboard uses about a twentieth of one processor
thread and no GPU.

*Why it is slow* appears when something holds the work back, and names it: memory is short (programs waited for
it), the chip is hot enough to slow itself down, a chat request and a ComfyUI job share the GPU, the power profile
is not *performance*, other programs keep the processor or the disk busy, or the steps of this job take longer than
in its past runs.

*Live preview* shows the picture as it forms, for jobs queued from Create. It is **off unless you turn it on**,
because it is the one thing here that costs the job something: ComfyUI makes a small picture after every step.
Jobs from tools or from ComfyUI's own page are never changed.

**Booking the GPU.** One person or session can book the GPU for a while (*Book the GPU* on the Now page, or
`hikma gpu claim 45 upscaling tests`). While it is booked, Hikma starts no tool, job, mode change, model load or
speed test for anybody else, scheduled actions and held jobs wait, and queued tools start when the booking ends.
Everybody sees who has it, until when and what for. The holder's own commands pass with the booking's id
(`--claim <id>`, or `HIKMA_CLAIM`); anybody may still say "anyway" (`--over`, or *Do it anyway* on the page), and
that is written to the activity log. A booking ends at its time, when its holder ends it, or when the computer
restarts. `hikma gpu wait` returns once the GPU is free, for scripts. Separately, a chat model that is in the
middle of an answer is not unloaded or swapped out without the same question.

**Health.** Checks that every service answers and that the machine is tuned well, with the fix for each problem. Below:
uptime, muting, alerts to other apps, and backups. **Service levels** says how well Hikma itself kept its word over the last
thirty days: it answers 99.5% of the time the computer is on, 95 of 100 answers come within 0.3 seconds, all downloads,
tools and held jobs go on after a restart, and no data file is lost. A level has no verdict before enough was measured.

**Stats, Processes, Hardware, Logs, Activity.** Usage and energy per day; programs, containers and open ports;
temperatures and disks; searchable logs; and who changed what.

## Sudden stops and power cuts

A black box saves a reading every 3 seconds. When the computer stops without shutting down, Hardware → *Sudden stops*
(or `hikma crashes`) shows each stop with its likely cause and the minutes before it.

Hikma can tell a power cut from a fault without extra hardware. After a power cut the router restarts as well, so the
network returns much later than after a normal start. Hikma measures that at every start and compares it with your
usual starts; it needs two normal starts before it can say.

After a sudden stop, Hikma puts things back (Hardware → *Power cuts*):

- **The chat model** that was loaded is loaded again. If nothing was loaded, the model that the chat server loads by
  itself is unloaded, so the memory is as you left it. On by default.
- **Jobs that were cut off** are listed in a banner with *Run again* (same settings and seed) and *Dismiss*; on the
  command line `hikma cut-off`, `hikma cut-off run`, `hikma cut-off dismiss`. Turn on *Start cut-off jobs again without
  asking* to have them start by themselves after a power cut. A job never starts by itself twice, so one that makes
  the computer stop cannot loop.
- **One alert** on your phone says what happened and what was restored.

Nothing is restored when the computer has been running for more than 15 minutes before Hikma starts.

### When the power goes

Hardware → *Power cuts* shows the cuts of the last 30 days: how many, how long the power usually stayed off, at which
hours of the day they fell, and on which days. `hikma crashes` prints the same in one line. When three or more cuts fell
around the present hour, Create (for videos) and the download dialog say so before you start long work. With a UPS
connected the warning is not shown.

### Battery backup (UPS)

With a UPS connected by USB and [NUT](https://networkupstools.org/) or apcupsd set up (see [Setup](setup.md)), Hikma
shows the charge and the time left, alerts you when the power goes out and when it returns, and shuts the computer down
cleanly when the UPS reports a low battery or fewer minutes are left than you chose (3 by default; *Never* turns it
off). Put the router on the UPS too, or you will not get the alert.

## Language

Customize (the sliders button) → *Language*: English, العربية, کوردی (Sorani), اردو, Français, Türkçe, or Automatic,
which follows the browser. Arabic, Kurdish and Urdu turn the whole layout right-to-left. No translation has been read through as a
whole by a native reader yet ([how to help](translations.md)). To correct one, open Customize → *Review this translation*: every
phrase is listed next to its translation, a correction is used at once in your browser, and *Save to a file* gives
you a file to attach to an issue so it reaches everyone. Names, prompts, chat messages and log lines stay as they are. Some server messages,
such as older Activity entries, stay in English. The choice is kept per browser.

## Alerts

- **Phone:** the *Phone alerts* panel on the Overview walks you through the ntfy app.
- **Other apps:** Health → *Send alerts to other apps*. Create an incoming webhook in Discord or Slack and paste its
  address. For Home Assistant use the JSON format with a webhook trigger: `http://homeassistant.local:8123/api/webhook/<id>`.
- **Mute** all alerts during maintenance, or one kind from its banner.

An alert is sent only when a problem has lasted 30 seconds, and at most every 30 minutes for the same problem.
[Running Hikma](operations.md) says what each one means and what to do.

## Automation

Create a token under System → Access, then:

```bash
curl -H "Authorization: Bearer hk_..." https://<machine>.<tailnet>.ts.net:8090/api/status
curl -H "Authorization: Bearer hk_..." -d '{"mode": "video"}' https://<machine>.<tailnet>.ts.net:8090/api/mode
```

Prometheus:

```yaml
scrape_configs:
  - job_name: hikma
    scheme: https
    authorization: { credentials: hk_... }      # a viewer token is enough
    static_configs: [{ targets: ["<machine>.<tailnet>.ts.net:8090"] }]
```

The full list of routes is in [api.md](api.md). On the machine itself, `hikma help` lists the same actions as commands.

### Keys for the chat API

The chat server answers anybody who can reach its port. To give each person or app its own way in, make keys under
System → *Chat API keys* (`hikma chat-key new "phone app" --daily 200000`). A key opens one address, on the
dashboard's own port:

```bash
curl -H "Authorization: Bearer hkc_..." https://<machine>.<tailnet>.ts.net:8090/v1/chat/completions \
  -d '{"messages": [{"role": "user", "content": "Hello"}]}'
```

In an app, enter that address (ending in `/v1`) as the "base URL" and the key as the API key. What to know:

- A key is shown **once**, when it is made. Hikma keeps only its hash, so a lost key is replaced, not looked up.
- Each key has its own count of requests and tokens (System, and per range on Stats), may have a **daily limit**
  of tokens, and can be **switched off** and on again. The limit is looked at before a request starts, so the last
  request of a day can go past it; it counts again from midnight.
- A key reaches the chat paths only (`/v1/models`, `/v1/chat/completions`, `/v1/completions`, `/v1/embeddings`,
  `/v1/responses`, `/v1/messages`) and only a model that is **loaded**. It cannot load, unload or change a model,
  and it opens nothing else on the dashboard. With no model named, the loaded one answers.
- Keys do not close the chat server's own port. Programs on the machine itself still reach it directly, and so does
  everyone on your tailnet while the *chat* share is on (Overview → Sharing). Switch that share off when every
  device should need a key; the dashboard's share is the one the keys use.
- A web page on another site cannot use a key from the browser (no cross-origin headers are sent); apps and scripts can.

**AI assistants.** `hikma mcp` offers the dashboard to an assistant as tools (Model Context Protocol): status, what
is running, booking the GPU and waiting for it, models, tools, the activity log. See [mcp.md](mcp.md).
