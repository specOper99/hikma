# Releasing

## A release on GitHub

1. Move the notes under `## [Unreleased]` in `CHANGELOG.md` to a new `## [x.y.z] - date` section, and set
   `__version__` in `src/hikma/__init__.py`.
2. Run every check (see CONTRIBUTING), including `scripts/browser-test.sh`.
3. Commit, bring it to `main`, wait for CI, then tag: `git tag -a vx.y.z -m "Hikma x.y.z" && git push origin vx.y.z`.
4. The tag starts *Release files* (`.github/workflows/release-build.yml`). It builds everything on two different
   machines, stops if one byte differs, signs a statement of where the files come from and one with the parts list,
   and makes a **draft** release with the notes from the changelog. It stops too when the tag does not fit the
   version, when the notes are missing, or when the commit is not on `main`.
5. Look at the draft (Releases, on GitHub) and publish it. Nobody builds or uploads a release file by hand.

Hikma looks at the repository's tags to tell people that a newer version exists (Setup page).

**Once, by the owner:** on GitHub, Settings, General, *Releases*, switch on **Enable release immutability**. From then on
nobody can exchange a file of a published release or move its tag, not even the owner. That is why the files go
into a draft first.

### What is in a release, and how anybody checks it

| File | What it is |
|---|---|
| `hikma-x.y.z-py3-none-any.whl`, `hikma-x.y.z.tar.gz` | the package, and its source |
| `hikma-x.y.z.cdx.json` | the parts list (SBOM, CycloneDX): what others made that is in the package, with versions, licences and sums |
| `hikma-x.y.z.intoto.jsonl` | the signed statement: which workflow built these files, from which commit |
| `SHA256SUMS` | the sums |

```bash
gh release download vx.y.z --repo specOper99/hikma --dir release
gh attestation verify release/hikma-x.y.z-py3-none-any.whl --repo specOper99/hikma
```

To build the same bytes at home (Python 3.13, setuptools as in `.github/requirements/build.txt`):

```bash
python3 scripts/build-release.py /tmp/release --ref vx.y.z
diff /tmp/release/SHA256SUMS release/SHA256SUMS
```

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
3. On GitHub: Actions, "Publish to PyPI", Run workflow, and type the tag of a published release. It builds nothing: it
   takes the files of that release, checks their signed statement, and passes those on.

After the first run the project exists on PyPI, and `pipx install hikma` works. Publish each later release by
repeating step 3.
