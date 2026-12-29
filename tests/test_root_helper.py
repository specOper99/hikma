"""The root helper validates everything itself; these tests run its checks against a temporary folder."""

import importlib.machinery
import importlib.util
import os
import pwd
from pathlib import Path

import pytest

HELPER = Path(__file__).resolve().parents[1] / "root/hikma-root"


@pytest.fixture
def helper(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", os.environ["PATH"])  # the helper narrows it for itself; the tests after this one want theirs back
    loader = importlib.machinery.SourceFileLoader("hikma_root", str(HELPER))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("hikma_root", loader))
    loader.exec_module(mod)
    models, staging = tmp_path / "models", tmp_path / "staging"
    (models / "sub").mkdir(parents=True)
    staging.mkdir()
    ini = tmp_path / "llama.ini"
    ini.write_text("[*]\nflash-attn = on\n\n[used]\nmodel = %s\n" % (models / "sub/used.gguf"))
    (models / "sub/used.gguf").write_text("x")
    (models / "sub/orphan.gguf").write_text("y")
    paths = {"MODELS": models, "INI": ini, "STAGING": staging, "SPEECH_UNIT": tmp_path / "none", "TEMPLATES": tmp_path / "templates"}
    for k, v in paths.items():
        monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(mod, "USER", pwd.getpwuid(os.getuid()).pw_name)  # the tests run without sudo
    return mod


def refused(fn, *args):
    with pytest.raises(SystemExit):
        fn(*args)
    return True


def test_preset_add_and_remove_leave_the_file_as_it_was(helper):
    before = helper.INI.read_text()
    helper.preset_add("new-model", [f"model={helper.MODELS / 'sub/orphan.gguf'}", "ctx-size=32768"])
    assert "[new-model]" in helper.INI.read_text()
    helper.preset_remove("new-model")
    assert helper.INI.read_text().strip() == before.strip()


@pytest.mark.parametrize(
    "pid,pairs",
    [
        ("Bad Name", ["model=x"]),  # name rules
        ("ok", ["model=/etc/passwd"]),  # outside the model folder
        ("ok", ["chat-template=evil"]),  # setting not allowed
        ("ok", ["ctx-size=99999999"]),  # out of range
    ],
)
def test_preset_add_refuses(helper, pid, pairs):
    pairs = [p.replace("model=x", f"model={helper.MODELS / 'sub/used.gguf'}") for p in pairs]
    assert refused(helper.preset_add, pid, pairs)


def test_files_in_use_or_outside_are_never_deleted(helper):
    assert refused(helper.remove_files, [str(helper.MODELS / "sub/used.gguf")])
    assert refused(helper.remove_files, ["/etc/passwd"])
    assert refused(helper.remove_files, [str(helper.MODELS / "sub/../../llama.ini")])
    helper.remove_files([str(helper.MODELS / "sub/orphan.gguf")])
    assert not (helper.MODELS / "sub/orphan.gguf").exists()


def test_install_refuses_symlinks_and_files_outside_staging(helper, tmp_path):
    os.symlink("/etc/passwd", helper.STAGING / "evil.gguf")
    assert refused(helper.install_model, str(helper.STAGING / "evil.gguf"), "dir")
    assert refused(helper.install_model, str(tmp_path / "elsewhere.gguf"), "dir")


def test_preset_set_changes_only_the_named_settings(helper):
    helper.INI.write_text(helper.INI.read_text() + "; my note\nctx-size = 4096\ntemp = 0.7\n\n[other]\nmodel = x\nctx-size = 1\n")
    helper.preset_set("used", ["ctx-size=32768", "reasoning-budget=1500", f"lora={helper.MODELS / 'sub/orphan.gguf'}"])
    used = dict(helper.ini_sections(helper.INI.read_text()))["used"]
    assert used["ctx-size"] == "32768" and used["reasoning-budget"] == "1500" and used["lora"].endswith("orphan.gguf")
    assert used["temp"] == "0.7" and "; my note" in helper.INI.read_text()  # lines Hikma doesn't manage stay
    assert dict(helper.ini_sections(helper.INI.read_text()))["other"] == {"model": "x", "ctx-size": "1"}
    helper.preset_set("used", ["reasoning-budget=", "lora="])  # an empty value takes the setting out
    used = dict(helper.ini_sections(helper.INI.read_text()))["used"]
    assert "reasoning-budget" not in used and "lora" not in used and used["ctx-size"] == "32768"
    assert str(helper.MODELS / "sub/orphan.gguf") not in helper.used_paths()


def test_preset_set_refuses(helper):
    assert refused(helper.preset_set, "missing", ["ctx-size=4096"])
    assert refused(helper.preset_set, "used", ["model="])  # a preset without a model
    assert refused(helper.preset_set, "used", ["temp=2"])  # not a setting Hikma may change
    assert refused(helper.preset_set, "used", ["reasoning-budget=lots"])
    assert refused(helper.preset_set, "used", ["chat-template-file=/etc/passwd"])
    assert refused(helper.preset_set, "used", ["lora=/etc/passwd"])


def test_a_chat_template_is_installed_checked_and_removed_with_its_preset(helper, tmp_path):
    staged = helper.STAGING / "t.jinja"
    staged.write_text("{{ messages[0].content }}")
    helper.install_template(str(staged), "used")
    dest = helper.TEMPLATES / "used.jinja"
    assert dest.read_text() == "{{ messages[0].content }}"
    assert staged.exists()  # nothing is deleted by name as root: the caller removes its own staged copy
    helper.preset_set("used", [f"chat-template-file={dest}"])
    assert dict(helper.ini_sections(helper.INI.read_text()))["used"]["chat-template-file"] == str(dest)
    helper.preset_set("used", ["chat-template-file="])
    assert not dest.exists() and "chat-template-file" not in helper.INI.read_text()

    (helper.STAGING / "bin.jinja").write_bytes(b"\xff\xfe\x00binary")
    assert refused(helper.install_template, str(helper.STAGING / "bin.jinja"), "used")
    (helper.STAGING / "big.jinja").write_text("x" * (helper.TEMPLATE_MAX + 1))
    assert refused(helper.install_template, str(helper.STAGING / "big.jinja"), "used")
    os.symlink("/etc/passwd", helper.STAGING / "link.jinja")
    assert refused(helper.install_template, str(helper.STAGING / "link.jinja"), "used")
    (tmp_path / "outside.jinja").write_text("x")
    assert refused(helper.install_template, str(tmp_path / "outside.jinja"), "used")
    (helper.STAGING / "ok.jinja").write_text("x")
    assert refused(helper.install_template, str(helper.STAGING / "ok.jinja"), "../evil")

    (helper.STAGING / "again.jinja").write_text("x")
    helper.install_template(str(helper.STAGING / "again.jinja"), "used")
    helper.preset_remove("used")
    assert not dest.exists()


def test_names_and_numbers_are_matched_whole(helper):
    model = f"model={helper.MODELS / 'sub/orphan.gguf'}"
    assert refused(helper.preset_add, "x\n", [model])  # a line break after a valid name
    assert refused(helper.preset_add, "ok", [model, "ctx-size=４０９６"])  # digits of another script
    assert refused(helper.preset_set, "used", ["reasoning-budget=1\n[evil]"])
    assert refused(helper.preset_set, "used", ["spec-type=draft-mtp\nmodel = /etc/passwd"])
    assert "[evil]" not in helper.INI.read_text() and "passwd" not in helper.INI.read_text()


def test_a_model_is_installed_from_the_open_file_not_from_its_name(helper, tmp_path, monkeypatch):
    monkeypatch.setattr(helper.os, "chown", lambda *a, **k: None)  # the tests are not root
    good = helper.STAGING / "job" / "new-Q8_0.gguf"
    good.parent.mkdir()
    good.write_text("weights")
    helper.install_model(str(good), "new")
    assert (helper.MODELS / "new/new-Q8_0.gguf").read_text() == "weights" and not good.exists()

    (helper.STAGING / "dir.gguf").mkdir()  # a folder with a model's name
    assert refused(helper.install_model, str(helper.STAGING / "dir.gguf"), "new")
    assert not (helper.MODELS / "new/dir.gguf").exists()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "theirs.gguf").write_text("someone else's model")
    os.symlink(elsewhere, helper.STAGING / "linked")  # a staging subfolder swapped for a link
    assert refused(helper.install_model, str(helper.STAGING / "linked/theirs.gguf"), "new")
    assert (elsewhere / "theirs.gguf").exists() and not (helper.MODELS / "new/theirs.gguf").exists()
    os.link(helper.MODELS / "sub/used.gguf", helper.STAGING / "hard.gguf")  # a second name for a file in use
    assert refused(helper.install_model, str(helper.STAGING / "hard.gguf"), "new")


@pytest.mark.parametrize(
    "key,good,bad",
    [
        ("spec-type", "draft-mtp", "draft-evil"),
        ("spec-draft-n-max", "16", "17"),
        ("spec-draft-ngl", "all", "some"),
        ("spec-draft-ngl", "99", "1000"),
        ("reasoning-budget", "-1", "-2"),
        ("ctx-size", "1024", "1023"),
    ],
)
def test_the_limits_of_each_setting(helper, key, good, bad):
    assert helper.checked(key, good) == good
    assert refused(helper.checked, key, bad)


def test_a_preset_needs_a_model_that_is_there_and_a_name_of_its_own(helper):
    model = f"model={helper.MODELS / 'sub/orphan.gguf'}"
    assert refused(helper.preset_add, "new", ["ctx-size=4096"])
    assert refused(helper.preset_add, "used", [model])
    assert refused(helper.preset_add, "new", [f"model={helper.MODELS / 'sub/none.gguf'}"])
    assert refused(helper.preset_add, "new", [f"model={helper.MODELS / 'sub'}"])
    assert refused(helper.preset_set, "Bad Name", [model])
    assert refused(helper.preset_remove, "../x") and refused(helper.preset_remove, "missing")
    odd = helper.MODELS / "sub/line\nbreak.gguf"
    odd.write_text("x")
    (helper.MODELS / "sub/link.gguf").symlink_to(odd)
    assert refused(helper.checked, "model", str(helper.MODELS / "sub/link.gguf"))  # the name behind the link counts


def test_every_part_of_a_split_model_and_the_speech_model_are_in_use(helper, tmp_path):
    parts = [helper.MODELS / f"sub/big-0000{i}-of-00002.gguf" for i in (1, 2)]
    for p in parts:
        p.write_text("x")
    helper.preset_add("big", [f"model={parts[0]}"])
    helper.SPEECH_UNIT = tmp_path / "speech.service"
    helper.SPEECH_UNIT.write_text(f"ExecStart=/opt/server -m {helper.MODELS}/sub/orphan.gguf\n")
    for p in (parts[1], helper.MODELS / "sub/orphan.gguf"):
        assert refused(helper.remove_files, [str(p)])
    (helper.MODELS / "sub/note.txt").write_text("x")
    assert refused(helper.remove_files, [str(helper.MODELS / "sub/note.txt")])
    (helper.MODELS / "alone").mkdir()
    for f in ("alone/a.gguf", "top.gguf"):
        (helper.MODELS / f).write_text("x")
    helper.remove_files([str(helper.MODELS / "alone/a.gguf"), str(helper.MODELS / "top.gguf")])
    assert not (helper.MODELS / "alone").exists() and helper.MODELS.exists(), "an empty folder goes, the model folder never"


def test_ten_versions_before_are_kept(helper):
    for i in range(12):
        (helper.INI.parent / f"llama.ini.bak-2020010{i // 10}-00000{i % 10}").write_text("old")
    helper.write_ini("[*]\n")
    assert len(list(helper.INI.parent.glob("llama.ini.bak-*"))) == 10


def test_a_setting_written_twice_is_written_once(helper):
    helper.INI.write_text("; a note = here\n[used]\n; ctx-size = 1\nmodel = x\nctx-size = 1\nctx-size = 2\n")
    helper.preset_set("used", ["ctx-size=2048"])
    assert helper.INI.read_text() == "; a note = here\n[used]\n; ctx-size = 1\nmodel = x\nctx-size = 2048\n"


def test_a_file_that_changes_during_the_install_is_put_back(helper, monkeypatch, tmp_path):
    monkeypatch.setattr(helper.os, "chown", lambda *a, **k: None)
    assert refused(helper.install_model, "new.gguf", "../up")
    staged = helper.STAGING / "new.gguf"
    staged.write_text("checked")
    real = os.rename

    def swapped(a, b, **k):  # the name points at something else by the time it is moved
        if a == "new.gguf":
            staged.unlink()
            staged.write_text("something else")
        return real(a, b, **k)

    monkeypatch.setattr(helper.os, "rename", swapped)
    assert refused(helper.install_model, "new.gguf", "sub")
    assert staged.read_text() == "something else" and not (helper.MODELS / "sub/new.gguf").exists()
    monkeypatch.setattr(helper.os, "rename", real)
    helper.install_model("new.gguf", "sub")
    staged.write_text("again")
    assert refused(helper.install_model, "new.gguf", "sub")  # it is there already
    assert refused(helper.install_model, "none.gguf", "sub") and refused(helper.install_model, "Bad name", "sub")


def test_templates_are_text_from_the_staging_folder(helper):
    (helper.STAGING / "zero.jinja").write_bytes(b"a\0b")
    (helper.STAGING / "empty.jinja").write_text("")
    for name in ("zero.jinja", "empty.jinja", "none.jinja", "a.txt"):
        assert refused(helper.install_template, name, "used")


def test_settings_are_read_only_from_a_file_that_only_root_can_change(helper, monkeypatch, tmp_path):
    f = tmp_path / "root.toml"
    f.write_text('staging_dir = "/elsewhere"\nunknown = 1\n')
    monkeypatch.setattr(helper, "Path", lambda p: f)
    assert helper._settings()["staging_dir"] == "", "this file is not root's"

    class Stat:
        st_uid, st_mode = 0, 0o100644

    class File:
        exists, stat = staticmethod(lambda: True), staticmethod(lambda: Stat)
        __fspath__ = lambda self: str(f)

    monkeypatch.setattr(helper, "Path", lambda p: File())
    got = helper._settings()
    assert got["staging_dir"] == "/elsewhere" and "unknown" not in got
    Stat.st_mode = 0o100666
    assert helper._settings()["staging_dir"] == ""
    monkeypatch.setattr(helper, "Path", lambda p: tmp_path / "none")
    assert helper._settings()["staging_dir"] == ""


@pytest.fixture
def as_root(helper, monkeypatch, tmp_path):
    """The helper as sudo starts it, with every program it would run written down instead of run."""
    ran = []

    def run(cmd, **k):
        ran.append(cmd)
        return type("R", (), {"returncode": helper.code, "stdout": "Listing...\nvim/noble 9.2\n"})

    helper.code = 0
    monkeypatch.setattr(helper.subprocess, "run", run)
    monkeypatch.setattr(helper.subprocess, "Popen", lambda cmd: ran.append(cmd))
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    monkeypatch.setattr(helper, "CALLER", type("C", (), {"pw_uid": 1000}))
    monkeypatch.setattr(helper, "APT_LOG", tmp_path / "apt.log")

    def call(*args):
        ran.clear()
        monkeypatch.setattr(helper.sys, "argv", ["hikma-root", *args])
        try:
            helper.main()
        except SystemExit as e:
            return e.code or 0, ran
        return 0, ran

    helper.call = call
    return helper


def test_each_command_runs_only_its_own_program(as_root, capsys):
    assert as_root.call("status") == (0, []) and "hikma-root 5" in capsys.readouterr().out
    assert as_root.call("reboot") == (0, [["systemctl", "reboot"]])
    assert as_root.call("poweroff") == (0, [["systemctl", "poweroff"]])
    assert as_root.call("journal-vacuum") == (0, [["journalctl", "--vacuum-size=1G"]])
    code, ran = as_root.call("apt-update")
    assert code == 0 and ran == [["apt-get", "update"], ["apt", "list", "--upgradable"]]
    assert "vim/noble" in capsys.readouterr().out
    code, ran = as_root.call("apt-upgrade")
    assert code == 0 and [c[1] for c in ran] == ["update", "-y"] and "apt-get update" in as_root.APT_LOG.read_text()
    as_root.code = 100
    code, ran = as_root.call("apt-upgrade")
    assert code == 100 and len(ran) == 1, "nothing is installed when the package lists cannot be read"
    assert "apt-get failed (100)" in capsys.readouterr().out


def test_commands_reach_their_function(as_root, monkeypatch):
    seen = []
    for name in ("install_model", "remove_files", "preset_add", "preset_set", "preset_remove", "install_template"):
        monkeypatch.setattr(as_root, name, lambda *a, _n=name: seen.append((_n, *a)))
    for line in (
        "install-model a b",
        "remove-files a b",
        "preset-add x k=v",
        "preset-set x k=v",
        "preset-remove x",
        "install-template a x",
    ):
        assert as_root.call(*line.split())[0] == 0
    assert seen == [
        ("install_model", "a", "b"),
        ("remove_files", ["a", "b"]),
        ("preset_add", "x", ["k=v"]),
        ("preset_set", "x", ["k=v"]),
        ("preset_remove", "x"),
        ("install_template", "a", "x"),
    ]


WITH_TOO_MUCH = (
    "reboot",
    "poweroff",
    "journal-vacuum",
    "apt-update",
    "apt-upgrade",
    "preset-remove x",
    "install-model a b",
    "install-template a b",
)
WITH_TOO_LITTLE = ("install-model a", "remove-files", "preset-add x", "preset-set x", "preset-remove", "install-template a")


@pytest.mark.parametrize("args", ["", "shell", "status-x", *(f"{c} more" for c in WITH_TOO_MUCH), *WITH_TOO_LITTLE])
def test_anything_else_is_refused(as_root, args):
    assert as_root.call(*args.split()) == (2, [])


def test_it_runs_only_through_sudo_from_an_ordinary_account(as_root, monkeypatch):
    monkeypatch.setattr(as_root, "CALLER", type("C", (), {"pw_uid": 0}))
    assert as_root.call("reboot") == (2, [])
    monkeypatch.setattr(as_root.os, "geteuid", lambda: 1000)
    assert as_root.call("reboot") == (2, [])


def test_started_by_hand_it_only_says_how_it_is_meant(monkeypatch, capsys):
    import runpy

    monkeypatch.setenv("PATH", os.environ["PATH"])
    monkeypatch.delenv("SUDO_UID", raising=False)
    monkeypatch.setattr("sys.argv", ["hikma-root", "reboot"])
    with pytest.raises(SystemExit) as end:
        runpy.run_path(str(HELPER), run_name="__main__")
    assert end.value.code == 2 and "run through sudo" in capsys.readouterr().err


def test_the_staging_folder_is_not_left_by_two_dots(helper, tmp_path):
    (tmp_path / "beside.gguf").write_text("x")
    for name in (f"{helper.STAGING}/../beside.gguf", "../beside.gguf", "a/../../beside.gguf"):
        assert refused(helper.install_model, name, "new")
    assert (tmp_path / "beside.gguf").exists() and not (helper.MODELS / "new").exists()


@pytest.mark.parametrize("args", [["x"] * 201, ["x" * 1001], ["a\nb"], ["\x1b[2J"], ["a\u2028b"]])
def test_too_many_too_long_or_unprintable_arguments(as_root, args):
    assert as_root.call("remove-files", *args) == (2, [])


def test_folders_come_from_the_settings_or_from_the_home_of_who_called(helper):
    none = {"staging_dir": "", "templates_dir": "", "presets": "/etc/llama/llama.ini"}
    assert helper.folders(none, "/home/a") == (Path("/home/a/.local/share/hikma/staging"), Path("/etc/llama/templates"))
    own = none | {"staging_dir": "/big/staging", "templates_dir": "/srv/templates"}
    assert helper.folders(own, "/home/a") == (Path("/big/staging"), Path("/srv/templates"))


def test_the_caller_is_who_sudo_says(monkeypatch):
    monkeypatch.setenv("SUDO_UID", str(os.getuid()))
    loader = importlib.machinery.SourceFileLoader("hikma_root_again", str(HELPER))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("hikma_root_again", loader))
    loader.exec_module(mod)
    assert mod.CALLER.pw_uid == os.getuid() and pwd.getpwuid(os.getuid()).pw_name == mod.USER


ODD_INI = "\n".join(
    [
        "lost = 1",  # before any section
        "[*]",
        "; model = /not/this",
        "# model = /nor/this",
        "a line that says nothing",
        "[a]",
        "model = {used}",
        "[not a section",
        "ctx-size = 2048",
        "; ctx-size = 9",
        "[b]",
        "model = {used}",
        "",
    ]
)


def test_a_presets_file_that_somebody_wrote_by_hand(helper):
    used = str(helper.MODELS / "sub/used.gguf")
    text = ODD_INI.format(used=used)
    helper.INI.write_text(text)
    assert helper.ini_sections(text) == [("*", {}), ("a", {"model": used, "ctx-size": "2048"}), ("b", {"model": used})]
    helper.preset_set("a", [f"model={used}", "ctx-size=4096", "lora="])  # a setting that is not there is taken out in peace
    assert helper.INI.read_text() == text.replace("ctx-size = 2048", "ctx-size = 4096")
    helper.preset_remove("a")
    assert helper.INI.read_text() == text.split("[a]")[0] + text[text.index("[b]") :]
    assert refused(helper.preset_add, "b", [f"model={used}"])


def test_the_model_folder_itself_and_what_is_no_model(helper):
    assert refused(helper.in_models, helper.MODELS)
    (helper.MODELS / "sub/folder.gguf").mkdir()
    (helper.MODELS / "sub/notes.txt").write_text("x")
    for name in ("sub/folder.gguf", "sub/notes.txt"):
        assert refused(helper.remove_files, [helper.MODELS / name])
        assert refused(helper.checked, "model", str(helper.MODELS / name))


def test_a_template_must_be_a_file_of_the_right_kind(helper):
    helper.TEMPLATES.mkdir()
    (helper.TEMPLATES / "folder.jinja").mkdir()
    (helper.TEMPLATES / "a.txt").write_text("x")
    (helper.TEMPLATES / "a.jinja").write_text("x")
    for name in ("folder.jinja", "a.txt", "none.jinja", "../llama.ini"):
        assert refused(helper.checked, "chat-template-file", str(helper.TEMPLATES / name))
    assert helper.checked("chat-template-file", str(helper.TEMPLATES / "a.jinja")) == str(helper.TEMPLATES / "a.jinja")


def test_a_template_that_grows_while_it_is_read(helper, monkeypatch):
    (helper.STAGING / "x.jinja").write_text("a" * 50)
    monkeypatch.setattr(helper, "TEMPLATE_MAX", 40)
    real = helper.staged_file

    def small(*a):
        folder, name, fd, _ = real(*a)
        return folder, name, fd, type("St", (), {"st_size": 10})

    monkeypatch.setattr(helper, "staged_file", small)
    assert refused(helper.install_template, "x.jinja", "x")


def test_a_staged_file_of_somebody_else_and_a_place_that_is_taken(helper, monkeypatch):
    (helper.STAGING / "new.gguf").write_text("x")
    (helper.MODELS / "sub/new.gguf").symlink_to("/nowhere")
    monkeypatch.setattr(helper.os, "chown", lambda *a: None)
    assert refused(helper.install_model, "new.gguf", "sub"), "a link that leads nowhere is there all the same"
    monkeypatch.setattr(helper.pwd, "getpwnam", lambda n: type("P", (), {"pw_uid": os.getuid() + 1}))
    assert refused(helper.install_model, "new.gguf", "other")


@pytest.mark.parametrize("change", [{"st_mode": 0o40755}, {"st_nlink": 2}, {"st_ino": 1}, {"st_dev": 1}])
def test_what_was_installed_must_be_what_was_checked(helper, monkeypatch, change):
    """Whatever differs between the open file and what then stands under the new name: it goes back, nothing is installed."""
    (helper.STAGING / "new.gguf").write_text("x")
    monkeypatch.setattr(helper.os, "chown", lambda *a: None)
    real = os.lstat

    def other(p):
        st = real(p)
        seen = {k: getattr(st, k) for k in ("st_mode", "st_nlink", "st_ino", "st_dev")}
        return type("St", (), seen | change)

    monkeypatch.setattr(helper.os, "lstat", other)
    assert refused(helper.install_model, "new.gguf", "fresh")
    monkeypatch.setattr(helper.os, "lstat", real)
    assert (helper.STAGING / "new.gguf").exists() and not (helper.MODELS / "fresh/new.gguf").exists()


def test_a_number_is_plain_digits_within_its_range(helper):
    assert helper.number("16", 0, 16) and helper.number("0", 0, 16)
    for v in ("17", "-1", "", "1.0", " 1", "٣", "³", "0" * 9 + "1"):
        assert not helper.number(v, 0, 16), v
