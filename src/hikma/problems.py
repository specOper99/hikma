"""What kind of problem an error is, and what to do about it.

An error answers three questions: what failed (its text), what kind of thing that is (a code a program can test for,
which stays the same when the words change), and what to do next (a hint, and the page where it is done). Most errors
say the first in the place where they are raised; the other two are worked out here, so that no error is left without
them. An error whose own text already says the next step gets no second one.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

from . import booking
from .util import HikmaError


class Kind(NamedTuple):
    match: re.Pattern[str]
    code: str
    hint: str
    page: str = ""


def _k(words: str, code: str, hint: str, page: str = "") -> Kind:
    return Kind(re.compile("|".join(w.strip() for w in words.strip().split("\n")), re.IGNORECASE), code, hint, page)


# The first that fits counts. The codes are a promise to programs (docs/compatibility.md): add, do not rename.
KINDS = (
    _k("^(cancelled|stopped)", "stopped", ""),
    _k("in the backup", "damaged", "Choose another backup."),
    _k("no workflow saved inside", "refused", "Only what ComfyUI saved with its workflow can be used again."),
    _k("root helper", "needs_setup", "The command is run once, in a terminal on the server."),
    _k("systemd was not found\nis turned off in the config", "needs_setup", "See the setup check on the System page.", "system"),
    _k("alert server\ndid not accept the message", "not_running", "Check that Phone alerts runs, then send a test.", "system"),
    _k("comfyui is not running", "not_running", "Start ComfyUI on the System page, or switch to Video mode.", "system"),
    _k(
        "chat server is not running\nchat server did not answer",
        "not_running",
        "Start the chat server on the System page, or switch to Chat mode.",
        "system",
    ),
    _k("is not loaded", "not_loaded", "Load the model on the Models page.", "models"),
    _k("did not finish loading", "failed", "Its log says how far it came. A smaller context needs less memory.", "logs"),
    _k("not enough (free )?disk space", "disk_full", "Remove a model or files you no longer need.", "models"),
    _k(
        "not enough (free )?memory\nwould leave\nshort of memory",
        "no_memory",
        "Unload the chat model or free ComfyUI's memory first.",
        "models",
    ),
    _k(
        "could not reach hugging face\nconnection kept failing\nserver refused the download\nhugging face answered",
        "network",
        "Check the internet connection, then try again.",
    ),
    _k("stopped early\nis incomplete\ncut short\nchecksum", "network", "Start it again: what arrived whole is kept."),
    _k(
        """already (running|installed|exists|waiting)
        with that name
        still (going|running)
        (is|are) running
        running or waiting
        is loaded""",
        "busy",
        "Wait for it, or stop it on the Now page.",
        "now",
    ),
    _k(
        """no longer|any more|no such|^no (chat )?(model|key)|does not exist|now belongs to
        is not (an output|a comfyui model) file
        ^unknown (model|service|share)
        has no (repository|file)
        no jobs are waiting""",
        "gone",
        "It may have changed since this page was drawn. Look at the list again.",
    ),
    _k("can't be (stopped|changed)|only (your|be changed)|is fixed|keeps the desktop", "refused", "This is kept as it is on purpose."),
)
# the text itself says what is expected ("time must be HH:MM", "choose at least one day")
EXPECTS = re.compile(
    r"\b(must|choose|give|usage|at most|up to|between|one of|needs?|say|paste|put|use|expected|upload|type|mark|too long|price per)\b"
    r"|a (whole )?number|yes or no|one short line|one of|out of range|unknown|^bad |unusual|not a|isn't|is not|nothing to|no comma"
    r"|can't start|lowercase|only runs|^book the|to ask$|this is |is empty|turned off: name|result of the step before|cannot be changed"
    r"|can't receive",
    re.IGNORECASE,
)
# … or what to do about it ("a download is running; wait for it")
SAYS_NEXT = re.compile(
    r"[;.:(] *(wait|try|start|stop|run|send|choose|remove|unload|cancel|see|load|check|take|refresh|free|change|add|unloading|sign)\b"
    r"|\bor add --over\b|Use --force|Freeing ComfyUI",
    re.IGNORECASE,
)


def describe(e: Exception | str) -> dict[str, str]:
    """{"code", and "hint" and "page" when there is a next step to name} for an error a person is shown."""
    text = str(e)
    if isinstance(e, booking.Booked):
        return {"code": "booked"}
    if isinstance(e, booking.InUse):
        return {"code": "in_use"}
    if isinstance(e, HikmaError) and e.code:
        return {"code": e.code, **({"hint": e.hint} if e.hint else {})}
    said = bool(SAYS_NEXT.search(text))
    for k in KINDS:
        if k.match.search(text):
            return {"code": k.code, **({} if said or not k.hint else {"hint": k.hint}), **({"page": k.page} if k.page else {})}
    if EXPECTS.search(text):
        return {"code": "bad_request"}
    return {"code": "failed", **({} if said else {"hint": "Try again. If it goes on, the Logs page says more.", "page": "logs"})}


def answer(e: Exception | str, **more: Any) -> dict[str, Any]:
    """The one shape of a refusal: `error` is a sentence for people, `code` is for programs."""
    return {"ok": False, "error": str(e), **describe(e), **more}


def plain(code: str, text: str, hint: str = "", **more: Any) -> dict[str, Any]:
    """The same shape for what the web server itself refuses."""
    return {"ok": False, "error": text, "code": code, **({"hint": hint} if hint else {}), **more}
