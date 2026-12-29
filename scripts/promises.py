#!/usr/bin/env python3
"""docs/promises.json: every name that other things may rely on, except the API's (that is docs/openapi.json).

    python3 scripts/promises.py          write it; stops when a promised name is gone
    python3 scripts/promises.py --check  fail when it is out of date

The commands and their options come from `hikma help`, the settings from config.py and confcheck.py, the tools for AI
assistants from mcp.py, the lines a tool may print from tools.py. A name that is in the file stays until its successor has
been there for two minor versions or six months (docs/compatibility.md). To take one out after that, take it out of the file by hand.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/promises.json"
sys.path.insert(0, str(ROOT / "src"))
KIND = {bool: "boolean", int: "number", float: "number", str: "text", list: "list", dict: "table"}


def now() -> dict:
    from hikma import cli, confcheck, config, health, layout, mcp, webhooks

    renamed = {old: new for old, (new, _, _) in confcheck.RENAMED.items()}
    return {
        "commands": {c: sorted(o) for c, (_, o) in sorted(cli.manual().items())},
        "every_command": sorted(cli.EVERYWHERE),
        "exit": {
            "0": "done",
            "1": "refused or failed, with a line that starts with `error:`",
            "2": "something is missing from the command",
        },
        "environment": ["HIKMA_CLAIM", "HIKMA_CONFIG"],
        "settings": {f"{s}.{k}": KIND[type(v)] for s, keys in config.DEFAULTS.items() for k, v in sorted(keys.items())},
        "renamed_settings": renamed,
        "tables": {k: sorted(v) for k, v in sorted(confcheck.TABLES.items())},
        "tool_lines": ["@answered", "@ask", "@job", "@progress", "@result"],
        "webhooks": {"formats": sorted(webhooks.FORMATS), "kinds": sorted(webhooks.KINDS)},
        "mcp_tools": {k: sorted(t["inputSchema"].get("properties", {})) for k, t in sorted(mcp.TOOLS.items())},
        "backup": sorted(health.BACKUP_PARTS),
        "data_layout": layout.LAYOUT,
    }


def gone(old, new, at="") -> list[str]:
    """Names that were promised and are not there any more. New ones are no fault."""
    if isinstance(old, dict) and isinstance(new, dict):
        return [x for k, v in old.items() for x in ([f"{at}{k}"] if k not in new else gone(v, new[k], f"{at}{k}: "))]
    if isinstance(old, list) and isinstance(new, list):
        return [f"{at}{x}" for x in old if x not in new]
    return [f"{at}{old} became {new}"] if old != new and not at.startswith(("exit", "data_layout")) else []


def main() -> int:
    text = json.dumps(now(), indent=1, ensure_ascii=False) + "\n"
    lost = gone(json.loads(FILE.read_text()), json.loads(text)) if FILE.exists() else []
    if lost:
        print("These names were promised and are gone:\n  " + "\n  ".join(lost), file=sys.stderr)
        return 1
    if "--check" in sys.argv:
        if not FILE.exists() or FILE.read_text() != text:
            print("docs/promises.json is out of date. Run: python3 scripts/promises.py", file=sys.stderr)
            return 1
        return 0
    FILE.write_text(text)
    print(f"{FILE.relative_to(ROOT)} written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
