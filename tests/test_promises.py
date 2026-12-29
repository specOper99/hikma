"""What Hikma promises across 1.x: names stay, old names keep working for a while, and a slip in the settings neither
stops the dashboard nor passes unseen. docs/compatibility.md says it in words."""

import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from hikma import cli, confcheck, config, doctor, health, tools

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("promises", ROOT / "scripts/promises.py")
promises = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(promises)


def check(raw):
    good, notes = confcheck.check(raw, config.DEFAULTS)
    return good, {n["key"]: n for n in notes}


# ---------- the list of names ----------


def test_the_list_of_promised_names_is_current_and_nothing_is_gone():
    kept = json.loads((ROOT / "docs/promises.json").read_text())
    now = json.loads(json.dumps(promises.now()))
    assert promises.gone(kept, now) == []
    assert kept == now, "run: python3 scripts/promises.py"


def test_a_name_that_goes_is_noticed_and_a_new_one_is_not():
    kept = {"commands": {"mode": ["--unload"], "fit": []}, "settings": {"chat.url": "text"}, "exit": {"0": "done"}}
    assert promises.gone(kept, {**kept, "commands": {"mode": ["--unload", "--new"], "fit": [], "extra": []}}) == []
    assert promises.gone(kept, {**kept, "commands": {"mode": []}}) == ["commands: mode: --unload", "commands: fit"]
    assert promises.gone(kept, {**kept, "settings": {"chat.url": "number"}}) == ["settings: chat.url: text became number"]
    assert promises.gone(kept, {**kept, "exit": {"0": "in other words"}}) == []


# ---------- the settings file ----------


def test_the_example_has_nothing_to_say_about():
    import tomllib

    text = (ROOT / "hikma.example.toml").read_text()
    assert check(tomllib.loads(text))[1] == {}
    # its commented examples too: taken over as they stand, they are understood
    head, rest = text[: text.index("[storage]")], text[text.index("[storage]") :]
    shown = head + re.sub(
        r'(?m)^( *)# (?=\[|\]|"|  \{|\{ |(name|label|detail|icon|command|resume|gpu|fields|folder|sound) = )', r"\1", rest
    )
    whole = tomllib.loads(shown)
    assert whole["tools"]["list"][0]["fields"] and whole["services"]["extra"] and whole["tools"]["lists"]["voices"]
    assert check(whole)[1] == {}


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ({"dashboard": {"port": 70000}}, "dashboard.port"),
        ({"dashboard": {"port": "many"}}, "dashboard.port"),
        ({"dashboard": {"data_dir": ["x"]}}, "dashboard.data_dir"),
        ({"chat": {"url": "127.0.0.1:1234"}}, "chat.url"),
        ({"comfyui": {"enabled": "no"}}, "comfyui.enabled"),
        ({"tools": {"list": {"name": "x"}}}, "tools.list"),
        ({"tailscale": {"shares": {"chat": [443]}}}, "tailscale.shares.chat"),
        ({"storage": {"extra": ["/data"]}}, "storage.extra (1)"),
        ({"chat": 5}, "chat"),
    ],
)
def test_a_wrong_value_is_said_and_the_default_stands_in(raw, key):
    good, notes = check(raw)
    assert key in notes and notes[key]["fix"] and not notes[key]["old"]
    cfg = config._merge(config.DEFAULTS, good)
    for section, keys in config.DEFAULTS.items():
        for k, default in keys.items():
            assert type(cfg[section][k]) is type(default)


def test_what_worked_before_works_still():
    good, notes = check({"dashboard": {"port": "8091"}, "speech": {"enabled": 0}, "tools": {"upload_max_gib": 0.5}})
    assert (
        notes == {} and good["dashboard"]["port"] == 8091 and good["speech"]["enabled"] is False and good["tools"]["upload_max_gib"] == 0.5
    )


@pytest.mark.parametrize("raw", [{"access": {"local": "viwer"}}, {"access": {"local": True}}, {"access": {"local": 1}}, {"access": 5}])
def test_a_slip_under_access_never_opens_a_door(raw):
    good, notes = check(raw)
    assert good["access"]["local"] == "viewer" and len(notes) == 1


def test_a_login_with_a_wrong_role_stays_outside_and_is_not_shown_in_full():
    good, notes = check({"access": {"users": {"friend@example.com": "king", "other@example.com": "viewer"}}})
    assert good["access"]["users"] == {"other@example.com": "viewer"}
    assert "friend@example.com" not in str(notes) and "access.users.fr…" in notes


def test_an_old_name_works_and_says_so(monkeypatch):
    monkeypatch.setattr(confcheck, "RENAMED", {"dashboard.results": ("dashboard.outputs_dir", "1.2", "1.4")})
    good, notes = check({"dashboard": {"results": "/a"}})
    assert (
        good["dashboard"] == {"outputs_dir": "/a"}
        and notes["dashboard.results"]["old"]
        and "until 1.4" in notes["dashboard.results"]["fix"]
    )
    good, notes = check({"dashboard": {"results": "/a", "outputs_dir": "/b"}})
    assert good["dashboard"] == {"outputs_dir": "/b"} and "both are there" in notes["dashboard.results"]["text"]
    (line,) = doctor.check_settings(list(notes.values()))
    assert line["ok"] is None, "an old name is something to do some day, not a fault"


def test_every_renamed_setting_leads_to_one_that_exists():
    for old, (new, _, _) in confcheck.RENAMED.items():
        section, key = new.split(".")
        assert key in config.DEFAULTS[section] and old.split(".")[1] not in config.DEFAULTS.get(old.split(".")[0], {})


def test_the_setup_check_lists_what_was_left_out():
    assert [i["ok"] for i in doctor.check_settings([])] == [True]
    _, notes = confcheck.check({"chat": {"prests": "x"}}, config.DEFAULTS)
    (line,) = doctor.check_settings(notes)
    assert line["ok"] is False and line["name"] == "Setting chat.prests" and "presets" in line["fix"]


def start(tmp_path, text: str | None):
    f = tmp_path / "config.toml"
    if text is not None:
        f.write_text(text)
    env = {**os.environ, "HIKMA_CONFIG": str(f), "HOME": str(tmp_path), "PYTHONPATH": str(ROOT / "src")}
    code = "from hikma import config; print(config.DASH_PORT, len(config.CONFIG_NOTES))"
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)


def test_a_file_that_cannot_be_read_stops_the_start_in_plain_words(tmp_path):
    r = start(tmp_path, "[dashboard]\nport = = 8090\n")
    assert r.returncode == 1 and "line 2" in r.stderr and "Traceback" not in r.stderr and "Nothing was started" in r.stderr
    assert start(tmp_path, "[dashboard]\nport = 8123\n[cht]\n").stdout.split() == ["8123", "1"]


def test_a_settings_file_that_is_not_there_is_said(tmp_path):
    assert start(tmp_path, None).stdout.split() == ["8090", "1"]


def test_every_name_a_tool_may_use_is_known():
    """What tools.py reads from a tool, a field or a list stands in confcheck.TABLES, or a right name would be called wrong."""
    source = "".join(inspect.getsource(f) for f in (tools._field, tools._field_looks, *set(tools.FIELD_KINDS.values())))
    assert set(re.findall(r'\bf(?:\.get\(|\[)"(\w+)"', source)) | {"default"} == confcheck.TABLES["tools.list.fields"]
    read = set(re.findall(r'\bit(?:\.get\(|\[)"(\w+)"', inspect.getsource(tools._tool))) | {"name"}
    assert read == confcheck.TABLES["tools.list"]
    assert set(re.findall(r'\bit\.get\("(\w+)"', inspect.getsource(tools.parse_lists))) == confcheck.TABLES["tools.lists"]
    assert set(re.findall(r'\bit\.get\("(\w+)"', inspect.getsource(config.extra_services))) <= confcheck.TABLES["services.extra"]


# ---------- the commands ----------


def test_the_help_names_every_command_and_every_option():
    book = cli.manual()
    assert set(cli.COMMANDS) == set(book) - {"version"}
    for name, run in cli.COMMANDS.items():
        used = set(re.findall(r'"(--?[a-z][a-z-]*)"', inspect.getsource(run)))
        assert used <= book[name][1] | cli.EVERYWHERE, f"hikma {name}: the help does not name {used - book[name][1]}"


def test_a_misspelt_option_is_refused_before_anything_happens(capsys, monkeypatch):
    monkeypatch.setitem(cli.COMMANDS, "mode", lambda *a: pytest.fail("the command ran"))
    assert cli.main(["mode", "video", "--unlod"]) == 1
    assert "Did you mean --unload?" in capsys.readouterr().err
    assert cli.main(["statsu"]) == 1 and "Did you mean status?" in capsys.readouterr().err


def test_help_for_one_command_and_the_version(capsys):
    assert cli.main(["model-set", "--help"]) == 0
    out = capsys.readouterr().out
    assert "--thinking" in out and "hikma mode " not in out
    assert cli.main(["--version"]) == 0 and capsys.readouterr().out.startswith("hikma ")


# ---------- a backup and the way back ----------


def test_restore_sends_the_file_and_only_what_was_asked(capsys, monkeypatch, tmp_path):
    sent = []
    monkeypatch.setattr(cli, "dash_post", lambda a, b: sent.append((a, b)) or "Restored")
    f = tmp_path / "b.json"
    f.write_text(json.dumps({"kind": "hikma-backup", "files": {}}))
    assert cli.main(["restore", str(f)]) == 0 and cli.main(["restore", str(f), "--all"]) == 0
    assert [b["parts"] for _, b in sent] == [["settings.json", "schedule.json"], list(health.BACKUP_PARTS)]
    f.write_text("not json")
    assert cli.main(["restore", str(f)]) == 1 and cli.main(["restore"]) == 1 and len(sent) == 2
