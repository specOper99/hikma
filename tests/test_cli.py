"""Command-line arguments that are turned into dashboard actions."""

import json

import pytest

from hikma import (
    admin,
    beside,
    blackbox,
    chatkeys,
    cli,
    comfy,
    doctor,
    llm,
    notify,
    recovery,
    services,
    settings,
    status,
    system,
    tailscale,
)
from hikma.demo import World
from hikma.util import HikmaError


def test_model_set_arguments_become_the_action_body(tmp_path):
    template = tmp_path / "t.jinja"
    template.write_text("{{ x }}")
    body = cli.model_set_body(["fanar", "--ctx", "32768", "--thinking", "off", "--lora", "none", "--template", str(template)])
    assert body == {"id": "fanar", "ctx": "32768", "thinking": "off", "lora": "", "template": "{{ x }}"}
    assert cli.model_set_body(["fanar", "--ctx", "auto", "--template", "none"]) == {"id": "fanar", "ctx": None, "template": ""}
    assert cli.model_set_body(["m", "--lora", "/models/a/a-lora.gguf"])["lora"] == "/models/a/a-lora.gguf"


@pytest.mark.parametrize(
    "args", [[], ["fanar"], ["fanar", "--ctx"], ["--ctx", "1"], ["fanar", "--speed", "9"], ["fanar", "--template", "/no/such/file"]]
)
def test_model_set_refuses_arguments_it_does_not_know(args):
    with pytest.raises(HikmaError):
        cli.model_set_body(args)


@pytest.fixture
def made_up(monkeypatch):
    """The commands print the demo's machine, whatever this computer is; what would change something is written down."""
    d, sent = World(), []
    monkeypatch.setattr(status, "status", lambda full=False: d.status())
    monkeypatch.setattr(llm, "models", d.models)
    monkeypatch.setattr(llm, "fit_report", d.fit)
    monkeypatch.setattr(admin, "inventory", lambda fresh=False: d.inventory())
    monkeypatch.setattr(admin, "hf_search", lambda q, kind: d.get("/api/hf/search", {"q": q}))
    monkeypatch.setattr(admin, "hf_files", lambda repo: d.get("/api/hf/files", {"repo": repo}))
    monkeypatch.setattr(blackbox, "crashes", d.crashes)
    monkeypatch.setattr(blackbox, "power_calendar", d.power_calendar)
    monkeypatch.setattr(doctor, "report", d.doctor)
    monkeypatch.setattr(chatkeys, "view", lambda *a: d.chat_keys_view(30))
    monkeypatch.setattr(system, "machine", d.machine)
    monkeypatch.setattr(cli, "http", lambda url, **k: d.tasks())
    monkeypatch.setattr(cli, "dash_post", lambda action, body, whole=False: sent.append((action, body)) or f"asked: {action}")
    for mod, name in [
        (services, "service_action"),
        (services, "boot_action"),
        (services, "logs"),
        (llm, "model_action"),
        (comfy, "comfy_free"),
        (comfy, "comfy_cancel"),
        (comfy, "comfy_clear"),
        (comfy, "comfy_rerun"),
        (tailscale, "share_action"),
        (tailscale, "ssh_action"),
        (system, "set_power"),
        (notify, "notify_test"),
        (notify, "notify_set"),
        (settings, "settings_set"),
    ]:
        monkeypatch.setattr(mod, name, lambda *a, _n=name, **k: sent.append((_n, a)) or f"did: {_n}")
    d.sent = sent
    return d


def ran(capsys, *argv) -> str:
    assert cli.main(list(argv)) == 0, argv
    return capsys.readouterr().out


def test_every_command_that_reads_prints_the_machine(made_up, capsys):
    d = made_up
    names = [m["id"] for m in d.models()]
    assert all(n in ran(capsys, "models") for n in names)
    assert json.loads(ran(capsys, "status", "--json"))["mode"] == d.status()["mode"]
    assert len(ran(capsys, "status").splitlines()) > 5
    assert len(ran(capsys, "fit").splitlines()) >= len(names)
    assert "Recent ComfyUI jobs:" in ran(capsys, "jobs") and "chat_recent" in json.loads(ran(capsys, "jobs", "--json"))
    inv = ran(capsys, "inventory")
    assert "Chat model files:" in inv and all(f["rel"] in inv for f in d.inventory()["chat_files"])
    assert d.get("/api/hf/search", {"q": "x"})[0]["id"] in ran(capsys, "hf-search", "x")
    assert d.get("/api/hf/files", {"repo": "a/b"})["groups"][0]["key"] in ran(capsys, "hf-files", "a/b")
    assert all(t["title"] in ran(capsys, "tasks") for t in d.tasks())
    crashes = ran(capsys, "crashes")
    assert d.crashes()["reports"][0]["verdict"]["title"] in crashes and "Power cuts in the last" in crashes
    assert d.machine()["power_profile"] in ran(capsys, "power")
    assert "hikma status" in ran(capsys, "help")
    assert d.sent == [], "reading changes nothing"


def test_the_doctor_says_by_its_exit_code_whether_something_is_missing(made_up, capsys, monkeypatch):
    rep = made_up.doctor()
    for missing, code in ((0, 0), (2, 1)):
        monkeypatch.setattr(doctor, "report", lambda m=missing: {**rep, "summary": {**rep["summary"], "missing": m}})
        assert cli.main(["doctor"]) == code
        assert f"{missing} missing" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("argv", "action"),
    [
        (["start", "chat"], "service_action"),
        (["boot", "comfyui", "on"], "boot_action"),
        (["logs", "chat", "-n", "5"], "logs"),
        (["unload", "atlas"], "model_action"),
        (["free-comfy"], "comfy_free"),
        (["cancel"], "comfy_cancel"),
        (["clear-queue"], "comfy_clear"),
        (["rerun", "abc", "--same-seed"], "comfy_rerun"),
        (["share", "chat", "off"], "share_action"),
        (["ssh", "on"], "ssh_action"),
        (["power", "balanced"], "set_power"),
        (["notify", "test"], "notify_test"),
        (["notify", "off"], "notify_set"),
        (["default-model", "atlas"], "settings_set"),
        (["side-by-side", "atlas", "cedar", "--blind"], "side-by-side"),
        (["model-updates", "check", "--cards"], "model-updates-check"),
        (["model-set", "atlas", "--ctx", "auto"], "preset-set"),
        (["remove-model", "atlas"], "preset-remove"),
        (["download", "a/b", "m.gguf", "--as", "mine", "--ctx", "8192"], "download"),
        (["tasks", "cancel", "t1"], "task-cancel"),
        (["updates"], "updates-check"),
        (["updates", "install"], "updates-install"),
        (["cut-off", "dismiss"], "jobs-dismiss"),
        (["backup"], "backup-now"),
        (["cleanup", "journal"], "cleanup"),
        (["reboot"], "reboot"),
    ],
)
def test_a_command_that_changes_something_asks_for_exactly_that(made_up, capsys, argv, action):
    ran(capsys, *argv)
    assert [s[0] for s in made_up.sent] == [action]


def test_what_a_command_sends(made_up, capsys):
    ran(capsys, "side-by-side", "atlas", "cedar", "--blind")
    ran(capsys, "remove-model", "atlas")
    ran(capsys, "download", "a/b", "m.gguf", "--as", "mine", "--ctx", "8192")
    ran(capsys, "reboot")
    beside_, remove, download, reboot = [b for _, b in made_up.sent]
    assert beside_ == {"a": "atlas", "b": "cedar", "blind": True}
    assert remove == {"id": "atlas", "delete_files": False}, "files stay unless --delete-files is given"
    assert download == {"repo": "a/b", "files": ["m.gguf"], "target": "chat", "preset": {"id": "mine", "ctx": 8192}}
    assert reboot == {"confirm": "restart", "force": False}


def test_a_chat_key_is_found_by_its_name(made_up, capsys):
    key = made_up.chat_keys_view(30)["keys"][0]
    for argv, action, body in (
        (["off", key["name"]], "chat-key-set", {"id": key["id"], "on": False}),
        (["limit", key["name"], "500"], "chat-key-set", {"id": key["id"], "daily": "500"}),
        (["remove", key["name"]], "chat-key-remove", {"id": key["id"]}),
    ):
        ran(capsys, "chat-key", *argv)
        assert made_up.sent.pop() == (action, body)
    assert cli.main(["chat-key", "off", "nobody has this name"]) == 1 and made_up.sent == []


def test_lists_that_are_empty_say_so(made_up, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "http", lambda url, **k: [])
    monkeypatch.setattr(recovery, "pending", lambda: None)
    monkeypatch.setattr(beside, "report", lambda: ["No runs yet."])
    monkeypatch.setattr(blackbox, "crashes", lambda: {"reports": [], "pattern": ""})
    assert "No background tasks." in ran(capsys, "tasks")
    assert "No jobs were cut off." in ran(capsys, "cut-off")
    assert "No runs yet." in ran(capsys, "side-by-side")
    assert "No sudden stops." in ran(capsys, "crashes")


@pytest.mark.parametrize(
    ("argv", "code"),
    [
        (["nonsense"], 1),
        (["start"], 1),
        (["load"], 1),
        (["rerun"], 1),
        (["download", "a/b"], 1),
        (["remove-model"], 1),
        (["notify", "loud"], 1),
        (["side-by-side", "one"], 1),
        (["chat-key", "new"], 1),
        (["share", "chat", "perhaps"], 1),
        (["share"], 2),
        (["ssh"], 2),
    ],
)
def test_a_wrong_command_says_so_and_changes_nothing(made_up, capsys, argv, code):
    assert cli.main(argv) == code
    out = capsys.readouterr()
    assert out.err.startswith("error: ") and made_up.sent == []
