# Accessibility

Hikma is meant to be usable by everyone in the house, also with a keyboard, a screen reader, large text or little sight. This page
says how far that is true, what was looked at and how, and what is known not to work. Date: 2026-12-29, for version 1.0.

**Goal:** [WCAG 2.2](https://www.w3.org/TR/WCAG22/), level AA. **Where it stands: partly.** Programs find no serious fault on any
page, but no person who uses a screen reader every day has tried it yet, and the known gaps below are open.

This is our own assessment. Nobody outside the project has checked it.

## If something is in your way

Open [an issue](https://github.com/specOper99/hikma/issues/new) and say what you wanted to do, with which program or setting.
You do not need to know which rule it breaks. Someone kept out of a page is treated like a page that does not load.

## What was tested

Every change is tested by programs, on the made-up data of `hikma demo`:

| What | How | On |
|---|---|---|
| Rules for WCAG 2.2 A and AA that a program can judge | [axe](https://github.com/dequelabs/axe-core) in Chrome; anything serious or critical stops the change | every page, dark and light, English, desktop size |
| The same by another set of rules | Lighthouse; it must give 100 | Overview, Models, Health, Tools |
| Every control has a name, and the name holds the words on it | the browser's own accessibility tree | every page |
| What scrolls can be reached with the keyboard | our own test | every page |
| Contrast: 4.5 to 1 for text, 7 to 1 in the high contrast setting | computed for every look, by day and by night | all colours of the theme |
| Size of what is pressed: 24 pixels or room around it; 44 on a phone | measured | every page |
| 320 pixels wide, as at 400% zoom: no sideways scrolling | Chrome | every page, English and Arabic |
| Longer words are not cut off, right to left too | a made-up language | every page and the main dialogs |

By hand, during development: moving through the pages and dialogs with the keyboard alone in Chrome on Linux.

## What Hikma does

- Customize: text size, high contrast, spacing, less motion, and keys for single letters that can be switched off. What the
  system asks for (dark, more contrast, less motion, Windows high contrast) is followed.
- Everything that is dragged can also be done with buttons or keys, and the 3D viewer turns with the arrow keys.
- A state has a word or a shape besides its colour. A result is said beside the button that was pressed, and to a screen reader.
- What was removed can be brought back for ten minutes.

## What is known not to work

- **No test with a screen reader by a person.** Names and roles are checked; whether the pages make sense when heard is not.
- **Charts** say in one sentence what they show, but not their single values. The API has them (`/api/stats`, `/api/history`).
- **3D models and pictures** have no description, only their name and prompt. Hikma does not know what is in them.
- **The language of names and prompts** is not marked, so an Arabic voice may read an English model name with Arabic sounds.
- **Automatic tests run in Chrome only.** Firefox and Safari are used now and then, not tested.
- axe also reports less serious points; they are not looked at in CI.
- **ComfyUI and Open WebUI** open in their own pages, which are not part of Hikma.

What it needs: a browser from the last two years with JavaScript switched on.
