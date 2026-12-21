# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Black box: a reading is saved to disk every 3 seconds, so the moments before a sudden stop are never lost.
- Sudden stops, on the Hardware page and as `hikma crashes`: the likely cause of each one, from the reset reason the
  AMD kernel logs, the last readings and the last log lines, and what several stops have in common.

### Changed
- Text contrast meets WCAG AA (4.5:1) in every look, light and dark.
- The phone alert after a sudden stop names the likely cause.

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
