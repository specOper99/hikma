# 2. No build step for the front end

Date: 2026-12-29 (written down for 1.0; in force since 0.1). Status: accepted.

## The question

Most dashboards are written in TypeScript and JSX and turned into something else by a bundler. Should Hikma do that?

## What was decided

No. The browser gets the files as they are in the repository: ES modules with Preact and htm, one stylesheet, and four
libraries copied into `static/vendor/` with their versions and sums. JSDoc and tests take the place of a type checker.

## Why

- **It can be read and changed on the machine where it runs.** Edit a file, reload the page. That suits an owner who wants
  to change one thing, and it is how people learn from it.
- **Nothing to install, nothing to break.** A build needs hundreds of packages, any of which can go away or turn bad.
- **What is released is what was reviewed.** There is no generated code between the source and the page.

## What it costs, and what covers it

- Many small files: compressed when they are served and kept by the browser. `check-size.mjs` fails when any part of them grows past its budget.
- No compiler to find a wrong name: `check-imports.mjs` and `check-js.mjs` find some, and a test opens every page in a real browser.
- `html` in template strings has less help from editors than JSX.

## What would change this

The size budget cannot be kept, or a library that is really needed comes only as something to build.
