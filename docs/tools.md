# Your own tools

The **Tools** page starts programs of your own from any device: a script that chains several models, a converter,
a backup. You list a program in the settings file with the fields of its form. Hikma then

- builds its arguments from the form and runs it, never through a shell;
- runs it outside the dashboard's own service, so it keeps going when the dashboard restarts;
- shows how far it is, keeps what it printed, and links the files it made;
- tells your phone when it ends or fails (one alert for the tool, not one for each job it queued);
- carries it on by itself after a power cut, if the tool can pick up where it stopped.

The page appears once at least one tool is listed. Everyone with the `operator` role can start, stop and carry on
tools; only the owner of the settings file decides which programs exist.

## Listing a tool

Add one `[[tools.list]]` table per tool to `~/.config/hikma/config.toml`, then restart the dashboard
(`systemctl --user restart hikma`):

```toml
[tools]
upload_max_gib = 4     # the largest file that can be sent to a tool from the browser
auto_resume = true     # after a power cut, carry on the tools that can

[[tools.list]]
name = "minutes"                       # lowercase letters, digits and hyphens
label = "Recording to minutes"
detail = "A transcript with who spoke when, then a summary and a to-do list."
icon = "mic"                           # optional: film, mic, image, box, file-text, bot, sparkles, workflow…
command = ["~/bin/make-minutes"]       # the program and its fixed arguments, as a list
resume = ["--job", "{job}"]            # optional: how to carry on a run that was cut off (see below)
gpu = true                             # optional: it uses the GPU, so only one such tool runs at a time
fields = [
  { name = "file", label = "Recording", kind = "file", required = true, accept = [".mp3", ".m4a", ".wav", ".mp4"] },
  { name = "language", label = "Language of the minutes", kind = "choice", flag = "--language", options = ["english", "arabic"] },
  { name = "speakers", label = "Speakers at most", kind = "number", flag = "--speakers", min = 1, max = 8, default = 4 },
  { name = "title", label = "Title", kind = "text", flag = "--title" },
  { name = "short", label = "Summary only", kind = "check", flag = "--short" },
]
```

A tool that is written wrongly is left out, and the Tools page says what is wrong with it.

### Fields

| kind | The form shows | Reaches the program as |
|---|---|---|
| `text` | a line of text (`long = true`: a box of several lines; `max`: the most characters) | the text |
| `number` | a number between `min` and `max` (whole numbers when both are whole; `step`: how far one step goes) | the number |
| `choice` | one of `options`, or of a list on the machine (`from`) | the chosen word |
| `tags` | several of `options` or of a list (`most`: how many, 8 unless you say) | the chosen words, joined by a comma and a space |
| `check` | a switch | its `flag`, when on |
| `file` | a file sent from the device, or one picked from the Gallery (`accept`: the allowed endings) | the file's full path |

Every field takes `label`, `required`, `default` (not for files) and `hint`. A field with `flag = "--name"` is passed
as the single argument `--name=value`; a field without a flag is passed as a plain argument after the others, in
the order of the list. Values are never joined into a command line, so nothing a person types can run as a command
or be read as another option, and a plain argument may not start with a hyphen. A `file` field accepts only files
that were sent for a tool or that are inside the outputs folder (the Gallery): no other path on the disk.

Files sent from a device are kept in Hikma's data folder under `tools/uploads` for two weeks.

### A form that asks for little typing

The form picks the control from what the field says, so that a person chooses more than they type:

- A `choice` of up to five short words is a row of buttons; a longer one is a list that drops down.
- `other = true` on a `choice` or `tags` field adds a place for a word of one's own (one short line; for `tags`,
  without a comma). Without it, only the listed words are accepted.
- A `number` with few steps between `min` and `max` (40 or fewer) gets a less and a more button; with more steps
  it gets a slider beside the box. Give `step` to a number that is not whole, such as `step = 0.05`.
- `icon = "mic"` puts an icon before the label, and `section = "Voice"` a heading above the field and those after it.
- `advanced = true` moves a field under *More options*, which is closed until someone opens it. Keep the two or
  three fields most runs need outside it.

**One of several.** Fields that stand for one another, such as a saved voice, a described voice and a recording to
copy, share a group name in `alt`. The form shows a switch with one word for each (`alt_as`, or the label) and
*Automatic*, and only the chosen field. At most one of a group can be filled in; such a field is never `required`,
has no `default` and is not a `check`.

```toml
fields = [
  { name = "speaker", label = "A saved voice", kind = "choice", flag = "--speaker", from = "voices", alt = "Voice", alt_as = "Saved" },
  { name = "voice", label = "Describe the voice", kind = "text", flag = "--voice", alt = "Voice", alt_as = "Describe" },
  { name = "like", label = "A recording of the voice", kind = "file", flag = "--like", alt = "Voice", alt_as = "Copy a recording" },
]
```

**Choices that live on the machine.** A field can take its choices from a list in place of `options`: the saved
voices, the projects in a folder. Name each list once, then point fields at it with `from = "<name>"`:

```toml
[tools.lists.voices]
folder = "~/voices"                    # each folder inside it is a choice
sound = "sample.wav"                   # optional: <folder>/<choice>/sample.wav can be listened to on the form
command = ["~/bin/my-voices"]          # optional: a program that prints one choice a line, and what it is
```

With `folder`, its sub-folders are the choices. With `command` alone, the program names them: the first word of
each line it prints is a choice and the rest of the line says what it is (shown under the name). With both, the
folders are the choices and the program only says what each one is. The list is read again every few seconds,
so a voice saved a minute ago is there without a restart. Up to twelve such choices with a note or a sound are
shown as cards, each with a *Listen* button; more are a list that drops down. A choice is one word without
spaces or slashes; the sound is served only for a choice the list gives, and only the named file.

## What the program can tell the dashboard

Everything the program prints is its log (the page's *Log* button). Lines that start with `@` are for the dashboard:

```
@progress 40 Clip 2 of 5        how far it is (0 to 100) and what it is doing
@result /path/to/film.mp4       a file it made; shown as a link when it is inside the outputs folder
@job /path/to/its/work          the folder where it keeps its work (see below)
```

Print them as the work goes on and flush the output (in Python: `print(..., flush=True)`; Hikma also sets
`PYTHONUNBUFFERED=1`). The program ends with exit code 0 when all went well; with any other code the run is shown
as failed, with the last line it printed as the reason.

When someone presses *Stop*, the program gets the TERM signal and twenty seconds to stop work it started elsewhere
(a queued ComfyUI job, for example) before it is ended.

## Asking before going on

A tool can stop in the middle and ask a person: "are these pictures right before I spend an hour on the clips?".
It prints one line, `@ask` followed by JSON, and waits for a file:

```
@ask {"id": "stills-1", "title": "Are these pictures right?", "text": "Each clip takes six minutes.",
      "items": [{"id": "1", "label": "Scene 1", "file": "/…/scene-1.png", "text": "a kite over a hill", "edit": true}],
      "choices": [{"id": "go", "label": "Make the clips"},
                  {"id": "redo", "label": "Make the marked pictures again", "marks": true}],
      "wait": 3600, "otherwise": "it goes on with these pictures"}
```

(All on one line.) The run then shows the question on the Tools page, with each item's picture when its `file` is
inside the outputs folder, and the phone gets an alert (*Questions from tools*, on by default). What the fields mean:

| field | |
|---|---|
| `id` | names this question: letters, digits, `.`, `_`, `-`. Use a new id for every new question (`stills-2` for the second round) |
| `title`, `text` | what is asked, and a line or two of explanation |
| `choices` | one to four buttons, each `{id, label}`. With `"marks": true` the choice works on marked items, so it needs at least one |
| `items` | optional, up to 40: `{id, label, file, text, edit}`. `edit: true` lets the person change the item's text when they mark it |
| `wait`, `otherwise` | optional: how many seconds the tool will wait, and in words what it does then. The page shows both; the waiting itself is the tool's job |

The answer arrives as `$HIKMA_TOOL_ANSWERS/<id>.json`:

```json
{"ask": "stills-1", "choice": "redo", "marks": {"1": {"text": "a red kite over a hill"}}, "by": "dashboard (phone)", "t": 1798290000}
```

`marks` holds the marked items, each with `text` only when it was changed. So the program waits until that file
exists (look once a second), reads it, prints `@answered stills-1` and goes on. If it gives up waiting it prints
`@answered stills-1` too, which takes the question off the page. A minimal version in Python:

```python
import json, os, pathlib, time

def ask(question: dict) -> dict | None:
    box = os.environ.get("HIKMA_TOOL_ANSWERS")
    if not box:                                   # started by hand, not from the dashboard: nobody to ask
        return None
    print("@ask " + json.dumps(question), flush=True)
    file, end = pathlib.Path(box) / f"{question['id']}.json", time.time() + question.get("wait", 3600)
    while not file.exists() and time.time() < end:
        time.sleep(1)
    print("@answered", question["id"], flush=True)
    return json.loads(file.read_text()) if file.exists() else None
```

A run that waits still counts as running: a tool that uses the GPU keeps other GPU tools out while it waits, so give
`wait` a sensible length. The answer is kept with the run. If the machine stops while a question is open and the run
is carried on, the program asks the same question again (same `id`): an answer that was given before the stop is
still there and is read at once, and the page does not ask twice. Only what the question allows can come back: one
of its choices, marks for its own items, and text for items marked `edit`. Nothing a person types becomes part of a
command.

## Carrying on after a power cut

A tool that can continue from saved work prints `@job <folder>` early on and lists how it is started again:
`resume = ["--job", "{job}"]`. Hikma then starts `command` followed by those arguments, with `{job}` replaced by
the folder, when

- you press *Carry on* on a run that was cut off, failed or was stopped, or
- the machine comes back after a sudden stop while the tool was running (unless `auto_resume = false`). It waits
  a minute and a half for the other services first, and gives up after three such attempts for one run.

How the program resumes is up to it. A simple way: write each finished step's result into the job folder, and skip
the steps whose result is already there.

## The queue, and one tool after another

*Add to queue* (or `"queue": true` in `POST /api/tool-run`) keeps a run until it can start: its tool is not
running, no other tool that uses the GPU is, ComfyUI has no job, and nobody else has booked the GPU. `"at": "23:30"`
also waits for that time of day. Runs start in the order they were added, up to 20 can wait, and the queue is kept
over a restart or a power cut. A waiting run is removed with *Take off the queue*.

*Then…* (or `"then": [{"tool": …, "values": {…}, "into": "<file field>"}]`, up to five) puts tools behind the first.
Each starts when the one before it has finished, with that tool's first result of a fitting kind as its file. If a
step fails or is stopped, the steps behind it are not started. Every step is checked when the chain is made, so a
missing field is reported at once and not hours later.

## Adding tools on the page

By default tools come from the settings file only. To add and change them on the Tools page, name the folders that
hold your programs:

```toml
[tools]
editor_dirs = ["~/bin"]
```

After a restart, administrators see *Add a tool*. The form offers the programs in those folders and no others, and
a tool made this way is refused if its program is anywhere else. That is the whole of the safety here, so name only
folders whose programs you are content to see started from the dashboard: a tool is a command that runs on this
machine as you, with what people type into its form. Tools made on the page are kept in the data folder
(`tools/made.json`); those from the settings file cannot be changed on the page.

## Your tools in other languages

Hikma never translates the names you give your tools. If people use the dashboard in another language, say yourself
what a tool, its fields, hints and choices are called there:

```toml
[tools.words.ar]
"Idea to film" = "من فكرة إلى فيلم"
"Scenes" = "المشاهد"
```

The left side is the text exactly as the tool says it. What is left out stays as it is, and the program always gets the
original choice. The languages are `ar`, `ckb`, `fr`, `tr` and `ur`.

## How a tool runs

Where the user's systemd manager is available (the usual case), each run is its own transient unit named
`hikma-tool-<id>.service`: it outlives a restart of the dashboard, and `journalctl --user -u hikma-tool-<id>` or
`systemctl --user status hikma-tool-<id>` work on it. Elsewhere it is a plain child process, which ends when the
dashboard stops (and is carried on afterwards if it can).

The program runs as your user, in your home folder, with the dashboard's `PATH` and the variable `HIKMA_TOOL_RUN`
set to the run's id. A tool that uses the GPU is not started while somebody else has booked it. When the holder of
the booking starts it (or somebody starts it "anyway"), the booking's id is in `HIKMA_CLAIM` (or `HIKMA_OVER`): a
program that itself asks the dashboard for something, such as unloading the chat model, sends it as `"claim"`.

## API

`GET /api/tools` lists the tools with their forms and the runs with progress and results; `POST /api/tool-run`,
`/api/tool-cancel`, `/api/tool-resume`, `/api/tool-forget`, `/api/tool-answer` and `/api/tool-upload` act on them, and
`GET /api/tool-log?id=` returns what a run printed, and `GET /api/tool-sound?list=&value=` the sound of one choice of a list. Administrators also have `GET /api/tool-editor`,
`POST /api/tool-save` and `/api/tool-delete`. See [api.md](api.md).
