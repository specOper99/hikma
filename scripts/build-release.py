#!/usr/bin/env python3
"""Build the files of a release, byte for byte the same wherever and whenever it is done.

    python3 scripts/build-release.py <folder> [--ref v0.9.0]

What is built is the commit, never the files that lie around: they are taken out of git into an empty folder, with
the commit's own time on everything. In the folder are then the wheel, the source package, a parts list (a software
bill of materials in CycloneDX form) and SHA256SUMS. CI does this twice on two machines and compares the sums
(.github/workflows/release-build.yml). Needs setuptools, in the version of .github/requirements/build.txt for the same sums."""

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = "src/hikma/static"
# What is in the package and was made by others: name, licence, home, the files. Its version is in its licence file's name.
PARTS = [
    ("htm", "Apache-2.0", "https://github.com/developit/htm", "vendor/preact-htm.js"),
    ("uplot", "MIT", "https://github.com/leeoniya/uPlot", "vendor/uplot.*"),
    ("fontsource-barlow", "OFL-1.1", "https://fontsource.org/fonts/barlow", "fonts/barlow-*"),
    ("fontsource-ibm-plex-sans-arabic", "OFL-1.1", "https://fontsource.org/fonts/ibm-plex-sans-arabic", "fonts/ibm-plex-sans-arabic-*"),
    ("fontsource-jetbrains-mono", "OFL-1.1", "https://fontsource.org/fonts/jetbrains-mono", "fonts/jetbrains-mono-*"),
    ("fontsource-newsreader", "OFL-1.1", "https://fontsource.org/fonts/newsreader", "fonts/newsreader-*"),
    ("lucide-static", "ISC", "https://lucide.dev", "icons.svg"),
]
NPM = {"htm": "htm", "uplot": "uplot", "lucide-static": "lucide-static"}  # the name on npm; the fonts are "@fontsource/<name>"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True).stdout


def sbom(tree: Path, version: str, when: int) -> dict:
    """The parts list. Preact is inside htm's own file; which 10.x it is, htm does not say."""
    static, parts = tree / STATIC, []
    for name, licence, home, pattern in PARTS:
        found = next((static / "vendor").glob(f"LICENSE-{name}-*"), None)
        files = sorted(static.glob(pattern))
        if not found or not files:
            raise SystemExit(f"{name}: its licence or its files are not where this script looks for them")
        v = found.name.removeprefix(f"LICENSE-{name}-")
        npm = NPM.get(name) or f"%40fontsource/{name.removeprefix('fontsource-')}"
        parts.append(
            {
                "type": "library",
                "bom-ref": f"pkg:npm/{npm}@{v}",
                "name": name,
                "version": v,
                "purl": f"pkg:npm/{npm}@{v}",
                "licenses": [{"license": {"id": licence}}],
                "externalReferences": [{"type": "website", "url": home}],
                "components": [
                    {
                        "type": "file",
                        "name": f.relative_to(tree / "src").as_posix(),
                        "hashes": [{"alg": "SHA-256", "content": sha256(f)}],
                    }
                    for f in files
                ],
            }
        )
        if name == "htm":
            parts[-1]["components"].append(
                {"type": "library", "name": "preact", "version": "10.x", "licenses": [{"license": {"id": "MIT"}}]}
            )
    me = f"pkg:pypi/hikma@{version}"
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, me)}",
        "version": 1,
        "metadata": {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(when)),
            "component": {
                "type": "application",
                "bom-ref": me,
                "name": "hikma",
                "version": version,
                "purl": me,
                "licenses": [{"license": {"id": "MIT"}}],
            },
        },
        "components": parts,
        "dependencies": [{"ref": me, "dependsOn": [p["bom-ref"] for p in parts]}],
    }


def same_tar(path: Path, when: int) -> None:
    """Pack a source package again without what differs from machine to machine: order, times, owners."""
    with tarfile.open(path) as old:
        items = [(m, old.extractfile(m).read() if m.isfile() else b"") for m in sorted(old.getmembers(), key=lambda m: m.name)]
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as new:
        for m, data in items:
            clean = tarfile.TarInfo(m.name)
            clean.type, clean.linkname, clean.size, clean.mtime = m.type, m.linkname, len(data), when
            clean.mode = 0o755 if m.isdir() or m.mode & 0o100 else 0o644
            new.addfile(clean, io.BytesIO(data))
    with open(path, "wb") as f, gzip.GzipFile("", "wb", 9, f, mtime=when) as z:
        z.write(raw.getvalue())


def build(out: Path, ref: str) -> dict[str, str]:
    """The files of the release and their sums."""
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    when = int(git("log", "-1", "--format=%ct", ref))
    os.umask(0o022)
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "hikma"
        tree.mkdir()
        with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", ref))) as t:
            t.extractall(tree, filter="data")
        for f in tree.rglob("*"):
            if not f.is_symlink():
                f.chmod(0o755 if f.is_dir() or f.stat().st_mode & 0o100 else 0o644)
        env = {**os.environ, "SOURCE_DATE_EPOCH": str(when), "PYTHONHASHSEED": "0"}
        make = "import sys; from setuptools import build_meta as b; o = sys.argv[1]; b.build_wheel(o); b.build_sdist(o)"
        done = subprocess.run([sys.executable, "-c", make, str(out.resolve())], cwd=tree, env=env, capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(done.stdout + done.stderr)
        version = re.search(r'^__version__ = "(.+)"', (tree / "src/hikma/__init__.py").read_text(), re.M).group(1)
        parts = json.dumps(sbom(tree, version, when), indent=1) + "\n"
    same_tar(next(out.glob("*.tar.gz")), when)
    (out / f"hikma-{version}.cdx.json").write_text(parts)
    sums = {f.name: sha256(f) for f in sorted(out.iterdir())}
    (out / "SHA256SUMS").write_text("".join(f"{s}  {n}\n" for n, s in sums.items()))
    return sums


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--ref", default="HEAD")
    a = ap.parse_args()
    for name, digest in build(a.folder, a.ref).items():
        print(digest, name)
