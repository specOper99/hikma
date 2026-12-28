"""The theme that a person keeps with their login."""

import json
import re

import pytest

from hikma import access, prefs, server, tailscale
from hikma.util import HikmaError

PHONE = {"role": "admin", "who": "owner@example.com"}
HERE = {"role": "admin", "who": prefs.HERE}
FRIEND = {"role": "viewer", "who": "friend@example.com"}


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(prefs, "DATA", tmp_path)
    monkeypatch.setattr(tailscale, "tailscale_info", lambda: {"owner": PHONE["who"]})
    return tmp_path


def test_the_machine_itself_and_the_owners_phone_share_a_theme_and_a_friend_has_their_own():
    assert prefs.read(PHONE) == {"theme": None, "at": None}
    saved = prefs.save(HERE, {"theme": {"look": "paper", "size": 110, "accent": "#38D0E8", "night": None}})
    assert saved["theme"] == {"look": "paper", "size": 110, "accent": "#38d0e8", "night": None}
    assert prefs.read(PHONE) == prefs.read(HERE) == saved
    prefs.save(FRIEND, {"theme": {"look": "terminal"}})
    assert prefs.read(FRIEND)["theme"] == {"look": "terminal"} and prefs.read(PHONE) == saved


def test_a_theme_saved_before_tailscale_knew_the_owner_is_still_found(monkeypatch):
    monkeypatch.setattr(tailscale, "tailscale_info", lambda: {})
    saved = prefs.save(HERE, {"theme": {"look": "terminal"}})
    monkeypatch.setattr(tailscale, "tailscale_info", lambda: {"owner": PHONE["who"]})
    assert prefs.read(HERE) == saved
    assert prefs.read(PHONE)["theme"] is None


@pytest.mark.parametrize(
    "theme, says",
    [
        ({"look": "neon"}, "look must be one of"),
        ({"size": 500}, "size must be one of"),
        ({"size": True}, "size must be one of"),
        ({"kinds": 1}, "kinds must be one of"),
        ({"accent": "red; }"}, "accent must be a colour"),
        ({"background": "x"}, "unknown theme setting"),
        ("paper", "theme must be a set"),
    ],
)
def test_what_is_not_a_setting_is_refused_and_named(theme, says):
    with pytest.raises(HikmaError, match=says):
        prefs.save(PHONE, {"theme": theme})
    assert prefs.read(PHONE)["theme"] is None


def test_an_api_token_has_no_theme_and_a_viewer_may_save_theirs():
    token = {"role": "admin", "who": "script", "token": True}
    assert prefs.read(token)["theme"] is None
    with pytest.raises(HikmaError, match="token"):
        prefs.save(token, {"theme": {}})
    assert access.action_role("prefs") == "viewer"


def test_the_page_carries_the_theme_and_nothing_can_break_out_of_it():
    page = (server.STATIC / "index.html").read_bytes()
    assert prefs.into_page(page, {"theme": None, "at": None}) == page
    out = prefs.into_page(page, {"theme": {"look": "\"><script>'&"}, "at": 1.5}).decode()
    assert "<script>'" not in out
    said = re.search(r'<html data-prefs="([^"]*)" lang=', out)
    assert said and "&quot;at&quot;: 1.5" in said[1]


def test_the_page_and_the_server_know_the_same_settings():
    code = (server.STATIC / "js/theme.js").read_text()
    block = re.search(r"const DEFAULTS = \{(.*?)\};", code, re.S)
    assert block and set(re.findall(r"(\w+):", block[1])) == {*prefs.THEME, "accent"}
    sizes = re.search(r"const SIZES = (\[[^\]]*\])", code)
    assert sizes and tuple(json.loads(sizes[1])) == prefs.THEME["size"]
    looks = re.search(r"const LOOKS = \{([^}]*)\}", code)
    assert looks and tuple(re.findall(r"(\w+):", looks[1])) == prefs.LOOKS
