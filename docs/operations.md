# Running Hikma

What the owner of a server does now and then. `hikma doctor` tells whether everything is set up, the Health page whether
everything works.

## Where things are

| What | Where | In a backup? |
|---|---|---|
| Your settings | `~/.config/hikma/config.toml` | a copy to look things up in |
| Hikma's data | `~/.local/share/hikma` (`data_dir`) | the parts named below |
| What the root helper may touch | `/etc/hikma/root.toml` | no |
| The chat server's list of models | `/etc/llama/llama.ini` (`presets`) | a copy to look things up in |
| Models, pictures, ComfyUI | their own folders | no |

## Backup

```bash
hikma backup          # saves ~/.local/share/hikma/backups/hikma-<date>.json, and keeps the newest 14
```

or Health → *Backup*, where you can also download it. Schedule → *Weekly settings backup* does it by itself. **Copy one to another device now and then**: a backup on the disk that fails is no backup.

It holds the dashboard's settings, the schedule, alerts, webhooks, Create templates and model notes. API tokens and
chat keys are never in it. It does hold private addresses (webhooks, the alert topic), so keep it private.

To keep everything, statistics and the activity log too, copy the two folders while Hikma is stopped:

```bash
systemctl --user stop hikma
tar czf hikma-all.tar.gz -C ~ .config/hikma .local/share/hikma
systemctl --user start hikma
```

This one holds the hashes of tokens and keys as well.

## Restore

```bash
hikma restore <file>          # settings and schedule
hikma restore <file> --all    # also alerts, webhooks, templates and model notes
```

or Health → *Backup* → *Restore*. The files from before are kept beside the new ones as `*.before-restore`. `config.toml` and
`llama.ini` are not put back by themselves, because they belong to one machine: copy the lines you need out of the backup.

If Hikma finds a damaged file when it starts, it uses the version before it and says so in the activity log.

## Update

```bash
cd ~/hikma && git pull && systemctl --user restart hikma      # from a checkout
pipx upgrade hikma && systemctl --user restart hikma          # with pipx
```

The [changelog](../CHANGELOG.md) names what changed. When it mentions the root helper, also run `sudo bash root/install.sh`.
Downloads and tools go on after the restart. [What stays the same](compatibility.md) says what an update will not change.

## Go back to the version before

```bash
cd ~/hikma && git checkout v0.9.0 && systemctl --user restart hikma
pipx install --force git+https://github.com/specOper99/hikma@v0.9.0 && systemctl --user restart hikma
```

Your data stays. Every change to Hikma is tested on this way: up from each release since 0.6 to the new version and back,
and all data is read each time (`scripts/upgrade-test.py`). What only the newer version knows is kept but not shown.

## Move to another computer

1. [Set up](setup.md) the services on the new one, and install Hikma without starting it.
2. Copy the two folders over with the `tar` lines above, and unpack them with `tar xzf hikma-all.tar.gz -C ~`.
3. Look through `config.toml`: paths, unit names and the Tailscale shares may differ.
4. Copy your lines in `/etc/hikma/root.toml` if you have that file, then `sudo bash root/install.sh`.
5. `systemctl --user restart hikma`, then `hikma doctor`.

Tokens and chat keys go on working. The address of the dashboard changes, so bookmarks, apps and the phone alerts need
the new one.

## What each alert means

An alert is sent when a problem has lasted 30 seconds, and again after 30 minutes if it is still there. The word is its key,
for `POST /api/mute`. The limits are on the System page under *Alert rules*.

| Key | What it says | What to do |
|---|---|---|
| `gpu-mem` | GPU memory is more than 90% full | Do not load more. Unload the chat model or free ComfyUI's memory (`hikma free-comfy`). |
| `ram-low` | Less than 8 GiB of memory is free | The same, and soon: a machine that runs out of memory freezes. |
| `job-and-chat` | A ComfyUI job runs beside a loaded chat model, and memory is over 75% full | Nothing if the job is nearly done. Otherwise unload the chat model. |
| `failed-<service>` | A service stopped with an error | `hikma logs <service>`, then `hikma restart <service>`. |
| `stuck-<service>` | It runs but has not answered for three minutes | ComfyUI can be silent for some minutes inside a long step: look at the Now page first. Otherwise restart it. |
| `gpu-hot`, `cpu-hot` | 90 °C, 95 °C | Clear the air inlets, choose the balanced power profile (`hikma power balanced`). |
| `disk` | The disk is more than 90% full | System → *Free up space*, then Models → *Files on disk* → *unused*. |
| `ups-battery` | The power is out, and the UPS carries the machine | Nothing: Hikma shuts the computer down in time. |

These come once, when it happens:

| What it says | What it means |
|---|---|
| "The computer stopped without shutting down at …" | What most likely happened, and what was put back: Hardware → *Sudden stops*. |
| "The power is back" | The UPS charges again. |
| "A job held until … was not started" | The computer was off too long after that time. Send the job again from Create. |
| "Scheduled action failed" | The reason stands beside it. *Skipped* is no fault: something was running. |
| "… failed", with the name of a tool | Tools → its run → *Log*. |
| "Somebody sent 10 wrong tokens within a minute" | A script with an old token, or somebody guessing. The sender is made to wait. The activity log names them. |

No alerts arrive at all? Overview → *Phone alerts* → *Send test*, and see that they are not muted. Alerts come from the machine itself, so it
cannot tell you that it is off. For that, let another device ask `/readyz` ([Troubleshooting](troubleshooting.md)).
