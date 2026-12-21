#!/usr/bin/env python3
"""Write docs/api.md from the API reference in the code (the same text /api/help returns)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def render() -> str:
    from hikma import access, actions

    out = [
        "# API reference",
        "",
        "Generated from the code by `scripts/make-api-docs.py`; don't edit by hand.",
        "",
        "Send a token (System → Access) as `Authorization: Bearer hk_...`. Requests from a browser page or without a",
        "token need the header `X-Hikma: 1` for POST. Bodies are JSON. Every POST answers",
        '`{"ok": true, "message": "..."}` or `{"ok": false, "error": "..."}`.',
        "",
    ]
    for verb, title in (("GET", "Read"), ("POST", "Change")):
        out += [f"## {title}", "", "| Route | Role | " + ("What it returns" if verb == "GET" else "Body") + " |", "|---|---|---|"]
        for key, val in actions.API_HELP.items():
            if not key.startswith(verb + " "):
                continue
            path = key.split(" ", 1)[1]
            base = path.split("?")[0]
            role = (
                access.route_role(base)
                if verb == "GET"
                else ("operator" if base == "/api/chat-stream" else access.action_role(base.removeprefix("/api/")))
            )
            text = val if isinstance(val, str) else (f"`{json.dumps(val, ensure_ascii=False)}`" if val else "none")
            out.append(f"| `{path.replace('|', chr(92) + '|')}` | {role} | {text.replace('|', chr(92) + '|')} |")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    (ROOT / "docs/api.md").write_text(render())
    print("docs/api.md written")
