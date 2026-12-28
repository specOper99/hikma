"""Every error says what kind it is, and what to do next."""

import ast
import re
from pathlib import Path

import pytest

from hikma import booking, problems
from hikma.util import HikmaError

SRC = Path(problems.__file__).parent


def raised():
    """Every text a HikmaError is raised with in the code, with x for the parts that change."""
    for f in sorted(SRC.glob("*.py")):
        for n in ast.walk(ast.parse(f.read_text())):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "HikmaError" and n.args:
                a = n.args[0]
                if isinstance(a, ast.Constant):
                    yield f"{f.name}:{n.lineno}", a.value, len(n.args) > 1
                elif isinstance(a, ast.JoinedStr):
                    yield (
                        f"{f.name}:{n.lineno}",
                        "".join(v.value if isinstance(v, ast.Constant) else "x" for v in a.values),
                        len(n.args) > 1,
                    )


def test_every_error_names_a_next_step_or_what_is_expected():
    texts = list(raised())
    assert len(texts) > 200
    for where, text, own in texts:
        d = problems.describe(text)
        assert re.fullmatch(r"[a-z_]{4,20}", d["code"]), where
        # the last resort is for what another program printed or did
        other = re.search("failed|could not|did not|made no", text)
        assert own or d["code"] != "failed" or problems.SAYS_NEXT.search(text) or other, (
            f"{where}: {text!r} says neither what to do nor what is expected"
        )


@pytest.mark.parametrize(
    "text, code, page",
    [
        ("ComfyUI is not running", "not_running", "system"),
        ("no such template", "gone", None),
        ("time must be HH:MM", "bad_request", None),
        ("a download is running", "busy", "now"),
        ("not enough disk space: needs 20 GB, 5 GB free", "disk_full", "models"),
        ("something odd", "failed", "logs"),
    ],
)
def test_codes_and_pages(text, code, page):
    d = problems.answer(HikmaError(text))
    assert (d["ok"], d["error"], d["code"], d.get("page")) == (False, text, code, page)
    assert d.get("hint") or code == "bad_request"


def test_an_error_that_says_what_to_do_gets_no_second_advice():
    assert "hint" not in problems.describe("a ComfyUI job is running; wait for it, or stop it first")
    assert problems.describe(booking.Booked("The GPU is booked by A.")) == {"code": "booked"}
    assert problems.describe(booking.InUse("X is answering")) == {"code": "in_use"}
    assert problems.describe(HikmaError("x", "gone", "Look again.")) == {"code": "gone", "hint": "Look again."}
