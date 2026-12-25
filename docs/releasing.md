# Releasing

## A release on GitHub

1. Move the notes under `## [Unreleased]` in `CHANGELOG.md` to a new `## [x.y.z] - date` section, and set
   `__version__` in `src/hikma/__init__.py`.
2. Run every check (see CONTRIBUTING), including `node scripts/browser-test.mjs`.
3. Commit, push `main`, wait for CI, then tag: `git tag -a vx.y.z -m "Hikma x.y.z" && git push origin vx.y.z`.
4. `gh release create vx.y.z --title "Hikma x.y.z" --notes-file <the new changelog section>`.

Hikma looks at the repository's tags to tell people that a newer version exists (Setup page), so the tag is what
matters; the release page is for the notes.

## Screenshots

`node scripts/browser-test.mjs --shots docs/screenshots` takes the README pictures from the demo, so they never
show a real machine.

## The browser demo

Every push to `main` rebuilds the demo that runs in the browser and publishes it to GitHub Pages
(`.github/workflows/pages.yml`): <https://specoper99.github.io/hikma/>. To look at it before pushing:

```bash
python3 scripts/build-demo-site.py /tmp/site/hikma
(cd /tmp/site && python3 -m http.server 8095 --bind 127.0.0.1) &
node scripts/browser-test.mjs --site http://127.0.0.1:8095/hikma
```

## PyPI

Until Hikma is on PyPI, people install it straight from GitHub:

```bash
pipx install git+https://github.com/specOper99/hikma
```

Publishing to PyPI is set up but needs the project owner to connect the two accounts once. No password or token is
stored: PyPI trusts runs of one workflow in this repository ("trusted publishing").

1. Create an account on https://pypi.org and turn on two-factor sign-in.
2. On PyPI: Your projects, Publishing, "Add a new pending publisher", GitHub. Fill in project name `hikma`,
   owner `specOper99`, repository `hikma`, workflow `release.yml`, environment `pypi`.
3. On GitHub: Actions, "Publish to PyPI", Run workflow, and choose the tag to publish.

After the first run the project exists on PyPI, and `pipx install hikma` works. Publish each later release by
repeating step 3.
