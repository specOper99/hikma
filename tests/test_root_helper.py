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
