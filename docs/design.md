# How the interface is designed

The rules behind the dashboard's look. `scripts/check-css.mjs`, `scripts/check-contrast.mjs` and the browser test hold
them; this page says what they are for, so that a new page looks like the others without copying one.

## Colour

Every colour is a token at the top of `src/hikma/static/css/app.css`. A rule further down never names a colour of its
own: the check fails on one. That is what lets every look, contrast and accent reach every corner.

| Token | For |
|---|---|
| `--bg`, `--bg2`, `--panel`, `--panel2`, `--inset` | what things stand on: the page, a panel, a raised part of it, a sunken part of it |
| `--ink`, `--muted`, `--faint` | text: the content, what explains it, and what may be overlooked |
| `--line`, `--line2` | lines that only divide |
| `--ctl` | the edge of something a person can press or type in |
| `--accent`, `--accent-soft`, `--on-accent` | what is chosen, and the one main button of a form; never a state |
| `--ok`, `--warn`, `--bad`, `--on-bad` | a state, always with a word or an icon beside it; never decoration |
| `--k-image`, `--k-video`, `--k-audio`, `--k-3d`, `--k-text` | the kind of a thing, always with its icon; a person can switch these colours off |
| `--s1` to `--s6` | who holds GPU memory: a colour belongs to a service and stays with it |
| `--stage`, `--on-stage`, `--scrim` | pictures, video and 3D stand on a dark stage in every theme |

Text has at least 4.5 to 1 against everything it may stand on, and 7 to 1 in high contrast. The edge of a control has 2
to 1, and 3 to 1 in high contrast. An accent of a person's own is made lighter or darker, keeping its hue, until it
passes; the panel says when that happened.

## Text

Seven sizes, `--t1` to `--t7`, which follow both the reader's setting and the browser's own text size.

| Size | At 100% | For |
|---|---|---|
| `--t1` | 11 px | a count, a unit, a key on the keyboard |
| `--t2` | 12 px | small print under something, labels, code in a list |
| `--t3` | 13 px | lists, small buttons |
| `--t4` | 14 px | buttons, fields, most text in panels |
| `--t5` | 15 px | running text |
| `--t6` | 17 px | the heading of a panel or a dialog |
| `--t7` | 24 px | the heading of a page, a large figure |

Give a column that holds text a width that grows with it: `calc(64px * var(--size))`. The browser test opens every page
at 125% in the look with the widest letters.

## Space and shape

Space between and inside things comes in nine steps: 2, 4, 6, 8, 10, 12, 14, 20 and 28 px. `--pad` is the inside of a
panel and `--gap` the space between panels; both shrink in the compact setting. More than 28 px is not a space but room
kept for something, such as the icon in a field.

Corners are `--r` for panels, `--r-sm` for controls and `--r-xs` for small marks. A person can choose sharp, soft or
round ones, so never write a radius as a number, except for a circle or a pill.

## Settings of the theme

Mode, look by day and by night, accent, contrast, text size, spacing, corners, motion and the colours for kinds. They
become attributes of the page (`data-look`, `data-scheme`, `data-contrast`, …) in `static/js/theme.js`, which runs before
the first paint. They are kept with the person's login in `prefs.json` (`GET` and `POST /api/prefs`), unless that device
was given a theme of its own. A new setting needs a value in `theme.js`, the same one in `prefs.py`, and a line in the
browser test (`scripts/browser-theme.mjs`).

## Words and controls

- A button says what will happen: *Load*, *Free memory*, not *OK*.
- One main button in a form. What cannot be undone is red and asks first.
- Choose rather than type: up to five short choices are a row of buttons, more are a list.
- An icon alone has a name for a screen reader and a title.
- Names of models are shown whole; they wrap.
