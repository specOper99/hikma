# User guide

What each page is for, and how to do the common things. Press `?` in the dashboard for keyboard shortcuts, or
`/` to search every action. On a phone, the bottom bar holds the pages you use most; the rest are under **More**.

## Use

**Overview.** The state of the machine at a glance. The four *modes* are one-step setups:

| Mode | What happens |
|---|---|
| Chat | starts chat, speech and Open WebUI, loads your default model, frees ComfyUI's memory |
| Video | starts ComfyUI and unloads the chat model, so images and video get the memory |
| All on / All off | starts or stops every AI service |

"Now running" shows chat on the left and images and video on the right, with progress, a Stop button and the queue.
The sliders icon in the header changes the look, the spacing, the charts and which panels you see.

**Chat.** Talk to the loaded model. *Think first* lets a reasoning model think before it answers. Conversations stay
in your browser. **Speed tests** give every model the same task, so results compare across models and days.

**Create.** Make images and videos from *templates*. A template is a ComfyUI workflow, taken from something you
already made: open a result in the Gallery and choose **Make more like this**. Then change the prompt, size, steps or
start image and press **Make it**. Leave the seed empty for a new variation each time.

**Gallery.** Everything ComfyUI saved, with its prompt, model and seed. Deleted files go to the server's Trash.

**Chat.** *Saved chats* lists your conversations; they are kept in this browser only. With a model that can see,
add a picture with the picture button, by pasting it or by dropping it on the message box. *Ask another model* under
an answer asks a second model the same question and shows both answers side by side; the chat server holds one model
at a time, so the other model is loaded in place of the current one, which takes up to a minute.

**Memory check for Create.** GPU memory is ordinary system memory on these machines, so a job that needs more than
is free can freeze the computer. While a ComfyUI job runs, Hikma notes the most memory ComfyUI held, and keeps that
peak for the workflow. Before you queue another job of that workflow, Create compares the peak with what is free now.
If it will not fit, it says by how much, offers Video mode (which unloads the chat model), and asks before queuing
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

## Manage

**Models.**
- *Get models*: search Hugging Face, open a repository, tick a file and press Download. The badge says whether it fits
  this machine. Downloads continue after a dropped connection or a restart, and are checked before they are installed.
- *What fits in memory*: what each model needs at each context length. Move the slider to keep memory free for video.
- *Files on disk*: which model uses each file; the *Unused* filter finds what can go.
- *Which model for what*: write a line about each model (what it is good for); Hikma adds when it was last used, its
  requests in the last 30 days and its speed. Below it, *Could be tidied away* lists models unused for a month, files
  that no model uses and leftover downloads.
- *Settings* (the sliders button on a model, or `hikma model-set`): its context length; a **thinking limit** for a
  model that spends its whole answer thinking; a **LoRA**, a small add-on file from the chat model folder that changes
  how the model answers; and **your own chat template**, for a model whose built-in template the chat server refuses.
  Changes apply when the chat server restarts.
- After adding or removing a model, press **Apply changes** to restart the chat server.

**Schedule.** Switch modes at night, check for updates, back up settings. By default an action is skipped while a job
or chat is running.

**System.** Updates, restart, clean-up, alert thresholds, who is connected, access roles and API tokens, and the setup
check.

## Watch

**Health.** Checks that every service answers and that the machine is tuned well, with the fix for each problem. Below:
uptime, muting, alerts to other apps, and backups.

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
which follows the browser. Arabic, Kurdish and Urdu turn the whole layout right-to-left. The translations other than
Arabic were not checked by native speakers yet. To correct one, open Customize → *Review this translation*: every
phrase is listed next to its translation, a correction is used at once in your browser, and *Save to a file* gives
you a file to attach to an issue so it reaches everyone. Names, prompts, chat messages and log lines stay as they are. Some server messages,
such as older Activity entries, stay in English. The choice is kept per browser.

## Alerts

- **Phone:** the *Phone alerts* panel on the Overview walks you through the ntfy app.
- **Other apps:** Health → *Send alerts to other apps*. Create an incoming webhook in Discord or Slack and paste its
  address. For Home Assistant use the JSON format with a webhook trigger: `http://homeassistant.local:8123/api/webhook/<id>`.
- **Mute** all alerts during maintenance, or one kind from its banner.

An alert is sent only when a problem has lasted 30 seconds, and at most every 30 minutes for the same problem.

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
