# Setting up a server from scratch

This guide takes a Strix Halo machine with Ubuntu to a working Hikma. Already running some of these services?
Skip to [step 5](#5-hikma) and point the config file at what you have. At any time, this shows what is still
missing and how to fix it:

```bash
hikma doctor
```

## 1. Memory

Give the GPU access to most of the memory. The values and the reasons are in [strix-halo.md](strix-halo.md):

- in the BIOS, set the graphics memory (UMA) to the minimum, 512 MB;
- add `ttm.pages_limit=31457280` (120 GiB, for a 128 GB machine) to `GRUB_CMDLINE_LINUX_DEFAULT` in
  `/etc/default/grub`, run `sudo update-grub`, and restart.

Install a memory guard such as `earlyoom` or `nohang` as well: a machine whose memory is filled by models freezes.

## 2. Chat: llama.cpp

Hikma drives `llama-server` in **router mode**: one server, many models, one loaded at a time.

```bash
sudo useradd --system --home /var/lib/llama --create-home --groups render,video llama
sudo mkdir -p /opt/llama.cpp /etc/llama /var/lib/llama/models
```

1. Unpack a [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases) (the Vulkan build is a good
   start) into `/opt/llama.cpp/<version>` and link it: `sudo ln -sfn /opt/llama.cpp/<version> /opt/llama.cpp/current`.
2. Create `/etc/llama/llama.ini`:

   ```ini
   version = 1

   ; defaults for every model
   [*]
   sleep-idle-seconds = 1800
   n-gpu-layers = all
   flash-attn = on
   parallel = 1

   ; one section per model; the name is the short handle
   [mymodel]
   model = /var/lib/llama/models/mymodel/My-Model-Q4_K_M.gguf
   ctx-size = 65536
   ```

   You can also leave out the model section and add models later from Hikma's Models page.
3. Install the service, using [the example unit](../packaging/systemd/llama.service):

   ```bash
   sudo cp packaging/systemd/llama.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now llama
   ```

4. Let your user start and stop it without a password: put your user name into
   [the polkit rule](../packaging/polkit/50-hikma.rules) and copy it to `/etc/polkit-1/rules.d/`.

## 3. Images and video: ComfyUI (optional)

Install [ComfyUI](https://github.com/comfyanonymous/ComfyUI) in `~/AI/ComfyUI` with a virtual environment in
`.venv`, then run it as a user service with [the example unit](../packaging/systemd/comfyui.service):

```bash
cp packaging/systemd/comfyui.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now comfyui
```

The unit saves results in `~/Pictures/AI`, where the Gallery and Create pages look for them.

## 4. Open WebUI and phone alerts (optional)

Both run in Docker and listen only on this machine:

```bash
docker run -d --name open-webui --restart unless-stopped -p 127.0.0.1:3000:8080 \
  -v open-webui:/app/backend/data ghcr.io/open-webui/open-webui:main
```

For alerts, copy [the example settings](../packaging/ntfy/server.yml) to `~/AI/ntfy/server.yml`, fill in your
machine's Tailscale name, and start ntfy:

```bash
docker run -d --name ntfy --restart unless-stopped -p 127.0.0.1:2586:80 \
  -v ntfy-cache:/var/cache/ntfy -v ~/AI/ntfy/server.yml:/etc/ntfy/server.yml:ro binwiederhier/ntfy serve
```

Not using one of these? Set `enabled = false` for it in the config and Hikma leaves it out everywhere.

## 5. Hikma

```bash
git clone https://github.com/specOper99/hikma.git ~/hikma && cd ~/hikma
scripts/install.sh              # the command, a starter config, and the dashboard service
hikma doctor                    # what is ready, what is missing
sudo bash root/install.sh       # optional: model installs, updates, restarts
```

Edit `~/.config/hikma/config.toml` if your paths, ports or service names differ, then
`systemctl --user restart hikma`. Every key is explained in [the example config](../hikma.example.toml).

### Battery backup (optional)

A UPS with a USB cable lets Hikma shut the computer down cleanly in a power cut. Hikma reads it through
[NUT](https://networkupstools.org/) (`upsc`) or apcupsd (`apcaccess`), whichever is installed. For NUT:

```bash
sudo apt install nut
sudo nut-scanner -U             # prints the [name] and driver lines for your UPS
```

Put those lines in `/etc/nut/ups.conf`, set `MODE=standalone` in `/etc/nut/nut.conf`, restart the NUT services
(`sudo systemctl restart nut-driver.target nut-server`) and check that `upsc -l` lists the UPS. `hikma doctor` then
shows its charge. The shutdown goes through the root helper (`sudo bash root/install.sh`). Choose how many minutes of
battery to keep under Hardware → *Power cuts*.

This part has unit tests but has not been tried on a real UPS yet. Test it once: pull the plug and watch the dashboard.

### Your own services

Anything else you run on the machine can sit on the dashboard next to the built-in services. Add it to the settings
file and restart Hikma:

```toml
[services]
extra = [
  { name = "tts", label = "Text to speech", detail = "reads answers aloud", kind = "user", unit = "my-tts.service", health = "http://127.0.0.1:1237/health" },
  { name = "notes", label = "Notes app", kind = "docker", container = "notes" },
]
```

`kind` is `user` (a systemd user unit: the easiest, and Hikma can start and stop it without any extra permission),
`system` (needs the polkit rule in `packaging/polkit/`) or `docker`. `health` is optional: an address that answers when
the service is well. Each service gets a status, start and stop, logs, a health check and a place in the schedule; a
user service or container that uses the GPU also gets its own line in the GPU memory breakdown (the first three).
`hikma doctor` says so when an entry cannot be used.

## 6. Your other devices

Install [Tailscale](https://tailscale.com/download) on the server and on your phone or laptop, then:

```bash
hikma share dashboard on
```

Open the address it prints. On a phone, use the browser's "Add to Home screen" to install Hikma as an app.

## Giving someone else access

Share the machine with them in the Tailscale admin console, then add their login to the config and restart Hikma:

```toml
[access]
users = { "friend@example.com" = "viewer", "partner@example.com" = "operator" }
```

| Role | Can do |
|---|---|
| viewer | look at everything except logs, backups and secrets |
| operator | also switch modes, load models, start and stop services, run jobs, chat, mute alerts |
| admin | everything, including downloads, deletions, updates, restarts, settings and tokens |
