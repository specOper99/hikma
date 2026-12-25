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
icon = "mic"                           # optional: film, mic, image, box, file-text, music, bot, sparkles, workflow…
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
| `number` | a number between `min` and `max` (whole numbers when both are whole) | the number |
| `choice` | one of `options` | the chosen word |
| `check` | a switch | its `flag`, when on |
| `file` | a file sent from the device, or one picked from the Gallery (`accept`: the allowed endings) | the file's full path |

Every field takes `label`, `required`, `default` (not for files) and `hint`. A field with `flag = "--name"` is passed
as the single argument `--name=value`; a field without a flag is passed as a plain argument after the others, in
the order of the list. Values are never joined into a command line, so nothing a person types can run as a command
or be read as another option, and a plain argument may not start with a hyphen. A `file` field accepts only files
that were sent for a tool or that are inside the outputs folder (the Gallery): no other path on the disk.

Files sent from a device are kept in Hikma's data folder under `tools/uploads` for two weeks.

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

## Carrying on after a power cut

A tool that can continue from saved work prints `@job <folder>` early on and lists how it is started again:
`resume = ["--job", "{job}"]`. Hikma then starts `command` followed by those arguments, with `{job}` replaced by
the folder, when

- you press *Carry on* on a run that was cut off, failed or was stopped, or
- the machine comes back after a sudden stop while the tool was running (unless `auto_resume = false`). It waits
  a minute and a half for the other services first, and gives up after three such attempts for one run.

How the program resumes is up to it. A simple way: write each finished step's result into the job folder, and skip
the steps whose result is already there.

## How a tool runs

Where the user's systemd manager is available (the usual case), each run is its own transient unit named
`hikma-tool-<id>.service`: it outlives a restart of the dashboard, and `journalctl --user -u hikma-tool-<id>` or
`systemctl --user status hikma-tool-<id>` work on it. Elsewhere it is a plain child process, which ends when the
dashboard stops (and is carried on afterwards if it can).

The program runs as your user, in your home folder, with the dashboard's `PATH` and the variable `HIKMA_TOOL_RUN`
set to the run's id.

## API

`GET /api/tools` lists the tools with their forms and the runs with progress and results; `POST /api/tool-run`,
`/api/tool-cancel`, `/api/tool-resume`, `/api/tool-forget` and `/api/tool-upload` act on them, and
`GET /api/tool-log?id=` returns what a run printed. See [api.md](api.md).
