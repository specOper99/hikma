"""Small shared helpers: running commands, HTTP calls to local services, reading files."""

import json
import struct
import subprocess
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path
from typing import Any

from .config import ENV


class HikmaError(Exception):
    """Something a person can act on: its text is shown to them as it is."""


# What to expect when asking another program over the network: no connection, an answer cut short, text that is not JSON.
NET_ERRORS = (OSError, HTTPException, ValueError)
# What to expect from JSON or a file that has another shape than it should.
BAD_DATA = (AttributeError, IndexError, KeyError, TypeError, ValueError)
# What to expect from a file of a known format that may be cut short, of a newer version, or gone.
BAD_FILE = (OSError, struct.error, *BAD_DATA)


def run(cmd, timeout=30) -> tuple:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=ENV)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{' '.join(cmd)}: timed out"


def http(url, data=None, timeout=3) -> Any:
    """GET (data None) or POST JSON. Returns parsed JSON, text, or None if unreachable."""
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"} if body else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return {"_status": e.code, **json.loads(raw)}
        except (ValueError, TypeError):
            return {"_status": e.code, "error": raw[:300]}
    except NET_ERRORS:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def read(path, default=None) -> Any:
    try:
        return Path(path).read_text().strip()
    except (OSError, ValueError):
        return default


def tail_text(path, nbytes) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - nbytes))
            return f.read().decode(errors="replace")
    except OSError:
        return ""


def human_bytes(n) -> str:
    return f"{n / 2**30:.1f} GiB"
