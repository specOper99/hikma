"""Small shared helpers: running commands, HTTP calls to local services, reading files."""

import json
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from .config import ENV


class HikmaError(Exception):
    pass


def run(cmd, timeout=30):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=ENV)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{' '.join(cmd)}: timed out"


def http(url, data=None, timeout=3):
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
        except Exception:
            return {"_status": e.code, "error": raw[:300]}
    except Exception:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return raw


def read(path, default=None):
    try:
        return Path(path).read_text().strip()
    except Exception:
        return default


def tail_text(path, nbytes):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - nbytes))
            return f.read().decode(errors="replace")
    except Exception:
        return ""


def human_bytes(n):
    return f"{n / 2**30:.1f} GiB"
