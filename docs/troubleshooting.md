# Troubleshooting

Start with `hikma doctor` (is it set up?) and the Health page (does it work?). Both say what to do next.

| What you see | Why, and what to do |
|---|---|
| "forbidden" when opening the dashboard | You are not signed in to Tailscale as the machine's owner, or your login has no role. See *Giving someone else access* in [setup.md](setup.md). |
| "Tailscale is still starting" | Normal for a few seconds after a restart. If it stays, run `tailscale status`. |
| The page stays on "Connecting…" | The service is down: `systemctl --user status hikma`, then `journalctl --user -u hikma -n 50`. |
| Something went wrong and you want to know why | `journalctl --user -u hikma -p warning` shows only what went wrong. For one failed request, look up its `X-Request-Id` (browser tools, Network): `journalctl --user -u hikma \| grep request=<number>`. |
| You watch your servers with another program | Let it ask `http://127.0.0.1:8090/readyz`: 200 when Hikma is up and has looked at the machine, 503 until then. No login is needed, and it says nothing else. |
| Hikma does not start, and the log says "the settings file … cannot be read" | `config.toml` is not valid TOML; the message names the line. Often a quote or a bracket is missing. |
| "Setting … is not a setting that Hikma knows" in `hikma doctor` | A misspelt or outdated line in `config.toml`. Hikma left it out and works with the rest; the check names the nearest name that exists. |
| "the root helper is not installed yet" | Run `sudo bash root/install.sh` once, from the Hikma folder. |
| "the file must be in the staging folder" when a model or a chat template is installed | Hikma and the root helper name different staging folders. `hikma doctor` shows both and the line to change. The helper uses `~/.local/share/hikma/staging` unless root set `staging_dir` in `/etc/hikma/root.toml`. |
| The setup check still reports an old root helper after installing | The installer writes `/usr/local/sbin/hikma-root`. If `helper` under `[admin]` in your settings names another file, point it there and restart Hikma. `hikma doctor` shows the line to use. |
| Starting or stopping the chat server asks for a password or fails | The polkit rule is missing: step 2 of [setup.md](setup.md). |
| A model won't load: "not enough memory" | Unload the other model, free ComfyUI's memory, or lower the model's `ctx-size`. The *What fits in memory* table shows what helps. |
| A model you added is not listed | Press **Apply changes** on the Models page: the chat server reads its list only when it starts. |
| Gallery items have no prompt | ComfyUI was started with `--disable-metadata`, or the file came from elsewhere. |
| Gallery items have no preview | Install `ffmpeg`. |
| No phone alerts | Press *Send test* in the Phone alerts panel; keep Tailscale on; allow the ntfy app to run in the background; check that alerts aren't muted. |
| A webhook fails | Its last result is shown beside it. "HTTP 404" usually means the address was deleted in the other app. |
| "Stopped suddenly" under Recent starts | The computer went down without shutting down. *Sudden stops* on the Hardware page names the likely cause and shows the last readings; see [Sudden stops](#sudden-stops). |

## Sudden stops

AMD processors remember why they were last reset, and Linux 6.16 and newer logs it at the next start. Hikma combines
that with its own readings from the minutes before:

| Reset reason in the log | What it means |
|---|---|
| "software wrote 0x6 to reset control register" | a normal restart |
| mentions *thermal* | the processor switched itself off to protect itself from heat |
| *data fabric sync flood*, *uncorrected error* | a hardware error: test the memory, undo tuning, update the BIOS |
| *watchdog* | the machine hung and was restarted automatically |
| none | power was removed: a power cut, a loose plug, a failing power supply, or someone switched it off |

"None" is also what a normal power-off leaves, so it only says something about runs that did not shut down. If it froze
first and you switched it off yourself, look at the free memory in the last readings.

First ask whether the lights or the router went off too. If they did, it was a power cut and the machine is fine: put it
and the router on a battery backup (UPS). Hikma looks for the same sign by itself: after a power cut the router is
starting too, so the network returns much later than usual. Such a stop is titled "Power cut: the network was down too".
It needs two normal starts to compare with, and it cannot tell when the router is on a battery of its own.

Until there is a UPS, let Hikma put things back after a cut: see *Sudden stops and power cuts* in the
[user guide](user-guide.md).

If the server stays offline after a power cut, look at the saved Wi-Fi networks (`nmcli connection show`). While the
router is still starting, the server may try another saved network and get stuck on its password. Turn off automatic
connection for networks you don't use: `nmcli connection modify "<name>" connection.autoconnect no`.

If only this machine went off: plug the supply straight into another wall socket without a power strip, make sure both ends
of the cable are firmly in, and then try another supply of the same rating. If the supply is built in, ask the maker for a
repair and send them the report.

The BIOS may also know what switched the machine on. Before restarting again, run `sudo dmidecode -t 1 | grep Wake`:
"AC Power Restored" points to the wall or the cable, "Power Switch" to someone pressing the button.

Reporting a bug? Remove host names, logins and prompts from anything you paste.
