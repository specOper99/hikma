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
for c in imports js css i18n size contrast model3d; do node scripts/check-$c.mjs || break; done
python3 scripts/check-types.py         # needs pyright; no type error is allowed
node --test tests/js/*.test.mjs        # the front end's logic, without a browser
scripts/coverage.sh                    # the tests in four processes, and how much they reach (Python 3.14)
scripts/browser-test.sh                # opens every page in Chrome or Chromium, against the demo
python3 scripts/mutation.py access     # only after changing access, chatkeys or tools: do the tests notice mistakes? (bubblewrap)
python3 scripts/promises.py --check    # is a command, an option or a setting gone that 1.x promises?
python3 scripts/upgrade-test.py        # data of each release since 0.6: up to this version, and back (needs the tags)
bin/hikma demo                         # the dashboard on made-up data: http://127.0.0.1:8099
HIKMA_CONFIG=hikma.example.toml bin/hikma serve   # run from the checkout
```

CI also installs Hikma on a fresh machine both ways the README gives (pipx, and a checkout), starts it with the
starter settings and asks every page's data: `scripts/install-test.sh`. It refuses to run where Hikma is already
set up; its first lines say how to try it at home in an empty home folder.

You do not need the hardware to work on the interface: the demo has every page, and its buttons work on an invented
machine. When you add a page or a route, give it a demo answer in `src/hikma/demo.py`.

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
- **New commands and settings** go in `hikma help` or `src/hikma/example.toml`; then run `python3 scripts/promises.py`.
- **New actions and routes** go in `API_HELP`, what they take in `src/hikma/accepts.py`, and an answer in `demo.py`.
  Then run `python3 scripts/make-api-docs.py && python3 scripts/openapi.py`. Tests fail if the API reference or the
  example config is out of date, and if an answer loses a field that `docs/openapi.json` promises
  ([compatibility.md](docs/compatibility.md)).
- Update `CHANGELOG.md` under "Unreleased".

## Translations

[docs/translations.md](docs/translations.md) is for readers of a language. This part is about the files.

The interface is written in English and translated in the browser (`src/hikma/static/js/i18n.js`). To add a language:

1. Copy `src/hikma/static/js/i18n/fr.js` (or any other language file) to `<code>.js` and translate the right-hand side of every line.
2. Add the language to `LANGS` in `i18n.js` (its own name, and `rtl` or `ltr`).
3. Run `node scripts/check-i18n.mjs`.

To improve one without touching code: choose the language, open Customize → *Review this translation*, correct the
phrases, press *Save to a file* and attach the file to an issue. To improve one in the file: the key is the English text exactly as the page shows it. A number is written `{0}`, `{1}`… and a
changing name `{a}`, `{b}`…, and the same placeholders must be in the translation. `python3 scripts/i18n-keys.py ar`
lists phrases in the code that the Arabic file lacks; `hikmaUntranslated()` in the browser console lists what the pages
you visited showed without a translation. When you add words to a page, add them to `ar.js` too if you can; untranslated
phrases simply stay English.

## Commit messages

Short imperative summary line ("Add uptime strips to the Health page"), then a blank line and the why.

## Code of conduct

Everyone taking part follows our [Code of Conduct](CODE_OF_CONDUCT.md).
