"""Run by test_store.py: starts a writer, kills it without warning, and checks the file. Repeats N times.

A program of its own because it forks: a fork inside pytest would carry pytest's threads along.
"""

import json
import os
import random
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ["HIKMA_CONFIG"] = "/dev/null"
from hikma import store


def writer(path: Path, log: Path, n: int) -> None:
    while True:
        n += 1
        store.write_json(path, {"n": n, "rows": [{"i": i, "text": "حكمة " * 20} for i in range(40)], "end": n})
        store.append_line(log, json.dumps({"n": n}))


def main(folder: Path, times: int) -> dict:
    path, log = folder / "state.json", folder / "log.jsonl"
    store.write_json(path, {"n": 0, "rows": [], "end": 0})
    random.seed(7)
    seen = damaged = lost = 0
    for _ in range(times):
        pid = os.fork()
        if pid == 0:
            writer(path, log, seen)
        time.sleep(random.uniform(0, 0.004))
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        try:
            d = json.loads(path.read_text())
            damaged += d["n"] != d["end"]
            lost += d["n"] < seen
            seen = d["n"]
        except (ValueError, KeyError):
            damaged += 1
    entries = bad = 0
    for line in log.read_text().splitlines() if log.exists() else []:
        try:
            json.loads(line)
            entries += 1
        except ValueError:
            bad += 1
    left = len(list(folder.glob(".*.tmp")))
    swept = store.sweep(folder, now=time.time() + 2 * store.STALE)
    return {"damaged": damaged, "lost": lost, "writes": seen, "entries": entries, "torn": bad, "left": left, "swept": swept}


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1]), int(sys.argv[2]))))
