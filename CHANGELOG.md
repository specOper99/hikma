# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
