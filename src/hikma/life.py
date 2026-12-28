"""How the dashboard service starts, says that it is well, and stops.

- `/livez` answers while the process can answer at all, `/readyz` once the first look at the machine is done. Neither
  needs a login or says anything about the machine, so any monitor may ask.
- systemd is told when the service is up, and then every 20 seconds as long as the web server answers its own
  question. When it answers nobody for two minutes, systemd starts it again (WatchdogSec in the unit, install.py).
- Asked to stop, it answers no more, saves what is otherwise saved once a minute, and is gone within five seconds.
  Tools and downloads are not lost: a tool runs in a unit of its own, a download goes on from its partial file."""

import http.client
import os
import signal
import socket
import threading
import time
from collections.abc import Callable
from http.server import HTTPServer

from . import levels, log

PING = 20  # seconds between two signs of life
SAVE_WITHIN = 3.0  # seconds for everything that is saved at the end
_state = {"ready": False, "stopping": False}


def is_ready() -> bool:
    return _state["ready"] and not _state["stopping"]


def tell_systemd(message: str) -> bool:
    """One word to systemd over the socket it gave us; nothing when it gave none (started by hand, an older unit)."""
    path = os.environ.get("NOTIFY_SOCKET")
    if not path:
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC) as s:
            s.connect("\0" + path[1:] if path.startswith("@") else path)
            s.sendall(message.encode())
        return True
    except OSError as e:
        log.warning("server", "systemd could not be told", e, what=message)
        return False


def answers(port: int, timeout: float = 10) -> bool:
    """Whether the web server on this port answers a question."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", "/livez")
        return conn.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def watch(port: int, first_look: Callable[[], bool], sleep: Callable[[float], None] = time.sleep) -> None:
    """Say when the service is up and ready, then give a sign of life while the web server answers."""
    began = time.monotonic()
    while not answers(port):
        sleep(0.05)
    tell_systemd("READY=1")  # before the first look: at a start of the computer that can take long, and is no failure
    while not first_look():
        sleep(0.05)
    _state["ready"] = True
    log.info("server", "ready", seconds=round(time.monotonic() - began, 1))
    while not _state["stopping"]:
        well = answers(port)
        if well:
            tell_systemd("WATCHDOG=1")
        levels.beat(well)
        sleep(PING)


def save_all(savers: list[Callable[[], None]], within: float = SAVE_WITHIN) -> bool:
    """Run every saver at once and wait for them, but not longer than `within`. One that fails does not stop another."""

    def one(fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - the others still have to be saved
            log.error("server", "something could not be saved at the end", e, what=fn.__name__)

    threads = [threading.Thread(target=one, args=(fn,), daemon=True) for fn in savers]
    end = time.monotonic() + within
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    return not any(t.is_alive() for t in threads)


def run(srv: HTTPServer, first_look: Callable[[], bool], savers: list[Callable[[], None]]) -> None:
    """Serve until systemd or Ctrl+C asks to stop; then save and leave."""

    def stop(signum: int, frame: object) -> None:
        if not _state["stopping"]:
            _state["stopping"] = True
            threading.Thread(target=srv.shutdown, daemon=True).start()  # it waits for the loop below, which this interrupts

    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, stop)
    threading.Thread(target=watch, args=(srv.server_address[1], first_look), daemon=True).start()
    srv.serve_forever(poll_interval=0.2)
    tell_systemd("STOPPING=1")
    began = time.monotonic()
    saved = save_all(savers)
    log.info("server", "stopped" if saved else "stopped before everything was saved", seconds=round(time.monotonic() - began, 1))
    os._exit(0)  # not a return: a thread that waits for a slow program would hold the process for as long as it takes
