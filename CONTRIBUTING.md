# Contributing to Hikma

Thank you for helping. Bug reports, measurements from your own Strix Halo machine, documentation fixes and
code are all welcome.

## Before you start

- For anything bigger than a small fix, open an issue first so we can agree on the approach.
- Read [docs/architecture.md](docs/architecture.md): it explains where things live and the few rules we keep.

## Set up

```bash
git clone <your fork> && cd hikma
python3 -m pytest                      # needs only pytest
ruff check src tests scripts && ruff format --check src tests scripts
node scripts/check-imports.mjs && node scripts/check-css.mjs
HIKMA_CONFIG=hikma.example.toml bin/hikma serve   # run from the checkout
```

No other dependencies: please keep it that way. The backend uses only the Python standard library and the
front end has no build step. If something truly needs a library, raise it in an issue first.

## Guidelines

- **Small, focused pull requests** with a clear description of what changes for the user.
- **Tests** for logic you add or change. Parsers of /proc, /sys, logs and workflows take text, so test them
  with fixtures; see `tests/`. Never put real prompts, host names, tokens or personal data in fixtures.
- **Security-sensitive code** (`server.py`, `root/hikma-root`, anything that runs commands or touches files)
  needs a test for the refusal cases too.
- **Words on screen** are for people who are not system administrators: say what happens, in plain language,
  and what to do about a problem.
- **New actions and routes** go in `API_HELP`, then run `python3 scripts/make-api-docs.py`. Tests fail if the API
  reference or the example config is out of date.
- Update `CHANGELOG.md` under "Unreleased".

## Commit messages

Short imperative summary line ("Add uptime strips to the Health page"), then a blank line and the why.

## Code of conduct

Everyone taking part follows our [Code of Conduct](CODE_OF_CONDUCT.md).
