# Troubleshooting

Start with `hikma doctor` (is it set up?) and the Health page (does it work?). Both say what to do next.

| What you see | Why, and what to do |
|---|---|
| "forbidden" when opening the dashboard | You are not signed in to Tailscale as the machine's owner, or your login has no role. See *Giving someone else access* in [setup.md](setup.md). |
| "Tailscale is still starting" | Normal for a few seconds after a restart. If it stays, run `tailscale status`. |
| The page stays on "Connecting…" | The service is down: `systemctl --user status hikma`, then `journalctl --user -u hikma -n 50`. |
| "the root helper is not installed yet" | Run `sudo bash root/install.sh` once, from the Hikma folder. |
| Starting or stopping the chat server asks for a password or fails | The polkit rule is missing: step 2 of [setup.md](setup.md). |
| A model won't load: "not enough memory" | Unload the other model, free ComfyUI's memory, or lower the model's `ctx-size`. The *What fits in memory* table shows what helps. |
| A model you added is not listed | Press **Apply changes** on the Models page: the chat server reads its list only when it starts. |
| Gallery items have no prompt | ComfyUI was started with `--disable-metadata`, or the file came from elsewhere. |
| Gallery items have no preview | Install `ffmpeg`. |
| No phone alerts | Press *Send test* in the Phone alerts panel; keep Tailscale on; allow the ntfy app to run in the background; check that alerts aren't muted. |
| A webhook fails | Its last result is shown beside it. "HTTP 404" usually means the address was deleted in the other app. |
| "Stopped suddenly" under Recent starts | The computer went down without shutting down: a crash, a freeze or a power cut. Look at Logs → *previous run*, and at GPU hangs in [strix-halo.md](strix-halo.md). |

Reporting a bug? Remove host names, logins and prompts from anything you paste.
