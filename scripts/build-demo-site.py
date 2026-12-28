#!/usr/bin/env python3
"""Write the demo as a static site: python3 scripts/build-demo-site.py <folder>.

The site needs no server. A service worker (packaging/demo-site/sw.js) answers the dashboard's requests from
JSON files written here by the same made-up machine that `hikma demo` serves (src/hikma/demo.py). GitHub Pages
publishes the folder, so anyone can open the dashboard from a link."""

import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hikma import actions, demo  # noqa: E402
from hikma.server import MANIFEST  # noqa: E402

VARIANTS = {  # the choices the pages offer, each written as its own file
    "/api/history": ("range", ["900", "3600", "10800", "21600"]),
    "/api/uptime": ("range", ["24h", "7d"]),
    "/api/stats": ("days", ["7", "30", "90"]),
    "/api/log-search": ("level", ["errors", "warnings", "info", "all"]),
}
safe = lambda s: re.sub(r"[^A-Za-z0-9._-]", "_", str(s))


def build(out: Path) -> int:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "src/hikma/static", out / "static")
    site = ROOT / "packaging/demo-site"
    built = int(time.time())
    for name in ("index.html", "boot.js"):
        shutil.copyfile(site / name, out / name)
    (out / "sw.js").write_text((site / "sw.js").read_text().replace("self.__BUILT__", str(built)))
    shutil.copyfile(ROOT / "src/hikma/static/index.html", out / "app.html")  # its /static/ and /api/ requests go through sw.js
    shutil.copyfile(ROOT / "src/hikma/static/guide.html", out / "guide.html")
    (out / "docs").mkdir()
    for guide in (ROOT / "docs").glob("*.md"):
        shutil.copyfile(guide, out / "docs" / guide.name)
    shutil.copyfile(ROOT / "src/hikma/static/icon.svg", out / "icon.svg")
    (out / "manifest.webmanifest").write_text(json.dumps({**MANIFEST, "start_url": "./", "name": "Hikma demo"}))
    (out / ".nojekyll").write_text("")

    for rel in demo.MODELS_3D:  # the 3D viewer needs real files to draw
        (out / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / "files" / rel).write_bytes(demo.model_file(rel))
    (out / "files" / "voice.wav").write_bytes(demo.voice_sample())  # what a saved voice sounds like on the Tools page
    world = demo.World(now=built)
    variants = dict(VARIANTS)
    variants["/api/create-fit"] = ("template", [t[0] for t in demo.TEMPLATES])
    variants["/api/preset-template"] = ("id", [m["id"] for m in demo.MODELS])
    variants["/api/media-info"] = ("f", [g["rel"] for g in world.gallery()["items"]])
    api = out / "api"
    api.mkdir()
    n = 0
    built_in = {"/api/status", "/api/history", "/api/events", "/api/fit", "/api/logs", "/api/help"}
    routes = sorted(({*actions.GET_ROUTES} | built_in) - {"/api/backup"})
    for path in routes:
        name = path.removeprefix("/api/").replace("/", "_")
        key, values = variants.get(path, (None, []))
        for value in [None, *values]:
            params = {key: value} if value is not None else ({key: values[0]} if key in ("template", "id", "f") else {})
            body = world.get(path, params)
            if body is None:
                raise SystemExit(f"the demo has no answer for {path}")
            if path == "/api/status":
                body = {**body, "static": True}  # the pages say that buttons only answer with a message
            (api / f"{name}{'' if value is None else f'__{key}={safe(value)}'}.json").write_text(json.dumps(body, separators=(",", ":")))
            n += 1
    return n


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    target = Path(sys.argv[1]).resolve()
    count = build(target)
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
    print(f"{count} answers and the pages written to {target} ({size / 1e6:.1f} MB)")
