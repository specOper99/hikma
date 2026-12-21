# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
