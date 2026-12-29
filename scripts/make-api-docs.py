#!/usr/bin/env python3
"""Write docs/api.md from the API reference in the code (the same text /api/help returns)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def kind(shape: dict) -> str:
    """A shape in a few words: 1 to 60, "start or stop", list of text."""
    if "enum" in shape:
        return " \\| ".join(x for x in shape["enum"] if x)
    kinds = [k for k in ([shape["type"]] if isinstance(shape["type"], str) else shape["type"]) if k != "null"]
    lo, hi = shape.get("minimum"), shape.get("maximum")
    if kinds == ["number"] and (lo is not None or hi is not None):
        return f"{lo} to {hi}" if hi is not None and lo is not None else f"at least {lo}" if hi is None else f"at most {hi}"
    said = {"boolean": "true or false", "string": "text", "object": "object", "array": "list"}
    out = " or ".join(said.get(k, k) for k in kinds)
    return out + (f" of {kind(shape['items'])}" if kinds == ["array"] and shape["items"]["type"] != "object" else "")


def fields(shape: dict, skip: tuple | dict = ()) -> str:
    """The fields of a body, the ones that must be there in bold."""
    out = []
    for k, v in shape.get("properties", {}).items():
        if k not in skip:
            name = f"**`{k}`**" if k in shape.get("required", []) else f"`{k}`"
            inner = f" {{ {fields(v)} }}" if v.get("properties") else ""
            out.append(f"{name}: {kind(v)}{inner}" + (f" ({v['description']})" if v.get("description") else ""))
    return "; ".join(out)


def commands() -> str:
    from hikma import cli

    text = (cli.__doc__ or "").strip()
    return (
        "# Commands\n\nWhat `hikma help` prints, written by `scripts/make-api-docs.py`; don't edit by hand.\n"
        "`hikma <command> --help` shows one. "
        "Which of these stay: [compatibility.md](compatibility.md).\n\n"
        f"```text\n{text}\n```\n"
    )


def render() -> str:
    from hikma import accepts, access, actions

    out = [
        "# API reference",
        "",
        "Generated from the code by `scripts/make-api-docs.py`; don't edit by hand. The same in a form for programs:",
        "[openapi.json](openapi.json). What may change between versions: [compatibility.md](compatibility.md).",
        "",
        "Send a token (System → Access) as `Authorization: Bearer hk_...`. Requests from a browser page or without a",
        'token need the header `X-Hikma: 1` for POST. Bodies are JSON. Every POST answers `{"ok": true, "message": "..."}`,',
        'with `"undo"` when it can be taken back. A refusal is `{"ok": false, "error": "...", "code": "..."}`: a sentence',
        'for people, a word for programs, and often `"hint"`, the next step.',
        "",
        "A field or a parameter that is not listed is refused, and so is one of the wrong kind. A number may come as text.",
        "",
        "## Read",
        "",
        "| Route | Role | Parameters | What it returns |",
        "|---|---|---|---|",
    ]
    for key, val in actions.API_HELP.items():
        if key.startswith("GET "):
            path = key[4:].split("?")[0]
            shape = {k.rstrip("!"): v for k, v in accepts.QUERIES.get(path, {}).items()}
            must = [k[:-1] for k in accepts.QUERIES.get(path, {}) if k.endswith("!")]
            said = str(val).replace("|", "\\|")
            takes = fields({"properties": shape, "required": must})
            out.append(f"| `{path}` | {access.route_role(path)} | {takes} | {said} |")
    out += [
        "",
        "## Change",
        "",
        "Fields in bold must be there. What needs the GPU also takes `claim` (the id of your own booking) and `over`",
        "(true: although it is booked or in use).",
        "",
        "| Route | Role | Body |",
        "|---|---|---|",
    ]
    for key in actions.API_HELP:
        path = key.partition(" ")[2]
        name = path.split("?")[0].removeprefix("/api/")
        if not key.startswith("POST "):
            continue
        role = "operator" if name == "chat-stream" else "viewer" if path.startswith("/v1") else access.action_role(name)
        shape = accepts.BODIES.get(name)
        about = str(actions.API_HELP[key]) if shape is None else shape.get("description", "")
        body = "" if shape is None else fields(shape, accepts.BOOKING) or "none"
        out.append(f"| `{path}` | {role} | {'. '.join(x for x in (body, about) if x)} |")
    return "\n".join([*out, ""])


if __name__ == "__main__":
    (ROOT / "docs/api.md").write_text(render())
    (ROOT / "docs/commands.md").write_text(commands())
    print("docs/api.md and docs/commands.md written")
