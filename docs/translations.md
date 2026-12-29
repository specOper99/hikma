# Improving a translation

Hikma speaks English, Arabic, Kurdish (Sorani), Urdu, French and Turkish. Everything except English was translated with the help
of AI models and **nobody has yet read a whole language through** as its reader. If you read one of them, an hour of yours is worth a lot.

## In the dashboard, without touching code

1. Choose the language under Customize → *Language*.
2. Open Customize → *Review this translation*. Every phrase stands next to its translation, with a search box.
3. Correct what is wrong. You see it at once, in your browser only.
4. *Save to a file*, and attach the file to [an issue](https://github.com/specOper99/hikma/issues/new).

The demo is enough for this: `hikma demo`, or [in the browser](https://specoper99.github.io/hikma/).

## What makes a phrase good

Say what a person would say to a friend who runs a computer at home. Keep a button short. Leave names (ComfyUI, Tailscale),
commands and units as they are. If the English is unclear, say so in the issue: then the English is what needs work.

## Who has read what

Each file in `src/hikma/static/js/i18n/` says who read the whole of it and when, in the line `reviewed`. It stays
empty until somebody has, and `node scripts/check-i18n.mjs` prints it.

| Language | Read through by |
|---|---|
| العربية | nobody yet |
| کوردی | nobody yet |
| اردو | nobody yet |
| Français | nobody yet |
| Türkçe | nobody yet |

After you have read a whole language, put your name or handle and the date in that line and in this table, or ask for it in the issue.

## What the tests look at

Every phrase keeps its numbers and names, counted words have every form that the language needs, and a language that nobody
speaks, with accents and a third longer than English, is run through every page in CI. It shows text that was
never offered for translation, and places where a longer word is cut off. It cannot tell whether a sentence is right.
